"""Shared validation, formatting, tap-control, and SQLite sync helpers."""

from datetime import date, timedelta
from typing import Any

from langchain_core.runnables import RunnableConfig
from pydantic import ValidationError

from agent.db import BookingDatabase
from agent.schemas import DOMAIN_REGISTRY

MAX_CLARIFICATION_ATTEMPTS = 3
MAX_SLOT_ATTEMPTS = 6

FLIGHT_TAP_FIELDS = ("departure_date", "cabin_class", "preference", "passengers")
HOTEL_TAP_FIELDS = ("check_in_date", "check_out_date", "guests", "preference")
CANCEL_PHRASES = {
    "cancel",
    "stop",
    "never mind",
    "nevermind",
    "abort",
    "quit",
    "no",
    "no thanks",
}


def build_tap_controls(
    intent: str,
    missing_fields: list[str],
    current_slots: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Build interactive tap-tap selector specs for missing flight or hotel fields."""
    today = date.today()
    tomorrow = (today + timedelta(days=1)).isoformat()
    next_day = (today + timedelta(days=2)).isoformat()
    weekend_offset = (5 - today.weekday()) % 7 or 7
    weekend = (today + timedelta(days=weekend_offset)).isoformat()
    if weekend == tomorrow:
        weekend = (today + timedelta(days=weekend_offset + 1)).isoformat()
    next_week = (today + timedelta(days=7)).isoformat()

    check_in_raw = str((current_slots or {}).get("check_in_date") or "").strip()
    try:
        parsed_ci = date.fromisoformat(check_in_raw) if check_in_raw else None
    except ValueError:
        parsed_ci = None

    if parsed_ci is not None:
        co_min = (parsed_ci + timedelta(days=1)).isoformat()
        co_2 = (parsed_ci + timedelta(days=2)).isoformat()
        co_3 = (parsed_ci + timedelta(days=3)).isoformat()
        co_options = [
            {"label": f"1 Night ({co_min})", "value": co_min},
            {"label": f"2 Nights ({co_2})", "value": co_2},
            {"label": f"3 Nights ({co_3})", "value": co_3},
        ]
    else:
        co_min = tomorrow
        co_options = [
            {"label": f"Next Day ({next_day})", "value": next_day},
            {"label": f"Next Week ({next_week})", "value": next_week},
        ]

    common_specs: dict[str, dict[str, Any]] = {
        "departure_date": {
            "field": "departure_date",
            "label": "Departure Date",
            "input_type": "date",
            "min_date": today.isoformat(),
            "options": [
                {"label": f"Tomorrow ({tomorrow})", "value": tomorrow},
                {"label": f"Weekend ({weekend})", "value": weekend},
                {"label": f"Next Week ({next_week})", "value": next_week},
            ],
        },
        "cabin_class": {
            "field": "cabin_class",
            "label": "Flight Class",
            "input_type": "chips",
            "options": [
                {"label": "Economy", "value": "Economy"},
                {"label": "Premium Economy", "value": "Premium Economy"},
                {"label": "Business", "value": "Business"},
                {"label": "First", "value": "First"},
            ],
        },
        "passengers": {
            "field": "passengers",
            "label": "Passengers",
            "input_type": "chips",
            "options": [
                {"label": "1 Passenger", "value": "1"},
                {"label": "2 Passengers", "value": "2"},
                {"label": "3 Passengers", "value": "3"},
                {"label": "4 Passengers", "value": "4"},
            ],
        },
        "check_in_date": {
            "field": "check_in_date",
            "label": "Check-in Date",
            "input_type": "date",
            "min_date": today.isoformat(),
            "options": [
                {"label": f"Tomorrow ({tomorrow})", "value": tomorrow},
                {"label": f"Weekend ({weekend})", "value": weekend},
            ],
        },
        "check_out_date": {
            "field": "check_out_date",
            "label": "Check-out Date",
            "input_type": "date",
            "min_date": co_min,
            "options": co_options,
        },
        "guests": {
            "field": "guests",
            "label": "Guests",
            "input_type": "chips",
            "options": [
                {"label": "1 Guest", "value": "1"},
                {"label": "2 Guests", "value": "2"},
                {"label": "3 Guests", "value": "3"},
                {"label": "4 Guests", "value": "4"},
            ],
        },
    }

    if intent == "flight_booking":
        common_specs["preference"] = {
            "field": "preference",
            "label": "Flight Priority",
            "input_type": "chips",
            "options": [
                {"label": "Cheapest", "value": "Cheapest"},
                {"label": "Popular", "value": "Popular"},
                {"label": "Fastest", "value": "Fastest"},
                {"label": "Direct", "value": "Direct"},
            ],
        }
    elif intent == "hotel_booking":
        common_specs["preference"] = {
            "field": "preference",
            "label": "Hotel Price Tier",
            "input_type": "chips",
            "options": [
                {"label": "Low Price", "value": "Low Price"},
                {"label": "Popular", "value": "Popular"},
                {"label": "Mid-Range", "value": "Mid-Range"},
                {"label": "High Price", "value": "High Price"},
            ],
        }

    return [common_specs[f] for f in missing_fields if f in common_specs]


def validate_domain_slots(
    intent: str,
    incoming_slots: dict[str, Any],
    *,
    prev_intent: str | None = None,
    prev_slots: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], list[str], dict[str, str], bool]:
    """Merge and validate domain slots against the Pydantic v2 schema."""
    spec = DOMAIN_REGISTRY[intent]
    allowed_fields = set(spec.schema.model_fields)
    switched_domain = (
        prev_intent in DOMAIN_REGISTRY
        and intent in DOMAIN_REGISTRY
        and intent != prev_intent
    )

    base = dict(prev_slots or {})
    if switched_domain:
        slots = {k: v for k, v in base.items() if k in allowed_fields}
    else:
        slots = {k: v for k, v in base.items() if k in allowed_fields}

    for key, val in incoming_slots.items():
        if key in allowed_fields and val not in (None, ""):
            slots[key] = val

    if intent == "hotel_booking" and not switched_domain and prev_slots:
        prev_ci = str(prev_slots.get("check_in_date") or "").strip()
        inc_ci = str(incoming_slots.get("check_in_date") or "").strip()
        inc_co = str(incoming_slots.get("check_out_date") or "").strip()
        if prev_ci and inc_ci and inc_co and inc_ci == inc_co and inc_ci != prev_ci:
            try:
                if date.fromisoformat(inc_co) > date.fromisoformat(prev_ci):
                    slots["check_in_date"] = prev_ci
            except ValueError:
                pass

    for field_name in list(slots.keys()):
        if slots[field_name] in (None, ""):
            slots.pop(field_name, None)

    missing: list[str] = [req for req in spec.required_fields if req not in slots]
    errors: dict[str, str] = {}

    try:
        validated = spec.schema.model_validate(slots)
        if not missing:
            slots = validated.model_dump()
    except ValidationError as exc:
        for err in exc.errors():
            loc = err.get("loc", ())
            bad_field = str(loc[0]) if loc else spec.required_fields[-1]
            if err.get("type") == "missing":
                if bad_field not in missing:
                    missing.append(bad_field)
                continue
            errors[bad_field] = err.get("msg", "Invalid value")
            slots.pop(bad_field, None)
            if bad_field not in missing:
                missing.append(bad_field)

    if errors:
        missing_set = set(missing)
        ordered_req = list(spec.required_fields)
        missing = (
            [f for f in ordered_req if f in errors]
            + [f for f in missing if f in errors and f not in ordered_req]
            + [f for f in ordered_req if f in missing_set and f not in errors]
            + [f for f in missing if f not in errors and f not in ordered_req]
        )

    return slots, missing, errors, switched_domain


def format_slot_list(items: list[str]) -> str:
    """Join natural-language prompt items cleanly."""
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        return f"{items[0]} and {items[1]}"
    return ", ".join(items[:-1]) + f", and {items[-1]}"


def format_slot_prompt(
    intent: str,
    missing: list[str],
    errors: dict[str, str],
    current_slots: dict[str, Any],
) -> tuple[str, list[str], list[dict[str, Any]]]:
    """Build the slot-filling question, batch of fields, and tap controls."""
    spec = DOMAIN_REGISTRY[intent]
    tap_controls: list[dict[str, Any]] = []
    if intent == "flight_booking" and "origin" not in missing and "destination" not in missing:
        tap_missing = [f for f in missing if f in FLIGHT_TAP_FIELDS]
        batch = tap_missing or missing[:2]
        tap_controls = build_tap_controls(intent, batch, current_slots)
    elif intent == "hotel_booking" and "location" not in missing:
        tap_missing = [f for f in missing if f in HOTEL_TAP_FIELDS]
        batch = tap_missing or missing[:2]
        tap_controls = build_tap_controls(intent, batch, current_slots)
    else:
        batch = missing[:2]

    prompts = [spec.field_prompts.get(f, f.replace("_", " ")) for f in batch]
    error_notes = [
        f"Note on {spec.field_prompts.get(f, f)}: {errors[f]}."
        for f in batch
        if f in errors
    ]
    prefix = (" ".join(error_notes) + " ") if error_notes else ""
    if tap_controls:
        question = (
            f"{prefix}Select your **{spec.display_name}** preferences below "
            f"({format_slot_list(prompts)}):"
        )
    else:
        question = (
            f"{prefix}To continue with your **{spec.display_name}** request, "
            f"please share the {format_slot_list(prompts)}."
        )
    return question, batch, tap_controls


def format_booking_summary(
    intent: str,
    slots: dict[str, Any],
    availability_info: dict[str, Any] | None = None,
) -> str:
    """Create a deterministic human-readable booking summary for confirmation."""
    spec = DOMAIN_REGISTRY[intent]
    lines = [f"Please confirm your **{spec.display_name}** details:"]
    for field_name in spec.schema.model_fields:
        if field_name in slots and slots[field_name] not in (None, ""):
            label = spec.field_prompts.get(field_name, field_name.replace("_", " "))
            lines.append(f"- {label.capitalize()}: {slots[field_name]}")
    if availability_info and availability_info.get("note"):
        lines.append(f"\nAvailability check: {availability_info['note']}")
    clinical_options = (availability_info or {}).get("clinical_options") or []
    if clinical_options:
        lines.append("\n**Matched Doctors & Hospitals:**")
        for opt in clinical_options:
            lines.append(
                f"- {opt['doctor_name']} · {opt['hospital_name']} ({opt['consultation_fee']}) — {opt['url']}"
            )
    disease_sources = (availability_info or {}).get("disease_sources") or []
    if disease_sources:
        lines.append("\n**Disease & Care Resources:**")
        for src in disease_sources:
            lines.append(f"- {src['title']}: {src['url']}")
    lines.append("\nReply with 'confirm' to book, tell me what to change, or 'cancel' to stop.")
    return "\n".join(lines)


def format_flight_summary(slots: dict[str, Any], availability: dict[str, Any]) -> str:
    """Format the completed flight search summary."""
    flights = availability.get("flights") or []
    origin_label = availability.get("origin") or slots.get("origin")
    dest_label = availability.get("destination") or slots.get("destination")
    airport_note = availability.get("airport_note")
    note_prefix = f"{airport_note}\n" if airport_note else ""
    return (
        f"{note_prefix}Prepared **{len(flights)} {slots.get('cabin_class', 'Economy')}** flight options from "
        f"**{origin_label}** to **{dest_label}** on "
        f"**{slots.get('departure_date')}** (sorted by **{slots.get('preference', 'Cheapest')}**). "
        "Fares shown are estimates—click any flight card below to view live availability and book on that provider's site."
    )


def match_hotel_selection(reply_str: str, options: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Match a user's reply to one of the returned hotel options by ID, name, index, or tag."""
    lower_reply = reply_str.strip().lower()
    for opt in options:
        if opt["hotel_id"].lower() in lower_reply or opt["label"].lower() == lower_reply:
            return opt
        opt_name = (opt.get("name") or "").lower()
        if opt_name and opt_name in lower_reply:
            return opt
    if lower_reply.isdigit():
        idx = int(lower_reply) - 1
        if 0 <= idx < len(options):
            return options[idx]
    for opt in options:
        tag = (opt.get("tag") or "").lower()
        if tag and tag in lower_reply:
            return opt
    return None


def append_tool_name(existing: list[str] | None, tool_name: str | None) -> list[str]:
    """Append executed tool name while preserving order."""
    updated = list(existing or [])
    if tool_name:
        updated.append(tool_name)
    return updated


def extract_ids(config: RunnableConfig | None) -> tuple[str | None, str]:
    """Extract thread_id and user_id from RunnableConfig."""
    configurable = (config or {}).get("configurable") or {}
    thread_id = configurable.get("thread_id")
    user_id = str(configurable.get("user_id") or "default").strip() or "default"
    return (str(thread_id) if thread_id else None), user_id


def sync_thread_and_user(
    db: BookingDatabase,
    config: RunnableConfig | None,
    *,
    intent: str | None = None,
    booking_status: str | None = None,
    slots: dict[str, Any] | None = None,
    missing_slots: list[str] | None = None,
    tools_used: list[str] | None = None,
    final_response: str | None = None,
) -> tuple[str | None, str]:
    """Persist user profile preferences and thread state to SQLite."""
    thread_id, user_id = extract_ids(config)
    slot_map = slots or {}
    name = slot_map.get("patient_name")
    pref_location = (
        slot_map.get("location")
        or slot_map.get("clinic_location")
        or slot_map.get("origin")
    )
    pref_cabin = slot_map.get("cabin_class") if intent == "flight_booking" else None
    pref_hotel = slot_map.get("preference") if intent == "hotel_booking" else None
    db.upsert_user(
        user_id,
        name=str(name).strip() if name else None,
        preferred_location=str(pref_location).strip() if pref_location else None,
        preferred_cabin_class=str(pref_cabin).strip() if pref_cabin else None,
        preferred_hotel_tier=str(pref_hotel).strip() if pref_hotel else None,
    )
    if thread_id:
        db.upsert_thread(
            thread_id,
            user_id=user_id,
            intent=intent,
            booking_status=booking_status,
            slots=slot_map,
            missing_slots=missing_slots,
            tools_used=tools_used,
            final_response=final_response,
        )
    return thread_id, user_id
