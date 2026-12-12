from typing import Any

from chronotrace.core import ChronoTraceKernel


def _diff_dicts(d1: dict[str, Any], d2: dict[str, Any]) -> dict[str, dict[str, Any]]:
    changed: dict[str, dict[str, Any]] = {}
    for k in sorted(set(d1) | set(d2)):
        if d1.get(k) != d2.get(k):
            changed[k] = {"a": d1.get(k), "b": d2.get(k)}
    return changed


def diff_branches(kernel: ChronoTraceKernel, branch_a: str, branch_b: str) -> dict[str, Any]:
    if branch_a not in kernel.branches:
        raise ValueError(f"Unknown branch '{branch_a}'")
    if branch_b not in kernel.branches:
        raise ValueError(f"Unknown branch '{branch_b}'")
    evs_a = kernel.branches[branch_a]
    evs_b = kernel.branches[branch_b]
    steps: list[dict[str, Any]] = []
    for idx in range(max(len(evs_a), len(evs_b))):
        a = evs_a[idx] if idx < len(evs_a) else None
        b = evs_b[idx] if idx < len(evs_b) else None
        seq = idx + 1
        if a is None or b is None:
            act = b.action if b is not None else (a.action if a is not None else "unknown")
            steps.append(
                {"seq": seq, "action": act, "differ": True, "changed_fields": ["missing_step"], "state_diff": {}}
            )
            continue
        changed_fields: list[str] = []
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
