# Path: tests/test_forge_cohort.py | Purpose: Exercise cohort collection with complete, interrupted and missing game logs.
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]


def load_script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "forge" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


cohort = load_script("cohort")
runner = load_script("forge")


def test_stream_complete_records_only(tmp_path):
    assert runner.rows(tmp_path) == []
    assert cohort.summary(iter(())) == {"milestones": {}, "end": None, "built": 0, "queue": None}
    path = tmp_path / "script-output/forge.jsonl"
    path.parent.mkdir()
    records = [{"event": "report", "tick": 1}, {"event": "milestone", "name": "blue", "tick": 2},
               {"event": "report", "tick": 3, "built": {"a": 2, "b": 3}, "queue": 7},
               {"event": "milestone", "name": "blue", "tick": 4}]
    path.write_bytes(b"".join(json.dumps(r).encode() + b"\n" for r in records) + b'{"event":"\xc3')
    assert runner.rows(tmp_path) == records
    assert cohort.summary(runner.iter_rows(tmp_path)) == {"milestones": {"blue": 4}, "end": 3, "built": 5, "queue": 7}
    path.write_bytes(b"bad\n")
    with pytest.raises(json.JSONDecodeError):
        list(runner.iter_rows(tmp_path))


def test_frozen_cohort_has_unique_identity_and_keeps_failed_arms(tmp_path):
    env = {**os.environ, "FORGE_LAB": str(tmp_path)}
    arms = tmp_path / "arms.json"
    arms.write_text('{"good": {}, "bad": {"fail": true}}')
    cmd = [sys.executable, ROOT / "forge/cohort.py", "trial", arms, "--mode", "single",
           "--submit-only", "--owner", "test-agent"]
    subprocess.run(cmd, env=env, check=True)
    frozen = tmp_path / "code/trial/freeze.json"
    data = frozen.read_bytes()
    assert subprocess.run(cmd, env=env, capture_output=True).returncode != 0
    assert data == frozen.read_bytes()
    for key, code in (("good", 0), ("bad", 3)):
        d = tmp_path / "runs" / ("trial-" + key)
        job = json.loads((d / "job.json").read_text())
        assert job["mode"] == "single" and job["origin"]["owner"] == "test-agent"
        assert job["origin"]["commit"] == subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        (d / "result.json").write_text(json.dumps(dict(code=code, state="failed" if code else "done",
                                                    error="", wall=1, ticket=job["ticket"])))
    wait = [sys.executable, ROOT / "forge/cohort.py", "trial", "--wait"]
    assert subprocess.run(wait, env=env).returncode == 1
    result = json.loads((tmp_path / "cohorts/trial.json").read_text())
    assert result["trial-good"]["state"] == "done" and result["trial-bad"]["code"] == 3


def test_interrupted_collection_keeps_partial_and_conflicting_results(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "forge", runner)
    monkeypatch.setattr(cohort, "ROOT", tmp_path)
    monkeypatch.setattr(cohort, "LAB", tmp_path)
    monkeypatch.setattr(runner, "worker_ready", lambda: False)
    (tmp_path / "freeze.json").write_text(json.dumps(dict(name="group", arms=dict(a={}, b={}), origin={})))
    (tmp_path / "submitted.json").write_text(json.dumps({"group-a": {"ticket": "1"}, "group-b": {"ticket": "2"}}))
    final = tmp_path / "cohorts/group.json"
    for i, arm in enumerate(("a", "b"), 1):
        d = tmp_path / "runs" / ("group-" + arm)
        d.mkdir(parents=True)
        (d / "result.json").write_text(json.dumps(dict(ticket=str(i), code=0, state="done", wall=2, error="")))
        if i == 1:
            with pytest.raises(RuntimeError, match="offline"):
                cohort.collect("group")
            assert not final.exists()
            assert set(json.loads(final.with_suffix(".partial").read_text())) == {"group-a"}
    final.write_text("{}")
    with pytest.raises(RuntimeError, match="conflicting"):
        cohort.collect("group")
    assert final.read_text() == "{}"


def test_remote_results_cannot_overlay_a_local_run(tmp_path, monkeypatch):
    import shutil
    if not shutil.which("rsync"):
        pytest.skip("requires rsync")
    remote = tmp_path / "forge-lab"
    local = tmp_path / "local"
    code = remote / "code/group"
    code.mkdir(parents=True)
    (code / "freeze.json").write_text(json.dumps(dict(name="group", arms=dict(a={}), origin={})))
    (code / "submitted.json").write_text(json.dumps({"group-a": {"ticket": "1"}}))
    (remote / "cohorts").mkdir()
    (remote / "cohorts/group.json").write_text(json.dumps({"group-a": dict(cfg={}, ticket="1", origin={}, state="done", code=0, wall=1, error="", **cohort.summary([]))}))
    for lab, ticket in [(remote, "1"), (local, "other")]:
        d = lab / "runs/group-a"
        d.mkdir(parents=True)
        (d / "result.json").write_text(json.dumps(dict(ticket=ticket)))
    def transfer(args, **kwargs):
        return subprocess.run([s.removeprefix("remote:") for s in args], cwd=tmp_path, **kwargs)
    monkeypatch.setattr(cohort, "subprocess", SimpleNamespace(run=transfer))
    monkeypatch.setattr(cohort, "LAB", local)
    with pytest.raises(ValueError, match="conflicting local run"):
        cohort.retrieve("remote", "group")
    assert "other" in (local / "runs/group-a/result.json").read_text()
    assert not (local / "cohorts/group.json").exists()
    monkeypatch.setattr(cohort, "LAB", tmp_path / "fresh")
    assert cohort.retrieve("remote", "group") == cohort.retrieve("remote", "group")
    stale = cohort.LAB / "runs/group-a/script-output/forge.jsonl"
    stale.parent.mkdir()
    stale.write_text("unrelated")
    with pytest.raises(ValueError, match="conflicting local run"):
        cohort.retrieve("remote", "group")


@pytest.mark.parametrize("host", ["", "remote"])
@pytest.mark.parametrize("existing", ["code/trial/arms.json", "cohorts/trial.json", "cohorts/trial.partial"])
def test_launch_refuses_owned_name_before_copy(tmp_path, monkeypatch, host, existing):
    monkeypatch.setitem(sys.modules, "forge", runner)
    monkeypatch.setattr(cohort, "LAB", tmp_path)
    monkeypatch.setattr(runner, "provenance", lambda *args: {})
    arms = tmp_path / "input.json"
    arms.write_text('{"one": {}, "two": {}}')
    trial = SimpleNamespace(name="trial", host=host, arms=str(arms), ticks=100, workers=2,
                            mode="many", mod="belt", deadline=120, owner="test")
    old = (tmp_path / "forge-lab" if host else tmp_path) / existing
    old.parent.mkdir(parents=True, exist_ok=True)
    old.write_text("untouched")

    def shell(target, cmd):
        assert target == host
        subprocess.run(["bash", "-c", cmd], cwd=tmp_path, capture_output=True, check=True)

    monkeypatch.setattr(cohort, "remote", shell)
    monkeypatch.setattr(cohort, "subprocess", SimpleNamespace(run=lambda *a, **kw: pytest.fail("copied inputs")))
    with pytest.raises((FileExistsError, subprocess.CalledProcessError)):
        cohort.launch(trial)
    assert old.read_text() == "untouched"


@pytest.mark.parametrize("bad", ["partial", "cfg", "origin", "ticket", "missing code"])
def test_reject_incomplete_or_stale_arms(tmp_path, bad):
    code = tmp_path / "code/trial"
    code.mkdir(parents=True)
    (code / "freeze.json").write_text(json.dumps(dict(name="trial", arms=dict(one={}), origin={})))
    (code / "submitted.json").write_text(json.dumps({"trial-one": dict(ticket="1")}))
    results = tmp_path / "cohorts/trial.json"
    results.parent.mkdir()
    row = dict(cfg={}, ticket="1", origin={}, code=0, state="done", wall=1, error="", **cohort.summary([]))
    if bad == "missing code":
        del row["code"]
    elif bad != "partial":
        row[bad] = "stale"
    results.write_text(json.dumps({} if bad == "partial" else {"trial-one": row}))
    with pytest.raises(ValueError):
        cohort.read_results(tmp_path, "trial")
