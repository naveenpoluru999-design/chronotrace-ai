from fastapi.testclient import TestClient

from app.main import app


def test_api_diff_and_replay_report_counts():
    with TestClient(app) as client:
        client.post("/api/reset")
        fork_res = client.post("/api/fork", json={
            "source_branch": "main",
            "rewind_to_seq": 1,
            "new_branch": "diff-check-v1",
            "state_patch": {"sensor_profile": "calibrated-lowlight-lut"},
        }).json()
        branch_info = fork_res["branches"]["diff-check-v1"]
        assert branch_info["replay_report"]["reused"] == 1
        assert branch_info["replay_report"]["reexecuted"] == 4

        diff = client.get("/api/diff", params={"a": "main", "b": "diff-check-v1"}).json()
        assert diff["differing_seqs"] == [2, 3, 4, 5]
        step2 = diff["steps"][1]
        assert step2["differ"] is True
        assert "sensor_profile" in step2["state_diff"]


def test_api_diff_unknown_branch_returns_400():
    with TestClient(app) as client:
        res = client.get("/api/diff", params={"a": "main", "b": "nonexistent"})
        assert res.status_code == 400
