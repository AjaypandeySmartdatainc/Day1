"""Flask web UI and API integration tests."""

from typing import Any

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from web.app import create_app


class FlaskScriptedModel(GenericFakeChatModel):
    """Minimal scripted BaseChatModel for Flask endpoint testing."""

    def bind_tools(self, tools: Any, **kwargs: Any) -> "FlaskScriptedModel":
        return self


def _tool_msg(name: str, args: dict[str, Any], call_id: str) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[{"name": name, "args": args, "id": call_id, "type": "tool_call"}],
    )


def test_flask_ui_routes_and_chat_disambiguation_flow() -> None:
    model = FlaskScriptedModel(
        messages=iter(
            [
                _tool_msg(
                    "clarify_intent_tool",
                    {"candidate_intents": ["hotel_booking", "clinical_appointment"]},
                    "c1",
                ),
                _tool_msg(
                    "check_hotel_availability",
                    {
                        "location": "Bengaluru",
                        "check_in_date": "2026-12-20",
                        "check_out_date": "2026-12-22",
                        "guests": 2,
                        "preference": "Low Price",
                    },
                    "c2",
                ),
                _tool_msg(
                    "book_hotel_room_tool",
                    {
                        "location": "Bengaluru",
                        "check_in_date": "2026-12-20",
                        "check_out_date": "2026-12-22",
                        "guests": 2,
                        "preference": "Low Price",
                    },
                    "c3",
                ),
            ]
        )
    )
    app = create_app(model=model)
    client = app.test_client()

    home = client.get("/")
    assert home.status_code == 200
    assert b"Interactive Booking" in home.data

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.get_json() == {"status": "ok"}

    bad = client.post("/api/chat", json={"message": "   "})
    assert bad.status_code == 400

    turn1 = client.post("/api/chat", json={"message": "Book me a room"})
    assert turn1.status_code == 200
    data1 = turn1.get_json()
    thread_id = data1["thread_id"]
    assert data1["interrupt_type"] == "intent_clarification"
    assert len(data1["options"]) == 2

    turn2 = client.post(
        "/api/chat",
        json={
            "thread_id": thread_id,
            "message": "Hotel room in Bengaluru from 2026-12-20 to 2026-12-22 for 2 guests Low Price",
        },
    )
    assert turn2.status_code == 200
    data2 = turn2.get_json()
    assert data2["interrupt_type"] == "hotel_selection"
    assert data2["intent"] == "hotel_booking"
    assert data2["hotels"][0]["tag"] == "Low Price"
    assert data2["hotels"][0]["url"].startswith("http")

    turn2b = client.post(
        "/api/chat",
        json={"thread_id": thread_id, "message": "HTL-BUDGET"},
    )
    assert turn2b.status_code == 200
    data2b = turn2b.get_json()
    assert data2b["interrupt_type"] == "confirmation"
    assert [opt["value"] for opt in data2b["options"]] == ["confirm", "cancel"]

    turn3 = client.post(
        "/api/chat",
        json={"thread_id": thread_id, "message": "confirm"},
    )
    assert turn3.status_code == 200
    data3 = turn3.get_json()
    assert data3["interrupt_type"] is None
    assert data3["booking_status"] == "completed"
    assert data3["booking_result"]["confirmation_id"].startswith("HTL-")
    assert data3["tools_used"] == ["check_hotel_availability", "book_hotel_room_tool"]


def test_flask_greeting_turn_and_js_bold_formatter_present() -> None:
    model = FlaskScriptedModel(
        messages=iter(
            [
                _tool_msg("greet_user_tool", {}, "c1"),
                _tool_msg(
                    "clarify_intent_tool",
                    {"candidate_intents": ["hotel_booking", "clinical_appointment"]},
                    "c2",
                ),
            ]
        )
    )
    app = create_app(model=model)
    client = app.test_client()

    turn1 = client.post("/api/chat", json={"message": "hi"})
    assert turn1.status_code == 200
    data1 = turn1.get_json()
    assert data1["interrupt_type"] == "greeting"
    assert data1["intent"] == "greeting"
    assert data1["options"] == []

    turn2 = client.post(
        "/api/chat",
        json={"thread_id": data1["thread_id"], "message": "book me a room"},
    )
    assert turn2.status_code == 200
    data2 = turn2.get_json()
    assert data2["interrupt_type"] == "intent_clarification"
    assert len(data2["options"]) == 2

    js = client.get("/static/app.js")
    assert js.status_code == 200
    assert b"renderFormattedText" in js.data
    assert b"tap-validation-msg" in js.data
    assert b"flight.route" in js.data
    assert b"renderClinicalCards" in js.data


def test_flask_flight_tap_tap_flow(monkeypatch) -> None:
    import httpx

    class _OfflineClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url: str, params=None):
            raise httpx.ConnectError("offline test")

    monkeypatch.setattr("agent.services.httpx.Client", _OfflineClient)
    model = FlaskScriptedModel(
        messages=iter(
            [
                _tool_msg(
                    "request_slots_tool",
                    {
                        "intent": "flight_booking",
                        "known_slots": [
                            {"name": "origin", "value": "Delhi"},
                            {"name": "destination", "value": "Mumbai"},
                        ],
                    },
                    "c1",
                ),
                _tool_msg(
                    "search_flights_tool",
                    {
                        "origin": "Delhi",
                        "destination": "Mumbai",
                        "departure_date": "2026-12-20",
                        "cabin_class": "Business",
                        "preference": "Popular",
                        "passengers": 1,
                    },
                    "c2",
                ),
            ]
        )
    )
    app = create_app(model=model)
    client = app.test_client()

    t1 = client.post("/api/chat", json={"message": "Book a flight from Delhi to Mumbai"})
    d1 = t1.get_json()
    assert t1.status_code == 200
    assert d1["interrupt_type"] == "slot_filling"
    assert len(d1["tap_controls"]) == 4

    t2 = client.post(
        "/api/chat",
        json={
            "thread_id": d1["thread_id"],
            "message": "Departure Date: 2026-12-20, Flight Class: Business, Flight Priority: Popular, Passengers: 1",
        },
    )
    d2 = t2.get_json()
    assert t2.status_code == 200
    assert d2["interrupt_type"] is None
    assert d2["booking_status"] == "completed"
    assert d2["booking_result"]["status"] == "links_ready"
    assert len(d2["flights"]) == 3
    assert d2["flights"][0]["tag"] == "Most Popular"
    assert d2["flights"][0]["url"].startswith("https://www.google.com/travel/flights")
    assert d2["tools_used"] == ["search_flights_tool"]


def test_flask_reset_endpoint_returns_fresh_thread() -> None:
    app = create_app(model=FlaskScriptedModel(messages=iter([])))
    client = app.test_client()

    resp1 = client.post("/api/reset")
    resp2 = client.post("/api/reset")
    assert resp1.status_code == 200
    assert resp2.status_code == 200
    assert resp1.get_json()["thread_id"] != resp2.get_json()["thread_id"]


def test_flask_clinical_appointment_returns_doctors_hospitals_and_disease_links(monkeypatch) -> None:
    import httpx

    class _OfflineClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url: str, params=None):
            raise httpx.ConnectError("offline test")

    monkeypatch.setattr("agent.services.httpx.Client", _OfflineClient)
    model = FlaskScriptedModel(
        messages=iter(
            [
                _tool_msg(
                    "find_clinical_slots",
                    {
                        "specialty_or_doctor": "Neurology",
                        "reason": "migraine",
                        "clinic_location": "Chandigarh",
                        "preferred_date": "2026-12-22",
                        "patient_name": "Neha Singh",
                    },
                    "c1",
                ),
                _tool_msg(
                    "book_clinical_appointment_tool",
                    {
                        "specialty_or_doctor": "Neurology",
                        "reason": "migraine",
                        "clinic_location": "Chandigarh",
                        "preferred_date": "2026-12-22",
                        "patient_name": "Neha Singh",
                    },
                    "c2",
                ),
            ]
        )
    )
    app = create_app(model=model)
    client = app.test_client()

    t1 = client.post(
        "/api/chat",
        json={"message": "Book a doctor for migraine in Chandigarh on 2026-12-22 for Neha Singh"},
    )
    d1 = t1.get_json()
    assert t1.status_code == 200
    assert d1["interrupt_type"] == "confirmation"
    assert len(d1["clinical_options"]) == 3
    assert any("mayoclinic.org" in s["url"] for s in d1["web_sources"])

    t2 = client.post(
        "/api/chat",
        json={"thread_id": d1["thread_id"], "message": "confirm"},
    )
    d2 = t2.get_json()
    assert t2.status_code == 200
    assert d2["booking_status"] == "completed"
    assert len(d2["clinical_options"]) == 3
    assert len(d2["web_sources"]) >= 2
