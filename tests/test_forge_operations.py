# Path: tests/test_forge_operations.py | Purpose: Exercise mode isolation, adaptive capacity and durable worker recovery.
import json
from types import SimpleNamespace

import pytest

from tests.support.forge_ops import ops


def test_measured_throughput_grows_then_rejects_a_plateau(ops):
    b = ops.manager.control
    h = ops.fifo.balance.sample(20)
    assert b.decide(0, {"a": 100}, True, "many", 5, h)[0] == 1
    assert b.decide(30, {"a": 3100}, True, "many", 5, h) == (2, "trial +1")
    assert b.total == 100
    b.decide(32, {"a": 3300, "b": 0}, True, "many", 5, h)
    assert b.total is None
    assert b.decide(62, {"a": 4820, "b": 1500}, True, "many", 5, h) == (1, "aggregate TPS plateau")
    assert b.decide(64, {"a": 4900, "b": 1600}, True, "many", 5, h) == (1, "draining")
    assert b.decide(70, {"a": 5200}, True, "many", 5, h)[0] == 1


@pytest.fixture
def default_host(monkeypatch, ops):
    monkeypatch.setattr(ops.fifo.balance, "starship_thermal_profile", lambda: False)


def test_desktop_pressure_limits_existing_load_and_recovers(default_host, ops, monkeypatch):
    m = ops.manager
    m.worker.update(desktop=True, unit="test.service")
    b = m.control = ops.fifo.balance.Balance(True)
    b.target = 3
    quotas = []
    monkeypatch.setattr(ops.fifo, "apply_quota", lambda unit, cores: quotas.append(cores))
    h = ops.fifo.balance.sample(20)
    ticks = dict(a=0, b=0, c=0)
    for now in (0, 2, 4, 6, 8):
        assert b.decide(now, ticks, True, "many", 4, dict(h, cpu_psi=15))[0] <= 3
        m.throttle()
    assert b.target == 2 and quotas[-1] < 1
    assert b.decide(40, ticks, True, "many", 4, h)[1] == "draining"
    m.throttle()
    assert quotas[-1] >= 1
    assert b.decide(42, {}, True, "single", 4, dict(h, temperature=86))[0] == 0
    assert b.decide(44, {}, True, "single", 4, dict(h, memory_psi=4))[0] == 0


def test_desktop_reopens_only_one_throttled_slot_after_heat(default_host, ops, monkeypatch):
    m = ops.manager
    m.worker.update(desktop=True, unit="test.service")
    m.control = ops.fifo.balance.Balance(True)
    quotas = []
    monkeypatch.setattr(ops.fifo, "apply_quota", lambda unit, cores: quotas.append(cores))
    h = ops.fifo.balance.sample(20)
    monkeypatch.setattr(ops.fifo.balance, "sample", lambda free: h)
    ops.add("first")
    ops.add("second")
    for now, temp in enumerate([85, 79, 78, 81, 78, 79, 77, 76]):
        ops.clock.now = now * 2
        h["temperature"] = temp
        m.step()
        assert len(ops.calls) == int(now >= 6)
        assert quotas[-1] == 0.65
    ops.clock.now = 32
    m.step()
    assert quotas[-1] > 1


def test_desktop_thermal_recovery_respects_other_blocks(default_host, ops):
    b = ops.fifo.balance.Balance(True)
    h = ops.fifo.balance.sample(20)

    def slots(now, limit=7, **changes):
        return b.decide(now, {}, True, "many", limit, dict(h, **changes))[0]

    assert slots(0, temperature=81) == 1 and b.pressured
    assert b.decide(2, {"a": 100}, True, "many", 7, dict(h, temperature=81))[0] == 1 and b.pressured
    assert slots(4, temperature=81) == 0
    assert slots(6, memory_psi=3) == 0
    assert slots(8, temperature=85) == 0
    for now in range(10, 36, 2):
        assert slots(now) == 0
    assert slots(36, cpu_psi=10) == 0
    assert slots(38, temperature=84) == 0
    for now in (40, 42, 44):
        assert slots(now, cpu_psi=None) == 0
    assert slots(46) == 0 and slots(48) == 0
    assert slots(50, limit=0) == 0
    assert slots(52) == 1 and b.pressured


def test_starship_requires_verified_thermal_headroom(ops, monkeypatch, tmp_path):
    balance = ops.fifo.balance
    sensor = tmp_path / "hwmon8"
    sensor.mkdir()
    (sensor / "name").write_text("coretemp")
    (sensor / "temp1_input").write_text("95000")
    monkeypatch.setattr(balance.socket, "gethostname", lambda: "omarchy")
    assert not balance.starship_thermal_profile(tmp_path)
    (sensor / "temp1_crit").write_text("100000")
    assert balance.starship_thermal_profile(tmp_path)
    (sensor / "temp2_input").write_text("90000")
    (sensor / "temp2_crit").write_text("95000")
    assert not balance.starship_thermal_profile(tmp_path)


def test_starship_sustained_95_allows_one_but_never_bypasses_pressure(ops, monkeypatch):
    balance = ops.fifo.balance
    monkeypatch.setattr(balance, "starship_thermal_profile", lambda: True)
    b = balance.Balance(True)
    h = dict(balance.sample(20), temperature=95)
    for now in range(0, 60, 2):
        assert b.decide(now, {}, True, "many", 7, h)[0] == 1 and b.pressured
    assert b.decide(60, {"a": 1}, True, "many", 7, h)[0] == 1
    assert b.decide(62, {}, True, "many", 7, dict(h, temperature=97))[0] == 0
    for now in (64, 66, 68):
        assert b.decide(now, {}, True, "many", 7, h)[0] == int(now == 68)
    assert b.decide(70, {}, True, "many", 0, h)[0] == 0
    assert b.decide(72, {}, True, "many", 7, dict(h, cpu_psi=12))[0] == 0
    assert b.decide(74, {}, True, "many", 7, dict(h, available_gib=5))[0] == 0
    assert b.decide(76, {}, True, "many", 7, h)[0] == 0
    assert b.decide(106, {}, True, "many", 7, dict(h, cpu_psi=None))[0] == 0
    assert balance.Balance(False).decide(0, {}, True, "many", 7, h)[0] == 0


def test_single_ticket_waits_for_exclusivity_then_releases_queue(ops):
    m = ops.manager
    m.control.target = 3
    for name in ("a", "b", "solo", "later"):
        ops.add(name, mode="single" if name == "solo" else "many")
    m.step()
    m.step()
    m.step()
    assert [g.d.name for g in m.active] == ["a", "b"]
    m.active[0].p.returncode = 0
    m.step()
    assert len(ops.calls) == 2
    m.active[0].p.returncode = 0
    m.step()
    m.step()
    assert [g.d.name for g in m.active] == ["solo"]
    m.active[0].p.returncode = 0
    m.step()
    assert [g.d.name for g in m.active] == ["later"]


@pytest.mark.parametrize("setting,invalid", [("at_once", ""), ("at_once", "1.5"), ("game_gib", "bad"),
                                             ("game_gib", "nan"), ("game_gib", "0")])
def test_broken_capacity_does_not_strand_finished_children(ops, setting, invalid):
    m = ops.manager
    d = ops.add("first")
    ops.add("next")
    m.step()
    m.active[0].p.returncode = 3
    (ops.lab / setting).write_text(invalid)
    m.step()
    assert not m.active and len(ops.calls) == 1
    result = json.loads((d / "result.json").read_text())
    assert result["exit"] == 3 and result["origin"]["owner"] == "t3:test"
    assert m.reason == "memory reservation or process cap"
    assert ops.runner.capacity() is None and ops.runner.workers() >= 1
    (ops.lab / setting).write_text("2")
    m.step()
    assert len(ops.calls) == 2


def test_controls_expire_and_cancel_only_own_job(ops):
    ops.add("a")
    d = ops.add("b")
    ops.fifo.controls(ops.jobs, SimpleNamespace(action="pause", minutes=1))
    ops.manager.step()
    assert not ops.calls
    ops.fifo.ticket_action("a", "hold")
    ops.clock.now = 61
    ops.manager.step()
    assert [name for name, args in ops.calls] == ["b"]
    ops.fifo.ticket_action("b", "cancel")
    ops.manager.step()
    assert json.loads((d / "result.json").read_text())["state"] == "cancelled"
    ops.fifo.ticket_action("a", "release")
    ops.manager.step()
    assert ops.calls[-1][0] == "a"


def test_interrupted_ticket_is_not_replayed_or_mistaken_for_success(ops):
    d = ops.add("lost")
    ticket, = ops.jobs.glob("*.waiting")
    ticket.rename(ticket.with_suffix(".running"))
    ops.fifo.reconcile(ops.jobs)
    assert json.loads((d / "result.json").read_text())["state"] == "interrupted"
    assert ticket.with_suffix(".interrupted").exists()
    assert ops.manager.step() and not ops.calls


def test_changed_frozen_content_is_rejected(ops):
    d = ops.add("changed")
    (d / "mods/factorio_forge/control.lua").write_text("changed")
    ops.manager.step()
    assert not ops.calls
    assert "frozen mod changed" in (d / "result.json").read_text()


def test_resumed_game_requires_report_and_ignores_partial_write(tmp_path, ops):
    d = ops.add("replay", resume=tmp_path / "save.zip")
    m = ops.manager
    m.step()
    assert "--start-server" in ops.calls[0][1]
    path = d / "script-output/forge.jsonl"
    path.parent.mkdir()
    path.write_text('{"event":"report","tick":50}\n{"event":"milestone","tick":110}\n{"event":"report","tick":120}')
    m.step()
    assert m.active[0].tick == 50
    with path.open("a") as out:
        out.write("\n")
    assert m.step()
    assert json.loads((d / "result.json").read_text())["state"] == "done"


def test_plateau_backfills_but_replacement_invalidates_comparison(ops):
    control = ops.manager.control
    healthy = ops.fifo.balance.sample(20)
    def decide(t, **ticks):
        return control.decide(t, ticks, True, "many", 4, healthy)
    decide(0, a=0)
    decide(30, a=3000)
    decide(32, a=3200, b=0)
    decide(62, a=4700, b=1500)
    assert decide(64) == (1, "holding capacity")
    decide(160, c=10)
    assert decide(190, c=3010)[0] == 2
    decide(192, d=0, e=0)
    assert decide(222, d=300, e=300)[1] != "aggregate TPS plateau"


def test_changed_job_is_held_without_stalling_later_tickets(ops):
    d = ops.add("damaged")
    ops.add("good")
    (d / "job.json").write_text("[]")
    ops.manager.step()
    assert len(list(ops.jobs.glob("*.held"))) == 1
    ops.manager.step()
    assert [n for n, _ in ops.calls] == ["good"]
    assert ops.fifo.snapshot(ops.jobs)["jobs"][0]["state"] == "invalid"


@pytest.mark.parametrize("desktop,minimum,reserve", [(False, 4, 3), (True, 6, 6)])
def test_long_game_reserves_late_growth_and_host_headroom(ops, desktop, minimum, reserve):
    m = ops.manager
    ops.worker.update(desktop=desktop, memory=1)
    ops.runner.available = lambda: reserve + minimum - 0.1
    ops.add("late", **({"resume": ops.lab / "save.zip"} if desktop else {"ticks": 1_000_000}))
    m.step()
    assert not ops.calls
    assert json.loads((ops.jobs / "status.json").read_text())["long_game_gib"] == minimum
    ops.runner.available = lambda: reserve + minimum
    m.step()
    assert ops.calls[0][0] == "late"

    # A short backfill must still budget for the resident replay's growth.
    m.control.target = 2
    ops.runner.game_load = lambda budget: (1, 1, budget - 1)
    ops.add("short")
    ops.runner.available = lambda: reserve + 2 * minimum - 1.1
    m.step()
    assert len(ops.calls) == 1
    ops.runner.available = lambda: reserve + 2 * minimum - 1
    m.step()
    assert len(ops.calls) == 2

    # Once the long game exits, only the short backfill remains.
    m.active[0].p.returncode = 0
    ops.add("below-threshold", ticks=999_999)
    ops.runner.available = lambda: reserve + 2 * ops.runner.GAME_GB - 1
    m.step()
    assert [g.d.name for g in m.active] == ["short", "below-threshold"]


def test_large_operator_budget_wins_over_long_game_floor(ops):
    (ops.lab / "game_gib").write_text("7")
    ops.runner.available = lambda: 9.9
    ops.add("late", resume=ops.lab / "save.zip")
    ops.manager.step()
    assert not ops.calls
    ops.runner.available = lambda: 10
    ops.manager.step()
    assert len(ops.calls) == 1


def test_history_keeps_owner_and_revision_and_rejects_wrong_receipt(ops, monkeypatch):
    from tests.support.forge_ops import load
    import sys
    d = ops.add("trace")
    m = ops.manager
    m.step()
    m.active[0].p.returncode = 0
    m.step()
    monkeypatch.setitem(sys.modules, "fifo", ops.fifo)
    console = load("ops")
    data = ops.fifo.snapshot(ops.jobs, history=True, search="t3:test")
    lines = console.render(data, True, console.timeline(ops.jobs, 5), 0, 24)
    assert "1 target / 4 worker cap" in lines[0]
    assert any("topic" in line and "a"*40 in line for line in lines)
    assert any("t3:test" in line for line in lines)
    assert not ops.fifo.snapshot(ops.jobs, history=True, search="other")["jobs"]
    (d / "result.json").write_text('{"ticket":"other"}')
    with pytest.raises(RuntimeError, match="receipt mismatch"):
        ops.runner.wait(d)


def test_client_rejects_stale_heartbeat_before_enqueue(ops, monkeypatch):
    monkeypatch.setattr(ops.runner, "fifo_policy", lambda: dict(managed=True, pid=42))
    ops.runner.atomic(ops.jobs / "status.json", dict(worker=dict(pid=42), time=1))
    with pytest.raises(RuntimeError, match="worker"):
        ops.runner.run("abandoned", {})
    assert not list(ops.jobs.glob("*.waiting"))


def test_unattributed_submission_fails_before_freeze(ops, monkeypatch):
    for key in ("T3CODE_THREAD_ID", "CODEX_THREAD_ID", "FORGE_OWNER"):
        monkeypatch.delenv(key, raising=False)
    with pytest.raises(ValueError, match="owner"):
        ops.runner.submit("unknown", 50, ops.lab / "mod", {})
    assert not (ops.lab / "runs/unknown").exists()


def test_temporary_mode_change_never_shortens_a_pause(ops):
    ops.fifo.controls(ops.jobs, SimpleNamespace(action="pause", minutes=5))
    ops.fifo.controls(ops.jobs, SimpleNamespace(action="mode", mode="single", minutes=1))
    ops.clock.now = 61
    assert ops.fifo.active_controls(ops.jobs) == {"limit": 0}
    ops.clock.now = 301
    assert ops.fifo.active_controls(ops.jobs) == {}


def test_duplicate_is_refused_during_publication_play_and_after_exit(ops, monkeypatch):
    publish = ops.runner.atomic
    def check(path, value):
        if path.name == "job.json":
            with pytest.raises(FileExistsError):
                ops.add("unique")
        publish(path, value)
    monkeypatch.setattr(ops.runner, "atomic", check)
    d = ops.add("unique")
    ticket, = ops.jobs.glob("*.waiting")
    assert ticket.samefile(d / "job.json")
    ops.manager.step()
    with pytest.raises(FileExistsError):
        ops.add("unique")
    ops.manager.active[0].p.returncode = 0
    ops.manager.step()
    with pytest.raises(FileExistsError):
        ops.add("unique")
    assert (d / "start.zip").read_bytes() == b"map"
