# Path: orchestrator/science_overflow.py | Purpose: Add an overflow pickup without interrupting a dedicated ingredient belt.
from planners.belt_bridge import DIRECTION_VECTORS, opposite
from planners.plan_validation import entity_footprint_tiles


def _at(a):
    return a["position"]["x"], a["position"]["y"]


def _step(point, heading, n=1):
    dx, dy = DIRECTION_VECTORS[heading]
    return point[0] + n * dx, point[1] + n * dy


def _ghost(name, point, heading):
    return dict(action_type="place_ghost", entity=name, position=dict(zip(("x", "y"), point)), direction=heading)


def _outlet(point, heading, side):
    dx, dy = DIRECTION_VECTORS[heading]
    sx, sy = DIRECTION_VECTORS[side]
    # Keep the original lane first. Only overflow turns towards logistics.
    priority = "left" if dx * sy - dy * sx > 0 else "right"
    split = {**_ghost("splitter", _step(point, side, .5), heading), "output_priority": priority}
    arm = _step(_step(point, heading), side)
    belt = _ghost("transport-belt", arm, side)
    return split, belt


def hardware(port):
    point, heading = tuple(port[:2]), port[2]
    return [_ghost("inserter", _step(point, heading), opposite(heading)),
            dict(action_type="place_ghost", entity="passive-provider-chest",
                 position=dict(zip(("x", "y"), _step(point, heading, 2))))]


def guard(port, heading):
    """Keep the splitter's outer inlet free, two tiles behind the pickup belt."""
    return _ghost("transport-belt", _step(tuple(port[:2]), heading, -2), heading)


def draft(link, blocked, clear):
    """Choose a straight surface run. Never cut a paid belt or touch a tunnel."""
    for i in range(1, len(link) - 1):
        before, current, after = link[i - 1:i + 2]
        heading = current["direction"]
        point = _at(current)
        if (any(a["entity"] != "transport-belt" or a["direction"] != heading for a in (before, current, after))
                or _step(point, heading, -1) != _at(before) or _step(point, heading) != _at(after)):
            continue
        for side in DIRECTION_VECTORS:
            if side in (heading, opposite(heading)):
                continue
            split, belt = _outlet(point, heading, side)
            port = [*_at(belt), side]
            # Keep the unused splitter input clear as well as the arm and chest.
            tiles = set().union(*(entity_footprint_tiles(a) for a in (split, belt, *hardware(port))))
            tiles -= entity_footprint_tiles(current)
            tiles.update(entity_footprint_tiles(guard(port, heading)))
            if tiles.isdisjoint(blocked) and clear(tiles):
                link[i] = split
                link.append(belt)
                return port
    return None  # A short or obstructed ingredient route still serves science.


def decode(link):
    """Derive the pickup from a verified pair, never from arbitrary saved coordinates."""
    indices = [i for i, a in enumerate(link) if "output_priority" in a]
    if not indices:
        return None
    if len(indices) == 1 and 0 < indices[0] < len(link) - 2:
        i = indices[0]
        before, split, after = link[i - 1:i + 2]
        heading, side = before.get("direction"), link[-1].get("direction")
        if (heading in DIRECTION_VECTORS and side in DIRECTION_VECTORS and side not in (heading, opposite(heading))
                and before["entity"] == after["entity"] == "transport-belt" and after["direction"] == heading
                and _step(_at(before), heading, 2) == _at(after)
                and _outlet(_step(_at(before), heading), heading, side) == (split, link[-1])):
            return [*_at(link[-1]), side]
    raise ValueError("Invalid ingredient overflow")
