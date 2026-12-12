# Changelog

## v0.4.0 — 2026-12-12
- Added zero-dependency `chronotrace` CLI (`chronotrace inspect`, `chronotrace verify`, `chronotrace diff`) for offline SQLite trace inspection, integrity verification, and branch diffing.
- Persisted `ReplayReport` metadata in a `replay_reports` SQLite table so branch lineage and replay counts survive server restarts.

## v0.3.0 — 2026-12-12
- Added optional `HMAC-SHA256` chain signing via `CHRONOTRACE_KEY` and `ChronoTraceKernel(key=...)`.
- Added 4-step traced RAG QA pipeline (`retrieve`, `answer`, `validate`, `format`) supporting local Ollama and deterministic offline mode (`CHRONOTRACE_LLM_MODE=fake`).
- Added branch diffing (`chronotrace.diff.diff_branches` and `GET /api/diff`) and upgraded the FastAPI debugger UI to use `replay()`, highlight differing steps, and display reused vs. re-executed step counts.
- Added `ruff`, `mypy`, and `pytest --cov` checks in GitHub Actions CI plus `scripts/benchmark.py`.

## v0.2.0
- Packaged `chronotrace` as an installable `src/`-layout Python library with SQLite persistence, `@traced_step` decorator, `Tracer` context manager, and selective `replay()`.
