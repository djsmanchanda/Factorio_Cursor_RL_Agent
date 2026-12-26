# Path: orchestrator/platform_collector.py | Purpose: Deliver and install a paid asteroid collector on an existing platform.
"""One opt-in operation. Native save storage binds the shipment and construction across retries."""
from __future__ import annotations

import json

from orchestrator import live_base
from orchestrator.controller_budget import consume_plan_submission
from orchestrator.game_bridge import load_json
from orchestrator.operation_invocations import acknowledged_layout
from orchestrator.work_state import WorkStateSignal
from planners.plan_validation import validate_build_plan
from planners.sandbox_infrastructure import build_layout_authorization

OPERATION = "platform_collector"
ACTIONABLE = frozenset({"collector_foundation_available", "collector_launch_available",
                        "collector_install_available", "collector_v4_verified"})

# Each command rechecks the exact native destination. The only mutations before
# the shared layout executor are paid foundation ghosts and a native silo order.
_LUA = """
local s,f=game.surfaces.nauvis,game.forces.player
local o={tick=game.tick,surface=s.name,surface_index=s.index,force=f.name,force_index=f.index,targets={},silos={}}
local collector,foundation='asteroid-collector','space-platform-foundation'
local ready=defines.rocket_silo_status.rocket_ready
local function inspect()
  if not prototypes.item[collector] then return 'collector_space_age_required' end
  local tech,recipe=f.technologies['space-science-pack'],f.recipes[collector]
  local j=storage.laya_paid_collector_v1
  local silo
  for _,e in pairs(s.find_entities_filtered{name='rocket-silo',force=f}) do
    if not e.to_be_deconstructed() and (not q.silo_unit or q.silo_unit==e.unit_number) then
      local code='collector_rocket_not_ready'
      if e.rocket_silo_status==ready then
        local inv=e.get_inventory(defines.inventory.rocket_silo_rocket)
                  or e.get_inventory(defines.inventory.rocket_silo_attached_cargo_unit)
        local cargo=inv and inv.get_contents() or {}
        if #cargo==1 and cargo[1].name==collector and cargo[1].quality=='normal' and cargo[1].count==1 then
          code='collector_launch_available'
          if not silo or e.unit_number<silo.unit_number then silo=e end
        else code=#cargo==0 and 'collector_cargo_required' or 'collector_wrong_cargo' end
      end
      o.silos[#o.silos+1]={unit=e.unit_number,code=code}
    end
  end
  if not recipe or not recipe.enabled or not tech then return 'collector_recipe_locked' end
  local function target(p, row)
    local hub=p.hub
    if not hub or not hub.valid then return 'collector_hub_required' end
    local surface=p.surface
    row.hub_unit,row.surface_index=hub.unit_number,surface.index
    if q.hub_unit and q.hub_unit~=hub.unit_number then return 'collector_wrong_hub' end
    if not p.space_location or p.space_location.name~=s.planet.name then return 'collector_platform_out_of_orbit' end
    if j and (j.platform~=p.index or j.hub~=hub.unit_number or j.surface~=surface.index
        or q.silo_unit and j.silo and q.silo_unit~=j.silo) then return 'collector_operation_owned_elsewhere' end
    row.silo_unit=j and j.silo or silo and silo.unit_number
    local inv=hub.get_inventory(defines.inventory.hub_main)
    local stock=inv.get_item_count({name=collector,quality='normal'})
    row.stock=stock
    local x,y=math.floor(hub.position.x),math.floor(hub.position.y)
    local pos={x=x+0.5,y=y-5.5}
    local built=surface.find_entity(collector,pos)
    if j and j.install and built and built.force==f and built.direction==defines.direction.north
        and built.position.x==pos.x and built.position.y==pos.y then
      if not tech.researched or not f.recipes['space-science-pack'].enabled then return 'collector_unlock_pending' end
      if stock>=j.install.stock then return 'collector_debit_unverified' end
      row.result={platform_index=p.index,hub_unit=hub.unit_number,surface_index=surface.index,
                  collector_unit=built.unit_number,observed_tick=game.tick,order_tick=j.order,
                  delivery_tick=j.install.tick,silo_unit=j.silo,space_science_unlocked=true,
                  hub_stock_before=j.install.stock,hub_stock_after=stock}
      return 'collector_v4_verified'
    end
    if tech.researched then return 'collector_v4_already_researched' end
    local function own()
      if not j then
        j={platform=p.index,hub=hub.unit_number,surface=surface.index}
        storage.laya_paid_collector_v1=j
      end
    end
    local tiles,pending={},0
    for dx=-1,1 do
      local tx,ty=x+dx,y-6
      local tile=surface.get_tile(tx,ty)
      if tile.name~=foundation then
        if tile.name~='empty-space' or surface.get_tile(tx,ty+1).name~=foundation then
          return 'collector_foundation_site_blocked'
        end
        local ghost=surface.find_entities_filtered{type='tile-ghost',area={{tx,ty},{tx+1,ty+1}}}[1]
        if ghost then
          if ghost.force~=f or ghost.ghost_name~=foundation then return 'collector_foundation_site_blocked' end
          pending=pending+1
        else tiles[#tiles+1]={tx,ty} end
      end
    end
    if #tiles>0 then
      row.foundation_required=#tiles+pending
      if inv.get_item_count({name=foundation,quality='normal'})<row.foundation_required then
        return 'collector_foundation_stock_required'
      end
      if not dispatch then return 'collector_foundation_available' end
      own()
      for _,tile in ipairs(tiles) do
        if not surface.create_entity{name='tile-ghost',inner_name=foundation,position=tile,force=f} then
          return 'collector_foundation_placement_refused'
        end
      end
      return 'collector_foundation_pending'
    end
    if pending>0 then return 'collector_foundation_pending' end
    local ghost=surface.find_entities_filtered{type='entity-ghost',position=pos,radius=0.01}[1]
    if ghost then
      if j and j.install and ghost.force==f and ghost.ghost_name==collector
          and ghost.direction==defines.direction.north then
        return stock>0 and 'collector_install_pending' or 'collector_hub_stock_required'
      end
      return 'collector_site_blocked'
    end
    if not surface.can_place_entity{name=collector,position=pos,direction=defines.direction.north,
                                    force=f,build_check_type=defines.build_check_type.manual} then
      return 'collector_site_blocked'
    end
    if stock>0 then
      if j and j.order and f.rockets_launched<=j.launches then return 'collector_shipment_in_transit' end
      if not dispatch then return 'collector_install_available' end
      own()
      j.install=j.install or {stock=stock,tick=game.tick}
      row.plan={surface=surface.name,force=f.name,atomic=true,phases={{name='paid-orbital-collector',
                actions={{action_type='place_ghost',entity=collector,position=pos,direction='north'}}}}}
      return 'collector_install_available'
    end
    if j and j.install then return 'collector_hub_stock_required' end
    if j and j.order then
      return game.tick-j.order>14400 and 'collector_shipment_unverified' or 'collector_shipment_in_transit'
    end
    if not silo then
      if q.silo_unit then return o.silos[1] and o.silos[1].code or 'collector_wrong_silo' end
      return 'collector_paid_cargo_required'
    end
    if not dispatch then return 'collector_launch_available' end
    if q.silo_unit~=silo.unit_number then return 'collector_wrong_silo' end
    own()
    j.silo,j.order,j.launches=silo.unit_number,game.tick,f.rockets_launched
    local called,accepted=pcall(function()
      return silo.launch_rocket{type=defines.cargo_destination.station,station=hub}
    end)
    if not called or not accepted then
      if silo.rocket_silo_status==ready then j.silo,j.order,j.launches=nil,nil,nil end
      return called and 'collector_launch_refused' or 'collector_launch_readback_required'
    end
    o.ordered=true
    return 'collector_shipment_in_transit'
  end
  for _,p in pairs(f.platforms) do
    if not q.platform_index or q.platform_index==p.index then
      local row={platform_index=p.index}
      row.code=target(p,row)
      o.targets[#o.targets+1]=row
    end
  end
  if #o.targets==0 then return 'collector_platform_required' end
end
local ok,result=pcall(inspect)
if not ok then o.error=tostring(result) else o.code=result end
rcon.print(helpers.table_to_json(o))
"""


def _command(client, *, dispatch=False, **selection):
    if dispatch and not {"platform_index", "hub_unit"} <= selection.keys():
        raise ValueError("collector operation requires the exact platform and hub")
    if any(type(value) is not int or value <= 0 for value in selection.values()):
        raise ValueError("invalid collector selection")
    payload = json.dumps(json.dumps(selection))
    variables = f"local q=helpers.json_to_table({payload});local dispatch={str(dispatch).lower()}\n"
    result = live_base._diagnostic_json(live_base.run_silent_command(client, variables + _LUA))
    live_base._validate_query_scope(result, "nauvis", "player")
    if result.get("error"):
        raise ValueError(result["error"])
    return result


def observe(client):
    try:
        return _command(client)
    except (RuntimeError, OSError, ValueError, TypeError, KeyError) as error:
        return {"code": "collector_survey_unavailable", "error": str(error)[:240], "targets": [], "silos": []}


def advance(session, *, platform_index, hub_unit, silo_unit=None):
    """Advance the selected delivery or install step and verify the native V4 gate on readback."""
    selection = {"platform_index": platform_index, "hub_unit": hub_unit}
    if silo_unit is not None:
        selection["silo_unit"] = silo_unit
    try:
        reply = _command(session.client, dispatch=True, **selection)
        if reply.get("code"):
            code, details = reply["code"], selection
        else:
            row, = reply["targets"]
            if row["platform_index"] != platform_index:
                raise ValueError("collector platform identity changed")
            code, details = row["code"], row
            if code == "collector_v4_verified":
                return {"ok": True, "code": "done", "state": "completed", "details": row["result"]}
            if plan := row.get("plan"):
                validate_build_plan(plan)
                consume_plan_submission(OPERATION)
                report = load_json(session.bridge.build_layout(build_layout_authorization([(OPERATION, plan)]), plan))
                code = "collector_install_pending" if acknowledged_layout(report) else "collector_layout_unverified"
                details = selection
        state = "constructing" if code.endswith(("_in_transit", "_pending")) else "supply_wait"
        return {"ok": False, "code": code, "state": state, "classification": "intended_difficulty",
                "details": details}
    except WorkStateSignal:
        raise
    except (RuntimeError, OSError, ValueError, TypeError, KeyError) as error:
        raise WorkStateSignal("Collector operation requires native readback", code="collector_readback_required",
                              state="failed", classification="bug",
                              details={**selection, "error": str(error)[:240]}) from error
