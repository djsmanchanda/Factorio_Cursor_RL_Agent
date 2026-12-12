# Path: tests/test_property_belt_bridges.py | Purpose: Property and bounded-exhaustive checks that every belt bridge either refuses or delivers along a buildable path.

"""Belt bridges deliver or refuse: one property generalising a run of fixes.

Historical fixes each patched one instance: a severed tunnel (9033d4bc), a
corner facing the wrong way (f02e1ab2), a tunnel under an untunnellable run
(6fe6aa22), routes through what is built (32b81d82, aed6615b), a turned source
belt (33e75883) and belts over a chest bridge's own endpoints (1e10b676,
2fa32559). The invariant they share, checked here with an independent flow
oracle (``tests/support/belt_flow.py``) over generated and finite-exhaustive
inputs, is:

    every bridge call either raises ValueError (the documented fail-closed
    path its callers catch) or returns a plan whose item flow reaches the
    delivery tile, with one entity per tile, no surface entity on a blocked or
    endpoint tile, paired in-reach tunnels carrying every lane loaded by the
    source, and the source belt's heading kept.

Cases use the production preconditions of ``orchestrator.stage_transport``:
existing chests are surveyed as blocked, and a chest side is used only when its
inserter tile and first belt tile are free (``_clear_side``). Belt-to-belt and
chest-to-belt bridges always get an exit heading and join the destination bus
inline from upstream (``_direct_belt_entry``). A generated case that cannot
meet them is counted as ``precondition`` rather than checked.
"""

from __future__ import annotations

import itertools
import math

import pytest

from planners import belt_bridge
from tests.support import belt_flow, properties
from tests.support.belt_flow import OPPOSITE, VECTORS, step, tile_of

TEST_PATH = "tests/test_property_belt_bridges.py"
DIRECTIONS = tuple(VECTORS)
TIERS = tuple(belt_bridge.UNDERGROUND_REACH)
REACH = {
    tier.replace("transport-belt", "underground-belt"): reach
    for tier, reach in belt_bridge.UNDERGROUND_REACH.items()
}


def _offset(point, direction, distance=1):
    dx, dy = VECTORS[direction]
    return point[0] + dx * distance, point[1] + dy * distance


def _call(function, *args, **kwargs):
    """ValueError is the documented refusal; any other exception is a violation."""
    try:
        return function(*args, **kwargs)
    except ValueError as error:
        raise properties.Refused(str(error)) from None
    except Exception as error:  # noqa: BLE001 - a crash is the finding
        raise AssertionError(f"{type(error).__name__} escaped instead of ValueError: {error}") from None


def _inserters(actions):
    return [a for a in actions if str(a.get("entity", "")).endswith("inserter")]


def _assert_within_cap(delivery, cap):
    tiles = delivery.route_tiles
    assert cap is None or tiles <= cap, f"route cap exceeded: {tiles} route tiles over a {cap}-tile cap"


def _assert_one_entity_per_tile(actions):
    tiles = [tile_of((a["position"]["x"], a["position"]["y"])) for a in actions]
    assert len(tiles) == len(set(tiles)), f"two entities share a tile: {sorted(tiles)}"


def _surveyed(blocked, chests=(), sides=()):
    """Chests are blocked; each used side's inserter and belt tiles are free.

    Returns None when the geometry cannot meet that precondition.
    """
    chest_tiles = {tile_of(chest) for chest in chests}
    side_tiles = {tile_of(_offset(chest, side, distance)) for chest, side in sides for distance in (1, 2)}
    if side_tiles & chest_tiles:
        return None
    return (set(blocked) | chest_tiles) - side_tiles


def _belt_at(actions, tile):
    return next(
        a for a in actions
        if "belt" in a["entity"] and tile_of((a["position"]["x"], a["position"]["y"])) == tile
    )


def _obstacles(rng, a, b, margin=4):
    density = rng.choice((0.0, 0.1, 0.25, 0.4))
    xs = range(math.floor(min(a[0], b[0])) - margin, math.floor(max(a[0], b[0])) + margin + 1)
    ys = range(math.floor(min(a[1], b[1])) - margin, math.floor(max(a[1], b[1])) + margin + 1)
    return frozenset((x, y) for x in xs for y in ys if rng.random() < density)


def _endpoints(rng):
    source = (rng.randint(-20, 20) + 0.5, rng.randint(-20, 20) + 0.5)
    return source, (source[0] + rng.randint(-10, 10), source[1] + rng.randint(-10, 10))


def _shrink_blocked(args, fails):
    smaller = properties.shrink_set(args["blocked"], lambda blocked: fails({**args, "blocked": blocked}))
    return {**args, "blocked": smaller}


# -- the four bridges ------------------------------------------------------

def check_chest_to_chest(args):
    source, dest, exit_direction, entry_direction = args["source"], args["dest"], args["exit"], args["entry"]
    blocked = _surveyed(args["blocked"], (source, dest), ((source, exit_direction), (dest, entry_direction)))
    if blocked is None or tile_of(source) == tile_of(dest):
        return "precondition"
    actions = _call(
        belt_bridge.bridge_chest_to_chest, source, dest, exit_direction=exit_direction,
        entry_direction=entry_direction, belt_type=args["tier"], blocked_tiles=set(blocked),
        max_route_tiles=args.get("cap"),
    )
    _assert_one_entity_per_tile(actions)
    start, end = tile_of(_offset(source, exit_direction, 2)), tile_of(_offset(dest, entry_direction, 2))
    transfers = {belt_flow.inserter_transfer(a) for a in _inserters(actions)}
    assert transfers == {(tile_of(source), start), (end, tile_of(dest))}, f"inserters move {sorted(transfers)}"
    reserved = {tile_of(p) for p in (source, dest, _offset(source, exit_direction), _offset(dest, entry_direction))}
    delivery = belt_flow.trace(
        actions, start, blocked=blocked - reserved, reserved=reserved, reach=REACH,
        inserter_feed=exit_direction,
    )
    _assert_within_cap(delivery, args.get("cap"))
    assert delivery.last_tile == end, f"flow ends at {delivery.last_tile}, not the pickup tile {end}"
    return "delivered"


def check_belt_to_chest(args):
    source, dest, entry_direction = args["source"], args["dest"], args["entry"]
    blocked = _surveyed(args["blocked"], (dest,), ((dest, entry_direction),))
    if blocked is None or tile_of(source) in blocked | {tile_of(_offset(dest, entry_direction))}:
        return "precondition"
    actions = _call(
        belt_bridge.bridge_belt_to_chest, source, dest, entry_direction=entry_direction,
        belt_type=args["tier"], blocked_tiles=set(blocked), exit_direction=args["exit"],
        max_route_tiles=args.get("cap"),
    )
    _assert_one_entity_per_tile(actions)
    start, end = tile_of(source), tile_of(_offset(dest, entry_direction, 2))
    transfers = [belt_flow.inserter_transfer(a) for a in _inserters(actions)]
    assert transfers == [(end, tile_of(dest))], f"inserters move {transfers}"
    reserved = {tile_of(dest), tile_of(_offset(dest, entry_direction))}
    delivery = belt_flow.trace(actions, start, blocked=blocked - reserved, reserved=reserved, reach=REACH)
    _assert_within_cap(delivery, args.get("cap"))
    assert delivery.last_tile == end, f"flow ends at {delivery.last_tile}, not the pickup tile {end}"
    if args["exit"] is not None:
        heading = _belt_at(actions, start)["direction"]
        assert heading == args["exit"], f"source belt turned {heading}, not kept {args['exit']}"
    return "delivered"


def _check_inline_join(actions, start, args, blocked, reserved, *, inserter_feed=None):
    _assert_one_entity_per_tile(actions)
    bus = tile_of(args["dest"])
    reserved = reserved | {bus}
    delivery = belt_flow.trace(
        actions, start, blocked=blocked - reserved, reserved=reserved, reach=REACH, inserter_feed=inserter_feed,
    )
    _assert_within_cap(delivery, args.get("cap"))
    joined = step(delivery.last_tile, delivery.last_direction)
    assert joined == bus, f"flow leaves {delivery.last_tile} into {joined}, not the bus head {bus}"
    assert delivery.last_direction == args["bus"], (
        f"joins the {args['bus']}bound bus heading {delivery.last_direction}, not inline"
    )
    heading = _belt_at(actions, start)["direction"]
    assert heading == args["exit"], f"source belt turned {heading}, not kept {args['exit']}"
    return "delivered"


def check_belt_to_belt(args):
    source = args["source"]
    start = tile_of(source)
    blocked = set(args["blocked"]) - {start}
    if start == tile_of(args["dest"]):
        return "precondition"
    actions = _call(
        belt_bridge.bridge_belt_to_belt, source, args["dest"], entry_direction=OPPOSITE[args["bus"]],
        belt_type=args["tier"], blocked_tiles=set(blocked),
        exit_direction=args["exit"], destination_direction=args["bus"], max_route_tiles=args.get("cap"),
    )
    assert not _inserters(actions), "belt-to-belt bridge placed an inserter"
    return _check_inline_join(actions, start, args, blocked, set())


def check_chest_to_belt(args):
    source, exit_direction = args["source"], args["exit"]
    start = tile_of(_offset(source, exit_direction, 2))
    blocked = _surveyed(args["blocked"], (source,), ((source, exit_direction),))
    if blocked is None or tile_of(args["dest"]) in {tile_of(source), tile_of(_offset(source, exit_direction)), start}:
        return "precondition"
    actions = _call(
        belt_bridge.bridge_chest_to_belt, source, args["dest"], exit_direction=exit_direction,
        entry_direction=OPPOSITE[args["bus"]], belt_type=args["tier"],
        blocked_tiles=set(blocked), destination_direction=args["bus"], max_route_tiles=args.get("cap"),
    )
    transfers = [belt_flow.inserter_transfer(a) for a in _inserters(actions)]
    assert transfers == [(tile_of(source), start)], f"inserters move {transfers}"
    reserved = {tile_of(source), tile_of(_offset(source, exit_direction))}
    return _check_inline_join(actions, start, args, blocked, reserved, inserter_feed=exit_direction)


def _generic_case(rng):
    source, dest = _endpoints(rng)
    return {
        "source": source, "dest": dest, "exit": rng.choice(DIRECTIONS), "entry": rng.choice(DIRECTIONS),
        "tier": rng.choice(TIERS), "blocked": _obstacles(rng, source, dest),
        "cap": rng.choice((None, None, rng.randint(1, 40))),
    }


def _belt_to_chest_case(rng):
    case = _generic_case(rng)
    case["exit"] = rng.choice((None, *DIRECTIONS))  # training/candidates passes none
    return case


def _bus_case(rng):
    case = _generic_case(rng)
    del case["entry"]
    case["bus"] = rng.choice(DIRECTIONS)
    return case


BRIDGES = {
    "chest_to_chest": (check_chest_to_chest, _generic_case),
    "belt_to_chest": (check_belt_to_chest, _belt_to_chest_case),
    "belt_to_belt": (check_belt_to_belt, _bus_case),
    "chest_to_belt": (check_chest_to_belt, _bus_case),
}


@pytest.mark.parametrize("bridge", sorted(BRIDGES))
def test_bridge_delivers_or_refuses(bridge: str) -> None:
    check, generate = BRIDGES[bridge]
    outcome = properties.run_property(
        f"bridge_delivers_or_refuses_{bridge}", 28, generate, check,
        test_path=TEST_PATH, shrink=_shrink_blocked,
    )
    # Non-vacuity: most generated cases must produce a checked plan.
    assert properties.replaying() or outcome.share("delivered") >= 0.3, outcome


def test_corner_into_underground_entrance_preserves_only_the_inner_lane() -> None:
    # South to east: Factorio 2.1.25 accepts the southbound right lane and
    # delivers it to the eastbound left lane. A rear inserter loads that lane.
    route = [(0.5, 0.5), (0.5, 2.5), (4.5, 2.5)]
    blocked = {(1, 2)}
    actions = belt_bridge._belt_run(route, "transport-belt", blocked, source_feed_direction="south")
    assert any(action.get("underground_type") == "input" for action in actions)
    delivery = belt_flow.trace(
        actions, (0, 0), blocked=blocked, reserved=set(), reach=REACH, inserter_feed="south",
    )
    assert (delivery.last_tile, delivery.route_tiles) == ((4, 2), 7)
    with pytest.raises(ValueError, match="blocks a loaded belt lane"):
        belt_bridge._belt_run(route, "transport-belt", blocked)
    with pytest.raises(ValueError, match="blocks a loaded belt lane"):
        belt_bridge._belt_run(route, "transport-belt", blocked, source_feed_direction="east")


def _coincident_cases():
    """Every relative chest placement within 5 tiles, every side pair, open ground."""
    for dx, dy in itertools.product(range(-5, 6), repeat=2):
        if (dx, dy) == (0, 0):
            continue
        for exit_direction, entry_direction in itertools.product(DIRECTIONS, repeat=2):
            yield {
                "source": (0.5, 0.5), "dest": (0.5 + dx, 0.5 + dy), "exit": exit_direction,
                "entry": entry_direction, "tier": "transport-belt", "blocked": frozenset(),
            }


@pytest.mark.exhaustive
def test_chest_to_chest_exhausts_near_placements() -> None:
    """Bounded proof over 120 placements x 16 side pairs (1920 cases, no obstacles)."""
    outcome = properties.exhaust(
        "chest_to_chest_near_placements", _coincident_cases(), check_chest_to_chest, test_path=TEST_PATH,
    )
    assert outcome.cases == 1920 and outcome.share("delivered") >= 0.9, outcome


def _window_cases(source, dest, window, tiers):
    window = sorted(window)
    for mask in range(1 << len(window)):
        blocked = frozenset(tile for bit, tile in enumerate(window) if mask >> bit & 1)
        for exit_direction, entry_direction in itertools.product(DIRECTIONS, repeat=2):
            for tier in tiers:
                yield {
                    "source": source, "dest": dest, "exit": exit_direction, "entry": entry_direction,
                    "tier": tier, "blocked": blocked,
                }


# Assumptions of the bounded proof below (also stated in docs/testing.md):
# chests at (0.5, 0.5) and (5.5, 2.5); obstacles only inside the 10-tile window
# x 1..5, y 0..1 between them; both reach extremes (yellow 5, turbo 11). Every
# one of the 2^10 obstacle sets x 16 side pairs x 2 tiers = 32768 inputs is run.
PROOF_SOURCE, PROOF_DEST = (0.5, 0.5), (5.5, 2.5)
PROOF_WINDOW = frozenset((x, y) for x in range(1, 6) for y in range(0, 2))
PROOF_TIERS = ("transport-belt", "turbo-transport-belt")


@pytest.mark.slow
@pytest.mark.exhaustive
def test_chest_to_chest_bounded_obstacle_proof() -> None:
    cases = _window_cases(PROOF_SOURCE, PROOF_DEST, PROOF_WINDOW, PROOF_TIERS)
    outcome = properties.exhaust("chest_to_chest_bounded_obstacles", cases, check_chest_to_chest, test_path=TEST_PATH)
    assert outcome.cases == (1 << len(PROOF_WINDOW)) * 16 * len(PROOF_TIERS), outcome
    assert outcome.share("delivered") >= 0.5, outcome


def test_detour_search_is_translation_equivariant() -> None:
    """The A* detour depends only on relative geometry, never on world position."""

    def generate(rng):
        source, dest = _endpoints(rng)
        return {
            "start": source, "end": dest, "blocked": _obstacles(rng, source, dest),
            "first": rng.choice((None, *DIRECTIONS)), "last": rng.choice((None, *DIRECTIONS)),
            "shift": (rng.randint(-60, 60), rng.randint(-60, 60)),
        }

    def check(args):
        (sx, sy), blocked = args["shift"], args["blocked"]

        def route(dx, dy):
            return belt_bridge.search_clear_route(
                (args["start"][0] + dx, args["start"][1] + dy), (args["end"][0] + dx, args["end"][1] + dy),
                {(x + dx, y + dy) for x, y in blocked},
                initial_direction=args["first"], final_direction=args["last"],
            )

        base, moved = route(0, 0), route(sx, sy)
        expected = None if base is None else [(x + sx, y + sy) for x, y in base]
        assert moved == expected, f"route {base} moved by {args['shift']} became {moved}"
        if base is None:
            return "no_route"
        tiles = {tile_of(base[0])}
        for (ax, ay), (bx, by) in zip(base, base[1:]):
            length = int(abs(bx - ax) + abs(by - ay))
            tiles |= {tile_of((ax + (bx - ax) * k / length, ay + (by - ay) * k / length)) for k in range(1, length + 1)}
        assert not tiles & blocked, f"detour crosses blocked tiles {sorted(tiles & blocked)[:4]}"
        return "route"

    outcome = properties.run_property(
        "detour_search_translation", 40, generate, check, test_path=TEST_PATH, shrink=_shrink_blocked,
    )
    assert properties.replaying() or outcome.share("route") >= 0.5, outcome


if __name__ == "__main__":
    # Census of every violation class (the tests stop at the first one):
    #   .venv/bin/python -m tests.test_property_belt_bridges [cases-per-bridge]
    import sys

    count = int(sys.argv[1]) if len(sys.argv) > 1 else 3000
    for name, (check, generate) in sorted(BRIDGES.items()):
        outcome, first = properties.census(f"bridge_delivers_or_refuses_{name}", count, generate, check)
        print(f"{name}: {outcome.cases} cases {dict(outcome.outcomes.most_common())}")
        for label, (index, args) in first.items():
            print(f"  first {label!r}: case {index} {args}")
