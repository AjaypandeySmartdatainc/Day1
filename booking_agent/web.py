"""Chat with the booking agent in the browser: python -m booking_agent.web

Serves one page (static/index.html) and a small JSON API, by default to this
computer only:

  GET  /            the chat page
  GET  /api/info    {"provider": ..., "model": ...}
  POST /api/chat    {"conversation_id"?: str, "message": str}
                    -> newline-delimited JSON events, sent as they happen:
                       {"type": "conversation", "conversation_id", "new"}  always first
                       {"type": "progress", "text"}   a tool started ("checking stock")
                       {"type": "done", "text"}       a booking/order/change was submitted
                       {"type": "reply", "text"}      the assistant's answer
                       {"type": "error", "text", "fatal"}
  POST /api/reset   {"conversation_id": str} ends that conversation

Each browser tab is one conversation with its own agent and confirmation gate.
All conversations share the API client and the booking database.
"""

from __future__ import annotations

import argparse
import json
import logging
import secrets
import sys
import threading
from collections import OrderedDict
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit

from .agent import AgentEvent
from .backend import ClinicService, Database, FloristService, ServiceUnavailableError, business_clock
from .config import Settings
from .runtime import (
    Agent,
    ExplainError,
    add_common_arguments,
    auth_help,
    configure_logging,
    connect,
    describe_event,
    load_env_files,
    settings_from_args,
)
from .tools import ToolExecutor, ToolOutcome

logger = logging.getLogger(__name__)

PAGE = Path(__file__).with_name("static") / "index.html"
MAX_BODY_BYTES = 16_000
MAX_MESSAGE_CHARS = 2_000
MAX_CONVERSATIONS = 200  # the least recently used one is dropped beyond this
LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
UNEXPECTED_ERROR = "Sorry, something went wrong on our side. Please try again."
_PAGE_POLICY = (
    "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; frame-ancestors 'none'"
)

EventHandler = Callable[[AgentEvent], None]
AgentFactory = Callable[[EventHandler], Agent]


class SharedDatabaseExecutor(ToolExecutor):
    """One conversation's executor. Tool calls from all conversations take turns,
    because they share one SQLite connection."""

    def __init__(self, *args: Any, db_lock: threading.Lock, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._db_lock = db_lock

    def execute(self, name: str, tool_input: dict[str, Any]) -> ToolOutcome:
        with self._db_lock:
            return super().execute(name, tool_input)


class Conversation:
    """One browser tab's conversation. Hold `lock` while calling reply()."""

    def __init__(self, conversation_id: str, new_agent: AgentFactory) -> None:
        self.id = conversation_id
        self.lock = threading.Lock()
        self._listener: EventHandler | None = None
        self._agent = new_agent(self._on_event)

    def reply(self, text: str, listener: EventHandler) -> str:
        self._listener = listener
        try:
            return self._agent.reply(text)
        finally:
            self._listener = None

    def _on_event(self, event: AgentEvent) -> None:
        if self._listener is not None:
            self._listener(event)


class Conversations:
    def __init__(self, new_agent: AgentFactory, limit: int = MAX_CONVERSATIONS) -> None:
        self._new_agent = new_agent
        self._limit = limit
        self._lock = threading.Lock()
        self._items: OrderedDict[str, Conversation] = OrderedDict()

    def get_or_start(self, conversation_id: object) -> tuple[Conversation, bool]:
        """The conversation with this ID, or a new one. The flag is True if it is new."""
        with self._lock:
            found = self._items.get(conversation_id) if isinstance(conversation_id, str) else None
            if found is not None:
                self._items.move_to_end(found.id)
                return found, False
            conversation = Conversation(secrets.token_urlsafe(16), self._new_agent)
            self._items[conversation.id] = conversation
            if len(self._items) > self._limit:
                self._items.popitem(last=False)
            return conversation, True

    def end(self, conversation_id: object) -> None:
        if isinstance(conversation_id, str):
            with self._lock:
                self._items.pop(conversation_id, None)


class ChatServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(
        self,
        address: tuple[str, int],
        *,
        conversations: Conversations,
        explain: ExplainError,
        info: dict[str, str],
    ) -> None:
        super().__init__(address, ChatHandler)
        self.conversations = conversations
        self.explain = explain
        self.info = info
        self.loopback_only = address[0] in LOOPBACK_HOSTS


class ChatHandler(BaseHTTPRequestHandler):
    server: ChatServer
    # HTTP/1.0: every response ends by closing the connection, so /api/chat can
    # stream its events without a Content-Length.
    protocol_version = "HTTP/1.0"
    server_version = "BookingAssistant"
    sys_version = ""
    _client_gone = False

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        if path in ("/", "/index.html"):
            self._send(HTTPStatus.OK, PAGE.read_bytes(), "text/html; charset=utf-8")
        elif path == "/api/info":
            self._send_json(HTTPStatus.OK, self.server.info)
        else:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found."})

    def do_POST(self) -> None:
        path = urlsplit(self.path).path
        if path not in ("/api/chat", "/api/reset"):
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found."})
            return
        refusal = self._refusal()
        if refusal:
            self._send_json(refusal[0], {"error": refusal[1]})
            return
        body = self._read_json()
        if body is None:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Send a JSON object of at most {MAX_BODY_BYTES} bytes."})
        elif path == "/api/reset":
            self.server.conversations.end(body.get("conversation_id"))
            self._send_json(HTTPStatus.OK, {"ok": True})
        else:
            self._chat(body)

    def _chat(self, body: dict[str, Any]) -> None:
        message = body.get("message")
        if not isinstance(message, str) or not message.strip():
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Type a message first."})
            return
        if len(message) > MAX_MESSAGE_CHARS:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Messages can be at most {MAX_MESSAGE_CHARS} characters."})
            return
        conversation, started = self.server.conversations.get_or_start(body.get("conversation_id"))

        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self._common_headers()
        self.end_headers()
        self._emit({"type": "conversation", "conversation_id": conversation.id, "new": started})

        def on_event(event: AgentEvent) -> None:
            described = describe_event(event)
            if described:
                self._emit({"type": described[0], "text": described[1]})

        with conversation.lock:
            try:
                reply = conversation.reply(message.strip(), on_event)
            except Exception as exc:
                handled = self.server.explain(exc)
                if handled is None:
                    logger.exception("Unexpected failure in a conversation")
                    handled = (UNEXPECTED_ERROR, False)
                text, fatal = handled
                self._emit({"type": "error", "text": text, "fatal": fatal})
            else:
                self._emit({"type": "reply", "text": reply})

    def _refusal(self) -> tuple[HTTPStatus, str] | None:
        """Refuse requests that a web page on another site could send through the user's browser."""
        host = self.headers.get("Host", "")
        if self.server.loopback_only and (urlsplit(f"//{host}").hostname or "") not in LOOPBACK_HOSTS:
            return HTTPStatus.FORBIDDEN, "Requests must be addressed to this computer."
        origin = self.headers.get("Origin")
        if origin is not None and urlsplit(origin).netloc != host:
            return HTTPStatus.FORBIDDEN, "Requests from other websites are not allowed."
        if self.headers.get_content_type() != "application/json":
            return HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "Send JSON with Content-Type: application/json."
        return None

    def _read_json(self) -> dict[str, Any] | None:
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            return None
        if not 0 < length <= MAX_BODY_BYTES:
            return None
        try:
            body = json.loads(self.rfile.read(length))
        except ValueError:  # bad JSON or bad UTF-8
            return None
        return body if isinstance(body, dict) else None

    def _emit(self, event: dict[str, Any]) -> None:
        if self._client_gone:
            return
        try:
            self.wfile.write(json.dumps(event, ensure_ascii=False).encode() + b"\n")
            self.wfile.flush()
        except OSError:
            # The tab was closed. The conversation carries on, and the reply stays in its history.
            self._client_gone = True

    def _send_json(self, status: HTTPStatus, data: dict[str, Any]) -> None:
        self._send(status, json.dumps(data, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def _send(self, status: HTTPStatus, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self._common_headers()
        if content_type.startswith("text/html"):
            self.send_header("Content-Security-Policy", _PAGE_POLICY)
        self.end_headers()
        self.wfile.write(body)

    def _common_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")

    def log_message(self, format: str, *args: Any) -> None:
        logger.info("%s %s", self.address_string(), format % args)


def main(argv: list[str] | None = None) -> int:
    try:
        load_env_files()
    except (OSError, ValueError) as exc:
        print(f"Could not read the .env file: {exc}", file=sys.stderr)
        return 2
    defaults = Settings.from_env()
    parser = argparse.ArgumentParser(
        prog="python -m booking_agent.web",
        description="Chat with the clinic appointment and flower order booking agent in your browser.",
    )
    parser.add_argument("--host", default="127.0.0.1", help="address to listen on (default: %(default)s, this computer only)")
    parser.add_argument("--port", type=int, default=8000, help="port to listen on (default: %(default)s)")
    add_common_arguments(parser, defaults)
    args = parser.parse_args(argv)
    configure_logging(args.verbose)
    try:
        settings = settings_from_args(args, defaults)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2

    try:
        connection = connect(settings)
    except ImportError as exc:
        print(f"The SDK for {settings.provider} is not installed ({exc}). Run: pip install -r requirements.txt", file=sys.stderr)
        return 1
    if connection is None:
        print(auth_help(settings.provider), file=sys.stderr)
        return 1

    clock = business_clock(settings.timezone)
    try:
        db = Database(settings.db_path)
    except ServiceUnavailableError as exc:
        print(f"Could not open the booking database at {settings.db_path}: {exc.__cause__}", file=sys.stderr)
        return 1
    try:
        clinic = ClinicService(db, clock, simulated_occupancy=settings.simulated_occupancy)
        florist = FloristService(db, clock)
        db_lock = threading.Lock()
        outage = frozenset(args.simulate_outage)

        def new_agent(on_event: EventHandler) -> Agent:
            executor = SharedDatabaseExecutor(clinic, florist, unavailable_tools=outage, db_lock=db_lock)
            return connection.new_agent(executor, clock(), on_event)

        try:
            server = ChatServer(
                (args.host, args.port),
                conversations=Conversations(new_agent),
                explain=connection.explain,
                info={"provider": connection.provider, "model": connection.model},
            )
        except OSError as exc:
            print(f"Could not listen on {args.host}:{args.port} ({exc.strerror}). Try another --port.", file=sys.stderr)
            return 1
        shown_host = "localhost" if args.host in ("", "0.0.0.0", "::") else args.host
        print(f"Booking assistant ({connection.model}) is running.", flush=True)
        print(f"Open http://{shown_host}:{server.server_address[1]} in your browser. Press Ctrl+C to stop.", flush=True)
        if not server.loopback_only:
            print("Note: anyone who can reach this computer over the network can use this chat.")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nStopped.")
        finally:
            server.server_close()
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
