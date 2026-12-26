#!/usr/bin/env python3
# Path: forge/fifo.py | Purpose: Freeze and admit disposable belt games in submission order across worktrees.
"""Submit with 'add NAME TICKS [--cfg JSON | --resume ZIP]'. One 'work' service per lab. See forge/README.md."""
import argparse
import fcntl
import json
import os
import re
import socket
import subprocess
import time
from pathlib import Path

import forge


def submit(name, ticks, mod, cfg, resume, seconds):
    if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_-]*", name) or min(ticks, seconds) <= 0:
        raise ValueError("expected a run name and positive ticks and timeout")
    lab = forge.LAB
    save = resume or (lab / "maps" / (cfg["map"] + ".zip") if cfg.get("map") else forge.ROOT / "saves/mod_playground.zip")
    if not save.is_file() or not (mod / "control.lua").is_file():
        raise FileNotFoundError(f"check save {save} and mod {mod}")
    d = forge.stage(name, mod, save, replace=False)
    jobs = lab / "fifo"
    jobs.mkdir(exist_ok=True)
    job = dict(name=name, ticks=ticks, seconds=seconds, resume=bool(resume), source=str(save.resolve()),
               mod=str(mod.resolve()), cfg={**cfg, "max_ticks": ticks})
    (d / "job.json").write_text(json.dumps(job, indent=2))
    with (jobs / ".submit").open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        lock.seek(0)
        seq = int(lock.read() or 0) + 1
        lock.seek(0)
        lock.truncate()
        lock.write(str(seq))
        lock.flush()
        (jobs / f"{seq:012}-{name}.waiting").hardlink_to(d / "job.json")
    return d


def latest(d):
    try:
        with (d / "script-output/forge.jsonl").open("rb") as log:
            log.seek(max(0, log.seek(0, 2) - 262144))
            for line in reversed(log.read().split(b"\n")[:-1]):
                try:
                    return json.loads(line)["tick"]
                except (ValueError, KeyError):
                    continue
    except FileNotFoundError:
        pass
    return 0


def start(d, job):
    cmd = [str(forge.LAB / "runtime/bin/x64/factorio"), "-c", str(d / "config.ini"), "--mod-directory", str(d / "mods")]
    if job["resume"]:
        (d / "saves").mkdir(exist_ok=True)
        (d / "server.json").write_text(json.dumps(dict(name=d.name, description="", visibility=dict(public=False, lan=False),
            auto_pause=False, require_user_verification=False, autosave_interval=0, non_blocking_saving=False)))
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        cmd += ["--start-server", str(d / "start.zip"), "--server-settings", str(d / "server.json"), "--bind", f"127.0.0.1:{port}"]
    else:
        cmd += ["--test-save", str(d / "start.zip"), "--test-ticks", str(job["ticks"] + 10), "--test-arg", json.dumps(job["cfg"])]
    with (d / "stdout.txt").open("x") as out:
        return subprocess.Popen(cmd, cwd=d, env=forge.env(), stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT)


def admit(ticket, limit, memory):
    # Use the same lock as legacy forge.run callers. Never wait for a slot with active children to reap.
    with (forge.LAB / ".gate").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        cap = forge.LAB / "at_once"
        if cap.exists():
            limit = min(limit, int(cap.read_text()))
        free = next(int(x.split()[1]) for x in Path("/proc/meminfo").read_text().splitlines() if x.startswith("MemAvailable")) / 2**20
        games = 0
        for path in Path("/proc").glob("[0-9]*/comm"):
            try:
                games += path.read_text().strip() == "factorio"
            except OSError:
                continue
        if games >= limit or free < memory:
            return
        subprocess.run(["systemctl", "--user", "list-units", "forge-*", "laya-*", "--state=running", "--no-legend"],
                       stdout=subprocess.DEVNULL, check=True)
        job = json.loads(ticket.read_text())
        d = forge.LAB / "runs" / job["name"]
        running = ticket.rename(ticket.with_suffix(".running"))
        print(time.ctime(), "start", d.name, games, "already running,", round(free, 1), "GiB free", flush=True)
        try:
            return running, d, job, start(d, job), time.monotonic()
        except OSError as error:
            print(error, flush=True)
            running.rename(ticket.with_suffix(".failed"))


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


def work(limit, memory, gap, drain=False, refill=False):
    jobs = forge.LAB / "fifo"
    jobs.mkdir(exist_ok=True)
    active = []
    next_start = 0
    newest = None
    deadline = service_deadline() if drain else None
    # A timed-out replay may take up to 15 seconds to reap. Workers reap serially.
    cleanup = 15 * limit + 10
    draining = False
    with (jobs / ".worker").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        while True:
            for row in active.copy():
                ticket, d, job, p, began = row
                expired = time.monotonic() - began >= job["seconds"]
                reached = job["resume"] and latest(d) >= job["ticks"]
                if p.poll() is None:
                    if not (expired or reached):
                        continue
                    p.terminate()
                    try:
                        p.wait(15)
                    except subprocess.TimeoutExpired:
                        p.kill()
                        p.wait()
                    status = "done" if reached else "timeout"
                else:
                    status = "done" if not job["resume"] and p.returncode == 0 else "failed"
                print(time.ctime(), status, d.name, "exit", p.returncode, "last tick", latest(d), flush=True)
                ticket.rename(ticket.with_suffix("." + status))
                active.remove(row)
                # The gap protects a starting game. An older child exiting says
                # nothing about the newest launch, and a crash must not speed up retries.
                if refill and p is newest and status == "done":
                    next_start = 0
            if draining:
                if not active:
                    return
                time.sleep(2)
                continue
            ticket = min(jobs.glob("*.waiting"), default=None)
            if ticket and time.monotonic() >= next_start:
                if deadline is not None:
                    seconds = json.loads(ticket.read_text())["seconds"]
                    remaining = deadline - time.monotonic()
                    if remaining < seconds + cleanup:
                        print(time.ctime(), "draining before", ticket.name, int(remaining), "seconds left,",
                              seconds + cleanup, "needed including cleanup", flush=True)
                        draining = True
                        continue
                row = admit(ticket, limit, memory)
                if row:
                    active.append(row)
                    newest = row[3]
                    next_start = time.monotonic() + gap
            time.sleep(2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    add = commands.add_parser("add")
    add.add_argument("name")
    add.add_argument("ticks", type=int)
    add.add_argument("--mod", type=Path, default=forge.ROOT / "forge/belt")
    add.add_argument("--seconds", type=int, default=10800)
    source = add.add_mutually_exclusive_group()
    source.add_argument("--cfg", type=json.loads, default={})
    source.add_argument("--resume", type=Path)
    worker = commands.add_parser("work")
    worker.add_argument("--limit", type=int, default=7)
    worker.add_argument("--memory", type=float, default=7, help="minimum available GiB")
    worker.add_argument("--gap", type=int, default=90, help="seconds between starts")
    worker.add_argument("--drain", action="store_true", help="leave jobs queued if their timeout would exceed this service's RuntimeMaxSec")
    worker.add_argument("--refill", action="store_true", help="end the gap early when the newest game finishes successfully")
    commands.add_parser("status")
    args = vars(parser.parse_args())
    action = args.pop("action")
    if action == "status":
        for path in sorted((forge.LAB / "fifo").glob("[0-9]*")):
            print(path.name)
    elif action == "add":
        print(submit(**args))
    else:
        work(**args)
