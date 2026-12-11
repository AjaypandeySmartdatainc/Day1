"""SQLite database layer with restricted, parameterized operations."""

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Generator, List, Optional


def _resolve_sqlite_path(database_url: str) -> str:
    """Extract filesystem path from a sqlite:/// URL."""
    if database_url.startswith("sqlite:///"):
        return database_url.replace("sqlite:///", "", 1)
    return database_url


class DatabaseManager:
    """Manages SQLite connections and safe, parameterized CRUD operations.

    The agent never receives raw SQL access; it only interacts with
    high-level service methods.
    """

    def __init__(self, database_url: str = "sqlite:///./ai_course_agent.db") -> None:
        self.db_path = _resolve_sqlite_path(database_url)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _get_connection(self) -> Generator[sqlite3.Connection, None, None]:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        """Create required tables if they do not exist."""
        with self._get_connection() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS learners (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    current_skills TEXT NOT NULL,
                    target_job_role TEXT NOT NULL,
                    learning_interests TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS recommendations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    learner_id INTEGER NOT NULL,
                    recommendation_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (learner_id) REFERENCES learners (id)
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS conversation_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    learner_id INTEGER NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (learner_id) REFERENCES learners (id)
                )
                """
            )

    def create_learner(
        self,
        name: str,
        current_skills: Dict[str, int],
        target_job_role: str,
        learning_interests: List[str],
    ) -> int:
        """Insert a new learner profile and return its ID."""
        now = datetime.now(timezone.utc).isoformat()
        with self._get_connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO learners (name, current_skills, target_job_role, learning_interests, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    name,
                    json.dumps(current_skills),
                    target_job_role,
                    json.dumps(learning_interests),
                    now,
                ),
            )
            return int(cursor.lastrowid)

    def get_learner(self, learner_id: int) -> Optional[Dict[str, Any]]:
        """Fetch a learner profile by ID."""
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT id, name, current_skills, target_job_role, learning_interests FROM learners WHERE id = ?",
                (learner_id,),
            ).fetchone()
            if row is None:
                return None
            return {
                "learner_id": row["id"],
                "name": row["name"],
                "current_skills": json.loads(row["current_skills"]),
                "target_job_role": row["target_job_role"],
                "learning_interests": json.loads(row["learning_interests"]),
            }

    def save_recommendation(self, learner_id: int, recommendation: Dict[str, Any]) -> int:
        """Persist a generated recommendation payload for a learner."""
        now = datetime.now(timezone.utc).isoformat()
        with self._get_connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO recommendations (learner_id, recommendation_json, created_at)
                VALUES (?, ?, ?)
                """,
                (learner_id, json.dumps(recommendation), now),
            )
            return int(cursor.lastrowid)

    def get_latest_recommendation(self, learner_id: int) -> Optional[Dict[str, Any]]:
        """Retrieve the most recent recommendation for a learner."""
        with self._get_connection() as conn:
            row = conn.execute(
                """
                SELECT recommendation_json FROM recommendations
                WHERE learner_id = ?
                ORDER BY id DESC LIMIT 1
                """,
                (learner_id,),
            ).fetchone()
            if row is None:
                return None
            return json.loads(row["recommendation_json"])

    def add_message(self, learner_id: int, role: str, content: str) -> None:
        """Append a conversation message ('user' or 'assistant') for a learner."""
        now = datetime.now(timezone.utc).isoformat()
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT INTO conversation_history (learner_id, role, content, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (learner_id, role, content, now),
            )

    def get_conversation_history(
        self, learner_id: int, limit: int = 20
    ) -> List[Dict[str, str]]:
        """Return recent conversation messages for a learner in chronological order."""
        with self._get_connection() as conn:
            rows = conn.execute(
                """
                SELECT role, content FROM conversation_history
                WHERE learner_id = ?
                ORDER BY id DESC LIMIT ?
                """,
                (learner_id, limit),
            ).fetchall()
            return [{"role": row["role"], "content": row["content"]} for row in reversed(rows)]
