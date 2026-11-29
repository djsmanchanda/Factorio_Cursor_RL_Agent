# Path: tests/test_underground_pairing.py
# Purpose: Prove, within stated bounds, that typed belt routes pair their tunnels as planned and never re-pair observed undergrounds.

from __future__ import annotations

import itertools
import random

import pytest

from planners.belt_bridge import RouteFailure, RoutePlan, plan_belt_route
from planners.transport_occupancy import Occupant, OccupantIdentity, RouteOccupancy
from planners.underground_pairing import (
    UndergroundEndpoint,
    endpoints_from_actions,
    pairing_conflicts,
    resolve_pairs,
)

UG = "underground-belt"
OWN, FOREIGN = "iron", "copper"


def _ug(x: int, kind: str, direction: str = "east", name: str = UG, y: int = 0) -> UndergroundEndpoint:
    return UndergroundEndpoint((x, y), name, direction, kind)


def _occupant(tile, *, kind=None, direction=None, owner=FOREIGN, name=UG) -> Occupant:
    if kind is None:
        return Occupant("live_entity", frozenset({tile}), name="wooden-chest")
    return Occupant(
        "live_entity", frozenset({tile}), name=name, direction=direction,
        underground_type=kind, identity=OccupantIdentity(owner, f"{owner}-{tile}"),
    )


def _route(occupants, source=(0.5, 0.5), destination=(8.5, 0.5), **overrides):
    arguments = dict(
        belt_type="transport-belt", occupancy=RouteOccupancy(tuple(occupants)),
        district_id=OWN, source_heading="east", destination_heading="east",
    )
    arguments.update(overrides)
    return plan_belt_route(source, destination, **arguments)


def _violations(occupants, plan: RoutePlan, reach: int) -> tuple[str, ...]:
    """Whole-world oracle: no windowing, every observed underground counts."""
    existing = [
        UndergroundEndpoint(next(iter(o.tiles)), o.name, o.direction, o.underground_type)
        for o in occupants if o.underground_type
    ]
    added, _ = endpoints_from_actions(plan.actions)
    reused = [e for e in existing if e.tile in plan.reused_tiles]
    return pairing_conflicts(existing, (*added, *reused), dict(plan.underground_spans), {UG: reach})


def test_model_pairs_nearest_exit_and_lets_other_tiers_and_axes_weave() -> None:
    world = [
        _ug(0, "input"), _ug(4, "output"),
        _ug(2, "input", name="fast-underground-belt"), _ug(3, "output", name="fast-underground-belt"),
        _ug(1, "input", direction="north"),
    ]
    pairs = resolve_pairs(world, {UG: 5, "fast-underground-belt": 7})
    assert pairs[(0, 0)] == (4, 0)
    assert pairs[(2, 0)] == (3, 0)
    assert resolve_pairs([_ug(0, "input"), _ug(6, "output")], {UG: 5}) == {}


def test_same_tier_endpoint_inside_a_span_hijacks_or_strands_it() -> None:
    reach = {UG: 5}
    # A foreign exit between our endpoints captures our entrance.
    assert resolve_pairs([_ug(0, "input"), _ug(2, "output"), _ug(4, "output")], reach) == {(0, 0): (2, 0)}
    # A foreign entrance between our endpoints captures our exit.
    assert resolve_pairs([_ug(0, "input"), _ug(2, "input"), _ug(4, "output")], reach) == {(2, 0): (4, 0)}


def test_inner_opposite_flow_pair_blocks_the_outer_pair() -> None:
    world = [_ug(0, "input"), _ug(1, "output", "west"), _ug(3, "input", "west"), _ug(5, "output")]
    assert resolve_pairs(world, {UG: 5}) == {(3, 0): (1, 0)}


def test_projecting_first_ghost_can_reverse_an_endpoint_beyond_the_span() -> None:
    existing = [_ug(5, "input", "west")]
    entrance, exit_ = _ug(0, "input"), _ug(4, "output")
    intended = {entrance.tile: exit_.tile}
    reach = {UG: 5}
    assert resolve_pairs([*existing, entrance, exit_], reach) == intended
    assert pairing_conflicts(existing, [entrance, exit_], intended, reach) == (
        "endpoint (0, 0) can reverse opposite-flow endpoint (5, 0)",
    )
    assert pairing_conflicts(existing, [exit_, entrance], intended, reach) == ()


def test_identical_resubmission_is_not_a_conflict_but_an_inner_endpoint_is() -> None:
    existing = [_ug(0, "input"), _ug(4, "output")]
    assert pairing_conflicts(existing, existing, {(0, 0): (4, 0)}, {UG: 5}) == ()
    conflicts = pairing_conflicts(existing, [_ug(1, "input"), _ug(3, "output")], {(1, 0): (3, 0)}, {UG: 5})
    assert any("existing pair (0, 0)->(4, 0)" in conflict for conflict in conflicts)


def test_minimized_counterexample_routes_around_a_foreign_exit() -> None:
    """One foreign same-tier exit inside a wall: HEAD tunnelled (1,0)->(6,0) through it."""
    occupants = [
        _occupant((2, 0)), _occupant((4, 0)),
        _occupant((3, 0), kind="output", direction="east"),
        *(Occupant("terrain", frozenset({(x, y)})) for x in (2, 3, 4) for y in (-1, 1)),
    ]
    plan = _route(occupants)
    assert isinstance(plan, RoutePlan)
    assert _violations(occupants, plan, 5) == ()
    for entrance, exit_ in plan.underground_spans:
        assert not (entrance[1] == 0 and entrance[0] < 3 < exit_[0])


def test_closed_corridor_fails_closed_instead_of_hijacking() -> None:
    wall = {(x, y) for x in range(-6, 16) for y in range(-6, 7)} - {(x, 0) for x in range(9)}
    occupants = [Occupant("terrain", frozenset(wall)), _occupant((3, 0), kind="output", direction="east")]
    result = _route(occupants)
    assert isinstance(result, RouteFailure)
    assert result.actions == ()


def test_reused_owned_pair_must_still_pair_as_observed() -> None:
    """An owned pair whose exit was captured by a nearer foreign exit is not a tunnel."""
    wall = {(x, y) for x in range(-6, 16) for y in range(-6, 7)} - {(x, 0) for x in range(9)}
    occupants = [
        Occupant("terrain", frozenset(wall)),
        _occupant((2, 0), kind="input", direction="east", owner=OWN),
        _occupant((4, 0), kind="output", direction="east"),
        _occupant((6, 0), kind="output", direction="east", owner=OWN),
    ]
    result = _route(occupants)
    assert not isinstance(result, RoutePlan) or _violations(occupants, result, 5) == ()
    assert isinstance(result, RouteFailure)


def test_fresh_occupancy_underground_inside_span_rejects_plan() -> None:
    occupants = [_occupant((x, 0)) for x in (3, 4)] + [
        Occupant("terrain", frozenset({(x, y)})) for x in (3, 4) for y in (-1, 1)
    ]
    plan = _route(occupants)
    assert isinstance(plan, RoutePlan) and plan.underground_spans
    # Between snapshots the wall at (3, 0) became a foreign same-tier exit.
    fresh = RouteOccupancy((
        *(occupant for occupant in occupants if occupant.tiles != frozenset({(3, 0)})),
        _occupant((3, 0), kind="output", direction="east"),
    ))
    result = _route(occupants, fresh_occupancy=fresh)
    assert isinstance(result, RouteFailure)
    assert result.reason == "underground_pairing_conflict"


def _corridor(cells, n: int) -> list[Occupant]:
    box = {(x, y) for x in range(-6, n + 6) for y in range(-6, 7)} - {(x, 0) for x in range(n)}
    occupants = [Occupant("terrain", frozenset(box))]
    for x, state in enumerate(cells, start=1):
        if state == "wall":
            occupants.append(_occupant((x, 0)))
        elif state is not None:
            kind, direction, owner = state
            occupants.append(_occupant((x, 0), kind=kind, direction=direction, owner=owner))
    return occupants


_CELL_STATES = [None, "wall"] + [
    (kind, direction, owner)
    for owner in (FOREIGN, OWN) for direction in ("east", "west") for kind in ("input", "output")
]


@pytest.mark.parametrize("length,reach", [
    (5, 3),
    pytest.param(6, 3, marks=pytest.mark.exhaustive),
    pytest.param(7, 4, marks=pytest.mark.exhaustive),
])
def test_router_never_changes_pairing_in_bounded_corridors(length: int, reach: int) -> None:
    """Every occupancy of a closed 1xN corridor: plans keep pairs(W+P) == pairs(W) | spans(P)."""
    plans = 0
    for cells in itertools.product(_CELL_STATES, repeat=length - 2):
        occupants = _corridor(cells, length)
        result = _route(
            occupants, destination=(length - 0.5, 0.5), underground_reach=reach,
        )
        if isinstance(result, RoutePlan):
            plans += 1
            assert _violations(occupants, result, reach) == (), (cells, result.underground_spans)
    assert plans > 0


def test_router_preserves_pairing_on_seeded_2d_grids() -> None:
    rng = random.Random("underground-pairing-2d")
    plans = 0
    for _case in range(120):
        occupants = [Occupant("terrain", frozenset(
            {(x, y) for x in range(-4, 14) for y in range(-6, 7)}
            - {(x, y) for x in range(0, 10) for y in range(-2, 3)}
        ))]
        used = {(0, 0), (9, 0)}
        for _ in range(rng.randint(2, 9)):
            tile = (rng.randint(1, 8), rng.randint(-2, 2))
            if tile in used:
                continue
            used.add(tile)
            if rng.random() < 0.4:
                occupants.append(_occupant(tile))
            else:
                occupants.append(_occupant(
                    tile, kind=rng.choice(("input", "output")),
                    direction=rng.choice(("east", "west", "north", "south")),
                    owner=rng.choice((OWN, FOREIGN)),
                ))
        result = _route(occupants, destination=(9.5, 0.5), underground_reach=3)
        if isinstance(result, RoutePlan):
            plans += 1
            assert _violations(occupants, result, 3) == (), result.underground_spans
    assert plans > 20


def test_occupancy_window_matches_whole_line_model() -> None:
    """The planner's windowed check agrees with the model over the whole line."""
    rng = random.Random("underground-pairing-window")
    for _case in range(400):
        reach = rng.randint(2, 5)
        existing: dict[tuple[int, int], UndergroundEndpoint] = {}
        for _ in range(rng.randint(0, 8)):
            x = rng.randint(-15, 25)
            existing[(x, 0)] = _ug(x, rng.choice(("input", "output")), rng.choice(("east", "west")))
        entry = rng.randint(0, 8)
        exit_ = entry + rng.randint(1, reach)
        if (entry, 0) in existing or (exit_, 0) in existing:
            continue
        added = (_ug(entry, "input"), _ug(exit_, "output"))
        occupancy = RouteOccupancy(tuple(
            _occupant(e.tile, kind=e.kind, direction=e.direction) for e in existing.values()
        ))
        windowed = occupancy.underground_pairing_conflicts(added, {(entry, 0): (exit_, 0)}, reach=reach)
        whole = pairing_conflicts(list(existing.values()), added, {(entry, 0): (exit_, 0)}, {UG: reach})
        assert bool(windowed) == bool(whole), (sorted(existing), entry, exit_, reach)
