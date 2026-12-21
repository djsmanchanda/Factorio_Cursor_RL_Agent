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
        "state": "ready", "closeout_owner": "t3:owner", "planned_jobs": 2, "spec_sha256": sha(root / "regression.json"),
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
    assert hook.scan(cohort.parent, state, legacy, "test-t3")["ready"] == []
    status["jobs"][0].update(cleanup_completed=True, admission_reserved=False)
    write(cohort / "job-status.json", status)
    assert hook.scan(cohort.parent, state, legacy, "test-t3", dry_run=True)["ready"] == [cohort.name]
    assert transport == []
    assert hook.scan(cohort.parent, state, legacy, "test-t3")["sent"] == [cohort.name]
    assert hook.scan(cohort.parent, state, legacy, "test-t3")["sent"] == []
    event = hook.read(state)["events"][cohort.name]["event"]
    assert transport == [f"Laya cohort laya-test finished. All 2 planned jobs are terminal "
                         f"and cleanup is verified.\nEvent {event['id']}"]
    assert hook.read(state)["events"][cohort.name]["acknowledgment"]["runId"] == "r1"


def test_arm_cutoff_legacy_ledger_and_uncertain_delivery(cohort, transport, monkeypatch):
    state, legacy = cohort.parent / "state.json", cohort.parent / "legacy.json"
    write(state, {"armed_at_ns": (cohort / "job-status.json").stat().st_mtime_ns + 1, "events": {}})
    write(legacy, {"notified": [cohort.name]})
    assert hook.scan(cohort.parent, state, legacy, "test-t3")["ready"] == []
    write(legacy, {"notified": []})
    assert hook.scan(cohort.parent, state, legacy, "test-t3")["ready"] == []
    write(state, {"armed_at_ns": 0, "events": {}})
    write(legacy, {"notified": [cohort.name]})
    assert hook.scan(cohort.parent, state, legacy, "test-t3")["ready"] == []
    write(legacy, {"notified": []})

    def timed_out(*_):
        raise subprocess.TimeoutExpired("test-t3", 30)

    monkeypatch.setattr(hook, "t3_send", timed_out)
    assert hook.scan(cohort.parent, state, legacy, "test-t3")["uncertain"] == [cohort.name]
    assert hook.scan(cohort.parent, state, legacy, "test-t3")["ready"] == []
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


def test_missing_owner_pending_then_pinned_registration_without_refreeze(cohort, transport):
    state, legacy = cohort.parent / "state.json", cohort.parent / "legacy.json"
    public = cohort.parent / "closeout.json"
    write(state, {"armed_at_ns": 0, "events": {}})
    write(legacy, {"notified": []})
    freeze = cohort / "freeze.json"
    write(freeze, {**hook.read(freeze), "closeout_owner": None})
    digest = sha(freeze)
    args = cohort.parent, state, legacy, "test-t3"
    assert hook.scan(*args, dashboard_status=public)["pending"][cohort.name] == "owner required"
    alert = hook.read(public)["alerts"][cohort.name]
    assert set(alert) == {"delivery", "reason", "id"} and alert["delivery"] == "pending"
    assert not transport
    hook.register(cohort.parent, state, cohort.name, "t3:owner")
    assert sha(freeze) == digest
    assert hook.scan(*args, dashboard_status=public)["sent"] == [cohort.name]
    assert not hook.read(public)["alerts"]
    assert alert["id"] in transport[0]
    with pytest.raises(ValueError, match="attempted"):
        hook.register(cohort.parent, state, cohort.name, "t3:other")


@pytest.mark.parametrize("provider,instance", [("codex", "codex"), ("claude", "claudeAgent"),
                                               ("opencode", "opencode"), ("t3", "custom")])
def test_provider_requires_verified_t3_inbox(monkeypatch, provider, instance):
    record = {"threadId": "abc", "providerInstanceId": instance, "link": "https://app.t3.codes/threads/env/abc"}
    monkeypatch.setattr(hook.subprocess, "run", lambda *a, **kw:
                        subprocess.CompletedProcess([], 0, json.dumps({"thread": record})))
    ref = provider + ":abc"
    assert hook.destination("t3", ref) == "abc"
    assert hook.destination("t3", record["link"]) == "abc"
    assert hook.destination("t3", "t3-thread://v2/env/abc") == "abc"
    assert hook.destination("t3", "t3-context://v1/thread/thread_abc") == "abc"
    for invalid in ("https://app.t3.codes/threads/other/abc", "t3:wrong", "t3:--help"):
        with pytest.raises(ValueError):
            hook.destination("t3", invalid)
    if provider != "t3":
        record["providerInstanceId"] = "different"
        with pytest.raises(ValueError, match="provider"):
            hook.destination("t3", ref)
    for key, value in (("pendingRequestCount", 1), ("archived", True), ("status", "waiting"),
                       ("readOnly", True), ("relationshipToParent", "subagent")):
        record[key] = value
        with pytest.raises(ValueError, match="receive"):
            hook.destination("t3", "t3:abc")
        record.pop(key)


def test_retired_owner_blocked_and_no_ambient_sender_fallback(cohort, monkeypatch, transport):
    from tools.laya_cohort_owner import RETIRED, capture_owner
    monkeypatch.delenv("T3CODE_THREAD_ID", raising=False)
    monkeypatch.delenv("LAYA_CLOSEOUT_OWNER", raising=False)
    with pytest.raises(ValueError, match="responsible thread"):
        capture_owner()
    monkeypatch.setenv("T3CODE_THREAD_ID", "owner")
    assert capture_owner("claude:other") == "claude:other"
    with pytest.raises(ValueError, match="retired"):
        capture_owner("t3:" + RETIRED)
    freeze = cohort / "freeze.json"
    write(freeze, {**hook.read(freeze), "closeout_owner": "codex:" + RETIRED})
    state, legacy = cohort.parent / "state.json", cohort.parent / "legacy.json"
    write(state, {"armed_at_ns": 0, "events": {}})
    write(legacy, {"notified": []})
    assert cohort.name in hook.scan(cohort.parent, state, legacy, "test-t3")["pending"]
    assert not transport


def test_unavailable_owner_retries_but_ambiguous_send_needs_exact_reconciliation(cohort, monkeypatch, transport):
    state, legacy = cohort.parent / "state.json", cohort.parent / "legacy.json"
    write(state, {"armed_at_ns": 0, "events": {}})
    write(legacy, {"notified": []})
    args = cohort.parent, state, legacy, "test-t3"
    with monkeypatch.context() as m:
        def offline(*args):
            raise FileNotFoundError()
        m.setattr(hook, "destination", offline)
        assert cohort.name in hook.scan(*args)["pending"]
    with monkeypatch.context() as m:
        def ambiguous(*args):
            assert hook.read(state)["events"][cohort.name]["delivery"] == "uncertain"
            raise ValueError("bad acknowledgment")
        m.setattr(hook, "t3_send", ambiguous)
        assert hook.scan(*args)["uncertain"] == [cohort.name]
    event_id = hook.read(state)["events"][cohort.name]["event"]["id"]
    assert not hook.scan(*args)["sent"] and not transport
    with pytest.raises(ValueError):
        hook.reconcile(state, cohort.name, "wrong", "not-sent")
    hook.reconcile(state, cohort.name, event_id, "not-sent")
    assert hook.scan(*args)["sent"] == [cohort.name]
    assert event_id in transport[0] and not hook.scan(*args)["sent"]


def test_registration_does_not_transfer_to_replaced_freeze(cohort, transport):
    state, legacy = cohort.parent / "state.json", cohort.parent / "legacy.json"
    write(state, {"armed_at_ns": 0, "events": {}})
    write(legacy, {"notified": []})
    hook.register(cohort.parent, state, cohort.name, "t3:owner")
    freeze = cohort / "freeze.json"
    write(freeze, {**hook.read(freeze), "revision": "replacement"})
    result = hook.scan(cohort.parent, state, legacy, "test-t3")
    assert cohort.name in result["errors"] and not transport


def test_multiple_cohorts_notify_only_their_initiating_threads(cohort, transport, monkeypatch):
    import shutil

    state, legacy = cohort.parent / "state.json", cohort.parent / "legacy.json"
    write(state, {"armed_at_ns": 0, "events": {}})
    write(legacy, {"notified": []})
    other = cohort.parent / "second-suite"
    shutil.copytree(cohort, other)
    write(other / "regression.json", {"name": other.name})
    write(other / "freeze.json", {**hook.read(other / "freeze.json"), "closeout_owner": "t3:other",
                                  "spec_sha256": sha(other / "regression.json")})
    status = hook.read(other / "job-status.json")
    status["name"] = other.name
    status["jobs"][0].update(status="cancelled", termination_cause="campaign_deadline_unstarted",
                             world=None, cleanup_completed=False)
    write(other / "job-status.json", status)
    waiting = True
    sent = []

    def run(cmd, **kwargs):
        if cmd[0] == "systemctl":
            return subprocess.CompletedProcess(cmd, 0, "inactive\n")
        if cmd[2] == "show":
            record = {"threadId": cmd[-1], "pendingRequestCount": int(waiting and cmd[-1] == "owner")}
            return subprocess.CompletedProcess(cmd, 0, json.dumps({"thread": record}))
        sent.append((cmd[-2], kwargs["input"].split()[2]))
        return subprocess.CompletedProcess(cmd, 0, json.dumps({"threadId": cmd[-2]}))

    monkeypatch.setattr(hook.subprocess, "run", run)
    monkeypatch.setenv("T3CODE_THREAD_ID", "unrelated-controller")
    args = cohort.parent, state, legacy, "test-t3"
    assert hook.scan(*args)["sent"] == [other.name]
    waiting = False
    assert hook.scan(*args)["sent"] == [cohort.name]
    assert not hook.scan(*args)["sent"]
    assert sent == [("other", other.name), ("owner", cohort.name)]
