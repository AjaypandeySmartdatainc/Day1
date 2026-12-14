"""Interactive chat in the terminal: python -m booking_agent

For a chat page in the browser, run python -m booking_agent.web instead.
"""

from __future__ import annotations

import argparse
import sys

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
from .tools import ToolExecutor


def _dim(text: str) -> str:
    return f"\033[2m{text}\033[0m" if sys.stdout.isatty() else text


def _print_event(event: AgentEvent) -> None:
    described = describe_event(event)
    if described:
        print(_dim(f"  ... {described[1]}"))


def main(argv: list[str] | None = None) -> int:
    try:
        load_env_files()
    except (OSError, ValueError) as exc:
        print(f"Could not read the .env file: {exc}", file=sys.stderr)
        return 2
    defaults = Settings.from_env()
    parser = argparse.ArgumentParser(
        prog="python -m booking_agent",
        description="Chat with the clinic appointment and flower order booking agent in the terminal.",
    )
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
        executor = ToolExecutor(
            ClinicService(db, clock, simulated_occupancy=settings.simulated_occupancy),
            FloristService(db, clock),
            unavailable_tools=frozenset(args.simulate_outage),
        )
        agent = connection.new_agent(executor, clock(), _print_event)
        return _chat(agent, connection.explain, connection.model)
    finally:
        db.close()


def _chat(agent: Agent, explain: ExplainError, model: str) -> int:
    print(
        f"Booking assistant ({model}): book, check, reschedule or cancel clinic appointments and flower orders. "
        "Type 'quit' to exit.\n"
    )
    while True:
        try:
            text = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not text:
            continue
        if text.lower() in {"quit", "exit"}:
            return 0
        try:
            reply = agent.reply(text)
        except Exception as exc:
            handled = explain(exc)
            if handled is None:
                raise
            message, fatal = handled
            if fatal:
                print(message, file=sys.stderr)
                return 1
            print(f"Assistant: {message}\n")
        else:
            print(f"Assistant: {reply}\n")
