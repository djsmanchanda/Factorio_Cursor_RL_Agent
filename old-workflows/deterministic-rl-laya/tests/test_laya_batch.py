# Path: tests/test_laya_batch.py | Purpose: Protect the experiment batch: matched seed-major job order, runner-log outcome parsing, per-arm report.

import json
import datetime as dt

import pytest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import SimpleNamespace

from tests.support.clock import EPOCH, ManualClock
from tests.support.laya_campaign import InlineExecutor
from tools import run_laya_batch as batch_runner
from tools.run_laya_batch import Batch, summarize

LOG = """RUN START: ts=x
+1s DECISION 0 phase=C0 tick=240000 need=x p=1: starter iron-plate
+83s PHASE REACHED: C0 iron_copper_starter at tick 249000 (rate proxy)
+158s PHASE REACHED: C1 starter_mall at tick 258000 (rate proxy)
+900s PHASE REACHED: C2 iron_copper_rollout at tick 348000 (rate proxy)
+901s   OUTCOME: untyped_stuck -- power gap cannot be routed safely
+1041s STALLED: 18000 ticks without a built operation
+1042s SUMMARY: stop=stalled decisions=224 failures=0 phases=C0,C1,C2 accepted=C0
"""


def _batch(tmp_path, seeds=(1, 2)):
    cfg = {"name": "t", "until": "2099-01-01T00:00:00+05:30", "concurrency": 2, "game_port_base": 1,
           "rcon_port_base": 2, "trial_wall_seconds": 60, "max_game_ticks": 600, "source_save": "s", "python": "p",
           "seeds": list(seeds), "arms": [{"id": "control", "code": "c"}, {"id": "fix", "code": "f"}]}
    path = tmp_path / "batch.json"
    path.write_text(json.dumps(cfg))
    return Batch(path)


def test_jobs_are_seed_major_so_a_deadline_cut_keeps_arms_matched(tmp_path):
    assert [j["id"] for j in _batch(tmp_path).jobs] == ["control-s1", "fix-s1", "fix-s2", "control-s2"]


@pytest.fixture
def batch_clock(monkeypatch):
    clock = ManualClock()
    monkeypatch.setattr(batch_runner, "time", clock)
    monkeypatch.setattr(batch_runner, "ThreadPoolExecutor", InlineExecutor)
    monkeypatch.setattr(batch_runner, "signal", SimpleNamespace(SIGTERM=15, signal=lambda *_: None))
    return clock


def test_default_allowance_prevents_admission_when_its_full_window_does_not_fit(tmp_path, monkeypatch, batch_clock):
    batch = _batch(tmp_path, seeds=(1,))
    cfg = dict(batch.cfg)
    cfg.pop("trial_wall_seconds")
    cfg["until"] = dt.datetime.fromtimestamp(
        batch_clock.time() + batch_runner.DEFAULT_TRIAL_WALL_SECONDS - 1, dt.timezone.utc,
    ).isoformat()
    batch.path.write_text(json.dumps(cfg))
    batch = Batch(batch.path)
    monkeypatch.setattr(batch, "submit", lambda *a: pytest.fail("less than a full allowance remains"))
    batch.run()
    assert all(job["status"] == "not_started_deadline" for job in batch.jobs)


@pytest.mark.parametrize("allowance", [6000, 15000])
def test_explicit_frozen_allowances_are_not_silently_reinterpreted(tmp_path, allowance):
    batch = _batch(tmp_path)
    cfg = {**batch.cfg, "trial_wall_seconds": allowance}
    batch.path.write_text(json.dumps(cfg))
    assert Batch(batch.path).cfg["trial_wall_seconds"] == allowance


def test_outcome_and_phase_times_come_from_the_runner_log(tmp_path):
    (tmp_path / "logs").mkdir()
    (tmp_path / "logs/laya-runner.log").write_text(LOG)
    out = summarize(tmp_path)
    assert out["runner_stop"] == "stalled" and out["phases"] == ["C0", "C1", "C2"] and out["accepted"] == ["C0"]
    assert out["phase_times"]["C2"]["game_seconds"] == (348000 - 240000) / 60
    assert out["untyped_stuck"] == 1
    (tmp_path / "logs/laya-runner.log").write_text("+9s SUMMARY: stop=window_timeout decisions=7 failures=0 phases=none accepted=C0\n")
    assert summarize(tmp_path)["phases"] == []


def test_batch_can_bound_each_worlds_update_threads_affinity_and_python_priority(tmp_path):
    batch = _batch(tmp_path)
    batch.cfg["runtime"] = {"update_threads": 1, "cpu_affinity": "slot", "python_nice": 5}

    args = batch.runtime_args(3)

    assert args[:2] == ["--update-threads", "1"]
    assert args[2] == "--cpu-affinity" and args[3].isdigit()
    assert "--nice" not in args
    assert batch._cmd(batch.arms["control"], "run")[:3] == ["nice", "-n", "5"]
    assert batch._cmd(batch.arms["control"], "prepare")[0] == "p"

    override = {"id": "override", "code": "o", "runtime": {"update_threads": 4}}
    assert batch.runtime_args(3, override) == [
        "--update-threads", "4", "--cpu-affinity", args[3],
    ]


def test_report_counts_phases_per_arm_and_lists_unstarted_jobs(tmp_path):
    batch = _batch(tmp_path, seeds=(1,))
    batch.jobs[0].update(status="completed", runner_stop="stalled", phases=["C0", "C1", "C2"], accepted=["C0"],
                         phase_times={"C2": {"game_seconds": 1800}}, untyped_stuck=2)
    batch.jobs[1].update(status="not_started_deadline")
    batch.report()
    report = (tmp_path / "report.md").read_text()
    assert "| control | 1/1 | {'stalled': 1} | 1/1/0/0 | 30.0 (n=1) |" in report
    assert "| fix | 0/1 |" in report and "not_started_deadline" in report


def _host_batch(registry, name):
    root = registry / name
    root.mkdir(parents=True)
    batch = _batch(root, seeds=(1,))
    batch.cfg.update(adaptive=False, host_budget={"registry": str(registry),
                      "admit_interval_seconds": 0, "admit_min_available_gb": 0})
    batch.path.write_text(json.dumps(batch.cfg))
    return Batch(batch.path)


class _PendingPool:
    def submit(self, *args):
        return object()


def test_host_gate_pauses_and_resumes_real_batch_admission(tmp_path, monkeypatch, batch_clock):
    from tools.laya_host_scheduler import DEFAULTS, cycle

    registry = tmp_path / "experiments"
    batch = _host_batch(registry, "cohort")
    host = tmp_path / "host"
    config = dict(DEFAULTS, manual_target=0, manual_target_until=1001,
                  manual_previous_target=24, mode="performance")
    metrics = {"active_slots": 0, "queued": 2, "ups_samples": 0, "ups_p95": None,
               "ups_p98": None, "total_ups": None, "unstable": [],
               "temp_c": 70, "available_gb": 20, "power_profile": "performance"}
    monkeypatch.setattr("tools.laya_host_scheduler.measure", lambda *a, **kw: metrics)
    batch_clock.epoch = 1000 - batch_clock.now
    cycle(config, {"target": 24}, registry=registry, root=host, now=1000)
    job = batch.jobs[0]
    assert batch.submit(_PendingPool(), job, 0) is None
    assert job["status"] == "queued"

    batch_clock.sleep(2)
    report = cycle(config, {"target": 0}, registry=registry, root=host, now=1002)
    # Merge note (O1): the harness scheduler (4818e4a7) lifts an expired zero ceiling without forcing
    # the old target back; unmeasured recovery bootstraps one safe slot and climbs from there
    # (test_zero_ceiling_recovery_bootstraps_only_safe_queued_work).
    assert report["manual_target"] is None and report["target_slots"] >= 1
    assert batch.submit(_PendingPool(), job, 0) is not None
    saved = json.loads((batch.root / "job-status.json").read_text())
    assert saved["jobs"][0]["admission_reserved"] is True


def test_missing_stale_and_malformed_gates_never_admit(tmp_path):
    from tools.laya_host_scheduler import write_gate

    batch = _host_batch(tmp_path, "cohort")
    for gate in (None, "stale", "corrupt"):
        if gate == "stale":
            write_gate(tmp_path, 30, 1)
        elif gate == "corrupt":
            (tmp_path / "_host-scheduler-gate/job-status.json").write_text("{")
        assert batch.submit(_PendingPool(), batch.jobs[0], 0) is None
        assert batch.jobs[0]["status"] == "queued"


def test_cohorts_reserve_the_last_slot_atomically(tmp_path, batch_clock):
    from tools.laya_host_scheduler import write_gate

    first, second = (_host_batch(tmp_path, name) for name in ("first", "second"))
    write_gate(tmp_path, 1, EPOCH)
    barrier = Barrier(2)

    def admit(batch):
        barrier.wait(timeout=5)
        return batch.submit(_PendingPool(), batch.jobs[0], 0) is not None

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(admit, (first, second)))
    assert sorted(results) == [False, True]


def test_legacy_occupancy_counts_even_when_status_is_stale(tmp_path, batch_clock):
    from tools.laya_host_scheduler import write_gate

    legacy = tmp_path / "legacy"
    legacy.mkdir()
    (legacy / "job-status.json").write_text(json.dumps({
        "updated": 0, "controller": {"slots": 14},
        "jobs": [{"status": "running", "host_occupied_at_start": 0}],
    }))
    batch = _host_batch(tmp_path, "new")
    write_gate(tmp_path, 1, EPOCH)
    assert batch.submit(_PendingPool(), batch.jobs[0], 0) is None
    write_gate(tmp_path, 2, EPOCH)
    assert batch.submit(_PendingPool(), batch.jobs[0], 0) is not None


def test_failed_submission_releases_its_reservation(tmp_path, batch_clock):
    import pytest
    from tools.laya_host_scheduler import write_gate

    class BrokenPool:
        def submit(self, *args):
            raise RuntimeError("pool stopped")

    batch = _host_batch(tmp_path, "cohort")
    write_gate(tmp_path, 1, EPOCH)
    with pytest.raises(RuntimeError, match="pool stopped"):
        batch.submit(BrokenPool(), batch.jobs[0], 0)
    saved = json.loads((batch.root / "job-status.json").read_text())
    assert saved["jobs"][0]["status"] == "queued"
    assert saved["jobs"][0]["admission_reserved"] is False


def test_batch_loop_waits_for_the_gate_before_starting_jobs(tmp_path, monkeypatch, batch_clock):
    from tools.laya_host_scheduler import write_gate

    batch = _host_batch(tmp_path, "cohort")
    write_gate(tmp_path, 0, EPOCH)
    started = []
    advance = batch_clock.sleep

    def fake_job(job, slot):
        saved = json.loads((batch.root / "job-status.json").read_text())
        assert next(j for j in saved["jobs"] if j["id"] == job["id"])["admission_reserved"]
        started.append(job["id"])
        job.update(status="completed", admission_reserved=False)

    polls = 0

    def poll(seconds):
        nonlocal polls
        polls += 1
        if polls == 1:
            assert started == []
            write_gate(tmp_path, 2, batch_clock.time())
        assert polls <= 3
        advance(seconds)

    monkeypatch.setattr(batch, "run_job", fake_job)
    monkeypatch.setattr(batch_clock, "sleep", poll)
    batch.run()
    assert sorted(started) == ["control-s1", "fix-s1"]
    assert all(job["status"] == "completed" for job in batch.jobs)


def test_batch_refuses_to_overwrite_existing_cohort_accounting(tmp_path, monkeypatch):
    import pytest

    batch = _host_batch(tmp_path, "cohort")
    status = batch.root / "job-status.json"
    status.write_text('{"jobs": [{"id": "earned", "status": "completed"}]}')
    before = status.read_bytes()
    monkeypatch.setattr("tools.run_laya_batch.signal.signal", lambda *a: None)
    with pytest.raises(ValueError, match="existing cohort status"):
        batch.run()
    assert status.read_bytes() == before


def test_pre_registry_status_shapes_do_not_block_admission(tmp_path, batch_clock):
    # Live Miniship 2026-10-21: data/laya-experiments/ten-hour-20261015/job-status.json is a bare list; reading it
    # as {"jobs": ...} made every host-budget admission "unavailable_host_budget".
    from tools.laya_host_scheduler import write_gate

    for name, content in (("old-list", "[]"), ("no-jobs", "{}")):
        (tmp_path / name).mkdir()
        (tmp_path / name / "job-status.json").write_text(content)
    batch = _host_batch(tmp_path, "new")
    write_gate(tmp_path, 1, EPOCH)
    assert batch.submit(_PendingPool(), batch.jobs[0], 0) is not None


def test_summary_keeps_final_acceptance_separate_from_the_latch(tmp_path):
    # Live C14c/C15d: this harness recorded only the latched list, so every final count read as zero.
    (tmp_path / "logs").mkdir()
    (tmp_path / "logs/laya-runner.log").write_text(
        "+9s SUMMARY: stop=stalled decisions=3 failures=0 phases=C0 accepted=C0,C2,C5 accepted_final=C0,C2\n")
    parsed = summarize(tmp_path)
    assert parsed["accepted_ever"] == ["C0", "C2", "C5"] and parsed["accepted_final"] == ["C0", "C2"]
    (tmp_path / "logs/laya-runner.log").write_text("+9s SUMMARY: stop=stalled decisions=3 failures=0 phases=C0 accepted=C0 accepted_final=unknown\n")
    assert summarize(tmp_path)["accepted_final"] is None


def test_resume_after_a_host_crash_keeps_finished_jobs_and_reruns_the_dead_ones(tmp_path, monkeypatch, batch_clock):
    # Live Miniship 2026-10-22 02:39: a hard stop left C14c/C15d jobs "running" with dead worlds and stale
    # reservations that the host budget kept counting.
    batch = _batch(tmp_path, seeds=(1, 2))
    status = {"control-s1": {"status": "completed", "started": 5.0},
              "fix-s1": {"status": "running", "started": 6.0, "world": "w/fix-s1", "admission_reserved": True},
              "fix-s2": {"status": "runner_error", "started": 7.0}, "control-s2": {"status": "queued"}}
    (tmp_path / "job-status.json").write_text(json.dumps({"jobs": [dict(j, **status[j["id"]]) for j in batch.jobs]}))
    batch.resume()
    jobs = {j["id"]: j for j in batch.jobs}
    assert jobs["control-s1"]["status"] == "completed" and jobs["fix-s2"]["status"] == "runner_error"
    rerun = jobs["fix-s1"]
    assert rerun["status"] == "queued" and rerun["attempt"] == 1 and "admission_reserved" not in rerun
    assert rerun["previous_attempts"] == [dict(id="fix-s1", arm="fix", seed=1, status="running",
                                              world="w/fix-s1", started=6.0, admission_reserved=True)]
    assert jobs["control-s2"] == {"id": "control-s2", "arm": "control", "seed": 2, "status": "queued"}
    ran = []
    monkeypatch.setattr(batch, "run_job", lambda job, slot: (ran.append(job["id"]), job.update(status="completed")))
    monkeypatch.setattr(batch, "report", lambda: None)
    batch.run(resume=True)
    assert sorted(ran) == ["control-s2", "fix-s1"]
    with pytest.raises(ValueError):
        _batch(tmp_path, seeds=(1, 2)).run()  # a fresh launch still refuses to overwrite a cohort's status


def test_drain_and_idempotent_cuts_replay_without_reserving_slots(tmp_path):
    from tools.laya_batch_state import request_admission
    batch = _batch(tmp_path)
    request_admission(tmp_path, request_id="pause", mode="drain", reason="review")
    batch.apply_requests()
    assert batch.submit(_PendingPool(), batch.jobs[0], 0) is None
    batch.jobs[0].update(status="running", admission_reserved=True)
    request_admission(tmp_path, request_id="cut", mode="cancel_queued", reason="120 job cap")
    request_admission(tmp_path, request_id="cut", mode="cancel_queued", reason="120 job cap")
    batch.apply_requests()
    assert batch.jobs[0]["status"] == "running"
    assert sum(j["status"] == "cancelled_queued" for j in batch.jobs) == 3
    assert len(batch.ledger.events) == 2
    # The event was durable before the current status write: replay repairs it.
    batch.jobs[1]["status"] = "queued"
    batch.apply_requests()
    assert batch.jobs[1]["status"] == "cancelled_queued"
    assert len(batch.ledger.events) == 2
    with pytest.raises(ValueError, match="different content"):
        request_admission(tmp_path, request_id="cut", mode="run", reason="different")
    request_admission(tmp_path, request_id="continue", mode="run", reason="reviewed")
    batch.apply_requests()
    assert batch.admission == "run"


def test_dependencies_wait_for_reconciled_occupancy_without_automatic_adoption(tmp_path):
    batch = _batch(tmp_path)
    predecessor = tmp_path / "previous"
    predecessor.mkdir()
    batch.cfg["depends_on"] = [str(predecessor)]
    for row in (None, {"status": "running"}, {"status": "completed", "admission_reserved": True},
                {"status": "mystery"}):
        if row is not None:
            (predecessor / "job-status.json").write_text(json.dumps({"jobs": [row]}))
        assert batch.submit(_PendingPool(), batch.jobs[0], 0) is None
        assert batch.jobs[0]["status"] == "queued"
    (predecessor / "job-status.json").write_text(json.dumps({"jobs": [{"status": "completed"}]}))
    assert batch.submit(_PendingPool(), batch.jobs[0], 0) is not None
    assert batch.arms["control"]["code"] == "c"


def test_immutable_plan_keeps_cuts_after_manifest_shortening(tmp_path):
    from tools.laya_batch_state import request_admission
    batch = _batch(tmp_path, seeds=(1, 2, 3))
    cuts = [j["id"] for j in batch.jobs if j["seed"] == 3]
    request_admission(tmp_path, request_id="cut", mode="cancel_queued", reason="budget", job_ids=cuts)
    batch.apply_requests()
    batch.save()
    cfg = batch.cfg
    cfg["seeds"] = [1, 2]
    batch.path.write_text(json.dumps(cfg))
    resumed = Batch(batch.path)
    resumed.resume()
    assert len(resumed.jobs) == 6
    assert all(j["status"] == "cancelled_queued" for j in resumed.jobs if j["seed"] == 3)
    resumed.report()
    assert json.loads((tmp_path / "report.json").read_text())["planned_jobs"] == 6


def test_failed_cleanup_keeps_reservation_and_terminal_attempt(tmp_path, monkeypatch):
    from types import SimpleNamespace
    batch = _batch(tmp_path, seeds=(1,))
    (tmp_path / "logs").mkdir()
    batch.arms["control"].update(mods="m")
    job = batch.jobs[0]
    job["admission_reserved"] = True
    def run(cmd, **kwargs):
        if "stop" in cmd:
            raise RuntimeError("cleanup failed")
        return SimpleNamespace(returncode=1)
    monkeypatch.setattr("tools.run_laya_batch.subprocess.run", run)
    batch.run_job(job, 0)
    assert job["status"] == "prepare_failed"
    assert job["admission_reserved"] and "cleanup failed" in job["cleanup_error"]
    assert [e["event"] for e in batch.ledger.events] == ["attempt_started", "attempt_terminal"]
    assert batch.ledger.events[-1]["job"]["cleanup_started"] > 0


def test_worker_process_boundary_records_exit_and_releases_only_after_cleanup(tmp_path, monkeypatch, batch_clock):
    import subprocess
    import sys

    class CooperativeProcess(subprocess.Popen):
        def poll(self):
            return self.wait(timeout=5)

    monkeypatch.setattr(batch_runner, "subprocess", SimpleNamespace(
        run=subprocess.run, Popen=CooperativeProcess, STDOUT=subprocess.STDOUT, DEVNULL=subprocess.DEVNULL,
    ))
    batch = _batch(tmp_path, seeds=(1,))
    (tmp_path / "logs").mkdir()
    batch.arms["control"].update(code=str(tmp_path), mods="m")
    monkeypatch.setattr(batch, "_cmd", lambda arm, action, *args:
                        [sys.executable, "-c", "print('synthetic isolated runner')"])
    job = batch.jobs[0]
    job["admission_reserved"] = True
    batch.run_job(job, 0)
    assert job["status"] == "completed" and job["runner_returncode"] == 0
    assert job["started"] <= job["runner_exited"] <= job["cleanup_started"] <= job["cleanup_completed"]
    assert job["admission_reserved"] is False
    assert batch.ledger.events[-1]["job"]["cleanup_completed"] == job["cleanup_completed"]


def test_supervisor_lock_rejects_a_second_owner(tmp_path):
    from tools.laya_batch_state import file_lock
    batch = _batch(tmp_path)
    with file_lock(tmp_path / ".supervisor.lock"):
        with pytest.raises(BlockingIOError):
            batch.run()


def test_opt_in_ops_recovery_retains_interruption_and_selects_newest_generation(tmp_path):
    batch=_batch(tmp_path,seeds=(1,))
    batch.cfg['ops_checkpoints']=True
    world=tmp_path/'old-world'
    for name,created in [('first',1),('second',2)]:
        folder=world/'checkpoints'/name;folder.mkdir(parents=True)
        (folder/'checkpoint.json').write_text(json.dumps({'version':'laya-ops-checkpoint-v1','created_at':created}))
    jobs=[dict(j) for j in batch.jobs]
    jobs[0].update(status='running',world=str(world),started=1,admission_reserved=True)
    (tmp_path/'job-status.json').write_text(json.dumps({'jobs':jobs}))
    batch.resume()
    recovered=batch.jobs[0]
    assert recovered['resume_bundle']==str(world/'checkpoints/second')
    assert recovered['resume_mode']=='coherent_ops_generation'
    assert recovered['previous_attempts'][0]['world']==str(world)
    assert recovered['attempt']==1


def test_missing_ops_generation_is_explicit_incompatible_not_a_fresh_restart(tmp_path):
    batch=_batch(tmp_path,seeds=(1,));batch.cfg['ops_checkpoints']=True
    jobs=[dict(j) for j in batch.jobs]
    jobs[0].update(status='interrupted',world=str(tmp_path/'world-without-bundle'),started=1)
    (tmp_path/'job-status.json').write_text(json.dumps({'jobs':jobs}))
    batch.resume();batch.report()
    assert batch.jobs[0]['status']=='incompatible_checkpoint'
    assert batch.jobs[0]['previous_attempts'][0]['status']=='interrupted'
    report=json.loads((tmp_path/'report.json').read_text())
    assert report['planned_jobs']==2 and report['statuses']['incompatible_checkpoint']==1


def test_completed_predecessors_cannot_silently_adopt_a_baseline(tmp_path):
    batch=_batch(tmp_path);gate=tmp_path/'baseline.json'
    batch.cfg['baseline_gate']={'path':str(gate),'revision':'incumbent'}
    assert not batch.may_admit() and batch.admission_reason=='baseline_not_settled'
    gate.write_text(json.dumps({'status':'ready','revision':'candidate','evidence':['final-results'],'decided_by':'owner'}))
    assert not batch.may_admit()
    gate.write_text(json.dumps({'status':'ready','revision':'incumbent','evidence':['final-results'],'decided_by':'owner'}))
    assert batch.may_admit()


def test_reliability_counts_crashes_keeps_censored_jobs_and_separates_proxies(tmp_path):
    from tools.laya_cohort_report import metrics
    batch = _batch(tmp_path, seeds=(1, 2, 3))
    control = [j for j in batch.jobs if j["arm"] == "control"]
    control[0].update(status="completed", phases=["C2"], accepted=["C0"], accepted_final=["C0"],
                      c2_latest_checks={"iron_starter_absent": False},
                      recent_typed_outcomes={"steel_seed_site_wait": 20})
    control[1].update(status="runner_error")
    control[2].update(status="not_started_deadline")
    fixed = [j for j in batch.jobs if j["arm"] == "fix"]
    fixed[0].update(status="completed", accepted=["C0", "C2"], accepted_final=["C0", "C2"])
    report = metrics(batch.jobs, batch.cfg["arms"])
    row = report["arms"]["control"]
    assert (row["planned"], row["terminal"], row["strict_c2_ever"], row["acceptance_unknown"]) == (3, 2, 0, 1)
    assert row["c2_failed_checks_jobs"] == {"iron_starter_absent": 1}
    assert row["recent_blocker_jobs"] == {"steel_seed_site_wait": 1}
    assert report["adjacent_pairs"] == [{"old": "control", "new": "fix", "terminal_pairs": 1,
                                          "new_only": 1, "old_only": 0}]
    batch.report()
    assert json.loads((tmp_path / "report.json").read_text())["strict_c2_reliability"]["predicate"] == "c2-v1"
    assert "Strict C2" in (tmp_path / "report.md").read_text()


def test_terminal_summary_reads_actual_checks_and_maintenance_faults(tmp_path):
    (tmp_path / "logs").mkdir()
    (tmp_path / "evidence").mkdir()
    (tmp_path / "logs/laya-runner.log").write_text(LOG + "  LOAN RELEASE FAILED: release_owner_missing\n")
    (tmp_path / "evidence/clean-decisions.jsonl").write_text("broken row\n" + json.dumps({
        "event": "acceptance", "at": "end", "checks": {"C2": {"checks": {"copper_foundation_ready": None,
        "copper_starter_absent": False}}}}) + "\n")
    row = summarize(tmp_path)
    assert row["c2_latest_checks"] == {"copper_foundation_ready": None, "copper_starter_absent": False}
    assert row["c2_checks_at"] == "end"
    assert row["maintenance_failure_events"] == row["malformed_journal_rows"] == 1
    assert row["typed_outcomes"] == {"untyped_stuck": 1}


def test_journal_confirmed_checkpoint_survives_a_crash_without_claiming_final_acceptance(tmp_path):
    (tmp_path / "logs").mkdir()
    (tmp_path / "evidence").mkdir()
    (tmp_path / "logs/laya-runner.log").write_text("+10s OUTCOME: tool_error -- process died\n")
    journal = tmp_path / "evidence/clean-decisions.jsonl"
    journal.write_text(json.dumps({"event": "acceptance", "at": "decision 19",
                                   "statuses": {"C0": "passed", "C2": "passed"},
                                   "fresh": {"C0": "passed", "C2": "passed"}}) + "\n")
    row = summarize(tmp_path)
    assert row["accepted_ever"] == ["C0", "C2"]
    assert row.get("accepted_final") is None
    with journal.open("a") as out:
        out.write(json.dumps({"event": "acceptance", "at": "end", "statuses": {"C2": "passed"},
                              "fresh": {"C0": "passed", "C2": "failed"}}) + "\n")
    row = summarize(tmp_path)
    assert row["accepted_ever"] == ["C0", "C2"] and row["accepted_final"] == ["C0"]


def test_summarize_captures_c5_predicate_versions_and_keeps_missing_versions_unknown(tmp_path):
    (tmp_path / "logs").mkdir()
    (tmp_path / "evidence").mkdir()
    (tmp_path / "logs/laya-runner.log").write_text(
        "+9s SUMMARY: stop=window_timeout decisions=7 failures=0 phases=none accepted=none\n")
    journal = tmp_path / "evidence/clean-decisions.jsonl"
    journal.write_text(json.dumps({"event": "acceptance", "at": "start",
                                   "evidence": {"C5": {"predicate_version": "c5-v1"}}}) + "\n")
    assert summarize(tmp_path)["c5_predicate_version"] == "c5-v1"
    with journal.open("a") as out:
        out.write(json.dumps({"event": "acceptance", "at": "end",
                              "evidence": {"C5": {"predicate_version": "c5-v2"}}}) + "\n")
    row = summarize(tmp_path)
    assert row["c5_predicate_version"] == "c5-v2" and row["c5_predicate_versions"] == ["c5-v1", "c5-v2"]
    journal.write_text(json.dumps({"event": "acceptance", "at": "end"}) + "\n")
    row = summarize(tmp_path)
    assert row["c5_predicate_version"] is None and row["c5_predicate_versions"] == []


def test_report_discloses_c5_versions_and_excludes_unknown_or_unequal_pairs(tmp_path):
    batch = _batch(tmp_path, seeds=(1, 2, 3))
    jobs = {job["id"]: job for job in batch.jobs}
    for seed in (1, 2, 3):
        for arm in ("control", "fix"):
            jobs[f"{arm}-s{seed}"].update(status="completed", accepted=["C5"], accepted_final=["C5"])
    jobs["control-s1"]["c5_predicate_version"] = jobs["fix-s1"]["c5_predicate_version"] = "c5-v2"
    jobs["control-s2"]["c5_predicate_version"], jobs["fix-s2"]["c5_predicate_version"] = "c5-v1", "c5-v2"
    # Seed 3 has acceptance evidence but no version: historical rows stay unknown, never assumed c5-v1.

    batch.report()

    report = json.loads((tmp_path / "report.json").read_text())
    assert report["version"] == "laya-batch-report-v3" and "strict_c2_reliability" in report
    assert report["c5_predicate_versions"]["control"] == {
        "planned": 3, "observed": 2, "unknown": 1, "versions": {"c5-v1": 1, "c5-v2": 1}}
    assert report["c5_predicate_versions"]["fix"] == {
        "planned": 3, "observed": 2, "unknown": 1, "versions": {"c5-v2": 2}}
    pair = report["paired"]["fix_vs_control"]["legacy_deterministic"]
    assert pair["C5_ever"] == {"observed_pairs": 1, "new_only": 0, "old_only": 0, "version_excluded_pairs": 2}
    assert pair["C5_final"] == {"observed_pairs": 1, "new_only": 0, "old_only": 0, "version_excluded_pairs": 2}
    assert pair["C2_ever"] == {"observed_pairs": 3, "new_only": 0, "old_only": 0}
    markdown = (tmp_path / "report.md").read_text()
    assert "C5 predicate versions" in markdown and "control: 2/3 observed" in markdown
    assert "fix: 2/3 observed" in markdown and "C5 version-excluded seed pairs" in markdown


def test_all_unknown_or_malformed_journal_rows_cannot_erase_a_summary_pass(tmp_path):
    (tmp_path / "logs").mkdir()
    (tmp_path / "evidence").mkdir()
    (tmp_path / "logs/laya-runner.log").write_text(
        "+9s SUMMARY: stop=stalled decisions=3 failures=0 phases=C0 accepted=C0,C2 accepted_final=C0\n")
    (tmp_path / "evidence/clean-decisions.jsonl").write_text(
        "broken row\n" + json.dumps({"event": "acceptance", "at": "decision 2",
                                     "statuses": {"C0": "unknown", "C2": "unknown"},
                                     "fresh": {"C0": "unknown", "C2": "unknown"}}) + "\n")
    row = summarize(tmp_path)
    assert row["accepted"] == row["accepted_ever"] == ["C0", "C2"]
    assert row["accepted_final"] == ["C0"] and row["malformed_journal_rows"] == 1


def test_journal_only_without_a_runner_summary_retains_acceptance(tmp_path):
    (tmp_path / "logs").mkdir()
    (tmp_path / "evidence").mkdir()
    (tmp_path / "logs/laya-runner.log").write_text("+10s OUTCOME: tool_error -- process died\n")
    (tmp_path / "evidence/clean-decisions.jsonl").write_text(json.dumps(
        {"event": "acceptance", "at": "decision 4", "statuses": {"C0": "passed"}}) + "\n")
    row = summarize(tmp_path)
    assert row["accepted_ever"] == ["C0"] and row["accepted_final"] is None
    assert row["typed_outcomes"] == {"tool_error": 1}


def test_journal_only_without_a_runner_log_retains_acceptance_without_inventing_final(tmp_path):
    (tmp_path / "evidence").mkdir()
    (tmp_path / "evidence/clean-decisions.jsonl").write_text(json.dumps(
        {"event": "acceptance", "at": "decision 4", "statuses": {"C0": "passed", "C2": "passed"}}) + "\n")
    row = summarize(tmp_path)
    assert row["runner_stop"] is None and row["accepted_ever"] == ["C0", "C2"]
    assert row["accepted_final"] is None and row["outcome_observations"] == 0
