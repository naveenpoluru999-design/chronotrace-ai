import sqlite3
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any


class Store(ABC):
    @abstractmethod
    def save_event(self, row: dict[str, Any]) -> None: ...

    @abstractmethod
    def replace_branch(self, branch: str, rows: list[dict[str, Any]]) -> None: ...

    @abstractmethod
    def load_all(self) -> dict[str, list[dict[str, Any]]]: ...


class SQLiteStore(Store):
    def __init__(self, db_path: str | Path = "chronotrace.db"):
        self.db_path = str(db_path)
        self.conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS events (
                branch TEXT NOT NULL,
                seq INTEGER NOT NULL,
                parent_seq INTEGER,
                timestamp TEXT NOT NULL,
                agent TEXT NOT NULL,
                action TEXT NOT NULL,
                status TEXT NOT NULL,
                latency_ms REAL NOT NULL,
                input_json TEXT NOT NULL,
                output_json TEXT NOT NULL,
                state_json TEXT NOT NULL,
                prev_hash TEXT NOT NULL,
                record_hash TEXT NOT NULL,
                diagnostic TEXT DEFAULT '',
                PRIMARY KEY (branch, seq)
            )
        """)
        self.conn.commit()

    def save_event(self, row: dict[str, Any]) -> None:
        self.conn.execute(
            """INSERT OR REPLACE INTO events VALUES (
                :branch, :seq, :parent_seq, :timestamp, :agent, :action,
                :status, :latency_ms, :input_json, :output_json, :state_json,
                :prev_hash, :record_hash, :diagnostic
            )""",
            row,
        )
        self.conn.commit()

    def replace_branch(self, branch: str, rows: list[dict[str, Any]]) -> None:
        self.conn.execute("DELETE FROM events WHERE branch = ?", (branch,))
        for row in rows:
            self.save_event(row)

    def load_all(self) -> dict[str, list[dict[str, Any]]]:
        cur = self.conn.execute("SELECT * FROM events ORDER BY branch, seq ASC")
        grouped: dict[str, list[dict[str, Any]]] = {}
        for r in cur.fetchall():
            grouped.setdefault(r["branch"], []).append(dict(r))
        return grouped
