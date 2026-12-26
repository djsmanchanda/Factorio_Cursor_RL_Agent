# Path: tests/test_forge_cohort.py | Purpose: Exercise cohort collection with complete, interrupted and missing game logs.
import importlib.util
import json
import os
from pathlib import Path
import shutil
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


def test_frozen_worker_auto_sizes_and_keeps_failed_arms(tmp_path):
    source = ROOT / "forge"
    code = tmp_path / "forge"
    (code / "belt").mkdir(parents=True)
    for name in ("cohort.py", "forge.py"):
        shutil.copy(source / name, code)
    # Keep the real sweep and fake engine independent of host memory and processes.
    with (code / "forge.py").open("a") as module:
        module.write("\ncapacity = lambda: True\n")
    (tmp_path / "saves").mkdir()
    (tmp_path / "saves/mod_playground.zip").touch()
    (tmp_path / "arms.json").write_text('{"good": {}, "bad": {"fail": true}}')
    engine = tmp_path / "runtime/bin/x64/factorio"
    engine.parent.mkdir(parents=True)
    engine.write_text("""#!/bin/sh
case "$PWD" in *-bad) exit 3;; esac
mkdir script-output
echo '{"event":"report","tick":9,"queue":2,"built":{"belt":7}}' > script-output/forge.jsonl
""")
    engine.chmod(0o755)
    subprocess.run([sys.executable, code / "cohort.py", "trial", "-", "--work", "--mode", "single"],
                   env={**os.environ, "FORGE_LAB": str(tmp_path)}, check=True, timeout=15)
    output = json.loads((tmp_path / "cohorts/trial.json").read_text())
    assert output["trial-good"]["end"] == 9 and output["trial-good"]["built"] == 7
    assert output["trial-bad"]["code"] == 3 and output["trial-bad"]["end"] is None


@pytest.fixture
def trial(tmp_path, monkeypatch):
    monkeypatch.setattr(cohort, "LAB", tmp_path)
    (tmp_path / "cohorts").mkdir()
    arms = tmp_path / "input.json"
    arms.write_text('{"one": {}, "two": {}}')
    return SimpleNamespace(name="trial", host="", arms=str(arms), ticks=100, workers=2,
                           mode="many", mod="belt", deadline=120)


@pytest.mark.parametrize("host", ["", "remote"])
@pytest.mark.parametrize("existing", ["code/trial/arms.json", "cohorts/trial.json"])
def test_launch_refuses_owned_name_before_copy(trial, tmp_path, monkeypatch, host, existing):
    trial.host = host
    lab = tmp_path / "forge-lab" if host else tmp_path
    old = lab / existing
    old.parent.mkdir(parents=True, exist_ok=True)
    old.write_text("untouched")

    def shell(target, cmd):
        assert target == host and "systemd" not in cmd
        return subprocess.run(["bash", "-c", cmd], cwd=tmp_path, capture_output=True, text=True)

    monkeypatch.setattr(cohort, "sh", shell)
    monkeypatch.setattr(cohort, "subprocess", SimpleNamespace(run=lambda *a, **kw: pytest.fail("copied inputs")))
    with pytest.raises(SystemExit, match="trial"):
        cohort.launch(trial)
    assert old.read_text() == "untouched"


def test_worker_never_publishes_an_interrupted_sweep(trial, tmp_path, monkeypatch):
    monkeypatch.setattr(cohort, "ROOT", tmp_path)
    monkeypatch.setattr(sys, "path", sys.path.copy())
    monkeypatch.setitem(sys.modules, "forge", runner)
    monkeypatch.setattr(runner, "LAB", tmp_path)
    shutil.copy(trial.arms, tmp_path / "arms.json")

    def interrupted(*args, **kwargs):
        yield {"name": "trial-one", "code": 0, "wall": 1, "dir": tmp_path, "error": ""}
        raise RuntimeError("interrupted")

    monkeypatch.setattr(runner, "sweep", interrupted)
    with pytest.raises(RuntimeError, match="interrupted"):
        cohort.work("trial", 100, 2, "belt", 120)
    assert not (tmp_path / "cohorts/trial.json").exists()
    assert "trial-one" in json.loads((tmp_path / "cohorts/trial.partial").read_text())


def results():
    return {name: {"cfg": {}, "code": code, "wall": 1, "error": "", **cohort.summary([])}
            for name, code in [("trial-one", 0), ("trial-two", 3)]}


@pytest.mark.parametrize("state,rc,problem", [
    ("failed", 3, "failed"), ("", 255, "disconnected"), ("inactive", 3, "missing"),
    ("inactive", 3, "partial"), ("inactive", 3, "different config"), ("inactive", 3, "missing field"),
])
def test_wait_rejects_failed_or_incomplete_results(trial, tmp_path, monkeypatch, capsys, state, rc, problem):
    (tmp_path / "code/trial").mkdir(parents=True)
    shutil.copy(trial.arms, tmp_path / "code/trial/arms.json")
    out = results()
    if problem == "partial":
        del out["trial-two"]
    if problem == "different config":
        out["trial-two"]["cfg"] = {"old": True}
    if problem == "missing field":
        del out["trial-two"]["code"]
    if problem != "missing":
        (tmp_path / "cohorts/trial.json").write_text(json.dumps(out))
    monkeypatch.setattr(cohort, "sh", lambda *a: subprocess.CompletedProcess([], rc, state, problem))
    with pytest.raises(SystemExit, match="trial"):
        cohort.wait(trial)
    assert not capsys.readouterr().out


def test_wait_for_collected_unit_counts_crashes(trial, tmp_path, monkeypatch, capsys):
    (tmp_path / "code/trial").mkdir(parents=True)
    shutil.copy(trial.arms, tmp_path / "code/trial/arms.json")
    (tmp_path / "cohorts/trial.json").write_text(json.dumps(results()))
    states = iter([("activating", 3), ("active", 0), ("inactive", 3)])
    pauses = []
    monkeypatch.setattr(cohort.time, "sleep", pauses.append)

    def status(*args):
        state, rc = next(states)
        return subprocess.CompletedProcess([], rc, state, "")

    monkeypatch.setattr(cohort, "sh", status)
    cohort.wait(trial)
    assert len(pauses) == 2
    assert "trial-two exit 3" in capsys.readouterr().out


@pytest.mark.parametrize("failure", ["summary", "logs", "conflict", "stale-log", "stale-crash", None])
def test_remote_wait_only_publishes_fresh_complete_results(trial, tmp_path, monkeypatch, capsys, failure):
    trial.host = "remote"
    remote = tmp_path / "forge-lab"
    (remote / "code/trial").mkdir(parents=True)
    shutil.copy(trial.arms, remote / "code/trial/arms.json")
    (remote / "cohorts").mkdir()
    (remote / "cohorts/trial.json").write_text(json.dumps(results()))
    log = remote / "runs/trial-one/script-output/forge.jsonl"
    log.parent.mkdir(parents=True)
    log.write_text("log")
    local = tmp_path / "cohorts/trial.json"
    if failure in ("summary", "conflict"):
        local.write_text("stale")

    if failure in ("stale-log", "stale-crash"):
        arm = "one" if failure == "stale-log" else "two"
        old = tmp_path / f"runs/trial-{arm}/script-output/forge.jsonl"
        old.parent.mkdir(parents=True)
        old.write_text("old")

    def transfer(cmd, **kwargs):
        assert cmd[0] == "rsync"
        if failure == ("logs" if any("runs/" in s for s in cmd) else "summary"):
            raise subprocess.CalledProcessError(23, cmd)
        # Exercise rsync's actual path and filter semantics against the temporary tree.
        return subprocess.run([s.removeprefix("remote:") for s in cmd], cwd=tmp_path, **kwargs)

    monkeypatch.setattr(cohort, "subprocess", SimpleNamespace(run=transfer, CalledProcessError=subprocess.CalledProcessError))
    monkeypatch.setattr(cohort, "sh", lambda *a: subprocess.CompletedProcess([], 3, "inactive", ""))
    if failure:
        with pytest.raises(SystemExit, match="trial"):
            cohort.wait(trial)
        assert not capsys.readouterr().out
        if failure in ("stale-log", "stale-crash"):
            assert old.read_text() == "old"
            assert not local.exists()
        elif failure == "logs":
            assert not local.exists()
        else:
            assert local.read_text() == "stale"
    else:
        cohort.wait(trial)
        cohort.wait(trial)  # A second --wait may collect the same immutable result.
        assert json.loads(local.read_text()) == results()
        assert (tmp_path / "runs/trial-one/script-output/forge.jsonl").read_text() == "log"
        assert "trial-two exit 3" in capsys.readouterr().out
