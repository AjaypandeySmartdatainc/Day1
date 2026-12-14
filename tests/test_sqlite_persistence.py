"""Tests for SQLite persistence of checkpoints, user profiles, threads, messages, bookings, and search history."""

from pathlib import Path
from typing import Any

import httpx
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langgraph.types import Command

from agent.db import BookingDatabase, SqliteCheckpointSaver, reset_database_cache
from agent.graph import build_graph, get_pending_interrupt, make_initial_state
from web.app import create_app


class _PersistenceScriptedModel(GenericFakeChatModel):
    def bind_tools(self, tools: Any, **kwargs: Any) -> "_PersistenceScriptedModel":
        return self


def _tool_msg(name: str, args: dict[str, Any], call_id: str) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[{"name": name, "args": args, "id": call_id, "type": "tool_call"}],
    )


def _patch_offline(monkeypatch) -> None:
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


def test_sqlite_checkpoint_resumes_across_rebuilt_graph_instances(
    tmp_path: Path,
    monkeypatch,
) -> None:
    _patch_offline(monkeypatch)
    db_file = tmp_path / "resume_test.db"

    graph1 = build_graph(
        model=_PersistenceScriptedModel(
            messages=iter(
                [
                    _tool_msg(
                        "find_clinical_slots",
                        {
                            "specialty_or_doctor": "Cardiology",
                            "reason": "chest pain",
                            "clinic_location": "Delhi",
                            "preferred_date": "2026-12-24",
                            "patient_name": "Aarav Mehta",
                        },
                        "c1",
                    ),
                    _tool_msg(
                        "book_clinical_appointment_tool",
                        {
                            "specialty_or_doctor": "Cardiology",
                            "reason": "chest pain",
                            "clinic_location": "Delhi",
                            "preferred_date": "2026-12-24",
                            "patient_name": "Aarav Mehta",
                        },
                        "c2",
                    ),
                ]
            )
        ),
        db_path=db_file,
    )
    config = {"configurable": {"thread_id": "persist-thread-1", "user_id": "user-aarav"}}
    graph1.invoke(
        make_initial_state("Book cardiologist in Delhi on 2026-12-24 for Aarav Mehta"),
        config,
    )
    pending = get_pending_interrupt(graph1, config)
    assert pending is not None
    assert pending["type"] == "confirmation"

    reset_database_cache()
    graph2 = build_graph(
        model=_PersistenceScriptedModel(messages=iter([])),
        db_path=db_file,
    )
    pending_after_restart = get_pending_interrupt(graph2, config)
    assert pending_after_restart is not None
    assert pending_after_restart["type"] == "confirmation"

    final_state = graph2.invoke(Command(resume="confirm"), config)
    assert final_state["booking_status"] == "completed"
    conf_id = final_state["booking_result"]["confirmation_id"]
    assert conf_id.startswith("CLN-")

    db = BookingDatabase(db_file)
    try:
        user = db.get_user("user-aarav")
        assert user is not None
        assert user["name"] == "Aarav Mehta"
        assert user["preferred_location"] == "Delhi"

        thread = db.get_thread("persist-thread-1")
        assert thread is not None
        assert thread["intent"] == "clinical_appointment"
        assert thread["booking_status"] == "completed"

        booking = db.get_booking(conf_id)
        assert booking is not None
        assert booking["user_id"] == "user-aarav"
        assert booking["thread_id"] == "persist-thread-1"
        assert booking["status"] == "confirmed"

        history = db.list_search_history(user_id="user-aarav", thread_id="persist-thread-1")
        assert len(history) == 1
        assert history[0]["domain"] == "clinical_appointment"
    finally:
        db.close()


def test_sqlite_checkpointer_list_and_delete_thread(tmp_path: Path) -> None:
    db = BookingDatabase(tmp_path / "cp_ops.db")
    try:
        saver = SqliteCheckpointSaver(db=db)
        graph = build_graph(
            model=_PersistenceScriptedModel(
                messages=iter([_tool_msg("greet_user_tool", {}, "c1")])
            ),
            checkpointer=saver,
            db=db,
        )
        cfg = {"configurable": {"thread_id": "t-del-1", "user_id": "u1"}}
        graph.invoke(make_initial_state("hi"), cfg)

        checkpoints = list(saver.list(cfg))
        assert len(checkpoints) >= 1
        assert get_pending_interrupt(graph, cfg)["type"] == "greeting"

        saver.delete_thread("t-del-1")
        assert saver.get_tuple(cfg) is None
        assert list(saver.list(cfg)) == []
    finally:
        db.close()


def test_flask_sqlite_endpoints_store_and_expose_user_bookings_threads_and_history(
    tmp_path: Path,
    monkeypatch,
) -> None:
    _patch_offline(monkeypatch)
    db_file = tmp_path / "flask_store.db"

    model = _PersistenceScriptedModel(
        messages=iter(
            [
                _tool_msg(
                    "check_hotel_availability",
                    {
                        "location": "Jaipur",
                        "check_in_date": "2026-12-20",
                        "check_out_date": "2026-12-22",
                        "guests": 2,
                        "preference": "Popular",
                    },
                    "c1",
                ),
                _tool_msg(
                    "book_hotel_room_tool",
                    {
                        "location": "Jaipur",
                        "check_in_date": "2026-12-20",
                        "check_out_date": "2026-12-22",
                        "guests": 2,
                        "preference": "Popular",
                    },
                    "c2",
                ),
            ]
        )
    )
    app = create_app(model=model, db_path=db_file)
    client = app.test_client()

    t1 = client.post(
        "/api/chat",
        json={
            "user_id": "user-priya",
            "message": "Book a popular hotel in Jaipur from 2026-12-20 to 2026-12-22 for 2 guests",
        },
    )
    d1 = t1.get_json()
    assert t1.status_code == 200
    assert d1["user_id"] == "user-priya"
    assert d1["interrupt_type"] == "hotel_selection"
    thread_id = d1["thread_id"]

    t2 = client.post(
        "/api/chat",
        json={"user_id": "user-priya", "thread_id": thread_id, "message": "HTL-POPULAR"},
    )
    assert t2.status_code == 200
    assert t2.get_json()["interrupt_type"] == "confirmation"

    t3 = client.post(
        "/api/chat",
        json={"user_id": "user-priya", "thread_id": thread_id, "message": "confirm"},
    )
    d3 = t3.get_json()
    assert t3.status_code == 200
    assert d3["booking_status"] == "completed"
    conf_id = d3["booking_result"]["confirmation_id"]

    bookings_resp = client.get("/api/bookings?user_id=user-priya")
    assert bookings_resp.status_code == 200
    bookings = bookings_resp.get_json()["bookings"]
    assert len(bookings) == 1
    assert bookings[0]["confirmation_id"] == conf_id
    assert bookings[0]["details"]["location"] == "Jaipur"

    single_booking = client.get(f"/api/bookings/{conf_id}")
    assert single_booking.status_code == 200
    assert single_booking.get_json()["confirmation_id"] == conf_id

    threads_resp = client.get("/api/threads?user_id=user-priya")
    assert threads_resp.status_code == 200
    threads = threads_resp.get_json()["threads"]
    assert len(threads) == 1
    assert threads[0]["thread_id"] == thread_id

    thread_detail = client.get(f"/api/threads/{thread_id}")
    assert thread_detail.status_code == 200
    detail_json = thread_detail.get_json()
    assert len(detail_json["messages"]) == 6
    assert len(detail_json["bookings"]) == 1

    user_resp = client.get("/api/users/user-priya")
    assert user_resp.status_code == 200
    user_json = user_resp.get_json()
    assert user_json["preferred_location"] == "Jaipur"
    assert user_json["preferred_hotel_tier"] == "Popular"

    put_user = client.put(
        "/api/users/user-priya",
        json={"name": "Priya Sharma", "email": "priya@example.com"},
    )
    assert put_user.status_code == 200
    assert put_user.get_json()["name"] == "Priya Sharma"
    assert put_user.get_json()["email"] == "priya@example.com"

    hist_resp = client.get("/api/history?user_id=user-priya")
    assert hist_resp.status_code == 200
    assert len(hist_resp.get_json()["history"]) == 1

    del_resp = client.delete(f"/api/threads/{thread_id}")
    assert del_resp.status_code == 200
    assert client.get(f"/api/threads/{thread_id}").status_code == 404
