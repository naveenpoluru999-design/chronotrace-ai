from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from chronotrace import ChronoTraceKernel
from app.workflows import register_vision_agent_workflow, run_default_failing_trace

kernel = ChronoTraceKernel()


@asynccontextmanager
async def lifespan(app: FastAPI):
    register_vision_agent_workflow(kernel)
    run_default_failing_trace(kernel)
    yield


app = FastAPI(
    title="ChronoTrace AI — Deterministic Time-Travel Debugger & Causal Replay Engine",
    description="SHA-256 event-sourced state snapshots, timeline forking, tamper verification, and deterministic multi-agent replay.",
    version="1.0.0",
    lifespan=lifespan,
)


class ForkRequest(BaseModel):
    source_branch: str = Field(default="main")
    rewind_to_seq: int = Field(default=1, ge=1)
    new_branch: str = Field(default="calibrated-replay-v1")
    state_patch: Dict[str, Any] = Field(default_factory=lambda: {"sensor_profile": "calibrated-lowlight-lut"})


@app.get("/", response_class=HTMLResponse)
def dashboard():
    return (Path(__file__).resolve().parent.parent / "static" / "index.html").read_text(encoding="utf-8")


@app.get("/api/timeline")
def get_timeline():
    return kernel.export_state()


@app.post("/api/fork")
def fork_timeline(req: ForkRequest):
    try:
        kernel.fork_and_replay(
            source_branch=req.source_branch,
            rewind_to_seq=req.rewind_to_seq,
            new_branch=req.new_branch,
            state_patch=req.state_patch,
        )
        return kernel.export_state()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/tamper-test")
def simulate_tampering():
    """Mutates historical state without updating SHA-256 chain to prove tamper detection."""
    if kernel.branches.get("main"):
        kernel.branches["main"][0].state_snapshot["TAMPERED_BY_ATTACKER"] = True
    return kernel.export_state()


@app.post("/api/reset")
def reset_timeline():
    run_default_failing_trace(kernel)
    return kernel.export_state()
