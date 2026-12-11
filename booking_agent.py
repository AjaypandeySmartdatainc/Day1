"""Console booking agent: clinic appointments or flower-shop orders.

How it works (the whole "agent" idea in one file):
  1. Tools   - plain Python functions that read/write our booking data.
  2. Schemas - JSON descriptions of those tools so Claude knows what it can call.
  3. Loop    - send the chat to Claude; if it asks for a tool, run it, send the
               result back, repeat until Claude answers the user in plain text.

Same loop for both businesses - only the tools and the system prompt change.
"""
import datetime as dt
import json
import os
import uuid

import anthropic
import httpx  # installed with anthropic; used for the Sarvam backend

MODEL = "claude-opus-5-5"
client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY (or `ant auth login` profile)


def parse_future_date(s: str) -> dt.date:
    d = dt.date.fromisoformat(s)  # raises ValueError on bad format
    if d < dt.date.today():
        raise ValueError(f"{s} is in the past")
    return d


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:6].upper()}"


# ---------------------------------------------------------------- Clinic tools
# ponytail: in-memory data, lost on exit; swap for a DB/JSON file when it must persist
DOCTORS = {"Dr. Sharma": "General Physician", "Dr. Mehta": "Dermatologist", "Dr. Rao": "Pediatrician"}
SLOTS = ["10:00", "11:00", "12:00", "14:00", "15:00", "16:00"]
appointments: list[dict] = []


def list_doctors() -> dict:
    return DOCTORS


def get_available_slots(doctor: str, date: str) -> list[str]:
    if doctor not in DOCTORS:
        raise ValueError(f"Unknown doctor {doctor!r}. Choose from {list(DOCTORS)}")
    parse_future_date(date)
    taken = {a["time"] for a in appointments if a["doctor"] == doctor and a["date"] == date}
    return [s for s in SLOTS if s not in taken]


def book_appointment(doctor: str, date: str, time: str, patient_name: str, phone: str) -> dict:
    if time not in get_available_slots(doctor, date):
        raise ValueError(f"{time} on {date} is not available for {doctor}")
    appt = {"id": new_id("APT"), "doctor": doctor, "date": date, "time": time,
            "patient_name": patient_name, "phone": phone}
    appointments.append(appt)
    return appt


# ---------------------------------------------------------- Flower shop tools
PRODUCTS = {
    "Red Rose Bouquet": {"price_inr": 799, "stock": 10},
    "Lily Basket": {"price_inr": 1199, "stock": 5},
    "Mixed Seasonal Flowers": {"price_inr": 599, "stock": 8},
    "Orchid Pot": {"price_inr": 1499, "stock": 3},
}
orders: list[dict] = []


def list_products() -> dict:
    return PRODUCTS


def place_order(product: str, quantity: int, delivery_date: str, customer_name: str, address: str) -> dict:
    item = PRODUCTS.get(product)
    if item is None:
        raise ValueError(f"Unknown product {product!r}. Choose from {list(PRODUCTS)}")
    if quantity < 1 or quantity > item["stock"]:
        raise ValueError(f"Quantity must be 1..{item['stock']} (current stock)")
    parse_future_date(delivery_date)
    item["stock"] -= quantity
    order = {"id": new_id("ORD"), "product": product, "quantity": quantity,
             "total_inr": quantity * item["price_inr"], "delivery_date": delivery_date,
             "customer_name": customer_name, "address": address}
    orders.append(order)
    return order


# ------------------------------------------------------------ Tool schemas
def schema(fn, description: str, **props: str) -> dict:
    """Build a tool definition. props = {param_name: json_type}."""
    return {
        "name": fn.__name__,
        "description": description,
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {k: {"type": t} for k, t in props.items()},
            "required": list(props),
            "additionalProperties": False,
        },
    }


S = "string"
BUSINESSES = {
    "1": {
        "title": "City Health Clinic",
        "tools": [
            (list_doctors, "List doctors and their specialities."),
            (get_available_slots, "Free time slots for a doctor on a date (YYYY-MM-DD).", {"doctor": S, "date": S}),
            (book_appointment, "Book an appointment. Only call after the user confirmed every detail.",
             {"doctor": S, "date": S, "time": S, "patient_name": S, "phone": S}),
        ],
        "system": "You are the booking assistant for City Health Clinic. Help the patient pick a doctor, "
                  "date and time slot. Collect patient name and phone. Do not give medical advice; "
                  "for emergencies tell them to call 112.",
    },
    "2": {
        "title": "Bloom Flower Shop",
        "tools": [
            (list_products, "List flower products with price (INR) and stock."),
            (place_order, "Place an order. Only call after the user confirmed every detail.",
             {"product": S, "quantity": "integer", "delivery_date": S, "customer_name": S, "address": S}),
        ],
        "system": "You are the order assistant for Bloom Flower Shop. Help the customer choose flowers, "
                  "quantity and delivery date. Collect name and delivery address.",
    },
}
COMMON_RULES = (
    "\nToday is {today}. Ask for missing details one or two at a time. Before booking, "
    "summarise all details and get an explicit yes. Never invent availability - use the tools. "
    "After booking, share the confirmation ID. Keep replies short; this is a console chat."
)


# ---------------------------------------------------------------- Agent loop
def run_tool(tools: dict, name: str, args: dict) -> tuple[str, bool]:
    """Run one tool call. Returns (result_text, is_error)."""
    print(f"   [tool] {name}({args})")
    try:
        return json.dumps(tools[name](**args)), False
    except (ValueError, KeyError, TypeError) as e:  # bad input -> let the model recover
        return f"Error: {e}", True


def user_turns(biz: dict):
    """Yield user messages from the console until they type exit."""
    print(f"\n--- {biz['title']} --- (type 'exit' to quit)")
    while True:
        user = input("\nYou: ").strip()
        if user.lower() in {"exit", "quit"}:
            return
        if user:
            yield user


def setup(biz: dict):
    tools = {fn.__name__: fn for fn, *_ in biz["tools"]}
    schemas = [schema(fn, desc, **(props[0] if props else {})) for fn, desc, *props in biz["tools"]]
    system = biz["system"] + COMMON_RULES.format(today=dt.date.today().isoformat())
    return tools, schemas, system


def chat(biz: dict) -> None:
    """Agent loop on Claude (Anthropic Messages API)."""
    tools, schemas, system = setup(biz)
    messages: list = []

    for user in user_turns(biz):
        turn_start = len(messages)
        messages.append({"role": "user", "content": user})

        while True:  # the agentic loop: keep going while Claude wants tools
            resp = client.beta.messages.create(
                model=MODEL,
                max_tokens=16000,
                system=system,
                tools=schemas,
                messages=messages,
                output_config={"effort": "low"},  # simple chat task; raise for harder flows
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",  # retry on a fallback model if a safety classifier refuses
            )
            if resp.stop_reason == "refusal":
                print("\nAgent: Sorry, I can't help with that request.")
                del messages[turn_start:]
                break
            messages.append({"role": "assistant", "content": resp.content})
            for block in resp.content:
                if block.type == "text" and block.text.strip():
                    print(f"\nAgent: {block.text}")
            if resp.stop_reason != "tool_use":
                break
            results = []
            for b in resp.content:
                if b.type == "tool_use":
                    content, is_error = run_tool(tools, b.name, b.input)
                    results.append({"type": "tool_result", "tool_use_id": b.id,
                                    "content": content, "is_error": is_error})
            messages.append({"role": "user", "content": results})


def chat_sarvam(biz: dict) -> None:
    """Same agent loop on Sarvam AI (OpenAI-style chat completions API)."""
    tools, schemas, system = setup(biz)
    sarvam_tools = [{"type": "function", "function": {"name": s["name"], "description": s["description"],
                                                      "parameters": s["input_schema"]}} for s in schemas]
    messages: list = [{"role": "system", "content": system}]
    key = os.environ["SARVAM_API_KEY"].strip().strip("\"'")  # tolerate pasted quotes/spaces
    http = httpx.Client(timeout=120, headers={"api-subscription-key": key})

    for user in user_turns(biz):
        messages.append({"role": "user", "content": user})

        while True:  # the agentic loop: keep going while the model wants tools
            r = http.post("https://api.sarvam.ai/v1/chat/completions", json={
                "model": "sarvam-105b", "messages": messages, "tools": sarvam_tools,
                "max_tokens": 4096, "reasoning_effort": "low",
            })
            r.raise_for_status()
            msg = r.json()["choices"][0]["message"]
            calls = msg.get("tool_calls") or []
            messages.append({"role": "assistant", "content": msg.get("content") or "",
                             **({"tool_calls": calls} if calls else {})})
            if (msg.get("content") or "").strip():
                print(f"\nAgent: {msg['content'].strip()}")
            if not calls:
                break
            for c in calls:
                try:
                    args = json.loads(c["function"]["arguments"] or "{}")
                    content, _ = run_tool(tools, c["function"]["name"], args)
                except json.JSONDecodeError:
                    content = "Error: arguments were not valid JSON"
                messages.append({"role": "tool", "tool_call_id": c["id"], "content": content})


def main() -> None:
    print("Booking Agent\n 1) Clinic appointment\n 2) Flower shop order")
    choice = input("Choose 1 or 2: ").strip()
    if choice not in BUSINESSES:
        print("Invalid choice.")
        return
    try:
        if os.environ.get("SARVAM_API_KEY"):
            print("(using Sarvam AI: sarvam-105b)")
            chat_sarvam(BUSINESSES[choice])
        else:
            chat(BUSINESSES[choice])
    except anthropic.AuthenticationError:
        print("No valid API credentials. Set ANTHROPIC_API_KEY and retry.")
    except anthropic.APIConnectionError:
        print("Could not reach the Anthropic API. Check your network.")
    except httpx.HTTPStatusError as e:
        print(f"Sarvam API error {e.response.status_code}: {e.response.text}")
        if e.response.status_code == 403:
            print(f"Key used starts with '{os.environ['SARVAM_API_KEY'].strip()[:6]}...'. "
                  "Check it in the Sarvam dashboard, or fix the saved one with: setx SARVAM_API_KEY <key>")
    except (KeyboardInterrupt, EOFError):
        pass
    print("\nGoodbye!")


if __name__ == "__main__":
    main()
