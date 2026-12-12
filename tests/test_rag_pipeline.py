import io
import json

from app.rag_pipeline import run_failing_rag_trace
from chronotrace import ChronoTraceKernel, SQLiteStore
from chronotrace.replay import replay


def test_rag_pipeline_bad_retrieval_fails_and_fork_heals(tmp_path):
    db = tmp_path / "rag.db"
    k = ChronoTraceKernel(store=SQLiteStore(db))
    run_failing_rag_trace(k, branch="main")

    main_events = k.branches["main"]
    assert [e.action for e in main_events] == ["retrieve", "answer", "validate", "format"]
    assert main_events[0].status == "OK"
    assert main_events[2].status == "FAILED"
    assert main_events[3].status == "FAILED"
    assert "GroundingError" in main_events[2].diagnostic
    for ev in main_events[:2]:
        assert "prompt" in ev.output_payload
        assert ev.output_payload["tokens"] > 0

    report = replay(k, source_branch="main", fork_seq=1, new_branch="fixed-retrieval",
                    state_patch={"context": "All production execution traces are stored in SQLite for 90 days.",
                                 "matched_files": ["retention_policy.txt"]})
    assert report.reused == 1
    assert report.reexecuted == 3
    assert report.failed_step is None
    healed = k.branches["fixed-retrieval"]
    assert [e.action for e in healed] == ["retrieve", "answer", "validate", "format"]
    assert healed[-1].status == "OK"
    assert "90 days" in healed[-1].output_payload["final_response"]
    assert k.verify_integrity("fixed-retrieval") is True


def test_rag_pipeline_ollama_mode_uses_http_endpoint(monkeypatch):
    monkeypatch.setenv("CHRONOTRACE_LLM_MODE", "ollama")
    prompts_seen = []

    def fake_urlopen(req, timeout=30):
        payload = json.loads(req.data.decode("utf-8"))
        prompts_seen.append(payload["prompt"])
        text = "Production traces are stored for 90 days." if "90 days" in payload["prompt"] else "Unknown."
        return io.BytesIO(json.dumps({"response": text}).encode("utf-8"))

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    k = ChronoTraceKernel()
    run_failing_rag_trace(k, branch="main")
    rep = replay(k, source_branch="main", fork_seq=1, new_branch="ollama-healed",
                 state_patch={"context": "All production execution traces are stored in SQLite for 90 days.",
                              "matched_files": ["retention_policy.txt"]})
    assert rep.failed_step is None
    assert any("90 days" in p for p in prompts_seen)
    assert "90 days" in k.branches["ollama-healed"][-1].output_payload["final_response"]
