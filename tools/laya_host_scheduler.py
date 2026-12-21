#!/usr/bin/env python3
# Path: tools/laya_host_scheduler.py | Purpose: One host-wide Laya slot budget with a measured sweet spot, power/thermal derating, and graceful drain.

"""Host-wide Laya slot scheduler.

The cohort supervisors each know their own queue; this scheduler owns how many
Factorio worlds the whole host may run. It publishes one atomic target that
every new cohort reads, so two cohorts cannot independently grow past the host.

The target starts at ``start_slots``. Each window it climbs toward
``max_slots`` while measured aggregate UPS keeps improving, and backs off on a
plateau, a low UPS tail, high package temperature, low memory, or coordinator
instability. A manual ``target`` is a drain ceiling: no new worlds start above
it, but running worlds are never killed. ``mode cool`` applies the same drain
to ``cool_max_slots`` and a lower temperature ceiling.

Run it under a user systemd unit on the host that owns the campaigns::

    python tools/laya_host_scheduler.py --root data/laya-host run --interval 60

Control it with::

    ... configure --start 24 --max 30 --balanced-max 26 --cool-max 20
    ... target 14          # gradual drain to 14
    ... mode cool          # or performance/balanced/auto
    ... status
"""

from __future__ import annotations

import argparse
import datetime as dt
import contextlib
import fcntl
import hashlib
import json
import math
import os
import re
import socket
import statistics
import subprocess
import time
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ROOT = ROOT / "data/laya-host"
DEFAULT_REGISTRY = ROOT / "data/laya-experiments"

OCCUPYING = {"preparing", "running"}
ACTIVE_QUEUE = {"queued", "preparing", "running"}
DECISION = re.compile(r"^\+(\d+)s DECISION \d+ .*?\btick=(\d+)", re.M)
RUN_SPEED = re.compile(r"^RUN START: .*?\bspeed=([0-9.]+)")
TAIL_BYTES = 262144
PROTOCOL = 1
SOURCE_HASH = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def process_identity():
    return {"protocol": PROTOCOL, "source_sha256": SOURCE_HASH, "pid": os.getpid(),
            "start_ticks": _process_start_ticks(os.getpid()), "script": str(Path(__file__).resolve())}

DEFAULTS: dict[str, Any] = {
    "start_slots": 24,
    "max_slots": 30,
    "min_slots": 4,
    "step": 2,
    "cool_step": 1,
    "window_seconds": 180,
    "stale_seconds": 900,
    "min_ups_p95": 105.0,
    "min_ups_p98": 95.0,
    "growth_margin_ups": 5.0,
    "min_total_ups_gain": 0.02,
    "temp_limit_c": 93.0,
    "temp_hard_c": 95.0,
    "cool_max_slots": 20,
    "balanced_max_slots": 26,
    "cool_temp_limit_c": 85.0,
    "temp_recover_margin_c": 2.0,
    "memory_min_gb": 4.5,
    "settle_windows": 4,
    "thermal_samples": 3,
    "unhealthy_samples": 2,
    "mode": "auto",
    "manual_target": None,
    "manual_target_until": None,
    "manual_previous_target": None,
    "publish_gate": True,
}


def _atomic(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            json.dump(data, handle, indent=2, sort_keys=True, allow_nan=False)
            handle.write("\n")
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
    temporary.replace(path)


@contextlib.contextmanager
def control_lock(root: Path):
    root.mkdir(parents=True, exist_ok=True)
    with (root / "control.lock").open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def _read_json(path: Path, fallback: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fallback


def _available_gb() -> float | None:
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) / 1048576
    except OSError:
        pass
    return None


def _package_temp_c() -> float | None:
    try:
        result = subprocess.run(["sensors"], capture_output=True, text=True, timeout=3)
        matches = [
            float(value)
            for value in re.findall(r"(?:Tctl|Package id \d+):\s+\+([0-9.]+)", result.stdout)
        ]
        if matches:
            return max(matches)
    except (OSError, subprocess.SubprocessError):
        pass
    readings: list[float] = []
    for zone in sorted(Path("/sys/class/thermal").glob("thermal_zone*/temp")):
        try:
            readings.append(int(zone.read_text().strip()) / 1000.0)
        except (OSError, ValueError):
            continue
    return max(readings) if readings else None


def _power_profile() -> str:
    try:
        return subprocess.check_output(["powerprofilesctl", "get"], text=True, timeout=3).strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def _mode_from_profile(profile: str) -> str:
    return {
        "performance": "performance",
        "balanced": "balanced",
        "power-saver": "cool",
    }.get(profile, "balanced")


def _percentile(values: Iterable[float], quantile: float) -> float | None:
    ordered = sorted(float(value) for value in values)
    if not ordered:
        return None
    position = (len(ordered) - 1) * quantile
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def _tail(path: Path, size: int = TAIL_BYTES) -> str:
    file_size = path.stat().st_size
    with path.open("rb") as handle:
        handle.seek(max(0, file_size - size))
        return handle.read().decode(errors="replace")


def world_speed(log: Path) -> float:
    """Live game speed the runner logged at start; worlds without it ran at 1x."""
    try:
        with log.open("rb") as handle:
            match = RUN_SPEED.match(handle.readline(4096).decode(errors="replace"))
    except OSError:
        return 1.0
    speed = float(match.group(1)) if match else 1.0
    return speed if speed > 0 else 1.0


def _decision_window(world: Path, window_s: float) -> tuple[float | None, int | None]:
    """Return historical UPS and the latest decision time of a still-running world."""
    log = world / "logs/laya-runner.log"
    heartbeat = world / "laya-runner.heartbeat.json"
    if not log.exists() or not heartbeat.exists():
        return None, None
    try:
        tail = _tail(log)
    except OSError:
        return None, None
    points = [(int(elapsed), int(tick)) for elapsed, tick in DECISION.findall(tail)]
    if not points:
        return None, None
    last_elapsed = points[-1][0]
    recent = [point for point in points if point[0] >= last_elapsed - window_s]
    span = recent[-1][0] - recent[0][0] if len(recent) > 1 else 0
    if span < min(60.0, window_s / 2) or recent[-1][1] <= recent[0][1]:
        return None, None
    ups = (recent[-1][1] - recent[0][1]) / span
    return ups, None if RUN_END.search(tail.rstrip() + "\n") else last_elapsed


def world_ups(world: Path, window_s: float) -> float | None:
    """Measured game updates per second from one runner's decision log."""
    return _decision_window(world, window_s)[0]


#: The runner's last log line (training/laya_run_log.py). After it the job is shutting the world down.
RUN_END = re.compile(r"^\+\d+s RUN END\s*\Z", re.M)


def _world_unstable(world: Path, window_s: float) -> bool:
    log = world / "logs/laya-runner.log"
    heartbeat = world / "laya-runner.heartbeat.json"
    # A runner that wrote RUN END has finished; its heartbeat stops while the job stops the server and
    # collects evidence. Counting that as instability cut the target by one at every job completion
    # (22 of 23 runner_unstable cuts on 17 November came within 10 minutes of a runner exit).
    try:
        if log.exists() and RUN_END.search(_tail(log).rstrip() + "\n"):
            return False
    except OSError:
        pass
    if not heartbeat.exists():
        # A world that is still preparing has no heartbeat yet; treating that
        # as instability collapsed the host target to min_slots at every
        # cohort start and forced a ~9 min/slot climb. A world directory or
        # runner log written in the last ten minutes means it is starting,
        # not sick; preparation runs before the runner log exists.
        # A just-admitted job has no world directory until prepare creates it; that is starting too
        # (17 November: every admission was cut back as runner_unstable, parking the target at 4).
        try:
            if not world.exists():
                return False
            if any(path.exists() and time.time() - path.stat().st_mtime < 600 for path in (log, world)):
                return False
        except OSError:
            pass
        return True
    try:
        if time.time() - heartbeat.stat().st_mtime > 60:
            return True
        beat = json.loads(heartbeat.read_text(encoding="utf-8"))
        last_elapsed = 0
        if log.exists():
            points = DECISION.findall(_tail(log))
            if points:
                last_elapsed = int(points[-1][0])
        gap = float(beat.get("elapsed_s", last_elapsed)) - last_elapsed
        if gap > 600:
            return True
    except (OSError, ValueError):
        return True
    return False


@dataclass
class Cohort:
    name: str
    path: Path
    updated: float
    running: int
    queued: int
    oldest: float
    worlds: list[Path] = field(default_factory=list)


def _host_boot_time() -> float | None:
    """Host boot epoch from /proc/stat; cohorts updated before it cannot own live processes."""
    try:
        for line in Path("/proc/stat").read_text(encoding="utf-8").splitlines():
            if line.startswith("btime "):
                return float(line.split()[1])
    except (OSError, ValueError, IndexError):
        pass
    return None


_DISCOVER_CACHE: dict[Path, tuple[tuple[int, int, int, int], dict[str, Any] | None]] = {}
_DISCOVER_CACHE_LIMIT = 512


def _stat_sig(path: Path) -> tuple[int, int, int, int] | None:
    try:
        st = path.stat()
        return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)
    except OSError:
        return None


def _live_coordinator(cohort: Path, now: float, boot_time: float | None) -> bool:
    """Check liveness separately from the job ledger, which only changes on transitions."""
    path = cohort / "coordinator-health.json"
    sig = _stat_sig(path)
    if sig is None or not 0 <= now - sig[3] / 1e9 <= 30:
        return False
    health = _read_json(path, {})
    if not isinstance(health, dict) or health.get("state") != "running":
        return False
    wall, pid, token = (health.get(key) for key in ("wall", "pid", "creation_token"))
    return (
        health.get("cohort_root") == str(cohort.resolve())
        and health.get("clock_regressed") is False
        and type(wall) in (int, float) and 0 <= now - wall <= 30
        and (boot_time is None or wall >= boot_time)
        and type(pid) is int and pid > 0 and type(token) is int and token > 0
        and _process_start_ticks(pid) == token
    )


def _summarize_status(status_path: Path, sig: tuple[int, int, int, int]) -> dict[str, Any] | None:
    cached = _DISCOVER_CACHE.get(status_path)
    if cached is not None and cached[0] == sig:
        return cached[1]
    data = _read_json(status_path, None)
    summary: dict[str, Any] | None = None
    if isinstance(data, dict):
        jobs = data.get("jobs")
        if isinstance(jobs, list) and any(
            isinstance(job, dict) and (job.get("status") in ACTIVE_QUEUE or job.get("admission_reserved"))
            for job in jobs
        ):
            updated = float(data.get("updated") or (sig[3] / 1e9))
            running = [job for job in jobs if isinstance(job, dict) and
                       (job.get("status") in OCCUPYING or job.get("admission_reserved"))]
            queued = sum(1 for job in jobs if isinstance(job, dict) and job.get("status") == "queued")
            started = [float(job["started"]) for job in jobs if isinstance(job, dict) and job.get("started")]
            oldest = min(started) if started else updated
            # Terminal jobs that retained admission_reserved still count toward conservative
            # slot occupancy above, but are not live runners and must not trigger runner_unstable.
            worlds = [Path(job["world"]) for job in running
                      if job.get("status") in OCCUPYING and job.get("world")]
            summary = {
                "updated": updated,
                "running": len(running),
                "queued": queued,
                "oldest": oldest,
                "worlds": worlds,
            }
    if len(_DISCOVER_CACHE) >= _DISCOVER_CACHE_LIMIT:
        _DISCOVER_CACHE.clear()
    _DISCOVER_CACHE[status_path] = (sig, summary)
    return summary


def discover(registry: Path, *, now: float | None = None, stale_seconds: float = 900) -> list[Cohort]:
    wall_now = time.time()
    now = wall_now if now is None else now
    real_clock = abs(now - wall_now) < 60.0
    boot_time = _host_boot_time()
    cohorts: list[Cohort] = []
    for status_path in sorted(registry.glob("*/job-status.json")):
        if status_path.parent.name.startswith("_host-scheduler"):
            continue
        sig = _stat_sig(status_path)
        if sig is None:
            continue
        # Skip archived ledgers without parsing them. A long-running cohort
        # with no recent job transitions can still have a fresh coordinator pulse.
        coordinator_live = False
        if real_clock:
            mtime = sig[3] / 1e9
            if boot_time is not None and now >= boot_time and mtime < boot_time:
                continue
            if now - mtime > stale_seconds:
                coordinator_live = _live_coordinator(status_path.parent, now, boot_time)
                if not coordinator_live:
                    continue
        summary = _summarize_status(status_path, sig)
        if summary is None:
            continue
        updated = summary["updated"]
        if now - updated > stale_seconds and not (
            coordinator_live or _live_coordinator(status_path.parent, now, boot_time)
        ):
            continue
        # A status file written before this Linux boot cannot have live runners;
        # wait for controller recovery instead of flagging dead pre-boot worlds unstable.
        if boot_time is not None and now >= boot_time and updated < boot_time:
            continue
        cohorts.append(Cohort(
            name=status_path.parent.name,
            path=status_path.parent,
            updated=updated,
            running=summary["running"],
            queued=summary["queued"],
            oldest=summary["oldest"],
            worlds=list(summary["worlds"]),
        ))
    return cohorts


def _trial_sample_floor(active: int) -> int:
    """Minimum measured worlds required to judge Total UPS without locking out high-slot turnover."""
    if active <= 4:
        return max(1, active)
    return max(4, active - max(1, active // 6))


def measure(cohorts: list[Cohort], *, window_s: float) -> dict[str, Any]:
    # Floors and the climb use 1x-equivalent UPS (measured / game speed) so a
    # floor means the same share of target speed for 1x and 2x cohorts.
    samples: list[float] = []
    measured: list[float] = []
    six_x: list[float] = []
    speeds: set[float] = set()
    unstable: list[str] = []
    for cohort in cohorts:
        for world in cohort.worlds:
            ups, elapsed = _decision_window(world, window_s)
            unhealthy = _world_unstable(world, window_s)
            if ups is not None:
                speed = world_speed(world / "logs/laya-runner.log")
                measured.append(ups)
                samples.append(ups / speed)
                speeds.add(speed)
                if speed == 6 and not unhealthy and elapsed is not None:
                    # A heartbeat can keep advancing during a long operation.
                    # Do not count the old decision rate as current throughput.
                    try:
                        beat = json.loads((world / "laya-runner.heartbeat.json").read_text())
                        if abs(float(beat["elapsed_s"]) - elapsed) <= min(60, window_s / 2):
                            six_x.append(ups)
                    except (OSError, ValueError, TypeError, KeyError):
                        pass
            if unhealthy:
                unstable.append(f"{cohort.name}:{world.name}")
    active_slots = sum(cohort.running for cohort in cohorts)
    ups_mean = statistics.fmean(samples) if samples else None
    measured_ups_mean = statistics.fmean(measured) if measured else None
    # Aggregate Total UPS = mean_UPS * active_slots so 1-2 newly-starting worlds
    # do not undercount total throughput or distort N vs N+1 trial comparisons.
    total_ups = (ups_mean * active_slots) if (ups_mean is not None and active_slots > 0) else (sum(samples) if samples else None)
    measured_total_ups = (measured_ups_mean * active_slots) if (measured_ups_mean is not None and active_slots > 0) else (sum(measured) if measured else None)
    return {
        "active_slots": active_slots,
        "queued": sum(cohort.queued for cohort in cohorts),
        "ups_samples": len(samples),
        "ups_p95": _percentile(samples, 0.05),
        "ups_p98": _percentile(samples, 0.02),
        "ups_mean": ups_mean,
        "total_ups": total_ups,
        "measured_ups_mean": measured_ups_mean,
        "measured_total_ups": measured_total_ups,
        "game_speeds": sorted(speeds),
        "six_x": {"samples": len(six_x), "at_360_ups": sum(v >= 360 for v in six_x),
                  "min_ups": min(six_x, default=None)},
        "unstable": unstable,
        "temp_c": _package_temp_c(),
        "available_gb": _available_gb(),
        "power_profile": _power_profile(),
    }


def effective_max(config: dict[str, Any], metrics: dict[str, Any], mode: str) -> tuple[int, str]:
    maximum = int(config["max_slots"])
    minimum = 0 if config.get("manual_target") is not None and int(config["manual_target"]) < int(config["min_slots"]) else int(config["min_slots"])
    active = int(metrics["active_slots"])
    cap = maximum
    reason = mode
    if mode == "balanced":
        configured = config.get("balanced_max_slots")
        cap = max(minimum, int(configured) if configured is not None else round(maximum * 0.75))
    elif mode == "cool":
        cap = min(cap, int(config["cool_max_slots"]))
    temp = metrics.get("temp_c")
    limit = float(config["cool_temp_limit_c"] if mode == "cool" else config["temp_limit_c"])
    hard = float(config["temp_hard_c"])
    if temp is not None and temp >= hard:
        cap = min(cap, max(minimum, active - 2))
        reason = "thermal_hard"
    elif temp is not None and temp >= limit:
        cap = min(cap, max(minimum, active - 1))
        reason = "thermal"
    available = metrics.get("available_gb")
    if available is not None and available < float(config["memory_min_gb"]):
        cap = min(cap, max(minimum, active - 1))
        reason = "memory"
    if metrics.get("unstable"):
        cap = min(cap, max(minimum, active - 1))
        reason = "runner_unstable"
    return max(minimum, min(maximum, cap)), reason


def allocate(target: int, cohorts: list[Cohort]) -> dict[str, int]:
    """Keep every running world; grow the least-loaded cohort with queued work."""
    allocation = {cohort.name: cohort.running for cohort in cohorts}
    remaining = max(0, target - sum(allocation.values()))
    while remaining:
        eligible = [
            cohort for cohort in cohorts
            if cohort.queued > 0 and allocation[cohort.name] < cohort.running + cohort.queued
        ]
        if not eligible:
            break
        cohort = min(eligible, key=lambda item: (allocation[item.name], item.oldest, item.name))
        allocation[cohort.name] += 1
        remaining -= 1
    return allocation


def choose(
    config: dict[str, Any],
    state: dict[str, Any],
    metrics: dict[str, Any],
    *,
    now: float | None = None,
) -> tuple[int, str, dict[str, Any]]:
    """Return the next host target, its reason, and updated hill-climb state."""
    now = time.time() if now is None else now
    manual = config.get("manual_target")
    minimum = 0 if manual is not None and int(manual) < int(config["min_slots"]) else int(config["min_slots"])
    maximum = int(config["max_slots"])
    target = int(state.get("target", config["start_slots"]))
    target = max(0, min(maximum, target))
    requested_mode = str(config.get("mode") or "auto")
    mode = _mode_from_profile(metrics.get("power_profile") or "unknown") if requested_mode == "auto" else requested_mode
    # Soft temperature and UPS signals need persistence; hard/memory/liveness caps stay immediate.
    limit = float(config["cool_temp_limit_c"] if mode == "cool" else config["temp_limit_c"])
    temp = metrics.get("temp_c")
    hot = temp is not None and temp >= limit
    if state.get("sample_at") != now:
        state["sample_at"] = now
        state["thermal_count"] = int(state.get("thermal_count", 0)) + 1 if hot else 0
    cap_metrics = dict(metrics)
    if temp is not None and temp < float(config["temp_hard_c"]) and (
        state.get("thermal_count", 0) < int(config.get("thermal_samples", 3))
        or now < float(state.get("settle_until") or 0)
    ):
        cap_metrics["temp_c"] = None
    cap, cap_reason = effective_max(config, cap_metrics, mode)
    if manual is not None and int(manual) < cap:
        cap, cap_reason = int(manual), "manual_ceiling"

    def done(value: int, reason: str) -> tuple[int, str, dict[str, Any]]:
        state["target"] = value
        return value, reason, state

    def clear_trial() -> None:
        for key in ("trial_base", "trial_total_ups", "trial_started", "trial_ready_since"):
            state[key] = None

    if state.get("mode") != mode:
        state["mode"] = mode
        clear_trial()
        state["sweet_spot"] = None
        state["settle_until"] = 0.0

    # Mode, temperature, memory and liveness caps apply even while a trial is
    # still filling its new slots; waiting for measurements must not override them.
    if target > cap:
        clear_trial()
        if cap_reason == "thermal":
            state["settle_until"] = now + float(config["settle_windows"]) * float(config["window_seconds"])
        return done(cap, cap_reason if cap_reason != mode else "mode_cap")

    if (int(metrics.get("active_slots") or 0) == 0
            and int(metrics.get("queued") or 0) > 0
            and state.get("sweet_spot")):
        # Resume a known-good population instead of climbing from min_slots
        # after an idle gap.
        resume = min(int(state["sweet_spot"]), cap)
        if resume > target:
            return done(resume, "resume_sweet_spot")

    # Admission cuts only take effect as worlds finish. Let the previous cut
    # settle before counting slow samples, even if the population drops quickly.
    if now < float(state.get("settle_until") or 0.0):
        state["unhealthy_windows"] = 0
        return done(target, "settling")

    p95 = metrics.get("ups_p95")
    p98 = metrics.get("ups_p98")
    if p95 is not None and p98 is not None and (p95 < float(config["min_ups_p95"]) or p98 < float(config["min_ups_p98"])):
        state["healthy_windows"] = 0
        clear_trial()
        # A drain can outlast the timer. The larger population tells us
        # nothing about whether the reduced target also needs a cut.
        if metrics["active_slots"] > target:
            state["unhealthy_windows"] = 0
            return done(target, "draining")
        state["unhealthy_windows"] = int(state.get("unhealthy_windows", 0)) + 1
        if state["unhealthy_windows"] < int(config.get("unhealthy_samples", 2)):
            return done(target, "unhealthy_pending")
        state["unhealthy_windows"] = 0
        state["settle_until"] = now + float(config["settle_windows"]) * float(config["window_seconds"])
        return done(max(min(minimum, target), target - int(config["step"])), "unhealthy")

    trial_base = state.get("trial_base")
    trial_total = state.get("trial_total_ups")
    if trial_base is not None and trial_total is not None:
        active = int(metrics["active_slots"])
        samples = int(metrics.get("ups_samples") or 0)
        started = state.get("trial_started")
        if active != target or samples < _trial_sample_floor(active):
            state["trial_ready_since"] = None
            if now - float(started if started is not None else now) < 3 * float(config["window_seconds"]):
                return done(target, "trial_wait")
            clear_trial()
            return done(int(trial_base), "trial_incomplete")
        if state.get("trial_ready_since") is None:
            state["trial_ready_since"] = now
        if now - state["trial_ready_since"] < float(config["window_seconds"]):
            return done(target, "trial_window")
        current_total = metrics.get("total_ups")
        improved = current_total is not None and current_total > float(trial_total) * (1.0 + float(config["min_total_ups_gain"]))
        if not improved:
            target = int(trial_base)
            state["sweet_spot"] = target
            state["settle_until"] = now + float(config["settle_windows"]) * float(config["window_seconds"])
            clear_trial()
            return done(max(0, min(target, cap)), "sweet_spot")
        state["sweet_spot"] = target
        clear_trial()

    p95 = metrics.get("ups_p95")
    p98 = metrics.get("ups_p98")
    if p95 is None or p98 is None:
        if target == 0 and int(metrics["active_slots"]) == 0 and int(metrics.get("queued") or 0) > 0 and cap > 0 and not hot and not metrics.get("unstable") and (metrics.get("available_gb") is None or metrics["available_gb"] >= float(config["memory_min_gb"])):
            return done(1, "bootstrap_unmeasured")
        return done(min(target, cap), "no_measurement")
    healthy = (
        p95 is not None
        and p98 is not None
        and p95 >= float(config["min_ups_p95"])
        and p98 >= float(config["min_ups_p98"])
        and not metrics.get("unstable")
        and (metrics.get("temp_c") is None or metrics["temp_c"] < float(
            config["cool_temp_limit_c"] if mode == "cool" else config["temp_limit_c"]
        ))
        and (metrics.get("available_gb") is None or metrics["available_gb"] >= float(config["memory_min_gb"]))
    )
    if hot and cap_reason not in {"thermal_hard", "thermal", "memory", "runner_unstable"}:
        clear_trial()
        return done(target, "thermal_pending")
    if not healthy:
        state["unhealthy_windows"] = int(state.get("unhealthy_windows", 0)) + 1
        state["healthy_windows"] = 0
        if cap_reason in {"thermal_hard", "thermal", "memory", "runner_unstable"}:
            # The cap is already relative to the running count, so draining one
            # world per finish is enough; subtracting again every window would
            # collapse to the minimum while the same hot worlds are still active.
            clear_trial()
            if cap_reason == "thermal":
                state["settle_until"] = now + float(config["settle_windows"]) * float(config["window_seconds"])
            return done(min(target, cap), cap_reason)
        clear_trial()
        if state["unhealthy_windows"] < int(config.get("unhealthy_samples", 2)):
            return done(target, "unhealthy_pending")
        state["unhealthy_windows"] = 0
        state["settle_until"] = now + float(config["settle_windows"]) * float(config["window_seconds"])
        target = max(min(minimum, target), target - int(config["step"]))
        return done(min(target, cap), "unhealthy")

    state["healthy_windows"] = int(state.get("healthy_windows", 0)) + 1
    state["unhealthy_windows"] = 0
    # Holding a safe population needs less headroom than trying another world.
    growth_ready = p95 >= float(config["min_ups_p95"]) + float(config["growth_margin_ups"])
    if not growth_ready:
        state["healthy_windows"] = 0
    grow_after = 2 if mode == "cool" else 1
    if target > cap:
        return done(cap, cap_reason if cap_reason != mode else "mode_cap")
    limit = float(config["cool_temp_limit_c"] if mode == "cool" else config["temp_limit_c"])
    headroom = (
        metrics.get("temp_c") is None
        or metrics["temp_c"] < limit - float(config["temp_recover_margin_c"])
    )
    if (
        headroom
        and growth_ready
        and state["healthy_windows"] >= grow_after
        and target < cap
        and int(metrics["active_slots"]) == target
        and int(metrics.get("ups_samples") or 0) >= _trial_sample_floor(int(metrics["active_slots"]))
        and int(metrics.get("queued") or 0) > 0
    ):
        state["trial_base"] = target
        state["trial_total_ups"] = metrics.get("total_ups")
        state["trial_started"] = now
        state["trial_ready_since"] = None
        step = int(config["cool_step"] if mode == "cool" else config["step"])
        return done(min(cap, target + step), "trial_increase")
    if not headroom and metrics.get("temp_c") is not None:
        return done(target, "thermal_hold")
    return done(target, "ups_growth_hold" if not growth_ready else "hold")


ADMISSION_STALL_SECONDS = 600.0
#: An early, report-only port diagnostic; the 10-minute stall alert stays the escalation.
ADMISSION_PORT_BLOCKED_SECONDS = 60.0


def _process_start_epoch(pid: int) -> float | None:
    """Wall-clock start of a live process (/proc/<pid>/stat starttime + boot time)."""
    ticks = _process_start_ticks(pid)
    boot = _host_boot_time()
    return None if boot is None or ticks is None else boot + ticks / os.sysconf("SC_CLK_TCK")


def _process_start_ticks(pid: int) -> int | None:
    try:
        fields = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8").rsplit(")", 1)[1].split()
        return int(fields[19]) if fields[0] != "Z" else None
    except (OSError, ValueError, IndexError):
        return None


def _ports_free(game: int, rcon: int) -> bool:
    """Same probe as the cohort coordinator: UDP game port and TCP RCON port bindable on 127.0.0.1."""
    sockets = []
    try:
        for port, kind in ((game, socket.SOCK_DGRAM), (rcon, socket.SOCK_STREAM)):
            sock = socket.socket(socket.AF_INET, kind)
            sockets.append(sock)
            if kind == socket.SOCK_STREAM:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("127.0.0.1", port))
        return True
    except OSError:
        return False
    finally:
        for sock in sockets:
            sock.close()


def _port_holders(game: int, rcon: int) -> list[str]:
    """Best-effort `ss` lines naming whatever holds the blocked ports (process names need same-user sockets)."""
    lines = []
    for flag, port in (("-uanpH", game), ("-tanpH", rcon)):
        try:
            out = subprocess.run(["ss", flag, f"sport = :{port}"], capture_output=True, text=True,
                                 errors="replace", timeout=5).stdout
        except (OSError, subprocess.SubprocessError):
            continue
        lines += [" ".join(line.split()) for line in out.splitlines() if line.strip()]
    return lines


SS_USERS = re.compile(r'\("((?:[^"\\]|\\.)*)",pid=(\d+),fd=(\d+)\)')


def _ss_sockets(protocol: str, port: int, *, run=subprocess.run) -> list[dict[str, Any]] | None:
    """Sockets bound to local ``port`` from `ss` (all states, not just listening: a connected QUIC
    socket holds a UDP port too). Process names need same-user sockets or root. None when `ss` fails."""
    try:
        out = run(["ss", "-H", "-n", "-p", "-a", "-u" if protocol == "udp" else "-t", f"sport = :{port}"],
                  capture_output=True, text=True, errors="replace", timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    if getattr(out, "returncode", 0) != 0:
        return None
    sockets = []
    for line in (out.stdout or "").splitlines():
        fields = line.split()
        if len(fields) < 5:
            continue
        sockets.append({"protocol": protocol, "port": port, "state": fields[0], "local": fields[3], "peer": fields[4],
                        "processes": [{"name": name, "pid": int(pid), "fd": int(fd)}
                                      for name, pid, fd in SS_USERS.findall(" ".join(fields[5:]))],
                        "source": "ss"})
    return sockets


def _proc_net_sockets(protocol: str, port: int, *, proc: Path = Path("/proc/net")) -> list[dict[str, Any]]:
    """Fallback without `ss`: the kernel socket tables name the owning uid and inode, not the process."""
    sockets = []
    for table in (protocol, protocol + "6"):
        try:
            lines = (proc / table).read_text(encoding="utf-8", errors="replace").splitlines()[1:]
        except OSError:
            continue
        for line in lines:
            fields = line.split()
            try:
                if len(fields) < 10 or int(fields[1].rsplit(":", 1)[1], 16) != port:
                    continue
                sockets.append({"protocol": protocol, "port": port, "state": fields[3], "local": fields[1],
                                "peer": fields[2], "uid": int(fields[7]), "inode": int(fields[9]),
                                "processes": [], "source": f"/proc/net/{table}"})
            except (IndexError, ValueError):
                continue
    return sockets


def _port_socket_holders(game: int, rcon: int) -> list[dict[str, Any]]:
    """Bounded, read-only: who holds the UDP game port and TCP RCON port (`ss`, else /proc/net)."""
    holders = []
    for protocol, port in (("udp", game), ("tcp", rcon)):
        found = _ss_sockets(protocol, port)
        holders += _proc_net_sockets(protocol, port) if found is None else found
    return holders


def _blocked_head_jobs(registry: Path, now: float, threshold: float, ports_free, process_start):
    """Yield (cohort, jobs, index, game, rcon, idle_seconds) for live cohorts whose first queued job's
    ports are not bindable and which have admitted nothing for more than ``threshold`` seconds."""
    for spec_path in sorted(registry.glob("*/regression.json")):
        cohort = spec_path.parent
        if cohort.name.startswith("_host-scheduler"):
            continue
        # Check the tiny coordinator-health.json first so archived cohorts never
        # trigger multi-megabyte job-status.json reads.
        health = _read_json(cohort / "coordinator-health.json", {})
        if not isinstance(health, dict) or health.get("state") != "running":
            continue
        pid = health.get("pid")
        if type(pid) is not int:
            continue
        started = process_start(pid)
        if started is None:
            continue  # No live coordinator: a dead coordinator is a different alert.
        spec = _read_json(spec_path, {})
        if not isinstance(spec, dict):
            continue
        try:
            if now >= dt.datetime.fromisoformat(spec["until"]).timestamp():
                continue  # Past the deadline the coordinator cancels, it does not admit.
        except (KeyError, TypeError, ValueError):
            continue
        status = _read_json(cohort / "job-status.json", {})
        jobs = status.get("jobs") if isinstance(status, dict) else None
        if not isinstance(jobs, list):
            continue
        index = next((i for i, job in enumerate(jobs) if isinstance(job, dict) and job.get("status") == "queued"), None)
        if index is None:
            continue
        try:
            game, rcon = int(spec["game_port_base"]) + index, int(spec["rcon_port_base"]) + index
        except (KeyError, TypeError, ValueError):
            continue
        try:
            last_admit = float(status.get("last_admit") or 0.0)
        except (TypeError, ValueError):
            last_admit = 0.0  # A malformed stamp falls back to the coordinator's start.
        since = max(last_admit if math.isfinite(last_admit) else 0.0, started)
        if now - since <= threshold or ports_free(game, rcon):
            continue
        yield cohort, jobs, index, game, rcon, now - since


def admission_stalls(registry: Path, now: float, *, threshold: float = ADMISSION_STALL_SECONDS,
                     ports_free=None, process_start=None, holders=None) -> list[dict[str, Any]]:
    """Cohorts whose live coordinator has admitted nothing for ``threshold`` seconds because the
    first queued job's ports are taken.

    A frozen coordinator always tries the first queued job and silently returns ``ports_unavailable``
    while its ports are held (2026-11-25: cloudflared held UDP 44048 and ackit-198 idled ~2.5 h).
    """
    holders = holders or _port_holders
    return [{
        "cohort": cohort.name, "job": jobs[index].get("id"), "job_index": index,
        "game_port_udp": game, "rcon_port_tcp": rcon, "idle_seconds": round(idle),
        "queued": sum(1 for job in jobs if isinstance(job, dict) and job.get("status") == "queued"),
        "holders": holders(game, rcon),
    } for cohort, jobs, index, game, rcon, idle in _blocked_head_jobs(
        registry, now, threshold, ports_free or _ports_free, process_start or _process_start_epoch)]


def admission_port_blocked(registry: Path, now: float, *, threshold: float = ADMISSION_PORT_BLOCKED_SECONDS,
                           ports_free=None, process_start=None, holders=None) -> list[dict[str, Any]]:
    """Early, read-only report of a head queued job whose game/RCON port a foreign socket holds.

    Fires after ``threshold`` seconds (default 60), long before the 10-minute ``admission_stalls``
    alert, and names each holding socket and process so an operator can act. It never skips, reorders
    or releases the job: the coordinator keeps retrying the same head job until its ports free up.
    """
    holders = holders or _port_socket_holders
    blocked = []
    for cohort, jobs, index, game, rcon, idle in _blocked_head_jobs(
            registry, now, threshold, ports_free or _ports_free, process_start or _process_start_epoch):
        entry = {"kind": "admission_port_blocked", "cohort": cohort.name, "job": jobs[index].get("id"),
                 "job_index": index, "game_port_udp": game, "rcon_port_tcp": rcon, "blocked_seconds": round(idle)}
        try:
            entry["holders"] = holders(game, rcon)
        except Exception as error:  # noqa: BLE001 -- a failed probe must not hide the blocked job
            entry.update(holders=[], holders_error=f"{type(error).__name__}: {error}")
        blocked.append(entry)
    return blocked


def write_gate(registry: Path, target: int, now: float) -> None:
    """Publish the host target through the status file existing cohort budgets already read.

    Older frozen supervisors interpret a completed job carrying
    ``host_occupied_at_start`` as a host-wide cap. The gate occupies no world;
    it only makes every supervisor see the same ceiling.
    """
    gate = registry / "_host-scheduler-gate"
    _atomic(gate / "job-status.json", {
        "name": "_host-scheduler-gate",
        "updated": now,
        "controller": {"slots": target},
        "jobs": [{
            "id": "host-scheduler-gate",
            "status": "completed",
            "started": 0,
            "host_occupied_at_start": True,
        }],
    })


def _expire_manual(config: dict[str, Any], root: Path, now: float, write: bool) -> tuple[dict[str, Any], int | None]:
    until = config.get("manual_target_until")
    if until is None or now < float(until):
        return config, None
    previous = config.get("manual_previous_target")
    stack = config.get("manual_stack", [])
    while stack:
        entry = stack.pop()
        if entry.get("until") is None or now < entry["until"]:
            config["manual_target"] = entry["target"]
            config["manual_target_until"] = entry.get("until")
            config["manual_previous_target"] = entry.get("previous")
            break
    else:
        config["manual_target"] = None
        config["manual_target_until"] = None
        config["manual_previous_target"] = None
    config["manual_stack"] = stack
    if write:
        _atomic(root / "config.json", config)
    return config, int(previous) if previous is not None else None


def cycle(
    config: dict[str, Any],
    state: dict[str, Any],
    *,
    registry: Path,
    root: Path,
    now: float | None = None,
    write: bool = True,
    controller: dict[str, Any] | None = None,
) -> dict[str, Any]:
    now = time.time() if now is None else now
    config, restored = _expire_manual(config, root, now, write)
    if restored is not None:
        state["trial_base"] = None
        state["trial_total_ups"] = None
        state["trial_started"] = None
        state["settle_until"] = 0.0
    cohorts = discover(registry, now=now, stale_seconds=float(config["stale_seconds"]))
    metrics = measure(cohorts, window_s=float(config["window_seconds"]))
    target, reason, state = choose(config, state, metrics, now=now)
    state["target"] = target
    allocation = allocate(target, cohorts)
    observed = []
    mode = state.get("mode") or "performance"
    if config.get("manual_target") is not None:
        observed.append("manual_ceiling")
    if metrics.get("temp_c") is not None and metrics["temp_c"] >= float(config["cool_temp_limit_c" if mode == "cool" else "temp_limit_c"]):
        observed.append("thermal")
    if any(metrics.get(key) is not None and metrics[key] < float(config[f"min_{key}"]) for key in ("ups_p95", "ups_p98")):
        observed.append("ups_below_floor")
    if metrics.get("available_gb") is not None and metrics["available_gb"] < float(config["memory_min_gb"]):
        observed.append("memory")
    if metrics.get("unstable"):
        observed.append("runner_unstable")
    # The early port diagnostic is advisory: its failure must neither stop target
    # publication nor touch the independent 10-minute stall alert below.
    diagnostic_error = None
    try:
        blocked = admission_port_blocked(registry, now)
    except Exception as error:  # noqa: BLE001
        blocked, diagnostic_error = [], f"{type(error).__name__}: {error}"
    if blocked:
        observed.append("admission_port_blocked")
    stalls = admission_stalls(registry, now)
    if stalls:
        observed.append("admission_stall")
    report = {
        "target_slots": target,
        "effective_max": min(int(effective_max(config, metrics, state.get("mode") or "performance")[0]), int(config["manual_target"])) if config.get("manual_target") is not None else int(effective_max(config, metrics, state.get("mode") or "performance")[0]),
        "mode": state.get("mode"),
        "reason": reason,
        "observed_constraints": observed,
        "active_slots": metrics["active_slots"],
        "queued": metrics["queued"],
        "allocations": allocation,
        "cohorts": [
            {"name": cohort.name, "running": cohort.running, "queued": cohort.queued, "oldest": cohort.oldest}
            for cohort in cohorts
        ],
        "metrics": {key: value for key, value in metrics.items() if key != "unstable"},
        "unstable": metrics["unstable"],
        "admission_stalls": stalls,
        "admission_port_blocked": blocked,
        **({"admission_port_blocked_error": diagnostic_error} if diagnostic_error else {}),
        "sweet_spot": state.get("sweet_spot"),
        "growth_ups_p95": float(config["min_ups_p95"]) + float(config["growth_margin_ups"]),
        "manual_target": config.get("manual_target"),
        "manual_target_until": config.get("manual_target_until"),
        "updated": now,
        "controller": controller,
    }
    if write:
        _atomic(root / "state.json", state)
        _atomic(root / "target.json", report)
        with (root / "history.jsonl").open("a", encoding="utf-8") as history:
            history.write(json.dumps(report, sort_keys=True) + "\n")
        if config.get("publish_gate", True):
            write_gate(registry, target, now)
    return report


def _expiry(duration: str | None, until: str | None, now: float) -> float | None:
    if duration and until:
        raise SystemExit("use --for or --until, not both")
    if duration:
        match = re.fullmatch(r"(\d+)([smhd])", duration.strip().lower())
        if not match:
            raise SystemExit("duration must look like 30m, 2h, or 1d")
        scale = {"s": 1, "m": 60, "h": 3600, "d": 86400}[match.group(2)]
        return now + int(match.group(1)) * scale
    if until:
        parsed = dt.datetime.fromisoformat(until)
        if parsed.tzinfo is None:
            parsed = parsed.astimezone()
        return parsed.timestamp()
    return None


def _load_config(root: Path, overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    config = dict(DEFAULTS)
    config.update(_read_json(root / "config.json", {}))
    if overrides:
        config.update({key: value for key, value in overrides.items() if value is not None})
    return config


def _load_state(root: Path) -> dict[str, Any]:
    state = _read_json(root / "state.json", {})
    return state if isinstance(state, dict) else {}


def _set_config(root: Path, **changes: Any) -> dict[str, Any]:
    config = _load_config(root)
    config.update({key: value for key, value in changes.items()})
    _atomic(root / "config.json", config)
    return config


def validate_config(config: dict[str, Any]) -> None:
    for key in ("min_ups_p95", "min_ups_p98", "growth_margin_ups", "temp_limit_c", "cool_temp_limit_c", "temp_hard_c"):
        if not isinstance(config[key], (int, float)) or not math.isfinite(config[key]):
            raise ValueError(f"{key} must be finite")
    if not (0 < config["min_ups_p98"] <= config["min_ups_p95"] <= 10000):
        raise ValueError("UPS floors must satisfy 0 < p98 <= p95 <= 10000")
    if not (0 <= config["growth_margin_ups"] <= 10000):
        raise ValueError("growth margin must be nonnegative")
    if not (0 < config["cool_temp_limit_c"] <= config["temp_limit_c"] <= config["temp_hard_c"] <= 120):
        raise ValueError("temperatures must satisfy 0 < cool <= target <= hard <= 120")
    if not (0 <= config["min_slots"] <= config["max_slots"] <= 1000 and
            0 <= config["start_slots"] <= config["max_slots"] and
            0 <= config["cool_max_slots"] <= config["max_slots"] and
            0 <= config["balanced_max_slots"] <= config["max_slots"] and config["step"] > 0):
        raise ValueError("invalid slot limits")


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--registry", type=Path, default=DEFAULT_REGISTRY)
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="run the control loop")
    run.add_argument("--interval", type=float, default=60.0)
    run.add_argument("--once", action="store_true")

    cycle_parser = sub.add_parser("cycle", help="run one control cycle")
    cycle_parser.add_argument("--dry-run", action="store_true")

    sub.add_parser("status", help="print the last published target")
    sub.add_parser("reset", help="restart the hill climb at start_slots")

    configure = sub.add_parser("configure", help="change start/max/cool limits")
    configure.add_argument("--start", type=int)
    configure.add_argument("--max", dest="max_slots", type=int)
    configure.add_argument("--min", dest="min_slots", type=int)
    configure.add_argument("--step", type=int)
    configure.add_argument("--cool-max", dest="cool_max_slots", type=int)
    configure.add_argument("--balanced-max", dest="balanced_max_slots", type=int)
    configure.add_argument("--cool-temp", dest="cool_temp_limit_c", type=float)
    configure.add_argument("--temp-limit", dest="temp_limit_c", type=float)
    configure.add_argument("--temp-hard", dest="temp_hard_c", type=float)
    configure.add_argument("--thermal-samples", type=int, choices=range(1, 11))
    configure.add_argument("--unhealthy-samples", type=int, choices=range(1, 11))
    configure.add_argument("--growth-margin-ups", type=float,
                           help="p95 UPS headroom above the hold floor required to try another slot")
    configure.add_argument("--min-ups-p95", type=float)
    configure.add_argument("--min-ups-p98", type=float)

    target = sub.add_parser("target", help="set a manual drain ceiling")
    target.add_argument("slots", type=int)
    target.add_argument("--for", dest="duration", help="expire the ceiling after 30m, 2h, or 1d")
    target.add_argument("--until", help="expire at an ISO timestamp")
    pause = sub.add_parser("pause", help="stop new admissions (target 0)")
    pause.add_argument("--for", dest="duration", help="resume after 30m, 2h, or 1d")
    pause.add_argument("--until", help="resume at an ISO timestamp")
    bump = sub.add_parser("bump", help="restart the automatic search from a new target (20 or +2)")
    bump.add_argument("slots", help="absolute slots, or +N/-N relative to the current target")
    sub.add_parser("resume", help="clear a manual target and resume automatic growth")
    sub.add_parser("clear-target", help="alias for resume")

    mode = sub.add_parser("mode", help="override the power mode")
    mode.add_argument("mode", choices=["auto", "performance", "balanced", "cool"])

    args = parser.parse_args(argv)
    root = args.root.resolve()
    registry = args.registry.resolve()
    root.mkdir(parents=True, exist_ok=True)

    if args.command == "configure":
        if args.growth_margin_ups is not None and (
            not math.isfinite(args.growth_margin_ups) or args.growth_margin_ups < 0
        ):
            parser.error("growth UPS margin must be finite and nonnegative")
        changes = {
            "start_slots": args.start, "max_slots": args.max_slots, "min_slots": args.min_slots,
            "step": args.step, "cool_max_slots": args.cool_max_slots, "balanced_max_slots": args.balanced_max_slots,
            "cool_temp_limit_c": args.cool_temp_limit_c, "temp_limit_c": args.temp_limit_c,
            "temp_hard_c": args.temp_hard_c,
            "thermal_samples": args.thermal_samples, "unhealthy_samples": args.unhealthy_samples,
            "growth_margin_ups": args.growth_margin_ups,
            "min_ups_p95": args.min_ups_p95, "min_ups_p98": args.min_ups_p98,
        }
        changes = {key: value for key, value in changes.items() if value is not None}
        config = _load_config(root)
        config.update(changes)
        try:
            validate_config(config)
        except ValueError as error:
            parser.error(str(error))
        config = _set_config(root, **changes)
        print(json.dumps(config, indent=2, sort_keys=True))
        return 0
    if args.command in {"target", "pause"}:
        state = _load_state(root)
        previous = int(state.get("target", _load_config(root)["start_slots"]))
        slots = 0 if args.command == "pause" else args.slots
        if slots < 0 or slots > int(_load_config(root)["max_slots"]):
            parser.error("ceiling must be between zero and max slots")
        until = _expiry(args.duration, args.until, time.time())
        config = _load_config(root)
        stack = list(config.get("manual_stack", [])) if until is not None else []
        if until is not None and config.get("manual_target") is not None:
            stack.append({"target": config["manual_target"], "until": config.get("manual_target_until"),
                          "previous": config.get("manual_previous_target")})
        config = _set_config(root, manual_target=slots, manual_target_until=until,
                             manual_previous_target=previous, manual_stack=stack)
        print(json.dumps({"manual_target": config["manual_target"],
                          "manual_target_until": config["manual_target_until"]}, sort_keys=True))
        return 0
    if args.command == "bump":
        # A one-off nudge, not a ceiling: the search continues from here and
        # still steps down on UPS, temperature, memory or liveness.
        config = _load_config(root)
        state = _load_state(root)
        current = int(state.get("target", config["start_slots"]))
        relative = args.slots[:1] in {"+", "-"}
        slots = current + int(args.slots) if relative else int(args.slots)
        slots = max(int(config["min_slots"]), min(int(config["max_slots"]), slots))
        state.update({"target": slots, "trial_base": None, "trial_total_ups": None, "trial_started": None,
                      "trial_ready_since": None, "settle_until": 0.0, "sweet_spot": None})
        _atomic(root / "state.json", state)
        _set_config(root, manual_target=None, manual_target_until=None, manual_previous_target=None, manual_stack=[])
        print(json.dumps({"target": slots, "previous": current}, sort_keys=True))
        return 0
    if args.command in {"resume", "clear-target"}:
        config = _load_config(root)
        config = _set_config(root, manual_target=None, manual_target_until=None,
                             manual_previous_target=None, manual_stack=[])
        print(json.dumps({"manual_target": config["manual_target"]}, sort_keys=True))
        return 0
    if args.command == "mode":
        config = _set_config(root, mode=args.mode, dashboard_cool_token=None)
        print(json.dumps({"mode": config["mode"]}))
        return 0
    if args.command == "status":
        print(json.dumps(_read_json(root / "target.json", {}), indent=2, sort_keys=True))
        return 0
    if args.command == "reset":
        config = _set_config(root, manual_target=None, manual_target_until=None,
                             manual_previous_target=None, manual_stack=[])
        state = {"target": int(config["start_slots"]), "mode": config.get("mode") or "auto"}
        _atomic(root / "state.json", state)
        print(json.dumps(state, sort_keys=True))
        return 0
    if args.command == "cycle":
        report = cycle(_load_config(root), _load_state(root), registry=registry, root=root, write=not args.dry_run)
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0

    identity = process_identity()
    while True:
        try:
            with control_lock(root):
                config = _load_config(root)
                state = _load_state(root)
                report = cycle(config, state, registry=registry, root=root, controller=identity)
            print(json.dumps({"target": report["target_slots"], "reason": report["reason"],
                              "active": report["active_slots"], "queued": report["queued"],
                              "mode": report["mode"], "temp_c": report["metrics"].get("temp_c"),
                              **({"admission_stalls": report["admission_stalls"]} if report["admission_stalls"] else {}),
                              **({"admission_port_blocked": report["admission_port_blocked"]}
                                 if report["admission_port_blocked"] else {})},
                             sort_keys=True),
                  flush=True)
        except Exception as error:  # A transient cohort/log read must not kill the host budget.
            print(json.dumps({"error": f"{type(error).__name__}: {error}"}), flush=True)
        if args.once:
            return 0
        time.sleep(max(5.0, args.interval))


def main(argv: list[str] | None = None) -> int:
    import sys
    arguments = list(sys.argv[1:] if argv is None else argv)
    probe = argparse.ArgumentParser(add_help=False)
    probe.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    probe.add_argument("--registry")
    known, remaining = probe.parse_known_args(arguments)
    if remaining and remaining[0] == "run":
        return _main(arguments)
    with control_lock(known.root.resolve()):
        return _main(arguments)


if __name__ == "__main__":
    raise SystemExit(main())
