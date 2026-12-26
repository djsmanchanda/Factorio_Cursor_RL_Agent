# Path: tools/plan_science_bus.py | Purpose: Export an offline, catalog-checked science factory and importable Space Age blueprint.
"""Run with python -m tools.plan_science_bus CATALOG DESTINATION. No game connection."""
import argparse
import base64
from collections import Counter
from dataclasses import asdict
import json
import math
from pathlib import Path
import zlib

from jsonschema import ValidationError

from core.recipe_dag import validate_recipe_catalog
from orchestrator.science_bus import BELT, science_bus
from planners.belt_bridge import UNDERGROUND_REACH
from planners.assembler_tiers import BaseCapability, line_machine
from planners.plan_validation import actions
from planners.recipe_data import (LINE_RECIPES, MACHINE_SPEEDS, RUNTIME_GAME_VERSION,
                                  install_catalog_line_recipes, install_catalog_machines)
from planners.research_labs import PACK_LANES


def from_catalog(catalog, packs, **settings):
    """Install the force catalog for this planner process and reject incompatible rows."""
    validate_recipe_catalog(catalog)
    if not catalog.get("machines"):
        raise ValueError("Science planning requires a recipe export with machine capabilities")
    if (len({r["name"] for r in catalog["recipes"]}) != len(catalog["recipes"])
            or len({m["name"] for m in catalog["machines"]}) != len(catalog["machines"])):
        raise ValueError("Duplicate recipe or machine names in science catalog")
    install_catalog_line_recipes(catalog)
    install_catalog_machines(catalog)
    bus = science_bus(packs, **settings)
    recipes = {r["name"]: r for r in catalog["recipes"]}
    machines = {m["name"]: m for m in catalog["machines"]}
    belt = settings.get("belt", BELT)
    if belt != BELT:
        for part in (belt, belt.replace(BELT, "underground-belt"), belt.replace(BELT, "splitter")):
            if part in bus.bill and not recipes.get(part, {}).get("enabled"):
                raise ValueError(f"Missing or locked transport recipe for {part}")
    for item in bus.machines:
        recipe = recipes.get(item)
        spec = LINE_RECIPES[item]
        tier = line_machine(item, BaseCapability())
        machine = machines.get(tier)
        if not recipe or not recipe["enabled"] or not recipe["supported"]:
            raise ValueError(f"Missing, locked or unsupported recipe for {item}")
        if (not machine or recipe["category"] not in machine["categories"]
                or machine["crafting_speed"] != MACHINE_SPEEDS[tier]
                or machine["ingredient_count"] < len(spec["ingredients"])):
            raise ValueError(f"Incompatible {tier} for {item}")
        inputs = sorted(("item", k, v) for k, v in zip(spec["ingredients"], spec["amounts"], strict=True))
        if (sorted((i["type"], i["name"], i["amount"]) for i in recipe["ingredients"]) != inputs
                or recipe["energy_ticks"] != round(spec["craft_time"] * 60)
                or [(p["type"], p["name"], p["amount"]) for p in recipe["products"]]
                != [("item", item, spec["product_amount"])]):
            raise ValueError(f"Recipe drift for {item}")
    return bus


def _wires(poles):
    """Wire the poles explicitly. A stamped blueprint cannot rely on auto-connection."""
    # Prefer short links. Medium poles have a nine-tile reach and five copper connectors.
    edges = []
    for i, (a, p) in enumerate(poles):
        for b, q in poles[:i]:
            distance = math.dist(p, q)
            if distance <= 9:
                edges.append((distance, a, b))
    group = {a: a for a, _ in poles}
    degree = Counter()
    wires = []
    for _, a, b in sorted(edges):
        if group[a] == group[b] or max(degree[a], degree[b]) >= 5:
            continue
        old = group[b]
        for node in group:
            if group[node] == old:
                group[node] = group[a]
        degree.update((a, b))
        wires.append([a, 5, b, 5])
    if len(wires) != len(poles) - 1:
        raise ValueError("Disconnected science factory power grid")
    return wires


def blueprint_string(bus):
    """Encode only the placement fields used by the solid science rows."""
    entities, poles = [], []
    for i, a in enumerate(actions(bus.plan), 1):
        pos = a["position"]
        entry = {"entity_number": i, "name": a["entity"], "position": pos}
        if a["entity"] == "medium-electric-pole":
            poles.append((i, (pos["x"], pos["y"])))
        if "direction" in a:
            entry["direction"] = {"north": 0, "east": 4, "south": 8, "west": 12}[a["direction"]]
        if "underground_type" in a:
            entry["type"] = a["underground_type"]
        if "recipe" in a:
            entry["recipe"] = a["recipe"]
        entities.append(entry)
    version = sum(int(v) << shift for v, shift in zip(RUNTIME_GAME_VERSION.split("."), (48, 32, 16), strict=True))
    data = {"blueprint": {"item": "blueprint", "version": version, "label": "Laya science",
                          "description": "North inputs, west to east: " + ", ".join(sorted(bus.inlets, key=bus.inlets.get)),
                          "entities": entities, "wires": _wires(poles)}}
    raw = json.dumps(data, separators=(",", ":")).encode()
    return "0" + base64.b64encode(zlib.compress(raw)).decode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path)
    parser.add_argument("destination", type=Path, help="new output directory")
    parser.add_argument("--rate", type=float, default=.1, help="nominal sets per game second")
    parser.add_argument("--labs", type=int, default=5)
    parser.add_argument("--packs", nargs="+", choices=tuple(PACK_LANES), default=list(PACK_LANES))
    parser.add_argument("--belt", choices=tuple(UNDERGROUND_REACH), default=BELT,
                        help="Transport tier for the bus, production rows and lab feeds")
    parser.add_argument("--priority-pack", choices=tuple(PACK_LANES),
                        help="Lay out this pack's upstream rows first so they get earlier splitter taps")
    parser.add_argument("--origin", type=int, nargs=2, default=(0, 0))
    parser.add_argument("--external-smelting", action="store_true", help="accept plates and bricks instead of ore")
    args = parser.parse_args()
    try:
        catalog = json.loads(args.catalog.read_text())
        bus = from_catalog(catalog, dict.fromkeys(args.packs, 1), rate=args.rate, labs=args.labs,
                           origin=args.origin, smelt=not args.external_smelting,
                           priority_pack=args.priority_pack, belt=args.belt)
        blueprint = blueprint_string(bus)
        summary = asdict(bus)
        plan = summary.pop("plan")
        summary["nominal_sets_per_second"] = args.rate
        folder = args.destination
        folder.mkdir(parents=True)
        (folder / "blueprint.txt").write_text(blueprint + "\n")
        (folder / "plan.json").write_text(json.dumps(plan, indent=2) + "\n")
        (folder / "requirements.json").write_text(json.dumps(summary, indent=2) + "\n")
        print(f"{sum(bus.bill.values())} placements, {len(bus.inlets)} southbound inputs, {args.labs} labs")
    except (ValueError, ValidationError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
