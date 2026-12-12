from chronotrace.core import ChronoTraceKernel
from chronotrace.replay import replay
from chronotrace.tracer import Tracer, traced_step


@traced_step("demo_fetch")
def fetch(query):
    print("  fetch ran")
    return {"raw": f"  {query}  "}


@traced_step("demo_clean")
def clean(raw):
    print("  clean ran")
    return {"text": raw.strip().lower()}


kernel = ChronoTraceKernel()
with Tracer(kernel, branch="main"):
    clean(fetch("ChronoTrace")["raw"])
print("replaying from step 1 with a patched input:")
print(replay(kernel, "main", 1, "fixed", {"raw": "  PATCHED INPUT  "}))
print(kernel.branches["fixed"][-1].state_snapshot)
