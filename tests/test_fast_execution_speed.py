# Path: tests/test_fast_execution_speed.py | Purpose: Verify fast_execution and game_speed controls, non-blocking waits, and LiveWorld speed scaling.

from __future__ import annotations

import dataclasses
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator import (
    construction_coverage as cc,
    mine_retirement,
    parts_mall,
    recoverable_retirement,
    stage_services,
)
from orchestrator.session_config import (
    MAX_GAME_SPEED,
    MIN_GAME_SPEED,
    OperationSessionConfig,
    clamp_game_speed,
    use_session_config,
)
from training.laya_clean_runner import LiveWorld, SavedWorldError


def test_session_config_fast_execution_and_game_speed_clamping() -> None:
    default = OperationSessionConfig()
    assert default.fast_execution is False
    assert default.game_speed == 1.0
    assert clamp_game_speed(0.01) == MIN_GAME_SPEED
    assert clamp_game_speed(256.0) == MAX_GAME_SPEED == 64.0
    assert OperationSessionConfig(game_speed=0.0).game_speed == 0.25
    assert OperationSessionConfig(game_speed=128.0).game_speed == 64.0
    assert OperationSessionConfig(fast_execution=True, game_speed=32.0) != default

    with pytest.raises(dataclasses.FrozenInstanceError):
        default.fast_execution = True  # type: ignore[misc]
    with pytest.raises(TypeError):
        clamp_game_speed(True)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        clamp_game_speed(float("nan"))


def test_fast_execution_avoids_wall_sleeps_across_wait_loops(monkeypatch) -> None:
    sleeps: list[float] = []
    clock = [0.0]

    def advance(seconds: float) -> None:
        sleeps.append(seconds)
        clock[0] += seconds

    fake_time = SimpleNamespace(monotonic=lambda: clock[0], sleep=advance)
    monkeypatch.setattr(cc, "time", fake_time)
    monkeypatch.setattr(stage_services, "time", fake_time)
    monkeypatch.setattr(parts_mall, "time", fake_time)
    monkeypatch.setattr(recoverable_retirement, "time", fake_time)
    monkeypatch.setattr(mine_retirement, "time", fake_time)

    # 1) _await_bot_built_infrastructure diagnoses immediately with zero sleep under fast_execution.
    target = ("medium-electric-pole", (57.5, 46.5))
    monkeypatch.setattr(cc.live_base, "construction_entity_states", lambda *_a: {target: "pending"})
    monkeypatch.setattr(cc, "_owner_construction_stock", lambda *_a: {})
    monkeypatch.setattr(cc, "_construction_ghost_diagnostics", lambda *_a: [{
        "position": (57.5, 46.5), "entity": "medium-electric-pole",
        "reason": "out_of_construction_range", "construction_covered": False,
        "assigned_bots": 0,
    }])
    with use_session_config(OperationSessionConfig(fast_execution=True, game_speed=32.0)):
        with pytest.raises(cc.StuckError) as err:
            cc._await_bot_built_infrastructure(
                SimpleNamespace(command=lambda *_a: ""),
                "nauvis", "player", (target,), lambda _m: None, owner="power_bridge",
            )
        assert err.value.code == "construction_coverage_required"
    assert sleeps == []

    # 2) extend_power skips 3s settle sleep when fast_execution is armed.
    cc._PENDING_POWER_BRIDGES[("nauvis", "player")] = 0.0
    monkeypatch.setattr(cc.live_base, "pole_network_id", lambda *_a: 8)
    monkeypatch.setattr(cc.live_base, "nearest_powered_pole", lambda *_a, **_k: None)
    monkeypatch.setattr(cc.live_base, "network_generation_kw", lambda *_a: 100.0)
    with use_session_config(OperationSessionConfig(fast_execution=True, game_speed=32.0)):
        assert cc.extend_power(object(), object(), "nauvis", "player", (0.0, 0.0), lambda _m: None)
    assert sleeps == []

    # 3) parts_mall.wait_for_stock yields immediately on on_stalled with zero sleep.
    stalled: list[bool] = []
    with use_session_config(OperationSessionConfig(fast_execution=True, game_speed=32.0)):
        ready = parts_mall.wait_for_stock(
            object(), "nauvis", "player", "inserter", 5, lambda _m: None,
            stock_reader=lambda: {"inserter": 0},
            on_stalled=lambda: stalled.append(True) is None or True,
        )
    assert ready is False
    assert stalled == [True]
    assert sleeps == []

    # 4) recoverable_retirement yields RecoverableRetirementPending immediately in fast_execution.
    monkeypatch.setattr(
        recoverable_retirement.live_base, "entity_signatures_at",
        lambda *_a, **_k: {(1.5, 2.5): {"name": "electric-furnace"}},
    )
    monkeypatch.setattr(recoverable_retirement, "load_json", lambda report: report)
    bridge = SimpleNamespace(execute_deconstruction=lambda *_a, **_k: {"actions": [{"status": "success"}]})
    plan = {"phases": [{"name": "retire", "actions": [{
        "action_type": "remove_entity", "entity": "electric-furnace", "position": {"x": 1.5, "y": 2.5},
    }]}]}
    with use_session_config(OperationSessionConfig(fast_execution=True, game_speed=32.0)):
        with pytest.raises(recoverable_retirement.RecoverableRetirementPending):
            recoverable_retirement.retire_entities_via_bots(
                object(), bridge, "nauvis", "player", plan, "iron_starter", lambda _m: None,
            )
    assert sleeps == []

    # 5) _wait_for_ghosts and _diagnose_machines scale polls down to 10-50ms instead of 1-2s.
    ghost_counts = iter((2, 2))
    monkeypatch.setattr(stage_services.live_base, "run_silent_command", lambda *_a: str(next(ghost_counts, 2)))
    monkeypatch.setattr(stage_services, "consume_wait", lambda *_a: None)
    with use_session_config(OperationSessionConfig(fast_execution=True, game_speed=32.0)):
        remaining = stage_services._wait_for_ghosts(
            object(), "nauvis", "player", ((0.0, 0.0), (10.0, 10.0)),
        )
    assert remaining == 2
    assert sleeps and all(0.01 <= s <= 0.05 for s in sleeps)

    sleeps.clear()
    monkeypatch.setattr(stage_services.live_base, "progress_counters", lambda *_a: {(1.5, 1.5): 0})
    monkeypatch.setattr(
        stage_services.live_base, "machine_health",
        lambda *_a: ({(1.5, 1.5): "no_ingredients"}, {(1.5, 1.5): 0}),
    )
    with use_session_config(OperationSessionConfig(fast_execution=True, game_speed=32.0)):
        stuck = stage_services._diagnose_machines(
            object(), "nauvis", [(1.5, 1.5)], lambda _m: None,
        )
    assert stuck == [((1.5, 1.5), "no_ingredients")]
    assert sleeps and all(0.01 <= s <= 0.05 for s in sleeps)


def test_live_world_supports_speed_up_to_64_and_adaptive_short_polling(tmp_path: Path, monkeypatch) -> None:
    root = tmp_path / "live"
    server = root / "server"
    (server / "script-output").mkdir(parents=True)
    manifest = {"rcon_port": 27015, "surface": "nauvis", "force": "player"}
    (root / "manifest.json").write_text('{"rcon_port":27015,"surface":"nauvis","force":"player"}')
    (server / "rcon-password").write_text("secret")
    monkeypatch.setattr("training.laya_saved_world.owned_root", lambda p: Path(p).resolve())
    monkeypatch.setattr("training.laya_saved_world.verify_instance", lambda p, **_k: manifest)
    monkeypatch.setattr("training.laya_saved_world.GameBridge", lambda *a, **k: SimpleNamespace(command=lambda _c: ""))

    with pytest.raises(SavedWorldError):
        LiveWorld(root, speed=64.1)
    with pytest.raises(SavedWorldError):
        LiveWorld(root, speed=True)  # type: ignore[arg-type]

    live = LiveWorld(root, speed=64.0)
    assert live.speed == 64.0

    ticks = iter((1000, 1100, 1200, 1300))
    sleeps: list[float] = []
    monkeypatch.setattr(live, "tick", lambda: next(ticks))
    monkeypatch.setattr(live, "go_live", lambda: None)
    monkeypatch.setattr("training.laya_clean_runner.time.sleep", sleeps.append)

    live.advance(300)
    assert len(sleeps) == 2
    assert all(0.01 <= s <= 0.05 for s in sleeps)
