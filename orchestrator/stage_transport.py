# Path: orchestrator/stage_transport.py
# Purpose: How a stage receives each ingredient -- belt versus logistic bots, which belt tier, and which side of a chest a link attaches to.

from __future__ import annotations

import json
import math
import os
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Callable

from orchestrator import belt_route_evidence, live_base, operation_facts, session_config
from orchestrator.game_bridge import GameBridge
from orchestrator.material_reservations import plan_material_bill
from orchestrator.parts_mall import MaterialShortage
from orchestrator.pole_relocation import (
    choose_pole_move,
    corridor_tiles,
    staged_relocation_plans,
)
from orchestrator.stage_services import (
    StuckError,
    _BOT_THROUGHPUT_LIMIT,
    _BRIDGE_SURVEY_MARGIN,
    _DEFAULT_INSERTER,
    _LOGISTIC_REQUEST,
    _STUCK_GRACE_SECONDS,
    _TRANSIT_SAFETY,
    _submit,
    _wait_for_ghosts,
    extend_power,
)
from planners.belt_bridge import (
    DIRECTION_VECTORS,
    UNDERGROUND_REACH,
    bridge_belt_to_belt,
    bridge_belt_to_chest,
    bridge_chest_to_belt,
    bridge_chest_to_chest,
    opposite,
    transit_seconds,
)
from planners.underground_pairing import endpoints_from_actions
from planners.recipe_data import BELT_TIERS, LINE_RECIPES, MACHINE_SPEEDS
from tools.rcon_client import RconClient

Point = tuple[float, float]
OwnedBeltSignature = tuple[str, float, float, str]

_CARDINAL_DIRECTION = {0: "north", 4: "east", 8: "south", 12: "west"}


def _direct_belt_entry(
    feed_position: Point, blocked: set[tuple[int, int]], belt_direction: str,
) -> str:
    """Return the only approach that continues inline with a direct bus."""
    if belt_direction not in DIRECTION_VECTORS:
        raise ValueError(f"Unknown direct-belt direction: {belt_direction!r}")
    entry_direction = opposite(belt_direction)
    vx, vy = DIRECTION_VECTORS[entry_direction]
    approach = _direct_belt_approach_tiles(feed_position, belt_direction)
    if approach & blocked:
        raise StuckError(
            f"No inline direct-belt approach to {feed_position}; the upstream "
            f"end of its {belt_direction}bound bus is occupied"
        )
    return entry_direction


def _direct_belt_approach_tiles(
    feed_position: Point, belt_direction: str,
) -> set[tuple[int, int]]:
    """The two tiles that must remain clear before an inline belt tap."""
    if belt_direction not in DIRECTION_VECTORS:
        raise ValueError(f"Unknown direct-belt direction: {belt_direction!r}")
    entry_direction = opposite(belt_direction)
    vx, vy = DIRECTION_VECTORS[entry_direction]
    return {
        (math.floor(feed_position[0] + vx * step),
         math.floor(feed_position[1] + vy * step))
        for step in (1, 2)
    }


def _defer_direct_belt_approach(
    client: RconClient, surface: str, feed_position: Point,
    blocked: set[tuple[int, int]], belt_direction: str,
    reserved: set[tuple[int, int]] | None = None,
) -> None:
    """Yield a packed bus head for a later route/siting retry."""
    # Import lazily: this module is imported by autonomous_builder, while the
    # controller's typed lifecycle signal lives in that higher-level module.
    from orchestrator.autonomous_builder import ProductionPrerequisiteDeferred

    approach_tiles = _direct_belt_approach_tiles(feed_position, belt_direction)
    blocked_approach = sorted(approach_tiles & blocked)
    owner_sample: list[dict[str, object]] = []
    if hasattr(client, "command") and blocked_approach:
        try:
            owners = live_base.occupied_tile_owners(
                client, surface,
                (min(x for x, _ in approach_tiles), min(y for _, y in approach_tiles)),
                (max(x for x, _ in approach_tiles) + 1, max(y for _, y in approach_tiles) + 1),
            )
            for tile, (name, x, y) in sorted(owners.items()):
                if tile not in approach_tiles:
                    continue
                owner_sample.append({
                    "tile": [tile[0], tile[1]],
                    "entity": name,
                    "position": [x, y],
                })
                if len(owner_sample) >= 16:
                    break
        except (RuntimeError, TypeError, ValueError):
            # Diagnostics must never turn a retryable route wait into a
            # telemetry failure.
            owner_sample = []
    details: dict[str, object] = {
        "feed_position": [feed_position[0], feed_position[1]],
        "belt_direction": belt_direction,
        "approach_tiles": [[x, y] for x, y in sorted(approach_tiles)],
        "blocked_approach_tiles": [[x, y] for x, y in blocked_approach],
    }
    if owner_sample:
        details["occupying_entities"] = owner_sample
    # Planned (not yet placed) reservations have no live owner to sample;
    # name them so a self-reserved approach is distinguishable from foreign
    # infrastructure.
    reserved_approach = sorted(approach_tiles & (reserved or set()))
    if reserved_approach:
        details["reserved_approach_tiles"] = [[x, y] for x, y in reserved_approach]
    raise ProductionPrerequisiteDeferred(
        f"direct belt approach to {feed_position} is occupied; waiting for "
        "a retryable tap placement opportunity",
        code="direct_belt_approach_wait", state="constructing",
        details=details,
    )


def _release_owned_destination_approach(
    client: RconClient, surface: str, feed_position: Point,
    blocked: set[tuple[int, int]], belt_direction: str,
    owned_transport_tiles: set[tuple[int, int]] | None,
) -> None:
    """Reuse a persisted district route only where its live flow still agrees.

    A provisioning retry surveys its already-built route as occupied.  The two
    inline tiles immediately upstream of the refinery are legal to release only
    when the district ledger reserved them and they still hold belts flowing
    into the destination.  Everything else remains authoritative occupancy.
    """
    if not owned_transport_tiles or belt_direction not in {"east", "west"}:
        return
    entry_direction = opposite(belt_direction)
    vx, vy = DIRECTION_VECTORS[entry_direction]
    for step in (1, 2):
        tile = (
            math.floor(feed_position[0] + vx * step),
            math.floor(feed_position[1] + vy * step),
        )
        if tile not in owned_transport_tiles:
            continue
        position = (tile[0] + 0.5, tile[1] + 0.5)
        if live_base.transport_belt_direction_at(
            client, surface, position,
        ) == belt_direction:
            blocked.discard(tile)


def _downstream_belt_head(
    client: RconClient, surface: str, provider: Point, observed: str,
) -> Point:
    """Last straight-run belt tile downstream of `provider`.

    A bridge must continue from the head of the live belt, not from one tile
    upstream of it. Tapping one tile east of a west-flow line hands the router
    an upstream tile whose immediate west step lands on the line's own
    downstream belt: the forced tile is occupied, the first turn sits on the
    live belt instead of clear ground, and `search_clear_route` fails with
    `no route satisfies the source and destination belt directions` even
    though free ground exists one head further along (live
    `episode-20260911T151719Z-18290` coal bridge `(-324.5,12.5) ->
    (-261.5,-16.5)` entry=east exit=west destination=west). Walking the
    straight run to its head puts the forced tile on free ground beyond the
    line while preserving the observed heading.
    """
    position = provider
    for _ in range(64):
        vector = DIRECTION_VECTORS[observed]
        following = (position[0] + vector[0], position[1] + vector[1])
        try:
            entity = live_base.entity_at(client, surface, following)
        except Exception:
            break
        if not _entity_or_ghost_is(entity, "transport-belt"):
            break
        if entity.get("type") == "transport-belt":
            try:
                following_direction = live_base.transport_belt_direction_at(
                    client, surface, following,
                )
            except Exception:
                break
            if following_direction != observed:
                break
        position = following
    return position


def _through_belt_source(
    client: RconClient, surface: str, ingredient: str, provider: Point, *,
    upstream_shift: int = 1,
) -> Point | None:
    """Existing through-belt that should continue to the consuming stage.

    Legacy mines may expose a side tap (provider, inserter, then belt); newer
    refinery mines expose the belt directly at provider. Both must hand the
    bridge the uninterrupted belt, never a chest-shaped terminal source.
    """
    direct_belt = live_base.entity_at(client, surface, provider)
    if _entity_or_ghost_is(direct_belt, "transport-belt"):
        if direct_belt.get("type") == "transport-belt" and hasattr(client, "command"):
            try:
                observed = live_base.transport_belt_direction_at(
                    client, surface, provider,
                )
            except Exception:
                observed = None
            if observed in DIRECTION_VECTORS:
                return _downstream_belt_head(client, surface, provider, observed)
        return (provider[0] + 1, provider[1])

    mine_inserter = (provider[0], provider[1] + 1)
    mine_belt = (provider[0], provider[1] + 2)
    mine_entities = [
        live_base.entity_at(client, surface, mine_inserter),
        live_base.entity_at(client, surface, mine_belt),
    ]
    shifted_tap_belt = (provider[0] - 2, provider[1] + 2)
    shifted_handoff = (provider[0] - 1, provider[1] + 2)
    shifted_entities = [
        live_base.entity_at(client, surface, shifted_tap_belt),
        live_base.entity_at(client, surface, shifted_handoff),
    ]
    if (
        _entity_or_ghost_is(mine_entities[0], "inserter")
        and all(
            _entity_or_ghost_is(entity, "transport-belt")
            for entity in shifted_entities
        )
    ):
        return shifted_handoff
    if (
        _entity_or_ghost_is(mine_entities[0], "inserter")
        and _entity_or_ghost_is(mine_entities[1], "transport-belt")
    ):
        shifted = (mine_belt[0] + upstream_shift, mine_belt[1])
        if upstream_shift:
            shifted_entity = live_base.entity_at(client, surface, shifted)
            if _entity_or_ghost_is(shifted_entity, "transport-belt"):
                return shifted
        return mine_belt

    sample_tile = (provider[0], provider[1] - 1)
    main_tile = (provider[0], provider[1] - 2)
    tail_tile = (provider[0] + 1, provider[1] - 2)
    entities = [
        live_base.entity_at(client, surface, sample_tile),
        live_base.entity_at(client, surface, main_tile),
        live_base.entity_at(client, surface, tail_tile),
    ]
    if not (
        _entity_or_ghost_is(entities[0], "inserter")
        and _entity_or_ghost_is(entities[1], "transport-belt")
    ):
        return None
    # A bridge exporting from a chest also has an inserter and belt to its
    # north. Only an inserter picking up to the north can sample that belt.
    if direct_belt and direct_belt.get("force") and hasattr(client, "command"):
        signature = live_base.entity_signatures_at(
            client, surface, direct_belt["force"], (sample_tile,),
        ).get(sample_tile, {})
        if signature.get("direction") != 0:
            return None
    # A priority tap publishes the south branch to logistics. Its continuation
    # exits from the north branch and must have the declared splitter setting.
    is_provider_chest = bool(
        direct_belt
        and (
            direct_belt.get("name") == "passive-provider-chest"
            or (
                direct_belt.get("type") == "entity-ghost"
                and direct_belt.get("ghost_name") == "passive-provider-chest"
            )
        )
        and direct_belt.get("force")
        and hasattr(client, "command")
    )
    if is_provider_chest:
        x, y = provider
        head = x, y - 3
        branches = [(heading, priority, (x - step, y - 2.5), (x + step, y - 3))
                    for step, heading, priority in ((1, "east", "left"), (-1, "west", "right"))]
        nearby = [p for _, _, splitter, tail in branches for p in (splitter, tail)]
        signatures = live_base.entity_signatures_at(
            client, surface, direct_belt["force"], (sample_tile, main_tile, head, *nearby),
        )
        belt_name = entities[1].get("ghost_name") or entities[1].get("name", "")
        for heading, priority, splitter, tail in branches:
            split = signatures.get(splitter, {})
            if (signatures.get(sample_tile, {}).get("name", "").endswith("inserter")
                    and signatures[sample_tile].get("direction") == 0
                    and split.get("name") == belt_name.replace("transport-belt", "splitter")
                    and all(_CARDINAL_DIRECTION.get(signatures.get(p, {}).get("direction")) == heading
                            for p in (splitter, main_tile, head, tail))
                    and all(signatures[p].get("name") == belt_name for p in (main_tile, head, tail))):
                if split.get("output_priority") == priority:
                    return _downstream_belt_head(client, surface, tail, heading)
                return None
    if _entity_or_ghost_is(entities[2], "transport-belt"):
        return (provider[0] + 2, provider[1] - 2)
    if entities[1].get("type") == "transport-belt" and hasattr(client, "command"):
        try:
            observed = live_base.transport_belt_direction_at(client, surface, main_tile)
        except Exception:
            observed = None
        if observed in DIRECTION_VECTORS:
            return _downstream_belt_head(client, surface, main_tile, observed)
    return main_tile


def _entity_or_ghost_is(entity: dict | None, entity_type: str) -> bool:
    """Recognize planned transport before construction bots revive its ghost."""
    if not entity:
        return False
    if entity.get("type") == entity_type:
        return True
    ghost = entity.get("ghost_name", "")
    if entity_type == "transport-belt":
        return ghost.endswith("transport-belt")
    return entity_type == "inserter" and ghost.endswith("inserter")


def _preserve_existing_side_tap_belts(
    client: RconClient, surface: str, source: Point, actions: list[dict],
) -> list[dict]:
    """Do not submit replacement ghosts over the first existing belt run."""
    belt_actions = [
        action for action in actions
        if action.get("entity") in BELT_TIERS
        or "underground-belt" in action.get("entity", "")
    ]
    preserve = {source}
    if belt_actions:
        first = belt_actions[0]
        first_position = (first["position"]["x"], first["position"]["y"])
        if first_position == source and len(belt_actions) > 1:
            next_position = (
                belt_actions[1]["position"]["x"],
                belt_actions[1]["position"]["y"],
            )
            existing = live_base.entity_at(client, surface, next_position)
            if existing and existing["type"] == "transport-belt":
                preserve.add(next_position)
    return [
        action for action in actions
        if not (
            action.get("entity") in BELT_TIERS
            and (action["position"]["x"], action["position"]["y"]) in preserve
        )
    ]


def _replace_existing_source_belt(
    client: RconClient, surface: str, source: Point, actions: list[dict],
    *, owned_source: OwnedBeltSignature | None = None,
) -> list[dict]:
    """Replace only an endpoint whose exact persisted signature authorizes it."""
    existing = live_base.entity_at(client, surface, source)
    if not existing or existing["type"] != "transport-belt":
        return actions
    actual_direction = _CARDINAL_DIRECTION.get(
        existing.get("direction"), existing.get("direction"),
    )
    if owned_source != (
        existing.get("name"), source[0], source[1], actual_direction,
    ):
        return actions
    if not any(
        action.get("position") == {"x": source[0], "y": source[1]}
        and action.get("entity", "").endswith(("transport-belt", "underground-belt"))
        for action in actions
    ):
        return actions
    # A mine output chest is a side tap: inserter one tile above the through
    # belt, passive chest two tiles above it. Removing that belt leaves the
    # chest visually present but disconnected. The handoff already starts
    # one tile upstream, so keep the tap belt and continue from its neighbor.
    for dx in (-1, 0, 1):
        tap_x = source[0] + dx
        tap_inserter = live_base.entity_at(
            client, surface, (tap_x, source[1] - 1),
        )
        tap_chest = live_base.entity_at(
            client, surface, (tap_x, source[1] - 2),
        )
        if (
            tap_inserter and tap_inserter["type"] == "inserter"
            and tap_chest and tap_chest["type"] in {
                "container", "logistic-container",
            }
        ):
            return _preserve_existing_side_tap_belts(
                client, surface, source, actions,
            )
    return [{
        "action_type": "remove_entity",
        "entity": existing["name"],
        "position": {"x": source[0], "y": source[1]},
    }, *actions]


def _toward(source: Point, dest: Point) -> str:
    dx, dy = dest[0] - source[0], dest[1] - source[1]
    if abs(dx) >= abs(dy):
        return "east" if dx > 0 else "west"
    return "south" if dy > 0 else "north"


def _raw_belt_exit_direction(
    ingredient: str, belt_source: Point, source_position: Point,
) -> str | None:
    """Continue a raw-resource belt toward its surveyed terminal, never sideways."""
    if ingredient not in {"iron-ore", "copper-ore", "coal", "stone"}:
        return None
    dx = belt_source[0] - source_position[0]
    dy = belt_source[1] - source_position[1]
    if abs(dx) >= abs(dy) and dx:
        return "west" if dx > 0 else "east"
    if dy:
        return "north" if dy > 0 else "south"
    return None


def _clear_side(
    chest: Point, preferred: str, blocked: set[tuple[int, int]],
) -> str | None:
    """The side of `chest` a bridge can actually attach to, or None.

    bridge_chest_to_chest puts an inserter one tile out and the belt's first
    tile two tiles out, so a side is usable only when BOTH are free. Facing the
    destination is merely the preference: a production stage sits on one side of
    its own output chest, so the direct side is frequently its own machine row
    -- observed live, where every attempt drove the belt back through the
    furnaces it had just built.

    RETURNS NONE WHEN NO SIDE IS USABLE. This used to fall back to the preferred
    side regardless, deliberately, so that a caller "still gets a plan and a real
    placement error rather than a silent no-op". That trade is what put a
    transport-belt ghost at (117.5,-18.5) on top of a fast-inserter the same
    system had placed twenty-five seconds earlier: the copper-cable line's feed
    chest is flanked by the line's own feed inserters, every side was blocked,
    and the bridge attached to one anyway.

    A plan known to collide before it is submitted is not a better diagnostic
    than a stated failure -- it is a build that damages the base and then
    reports the damage. The caller now says which chest cannot be reached.
    """
    ordered = [preferred, *(d for d in DIRECTION_VECTORS if d != preferred)]
    for direction in ordered:
        vx, vy = DIRECTION_VECTORS[direction]
        tiles = {
            (math.floor(chest[0] + vx * step), math.floor(chest[1] + vy * step))
            for step in (1, 2)
        }
        if not (tiles & blocked):
            return direction
    return None


def _ingredient_demand(recipe: str, ingredient: str, machine_count: int) -> float:
    """Items/second of `ingredient` a `machine_count`-machine stage consumes."""
    spec = LINE_RECIPES[recipe]
    crafts_per_second = machine_count * MACHINE_SPEEDS[spec["machine"]] / spec["craft_time"]
    amount = spec["amounts"][spec["ingredients"].index(ingredient)]
    return amount * crafts_per_second


def _transport_mode(recipe: str, ingredient: str, machine_count: int) -> str:
    """"logistic" (requester chest, bots deliver) or "belt" (physical corridor).

    Small demand does not justify a belt run across the base; large demand
    cannot be served by bots at all. Chosen per ingredient, because one stage
    can easily need a trickle of one input and a torrent of another.
    """
    demand = _ingredient_demand(recipe, ingredient, machine_count)
    return "belt" if demand > _BOT_THROUGHPUT_LIMIT else "logistic"


_BELT_TIERS_CHEAPEST_FIRST = (
    "transport-belt", "fast-transport-belt", "express-transport-belt",
    "turbo-transport-belt",
)
_REFINERY_BELT_TIERS = ("transport-belt", "fast-transport-belt")


def _route_belt_tiers(destination_is_belt: bool) -> tuple[str, ...]:
    """Return belt tiers the live force can actually build for this route."""
    candidates = _REFINERY_BELT_TIERS if destination_is_belt else _BELT_TIERS_CHEAPEST_FIRST
    executable = tuple(tier for tier in candidates if tier in LINE_RECIPES)
    return executable or ("transport-belt",)


def _mixed_belt_actions(actions: list[dict], stock: dict[str, int]) -> list[dict]:
    """Use stocked fast belts for a shortfall in a regular-belt route."""
    regular = sum(
        1 for action in actions
        if action.get("action_type") == "place_ghost"
        and action.get("entity") == "transport-belt"
    )
    shortage = max(0, regular - stock.get("transport-belt", 0))
    replacements = min(shortage, stock.get("fast-transport-belt", 0))
    if replacements <= 0:
        return actions
    mixed: list[dict] = []
    regular_available = stock.get("transport-belt", 0)
    for action in actions:
        candidate = dict(action)
        is_regular = (
            candidate.get("action_type") == "place_ghost"
            and candidate.get("entity") == "transport-belt"
        )
        if is_regular and regular_available:
            regular_available -= 1
        elif is_regular and replacements:
            candidate["entity"] = "fast-transport-belt"
            replacements -= 1
        mixed.append(candidate)
    return mixed


def _choose_route_belt_tier(
    stock: dict[str, int], needed: int, *, destination_is_belt: bool,
) -> str:
    """Prefer the cheapest stocked executable tier; route cost decides upgrades."""
    del needed  # The Manhattan estimate must not promote a long link by itself.
    tiers = _route_belt_tiers(destination_is_belt)
    return next(
        (tier for tier in tiers if stock.get(tier, 0) > 0),
        tiers[0],
    )


def choose_belt_tier(stock: dict[str, int], needed: int) -> str:
    """Cheapest belt tier the base actually holds enough of.

    The default belt is only a preference. Picking a tier that is out of stock
    places ghosts nothing can build, so availability decides; ties break toward
    the slowest adequate tier, leaving faster belts for links that need them.

    `needed` is a worst-case Manhattan estimate made BEFORE the route exists, so
    it is a preference too, not a verdict. A real route runs underground for
    most of its length and needs far fewer surface belts than the straight-line
    guess, so refusing here aborted runs the base could comfortably afford --
    and did so before placing anything, where no remediation can see it. When no
    tier covers the estimate the deepest stock is used instead; affordability is
    then decided on the ACTUAL ghost counts by assert_affordable at submit time,
    which is the only place that knows the true requirement.
    """
    for tier in _BELT_TIERS_CHEAPEST_FIRST:
        if stock.get(tier, 0) >= needed:
            return tier
    return max(_BELT_TIERS_CHEAPEST_FIRST, key=lambda tier: stock.get(tier, 0))


def transport_grace_seconds(belt_type: str, belt_tiles: int) -> float:
    """Bounded machine-health grace including the first item's belt transit."""
    return _STUCK_GRACE_SECONDS + transit_seconds(belt_type, belt_tiles) * _TRANSIT_SAFETY


def _report_intake_ceiling(
    recipe: str, ingredient: str, demand: float, ceiling: float,
    carrier: str, emit: Callable[[str], None],
) -> None:
    """Say whether the INTAKE can carry what this line wants to consume.

    An under-used line has two possible causes and they need opposite fixes:
    the source produces too little, or the link cannot carry what the source
    already makes. Only the second is visible from here, so it is named here --
    leaving upstream output as the remaining explanation when this link is not
    the binding constraint. Neither is a fault; both are capacity signals.
    """
    if demand > ceiling:
        emit(f"    CAPACITY: {ingredient} intake is {carrier}-limited -- {recipe} wants "
             f"{demand:.2f}/s but this link carries {ceiling:.2f}/s; raise the link tier "
             "to use the machines already built")
    else:
        emit(f"    {ingredient} intake heads {demand:.2f}/s against a {ceiling:.2f}/s link "
             "ceiling -- if this line under-runs, upstream output is the constraint")


def logistic_grace_seconds(
    client: RconClient, force: str, source_position: Point, feed_position: Point,
    demand: float, machine_count: int,
) -> tuple[float, float]:
    """Machine-health grace for a BOT-served link: (grace, estimated delivery).

    Belt links had a transit model and bot links had none -- they returned a
    flat 20s regardless of how far the provider was or how fast the upstream
    could actually supply. Two terms matter and neither is a constant:

    * flight: a bot flies to the provider and back to the requester, so the
      round trip is charged, at the force's real researched robot speed.
    * fill: the first delivery cannot outrun the source producing the goods.
      A freshly built mine starts empty, so supplying one item to each machine
      takes machine_count/demand seconds even with idle bots to spare.

    Being generous here costs nothing when a stage is healthy -- the health poll
    exits as soon as every machine is alive -- and only delays reporting a feed
    that is genuinely dead.
    """
    speed = live_base.logistic_robot_speed(client, force)
    flight = 2 * math.dist(source_position, feed_position) / speed if speed > 0 else 0.0
    fill = machine_count / demand if demand > 0 else 0.0
    return _STUCK_GRACE_SECONDS + (flight + fill) * _TRANSIT_SAFETY, flight + fill


def _committed_lab_tiles(surface: str, force: str, endpoints: Sequence[Point]) -> set[tuple[int, int]]:
    """ops_science_commissioning: keep ordinary belts out of a built lab's reserved lanes.

    A steam coal belt laid through them blocked green and blue for good (compact 206185).
    A route that starts or ends inside the claim is the lab's own business.
    """
    config = session_config.active_session_config()
    if not (config and getattr(config, "science_commissioning", False)):
        return set()
    from orchestrator.research_operations import committed_lab_reservation_tiles

    claim = committed_lab_reservation_tiles(surface, force)
    return set() if any((math.floor(x), math.floor(y)) in claim for x, y in endpoints) else claim


def _survey_belt_route(
    client: RconClient, surface: str, force: str, ingredient: str,
    source_position: Point, feed_position: Point, *, reuse_existing: bool,
    additional_blocked: set[tuple[int, int]] | None, upstream_shift: int,
    destination_is_belt: bool, destination_belt_direction: str,
    planned_belt_source: Point | None,
    allow_chest_source_to_belt: bool = False,
    through_flow_direction: str | None = None,
    owned_transport_tiles: set[tuple[int, int]] | None = None,
    use_chest_source: bool = False,
) -> tuple[Point | None, Point, set[tuple[int, int]], str, str]:
    """Survey the exact source/endpoint geometry before pricing belt tiers."""
    belt_source = None if use_chest_source else _through_belt_source(
        client, surface, ingredient, source_position,
        upstream_shift=upstream_shift,
    ) or planned_belt_source
    if (
        destination_is_belt
        and belt_source is None
        and not allow_chest_source_to_belt
    ):
        raise StuckError(
            f"{ingredient} refinery feed requires an existing source belt at "
            f"{source_position}; refusing a chest/inserter side-feed"
        )
    route_source = belt_source or source_position
    planned_handoff = belt_source == planned_belt_source
    # A raw exit describes a belt that STANDS at the through source, or one
    # this transaction is about to lay. East-flow collector heads report the
    # empty tile past the head as the through source on re-plans; reading that
    # phantom as a west-flow terminal drove the haul backwards into the head
    # belt, and the route died on a corner it could never own (live run of
    # 2026-08-24 14:12).
    source_entity = live_base.entity_at(client, surface, route_source)
    through_belt_stands = _entity_or_ghost_is(source_entity, "transport-belt")
    low = (min(route_source[0], feed_position[0]) - _BRIDGE_SURVEY_MARGIN,
           min(route_source[1], feed_position[1]) - _BRIDGE_SURVEY_MARGIN)
    high = (max(route_source[0], feed_position[0]) + _BRIDGE_SURVEY_MARGIN,
            max(route_source[1], feed_position[1]) + _BRIDGE_SURVEY_MARGIN)
    blocked = live_base.occupied_tiles(client, surface, low, high)
    blocked |= additional_blocked or set()
    blocked |= _committed_lab_tiles(surface, force, (source_position, route_source, feed_position))
    # Chest-to-chest only: belt continuations and destination belts keep
    # their own inflow rules. The reservation reaches side choice and the
    # alternate sides through `blocked`.
    if belt_source is None and not destination_is_belt and hasattr(client, "command"):
        blocked |= _foreign_belt_inlets(client, surface, low, high)
    # A belt endpoint owns its tile, so a continuing bridge may connect on it.
    # A CHEST source attaches beside itself (+1 inserter, +2 belt) and its tile
    # must stay an obstacle: releasing it let a route thread belts straight
    # over the provider chest and die on execution against real infrastructure
    # (live run of 2026-08-24 18:47, iron plate to the promoted pipe line).
    if belt_source is not None:
        blocked -= {
            (math.floor(route_source[0]), math.floor(route_source[1])),
        }
    blocked -= {
        (math.floor(feed_position[0]), math.floor(feed_position[1])),
    }
    direction = _toward(route_source, feed_position)
    raw_exit = (
        _raw_belt_exit_direction(ingredient, route_source, source_position)
        if (
            belt_source is not None and destination_is_belt
            and (through_belt_stands or planned_handoff)
        ) else None
    )
    raw_exit_tile = (
        (math.floor(route_source[0] + DIRECTION_VECTORS[raw_exit][0]),
         math.floor(route_source[1] + DIRECTION_VECTORS[raw_exit][1]))
        if raw_exit is not None else None
    )
    # An already built raw terminal keeps its surveyed handoff direction and
    # fails closed if that route cannot work. A freshly planned terminal may
    # choose another clear side rather than force a tunnel corner. When the
    # caller states the collector's flow, that flow IS the exit: the position
    # heuristic reads a planned east-flow head as a west-flow terminal and
    # drove the haul backwards into the head ghost while the row was still
    # unbuilt (live run of 2026-08-24 16:24, stone refinery feed).
    if through_flow_direction is not None:
        flow_tile = (
            math.floor(route_source[0] + DIRECTION_VECTORS[through_flow_direction][0]),
            math.floor(route_source[1] + DIRECTION_VECTORS[through_flow_direction][1]),
        )
        exit_direction = (
            through_flow_direction if flow_tile not in blocked else None
        ) or _clear_side(route_source, direction, blocked)
    else:
        exit_direction = (
            raw_exit
            if raw_exit is not None and (
                not planned_handoff or raw_exit_tile not in blocked
            )
            else None
        ) or _clear_side(route_source, direction, blocked)
    if source_entity and source_entity.get("type") == "transport-belt" and hasattr(client, "command"):
        # A live output belt is an immutable interface, including plate
        # side taps feeding conversion chests. Never turn it toward the target.
        observed_exit = live_base.transport_belt_direction_at(client, surface, route_source)
        if observed_exit not in DIRECTION_VECTORS:
            raise StuckError(f"Cannot observe output belt direction at {route_source}")
        exit_direction = observed_exit
    entry_direction = _clear_side(feed_position, opposite(direction), blocked)
    if destination_is_belt:
        _release_owned_destination_approach(
            client, surface, feed_position, blocked,
            destination_belt_direction, owned_transport_tiles,
        )
        try:
            entry_direction = _direct_belt_entry(
                feed_position, blocked, destination_belt_direction,
            )
        except StuckError:
            _defer_direct_belt_approach(
                client, surface, feed_position, blocked,
                destination_belt_direction, reserved=additional_blocked,
            )
    if entry_direction is None:
        raise StuckError(
            f"{ingredient} cannot reach its feed endpoint at {feed_position}: "
            "every side of it is already occupied, so no inserter and belt "
            "pair fits. Building anyway would place belt on top of whatever "
            "is standing there."
        )
    if exit_direction is None:
        raise StuckError(
            f"{ingredient} cannot leave its source at {route_source}: every "
            "side of it is already occupied."
        )
    return belt_source, route_source, blocked, entry_direction, exit_direction


def _foreign_belt_inlets(
    client: RconClient, surface: str, low: Point, high: Point,
) -> set[tuple[int, int]]:
    """Surface tiles a standing or ghost belt end already discharges onto.

    A chest-to-chest bridge continues no belt, so every such tile is a foreign
    inlet: a new belt there carries that belt's items to the destination. W14
    control 153 ran a westbound bridge under two southbound iron endpoints and
    filled an advanced-circuit chest with iron. As obstacles the solver can
    detour or tunnel past them. One snapshot, one tile wider than the blocked
    survey so an edge belt pointing inward is seen.
    """
    occupants = live_base.transport_occupancy_snapshot(
        client, surface, (low[0] - 1, low[1] - 1), (high[0] + 1, high[1] + 1),
    ).occupancy.occupants
    return {tile for tile, _heading in belt_discharges(occupants)}


def _route_belt_actions(
    client: RconClient, surface: str, ingredient: str,
    source_position: Point, feed_position: Point, belt_source: Point | None,
    route_source: Point, blocked: set[tuple[int, int]], entry_direction: str,
    exit_direction: str, tier: str, max_belt_route_tiles: int | None,
    destination_is_belt: bool, destination_belt_direction: str,
) -> list[dict]:
    """Generate one route tier after geometry has passed the fail-closed survey."""
    if belt_source is not None and destination_is_belt:
        actions = bridge_belt_to_belt(
            belt_source, feed_position, entry_direction=entry_direction,
            belt_type=tier, blocked_tiles=blocked,
            max_route_tiles=max_belt_route_tiles,
            destination_direction=destination_belt_direction,
            exit_direction=exit_direction,
        )
        return _replace_existing_source_belt(
            client, surface, belt_source, actions,
        )
    if belt_source is not None:
        actions = bridge_belt_to_chest(
            belt_source, feed_position, entry_direction=entry_direction,
            belt_type=tier, inserter_type=_DEFAULT_INSERTER,
            blocked_tiles=blocked, max_route_tiles=max_belt_route_tiles,
            exit_direction=exit_direction,
        )
        return _replace_existing_source_belt(
            client, surface, belt_source, actions,
        )
    if destination_is_belt:
        return bridge_chest_to_belt(
            source_position, feed_position,
            exit_direction=exit_direction, entry_direction=entry_direction,
            belt_type=tier, inserter_type=_DEFAULT_INSERTER,
            blocked_tiles=blocked, max_route_tiles=max_belt_route_tiles,
            destination_direction=destination_belt_direction,
        )
    actions = bridge_chest_to_chest(
        source_position, feed_position,
        exit_direction=exit_direction, entry_direction=entry_direction,
        belt_type=tier, inserter_type=_DEFAULT_INSERTER,
        blocked_tiles=blocked, max_route_tiles=max_belt_route_tiles,
        detour_check=_chest_detour_check(client, surface, route_source, feed_position),
    )
    # A shared mall source chest holds many items; only the routed ingredient
    # may be loaded onto this belt. The first action is the loading inserter.
    if actions and actions[0].get("entity", "").endswith("inserter"):
        actions[0]["inserter_filter"] = ingredient
    return actions


def _chest_detour_check(client, surface, route_source, feed_position):
    """Live refusal for a chest bridge's typed crossover, run only if one is planned.

    The blocked survey cannot see underground pairing, so tunnels are checked
    against native same-tier endpoints within twice reach; every action must
    also stay inside the area the blocked tiles were surveyed from.
    """
    margin = _BRIDGE_SURVEY_MARGIN
    low = (min(route_source[0], feed_position[0]) - margin, min(route_source[1], feed_position[1]) - margin)
    high = (max(route_source[0], feed_position[0]) + margin, max(route_source[1], feed_position[1]) + margin)

    def check(plan) -> str | None:
        outside = [
            a["position"] for a in plan.actions
            if not (low[0] <= a["position"]["x"] <= high[0] and low[1] <= a["position"]["y"] <= high[1])
        ]
        if outside:
            return f"action outside surveyed area at {outside[0]}"
        if not plan.underground_spans:
            return None
        added, _ = endpoints_from_actions(plan.actions)
        reach = 2 * plan.underground_reach
        xs = [e.tile[0] for e in added]
        ys = [e.tile[1] for e in added]
        snapshot = live_base.transport_occupancy_snapshot(
            client, surface, (min(xs) - reach, min(ys) - reach), (max(xs) + reach + 1, max(ys) + reach + 1),
        ).occupancy
        conflicts = snapshot.underground_pairing_conflicts(
            added, dict(plan.underground_spans), reach=plan.underground_reach,
        )
        return "; ".join(conflicts[:3]) or None

    return check


def _shorter_collector_turn(actions, head, handoff, feed, blocked, flow, entry, destination, tier, limit):
    """Compare perpendicular turns on the first empty tile after a new collector."""
    dx, dy = DIRECTION_VECTORS[flow]
    if (handoff != (head[0] + dx, head[1] + dy)
            or (feed[0] - handoff[0]) * dx + (feed[1] - handoff[1]) * dy >= 0
            or any(a["entity"] != tier for a in actions)):
        return actions
    def bends(route):
        directions = [flow, *(a["direction"] for a in route)]
        return sum(a != b for a, b in zip(directions, directions[1:]))

    obstacles = blocked | {(math.floor(head[0]), math.floor(head[1]))}
    for turn, (tx, ty) in DIRECTION_VECTORS.items():
        if tx * dx + ty * dy:
            continue
        try:
            candidate = bridge_belt_to_belt(
                handoff, feed, entry_direction=entry, exit_direction=turn,
                source_feed_direction=flow, destination_direction=destination,
                belt_type=tier, blocked_tiles=obstacles, max_route_tiles=limit,
            )
        except ValueError:
            continue
        if (len(candidate) < len(actions) and all(a["entity"] == tier for a in candidate)
                and bends(candidate) <= bends(actions)):
            actions = candidate
    return actions


_CHEST_TYPES = frozenset({"container", "logistic-container"})
_CLUTTER_REROUTES = 3  # Route-specific clutter avoidance rounds per side pair and tier.


def _is_own_chest(entity: dict | None, force: str) -> bool:
    """A built chest of `force`, or its ghost awaiting construction."""
    if not entity or entity.get("force") != force:
        return False
    if entity.get("type") in _CHEST_TYPES:
        return True
    return entity.get("type") == "entity-ghost" and entity.get("ghost_name", "").endswith("-chest")


def _alternate_chest_bridge(
    client: RconClient, surface: str, ingredient: str,
    source_position: Point, feed_position: Point, blocked: set[tuple[int, int]],
    exhausted: tuple[str, str], ordered: list[str], stock: dict[str, int],
    max_belt_route_tiles: int | None, required_belt_type: str | None,
    defer_required_tier_affordability: bool,
) -> tuple[tuple[list[dict], str] | None, list[list[str]]]:
    """Last choice for a chest-to-chest bridge whose surveyed sides cannot route.

    The survey picks one side per chest by heading; when every tier refuses that
    pair, the other free sides of the SAME two chests are still legal attach
    points (Wave 5 d749: east/south hit a loaded lane, east/west routed). Each
    remaining side pair is tried once per tier, shortest belt span first; caller
    reservations and the route limit carry through. A native placement check
    refuses a belt on a rock or tree, so a candidate re-routes around only the
    clutter tiles it actually crosses, a bounded number of times: blocking ALL
    clutter up front pushed d749 off its surveyed box (x=-63.5) into tiles no
    one had checked. A route leaving the surveyed box is refused as unverified.
    A legal route the base cannot fund surfaces its MaterialShortage.
    """
    margin = _BRIDGE_SURVEY_MARGIN
    low = (min(source_position[0], feed_position[0]) - margin,
           min(source_position[1], feed_position[1]) - margin)
    high = (max(source_position[0], feed_position[0]) + margin,
            max(source_position[1], feed_position[1]) + margin)
    clutter = live_base.occupied_tiles(client, surface, low, high, include_clutter=True)
    clutter.discard((math.floor(feed_position[0]), math.floor(feed_position[1])))

    def free_sides(chest: Point) -> list[str]:
        return [
            side for side, (vx, vy) in DIRECTION_VECTORS.items()
            if not {(math.floor(chest[0] + vx * step), math.floor(chest[1] + vy * step))
                    for step in (1, 2)} & (blocked | clutter)
        ]

    def route(exit_side: str, entry_side: str, tier: str) -> list[dict]:
        obstacles = set(blocked)
        for _ in range(_CLUTTER_REROUTES + 1):
            actions = _route_belt_actions(
                client, surface, ingredient, source_position, feed_position,
                None, source_position, obstacles, entry_side, exit_side, tier,
                max_belt_route_tiles, False, "east",
            )
            tiles = {
                (math.floor(a["position"]["x"]), math.floor(a["position"]["y"]))
                for a in actions if "position" in a
            }
            if any(not (low[0] <= x + 0.5 <= high[0] and low[1] <= y + 0.5 <= high[1])
                   for x, y in tiles):
                raise ValueError("alternate route leaves the surveyed area")
            if not tiles & clutter:
                return actions
            obstacles |= tiles & clutter
        raise ValueError("alternate route still crosses clutter")

    def span(pair: tuple[str, str]) -> float:
        (ex, ey), (nx, ny) = DIRECTION_VECTORS[pair[0]], DIRECTION_VECTORS[pair[1]]
        return (abs(source_position[0] + 2 * ex - feed_position[0] - 2 * nx)
                + abs(source_position[1] + 2 * ey - feed_position[1] - 2 * ny))

    pairs = sorted(
        (pair for pair in ((out, into) for out in free_sides(source_position)
                           for into in free_sides(feed_position)) if pair != exhausted),
        key=span,
    )
    attempted: list[list[str]] = []
    unfunded: dict[str, int] | None = None
    for exit_side, entry_side in pairs:
        attempted.append([exit_side, entry_side])
        for tier in ordered:
            try:
                actions = route(exit_side, entry_side, tier)
            except ValueError:
                continue
            if required_belt_type is None and tier == "transport-belt":
                actions = _mixed_belt_actions(actions, stock)
            required = plan_material_bill({"phases": [{"actions": actions}]})
            if all(stock.get(item, 0) >= count for item, count in required.items()) or (
                tier == required_belt_type and defer_required_tier_affordability
            ):
                return (actions, tier), attempted
            if unfunded is None:
                unfunded = required
    if unfunded is not None:
        raise MaterialShortage(f"belt bridge for {ingredient}", unfunded, stock)
    return None, attempted


def _plan_belt_transport(
    client: RconClient, surface: str, force: str, ingredient: str, source_position: Point,
    feed_position: Point, *, reuse_existing: bool, max_belt_route_tiles: int | None,
    additional_blocked: set[tuple[int, int]] | None = None,
    upstream_shift: int = 1, destination_is_belt: bool = False,
    reserved_transport_belts: int = 0,
    destination_belt_direction: str = "east",
    planned_belt_source: Point | None = None,
    allow_chest_source_to_belt: bool = False,
    through_flow_direction: str | None = None,
    required_belt_type: str | None = None,
    defer_required_tier_affordability: bool = False,
    owned_transport_tiles: set[tuple[int, int]] | None = None,
    use_chest_source: bool = False,
) -> tuple[list[dict], str, bool]:
    """Choose the first affordable legal tier after one shared geometry survey."""
    belt_source, route_source, blocked, entry_direction, exit_direction = (
        _survey_belt_route(
            client, surface, force, ingredient, source_position, feed_position,
            reuse_existing=reuse_existing, additional_blocked=additional_blocked,
            upstream_shift=upstream_shift, destination_is_belt=destination_is_belt,
            destination_belt_direction=destination_belt_direction,
            planned_belt_source=planned_belt_source,
            allow_chest_source_to_belt=allow_chest_source_to_belt,
            through_flow_direction=through_flow_direction,
            owned_transport_tiles=owned_transport_tiles,
            use_chest_source=use_chest_source,
        )
    )
    span = int(abs(route_source[0] - feed_position[0])
               + abs(route_source[1] - feed_position[1])) + 4
    stock = dict(live_base.available_items(client, surface, force))
    if reserved_transport_belts:
        stock["transport-belt"] = max(
            0, stock.get("transport-belt", 0) - reserved_transport_belts,
        )
    tier_order = _route_belt_tiers(destination_is_belt)
    if required_belt_type is not None:
        if (required_belt_type not in tier_order
                and not (defer_required_tier_affordability and required_belt_type in BELT_TIERS)):
            raise ValueError(
                f"{required_belt_type} is not a supported belt tier for this route"
            )
        ordered = [required_belt_type]
    else:
        preferred = _choose_route_belt_tier(
            stock, span, destination_is_belt=destination_is_belt,
        )
        ordered = [preferred] + [tier for tier in tier_order if tier != preferred]
    shortfalls: list[str] = []
    requirements: dict[str, dict[str, int]] = {}
    route_error: ValueError | None = None
    for tier in ordered:
        try:
            actions = _route_belt_actions(
                client, surface, ingredient, source_position, feed_position,
                belt_source, route_source, blocked, entry_direction,
                exit_direction, tier, max_belt_route_tiles,
                destination_is_belt, destination_belt_direction,
            )
        except ValueError as error:
            route_error = error
            continue
        if (destination_is_belt and belt_source is not None and belt_source == planned_belt_source
                and through_flow_direction == exit_direction and exit_direction is not None
                and live_base.entity_at(client, surface, belt_source) is None):
            actions = _shorter_collector_turn(
                actions, source_position, belt_source, feed_position, blocked, exit_direction,
                entry_direction, destination_belt_direction, tier, max_belt_route_tiles,
            )
        if required_belt_type is None and tier == "transport-belt":
            actions = _mixed_belt_actions(actions, stock)
        if belt_source is not None and len(actions) > 1:
            source_entity = live_base.entity_at(client, surface, belt_source)
            if _entity_or_ghost_is(source_entity, "transport-belt"):
                existing_tier = source_entity.get("ghost_name") or source_entity.get("name")
                if existing_tier in BELT_TIERS and existing_tier != tier:
                    actions = [
                        action for action in actions
                        if not (
                            action.get("action_type") in {"place_ghost", "place_entity"}
                            and action.get("entity") in BELT_TIERS
                            and (action["position"]["x"], action["position"]["y"]) == belt_source
                        )
                    ]
        required = plan_material_bill({"phases": [{"actions": actions}]})
        short = {
            item: count - stock.get(item, 0)
            for item, count in required.items()
            if stock.get(item, 0) < count
        }
        if not short or (
            tier == required_belt_type and defer_required_tier_affordability
        ):
            return actions, tier, belt_source is not None
        requirements[tier] = required
        shortfalls.append(
            f"{tier} route short " + ", ".join(
                f"{item} by {missing}" for item, missing in sorted(short.items())
            )
        )
    if not shortfalls and route_error is not None:
        alternates: list[list[str]] = []
        if (
            belt_source is None and not destination_is_belt
            and _is_own_chest(live_base.entity_at(client, surface, source_position), force)
            and _is_own_chest(live_base.entity_at(client, surface, feed_position), force)
        ):
            found, alternates = _alternate_chest_bridge(
                client, surface, ingredient, source_position, feed_position, blocked,
                (exit_direction, entry_direction), ordered, stock, max_belt_route_tiles,
                required_belt_type, defer_required_tier_affordability,
            )
            if found is not None:
                return found[0], found[1], False
        # An occupied continuation does not invalidate the provider itself.
        # Try exporting on a free side, leaving the live tap and belt intact.
        if (
            not use_chest_source and belt_source is not None
            and (not destination_is_belt or allow_chest_source_to_belt)
            and planned_belt_source is None
        ):
            provider = live_base.entity_at(client, surface, source_position)
            if provider and provider.get("force") == force and provider.get("type") in {
                "container", "logistic-container",
            }:
                try:
                    return _plan_belt_transport(
                        client, surface, force, ingredient, source_position, feed_position,
                        reuse_existing=reuse_existing, max_belt_route_tiles=max_belt_route_tiles,
                        additional_blocked=additional_blocked,
                        destination_is_belt=destination_is_belt,
                        destination_belt_direction=destination_belt_direction,
                        allow_chest_source_to_belt=allow_chest_source_to_belt,
                        reserved_transport_belts=reserved_transport_belts,
                        required_belt_type=required_belt_type,
                        defer_required_tier_affordability=defer_required_tier_affordability,
                        use_chest_source=True,
                    )
                except StuckError:
                    pass  # Keep the original continuation's diagnostic.
        raise StuckError(
            f"no belt route is available for this bridge: {route_error}",
            code="belt_bridge_unroutable",
            details={
                "ingredient": ingredient,
                "source_position": [source_position[0], source_position[1]],
                "feed_position": [feed_position[0], feed_position[1]],
                "route_source": [route_source[0], route_source[1]],
                "entry_direction": entry_direction,
                "exit_direction": exit_direction,
                "destination_is_belt": destination_is_belt,
                "destination_belt_direction": destination_belt_direction,
                "tiers_attempted": list(ordered),
                "belt_source": list(belt_source) if belt_source is not None else None,
                "max_route_tiles": max_belt_route_tiles,
                "planner_error": str(route_error),
                **({"alternate_sides_attempted": alternates} if alternates else {}),
            },
        ) from route_error
    for tier in ordered:
        if tier in requirements:
            raise MaterialShortage(
                f"belt bridge for {ingredient}", requirements[tier], stock,
            )
    raise StuckError(
        "no belt tier can be afforded for this bridge -- " + "; ".join(shortfalls)
    )

def preflight_ingredient_transport(
    client: RconClient, surface: str, force: str, recipe: str, ingredient: str,
    source_position: Point, feed_position: Point, machine_count: int, *,
    max_belt_route_tiles: int | None = None,
    additional_blocked: set[tuple[int, int]] | None = None,
    mode: str | None = None,
    upstream_shift: int = 1,
    destination_is_belt: bool = False,
    destination_belt_direction: str = "east",
    allow_chest_source_to_belt: bool = False,
) -> None:
    """Reject an illegal belt route before its destination stage is submitted."""
    if (mode or _transport_mode(recipe, ingredient, machine_count)) == "logistic":
        return
    _plan_belt_transport(
        client, surface, force, ingredient, source_position, feed_position,
        reuse_existing=False, max_belt_route_tiles=max_belt_route_tiles,
        additional_blocked=additional_blocked,
        upstream_shift=upstream_shift, destination_is_belt=destination_is_belt,
        destination_belt_direction=destination_belt_direction,
        allow_chest_source_to_belt=allow_chest_source_to_belt,
        )


def relocate_blocking_poles(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    source_position: Point, feed_position: Point, emit: Callable[[str], None],
) -> int:
    """Nudge aside any pole standing on the corridor, and report how many moved.

    A pole is the one obstacle worth moving rather than routing around: it is a
    one-tile entity whose job is to stand *somewhere* in a supply area, not on
    one exact tile. Everything else on a route -- a machine, a chest, a drill --
    is where it is for a reason.

    A pole only moves when the new position still covers every consumer it was
    powering AND still reaches every pole it was wired to. If no such position
    exists it stays, and the caller routes around it as before.
    """
    corridor = corridor_tiles(source_position, feed_position)
    area = (
        (min(source_position[0], feed_position[0]) - 2,
         min(source_position[1], feed_position[1]) - 2),
        (max(source_position[0], feed_position[0]) + 2,
         max(source_position[1], feed_position[1]) + 2),
    )
    standing = [
        (name, position)
        for name, position in live_base.poles_in_area(client, surface, area)
        if (math.floor(position[0]), math.floor(position[1])) in corridor
    ]
    if not standing:
        return 0
    blocked = live_base.occupied_tiles(client, surface, *area)
    moves = []
    for name, position in standing:
        context = live_base.pole_context(client, surface, position)
        if context is None:
            continue
        move = choose_pole_move(
            name, position,
            supplied=context["supplied"], neighbours=context["neighbours"],
            blocked=blocked, keep_clear=corridor,
        )
        if move is None:
            emit(
                f"  POLE STAYS: {name} at {position} blocks the route but cannot "
                "move without dropping something off the network -- routing around"
            )
            continue
        emit(
            f"  POLE MOVED: {name} {position} -> {move.new} to clear the belt "
            f"route ({move.tiles:.0f} tile(s); supply and wiring preserved)"
        )
        moves.append(move)
    if not moves:
        return 0
    placement, retirement = staged_relocation_plans(moves)
    for plan in (placement, retirement):
        plan["surface"], plan["force"] = surface, force
    _submit(
        client, bridge, surface, placement, "place_relocated_poles", emit,
    )
    _submit(
        client, bridge, surface, retirement, "retire_relocated_poles", emit,
    )
    return len(moves)


def ensure_ingredient_transport(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    recipe: str, ingredient: str, source_position: Point, feed_position: Point,
    machine_count: int, emit: Callable[[str], None], *, reuse_existing: bool = False,
    max_belt_route_tiles: int | None = None,
    mode: str | None = None,
    upstream_shift: int = 1,
    destination_is_belt: bool = False,
    destination_belt_direction: str = "east",
    allow_chest_source_to_belt: bool = False,
    defer_wait: bool = False,
) -> float:
    """Idempotently ensure one declared source-to-feed link."""
    demand = _ingredient_demand(recipe, ingredient, machine_count)
    if (mode or _transport_mode(recipe, ingredient, machine_count)) == "logistic":
        grace, delivery = logistic_grace_seconds(
            client, force, source_position, feed_position, demand, machine_count,
        )
        emit(f"  {recipe}: {ingredient} by logistic bots "
             f"({demand:.2f}/s, provider at {source_position})")
        emit(f"    {ingredient}: first delivery in ~{delivery:.0f}s "
             f"(bot round trip plus source ramp-up)")
        _report_intake_ceiling(recipe, ingredient, demand, _BOT_THROUGHPUT_LIMIT,
                               "logistic bots", emit)
        return grace

    # State the ACTUAL reason. This used to assert the demand exceeded the bot
    # limit on every belt route, including ones a caller forced -- so the log
    # read "0.30/s exceeds the 3.0/s bot limit", which is plainly false and hid
    # why a trickle was getting a belt corridor.
    reason = (
        f"{demand:.2f}/s exceeds the {_BOT_THROUGHPUT_LIMIT}/s bot limit"
        if demand > _BOT_THROUGHPUT_LIMIT
        else f"belt transport was requested for this link; {demand:.2f}/s would "
             f"fit inside the {_BOT_THROUGHPUT_LIMIT}/s bot limit"
    )
    emit(f"  {recipe}: {ingredient} needs a belt ({reason})")
    try:
        actions, belt_type, uses_belt_source = _plan_belt_transport(
            client, surface, force, ingredient, source_position, feed_position,
            reuse_existing=reuse_existing, max_belt_route_tiles=max_belt_route_tiles,
            upstream_shift=upstream_shift, destination_is_belt=destination_is_belt,
            destination_belt_direction=destination_belt_direction,
            allow_chest_source_to_belt=allow_chest_source_to_belt,
        )
    except StuckError as blocked_route:
        # Before giving up, check whether what is in the way is merely a pole.
        emit(f"  ROUTE BLOCKED: {blocked_route}")
        if not relocate_blocking_poles(
            client, bridge, surface, force, source_position, feed_position, emit,
        ):
            raise
        actions, belt_type, uses_belt_source = _plan_belt_transport(
            client, surface, force, ingredient, source_position, feed_position,
            reuse_existing=reuse_existing, max_belt_route_tiles=max_belt_route_tiles,
            upstream_shift=upstream_shift, destination_is_belt=destination_is_belt,
            destination_belt_direction=destination_belt_direction,
            allow_chest_source_to_belt=allow_chest_source_to_belt,
        )
    if uses_belt_source:
        emit(f"  {recipe}: {ingredient} continues from its production belt")
    plan = {
        "phases": [{"name": f"bridge_{ingredient}_to_{recipe}", "actions": actions}],
        "surface": surface, "force": force,
    }
    _submit(
        client, bridge, surface, plan, f"bridge_{ingredient}_to_{recipe}", emit,
        require_funded=True, **({"defer_infrastructure_wait": True} if defer_wait else {}),
    )
    belt_tiles = sum(1 for action in actions if "transport-belt" in action["entity"])
    grace = transport_grace_seconds(belt_type, belt_tiles)
    emit(f"    {ingredient}: {belt_tiles} belt tiles, first item arrives in "
         f"~{transit_seconds(belt_type, belt_tiles):.0f}s")
    _report_intake_ceiling(recipe, ingredient, demand, float(BELT_TIERS[belt_type]),
                           belt_type, emit)
    if defer_wait:
        return grace
    area = (
        (min(source_position[0], feed_position[0]) - 5,
         min(source_position[1], feed_position[1]) - 5),
        (max(source_position[0], feed_position[0]) + 5,
         max(source_position[1], feed_position[1]) + 5),
    )
    # Long bridges can have a quiet construction plateau while robots queue behind
    # earlier ghosts. Honor the route grace before declaring the bridge stalled.
    remaining = _wait_for_ghosts(
        client, surface, force, area,
        timeout_seconds=max(180.0, grace + 30.0),
        minimum_wait_seconds=grace,
    )
    if remaining:
        raise StuckError(
            f"{ingredient} transport to {recipe} still has {remaining} "
            "unbuilt ghosts after settling"
        )
    # A bridge is belt plus two INSERTERS, and an inserter is the one part of it
    # that needs power. The chest it loads from often sits outside every pole's
    # supply area -- nothing guarantees an upstream stage's output chest is
    # within reach of a pole -- so the bridge builds perfectly, the source
    # inserter never swings, and the belt stays empty for the full transit
    # window. The symptom is indistinguishable from a slow belt, which is
    # exactly why it has to be checked rather than waited out.
    for position in live_base.unpowered_entities(client, surface, area):
        emit(f"    bridge entity at {position} has no power -- connecting it")
        if not extend_power(client, bridge, surface, force, position, emit):
            raise StuckError(
                f"{ingredient} transport to {recipe} has an unpowered entity at "
                f"{position} that cannot be reached by a pole chain from any "
                "generating network"
            )
    return grace

def _swap_infinity_chests(
    plan: dict, modes: dict[str, str], *, request_count: int = _LOGISTIC_REQUEST,
) -> dict[str, Point]:
    """Replace infinity feeders with steel chests for belts or requesters for bots.

    Return the feed chest position for each ingredient.
    """
    positions: dict[str, Point] = {}
    for phase in plan["phases"]:
        for action in phase["actions"]:
            if action.get("entity") == "infinity-chest":
                ingredient = action.pop("infinity_filter")
                if modes.get(ingredient) == "belt":
                    # Chest-backed belt feeds use a plain chest to keep their
                    # construction bill independent of requester technology.
                    action["entity"] = "steel-chest"
                else:
                    action["entity"] = "requester-chest"
                    action["logistic_request"] = {"name": ingredient, "count": request_count}
                positions[ingredient] = (action["position"]["x"], action["position"]["y"])
    return positions


def _direct_single_belt_feed(
    plan: dict, ingredient: str, flow_direction: str = "east",
) -> Point:
    """Remove a single-ingredient feed chest and expose the upstream belt end."""
    if flow_direction not in {"north", "east", "south", "west"}:
        raise ValueError("Direct belt feed direction must be cardinal")
    chests = [
        action for phase in plan["phases"] for action in phase["actions"]
        if action.get("entity") == "infinity-chest"
        and action.get("infinity_filter") == ingredient
    ]
    if not chests:
        raise StuckError(f"{ingredient} line has no deterministic feed endpoint")
    belt_positions: list[Point] = []
    for chest in chests:
        cx, cy = chest["position"]["x"], chest["position"]["y"]
        for phase in plan["phases"]:
            phase["actions"] = [
                action for action in phase["actions"]
                if action is not chest and not (
                    action.get("entity", "").endswith("inserter")
                    and abs(action["position"]["x"] - cx)
                    + abs(action["position"]["y"] - cy) == 1
                )
            ]
        belt_positions.extend(
            (action["position"]["x"], action["position"]["y"])
            for phase in plan["phases"] for action in phase["actions"]
            if "transport-belt" in action.get("entity", "")
            and abs(action["position"]["x"] - cx)
            + abs(action["position"]["y"] - cy) == 2
        )
    if not belt_positions:
        raise StuckError(f"{ingredient} feed chest has no adjacent input belt")
    vector = {
        "north": (0, -1), "east": (1, 0),
        "south": (0, 1), "west": (-1, 0),
    }[flow_direction]
    return min(
        belt_positions,
        key=lambda point: point[0] * vector[0] + point[1] * vector[1],
    )

def terminal_provider_limit(item: str, stock_target: int) -> dict:
    """Size a passive provider's inventory bar for a requested item buffer."""
    return {"name": item, "count": max(1, stock_target),
            "minimum_stacks_by_group": dict.fromkeys(("production", "logistics", "intermediate-products"), 1)}


def _publish_output_chest(
    plan: dict, limit: int | None = None, *, inventory_limit: dict | None = None,
) -> None:
    """Make a stage's collection chest a passive provider, so its product is
    visible to the logistic network and can be requested by downstream stages
    (and by construction bots for building material).

    ``limit`` publishes only the first N chests, which are the terminal
    collectors in planner order. The caller chooses which collectors exist
    and can set a stock bar on the published provider.
    """
    published = 0
    for phase in plan["phases"]:
        for action in phase["actions"]:
            if action.get("entity") != "steel-chest":
                continue
            if limit is not None and published >= limit:
                continue
            action["entity"] = "passive-provider-chest"
            if inventory_limit is not None:
                # _submit places this as a ghost and configures the bar only
                # after the matching live inventory has been constructed.
                action["action_type"] = "place_entity"
                action["inventory_limit"] = dict(inventory_limit)
            published += 1


def belt_discharges(occupants):
    """Tiles receiving surface items, including the two lanes of a splitter."""
    for occupant in occupants:
        if occupant.direction not in DIRECTION_VECTORS or not occupant.name:
            continue
        if (
            occupant.name.endswith(("transport-belt", "splitter"))
            or occupant.name.endswith("underground-belt")
            and occupant.underground_type != "input"
        ):
            dx, dy = DIRECTION_VECTORS[occupant.direction]
            for x, y in occupant.tiles:
                yield (int(x + dx), int(y + dy)), occupant.direction


def _underground_conflicts(spans, occupants, reach):
    """New entrances and exits must not steal a same-tier, same-heading underground pair."""
    old = {
        (tile, o.direction): o.underground_type
        for o in occupants
        if o.name == "underground-belt" and o.direction in DIRECTION_VECTORS
        for tile in o.tiles
    }
    conflicts = set()
    for start, end in spans:
        heading = _toward(start, end)
        dx, dy = DIRECTION_VECTORS[heading]
        for pos, sign, role in ((start, 1, "output"), (end, -1, "input")):
            # The new pair must see each other before a compatible old endpoint.
            for distance in range(1, int(math.dist(start, end))):
                peer = (int(pos[0] + sign * dx * distance), int(pos[1] + sign * dy * distance))
                if (peer, heading) in old and old[peer, heading] in {None, role}:
                    conflicts.add(pos)
                    break
            # Conversely an existing endpoint must already have a nearer, compatible
            # partner before the new one. Ghosts without a known role are ambiguous.
            for distance in range(1, reach + 1):
                peer = (int(pos[0] + sign * dx * distance), int(pos[1] + sign * dy * distance))
                if (peer, heading) not in old:
                    continue
                if old[peer, heading] in {None, role}:
                    conflicts.add(pos)
                break
    return conflicts


def _science_belt_alternative_limits(client, surface, owner, reserved_plan, route):
    """Bill limits for one useful detour, or None to keep the preferred link."""
    config = session_config.active_session_config()
    if config is None or not config.science_belt_budget or not route.underground_spans:
        return None

    from orchestrator.construction_coverage import _owner_construction_stock
    from planners.research_labs import LAB_GRID_PHASE

    phases = reserved_plan.get("phases", ())
    # Only these callers supply the actual packet. Other links may carry
    # hypothetical future lanes or be revalidating a persisted, immutable feed.
    if not phases or phases[0].get("name") not in {"row", LAB_GRID_PHASE}:
        return None
    underground = sum(a["entity"] == "underground-belt" for a in route.actions)
    if not underground:
        return None
    force = reserved_plan.get("force", "player")
    # Charge all pending ghosts once, then debit only unplaced work below.
    stock = _owner_construction_stock(client, surface, force, (), owner)
    if not stock or not stock.get("transport-belt"):
        return None
    if phases[0]["name"] == LAB_GRID_PHASE:
        # Grid extensions carry installed feeders forward in their plan.
        try:
            bill = live_base.plan_construction_status(client, surface, force, reserved_plan)["unplaced"]
        except (RuntimeError, OSError, ValueError):
            return None
    else:
        # The new row and earlier feeds are purchases, not the spatial claims.
        bill = plan_material_bill({"phases": [p for p in phases if p.get("name") != "other_claims"]})
    surface_left = stock["transport-belt"] - bill.get("transport-belt", 0)
    if surface_left <= 0 or underground + bill.get("underground-belt", 0) <= stock.get("underground-belt", 0):
        return None
    # Save at least one pair without creating a surface shortage. Unavoidable
    # crossings can still require supply; the funded submission gate owns that wait.
    return {"transport-belt": surface_left, "underground-belt": underground - 2}


def plan_new_belt_link(client, surface, *, source, source_heading, destination, heading, owner, reserved_plan,
                       reserved_tiles=(), max_search_nodes=12000, allow_source_turn=False,
                       allow_destination_turn=False, surface_budget=None):
    """Continue an owned belt using only new tiles and a fixed outlet heading."""
    from planners.belt_bridge import RouteFailure, plan_belt_route
    from planners.plan_validation import actions, entity_footprint_tiles
    from planners.transport_occupancy import Occupant, RouteOccupancy

    from planners.research_labs import BELT_LAB_PHASE, LAB_GRID_PHASE

    phases = reserved_plan.get("phases")
    lab_link = bool(phases) and phases[0].get("name") in {BELT_LAB_PHASE, LAB_GRID_PHASE}
    # Lab feeds may need a wider detour than the default survey allows. Retry
    # once with a doubled, freshly surveyed margin after every normal attempt
    # proves no legal route; every guard below still applies.
    margins = (18, 36) if lab_link else (18,)
    reach = live_base.belt_underground_reach(client, "underground-belt")

    focus = {}  # Record only the first switch to weighted A* for this link.

    def search(occupancy, parameters, attempt):
        # The observer stays out of ``parameters`` so search-limit evidence replays unchanged.
        observer = {}
        if parameters.get("focus_after_half") and not focus:
            observer["focus_observer"] = lambda expanded: focus.update(
                owner=owner, source=source, destination=destination, attempt=attempt,
                max_search_nodes=parameters["max_search_nodes"], expanded=expanded)
        route = plan_belt_route(source, destination, occupancy=occupancy, **parameters, **observer)
        if isinstance(route, RouteFailure) and route.reason == "search_limit":
            operation_facts.record_first(
                belt_route_evidence.SEARCH_LIMIT_FACT,
                lambda: belt_route_evidence.search_limit_fact(
                    surface, source, destination, attempt, parameters, occupancy, route.detail),
            )
        if observer and focus:
            focus["result"] = route.reason if isinstance(route, RouteFailure) else "route"
            operation_facts.record("science_route_focus", **focus)
        return route

    def in_survey(route):
        return all(west < x < east and north < y < south for x, y in route.route_tiles)

    search_options = {}
    config = session_config.active_session_config()
    if config and phases:
        phase = phases[0].get("name")
        if ((config.science_route_focus and phase in {"row", BELT_LAB_PHASE, LAB_GRID_PHASE})
                or (phase == "row" and getattr(config, "science_packet_forecast", False)
                    and config.roboport_area_planning)):
            search_options["focus_after_half"] = True
    if surface_budget is not None:
        search_options.update(surface_only=True, max_actions=surface_budget)
    failure = "no route preserves nearby underground pairs"
    for margin in margins:
        if margin != margins[0]:
            operation_facts.record("lab_link_resurvey", owner=owner, source=source, destination=destination,
                                   margin=margin)
        # The planner may detour. Keep its whole search within surveyed terrain.
        west = math.floor(min(source[0], destination[0])) - margin
        north = math.floor(min(source[1], destination[1])) - margin
        east = math.ceil(max(source[0], destination[0])) + margin
        south = math.ceil(max(source[1], destination[1])) + margin
        occupants = list(
            live_base.transport_occupancy_snapshot(
                client,
                surface,
                (west, north),
                (east + 1, south + 1),
            ).occupancy.occupants
        )
        for a in actions(reserved_plan):
            occupants.append(
                Occupant(
                    "pending_plan",
                    entity_footprint_tiles(a),
                    name=a["entity"],
                    direction=a.get("direction"),
                    underground_type=a.get("underground_type"),
                )
            )
        if reserved_tiles:
            occupants.append(Occupant("terrain", frozenset(reserved_tiles)))
        perimeter = {(x, y) for x in range(west, east + 1) for y in (north, south)}
        perimeter.update((x, y) for y in range(north, south + 1) for x in (west, east))
        occupants.append(Occupant("terrain", frozenset(perimeter)))
        # Unclaimed belt ends must not side-load another product onto this route.
        # Only the explicitly continued belt may deliver to its new first tile.
        first_tile = (math.floor(source[0]), math.floor(source[1]))
        discharge = {
            tile for tile, direction in belt_discharges(occupants)
            if tile != first_tile or direction != source_heading
        }
        if discharge:
            occupants.append(Occupant("terrain", frozenset(discharge)))
        turn_at_source = False
        reason = None
        for attempt in range(1, 4 + int(allow_source_turn)):
            occupancy = RouteOccupancy(tuple(occupants))
            parameters = dict(belt_type="transport-belt", district_id=owner, source_heading=source_heading,
                              destination_heading=heading, underground_reach=reach, max_search_nodes=max_search_nodes,
                              allow_source_turn=turn_at_source, allow_destination_turn=allow_destination_turn,
                              fresh_route_bounds=(west, north, east, south))
            parameters.update(search_options)
            route = search(occupancy, parameters, attempt)
            if isinstance(route, RouteFailure):
                failure, reason = route.detail, route.reason
                if allow_source_turn and not turn_at_source:
                    turn_at_source = True
                    continue
                break
            if not in_survey(route):
                failure, reason = "route leaves surveyed area", None
                break
            conflicts = _underground_conflicts(route.underground_spans, occupants, reach)
            if conflicts:
                reason = None  # A previous source-heading failure no longer describes this attempt.
                occupants.append(Occupant("terrain", frozenset(conflicts)))
                continue
            limits = _science_belt_alternative_limits(client, surface, owner, reserved_plan, route)
            if limits is not None:
                # One bounded alternative, retaining the validated route on any miss.
                reranked = {**parameters, "prefer_surface": True, "max_actions": sum(limits.values())}
                alternative = search(occupancy, reranked, attempt + 1)
                bill = None
                if (not isinstance(alternative, RouteFailure) and in_survey(alternative)
                        and not _underground_conflicts(alternative.underground_spans, occupants, reach)):
                    bill = plan_material_bill({"phases": [{"actions": alternative.actions}]})
                selected = bool(bill) and all(count <= limits.get(item, 0) for item, count in bill.items())
                operation_facts.record("science_belt_budget", owner=owner, source=source, destination=destination,
                                       preferred=plan_material_bill({"phases": [{"actions": route.actions}]}),
                                       limits=limits, alternative=bill, selected=selected)
                if selected:
                    return list(alternative.actions)
            return list(route.actions)
        if reason != "no_legal_route":
            break
    raise StuckError(
        f"{owner}: {failure}",
        code="dedicated_belt_route_wait",
        state="planned",
        classification="intended_difficulty",
        details={"source": list(source), "destination": list(destination)},
    )


SHARED_INTERMEDIATES_VERSION = 1
_EPISODE_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z", re.ASCII)
_ITEM_NAME_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,99}\Z", re.ASCII)
_CONSUMER_KEY_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/-]{0,127}\Z", re.ASCII)
_SHA256_RE = re.compile(r"[0-9a-f]{64}\Z", re.ASCII)
_IN_MEMORY_SHARED_INTERMEDIATES: dict[tuple[str, str], dict] = {}


def _is_finite_point(value: object, *, half_tile: bool = False) -> bool:
    if not isinstance(value, list) or len(value) != 2:
        return False
    for coord in value:
        if type(coord) not in (int, float) or not math.isfinite(coord):
            return False
        if half_tile and coord % 1 != 0.5:
            return False
    return True


def _is_outlet(value: object) -> bool:
    return (
        isinstance(value, list)
        and len(value) == 3
        and _is_finite_point(value[:2], half_tile=True)
        and isinstance(value[2], str)
        and value[2] in DIRECTION_VECTORS
    )


def _validate_shared_episode_id(episode_id: str) -> str:
    if not isinstance(episode_id, str) or not _EPISODE_ID_RE.fullmatch(episode_id) or episode_id in {".", ".."}:
        raise ValueError("Unsafe episode identity")
    return episode_id


def shared_intermediates_path(script_output: Path, episode_id: str) -> Path:
    """Episode-owned sidecar path for named-consumer shared intermediate supply."""
    _validate_shared_episode_id(episode_id)
    return Path(script_output) / "shared-intermediates" / episode_id / "nauvis-player.json"


def empty_shared_intermediates_record(episode_id: str) -> dict:
    _validate_shared_episode_id(episode_id)
    return {
        "version": SHARED_INTERMEDIATES_VERSION,
        "episode_id": episode_id,
        "surface": "nauvis",
        "force": "player",
        "rows": {},
    }


def decode_shared_intermediates_record(raw: bytes, episode_id: str) -> dict:
    """Strictly validate persisted shared-intermediate supply and splitter-port ownership."""
    from orchestrator.operation_invocations import _strict_json

    _validate_shared_episode_id(episode_id)
    record = _strict_json(raw)
    if (
        not isinstance(record, dict)
        or set(record) != {"version", "episode_id", "surface", "force", "rows"}
        or type(record["version"]) is not int
        or record["version"] != SHARED_INTERMEDIATES_VERSION
        or record["episode_id"] != episode_id
        or record["surface"] != "nauvis"
        or record["force"] != "player"
        or not isinstance(record["rows"], dict)
        or len(record["rows"]) > 64
    ):
        raise ValueError("Invalid shared intermediates sidecar scope")

    seen_splitters: set[tuple[float, float]] = set()
    seen_ports: set[tuple[float, float]] = set()
    row_keys = {
        "layout_sha256", "belt_type", "flow_direction", "surplus_provider",
        "splitter_position", "output_priority", "priority_trunk",
        "common_sources", "consumer_ports",
    }
    port_keys = {"port", "splitter_position", "output_priority", "trunk_continuation", "destination"}

    for item, row in record["rows"].items():
        if (
            not isinstance(item, str)
            or not _ITEM_NAME_RE.fullmatch(item)
            or not isinstance(row, dict)
            or set(row) != row_keys
            or not isinstance(row["layout_sha256"], str)
            or not _SHA256_RE.fullmatch(row["layout_sha256"])
            or row["belt_type"] not in BELT_TIERS
            or row["flow_direction"] not in {"east", "west"}
            or not _is_finite_point(row["surplus_provider"], half_tile=True)
            or not _is_finite_point(row["splitter_position"])
            or row["output_priority"] not in {"left", "right"}
            or not _is_outlet(row["priority_trunk"])
            or not isinstance(row["common_sources"], list)
            or len(row["common_sources"]) > 32
            or not isinstance(row["consumer_ports"], dict)
            or len(row["consumer_ports"]) > 64
        ):
            raise ValueError(f"Invalid shared intermediate row for {item!r}")

        splitter_pt = (float(row["splitter_position"][0]), float(row["splitter_position"][1]))
        if splitter_pt in seen_splitters:
            raise ValueError(f"Duplicate splitter ownership at {splitter_pt}")
        seen_splitters.add(splitter_pt)

        provider_pt = (float(row["surplus_provider"][0]), float(row["surplus_provider"][1]))
        trunk_pt = (float(row["priority_trunk"][0]), float(row["priority_trunk"][1]))

        seen_sources: set[tuple[float, float]] = set()
        for src in row["common_sources"]:
            if not _is_outlet(src):
                raise ValueError(f"Invalid common source outlet in {item!r}")
            src_pt = (float(src[0]), float(src[1]))
            if src_pt in seen_sources:
                raise ValueError(f"Duplicate common source outlet {src_pt} in {item!r}")
            seen_sources.add(src_pt)

        for consumer_key, entry in row["consumer_ports"].items():
            if (
                not isinstance(consumer_key, str)
                or not _CONSUMER_KEY_RE.fullmatch(consumer_key)
                or not isinstance(entry, dict)
                or set(entry) != port_keys
                or not _is_outlet(entry["port"])
            ):
                raise ValueError(f"Invalid consumer port {consumer_key!r} in {item!r}")
            port_pt = (float(entry["port"][0]), float(entry["port"][1]))
            if port_pt in seen_ports or port_pt == provider_pt or port_pt == trunk_pt:
                raise ValueError(f"Overlapping consumer port {port_pt} for {consumer_key!r}")
            seen_ports.add(port_pt)

            port_splitter = entry["splitter_position"]
            port_priority = entry["output_priority"]
            if (port_splitter is None) != (port_priority is None):
                raise ValueError(f"Incomplete port splitter metadata for {consumer_key!r}")
            if port_splitter is not None:
                if not _is_finite_point(port_splitter) or port_priority not in {"left", "right"}:
                    raise ValueError(f"Invalid port splitter for {consumer_key!r}")
                port_splitter_pt = (float(port_splitter[0]), float(port_splitter[1]))
                if port_splitter_pt in seen_splitters:
                    raise ValueError(f"Stolen or duplicate port splitter {port_splitter_pt}")
                seen_splitters.add(port_splitter_pt)

            if entry["trunk_continuation"] is not None and not _is_outlet(entry["trunk_continuation"]):
                raise ValueError(f"Invalid trunk continuation for {consumer_key!r}")
            if entry["destination"] is not None and not _is_finite_point(entry["destination"], half_tile=True):
                raise ValueError(f"Invalid consumer destination for {consumer_key!r}")

    return record


def load_shared_intermediates_record(
    script_output: Path | None,
    episode_id: str | None,
    *,
    surface: str = "nauvis",
    force: str = "player",
) -> dict:
    """Load validated shared-intermediate ownership, or fallback in-memory state."""
    if script_output is not None and episode_id:
        path = shared_intermediates_path(script_output, episode_id)
        if path.exists():
            return decode_shared_intermediates_record(path.read_bytes(), episode_id)
        return empty_shared_intermediates_record(episode_id)
    cached = _IN_MEMORY_SHARED_INTERMEDIATES.get((surface, force))
    if cached is not None:
        return json.loads(json.dumps(cached, allow_nan=False))
    return empty_shared_intermediates_record("in-memory")


def save_shared_intermediates_record(
    script_output: Path | None,
    episode_id: str | None,
    record: dict,
    *,
    surface: str = "nauvis",
    force: str = "player",
) -> dict:
    """Validate and atomically persist shared-intermediate ownership."""
    target_episode = episode_id if (script_output is not None and episode_id) else "in-memory"
    payload = {**record, "episode_id": target_episode, "surface": surface, "force": force}
    encoded = json.dumps(payload, allow_nan=False, separators=(",", ":")).encode()
    validated = decode_shared_intermediates_record(encoded, target_episode)
    if script_output is not None and episode_id:
        path = shared_intermediates_path(script_output, episode_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".tmp")
        with temp.open("wb") as handle:
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, path)
    else:
        _IN_MEMORY_SHARED_INTERMEDIATES[(surface, force)] = validated
    return validated


def register_shared_row_supply(
    script_output: Path | None,
    episode_id: str | None,
    *,
    item: str,
    layout_sha256: str,
    belt_type: str,
    flow_direction: str,
    surplus_provider: Point,
    splitter_position: Point,
    output_priority: str,
    priority_trunk: list | tuple,
    common_sources: tuple | list = (),
    surface: str = "nauvis",
    force: str = "player",
) -> dict:
    """Persist a verified shared intermediate row without resetting existing consumer ports."""
    record = load_shared_intermediates_record(script_output, episode_id, surface=surface, force=force)
    existing = record["rows"].get(item)
    consumer_ports = {}
    merged_sources: list[list] = []
    if existing and existing.get("layout_sha256") == layout_sha256:
        consumer_ports = dict(existing.get("consumer_ports", {}))
        merged_sources = list(existing.get("common_sources", ()))
    seen_src = {(float(src[0]), float(src[1])) for src in merged_sources}
    for src in common_sources:
        src_list = [float(src[0]), float(src[1]), str(src[2])]
        src_pt = (src_list[0], src_list[1])
        if src_pt not in seen_src:
            seen_src.add(src_pt)
            merged_sources.append(src_list)
    row = {
        "layout_sha256": layout_sha256,
        "belt_type": belt_type,
        "flow_direction": flow_direction,
        "surplus_provider": [float(surplus_provider[0]), float(surplus_provider[1])],
        "splitter_position": [float(splitter_position[0]), float(splitter_position[1])],
        "output_priority": output_priority,
        "priority_trunk": [float(priority_trunk[0]), float(priority_trunk[1]), str(priority_trunk[2])],
        "common_sources": merged_sources,
        "consumer_ports": consumer_ports,
    }
    record["rows"][item] = row
    saved = save_shared_intermediates_record(script_output, episode_id, record, surface=surface, force=force)
    return saved["rows"][item]


def register_common_source_extension(
    script_output: Path | None,
    episode_id: str | None,
    *,
    item: str,
    source_outlet: tuple[float, float, str] | list,
    surface: str = "nauvis",
    force: str = "player",
) -> dict:
    """Persist an extended common plate/source outlet feeding a registered shared row."""
    record = load_shared_intermediates_record(script_output, episode_id, surface=surface, force=force)
    if item not in record["rows"]:
        raise KeyError(f"Shared row for {item!r} is not registered")
    row = record["rows"][item]
    outlet = [float(source_outlet[0]), float(source_outlet[1]), str(source_outlet[2])]
    key = (outlet[0], outlet[1])
    if not any((float(s[0]), float(s[1])) == key for s in row["common_sources"]):
        row["common_sources"].append(outlet)
    saved = save_shared_intermediates_record(script_output, episode_id, record, surface=surface, force=force)
    return saved["rows"][item]


def allocate_shared_consumer_port(
    script_output: Path | None,
    episode_id: str | None,
    *,
    item: str,
    consumer_key: str,
    destination: Point | None = None,
    surface: str = "nauvis",
    force: str = "player",
) -> dict:
    """Idempotently allocate a dedicated inline splitter branch port for a named consumer."""
    record = load_shared_intermediates_record(script_output, episode_id, surface=surface, force=force)
    if item not in record["rows"]:
        raise KeyError(f"Shared row for {item!r} is not registered")
    row = record["rows"][item]
    if consumer_key in row["consumer_ports"]:
        return {"already_allocated": True, "actions": [], **row["consumer_ports"][consumer_key]}

    entry = next_shared_consumer_port(row, destination)
    row["consumer_ports"][consumer_key] = entry
    saved = save_shared_intermediates_record(script_output, episode_id, record, surface=surface, force=force)
    return {"already_allocated": False, "actions": shared_consumer_placements(row, entry),
            **saved["rows"][item]["consumer_ports"][consumer_key]}


def next_shared_consumer_port(
    row: dict, destination: Point | None = None, *, trunk_gap: int = 0, head_underground: bool = False,
    fresh_head: bool = False, head_relay: int = 0, surface_gap: bool = False, compact_relay: bool = False,
    north: bool = False,
) -> dict:
    """Allocate geometry beyond the existing trunk head without changing any consumer.

    ``surface_gap`` fills the ``trunk_gap`` with ordinary belts instead of an underground pair.
    ``compact_relay`` joins the two ``head_relay`` tunnels back to back, with no surface belt between.
    """
    trunk_head = row["priority_trunk"]
    dx, dy = DIRECTION_VECTORS[trunk_head[2]]
    continuations = [p["trunk_continuation"] for p in row["consumer_ports"].values()
                     if p["trunk_continuation"] is not None]
    trunk_head = max([trunk_head, *continuations], key=lambda p: p[0] * dx + p[1] * dy)
    tx, ty, heading = float(trunk_head[0]), float(trunk_head[1]), str(trunk_head[2])
    dx, dy = DIRECTION_VECTORS[heading]
    tx, ty = tx + trunk_gap * dx, ty + trunk_gap * dy
    if heading in {"east", "west"}:
        side = -1 if north else 1
        splitter_pos = [tx + dx, ty + 0.5 * side]
        priority = "left" if dx == side else "right"
        cont_2 = [tx + 3 * dx, ty, heading]
        port = [tx + 2 * dx, ty + side, "north" if north else "south"]
    else:
        splitter_pos = [tx + 0.5, ty + dy]
        priority = "left" if heading == "north" else "right"
        cont_2 = [tx, ty + 3 * dy, heading]
        port = [tx + 1, ty + 2 * dy, "east"]

    return {
        "port": port,
        "splitter_position": splitter_pos,
        "output_priority": priority,
        "trunk_continuation": cont_2,
        "destination": [float(destination[0]), float(destination[1])] if destination is not None else None,
        **({"trunk_gap": trunk_gap} if trunk_gap else {}),
        **({"head_underground": True} if head_underground else {}),
        **({"fresh_head": True} if fresh_head else {}),
        **({"head_relay": head_relay} if head_relay else {}),
        **({"surface_gap": True} if surface_gap else {}),
        **({"compact_relay": True} if compact_relay else {}),
    }


def shared_consumer_placements(row: dict, entry: dict) -> list[dict]:
    """Reconstruct the exact additive packet after a retry or restart."""
    belt = row["belt_type"]
    x, y, heading = entry["trunk_continuation"]
    dx, dy = DIRECTION_VECTORS[heading]
    px, py, direction = entry["port"]
    sx, sy = entry["splitter_position"]
    placements = [
        {"action_type": "place_ghost", "entity": belt.replace("transport-belt", "splitter"),
         "position": {"x": sx, "y": sy}, "direction": heading, "output_priority": entry["output_priority"]},
        {"action_type": "place_ghost", "entity": belt,
         "position": {"x": x - dx, "y": y - dy}, "direction": heading},
        {"action_type": "place_ghost", "entity": belt,
         "position": {"x": x, "y": y}, "direction": heading},
        {"action_type": "place_ghost", "entity": belt,
         "position": {"x": px, "y": py}, "direction": direction},
    ]
    if (gap := entry.get("trunk_gap")) and entry.get("surface_gap"):
        # Straight surface belts from the standing head to the relocated splitter, in flow order.
        placements.extend({"action_type": "place_ghost", "entity": belt,
                           "position": {"x": x - offset * dx, "y": y - offset * dy}, "direction": heading}
                          for offset in range(gap + 2, 2, -1))
    elif gap:
        from planners.belt_bridge import _underground_action

        # Bypass an obstruction between the old head and the relocated splitter.
        input_offset = gap + 3 if entry.get("head_underground") else gap + 2
        if (relay := entry.get("head_relay")) and entry.get("compact_relay"):
            # Two back-to-back tunnels: the first exit, `relay` tiles past the entrance, feeds the second entrance.
            roles = ((input_offset, "input"), (input_offset - relay, "output"),
                     (input_offset - relay - 1, "input"), (3, "output"))
        elif relay:
            # Two short tunnels joined by one surface belt `relay` tiles past the entrance.
            roles = ((input_offset, "input"), (input_offset - relay + 1, "output"), (input_offset - relay, None),
                     (input_offset - relay - 1, "input"), (3, "output"))
        else:
            roles = ((input_offset, "input"), (3, "output"))
        for offset, role in roles:
            if role is None:
                placements.append({"action_type": "place_ghost", "entity": belt,
                                   "position": {"x": x - offset * dx, "y": y - offset * dy}, "direction": heading})
                continue
            tile = (math.floor(x - offset * dx), math.floor(y - offset * dy))
            placements.append(_underground_action(tile, belt, heading, role))
    if reach := entry.get("outlet_tunnel"):
        from planners.belt_bridge import _underground_action

        # The outlet tunnels under a foreign entity on its approach; the exit stays last.
        ox, oy = DIRECTION_VECTORS[direction]
        placements[3] = _underground_action((math.floor(px), math.floor(py)), belt, direction, "input")
        placements.append(_underground_action(
            (math.floor(px + reach * ox), math.floor(py + reach * oy)), belt, direction, "output"))
    return placements


def _sidecar_scope_from_bridge(bridge: object | None) -> tuple[Path | None, str | None]:
    if bridge is None:
        return None, None
    script_output = getattr(bridge, "script_output", None)
    episode_id = getattr(bridge, "episode_id", None)
    if script_output is not None and episode_id:
        return Path(script_output), str(episode_id)
    invocations = getattr(bridge, "operation_invocations", None)
    if invocations is not None:
        directory = getattr(invocations, "directory", None)
        ep = getattr(invocations, "episode_id", None)
        if directory is not None and ep:
            return Path(directory).parent, str(ep)
    return None, None


def resolve_shared_consumer_port(
    client: RconClient | None,
    bridge: object | None,
    surface: str,
    force: str,
    item: str,
    consumer_key: str,
    *,
    destination: Point | None = None,
    script_output: Path | None = None,
    episode_id: str | None = None,
) -> dict | None:
    """Resolve and idempotently allocate a named consumer port from verified persistent state."""
    if script_output is None or not episode_id:
        script_output, episode_id = _sidecar_scope_from_bridge(bridge)
    record = load_shared_intermediates_record(script_output, episode_id, surface=surface, force=force)
    row = record["rows"].get(item)
    if row is None:
        return None
    if client is not None and hasattr(client, "command"):
        splitter_pt = (float(row["splitter_position"][0]), float(row["splitter_position"][1]))
        signatures = live_base.entity_signatures_at(client, surface, force, (splitter_pt,))
        if signatures.get(splitter_pt, {}).get("output_priority") != row["output_priority"]:
            return None
    return allocate_shared_consumer_port(
        script_output, episode_id, item=item, consumer_key=consumer_key,
        destination=destination, surface=surface, force=force,
    )
