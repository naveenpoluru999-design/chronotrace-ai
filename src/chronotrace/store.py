import json
import sqlite3
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Dict, List


class Store(ABC):
    @abstractmethod
    def save_event(self, row: Dict[str, Any]) -> None: ...

    @abstractmethod
    def replace_branch(self, branch: str, rows: List[Dict[str, Any]]) -> None: ...

    @abstractmethod
    def load_all(self) -> Dict[str, List[Dict[str, Any]]]: ...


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

    def save_event(self, row: Dict[str, Any]) -> None:
        self.conn.execute(
            """INSERT OR REPLACE INTO events VALUES (
                :branch, :seq, :parent_seq, :timestamp, :agent, :action,
                :status, :latency_ms, :input_json, :output_json, :state_json,
                :prev_hash, :record_hash, :diagnostic
            )""",
            row,
        )
        self.conn.commit()

    def replace_branch(self, branch: str, rows: List[Dict[str, Any]]) -> None:
        self.conn.execute("DELETE FROM events WHERE branch = ?", (branch,))
        for row in rows:
            self.save_event(row)

    def load_all(self) -> Dict[str, List[Dict[str, Any]]]:
        cur = self.conn.execute("SELECT * FROM events ORDER BY branch, seq ASC")
        grouped: Dict[str, List[Dict[str, Any]]] = {}
        for r in cur.fetchall():
            grouped.setdefault(r["branch"], []).append(dict(r))
        return grouped
