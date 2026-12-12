import json
import os
import re
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional
from chronotrace import ChronoTraceKernel, Tracer, traced_step

DOCS_DIR = Path(__file__).resolve().parent.parent / "data" / "docs"


def _estimate_tokens(text: str) -> int:
    return max(1, len(text.split()))


def _call_llm(prompt: str, context: str) -> str:
    mode = os.getenv("CHRONOTRACE_LLM_MODE", "fake").lower()
    if mode == "ollama":
        url = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434/api/generate")
        model = os.getenv("OLLAMA_MODEL", "llama3.2")
        body = json.dumps({"model": model, "prompt": prompt, "stream": False}).encode("utf-8")
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8")).get("response", "").strip()
    if not context.strip():
        return "ChronoTrace stores traces in PostgreSQL for 7 days by default."
    for line in context.splitlines():
        if ":" not in line and line.strip():
            return line.strip()
    return context.strip().splitlines()[0]


@traced_step("retrieve", agent="RetrieverAgent")
def retrieve(question: str, search_query: str = "", docs_dir: str = "") -> Dict[str, Any]:
    base = Path(docs_dir) if docs_dir else DOCS_DIR
    effective_query = search_query if search_query else question
    terms = {t for t in re.findall(r"[a-z0-9]+", effective_query.lower()) if len(t) > 2}
    hits: List[str] = []
    matched_files: List[str] = []
    for path in sorted(base.glob("*.txt")):
        text = path.read_text(encoding="utf-8")
        if terms & set(re.findall(r"[a-z0-9]+", text.lower())):
            hits.append(text.strip())
            matched_files.append(path.name)
    context = "\n\n".join(hits)
    prompt = f"query={effective_query}"
    return {
        "search_query": effective_query,
        "matched_files": matched_files,
        "context": context,
        "prompt": prompt,
        "tokens": _estimate_tokens(prompt) + _estimate_tokens(context),
    }


@traced_step("answer", agent="LLMAnswerAgent")
def answer(question: str, context: str) -> Dict[str, Any]:
    prompt = f"Answer strictly from context.\nContext:\n{context}\nQuestion: {question}"
    draft = _call_llm(prompt, context)
    return {
        "draft_answer": draft,
        "prompt": prompt,
        "tokens": _estimate_tokens(prompt) + _estimate_tokens(draft),
    }


@traced_step("validate", agent="GroundingValidatorAgent")
def validate(draft_answer: str, context: str) -> Dict[str, Any]:
    prompt = f"Verify grounding of '{draft_answer}' against context ({len(context)} chars)"
    if not context.strip():
        raise ValueError("GroundingError: retrieved context is empty; refusing ungrounded answer")
    ans_words = {w for w in re.findall(r"[a-z0-9]+", draft_answer.lower()) if len(w) > 3}
    ctx_words = set(re.findall(r"[a-z0-9]+", context.lower()))
    overlap = len(ans_words & ctx_words) / max(1, len(ans_words))
    if overlap < 0.5:
        raise ValueError(f"GroundingError: answer not grounded in retrieved context (overlap={overlap:.2f})")
    return {
        "grounded": True,
        "overlap_score": round(overlap, 2),
        "validated_answer": draft_answer,
        "prompt": prompt,
        "tokens": _estimate_tokens(prompt) + _estimate_tokens(draft_answer),
    }


@traced_step("format", agent="ResponseFormatterAgent")
def format_response(validated_answer: str = "", matched_files: Optional[List[str]] = None, grounded: bool = False) -> Dict[str, Any]:
    if not grounded or not validated_answer:
        raise ValueError("FormatBlocked: cannot format unvalidated answer")
    sources = ", ".join(matched_files or []) or "none"
    formatted = f"{validated_answer} [Sources: {sources}]"
    prompt = f"Format validated answer with sources: {sources}"
    return {
        "final_response": formatted,
        "prompt": prompt,
        "tokens": _estimate_tokens(prompt) + _estimate_tokens(formatted),
    }


def run_failing_rag_trace(kernel: ChronoTraceKernel, branch: str = "main", docs_dir: str = "") -> None:
    question = "How long are production traces stored in SQLite?"
    with Tracer(kernel, branch=branch, agent="rag-pipeline"):
        r1 = retrieve(question=question, search_query="zzznonexistentkeyword", docs_dir=docs_dir)
        r2 = answer(question=question, context=r1["context"])
        try:
            r3 = validate(draft_answer=r2["draft_answer"], context=r1["context"])
            format_response(validated_answer=r3["validated_answer"], matched_files=r1["matched_files"], grounded=True)
        except ValueError:
            try:
                format_response(validated_answer="", matched_files=r1["matched_files"], grounded=False)
            except ValueError:
                pass
