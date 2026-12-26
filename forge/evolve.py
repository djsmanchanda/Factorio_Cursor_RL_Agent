#!/usr/bin/env python3
# Path: forge/evolve.py | Purpose: Evolve the Forge policy (grid offset, build order, economics) on parallel full-speed worlds.
"""Steady-state evolution. A genome is a plain Forge configuration; its cost is the tick at which the goal is met,
or an extrapolation from the final research rate when the horizon ends first. Every evaluation is kept in archive.jsonl."""
import argparse, concurrent.futures as cf, copy, json, os, random, shutil, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import forge

KINDS = ["iron", "copper", "steel", "brick", "stone", "craft", "gear", "circuit", "advanced", "plastic", "refinery", "lab", "red", "green", "blue", "purple",
         "module", "stick", "pipe", "inserter", "furnace", "steam", "jack", "band"]
SCALARS = {  # name: (low, high, integer)
    "batch_seconds": (4, 40, False), "buffer_seconds": (15, 90, False), "window_units": (8, 60, True), "frame_cost": (5, 90, True),
    "robot_mw": (1.5, 7, False), "power_margin": (0.5, 1.0, False), "power_ceiling": (0.9, 1.4, False), "invest_rung": (0, 0.5, False),
    "invest_ticks": (60000, 260000, True), "power_radius": (80, 220, True), "band_halves": (0, 3, True), "steel_halves": (0, 3, True), "power_cells": (8, 40, True), "steam_blocks": (0, 2, True), "crude_per_jack": (12, 50, True),
    "growth_share": (0, 0.9, False), "grow_until": (100000, 450000, True), "hold_subs": (4, 24, True), "hold_ports": (4, 14, True), "mods_rung": (0.05, 0.6, False), "px": (0, 41, True), "py": (0, 46, True)}
BASE_ORDER = [["iron", 3], ["copper", 1], ["gear", 1], ["craft", 3], ["iron", 3], ["circuit", 1], ["copper", 1], ["iron", 2], ["steel", 3], ["brick", 1],
              ["coal", 1], ["copper", 2], ["steel", 1], ["oil", 1], ["plastic", 1], ["advanced", 1], ["iron", 2], ["plastic", 1], ["circuit", 2], ["copper", 2],
              ["craft", 4], ["gear", 1], ["advanced", 2], ["steel", 2], ["band", 1], ["steel", 2], ["iron", 2], ["stone", 1], ["band", 1], ["band", 1]]
FIXED = {"oil", "coal"}
ERROR_COST = 9.9e6


def decode(g, ticks):
    cfg = {k: v for k, v in g.items() if k != "order"}
    if cfg.get("band_halves") == 0:
        order = [o for o in g["order"] if o[0] != "band"]
    else:
        order = g["order"]
    total, out = {}, []
    for k, n in order:
        total[k] = total.get(k, 0) + n
        out.append([k, total[k]])
    cfg.update(order=out, max_ticks=ticks, report_every=6000)
    return cfg


def fresh(rng):
    g = {"order": copy.deepcopy(BASE_ORDER), "batch_seconds": 10, "buffer_seconds": 40, "window_units": 30, "frame_cost": 40, "robot_mw": 2.5, "power_margin": 0.85,
         "power_ceiling": 1.1, "invest_rung": round(rng.uniform(0, 0.3), 2), "invest_ticks": rng.randrange(80000, 200000), "hold_subs": 12, "hold_ports": 8, "power_cells": rng.choice([16, 24, 32]), "steam_blocks": rng.choice([0, 1]), "crude_per_jack": 25,
         "growth_share": round(rng.uniform(0, 0.6), 2), "grow_until": rng.randrange(150000, 400000), "power_radius": 200, "mods_rung": 0.25, "steel_halves": rng.choice([1, 2, 2, 3]), "band_halves": rng.choice([0, 0, 1, 2, 3]),
         "px": rng.randrange(42), "py": rng.randrange(47), "machine_late": rng.choice(["assembling-machine-1", "assembling-machine-2"]),
         "ladder": [0.08, 0.16, 0.25, 0.35, 0.5], "boost": {"iron": 1.2, "copper": 1.2, "circuit": 1.2, "advanced": 1.2, "gear": 1.5}}
    return g


def mutate(g, rng, heat=1.0):
    g = copy.deepcopy(g)
    for _ in range(1 + int(rng.expovariate(1 / (1.5 * heat)))):
        r = rng.random()
        o = g["order"]
        if r < 0.2:
            i = rng.randrange(len(o)); x = o.pop(i); o.insert(max(0, min(len(o), i + rng.randint(-6, 6))), x)
        elif r < 0.38:
            x = rng.choice(o)
            if x[0] not in FIXED and x[0] != "band":
                x[1] += rng.choice([-1, 1, 1, 2])
                if x[1] <= 0: o.remove(x)
        elif r < 0.5:
            k = rng.choice([k for k in KINDS if k != "band"]); o.insert(rng.randrange(3, len(o) + 1), [k, rng.randint(1, 3)])
        elif r < 0.55 and len(o) > 15:
            x = rng.choice(o)
            if x[0] not in FIXED | {"plastic", "band"}: o.remove(x)
        elif r < 0.8:
            k = rng.choice(list(SCALARS)); lo, hi, integer = SCALARS[k]
            g.setdefault(k, lo)
            if rng.random() < 0.25: v = rng.uniform(lo, hi)
            else: v = g[k] + rng.gauss(0, 0.12) * (hi - lo)
            v = max(lo, min(hi, v)); g[k] = round(v) if integer else round(v, 3)
        elif r < 0.9:
            k = rng.choice(["iron", "copper", "steel", "steel", "circuit", "advanced", "gear", "plastic", "refinery", "jack", "lab", "blue", "purple", "module", "stone", "brick", "coal", "furnace"])
            g["boost"][k] = round(max(0.3, min(3.0, g["boost"].get(k, 1) * rng.choice([0.7, 0.85, 1.15, 1.35]))), 2)
        elif r < 0.96:
            g["ladder"] = sorted(round(max(0.03, min(1.0, x * rng.uniform(0.75, 1.35))), 3) for x in g["ladder"])
        else:
            g["machine_late"] = rng.choice(["assembling-machine-1", "assembling-machine-2"])
    return g


def cross(a, b, rng):
    c = {k: copy.deepcopy((a if rng.random() < 0.5 else b).get(k, a[k])) for k in a if k not in ("px", "py")}
    c["px"], c["py"] = (a["px"], a["py"]) if rng.random() < 0.7 else (b["px"], b["py"])
    return c


def cost(r, ticks):
    """Ordered classes: finished (its tick) < progressing (projected finish, under 6M) < stalled (6-9M) < error."""
    reps = [x for x in r["rows"] if x["event"] == "report"]
    if r["code"] != 0 or len(reps) < 3:
        return ERROR_COST
    m = forge.milestones(r)
    if "mp4" in m:
        return m["mp4"]
    last, res = reps[-1], reps[-1]["research"][1]
    # the slower of a long and a short window: a burst from hoarded stock must not win
    rates = []
    for back in (90000, 180000):
        old = [x for x in reps if x["tick"] <= last["tick"] - back]
        if old:
            rates.append((res - old[-1]["research"][1]) / (last["tick"] - old[-1]["tick"]))
    rate = min(rates) if rates else 0
    if rate > 1e-7 and res > 0.01:
        return min(5.9e6, last["tick"] + (1 - res) / rate)
    n = sum(1 for k in ("steel", "plastic", "advanced", "red", "green", "blue", "purple") if k in m)
    return 9e6 - 4e5 * n - min(3.9e5, last["made"]["advanced-circuit"] * 100)


def survivors(pop, size, niche=5):
    """Best first, no duplicates, and at most `niche` of one site layout, so one local optimum cannot take over."""
    out, seen, count = [], set(), {}
    for x in sorted(pop, key=lambda y: y["cost"]):
        g = x["g"]
        key, site = (round(x["cost"]), json.dumps(g["order"])), (g["px"], g["py"], g["band_halves"])
        if key in seen or count.get(site, 0) >= niche: continue
        seen.add(key); count[site] = count.get(site, 0) + 1
        out.append(x)
        if len(out) == size: break
    return out


def evaluate(name, g, ticks, mod_dir, origin):
    r = forge.run(name, decode(g, ticks), mod_dir=mod_dir, timeout=1200, origin=origin)
    c = cost(r, ticks)
    reps = [x for x in r["rows"] if x["event"] == "report"]
    out = {"cost": c, "g": g, "code": r["code"], "wall": r["wall"], "miles": forge.milestones(r), "res": reps[-1]["research"] if reps else None, "err": r["error"][:300]}
    out["run"] = r.get("name", name)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run"); ap.add_argument("--workers", type=int, default=14); ap.add_argument("--ticks", type=int, default=450000)
    ap.add_argument("--minutes", type=float, default=30); ap.add_argument("--init", type=int, default=60); ap.add_argument("--pop", type=int, default=24)
    ap.add_argument("--phases", help="JSON list of [px, py] to start fresh genomes from"); ap.add_argument("--seed", type=int, default=1); ap.add_argument("--resume", nargs="*", default=[]); ap.add_argument("--heat", type=float, default=1.0)
    a = ap.parse_args()
    rng = random.Random(a.seed)
    root = forge.LAB / "evolve" / forge.validate_name(a.run)
    root.mkdir(parents=True)
    mod = root / "mod"
    origin = forge.provenance(forge.ROOT / "forge/mod")
    shutil.copytree(forge.ROOT / "forge/mod", mod)   # freeze the code under test
    pop, start, n, best = [], time.monotonic(), 0, 9e9
    failed = 0
    queue = []
    for f in a.resume:
        with open(f) as archive:
            rows = sorted((x for x in map(json.loads, archive) if x["cost"] != ERROR_COST), key=lambda x: x["cost"])
        queue += [x["g"] for x in rows[:a.pop]]
    phases = json.load(open(a.phases)) if a.phases else None
    for _ in range(a.init):
        g = fresh(rng)
        if phases:
            g["px"], g["py"] = rng.choice(phases)
            g["band_halves"] = rng.choice([0, 1, 2, 2, 3])
            g = mutate(g, rng, 1.5)
        queue.append(g)
    with open(root / "archive.jsonl", "a") as log, cf.ThreadPoolExecutor(a.workers) as ex:
        live = {}
        def spawn():
            nonlocal n
            if queue: g = queue.pop(0)
            elif len(pop) < 4: g = fresh(rng)
            else:
                def pick(): return min(rng.sample(pop, min(3, len(pop))), key=lambda x: x["cost"])["g"]
                g = cross(pick(), pick(), rng) if rng.random() < 0.3 else pick()
                g = mutate(g, rng, a.heat)
            n += 1
            name = f"ev-{a.run}-{n}"
            submitted = time.monotonic()
            live[ex.submit(evaluate, name, g, a.ticks, mod, origin)] = (name, g, submitted)
        for _ in range(a.workers): spawn()
        while live:
            done, _ = cf.wait(live, return_when=cf.FIRST_COMPLETED)
            for f in done:
                name, g, submitted = live.pop(f)
                try:
                    x = f.result()
                except Exception as err:
                    x = {"cost": ERROR_COST, "g": g, "code": "exception", "wall": round(time.monotonic() - submitted, 1),
                         "miles": {}, "res": None, "err": f"{type(err).__name__}: {err}"[:300]}
                x["name"] = name
                log.write(json.dumps(x) + "\n"); log.flush()
                if x["cost"] == ERROR_COST:
                    failed += 1
                    print(f"{name} failed: {x['code']} {x['err']}", flush=True)
                    continue
                pop = survivors(pop + [x], a.pop)
                if x["cost"] < best:
                    best = x["cost"]
                    (root / "best.json").write_text(json.dumps(x, indent=1))
                    print(f"{(time.monotonic() - start) / 60:6.1f} min  n={n:4d}  best {best / 1000:8.1f}k  res {x['res']}  band {x['g']['band_halves']} phase {x['g']['px']},{x['g']['py']}  {x['miles']}", flush=True)
            # Drain outstanding work after a failure without retrying a broken engine.
            while not failed and len(live) < a.workers and time.monotonic() - start < a.minutes * 60:
                spawn()
    if failed:
        sys.exit(f"{failed} of {n} evaluations failed")
    print("done", n, "evaluations")


if __name__ == "__main__":
    main()
