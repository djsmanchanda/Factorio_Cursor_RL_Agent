# Path: planners/research_labs.py | Purpose: Plan funded logistic and physically belt-fed lab rows.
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
    from planners.belt_bridge import UNDERGROUND_REACH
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

    def target(action, **kwargs):
        return {"name": action["entity"], "pos": _position(action), "dir": action["direction"], **kwargs}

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
            targets.append(target(action, pickup=_step(point, facing, reach), lab=lab))
    targets.extend({"name": "lab", "pos": lab, "loaders": loaders} for lab, loaders in lab_loaders.items())
    for pack, source in sources.items():
        head, heading = lab_lane_input(origin, pack, side_feeds)
        route = routes.get("supply_" + pack, [])
        if any(a.get("action_type") != "place_ghost"
               or set(a) - {"action_type", "position", "direction", "entity", "underground_type"}
               or a.get("direction") not in DIRECTION_VECTORS for a in route):
            raise ValueError("Invalid physical lab route actions")
        belts = {_position(a): a for a in route if a["entity"] in {"transport-belt", "underground-belt"}}
        if len(belts) != len(route):
            raise ValueError("Invalid physical lab route hardware")
        if previous is not None and previous.get("sources", {}).get(pack) != source:
            raise ValueError("Invalid physical lab upstream lane")
        upstream, point, direction = lab_lane_connection(pack, source, previous)
        targets.append({"name": "transport-belt", "pos": upstream, "dir": direction, "out": point})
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
                    if exit_belt.get("underground_type") == "output" and exit_belt["direction"] == facing:
                        del belts[endpoint]
                        targets.append(target(belt, belt=True, up=upstream, role="input", peer=endpoint))
                        targets.append(target(exit_belt, belt=True, role="output", peer=point))
                        point = endpoint
                        break
                else:
                    raise ValueError("Disconnected physical lab underground belt")
            elif "underground_type" in belt:
                raise ValueError("Invalid physical lab surface belt")
            else:
                targets.append(target(belt, belt=True, up=upstream))
            upstream = point
            point = _step(point, facing)
        for n in range(1 if pack in side_feeds else packet["count"] * 3):
            point = _step(head, heading, n)
            targets.append({"name": "transport-belt", "dir": heading, "pos": point, "belt": True, "up": upstream})
            upstream = point
        if belts:
            raise ValueError("Unused belts on physical lab pack route")
    for a in targets:
        if a.get("belt"):
            a["loaders"] = []
    return targets
