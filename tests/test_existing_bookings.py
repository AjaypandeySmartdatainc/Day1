"""Looking up, rescheduling and cancelling appointments and orders that already exist."""

from __future__ import annotations

import datetime as dt
import json

import pytest

from conftest import IST, NOW, TOMORROW, FakeClient, response, text, thinking, tool_use

from booking_agent.agent import BookingAgent
from booking_agent.config import Settings
from booking_agent.tools import TOOL_DEFINITIONS

PHONE = "98765 43210"
MONDAY = "2026-12-14"


def call(executor, tool, **args):
    outcome = executor.execute(tool, args)
    return outcome, json.loads(outcome.content)


def submit(executor, tool, **args):
    """Run a write tool the way a conversation does: summary, customer replies, submit."""
    outcome, data = call(executor, tool, **args)
    assert outcome.status == "confirmation_required", data
    executor.begin_user_turn()
    outcome, data = call(executor, tool, **args)
    assert outcome.status == "confirmed", data
    return data


def book(executor, time="11:00", date=TOMORROW, doctor_id="DOC-GEN-01", name="Asha Verma", phone=PHONE):
    data = submit(
        executor, "book_appointment", patient_name=name, contact_number=phone,
        department="General Medicine", doctor_id=doctor_id, date=date, time=time,
    )
    return data["appointment_reference"]


def free_slots(executor, doctor_id, date=TOMORROW):
    _, data = call(executor, "check_appointment_availability", department="General Medicine", date=date, doctor_id=doctor_id)
    return data["doctors"][0]["available_slots"]


def place_order(executor, florist, delivery_date=TOMORROW, quantity=10):
    total = florist.calculate_total("FL-ROSE", "red", quantity, "Mumbai", delivery_date)["total_inr"]
    data = submit(
        executor, "place_flower_order", customer_name="Ravi Kumar", contact_number=PHONE,
        product_id="FL-ROSE", color="red", quantity=quantity, delivery_date=delivery_date,
        delivery_address="Flat 4B, Sea View Apartments, Bandra West 400050", delivery_city="Mumbai",
        recipient_name="Priya Kumar", quoted_total=total,
    )
    return data["order_reference"]


def rose_stock(executor):
    _, data = call(executor, "check_flower_stock", product_id="FL-ROSE", color="red", quantity=1)
    return data["available_quantity"]


# --- Appointments -----------------------------------------------------------------


def test_appointment_lookup_needs_the_matching_phone_number(executor):
    ref = book(executor)

    outcome, data = call(executor, "get_appointment_details", reference=f" {ref.lower()} ", contact_number="+91 98765-43210")
    assert outcome.status == "ok"
    assert data["appointment_reference"] == ref
    assert data["status"] == "confirmed"
    assert (data["doctor_name"], data["time_24h"], data["time"]) == ("Dr. Ananya Rao", "11:00", "11:00 AM")
    assert data["can_cancel"] and data["can_reschedule"]

    _, wrong_phone = call(executor, "get_appointment_details", reference=ref, contact_number="9123456789")
    _, wrong_ref = call(executor, "get_appointment_details", reference="APT-20261212-000000", contact_number=PHONE)
    assert wrong_phone["error_code"] == wrong_ref["error_code"] == "APPOINTMENT_NOT_FOUND"
    assert wrong_phone["message"] == wrong_ref["message"]  # doesn't reveal which part was wrong


def test_cancel_appointment_waits_for_the_customer_and_frees_the_slot(executor):
    ref = book(executor)
    assert "11:00" not in free_slots(executor, "DOC-GEN-01")

    outcome, data = call(executor, "cancel_appointment", reference=ref, contact_number=PHONE)
    assert outcome.status == "confirmation_required"
    assert data["summary"]["action"] == "cancel appointment"
    # Calling again before the customer has replied still doesn't cancel.
    outcome, _ = call(executor, "cancel_appointment", reference=ref, contact_number=PHONE)
    assert outcome.status == "confirmation_required"

    executor.begin_user_turn()
    outcome, data = call(executor, "cancel_appointment", reference=ref, contact_number=PHONE)
    assert outcome.status == "confirmed"
    assert data["status"] == "CANCELLED"
    assert "11:00" in free_slots(executor, "DOC-GEN-01")

    _, details = call(executor, "get_appointment_details", reference=ref, contact_number=PHONE)
    assert details["status"] == "cancelled"
    assert not details["can_cancel"]
    _, again = call(executor, "cancel_appointment", reference=ref, contact_number=PHONE)
    assert again["error_code"] == "APPOINTMENT_NOT_CHANGEABLE"


def test_reschedule_keeps_the_reference_and_moves_the_slot(executor):
    ref = book(executor, time="11:00")

    # Same patient, department and day: not a duplicate of itself.
    data = submit(executor, "reschedule_appointment", reference=ref, contact_number=PHONE,
                  doctor_id="DOC-GEN-01", date=TOMORROW, time="15:00")
    assert data["status"] == "RESCHEDULED"
    assert data["appointment_reference"] == ref
    assert data["previous"]["time"] == "11:00 AM"
    assert data["appointment"]["time"] == "3:00 PM"

    slots = free_slots(executor, "DOC-GEN-01")
    assert "11:00" in slots and "15:00" not in slots
    _, details = call(executor, "get_appointment_details", reference=ref, contact_number=PHONE)
    assert (details["date_iso"], details["time_24h"]) == (TOMORROW, "15:00")


def test_reschedule_to_another_doctor_in_the_department(executor):
    ref = book(executor)
    data = submit(executor, "reschedule_appointment", reference=ref, contact_number=PHONE,
                  doctor_id="DOC-GEN-02", date=MONDAY, time="10:00")
    assert data["appointment"]["doctor_name"] == "Dr. Vikram Shah"
    assert "10:00" not in free_slots(executor, "DOC-GEN-02", MONDAY)
    assert "11:00" in free_slots(executor, "DOC-GEN-01")


def test_reschedule_rejects_bad_targets(executor):
    ref = book(executor, time="11:00")
    book(executor, time="12:00", name="Someone Else", phone="9000000001")
    args = {"reference": ref, "contact_number": PHONE, "doctor_id": "DOC-GEN-01", "date": TOMORROW}

    _, same = call(executor, "reschedule_appointment", **args, time="11:00")
    assert same["error_code"] == "NO_CHANGE"
    _, taken = call(executor, "reschedule_appointment", **args, time="12:00")
    assert taken["error_code"] == "SLOT_UNAVAILABLE"
    _, other_dept = call(executor, "reschedule_appointment", **{**args, "doctor_id": "DOC-DEN-01"}, time="10:00")
    assert other_dept["error_code"] == "DOCTOR_DEPARTMENT_MISMATCH"
    _, sunday = call(executor, "reschedule_appointment", **{**args, "date": "2026-12-13"}, time="10:00")
    assert sunday["error_code"] == "CLINIC_CLOSED"


def test_a_cancellation_shown_for_the_old_slot_cannot_go_through_after_a_reschedule(executor):
    ref = book(executor, time="11:00")
    outcome, _ = call(executor, "cancel_appointment", reference=ref, contact_number=PHONE)
    assert outcome.status == "confirmation_required"

    # The customer chose to move it instead.
    executor.begin_user_turn()
    submit(executor, "reschedule_appointment", reference=ref, contact_number=PHONE,
           doctor_id="DOC-GEN-01", date=TOMORROW, time="15:00")

    outcome, _ = call(executor, "cancel_appointment", reference=ref, contact_number=PHONE)
    assert outcome.status == "confirmation_required"  # a fresh summary, not a cancellation
    _, details = call(executor, "get_appointment_details", reference=ref, contact_number=PHONE)
    assert details["status"] == "confirmed"


def test_no_changes_shortly_before_or_after_the_appointment(executor, clock):
    ref = book(executor, time="11:00")

    clock.now = dt.datetime(2026, 12, 12, 10, 45, tzinfo=IST)
    _, details = call(executor, "get_appointment_details", reference=ref, contact_number=PHONE)
    assert not details["can_reschedule"]
    assert "30 minutes" in details["cannot_change_reason"]
    _, data = call(executor, "cancel_appointment", reference=ref, contact_number=PHONE)
    assert data["error_code"] == "APPOINTMENT_NOT_CHANGEABLE"

    clock.now = dt.datetime(2026, 12, 12, 11, 30, tzinfo=IST)
    _, details = call(executor, "get_appointment_details", reference=ref, contact_number=PHONE)
    assert "already passed" in details["cannot_change_reason"]


# --- Flower orders ----------------------------------------------------------------


def test_order_lookup_and_cancellation_restores_stock(executor, florist):
    before = rose_stock(executor)
    ref = place_order(executor, florist)
    assert rose_stock(executor) == before - 10

    outcome, details = call(executor, "get_order_details", reference=ref.lower(), contact_number=PHONE)
    assert outcome.status == "ok"
    assert (details["status"], details["item"], details["recipient_name"]) == ("placed", "10 x Rose (red)", "Priya Kumar")
    assert details["can_cancel"]

    _, wrong_phone = call(executor, "get_order_details", reference=ref, contact_number="9123456789")
    assert wrong_phone["error_code"] == "ORDER_NOT_FOUND"

    data = submit(executor, "cancel_flower_order", reference=ref, contact_number=PHONE)
    assert data["status"] == "CANCELLED"
    assert rose_stock(executor) == before

    _, details = call(executor, "get_order_details", reference=ref, contact_number=PHONE)
    assert details["status"] == "cancelled"
    _, again = call(executor, "cancel_flower_order", reference=ref, contact_number=PHONE)
    assert again["error_code"] == "ORDER_NOT_CANCELLABLE"


def test_orders_cannot_be_cancelled_on_the_delivery_day(executor, florist, clock):
    today_ref = place_order(executor, florist, delivery_date=NOW.date().isoformat())
    _, details = call(executor, "get_order_details", reference=today_ref, contact_number=PHONE)
    assert not details["can_cancel"]
    assert "day before" in details["cannot_cancel_reason"]

    tomorrow_ref = place_order(executor, florist, delivery_date=TOMORROW, quantity=5)
    clock.now = dt.datetime(2026, 12, 12, 8, 0, tzinfo=IST)
    _, data = call(executor, "cancel_flower_order", reference=tomorrow_ref, contact_number=PHONE)
    assert data["error_code"] == "ORDER_NOT_CANCELLABLE"


# --- Tool definitions and the agent loop -------------------------------------------


def test_tool_schemas_are_consistent():
    for tool in TOOL_DEFINITIONS:
        schema = tool["input_schema"]
        assert set(schema["required"]) <= set(schema["properties"]), tool["name"]


def test_agent_cancels_only_after_the_customer_confirms(executor):
    ref = book(executor)
    args = {"reference": ref, "contact_number": PHONE}
    client = FakeClient([
        response(thinking(), tool_use("t1", "cancel_appointment", args), stop_reason="tool_use"),
        response(text("Here are the details. Shall I cancel it?")),
        response(thinking(), tool_use("t2", "cancel_appointment", args), stop_reason="tool_use"),
        response(text("Done, it's cancelled.")),
    ])
    agent = BookingAgent(client, executor, Settings(), now=NOW)

    agent.reply(f"Please cancel {ref}, my number is {PHONE}")
    first_result = json.loads(client.beta.messages.requests[1]["messages"][-1]["content"][0]["content"])
    assert first_result["status"] == "CONFIRMATION_REQUIRED"

    assert agent.reply("Yes") == "Done, it's cancelled."
    second_result = json.loads(client.beta.messages.requests[3]["messages"][-1]["content"][0]["content"])
    assert second_result["status"] == "CANCELLED"


def test_claude_agent_shows_a_lost_summary_again(executor):
    args = {
        "patient_name": "Ravi Kumar", "contact_number": PHONE, "department": "Dentistry",
        "doctor_id": "DOC-DEN-01", "date": MONDAY, "time": "10:00",
    }
    client = FakeClient([
        response(thinking(), tool_use("t1", "book_appointment", args), stop_reason="tool_use"),
        ConnectionError("overloaded"),
        response(thinking(), tool_use("t2", "book_appointment", args), stop_reason="tool_use"),
        response(text("Here are the details again. Shall I book it?")),
    ])
    agent = BookingAgent(client, executor, Settings(), now=NOW)
    with pytest.raises(ConnectionError):
        agent.reply("Book a dentist on Monday at 10 for Ravi Kumar")
    agent.reply("Yes, please book it")
    result = json.loads(client.beta.messages.requests[3]["messages"][-1]["content"][0]["content"])
    assert result["status"] == "CONFIRMATION_REQUIRED"
