# Path: tools/laya_evidence_receipt.py | Purpose: Validate the identity and evidence references in a Laya agent handoff.
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

from tools.laya_regression_scheduler import read, sha


DIGEST = re.compile(r"[0-9a-f]{64}\Z")
REVISION = re.compile(r"[0-9a-f]{40}\Z")
MEASUREMENTS = {"proxy", "strict_ever", "strict_final", "strict_earned", "strict_held", "objective"}
LEVELS = {"diagnosis", "unit", "replay", "matched_cohort", "deployed", "live"}


def required_text(data: dict, key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{key} requires nonempty text")
    return value


def artifact(repo: Path, item: dict) -> Path:
    relative = Path(required_text(item, "path"))
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError(f"artifact path must be relative to the workspace: {relative}")
    path = (repo / relative).resolve()
    if not path.is_relative_to(repo) or not path.is_file():
        raise ValueError(f"artifact is missing or escapes the workspace: {relative}")
    digest = required_text(item, "sha256")
    if not DIGEST.fullmatch(digest) or sha(path) != digest:
        raise ValueError(f"artifact hash mismatch: {relative}")
    return path


def validate(repo: Path, receipt: dict) -> None:
    repo = repo.resolve()
    if type(receipt.get("version")) is not int or receipt["version"] != 1:
        raise ValueError("expected receipt version 1")
    for field in ("host", "runtime", "owner", "finding", "next_action"):
        required_text(receipt, field)
    outcome = required_text(receipt, "outcome")
    if outcome not in {"complete", "blocked"}:
        raise ValueError("outcome must be complete or blocked")
    if outcome == "blocked":
        required_text(receipt, "blocker")
    level = required_text(receipt, "evidence_level")
    if level not in LEVELS:
        raise ValueError("unknown evidence level")
    source = receipt["source"]
    if "revision" in source:
        rev = required_text(source, "revision")
        if not REVISION.fullmatch(rev):
            raise ValueError("source revision must be a full Git commit ID")
        result = subprocess.run(["git", "-C", str(repo), "cat-file", "-t", rev],
                                capture_output=True, text=True, check=False, timeout=10)
        if result.returncode or result.stdout.strip() != "commit":
            raise ValueError("source revision is not a commit in this repository")
        if outcome == "complete" and level == "matched_cohort":
            raise ValueError("matched cohort results need a pinned freeze and job status")
    else:
        freeze = artifact(repo, source["freeze"])
        status = artifact(repo, source["status"])
        if (freeze.name, status.name) != ("freeze.json", "job-status.json") or freeze.parent != status.parent:
            raise ValueError("freeze and status must identify the same cohort")
    checks = receipt["checks"]
    if not isinstance(checks, list) or (outcome == "complete" and not checks):
        raise ValueError("checks must list the evidence used for a complete result")
    for check in checks:
        required_text(check, "description")
        if check.get("result") not in {"passed", "failed", "observed", "blocked"}:
            raise ValueError("unknown check result")
        artifact(repo, check["artifact"])
    metrics = receipt.get("metrics", [])
    if not isinstance(metrics, list) or (outcome == "complete" and level == "matched_cohort" and not metrics):
        raise ValueError("metrics must list the measurements for a completed cohort result")
    for metric in metrics:
        required_text(metric, "name")
        required_text(metric, "predicate")
        if metric.get("measurement") not in MEASUREMENTS:
            raise ValueError("unknown milestone measurement")
        num, den = metric.get("numerator"), metric.get("denominator")
        if type(den) is not int or den < 1 or (num is not None and (type(num) is not int or not 0 <= num <= den)):
            raise ValueError("metric requires an explicit positive denominator and a valid count or null")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    args = parser.parse_args(argv)
    try:
        validate(args.repo, read(args.receipt))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError) as error:
        print(f"Invalid Laya evidence receipt: {error}", file=sys.stderr)
        return 1
    print(json.dumps({"valid": True, "receipt": str(args.receipt)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
