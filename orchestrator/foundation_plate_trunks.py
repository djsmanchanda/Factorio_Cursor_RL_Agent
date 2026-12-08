# Path: orchestrator/foundation_plate_trunks.py | Purpose: Allocate stable science branches on owned foundation output belts.
from __future__ import annotations

from dataclasses import replace
import fcntl
import json
import math
from types import SimpleNamespace

from orchestrator import live_base
from orchestrator.construction_coverage import StuckError, _submit
from orchestrator.foundation_capacity import BELT_RATES, PLATES, capacity_observations, committed_refinery, output_belts
from orchestrator.material_reservations import active_material_ledger
from orchestrator.mission_state import _atomic_write
from orchestrator.refinery_state import _matches_signature, recover_managed_refinery
from orchestrator.stage_transport import next_shared_consumer_port, shared_consumer_placements
from orchestrator.work_state import WorkStateSignal
from planners.plan_validation import actions, entity_footprint_tiles, validate_build_plan
from planners.recipe_data import LINE_RECIPES, feeder_rate
from planners.smelter_block import generate_managed_refinery_plan, refinery_interfaces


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


def _new_row(state, belt, source_tier=None):
    # Keep the first splitter outside all four opening layouts. Their final
    # output is collinear, so a cutover consumes only a prefix of this spine.
    tier = source_tier or state.furnace_count
    tail = _adapter_tail(state, tier)
    future = [_adapter_tail(state, n)[0] for n in (6, 12, 18, 24) if n >= tier]
    return {"origin": list(state.origin), "variant": state.variant, "vertical_mirror": state.vertical_mirror,
            "source_tier": tier, "belt_type": belt,
            "priority_trunk": [max([tail[0], *future]) + 2, tail[1], "east"], "consumer_ports": {}}


def _spine(state, row, tier=None):
    x, y = _adapter_tail(state, tier)
    head_x, head_y, _ = row["priority_trunk"]
    if y != head_y or x >= head_x:
        raise StuckError("The next refinery output requires a new connection to the owned plate trunk",
                         code="refinery_trunk_cutover_unroutable", state="planned",
                         details={"recipe": state.recipe, "furnaces": state.furnace_count,
                                  "target_furnaces": tier or state.furnace_count,
                                  "target_output": [x, y], "trunk_head": [head_x, head_y]})
    return [_ghost(row["belt_type"], x + i, y) for i in range(1, int(head_x - x) + 1)]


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


def _verify_row(state, row):
    reference = _new_row(state, row["belt_type"], row["source_tier"])
    if (set(row) != set(reference) or row["belt_type"] not in BELT_RATES
            or any(row[k] != reference[k] for k in reference if k != "consumer_ports")):
        raise ValueError("Invalid foundation trunk identity")
    expected = {**reference, "consumer_ports": {}}
    for consumer, entry in _ordered_ports(row):
        rate = entry["rate"]
        if (not isinstance(consumer, str) or not consumer or
                type(rate) not in (float, int) or not math.isfinite(rate) or rate <= 0 or
                {k: v for k, v in entry.items() if k != "rate"} != next_shared_consumer_port(expected)):
            raise ValueError("Invalid foundation consumer allocation")
        expected["consumer_ports"][consumer] = entry


def _ordered_ports(row):
    return sorted(row["consumer_ports"].items(), key=lambda pair: pair[1]["splitter_position"][0])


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
    states = live_base.construction_entity_states(client, surface, force, keys)
    signatures = live_base.entity_signatures_at(client, surface, force, [p for _, p in keys])
    foreign = [a for a, (_, p) in zip(placements, keys, strict=True)
               if signatures.get(p, {}).get("name") != "NONE" and not _matches_signature(a, signatures.get(p))]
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


def _verify_flow(client, surface, force, item, edges):
    """Require the engine's installed neighbors and reject a foreign feed into the published spine."""
    lua = """
local s=game.surfaces[SURFACE]
local f=game.forces[FORCE]
local function at(p)
  local e=s.find_entities_filtered{position=p,radius=0.01,force=f,
     type={'transport-belt','splitter'}}[1]
  if e and not e.to_be_deconstructed() then return e end
end
for _,edge in ipairs(helpers.json_to_table(EDGES)) do
  local source,destination=at(edge[1]),at(edge[2])
  if not source or not destination then rcon.print('missing') return end
  local linked=false
  for _,e in pairs(destination.belt_neighbours.inputs) do
    if e~=source then rcon.print('foreign_inlet') return end
    linked=true
  end
  if not linked then rcon.print('disconnected') return end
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


def _endpoint(client, bridge, surface, force, item, consumer, path, rate, emit):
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
    row = row or _new_row(state, belt)
    _verify_row(state, row)
    ports = row["consumer_ports"]
    previous = ports.get(consumer)
    if build and (previous is None or rate > previous["rate"]):
        facts = capacity_observations(client, surface, force, {item: state}).get(item)
        if facts is None:
            raise WorkStateSignal(f"{item} connected ore capacity is unverified", code="foundation_capacity_unknown",
                                  state="supply_wait", classification="intended_difficulty", details={"item": item})
        # The existing provider remains an upstream customer with one fast inserter.
        # Reserve its design draw only up to current logistic demand at the requester horizon.
        requests = live_base.logistic_request_total(client, surface, force, item)
        mall = min(feeder_rate("fast-inserter"), requests / 60)
        reserved = sum(p["rate"] for k, p in ports.items() if k != consumer)
        standing = min(facts["plate_per_second"], BELT_RATES[belt], BELT_RATES[row["belt_type"]])
        shortfall = reserved + mall + rate - standing
        if shortfall > 1e-9:
            _needs_extend(item, consumer, reason="foundation_plate_capacity",
                          standing_rate=standing, reserved_rate=reserved, baseline_rate=mall,
                          required_rate=rate, shortfall_rate=shortfall,
                          required_per_second=rate, reserved_per_second=reserved, mall_per_second=mall,
                          **facts)
        ports[consumer] = {**(previous or next_shared_consumer_port(row)), "rate": rate}
        rows[item] = row
        _atomic_write(path, {"version": 1, "episode_id": bridge.episode_id, "surface": surface,
                             "force": force, "rows": rows})
    # One continuous spine. Recheck predecessor branches because each lies
    # on the transport path to later allocations.
    spine = _spine(state, row)
    if not _install(client, bridge, surface, force, f"foundation_trunk_{item}", spine, emit, build=build):
        return None
    path_points = [tail, *map(_position, spine)]
    edges = list(zip(path_points, path_points[1:]))
    trunk_head = path_points[-1]
    for index, (key, port) in enumerate(_ordered_ports(row)):
        placements = shared_consumer_placements(row, port)
        if not _install(client, bridge, surface, force, f"foundation_branch_{item}_{index}", placements, emit, build=build):
            return None
        splitter, continuation, next_head, outlet = map(_position, placements)
        edges.extend(((trunk_head, splitter), (splitter, continuation), (continuation, next_head), (splitter, outlet)))
        trunk_head = next_head
        if key == consumer:
            if _verify_flow(client, surface, force, item, edges):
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
    _spine(state, row, target)
    old_spine = [a for a in _spine(state, row) if entity_footprint_tiles(a) & covered]
    remove = [{**a, "action_type": "remove_entity"} for a in old_spine if a not in additions]
    amended = {**delta, "phases": [*([{"name": "retire_plate_spine_overlap", "actions": remove}] if remove else []),
                                    *delta["phases"]]}
    validate_build_plan(amended)
    owned = state.owned_actions or tuple(actions(generate_managed_refinery_plan(
        state.recipe, state.furnace_count, origin_x=state.origin[0], origin_y=state.origin[1],
        variant=state.variant, vertical_mirror=state.vertical_mirror,
    )))
    return replace(state, owned_actions=(*owned, *old_spine)), amended
