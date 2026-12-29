-- Path: forge/belt/rocketry.lua | Purpose: The thirteen hundred rockets a ship takes to Aquilo: explosives from coal, sulfur and water, and a bench that makes them into rockets.
--
-- Nothing at home made explosives: the first ship that had its turrets waited for these rockets for good. Three machines make seven hundred in ninety thousand ticks,
-- the one in the mall three times as long, so the bench stands as soon as the engineer has landed on the last of the inner planets.
local E, D, R, T, K = require("engine"), require("design"), require("router"), require("terrain"), require("tech")
local M = {}
local floor, abs = math.floor, math.abs
local BOX, REQ, ARM = "passive-provider-chest", "requester-chest", "fast-inserter"
local PLANTS, BENCHES = 2, 3

local function bound(st)
  if st.cfg.rocketry == false or st.rocketry and st.fuel_tap and st.powder or not (st.robots_up and st.trips) then return false end
  local polar = false
  for _, t in ipairs(st.trips) do
    if t.world == "aquilo" then polar = true
    elseif t.step ~= "dead" and not (t.col and t.col.landed) then return false end
  end
  return polar and not K.locked("rocket") and not K.locked("explosives") and not K.locked(REQ)
end

-- Sulfur goes from its plants straight to where it is used and lies in no chest, and so does solid fuel. An arm beside a belt that carries it takes some off.
local function off(st, item, bar)
  T.survey(E.surface())
  local base, belts = st.ports[1], {}
  for _, b in pairs(E.surface().find_entities_filtered{type = "transport-belt", force = "player"}) do
    if b.get_item_count(item) > 0 then
      local x, y = floor(b.position.x), floor(b.position.y)
      belts[#belts + 1] = {x = x, y = y, far = abs(x - base.x) + abs(y - base.y)}
    end
  end
  table.sort(belts, function(p, q) if p.far ~= q.far then return p.far < q.far end if p.x ~= q.x then return p.x < q.x end return p.y < q.y end)
  for _, b in ipairs(belts) do for k = 0, 3 do
    local dx, dy = R.DX[k + 1], R.DY[k + 1]
    local parts = {
      {n = "inserter", x = b.x + 0.5 + dx, y = b.y + 0.5 + dy, d = (4 * k + 8) % 16, filter = item},
      {n = BOX, x = b.x + 0.5 + 2 * dx, y = b.y + 0.5 + 2 * dy, bar = bar},
    }
    if T.clear(floor(parts[1].x), floor(parts[1].y), 1, 1) and T.clear(floor(parts[2].x), floor(parts[2].y), 1, 1) and E.free(st, parts) then
      local mark = #st.journal
      E.claim(st, parts)
      -- (the first one drawn had no pole near it, and its arm never moved)
      local pole = E.spot(st, parts[1].x, parts[1].y, "medium-electric-pole", 3)
      if pole then parts[3] = pole; E.claim(st, {pole}); return parts end
      E.rollback(st, mark)
    end
  end end
end

-- Machine by machine: a chest that asks, an arm in, an arm out, a chest that holds three hundred.
function M.bench(g)
  local list = {}
  for i = 0, BENCHES - 1 do
    local y = 4 * i
    for _, e in ipairs{g:ent("assembling-machine-2", 2, y, 0, 3, 3, {recipe = "rocket"}), g:ent(REQ, 0, y + 1, nil, 1, 1, {ask = {explosives = 40, ["iron-plate"] = 80}}),
      g:ent(ARM, 1, y + 1, 12), g:ent(ARM, 5, y + 1, 12), g:ent(BOX, 6, y + 1, nil, 1, 1, {bar = 4}), g:ent("medium-electric-pole", 3, y + 3)} do list[#list + 1] = e end
  end
  return list
end

local function wells(st)
  local water = {}
  for _, l in ipairs{st.D2 and st.D2.acid and st.D2.acid.water or false} do for _, p in ipairs(l or {}) do water[#water + 1] = p end end
  for _, p in ipairs(st.D2 and st.D2.rows or {}) do for _, q in ipairs(p.water or {}) do water[#water + 1] = q end end
  return water
end
-- Two plants more once the first ones stand. (A ship for the Edge takes 3,600 explosives, the rockets for every flight to Aquilo a thousand and more, and two plants make 1,700 in a hundred thousand ticks:
-- that ship had steel and cable for its shells aboard and not one shell for 800,000 ticks.)
local function more(st)
  if not st.rocketry then return false, "the first ones" end
  T.survey(E.surface())
  local water, n = wells(st), 0
  for _ = 1, PLANTS do
    local e = D.sip(st, water, "explosives", {coal = 40, sulfur = 40}, 5, "chemical-plant")
    if e then n = n + 1; for _, q in ipairs(e) do if q.n == REQ or q.n == BOX then E.cover(st, q.x, q.y, 23) end end; E.emit(st, "rocketry", e) end
  end
  if n == 0 then return false, "no water" end
  return true, n
end
local function draw(st)
  local water = wells(st)
  local parts = {}
  local tap = off(st, "sulfur", 4)
  if not tap then return false, "no sulfur" end
  parts[1] = tap
  for _ = 1, PLANTS do
    local e = D.sip(st, water, "explosives", {coal = 40, sulfur = 40}, 5, "chemical-plant")
    if e then parts[#parts + 1] = e end
  end
  if #parts == 1 then return false, "no water" end
  local base = st.ports[1]
  local site = D.find_block(st, 7, 4 * BENCHES, 0, 0, base.x, base.y, 120, function(g) local x, y = g:at(3, 6); return abs(x - base.x) + abs(y - base.y) end)
  if not site then return false, "no ground" end
  parts[#parts + 1] = M.bench(site)
  E.claim(st, parts[#parts])
  for _, l in ipairs(parts) do
    for _, e in ipairs(l) do if e.n == REQ or e.n == BOX then E.cover(st, e.x, e.y, 23) end end
    E.emit(st, "rocketry", l)
  end
  return true, #parts - 2
end

-- Forty pieces of solid fuel go to Aquilo, for its coolant. Nobody at home had any to give: the kit waited for them and went without.
local function fuel(st)
  local tap = off(st, "solid-fuel", 3)
  if not tap then return false, "no solid fuel" end
  E.cover(st, tap[2].x, tap[2].y, 23)
  E.emit(st, "rocketry", tap)
  return true
end
local function try(st, name, f)
  if st[name] or game.tick < (st["next_" .. name] or 0) then return end
  local saved, tag = st.journal, st.tag
  st.journal = {}
  local ok, why = f(st)
  if not ok then E.rollback(st, 0) end
  st.journal, st.tag = saved, tag
  st[name], st["next_" .. name] = ok or nil, game.tick + 36000
  E.log{event = name, ok = ok, why = not ok and why or nil, plants = ok and why or nil}
end
-- The refineries of a fuel row lock themselves up once its chest has been full for a while: gas has nowhere to go as the belt of solid fuel is full, that stays full as no machine makes rocket fuel, and those lack the
-- light oil only the refineries give. (Twelve machines stood like that from 2.5 million ticks on, for good, beside a full chest at first; at the discovery of Aquilo 594 cans were left of 2,840.) A recipe taken out and
-- put in again empties a refinery: a few rounds of light oil are enough to set the row going.
local function stuck(st, pre)
  local s = defines.entity_status
  local rows, still, full = {}, 0, {}
  for _, u in ipairs(st.units) do
    if u.kind == pre .. "rocketfuel" then for _, e in ipairs(u.ents) do local m = e.e
      if m and m.valid and m.type == "assembling-machine" then rows[#rows + 1] = m; if m.status == s.fluid_ingredient_shortage then still = still + 1 end end
    end elseif u.kind == pre .. "fuel" then for _, e in ipairs(u.ents) do local m = e.e
      if m and m.valid and m.name == "oil-refinery" then if m.status ~= s.full_output then return false end; full[#full + 1] = m end
    end end
  end
  return #rows > 0 and still == #rows and #full > 0 and full
end
M.stuck = stuck
function M.unlock(st)
  if (game.tick - (st.t0 or 0)) % 1800 ~= 0 or not st.robots_up or not st.units then return end
  st.locked_up = st.locked_up or {}
  for _, pre in ipairs{"c-", "k-"} do
    local full = stuck(st, pre)
    st.locked_up[pre] = full and (st.locked_up[pre] or 0) + 1 or nil
    if full and st.locked_up[pre] >= 2 then
      for _, m in ipairs(full) do
        local r, q = m.get_recipe()
        local d, mirror = m.direction, m.mirroring
        if r then m.set_recipe(nil); m.set_recipe(r, q); m.direction = d; m.mirroring = mirror end
      end
      E.log{event = "fuel_lock", row = pre .. "fuel", refineries = #full}
    end
  end
end
function M.tick(st)
  M.unlock(st)
  if not bound(st) then return end
  try(st, "rocketry", draw)
  try(st, "fuel_tap", fuel)
  if st.rocketry then try(st, "powder", more) end
end
return M
