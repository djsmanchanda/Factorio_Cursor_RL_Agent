# Path: tests/test_forge_admission.py | Purpose: Protect RAM reservations and cooperation between direct and queued games.
import fcntl
import importlib.util
import json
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
