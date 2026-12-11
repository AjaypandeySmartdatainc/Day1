# Day 1 – Booking Agent (Lakshay Kumar)

An AI booking agent with a **Python FastAPI** backend and a **Next.js** chat UI. It handles two businesses:

1. **City Health Clinic** – book a doctor's appointment
2. **Bloom Flower Shop** – order flowers for delivery

You chat in plain English ("I need a pediatrician tomorrow"). The agent looks up doctors, slots and stock with tools, confirms the details with you, and makes the booking. Each tool call it makes is shown in the chat.

## Run it (Windows, one click)

**You need:** [Python 3.10+](https://www.python.org/downloads/) (tick "Add python.exe to PATH") and [Node.js 20.9+ LTS](https://nodejs.org/).

1. Get this branch:
   ```
   git clone -b LakshayKumar https://github.com/sdeitech/Day1.git
   ```
2. Double-click **`run.bat`** in the project folder.
3. The first time, it asks for an API key (Sarvam AI or Anthropic) and saves it in `backend\.env`.

`run.bat` then does everything else:

| Step | What it does |
|---|---|
| 1 | Checks Python 3.10+ |
| 2 | Creates `backend\.venv` and installs `backend\requirements.txt` (runs every time, so new requirements are picked up) |
| 3 | Checks for the API key in `backend\.env` |
| 4 | Runs the backend self-checks (`test_tools.py`) |
| 5 | Starts the FastAPI backend on http://127.0.0.1:8010 and waits until `/health` answers |
| 6 | Checks Node.js 20.9+ and runs `npm install` in `frontend` |
| 7 | Starts Next.js on http://localhost:3010, waits for it, and opens your browser |

It uses only paths relative to its own folder, so it works wherever you clone the repo. To stop the app, close the **Python backend** and **Next.js frontend** windows.

**See how it works:** click **How it works** in the app, or open http://localhost:3010/workflow.html. It's an animated, step-by-step walkthrough of one message going through the system.

## API keys

Keys live only in **`backend/.env`**, which git ignores, so it's never committed. See `backend/.env.example`:

```
SARVAM_API_KEY=      # used if set (model sarvam-105b)
ANTHROPIC_API_KEY=   # used otherwise (model claude-opus-5-5)
```

## How it works

```
Browser ─> Next.js page ─> /api/* route (proxy) ─> FastAPI :8010 ─> agent loop ─┬─> LLM (Sarvam / Claude)
                                                                                └─> tools ─> booking data
```

An agent is an LLM that can call your functions in a loop (`backend/agent.py`):

1. **Tools**: plain Python functions that read and change the booking data
   (`list_doctors`, `get_available_slots`, `book_appointment`, `list_products`, `place_order`).
2. **Schemas**: a JSON description of each tool, so the model knows what it can call.
3. **Loop**: send the chat plus tools to the model. If it asks for a tool, run it and send back the result. Repeat until it answers in plain text.

Both businesses use the same loop. Only the tools and the system prompt change.

Guard rails:
- The system prompt makes the agent summarise and get a "yes" before booking.
- Tools reject bad input (past dates, taken slots, more items than in stock). The error goes back to the model so it can ask the user again.

## Project layout

```
run.bat                     one-click launcher (Windows)
backend/                    Python FastAPI – the agent
  agent.py                  tools, schemas, agent loop (Sarvam + Claude); `python agent.py` = console chat
  api.py                    HTTP API: /health, /businesses, /bookings/{id}, /chat
  test_tools.py             checks tools and API routes without calling any model
  requirements.txt          anthropic, fastapi, uvicorn, httpx
  .env.example              template for backend/.env (your keys)
frontend/                   Next.js – the UI
  app/page.tsx              chat UI
  app/api/[...path]/route.ts  forwards /api/* to the backend (BACKEND_URL, default http://127.0.0.1:8010)
  public/workflow.html      animated "how it works" walkthrough
```

## Run manually (any OS)

```
cd backend
python -m venv .venv && .venv/bin/pip install -r requirements.txt   # Windows: .venv\Scripts\pip
cp .env.example .env    # then add your key
.venv/bin/python -m uvicorn api:app --port 8010

cd frontend             # in a second terminal
npm install
npm run dev             # http://localhost:3010
```

## Notes

- Bookings and chat sessions are kept in memory, so they reset when the backend restarts.
- Ports: backend `8010`, frontend `3010`. To change the frontend port, edit `FRONTEND_PORT` in `run.bat` and the `dev` script in `frontend/package.json`.
