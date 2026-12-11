"""
action_logger.py
----------------
We do NOT have real APIs for the flower shop or the clinic yet.
So, instead of calling an API, every tool calls log_action(), which:
  1. prints the action in the terminal, and
  2. saves the same line in the file "actions.log".

Later, when a real API is ready, you only change the tool functions.
"""

import json
from datetime import datetime
from pathlib import Path

# actions.log is created next to this file (inside the Backend folder)
LOG_FILE = Path(__file__).parent / "actions.log"


def log_action(industry: str, action: str, details: dict) -> None:
    """Print one action and save it in actions.log."""
    time_now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{time_now}] [{industry.upper()}] {action} -> {json.dumps(details)}"

    print("📝 ACTION LOG:", line)

    with open(LOG_FILE, "a", encoding="utf-8") as file:
        file.write(line + "\n")
