# Path: orchestrator/platform_starter_launch.py | Purpose: Launch one physically loaded starter pack to the first native Space Age platform.
"""Selected operation on the disposable Nauvis/player runtime."""
from __future__ import annotations

import time

from orchestrator import live_base
from orchestrator.controller_budget import consume_wait
from orchestrator.work_state import WorkStateSignal

OPERATION = "platform_starter_launch"
PLATFORM_NAME = "Laya starter platform"
WAIT_SECONDS = 40

# A platform waiting for a starter pack is the native destination object. Its
# hub and foundation appear only when the rocket physically delivers the pack.
_LUA = """
local s, f = game.surfaces.nauvis, game.forces.player
local o={tick=game.tick, surface=s.name, surface_index=s.index, force=f.name, force_index=f.index,
         rocket_launches=f.rockets_launched, silos={}, platforms={}}
local item='space-platform-starter-pack'
local status_names={}
for name,id in pairs(defines.rocket_silo_status) do status_names[id]=name end
local function inspect()
  if not prototypes.item[item] then return 'platform_space_age_required' end
  local technology=f.technologies['space-platform']
  o.platform_researched=technology and technology.researched or false
  for _,p in pairs(f.platforms) do
    local hub=p.hub
    o.platforms[#o.platforms+1]={index=p.index, name=p.name,
        location=p.space_location and p.space_location.name,
        hub=hub and hub.valid and hub.unit_number, state=p.state}
  end
  if not f.is_space_platforms_unlocked() then return 'platform_research_locked' end
  local selected_silo
  for _,silo in pairs(s.find_entities_filtered{name='rocket-silo',force=f}) do
    if not silo.to_be_deconstructed() and (not selected or silo.unit_number==selected) then
      local parts,required=silo.rocket_parts,silo.prototype.rocket_parts_required
      local ready=silo.rocket_silo_status==defines.rocket_silo_status.rocket_ready
      local row={unit=silo.unit_number, parts=parts, required=required, ready=ready,
                 rockets_built=silo.products_finished, status=status_names[silo.rocket_silo_status],
                 pack=0, other_cargo=0}
      o.silos[#o.silos+1]=row
      local inv=silo.get_inventory(defines.inventory.rocket_silo_rocket)
                or silo.get_inventory(defines.inventory.rocket_silo_attached_cargo_unit)
      if inv then
        for _,stack in pairs(inv.get_contents()) do
          if stack.name==item and stack.quality=='normal' then row.pack=row.pack+stack.count
          else row.other_cargo=row.other_cargo+stack.count end
        end
      end
      if #o.platforms>0 then row.code='platform_already_requested'
      elseif not ready then row.code='platform_rocket_not_ready'
      elseif row.other_cargo>0 then row.code='platform_cargo_contaminated'
      elseif row.pack~=1 then row.code='platform_starter_pack_required'
      else row.code='platform_launch_available'; selected_silo=silo end
    end
  end
  if #o.silos==0 then return 'platform_silo_required' end
  if not dispatch then return end
  if not selected_silo then return o.silos[1].code end
  local platform=f.create_space_platform{name=platform_name, planet=s.planet.name, starter_pack=item}
  o.ordered_platform=platform.index
  if platform.hub then return 'platform_destination_already_built' end
  local called,accepted=pcall(function()
    return selected_silo.launch_rocket{type=defines.cargo_destination.space_platform,space_platform=platform}
  end)
  if not called or not accepted then
    if selected_silo.rocket_silo_status==defines.rocket_silo_status.rocket_ready and not platform.hub
        and platform.state~=defines.space_platform_state.starter_pack_on_the_way then
      platform.destroy()
    end
    if not called then error(accepted) end
    return 'platform_launch_refused'
  end
  o.ordered=true
end
local ok,result=pcall(inspect)
if not ok then o.error=tostring(result) else o.code=result end
rcon.print(helpers.table_to_json(o))
"""


def _command(client, *, silo_unit=None, dispatch=False):
    if silo_unit is not None and (type(silo_unit) is not int or silo_unit <= 0):
        raise ValueError("invalid launch silo unit")
    if dispatch and silo_unit is None:
        raise ValueError("launch requires an exact silo")
    selected = "nil" if silo_unit is None else str(silo_unit)
    variables = f'local selected={selected};local dispatch={str(dispatch).lower()};local platform_name="{PLATFORM_NAME}"\n'
    result = live_base._diagnostic_json(live_base.run_silent_command(client, variables + _LUA))
    live_base._validate_query_scope(result, "nauvis", "player")
    if result.get("error"):
        raise ValueError(result["error"])
    if silo_unit is not None and not result.get("code") and [row["unit"] for row in result["silos"]] != [silo_unit]:
        raise ValueError("launch silo identity changed")
    return result


def observe(client):
    try:
        return _command(client)
    except (RuntimeError, OSError, ValueError, TypeError, KeyError) as error:
        return {"code": "platform_launch_survey_unavailable", "error": str(error)[:240], "silos": [], "platforms": []}


def launch(session, *, silo_unit):
    """Order a native launch only with a complete rocket and its paid starter pack aboard."""
    try:
        ordered = _command(session.client, silo_unit=silo_unit, dispatch=True)
        if not ordered.get("ordered"):
            code = ordered.get("code") or "platform_launch_unverified"
            raise WorkStateSignal(code.replace("_", " "), code=code, state="supply_wait",
                                  classification="intended_difficulty", details={"silo_unit": silo_unit})
        return _verify(session.client, silo_unit, ordered)
    except WorkStateSignal:
        raise
    except (RuntimeError, OSError, ValueError, TypeError, KeyError) as error:
        raise WorkStateSignal("The native launch result needs readback", code="platform_launch_readback_required",
                              state="failed", classification="bug",
                              details={"silo_unit": silo_unit, "error": str(error)[:240]}) from error


def _verify(client, silo_unit, ordered):
    consume_wait(OPERATION)
    deadline = time.monotonic() + WAIT_SECONDS
    while True:
        observed = _command(client, silo_unit=silo_unit)
        platform = next((p for p in observed["platforms"] if p["index"] == ordered["ordered_platform"]), {})
        if (observed["tick"] > ordered["tick"] and observed["rocket_launches"] > ordered["rocket_launches"]
                and platform.get("location") == "nauvis" and platform.get("hub") and observed["platform_researched"]):
            return {"ok": True, "code": "done", "state": "completed", "details": {
                "milestone": "starter_platform_built", "silo_unit": silo_unit,
                "parts_required": ordered["silos"][0]["required"], "rockets_built": ordered["silos"][0]["rockets_built"],
                "starter_pack": ordered["silos"][0]["pack"], "order_tick": ordered["tick"], "observed_tick": observed["tick"],
                "rocket_launches_before": ordered["rocket_launches"], "rocket_launches_after": observed["rocket_launches"],
                "platform_index": platform["index"], "hub_unit": platform["hub"], "location": platform["location"],
            }}
        if observed["tick"] < ordered["tick"]:
            raise ValueError("launch readback tick regressed")
        if time.monotonic() >= deadline:
            raise WorkStateSignal("Native starter delivery still pending", code="platform_delivery_pending",
                                  state="constructing", classification="intended_difficulty",
                                  details={"silo_unit": silo_unit, "platform_index": ordered["ordered_platform"]})
        time.sleep(0.5)
