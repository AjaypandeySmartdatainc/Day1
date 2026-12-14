"""SQLite storage for the mock backend: schema, demo seed data, transactions."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from typing import Any, Iterator

from . import seed_data
from .common import ServiceUnavailableError

_SCHEMA = """
CREATE TABLE IF NOT EXISTS doctors (
    doctor_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    department TEXT NOT NULL,
    qualification TEXT NOT NULL,
    experience_years INTEGER NOT NULL,
    languages TEXT NOT NULL,
    consultation_fee INTEGER NOT NULL,
    working_days TEXT NOT NULL,
    start_time TEXT NOT NULL,
    end_time TEXT NOT NULL,
    break_start TEXT,
    break_end TEXT
);
CREATE TABLE IF NOT EXISTS appointments (
    reference TEXT PRIMARY KEY,
    doctor_id TEXT NOT NULL REFERENCES doctors(doctor_id),
    department TEXT NOT NULL,
    appt_date TEXT NOT NULL,
    appt_time TEXT NOT NULL,
    patient_name TEXT NOT NULL,
    contact_number TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'confirmed',
    created_at TEXT NOT NULL
);
-- A doctor can never hold two confirmed appointments in one slot.
CREATE UNIQUE INDEX IF NOT EXISTS one_booking_per_slot
    ON appointments (doctor_id, appt_date, appt_time) WHERE status = 'confirmed';

CREATE TABLE IF NOT EXISTS products (
    product_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL CHECK (category IN ('stem', 'bouquet')),
    description TEXT NOT NULL,
    unit_price_paise INTEGER NOT NULL,
    max_per_order INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS stock (
    product_id TEXT NOT NULL REFERENCES products(product_id),
    color TEXT NOT NULL,
    quantity INTEGER NOT NULL CHECK (quantity >= 0),
    PRIMARY KEY (product_id, color)
);
CREATE TABLE IF NOT EXISTS delivery_zones (
    city TEXT PRIMARY KEY,
    delivery_charge_paise INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS orders (
    reference TEXT PRIMARY KEY,
    customer_name TEXT NOT NULL,
    contact_number TEXT NOT NULL,
    product_id TEXT NOT NULL REFERENCES products(product_id),
    color TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    unit_price_paise INTEGER NOT NULL,
    subtotal_paise INTEGER NOT NULL,
    delivery_charge_paise INTEGER NOT NULL,
    tax_paise INTEGER NOT NULL,
    total_paise INTEGER NOT NULL,
    delivery_date TEXT NOT NULL,
    delivery_address TEXT NOT NULL,
    delivery_city TEXT NOT NULL,
    recipient_name TEXT NOT NULL,
    recipient_contact TEXT,
    special_message TEXT,
    status TEXT NOT NULL DEFAULT 'placed',
    created_at TEXT NOT NULL
);
"""


class Database:
    """A single SQLite connection with explicit, locking write transactions."""

    def __init__(self, path: str = ":memory:", *, seed: bool = True) -> None:
        try:
            self._conn = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA foreign_keys = ON")
            self._conn.executescript(_SCHEMA)
            if seed:
                self._seed()
        except sqlite3.Error as exc:
            raise ServiceUnavailableError("could not open the booking database") from exc

    def _seed(self) -> None:
        """Insert demo rows that are missing. Existing rows (and stock levels) are kept."""
        with self.transaction() as conn:
            conn.executemany("INSERT OR IGNORE INTO doctors VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", seed_data.DOCTORS)
            conn.executemany("INSERT OR IGNORE INTO products VALUES (?,?,?,?,?,?)", seed_data.PRODUCTS)
            conn.executemany("INSERT OR IGNORE INTO stock VALUES (?,?,?)", seed_data.STOCK)
            conn.executemany("INSERT OR IGNORE INTO delivery_zones VALUES (?,?)", seed_data.DELIVERY_ZONES)

    def query(self, sql: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        try:
            return self._conn.execute(sql, params).fetchall()
        except sqlite3.Error as exc:
            raise ServiceUnavailableError("database query failed") from exc

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """BEGIN IMMEDIATE takes the write lock up front, so checks made inside the
        transaction still hold when the write happens.

        sqlite3.IntegrityError propagates so services can turn it into a business
        error; every other database error becomes ServiceUnavailableError.
        """
        try:
            self._conn.execute("BEGIN IMMEDIATE")
        except sqlite3.Error as exc:
            raise ServiceUnavailableError("could not start a database transaction") from exc
        try:
            yield self._conn
        except BaseException as exc:
            self._conn.execute("ROLLBACK")
            if isinstance(exc, sqlite3.Error) and not isinstance(exc, sqlite3.IntegrityError):
                raise ServiceUnavailableError("database write failed") from exc
            raise
        else:
            self._conn.execute("COMMIT")

    def close(self) -> None:
        self._conn.close()
