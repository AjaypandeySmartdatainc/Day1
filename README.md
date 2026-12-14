# Interactive Booking & Utility AI Assistant (LangChain `create_agent` + Gemini)

A stateful, multi-turn conversational AI assistant built with **LangChain (`langchain.agents.create_agent`)**, **LangGraph persistence/interrupts**, **Google Gemini** (`langchain-google-genai`), **Pydantic v2**, and **Flask**.

It resolves ambiguous requests (for example, *"Book me a room"* → **Hotel Room** vs. **Clinical Appointment**), collects and validates required domain slots, supports mid-conversation intent switching, runs availability/weather tools, presents interactive tap-tap controls and option cards, and confirms with the user via middleware before executing bookings using LangGraph `interrupt()` and `Command(resume=...)`.

---

## Table of Contents

- [Key Features](#key-features)
- [Supported Domains & Intents](#supported-domains--intents)
- [Architecture & LangGraph Workflow](#architecture--langgraph-workflow)
- [Tools & External Integrations](#tools--external-integrations)
- [Web UI & REST API](#web-ui--rest-api)
- [Interactive CLI](#interactive-cli)
- [Project Structure](#project-structure)
- [Setup & Configuration](#setup--configuration)
- [Running the Assistant](#running-the-assistant)
- [Testing](#testing)

---

## Key Features

- **Intent Disambiguation**: Automatically detects underspecified requests (such as *"book me a room"*) or low-confidence classifications (below `0.70` confidence) and asks the user to clarify from candidate domains (up to `3` clarification attempts before graceful fallback).
- **Multi-Domain Slot Filling & Validation**: Uses Pydantic v2 models in `DOMAIN_REGISTRY` to validate extracted slots, coerce natural numeric strings (e.g., `"2 guests"` → `2`, `"60 minutes"` → `60`), enforce constraints (e.g., `check_out_date` must be after `check_in_date`), and re-prompt with specific error notes on invalid values (up to `6` slot attempts).
- **Mid-Conversation Intent Switching**: If a user changes their mind mid-flow (e.g., switching from a hotel booking to a flight), compatible slots are preserved while incompatible slots and prior search results are cleared.
- **Human-in-the-Loop Interrupts**: Pauses graph execution cleanly at greetings, disambiguation, slot prompts, hotel selection, and final booking confirmation via LangGraph `interrupt()`, resuming seamlessly with `Command(resume=...)` across both Web and CLI clients.
- **Confirmation with Edit & Cancel Support**: Before finalizing a booking, the assistant summarizes all collected details and availability notes. Users can **confirm**, **request edits** (returning to intent/slot processing), or **cancel** at any point.
- **Interactive Tap-Tap Controls & Option Cards**: In the Flask Web UI, missing flight and hotel preferences are surfaced as clickable date/chip selectors, and search results are rendered as interactive flight and hotel cards with external booking links.
- **Live State Inspector & SQLite Persistence**: All user profiles/preferences, conversation checkpoints, chat messages, search/weather history, and confirmed bookings are persisted in SQLite (`data/booking_agent.db` by default, configurable via `BOOKING_DB_PATH`). The Web UI includes a side panel showing real-time LangGraph state plus saved bookings and recent conversations across reloads.
- **Middleware-Enforced Validation & Human Confirmation**: `SlotValidationMiddleware` validates tool arguments against Pydantic v2 schemas before availability/weather execution, `HotelSelectionMiddleware` pauses for hotel card selection without re-querying search APIs, and `BookingConfirmationMiddleware` gates consequential booking tools behind an explicit confirmation interrupt.

---

## Supported Domains & Intents

The assistant classifies every turn into one of nine `IntentType` values (`src/agent/state.py`):

### Active Domains (`DOMAIN_REGISTRY` in `src/agent/schemas.py`)

| Intent | Display Name | Required Slots | Optional Slots | Behavior |
| :--- | :--- | :--- | :--- | :--- |
| `hotel_booking` | **Hotel Room** | `location`, `check_in_date`, `check_out_date`, `guests` (`1–20`), `preference` (`Low Price`, `Popular`, `Mid-Range`, `High Price`) | `room_type` (default `standard`), `selected_hotel` | Searches hotels, prompts user to select a hotel card (`select_option`), confirms, and generates a `HTL-XXXXXXXX` reservation. |
| `clinical_appointment` | **Clinical Appointment** | `specialty_or_doctor`, `preferred_date`, `patient_name` | `time_preference` (default `any available`), `reason` (disease/symptoms), `clinic_location` | Searches doctors, hospitals, and disease guidance with clickable links, confirms details, and generates a `CLN-XXXXXXXX` reservation. |
| `flight_booking` | **Flight Booking** | `origin`, `destination`, `departure_date`, `cabin_class` (`Economy`, `Premium Economy`, `Business`, `First`), `preference` (`Cheapest`, `Popular`, `Fastest`, `Direct`), `passengers` (`1–9`) | `selected_flight` | Searches flights via web/provider links and returns ranked flight cards with direct booking links (`finalize_flight_search`). |
| `weather` | **Weather Check** | `location` | `date` | Fetches live current conditions and daily forecast from Open-Meteo (`finalize_weather`). |

### Conversational & Control Intents

- `greeting`: Responds with a friendly welcome listing supported capabilities and pauses for the user's actual request.
- `cancel`: Immediately cancels the active request (`cancel_booking`).
- `ambiguous`: Triggers `clarify_intent` with candidate domain options.
- `out_of_scope`: Politely explains the assistant's supported domains (`fallback_response`).

---

## Architecture & `create_agent` Middleware

The agent graph is assembled in `build_graph()` (`src/agent/graph.py`) using `from langchain.agents import create_agent` with:

- **Custom State (`AgentState` in `src/agent/state.py`)**: Extends `langchain.agents.AgentState` with `intent`, `candidate_intents`, `slots`, `missing_slots`, `slot_errors`, `clarification_attempts`, `slot_attempts`, `availability_info`, `flight_options`, `hotel_options`, `tools_used`, `confirmation_reply`, `booking_status`, `booking_result`, and `final_response`.
- **Interactive & Domain Tools (`src/agent/tools.py`)**:
  - Interactive tools (`greet_user_tool`, `clarify_intent_tool`, `request_slots_tool`, `cancel_request_tool`)
  - Availability & utility tools (`check_hotel_availability`, `find_clinical_slots`, `search_flights_tool`, `get_weather_tool`)
  - Booking tools (`book_hotel_room_tool`, `book_clinical_appointment_tool`, `book_flight_tool`)
- **Composable `AgentMiddleware` Stack (`src/agent/middleware.py`)**:
  - `DatabaseSyncMiddleware`: Binds the active `BookingDatabase` context to tool execution and syncs user profiles and thread metadata to SQLite.
  - `SlotValidationMiddleware`: Enforces Pydantic v2 slot schemas on availability/weather tool calls and triggers `slot_filling` interrupts with `tap_controls` when fields are missing or invalid.
  - `HotelSelectionMiddleware`: Pauses in `before_model` after `check_hotel_availability` so the user can pick a hotel card without re-running the search.
  - `BookingConfirmationMiddleware`: Intercepts booking tools in `wrap_tool_call` for explicit human confirmation (`confirm`, `edit`, or `cancel`) before side effects execute.
  - `CompletionMiddleware`: Short-circuits completed/cancelled turns cleanly and captures plain-text out-of-scope responses.
- **SQLite Persistence (`src/agent/db.py` & `src/agent/models.py`)**: SQLAlchemy 2.0 ORM models (`User`, `Thread`, `Message`, `Booking`, `SearchHistory`, `CheckpointRecord`, `CheckpointBlob`, `CheckpointWrite`) and a custom `SqliteCheckpointSaver` backed by `BookingDatabase`.

---

## Tools & External Integrations

Defined in `src/agent/tools.py` and backed by `src/agent/services.py`:

- **Availability & Search Tools (`AVAILABILITY_TOOLS`)**:
  - `check_hotel_availability`: Queries DuckDuckGo HTML (`_search_duckduckgo`) for web sources and returns ranked hotel tiers (`HTL-BUDGET`, `HTL-POPULAR`, `HTL-LUXURY`) with calculated nights, total pricing, amenities, and booking URLs (falls back to Google Travel Hotels URLs if offline/rate-limited).
  - `find_clinical_slots`: Searches doctors, hospitals, and disease guidance, returning ranked options and reference links.
  - `search_flights_tool`: Queries DuckDuckGo HTML for route sources and returns ranked flight options (`6E-204`, `AI-806`, `UK-951`) scaled by `cabin_class` and `passengers`, sorted by `Cheapest`, `Popular`, `Fastest`, or `Direct` (falls back to route-specific provider URLs if offline).
- **Booking Tools (`BOOKING_TOOLS`)**:
  - `book_hotel_room_tool` → `HTL-XXXXXXXX`
  - `book_clinical_appointment_tool` → `CLN-XXXXXXXX`
  - `book_flight_tool` → `FLT-XXXXXXXX`
- **Utility Tools (`UTILITY_TOOLS`)**:
  - `get_weather_tool`: Calls the **Open-Meteo Geocoding API** (`geocoding-api.open-meteo.com`) and **Open-Meteo Forecast API** (`api.open-meteo.com`) to return current temperature, apparent temperature, humidity, wind speed, WMO weather condition, daily high/low, and precipitation probability, with graceful error fallback.

---

## Web UI & REST API

Implemented in `src/web/app.py`, `src/web/templates/index.html`, `src/web/static/app.js`, and `src/web/static/style.css`.

### Endpoints

- `GET /` — Serves the interactive chat UI and live LangGraph state inspector.
- `GET /api/health` — Returns `{"status": "ok"}`.
- `POST /api/reset` — Generates and returns a fresh `{"thread_id": "web-..."}`.
- `POST /api/chat` — Accepts `{"message": "...", "thread_id": "...", "user_id": "..."}` (auto-generates `thread_id` if omitted, or starts a fresh thread if the previous thread already reached `END`). Returns:
  - `thread_id`, `user_id`, `reply`, `interrupt_type`
  - `options` (quick-reply chips for disambiguation or confirmation)
  - `tap_controls` (interactive date/chip selectors for flights and hotels)
  - `flights`, `hotels`, `clinical_options`, `web_sources`
  - `intent`, `intent_display`, `slots`, `missing_slots`, `tools_used`, `booking_status`, `booking_result`
- `GET /api/bookings` & `GET /api/bookings/<confirmation_id>` — List or fetch confirmed bookings stored in SQLite.
- `GET /api/threads`, `GET /api/threads/<thread_id>`, & `DELETE /api/threads/<thread_id>` — List, restore (messages + checkpoints + pending interrupts), or delete conversation threads.
- `GET /api/users/<user_id>` & `PUT /api/users/<user_id>` — Retrieve or update stored user profiles and learned preferences.
- `GET /api/history` — List flight/hotel/clinical search and weather lookup history stored in SQLite.

---

## Interactive CLI

`src/cli.py` provides a terminal chat loop using `build_graph()`, `get_pending_interrupt()`, and `Command(resume=...)`. Type `quit` or `exit` (or press `Ctrl+C`) to end the session.

---

## Project Structure

```text
.
├── .env.example              # Sample environment configuration
├── pyproject.toml            # Package metadata, dependencies, and pytest config
├── README.md                 # Project documentation
├── src/
│   ├── cli.py                # Interactive terminal runner
│   ├── agent/
│   │   ├── __init__.py
│   │   ├── db.py             # SQLAlchemy ORM BookingDatabase & SqliteCheckpointSaver
│   │   ├── graph.py          # langchain.agents.create_agent assembly & interrupt helpers
│   │   ├── helpers.py        # Slot validation, tap controls, summaries, SQLite sync
│   │   ├── llm.py            # Gemini ChatGoogleGenerativeAI factory & confirmation parser
│   │   ├── middleware.py     # AgentMiddleware stack (DB sync, validation, selection, confirm)
│   │   ├── models.py         # SQLAlchemy 2.0 ORM declarative models
│   │   ├── prompts.py        # System prompt builder for create_agent and confirmation
│   │   ├── schemas.py        # Pydantic slot models, SlotEntry, DOMAIN_REGISTRY
│   │   ├── services.py       # Booking handlers, DuckDuckGo search, Open-Meteo weather
│   │   ├── state.py          # AgentState subclassing langchain.agents.AgentState
│   │   └── tools.py          # Interactive, availability, booking, and weather @tools
│   └── web/
│       ├── __init__.py
│       ├── app.py            # Flask app factory (create_app) and REST API
│       ├── static/
│       │   ├── app.js        # Chat UI, tap-tap controls, cards, and state inspector
│       │   └── style.css     # UI styling
│       └── templates/
│           └── index.html    # Web UI layout
└── tests/
    ├── test_booking_agent.py # Graph, disambiguation, validation, switching, weather & flight tests
    └── test_flask_app.py     # Flask API, UI routes, greeting, and tap-tap flow tests
```

---

## Setup & Configuration

### Prerequisites

- Python `>=3.11`
- [`uv`](https://docs.astral.sh/uv/) (recommended) or `pip`
- A Google Gemini API key

### Installation

1. Create and activate the virtual environment, then install the package with dev dependencies:
   ```bash
   uv venv
   source .venv/bin/activate
   uv pip install -e ".[dev]"
   ```

2. Configure environment variables:
   ```bash
   cp .env.example .env
   ```
   Edit `.env` to set your API key and optional overrides:
   ```env
   # Supports either GEMINI_API_KEY or GOOGLE_API_KEY
   GEMINI_API_KEY=your_gemini_api_key_here

   # Optional: override default Gemini model (default: gemini-2.5-flash)
   GEMINI_MODEL=gemini-2.5-flash

   # Optional: SQLite database path (default: data/booking_agent.db)
   BOOKING_DB_PATH=data/booking_agent.db
   ```
   When running the Flask app, `PORT` can also be set in the environment (defaults to `5000`).

---

## Running the Assistant

### Flask Web UI

```bash
.venv/bin/python -m web.app
```

Then open `http://127.0.0.1:5000` in your browser.

### Interactive CLI

```bash
.venv/bin/python -m cli
```

---

## Testing

Run the automated test suite with `pytest`:

```bash
.venv/bin/pytest -v
```

All tests across `tests/test_booking_agent.py`, `tests/test_flask_app.py`, and `tests/test_sqlite_persistence.py` use deterministic scripted `BaseChatModel` implementations (`GenericFakeChatModel`), isolated temporary SQLite databases, and mocked/offline-safe tool paths, so **no Gemini API key is required** to run the test suite.
