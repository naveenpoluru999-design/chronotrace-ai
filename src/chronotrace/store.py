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

    def save_replay_report(self, report: dict[str, Any]) -> None: ...

    def load_replay_reports(self) -> dict[str, dict[str, Any]]:
        return {}

    def clear_replay_reports(self) -> None: ...


class SQLiteStore(Store):
    def __init__(self, db_path: str | Path = "chronotrace.db"):
        self.db_path = str(db_path)
        self.conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript("""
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
            );
            CREATE TABLE IF NOT EXISTS replay_reports (
                new_branch TEXT PRIMARY KEY,
                source_branch TEXT NOT NULL,
                fork_seq INTEGER NOT NULL,
                reused INTEGER NOT NULL,
                reexecuted INTEGER NOT NULL,
                failed_step TEXT
            );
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

    def save_replay_report(self, report: dict[str, Any]) -> None:
        self.conn.execute(
            """INSERT OR REPLACE INTO replay_reports VALUES (
                :new_branch, :source_branch, :fork_seq, :reused, :reexecuted, :failed_step
            )""",
            report,
        )
        self.conn.commit()

    def load_replay_reports(self) -> dict[str, dict[str, Any]]:
        cur = self.conn.execute("SELECT * FROM replay_reports")
        return {r["new_branch"]: dict(r) for r in cur.fetchall()}

    def clear_replay_reports(self) -> None:
        self.conn.execute("DELETE FROM replay_reports")
        self.conn.commit()
