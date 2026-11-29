# Path: tests/test_laya_host_scheduler.py | Purpose: Protect the host-wide slot budget: measured growth, sweet-spot backoff, cool/thermal caps, graceful drain, fair allocation, and UPS judged relative to each world's game speed.

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from tools.laya_host_scheduler import (
    Cohort,
    DEFAULTS,
    allocate,
    choose,
    effective_max,
    _world_unstable,
    main,
    world_ups,
)


def _config(**changes):
    config = dict(DEFAULTS)
    config.update(changes)
    return config


def _metrics(**changes):
    metrics = {
        "active_slots": 8,
        "queued": 10,
        "ups_samples": 8,
        "ups_p95": 115.0,
        "ups_p98": 110.0,
        "ups_mean": 116.0,
        "total_ups": 1000.0,
        "unstable": [],
        "temp_c": 70.0,
        "available_gb": 10.0,
        "power_profile": "performance",
    }
    metrics.update(changes)
    if "ups_samples" not in changes:
        metrics["ups_samples"] = metrics["active_slots"]
    return metrics


def test_target_starts_at_x_and_reverts_when_total_ups_plateaus():
    config = _config(start_slots=8, max_slots=16, step=2, settle_windows=2, window_seconds=60)
    state = {"target": 8, "mode": "performance"}

    target, reason, state = choose(config, state, _metrics(), now=100)
    assert (target, reason) == (10, "trial_increase")
    assert state["trial_base"] == 8 and state["trial_total_ups"] == 1000.0

    target, reason, state = choose(config, state, _metrics(active_slots=10, total_ups=1005.0), now=160)
    assert (target, reason) == (10, "trial_window")
    target, reason, state = choose(config, state, _metrics(active_slots=10, total_ups=1005.0), now=220)
    assert (target, reason) == (8, "sweet_spot")
    assert state["sweet_spot"] == 8 and state["settle_until"] == 220 + 2 * 60

    target, reason, _ = choose(config, state, _metrics(active_slots=8), now=260)
    assert (target, reason) == (8, "settling")


def test_target_keeps_climbing_while_total_ups_improves():
    config = _config(start_slots=8, max_slots=16, step=2)
    state = {"target": 8, "mode": "performance"}
    _, _, state = choose(config, state, _metrics(), now=100)

    target, reason, state = choose(config, state, _metrics(active_slots=10, total_ups=1300.0), now=160)
    assert (target, reason) == (10, "trial_window")
    target, reason, state = choose(config, state, _metrics(active_slots=10, total_ups=1300.0), now=340)
    assert (target, reason) == (12, "trial_increase")
    assert state["sweet_spot"] == 10


def test_balanced_mode_uses_its_configured_cap():
    config = _config(max_slots=30, balanced_max_slots=26, min_slots=4)
    cap, reason = effective_max(config, _metrics(active_slots=20, temp_c=70.0), "balanced")
    assert (cap, reason) == (26, "balanced")


def test_cool_mode_caps_then_recovers_to_performance():
    config = _config(start_slots=12, max_slots=20, cool_max_slots=8, mode="cool")
    state = {"target": 12, "mode": "cool"}

    target, reason, _ = choose(config, state, _metrics(active_slots=12, temp_c=75.0), now=100)
    assert (target, reason) == (8, "mode_cap")

    config = _config(start_slots=12, max_slots=20, mode="performance")
    state = {"target": 8, "mode": "cool"}
    target, reason, state = choose(config, state, _metrics(active_slots=8, temp_c=75.0), now=160)
    assert state["mode"] == "performance"
    assert (target, reason) == (10, "trial_increase")


def test_manual_target_drains_without_starting_more_worlds():
    config = _config(min_slots=4, manual_target=5)
    state = {"target": 16, "mode": "performance"}
    cohorts = [
        Cohort("old", Path("old"), 0, running=6, queued=10, oldest=1),
        Cohort("new", Path("new"), 0, running=4, queued=10, oldest=2),
    ]

    allotment = allocate(5, cohorts)
    assert allotment == {"old": 6, "new": 4}

    # Merge note (O1, 2026-11-15): the harness scheduler (4818e4a7) made the
    # manual target a ceiling, so the drain now reports "manual_ceiling".
    target, reason, _ = choose(config, state, _metrics(active_slots=10), now=100)
    assert (target, reason) == (5, "manual_ceiling")

    config["manual_target"] = 0
    target, reason, _ = choose(config, state, _metrics(active_slots=10), now=160)
    assert (target, reason) == (0, "manual_ceiling")


def test_allocate_gives_new_slots_round_robin_oldest_first():
    cohorts = [
        Cohort("old", Path("old"), 0, running=6, queued=10, oldest=1),
        Cohort("new", Path("new"), 0, running=4, queued=10, oldest=2),
    ]

    assert allocate(12, cohorts) == {"old": 6, "new": 6}
    assert allocate(16, cohorts) == {"old": 8, "new": 8}


def test_thermal_derating_lowers_the_effective_maximum():
    config = _config(min_slots=4, max_slots=20, temp_hard_c=90.0)
    cap, reason = effective_max(config, _metrics(active_slots=12, temp_c=91.0), "performance")
    assert (cap, reason) == (10, "thermal_hard")


def test_no_ups_measurement_holds_the_starting_target():
    config = _config(start_slots=12)
    state = {"target": 12, "mode": "performance"}

    target, reason, _ = choose(config, state, _metrics(ups_p95=None, ups_p98=None), now=100)
    assert (target, reason) == (12, "no_measurement")


def test_world_ups_reads_the_decision_log(tmp_path):
    world = tmp_path / "world"
    (world / "logs").mkdir(parents=True)
    (world / "logs/laya-runner.log").write_text(
        "+0s DECISION 0 phase=C0 tick=1000 need=x p=1: starter\n"
        "+60s DECISION 1 phase=C0 tick=8200 need=x p=1: starter\n"
    )
    (world / "laya-runner.heartbeat.json").write_text(json.dumps({"elapsed_s": 60}))

    assert world_ups(world, 120) == 120.0


def test_cli_configures_start_max_and_manual_target(tmp_path):
    root = tmp_path / "host"

    # Merge note (O1): the harness scheduler validates balanced_max <= max (default 26).
    main(["--root", str(root), "configure", "--start", "10", "--max", "18", "--cool-max", "8",
          "--balanced-max", "14"])
    main(["--root", str(root), "target", "12"])

    config = json.loads((root / "config.json").read_text())
    assert (config["start_slots"], config["max_slots"], config["cool_max_slots"]) == (10, 18, 8)
    assert config["manual_target"] == 12

    main(["--root", str(root), "clear-target"])
    assert json.loads((root / "config.json").read_text())["manual_target"] is None


def test_cycle_publishes_the_gate_that_frozen_cohort_budgets_already_read(tmp_path):
    import time
    from tools.laya_host_scheduler import cycle

    registry = tmp_path / "experiments"
    cohort = registry / "cohort"
    cohort.mkdir(parents=True)
    (cohort / "job-status.json").write_text(json.dumps({
        "name": "cohort",
        "updated": time.time(),
        "controller": {"slots": 20},
        "jobs": [{"id": "job", "status": "running", "started": time.time() - 100}],
    }))
    root = tmp_path / "host"
    config = _config(start_slots=12, max_slots=16, mode="performance")

    report = cycle(config, {"target": 12, "mode": "performance"}, registry=registry, root=root)

    gate = json.loads((registry / "_host-scheduler-gate" / "job-status.json").read_text())
    assert gate["controller"]["slots"] == report["target_slots"]
    assert gate["jobs"][0]["host_occupied_at_start"] is True
    assert all(item["name"] != "_host-scheduler-gate" for item in report["cohorts"])


def test_hot_windows_hold_the_cap_instead_of_collapsing_every_cycle():
    config = _config(thermal_samples=1, start_slots=12, max_slots=16, min_slots=4, temp_limit_c=88.0, mode="performance")
    state = {"target": 12, "mode": "performance"}

    first, reason, state = choose(config, state, _metrics(active_slots=13, temp_c=89.9), now=100)
    second, reason2, _ = choose(config, state, _metrics(active_slots=13, temp_c=89.9), now=280)

    assert (first, reason) == (12, "thermal")
    assert (second, reason2) == (12, "settling")


def test_an_incomplete_trial_waits_for_its_worlds_instead_of_false_reverting():
    config = _config(start_slots=8, max_slots=16, min_ups_p95=105, min_ups_p98=95, window_seconds=60)
    state = {"target": 10, "mode": "performance", "trial_base": 8, "trial_total_ups": 1000.0,
             "trial_started": 100.0}

    target, reason, state = choose(config, state, _metrics(active_slots=9, ups_samples=9, total_ups=1005.0), now=160)
    assert (target, reason) == (10, "trial_wait")

    target, reason, state = choose(config, state, _metrics(active_slots=9, ups_samples=9, total_ups=1005.0), now=400)
    assert (target, reason) == (8, "trial_incomplete")
    assert state.get("sweet_spot") is None


def test_trial_cannot_delay_thermal_memory_or_liveness_caps():
    config = _config(start_slots=24, max_slots=30, temp_limit_c=93, temp_hard_c=95)
    for changes, expected in [
        ({"temp_c": 96}, (22, "thermal_hard")),
        ({"available_gb": 1}, (23, "memory")),
        ({"unstable": ["world"]}, (23, "runner_unstable")),
    ]:
        state = {"target": 26, "mode": "performance", "trial_base": 24,
                 "trial_total_ups": 2800, "trial_started": 100}
        target, reason, state = choose(config, state, _metrics(active_slots=24, **changes), now=160)
        assert (target, reason) == expected
        assert state["trial_base"] is None


def test_trial_waits_a_full_window_after_all_worlds_are_measured():
    config = _config(start_slots=8, max_slots=16, window_seconds=180)
    state = {"target": 10, "mode": "performance", "trial_base": 8,
             "trial_total_ups": 1000, "trial_started": 100}
    metrics = _metrics(active_slots=10, total_ups=1300)
    assert choose(config, state, metrics, now=160)[:2] == (10, "trial_window")
    assert choose(config, state, metrics, now=280)[:2] == (10, "trial_window")
    assert choose(config, state, metrics, now=340)[:2] == (12, "trial_increase")


def test_a_timed_target_clears_its_ceiling_when_it_expires(tmp_path):
    # Merge note (O1, 2026-11-15): renamed from ..._restores_the_previous_target_...
    # The harness scheduler (4818e4a7) treats a manual target as a ceiling and,
    # on expiry, restores the prior ceiling (see test_temporary_ceilings_restore_prior_policy)
    # rather than forcing the slot target back; the hill climb resumes from here.
    import time
    from tools.laya_host_scheduler import cycle

    root = tmp_path / "host"
    registry = tmp_path / "experiments"
    registry.mkdir()
    config = _config(start_slots=12, manual_target=8, temp_limit_c=200.0, temp_hard_c=200.0,
                     manual_target_until=time.time() + 0.1, manual_previous_target=18)
    report = cycle(config, {"target": 8, "mode": "performance"}, registry=registry, root=root,
                   now=time.time() + 2)
    assert report["manual_target"] is None
    assert "manual_ceiling" not in report["observed_constraints"]
    saved = json.loads((root / "config.json").read_text())
    assert saved["manual_target"] is None and saved["manual_target_until"] is None


def test_pause_and_resume_cli_control_the_manual_target(tmp_path):
    root = tmp_path / "host"
    (root).mkdir(parents=True)
    (root / "state.json").write_text(json.dumps({"target": 18, "mode": "performance"}))
    main(["--root", str(root), "pause", "--for", "2h"])
    config = json.loads((root / "config.json").read_text())
    assert config["manual_target"] == 0
    assert config["manual_target_until"] > 0

    main(["--root", str(root), "resume"])
    config = json.loads((root / "config.json").read_text())
    assert config["manual_target"] is None
    assert json.loads((root / "state.json").read_text())["target"] == 18


def test_bump_restarts_the_search_from_a_new_target_instead_of_pinning_it(tmp_path):
    root = tmp_path / "host"
    root.mkdir(parents=True)
    (root / "state.json").write_text(json.dumps({"target": 18, "mode": "performance", "sweet_spot": 18}))
    main(["--root", str(root), "target", "20"])
    main(["--root", str(root), "bump", "+2"])
    config = json.loads((root / "config.json").read_text())
    state = json.loads((root / "state.json").read_text())
    assert config["manual_target"] is None and config["manual_previous_target"] is None
    assert state["target"] == 20 and state["sweet_spot"] is None

    # Automatic control resumes from the bumped target: an unhealthy window steps it down.
    target, reason, _ = choose(_config(step=1, unhealthy_samples=1), state, _metrics(active_slots=20, ups_p95=90.0))
    assert (target, reason) == (19, "unhealthy")


# Game-speed-relative UPS (harness branch, 7c41148b).
import pytest

from tools import laya_host_scheduler as host


def world(tmp_path, name, speed_field, ups):
    root = tmp_path/name
    (root/'logs').mkdir(parents=True)
    lines = [f'RUN START: ts=2026-11-05T10:00:00+05:30 command=run runner=laya-clean mode=live {speed_field} policy=guided']
    lines += [f'+{t}s DECISION {i} phase=C4 tick={int(t*ups)} need=wait' for i, t in enumerate(range(0, 181, 30))]
    (root/'logs/laya-runner.log').write_text('\n'.join(lines)+'\n')
    (root/'laya-runner.heartbeat.json').write_text(json.dumps({'elapsed_s': 180}))
    return root


@pytest.mark.fast
def test_floors_compare_one_x_equivalent_ups_and_show_measured(tmp_path):
    worlds = [world(tmp_path, 'fast', 'speed=2.0', 120), world(tmp_path, 'slow', 'speed=2.0', 100),
              world(tmp_path, 'legacy', 'decisions=unlimited', 60)]
    metrics = host.measure([host.Cohort('c', tmp_path, 0, 3, 0, 0, worlds)], window_s=180)
    assert metrics['game_speeds'] == [1.0, 2.0]
    assert metrics['measured_ups_mean'] == pytest.approx((120+100+60)/3)
    # A 2x world at 100 UPS is at 50 of 60 target: below a 52 floor, as a 1x world at 50 would be.
    assert metrics['ups_p98'] == pytest.approx(50, abs=.5)
    assert metrics['total_ups'] == pytest.approx(60+50+60)


def test_an_idle_gap_resumes_the_measured_sweet_spot_instead_of_climbing():
    config = _config(start_slots=4, max_slots=16, step=2)
    state = {"target": 4, "mode": "performance", "sweet_spot": 12}
    target, reason, _ = choose(config, state, _metrics(active_slots=0, queued=20, ups_samples=0,
                                                        ups_p95=None, ups_p98=None), now=100)
    assert (target, reason) == (12, "resume_sweet_spot")


def test_a_world_still_preparing_is_not_counted_unstable(tmp_path):
    import os
    import time
    world = tmp_path / "world"
    (world / "logs").mkdir(parents=True)
    # Just admitted: no heartbeat and no runner log yet, but the world directory is fresh.
    assert not _world_unstable(world, 600)
    old = time.time() - 3600
    os.utime(world / "logs", (old, old))
    os.utime(world, (old, old))
    assert _world_unstable(world, 600)  # no heartbeat, nothing written for an hour
    (world / "logs/laya-runner.log").write_text("starting\n", encoding="utf-8")
    os.utime(world, (old, old))
    assert not _world_unstable(world, 600)  # a fresh runner log means it is starting


def test_a_world_whose_runner_has_ended_is_finishing_not_unstable(tmp_path):
    import os
    import time
    world = tmp_path / "world"
    (world / "logs").mkdir(parents=True)
    log = world / "logs/laya-runner.log"
    heartbeat = world / "laya-runner.heartbeat.json"
    log.write_text("+10s DECISION 1 need=x tick=600\n+3481s SUMMARY: stop=stalled\n", encoding="utf-8")
    heartbeat.write_text('{"elapsed_s": 3481}', encoding="utf-8")
    old = time.time() - 300
    os.utime(heartbeat, (old, old))
    assert _world_unstable(world, 600)  # stale heartbeat while the runner should still be running
    log.write_text(log.read_text() + "+3481s RUN END\n", encoding="utf-8")
    assert not _world_unstable(world, 600)  # it finished; the job is stopping the server
    log.write_text(log.read_text() + "+3490s RUN START: a second segment\n", encoding="utf-8")
    assert _world_unstable(world, 600)  # only a trailing RUN END counts


def test_an_admitted_world_not_yet_created_by_prepare_is_starting(tmp_path):
    # Caught live: a reserved job's world directory did not exist yet, and each admission was cut back.
    assert not _world_unstable(tmp_path / "not-created-yet", 600)


def test_terminal_reserved_job_holds_slot_without_triggering_runner_unstable(tmp_path):
    # Caught live 2026-11-25 11:47 IST (ackit-198): one infrastructure_failure job that retained
    # admission_reserved=True was polled as an active world and collapsed target 14 -> 4.
    import os
    import time

    registry = tmp_path / "experiments"
    cohort = registry / "ackit"
    cohort.mkdir(parents=True)
    dead_world = tmp_path / "dead-world"
    dead_world.mkdir()
    old = time.time() - 3600
    os.utime(dead_world, (old, old))
    live_world = world(tmp_path, "live-world", "speed=2.0", 118)
    now = time.time()
    (cohort / "job-status.json").write_text(json.dumps({
        "name": "ackit",
        "updated": now,
        "jobs": [
            {"id": "failed-port", "status": "infrastructure_failure", "admission_reserved": True,
             "world": str(dead_world)},
            {"id": "healthy", "status": "running", "admission_reserved": True,
             "world": str(live_world), "started": now - 300},
        ],
    }))
    found = host.discover(registry, now=now)
    assert len(found) == 1
    assert found[0].running == 2  # conservative slot reservation preserved
    assert found[0].worlds == [live_world]  # dead terminal world not polled for liveness
    metrics = host.measure(found, window_s=180)
    assert metrics["unstable"] == []


def test_pre_boot_status_files_are_ignored_after_reboot(tmp_path, monkeypatch):
    # Caught live 2026-11-25 14:01 IST: pre-reboot job-status.json stayed <900s stale after reboot
    # and flagged 15 dead pre-boot running rows as runner_unstable.
    registry = tmp_path / "experiments"
    cohort = registry / "ackit"
    cohort.mkdir(parents=True)
    boot_epoch = 2_000_000_000.0
    monkeypatch.setattr(host, "_host_boot_time", lambda: boot_epoch)
    (cohort / "job-status.json").write_text(json.dumps({
        "name": "ackit",
        "updated": boot_epoch - 30.0,
        "jobs": [{"id": "pre-boot", "status": "running", "admission_reserved": True,
                  "world": str(tmp_path / "w")}],
    }))
    assert host.discover(registry, now=boot_epoch + 120.0) == []


def test_ephemeral_port_overlap_and_tcp_listen_rejection(tmp_path, monkeypatch):
    import socket
    from tools import laya_regression_scheduler as reg

    assert reg.ephemeral_port_overlap({"game_port_base": 44000, "rcon_port_base": 44300}, 198,
                                      ephemeral=(32768, 60999)) == ["game_port_base", "rcon_port_base"]
    assert reg.ephemeral_port_overlap({"game_port_base": 24000, "rcon_port_base": 24300}, 198,
                                      ephemeral=(32768, 60999)) == []
    monkeypatch.setattr(reg, "ephemeral_port_range", lambda: (32768, 60999))
    with pytest.raises(ValueError, match="ephemeral outgoing ports"):
        reg.validate_port_ranges({"game_port_base": 44000, "rcon_port_base": 44300}, 198, reject_ephemeral=True)

    # SO_REUSEADDR must still reject an active TCP LISTEN socket on rcon_port.
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    try:
        busy_tcp = listener.getsockname()[1]
        udp_probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        udp_probe.bind(("127.0.0.1", 0))
        free_udp = udp_probe.getsockname()[1]
        udp_probe.close()
        assert reg.ports_free(free_udp, busy_tcp) is False
    finally:
        listener.close()


def _stalled_cohort(registry: Path, *, now: float, last_admit: float, until: str = "2099-01-01T00:00:00+05:30") -> Path:
    cohort = registry / "laya-stalled"
    cohort.mkdir(parents=True, exist_ok=True)
    (cohort / "regression.json").write_text(json.dumps(
        {"game_port_base": 21000, "rcon_port_base": 21300, "until": until}))
    (cohort / "job-status.json").write_text(json.dumps({"updated": now, "last_admit": last_admit, "jobs": [
        {"id": "done", "status": "completed"}, {"id": "failed", "status": "infrastructure_failure"},
        {"id": "head", "status": "queued"}, {"id": "next", "status": "queued"}]}))
    (cohort / "coordinator-health.json").write_text(json.dumps({"pid": 4242, "state": "running", "wall": now}))
    return cohort


def test_admission_stall_names_the_head_job_whose_ports_are_taken(tmp_path):
    now = 1_800_000_000.0
    registry = tmp_path / "experiments"
    _stalled_cohort(registry, now=now, last_admit=now - 700)
    probed = []
    def taken(game, rcon):
        probed.append((game, rcon))
        return False
    stalls = host.admission_stalls(registry, now, ports_free=taken, process_start=lambda pid: now - 3600,
                                   holders=lambda game, rcon: [f"udp *:{game} cloudflared"])
    assert probed == [(21002, 21302)]  # the first queued job's index, not the first job's
    assert stalls == [{"cohort": "laya-stalled", "job": "head", "job_index": 2, "game_port_udp": 21002,
                       "rcon_port_tcp": 21302, "idle_seconds": 700, "queued": 2,
                       "holders": ["udp *:21002 cloudflared"]}]


@pytest.mark.parametrize("case", ["recent_admit", "ports_free", "fresh_coordinator", "dead_coordinator", "past_deadline"])
def test_admission_stall_stays_quiet_without_a_blocked_idle_head_job(tmp_path, case):
    now = 1_800_000_000.0
    registry = tmp_path / "experiments"
    _stalled_cohort(registry, now=now, last_admit=now - (300 if case == "recent_admit" else 700),
                    until="2020-01-01T00:00:00+05:30" if case == "past_deadline" else "2099-01-01T00:00:00+05:30")
    start = {"fresh_coordinator": now - 120, "dead_coordinator": None}.get(case, now - 3600)
    stalls = host.admission_stalls(registry, now, ports_free=lambda game, rcon: case == "ports_free",
                                   process_start=lambda pid: start, holders=lambda game, rcon: [])
    assert stalls == []


def test_admission_stall_probe_sees_a_held_udp_game_port(tmp_path):
    import socket
    # The TCP number is taken from the kernel too: another process may hold the UDP port's number on TCP
    # (2026-11-27: a local service held TCP 47000 when the kernel handed out UDP 47000).
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    probe.bind(("127.0.0.1", 0))
    tcp_port = probe.getsockname()[1]
    probe.close()
    holder = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    holder.bind(("127.0.0.1", 0))
    try:
        port = holder.getsockname()[1]
        assert host._ports_free(port, tcp_port) is False
    finally:
        holder.close()
    assert host._ports_free(port, tcp_port) is True


def test_cycle_publishes_admission_stalls_for_the_supervisor(tmp_path, monkeypatch):
    now = 1_800_000_000.0
    registry = tmp_path / "experiments"
    _stalled_cohort(registry, now=now, last_admit=now - 900)
    monkeypatch.setattr(host, "_process_start_epoch", lambda pid: now - 3600)
    monkeypatch.setattr(host, "_ports_free", lambda game, rcon: False)
    monkeypatch.setattr(host, "_port_holders", lambda game, rcon: ["udp *:21002"])
    report = host.cycle(_config(), {"target": 4, "mode": "performance"}, registry=registry,
                        root=tmp_path / "host", now=now)
    assert report["admission_stalls"][0]["job"] == "head" and "admission_stall" in report["observed_constraints"]
    assert json.loads((tmp_path / "host" / "target.json").read_text())["admission_stalls"] == report["admission_stalls"]


def test_admission_port_blocked_names_the_foreign_holder_after_a_minute_without_skipping(tmp_path):
    now = 1_800_000_000.0
    registry = tmp_path / "experiments"
    cohort = _stalled_cohort(registry, now=now, last_admit=now - 90)
    before = (cohort / "job-status.json").read_text()
    holder = [{"protocol": "udp", "port": 21002, "state": "UNCONN", "local": "0.0.0.0:21002", "peer": "0.0.0.0:*",
               "processes": [{"name": "cloudflared", "pid": 6906, "fd": 9}], "source": "ss"}]
    blocked = host.admission_port_blocked(registry, now, ports_free=lambda game, rcon: False,
                                          process_start=lambda pid: now - 3600, holders=lambda game, rcon: holder)
    assert blocked == [{"kind": "admission_port_blocked", "cohort": "laya-stalled", "job": "head", "job_index": 2,
                        "game_port_udp": 21002, "rcon_port_tcp": 21302, "blocked_seconds": 90, "holders": holder}]
    # Report-only: the head job is neither skipped nor rewritten, and the 10-minute alert is not raised yet.
    assert (cohort / "job-status.json").read_text() == before
    assert host.admission_stalls(registry, now, ports_free=lambda game, rcon: False,
                                 process_start=lambda pid: now - 3600, holders=lambda game, rcon: []) == []
    for quiet in ({"ports_free": lambda game, rcon: True, "process_start": lambda pid: now - 3600},
                  {"ports_free": lambda game, rcon: False, "process_start": lambda pid: now - 30}):
        assert host.admission_port_blocked(registry, now, holders=lambda game, rcon: holder, **quiet) == []


def test_port_socket_holders_parse_ss_and_fall_back_to_proc_net(tmp_path, monkeypatch):
    seen = []
    def fake_ss(argv, **_kwargs):
        seen.append(argv)
        stdout = ('UNCONN 0      0      0.0.0.0:21002 0.0.0.0:* users:(("cloudflared",pid=6906,fd=9),("docker-proxy",pid=7,fd=3))\n'
                  if "-u" in argv else "")
        return SimpleNamespace(returncode=0, stdout=stdout)
    sockets = host._ss_sockets("udp", 21002, run=fake_ss)
    assert seen[0] == ["ss", "-H", "-n", "-p", "-a", "-u", "sport = :21002"]
    assert sockets == [{"protocol": "udp", "port": 21002, "state": "UNCONN", "local": "0.0.0.0:21002",
                        "peer": "0.0.0.0:*", "source": "ss", "processes": [
                            {"name": "cloudflared", "pid": 6906, "fd": 9}, {"name": "docker-proxy", "pid": 7, "fd": 3}]}]
    assert host._ss_sockets("tcp", 21302, run=fake_ss) == []
    def missing(*_a, **_k):
        raise FileNotFoundError("ss")
    assert host._ss_sockets("udp", 21002, run=missing) is None
    # Without ss, the kernel tables still name the socket's uid and inode (21002 = 0x520A).
    (tmp_path / "udp").write_text("  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n"
                                  "  1: 00000000:520A 00000000:0000 07 00000000:00000000 00:00000000 00000000   967        0 16738 2\n"
                                  "  2: 00000000:14E9 00000000:0000 07 00000000:00000000 00:00000000 00000000     0        0 41280 2\n")
    assert host._proc_net_sockets("udp", 21002, proc=tmp_path) == [
        {"protocol": "udp", "port": 21002, "state": "07", "local": "00000000:520A", "peer": "00000000:0000",
         "uid": 967, "inode": 16738, "processes": [], "source": "/proc/net/udp"}]
    monkeypatch.setattr(host, "_ss_sockets", lambda protocol, port: None)
    monkeypatch.setattr(host, "_proc_net_sockets", lambda protocol, port: [{"protocol": protocol, "port": port}])
    assert host._port_socket_holders(21002, 21302) == [{"protocol": "udp", "port": 21002}, {"protocol": "tcp", "port": 21302}]


@pytest.mark.parametrize("last_admit", ["soon", {"tick": 1}, [1], "nan"])
def test_malformed_last_admit_falls_back_to_the_coordinator_start(tmp_path, last_admit):
    now = 1_800_000_000.0
    registry = tmp_path / "experiments"
    cohort = _stalled_cohort(registry, now=now, last_admit=0)
    status = json.loads((cohort / "job-status.json").read_text())
    (cohort / "job-status.json").write_text(json.dumps({**status, "last_admit": last_admit}))
    probe = dict(ports_free=lambda game, rcon: False, process_start=lambda pid: now - 700)
    assert [e["blocked_seconds"] for e in host.admission_port_blocked(registry, now, holders=lambda g, r: [], **probe)] == [700]
    assert [e["idle_seconds"] for e in host.admission_stalls(registry, now, holders=lambda g, r: [], **probe)] == [700]


NON_UTF8_SS = ('import sys; sys.stdout.buffer.write(b"UNCONN 0 0 0.0.0.0:21002 0.0.0.0:* '
               'users:((\\"caf\\xe9\\xff\\",pid=5,fd=3))\\n")')


def test_ss_readers_decode_undecodable_bytes_without_raising(monkeypatch):
    import subprocess
    import sys
    real_run = subprocess.run
    def fake_ss(argv, **kwargs):  # the real decoding path, fed bytes that are not UTF-8
        return real_run([sys.executable, "-c", NON_UTF8_SS], **kwargs)
    [socket_row] = host._ss_sockets("udp", 21002, run=fake_ss)
    assert socket_row["processes"] == [{"name": "caf��", "pid": 5, "fd": 3}]
    monkeypatch.setattr(host.subprocess, "run", fake_ss)
    assert host._port_holders(21002, 21302)[0].startswith("UNCONN 0 0 0.0.0.0:21002")


def test_a_failing_port_diagnostic_cannot_block_publication_or_the_stall_alert(tmp_path, monkeypatch):
    now = 1_800_000_000.0
    registry = tmp_path / "experiments"
    _stalled_cohort(registry, now=now, last_admit=now - 900)
    monkeypatch.setattr(host, "_process_start_epoch", lambda pid: now - 3600)
    monkeypatch.setattr(host, "_ports_free", lambda game, rcon: False)
    monkeypatch.setattr(host, "_port_holders", lambda game, rcon: ["udp *:21002"])
    def broken(*_args, **_kwargs):
        raise RuntimeError("probe exploded")
    monkeypatch.setattr(host, "admission_port_blocked", broken)
    report = host.cycle(_config(), {"target": 4, "mode": "performance"}, registry=registry,
                        root=tmp_path / "host", now=now)
    assert report["admission_port_blocked"] == [] and report["admission_port_blocked_error"] == "RuntimeError: probe exploded"
    assert report["admission_stalls"][0]["job"] == "head" and "admission_stall" in report["observed_constraints"]
    assert json.loads((tmp_path / "host" / "target.json").read_text())["target_slots"] == report["target_slots"]
    # A failing holder probe still reports the blocked job, with the probe error.
    monkeypatch.undo()
    blocked = host.admission_port_blocked(registry, now, ports_free=lambda game, rcon: False,
                                          process_start=lambda pid: now - 3600, holders=broken)
    assert blocked[0]["job"] == "head" and blocked[0]["holders"] == []
    assert blocked[0]["holders_error"] == "RuntimeError: probe exploded"


def test_cycle_publishes_port_blocks_before_the_stall_alert(tmp_path, monkeypatch):
    now = 1_800_000_000.0
    registry = tmp_path / "experiments"
    _stalled_cohort(registry, now=now, last_admit=now - 120)
    monkeypatch.setattr(host, "_process_start_epoch", lambda pid: now - 3600)
    monkeypatch.setattr(host, "_ports_free", lambda game, rcon: False)
    monkeypatch.setattr(host, "_port_socket_holders", lambda game, rcon: [{"protocol": "udp", "port": game}])
    report = host.cycle(_config(), {"target": 4, "mode": "performance"}, registry=registry,
                        root=tmp_path / "host", now=now)
    assert report["admission_port_blocked"][0]["job"] == "head" and report["admission_stalls"] == []
    assert "admission_port_blocked" in report["observed_constraints"]
    assert "admission_stall" not in report["observed_constraints"]


def test_total_ups_scales_with_active_slots_and_prefers_higher_aggregate_ups(tmp_path):
    # Measure 13 of 15 active 2x worlds (2 preparing/warming up): Total UPS must
    # scale mean_UPS * active_slots instead of undercounting by sample count.
    worlds = [world(tmp_path, f"w{i}", "speed=2.0", 110.0) for i in range(13)]
    metrics = host.measure([host.Cohort("c", tmp_path, 0, 15, 20, 0, worlds)], window_s=180)
    assert metrics["active_slots"] == 15
    assert metrics["ups_samples"] == 13
    assert metrics["total_ups"] == pytest.approx(55.0 * 15)
    assert metrics["measured_total_ups"] == pytest.approx(110.0 * 15)

    # 110 x 9 (990) -> 105 x 12 (1260): keep climbing when Total UPS increases.
    config = _config(start_slots=9, max_slots=24, step=3, min_ups_p95=50.0, min_ups_p98=41.5,
                     growth_margin_ups=0.0, min_total_ups_gain=0.0, window_seconds=60)
    state = {"target": 9, "mode": "performance"}
    t, reason, state = choose(config, state, _metrics(active_slots=9, ups_samples=8, ups_p95=55.0, ups_p98=54.0,
                                                      ups_mean=55.0, total_ups=55.0 * 9), now=100)
    assert (t, reason) == (12, "trial_increase")
    t, reason, state = choose(config, state, _metrics(active_slots=12, ups_samples=10, ups_p95=52.5, ups_p98=51.0,
                                                      ups_mean=52.5, total_ups=52.5 * 12), now=160)
    assert (t, reason) == (12, "trial_window")
    t, reason, state = choose(config, state, _metrics(active_slots=12, ups_samples=10, ups_p95=52.5, ups_p98=51.0,
                                                      ups_mean=52.5, total_ups=52.5 * 12), now=220)
    assert (t, reason) == (15, "trial_increase")
    assert state["sweet_spot"] == 12

    # 110 x 17 (1870) vs 100 x 18 (1800): revert to 17 when Total UPS drops.
    config1 = _config(start_slots=17, max_slots=24, step=1, min_ups_p95=50.0, min_ups_p98=41.5,
                      growth_margin_ups=0.0, min_total_ups_gain=0.0, window_seconds=60)
    state1 = {"target": 17, "mode": "performance"}
    t, reason, state1 = choose(config1, state1, _metrics(active_slots=17, ups_samples=15, ups_p95=55.0, ups_p98=54.0,
                                                         ups_mean=55.0, total_ups=55.0 * 17), now=100)
    assert (t, reason) == (18, "trial_increase")
    t, reason, state1 = choose(config1, state1, _metrics(active_slots=18, ups_samples=15, ups_p95=50.0, ups_p98=49.0,
                                                         ups_mean=50.0, total_ups=50.0 * 18), now=160)
    assert (t, reason) == (18, "trial_window")
    t, reason, state1 = choose(config1, state1, _metrics(active_slots=18, ups_samples=15, ups_p95=50.0, ups_p98=49.0,
                                                         ups_mean=50.0, total_ups=50.0 * 18), now=220)
    assert (t, reason) == (17, "sweet_spot")
    assert state1["sweet_spot"] == 17


def test_discover_and_admission_stalls_skip_stale_and_idle_archived_status_files(tmp_path, monkeypatch):
    import os
    import time

    registry = tmp_path / "experiments"
    archived = registry / "laya-archived"
    archived.mkdir(parents=True)
    archived_status = archived / "job-status.json"
    archived_status.write_text("{not-json-must-not-be-read", encoding="utf-8")
    (archived / "regression.json").write_text(json.dumps({
        "until": "2099-01-01T00:00:00+05:30", "game_port_base": 21000, "rcon_port_base": 21300,
    }), encoding="utf-8")
    (archived / "coordinator-health.json").write_text(json.dumps({"state": "stopped", "pid": 999999}), encoding="utf-8")
    old = time.time() - 7200
    os.utime(archived_status, (old, old))

    active = registry / "laya-long-running"
    active.mkdir()
    status = active / "job-status.json"
    status.write_text(json.dumps({"updated": old, "jobs": [{"status": "running", "world": str(active / "world")}]}))
    os.utime(status, (old, old))
    monkeypatch.setattr(host, "_host_boot_time", lambda: old - 60)
    read_calls = []
    real_read = host._read_json
    def spy_read(path, fallback):
        read_calls.append(path)
        return real_read(path, fallback)
    monkeypatch.setattr(host, "_read_json", spy_read)

    assert host.discover(registry, stale_seconds=900) == []
    assert archived_status not in read_calls
    assert host.admission_stalls(registry, time.time(), process_start=lambda pid: None) == []
    assert archived_status not in read_calls

    health_path = active / "coordinator-health.json"
    now = time.time()
    health = {"state": "running", "wall": now, "clock_regressed": False, "cohort_root": str(active),
              "pid": os.getpid(), "creation_token": host.process_identity()["start_ticks"]}
    health_path.write_text(json.dumps(health))
    cohort, = host.discover(registry, stale_seconds=900)
    assert cohort.running == 1 and cohort.worlds == [active / "world"]
    assert archived_status not in read_calls

    health["creation_token"] += 1
    health_path.write_text(json.dumps(health))
    assert host.discover(registry, stale_seconds=900) == []


def test_package_temp_supports_intel_package_id_and_skips_unreadable_zones(tmp_path, monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(
        host.subprocess,
        "run",
        lambda *_a, **_k: SimpleNamespace(stdout="coretemp-isa-0000\nPackage id 0:  +74.0°C  (high = +100.0°C)\n"),
    )
    assert host._package_temp_c() == 74.0

    # Fallback skips empty/unreadable thermal zones (e.g. iwlwifi_1) instead of returning None.
    monkeypatch.setattr(host.subprocess, "run", lambda *_a, **_k: SimpleNamespace(stdout="no package header\n"))
    z_ok = tmp_path / "thermal_zone7"
    z_bad = tmp_path / "thermal_zone8"
    z_ok.mkdir()
    z_bad.mkdir()
    (z_ok / "temp").write_text("75000\n", encoding="utf-8")
    (z_bad / "temp").write_text("", encoding="utf-8")
    real_path = host.Path
    monkeypatch.setattr(host, "Path", lambda p: tmp_path if str(p) == "/sys/class/thermal" else real_path(p))
    assert host._package_temp_c() == 75.0
