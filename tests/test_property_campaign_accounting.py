# Path: tests/test_property_campaign_accounting.py | Purpose: Check campaign job lifecycle, durable journal accounting, predecessor closure and host slot liveness against independent models.

"""Campaign job lifecycle, accounting, predecessor closure and slot-liveness properties.

This module turns a cluster of historical ``campaign_ops`` (and adjacent
``campaign_ops``-tagged) fixes in ``tools/laya_regression_scheduler.py``,
``tools/laya_status_journal.py``, ``tools/laya_checkpoint_regression.py``,
``training/laya_operation_outcome.py`` and ``tools/laya_host_scheduler.py``
into independently modeled invariants over generated multi-step traces and
bounded-exhaustive domains:

- **Lifecycle, durable journal and report accounting** (``run_one``, ``recover``,
  ``may_admit``, ``report``, ``run_campaign``): exercises admitted, running,
  completed, timeout, exit/signal failure, coordinator interruption, retry,
  projection write crash, missing/corrupt/tampered projections, and waiting
  heartbeats across both declared-contract cohorts and legacy ``planned-jobs.json``
  cohorts. Verified against historical fixes ``53047ae1``, ``4c6f6792``,
  ``e1d5e5bb``, ``1b2b69c6``, ``06fed000``, and ``e7d52c54``.
- **Predecessor closure** (``predecessors_done``, ``report``): bounded-exhaustive
  check across legacy (unfrozen) and frozen predecessors, job states, cleanup
  receipts, systemd unit states, port availability, and plan-identity drift.
  Verified against historical fixes ``53047ae1`` and ``23a17d58``.
- **Legacy journal import and planned-job accounting** (``laya_status_journal.load``,
  ``planned_job_accounting``, ``run_one``): bounded-exhaustive subset check over
  omitted/unplanned legacy status rows and generated tri-state outcome counts.
  Verified against historical fixes ``e1d5e5bb`` and ``06fed000``.
- **Cross-module slot occupancy and world liveness** (``may_admit``,
  ``laya_host_scheduler.discover``, ``laya_host_scheduler.measure``):
  bounded-exhaustive single-job state table plus generated multi-cohort
  registries checking slot-count agreement, pre-boot exclusion, terminal
  reserved-job safety, and startup/``RUN END`` liveness grace. Verified against
  historical fixes ``e9893836``, ``c2ee6a2b``, ``238a186e``, and ``3481fcba``.

"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
import itertools
import json
import os
import socket
from pathlib import Path
import subprocess
import sys
import time
from typing import Any
from unittest.mock import patch

import pytest

from tests.support import properties
from tools import laya_checkpoint_regression as regression
from tools import laya_host_scheduler as host_scheduler
from tools import laya_regression_scheduler as scheduler
from tools import laya_status_journal as status_journal
from tools.checkpoint_catalog import atomic_json
from training.laya_operation_outcome import planned_job_accounting

TEST_PATH = "tests/test_property_campaign_accounting.py"
LIFECYCLE_CASES = 24
HEARTBEAT_CASES = 24
ACCOUNTING_CASES = 120
HOST_MULTI_CASES = 80
STRICT_KEEP_LIMIT = 20
HEARTBEAT_WINDOW_SECONDS = 240

DISPATCH_OUTCOMES = (
    "completed",
    "timeout",
    "prepare_exit",
    "run_signal",
    "interrupt",
    "dispatch_projection_crash",
)
PROJECTION_DAMAGES = (
    "delete",
    "drop_row",
    "duplicate_row",
    "tamper_arm",
    "tamper_seed",
    "unplanned_row",
    "corrupt_json",
)


class _VirtualTime:
    """Deterministic wall-clock proxy for scheduler.time without touching stdlib time."""

    def __init__(self, start: float) -> None:
        self.now = float(start)
        self.sleeps: list[float] = []

    def time(self) -> float:
        return self.now

    def monotonic(self) -> float:
        return time.monotonic()

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


# ---------------------------------------------------------------------------
# Property 1: Multi-step durable campaign lifecycle, journal & report model
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DispatchStep:
    outcome: str
    fail_projection: bool = False
    fail_cleanup: bool = False
    strict_rows: int = 24


@dataclass(frozen=True)
class RecoverStep:
    fail_cleanup: bool = False


@dataclass(frozen=True)
class RequeueStep:
    job_index: int


@dataclass(frozen=True)
class DamageStep:
    kind: str
    job_index: int


@dataclass
class _ModelJob:
    id: str
    arm: str
    seed: int
    origin: str = "C0"
    status: str = "queued"
    admission_reserved: bool = False
    cleanup_completed: bool | None = None
    world_assigned: bool = False
    started: bool = False
    strict_reached: dict[str, int] | None = None
    strict_current_len: int | None = None
    strict_current_at_end: dict[str, bool] | None = None
    termination_cause: str | None = None
    attempts: list[dict[str, Any]] = field(default_factory=list)


def _declared_contract(arms: tuple[str, ...]) -> dict[str, Any]:
    return {
        "version": 1,
        "hypothesis": "Treatment improves completion",
        "factor": "policy weight",
        "arms": {"control": arms[1], "treatment": [arms[0]]},
        "action_path": "deterministic",
        "eligible_start": "all full-origin starts",
        "endpoint": "C1 completion",
        "predicate_version": "c1-v1",
        "window": {"game_ticks": 1000, "wall_seconds": 60},
        "sampling_unit": "job",
        "sampling_rule": "each planned seed and arm",
        "missing_outcome_rule": "retain_all_planned_jobs",
        "adoption_rule": "docs/rl/laya_variants/README.md",
    }


def _create_fixture_inputs(base: Path) -> tuple[Path, Path, Path]:
    repo = base / "repo"
    repo.mkdir(parents=True)
    for rel in (
        "training/laya_restart_checkpoint.py",
        "training/laya_restart_state.py",
        "orchestrator/checkpoint_milestones.py",
        "tools/run_laya_clean.py",
    ):
        target = repo / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("# fixture source\n", encoding="utf-8")
    (repo / ".gitignore").write_text("data/\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(
        [
            "git",
            "-c", "user.name=Fixture",
            "-c", "user.email=fixture@example.invalid",
            "commit", "-qm", "fixture",
        ],
        cwd=repo,
        check=True,
    )
    source = base / "source.zip"
    source.write_bytes(b"fixture source")
    mods = base / "mods"
    mods.mkdir()
    (mods / "mod-list.json").write_text('{"mods":[]}', encoding="utf-8")
    return repo, source, mods


def _enqueue_cohort(
    repo: Path,
    source: Path,
    mods: Path,
    case_dir: Path,
    *,
    with_contract: bool,
    seeds: tuple[int, ...] = (1, 2),
) -> tuple[Path, Path]:
    arms = ("candidate", "reference")
    spec: dict[str, Any] = {
        "name": "campaign-prop",
        "arms": {arm: {"revision": "HEAD"} for arm in arms},
        "seeds": list(seeds),
        "max_game_ticks": 1000,
        "trial_wall_seconds": 60,
        "until": "2099-01-01T00:00:00+00:00",
        "source_save": str(source),
        "mods_source": str(mods),
        "python": sys.executable,
        "factorio_binary": sys.executable,
        "after": ["predecessor"],
        "game_port_base": 29100,
        "rcon_port_base": 29200,
    }
    if with_contract:
        spec["experiment_contract"] = _declared_contract(arms)
    registry = case_dir / "registry"
    root = scheduler.enqueue(repo, registry, spec)
    atomic_json(registry / "predecessor/job-status.json", {"jobs": [{"status": "completed"}]})
    return root, registry


def _write_gate(registry: Path, now: float, slots: int) -> None:
    atomic_json(
        registry / "_host-scheduler-gate/job-status.json",
        {"updated": now, "controller": {"slots": slots}},
    )


def _generated_lifecycle(rng) -> dict[str, Any]:
    with_contract = rng.choice((True, False))
    trace: list[Any] = [
        DispatchStep(
            outcome="completed",
            fail_projection=rng.random() < 0.4,
            fail_cleanup=rng.random() < 0.4,
            strict_rows=rng.randint(STRICT_KEEP_LIMIT + 2, STRICT_KEEP_LIMIT + 12),
        ),
        RecoverStep(fail_cleanup=False),
        DispatchStep(outcome="interrupt", fail_cleanup=False, fail_projection=False, strict_rows=1),
        RequeueStep(job_index=1),
        DispatchStep(outcome="completed", fail_cleanup=False, fail_projection=False, strict_rows=1),
        DamageStep(kind=rng.choice(PROJECTION_DAMAGES), job_index=rng.randrange(4)),
    ]
    for _ in range(rng.randint(5, 11)):
        kind = rng.choices(("dispatch", "recover", "requeue", "damage"), weights=(5, 3, 2, 2))[0]
        if kind == "dispatch":
            outcome = rng.choice(DISPATCH_OUTCOMES)
            trace.append(
                DispatchStep(
                    outcome=outcome,
                    fail_projection=rng.random() < 0.35 if outcome != "dispatch_projection_crash" else False,
                    fail_cleanup=rng.random() < 0.35 if outcome != "dispatch_projection_crash" else False,
                    strict_rows=rng.randint(1, STRICT_KEEP_LIMIT + 15),
                )
            )
        elif kind == "recover":
            trace.append(RecoverStep(fail_cleanup=rng.random() < 0.35))
        elif kind == "requeue":
            trace.append(RequeueStep(job_index=rng.randrange(4)))
        else:
            trace.append(DamageStep(kind=rng.choice(PROJECTION_DAMAGES), job_index=rng.randrange(4)))
    trace.append(RecoverStep(fail_cleanup=False))
    return {"with_contract": with_contract, "trace": tuple(trace)}


def _shrink_lifecycle(args, fails):
    trace = args["trace"]

    def keep(indices):
        return {**args, "trace": tuple(trace[i] for i in sorted(indices))}

    indices = properties.shrink_set(frozenset(range(len(trace))), lambda sub: fails(keep(sub)))
    return keep(indices)


def _write_completed_evidence(world: Path, strict_rows: int) -> tuple[dict[str, int], dict[str, bool]]:
    evidence = world / "evidence"
    evidence.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, Any]] = []
    for i in range(strict_rows):
        tick = 101 + i
        statuses = {"C1": True, "C2": (i == strict_rows - 1 and strict_rows % 2 == 0)}
        rows.append({
            "event": "strict_current",
            "loaded_tick": 100,
            "tick": tick,
            "statuses": statuses,
            "elapsed_seconds": i + 1,
            "decisions": i + 1,
        })
    rows.append({
        "event": "summary",
        "loaded_tick": 100,
        "stop": "completed",
        "stop_classification": "target_success",
        "faults": {},
        "decisions": strict_rows,
        "failures": 0,
    })
    (evidence / "clean-decisions.jsonl").write_text(
        "\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8"
    )
    expected_reached = {"C1": 101}
    if strict_rows % 2 == 0:
        expected_reached["C2"] = 100 + strict_rows
    expected_end = {"C1": True, "C2": (strict_rows % 2 == 0)}
    return expected_reached, expected_end


def _check_lifecycle(fixture_inputs, case_dir: Path, args: dict[str, Any]) -> str:
    repo, source, mods = fixture_inputs
    with_contract = args["with_contract"]
    root, registry = _enqueue_cohort(repo, source, mods, case_dir, with_contract=with_contract)
    clock = _VirtualTime(time.time())
    planned_rows = scheduler.read(root / "planned-jobs.json")["jobs"]
    model: list[_ModelJob] = [
        _ModelJob(id=row["id"], arm=row["arm"], seed=row["seed"], origin=row["origin"])
        for row in planned_rows
    ]
    projection_stale = False
    journal_exists = False

    def occupied_count() -> int:
        return sum(
            1 for job in model if job.admission_reserved or job.status in {"preparing", "running"}
        )

    def model_recover(*, fail_cleanup: bool) -> bool:
        """Apply recover() semantics to the independent model; return True if cleanup raised."""
        nonlocal projection_stale, journal_exists
        journal_exists = True
        projection_stale = False
        for job in model:
            if not job.admission_reserved:
                continue
            if job.status not in scheduler.TERMINAL:
                job.status = "infrastructure_failure"
                job.termination_cause = "coordinator_interrupted_attempt"
                job.cleanup_completed = False
            if job.attempts:
                latest = job.attempts[-1]
                if latest["outcome"] is None:
                    latest["outcome"] = {"kind": "unknown", "reason": "coordinator_interrupted"}
                for inv in latest["invocations"]:
                    if inv["outcome"] is None:
                        inv["outcome"] = {"kind": "unknown", "reason": "coordinator_interrupted"}
            if fail_cleanup:
                return True
            job.admission_reserved = False
            job.cleanup_completed = True
        return False

    def verify_synced_state() -> None:
        status = scheduler.read(root / "job-status.json")
        rows = status["jobs"]
        assert [r["id"] for r in rows] == [m.id for m in model], "job identity order drifted"
        for row, expected in zip(rows, model):
            assert row["status"] == expected.status, f"{expected.id}: status {row['status']} != {expected.status}"
            assert bool(row.get("admission_reserved")) is expected.admission_reserved, (
                f"{expected.id}: reserved {row.get('admission_reserved')} != {expected.admission_reserved}"
            )
            if expected.cleanup_completed is not None:
                assert row.get("cleanup_completed") is expected.cleanup_completed, (
                    f"{expected.id}: cleanup {row.get('cleanup_completed')} != {expected.cleanup_completed}"
                )
            if expected.strict_reached is not None:
                assert row.get("strict_reached") == expected.strict_reached, (
                    f"{expected.id}: strict_reached {row.get('strict_reached')} != {expected.strict_reached}"
                )
                assert len(row.get("strict_current") or []) == expected.strict_current_len, (
                    f"{expected.id}: strict_current len {len(row.get('strict_current') or [])} != {expected.strict_current_len}"
                )
                assert len(row.get("strict_current") or []) <= STRICT_KEEP_LIMIT
                assert row.get("strict_current_at_end") == expected.strict_current_at_end
            attempts = row.get("attempts") or []
            assert len(attempts) == len(expected.attempts), (
                f"{expected.id}: attempt count {len(attempts)} != {len(expected.attempts)}"
            )
            ids = [a["id"] for a in attempts]
            assert len(ids) == len(set(ids)), f"{expected.id}: duplicate attempt ids {ids}"
            for actual_a, exp_a in zip(attempts, expected.attempts):
                assert actual_a["outcome"] == exp_a["outcome"] or (
                    exp_a["outcome"] is not None
                    and actual_a["outcome"] is not None
                    and actual_a["outcome"].get("kind") == exp_a["outcome"].get("kind")
                ), f"{expected.id}: attempt outcome {actual_a['outcome']} != {exp_a['outcome']}"
                assert [inv["phase"] for inv in actual_a["invocations"]] == [
                    inv["phase"] for inv in exp_a["invocations"]
                ]
                assert [inv["outcome"] for inv in actual_a["invocations"]] == [
                    inv["outcome"] for inv in exp_a["invocations"]
                ]

        if journal_exists:
            acc = status["accounting"]
            assert acc["planned_jobs"] == len(model)
            assert sum(acc["process_states"].values()) == len(model)
            assert acc["process_states"] == dict(sorted(Counter(m.status for m in model).items()))
            assert acc["missing_status_jobs"] == [] and acc["unplanned_status_jobs"] == []

        # Slot occupancy threshold agreement via public may_admit().
        occ = occupied_count()
        _write_gate(registry, clock.now, occ)
        assert not scheduler.may_admit(registry, clock.now, available_gb=20.0), (
            f"may_admit admitted when occupied={occ} reached cap={occ}"
        )
        _write_gate(registry, clock.now, occ + 1)
        assert scheduler.may_admit(registry, clock.now, available_gb=20.0), (
            f"may_admit refused when occupied={occ} < cap={occ + 1}"
        )

        # Public report() accounting matches independent model.
        rep = regression.report(root)
        assert rep["planned"] == len(model)
        assert sum(g["planned"] for g in rep["groups"]) == len(model)
        assert sum(g["terminal"] for g in rep["groups"]) == sum(
            m.status in scheduler.TERMINAL for m in model
        )
        assert sum(g["timeouts"] for g in rep["groups"]) == sum(m.status == "timeout" for m in model)
        assert rep["denominator_evidence"]["state"] == ("bound_plan" if with_contract else "planned_jobs_file")
        assert rep["experiment_contract"]["state"] == ("valid_declared" if with_contract else "descriptive_unknown")

    original_atomic = scheduler.atomic_json
    with (
        patch.object(scheduler, "time", clock),
        patch.object(scheduler, "ports_free", lambda *a: True),
        patch.object(scheduler, "verify_engine", lambda *a: None),
    ):
        verify_synced_state()
        for step_index, step in enumerate(args["trace"]):
            try:
                if isinstance(step, DispatchStep):
                    clock.now += 15.0
                    _write_gate(registry, clock.now, len(model) + 2)
                    # Determine whether recover() inside run_one() will fail before dispatch.
                    will_fail_in_recover = step.fail_cleanup and any(m.admission_reserved for m in model)
                    recover_raised = model_recover(fail_cleanup=step.fail_cleanup)
                    assert recover_raised == will_fail_in_recover

                    next_job = None if recover_raised else next((m for m in model if m.status == "queued"), None)
                    prior_attempts = len(next_job.attempts) if next_job is not None else 0
                    stop_calls = 0

                    def scoped_stop_impl(*_a):
                        nonlocal stop_calls
                        stop_calls += 1
                        if step.fail_cleanup:
                            raise ValueError("cleanup blocked")

                    # Optional projection crash during either dispatch invocation or terminal publication.
                    def atomic_impl(path, data):
                        if path == root / "job-status.json":
                            if step.outcome == "dispatch_projection_crash" and next_job is not None:
                                row = next(r for r in data["jobs"] if r["id"] == next_job.id)
                                attempts = row.get("attempts") or []
                                if len(attempts) == prior_attempts + 1 and attempts[-1]["invocations"]:
                                    raise OSError("dispatch projection crash")
                            elif step.fail_projection and next_job is not None:
                                row = next(r for r in data["jobs"] if r["id"] == next_job.id)
                                if row.get("status") in scheduler.TERMINAL and row.get("admission_reserved"):
                                    raise OSError("terminal projection crash")
                        return original_atomic(path, data)

                    completed_evidence: dict[str, Any] = {}

                    def executor(argv, **_kw):
                        phase = argv[2]
                        world_dir = Path(argv[argv.index("--root") + 1])
                        if step.outcome == "dispatch_projection_crash":
                            raise AssertionError("executor ran despite failed invocation projection")
                        if phase == "prepare":
                            assert not world_dir.exists(), "previous attempt still occupies the prepare root"
                            world_dir.mkdir(parents=True)
                            (world_dir / "attempt-number").write_text(str(prior_attempts))
                            if prior_attempts:
                                row = next(j for j in scheduler.read(root / "job-status.json")["jobs"] if j["id"] == next_job.id)
                                archived = row["attempts"][-1].get("archived_world")
                                if archived:
                                    assert int((Path(archived) / "attempt-number").read_text()) < prior_attempts
                            if step.outcome == "prepare_exit":
                                raise subprocess.CalledProcessError(7, argv)
                            return subprocess.CompletedProcess(argv, 0)
                        if phase == "run":
                            if step.outcome == "completed":
                                reached, end = _write_completed_evidence(world_dir, step.strict_rows)
                                completed_evidence["reached"] = reached
                                completed_evidence["end"] = end
                                return subprocess.CompletedProcess(argv, 0)
                            if step.outcome == "timeout":
                                raise subprocess.TimeoutExpired(argv, 1)
                            if step.outcome == "run_signal":
                                raise subprocess.CalledProcessError(-9, argv)
                            if step.outcome == "interrupt":
                                raise KeyboardInterrupt()
                        raise AssertionError(f"unexpected phase {phase}")

                    with (
                        patch.object(scheduler, "scoped_stop", scoped_stop_impl),
                        patch.object(scheduler, "atomic_json", atomic_impl),
                    ):
                        if recover_raised:
                            with pytest.raises(ValueError, match="cleanup blocked"):
                                scheduler.run_one(root, executor=executor)
                        elif next_job is None:
                            assert scheduler.run_one(root, executor=executor) == "complete"
                        else:
                            next_job.world_assigned = True
                            next_job.admission_reserved = True
                            next_job.cleanup_completed = False
                            if step.outcome == "dispatch_projection_crash":
                                next_job.status = "preparing"
                                next_job.attempts.append({
                                    "outcome": None,
                                    "invocations": [{"phase": "prepare", "outcome": None}],
                                })
                                projection_stale = True
                                with pytest.raises(OSError, match="dispatch projection crash"):
                                    scheduler.run_one(root, executor=executor)
                            else:
                                if step.outcome == "completed":
                                    invs = [
                                        {"phase": "prepare", "outcome": {"kind": "exit", "code": 0}},
                                        {"phase": "run", "outcome": {"kind": "exit", "code": 0}},
                                    ]
                                    next_job.status = "completed"
                                    next_job.started = True
                                    next_job.termination_cause = None
                                    att_outcome = {"kind": "completed", "termination_cause": None}
                                elif step.outcome == "timeout":
                                    invs = [
                                        {"phase": "prepare", "outcome": {"kind": "exit", "code": 0}},
                                        {"phase": "run", "outcome": {"kind": "timeout"}},
                                    ]
                                    next_job.status = "timeout"
                                    next_job.started = True
                                    next_job.termination_cause = "wall_budget"
                                    att_outcome = {"kind": "timeout", "termination_cause": "wall_budget"}
                                elif step.outcome == "prepare_exit":
                                    invs = [{"phase": "prepare", "outcome": {"kind": "exit", "code": 7}}]
                                    next_job.status = "infrastructure_failure"
                                    next_job.termination_cause = "CalledProcessError"
                                    att_outcome = {"kind": "infrastructure_failure"}
                                elif step.outcome == "run_signal":
                                    invs = [
                                        {"phase": "prepare", "outcome": {"kind": "exit", "code": 0}},
                                        {"phase": "run", "outcome": {"kind": "signal", "signal": 9}},
                                    ]
                                    next_job.status = "infrastructure_failure"
                                    next_job.started = True
                                    next_job.termination_cause = "CalledProcessError"
                                    att_outcome = {"kind": "infrastructure_failure"}
                                else:  # interrupt
                                    invs = [
                                        {"phase": "prepare", "outcome": {"kind": "exit", "code": 0}},
                                        {"phase": "run", "outcome": {"kind": "interruption", "type": "KeyboardInterrupt"}},
                                    ]
                                    next_job.status = "infrastructure_failure"
                                    next_job.started = True
                                    next_job.termination_cause = "interrupted: KeyboardInterrupt"
                                    att_outcome = {"kind": "infrastructure_failure"}

                                next_job.attempts.append({"outcome": att_outcome, "invocations": invs})
                                if step.outcome == "interrupt":
                                    with pytest.raises(KeyboardInterrupt):
                                        scheduler.run_one(root, executor=executor)
                                elif step.fail_projection:
                                    with pytest.raises(OSError, match="terminal projection crash"):
                                        scheduler.run_one(root, executor=executor)
                                elif step.fail_cleanup:
                                    with pytest.raises(ValueError, match="cleanup blocked"):
                                        scheduler.run_one(root, executor=executor)
                                else:
                                    assert scheduler.run_one(root, executor=executor) == next_job.status

                                if step.outcome == "completed":
                                    next_job.strict_reached = completed_evidence["reached"]
                                    next_job.strict_current_len = min(step.strict_rows, STRICT_KEEP_LIMIT)
                                    next_job.strict_current_at_end = completed_evidence["end"]
                                if step.fail_projection:
                                    projection_stale = True
                                elif not step.fail_cleanup:
                                    next_job.admission_reserved = False
                                    next_job.cleanup_completed = True

                    if not projection_stale:
                        verify_synced_state()

                elif isinstance(step, RecoverStep):
                    raised = model_recover(fail_cleanup=step.fail_cleanup)
                    stop_fn = (
                        (lambda *_a: (_ for _ in ()).throw(ValueError("cleanup blocked")))
                        if step.fail_cleanup
                        else (lambda *_a: None)
                    )
                    with patch.object(scheduler, "scoped_stop", stop_fn):
                        if raised:
                            with pytest.raises(ValueError, match="cleanup blocked"):
                                scheduler.recover(root)
                        else:
                            scheduler.recover(root)
                    verify_synced_state()

                elif isinstance(step, RequeueStep):
                    target = model[step.job_index]
                    if not projection_stale and not target.admission_reserved and target.status in {
                        "infrastructure_failure",
                        "timeout",
                    }:
                        target.status = "queued"
                        target.cleanup_completed = False if target.cleanup_completed is False else target.cleanup_completed
                        scheduler._publish(
                            root,
                            lambda status, tid=target.id: next(
                                r for r in status["jobs"] if r["id"] == tid
                            ).update(status="queued"),
                        )
                        journal_exists = True
                        verify_synced_state()

                elif isinstance(step, DamageStep):
                    # First heal any stale projection so we know the exact baseline before damaging.
                    if projection_stale:
                        model_recover(fail_cleanup=False)
                        with patch.object(scheduler, "scoped_stop", lambda *_a: None):
                            scheduler.recover(root)
                        verify_synced_state()

                    if not journal_exists:
                        model_recover(fail_cleanup=False)
                        with patch.object(scheduler, "scoped_stop", lambda *_a: None):
                            scheduler.recover(root)
                        verify_synced_state()

                    status_path = root / "job-status.json"
                    raw = scheduler.read(status_path)
                    idx = step.job_index
                    target_id = model[idx].id
                    damaged_ids: set[str] = set()

                    if step.kind == "delete":
                        status_path.unlink()
                        damaged_ids = {m.id for m in model}
                    elif step.kind == "corrupt_json":
                        status_path.write_text("{broken", encoding="utf-8")
                        damaged_ids = {m.id for m in model}
                    elif step.kind == "drop_row":
                        raw["jobs"] = [r for r in raw["jobs"] if r["id"] != target_id]
                        atomic_json(status_path, raw)
                        damaged_ids = {target_id}
                    elif step.kind == "duplicate_row":
                        dup = {**raw["jobs"][idx], "successor_passed": True}
                        raw["jobs"].append(dup)
                        atomic_json(status_path, raw)
                        damaged_ids = {target_id}
                    elif step.kind == "tamper_arm":
                        raw["jobs"][idx] = {**raw["jobs"][idx], "arm": "bogus-arm", "successor_passed": True}
                        atomic_json(status_path, raw)
                        damaged_ids = {target_id}
                    elif step.kind == "tamper_seed":
                        raw["jobs"][idx] = {**raw["jobs"][idx], "seed": 9999, "successor_passed": True}
                        atomic_json(status_path, raw)
                        damaged_ids = {target_id}
                    elif step.kind == "unplanned_row":
                        raw["jobs"].append({
                            "id": "unplanned-ghost",
                            "arm": "candidate",
                            "seed": 99,
                            "origin": "C0",
                            "status": "completed",
                            "successor_passed": True,
                        })
                        atomic_json(status_path, raw)

                    # Public report() must preserve denominator and immutable identities despite damage.
                    rep = regression.report(root)
                    assert rep["planned"] == len(model), f"damage {step.kind} changed planned={rep['planned']}"
                    assert sum(g["planned"] for g in rep["groups"]) == len(model)
                    assert [j["id"] for j in rep["jobs"]] == [m.id for m in model]
                    for rep_job, exp in zip(rep["jobs"], model):
                        assert (rep_job["arm"], rep_job["seed"], rep_job["origin"]) == (
                            exp.arm,
                            exp.seed,
                            exp.origin,
                        )
                        if exp.id in damaged_ids:
                            assert rep_job["status"] == "unknown", (
                                f"damaged {exp.id} under {step.kind} reported status {rep_job['status']}"
                            )
                            assert rep_job.get("successor_passed") is None
                            assert rep_job.get("status_evidence") in {"missing", "conflicting"}
                        else:
                            assert rep_job["status"] == exp.status

                    # For corrupt JSON, recover() fails closed until corrupt projection is removed;
                    # for all other damages (including deleted projection), recover() heals from journal!
                    if step.kind == "corrupt_json":
                        with pytest.raises(status_journal.JournalUnavailable):
                            scheduler.recover(root)
                        status_path.unlink()
                    model_recover(fail_cleanup=False)
                    with patch.object(scheduler, "scoped_stop", lambda *_a: None):
                        scheduler.recover(root)
                    verify_synced_state()
            except AssertionError as error:
                raise AssertionError(f"step {step_index} {step!r}: {error}") from None

    return "matched"


def test_campaign_lifecycle_journal_and_accounting_match_reference(tmp_path) -> None:
    fixture_inputs = _create_fixture_inputs(tmp_path / "_fixture")
    attempt = 0

    def check(args):
        nonlocal attempt
        attempt += 1
        return _check_lifecycle(fixture_inputs, tmp_path / f"case-{attempt}", args)

    outcome = properties.run_property(
        "campaign_lifecycle_accounting",
        LIFECYCLE_CASES,
        _generated_lifecycle,
        check,
        test_path=TEST_PATH,
        shrink=_shrink_lifecycle,
    )
    assert outcome.outcomes["matched"] == outcome.cases


# ---------------------------------------------------------------------------
# Property 1b: Waiting-cohort heartbeat suppression in run_campaign (4c6f6792)
# ---------------------------------------------------------------------------


def _generated_heartbeat_polls(rng) -> dict[str, Any]:
    if rng.random() < 0.35:
        steps = tuple(rng.choice((10, 20, 30, 45)) for _ in range(rng.randint(3, 5)))
    else:
        steps = tuple(rng.choice((10, 30, 60, 110, 150, 240, 260)) for _ in range(rng.randint(3, 8)))
    return {"deltas": steps}


def _check_heartbeat_polls(fixture_inputs, case_dir: Path, args: dict[str, Any]) -> str:
    repo, source, mods = fixture_inputs
    root, registry = _enqueue_cohort(repo, source, mods, case_dir, with_contract=False, seeds=(1,))
    clock = _VirtualTime(time.time())
    _write_gate(registry, clock.now, 0)

    deltas = list(args["deltas"])
    poll_index = 0
    writes_observed = 0
    last_write_time = clock.now
    expected_writes = 0
    status_path = root / "job-status.json"
    last_updated = None

    class _StopPolls(Exception):
        pass

    def fake_sleep(_seconds: float) -> None:
        nonlocal poll_index, writes_observed, last_write_time, expected_writes, last_updated
        current_updated = scheduler.read(status_path)["updated"]
        wrote_now = last_updated is not None and current_updated != last_updated
        if poll_index > 0:
            # Poll `poll_index` just ran at `clock.now`.
            elapsed = clock.now - last_write_time
            should_write = elapsed >= getattr(scheduler, "HEARTBEAT_SECONDS", HEARTBEAT_WINDOW_SECONDS)
            assert wrote_now is should_write, (
                f"poll {poll_index} after {elapsed:.1f}s: wrote={wrote_now}, expected={should_write}"
            )
            if wrote_now:
                writes_observed += 1
                expected_writes += 1
                last_write_time = current_updated
        else:
            # First poll happens right after recover(), so elapsed == 0 < HEARTBEAT_SECONDS.
            assert not wrote_now, "first waiting poll rewrote status immediately after recover"
            last_write_time = current_updated
        last_updated = current_updated
        if poll_index >= len(deltas):
            raise _StopPolls
        clock.now += deltas[poll_index]
        _write_gate(registry, clock.now, 0)
        poll_index += 1

    clock.sleep = fake_sleep  # type: ignore[method-assign]
    with (
        patch.object(scheduler, "time", clock),
        patch.object(scheduler, "ports_free", lambda *a: True),
        patch.object(scheduler, "scoped_stop", lambda *a: None),
    ):
        with pytest.raises(_StopPolls):
            scheduler.run_campaign(root, workers=2)
    assert writes_observed == expected_writes
    return "refreshed" if writes_observed else "suppressed"


def test_waiting_campaign_heartbeats_only_after_interval(tmp_path) -> None:
    fixture_inputs = _create_fixture_inputs(tmp_path / "_fixture")
    attempt = 0

    def check(args):
        nonlocal attempt
        attempt += 1
        return _check_heartbeat_polls(fixture_inputs, tmp_path / f"hb-{attempt}", args)

    outcome = properties.run_property(
        "campaign_waiting_heartbeat",
        HEARTBEAT_CASES,
        _generated_heartbeat_polls,
        check,
        test_path=TEST_PATH,
    )
    assert properties.replaying() or (
        outcome.outcomes["refreshed"] and outcome.outcomes["suppressed"]
    ), outcome


# ---------------------------------------------------------------------------
# Property 2: Bounded-exhaustive predecessor closure vs ownership model
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _PredRow:
    label: str
    status: str
    admission_reserved: bool
    has_world: bool
    cleanup_completed: bool | None
    cause: str | None = None


_PRED_ROWS: tuple[_PredRow, ...] = (
    _PredRow("queued", "queued", False, False, None),
    _PredRow("preparing", "preparing", True, True, False),
    _PredRow("running", "running", True, True, False),
    _PredRow("completed_reserved", "completed", True, True, False),
    _PredRow("completed_uncleaned", "completed", False, True, False),
    _PredRow("completed_cleaned", "completed", False, True, True),
    _PredRow("timeout_cleaned", "timeout", False, True, True),
    _PredRow("infra_cleaned", "infrastructure_failure", False, True, True),
    _PredRow("deadline_unstarted", "cancelled", False, False, None, "campaign_deadline_unstarted"),
    _PredRow("manipulation_unstarted", "cancelled", False, False, None, "manipulation_check_failed"),
    _PredRow("unknown_cancel", "cancelled", False, False, None),
    _PredRow("cancelled_after_start", "cancelled", False, True, False, "campaign_deadline_unstarted"),
    _PredRow("cbs_unstarted", "cancelled_before_start", False, False, None),
    _PredRow("cbs_world_uncleaned", "cancelled_before_start", False, True, False),
    _PredRow("cbs_world_cleaned", "cancelled_before_start", False, True, True),
)

_TERMINAL_REF = frozenset({
    "completed",
    "failed",
    "timeout",
    "cancelled",
    "cancelled_before_start",
    "infrastructure_failure",
    "incompatible",
})


def _row_releases_frozen(row: _PredRow, ports_free: bool) -> bool:
    if row.status not in _TERMINAL_REF or row.admission_reserved:
        return False
    if row.label in {"cbs_unstarted", "deadline_unstarted", "manipulation_unstarted"}:
        return True
    return bool(row.cleanup_completed) and row.has_world and ports_free


def _row_releases_legacy(row: _PredRow) -> bool:
    return row.status in _TERMINAL_REF and not row.admission_reserved


def test_predecessor_closure_matches_ownership_model_exhaustively(tmp_path) -> None:
    """Exhaustive 2-job predecessor states across legacy and frozen formats."""
    world = tmp_path / "shared-world"
    atomic_json(world / "manifest.json", {"game_port": 29100, "rcon_port": 29200})

    def materialize(row: _PredRow, identity: str) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "id": identity,
            "arm": "candidate",
            "seed": 1,
            "origin": "C0",
            "status": row.status,
            "admission_reserved": row.admission_reserved,
        }
        if row.cause:
            payload["termination_cause"] = row.cause
        if row.has_world:
            payload["world"] = str(world)
        if row.cleanup_completed is not None:
            payload["cleanup_completed"] = row.cleanup_completed
        return payload

    def cases():
        # Legacy unfrozen format: all ordered pairs of _PRED_ROWS.
        for a, b in itertools.product(_PRED_ROWS, repeat=2):
            yield {"format": "legacy", "rows": (a, b), "unit": "inactive", "ports_free": True, "plan_match": "exact"}
        # Frozen format: all unordered pairs x key gate dimensions.
        for a, b in itertools.combinations_with_replacement(_PRED_ROWS, 2):
            for unit, free, plan_match in (
                ("inactive", True, "exact"),
                ("failed", True, "exact"),
                ("active", True, "exact"),
                ("inactive", False, "exact"),
                ("inactive", True, "missing_row"),
            ):
                yield {"format": "frozen", "rows": (a, b), "unit": unit, "ports_free": free, "plan_match": plan_match}

    case_idx = 0

    def check(args: dict[str, Any]) -> str:
        nonlocal case_idx
        case_idx += 1
        registry = tmp_path / f"p-{case_idx}"
        pred = registry / "pred"
        a, b = args["rows"]
        jobs = [materialize(a, "j0"), materialize(b, "j1")]
        atomic_json(pred / "job-status.json", {"name": "pred", "jobs": jobs})
        atomic_json(pred / "regression.json", {"name": "pred", "arms": {"candidate": {}}})

        if args["format"] == "frozen":
            atomic_json(pred / "freeze.json", {"planned_jobs": 2, "unit": "pred.service"})
            plan_jobs = [{"id": "j0", "arm": "candidate", "seed": 1, "origin": "C0"},
                         {"id": "j1", "arm": "candidate", "seed": 1, "origin": "C0"}]
            if args["plan_match"] == "missing_row":
                atomic_json(pred / "job-status.json", {"name": "pred", "jobs": jobs[:1]})
            atomic_json(pred / "planned-jobs.json", {"version": 1, "jobs": plan_jobs})
            expected = (
                args["plan_match"] == "exact"
                and args["unit"] in {"inactive", "failed"}
                and _row_releases_frozen(a, args["ports_free"])
                and _row_releases_frozen(b, args["ports_free"])
            )
        else:
            expected = _row_releases_legacy(a) and _row_releases_legacy(b)

        with (
            patch.object(scheduler.subprocess, "check_output", lambda *_a, **_k: f"{args['unit']}\n"),
            patch.object(scheduler, "ports_free", lambda *_a: args["ports_free"]),
        ):
            actual = scheduler.predecessors_done(registry, ["pred"])

        assert actual is expected, (
            f"predecessors_done returned {actual}, expected {expected} for "
            f"{args['format']} ({a.label}, {b.label}) unit={args['unit']} ports_free={args['ports_free']}"
        )
        # Also cross-check report() terminal count for exact-plan cohorts.
        if args["plan_match"] == "exact":
            rep = regression.report(pred)
            expected_terminal = sum(row.status in _TERMINAL_REF for row in (a, b))
            assert sum(g["terminal"] for g in rep["groups"]) == expected_terminal, (
                f"report terminal count disagreed for {(a.label, b.label)}"
            )
        return "released" if actual else "blocked"

    outcome = properties.exhaust("predecessor_closure_model", cases(), check, test_path=TEST_PATH)
    rows = len(_PRED_ROWS)
    assert outcome.cases == rows ** 2 + 5 * rows * (rows + 1) // 2
    assert outcome.outcomes["released"] and outcome.outcomes["blocked"], outcome


# ---------------------------------------------------------------------------
# Property 3: Legacy journal import & planned_job_accounting conservation
# ---------------------------------------------------------------------------


def test_legacy_journal_import_preserves_plan_and_blocks_missing_rows(tmp_path) -> None:
    """Exhaustive over every subset of 3 planned jobs plus unplanned rows."""
    planned = [
        {"id": "j0", "arm": "candidate", "seed": 1, "origin": "C0"},
        {"id": "j1", "arm": "reference", "seed": 1, "origin": "C0"},
        {"id": "j2", "arm": "candidate", "seed": 2, "origin": "C0"},
    ]

    def cases():
        for mask in itertools.product((False, True), repeat=3):
            for status_file_exists in (True, False):
                if not status_file_exists and any(mask):
                    continue
                for extra_unplanned in (False, True):
                    if not status_file_exists and extra_unplanned:
                        continue
                    yield {
                        "present": mask,
                        "status_file_exists": status_file_exists,
                        "extra_unplanned": extra_unplanned,
                    }

    case_idx = 0

    def check(args: dict[str, Any]) -> str:
        nonlocal case_idx
        case_idx += 1
        root = tmp_path / f"leg-{case_idx}"
        root.mkdir()
        atomic_json(root / "planned-jobs.json", {"version": 1, "jobs": planned})
        atomic_json(root / "regression.json", {"name": root.name, "after": [], "until": "2099-01-01T00:00:00+00:00"})
        atomic_json(
            root / "freeze.json",
            {"state": "ready", "planned_jobs": 3, "spec_sha256": scheduler.sha(root / "regression.json")},
        )
        present_rows = [
            {**plan_row, "status": "completed", "admission_reserved": False}
            for plan_row, keep in zip(planned, args["present"])
            if keep
        ]
        if args["extra_unplanned"]:
            present_rows.append({"id": "unplanned", "arm": "candidate", "seed": 9, "status": "completed"})
        if args["status_file_exists"]:
            atomic_json(root / "job-status.json", {"name": root.name, "jobs": present_rows})

        if args["extra_unplanned"]:
            with pytest.raises(status_journal.JournalUnavailable, match="unplanned"):
                status_journal.load(root)
            return "rejected_unplanned"

        status, seq, plan = status_journal.load(root)
        assert seq == 1 and plan == planned
        assert [r["id"] for r in status["jobs"]] == [p["id"] for p in planned]
        expected_missing = [p["id"] for p, keep in zip(planned, args["present"]) if not keep]
        for row, keep in zip(status["jobs"], args["present"]):
            if keep:
                assert row["status"] == "completed" and not row.get("legacy_status_missing")
            else:
                assert row["status"] == "unknown"
                assert row["admission_reserved"] is None
                assert row.get("legacy_status_missing") is True

        # Publishing via _publish preserves exact denominator and missing_status_jobs.
        scheduler._publish(root, lambda _s: None)
        published = scheduler.read(root / "job-status.json")
        acc = published["accounting"]
        assert acc["planned_jobs"] == 3
        assert sum(acc["process_states"].values()) == 3
        assert acc["missing_status_jobs"] == expected_missing
        assert acc["unplanned_status_jobs"] == []

        # Any missing legacy row must fail closed at dispatch (_reserve_job / run_one).
        if expected_missing:
            with pytest.raises(status_journal.JournalUnavailable, match="legacy job status missing"):
                scheduler.run_one(root)
            return "blocked_missing"
        return "complete_legacy"

    outcome = properties.exhaust("legacy_journal_import", cases(), check, test_path=TEST_PATH)
    assert outcome.outcomes["rejected_unplanned"] == 8
    assert outcome.outcomes["blocked_missing"] == 8
    assert outcome.outcomes["complete_legacy"] == 1


def _generated_accounting_table(rng) -> dict[str, Any]:
    planned_count = rng.randint(1, 12)
    planned_ids = [f"job-{i}" for i in range(planned_count)]
    statuses = (
        "queued", "preparing", "running", "completed", "timeout",
        "cancelled", "cancelled_before_start", "infrastructure_failure", None,
    )
    rows = []
    for identity in planned_ids:
        if rng.random() < 0.2:
            continue  # omitted from status table
        rows.append({
            "id": identity,
            "status": rng.choice(statuses),
            "objective_attempted": rng.choice((True, False, None)),
            "successor_passed": rng.choice((True, False, None)),
        })
    for extra in range(rng.randint(0, 3)):
        rows.append({
            "id": f"extra-{extra}",
            "status": "completed",
            "objective_attempted": True,
            "successor_passed": True,
        })
    rng.shuffle(rows)
    return {"planned": [{"id": i} for i in planned_ids], "jobs": rows}


def test_planned_job_accounting_conserves_denominator_and_tristate_totals() -> None:
    def check(args: dict[str, Any]) -> str:
        planned, jobs = args["planned"], args["jobs"]
        acc = planned_job_accounting(planned, jobs)
        planned_ids = [p["id"] for p in planned]
        planned_set = set(planned_ids)
        by_id = {row["id"]: row for row in jobs}

        assert acc["version"] == 1 and acc["denominator"] == "all_planned_jobs"
        assert acc["planned_jobs"] == len(planned)
        assert sum(acc["process_states"].values()) == len(planned)
        assert acc["missing_status_jobs"] == [i for i in planned_ids if i not in by_id]
        assert acc["unplanned_status_jobs"] == sorted(k for k in by_id if k not in planned_set)

        exp_states: Counter[str] = Counter()
        exp_att_true = exp_att_false = exp_att_unk = 0
        exp_comp_true = exp_comp_false = exp_comp_unk = 0
        for identity in planned_ids:
            row = by_id.get(identity, {})
            exp_states[str(row.get("status") or "unknown")] += 1
            att = row.get("objective_attempted")
            if att is True:
                exp_att_true += 1
            elif att is False:
                exp_att_false += 1
            else:
                exp_att_unk += 1
            comp = row.get("successor_passed")
            if comp is True:
                exp_comp_true += 1
            elif comp is False:
                exp_comp_false += 1
            else:
                exp_comp_unk += 1

        assert acc["process_states"] == dict(sorted(exp_states.items()))
        assert acc["objective_attempted_jobs"] == exp_att_true
        assert acc["objective_attempt_unknown_jobs"] == exp_att_unk
        assert acc["objective_attempted_jobs"] + exp_att_false + acc["objective_attempt_unknown_jobs"] == len(planned)
        assert acc["objective_completed_jobs"] == exp_comp_true
        assert acc["objective_result_unknown_jobs"] == exp_comp_unk
        assert acc["objective_completed_jobs"] + exp_comp_false + acc["objective_result_unknown_jobs"] == len(planned)
        return "conserved"

    outcome = properties.run_property(
        "planned_job_accounting", ACCOUNTING_CASES, _generated_accounting_table, check, test_path=TEST_PATH
    )
    assert outcome.outcomes["conserved"] == outcome.cases


# ---------------------------------------------------------------------------
# Property 4: Cross-module host slot accounting & world liveness model
# ---------------------------------------------------------------------------


_HOST_STATUSES = (
    "queued",
    "preparing",
    "running",
    "completed",
    "timeout",
    "cancelled",
    "cancelled_before_start",
    "infrastructure_failure",
    "unknown",
)

_WORLD_STATES = (
    "none",
    "not_created_yet",        # 238a186e: admitted before prepare creates world dir
    "fresh_dir_no_heartbeat", # e9893836: prepare created dir, no runner log or heartbeat yet
    "fresh_log_no_heartbeat", # runner log started, heartbeat not written yet
    "healthy_running",        # fresh heartbeat + recent decision
    "run_end_finishing",      # c2ee6a2b: runner wrote RUN END, heartbeat stopped/absent
    "stale_dir_no_heartbeat", # >600s old world dir, no heartbeat, no RUN END -> unstable
    "stale_heartbeat",        # heartbeat >60s stale, no RUN END -> unstable
    "stalled_decision_gap",   # heartbeat elapsed_s - last decision > 600s -> unstable
)

_SICK_WORLD_STATES = frozenset({
    "stale_dir_no_heartbeat",
    "stale_heartbeat",
    "stalled_decision_gap",
})


def _materialize_world(world: Path, state: str, now: float) -> str | None:
    if state == "none":
        return None
    if state == "not_created_yet":
        return str(world)
    world.mkdir(parents=True, exist_ok=True)
    log = world / "logs/laya-runner.log"
    heartbeat = world / "laya-runner.heartbeat.json"
    if state == "fresh_dir_no_heartbeat":
        os.utime(world, (now - 10, now - 10))
    elif state == "fresh_log_no_heartbeat":
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("RUN START: speed=2\n+10s DECISION 1 tick=600\n", encoding="utf-8")
        os.utime(log, (now - 10, now - 10))
        os.utime(world, (now - 900, now - 900))
    elif state == "healthy_running":
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(
            "RUN START: speed=2\n+10s DECISION 1 tick=1200\n+100s DECISION 2 tick=12000\n",
            encoding="utf-8",
        )
        heartbeat.write_text(json.dumps({"elapsed_s": 120}), encoding="utf-8")
        os.utime(heartbeat, (now - 5, now - 5))
    elif state == "run_end_finishing":
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(
            "RUN START: speed=2\n+10s DECISION 1 tick=1200\n+200s RUN END\n",
            encoding="utf-8",
        )
        heartbeat.write_text(json.dumps({"elapsed_s": 200}), encoding="utf-8")
        os.utime(heartbeat, (now - 300, now - 300))
        os.utime(log, (now - 900, now - 900))
        os.utime(world, (now - 900, now - 900))
    elif state == "stale_dir_no_heartbeat":
        os.utime(world, (now - 900, now - 900))
    elif state == "stale_heartbeat":
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("RUN START: speed=2\n+10s DECISION 1 tick=1200\n", encoding="utf-8")
        heartbeat.write_text(json.dumps({"elapsed_s": 10}), encoding="utf-8")
        os.utime(heartbeat, (now - 120, now - 120))
    elif state == "stalled_decision_gap":
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("RUN START: speed=2\n+10s DECISION 1 tick=1200\n", encoding="utf-8")
        heartbeat.write_text(json.dumps({"elapsed_s": 700}), encoding="utf-8")
        os.utime(heartbeat, (now - 5, now - 5))
    return str(world)


def _reference_job_semantics(status: str, reserved: bool | None, world_state: str) -> tuple[bool, bool, bool]:
    """Return (occupies_slot, is_active_cohort_job, is_unstable_world) from independent rules."""
    occupying_status = status in {"preparing", "running"}
    occupies = bool(reserved) or occupying_status
    active = occupies or status == "queued"
    # Terminal jobs holding admission_reserved count toward occupancy but are NOT live runners.
    is_live_world = occupying_status and world_state != "none"
    unstable = is_live_world and world_state in _SICK_WORLD_STATES
    return occupies, active, unstable


def test_host_slot_accounting_and_world_liveness_exhaust_single_job_table(tmp_path) -> None:
    """Exhaust all (status x admission_reserved x world_state) plus pre-boot exclusion."""
    now = time.time()
    boot_time = now - 1000.0
    world_cache = tmp_path / "worlds"
    world_paths = {
        state: _materialize_world(world_cache / state, state, now) for state in _WORLD_STATES
    }

    def cases():
        for status, reserved, wstate in itertools.product(_HOST_STATUSES, (False, True, None), _WORLD_STATES):
            yield {"status": status, "reserved": reserved, "world_state": wstate, "pre_boot": False}
        # Pre-boot status snapshots with live or sick worlds must be excluded by discover().
        for status in ("preparing", "running", "completed"):
            for wstate in ("stale_heartbeat", "stale_dir_no_heartbeat", "not_created_yet"):
                yield {"status": status, "reserved": True, "world_state": wstate, "pre_boot": True}

    case_idx = 0

    def check(args: dict[str, Any]) -> str:
        nonlocal case_idx
        case_idx += 1
        registry = tmp_path / f"h-{case_idx}"
        cohort_dir = registry / "cohort"
        job: dict[str, Any] = {
            "id": "j0",
            "status": args["status"],
            "admission_reserved": args["reserved"],
        }
        wpath = world_paths[args["world_state"]]
        if wpath is not None:
            job["world"] = wpath
        updated = boot_time - 50.0 if args["pre_boot"] else now - 5.0
        status_file = cohort_dir / "job-status.json"
        atomic_json(status_file, {"name": "cohort", "updated": updated, "jobs": [job]})
        if args["pre_boot"]:
            os.utime(status_file, (updated, updated))

        occupies, active, exp_unstable = _reference_job_semantics(
            args["status"], args["reserved"], args["world_state"]
        )
        exp_occ = int(occupies)

        # 1. may_admit occupancy threshold (conservative: counts even pre-boot until recovered).
        _write_gate(registry, now, exp_occ)
        assert not scheduler.may_admit(registry, now, available_gb=20.0), (
            f"may_admit exceeded cap={exp_occ}"
        )
        _write_gate(registry, now, exp_occ + 1)
        assert scheduler.may_admit(registry, now, available_gb=20.0), (
            f"may_admit refused under cap={exp_occ + 1}"
        )

        # 2. discover() and measure() agreement.
        with (
            patch.object(host_scheduler, "_host_boot_time", lambda: boot_time, create=True),
            patch.object(host_scheduler, "_package_temp_c", lambda: 60.0),
            patch.object(host_scheduler, "_available_gb", lambda: 20.0),
            patch.object(host_scheduler, "_power_profile", lambda: "performance"),
        ):
            cohorts = host_scheduler.discover(registry, now=now, stale_seconds=900)
            if args["pre_boot"] or not active:
                assert cohorts == [], f"expected no discovered cohort, got {cohorts}"
                return "excluded"
            assert len(cohorts) == 1
            assert cohorts[0].running == exp_occ, (
                f"discover running={cohorts[0].running} != may_admit occupancy={exp_occ}"
            )
            assert cohorts[0].queued == int(args["status"] == "queued")
            metrics = host_scheduler.measure(cohorts, window_s=180.0)
            assert metrics["active_slots"] == exp_occ
            assert bool(metrics["unstable"]) is exp_unstable, (
                f"unstable={metrics['unstable']}, expected {exp_unstable} for {args}"
            )
            return "unstable" if exp_unstable else "healthy"

    outcome = properties.exhaust("host_slot_liveness_table", cases(), check, test_path=TEST_PATH)
    assert outcome.cases == len(_HOST_STATUSES) * 3 * len(_WORLD_STATES) + 9
    assert outcome.outcomes["healthy"] and outcome.outcomes["unstable"] and outcome.outcomes["excluded"], outcome


def _generated_host_registry(rng) -> dict[str, Any]:
    cohorts = []
    for c_idx in range(rng.randint(1, 4)):
        pre_boot = rng.random() < 0.2
        jobs = []
        for j_idx in range(rng.randint(1, 5)):
            jobs.append((
                f"c{c_idx}-j{j_idx}",
                rng.choice(_HOST_STATUSES),
                rng.choice((False, True, None)),
                rng.choice(_WORLD_STATES),
            ))
        cohorts.append((f"cohort-{c_idx}", pre_boot, tuple(jobs)))
    return {"cohorts": tuple(cohorts)}


def test_host_slot_accounting_agrees_across_generated_multi_cohort_registries(tmp_path) -> None:
    now = time.time()
    boot_time = now - 1000.0
    world_cache = tmp_path / "worlds"
    world_paths = {
        state: _materialize_world(world_cache / state, state, now) for state in _WORLD_STATES
    }
    attempt = 0

    def check(args: dict[str, Any]) -> str:
        nonlocal attempt
        attempt += 1
        registry = tmp_path / f"multi-{attempt}"
        total_may_admit_occ = 0
        total_discover_occ = 0
        total_queued = 0
        expected_unstable_count = 0

        for cname, pre_boot, jobs_spec in args["cohorts"]:
            jobs_payload = []
            cohort_active = False
            cohort_occ = 0
            cohort_queued = 0
            cohort_unstable = 0
            for jid, status, reserved, wstate in jobs_spec:
                occupies, active, unstable = _reference_job_semantics(status, reserved, wstate)
                cohort_occ += int(occupies)
                cohort_queued += int(status == "queued")
                cohort_active |= active
                cohort_unstable += int(unstable)
                row: dict[str, Any] = {"id": jid, "status": status, "admission_reserved": reserved}
                wpath = world_paths[wstate]
                if wpath is not None:
                    row["world"] = wpath
                jobs_payload.append(row)
            total_may_admit_occ += cohort_occ
            if not pre_boot and cohort_active:
                total_discover_occ += cohort_occ
                total_queued += cohort_queued
                expected_unstable_count += cohort_unstable
            updated = boot_time - 50.0 if pre_boot else now - 5.0
            status_file = registry / cname / "job-status.json"
            atomic_json(status_file, {"name": cname, "updated": updated, "jobs": jobs_payload})
            if pre_boot:
                os.utime(status_file, (updated, updated))

        _write_gate(registry, now, total_may_admit_occ)
        assert not scheduler.may_admit(registry, now, available_gb=20.0)
        _write_gate(registry, now, total_may_admit_occ + 1)
        assert scheduler.may_admit(registry, now, available_gb=20.0)

        with (
            patch.object(host_scheduler, "_host_boot_time", lambda: boot_time, create=True),
            patch.object(host_scheduler, "_package_temp_c", lambda: 60.0),
            patch.object(host_scheduler, "_available_gb", lambda: 20.0),
            patch.object(host_scheduler, "_power_profile", lambda: "performance"),
        ):
            cohorts = host_scheduler.discover(registry, now=now, stale_seconds=900)
            metrics = host_scheduler.measure(cohorts, window_s=180.0)
            assert metrics["active_slots"] == total_discover_occ
            assert metrics["queued"] == total_queued
            assert len(metrics["unstable"]) == expected_unstable_count
        return "matched"

    outcome = properties.run_property(
        "host_multi_cohort_accounting", HOST_MULTI_CASES, _generated_host_registry, check, test_path=TEST_PATH
    )
    assert outcome.outcomes["matched"] == outcome.cases


def test_retry_archives_only_a_world_established_by_an_earlier_attempt(tmp_path, monkeypatch):
    inputs = _create_fixture_inputs(tmp_path / "inputs")
    monkeypatch.setattr(scheduler, "may_admit", lambda *a, **kw: True)
    monkeypatch.setattr(scheduler, "ports_free", lambda *a: True)
    monkeypatch.setattr(scheduler, "scoped_stop", lambda *a: None)
    for index, (previous, owned) in enumerate((
        (None, False),
        ({"outcome": {"kind": "exit", "code": 1}, "fresh_world": False}, False),
        ({"outcome": {"kind": "exit", "code": 0}}, True),  # Legacy successful prepare.
        ({"outcome": {"kind": "interruption"}, "fresh_world": True}, True),
    )):
        root, _ = _enqueue_cohort(*inputs, tmp_path / str(index), with_contract=False)
        job = scheduler.read(root / "job-status.json")["jobs"][0]
        world = root / "arms" / job["arm"] / "code/data/laya-saved-world" / root.name / job["id"]
        world.mkdir(parents=True)
        (world / "evidence.txt").write_text("preserved")
        if previous:
            def record(status):
                status["jobs"][0].update(cleanup_completed=True, attempts=[
                    {"id": "prior", "invocations": [{"phase": "prepare", **previous}]},
                    {"id": "interrupted-before-prepare", "invocations": []},
                ])
            scheduler._publish(root, record)

        def prepare(argv, **kwargs):
            assert argv[2] == "prepare"
            assert world.exists() is (not owned)
            raise subprocess.CalledProcessError(7, argv)

        assert scheduler.run_one(root, executor=prepare) == "infrastructure_failure"
        attempt = scheduler.read(root / "job-status.json")["jobs"][0]["attempts"][-1]
        if owned:
            assert (Path(attempt["archived_world"]) / "evidence.txt").read_text() == "preserved"
            assert not world.exists()
        else:
            assert "archived_world" not in attempt
            assert (world / "evidence.txt").read_text() == "preserved"


def test_cleaned_dynamic_predecessor_accepts_reused_ports(tmp_path, monkeypatch):
    predecessor = tmp_path/'old'
    world = tmp_path/'world'
    monkeypatch.setattr(scheduler.subprocess, 'check_output', lambda *a, **k: 'inactive\n')
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as successor:
        successor.bind(('127.0.0.1', 0))
        successor.listen()
        tcp = successor.getsockname()[1]
        manifest = {'game_port': 45001, 'rcon_port': tcp, 'requested_game_port': 0, 'requested_rcon_port': 0}
        done = {'id': 'a', 'status': 'completed', 'cleanup_completed': True,
                'world': str(world), 'game_port': 45001, 'rcon_port': tcp}
        atomic_json(world/'manifest.json', manifest)
        atomic_json(predecessor/'planned-jobs.json', {'jobs': [{'id': 'a'}]})
        atomic_json(predecessor/'job-status.json', {'jobs': [done]})
        atomic_json(predecessor/'freeze.json', {'planned_jobs': 1, 'dynamic_ports': False})
        assert not scheduler.predecessors_done(tmp_path, ['old'])
        atomic_json(predecessor/'freeze.json', {'planned_jobs': 1, 'dynamic_ports': True})
        assert scheduler.predecessors_done(tmp_path, ['old'])

        atomic_json(predecessor/'job-status.json', {'jobs': [{**done, 'admission_reserved': True}]})
        assert not scheduler.predecessors_done(tmp_path, ['old'])
        atomic_json(predecessor/'job-status.json', {'jobs': [done]})
        atomic_json(world/'manifest.json', {**manifest, 'rcon_port': tcp + 1})
        assert not scheduler.predecessors_done(tmp_path, ['old'])
        atomic_json(world/'manifest.json', manifest)

        # A surviving predecessor process still fences the successor.
        with subprocess.Popen([sys.executable, '-c', 'import sys; sys.stdin.read()',
                               str(world/'server/config.ini')], stdin=subprocess.PIPE):
            assert not scheduler.predecessors_done(tmp_path, ['old'])
