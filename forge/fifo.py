#!/usr/bin/env python3
# Path: forge/fifo.py | Purpose: Operate the only Forge engine launcher and its durable, host-wide queue.
"""Forge Operations. Start the bounded worker once. All game clients submit frozen tickets."""
import argparse
import contextlib
import fcntl
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
import uuid

import forge
import balance


def latest(d, reports=False):
    try:
        with (d / "script-output/forge.jsonl").open("rb") as log:
            log.seek(max(0, log.seek(0, 2) - 262144))
            for line in reversed(log.read().split(b"\n")[:-1]):
                try:
                    row = json.loads(line)
                    if (not reports or row.get("event") == "report") and type(row.get("tick")) is int:
                        return row["tick"]
                except (ValueError, AttributeError):
                    continue
    except FileNotFoundError:
        pass
    return None


def map_command(d, seed):
    kind, number = seed.split("-")
    tmp = d / "generate"
    (tmp / "mods").mkdir(parents=True)
    forge.atomic(tmp / "mods/mod-list.json", {"mods": [{"name": m, "enabled": True} for m in forge.MODS[:-1]]})
    (tmp / "config.ini").write_text(f"[path]\nread-data={forge.LAB}/runtime/data\nwrite-data={tmp}\n[other]\ncheck-updates=false\n")
    forge.atomic(tmp / "gen.json", {"peaceful_mode": True, **forge.KINDS[kind]})
    return ["-c", str(tmp / "config.ini"), "--mod-directory", str(tmp / "mods"), "--create", str(tmp / "map.zip"),
            "--map-gen-settings", str(tmp / "gen.json"), "--map-gen-seed", number]


def command(d, job):
    args = ["-c", str(d / "config.ini"), "--mod-directory", str(d / "mods")]
    if job["resume"] or job.get("command"):
        (d / "saves").mkdir(exist_ok=True)
        forge.atomic(d / "server.json", dict(name=d.name, description="", visibility=dict(public=False, lan=False),
                     auto_pause=False, require_user_verification=False, autosave_interval=0, non_blocking_saving=False))
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        args += ["--start-server", str(d / "start.zip"), "--server-settings", str(d / "server.json"), "--bind", f"127.0.0.1:{port}"]
    else:
        args += ["--test-save", str(d / "start.zip"), "--test-ticks", str(job["ticks"] + 10), "--test-arg", json.dumps(job["cfg"])]
    return args


def spawn(d, args, fixture=False, output="stdout.txt"):
    with (d / output).open("x") as out:
        return subprocess.Popen([str(forge.LAB / "runtime/bin/x64/factorio"), *args], cwd=d, env=forge.env(),
                                stdin=subprocess.PIPE if fixture else subprocess.DEVNULL,
                                stdout=out, stderr=subprocess.STDOUT)


def cpu_root():
    """Only touch the delegated subtree belonging to this transient service."""
    path = Path("/sys/fs/cgroup" + Path("/proc/self/cgroup").read_text().strip().split("::")[-1])
    if path.name != "manager" or path.parent.name != "forge-operations.service":
        raise RuntimeError("expected a delegated Forge worker")
    root = path.parent
    (root / "cgroup.subtree_control").write_text("+cpu")
    return root


class Game:
    def __init__(self, ticket, job, mode, worker):
        self.ticket = ticket
        self.job = job
        self.d = forge.LAB / "runs" / job["name"]
        self.started = time.monotonic()
        self.meta = dict(name=self.d.name, dir=str(self.d), started=time.time(), mode=mode,
                         origin=job["origin"], worker=worker, ticket=job["ticket"])
        self.p = None
        self.group = None
        self.percent = self.cpu_error = None
        self.generating = False
        self.tick = self.first_tick = self.first_sample = None

    def start_engine(self, args, **options):
        self.p = spawn(self.d, args, **options)
        if self.group:
            try:
                self.group.mkdir(exist_ok=True)
                # The worker has not reaped this child, so its PID cannot be reused.
                (self.group / "cgroup.procs").write_text(str(self.p.pid))
                self.cpu_error = None
            except OSError as exc:
                self.cpu_error = str(exc)
                self.group = None  # Keep playing even if CPU delegation fails.

    def set_speed(self, percent):
        if not self.group or (percent == self.percent and not self.cpu_error):
            return False
        try:
            quota = "max" if percent is None else str(percent * 1000)
            (self.group / "cpu.max").write_text(f"{quota} 100000")
        except OSError as exc:
            self.cpu_error = str(exc)
            return False
        self.cpu_error = None
        self.percent = percent
        self.meta.setdefault("cpu_changes", []).append(dict(time=time.time(), tick=self.tick, percent=percent))
        return True

    def launch(self):
        d, job = self.d, self.job
        if (forge.digest(d / "config.ini") != job["config_sha256"]
                or forge.digest(d / "mods/mod-list.json") != job["mods_sha256"]):
            raise ValueError("frozen configuration changed")
        if forge.mod_digest(d / "mods/factorio_forge") != job["origin"]["mod_sha256"]:
            raise ValueError("frozen mod changed")
        save = d / "start.zip"
        if not save.exists() and not job["save_sha256"]:
            seed = job["cfg"]["map"]
            cached = forge.LAB / "maps" / (seed + ".zip")
            if not cached.exists():
                self.generating = True
                self.start_engine(map_command(d, seed), output="generation.log")
                return
            shutil.copyfile(cached, save)
        self.meta["save_sha256"] = forge.digest(save)
        if job["save_sha256"] and self.meta["save_sha256"] != job["save_sha256"]:
            raise ValueError("frozen save changed")
        forge.atomic(d / "launch.json", self.meta)
        self.start_engine(command(d, job), fixture=bool(job.get("command")))
        if job.get("command"):
            self.p.stdin.write(("/" + job["command"] + " " + json.dumps(job["cfg"]) + "\n").encode())
            self.p.stdin.flush()

    def finish(self, state, error=""):
        if self.p is not None and self.p.poll() is None:
            self.p.terminate()
            try:
                self.p.wait(15)
            except subprocess.TimeoutExpired:
                self.p.kill()
                self.p.wait()
        if self.generating:
            shutil.rmtree(self.d / "generate", ignore_errors=True)
        if self.group:
            with contextlib.suppress(OSError):
                self.group.rmdir()
        code = self.p.returncode if self.p is not None else None
        if state == "failed" and not error:
            output = self.d / ("generation.log" if self.generating else "stdout.txt")
            if output.exists():
                with output.open("rb") as log:
                    log.seek(max(0, log.seek(0, 2) - 2000))
                    error = log.read().decode(errors="replace")
        result = dict(self.meta, state=state, finished=time.time(), exit=code, error=error,
                      code=0 if state == "done" else code or state, tick=self.tick,
                      wall=round(time.monotonic() - self.started, 2))
        if self.first_tick is not None and self.tick is not None and self.tick > self.first_tick:
            duration = time.monotonic() - self.first_sample
            result["average_tps"] = round((self.tick - self.first_tick) / duration, 1) if duration > 0 else None
        forge.atomic(self.d / "result.json", result)
        self.ticket.rename(self.ticket.with_suffix("." + state))
        print(state, self.d.name, "exit", code, "last tick", self.tick, flush=True)
        return state

    def poll(self):
        job, d = self.job, self.d
        if (d / "cancel").exists():
            return self.finish("cancelled")
        expired = time.monotonic() - self.started >= job["seconds"]
        code = self.p.poll()
        if self.generating:
            if expired or time.monotonic() - self.started > 300:
                return self.finish("timeout")
            if code is None:
                return
            if code:
                return self.finish("failed")
            target = forge.LAB / "maps" / (job["cfg"]["map"] + ".zip")
            target.parent.mkdir(exist_ok=True)
            (d / "generate/map.zip").replace(target)
            shutil.rmtree(d / "generate")
            self.generating = False
            self.launch()
            return
        server = job["resume"] or job.get("command")
        self.tick = latest(d, reports=bool(server))
        if self.first_tick is None and self.tick is not None:
            self.first_tick, self.first_sample = self.tick, time.monotonic()
        if code is not None:
            return self.finish("done" if not server and code == 0 else "failed")
        if server and self.tick is not None and self.tick >= job["ticks"]:
            return self.finish("done")
        if expired:
            return self.finish("timeout")


def service_deadline():
    """Use the user service's actual monotonic clock, including any startup time."""
    manager = "org.freedesktop.systemd1"

    def query(*args):
        raw = subprocess.check_output(["busctl", "--user", "--json=short", *args], timeout=5)
        return json.loads(raw)["data"]

    unit, = query("call", manager, "/org/freedesktop/systemd1", manager + ".Manager", "GetUnitByPID", "u", str(os.getpid()))
    began = query("get-property", manager, unit, manager + ".Unit", "ActiveEnterTimestampMonotonic")
    limit = query("get-property", manager, unit, manager + ".Service", "RuntimeMaxUSec")
    if not began or limit == 2**64 - 1:
        raise SystemExit("--drain needs a running user service with a finite RuntimeMaxSec")
    return (began + limit) / 1_000_000


def load(path, default=None):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return default


@contextlib.contextmanager
def locked(path, nonblocking=False):
    with path.open("a+") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | (fcntl.LOCK_NB if nonblocking else 0))
        yield handle


def reconcile(jobs):
    """A restarted worker must never replay an interrupted game or signal an unrelated PID."""
    for ticket in jobs.glob("*.running"):
        job = load(ticket)
        d = forge.LAB / "runs" / forge.validate_name(job["name"])
        result = load(d / "result.json")
        if result and result.get("ticket") != job.get("ticket"):
            raise RuntimeError(f"receipt mismatch for {d.name}")
        if not result:
            for cwd in Path("/proc").glob("[0-9]*/cwd"):
                try:
                    if cwd.readlink() == d:
                        raise RuntimeError(f"unreaped process in {d}, refusing a second worker")
                except OSError:
                    continue
            result = dict(name=d.name, dir=str(d), ticket=job.get("ticket"), state="interrupted", code="interrupted", finished=time.time(),
                          origin=job.get("origin"), wall=None, error="worker stopped before terminal receipt")
            forge.atomic(d / "result.json", result)
        ticket.rename(ticket.with_suffix("." + result["state"]))


def apply_quota(unit, cores):
    # Only the manager's own, newly created transient service is eligible.
    if unit:
        subprocess.run(["systemctl", "--user", "set-property", "--runtime", unit,
                        f"CPUQuota={int(100 * cores)}%"], check=True, timeout=5)


def work(limit, memory, gap, refill=False, mode="many", desktop=False, once=False, unit=None):
    jobs = forge.LAB / "fifo"
    jobs.mkdir(parents=True, exist_ok=True)
    runtime = Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"))
    with locked(runtime / "forge-operations.lock", True), locked(jobs / ".worker", True) as lock:
        deadline = service_deadline()
        worker = dict(managed=True, host=socket.gethostname(), pid=os.getpid(), mode=mode,
                      limit=limit, memory=memory, gap=gap, desktop=desktop or balance.desktop_host(),
                      revision=load(forge.ROOT / "worker.json"), unit=unit)
        try:
            root = cpu_root()
        except OSError as exc:
            root = None
            print("CPU delegation unavailable, slot limits only:", exc, flush=True)
        worker["live_cpu"] = root is not None
        reconcile(jobs)
        lock.truncate(0)
        json.dump(worker, lock)
        lock.flush()
        manager = Manager(jobs, worker, deadline, refill, once, root)
        try:
            manager.loop()
        finally:
            for game in manager.active.copy():
                game.finish("interrupted", "worker shutdown")
            lock.truncate(0)


def read_ticket(ticket):
    """A damaged or pre-migration head must never block the entire queue."""
    try:
        job = load(ticket)
        d = forge.LAB / "runs" / forge.validate_name(job["name"])
        if (ticket.stem != job["ticket"] or not ticket.samefile(d / "job.json")
                or forge.digest(ticket) != (d / "job.sha256").read_text()
                or job["mode"] not in ("single", "many")
                or not all(job["origin"][key] for key in ("commit", "branch", "owner", "mod_sha256"))):
            raise ValueError("ticket or source identity changed")
        return job
    except (ValueError, KeyError, OSError, TypeError) as exc:
        if ticket.exists():
            ticket.rename(ticket.with_suffix(".held"))
        print("held invalid ticket", ticket.name, str(exc), flush=True)
        return None


class Manager:
    def __init__(self, jobs, worker, deadline, refill, once, root=None):
        self.root = root
        self.jobs, self.worker = jobs, worker
        self.deadline, self.refill, self.once = deadline, refill, once
        self.control = balance.Balance(worker["desktop"])
        self.active = []
        self.next_start = self.next_record = 0
        self.newest = self.reason = self.quota = None
        self.draining = False

    @property
    def long_game_gib(self):
        return 6 if self.worker["desktop"] else 4

    def reap(self):
        for game in self.active.copy():
            try:
                state = game.poll()
            except (OSError, ValueError, KeyError) as exc:
                state = game.finish("failed", str(exc))
            if state:
                self.active.remove(game)
                if self.refill and game is self.newest and state == "done":
                    self.next_start = 0

    def step(self):
        self.reap()
        now, worker = time.monotonic(), self.worker
        waiting = sorted(self.jobs.glob("*.waiting"))
        ticket = waiting[0] if waiting else None
        if ticket:
            job = read_ticket(ticket)
            if job is None:
                ticket = None
        health = balance.sample(forge.available())
        ticks = {g.d.name: g.tick for g in self.active}
        mode, target = worker["mode"], 0
        try:
            override = active_controls(self.jobs)
            limit = effective_limit(worker, override)
            for game in self.active:
                setting = override.get("slow:" + game.d.name, {})
                percent = setting.get("percent") if setting.get("ticket") == game.job["ticket"] else None
                if game.set_speed(percent):
                    # Never score a slot trial across a manual speed change.
                    self.control.snapshot = self.control.baseline = None
                    self.next_record = 0
            mode = override.get("mode", mode)
            if mode not in ("many", "single") or not isinstance(limit, int) or limit < 0:
                raise ValueError("invalid controls")
            if ticket and job["mode"] == "single":
                mode = "single"
            if any(g.meta["mode"] == "single" for g in self.active):
                mode = "single"
            target, reason = self.control.decide(now, ticks, bool(waiting), mode, limit, health)
            self.throttle()
            if any(g.cpu_error for g in self.active):
                reason = "CPU control unavailable, admissions paused"
            elif ticket and not self.draining:
                reason = self.admit(ticket, job, mode, target, now, reason)
        except (ValueError, TypeError, KeyError, OSError, subprocess.SubprocessError) as exc:
            reason = f"blocked: {exc}"
        if self.draining:
            reason = "draining for service deadline"
        if self.active and self.active[-1].d.name not in ticks:
            self.control.rates, self.control.total = {}, None
        state = dict(time=time.time(), worker=worker, mode=mode, target=target, reason=reason, health=health,
                     long_game_gib=self.long_game_gib, available_seconds=round(self.deadline-now),
                     aggregate_tps=self.control.total, tps=self.control.rates, quota_cores=self.quota,
                     active={g.d.name: dict(tick=g.tick, pid=g.p.pid, started=g.meta["started"], ticket=g.job["ticket"],
                                              cpu_percent=g.percent, cpu_error=g.cpu_error,
                                              remaining_seconds=round(g.job["seconds"] - (now - g.started))) for g in self.active},
                     waiting=len(list(self.jobs.glob("*.waiting"))))
        forge.atomic(self.jobs / "status.json", state)
        if reason != self.reason or now >= self.next_record:
            with (self.jobs / "history.jsonl").open("a") as history:
                history.write(json.dumps(state) + "\n")
            self.next_record, self.reason = now + 30, reason
        return not self.active and (self.draining or self.once and not state["waiting"])

    def throttle(self):
        if not self.worker["desktop"] or not self.worker["unit"]:
            return
        # Yield CPU even while a long game drains. No system-wide power changes.
        quota = 0.65 if self.control.pressured else max(1, min(self.worker["limit"], len(os.sched_getaffinity(0)) - 2))
        if quota != self.quota:
            apply_quota(self.worker["unit"], quota)
            self.quota = quota

    def admit(self, ticket, job, mode, target, now, reason):
        if len(self.active) >= target:
            return reason
        if job.get("workers") and sum(g.job["cohort"] == job["cohort"] for g in self.active) >= job["workers"]:
            return "cohort limit"
        if now < self.next_start:
            return "start gap"
        if job["seconds"] + 15 * self.worker["limit"] + 10 > self.deadline - now:
            self.draining = True
            return "deadline"
        if any(g.generating and g.job["cfg"]["map"] == job["cfg"].get("map") for g in self.active):
            return "creating shared map"
        with locked(forge.LAB / ".gate", True):
            # The operator may have lowered the cap since the tick began.
            if len(self.active) >= effective_limit(self.worker, active_controls(self.jobs)):
                return "slot limit changed"
            # Wide late-game saves have exceeded 6 GiB. Keep reserving growth
            # while any long game is resident, including during short backfills.
            long_game = any(j["resume"] or j["ticks"] >= 1_000_000 for j in [job, *(g.job for g in self.active)])
            if not forge.capacity(self.worker["limit"], self.worker["memory"],
                                  reserve=6 if self.worker["desktop"] else 3,
                                  minimum=self.long_game_gib if long_game else 0):
                return "memory reservation or process cap"
            if not ticket.exists() or read_ticket(ticket) != job:
                return "queue changed"
            running = ticket.rename(ticket.with_suffix(".running"))
            game = Game(running, job, mode, self.worker)
            if self.root:
                game.group = self.root / ("run-" + uuid.uuid4().hex)
            try:
                game.launch()
            except (OSError, ValueError, KeyError) as exc:
                game.finish("failed", str(exc))
                return "launch failed"
            self.active.append(game)
            self.newest = game
            self.next_start = time.monotonic() + self.worker["gap"]
            print("start", game.d.name, mode, job["origin"]["branch"], job["origin"]["commit"], job["origin"]["owner"], flush=True)
        return "admitted"

    def loop(self):
        while not self.step():
            time.sleep(2)


def service(args):
    """Freeze the controller itself. It never imports code from a submitted mod."""
    subprocess.run(["systemctl", "--user", "list-units", "forge-*", "laya-*", "--state=running"], check=True)
    if forge.fifo_policy() is not None:
        raise SystemExit("a worker is already active in this lab")
    if not (forge.LAB / "runtime/bin/x64/factorio").is_file():
        raise SystemExit("missing private engine in FORGE_LAB")
    if forge.available() < args.memory:
        raise SystemExit("not enough available memory to start the worker")
    snapshot = forge.LAB / "controllers" / uuid.uuid4().hex
    code = snapshot / "forge"
    code.mkdir(parents=True)
    for name in ("forge.py", "fifo.py", "balance.py"):
        shutil.copyfile(forge.ROOT / "forge" / name, code / name)
    source = forge.provenance(forge.ROOT / "forge/belt", "operator")
    revision = dict(commit=source["commit"], branch=source["branch"], dirty=source["dirty"],
                    code_sha256=forge.mod_digest(code))
    forge.atomic(snapshot / "worker.json", revision)
    if source["dirty"]:
        revision["diff"] = subprocess.check_output(["git", "-C", forge.ROOT, "diff", "HEAD", "--", "forge"], text=True)
        revision["untracked"] = {p.name: p.read_text() for p in code.glob("*.py") if subprocess.run(
            ["git", "-C", forge.ROOT, "ls-files", "--error-unmatch", "forge/" + p.name], capture_output=True).returncode}
    forge.atomic(snapshot / "freeze.json", revision)
    unit = "forge-operations.service"
    desktop = balance.desktop_host() or args.desktop
    cmd = ["systemd-run", "--user", "--collect", "--unit", unit, "-p", f"RuntimeMaxSec={args.runtime}",
           "-p", "Delegate=cpu", "-p", "DelegateSubgroup=manager",
           "-p", "KillMode=control-group", "-p", "Nice=10" if desktop else "Nice=5",
           "-p", "CPUWeight=15" if desktop else "CPUWeight=70", "-p", "IOWeight=20",
           "--setenv=FORGE_LAB=" + str(forge.LAB)]
    for key in ("FORGE_TEMP_STOP", "FORGE_CPU_PSI", "FORGE_FIXED_SLOTS"):
        if os.environ.get(key):
            cmd.append(f"--setenv={key}={os.environ[key]}")
    cmd.extend([sys.executable, "-u", str(code / "fifo.py"), "work",
           "--limit", str(args.limit), "--memory", str(args.memory), "--gap", str(args.gap), "--mode", args.mode])
    cmd.extend("--" + key for key in ("refill", "once", "desktop") if getattr(args, key))
    subprocess.run(cmd, check=True)


def effective_limit(worker, settings):
    cap = min(worker["limit"], settings.get("limit", worker["limit"]))
    for key, value in settings.items():
        if key.startswith("slow:"):
            cap = min(cap, value["slots"])
    return cap


def active_controls(jobs):
    current = load(jobs / "controls.json", {})
    if not isinstance(current, dict):
        raise ValueError("invalid controls")
    for key, entry in current.items():
        if not isinstance(entry, dict) or "value" not in entry:
            raise ValueError("invalid controls")
        if key.startswith("slow:"):
            rule = entry["value"]
            if (not isinstance(rule, dict) or not rule.get("ticket") or type(rule.get("slots")) is not int
                    or rule["slots"] < 0 or type(rule.get("percent")) is not int or not 10 <= rule["percent"] <= 95):
                raise ValueError("invalid slowdown")
        elif key not in ("mode", "limit"):
            raise ValueError("invalid controls")
    return {key: entry["value"] for key, entry in current.items() if entry.get("until", float("inf")) > time.time()}


def slow_runs(jobs, current, args):
    report = load(jobs / "status.json", {})
    if not forge.worker_ready() or time.time() - report.get("time", 0) > 15 or not report["worker"].get("live_cpu"):
        raise ValueError("need a live worker with per-game CPU delegation")
    active = report["active"]
    settings = active_controls(jobs)
    names = set(args.names)
    for name in names:
        run = active.get(forge.validate_name(name))
        if (not run or run.get("cpu_error") or not (jobs / (run["ticket"] + ".running")).exists()):
            raise ValueError(f"{name} is not a controllable active game")
    # Existing pauses and explicit limits are independent. Each newly selected
    # game reserves one fewer future slot, even after that game finishes.
    prior = min([len(active)] + [v["slots"] for k, v in settings.items() if k.startswith("slow:")])
    new = sum("slow:" + name not in settings for name in names)
    slots = max(0, prior - new) if args.slots is None else args.slots
    if not names or not 10 <= args.percent <= 95 or not 0 <= slots <= len(active):
        raise ValueError("use 10–95 percent and a slot ceiling between zero and current occupancy")
    for name in names:
        entry = {"value": dict(ticket=active[name]["ticket"], percent=args.percent, slots=slots)}
        if args.minutes:
            entry["until"] = time.time() + args.minutes * 60
        current["slow:" + name] = entry


def controls(jobs, args):
    jobs.mkdir(exist_ok=True, parents=True)
    with locked(forge.LAB / ".gate"):
        path = jobs / "controls.json"
        current = {} if args.action == "auto" else load(path, {})
        if args.action == "slow":
            slow_runs(jobs, current, args)
        elif args.action == "restore":
            for key in list(current):
                if key.startswith("slow:") and (not args.names or key[5:] in args.names):
                    del current[key]
        elif args.action != "auto":
            key = "mode" if args.action == "mode" else "limit"
            value = 0 if args.action == "pause" else getattr(args, key)
            current[key] = {"value": value}
            if args.minutes:
                current[key]["until"] = time.time() + args.minutes * 60
        forge.atomic(path, current)
        owner = os.getenv("T3CODE_THREAD_ID") or os.getenv("FORGE_OWNER") or os.getenv("CODEX_THREAD_ID")
        with (jobs / "actions.jsonl").open("a") as log:
            log.write(json.dumps(dict(time=time.time(), action=args.action, settings=current, owner=owner)) + "\n")
        return active_controls(jobs)


def ticket_action(name, action):
    d = forge.LAB / "runs" / forge.validate_name(name)
    job = load(d / "job.json")
    if not job or not job.get("ticket") or Path(job["ticket"]).name != job["ticket"] or job["name"] != name:
        raise SystemExit("unknown or legacy run")
    with locked(forge.LAB / ".gate"):
        ticket = forge.LAB / "fifo" / job["ticket"]
        if forge.digest(d / "job.json") != (d / "job.sha256").read_text():
            raise SystemExit("changed ticket, inspect manually")
        if action == "cancel":
            if (d / "result.json").exists():
                return
            if ticket.with_suffix(".running").exists():
                (d / "cancel").touch()
                return
            for suffix in (".waiting", ".held"):
                if ticket.with_suffix(suffix).exists():
                    forge.atomic(d / "result.json", dict(name=name, ticket=job["ticket"], state="cancelled", code="cancelled", dir=str(d),
                                wall=0, origin=job["origin"], error="", finished=time.time()))
                    ticket.with_suffix(suffix).rename(ticket.with_suffix(".cancelled"))
                    return
            raise SystemExit("ticket not cancellable")
        before, after = (".waiting", ".held") if action == "hold" else (".held", ".waiting")
        ticket.with_suffix(before).rename(ticket.with_suffix(after))


def snapshot(jobs, history=False, search=None, last=50):
    report = load(jobs / "status.json", {})
    report["online"] = bool((forge.fifo_policy() or {}).get("managed"))
    report["stale"] = not forge.worker_ready() or time.time() - report.get("time", 0) > 15
    try:
        report["controls"] = active_controls(jobs)
    except (ValueError, TypeError):
        report["controls"] = {"error": "invalid controls"}
    report["jobs"] = []
    for path in sorted(jobs.glob("[0-9]*"), reverse=history):
        if not history and path.suffix not in (".waiting", ".running", ".held"):
            continue
        try:
            job = load(path)
            if job is None:
                continue
            origin = job.get("origin", {})
            if search and search not in str([job["name"], origin, job.get("cohort")]):
                continue
            result = load(forge.LAB / "runs" / job["name"] / "result.json", {}) if history else {}
            report["jobs"].append(dict(name=job["name"], state=path.suffix[1:], mode=job.get("mode"),
                                       cohort=job.get("cohort"), tick=result.get("tick"), wall=result.get("wall"),
                                       average_tps=result.get("average_tps"), **origin))
        except (ValueError, KeyError, TypeError, AttributeError):
            report["jobs"].append(dict(name=path.name, state="invalid"))
        if len(report["jobs"]) >= last:
            break
    return report


def status(jobs, args):
    report = snapshot(jobs, args.action == "history", args.filter, args.last)
    if args.json:
        print(json.dumps(report))
        return
    print("STALE" if report["stale"] else "LIVE", report.get("mode"), "target", report.get("target"),
          "aggregate TPS", report.get("aggregate_tps"), "decision", report.get("reason"), report.get("health", {}))
    for key, rule in report["controls"].items():
        if key.startswith("slow:"):
            print("slow", key[5:], f'{rule["percent"]}% CPU', "drain to", rule["slots"], "slots")
    for row in report["jobs"]:
        name = row["name"]
        live = report.get("active", {}).get(name, {})
        cpu = live.get("cpu_error") or (str(live["cpu_percent"]) + "%" if live.get("cpu_percent") else "auto")
        print(row["state"], name, "CPU", cpu if live else "-", "tick", live.get("tick", row.get("tick")),
              "TPS", report.get("tps", {}).get(name, row.get("average_tps")), row.get("branch"), row.get("commit", "")[:12], row.get("owner"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    add = commands.add_parser("add")
    add.add_argument("name")
    add.add_argument("ticks", type=int)
    add.add_argument("--mod", type=Path, default=forge.ROOT / "forge/belt")
    add.add_argument("--seconds", type=int, default=10800)
    add.add_argument("--owner")
    add.add_argument("--mode", choices=("many", "single"), default="many")
    source = add.add_mutually_exclusive_group()
    source.add_argument("--cfg", type=json.loads, default={})
    source.add_argument("--resume", type=Path)
    for action in ("start", "work"):
        worker = commands.add_parser(action)
        worker.add_argument("--limit", type=int)
        worker.add_argument("--memory", type=float, default=8)
        worker.add_argument("--gap", type=int, default=10)
        worker.add_argument("--mode", choices=("single", "many"), default="many")
        worker.add_argument("--desktop", action="store_true")
        worker.add_argument("--drain", action="store_true", help="always enabled for managed workers")
        worker.add_argument("--refill", action="store_true")
        worker.add_argument("--once", action="store_true", help="exit after draining the queue")
        if action == "start":
            worker.add_argument("--runtime", type=int, default=28800)
    slow = commands.add_parser("slow", help="cap running games and drain slots without stopping them")
    slow.add_argument("names", nargs="+")
    slow.add_argument("--percent", type=int, default=50, help="CPU percent of one core per selected run")
    slow.add_argument("--slots", type=int, help="ceiling after natural exits, default one fewer slot per selected run")
    slow.add_argument("--minutes", type=int)
    commands.add_parser("restore", help="remove named slowdowns, or all if no names").add_argument("names", nargs="*")
    for action in ("mode", "limit", "pause", "auto"):
        ctl = commands.add_parser(action)
        if action == "mode":
            ctl.add_argument("mode", choices=("single", "many"))
        if action == "limit":
            ctl.add_argument("limit", type=int)
        if action != "auto":
            ctl.add_argument("--minutes", type=int)
    for action in ("hold", "release", "cancel", "show", "wait"):
        commands.add_parser(action).add_argument("name")
    for action in ("status", "history"):
        view = commands.add_parser(action)
        view.add_argument("--json", action="store_true")
        view.add_argument("--filter")
        view.add_argument("--last", type=int, default=50)
    args = parser.parse_args()
    jobs = forge.LAB / "fifo"
    action = args.action
    if action == "add":
        d = forge.submit(**{k: v for k, v in vars(args).items() if k != "action"})
        origin = load(d / "job.json")["origin"]
        print(d, origin["branch"], origin["commit"], origin["owner"])
    elif action in ("start", "work"):
        if args.limit is None:
            args.limit = 2 if args.desktop or balance.desktop_host() else 12
        if args.limit < 1 or not 0 < args.memory < float("inf") or args.gap < 0 or getattr(args, "runtime", 1) <= 0:
            parser.error("expected positive limits, memory and runtime and a nonnegative gap")
        if action == "start":
            service(args)
        else:
            unit = "forge-operations.service" if Path("/proc/self/cgroup").read_text().strip().endswith("/forge-operations.service/manager") else None
            if not unit or not (forge.ROOT / "worker.json").exists():
                parser.error("use fifo.py start to freeze and supervise the controller")
            work(args.limit, args.memory, args.gap, refill=args.refill, mode=args.mode, desktop=args.desktop, once=args.once, unit=unit)
    elif action in ("hold", "release", "cancel"):
        ticket_action(args.name, action)
    elif action in ("mode", "limit", "pause", "auto", "slow", "restore"):
        if getattr(args, "limit", 0) < 0 or (getattr(args, "minutes", None) is not None and args.minutes <= 0):
            parser.error("use a nonnegative limit and positive duration")
        args.minutes = getattr(args, "minutes", None)
        try:
            print(json.dumps(controls(jobs, args)))
        except ValueError as exc:
            parser.error(str(exc))
    elif action in ("show", "wait"):
        d = forge.LAB / "runs" / forge.validate_name(args.name)
        if action == "wait":
            result = forge.wait(d, load_rows=False)
            print(json.dumps(result, indent=2))
            sys.exit(int(result["code"] != 0))
        print(json.dumps({k: load(d / (k + ".json")) for k in ("job", "launch", "result")}, indent=2))
    else:
        status(jobs, args)


if __name__ == "__main__":
    main()
