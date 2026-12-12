# ChronoTrace AI — Deterministic Time-Travel Debugger & Causal Replay Engine

**ChronoTrace** is a lightweight Python library and FastAPI debugger UI for recording multi-step pipelines and LLM workflows in a cryptographic hash chain, rewinding to any prior step, forking a parallel timeline, patching state, and deterministically replaying only downstream steps.

## Problem Statement

Multi-step AI agents and data pipelines fail silently or diverge mid-run due to bad retrieval queries, uncalibrated inputs, or transient upstream state. Re-running an entire pipeline from scratch wastes LLM tokens and compute, while mutating logs after the fact destroys auditability. ChronoTrace records every step's inputs, outputs, latency, and state snapshot in an append-only SHA-256 / HMAC-SHA256 chain so engineers can fork at sequence `N`, patch state, and replay steps `N+1..end` without re-executing earlier steps.

## Architecture

```mermaid
flowchart LR
    Pipeline["@traced_step Functions<br/>& Tracer Context"] --> Kernel["ChronoTraceKernel<br/>SHA-256 / HMAC-SHA256 Chain"]
    Kernel --> Store["SQLiteStore<br/>chronotrace.db"]
    Kernel --> Replay["replay()<br/>Reuse 1..N · Patch · Re-run N+1..end"]
    Kernel --> Diff["diff_branches()<br/>Step & Field Diff"]
    Replay --> API["FastAPI Server<br/>/api/timeline · /api/fork · /api/diff"]
    Diff --> API
    API --> UI["Dark Debugger UI<br/>Side-by-Side Branch Diff"]
```

## Quickstart

```bash
git clone git@github.com:naveenpoluru999-design/chronotrace-ai.git
cd chronotrace-ai
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pip install -e .
pytest -v
uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000` for the interactive debugger UI or `http://127.0.0.1:8000/docs` for OpenAPI/Swagger.

## Library Usage Example

```python
from chronotrace import ChronoTraceKernel, SQLiteStore, Tracer, traced_step
from chronotrace.replay import replay

@traced_step("retrieve")
def retrieve(query: str) -> dict:
    return {"context": "" if query == "bad" else "SQLite traces are retained for 90 days."}

@traced_step("answer")
def answer(context: str) -> dict:
    if not context:
        raise ValueError("Empty context")
    return {"response": context}

kernel = ChronoTraceKernel(store=SQLiteStore("traces.db"))
with Tracer(kernel, branch="main"):
    retrieve(query="bad")
    try:
        answer(context="")
    except ValueError:
        pass

report = replay(
    kernel,
    source_branch="main",
    fork_seq=1,
    new_branch="healed",
    state_patch={"context": "SQLite traces are retained for 90 days."},
)
assert report.reused == 1 and report.reexecuted == 1
assert kernel.verify_integrity("healed") is True
```

## Benchmarks

Measured via `python scripts/benchmark.py` (1,000 sequential events, WSL Ubuntu, Python 3.14):

| Metric | Measured Value |
| :--- | :--- |
| Baseline un-instrumented step call | `0.04 µs/step` |
| In-memory `@traced_step` (SHA-256) | `53.78 µs/step` (`53.74 µs/step` overhead) |
| HMAC-SHA256 + SQLite `record()` | `300.52 µs/step` |
| SQLite database size (1,000 events) | `286,720 bytes` (`280.0 KB`) |

## Security Model and Limitations

- **Unkeyed mode (`key=None`, default):** Events are chained with plain `SHA-256`. This detects accidental corruption and naive edits, **but anyone with write access to the SQLite file or JSON export can recompute downstream hashes and forge a valid chain.**
- **Keyed HMAC mode (`CHRONOTRACE_KEY`):** Setting `CHRONOTRACE_KEY` (or passing `key=...`) signs every event with `HMAC-SHA256` and verifies hashes with `hmac.compare_digest`. Modifying historical records without the secret key fails `verify_integrity()`.
- **Truncated 64-bit digest:** `state_hash` stores the first 16 hex characters (64 bits) of SHA-256/HMAC-SHA256 for compact inspection; it is tamper-evident for operational debugging, not a replacement for full 256-bit signatures or asymmetric PKI.
- **Current limitations:**
  - Replay determinism assumes `@traced_step` functions are pure with respect to external side effects (network calls, external databases, or non-deterministic LLM temperatures without mocking/caching).
  - Step functions must be imported and registered in `STEP_REGISTRY` before calling `replay()`.
  - HMAC key rotation is not supported; changing `CHRONOTRACE_KEY` invalidates verification of traces signed with an older key.
  - Replay reports in the FastAPI server (`replay_reports`) are held in memory rather than persisted in SQLite across server restarts.

## Roadmap

- Persist `ReplayReport` metadata and branch lineage in SQLite across restarts.
- Add CLI commands (`chronotrace inspect`, `chronotrace verify`, `chronotrace diff`) for offline trace debugging.
- Support HMAC key IDs (`kid`) for non-breaking secret rotation.

## Offline CLI (`v0.4.0`)

Inspect SQLite traces, verify SHA-256 / HMAC-SHA256 integrity, and diff branches directly from the terminal:

```bash
chronotrace --db chronotrace.db inspect
chronotrace --db chronotrace.db verify
chronotrace --db chronotrace.db diff main calibrated-replay-v1
