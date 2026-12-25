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
        hop = 7 if n == "fast-underground-belt" else 5
        n = n.replace("fast-underground", "underground")
        ents.append(dict(hop=hop, n=n, x=x, y=y, d=d, kind=kind, uid=uid, io=e[7] if len(e) > 7 else None, recipe=e[6] if len(e) > 6 else None))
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
            for k in range(1, e.get("hop", 5) + 1):
                o = belt.get((t[0] + dx * k, t[1] + dy * k))
                if o and o["n"] == "underground-belt" and o["d"] == e["d"] and o.get("hop", 5) == e.get("hop", 5):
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
PORTS = {"basic-oil-processing": [(1, 3, "crude"), (2, -3, "gas")],
         "ammoniacal-solution-separation": [(-1, -2, "sea"), (-1, 2, "ammonia"), (1, 2, "ammonia")],
         "lithium": [(-1, -2, "brine"), (1, -2, "ammonia")],
         "ice-platform": [(0, -2, "ammonia")],
         "fluoroketone": [(-2, 3, "fluorine"), (0, 3, "fluorine"), (2, 3, "ammonia"),
                          (-2, -3, "hot"), (0, -3, "hot"), (2, -3, "hot")],
         "fluoroketone-cooling": [(x, 3, "hot") for x in (-2, 0, 2)] + [(x, -3, "cold") for x in (-2, 0, 2)],
         "cryogenic-science-pack": [(x, 3, "cold") for x in (-2, 0, 2)] + [(x, -3, "hot") for x in (-2, 0, 2)],
         "ice-melting": [(-1, 2, "water"), (1, 2, "water")],
         "holmium-solution": [(-1, -2, "water"), (-1, 2, "solution"), (1, 2, "solution")],
         "holmium-plate": [(0, -2, "solution")],
         "electrolyte": [(-2.5, .5, "heavy"), (2.5, -.5, "solution"), (.5, 2.5, "electrolyte")],
         "superconductor": [(-2.5, .5, "light")], "supercapacitor": [(-2.5, .5, "electrolyte")],
         "electromagnetic-science-pack": [(-2.5, .5, "electrolyte"), (2.5, -.5, "solution")],
         "advanced-oil-processing": [(-1, 3, "water"), (1, 3, "crude"), (-2, -3, "heavy"), (0, -3, "light"), (2, -3, "gas")],
         "heavy-oil-cracking": [(-1, -2, "water"), (1, -2, "heavy"), (-1, 2, "light"), (1, 2, "light")],
         "light-oil-cracking": [(-1, -2, "water"), (1, -2, "light"), (-1, 2, "gas"), (1, 2, "gas")],
         "sulfur": [(-1, -2, "water"), (1, -2, "gas")], "plastic-bar": [(-1, -2, "gas"), (1, -2, "gas")],
         "boiler": [(-2, 0, "water"), (2, 0, "water")], "steam-engine": [(0, -3, "steam"), (0, 3, "steam")],
         # one fluid in, one out: the game fills the first input only
         "sulfuric-acid": [(-1, -2, "water"), (-1, 2, "acid"), (1, 2, "acid")], "battery": [(-1, -2, "acid")],
         "lubricant": [(-1, -2, "heavy"), (-1, 2, "lubricant"), (1, 2, "lubricant")],
         "solid-fuel-from-petroleum-gas": [(-1, -2, "gas")], "solid-fuel-from-light-oil": [(-1, -2, "light")], "solid-fuel-from-heavy-oil": [(-1, -2, "heavy")],
         "processing-unit": [(0, -2, "acid")], "electric-engine-unit": [(0, -2, "lubricant")], "rocket-fuel": [(0, -2, "light")], "concrete": [(0, -2, "water")]}
FLUIDS = ("water", "crude", "heavy", "light", "gas", "acid", "lubricant")


def turn(dx, dy, d):
    for _ in range((d or 0) // 4):
        dx, dy = -dy, dx
    return dx, dy


def doubled(ents):
    """Entities drawn twice on the same spot, e.g. a pipe net emitted once for every row that uses it."""
    # (first cells may stand where a mine comes later: that one waits until they are gone)
    n = Counter((e["n"], e["x"], e["y"]) for e in ents if e["kind"] not in ("boot", "cell"))
    return [k for k, q in n.items() if q > 1]


def pipes(ents):
    """Connected pipe systems, each with the machine ports, pumps and wells that touch it."""
    tile = {(math.floor(e["x"]), math.floor(e["y"])): e for e in ents if e["n"] in ("pipe", "pipe-to-ground")}
    near = defaultdict(set)
    # Opposite corners of a tank join the same system. A plant can feed a corner directly.
    for e in ents:
        if e["n"] == "storage-tank":
            dx, dy = turn(1, 1, e["d"])
            x, y = math.floor(e["x"]), math.floor(e["y"])
            a, b = (x - dx, y - dy), (x + dx, y + dy)
            tile[a] = tile[b] = e
            near[a].add(b); near[b].add(a)
    for (x, y), e in tile.items():
        sides = [e["d"]] if e["n"] == "pipe-to-ground" else D
        for d in sides:
            o = (x + D[d][0], y + D[d][1])
            q = tile.get(o)
            if q and (q["n"] != "pipe-to-ground" or q["d"] == (d + 8) % 16):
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
    # a pump hands on to the pipe before it whatever the pipe behind it brings
    for e in ents:
        if e["n"] == "pump":
            dx, dy = D[e["d"]]
            ends = [(math.floor(e["x"] + 1.5 * q * dx), math.floor(e["y"] + 1.5 * q * dy)) for q in (-1, 1)]
            if all(t in tile for t in ends):
                near[ends[0]].add(ends[1]); near[ends[1]].add(ends[0])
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
            a, b = turn(1, -2, e["d"])
            if group.get((cx + a, cy + b)):
                touch[group[(cx + a, cy + b)]]["WELL"] += 1
        else:
            key = e["recipe"] if e["n"] in ("chemical-plant", "assembling-machine-2", "oil-refinery", "electromagnetic-plant", "cryogenic-plant") else e["n"]
            for a, b, name in PORTS.get(key, []):
                a, b = turn(a, b, e["d"])
                if e["n"] == "boiler":
                    a, b = (a, 0) if a else (0, b)
                pos = math.floor(e["x"] + a), math.floor(e["y"] + b)
                g, q = group.get(pos), tile.get(pos)
                # (an underground pipe joins only what it faces)
                into = (-1 if a > 0 else 1, 0) if abs(a) > abs(b) else (0, -1 if b > 0 else 1)
                if g and (q["n"] != "pipe-to-ground" or D[q["d"]] == into):
                    touch[g]["%s:%s" % (key, name)] += 1
    size = Counter(group.values())
    return [(size[g], dict(c)) for g, c in touch.items()], [g for g in size if g not in touch]


SIZE = {"electric-mining-drill": (3, 3), "electric-furnace": (3, 3), "assembling-machine-1": (3, 3), "assembling-machine-2": (3, 3), "assembling-machine-3": (3, 3),
        "lab": (3, 3), "chemical-plant": (3, 3), "oil-refinery": (5, 5), "pumpjack": (3, 3), "roboport": (4, 4), "steam-engine": (3, 5), "inserter": (1, 1),
        "long-handed-inserter": (1, 1), "fast-inserter": (1, 1), "pump": (1, 2), "rocket-silo": (9, 9), "cargo-landing-pad": (8, 8)}
SIZE.update({"cryogenic-plant": (5, 5), "recycler": (2, 4), "electromagnetic-plant": (4, 4), "lightning-rod": (1, 1), "accumulator": (2, 2)})
SUPPLY = {"small-electric-pole": 2.5, "medium-electric-pole": 3.5, "big-electric-pole": 2, "substation": 9}


def fresh(ents):
    """A new game: nothing stands yet, and the grid grows from the mall's first pole."""
    return any(e["n"] in ("small-electric-pole", "lightning-rod", "cryogenic-plant") for e in ents)


def unpowered(ents):
    """Electric machines no planned pole reaches. The start kit's own substations at (-10..8, -8..10) count too."""
    grid, new = defaultdict(list), fresh(ents)
    for e in ents + [dict(n="substation", x=x, y=y) for x in (-10, 8) for y in (-8, 10) if not new]:
        if e["n"] in SUPPLY:
            grid[(int(e["x"] // 16), int(e["y"] // 16))].append((e["x"], e["y"], SUPPLY[e["n"]]))
    out = []
    for e in ents:
        if e["n"] not in SIZE:
            continue
        w, h = SIZE[e["n"]]
        if e["d"] in (4, 12):
            w, h = h, w
        cx, cy = int(e["x"] // 16), int(e["y"] // 16)
        if not any(abs(p[0] - e["x"]) < p[2] + w / 2 - 0.01 and abs(p[1] - e["y"]) < p[2] + h / 2 - 0.01
                   for a in (-1, 0, 1) for b in (-1, 0, 1) for p in grid[(cx + a, cy + b)]):
            out.append((e["n"], e["x"], e["y"], e["kind"]))
    return out


WIRE = {"small-electric-pole": 7.5, "medium-electric-pole": 9, "big-electric-pole": 32, "substation": 18}


def loose(ents):
    """Poles that cannot be wired to the start kit's grid through the planned ones. Wire reach is the shorter of the two poles'."""
    poles = [(e["x"], e["y"], WIRE[e["n"]], e["kind"]) for e in ents if e["n"] in WIRE and e["kind"] != "boot"]
    if poles and any(e["n"] in ("lightning-rod", "cryogenic-plant") for e in ents):
        # A colony grows from the first pole beside its own pad.
        poles[0] = poles[0][:3] + ("start",)
    elif fresh(ents):
        poles = [p[:3] + ("start",) if p[3] == "mall-pole" else p for p in poles]
    else:
        poles += [(x, y, 18, "start") for x in (-10, 8) for y in (-8, 10)]
    grid = defaultdict(list)
    for i, p in enumerate(poles):
        grid[(int(p[0] // 32), int(p[1] // 32))].append(i)
    todo = [i for i, p in enumerate(poles) if p[3] == "start"]
    seen = set(todo)
    while todo:
        x, y, r, _ = poles[todo.pop()]
        for a in (-1, 0, 1):
            for b in (-1, 0, 1):
                for j in grid[(int(x // 32) + a, int(y // 32) + b)]:
                    if j not in seen and math.hypot(poles[j][0] - x, poles[j][1] - y) <= min(r, poles[j][2]) + 0.01:
                        seen.add(j); todo.append(j)
    return [p for i, p in enumerate(poles) if i not in seen]


def turns(ents, belt):
    """Bends in belt runs drawn by the router, per hundred belts: jagged runs show up here."""
    n = t = 0
    for (x, y), e in belt.items():
        if e["n"] != "transport-belt" or not e["kind"].endswith("-belt"):
            continue
        n += 1
        dx, dy = D[e["d"]]
        q = belt.get((x + dx, y + dy))
        if q and q["d"] != e["d"]:
            t += 1
    return round(100 * t / max(n, 1), 2)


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
        elif e["n"] == "recycler":
            dx, dy = turn(-.35, -2.3, e["d"])
            src[e["kind"]].add((math.floor(e["x"] + dx), math.floor(e["y"] + dy)))
    big = {}
    for e in ents:
        if e["n"] in ("electric-furnace", "assembling-machine-1", "assembling-machine-2", "chemical-plant", "lab"):
            for a in range(-1, 2):
                for b in range(-1, 2):
                    big[(math.floor(e["x"]) + a, math.floor(e["y"]) + b)] = e
        elif e["n"] in ("cargo-landing-pad", "rocket-silo"):
            r = 4
            for a in range(-r, r + (e["n"] == "rocket-silo")):
                for b in range(-r, r + (e["n"] == "rocket-silo")):
                    big[(math.floor(e["x"]) + a, math.floor(e["y"]) + b)] = e
        elif e["n"] in ("steel-chest", "passive-provider-chest"):
            big[(math.floor(e["x"]), math.floor(e["y"]))] = e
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
    # coal on an ore belt and the like: a furnace column or steam block may only see what its own mine digs
    spill = [(c, k) for c, ks in seen.items() for k in ks if c.startswith("ore:") and c not in ("ore:boot", "ore:cell")
             and (k.endswith("-smelt") and c not in ("ore:" + k[:-5] + "mine", "ore:steam-mine") or k == "steam" and c != "ore:steam-mine")]
    print("wrong ore:", len(spill), spill[:4])
    systems, orphans = pipes(ents)
    pumps = [(e["x"], e["y"]) for e in ents if e["n"] == "offshore-pump"]
    tight = [(p, q) for i, p in enumerate(pumps) for q in pumps[:i] if max(abs(p[0] - q[0]), abs(p[1] - q[1])) < 2]
    print("pumps too close:", len(tight), tight[:2])
    twice = doubled(ents)
    print("wrong doubles:", len(twice), twice[:3])
    dark = unpowered(ents)
    print("machines no pole reaches:", len(dark), Counter((d[0], d[3]) for d in dark).most_common(4))
    off = loose(ents)
    print("wrong poles off the grid:", len(off), off[:4])
    print("bends per 100 belts:", turns(ents, belt))
    print("pipe systems")
    for n, c in sorted(systems, key=lambda s: -s[0]):
        print("  ", n, "tiles", c)
    # The fluid a pump supplies depends on the surface. Aquilo has two kinds
    # of vent. Their actual contents are also checked in the colony test.
    polar = any(e["n"] == "cryogenic-plant" for e in ents)
    shore = "heavy" if any(e["n"] == "lightning-rod" for e in ents) else "water"
    def holds(c):
        regular = {k.split(":")[1] for k in c if ":" in k}
        if "PUMP" in c:
            regular.add("sea" if polar else shore)
        if "WELL" in c:
            if polar:
                if not regular & {"fluorine", "brine"}:
                    regular.add("vent")
            else:
                regular.add("crude")
        return regular
    mixed = [c for _, c in systems if len(holds(c)) > 1]
    if polar:
        for fluid in ("brine", "fluorine", "sea", "ammonia", "hot", "cold"):
            runs = [c for _, c in systems if fluid in holds(c)]
            if len(runs) != 1 or len(runs[0]) < 2:
                mixed.append({"broken": fluid})
    lone = [c for _, c in systems if holds(c) & {"acid", "lubricant", "gas"} and len(c) == 1 and not any("oil-processing" in k for k in c)]
    print("   runs that touch nothing:", len(orphans), " mixed fluids:", len(mixed), mixed[:3], "fluids without a source or a use:", lone)
    dry = [c for _, c in systems if any(k.startswith(("sulfur:water", "boiler")) for k in c) and "PUMP" not in c and sum(c.values()) != c.get("boiler:water", 0)]
    return len(bad) + len(clash) + sum(starved.values()) + len(off) + len(spill) + len(twice) + len(mixed) + len(lone) + len(dry) + len(tight) + len(dark)


if __name__ == "__main__":
    sys.exit(1 if main(sys.argv[1]) else 0)
