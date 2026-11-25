# Path: tests/test_laya_prune_scratch.py | Purpose: Protect retention-safe scratch pruning and decision-states distribution deduplication.

from __future__ import annotations

import json
import os
import time
from pathlib import Path

from tools import laya_prune_scratch as pruner
from tools import laya_regression_scheduler as scheduler


def _make_world(world: Path) -> None:
    for rel in (
        "evidence/decision-states.jsonl",
        "evidence/clean-decisions.jsonl",
        "evidence/latest-status.json",
        "logs/laya-runner.log",
        "server/logs/factorio-console.log",
        "server/factorio-current.log",
        "server/script-output/operation-invocations-abc/op1.json",
        "manifest.json",
        "initial-state.json",
        "baseline.zip",
        "server/saves/mod_playground.zip",
        "server/saves/_autosave1.zip",
        "server/script-output/laya_saved_world/query-1.json",
        "frozen/scripts/manage_linux_deterministic_server.sh",
        "server/mods/factorio_cursor_rl_agent/control.lua",
    ):
        fp = world / rel
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text("payload-" + rel, encoding="utf-8")


def test_terminal_world_scratch_pruning_keeps_all_diagnostic_evidence(tmp_path: Path) -> None:
    world = tmp_path / "world"
    _make_world(world)
    scheduler._prune_terminal_world_scratch(world)

    # All diagnostic artifacts stay intact.
    for kept in (
        "evidence/decision-states.jsonl",
        "evidence/clean-decisions.jsonl",
        "evidence/latest-status.json",
        "logs/laya-runner.log",
        "server/logs/factorio-console.log",
        "server/factorio-current.log",
        "server/script-output/operation-invocations-abc/op1.json",
        "manifest.json",
        "initial-state.json",
    ):
        assert (world / kept).is_file(), f"must preserve {kept}"

    # Disposable runtime copies and scratch leaks are removed.
    for removed in (
        "baseline.zip",
        "server/saves/mod_playground.zip",
        "server/saves/_autosave1.zip",
        "server/script-output/laya_saved_world",
        "frozen",
        "server/mods",
    ):
        assert not (world / removed).exists(), f"should prune {removed}"


def test_prune_registry_skips_active_reserved_and_recent_cohorts(tmp_path: Path) -> None:
    reg = tmp_path / "registry"
    old = time.time() - 7200

    # Active cohort (running job) must never be touched.
    active = reg / "cohort-active"
    _make_world(active / "arms/base/code/data/laya-saved-world/cohort-active/j1")
    active_js = active / "job-status.json"
    active_js.write_text(json.dumps({"jobs": [{"id": "j1", "status": "running", "admission_reserved": True}]}))
    os.utime(active_js, (old, old))

    # Recent terminal cohort (< min_age_seconds) is skipped.
    recent = reg / "cohort-recent"
    _make_world(recent / "arms/base/code/data/laya-saved-world/cohort-recent/j1")
    (recent / "job-status.json").write_text(json.dumps({"jobs": [{"id": "j1", "status": "completed"}]}))

    # Eligible old terminal cohort.
    done = reg / "cohort-done"
    done_world = done / "arms/base/code/data/laya-saved-world/cohort-done/j1"
    _make_world(done_world)
    done_js = done / "job-status.json"
    done_js.write_text(json.dumps({"jobs": [{"id": "j1", "status": "completed"}]}))
    os.utime(done_js, (old, old))

    dry = pruner.prune_registry(reg, apply=False, include_world_copies=True, min_age_seconds=3600)
    assert dry.cohorts_eligible == 1
    assert dry.files_by_bucket["laya_saved_world"] == 1
    assert dry.files_by_bucket["autosaves"] == 1
    assert (done_world / "server/saves/_autosave1.zip").is_file()

    applied = pruner.prune_registry(reg, apply=True, include_world_copies=True, min_age_seconds=3600)
    assert applied.cohorts_eligible == 1
    # Active & recent cohorts untouched.
    assert (active / "arms/base/code/data/laya-saved-world/cohort-active/j1/server/saves/_autosave1.zip").is_file()
    assert (recent / "arms/base/code/data/laya-saved-world/cohort-recent/j1/server/saves/_autosave1.zip").is_file()
    # Done cohort: scratch removed, diagnostic evidence preserved.
    assert not (done_world / "server/saves/_autosave1.zip").exists()
    assert not (done_world / "server/script-output/laya_saved_world").exists()
    assert not (done_world / "baseline.zip").exists()
    assert (done_world / "evidence/decision-states.jsonl").is_file()
    assert (done_world / "server/script-output/operation-invocations-abc/op1.json").is_file()
