"""Clinic appointment service: doctors, availability and bookings (mock backend)."""

from __future__ import annotations

import datetime as dt
import hashlib
import secrets
import sqlite3
from dataclasses import dataclass
from typing import Any

from . import seed_data
from .common import (
    WEEKDAY_NAMES,
    BackendError,
    Clock,
    clean_name,
    clean_reference,
    hhmm,
    inr,
    long_date,
    minutes,
    normalize_phone,
    parse_date,
    parse_time,
    time_12h,
)
from .database import Database

SLOT_MINUTES = 30
BOOKING_WINDOW_DAYS = 60
# Same-day slots must start at least this far in the future, and an appointment
# can be rescheduled or cancelled until this long before it starts.
MIN_NOTICE_MINUTES = 30
CLOSED_WEEKDAYS = frozenset({6})  # the clinic is closed on Sundays
NEXT_AVAILABLE_SEARCH_DAYS = 14


@dataclass(frozen=True)
class Doctor:
    doctor_id: str
    name: str
    department: str
    qualification: str
    experience_years: int
    languages: str
    consultation_fee: int  # rupees
    working_days: frozenset[int]
    start: dt.time
    end: dt.time
    break_start: dt.time | None
    break_end: dt.time | None

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Doctor:
        def as_time(value: str | None) -> dt.time | None:
            return dt.time.fromisoformat(value) if value else None

        return cls(
            doctor_id=row["doctor_id"],
            name=row["name"],
            department=row["department"],
            qualification=row["qualification"],
            experience_years=row["experience_years"],
            languages=row["languages"],
            consultation_fee=row["consultation_fee"],
            working_days=frozenset(int(d) for d in row["working_days"].split(",")),
            start=dt.time.fromisoformat(row["start_time"]),
            end=dt.time.fromisoformat(row["end_time"]),
            break_start=as_time(row["break_start"]),
            break_end=as_time(row["break_end"]),
        )

    def works_on(self, day: dt.date) -> bool:
        return day.weekday() in self.working_days

    def consulting_days(self) -> str:
        return ", ".join(WEEKDAY_NAMES[d] for d in sorted(self.working_days))

    def consulting_hours(self) -> str:
        hours = f"{time_12h(self.start)} - {time_12h(self.end)}"
        if self.break_start and self.break_end:
            hours += f" (break {time_12h(self.break_start)} - {time_12h(self.break_end)})"
        return hours

    def slot_times(self) -> list[dt.time]:
        slots = []
        start = minutes(self.start)
        while start + SLOT_MINUTES <= minutes(self.end):
            overlaps_break = (
                self.break_start is not None
                and self.break_end is not None
                and start < minutes(self.break_end)
                and start + SLOT_MINUTES > minutes(self.break_start)
            )
            if not overlaps_break:
                slots.append(dt.time(start // 60, start % 60))
            start += SLOT_MINUTES
        return slots

    def profile(self) -> dict[str, Any]:
        return {
            "doctor_id": self.doctor_id,
            "name": self.name,
            "department": self.department,
            "qualification": self.qualification,
            "experience_years": self.experience_years,
            "languages": self.languages,
            "consultation_fee": inr(self.consultation_fee * 100),
            "consulting_days": self.consulting_days(),
            "consulting_hours": self.consulting_hours(),
        }


class ClinicService:
    """Tool handlers for the clinic. Every public method returns JSON-ready data
    or raises BackendError / ServiceUnavailableError."""

    def __init__(self, db: Database, clock: Clock, *, simulated_occupancy: float = 0.0) -> None:
        if not 0.0 <= simulated_occupancy < 1.0:
            raise ValueError("simulated_occupancy must be in [0, 1)")
        self._db = db
        self._clock = clock
        # Demo only: marks this share of slots as already taken by other patients,
        # so unavailable-slot handling shows up in a fresh database.
        self._occupancy = simulated_occupancy
        self._aliases = {
            alias: department
            for department, words in seed_data.DEPARTMENT_ALIASES.items()
            for alias in words
        }

    # --- Tool: check_appointment_availability --------------------------------

    def check_availability(
        self,
        department: str,
        date: str,
        preferred_time: str | None = None,
        doctor_id: str | None = None,
    ) -> dict[str, Any]:
        dept = self._resolve_department(department)
        day = self._validate_day(parse_date(date, "date"))
        doctors = self._candidate_doctors(dept, doctor_id)

        entries: list[dict[str, Any]] = []
        free: list[tuple[Doctor, dt.time]] = []
        for doc in doctors:
            entry: dict[str, Any] = {
                "doctor_id": doc.doctor_id,
                "doctor_name": doc.name,
                "consultation_fee": inr(doc.consultation_fee * 100),
            }
            if doc.works_on(day):
                slots = self._free_slots(doc, day)
                entry["available_slots"] = [hhmm(t) for t in slots]
                free.extend((doc, t) for t in slots)
            else:
                entry["available_slots"] = []
                entry["note"] = f"Does not consult on {WEEKDAY_NAMES[day.weekday()]}s (consults {doc.consulting_days()})."
            entries.append(entry)

        result: dict[str, Any] = {
            "department": dept,
            "date": day.isoformat(),
            "day_of_week": WEEKDAY_NAMES[day.weekday()],
            "doctors": entries,
        }
        if preferred_time:
            wanted = parse_time(preferred_time, "preferred_time")
            at_time = [doc for doc, t in free if t == wanted]
            result["requested_time"] = hhmm(wanted)
            result["requested_time_available"] = bool(at_time)
            if at_time:
                result["doctors_free_at_requested_time"] = [
                    {"doctor_id": d.doctor_id, "doctor_name": d.name} for d in at_time
                ]
            else:
                result["closest_alternatives"] = self._closest(free, wanted)
        if not free:
            result["message"] = "No free slots on this date."
            result["next_available"] = self._next_available(doctors, day)
        return result

    # --- Tool: get_doctor_details ----------------------------------------------

    def get_doctor_details(self, department: str | None = None, doctor_id: str | None = None) -> dict[str, Any]:
        if doctor_id:
            doctors = [self._doctor(doctor_id)]
        elif department:
            doctors = self._doctors_in(self._resolve_department(department))
        else:
            doctors = self._all_doctors()
        return {
            "clinic": {
                "open_days": "Monday to Saturday (closed on Sunday)",
                "appointment_length_minutes": SLOT_MINUTES,
                "booking_window_days": BOOKING_WINDOW_DAYS,
            },
            "departments": self.departments(),
            "doctors": [d.profile() for d in doctors],
        }

    # --- Tool: book_appointment (two steps: preview, then book) ---------------

    def preview_booking(
        self, patient_name: str, contact_number: str, department: str, doctor_id: str, date: str, time: str
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Validate without writing. Returns (canonical booking, summary for the customer)."""
        booking, doc = self._validate_booking(patient_name, contact_number, department, doctor_id, date, time)
        return booking, self._summary(booking, doc)

    def book(
        self, patient_name: str, contact_number: str, department: str, doctor_id: str, date: str, time: str
    ) -> dict[str, Any]:
        with self._db.transaction() as conn:
            # Re-validate under the write lock: the slot may have gone since the preview.
            booking, doc = self._validate_booking(patient_name, contact_number, department, doctor_id, date, time)
            reference = f"APT-{booking['date'].replace('-', '')}-{secrets.token_hex(3).upper()}"
            try:
                conn.execute(
                    "INSERT INTO appointments (reference, doctor_id, department, appt_date, appt_time,"
                    " patient_name, contact_number, created_at) VALUES (?,?,?,?,?,?,?,?)",
                    (
                        reference, doc.doctor_id, booking["department"], booking["date"], booking["time"],
                        booking["patient_name"], booking["contact_number"], self._clock().isoformat(),
                    ),
                )
            except sqlite3.IntegrityError:
                raise BackendError("SLOT_UNAVAILABLE", "That slot was just taken. Please choose another time.") from None
        return {"status": "CONFIRMED", "appointment_reference": reference, "appointment": self._summary(booking, doc)}

    # --- Tool: get_appointment_details -------------------------------------------

    def get_appointment(self, reference: str, contact_number: str) -> dict[str, Any]:
        row = self._find_appointment(reference, contact_number)
        booking = self._booking_from_row(row)
        result: dict[str, Any] = {
            "appointment_reference": row["reference"],
            "status": row["status"],  # "confirmed" or "cancelled"
            **self._summary(booking, self._doctor(row["doctor_id"])),
            "doctor_id": booking["doctor_id"],
            "date_iso": booking["date"],
            "time_24h": booking["time"],
        }
        blocker = self._change_blocker(row)
        result["can_reschedule"] = result["can_cancel"] = blocker is None
        if blocker:
            result["cannot_change_reason"] = blocker
        return result

    # --- Tool: cancel_appointment (two steps: preview, then cancel) ------------------

    def preview_cancellation(self, reference: str, contact_number: str) -> tuple[dict[str, Any], dict[str, Any]]:
        """Validate without writing. Returns (canonical cancellation, summary for the customer)."""
        row = self._find_appointment(reference, contact_number)
        self._ensure_changeable(row)
        booking = self._booking_from_row(row)
        # The current slot is part of the canonical form, so a cancellation confirmed
        # for one slot can't go through after the appointment has moved.
        canonical = {"reference": row["reference"], **_slot(booking)}
        summary = {
            "action": "cancel appointment",
            "appointment_reference": row["reference"],
            **self._summary(booking, self._doctor(booking["doctor_id"])),
        }
        return canonical, summary

    def cancel(self, reference: str, contact_number: str) -> dict[str, Any]:
        with self._db.transaction() as conn:
            canonical, summary = self.preview_cancellation(reference, contact_number)
            conn.execute(
                "UPDATE appointments SET status = 'cancelled' WHERE reference = ? AND status = 'confirmed'",
                (canonical["reference"],),
            )
        summary.pop("action")
        return {"status": "CANCELLED", "appointment_reference": canonical["reference"], "appointment": summary}

    # --- Tool: reschedule_appointment (two steps: preview, then move) ----------------

    def preview_reschedule(
        self, reference: str, contact_number: str, doctor_id: str, date: str, time: str
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Validate without writing. Returns (canonical change, summary for the customer)."""
        row = self._find_appointment(reference, contact_number)
        self._ensure_changeable(row)
        current = self._booking_from_row(row)
        new_slot = {
            "doctor_id": (doctor_id or "").strip().upper(),
            "date": parse_date(date, "date").isoformat(),
            "time": hhmm(parse_time(time, "time")),
        }
        if new_slot == _slot(current):
            raise BackendError("NO_CHANGE", "The appointment is already with that doctor at that date and time.")
        # The same checks as a new booking, for the same patient and department.
        booking, doc = self._validate_booking(
            current["patient_name"], current["contact_number"], current["department"],
            doctor_id, date, time, exclude_reference=row["reference"],
        )
        before = self._summary(current, self._doctor(current["doctor_id"]))
        after = self._summary(booking, doc)
        canonical = {"reference": row["reference"], "from": _slot(current), "to": _slot(booking)}
        summary = {
            "action": "reschedule appointment",
            "appointment_reference": row["reference"],
            "patient_name": current["patient_name"],
            "department": current["department"],
            "current": {k: before[k] for k in ("doctor_name", "date", "time")},
            "new": {k: after[k] for k in ("doctor_name", "date", "time", "consultation_fee")},
        }
        return canonical, summary

    def reschedule(
        self, reference: str, contact_number: str, doctor_id: str, date: str, time: str
    ) -> dict[str, Any]:
        with self._db.transaction() as conn:
            # Re-validate under the write lock: the new slot may have gone since the preview.
            canonical, summary = self.preview_reschedule(reference, contact_number, doctor_id, date, time)
            new = canonical["to"]
            try:
                conn.execute(
                    "UPDATE appointments SET doctor_id = ?, appt_date = ?, appt_time = ?"
                    " WHERE reference = ? AND status = 'confirmed'",
                    (new["doctor_id"], new["date"], new["time"], canonical["reference"]),
                )
            except sqlite3.IntegrityError:
                raise BackendError("SLOT_UNAVAILABLE", "That slot was just taken. Please choose another time.") from None
        return {
            "status": "RESCHEDULED",
            "appointment_reference": canonical["reference"],
            "previous": summary["current"],
            "appointment": {"patient_name": summary["patient_name"], "department": summary["department"], **summary["new"]},
        }

    # --- Helpers ---------------------------------------------------------------

    def departments(self) -> list[str]:
        return [r["department"] for r in self._db.query("SELECT DISTINCT department FROM doctors ORDER BY department")]

    def _resolve_department(self, value: str) -> str:
        key = " ".join((value or "").split()).lower()
        departments = self.departments()
        for dept in departments:
            if dept.lower() == key:
                return dept
        if key in self._aliases and self._aliases[key] in departments:
            return self._aliases[key]
        raise BackendError(
            "UNSUPPORTED_DEPARTMENT",
            f"The clinic does not offer '{value}' appointments.",
            supported_departments=departments,
        )

    def _all_doctors(self) -> list[Doctor]:
        return [Doctor.from_row(r) for r in self._db.query("SELECT * FROM doctors ORDER BY department, name")]

    def _doctors_in(self, department: str) -> list[Doctor]:
        rows = self._db.query("SELECT * FROM doctors WHERE department = ? ORDER BY name", (department,))
        return [Doctor.from_row(r) for r in rows]

    def _doctor(self, doctor_id: str) -> Doctor:
        rows = self._db.query("SELECT * FROM doctors WHERE doctor_id = ?", ((doctor_id or "").strip().upper(),))
        if not rows:
            raise BackendError(
                "DOCTOR_NOT_FOUND",
                f"No doctor with ID '{doctor_id}'. Use the doctor_id values returned by the availability or doctor tools.",
            )
        return Doctor.from_row(rows[0])

    def _candidate_doctors(self, department: str, doctor_id: str | None) -> list[Doctor]:
        if not doctor_id:
            return self._doctors_in(department)
        doc = self._doctor(doctor_id)
        if doc.department != department:
            raise BackendError(
                "DOCTOR_DEPARTMENT_MISMATCH",
                f"{doc.name} works in {doc.department}, not {department}.",
                doctor_department=doc.department,
            )
        return [doc]

    def _validate_day(self, day: dt.date) -> dt.date:
        today = self._clock().date()
        if day < today:
            raise BackendError("DATE_IN_PAST", f"{long_date(day)} is in the past.", today=today.isoformat())
        last = today + dt.timedelta(days=BOOKING_WINDOW_DAYS)
        if day > last:
            raise BackendError(
                "DATE_TOO_FAR",
                f"Appointments can be booked up to {BOOKING_WINDOW_DAYS} days ahead (until {long_date(last)}).",
            )
        if day.weekday() in CLOSED_WEEKDAYS:
            next_open = day + dt.timedelta(days=1)
            while next_open.weekday() in CLOSED_WEEKDAYS:
                next_open += dt.timedelta(days=1)
            raise BackendError(
                "CLINIC_CLOSED",
                f"The clinic is closed on {WEEKDAY_NAMES[day.weekday()]}s.",
                next_open_date=next_open.isoformat(),
            )
        return day

    def _free_slots(self, doc: Doctor, day: dt.date) -> list[dt.time]:
        booked = {
            r["appt_time"]
            for r in self._db.query(
                "SELECT appt_time FROM appointments WHERE doctor_id = ? AND appt_date = ? AND status = 'confirmed'",
                (doc.doctor_id, day.isoformat()),
            )
        }
        now = self._clock()
        earliest = now + dt.timedelta(minutes=MIN_NOTICE_MINUTES)
        return [
            t
            for t in doc.slot_times()
            if hhmm(t) not in booked
            and not self._simulated_busy(doc, day, t)
            and dt.datetime.combine(day, t, tzinfo=now.tzinfo) >= earliest
        ]

    def _simulated_busy(self, doc: Doctor, day: dt.date, t: dt.time) -> bool:
        if self._occupancy <= 0:
            return False
        digest = hashlib.sha256(f"{doc.doctor_id}|{day.isoformat()}|{hhmm(t)}".encode()).digest()
        return int.from_bytes(digest[:4], "big") / 2**32 < self._occupancy

    @staticmethod
    def _closest(free: list[tuple[Doctor, dt.time]], wanted: dt.time, limit: int = 4) -> list[dict[str, str]]:
        ranked = sorted(free, key=lambda item: (abs(minutes(item[1]) - minutes(wanted)), minutes(item[1])))
        return [{"doctor_id": d.doctor_id, "doctor_name": d.name, "time": hhmm(t)} for d, t in ranked[:limit]]

    def _next_available(self, doctors: list[Doctor], day: dt.date) -> dict[str, Any] | None:
        last = self._clock().date() + dt.timedelta(days=BOOKING_WINDOW_DAYS)
        for offset in range(1, NEXT_AVAILABLE_SEARCH_DAYS + 1):
            candidate = day + dt.timedelta(days=offset)
            if candidate > last:
                break
            if candidate.weekday() in CLOSED_WEEKDAYS:
                continue
            options = []
            for doc in doctors:
                slots = self._free_slots(doc, candidate) if doc.works_on(candidate) else []
                if slots:
                    options.append(
                        {"doctor_id": doc.doctor_id, "doctor_name": doc.name, "first_free_slots": [hhmm(t) for t in slots[:4]]}
                    )
            if options:
                return {"date": candidate.isoformat(), "day_of_week": WEEKDAY_NAMES[candidate.weekday()], "doctors": options}
        return None

    def _find_appointment(self, reference: str, contact_number: str) -> sqlite3.Row:
        """The appointment with this reference, if it was booked with this contact number.

        A wrong reference and a wrong number give the same error, so a lookup
        never reveals whether a reference exists.
        """
        phone = normalize_phone(contact_number, "contact_number")
        rows = self._db.query(
            "SELECT * FROM appointments WHERE reference = ? AND contact_number = ?",
            (clean_reference(reference), phone),
        )
        if not rows:
            raise BackendError(
                "APPOINTMENT_NOT_FOUND",
                "No appointment matches that reference number and contact number.",
            )
        return rows[0]

    @staticmethod
    def _booking_from_row(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "patient_name": row["patient_name"],
            "contact_number": row["contact_number"],
            "department": row["department"],
            "doctor_id": row["doctor_id"],
            "date": row["appt_date"],
            "time": row["appt_time"],
        }

    def _change_blocker(self, row: sqlite3.Row) -> str | None:
        """Why this appointment can no longer be rescheduled or cancelled, or None if it can."""
        if row["status"] != "confirmed":
            return "This appointment has been cancelled."
        now = self._clock()
        start = dt.datetime.combine(
            dt.date.fromisoformat(row["appt_date"]), dt.time.fromisoformat(row["appt_time"]), tzinfo=now.tzinfo
        )
        if start <= now:
            return "This appointment's time has already passed."
        if start < now + dt.timedelta(minutes=MIN_NOTICE_MINUTES):
            return (
                f"Appointments can only be rescheduled or cancelled up to {MIN_NOTICE_MINUTES} minutes "
                "before they start."
            )
        return None

    def _ensure_changeable(self, row: sqlite3.Row) -> None:
        blocker = self._change_blocker(row)
        if blocker:
            raise BackendError("APPOINTMENT_NOT_CHANGEABLE", blocker)

    def _validate_booking(
        self,
        patient_name: str,
        contact_number: str,
        department: str,
        doctor_id: str,
        date: str,
        time: str,
        *,
        exclude_reference: str | None = None,
    ) -> tuple[dict[str, Any], Doctor]:
        """Check a booking. exclude_reference: an appointment being moved, which
        doesn't count as a duplicate of its own new slot."""
        name = clean_name(patient_name, "patient_name")
        phone = normalize_phone(contact_number, "contact_number")
        dept = self._resolve_department(department)
        doc = self._candidate_doctors(dept, doctor_id)[0]
        day = self._validate_day(parse_date(date, "date"))
        slot = parse_time(time, "time")

        if not doc.works_on(day):
            raise BackendError(
                "DOCTOR_UNAVAILABLE",
                f"{doc.name} does not consult on {WEEKDAY_NAMES[day.weekday()]}s (consults {doc.consulting_days()}).",
            )
        if slot not in doc.slot_times():
            raise BackendError(
                "INVALID_SLOT",
                f"{time_12h(slot)} is not one of {doc.name}'s appointment times "
                f"({doc.consulting_hours()}, every {SLOT_MINUTES} minutes).",
            )
        if slot not in self._free_slots(doc, day):
            free_in_department = [
                (d, t) for d in self._doctors_in(dept) if d.works_on(day) for t in self._free_slots(d, day)
            ]
            raise BackendError(
                "SLOT_UNAVAILABLE",
                f"{doc.name} is not available at {time_12h(slot)} on {long_date(day)}.",
                closest_alternatives=self._closest(free_in_department, slot),
            )
        self._reject_duplicate(name, phone, dept, day, slot, exclude_reference)
        booking = {
            "patient_name": name,
            "contact_number": phone,
            "department": dept,
            "doctor_id": doc.doctor_id,
            "date": day.isoformat(),
            "time": hhmm(slot),
        }
        return booking, doc

    def _reject_duplicate(
        self, name: str, phone: str, dept: str, day: dt.date, slot: dt.time, exclude_reference: str | None = None
    ) -> None:
        rows = self._db.query(
            "SELECT a.department, a.appt_time, d.name AS doctor_name FROM appointments a"
            " JOIN doctors d ON d.doctor_id = a.doctor_id"
            " WHERE a.status = 'confirmed' AND a.contact_number = ? AND lower(a.patient_name) = lower(?)"
            " AND a.appt_date = ? AND a.reference IS NOT ?",
            (phone, name, day.isoformat(), exclude_reference),
        )
        for row in rows:
            if row["department"] == dept or row["appt_time"] == hhmm(slot):
                existing = dt.time.fromisoformat(row["appt_time"])
                raise BackendError(
                    "DUPLICATE_BOOKING",
                    f"{name} already has a {row['department']} appointment with {row['doctor_name']} "
                    f"at {time_12h(existing)} on {long_date(day)}.",
                )

    @staticmethod
    def _summary(booking: dict[str, Any], doc: Doctor) -> dict[str, Any]:
        return {
            "patient_name": booking["patient_name"],
            "contact_number": booking["contact_number"],
            "department": booking["department"],
            "doctor_name": doc.name,
            "date": long_date(dt.date.fromisoformat(booking["date"])),
            "time": time_12h(dt.time.fromisoformat(booking["time"])),
            "consultation_fee": inr(doc.consultation_fee * 100),
        }


def _slot(booking: dict[str, Any]) -> dict[str, str]:
    return {"doctor_id": booking["doctor_id"], "date": booking["date"], "time": booking["time"]}
