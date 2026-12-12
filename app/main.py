import os
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from app.workflows import run_default_failing_trace
from chronotrace import ChronoTraceKernel, SQLiteStore
from chronotrace.diff import diff_branches
from chronotrace.replay import replay

store = SQLiteStore(os.getenv("CHRONOTRACE_DB", "chronotrace.db"))
kernel = ChronoTraceKernel(store=store)
replay_reports: dict[str, dict[str, Any]] = store.load_replay_reports()


def _state_with_reports() -> dict[str, Any]:
    payload = kernel.export_state()
    for b, info in payload["branches"].items():
        info["replay_report"] = replay_reports.get(b)
    return payload


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global store, kernel
    env_db = os.getenv("CHRONOTRACE_DB")
    if env_db:
        if store.db_path != env_db:
            store = SQLiteStore(env_db)
            kernel = ChronoTraceKernel(store=store)
        replay_reports.clear()
        replay_reports.update(store.load_replay_reports())
    else:
        replay_reports.clear()
        store.clear_replay_reports()
        kernel.branches = {"main": []}
        store.conn.execute("DELETE FROM events")
        store.conn.commit()
    if not kernel.branches.get("main"):
        run_default_failing_trace(kernel)
    yield


app = FastAPI(title="ChronoTrace AI", version="0.4.0", lifespan=lifespan)


class ForkRequest(BaseModel):
    source_branch: str = Field(default="main")
    rewind_to_seq: int = Field(default=1, ge=1)
    new_branch: str = Field(default="calibrated-replay-v1")
    state_patch: dict[str, Any] = Field(default_factory=lambda: {"sensor_profile": "calibrated-lowlight-lut"})


@app.get("/", response_class=HTMLResponse)
def dashboard():
    return (Path(__file__).resolve().parent.parent / "static" / "index.html").read_text(encoding="utf-8")


@app.get("/api/timeline")
def get_timeline():
    return _state_with_reports()


@app.get("/api/diff")
def get_diff(a: str = Query(...), b: str = Query(...)):
    try:
        return diff_branches(kernel, a, b)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/fork")
def fork_timeline(req: ForkRequest):
    try:
        rep = replay(kernel, req.source_branch, req.rewind_to_seq, req.new_branch, req.state_patch)
        rep_dict = asdict(rep)
        replay_reports[req.new_branch] = rep_dict
        store.save_replay_report(rep_dict)
        return _state_with_reports()
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/tamper-test")
def simulate_tampering():
    if kernel.branches.get("main"):
        kernel.branches["main"][0].state_snapshot["TAMPERED_BY_ATTACKER"] = True
    return _state_with_reports()


@app.post("/api/reset")
def reset_timeline():
    replay_reports.clear()
    store.clear_replay_reports()
    kernel.branches = {"main": []}
    store.conn.execute("DELETE FROM events")
    store.conn.commit()
    run_default_failing_trace(kernel)
    return _state_with_reports()
