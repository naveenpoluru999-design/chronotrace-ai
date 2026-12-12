from chronotrace import ChronoTraceKernel, SQLiteStore


def test_sqlite_persistence_survives_restart(tmp_path):
    db_file = tmp_path / "persist.db"
    k1 = ChronoTraceKernel(store=SQLiteStore(db_file))
    k1.register_step("double", lambda s, i: {
        "state": {"x": s["x"] * 2}, "output": {"y": s["x"] * 2}, "status": "OK", "latency_ms": 1.0
    })
    k1.record("main", "agent", "init", "OK", 1.0, {}, {"x": 3}, {"x": 3})
    k1.record("main", "agent", "double", "OK", 1.0, {}, {"y": 6}, {"x": 6})
    k1.fork_and_replay("main", 1, "patched-branch", {"x": 10})

    # Simulate fresh kernel instance after server restart
    k2 = ChronoTraceKernel(store=SQLiteStore(db_file))
    assert "patched-branch" in k2.branches
    assert k2.branches["patched-branch"][-1].state_snapshot["x"] == 20
    assert k2.verify_integrity("main") is True
    assert k2.verify_integrity("patched-branch") is True


def test_export_and_import_trace_json(tmp_path):
    k1 = ChronoTraceKernel(store=SQLiteStore(tmp_path / "src.db"))
    k1.record("main", "agent", "step1", "OK", 2.5, {"a": 1}, {"b": 2}, {"count": 1})
    export_file = tmp_path / "trace.json"
    export_file.write_text(k1.export_trace("main"), encoding="utf-8")

    k2 = ChronoTraceKernel(store=SQLiteStore(tmp_path / "dst.db"))
    imported = k2.import_trace(export_file)
    assert imported == "main"
    assert len(k2.branches["main"]) == 1
    assert k2.verify_integrity("main") is True
