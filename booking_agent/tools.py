"""Tool definitions sent to Claude, and the executor that runs Claude's tool calls.

Booking, ordering, rescheduling and cancelling are gated in code, not only by
the prompt: the first call to a write tool validates the details and returns a
summary for the customer; the details are submitted only when the same call is
made again after the customer has replied.
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from typing import Any, Callable, Literal

from .backend import BackendError, ClinicService, FloristService, ServiceUnavailableError

logger = logging.getLogger(__name__)

_DATE = {"type": "string", "format": "date", "description": "YYYY-MM-DD"}
_TIME = {"type": "string", "description": "24-hour time, HH:MM"}
_APPOINTMENT_REF = {"type": "string", "description": "Appointment reference number, e.g. 'APT-20261212-A1B2C3'."}
_ORDER_REF = {"type": "string", "description": "Order reference number, e.g. 'FLR-20261212-A1B2C3'."}
_BOOKED_WITH = {"type": "string", "description": "The phone number the booking or order was made with."}


def _tool(name: str, description: str, properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {
        "name": name,
        "description": description,
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        },
    }


TOOL_DEFINITIONS: list[dict[str, Any]] = [
    _tool(
        "check_appointment_availability",
        "Get the clinic's free appointment slots for a department on a date, per doctor. With preferred_time, "
        "also reports whether that exact time is free and, if not, the closest free alternatives. If the date "
        "has no free slots, returns the next date that does. Call this before offering any slot.",
        {
            "department": {"type": "string", "description": "Department or appointment type, e.g. 'Dentistry', 'General Medicine', 'Pediatrics'."},
            "date": _DATE,
            "preferred_time": {**_TIME, "description": "The customer's preferred time, 24-hour HH:MM. Omit if they have none."},
            "doctor_id": {"type": "string", "description": "Only this doctor (an ID from a previous tool result). Omit for every doctor in the department."},
        },
        ["department", "date"],
    ),
    _tool(
        "get_doctor_details",
        "Get the clinic's departments, opening days, and doctor profiles (qualification, experience, languages, "
        "consultation fee, consulting days and hours). Filter by department or doctor_id, or pass neither for all.",
        {
            "department": {"type": "string", "description": "Department to list doctors for."},
            "doctor_id": {"type": "string", "description": "A single doctor's ID."},
        },
        [],
    ),
    _tool(
        "book_appointment",
        "Book a clinic appointment, in two calls. First call: validates the details and returns status "
        "CONFIRMATION_REQUIRED with a summary to show the customer; nothing is booked. Second call, with exactly "
        "the same arguments after the customer has confirmed: books it and returns status CONFIRMED with the "
        "appointment reference.",
        {
            "patient_name": {"type": "string", "description": "Full name of the patient."},
            "contact_number": {"type": "string", "description": "Patient's or booker's phone number."},
            "department": {"type": "string", "description": "Department, as returned by check_appointment_availability."},
            "doctor_id": {"type": "string", "description": "Doctor ID from check_appointment_availability."},
            "date": _DATE,
            "time": {**_TIME, "description": "Slot start time, 24-hour HH:MM, exactly as listed in available_slots."},
        },
        ["patient_name", "contact_number", "department", "doctor_id", "date", "time"],
    ),
    _tool(
        "get_flower_catalog",
        "Get the florist's products with product IDs, prices, colors and quantities available, plus delivery "
        "cities, delivery charges and the same-day cutoff. Optionally filter by category or color.",
        {
            "category": {"type": "string", "enum": ["stem", "bouquet"], "description": "'stem' for loose flowers sold per stem, 'bouquet' for arranged bouquets."},
            "color": {"type": "string", "description": "Only products offered in this color, e.g. 'red'."},
        },
        [],
    ),
    _tool(
        "check_flower_stock",
        "Check whether a product is in stock in a color and quantity. If not, returns the reason and alternatives "
        "(other colors, or similar products in the same color).",
        {
            "product_id": {"type": "string", "description": "Product ID from get_flower_catalog, e.g. 'FL-ROSE'."},
            "color": {"type": "string"},
            "quantity": {"type": "integer", "description": "Number of stems or bouquets."},
        },
        ["product_id", "color", "quantity"],
    ),
    _tool(
        "calculate_order_total",
        "Price an order: unit price, subtotal, delivery charge, tax and total. Also checks stock, the delivery city "
        "and the delivery date. Its total is the only figure to quote to the customer.",
        {
            "product_id": {"type": "string"},
            "color": {"type": "string"},
            "quantity": {"type": "integer"},
            "delivery_city": {"type": "string", "description": "City for delivery, e.g. 'Mumbai'."},
            "delivery_date": _DATE,
        },
        ["product_id", "color", "quantity", "delivery_city", "delivery_date"],
    ),
    _tool(
        "place_flower_order",
        "Place a flower order, in two calls. First call: validates the details and price and returns status "
        "CONFIRMATION_REQUIRED with a summary to show the customer; nothing is ordered. Second call, with exactly "
        "the same arguments after the customer has confirmed: places it and returns status CONFIRMED with the "
        "order reference.",
        {
            "customer_name": {"type": "string"},
            "contact_number": {"type": "string", "description": "Customer's phone number."},
            "product_id": {"type": "string"},
            "color": {"type": "string"},
            "quantity": {"type": "integer"},
            "delivery_date": _DATE,
            "delivery_address": {"type": "string", "description": "Street address with building, area and PIN code if known; the city goes in delivery_city."},
            "delivery_city": {"type": "string"},
            "recipient_name": {"type": "string"},
            "recipient_contact": {"type": "string", "description": "Recipient's phone number, if the customer gave one."},
            "special_message": {"type": "string", "description": "Card message, if the customer wants one (max 250 characters)."},
            "quoted_total": {"type": "number", "description": "The total in rupees (total_inr) from calculate_order_total for these exact details."},
        },
        [
            "customer_name", "contact_number", "product_id", "color", "quantity", "delivery_date",
            "delivery_address", "delivery_city", "recipient_name", "quoted_total",
        ],
    ),
    # --- Existing appointments and orders --------------------------------------------
    _tool(
        "get_appointment_details",
        "Look up an existing clinic appointment (reference starts with APT-). Needs both the reference and the "
        "phone number it was booked with. Returns the appointment, its status, and whether it can still be "
        "rescheduled or cancelled (and if not, why).",
        {"reference": _APPOINTMENT_REF, "contact_number": _BOOKED_WITH},
        ["reference", "contact_number"],
    ),
    _tool(
        "reschedule_appointment",
        "Move an existing appointment to a new date and time, with the same or another doctor in the same "
        "department, in two calls. Check the new slot with check_appointment_availability first. First call: "
        "validates and returns status CONFIRMATION_REQUIRED with the current and new slot to show the customer; "
        "nothing is changed. Second call, with exactly the same arguments after the customer has confirmed: moves "
        "it and returns status RESCHEDULED. The reference number stays the same.",
        {
            "reference": _APPOINTMENT_REF,
            "contact_number": _BOOKED_WITH,
            "doctor_id": {"type": "string", "description": "Doctor ID for the new slot (the current doctor's, to keep them), from check_appointment_availability."},
            "date": {**_DATE, "description": "New date, YYYY-MM-DD."},
            "time": {**_TIME, "description": "New slot start time, 24-hour HH:MM, exactly as listed in available_slots."},
        },
        ["reference", "contact_number", "doctor_id", "date", "time"],
    ),
    _tool(
        "cancel_appointment",
        "Cancel an existing clinic appointment, in two calls. First call: validates and returns status "
        "CONFIRMATION_REQUIRED with the appointment to show the customer; nothing is cancelled. Second call, with "
        "exactly the same arguments after the customer has confirmed: cancels it and returns status CANCELLED.",
        {"reference": _APPOINTMENT_REF, "contact_number": _BOOKED_WITH},
        ["reference", "contact_number"],
    ),
    _tool(
        "get_order_details",
        "Look up an existing flower order (reference starts with FLR-). Needs both the reference and the phone "
        "number it was placed with. Returns the order, its status, and whether it can still be cancelled (and if "
        "not, why).",
        {"reference": _ORDER_REF, "contact_number": _BOOKED_WITH},
        ["reference", "contact_number"],
    ),
    _tool(
        "cancel_flower_order",
        "Cancel an existing flower order, in two calls. First call: validates and returns status "
        "CONFIRMATION_REQUIRED with the order to show the customer; nothing is cancelled. Second call, with exactly "
        "the same arguments after the customer has confirmed: cancels it and returns status CANCELLED.",
        {"reference": _ORDER_REF, "contact_number": _BOOKED_WITH},
        ["reference", "contact_number"],
    ),
]

TOOL_NAMES = frozenset(t["name"] for t in TOOL_DEFINITIONS)


@dataclass(frozen=True)
class ToolOutcome:
    content: str  # JSON text for the tool_result block
    is_error: bool
    status: Literal["ok", "confirmation_required", "confirmed", "error"]


class ConfirmationGate:
    """Tracks, per write tool, the last details shown to the customer for confirmation.

    A submission is allowed only for those exact details, and only once a new
    customer message has arrived after they were shown. A newer proposal for the
    same tool replaces the older one, so details the customer moved away from
    cannot be submitted.
    """

    def __init__(self) -> None:
        self._turn = 0
        self._pending: dict[str, tuple[str, int]] = {}

    def begin_user_turn(self) -> None:
        self._turn += 1

    def is_confirmed(self, tool: str, fingerprint: str) -> bool:
        pending = self._pending.get(tool)
        return pending is not None and pending[0] == fingerprint and pending[1] < self._turn

    def propose(self, tool: str, fingerprint: str) -> None:
        self._pending[tool] = (fingerprint, self._turn)

    def withdraw_current_turn(self) -> None:
        """Forget the details proposed during the current customer turn."""
        self._pending = {tool: p for tool, p in self._pending.items() if p[1] != self._turn}

    def clear(self, tool: str) -> None:
        self._pending.pop(tool, None)


def _fingerprint(tool: str, canonical: dict[str, Any]) -> str:
    payload = json.dumps({"tool": tool, **canonical}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode()).hexdigest()


def _json(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False)


class ToolExecutor:
    """Runs Claude's tool calls against the backend. One instance per conversation."""

    def __init__(
        self,
        clinic: ClinicService,
        florist: FloristService,
        *,
        unavailable_tools: frozenset[str] = frozenset(),
    ) -> None:
        self._read_tools: dict[str, Callable[..., dict[str, Any]]] = {
            "check_appointment_availability": clinic.check_availability,
            "get_doctor_details": clinic.get_doctor_details,
            "get_flower_catalog": florist.get_catalog,
            "check_flower_stock": florist.check_stock,
            "calculate_order_total": florist.calculate_total,
            "get_appointment_details": clinic.get_appointment,
            "get_order_details": florist.get_order,
        }
        self._write_tools: dict[str, tuple[Callable[..., tuple[dict, dict]], Callable[..., dict[str, Any]]]] = {
            "book_appointment": (clinic.preview_booking, clinic.book),
            "place_flower_order": (florist.preview_order, florist.place_order),
            "reschedule_appointment": (clinic.preview_reschedule, clinic.reschedule),
            "cancel_appointment": (clinic.preview_cancellation, clinic.cancel),
            "cancel_flower_order": (florist.preview_cancellation, florist.cancel_order),
        }
        assert set(self._read_tools) | set(self._write_tools) == TOOL_NAMES
        self._unavailable = unavailable_tools  # simulate an outage of these tools (demos and tests)
        self._gate = ConfirmationGate()

    def begin_user_turn(self) -> None:
        """Call once for every message the customer sends."""
        self._gate.begin_user_turn()

    def withdraw_unseen_proposals(self) -> None:
        """Call when a turn ends without the model's reply reaching the customer (an API
        error, a refusal, an empty reply). Summaries prepared during that turn were never
        shown, so the customer's next message can't confirm them."""
        self._gate.withdraw_current_turn()

    def execute(self, name: str, tool_input: dict[str, Any]) -> ToolOutcome:
        if name not in TOOL_NAMES:
            return self._error("UNKNOWN_TOOL", f"There is no tool named '{name}'.")
        if name in self._unavailable:
            return self._unavailable_result(name)
        try:
            if name in self._read_tools:
                return ToolOutcome(_json({"ok": True, **self._read_tools[name](**tool_input)}), False, "ok")
            return self._execute_write(name, tool_input)
        except BackendError as exc:
            return ToolOutcome(_json(exc.to_dict()), True, "error")
        except ServiceUnavailableError:
            logger.exception("Backend unavailable during %s", name)
            return self._unavailable_result(name)
        except TypeError:
            logger.exception("Bad arguments for %s: %r", name, sorted(tool_input))
            return self._error("INVALID_ARGUMENTS", "The tool was called with missing or unexpected arguments.")
        except Exception:
            logger.exception("Unexpected failure in %s", name)
            return self._error("INTERNAL_ERROR", "Something went wrong on our side. Nothing was booked, ordered or changed.")

    def _execute_write(self, name: str, tool_input: dict[str, Any]) -> ToolOutcome:
        preview, commit = self._write_tools[name]
        canonical, summary = preview(**tool_input)  # raises BackendError if anything is invalid
        fingerprint = _fingerprint(name, canonical)

        if self._gate.is_confirmed(name, fingerprint):
            result = commit(**tool_input)
            self._gate.clear(name)
            return ToolOutcome(_json({"ok": True, **result}), False, "confirmed")

        self._gate.propose(name, fingerprint)
        return ToolOutcome(
            _json({
                "ok": False,
                "status": "CONFIRMATION_REQUIRED",
                "message": (
                    "Not submitted yet. Show the customer this summary and ask them to confirm, then end your turn. "
                    f"If they confirm, call {name} again with exactly the same arguments. If they want changes, "
                    "re-check and call it with the new details to get a new summary."
                ),
                "summary": summary,
            }),
            False,
            "confirmation_required",
        )

    @staticmethod
    def _error(code: str, message: str) -> ToolOutcome:
        return ToolOutcome(_json({"ok": False, "error_code": code, "message": message}), True, "error")

    def _unavailable_result(self, name: str) -> ToolOutcome:
        nothing_done = " Nothing was booked, ordered or changed." if name in self._write_tools else ""
        return self._error(
            "SERVICE_UNAVAILABLE",
            "The booking system can't be reached right now, so this can't be completed at the moment." + nothing_done,
        )
