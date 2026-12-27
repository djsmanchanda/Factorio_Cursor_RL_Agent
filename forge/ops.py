#!/usr/bin/env python3
# Path: forge/ops.py | Purpose: Inspect and control a Forge worker from a terminal without opening a port.
"""Live operations console. Arrow keys select a run. Tab toggles history."""
import argparse
import curses
import datetime
import json
from types import SimpleNamespace

import fifo
import forge


def timeline(jobs, count):
    path = jobs / "history.jsonl"
    if not path.exists():
        return []
    with path.open("rb") as stream:
        stream.seek(max(0, stream.seek(0, 2) - 131072))
        lines = stream.read().split(b"\n")[:-1]
    rows = []
    for line in lines[-count:]:
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    return rows


def render(data, history, events, selected, height):
    health = data.get("health", {})
    games = data.get("active", {})
    jobs = data["jobs"]
    settings = data.get("controls", {})
    limits = {k: v for k, v in settings.items() if not k.startswith("slow:")}
    caps = [v["slots"] for k, v in settings.items() if k.startswith("slow:")]
    if caps:
        limits["drain to"] = min(caps)
    status = "OFFLINE" if not data["online"] else "STALE" if data["stale"] else "LIVE"
    lines = [f'FORGE   {status}   {data.get("mode", "-")}    {len(games)} active / {data.get("target", "-")} target'
             f' / {data.get("worker", {}).get("limit", "-")} worker cap'
             f'    {data.get("waiting", 0)} waiting    {data.get("aggregate_tps") or "—"} ticks/s',
             f'RAM free {health.get("available_gib")} GiB    CPU {health.get("temperature")} °C    '
             f'Pressure  CPU {health.get("cpu_psi")}%  RAM {health.get("memory_psi")}%',
             f'Decision   {data.get("reason", "waiting for first sample")}    Controls {limits}', ""]
    for row in events[-min(5, height // 6):]:
        when = datetime.datetime.fromtimestamp(row["time"]).strftime("%H:%M:%S")
        lines.append(f'  {when}   {len(row["active"]):2d} games    {str(row["aggregate_tps"] or "—"):>8} ticks/s'
                     f'   target {row["target"]}    {row["reason"]}')
    lines += ["", ("HISTORY" if history else "QUEUE") + "        Run                               Tick       TPS     Commit        Branch"]
    count = max(1, height - len(lines) - 9)
    start = max(0, selected - count + 1)
    for i, job in enumerate(jobs[start:start + count], start):
        name = job["name"]
        tick = games.get(name, {}).get("tick", job.get("tick"))
        rate = data.get("tps", {}).get(name, job.get("average_tps"))
        live = games.get(name, {})
        state = job["state"]
        if live.get("cpu_error"):
            state = "CPU error"
        elif live.get("cpu_percent"):
            state = f'CPU {live["cpu_percent"]}%'
        lines.append(f'{"›" if i == selected else " "} {state:<12} {name:<30.30} {str(tick or "—"):>9} '
                     f'{str(rate or "—"):>9}    {job.get("commit", "")[:12]}  {job.get("branch", "")}')
    if jobs:
        job = jobs[selected]
        lines += ["", "Run     " + job["name"], f'Owner   {job.get("owner", "unknown")}',
                  f'Source  {job.get("branch")}  {job.get("commit")}  {"dirty" if job.get("dirty") else ""}']
        live = games.get(job["name"], {})
        if live:
            lines.append(live.get("cpu_error") or f'Job deadline in {live.get("remaining_seconds")}s. CPU caps do not extend deadlines.')
    return lines


BUTTONS = [("s", "Slow 50%"), ("r", "Restore run"), ("R", "Restore all")]


def speed_action(jobs, data, selected, key):
    names = []
    if key != "R":
        if not data["jobs"] or data["jobs"][selected]["name"] not in data.get("active", {}):
            return "Select an active game."
        names = [data["jobs"][selected]["name"]]
    opts = SimpleNamespace(action="slow" if key == "s" else "restore", names=names,
                           percent=50, slots=None, minutes=None)
    try:
        settings = fifo.controls(jobs, opts)
    except (OSError, ValueError) as exc:
        return str(exc)
    if key == "s":
        slots = settings["slow:" + names[0]]["slots"]
        return f"Requested 50% of one core. Drain to {slots} slots on exit."
    return "Slowdown removed. Other limits remain in force."


def console(screen, search):
    screen.timeout(2000)
    curses.mousemask(curses.BUTTON1_CLICKED)
    jobs = forge.LAB / "fifo"
    selected, history, message = 0, False, ""
    while True:
        data = fifo.snapshot(jobs, history, search, 100)
        selected = min(max(0, selected), max(0, len(data["jobs"]) - 1))
        height, width = screen.getmaxyx()
        screen.erase()
        rows = render(data, history, timeline(jobs, 5), selected, height)
        keys = "Tab history  ↑↓ select  1 single  m many  p pause  a auto  c cool 30m  q quit"
        for y, line in enumerate(rows[:max(0, height - 2)]):
            screen.addnstr(y, 0, line, max(0, width - 1), curses.A_BOLD if not y or line.startswith("›") else 0)
        if height >= 2 and width >= 2:
            screen.addnstr(height - 2, 0, message, width - 1)
            screen.addnstr(height - 1, 0, keys, width - 1, curses.A_REVERSE)
        buttons = {}
        if height >= 3:
            x = 0
            for hotkey, label in BUTTONS:
                button = f"[{hotkey} {label}]"
                if x + len(button) >= width:
                    break
                screen.addstr(height - 3, x, button, curses.A_REVERSE)
                buttons.update(dict.fromkeys(range(x, x + len(button)), ord(hotkey)))
                x += len(button) + 2
        screen.refresh()
        key = screen.getch()
        if key == curses.KEY_MOUSE:
            _, x, y, _, flags = curses.getmouse()
            if flags & curses.BUTTON1_CLICKED and y == height - 3:
                key = buttons.get(x, -1)
        if key == ord("q"):
            return
        if key == 9:
            selected, history = 0, not history
        elif key in (curses.KEY_DOWN, curses.KEY_UP):
            selected += 1 if key == curses.KEY_DOWN else -1
        elif key in map(ord, "1mpacsrR"):
            if data["stale"]:
                message = "Worker offline or stale. Live controls locked."
                continue
            if key in map(ord, "srR"):
                message = speed_action(jobs, data, selected, chr(key))
                continue
            action = {"1": "mode", "m": "mode", "p": "pause", "a": "auto", "c": "limit"}[chr(key)]
            opts = SimpleNamespace(action=action, mode="single" if key == ord("1") else "many",
                                   minutes=30 if action == "limit" else None, limit=1)
            fifo.controls(jobs, opts)
            message = "Saved " + action + ". Running games drain normally."


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--filter", help="part of run, cohort, owner, branch or commit")
    args = parser.parse_args()
    curses.wrapper(console, args.filter)
