#!/usr/bin/env python3
# Path: forge/events.py | Purpose: Show what a Forge event log holds, or a few events of it, in little output.
"""events.py LOG                                  every event: how often, from when to when, its fields (? = not in every row)
events.py LOG EVENT[,EVENT] [--from T] [--to T] [--keys a,b.c] [--last N] [--width N]

LOG is a forge.jsonl or the name of a run in the lab. A dotted key goes into a nested field. At most N rows (default 20), each cut at
--width characters (default 300), so that a look into a log of 30 MB never floods the reader."""
import argparse, json, os
from collections import Counter, deque
from pathlib import Path

LAB = Path(os.environ.get("FORGE_LAB", Path.home() / "Github_Desktop/Factorio_Cursor_RL_Agent/data/forge-lab"))


def rows(path):
    with open(path, errors="replace") as f:
        for line in f:
            try:
                row = json.loads(line)
            except ValueError:  # a running game's last line may be half written
                continue
            if isinstance(row, dict) and "event" in row:
                yield row


def pick(row, key):
    for part in key.split("."):
        if isinstance(row, list) and part.isdigit() and int(part) < len(row):
            row = row[int(part)]
        elif isinstance(row, dict):
            row = row.get(part)
        else:
            return None
    return row


def summary(path):
    seen = {}
    for r in rows(path):
        s = seen.setdefault(r["event"], [0, r.get("tick"), None, Counter(), {}])
        s[0], s[2] = s[0] + 1, r.get("tick")
        for k, v in r.items():
            if k not in ("event", "tick"):
                s[3][k] += 1
                s[4][k] = {dict: "{}", list: "[]"}.get(type(v), "")
    for event, (n, first, last, keys, kind) in sorted(seen.items()):
        yield f"{event} x{n} {first}..{last}: " + " ".join(k + kind[k] + ("" if c == n else "?") for k, c in keys.items())


def select(path, events, start=0, end=float("inf"), keys=None, last=20, width=300):
    kept, n = deque(maxlen=last), 0
    for r in rows(path):
        if r["event"] in events and start <= (r.get("tick") or 0) <= end:
            n += 1
            kept.append(r)
    for r in kept:
        body = {k: pick(r, k) for k in keys} if keys else {k: v for k, v in r.items() if k not in ("event", "tick")}
        text = f"{r.get('tick')} {r['event']} {json.dumps(body, separators=(',', ':'))}"
        yield text if len(text) <= width else text[:width] + "…"
    yield f"({len(kept)} of {n} rows)"


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("log")
    p.add_argument("events", nargs="?")
    p.add_argument("--from", dest="start", type=float, default=0)
    p.add_argument("--to", dest="end", type=float, default=float("inf"))
    p.add_argument("--keys")
    p.add_argument("--last", type=int, default=20)
    p.add_argument("--width", type=int, default=300)
    a = p.parse_args()
    log = Path(a.log) if os.path.isfile(a.log) else LAB / "runs" / a.log / "script-output/forge.jsonl"
    out = select(log, a.events.split(","), a.start, a.end, a.keys and a.keys.split(","), a.last, a.width) if a.events else summary(log)
    print("\n".join(out))
