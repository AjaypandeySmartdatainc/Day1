"""SQLAlchemy ORM persistence layer for users, threads, messages, bookings, search history, and LangGraph checkpoints."""

from __future__ import annotations

import os
import random
import threading
from collections.abc import AsyncIterator, Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    WRITES_IDX_MAP,
    BaseCheckpointSaver,
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
    SerializerProtocol,
    get_checkpoint_id,
    get_checkpoint_metadata,
    writes_sort_key,
)
from sqlalchemy import create_engine, delete, event, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from agent.models import (
    Base,
    Booking,
    CheckpointBlob,
    CheckpointRecord,
    CheckpointWrite,
    Message,
    SearchHistory,
    Thread,
    User,
    json_dumps,
    json_loads,
)

DEFAULT_DB_RELATIVE_PATH = "data/booking_agent.db"


def get_default_db_path() -> str:
    """Return the configured SQLite database path from environment or default."""
    return os.getenv("BOOKING_DB_PATH", DEFAULT_DB_RELATIVE_PATH)


def _utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


class BookingDatabase:
    """Thread-safe SQLAlchemy ORM store for users, conversations, bookings, search history, and checkpoints."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        raw_path = str(db_path) if db_path is not None else get_default_db_path()
        self.db_path = raw_path
        self._lock = threading.RLock()

        if raw_path != ":memory:":
            resolved = Path(raw_path).expanduser().resolve()
            resolved.parent.mkdir(parents=True, exist_ok=True)
            resolved_path = str(resolved)
            url = f"sqlite:///{resolved_path}"
            self._engine = create_engine(
                url,
                connect_args={"check_same_thread": False},
            )
        else:
            resolved_path = ":memory:"
            self._engine = create_engine(
                "sqlite:///:memory:",
                connect_args={"check_same_thread": False},
                poolclass=StaticPool,
            )

        self.resolved_path = resolved_path

        @event.listens_for(self._engine, "connect")
        def _set_sqlite_pragmas(dbapi_conn: Any, _conn_record: Any) -> None:
            cursor = dbapi_conn.cursor()
            if resolved_path != ":memory:":
                cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.close()

        self.Session: sessionmaker[Session] = sessionmaker(
            bind=self._engine,
            expire_on_commit=False,
        )
        Base.metadata.create_all(self._engine)

    def close(self) -> None:
        """Dispose the underlying SQLAlchemy engine and connection pool."""
        with self._lock:
            self._engine.dispose()

    def _ensure_user_in_session(self, session: Session, user_id: str, now: str) -> None:
        stmt = (
            sqlite_insert(User)
            .values(
                user_id=user_id,
                metadata_json="{}",
                created_at=now,
                updated_at=now,
            )
            .on_conflict_do_nothing(index_elements=[User.user_id])
        )
        session.execute(stmt)

    # ------------------------------------------------------------------
    # Users
    # ------------------------------------------------------------------

    def ensure_user(self, user_id: str = "default") -> dict[str, Any]:
        """Ensure a user row exists and return it."""
        clean_id = (user_id or "default").strip() or "default"
        now = _utc_now_iso()
        with self._lock, self.Session() as session:
            self._ensure_user_in_session(session, clean_id, now)
            session.commit()
            user = session.get(User, clean_id)
            assert user is not None
            return user.to_dict()

    def upsert_user(
        self,
        user_id: str = "default",
        *,
        name: str | None = None,
        email: str | None = None,
        phone: str | None = None,
        preferred_location: str | None = None,
        preferred_cabin_class: str | None = None,
        preferred_hotel_tier: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Create or update a user profile and preferences."""
        clean_id = (user_id or "default").strip() or "default"
        now = _utc_now_iso()
        with self._lock, self.Session() as session:
            user = session.get(User, clean_id)
            if user is None:
                user = User(
                    user_id=clean_id,
                    name=name,
                    email=email,
                    phone=phone,
                    preferred_location=preferred_location,
                    preferred_cabin_class=preferred_cabin_class,
                    preferred_hotel_tier=preferred_hotel_tier,
                    metadata_json=json_dumps(metadata or {}),
                    created_at=now,
                    updated_at=now,
                )
                session.add(user)
            else:
                merged_meta = json_loads(user.metadata_json, {})
                if metadata:
                    merged_meta.update(metadata)
                if name is not None:
                    user.name = name
                if email is not None:
                    user.email = email
                if phone is not None:
                    user.phone = phone
                if preferred_location is not None:
                    user.preferred_location = preferred_location
                if preferred_cabin_class is not None:
                    user.preferred_cabin_class = preferred_cabin_class
                if preferred_hotel_tier is not None:
                    user.preferred_hotel_tier = preferred_hotel_tier
                user.metadata_json = json_dumps(merged_meta)
                user.updated_at = now
            session.commit()
            return user.to_dict()

    def get_user(self, user_id: str) -> dict[str, Any] | None:
        """Fetch a user profile by ID."""
        with self._lock, self.Session() as session:
            user = session.get(User, user_id)
            return user.to_dict() if user else None

    def list_users(self, limit: int = 50) -> list[dict[str, Any]]:
        """List stored users ordered by most recently updated."""
        with self._lock, self.Session() as session:
            stmt = select(User).order_by(User.updated_at.desc()).limit(limit)
            return [u.to_dict() for u in session.scalars(stmt)]

    # ------------------------------------------------------------------
    # Threads & Messages
    # ------------------------------------------------------------------

    def _upsert_thread_in_session(
        self,
        session: Session,
        thread_id: str,
        *,
        user_id: str,
        now: str,
        intent: str | None = None,
        booking_status: str | None = None,
        slots: dict[str, Any] | None = None,
        missing_slots: list[str] | None = None,
        tools_used: list[str] | None = None,
        last_message: str | None = None,
        final_response: str | None = None,
    ) -> Thread:
        self._ensure_user_in_session(session, user_id, now)
        thread = session.get(Thread, thread_id)
        if thread is None:
            thread = Thread(
                thread_id=thread_id,
                user_id=user_id,
                intent=intent,
                booking_status=booking_status,
                slots_json=json_dumps(slots or {}),
                missing_slots_json=json_dumps(missing_slots or []),
                tools_used_json=json_dumps(tools_used or []),
                last_message=last_message,
                final_response=final_response,
                created_at=now,
                updated_at=now,
            )
            session.add(thread)
        else:
            thread.user_id = user_id
            if intent is not None:
                thread.intent = intent
            if booking_status is not None:
                thread.booking_status = booking_status
            if slots is not None:
                thread.slots_json = json_dumps(slots)
            if missing_slots is not None:
                thread.missing_slots_json = json_dumps(missing_slots)
            if tools_used is not None:
                thread.tools_used_json = json_dumps(tools_used)
            if last_message is not None:
                thread.last_message = last_message
            if final_response is not None:
                thread.final_response = final_response
            thread.updated_at = now
        return thread

    def upsert_thread(
        self,
        thread_id: str,
        *,
        user_id: str = "default",
        intent: str | None = None,
        booking_status: str | None = None,
        slots: dict[str, Any] | None = None,
        missing_slots: list[str] | None = None,
        tools_used: list[str] | None = None,
        last_message: str | None = None,
        final_response: str | None = None,
    ) -> dict[str, Any]:
        """Create or update conversation thread metadata and latest state snapshot."""
        clean_user = (user_id or "default").strip() or "default"
        now = _utc_now_iso()
        with self._lock, self.Session() as session:
            thread = self._upsert_thread_in_session(
                session,
                thread_id,
                user_id=clean_user,
                now=now,
                intent=intent,
                booking_status=booking_status,
                slots=slots,
                missing_slots=missing_slots,
                tools_used=tools_used,
                last_message=last_message,
                final_response=final_response,
            )
            session.commit()
            return thread.to_dict()

    def get_thread(self, thread_id: str) -> dict[str, Any] | None:
        """Fetch a conversation thread record by ID."""
        with self._lock, self.Session() as session:
            thread = session.get(Thread, thread_id)
            return thread.to_dict() if thread else None

    def list_threads(
        self,
        *,
        user_id: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """List conversation threads ordered by most recently updated."""
        with self._lock, self.Session() as session:
            stmt = select(Thread)
            if user_id:
                stmt = stmt.where(Thread.user_id == user_id)
            stmt = stmt.order_by(Thread.updated_at.desc()).limit(limit)
            return [t.to_dict() for t in session.scalars(stmt)]

    def delete_thread_records(self, thread_id: str) -> None:
        """Delete thread metadata and messages (checkpoints are cleared by checkpointer)."""
        with self._lock, self.Session() as session:
            session.execute(delete(Message).where(Message.thread_id == thread_id))
            session.execute(delete(Thread).where(Thread.thread_id == thread_id))
            session.commit()

    def add_message(
        self,
        thread_id: str,
        role: str,
        content: str,
        *,
        user_id: str = "default",
        metadata: dict[str, Any] | None = None,
    ) -> int:
        """Append a chat message to the SQLite message log."""
        clean_user = (user_id or "default").strip() or "default"
        now = _utc_now_iso()
        with self._lock, self.Session() as session:
            self._upsert_thread_in_session(
                session,
                thread_id,
                user_id=clean_user,
                now=now,
                last_message=content,
            )
            msg = Message(
                thread_id=thread_id,
                user_id=clean_user,
                role=role,
                content=content,
                metadata_json=json_dumps(metadata or {}),
                created_at=now,
            )
            session.add(msg)
            session.commit()
            return int(msg.id or 0)

    def get_messages(self, thread_id: str, limit: int = 200) -> list[dict[str, Any]]:
        """Retrieve ordered chat messages for a thread."""
        with self._lock, self.Session() as session:
            stmt = (
                select(Message)
                .where(Message.thread_id == thread_id)
                .order_by(Message.id.asc())
                .limit(limit)
            )
            return [m.to_dict() for m in session.scalars(stmt)]

    # ------------------------------------------------------------------
    # Bookings
    # ------------------------------------------------------------------

    def save_booking(
        self,
        confirmation_id: str,
        domain: str,
        status: str,
        details: dict[str, Any],
        summary: str,
        *,
        intent: str | None = None,
        thread_id: str | None = None,
        user_id: str = "default",
    ) -> dict[str, Any]:
        """Insert or update a booking confirmation record."""
        clean_user = (user_id or "default").strip() or "default"
        now = _utc_now_iso()
        with self._lock, self.Session() as session:
            self._ensure_user_in_session(session, clean_user, now)
            booking = session.get(Booking, confirmation_id)
            if booking is None:
                booking = Booking(
                    confirmation_id=confirmation_id,
                    thread_id=thread_id,
                    user_id=clean_user,
                    domain=domain,
                    intent=intent,
                    status=status,
                    details_json=json_dumps(details),
                    summary=summary,
                    created_at=now,
                    updated_at=now,
                )
                session.add(booking)
            else:
                if thread_id is not None:
                    booking.thread_id = thread_id
                booking.user_id = clean_user
                booking.domain = domain
                if intent is not None:
                    booking.intent = intent
                booking.status = status
                booking.details_json = json_dumps(details)
                booking.summary = summary
                booking.updated_at = now
            session.commit()
            return booking.to_dict()

    def get_booking(self, confirmation_id: str) -> dict[str, Any] | None:
        """Fetch a booking record by confirmation ID."""
        with self._lock, self.Session() as session:
            booking = session.get(Booking, confirmation_id)
            return booking.to_dict() if booking else None

    def list_bookings(
        self,
        *,
        user_id: str | None = None,
        thread_id: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """List stored bookings filtered optionally by user_id and/or thread_id."""
        with self._lock, self.Session() as session:
            stmt = select(Booking)
            if user_id:
                stmt = stmt.where(Booking.user_id == user_id)
            if thread_id:
                stmt = stmt.where(Booking.thread_id == thread_id)
            stmt = stmt.order_by(Booking.created_at.desc()).limit(limit)
            return [b.to_dict() for b in session.scalars(stmt)]

    def update_booking_status(self, confirmation_id: str, status: str) -> bool:
        """Update status of an existing booking."""
        now = _utc_now_iso()
        with self._lock, self.Session() as session:
            booking = session.get(Booking, confirmation_id)
            if booking is None:
                return False
            booking.status = status
            booking.updated_at = now
            session.commit()
            return True

    # ------------------------------------------------------------------
    # Search & Weather History
    # ------------------------------------------------------------------

    def save_search_history(
        self,
        domain: str,
        query: dict[str, Any],
        result_summary: str,
        result: dict[str, Any],
        *,
        thread_id: str | None = None,
        user_id: str = "default",
    ) -> int:
        """Persist a search or utility tool result (flights, hotels, clinical, weather)."""
        clean_user = (user_id or "default").strip() or "default"
        now = _utc_now_iso()
        with self._lock, self.Session() as session:
            self._ensure_user_in_session(session, clean_user, now)
            record = SearchHistory(
                thread_id=thread_id,
                user_id=clean_user,
                domain=domain,
                query_json=json_dumps(query),
                result_summary=result_summary,
                result_json=json_dumps(result),
                created_at=now,
            )
            session.add(record)
            session.commit()
            return int(record.id or 0)

    def list_search_history(
        self,
        *,
        user_id: str | None = None,
        thread_id: str | None = None,
        domain: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """Retrieve stored search and weather lookup history."""
        with self._lock, self.Session() as session:
            stmt = select(SearchHistory)
            if user_id:
                stmt = stmt.where(SearchHistory.user_id == user_id)
            if thread_id:
                stmt = stmt.where(SearchHistory.thread_id == thread_id)
            if domain:
                stmt = stmt.where(SearchHistory.domain == domain)
            stmt = stmt.order_by(SearchHistory.id.desc()).limit(limit)
            return [r.to_dict() for r in session.scalars(stmt)]


class SqliteCheckpointSaver(BaseCheckpointSaver[str]):
    """LangGraph BaseCheckpointSaver backed by SQLAlchemy ORM & SQLite (via BookingDatabase)."""

    def __init__(
        self,
        db: BookingDatabase | None = None,
        *,
        db_path: str | Path | None = None,
        serde: SerializerProtocol | None = None,
    ) -> None:
        super().__init__(serde=serde)
        self.db = db or get_database(db_path)

    def _load_blobs(
        self,
        session: Session,
        thread_id: str,
        checkpoint_ns: str,
        versions: ChannelVersions,
    ) -> dict[str, Any]:
        if not versions:
            return {}
        result: dict[str, Any] = {}
        for channel, ver in versions.items():
            blob_row = session.get(
                CheckpointBlob,
                (thread_id, checkpoint_ns, channel, str(ver)),
            )
            if blob_row is None or blob_row.type == "empty":
                continue
            result[channel] = self.serde.loads_typed((blob_row.type, blob_row.blob))
        return result

    def _load_writes(
        self,
        session: Session,
        thread_id: str,
        checkpoint_ns: str,
        checkpoint_id: str,
    ) -> list[tuple[str, str, Any]]:
        stmt = select(CheckpointWrite).where(
            CheckpointWrite.thread_id == thread_id,
            CheckpointWrite.checkpoint_ns == checkpoint_ns,
            CheckpointWrite.checkpoint_id == checkpoint_id,
        )
        rows = list(session.scalars(stmt))
        ordered = sorted(
            rows,
            key=lambda r: writes_sort_key(r.task_path or "", r.task_id, r.idx),
        )
        return [
            (r.task_id, r.channel, self.serde.loads_typed((r.type, r.blob)))
            for r in ordered
        ]

    def _record_to_tuple(self, session: Session, record: CheckpointRecord) -> CheckpointTuple:
        checkpoint_data: Checkpoint = self.serde.loads_typed(
            (record.type or "msgpack", record.checkpoint)
        )
        metadata_data: CheckpointMetadata = self.serde.loads_typed(
            (record.metadata_type or "msgpack", record.metadata_blob)
        )

        return CheckpointTuple(
            config={
                "configurable": {
                    "thread_id": record.thread_id,
                    "checkpoint_ns": record.checkpoint_ns,
                    "checkpoint_id": record.checkpoint_id,
                }
            },
            checkpoint={
                **checkpoint_data,
                "channel_values": self._load_blobs(
                    session,
                    record.thread_id,
                    record.checkpoint_ns,
                    checkpoint_data["channel_versions"],
                ),
            },
            metadata=metadata_data,
            parent_config=(
                {
                    "configurable": {
                        "thread_id": record.thread_id,
                        "checkpoint_ns": record.checkpoint_ns,
                        "checkpoint_id": record.parent_checkpoint_id,
                    }
                }
                if record.parent_checkpoint_id
                else None
            ),
            pending_writes=self._load_writes(
                session,
                record.thread_id,
                record.checkpoint_ns,
                record.checkpoint_id,
            ),
        )

    def get_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        thread_id: str = config["configurable"]["thread_id"]
        checkpoint_ns: str = config["configurable"].get("checkpoint_ns", "")
        checkpoint_id = get_checkpoint_id(config)
        with self.db._lock, self.db.Session() as session:
            if checkpoint_id:
                record = session.get(
                    CheckpointRecord,
                    (thread_id, checkpoint_ns, checkpoint_id),
                )
            else:
                stmt = (
                    select(CheckpointRecord)
                    .where(
                        CheckpointRecord.thread_id == thread_id,
                        CheckpointRecord.checkpoint_ns == checkpoint_ns,
                    )
                    .order_by(CheckpointRecord.checkpoint_id.desc())
                    .limit(1)
                )
                record = session.scalars(stmt).first()
            if record is None:
                return None
            return self._record_to_tuple(session, record)

    def list(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> Iterator[CheckpointTuple]:
        with self.db._lock, self.db.Session() as session:
            stmt = select(CheckpointRecord)
            if config:
                stmt = stmt.where(
                    CheckpointRecord.thread_id == config["configurable"]["thread_id"]
                )
                if "checkpoint_ns" in config["configurable"]:
                    stmt = stmt.where(
                        CheckpointRecord.checkpoint_ns
                        == config["configurable"]["checkpoint_ns"]
                    )
                if cp_id := get_checkpoint_id(config):
                    stmt = stmt.where(CheckpointRecord.checkpoint_id == cp_id)
            if before and (before_id := get_checkpoint_id(before)):
                stmt = stmt.where(CheckpointRecord.checkpoint_id < before_id)

            stmt = stmt.order_by(CheckpointRecord.checkpoint_id.desc())
            records = list(session.scalars(stmt))

            remaining = limit
            for record in records:
                tup = self._record_to_tuple(session, record)
                if filter and not all(
                    tup.metadata.get(k) == v for k, v in filter.items()
                ):
                    continue
                if remaining is not None:
                    if remaining <= 0:
                        break
                    remaining -= 1
                yield tup

    def put(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        c = checkpoint.copy()
        thread_id: str = config["configurable"]["thread_id"]
        checkpoint_ns: str = config["configurable"].get("checkpoint_ns", "")
        values: dict[str, Any] = c.pop("channel_values")  # type: ignore[misc]

        cp_type, cp_bytes = self.serde.dumps_typed(c)
        meta_type, meta_bytes = self.serde.dumps_typed(
            get_checkpoint_metadata(config, metadata)
        )
        parent_id = config["configurable"].get("checkpoint_id")

        with self.db._lock, self.db.Session() as session:
            for channel, ver in new_versions.items():
                if channel in values:
                    blob_type, blob_bytes = self.serde.dumps_typed(values[channel])
                else:
                    blob_type, blob_bytes = ("empty", b"")
                blob_stmt = sqlite_insert(CheckpointBlob).values(
                    thread_id=thread_id,
                    checkpoint_ns=checkpoint_ns,
                    channel=channel,
                    version=str(ver),
                    type=blob_type,
                    blob=blob_bytes,
                )
                blob_stmt = blob_stmt.on_conflict_do_update(
                    index_elements=[
                        CheckpointBlob.thread_id,
                        CheckpointBlob.checkpoint_ns,
                        CheckpointBlob.channel,
                        CheckpointBlob.version,
                    ],
                    set_={
                        "type": blob_stmt.excluded.type,
                        "blob": blob_stmt.excluded.blob,
                    },
                )
                session.execute(blob_stmt)

            cp_stmt = sqlite_insert(CheckpointRecord).values(
                thread_id=thread_id,
                checkpoint_ns=checkpoint_ns,
                checkpoint_id=checkpoint["id"],
                parent_checkpoint_id=parent_id,
                type=cp_type,
                checkpoint=cp_bytes,
                metadata_type=meta_type,
                metadata_blob=meta_bytes,
            )
            cp_stmt = cp_stmt.on_conflict_do_update(
                index_elements=[
                    CheckpointRecord.thread_id,
                    CheckpointRecord.checkpoint_ns,
                    CheckpointRecord.checkpoint_id,
                ],
                set_={
                    "parent_checkpoint_id": cp_stmt.excluded.parent_checkpoint_id,
                    "type": cp_stmt.excluded.type,
                    "checkpoint": cp_stmt.excluded.checkpoint,
                    "metadata_type": cp_stmt.excluded.metadata_type,
                    "metadata": cp_stmt.excluded.metadata,
                },
            )
            session.execute(cp_stmt)
            session.commit()

        return {
            "configurable": {
                "thread_id": thread_id,
                "checkpoint_ns": checkpoint_ns,
                "checkpoint_id": checkpoint["id"],
            }
        }

    def put_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        thread_id: str = config["configurable"]["thread_id"]
        checkpoint_ns: str = config["configurable"].get("checkpoint_ns", "")
        checkpoint_id: str = config["configurable"]["checkpoint_id"]

        with self.db._lock, self.db.Session() as session:
            for idx, (channel, value) in enumerate(writes):
                mapped_idx = WRITES_IDX_MAP.get(channel, idx)
                val_type, val_bytes = self.serde.dumps_typed(value)
                write_stmt = sqlite_insert(CheckpointWrite).values(
                    thread_id=thread_id,
                    checkpoint_ns=checkpoint_ns,
                    checkpoint_id=checkpoint_id,
                    task_id=task_id,
                    idx=mapped_idx,
                    channel=channel,
                    type=val_type,
                    blob=val_bytes,
                    task_path=task_path,
                )
                if mapped_idx >= 0:
                    write_stmt = write_stmt.on_conflict_do_nothing(
                        index_elements=[
                            CheckpointWrite.thread_id,
                            CheckpointWrite.checkpoint_ns,
                            CheckpointWrite.checkpoint_id,
                            CheckpointWrite.task_id,
                            CheckpointWrite.idx,
                        ]
                    )
                else:
                    write_stmt = write_stmt.on_conflict_do_update(
                        index_elements=[
                            CheckpointWrite.thread_id,
                            CheckpointWrite.checkpoint_ns,
                            CheckpointWrite.checkpoint_id,
                            CheckpointWrite.task_id,
                            CheckpointWrite.idx,
                        ],
                        set_={
                            "channel": write_stmt.excluded.channel,
                            "type": write_stmt.excluded.type,
                            "blob": write_stmt.excluded.blob,
                            "task_path": write_stmt.excluded.task_path,
                        },
                    )
                session.execute(write_stmt)
            session.commit()

    def delete_thread(self, thread_id: str) -> None:
        with self.db._lock, self.db.Session() as session:
            session.execute(
                delete(CheckpointWrite).where(CheckpointWrite.thread_id == thread_id)
            )
            session.execute(
                delete(CheckpointBlob).where(CheckpointBlob.thread_id == thread_id)
            )
            session.execute(
                delete(CheckpointRecord).where(CheckpointRecord.thread_id == thread_id)
            )
            session.commit()

    async def aget_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        return self.get_tuple(config)

    async def alist(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> AsyncIterator[CheckpointTuple]:
        for item in self.list(config, filter=filter, before=before, limit=limit):
            yield item

    async def aput(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        return self.put(config, checkpoint, metadata, new_versions)

    async def aput_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        self.put_writes(config, writes, task_id, task_path)

    async def adelete_thread(self, thread_id: str) -> None:
        self.delete_thread(thread_id)

    def get_next_version(self, current: str | None, channel: None) -> str:
        if current is None:
            current_v = 0
        elif isinstance(current, int):
            current_v = current
        else:
            current_v = int(current.split(".")[0])
        next_v = current_v + 1
        next_h = random.random()
        return f"{next_v:032}.{next_h:016}"


# ------------------------------------------------------------------
# Shared database registry & context override
# ------------------------------------------------------------------

_DB_LOCK = threading.RLock()
_DB_INSTANCES: dict[str, BookingDatabase] = {}
_ACTIVE_DB: ContextVar[BookingDatabase | None] = ContextVar("active_booking_db", default=None)


def get_database(db_path: str | Path | None = None) -> BookingDatabase:
    """Return the active context BookingDatabase, or a cached instance for db_path."""
    if db_path is None:
        ctx_db = _ACTIVE_DB.get()
        if ctx_db is not None:
            return ctx_db

    raw_path = str(db_path) if db_path is not None else get_default_db_path()
    key = (
        ":memory:"
        if raw_path == ":memory:"
        else str(Path(raw_path).expanduser().resolve())
    )
    with _DB_LOCK:
        existing = _DB_INSTANCES.get(key)
        if existing is None:
            existing = BookingDatabase(db_path=raw_path)
            _DB_INSTANCES[key] = existing
        return existing


@contextmanager
def use_database(db: BookingDatabase) -> Iterator[BookingDatabase]:
    """Temporarily bind a BookingDatabase instance to the current context."""
    token = _ACTIVE_DB.set(db)
    try:
        yield db
    finally:
        _ACTIVE_DB.reset(token)


def reset_database_cache() -> None:
    """Close and clear cached BookingDatabase instances (primarily for tests)."""
    with _DB_LOCK:
        for db in _DB_INSTANCES.values():
            db.close()
        _DB_INSTANCES.clear()
