# Path: tests/support/science_factory.py | Purpose: Attach real mines and chemistry to a science blueprint on disposable terrain.
from collections import Counter
import json
import math
import os
from pathlib import Path
import subprocess

from orchestrator import science_feedstocks as sources
from orchestrator.science_bus import _belt, _pole
from planners.plan_validation import actions, entity_footprint_tiles, validate_build_plan
from planners.research_labs import PACK_LANES
from tools.plan_science_bus import blueprint_string


def native_science(tmp_path, script, design, ticks):
    """Use a private mod directory, write directory and generated save. No ports or player saves."""
    package = tmp_path / "mods" / "science_fixture_1.0.0"
    package.mkdir(parents=True)
    config = tmp_path / "config.ini"
    data = os.environ.get("FACTORIO_READ_DATA", "__PATH__system-read-data__")
    config.write_text(f"[path]\nread-data={data}\nwrite-data={tmp_path}\n[other]\nupdate-runner-threads-count=1\n")
    (package / "info.json").write_text(json.dumps(dict(name="science_fixture", title="Science fixture",
        author="test", version="1.0.0", factorio_version="2.1", dependencies=["space-age"])))
    mods = ("base", "space-age", "quality", "elevated-rails", "science_fixture")
    (package.parent / "mod-list.json").write_text(json.dumps({"mods": [dict(name=m, enabled=True) for m in mods]}))
    (package / "control.lua").write_text(f"local design=helpers.json_to_table([=[{json.dumps(design)}]=])\n" +
                                        script.read_text())
    base = ["factorio", "--config", str(config), "--mod-directory", str(package.parent)]
    save = str(tmp_path / "fixture.zip")
    for args in (["--create", save, "--map-gen-seed", "9"], ["--benchmark", save, "--benchmark-ticks", str(ticks)]):
        run = subprocess.run(base + args, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=240)
        (tmp_path / (args[0][2:] + ".log")).write_text(run.stdout)
        assert run.returncode == 0, run.stdout[-3000:]
    return run.stdout


def physical_factory(bus):
    parts = []
    resources = []
    for index, item in enumerate(("copper-ore", "iron-ore", "stone")):
        end, entry = map(math.floor, bus.inlets[item])
        count = math.ceil(bus.demand[item] / .5)
        y = -12 - 10 * index
        parts.extend(_belt(x, y, "west") for x in range(end + 1, 3 * count))
        parts.extend(_belt(end, t, "south") for t in range(y, entry))
        for i in range(count):
            center = (1.5 + 3 * i, y - 1.5)
            resources.append((item, center))
            parts.append(sources._ghost("electric-mining-drill", center, direction="south"))
            parts.append(_pole(3 * i, y - 4))

    cells = {}

    def cell(item, x, y, direction="east", pipes=()):
        parents = {i: cells[i] for i in sources._inputs(item)}
        route = [sources._ghost("pipe", (px, py - 56)) for px, py in pipes]
        manifest = sources._manifest(item, "", (x, y - 56), direction, route)
        sources._validate_links(manifest, parents, route)
        cells[item] = manifest
        parts.extend(actions(manifest["plan"]))
        if item in {"crude-oil", "coal"}:
            resources.append((item, manifest["centre"]))

    # This test patch has one lake, one well and a shared petroleum gas pipe.
    cell("water", -7.5, -10.5, "south")
    cell("crude-oil", 2.5, 8.5, "north")
    cell("petroleum-gas", .5, .5, pipes=[(1.5, 4.5), (1.5, 5.5)])
    cell("coal", 16.5, -1.5, "west")
    cell("plastic-bar", 10.5, -1.5, "west", [(x + .5, -3.5) for x in range(2, 9)])
    gas = [(1.5, -2.5), (1.5, -3.5), (1.5, -4.5), (1.5, -5.5), (2.5, -5.5),
           (2.5, -6.5), (3.5, -6.5), (3.5, -11.5), (2.5, -11.5)]
    gas.extend((4.5, y + .5) for y in range(-12, -5))
    cell("sulfur", .5, -9.5, "west", gas + [(x + .5, -11.5) for x in range(-7, -1)])
    for item, turn, elbow in [("plastic-bar", 6, -43), ("sulfur", -4, -61)]:
        end, entry = map(math.floor, bus.inlets[item])
        x, y, _ = cells[item]["endpoint"]
        parts.extend(_belt(t, math.floor(y), "west") for t in range(turn + 1, math.floor(x)))
        parts.extend(_belt(turn, t, "south") for t in range(math.floor(y), elbow))
        parts.extend(_belt(t, elbow, "west") for t in range(end + 1, turn + 1))
        parts.extend(_belt(end, t, "south") for t in range(elbow, entry))

    all_parts = [*actions(bus.plan), *parts]
    validate_build_plan({"phases": [{"name": "physical", "actions": all_parts}]})
    return dict(parts=parts, stations=_support(all_parts), resources=resources,
                bill=dict(Counter(a["entity"] for a in all_parts)), packs=list(PACK_LANES),
                blueprint=blueprint_string(bus), stamp_count=sum(bus.bill.values()))


def _support(parts):
    """Keep the test world's power and construction network off every factory tile."""
    occupied = set().union(*(entity_footprint_tiles(a) for a in parts))
    occupied.update((x, y) for x in range(-13, -4) for y in range(-66, -62))
    stations = []

    def place(name, x, y):
        action = sources._ghost(name, (x, y))
        space = entity_footprint_tiles(action)
        assert not space & occupied
        occupied.update(space)
        stations.append(action)

    def nearest(x, y, offsets):
        points = ((i, j) for i in range(int(x) - 7, int(x) + 8) for j in range(int(y) - 7, int(y) + 8))
        return min(((i, j) for i, j in points if all((i + a, j + b) not in occupied for a, b in offsets)),
                   key=lambda p: (p[0] - x)**2 + (p[1] - y)**2)

    for x in (-41, -3, 35):
        for y in range(-67, 266, 39):
            px, py = nearest(x, y, [(i, j) for i in range(-2, 2) for j in range(-2, 2)])
            place("roboport", px, py)
            cx, cy = nearest(px, py, [(0, 0)])
            place("passive-provider-chest", cx + .5, cy + .5)
    power = []
    for action in stations.copy() + parts:
        if (action["entity"].endswith(("transport-belt", "splitter", "underground-belt"))
                or action["entity"] in {"pipe", "passive-provider-chest", "medium-electric-pole", "offshore-pump"}):
            continue
        x, y = action["position"]["x"], action["position"]["y"]
        if any(max(abs(x - i), abs(y - j)) <= 8 for i, j in power):
            continue
        px, py = nearest(x, y, [(i, j) for i in range(-1, 3) for j in range(-1, 1)])
        place("substation", px, py)
        place("electric-energy-interface", px + 2, py)
        power.append((px, py))
    return stations
