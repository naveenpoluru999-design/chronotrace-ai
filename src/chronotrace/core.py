import copy
import hashlib
import hmac
import json
import os
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
from chronotrace.store import Store


@dataclass
class TraceEvent:
    seq: int
    branch: str
    parent_seq: Optional[int]
    timestamp: str
    agent: str
    action: str
    status: str
    latency_ms: float
    input_payload: Dict[str, Any]
    output_payload: Dict[str, Any]
    state_snapshot: Dict[str, Any]
    state_hash: str
    diagnostic: str = ""


class ChronoTraceKernel:
    def __init__(self, store: Optional[Store] = None, key: Optional[str | bytes] = None):
        self.store = store
        raw_key = key if key is not None else os.getenv("CHRONOTRACE_KEY")
        if isinstance(raw_key, str):
            self.key: Optional[bytes] = raw_key.encode("utf-8") if raw_key else None
        else:
            self.key = raw_key if raw_key else None
        self.branches: Dict[str, List[TraceEvent]] = {"main": []}
        self.executors: Dict[str, Callable[[Dict[str, Any], Dict[str, Any]], Dict[str, Any]]] = {}
        if self.store:
            self._hydrate_from_store()

    def register_step(self, action: str, fn: Callable[[Dict[str, Any], Dict[str, Any]], Dict[str, Any]]) -> None:
        self.executors[action] = fn

    def _compute_hash(self, prev_hash: str, state: Dict[str, Any], action: str, output: Dict[str, Any]) -> str:
        canonical = json.dumps({"prev": prev_hash, "state": state, "action": action, "output": output}, sort_keys=True)
        payload = canonical.encode("utf-8")
        if self.key is not None:
            return hmac.new(self.key, payload, hashlib.sha256).hexdigest()[:16]
        return hashlib.sha256(payload).hexdigest()[:16]

    def _to_row(self, ev: TraceEvent, prev_hash: str) -> Dict[str, Any]:
        return {
            "branch": ev.branch, "seq": ev.seq, "parent_seq": ev.parent_seq,
            "timestamp": ev.timestamp, "agent": ev.agent, "action": ev.action,
            "status": ev.status, "latency_ms": ev.latency_ms,
            "input_json": json.dumps(ev.input_payload),
            "output_json": json.dumps(ev.output_payload),
            "state_json": json.dumps(ev.state_snapshot),
            "prev_hash": prev_hash, "record_hash": ev.state_hash,
            "diagnostic": ev.diagnostic,
        }

    def _hydrate_from_store(self) -> None:
        if not self.store:
            return
        loaded = self.store.load_all()
        if not loaded:
            return
        self.branches = {}
        for branch, rows in loaded.items():
            self.branches[branch] = [
                TraceEvent(
                    seq=r["seq"], branch=r["branch"], parent_seq=r["parent_seq"],
                    timestamp=r["timestamp"], agent=r["agent"], action=r["action"],
                    status=r["status"], latency_ms=r["latency_ms"],
                    input_payload=json.loads(r["input_json"]),
                    output_payload=json.loads(r["output_json"]),
                    state_snapshot=json.loads(r["state_json"]),
                    state_hash=r["record_hash"], diagnostic=r["diagnostic"] or "",
                )
                for r in rows
            ]

    def _persist_branch(self, branch: str) -> None:
        if not self.store:
            return
        prev = "0000000000000000"
        rows = []
        for ev in self.branches.get(branch, []):
            rows.append(self._to_row(ev, prev))
            prev = ev.state_hash
        self.store.replace_branch(branch, rows)

    def record(self, branch: str, agent: str, action: str, status: str, latency_ms: float,
               input_payload: Dict[str, Any], output_payload: Dict[str, Any],
               new_state: Dict[str, Any], diagnostic: str = "", parent_seq: Optional[int] = None) -> TraceEvent:
        timeline = self.branches.setdefault(branch, [])
        seq = len(timeline) + 1
        prev_hash = timeline[-1].state_hash if timeline else "0000000000000000"
        snapshot = copy.deepcopy(new_state)
        state_hash = self._compute_hash(prev_hash, snapshot, action, output_payload)
        event = TraceEvent(
            seq=seq, branch=branch,
            parent_seq=parent_seq if parent_seq is not None else (seq - 1 if seq > 1 else None),
            timestamp=datetime.now(timezone.utc).strftime("%H:%M:%S.%f")[:-3] + " UTC",
            agent=agent, action=action, status=status, latency_ms=round(latency_ms, 2),
            input_payload=copy.deepcopy(input_payload), output_payload=copy.deepcopy(output_payload),
            state_snapshot=snapshot, state_hash=state_hash, diagnostic=diagnostic,
        )
        timeline.append(event)
        if self.store:
            self.store.save_event(self._to_row(event, prev_hash))
        return event

    def verify_integrity(self, branch: str = "main") -> bool:
        prev_hash = "0000000000000000"
        for ev in self.branches.get(branch, []):
            expected = self._compute_hash(prev_hash, ev.state_snapshot, ev.action, ev.output_payload)
            if not hmac.compare_digest(expected, ev.state_hash):
                return False
            prev_hash = ev.state_hash
        return True

    def fork_and_replay(self, source_branch: str, rewind_to_seq: int,
                        new_branch: str, state_patch: Dict[str, Any]) -> List[TraceEvent]:
        source_events = self.branches.get(source_branch)
        if not source_events or rewind_to_seq < 1 or rewind_to_seq > len(source_events):
            raise ValueError(f"Invalid rewind sequence {rewind_to_seq} on branch '{source_branch}'")
        prefix = copy.deepcopy(source_events[:rewind_to_seq])
        for ev in prefix:
            ev.branch = new_branch
        self.branches[new_branch] = prefix
        self._persist_branch(new_branch)
        current_state = copy.deepcopy(prefix[-1].state_snapshot)
        current_state.update(state_patch)
        for old_ev in source_events[rewind_to_seq:]:
            executor = self.executors.get(old_ev.action)
            if executor:
                res = executor(current_state, old_ev.input_payload)
                current_state = res["state"]
                self.record(new_branch, old_ev.agent, old_ev.action, res["status"], res["latency_ms"],
                            old_ev.input_payload, res["output"], current_state, res.get("diagnostic", ""))
        return self.branches[new_branch]

    def export_trace(self, branch: str = "main") -> str:
        if branch not in self.branches:
            raise ValueError(f"Unknown branch '{branch}'")
        return json.dumps({"branch": branch, "events": [asdict(e) for e in self.branches[branch]]}, indent=2)

    def import_trace(self, file_path: str | Path) -> str:
        payload = json.loads(Path(file_path).read_text(encoding="utf-8"))
        branch = payload["branch"]
        self.branches[branch] = [TraceEvent(**e) for e in payload["events"]]
        self._persist_branch(branch)
        return branch

    def export_state(self) -> Dict[str, Any]:
        return {
            "branches": {
                b: {
                    "integrity_verified": self.verify_integrity(b), "total_steps": len(evs),
                    "failed_steps": sum(1 for e in evs if e.status == "FAILED"),
                    "total_latency_ms": round(sum(e.latency_ms for e in evs), 2),
                    "events": [asdict(e) for e in evs],
                } for b, evs in self.branches.items()
            }
        }
