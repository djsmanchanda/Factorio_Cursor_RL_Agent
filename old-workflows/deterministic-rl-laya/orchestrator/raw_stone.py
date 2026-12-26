# Path: orchestrator/raw_stone.py | Purpose: Have construction robots mine map rocks for the few raw stone a boiler or furnace needs.
"""Mined stone all goes to brick, so the logistic network holds none for a boiler (5 stone).

The 2026-12-22 supply chain cohort refused 116 boiler and stone-furnace batches this way, in 19 runs.
Four of its stalled saves each had 60 to 78 stone-bearing rocks in robot reach. Robots carry a mined
rock's products to storage, so this needs no chest, drill or mall cell.
"""
from __future__ import annotations

from collections.abc import Callable
import json

from orchestrator import live_base

#: Three or four rocks: a boiler, spare furnaces and the loan's own headroom.
STONE_STOCK = 50

_ORDER = """
local s=game.surfaces[q.surface]
local rocks,pending={},0
for _,e in pairs(s.find_entities_filtered{type='simple-entity',force='neutral'}) do
  local stone=0
  for _,p in pairs(e.prototype.mineable_properties.products or {}) do
    if p.name=='stone' then stone=p.amount or p.amount_min or 0 end
  end
  if stone>0 then
    if e.to_be_deconstructed(q.force) then
      pending=pending+stone
    else
      rocks[#rocks+1]={e=e,stone=stone,d=(e.position.x-q.near[1])^2+(e.position.y-q.near[2])^2}
    end
  end
end
table.sort(rocks,function(a,b) return a.d<b.d end)
local ordered={}
for _,r in ipairs(rocks) do
  if pending>=q.amount then break end
  local served=false
  for _,n in pairs(s.find_logistic_networks_by_construction_area(r.e.position,q.force)) do
    if n.all_construction_robots>0 and #n.storages>0 then served=true break end
  end
  if served and r.e.order_deconstruction(q.force) then
    pending=pending+r.stone
    ordered[#ordered+1]={r.e.position.x,r.e.position.y}
  end
end
rcon.print(helpers.table_to_json{pending=pending,ordered=ordered,rocks=#rocks})
"""


def mine_rocks(client, surface: str, force: str, needed: int, near, emit: Callable[[str], None]) -> int:
    """Order the nearest reachable rocks; return the raw stone now on its way, counting earlier orders."""
    query = json.dumps({"surface": surface, "force": force, "near": [float(near[0]), float(near[1])],
                        "amount": max(STONE_STOCK, int(needed))})
    raw = live_base.run_silent_command(
        client, "local q=helpers.json_to_table(" + live_base.lua_string(query) + ");" + " ".join(_ORDER.splitlines()))
    reply = json.loads(raw)
    ordered = list(reply["ordered"])  # An empty Lua table arrives as {}.
    if ordered:
        emit(f"  RAW STONE FROM ROCKS (ops_raw_stone_from_rocks): robots are mining {len(ordered)} rock(s) near "
             f"({ordered[0][0]:g}, {ordered[0][1]:g}); {reply['pending']:g} stone on its way")
    return int(reply["pending"])
