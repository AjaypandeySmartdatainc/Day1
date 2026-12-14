"""Florist service: catalog, stock, pricing and orders (mock backend)."""

from __future__ import annotations

import datetime as dt
import secrets
import sqlite3
from dataclasses import dataclass
from typing import Any

from . import seed_data
from .common import (
    BackendError,
    Clock,
    clean_name,
    clean_reference,
    clean_text,
    inr,
    long_date,
    normalize_phone,
    optional_text,
    parse_date,
    parse_quantity,
    rupees,
    time_12h,
)
from .database import Database

# Demo value. Set this to the tax rate that actually applies to your products.
TAX_RATE_BASIS_POINTS = 500  # 5.00%, applied to flowers + delivery
SAME_DAY_CUTOFF = dt.time(14, 0)
MAX_DAYS_AHEAD = 30
# Demo policy: an order can be cancelled until the day before its delivery date.
CANCELLATION_DAYS_BEFORE_DELIVERY = 1
CATEGORIES = ("stem", "bouquet")


@dataclass(frozen=True)
class Product:
    product_id: str
    name: str
    category: str
    description: str
    unit_price_paise: int
    max_per_order: int

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Product:
        return cls(
            row["product_id"], row["name"], row["category"], row["description"],
            row["unit_price_paise"], row["max_per_order"],
        )

    @property
    def unit(self) -> str:
        return self.category  # "stem" or "bouquet"


@dataclass(frozen=True)
class Quote:
    product: Product
    color: str
    quantity: int
    city: str
    delivery_date: dt.date
    subtotal_paise: int
    delivery_charge_paise: int
    tax_paise: int
    total_paise: int
    tax_rate_basis_points: int

    def as_dict(self) -> dict[str, Any]:
        return {
            "product_id": self.product.product_id,
            "product_name": self.product.name,
            "color": self.color,
            "quantity": self.quantity,
            "unit_price": inr(self.product.unit_price_paise),
            "subtotal": inr(self.subtotal_paise),
            "delivery_city": self.city,
            "delivery_charge": inr(self.delivery_charge_paise),
            "tax_rate_percent": self.tax_rate_basis_points / 100,
            "tax": inr(self.tax_paise),
            "total": inr(self.total_paise),
            "total_inr": rupees(self.total_paise),
            "delivery_date": self.delivery_date.isoformat(),
        }


class FloristService:
    """Tool handlers for the flower shop. Every public method returns JSON-ready
    data or raises BackendError / ServiceUnavailableError."""

    def __init__(self, db: Database, clock: Clock, *, tax_rate_basis_points: int = TAX_RATE_BASIS_POINTS) -> None:
        self._db = db
        self._clock = clock
        self._tax_bp = tax_rate_basis_points

    # --- Tool: get_flower_catalog ------------------------------------------------

    def get_catalog(self, category: str | None = None, color: str | None = None) -> dict[str, Any]:
        wanted_category = category.strip().lower() if category else None
        if wanted_category and wanted_category not in CATEGORIES:
            raise BackendError("INVALID_CATEGORY", f"Category must be one of: {', '.join(CATEGORIES)}.")
        wanted_color = color.strip().lower() if color else None
        stock = self._stock_by_product()

        products = []
        for product in self._products():
            if wanted_category and product.category != wanted_category:
                continue
            colors = stock.get(product.product_id, {})
            if wanted_color and wanted_color not in colors:
                continue
            products.append({
                "product_id": product.product_id,
                "name": product.name,
                "category": product.category,
                "description": product.description,
                "unit_price": inr(product.unit_price_paise),
                "sold_per": product.unit,
                "max_per_order": product.max_per_order,
                "colors": [{"color": c, "available_quantity": q} for c, q in sorted(colors.items())],
            })
        result: dict[str, Any] = {"products": products, "delivery": self._delivery_info()}
        if not products:
            result["message"] = "No products match those filters."
        return result

    # --- Tool: check_flower_stock ------------------------------------------------

    def check_stock(self, product_id: str, color: str, quantity: int) -> dict[str, Any]:
        product = self._product(product_id)
        qty = parse_quantity(quantity, max_quantity=product.max_per_order, unit=product.unit)
        wanted = (color or "").strip().lower()
        stock = self._stock_by_product()
        offered = stock.get(product.product_id, {})
        on_hand = offered.get(wanted)

        result: dict[str, Any] = {
            "product_id": product.product_id,
            "product_name": product.name,
            "color": wanted,
            "requested_quantity": qty,
        }
        if on_hand is None:
            result.update(available=False, reason=f"{product.name} is not offered in {wanted}.", colors_offered=sorted(offered))
        elif on_hand < qty:
            reason = "Out of stock." if on_hand == 0 else f"Only {on_hand} available."
            result.update(available=False, available_quantity=on_hand, reason=reason)
        else:
            result.update(available=True, available_quantity=on_hand, unit_price=inr(product.unit_price_paise))
        if not result["available"]:
            result["alternatives"] = self._alternatives(product, wanted, qty, stock)
        return result

    # --- Tool: calculate_order_total ---------------------------------------------

    def calculate_total(
        self, product_id: str, color: str, quantity: int, delivery_city: str, delivery_date: str
    ) -> dict[str, Any]:
        quote = self._quote(product_id, color, quantity, delivery_city, delivery_date)
        return {**quote.as_dict(), "delivery_date_readable": long_date(quote.delivery_date)}

    # --- Tool: place_flower_order (two steps: preview, then place) ---------------

    def preview_order(self, **order: Any) -> tuple[dict[str, Any], dict[str, Any]]:
        """Validate without writing. Returns (canonical order, summary for the customer)."""
        canonical, quote = self._validate_order(**order)
        return canonical, self._summary(canonical, quote)

    def place_order(self, **order: Any) -> dict[str, Any]:
        with self._db.transaction() as conn:
            # Re-validate under the write lock: stock or prices may have changed.
            canonical, quote = self._validate_order(**order)
            updated = conn.execute(
                "UPDATE stock SET quantity = quantity - ? WHERE product_id = ? AND color = ? AND quantity >= ?",
                (quote.quantity, quote.product.product_id, quote.color, quote.quantity),
            ).rowcount
            if updated != 1:
                raise BackendError("INSUFFICIENT_STOCK", "That item just sold out. Please choose an alternative.")
            reference = f"FLR-{quote.delivery_date:%Y%m%d}-{secrets.token_hex(3).upper()}"
            conn.execute(
                "INSERT INTO orders (reference, customer_name, contact_number, product_id, color, quantity,"
                " unit_price_paise, subtotal_paise, delivery_charge_paise, tax_paise, total_paise, delivery_date,"
                " delivery_address, delivery_city, recipient_name, recipient_contact, special_message, created_at)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    reference, canonical["customer_name"], canonical["contact_number"], quote.product.product_id,
                    quote.color, quote.quantity, quote.product.unit_price_paise, quote.subtotal_paise,
                    quote.delivery_charge_paise, quote.tax_paise, quote.total_paise, quote.delivery_date.isoformat(),
                    canonical["delivery_address"], quote.city, canonical["recipient_name"],
                    canonical["recipient_contact"], canonical["special_message"], self._clock().isoformat(),
                ),
            )
        return {"status": "CONFIRMED", "order_reference": reference, "order": self._summary(canonical, quote)}

    # --- Tool: get_order_details ---------------------------------------------------

    def get_order(self, reference: str, contact_number: str) -> dict[str, Any]:
        row = self._find_order(reference, contact_number)
        result: dict[str, Any] = {
            "order_reference": row["reference"],
            "status": row["status"],  # "placed" or "cancelled"
            **self._stored_summary(row),
            "delivery_date_iso": row["delivery_date"],
        }
        blocker = self._cancel_blocker(row)
        result["can_cancel"] = blocker is None
        if blocker:
            result["cannot_cancel_reason"] = blocker
        return result

    # --- Tool: cancel_flower_order (two steps: preview, then cancel) -----------------

    def preview_cancellation(self, reference: str, contact_number: str) -> tuple[dict[str, Any], dict[str, Any]]:
        """Validate without writing. Returns (canonical cancellation, summary for the customer)."""
        row = self._cancellable_order(reference, contact_number)
        summary = {"action": "cancel order", "order_reference": row["reference"], **self._stored_summary(row)}
        return {"reference": row["reference"]}, summary

    def cancel_order(self, reference: str, contact_number: str) -> dict[str, Any]:
        with self._db.transaction() as conn:
            # Re-check under the write lock.
            row = self._cancellable_order(reference, contact_number)
            conn.execute("UPDATE orders SET status = 'cancelled' WHERE reference = ?", (row["reference"],))
            # The flowers go back on sale.
            conn.execute(
                "UPDATE stock SET quantity = quantity + ? WHERE product_id = ? AND color = ?",
                (row["quantity"], row["product_id"], row["color"]),
            )
        return {"status": "CANCELLED", "order_reference": row["reference"], "order": self._stored_summary(row)}

    # --- Helpers -------------------------------------------------------------------

    def _find_order(self, reference: str, contact_number: str) -> sqlite3.Row:
        """The order with this reference, if it was placed with this contact number.

        A wrong reference and a wrong number give the same error, so a lookup
        never reveals whether a reference exists.
        """
        phone = normalize_phone(contact_number, "contact_number")
        rows = self._db.query(
            "SELECT * FROM orders WHERE reference = ? AND contact_number = ?", (clean_reference(reference), phone)
        )
        if not rows:
            raise BackendError("ORDER_NOT_FOUND", "No order matches that reference number and contact number.")
        return rows[0]

    def _cancellable_order(self, reference: str, contact_number: str) -> sqlite3.Row:
        row = self._find_order(reference, contact_number)
        blocker = self._cancel_blocker(row)
        if blocker:
            raise BackendError("ORDER_NOT_CANCELLABLE", blocker)
        return row

    def _cancel_blocker(self, row: sqlite3.Row) -> str | None:
        """Why this order can no longer be cancelled, or None if it can."""
        if row["status"] != "placed":
            return "This order has already been cancelled."
        delivery = dt.date.fromisoformat(row["delivery_date"])
        today = self._clock().date()
        if delivery < today:
            return "This order's delivery date has already passed."
        if delivery - today < dt.timedelta(days=CANCELLATION_DAYS_BEFORE_DELIVERY):
            return "Orders can only be cancelled up to the day before the delivery date."
        return None

    def _stored_summary(self, row: sqlite3.Row) -> dict[str, Any]:
        """Customer-facing summary of a stored order, at the prices it was placed at."""
        product = self._product(row["product_id"])
        return {
            "customer_name": row["customer_name"],
            "contact_number": row["contact_number"],
            "item": f"{row['quantity']} x {product.name} ({row['color']})",
            "unit_price": inr(row["unit_price_paise"]),
            "subtotal": inr(row["subtotal_paise"]),
            "delivery_charge": inr(row["delivery_charge_paise"]),
            "tax": inr(row["tax_paise"]),
            "total": inr(row["total_paise"]),
            "delivery_date": long_date(dt.date.fromisoformat(row["delivery_date"])),
            "delivery_address": f"{row['delivery_address']}, {row['delivery_city']}",
            "recipient_name": row["recipient_name"],
            "recipient_contact": row["recipient_contact"],
            "special_message": row["special_message"],
        }

    def _products(self) -> list[Product]:
        return [Product.from_row(r) for r in self._db.query("SELECT * FROM products ORDER BY category DESC, name")]

    def _product(self, product_id: str) -> Product:
        rows = self._db.query("SELECT * FROM products WHERE product_id = ?", ((product_id or "").strip().upper(),))
        if not rows:
            raise BackendError(
                "PRODUCT_NOT_FOUND",
                f"No product with ID '{product_id}'. Use a product_id from the flower catalog.",
            )
        return Product.from_row(rows[0])

    def _stock_by_product(self) -> dict[str, dict[str, int]]:
        stock: dict[str, dict[str, int]] = {}
        for row in self._db.query("SELECT product_id, color, quantity FROM stock"):
            stock.setdefault(row["product_id"], {})[row["color"]] = row["quantity"]
        return stock

    def _alternatives(
        self, product: Product, color: str, qty: int, stock: dict[str, dict[str, int]]
    ) -> list[dict[str, Any]]:
        options = []
        for other_color, on_hand in sorted(stock.get(product.product_id, {}).items()):
            if other_color != color and on_hand >= qty:
                options.append((product, other_color, on_hand))
        for other in self._products():
            on_hand = stock.get(other.product_id, {}).get(color, 0)
            if (
                other.product_id != product.product_id
                and other.category == product.category
                and on_hand >= qty
                and qty <= other.max_per_order
            ):
                options.append((other, color, on_hand))
        return [
            {
                "product_id": p.product_id,
                "product_name": p.name,
                "color": c,
                "available_quantity": n,
                "unit_price": inr(p.unit_price_paise),
            }
            for p, c, n in options[:5]
        ]

    def _delivery_info(self) -> dict[str, Any]:
        zones = self._db.query("SELECT city, delivery_charge_paise FROM delivery_zones ORDER BY city")
        return {
            "delivery_charges": {r["city"]: inr(r["delivery_charge_paise"]) for r in zones},
            "same_day_order_cutoff": time_12h(SAME_DAY_CUTOFF),
            "max_days_ahead": MAX_DAYS_AHEAD,
        }

    def _delivery_zone(self, city: str) -> tuple[str, int]:
        key = " ".join((city or "").split()).lower()
        key = seed_data.CITY_ALIASES.get(key, key)
        zones = self._db.query("SELECT city, delivery_charge_paise FROM delivery_zones")
        for row in zones:
            if row["city"].lower() == key.lower():
                return row["city"], row["delivery_charge_paise"]
        raise BackendError(
            "DELIVERY_LOCATION_NOT_SUPPORTED",
            f"We don't deliver to '{city}' yet.",
            supported_cities=sorted(r["city"] for r in zones),
        )

    def _validate_delivery_date(self, day: dt.date) -> dt.date:
        now = self._clock()
        today = now.date()
        if day < today:
            raise BackendError("DATE_IN_PAST", f"{long_date(day)} is in the past.", today=today.isoformat())
        if day > today + dt.timedelta(days=MAX_DAYS_AHEAD):
            raise BackendError("DATE_TOO_FAR", f"Deliveries can be scheduled up to {MAX_DAYS_AHEAD} days ahead.")
        if day == today and now.time() >= SAME_DAY_CUTOFF:
            raise BackendError(
                "DELIVERY_DATE_UNAVAILABLE",
                f"Same-day delivery orders close at {time_12h(SAME_DAY_CUTOFF)}.",
                earliest_delivery_date=(today + dt.timedelta(days=1)).isoformat(),
            )
        return day

    def _quote(self, product_id: str, color: str, quantity: int, delivery_city: str, delivery_date: str) -> Quote:
        product = self._product(product_id)
        qty = parse_quantity(quantity, max_quantity=product.max_per_order, unit=product.unit)
        wanted = (color or "").strip().lower()
        offered = self._stock_by_product().get(product.product_id, {})
        if wanted not in offered:
            raise BackendError(
                "COLOR_NOT_OFFERED", f"{product.name} is not offered in {wanted}.", colors_offered=sorted(offered)
            )
        if offered[wanted] < qty:
            code = "OUT_OF_STOCK" if offered[wanted] == 0 else "INSUFFICIENT_STOCK"
            raise BackendError(
                code, f"Only {offered[wanted]} {product.name} ({wanted}) available.", available_quantity=offered[wanted]
            )
        city, delivery_charge = self._delivery_zone(delivery_city)
        day = self._validate_delivery_date(parse_date(delivery_date, "delivery_date"))

        subtotal = product.unit_price_paise * qty
        taxable = subtotal + delivery_charge
        tax = (taxable * self._tax_bp + 5_000) // 10_000  # round half up, to the paisa
        return Quote(product, wanted, qty, city, day, subtotal, delivery_charge, tax, taxable + tax, self._tax_bp)

    def _validate_order(
        self,
        *,
        customer_name: str,
        contact_number: str,
        product_id: str,
        color: str,
        quantity: int,
        delivery_date: str,
        delivery_address: str,
        delivery_city: str,
        recipient_name: str,
        quoted_total: float,
        recipient_contact: str | None = None,
        special_message: str | None = None,
    ) -> tuple[dict[str, Any], Quote]:
        customer = clean_name(customer_name, "customer_name")
        phone = normalize_phone(contact_number, "contact_number")
        recipient = clean_name(recipient_name, "recipient_name")
        recipient_phone = (
            normalize_phone(recipient_contact, "recipient_contact")
            if recipient_contact and recipient_contact.strip()
            else None
        )
        address = clean_text(delivery_address, "delivery_address", min_len=10, max_len=300)
        message = optional_text(special_message, "special_message", max_len=250)
        quote = self._quote(product_id, color, quantity, delivery_city, delivery_date)

        if isinstance(quoted_total, bool) or not isinstance(quoted_total, (int, float)) \
                or round(quoted_total * 100) != quote.total_paise:
            raise BackendError(
                "PRICE_CHANGED",
                f"The current total for this order is {inr(quote.total_paise)}, which differs from the quoted "
                f"amount. The customer must see the current total before the order is placed.",
                current_quote=quote.as_dict(),
            )

        duplicate = self._db.query(
            "SELECT 1 FROM orders WHERE status = 'placed' AND contact_number = ? AND product_id = ? AND color = ?"
            " AND quantity = ? AND delivery_date = ? AND lower(delivery_address) = lower(?)"
            " AND lower(recipient_name) = lower(?)",
            (phone, quote.product.product_id, quote.color, quote.quantity, quote.delivery_date.isoformat(), address, recipient),
        )
        if duplicate:
            raise BackendError(
                "DUPLICATE_ORDER",
                "An identical order (same flowers, recipient, address and delivery date) has already been placed "
                "from this contact number.",
            )
        canonical = {
            "customer_name": customer,
            "contact_number": phone,
            "product_id": quote.product.product_id,
            "color": quote.color,
            "quantity": quote.quantity,
            "delivery_date": quote.delivery_date.isoformat(),
            "delivery_address": address,
            "delivery_city": quote.city,
            "recipient_name": recipient,
            "recipient_contact": recipient_phone,
            "special_message": message,
            "total_paise": quote.total_paise,
        }
        return canonical, quote

    @staticmethod
    def _summary(order: dict[str, Any], quote: Quote) -> dict[str, Any]:
        return {
            "customer_name": order["customer_name"],
            "contact_number": order["contact_number"],
            "item": f"{quote.quantity} x {quote.product.name} ({quote.color})",
            "unit_price": inr(quote.product.unit_price_paise),
            "subtotal": inr(quote.subtotal_paise),
            "delivery_charge": inr(quote.delivery_charge_paise),
            "tax": f"{inr(quote.tax_paise)} ({quote.tax_rate_basis_points / 100:g}%)",
            "total": inr(quote.total_paise),
            "delivery_date": long_date(quote.delivery_date),
            "delivery_address": f"{order['delivery_address']}, {quote.city}",
            "recipient_name": order["recipient_name"],
            "recipient_contact": order["recipient_contact"],
            "special_message": order["special_message"],
        }
