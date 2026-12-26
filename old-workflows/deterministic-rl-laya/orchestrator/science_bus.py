# Path: orchestrator/science_bus.py | Purpose: Compile a connected, bot-buildable science factory from physical input belts to labs.
"""Pure plan generation. No reservation, dispatch, terrain changes or authority over a save."""
from collections import Counter, defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
import math

from orchestrator.dedicated_science import ROW_BELT_CAPACITY, _recipe_rate, _row_layout
from orchestrator.science_feedstocks import FEEDSTOCKS, SMELTING
from planners.belt_bridge import UNDERGROUND_REACH, _surface_action, _underground_action
from planners.plan_validation import actions, validate_build_plan
from planners.recipe_data import LINE_RECIPES
from planners.research_labs import PACK_LANES, belt_lab_row
from planners.underground_pairing import UndergroundEndpoint, resolve_pairs

# Reserve two adjacent columns in each cross-section for a south-facing splitter.
# The two remaining tiles carry horizontal underground endpoints.
PITCH = 4
ROW_HEIGHT = 12
BELT = "transport-belt"


@dataclass(frozen=True)
class ScienceBus:
    plan: dict
    inlets: dict[str, tuple[float, float]]
    demand: dict[str, float]
    machines: dict[str, int]
    bill: dict[str, int]


def _requirements(packs, rate, smelt, priority_pack):
    """Propagate every consumer's demand before rounding a shared row to whole machines."""
    demand = Counter()
    rows = {}

    def visit(item, volume, path):
        demand[item] += volume
        if item in FEEDSTOCKS and not (smelt and item in SMELTING):
            return
        if item in path:
            raise ValueError(f"Cyclic science dependency at {item}")
        if item not in LINE_RECIPES:
            raise ValueError(f"Missing, locked or unsupported recipe for {item}")
        spec = LINE_RECIPES[item]
        if spec.get("fluid_ingredients") or not 1 <= len(spec["ingredients"]) <= 3:
            raise ValueError(f"Unsupported input geometry for {item}")
        for part, quantity in zip(spec["ingredients"], spec["amounts"], strict=True):
            visit(part, volume * quantity / spec.get("product_amount", 1), path | {item})
        rows[item] = None

    # Earlier consumers get the first splitter taps. Keep the other packs in
    # canonical order and aggregate shared demand before sizing any row.
    for pack in sorted(PACK_LANES, key=lambda name: name != priority_pack):
        if pack in packs:
            visit(pack, rate * packs[pack], set())
    for item, volume in demand.items():
        if volume > ROW_BELT_CAPACITY + 1e-9:
            raise ValueError(f"{item} needs {volume:.3f}/s, above one belt lane. Split the load across modules.")
    machines = {}
    for item in rows:
        count = max(1, math.ceil(demand[item] / _recipe_rate(item, 1) - 1e-9))
        if count > 256:
            raise ValueError(f"{item} exceeds the dedicated row limit")
        machines[item] = count
    return dict(demand), machines


def _pole(x, y):
    return {"action_type": "place_ghost", "entity": "medium-electric-pole", "position": {"x": x+.5, "y": y+.5}}


def _belt(x, y, facing):
    return _surface_action((x, y), BELT, facing)


def _crossing(lane, rightmost, end, y, direction):
    """Cross the southbound lanes without surface merges or opposite-flow underground pairs."""
    start = lane + 1
    for x in range(lane + PITCH, rightmost + 1, PITCH):
        for col in range(start, x-1):
            yield _belt(col, y, direction)
        for col, role in ((x-1, "input"), (x+2, "output")):
            if direction == "west":
                role = "output" if role == "input" else "input"
            yield _underground_action((col, y), BELT, direction, role)
        start = x + 3
    for col in range(start, end):
        yield _belt(col, y, direction)


def _route(x, start, destinations, rightmost):
    """Split once per downstream consumer, turning the last belt directly into its row."""
    for index, (end, y, facing) in enumerate(sorted(destinations, key=lambda d: d[1])):
        last = index == len(destinations) - 1
        for row in range(start, y if last else y-1):
            yield _belt(x, row, "south")
        if last:
            yield _belt(x, y, "east")
        else:
            yield {"action_type": "place_ghost", "entity": "splitter", "direction": "south",
                   "position": {"x": x+1, "y": y-.5}}
            start = y
        yield from _crossing(x, rightmost, end, y, "east")
        if facing != "east":
            yield _belt(end, y, facing)
            yield _belt(end, y + (1 if facing == "south" else -1), facing)


def science_bus(packs, *, rate, labs, origin=(0, 0), smelt=True, priority_pack=None, belt=BELT):
    """Plan one bank. Each exposed inlet accepts one pure belt from the north."""
    if (type(rate) not in (float, int) or not math.isfinite(rate) or rate <= 0
            or not isinstance(packs, Mapping) or not packs or set(packs) - PACK_LANES.keys()
            or any(type(v) not in (float, int) or not math.isfinite(v) or v <= 0 for v in packs.values())
            or type(smelt) is not bool or not isinstance(origin, (tuple, list)) or len(origin) != 2
            or any(type(n) is not int for n in origin)):
        raise ValueError("Expected positive MP4 pack rates, a boolean smelt flag and two integer coordinates")
    if belt not in UNDERGROUND_REACH:
        raise ValueError("Unknown science bus belt tier")
    if priority_pack is not None and priority_pack not in packs:
        raise ValueError("The priority pack must be one of the requested science packs")
    demand, machines = _requirements(packs, rate, smelt, priority_pack)
    ox, oy = origin
    rightmost = ox-9
    phases = []
    slots = {}
    occupied = {}
    endpoints = defaultdict(list)
    external = sorted(demand.keys() - machines.keys(), key=lambda item: (item in {"sulfur", "plastic-bar"}, item))
    inlets = {}

    def allocate(item, y):
        # Reuse a column only below its last turn. A new output must also
        # clear all inputs on its own row, including the third belt.
        x = rightmost
        while x in occupied:
            x -= PITCH
        occupied[x] = item
        slots[item] = x, y

    for item in external:
        allocate(item, oy-6)
        x, y = slots[item]
        inlets[item] = x+.5, y+.5

    remaining = Counter(part for item in machines for part in LINE_RECIPES[item]["ingredients"])
    remaining.update(packs.keys())
    for index, (item, count) in enumerate(machines.items()):
        y = oy + ROW_HEIGHT * index
        allocate(item, y+6)
        layout, ports, feeds = _row_layout(item, (ox, y), 0, count, set())
        placements = list(actions(layout))
        outlet = ports[item]
        if outlet != [ox-.5, y+6.5, "west"]:
            raise ValueError("Science bus requires the west-facing collection belt")
        placements.extend(_crossing(slots[item][0], rightmost, ox-1, y+6, "west"))
        placements.extend([_pole(ox-5, y+4), _pole(ox-5, y+9)])
        phases.append({"name": "make_" + item, "actions": placements})
        for part, ((fx, fy), heading) in feeds.items():
            if heading == "east":
                placements.append(_belt(math.floor(fx), math.floor(fy), "east"))
            offset = {"south": -1, "north": 1, "east": 0}[heading]
            endpoints[part].append((math.floor(fx), math.floor(fy)+offset, heading))
            remaining[part] -= 1
            if not remaining[part]:
                del occupied[slots[part][0]]

    lab_y = oy + ROW_HEIGHT * len(machines)
    lab_plan = belt_lab_row(labs, packs, origin=(ox, lab_y))
    phases.extend(lab_plan["phases"])
    phases[-1]["actions"].append(_pole(ox-3, lab_y+4))
    for pack in packs:
        endpoints[pack].append((ox, lab_y + PACK_LANES[pack][0], "east"))
    for item, (x, start) in slots.items():
        route = list(_route(x, start, endpoints[item], rightmost))
        phases.append({"name": "deliver_" + item, "actions": route})

    plan = {"phases": phases}
    # Keep the same throughput limits and geometry. Upgrade transport only,
    # including the row interiors and lab feeds, never the belt recipe for green.
    prefix = belt.removesuffix(BELT)
    if prefix:
        for action in actions(plan):
            if action["entity"] in (BELT, "splitter", "underground-belt"):
                action["entity"] = prefix + action["entity"]
    validate_build_plan(plan)
    tunnels = [UndergroundEndpoint((math.floor(a["position"]["x"]), math.floor(a["position"]["y"])),
                                   a["entity"], a["direction"], a["underground_type"])
               for a in actions(plan) if "underground_type" in a]
    if 2 * len(resolve_pairs(tunnels, {prefix + "underground-belt": UNDERGROUND_REACH[belt]})) != len(tunnels):
        raise ValueError("Unpaired science bus underground belt")
    return ScienceBus(plan, inlets, demand, machines, dict(Counter(a["entity"] for a in actions(plan))))
