"""LangChain create_agent assembly and runtime helpers for the interactive booking agent."""

from pathlib import Path
from typing import Any

from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage
from langgraph.checkpoint.base import BaseCheckpointSaver

from agent.db import BookingDatabase, SqliteCheckpointSaver, get_database
from agent.llm import create_chat_model
from agent.middleware import (
    BookingConfirmationMiddleware,
    CompletionMiddleware,
    DatabaseSyncMiddleware,
    HotelSelectionMiddleware,
    SlotValidationMiddleware,
)
from agent.prompts import build_agent_system_prompt
from agent.state import AgentState
from agent.tools import ALL_TOOLS


def make_initial_state(user_message: str) -> dict[str, Any]:
    """Create a fresh AgentState payload for a new booking or weather conversation."""
    return {
        "messages": [HumanMessage(content=user_message)],
        "intent": None,
        "candidate_intents": [],
        "slots": {},
        "missing_slots": [],
        "slot_errors": {},
        "clarification_attempts": 0,
        "slot_attempts": 0,
        "availability_info": None,
        "flight_options": [],
        "hotel_options": [],
        "tools_used": [],
        "confirmation_reply": None,
        "booking_status": "collecting",
        "booking_result": None,
        "final_response": None,
    }


def get_pending_interrupt(graph: Any, config: dict[str, Any]) -> dict[str, Any] | None:
    """Return the active interrupt payload for a thread, or None if not paused."""
    snapshot = graph.get_state(config)
    for task in snapshot.tasks:
        if task.interrupts:
            payload = task.interrupts[0].value
            return payload if isinstance(payload, dict) else {"question": str(payload)}
    return None


def build_graph(
    model: str | BaseChatModel | None = None,
    checkpointer: BaseCheckpointSaver | None = None,
    db: BookingDatabase | None = None,
    db_path: str | Path | None = None,
    system_prompt: str | None = None,
):
    """Build and return the interactive booking & weather agent using langchain.agents.create_agent."""
    active_model = model if model is not None else create_chat_model()
    if db is not None:
        active_db = db
    elif isinstance(checkpointer, SqliteCheckpointSaver):
        active_db = checkpointer.db
    else:
        active_db = get_database(db_path)

    active_checkpointer = checkpointer or SqliteCheckpointSaver(db=active_db)
    resolved_model_for_confirm = active_model if isinstance(active_model, BaseChatModel) else None

    return create_agent(
        model=active_model,
        tools=ALL_TOOLS,
        system_prompt=system_prompt or build_agent_system_prompt(),
        state_schema=AgentState,
        checkpointer=active_checkpointer,
        middleware=[
            DatabaseSyncMiddleware(active_db),
            HotelSelectionMiddleware(),
            CompletionMiddleware(),
            SlotValidationMiddleware(),
            BookingConfirmationMiddleware(model=resolved_model_for_confirm),
        ],
    )
