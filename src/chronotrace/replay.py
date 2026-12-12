"""Replay a recorded branch: reuse recorded steps before the fork, re-run steps after it."""
import copy
import inspect
import time
from dataclasses import dataclass
from typing import Any, Dict, Optional

from chronotrace.core import ChronoTraceKernel
from chronotrace.tracer import STEP_REGISTRY


@dataclass
class ReplayReport:
    source_branch: str
    new_branch: str
    fork_seq: int
    reused: int
    reexecuted: int
    failed_step: Optional[str] = None


def _resolve_kwargs(fn, recorded: Dict[str, Any], state: Dict[str, Any]) -> Dict[str, Any]:
    """A parameter comes from the live replay state if present there, else from the recording."""
    kwargs = {k: copy.deepcopy(state[k]) if k in state else v for k, v in recorded.items()}
    if "state" in inspect.signature(fn).parameters:
        kwargs["state"] = state
    return kwargs


def replay(kernel: ChronoTraceKernel, source_branch: str, fork_seq: int,
           new_branch: str, state_patch: Optional[Dict[str, Any]] = None) -> ReplayReport:
    source = kernel.branches.get(source_branch)
    if not source or not 1 <= fork_seq <= len(source):
        raise ValueError(f"Invalid fork step {fork_seq} on branch '{source_branch}'")
    if new_branch in kernel.branches:
        raise ValueError(f"Branch '{new_branch}' already exists")
    later = source[fork_seq:]
    missing = sorted({e.action for e in later if e.action not in STEP_REGISTRY})
    if missing:
        raise KeyError(f"Steps not registered (import their module first): {missing}")

    prefix = copy.deepcopy(source[:fork_seq])
    for ev in prefix:
        ev.branch = new_branch
    kernel.branches[new_branch] = prefix
    kernel._persist_branch(new_branch)

    state = copy.deepcopy(prefix[-1].state_snapshot)
    state.pop("last_error", None)
    state.update(state_patch or {})
    reexecuted, failed = 0, None
    for old in later:
        fn = STEP_REGISTRY[old.action]
        kwargs = _resolve_kwargs(fn, old.input_payload, state)
        used = {k: v for k, v in kwargs.items() if k != "state"}
        t0 = time.perf_counter()
        reexecuted += 1
        try:
            out = fn(**kwargs)
        except Exception as exc:
            state["last_error"] = f"{type(exc).__name__}: {exc}"
            kernel.record(new_branch, old.agent, old.action, "FAILED",
                          (time.perf_counter() - t0) * 1000, used, {"error": str(exc)},
                          state, diagnostic=state["last_error"])
            failed = old.action
            break
        if isinstance(out, dict):
            state.update(out)
        state["last_step"] = old.action
        payload = out if isinstance(out, dict) else {"result": out}
        kernel.record(new_branch, old.agent, old.action, "OK",
                      (time.perf_counter() - t0) * 1000, used, payload, state)
    return ReplayReport(source_branch, new_branch, fork_seq, fork_seq, reexecuted, failed)
