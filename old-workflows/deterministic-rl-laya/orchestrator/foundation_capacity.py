# Path: orchestrator/foundation_capacity.py | Purpose: Observe and size connected ore and plate capacity for owned foundations.
from __future__ import annotations

import json

from orchestrator import live_base
from orchestrator.refinery_state import REFINERY_PROVIDER_LUA, _matches_signature, infer_refinery_state
from planners.plan_validation import actions
from planners.recipe_data import LINE_RECIPES, MACHINE_SPEEDS
from planners.smelter_block import REFINERY_CAPACITY_SCHEDULES, generate_managed_refinery_plan, refinery_interfaces

PLATES = frozenset({"iron-plate", "copper-plate"})
BELT_RATES = {"transport-belt": 15, "fast-transport-belt": 30, "express-transport-belt": 45}
REFINERY_BELT_UPGRADES = {
    "transport-belt": "fast-transport-belt",
    "underground-belt": "fast-underground-belt",
    "splitter": "fast-splitter",
}

_BELT_OBSERVATION = """
local belt_types={'transport-belt','underground-belt','splitter'}
local function belt_at(p)
  return s.find_entities_filtered{position=p,type=belt_types,force=f}
end
local function outlet(e,item)
  local row={unit=e.unit_number,position=e.position,name=e.name,lanes={}}
  for i=1,e.get_max_transport_line_index() do
    local line=e.get_transport_line(i)
    row.lanes[i]={items=line.get_item_count(),product=line.get_item_count(item),
                  entry_open=line.can_insert_at_back()}
  end
  return row
end
"""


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


def foundation_installations(client, districts, journal=None):
    """Check owned placement identities before opening a new capacity tier.

    A bound tier must be able to finish its own cutover, which intentionally
    removes some of the previous tier's placements. Never count a ghost as built.
    """
    from collections import Counter
    from orchestrator.operation_invocations import acknowledged_layout

    owners = {d.recipe: d for d in districts if d.replacement_submitted
              and not d.refinery_growth_target and not d.pending_refinery_growth}
    if not owners:
        return {}
    scope = {(d.surface, d.force, d.episode_id) for d in owners.values()}
    if len(scope) != 1:
        raise ValueError("mixed foundation scopes")
    surface, force, episode = scope.pop()

    def keys(rows):
        return {(a["entity"], (a["position"]["x"], a["position"]["y"])) for a in rows
                if a.get("action_type") in {"place_entity", "place_ghost"}}

    sites = {item: keys((*d.replacement_actions, *d.transport_actions)) for item, d in owners.items()}
    # The district owns the haul and smelter. The paired collector is recorded
    # separately, so add only exact, acknowledged mine placements for this plate.
    if journal is not None:
        if journal.episode_id != episode:
            raise live_base.TelemetryError("mismatched foundation journal")
        mine_phases = ("direct_mine_", "shared_belt_batch", "shared_belt_column", "parallel_mine_", "second_collector_link")
        # A later parallel row can replace a collector belt with a splitter.
        # Invocation filenames are random, so reconcile by acknowledged tick.
        entries = journal.returned_plans(include_operation=True, phase_prefixes=mine_phases)
        for entry in sorted((e for e in entries if acknowledged_layout(e["report"])),
                            key=lambda e: e["report"]["tick"]):
            item = entry["params"].get("recipe")
            if (item in sites and entry["operation"] in {"foundation", "extend"}
                    and (entry["plan"]["surface"], entry["plan"]["force"]) == (surface, force)):
                for phase in entry["plan"]["phases"]:
                    if phase["name"].startswith(mine_phases):
                        for a in phase["actions"]:
                            if a.get("action_type") == "remove_entity":
                                sites[item].discard((a["entity"], (a["position"]["x"], a["position"]["y"])))
                        sites[item].update(keys(phase["actions"]))
    expected = sorted(set().union(*sites.values()))

    def survey(placements):
        # Keep native requests and responses bounded even for long hauls.
        states = {}
        for start in range(0, len(placements), 128):
            states.update(live_base.construction_entity_states(client, surface, force, placements[start:start + 128]))
        return states

    statuses = survey(expected)
    upgrades = [(REFINERY_BELT_UPGRADES[name], pos) for name, pos in expected
                if name in REFINERY_BELT_UPGRADES and statuses[name, pos] == "unplaced"]
    if upgrades:
        alternatives = survey(upgrades)
        for name, pos in expected:
            upgrade = REFINERY_BELT_UPGRADES.get(name)
            if alternatives.get((upgrade, pos)) == "installed":
                statuses[name, pos] = "installed"
    result = {}
    for item, targets in sites.items():
        pending = Counter(name for name, pos in targets if statuses[name, pos] == "pending")
        absent = Counter(name for name, pos in targets if statuses[name, pos] == "unplaced")
        result[item] = {"complete": bool(targets) and not pending and not absent,
                        "placements": len(targets), "pending": dict(sorted(pending.items())),
                        "unplaced": dict(sorted(absent.items()))}
    return result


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
    # Furnaces that already fill the output belt gain no output by adding a tier.
    belt_saturated = plate_rate >= belt_rate - 1e-9
    return {
        "connected_drills": connected_drills,
        "connected_ore_per_second": ore_per_second,
        "installed_furnaces": installed_furnaces,
        "furnace_ore_per_second": furnace_ore_rate,
        "plate_per_second": min(plate_rate, belt_rate),
        "ore_exceeds_smelting": over_capacity,
        "output_belt_saturated": belt_saturated,
        "next_furnace_tier": next_tier,
        "smelter_only_target": next_tier if over_capacity and not belt_saturated else None,
    }


def connected_ore(client, surface, force, requests):
    """Trace native upstream transport neighbors to count live drills that feed each ore inlet."""
    lua = """
local s=game.surfaces[SURFACE]
local f=game.forces[FORCE]
local req=helpers.json_to_table(REQUESTS)
local result={}
BELT_OBSERVATION
PROVIDER_OBSERVATION
local drills=s.find_entities_filtered{type='mining-drill',force=f}
local bonus=1+f.mining_drill_productivity_bonus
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
  for _,p in pairs(r.inputs) do for _,e in pairs(belt_at(p)) do push(e) end end
  local i=1
  while i<=#queue and i<=8192 do
    local e=queue[i]
    for _,prev in pairs(e.belt_neighbours.inputs) do push(prev) end
    if e.type=='underground-belt' and e.belt_to_ground_type=='output' then push(e.underground_belt_neighbour) end
    i=i+1
  end
  if installed==#r.furnaces and #queue>0 and i>#queue then
    local count,rate,outlets=0,0,{}
    for _,d in pairs(drills) do
      if not d.to_be_deconstructed() then
        local ready=d.active and (d.status==defines.entity_status.working or
          d.status==defines.entity_status.waiting_for_space_in_destination)
        local target=d.mining_target
        -- Keep the physical connection visible even if its target vanishes.
        -- A targetless drill is never evidence of available ore.
        local matched=target and target.name==r.ore
        if (matched and ready) or (r.observe_outlets and (matched or not target)) then
          for _,e in pairs(belt_at(d.drop_position)) do
            if seen[e.unit_number] then
              if matched and ready then
                count=count+1
                rate=rate+d.prototype.mining_speed/target.prototype.mineable_properties.mining_time*bonus
              end
              if r.observe_outlets then
                local key=tostring(e.unit_number)
                local row=outlets[key]
                if not row then
                  row=outlet(e,r.ore); row.drills=0; row.available_drills=0; row.drill_statuses={}; row.drill_samples={}
                  outlets[key]=row
                end
                row.drills=row.drills+1
                if matched and ready then row.available_drills=row.available_drills+1 end
                row.drill_samples[#row.drill_samples+1]={
                  unit=d.unit_number,position=d.position,status=tostring(d.status),
                  target=target and target.name or false, target_amount=target and target.amount or nil,
                  available=(matched and ready) or false}
                local status=tostring(d.status)
                row.drill_statuses[status]=(row.drill_statuses[status] or 0)+1
              end
              break
            end
          end
        end
      end
    end
    result[recipe]={drills=count,rate=rate}
    if r.observe_outlets then
      local names={}
      for name,id in pairs(defines.entity_status) do names[tostring(id)]=name end
      for _,row in pairs(outlets) do
        local statuses={}
        for id,n in pairs(row.drill_statuses) do statuses[names[id] or id]=n end
        row.drill_statuses=statuses
        for _,sample in ipairs(row.drill_samples) do
          sample.status=names[sample.status] or sample.status
        end
      end
      local data={tick=game.tick,ore=r.ore,outlets=outlets}
      if r.providers then
        data.providers={}
        for role,p in pairs(r.providers) do data.providers[role]=refinery_provider(p,recipe) end
      end
      result[recipe].telemetry=data
    end
  end
end
rcon.print(helpers.table_to_json(result))
"""
    lua = (lua.replace("BELT_OBSERVATION", _BELT_OBSERVATION)
           .replace("PROVIDER_OBSERVATION", REFINERY_PROVIDER_LUA)
           .replace("SURFACE", json.dumps(surface)).replace("FORCE", json.dumps(force))
           .replace("REQUESTS", json.dumps(json.dumps(requests))))
    rows = json.loads(live_base.run_silent_command(client, lua)) or {}
    return {item: (int(row["drills"]), float(row["rate"]),
                   *((row["telemetry"],) if "telemetry" in row else ()))
            for item, row in rows.items() if item in requests}


def capacity_observations(client, surface, force, states, *, growth_targets=None):
    if not states or not hasattr(client, "command"):
        return {}
    requests = {item: {"ore": LINE_RECIPES[item]["ingredients"][0], "inputs": state.interfaces.ore_inputs,
                       "machine": LINE_RECIPES[item]["machine"], "furnaces": state.machine_positions,
                       "observe_outlets": True}
                for item, state in states.items()}
    if growth_targets is not None:
        for item, state in states.items():
            providers = {"committed": state.interfaces.provider}
            if target := growth_targets.get(item):
                providers["pending"] = refinery_interfaces(
                    target, origin_x=state.origin[0], origin_y=state.origin[1],
                    variant=state.variant, vertical_mirror=state.vertical_mirror,
                ).provider
            requests[item]["providers"] = providers
    try:
        ore = connected_ore(client, surface, force, requests)
    except (RuntimeError, ValueError, TypeError, KeyError):
        return {}
    observations = {}
    for item, state in states.items():
        if item not in ore:
            continue
        drills, rate, *telemetry = ore[item]
        belt_rate = 15 if state.variant == "basic" else 30
        fact = capacity_fact(item, drills, rate, state.furnace_count, belt_rate=belt_rate)
        if fact["ore_exceeds_smelting"] and fact["output_belt_saturated"]:
            try:
                adapter = output_belts(client, surface, force, state)
            except (RuntimeError, ValueError, TypeError, KeyError):
                adapter = None
            # Only an installed slow adapter proves that the template's outlet
            # bottleneck still exists after possible in-place belt upgrades.
            if adapter is None or BELT_RATES.get(adapter[1], float("inf")) * len(state.interfaces.plate_outputs) > belt_rate:
                fact["output_belt_saturated"] = None
                fact["smelter_only_target"] = fact["next_furnace_tier"]
        if telemetry:
            if providers := telemetry[0].pop("providers", None):
                fact["plate_providers"] = providers
            fact["ore_outlets"] = telemetry[0]
        observations[item] = fact
    return observations


# Solar is left out: a night load has to fit what remains. An unreadable generator leaves its
# grid without a figure instead of a figure that is too low.
_STEADY_POWER_SURVEY = """
local steady,unread={},{}
for _,g in pairs(s.find_entities_filtered{force=f,
    type={'electric-energy-interface','generator','burner-generator','fusion-generator'}}) do
  -- Read the flow identity without adding a grid nobody surveyed.
  local known,id=pcall(function() return tostring(g.electric_network.id) end)
  if known and result.grids[id] then
    local ok,w=false,nil
    if g.type=='electric-energy-interface' then ok,w=pcall(function() return g.power_production end) end
    if not (ok and type(w)=='number') then
      ok,w=pcall(function() return g.prototype.get_max_energy_production() end)
    end
    if ok and type(w)=='number' and w==w and w>=0 and w<math.huge then steady[id]=(steady[id] or 0)+60*w
    else unread[id]=true end
  end
end
for id,w in pairs(steady) do if not unread[id] then result.grids[id].steady_generation_w=w end end
"""


def production_survey(read_observation, surface, force, items, *, remote_power=False, bridge_targets=(),
                      bridge_arms=(), mall_cells=(), steady_power=False):
    """Read machines, their native inserter targets and network flows at one tick.

    ``steady_power`` adds what each grid's generators can sustain. The flow reading also counts an
    energy interface's stored buffer: 30 GW for a 10 MW source, until the store ran dry.
    """
    from orchestrator import mall_inputs

    slots = mall_inputs.slot_requests(mall_cells)
    payload = live_base.lua_string(json.dumps({"surface": surface, "force": force, "items": sorted(items),
                                              "mall": slots,
                                              "remote_power": remote_power, "bridge_targets": list(bridge_targets),
                                              "bridge_arms": list(bridge_arms)}))
    lua = f"local request=helpers.json_to_table({payload});\n" + """
local s=assert(game.surfaces[request.surface])
local f=assert(game.forces[request.force])
""" + _BELT_OBSERVATION + """
local result={tick=game.tick, machines={}, grids={}}
local wanted,names={},{}
for _,item in pairs(request.items) do wanted[item]=true end
for name,id in pairs(defines.entity_status) do names[id]=name end
local function grid(e)
  local source=e.electric_network
  if not source then return nil end
  local id=tostring(source.id)
  if not result.grids[id] then
    local row={has_generation=e.is_connected_to_electric_network()}
    local flow=source.parent_network.flow_last_tick
    row.generation_w=60*(flow.primary_output*flow.primary_output_usage+
                         flow.secondary_output*flow.secondary_output_usage+
                         flow.solar_output*flow.solar_output_usage)
    row.storage_discharge_w=60*flow.tertiary_output*flow.tertiary_output_usage
    row.available_generation_w=60*(flow.primary_output+flow.secondary_output+flow.solar_output)
    row.requested_load_w=60*(flow.primary_demand+flow.secondary_demand)
    row.delivered_load_w=60*(flow.primary_demand*flow.primary_demand_usage+
                             flow.secondary_demand*flow.secondary_demand_usage)
    row.satisfaction=flow.consumption_satisfaction
    result.grids[id]=row
  end
  return id
end
local function grid_id(e)
  local ok,id=pcall(grid,e)
  if ok then return id end
  local known,fallback=pcall(function() return e.electric_network_id end)
  if known and fallback then return tostring(fallback) end
end
-- Compare the pole and load using the same native network ID. The grid
-- used by flow_last_tick is a different identity and is read on the load.
local anchors={}
for _,pos in ipairs(request.bridge_targets) do
  local poles=s.find_entities_filtered{force=f,type='electric-pole',position=pos,radius=0.01}
  local p=poles[1]
  if #poles==1 and p.position.x==pos[1] and p.position.y==pos[2]
     and not p.to_be_deconstructed() and p.electric_network_id then
    anchors[p.electric_network_id]={position=pos,unit=p.unit_number}
    result.bridge_anchors=result.bridge_anchors or {}
    table.insert(result.bridge_anchors,{position=pos,unit=p.unit_number,network_id=p.electric_network_id})
  end
end
if request.remote_power or next(anchors) then
  if request.remote_power then result.remote_consumers={} end
  if next(anchors) then result.bridge_loads={} end
  for _,e in pairs(s.find_entities_filtered{type={'mining-drill','lab'},force=f}) do
    local status=names[e.status]
    if (status=='no_power' or status=='not_plugged_in_electric_network' or status=='low_power')
       and not e.to_be_deconstructed() then
      local anchor=next(anchors) and anchors[e.electric_network_id]
      if request.remote_power or anchor then
        local resource=e.type=='mining-drill' and e.mining_target
        local row={unit=e.unit_number,position=e.position,status=status,
          grid=grid_id(e),item=resource and resource.name or e.name}
        if request.remote_power then table.insert(result.remote_consumers,row) end
        if anchor then
          table.insert(result.bridge_loads,{unit=row.unit,grid=row.grid,item=row.item,status=status,
                                            anchor=anchor.position,pole=anchor.unit,network_id=e.electric_network_id})
        end
      end
    end
  end
end
local function linked_entity(e, item, belt_position)
  local bound=e~=nil
  if not e and belt_position then
    local belts=belt_at(belt_position)
    if #belts==1 then e=belts[1] end
  end
  if not e or e.force~=f then return nil end
  local is_belt=e.type=='transport-belt' or e.type=='underground-belt' or e.type=='splitter'
  if is_belt then
    local row=outlet(e,item)
    row.target_confirmed=bound
    return row
  end
  local row={unit=e.unit_number,position=e.position,name=e.name,target_confirmed=bound}
  if e.type=='logistic-container' then
    local net=e.logistic_network
    local mode=e.prototype.logistic_mode
    if net and (mode=='passive-provider' or mode=='active-provider' or mode=='storage') then
      row.provider_network=tostring(net.network_id)
    end
  end
  return row
end
-- Only inspect the actual inserter targets of already surveyed machines.
-- Never infer a shared connection from distance or a flow/network ID collision.
local function bridge_pair(e,i,row,feeds,drains)
  if not row.current_recipe or e.type~='assembling-machine' or feeds==drains then return end
  for _,pos in ipairs(request.bridge_arms) do
    if i.position.x==pos[1] and i.position.y==pos[2] and not i.to_be_deconstructed() then
      local arm_ok,arm_grid=pcall(grid,i)
      local machine_ok,machine_grid=pcall(grid,e)
      table.insert(result.bridge_pairs,{arm=i.unit_number,arm_position=pos,arm_status=names[i.status],
        arm_grid=arm_ok and arm_grid or nil,arm_network=i.electric_network_id,role=feeds and 'input' or 'output',
        machine=e.unit_number,machine_position={e.position.x,e.position.y},item=row.item,status=row.status,
        grid=machine_ok and machine_grid or nil,network_id=e.electric_network_id,crafts=row.crafts})
      return
    end
  end
end
if next(request.bridge_arms) then result.bridge_pairs={} end
local candidates=request.mall and next(request.mall) and {}
for _,e in pairs(s.find_entities_filtered{type={'assembling-machine','furnace'},force=f}) do
  local current=e.get_recipe()
  local recipe=current or (e.type=='furnace' and e.previous_recipe)
  if candidates and recipe and e.unit_number and not e.to_be_deconstructed() then
    candidates[e.unit_number]={entity=e,recipe=recipe,current=current~=nil}
  end
  if recipe and wanted[recipe.name] and not e.to_be_deconstructed() then
    local item=recipe.name
    local output=e.get_output_inventory()
    local row={unit=e.unit_number,item=item,position=e.position,grid=grid_id(e),
               status=names[e.status],crafts=e.products_finished,current_recipe=current~=nil,
               output_stock=output and output.get_item_count(item),inserters={}}
    if e.productivity_bonus==0 and #recipe.products==1 then
      local product=recipe.products[1]
      if product.name==item and product.type=='item' and product.amount
          and (product.probability==nil or product.probability==1)
          and (product.independent_probability==nil or product.independent_probability==1)
          and (not product.shared_probability
               or (product.shared_probability.min==0 and product.shared_probability.max==1))
          and (product.extra_count_fraction or 0)==0 then
        row.fixed_yield=product.amount
      end
    end
    for _,i in pairs(s.find_entities_filtered{position=e.position,radius=4,type='inserter',force=f}) do
      local feeds,drains=i.drop_target==e,i.pickup_target==e
      if feeds or drains then
        if result.bridge_pairs then bridge_pair(e,i,row,feeds,drains) end
        local h=i.held_stack
        row.inserters[tostring(i.unit_number)]={unit=i.unit_number,position=i.position,
          status=names[i.status],grid=grid_id(i),role=drains and 'output' or 'input',
          held_product=h.valid_for_read and h.name==item and h.count or 0,
          outlet=drains and linked_entity(i.drop_target,item,i.drop_position)
                       or feeds and linked_entity(i.pickup_target,item,i.pickup_position) or nil}
      end
    end
    result.machines[tostring(e.unit_number)]=row
  end
end
""" + (_STEADY_POWER_SURVEY if steady_power else "") + (mall_inputs.SURVEY if slots else "") + "\nreturn result"
    try:
        result = read_observation(lua)
        return result.get("value") if result.get("ok") else None
    except (RuntimeError, OSError, ValueError, TypeError, KeyError):
        return None
