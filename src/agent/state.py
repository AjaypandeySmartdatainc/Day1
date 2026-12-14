"""Agent state definition extending langchain.agents.AgentState."""

from typing import Any, Literal, Optional
from typing_extensions import NotRequired

from langchain.agents import AgentState as LangChainAgentState

IntentType = Literal[
    "greeting",
    "hotel_booking",
    "clinical_appointment",
    "flight_booking",
    "weather",
    "cancel",
    "ambiguous",
    "out_of_scope",
]

BookingStatus = Literal[
    "collecting",
    "selecting_flight",
    "selecting_hotel",
    "awaiting_confirmation",
    "confirmed",
    "cancelled",
    "completed",
]


class AgentState(LangChainAgentState):
    """Shared agent state persisted across conversational turns via checkpointer."""

    intent: NotRequired[Optional[IntentType]]
    candidate_intents: NotRequired[list[str]]
    slots: NotRequired[dict[str, Any]]
    missing_slots: NotRequired[list[str]]
    slot_errors: NotRequired[dict[str, str]]
    clarification_attempts: NotRequired[int]
    slot_attempts: NotRequired[int]
    availability_info: NotRequired[Optional[dict[str, Any]]]
    flight_options: NotRequired[list[dict[str, Any]]]
    hotel_options: NotRequired[list[dict[str, Any]]]
    tools_used: NotRequired[list[str]]
    confirmation_reply: NotRequired[Optional[str]]
    booking_status: NotRequired[BookingStatus]
    booking_result: NotRequired[Optional[dict[str, Any]]]
    final_response: NotRequired[Optional[str]]
