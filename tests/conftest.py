from __future__ import annotations

import datetime as dt
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from booking_agent.backend import ClinicService, Database, FloristService
from booking_agent.tools import ToolExecutor

IST = ZoneInfo("Asia/Kolkata")
NOW = dt.datetime(2026, 12, 11, 10, 0, tzinfo=IST)  # Friday, 10:00 AM
TOMORROW = "2026-12-12"  # Saturday


class FakeClock:
    def __init__(self, now: dt.datetime) -> None:
        self.now = now

    def __call__(self) -> dt.datetime:
        return self.now


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock(NOW)


@pytest.fixture
def db():
    database = Database(":memory:")
    yield database
    database.close()


@pytest.fixture
def clinic(db, clock) -> ClinicService:
    return ClinicService(db, clock)


@pytest.fixture
def florist(db, clock) -> FloristService:
    return FloristService(db, clock)


@pytest.fixture
def executor(clinic, florist) -> ToolExecutor:
    return ToolExecutor(clinic, florist)


# --- A scripted stand-in for anthropic.Anthropic ---------------------------------


class FakeMessages:
    def __init__(self, responses: list) -> None:
        self._responses = list(responses)
        self.requests: list[dict] = []

    def create(self, **kwargs):
        # Copy the list: the agent keeps appending to the same one.
        self.requests.append({**kwargs, "messages": list(kwargs["messages"])})
        item = self._responses.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


class FakeClient:
    def __init__(self, responses: list) -> None:
        self.beta = SimpleNamespace(messages=FakeMessages(responses))


def text(value: str):
    return SimpleNamespace(type="text", text=value)


def thinking():
    return SimpleNamespace(type="thinking", thinking="", signature="sig")


def tool_use(block_id: str, name: str, tool_input: dict):
    return SimpleNamespace(type="tool_use", id=block_id, name=name, input=tool_input)


def response(*blocks, stop_reason: str = "end_turn"):
    return SimpleNamespace(content=list(blocks), stop_reason=stop_reason, stop_details=None, usage=None)
