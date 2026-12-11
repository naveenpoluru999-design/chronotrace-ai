# ChronoTrace AI — Deterministic Time-Travel Debugger & Causal Replay Engine

An event-sourced **Software & AI Engineering** execution kernel built with **Python, FastAPI, cryptographic SHA-256 state hashing, and Docker**. It records every multi-agent reasoning step and perception state transition in an immutable hash chain, allowing engineers to rewind crashed pipelines to any prior step, fork a parallel timeline, patch upstream configuration state, and deterministically replay downstream execution.

## Core Engineering Capabilities
- **Cryptographic Event Sourcing:** Every state transition is canonicalised and hashed (`SHA-256`) to its parent sequence (`verify_integrity()` detects any unauthorized state tampering).
- **Time-Travel Rewind & Branch Forking:** `fork_and_replay()` clones an immutable execution prefix up to sequence `N`, applies a state patch, and deterministically replays all downstream steps in an isolated branch.
- **Side-by-Side Causal War Room UI:** Compare the failing `main` timeline against the self-healed `calibrated-replay-v1` timeline in real time at `/`, or test endpoints via OpenAPI/Swagger at `/docs`.

## Run Locally (WSL / Linux / macOS)
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pytest -v
uvicorn app.main:app --reload
