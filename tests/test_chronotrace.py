from fastapi.testclient import TestClient

from app.main import app


def test_deterministic_fork_replay_and_tamper_detection():
    with TestClient(app) as client:
        init_data = client.get("/api/timeline").json()
        main_branch = init_data["branches"]["main"]
        assert main_branch["integrity_verified"] is True
        assert main_branch["failed_steps"] == 2

        fork_data = client.post("/api/fork", json={
            "source_branch": "main",
            "rewind_to_seq": 1,
            "new_branch": "calibrated-replay-v1",
            "state_patch": {"sensor_profile": "calibrated-lowlight-lut"},
        }).json()

        healed = fork_data["branches"]["calibrated-replay-v1"]
        assert healed["integrity_verified"] is True
        assert healed["failed_steps"] == 0
        assert healed["events"][-1]["state_snapshot"]["command_dispatched"] is True

        tampered = client.post("/api/tamper-test").json()
        assert tampered["branches"]["main"]["integrity_verified"] is False


def test_invalid_rewind_sequence_returns_400():
    with TestClient(app) as client:
        bad_res = client.post("/api/fork", json={
            "source_branch": "main",
            "rewind_to_seq": 99,
            "new_branch": "invalid-branch",
            "state_patch": {},
        })
        assert bad_res.status_code == 400
