#!/usr/bin/env python3
# Path: forge/minkit.py | Purpose: Find the smallest starting chest a Forge factory still grows from, by cohorts of worlds run in rounds.
"""minkit.py NAME [--host miniship] [--workers 14] [--late 1.5] [--goal rolling] [--start KIT.json] [--cfg JSON]

A kit passes when the goal is reached within `late` times the full kit's time, in every layout of LAYOUTS (design rates give different
factories on the same map). The goal `rolling` is the moment advanced circuits reach the mall: from then on it makes every part itself. Rounds: every item alone at zero, a quarter and a half; then all of those cuts at once, eased until they
pass; then single cuts again until none passes. Each round is one cohort; the trail lands in <lab>/cohorts/NAME.trail.json."""
import argparse, json, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "forge"))
from cohort import LAB

FULL = {"inserter": 30, "medium-electric-pole": 75, "big-electric-pole": 18, "substation": 50, "passive-provider-chest": 14, "requester-chest": 10,
        "roboport": 30, "electric-mining-drill": 5, "electric-furnace": 50, "assembling-machine-1": 6}
# rough cost of one piece in advanced circuits and plates: scarce parts are cut first
COST = {"roboport": 45, "electric-furnace": 5, "substation": 5, "requester-chest": 1.5, "passive-provider-chest": 1.5, "electric-mining-drill": 0.5,
        "assembling-machine-1": 0.4, "big-electric-pole": 0.4, "medium-electric-pole": 0.1, "inserter": 0.1}
LAYOUTS = [{"rate": 0.7}, {"rate": 0.6}, {"rate": 0.65}]


class Search:
    def __init__(self, a):
        self.a, self.n, self.trail, self.known = a, 0, [], {}
        self.limit = {}
        self.floor = {}          # item -> largest amount that failed: with even less of everything else it fails again

    def run(self, worlds):
        """worlds: list of (kit, layout). Returns the tick the goal was reached, or None, for each."""
        key = lambda w: json.dumps([w[0], w[1]], sort_keys=True)
        new = [w for i, w in enumerate(worlds) if key(w) not in self.known and key(w) not in map(key, worlds[:i])]
        if new:
            self.n += 1
            name = f"{self.a.name}-{self.n:02d}"
            ticks = int(max(self.limit.values())) if self.limit else 420000
            arms = {f"w{i:02d}": {"start": "base", "kit": k, **l, "stop_at": self.a.goal, "upgrade": False, **self.a.cfg, "max_ticks": int(self.limit.get(json.dumps(l), 420000))} for i, (k, l) in enumerate(new)}
            with tempfile.NamedTemporaryFile("w", suffix=".json") as f:
                json.dump(arms, f)
                f.flush()
                cmd = [sys.executable, str(ROOT / "forge/cohort.py"), name, f.name, "--ticks", str(ticks), "--workers", str(self.a.workers)]
                subprocess.run(cmd + (["--host", self.a.host] if self.a.host else []), check=True, stdout=subprocess.DEVNULL)
            out = json.loads((LAB / "cohorts" / f"{name}.json").read_text())
            for i, w in enumerate(new):
                self.known[key(w)] = out.get(f"{name}-w{i:02d}", {}).get("milestones", {}).get(self.a.goal)
        return [self.known[key(w)] for w in worlds]

    def passes(self, kits, layouts):
        """Kits that reach the goal in time in every one of the layouts."""
        t = self.run([(k, l) for k in kits for l in layouts])
        rows = [t[i * len(layouts):(i + 1) * len(layouts)] for i in range(len(kits))]
        return [all(x and x <= self.limit[json.dumps(l)] for x, l in zip(r, layouts)) for r in rows], rows

    def note(self, what, kit, times=None):
        self.trail.append({"round": self.n, "what": what, "kit": kit, "cost": round(cost(kit), 1), "times": times})
        (LAB / "cohorts").mkdir(exist_ok=True)
        (LAB / "cohorts" / f"{self.a.name}.trail.json").write_text(json.dumps({"limit": self.limit, "trail": self.trail}, indent=1))
        print(f"[{self.n:02d}] {what}: cost {cost(kit):.0f}  {kit}  {times or ''}", flush=True)


def cost(k):
    return sum(COST[i] * q for i, q in k.items())


def search(a):
    s = Search(a)
    first = LAYOUTS[:1]
    base = s.run([(FULL, l) for l in LAYOUTS])
    if not all(base):
        sys.exit(f"the full kit itself does not reach {a.goal}: {base}")
    s.limit = {json.dumps(l): t * a.late for l, t in zip(LAYOUTS, base)}
    s.note("full kit", FULL, base)
    if a.start:
        kit = json.loads(Path(a.start).read_text())
        # a start that fails somewhere grows by a tenth of everything until it holds in every layout
        while True:
            ok, rows = s.passes([kit], LAYOUTS)
            s.note("start", kit, rows[0])
            if ok[0]:
                break
            grown = {i: q + max(1, round(q * 0.1)) if q else 0 for i, q in kit.items()}
            if grown == kit:
                sys.exit(f"starting kit failed to reach {a.goal} in time and cannot grow")
            kit = grown
        shrink(s, kit)
        return
    # every item alone
    trials = [(i, q) for i, n in FULL.items() for q in sorted({0, n // 4, n // 2})]
    ok, rows = s.passes([{**FULL, i: q} for i, q in trials], first)
    low = {}
    for (i, q), good in zip(trials, ok):
        if good:
            low[i] = min(q, low.get(i, FULL[i]))
    target = {i: low.get(i, n) for i, n in FULL.items()}
    s.note("each item alone goes down to", target)
    # all cuts together, eased towards the full kit until they pass
    steps = [0, .1, .2, .3, .4, .5, .65, .8]
    kits = [{i: round(target[i] + f * (FULL[i] - target[i])) for i in FULL} for f in steps]
    ok, rows = s.passes(kits, LAYOUTS)
    kit = next((k for k, good in zip(kits, ok) if good), FULL)
    s.note("all cuts at once", kit, next((r for r, good in zip(rows, ok) if good), base))
    shrink(s, kit)


def shrink(s, kit):
    """Single cuts until none passes any more."""
    while True:
        cuts = [(i, q) for i, n in kit.items() if n for q in sorted({n // 2, n * 3 // 4, n - 1}) if q > s.floor.get(i, -1)]
        ok, rows = s.passes([{**kit, i: q} for i, q in cuts], LAYOUTS)
        for (i, q), good in zip(cuts, ok):
            if not good:
                s.floor[i] = max(q, s.floor.get(i, -1))
        best = {}
        for (i, q), good in zip(cuts, ok):
            if good:
                best[i] = min(q, best.get(i, kit[i])) if q > s.floor.get(i, -1) else best.get(i, kit[i])
        best = {i: q for i, q in best.items() if q < kit[i]}
        if not best:
            break
        # the passing cuts together, or as many of the dearest as still pass
        order = sorted(best, key=lambda i: -COST[i] * (kit[i] - best[i]))
        kits = [{**kit, **{i: best[i] for i in order[:n]}} for n in range(len(order), 0, -1)] + [{**kit, i: best[i]} for i in order]
        ok, rows = s.passes(kits, LAYOUTS)
        good = [(cost(k), k, r) for k, g, r in zip(kits, ok, rows) if g]
        if not good:
            break
        _, kit, r = min(good, key=lambda g: g[0])
        s.note("cut", kit, r)
    s.note("smallest", kit, s.passes([kit], LAYOUTS)[1][0])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("name"); ap.add_argument("--host", default=""); ap.add_argument("--workers", type=int, default=14)
    ap.add_argument("--late", type=float, default=1.5); ap.add_argument("--goal", default="rolling"); ap.add_argument("--start")
    ap.add_argument("--cfg", type=json.loads, default={})
    search(ap.parse_args())
