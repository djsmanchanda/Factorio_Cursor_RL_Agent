#!/usr/bin/env python3
# Path: forge/check_plan.py | Purpose: Follow every belt of a drawn factory from drill to consumer and report breaks before anything is built.
"""Usage: check_plan.py plan.json. The plan is written by a run with {"dump": true}."""
import json, math, sys
from collections import Counter, defaultdict

D = {0: (0, -1), 4: (1, 0), 8: (0, 1), 12: (-1, 0)}


def load(path):
    ents = []
    for e in json.load(open(path))["ents"]:
        n, x, y, d, kind, uid = e[:6]
        ents.append(dict(n=n, x=x, y=y, d=d, kind=kind, uid=uid, io=e[7] if len(e) > 7 else None, recipe=e[6] if len(e) > 6 else None))
    return ents


def tiles(e):
    x, y = math.floor(e["x"]), math.floor(e["y"])
    if e["n"] == "splitter":
        return [(x - 1, y), (x, y)] if e["d"] in (0, 8) else [(x, y - 1), (x, y)]
    return [(x, y)]


def check(ents):
    belt, clash = {}, []
    for e in ents:
        if e["n"] in ("transport-belt", "underground-belt", "splitter"):
            for t in tiles(e):
                if t in belt:
                    clash.append((t, belt[t]["kind"], e["kind"]))
                belt[t] = e
    feeds = defaultdict(list)          # tile -> tiles it hands items to
    dead, bad = [], []
    for t, e in belt.items():
        dx, dy = D[e["d"]]
        if e["n"] == "underground-belt" and e["io"] == "input":
            for k in range(1, 6):
                o = belt.get((t[0] + dx * k, t[1] + dy * k))
                if o and o["n"] == "underground-belt" and o["d"] == e["d"]:
                    if o["io"] == "output":
                        feeds[t].append((t[0] + dx * k, t[1] + dy * k))
                    else:
                        bad.append((t, e["kind"], "pairs with another entrance"))
                    break
            else:
                bad.append((t, e["kind"], "no exit"))
            continue
        outs = [(a + dx, b + dy) for a, b in tiles(e)] if e["n"] == "splitter" else [(t[0] + dx, t[1] + dy)]
        ok = False
        for o in outs:
            q = belt.get(o)
            if not q:
                continue
            if (q["d"] + 8) % 16 == e["d"]:
                bad.append((t, e["kind"], "faces head-on into " + q["kind"])); continue
            if q["n"] == "splitter" and q["d"] != e["d"]:
                bad.append((t, e["kind"], "hits a splitter from the side")); continue
            if q["n"] == "underground-belt" and q["io"] == "output" and q["d"] == e["d"]:
                bad.append((t, e["kind"], "runs into the back of an exit")); continue
            feeds[t].append(o); ok = True
        if not ok:
            dead.append((t, e["kind"]))
    return belt, feeds, dead, bad, clash


# Fluid ports in tiles from the machine's centre for a machine facing north, as (dx, dy, name); they turn with it.
PORTS = {"oil-refinery": [(-1, 3, "water"), (1, 3, "crude"), (-2, -3, "heavy"), (0, -3, "light"), (2, -3, "gas")],
         "sulfur": [(-1, -2, "water"), (1, -2, "gas")], "plastic-bar": [(-1, -2, "gas"), (1, -2, "gas")],
         "boiler": [(-2, 0, "water"), (2, 0, "water")]}


def turn(dx, dy, d):
    for _ in range((d or 0) // 4):
        dx, dy = -dy, dx
    return dx, dy


def pipes(ents):
    """Connected pipe systems, each with the machine ports, pumps and wells that touch it."""
    tile = {(math.floor(e["x"]), math.floor(e["y"])): e for e in ents if e["n"] in ("pipe", "pipe-to-ground")}
    near = defaultdict(set)
    for (x, y), e in tile.items():
        sides = list(D) if e["n"] == "pipe" else [e["d"]]
        for d in sides:
            o = (x + D[d][0], y + D[d][1])
            q = tile.get(o)
            if q and (q["n"] == "pipe" or q["d"] == (d + 8) % 16):
                near[(x, y)].add(o); near[o].add((x, y))
        if e["n"] == "pipe-to-ground":
            back = D[(e["d"] + 8) % 16]
            for k in range(1, 11):
                o = (x + back[0] * k, y + back[1] * k)
                q = tile.get(o)
                if q and q["n"] == "pipe-to-ground" and q["d"] % 8 == e["d"] % 8:
                    if q["d"] == (e["d"] + 8) % 16:
                        near[(x, y)].add(o)
                    break
    group, n = {}, 0
    for t in tile:
        if t in group:
            continue
        n += 1
        for s in reach(near, [t]):
            group[s] = n
    touch = defaultdict(Counter)
    for e in ents:
        cx, cy = math.floor(e["x"]), math.floor(e["y"])
        if e["n"] == "offshore-pump":
            for d in D.values():
                g = group.get((cx + d[0], cy + d[1]))
                if g:
                    touch[g]["PUMP"] += 1
        elif e["n"] == "pumpjack":
            for q, (a, b) in {0: (1, -2), 4: (2, -1), 8: (-1, 2), 12: (-2, 1)}.items():
                if e["d"] == q and group.get((cx + a, cy + b)):
                    touch[group[(cx + a, cy + b)]]["WELL"] += 1
        else:
            key = e["recipe"] if e["n"] == "chemical-plant" else e["n"]
            for a, b, name in PORTS.get(key, []):
                a, b = turn(a, b, e["d"])
                if e["n"] == "boiler":
                    a, b = (a, 0) if a else (0, b)
                g = group.get((cx + a, cy + b))
                if g:
                    touch[g]["%s:%s" % (key, name)] += 1
    size = Counter(group.values())
    return [(size[g], dict(c)) for g, c in touch.items()], [g for g in size if g not in touch]


def reach(feeds, start):
    seen, todo = set(start), list(start)
    while todo:
        for o in feeds[todo.pop()]:
            if o not in seen:
                seen.add(o); todo.append(o)
    return seen


def main(path):
    ents = load(path)
    belt, feeds, dead, bad, clash = check(ents)
    print("belts", len(belt), "clashes", len(clash), clash[:5])
    print("bad joints", len(bad))
    for b in bad[:20]:
        print("  ", b)
    # what every belt tile carries: drills and machines put their product on the tile in front of them
    carries = defaultdict(set)
    src = defaultdict(set)
    for e in ents:
        if e["n"] == "electric-mining-drill":
            dx, dy = D[e["d"]]
            src["ore:" + e["kind"]].add((math.floor(e["x"] + 2 * dx), math.floor(e["y"] + 2 * dy)))
    big = {}
    for e in ents:
        if e["n"] in ("electric-furnace", "assembling-machine-1", "assembling-machine-2", "chemical-plant", "lab"):
            for a in range(-1, 2):
                for b in range(-1, 2):
                    big[(math.floor(e["x"]) + a, math.floor(e["y"]) + b)] = e
    drains = []
    for e in ents:
        if "inserter" not in e["n"]:
            continue
        r = 2 if e["n"].startswith("long") else 1
        dx, dy = D[e["d"]]
        x, y = math.floor(e["x"]), math.floor(e["y"])
        p, q = (x + dx * r, y + dy * r), (x - dx * r, y - dy * r)
        if p in big and q in belt:
            src[big[p]["kind"] + ":" + str(big[p]["recipe"])].add(q)
        elif p in belt:
            drains.append((p, big.get(q, {}).get("kind", e["kind"]), big.get(q, {}).get("recipe")))
        elif p not in big and not any(True for _ in ()):
            pass
    for name, s in src.items():
        s = {t for t in s if t in belt}
        for t in reach(feeds, s):
            carries[t].add(name)
    starved = Counter()
    for t, kind, rec in drains:
        if not carries[t]:
            starved[(kind, rec)] += 1
    print("inserters over belts nothing reaches", sum(starved.values()))
    for k, v in starved.most_common(30):
        print("  ", v, k)
    # each product: how many distinct consumer kinds it reaches
    print("product -> consumers")
    seen = defaultdict(set)
    for t, kind, rec in drains:
        for c in carries[t]:
            seen[c].add(kind)
    for c in sorted(seen):
        print("  ", c, "->", ", ".join(sorted(seen[c])))
    systems, orphans = pipes(ents)
    pumps = [(e["x"], e["y"]) for e in ents if e["n"] == "offshore-pump"]
    tight = [(p, q) for i, p in enumerate(pumps) for q in pumps[:i] if max(abs(p[0] - q[0]), abs(p[1] - q[1])) < 2]
    print("pumps too close:", len(tight), tight[:2])
    print("pipe systems")
    for n, c in sorted(systems, key=lambda s: -s[0]):
        print("  ", n, "tiles", c)
    mixed = [c for _, c in systems if ("PUMP" in c and "WELL" in c) or ("WELL" in c and any(k.endswith((":gas", ":light")) for k in c))]
    print("   runs that touch nothing:", len(orphans), " mixed fluids:", len(mixed))
    dry = [c for _, c in systems if any(k.startswith(("sulfur:water", "boiler")) for k in c) and "PUMP" not in c and sum(c.values()) != c.get("boiler:water", 0)]
    return len(bad) + len(clash) + sum(starved.values()) + len(mixed) + len(dry) + len(tight)


if __name__ == "__main__":
    sys.exit(1 if main(sys.argv[1]) else 0)
