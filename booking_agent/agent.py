"""The booking agent: a tool-use loop over the Claude Messages API.

The loop is written out by hand (rather than using the SDK's tool runner) so
the application decides when write tools run; see ConfirmationGate in tools.py.

The conversation history is append-only. Claude Opus 5.5 checks that earlier
turns (including its thinking blocks) come back unchanged, so each response's
content is stored exactly as received and never edited afterwards.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Protocol

from .config import Settings
from .tools import TOOL_DEFINITIONS, ToolExecutor

logger = logging.getLogger(__name__)

SYSTEM_PROMPT_PATH = Path(__file__).with_name("system_prompt.md")
FALLBACK_BETA = "server-side-fallback-2026-07-01"

REFUSAL_REPLY = (
    "Sorry, I can't help with that. I can book clinic appointments and arrange flower deliveries, "
    "and help with ones you've already made. What would you like to do?"
)
TOO_MANY_STEPS_REPLY = (
    "Sorry, that is taking longer than it should. Could you tell me again what you'd like to do?"
)
EMPTY_REPLY = "Sorry, could you say that again?"
# Tool result for a call that the output limit cut short, so it was not run.
CALL_INCOMPLETE = {
    "ok": False,
    "error_code": "CALL_INCOMPLETE",
    "message": "Not run: the response was cut off before this call was complete. Make the call again.",
}


@dataclass(frozen=True)
class AgentEvent:
    """Progress notice for the UI: a tool call is starting, or has finished with `status`."""

    kind: str  # "tool_call" | "tool_result"
    tool: str
    status: str | None = None


class SupportsBetaMessages(Protocol):
    """The part of anthropic.Anthropic the agent uses (lets tests pass a fake client)."""

    @property
    def beta(self) -> Any: ...


def render_system_prompt(now: dt.datetime, timezone: str, template: str | None = None) -> str:
    text = template if template is not None else SYSTEM_PROMPT_PATH.read_text(encoding="utf-8")
    values = {"{today}": now.date().isoformat(), "{weekday}": now.strftime("%A"), "{timezone}": timezone}
    for placeholder, value in values.items():
        text = text.replace(placeholder, value)
    return text


class BookingAgent:
    """One conversation with one customer."""

    def __init__(
        self,
        client: SupportsBetaMessages,
        executor: ToolExecutor,
        settings: Settings,
        *,
        now: dt.datetime,
        on_event: Callable[[AgentEvent], None] | None = None,
    ) -> None:
        self._client = client
        self._executor = executor
        self._settings = settings
        self._on_event = on_event or (lambda event: None)
        # Rendered once per conversation, so the cached prompt prefix stays stable.
        self._system = render_system_prompt(now, settings.timezone)
        self.messages: list[dict[str, Any]] = []

    def reply(self, user_text: str) -> str:
        """Send one customer message and return the assistant's reply.

        Raises anthropic.APIError subclasses when the API call itself fails.
        """
        checkpoint = len(self.messages)
        tools_ran = False
        self._executor.begin_user_turn()
        self.messages.append({"role": "user", "content": user_text})
        try:
            for _ in range(self._settings.max_tool_rounds):
                response = self._create()
                if response.stop_reason == "refusal":
                    # The main model and any fallback declined. Don't store the
                    # empty or partial response; let the customer rephrase.
                    logger.warning("Request declined: %s", getattr(response, "stop_details", None))
                    self._abandon_turn(checkpoint, tools_ran)
                    return REFUSAL_REPLY

                self.messages.append({"role": "assistant", "content": response.content})
                if response.stop_reason == "pause_turn":
                    continue
                tool_calls = [block for block in response.content if block.type == "tool_use"]
                if not tool_calls:
                    text = _reply_text(response)
                    if not text:
                        self._executor.withdraw_unseen_proposals()
                    return text or EMPTY_REPLY

                truncated = response.stop_reason == "max_tokens"
                results = [self._run_tool(block, truncated) for block in tool_calls]
                # Every result goes back in a single user message.
                self.messages.append({"role": "user", "content": results})
                tools_ran = True
            self._executor.withdraw_unseen_proposals()
            return TOO_MANY_STEPS_REPLY
        except Exception:
            self._abandon_turn(checkpoint, tools_ran)
            raise

    def _create(self) -> Any:
        s = self._settings
        request: dict[str, Any] = {
            "model": s.model,
            "max_tokens": s.max_tokens,
            "system": self._system,
            "tools": TOOL_DEFINITIONS,
            "messages": self.messages,
            "thinking": {"type": "adaptive"},
            "output_config": {"effort": s.effort},
            # Caches the conversation prefix (tools, system prompt, earlier turns).
            "cache_control": {"type": "ephemeral"},
        }
        if s.refusal_fallbacks:
            request["betas"] = [FALLBACK_BETA]
            request["fallbacks"] = "default"
        response = self._client.beta.messages.create(**request)
        usage = getattr(response, "usage", None)
        if usage is not None:
            logger.debug(
                "stop=%s input=%s cache_read=%s output=%s",
                response.stop_reason,
                getattr(usage, "input_tokens", None),
                getattr(usage, "cache_read_input_tokens", None),
                getattr(usage, "output_tokens", None),
            )
        return response

    def _run_tool(self, block: Any, truncated: bool) -> dict[str, Any]:
        if truncated:
            # The output limit cut the response short, so the call may be incomplete.
            return {"type": "tool_result", "tool_use_id": block.id, "content": json.dumps(CALL_INCOMPLETE), "is_error": True}

        self._on_event(AgentEvent("tool_call", block.name))
        tool_input = block.input if isinstance(block.input, dict) else {}
        outcome = self._executor.execute(block.name, tool_input)
        self._on_event(AgentEvent("tool_result", block.name, outcome.status))
        result: dict[str, Any] = {"type": "tool_result", "tool_use_id": block.id, "content": outcome.content}
        if outcome.is_error:
            result["is_error"] = True
        return result

    def _abandon_turn(self, checkpoint: int, tools_ran: bool) -> None:
        """Drop the customer's message if nothing happened yet, so they can simply
        resend it. Once tools have run, keep their results: a later message is
        appended after them, and Claude still knows what was done."""
        self._executor.withdraw_unseen_proposals()
        if not tools_ran:
            del self.messages[checkpoint:]


def _reply_text(response: Any) -> str:
    return "\n\n".join(block.text for block in response.content if block.type == "text").strip()
