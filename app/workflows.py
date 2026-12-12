from typing import Any

from chronotrace import ChronoTraceKernel, Tracer, traced_step


@traced_step("sensor_ingest", agent="SensorIngestAgent")
def step_sensor_ingest(
    frame_id: str, sensor_profile: str = "uncalibrated-night-hdr", ambient_lux: float = 18.0
) -> dict[str, Any]:
    return {"frame_id": frame_id, "sensor_profile": sensor_profile, "ambient_lux": ambient_lux, "frame_locked": True}


@traced_step("vision_infer", agent="VisionInferAgent")
def step_vision_infer(sensor_profile: str = "uncalibrated-night-hdr") -> dict[str, Any]:
    if sensor_profile == "uncalibrated-night-hdr":
        return {"detections": [], "mean_confidence": 0.21}
    detections = [
        {"class": "pedestrian", "conf": 0.94, "dist_m": 6.2},
        {"class": "cyclist", "conf": 0.91, "dist_m": 9.8},
    ]
    return {"detections": detections, "mean_confidence": 0.925}


@traced_step("causal_fusion", agent="CausalFusionAgent")
def step_causal_fusion(detections: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    if not detections:
        return {"occupancy_grid_valid": False, "nearest_obstacle_m": None}
    nearest = min(d["dist_m"] for d in detections)
    return {"occupancy_grid_valid": True, "nearest_obstacle_m": nearest}


@traced_step("safety_policy", agent="SafetyPolicyAgent")
def step_safety_policy(nearest_obstacle_m: float | None = None) -> dict[str, Any]:
    if nearest_obstacle_m is None:
        raise ValueError("InvariantViolation: cannot compute stopping distance from None obstacle")
    return {"safety_cleared": True, "target_speed_mps": 1.8 if nearest_obstacle_m < 8.0 else 4.5}


@traced_step("actuator_commit", agent="ActuatorCommitAgent")
def step_actuator_commit(safety_cleared: bool = False, target_speed_mps: float = 0.0) -> dict[str, Any]:
    if not safety_cleared:
        raise ValueError("ActuatorLockout: unverified safety envelope")
    return {"command_dispatched": True, "target_speed_mps": target_speed_mps}


def run_default_failing_trace(kernel: ChronoTraceKernel) -> None:
    kernel.branches = {"main": []}
    with Tracer(kernel, branch="main"):
        s1 = step_sensor_ingest(frame_id="CAM-UK-0419", sensor_profile="uncalibrated-night-hdr", ambient_lux=18.0)
        s2 = step_vision_infer(sensor_profile=s1["sensor_profile"])
        s3 = step_causal_fusion(detections=s2["detections"])
        try:
            s4 = step_safety_policy(nearest_obstacle_m=s3["nearest_obstacle_m"])
            step_actuator_commit(safety_cleared=s4["safety_cleared"], target_speed_mps=s4["target_speed_mps"])
        except ValueError:
            try:
                step_actuator_commit(safety_cleared=False)
            except ValueError:
                pass
