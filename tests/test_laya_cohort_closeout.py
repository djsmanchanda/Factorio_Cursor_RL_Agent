# Path: tests/test_laya_cohort_closeout.py | Purpose: Protect the controller wake and evidence receipt boundaries.
import json
import subprocess

import pytest

from tools import laya_cohort_closeout as hook
from tools.laya_evidence_receipt import validate
from tools.laya_regression_scheduler import sha


def write(path, data):
    path.write_text(json.dumps(data))


@pytest.fixture
def cohort(tmp_path):
    root = tmp_path / "laya-test"
    root.mkdir()
    write(root / "regression.json", {"name": root.name})
    write(root / "freeze.json", {
        "state": "ready", "planned_jobs": 2, "spec_sha256": sha(root / "regression.json"),
    })
    planned = [{"id": "a", "arm": "control"}, {"id": "b", "arm": "treatment"}]
    write(root / "planned-jobs.json", {"jobs": planned})
    for job in planned:
        world = root / job["id"]
        world.mkdir()
        write(world / "manifest.json", {"game_port": 1, "rcon_port": 2})
        job.update(status="completed", admission_reserved=False, cleanup_completed=True, world=str(world))
    write(root / "job-status.json", {"name": root.name, "jobs": planned})
    return root


@pytest.fixture
def transport(monkeypatch):
    messages = []

    def fake_run(args, **kwargs):
        if args[0] == "systemctl":
            return subprocess.CompletedProcess(args, 0, "inactive\n")
        if args[2] == "show":
            return subprocess.CompletedProcess(args, 0, '{"thread":{"threadId":"owner"}}')
        assert args[:5] == ["test-t3", "thread", "send", "--json", "owner"]
        messages.append(kwargs["input"])
        return subprocess.CompletedProcess(args, 0, '{"threadId":"owner","runId":"r1"}')

    monkeypatch.setattr(hook.subprocess, "run", fake_run)
    monkeypatch.setattr("tools.laya_regression_scheduler.ports_free", lambda *_: True)
    return messages


def test_wait_for_cleanup_then_send_once(cohort, transport):
    state, legacy = cohort.parent / "state.json", cohort.parent / "legacy.json"
    write(state, {"armed_at_ns": 0, "events": {}})
    write(legacy, {"notified": []})
    status = hook.read(cohort / "job-status.json")
    status["jobs"][0].update(cleanup_completed=False, admission_reserved=True)
    write(cohort / "job-status.json", status)
    assert hook.scan(cohort.parent, state, legacy, "test-t3", "owner")["ready"] == []
    status["jobs"][0].update(cleanup_completed=True, admission_reserved=False)
    write(cohort / "job-status.json", status)
    assert hook.scan(cohort.parent, state, legacy, "test-t3", "owner", dry_run=True)["ready"] == [cohort.name]
    assert transport == []
    assert hook.scan(cohort.parent, state, legacy, "test-t3", "owner")["sent"] == [cohort.name]
    assert hook.scan(cohort.parent, state, legacy, "test-t3", "owner")["sent"] == []
    assert len(transport) == 1 and "first material issue" in transport[0]
    assert hook.read(state)["events"][cohort.name]["acknowledgment"]["runId"] == "r1"


def test_arm_cutoff_legacy_ledger_and_uncertain_delivery(cohort, transport, monkeypatch):
    state, legacy = cohort.parent / "state.json", cohort.parent / "legacy.json"
    write(state, {"armed_at_ns": (cohort / "job-status.json").stat().st_mtime_ns + 1, "events": {}})
    write(legacy, {"notified": [cohort.name]})
    assert hook.scan(cohort.parent, state, legacy, "test-t3", "owner")["ready"] == []
    write(legacy, {"notified": []})
    assert hook.scan(cohort.parent, state, legacy, "test-t3", "owner")["ready"] == []
    write(state, {"armed_at_ns": 0, "events": {}})
    write(legacy, {"notified": [cohort.name]})
    assert hook.scan(cohort.parent, state, legacy, "test-t3", "owner")["ready"] == []
    write(legacy, {"notified": []})

    def timed_out(*_):
        raise subprocess.TimeoutExpired("test-t3", 30)

    monkeypatch.setattr(hook, "t3_send", timed_out)
    assert hook.scan(cohort.parent, state, legacy, "test-t3", "owner")["uncertain"] == [cohort.name]
    assert hook.scan(cohort.parent, state, legacy, "test-t3", "owner")["ready"] == []
    assert hook.read(state)["events"][cohort.name]["delivery"] == "uncertain"


def test_closeout_rejects_mixed_plan_and_skips_unstarted_cohort(cohort, transport):
    path = cohort / "job-status.json"
    status = hook.read(path)
    status["jobs"][0]["arm"] = "treatment"
    write(path, status)
    with pytest.raises(ValueError, match="identities or arms"):
        hook.closeout(cohort)
    status["jobs"][0]["arm"] = "control"
    for row in status["jobs"]:
        row.update(status="cancelled_before_start", world=None)
    write(path, status)
    assert hook.closeout(cohort) is None


def test_receipt_binds_files_and_validates_denominator(cohort):
    repo = cohort.parent

    def ref(name):
        path = cohort / name
        return {"path": str(path.relative_to(repo)), "sha256": sha(path)}

    receipt = {
        "version": 1, "outcome": "complete", "host": "miniship", "owner": "A", "runtime": "disposable",
        "finding": "complete", "next_action": "review", "evidence_level": "matched_cohort",
        "source": {"freeze": ref("freeze.json"), "status": ref("job-status.json")},
        "checks": [{"description": "plan", "result": "observed", "artifact": ref("planned-jobs.json")}],
        "metrics": [{"name": "C2", "measurement": "strict_earned", "predicate": "c2-v1",
                     "numerator": 0, "denominator": 1}],
    }
    validate(repo, receipt)
    receipt["metrics"][0]["denominator"] = 0
    with pytest.raises(ValueError, match="denominator"):
        validate(repo, receipt)
    receipt["metrics"][0]["denominator"] = 1
    (cohort / "planned-jobs.json").write_text("[]")
    with pytest.raises(ValueError, match="hash mismatch"):
        validate(repo, receipt)
