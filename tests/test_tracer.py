import pytest

from chronotrace import ChronoTraceKernel, SQLiteStore, Tracer, traced_step


@traced_step("inner_add")
def inner_add(x: int, y: int) -> int:
    return x + y


@traced_step("outer_compute")
def outer_compute(a: int, b: int) -> dict:
    total = inner_add(a, b)
    return {"total": total}


@traced_step("boom_step")
def boom_step(val: int) -> dict:
    raise RuntimeError(f"bad value: {val}")


def test_traced_pipeline_success_and_sqlite_persistence(tmp_path):
    db = tmp_path / "tracer.db"
    k1 = ChronoTraceKernel(store=SQLiteStore(db))
    with Tracer(k1, branch="main", agent="math-agent"):
        res = outer_compute(4, 6)
    assert res == {"total": 10}
    events = k1.branches["main"]
    assert [e.action for e in events] == ["inner_add", "outer_compute"]
    assert events[1].parent_seq == 1
    assert all(e.status == "OK" and e.latency_ms >= 0 for e in events)

    k2 = ChronoTraceKernel(store=SQLiteStore(db))
    assert len(k2.branches["main"]) == 2
    assert k2.verify_integrity("main") is True


def test_traced_step_records_failed_on_exception(tmp_path):
    k = ChronoTraceKernel(store=SQLiteStore(tmp_path / "err.db"))
    with Tracer(k, branch="main"):
        with pytest.raises(RuntimeError, match="bad value: 99"):
            boom_step(99)
    ev = k.branches["main"][0]
    assert ev.action == "boom_step"
    assert ev.status == "FAILED"
    assert "RuntimeError: bad value: 99" in ev.diagnostic
    assert k.verify_integrity("main") is True
