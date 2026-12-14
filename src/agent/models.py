"""SQLAlchemy 2.0 ORM models for users, threads, messages, bookings, search history, and LangGraph checkpoints."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import ForeignKey, Index, Integer, LargeBinary, String, Text, desc
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def json_dumps(value: Any) -> str:
    """Serialize Python objects safely to JSON strings."""
    return json.dumps(value, default=str, ensure_ascii=False)


def json_loads(raw: str | None, default: Any) -> Any:
    """Deserialize JSON text with a safe fallback."""
    if not raw:
        return default
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return default


class Base(DeclarativeBase):
    """Base declarative class for all SQLite ORM models."""


class User(Base):
    """Stored user profile and learned booking preferences."""

    __tablename__ = "users"

    user_id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str | None] = mapped_column(String, nullable=True)
    email: Mapped[str | None] = mapped_column(String, nullable=True)
    phone: Mapped[str | None] = mapped_column(String, nullable=True)
    preferred_location: Mapped[str | None] = mapped_column(String, nullable=True)
    preferred_cabin_class: Mapped[str | None] = mapped_column(String, nullable=True)
    preferred_hotel_tier: Mapped[str | None] = mapped_column(String, nullable=True)
    metadata_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    created_at: Mapped[str] = mapped_column(String, nullable=False)
    updated_at: Mapped[str] = mapped_column(String, nullable=False)

    threads: Mapped[list[Thread]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "user_id": self.user_id,
            "name": self.name,
            "email": self.email,
            "phone": self.phone,
            "preferred_location": self.preferred_location,
            "preferred_cabin_class": self.preferred_cabin_class,
            "preferred_hotel_tier": self.preferred_hotel_tier,
            "metadata": json_loads(self.metadata_json, {}),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


class Thread(Base):
    """Conversation thread metadata and latest state snapshot."""

    __tablename__ = "threads"
    __table_args__ = (
        Index("idx_threads_user_updated", "user_id", desc("updated_at")),
    )

    thread_id: Mapped[str] = mapped_column(String, primary_key=True)
    user_id: Mapped[str] = mapped_column(
        String,
        ForeignKey("users.user_id", ondelete="CASCADE"),
        nullable=False,
        default="default",
    )
    intent: Mapped[str | None] = mapped_column(String, nullable=True)
    booking_status: Mapped[str | None] = mapped_column(String, nullable=True)
    slots_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    missing_slots_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    tools_used_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    last_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    final_response: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(String, nullable=False)
    updated_at: Mapped[str] = mapped_column(String, nullable=False)

    user: Mapped[User] = relationship(back_populates="threads")
    messages: Mapped[list[Message]] = relationship(
        back_populates="thread",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "thread_id": self.thread_id,
            "user_id": self.user_id,
            "intent": self.intent,
            "booking_status": self.booking_status,
            "slots": json_loads(self.slots_json, {}),
            "missing_slots": json_loads(self.missing_slots_json, []),
            "tools_used": json_loads(self.tools_used_json, []),
            "last_message": self.last_message,
            "final_response": self.final_response,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


class Message(Base):
    """Ordered chat message log per thread."""

    __tablename__ = "messages"
    __table_args__ = (Index("idx_messages_thread_id", "thread_id", "id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    thread_id: Mapped[str] = mapped_column(
        String,
        ForeignKey("threads.thread_id", ondelete="CASCADE"),
        nullable=False,
    )
    user_id: Mapped[str] = mapped_column(String, nullable=False, default="default")
    role: Mapped[str] = mapped_column(String, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    created_at: Mapped[str] = mapped_column(String, nullable=False)

    thread: Mapped[Thread] = relationship(back_populates="messages")

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "thread_id": self.thread_id,
            "user_id": self.user_id,
            "role": self.role,
            "content": self.content,
            "metadata": json_loads(self.metadata_json, {}),
            "created_at": self.created_at,
        }


class Booking(Base):
    """Confirmed booking records."""

    __tablename__ = "bookings"
    __table_args__ = (
        Index("idx_bookings_user_created", "user_id", desc("created_at")),
        Index("idx_bookings_thread", "thread_id"),
    )

    confirmation_id: Mapped[str] = mapped_column(String, primary_key=True)
    thread_id: Mapped[str | None] = mapped_column(String, nullable=True)
    user_id: Mapped[str] = mapped_column(String, nullable=False, default="default")
    domain: Mapped[str] = mapped_column(String, nullable=False)
    intent: Mapped[str | None] = mapped_column(String, nullable=True)
    status: Mapped[str] = mapped_column(String, nullable=False)
    details_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[str] = mapped_column(String, nullable=False)
    updated_at: Mapped[str] = mapped_column(String, nullable=False)

    def to_dict(self) -> dict[str, Any]:
        return {
            "confirmation_id": self.confirmation_id,
            "thread_id": self.thread_id,
            "user_id": self.user_id,
            "domain": self.domain,
            "intent": self.intent,
            "status": self.status,
            "details": json_loads(self.details_json, {}),
            "summary": self.summary,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


class SearchHistory(Base):
    """Persisted flight, hotel, clinical search, and weather lookup records."""

    __tablename__ = "search_history"
    __table_args__ = (
        Index("idx_search_history_user_created", "user_id", desc("created_at")),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    thread_id: Mapped[str | None] = mapped_column(String, nullable=True)
    user_id: Mapped[str] = mapped_column(String, nullable=False, default="default")
    domain: Mapped[str] = mapped_column(String, nullable=False)
    query_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    result_summary: Mapped[str] = mapped_column(Text, nullable=False)
    result_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    created_at: Mapped[str] = mapped_column(String, nullable=False)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "thread_id": self.thread_id,
            "user_id": self.user_id,
            "domain": self.domain,
            "query": json_loads(self.query_json, {}),
            "result_summary": self.result_summary,
            "result": json_loads(self.result_json, {}),
            "created_at": self.created_at,
        }


class CheckpointRecord(Base):
    """LangGraph checkpoint state payload."""

    __tablename__ = "checkpoints"

    thread_id: Mapped[str] = mapped_column(String, primary_key=True)
    checkpoint_ns: Mapped[str] = mapped_column(String, primary_key=True, default="")
    checkpoint_id: Mapped[str] = mapped_column(String, primary_key=True)
    parent_checkpoint_id: Mapped[str | None] = mapped_column(String, nullable=True)
    type: Mapped[str | None] = mapped_column(String, nullable=True)
    checkpoint: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    metadata_type: Mapped[str] = mapped_column(String, nullable=False, default="msgpack")
    metadata_blob: Mapped[bytes] = mapped_column("metadata", LargeBinary, nullable=False)


class CheckpointBlob(Base):
    """LangGraph channel version blob storage."""

    __tablename__ = "checkpoint_blobs"

    thread_id: Mapped[str] = mapped_column(String, primary_key=True)
    checkpoint_ns: Mapped[str] = mapped_column(String, primary_key=True, default="")
    channel: Mapped[str] = mapped_column(String, primary_key=True)
    version: Mapped[str] = mapped_column(String, primary_key=True)
    type: Mapped[str] = mapped_column(String, nullable=False)
    blob: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)


class CheckpointWrite(Base):
    """LangGraph pending write storage."""

    __tablename__ = "checkpoint_writes"

    thread_id: Mapped[str] = mapped_column(String, primary_key=True)
    checkpoint_ns: Mapped[str] = mapped_column(String, primary_key=True, default="")
    checkpoint_id: Mapped[str] = mapped_column(String, primary_key=True)
    task_id: Mapped[str] = mapped_column(String, primary_key=True)
    idx: Mapped[int] = mapped_column(Integer, primary_key=True)
    channel: Mapped[str] = mapped_column(String, nullable=False)
    type: Mapped[str | None] = mapped_column(String, nullable=True)
    blob: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    task_path: Mapped[str] = mapped_column(String, nullable=False, default="")
