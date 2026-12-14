"""Startup pieces shared by the terminal chat (cli.py) and the web chat (web.py):
the .env file, command-line options, and the connection to Claude or Gemini."""

from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import importlib
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Protocol

from .agent import AgentEvent
from .config import PROVIDERS, Settings, choose_provider, load_env_file
from .tools import TOOL_NAMES, ToolExecutor

logger = logging.getLogger(__name__)

# What the customer sees while a tool runs, and once a write tool has submitted.
PROGRESS = {
    "check_appointment_availability": "checking appointment availability",
    "get_doctor_details": "looking up doctor details",
    "book_appointment": "validating the appointment",
    "get_flower_catalog": "looking up the flower catalog",
    "check_flower_stock": "checking stock",
    "calculate_order_total": "calculating the order total",
    "place_flower_order": "validating the order",
    "get_appointment_details": "looking up the appointment",
    "reschedule_appointment": "checking the new appointment time",
    "cancel_appointment": "checking the appointment",
    "get_order_details": "looking up the order",
    "cancel_flower_order": "checking the order",
}
SUBMITTED = {
    "book_appointment": "appointment booked",
    "place_flower_order": "order placed",
    "reschedule_appointment": "appointment rescheduled",
    "cancel_appointment": "appointment cancelled",
    "cancel_flower_order": "order cancelled",
}


def describe_event(event: AgentEvent) -> tuple[str, str] | None:
    """("progress", text) when a tool starts, ("done", text) when a write was submitted, else None."""
    if event.kind == "tool_call":
        return "progress", PROGRESS.get(event.tool, "working on it")
    if event.status == "confirmed":
        return "done", SUBMITTED.get(event.tool, "done")
    return None


ANTHROPIC_AUTH_HELP = """\
No working Claude API credentials were found. Set them up, then run this again:
  ant auth login                 # browser sign-in to your Claude Console account
  or put ANTHROPIC_API_KEY=... in the .env file (or export it)
To use Google Gemini instead, put GEMINI_API_KEY=... in the .env file."""

GEMINI_AUTH_HELP = """\
No working Gemini API key was found. Create one at https://aistudio.google.com/apikey,
put it in the .env file as GEMINI_API_KEY=... (or export it), then run this again."""

_RATE_LIMITED = "I'm getting a lot of requests right now. Please try again in a moment."
_BAD_REQUEST = "Sorry, something went wrong on my side. Please try again."
_SERVICE_TROUBLE = "The assistant service is having trouble. Please try again shortly."
_NO_CONNECTION = "I can't reach the assistant service. Check your connection and try again."
_TOO_SLOW = "The assistant is taking too long to answer right now. Please try again."
GEMINI_TIMEOUT_SECONDS = 90


def auth_help(provider: str) -> str:
    return ANTHROPIC_AUTH_HELP if provider == "anthropic" else GEMINI_AUTH_HELP


# --- .env, options and logging ---------------------------------------------------------


def load_env_files() -> None:
    """Load .env from the current folder, then from the project folder (the first to set a
    variable wins). Raises OSError or ValueError if a file can't be read."""
    candidates = [Path.cwd() / ".env", Path(__file__).resolve().parents[1] / ".env"]
    for path in dict.fromkeys(p.resolve() for p in candidates):
        load_env_file(path)


def add_common_arguments(parser: argparse.ArgumentParser, defaults: Settings) -> None:
    parser.add_argument(
        "--provider", default=defaults.provider, choices=["auto", *PROVIDERS],
        help="model provider; auto picks Claude if ANTHROPIC_API_KEY is set, else Gemini if GEMINI_API_KEY "
             "is set (default: %(default)s)",
    )
    parser.add_argument(
        "--model", default=None,
        help=f"model ID (default: {defaults.model} for anthropic, {defaults.gemini_model} for gemini)",
    )
    parser.add_argument(
        "--effort", default=defaults.effort, choices=["low", "medium", "high", "xhigh", "max"],
        help="Claude only: how much the model thinks (default: %(default)s)",
    )
    parser.add_argument("--db", default=defaults.db_path, help="SQLite file for the demo backend (default: %(default)s)")
    parser.add_argument(
        "--occupancy", type=float, default=defaults.simulated_occupancy,
        help="share of clinic slots shown as already booked, for demos (default: %(default)s)",
    )
    parser.add_argument(
        "--simulate-outage", action="append", default=[], choices=sorted(TOOL_NAMES), metavar="TOOL",
        help="make this tool report that the backend is unreachable (repeatable)",
    )
    parser.add_argument(
        "--no-fallbacks", action="store_true", help="Claude only: don't retry declined requests on a fallback model"
    )
    parser.add_argument("--verbose", action="store_true", help="log tool and API details to stderr")


def settings_from_args(args: argparse.Namespace, defaults: Settings) -> Settings:
    """Settings for the options given. Raises ValueError for an unknown provider."""
    provider = choose_provider(args.provider)
    settings = dataclasses.replace(
        defaults,
        provider=provider,
        effort=args.effort,
        db_path=args.db,
        simulated_occupancy=args.occupancy,
        refusal_fallbacks=defaults.refusal_fallbacks and not args.no_fallbacks,
    )
    if args.model:
        field = "model" if provider == "anthropic" else "gemini_model"
        settings = dataclasses.replace(settings, **{field: args.model})
    return settings


def configure_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )
    if not verbose:
        for name in ("anthropic", "google_genai", "httpx", "httpx2"):
            logging.getLogger(name).setLevel(logging.WARNING)


# --- Connecting to the model provider ----------------------------------------------------


class Agent(Protocol):
    def reply(self, user_text: str) -> str: ...


# Turns an API exception into (message, fatal), or None if it isn't an API failure.
# A fatal one (bad credentials, unknown model) won't go away by trying again.
ExplainError = Callable[[Exception], "tuple[str, bool] | None"]
EventHandler = Callable[[AgentEvent], None]


@dataclass(frozen=True)
class Connection:
    """An API client for one provider, shared by every conversation."""

    provider: str
    model: str
    explain: ExplainError
    _new_agent: Callable[[ToolExecutor, dt.datetime, EventHandler], Agent]

    def new_agent(self, executor: ToolExecutor, now: dt.datetime, on_event: EventHandler) -> Agent:
        """A new conversation. Each needs its own executor (it holds the confirmation gate)."""
        return self._new_agent(executor, now, on_event)


def connect(settings: Settings) -> Connection | None:
    """Create the API client for settings.provider ("anthropic" or "gemini").

    Returns None if no credentials are found; raises ImportError if the SDK isn't installed.
    """
    if settings.provider == "anthropic":
        return _connect_anthropic(settings)
    return _connect_gemini(settings)


def _connect_anthropic(settings: Settings) -> Connection | None:
    import anthropic

    from .agent import BookingAgent

    try:
        client = anthropic.Anthropic()
    except anthropic.AnthropicError:
        return None

    def explain(exc: Exception) -> tuple[str, bool] | None:
        if isinstance(exc, (anthropic.AuthenticationError, anthropic.PermissionDeniedError)):
            return ANTHROPIC_AUTH_HELP, True
        if isinstance(exc, anthropic.RateLimitError):
            return _RATE_LIMITED, False
        if isinstance(exc, anthropic.BadRequestError):
            logger.error("Bad request: %s", exc.message)
            return _BAD_REQUEST, False
        if isinstance(exc, anthropic.APIStatusError):
            logger.error("API error %s: %s", exc.status_code, exc.message)
            return _SERVICE_TROUBLE, False
        if isinstance(exc, anthropic.APIConnectionError):
            return _NO_CONNECTION, False
        return None

    def new_agent(executor: ToolExecutor, now: dt.datetime, on_event: EventHandler) -> Agent:
        return BookingAgent(client, executor, settings, now=now, on_event=on_event)

    return Connection("anthropic", settings.model, explain, new_agent)


def _connect_gemini(settings: Settings) -> Connection | None:
    from google import genai
    from google.genai import errors

    from .gemini_agent import GeminiBookingAgent

    try:
        # Reads GEMINI_API_KEY (or GOOGLE_API_KEY). Without a timeout, a busy model can
        # leave a request hanging for minutes. Busy (503) and rate-limit (429) answers are
        # common on the free tier and usually clear within seconds, so they are retried.
        client = genai.Client(
            http_options=genai.types.HttpOptions(
                timeout=GEMINI_TIMEOUT_SECONDS * 1000,
                retry_options=genai.types.HttpRetryOptions(
                    attempts=4, initial_delay=2.0, max_delay=20.0, http_status_codes=[429, 500, 502, 503, 504],
                ),
            )
        )
    except ValueError:
        return None
    timeouts = _transport_errors("TimeoutException")
    transport_errors = _transport_errors("TransportError")

    def explain(exc: Exception) -> tuple[str, bool] | None:
        if isinstance(exc, errors.ClientError):
            if exc.code in (401, 403) or "API key" in (exc.message or ""):
                return GEMINI_AUTH_HELP, True
            if exc.code == 404:
                return (
                    f"The Gemini model '{settings.gemini_model}' was not found ({exc.message}). "
                    "Choose another with --model.",
                    True,
                )
            if exc.code == 429:
                return _RATE_LIMITED, False
            logger.error("Bad request %s: %s", exc.code, exc.message)
            return _BAD_REQUEST, False
        if isinstance(exc, errors.APIError):
            logger.error("API error %s: %s", exc.code, exc.message)
            return _SERVICE_TROUBLE, False
        if isinstance(exc, timeouts):
            return _TOO_SLOW, False
        if isinstance(exc, transport_errors):
            return _NO_CONNECTION, False
        return None

    def new_agent(executor: ToolExecutor, now: dt.datetime, on_event: EventHandler) -> Agent:
        return GeminiBookingAgent(client, executor, settings, now=now, on_event=on_event)

    return Connection("gemini", settings.gemini_model, explain, new_agent)


def _transport_errors(name: str) -> tuple[type[Exception], ...]:
    """An exception class (TransportError, TimeoutException) from whichever HTTP library
    the Gemini SDK uses."""
    found = []
    for module in ("httpx", "httpx2"):
        try:
            found.append(getattr(importlib.import_module(module), name))
        except (ImportError, AttributeError):
            pass
    return tuple(found)
