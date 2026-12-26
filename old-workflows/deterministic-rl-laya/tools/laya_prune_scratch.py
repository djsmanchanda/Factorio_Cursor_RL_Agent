#!/usr/bin/env python3
# Path: tools/laya_prune_scratch.py | Purpose: Safely prune zero-diagnostic-value scratch files from completed, inactive Laya cohorts.

"""Prune verified zero-diagnostic-value scratch files from terminal Laya cohorts.

Preserves 100% of diagnostic evidence used by audit agents and tools:
- evidence/* (decision-states.jsonl, clean-decisions.jsonl, latest-status.json, ...)
- logs/*, server/logs/*, server/factorio-current.log
- server/script-output/operation-invocations-*
- job-status.json, freeze.json, regression.json, planned-jobs.json, manifest.json, initial-state.json
- arms/*/code/*

Targets only verified zero-diagnostic-value scratch artifacts inside strictly
terminal, inactive cohorts:
- Default: server/script-output/laya_saved_world/* and server/saves/_autosave*.zip
- Optional (--include-world-copies): per-world baseline.zip, server/saves/mod_playground.zip,
  frozen/, and server/mods/ (already hash-recorded in manifest.json and backed by cohort inputs).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path

TERMINAL_STATUSES = frozenset({
    "completed", "failed", "timeout", "cancelled", "cancelled_before_start",
    "infrastructure_failure", "incompatible",
})


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def is_cohort_safely_terminal(cohort: Path, *, now: float | None = None, min_age_seconds: float = 3600.0) -> tuple[bool, str]:
    """Return (True, 'terminal') only when a cohort has zero active/queued/reserved work."""
    now = time.time() if now is None else now
    if cohort.name.startswith("_"):
        return False, "internal_dir"
    status_path = cohort / "job-status.json"
    if not status_path.is_file():
        return False, "missing_status"
    try:
        st = status_path.stat()
    except OSError:
        return False, "stat_failed"
    if now - st.st_mtime < min_age_seconds:
        return False, "recently_modified"
    health_path = cohort / "coordinator-health.json"
    if health_path.is_file():
        try:
            health = json.loads(health_path.read_text(encoding="utf-8"))
            pid = health.get("pid") if isinstance(health, dict) else None
            if isinstance(health, dict) and health.get("state") == "running" and type(pid) is int and _pid_alive(pid):
                return False, "coordinator_running"
        except (OSError, ValueError):
            return False, "unreadable_health"
    try:
        data = json.loads(status_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False, "unreadable_status"
    jobs = data if isinstance(data, list) else (data.get("jobs") if isinstance(data, dict) else None)
    if not isinstance(jobs, list) or not jobs:
        return False, "empty_or_invalid_jobs"
    for job in jobs:
        if not isinstance(job, dict):
            return False, "malformed_job"
        if job.get("admission_reserved"):
            return False, "admission_reserved"
        if job.get("status") not in TERMINAL_STATUSES:
            return False, f"non_terminal:{job.get('status')}"
    return True, "terminal"


@dataclass
class PruneStats:
    cohorts_scanned: int = 0
    cohorts_eligible: int = 0
    cohorts_skipped: dict[str, int] = field(default_factory=dict)
    files_by_bucket: dict[str, int] = field(default_factory=dict)
    bytes_by_bucket: dict[str, int] = field(default_factory=dict)

    def add(self, bucket: str, nbytes: int, nfiles: int = 1) -> None:
        self.files_by_bucket[bucket] = self.files_by_bucket.get(bucket, 0) + nfiles
        self.bytes_by_bucket[bucket] = self.bytes_by_bucket.get(bucket, 0) + nbytes


def _iter_world_roots(cohort: Path) -> list[Path]:
    """Locate disposable world directories belonging to a cohort (without walking unrelated subtrees)."""
    worlds: set[Path] = set()
    # Layout 1: arms/<arm>/code/data/laya-saved-world/<cohort>/<job>
    arms_dir = cohort / "arms"
    if arms_dir.is_dir():
        for arm in arms_dir.iterdir():
            saved = arm / "code/data/laya-saved-world"
            if not saved.is_dir():
                continue
            for sub in saved.iterdir():
                if not sub.is_dir():
                    continue
                if (sub / "server").is_dir() or (sub / "manifest.json").is_file():
                    worlds.add(sub)
                else:
                    for job_dir in sub.iterdir():
                        if job_dir.is_dir() and ((job_dir / "server").is_dir() or (job_dir / "manifest.json").is_file()):
                            worlds.add(job_dir)
    # Layout 2: direct <cohort>/worlds/<job> or <cohort>/<job>/server
    for direct in cohort.iterdir():
        if not direct.is_dir() or direct.name in ("arms", "inputs", "logs", "catalog"):
            continue
        if (direct / "server").is_dir() and (direct / "manifest.json").is_file():
            worlds.add(direct)
    return sorted(worlds)


def _measure_tree(path: Path) -> tuple[int, int]:
    nfiles, nbytes = 0, 0
    for dirpath, _, filenames in os.walk(path):
        for fn in filenames:
            try:
                nbytes += (Path(dirpath) / fn).lstat().st_size
                nfiles += 1
            except OSError:
                pass
    return nfiles, nbytes


def prune_world(world: Path, *, apply: bool, include_world_copies: bool, stats: PruneStats) -> None:
    lsw = world / "server/script-output/laya_saved_world"
    if lsw.is_dir():
        nfiles, nbytes = _measure_tree(lsw)
        if nfiles or apply:
            stats.add("laya_saved_world", nbytes, nfiles)
            if apply:
                shutil.rmtree(lsw, ignore_errors=True)
    saves = world / "server/saves"
    if saves.is_dir():
        for autosave in saves.glob("_autosave*.zip"):
            try:
                sz = autosave.lstat().st_size
            except OSError:
                continue
            stats.add("autosaves", sz, 1)
            if apply:
                autosave.unlink(missing_ok=True)
    if include_world_copies:
        for fname in ("baseline.zip", "server/saves/mod_playground.zip"):
            fp = world / fname
            if fp.is_file():
                try:
                    sz = fp.lstat().st_size
                except OSError:
                    continue
                stats.add("world_saves", sz, 1)
                if apply:
                    fp.unlink(missing_ok=True)
        for dname in ("frozen", "server/mods"):
            dp = world / dname
            if dp.is_dir():
                nfiles, nbytes = _measure_tree(dp)
                if nfiles or apply:
                    stats.add("world_frozen_mods", nbytes, nfiles)
                    if apply:
                        shutil.rmtree(dp, ignore_errors=True)


def prune_registry(
    registry: Path,
    *,
    apply: bool = False,
    include_world_copies: bool = False,
    min_age_seconds: float = 3600.0,
    exclude: set[str] | None = None,
    only: set[str] | None = None,
    now: float | None = None,
) -> PruneStats:
    stats = PruneStats()
    excluded = exclude or set()
    for cohort in sorted(registry.iterdir()):
        if not cohort.is_dir():
            continue
        if only is not None and cohort.name not in only:
            continue
        stats.cohorts_scanned += 1
        if cohort.name in excluded:
            stats.cohorts_skipped["excluded"] = stats.cohorts_skipped.get("excluded", 0) + 1
            continue
        ok, reason = is_cohort_safely_terminal(cohort, now=now, min_age_seconds=min_age_seconds)
        if not ok:
            stats.cohorts_skipped[reason] = stats.cohorts_skipped.get(reason, 0) + 1
            continue
        stats.cohorts_eligible += 1
        for world in _iter_world_roots(cohort):
            prune_world(world, apply=apply, include_world_copies=include_world_copies, stats=stats)
    return stats


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--apply", action="store_true", help="Actually delete files (default is dry-run)")
    parser.add_argument("--include-world-copies", action="store_true",
                        help="Also prune baseline.zip, mod_playground.zip, frozen/, and server/mods/")
    parser.add_argument("--min-age-seconds", type=float, default=3600.0)
    parser.add_argument("--exclude", action="append", default=[])
    parser.add_argument("--only", action="append", default=[])
    args = parser.parse_args(argv)
    stats = prune_registry(
        args.registry.resolve(),
        apply=args.apply,
        include_world_copies=args.include_world_copies,
        min_age_seconds=args.min_age_seconds,
        exclude=set(args.exclude),
        only=set(args.only) if args.only else None,
    )
    print(json.dumps({
        "mode": "apply" if args.apply else "dry_run",
        "cohorts_scanned": stats.cohorts_scanned,
        "cohorts_eligible": stats.cohorts_eligible,
        "cohorts_skipped": stats.cohorts_skipped,
        "files_by_bucket": stats.files_by_bucket,
        "bytes_by_bucket": stats.bytes_by_bucket,
        "total_files": sum(stats.files_by_bucket.values()),
        "total_gb": round(sum(stats.bytes_by_bucket.values()) / (1024 ** 3), 3),
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
