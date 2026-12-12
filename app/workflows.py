import copy
from typing import Any, Dict
from chronotrace import ChronoTraceKernel


def register_vision_agent_workflow(kernel: ChronoTraceKernel) -> None:
    """
    Registers a deterministic 5-stage autonomous perception & actuation pipeline:
    1. SensorIngestAgent   -> Normalises camera/LiDAR frame metadata
    2. VisionInferAgent    -> Runs quantized object detector (fails if calibration='uncalibrated')
    3. CausalFusionAgent   -> Fuses bounding boxes with spatial occupancy grid
    4. SafetyPolicyAgent   -> Verifies collision-free corridor invariants
    5. ActuatorCommitAgent -> Dispatches deterministic trajectory command
    """

    def step_sensor_ingest(state: Dict[str, Any], inp: Dict[str, Any]) -> Dict[str, Any]:
        s = copy.deepcopy(state)
        s["frame_id"] = inp["frame_id"]
        s["sensor_profile"] = inp.get("sensor_profile", "uncalibrated-night-hdr")
        s["ambient_lux"] = inp.get("ambient_lux", 18.0)
        return {
            "status": "OK",
            "latency_ms": 6.4,
            "output": {"frame_locked": True, "frame_id": s["frame_id"]},
            "state": s,
            "diagnostic": "Frame buffer ingested into shared ring memory.",
        }

    def step_vision_infer(state: Dict[str, Any], inp: Dict[str, Any]) -> Dict[str, Any]:
        s = copy.deepcopy(state)
        if s.get("sensor_profile") == "uncalibrated-night-hdr":
            s["detections"] = []
            s["mean_confidence"] = 0.21
            return {
                "status": "WARN",
                "latency_ms": 44.8,
                "output": {"detections": 0, "mean_confidence": 0.21},
                "state": s,
                "diagnostic": "Silent degradation: uncalibrated night HDR gamma dropped detector confidence below threshold (0.21).",
            }
        s["detections"] = [
            {"class": "pedestrian", "conf": 0.94, "dist_m": 6.2},
            {"class": "cyclist", "conf": 0.91, "dist_m": 9.8},
        ]
        s["mean_confidence"] = 0.925
        return {
            "status": "HEALED",
            "latency_ms": 18.3,
            "output": {"detections": 2, "mean_confidence": 0.925},
            "state": s,
            "diagnostic": "Calibrated low-light LUT applied; detector recovered 0.925 mean confidence.",
        }

    def step_causal_fusion(state: Dict[str, Any], inp: Dict[str, Any]) -> Dict[str, Any]:
        s = copy.deepcopy(state)
        if not s.get("detections"):
            s["occupancy_grid_valid"] = False
            s["nearest_obstacle_m"] = None
            return {
                "status": "WARN",
                "latency_ms": 12.1,
                "output": {"occupancy_grid_valid": False},
                "state": s,
                "diagnostic": "Upstream empty detection list produced blind occupancy grid (nearest_obstacle_m=None).",
            }
        nearest = min(d["dist_m"] for d in s["detections"])
        s["occupancy_grid_valid"] = True
        s["nearest_obstacle_m"] = nearest
        return {
            "status": "HEALED",
            "latency_ms": 9.5,
            "output": {"occupancy_grid_valid": True, "nearest_obstacle_m": nearest},
            "state": s,
            "diagnostic": f"3D occupancy grid fused cleanly; nearest obstacle locked at {nearest}m.",
        }

    def step_safety_policy(state: Dict[str, Any], inp: Dict[str, Any]) -> Dict[str, Any]:
        s = copy.deepcopy(state)
        dist = s.get("nearest_obstacle_m")
        if dist is None:
            s["safety_cleared"] = False
            return {
                "status": "FAILED",
                "latency_ms": 31.0,
                "output": {"error": "InvariantViolation: cannot compute stopping distance from None obstacle"},
                "state": s,
                "diagnostic": "Causal root cause: Step 2 sensor profile caused blind occupancy grid in Step 3.",
            }
        s["safety_cleared"] = True
        s["target_speed_mps"] = 1.8 if dist < 8.0 else 4.5
        return {
            "status": "HEALED",
            "latency_ms": 7.2,
            "output": {"safety_cleared": True, "target_speed_mps": s["target_speed_mps"]},
            "state": s,
            "diagnostic": f"Safety envelope verified; adaptive speed capped at {s['target_speed_mps']} m/s.",
        }

    def step_actuator_commit(state: Dict[str, Any], inp: Dict[str, Any]) -> Dict[str, Any]:
        s = copy.deepcopy(state)
        if not s.get("safety_cleared"):
            s["command_dispatched"] = False
            return {
                "status": "FAILED",
                "latency_ms": 2.4,
                "output": {"error": "ActuatorLockout: unverified safety envelope"},
                "state": s,
                "diagnostic": "Fail-safe triggered: hardware actuation blocked due to upstream invariant violation.",
            }
        s["command_dispatched"] = True
        return {
            "status": "HEALED",
            "latency_ms": 4.9,
            "output": {"command_dispatched": True, "target_speed_mps": s["target_speed_mps"]},
            "state": s,
            "diagnostic": "Deterministic trajectory command committed with verified SHA-256 lineage.",
        }

    kernel.register_step("sensor_ingest", step_sensor_ingest)
    kernel.register_step("vision_infer", step_vision_infer)
    kernel.register_step("causal_fusion", step_causal_fusion)
    kernel.register_step("safety_policy", step_safety_policy)
    kernel.register_step("actuator_commit", step_actuator_commit)


def run_default_failing_trace(kernel: ChronoTraceKernel) -> None:
    kernel.branches = {"main": []}
    plan = [
        ("SensorIngestAgent", "sensor_ingest", {"frame_id": "CAM-UK-0419", "sensor_profile": "uncalibrated-night-hdr", "ambient_lux": 18.0}),
        ("VisionInferAgent", "vision_infer", {}),
        ("CausalFusionAgent", "causal_fusion", {}),
        ("SafetyPolicyAgent", "safety_policy", {}),
        ("ActuatorCommitAgent", "actuator_commit", {}),
    ]
    state: Dict[str, Any] = {}
    for agent, action, payload in plan:
        res = kernel.executors[action](state, payload)
        state = res["state"]
        kernel.record(
            branch="main",
            agent=agent,
            action=action,
            status=res["status"],
            latency_ms=res["latency_ms"],
            input_payload=payload,
            output_payload=res["output"],
            new_state=state,
            diagnostic=res["diagnostic"],
        )
