# Path: planners/research_labs.py | Purpose: Plan funded lab equipment, belt feeds and owned lab-grid expansions.
from __future__ import annotations
import math
from planners.belt_bridge import DIRECTION_VECTORS
from planners.local_layout_planner import LocalLayoutPlanner
from planners.plan_validation import actions, entity_footprint_tiles, validate_build_plan


LAB_PACKET_MAX = 12


def logistic_lab_row(count: int, packs: dict[str, float], *, origin=(0, 0), buffer_units=30) -> dict:
    if type(count) is not int or not 1 <= count <= LAB_PACKET_MAX or not packs:
        raise ValueError(f"lab packet requires 1..{LAB_PACKET_MAX} labs and observed research packs")
    if any(not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0 for v in packs.values()):
        raise ValueError("invalid research pack coefficients")
    row = LocalLayoutPlanner().generate_lab_row(count, *origin, inserter_type="inserter")
    # Sandbox power and belt injection are not part of funded lab construction.
    actions = [a for p in row["phases"] if p["name"] == "lab_row" for a in p["actions"]
               if a["entity"] != "transport-belt"]
    for a in list(actions):
        if a["entity"] == "inserter":
            actions.append({"action_type": "place_ghost", "entity": "requester-chest",
                            "position": {"x": a["position"]["x"], "y": a["position"]["y"] - 1},
                            "logistic_sections": [{"group": "research-lab-packs", "multiplier": 1,
                                "requests": [{"name": name, "count": math.ceil(amount * buffer_units)}
                                             for name, amount in sorted(packs.items())]}]})
    result = {"phases": [{"name": "funded_research_labs", "actions": actions}]}
    validate_build_plan(result)
    return result


# (belt row, arm row, pickup facing, reach). The inner belts are each
# accessible to an ordinary inserter. The outer belts cross them by arm reach.
PACK_LANES = {
    "automation-science-pack": (1, 2, "north", 1),
    "logistic-science-pack": (7, 6, "south", 1),
    "chemical-science-pack": (0, 2, "north", 2),
    "production-science-pack": (8, 6, "south", 2),
}
BELT_LAB_PHASE = "belt_fed_research_labs"
LAB_GRID_VERSION = "dual-lane-lab-grid-v1"
LAB_GRID_PHASE = "chained_research_grid"
DEFAULT_LAB_GRID = (3, 3)
LAB_PITCH = 4
# Factorio numbers transport lines left then right, relative to belt flow.
# Each edge has three belts feeding the three tiles of the intake lab's face.
SCIENCE_BELT_SLOTS = (
    ("north", "automation-science-pack", "production-science-pack"),
    ("north", "logistic-science-pack", "chemical-science-pack"),
    ("north", "military-science-pack", "utility-science-pack"),
    ("west", "space-science-pack", "metallurgic-science-pack"),
    ("west", "electromagnetic-science-pack", "agricultural-science-pack"),
    ("west", "cryogenic-science-pack", "promethium-science-pack"),
)
SCIENCE_GRID_PACKS = frozenset(pack for _, *packs in SCIENCE_BELT_SLOTS for pack in packs)
_MERGE_DEPTH = 11
_APPROACH_DEPTH = _MERGE_DEPTH + 3


def lane_head(origin, pack):
    return origin[0] + 0.5, origin[1] + PACK_LANES[pack][0] + 0.5


def _ghost(name, x, y, direction=None):
    action = {"action_type": "place_ghost", "entity": name, "position": {"x": x, "y": y}}
    if direction:
        action["direction"] = direction
    return action


def lab_lane_input(origin, pack, side_feeds):
    side = side_feeds.get(pack)
    if side:
        return (origin[0] + (-1.5 if side == "west" else 4.5), origin[1] + 4.5), "north"
    return lane_head(origin, pack), "east"


def belt_lab_row(count, packs, *, origin=(0, 0), side_feeds=None):
    if (type(count) is not int or not 1 <= count <= LAB_PACKET_MAX or not packs or set(packs) - PACK_LANES.keys()
            or any(type(v) not in (int, float) or not math.isfinite(v) or v <= 0 for v in packs.values())):
        raise ValueError(f"physical lab row requires 1..{LAB_PACKET_MAX} labs and positive MP4 pack coefficients")
    side_feeds = {} if side_feeds is None else side_feeds
    if (not isinstance(side_feeds, dict) or side_feeds.keys() - packs.keys()
            or (side_feeds and (count != 1 or side_feeds.keys() == packs.keys()))
            or any(side not in ("west", "east") for side in side_feeds.values())
            or len(set(side_feeds.values())) != len(side_feeds)):
        raise ValueError("Invalid single-lab side feeds")
    ox, oy = origin
    template = LocalLayoutPlanner().generate_lab_row(count, ox, oy + 1, inserter_type="inserter")
    labs = [a for p in template["phases"] for a in p["actions"] if a["entity"] == "lab"]
    actions = list(labs)
    for pack, (belt_y, arm_y, facing, reach) in PACK_LANES.items():
        if pack not in packs:
            continue
        if pack in side_feeds:
            pickup, heading = lab_lane_input(origin, pack, side_feeds)
            facing = side_feeds[pack]
            arm_x, arm_y_on_side = _step(pickup, facing, -1)
            actions.extend((_ghost("transport-belt", *pickup, heading),
                            _ghost("inserter", arm_x, arm_y_on_side, facing)))
            continue
        actions.extend(_ghost("transport-belt", ox + x + 0.5, oy + belt_y + 0.5, "east")
                       for x in range(3 * count))
        arm = "long-handed-inserter" if reach == 2 else "inserter"
        for lab in labs:
            actions.append(_ghost(arm, lab["position"]["x"] + reach - 1, oy + arm_y + 0.5, facing))
    for arm_y in sorted({PACK_LANES[pack][1] for pack in packs if pack not in side_feeds}):
        for first in range(0, count, 2):
            pole_x = ox + 3 * min(first + 1, count - 1) + 0.5
            actions.append(_ghost("medium-electric-pole", pole_x, oy + arm_y + 0.5))
    plan = {"phases": [{"name": BELT_LAB_PHASE, "actions": actions}]}
    validate_build_plan(plan)
    return plan


def _position(action):
    return action["position"]["x"], action["position"]["y"]


def _step(point, direction, distance=1):
    dx, dy = DIRECTION_VECTORS[direction]
    return point[0] + distance * dx, point[1] + distance * dy


def valid_pack_outlet(outlet):
    return (isinstance(outlet, (list, tuple)) and len(outlet) == 3
            and all(type(v) in (int, float) and math.isfinite(v) and v % 1 == 0.5 for v in outlet[:2])
            and isinstance(outlet[2], str) and outlet[2] in DIRECTION_VECTORS)


def _belt_target(action, **kwargs):
    return {"name": action["entity"], "pos": _position(action), "dir": action["direction"], **kwargs}


def _trace_belts(route, upstream, point, head):
    """Trace exactly one feed, ending before its connection to owned hardware."""
    from planners.belt_bridge import UNDERGROUND_REACH

    if any(a.get("action_type") != "place_ghost"
           or set(a) - {"action_type", "position", "direction", "entity", "underground_type"}
           or a.get("direction") not in DIRECTION_VECTORS for a in route):
        raise ValueError("Invalid physical lab route actions")
    belts = {_position(a): a for a in route if a["entity"] in {"transport-belt", "underground-belt"}}
    if len(belts) != len(route):
        raise ValueError("Invalid physical lab route hardware")
    targets = []
    while point != head:
        belt = belts.pop(point, None)
        if belt is None:
            raise ValueError("Disconnected physical lab pack route")
        facing = belt["direction"]
        if belt["entity"] == "underground-belt":
            if belt.get("underground_type") != "input":
                raise ValueError("Unexpected physical lab underground output")
            for distance in range(1, UNDERGROUND_REACH["transport-belt"] + 1):
                endpoint = _step(point, facing, distance)
                exit_belt = belts.get(endpoint, {})
                if exit_belt.get("entity") == "underground-belt" and exit_belt.get("underground_type") == "output" and exit_belt["direction"] == facing:
                    del belts[endpoint]
                    targets.append(_belt_target(belt, belt=True, up=upstream, role="input", peer=endpoint))
                    targets.append(_belt_target(exit_belt, belt=True, role="output", peer=point))
                    point = endpoint
                    break
            else:
                raise ValueError("Disconnected physical lab underground belt")
        elif "underground_type" in belt:
            raise ValueError("Invalid physical lab surface belt")
        else:
            targets.append(_belt_target(belt, belt=True, up=upstream))
        upstream = point
        point = _step(point, facing)
    if belts:
        raise ValueError("Unused belts on physical lab pack route")
    return targets, upstream


def lab_lane_connection(pack, outlet, previous):
    """Return the installed upstream belt, its discharge tile, and its flow direction."""
    if previous is None:
        x, y, direction = outlet
    else:
        side_feeds = previous.get("side_feeds", {})
        (x, y), direction = lab_lane_input(previous["origin"], pack, side_feeds)
        if pack not in side_feeds:
            x += 3 * previous["count"] - 1
    return (x, y), _step((x, y), direction), direction


def validate_belt_lab_packet(packet, previous=None):
    """Reject records whose source belt, lane and lab geometry cannot deliver every declared pack."""
    lab_transport_targets(packet, previous)


def lab_transport_targets(packet, previous=None):
    """Trace each belt run and identify the exact upstream neighbours for native readback."""
    origin, sources = packet.get("origin"), packet.get("sources")
    if (not isinstance(origin, (list, tuple)) or len(origin) != 2 or any(type(v) is not int for v in origin)
            or not isinstance(sources, dict) or not sources or set(sources) - PACK_LANES.keys()
            or not all(valid_pack_outlet(p) for p in sources.values())
            or len({tuple(p[:2]) for p in sources.values()}) != len(sources)):
        raise ValueError("Invalid physical lab origin or pack sources")
    plan = packet["plan"]
    side_feeds = packet.get("side_feeds", {})
    if not isinstance(side_feeds, dict):
        raise ValueError("Invalid single-lab side feeds")
    row = belt_lab_row(packet["count"], dict.fromkeys(sources, 1), origin=origin, side_feeds=side_feeds)
    phases = plan["phases"]
    if not phases or phases[0] != row["phases"][0]:
        raise ValueError("Invalid physical lab row geometry")
    validate_build_plan(plan)
    outlets = {(math.floor(x), math.floor(y)) for x, y, _ in sources.values()}
    if any(outlets & entity_footprint_tiles(a) for a in actions(plan)):
        raise ValueError("Physical lab packet overlaps a producing belt outlet")
    routes = {phase["name"]: phase["actions"] for phase in phases[1:]}
    if len(routes) != len(phases) - 1 or set(routes) - {"supply_" + pack for pack in sources}:
        raise ValueError("Invalid physical lab supply phases")
    targets = []

    lab_loaders = {}
    for action in row["phases"][0]["actions"]:
        if action["entity"].endswith("inserter"):
            point, facing = _position(action), action["direction"]
            reach = 2 if action["entity"] == "long-handed-inserter" else 1
            if facing in ("west", "east"):
                lab = _step(point, facing, -2)
            else:
                lab_y = point[1] + (2 if facing == "north" else -2)
                lab = point[0] - (reach - 1), lab_y
            lab_loaders.setdefault(lab, []).append(point)
            targets.append(_belt_target(action, pickup=_step(point, facing, reach), lab=lab))
    targets.extend({"name": "lab", "pos": lab, "loaders": loaders} for lab, loaders in lab_loaders.items())
    for pack, source in sources.items():
        head, heading = lab_lane_input(origin, pack, side_feeds)
        route = routes.get("supply_" + pack, [])
        if previous is not None and previous.get("sources", {}).get(pack) != source:
            raise ValueError("Invalid physical lab upstream lane")
        upstream, point, direction = lab_lane_connection(pack, source, previous)
        targets.append({"name": "transport-belt", "pos": upstream, "dir": direction, "out": point})
        feed, upstream = _trace_belts(route, upstream, point, head)
        targets.extend(feed)
        for n in range(1 if pack in side_feeds else packet["count"] * 3):
            point = _step(head, heading, n)
            targets.append({"name": "transport-belt", "dir": heading, "pos": point, "belt": True, "up": upstream})
            upstream = point
    for a in targets:
        if a.get("belt"):
            a["loaders"] = []
    return targets


def lab_grid_site(origin=(0, 0), *, rows=DEFAULT_LAB_GRID[0], columns=DEFAULT_LAB_GRID[1]):
    """Identify the immutable site and full capacity of one repeating grid."""
    grid = {"version": LAB_GRID_VERSION, "origin": list(origin), "rows": rows, "columns": columns}
    validate_lab_grid_site(grid)
    return grid


def validate_lab_grid_site(grid):
    if (not isinstance(grid, dict) or set(grid) != {"version", "origin", "rows", "columns"}
            or grid["version"] != LAB_GRID_VERSION
            or not isinstance(grid["origin"], list) or len(grid["origin"]) != 2
            or any(type(v) is not int for v in grid["origin"])
            or any(type(grid[k]) is not int or grid[k] < 1 for k in ("rows", "columns"))
            or grid["rows"] * grid["columns"] > 256):
        raise ValueError("Invalid versioned research lab grid")


def _edge_point(grid, edge, cross, depth):
    x, y = (cross, depth) if edge == "north" else (depth, cross)
    ox, oy = grid["origin"]
    return ox + x + 0.5, oy + y + 0.5


def _edge_belts():
    for index, (edge, left, right) in enumerate(SCIENCE_BELT_SLOTS):
        # Stations are five tiles apart, including two independent feeders
        # on either side. The inner trunk turns first, clearing the next.
        inlet = index % 3
        yield edge, inlet, 2 + 5 * inlet, (left, right)


def _lane_side(edge, lane):
    # Inbound south sees east on the left. Inbound east sees north on the left.
    return (1 if edge == "north" else -1) * (1 if lane == 1 else -1)


def grid_pack_entrances(grid):
    """Return the last tile of each external route and its incoming heading."""
    return {
        pack: (*_edge_point(grid, edge, station + 2 * _lane_side(edge, lane), -_APPROACH_DEPTH - 1),
               "south" if edge == "north" else "east")
        for edge, _, station, packs in _edge_belts()
        for lane, pack in enumerate(packs, 1)
    }


def grid_pack_approach_tiles(entrance):
    """Return a lane's entrance and the predecessor for its straight approach."""
    x, y, heading = entrance
    entry = math.floor(x), math.floor(y)
    predecessor = tuple(map(math.floor, _step((x, y), heading, -1)))
    return {entry, predecessor}


def _lab_grid_footprint(grid):
    validate_lab_grid_site(grid)
    ox, oy = grid["origin"]
    width, height = (LAB_PITCH * grid[k] - 1 for k in ("columns", "rows"))
    reach = _APPROACH_DEPTH + 1
    span = max(station for _, _, station, _ in _edge_belts()) + 3
    return (
        {(ox + x, oy + y) for x in range(-1, width) for y in range(-1, height)}
        | {(ox + x, oy + y) for x in range(span) for y in range(-reach, 0)}
        | {(ox + x, oy + y) for x in range(-reach, 0) for y in range(span)}
    )


def lab_grid_reserved_tiles(grid):
    """Claim the grid, both aprons and the straight approaches for all lanes."""
    reserved = _lab_grid_footprint(grid)
    for entrance in grid_pack_entrances(grid).values():
        reserved.update(grid_pack_approach_tiles(entrance))
    return reserved


def _lab_grid_geometry(grid, count, packs):
    validate_lab_grid_site(grid)
    if (type(count) is not int or not 1 <= count <= grid["rows"] * grid["columns"]
            or not packs or set(packs) - SCIENCE_GRID_PACKS):
        raise ValueError("Invalid lab grid commissioning prefix or pack slots")
    ox, oy = grid["origin"]
    # A row-major prefix is always reachable from the top-left lab, with one
    # incoming chain per downstream lab. Its NW pole also covers that chain.
    labs = [(ox + 1.5 + LAB_PITCH * col, oy + 1.5 + LAB_PITCH * row)
            for row, col in (divmod(n, grid["columns"]) for n in range(count))]
    placements, targets = [], []
    loaders = {lab: [] for lab in labs}

    def inserter(pos, direction, pickup, drop, pickup_name):
        action = _ghost("fast-inserter", *pos, direction)
        placements.append(action)
        targets.append(_belt_target(action, pickup=pickup, pickup_name=pickup_name, lab=drop))
        loaders[drop].append(pos)

    for n, lab in enumerate(labs):
        x, y = lab
        placements.extend((_ghost("lab", x, y), _ghost("medium-electric-pole", x - 2, y - 2)))
        if n:
            if n % grid["columns"]:
                inserter((x - 2, y), "west", labs[n - 1], lab, "lab")
            else:
                inserter((x, y - 2), "north", labs[n - grid["columns"]], lab, "lab")

    for edge, inlet, station, slots in _edge_belts():
        connected = [pack if pack in packs else "" for pack in slots]
        if not any(connected):
            continue
        forward = "south" if edge == "north" else "east"
        inward = "west" if edge == "north" else "north"
        attach = -3 - 2 * (2 - inlet)
        convert = lambda u, v: _edge_point(grid, edge, u, v)
        trunk = [(station, depth, forward) for depth in range(-_MERGE_DEPTH - 1, attach)]
        trunk += [(cross, attach, inward) for cross in range(station, inlet, -1)]
        trunk += [(inlet, depth, forward) for depth in range(attach, -1)]

        branches = []
        for lane, pack in enumerate(connected, 1):
            if not pack:
                continue
            side = _lane_side(edge, lane)
            into = (
                ("west" if side == 1 else "east") if edge == "north"
                else ("north" if side == 1 else "south")
            )
            cross = station + 2 * side
            stub = [(cross, depth, forward) for depth in range(-_APPROACH_DEPTH, -_MERGE_DEPTH)]
            stub += [(cross, -_MERGE_DEPTH, into), (station + side, -_MERGE_DEPTH, into)]
            for n, (u, v, direction) in enumerate(stub):
                action = _ghost("transport-belt", *convert(u, v), direction)
                placements.append(action)
                parent = convert(*stub[n - 1][:2]) if n else grid_pack_entrances(grid)[pack][:2]
                targets.append(_belt_target(action, belt=True, parents=[parent], allowed_pack=pack, loaders=[]))
            branches.append(convert(*stub[-1][:2]))

        for n, (u, v, direction) in enumerate(trunk):
            action = _ghost("transport-belt", *convert(u, v), direction)
            placements.append(action)
            parents = [convert(*trunk[n - 1][:2])] if n else []
            lanes = connected if n else ["", ""]  # Rear belt keeps the merge straight even with one pack.
            if n == 1:
                parents.extend(branches)
            targets.append(_belt_target(action, belt=True, parents=parents, lanes=lanes, loaders=[],
                                        lane_sample=n == len(trunk) - 1))
        inserter(convert(inlet, -1), "north" if edge == "north" else "west",
                 convert(inlet, -2), labs[0], "transport-belt")

    targets.extend({"name": "lab", "pos": lab, "loaders": arms, "frontier": lab == labs[-1]}
                   for lab, arms in loaders.items())
    return placements, targets


def belt_lab_grid(grid, count, packs):
    """Fund the chosen reachable prefix and just the active belt feeders."""
    equipment, _ = _lab_grid_geometry(grid, count, packs)
    plan = {"surface": "nauvis", "force": "player",
            "phases": [{"name": LAB_GRID_PHASE, "actions": equipment}]}
    validate_build_plan(plan)
    return plan


def grid_transport_targets(packet, grid):
    """Validate a saved plan against its grid contract and trace producer-to-lab paths."""
    sources = packet.get("sources")
    if (not isinstance(sources, dict) or not sources or set(sources) - SCIENCE_GRID_PACKS
            or not all(valid_pack_outlet(port) for port in sources.values())
            or len({tuple(port[:2]) for port in sources.values()}) != len(sources)):
        raise ValueError("Invalid lab grid pack sources")
    plan = packet["plan"]
    hardware, targets = _lab_grid_geometry(grid, packet["count"], sources)
    phases = plan["phases"]
    if not phases or phases[0] != {"name": LAB_GRID_PHASE, "actions": hardware}:
        raise ValueError("Invalid lab grid geometry")
    validate_build_plan(plan)
    routes = {p["name"]: p["actions"] for p in phases[1:]}
    if len(routes) != len(phases) - 1 or set(routes) - {"supply_" + pack for pack in sources}:
        raise ValueError("Invalid lab grid supply phases")
    # Saved feeds may predate the predecessor claim. Trace their existing
    # hardware using the grid and apron footprint they were built against.
    footprint = _lab_grid_footprint(grid)
    entrances = grid_pack_entrances(grid)
    for pack, (x, y, heading) in sources.items():
        entry_x, entry_y, entry_heading = entrances[pack]
        entry = (entry_x, entry_y)
        stub = _step(entry, entry_heading)
        route = routes.get("supply_" + pack, [])
        # Only the assigned approach may be used by an external route.
        occupied = set().union(*(entity_footprint_tiles(a) for a in route))
        if occupied & (footprint - {tuple(map(math.floor, entry))}):
            raise ValueError("Lab grid feed overlaps reserved approach")
        if (math.floor(x), math.floor(y)) in footprint - {tuple(map(math.floor, entry))}:
            raise ValueError("Lab grid source overlaps reserved footprint")
        outlet = (x, y)
        start = _step(outlet, heading)
        feed, upstream = _trace_belts(route, outlet, start, stub)
        end_direction = feed[-1]["dir"] if feed else heading
        if upstream != entry or end_direction != entry_heading:
            raise ValueError("Lab grid feed has an invalid entrance")
        targets.append({"name": "transport-belt", "pos": outlet, "dir": heading, "out": start,
                        "allowed_pack": pack})
        targets.extend({**target, "allowed_pack": pack, "loaders": []} for target in feed)

    outlets = {tuple(map(math.floor, port[:2])) for port in sources.values()}
    if any(outlets & entity_footprint_tiles(a) for a in actions(plan)):
        raise ValueError("Lab grid plan overlaps a producing belt outlet")
    return targets
