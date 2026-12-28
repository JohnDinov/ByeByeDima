"""Local SQLite storage for screen-time statistics, chat messages and KV state."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Iterable, Optional

from .logging_setup import get_logger

log = get_logger("storage")

SCHEMA = """
CREATE TABLE IF NOT EXISTS kv (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS apps (
    app_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    exe TEXT NOT NULL,
    exe_path TEXT NOT NULL,
    icon_b64 TEXT,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS usage_segments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    app_id TEXT,
    started_at REAL NOT NULL,
    ended_at REAL NOT NULL,
    seconds REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_usage_started ON usage_segments(started_at);
CREATE INDEX IF NOT EXISTS idx_usage_ended ON usage_segments(ended_at);
CREATE TABLE IF NOT EXISTS launch_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    app_id TEXT NOT NULL,
    ts REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_launch_ts ON launch_events(ts);
CREATE TABLE IF NOT EXISTS chat_messages (
    id TEXT PRIMARY KEY,
    text TEXT NOT NULL,
    created_at REAL NOT NULL,
    delivered_at REAL,
    shown_at REAL,
    device_id TEXT
);
CREATE INDEX IF NOT EXISTS idx_chat_created ON chat_messages(created_at);
"""


class Database:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.conn = sqlite3.connect(str(self.path), check_same_thread=False, timeout=15.0)
        self.conn.row_factory = sqlite3.Row
        with self.lock:
            self.conn.execute("PRAGMA journal_mode=WAL")
            self.conn.execute("PRAGMA synchronous=NORMAL")
            self.conn.executescript(SCHEMA)
            self.conn.commit()

    def close(self) -> None:
        with self.lock:
            try:
                self.conn.commit()
                self.conn.close()
            except Exception:
                pass

    # -- generic helpers ----------------------------------------------------
    def execute(self, sql: str, params: Iterable[Any] = ()) -> int:
        with self.lock:
            cur = self.conn.execute(sql, tuple(params))
            self.conn.commit()
            return int(cur.lastrowid or 0)

    def executemany(self, sql: str, seq: Iterable[Iterable[Any]]) -> None:
        with self.lock:
            self.conn.executemany(sql, [tuple(p) for p in seq])
            self.conn.commit()

    def query(self, sql: str, params: Iterable[Any] = ()) -> list[sqlite3.Row]:
        with self.lock:
            return list(self.conn.execute(sql, tuple(params)).fetchall())

    def query_one(self, sql: str, params: Iterable[Any] = ()) -> Optional[sqlite3.Row]:
        with self.lock:
            return self.conn.execute(sql, tuple(params)).fetchone()

    # -- KV -----------------------------------------------------------------
    def kv_get(self, key: str, default: Any = None) -> Any:
        row = self.query_one("SELECT value FROM kv WHERE key = ?", (key,))
        if row is None:
            return default
        try:
            return json.loads(row["value"])
        except Exception:
            return default

    def kv_set(self, key: str, value: Any) -> None:
        self.execute(
            "INSERT INTO kv(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(value, ensure_ascii=False)),
        )

    # -- apps registry ------------------------------------------------------
    def upsert_app(self, app_id: str, name: str, exe: str, exe_path: str, icon_b64: Optional[str]) -> None:
        with self.lock:
            row = self.conn.execute("SELECT name, icon_b64 FROM apps WHERE app_id = ?", (app_id,)).fetchone()
            now = time.time()
            if row is None:
                self.conn.execute(
                    "INSERT INTO apps(app_id, name, exe, exe_path, icon_b64, updated_at) VALUES(?,?,?,?,?,?)",
                    (app_id, name, exe, exe_path, icon_b64, now),
                )
            else:
                new_icon = icon_b64 or row["icon_b64"]
                if row["name"] != name or row["icon_b64"] != new_icon:
                    self.conn.execute(
                        "UPDATE apps SET name = ?, exe_path = ?, icon_b64 = ?, updated_at = ? WHERE app_id = ?",
                        (name, exe_path, new_icon, now, app_id),
                    )
            self.conn.commit()

    def apps_map(self) -> dict[str, dict]:
        out: dict[str, dict] = {}
        for row in self.query("SELECT app_id, name, exe, exe_path, icon_b64 FROM apps"):
            out[row["app_id"]] = {
                "name": row["name"],
                "exe": row["exe"],
                "exe_path": row["exe_path"],
                "icon_b64": row["icon_b64"],
            }
        return out

    # -- screen time --------------------------------------------------------
    def add_usage_segment(self, kind: str, app_id: Optional[str], started_at: float, ended_at: float) -> None:
        seconds = max(0.0, float(ended_at) - float(started_at))
        if seconds <= 0.05:
            return
        self.execute(
            "INSERT INTO usage_segments(kind, app_id, started_at, ended_at, seconds) VALUES(?,?,?,?,?)",
            (kind, app_id, float(started_at), float(ended_at), seconds),
        )

    def add_launch(self, app_id: str, ts: float) -> None:
        self.execute("INSERT INTO launch_events(app_id, ts) VALUES(?, ?)", (app_id, float(ts)))

    # -- chat ---------------------------------------------------------------
    def chat_add(self, msg_id: str, text: str, created_at: float, delivered_at: Optional[float], device_id: str) -> None:
        self.execute(
            "INSERT INTO chat_messages(id, text, created_at, delivered_at, shown_at, device_id) VALUES(?,?,?,?,NULL,?)",
            (msg_id, text, float(created_at), delivered_at, device_id),
        )

    def chat_mark_shown(self, ids: list[str], ts: float) -> list[str]:
        if not ids:
            return []
        marked: list[str] = []
        with self.lock:
            for msg_id in ids:
                row = self.conn.execute("SELECT shown_at FROM chat_messages WHERE id = ?", (msg_id,)).fetchone()
                if row is not None and row["shown_at"] is None:
                    self.conn.execute("UPDATE chat_messages SET shown_at = ? WHERE id = ?", (float(ts), msg_id))
                    marked.append(msg_id)
            self.conn.commit()
        return marked

    def chat_get(self, msg_id: str) -> Optional[dict]:
        row = self.query_one("SELECT * FROM chat_messages WHERE id = ?", (msg_id,))
        return dict(row) if row is not None else None

    def chat_list(self, limit: int = 200, since: Optional[float] = None) -> list[dict]:
        limit = max(1, min(int(limit), 500))
        if since is not None:
            rows = self.query(
                "SELECT * FROM chat_messages WHERE created_at >= ? ORDER BY created_at DESC LIMIT ?",
                (float(since), limit),
            )
        else:
            rows = self.query("SELECT * FROM chat_messages ORDER BY created_at DESC LIMIT ?", (limit,))
        out = [dict(r) for r in rows]
        out.reverse()  # chronological order for the UI
        return out

    def chat_undisplayed_or_recent(self, now: float, ttl: float = 120.0) -> list[dict]:
        """Messages a display process may still need: never shown & fresh, or shown recently."""
        grace = 15.0
        rows = self.query(
            "SELECT * FROM chat_messages WHERE (shown_at IS NULL AND created_at >= ?) OR (shown_at IS NOT NULL AND shown_at + ? > ?) ORDER BY created_at ASC",
            (now - ttl - grace, float(ttl), now),
        )
        return [dict(r) for r in rows]
