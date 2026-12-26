# Path: orchestrator/mall_outlet.py | Purpose: Read one tick of unit-bound, post-hand mall outlet capacity.
"""Physical preflight only. Room is neither a reservation nor proof of delivery."""
from __future__ import annotations

import json
from collections.abc import Mapping, Sequence

from orchestrator import live_base

MAX_BATCH = 16
_UNITS = ("machine_unit", "requester_unit", "provider_unit", "arm_unit")

_SURVEY = """
if not s or not f then return '{}' end
local statuses={}
for name,id in pairs(defines.entity_status) do statuses[id]=name end
local function owned(e)
  return e and e.valid and e.force==f and e.unit_number and e.to_be_deconstructed()==false
end
local function at(pos,kind,name)
  local found=s.find_entities_filtered{position=pos,radius=0.01,type=kind,name=name,force=f,limit=2}
  local e=found[1]
  if #found==1 and owned(e) and e.type==kind and (not name or e.name==name)
      and e.position.x==pos[1] and e.position.y==pos[2] then return e end
end
local function extras(c,p,r)
  local groups={}
  for i,section in pairs(c.get_logistic_sections().sections) do
    if i>8 or not section.valid or #section.group>256 then return end
    if section.active and section.group~='' then groups[#groups+1]=section.group end
  end
  table.sort(groups); r.groups=groups
  local point=p.get_logistic_point(defines.logistic_member_index.logistic_container)
  local pickups=point and point.targeted_items_pickup
  if not pickups then return end
  local n,total=0,0
  for _,d in pairs(pickups) do
    n=n+1; if n>64 then return end
    total=total+d.count
  end
  r.targeted_pickups=total
end
local function sample(q,r)
  local m=at(q.machine,'assembling-machine')
  if not m then return 'machine_identity' end
  r.machine_unit=m.unit_number; r.machine_name=m.name
  local recipe,quality=m.get_recipe()
  r.recipe=recipe and recipe.name or '-'
  if quality then r.recipe_quality=type(quality)=='string' and quality or quality.name end
  if r.recipe~=q.recipe or (quality and r.recipe_quality~='normal') then return 'recipe_changed' end
  local c=at(q.requester,'logistic-container','requester-chest')
  if not c then return 'requester_identity' end
  r.requester_unit=c.unit_number
  local p=at(q.provider,'logistic-container','passive-provider-chest')
  if not p then return 'provider_identity' end
  r.provider_unit=p.unit_number
  local feed,arm
  local arms=s.find_entities_filtered{position=m.position,radius=4,type='inserter',force=f,limit=65}
  if #arms>64 then return 'arm_limit' end
  for _,a in pairs(arms) do
    if a.pickup_target==c and a.drop_target==m then
      if feed or not owned(a) then return 'feed_identity' end
      feed=a
    elseif a.pickup_target==m and a.drop_target==p then
      if arm or not owned(a) then return 'arm_identity' end
      arm=a
    end
  end
  if not feed then return 'requester_unlinked' end
  if not arm then return 'arm_unlinked' end
  r.feed_unit=feed.unit_number; r.arm_unit=arm.unit_number
  r.machine_status=statuses[m.status]; r.products_finished=m.products_finished
  r.arm_status=statuses[arm.status]; r.arm_active=arm.active; r.arm_energy=arm.energy
  r.arm_filtered=arm.use_filters
  local inv=p.get_inventory(defines.inventory.chest)
  if not inv or not inv.valid or #inv<1 or #inv>128 then return 'inventory_unknown' end
  r.slots=#inv; r.bar=#inv+1
  if inv.supports_bar() then r.bar=inv.get_bar() end
  if not r.bar or r.bar<1 or r.bar>#inv+1 then return 'bar_unknown' end
  local hand=arm.held_stack
  if not hand or type(hand.valid_for_read)~='boolean' then return 'hand_unknown' end
  r.held={count=0}
  if hand.valid_for_read then
    r.held={name=hand.name,quality=hand.quality.name,count=hand.count}
    if not r.held.quality or hand.count<1 then return 'hand_unknown' end
  end
  local function room(name,quality)
    local size=prototypes.item[name].stack_size
    local partial=0
    for i=1,r.bar-1 do
      local slot=inv[i]
      if slot.valid_for_read and slot.name==name and slot.quality.name==quality then
        partial=partial+size-slot.count
      end
    end
    local space=partial+r.empty_slots*size
    -- Never infer interchangeable empty stacks when the engine admits fewer items.
    local item=quality=='normal' and name or {name=name,quality=quality}
    if inv.get_insertable_count(item)<space then return nil end
    return space,size
  end
  r.empty_slots=0
  for i=1,r.bar-1 do
    local readable=inv[i].valid_for_read
    if type(readable)~='boolean' then return 'inventory_unknown' end
    if not readable then r.empty_slots=r.empty_slots+1 end
  end
  r.insertable,r.stack_size=room(q.product,'normal')
  if hand.valid_for_read then
    r.held.insertable,r.held.stack_size=room(r.held.name,r.held.quality)
  end
  local item={name=q.product,quality='normal'}
  r.provider_count=inv.get_item_count(item)
  local output=m.get_output_inventory()
  if output then r.machine_output=output.get_item_count(item) end
  -- Requests and scheduled pickups are context only, never credit for future space.
  pcall(extras,c,p,r)
end
local rows={}
for i,q in ipairs(requests) do
  local r={expected=q}
  local ok,reason=pcall(sample,q,r)
  if not ok then r.error=string.sub(tostring(reason),1,160); reason='native_read_failed' end
  r.unknown=reason; rows[i]=r
end
return helpers.table_to_json({surface=s.name,surface_index=s.index,force=f.name,
  force_index=f.index,tick=game.tick,rows=rows})
"""


def _name(value):
    return isinstance(value, str) and 0 < len(value) <= 128


def _count(value, minimum=0):
    return type(value) is int and minimum <= value <= 2**53 - 1


def _capacity_valid(item, empty, usable):
    size, space = item.get("stack_size"), item.get("insertable")
    return (_count(size, 1) and _count(space)
            and empty * size <= space <= empty * size + (usable - empty) * (size - 1))


def _request(request):
    if not isinstance(request, Mapping):
        return None
    q = {}
    for key in ("machine", "requester", "provider"):
        pos = request.get(key)
        if not (isinstance(pos, (list, tuple)) and len(pos) == 2
                and all(type(n) in (int, float) and -2_000_000 <= n <= 2_000_000 for n in pos)):
            return None
        q[key] = list(pos)
    if not all(_name(request.get(k)) for k in ("recipe", "product")) or not _count(request.get("amount"), 1):
        return None
    for key in _UNITS:
        if key in request:
            if not _count(request[key], 1):
                return None
            q[key] = request[key]
    return dict(q, recipe=request["recipe"], product=request["product"], amount=request["amount"])


def _diagnose(row, q, scope):
    if not isinstance(row, dict) or row.pop("expected", None) != q:
        return {"state": "unknown", "reason": "request_mismatch", **scope}
    reason = row.pop("unknown", None)
    result = {**row, **scope, "product": q["product"], "amount": q["amount"], "state": "unknown"}
    if reason is not None:
        return dict(result, reason=reason if _name(reason) else "malformed_reply")
    units = [row.get(k) for k in (*_UNITS, "feed_unit")]
    if (not all(_count(n, 1) for n in units) or len(set(units)) != len(units)
            or any(k in q and row[k] != q[k] for k in _UNITS)
            or row.get("recipe") != q["recipe"] or row.get("machine_name") not in live_base.ASSEMBLER_TIERS):
        return dict(result, reason="identity_changed")
    held = row.get("held")
    if (not isinstance(held, dict) or not _count(held.get("count"))
            or not all(_count(row.get(k)) for k in ("slots", "bar", "empty_slots"))
            or not 1 <= row["slots"] <= 128 or not row["empty_slots"] < row["bar"] <= row["slots"] + 1
            or not _capacity_valid(row, row["empty_slots"], row["bar"] - 1)):
        return dict(result, reason="capacity_unknown")
    room = row["insertable"]
    if held["count"]:
        same = held.get("name") == q["product"] and held.get("quality") == "normal"
        if (not _name(held.get("name")) or not _name(held.get("quality"))
                or not _capacity_valid(held, row["empty_slots"], row["bar"] - 1)
                or (same and (held["insertable"] != room or held["stack_size"] != row["stack_size"]))):
            return dict(result, reason="hand_unknown")
        if held["count"] > held["insertable"]:
            return dict(result, state="blocked", reason="held_stack_no_room", room_after_hand=0)
        if same:
            room -= held["count"]
        else:
            # Pack the old hand into its own partials first. Only newly occupied
            # slots compete with the next product, at the *product's* stack size.
            size = held["stack_size"]
            partial = held["insertable"] - row["empty_slots"] * size
            occupied = (max(0, held["count"] - partial) + size - 1) // size
            room -= occupied * row["stack_size"]
    result["room_after_hand"] = room
    if room < q["amount"]:
        return dict(result, state="blocked", reason="product_no_room")
    if (row.get("arm_active") is not True or row.get("arm_filtered") is not False
            or type(row.get("arm_energy")) not in (int, float) or not row["arm_energy"] > 0
            or not _name(row.get("arm_status")) or row["arm_status"] in {
                "disabled_by_control_behavior", "disabled_by_script", "no_power",
                "not_plugged_in_electric_network", "not_connected_to_electric_network"}):
        return dict(result, reason="arm_unavailable")
    return dict(result, state="open", reason="room_after_hand")


def observe_outlets(client: live_base.CommandClient, surface: str, force: str,
                    requests: Sequence[Mapping]) -> list[dict]:
    """Sample up to MAX_BATCH mall halves together; preserve order and fail closed.

    Product amounts refer to normal-quality output. Recipe '-' explicitly expects
    an unset assembler. A second read can pin any of the four returned unit IDs.
    """
    def unknown(reason):
        return [{"state": "unknown", "reason": reason} for _ in requests]

    if len(requests) > MAX_BATCH:
        return unknown("batch_limit")
    if not _name(surface) or not _name(force):
        return unknown("invalid_scope")
    results = unknown("invalid_request")
    valid = {i: q for i, request in enumerate(requests) if (q := _request(request)) is not None}
    if not valid:
        return results
    if not callable(getattr(client, "command", None)):
        return unknown("client_unavailable")
    payload = json.dumps(list(valid.values()), separators=(",", ":"), allow_nan=False)
    lua = ("local ok,reply=pcall(function() "
           f"local s=game.surfaces[{live_base.lua_string(surface)}];"
           f"local f=game.forces[{live_base.lua_string(force)}];"
           f"local requests=helpers.json_to_table({live_base.lua_string(payload)});"
           + _SURVEY + "end); rcon.print(ok and reply or '{}')")
    try:
        raw = live_base.run_silent_command(client, lua)
        if not isinstance(raw, str) or len(raw) > 65_536:
            return unknown("invalid_reply")
        report = live_base._diagnostic_json(raw)
        live_base._validate_query_scope(report, surface, force)
    except (OSError, RuntimeError, TypeError, ValueError):
        return unknown("read_failed")
    rows = report.get("rows")
    if not isinstance(rows, list) or len(rows) != len(valid):
        return unknown("row_count_mismatch")
    scope = {k: report[k] for k in ("surface", "surface_index", "force", "force_index", "tick")}
    for (index, q), row in zip(valid.items(), rows, strict=True):
        results[index] = _diagnose(row, q, scope)
    return results
