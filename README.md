# Booking Assistant

A chat assistant that books clinic appointments and flower deliveries. Customers chat
with it instead of filling in a form. It also helps with bookings they already have:
looking them up, rescheduling and cancelling.

It runs on **Google Gemini** or **Anthropic Claude**, in the browser or in the terminal.
The clinic and the flower shop are a demo backend (a local SQLite database with sample
doctors, flowers and prices), so you can try everything without real systems.

## Quick start

Open a terminal in the project folder and run these steps.

**1. First time only: install**

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
```

**2. First time only: add your API key.** Open `.env` and put your key after the `=`:

```
GEMINI_API_KEY=your-key-here
```

**3. Every time: start it**

```bash
.venv/bin/python -m booking_agent.web
```

Then open <http://127.0.0.1:8000> in your browser and start chatting.
To stop it, press `Ctrl+C` in the terminal.

Prefer the terminal? Run `.venv/bin/python -m booking_agent` instead (type `quit` to exit).

On Windows, use `.venv\Scripts\python` instead of `.venv/bin/python`, and
`copy .env.example .env` instead of `cp`.

## What it can do

| Clinic | Flower shop |
|---|---|
| Book an appointment (checks the doctor's free slots) | Order flowers for delivery (checks stock, prices the order) |
| Look up an appointment | Look up an order |
| Reschedule an appointment | Cancel an order |
| Cancel an appointment | |
| Answer questions about doctors, fees and opening days | Answer questions about flowers, prices and delivery cities |

Built-in safeguards:

- **Nothing is booked, ordered, moved or cancelled without the customer's "yes".** The
  assistant first shows a summary, and the code only submits it after the customer replies.
  This is enforced in code, not only in the AI's instructions.
- **Existing bookings need two details:** the reference number (`APT-...` or `FLR-...`)
  and the phone number used to book. If either is wrong, the reply doesn't say which.
- Prices, free slots and stock always come from the backend, never from the AI's guesses.

## Setup

You need Python 3.10 or newer.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
```

Then open `.env` and add an API key:

```
GEMINI_API_KEY=your-key-here
```

- Gemini key: create one at <https://aistudio.google.com/apikey>
- Claude key: create one in the Claude Console and put it in `ANTHROPIC_API_KEY`

`.env` is ignored by git, so your key is never committed. Don't paste keys into the code.

## Run it

### In the browser

```bash
.venv/bin/python -m booking_agent.web
```

Open <http://127.0.0.1:8000>. Press `Ctrl+C` in the terminal to stop.

The page shows what the assistant is doing ("Checking appointment availability…"), marks
completed bookings with a green ✓, and makes reference numbers click-to-copy. Each browser
tab is its own conversation, and **New chat** starts a fresh one. By default only your own
computer can open the page.

### In the terminal

```bash
.venv/bin/python -m booking_agent
```

Type your messages and `quit` to exit.

### Things to try

- `Book a dentist appointment tomorrow at 11am for Asha Verma, phone 9876543210`
- `I want to send 12 red roses to Mumbai on Friday`
- `Which doctors work on Saturdays?`
- `Look up my appointment APT-...` (use a reference it gave you, plus the phone number)
- `Move my appointment to 3pm` / `Cancel my order`

## Options

Both commands accept these options. Add `--help` to see them all.

| Option | What it does |
|---|---|
| `--provider gemini` / `anthropic` | Choose the AI. The default `auto` uses Claude if `ANTHROPIC_API_KEY` is set, otherwise Gemini. |
| `--model NAME` | Use a different model, e.g. `--model gemini-3.5-flash` |
| `--db FILE` | Database file (default `booking_agent.db`). Delete it to start fresh. |
| `--occupancy 0.3` | Share of clinic slots shown as already taken, to make demos realistic. Use `0` for none. |
| `--simulate-outage TOOL` | Pretend part of the backend is down, to see how the assistant handles it |
| `--verbose` | Log every tool call and API request |
| `--port 8000` | (web only) Port for the page |

The same settings can go in `.env` as `BOOKING_AGENT_<NAME>`, for example
`BOOKING_AGENT_GEMINI_MODEL=gemini-3.6-flash` or `BOOKING_AGENT_PROVIDER=gemini`.
Options given on the command line win over `.env`.

## Business rules (demo values)

| Rule | Value | Where to change it |
|---|---|---|
| Clinic hours | Monday to Saturday, 30-minute slots, each doctor's own hours | `booking_agent/backend/seed_data.py` |
| Booking window | Up to 60 days ahead | `BOOKING_WINDOW_DAYS` in `backend/clinic.py` |
| Reschedule or cancel an appointment | Until 30 minutes before it starts | `MIN_NOTICE_MINUTES` in `backend/clinic.py` |
| Same-day flower delivery | Order before 2:00 PM | `SAME_DAY_CUTOFF` in `backend/florist.py` |
| Cancel a flower order | Until the day before delivery | `CANCELLATION_DAYS_BEFORE_DELIVERY` in `backend/florist.py` |
| Tax | 5% on flowers and delivery | `TAX_RATE_BASIS_POINTS` in `backend/florist.py` |
| Delivery cities | Mumbai, Navi Mumbai, Thane, Pune, Bengaluru, Delhi, Hyderabad | `seed_data.py` |

The assistant can't change a flower order's details (it suggests cancelling and ordering
again), and it doesn't handle payments or refunds.

## Tests

```bash
.venv/bin/python -m pytest
```

The tests use scripted stand-ins for the AI, so they need no API key and cost nothing.

## Troubleshooting

| Message | What to do |
|---|---|
| "No working Gemini API key was found" | Check `GEMINI_API_KEY` in `.env`: no spaces or quotes around the key. |
| "I'm getting a lot of requests right now" | You've hit your key's rate limit (the free tier allows only a few requests per minute). Wait a minute and try again. |
| "The assistant service is having trouble" / "taking too long" | The model is overloaded. Try again, or switch to another model with `--model`. |
| "The Gemini model '...' was not found" | That model name isn't available to your key. Use `--model` with another one. |
| "Could not listen on 127.0.0.1:8000" | Something else is using the port. Add `--port 8001`. |

The assistant retries busy and rate-limited requests a few times on its own before
showing these messages.

## Project layout

```
booking_agent/
  web.py              browser chat: web server
  static/index.html   browser chat: the page
  cli.py              terminal chat
  runtime.py          startup shared by both: .env, options, connecting to Gemini or Claude
  agent.py            the Claude agent (tool-use loop)
  gemini_agent.py     the Gemini agent (same loop, Gemini API)
  system_prompt.md    the assistant's instructions
  tools.py            the tools the AI can call, and the "confirm before submitting" gate
  config.py           settings and .env loading
  backend/            demo clinic and flower shop (SQLite)
    clinic.py         doctors, free slots, bookings, reschedules, cancellations
    florist.py        catalog, stock, prices, orders, cancellations
    seed_data.py      sample doctors, flowers, prices, delivery cities
tests/                automated tests
```

To connect real systems, replace `ClinicService` and `FloristService` in `backend/` with
classes that call your own APIs, keeping the same method names and return shapes.
