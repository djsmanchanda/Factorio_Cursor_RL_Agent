# Path: tests/test_forge_drain.py | Purpose: Exercise the FIFO deadline with a simulated service and running game.
import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest


@pytest.fixture
def fifo(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "forge", SimpleNamespace(LAB=tmp_path))
    spec = importlib.util.spec_from_file_location("fifo", Path(__file__).parents[1] / "forge/fifo.py")
    worker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(worker)
    return worker


def test_service_uses_monotonic_microseconds_and_rejects_unbounded_unit(fifo, monkeypatch):
    replies = iter([["/unit"], 7_000_000, 60_000_000, ["/unit"], 7_000_000, 2**64 - 1])
    monkeypatch.setattr(fifo.subprocess, "check_output", lambda *a, **kw: json.dumps({"data": next(replies)}))
    assert fifo.service_deadline() == 67
    with pytest.raises(SystemExit, match="RuntimeMaxSec"):
        fifo.service_deadline()


def test_drain_reaps_active_game_and_leaves_queue_intact(fifo, tmp_path, monkeypatch):
    jobs = tmp_path / "fifo"
    jobs.mkdir()
    for i, seconds in enumerate([5, 100, 1]):
        (jobs / f"{i}.waiting").write_text(json.dumps({"seconds": seconds}))
    polls = iter([None, 0])
    game = SimpleNamespace(poll=lambda: next(polls), returncode=0)
    started = []

    def start(ticket, limit, memory):
        started.append(ticket.name)
        return ticket.rename(ticket.with_suffix(".running")), tmp_path, {"seconds": 5, "resume": False}, game, 0

    monkeypatch.setattr(fifo, "time", SimpleNamespace(monotonic=lambda: 0, sleep=lambda _: None, ctime=lambda: "now"))
    monkeypatch.setattr(fifo, "service_deadline", lambda: 60)
    monkeypatch.setattr(fifo, "admit", start)
    fifo.work(limit=2, memory=8, gap=0, drain=True)
    assert started == ["0.waiting"]
    assert (jobs / "0.done").exists()
    assert sorted(p.name for p in jobs.glob("*.waiting")) == ["1.waiting", "2.waiting"]


@pytest.mark.parametrize("refill,exit_code,expected", [(False, 0, 20), (True, 0, 16), (True, 1, 20)])
def test_only_the_newest_success_can_end_the_start_gap(fifo, tmp_path, monkeypatch, refill, exit_code, expected):
    jobs = tmp_path / "fifo"
    jobs.mkdir()
    for i, seconds in enumerate([30, 30, 30, 1000]):
        (jobs / f"{i}.waiting").write_text(json.dumps({"seconds": seconds}))
    clock = 0
    starts = []

    def advance(seconds):
        nonlocal clock
        clock += seconds
        assert clock < 100

    def start(ticket, limit, memory):
        starts.append(clock)
        # The first game finishes after the second starts, during its gap.
        end = [12, 16, 18][len(starts) - 1]
        code = exit_code if len(starts) == 2 else 0
        game = SimpleNamespace(poll=lambda: code if clock >= end else None, returncode=code)
        return ticket.rename(ticket.with_suffix(".running")), tmp_path, {"seconds": 30, "resume": False}, game, clock

    monkeypatch.setattr(fifo, "time", SimpleNamespace(monotonic=lambda: clock, sleep=advance, ctime=lambda: "now"))
    monkeypatch.setattr(fifo, "service_deadline", lambda: 120)
    monkeypatch.setattr(fifo, "admit", start)
    fifo.work(limit=2, memory=8, gap=10, drain=True, refill=refill)
    assert starts == [0, 10, expected]
