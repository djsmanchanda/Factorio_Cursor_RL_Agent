# Path: forge/balance.py | Purpose: Decide Forge admissions from host pressure and measured simulation progress.
"""One trial at a time. Never terminate a game to meet a lower target."""
import os
import socket
from pathlib import Path


def desktop_host():
    # Unknown machines get the interactive profile, including Starship (omarchy).
    return socket.gethostname().split(".")[0].lower() != "miniship"


def starship_thermal_profile(hwmon=Path("/sys/class/hwmon")):
    """Use Starship's measured laptop range only with verified CPU limits."""
    if socket.gethostname().split(".")[0].lower() not in {"omarchy", "starship"}:
        return False
    try:
        limits = [int(p.with_name(p.name.replace("_input", "_crit")).read_text())
                  for hw in hwmon.glob("hwmon*") if (hw / "name").read_text().strip() == "coretemp"
                  for p in hw.glob("temp*_input")]
    except (OSError, ValueError):
        return False
    return bool(limits) and min(limits) >= 100_000


def temperature():
    readings = []
    for hw in Path("/sys/class/hwmon").glob("hwmon*"):
        try:
            if (hw / "name").read_text().strip() not in {"k10temp", "coretemp", "zenpower"}:
                continue
            readings.extend(int(p.read_text()) / 1000 for p in hw.glob("temp*_input"))
        except (OSError, ValueError):
            continue
    return max(readings, default=None)


def pressure(resource):
    try:
        line = Path("/proc/pressure", resource).read_text().splitlines()[0]
        return float(line.split("avg10=")[1].split()[0])
    except (OSError, ValueError, IndexError):
        return None


def sample(free):
    return dict(available_gib=round(free, 2), temperature=temperature(),
                cpu_psi=pressure("cpu"), memory_psi=pressure("memory"))


class Balance:
    """Compare complete windows with stable membership, never mixed startup/exit samples."""
    def __init__(self, desktop, window=30):
        self.desktop = desktop
        self.starship = desktop and starship_thermal_profile()
        self.window = window
        self.target = 1
        self.baseline = None
        self.snapshot = None
        self.until = self.grow_after = 0
        self.trial_members = set()
        self.warn = self.cool = 0
        self.resource_until = 0
        self.total = None
        self.rates = {}
        self.pressured = False

    def observe(self, now, ticks):
        if not self.trial_members.issubset(ticks):
            self.baseline = None
            self.trial_members.clear()
        if self.snapshot is None or self.snapshot[1].keys() != ticks.keys():
            self.snapshot = now, ticks.copy()
            self.rates, self.total = {}, None
            return False
        start, old = self.snapshot
        if now - start < self.window:
            return False
        self.snapshot = now, ticks.copy()
        self.rates = {k: round((value - old[k]) / (now - start), 1) for k, value in ticks.items()
                      if old[k] is not None and value is not None and value >= old[k]}
        self.total = round(sum(self.rates.values()), 1) if ticks and len(self.rates) == len(ticks) else None
        return True

    def decide(self, now, ticks, waiting, mode, limit, health):
        complete = self.observe(now, ticks)
        active = len(ticks)
        cpu, mem, temp = (health[k] for k in ("cpu_psi", "memory_psi", "temperature"))
        sensors = None not in (cpu, mem, temp)
        if self.desktop and not sensors:
            limit = min(1, limit)
        ceiling = min(limit, 1 if mode == "single" else max(1, len(os.sched_getaffinity(0)) - 2))
        if self.target > ceiling:
            self.target, self.baseline = ceiling, None
        # On Starship, 95 °C occurs at moderate load. Limit work before pausing it unless operator overrides FORGE_TEMP_STOP / FORGE_FIXED_SLOTS.
        fixed = int(os.environ["FORGE_FIXED_SLOTS"]) if os.environ.get("FORGE_FIXED_SLOTS") else None
        laptop = self.starship and sensors
        hot, stop = (80, 84) if self.desktop else (89, 93)
        if laptop:
            hot = stop = 97
        limited = laptop and temp >= 93
        if os.environ.get("FORGE_TEMP_STOP"):
            hot = stop = float(os.environ["FORGE_TEMP_STOP"])
            limited = False
        low_ram = health["available_gib"] < (3 if fixed else (6 if self.desktop else 3))
        if fixed:
            self.target = min(fixed, ceiling)
            over = (temp or 0) >= stop or low_ram or (mem or 0) >= 2
            self.pressured = over
            if over:
                return 0, "thermal pause" if (temp or 0) >= stop else "host pressure"
            if not ceiling:
                return 0, "paused"
            return self.target, "fixed slots" if waiting or active else "no backlog"
        cpu_limit = float(os.environ["FORGE_CPU_PSI"]) if os.environ.get("FORGE_CPU_PSI") else (8 if self.desktop else 25)
        busy = (cpu or 0) >= cpu_limit or (mem or 0) >= 0.5
        hard = low_ram or (mem or 0) >= 2 or (temp or 0) >= stop
        warning = busy or (temp or 0) >= hot
        self.cool = self.cool + 1 if sensors and not (warning or low_ram) else 0
        self.warn = self.warn + 1 if warning else 0
        self.pressured = (limited or hard or self.warn >= 3 or now < self.until
                          or (self.desktop and warning and self.pressured))
        if hard or self.warn >= 3:
            if active <= self.target and now >= self.until:
                self.target = max(1, self.target - 1)
            self.baseline = None
            self.until = now + self.window
            if busy or low_ram:
                self.resource_until = self.until
                return 0, "host pressure"
            return 0, "thermal pause"
        if not ceiling:
            return 0, "paused"
        if limited:
            self.target, self.baseline = 1, None
            self.grow_after = now + self.window
        self.target = max(1, self.target)
        if active > self.target:
            return self.target, "draining"
        if warning or now < self.until:
            # Desktop boost spikes can repeat faster than the recovery window.
            # Keep the quota and block expansion, but let one game make progress.
            if self.desktop and not active and sensors and not busy and now >= self.resource_until:
                if now >= self.until or self.cool >= 3:
                    self.pressured = self.pressured or waiting
                    return 1, "thermal limit, one slot"
                return 0, "thermal cooldown"
            return min(active, self.target), "settling"
        if limited:
            return 1, "thermal limit, one slot"
        if mode == "single":
            self.baseline = None
            return 1, "exclusive"
        if now < self.grow_after:
            return self.target, "holding capacity"
        if complete and active == self.target and self.total is not None and self.total > 0:
            if self.baseline is not None and self.total < self.baseline * 1.03:
                self.target = max(1, self.target - 1)
                self.baseline = None
                self.grow_after = now + self.window * 3
                return self.target, "aggregate TPS plateau"
            self.baseline = None
            if waiting and self.target < ceiling and min(self.rates.values()) > 0:
                self.baseline = self.total
                self.trial_members = set(ticks)
                self.target += 1
                return self.target, "trial +1"
        return self.target, "measuring" if waiting else "no backlog"
