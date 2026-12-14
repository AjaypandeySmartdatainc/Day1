"""Pieces shared by the clinic and florist services: errors, validation, formatting."""

from __future__ import annotations

import datetime as dt
import re
from typing import Any, Callable

Clock = Callable[[], dt.datetime]
"""Returns the current time as a timezone-aware datetime in the business timezone."""


class BackendError(Exception):
    """A business-rule failure (slot taken, out of stock, bad phone number...).

    `message` is written for the customer and is safe to pass to the model.
    """

    def __init__(self, code: str, message: str, **details: Any) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details

    def to_dict(self) -> dict[str, Any]:
        return {"ok": False, "error_code": self.code, "message": self.message, **self.details}


class ServiceUnavailableError(Exception):
    """The backend (database or upstream API) could not complete the request.

    The underlying cause is kept for logs and is never sent to the model.
    """


# --- Validation ----------------------------------------------------------------

_PHONE_SEPARATORS = re.compile(r"[\s\-().]")
_INDIAN_MOBILE = re.compile(r"^(?:\+?91|0)?([6-9]\d{9})$")
_INTERNATIONAL = re.compile(r"^\+[1-9]\d{7,14}$")
_TIME = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)(?::00)?$")


def normalize_phone(value: str | None, field: str) -> str:
    """Accept a 10-digit Indian mobile (optionally +91/0 prefixed) or an E.164 number."""
    compact = _PHONE_SEPARATORS.sub("", value or "")
    match = _INDIAN_MOBILE.match(compact)
    if match:
        return "+91" + match.group(1)
    if _INTERNATIONAL.match(compact):
        return compact
    raise BackendError(
        "INVALID_CONTACT_NUMBER",
        f"'{value}' is not a valid phone number. Use a 10-digit mobile number, "
        "or an international number starting with +.",
        field=field,
    )


def clean_name(value: str | None, field: str) -> str:
    name = " ".join((value or "").split())
    if (
        not 2 <= len(name) <= 80
        or any(ch.isdigit() for ch in name)
        or not any(ch.isalpha() for ch in name)
    ):
        raise BackendError("INVALID_NAME", f"'{value}' is not a valid name.", field=field)
    return name


def clean_text(value: str | None, field: str, *, min_len: int, max_len: int) -> str:
    text = " ".join((value or "").split())
    if len(text) < min_len:
        raise BackendError("MISSING_OR_INCOMPLETE_FIELD", f"Please provide a complete {field.replace('_', ' ')}.", field=field)
    if len(text) > max_len:
        raise BackendError("FIELD_TOO_LONG", f"The {field.replace('_', ' ')} must be at most {max_len} characters.", field=field)
    return text


def optional_text(value: str | None, field: str, *, max_len: int) -> str | None:
    if value is None or not value.strip():
        return None
    return clean_text(value, field, min_len=1, max_len=max_len)


def clean_reference(value: str | None) -> str:
    """'apt-20261212-a1b2c3 ' -> 'APT-20261212-A1B2C3'."""
    return "".join((value or "").split()).upper()


def parse_date(value: str | None, field: str) -> dt.date:
    try:
        return dt.date.fromisoformat(value or "")
    except ValueError:
        raise BackendError("INVALID_DATE", f"'{value}' is not a valid date; use YYYY-MM-DD.", field=field) from None


def parse_time(value: str | None, field: str) -> dt.time:
    match = _TIME.match((value or "").strip())
    if not match:
        raise BackendError("INVALID_TIME", f"'{value}' is not a valid time; use 24-hour HH:MM.", field=field)
    return dt.time(int(match.group(1)), int(match.group(2)))


def parse_quantity(value: Any, *, max_quantity: int, unit: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= max_quantity:
        raise BackendError(
            "INVALID_QUANTITY",
            f"Quantity must be a whole number between 1 and {max_quantity} {unit}s per order.",
            field="quantity",
        )
    return value


# --- Formatting ----------------------------------------------------------------


def hhmm(t: dt.time) -> str:
    return t.strftime("%H:%M")


def time_12h(t: dt.time) -> str:
    return t.strftime("%I:%M %p").lstrip("0")


def long_date(d: dt.date) -> str:
    return f"{d.strftime('%A')}, {d.day} {d.strftime('%B %Y')}"


def minutes(t: dt.time) -> int:
    return t.hour * 60 + t.minute


def inr(paise: int) -> str:
    return f"₹{paise / 100:,.2f}"


def rupees(paise: int) -> float:
    return round(paise / 100, 2)


WEEKDAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
