# Path: tests/test_property_campaign_accounting.py | Purpose: Check campaign lifecycle, accounting, predecessor closure and slot liveness against independent models.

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
STRICT_KEEP_LIMIT = 20
HEARTBEAT_WINDOW_SECONDS = 240

PROJECTION_DAMAGES = (
    "delete",
    "drop_row",
    "duplicate_row",
    "tamper_arm",
    "tamper_seed",
    "unplanned_row",
    "corrupt_json",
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


class _VirtualTime:
    """Deterministic wall-clock proxy for scheduler.time without touching stdlib time."""

    def __init__(self, start: float) -> None:
        self.now = float(start)

    def time(self) -> float:
        return self.now

    def monotonic(self) -> float:
        return time.monotonic()

    def sleep(self, seconds: float) -> None:
        self.now += seconds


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


@dataclass(frozen=True)
class _Attempt:
    kind: str | None
    receipts: tuple[dict | None, ...]


@dataclass
class _ModelJob:
    plan: dict
    status: str = "queued"
    cleanup: bool | None = None
    strict_rows: int = 0
    attempts: list[_Attempt] = field(default_factory=list)

    @property
    def reserved(self) -> bool:
        return self.cleanup is False


def _case_dirs(base: Path):
    return (base / f"case-{index}" for index in itertools.count())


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


@pytest.fixture
def campaign_inputs(tmp_path) -> tuple[Path, Path, Path]:
    base = tmp_path / "fixture"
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
        ["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
         "commit", "-qm", "fixture"],
        cwd=repo, check=True,
    )
    source = base / "source.zip"
    source.write_bytes(b"fixture source")
    mods = base / "mods"
    mods.mkdir()
    (mods / "mod-list.json").write_text('{"mods":[]}', encoding="utf-8")
    return repo, source, mods


def _enqueue_cohort(
    inputs,
    case_dir: Path,
    *,
    with_contract: bool = False,
    seeds: tuple[int, ...] = (1, 2),
) -> tuple[Path, Path]:
    repo, source, mods = inputs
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
    trace = [
        DispatchStep("completed", rng.random() < 0.4, rng.random() < 0.4,
                     rng.randint(STRICT_KEEP_LIMIT + 2, STRICT_KEEP_LIMIT + 12)),
        RecoverStep(),
        DispatchStep("interrupt", strict_rows=1),
        RequeueStep(1),
        DispatchStep("completed", strict_rows=1),
        DamageStep(rng.choice(PROJECTION_DAMAGES), rng.randrange(4)),
    ]
    for _ in range(rng.randint(5, 11)):
        match rng.choices(("dispatch", "recover", "requeue", "damage"), weights=(5, 3, 2, 2))[0]:
            case "dispatch":
                outcome = rng.choice(tuple(_DISPATCH_EXPECTATIONS))
                executes = outcome != "dispatch_projection_crash"
                trace.append(DispatchStep(
                    outcome, executes and rng.random() < 0.35, executes and rng.random() < 0.35,
                    rng.randint(1, STRICT_KEEP_LIMIT + 15),
                ))
            case "recover":
                trace.append(RecoverStep(rng.random() < 0.35))
            case "requeue":
                trace.append(RequeueStep(rng.randrange(4)))
            case "damage":
                trace.append(DamageStep(rng.choice(PROJECTION_DAMAGES), rng.randrange(4)))
    return {"with_contract": with_contract, "trace": (*trace, RecoverStep())}


def _shrink_lifecycle(args, fails):
    trace = args["trace"]

    def keep(indices):
        return {**args, "trace": tuple(trace[i] for i in sorted(indices))}

    remaining = properties.shrink_set(frozenset(range(len(trace))), lambda sub: fails(keep(sub)))
    return keep(remaining)


def _write_completed_evidence(world: Path, count: int) -> None:
    path = world / "evidence/clean-decisions.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = [
        {"event": "strict_current", "loaded_tick": 100, "tick": 100 + i,
         "statuses": {"C1": True, "C2": i == count and i % 2 == 0},
         "elapsed_seconds": i, "decisions": i}
        for i in range(1, count + 1)
    ]
    rows.append({"event": "summary", "loaded_tick": 100, "stop": "completed",
                 "stop_classification": "target_success", "faults": {},
                 "decisions": count, "failures": 0})
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


_EXIT_OK = {"kind": "exit", "code": 0}
_UNKNOWN = {"kind": "unknown", "reason": "coordinator_interrupted"}

# Ordered receipts from the prepare and run phases. A failed projection fences the
# executor even though the journal already committed the pending receipt.
_DISPATCH_EXPECTATIONS = {
    "completed": ("completed", _Attempt("completed", (_EXIT_OK, _EXIT_OK))),
    "timeout": ("timeout", _Attempt("timeout", (_EXIT_OK, {"kind": "timeout"}))),
    "prepare_exit": ("infrastructure_failure", _Attempt("infrastructure_failure", ({"kind": "exit", "code": 7},))),
    "run_signal": ("infrastructure_failure", _Attempt("infrastructure_failure", (_EXIT_OK, {"kind": "signal", "signal": 9}))),
    "interrupt": ("infrastructure_failure", _Attempt("infrastructure_failure", (
        _EXIT_OK, {"kind": "interruption", "type": "KeyboardInterrupt"},
    ))),
    "dispatch_projection_crash": ("preparing", _Attempt(None, (None,))),
}


def _check_admission(registry: Path, now: float, occupied: int) -> None:
    for cap, expected in ((occupied, False), (occupied + 1, True)):
        _write_gate(registry, now, cap)
        assert scheduler.may_admit(registry, now, available_gb=20.0) is expected, (occupied, cap)


def _stop_executor(fail_cleanup):
    def scoped_stop(*_args):
        if fail_cleanup:
            raise ValueError("cleanup blocked")

    return scoped_stop


def _damage_projection(path: Path, step: DamageStep, jobs: list[_ModelJob]) -> set[str]:
    if step.kind in {"delete", "corrupt_json"}:
        if step.kind == "delete":
            path.unlink()
        else:
            path.write_text("{broken")
        return {job.plan["id"] for job in jobs}

    data = scheduler.read(path)
    rows = data["jobs"]
    row = rows[step.job_index]
    damaged = {row["id"]}
    if step.kind == "drop_row":
        rows.pop(step.job_index)
    elif step.kind == "duplicate_row":
        rows.append({**row, "successor_passed": True})
    elif step.kind == "unplanned_row":
        rows.append({"id": "unplanned-ghost", "arm": "candidate", "seed": 99, "origin": "C0",
                     "status": "completed", "successor_passed": True})
        damaged.clear()
    else:
        field, value = {"tamper_arm": ("arm", "bogus-arm"), "tamper_seed": ("seed", 9999)}[step.kind]
        row.update({field: value, "successor_passed": True})
    atomic_json(path, data)
    return damaged


class _Lifecycle:
    def __init__(self, inputs, case_dir, with_contract):
        self.root, self.registry = _enqueue_cohort(inputs, case_dir, with_contract=with_contract)
        self.path = self.root / "job-status.json"
        self.clock = _VirtualTime(time.time())
        self.jobs = [_ModelJob(row) for row in scheduler.read(self.root / "planned-jobs.json")["jobs"]]
        self.with_contract = with_contract
        self.stale = self.journal_started = False

    def recover_model(self, fail_cleanup: bool) -> bool:
        self.stale, self.journal_started = False, True
        for job in self.jobs:
            if not job.reserved:
                continue
            if job.status not in _TERMINAL_REF:
                job.status = "infrastructure_failure"
            if job.attempts and job.attempts[-1].kind is None:
                pending = job.attempts[-1]
                job.attempts[-1] = _Attempt("unknown", tuple(outcome or _UNKNOWN for outcome in pending.receipts))
            if fail_cleanup:
                return True
            job.cleanup = True
        return False

    def recover(self, fail_cleanup=False):
        blocked = self.recover_model(fail_cleanup)
        with patch.object(scheduler, "scoped_stop", _stop_executor(fail_cleanup)):
            if blocked:
                with pytest.raises(ValueError, match="cleanup blocked"):
                    scheduler.recover(self.root)
            else:
                scheduler.recover(self.root)

    def verify(self):
        status = scheduler.read(self.path)
        assert [row["id"] for row in status["jobs"]] == [job.plan["id"] for job in self.jobs]
        for row, job in zip(status["jobs"], self.jobs):
            assert row["status"] == job.status, row["id"]
            assert bool(row.get("admission_reserved")) is job.reserved, row["id"]
            if job.cleanup is not None:
                assert row.get("cleanup_completed") is job.cleanup, row["id"]
            if count := job.strict_rows:
                reached = {"C1": 101}
                second_reached = count % 2 == 0
                if second_reached:
                    reached["C2"] = 100 + count
                assert row["strict_reached"] == reached
                assert len(row["strict_current"]) == min(count, STRICT_KEEP_LIMIT)
                assert row["strict_current_at_end"] == {"C1": True, "C2": second_reached}
            attempts = row.get("attempts", [])
            assert len(attempts) == len(job.attempts), row["id"]
            assert len({attempt["id"] for attempt in attempts}) == len(attempts), row["id"]
            for actual, expected in zip(attempts, job.attempts):
                if expected.kind is None:
                    assert actual["outcome"] is None
                else:
                    assert actual["outcome"]["kind"] == expected.kind
                assert [receipt["phase"] for receipt in actual["invocations"]] == [
                    "prepare", "run",
                ][:len(expected.receipts)]
                assert tuple(receipt["outcome"] for receipt in actual["invocations"]) == expected.receipts

        states = Counter(job.status for job in self.jobs)
        if self.journal_started:
            accounting = status["accounting"]
            assert accounting["planned_jobs"] == len(self.jobs)
            assert accounting["process_states"] == states
            assert accounting["missing_status_jobs"] == accounting["unplanned_status_jobs"] == []
        occupied = sum(job.reserved or job.status in {"preparing", "running"} for job in self.jobs)
        _check_admission(self.registry, self.clock.now, occupied)
        report = self.report_with_plan()
        assert sum(group["terminal"] for group in report["groups"]) == sum(states[s] for s in _TERMINAL_REF)
        assert sum(group["timeouts"] for group in report["groups"]) == states["timeout"]
        denominator = "bound_plan" if self.with_contract else "planned_jobs_file"
        contract = "valid_declared" if self.with_contract else "descriptive_unknown"
        assert report["denominator_evidence"]["state"] == denominator
        assert report["experiment_contract"]["state"] == contract

    def report_with_plan(self):
        report = regression.report(self.root)
        assert report["planned"] == sum(group["planned"] for group in report["groups"]) == len(self.jobs)
        return report

    def dispatch(self, step: DispatchStep):
        self.clock.now += 15
        _write_gate(self.registry, self.clock.now, len(self.jobs) + 2)
        blocked = self.recover_model(step.fail_cleanup)
        target = next((job for job in self.jobs if job.status == "queued"), None) if not blocked else None
        prior_attempts = len(target.attempts) if target else 0
        invocation_crash = step.outcome == "dispatch_projection_crash"
        original_atomic = scheduler.atomic_json

        def publish(path, data):
            if path == self.path and target is not None:
                row = next(row for row in data["jobs"] if row["id"] == target.plan["id"])
                attempts = row.get("attempts") or []
                if invocation_crash and len(attempts) > prior_attempts and attempts[-1]["invocations"]:
                    raise OSError("dispatch projection crash")
                if step.fail_projection and row["status"] in _TERMINAL_REF and row.get("admission_reserved"):
                    raise OSError("terminal projection crash")
            return original_atomic(path, data)

        def execute(argv, **_kwargs):
            assert target is not None and not invocation_crash, "unexpected executor call"
            phase = argv[2]
            world = Path(argv[argv.index("--root") + 1])
            if phase == "prepare":
                assert not world.exists(), "previous attempt still occupies the prepare root"
                world.mkdir(parents=True)
                (world / "attempt-number").write_text(str(prior_attempts))
                if prior_attempts:
                    row = next(row for row in scheduler.read(self.path)["jobs"] if row["id"] == target.plan["id"])
                    if archived := row["attempts"][-1].get("archived_world"):
                        assert int((Path(archived) / "attempt-number").read_text()) < prior_attempts
                if step.outcome == "prepare_exit":
                    raise subprocess.CalledProcessError(7, argv)
            else:
                assert phase == "run", phase
                if step.outcome == "completed":
                    _write_completed_evidence(world, step.strict_rows)
                elif step.outcome == "timeout":
                    raise subprocess.TimeoutExpired(argv, 1)
                elif step.outcome == "run_signal":
                    raise subprocess.CalledProcessError(-9, argv)
                elif step.outcome == "interrupt":
                    raise KeyboardInterrupt
                else:
                    raise AssertionError(f"unexpected run after {step.outcome}")
            return subprocess.CompletedProcess(argv, 0)

        error = (ValueError, "cleanup blocked") if blocked else None
        result = "complete"
        if target is not None:
            target.status, attempt = _DISPATCH_EXPECTATIONS[step.outcome]
            target.attempts.append(attempt)
            if target.status == "completed":
                target.strict_rows = step.strict_rows
            self.stale = invocation_crash or step.fail_projection
            target.cleanup = not (self.stale or step.fail_cleanup)
            result = target.status
            if invocation_crash:
                error = OSError, "dispatch projection crash"
            elif step.outcome == "interrupt":
                error = KeyboardInterrupt, None
            elif step.fail_projection:
                error = OSError, "terminal projection crash"
            elif step.fail_cleanup:
                error = ValueError, "cleanup blocked"

        with (
            patch.object(scheduler, "scoped_stop", _stop_executor(step.fail_cleanup)),
            patch.object(scheduler, "atomic_json", publish),
        ):
            if error is None:
                assert scheduler.run_one(self.root, executor=execute) == result
            else:
                with pytest.raises(error[0], match=error[1]):
                    scheduler.run_one(self.root, executor=execute)

    def requeue(self, step: RequeueStep) -> bool:
        job = self.jobs[step.job_index]
        if self.stale or job.reserved or job.status not in {"infrastructure_failure", "timeout"}:
            return False
        job.status = "queued"

        def requeue(status):
            status["jobs"][step.job_index]["status"] = "queued"

        scheduler._publish(self.root, requeue)
        return True

    def damage(self, step: DamageStep):
        if self.stale or not self.journal_started:
            self.recover()
            self.verify()
        damaged = _damage_projection(self.path, step, self.jobs)
        rows = self.report_with_plan()["jobs"]
        assert len(rows) == len(self.jobs)
        for row, job in zip(rows, self.jobs):
            assert {key: row[key] for key in ("id", "arm", "seed", "origin")} == {
                key: job.plan[key] for key in ("id", "arm", "seed", "origin")
            }
            if row["id"] in damaged:
                assert row["status"] == "unknown"
                assert row.get("successor_passed") is None
                assert row.get("status_evidence") in {"missing", "conflicting"}
            else:
                assert row["status"] == job.status
        if step.kind == "corrupt_json":
            with pytest.raises(status_journal.JournalUnavailable):
                scheduler.recover(self.root)
            self.path.unlink()
        self.recover()


def _check_lifecycle(inputs, case_dir: Path, args: dict[str, Any]) -> str:
    campaign = _Lifecycle(inputs, case_dir, args["with_contract"])
    with (
        patch.object(scheduler, "time", campaign.clock),
        patch.object(scheduler, "ports_free", lambda *_: True),
        patch.object(scheduler, "verify_engine", lambda *_: None),
    ):
        campaign.verify()
        for index, step in enumerate(args["trace"]):
            try:
                match step:
                    case DispatchStep():
                        campaign.dispatch(step)
                    case RecoverStep(fail_cleanup):
                        campaign.recover(fail_cleanup)
                    case RequeueStep():
                        if not campaign.requeue(step):
                            continue
                    case DamageStep():
                        campaign.damage(step)
                if not campaign.stale:
                    campaign.verify()
            except AssertionError as error:
                raise AssertionError(f"step {index} {step!r}: {error}") from None
    return "matched"


def test_campaign_lifecycle_journal_and_accounting_match_reference(campaign_inputs, tmp_path) -> None:
    dirs = _case_dirs(tmp_path)
    outcome = properties.run_property(
        "campaign_lifecycle_accounting", 24, _generated_lifecycle,
        lambda args: _check_lifecycle(campaign_inputs, next(dirs), args),
        test_path=TEST_PATH, shrink=_shrink_lifecycle,
    )
    assert outcome.outcomes["matched"] == outcome.cases


def _generated_heartbeat_polls(rng) -> dict[str, Any]:
    if rng.random() < 0.35:
        intervals, limit = (10, 20, 30, 45), 5
    else:
        intervals, limit = (10, 30, 60, 110, 150, 240, 260), 8
    return {"deltas": tuple(rng.choice(intervals) for _ in range(rng.randint(3, limit)))}


def _check_heartbeat_polls(inputs, case_dir: Path, args: dict[str, Any]) -> str:
    root, registry = _enqueue_cohort(inputs, case_dir, seeds=(1,))
    clock = _VirtualTime(time.time())
    _write_gate(registry, clock.now, 0)
    deltas = iter(args["deltas"])
    status_path = root / "job-status.json"
    initial = last_refresh = clock.now
    interval = getattr(scheduler, "HEARTBEAT_SECONDS", HEARTBEAT_WINDOW_SECONDS)
    writes = 0
    original_atomic = scheduler.atomic_json

    class PollsFinished(Exception):
        pass

    def publish(path, data):
        nonlocal writes
        writes += path == status_path
        return original_atomic(path, data)

    polls = 0

    def next_poll(_seconds):
        nonlocal last_refresh, polls, writes
        refresh = clock.now - last_refresh >= interval
        assert writes == (1 if polls == 0 else int(refresh)), (polls, clock.now - last_refresh, writes)
        if refresh:
            last_refresh = clock.now
        assert scheduler.read(status_path)["updated"] == last_refresh
        polls += 1
        writes = 0
        delta = next(deltas, None)
        if delta is None:
            raise PollsFinished
        clock.now += delta
        _write_gate(registry, clock.now, 0)

    clock.sleep = next_poll
    with (
        patch.object(scheduler, "time", clock),
        patch.object(scheduler, "atomic_json", publish),
        patch.object(scheduler, "ports_free", lambda *_: True),
        patch.object(scheduler, "scoped_stop", _stop_executor(False)),
        pytest.raises(PollsFinished),
    ):
        scheduler.run_campaign(root, workers=2)
    return "refreshed" if last_refresh != initial else "suppressed"


def test_waiting_campaign_heartbeats_only_after_interval(campaign_inputs, tmp_path) -> None:
    dirs = _case_dirs(tmp_path)
    outcome = properties.run_property(
        "campaign_waiting_heartbeat", 24, _generated_heartbeat_polls,
        lambda args: _check_heartbeat_polls(campaign_inputs, next(dirs), args), test_path=TEST_PATH,
    )
    assert properties.replaying() or (
        outcome.outcomes["refreshed"] and outcome.outcomes["suppressed"]
    ), outcome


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

def _row_releases_frozen(row: _PredRow, ports_free: bool) -> bool:
    unstarted = row.label in {"cbs_unstarted", "deadline_unstarted", "manipulation_unstarted"}
    return unstarted or (row.cleanup_completed is True and row.has_world and ports_free)


def test_predecessor_closure_matches_ownership_model_exhaustively(tmp_path) -> None:
    world = tmp_path / "shared-world"
    atomic_json(world / "manifest.json", {"game_port": 29100, "rcon_port": 29200})
    plan = [{"id": f"j{i}", "arm": "candidate", "seed": 1, "origin": "C0"} for i in range(2)]
    dirs = _case_dirs(tmp_path)

    def cases():
        for rows in itertools.product(_PRED_ROWS, repeat=2):
            yield {"rows": rows, "unit": None}
        for rows in itertools.combinations_with_replacement(_PRED_ROWS, 2):
            for unit, port_free, plan_match in (
                ("inactive", True, True), ("failed", True, True),
                ("active", True, True), ("inactive", False, True), ("inactive", True, False),
            ):
                yield {"rows": rows, "unit": unit, "port_free": port_free, "plan_match": plan_match}

    def check(args):
        registry = next(dirs)
        pred = registry / "pred"
        rows, unit = args["rows"], args["unit"]
        port_free, plan_match = args.get("port_free", True), args.get("plan_match", True)
        jobs = []
        for identity, row in zip(plan, rows):
            job = {**identity, "status": row.status, "admission_reserved": row.admission_reserved}
            optional = {"cleanup_completed": row.cleanup_completed, "termination_cause": row.cause,
                        "world": str(world) if row.has_world else None}
            job.update({key: value for key, value in optional.items() if value is not None})
            jobs.append(job)
        atomic_json(pred / "job-status.json", {"name": "pred", "jobs": jobs if plan_match else jobs[:1]})
        atomic_json(pred / "regression.json", {"name": "pred", "arms": {"candidate": {}}})
        expected = all(row.status in _TERMINAL_REF and not row.admission_reserved for row in rows)
        if unit is not None:
            atomic_json(pred / "freeze.json", {"planned_jobs": 2, "unit": "pred.service"})
            atomic_json(pred / "planned-jobs.json", {"version": 1, "jobs": plan})
            expected = (
                expected and plan_match and unit in {"inactive", "failed"}
                and all(_row_releases_frozen(row, port_free) for row in rows)
            )
        with (
            patch.object(scheduler.subprocess, "check_output", lambda *a, **kw: f"{unit}\n"),
            patch.object(scheduler, "ports_free", lambda *_: port_free),
        ):
            assert scheduler.predecessors_done(registry, ["pred"]) is expected
        if plan_match:
            groups = regression.report(pred)["groups"]
            assert sum(group["terminal"] for group in groups) == sum(row.status in _TERMINAL_REF for row in rows)
        return "released" if expected else "blocked"

    outcome = properties.exhaust("predecessor_closure_model", cases(), check, test_path=TEST_PATH)
    rows = len(_PRED_ROWS)
    assert outcome.cases == rows ** 2 + 5 * rows * (rows + 1) // 2
    assert outcome.outcomes["released"] and outcome.outcomes["blocked"], outcome


@pytest.mark.fast
def test_legacy_journal_import_preserves_plan_and_blocks_missing_rows(tmp_path) -> None:
    planned = [
        {"id": f"j{i}", "arm": arm, "seed": seed, "origin": "C0"}
        for i, (arm, seed) in enumerate((("candidate", 1), ("reference", 1), ("candidate", 2)))
    ]
    dirs = _case_dirs(tmp_path)

    def cases():
        for mask in itertools.product((False, True), repeat=len(planned)):
            for extra in (False, True):
                yield {"present": mask, "extra": extra, "has_status": True}
        yield {"present": (False,) * len(planned), "extra": False, "has_status": False}

    def check(args):
        root = next(dirs)
        atomic_json(root / "planned-jobs.json", {"version": 1, "jobs": planned})
        spec_path = root / "regression.json"
        atomic_json(spec_path, {"name": root.name, "after": [], "until": "2099-01-01T00:00:00+00:00"})
        atomic_json(root / "freeze.json", {"state": "ready", "planned_jobs": len(planned),
                                          "spec_sha256": scheduler.sha(spec_path)})
        present, extra = args["present"], args["extra"]
        rows = [
            {**row, "status": "completed", "admission_reserved": False}
            for row, keep in zip(planned, present) if keep
        ]
        if extra:
            rows.append({"id": "unplanned", "arm": "candidate", "seed": 9, "status": "completed"})
        if args["has_status"]:
            atomic_json(root / "job-status.json", {"name": root.name, "jobs": rows})
        if extra:
            with pytest.raises(status_journal.JournalUnavailable, match="unplanned"):
                status_journal.load(root)
            return "rejected_unplanned"

        status, seq, plan = status_journal.load(root)
        assert seq == 1 and plan == planned
        assert [row["id"] for row in status["jobs"]] == [row["id"] for row in planned]
        for row, keep in zip(status["jobs"], present):
            assert row["status"] == ("completed" if keep else "unknown")
            if keep:
                assert not row.get("legacy_status_missing")
            else:
                assert row["admission_reserved"] is None and row["legacy_status_missing"] is True

        scheduler._publish(root, lambda _: None)
        acc = scheduler.read(root / "job-status.json")["accounting"]
        missing = [row["id"] for row, keep in zip(planned, present) if not keep]
        assert acc["planned_jobs"] == sum(acc["process_states"].values()) == len(planned)
        assert acc["missing_status_jobs"] == missing and acc["unplanned_status_jobs"] == []
        if missing:
            with pytest.raises(status_journal.JournalUnavailable, match="legacy job status missing"):
                scheduler.run_one(root)
            return "blocked_missing"
        return "complete_legacy"

    outcome = properties.exhaust("legacy_journal_import", cases(), check, test_path=TEST_PATH)
    assert outcome.outcomes == {"rejected_unplanned": 8, "blocked_missing": 8, "complete_legacy": 1}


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
    def check(args):
        planned, jobs = args["planned"], args["jobs"]
        acc = planned_job_accounting(planned, jobs)
        plan = [row["id"] for row in planned]
        by_id = {row["id"]: row for row in jobs}
        rows = [by_id.get(identity, {}) for identity in plan]
        assert acc["version"] == 1 and acc["denominator"] == "all_planned_jobs"
        assert acc["planned_jobs"] == len(plan)
        assert acc["missing_status_jobs"] == [i for i in plan if i not in by_id]
        assert acc["unplanned_status_jobs"] == sorted(by_id.keys() - set(plan))
        assert acc["process_states"] == Counter(row.get("status") or "unknown" for row in rows)
        for source, positive, unknown in (
            ("objective_attempted", "objective_attempted_jobs", "objective_attempt_unknown_jobs"),
            ("successor_passed", "objective_completed_jobs", "objective_result_unknown_jobs"),
        ):
            positive_count, unknown_count = acc[positive], acc[unknown]
            assert positive_count == sum(row.get(source) is True for row in rows)
            assert unknown_count == sum(row.get(source) is None for row in rows)
            assert positive_count + unknown_count + sum(row.get(source) is False for row in rows) == len(plan)
        return "conserved"

    outcome = properties.run_property(
        "planned_job_accounting", 120, _generated_accounting_table, check, test_path=TEST_PATH,
    )
    assert outcome.outcomes["conserved"] == outcome.cases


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

@dataclass(frozen=True)
class _WorldEvidence:
    directory_age: int = 0
    log_lines: str = ""
    log_age: int = 0
    heartbeat: tuple[int, int] | None = None


_RUN_START = "RUN START: speed=2\n"
_FIRST_DECISION = _RUN_START + "+10s DECISION 1 tick=1200\n"
_WORLD_EVIDENCE = {
    "fresh_dir_no_heartbeat": _WorldEvidence(directory_age=10),
    "fresh_log_no_heartbeat": _WorldEvidence(900, _RUN_START + "+10s DECISION 1 tick=600\n", 10),
    "healthy_running": _WorldEvidence(log_lines=_FIRST_DECISION + "+100s DECISION 2 tick=12000\n", heartbeat=(5, 120)),
    "run_end_finishing": _WorldEvidence(900, _FIRST_DECISION + "+200s RUN END\n", 900, heartbeat=(300, 200)),
    "stale_dir_no_heartbeat": _WorldEvidence(directory_age=900),
    "stale_heartbeat": _WorldEvidence(log_lines=_FIRST_DECISION, heartbeat=(120, 10)),
    "stalled_decision_gap": _WorldEvidence(log_lines=_FIRST_DECISION, heartbeat=(5, 700)),
}
_WORLD_STATES = ("none", "not_created_yet", *_WORLD_EVIDENCE)
_SICK_WORLD_STATES = {"stale_dir_no_heartbeat", "stale_heartbeat", "stalled_decision_gap"}


def _set_mtime(path: Path, updated: float) -> None:
    os.utime(path, (updated, updated))


def _materialize_world(world: Path, state: str, now: float) -> str | None:
    if state == "none":
        return None
    if state == "not_created_yet":
        return str(world)
    evidence = _WORLD_EVIDENCE[state]
    world.mkdir(parents=True)
    if evidence.log_lines:
        log = world / "logs/laya-runner.log"
        log.parent.mkdir()
        log.write_text(evidence.log_lines)
        _set_mtime(log, now - evidence.log_age)
    if evidence.heartbeat:
        age, elapsed = evidence.heartbeat
        heartbeat = world / "laya-runner.heartbeat.json"
        atomic_json(heartbeat, {"elapsed_s": elapsed})
        _set_mtime(heartbeat, now - age)
    _set_mtime(world, now - evidence.directory_age)
    return str(world)


@pytest.fixture
def check_host_registry(tmp_path, monkeypatch):
    now = time.time()
    boot_time = now - 300
    paths = {state: _materialize_world(tmp_path / "worlds" / state, state, now) for state in _WORLD_STATES}
    dirs = _case_dirs(tmp_path)
    monkeypatch.setattr(host_scheduler, "_host_boot_time", lambda: boot_time)
    monkeypatch.setattr(host_scheduler, "_package_temp_c", lambda: 60.0)
    monkeypatch.setattr(host_scheduler, "_available_gb", lambda: 20.0)
    monkeypatch.setattr(host_scheduler, "_power_profile", lambda: "performance")

    def check(cohort_specs):
        registry = next(dirs)
        occupied = 0
        expected_cohorts = {}
        expected_unstable = []
        for name, pre_boot, jobs in cohort_specs:
            rows = []
            slots = queued = 0
            for identity, status, reserved, world in jobs:
                executing = status in {"preparing", "running"}
                slots += bool(reserved) or executing
                queued += status == "queued"
                if executing and not pre_boot and world in _SICK_WORLD_STATES:
                    expected_unstable.append(f"{name}:{world}")
                row = {"id": identity, "status": status, "admission_reserved": reserved}
                if world_path := paths[world]:
                    row["world"] = world_path
                rows.append(row)
            occupied += slots
            if not pre_boot and (slots or queued):
                expected_cohorts[name] = (slots, queued)
            updated = boot_time - 50 if pre_boot else now - 5
            # A copied pre-boot projection can have a fresh mtime and must still be excluded.
            atomic_json(registry / name / "job-status.json", {"name": name, "updated": updated, "jobs": rows})

        _check_admission(registry, now, occupied)
        cohorts = host_scheduler.discover(registry, now=now, stale_seconds=900)
        assert {cohort.name: (cohort.running, cohort.queued) for cohort in cohorts} == expected_cohorts
        metrics = host_scheduler.measure(cohorts, window_s=180.0)
        assert metrics["active_slots"] == sum(slots for slots, _ in expected_cohorts.values())
        assert metrics["queued"] == sum(queued for _, queued in expected_cohorts.values())
        assert Counter(metrics["unstable"]) == Counter(expected_unstable)
        if not cohorts:
            return "excluded"
        return "unstable" if expected_unstable else "healthy"

    return check


def test_host_slot_accounting_and_world_liveness_exhaust_single_job_table(check_host_registry) -> None:
    def cases():
        for status, reserved, world in itertools.product(_HOST_STATUSES, (False, True, None), _WORLD_STATES):
            yield {"status": status, "reserved": reserved, "world_state": world, "pre_boot": False}
        for status in ("preparing", "running", "completed"):
            for world in ("stale_heartbeat", "stale_dir_no_heartbeat", "not_created_yet"):
                yield {"status": status, "reserved": True, "world_state": world, "pre_boot": True}

    def check(args):
        job = ("j0", args["status"], args["reserved"], args["world_state"])
        return check_host_registry((("cohort", args["pre_boot"], (job,)),))

    outcome = properties.exhaust("host_slot_liveness_table", cases(), check, test_path=TEST_PATH)
    assert outcome.cases == len(_HOST_STATUSES) * 3 * len(_WORLD_STATES) + 9
    assert all(outcome.outcomes[state] for state in ("healthy", "unstable", "excluded")), outcome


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


def test_host_slot_accounting_agrees_across_generated_multi_cohort_registries(check_host_registry) -> None:
    def check(args):
        check_host_registry(args["cohorts"])
        return "matched"

    outcome = properties.run_property(
        "host_multi_cohort_accounting", 80, _generated_host_registry, check, test_path=TEST_PATH,
    )
    assert outcome.outcomes["matched"] == outcome.cases


def test_retry_archives_only_a_world_established_by_an_earlier_attempt(campaign_inputs, tmp_path, monkeypatch):
    monkeypatch.setattr(scheduler, "may_admit", lambda *a, **kw: True)
    monkeypatch.setattr(scheduler, "ports_free", lambda *a: True)
    monkeypatch.setattr(scheduler, "scoped_stop", lambda *a: None)
    for index, (previous, owned) in enumerate((
        (None, False),
        ({"outcome": {"kind": "exit", "code": 1}, "fresh_world": False}, False),
        ({"outcome": {"kind": "exit", "code": 0}}, True),  # Legacy successful prepare.
        ({"outcome": {"kind": "interruption"}, "fresh_world": True}, True),
    )):
        root, _ = _enqueue_cohort(campaign_inputs, tmp_path / str(index))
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
        phases = ["prepare"] if previous is None or owned else []
        assert [receipt["phase"] for receipt in attempt["invocations"]] == phases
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
