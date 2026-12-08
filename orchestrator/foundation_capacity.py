# Path: orchestrator/foundation_capacity.py | Purpose: Observe and size connected ore and plate capacity for owned foundations.
from __future__ import annotations

import json

from orchestrator import live_base
from orchestrator.refinery_state import _matches_signature, infer_refinery_state
from planners.plan_validation import actions
from planners.recipe_data import LINE_RECIPES, MACHINE_SPEEDS
from planners.smelter_block import REFINERY_CAPACITY_SCHEDULES, generate_managed_refinery_plan

PLATES = frozenset({"iron-plate", "copper-plate"})
BELT_RATES = {"transport-belt": 15, "fast-transport-belt": 30, "express-transport-belt": 45}
REFINERY_BELT_UPGRADES = {
    "transport-belt": "fast-transport-belt",
    "underground-belt": "fast-underground-belt",
    "splitter": "fast-splitter",
}


def installed_transport_action(action, signature):
    """Recognize the existing owned transport upgrade without adopting a changed heading or splitter."""
    target = REFINERY_BELT_UPGRADES.get(action["entity"])
    if target and signature and signature.get("name") == target:
        upgraded = {**action, "entity": target}
        if _matches_signature(upgraded, signature):
            return upgraded
    return action


def committed_refinery(district):
    """Recover the installed tier's identity from old and new district receipts."""
    if not district.replacement_submitted:
        return None
    machine = LINE_RECIPES[district.recipe]["machine"]
    positions = tuple((a["position"]["x"], a["position"]["y"]) for a in district.replacement_actions
                      if a["entity"] == machine)
    if len(positions) != district.replacement_furnaces:
        return None
    for variant in ("basic", "standard"):
        try:
            state = infer_refinery_state(
                district.recipe, positions, variant=variant,
                vertical_mirror=district.replacement_provider[1] < district.replacement_origin[1],
            )
        except ValueError:
            continue
        if state.origin == district.replacement_origin and state.interfaces.provider == district.replacement_provider:
            from dataclasses import replace

            return replace(state, owned_actions=district.replacement_actions)
    return None


def output_belts(client, surface, force, state):
    """Read the real interfaces and their adapter; a ghost cannot publish a supply port."""
    points = state.interfaces.plate_outputs
    tail = (points[-1][0] + 1, points[-1][1])
    plan = generate_managed_refinery_plan(
        state.recipe, state.furnace_count, origin_x=state.origin[0], origin_y=state.origin[1],
        variant=state.variant, vertical_mirror=state.vertical_mirror,
    )
    expected = [a for a in actions(plan) if (a["position"]["x"], a["position"]["y"]) in (*points, tail)]
    if len(expected) != len(points) + 1:
        return None
    positions = [(a["position"]["x"], a["position"]["y"]) for a in expected]
    signatures = live_base.entity_signatures_at(client, surface, force, positions)
    keys = []
    for action, point in zip(expected, positions, strict=True):
        actual = signatures.get(point)
        action = installed_transport_action(action, actual)
        if not _matches_signature(action, actual):
            return None
        keys.append((action["entity"], point))
    built = live_base.construction_entity_states(client, surface, force, keys)
    if any(built.get(key) != "installed" for key in keys):
        return None
    return tail, keys[-1][0]


def reconcile_upgraded_removals(client, surface, force, state, delta):
    """Translate exact previously upgraded removal targets into the live prototype."""
    from dataclasses import replace

    removals = {(a["position"]["x"], a["position"]["y"]): a["entity"] for a in actions(delta)
                if a["action_type"] == "remove_entity" and a["entity"] in REFINERY_BELT_UPGRADES}
    signatures = live_base.entity_signatures_at(client, surface, force, tuple(removals))
    converted = {}
    owned = []
    for a in state.owned_actions:
        point = a["position"]["x"], a["position"]["y"]
        if removals.get(point) == a["entity"]:
            updated = installed_transport_action(a, signatures.get(point))
            if updated != a:
                converted[(a["entity"], point)] = updated["entity"]
            a = updated
        owned.append(a)
    if not converted:
        return state, delta
    for a in actions(delta):
        if a["action_type"] == "remove_entity":
            key = a["entity"], (a["position"]["x"], a["position"]["y"])
            a["entity"] = converted.get(key, a["entity"])
    return replace(state, owned_actions=tuple(owned)), delta


def capacity_fact(recipe, connected_drills, ore_per_second, installed_furnaces, *, belt_rate=15):
    """Use one ore-rate comparison for operation admission, capacity, and the decision menu."""
    spec = LINE_RECIPES[recipe]
    crafts_per_furnace = MACHINE_SPEEDS[spec["machine"]] / spec["craft_time"]
    ore_per_furnace = crafts_per_furnace * spec["amounts"][0]
    furnace_ore_rate = installed_furnaces * ore_per_furnace
    # Size one module at a time. The opening tiers follow the existing planner schedule.
    next_tier = next((tier for schedule in REFINERY_CAPACITY_SCHEDULES for tier in schedule
                      if tier > installed_furnaces), None)
    over_capacity = ore_per_second > furnace_ore_rate + 1e-9
    plate_rate = min(ore_per_second, furnace_ore_rate) / spec["amounts"][0] * spec.get("product_amount", 1)
    return {
        "connected_drills": connected_drills,
        "connected_ore_per_second": ore_per_second,
        "installed_furnaces": installed_furnaces,
        "furnace_ore_per_second": furnace_ore_rate,
        "plate_per_second": min(plate_rate, belt_rate),
        "ore_exceeds_smelting": over_capacity,
        "next_furnace_tier": next_tier,
        "smelter_only_target": next_tier if over_capacity else None,
    }


def connected_ore(client, surface, force, requests):
    """Trace native upstream transport neighbors to count live drills that feed each ore inlet."""
    lua = """
local s=game.surfaces[SURFACE]
local f=game.forces[FORCE]
local req=helpers.json_to_table(REQUESTS)
local result={}
local belt_types={'transport-belt','underground-belt','splitter'}
local drills=s.find_entities_filtered{type='mining-drill',force=f}
local bonus=1+f.mining_drill_productivity_bonus
local function belts(p)
  return s.find_entities_filtered{position=p,type=belt_types,force=f}
end
for recipe,r in pairs(req) do
  local seen,queue={},{}
  local installed=0
  for _,p in ipairs(r.furnaces) do
    local e=s.find_entities_filtered{position=p,radius=0.01,force=f,name=r.machine}[1]
    if e and not e.to_be_deconstructed() then installed=installed+1 end
  end
  local function push(e)
    if e and e.valid and e.force==f and e.unit_number and not seen[e.unit_number]
       and not e.to_be_deconstructed() then
      seen[e.unit_number]=true
      queue[#queue+1]=e
    end
  end
  for _,p in pairs(r.inputs) do for _,e in pairs(belts(p)) do push(e) end end
  local i=1
  while i<=#queue and i<=8192 do
    local e=queue[i]
    for _,prev in pairs(e.belt_neighbours.inputs) do push(prev) end
    if e.type=='underground-belt' and e.belt_to_ground_type=='output' then push(e.underground_belt_neighbour) end
    i=i+1
  end
  if installed==#r.furnaces and #queue>0 and i>#queue then
    local count,rate=0,0
    for _,d in pairs(drills) do
      if d.active and not d.to_be_deconstructed() and
         (d.status==defines.entity_status.working or
          d.status==defines.entity_status.waiting_for_space_in_destination) then
        local target=d.mining_target
        if target and target.name==r.ore then
          for _,e in pairs(belts(d.drop_position)) do
            if seen[e.unit_number] then
              count=count+1
              rate=rate+d.prototype.mining_speed/target.prototype.mineable_properties.mining_time*bonus
              break
            end
          end
        end
      end
    end
    result[recipe]={drills=count,rate=rate}
  end
end
rcon.print(helpers.table_to_json(result))
"""
    lua = (lua.replace("SURFACE", json.dumps(surface)).replace("FORCE", json.dumps(force))
           .replace("REQUESTS", json.dumps(json.dumps(requests))))
    rows = json.loads(live_base.run_silent_command(client, lua)) or {}
    return {item: (int(row["drills"]), float(row["rate"])) for item, row in rows.items() if item in requests}


def capacity_observations(client, surface, force, states):
    if not states or not hasattr(client, "command"):
        return {}
    requests = {item: {"ore": LINE_RECIPES[item]["ingredients"][0], "inputs": state.interfaces.ore_inputs,
                       "machine": LINE_RECIPES[item]["machine"], "furnaces": state.machine_positions}
                for item, state in states.items()}
    try:
        ore = connected_ore(client, surface, force, requests)
    except (RuntimeError, ValueError, TypeError, KeyError):
        return {}
    return {item: capacity_fact(item, *ore[item], state.furnace_count,
                                belt_rate=15 if state.variant == "basic" else 30)
            for item, state in states.items() if item in ore}
