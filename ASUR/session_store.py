"""Persistent SQLite session service for ASUR using Python stdlib sqlite3."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from google.adk.events.event import Event
from google.adk.sessions.base_session_service import (
    BaseSessionService,
    GetSessionConfig,
    ListSessionsResponse,
)
from google.adk.sessions.session import Session


class SqliteSessionService(BaseSessionService):
    """Stores ADK sessions and conversation events in a local SQLite database."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    app_name TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    state_json TEXT NOT NULL DEFAULT '{}',
                    last_update_time REAL NOT NULL,
                    PRIMARY KEY (app_name, user_id, session_id)
                );

                CREATE TABLE IF NOT EXISTS events (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    app_name TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    timestamp REAL NOT NULL,
                    event_json TEXT NOT NULL,
                    FOREIGN KEY (app_name, user_id, session_id)
                        REFERENCES sessions (app_name, user_id, session_id)
                        ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_events_session
                    ON events (app_name, user_id, session_id, seq);
                """
            )

    async def create_session(
        self,
        *,
        app_name: str,
        user_id: str,
        state: dict[str, Any] | None = None,
        session_id: str | None = None,
    ) -> Session:
        sid = session_id or str(uuid.uuid4())
        init_state = dict(state) if state else {}
        now = time.time()

        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO sessions (app_name, user_id, session_id, state_json, last_update_time)
                VALUES (?, ?, ?, ?, ?)
                """,
                (app_name, user_id, sid, json.dumps(init_state), now),
            )

        return Session(
            id=sid,
            app_name=app_name,
            user_id=user_id,
            state=init_state,
            events=[],
            last_update_time=now,
        )

    async def get_session(
        self,
        *,
        app_name: str,
        user_id: str,
        session_id: str,
        config: GetSessionConfig | None = None,
    ) -> Session | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """
                SELECT state_json, last_update_time
                FROM sessions
                WHERE app_name = ? AND user_id = ? AND session_id = ?
                """,
                (app_name, user_id, session_id),
            ).fetchone()
            if row is None:
                return None

            query = (
                "SELECT event_json FROM events "
                "WHERE app_name = ? AND user_id = ? AND session_id = ?"
            )
            params: list[Any] = [app_name, user_id, session_id]
            if config and config.after_timestamp is not None:
                query += " AND timestamp >= ?"
                params.append(config.after_timestamp)
            query += " ORDER BY seq ASC"
            event_rows = conn.execute(query, params).fetchall()

        events = [Event.model_validate_json(r["event_json"]) for r in event_rows]
        if config and config.num_recent_events is not None:
            if config.num_recent_events == 0:
                events = []
            else:
                events = events[-config.num_recent_events :]

        return Session(
            id=session_id,
            app_name=app_name,
            user_id=user_id,
            state=json.loads(row["state_json"]),
            events=events,
            last_update_time=float(row["last_update_time"]),
        )

    async def list_sessions(
        self, *, app_name: str, user_id: str | None = None
    ) -> ListSessionsResponse:
        with self._lock, self._connect() as conn:
            if user_id is not None:
                rows = conn.execute(
                    """
                    SELECT app_name, user_id, session_id, last_update_time
                    FROM sessions
                    WHERE app_name = ? AND user_id = ?
                    ORDER BY last_update_time ASC
                    """,
                    (app_name, user_id),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT app_name, user_id, session_id, last_update_time
                    FROM sessions
                    WHERE app_name = ?
                    ORDER BY last_update_time ASC
                    """,
                    (app_name,),
                ).fetchall()

        sessions = [
            Session(
                id=r["session_id"],
                app_name=r["app_name"],
                user_id=r["user_id"],
                state={},
                events=[],
                last_update_time=float(r["last_update_time"]),
            )
            for r in rows
        ]
        return ListSessionsResponse(sessions=sessions)

    async def delete_session(
        self, *, app_name: str, user_id: str, session_id: str
    ) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                DELETE FROM sessions
                WHERE app_name = ? AND user_id = ? AND session_id = ?
                """,
                (app_name, user_id, session_id),
            )

    async def append_event(self, session: Session, event: Event) -> Event:
        if event.partial:
            return event
        processed = await super().append_event(session, event)
        now = float(getattr(processed, "timestamp", 0.0) or time.time())
        session.last_update_time = now

        with self._lock, self._connect() as conn:
            conn.execute(
                """
                UPDATE sessions
                SET state_json = ?, last_update_time = ?
                WHERE app_name = ? AND user_id = ? AND session_id = ?
                """,
                (
                    json.dumps(session.state),
                    now,
                    session.app_name,
                    session.user_id,
                    session.id,
                ),
            )
            conn.execute(
                """
                INSERT INTO events (app_name, user_id, session_id, timestamp, event_json)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    session.app_name,
                    session.user_id,
                    session.id,
                    now,
                    processed.model_dump_json(),
                ),
            )
        return processed

    def count_events(self, *, app_name: str, user_id: str, session_id: str) -> int:
        """Return total stored events for a session."""
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """
                SELECT COUNT(*) AS cnt FROM events
                WHERE app_name = ? AND user_id = ? AND session_id = ?
                """,
                (app_name, user_id, session_id),
            ).fetchone()
            return int(row["cnt"]) if row else 0
