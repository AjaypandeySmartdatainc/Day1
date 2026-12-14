"""LangChain @tool definitions for interactive disambiguation, slot collection, availability checks, weather, and booking."""

import json
from typing import Any, Optional

from langchain.tools import ToolRuntime, tool
from langchain_core.messages import ToolMessage
from langgraph.types import Command, interrupt
from pydantic import BaseModel, Field

from agent.db import get_database
from agent.helpers import (
    CANCEL_PHRASES,
    MAX_CLARIFICATION_ATTEMPTS,
    MAX_SLOT_ATTEMPTS,
    append_tool_name,
    extract_ids,
    format_flight_summary,
    format_slot_prompt,
    validate_domain_slots,
)
from agent.schemas import DOMAIN_REGISTRY, SUPPORTED_INTENTS, SlotEntry
from agent.services import (
    book_clinical_appointment,
    book_flight,
    book_hotel_room,
    fetch_weather,
    search_web_clinical_options,
    search_web_flights,
    search_web_hotels,
)


class RequestSlotsInput(BaseModel):
    """Input schema for request_slots_tool."""

    intent: str = Field(
        description="Active domain intent: hotel_booking, clinical_appointment, flight_booking, or weather."
    )
    known_slots: list[SlotEntry] = Field(
        default_factory=list,
        description="Slot key-value pairs already provided by the user.",
    )


def _tool_message(runtime: ToolRuntime, payload: Any) -> ToolMessage:
    content = payload if isinstance(payload, str) else json.dumps(payload, default=str)
    return ToolMessage(
        content=content,
        tool_call_id=runtime.tool_call_id,
        name=getattr(runtime, "tool_name", None) or None,
    )


def _save_search_record(
    runtime: ToolRuntime,
    domain: str,
    slots: dict[str, Any],
    summary: str,
    result: dict[str, Any],
) -> None:
    thread_id, user_id = extract_ids(runtime.config)
    get_database().save_search_history(
        domain=domain,
        query=slots,
        result_summary=summary,
        result=result,
        thread_id=thread_id,
        user_id=user_id,
    )


@tool
def greet_user_tool(runtime: ToolRuntime) -> Command:
    """Greet the user, explain supported capabilities, and wait for their actual request."""
    greeting_msg = (
        "Hello! Nice to meet you. How can I help you today?\n"
        "I can help you book a **hotel room**, a **clinical appointment**, "
        "or a **flight**—or check the **live weather** anywhere."
    )
    user_reply = interrupt({"type": "greeting", "question": greeting_msg})
    return Command(
        update={
            "intent": "greeting",
            "messages": [
                ToolMessage(
                    content=f"Greeted user. User replied: {user_reply}",
                    tool_call_id=runtime.tool_call_id,
                    name="greet_user_tool",
                )
            ],
        }
    )


@tool
def clarify_intent_tool(candidate_intents: list[str], runtime: ToolRuntime) -> Command:
    """Ask the user to clarify which booking domain they need when a request is ambiguous."""
    attempts = int(runtime.state.get("clarification_attempts") or 0)
    if attempts >= MAX_CLARIFICATION_ATTEMPTS:
        msg = (
            "I'm still unsure which type of booking you need. "
            "Please start over and specify whether you'd like a hotel room, "
            "clinical appointment, or flight."
        )
        return Command(
            update={
                "intent": "ambiguous",
                "booking_status": "cancelled",
                "final_response": msg,
                "messages": [
                    ToolMessage(
                        content=msg,
                        tool_call_id=runtime.tool_call_id,
                        name="clarify_intent_tool",
                    )
                ],
            }
        )

    candidates = [c for c in candidate_intents if c in DOMAIN_REGISTRY] or list(SUPPORTED_INTENTS)
    option_lines = [
        f"- **{DOMAIN_REGISTRY[c].display_name}**: {DOMAIN_REGISTRY[c].description}"
        for c in candidates
    ]
    question = (
        "I can help with a few different types of bookings. "
        "Could you clarify which one you need?\n" + "\n".join(option_lines)
    )
    user_reply = interrupt(
        {
            "type": "intent_clarification",
            "question": question,
            "options": [
                {"intent": c, "label": DOMAIN_REGISTRY[c].display_name}
                for c in candidates
            ],
        }
    )
    return Command(
        update={
            "intent": "ambiguous",
            "candidate_intents": candidates,
            "clarification_attempts": attempts + 1,
            "messages": [
                ToolMessage(
                    content=f"User clarified: {user_reply}",
                    tool_call_id=runtime.tool_call_id,
                    name="clarify_intent_tool",
                )
            ],
        }
    )


@tool(args_schema=RequestSlotsInput)
def request_slots_tool(
    intent: str,
    runtime: ToolRuntime,
    known_slots: list[SlotEntry] | None = None,
) -> Command:
    """Validate provided slots and prompt the user for any missing or invalid details."""
    if intent not in DOMAIN_REGISTRY:
        return Command(
            update={
                "messages": [
                    ToolMessage(
                        content=f"Unsupported domain '{intent}'. Supported domains: {list(DOMAIN_REGISTRY)}",
                        tool_call_id=runtime.tool_call_id,
                        name="request_slots_tool",
                    )
                ]
            }
        )

    incoming = {entry.name: entry.value for entry in (known_slots or [])}
    prev_intent = runtime.state.get("intent")
    prev_slots = dict(runtime.state.get("slots") or {})
    slots, missing, errors, switched_domain = validate_domain_slots(
        intent,
        incoming,
        prev_intent=prev_intent,
        prev_slots=prev_slots,
    )

    attempts = 0 if switched_domain else int(runtime.state.get("slot_attempts") or 0)
    updates: dict[str, Any] = {
        "intent": intent,
        "slots": slots,
        "missing_slots": missing,
        "slot_errors": errors,
    }
    if switched_domain:
        updates["availability_info"] = None
        updates["flight_options"] = []
        updates["hotel_options"] = []
        updates["slot_attempts"] = 0

    if not missing and not errors:
        updates["messages"] = [
            ToolMessage(
                content=f"All required slots for {intent} are valid: {json.dumps(slots)}. Proceed to availability/weather check.",
                tool_call_id=runtime.tool_call_id,
                name="request_slots_tool",
            )
        ]
        return Command(update=updates)

    if attempts >= MAX_SLOT_ATTEMPTS:
        msg = (
            "I'm having trouble collecting all the required details. "
            "Please start a fresh conversation when you're ready to try again."
        )
        updates["booking_status"] = "cancelled"
        updates["final_response"] = msg
        updates["messages"] = [
            ToolMessage(
                content=msg,
                tool_call_id=runtime.tool_call_id,
                name="request_slots_tool",
            )
        ]
        return Command(update=updates)

    question, batch, tap_controls = format_slot_prompt(intent, missing, errors, slots)
    payload: dict[str, Any] = {
        "type": "slot_filling",
        "intent": intent,
        "missing_slots": batch,
        "question": question,
    }
    if tap_controls:
        payload["tap_controls"] = tap_controls

    user_reply = interrupt(payload)
    reply_str = str(user_reply).strip()
    if reply_str.lower() in CANCEL_PHRASES:
        msg = "No problem—your booking request has been cancelled."
        updates["booking_status"] = "cancelled"
        updates["final_response"] = msg
        updates["messages"] = [
            ToolMessage(
                content=msg,
                tool_call_id=runtime.tool_call_id,
                name="request_slots_tool",
            )
        ]
        return Command(update=updates)

    updates["slot_attempts"] = attempts + 1
    updates["messages"] = [
        ToolMessage(
            content=(
                f"User replied for {batch}: {reply_str}. "
                f"Current validated slots (preserve unless changed): {json.dumps(slots)}"
            ),
            tool_call_id=runtime.tool_call_id,
            name="request_slots_tool",
        )
    ]
    return Command(update=updates)


@tool
def cancel_request_tool(runtime: ToolRuntime) -> Command:
    """Cancel the current booking request when the user asks to stop or abort."""
    msg = "No problem—your booking request has been cancelled."
    return Command(
        update={
            "booking_status": "cancelled",
            "final_response": msg,
            "messages": [
                ToolMessage(
                    content=msg,
                    tool_call_id=runtime.tool_call_id,
                    name="cancel_request_tool",
                )
            ],
        }
    )


@tool
def check_hotel_availability(
    location: str,
    check_in_date: str,
    check_out_date: str,
    guests: int,
    runtime: ToolRuntime,
    preference: str = "Popular",
) -> Command:
    """Search the web for hotels and return ranked options with prices and booking links."""
    result = search_web_hotels(
        location=location,
        check_in_date=check_in_date,
        check_out_date=check_out_date,
        guests=guests,
        preference=preference,
    )
    slots = {
        **(runtime.state.get("slots") or {}),
        "location": location,
        "check_in_date": check_in_date,
        "check_out_date": check_out_date,
        "guests": guests,
        "preference": preference,
    }
    _save_search_record(
        runtime,
        "hotel_booking",
        slots,
        str(result.get("note") or "Executed check_hotel_availability"),
        result,
    )
    tools_used = append_tool_name(runtime.state.get("tools_used"), "check_hotel_availability")
    hotels = result.get("hotels") or []
    return Command(
        update={
            "intent": "hotel_booking",
            "slots": slots,
            "missing_slots": [],
            "slot_errors": {},
            "availability_info": result,
            "hotel_options": hotels,
            "booking_status": "selecting_hotel" if hotels and not slots.get("selected_hotel") else "collecting",
            "tools_used": tools_used,
            "messages": [
                ToolMessage(
                    content=json.dumps(result, default=str),
                    tool_call_id=runtime.tool_call_id,
                    name="check_hotel_availability",
                )
            ],
        }
    )


@tool
def find_clinical_slots(
    specialty_or_doctor: str,
    preferred_date: str,
    runtime: ToolRuntime,
    reason: Optional[str] = None,
    clinic_location: Optional[str] = None,
    time_preference: str = "any available",
    patient_name: Optional[str] = None,
) -> Command:
    """Search the web for doctors, hospitals, and disease information, and return ranked options with links."""
    result = search_web_clinical_options(
        specialty_or_doctor=specialty_or_doctor,
        preferred_date=preferred_date,
        reason=reason,
        location=clinic_location,
        time_preference=time_preference,
    )
    slots = {
        **(runtime.state.get("slots") or {}),
        "specialty_or_doctor": specialty_or_doctor,
        "preferred_date": preferred_date,
        "time_preference": time_preference,
    }
    if reason:
        slots["reason"] = reason
    if clinic_location:
        slots["clinic_location"] = clinic_location
    if patient_name:
        slots["patient_name"] = patient_name

    _save_search_record(
        runtime,
        "clinical_appointment",
        slots,
        str(result.get("note") or "Executed find_clinical_slots"),
        result,
    )
    tools_used = append_tool_name(runtime.state.get("tools_used"), "find_clinical_slots")
    return Command(
        update={
            "intent": "clinical_appointment",
            "slots": slots,
            "missing_slots": [],
            "slot_errors": {},
            "availability_info": result,
            "tools_used": tools_used,
            "messages": [
                ToolMessage(
                    content=json.dumps(result, default=str),
                    tool_call_id=runtime.tool_call_id,
                    name="find_clinical_slots",
                )
            ],
        }
    )


@tool
def search_flights_tool(
    origin: str,
    destination: str,
    departure_date: str,
    runtime: ToolRuntime,
    cabin_class: str = "Economy",
    preference: str = "Cheapest",
    passengers: int = 1,
) -> Command:
    """Search the web for flights matching route, date, cabin class, and priority (Cheapest/Popular/Fastest/Direct)."""
    result = search_web_flights(
        origin=origin,
        destination=destination,
        departure_date=departure_date,
        cabin_class=cabin_class,
        preference=preference,
        passengers=passengers,
    )
    slots = {
        **(runtime.state.get("slots") or {}),
        "origin": origin,
        "destination": destination,
        "departure_date": departure_date,
        "cabin_class": cabin_class,
        "preference": preference,
        "passengers": passengers,
    }
    _save_search_record(
        runtime,
        "flight_booking",
        slots,
        str(result.get("note") or "Executed search_flights_tool"),
        result,
    )
    flights = result.get("flights") or []
    summary = format_flight_summary(slots, result)
    tools_used = append_tool_name(runtime.state.get("tools_used"), "search_flights_tool")
    return Command(
        update={
            "intent": "flight_booking",
            "slots": slots,
            "missing_slots": [],
            "slot_errors": {},
            "availability_info": result,
            "flight_options": flights,
            "tools_used": tools_used,
            "booking_status": "completed",
            "booking_result": {
                "domain": "Flight Search",
                "status": "links_ready",
                "summary": summary,
                "flights": flights,
                "web_sources": result.get("web_sources") or [],
            },
            "final_response": summary,
            "messages": [
                ToolMessage(
                    content=json.dumps(result, default=str),
                    tool_call_id=runtime.tool_call_id,
                    name="search_flights_tool",
                )
            ],
        }
    )


@tool
def get_weather_tool(
    location: str,
    runtime: ToolRuntime,
    date: Optional[str] = None,
) -> Command:
    """Get live weather conditions and daily forecast for a city or location."""
    result = fetch_weather(location=location, target_date=date)
    slots: dict[str, Any] = {"location": location}
    if date:
        slots["date"] = date
    summary = result.get("summary") or "Weather check completed."
    _save_search_record(runtime, "weather", slots, summary, result)
    tools_used = append_tool_name(runtime.state.get("tools_used"), "get_weather_tool")
    return Command(
        update={
            "intent": "weather",
            "slots": slots,
            "missing_slots": [],
            "slot_errors": {},
            "tools_used": tools_used,
            "booking_status": "completed",
            "booking_result": result,
            "final_response": summary,
            "messages": [
                ToolMessage(
                    content=json.dumps(result, default=str),
                    tool_call_id=runtime.tool_call_id,
                    name="get_weather_tool",
                )
            ],
        }
    )


def _finalize_booking_command(
    runtime: ToolRuntime,
    tool_name: str,
    intent: str,
    slots: dict[str, Any],
    result: dict[str, Any],
) -> Command:
    availability = runtime.state.get("availability_info") or {}
    if availability.get("clinical_options"):
        result = {
            **result,
            "clinical_options": availability["clinical_options"],
            "web_sources": availability.get("web_sources") or [],
        }
    summary = result.get("summary") or "Booking confirmed."
    tools_used = append_tool_name(runtime.state.get("tools_used"), tool_name)
    thread_id, user_id = extract_ids(runtime.config)
    if confirmation_id := result.get("confirmation_id"):
        get_database().save_booking(
            confirmation_id=str(confirmation_id),
            domain=str(result.get("domain") or intent),
            status=str(result.get("status") or "confirmed"),
            details=result.get("details") or slots,
            summary=summary,
            intent=intent,
            thread_id=thread_id,
            user_id=user_id,
        )
    return Command(
        update={
            "intent": intent,
            "slots": slots,
            "missing_slots": [],
            "tools_used": tools_used,
            "booking_status": "completed",
            "booking_result": result,
            "final_response": summary,
            "messages": [
                ToolMessage(
                    content=json.dumps(result, default=str),
                    tool_call_id=runtime.tool_call_id,
                    name=tool_name,
                )
            ],
        }
    )


@tool
def book_hotel_room_tool(
    location: str,
    check_in_date: str,
    check_out_date: str,
    guests: int,
    runtime: ToolRuntime,
    preference: str = "Popular",
    room_type: str = "standard",
    selected_hotel: Optional[str] = None,
) -> Command:
    """Book a hotel room with validated reservation details."""
    details = {
        "location": location,
        "check_in_date": check_in_date,
        "check_out_date": check_out_date,
        "guests": guests,
        "preference": preference,
        "room_type": room_type,
        "selected_hotel": selected_hotel or (runtime.state.get("slots") or {}).get("selected_hotel"),
    }
    result = book_hotel_room(details)
    merged_slots = {**(runtime.state.get("slots") or {}), **{k: v for k, v in details.items() if v is not None}}
    return _finalize_booking_command(runtime, "book_hotel_room_tool", "hotel_booking", merged_slots, result)


@tool
def book_clinical_appointment_tool(
    specialty_or_doctor: str,
    preferred_date: str,
    patient_name: str,
    runtime: ToolRuntime,
    time_preference: str = "any available",
    reason: Optional[str] = None,
    clinic_location: Optional[str] = None,
) -> Command:
    """Book a clinical appointment with a doctor or medical specialty."""
    details = {
        "specialty_or_doctor": specialty_or_doctor,
        "preferred_date": preferred_date,
        "patient_name": patient_name,
        "time_preference": time_preference,
        "reason": reason,
        "clinic_location": clinic_location,
    }
    result = book_clinical_appointment(details)
    merged_slots = {**(runtime.state.get("slots") or {}), **{k: v for k, v in details.items() if v is not None}}
    return _finalize_booking_command(
        runtime, "book_clinical_appointment_tool", "clinical_appointment", merged_slots, result
    )


@tool
def book_flight_tool(
    origin: str,
    destination: str,
    departure_date: str,
    runtime: ToolRuntime,
    cabin_class: str = "Economy",
    preference: str = "Cheapest",
    passengers: int = 1,
    selected_flight: Optional[str] = None,
) -> Command:
    """Book a selected flight option with validated passenger and route details."""
    details = {
        "origin": origin,
        "destination": destination,
        "departure_date": departure_date,
        "cabin_class": cabin_class,
        "preference": preference,
        "passengers": passengers,
        "selected_flight": selected_flight,
    }
    result = book_flight(details)
    merged_slots = {**(runtime.state.get("slots") or {}), **{k: v for k, v in details.items() if v is not None}}
    return _finalize_booking_command(runtime, "book_flight_tool", "flight_booking", merged_slots, result)


INTERACTIVE_TOOLS = [
    greet_user_tool,
    clarify_intent_tool,
    request_slots_tool,
    cancel_request_tool,
]

AVAILABILITY_TOOLS = [
    check_hotel_availability,
    find_clinical_slots,
    search_flights_tool,
]

BOOKING_TOOLS = [
    book_hotel_room_tool,
    book_clinical_appointment_tool,
    book_flight_tool,
]

UTILITY_TOOLS = [get_weather_tool]

ALL_TOOLS = INTERACTIVE_TOOLS + AVAILABILITY_TOOLS + BOOKING_TOOLS + UTILITY_TOOLS
