# Path: orchestrator/retirement_storage.py | Purpose: Add usable bot storage before a selected, capacity-blocked teardown.
from __future__ import annotations

import json
import math

from orchestrator import live_base
from orchestrator.bootstrap_district import BootstrapLifecycleError
from tools.rcon_client import RconError
from orchestrator.parts_mall import MaterialShortage
from orchestrator.session_config import active_session_config
from orchestrator.work_state import WorkStateSignal
from planners.plan_validation import validate_build_plan


def enabled():
    config = active_session_config()
    return bool(config and config.central_storage)


def _pads(reference, reserved):
    """Four yellow chests per pad, with an untouched one-tile margin."""
    cx, cy = map(math.floor, reference)
    sites = []
    for dx in range(-40, 41, 4):
        for dy in range(-40, 41, 4):
            x, y = cx + dx - 1, cy + dy - 1
            if not any((i, j) in reserved for i in range(x-1, x+3) for j in range(y-1, y+3)):
                sites.append((dx*dx + dy*dy, x, y))
    return [(x, y) for _, x, y in sorted(sites)]


def _reserved(bridge):
    from orchestrator import science_feedstocks as feed
    from orchestrator.dedicated_science import owned_science_layout_tiles
    from orchestrator.mall_builder import _reserved_district_tiles, mall_grid_reserved_tiles
    from orchestrator.power_district import load_reserved_tiles

    episode, path = feed._identity(bridge, "nauvis", "player")
    return (_reserved_district_tiles("nauvis", "player")
            | mall_grid_reserved_tiles(bridge.storage_reference)
            | load_reserved_tiles(bridge.script_output, exclude_owner="central_retirement_storage")
            | owned_science_layout_tiles(bridge)
            | set(feed._reserved_tiles(feed._load(path, episode), bridge=bridge)))


# The room probe has already established identical coverage across the batch.
# Use only one dispatch network. One pending storage ghost is enough to wait.
_SURVEY = """
local s,f=game.surfaces.nauvis,game.forces.player
local name='storage-chest'
local nets=s.find_logistic_networks_by_construction_area(q.target,f)
if #nets~=1 then rcon.print('wait') return end
local n=nets[1]
local function covered(p)
  return s.find_logistic_network_by_position(p,f)==n
end
for _,g in pairs(s.find_entities_filtered{type='entity-ghost',ghost_name=name,force=f}) do
  if covered(g.position) then rcon.print('pending') return end
end
local stock=math.max(0,n.get_item_count(name))
if stock==0 then
  local recipe=f.recipes[name]
  if not recipe or not recipe.enabled or (n.get_item_count('advanced-circuit')<=0 and
     f.get_item_production_statistics(s).get_input_count('advanced-circuit')==0) then
    rcon.print('wait') return
  end
end
local first
for i,p in ipairs(q.pads) do
  local x,y=p[1],p[2]
  local clear,used=true,0
  for _,e in pairs(s.find_entities_filtered{area={{x-0.99,y-0.99},{x+2.99,y+2.99}}}) do
    if e.name==name and e.force==f and e.logistic_network==n and not e.to_be_deconstructed()
      and not e.storage_filter and e.position.x>=x and e.position.x<x+2 and e.position.y>=y and e.position.y<y+2 then
      used=used+1
    elseif e.type~='construction-robot' and e.type~='logistic-robot' then clear=false break end
  end
  if clear and used<4 then
    local slot
    for j=0,3 do
      local pos={x+0.5+j%2,y+0.5+math.floor(j/2)}
      if not covered(pos) then clear=false break end
      if not s.find_entity(name,pos) then
        if not s.can_place_entity{name=name,position=pos,force=f} then clear=false break end
        slot=slot or j
      end
    end
    if clear and slot then
      local candidate={pad=i,slot=slot,stock=stock}
      if used>0 then first=candidate break end
      first=first or candidate
    end
  end
end
rcon.print(first and helpers.table_to_json(first) or 'wait')
"""


def _survey(client, target, pads):
    payload = json.dumps(dict(target=target, pads=pads), separators=(',', ':'), allow_nan=False)
    lua = f"local q=helpers.json_to_table({live_base.lua_string(payload)}) " + ' '.join(_SURVEY.splitlines())
    reply = live_base.run_silent_command(client, lua).strip()
    if reply in ("pending", "wait"):
        return None
    try:
        result = json.loads(reply)
        index, slot, stock = result['pad'], result['slot'], result['stock']
        if (any(type(i) is not int for i in (index, slot, stock))
                or not 1 <= index <= len(pads) or not 0 <= slot < 4 or stock < 0):
            return None
    except (ValueError, TypeError, KeyError):
        return None
    x, y = pads[index-1]
    return (x + 0.5 + slot % 2, y + 0.5 + slot // 2), stock, (x, y)


def stage_storage(client, bridge, surface, force, target, emit):
    """Stage at most one real chest. Only a later native capacity survey can release the teardown."""
    from orchestrator.construction_coverage import _submit

    if ((surface, force) != ("nauvis", "player") or not enabled()
            or not getattr(bridge, "storage_reference", None)
            or not getattr(bridge, "episode_id", None)
            or getattr(getattr(bridge, "operation_invocations", None), "episode_id", None) != bridge.episode_id):
        return
    try:
        pads = _pads(bridge.storage_reference, _reserved(bridge))
        choice = _survey(client, target, pads) if pads else None
    except (BootstrapLifecycleError, OSError, RconError, live_base.TelemetryError, ValueError) as error:
        emit(f"Storage expansion deferred because the site survey failed ({error})")
        return
    if not choice:
        return
    (x, y), stock, (left, top) = choice
    owner = "central_retirement_storage"
    if not stock:
        if not live_base.transferable_items(client, surface, force).get("storage-chest"):
            raise MaterialShortage(owner, {"storage-chest": 1}, {})
        return  # Stock stranded in a different network cannot fund this ghost.
    plan = {"surface": surface, "force": force, "phases": [{"name": owner, "actions": [
        {"action_type": "place_ghost", "entity": "storage-chest", "position": {"x": x, "y": y}},
    ]}]}
    plan["reserved_tiles"] = [[i, j] for i in range(left, left+2) for j in range(top, top+2)]
    validate_build_plan(plan)
    _submit(client, bridge, surface, plan, owner, emit, require_funded=True, preserve_poles=True)
    raise WorkStateSignal(
        f"Waiting for usable storage at {(x, y)} before teardown", code="pending_system_construction",
        classification="intended_difficulty", state="constructing", details={"stage": owner, "position": [x, y]},
    )
