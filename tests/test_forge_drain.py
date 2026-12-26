# Path: tests/test_forge_drain.py | Purpose: Exercise the FIFO deadline with a simulated service and running game.
import json

import pytest

from tests.support.forge_ops import ops


def test_service_uses_monotonic_microseconds_and_rejects_unbounded_unit(ops, monkeypatch):
    fifo = ops.fifo
    replies = iter([["/unit"], 7_000_000, 60_000_000, ["/unit"], 7_000_000, 2**64 - 1])
    monkeypatch.setattr(fifo.subprocess, "check_output", lambda *a, **kw: json.dumps({"data": next(replies)}))
    assert fifo.service_deadline() == 67
    with pytest.raises(SystemExit, match="RuntimeMaxSec"):
        fifo.service_deadline()


def test_drain_reaps_active_game_and_leaves_queue_intact(ops):
    m = ops.manager
    m.deadline = 100
    m.control.target = 2
    ops.add("short", seconds=10)
    ops.add("long", seconds=100)
    ops.add("later", seconds=1)
    m.step()
    m.step()
    assert m.draining
    m.active[0].p.returncode = 0
    assert m.step()
    assert [n for n, _ in ops.calls] == ["short"]
    assert len(list(ops.jobs.glob("*.waiting"))) == 2
    assert len(list(ops.jobs.glob("*.done"))) == 1


@pytest.mark.parametrize("refill,exit_code,expected", [(False, 0, 20), (True, 0, 16), (True, 1, 20)])
def test_only_the_newest_success_can_end_the_start_gap(ops, refill, exit_code, expected):
    m = ops.manager
    m.refill = refill
    ops.worker["gap"] = 10
    m.control.target = 2
    for name in ("first", "second", "third"):
        ops.add(name)
    for tick in (0, 10, 12, 16, 20):
        ops.clock.now = tick
        if tick in (12, 16):
            m.active[0].p.returncode = 0 if tick == 12 else exit_code
        m.step()
        if len(ops.calls) == 3:
            break
    assert len(ops.calls) == 3 and tick == expected
