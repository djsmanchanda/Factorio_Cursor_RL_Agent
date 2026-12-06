# Path: verification/belt/replay.py | Purpose: Export planner routes and compare Lean verdicts with disposable Factorio runs.

from __future__ import annotations

import argparse
from collections.abc import Iterable, Sequence
import copy
import hashlib
from itertools import chain
import json
import math
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from planners.belt_bridge import UNDERGROUND_REACH, RoutePlan, _belt_run, plan_belt_route
from planners.transport_occupancy import Occupant, OccupantIdentity, RouteOccupancy


DIRECTIONS = {"north", "east", "south", "west"}
Tile = tuple[int, int]


def tile_json(tile: Tile) -> dict:
    x, y = tile
    return {"x": x, "y": y}


def placement_tile(placement: dict) -> Tile:
    x, y = (placement["position"][axis] for axis in ("x", "y"))
    if not all(
        type(value) in (int, float) and math.isfinite(value) and value % 1 == 0.5
        for value in (x, y)
    ):
        raise ValueError("belt positions must be centred on tiles")
    return math.floor(x), math.floor(y)


def make_certificate(
    actions: Sequence[dict], observed: Iterable[dict], path: Sequence[Tile],
    *, source: Tile, destination: Tile, belt_type: str, reach: int,
) -> dict:
    """Normalize emitted placements and surveyed same-tier belts for Lean.

    Observed belts use entity, position, direction and, for underground belts,
    underground_type. Include surveyed endpoints that could affect pairing.
    Path includes the source and destination, with tunnel interiors omitted.
    """
    if belt_type not in UNDERGROUND_REACH:
        raise ValueError(f"unsupported belt prototype: {belt_type}")
    if type(reach) is not int or reach <= 0:
        raise ValueError("reach must be a positive integer from the runtime prototype")
    if not path or path[0] != source or path[-1] != destination:
        raise ValueError("path must match the declared route endpoints")
    world = []
    underground = belt_type.replace("transport-belt", "underground-belt")
    for placement in actions:
        if placement.get("action_type") not in {"place_entity", "place_ghost"}:
            raise ValueError("certificate actions must be belt placements")
    for placement in chain(actions, observed):
        kind = placement.get("underground_type")
        entity = placement["entity"]
        direction = placement["direction"]
        if direction not in DIRECTIONS:
            raise ValueError(f"unsupported belt direction: {direction}")
        if entity == belt_type and kind is None:
            kind = "surface"
        elif entity != underground or kind not in {"input", "output"}:
            raise ValueError(f"unsupported belt placement: {entity} ({kind})")
        world.append({"tile": tile_json(placement_tile(placement)), "direction": direction, "kind": kind})
    return {
        "reach": reach, "source": tile_json(source), "destination": tile_json(destination),
        "world": world, "steps": [tile_json(tile) for tile in path[1:]],
    }


def certificate_from_route(
    route: RoutePlan, observed: Iterable[dict],
    *, source: Tile, destination: Tile, belt_type: str,
) -> dict:
    """Use a typed planner result as the path witness and verify its emitted geometry."""
    observed = tuple(observed)
    if route.reused_tiles - {placement_tile(belt) for belt in observed}:
        raise ValueError("survey must include all reused route belts")
    exits = dict(route.underground_spans)
    tiles = iter(route.route_tiles)
    path = []
    for tile in tiles:
        path.append(tile)
        if tile in exits:
            for next_tile in tiles:
                if next_tile == exits[tile]:
                    path.append(next_tile)
                    break
            else:
                raise ValueError("claimed underground exit is absent from route tiles")
    return make_certificate(
        route.actions, observed, path, source=source, destination=destination,
        belt_type=belt_type, reach=route.underground_reach,
    )


def fixtures():
    belt_type = "fast-transport-belt"
    reach = 7  # Confirmed against the running Factorio prototype by the scenario.
    source, destination = (0, 0), (-17, 0)
    # Frozen obstacle pattern from test_a_single_free_tile_between_obstacles_does_not_sever_the_belt.
    obstacles = [(-2, 0), (-3, 0), (-5, 0), (-6, 0)]
    repaired_actions = _belt_run([(0.5, 0.5), (-16.5, 0.5)], belt_type, set(obstacles))
    repaired_path = [placement_tile(action) for action in repaired_actions]
    repaired = make_certificate(
        repaired_actions, (), repaired_path, source=source, destination=destination,
        belt_type=belt_type, reach=reach,
    )
    yield "historical-repair", repaired, obstacles, belt_type, None

    # The historical defect placed a tunnel exit and a second entry on the
    # single free tile. Reconstruct both requested placements at that tile.
    broken = copy.deepcopy(repaired)
    entry, exit_belt = broken["world"][1:3]
    middle = tile_json((-4, 0))
    broken["world"][2:2] = [{**exit_belt, "tile": middle}, {**entry, "tile": middle}]
    broken["steps"].insert(1, middle)
    yield "overwritten-exit", broken, obstacles, belt_type, "multiple belts occupy the same tile"

    for name in ("reversed-source", "span-too-long", "competing-pair", "missing-destination"):
        malformed = copy.deepcopy(repaired)
        if name == "reversed-source":
            malformed["world"][0]["direction"] = "east"
        elif name == "span-too-long":
            malformed["reach"] = 5
        elif name == "competing-pair":
            malformed["world"].append({**entry, "tile": middle})
        else:
            malformed["world"].pop()
        yield name, malformed, obstacles, belt_type, "no modeled belt connection"

    for name, end, heading, blocks in (
        ("typed-tunnel", destination, "west", obstacles),
        ("typed-turn-with-reuse", (8, 3), "east", []),
    ):
        surveyed = {"entity": belt_type, "position": {"x": 0.5, "y": 0.5}, "direction": heading}
        occupants = [
            Occupant("live_entity", frozenset({tile}), name="steel-chest") for tile in blocks
        ]
        occupants.append(Occupant(
            "source_interface", frozenset({source}), name=belt_type, direction=heading,
            identity=OccupantIdentity(district_id="belt-pilot", entity_id="source"),
        ))
        route = plan_belt_route(
            (0.5, 0.5), (end[0] + 0.5, end[1] + 0.5), belt_type=belt_type,
            occupancy=RouteOccupancy(tuple(occupants)), district_id="belt-pilot",
            source_heading=heading, destination_heading="west" if blocks else "south",
            underground_reach=reach,
        )
        if not isinstance(route, RoutePlan) or source not in route.reused_tiles:
            raise RuntimeError(f"fixture {name} did not reuse its source belt: {route}")
        yield name, certificate_from_route(
            route, (surveyed,), source=source, destination=end, belt_type=belt_type,
        ), blocks, belt_type, None


def run_factorio(binary: Path, data: Path, case: str, payload: dict, evidence: Path) -> dict:
    with TemporaryDirectory(prefix="factorio-belt-pilot-") as tmp:
        root = Path(tmp)
        scenario = Path(__file__).with_name("scenario")
        shutil.copytree(scenario, root / "scenarios" / "belt-pilot")
        mods = root / "mods"
        mods.mkdir()
        (mods / "mod-list.json").write_text(json.dumps({"mods": [
            {"name": "base", "enabled": True},
            *({"name": name, "enabled": False}
              for name in ("space-age", "quality", "elevated-rails", "recycler")),
        ]}), encoding="utf-8")
        config = root / "config.ini"
        config.write_text(f"[path]\nread-data={data}\nwrite-data={root}\n", encoding="utf-8")
        result = subprocess.run(
            [binary, "--config", config, "--mod-directory", mods,
             "--test-scenario", "belt-pilot", "--test-arg", json.dumps(payload)],
            capture_output=True, text=True, timeout=60, check=False,
        )
        log = evidence / f"{case}.factorio.log"
        log.write_text(result.stdout + result.stderr, encoding="utf-8")
        report = root / "script-output" / "belt-pilot.json"
        if result.returncode != 0 or not report.is_file():
            raise RuntimeError(f"Factorio did not finish {case}: exit {result.returncode}; see {log}")
        return json.loads(report.read_text(encoding="utf-8"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checker", type=Path, required=True)
    parser.add_argument("--factorio", type=Path)
    parser.add_argument("--read-data", type=Path, help="Data directory paired with --factorio.")
    parser.add_argument("--evidence-dir", type=Path, required=True)
    args = parser.parse_args()
    if (args.factorio is None) != (args.read_data is None):
        parser.error("--factorio and --read-data must be supplied together")
    evidence = args.evidence_dir
    evidence.mkdir(parents=True, exist_ok=False)
    results = []
    for name, certificate, obstacles, belt_type, rejection in fixtures():
        path = evidence / f"{name}.json"
        path.write_text(json.dumps(certificate, indent=2) + "\n", encoding="utf-8")
        verdict = subprocess.run(
            [args.checker.resolve(), path], capture_output=True, text=True, timeout=15, check=False,
        )
        expected_exit = 1 if rejection else 0
        if verdict.returncode != expected_exit or (rejection and rejection not in verdict.stderr):
            raise RuntimeError(f"unexpected Lean verdict for {name}: {verdict}")
        row = {
            "case": name, "certificate_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "lean_exit": verdict.returncode, "lean_message": (verdict.stdout + verdict.stderr).strip(),
        }
        if not rejection and args.factorio:
            payload = {"certificate": certificate, "belt": belt_type, "obstacles": list(map(tile_json, obstacles))}
            row["factorio"] = run_factorio(
                args.factorio.resolve(), args.read_data.resolve(), name, payload, evidence,
            )
        results.append(row)
        print(f"{name}: {row['lean_message']}", flush=True)
    (evidence / "results.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
