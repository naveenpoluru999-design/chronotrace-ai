from fastapi.testclient import TestClient
from app.main import app


def test_deterministic_fork_replay_and_tamper_detection():
    with TestClient(app) as client:
        # 1. Initial main branch fails due to uncalibrated sensor profile
        init_data = client.get("/api/timeline").json()
        main_branch = init_data["branches"]["main"]
        assert main_branch["integrity_verified"] is True
        assert main_branch["failed_steps"] == 2

        # 2. Rewind to Step 1, patch sensor calibration, and deterministically replay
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

        # 3. Verify cryptographic SHA-256 chain detects historical state tampering
        tampered = client.post("/api/tamper-test").json()
        assert tampered["branches"]["main"]["integrity_verified"] is False
