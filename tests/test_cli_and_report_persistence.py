import json
from fastapi.testclient import TestClient

from app.main import app
from chronotrace.cli import main as cli_main
from chronotrace.core import ChronoTraceKernel
from chronotrace.replay import replay
from chronotrace.store import SQLiteStore
from chronotrace.tracer import Tracer, traced_step


@traced_step("cli_step_a", agent="AgentA")
def _step_a(x: int = 1) -> dict:
    return {"x": x}


@traced_step("cli_step_b", agent="AgentB")
def _step_b(x: int = 1) -> dict:
    return {"y": x * 10}


def test_cli_inspect_verify_diff_and_tamper_exit_code(tmp_path, capsys):
    db = tmp_path / "cli_trace.db"
    store = SQLiteStore(db)
    k = ChronoTraceKernel(store=store)
    with Tracer(k, branch="main"):
        _step_a(x=2)
        _step_b(x=2)
    rep = replay(k, "main", 1, "fork-1", {"x": 5})
    store.save_replay_report({
        "new_branch": rep.new_branch,
        "source_branch": rep.source_branch,
        "fork_seq": rep.fork_seq,
        "reused": rep.reused,
        "reexecuted": rep.reexecuted,
        "failed_step": rep.failed_step,
    })

    assert cli_main(["--db", str(db), "inspect"]) == 0
    out_inspect = capsys.readouterr().out
    assert "forked from main@1, reused=1, reexecuted=1" in out_inspect

    assert cli_main(["--db", str(db), "verify"]) == 0
    assert "VERIFIED" in capsys.readouterr().out

    assert cli_main(["--db", str(db), "diff", "main", "fork-1"]) == 0
    diff_data = json.loads(capsys.readouterr().out)
    assert diff_data["differing_seqs"] == [2]

    # Tamper directly in SQLite and confirm CLI verify exits 1
    store.conn.execute("UPDATE events SET state_json = '{\"x\":999}' WHERE branch = 'main' AND seq = 1")
    store.conn.commit()
    assert cli_main(["--db", str(db), "verify", "--branch", "main"]) == 1
    assert "TAMPER_DETECTED" in capsys.readouterr().out


def test_replay_report_persists_in_sqlite_across_restart(tmp_path, monkeypatch):
    db = tmp_path / "persist_reports.db"
    monkeypatch.setenv("CHRONOTRACE_DB", str(db))
    with TestClient(app) as client:
        res = client.post("/api/fork", json={
            "source_branch": "main",
            "rewind_to_seq": 1,
            "new_branch": "persisted-fork",
            "state_patch": {"sensor_profile": "calibrated-lowlight-lut"},
        }).json()
        assert res["branches"]["persisted-fork"]["replay_report"]["reused"] == 1

    # Simulate fresh process reading from the same SQLite DB
    reloaded_store = SQLiteStore(db)
    loaded_reports = reloaded_store.load_replay_reports()
    assert loaded_reports["persisted-fork"]["reexecuted"] == 4
