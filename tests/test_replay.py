import pytest

from chronotrace.core import ChronoTraceKernel
from chronotrace.replay import replay
from chronotrace.tracer import Tracer, traced_step

calls = {"fetch": 0, "clean": 0, "report": 0}


@traced_step("rp_fetch")
def fetch(query):
    calls["fetch"] += 1
    return {"raw": f"  {query.upper()}  "}


@traced_step("rp_clean")
def clean(raw):
    calls["clean"] += 1
    return {"text": raw.strip()}


@traced_step("rp_report")
def report(text):
    calls["report"] += 1
    return {"report": text}


def run_pipeline(kernel):
    with Tracer(kernel, branch="main"):
        raw = fetch("chronotrace")["raw"]
        text = clean(raw)["text"]
        report(text)
    for k in calls:
        calls[k] = 0


def test_prefix_reused_and_suffix_reexecuted():
    kernel = ChronoTraceKernel()
    run_pipeline(kernel)
    rep = replay(kernel, "main", 1, "fix", {"raw": "  patched  "})
    assert calls == {"fetch": 0, "clean": 1, "report": 1}
    assert (rep.reused, rep.reexecuted, rep.failed_step) == (1, 2, None)
    assert kernel.branches["fix"][-1].state_snapshot["report"] == "patched"
    assert kernel.verify_integrity("fix")


def test_replay_without_patch_is_deterministic():
    kernel = ChronoTraceKernel()
    run_pipeline(kernel)
    replay(kernel, "main", 2, "same", {})
    src, new = kernel.branches["main"], kernel.branches["same"]
    assert calls == {"fetch": 0, "clean": 0, "report": 1}
    assert [e.state_hash for e in new] == [e.state_hash for e in src]


def test_failure_during_replay_is_recorded_and_stops():
    kernel = ChronoTraceKernel()
    run_pipeline(kernel)
    rep = replay(kernel, "main", 1, "bad", {"raw": None})
    assert (rep.failed_step, rep.reexecuted) == ("rp_clean", 1)
    assert [e.status for e in kernel.branches["bad"]] == ["OK", "FAILED"]
    assert calls["report"] == 0
    assert kernel.verify_integrity("bad")


def test_invalid_fork_and_existing_branch_are_rejected():
    kernel = ChronoTraceKernel()
    run_pipeline(kernel)
    with pytest.raises(ValueError):
        replay(kernel, "main", 99, "x", {})
    replay(kernel, "main", 1, "dup", {})
    with pytest.raises(ValueError):
        replay(kernel, "main", 1, "dup", {})


def test_unregistered_step_raises_before_creating_a_branch():
    kernel = ChronoTraceKernel()
    kernel.record("main", "a", "rp_fetch", "OK", 0.0, {}, {}, {})
    kernel.record("main", "a", "ghost_step", "OK", 0.0, {}, {}, {})
    with pytest.raises(KeyError):
        replay(kernel, "main", 1, "nope", {})
    assert "nope" not in kernel.branches
