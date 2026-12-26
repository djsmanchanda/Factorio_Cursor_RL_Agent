#!/usr/bin/env python3
# Path: forge/critical.py | Purpose: Reconstruct the last observed prerequisite of each milestone and show concurrent resource states without double counting.
"""critical.py OUTPUT RUN...  Each RUN contains script-output/{forge,trace}.jsonl from a scratch campaign."""
import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

from events import rows

PACKS = dict(vulcanus="metallurgic", gleba="agricultural", fulgora="electromagnetic", aquilo="cryogenic")
UNITS = ("engineer", "robots", "labs", "silo", "hauler", "planner")


def events(path):
    times, reports = {"start": 0}, {}
    for r in rows(path):
        t, kind = r["tick"], r["event"]
        if kind == "report":
            reports[t] = {k: r.get(k) for k in ("fleet", "bots", "held", "wall", "waiting")}
        elif kind == "milestone":
            times.setdefault(r["name"], t)
        elif kind == "researched":
            times.setdefault("tech " + r["name"], t)
        elif kind in ("orbit", "ship"):
            times.setdefault(kind + " " + r["step"], t)
        elif kind == "trip":
            times.setdefault(r["world"] + " " + r["step"], t)
    return times, reports


def dependencies():
    # Edges represent necessary gates, not the order in which independent lines happen to finish.
    links = {
        "mp4": ("blue", "purple"),
        "research": (), "red": ("tech automation-science-pack",), "green": ("tech logistic-science-pack",),
        "steel": ("tech steel-processing",), "plastic": ("tech plastics",),
        "advanced": ("plastic", "tech advanced-circuit"), "rolling": ("advanced",),
        "blue": ("advanced", "tech chemical-science-pack"), "processing": ("advanced", "tech processing-unit"),
        "structure": ("plastic", "steel", "tech low-density-structure"),
        "purple": ("tech production-science-pack", "advanced", "steel"), "military": ("tech military-science-pack",),
        "utility": ("processing", "structure", "tech utility-science-pack"),
        "orbit ordered": ("tech rocket-silo", "processing", "structure"),
        "orbit hub": ("orbit ordered",), "orbit built": ("orbit hub",),
        "space": ("orbit built",), "ship hub": ("orbit hub",),
        "ship built": ("ship hub", "tech space-platform-thruster"),
        "tech logistic-science-pack": ("research",),
        "tech rocket-silo": ("blue", "tech processing-unit", "tech low-density-structure", "tech rocket-fuel"),
        "tech chemical-science-pack": ("green", "tech advanced-circuit"),
        "tech advanced-circuit": ("tech plastics",), "tech plastics": ("tech oil-processing",),
        "tech oil-processing": ("green",), "tech steel-processing": ("research",),
        "tech space-platform-thruster": ("space",),
    }
    for tech in ("construction-robotics", "processing-unit", "low-density-structure", "rocket-fuel",
                 "production-science-pack", "utility-science-pack"):
        links["tech " + tech] = ("blue",)
    prev = "ship built"
    for planet, pack in PACKS.items():
        route = "tech planet-discovery-" + planet
        links[route] = ("space",) if planet != "aquilo" else tuple(p + "-science-pack" for p in list(PACKS.values())[:3])
        links[planet + " kit"] = (route, prev)
        links[planet + " rides up"] = (planet + " kit",)
        links[planet + " arrives"] = (planet + " rides up",)
        links[planet + " lands"] = (planet + " arrives",)
        links[planet + " pickup"] = (planet + " lands",)
        links[planet + " is home"] = (planet + " pickup", planet + " lands")
        links[pack + "-science-pack"] = (planet + " lands", "tech " + pack + "-science-pack")
        links["tech " + pack + "-science-pack"] = (planet + " lands",)
        prev = planet + " is home"
    links["edge"] = ("tech stellar-discovery-solar-system-edge", "aquilo lands")
    links["tech stellar-discovery-solar-system-edge"] = ("cryogenic-science-pack",)
    return links


def chain(times, graph, target):
    path = []
    while target != "start":
        end = times[target]
        options = [n for n in graph.get(target, ()) if n in times and times[n] <= end]
        parent = max(options, key=times.get, default="start")
        path.append((times[parent], end, target))
        target = parent
    return path[::-1]


def sample(a, b, r):
    doing = a.get("doing", "away or unobserved")
    fleet, available = r.get("fleet"), r.get("bots")
    bots = "unobserved"
    if fleet and available and fleet[0]:
        bots = "all available" if available[0] == fleet[0] else "some available" if available[0] else "all assigned"
    labs = ("none" if not a.get("study") else "switch" if a["study"] != b.get("study")
            else "progress" if b["progress"] > a["progress"] else "flat")
    silo = "unobserved"
    if "parts" in a:
        silo = ("full" if a["parts"] >= 50 else "parts changed" if b.get("parts") != a["parts"] else "unchanged")
    planner = ("empty" if not a["q"] else "active" if a["a"] else
               "power hold" if r.get("held") else "research wall" if r.get("wall") else "queued only")
    return doing, bots, labs, silo, a.get("location", "unobserved"), planner


def intervals(trace, reports):
    last = None
    report = {}
    seq = iter(sorted(reports.items()))
    new = next(seq, None)
    with trace.open() as f:
        for line in f:
            row = json.loads(line)
            if last is not None:
                t = last["tick"]
                while new and new[0] <= t:
                    report = new[1]
                    new = next(seq, None)
                if row["tick"] - t != 60:
                    raise ValueError(f"{trace}: expected 60 ticks after {t}")
                yield t, row["tick"], sample(last, row, report), last.get("study", "-")
            last = row


def frame(name, states, study):
    if name.startswith("tech "):
        return "research", name[5:], states[2] + " / " + study
    if name.startswith(("orbit ", "ship ")) or name.endswith(" rides up"):
        return "launch and cargo", name, "silo " + states[3]
    if name.split()[0] in PACKS or name.endswith("-science-pack"):
        return "journey and colony", name, "hauler " + states[4]
    return "home production", name, "engineer " + states[0]


def attribute(path, spans):
    # Intersect exact event boundaries with sampled intervals. Each tick appears in just one stack.
    stacks = Counter()
    i = 0
    for start, end, name in path:
        while i < len(spans) and spans[i][0] < end:
            a, b, states, study = spans[i]
            duration = min(b, end) - max(a, start)
            if duration > 0:
                stacks[frame(name, states, study)] += duration
            if b > end:
                break
            i += 1
    return stacks


def profile(run, out):
    source = run / "script-output"
    times, reports = events(source / "forge.jsonl")
    spans = list(intervals(source / "trace.jsonl", reports))
    if not spans or not 0 <= spans[0][0] < 60:
        raise ValueError(f"{run}: expected a trace from tick zero")
    if spans[0][0]:
        spans.insert(0, (0, spans[0][0], ("unobserved",) * len(UNITS), "-"))
    end = spans[-1][1]
    graph = dependencies()
    data = {"end": end, "targets": {}, "units": {}}
    with (out / (run.name + ".csv")).open("w", newline="") as f:
        write = csv.writer(f).writerow
        write(("from", "until", *UNITS, "study"))
        counts = defaultdict(Counter)
        for a, b, states, study in spans:
            write((a, b, *states, study))
            for unit, state in zip(UNITS, states):
                counts[unit][state] += b - a
        data["units"] = counts
    for name in sorted(graph.keys() & times.keys(), key=lambda k: (times[k], k)):
        if times[name] > end:
            continue
        path = chain(times, graph, name)
        stacks = attribute(path, spans)
        assert sum(stacks.values()) == times[name]
        data["targets"][name] = {"tick": times[name], "path": path, "stacks": [(*k, v) for k, v in sorted(stacks.items())]}
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("runs", type=Path, nargs="+")
    args = parser.parse_args()
    for name, count in Counter(run.name for run in args.runs).items():
        if count > 1:
            parser.error(f"duplicate run name {name!r}: each run directory must have a unique basename")
    args.output.mkdir(parents=True, exist_ok=True)
    data = {}
    for run in args.runs:
        data[run.name] = profile(run, args.output)
        print(run.name, data[run.name]["end"], "ticks", len(data[run.name]["targets"]), "targets", flush=True)
    raw = json.dumps(data, separators=(",", ":"))
    (args.output / "summary.json").write_text(raw)
    template = Path(__file__).with_name("critical.html").read_text()
    (args.output / "index.html").write_text(template.replace("/*DATA*/", raw.replace("<", "\\u003c")))


if __name__ == "__main__":
    main()
