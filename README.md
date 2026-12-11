# Day 1: Flower & Clinic AI Agent

One AI agent serves **two industries**:

- 🌸 **Flower shop**: check stock, place, track and cancel orders
- 🏥 **Clinic**: check doctor availability, book, check and cancel appointments

The user types a message in plain English. The agent **decides which industry it belongs to**,
then uses that industry's **tools** to do the work.

**Tech:** Python · FastAPI · LangGraph · OpenAI | React (Vite)

---

## How it works

```
React (Frontend)  ──POST /chat──►  FastAPI (main.py)  ──►  LangGraph agent (agent.py)

                 ┌──────────┐
       START ──► │  router  │  LLM decides: flower / clinic / general
                 └────┬─────┘
          ┌───────────┼───────────────┐
          ▼           ▼               ▼
    flower_agent   clinic_agent   general_agent ──► END
       │  ▲           │  ▲
       ▼  │           ▼  │
    flower_tools   clinic_tools     (agent ⇄ tools loop until the job is done)
```

1. **Router**: an LLM reads the conversation and picks `flower`, `clinic` or `general`.
2. **Industry agent**: an LLM that can use **only its own industry's tools**.
3. **Tools**: plain Python functions. We have no real APIs yet, so each tool
   **prints the action and saves it in `Backend/actions.log`**.
4. **Memory**: the agent remembers each conversation by its `session_id`.
   If details are missing (for example the customer's name), it asks for them.

## Project structure

```
Day 1/
├── Backend/
│   ├── main.py            → FastAPI server (the /chat API)
│   ├── agent.py           → LangGraph graph: router + agents + tools
│   ├── flower_tools.py    → 4 flower tools
│   ├── clinic_tools.py    → 4 clinic tools
│   ├── action_logger.py   → prints + saves each action to actions.log
│   ├── requirements.txt
│   └── .env.example
└── Frontend/
    └── src/
        ├── App.jsx                   → main screen (chat + action log)
        ├── api.js                    → calls the backend
        └── components/
            ├── ChatMessage.jsx       → one chat bubble
            └── ActionLog.jsx         → right panel with all tool actions
```

## Run it

### 1. Backend (terminal 1)

```bash
cd Backend
python3 -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env              # then open .env and paste your OpenAI key
uvicorn main:app --reload --port 8000
```

Open http://localhost:8000/docs to test the API without the frontend.

### 2. Frontend (terminal 2)

```bash
cd Frontend
npm install
npm run dev
```

Open the URL Vite prints (usually http://localhost:5173).

## Try these messages

| Message | What happens |
|---|---|
| `Do you have roses in stock?` | Router → flower → `check_flower_stock` |
| `Order 12 roses for Priya to MG Road, Pune` | Router → flower → `place_flower_order` |
| `Order some lilies` | Flower agent **asks** for name, quantity and address |
| `Cancel order FLW-1001` | Router → flower → `cancel_flower_order` |
| `Which dentist slots are free tomorrow?` | Router → clinic → `check_doctor_availability` |
| `Book a dentist for Rahul tomorrow at 11 AM` | Router → clinic → `book_appointment` |
| `Hi` / `What's the weather?` | Router → general (no tools) |

Watch the **backend terminal**: it prints every step (router decision, agent, action log).

## Add a new tool (exercise)

1. Write a function in `flower_tools.py` with `@tool` and a clear docstring.
2. Add it to the `flower_tools = [...]` list at the bottom of the file.
3. Restart the backend. The agent can now use it. Nothing else changes.

> Note: the fake data (stock, orders, appointments) lives in memory, so it resets
> every time the backend restarts.
