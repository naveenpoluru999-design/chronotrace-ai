import copy
import hashlib
import json
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional


@dataclass
class TraceEvent:
    seq: int
    branch: str
    parent_seq: Optional[int]
    timestamp: str
    agent: str
    action: str
    status: str  # OK | WARN | FAILED | HEALED
    latency_ms: float
    input_payload: Dict[str, Any]
    output_payload: Dict[str, Any]
    state_snapshot: Dict[str, Any]
    state_hash: str
    diagnostic: str = ""


class ChronoTraceKernel:
    """
    Deterministic event-sourced execution kernel with SHA-256 cryptographic
    state hashing, causal lineage tracking, time-travel inspection, and
    branched timeline replay.
    """

    def __init__(self):
        self.branches: Dict[str, List[TraceEvent]] = {"main": []}
        self.executors: Dict[str, Callable[[Dict[str, Any], Dict[str, Any]], Dict[str, Any]]] = {}

    def register_step(self, action: str, fn: Callable[[Dict[str, Any], Dict[str, Any]], Dict[str, Any]]) -> None:
        self.executors[action] = fn

    @staticmethod
    def _compute_hash(prev_hash: str, state: Dict[str, Any], action: str, output: Dict[str, Any]) -> str:
        canonical = json.dumps(
            {"prev": prev_hash, "state": state, "action": action, "output": output},
            sort_keys=True,
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]

    def record(
        self,
        branch: str,
        agent: str,
        action: str,
        status: str,
        latency_ms: float,
        input_payload: Dict[str, Any],
        output_payload: Dict[str, Any],
        new_state: Dict[str, Any],
        diagnostic: str = "",
        parent_seq: Optional[int] = None,
    ) -> TraceEvent:
        timeline = self.branches.setdefault(branch, [])
        seq = len(timeline) + 1
        prev_hash = timeline[-1].state_hash if timeline else "0000000000000000"
        snapshot = copy.deepcopy(new_state)
        state_hash = self._compute_hash(prev_hash, snapshot, action, output_payload)

        event = TraceEvent(
            seq=seq,
            branch=branch,
            parent_seq=parent_seq if parent_seq is not None else (seq - 1 if seq > 1 else None),
            timestamp=datetime.now(timezone.utc).strftime("%H:%M:%S.%f")[:-3] + " UTC",
            agent=agent,
            action=action,
            status=status,
            latency_ms=round(latency_ms, 2),
            input_payload=copy.deepcopy(input_payload),
            output_payload=copy.deepcopy(output_payload),
            state_snapshot=snapshot,
            state_hash=state_hash,
            diagnostic=diagnostic,
        )
        timeline.append(event)
        return event

    def verify_integrity(self, branch: str = "main") -> bool:
        timeline = self.branches.get(branch, [])
        prev_hash = "0000000000000000"
        for ev in timeline:
            expected = self._compute_hash(prev_hash, ev.state_snapshot, ev.action, ev.output_payload)
            if expected != ev.state_hash:
                return False
            prev_hash = ev.state_hash
        return True

    def fork_and_replay(
        self,
        source_branch: str,
        rewind_to_seq: int,
        new_branch: str,
        state_patch: Dict[str, Any],
    ) -> List[TraceEvent]:
        """
        Rewinds execution to `rewind_to_seq` on `source_branch`, clones the
        cryptographic prefix into `new_branch`, applies `state_patch`, and
        deterministically replays all downstream steps.
        """
        source_events = self.branches.get(source_branch)
        if not source_events or rewind_to_seq < 1 or rewind_to_seq > len(source_events):
            raise ValueError(f"Invalid rewind sequence {rewind_to_seq} on branch '{source_branch}'")

        prefix = copy.deepcopy(source_events[:rewind_to_seq])
        for ev in prefix:
            ev.branch = new_branch
        self.branches[new_branch] = prefix

        current_state = copy.deepcopy(prefix[-1].state_snapshot)
        current_state.update(state_patch)

        for old_ev in source_events[rewind_to_seq:]:
            executor = self.executors.get(old_ev.action)
            if executor is None:
                continue
            result = executor(current_state, old_ev.input_payload)
            current_state = result["state"]
            self.record(
                branch=new_branch,
                agent=old_ev.agent,
                action=old_ev.action,
                status=result["status"],
                latency_ms=result["latency_ms"],
                input_payload=old_ev.input_payload,
                output_payload=result["output"],
                new_state=current_state,
                diagnostic=result.get("diagnostic", ""),
            )

        return self.branches[new_branch]

    def export_state(self) -> Dict[str, Any]:
        return {
            "branches": {
                b: {
                    "integrity_verified": self.verify_integrity(b),
                    "total_steps": len(evs),
                    "failed_steps": sum(1 for e in evs if e.status == "FAILED"),
                    "total_latency_ms": round(sum(e.latency_ms for e in evs), 2),
                    "events": [asdict(e) for e in evs],
                }
                for b, evs in self.branches.items()
            }
        }
