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
  if st.cfg.rocketry == false or not (st.robots_up and st.trips) or st.ship and st.ship.polar and st.rocketry then return false end
  local polar = false
  for _, t in ipairs(st.trips) do
    if t.world == "aquilo" then polar = true
    elseif t.step ~= "dead" and not (t.col and t.col.landed) then return false end
  end
  return polar and not K.locked("rocket") and not K.locked("explosives") and not K.locked(REQ)
end

-- Sulfur goes from its plants straight to where it is used and lies in no chest. An arm beside a belt that carries it takes some off.
local function sulfur(st)
  local base, belts = st.ports[1], {}
  for _, b in pairs(E.surface().find_entities_filtered{type = "transport-belt", force = "player"}) do
    if b.get_item_count("sulfur") > 0 then
      local x, y = floor(b.position.x), floor(b.position.y)
      belts[#belts + 1] = {x = x, y = y, far = abs(x - base.x) + abs(y - base.y)}
    end
  end
  table.sort(belts, function(p, q) if p.far ~= q.far then return p.far < q.far end if p.x ~= q.x then return p.x < q.x end return p.y < q.y end)
  for _, b in ipairs(belts) do for k = 0, 3 do
    local dx, dy = R.DX[k + 1], R.DY[k + 1]
    local parts = {
      {n = "inserter", x = b.x + 0.5 + dx, y = b.y + 0.5 + dy, d = (4 * k + 8) % 16, filter = "sulfur"},
      {n = BOX, x = b.x + 0.5 + 2 * dx, y = b.y + 0.5 + 2 * dy, bar = 4},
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

local function draw(st)
  T.survey(E.surface())
  local water = {}
  for _, l in ipairs{st.D2 and st.D2.acid and st.D2.acid.water or false} do for _, p in ipairs(l or {}) do water[#water + 1] = p end end
  for _, p in ipairs(st.D2 and st.D2.rows or {}) do for _, q in ipairs(p.water or {}) do water[#water + 1] = q end end
  local parts = {}
  local tap = sulfur(st)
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

function M.tick(st)
  if st.rocketry or game.tick < (st.next_rocketry or 0) or not bound(st) then return end
  local saved, tag = st.journal, st.tag
  st.journal = {}
  local ok, why = draw(st)
  if not ok then E.rollback(st, 0) end
  st.journal, st.tag = saved, tag
  st.rocketry, st.next_rocketry = ok or nil, game.tick + 36000
  E.log{event = "rocketry", ok = ok, why = not ok and why or nil, plants = ok and why or nil}
end
return M
