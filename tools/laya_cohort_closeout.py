# Path: tools/laya_cohort_closeout.py | Purpose: Wake the owning controller after verified local cohort closeout.
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import time

from tools.checkpoint_catalog import atomic_json
from tools.laya_regression_scheduler import TERMINAL, lock, predecessors_done, read, sha


NAME = re.compile(r"laya-[a-z0-9][a-z0-9-]*\Z")


def closeout(root: Path) -> dict | None:
    """Return a pinned summary after the same physical closure gate used by successors."""
    root = root.resolve()
    if not NAME.fullmatch(root.name):
        raise ValueError("expected a named Laya cohort")
    freeze_path, status_path = root / "freeze.json", root / "job-status.json"
    freeze_bytes, status_bytes = freeze_path.read_bytes(), status_path.read_bytes()
    freeze, status = json.loads(freeze_bytes), json.loads(status_bytes)
    spec_path = root / "regression.json"
    if (freeze.get("state") != "ready" or read(spec_path).get("name") != root.name
            or freeze.get("spec_sha256") != sha(spec_path) or status.get("name") != root.name):
        raise ValueError("cohort identity or frozen specification does not match")
    planned = read(root / "planned-jobs.json")["jobs"]
    expected = {row["id"]: row["arm"] for row in planned}
    jobs = status["jobs"]
    actual = {row["id"]: row["arm"] for row in jobs}
    if not (len(planned) == len(expected) == len(jobs) == len(actual) == freeze["planned_jobs"] > 0
            and expected == actual):
        raise ValueError("planned and recorded job identities or arms differ")
    if any(job["status"] not in TERMINAL for job in jobs):
        return None
    if all(job["status"] == "cancelled_before_start" for job in jobs):
        return None
    if not predecessors_done(root.parent, [root.name]):
        return None
    by_arm = defaultdict(Counter)
    for job in jobs:
        by_arm[job["arm"]][job["status"]] += 1
    freeze_sha = hashlib.sha256(freeze_bytes).hexdigest()
    status_sha = hashlib.sha256(status_bytes).hexdigest()
    if sha(freeze_path) != freeze_sha or sha(status_path) != status_sha:
        return None
    # Reuse a wake identity if reporting or cleanup metadata is later amended.
    event_id = hashlib.sha256(f"{root.name}\n{freeze_sha}".encode()).hexdigest()
    return {
        "id": event_id,
        "cohort": root.name,
        "registry": str(root),
        "freeze_sha256": freeze_sha,
        "status_sha256": status_sha,
        "planned": len(jobs),
        "by_arm": {arm: dict(counts) for arm, counts in sorted(by_arm.items())},
    }


def message(event: dict) -> str:
    skill = Path(__file__).resolve().parents[1] / ".agents/skills/factorio-cohort-closeout/SKILL.md"
    return (
        f"Laya cohort closeout event {event['id']}\n"
        f"{json.dumps(event, sort_keys=True)}\n\n"
        f"Use the factorio-cohort-closeout skill at {skill}. "
        "Compile and validate the per-arm result from the pinned freeze, job registry and native receipts. "
        "Separate cancelled-before-start jobs, strict newly earned versus inherited milestones, "
        "proxy progress, faults and unknown evidence. Identify the first material issue and one testable "
        "improvement or discriminating replay. Check your standing authority, host admission, freeze, "
        "dependencies and existing successor before queueing a matched improvement cohort. "
        "Use Miniship and respect the Starship hold. If already queued or blocked, record the exact "
        "successor or blocking condition. Link the validated receipt and queue disposition."
    )


def t3_send(t3: str, controller: str, event: dict) -> dict:
    result = subprocess.run(
        [t3, "thread", "send", "--json", controller, "-"],
        input=message(event), text=True, capture_output=True, check=True, timeout=30,
    )
    reply = json.loads(result.stdout)
    if not isinstance(reply, dict) or reply.get("error") or reply.get("threadId") != controller:
        raise ValueError("T3 delivery acknowledgment did not identify the configured thread")
    return reply


def check_controller(t3: str, controller: str) -> None:
    result = subprocess.run(
        [t3, "thread", "show", "--messages", "0", "--json", controller],
        text=True, capture_output=True, check=True, timeout=15,
    )
    reply = json.loads(result.stdout)
    if reply.get("error") or reply.get("thread", {}).get("threadId") != controller:
        raise ValueError("T3 preflight did not find the configured controller")


def scan(registry: Path, state_path: Path, legacy_ledger: Path, t3: str,
         controller: str, *, dry_run: bool = False) -> dict:
    with lock(state_path.with_suffix(".lock")):
        state = read(state_path)
        legacy_names = read(legacy_ledger)["notified"]
        if not isinstance(legacy_names, list) or any(not isinstance(name, str) for name in legacy_names):
            raise ValueError("invalid historical notification ledger")
        notified = set(legacy_names)
        result = {"ready": [], "sent": [], "uncertain": [], "errors": {}}
        for status in sorted(registry.glob("laya-*/job-status.json")):
            root = status.parent
            if root.name in notified or root.name in state["events"]:
                continue
            try:
                if (root.is_symlink() or status.is_symlink()
                        or status.stat().st_mtime_ns <= state["armed_at_ns"]
                        or not (root / "freeze.json").is_file()):
                    continue
                event = closeout(root)
            except (OSError, ValueError, KeyError, TypeError) as error:
                result["errors"][root.name] = str(error)
                continue
            if event is None:
                continue
            result["ready"].append(root.name)
            if dry_run:
                continue
            check_controller(t3, controller)
            entry = {"event": event, "delivery": "uncertain"}
            state["events"][root.name] = entry
            atomic_json(state_path, state)
            try:
                entry["acknowledgment"] = t3_send(t3, controller, event)
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                # A timeout or crash can follow acceptance. Preserve the stable event for reconciliation.
                entry["error"] = type(error).__name__
                result["uncertain"].append(root.name)
            else:
                entry["delivery"] = "sent"
                result["sent"].append(root.name)
            atomic_json(state_path, state)
        return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("arm", "scan", "inspect"))
    parser.add_argument("--registry", required=True, type=Path)
    parser.add_argument("--state", type=Path)
    parser.add_argument("--legacy-ledger", type=Path)
    parser.add_argument("--controller")
    parser.add_argument("--t3", default="t3")
    parser.add_argument("--cohort")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    if args.action == "inspect":
        if not args.cohort or not NAME.fullmatch(args.cohort):
            parser.error("inspect requires a named --cohort")
        event = closeout(args.registry / args.cohort)
        print(json.dumps(event))
        return 0 if event else 1
    if args.state is None:
        parser.error("--state is required")
    if args.action == "arm":
        with lock(args.state.with_suffix(".lock")):
            if not args.state.exists():
                atomic_json(args.state, {"armed_at_ns": time.time_ns(), "events": {}})
        return 0
    if not args.legacy_ledger or not args.controller:
        parser.error("scan requires --legacy-ledger and --controller")
    result = scan(args.registry, args.state, args.legacy_ledger, args.t3, args.controller,
                  dry_run=args.dry_run)
    if args.dry_run or any(result.values()):
        print(json.dumps(result, sort_keys=True))
    return 1 if result["errors"] or result["uncertain"] else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(f"Closeout hook failed: {error}", file=sys.stderr)
        raise SystemExit(2)
