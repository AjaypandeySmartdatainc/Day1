"""LangChain AgentMiddleware components for DB persistence, validation, selection, and confirmation."""

import json
from collections.abc import Callable
from typing import Any

from langchain.agents.middleware import AgentMiddleware, hook_config
from langchain.tools.tool_node import ToolCallRequest
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.config import get_config
from langgraph.runtime import Runtime
from langgraph.types import Command, interrupt

from agent.db import BookingDatabase, use_database
from agent.helpers import (
    CANCEL_PHRASES,
    MAX_SLOT_ATTEMPTS,
    format_booking_summary,
    format_slot_prompt,
    match_hotel_selection,
    sync_thread_and_user,
    validate_domain_slots,
)
from agent.llm import parse_confirmation_reply
from agent.state import AgentState

AVAILABILITY_TOOL_INTENTS: dict[str, str] = {
    "check_hotel_availability": "hotel_booking",
    "find_clinical_slots": "clinical_appointment",
    "search_flights_tool": "flight_booking",
    "get_weather_tool": "weather",
}

BOOKING_TOOL_INTENTS: dict[str, str] = {
    "book_hotel_room_tool": "hotel_booking",
    "book_clinical_appointment_tool": "clinical_appointment",
    "book_flight_tool": "flight_booking",
}


class DatabaseSyncMiddleware(AgentMiddleware):
    """Bind the active BookingDatabase to tools and sync thread/user state to SQLite."""

    def __init__(self, db: BookingDatabase) -> None:
        super().__init__()
        self.db = db

    def wrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command],
    ) -> ToolMessage | Command:
        with use_database(self.db):
            return handler(request)

    def after_model(self, state: AgentState, runtime: Runtime[Any]) -> dict[str, Any] | None:
        sync_thread_and_user(
            self.db,
            get_config(),
            intent=state.get("intent"),
            booking_status=state.get("booking_status"),
            slots=state.get("slots") or {},
            missing_slots=state.get("missing_slots") or [],
            tools_used=state.get("tools_used") or [],
            final_response=state.get("final_response"),
        )
        return None

    def after_agent(self, state: AgentState, runtime: Runtime[Any]) -> dict[str, Any] | None:
        sync_thread_and_user(
            self.db,
            get_config(),
            intent=state.get("intent"),
            booking_status=state.get("booking_status"),
            slots=state.get("slots") or {},
            missing_slots=state.get("missing_slots") or [],
            tools_used=state.get("tools_used") or [],
            final_response=state.get("final_response"),
        )
        return None


class SlotValidationMiddleware(AgentMiddleware):
    """Validate domain slots with Pydantic v2 before availability/weather tools execute."""

    def wrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command],
    ) -> ToolMessage | Command:
        tool_name = request.tool_call["name"]
        intent = AVAILABILITY_TOOL_INTENTS.get(tool_name)
        if intent is None:
            return handler(request)

        state = request.state
        args = dict(request.tool_call.get("args") or {})
        slots, missing, errors, switched = validate_domain_slots(
            intent,
            args,
            prev_intent=state.get("intent"),
            prev_slots=state.get("slots"),
        )
        if not missing and not errors:
            repaired_args = {**args, **{k: v for k, v in slots.items() if k in args}}
            if repaired_args != args:
                request = request.override(
                    tool_call={**request.tool_call, "args": repaired_args}
                )
            return handler(request)

        attempts = 0 if switched else int(state.get("slot_attempts") or 0)
        updates: dict[str, Any] = {
            "intent": intent,
            "slots": slots,
            "missing_slots": missing,
            "slot_errors": errors,
        }
        if switched:
            updates["availability_info"] = None
            updates["flight_options"] = []
            updates["hotel_options"] = []
            updates["slot_attempts"] = 0

        if attempts >= MAX_SLOT_ATTEMPTS:
            msg = (
                "I'm having trouble collecting all the required details. "
                "Please start a fresh conversation when you're ready to try again."
            )
            updates["booking_status"] = "cancelled"
            updates["final_response"] = msg
            updates["messages"] = [
                ToolMessage(content=msg, tool_call_id=request.tool_call["id"], name=tool_name)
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
                ToolMessage(content=msg, tool_call_id=request.tool_call["id"], name=tool_name)
            ]
            return Command(update=updates)

        updates["slot_attempts"] = attempts + 1
        updates["messages"] = [
            ToolMessage(
                content=(
                    f"Slot validation failed or missing for {batch} ({errors or 'missing values'}). "
                    f"Current validated slots: {json.dumps(slots)}. "
                    f"User replied: {reply_str}. Update the slots and retry."
                ),
                tool_call_id=request.tool_call["id"],
                name=tool_name,
            )
        ]
        return Command(update=updates)


class HotelSelectionMiddleware(AgentMiddleware):
    """Pause after hotel search so the user can tap/choose a hotel option without re-searching."""

    def before_model(self, state: AgentState, runtime: Runtime[Any]) -> dict[str, Any] | None:
        if state.get("booking_status") != "selecting_hotel":
            return None
        slots = dict(state.get("slots") or {})
        if slots.get("selected_hotel"):
            return None
        options = state.get("hotel_options") or []
        if not options:
            return None

        availability = state.get("availability_info") or {}
        web_sources = availability.get("web_sources") or []
        question = (
            f"I searched the web and found **{len(options)}** hotels in **{slots.get('location')}** "
            f"(sorted by **{slots.get('preference', 'Popular')}**). "
            "Tap a hotel below to select it, or open a link to view details:"
        )
        reply = interrupt(
            {
                "type": "hotel_selection",
                "intent": "hotel_booking",
                "question": question,
                "hotels": options,
                "web_sources": web_sources,
            }
        )
        reply_str = str(reply).strip()
        matched = match_hotel_selection(reply_str, options)
        if matched is not None:
            slots["selected_hotel"] = matched["label"]
            return {
                "slots": slots,
                "booking_status": "collecting",
                "messages": [
                    AIMessage(content=question),
                    HumanMessage(content=f"Selected hotel: {matched['label']}"),
                ],
            }

        if reply_str.lower() in CANCEL_PHRASES:
            return {
                "booking_status": "cancelled",
                "final_response": "No problem—your booking request has been cancelled.",
                "messages": [
                    AIMessage(content=question),
                    HumanMessage(content=reply_str),
                ],
            }

        slots.pop("selected_hotel", None)
        return {
            "slots": slots,
            "booking_status": "collecting",
            "availability_info": None,
            "hotel_options": [],
            "messages": [
                AIMessage(content=question),
                HumanMessage(content=reply_str),
            ],
        }


class BookingConfirmationMiddleware(AgentMiddleware):
    """Gate consequential booking tools behind an explicit human confirmation interrupt."""

    def __init__(self, model: BaseChatModel | None = None) -> None:
        super().__init__()
        self.model = model

    def wrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command],
    ) -> ToolMessage | Command:
        tool_name = request.tool_call["name"]
        intent = BOOKING_TOOL_INTENTS.get(tool_name)
        if intent is None:
            return handler(request)

        state = request.state
        slots, _, _, _ = validate_domain_slots(
            intent,
            dict(request.tool_call.get("args") or {}),
            prev_intent=state.get("intent"),
            prev_slots=state.get("slots"),
        )
        availability = state.get("availability_info") or {}
        summary = format_booking_summary(intent, slots, availability)

        reply = interrupt(
            {
                "type": "confirmation",
                "intent": intent,
                "slots": slots,
                "availability_info": availability or None,
                "clinical_options": availability.get("clinical_options") or [],
                "web_sources": availability.get("web_sources") or [],
                "question": summary,
            }
        )
        reply_str = str(reply)
        decision = parse_confirmation_reply(reply_str, summary, model=self.model)

        if decision.action == "confirm":
            return handler(request)

        if decision.action == "cancel":
            msg = "No problem—your booking request has been cancelled."
            return Command(
                update={
                    "intent": intent,
                    "slots": slots,
                    "confirmation_reply": reply_str,
                    "booking_status": "cancelled",
                    "final_response": msg,
                    "messages": [
                        ToolMessage(
                            content="Booking cancelled by user at confirmation.",
                            tool_call_id=request.tool_call["id"],
                            name=tool_name,
                        )
                    ],
                }
            )

        slots.pop("selected_hotel", None)
        slots.pop("selected_flight", None)
        return Command(
            update={
                "intent": intent,
                "slots": slots,
                "confirmation_reply": reply_str,
                "booking_status": "collecting",
                "availability_info": None,
                "flight_options": [],
                "hotel_options": [],
                "messages": [
                    ToolMessage(
                        content=(
                            f"User declined confirmation and requested edits: {reply_str}. "
                            "Apply the requested changes, re-check availability if needed, and book again."
                        ),
                        tool_call_id=request.tool_call["id"],
                        name=tool_name,
                    )
                ],
            }
        )


class CompletionMiddleware(AgentMiddleware):
    """Short-circuit completed/cancelled turns and record plain-text out-of-scope responses."""

    @hook_config(can_jump_to=["end"])
    def before_model(self, state: AgentState, runtime: Runtime[Any]) -> dict[str, Any] | None:
        status = state.get("booking_status")
        final_resp = state.get("final_response")
        if status in {"completed", "cancelled"} and final_resp:
            messages = state.get("messages") or []
            last_msg = messages[-1] if messages else None
            updates: dict[str, Any] = {"jump_to": "end"}
            if not (isinstance(last_msg, AIMessage) and last_msg.content == final_resp):
                updates["messages"] = [AIMessage(content=final_resp)]
            return updates
        return None

    def after_model(self, state: AgentState, runtime: Runtime[Any]) -> dict[str, Any] | None:
        messages = state.get("messages") or []
        if not messages:
            return None
        last_msg = messages[-1]
        if not isinstance(last_msg, AIMessage):
            return None

        tool_calls = getattr(last_msg, "tool_calls", None) or []
        if not tool_calls:
            text = str(last_msg.content or "").strip()
            if text and not state.get("final_response"):
                updates: dict[str, Any] = {"final_response": text}
                if state.get("booking_status") == "collecting":
                    updates["booking_status"] = "cancelled"
                if state.get("intent") is None:
                    updates["intent"] = "out_of_scope"
                return updates
            return None

        first_call = tool_calls[0]
        tool_name = first_call.get("name")
        args = first_call.get("args") or {}
        if tool_name == "greet_user_tool":
            return {"intent": "greeting"}
        if tool_name == "clarify_intent_tool":
            return {
                "intent": "ambiguous",
                "candidate_intents": list(args.get("candidate_intents") or []),
            }
        if tool_name == "request_slots_tool" and args.get("intent"):
            return {"intent": args["intent"]}
        if tool_name in BOOKING_TOOL_INTENTS:
            return {
                "intent": BOOKING_TOOL_INTENTS[tool_name],
                "booking_status": "awaiting_confirmation",
            }
        return None
