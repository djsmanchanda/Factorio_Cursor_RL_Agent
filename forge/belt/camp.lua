-- Path: forge/belt/camp.lua | Purpose: A building camp: a roboport, robots and a chest of parts right where the next pieces go up.
--
-- Robots that live at the mall take five thousand ticks to the second bus and back, and see no parts there: a hundred and twenty of them once stood idle
-- while the engineer carried out five thousand pieces alone. A real builder takes them along. The camp stands where most of the next step lies; the
-- engineer brings it what its robots will need, by the bagful, and builds what lies elsewhere. When little is left to do there it is packed up, robots and
-- all, and goes to the next place.
local T = require("terrain")
local E = require("engine")
local K = require("tech")
local M = {}
local floor, abs, max, min = math.floor, math.abs, math.max, math.min
M.RANGE = 53                              -- a roboport builds 55 tiles out
local CELL, LEAST, LITTLE = 13, 120, 20   -- pieces that make a camp worth the trip, and pieces for which nobody stays
-- The chest holds no more than fits into the pockets again.
local CAP = {["transport-belt"] = 600, ["underground-belt"] = 100, inserter = 150, ["long-handed-inserter"] = 100, ["electric-furnace"] = 50, ["electric-mining-drill"] = 50, pipe = 200, ["pipe-to-ground"] = 100}
local function cap(n) return CAP[n] or min(50, prototypes.item[n].stack_size) end

-- Pieces still to be put up in the steps up to `front`, except what only an engineer can do.
local function work(st, front)
  local list = {}
  for _, l in ipairs{st.active, st.queue} do for _, id in ipairs(l) do
    local u = st.units[id]
    if (u.stage or 0) <= front and u.kind ~= "road" and u.kind ~= "camp" and not u.swap and not u.mods and not u.remove then
      local known = true
      for n in pairs(u.bom) do known = known and not K.locked(n) end
      if known then for _, e in pairs(u.ents) do if not (e.e and e.e.valid) then list[#list + 1] = {e.x, e.y, e.item or e.n, id} end end end
    end
  end end
  return list
end
-- The place with most of them round it, away from what the mall's own robots reach from any port that stands. (Robots were carried to places they could fly to.)
local function site(st, list)
  local n, up = {}, {}
  for _, q in ipairs(st.ports) do if st.posts[q.k] and st.posts[q.k].active then up[#up + 1] = q end end
  for _, p in ipairs(list) do
    local far = true
    for _, q in ipairs(up) do if max(abs(p[1] - q.x), abs(p[2] - q.y)) <= M.RANGE then far = false; break end end
    if far then local k = floor(p[1] / CELL) * 4096 + floor(p[2] / CELL); n[k] = (n[k] or 0) + 1 end
  end
  local best, most
  for k in pairs(n) do
    local a = floor(k / 4096 + 0.5); local b = k - a * 4096
    local q = 0
    for i = -3, 3 do for j = -3, 3 do q = q + (n[(a + i) * 4096 + b + j] or 0) end end
    if not most or q > most or q == most and k < best then best, most = k, q end
  end
  if not best then return end
  local a = floor(best / 4096 + 0.5); local b = best - a * 4096
  return (a + 0.5) * CELL, (b + 0.5) * CELL, most
end
function M.covers(st, x, y) local c = st.camp; return c and c.step == "up" and abs(x - c.x) < M.RANGE and abs(y - c.y) < M.RANGE end

local function pitch(st, promote, robots)
  local x, y, n = site(st, work(st, st.front or 0))
  if not x or n < LEAST then return end
  T.survey(E.surface())
  local port = E.spot(st, x, y, "roboport", 28)
  if not port then return end
  E.claim(st, {port})
  local pole = E.spot(st, port.x - 3, port.y, "big-electric-pole", 0) or E.spot(st, port.x + 3, port.y, "big-electric-pole", 0) or E.spot(st, port.x, port.y - 3, "big-electric-pole", 2)
    or E.spot(st, port.x - 3, port.y, "medium-electric-pole", 3)
  local box = E.spot(st, port.x + 3, port.y + 3, "storage-chest", 8)
  if not pole or not box then M.free(st, {port}); return end
  E.claim(st, {pole, box})
  box.store, box.camp = true, true
  local ents = {port, pole}
  E.join(st, ents, nil, true)
  local c = {x = port.x, y = port.y, port = port, box = box, step = "carry", robots = robots, t = game.tick, n = n, has = {}}
  local u = E.add(st, {kind = "camp", ents = ents})
  local v = E.add(st, {kind = "camp", ents = {box}, deps = {[u.id] = true}})
  local ids = {u.id, v.id}
  c.up = {u.id, v.id}
  -- those that came along with the last camp, and the idle ones at the mall
  local have = st.hand.c.get_main_inventory().get_item_count("construction-robot")
  if have < robots then
    local home = st.ports[1]
    local w = E.add(st, {kind = "camp", ents = {}, takes = {{n = "construction-robot", q = robots - have, x = home.x, y = home.y}}})
    c.take = w.id; ids[#ids + 1] = w.id
  end
  st.camp, st.camps = c, (st.camps or 0) + 1
  promote(st, ids)
  E.log{event = "camp", step = "pitched", at = {port.x, port.y}, work = n, robots = robots}
end
function M.free(st, list)
  for _, e in ipairs(list) do
    local w, h = E.size(e.n, e.d)
    for a = floor(e.x - w / 2 + 0.01), floor(e.x - w / 2 + 0.01) + w - 1 do for b = floor(e.y - h / 2 + 0.01), floor(e.y - h / 2 + 0.01) + h - 1 do E.set(st, "occ", a * 4096 + b, nil) end end
  end
end
-- What the chest should hold for the pieces round it. Only what lies ready somewhere is fetched: the pieces themselves have the mall make the rest.
local function supply(st, c, list, promote)
  local want, inv = {}, c.box.e.get_inventory(defines.inventory.chest)
  for _, p in ipairs(list) do if abs(p[1] - c.x) < M.RANGE and abs(p[2] - c.y) < M.RANGE then want[p[3]] = (want[p[3]] or 0) + 1 end end
  c.has = {}
  for _, i in pairs(inv.get_contents()) do c.has[i.name] = i.count end
  if c.load and not st.units[c.load].done then
    if game.tick - (st.units[c.load].placed or game.tick) < 18000 then return end
    for _, l in ipairs(st.units[c.load].loads) do l.q = 0 end   -- it never came together: asked for anew
  end
  local loads, all, names = {}, 0, {}
  for n in pairs(want) do names[#names + 1] = n end
  table.sort(names)
  for _, n in ipairs(names) do
    local top, have = min(want[n], cap(n)), c.has[n] or 0
    local q = min(top - have, (st.stock_seen[n] or 0) - have)
    if q > 0 and (have < 0.4 * top or q >= 40) then loads[#loads + 1] = {n = n, q = q, x = c.box.x, y = c.box.y, at = "storage-chest", free = true}; all = all + q end
  end
  if all < 25 and (all == 0 or game.tick - (c.fed or 0) < 3600) then return end
  c.fed = game.tick
  c.load = E.add(st, {kind = "camp", ents = {}, loads = loads}).id
  promote(st, {c.load})
end

function M.tick(st, promote)
  if not st.hand or st.outpost or st.hand.away or not st.robots_up or (st.cfg.scratch.camp or 0) == 0 or (game.tick - st.t0) % 300 >= st.cfg.plan_every then return end
  local c, home = st.camp, st.ports[1]
  if not c then
    if K.locked("storage-chest") or not st.campus_t or (st.camp_t or 0) > game.tick then return end
    st.camp_t = game.tick + 1800
    local p = st.posts.p0 and st.posts.p0.active and E.surface().find_entity("roboport", {home.x, home.y})
    local net = p and p.logistic_network
    -- (only what sits in this port can be taken along. The others rest in ports all over the factory: eight camps in a row were pitched for sixty robots,
    -- found none, and were packed up again)
    local n = (net and p.get_inventory(defines.inventory.roboport_robot).get_item_count("construction-robot") or 0) + st.hand.c.get_main_inventory().get_item_count("construction-robot")
    -- (a few stay at the mall)
    n = min(st.cfg.scratch.camp, n - 5)
    if n >= 20 then pitch(st, promote, n) end
    return
  end
  local port, box = c.port.e, c.box.e
  if c.step == "carry" then
    if game.tick - c.t > 60000 then c.step = "fold"; E.log{event = "camp", step = "given up"}; return end
    for _, id in ipairs(c.up) do if not st.units[id].done then return end end
    if c.take and not st.units[c.take].done then return end
    if not c.put then
      local q = min(c.robots, st.hand.c.get_main_inventory().get_item_count("construction-robot"))
      if q == 0 then c.step = "fold"; return end
      c.put = E.add(st, {kind = "camp", ents = {}, loads = {{n = "construction-robot", q = q, x = c.x, y = c.y, free = true}}}).id
      promote(st, {c.put})
      supply(st, c, work(st, st.front or 0), promote)
      return
    end
    if not st.units[c.put].done then return end
    c.step, c.t = "up", game.tick
    E.log{event = "camp", step = "up", at = {c.x, c.y}}
  elseif c.step == "up" then
    if not (port and port.valid and box and box.valid) then st.camp = nil; return end
    local list = work(st, st.front or 0)
    local here = 0
    for _, p in ipairs(list) do if abs(p[1] - c.x) < M.RANGE and abs(p[2] - c.y) < M.RANGE then here = here + 1 end end
    c.here = here
    if here > LITTLE then c.quiet = nil; supply(st, c, list, promote); return end
    c.quiet = c.quiet or game.tick
    local _, _, n = site(st, list)
    local net = port.logistic_network
    if n and n >= LEAST and n > 3 * here and game.tick - c.quiet > 1200 and net and net.available_construction_robots == net.all_construction_robots then c.step = "fold" end
  elseif c.step == "fold" then
    if not c.fold then
      if c.load and not st.units[c.load].done then for _, l in ipairs(st.units[c.load].loads) do l.q = 0 end end
      local list = {}
      for _, e in ipairs{c.box, c.port} do if e.e and e.e.valid then list[#list + 1] = e end end
      c.fold = E.add(st, {kind = "camp", ents = {}, fold = list}).id
      promote(st, {c.fold})
    elseif st.units[c.fold].done then
      M.free(st, {c.port, c.box})
      E.log{event = "camp", step = "packed", at = {c.x, c.y}, stood = game.tick - c.t}
      st.camp, st.camp_t = nil, 0
    end
  end
end
return M
