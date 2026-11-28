# Path: orchestrator/rocket_feed.py | Purpose: Fund and verify a direct physical feed to an installed Space Age silo.
"""A one-craft, additive operation on the disposable Nauvis/player runtime."""
from __future__ import annotations

from collections import Counter
from itertools import combinations
import time

from orchestrator import live_base
from orchestrator.construction_coverage import assert_affordable
from orchestrator.controller_budget import consume_plan_submission, consume_wait
from orchestrator.game_bridge import load_json
from orchestrator.operation_invocations import acknowledged_layout, plan_sha256
from orchestrator.work_state import WorkStateSignal
from planners.plan_validation import validate_build_plan
from planners.sandbox_infrastructure import build_layout_authorization

SURFACE, FORCE = "nauvis", "player"
OPERATION = "rocket_feed"
INSERTER = "inserter"
WAIT_SECONDS = 25

# Native positions, connections, power and the recipe are surveyed together.
# The chest perimeter has at most 36 candidates for the vanilla 9x9 silo.
_SURVEY = """
local s, f = game.surfaces.nauvis, game.forces.player
local report = {tick=game.tick, surface=s.name, surface_index=s.index,
                force=f.name, force_index=f.index, silos={}}
local function survey()
  local function usable(e) return e and e.valid and not e.to_be_deconstructed() end
  local function contents(inv, only_recipe)
    if not inv then return nil end
    local counts={}
    for _, stack in pairs(inv.get_contents()) do
      if stack.quality == 'normal' and report.ingredients[stack.name] then
        counts[stack.name]=(counts[stack.name] or 0)+stack.count
      elseif only_recipe then return nil end
    end
    return counts
  end
  if not prototypes.entity['space-platform-hub'] then return 'rocket_space_age_required' end
  local tech, recipe = f.technologies['rocket-silo'], f.recipes['rocket-part']
  if not tech or not tech.researched or not recipe or not recipe.enabled then
    return 'rocket_silo_research_required'
  end
  report.ingredients={}
  for _, part in pairs(recipe.ingredients) do
    if part.type ~= 'item' or part.amount < 1 then return 'rocket_recipe_unsupported' end
    report.ingredients[part.name]=part.amount
  end
  if not next(report.ingredients) then return 'rocket_recipe_unsupported' end
  local names={'wooden-chest','iron-chest','steel-chest'}
  local status_names={}
  for name, id in pairs(defines.entity_status) do status_names[id]=name end
  for _, silo in pairs(s.find_entities_filtered{name='rocket-silo', force=f}) do
    if usable(silo) and (not selected or silo.unit_number==selected) then
      local installed_recipe=silo.get_recipe()
      local row={unit=silo.unit_number, position=silo.position, parts=silo.rocket_parts,
          required=silo.prototype.rocket_parts_required, progress=silo.crafting_progress,
          power=silo.energy>0, active=silo.active, status=status_names[silo.status],
          feeders={}, candidates={}}
      report.silos[#report.silos+1]=row
      if installed_recipe and installed_recipe.name=='rocket-part' then
        row.input=contents(silo.get_inventory(defines.inventory.crafter_input), false)
      end
      if row.input and (selected or row.parts==0 and row.active and row.power) then
        local b=silo.bounding_box
        local l, r=math.floor(b.left_top.x), math.ceil(b.right_bottom.x)-1
        local t, d=math.floor(b.left_top.y), math.ceil(b.right_bottom.y)-1
        local area={{l-5,t-5},{r+6,d+6}}
        local arms=s.find_entities_filtered{type='inserter',area=area}
        local poles=s.find_entities_filtered{type='electric-pole',force=f,area=area}
        local draws={}
        local installed={}
        for _, arm in pairs(arms) do
          local source=arm.pickup_target
          if source and source.unit_number then
            draws[source.unit_number]=(draws[source.unit_number] or 0)+1
          end
          if arm.drop_target==silo and arm.force==f and usable(arm) then
            local p=arm.position
            installed[p.x..','..p.y]=arm
            local held=arm.held_stack
            if arm.active and arm.energy>0 and held.valid_for_read and held.quality.name=='normal'
                and report.ingredients[held.name] then
              row.input[held.name]=(row.input[held.name] or 0)+held.count
            end
          end
        end
        local function probe(x,y,dx,dy,direction)
          local p={x=x,y=y}
          local pick={x=x+dx,y=y+dy}
          local chest=s.find_entities_filtered{name=names,position=pick,radius=0.01,force=f}[1]
          if not usable(chest) then return end
          local arm=installed[x..','..y]
          local feed={source=chest.unit_number, position=p, direction=direction}
          if arm and arm.pickup_target==chest and arm.direction==defines.direction[direction] then
            feed.unit=arm.unit_number
            feed.name=arm.name
            feed.power=arm.active and arm.energy>0
            feed.stock=contents(chest.get_inventory(defines.inventory.chest), true)
            row.feeders[#row.feeders+1]=feed
            return
          end
          if row.parts~=0 or draws[chest.unit_number] then return end
          local stock=contents(chest.get_inventory(defines.inventory.chest), true)
          if not stock or not next(stock) then return end
          feed.stock=stock
          feed.code='rocket_feed_position_blocked'
          if s.count_entities_filtered{type='entity-ghost',position=p,radius=0.01}==0
              and s.can_place_entity{name='inserter',position=p,force=f,
                  direction=defines.direction[direction],build_check_type=defines.build_check_type.manual} then
            feed.code='rocket_feed_power_required'
            for _, pole in pairs(poles) do
              local reach=pole.prototype.get_supply_area_distance()
              if usable(pole) and pole.electric_network_id==silo.electric_network_id
                  and math.abs(pole.position.x-x)<=reach and math.abs(pole.position.y-y)<=reach then
                feed.code='rocket_feed_construction_coverage_required'
                for _, network in pairs(s.find_logistic_networks_by_construction_area(p, f)) do
                  if network.all_construction_robots>0 then
                    feed.code='rocket_feed_local_hardware_required'
                    if network.get_item_count('inserter')>0 then
                      feed.code=nil
                      feed.networks=feed.networks or {}
                      feed.networks[tostring(network.network_id)]=network.get_item_count('inserter')
                    end
                  end
                end
                break
              end
            end
          end
          row.candidates[#row.candidates+1]=feed
        end
        if row.input then
          for x=l,r do
            probe(x+0.5,t-0.5,0,-1,'north')
            probe(x+0.5,d+1.5,0,1,'south')
          end
          for y=t,d do
            probe(l-0.5,y+0.5,-1,0,'west')
            probe(r+1.5,y+0.5,1,0,'east')
          end
        end
      end
    end
  end
  if #report.silos==0 then return 'rocket_silo_required' end
end
local ok, result=pcall(survey)
if not ok then report.error=tostring(result) else report.code=result end
rcon.print(helpers.table_to_json(report))
"""


def _query(client, silo_unit=None):
    if silo_unit is not None and (type(silo_unit) is not int or silo_unit <= 0):
        raise ValueError("invalid silo unit")
    selected = "nil" if silo_unit is None else str(silo_unit)
    raw = live_base.run_silent_command(client, f"local selected={selected}\n" + _SURVEY)
    result = live_base._diagnostic_json(raw)
    live_base._validate_query_scope(result, SURFACE, FORCE)
    if result.get("error"):
        raise ValueError(result["error"])
    if silo_unit is not None and not result.get("code") and [row["unit"] for row in result["silos"]] != [silo_unit]:
        raise ValueError("rocket survey silo identity changed")
    return result


def _feed_key(feed):
    return (feed["position"]["x"], feed["position"]["y"], feed["direction"], feed["source"])


def _construction_plan(feeds):
    return {"surface": SURFACE, "force": FORCE, "atomic": True, "phases": [
        {"name": OPERATION, "actions": [
            {"action_type": "place_ghost", "entity": INSERTER,
             "position": feed["position"], "direction": feed["direction"]} for feed in feeds
        ]},
    ]}


def _ready_cover(missing, candidates, *, funded=False):
    """Choose a minimum-size nonoverlapping set of surveyed hands."""
    for size in range(1, len(missing) + 1):
        for chosen in combinations(candidates, size):
            if len({f["source"] for f in chosen}) != size:
                continue
            if funded and not any(all(f["networks"].get(network, 0) >= size for f in chosen)
                                  for network in chosen[0]["networks"]):
                continue
            projected = Counter()
            for feed in chosen:
                projected.update(feed["stock"])
            if all(projected[item] >= count for item, count in missing.items()):
                return chosen
    return ()


def _candidate(row, ingredients):
    if row["parts"] > 0:
        return {"code": "rocket_parts_present"}
    if row.get("input") is None:
        return {"code": "rocket_recipe_unavailable"}
    if not row["power"] or not row["active"]:
        return {"code": "rocket_silo_power_or_activity_required"}
    if row["progress"] > 0:
        return {"code": "rocket_craft_in_progress"}
    supply = Counter(row["input"])
    for feed in row["feeders"]:
        if feed["power"] and feed.get("stock"):
            supply.update(feed["stock"])
    missing = {item: count - supply[item] for item, count in ingredients.items() if count > supply[item]}
    if not missing:
        return {"code": "rocket_first_craft_already_fed"}
    candidates = sorted(row["candidates"], key=_feed_key)
    chosen = _ready_cover(missing, [feed for feed in candidates if not feed.get("code")], funded=True)
    if not chosen:
        potential = _ready_cover(missing, candidates)
        prerequisites = sorted({f["code"] for f in potential if f.get("code")})
        return {"code": "rocket_feed_prerequisites_required" if potential else "rocket_feed_adjacent_stock_required",
                "missing": missing,
                "prerequisites": prerequisites or (["rocket_feed_local_hardware_required"] if potential else [])}
    plan = _construction_plan(chosen)
    identity = plan_sha256({"silo": row["unit"], "feed": [_feed_key(f) for f in chosen], "recipe": ingredients})
    return {"code": "rocket_feed_available", "selection": identity, "plan": plan,
            "feeds": [list(_feed_key(f)) for f in chosen], "missing": missing}


def observe(client, *, silo_unit=None):
    """Return compact prerequisites and at most one available plan per native silo."""
    try:
        try:
            report = _query(client, silo_unit)
        except (RuntimeError, OSError, ValueError, TypeError, KeyError) as error:
            _block("rocket_feed_readback_unavailable", "failed", classification="bug",
                   silo_unit=silo_unit, error=str(error)[:240])
        if not report.get("code"):
            for row in report["silos"]:
                row.update(_candidate(row, report["ingredients"]))
                del row["candidates"], row["feeders"]
        return report
    except (RuntimeError, OSError, ValueError, TypeError, KeyError) as error:
        return {"code": "rocket_survey_unavailable", "error": str(error)[:240], "silos": []}


def _block(code, state, *, classification="intended_difficulty", **details):
    raise WorkStateSignal(code.replace("_", " "), code=code, state=state,
                          classification=classification, details=details)


def _selected(client, silo_unit, selection):
    observed = observe(client, silo_unit=silo_unit)
    if observed.get("code"):
        code = observed["code"]
        _block(code, "supply_wait" if code != "rocket_survey_unavailable" else "failed",
               classification="bug" if code == "rocket_survey_unavailable" else "intended_difficulty",
               silo_unit=silo_unit, error=observed.get("error"))
    row = observed["silos"][0]
    if row.get("selection") != selection:
        _block("rocket_feed_selection_changed", "planned", silo_unit=silo_unit,
               condition=row["code"], missing=row.get("missing"), prerequisites=row.get("prerequisites"))
    return observed["tick"], row


def _verify(client, silo_unit, baseline_tick, feeds, *, timeout):
    """Claim production only if the exact selected links exist and the same silo gains parts."""
    deadline = time.monotonic() + timeout
    consume_wait(OPERATION)
    while True:
        report = _query(client, silo_unit)
        if report.get("code"):
            _block(report["code"], "constructing", silo_unit=silo_unit)
        row = report["silos"][0]
        if report["tick"] < baseline_tick:
            _block("rocket_feed_readback_regressed", "failed", classification="bug", silo_unit=silo_unit)
        installed = {_feed_key(feed) for feed in row["feeders"] if feed["name"] == INSERTER}
        linked = all(tuple(feed) in installed for feed in feeds)
        if linked and report["tick"] > baseline_tick and row["parts"] > 0:
            return {"ok": True, "code": "rocket_parts_advanced", "state": "producing",
                    "details": {"silo_unit": silo_unit, "baseline_tick": baseline_tick,
                                "observed_tick": report["tick"], "parts_before": 0,
                                "parts_after": row["parts"], "parts_required": row["required"],
                                "feeds": feeds}}
        if time.monotonic() >= deadline:
            _block("rocket_feed_craft_pending" if linked else "rocket_feed_construction_pending",
                   "supply_wait" if linked else "constructing",
                   silo_unit=silo_unit, observed_tick=report["tick"], silo_status=row["status"],
                   parts=row["parts"], feeds=feeds)
        time.sleep(0.5)


def advance(session, *, silo_unit, selection):
    """Revalidate the selection, submit only funded inserter ghosts, and read the native milestone."""
    if type(silo_unit) is not int or silo_unit <= 0 or not isinstance(selection, str):
        _block("rocket_feed_invalid_selection", "failed", classification="bug")
    client, bridge = session.client, session.bridge
    _, row = _selected(client, silo_unit, selection)
    plan = row["plan"]
    name = f"{OPERATION}_{silo_unit}"
    validate_build_plan(plan)
    assert_affordable(client, SURFACE, FORCE, plan, name, session.emit)
    baseline_tick, row = _selected(client, silo_unit, selection)
    consume_plan_submission(name)
    report = load_json(bridge.build_layout(build_layout_authorization([(name, plan)]), plan))
    if not acknowledged_layout(report) or report.get("placed_ghosts") != len(row["feeds"]):
        _block("rocket_feed_placement_unverified", "constructing", silo_unit=silo_unit,
               failed_placements=report.get("failed_placements"))
    return _verify(client, silo_unit, baseline_tick, row["feeds"], timeout=WAIT_SECONDS)
