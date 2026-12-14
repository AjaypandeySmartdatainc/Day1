"""Gemini chat model factory and confirmation parsing helpers."""

import os

from dotenv import load_dotenv
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI

from agent.prompts import CONFIRMATION_SYSTEM_PROMPT
from agent.schemas import ConfirmationDecision

_CONFIRM_EXACT = {"confirm", "yes", "y", "ok", "okay", "proceed", "approve", "book it", "looks good"}
_CANCEL_EXACT = {"cancel", "stop", "never mind", "nevermind", "abort", "quit", "no", "no thanks"}
_EDIT_KEYWORDS = ("change", "edit", "modify", "update", "instead", "make it", "actually", "switch")


def create_chat_model(
    model_name: str | None = None,
    api_key: str | None = None,
    temperature: float = 0.0,
) -> ChatGoogleGenerativeAI:
    """Create the production Google Gemini chat model for create_agent."""
    load_dotenv()
    resolved_key = api_key or os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if not resolved_key:
        raise ValueError(
            "Missing Gemini API key. Set GEMINI_API_KEY or GOOGLE_API_KEY in your environment or .env file."
        )
    resolved_model = model_name or os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    return ChatGoogleGenerativeAI(
        model=resolved_model,
        google_api_key=resolved_key,
        temperature=temperature,
    )


def parse_confirmation_reply(
    reply: str,
    summary: str,
    model: BaseChatModel | None = None,
) -> ConfirmationDecision:
    """Interpret a human reply to a booking confirmation prompt."""
    cleaned = reply.strip()
    lower = cleaned.lower()

    if lower in _CANCEL_EXACT or lower.startswith("cancel"):
        return ConfirmationDecision(action="cancel")
    if any(kw in lower for kw in _EDIT_KEYWORDS):
        return ConfirmationDecision(action="edit", edit_note=cleaned)
    if lower in _CONFIRM_EXACT or lower.startswith(("yes", "confirm", "book it", "proceed")):
        return ConfirmationDecision(action="confirm")

    if model is not None:
        try:
            structured = model.with_structured_output(ConfirmationDecision)
            prompt = f"Booking summary shown to user:\n{summary}\n\nUser reply:\n{cleaned}"
            decision = structured.invoke(
                [SystemMessage(content=CONFIRMATION_SYSTEM_PROMPT), HumanMessage(content=prompt)]
            )
            if isinstance(decision, ConfirmationDecision):
                return decision
        except NotImplementedError:
            pass

    return ConfirmationDecision(action="edit", edit_note=cleaned) if cleaned else ConfirmationDecision(action="confirm")
