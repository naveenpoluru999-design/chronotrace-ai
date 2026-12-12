from chronotrace import ChronoTraceKernel, SQLiteStore, Tracer, traced_step

@traced_step("fetch")
def fetch(query: str) -> dict:
    return {"docs": [f"doc:{query}"], "count": 1}

@traced_step("summarize")
def summarize(docs: list[str]) -> dict:
    return {"summary": f"Summarized {len(docs)} doc(s)"}

kernel = ChronoTraceKernel(store=SQLiteStore("demo_trace.db"))
with Tracer(kernel, branch="main", agent="rag-bot"):
    data = fetch("chronotrace")
    summarize(data["docs"])
print(kernel.export_trace("main"))
