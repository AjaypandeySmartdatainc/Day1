"""Reading API keys and settings from a .env file."""

from __future__ import annotations

import pytest

from booking_agent.config import load_env_file


def test_reads_keys_values_quotes_and_comments(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# a comment\n"
        "\n"
        "GEMINI_API_KEY=abc123\n"
        'QUOTED="has spaces # and a hash"\n'
        "export EXPORTED='single'\n"
        "WITH_COMMENT=gemini   # auto | gemini | anthropic\n"
        "  SPACED  =  value  \n",
        encoding="utf-8",
    )
    environ: dict[str, str] = {}
    loaded = load_env_file(env_file, environ)
    assert environ == {
        "GEMINI_API_KEY": "abc123",
        "QUOTED": "has spaces # and a hash",
        "EXPORTED": "single",
        "WITH_COMMENT": "gemini",
        "SPACED": "value",
    }
    assert loaded == list(environ)


def test_empty_placeholders_and_existing_variables_are_left_alone(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("GEMINI_API_KEY=\nANTHROPIC_API_KEY=from-file\nEMPTY_IN_SHELL=filled\n", encoding="utf-8")
    environ = {"ANTHROPIC_API_KEY": "from-shell", "EMPTY_IN_SHELL": ""}
    assert load_env_file(env_file, environ) == ["EMPTY_IN_SHELL"]
    assert environ == {"ANTHROPIC_API_KEY": "from-shell", "EMPTY_IN_SHELL": "filled"}


def test_a_missing_file_is_fine(tmp_path):
    assert load_env_file(tmp_path / ".env", {}) == []


@pytest.mark.parametrize("line", ["GEMINI_API_KEY: abc", "just some text", "BAD NAME=1"])
def test_a_malformed_line_is_reported_with_its_number(tmp_path, line):
    env_file = tmp_path / ".env"
    env_file.write_text(f"# keys\n{line}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="line 2"):
        load_env_file(env_file, {})
