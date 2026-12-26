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
