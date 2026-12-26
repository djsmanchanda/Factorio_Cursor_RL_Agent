# Path: orchestrator/science_feed_selection.py | Purpose: Select a read-only, owned side feed for an existing science row.
from __future__ import annotations

import math
from itertools import islice

from orchestrator import dedicated_science as science, live_base
from orchestrator.stage_transport import _CARDINAL_DIRECTION, belt_discharges
from planners.belt_bridge import DIRECTION_VECTORS

MAX_INTAKE_PROBES = 6


def _inlets(row, item, ingredient, targets):
    """Walk back from the first added pickup, keeping only belts shared by all additions."""
    machines = science._flow_machines(row, item, targets)
    belts = {t["p"]: t for t in targets}
    start = science._after(row["sources"][ingredient])
    common = None
    for machine in machines[row["packets"][0]["count"]:] or machines:
        arms = machine["inlets"]
        arm = arms.get(ingredient)
        if not arm or any(a["pick"] == arm["pick"] for part, a in arms.items() if part != ingredient):
            return  # Never add a side feed to a mixed lane.
        path = science._trace_segment(belts, start, arm["pick"], len(belts))
        if common is None:
            common = [step["position"] for step in path]
        else:
            upstream = {step["position"] for step in path}
            common = [p for p in common if p in upstream]
    for p in reversed(common or ()):
        t = belts[p]
        if (t["n"] == "transport-belt" and not t.get("feeders")
                and t["up"] == [science._after((*p, t["d"]), -1)]):
            yield (*p, t["d"])


def _tile(point):
    return math.floor(point[0]), math.floor(point[1])


def _clearance(client, point, exit_tile, heading):
    # Two straight arrival tiles and their immediate neighbours. The outlet's
    # own discharge is allowed, including on a one-belt link.
    x, y = _tile(point)
    occupants = live_base.transport_occupancy_snapshot(
        client, science.SURFACE, (x - 3, y - 3), (x + 4, y + 4),
    ).occupancy.occupants
    blocked = {tile for occupant in occupants for tile in occupant.tiles}
    for tile, direction in belt_discharges(occupants):
        if tile == (x, y) and direction != point[2]:
            return None  # Unexpected native side load at the intended join.
        if (tile, direction) != (exit_tile, heading):
            blocked.add(tile)
    return blocked


def _join(client, row, outlet, inlets):
    claimed = {tile for packet in row["packets"] for tile in science._footprint(packet["plan"])}
    claimed.update(map(_tile, row["sources"].values()))
    exit_point = (*science._after(outlet), outlet[2])
    first = _tile(exit_point)
    if _tile(outlet) in claimed or first in claimed:
        return None
    # A trunk outlet can itself turn at the splitter. Only inspect its exit.
    blocked = _clearance(client, exit_point, first, outlet[2])
    if blocked is None or first in blocked:
        return None
    for intake in islice(inlets, MAX_INTAKE_PROBES):
        blocked = _clearance(client, intake, first, outlet[2])
        if blocked is None:
            return None
        sides = [d for d in DIRECTION_VECTORS if science._perpendicular(intake[2], d)]
        for approach in sorted(sides, key=lambda d: math.dist(outlet[:2], science._after((*intake[:2], d), -1))):
            end = (*intake[:2], approach)
            near, far = (_tile(science._after(end, -n)) for n in (1, 2))
            apron = {near} if near == first else {near, far}
            if first in apron and approach != outlet[2]:
                continue
            if apron.isdisjoint(blocked) and apron.isdisjoint(claimed):
                return intake, approach
    return None


def select_feed(session, item, row, ingredient, outlet) -> dict | None:
    """Bind a supplied foundation endpoint to a decoded row; never allocate or submit."""
    if (not science._name(item) or not science._name(ingredient)
            or not isinstance(outlet, (tuple, list)) or not science._outlet(list(outlet))
            or not row or ingredient not in row["sources"]):
        return None
    packets = [p for p in row["packets"] if p["ack"]]
    if not packets:
        return None
    active = {**row, "packets": packets}
    feed = row.get("supplemental_input")
    try:
        targets = science._hardware(active, item)
    except ValueError:
        return None
    if not any(t.get("recipe") == item for t in targets):
        return None
    if feed:
        if feed["ingredient"] != ingredient or feed["source"][:3] != list(outlet):
            return None
        # The saved route may already occupy the entire approach, even on a lost acknowledgement.
        intake = feed["intake"][:3]
        approach = feed["plan"]["phases"][0]["actions"][-1]["direction"]
    else:
        join = _join(session.client, row, outlet, _inlets(active, item, ingredient, targets))
        if not join:
            return None
        intake, approach = join

    ends = (outlet, intake)
    placements = [science._ghost("transport-belt", end[:2], end[2]) for end in ends]
    plan = science._plan([{"name": "science_feed_ends", "actions": placements}])
    observed = live_base.plan_entity_health(session.client, science.SURFACE, science.FORCE, plan)["entities"]
    params = {"item": item, "ingredient": ingredient, "approach": approach}
    for key, end, belt in zip(("source", "intake"), ends, observed, strict=True):
        identity = [*end, belt.get("unit")]
        if (not belt["found"] or belt.get("deconstructing") is not False
                or type(belt.get("direction")) is not int or _CARDINAL_DIRECTION.get(belt["direction"]) != end[2]
                or not science._belt_identity(identity) or (feed and identity != feed[key])
                or belt.get("reads", {}).get("belt_contents", "value") != "value"
                or any(stack["name"] != ingredient for stack in belt.get("belt_contents", ()))):
            return None
        params[key] = identity
    return params if params["source"][3] != params["intake"][3] else None
