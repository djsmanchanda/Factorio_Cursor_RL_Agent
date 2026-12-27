# Path: tests/test_forge_maps.py | Purpose: Check cold-map admission and seed selection through managed runs.
from tests.support.forge_ops import ops


def test_map_creation_uses_a_slot_and_retries_without_reusing_partial_map(ops):
    m = ops.manager
    m.control.target = 3
    for name in ("failed", "first", "second"):
        ops.add(name, cfg={"map": "rich-1"})
    m.step()
    m.step()
    assert len(ops.calls) == 1 and "--create" in ops.calls[0][1]
    m.active[0].p.returncode = 1
    m.step()
    assert not (ops.lab / "runs/failed/generate").exists()
    assert len(ops.calls) == 2 and not (ops.lab / "maps/rich-1.zip").exists()
    (m.active[0].d / "generate/map.zip").write_bytes(b"complete")
    m.active[0].p.returncode = 0
    m.step()
    assert [g.d.name for g in m.active] == ["first", "second"]
    assert all((g.d / "start.zip").read_bytes() == b"complete" for g in m.active)
    assert all("--test-save" in args for _, args in ops.calls[2:])


def test_scout_stages_and_pinned_map(ops, monkeypatch):
    import json
    import sys
    import pytest

    client = sys.modules["forge"]
    monkeypatch.syspath_prepend(str(client.ROOT / "forge"))
    import seed_selection as scout

    digest = client.mod_digest(client.ROOT / "forge/belt")
    calls = []

    def probe(name, cfg, **kwargs):
        stage, seed = cfg["scout"], cfg["map"]
        calls.append((stage, seed))
        i = int(seed.split("-")[1])
        d = client.LAB / "runs" / name
        out = d / "script-output"
        out.mkdir(parents=True)
        result = dict(name=name, dir=str(d), state="done", origin=dict(mod_sha256=digest), ticket=name,
                      save_sha256=seed, tick=cfg["max_ticks"])
        if stage == "terrain":
            row = dict(event=stage, trees=100-i, spawn=10, cluster=30, drills=12, expansion=300,
                       oil=75, oil_amount=100, water=12, cliffs=4, wet=100, wood=i != 6)
        elif stage == "plan":
            assert cfg["dump"] == 2 and cfg["max_ticks"] == 1
            row = dict(event="scout", trees=i, rate=1, fail=0, campus=i != 5, worlds={})
            (out / "plan.json").write_text(json.dumps({"ents": [["transport-belt", 1.5, 2.5, 4, "line", 1]]}))
        else:
            assert cfg["max_ticks"] == 500
            row = dict(event="robots", name="crew", tick=400-i)
            if i == 4:
                result["state"] = "failed"
        (out / "forge.jsonl").write_text(json.dumps(row) + "\n")
        (d / "job.json").write_text(json.dumps(dict(cfg=cfg, origin=result["origin"], ticket=name)))
        (d / "result.json").write_text(json.dumps(result))
        return result

    monkeypatch.setattr(client, "run", probe)
    maps = ["rich-0..6", "rich-1"]
    assert scout.choose(client, "start", maps, {}, mode="single", plans=4, plays=3, trial_ticks=500) == "rich-3"
    assert [s for stage, s in calls if stage == "plan"] == ["rich-5", "rich-4", "rich-3", "rich-2"]
    assert [s for stage, s in calls if stage == "play"] == ["rich-2", "rich-3", "rich-4"]
    assert scout.choose(client, "start", maps, {}, mode="single", plans=4, plays=3, trial_ticks=500) == "rich-3"
    assert len(calls) == 14
    with pytest.raises(ValueError):
        scout.choose(client, "pinned", maps, {"map": "rich-4"})
    with pytest.raises(ValueError):
        scout.choose(client, "start", ["rich-1"], {})


def test_seed_plan_distances_and_progress(monkeypatch):
    from tests.support.forge_ops import ROOT
    monkeypatch.syspath_prepend(str(ROOT / "forge"))
    import seed_selection as scout

    e = [dict(n="underground-belt", d=4, x=x, y=0, io=io, hop=5, kind="run")
         for x, io in ((0, "input"), (5, "output"))]
    e += [dict(n="pipe-to-ground", x=x, y=1, d=d) for x, d in ((0, 12), (10, 4))]
    bill = scout.materials(e)
    assert (bill["belt_tiles"], bill["pipe_tiles"]) == (6, 11)
    assert scout.progress([dict(event="trip", step="lands", tick=t) for t in (10, 20)], 15) == {"landing": 10}
    assert scout.planet_cost({"gleba": {"plots": 300, "stone": 40}}) < scout.planet_cost(
        {"gleba": {"plots": 12, "stone": 512}})


def test_seed_ore_capacity(monkeypatch):
    from tests.support.forge_ops import ROOT, run_lua
    run_lua("forge_scout.lua")
    monkeypatch.syspath_prepend(str(ROOT / "forge"))
    import seed_selection as scout

    patches = {ore: dict(sites=n, amount=n*5000) for ore, n in
               [("iron", 80), ("copper", 48), ("coal", 16), ("stone", 20)]}
    baseline = scout.patch_cost(patches)
    for ore, patch in patches.items():
        for key in ("sites", "amount"):
            assert scout.patch_cost({**patches, ore: {**patch, key: 2}}) > baseline
    row = dict(scout.materials([]), worlds={}, trees=0)
    assert scout.plan_cost(dict(row, belts=10, items=10, belt_tiles=10)) < scout.plan_cost(
        dict(row, missing_drills=1))
