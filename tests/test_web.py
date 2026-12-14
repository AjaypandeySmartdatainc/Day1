"""The browser chat server, run for real on a free port with a scripted agent."""

from __future__ import annotations

import http.client
import json
import threading

import pytest

from booking_agent.agent import AgentEvent
from booking_agent.web import ChatServer, Conversations, SharedDatabaseExecutor


class ScriptedAgent:
    def __init__(self, on_event) -> None:
        self.on_event = on_event
        self.heard: list[str] = []

    def reply(self, text: str) -> str:
        self.heard.append(text)
        if text == "network down":
            raise ConnectionError
        if text == "bad key":
            raise PermissionError
        if text == "bug":
            raise KeyError("oops")
        if text == "book it":
            self.on_event(AgentEvent("tool_call", "book_appointment"))
            self.on_event(AgentEvent("tool_result", "book_appointment", "confirmed"))
            return "Booked! Your reference is APT-20261212-A1B2C3."
        return f"You said: {text} (message {len(self.heard)})"


def explain(exc: Exception):
    if isinstance(exc, ConnectionError):
        return "Can't reach the assistant service.", False
    if isinstance(exc, PermissionError):
        return "No working API key.", True
    return None


@pytest.fixture
def server():
    srv = ChatServer(
        ("127.0.0.1", 0),
        conversations=Conversations(ScriptedAgent, limit=3),
        explain=explain,
        info={"provider": "gemini", "model": "test-model"},
    )
    thread = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    yield srv
    srv.shutdown()
    srv.server_close()


def request(server, method, path, body=None, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
    payload = body if isinstance(body, (bytes, type(None))) else json.dumps(body).encode()
    sent = {"Content-Type": "application/json"} if payload is not None else {}
    sent.update(headers or {})
    conn.request(method, path, body=payload, headers=sent)
    response = conn.getresponse()
    data = response.read()
    conn.close()
    return response, data


def chat(server, message, conversation_id=None):
    response, data = request(server, "POST", "/api/chat", {"conversation_id": conversation_id, "message": message})
    assert response.status == 200, data
    assert response.getheader("Content-Type").startswith("application/x-ndjson")
    return [json.loads(line) for line in data.decode().splitlines()]


def test_serves_the_page_and_info(server):
    response, data = request(server, "GET", "/")
    assert response.status == 200
    assert b"<title>Booking Assistant</title>" in data
    assert "frame-ancestors 'none'" in response.getheader("Content-Security-Policy")
    response, data = request(server, "GET", "/api/info")
    assert json.loads(data) == {"provider": "gemini", "model": "test-model"}
    response, _ = request(server, "GET", "/nothing-here")
    assert response.status == 404


def test_a_conversation_keeps_its_history(server):
    first = chat(server, "hello")
    assert first[0]["type"] == "conversation" and first[0]["new"] is True
    conversation_id = first[0]["conversation_id"]
    assert first[-1] == {"type": "reply", "text": "You said: hello (message 1)"}

    second = chat(server, "again", conversation_id)
    assert second[0] == {"type": "conversation", "conversation_id": conversation_id, "new": False}
    assert second[-1]["text"] == "You said: again (message 2)"

    # Another tab is a separate conversation.
    other = chat(server, "hi")
    assert other[0]["conversation_id"] != conversation_id
    assert other[-1]["text"] == "You said: hi (message 1)"


def test_progress_and_submissions_are_streamed_before_the_reply(server):
    events = chat(server, "book it")
    assert [e["type"] for e in events] == ["conversation", "progress", "done", "reply"]
    assert events[1]["text"] == "validating the appointment"
    assert events[2]["text"] == "appointment booked"


def test_api_failures_become_error_events(server):
    assert chat(server, "network down")[-1] == {"type": "error", "text": "Can't reach the assistant service.", "fatal": False}
    assert chat(server, "bad key")[-1] == {"type": "error", "text": "No working API key.", "fatal": True}
    bug = chat(server, "bug")[-1]
    assert bug["type"] == "error" and "something went wrong" in bug["text"]


def test_reset_and_unknown_conversations_start_fresh(server):
    conversation_id = chat(server, "hello")[0]["conversation_id"]
    response, _ = request(server, "POST", "/api/reset", {"conversation_id": conversation_id})
    assert response.status == 200
    after = chat(server, "hello", conversation_id)
    assert after[0]["new"] is True and after[0]["conversation_id"] != conversation_id
    assert chat(server, "x", "made-up-id")[0]["new"] is True


def test_oldest_conversations_are_dropped_beyond_the_limit(server):
    first = chat(server, "one")[0]["conversation_id"]
    for _ in range(3):
        chat(server, "another tab")
    assert chat(server, "back", first)[0]["new"] is True


@pytest.mark.parametrize(
    ("body", "headers", "status"),
    [
        ({"message": "hi"}, {"Origin": "https://evil.example"}, 403),
        ({"message": "hi"}, {"Host": "evil.example:8000"}, 403),
        (b"message=hi", {"Content-Type": "application/x-www-form-urlencoded"}, 415),
        (b"not json", {}, 400),
        (["a", "list"], {}, 400),
        ({"message": "   "}, {}, 400),
        ({"message": "x" * 2001}, {}, 400),
    ],
)
def test_bad_or_cross_site_requests_are_refused(server, body, headers, status):
    response, data = request(server, "POST", "/api/chat", body, headers)
    assert response.status == status
    assert "error" in json.loads(data)


def test_same_origin_requests_are_accepted(server):
    port = server.server_address[1]
    response, _ = request(server, "POST", "/api/chat", {"message": "hi"}, {"Origin": f"http://127.0.0.1:{port}"})
    assert response.status == 200


def test_tool_calls_from_all_conversations_share_one_database_lock(clinic, florist):
    lock = threading.Lock()
    executor = SharedDatabaseExecutor(clinic, florist, db_lock=lock)
    with lock:
        # While another conversation holds the database, this call has to wait.
        worker = threading.Thread(target=executor.execute, args=("get_flower_catalog", {}))
        worker.start()
        worker.join(timeout=0.2)
        assert worker.is_alive()
    worker.join(timeout=5)
    assert not worker.is_alive()
