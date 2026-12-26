# Path: tools/laya_cohort_closeout.py | Purpose: Ping the initiating agent after verified local cohort closeout.
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from contextlib import contextmanager
import fcntl
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

from tools.checkpoint_catalog import atomic_json
from tools.laya_cohort_owner import COHORT_NAME as NAME, LINK, normalize_owner


# Keep idle timer activations independent of the training runtime.
@contextmanager
def lock(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        yield


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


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
    from tools.laya_regression_scheduler import TERMINAL, predecessors_done, _never_started
    if any(job["status"] not in TERMINAL for job in jobs):
        return None
    if all(_never_started(job) for job in jobs):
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
    return (
        f"Laya cohort {event['cohort']} finished. All {event['planned']} planned jobs "
        f"are terminal and cleanup is verified.\nEvent {event['id']}"
    )


def t3_send(t3: str, thread: str, event: dict) -> dict:
    if normalize_owner("t3:" + thread) != "t3:" + thread:
        raise ValueError("invalid thread ID")
    result = subprocess.run(
        [t3, "thread", "send", "--json", thread, "-"],
        input=message(event), text=True, capture_output=True, check=True, timeout=30,
    )
    reply = json.loads(result.stdout)
    if not isinstance(reply, dict) or reply.get("error") or reply.get("threadId") != thread:
        raise ValueError("T3 delivery acknowledgment did not identify the configured thread")
    return reply


def destination(t3: str, owner: str) -> str:
    """Only an exact, writable local T3 inbox is routable, even for provider-qualified IDs."""
    ref = normalize_owner(owner)
    link = LINK.fullmatch(ref)
    provider, thread = ("t3", link[1]) if link else ref.split(":", 1)
    result = subprocess.run(
        [t3, "thread", "show", "--messages", "0", "--json", thread],
        text=True, capture_output=True, check=True, timeout=15,
    )
    reply = json.loads(result.stdout)
    record = reply.get("thread") if isinstance(reply, dict) else None
    if not isinstance(record, dict) or reply.get("error") or record.get("threadId") != thread:
        raise ValueError("owner unavailable")
    if link and record.get("link") != ref:
        raise ValueError("environment mismatch")
    if provider != "t3":
        expected = {"claude": "claudeAgent", "codex": "codex", "opencode": "opencode"}[provider]
        if record.get("providerInstanceId") != expected:
            raise ValueError("provider mismatch")
    if (record.get("archived") or record.get("readOnly") or record.get("relationshipToParent") == "subagent"
            or record.get("pendingRequestCount") or record.get("pendingQuestionRequestIds")
            or record.get("status") == "waiting"):
        raise ValueError("owner cannot currently receive a notification")
    return thread


def register(registry, state_path, name, owner):
    """Bind an existing freeze without editing it, including while a cohort is live."""
    if not NAME.fullmatch(name) or (registry / name).is_symlink():
        raise ValueError("invalid cohort")
    owner = normalize_owner(owner)
    root = registry / name
    with lock(state_path.with_suffix(".lock")):
        state = read(state_path)
        if state["events"].get(name, {}).get("delivery") not in (None, "pending"):
            raise ValueError("delivery already attempted; reconcile first")
        freeze = root / "freeze.json"
        if freeze.is_symlink():
            raise ValueError("expected a local freeze")
        frozen = freeze.read_bytes()
        metadata = json.loads(frozen)
        if (metadata.get("state") != "ready"
                or read(root / "regression.json").get("name") != name
                or metadata.get("spec_sha256") != sha(root / "regression.json")):
            raise ValueError("expected a ready freeze matching this cohort")
        state.setdefault("owners", {})[name] = {"owner": owner, "freeze_sha256": hashlib.sha256(frozen).hexdigest()}
        atomic_json(state_path, state)


def reconcile(state_path, name, event_id, disposition):
    """Operator attests to an exact event lookup before unlocking an ambiguous send."""
    with lock(state_path.with_suffix(".lock")):
        state = read(state_path)
        entry = state["events"][name]
        if entry["delivery"] != "uncertain" or entry["event"]["id"] != event_id:
            raise ValueError("expected an uncertain delivery and its exact event ID")
        entry["reconciled"] = {"at": time.time(), "result": disposition}
        entry["delivery"] = "sent" if disposition == "accepted" else "pending"
        atomic_json(state_path, state)


def _owner(root, state, digest):
    override = state.get("owners", {}).get(root.name)
    if override:
        if override["freeze_sha256"] != digest:
            raise ValueError("owner registration belongs to another freeze")
        return override["owner"]
    frozen = (root / "freeze.json").read_bytes()
    if hashlib.sha256(frozen).hexdigest() != digest:
        raise ValueError("freeze changed during owner lookup")
    return json.loads(frozen).get("closeout_owner")


def _publish(path, state, errors):
    # The LAN view gets dispositions only. Keep thread identifiers, CLI replies
    # and evidence paths in the operator's private state.
    rows = {name: {"delivery": item["delivery"], "id": item["event"]["id"],
                   "reason": item.get("reason")}
            for name, item in state["events"].items() if item["delivery"] != "sent"}
    rows.update({name: {"delivery": "blocked", "reason": "check cohort evidence"} for name in errors})
    payload = {"alerts": rows}
    if not path.exists() or read(path) != payload:
        atomic_json(path, payload)


def scan(registry: Path, state_path: Path, legacy_ledger: Path, t3: str, *,
         dry_run: bool = False, dashboard_status: Path | None = None) -> dict:
    with lock(state_path.with_suffix(".lock")):
        state = read(state_path)
        legacy_names = read(legacy_ledger)["notified"]
        if not isinstance(legacy_names, list) or any(not isinstance(name, str) for name in legacy_names):
            raise ValueError("invalid historical notification ledger")
        notified = set(legacy_names)
        result = {"ready": [], "sent": [], "uncertain": [], "pending": {}, "errors": {}}
        for status in sorted(registry.glob("*/job-status.json")):
            root, name = status.parent, status.parent.name
            prior = state["events"].get(name)
            if name in notified or (prior and prior["delivery"] != "pending"):
                continue
            # An ownerless immutable freeze needs registration, not another
            # potentially multi-megabyte inspection every minute.
            if prior and not prior.get("owner") and name not in state.get("owners", {}):
                result["pending"][name] = "owner required"
                continue
            try:
                if (root.is_symlink() or status.is_symlink() or (root / "freeze.json").is_symlink()
                        or status.stat().st_mtime_ns <= state["armed_at_ns"]
                        or not (root / "freeze.json").is_file()):
                    continue
                # Only opt in non-Laya suite names via explicit frozen ownership.
                if (not name.startswith("laya-") and name not in state.get("owners", {})
                        and not read(root / "freeze.json").get("closeout_owner")):
                    continue
                # Skip large running projections. A missing or stale heartbeat
                # never proves completion; closeout still checks physical release.
                health = root / "coordinator-health.json"
                if health.is_file():
                    try:
                        beat = read(health)
                        if beat.get("state") == "running" and 0 <= time.time() - beat["wall"] < 90:
                            continue
                    except (OSError, KeyError, ValueError, TypeError, AttributeError):
                        pass  # A broken advisory heartbeat must not mask a verified closeout.
                event = closeout(root)
                if event is None:
                    continue
                if prior and prior["event"]["id"] != event["id"]:
                    raise ValueError("freeze changed after closeout")
                owner = _owner(root, state, event["freeze_sha256"])
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
                result["errors"][name] = str(error)
                continue
            result["ready"].append(name)
            entry = {"event": event, "owner": owner, "delivery": "pending"}
            try:
                if not owner:
                    raise ValueError("missing owner")
                thread = destination(t3, owner)
            except (OSError, ValueError, TypeError, subprocess.SubprocessError):
                entry["reason"] = "owner unavailable or waiting" if owner else "owner required"
                result["pending"][name] = entry["reason"]
                if not dry_run and prior != entry:
                    state["events"][name] = entry
                    atomic_json(state_path, state)
                continue
            if dry_run:
                continue
            # The preflight may take seconds. Never send a stale receipt.
            try:
                if closeout(root) != event:
                    continue
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
                result["errors"][name] = str(error)
                continue
            entry.update(delivery="uncertain", thread=thread)
            state["events"][name] = entry
            atomic_json(state_path, state)
            try:
                entry["acknowledgment"] = t3_send(t3, thread, event)
            except (OSError, ValueError, TypeError, subprocess.SubprocessError) as error:
                entry["error"] = type(error).__name__
                result["uncertain"].append(name)
            else:
                entry["delivery"] = "sent"
                result["sent"].append(name)
            atomic_json(state_path, state)
        if dashboard_status and not dry_run:
            _publish(dashboard_status, state, result["errors"])
        return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("arm", "scan", "inspect", "register", "reconcile", "check-owner"))
    parser.add_argument("--registry", required=True, type=Path)
    parser.add_argument("--state", type=Path)
    parser.add_argument("--legacy-ledger", type=Path)
    parser.add_argument("--dashboard-status", type=Path)
    parser.add_argument("--owner")
    parser.add_argument("--event-id")
    parser.add_argument("--disposition", choices=("accepted", "not-sent"))
    parser.add_argument("--t3", default="t3")
    parser.add_argument("--cohort")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    if args.dry_run and args.action != "scan":
        parser.error("--dry-run is only valid for scan")
    if args.action == "check-owner":
        print(destination(args.t3, args.owner))
        return 0
    if args.action == "inspect":
        if not args.cohort or not NAME.fullmatch(args.cohort):
            parser.error("inspect requires a named --cohort")
        event = closeout(args.registry / args.cohort)
        print(json.dumps(event))
        return 0 if event else 1
    if args.state is None:
        parser.error("--state is required")
    if args.action == "register":
        if not args.cohort or not args.owner:
            parser.error("register requires --cohort and --owner")
        register(args.registry, args.state, args.cohort, args.owner)
        return 0
    if args.action == "reconcile":
        if not args.cohort or not args.event_id or not args.disposition:
            parser.error("reconcile requires --cohort, --event-id and --disposition")
        reconcile(args.state, args.cohort, args.event_id, args.disposition)
        return 0
    if args.action == "arm":
        with lock(args.state.with_suffix(".lock")):
            if not args.state.exists():
                atomic_json(args.state, {"armed_at_ns": time.time_ns(), "events": {}})
        return 0
    if not args.legacy_ledger:
        parser.error("scan requires --legacy-ledger")
    result = scan(args.registry, args.state, args.legacy_ledger, args.t3,
                  dry_run=args.dry_run, dashboard_status=args.dashboard_status)
    if args.dry_run or result["sent"] or result["uncertain"] or result["errors"]:
        print(json.dumps(result, sort_keys=True))
    return 1 if result["errors"] or result["uncertain"] else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(f"Closeout hook failed: {error}", file=sys.stderr)
        raise SystemExit(2)
