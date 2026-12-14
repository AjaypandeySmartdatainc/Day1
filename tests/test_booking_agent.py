"""End-to-end create_agent flow tests using a deterministic scripted chat model."""

from typing import Any

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langgraph.types import Command

from agent.graph import build_graph, make_initial_state


class ScriptedChatModel(GenericFakeChatModel):
    """Deterministic BaseChatModel test double supporting bind_tools."""

    def bind_tools(self, tools: Any, **kwargs: Any) -> "ScriptedChatModel":
        return self


def _tool_msg(name: str, args: dict[str, Any], call_id: str) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[{"name": name, "args": args, "id": call_id, "type": "tool_call"}],
    )


def _initial_state(text: str) -> dict:
    return make_initial_state(text)


def _pending_interrupt(graph, config: dict) -> dict:
    snapshot = graph.get_state(config)
    for task in snapshot.tasks:
        if task.interrupts:
            return task.interrupts[0].value
    return {}


def test_graph_built_with_langchain_create_agent() -> None:
    model = ScriptedChatModel(messages=iter([AIMessage(content="ok")]))
    graph = build_graph(model=model)
    assert "model" in graph.nodes
    assert "tools" in graph.nodes


def test_ambiguous_room_disambiguates_to_hotel_booking() -> None:
    model = ScriptedChatModel(
        messages=iter(
            [
                _tool_msg(
                    "clarify_intent_tool",
                    {"candidate_intents": ["hotel_booking", "clinical_appointment"]},
                    "c1",
                ),
                _tool_msg(
                    "request_slots_tool",
                    {"intent": "hotel_booking", "known_slots": []},
                    "c2",
                ),
                _tool_msg(
                    "request_slots_tool",
                    {
                        "intent": "hotel_booking",
                        "known_slots": [
                            {"name": "location", "value": "Mumbai"},
                            {"name": "check_in_date", "value": "2026-12-20"},
                        ],
                    },
                    "c3",
                ),
                _tool_msg(
                    "check_hotel_availability",
                    {
                        "location": "Mumbai",
                        "check_in_date": "2026-12-20",
                        "check_out_date": "2026-12-22",
                        "guests": 2,
                        "preference": "Low Price",
                    },
                    "c4",
                ),
                _tool_msg(
                    "book_hotel_room_tool",
                    {
                        "location": "Mumbai",
                        "check_in_date": "2026-12-20",
                        "check_out_date": "2026-12-22",
                        "guests": 2,
                        "preference": "Low Price",
                    },
                    "c5",
                ),
            ]
        )
    )
    graph = build_graph(model=model)
    config = {"configurable": {"thread_id": "test-hotel-1"}}

    graph.invoke(_initial_state("Book me a room"), config)
    intr1 = _pending_interrupt(graph, config)
    assert intr1["type"] == "intent_clarification"
    assert len(intr1["options"]) == 2

    graph.invoke(Command(resume="I need a hotel room"), config)
    intr2 = _pending_interrupt(graph, config)
    assert intr2["type"] == "slot_filling"
    assert intr2["missing_slots"] == ["location", "check_in_date"]

    graph.invoke(Command(resume="Mumbai starting 2026-12-20"), config)
    intr3 = _pending_interrupt(graph, config)
    assert intr3["type"] == "slot_filling"
    assert intr3["missing_slots"] == ["check_out_date", "guests", "preference"]
    assert [c["field"] for c in intr3["tap_controls"]] == [
        "check_out_date",
        "guests",
        "preference",
    ]

    graph.invoke(Command(resume="Check out 2026-12-22, 2 guests, Low Price"), config)
    intr_hotel = _pending_interrupt(graph, config)
    assert intr_hotel["type"] == "hotel_selection"
    assert intr_hotel["hotels"][0]["tag"] == "Low Price"
    assert intr_hotel["hotels"][0]["url"].startswith("http")

    graph.invoke(Command(resume="HTL-BUDGET"), config)
    intr4 = _pending_interrupt(graph, config)
    assert intr4["type"] == "confirmation"
    assert "Mumbai" in intr4["question"]

    result = graph.invoke(Command(resume="confirm"), config)
    assert result["booking_status"] == "completed"
    assert result["booking_result"]["confirmation_id"].startswith("HTL-")
    assert result["booking_result"]["details"]["guests"] == 2
    assert result["tools_used"] == ["check_hotel_availability", "book_hotel_room_tool"]


def test_ambiguous_room_disambiguates_to_clinical_appointment() -> None:
    model = ScriptedChatModel(
        messages=iter(
            [
                _tool_msg(
                    "clarify_intent_tool",
                    {"candidate_intents": ["hotel_booking", "clinical_appointment"]},
                    "c1",
                ),
                _tool_msg(
                    "find_clinical_slots",
                    {
                        "specialty_or_doctor": "Dr. Rao (Cardiology)",
                        "preferred_date": "2026-12-15",
                        "patient_name": "Alex Patel",
                    },
                    "c2",
                ),
                _tool_msg(
                    "book_clinical_appointment_tool",
                    {
                        "specialty_or_doctor": "Dr. Rao (Cardiology)",
                        "preferred_date": "2026-12-15",
                        "patient_name": "Alex Patel",
                    },
                    "c3",
                ),
            ]
        )
    )
    graph = build_graph(model=model)
    config = {"configurable": {"thread_id": "test-clinical-1"}}

    graph.invoke(_initial_state("Book me a room"), config)
    assert _pending_interrupt(graph, config)["type"] == "intent_clarification"

    graph.invoke(
        Command(resume="A clinical appointment with Dr. Rao for Alex Patel on 2026-12-15"),
        config,
    )
    intr = _pending_interrupt(graph, config)
    assert intr["type"] == "confirmation"
    assert intr["intent"] == "clinical_appointment"

    result = graph.invoke(Command(resume="yes, book it"), config)
    assert result["booking_status"] == "completed"
    assert result["booking_result"]["confirmation_id"].startswith("CLN-")


def test_mid_conversation_intent_switch_resets_incompatible_slots() -> None:
    model = ScriptedChatModel(
        messages=iter(
            [
                _tool_msg(
                    "request_slots_tool",
                    {
                        "intent": "hotel_booking",
                        "known_slots": [{"name": "location", "value": "Pune"}],
                    },
                    "c1",
                ),
                _tool_msg(
                    "find_clinical_slots",
                    {
                        "specialty_or_doctor": "Dr. Mehta",
                        "preferred_date": "2026-12-18",
                        "patient_name": "Priya Sharma",
                    },
                    "c2",
                ),
                _tool_msg(
                    "book_clinical_appointment_tool",
                    {
                        "specialty_or_doctor": "Dr. Mehta",
                        "preferred_date": "2026-12-18",
                        "patient_name": "Priya Sharma",
                    },
                    "c3",
                ),
            ]
        )
    )
    graph = build_graph(model=model)
    config = {"configurable": {"thread_id": "test-switch-1"}}

    graph.invoke(_initial_state("Book a hotel room in Pune"), config)
    assert _pending_interrupt(graph, config)["type"] == "slot_filling"

    graph.invoke(
        Command(resume="Actually I meant a clinical appointment with Dr. Mehta on 2026-12-18 for Priya Sharma"),
        config,
    )
    intr = _pending_interrupt(graph, config)
    assert intr["type"] == "confirmation"
    assert intr["intent"] == "clinical_appointment"
    assert "location" not in intr["slots"]


def test_edit_and_cancel_at_confirmation() -> None:
    model = ScriptedChatModel(
        messages=iter(
            [
                _tool_msg(
                    "check_hotel_availability",
                    {
                        "location": "Goa",
                        "check_in_date": "2026-12-24",
                        "check_out_date": "2026-12-26",
                        "guests": 2,
                        "preference": "High Price",
                    },
                    "c1",
                ),
                _tool_msg(
                    "book_hotel_room_tool",
                    {
                        "location": "Goa",
                        "check_in_date": "2026-12-24",
                        "check_out_date": "2026-12-26",
                        "guests": 2,
                        "preference": "High Price",
                    },
                    "c2",
                ),
                _tool_msg(
                    "check_hotel_availability",
                    {
                        "location": "Goa",
                        "check_in_date": "2026-12-24",
                        "check_out_date": "2026-12-26",
                        "guests": 4,
                        "preference": "High Price",
                    },
                    "c3",
                ),
                _tool_msg(
                    "book_hotel_room_tool",
                    {
                        "location": "Goa",
                        "check_in_date": "2026-12-24",
                        "check_out_date": "2026-12-26",
                        "guests": 4,
                        "preference": "High Price",
                    },
                    "c4",
                ),
            ]
        )
    )
    graph = build_graph(model=model)

    cfg_edit = {"configurable": {"thread_id": "test-edit-1"}}
    graph.invoke(_initial_state("Hotel in Goa Dec 24-26 for 2 guests High Price"), cfg_edit)
    assert _pending_interrupt(graph, cfg_edit)["type"] == "hotel_selection"
    graph.invoke(Command(resume="HTL-LUXURY"), cfg_edit)
    assert _pending_interrupt(graph, cfg_edit)["slots"]["guests"] == 2

    graph.invoke(Command(resume="change guests to 4"), cfg_edit)
    assert _pending_interrupt(graph, cfg_edit)["type"] == "hotel_selection"
    graph.invoke(Command(resume="HTL-LUXURY"), cfg_edit)
    intr2 = _pending_interrupt(graph, cfg_edit)
    assert intr2["type"] == "confirmation"
    assert intr2["slots"]["guests"] == 4

    result_cancel = graph.invoke(Command(resume="cancel"), cfg_edit)
    assert result_cancel["booking_status"] == "cancelled"
    assert result_cancel["booking_result"] is None


def test_out_of_scope_and_max_clarification_fallback() -> None:
    oos_model = ScriptedChatModel(
        messages=iter(
            [
                AIMessage(
                    content=(
                        "I specialize in booking **hotel rooms**, **clinical appointments**, "
                        "and **flights**—as well as checking **live weather**. "
                        "Let me know if you'd like help with any of those!"
                    )
                )
            ]
        )
    )
    oos_graph = build_graph(model=oos_model)
    res = oos_graph.invoke(
        _initial_state("Write me a poem about cats"),
        {"configurable": {"thread_id": "test-oos"}},
    )
    assert res["booking_status"] == "cancelled"
    assert "hotel rooms" in res["final_response"].lower()

    max_model = ScriptedChatModel(
        messages=iter(
            [
                _tool_msg("clarify_intent_tool", {"candidate_intents": []}, "c1"),
                _tool_msg("clarify_intent_tool", {"candidate_intents": []}, "c2"),
                _tool_msg("clarify_intent_tool", {"candidate_intents": []}, "c3"),
                _tool_msg("clarify_intent_tool", {"candidate_intents": []}, "c4"),
            ]
        )
    )
    max_graph = build_graph(model=max_model)
    cfg = {"configurable": {"thread_id": "test-max-clarify"}}
    max_graph.invoke(_initial_state("book"), cfg)
    max_graph.invoke(Command(resume="room"), cfg)
    max_graph.invoke(Command(resume="any room"), cfg)
    final_res = max_graph.invoke(Command(resume="still unsure"), cfg)
    assert final_res["booking_status"] == "cancelled"
    assert "still unsure" in final_res["final_response"].lower()


def test_greeting_then_booking_flow() -> None:
    model = ScriptedChatModel(
        messages=iter(
            [
                _tool_msg("greet_user_tool", {}, "c1"),
                _tool_msg(
                    "clarify_intent_tool",
                    {"candidate_intents": ["hotel_booking", "clinical_appointment"]},
                    "c2",
                ),
                _tool_msg(
                    "find_clinical_slots",
                    {
                        "specialty_or_doctor": "Dermatology",
                        "preferred_date": "2026-12-16",
                        "patient_name": "Karan Malhotra",
                    },
                    "c3",
                ),
                _tool_msg(
                    "book_clinical_appointment_tool",
                    {
                        "specialty_or_doctor": "Dermatology",
                        "preferred_date": "2026-12-16",
                        "patient_name": "Karan Malhotra",
                    },
                    "c4",
                ),
            ]
        )
    )
    graph = build_graph(model=model)
    cfg = {"configurable": {"thread_id": "test-greeting-1"}}

    graph.invoke(_initial_state("hi"), cfg)
    intr1 = _pending_interrupt(graph, cfg)
    assert intr1["type"] == "greeting"
    assert "how can i help" in intr1["question"].lower()

    graph.invoke(Command(resume="book me a room"), cfg)
    intr2 = _pending_interrupt(graph, cfg)
    assert intr2["type"] == "intent_clarification"

    graph.invoke(
        Command(resume="clinical appointment for dermatology on 2026-12-16 for Karan Malhotra"),
        cfg,
    )
    intr3 = _pending_interrupt(graph, cfg)
    assert intr3["type"] == "confirmation"

    res = graph.invoke(Command(resume="confirm"), cfg)
    assert res["booking_status"] == "completed"
    assert res["booking_result"]["confirmation_id"].startswith("CLN-")


def test_invalid_slot_value_triggers_reprompt() -> None:
    model = ScriptedChatModel(
        messages=iter(
            [
                _tool_msg(
                    "check_hotel_availability",
                    {
                        "location": "Delhi",
                        "check_in_date": "2026-12-20",
                        "check_out_date": "2026-12-22",
                        "guests": 0,
                        "preference": "Popular",
                    },
                    "c1",
                ),
                _tool_msg(
                    "check_hotel_availability",
                    {
                        "location": "Delhi",
                        "check_in_date": "2026-12-20",
                        "check_out_date": "2026-12-22",
                        "guests": 2,
                        "preference": "Popular",
                    },
                    "c2",
                ),
                _tool_msg(
                    "book_hotel_room_tool",
                    {
                        "location": "Delhi",
                        "check_in_date": "2026-12-20",
                        "check_out_date": "2026-12-22",
                        "guests": 2,
                        "preference": "Popular",
                    },
                    "c3",
                ),
            ]
        )
    )
    graph = build_graph(model=model)
    cfg = {"configurable": {"thread_id": "test-invalid-slot"}}

    graph.invoke(_initial_state("Hotel in Delhi Dec 20-22 for 0 guests"), cfg)
    intr = _pending_interrupt(graph, cfg)
    assert intr["type"] == "slot_filling"
    assert intr["missing_slots"] == ["guests"]

    graph.invoke(Command(resume="2 guests"), cfg)
    assert _pending_interrupt(graph, cfg)["type"] == "hotel_selection"
    graph.invoke(Command(resume="HTL-POPULAR"), cfg)
    intr2 = _pending_interrupt(graph, cfg)
    assert intr2["type"] == "confirmation"
    assert intr2["slots"]["guests"] == 2


def test_hotel_checkout_before_checkin_reprompts() -> None:
    model = ScriptedChatModel(
        messages=iter(
            [
                _tool_msg(
                    "check_hotel_availability",
                    {
                        "location": "Goa",
                        "check_in_date": "2026-12-25",
                        "check_out_date": "2026-12-20",
                        "guests": 2,
                        "preference": "Low Price",
                    },
                    "c1",
                ),
                _tool_msg(
                    "check_hotel_availability",
                    {
                        "location": "Goa",
                        "check_in_date": "2026-12-25",
                        "check_out_date": "2026-12-28",
                        "guests": 2,
                        "preference": "Low Price",
                    },
                    "c2",
                ),
                _tool_msg(
                    "book_hotel_room_tool",
                    {
                        "location": "Goa",
                        "check_in_date": "2026-12-25",
                        "check_out_date": "2026-12-28",
                        "guests": 2,
                        "preference": "Low Price",
                    },
                    "c3",
                ),
            ]
        )
    )
    graph = build_graph(model=model)
    cfg = {"configurable": {"thread_id": "test-date-order"}}

    graph.invoke(_initial_state("Hotel in Goa Dec 25 to Dec 20 for 2"), cfg)
    intr = _pending_interrupt(graph, cfg)
    assert intr["type"] == "slot_filling"
    assert "check_out_date" in intr["missing_slots"]

    graph.invoke(Command(resume="Check out 2026-12-28"), cfg)
    assert _pending_interrupt(graph, cfg)["type"] == "hotel_selection"
    graph.invoke(Command(resume="HTL-BUDGET"), cfg)
    intr2 = _pending_interrupt(graph, cfg)
    assert intr2["type"] == "confirmation"
    assert intr2["slots"]["check_out_date"] == "2026-12-28"


def test_flight_booking_tap_controls_search_and_selection(monkeypatch) -> None:
    class _FakeSearchResp:
        status_code = 200
        text = (
            '<div class="result">'
            '<a class="result__a" href="https://duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2Fflights">Delhi to Mumbai Flights</a>'
            '<a class="result__snippet">Compare cheapest Economy fares from Delhi to Mumbai.</a>'
            "</div>"
        )

    class _FakeClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url: str, params=None):
            return _FakeSearchResp()

    monkeypatch.setattr("agent.services.httpx.Client", _FakeClient)
    model = ScriptedChatModel(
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
                        "cabin_class": "Economy",
                        "preference": "Cheapest",
                        "passengers": 2,
                    },
                    "c2",
                ),
            ]
        )
    )
    graph = build_graph(model=model)
    cfg = {"configurable": {"thread_id": "test-flight-1"}}

    graph.invoke(_initial_state("Book a flight from Delhi to Mumbai"), cfg)
    intr1 = _pending_interrupt(graph, cfg)
    assert intr1["type"] == "slot_filling"
    tap_fields = [c["field"] for c in intr1["tap_controls"]]
    assert tap_fields == ["departure_date", "cabin_class", "preference", "passengers"]

    res = graph.invoke(
        Command(
            resume="Departure Date: 2026-12-20, Flight Class: Economy, Flight Priority: Cheapest, Passengers: 2"
        ),
        cfg,
    )
    assert res["booking_status"] == "completed"
    assert res["booking_result"]["status"] == "links_ready"
    assert len(res["flight_options"]) == 3
    assert res["flight_options"][0]["tag"] == "Cheapest"
    assert res["flight_options"][0]["url"] == "https://example.com/flights"
    assert res["tools_used"] == ["search_flights_tool"]


def test_weather_tool_flow(monkeypatch) -> None:
    class _FakeResp:
        def __init__(self, payload: dict) -> None:
            self._payload = payload

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return self._payload

    class _FakeClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url: str, params=None):
            if "geocoding" in url:
                return _FakeResp(
                    {"results": [{"name": "Mumbai", "country": "India", "latitude": 19.07, "longitude": 72.87}]}
                )
            return _FakeResp(
                {
                    "current": {
                        "temperature_2m": 29.5,
                        "apparent_temperature": 31.0,
                        "relative_humidity_2m": 62,
                        "weather_code": 1,
                        "wind_speed_10m": 12.4,
                    },
                    "daily": {
                        "time": ["2026-12-11"],
                        "temperature_2m_max": [31.2],
                        "temperature_2m_min": [23.4],
                        "precipitation_probability_max": [5],
                    },
                }
            )

    monkeypatch.setattr("agent.services.httpx.Client", _FakeClient)

    model = ScriptedChatModel(
        messages=iter([_tool_msg("get_weather_tool", {"location": "Mumbai"}, "c1")])
    )
    graph = build_graph(model=model)
    res = graph.invoke(
        _initial_state("What is the weather in Mumbai?"),
        {"configurable": {"thread_id": "test-weather-1"}},
    )
    assert res["booking_status"] == "completed"
    assert res["tools_used"] == ["get_weather_tool"]
    assert "Mumbai, India" in res["final_response"]
    assert "29.5°C" in res["final_response"]


def test_mid_flow_cancel_intent_routes_to_cancel_booking() -> None:
    model = ScriptedChatModel(
        messages=iter(
            [
                _tool_msg(
                    "request_slots_tool",
                    {"intent": "flight_booking", "known_slots": []},
                    "c1",
                ),
                _tool_msg("cancel_request_tool", {}, "c2"),
            ]
        )
    )
    graph = build_graph(model=model)
    cfg = {"configurable": {"thread_id": "test-mid-cancel"}}

    graph.invoke(_initial_state("flight"), cfg)
    assert _pending_interrupt(graph, cfg)["type"] == "slot_filling"

    res = graph.invoke(Command(resume="don't want to go"), cfg)
    assert res["booking_status"] == "cancelled"
    assert "cancelled" in res["final_response"].lower()


def test_flight_search_resolves_nearby_airport_and_filters_irrelevant_links(monkeypatch) -> None:
    from agent.services import search_web_flights

    class _NoisySearchResp:
        status_code = 200
        text = (
            '<div class="result">'
            '<a class="result__a" href="https://www.google.com/travel/flights">Find Cheap Flights - Google</a>'
            '<a class="result__snippet">Search flights worldwide.</a>'
            "</div>"
            '<div class="result">'
            '<a class="result__a" href="https://www.skyscanner.com/">Compare Cheap Flights | Skyscanner</a>'
            '<a class="result__snippet">Compare airline tickets everywhere.</a>'
            "</div>"
            '<div class="result">'
            '<a class="result__a" href="https://www.makemytrip.com/flights/raipur-new_delhi-cheap-airtickets.html">Raipur to Delhi Flights</a>'
            '<a class="result__snippet">Raipur to New Delhi cheap airtickets.</a>'
            "</div>"
        )

    class _FakeClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url: str, params=None):
            return _NoisySearchResp()

    monkeypatch.setattr("agent.services.httpx.Client", _FakeClient)

    res = search_web_flights(
        origin="zirakpur",
        destination="delhi",
        departure_date="2026-12-15",
        cabin_class="Premium Economy",
        preference="Cheapest",
        passengers=1,
    )

    assert res["origin"] == "Chandigarh (IXC)"
    assert res["destination"] == "Delhi (DEL)"
    assert "Chandigarh (IXC)" in (res["airport_note"] or "")
    assert res["web_sources"] == []

    urls = [f["url"] for f in res["flights"]]
    assert all("raipur" not in u.lower() for u in urls)
    assert urls[0].startswith("https://www.google.com/travel/flights?q=")
    assert "Chandigarh" in urls[0] and "Delhi" in urls[0]
    assert "skyscanner.co.in/transport/flights/ixc/del/261215/" in urls[1]
    assert "kayak.com/flights/IXC-DEL/2026-12-15/1adults" in urls[2]


def test_hotel_search_filters_off_city_links_and_uses_city_deep_links(monkeypatch) -> None:
    from agent.services import search_web_hotels

    class _OffCityResp:
        status_code = 200
        text = (
            '<div class="result">'
            '<a class="result__a" href="https://example.com/london-hotels">Best Hotels in London</a>'
            '<a class="result__snippet">Stay in central London.</a>'
            "</div>"
        )

    class _FakeClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url: str, params=None):
            return _OffCityResp()

    monkeypatch.setattr("agent.services.httpx.Client", _FakeClient)

    res = search_web_hotels(
        location="Jaipur",
        check_in_date="2026-12-20",
        check_out_date="2026-12-22",
        guests=2,
        preference="Low Price",
    )
    assert res["web_sources"] == []
    assert "booking.com/searchresults.html" in res["hotels"][0]["url"]
    assert "Jaipur" in res["hotels"][0]["url"]


def test_partial_slot_validation_catches_past_dates_and_same_airport_route() -> None:
    model = ScriptedChatModel(
        messages=iter(
            [
                _tool_msg(
                    "request_slots_tool",
                    {
                        "intent": "flight_booking",
                        "known_slots": [
                            {"name": "origin", "value": "Zirakpur"},
                            {"name": "destination", "value": "Chandigarh"},
                            {"name": "departure_date", "value": "2025-01-10"},
                        ],
                    },
                    "c1",
                ),
                _tool_msg(
                    "search_flights_tool",
                    {
                        "origin": "Zirakpur",
                        "destination": "Delhi",
                        "departure_date": "2026-12-20",
                        "cabin_class": "Economy",
                        "preference": "Cheapest",
                        "passengers": 1,
                    },
                    "c2",
                ),
            ]
        )
    )
    graph = build_graph(model=model)
    cfg = {"configurable": {"thread_id": "test-same-airport"}}

    graph.invoke(_initial_state("Fly from Zirakpur to Chandigarh on 2025-01-10"), cfg)
    intr = _pending_interrupt(graph, cfg)
    assert intr["type"] == "slot_filling"
    assert "destination" in intr["missing_slots"]
    assert "same airport/city" in intr["question"].lower()

    res = graph.invoke(
        Command(resume="Delhi on 2026-12-20, Economy, Cheapest, 1 passenger"),
        cfg,
    )
    assert res["booking_status"] == "completed"
    assert "Chandigarh (IXC)" in res["final_response"]
    assert "Delhi (DEL)" in res["final_response"]


def test_hotel_tap_controls_checkout_relative_to_checkin_and_selection_cancel_or_switch() -> None:
    model = ScriptedChatModel(
        messages=iter(
            [
                _tool_msg(
                    "request_slots_tool",
                    {
                        "intent": "hotel_booking",
                        "known_slots": [
                            {"name": "location", "value": "Goa"},
                            {"name": "check_in_date", "value": "2026-12-25"},
                        ],
                    },
                    "c1",
                ),
                _tool_msg(
                    "check_hotel_availability",
                    {
                        "location": "Goa",
                        "check_in_date": "2026-12-25",
                        "check_out_date": "2026-12-27",
                        "guests": 2,
                        "preference": "Popular",
                    },
                    "c2",
                ),
            ]
        )
    )
    graph = build_graph(model=model)
    cfg = {"configurable": {"thread_id": "test-hotel-tap-rel"}}

    graph.invoke(_initial_state("Hotel in Goa checking in 2026-12-25"), cfg)
    intr1 = _pending_interrupt(graph, cfg)
    assert intr1["type"] == "slot_filling"
    co_ctrl = next(c for c in intr1["tap_controls"] if c["field"] == "check_out_date")
    assert co_ctrl["min_date"] == "2026-12-26"
    assert co_ctrl["options"][0]["value"] == "2026-12-26"

    graph.invoke(Command(resume="2026-12-27, 2 guests, Popular"), cfg)
    intr_sel = _pending_interrupt(graph, cfg)
    assert intr_sel["type"] == "hotel_selection"

    res_cancel = graph.invoke(Command(resume="cancel"), cfg)
    assert res_cancel["booking_status"] == "cancelled"
    assert "cancelled" in res_cancel["final_response"].lower()

    model2 = ScriptedChatModel(
        messages=iter(
            [
                _tool_msg(
                    "check_hotel_availability",
                    {
                        "location": "Pune",
                        "check_in_date": "2026-12-20",
                        "check_out_date": "2026-12-22",
                        "guests": 1,
                        "preference": "Low Price",
                    },
                    "s1",
                ),
                _tool_msg(
                    "find_clinical_slots",
                    {
                        "specialty_or_doctor": "Dr. Sen",
                        "preferred_date": "2026-12-21",
                        "patient_name": "Rohan Das",
                    },
                    "s2",
                ),
                _tool_msg(
                    "book_clinical_appointment_tool",
                    {
                        "specialty_or_doctor": "Dr. Sen",
                        "preferred_date": "2026-12-21",
                        "patient_name": "Rohan Das",
                    },
                    "s3",
                ),
            ]
        )
    )
    graph2 = build_graph(model=model2)
    cfg2 = {"configurable": {"thread_id": "test-hotel-sel-switch"}}
    graph2.invoke(_initial_state("Hotel in Pune 2026-12-20 to 2026-12-22 1 guest Low Price"), cfg2)
    assert _pending_interrupt(graph2, cfg2)["type"] == "hotel_selection"

    graph2.invoke(
        Command(resume="Actually book a doctor appointment with Dr. Sen on 2026-12-21 for Rohan Das"),
        cfg2,
    )
    intr_conf = _pending_interrupt(graph2, cfg2)
    assert intr_conf["type"] == "confirmation"
    assert intr_conf["intent"] == "clinical_appointment"


def test_clinical_past_date_reprompts() -> None:
    model = ScriptedChatModel(
        messages=iter(
            [
                _tool_msg(
                    "find_clinical_slots",
                    {
                        "specialty_or_doctor": "Cardiology",
                        "preferred_date": "2025-05-01",
                        "patient_name": "Ananya Roy",
                    },
                    "c1",
                ),
                _tool_msg(
                    "find_clinical_slots",
                    {
                        "specialty_or_doctor": "Cardiology",
                        "preferred_date": "2026-12-20",
                        "patient_name": "Ananya Roy",
                    },
                    "c2",
                ),
                _tool_msg(
                    "book_clinical_appointment_tool",
                    {
                        "specialty_or_doctor": "Cardiology",
                        "preferred_date": "2026-12-20",
                        "patient_name": "Ananya Roy",
                    },
                    "c3",
                ),
            ]
        )
    )
    graph = build_graph(model=model)
    cfg = {"configurable": {"thread_id": "test-clinical-past-date"}}

    graph.invoke(_initial_state("Cardiology appointment on 2025-05-01 for Ananya Roy"), cfg)
    intr = _pending_interrupt(graph, cfg)
    assert intr["type"] == "slot_filling"
    assert intr["missing_slots"] == ["preferred_date"]

    graph.invoke(Command(resume="2026-12-20"), cfg)
    assert _pending_interrupt(graph, cfg)["type"] == "confirmation"
    res = graph.invoke(Command(resume="confirm"), cfg)
    assert res["booking_status"] == "completed"
    assert res["booking_result"]["confirmation_id"].startswith("CLN-")


def test_weather_out_of_range_date_adds_notice(monkeypatch) -> None:
    from agent.services import fetch_weather

    class _FakeResp:
        def __init__(self, payload: dict) -> None:
            self._payload = payload

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return self._payload

    class _FakeClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url: str, params=None):
            if "geocoding" in url:
                return _FakeResp(
                    {"results": [{"name": "Delhi", "country": "India", "latitude": 28.6, "longitude": 77.2}]}
                )
            return _FakeResp(
                {
                    "current": {
                        "temperature_2m": 20.0,
                        "apparent_temperature": 19.0,
                        "relative_humidity_2m": 50,
                        "weather_code": 0,
                        "wind_speed_10m": 8.0,
                    },
                    "daily": {
                        "time": ["2026-12-11"],
                        "temperature_2m_max": [23.0],
                        "temperature_2m_min": [11.0],
                        "precipitation_probability_max": [0],
                    },
                }
            )

    monkeypatch.setattr("agent.services.httpx.Client", _FakeClient)
    res = fetch_weather("Delhi", target_date="2026-12-30")
    assert res["available"] is True
    assert "outside the 7-day forecast range" in res["summary"]


def test_clinical_search_fetches_doctors_hospitals_and_disease_links(monkeypatch) -> None:
    from agent.services import search_web_clinical_options

    class _ClinicalSearchResp:
        def __init__(self, text: str) -> None:
            self.status_code = 200
            self.text = text

    class _FakeClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url: str, params=None):
            q = (params or {}).get("q", "").lower()
            if "mayo" in q or "symptoms" in q:
                return _ClinicalSearchResp(
                    '<div class="result">'
                    '<a class="result__a" href="https://example.org/diabetes-guide">Diabetes Symptoms & Treatment</a>'
                    '<a class="result__snippet">Overview of diabetes care and blood sugar management.</a>'
                    "</div>"
                )
            return _ClinicalSearchResp(
                '<div class="result">'
                '<a class="result__a" href="https://example.org/delhi-endocrinology">Top Endocrinology Doctors in Delhi for Diabetes</a>'
                '<a class="result__snippet">Book diabetes specialists at leading Delhi hospitals.</a>'
                "</div>"
            )

    monkeypatch.setattr("agent.services.httpx.Client", _FakeClient)

    res = search_web_clinical_options(
        specialty_or_doctor="diabetes",
        preferred_date="2026-12-20",
        reason="diabetes",
        location="Delhi",
    )
    assert res["specialty"] == "Endocrinology"
    assert len(res["clinical_options"]) == 3
    assert res["clinical_options"][0]["url"] == "https://example.org/delhi-endocrinology"
    assert "Delhi" in res["clinical_options"][0]["hospital_name"]
    assert res["clinical_options"][1]["url"].startswith("https://www.google.com/search?q=")
    assert any(s["url"] == "https://example.org/diabetes-guide" for s in res["web_sources"])


def test_clinical_graph_flow_with_disease_and_offline_fallback_links(monkeypatch) -> None:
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

    model = ScriptedChatModel(
        messages=iter(
            [
                _tool_msg(
                    "find_clinical_slots",
                    {
                        "specialty_or_doctor": "Cardiology",
                        "reason": "chest pain",
                        "clinic_location": "Mumbai",
                        "preferred_date": "2026-12-22",
                        "patient_name": "Asha Verma",
                    },
                    "c1",
                ),
                _tool_msg(
                    "book_clinical_appointment_tool",
                    {
                        "specialty_or_doctor": "Cardiology",
                        "reason": "chest pain",
                        "clinic_location": "Mumbai",
                        "preferred_date": "2026-12-22",
                        "patient_name": "Asha Verma",
                    },
                    "c2",
                ),
            ]
        )
    )
    graph = build_graph(model=model)
    cfg = {"configurable": {"thread_id": "test-clinical-disease"}}

    graph.invoke(
        _initial_state("Book cardiology for chest pain in Mumbai on 2026-12-22 for Asha Verma"),
        cfg,
    )
    intr = _pending_interrupt(graph, cfg)
    assert intr["type"] == "confirmation"
    assert len(intr["clinical_options"]) == 3
    assert "practo.com" in intr["clinical_options"][0]["url"]
    assert any("medlineplus" in s["url"] for s in intr["web_sources"])
    assert "Matched Doctors & Hospitals" in intr["question"]
    assert "Disease & Care Resources" in intr["question"]

    res = graph.invoke(Command(resume="confirm"), cfg)
    assert res["booking_status"] == "completed"
    assert res["booking_result"]["confirmation_id"].startswith("CLN-")
    assert len(res["booking_result"]["clinical_options"]) == 3


def test_hotel_preserves_checkin_when_llm_duplicates_checkout_and_uses_inr(monkeypatch) -> None:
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

    model = ScriptedChatModel(
        messages=iter(
            [
                _tool_msg(
                    "request_slots_tool",
                    {
                        "intent": "hotel_booking",
                        "known_slots": [
                            {"name": "location", "value": "delhi"},
                            {"name": "check_in_date", "value": "2026-12-24"},
                        ],
                    },
                    "c1",
                ),
                _tool_msg(
                    "check_hotel_availability",
                    {
                        "location": "delhi",
                        "check_in_date": "2026-12-26",
                        "check_out_date": "2026-12-26",
                        "guests": 1,
                        "preference": "Low Price",
                    },
                    "c2",
                ),
            ]
        )
    )
    graph = build_graph(model=model)
    cfg = {"configurable": {"thread_id": "test-dup-checkout-inr"}}

    graph.invoke(_initial_state("delhi 24th"), cfg)
    intr1 = _pending_interrupt(graph, cfg)
    assert intr1["type"] == "slot_filling"
    assert "((" not in intr1["question"]
    assert "Low Price, Popular" not in intr1["question"]

    graph.invoke(
        Command(resume="Check-out Date: 2026-12-26, Guests: 1, Hotel Price Tier: Low Price"),
        cfg,
    )
    intr_sel = _pending_interrupt(graph, cfg)
    assert intr_sel["type"] == "hotel_selection"
    hotels = intr_sel["hotels"]
    assert hotels[0]["nights"] == 2
    assert hotels[0]["currency"] == "INR"
    assert hotels[0]["price_display"].startswith("₹")
    assert "$" not in hotels[0]["price_display"]
    assert "Delhi" in hotels[0]["name"]

    snapshot_slots = graph.get_state(cfg).values["slots"]
    assert snapshot_slots["check_in_date"] == "2026-12-24"
    assert snapshot_slots["check_out_date"] == "2026-12-26"


def test_prices_formatted_in_rupees_across_domains(monkeypatch) -> None:
    import httpx
    from agent.services import (
        _format_inr,
        search_web_clinical_options,
        search_web_flights,
        search_web_hotels,
    )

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

    assert _format_inr(2500) == "₹2,500"
    assert _format_inr(125000) == "₹1,25,000"

    hotels_res = search_web_hotels("delhi", "2026-12-24", "2026-12-26", guests=1, preference="Low Price")
    for h in hotels_res["hotels"]:
        assert h["currency"] == "INR"
        assert "₹" in h["price_display"]
        assert "$" not in h["price_display"]

    flights_res = search_web_flights("Delhi", "Mumbai", "2026-12-24", cabin_class="Economy", passengers=2)
    for f in flights_res["flights"]:
        assert f["currency"] == "INR"
        assert "₹" in f["price_display"]
        assert "$" not in f["price_display"]

    clinical_res = search_web_clinical_options("Cardiology", "2026-12-24", location="Delhi")
    for doc in clinical_res["clinical_options"]:
        assert doc["consultation_fee"].startswith("₹")
        assert "$" not in doc["consultation_fee"]
