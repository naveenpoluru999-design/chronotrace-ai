import tempfile
import time
from pathlib import Path

from chronotrace import ChronoTraceKernel, SQLiteStore, Tracer, traced_step


def main() -> None:
    n = 1000
    sample_state = {"step": 0, "sensor_profile": "calibrated-lowlight-lut", "confidence": 0.94}
    sample_in = {"frame_id": "CAM-UK-0419", "x": 42}
    sample_out = {"ok": True, "score": 0.94}

    # 1. Baseline un-instrumented function call
    def raw_step(x: int) -> dict:
        return sample_out

    t0 = time.perf_counter()
    for i in range(n):
        raw_step(i)
    raw_us = ((time.perf_counter() - t0) * 1_000_000) / n

    # 2. In-memory @traced_step (SHA-256)
    @traced_step("bench_step", agent="BenchAgent")
    def traced_fn(x: int) -> dict:
        return sample_out

    k_mem = ChronoTraceKernel()
    t0 = time.perf_counter()
    with Tracer(k_mem, branch="bench", initial_state=sample_state):
        for i in range(n):
            traced_fn(i)
    mem_us = ((time.perf_counter() - t0) * 1_000_000) / n

    # 3. HMAC-SHA256 + SQLite persistence (1,000 events)
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "bench_1000.db"
        k_sql = ChronoTraceKernel(store=SQLiteStore(db_path), key="benchmark-hmac-key")
        t0 = time.perf_counter()
        for i in range(n):
            k_sql.record("bench", "BenchAgent", "bench_step", "OK", 0.01, sample_in, sample_out, sample_state)
        sql_us = ((time.perf_counter() - t0) * 1_000_000) / n
        db_bytes = db_path.stat().st_size

    print(f"Events recorded:              {n}")
    print(f"Baseline call:                {raw_us:.2f} us/step")
    print(f"In-memory @traced_step:       {mem_us:.2f} us/step (overhead: {mem_us - raw_us:.2f} us/step)")
    print(f"HMAC + SQLite record():       {sql_us:.2f} us/step")
    print(f"SQLite DB size (1000 events): {db_bytes:,} bytes ({db_bytes / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
