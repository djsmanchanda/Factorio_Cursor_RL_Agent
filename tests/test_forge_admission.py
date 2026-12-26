# Path: tests/test_forge_admission.py | Purpose: Protect RAM reservations and cooperation between direct and queued games.
from concurrent.futures import ThreadPoolExecutor
import fcntl
import importlib.util
import json
import os
import shutil
import subprocess
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest


def load(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).parents[1] / "forge" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def runner(tmp_path, monkeypatch):
    module = load("forge")
    monkeypatch.setattr(module, "LAB", tmp_path)
    monkeypatch.setitem(sys.modules, "forge", module)
    (tmp_path / "fifo").mkdir()
    return module


def test_reserve_growth_without_double_charging_resident_pages(runner, tmp_path, monkeypatch):
    (tmp_path / "game_gib").write_text("4")
    proc = tmp_path / "proc"
    for pid, exe, mib in [(1, tmp_path, 512), (2, tmp_path, 5000), (3, "/another", 64)]:
        entry = proc / str(pid)
        entry.mkdir(parents=True)
        (entry / "comm").write_text("factorio\n")
        (entry / "cmdline").write_bytes(f"{exe}/runtime/bin/x64/factorio\0-c\0".encode())
        (entry / "status").write_text(f"RssAnon: {mib * 1024} kB\n")
    monkeypatch.setattr(runner, "Path", lambda name: proc if name == "/proc" else Path(name))
    assert runner.game_load(4) == (3, 2, 3.5)
    monkeypatch.setattr(runner, "available", lambda: 10.4)
    assert runner.capacity(6, 8) is None
    monkeypatch.setattr(runner, "available", lambda: 10.5)
    assert runner.capacity(6, 8) == (3, 10.5)
    assert runner.capacity(3, 8) is None
    assert runner.capacity(6, 11) is None
    (tmp_path / "at_once").write_text("2")
    assert runner.capacity() is None


def test_direct_launch_yields_gate_to_fifo_and_honors_live_limits(runner, tmp_path, monkeypatch):
    queue = load("fifo")
    jobs = tmp_path / "fifo"
    ticket = jobs / "01.waiting"
    ticket.write_text('{"name":"a"}')
    now = 10
    games = 2
    free = 7
    monkeypatch.setattr(runner, "game_load", lambda _: (games, 1, 0))
    monkeypatch.setattr(runner, "available", lambda: free)
    monkeypatch.setattr(queue.subprocess, "run", lambda *args, **kw: None)
    monkeypatch.setattr(queue, "start", lambda d, job: object())

    def wait(seconds):
        nonlocal now, games, free
        assert now < 24
        # A direct caller must release the gate while sleeping. First the cap,
        # then RAM, then the queued game's startup gap prevent a direct launch.
        with (tmp_path / ".gate").open("a") as gate:
            fcntl.flock(gate, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if now == 10:
            assert queue.admit(ticket, 2, 8) is None
            games = 1
        elif now == 12:
            assert queue.admit(ticket, 2, 8) is None
            free = 9
        elif now == 14:
            assert queue.admit(ticket, 2, 8)
        now += seconds

    monkeypatch.setattr(runner, "time", SimpleNamespace(monotonic=lambda: now, sleep=wait))
    with (jobs / ".worker").open("w") as worker:
        fcntl.flock(worker, fcntl.LOCK_EX)
        json.dump(dict(limit=2, memory=8, gap=6), worker)
        worker.flush()
        with runner.turn():
            assert now == 20
        assert runner.cooling_down("fifo")
    assert runner.fifo_policy() is None  # a stopped worker's policy is stale


def test_direct_job_cannot_replace_a_frozen_ticket(runner, tmp_path):
    run = tmp_path / "runs/claimed"
    run.mkdir(parents=True)
    job = run / "job.json"
    job.write_text("{}")
    with pytest.raises(FileExistsError):
        runner.stage("claimed", tmp_path / "mod", tmp_path / "save")
    assert job.read_text() == "{}"


def test_run_rechecks_legacy_ownership_after_map_creation(runner, tmp_path, monkeypatch):
    d = tmp_path / "runs/demo"

    def world(name):
        d.mkdir(parents=True)
        (d / "job.json").write_text("{}")
        return tmp_path / "save"

    monkeypatch.setattr(runner, "world", world)
    with pytest.raises(FileExistsError, match="FIFO"):
        runner.run("demo", {"map": "rich-1"})
    assert (d / "job.json").read_text() == "{}"


def test_run_owns_name_until_exit_then_allows_reuse(runner, tmp_path, monkeypatch):
    mod = tmp_path / "mod"
    mod.mkdir()
    save = tmp_path / "save"
    save.write_text("first")
    monkeypatch.setattr(runner, "capacity", lambda: (0, 10))
    monkeypatch.setattr(runner, "world", lambda _: pytest.fail("duplicate launch reached map creation"))

    def wait(timeout):
        save.write_text("second")
        with ThreadPoolExecutor(1) as pool:
            duplicate = pool.submit(runner.run, "demo", {"map": "rich-1"}, mod, save)
            with pytest.raises(FileExistsError):
                duplicate.result(timeout=5)
        with pytest.raises(FileExistsError):
            runner.stage("demo", mod, save)
        assert (tmp_path / "runs/demo/start.zip").read_text() == "first"
        return 0

    monkeypatch.setattr(runner.subprocess, "Popen", lambda *a, **kw: SimpleNamespace(wait=wait))
    assert runner.run("demo", {}, mod, save)["code"] == 0
    assert (runner.stage("demo", mod, save) / "start.zip").read_text() == "second"


def test_stage_protects_game_started_without_a_runner_lock(runner, tmp_path, monkeypatch):
    d = tmp_path / "runs/demo"
    d.mkdir(parents=True)
    (d / "stdout.txt").touch()
    proc = tmp_path / "proc"
    game = proc / "1"
    game.mkdir(parents=True)
    (game / "comm").write_text("factorio\n")
    (game / "cwd").symlink_to(d)
    monkeypatch.setattr(runner, "Path", lambda name: proc if name == "/proc" else Path(name))
    with pytest.raises(FileExistsError):
        runner.stage("demo", tmp_path / "mod", tmp_path / "save")
    assert (d / "stdout.txt").exists()


def test_fifo_owns_name_before_publishing_job(runner, tmp_path, monkeypatch):
    queue = load("fifo")
    mod = tmp_path / "mod"
    mod.mkdir()
    (mod / "control.lua").touch()
    save = tmp_path / "save"
    save.touch()
    write = Path.write_text

    def publish(path, *args, **kwargs):
        if path.name == "job.json":
            with pytest.raises(FileExistsError):
                runner.stage("demo", mod, save)
        return write(path, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", publish)
    d = queue.submit("demo", 10, mod, {}, save, 30)
    assert (d / "job.json").samefile(next((tmp_path / "fifo").glob("*.waiting")))


@pytest.mark.parametrize("setting,invalid", [("at_once", ""), ("at_once", "1.5"), ("game_gib", "bad"),
                                             ("game_gib", "nan"), ("game_gib", "0")])
def test_invalid_limits_pause_admission_but_worker_reaps_and_recovers(runner, tmp_path, monkeypatch, setting, invalid):
    queue = load("fifo")
    jobs = tmp_path / "fifo"
    for name, seconds in [("a", 20), ("b", 20), ("c", 1000)]:
        (jobs / f"{name}.waiting").write_text(json.dumps(dict(name=name, resume=False, seconds=seconds)))
    monkeypatch.setattr(runner, "game_load", lambda budget: (0, 0, 0))
    monkeypatch.setattr(runner, "available", lambda: 10)
    monkeypatch.setattr(queue.subprocess, "run", lambda *a, **kw: None)
    monkeypatch.setattr(queue, "service_deadline", lambda: 120)
    now = 0
    starts = []

    def start(d, job):
        starts.append((d.name, now))
        return SimpleNamespace(poll=lambda: 0 if now >= 4 else None, returncode=0)

    def advance(seconds):
        nonlocal now
        now += seconds
        if now == 2:
            (tmp_path / setting).write_text(invalid)
        if now == 6:
            assert runner.capacity() is None
            assert runner.workers() >= 1
            assert (jobs / "a.done").exists() and (jobs / "b.waiting").exists()
            (tmp_path / setting).write_text("3")
        assert now < 20

    clock = SimpleNamespace(monotonic=lambda: now, sleep=advance, ctime=lambda: "now")
    monkeypatch.setattr(queue, "time", clock)
    monkeypatch.setattr(runner, "time", clock)
    monkeypatch.setattr(queue, "start", start)
    queue.work(limit=2, memory=8, gap=0, drain=True)
    assert starts == [("a", 0), ("b", 6)]
    assert (jobs / "b.done").exists()


def test_direct_cli_reports_engine_failure_and_exits_with_its_code(runner, tmp_path):
    (tmp_path / "forge/mod").mkdir(parents=True)
    script = Path(shutil.copy(runner.__file__, tmp_path / "forge"))
    # The engine here is a stub. Keep the CLI test independent of live host headroom.
    script.write_text(script.read_text().replace('if __name__ == "__main__":', 'if __name__ == "__main__":\n    capacity = lambda: True'))
    (tmp_path / "saves").mkdir()
    (tmp_path / "saves/mod_playground.zip").touch()
    engine = tmp_path / "runtime/bin/x64/factorio"
    engine.parent.mkdir(parents=True)
    engine.write_text("#!/bin/sh\nexit 3\n")
    engine.chmod(0o755)
    result = subprocess.run([sys.executable, script, "demo"], env={**os.environ, "FORGE_LAB": str(tmp_path)},
                            capture_output=True, text=True, timeout=10)
    assert "demo code=3" in result.stdout
    assert result.returncode == 3
