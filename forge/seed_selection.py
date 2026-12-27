# Path: forge/seed_selection.py | Purpose: Rank fresh starts using terrain, checked drawings and measured progression.
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import math
import re
import subprocess
import sys

import check_plan


def candidates(values):
    seeds = {}
    for value in values:
        match = re.fullmatch(r"(plain|rich)-(\d+)(?:\.\.(\d+))?", value, re.ASCII)
        if not match:
            raise ValueError(f"invalid seed or seed range: {value}")
        kind, start, end = match.groups()
        lo, hi = int(start), int(end or start)
        if not 0 <= lo <= hi <= 2**32 - 1:
            raise ValueError(f"invalid seed range: {value}")
        if hi - lo >= 10000:
            raise ValueError("split ranges larger than 10,000 seeds into batches")
        for number in range(lo, hi + 1):
            seeds[f"{kind}-{number}"] = None
    if not seeds:
        raise ValueError("no candidates")
    return list(seeds)


def patch_cost(patches):
    # Soft opening targets. A wide but thin deposit and a dense sliver both
    # run short. A surplus on one resource cannot pay for a missing one.
    deficits = []
    for ore, target in (("iron", 80), ("copper", 48), ("coal", 16), ("stone", 20)):
        p = patches[ore]
        space = target / (target + p["sites"])
        stock = target / (target + p["amount"] / 5000)
        deficits.append((space + stock) / 2)
    return 100 * (sum(deficits) + max(deficits))


def terrain_cost(t):
    # Soft distances. A small survey may miss a usable patch beyond its edge.
    return (t["spawn"] + t["cluster"] + t["water"] + t["oil"] / 2
            + t["trees"] / 10 + t["cliffs"] * 2 + t["wet"] / 100
            + (patch_cost(t["patches"]) if "patches" in t else -min(40, t["drills"]) * 2)
            - min(40, t["expansion"] / 50)
            - min(30, t["oil_amount"] / 100000))


def planet_cost(worlds):
    if not worlds:
        return 0
    total = 0
    for facts in worlds.values():
        distances = [v for k, v in facts.items() if k not in ("plots", "scrap_tiles")]
        total += sum(distances) / len(distances) + 128 / (1 + facts["plots"] / 50)
        total -= min(50, facts.get("scrap_tiles", 0) / 50)
    return total / max(1, len(worlds))


def materials(ents):
    counts = Counter(e["n"] for e in ents)
    belts, feeds, *_ = check_plan.check(ents)
    underground = sum(abs(x-a) + abs(y-b) - 1 for (x, y), targets in feeds.items()
                      if belts[x, y]["n"] == "underground-belt" and belts[x, y]["io"] == "input"
                      for a, b in targets)
    pipes = {(math.floor(e["x"]), math.floor(e["y"])): e["d"]
             for e in ents if e["n"] == "pipe-to-ground"}
    buried = 0
    for (x, y), direction in pipes.items():
        if direction not in (0, 12):
            continue
        dx, dy = check_plan.D[direction]
        for step in range(1, 11):
            other = pipes.get((x - dx*step, y - dy*step))
            if other is not None and other % 8 == direction % 8:
                if other != direction:
                    buried += step - 1
                break
    # Approximate a builder visiting units in drawing order with ten-tile reach.
    x = y = travel = 0
    for e in ents:
        dx, dy = e["x"] - x, e["y"] - y
        d = math.hypot(dx, dy)
        if d > 10:
            travel += d - 10
            x += dx * (1 - 10/d)
            y += dy * (1 - 10/d)
    return dict(belt_tiles=len(belts) + underground, pipe_tiles=counts["pipe"] + len(pipes) + buried,
                belts=counts["transport-belt"], underground=counts["underground-belt"],
                fast_ends=sum(e["n"] == "underground-belt" and e["hop"] == 7 for e in ents),
                splitters=counts["splitter"], poles=sum(counts[n] for n in check_plan.WIRE),
                engines=counts["steam-engine"], labs=counts["lab"], items=len(ents), travel=round(travel))


def plan_cost(row):
    # Extra crafting effort for specialised parts, in addition to placement count.
    return (row["items"] + 5*row["trees"] + row["travel"]/4 + row["belt_tiles"]/4
            + row["pipe_tiles"]/4 + 5*row["underground"] + 12*row["fast_ends"]
            + 5*row["splitters"] + 2*row["poles"] + 10*planet_cost(row["worlds"])
            + 100*row.get("missing_drills", 0) + 50*row.get("campus_missing_drills", 0))


GOALS = ("landing", "ride", "space", "launch", "robots", "blue", "green", "red", "electricity")


def progress(rows, horizon):
    times = {}
    for r in rows:
        if r["tick"] > horizon:
            continue
        event = r["event"]
        key = None
        if event == "milestone":
            key = r["name"]
        elif event == "robots" and r.get("name") == "crew":
            key = "robots"
        elif event == "trip":
            key = {"rides up": "ride", "lands": "landing"}.get(r["step"])
        if key in GOALS:
            times.setdefault(key, r["tick"])
    return times


def choose(client, name, maps, cfg, *, plans=50, plays=10, trial_ticks=1800000, **kwargs):
    if "map" in cfg or cfg.get("start", "scratch") != "scratch" or cfg.get("bench") or cfg.get("scout"):
        raise ValueError("--maps needs an unpinned fresh scratch start")
    if min(plans, plays, trial_ticks) <= 0:
        raise ValueError("positive plan, play and tick limits required")
    seeds = candidates(maps)
    client.validate_name(name)
    client.validate_name(f"{name}-terrain-{len(seeds)-1}")
    report = client.LAB / "scouts" / (name + ".jsonl")
    report.parent.mkdir(parents=True, exist_ok=True)
    mod = client.ROOT / "forge/belt"
    digest = client.mod_digest(mod)
    # Resume an interrupted screen from exact tickets, including failures.
    # Never let run() silently pick a suffixed name and mix different settings.
    settings = dict(mod_sha256=digest, plans=plans, plays=plays, trial_ticks=trial_ticks, config=cfg, maps=seeds)
    if report.exists():
        with report.open() as previous:
            if json.loads(previous.readline()) != settings:
                raise ValueError(f"selection settings changed, use a new name: {report}")
    else:
        with report.open("x") as first:
            print(json.dumps(settings, sort_keys=True), file=first)
    with report.open("a") as log:
        def record(**data):
            print(json.dumps(data, sort_keys=True), file=log, flush=True)

        saves = {}
        width = min(len(seeds), client.workers(kwargs.get("mode", "many")))

        def stage(stage_name, pool, ticks):
            def submit(i):
                seed = pool[i]
                if client.mod_digest(mod) != digest:
                    raise RuntimeError("belt mod changed during selection")
                options = dict(cfg, map=seed, scout=stage_name, max_ticks=ticks, stop_at="none")
                if stage_name == "plan":
                    options["dump"] = 2
                run_name = f"{name}-{stage_name}-{i}"
                previous = client.LAB / "runs" / run_name
                if previous.exists():
                    job = json.loads((previous / "job.json").read_text())
                    if job["cfg"] != options or job["origin"]["mod_sha256"] != digest:
                        raise ValueError(f"unrelated run already exists: {previous}")
                    result = client.wait(previous, load_rows=False)
                else:
                    result = client.run(run_name, options, mod_dir=mod, load_rows=False, **kwargs)
                return seed, result

            # Bound outstanding tickets even when screening thousands of seeds.
            # Consume in input order to keep ties independent of completion order.
            with ThreadPoolExecutor(width) as executor:
                for start in range(0, len(pool), width):
                    for seed, result in executor.map(submit, range(start, min(start + width, len(pool)))):
                        meta = dict(stage=stage_name, map=seed, run=result["name"], state=result["state"])
                        if result["origin"]["mod_sha256"] != digest:
                            raise RuntimeError("mixed mod versions")
                        if result["state"] != "done":
                            record(**meta)
                            continue
                        sha = result["save_sha256"]
                        if saves.setdefault(seed, sha) != sha:
                            raise RuntimeError(f"starting save changed for {seed}")
                        if stage_name == "play" and (result.get("tick") or 0) < ticks:
                            record(**meta, rejected="incomplete game")
                            continue
                        directory = Path(result["dir"])
                        yield seed, meta, directory, client.iter_rows(directory)

        ground = {}
        for seed, meta, _, rows in stage("terrain", seeds, 1):
            t = next((r for r in rows if r["event"] == "terrain"), None)
            if t and t["wood"]:
                ground[seed] = terrain_cost(t)
            record(**meta, terrain=t, cost=ground.get(seed))
        finalists = {}
        for seed, meta, directory, rows in stage("plan", sorted(ground, key=ground.get)[:plans], 1):
            row = next((r for r in rows if r["event"] == "scout"), None)
            path = directory / "script-output/plan.json"
            if not row or row["fail"] or not row["campus"] or not path.is_file():
                record(**meta, drawing=row, rejected="incomplete drawing")
                continue
            with (directory / "check-plan.txt").open("w") as out:
                check = subprocess.run([sys.executable, check_plan.__file__, str(path)], stdout=out, stderr=out)
            if check.returncode:
                record(**meta, rejected="plan check failed")
                continue
            row.update(materials(check_plan.load(path)))
            cost = plan_cost(row)
            finalists[seed] = (-row["rate"], cost, ground[seed])
            record(**meta, drawing=row, cost=cost)
        ranking = {}
        for seed, meta, _, rows in stage("play", sorted(finalists, key=finalists.get)[:plays], trial_ticks):
            times = progress(rows, trial_ticks)
            record(**meta, milestones=times)
            if times:
                ranking[seed] = tuple(times.get(k, trial_ticks+1) for k in GOALS) + finalists[seed]
        if client.mod_digest(mod) != digest:
            raise RuntimeError("belt mod changed during selection")
        if not ranking:
            raise RuntimeError(f"no candidate reached a measured milestone, see {report}")
        ordered = sorted(ranking, key=ranking.get)
        record(ranking=ordered)
        print("Seed ranking", ordered, "report", report)
        return ordered[0]
