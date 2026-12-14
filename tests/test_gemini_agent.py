"""The Gemini agent loop, against a scripted stand-in for google.genai.Client."""

from __future__ import annotations

import pytest
from conftest import NOW
from google.genai import types

from booking_agent.agent import EMPTY_REPLY, REFUSAL_REPLY
from booking_agent.config import Settings, choose_provider
from booking_agent.gemini_agent import GeminiBookingAgent, function_declarations
from booking_agent.tools import TOOL_NAMES

PHONE = "98765 43210"


class FakeModels:
    def __init__(self, responses: list) -> None:
        self._responses = list(responses)
        self.requests: list[dict] = []

    def generate_content(self, *, model, contents, config):
        # Copy the list: the agent keeps appending to the same one.
        self.requests.append({"model": model, "contents": list(contents), "config": config})
        item = self._responses.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


class FakeGeminiClient:
    def __init__(self, responses: list) -> None:
        self.models = FakeModels(responses)


def model_turn(*parts: types.Part, finish=types.FinishReason.STOP) -> types.GenerateContentResponse:
    content = types.Content(role="model", parts=list(parts))
    return types.GenerateContentResponse(candidates=[types.Candidate(content=content, finish_reason=finish)])


def say(text: str) -> types.Part:
    return types.Part(text=text)


def call(call_id: str, name: str, args: dict, signature: bytes | None = None) -> types.Part:
    return types.Part(function_call=types.FunctionCall(id=call_id, name=name, args=args), thought_signature=signature)


def function_responses(request: dict) -> list[types.FunctionResponse]:
    return [part.function_response for part in request["contents"][-1].parts]


def make_agent(executor, responses) -> tuple[GeminiBookingAgent, FakeGeminiClient]:
    client = FakeGeminiClient(responses)
    return GeminiBookingAgent(client, executor, Settings(), now=NOW), client


def test_every_tool_is_declared_to_gemini():
    declarations = function_declarations()
    assert {d.name for d in declarations} == TOOL_NAMES
    for d in declarations:
        assert d.description and d.parameters_json_schema["type"] == "object"


def test_auto_provider_follows_the_api_keys():
    assert choose_provider("auto", {"GEMINI_API_KEY": "x"}) == "gemini"
    assert choose_provider("auto", {"GOOGLE_API_KEY": "x"}) == "gemini"
    assert choose_provider("auto", {"ANTHROPIC_API_KEY": "x", "GEMINI_API_KEY": "y"}) == "anthropic"
    assert choose_provider("auto", {}) == "anthropic"
    assert choose_provider("Gemini", {"ANTHROPIC_API_KEY": "x"}) == "gemini"


def test_booking_through_gemini_waits_for_confirmation(executor):
    args = {
        "patient_name": "Asha Verma", "contact_number": PHONE, "department": "General Medicine",
        "doctor_id": "DOC-GEN-01", "date": "2026-12-12", "time": "11:00",
    }
    agent, client = make_agent(executor, [
        model_turn(call("c1", "book_appointment", args, signature=b"sig-1")),
        model_turn(say("Shall I book Saturday 11:00 AM with Dr. Ananya Rao?")),
        model_turn(call("c2", "book_appointment", args, signature=b"sig-2")),
        model_turn(say("Booked!")),
    ])

    assert agent.reply("Book me a GP visit tomorrow at 11") == "Shall I book Saturday 11:00 AM with Dr. Ananya Rao?"
    [first] = function_responses(client.models.requests[1])
    assert (first.id, first.name, first.response["status"]) == ("c1", "book_appointment", "CONFIRMATION_REQUIRED")

    assert agent.reply("Yes please") == "Booked!"
    [second] = function_responses(client.models.requests[3])
    assert second.response["status"] == "CONFIRMED"
    assert second.response["appointment_reference"].startswith("APT-20261212-")

    # Model turns go back unchanged, thought signatures included.
    sent = client.models.requests[3]["contents"]
    assert sent[1].parts[0].thought_signature == b"sig-1"
    assert sent[-2].parts[0].thought_signature == b"sig-2"
    # The SDK is never allowed to run tools by itself.
    assert client.models.requests[0]["config"].automatic_function_calling.disable is True


def test_whole_number_floats_are_passed_as_integers(executor):
    agent, client = make_agent(executor, [
        model_turn(call("c1", "check_flower_stock", {"product_id": "FL-ROSE", "color": "red", "quantity": 12.0})),
        model_turn(say("Yes, 12 red roses are in stock.")),
    ])
    agent.reply("Do you have 12 red roses?")
    [result] = function_responses(client.models.requests[1])
    assert result.response["ok"] is True
    assert result.response["requested_quantity"] == 12


def test_calls_cut_off_by_the_output_limit_are_not_run(executor):
    args = {"product_id": "FL-ROSE", "color": "red", "quantity": 5}
    agent, client = make_agent(executor, [
        model_turn(call("c1", "check_flower_stock", args), finish=types.FinishReason.MAX_TOKENS),
        model_turn(say("Let me try that again.")),
    ])
    agent.reply("5 red roses?")
    [result] = function_responses(client.models.requests[1])
    assert result.response["error_code"] == "CALL_INCOMPLETE"


def test_blocked_or_empty_responses_drop_the_message(executor):
    blocked = types.GenerateContentResponse(
        candidates=[], prompt_feedback=types.GenerateContentResponsePromptFeedback(block_reason="SAFETY")
    )
    empty = types.GenerateContentResponse(
        candidates=[types.Candidate(content=None, finish_reason=types.FinishReason.MALFORMED_FUNCTION_CALL)]
    )
    agent, _ = make_agent(executor, [blocked, empty, model_turn(say("Hello! How can I help?"))])

    assert agent.reply("something blocked") == REFUSAL_REPLY
    assert agent.contents == []
    assert agent.reply("hi") == EMPTY_REPLY
    assert agent.contents == []
    assert agent.reply("hi") == "Hello! How can I help?"
    assert [c.role for c in agent.contents] == ["user", "model"]


def test_thoughts_are_not_shown_to_the_customer(executor):
    thought = types.Part(text="The customer wants roses.", thought=True)
    agent, _ = make_agent(executor, [model_turn(thought, say("Sure, which color?"))])
    assert agent.reply("I want roses") == "Sure, which color?"


def test_api_errors_leave_the_conversation_unchanged(executor):
    agent, _ = make_agent(executor, [ConnectionError("network down")])
    with pytest.raises(ConnectionError):
        agent.reply("hello")
    assert agent.contents == []


def test_a_summary_lost_to_an_api_error_has_to_be_shown_again(executor):
    """What happened live: the API failed after the summary was prepared but before
    the customer saw it. Their next "yes" must not book."""
    args = {
        "patient_name": "Ravi Kumar", "contact_number": PHONE, "department": "Dentistry",
        "doctor_id": "DOC-DEN-01", "date": "2026-12-14", "time": "10:00",
    }
    agent, client = make_agent(executor, [
        model_turn(call("c1", "book_appointment", args)),
        ConnectionError("503 high demand"),
        model_turn(call("c2", "book_appointment", args)),
        model_turn(say("Here are the details again. Shall I book it?")),
    ])
    with pytest.raises(ConnectionError):
        agent.reply("Book a dentist on Monday at 10 for Ravi Kumar")
    assert agent.reply("Yes, please book it") == "Here are the details again. Shall I book it?"
    [result] = function_responses(client.models.requests[3])
    assert result.response["status"] == "CONFIRMATION_REQUIRED"
