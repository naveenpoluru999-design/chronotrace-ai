import argparse
import json
import sys
from pathlib import Path

from chronotrace.core import ChronoTraceKernel
from chronotrace.diff import diff_branches
from chronotrace.store import SQLiteStore


def _load_kernel(db_path: str, key: str | None) -> tuple[ChronoTraceKernel, SQLiteStore]:
    if not Path(db_path).exists():
        raise FileNotFoundError(f"Trace database not found: {db_path}")
    store = SQLiteStore(db_path)
    return ChronoTraceKernel(store=store, key=key), store


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="chronotrace", description="ChronoTrace offline trace debugger CLI")
    parser.add_argument("--db", default="chronotrace.db", help="Path to SQLite trace database")
    parser.add_argument("--key", default=None, help="Optional HMAC key (defaults to CHRONOTRACE_KEY env var)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_inspect = sub.add_parser("inspect", help="Inspect branches and events in a trace database")
    p_inspect.add_argument("--branch", default=None, help="Filter to a single branch")

    p_verify = sub.add_parser("verify", help="Verify cryptographic hash chain integrity")
    p_verify.add_argument("--branch", default=None, help="Verify a single branch (default: all branches)")

    p_diff = sub.add_parser("diff", help="Compare two branches step-by-step")
    p_diff.add_argument("branch_a", help="Baseline branch name")
    p_diff.add_argument("branch_b", help="Target branch name")

    args = parser.parse_args(argv)
    try:
        kernel, store = _load_kernel(args.db, args.key)
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    if args.cmd == "inspect":
        reports = store.load_replay_reports()
        branches = [args.branch] if args.branch else list(kernel.branches.keys())
        for b in branches:
            if b not in kernel.branches:
                print(f"Unknown branch: {b}", file=sys.stderr)
                return 2
            evs = kernel.branches[b]
            rep = reports.get(b)
            lineage = f" (forked from {rep['source_branch']}@{rep['fork_seq']}, reused={rep['reused']}, reexecuted={rep['reexecuted']})" if rep else ""
            print(f"Branch: {b} | steps={len(evs)} | verified={kernel.verify_integrity(b)}{lineage}")
            for ev in evs:
                print(f"  #{ev.seq} {ev.agent} -> {ev.action} [{ev.status}] hash={ev.state_hash} ({ev.latency_ms:.2f}ms)")
        return 0

    if args.cmd == "verify":
        branches = [args.branch] if args.branch else list(kernel.branches.keys())
        all_ok = True
        for b in branches:
            if b not in kernel.branches:
                print(f"Unknown branch: {b}", file=sys.stderr)
                return 2
            ok = kernel.verify_integrity(b)
            all_ok = all_ok and ok
            print(f"{b}: {'VERIFIED' if ok else 'TAMPER_DETECTED'}")
        return 0 if all_ok else 1

    if args.cmd == "diff":
        try:
            res = diff_branches(kernel, args.branch_a, args.branch_b)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        print(json.dumps(res, indent=2))
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
