# Path: tests/test_forge_slowdown.py | Purpose: Exercise live CPU changes and queue drainage without signalling games.
import json
import sys
from types import SimpleNamespace

import pytest

from tests.support.forge_ops import load, ops


@pytest.fixture
def fleet(ops, monkeypatch):
    monkeypatch.setattr(ops.runner, "worker_ready", lambda: True)
    monkeypatch.setattr(ops.fifo.balance.os, "sched_getaffinity", lambda pid: set(range(16)))
    ops.worker.update(limit=8, live_cpu=True)
    ops.manager.control.target = 8
    ops.manager.root = ops.lab / "groups"
    ops.manager.root.mkdir()
    for i in range(9):
        ops.add(f"game-{i}")
    for _ in range(8):
        ops.manager.step()
    assert len(ops.manager.active) == 8
    return ops


def adjust(fleet, *names, action="slow", slots=None, percent=35, minutes=None):
    return fleet.fifo.controls(fleet.jobs, SimpleNamespace(action=action, names=names, minutes=minutes,
                                                           percent=percent, slots=slots))


def test_eight_to_six_caps_only_chosen_games_and_drains_naturally(fleet):
    m = fleet.manager
    original = m.active.copy()
    settings = adjust(fleet, "game-1", "game-3")
    assert fleet.fifo.effective_limit(fleet.worker, settings) == 6
    m.step()
    assert m.active == original and all(g.p.poll() is None for g in original)
    for i, game in enumerate(original):
        path = game.group / "cpu.max"
        if i in (1, 3):
            assert path.read_text() == "35000 100000"
        else:
            assert not path.exists()
    for i in (0, 1):
        original[i].p.returncode = 0
        m.step()
        assert len(fleet.calls) == 8
    assert len(m.active) == 6
    assert json.loads((original[1].d / "result.json").read_text())["cpu_changes"][0]["percent"] == 35
    original[2].p.returncode = 0
    m.step()
    assert len(m.active) == 6 and fleet.calls[-1][0] == "game-8"


def test_restore_and_expiry_respect_existing_pause_and_keep_child(fleet):
    adjust(fleet, action="pause")
    adjust(fleet, "game-0", minutes=1)
    adjust(fleet, "game-1", minutes=2)
    m = fleet.manager
    a, b = m.active[:2]
    m.step()
    assert a.percent == b.percent == 35
    fleet.clock.now = 61
    m.step()
    assert a.percent is None and b.percent == 35
    assert (a.group / "cpu.max").read_text() == "max 100000"
    assert adjust(fleet, action="restore") == {"limit": 0}
    m.step()
    assert (b.group / "cpu.max").read_text() == "max 100000"
    assert a.p.poll() is None and b.p.poll() is None
    assert len(fleet.calls) == 8


def test_selection_is_atomic_and_rejects_stale_or_unmanaged_games(fleet, monkeypatch):
    for bad in ("game-8", "foreign"):
        with pytest.raises(ValueError, match="active game"):
            adjust(fleet, "game-1", bad)
    for kwargs in (dict(percent=0), dict(percent=100), dict(slots=9), dict(slots=-1)):
        with pytest.raises(ValueError):
            adjust(fleet, "game-1", **kwargs)
    monkeypatch.setattr(fleet.runner, "worker_ready", lambda: False)
    with pytest.raises(ValueError, match="live worker"):
        adjust(fleet, "game-1")
    assert fleet.fifo.active_controls(fleet.jobs) == {}


def test_quota_write_failure_preserves_running_game_and_retries(fleet):
    game = fleet.manager.active[0]
    adjust(fleet, game.d.name, slots=4)
    path = game.group / "cpu.max"
    path.mkdir()
    fleet.manager.step()
    assert game.cpu_error and game.p.poll() is None
    assert "unavailable" in fleet.manager.reason
    path.rmdir()
    fleet.manager.step()
    assert not game.cpu_error and game.percent == 35
    assert game.p.poll() is None


def test_dashboard_slows_selected_run_then_restores(fleet, monkeypatch):
    monkeypatch.setitem(sys.modules, "fifo", fleet.fifo)
    console = load("ops")
    data = fleet.fifo.snapshot(fleet.jobs)
    assert "Select" in console.speed_action(fleet.jobs, data, 8, "s")
    assert "7 slots" in console.speed_action(fleet.jobs, data, 3, "s")
    fleet.manager.step()
    data = fleet.fifo.snapshot(fleet.jobs)
    assert data["active"]["game-3"]["cpu_percent"] == 50
    lines = console.render(data, False, [], 3, 30)
    assert any("CPU 50%" in line and "game-3" in line for line in lines)
    console.speed_action(fleet.jobs, data, 3, "r")
    fleet.manager.step()
    assert all(g.percent is None for g in fleet.manager.active)


def test_restoring_run_keeps_starship_thermal_and_memory_protection(fleet, monkeypatch):
    m = fleet.manager
    m.worker.update(desktop=True, unit="test.service")
    monkeypatch.setattr(fleet.fifo.balance, "starship_thermal_profile", lambda: True)
    m.control = fleet.fifo.balance.Balance(True)
    quotas = []
    monkeypatch.setattr(fleet.fifo, "apply_quota", lambda unit, cores: quotas.append(cores))
    health = dict(fleet.fifo.balance.sample(20), temperature=95)
    monkeypatch.setattr(fleet.fifo.balance, "sample", lambda free: health)

    adjust(fleet, "game-0")
    m.step()
    status = json.loads((fleet.jobs / "status.json").read_text())
    assert status["long_game_gib"] == 6 and status["target"] == 1
    assert status["active"]["game-0"]["cpu_percent"] == 35
    assert status["active"]["game-0"]["remaining_seconds"] == 90

    health["temperature"] = 97
    adjust(fleet, "game-0", action="restore")
    m.step()
    assert m.active[0].percent is None and quotas == [0.65]
    assert m.reason == "thermal pause" and len(m.active) == len(fleet.calls) == 8
