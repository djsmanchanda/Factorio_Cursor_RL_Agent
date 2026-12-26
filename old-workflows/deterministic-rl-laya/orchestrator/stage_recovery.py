# Path: orchestrator/stage_recovery.py
# Purpose: Bounded recovery of deterministic existing stages whose declared ingredient transport is missing or broken.

from __future__ import annotations

import copy
import json
import math
from collections.abc import Callable, Mapping, Sequence

from orchestrator import live_base
from orchestrator.construction_coverage import _submit, ensure_logistic_coverage, extend_power
from orchestrator.extraction_transport import planned_footprint_tiles
from orchestrator.game_bridge import GameBridge
from orchestrator.operation_invocations import ReadbackRequired, acknowledged_layout, plan_sha256
from orchestrator.stage_services import StuckError, _diagnose_machines
from orchestrator.stage_transport import (
    DIRECTION_VECTORS,
    _CARDINAL_DIRECTION,
    _swap_infinity_chests,
    _through_belt_source,
    _transport_mode,
    allocate_shared_consumer_port,
    decode_shared_intermediates_record,
    ensure_ingredient_transport,
    load_shared_intermediates_record,
    register_common_source_extension,
    register_shared_row_supply,
    resolve_shared_consumer_port,
    save_shared_intermediates_record,
    shared_consumer_placements,
    shared_intermediates_path,
)
from orchestrator.work_state import WorkStateSignal
from planners.local_layout_planner import LocalLayoutPlanner
from planners.recipe_data import BELT_TIERS, INSERTER_TIERS, LINE_RECIPES
from tools.rcon_client import RconClient

Point = tuple[float, float]


def _existing_stage_feed_plan(
    recipe: str, machine_positions: Sequence[Point],
    *, selected_modes: Mapping[str, str] | None = None,
    inserter_type: str = "fast-inserter",
    belt_type: str = "transport-belt",
    flow_direction: str = "east",
    direct_bus: bool = False,
) -> tuple[dict, dict[str, str]]:
    """Reconstruct the supported chest-row layout using the shared constructor."""
    if not machine_positions:
        raise StuckError(f"existing {recipe} stage has no machine positions")
    ordered = sorted(machine_positions)
    y = ordered[0][1]
    expected = [(ordered[0][0] + 3 * index, y) for index in range(len(ordered))]
    if list(ordered) != expected:
        raise StuckError(
            f"existing {recipe} machines do not match the deterministic line geometry; "
            "ingredient transport cannot be repaired safely"
        )
    origin_x = ordered[0][0] - 1.5
    origin_y = y - 3.5
    if not origin_x.is_integer() or not origin_y.is_integer():
        raise StuckError(
            f"existing {recipe} stage origin is not tile-aligned; "
            "ingredient transport cannot be reconstructed safely"
        )
    modes = {
        ingredient: _transport_mode(recipe, ingredient, len(ordered))
        for ingredient in LINE_RECIPES[recipe]["ingredients"]
    }
    if selected_modes is not None:
        if set(selected_modes) != set(modes) or any(
                mode not in {'belt', 'logistic'} for mode in selected_modes.values()):
            raise ValueError('incomplete selected ingredient transport modes')
        modes = dict(selected_modes)
    plan = LocalLayoutPlanner().generate_line_layout(
        recipe, len(ordered), int(origin_x), int(origin_y),
        feed_style="sideload" if direct_bus else "chest",
        direct_bus_ingredients=tuple(modes) if direct_bus else None,
        terminal_collector_only=direct_bus, terminal_collector=True,
        inserter_type=inserter_type, belt_type=belt_type, flow_direction=flow_direction,
    )
    return plan, modes


def _existing_stage_feed_contract(
    recipe: str, machine_positions: Sequence[Point],
    *, selected_modes: Mapping[str, str] | None = None,
) -> tuple[dict[str, Point], dict[str, str], dict[str, str]]:
    """Reconstruct feed positions and prototypes using the line constructor."""
    plan, modes = _existing_stage_feed_plan(recipe, machine_positions, selected_modes=selected_modes)
    feeds = _swap_infinity_chests(plan, modes)
    actions = {
        (action["position"]["x"], action["position"]["y"]): action["entity"]
        for phase in plan["phases"] for action in phase["actions"]
        if "position" in action and "entity" in action
    }
    return feeds, modes, {ingredient: actions[position] for ingredient, position in feeds.items()}


def _owned_stage_feed_contract(bridge, surface, force, recipe, machine_positions, *, entries=None):
    """Bind repair to an acknowledged selected row, never to the chest found live.

    Existing non-journalled deterministic callers retain constructor defaults.
    A scoped session needs selected evidence, including a returned submission
    whose enclosing operation stopped during construction.
    """
    invocations = getattr(bridge, 'operation_invocations', None)
    if invocations is None:
        return _existing_stage_feed_contract(recipe, machine_positions)

    def unresolved(reason):
        raise StuckError(f'existing {recipe} feed contract is unresolved: {reason}',
                         code='stage_feed_contract_unknown', classification='intended_difficulty',
                         state='planned', details={'recipe': recipe, 'surface': surface, 'force': force,
                                                   'reason': reason})

    if (surface, force) != ('nauvis', 'player'):
        unresolved('scope mismatch')
    positions = set(map(tuple, machine_positions))

    def selected_topology(placed, template, *, direct_bus=False):
        plan, _ = template
        plan = copy.deepcopy(plan)
        prototypes_by_mode = {"belt": "steel-chest", "logistic": "requester-chest"}
        point_actions = {}
        for action in placed:
            point = tuple(action["position"][k] for k in ("x", "y"))
            point_actions.setdefault(point, []).append(action)
        modes = {}
        feed_ingredients = {}
        for phase in plan["phases"]:
            for action in phase["actions"]:
                if action["entity"] != "infinity-chest":
                    continue
                point = tuple(action["position"][k] for k in ("x", "y"))
                ingredient = action["infinity_filter"]
                names = {a.get("entity") for a in point_actions.get(point, [])}
                mode = next((mode for mode, prototype in prototypes_by_mode.items() if names == {prototype}), None)
                if mode is None or (ingredient in modes and modes[ingredient] != mode):
                    return None
                modes[ingredient] = mode
                feed_ingredients[point] = ingredient
        feeds = _swap_infinity_chests(plan, modes)
        topology = {}
        for phase in plan["phases"]:
            for action in phase["actions"]:
                point = tuple(action["position"][k] for k in ("x", "y"))
                entity = action["entity"]
                if point in feed_ingredients or entity.endswith(("inserter", "transport-belt")):
                    topology[point] = (entity, action.get("direction"))
        if direct_bus:
            ingredient, = LINE_RECIPES[recipe]["ingredients"]
            row_y = min(point[1] for point in topology if topology[point][0] in BELT_TIERS)
            row_belts = [point for point in topology if point[1] == row_y and topology[point][0] in BELT_TIERS]
            select_end = min if topology[row_belts[0]][1] == "east" else max
            feeds[ingredient] = select_end(row_belts)
            modes[ingredient] = "belt"
        if not all(point_actions.get(point)
                   and all(compatible(a, point, topology, feed_ingredients, modes) for a in point_actions[point])
                   for point in topology):
            return None
        prototypes = {ingredient: topology[point][0] for ingredient, point in feeds.items()}
        return feeds, modes, prototypes, topology, feed_ingredients

    def compatible(action, point, topology, feed_ingredients, modes):
        expected_entity, expected_direction = topology[point]
        if action.get('entity') != expected_entity:
            return False
        # Configuration may omit unchanged directions; placements must prove them.
        if ('direction' in action or action.get('action_type') != 'configure_entity') and action.get('direction') != expected_direction:
            return False
        if point in feed_ingredients:
            requests = []
            if 'logistic_request' in action:
                requests.append(action['logistic_request'])
            requests.extend(action.get('logistic_requests', []))
            for section in action.get('logistic_sections', []):
                requests.extend(section['requests'])
            if action.get('clear_logistic_groups'):
                return False  # No proof that the selected demand survives clearing.
            if requests and (modes[feed_ingredients[point]] != 'logistic' or any(
                    not isinstance(request, dict) or request.get('name') != feed_ingredients[point]
                    or type(request.get('count')) is not int or request['count'] <= 0
                    for request in requests)):
                return False
        return True

    if entries is None:
        entries = list(invocations.returned_plans())  # Preserves dispatch/legacy fences.
    templates = [_existing_stage_feed_plan(recipe, machine_positions, inserter_type=tier)
                 for tier in ("fast-inserter", "inserter")]
    candidates = []
    for entry in entries:
        report = entry.get('report') or {}
        actions = [a for phase in entry['plan']['phases'] for a in phase['actions']]
        placed = [a for a in actions if a.get('action_type') in {'place_entity', 'place_ghost'}]
        row = {tuple(a['position'][k] for k in ('x', 'y')) for a in placed
               if a.get('recipe') == recipe and a.get('entity') in live_base.ASSEMBLER_TIERS}
        if not acknowledged_layout(report) or row != positions:
            continue
        for template in templates:
            selected = selected_topology(placed, template)
            if selected is not None:
                candidates.append((report['tick'], selected))
        if len(LINE_RECIPES[recipe]["ingredients"]) == 1:
            layout_placed = [a for phase in entry["plan"]["phases"]
                             if phase["name"] in {"line_scaffolding", f"line_{recipe}"}
                             for a in phase["actions"] if a.get("action_type") in _PLACEMENTS]
            ox, oy = min(positions)
            inset = next((a for a in layout_placed if _point(a) == (ox, oy - 2)
                          and a["entity"] in INSERTER_TIERS), None)
            input_belt = next((a for a in layout_placed if _point(a) == (ox, oy - 3)
                               and a["entity"] in BELT_TIERS and a.get("direction") in {"east", "west"}), None)
            if inset and input_belt:
                template = _existing_stage_feed_plan(
                    recipe, machine_positions, direct_bus=True, inserter_type=inset["entity"],
                    belt_type=input_belt["entity"], flow_direction=input_belt["direction"],
                )
                selected = selected_topology(layout_placed, template, direct_bus=True)
                if selected is not None and {
                    _point(a) for a in layout_placed if a["entity"].endswith(("inserter", "belt", "splitter"))
                } == selected[3].keys():
                    candidates.append((report['tick'], selected))
    if not candidates:
        unresolved('no acknowledged complete selected row')
    selected = candidates[0][1]
    if any(candidate != selected for _, candidate in candidates):
        unresolved('conflicting selected transport modes or geometry')
    feeds, modes, prototypes, topology, feed_ingredients = selected
    targets = positions | topology.keys()
    first_tick = min(tick for tick, _ in candidates)
    for entry in entries:
        actions = [a for phase in entry['plan']['phases'] for a in phase['actions']]
        touched = [a for a in actions if tuple(a.get('position', {}).get(k) for k in ('x', 'y')) in targets]
        if not touched:
            continue
        report = entry.get('report') or {}
        if not acknowledged_layout(report):
            unresolved('unverified submission touches the selected row')
        if report['tick'] < first_tick:
            continue
        for action in touched:
            point = tuple(action['position'][k] for k in ('x', 'y'))
            if (action.get('action_type') not in {'place_entity', 'place_ghost', 'configure_entity'}
                    or 'release_cell' in action
                    or (point in positions and 'recipe' in action and action['recipe'] != recipe)
                    or (point in topology and not compatible(action, point, topology, feed_ingredients, modes))):
                unresolved('selected row was superseded or changed')
    return feeds, modes, prototypes


def _existing_stage_feed_positions(
    recipe: str, machine_positions: Sequence[Point],
) -> tuple[dict[str, Point], dict[str, str]]:
    feeds, modes, _ = _existing_stage_feed_contract(recipe, machine_positions)
    return feeds, modes


def owned_starved_stage_rows(bridge, recipe: str, statuses: Mapping[Point, str]) -> list[list[Point]]:
    """Find submitted chest rows among the base-wide machines of one recipe."""
    invocations = getattr(bridge, "operation_invocations", None)
    if invocations is None:
        return []
    starved = {"item_ingredient_shortage", "no_ingredients"}
    idle = starved | {"full_output", "disabled_by_control_behavior"}
    rows = set()
    for entry in invocations.returned_plans(phase_prefixes=("line_scaffolding",)):
        if not acknowledged_layout(entry.get("report")):
            continue
        plan = entry["plan"]
        if not any(p["name"] == f"line_{recipe}" for p in plan["phases"]):
            continue
        row = tuple(sorted({
            tuple(a["position"][axis] for axis in ("x", "y"))
            for phase in plan["phases"] for a in phase["actions"]
            if a.get("action_type") in _PLACEMENTS and a.get("recipe") == recipe
            and a.get("entity") in live_base.ASSEMBLER_TIERS
        }))
        if row and all(statuses.get(p) in idle for p in row) and any(statuses[p] in starved for p in row):
            rows.add(row)
    return [list(row) for row in sorted(rows)]


def repair_existing_ingredient_transport(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    recipe: str, machine_positions: Sequence[Point],
    ensure_source: Callable[[str], Point | None], emit: Callable[[str], None],
) -> bool:
    """Repair one existing starved stage without duplicating its machines.

    Returns False when an upstream stage was built/repaired this iteration and
    the caller should re-survey. A completed repair is verified by machine
    status after a bounded first-item transit window.
    """
    feeds, modes, prototypes = _owned_stage_feed_contract(
        bridge, surface, force, recipe, machine_positions)
    def belt_options(ingredient):
        if prototypes[ingredient] not in BELT_TIERS:
            return {}
        heading = _inlet_heading(feeds[ingredient], machine_positions)
        return {"destination_is_belt": True, "destination_belt_direction": heading,
                "allow_chest_source_to_belt": True}

    def validate_endpoints():
        for ingredient, position in sorted(feeds.items()):
            entity = live_base.entity_at(client, surface, position)
            expected = prototypes[ingredient]
            if entity is None or entity["name"] != expected:
                found = "nothing" if entity is None else entity["name"]
                raise StuckError(
                    f"existing {recipe} feed for {ingredient} expected {expected} at "
                    f"{position}, found {found}; refusing to guess a different endpoint"
                )
            options = belt_options(ingredient)
            if options and live_base.transport_belt_direction_at(client, surface, position) != options["destination_belt_direction"]:
                raise StuckError(f"existing {recipe} inlet at {position} changed belt direction")

    validate_endpoints()

    sources: dict[str, Point] = {}
    taps: dict[str, Point | None] = {}
    for ingredient in sorted(feeds):
        tap = None
        if modes[ingredient] == "belt":
            tap = ensure_shared_consumer_outlet(client, bridge, surface, force, ingredient, recipe, emit,
                                               existing_only=True)
        source = tap or ensure_source(ingredient)
        if source is None:
            return False
        if math.dist(source, feeds[ingredient]) == 0:
            raise StuckError(
                f"existing {recipe} feed for {ingredient} resolves to its own source chest"
            )
        sources[ingredient] = source
        taps[ingredient] = tap

    # Upstream ensure may itself dispatch work. It cannot silently change the
    # destination contract between the first observation and transport repair.
    if _owned_stage_feed_contract(bridge, surface, force, recipe, machine_positions) != (feeds, modes, prototypes):
        raise StuckError(f'existing {recipe} feed contract changed during upstream work',
                         code='stage_feed_contract_changed')
    validate_endpoints()
    invocations = getattr(bridge, "operation_invocations", None)
    entries = (
        list(invocations.returned_plans())
        if invocations is not None and any(
            modes[ingredient] == "belt" and prototypes[ingredient] == "steel-chest"
            and taps[ingredient] is None
            for ingredient in feeds
        )
        else None
    )
    grace = 0.0
    for ingredient in sorted(feeds):
        if (entries is not None and modes[ingredient] == "belt"
                and prototypes[ingredient] == "steel-chest" and taps[ingredient] is None
                and _existing_chest_belt_connected(
                    client, surface, force, recipe, ingredient,
                    sources[ingredient], feeds[ingredient], prototypes[ingredient], entries,
                )):
            emit(f"  {recipe}: {ingredient} already connected from {sources[ingredient]} to {feeds[ingredient]}")
            continue
        grace = max(
            grace,
            ensure_ingredient_transport(
                client, bridge, surface, force, recipe, ingredient,
                sources[ingredient], feeds[ingredient], len(machine_positions), emit,
                reuse_existing=True,
                mode=modes[ingredient],
                **belt_options(ingredient),
            ),
        )
    stuck = _diagnose_machines(
        client, surface, list(machine_positions), emit, grace_seconds=grace,
        bridge=bridge, force=force,
    )
    if stuck:
        stuck = [(p, status) for p, status in stuck
                 if status not in {"full_output", "disabled_by_control_behavior"}]
        if not stuck:
            return True
        starved = [p for p, status in stuck if status in {"item_ingredient_shortage", "no_ingredients"}]
        if len(starved) == len(stuck):
            try:
                missing = live_base.machine_input_shortages(client, surface, force, recipe, starved)
            except (OSError, RuntimeError, ValueError):
                missing = {}
            raise WorkStateSignal(
                f"{recipe} transport awaits ingredient delivery"
                + (f" ({', '.join(sorted(missing))})" if missing else ""),
                code="existing_line_repair_wait", classification="intended_difficulty", state="supply_wait",
                details={"item": recipe, "blocked_inputs": missing, "suppliers": sources, "feeds": feeds,
                         "machines": [{"position": p, "status": status} for p, status in stuck]},
            )
        empty = [
            ingredient for ingredient, position in sorted(feeds.items())
            if live_base.chest_contents(client, surface, position).get(ingredient, 0) == 0
        ]
        detail = f"; empty feeds: {empty}" if empty else ""
        raise StuckError(
            f"existing {recipe} transport repair did not restore production: {stuck}{detail}"
        )
    emit(f"existing {recipe} ingredient transport recovered")
    return True


_ASSEMBLER_WAIT = {"item_ingredient_shortage", "no_power", "low_power", "working"}
_PLACEMENTS = {"place_entity", "place_ghost"}
_DIRECTION_VALUES = {name: value for value, name in _CARDINAL_DIRECTION.items()}
_SUBMISSION_SCOPE_BY_LAYOUT: dict[tuple[str, str, str], tuple] = {}


def _bridge_sidecar_scope(bridge) -> tuple | None:
    if bridge is None:
        return None
    script_output = getattr(bridge, "script_output", None)
    episode_id = getattr(bridge, "episode_id", None)
    if script_output is not None and episode_id:
        return script_output, episode_id
    invocations = getattr(bridge, "operation_invocations", None)
    if invocations is not None:
        directory = getattr(invocations, "directory", None)
        ep = getattr(invocations, "episode_id", None)
        if directory is not None and ep:
            return directory.parent, ep
    return None


def _point(action):
    p = action["position"]
    return p["x"], p["y"]


def shared_intermediate_submission(bridge, surface, force, item):
    """Identify a shared row by its episode submission, never by mall machine count."""
    invocations = getattr(bridge, "operation_invocations", None)
    try:
        if invocations is None:
            raise ReadbackRequired("shared rows require an episode invocation journal")
        entries = list(invocations.returned_plans())
    except ReadbackRequired as error:
        raise WorkStateSignal(str(error), code="intermediate_line_readback_wait",
                              classification="intended_difficulty", state="supply_wait",
                              details={"item": item}) from error
    scope = _bridge_sidecar_scope(bridge)
    rows = {}
    for entry in entries:
        plan = entry["plan"]
        if (plan.get("surface"), plan.get("force")) != (surface, force):
            continue
        phases = {phase["name"]: phase["actions"] for phase in plan["phases"]}
        if not phases.get(f"line_{item}"):
            continue
        placements = [a for a in (*phases.get("line_scaffolding", ()), *phases[f"line_{item}"])
                      if a["action_type"] in _PLACEMENTS]
        splitters = [a for a in placements if a["entity"].endswith("splitter") and a.get("output_priority")]
        if len(splitters) == 1:
            layout = plan_sha256(plan)
            if scope is not None:
                _SUBMISSION_SCOPE_BY_LAYOUT[(surface, force, layout)] = scope
            if layout not in rows or acknowledged_layout(entry.get("report")):
                rows[layout] = (plan, placements, splitters[0], entry.get("report"))
    if len(rows) > 1:
        raise WorkStateSignal(f"{item} has multiple shared row submissions",
                              code="intermediate_line_readback_wait", classification="intended_difficulty",
                              state="supply_wait", details={"item": item, "layouts": sorted(rows)})
    return next(iter(rows.items()), None)


def _priority_trunk_from_splitter(placements, splitter):
    heading = splitter["direction"]
    sx, sy = _point(splitter)
    dx, dy = DIRECTION_VECTORS[heading]
    # Priority branch exits north of east/west splitter (sy - 0.5) and extends by 2 tiles.
    candidates = [
        _point(a) for a in placements
        if a["entity"].endswith("transport-belt") and a.get("direction") == heading
        and _point(a)[1] == sy - 0.5
        and ((_point(a)[0] - sx) * dx) in (1, 2)
    ]
    if candidates:
        head = max(candidates, key=lambda p: p[0] * dx + p[1] * dy)
        return [head[0], head[1], heading]
    return [sx + 2 * dx, sy - 0.5, heading]


def reconcile_shared_intermediate(client, surface, force, item, minimum_machines, submission, *, bridge=None,
                                  emit=print):
    """Observe only the recorded row and its fully preflighted feed; keep mall service in place."""
    layout, (plan, placements, splitter, report) = submission

    def wait(status, code="intermediate_line_readback_wait", state="supply_wait", **details):
        raise WorkStateSignal(f"shared {item} line: {status}", code=code,
                              classification="intended_difficulty", state=state,
                              details={"item": item, "layout_sha256": layout, "status": status, **details})

    if not acknowledged_layout(report):
        wait("submission_unconfirmed")
    machines = {_point(a) for a in placements if a.get("recipe") == item
                and a["entity"] in live_base.ASSEMBLER_TIERS}
    if len(machines) < minimum_machines:
        wait("owned_row_below_requested_size", machines=len(machines), requested=minimum_machines)
    providers = [_point(a) for a in placements if a["entity"] == "passive-provider-chest"]
    if len(providers) != 1:
        wait("provider_ownership_unknown")
    ingredient, = LINE_RECIPES[item]["ingredients"]
    if not any(phase["actions"] for phase in plan["phases"] if phase["name"] == f"bridge_{ingredient}_to_{item}"):
        wait("feed_ownership_unknown", ingredient=ingredient)
    hardware = [a for phase in plan["phases"] for a in phase["actions"] if a["action_type"] in _PLACEMENTS]
    targets = tuple((a["entity"], _point(a)) for a in hardware)
    construction = live_base.construction_entity_states(client, surface, force, targets)
    if set(construction) != set(targets):
        wait("row_construction_unobserved")
    states = tuple(construction.values())
    if "unplaced" in states:
        wait("owned_hardware_missing", unplaced=states.count("unplaced"))
    if "pending" in states:
        wait("owned_ghosts_pending", code="intermediate_line_construction_wait",
             state="constructing", pending=states.count("pending"))
    directed = {_point(a): a for a in hardware if a.get("direction") in DIRECTION_VECTORS}
    signatures = live_base.entity_signatures_at(client, surface, force, tuple(directed))
    if any(_CARDINAL_DIRECTION.get(signatures.get(point, {}).get("direction")) != action["direction"]
           for point, action in directed.items()):
        wait("owned_hardware_direction_changed")
    if (signatures.get(_point(splitter), {}).get("output_priority") != splitter["output_priority"]
            or _through_belt_source(client, surface, item, providers[0]) is None):
        wait("priority_outlet_unverified")
    line = live_base.find_line(client, surface, force, item, LINE_RECIPES[item]["machine"], include_ghosts=False)
    if line is None or not machines <= set(line.machine_positions):
        wait("owned_recipe_changed")
    health, counters = live_base.machine_health(client, surface, tuple(sorted(machines)))
    if health.keys() != machines or counters.keys() != machines:
        wait("row_counters_unobserved")
    if bridge is not None:
        inserters = {_point(a) for a in hardware if a["entity"].endswith("inserter")}
        support = live_base.entity_statuses(client, surface, tuple(sorted(inserters)))
        if support.keys() != inserters or "missing" in support.values():
            wait("row_support_unobserved")
        unpowered = sorted(p for p, status in (health | support).items() if status == "no_power")
        try:
            if unpowered:
                anchor = next((_point(a) for a in placements if a["entity"] == "substation"), None)
                if anchor is None or live_base.pole_network_id(client, surface, anchor) is None:
                    wait("row_power_anchor_unverified", code="intermediate_line_power_wait", state="power_wait")
                generation = live_base.network_generation_kw(client, surface, force, anchor)
                if generation is None:
                    wait("row_power_generation_unobserved", code="intermediate_line_power_wait", state="power_wait")
                target = anchor if generation <= 0 else unpowered[0]
                extend_power(client, bridge, surface, force, target, emit,
                             reserved_tiles=planned_footprint_tiles(plan))
                wait("row_power_pending", code="intermediate_line_power_wait", state="power_wait", target=list(target))
            # Commission the row's local grid first. A failed provider coverage
            # attempt may have interrupted the original build before it did this.
            ensure_logistic_coverage(client, bridge, surface, force, providers, emit,
                                     reserved_tiles=planned_footprint_tiles(plan))
        except WorkStateSignal as error:
            error.details.setdefault("layout_sha256", layout)
            raise
    if not any(counter >= 1000 for counter in counters.values()):
        wait("first_craft_pending", code="intermediate_line_supply_wait")
    scope = _bridge_sidecar_scope(bridge) or _SUBMISSION_SCOPE_BY_LAYOUT.get((surface, force, layout))
    script_output, episode_id = scope if scope is not None else (None, None)
    belt_type = splitter["entity"].replace("splitter", "transport-belt")
    register_shared_row_supply(
        script_output,
        episode_id,
        item=item,
        layout_sha256=layout,
        belt_type=belt_type,
        flow_direction=splitter["direction"],
        surplus_provider=providers[0],
        splitter_position=_point(splitter),
        output_priority=splitter["output_priority"],
        priority_trunk=_priority_trunk_from_splitter(placements, splitter),
        surface=surface,
        force=force,
    )
    return providers[0]


def ensure_shared_consumer_outlet(client, bridge, surface, force, item, consumer, emit, *, existing_only=False):
    """Advance one funded consumer tap and return only a live, connected outlet."""
    scope = _bridge_sidecar_scope(bridge)
    journal = getattr(bridge, "operation_invocations", None)
    if scope is None or journal is None:
        return None
    row = load_shared_intermediates_record(*scope, surface=surface, force=force)["rows"].get(item)
    if row is None or (existing_only and consumer not in row["consumer_ports"]):
        return None

    def wait(reason, *, constructing=False):
        raise WorkStateSignal(f"shared {item} tap for {consumer}: {reason}",
                              code="shared_consumer_construction" if constructing else "shared_consumer_outlet_wait",
                              classification="intended_difficulty",
                              state="constructing" if constructing else "supply_wait",
                              details={"item": item, "consumer": consumer, "reason": reason})

    entry = resolve_shared_consumer_port(client, bridge, surface, force, item, consumer)
    if entry is None:
        wait("shared row splitter is unavailable")
    actions = shared_consumer_placements(row, entry)
    x, y, heading = entry["trunk_continuation"]
    dx, dy = DIRECTION_VECTORS[heading]
    source = x - 3 * dx, y - 3 * dy
    plan = {"surface": surface, "force": force, "atomic": True,
            "phases": [{"name": "shared_consumer_tap", "actions": actions}]}
    from planners.plan_validation import validate_build_plan
    validate_build_plan(plan)
    targets = {(a["entity"], _point(a)) for a in actions}
    states = live_base.construction_entity_states(client, surface, force, tuple(sorted(targets)))
    if set(states) != targets or set(states.values()) - {"installed", "pending", "unplaced"}:
        wait("tap construction state is unavailable")
    digest = plan_sha256(plan)
    acknowledged = any(acknowledged_layout(e.get("report")) and plan_sha256(e["plan"]) == digest
                       for e in journal.returned_plans())
    if acknowledged and all(v == "installed" for v in states.values()):
        signatures = live_base.entity_signatures_at(client, surface, force, (source, *map(_point, actions)))
        if (signatures.get(source, {}).get("name") != row["belt_type"]
                or _CARDINAL_DIRECTION.get(signatures[source].get("direction")) != heading):
            wait("source trunk changed")
        if any(signatures.get(_point(a), {}).get("name") != a["entity"]
               or _CARDINAL_DIRECTION.get(signatures[_point(a)].get("direction")) != a["direction"]
               or ("output_priority" in a and signatures[_point(a)].get("output_priority") != a["output_priority"])
               for a in actions):
            wait("tap hardware differs from its packet")
        if not _shared_tap_connected(client, surface, force, source, actions):
            wait("tap transport edges are unverified")
        return tuple(entry["port"][:2])
    if acknowledged or any(state != "unplaced" for state in states.values()):
        wait("tap awaits exact owned installation", constructing=acknowledged and "pending" in states.values())
    if (live_base.transport_belt_direction_at(client, surface, source) != heading
            or live_base.construction_entity_states(client, surface, force, ((row["belt_type"], source),))
            != {(row["belt_type"], source): "installed"}):
        wait("source trunk is not installed")
    from orchestrator.stage_chemical import _ensure_plan_construction_coverage
    reserved = planned_footprint_tiles(plan)
    _submit(client, bridge, surface, plan, f"shared_consumer_{digest[:12]}", emit, require_funded=True,
            stage_coverage=lambda: _ensure_plan_construction_coverage(
                client, bridge, surface, force, plan, emit, reserved_tiles=reserved))
    wait("funded tap submitted", constructing=True)


def _shared_tap_connected(client, surface, force, source, actions):
    payload = json.dumps([{"position": {"x": source[0], "y": source[1]}, "entity": actions[1]["entity"]},
                          *actions], separators=(",", ":"))
    script = """
local e={}
for i,a in ipairs(q) do
  local found=s.find_entities_filtered{position=a.position,radius=.05,name=a.entity,force=f}[1]
  if not found or found.to_be_deconstructed() then rcon.print('missing') return end
  e[i]=found
end
local function input(from,to)
  local neighbours=e[to].belt_neighbours.inputs
  return #neighbours==1 and neighbours[1]==e[from]
end
rcon.print(input(1,2) and input(2,3) and input(3,4) and input(2,5) and 'connected' or 'unverified')
"""
    return live_base.run_silent_command(
        client, f"local s=game.surfaces[{live_base.lua_string(surface)}];"
        f"local f=game.forces[{live_base.lua_string(force)}];"
        + "local q=helpers.json_to_table(" + live_base.lua_string(payload) + "); " + " ".join(script.splitlines())
    ).strip() == "connected"


def _rows(entries):
    """Find standing assembler-row plans by the deterministic constructor's phases."""
    for entry in entries:
        if not acknowledged_layout(entry.get("report")):
            continue
        plan = entry["plan"]
        phases = {phase["name"]: phase["actions"] for phase in plan["phases"]}
        scaffolding = phases.get("line_scaffolding")
        if not scaffolding:
            continue
        for name, actions in phases.items():
            recipe = name.removeprefix("line_")
            if not name.startswith("line_") or recipe not in LINE_RECIPES:
                continue
            machines = {_point(a): a["entity"] for a in actions
                         if a.get("recipe") == recipe and a["entity"] in live_base.ASSEMBLER_TIERS
                         and a["action_type"] in _PLACEMENTS}
            if machines:
                yield recipe, plan, machines, entry


_UNSET = object()


def _loader_drop(action):
    x, y = _point(action)
    dx, dy = DIRECTION_VECTORS[action["direction"]]
    return x - dx, y - dy


def _loader_pickup(action):
    x, y = _point(action)
    dx, dy = DIRECTION_VECTORS[action["direction"]]
    return x + dx, y + dy


def _is_chest_to_chest_route(route, source, destination):
    """Verify one acknowledged route is strictly one chest-to-chest belt corridor."""
    if not route:
        return False
    loaders = 0
    sources = 0
    belts = 0
    for action in route:
        if action.get("action_type") not in _PLACEMENTS or action.get("direction") not in DIRECTION_VECTORS:
            return False
        entity = action.get("entity", "")
        if entity.endswith("inserter"):
            if _loader_drop(action) == destination:
                loaders += 1
            elif _loader_pickup(action) == source:
                sources += 1
            else:
                return False
        elif entity.endswith("transport-belt"):
            belts += 1
        elif entity.endswith("underground-belt"):
            if action.get("underground_type") not in {"input", "output"}:
                return False
            belts += 1
        else:
            return False
    return loaders == 1 and sources == 1 and belts > 0


def _inlet_heading(position, machines):
    return "west" if position[0] > max(point[0] for point in machines) else "east"


def _selected_routes(entries, recipe, ingredient, inlet, *, heading=None, surface=None, force=None):
    """Retain any acknowledged route to this exact inlet, including its ghosts."""
    phase_name = f"bridge_{ingredient}_to_{recipe}"
    if heading:
        dx, dy = DIRECTION_VECTORS[heading]
        tail = (inlet[0] - dx, inlet[1] - dy)

    def reaches_inlet(a):
        if a["action_type"] not in _PLACEMENTS:
            return False
        if heading:
            return (_point(a) == tail and a.get("direction") == heading
                    and a["entity"].endswith("belt") and a.get("underground_type") != "input")
        return (a["entity"].endswith("inserter") and a.get("direction") in DIRECTION_VECTORS
                and _loader_drop(a) == inlet)

    routes = {}
    for entry in entries:
        plan = entry["plan"]
        if (surface is not None and plan.get("surface") != surface) or (
                force is not None and plan.get("force") != force):
            continue
        for phase in plan["phases"]:
            actions = phase["actions"]
            if phase["name"] != phase_name or not any(map(reaches_inlet, actions)):
                continue
            if not acknowledged_layout(entry.get("report")):
                return None
            placements = [a for a in actions if a["action_type"] in _PLACEMENTS]
            routes[plan_sha256(placements)] = placements
    if len(routes) > 1:
        return None
    return next(iter(routes.values()), [])


def _feed_readback(client, surface, force, ingredient, chest, prototype, route, *, source=None):
    """Read real loader targets, the connected belt corridor, and requester delivery."""
    spec = {
        "chest": chest, "prototype": prototype, "item": ingredient,
        "direct": prototype in BELT_TIERS,
        "route": [{"name": a["entity"], "position": _point(a),
                   "direction": _DIRECTION_VALUES.get(a.get("direction")),
                   "underground": a.get("underground_type")} for a in route],
    }
    if source is not None:
        spec["source"] = source
    lua = (
        f"local s=game.surfaces[{live_base.lua_string(surface)}];"
        f"local f=game.forces[{live_base.lua_string(force)}];"
        f"local a=helpers.json_to_table({live_base.lua_string(json.dumps(spec))});"
        "local function at(p,name) return s.find_entities_filtered{position=p,radius=0.01,name=name,"
        "force=f,limit=1}[1] end;"
        "local c=at(a.chest,a.prototype);local o={installed=c~=nil};"
        "local function finish() rcon.print(helpers.table_to_json(o)) end;"
        "if not c then return finish() end;"
        "o.loader=false;o.connected=false;o.moving=0;o.unpowered={};"
        "o.local_count=0;"
        "if a.source then o.source_match=false;o.foreign_feed=false;o.disabled=false end;"
        "if a.direct then "
        "for j=1,2 do o.local_count=o.local_count+c.get_transport_line(j).get_item_count(a.item) end;"
        "o.loader=#c.belt_neighbours.inputs>0;"
        "else o.local_count=c.get_inventory(defines.inventory.chest).get_item_count(a.item);end;"
        "if c.type=='logistic-container' then "
        "local p=c.get_logistic_point(defines.logistic_member_index.logistic_container);"
        "if not p or not p.valid then return finish() end;"
        "local n=p.logistic_network;if not n or not n.valid then return finish() end;"
        "o.network=tostring(n.network_id);"
        "o.requested=false;local sections=c.get_logistic_sections();"
        "for _,sec in pairs(sections and sections.sections or {}) do if sec.active then "
        "for j=1,sec.filters_count do local slot=sec.get_slot(j);"
        "if slot and slot.value and slot.value.name==a.item and (slot.min or 0)>0 then "
        "o.requested=true end end end end;"
        "o.reachable=n.get_item_count(a.item);o.robots=n.all_logistic_robots;"
        "for _,d in pairs(p.targeted_items_deliver or {}) do "
        "if d.name==a.item then o.moving=o.moving+d.count end end;return finish() end;"
        "local chest_loaders={};"
        "for _,i in pairs(s.find_entities_filtered{position=c.position,radius=3,type='inserter'}) do "
        "if i.drop_target==c then if i.force==f then o.loader=true end;"
        "chest_loaders[#chest_loaders+1]=i end end;"
        "if a.source and c.to_be_deconstructed() then return finish() end;"
        "local belts={};local expected=0;local loader=nil;local loaders=0;"
        "local source=nil;local sources=0;local source_required=false;"
        "for _,t in ipairs(a.route) do local e=at(t.position,t.name);if not e then return finish() end;"
        "if a.source and e.to_be_deconstructed() then return finish() end;"
        "if type(t.direction)=='number' and e.direction~=t.direction then return finish() end;"
        "if type(t.underground)=='string' and e.belt_to_ground_type~=t.underground then return finish() end;"
        "if e.type=='inserter' then "
        "if e.status==defines.entity_status.no_power "
        "or (defines.entity_status.not_plugged_in_electric_network "
        "and e.status==defines.entity_status.not_plugged_in_electric_network) then "
        "o.unpowered[#o.unpowered+1]={e.position.x,e.position.y} end;"
        "if a.source and (e.active==false "
        "or (defines.entity_status.disabled_by_control_behavior "
        "and e.status==defines.entity_status.disabled_by_control_behavior) "
        "or (defines.entity_status.no_fuel and e.status==defines.entity_status.no_fuel)) then "
        "o.disabled=true end;"
        "if e.drop_target==c then loader=e;loaders=loaders+1 else source_required=true;sources=sources+1;"
        "local p=e.pickup_target;if p and p.force==f and p~=c and "
        "(p.type=='container' or p.type=='logistic-container') "
        "and (not a.source or (not p.to_be_deconstructed() "
        "and math.abs(p.position.x-a.source[1])<=0.01 "
        "and math.abs(p.position.y-a.source[2])<=0.01)) then source=e end end "
        "elseif e.type=='transport-belt' or e.type=='underground-belt' then "
        "belts[e.unit_number]=e;expected=expected+1 "
        "elseif a.source then return finish() end end;"
        "if (not a.direct and not loader) or expected==0 then return finish() end;"
        "if a.source and (a.direct or loaders~=1 or sources~=1 or not source) then return finish() end;"
        "local tail=nil;"
        "if a.direct then "
        "if #c.belt_neighbours.inputs==1 then tail=c.belt_neighbours.inputs[1] end "
        "else tail=s.find_entities_filtered{position=loader.pickup_position,"
        "type={'transport-belt','underground-belt'},force=f,limit=1}[1] end;"
        "if not tail or not belts[tail.unit_number] then return finish() end;"
        "if a.source and loader.pickup_target and loader.pickup_target~=tail then return finish() end;"
        "local open={tail};local seen={[tail.unit_number]=true};local external=false;local foreign=false;local next=1;"
        "if a.source and (#chest_loaders~=1 or chest_loaders[1]~=loader) then foreign=true end;"
        "while next<=#open do local belt=open[next];next=next+1;"
        "for j=1,2 do o.moving=o.moving+belt.get_transport_line(j).get_item_count(a.item) end;"
        "for _,p in pairs(belt.belt_neighbours.inputs) do "
        "if p.force==f and belts[p.unit_number] then if not seen[p.unit_number] then "
        "seen[p.unit_number]=true;open[#open+1]=p end else "
        "if p.force==f then external=true end;foreign=true end end;"
        "if belt.type=='underground-belt' and belt.belt_to_ground_type=='output' then "
        "local p=belt.underground_belt_neighbour;if p then "
        "if p.force==f and belts[p.unit_number] then if not seen[p.unit_number] then "
        "seen[p.unit_number]=true;open[#open+1]=p end else "
        "if p.force==f then external=true end;foreign=true end end end;"
        "if a.source then for _,i in pairs(s.find_entities_filtered{position=belt.position,radius=3,type='inserter'}) do "
        "if i~=source then local dp=i.drop_position;"
        "if dp and math.abs(dp.x-belt.position.x)<0.5 and math.abs(dp.y-belt.position.y)<0.5 then "
        "foreign=true end end end end end;"
        "local first=source and s.find_entities_filtered{position=source.drop_position,"
        "type={'transport-belt','underground-belt'},force=f,limit=1}[1];"
        "if a.source then "
        "if first and source.drop_target and source.drop_target~=first then first=nil end;"
        "o.source_match=true;o.foreign_feed=foreign;"
        "o.connected=(not foreign) and (not o.disabled) and #open==expected "
        "and first~=nil and belts[first.unit_number]~=nil and seen[first.unit_number]==true or false;"
        "else o.connected=#open==expected and ((first and seen[first.unit_number]) "
        "or (not source_required and external)) or false end;"
        "finish()"
    )
    try:
        reading = json.loads(live_base.run_silent_command(client, lua))
    except (TypeError, ValueError) as error:
        raise live_base.TelemetryError("unreadable conversion feed") from error
    if not isinstance(reading, dict) or type(reading.get("installed")) is not bool:
        raise live_base.TelemetryError("incomplete conversion feed readback")
    if reading["installed"] and (
        any(type(reading.get(k)) is not bool for k in ("loader", "connected"))
        or any(type(reading.get(k)) is not int or reading[k] < 0 for k in ("local_count", "moving"))
        or not isinstance(reading.get("unpowered"), (list, dict))
        or (source is not None and any(
            type(reading.get(k)) is not bool for k in ("source_match", "foreign_feed", "disabled")
        ))
    ):
        raise live_base.TelemetryError("incomplete installed conversion feed readback")
    return reading


def _feed_status(client, surface, force, recipe, ingredient, chest, prototype, entries, *,
                 heading=None, source=None, route=_UNSET):
    if route is _UNSET:
        route = _selected_routes(entries, recipe, ingredient, chest, heading=heading,
                                 surface=surface, force=force)
    reading = _feed_readback(client, surface, force, ingredient, chest, prototype, route or (), source=source)
    state = {"position": list(chest), "prototype": prototype}
    if heading:
        state["heading"] = heading
    if not reading["installed"]:
        return {**state, "status": "feed_hardware_missing"}
    state.update(on_site=reading["local_count"], incoming=reading["moving"])
    if prototype == "requester-chest":
        network = reading.get("network")
        if (not isinstance(network, str) or not network or reading.get("requested") is not True
                or type(reading.get("robots")) is not int or reading["robots"] <= 0):
            return {**state, "status": "requester_unserved"}
        return {**state, "network": network, "reachable": reading.get("reachable"),
                "status": "delivering" if state["on_site"] or state["incoming"] else "awaiting_delivery"}
    if route is None or (not route and reading["loader"]):
        return {**state, "status": "route_ownership_unknown"}
    if not route:
        return {**state, "status": "needs_belt"}
    targets = tuple((a["entity"], _point(a)) for a in route)
    construction = live_base.construction_entity_states(client, surface, force, targets)
    if set(construction) != set(targets) or set(construction.values()) - {"installed", "pending", "unplaced"}:
        return {**state, "status": "route_readback_unverified"}
    states = tuple(construction.values())
    if "unplaced" in states:
        return {**state, "status": "route_hardware_missing"}
    if "pending" in states:
        return {**state, "status": "constructing", "installed": states.count("installed"),
                "pending": states.count("pending")}
    if (not reading["connected"]
            or (source is not None and (
                not reading.get("source_match") or reading.get("foreign_feed") or reading.get("disabled")
            ))):
        return {**state, "status": "route_disconnected"}
    if reading["unpowered"]:
        return {**state, "status": "loader_needs_power", "targets": reading["unpowered"]}
    return {**state, "status": "delivering" if state["on_site"] or state["incoming"] else "awaiting_delivery"}


def _existing_chest_belt_connected(
    client, surface, force, recipe, ingredient, source, destination, prototype, entries,
) -> bool:
    """Return True only when one acknowledged, live, powered chest-to-chest route is proved."""
    route = _selected_routes(entries, recipe, ingredient, destination, surface=surface, force=force)
    if route is None:
        raise WorkStateSignal(
            f"{recipe} {ingredient} existing transport ownership is unverified",
            code="existing_line_repair_wait",
            classification="intended_difficulty",
            state="supply_wait",
            details={"item": recipe, "ingredient": ingredient, "surface": surface, "force": force,
                     "source": source, "feed": destination, "reason": "route_ownership_unknown"},
        )
    if not _is_chest_to_chest_route(route, source, destination):
        return False
    try:
        status = _feed_status(
            client, surface, force, recipe, ingredient, destination, prototype, entries,
            source=source, route=route,
        )
    except live_base.TelemetryError as error:
        raise WorkStateSignal(
            f"{recipe} {ingredient} existing transport readback is unverified: {error}",
            code="existing_line_repair_wait",
            classification="intended_difficulty",
            state="supply_wait",
            details={"item": recipe, "ingredient": ingredient, "surface": surface, "force": force,
                     "source": source, "feed": destination, "reason": "route_readback_unverified"},
        ) from error
    if status["status"] == "constructing":
        raise WorkStateSignal(
            f"{recipe} {ingredient} transport ghosts are still under construction",
            code="existing_line_repair_wait",
            classification="intended_difficulty",
            state="constructing",
            details={"item": recipe, "ingredient": ingredient, "surface": surface, "force": force,
                     "source": source, "feed": destination, "reason": "constructing",
                     "installed": status["installed"], "pending": status["pending"]},
        )
    if status["status"] == "route_readback_unverified":
        raise WorkStateSignal(
            f"{recipe} {ingredient} existing transport construction state is unverified",
            code="existing_line_repair_wait",
            classification="intended_difficulty",
            state="supply_wait",
            details={"item": recipe, "ingredient": ingredient, "surface": surface, "force": force,
                     "source": source, "feed": destination, "reason": "route_readback_unverified"},
        )
    return status["status"] in {"delivering", "awaiting_delivery"}


def _inspect(client, bridge, surface, force, item, plan, machines, entries):
    feeds, _, prototypes = _owned_stage_feed_contract(
        bridge, surface, force, item, machines, entries=entries)
    # Validate real endpoints and directions against the selected row before
    # adding any transport. The substation is handled separately by power.
    supports = [action for phase in plan["phases"] if phase["name"] in {"line_scaffolding", f"line_{item}"}
                for action in phase["actions"] if action["action_type"] in _PLACEMENTS
                and action["entity"] != "substation"]
    targets = tuple((action["entity"], _point(action)) for action in supports)
    states = live_base.construction_entity_states(client, surface, force, targets)
    pending = sum(state == "pending" for state in states.values())
    if any(state == "unplaced" for state in states.values()):
        return {"status": "row_hardware_missing"}
    if pending:
        return {"status": "constructing", "pending": pending}
    hardware = {point: action for action in supports if (point := _point(action)) not in machines
                and action.get("direction") in DIRECTION_VECTORS}
    signatures = live_base.entity_signatures_at(client, surface, force, tuple(hardware))
    if any((sig := signatures.get(point, {})).get("name") != action["entity"]
           or _CARDINAL_DIRECTION.get(sig.get("direction"), sig.get("direction")) != action["direction"]
           for point, action in hardware.items()):
        return {"status": "row_hardware_changed"}
    inserters = [point for point, action in hardware.items() if action["entity"].endswith("inserter")]
    statuses = live_base.entity_statuses(client, surface, inserters)
    if set(statuses) != set(inserters):
        return {"status": "row_hardware_unobserved"}
    return {
        "status": "installed",
        "unpowered": [list(point) for point in inserters if statuses[point] == "no_power"],
        "feeds": {
            ingredient: _feed_status(
                client, surface, force, item, ingredient, point, prototypes[ingredient], entries,
                **({"heading": _inlet_heading(point, machines)} if prototypes[ingredient] in BELT_TIERS else {}),
            )
            for ingredient, point in sorted(feeds.items())
        },
    }


def observe_conversion_inputs(client, bridge, surface, force, machines):
    """Project continuation facts only for exact, first-craft-pending rows."""
    standing = {(m["position"]["x"], m["position"]["y"]): m for m in machines or ()
                if m.get("recipe") in LINE_RECIPES and m.get("name") in live_base.ASSEMBLER_TIERS
                and m.get("position") and type(m.get("products_finished")) is int
                and m["products_finished"] == 0 and m.get("status") in _ASSEMBLER_WAIT}
    if not standing or getattr(bridge, "operation_invocations", None) is None:
        return []
    try:
        entries = list(bridge.operation_invocations.returned_plans(include_operation=True))
    except ReadbackRequired:
        return []
    rows = {}
    for item, plan, selected, entry in _rows(entries):
        if not all((live := standing.get(point)) and live["recipe"] == item and live["name"] == name
                   for point, name in selected.items()):
            continue
        layout = plan_sha256(plan)
        if layout in rows:
            continue
        try:
            status = _inspect(client, bridge, surface, force, item, plan, selected, entries)
        except (RuntimeError, OSError, ValueError):
            continue
        no_power = any(standing[p]["status"] == "no_power" for p in selected)
        feeds = status.get("feeds", {})
        actionable = status["status"] == "installed" and (
            no_power or status["unpowered"]
            or any(f["status"] in {"needs_belt", "loader_needs_power"} for f in feeds.values()))
        progressing = status["status"] == "constructing" or (status["status"] == "installed" and (
            any(f["status"] in {"constructing", "delivering"} for f in feeds.values())
            or any(standing[p]["status"] == "working" for p in selected)
        ))
        replaces = None
        usable_feed_states = {"constructing", "delivering", "awaiting_delivery", "needs_belt", "loader_needs_power"}
        if (entry.get("operation") == "production_service" and (actionable or progressing)
                and all(f["status"] in usable_feed_states for f in feeds.values())):
            replaces = entry.get("params")
        rows[layout] = {
            "item": item, "layout_sha256": layout, **status,
            "no_power": no_power, "actionable": actionable,
            "progressing": progressing, "replaces_service_params": replaces,
        }
    return list(rows.values())


def _wait(item, layout, status, *, code="conversion_input_supply_wait", state="supply_wait"):
    raise WorkStateSignal(
        f"{item} conversion inputs: {status.get('status')}",
        code=code, classification="intended_difficulty", state=state,
        details={"item": item, "layout_sha256": layout, **status},
    )


def resume_conversion_inputs(client, bridge, surface, force, item, layout, emit, *, ensure_source):
    """Continue one input leg, then let Laya observe bots, delivery and first output."""
    def inspect():
        entries = list(bridge.operation_invocations.returned_plans())
        for recipe, plan, machines, _ in _rows(entries):
            if recipe == item and plan_sha256(plan) == layout:
                line = live_base.find_line(client, surface, force, item, next(iter(machines.values())),
                                           include_ghosts=False)
                if line and set(machines) <= set(line.machine_positions):
                    health, counters = live_base.machine_health(client, surface, tuple(machines))
                    if health.keys() == counters.keys() == machines.keys():
                        status = _inspect(client, bridge, surface, force, item, plan, machines, entries)
                        return plan, health, counters, status
        _wait(item, layout, {"status": "selected_row_unverified"}, code="conversion_input_readback_required")

    plan, health, counters, status = inspect()
    if status["status"] != "installed":
        _wait(item, layout, status, code="conversion_input_construction_wait", state="constructing")
    unpowered = [p for p, value in health.items() if value == "no_power"] + status["unpowered"]
    if unpowered:
        position = tuple(unpowered[0])
        extend_power(client, bridge, surface, force, position, emit)
        _wait(item, layout, {**status, "status": "row_power", "target": list(position)},
              code="conversion_input_power_wait", state="power_wait")
    feeds = status["feeds"]
    for ingredient, feed in feeds.items():
        if feed["status"] == "loader_needs_power":
            target = tuple(feed["targets"][0])
            extend_power(client, bridge, surface, force, target, emit)
            _wait(item, layout, {**status, "status": "loader_power", "ingredient": ingredient, "target": list(target)},
                  code="conversion_input_power_wait", state="power_wait")
        if feed["status"] != "needs_belt":
            continue
        destination = tuple(feed["position"])
        source = (ensure_shared_consumer_outlet(client, bridge, surface, force, ingredient, item, emit)
                  or ensure_source(ingredient))
        if source is None or tuple(source) == destination:
            _wait(item, layout, {**status, "status": "ingredient_source_required", "ingredient": ingredient})
        output = live_base.entity_at(client, surface, source)
        if (not output or output.get("force") != force
                or output.get("type") not in {"container", "logistic-container", "transport-belt"}):
            _wait(item, layout, {**status, "status": "ingredient_output_unverified",
                                 "ingredient": ingredient, "source": list(source)})
        _, fresh_health, _, current = inspect()
        if (current.get("feeds", {}).get(ingredient, {}).get("status") != "needs_belt"
                or current["unpowered"] or "no_power" in fresh_health.values()):
            _wait(item, layout, {**current, "status": "readback_changed_before_dispatch"})
        ensure_ingredient_transport(client, bridge, surface, force, item, ingredient, source,
                                    destination, len(health), emit, mode="belt", defer_wait=True,
                                    **({"destination_is_belt": True, "destination_belt_direction": feed["heading"],
                                        "allow_chest_source_to_belt": True} if "heading" in feed else {}))
        _wait(item, layout, {**status, "status": "belt_submitted", "ingredient": ingredient},
              code="conversion_input_construction_wait", state="constructing")
    if (any(count >= 1000 for count in counters.values())
            and all(f["status"] in {"delivering", "awaiting_delivery"} for f in feeds.values())):
        return next(_point(a) for phase in plan["phases"] if phase["name"] == "line_scaffolding"
                    for a in phase["actions"] if a["entity"] in {"steel-chest", "passive-provider-chest"})
    if any(f["status"] == "constructing" for f in feeds.values()):
        _wait(item, layout, {**status, "status": "belt_construction"},
              code="conversion_input_construction_wait", state="constructing")
    _wait(item, layout, {**status, "status": "first_delivery_or_craft_pending"})
