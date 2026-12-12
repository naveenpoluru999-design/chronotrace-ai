from typing import Any, Dict, List
from chronotrace.core import ChronoTraceKernel


def _diff_dicts(d1: Dict[str, Any], d2: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    changed: Dict[str, Dict[str, Any]] = {}
    for k in sorted(set(d1) | set(d2)):
        if d1.get(k) != d2.get(k):
            changed[k] = {"a": d1.get(k), "b": d2.get(k)}
    return changed


def diff_branches(kernel: ChronoTraceKernel, branch_a: str, branch_b: str) -> Dict[str, Any]:
    if branch_a not in kernel.branches:
        raise ValueError(f"Unknown branch '{branch_a}'")
    if branch_b not in kernel.branches:
        raise ValueError(f"Unknown branch '{branch_b}'")
    evs_a = kernel.branches[branch_a]
    evs_b = kernel.branches[branch_b]
    steps: List[Dict[str, Any]] = []
    for idx in range(max(len(evs_a), len(evs_b))):
        a = evs_a[idx] if idx < len(evs_a) else None
        b = evs_b[idx] if idx < len(evs_b) else None
        seq = idx + 1
        if a is None or b is None:
            steps.append({"seq": seq, "action": (b or a).action, "differ": True,
                          "changed_fields": ["missing_step"], "state_diff": {}})
            continue
        changed_fields: List[str] = []
        for field in ("action", "status", "output_payload", "state_snapshot", "state_hash", "diagnostic"):
            if getattr(a, field) != getattr(b, field):
                changed_fields.append(field)
        steps.append({
            "seq": seq,
            "action": b.action,
            "differ": bool(changed_fields),
            "changed_fields": changed_fields,
            "status_a": a.status,
            "status_b": b.status,
            "state_diff": _diff_dicts(a.state_snapshot, b.state_snapshot),
        })
    return {
        "branch_a": branch_a,
        "branch_b": branch_b,
        "differing_seqs": [s["seq"] for s in steps if s["differ"]],
        "steps": steps,
    }
