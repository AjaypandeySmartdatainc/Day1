"""The booking agent on Google Gemini: a tool-use loop over generate_content.

It uses the same system prompt, tools, executor and confirmation gate as the
Claude agent in agent.py; only the model API differs. As there, the loop is
written out by hand so the application decides when write tools run.

Each model response is stored in the history exactly as received: Gemini 3
models reject a request whose earlier function calls have lost their thought
signatures.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
from typing import Any, Callable, Protocol

from google.genai import types

from .agent import (
    CALL_INCOMPLETE,
    EMPTY_REPLY,
    REFUSAL_REPLY,
    TOO_MANY_STEPS_REPLY,
    AgentEvent,
    render_system_prompt,
)
from .config import Settings
from .tools import TOOL_DEFINITIONS, ToolExecutor

logger = logging.getLogger(__name__)

# The response was withheld by Gemini's safety or policy filters.
_BLOCKED = frozenset({
    types.FinishReason.SAFETY,
    types.FinishReason.RECITATION,
    types.FinishReason.BLOCKLIST,
    types.FinishReason.PROHIBITED_CONTENT,
    types.FinishReason.SPII,
})


class SupportsGenerateContent(Protocol):
    """The part of google.genai.Client the agent uses (lets tests pass a fake client)."""

    @property
    def models(self) -> Any: ...


def function_declarations() -> list[types.FunctionDeclaration]:
    """The shared tool definitions, in Gemini's format."""
    return [
        types.FunctionDeclaration(
            name=tool["name"],
            description=tool["description"],
            parameters_json_schema=tool["input_schema"],
        )
        for tool in TOOL_DEFINITIONS
    ]


class GeminiBookingAgent:
    """One conversation with one customer."""

    def __init__(
        self,
        client: SupportsGenerateContent,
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
        self._config = types.GenerateContentConfig(
            system_instruction=render_system_prompt(now, settings.timezone),
            tools=[types.Tool(function_declarations=function_declarations())],
            # The SDK must never run tools itself: every call goes through the executor.
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            max_output_tokens=settings.max_tokens,
        )
        self.contents: list[types.Content] = []

    def reply(self, user_text: str) -> str:
        """Send one customer message and return the assistant's reply.

        Raises google.genai.errors.APIError subclasses when the API call itself fails.
        """
        checkpoint = len(self.contents)
        tools_ran = False
        self._executor.begin_user_turn()
        self.contents.append(types.Content(role="user", parts=[types.Part(text=user_text)]))
        try:
            for _ in range(self._settings.max_tool_rounds):
                response = self._create()
                candidate = response.candidates[0] if response.candidates else None
                finish = candidate.finish_reason if candidate else None
                if candidate is None or finish in _BLOCKED:
                    feedback = response.prompt_feedback
                    logger.warning("Request blocked: %s", (feedback and feedback.block_reason) or finish)
                    self._abandon_turn(checkpoint, tools_ran)
                    return REFUSAL_REPLY
                if candidate.content is None or not candidate.content.parts:
                    logger.warning("Empty response (finish reason %s)", finish)
                    self._abandon_turn(checkpoint, tools_ran)
                    return EMPTY_REPLY

                self.contents.append(candidate.content)
                calls = [part.function_call for part in candidate.content.parts if part.function_call]
                if not calls:
                    text = _reply_text(candidate.content)
                    if not text:
                        self._executor.withdraw_unseen_proposals()
                    return text or EMPTY_REPLY

                truncated = finish == types.FinishReason.MAX_TOKENS
                results = [self._run_tool(call, truncated) for call in calls]
                # Every result goes back in a single user turn.
                self.contents.append(types.Content(role="user", parts=results))
                tools_ran = True
            self._executor.withdraw_unseen_proposals()
            return TOO_MANY_STEPS_REPLY
        except Exception:
            self._abandon_turn(checkpoint, tools_ran)
            raise

    def _create(self) -> types.GenerateContentResponse:
        response = self._client.models.generate_content(
            model=self._settings.gemini_model, contents=self.contents, config=self._config
        )
        usage = response.usage_metadata
        if usage is not None:
            logger.debug(
                "finish=%s input=%s cached=%s output=%s thinking=%s",
                response.candidates[0].finish_reason if response.candidates else None,
                usage.prompt_token_count,
                usage.cached_content_token_count,
                usage.candidates_token_count,
                usage.thoughts_token_count,
            )
        return response

    def _run_tool(self, call: types.FunctionCall, truncated: bool) -> types.Part:
        name = call.name or ""
        if truncated:
            data: dict[str, Any] = CALL_INCOMPLETE
        else:
            self._on_event(AgentEvent("tool_call", name))
            outcome = self._executor.execute(name, _clean_args(call.args))
            self._on_event(AgentEvent("tool_result", name, outcome.status))
            data = json.loads(outcome.content)
        return types.Part(function_response=types.FunctionResponse(id=call.id, name=name, response=data))

    def _abandon_turn(self, checkpoint: int, tools_ran: bool) -> None:
        """Drop the customer's message if nothing happened yet, so they can simply
        resend it. Once tools have run, keep their results so Gemini still knows
        what was done."""
        self._executor.withdraw_unseen_proposals()
        if not tools_ran:
            del self.contents[checkpoint:]


def _clean_args(args: dict[str, Any] | None) -> dict[str, Any]:
    # JSON numbers can come back as floats (10.0); quantities must be whole numbers.
    return {
        key: int(value) if isinstance(value, float) and value.is_integer() else value
        for key, value in (args or {}).items()
    }


def _reply_text(content: types.Content) -> str:
    return "".join(part.text for part in content.parts or [] if part.text and not part.thought).strip()
