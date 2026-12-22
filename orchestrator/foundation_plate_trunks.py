# Path: orchestrator/foundation_plate_trunks.py | Purpose: Allocate stable science branches on owned foundation output belts.
from __future__ import annotations

from dataclasses import replace
import fcntl
import json
import math
from types import SimpleNamespace

from orchestrator import foundation_provider_buffer, live_base
from orchestrator.construction_coverage import StuckError, _submit
from orchestrator.foundation_capacity import BELT_RATES, PLATES, capacity_observations, committed_refinery, output_belts
from orchestrator.material_reservations import active_material_ledger
from orchestrator.mission_state import _atomic_write
from orchestrator.refinery_state import _matches_signature, recover_managed_refinery
from orchestrator.session_config import active_session_config
from orchestrator.stage_transport import belt_discharges, next_shared_consumer_port, shared_consumer_placements
from orchestrator.work_state import WorkStateSignal
from planners.belt_bridge import DIRECTION_VECTORS, UNDERGROUND_REACH
from planners.plan_validation import actions, entity_footprint_tiles, validate_build_plan
from planners.recipe_data import LINE_RECIPES, feeder_rate
from planners.smelter_block import generate_managed_refinery_plan, refinery_interfaces
from planners.underground_pairing import UndergroundEndpoint


def _position(action):
    return action["position"]["x"], action["position"]["y"]


def _ghost(name, x, y):
    return {"action_type": "place_ghost", "entity": name, "position": {"x": x, "y": y}, "direction": "east"}


def _path(bridge, surface, force):
    from orchestrator.science_feedstocks import _identity

    return _identity(bridge, surface, force)[1].with_name("foundation-plate-trunks.json")


def _plan(surface, force, name, placements):
    plan = {"surface": surface, "force": force, "phases": [{"name": name, "actions": placements}]}
    validate_build_plan(plan)
    return plan


def _adapter_tail(state, tier=None):
    interface = refinery_interfaces(
        tier or state.furnace_count, origin_x=state.origin[0], origin_y=state.origin[1],
        variant=state.variant, vertical_mirror=state.vertical_mirror,
    )
    x, y = interface.plate_outputs[-1]
    return x + 1, y


# Tiers through 36 share one outlet axis. At 42 the template changes rows.
# Keep the old 24 geometry canonical for saved worlds and cramped sites.
_CORRIDORS = (36, 30, 24)
# Bounded straight surface continuation past blocked splitter outlets when underground bypasses fail.
_MAX_SURFACE_GAP = 16


def _new_row(state, belt, source_tier=None, *, corridor=24, balanced=False):
    tier = source_tier or state.furnace_count
    tail = _adapter_tail(state, tier)
    head = _adapter_tail(state, max(tier, corridor))
    if balanced and state.variant != "basic":
        raise ValueError("Only the basic refinery has a free priority outlet")
    offset = (2 if state.vertical_mirror else -2) if balanced else 0
    return {"origin": list(state.origin), "variant": state.variant, "vertical_mirror": state.vertical_mirror,
            "source_tier": tier, "belt_type": belt,
            **({"balanced": True} if balanced else {}),
            "priority_trunk": [head[0] + 2, tail[1] + offset, "east"], "consumer_ports": {}}


def _choose_row(client, bridge, surface, force, state, belt):
    from orchestrator.science_feedstocks import _district_reserved_tiles, _placeable, owned_feedstock_power_tiles

    config = active_session_config()
    balanced = bool(config and getattr(config, "balanced_plate_outlet", False)
                    and state.variant == "basic" and state.owned_actions)
    default = _new_row(state, belt, balanced=balanced)
    if not config or not config.refinery_growth_corridor or state.furnace_count >= _CORRIDORS[0]:
        return default
    reserved = (_district_reserved_tiles(bridge) | owned_feedstock_power_tiles(bridge, surface, force)
                | reserved_branch_tiles(bridge, surface, force))
    for corridor in _CORRIDORS:
        if corridor <= max(24, state.furnace_count):
            break
        row = _new_row(state, belt, corridor=corridor, balanced=balanced)
        port = next_shared_consumer_port(row)
        # The common prefix already crosses this refinery's own expansion reserve.
        extra = [a for a in _spine(state, row) if _position(a)[0] > default["priority_trunk"][0]]
        placements = [*extra, *shared_consumer_placements(row, port)]
        if (reserved.isdisjoint(_branch_apron(row, port))
                and all(reserved.isdisjoint(entity_footprint_tiles(a)) for a in placements)
                and _placeable(client, placements)):
            return row
    return default


def _spine(state, row, tier=None):
    x, y = _adapter_tail(state, tier)
    head_x, head_y, _ = row["priority_trunk"]
    dy = 1 if state.vertical_mirror else -1
    if y + (2 * dy if row.get("balanced") else 0) != head_y or x >= head_x:
        raise StuckError("The next refinery output requires a new connection to the owned plate trunk",
                         code="refinery_trunk_cutover_unroutable", state="planned",
                         details={"recipe": state.recipe, "furnaces": state.furnace_count,
                                  "target_furnaces": tier or state.furnace_count,
                                  "target_output": [x, y], "trunk_head": [head_x, head_y]})
    belt = row["belt_type"]
    spine = [_ghost(belt, x + i, head_y) for i in range(1, int(head_x - x) + 1)]
    if not row.get("balanced"):
        return spine
    # The basic End prioritizes its unused outlet. Divide that stream before
    # pickup, returning the inner output to the existing provider belt.
    split = _ghost(belt.replace("transport-belt", "splitter"), x - 1, y + 1.5 * dy)
    turn = _ghost(belt, x, y + dy)
    return [{**split, "input_priority": "none", "output_priority": "none"},
            {**turn, "direction": "north" if state.vertical_mirror else "south"},
            _ghost(belt, x, head_y), *spine]


def decode_trunk_record(raw, episode_id):
    from orchestrator.operation_invocations import _strict_json

    record = _strict_json(raw)
    if (not isinstance(record, dict) or set(record) != {"version", "episode_id", "surface", "force", "rows"}
            or type(record["version"]) is not int or record["version"] != 1
            or (record["episode_id"], record["surface"], record["force"]) != (episode_id, "nauvis", "player")
            or not isinstance(record["rows"], dict) or record["rows"].keys() - PLATES):
        raise ValueError("Invalid foundation trunk ledger scope")
    try:
        for item, row in record["rows"].items():
            if (not isinstance(row["origin"], list) or len(row["origin"]) != 2
                    or any(type(v) not in (int, float) or not math.isfinite(v) for v in row["origin"])
                    or type(row["source_tier"]) is not int or row["source_tier"] not in range(6, 577, 6)
                    or type(row["vertical_mirror"]) is not bool
                    or len(row["consumer_ports"]) > 64):
                raise ValueError("Invalid foundation trunk layout")
            state = SimpleNamespace(recipe=item, origin=row["origin"], variant=row["variant"],
                                    vertical_mirror=row["vertical_mirror"], furnace_count=row["source_tier"])
            _verify_row(state, row)
    except (KeyError, TypeError, IndexError, AttributeError) as error:
        raise ValueError("Malformed foundation trunk ledger") from error
    return record


def _load(path, episode_id):
    if not path.exists():
        return {}
    if path.is_symlink():
        raise ValueError("Symlink in foundation trunk ledger path")
    return decode_trunk_record(path.read_bytes(), episode_id)["rows"]


def _save(path, episode_id, surface, force, rows):
    _atomic_write(path, {"version": 1, "episode_id": episode_id, "surface": surface,
                         "force": force, "rows": rows})


def _verify_row(state, row):
    for corridor in _CORRIDORS:
        reference = _new_row(state, row["belt_type"], row["source_tier"], corridor=corridor,
                             balanced=row.get("balanced") is True)
        if row["priority_trunk"] == reference["priority_trunk"]:
            break
    else:
        raise ValueError("Invalid foundation trunk identity")
    if (set(row) != set(reference) or row["belt_type"] not in BELT_RATES
            or any(row[k] != reference[k] for k in reference if k != "consumer_ports")):
        raise ValueError("Invalid foundation trunk identity")
    expected = {**reference, "consumer_ports": {}}
    for consumer, entry in _ordered_ports(row):
        rate = entry["rate"]
        gap = entry.get("trunk_gap", 0)
        head_ug = entry.get("head_underground", False)
        fresh = entry.get("fresh_head", False)
        relay = entry.get("head_relay", 0)
        surface = entry.get("surface_gap", False)
        tunnel = entry.get("outlet_tunnel")
        compact = entry.get("compact_relay", False)
        # A fresh entrance occupies the tip itself. Legacy gaps can include a surface step.
        reach = UNDERGROUND_REACH[row["belt_type"]]
        span = reach + (0 if fresh else 1)
        if (not isinstance(consumer, str) or not consumer or
                type(rate) not in (float, int) or not math.isfinite(rate) or rate <= 0 or
                type(gap) is not int or type(relay) is not int or type(surface) is not bool or
                (surface and (head_ug or fresh or relay or not 1 <= gap <= _MAX_SURFACE_GAP)) or
                (not surface and gap != 0 and not relay and not 2 <= gap <= span) or
                (relay and fresh and not (2 <= relay - 1 <= span and 2 <= gap - relay - 1 <= span)) or
                # A standing-head relay enters one tile past the head; both spans stay within true reach.
                (relay and not head_ug and not (2 <= relay - 1 <= reach and 2 <= gap - relay - 2 <= reach)) or
                # A compact relay extends the first tunnel by one tile, up to the second entrance.
                type(compact) is not bool or (compact and (not relay or head_ug or fresh or surface
                                                           or "outlet_tunnel" in entry or relay > reach)) or
                type(head_ug) is not bool or (head_ug and gap == 0) or
                type(fresh) is not bool or (fresh and not head_ug) or (relay and head_ug != fresh) or
                (tunnel is not None and (type(tunnel) is not int
                                         or not 2 <= tunnel <= UNDERGROUND_REACH[row["belt_type"]])) or
                (entry.get("smelter_side") is not None
                 and (type(entry["smelter_side"]) is not int or entry["smelter_side"] not in (-1, 1))) or
                {k: v for k, v in entry.items() if k not in ("rate", "outlet_tunnel", "smelter_side")} != next_shared_consumer_port(
                    expected, trunk_gap=gap, head_underground=head_ug, fresh_head=fresh, head_relay=relay,
                    surface_gap=surface, compact_relay=compact, north=entry["port"][2] == "north")):
            raise ValueError("Invalid foundation consumer allocation")
        expected["consumer_ports"][consumer] = entry


def _ordered_ports(row):
    return sorted(row["consumer_ports"].items(), key=lambda pair: pair[1]["splitter_position"][0])


def _branch_apron(row, port):
    """Packet tiles plus the tile its outlet, or its outlet tunnel exit, discharges into."""
    x, y, heading = port["port"]
    dx, dy = DIRECTION_VECTORS[heading]
    step = (port.get("outlet_tunnel") or 0) + 1
    return {(math.floor(x + step * dx), math.floor(y + step * dy)),
            *(tile for a in shared_consumer_placements(row, port) for tile in entity_footprint_tiles(a))}


def _smelter_tiles(row, *, own=(), poles=True):
    """Land each steel outlet keeps for its furnace. A power line may still use the pole spot."""
    from orchestrator.science_feedstocks import outlet_smelter

    tiles = set()
    for consumer, port in row["consumer_ports"].items():
        if port.get("smelter_side") is None or consumer in own:
            continue
        cell, pole = outlet_smelter(port["port"], port["smelter_side"])
        tiles.update(tile for a in cell for tile in entity_footprint_tiles(a))
        if poles:
            tiles.add(tuple(map(math.floor, pole)))
    return tiles


def _open_lane(row):
    """The strip ahead of the trunk head: 206191 and 206207 had a science row planned across it."""
    x, y, heading = next_shared_consumer_port(row)["trunk_continuation"]
    dx, dy = map(int, DIRECTION_VECTORS[heading])
    x, y = math.floor(x), math.floor(y)
    return {(x + step * dx + side * dy, y + step * dy + side * dx)
            for step in range(-2, _MAX_SURFACE_GAP + 1) for side in (-1, 0, 1)}


def kept_smelter_tiles(bridge, surface, force, *, own=()):
    """ops_steel_outlet_room: every steel outlet's kept land, except for the sources in ``own``."""
    if not getattr(bridge, "episode_id", None) or not getattr(bridge, "script_output", None):
        return set()
    return set().union(*(_smelter_tiles(row, own=own)
                         for row in _load(_path(bridge, surface, force), bridge.episode_id).values()))


def reserved_branch_tiles(bridge, surface, force, *, own=(), poles=True):
    """Protect allocated packets and the next splitter, continuation and outlet approach."""
    if not getattr(bridge, "episode_id", None) or not getattr(bridge, "script_output", None):
        return set()
    rows = _load(_path(bridge, surface, force), bridge.episode_id)
    tiles = set()
    config = active_session_config()
    for item, row in rows.items():
        tiles.update(tile for port in row["consumer_ports"].values()
                     for a in shared_consumer_placements(row, port) for tile in entity_footprint_tiles(a))
        tiles.update(_smelter_tiles(row, own=own, poles=poles))
        if item == "iron-plate" and config and getattr(config, "steel_outlet_room", False):
            tiles.update(_open_lane(row))
        tiles.update(_branch_apron(row, next_shared_consumer_port(row)))
        if config and getattr(config, "compact_science_rows", False):
            tiles.update(_branch_apron(row, next_shared_consumer_port(row, north=True)))
    return tiles


def reserved_trunk_tiles(bridge, surface, force):
    """ops_trunk_head_pole_clear_or_reserve: each saved row's whole spine plus its branch claims.

    A row is saved before its spine is built, so these tiles stay free until ``_install`` places
    them. The source tier gives the westmost adapter tail, so the spine covers every later tier.
    Live W7 s99615: a coal power bridge put a pole on copper spine tile (133.5, 20.5) at +281s,
    after the trunk row was saved at +263s, and the trunk waited on it 89 times.
    """
    if (surface, force) != ("nauvis", "player") or not getattr(bridge, "episode_id", None) \
            or not getattr(bridge, "script_output", None):
        return set()
    tiles = set()
    for item, row in _load(_path(bridge, surface, force), bridge.episode_id).items():
        state = SimpleNamespace(recipe=item, origin=row["origin"], variant=row["variant"],
                                vertical_mirror=row["vertical_mirror"], furnace_count=row["source_tier"])
        try:
            spine = _spine(state, row)
        except StuckError:
            continue
        tiles.update(tile for a in spine for tile in entity_footprint_tiles(a))
    return tiles | reserved_branch_tiles(bridge, surface, force, poles=False)


def _clear_owned_trunk_poles(client, bridge, surface, force, name, foreign, signatures, emit):
    """ops_trunk_head_pole_clear_or_reserve: move own poles, and only poles, off trunk placements.

    Signatures are force-filtered, so every occupant here is ours. Any non-pole occupant keeps
    the site wait. The shared pole-obstruction path keeps each moved pole's wire links and
    dependents powered, or refuses.
    """
    from orchestrator.pole_obstruction import PoleObstruction, relocate_obstructing_poles
    from planners.infrastructure import POLE_SPECS

    config = active_session_config()
    if not (config and config.trunk_head_pole_clear_or_reserve) or not all(
            signatures[_position(a)]["name"] in POLE_SPECS for a in foreign):
        return False
    poles = sorted({(signatures[_position(a)]["name"], _position(a)) for a in foreign})
    emit(f"  TRUNK HEAD POLE CLEAR (ops_trunk_head_pole_clear_or_reserve): {name} placement occupied by own "
         + ", ".join(f"{pole}@{position}" for pole, position in poles) + "; relocating through pole obstruction")
    try:
        relocate_obstructing_poles(client, bridge, surface, force, _plan(surface, force, name, foreign),
                                   name, emit, _submit)
    except PoleObstruction as obstruction:
        raise StuckError(f"{name}: occupied plate trunk placement; {obstruction}", code="foundation_trunk_site_wait",
                         state="planned", details={"position": list(_position(foreign[0])),
                                                   "pole_obstruction": obstruction.details}) from obstruction
    return True


def _district(bridge, surface, force, item):
    from orchestrator.bootstrap_district import BootstrapDistrictLedger

    ledger = getattr(bridge, "bootstrap_districts", None)
    if not isinstance(ledger, BootstrapDistrictLedger) or (ledger.episode_id, ledger.surface, ledger.force) != (
            bridge.episode_id, surface, force):
        ledger = BootstrapDistrictLedger(bridge.script_output, episode_id=bridge.episode_id, surface=surface,
                                         force=force, bootstrap_profile="reduced-v1")
    return ledger.load(item)


def _discover_imported(client, surface, force, item):
    # An imported C6 can have the finished block before a local district
    # file exists. Require the full template signature and installed provider.
    machine = LINE_RECIPES[item]["machine"]
    line = live_base.find_line(client, surface, force, item, machine)
    if line is None:
        return None
    positions = tuple(line.machine_positions)
    if len(positions) % 6:
        idle = live_base.find_idle_machine_row(client, surface, force, item, machine, positions[0], radius=40.0)
        if idle is not None:
            positions = tuple(sorted(set(positions) | set(idle.machine_positions)))
    try:
        state = recover_managed_refinery(client, surface, force, item, positions)
    except ValueError:
        return None
    plan = generate_managed_refinery_plan(item, state.furnace_count, origin_x=state.origin[0],
                                         origin_y=state.origin[1], variant=state.variant,
                                         vertical_mirror=state.vertical_mirror)
    expected = tuple(actions(plan))
    targets = [(a["entity"], _position(a)) for a in expected]
    if any(v != "installed" for v in live_base.construction_entity_states(client, surface, force, targets).values()):
        return None
    signatures = live_base.entity_signatures_at(client, surface, force, [_position(a) for a in expected])
    return state if all(_matches_signature(a, signatures.get(_position(a))) for a in expected) else None


def _needs_extend(item, consumer, **details):
    raise WorkStateSignal(
        f"{consumer} needs foundation {item} capacity",
        code="needs_extend", state="supply_wait", classification="intended_difficulty",
        details={"extraction": item, "target_item": consumer.split("/", 1)[0], "consumer": consumer, **details},
    )


def _cutover_has_started(bridge, surface, force, state):
    from orchestrator.operation_invocations import acknowledged_layout

    journal = getattr(bridge, "operation_invocations", None)
    if journal is None:
        return False
    phase_name = f"retire_refinery_cutover_{state.recipe}"
    # The old provider identifies this tier's cutover. A growth target alone
    # leaves the standing output usable, even with growth ghosts on the map.
    return any(
        (entry["plan"].get("surface"), entry["plan"].get("force")) == (surface, force)
        and acknowledged_layout(entry["report"])
        and any(a["action_type"] == "remove_entity" and a["entity"] == "passive-provider-chest"
                and _position(a) == state.interfaces.provider
                for phase in entry["plan"]["phases"] if phase["name"] == phase_name
                for a in phase["actions"])
        for entry in journal.returned_plans(phase_prefixes=(phase_name,))
    )


def _install(client, bridge, surface, force, name, placements, emit, *, build):
    keys = [(a["entity"], _position(a)) for a in placements]

    def survey():
        states = live_base.construction_entity_states(client, surface, force, keys)
        signatures = live_base.entity_signatures_at(client, surface, force, [p for _, p in keys])
        return states, signatures, [a for a, (_, p) in zip(placements, keys, strict=True)
                                    if signatures.get(p, {}).get("name") != "NONE"
                                    and not _matches_signature(a, signatures.get(p))]

    states, signatures, foreign = survey()
    if foreign and build and _clear_owned_trunk_poles(client, bridge, surface, force, name, foreign, signatures, emit):
        states, signatures, foreign = survey()
    if foreign:
        if not build:
            return False
        raise StuckError(f"{name}: occupied plate trunk placement", code="foundation_trunk_site_wait",
                         state="planned", details={"position": list(_position(foreign[0]))})
    absent = [a for a, key in zip(placements, keys, strict=True) if states[key] == "unplaced"]
    if not absent and all(states[key] == "installed" for key in keys):
        ledger = active_material_ledger()
        if build and ledger is not None and ledger.project_is_active(name):
            ledger.complete(name)
        return True
    if not build:
        return False
    if absent:
        from orchestrator.science_feedstocks import _placeable
        from orchestrator.stage_chemical import _ensure_plan_construction_coverage

        if not _placeable(client, absent):
            raise StuckError(f"{name}: blocked plate trunk placement", code="foundation_trunk_site_wait", state="planned")
        plan = _plan(surface, force, name, absent)
        _submit(client, bridge, surface, plan, name, emit, require_funded=True, max_retries=0,
                stage_coverage=lambda: _ensure_plan_construction_coverage(client, bridge, surface, force, plan, emit))
    raise WorkStateSignal(f"{name} awaits construction", code="science_source_construction", state="constructing",
                          classification="intended_difficulty", details={"owner": name})


def _other_trunk_reserved_tiles(bridge, surface, force, row):
    """Protect other plate trunks' spines, allocated branches and next aprons during bypass search."""
    if not getattr(bridge, "episode_id", None) or not getattr(bridge, "script_output", None):
        return set()
    tiles = set()
    for item, other in _load(_path(bridge, surface, force), bridge.episode_id).items():
        if other["priority_trunk"] == row["priority_trunk"]:
            continue
        state = SimpleNamespace(recipe=item, origin=other["origin"], variant=other["variant"],
                                vertical_mirror=other["vertical_mirror"], furnace_count=other["source_tier"])
        try:
            spine = _spine(state, other)
        except StuckError:
            spine = ()
        tiles.update(tile for a in spine for tile in entity_footprint_tiles(a))
        tiles.update(tile for port in other["consumer_ports"].values()
                     for a in shared_consumer_placements(other, port) for tile in entity_footprint_tiles(a))
        tiles.update(_branch_apron(other, next_shared_consumer_port(other)))
    return tiles


def _direct_port(client, bridge, surface, force, row):
    """Choose the clearer straight outlet before paying for a crossing or a bypass."""
    from orchestrator.dedicated_science import owned_science_layout_tiles
    from orchestrator.science_feedstocks import _district_reserved_tiles, _placeable, owned_feedstock_power_tiles

    south = next_shared_consumer_port(row)
    config = active_session_config()
    if not config or not getattr(config, "compact_science_rows", False):
        return south
    north = next_shared_consumer_port(row, north=True)
    x, y = map(math.floor, south["trunk_continuation"][:2])
    survey = live_base.transport_occupancy_snapshot(client, surface, (x - 4, y - 9), (x + 2, y + 10)).occupancy
    blocked = (_district_reserved_tiles(bridge) | owned_feedstock_power_tiles(bridge, surface, force)
               | _other_trunk_reserved_tiles(bridge, surface, force, row) | owned_science_layout_tiles(bridge)
               | _smelter_tiles(row))
    blocked.update(tile for occ in survey.occupants for tile in occ.tiles)
    blocked.update(tile for tile, way in belt_discharges(survey.occupants)
                   if (tile, way) != ((x - 2, y), "east"))
    used = [port["port"][2] for port in row["consumer_ports"].values()]

    def rank(candidate):
        px, py, heading = candidate["port"]
        dy = DIRECTION_VECTORS[heading][1]
        clear = next((i for i in range(1, 8) if (math.floor(px), math.floor(py) + dy * i) in blocked), 8)
        return -clear, used.count(heading)

    for candidate in sorted((south, north), key=rank):
        if blocked.isdisjoint(_branch_apron(row, candidate)) and _placeable(
                client, shared_consumer_placements(row, candidate)):
            return candidate
    return south  # The existing guarded bypass handles blocked heads.


def _smelter_port(client, bridge, surface, force, row):
    """ops_steel_outlet_room: the nearest outlet on this trunk with room for a powered steel furnace.

    An ordinary outlet only checks its own two-tile exit. In 16 of 43 long 2026-12-22 runs a science row
    then stood on the land the furnace needed, and engines and rails never got steel. The trunk may run on
    as plain belt, as the surface bypass does, until one side has room.
    """
    from orchestrator import science_feedstocks as feed
    from orchestrator.dedicated_science import owned_science_layout_tiles

    head = next_shared_consumer_port(row)["trunk_continuation"]
    dx = int(DIRECTION_VECTORS[head[2]][0])
    if not dx:
        return None
    x, y = math.floor(head[0]) - 3 * dx, math.floor(head[1])
    ends = sorted((x - 2 * dx, x + (_MAX_SURFACE_GAP + 8) * dx))
    survey = live_base.transport_occupancy_snapshot(client, surface, (ends[0], y - 13), (ends[1], y + 14)).occupancy
    _, path = feed._identity(bridge, surface, force)
    blocked = (feed._reserved_tiles(feed._load(path, bridge.episode_id), bridge=bridge).keys()
               | _other_trunk_reserved_tiles(bridge, surface, force, row) | owned_science_layout_tiles(bridge)
               | _smelter_tiles(row))
    blocked.update(tile for occ in survey.occupants for tile in occ.tiles)
    blocked.update(tile for tile, way in belt_discharges(survey.occupants) if (tile, way) != ((x + dx, y), head[2]))
    used = [port["port"][2] for port in row["consumer_ports"].values()]
    sides = sorted(("south", "north"), key=used.count)
    for gap in range(_MAX_SURFACE_GAP + 1):
        if gap and (x + gap * dx, y) in blocked:
            return None
        for heading in sides:
            port = next_shared_consumer_port(row, trunk_gap=gap, surface_gap=bool(gap), north=heading == "north")
            placements = shared_consumer_placements(row, port)
            if not blocked.isdisjoint(_branch_apron(row, port)) or not feed._placeable(client, placements):
                continue
            own = {tile for a in placements for tile in entity_footprint_tiles(a)}
            for side in (dx, -dx):
                cell, pole = feed.outlet_smelter(port["port"], side)
                tiles = {tile for a in cell for tile in entity_footprint_tiles(a)} | {tuple(map(math.floor, pole))}
                if not blocked.isdisjoint(tiles) or tiles & own:
                    continue
                pole = {"action_type": "place_ghost", "entity": "medium-electric-pole",
                        "position": {"x": pole[0], "y": pole[1]}}
                if feed._placeable(client, [*cell, pole]) and (
                        feed._has_source_power_site(client, cell, blocked | own)
                        or feed._ore_power_fallback("steel-plate")
                        and feed._has_source_power_site(client, cell, blocked | own, allow_ore=True)):
                    return {**port, "smelter_side": side}
    return None


def _new_port(client, bridge, surface, force, row, item, consumer, emit):
    config = active_session_config()
    if config and getattr(config, "steel_outlet_room", False) and item == "iron-plate" and consumer.endswith("/steel-plate"):
        port = _smelter_port(client, bridge, surface, force, row)
        emit(f"  STEEL OUTLET ROOM (ops_steel_outlet_room): {consumer} "
             + (f"outlet {tuple(port['port'])} has room for its furnace, after {port.get('trunk_gap', 0)} extra belts"
                if port else "has no outlet with room for a furnace; using the ordinary one"))
        if port is not None:
            return port
    return _direct_port(client, bridge, surface, force, row)


def _bypass_surface_approach(client, row, head, blocked, occupancy):
    """Last-choice bounded straight surface continuation past blocked splitter outlets."""
    from orchestrator.science_feedstocks import _placeable

    x, y = map(math.floor, head)
    dx, dy = DIRECTION_VECTORS[row["priority_trunk"][2]]
    inlets = {tile for o in occupancy.occupants if (o.name or "").endswith(_BELT_INLETS) for tile in o.tiles}
    for gap in range(1, _MAX_SURFACE_GAP + 1):
        # Any obstacle or foreign discharge on the straight trunk lane blocks this gap and every longer one.
        if (x + gap * dx, y + gap * dy) in blocked:
            break
        port = next_shared_consumer_port(row, trunk_gap=gap, surface_gap=True)
        if blocked & _branch_apron(row, port):
            continue
        placements = shared_consumer_placements(row, port)
        if tuple(map(math.floor, _position(placements[4]))) != (x + dx, y + dy):
            return None
        own_tiles = {tile for a in placements for tile in entity_footprint_tiles(a)}
        outgoing = {
            (tx + adx, ty + ady)
            for a in placements
            for adx, ady in (DIRECTION_VECTORS[a["direction"]],)
            for tx, ty in entity_footprint_tiles(a)
        } - own_tiles
        if outgoing & inlets:
            continue
        if _placeable(client, placements):
            return port
    return None


def _bypass_unbuilt_branch(client, bridge, surface, force, row, consumer, head, owner):
    """Find a straight underground (or last-choice surface) approach to the first clear downstream packet."""
    from orchestrator.science_feedstocks import _district_reserved_tiles, _placeable, owned_feedstock_power_tiles

    previous = row["consumer_ports"][consumer]
    placements = shared_consumer_placements(row, previous)
    if not _is_unsubmitted_branch(client, bridge, surface, force, placements, owner):
        return None

    belt = row["belt_type"]
    reach = live_base.belt_underground_reach(client, belt.replace("transport-belt", "underground-belt"))
    row = {**row, "consumer_ports": {key: port for key, port in row["consumer_ports"].items() if key != consumer}}
    reserved = (_district_reserved_tiles(bridge) | owned_feedstock_power_tiles(bridge, surface, force)
                | _other_trunk_reserved_tiles(bridge, surface, force, row))
    if (terminal := _deliberately_empty_tip(client, surface, force, row, head)) is not None:
        # A packet entering past the empty tip would leave the trunk cut; only a fresh entrance on it fits.
        config = active_session_config()
        if not (config and config.trunk_head_underground_bypass):
            return None
        port = _bypass_empty_head(client, surface, force, row, terminal, reach, reserved)
        return None if port is None else {**port, "rate": previous["rate"]}
    trunk_heading = row["priority_trunk"][2]
    dx, dy = DIRECTION_VECTORS[trunk_heading]
    x, y = map(math.floor, head)
    occupancy = live_base.transport_occupancy_snapshot(
        client, surface, (x - 2 * reach, y - 1),
        (max(x + 3 * reach + 5, x + _MAX_SURFACE_GAP + 5), y + 4),
    ).occupancy
    # Only the standing head may discharge into the first tile of the new branch.
    blocked = reserved | {tile for o in occupancy.occupants for tile in o.tiles}
    blocked.update(tile for tile, way in belt_discharges(occupancy.occupants)
                   if (tile, way) != ((x + dx, y + dy), trunk_heading))
    for gap in range(2, min(reach, UNDERGROUND_REACH[belt]) + 2):
        port = next_shared_consumer_port(row, trunk_gap=gap)
        if blocked & _branch_apron(row, port):
            continue
        placements = shared_consumer_placements(row, port)
        entrance, exit_ = [
            UndergroundEndpoint(tuple(map(math.floor, _position(a))), a["entity"], a["direction"], a["underground_type"])
            for a in placements[-2:]
        ]
        if (not occupancy.underground_pairing_conflicts((entrance, exit_), {entrance.tile: exit_.tile}, reach=reach)
                and _placeable(client, placements)):
            return {**port, "rate": previous["rate"]}
    config = active_session_config()
    if config and config.trunk_head_underground_bypass:
        head_sig = live_base.entity_signatures_at(client, surface, force, [head]).get(head, {})
        foreign_into_head = any(
            tile == (x, y) and way != trunk_heading
            for tile, way in belt_discharges(occupancy.occupants)
        )
        # entity_signatures_at reports native integer directions (east=4); compare through the template matcher.
        head_ready = (_matches_signature({"entity": belt, "direction": trunk_heading}, head_sig)
                      and not foreign_into_head)
        if head_ready and (x, y) not in reserved:
            blocked_head = blocked - {(x, y)}
            max_gap = min(reach, UNDERGROUND_REACH[belt] + 1)
            for gap in range(2, max_gap + 1):
                port = next_shared_consumer_port(row, trunk_gap=gap, head_underground=True)
                if blocked_head & _branch_apron(row, port):
                    continue
                placements = shared_consumer_placements(row, port)
                entrance, exit_ = [
                    UndergroundEndpoint(
                        tuple(map(math.floor, _position(a))), a["entity"], a["direction"], a["underground_type"],
                    )
                    for a in placements[-2:]
                ]
                fresh = [a for a in placements if _position(a) != head]
                if (not occupancy.underground_pairing_conflicts((entrance, exit_), {entrance.tile: exit_.tile}, reach=reach)
                        and _placeable(client, fresh)):
                    return {**port, "rate": previous["rate"]}
        if head_ready:
            port = _bypass_surface_approach(client, row, head, blocked, occupancy)
            if port is None and (x, y) not in reserved:
                port = _bypass_standing_relay(client, surface, force, row, head, reach, reserved)
            if port is not None:
                return {**port, "rate": previous["rate"]}
    return None


def _bypass_standing_relay(client, surface, force, row, head, reach, reserved):
    """Last choice: two short tunnels from the tile past the standing head, which stays untouched.

    For consecutive crossings that exceed one tunnel and every surface step (W12 s206151: the last iron
    branch past a standing head). Spans are ``head_relay - 1`` and ``trunk_gap - head_relay - 2``.
    Only after every such port fails, the same pairs are tried back to back (``compact_relay``, spans
    ``head_relay`` and ``trunk_gap - head_relay - 2``) when no surface belt fits between the crossings.
    """
    from orchestrator.science_feedstocks import _placeable

    belt = row["belt_type"]
    span = min(reach, UNDERGROUND_REACH[belt])
    heading = row["priority_trunk"][2]
    dx, dy = DIRECTION_VECTORS[heading]
    x, y = map(math.floor, head)
    entrance = (x + dx, y + dy)
    ports = [next_shared_consumer_port(row, trunk_gap=gap, head_relay=relay, compact_relay=compact)
             for compact in (False, True)
             for gap in range(7, 2 * span + 4) for relay in range(3, gap - 3)
             if relay - (0 if compact else 1) <= span and 2 <= gap - relay - 2 <= span]
    aprons = [_branch_apron(row, port) for port in ports]
    tiles = set().union(*aprons) | {(x, y)}
    # A neighboring endpoint within reach can have its current peer another full span away.
    margin = 2 * reach
    occupancy = live_base.transport_occupancy_snapshot(
        client, surface, (min(t[0] for t in tiles) - margin, min(t[1] for t in tiles) - margin),
        (max(t[0] for t in tiles) + margin + 1, max(t[1] for t in tiles) + margin + 1),
    ).occupancy
    # Only the standing head may discharge into the first entrance; no packet tile may already hold hardware.
    occupied = {tile for o in occupancy.occupants for tile in o.tiles}
    blocked = reserved | occupied
    blocked.update(tile for tile, way in belt_discharges(occupancy.occupants) if (tile, way) != (entrance, heading))
    inlets = {tile for o in occupancy.occupants if (o.name or "").endswith(_BELT_INLETS) for tile in o.tiles}
    for port, apron in zip(ports, aprons, strict=True):
        placements = shared_consumer_placements(row, port)
        if tuple(map(math.floor, _position(placements[4]))) != entrance or blocked & apron:
            continue
        # Spend two underground pairs only for two real crossings. A blocked
        # outlet or a reservation alone does not justify tunnelling a clear lane.
        relay = port["head_relay"]
        first = relay + 1 if port.get("compact_relay") else relay
        spans = (range(2, first), range(relay + 3, port["trunk_gap"]))
        if not all(any((x + i * dx, y + i * dy) in occupied for i in offsets) for offsets in spans):
            continue
        own = {tile for a in placements for tile in entity_footprint_tiles(a)}
        # No surface placement may side-load a foreign line; tunnel entrances discharge underground.
        outgoing = {(tx + adx, ty + ady) for a in placements if a.get("underground_type") != "input"
                    for adx, ady in (DIRECTION_VECTORS[a["direction"]],)
                    for tx, ty in entity_footprint_tiles(a)} - own
        ends = [UndergroundEndpoint(tuple(map(math.floor, _position(a))), a["entity"], a["direction"],
                                    a["underground_type"]) for a in placements[4:] if a.get("underground_type")]
        pairs = {ends[0].tile: ends[1].tile, ends[2].tile: ends[3].tile}
        if (not outgoing & inlets
                and not occupancy.underground_pairing_conflicts(tuple(ends), pairs, reach=reach)
                and _placeable(client, placements)):
            return port
    return None


def _deliberately_empty_tip(client, surface, force, row, head):
    """The last packet's placements when its terminal tile was left empty before a foreign line, else None.

    _extension_feeds_foreign_line omits that tile, so the trunk walk ends one tile short at ``head``.
    """
    if not row["consumer_ports"]:
        return None
    hx, hy = DIRECTION_VECTORS[row["priority_trunk"][2]]
    last = max(row["consumer_ports"].values(),
               key=lambda p: p["trunk_continuation"][0] * hx + p["trunk_continuation"][1] * hy)
    terminal = shared_consumer_placements(row, last)
    tip = _position(terminal[2])
    dx, dy = DIRECTION_VECTORS[terminal[2]["direction"]]
    if tuple(head) != (tip[0] - dx, tip[1] - dy):
        return None
    sigs = live_base.entity_signatures_at(client, surface, force, [head, tip])
    if (sigs.get(tip) or {}).get("name") != "NONE" or not _matches_signature(terminal[1], sigs.get(head)):
        return None
    return terminal if _extension_feeds_foreign_line(client, surface, force, row, terminal) else None


def _bypass_empty_head(client, surface, force, row, terminal, reach, reserved):
    """A fresh head_underground port whose entrance sits on the empty tip, or None when none fits.

    The standing continuation feeds the entrance and nothing is retired. One tunnel is tried first, then
    two short tunnels joined by one surface belt for consecutive crossing lines (W2 s206151: northbound
    lines at x29.5 and x33.5 exceed one yellow tunnel). With ``ops_trunk_outlet_source_interface``,
    whose consumer routes start at an outlet tunnel exit, the same crossings are retried last with the
    outlet tunnelled under a foreign lane on its approach (W6 s206152: a westbound line one tile below
    every candidate outlet, beside the northbound line at x26.5 that the head crosses).
    """
    from orchestrator.science_feedstocks import _placeable

    belt = row["belt_type"]
    entrance = tuple(map(math.floor, _position(terminal[2])))
    if entrance in reserved:
        return None
    span = min(reach, UNDERGROUND_REACH[belt])
    candidates = [dict(trunk_gap=gap) for gap in range(2, span + 1)]
    candidates += [dict(trunk_gap=gap, head_relay=relay) for gap in range(6, 2 * span + 3)
                   for relay in range(3, gap - 2) if relay - 1 <= span and gap - relay - 1 <= span]
    ports = [next_shared_consumer_port(row, head_underground=True, fresh_head=True, **c) for c in candidates]
    config = active_session_config()
    if config and config.trunk_outlet_source_interface:
        ports += [{**port, "outlet_tunnel": distance} for port in ports for distance in range(2, span + 1)]
    aprons = [_branch_apron(row, port) for port in ports]
    tiles = set().union(*aprons) | {entrance}
    # A neighboring endpoint within reach can have its current peer another full span away.
    margin = 2 * reach
    occupancy = live_base.transport_occupancy_snapshot(
        client, surface, (min(t[0] for t in tiles) - margin, min(t[1] for t in tiles) - margin),
        (max(t[0] for t in tiles) + margin + 1, max(t[1] for t in tiles) + margin + 1),
    ).occupancy
    heading = terminal[2]["direction"]
    # Only the standing continuation may discharge into the fresh entrance.
    blocked = reserved | {tile for o in occupancy.occupants for tile in o.tiles}
    blocked.update(tile for tile, way in belt_discharges(occupancy.occupants) if (tile, way) != (entrance, heading))
    for port, apron in zip(ports, aprons, strict=True):
        placements = shared_consumer_placements(row, port)
        if tuple(map(math.floor, _position(placements[4]))) != entrance or blocked & apron:
            continue
        tunnel = bool(port.get("outlet_tunnel"))
        ends = [UndergroundEndpoint(tuple(map(math.floor, _position(a))), a["entity"], a["direction"],
                                    a["underground_type"])
                for a in (placements[4:-1] if tunnel else placements[4:]) if a.get("underground_type")]
        if tunnel:
            # The outlet pair: its entrance replaces the outlet belt and its exit is the last placement.
            ends += [UndergroundEndpoint(tuple(map(math.floor, _position(a))), a["entity"], a["direction"],
                                         a["underground_type"]) for a in (placements[3], placements[-1])]
        pairs = {ends[i].tile: ends[i + 1].tile for i in range(0, len(ends), 2)}
        if (not occupancy.underground_pairing_conflicts(tuple(ends), pairs, reach=reach)
                and _placeable(client, placements)):
            return port
    return None


_BELT_INLETS = ("transport-belt", "underground-belt", "splitter", "loader")
_NATIVE_DIRECTION = {0: "north", 4: "east", 8: "south", 12: "west"}


def _is_unsubmitted_branch(client, bridge, surface, force, placements, owner):
    """True when none of the branch's placements stand on the map and ``owner`` has no returned plan."""
    signatures = live_base.entity_signatures_at(client, surface, force, list(map(_position, placements)))
    if any(_matches_signature(a, signatures.get(_position(a))) for a in placements):
        return False
    journal = getattr(bridge, "operation_invocations", None)
    if journal is not None and any(
        phase["name"] == owner for entry in journal.returned_plans(phase_prefixes=(owner,))
        for phase in entry["plan"]["phases"]
    ):
        return False
    return True


def _outlet_discharge_target(port, placements):
    """Center coordinate immediately downstream of the branch outlet, or its outlet tunnel exit."""
    outlet = placements[-1] if port.get("outlet_tunnel") else placements[3]
    ox, oy = _position(outlet)
    dx, dy = DIRECTION_VECTORS[outlet["direction"]]
    return (ox + dx, oy + dy)


def _outlet_feeds_foreign_line(client, surface, force, row, port, placements):
    """Target position when an outlet (or its tunnel exit) would discharge into an existing foreign belt or ghost."""
    target = _outlet_discharge_target(port, placements)
    tx, ty = target
    tile = (math.floor(tx), math.floor(ty))
    # 1x1 belts/undergrounds/loaders sit at ``target``; 2x1 splitters covering ``tile`` sit 0.5 tiles away.
    probes = (target, (tx, ty - 0.5), (tx, ty + 0.5), (tx - 0.5, ty), (tx + 0.5, ty))
    signatures = live_base.entity_signatures_at(client, surface, force, probes)
    for probe in probes:
        found = signatures.get(probe) or {}
        name = str(found.get("name", ""))
        if not name.endswith(_BELT_INLETS):
            continue
        if probe != target:
            direction = _NATIVE_DIRECTION.get(found.get("direction"))
            if not name.endswith("splitter") or direction is None:
                continue
            if tile not in entity_footprint_tiles(
                {"entity": name, "position": {"x": probe[0], "y": probe[1]}, "direction": direction}
            ):
                continue
        if not any(_position(a) == probe and _matches_signature(a, found)
                   for entry in row["consumer_ports"].values() for a in shared_consumer_placements(row, entry)):
            return target
    return None


def _fresh_outlet_foreign_discharge(client, bridge, surface, force, row, port, placements, owner):
    """Discharge target when a fresh unsubmitted branch outlet would feed a foreign belt or ghost, else None."""
    target = _outlet_feeds_foreign_line(client, surface, force, row, port, placements)
    if target is None:
        return None
    if not _is_unsubmitted_branch(client, bridge, surface, force, placements, owner):
        return None
    return target


def _outlet_tunnel_for_unbuilt_branch(client, bridge, surface, force, row, consumer, owner):
    """Reuse validated safe outlet-tunnel logic for a fresh unsubmitted branch when enabled and placeable."""
    from orchestrator.science_feedstocks import _district_reserved_tiles, _placeable, owned_feedstock_power_tiles

    config = active_session_config()
    if not (config and config.trunk_outlet_source_interface):
        return None
    previous = row["consumer_ports"][consumer]
    if previous.get("outlet_tunnel"):
        return None
    placements = shared_consumer_placements(row, previous)
    if not _is_unsubmitted_branch(client, bridge, surface, force, placements, owner):
        return None
    distance = _outlet_tunnel_reach(client, bridge, surface, force, row, previous)
    if distance is None:
        return None
    candidate = {**previous, "outlet_tunnel": distance}
    reserved = (_district_reserved_tiles(bridge) | owned_feedstock_power_tiles(bridge, surface, force)
                | _other_trunk_reserved_tiles(bridge, surface, force, row))
    if reserved & _branch_apron(row, candidate):
        return None
    candidate_placements = shared_consumer_placements(row, candidate)
    omit_head = _extension_feeds_foreign_line(client, surface, force, row, candidate_placements)
    install_candidate = [a for i, a in enumerate(candidate_placements) if i != 2] if omit_head else candidate_placements
    signatures = live_base.entity_signatures_at(client, surface, force, list(map(_position, install_candidate)))
    if any((signatures.get(_position(a)) or {}).get("name") != "NONE" for a in install_candidate):
        return None
    if not _placeable(client, install_candidate):
        return None
    return candidate


def _extension_feeds_foreign_line(client, surface, force, row, placements):
    """True while an unbuilt trunk extension would discharge into a belt line this row does not own.

    The packet then stops at its continuation belt so the consumer outlet still works and
    no plate side-loads onto the foreign line. A built extension stays as found.
    Native W2 s206151: iron-plate branch 3's terminal (28.5,-22.5) east fed a northbound
    iron-stick belt that predated it (12 foreign_belt failures).
    """
    extension = placements[2]
    ex, ey = _position(extension)
    dx, dy = DIRECTION_VECTORS[extension["direction"]]
    target = (ex + dx, ey + dy)
    signatures = live_base.entity_signatures_at(client, surface, force, [(ex, ey), target])
    found = signatures.get(target) or {}
    if (signatures.get((ex, ey)) or {}).get("name") != "NONE" or not str(found.get("name", "")).endswith(_BELT_INLETS):
        return False
    owned = [a for port in row["consumer_ports"].values() for a in shared_consumer_placements(row, port)
             if _position(a) == target]
    return not any(_matches_signature(a, found) for a in owned)


def _retire_head_belt_if_present(client, bridge, surface, force, row, port, placements, owner, emit):
    """Remove the owned terminal belt at entrance_pos before installing a head_underground bypass."""
    # A fresh entrance was allocated on an empty tile; whatever stands there now is not the old head.
    if not port.get("head_underground") or port.get("fresh_head"):
        return
    entrance_pos = _position(placements[-3] if port.get("outlet_tunnel") else placements[-2])
    heading = port["trunk_continuation"][2]
    sig = live_base.entity_signatures_at(client, surface, force, [entrance_pos]).get(entrance_pos, {})
    if _matches_signature({"entity": row["belt_type"], "direction": heading}, sig):
        remove = [{
            "action_type": "remove_entity",
            "entity": row["belt_type"],
            "position": {"x": entrance_pos[0], "y": entrance_pos[1]},
            "direction": heading,
        }]
        plan = _plan(surface, force, f"{owner}_retire_head", remove)
        _submit(client, bridge, surface, plan, f"{owner}_retire_head", emit, require_funded=False, max_retries=0)
        raise WorkStateSignal(
            f"{owner} awaits construction", code="science_source_construction",
            state="constructing", classification="intended_difficulty", details={"owner": owner},
        )


def _outlet_tunnel_reach(client, bridge, surface, force, row, entry):
    """Shortest straight outlet tunnel past a foreign approach occupant, or None when none is needed or fits."""
    from orchestrator.science_feedstocks import _district_reserved_tiles, _placeable, owned_feedstock_power_tiles
    from planners.belt_bridge import _underground_action

    belt = row["belt_type"]
    underground = belt.replace("transport-belt", "underground-belt")
    px, py, heading = entry["port"]
    dx, dy = DIRECTION_VECTORS[heading]
    reach = min(live_base.belt_underground_reach(client, underground), UNDERGROUND_REACH[belt])
    x, y = math.floor(px), math.floor(py)
    occupancy = live_base.transport_occupancy_snapshot(
        client, surface, (x - reach - 2, y - reach - 2), (x + reach + 3, y + reach + 3),
    ).occupancy
    occupied = {tile for o in occupancy.occupants for tile in o.tiles}
    if (x + dx, y + dy) not in occupied:
        return None
    # The exit and the consumer route's first tile need clear, unreserved ground and no foreign inflow.
    blocked = (occupied | _district_reserved_tiles(bridge) | owned_feedstock_power_tiles(bridge, surface, force)
               | reserved_branch_tiles(bridge, surface, force))
    blocked.update(tile for tile, _heading in belt_discharges(occupancy.occupants))
    entrance = UndergroundEndpoint((x, y), underground, heading, "input")
    for distance in range(2, reach + 1):
        exit_tile = (x + distance * dx, y + distance * dy)
        if {exit_tile, (exit_tile[0] + dx, exit_tile[1] + dy)} & blocked:
            continue
        exit_ = UndergroundEndpoint(exit_tile, underground, heading, "output")
        if (not occupancy.underground_pairing_conflicts((entrance, exit_), {entrance.tile: exit_.tile}, reach=reach)
                and _placeable(client, [_underground_action(exit_tile, belt, heading, "output")])):
            return distance
    return None


def outlet_route_source(client, bridge, surface, force, item, port, *, convert=False, emit=print):
    """Where a consumer route starts behind an owned trunk outlet: the outlet, or its tunnel exit.

    With ``ops_trunk_outlet_source_interface`` and ``convert``, an outlet whose approach tile
    carries a foreign entity is rebuilt as an underground pair under it. The installed outlet belt
    otherwise discharges into that entity and the consumer route has no legal first tile.
    """
    config = active_session_config()
    if not (config and config.trunk_outlet_source_interface):
        return port
    if not getattr(bridge, "episode_id", None) or not getattr(bridge, "script_output", None):
        return port
    path = _path(bridge, surface, force)
    if not path.exists():
        return port
    with path.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        rows = _load(path, bridge.episode_id)
        row = rows.get(item)
        match = next(((index, entry) for index, (_key, entry) in enumerate(_ordered_ports(row))
                      if list(entry["port"]) == list(port)), None) if row else None
        if match is None:
            return port
        index, entry = match
        px, py, heading = entry["port"]
        dx, dy = DIRECTION_VECTORS[heading]
        if distance := entry.get("outlet_tunnel"):
            return [px + distance * dx, py + distance * dy, heading]
        if not convert:
            return port
        distance = _outlet_tunnel_reach(client, bridge, surface, force, row, entry)
        if distance is None:
            return port
        entry["outlet_tunnel"] = distance
        _save(path, bridge.episode_id, surface, force, rows)
        owner = f"foundation_branch_{item}_{index}"
        emit(f"  TRUNK OUTLET TUNNEL (ops_trunk_outlet_source_interface): {owner} outlet at ({px}, {py}) "
             f"tunnels {distance} tiles {heading} under a foreign approach occupant")
        sig = live_base.entity_signatures_at(client, surface, force, [(px, py)]).get((px, py), {})
        if _matches_signature({"entity": row["belt_type"], "direction": heading}, sig):
            remove = [{"action_type": "remove_entity", "entity": row["belt_type"],
                       "position": {"x": px, "y": py}, "direction": heading}]
            _submit(client, bridge, surface, _plan(surface, force, f"{owner}_retire_outlet", remove),
                    f"{owner}_retire_outlet", emit, require_funded=False, max_retries=0)
    # The next endpoint pass installs the tunnel and verifies its flow before any consumer routes from it.
    raise WorkStateSignal(f"{owner} outlet tunnel awaits construction", code="science_source_construction",
                          state="constructing", classification="intended_difficulty",
                          details={"owner": owner, "outlet_tunnel": distance, "port": list(entry["port"])})


def _growth_on_spine(client, surface, force, district, state, spine):
    """Return the pending tier and its entities already standing on tiles of an unshared spine placement.

    amend_refinery_delta hands overlapping spine belts to the cutover only when
    the trunk row exists at growth time. A row allocated later finds the growth
    packet's own entities (e.g. its End splitter) on the standing-tier spine.
    """
    binding = district.pending_refinery_growth if district is not None else None
    tier = binding["target_tier"] if binding else getattr(district, "refinery_growth_target", None)
    if not tier:
        return None, []
    target = [a for a in actions(generate_managed_refinery_plan(
        state.recipe, tier, origin_x=state.origin[0], origin_y=state.origin[1],
        variant=state.variant, vertical_mirror=state.vertical_mirror,
    )) if a["action_type"] == "place_ghost"]
    tiles = set().union(*(entity_footprint_tiles(a) for a in spine if a not in target))
    rivals = [a for a in target if entity_footprint_tiles(a) & tiles]
    if not rivals:
        return tier, []
    keys = [(a["entity"], _position(a)) for a in rivals]
    states = live_base.construction_entity_states(client, surface, force, keys)
    return tier, [a for a, key in zip(rivals, keys, strict=True) if states.get(key, "unplaced") != "unplaced"]


def _verify_flow(client, surface, force, item, edges):
    """Require the engine's installed neighbors and reject a foreign feed into the published spine."""
    lua = """
local s=game.surfaces[SURFACE]
local f=game.forces[FORCE]
local function at(p)
  local e=s.find_entities_filtered{position=p,radius=0.01,force=f,
     type={'transport-belt','splitter','underground-belt'}}[1]
  if e and not e.to_be_deconstructed() then return e end
end
for _,edge in ipairs(helpers.json_to_table(EDGES)) do
  local source,destination=at(edge[1]),at(edge[2])
  if not source or not destination then rcon.print('missing') return end
  local second=edge[3] and at(edge[3])
  local second_linked=false
  local under=source.type=='underground-belt' and destination.type=='underground-belt'
  local tunnel=under and source.belt_to_ground_type=='input'
  local linked=tunnel and destination.belt_to_ground_type=='output'
    and source.underground_belt_neighbour==destination
  -- Two undergrounds are either one tunnel (input->paired output) or an adjacent surface
  -- handoff (output->next input, same direction, native neighbour link); any other role fails.
  if under and not tunnel and not (source.belt_to_ground_type=='output'
      and destination.belt_to_ground_type=='input' and source.direction==destination.direction) then
    rcon.print('disconnected') return
  end
  for _,e in pairs(destination.belt_neighbours.inputs) do
    if e==source then
      if not tunnel then linked=true end
    elseif e==second then second_linked=true
    else rcon.print('foreign_inlet') return end
  end
  if not linked or (edge[3] and not second_linked) then rcon.print('disconnected') return end
  if destination.type=='transport-belt' then
    for i=1,2 do
      for _,stack in pairs(destination.get_transport_line(i).get_contents()) do
        if stack.name~=ITEM then rcon.print('mixed_item') return end
      end
    end
  end
end
rcon.print('verified')
"""
    lua = (lua.replace("SURFACE", json.dumps(surface)).replace("FORCE", json.dumps(force))
           .replace("EDGES", json.dumps(json.dumps(edges))).replace("ITEM", json.dumps(item)))
    return live_base.run_silent_command(client, lua).strip() == "verified"


def endpoint(client, bridge, surface, force, item, consumer, *, rate=None, emit=print):
    """Reserve throughput and return the same installed belt endpoint on every retry."""
    build = rate is not None
    if item not in PLATES or not isinstance(consumer, str) or not consumer:
        raise ValueError("Foundation plate requires a named consumer")
    if build and (type(rate) not in (int, float) or not math.isfinite(rate) or rate <= 0):
        raise ValueError("Foundation plate reservations require a positive finite rate")
    path = _path(bridge, surface, force)
    if build:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.with_suffix(".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            return _endpoint(client, bridge, surface, force, item, consumer, path, rate, emit)
    return _endpoint(client, bridge, surface, force, item, consumer, path, rate, emit)


def _recursive_row_demand(science, key, record, seen):
    """Trace effective output rate of a dedicated science row from downstream science packs."""
    if key in seen or key not in record["rows"]:
        return None
    row = record["rows"][key]
    if key in science.MINING_PRODUCTIVITY_PACKS:
        return science._recipe_rate(key, sum(p["count"] for p in row["packets"]))
    rates = row.get("science_rates")
    if not rates:
        return None
    total = 0.0
    for consumer, saved in rates.items():
        eff = saved
        if consumer in record["rows"] and consumer in LINE_RECIPES and key in LINE_RECIPES[consumer].get("ingredients", ()):
            c_out = _recursive_row_demand(science, consumer, record, seen | {key})
            if c_out is not None:
                c_spec = LINE_RECIPES[consumer]
                c_coeff = c_spec["amounts"][list(c_spec["ingredients"]).index(key)] / c_spec.get("product_amount", 1)
                eff = min(saved, c_out * c_coeff)
        total += eff
    if key in science.SHARED_INTERMEDIATES and row.get("logistic_target"):
        total += feeder_rate("inserter")
    return total


def _counted_port_rates(bridge, item, ports, *, all_rows=False, record=None):
    """Count dedicated rows at most at the plate their downstream science and mall tap draw.

    Bookings stay as stored. Any other port, or an unreadable science record, counts at its booking.
    """
    from orchestrator import dedicated_science as science  # lazy: dedicated_science imports this module

    counted = {key: port["rate"] for key, port in ports.items()}
    if record is None:
        try:
            record = science._load(SimpleNamespace(script_output=bridge.script_output, episode_id=bridge.episode_id))
        except (AttributeError, OSError, ValueError, KeyError, TypeError):
            return counted
    for key, port in ports.items():
        if not all_rows and key not in science.SHARED_INTERMEDIATES:
            continue
        row = record["rows"].get(key)
        spec = LINE_RECIPES.get(key, {})
        if not row or item not in spec.get("ingredients", ()):
            continue
        if all_rows:
            try:
                demand = _recursive_row_demand(science, key, record, frozenset())
            except (KeyError, TypeError, ValueError):
                continue
            if demand is None:
                continue
        else:
            if not row.get("science_rates"):
                continue
            try:
                _, demand = science._shared_demand(key, row, record, None, None, row.get("logistic_target"))
            except (KeyError, TypeError, ValueError):
                continue
        per_output = spec["amounts"][list(spec["ingredients"]).index(item)] / spec.get("product_amount", 1)
        counted[key] = min(port["rate"], demand * per_output)
    return counted


_STEEL_DISTRICT_CONSUMER = "steel-plate"  # autonomous_builder._steel_iron_trunk_port's consumer key


def _uncommitted_steel_draw(bridge, item, ports):
    """Return the steel district port's booking while its promotion is provably uncommitted, else 0.

    Lever ``ops_steel_port_uncommitted_release``: the port, its branch hardware and every other
    booking stay as stored. A recorded district, a science claim on the same key or any unreadable
    record means the draw is (or may be) committed, so it counts in full.
    """
    config = active_session_config()
    port = ports.get(_STEEL_DISTRICT_CONSUMER)
    if not (config and config.steel_port_uncommitted_release) or item != "iron-plate" or port is None:
        return 0.0
    ledger = active_material_ledger()
    episode = getattr(bridge, "episode_id", None)
    if (ledger is None or not episode or ledger.episode_id != episode
            or (ledger.surface, ledger.force) != ("nauvis", "player")):
        return 0.0
    district = ledger.projects.get("steel_district")
    if district is not None and district.state in {"constructing", "completed"}:
        return 0.0
    from orchestrator import dedicated_science as science  # lazy: dedicated_science imports this module
    from orchestrator import science_feedstocks as feedstocks

    try:
        # Missing episode files are not evidence of a spare port. Only an absent
        # district record is expected, since it precedes submission on the build path.
        feed_episode, feed_path = feedstocks._identity(bridge, "nauvis", "player")
        if ledger.path.parents[2] != feed_path.parents[3]:
            return 0.0
        try:
            ledger.path.with_suffix(".steel-district.json").lstat()
        except FileNotFoundError:
            pass
        else:
            return 0.0
        seed = json.loads(ledger.path.with_suffix(".steel-seed.json").read_bytes())
        if (seed["surface"], seed["force"]) != (ledger.surface, ledger.force) or not seed["phases"]:
            return 0.0
        record = science.decode_science_record(science._path(bridge).read_bytes(), episode)
        if _STEEL_DISTRICT_CONSUMER in record["rows"]:
            return 0.0
        sources = feedstocks.decode_feedstock_record(feed_path.read_bytes(), feed_episode)["sources"]
        if any(json.loads(key) == [item, _STEEL_DISTRICT_CONSUMER] for key in sources):
            return 0.0
        rate = port["rate"]
    except (AttributeError, OSError, ValueError, KeyError, TypeError):
        return 0.0
    return float(rate) if type(rate) in (int, float) and math.isfinite(rate) and rate > 0 else 0.0


def science_plate_supplies(bridge, outputs, tick, requester_draws):
    """Join this decision's district survey to one booking ledger per physical plate source."""
    from orchestrator import dedicated_science as science
    from planners.modular_science import PlateSupply

    supplies = dict.fromkeys(sorted(PLATES))
    try:
        trunks = _load(_path(bridge, "nauvis", "player"), bridge.episode_id)
        record = science._load(bridge) if trunks else None
    except (OSError, ValueError, TypeError, KeyError):
        return supplies
    for item in supplies:
        observed = outputs.get(item, {})
        scope = observed.get("scope", {})
        capacity = observed.get("capacity", {})
        origin = scope.get("origin")
        if (observed.get("source_tick") != tick or observed.get("source") != "saved_world_machine_survey"
                or (scope.get("episode_id"), scope.get("surface"), scope.get("force")) !=
                   (bridge.episode_id, "nauvis", "player")
                or not origin or observed.get("refinery_growth_target")
                or observed.get("installation", {}).get("complete") is False
                or not observed.get("expected_furnaces")
                or observed.get("expected_furnaces") != observed.get("known_statuses")
                or capacity.get("installed_furnaces") != observed["expected_furnaces"]
                or "plate_per_second" not in capacity):
            continue
        row = trunks.get(item)
        if row and row["origin"] != origin:
            continue
        # No extra live survey. If the normal economics read lacks this
        # item, protect the entire provider inserter allowance.
        requests = (requester_draws or {}).get(item)
        mall = feeder_rate("fast-inserter")
        if type(requests) is int and requests >= 0:
            mall = min(mall, requests / 60)
        plate_rate = capacity["plate_per_second"]
        if type(plate_rate) not in (float, int) or not math.isfinite(plate_rate) or plate_rate < 0:
            continue
        belt = row["belt_type"] if row else "transport-belt"
        bookings = _counted_port_rates(bridge, item, row["consumer_ports"], all_rows=True,
                                       record=record) if row else {}
        supplies[item] = PlateSupply(min(plate_rate, BELT_RATES[belt]), mall, bookings)
    return supplies


def _require_capacity(client, surface, force, state, row, belt, item, consumer, rate, *, bridge=None):
    facts = capacity_observations(client, surface, force, {item: state}).get(item)
    if facts is None:
        raise WorkStateSignal(f"{item} connected ore capacity is unverified", code="foundation_capacity_unknown",
                              state="supply_wait", classification="intended_difficulty", details={"item": item})
    # The existing provider remains an upstream customer with one fast inserter.
    # Reserve its design draw only up to current logistic demand at the requester horizon.
    requests = live_base.logistic_request_total(client, surface, force, item)
    mall = min(feeder_rate("fast-inserter"), requests / 60)
    reserved = sum(p["rate"] for k, p in row["consumer_ports"].items() if k != consumer)
    config = active_session_config()
    counted = {}
    if config and (config.trunk_science_draw or config.propagated_science_demand):
        others = {k: p for k, p in row["consumer_ports"].items() if k != consumer}
        counted = {
            "booked_reserved_rate": reserved,
            "counted_reserved_rate": sum(
                _counted_port_rates(bridge, item, others, all_rows=bool(config.propagated_science_demand)).values()
            ),
        }
        reserved = counted["counted_reserved_rate"]
    released = (0.0 if consumer == _STEEL_DISTRICT_CONSUMER else
                _uncommitted_steel_draw(bridge, item, row["consumer_ports"]))
    if released:
        # The steel port counts at its booking in both sums above; drop only that design draw.
        reserved -= released
        if "counted_reserved_rate" in counted:
            counted["counted_reserved_rate"] = reserved
        counted["uncommitted_steel_rate"] = released
    standing = min(facts["plate_per_second"], BELT_RATES[belt], BELT_RATES[row["belt_type"]])
    shortfall = reserved + mall + rate - standing
    if shortfall > 1e-9:
        _needs_extend(item, consumer, reason="foundation_plate_capacity",
                      standing_rate=standing, reserved_rate=reserved, baseline_rate=mall,
                      required_rate=rate, shortfall_rate=shortfall,
                      required_per_second=rate, reserved_per_second=reserved, mall_per_second=mall,
                      **counted, **facts)


def increase_installed_rate(client, bridge, surface, force, item, consumer, *, port, before, rate):
    """Compare-and-increase one allocation. Never build, relocate or release a branch."""
    if (item not in PLATES or not isinstance(consumer, str) or not consumer
            or any(type(r) not in (int, float) or not math.isfinite(r) for r in (before, rate))
            or not 0 < before < rate):
        raise ValueError("Expected a positive increase for a named plate consumer")
    path = _path(bridge, surface, force)
    if not path.exists():
        return None
    with path.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return _endpoint(client, bridge, surface, force, item, consumer, path, None, None,
                         increase=(port, before, rate))


def _endpoint(client, bridge, surface, force, item, consumer, path, rate, emit, *, increase=None):
    build = rate is not None
    rows = _load(path, bridge.episode_id)
    row = rows.get(item)
    if not build and (row is None or consumer not in row["consumer_ports"]):
        return None
    district = _district(bridge, surface, force, item)
    state = (committed_refinery(district) if district is not None
             else _discover_imported(client, surface, force, item))
    if state is None:
        if build:
            _needs_extend(item, consumer, reason="foundation_unverified")
        return None
    if (district is not None and (district.refinery_growth_target or district.pending_refinery_growth)
            and _cutover_has_started(bridge, surface, force, state)):
        if build:
            _needs_extend(item, consumer, reason="refinery_cutover_pending")
        return None
    source = output_belts(client, surface, force, state)
    if source is None:
        if build:
            _needs_extend(item, consumer, reason="foundation_output_unverified")
        return None
    tail, belt = source
    row = row or _choose_row(client, bridge, surface, force, state, belt)
    _verify_row(state, row)
    if row.get("balanced"):
        end = (tail[0] - 2, tail[1] + (0.5 if state.vertical_mirror else -0.5))
        signature = live_base.entity_signatures_at(client, surface, force, [end]).get(end)
        priority = "right" if state.vertical_mirror else "left"
        if (not signature or signature.get("name") not in {"splitter", "fast-splitter"}
                or signature.get("direction") != 4 or signature.get("output_priority") != priority):
            if build:
                _needs_extend(item, consumer, reason="foundation_output_unverified")
            return None
    ports = row["consumer_ports"]
    previous = ports.get(consumer)
    if build and (previous is None or rate > previous["rate"]):
        _require_capacity(client, surface, force, state, row, belt, item, consumer, rate, bridge=bridge)
        if previous is not None or not ports:
            ports[consumer] = {**(previous or _new_port(client, bridge, surface, force, row, item, consumer, emit)),
                               "rate": rate}
            rows[item] = row
            _save(path, bridge.episode_id, surface, force, rows)
    elif build and _uncommitted_steel_draw(bridge, item, {consumer: previous}):
        # Others were admitted without this uncommitted draw, so reuse at the same stored rate
        # re-admits the full booking before any district commits on the port.
        _require_capacity(client, surface, force, state, row, belt, item, consumer, previous["rate"], bridge=bridge)
    # One continuous spine. Recheck predecessor branches because each lies
    # on the transport path to later allocations.
    spine = _spine(state, row)
    if build:
        # The growth owns these tiles until its cutover; a belt ghost there is refused natively.
        tier, occupied = _growth_on_spine(client, surface, force, district, state, spine)
        if occupied:
            _needs_extend(item, consumer, reason="refinery_growth_owns_spine", target_furnaces=tier,
                          occupants=[{"entity": a["entity"], "position": list(_position(a)),
                                      "planned_direction": a.get("direction")} for a in occupied])
    consumers = [key for key, _ in _ordered_ports(row)]
    if consumer not in ports:
        consumers.append(consumer)
    first_head_ug = bool(consumers and ports.get(consumers[0], {}).get("head_underground"))
    spine_install = spine[:-1] if first_head_ug else spine
    if spine_install and not _install(client, bridge, surface, force, f"foundation_trunk_{item}", spine_install, emit, build=build):
        return None
    edges = []
    if row.get("balanced"):
        split, turn, *path_points = map(_position, spine_install)
        x, y = tail
        adapter = (x - 1, y)
        # The pickup is the only merge. Both its ordinary and side inputs must be present.
        edges.extend([(end, split), (split, turn), (end, adapter), (adapter, tail, turn)])
        path_points.insert(0, split)
    else:
        path_points = [tail, *map(_position, spine_install)]
    edges.extend(zip(path_points, path_points[1:]))
    trunk_head = path_points[-1]
    for index, key in enumerate(consumers):
        if key not in ports:
            # Finish predecessor packets before binding another outlet downstream.
            ports[key] = {**_new_port(client, bridge, surface, force, row, item, consumer, emit), "rate": rate}
            _save(path, bridge.episode_id, surface, force, rows)
        port = ports[key]
        placements = shared_consumer_placements(row, port)
        next_head_ug = bool(index + 1 < len(consumers) and ports.get(consumers[index + 1], {}).get("head_underground"))
        omit_head = next_head_ug or _extension_feeds_foreign_line(client, surface, force, row, placements)
        install_placements = [placements[0], placements[1], placements[3], *placements[4:]] if omit_head else placements
        owner = f"foundation_branch_{item}_{index}"
        foreign_discharge = build and _fresh_outlet_foreign_discharge(
            client, bridge, surface, force, row, port, placements, owner,
        )
        try:
            if foreign_discharge:
                raise StuckError(
                    f"{owner}: plate trunk outlet would discharge into a foreign belt",
                    code="foundation_trunk_site_wait",
                    state="planned",
                    details={"position": list(foreign_discharge), "outlet": list(port["port"][:2])},
                )
            if build and port.get("head_underground"):
                _retire_head_belt_if_present(client, bridge, surface, force, row, port, placements, owner, emit)
            installed = _install(client, bridge, surface, force, owner, install_placements, emit, build=build)
        except StuckError as error:
            if not build or error.code != "foundation_trunk_site_wait" or index != len(ports) - 1:
                raise
            candidate = None
            if port.pop("smelter_side", None) is not None and _is_unsubmitted_branch(
                    client, bridge, surface, force, placements, owner):
                # The land changed before the outlet was built. Look again; any other bypass keeps no furnace land.
                others = {**row, "consumer_ports": {k: p for k, p in ports.items() if k != key}}
                if (moved := _smelter_port(client, bridge, surface, force, others)) is not None:
                    candidate = {**moved, "rate": port["rate"]}
            if candidate is None:
                candidate = _bypass_unbuilt_branch(client, bridge, surface, force, row, key, trunk_head, owner)
            if candidate is None and foreign_discharge:
                candidate = _outlet_tunnel_for_unbuilt_branch(client, bridge, surface, force, row, key, owner)
            if candidate is None:
                raise
            candidate_placements = shared_consumer_placements(row, candidate)
            if _outlet_feeds_foreign_line(client, surface, force, row, candidate, candidate_placements):
                raise
            ports[key] = port = candidate
            _save(path, bridge.episode_id, surface, force, rows)
            placements = candidate_placements
            if port.get("head_underground"):
                _retire_head_belt_if_present(client, bridge, surface, force, row, port, placements, owner, emit)
            omit_head = _extension_feeds_foreign_line(client, surface, force, row, placements)
            installed = _install(client, bridge, surface, force, owner,
                                 [a for i, a in enumerate(placements) if i != 2] if omit_head else placements,
                                 emit, build=build)
        if not installed:
            return None
        tunnel_exit = _position(placements[-1]) if port.get("outlet_tunnel") else None
        body = placements[:-1] if tunnel_exit is not None else placements
        splitter, continuation, next_head, outlet, *approach = map(_position, body)
        if tunnel_exit is not None:
            edges.append((outlet, tunnel_exit))
        if omit_head:
            branch_path = [trunk_head, *approach, splitter, continuation]
            edges.extend(zip(branch_path, branch_path[1:]))
            edges.append((splitter, outlet))
            trunk_head = continuation
        else:
            branch_path = [trunk_head, *approach, splitter, continuation, next_head]
            edges.extend(zip(branch_path, branch_path[1:]))
            edges.append((splitter, outlet))
            trunk_head = next_head
        if key == consumer:
            if _verify_flow(client, surface, force, item, edges):
                if increase is not None:
                    expected, before, target = increase
                    if port["port"] != expected or port["rate"] != before:
                        return None
                    _require_capacity(client, surface, force, state, row, belt, item, consumer, target,
                                      bridge=bridge)
                    port["rate"] = target
                    _save(path, bridge.episode_id, surface, force, rows)
                if build and district is not None and foundation_provider_buffer.enabled():
                    # Opt-in: keep the owned tap provider from draining the verified trunk.
                    foundation_provider_buffer.apply(client, bridge, surface, force, item, district, state, emit)
                return tuple(port["port"])
            if build:
                raise WorkStateSignal(f"{item} plate trunk failed belt-flow readback",
                                      code="foundation_trunk_unverified", state="supply_wait",
                                      classification="intended_difficulty", details={"item": item})
            return None
    return None


def amend_refinery_delta(bridge, surface, force, state, target, delta):
    """Hand exact overlapping spine belts to the refinery's existing cutover."""
    if state.recipe not in PLATES or not getattr(bridge, "episode_id", None) or not getattr(bridge, "script_output", None):
        return state, delta
    row = _load(_path(bridge, surface, force), bridge.episode_id).get(state.recipe)
    if row is None:
        return state, delta
    _verify_row(state, row)
    additions = [a for a in actions(delta) if a["action_type"] == "place_ghost"]
    covered = set().union(*(entity_footprint_tiles(a) for a in additions))
    protected = [
        _position(action)
        for _, port in _ordered_ports(row)
        for action in shared_consumer_placements(row, port)
        if entity_footprint_tiles(action) & covered and action not in additions
    ]
    if protected:
        raise StuckError("The refinery expansion overlaps allocated plate branches",
                         code="refinery_trunk_cutover_unroutable", state="planned",
                         details={"recipe": state.recipe, "furnaces": state.furnace_count,
                                  "target_furnaces": target, "protected_branches": protected})
    future = _spine(state, row, target)
    standing = _spine(state, row)
    if row.get("balanced"):
        # Move the split with the End. Its outer input occupies a paid belt
        # until cutover. Keep the entire downstream suffix and branch ledger.
        old_spine = [a for a in standing if a not in future]
        move = [a for a in future if a not in standing]
        delta = {**delta, "phases": [*delta["phases"], {"name": "move_plate_split", "actions": move}]}
    else:
        old_spine = [a for a in standing if entity_footprint_tiles(a) & covered]
    remove = [{**a, "action_type": "remove_entity"} for a in old_spine if a not in additions]
    amended = {**delta, "phases": [*([{"name": "retire_plate_spine_overlap", "actions": remove}] if remove else []),
                                    *delta["phases"]]}
    validate_build_plan(amended)
    owned = state.owned_actions or tuple(actions(generate_managed_refinery_plan(
        state.recipe, state.furnace_count, origin_x=state.origin[0], origin_y=state.origin[1],
        variant=state.variant, vertical_mirror=state.vertical_mirror,
    )))
    return replace(state, owned_actions=(*owned, *old_spine)), amended
