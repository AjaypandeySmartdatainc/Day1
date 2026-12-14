"""Runtime settings. Every field can be overridden with a BOOKING_AGENT_* environment variable."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Mapping, MutableMapping


@dataclass(frozen=True)
class Settings:
    # "anthropic" (Claude), "gemini" (Google Gemini), or "auto": Claude if ANTHROPIC_API_KEY
    # is set, otherwise Gemini if GEMINI_API_KEY or GOOGLE_API_KEY is set.
    provider: str = "auto"
    model: str = "claude-opus-5-5"
    gemini_model: str = "gemini-3.6-flash"
    # Claude only. Claude Opus 5.5 always thinks; effort sets how much (low | medium | high | xhigh | max).
    effort: str = "medium"
    max_tokens: int = 16000
    # Claude only. Retry on a fallback model if the main model declines a request (server-side, beta).
    refusal_fallbacks: bool = True
    # Safety net against a runaway tool loop within one customer message.
    max_tool_rounds: int = 20
    timezone: str = "Asia/Kolkata"
    db_path: str = "booking_agent.db"
    # Demo only: share of clinic slots shown as already booked by other patients.
    simulated_occupancy: float = 0.3

    @classmethod
    def from_env(cls) -> Settings:
        overrides: dict[str, object] = {}
        for field in fields(cls):
            raw = os.environ.get(f"BOOKING_AGENT_{field.name.upper()}")
            if raw is None:
                continue
            if field.type == "bool":
                overrides[field.name] = raw.strip().lower() in {"1", "true", "yes", "on"}
            elif field.type == "int":
                overrides[field.name] = int(raw)
            elif field.type == "float":
                overrides[field.name] = float(raw)
            else:
                overrides[field.name] = raw
        return cls(**overrides)


def load_env_file(path: str | os.PathLike[str], environ: MutableMapping[str, str] = os.environ) -> list[str]:
    """Copy KEY=value lines from a .env file into the environment. Returns the names set.

    A variable that is already set in the environment keeps its value, and an
    empty value (a placeholder such as `GEMINI_API_KEY=`) sets nothing. A missing
    file is not an error; a line that isn't KEY=value raises ValueError.
    """
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    loaded = []
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].lstrip()
        key, sep, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if not sep or not _ENV_NAME.match(key):
            raise ValueError(f"{path}, line {number}: expected NAME=value")
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        else:
            value = value.split(" #", 1)[0].rstrip()  # drop a trailing comment
        if value and not environ.get(key):
            environ[key] = value
            loaded.append(key)
    return loaded


_ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

PROVIDERS = ("anthropic", "gemini")


def choose_provider(requested: str, environ: Mapping[str, str] = os.environ) -> str:
    """Resolve "auto" to a provider from the API keys that are set."""
    requested = requested.strip().lower()
    if requested in PROVIDERS:
        return requested
    if requested != "auto":
        raise ValueError(f"Unknown provider '{requested}'. Use one of: auto, {', '.join(PROVIDERS)}.")
    if environ.get("ANTHROPIC_API_KEY"):
        return "anthropic"
    if environ.get("GEMINI_API_KEY") or environ.get("GOOGLE_API_KEY"):
        return "gemini"
    return "anthropic"  # may still have credentials from `ant auth login`
