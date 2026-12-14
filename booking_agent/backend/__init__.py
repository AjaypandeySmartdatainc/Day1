"""Mock clinic and florist backend.

The agent talks to it only through `ClinicService` and `FloristService`. To use
real systems, give those classes' public methods the same names and return
shapes, backed by your own APIs.
"""

from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

from .clinic import ClinicService
from .common import BackendError, Clock, ServiceUnavailableError
from .database import Database
from .florist import FloristService

__all__ = [
    "BackendError",
    "ClinicService",
    "Clock",
    "Database",
    "FloristService",
    "ServiceUnavailableError",
    "business_clock",
]


def business_clock(timezone: str) -> Clock:
    zone = ZoneInfo(timezone)
    return lambda: dt.datetime.now(zone)
