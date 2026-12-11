# Day 1 – Booking Agent (Lakshay Kumar)

A console booking agent in Python. It handles two businesses:

1. **City Health Clinic** – book a doctor's appointment
2. **Bloom Flower Shop** – order flowers for delivery

You chat in plain English ("I need a pediatrician tomorrow"). The agent looks up doctors, slots and stock, confirms the details with you, and makes the booking.

## How the agent works

An agent is an LLM that can call your functions in a loop:

1. **Tools** – plain Python functions that read and change the booking data
   (`list_doctors`, `get_available_slots`, `book_appointment`, `list_products`, `place_order`).
2. **Schemas** – a JSON description of each tool, so the model knows what it can call.
3. **Loop** – send the chat to the model. If it asks for a tool, run it and send back the result. Repeat until it answers the user in plain text.

Both businesses use the same loop. Only the tools and the system prompt change.

Safety rules in the prompt and tools:
- The agent must summarise the booking and get a "yes" before booking.
- Tools reject bad input (past dates, taken slots, more items than in stock). The error goes back to the model so it can ask the user again.
- Every tool call is printed as `[tool] ...` so you can watch the agent work.

## Run it (Windows)

Requires Python 3.10+.

1. Get an API key from **one** of:
   - Sarvam AI (model `sarvam-105b`) – save it once:
     ```
     setx SARVAM_API_KEY "<your key>"
     ```
   - Anthropic (model `claude-opus-5-5`) – save it once:
     ```
     setx ANTHROPIC_API_KEY "<your key>"
     ```
   Open a new terminal after `setx`. If neither is saved, `run.bat` asks for a key when it starts.
2. Double-click **`run.bat`**. It installs the dependency and starts the agent.
3. Choose `1` (clinic) or `2` (flower shop) and start chatting. Type `exit` to quit.

If `SARVAM_API_KEY` is set, the agent uses Sarvam AI; otherwise it uses Claude.

Other platforms:
```
pip install -r requirements.txt
python booking_agent.py
```

## Example

```
You: I need a pediatrician tomorrow
   [tool] list_doctors({})
   [tool] get_available_slots({'doctor': 'Dr. Rao', 'date': '2026-12-12'})
Agent: Dr. Rao has slots at 10:00, 11:00, 12:00, 14:00, 15:00, 16:00. Which time?
You: 11:00, name Asha Verma, phone 9876543210
Agent: Please confirm: Dr. Rao, 2026-12-12 at 11:00 for Asha Verma. Yes?
You: yes
   [tool] book_appointment({...})
Agent: Confirmed! Confirmation ID: APT-EA0FD6
```

## Files

| File | What it is |
|---|---|
| `booking_agent.py` | The agent: tools, schemas and the agent loop (Claude and Sarvam) |
| `test_tools.py` | Checks the booking tools without calling any API: `python test_tools.py` |
| `run.bat` | One-click launcher for Windows |
| `requirements.txt` | Python dependency (`anthropic`, which also brings `httpx`) |

## Notes

- Bookings are kept in memory and are lost when the app closes.
- Never commit API keys. The app reads them only from environment variables.
