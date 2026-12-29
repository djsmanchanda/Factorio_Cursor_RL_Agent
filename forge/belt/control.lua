-- Path: forge/belt/control.lua | Purpose: Director of the belt factory: releases the drawn blocks in order, pays for them and reports.
--
-- Robots build, and carry items only for the mall. Ore, plates, parts, science and coal all travel by belt.
local Config = require("config")
local Scout = require("scout")
local Trace = require("tick_trace")
local Biolabs = require("biolabs")
local Nuclear = require("nuclear")
local T = require("terrain")
local E = require("engine")
local B = require("blocks")
local D = require("design")
local MRP = require("mrp")
local G = require("grow")
local S = require("space")
local Fleet = require("fleet")
local K = require("tech")
local Pilot = require("pilot")
local Tiers = require("tiers")
local Starter = require("starter")
local Workshop = require("workshop")
local Camp = require("camp")
local Hand = require("hand")
local Ring = require("ring")
local X = require("expedition")
local Ahead = require("ahead")
local PackBelt = require("packbelt")
local Liner = require("liner")
local CoalNet = require("coalnet")
local R = require("router")
local floor, abs, max, min, ceil = math.floor, math.abs, math.max, math.min, math.ceil

local function network()
  local st = storage.F
  return E.surface().find_logistic_network_by_position(st.hand and st.ports[1] or st.base_port, "player")
end

---------------------------------------------------------------- mall
-- The same on the belt loop (blocks.lua): there the arm from the loop comes with the machine, or, for those that stand before there is a loop, with that.
local function ring_unit(st, slot)
  local m = (st.designs[1] or st.D).mall
  local ents, arms, pair, half = B.ring_slot(m.x, m.y, slot, st.cfg.mall_machine, st.pole)
  if not ents then return end
  ents[2].n = "fast-inserter"
  if half == 0 then E.join(st, ents) end
  st.npairs = max(st.npairs or 0, pair + 1)
  local u = E.add(st, {kind = "mall", ents = ents, craft = true, pair = pair + 1, slot = half + 1, frame = "p0"})
  st.half = st.half or {}
  if half == 0 then st.half[pair] = u.id elseif st.half[pair] then u.deps = u.deps or {}; u.deps[st.half[pair]] = true end
  if st.ring then
    local v = E.add(st, {kind = "ring", ents = arms, frame = "p0"})
    v.after = {}; for _, id in ipairs(st.ring.units) do v.after[id] = true end
  else st.unlooped = st.unlooped or {}; for _, a in ipairs(arms) do st.unlooped[#st.unlooped + 1] = a end end
  return u
end
-- What hands things to the loop or takes them off it is set up when the loop stands: an arm at an open end would pile them up there.
local function on_ring(st, ents)
  local n0 = #st.units
  E.emit(st, "ring", ents, {size = 60})
  for i = n0 + 1, #st.units do local u = st.units[i]; if not u.poles then u.after = u.after or {}; for _, id in ipairs(st.ring.units) do u.after[id] = true end end end
end
-- `what`: nothing for the loop itself with the machines that make gears, cable and circuits for it, or a thing that joins later: one that is made there, or one
-- for which the engineer, and later the robots, fill a chest at a free dock.
local ring
function ring(st, what)
  local m = st.D.mall
  if not m.ring then return end
  if not what then
    local p, n0 = B.ring(m.x, m.y), #st.units
    st.ring = {read = p.read, gates = {}, arms = {}, hampers = {}, works = {}, hard = {}, units = {}, wired = {}, n = {}, flow = {}, live = {}, seen = {}, owed = {}, top = {}, links = {}, spare = {["iron-stick"] = p.makers["iron-stick"], pipe = p.makers.pipe}}
    E.emit(st, "ring", p.belts, {nowire = true, size = 40})
    for i = n0 + 1, #st.units do st.ring.units[#st.ring.units + 1] = i end
    E.emit(st, "ring", p.poles)
    on_ring(st, st.unlooped or {}); st.unlooped = nil
    for _, item in ipairs{"iron-plate", "copper-plate", "steel-plate", "stone-brick"} do local t = st.D.taps[item]; if t and t.drawn then if t.gate then on_ring(st, t.gate) else ring(st, item) end end end
    for _, item in ipairs{"iron-gear-wheel", "electronic-circuit"} do on_ring(st, p.makers[item]) end
  elseif st.D.taps[what] and st.D.taps[what].link then
    local q = st.D.taps[what].link
    E.emit(st, "feed-belt", q.run, {nowire = true, size = 40}); on_ring(st, {q.arm}); on_ring(st, q.gate)
    st.ring.links[#st.ring.links + 1] = q
  elseif st.ring.spare[what] then on_ring(st, st.ring.spare[what]); st.ring.spare[what] = nil
  else
    for i in ipairs(m.docks) do if not (m.taken and m.taken[i]) then
      m.taken = m.taken or {}; m.taken[i] = what
      local box, gate = B.ring_dock(m.x, m.y, i, what, nil, true)
      E.emit(st, "ring", box); on_ring(st, gate)
      return
    end end
  end
end
local function mall_unit(st, slot)
  if (st.designs[1] or st.D).mall.ring then return ring_unit(st, slot) end
  -- slot 0, 1, 2 ..: first both halves of pair 0, then pair 1, ...
  local m = st.mall
  local pair, half = floor(slot / 2), slot % 2
  -- from the roboport's pole outwards, so each pair's pole reaches the one before it
  local strip, c = floor(pair / 6), 5 - pair % 6
  local site = m[strip + 1]
  if not site then return end
  -- without the technology there are only as many requester chests as the starting chest holds
  if half == 0 and not st.hand and K.locked("requester-chest") then
    if st.req_left <= 0 then st.mall_wait = st.mall_wait or {}; st.mall_wait[pair] = {}; end
    if st.mall_wait and st.mall_wait[pair] then table.insert(st.mall_wait[pair], slot); return end
    st.req_left = st.req_left - 1
  elseif st.mall_wait and st.mall_wait[pair] then table.insert(st.mall_wait[pair], slot); return end
  local machine = (slot < 6 or slot < st.cfg.open_mall and st.plain) and "assembling-machine-1" or st.cfg.mall_machine or "assembling-machine-1"
  local p = B.mall_pair(site.x, site.y, c, machine, st.pole)
  local ents = half == 0 and p.a or p.b
  -- One arm brings all that a machine takes. For a platform tile that is forty pieces, four times as much as a plain arm carries while the tile is being made.
  if st.hand then ents[2].n = "fast-inserter" end
  if half == 0 then E.join(st, ents) end
  st.npairs = max(st.npairs or 0, pair + 1)
  -- the first pairs make everything else: their chests are never held back
  local vital = half == 0 and pair < 2 or nil
  if vital then st.vital_open = (st.vital_open or 0) + 1 end
  local u = E.add(st, {kind = "mall", ents = ents, craft = true, pair = pair + 1, slot = half + 1, frame = site.port, vital = vital})
  -- the second machine is of no use without the chests that come with the first
  st.half = st.half or {}
  if half == 0 then st.half[pair] = u.id elseif st.half[pair] then u.deps = u.deps or {}; u.deps[st.half[pair]] = true end
  return u
end
local function site_mall(st)
  local m = st.D.mall
  st.mall = {{x = m.x, y = m.y + 9}, {x = m.x, y = m.y}, {x = m.x, y = m.y + 18}}
  if m.ring then st.mall = {{x = m.x + floor(m.w / 2) - 9, y = m.y + floor(m.h / 2) - 9}} end   -- (whoever wants to stand near the mall counts from nine tiles beside its middle)
  if st.hand then
    -- by hand first: the roboport and its pole come with the robots
    st.ports[1] = {x = m.x + m.port[1], y = m.y + m.port[2], k = "p0"}
    for _, s in ipairs(st.mall) do s.port = "p0" end
    return
  end
  local port = {n = "roboport", x = m.x + 21, y = m.y + 13}
  local pole = {n = "big-electric-pole", x = m.x + 21, y = m.y + 16}
  local prev = E.cover(st, port.x, port.y, 48)
  local ents = {port, pole}
  E.join(st, ents, nil, true)
  local k = "p" .. #st.ports
  st.posts[k] = {}
  st.ports[#st.ports + 1] = {x = port.x, y = port.y, k = k}
  E.add(st, {kind = "port", key = k, ents = ents, frame = prev})
  for _, s in ipairs(st.mall) do s.port = k end
end

---------------------------------------------------------------- opening: plates before the first belt exists
-- Drill on the edge of a patch, furnace beside the patch, chest. Taken down once the belt lines run.
local function boot_cells(st, ore, n, steel)
  local list = {}
  local bx, by = st.mall[1].x + 9, st.mall[1].y + 9
  for x = floor(bx) - 130, floor(bx) + 130 do for y = floor(by) - 130, floor(by) + 130 do
    if T.ore(ore, x - 1, y - 1, 5, 5) >= 12 and T.any_ore(x - 1, y - 1, 5, 5) == T.ore(ore, x - 1, y - 1, 5, 5) then
      for q = 1, 4 do
        local dx, dy = ({0, 1, 0, -1})[q], ({-1, 0, 1, 0})[q]
        local cx, cy = x + 1.5, y + 1.5
        local fx, fy = cx + 3 * dx, cy + 3 * dy
        if T.any_ore(floor(fx) - 1, floor(fy) - 1, 3, 3) == 0 then
          list[#list + 1] = {v = abs(cx - bx) + abs(cy - by), cx = cx, cy = cy, dx = dx, dy = dy, q = q}
        end
      end
    end
  end end
  table.sort(list, function(a, b) if a.v ~= b.v then return a.v < b.v end return a.cx * 4096 + a.cy + a.q * 0.1 < b.cx * 4096 + b.cy + b.q * 0.1 end)
  local out = {}
  -- first on ground nobody has claimed; failing that on the ore of a later strip, since the cell is taken down before that one is built
  for _, pass in ipairs{"none", "late " .. ore} do for _, c in ipairs(list) do
    if #out >= n or pass ~= "none" and #out > 0 then break end
    local dir, back = (c.q - 1) * 4, ((c.q + 1) % 4) * 4
    local function at(name, f, s, d) return {n = name, x = c.cx + c.dx * f - c.dy * s, y = c.cy + c.dy * f + c.dx * s, d = d} end
    for _, s in ipairs{2, -2} do
      local e = {at("electric-mining-drill", 0, 0, dir), at("electric-furnace", 3, 0), at("inserter", 5, 0, back), at("passive-provider-chest", 6, 0), at("medium-electric-pole", 2, s)}
      if steel then
        e[4] = at("passive-provider-chest", 10, 0); e[6] = at("electric-furnace", 7, 0); e[7] = at("inserter", 9, 0, back); e[8] = at("medium-electric-pole", 9, s / 2)
      end
      local ok = E.free(st, e, pass)
      for _, x in ipairs(e) do for a = -1, 1 do for b = -1, 1 do if st.boot_taken[(floor(x.x) + a) * 4096 + floor(x.y) + b] then ok = false end end end end
      for _, x in ipairs(e) do local w = x.n:find("drill") and 3 or x.n:find("furnace") and 3 or 1; ok = ok and T.clear(floor(x.x - w / 2 + 0.01), floor(x.y - w / 2 + 0.01), w, w) end
      if ok then
        E.claim(st, e)
        out[#out + 1] = e
        break
      end
    end
  end end
  return out
end
-- Four drills round one chest: drill, furnace, inserter on each arm. It stands on ore that belt strips will take over later,
-- so it is always taken down again.
local function boot_cross(st, ore, n)
  local list, bx, by = {}, st.mall[1].x + 9, st.mall[1].y + 9
  local function usable(x, y)
    local o = st.occ[x * 4096 + y]
    return not o or o == "late " .. ore
  end
  for x = floor(bx) - 130, floor(bx) + 130 do for y = floor(by) - 130, floor(by) + 130 do
    if T.ore(ore, x - 7, y - 7, 15, 15) >= 80 and T.clear(x - 7, y - 7, 15, 15) then
      local arms = {}
      for q = 1, 4 do
        local dx, dy = ({0, 1, 0, -1})[q], ({-1, 0, 1, 0})[q]
        local cx, cy = x + 6 * dx, y + 6 * dy
        local m = T.ore(ore, cx - 2, cy - 2, 5, 5)
        if m >= 12 and T.any_ore(cx - 2, cy - 2, 5, 5) == m then arms[#arms + 1] = q end
      end
      if #arms >= 3 then
        -- slow robots take ages to clear a cell away: ground that no later mine needs is worth a longer trip
        local late = false
        if MRP.slow() > 1.5 then
          for _, q in ipairs(arms) do local cx, cy = x + 6 * ({0, 1, 0, -1})[q], y + 6 * ({-1, 0, 1, 0})[q]
            for a = cx - 1, cx + 1 do for b = cy - 1, cy + 1 do if st.occ[a * 4096 + b] then late = true end end end
          end
        end
        list[#list + 1] = {v = abs(x - bx) + abs(y - by) - 25 * #arms + (late and 60 or 0), x = x, y = y, arms = arms, late = late}
      end
    end
  end end
  table.sort(list, function(a, b) if a.v ~= b.v then return a.v < b.v end return a.x * 4096 + a.y < b.x * 4096 + b.y end)
  local out, taken = {}, st.boot_taken
  for _, c in ipairs(list) do
    if #out >= n then break end
    local ok = true
    for a = c.x - 7, c.x + 7 do for b = c.y - 7, c.y + 7 do if (max(abs(a - c.x), abs(b - c.y)) <= 2 or min(abs(a - c.x), abs(b - c.y)) <= 1) and (taken[a * 4096 + b] or not usable(a, b)) then ok = false end end end
    if ok then
      local e = {}
      for _, q in ipairs(c.arms) do
        local dx, dy = ({0, 1, 0, -1})[q], ({-1, 0, 1, 0})[q]
        local cx, cy = c.x + 0.5, c.y + 0.5
        e[#e + 1] = {{n = "electric-mining-drill", x = cx + 6 * dx, y = cy + 6 * dy, d = ((q + 1) % 4) * 4}, {n = "electric-furnace", x = cx + 3 * dx, y = cy + 3 * dy},
          {n = "inserter", x = cx + dx, y = cy + dy, d = (q - 1) * 4}}
      end
      local base = {{n = "passive-provider-chest", x = c.x + 0.5, y = c.y + 0.5}, {n = "medium-electric-pole", x = c.x + 2.5, y = c.y + 2.5}, {n = "medium-electric-pole", x = c.x - 1.5, y = c.y - 1.5}}
      for a = c.x - 7, c.x + 7 do for b = c.y - 7, c.y + 7 do if max(abs(a - c.x), abs(b - c.y)) <= 2 or min(abs(a - c.x), abs(b - c.y)) <= 1 then local k = a * 4096 + b; taken[k] = true; if not st.occ[k] then st.occ[k] = "boot" end end end end
      out[#out + 1] = {late = c.late, base = base, arms = e, item = ore == "iron-ore" and "iron-plate" or "copper-plate"}
    end
  end
  return out
end
-- A robot-fed cell is a source like any other: when the mall waits for its metal it is pulled forward, and its chest is never held back.
local function add_source(st, u, item)
  local chunk, gives = st.chunk, st.gives
  st.nchunk = (st.nchunk or 0) + 1; st.chunk, st.gives = st.nchunk, item
  for _, e in ipairs(u.ents) do if e.n == "passive-provider-chest" then u.vital = true end end
  if u.vital then st.vital_open = (st.vital_open or 0) + 1 end
  E.add(st, u)
  st.chunk, st.gives = chunk, gives
end
local function add_cross(st, c, i0, i1)
  if not c then return end
  local gone = {item = c.item}
  if i0 == 1 then
    c.key = E.cover(st, c.base[1].x, c.base[1].y, 23)
    E.join(st, c.base, true)
    for _, e in ipairs(c.base) do gone[#gone + 1] = e end
  end
  c.key = c.key or E.cover(st, c.base[1].x, c.base[1].y, 23)
  -- robots empty these chests by hand when the cell goes: never more than they can carry off in a few trips
  if MRP.slow() > 1 then c.base[1].bar = 1 + 3 * (1 + E.force().worker_robots_storage_bonus) end
  for i = i0, min(i1, #c.arms) do
    local ents = c.arms[i]
    for _, e in ipairs(ents) do gone[#gone + 1] = e end
    if i == 1 then local all = {}; for _, e in ipairs(c.base) do all[#all + 1] = e end; for _, e in ipairs(ents) do all[#all + 1] = e end; ents = all end
    add_source(st, {kind = "boot", ents = ents, frame = c.key}, c.item)
  end
  st.boots[#st.boots + 1] = gone
end
local function add_boot(st, e)
  local key = E.cover(st, e[4].x, e[4].y, 23)
  local gone = {item = "steel-plate"}
  for i = 1, #e do gone[i] = e[i]; if e[i].n == "passive-provider-chest" and MRP.slow() > 1 then e[i].bar = 1 + 3 * (1 + E.force().worker_robots_storage_bonus) end end
  E.join(st, e, true)
  add_source(st, {kind = "boot", ents = e, frame = key}, "steel-plate")
  st.boots[#st.boots + 1] = gone
end

---------------------------------------------------------------- releasing the design
local function trunk(st, L)
  local line = st.D.lines[L.key]
  if line and line.drawn and not line.trunk_drawn then
    line.trunk_drawn = true
    E.emit(st, L.key .. "-belt", line.trunk, {nowire = true, size = 40})
    if line.lead then E.emit(st, L.key .. "-belt", line.lead, {nowire = true}) end
  end
end
local function lane_to(st, l, v)
  l.used = true
  l.id = l.id or l.item .. "@" .. l.k .. "," .. l.v0
  st.lane_now = l.id
  if l.stack and not l.stacked then l.stacked = true; E.emit(st, "lane", l.stack, {nowire = true}) end
  for _, L in ipairs(l.lines or {}) do trunk(st, L) end
  local b, ents = st.D.bus, {}
  local u = 3 * l.k + 1
  for q = l.drawn or l.v0, v do
    if q == l.last_branch and q == l.last and q == l.v1 then
      -- Turn within the two already reserved tiles. Neither tile extends the bus.
      local sd = l.cuts[q]
      ents[#ents + 1] = b.F:ent("transport-belt", u, q, sd == 1 and 4 or 12)
      ents[#ents + 1] = b.F:ent("transport-belt", u + sd, q, 8)
    elseif l.cuts[q] then
      local sd = l.cuts[q]
      ents[#ents + 1] = b.F:ent("splitter", sd == 1 and u or u - 1, q, 8, 2, 1)
      -- rockets take their fuel first: what lies at the end of this lane only burns the rest, and would take half of it
      if l.item == "solid-fuel" then
        local cx, cy = b.F:at(sd == 1 and u + 1 or u, q + 0.5); local bx, by = b.F:at(u + sd + 0.5, q + 0.5); local hx, hy = b.F:at(sd == 1 and u + 1 or u, q + 1.5)
        ents[#ents].prio = -(hy - cy) * (bx - cx) + (hx - cx) * (by - cy) > 0 and "right" or "left"
      end
    else ents[#ents + 1] = b.F:ent("transport-belt", u, q, 8) end
  end
  l.drawn = max(l.drawn or l.v0, v + 1)
  if #ents > 0 then E.emit(st, "lane", ents, {nowire = true, tag = l.item}) end
  st.lane_now = nil
end
-- New chests need advanced circuits, and those need plastic. The kit's few chests are kept for the taps on that road.
local VITAL = {["iron-plate"] = true, ["copper-plate"] = true, ["steel-plate"] = true, ["stone-brick"] = true, ["plastic-bar"] = true,
  ["electronic-circuit"] = true, ["advanced-circuit"] = true}
-- What an engineer builds with lies in chests, and one plain arm fills them with fifty plates a minute, a sixth of what the first line makes. So a few more
-- arms, each with a chest, stand along the last stretch of the belt.
-- Coal too: a hundred furnaces burn two pieces a second, and none of them has a coal belt.
local COUNTER = {["iron-plate"] = 5, ["copper-plate"] = 2, ["steel-plate"] = 2, coal = 3, ["engine-unit"] = 1}
-- `most`: so many of them that hold nothing until ahead.lua opens them.
local function counter(st, run, item, most)
  if not T.ready() then T.survey(E.surface()) end
  local list, last, pole = {}, nil, st.pole or "medium-electric-pole"
  -- (plates the loop brings are not carried: one chest will do. Six of them once swallowed 2,700 plates of iron while the loop had none)
  local top = most or st.D.mall and st.D.mall.ring and item:find("%-plate$") and 1 or COUNTER[item]
  for i = 1, min(#run, 60) do
    local e = run[i]
    if e.n == "transport-belt" then for side = -1, 1, 2 do if #list < top then
      local px, py = (e.d == 0 or e.d == 8) and side or 0, (e.d == 4 or e.d == 12) and side or 0
      local two = {{n = "inserter", x = e.x + px, y = e.y + py, d = px == 1 and 12 or px == -1 and 4 or py == 1 and 0 or 8}, {n = "passive-provider-chest", x = e.x + 2 * px, y = e.y + 2 * py, bar = most and 1 or item == "coal" and 10 or (item == "steel-plate" or item == "engine-unit") and 2 or 3}}
      local ok = E.free(st, two)
      for _, q in ipairs(two) do ok = ok and T.clear(floor(q.x), floor(q.y), 1, 1) end
      if ok then
        E.claim(st, two)
        local new
        if not last or max(abs(last.x - two[1].x), abs(last.y - two[1].y)) > 2.6 then new = E.spot(st, two[1].x, two[1].y, pole, 2); ok = new ~= nil end
        if ok then
          if new then last = new; E.claim(st, {new}); two[3] = new end
          list[#list + 1] = two
        else for _, q in ipairs(two) do st.occ[floor(q.x) * 4096 + floor(q.y)] = nil end end   -- (no room for a pole: an arm without power is no use)
      end
    end end end
  end
  for _, e in ipairs(list) do E.emit(st, "tap", e, {tag = item}) end
end
local function add_tap(st, item)
  local t = st.D.taps[item]
  if not t or t.drawn then return end
  t.drawn = true
  if not t.smelter then lane_to(st, t.lane, t.v) end
  E.cover(st, t.ents[4].x, t.ents[4].y, 23)
  if t.run then E.emit(st, "feed-belt", t.run, {nowire = true, size = 40}) end
  -- the first hours wait for science: slow inserters leave it most of the gears and circuits that pass
  if st.hand and (item == "iron-gear-wheel" or item == "electronic-circuit") then for _, e in ipairs(t.ents) do if e.n == "fast-inserter" then e.n = "inserter" end end end
  E.emit(st, "tap", t.ents, {tag = item, vital = VITAL[item]})
  -- (plates that found no way to a dock by belt are carried there, all to one chest)
  if t.gate and st.ring then on_ring(st, t.gate) elseif t.smelter and st.ring and st.D.mall then ring(st, item) end
  if st.hand and COUNTER[item] then
    local run = t.run
    -- (coal has a lane on the bus: the arms stand along the last stretch of the belt from the mine)
    if not run then
      run = {}
      local L = st.D.lines[item .. "1"]
      for _, e in ipairs(L and L.trunk or {}) do run[#run + 1] = e end
      local x, y = t.ents[4].x, t.ents[4].y
      table.sort(run, function(a, b) local p, q = abs(a.x - x) + abs(a.y - y), abs(b.x - x) + abs(b.y - y); if p ~= q then return p < q end return a.x * 4096 + a.y < b.x * 4096 + b.y end)
    end
    counter(st, run, item)
  end
end
-- Row: belts and branches with the first call, machines pattern by pattern.
local open_fluid
-- `slots`: the colours a row of labs opens with; without it, or for any other row, everything at once.
local function lab_belts(st, p, slots)
  p.open = p.open or {}
  local new, laid = {}, {}
  for s in pairs(p.open) do laid[s] = true end
  for _, s in ipairs(slots) do if p.arms[s] and not p.open[s] then
    p.open[s] = true; new[s] = p.spec.belts[s]
    for _, c in ipairs(p.cuts) do if c[1].item == p.spec.belts[s] then lane_to(st, c[1], c[2]) end end
    E.emit(st, "lab-belt", p.arms[s], {nowire = true, size = 40})
  end end
  if next(new) and p.drawn > 0 then E.emit(st, "lab-belt", B.row_belts(p.F, {belts = new}, 0, p.drawn - 1, p.row.joint, laid), {nowire = true, size = 60}) end
end
local function row_base(st, p, slots)
  if slots and p.arms then p.drawn = p.drawn or 0; lab_belts(st, p, slots); return end
  if p.drawn then return end
  if p.spec.fluid then open_fluid(st, p.spec.fluid, p) end
  p.drawn = 0
  for _, c in ipairs(p.cuts) do lane_to(st, c[1], c[2]) end
  if p.feed and p.feed.runs then
    lane_to(st, p.feed.cut[1], p.feed.cut[2])
    E.emit(st, p.key .. "-belt", p.feed.runs, {nowire = true, size = 40})
    p.feed.runs = nil
  end
  E.emit(st, p.key .. "-belt", p.runs, {nowire = true, size = 40})
  if p.spec.fluid then E.emit(st, p.key .. "-belt", B.fluid_belts(p.F, p.spec, p.cells, p.row.joint), {nowire = true, size = 60}) end
end
-- Until research lets inserters carry more, a plain one hands over 0.8 pieces a second: a circuit takes three cables, a gear two plates, and
-- such a row gives a third of what it is drawn for. Fast ones go in there as soon as they are known.
local QUICK = {circuit = true, gear = true, belt = true, inserter = true, rail = true, processing = true, tile = true}
local function lab_open(p) local b = {}; for s in pairs(p.open) do b[s] = p.spec.belts[s] end return b end
local function row_unit(st, p)
  local outer, giver = st.chunk, st.gives
  st.nchunk = (st.nchunk or 0) + 1; st.chunk, st.gives = st.nchunk, p.spec.product or p.spec.chest or p.spec.kit and "pipe" or "lab"
  local last = min(p.cells, p.drawn + #p.spec.pattern) - 1
  if p.spec.tail and last == p.cells - 2 then last = p.cells - 1 end
  if not p.spec.fluid then E.emit(st, p.key .. "-belt", B.row_belts(p.F, p.open and {belts = lab_open(p)} or p.spec, p.drawn, last, p.row.joint, nil, p.feed), {nowire = true, size = 60}) end
  local ents = p.spec.fluid and B.fluid_cells(p.F, p.spec, p.drawn, last, st.cfg.machine, p.row.joint) or B.row_cells(p.F, p.spec, p.seq, p.drawn, last, st.cfg.machine, p.row.joint)
  -- (three chests of three hundred belts are plenty: filling bigger ones takes the gears green science lives on)
  if st.hand and (p.key == "belt" or p.spec.key == "tile") then for _, e in ipairs(ents) do if e.part then e.bar = p.key == "belt" and 4 or 3 end end end
  if st.hand and QUICK[p.spec.key] then for _, e in ipairs(ents) do if e.n == "inserter" then e.n = "fast-inserter" end end end
  -- The second assembler can be ordered later than the first.
  if p.spec.group == 2 then
    if p.drawn % 2 == 0 then p.shared_pole = ents[#ents]
    else
      for _, e in ipairs(ents) do e.dep = p.shared_pole end
      p.shared_pole = nil
    end
  end
  E.emit(st, p.key, ents, {size = 80})
  p.drawn = last + 1
  st.chunk, st.gives = outer, giver
end

-- Strip modules nearest the exit first; smelter rows from the ore end.
local function add_line(st, key, drills, furnaces)
  local L = st.D.lines[key]
  if not L then return end
  if not L.drawn then
    L.drawn = {mod = #L.strip.run, chunk = 0, chunk2 = 0, drills = 0}
    for _, r in ipairs(L.runs) do E.emit(st, key .. "-belt", r, {nowire = true, size = 40}) end
    if st.hand and L.item == "steel-plate" then for _, e in ipairs(L.head or {}) do if e.n == "splitter" then st.steel_fork = e; st.steel_side = L.smelt.through and "left" or "right" end end end
    -- The loop of the mall has first pick of the iron (its belt is full and stands still most of the time, and then all goes on to the bus). With half of it the
    -- machines that make gears for the mall stood still two thirds of the time.
    if st.D.mall and st.D.mall.ring and L.item == "iron-plate" then for _, e in ipairs(L.head or {}) do if e.n == "splitter" then e.prio = "right" end end end
    if L.head then E.emit(st, key .. "-belt", L.head, {nowire = true, size = 40}) end
  end
  local d, s = L.drawn, L.strip
  local function mine()
    local r, below = s.run[d.mod], s.run[d.mod + 1]
    -- belts have no gap: a skipped module still carries the belt
    if below then for m = r.m + 1, below.m - 1 do E.emit(st, key .. "-mine", B.strip_module(s.F, m, {})) end end
    E.emit(st, key .. "-mine", B.strip_module(s.F, r.m, r.keep))
    d.drills = d.drills + r.n; d.mod = d.mod - 1
  end
  local outer, giver = st.chunk, st.gives
  st.gives = L.item
  local steel = L.smelt and L.smelt.steel
  local most = L.smelt and (steel and L.smelt.rows or L.smelt.rows / 2) or 0
  -- a few hundredths over a chunk are rounding, not demand: early on four furnaces more can lock up the start
  if st.hand then furnaces = 2 * furnaces end   -- drawn for steel and electric furnaces; the first ones are of stone and half as quick
  local goal = furnaces > 0 and min(max(1, ceil(furnaces / 4 - 0.15)), most) or 0
  while d.chunk < goal do
    -- a chunk is four furnaces with the drills that feed them: it can be paid for on its own
    st.nchunk = (st.nchunk or 0) + 1; st.chunk = st.nchunk
    while d.mod >= 1 and d.drills < drills and d.drills < ceil((d.chunk + 1) * (steel and 1.25 or 2.5) / (0.5 * (1 + E.force().mining_drill_productivity_bonus)) * (L.item == "stone-brick" and 1 or 1) - 0.01) do mine() end
    if steel then E.emit(st, key .. "-smelt", B.steel_chunk(L.smelt.F, d.chunk, L.coal, L.smelt.through), {size = 60})
    else
      E.emit(st, key .. "-belt", B.smelter_pair(L.smelt.F, d.chunk, L.smelt.through), {nowire = true})
      E.emit(st, key .. "-smelt", B.smelter_chunk(L.smelt.F, d.chunk), {size = 40})
    end
    d.chunk = d.chunk + 1
  end
  while d.mod >= 1 and d.drills < drills do mine() end
  st.chunk, st.gives = outer, giver
end
-- Coal for the stone furnaces of a new game. The belt to the first boilers is full from the first hour on: they burn a fraction of what the drills dig. A splitter
-- on it, which serves the boilers first, starts a belt that runs to one smelter after the other, in the order they are built. Carried by hand it took a
-- quarter of the engineer's day, and most furnaces stood cold in front of a full ore belt all the same.
-- Every smelter gets its coal from the nearest belt that carries any: the one to the boilers, right at the mine if need be, or one to a smelter that has
-- some already. (It used to be one long chain from the boilers' end of that belt, each smelter from the last: on the map this was drawn on the coal
-- went once round the whole base to furnaces eighty tiles below the mine, and took a third of all the belts of the first factory.)
local function forks(st, gx, gy)
  local list = {}
  local function is_free(x, y) return not st.occ[x * 4096 + y] and T.clear(x, y, 1, 1) end
  for _, run in ipairs(st.fire.runs) do
    local t = run.ents
    for i = 2, #t - 1 do
      local e = t[i]
      if e.n == "transport-belt" and t[i - 1].n == e.n and t[i + 1].n == e.n and t[i - 1].d == e.d and t[i + 1].d == e.d then
        local h = floor(e.d / 4) + 1
        local dx, dy = R.DX[h], R.DY[h]
        for side = -1, 1, 2 do
          local x, y = floor(e.x) - dy * side, floor(e.y) + dx * side
          if is_free(x, y) and is_free(x + dx, y + dy) then
            list[#list + 1] = {v = abs(x + dx - gx) + abs(y + dy - gy) + 4, run = run, i = i, side = side, x = x + dx, y = y + dy, d = h, dx = dx, dy = dy}
          end
        end
      end
    end
  end
  -- (where a belt ends at a smelter it can simply go on)
  for _, q in ipairs(st.fire.ends) do list[#list + 1] = {v = abs(q.x - gx) + abs(q.y - gy), tail = q, x = q.x, y = q.y, d = q.d} end
  table.sort(list, function(a, b) if a.v ~= b.v then return a.v < b.v end return a.x * 4096 + a.y < b.x * 4096 + b.y end)
  return list
end
-- A splitter in the place of one belt of a run. The belt goes on first where it leads to the boilers; between smelters both ways get the same.
local function split(st, q)
  local t = q.run.ents
  local e = t[q.i]
  local new = {n = "splitter", x = e.x - q.dy * q.side / 2, y = e.y + q.dx * q.side / 2, d = e.d, prio = q.run.boilers and (q.side == 1 and "left" or "right") or nil}
  t[q.i] = new
  -- (that belt may be in line already: nothing of it stands yet)
  for _, u in ipairs(st.units) do if u.kind == "steam-belt" or u.kind == "fire-belt" or u.kind:match("^coal%d.*%-belt$") then for k, w in pairs(u.ents) do if w == e then
    u.ents[k] = new
    u.bom["transport-belt"] = u.bom["transport-belt"] - 1; u.bom.splitter = (u.bom.splitter or 0) + 1
    u.k = nil; E.reorder(st)
    if u.bom["transport-belt"] == 0 then u.bom["transport-belt"] = nil end
  end end end end
  E.claim(st, {new})
end
local function fork(st)
  local d = st.D
  local s = d.steam[1]
  st.fire = st.fire or {chain = {}}
  if not (s and s.run) then return end
  if not T.ready() then T.survey(E.surface()) end
  st.fire.runs, st.fire.ends = {{ents = s.run, boilers = true}}, {}
end
local function fires(st, far)
  local d, f = st.D, st.fire
  if not f or not f.runs then return end
  f.on, f.far = true, far or f.far
  -- The line that brings coal to the bus will do as well, from the day it is drawn, and what found no way before tries again. (Where the boilers stand beside the mine the belt to them is seven tiles long and
  -- has one place for a branch, walled in: on that map not one of eight smelters ever got coal but by hand. Three quarters of them were cold at half a million ticks, with everything waiting for steel.)
  f.seen = f.seen or {}
  for key, L in pairs(d.lines) do if L.item == "coal" and L.drawn and not L.smelt and not f.seen[key] and st.cfg.fires_bus ~= false then
    f.seen[key] = true
    for _, r in ipairs(L.runs or {}) do f.runs[#f.runs + 1] = {ents = r} end
    if L.trunk and #L.trunk > 2 then f.runs[#f.runs + 1] = {ents = L.trunk} end
    for _, M in pairs(d.lines) do if M.coal and M.lit == false then M.lit = nil end end
  end end
  while true do
    -- the smelter that is nearest to any coal comes next
    local best, bk, from
    for key, L in pairs(d.lines) do if L.coal and L.drawn and L.lit == nil then
      local x, y = L.smelt.F:tile(-1, -4)
      local l = forks(st, x, y)
      if l[1] and (not from or l[1].v < from[1].v or l[1].v == from[1].v and key < bk) then best, bk, from = L, key, l end
    end end
    if not best or from[1].v > (f.far or 1e9) then break end   -- (the far ones can wait until science runs: a few walks with coal cost less than their belts)
    -- (the way out stays shut until the way in is drawn, or that one would run right across it)
    local function open(r) for _, w in ipairs(best.ways) do if w[2] == r and st.occ[w[1]] == "way fire" then st.occ[w[1]] = nil end end end
    open(-4)
    local F, n0 = best.smelt.F, #st.units
    local x, y = F:tile(-1, -4)
    local red, hops = R.FAST_COST, st.cfg.red_hops
    R.FAST_COST, st.cfg.red_hops = nil, nil   -- (red undergrounds are far away: the labs would be fed by hand for the sake of one)
    -- Places to start from, well apart. The nearest as the crow flies may have a whole ore field in between: each is tried, and the one with the shortest way
    -- wins. (A trial leaves nothing behind but the marks of its dives, and those are taken back.)
    local tried, run, src, least, marks = {}, nil, nil, nil, nil
    local side = floor(F:dir(4) / 4) + 1
    for _, q in ipairs(from) do
      local apart = least == nil or q.v < least
      for _, p in ipairs(tried) do apart = apart and abs(p.x - q.x) + abs(p.y - q.y) > 14 end
      if apart then
        tried[#tried + 1] = q
        local k, was, log = q.x * 4096 + q.y, st.occ[q.x * 4096 + q.y], st.journal
        -- (the other half of the splitter it starts from: one branch once ran right over its own)
        local half = not q.tail and (q.x - q.dx) * 4096 + q.y - q.dy
        if q.tail then st.occ[k] = nil else st.occ[half] = "fork" end
        st.journal = {}
        local e = R.belt(st, q.x, q.y, q.d, x, y, side)
        local reservation = st.journal
        for w = #st.journal, 1, -1 do local m = st.journal[w]; st[m[1]][m[2]] = m[3] end
        st.journal, st.occ[k] = log, was
        if half then st.occ[half] = nil end
        if e then
          local len = 0
          for w = 2, #e do len = len + abs(e[w].x - e[w - 1].x) + abs(e[w].y - e[w - 1].y) end
          if not least or len < least then least, src, run, marks = len, q, e, reservation end
        end
      end
      if #tried >= 9 then break end
    end
    if src then
      if src.tail then st.occ[src.x * 4096 + src.y] = nil else st.occ[(src.x - src.dx) * 4096 + src.y - src.dy] = "fork" end
      for _, m in ipairs(marks) do
        if st.journal then st.journal[#st.journal + 1] = m end
        st[m[1]][m[2]] = true
      end
      st.tag = "run " .. bk .. " coal"
      E.claim(st, run)
    end
    R.FAST_COST, st.cfg.red_hops = red, hops
    open(-2)
    if run then
      if src.tail then for i, q in ipairs(f.ends) do if q == src.tail then table.remove(f.ends, i); break end end else split(st, src) end
      E.emit(st, "fire-belt", run, {nowire = true, size = 40}); E.emit(st, "fire-belt", B.fire_head(F), {nowire = true})
      -- (goal first is how a run is drawn; coal flows the other way)
      f.runs[#f.runs + 1] = {ents = run}
      local ex, ey = F:tile(-1, -2)
      f.ends[#f.ends + 1] = {x = ex, y = ey, d = floor(F:dir(12) / 4) + 1}
      st.occ[ex * 4096 + ey] = "way fire"
      f.chain[#f.chain + 1] = {key = bk, from = n0 + 1, to = #st.units}
      best.lit = true
    else best.lit = false end
    E.log{event = "fires", what = bk, belts = run and #run, from = src and (src.tail and "end" or src.run.boilers and "boilers" or "smelter")}
  end
end
-- A further strip of ore joins the belt of an old one: its way there first, then the drills from the exit back.
local function open_strip(st, L, key, new, run)
  L.strips[#L.strips + 1] = new
  E.emit(st, key .. "-belt", run, {nowire = true, size = 40})
  for i = #new.run, 1, -1 do
    local r, below = new.run[i], new.run[i + 1]
    if below then for m = r.m + 1, below.m - 1 do E.emit(st, key .. "-mine", B.strip_module(new.F, m, {})) end end
    E.emit(st, key .. "-mine", B.strip_module(new.F, r.m, r.keep))
  end
end
-- Opens the coal of a steam block, from the exit back, until `want` drills are ordered.
local function dig(st, s, want)
  while s.drills < want and s.mod >= 1 do
    local r, below = s.strip.run[s.mod], s.strip.run[s.mod + 1]
    if below then for m = r.m + 1, below.m - 1 do E.emit(st, "steam-mine", B.strip_module(s.strip.F, m, {})) end end
    E.emit(st, "steam-mine", B.strip_module(s.strip.F, r.m, r.keep))
    s.drills = s.drills + r.n; s.mod = s.mod - 1
  end
end
-- `more`: the power is wanted now. A block has ground for five modules, but many a strip of coal feeds only two or three of them: two maps out of five had
-- 14 or 15 modules of 25 and then held back every new machine for a hundred thousand ticks and more, until solar fields stood. So such a block gets a second strip, once,
-- the one with the most ground left first.
local add_steam
function add_steam(st, more)
  for _, s in ipairs(st.D.steam) do
    if not s.drawn then
      s.drawn, s.mod, s.drills = 0, #s.strip.run, 0
      E.emit(st, "steam-belt", s.run, {nowire = true, size = 40})
      -- (and chests along it for what the engineer still has to carry)
      if st.hand and not st.scuttle then
        st.scuttle = true
        local run, x, y = {}, st.mall[1].x + 9, st.mall[1].y + 9
        for i, e in ipairs(s.run) do run[i] = e end
        table.sort(run, function(a, b) local p, q = abs(a.x - x) + abs(a.y - y), abs(b.x - x) + abs(b.y - y); if p ~= q then return p < q end return a.x * 4096 + a.y < b.x * 4096 + b.y end)
        counter(st, run, "coal")
      end
      E.emit(st, "water", s.water, {nowire = true, size = 20})
      E.emit(st, "steam-belt", B.steam_head(s.F))
    end
    local want = ceil((s.drawn + 1) * 4 * 0.45 / (0.5 * (1 + E.force().mining_drill_productivity_bonus)))
    -- A short strip feeds fewer boilers than the block has room for. More of them run on what lies on the belt, until the load grows: then the plant
    -- loses a third of its power at once.
    if s.drawn > 0 and s.drawn < s.modules then
      local most = s.drills
      for i = 1, s.mod do most = most + s.strip.run[i].n end
      if most < 0.85 * want then s.modules = s.drawn end
    end
    if s.drawn < s.modules then
      dig(st, s, want)
      E.emit(st, "steam", B.steam_module(s.F, s.drawn), {size = 60})
      s.drawn = s.drawn + 1
      st.steam_planned = (st.steam_planned or 0) + 1
      return true
    end
  end
  while more do
    local best
    for _, s in ipairs(st.D.steam) do if not s.filled and s.drawn and s.modules < st.cfg.steam_modules and (not best or s.modules < best.modules) then best = s end end
    if not best then return end
    local s = best
    s.filled, s.strips = true, s.strips or {s.strip}
    dig(st, s, 1e9)   -- the new strip joins at the far end of the old one
    local lack = ceil(st.cfg.steam_modules * 4 * 0.45 / (0.5 * (1 + E.force().mining_drill_productivity_bonus))) - s.drills
    local new, run
    if lack > 0 then new, run = D.refill(st, s, max(6, lack), "steam") end
    E.log{event = "steam_strip", modules = s.modules, drills = s.drills, got = new and new.count, belts = new and #run, why = not new and run or nil}
    if new or lack <= 0 then
      if new then open_strip(st, s, "steam", new, run); s.drills = s.drills + new.count end
      s.modules = st.cfg.steam_modules
      return add_steam(st)
    end
  end
end
-- Boilers are ordered with the machines that need them.
local function power_up(st)
  while (st.plan_mw or 0) > ((st.hand and st.base_mw or 10) + 7.2 * (st.steam_planned or 0) + (st.solar_planned or 0)) * st.cfg.power_margin do if not add_steam(st) then return end end
end

---------------------------------------------------------------- demand
-- Ask a lane for `q` more items a second. Whatever feeds it is opened first, back to the drills, then its own machines.
local require_
local function oil_base(st, o)
  if o.drawn then return end
  o.drawn = {ref = 0, pl = 0, jk = 0}
  for _, c in ipairs(o.cuts) do if c[1].item ~= "sulfur" then lane_to(st, c[1], c[2]) end end
  local pre = o.pre
  E.emit(st, pre .. "oil-belt", o.runs.coal, {nowire = true}); E.emit(st, pre .. "oil-belt", o.o.coal, {nowire = true})
  E.emit(st, pre .. "oil-belt", o.runs.plastic, {nowire = true}); E.emit(st, pre .. "oil-belt", o.o.plastic_belt, {nowire = true})
  E.emit(st, pre .. "oil", o.o.pipes, {nowire = true, size = 80}); E.emit(st, pre .. "oil", o.o.poles, {size = 20})
  E.emit(st, pre .. "crude", o.crude, {nowire = true, size = 20})
end
local function add_jack(st, o, j)
  if #j.pipes > 0 then E.emit(st, o.pre .. "crude", j.pipes, {nowire = true, size = 20}) end
  local e = {j.jack}
  E.claim(st, e)
  local pole = E.spot(st, j.jack.x + 2.5, j.jack.y, "medium-electric-pole", 3)
  if pole then e[2] = pole end
  E.emit(st, o.pre .. "jack", e)
end
local function oil_gas(st, o, gas)
  local d = o.drawn
  o.gas = (o.gas or 0) + gas
  while d.ref < #o.o.refineries and d.ref * 9 < o.gas - 0.01 do
    d.ref = d.ref + 1
    local want = d.ref * 20
    while d.jk < #o.jacks and (o.crude_rate or 0) < want do
      d.jk = d.jk + 1
      local j = o.jacks[d.jk]
      o.crude_rate = (o.crude_rate or 0) + (j.yield or 10)
      add_jack(st, o, j)
    end
    E.emit(st, o.pre .. "refinery", o.o.refineries[d.ref], {nowire = true})
  end
end
function require_(st, l, q)
  l.asked = (l.asked or 0) + q
  local f = min(1, l.asked / l.load)
  if l.lines then
    -- raw lane: fill the first supply line, then the next
    local share = f * (l.whole or #l.lines)
    for i, L in ipairs(l.lines) do
      local s = min(1, share - i + 1)
      if s > 0 then add_line(st, L.key, ceil(L.n * s - 0.01), ceil((L.rows or 0) * (L.pair and 4 or 2) * s - 0.01)); if l.used then trunk(st, L) end end
    end
  elseif l.item == "sulfur" then
    local o = l.oils[1]
    oil_base(st, o)
    if not o.sulfur_drawn then
      o.sulfur_drawn = true
      oil_gas(st, o, l.load * 15)
      for _, c in ipairs(o.cuts) do if c[1] == l then lane_to(st, c[1], c[2]) end end
      E.emit(st, o.pre .. "sulfur", o.water, {nowire = true, size = 20})
      E.emit(st, o.pre .. "sulfur", o.runs.sulfur, {nowire = true}); E.emit(st, o.pre .. "sulfur", o.o.sulfur, {nowire = true, size = 80})
    end
  elseif l.oils then
    for _, o in ipairs(l.oils) do
      while (l.open or 0) < l.asked - 0.01 and (not o.drawn or o.drawn.pl < #o.o.plastic) do
        if not o.drawn then require_(st, o.row.inp.coal, 0.01) end
        oil_base(st, o)
        require_(st, o.row.inp.coal, 2 * o.row.coal)
        oil_gas(st, o, 20)
        o.drawn.pl = o.drawn.pl + 1
        -- (a plant makes two bars a second, and a plain arm takes away less than one)
        if st.hand then for _, e in ipairs(o.o.plastic[o.drawn.pl]) do if e.n == "inserter" then e.n = "fast-inserter" end end end
        E.emit(st, o.pre .. "plastic", o.o.plastic[o.drawn.pl], {nowire = true})
        l.open = (l.open or 0) + 2
      end
    end
  else
    for _, p in ipairs(l.rows or {}) do
      while (l.open or 0) < l.asked - 0.001 and (p.drawn or 0) < p.cells do
        for slot, need in pairs(p.row.need) do require_(st, p.row.inp[slot], need) end
        row_base(st, p)
        row_unit(st, p)
        l.open = (l.open or 0) + p.row.rate
      end
    end
  end
  power_up(st)
end
-- Acid and lubricant: the block that makes them, everything it draws on, and the pipe to the rows.
function open_fluid(st, name, p)
  local d = st.D
  if name == "water" then E.emit(st, p.key .. "-pipe", p.water, {nowire = true, size = 20}); return end
  local a, f, pre = d.acid, d.fuel, d.pre
  if name == "sulfuric-acid" and not a.drawn then
    a.drawn = true
    -- Keep the tap locations after the one-shot pipe order is consumed.
    a.pipes = d.nets[name]
    for _, l in pairs(a.row.inp) do require_(st, l, l.zones.acid) end
    for _, c in ipairs(a.cuts) do lane_to(st, c[1], c[2]) end
    E.emit(st, pre .. "acid-belt", a.runs, {nowire = true}); E.emit(st, pre .. "acid-belt", a.o.belts, {nowire = true})
    E.emit(st, pre .. "acid", a.water, {nowire = true, size = 20}); E.emit(st, pre .. "acid", a.o.plant)
  elseif name ~= "sulfuric-acid" and not f.drawn then
    f.drawn = true
    local l = f.row.out
    E.emit(st, pre .. "fuel-belt", f.runs, {nowire = true}); E.emit(st, pre .. "fuel-belt", f.o.belt, {nowire = true})
    lane_to(st, l, l.last)
    E.emit(st, pre .. "crude", f.crude, {nowire = true, size = 20})
    for _, j in ipairs(f.jacks) do add_jack(st, f, j) end
    E.emit(st, pre .. "fuel", f.water, {nowire = true, size = 20})
    E.emit(st, pre .. "fuel", f.o.pipes, {nowire = true, size = 60}); E.emit(st, pre .. "fuel", f.o.machines, {size = 40})
    local s = d.burn
    if s then
    E.emit(st, "steam-belt", s.run, {nowire = true, size = 40})
    E.emit(st, "water", s.water, {nowire = true, size = 20})
    E.emit(st, "steam-belt", B.steam_head(s.F))
    -- a bonus: nobody may count on it. (In a new game what rockets leave of the solid fuel runs two modules; the others come when there is time. Five of them at once
    -- took nearly all the steam engines the first silo was built with.)
    local now_ = st.stage
    for m = 0, s.modules - 1 do
      if st.hand and m >= 2 then st.stage = E.LATER + (st.last or #st.cfg.order) end
      E.emit(st, "burn", B.steam_module(s.F, m), {size = 60})
    end
    st.stage = now_
    end
  end
  -- once only: a pipe ordered twice stands, but joins nothing
  if d.nets[name] then E.emit(st, pre .. "pipe", d.nets[name], {nowire = true, size = 30}); d.nets[name] = false end
  -- Emit the lubricant pipe alongside c-fuel so the lubricant-barrel tap (`d.wet.oil`) has lubricant before Vulcanus kit packing,
  -- even when `c-motor` is deferred behind Utility Science because the workshop makes engines.
  if name == "light-oil" and d.nets.lubricant then E.emit(st, pre .. "pipe", d.nets.lubricant, {nowire = true, size = 30}); d.nets.lubricant = false end
end
-- The second bus, opened from its last products back to the drills. Everything it hands to the first one runs by belt.
local function open_campus(st)
  local first, d = st.D, st.D2
  st.campus_t = game.tick
  st.D, st.designs, st.slots = d, {first, d}, d.ports
  local lab = first.lab
  -- An engineer takes one thing after the other: steel, of which everything after it is made; what a silo is built from; the silo with the areas that feed it
  -- two parts in five, and before it military science for the guns of the freighter; the platform's cargo; then the rest of those areas and the other taps. Utility science, which no journey needs, comes last.
  local function step(later)
    if not st.hand then return end
    st.last = (st.last or #st.cfg.order) + 1
    st.stage = (later and 2 * E.LATER or 0) + st.last
  end
  local tapped = {}
  local function tap(item)
    local t = d.taps[item]
    if t and not tapped[item] then tapped[item] = true; require_(st, t.lane, item == "flying-robot-frame" and st.hand and 0.1 or st.cfg.campus_mall[item] or 0.1); add_tap(st, item) end
  end
  local items = {}
  for item in pairs(d.taps) do items[#items + 1] = item end
  table.sort(items)
  local own = {require = require_, lane_to = lane_to, row_base = row_base, row_unit = row_unit}
  local built = {}
  local function export(x)
    if built[x.item] then return end
    built[x.item] = true
    step(x.item ~= "military-science-pack")   -- (no ship flies before its guns are good enough, and those take military packs)
    for _, p in ipairs(d.rows) do if p.spec.product == x.item then
      -- (bricks before all the rest: their furnaces come last of everything otherwise, and four areas for military science stood finished and full for a hundred thousand ticks
      -- without a single wall. The engineer waits for their packs before leaving)
      local slots = {}
      for slot in pairs(p.row.inp) do slots[#slots + 1] = slot end
      table.sort(slots, function(q, r) local c, d = p.row.inp[q].item == "stone-brick", p.row.inp[r].item == "stone-brick"; if c ~= d then return c end return q < r end)
      for _, slot in ipairs(slots) do require_(st, p.row.inp[slot], p.row.need[slot] * p.row.take) end
      row_base(st, p)
      while p.drawn < p.cells do row_unit(st, p) end
      E.emit(st, p.key .. "-belt", x.run, {nowire = true, size = 40})
      E.emit(st, p.key .. "-belt", B.lab_feed(lab.F, lab.cells, x.k), {nowire = true, size = 40})
      if x.arm then E.emit(st, p.key .. "-belt", x.arm, {nowire = true, size = 40}); E.emit(st, p.key .. "-belt", B.lab_feed(first.labs[2].F, first.labs[2].cells, x.k), {nowire = true, size = 40}) end
      power_up(st)
    end end
  end
  if st.hand then
    step(); tap("steel-plate"); power_up(st)
    -- (the workshop makes enough engines for a silo and fifty robots: the line for them, and the one for frames, can come after it)
    local shop = st.shop and st.shop.x
    step(); tap("processing-unit"); if not shop then tap("electric-engine-unit") end; power_up(st)
    for _, l in ipairs(first.labs) do E.emit(st, "lab-chain", B.lab_chain(l.F, l.cells), {nowire = true, size = 40}) end
    -- (The guns of the freighter take seven hundred military packs. Until white science comes the labs have nothing on the way to space to study: with the packs there by then the
    -- weapon upgrades fall into that gap. Built after the silo they came a hundred to three hundred thousand ticks later, and the finished freighter waited for them)
    -- (`parts_first`: what every rocket is made of before all that. The rows for it stood 450,000 ticks after the silo: twenty-eight rockets for the freighter and its first kit took fourteen
    -- thousand ticks each with no structures and no fuel in the chests, while the weapon studies were through 250,000 ticks before the ship left)
    local function military() for _, x in ipairs(d.exports) do if x.item == "military-science-pack" then export(x) end end end
    -- (`structures_first`: the row for structures before the silo. Until it stood three machines filled by hand made forty in twenty thousand ticks, fifty go into every rocket, and the first
    -- platform took a hundred and seventy thousand ticks to put up)
    if st.cfg.structures_first then step(); tap("low-density-structure"); power_up(st) end
    if not st.cfg.parts_first then military() end
    if d.silo then S.open(st, own, nil, step, shop); Workshop.hopper(st, d.silo); power_up(st) end
    step(); for _, item in ipairs{"rocket-fuel", "low-density-structure", not shop and "flying-robot-frame" or nil} do tap(item) end; power_up(st)
    if st.cfg.parts_first then military() end
    step(); if d.silo then S.open(st, own, 0.6); power_up(st) end
    step(); for _, item in ipairs(items) do tap(item) end; if d.silo and shop then S.chests(st, own) end; power_up(st)
  else
    for _, l in ipairs(first.labs) do E.emit(st, "lab-chain", B.lab_chain(l.F, l.cells), {nowire = true, size = 40}) end
  end
  for _, x in ipairs(d.exports) do export(x) end
  if not st.hand then
    for _, item in ipairs(items) do tap(item) end
    if d.silo then S.open(st, own) end
  end
  st.D = first
  power_up(st)
  st.stage = nil
  E.log{event = "campus", units = #st.units}
end
local function retire_boots(st, item)
  local all = {}
  for _, b in ipairs(st.boots) do if b.item == item then for _, e in ipairs(b) do all[#all + 1] = e end end end
  local u = E.add(st, {kind = "retire", ents = {}, remove = all, tag = item, drain = MRP.slow() > 1 and st.cfg.drain or nil})
  st.retire = st.retire or {}
  st.retire[item] = u.id
end
-- Belt mines take over the ground of the robot-fed cells: such a piece waits until the cell is gone. Robots sent to build on it
-- earlier would hover there for ever.
local function on_boots(st)
  local spot = {}
  for _, b in ipairs(st.boots) do if st.retire and st.retire[b.item] then for _, e in ipairs(b) do
    local w, h = E.size(e.n, e.d)
    for x = floor(e.x - w / 2 + 0.01), ceil(e.x + w / 2 - 0.01) - 1 do for y = floor(e.y - h / 2 + 0.01), ceil(e.y + h / 2 - 0.01) - 1 do spot[x * 4096 + y] = st.retire[b.item] end end
  end end end
  for _, u in ipairs(st.units) do if u.kind ~= "boot" and u.kind ~= "cell" and u.kind ~= "smithy" and not u.remove then for _, e in ipairs(u.ents) do
    local w, h = E.size(e.n, e.d)
    for x = floor(e.x - w / 2 + 0.01), ceil(e.x + w / 2 - 0.01) - 1 do for y = floor(e.y - h / 2 + 0.01), ceil(e.y + h / 2 - 0.01) - 1 do
      local id = spot[x * 4096 + y]
      if id then u.after = u.after or {}; u.after[id] = true end
    end end
  end end end
end

-- A new game: cells, plant, labs, smithy and the first machines, put up by hand on small poles.
local function starter(st)
  st.no_ports, st.pole = true, "small-electric-pole"
  local m, first = st.D.mall, #st.units
  -- a lane for poles between the machines of the mall and the roboport's place; it opens only now that both buses have their ways
  if not m.ring then for y = m.y, m.y + 26 do st.occ[(m.x + 18) * 4096 + y] = nil end end
  local mast = E.spot(st, m.x + m.mast[1], m.y + m.mast[2], "small-electric-pole", 3)
  local up, boilers, labs, smiths = 0, 0, 0, 0
  for _, o in ipairs(st.cfg.scratch.order) do
    local what, n = o[1], o[2]
    if what == "cell" then for _ = 1, o[3] or 1 do Starter.cell(st, n, o[4]) end
    elseif what == "store" then Starter.store(st)
    elseif what == "plant" then boilers = boilers + n; Starter.plant(st, boilers)
    elseif what == "labs" then labs = labs + n; Pilot.labs(st, labs)
    elseif what == "smithy" then smiths = smiths + n; Starter.smithy(st, smiths)
    elseif what == "mall" then
      -- the pole at the head of the lane that runs through the mall
      if mast then local e = {mast}; E.claim(st, e); E.join(st, e); E.add(st, {kind = "mall-pole", ents = e}); mast = nil end
      for s = up, up + n - 1 do mall_unit(st, s) end; up = up + n end
  end
  st.no_ports, st.pole = nil, nil
  for i = first + 1, #st.units do st.units[i].base = true end
end
-- The whole build, in the order it is paid for: robots start it, belts take over.
local function release(st)
  local d = st.D
  st.slots = d.ports
  if st.hand then starter(st) else
  local iron, copper, steel = boot_cross(st, "iron-ore", st.cfg.boot[1]), boot_cross(st, "copper-ore", st.cfg.boot[2]), boot_cells(st, "iron-ore", st.cfg.boot[3], true)
  E.log{event = "boot", iron = #iron, copper = #copper, steel = #steel, late = {iron[1] and iron[1].late or false, copper[1] and copper[1].late or false}}
  add_cross(st, iron[1], 1, 2)
  add_cross(st, copper[1], 1, 1)
  -- poles and chests are made of steel: without the first steel cell a short kit locks itself up
  if steel[1] then add_boot(st, steel[1]) end
  add_cross(st, iron[1], 3, 3)
  for s = 0, 3 do mall_unit(st, s) end
  if not Pilot.known() then Pilot.site(st) end
  add_cross(st, iron[1], 4, 4); add_cross(st, copper[1], 2, 2)
  add_cross(st, iron[2], 1, 4); add_cross(st, copper[1], 3, 4)
  for s = 4, 5 do mall_unit(st, s) end
  for i = 3, #iron do add_cross(st, iron[i], 1, 4) end
  for s = 6, st.cfg.open_mall - 1 do mall_unit(st, s) end
  end
  local function tapped(item, q)
    local tp = d.taps[item]
    if not tp then return end
    require_(st, tp.lane, q or st.cfg.mall[item])
    add_tap(st, item)
  end
  -- `share`: how much of what it takes is seen to at once; `feed` brings the rest, when there is more iron to go round
  local function zone(key, share)
    for _, p in ipairs(d.rows) do if p.key == key and not p.drawn then
      p.fed = share or 1
      for slot, need in pairs(p.row.need) do require_(st, p.row.inp[slot], need * p.row.take * p.fed) end
      row_base(st, p)
      while p.drawn < p.cells do row_unit(st, p) end
      for _, e in ipairs(B.row_cells(p.F, p.spec, p.seq, 0, p.cells - 1, st.cfg.machine)) do if e.part then E.cover(st, e.x, e.y, 23) end end
    end end
  end
  -- `packs`: letters of the colours to open, e.g. "rg"; all four without it
  local COLOUR = {p = "production-science-pack", b = "chemical-science-pack", g = "logistic-science-pack", r = "automation-science-pack"}
  local function science(share, packs)
    for _, c in ipairs{"p", "b", "g", "r"} do
      if not packs or packs:find(c) then require_(st, d.demand.lanes[COLOUR[c]][1], share * st.cfg.rate) end
    end
    st.first_science = st.first_science or st.stage
    local slots = st.hand and packs and {}
    if slots then for c, s in pairs{r = "A", g = "B", b = "C", p = "D"} do if packs:find(c) then slots[#slots + 1] = s end end; table.sort(slots) end
    -- labs open with red, the pack every technology takes
    if packs and not packs:find("r") then
      if slots then for _, p in ipairs(d.rows) do if p.key == "lab" and p.drawn then row_base(st, p, slots) end end end
      return
    end
    st.open_share = (st.open_share or 0) + share
    for _, p in ipairs(d.rows) do
      if p.key == "lab" then
        row_base(st, p, slots)
        while p.drawn < min(p.cells, ceil(p.cells * st.open_share - 0.01)) do row_unit(st, p) end
      end
    end
  end
  local DO = {
    tap = function(item, q) tapped(item, q) end,
    more = function(item, q) require_(st, d.taps[item].lane, q) end,
    retire = function(item) retire_boots(st, item) end,
    mall = function(a, b) for s = a, b do mall_unit(st, s) end end,
    zone = zone,
    feed = function(key) for _, p in ipairs(d.rows) do if p.key == key and p.fed then for slot, need in pairs(p.row.need) do require_(st, p.row.inp[slot], need * p.row.take * (1 - p.fed)) end; p.fed = 1 end end end,
    science = science,
    fires = function(far) fires(st, far) end,
    ring = function(what) ring(st, what) end,
    -- a chest beside a lane of the bus that has no tap: engines for the workshop, which the mall would make one at a time
    arm = function(item)
      local run = {}
      for _, l in ipairs(d.demand.lanes[item] or {}) do for q = l.v0, (l.drawn or l.v0) - 1 do if not l.cuts[q] then run[#run + 1] = d.bus.F:ent("transport-belt", 3 * l.k + 1, q, 8) end end end
      counter(st, run, item)
    end,
  }
  -- a new game puts its mines, smelters and boilers on wooden poles: medium ones cost 120 packs of two colours, which would have to be made by hand
  local wood = st.hand and st.cfg.scratch.wood or 0
  -- (what comes after `later` waits until the second bus has built its silo)
  local shift = 0
  if st.hand and st.cfg.scratch.fires then fork(st) end
  for i, o in ipairs(st.cfg.order) do
    if o[1] == "later" then shift, st.last = E.LATER, i - 1
    else
      st.stage, st.pole = i + shift, i <= wood and "small-electric-pole" or nil
      DO[o[1]](o[2], o[3]); power_up(st)
      -- (what is built from plastic on will soon burn nothing at all)
      -- (soon was two hundred thousand ticks later, and the second line for steel stood cold all that time)
      if o[1] == "tap" and o[2] == "plastic-bar" and st.fire and st.cfg.fires_late == false then st.fire.on = nil end
      if st.fire and st.fire.on then fires(st) end
    end
  end
  st.stage, st.pole = nil, nil
  on_boots(st)
end
-- A supply line that was drawn but left out of the first build because its belts are long. Returns its key.
local function open_line(st, key)
  local first = st.D
  for _, d in ipairs(st.designs) do for _, ls in pairs(d.demand.lanes) do for _, l in ipairs(ls) do
    for _, L in ipairs(l.lines or {}) do if L.key == key and l.spare and l.spare[1] then
      local new = table.remove(l.spare, 1)
      l.lines[#l.lines + 1] = new
      st.D = d
      add_line(st, new.key, new.n, (new.rows or 0) * (new.pair and 4 or 2)); trunk(st, new)
      st.D = first
      return new.key
    end end
  end end end
end

---------------------------------------------------------------- when a piece stands
local function finish(st, u)
  -- what the first cells stood on belongs to whoever needs it next: a fresh mine, a pole, a belt
  if u.kind == "retire" and st.hand then
    for _, e in pairs(u.remove or {}) do
      local w, h = E.size(e.n, e.d)
      for x = floor(e.x - w / 2 + 0.01), ceil(e.x + w / 2 - 0.01) - 1 do for y = floor(e.y - h / 2 + 0.01), ceil(e.y + h / 2 - 0.01) - 1 do
        local k = x * 4096 + y
        if st.lent and st.lent[k] ~= nil then st.occ[k] = st.lent[k] or nil; st.lent[k] = nil end
      end end
    end
  end
  if st.low and u.stage and u.stage <= st.low then st.front_t = game.tick end
  -- (for the log: blueprints that lay on the ground for more than two and a half minutes, and which part came last)
  if u.placed and game.tick - u.placed > 9000 then
    local x
    for n in pairs(u.bom) do x = x or n end
    E.log{event = "slow", what = u.kind, stage = u.stage, took = game.tick - u.placed, pieces = table_size(u.ents), item = x}
  end
  for _, e in pairs(u.ents) do if E.WIRE[e.n] then st.dark[#st.dark + 1] = e.e end end
  for _, e in pairs(u.ents) do
    if e.recipe and not (u.swap and e.e.get_recipe()) then
      e.e.set_recipe(e.recipe)
      if K.locked(e.recipe) then st.asleep = st.asleep or {}; st.asleep[e.recipe] = true end
      -- an assembler without a recipe has no direction; with a fluid recipe the inlet must face the pipe again
      if e.d and e.e.direction ~= e.d and e.e.supports_direction then e.e.direction = e.d end
    end
    if e.bar then e.e.get_inventory(defines.inventory.chest).set_bar(e.bar) end
    if e.sift then e.e.storage_filter = {name = e.sift, quality = "normal"} end   -- (nothing else is put away in it)
    if e.prio then e.e.splitter_output_priority = e.prio end
    if e.ask then E.ask(e.e, e.ask) end
    if e.tapbelt then st.tap_belt[e.tapbelt] = e.e end
    if e.tap then st.tap_chest[e.tap] = e.e end
    if e.pad then st.pad = e.e end
    if e.hangar then st.hangar = e.e end
    if e.silo then st.silo = e.e; e.e.use_transitional_requests = true; st.silos = st.silos or {}; st.silos[#st.silos + 1] = e.e end
    if e.silo_extra then e.e.use_transitional_requests = true; st.silos = st.silos or {}; st.silos[#st.silos + 1] = e.e end
    if e.part then st.part_chest[#st.part_chest + 1] = {e.part, e.e, e.x, e.y} end
    if e.stock then st.stocked = st.stocked or {}; st.stocked[#st.stocked + 1] = e end
    if e.gate then st.ring.gates[#st.ring.gates + 1] = e elseif e.take then st.ring.arms[#st.ring.arms + 1] = e end
    if e.maker then st.ring.works[#st.ring.works + 1] = e end
    if e.feeds then
      local h = {ent = e, item = e.feeds}
      st.ring.hampers[#st.ring.hampers + 1] = h
      st.benches = st.benches or {}
      st.benches[#st.benches + 1] = {always = true, give = {}, hamper = h, fill = {{ent = e, x = e.x, y = e.y, item = e.feeds, keep = 0}}}
    end
    if e.pilot == "lab" and st.hand then st.pilot.labs[#st.pilot.labs + 1] = e end
    if e.pilot == "chest" then st.pilot.chest = e.e elseif e.n == "lab" and not e.pilot then st.lab_up = true; st.pilot_from = st.pilot_from or e.e end
  end
  if u.kind == "freight" then X.loaded(st, u) end
  if u.craft then
    local p = st.pairs[u.pair]
    if not p then p = {}; st.pairs[u.pair] = p end
    for _, e in pairs(u.ents) do
      local role = e.want or e.n
      if role == "requester-chest" then p.req, p.at, p.rx, p.ry = e.e, {x = e.x, y = e.y}, e.x, e.y elseif role == "passive-provider-chest" then p.prov, p.px, p.py = e.e, e.x, e.y end
    end
    local m = u.ents[1].e
    p[u.slot] = {m = m, x = u.ents[1].x, y = u.ents[1].y, speed = m.crafting_speed, pair = p, ins = {u.ents[2].e, u.ents[3].e}, at = {{u.ents[2].x, u.ents[2].y}, {u.ents[3].x, u.ents[3].y}}}
  end
  -- a bigger furnace on the place of a smaller one takes over its record
  if u.kind == "up-tier" and not u.swap then for _, e in pairs(u.ents) do local o = e.orig; if o then o.n, o.x, o.y, o.e, o.up = e.n, e.x, e.y, e.e, nil end end
  elseif st.hand then
    if u.swap then for _, e in pairs(u.ents) do Hand.replaced(st, e, e.e) end end   -- robots swap things too
    Hand.adopt(st, u)
  end
end

---------------------------------------------------------------- depots
-- Fifty construction robots carry one piece at a time. Far from the mall a buffer chest beside the roboport is kept stocked by
-- the logistic robots, which carry four, with whatever the pieces waiting there still need.
local function depots(st, net)
  if game.tick % 300 >= st.cfg.plan_every or not st.cfg.depots or K.locked("buffer-chest") then return end
  local need = {}
  local function add(u) if u.frame then
    local n = need[u.frame] or {n = 0, bom = {}}; need[u.frame] = n
    for _, e in pairs(u.ents) do if not (e.e and e.e.valid) then n.bom[e.n] = (n.bom[e.n] or 0) + 1; n.n = n.n + 1 end end
  end end
  for _, id in ipairs(st.active) do add(st.units[id]) end
  for i = 1, min(#st.queue, st.cfg.depot_ahead) do add(st.units[st.queue[i]]) end
  for i, s in ipairs(st.depot_site) do
    local w = need[s.k]
    if not s.unit and w and w.n >= 60 and st.posts[s.k].active and max(abs(s.x - st.mall[1].x), abs(s.y - st.mall[1].y)) > st.cfg.depot_from and st.tapped["advanced-circuit"] and #st.depots < 2 + #st.depot_site then
      s.unit = E.add(st, {kind = "depot", ents = {s.e}, frame = s.k})
      table.remove(st.queue); table.insert(st.queue, 1, s.unit.id); E.reorder(st)
    end
    local c = s.e.e
    if c and c.valid then
      local point = c.get_requester_point()
      local sec = point.sections[1] or point.add_section()
      local k = 0
      for n, q in pairs(w and w.bom or {}) do
        local p = prototypes.item[n]
        if p and k < 20 then k = k + 1; sec.set_slot(k, {value = {type = "item", name = n, quality = "normal", comparator = "="}, min = min(q, 2 * p.stack_size)}) end
      end
      for j = k + 1, s.slots or 0 do sec.clear_slot(j) end
      s.slots = k
      -- what nobody here needs any more goes back
      if not point.trash_not_requested then point.trash_not_requested = true end
    end
  end
end

-- Is there solid fuel the rockets leave? Then the belt to the boilers that burn it stands full to its end. (With twenty to thirty of them built and none burning,
-- a hundred steam engines were made and set up for nothing.)
local function surplus(st)
  local run = st.D2 and st.D2.burn and st.D2.burn.run
  local e = run and run[#run]
  local x = e and E.surface().find_entity(e.n, {e.x, e.y})
  return not x or x.type ~= "transport-belt" or x.get_item_count("solid-fuel") >= 6
end
-- What the grid can really give: boilers count once they hold both coal and water.
local function generation(st)
  if st.gen_bench then return st.gen_bench end
  if not st.gen_t or game.tick - st.gen_t >= 600 then
    st.gen_t = game.tick
    -- (both are looked up once and noted down as they are built: a search of the whole map took a twentieth of all the time the director has)
    if not st.powers then
      st.powers = {boiler = {}, ["solar-panel"] = {}}
      for n, l in pairs(st.powers) do for _, b in pairs(E.surface().find_entities_filtered{name = n, force = "player"}) do l[#l + 1] = b end end
    end
    local n, sun, l = 0, 0, st.powers.boiler
    for i = #l, 1, -1 do local b = l[i]
      if not b.valid then table.remove(l, i) elseif b.get_fuel_inventory().get_item_count() > 0 and b.get_fluid_count("water") > 1 then n = n + 1 end
    end
    l = st.powers["solar-panel"]
    for i = #l, 1, -1 do if l[i].valid then sun = sun + 1 else table.remove(l, i) end end
    -- a panel gives 42 kW over a day and a night
    -- (a boiler that drives the coal drills gives nothing to the rest: coalnet.lua)
    st.gen = (st.hand and 0 or 10) + 1.8 * (n - (st.coal_own or 0)) + 0.042 * sun + Nuclear.power(st)
  end
  return st.gen
end

local MILESTONES = {plastic = "plastic-bar", advanced = "advanced-circuit", red = "automation-science-pack", green = "logistic-science-pack",
  blue = "chemical-science-pack", purple = "production-science-pack", steel = "steel-plate",
  military = "military-science-pack", utility = "utility-science-pack", processing = "processing-unit", structure = "low-density-structure"}
local function milestones(st)
  local f = E.force()
  local stats = f.get_item_production_statistics(storage.world or "nauvis")
  local function hit(name) if not st.miles[name] then st.miles[name] = game.tick - st.t0; E.log{event = "milestone", name = name} end end
  for name, item in pairs(MILESTONES) do
    if not st.miles[name] then
      st.base[item] = st.base[item] or stats.get_input_count(item)
      if stats.get_input_count(item) > st.base[item] then hit(name) end
    end
  end
  if st.cfg.scout == "play" and not st.miles.electricity then
    local pole = E.anchor(st)
    if pole and (pole.electric_network_statistics.get_output_count("steam-engine") or 0) > 0 then hit("electricity") end
  end
  -- From here on the mall makes every part itself, whatever the starting chest held.
  if st.tapped["advanced-circuit"] then hit("rolling") end
  if f.research_progress > 0 and f.current_research then hit("research") end
  if f.technologies[st.cfg.research].level > st.level0 then hit("mp4") end
end

-- Load as measured over the last minute, plus what was switched on too recently to show.
local function measure(st)
  if st.use_t and game.tick - st.use_t < 600 then return end
  st.use_t = game.tick
  local pole = E.anchor(st)
  if not pole then return end
  local es, w = pole.electric_network_statistics, 0
  for n in pairs(es.input_counts) do w = w + es.get_flow_count{name = n, category = "input", precision_index = defines.flow_precision_index.one_minute, count = false} * 60 / 1e6 end
  st.use_mw = w
end
local function live(st)
  local w, keep = max(st.use_mw or 3, st.hand and 0 or 3), {}
  for _, f in ipairs(st.fresh) do if game.tick - f[1] < 3600 then w = w + f[2]; keep[#keep + 1] = f end end
  st.fresh = keep
  return w
end
-- What to study next: first what the build waits for, then the goals in order, then whatever makes work quicker. The last goal
-- fills the time and repeats when it has endless levels.
-- (purple ones too: twenty-six labs hung on automation-3 for three hundred and seventy thousand ticks at a pack now and then, with two thousand white packs lying ready for the next planet)
local SCARCE = {[S.PACK] = true, ["military-science-pack"] = true, ["utility-science-pack"] = true, ["production-science-pack"] = true}
local function study(st)
  local f = E.force()
  if game.tick % 60 >= st.cfg.plan_every then return end
  if st.hand then Hand.triggers(st) end
  if not (st.lab_up or Pilot.stands(st)) then return end
  -- (Nothing is left to learn on the way to the Edge: chips, structures and rockets are for the ship now.)
  if X.learnt and X.learnt(st) then if f.current_research then f.research_queue = {}; E.log{event = "study", name = "none", why = "the way is learnt"} end return end
  local all = Config.research_goals(st)
  local goals = Config.bullets(st, all, f.technologies)
  if goals ~= st.goals_now then if st.goals_now and (goals ~= all or st.bullet_goals) then st.study_i = f.current_research and 0 or nil end; st.goals_now = goals end
  -- Packs from other planets come by the shipload. Labs that wait three minutes for the next one do something else for ten.
  st.stalled = st.stalled or {}
  local r, w = f.current_research, st.study_at
  if not r then st.study_at = nil
  elseif not w or w[1] ~= r.name or w[2] ~= f.research_progress then st.study_at = {r.name, f.research_progress, game.tick}
  elseif game.tick - w[3] > 10800 then
    for _, g in pairs(r.research_unit_ingredients) do if X.OUTER[g.name] then
      st.stalled[r.name], st.study_at = game.tick + 36000, nil
      -- (and what for: as soon as most labs hold that again it goes on)
      st.stalled_for = st.stalled_for or {}
      st.stalled_for[r.name] = nil
      for _, q in pairs(r.research_unit_ingredients) do if X.OUTER[q.name] and st.bare and (st.bare[q.name] or 0) >= 0.3 then
        st.stalled_for[r.name] = q.name
        st.stalled_at = st.stalled_at or {}
        st.stalled_at[r.name] = st.received and st.received[q.name] or 0
      end end
      if st.studied[st.study_i] then st.studied[st.study_i] = nil end
      f.research_queue = {}
      break
    end end
  end
  -- White, military, purple and utility packs come half as fast as the others or slower. While most labs stand without one of a kind they study what takes none of it,
  -- until nearly all have one again; what was begun keeps its progress, and the packs pile up on the belts meanwhile. (With one thing at a time to the end the
  -- labs worked at a third for a hundred thousand ticks on end.)
  if type(st.dry) ~= "table" then st.dry = {} end
  if type(st.dry_t) ~= "table" then st.dry_t = {} end
  local function parched(t) for _, g in pairs(t.research_unit_ingredients) do if st.dry[g.name] then return true end end return false end
  local resume
  if st.hand and st.campus_t and game.tick % 1200 < st.cfg.plan_every then
    -- (once agricultural packs go to the biolabs alone, what those hold is what counts)
    local kind = st.bio_on and "biolab" or "lab"
    local built_labs = st.built and st.built[kind] or 0
    local list = st._labs
    if not list or (st._labs_n and st._labs_n ~= built_labs) then
      list, st._labs_id, st._labs_n = {}, {}, built_labs
      for _, l in pairs(E.surface().find_entities_filtered{name = kind}) do list[#list + 1] = l; st._labs_id[l.unit_number] = true end
      st._labs = list
    end
    local valid_n = 0
    for i = #list, 1, -1 do if list[i].valid then valid_n = valid_n + 1 else table.remove(list, i) end end
    local cur_needs = {}
    if f.current_research then
      for _, g in pairs(f.current_research.research_unit_ingredients or {}) do cur_needs[g.name] = true end
    end
    local waited = w and f.current_research and w[1] == f.current_research.name and (game.tick - w[3]) or 1200
    for n in pairs(SCARCE) do
      local bare = 0
      for i = 1, valid_n do if list[i].get_item_count(n) == 0 then bare = bare + 1 end end
      if st.dry[n] then
        -- Labs only insert packs required by current_research; clear stale dry marks after 5 min so full belts can refill labs.
        if bare <= 0.15 * valid_n or (not cur_needs[n] and game.tick - (st.dry_t[n] or 0) >= 18000) then
          st.dry[n], st.dry_t[n] = nil, nil
        end
      elseif cur_needs[n] and waited >= (valid_n > 28 and 3000 or 1200) and bare > 0.5 * valid_n then
        st.dry[n], st.dry_t[n] = true, game.tick
      end
      -- Military packs trickle in one by one, so the study always moves and `waited` never adds up. (Damage-4 held fifty-two labs for 80,000 ticks at a third of their pace, with 1,380 white packs lying
      -- ready for the thrusters and the first planet, which the finished freighter then waited 70,000 ticks for.)
      if n == "military-science-pack" then
        st.scant = cur_needs[n] and not st.dry[n] and bare > 0.5 * valid_n and (st.scant or game.tick) or nil
        if st.scant and game.tick - st.scant >= 2400 then st.dry[n], st.dry_t[n], st.scant = true, game.tick, nil end
      end
    end
    -- Clear stalled planetary research as soon as a fresh shipment reaches at least half the labs.
    if valid_n > 0 and next(st.stalled) then
      for tname, until_t in pairs(st.stalled) do
        local tech = until_t > game.tick and f.technologies[tname]
        if tech then
          local ready = true
          for _, g in pairs(tech.research_unit_ingredients or {}) do
            if X.OUTER[g.name] then
              local have = 0
              for i = 1, valid_n do if list[i].get_item_count(g.name) > 0 then have = have + 1 end end
              if have < valid_n * 0.5 then ready = false; break end
            end
          end
          if ready then st.stalled[tname] = nil end
        end
      end
    end
    st.bare = st.bare or {}
    for n in pairs(X.OUTER) do
      local bare = 0
      for i = 1, valid_n do if list[i].get_item_count(n) == 0 then bare = bare + 1 end end
      st.bare[n] = valid_n > 0 and bare / valid_n or nil
      if (st.bare[n] or 0) >= 0.3 then st.bare_t = st.bare_t or {}; st.bare_t[n] = game.tick end
    end
    -- (Or as soon as a load of it has come down. An arm gives a lab only what the study of the moment takes: with none running no lab ever held any again, and two thousand packs lay on the pad and rotted
    -- until the ten minutes were over.)
    for name, n in pairs(st.stalled_for or {}) do
      local landed = (st.received and st.received[n] or 0) - (st.stalled_at and st.stalled_at[name] or 1e9)
      if (st.bare[n] or 1) < 0.3 or landed >= 50 then st.stalled[name], st.stalled_for[name] = nil, nil end
    end
    if f.current_research and parched(f.current_research) then resume = f.current_research.name; f.research_queue = {}; st.study_i, st.study_wait = nil, nil end
  end
  -- the endless goal at the end of the list, or an extra, fills the time until something better can start
  if f.current_research and st.study_i == -1 then st.learn_t = game.tick end
  -- nothing could be studied a moment ago: with an engineer the search is worth only one look in ten seconds
  if st.hand and (st.study_wait or 0) > game.tick and not f.current_research then return end
  st.study_wait = game.tick + 600
  -- Once rocket-silo, solar-energy, and robotics are researched, pause non-blocking filler research until the
  -- first platform starter pack is ordered (`orbit.step ~= "cargo"`). Otherwise 36 labs drain Bus 1 circuits
  -- and steel into optional techs and starve workshop blue chips for 150k-350k ticks.
  if st.cfg.study_pause and st.hand and st.orbit and st.orbit.step == "cargo" and not st.orbits then
    local ts = f.technologies
    if ts["rocket-silo"] and ts["rocket-silo"].researched
      and ts["solar-energy"] and ts["solar-energy"].researched
      and ts["construction-robotics"] and ts["construction-robotics"].researched
      and ts["logistic-robotics"] and ts["logistic-robotics"].researched then
      if f.current_research then f.research_queue = {}; st.study_i, st.study_wait = nil, nil end
      return
    end
  end
  local cur_res = f.current_research
  -- A save can already be paying for another level of a completed intermediate goal.
  if cur_res and Config.past_goal(cur_res, goals) then
    f.research_queue = {}
    cur_res, st.study_i = nil, nil
  end
  local mod300 = game.tick % 300 < st.cfg.plan_every
  if cur_res and not mod300 then return end
  local function held(t)
    if not (st.cfg.biolabs and st.cfg.biolabs_early) then return false end
    for _, n in ipairs(K.road({}, {"captivity", "biolab", "effect-transmission"})) do if n == t.name then return false end end
    return Biolabs.hold(st, t)
  end
  if cur_res and held(cur_res) then f.research_queue = {}; cur_res, st.study_i = nil, nil end
  -- a new game goes straight for blue science and from there for robots: one after the other, whatever else the build could use. What was begun while
  -- the packs for the next of them were not there yet keeps its progress and waits
  local begun = st.hand and st.cfg.known
  for _, n in ipairs(begun and st.cfg.scratch.first or {}) do begun = begun and f.technologies[n].researched end
  local path = begun and K.road({}, st.cfg.scratch.path) or {}
  begun = begun and #path > 0
  if cur_res and begun and mod300 then
    -- Re-check the ordered critical path every 5s so a newly unlocked earlier step (plastics, robots, rocket-silo)
    -- immediately preempts a lower-priority filler tech (research-speed-2, productivity-module, toolbelt) while saving its progress.
    st.study_i = 0
  end
  -- Railguns before fusion, whenever the labs have the packs for them: two thousand units each, and only the first makes anything. (Changed about eleven times between the two, both ended at 4.0 to 4.1 million ticks.
  -- Everything else for the last journey lay there, and the ship made 440 shells in a hundred thousand ticks from then on: 210,000 for nine hundred.)
  local gun = cur_res and cur_res.name == "fusion-reactor" and f.technologies["railgun"]
  if gun and not gun.researched and (st.stalled["railgun"] or 0) <= game.tick and mod300 then st.study_i = 0 end
  if cur_res and (not (st.study_i == #goals or st.study_i == 0) or not mod300) then return end
  local stats = f.get_item_production_statistics(storage.world or "nauvis")
  -- made at least once since the start: a full belt stops its machines, so what flows this minute says nothing
  local function made(name)
    if name == S.PACK then return st.miles.space end
    if X.OUTER[name] then return st.outer_in and st.outer_in[name] or false end
    if Pilot.stands(st) and Pilot.PACKS[name] then return not K.locked(name) end
    st.base[name] = st.base[name] or stats.get_input_count(name)
    return stats.get_input_count(name) > st.base[name]
  end
  -- Utility packs come slowest of all, and the way to Aquilo takes five thousand of them. Until it is found nothing else gets any, but for what the first ships need.
  -- (Damage-7, health and lasers took thirteen hundred before: a third of a million ticks of what the factory makes.)
  -- The same for production packs, of which two lines of steel make six hundred in a hundred thousand ticks, from the day Gleba's packs come in. (Not before: they lie full on their belt then. Spared from
  -- the start one game had neither the best assemblers nor quicker labs at three million ticks, and ninety machines were ordered that nobody could make.)
  local far = st.cfg.utility_far ~= false and st.hand and f.technologies["planet-discovery-aquilo"]
  if far then
    local bound = false
    for _, w in ipairs(st.cfg.planets or {}) do bound = bound or w == "aquilo" end
    far = bound and not far.researched
  end
  -- And again from the day Aquilo is found: ten kinds of packs go into every study that is left, and what fills the time until Aquilo's own come takes none of the two scarce ones. They are laid by for the
  -- end instead (`store` in grow.lua). Only what makes the labs or the robots better goes on.
  local last = st.hand and f.technologies["planet-discovery-aquilo"] and f.technologies["planet-discovery-aquilo"].researched
  local HELPS = {["research-speed-5"] = true, ["worker-robots-storage-2"] = true, ["automation-3"] = true, ["worker-robots-storage-3"] = true, ["worker-robots-speed-5"] = true}
  local unfinished_goal = false
  for i = 1, #goals - 1 do
    local gt = f.technologies[goals[i]]
    if gt and not gt.researched and not Config.past_goal(gt, goals) then unfinished_goal = true; break end
  end
  local function goal_road()
    if not st._goal_road or st._goal_road_n ~= #goals then
      local targets, road = {}, {}
      for i = 1, #goals - 1 do targets[#targets + 1] = goals[i] end
      for _, w in ipairs(K.road({}, targets)) do road[w] = true end
      st._goal_road, st._goal_road_n = road, #goals
    end
    return st._goal_road
  end
  -- What pays back before the end though it takes packs that are spared. (Yellow ones were laid by from 2.3 million ticks on, 2,274 of them when Aquilo was found, and never used up, while the labs learnt about lamps,
  -- land mines and night vision between two loads from Gleba.) Labs a fifth faster for 500 units, from the day every inner planet has its engineer. A tenth more of every chip, the scarcest part of every rocket: once
  -- the biolabs work, which need two fifths of the packs, and never more of Fulgora's than lie ready beyond the thousand and a half for Aquilo.
  local settled = st.hand and st.trips and G.settled(st)
  local function pays(t)
    if st.cfg.pays == false or not settled then return false end
    if t.name == "research-speed-6" then return true end
    if t.name ~= "processing-unit-productivity" or not st.bio_on or (t.level or 1) > (last and 2 or 1) then return false end
    local static, lie = "electromagnetic-science-pack", 0
    if st.pad and st.pad.valid then lie = st.pad.get_item_count(static) end
    for _, q in ipairs(st.trips) do if q.world == "fulgora" and q.col then lie = lie + (q.col.stock_seen and q.col.stock_seen[static] or 0) end end
    return lie >= (last and 500 or 1500)
  end
  local function spared(t)
    if st.biolabs and st.biolabs.goal == t.name then return false end
    if held(t) then return true end
    if pays(t) then return false end
    if unfinished_goal and st.hand then
      local uses_outer = false
      for _, g in pairs(t.research_unit_ingredients or {}) do if X.OUTER[g.name] then uses_outer = true; break end end
      if uses_outer and not goal_road()[t.name] then return true end
    end
    -- (faster robots are not among them any more. The packs lay full on their belt from the second planet to the last, two thousand of them, while everything that goes up in a rocket was carried by
    -- robots half as fast as four hundred of those would have made them)
    if last and unfinished_goal and not goal_road()[t.name] and not HELPS[t.name] and not (t.name == Config.BULLETS and t.level <= (st.cfg.bullets_to or 8)) then
      for _, g in pairs(t.research_unit_ingredients) do if g.name == "utility-science-pack" or g.name == "production-science-pack" then return true end end
    end
    -- (With nothing but Aquilo itself left to find, white packs are its own too: an unloading bay took them while Gleba's ran out for a moment, and a quarter of the labs then lacked them for the planet.)
    if far and t.name ~= "planet-discovery-aquilo" then
      local a, b = f.technologies["advanced-asteroid-processing"], f.technologies["rocket-turret"]
      if a and b and a.researched and b.researched then for _, g in pairs(t.research_unit_ingredients) do if g.name == "space-science-pack" then return true end end end
    end
    if not far or t.name == "logistic-system" or t.name == "physical-projectile-damage-6" or t.name == "worker-robots-speed-3" or t.name == "worker-robots-speed-4" then return false end
    -- Stop endless mining productivity past level 4 from burning scarce purple packs before Aquilo is discovered.
    if t.name == "mining-productivity-3" and (t.level or 0) >= 5 then return true end
    local takes = false
    for _, g in pairs(t.research_unit_ingredients) do takes = takes or g.name == "utility-science-pack" or g.name == "production-science-pack" and t.name ~= "automation-3" and X.bright(st) end
    if not takes then return false end
    if not st._far_road then st._far_road = {}; for _, w in ipairs(K.road({}, {"planet-discovery-aquilo"})) do st._far_road[w] = true end end
    return not st._far_road[t.name]
  end
  local function open(n, packs)
    if not Biolabs.allowed(st, n) then return false end
    local t = f.technologies[n]
    if t and spared(t) then return false end
    if not t or not t.enabled or t.researched or t.prototype.research_trigger or Config.past_goal(t, goals) or (st.stalled[n] or 0) > game.tick or parched(t) then return false end
    for _, p in pairs(t.prerequisites) do if not p.researched then return false end end
    -- a goal waits until every pack it needs has been made
    if packs then for _, g in pairs(t.research_unit_ingredients) do if not made(g.name) then return false end end end
    return true
  end
  local function take(n, i)
    if f.current_research and f.current_research.name == n then st.study_i = i; return true end
    f.research_queue = {n}
    if not f.current_research then return false end
    st.study_i = i
    st.study_why = i > 0 and "goal" or i == -1 and "build" or "extra"
    E.log{event = "study", name = n, level = f.technologies[n].level, why = st.study_why}
    return true
  end
  local bio = st.hand and st.campus_t and Biolabs.first(st)
  for _, n in ipairs(bio and K.road({}, {bio}) or {}) do if open(n, true) and take(n, -1) then return end end
  if st.cfg.known then
    -- of the first few that can start, the cheapest: all of them are needed, and a short one pays back soonest
    local pick, price, seen = nil, nil, 0
    -- the first labs earn only what stands between them and the belt-fed ones
    local road = {}
    if st.lab_up then road = K.road(K.needs(st))
    else
      for _, r in ipairs(K.needs(st, st.first_science)) do
        local way, ok = K.road({r}), true
        for _, n in ipairs(way) do for _, g in ipairs(K.packs(n)) do ok = ok and Pilot.PACKS[g] or false end end
        for _, n in ipairs(ok and way or {}) do road[#road + 1] = n end
      end
      if st.hand and #road == 0 then road = K.road({}, st.cfg.scratch.learn) end
    end
    -- quicker robots build everything after them quicker, so the way there counts as something the build waits for
    -- (a new game gets its first ones once the second bus is under way: nothing loads a rocket without them)
    for _, n in ipairs(path) do if open(n, true) then if take(n, -1) then return end end end
    -- (nothing on the way there can start: what runs goes on)
    if f.current_research and begun then return end
    if st.lab_up and (#st.queue > 0 or st.hand and st.campus_t) then
      local first = {}
      for _, n in ipairs(st.cfg.quick) do first[#first + 1] = n end
      for _, n in ipairs(st.hand and st.miles.blue and st.cfg.scratch.lift or {}) do first[#first + 1] = n end
      for _, n in ipairs(st.hand and st.campus_t and st.cfg.scratch.fly or {}) do first[#first + 1] = n end
      local q = {}
      for _, n in ipairs(K.road({}, first)) do q[#q + 1] = n end
      for _, n in ipairs(road) do q[#q + 1] = n end
      road = q
    end
    for _, n in ipairs(road) do
      if seen < 6 and open(n, true) then
        seen = seen + 1
        local t = f.technologies[n]
        local v = t.research_unit_count * (1 - (t.saved_progress or 0)) * #t.research_unit_ingredients
        for i, m in ipairs(st.hand and not st.lab_up and st.cfg.scratch.first or {}) do if m == n then v = i - 100 end end
        if not price or v < price then pick, price = n, v end
      end
    end
    if pick and take(pick, -1) then return end
  end
  -- The labs have next to nothing to do from the day Aquilo is found until its packs come, half a million ticks: robots that carry four things and not three, and a quarter faster, for two hundred utility packs each.
  -- (In the first of those ticks: the ship, its kit and the one for the Edge all wait for robots.)
  -- (And from the day robots fill requester chests, what makes them carry three things and not two, half as fast again: those came at 1.76 and 1.83 million ticks, behind two planets nobody could fly to for two and
  -- four hundred thousand more, and from 1.2 million on not one robot was free.)
  -- (The next inner planet, from the day the kit for the one before it goes up. Behind five studies of guns and explosives it was found at 1,892,000 ticks: the engineer had stood on Gleba with all his work done and
  -- a rocket ready since 1,701,000.)
  local before = st.hand and st.trips or {}
  for i, t in ipairs(before) do
    if t.step == "find" then
      if t.world ~= "aquilo" and i > 1 and before[i - 1].step ~= "find" then local n = "planet-discovery-" .. t.world; if open(n, true) and take(n, -1) then return end end
      break
    end
  end
  if st.hand and st.cfg.robots_first ~= false and f.technologies["logistic-system"] and f.technologies["logistic-system"].researched then
    -- (and uranium with them: every biolab takes three pieces of 235, four come in a hundred thousand ticks, and the first ten labs waited for those)
    for _, n in ipairs{"worker-robots-storage-2", "worker-robots-speed-3", "worker-robots-speed-4", "uranium-mining", "uranium-processing", "nuclear-power"} do if open(n, true) and take(n, -1) then return end end
  end
  if settled and pays(f.technologies["research-speed-6"]) then for _, n in ipairs{"research-speed-5", "research-speed-6"} do if open(n, true) and take(n, -1) then return end end end
  if last and st.cfg.robots_last ~= false then for _, n in ipairs{"worker-robots-storage-3", "worker-robots-speed-5"} do if open(n, true) and take(n, -1) then return end end end
  for i, n in ipairs(goals) do
    -- (what waits for its packs is asked again as soon as they are there)
    if i < #goals and (not st.studied[i] or st.hand and not f.technologies[n].researched) then
      if open(n, i > 1 or st.cfg.known) then if take(n, i) then st.studied[i] = true; return end
      -- what later goals build on waits until mining productivity 4 is through
      elseif st.cfg.known and st.lab_up and (i == 1 or st.miles.mp4 or st.hand and (st.miles.space or st.campus_t)) then
        for _, p in ipairs(K.road({}, {n})) do if p ~= n and open(p, true) and take(p, -1) then return end end
      end
    end
  end
  -- the way to mining productivity 4 comes before anything that only helps, even when that is half done
  if st.cfg.known and not st.hand and not st.miles.mp4 and st.study_i == 0 and open(goals[#goals], true) and take(goals[#goals], #goals) then return end
  if st.cfg.known and st.lab_up and (not f.current_research or st.study_i == #goals) and (#st.queue > 0 or st.hand) and (st.miles.mp4 or not open(goals[#goals], true)) then
    local optional = st.biolabs and st.biolabs.goal
    if optional then
      for _, n in ipairs(K.road({}, {optional})) do if open(n, true) and take(n, 0) then return end end
    end
    if settled and f.technologies["processing-unit-productivity"] and pays(f.technologies["processing-unit-productivity"]) and open("processing-unit-productivity", true) and take("processing-unit-productivity", 0) then return end
    for _, n in ipairs(st.cfg.extras) do if open(n, true) and take(n, 0) then return end end
    -- nothing better to do: a start on what later goals need, given up as soon as something of the above can go on
    for i = 2, #goals - 1 do for _, n in ipairs(K.road({}, {goals[i]})) do if open(n, true) and take(n, 0) then return end end end
  end
  if not f.current_research and open(goals[#goals], st.cfg.known) then take(goals[#goals], #goals) end
  if resume and not f.current_research then
    st.dry = {}
    -- All that is open takes the scarce pack, so what the goals need gets it first. (The study that ran before was taken up again and not looked at any more: purple packs of a million
    -- ticks went into mining productivity, with a thousand packs from Gleba on the belts and every lab holding all the others that the way to Aquilo takes.)
    for i, n in ipairs(goals) do if i < #goals and not f.technologies[n].researched then
      if open(n, true) and take(n, -1) then return end
      for _, p in ipairs(K.road({}, {n})) do if p ~= n and open(p, true) and take(p, -1) then return end end
    end end
    -- (the filler stays what it is: anything better is looked for every few seconds. Taken for good because the goal was put off for ten minutes, it ran for a hundred and fifty thousand ticks)
    if take(resume, resume == goals[#goals] and #goals or -1) then st.study_at = {resume, f.research_progress, game.tick} end
  end
  -- Labs never stand still while there is anything they have the packs for: the cheapest first, given up as soon as something on the lists can go on.
  -- While campaign goals remain unfinished, never let this cheapest-tech fallback burn scarce planetary, utility, or production packs on dead-end side techs.
  if st.hand and st.campus_t and st.lab_up and not f.current_research then
    local pick, price
    for n, t in pairs(f.technologies) do if open(n, true) then
      local burns_scarce = false
      if unfinished_goal then
        for _, g in pairs(t.research_unit_ingredients or {}) do
          if X.OUTER[g.name] or g.name == "utility-science-pack" or g.name == "production-science-pack" then
            burns_scarce = true; break
          end
        end
      end
      if not burns_scarce then
        local v = t.research_unit_count * (1 - (t.saved_progress or 0)) * #t.research_unit_ingredients
        if not price or v < price or v == price and n < pick then pick, price = n, v end
      end
    end end
    if pick then take(pick, 0) end
  end
end
-- Ore runs out. Drills on bare ground are taken up as soon as robots fly, and count no more. (They stood until a third of the line was bare and passed for drills that dig, while the
-- furnaces behind them ran empty: one mine of copper for the circuits of the rockets had none left that worked for three hundred thousand ticks.) When a fifth of what a line once had is
-- gone, and its belt is not full all the same, a fresh strip is drawn on what is left of the patches and
-- feeds the old one from behind; the idle drills are taken up and used again.
local function strip_drills(s)
  local list = {}
  for _, r in ipairs(s.run) do for q, d in ipairs(B.STRIP) do if r.keep[q] then list[#list + 1] = s.F:ent("electric-mining-drill", d[1], 7 * r.m + d[2], d[3], 3, 3) end end end
  return list
end
local promote
local function refill(st)
  if not st.cfg.refill or (game.tick - st.t0) % 3600 >= st.cfg.plan_every then return end
  local s, dry, full = E.surface(), defines.entity_status.no_minable_resources, defines.entity_status.waiting_for_space_in_destination
  local lines = {}
  for _, d in ipairs(st.designs) do
    for key, L in pairs(d.lines) do if L.drawn then lines[#lines + 1] = {key = key, line = L, strip = L.strip, second = d == st.D2} end end
    for i, b in ipairs(d.steam or {}) do if b.mod == 0 or b.drawn == b.modules then lines[#lines + 1] = {key = "steam", line = b, strip = b.strip, i = i} end end
  end
  table.sort(lines, function(p, q) if p.key ~= q.key then return p.key < q.key end return (p.i or 0) < (q.i or 0) end)
  -- What the furnaces say: a mine may be too small from the first day. (Ten drills fed twenty-four electric furnaces, fifteen of which stood empty, and no drill was bare.)
  local ovens = {}
  for _, u in ipairs(st.units) do local key = u.done and u.kind:match("^(.*)%-smelt$"); if key then
    local o = ovens[key] or {0, 0}; ovens[key] = o
    for _, e in pairs(u.ents) do local m = e.e; if m and m.valid and m.type == "furnace" then o[1] = o[1] + 1; if m.status == defines.entity_status.no_ingredients then o[2] = o[2] + 1 end end end
  end end
  local rate = 0.5 * (1 + E.force().mining_drill_productivity_bonus)
  -- Structures are what rockets wait for, and those are copper: that line of the second factory is dug at once. (Eight drills fed the twenty furnaces behind them. Every rocket waited for its structures
  -- from 1,030,000 to 1,310,000, with four hundred blue chips lying ready and half of all other furnaces standing full.)
  local thin = st.hand and st.silo and st.silo.valid and st.crew_up and (st.stock_seen["low-density-structure"] or 0) < 50 and (st.stock_seen["processing-unit"] or 0) > 2 * (st.stock_seen["low-density-structure"] or 0) + 20
  for _, x in ipairs(lines) do
    local L = x.line
    do
      L.strips = L.strips or {x.strip}
      local dead, all, idle, gone = {}, 0, 0, {}
      local due = 0   -- drills of a later strip that are ordered and do not stand yet
      for i, q in ipairs(L.strips) do for _, e in ipairs(strip_drills(q)) do
        local m = s.find_entity(e.n, {e.x, e.y})
        if not m and i > 1 and not (L.cleared and L.cleared[e.x * 4096 + e.y]) then due = due + 1 end
        if m then all = all + 1; if m.status == dry then dead[#dead + 1] = e elseif m.status == full then idle = idle + 1 end end
      end end
      local count = type(L.drawn) == "table" and L.drawn or x.key == "steam" and L or nil
      local rest = type(L.drawn) == "table" and L.drawn.mod or 0
      L.peak = max(L.peak or 0, all)
      local live, ripe = all - #dead, game.tick - (L.dug or -1e9) > 36000 * min(4, 1 + (L.vain or 0))
      -- (each of them once: whoever takes it up may be a while)
      L.cleared = L.cleared or {}
      if st.crew_up then for _, e in ipairs(dead) do local k = e.x * 4096 + e.y; if not L.cleared[k] then L.cleared[k] = true; gone[#gone + 1] = e end end end
      if #gone > 0 then
        E.add(st, {kind = "clear", ents = {}, remove = gone})
        if count and count.drills then count.drills = max(0, count.drills - #gone) end
      end
      -- hungry for five looks in a row, half an hour of play: not just late with a belt
      local o = ovens[x.key]
      L.hungry = o and o[2] >= 3 and o[2] >= o[1] / 3 and idle == 0 and live > 0 and (L.hungry or 0) + 1 or 0
      -- (an electric furnace takes five ore in eight seconds)
      -- (once the engineer has left: until then the freighter needs the belts, drills and hands more. One factory got twenty-four strips before that and landed a hundred thousand ticks later)
      local more = st.hand and (st.hand.away or thin and x.second and L.item == "copper-plate") and L.hungry >= 5 and min(16, ceil(o[2] * 0.625 / rate)) or 0
      -- (one strip after the other: the furnaces are hungry until it digs, and one mine was given sixteen drills more every half hour while the first of them still lay in the pockets. If
      -- one cannot be built at all, the next may be tried after a while)
      local short = ripe and L.peak > 0 and (due == 0 or game.tick - (L.dug or 0) > 150000) and (live <= 0.8 * L.peak and idle < 0.3 * live + 1 or more > 0)
      if short and rest > 0 then
        -- only as much of a strip is opened as its furnaces need: the untouched part comes first
        L.dug = game.tick
        local n0, run, F = #st.units, L.strip.run, L.strip.F
        for i = rest, 1, -1 do
          local r, below = run[i], run[i + 1]
          if below then for m = r.m + 1, below.m - 1 do E.emit(st, x.key .. "-mine", B.strip_module(F, m, {})) end end
          E.emit(st, x.key .. "-mine", B.strip_module(F, r.m, r.keep))
          L.drawn.drills = L.drawn.drills + r.n
        end
        L.drawn.mod = 0
        E.log{event = "refill", line = x.key, dead = #dead, of = all, peak = L.peak, empty = o and o[2], got = L.drawn.drills - all, opened = rest}
        local ids = {}
        for i = n0 + 1, #st.units do ids[#ids + 1] = i end
        promote(st, ids)
        return
      elseif short then
        L.dug = game.tick
        local new, run = D.refill(st, L, max(6, L.peak - live, more), x.key)
        E.log{event = "refill", line = x.key, dead = #dead, of = all, peak = L.peak, empty = o and o[2], got = new and new.count, belts = run and #run, why = not new and run or nil}
        L.vain = not new and (L.vain or 0) + 1 or nil
        if new then
          local n0 = #st.units
          open_strip(st, L, x.key, new, run)
          local ids = {}
          for i = n0 + 1, #st.units do ids[#ids + 1] = i end
          promote(st, ids)
          return
        end
      end
    end
  end
end

-- Wells run dry as well. When the refineries of a block stand without crude and its wells give less than they burn, more wells join: those left over
-- in the same field, then speed modules in the pumpjacks, then the next field.
local function more_oil(st)
  if not st.cfg.refill or not st.lab_up or (game.tick - st.t0) % 3600 < 1800 or (game.tick - st.t0) % 3600 >= 1800 + st.cfg.plan_every then return end
  local s = E.surface()
  for _, d in ipairs(st.designs) do
    local nets = {}
    for _, o in ipairs(d.oils or {}) do if o.drawn and o.drawn.ref > 0 then
      local ref = {}
      for i = 1, o.drawn.ref do for _, e in ipairs(o.o.refineries[i]) do ref[#ref + 1] = e end end
      nets[#nets + 1] = {o, ref, o.drawn.jk}
    end end
    if d.fuel and d.fuel.drawn then nets[#nets + 1] = {d.fuel, d.fuel.o.machines, #d.fuel.jacks} end
    for _, x in ipairs(nets) do
      local o, n, dry = x[1], 0, 0
      for _, e in ipairs(x[2]) do
        local m = e.n == "oil-refinery" and s.find_entity(e.n, {e.x, e.y})
        if m then n = n + 1; if m.get_fluid_count("crude-oil") < 100 then dry = dry + 1 end end
      end
      o.dry = n > 0 and (o.dry or 0) * 0.7 + 0.3 * dry / n or 0
      if o.dry > 0.4 and game.tick - (o.dug or -1e9) > 36000 * min(4, 1 + (o.vain or 0)) then
        local need, have, list, extra = n * 20, 0, {}, 1 + E.force().mining_drill_productivity_bonus
        for i = 1, x[3] do
          local j = o.jacks[i].jack
          local w = s.find_entities_filtered{name = "crude-oil", position = {j.x, j.y}, radius = 0.6, limit = 1}[1]
          local m = s.find_entity("pumpjack", {j.x, j.y})
          if w then have = have + max(2, w.amount / 3e4) * extra * (1 + (m and m.speed_bonus or 0)) end
          list[#list + 1] = j
        end
        if have < need then
          local n0, how, got = #st.units, "wells", nil
          o.dug = game.tick
          if o.drawn ~= true and o.drawn.jk < #o.jacks then
            got = 0
            while o.drawn.jk < #o.jacks and have < need * 1.2 do
              o.drawn.jk = o.drawn.jk + 1; got = got + 1
              local j = o.jacks[o.drawn.jk]
              have = have + j.yield
              add_jack(st, o, j)
            end
          else
            local was = #o.jacks
            got, how = D.more_oil(st, o, (need * 1.3 - have) / extra, o.sped or K.locked("speed-module"))
            for i = was + 1, #o.jacks do
              if o.drawn ~= true then o.drawn.jk = i end
              add_jack(st, o, o.jacks[i])
            end
            if how == "field" then o.sped, how, got = true, "modules", #list; E.modules(st, "up-speed", list, "speed-module") end
          end
          E.log{event = "oil", block = o.pre .. (o == d.fuel and "fuel" or "oil"), need = need, have = floor(have), got = got, how = how}
          o.vain = not got and (o.vain or 0) + 1 or nil
          local ids = {}
          for i = n0 + 1, #st.units do ids[#ids + 1] = i end
          if #ids > 0 then promote(st, ids); return end
        end
      end
    end
  end
end

-- The bus for rockets (`block`). Its taps are chests like any other: robots take from there what silos and ships ask for. They do not stand in for the taps of the second bus, whose stock decides what is built.
local function rockets_bus(st)
  -- (the one for fuel first, whether the other stands or not)
  local bare = not st.fuel_bus and not (st.D3 and st.D3.fueled)
  if st.cfg.block == false or st.block_t and not bare or not st.campus_t or game.tick % 600 >= st.cfg.plan_every or not (st.miles and st.miles.space) or not st.trips or not G.settled(st) or #st.queue > 160 and not bare then return end
  if not bare and Nuclear.due(st) then return end   -- (power first)
  if bare then st.fuel_bus = game.tick else st.block_t = game.tick end
  local d, n = D.block(st, bare and D.FUEL_BUS or nil), #st.units
  if not d then E.log{event = "block", step = "no ground"}; return end
  local bus = st.D
  st.D, st.D3, st.slots = d, bare and st.D3 or d, d.ports
  st.designs[#st.designs + 1] = d
  st.last = (st.last or #st.cfg.order) + 1
  st.stage = 2 * E.LATER + st.last
  local items = {}
  for item in pairs(d.taps) do items[#items + 1] = item end
  table.sort(items)
  for _, item in ipairs(items) do
    local t = d.taps[item]
    -- (Robots empty a storage chest before any passive one, and among passive ones always the nearest. These lie four hundred tiles further off than those of the second bus, where a trickle came in all the
    -- time: with seventeen structures at home and the ship to Aquilo waiting for its rockets, three hundred lay here for eight hundred thousand ticks, and every machine behind them stood full.)
    for _, e in ipairs(t.ents) do
      if e.tap and e.n == "passive-provider-chest" then e.n, e.sift, e.bar = "storage-chest", item, Workshop.BANK[item] or e.bar end
      e.tap, e.tapbelt = nil, nil
    end
    require_(st, t.lane, t.lane.load)
    add_tap(st, item)
  end
  st.D, st.stage = bus, nil
  power_up(st)
  E.log{event = "block", step = "drawn", rate = d.block, fuel = d.fueled, units = #st.units - n, short = d.short, dropped = d.dropped}
end
-- The second bus opens once the first one has reached its goal and the robots are free.
local function expand(st)
  if not st.D2 or st.campus_t then return end
  if st.hand and not st.lab_up or not st.miles.research or (st.cfg.campus_from == "mp4" and not st.miles.mp4) then return end
  -- upgrades go on for ever: they keep nobody from building on
  -- (an engineer does not wait for the last piece either: once all that is left of the order waits for the labs or for robots, or is only a handful, the
  -- next bus begins)
  local rest = 0
  local low_later = st.low and st.low >= E.LATER
  for _, id in ipairs(st.queue) do
    local u = st.units[id]
    if not st.hand then return end
    local wait = not (u.stage or u.base) or (u.stage or 0) >= E.LATER or u.kind == "road" or u.kind == "port" or u.kind == "retire"
    if not wait then
      for n in pairs(u.bom) do if K.locked(n) then wait = true; break end end
    end
    if not wait then
      for _, e in pairs(u.ents) do if e.recipe and K.locked(e.recipe) then wait = true; break end end
    end
    if not wait then
      for _ in pairs(u.ents) do rest = rest + 1 end
      if rest > 60 and not low_later then return end
    end
  end
  T.survey(E.surface())   -- the survey is not part of a save
  open_campus(st)
end
local function TILES(u) return u.bom["space-platform-foundation"] or u.bom["space-platform-starter-pack"] end
-- (Uranium is what ends a shortage of power: its mine stood four sixths finished from 1.30 to 1.95 million ticks, held back for want of two megawatts, and with it the reactors and the biolabs' uranium-235.)
local STEADY = {["uranium-mine"] = true, ["uranium-processing"] = true, ["uranium-acid"] = true, ["nuclear-cells"] = true, pile = true, biolab = true, ["bio-beacon"] = true, ["bio-mods"] = true, cargo = true, robots = true, hangar = true, solar = true, steam = true, port = true, retire = true, ["steam-mine"] = true}
-- Move pieces to the front of the queue together with everything they wait for: poles they hang from and roboports that reach them.
function promote(st, ids)
  local take = {}
  local function need(id)
    local u = st.units[id]
    if u.done or take[id] then return end
    take[id] = true
    u.first = true   -- whatever step it belongs to: boilers that waited for their turn cost one factory all of its power, for good
    for dep in pairs(u.deps or {}) do need(dep) end
    local post = u.frame and st.posts[u.frame]
    if post and not post.active and post.unit then need(post.unit) end
  end
  for _, id in ipairs(ids) do need(id) end
  local front, back = {}, {}
  for _, id in ipairs(st.queue) do if take[id] then front[#front + 1] = id else back[#back + 1] = id end end
  -- roboports first, nearest to the base first: they were drawn in that order
  table.sort(front, function(p, q)
    local a, b = st.units[p].kind == "port", st.units[q].kind == "port"
    if a ~= b then return a end
    return p < q
  end)
  for _, id in ipairs(back) do front[#front + 1] = id end
  st.queue = front
  st._qord = (st._qord or 0) + 1
end
-- While a robot-fed cell is emptied, the belt's tap holds back, so that the mall drinks the cell's chest first. The inserter looks at what the
-- network holds, as any inserter can.
local function hold_taps(st)
  if game.tick % 300 >= st.cfg.plan_every or not st.retire then return end
  st.holding = st.holding or {}
  for item, id in pairs(st.retire) do
    local u, t = st.units[id], st.designs[1].taps[item]
    local want = u.drain and u.placed and not u.done or false
    if want ~= (st.holding[item] or false) and t then
      for _, e in ipairs(t.ents) do if e.n == "fast-inserter" and e.e and e.e.valid then
        local c = e.e.get_or_create_control_behavior()
        c.connect_to_logistic_network = want
        if want then c.logistic_condition = {first_signal = {type = "item", name = item}, comparator = "<", constant = 150} end
        st.holding[item] = want
      end end
    end
  end
end
-- A smelter that burns nothing any more gets its second lane back: the last tile of its coal belt goes, the turn becomes a plain curve, and the engineer picks up the
-- coal that is left on the column (hand.lua). (An arm at the end of the column never got to see any: two tiles of ore lay before it for ever. Half of the ore stood behind
-- the coal, and when the drills on the other side had dug out their ground the line gave nothing at all.)
local function sweep(st)
  if not st.hand or game.tick % 1800 >= st.cfg.plan_every then return end
  for i = #(st.combs or {}), 1, -1 do
    local c, n = st.combs[i], 0
    for _, t in ipairs(c.tiles) do local x = E.surface().find_entity("transport-belt", t); n = n + (x and x.get_item_count("coal") or 0) end
    if n == 0 and st.units[c.after].done then table.remove(st.combs, i); E.log{event = "fires", what = c.key, why = "swept"} end
  end
  for key, L in pairs(st.designs[1].lines) do if L.coal and L.lit and not L.swept and L.drawn then
    local cold, any = true, false
    for _, u in ipairs(st.units) do if u.kind == key .. "-smelt" then
      cold = cold and u.done ~= nil
      for _, e in pairs(u.ents) do if e.want == "electric-furnace" then any = true; cold = cold and e.n == "electric-furnace" and not e.up end end
    end end
    for _, id in ipairs(st.active) do cold = cold and st.units[id].kind ~= "up-tier" end
    if cold and any then
      L.swept = true
      local F, last = L.smelt.F, (L.smelt.steel and 8 or 6) * L.drawn.chunk
      local tiles = {}
      for a = 2, 3 do local e = F:ent("transport-belt", a, -5); tiles[#tiles + 1] = {e.x, e.y} end
      for b = -5, last - 1 do local e = F:ent("transport-belt", 4, b); tiles[#tiles + 1] = {e.x, e.y} end
      local u = E.add(st, {kind = "clear", ents = {}, remove = {F:ent("transport-belt", 2, -4, 0)}})
      st.combs = st.combs or {}
      st.combs[#st.combs + 1] = {key = key, tiles = tiles, after = u.id, t = game.tick}
      E.log{event = "fires", what = key, why = "electric"}
      return
    end
  end end
end
-- Red circuits go to blue science first. Until robots are known nothing that is built takes any, and a chest that fills with four hundred of them kept the
-- packs that lead to robots waiting for half an hour: its arm is wired to the chest and stops at twenty.
-- Wire a consumer to its store once both stand. Stop filling a full chest, or start cracking when lubricant is plentiful.
local function stocked(st)
  for i = #(st.stocked or {}), 1, -1 do
    local a, b = st.stocked[i].e, st.stocked[i].box.e
    if a and a.valid and b and b.valid then
      local red = defines.wire_connector_id.circuit_red
      a.get_wire_connector(red, true).connect_to(b.get_wire_connector(red, true), false)
      local c, q = a.get_or_create_control_behavior(), st.stocked[i].stock
      c.circuit_enable_disable = true
      c.circuit_condition = {first_signal = {type = q.type or "item", name = q[1]}, comparator = q.comparator or "<", constant = q[2]}
      table.remove(st.stocked, i)
    end
  end
end
local function hold_back(st)
  if st.stocked and game.tick % 300 < st.cfg.plan_every then stocked(st) end
  if not st.hand or game.tick % 300 >= st.cfg.plan_every then return end
  -- Steel: half and half until blue science runs, whose engines are made of it; a thousand plates in chests kept it waiting for an hour once. Once the first crew of robots flies those
  -- who build have first pick, and what they leave goes on to the bus. (From the first blue pack on they had it: nine in ten machines for blue science stood without engines
  -- then, and engines without steel, on the way to those very robots.)
  local f = st.steel_fork
  local side = st.steel_side or "right"
  if f and st.crew_up and f.e and f.e.valid and f.e.splitter_output_priority ~= side then f.e.splitter_output_priority = side end
  local t = st.designs[1].taps["advanced-circuit"]
  local arm, box = t and t.drawn and t.ents[3].e, t and t.ents[4].e
  if not (arm and arm.valid and box and box.valid) then return end
  local want = K.locked("construction-robot") and (not st.hand or K.locked("electric-furnace"))
  if st.arm == arm.unit_number and st.arm_held == want then return end
  st.arm, st.arm_held = arm.unit_number, want
  local red = defines.wire_connector_id.circuit_red
  local a, b = arm.get_wire_connector(red, true), box.get_wire_connector(red, true)
  local c = arm.get_or_create_control_behavior()
  if want then
    a.connect_to(b, false)
    c.circuit_enable_disable = true
    c.circuit_condition = {first_signal = {type = "item", name = "advanced-circuit"}, comparator = "<", constant = 20}
  else c.circuit_enable_disable = false; a.disconnect_all() end
end
-- One more storage chest before the last one is full: robots with nowhere to put their load stop for good.
local function storage_room(st)
  if game.tick % 1800 >= st.cfg.plan_every or MRP.slow() == 1 and not st.robots_up or K.locked("storage-chest") then return end
  local free, n = E.room()
  if free > 16 or st.store and not st.units[st.store].done or n > 8 then return end
  local p = st.hand and st.ports[1] or st.base_port
  if not p then return end
  local e = E.spot(st, p.x, p.y, "storage-chest", 14)
  if not e then return end
  E.claim(st, {e})
  st.store = E.add(st, {kind = "store", ents = {e}, frame = "p0"}).id
  promote(st, {st.store})
end
-- Once robots fly and batteries are made, fields of solar panels take over from the boilers, two at a time while nothing else is to be built.
local function sunrise(st)
  local c = st.cfg.solar
  if not c or st.hand and not st.robots_up or (game.tick - st.t0) % 600 >= st.cfg.plan_every or not st.rested or game.tick - st.rested > 7200 or G.building(st) then return end
  -- a journey takes a hundred panels and accumulators
  for _, id in ipairs(st.queue) do if st.units[id].kind == "freight" then return end end
  if (st.planned.solar or 0) > (st.built.solar or 0) or (st.solar_planned or 0) >= min(c.most or 1e9, (c.share or 0) * (st.live_mw or 0)) then return end
  for _ = 1, 2 do Fleet.solar(st) end
end
local line_kind = {}
local function plan(st)
  local net = network()
  if not net and not st.hand then return end
  milestones(st)
  st.robots_out = not st.hand and MRP.slow() > 1 and net.available_construction_robots < 5
  if st.hand then Tiers.refresh(st); Tiers.upgrade(st) end
  E.track(st, finish)
  storage_room(st)
  hold_taps(st)
  study(st)
  expand(st); rockets_bus(st)
  S.tick(st, promote); S.grow(st, select(2, G.target(st)))
  PackBelt.tick(st)
  refill(st)
  more_oil(st)
  G.tick(st, function(key) return open_line(st, key) end, power_up)
  if st.hand and game.tick % 1200 < st.cfg.plan_every then E.strays(st) end
  if #st.dark > 0 then E.light(st) end
  CoalNet.tick(st, promote)
  sunrise(st)
  if net then depots(st, net); Fleet.robots(st, net, promote) end
  hold_back(st)
  sweep(st)
  Fleet.first(st, promote)
  Camp.tick(st, promote)
  Workshop.open(st, promote)
  -- the first crude oil teaches how to refine it: a pumpjack comes before the pipes it will need
  if st.hand and not st.jack_first and not K.locked("pumpjack") and K.locked("oil-refinery") then
    local ids = {}
    for _, id in ipairs(st.queue) do local u = st.units[id]; if u.kind == "jack" then ids[#ids + 1] = id; if u.bom.pumpjack then break end end end
    if #ids > 0 then
      st.jack_first = true
      promote(st, ids)
    end
  end
  -- The loop of the mall turns twice as fast as soon as there are red belts: every arm beside it sees twice as much go by, and cable, which takes copper off it and lays
  -- cable on it, is what tiles and circuits wait for.
  local loop = st.ring
  if loop and loop.on and not loop.fast and st.hand and game.tick % 600 < st.cfg.plan_every and not K.locked("fast-transport-belt") then
    loop.fast = true
    local list, n0 = {}, #st.units
    for _, id in ipairs(loop.units) do for _, e in pairs(st.units[id].ents) do if e.n == "transport-belt" then list[#list + 1] = {n = e.n, x = e.x, y = e.y, d = e.d, ent = e} end end end
    E.upgrade(st, "up-belts", list, {["transport-belt"] = "fast-transport-belt"})
    local new = {}
    for i = n0 + 1, #st.units do new[#new + 1] = i end
    if #new > 0 then promote(st, new) end
    E.log{event = "loop", step = "red", belts = #list, units = #new}
  end
  Ring.tick(st, MRP.set_requests)
  MRP.refresh(st)
  if st.hand then Workshop.tend(st, net, MRP.set_requests, MRP.standing) end
  -- a product with its own line is no longer made in the mall while its tap delivers
  for item, c in pairs(st.tap_belt) do if c.valid then
    -- a trickle is gone from the belt before anyone looks: what lies in the chest counts too
    -- (a full chest gives no more than what lies in it: the rest of a large order is the mall's to make)
    local chest = st.tap_chest[item]
    local inv = chest and chest.valid and chest.get_inventory(defines.inventory.chest)
    local full = inv and not inv.can_insert{name = item, count = 1}
    if c.get_transport_line(1).get_item_count(item) + c.get_transport_line(2).get_item_count(item) > 0
      or inv and inv.get_item_count(item) > 0 then st.tapped[item] = game.tick end
    if st.tapped[item] and game.tick - st.tapped[item] < 1200 and not full then st.rate[item] = st.cfg.tap_rate end
  end end
  -- (A rocket silo takes a hundred pipes, the row of parts stops at a hundred, and open blueprints had spoken for a few of those: what was missing counted as on
  -- its way, and three silos waited up to a hundred and twenty thousand ticks for ten pipes.)
  for _, q in ipairs(st.part_chest) do if q[2].valid then
    local n = q[2].get_inventory(defines.inventory.chest).get_item_count(q[1])
    if n > 0 then st.tapped[q[1]] = game.tick end
    if game.tick - (st.tapped[q[1]] or -1e9) < 1200 and n < (D.STOCK[q[1]] or 1e9) then st.rate[q[1]] = st.cfg.tap_rate end
  end end
  local stock = {}
  -- (an engineer counts every chest, those the robots see included; while it is on another planet only what robots reach is of any use)
  local alone = not st.hand or st.hand.away
  for _, c in pairs(net and alone and net.get_contents() or {}) do if c.quality == "normal" then stock[c.name] = c.count end end
  if not alone then for n, q in pairs(Hand.stock(st)) do stock[n] = (stock[n] or 0) + q end end
  st.stock_seen = stock
  if game.tick % 600 < st.cfg.plan_every then st.cargo = X.cargo(st) end
  Ahead.tick(st, function(run, item, n)
    local n0, ids = #st.units, {}
    counter(st, run, item, n)
    for i = n0 + 1, #st.units do ids[#ids + 1] = i end
    promote(st, ids)   -- (behind three thousand plates' worth of tiles nobody ever made the three chests)
  end)
  local left = {}
  for k, v in pairs(stock) do left[k] = max(0, v - (st.ghosted[k] or 0) - (st.pending[k] or 0) - (st.reserved[k] or 0) - (st.aside and st.aside[k] or 0)) end
  -- What the colonies order comes first and is set aside: the freighter waits for it, while belts can be swapped for better ones and solar fields put up
  -- at home any time.
  local order, lent = Liner.reserve(st, left)
  local needs, keep, held = {}, {}, nil
  -- a part lost on the way would leave its piece open for ever: after two minutes the mall makes it again
  local old, pair
  for _, id in ipairs(st.active) do
    local u = st.units[id]
    if game.tick - u.placed > 7200 then
      old = true
      if u.swap then for _, e in pairs(u.ents) do if not (e.e and e.e.valid) and e.n:find("underground") then pair = e.n end end end
    end
  end
  if old then
    local group = {}
    -- one robot swaps both ends of an underground belt and takes both parts from one chest. Two single leftovers in different
    -- chests never do, so another pair is made
    if pair then group[1] = {pair, 2} end
    -- (only parts of those pieces: a pipe that lay about for ever had a second rocket silo made while a robot was on its way with the first)
    for n, q in pairs(st.lost) do if (stock[n] or 0) < q then group[#group + 1] = {n, q - (stock[n] or 0)} end end
    if #group > 0 then needs[1] = group end
  end
  -- packs for the first labs come after the pieces of the opening that can be built, and before everything else
  local idle_packs
  local packs = Pilot.tend(st, MRP.set_requests, st.hand and st.cfg.scratch.packs or ceil(12 * MRP.slow()))
  -- what the workshop works up besides plates the mall makes
  for _, b in ipairs(st.benches or {}) do if b.cap then
    local group = {}
    for _, q in ipairs(b.fill) do local lack = q.lack or q.due; if lack and not q.item:find("%-plate$") then group[#group + 1] = {q.item, lack} end end
    if #group > 0 then needs[#needs + 1] = group end
  end end
  if packs and #st.queue == 0 then needs[#needs + 1] = packs; packs = nil end
  if st.orbit_lack then local group = {}; for n, q in pairs(st.orbit_lack) do group[#group + 1] = {n, q} end; table.insert(needs, 1, group) end
  measure(st)
  -- machines that stand idle now will run later: hold back at the usual share of everything switched on, whatever flows today
  if #st.queue == 0 then st.settled = true end
  st.live_mw = max(live(st), (st.hand and 0 or 5) + (st.settled and st.cfg.duty_late or st.cfg.duty) * (st.full_mw or 0))
  -- (With the buses for rockets there is more counted than used, 266 megawatts for 170 to 245: their machines rest on full belts. They alone were let through at first, up to a quarter more; that put the sum
  -- above the ceiling of everything else, and four biolabs lay in a chest from 2.54 to 2.97 million ticks.)
  local seen, cap = 0, generation(st) * st.cfg.power_ceiling * ((st.fuel_bus or st.block_t) and 1.25 or 1)
  -- pieces that wait for the labs let others pass, but only those of the next step: the further ahead robots build, the later the
  -- first step is done. The reach grows while there is nothing left to study, since then the way to the next pack lies further back.
  local wall, clear
  local ahead = st.cfg.ahead + (st.pilot and not st.pilot.chest and 0 or floor((game.tick - (st.learn_t or st.t0)) / 3600))
  local window = st.cfg.window_units
  if st.hand then local w = st.cfg.scratch.window; window = st.queue[1] and (st.units[st.queue[1]].stage or 0) == 0 and w[1] or w[2] end
  -- With parts lying about, an engineer loads up for many pieces and stays out: beyond the window whatever takes less than half of what is there
  -- may be put down as well.
  local bulk = st.hand and #st.active - Fleet.beyond(st) < st.cfg.scratch.bulk
  -- One engineer, one thing at a time: the step in front gets every part, every trip and all of the mall until each of its pieces is on the way. What a
  -- finished line makes builds the next one faster than ten lines that are half done.
  local front
  -- (the first twenty robots reach no further than the mall: the engineer is still who builds)
  if st.hand and st.robots_up and not st.crew_up and net and game.tick % 300 < st.cfg.plan_every then
    local n = 0
    for _, p in pairs(st.posts) do if p.active then n = n + 1 end end
    st.crew_up = n >= 4 and net.all_construction_robots >= 30 or nil
    if st.crew_up then E.log{event = "robots", name = "crew", want = net.all_construction_robots, ports = n} end
  end
  local units, queue, active = st.units, st.queue, st.active
  local qn, an = #queue, #active
  local age = storage.age or 0
  local bare_q
  if st.hand then
    local qkey = qn .. ":" .. #units .. ":" .. age .. ":" .. (st.tier_sig or "") .. ":" .. (st.built.retire or 0) .. ":" .. (st._done_v or 0) .. ":" .. (st._qord or 0)
    if st._fq_key ~= qkey then
      local fq_front, fq_labs
      local fq_steps, fq_cargo, fq_bare = {}, {}, {}
      local do_focus = st.cfg.scratch.focus
      for i = 1, qn do
        local u = units[queue[i]]
        local ukind = u.kind
        local lk = line_kind[ukind]
        if lk == nil then lk = ukind:match("^(.*)%-belt$") or ukind:match("^(.*)%-mine$") or false; line_kind[ukind] = lk end
        if lk then local s0 = u.stage or 0; local cur = fq_bare[lk]; if not cur or s0 < cur then fq_bare[lk] = s0 end end
        if do_focus and (u.stage or u.base) and ukind ~= "retire" and ukind ~= "clear" and ukind ~= "up-tier" and ukind ~= "store" then
          local k = u.k
          local open, asleep
          if k and k[1] == age then open, asleep = k[2], k[3] else open, asleep = K.piece(u) end
          local after = u.after
          local has_after = after and next(after) ~= nil
          if has_after then for d in pairs(after) do local done = units[d].done; asleep = asleep or not done; open = open and done end end
          local ustage = u.stage or 0
          if asleep and not has_after then if not fq_labs or ustage < fq_labs then fq_labs = ustage end end
          local tiles = ukind == "cargo" and TILES(u)
          if open and tiles then fq_cargo[ustage] = true end
          if ukind == "cargo" and not tiles then
          elseif ukind == "road" then
          elseif open then if not fq_front or ustage < fq_front then fq_front = ustage end; fq_steps[ustage] = true
          elseif not has_after then if not fq_labs or ustage < fq_labs then fq_labs = ustage end end
        end
      end
      st._fq_key, st._fq_front, st._fq_labs, st._fq_steps, st._fq_cargo, st._fq_bare = qkey, fq_front, fq_labs, fq_steps, fq_cargo, fq_bare
    end
    bare_q = st._fq_bare
  end
  if st.hand and st.cfg.scratch.focus then
    front = st._fq_front
    local labs = st._fq_labs
    local steps, cargo = st._fq_steps, st._fq_cargo
    local extra_steps
    -- A step is in front until it stands, not until its last piece is ordered: only what works helps to build the next one. A handful of pieces at the far
    -- end holds nobody up.
    local space_busy = (st.orbit and st.orbit.step ~= "run")
      or (st.ship and st.ship.step ~= "ready" and not (st.hand and st.hand.away))
      or (st.wanting and game.tick - st.wanting < 1200)
    local post_silo = st.crew_up and st.silo and st.silo.valid and not space_busy
    if st.cfg.scratch.strict then
      local open = {}
      for i = 1, an do local u = units[active[i]]; if (u.stage or u.base) and u.kind ~= "retire" and u.kind ~= "clear" and u.kind ~= "road" then local sg = u.stage or 0; open[sg] = (open[sg] or 0) + (u.open or 1) end end
      local rest_lim = post_silo and st.cfg.scratch.rest * 3 or st.cfg.scratch.rest
      for i, n in pairs(open) do if n > rest_lim then extra_steps = extra_steps or {}; extra_steps[i] = true; front = min(front or 1e9, i) end end
    end
    -- Packs made by hand are the dearest thing of all: they wait until a step close by cannot go on without the labs.
    -- (unless plates lie about in heaps: then an idle mall makes some, after everything else. With the labs kept busy by hand instead, two hundred packs were made by tick 240,000,
    -- a third less was built by 340,000, and robots came up to a hundred thousand ticks later)
    if packs and front and (labs or 1e9) > front + 2 then
      if (left["iron-plate"] or 0) > (st.ring and 400 or 1200) and (left["copper-plate"] or 0) > 300 then idle_packs = packs end
      packs = nil
    end
    st.labs_for = labs
    -- (The first base has an order of its own. Once it stands, a furnace of it that is put back somewhere is no reason to begin eighty things at once.)
    if front == 0 then
      front = nil
      if st.stepped then
        for i in pairs(steps) do if i > 0 then front = min(front or 1e9, i) end end
        if extra_steps then for i in pairs(extra_steps) do if i > 0 then front = min(front or 1e9, i) end end end
      end
    elseif front and front >= 10 then st.stepped = true end   -- (circuits by belt: by then the hand-fed base has done its work)
    -- Nothing of the step in front could be started for two minutes: one part is missing, and the next step need not wait for it. After two more the one
    -- after that joins in.
    if front ~= st.low then st.low, st.front_t = front, game.tick end
    local more = front and floor((game.tick - st.front_t) / 7200) + (post_silo and 2 or 0) or 0
    -- One thing at a time is for hard times: parts that go into a second building are missing in the first. With plates, gears and circuits to spare nothing is
    -- taken away from anybody, and the walk to the last pole of one step can set the first ones of the next.
    if front and st.lab_up then
      local lean = false
      for _, n in ipairs{"iron-plate", "copper-plate", "steel-plate", "iron-gear-wheel", "electronic-circuit"} do
        lean = lean or not K.locked(n) and (st.short and st.short[n] or 0) > 0 or (left[n] or 0) < 100 and (n ~= "steel-plate" or st.tapped[n] ~= nil)
      end
      if not lean then more = more + (st.cfg.scratch.ease or 0) end
    end
    -- What goes up with the rocket is a step like any other, only that it is waited for: five thousand plates of steel for the last tiles took three times as long
    -- when everything after them was begun meanwhile.
    if cargo[front] and game.tick - st.front_t < 36000 then more = 0 end
    if more > 0 then
      local next_, seen_s = {}, {}
      local cross = post_silo and more >= 5
      for i in pairs(steps) do if i > front and (i < E.LATER or front >= E.LATER or cross) then seen_s[i] = true; next_[#next_ + 1] = i end end
      if extra_steps then for i in pairs(extra_steps) do if i > front and not seen_s[i] and (i < E.LATER or front >= E.LATER or cross) then next_[#next_ + 1] = i end end end
      table.sort(next_)
      front = next_[min(more, #next_, post_silo and 5 or 3)] or front   -- (never more than that: a dozen things begun at once is how it all came to a stop)
    end
    -- wood for all the poles of this step and the next: one walk to the trees
    if front and K.locked("medium-electric-pole") then
      local sticks = 0
      for i = 1, qn do local u = units[queue[i]]; if (u.stage or 0) <= front + 1 and u.kind ~= "road" then sticks = sticks + (u.bom["small-electric-pole"] or 0) end end
      st.sticks = sticks - (left["small-electric-pole"] or 0)
    else st.sticks = nil end
  end
  st.front = front
  local hang
  if front then
    local hkey = qn .. ":" .. #units .. ":" .. front .. ":" .. (st._done_v or 0) .. ":" .. (st._qord or 0)
    if st._hang_key == hkey then
      hang = st._hang
    else
      hang = {}
      local function pull(id) local deps = units[id].deps; if deps then for d in pairs(deps) do if not units[d].done and not hang[d] then hang[d] = true; pull(d) end end end end
      for i = 1, qn do local id = queue[i]; local u = units[id]; if u.deps and (u.stage or 0) <= front and u.kind ~= "road" then pull(id) end end
      st._hang_key, st._hang = hkey, hang
    end
  else
    hang = {}
  end
  -- for the log: the steps of the order that stand
  if game.tick % 600 < st.cfg.plan_every then
    st.steps = st.steps or {}
    local su = st._step_units
    if not su then
      su = {}
      for i = 1, #st.units do local u = st.units[i]; if u.stage and not st.steps[u.stage] then su[#su + 1] = i end end
      st._step_units, st._step_seen = su, #st.units
    elseif (st._step_seen or 0) < #st.units then
      for i = (st._step_seen or 0) + 1, #st.units do local u = st.units[i]; if u.stage and not st.steps[u.stage] then su[#su + 1] = i end end
      st._step_seen = #st.units
    end
    local open, last, has, rem = {}, 0, {}, {}
    for _, id in ipairs(su) do
      local u = st.units[id]
      local sg = u.stage
      if sg and not st.steps[sg] then
        last = max(last, sg); has[sg] = true
        if not u.done then open[sg] = true; rem[#rem + 1] = id end
      end
    end
    for i = 1, last do if has[i] and not open[i] and not st.steps[i] then st.steps[i] = game.tick; local o = st.cfg.order[i]; E.log{event = "step", step = i, what = o and o[1] .. " " .. tostring(o[2])} end end
    st._step_units = rem
  end
  -- An idle mall works ahead of the window, so that a trip starts with full pockets. Only from plates nobody nearer is waiting for; and while the
  -- build waits for the labs only with gears and circuits to spare, which otherwise come out of green science.
  local plenty = not st.lab_up and st.cfg.scratch.strict or st.study_why ~= "build" or (left["iron-gear-wheel"] or 0) > 150 and (left["electronic-circuit"] or 0) > 150
  local later, looked, look = {}, 0, st.hand and (st.lab_up or st.cfg.scratch.strict and front) and plenty and (left["iron-plate"] or 0) > 300 and st.cfg.scratch.look or 0
  -- A rocket or two wait for their load, and with them everybody who wants to leave: what was put off until there is time, solar fields and furnaces that burn
  -- no more coal take none of it. (Batteries, steel and red circuits went into those, and the first kit was a hundred thousand ticks late.)
  local pressed = st.hand and st.wanting and game.tick - st.wanting < 1200
  -- (the same from the day the labs know the silo until the first platform is ordered: its thousand plates of steel and the twelve hundred for the first pack went into furnaces and
  -- solar fields as well. Held back until the platform works it gained nothing more)
  local eager = pressed or st.hand and st.orbit and st.orbit.step == "cargo" and not st.orbits and not K.locked("rocket-fuel")
  local function yields(u)
    -- (never what makes electricity — or any promoted dependency such as water/port/road — while blocks are held back for want of power)
    if st.held_t and (u.first or u.kind:find("^steam") or u.kind == "water") then return false end
    return eager and ((u.stage or 0) >= E.LATER or u.kind == "solar" and not st.held_t or u.kind == "up-prod" or u.kind == "up-tier" and u.bom["electric-furnace"]) and true or false
  end
  local spill = front and st.cfg.scratch.spill and game.tick - (st.front_t or 0) > st.cfg.scratch.spill
  -- Electric furnaces are the dearest part of a line, and without its belts they do nothing. (Fifty-six stood in the second factory without a piece of ore, with
  -- six hundred plates of steel in them, while blue science waited a hundred thousand ticks for steel.)
  local bare = {}
  if st.hand then
    if bare_q then for k, v in pairs(bare_q) do bare[k] = v end end
    for i = 1, an do
      local u = units[active[i]]
      local key = line_kind[u.kind]
      if key == nil then key = u.kind:match("^(.*)%-belt$") or u.kind:match("^(.*)%-mine$") or false; line_kind[u.kind] = key end
      if key then local s0 = u.stage or 0; local cur = bare[key]; if not cur or s0 < cur then bare[key] = s0 end end
    end
  end
  local kept_base = not st.hand and not st.tapped["advanced-circuit"] and not K.locked("passive-provider-chest") and st.vital_open or 0
  local hand_away = st.hand and st.hand.away
  local later_utility = X.first_silo(st)
  local gone = Fleet.beyond(st)   -- (what robots cannot reach takes nobody's place)
  local space_busy_open = (st.orbit and st.orbit.step ~= "run")
    or (st.ship and st.ship.step ~= "ready" and not (st.hand and st.hand.away))
    or pressed
  local post_silo_open = st.crew_up and st.silo and st.silo.valid and not space_busy_open
  local bulk_cap = st.hand and (post_silo_open and max(st.cfg.scratch.bulk, 120) or st.cfg.scratch.bulk) or 0
  local open_cap = st.hand and (front and bulk_cap or (post_silo_open and max(st.cfg.scratch.open, 40) or st.cfg.scratch.open)) or 0
  local silo_valid = st.silo and st.silo.valid or false
  local orbit_step = st.orbit and st.orbit.step
  local lab_or_bench = st.lab_up or st.gen_bench
  local strict_focus = st.hand and st.cfg.scratch.strict and front
  local function is_rich(u, ustage)
    if bulk and #active - gone < bulk_cap and not (wall and ustage > wall + ahead) and (ustage > 0 or lab_or_bench) and next(u.bom) then
      for n, q in pairs(u.bom) do if (left[n] or 0) < 2 * q + 4 then return false end end
      return true
    end
    return false
  end
  local use_cand = front and (not spill or #active - gone >= 6)
  local cand_ids
  if use_cand then
    local ckey = (st._hang_key or "") .. ":" .. look
    if st._cand_key == ckey then
      cand_ids = st._cand_ids
    else
      cand_ids = {}
      local n_all, n_near = 0, 0
      for i = 1, qn do
        local id = queue[i]
        local u = units[id]
        local ustage = u.stage or 0
        local ukind = u.kind
        if (ustage <= front and ukind ~= "road") or ukind == "cargo" or ukind == "freight" or hang[id] or u.first then
          cand_ids[#cand_ids + 1] = id
        elseif look > 0 and (n_all < look or (ustage <= front + 1 and n_near < look)) then
          cand_ids[#cand_ids + 1] = id
          n_all = n_all + 1
          if ustage <= front + 1 then n_near = n_near + 1 end
        end
      end
      st._cand_key, st._cand_ids = ckey, cand_ids
    end
  end
  local loop_list = cand_ids or queue
  local loop_n = #loop_list
  local placed_ids
  for i = 1, loop_n do
    local id = loop_list[i]
    local u = units[id]
    local ustage = u.stage or 0
    local ukind = u.kind
    local rich = false
    local near
    if front then
      near = ustage <= front and ukind ~= "road"
        or ukind == "cargo" and silo_valid and (not TILES(u) or not u.own and orbit_step ~= "cargo") and (not u.own or orbit_step == "run")
        or hang[id] or u.first or false
      if not near and ukind ~= "road" and spill and #active - gone < 6 then
        rich = is_rich(u, ustage)
        near = rich
      end
    else
      near = seen < window
      if not near then
        rich = is_rich(u, ustage)
        near = rich
      end
    end
    if near and eager and yields(u) then near = false end
    if not near and ukind ~= "freight" or wall and not front and ustage > wall + ahead then
      if looked < look and not wall and not pressed and not (strict_focus and ustage > front + 1) then
        looked = looked + 1
        for n, q in pairs(u.bom) do if not K.locked(n) then later[n] = (later[n] or 0) + q end end
      end
    else
      -- Compute `rich` for the active-cap bypass below only if `near` was true without having evaluated `rich` yet
      if st.hand and not rich and #active >= open_cap and not u.vital and not u.poles then rich = is_rich(u, ustage) end
      local ready = st.hand and true or not u.frame or not st.posts[u.frame] or st.posts[u.frame].active
      -- (robots need the pole before the roboport; an engineer sets a whole line of poles on one walk)
      if u.deps then for id2 in pairs(u.deps) do local v = units[id2]; if not v.done and not (st.hand and not hand_away and v.placed) then ready = false; break end end end
      local ok = true
      -- a start that has yet to learn about chests spends them strictly in order: the build is laid out to come by with what there is
      local kept = not u.vital and kept_base or 0
      local barred = false   -- a part nobody knows how to make yet: the piece waits for the labs and keeps no other one waiting
      if lent and ukind == "freight" then Liner.borrow(lent, left, u.bom) end
      -- (a thousand plates for the freighter never lie ready at once: the engineer sets out with four hundred and collects the rest)
      for n, q in pairs(u.bom) do
        local u_avail = max(0, (left[n] or 0) - (n == "passive-provider-chest" and kept or 0))
        if u_avail < (ukind == "freight" and q > 400 and 0.4 * q or q) then ok = false; barred = barred or K.locked(n) end
      end
      if not u.poles and not barred then seen = seen + 1 end
      -- out of chests nobody can make yet: those of the robot-fed cells come back now
      if st.retire and MRP.slow() > 1 and not st.tapped["advanced-circuit"] and (u.bom["passive-provider-chest"] or 0) > max(0, (left["passive-provider-chest"] or 0) - kept) then
        for _, id2 in pairs(st.retire) do local r = units[id2]; if r.placed then r.urgent = r.urgent or game.tick end end
      end
      -- (an engineer makes them by hand, one thing after another: they come right after the next piece)
      if packs and (ustage > 0 or st.hand and #needs >= 1) then needs[#needs + 1] = packs; packs = nil end
      -- (roboports have time: before the first robots nothing waits for the poles they will hang from)
      if barred and ukind == "road" and st.hand and not st.crew_up then
      elseif barred then
        wall = wall or ustage
        -- what nobody can make again is kept for the first piece that needs it
        for n, q in pairs(u.bom) do if K.locked(n) then left[n] = max(0, (left[n] or 0) - q) end end
      end
      if u.after then for id2 in pairs(u.after) do
        local r = units[id2]
        if not r.done then ready = false; clear = clear or id2; r.urgent = r.urgent or game.tick end
      end end
      local berth = ukind == "freight" and X.free_silo(st)
      if ukind == "freight" and not berth then ready = false end
      if ukind == "burn" and ustage >= E.LATER and ok and not u.poles and not hang[id] and not u.first and not surplus(st) then ready = false end
      if u.bom["electric-furnace"] and (bare[ukind:match("^(.*)%-smelt$") or ""] or 1e9) <= ustage then ready = false end
      if ok and later_utility and ukind:find("^c%-utility") then ready = false end
      if ukind == "retire" and game.tick - (st.tapped[u.tag] or -1e9) > 1200 then ready = false end
      if u.mw > 0.2 and not STEADY[ukind] and st.live_mw + u.mw > cap and u.mw > 0.2 and game.tick - st.t0 > 5400 then ready = false; held = held or i end
      -- with every robot out, one more open piece only holds up those before it
      if (st.robots_out and #active - gone >= st.cfg.crew or st.hand and #active - gone >= open_cap and not rich) and not u.vital and not u.poles then ready = false end
      if ok and ready and not Fleet.can_open(st, u, rich and bulk_cap or open_cap) then ready = false end
      if ok and ready then
        st.live_mw = st.live_mw + u.mw
        st.full_mw = (st.full_mw or 0) + u.mw
        if u.mw > 0 then st.fresh[#st.fresh + 1] = {game.tick, u.mw} end
        if berth then X.berth(st, u, berth) end
        E.place(st, u)
        placed_ids = placed_ids or {}; placed_ids[id] = true
        if front and ustage <= st.low then st.front_t = game.tick end
        if u.vital then st.vital_open = st.vital_open - 1 end
        for n, q in pairs(u.bom) do left[n] = max(0, left[n] - q) end
      else
        -- (a load that waits for the labs takes parts from nobody: nothing at home has to stand still for it)
        if u.kind == "freight" and not ok and not barred then st.wanting = game.tick end
        -- a line that has its ore and its belts and only waits for furnaces: tiers.lua swaps no old ones meanwhile
        if ready and not ok and st.hand and u.kind ~= "up-tier" and (u.bom["electric-furnace"] or 0) > max(0, left["electric-furnace"] or 0) then
          u.cold = u.cold or game.tick
          if game.tick - u.cold > 6000 then st.cold = game.tick end
        end
        local group = {}
        if not barred then for n, q in pairs(u.bom) do
          local u_avail = max(0, (left[n] or 0) - (n == "passive-provider-chest" and kept or 0))
          local have = min(u_avail, q)
          if have > 0 then left[n] = left[n] - have end
          if q > have then group[#group + 1] = {n, q - have} end
        end end
        if #group > 0 then needs[#needs + 1] = group end
      end
    end
  end
  if placed_ids then
    for i = 1, qn do local id = queue[i]; if not placed_ids[id] then keep[#keep + 1] = id end end
    st.queue = keep
  end
  if packs or idle_packs then needs[#needs + 1] = packs or idle_packs end
  if #order > 0 then table.insert(needs, 1, order) end
  -- (what makes every walk shorter comes before stores for later steps, tiles and cargo. Behind them, and with two hundred and fifty plates of steel in the chests as a condition, not one
  -- piece of it was made in two hundred thousand ticks, and three engineers of six flew to the first planet without)
  if st.hand and not pressed and st.hand.gear_want then needs[#needs + 1] = st.hand.gear_want end
  if next(later) then
    local names = {}
    for n in pairs(later) do names[#names + 1] = n end
    table.sort(names)
    for _, n in ipairs(names) do
      local lack = min(later[n], n == "transport-belt" and 400 or prototypes.item[n].stack_size) - (left[n] or 0)
      if lack > 0 then needs[#needs + 1] = {{n, lack}} end
    end
  end
  local tiles = st.hand and not pressed and Ahead.order(st, left)
  if tiles then needs[#needs + 1] = tiles end
  -- (and what flies next, from machines nobody else needs)
  if st.hand and st.cargo and #st.cargo > 0 then needs[#needs + 1] = st.cargo end
  if st.hand and st.cfg.biolabs and game.tick % 300 < st.cfg.plan_every then Biolabs.plan(st, needs, left, pressed) end
  if st.hand and st.cfg.biolabs then Biolabs.gear(st, needs, left) end
  st.held = held
  if clear and not st.units[clear].placed and game.tick - (st.cleared or -1e9) > 1800 then st.cleared = game.tick; promote(st, {clear}) end
  st.wall = wall and {wall, ahead}
  -- (for the log: less than half of what is wanted. Coal is dug with electricity, so this does not mend itself)
  local dark = st.lab_up and generation(st) < 0.5 * (st.use_mw or 0) or false
  if dark ~= (st.blackout or false) then st.blackout = dark; E.log{event = "blackout", on = dark, gen = st.gen, use = st.use_mw} end
  -- short of power: everything the next boilers need moves to the front
  -- pieces that keep waiting for power would fill the whole window: the next boilers then go first
  st.held_t = held and (st.held_t or game.tick) or nil
  local tight = st.held_t and game.tick - st.held_t > 1200
  -- (in a new game before it comes to that: a module takes ten to twenty thousand ticks to stand, and until then nothing else is begun)
  local soon = st.hand and st.lab_up and st.live_mw > 0.72 * generation(st)
  st.thin = st.hand and (held or soon) and true or nil
  if (held and tight or soon) and game.tick - (st.promoted or -1e9) > 1800 then
    st.promoted = game.tick
    local first, on_way, sunny = {}, false, 0
    for _, id in ipairs(st.active) do if st.units[id].kind == "solar" then sunny = sunny + 1 end end
    if sunny >= 10 then on_way = true end
    if not held then for _, id in ipairs(st.active) do if st.units[id].kind:find("^steam") then on_way = true end end end
    for _, id in ipairs(st.queue) do
      local k = st.units[id].kind
      if k:find("^steam") or k == "water" then first[#first + 1] = id; if k == "steam" then promote(st, first); on_way = true; break end end
      -- (ten fields in line are enough even then: without a limit five more were drawn every half minute, five hundred of them in one game, and they asked for all the steel)
      if k == "solar" then sunny = sunny + 1; if sunny >= 10 or not (st.hand and held and game.tick - st.held_t > 6000) then on_way = true end end
    end
    -- everything drawn already stands and it is still not enough: another steam module, or five more fields of panels
    if not on_way then
      local n0 = #st.units
      if not add_steam(st, true) then for _ = 1, 5 do if not Fleet.solar(st) then break end end end
      local ids = {}
      for i = n0 + 1, #st.units do ids[#ids + 1] = i end
      if #ids > 0 then promote(st, ids) end
    end
  end
  -- nothing placed for two minutes: what the first unbarred piece in line waits for may stand further back than the window reaches
  if #st.active > 0 or #st.queue == 0 then st.moved = game.tick end
  if game.tick - (st.moved or game.tick) > 7200 then
    st.moved = game.tick
    local pick
    for _, id in ipairs(st.queue) do
      local u, locked = st.units[id], false
      for n in pairs(u.bom) do if K.locked(n) then locked = true; break end end
      if not locked then pick = id; break end
    end
    if pick then promote(st, {pick}) end
  end
  MRP.plan(st, needs, left)
  -- Mall demand comes in bursts, so only a lasting want counts. What idle mall machines wait for is smoothed over about two
  -- minutes; when one material holds up most of an idle mall, the next piece of the area that makes it is built first.
  local votes, all = {}, 0
  for _, ing in pairs(st.why or {}) do votes[ing] = (votes[ing] or 0) + 1; all = all + 1 end
  local machines = 0
  for _, p in pairs(st.pairs) do for s = 1, 2 do if p[s] then machines = machines + 1 end end end
  local slack = machines > 0 and (st.idle or 0) / machines or 0
  for ing in pairs(votes) do st.lack[ing] = st.lack[ing] or 0 end
  for ing, q in pairs(st.lack) do st.lack[ing] = q + ((all > 0 and slack > 0.3 and (votes[ing] or 0) / all or 0) - q) * 0.01 end
  if game.tick - (st.pull_t or 0) > 1800 and game.tick - st.t0 > 20000 then
    local worst, w
    for item, q in pairs(st.lack) do if q > st.cfg.pull_at and (not w or q > w) then worst, w = item, q end end
    if worst then
      st.pull_t = game.tick
      local chunk
      for _, id in ipairs(st.queue) do local u = st.units[id]; if u.gives == worst and u.chunk and not chunk then chunk = u.chunk end end
      if chunk then
        local front, back = {}, {}
        for _, id in ipairs(st.queue) do if st.units[id].chunk == chunk then front[#front + 1] = id else back[#back + 1] = id end end
        for _, id in ipairs(back) do front[#front + 1] = id end
        st.queue = front
        st._qord = (st._qord or 0) + 1
        st.pulls[worst] = (st.pulls[worst] or 0) + 1
      end
    end
  end
  -- loose rocks supply the first stone, long before a quarry pays off
  if st.hand then
    if not st.hand.away and st.hand.c.valid then Hand.plan(st) end
    if st.hand.more then
      st.hand.more = nil
      local n0 = #st.units
      if not st.more or st.units[st.more].done then Starter.store(st) end
      if #st.units > n0 then st.more = #st.units; promote(st, {st.more}) end
    end
  elseif st.short and (st.short.stone or 0) > 0 and not st.tapped.stone and game.tick > (st.rock_t or 0) then
    st.rock_t = game.tick + 900
    local n = 0
    for _, q in ipairs(st.ports) do
      if n < 4 then for _, r in pairs(E.surface().find_entities_filtered{type = "simple-entity", position = {q.x, q.y}, radius = 50}) do
        if n < 4 and not r.to_be_deconstructed() and r.prototype.mineable_properties.minable and r.order_deconstruction(E.force()) then n = n + 1 end
      end end
    end
  end
end

local WATCH = {"iron-gear-wheel", "iron-plate", "copper-plate", "steel-plate", "stone-brick", "coal", "plastic-bar", "electronic-circuit", "advanced-circuit",
  "automation-science-pack", "logistic-science-pack", "chemical-science-pack", "production-science-pack", "military-science-pack", "utility-science-pack",
  "processing-unit", "low-density-structure", "flying-robot-frame", "battery", "electric-engine-unit", "solid-fuel", "rocket-fuel"}
-- What the machines behind every rocket are doing, by state: how many work, and what the others wait for.
local ROCKET = {fuel = "c-rocketfuel/rocket-fuel", structure = "c-structure/low-density-structure", chip = "c-processing/processing-unit"}
local function rocketry(st)
  if not (st.silo and st.silo.valid and st.areas) then return nil end
  local names, out = {}, {}
  for k, v in pairs(defines.entity_status) do names[v] = k end
  local function count(l, m) if m and m.valid then local s = names[m.status] or "?"; l[s] = (l[s] or 0) + 1 end end
  for k, key in pairs(ROCKET) do
    local a, l = st.areas[key], {}
    for _, r in ipairs(a and a.work or {}) do count(l, r.e) end
    if next(l) then out[k] = l end
  end
  local solid = {}
  for _, u in ipairs(st.units) do if u.done and u.kind == "c-fuel" then for _, e in pairs(u.ents) do if e.recipe and e.e and e.e.valid then
    local s = solid[e.recipe] or {}; solid[e.recipe] = s; count(s, e.e)
  end end end end
  out.solid = next(solid) and solid or nil
  return out
end
local function report(st)
  local net = network()
  local stats = E.force().get_item_production_statistics(storage.world or "nauvis")
  local made, stock = {}, {}
  for _, n in pairs(WATCH) do st.base[n] = st.base[n] or stats.get_input_count(n); made[n] = stats.get_input_count(n) - st.base[n] end
  for _, n in pairs{"iron-plate", "copper-plate", "steel-plate", "stone-brick", "electronic-circuit", "electric-mining-drill", "inserter", "electric-furnace", "iron-gear-wheel", "transport-belt", "passive-provider-chest", "medium-electric-pole", "fast-inserter"} do stock[n] = (st.stock_seen or {})[n] end
  local head = {}
  -- (while one step is built at a time, the first pieces of that step)
  local line = {}
  for _, id in ipairs(st.queue) do local u = st.units[id]; if #line < 5 and (not st.front or (u.stage or 0) == st.front and u.kind ~= "road") then line[#line + 1] = id end end
  for i = 1, #line do
    local u = st.units[line[i]]
    local why = u.frame and not (st.posts[u.frame] or {active = true}).active and "port" or nil
    if #st.active == 0 and u.deps then
      for d in pairs(u.deps) do local v = st.units[d]; if not v.done then why = (why and why .. "+" or "") .. "dep:" .. v.kind .. "#" .. d .. (v.placed and "p" or "q"); break end end
    end
    if #st.active == 0 and u.after then
      for d in pairs(u.after) do local v = st.units[d]; if not v.done then why = (why and why .. "+" or "") .. "after:" .. v.kind .. "#" .. d; break end end
    end
    head[i] = {u.kind, why, u.bom}
  end
  if st.cfg.probe then
    local o = {}
    for _, n in pairs{"boiler", "steam-engine", "offshore-pump", "electric-mining-drill", "electric-furnace", "assembling-machine-2", "roboport"} do
      for _, e in pairs(E.surface().find_entities_filtered{name = n, force = "player"}) do
        local s = "?"
        for k, v in pairs(defines.entity_status) do if v == e.status then s = k end end
        o[n .. " " .. s] = (o[n .. " " .. s] or 0) + 1
      end
    end
    local b = E.surface().find_entities_filtered{name = "boiler", force = "player", limit = 1}[1]
    if b then o.water = b.get_fluid_contents(); o.fuel = b.get_fuel_inventory().get_contents(); o.at = b.position end
    local nets = {}
    for _, e in pairs(E.surface().find_entities_filtered{force = "player", type = {"electric-pole", "generator", "electric-energy-interface"}}) do
      local id = tostring(e.electric_network_id or "none")
      local q = nets[id] or {at = {e.position.x, e.position.y}}; nets[id] = q
      q[e.name] = (q[e.name] or 0) + 1
      if st.cfg.probe == 2 then q.list = q.list or {}; q.list[#q.list + 1] = {e.name, e.position.x, e.position.y} end
    end
    o.nets = nets
    for _, e in pairs(E.surface().find_entities_filtered{name = "chemical-plant", force = "player"}) do
      local r = e.get_recipe()
      if r and r.name == "sulfur" then
        o.sulfur = {at = e.position, d = e.direction, fluids = e.get_fluid_contents(), boxes = {}}
        for i = 1, e.fluids_count do o.sulfur.boxes[i] = {i, e.get_fluid(i) or "empty", e.has_fluid_segment(i) and tostring(e.get_fluid_segment_id(i)) or "alone"} end
        for _, n in pairs(E.surface().find_entities_filtered{area = {{e.position.x - 4, e.position.y - 4}, {e.position.x + 4, e.position.y + 4}}, name = {"pipe", "pipe-to-ground"}}) do
          o.sulfur.boxes[#o.sulfur.boxes + 1] = {n.name, n.position.x - e.position.x, n.position.y - e.position.y, n.get_fluid(1) or "empty", tostring(n.get_fluid_segment_id(1))}
        end
      end
    end
    local names = {}
    for k, v in pairs(defines.entity_status) do names[v] = k end
    o.kinds = {}
    for _, u in ipairs(st.units) do if u.done and not u.remove then for _, e in pairs(u.ents) do
      if e.e and e.e.valid and (e.n:find("drill") or e.n:find("furnace") or e.n:find("assembling") or e.n:find("plant") or e.n:find("refinery") or e.n == "lab" or e.n == "pumpjack" or e.n:find("inserter")) then
        local k = u.kind .. " " .. e.n
        o.kinds[k] = o.kinds[k] or {}
        local s = names[e.e.status] or "?"
        o.kinds[k][s] = (o.kinds[k][s] or 0) + 1
      end
    end end end
    -- pieces whose poles are not on the main grid, and what they were meant to hang from
    local substation = E.surface().find_entities_filtered{name = "substation", force = "player", limit = 1}[1]
    local main = substation and substation.electric_network_id
    o.dark = {}
    for _, u in ipairs(st.units) do if u.done and not u.remove and #o.dark < 6 then for _, e in pairs(u.ents) do
      if main and E.WIRE[e.n] and e.e and e.e.valid and e.e.electric_network_id ~= main then
        local ds = {}
        for id in pairs(u.deps or {}) do local v = st.units[id]; ds[#ds + 1] = v.kind .. (v.done and " done" or " open") .. " #" .. id end
        local ps = {}
        for _, x in pairs(u.ents) do if E.WIRE[x.n] then ps[#ps + 1] = {x.n:sub(1, 6), x.x, x.y, x.dep and {x.dep.n, x.dep.x, x.dep.y, x.dep.unit} or "nodep"} end end
        o.dark[#o.dark + 1] = {u.kind, u.id, ds, ps}
        break
      end
    end end end
    o.ports = {}
    for _, e in pairs(E.surface().find_entities_filtered{name = "roboport", force = "player"}) do o.ports[#o.ports + 1] = {e.position.x, e.position.y, e.logistic_network and e.logistic_network.network_id or -1, e.electric_network_id or -1} end
    o.plan = {}
    for _, q in ipairs(st.ports) do o.plan[#o.plan + 1] = {q.x, q.y, q.k, st.posts[q.k].active or false} end
    E.log{event = "probe", o = o}
  end
  local tech = E.force().technologies[st.cfg.research]
  -- pieces that have waited a minute and more: what is missing and what stands in the way
  local late = {}
  for _, id in ipairs(st.active) do
    local u = st.units[id]
    if game.tick - u.placed > 3600 and #late < 4 then for _, e in pairs(u.ents) do if not (e.e and e.e.valid) and #late < 4 then
      local w, h = E.size(e.n, e.d)
      local hit = {}
      for _, o in pairs(E.surface().find_entities{{e.x - w / 2 + 0.05, e.y - h / 2 + 0.05}, {e.x + w / 2 - 0.05, e.y + h / 2 - 0.05}}) do if o.type ~= "resource" then hit[#hit + 1] = o.name .. (o.type == "entity-ghost" and ":" .. o.ghost_name or "") end end
      late[#late + 1] = {u.kind, e.n, e.x, e.y, hit, net and net.get_item_count(e.n)}
      if st.cfg.probe then
        local q = {}
        for _, w2 in pairs(E.surface().find_logistic_networks_by_construction_area({e.x, e.y}, "player")) do q[#q + 1] = {w2.network_id, w2.available_construction_robots, w2.all_construction_robots} end
        late[#late].nets = q; late[#late].main = net and net.network_id; late[#late].frame = u.frame
      end
    end end end
  end
  local flow, pole = {}, E.anchor(st)
  if pole then
    local es = pole.electric_network_statistics
    for side, cat in pairs{use = "input", gen = "output"} do
      local f = {}
      for n in pairs(es[cat .. "_counts"]) do
        local w = es.get_flow_count{name = n, category = cat, precision_index = defines.flow_precision_index.one_minute, count = false} * 60 / 1e6
        if w > 0.2 then f[type(n) == "string" and n or tostring(n)] = floor(w * 10) / 10 end
      end
      flow[side] = f
    end
  end
  local busy = {}
  for item, n in pairs(st.made) do local r = MRP.recipes(st)[item]; if r then busy[item] = floor(n / r.y * r.t / 0.5 / 60) end end
  made[S.PACK] = S.made(st)
  -- the precursors everything competes for: how many went where, and what lies in chests
  local used, chests = {}, {}
  for _, n in pairs{"advanced-circuit", "steel-plate", "electric-furnace", "productivity-module", "rail"} do used[n] = {stats.get_input_count(n), stats.get_output_count(n)} end
  for n, q in pairs(st.stock_seen or {}) do if q >= 100 then chests[n] = q end end
  -- what the machines of the first rows are doing
  local rows = {}
  if st.hand then
    local names = {}
    for k, v in pairs(defines.entity_status) do names[v] = k end
    local ru = st._row_units
    if not ru then
      ru = {}
      for i = 1, #st.units do local u = st.units[i]; if u.kind == "green" or u.kind == "red" or u.kind == "gear" or u.kind == "belt" or u.kind == "circuit" then ru[#ru + 1] = i end end
      st._row_units, st._row_seen = ru, #st.units
    elseif (st._row_seen or 0) < #st.units then
      for i = (st._row_seen or 0) + 1, #st.units do local u = st.units[i]; if u.kind == "green" or u.kind == "red" or u.kind == "gear" or u.kind == "belt" or u.kind == "circuit" then ru[#ru + 1] = i end end
      st._row_seen = #st.units
    end
    for _, id in ipairs(ru) do local u = st.units[id]; if u.done then
      for _, e in pairs(u.ents) do if e.recipe and e.e and e.e.valid then
        local k = u.kind .. ":" .. e.recipe .. ":" .. e.e.name:sub(-1) .. ":" .. (names[e.e.status] or "?")
        rows[k] = (rows[k] or 0) + 1
      end end
    end end
  end
  -- what waits in the chests of the taps; -1: no chest yet
  local taps = {}
  for item, c in pairs(st.tap_chest) do taps[item] = c.valid and c.get_inventory(defines.inventory.chest).get_item_count(item) or -1 end
  E.log{event = "report", links = G.links and G.links(st), rocketry = rocketry(st), shop = Workshop.report and Workshop.report(st), biolabs = st.biolabs, ring = st.ring and st.ring.on and {n = st.ring.n, live = st.ring.live, owed = st.ring.owed} or nil, ahead = st.ahead and {want = st.ahead.want, tiles = st.ahead.tiles, open = st.ahead.open, far = st.ahead.far} or nil, taps = taps, rows = rows, used = used, chests = chests, hand = st.hand and st.hand.c.valid and {doing = st.hand.doing, at = {floor(st.hand.c.position.x), floor(st.hand.c.position.y)}, stats = st.hand.stats, time = st.hand.time, need = st.hand.need, pocket = st.hand.pocket, craft = st.hand.c.crafting_queue_size, burn = #st.hand.burn, todo = #st.hand.todo, dig = st.hand.dig and st.hand.dig.n} or nil, orbit = st.orbit and {step = st.orbit.step, want = st.orbit.want, lack = st.orbit_lack, parts = st.silo and st.silo.valid and st.silo.rocket_parts, diag = st.orbit.step == "run" and S.diag(st.orbit) or nil} or nil, far = X.report(st), pulls = st.pulls, lack = st.lack, mall = busy, late = late, flow = flow, built = st.built, planned = st.planned, queue = #st.queue, active = #st.active, idle = st.idle, made = made, stock = stock, short = st.short, waiting = st.why,
    head = head, front = st.front and {st.front, st.labs_for} or nil, by_hand = st.hand and st.by_hand or nil, held = st.held and true or false, fleet = net and {net.all_construction_robots, net.all_logistic_robots}, room = E.room(), solar = st.solar_planned, cut_off = #st.dark, load = st.live_mw, supply = generation(st), stuck = st.stuck, ghosted = st.ghosted, power = st.eei and st.eei.valid and st.eei.energy / 5e8,
    target = {G.target(st)}, research = {tech.level, E.force().research_progress}, study = E.force().current_research and E.force().current_research.name, wall = st.wall, locked = st.cfg.known and K.needs(st) or nil, bots = net and {net.available_construction_robots, net.available_logistic_robots}}
end

-- Test bench: only the second bus, from unlimited parts, with quick robots and power to spare. For checking its flows in a minute.
local function bench(st)
  open_campus(st)
  local s, f = E.surface(), E.force()
  if st.hand then
    -- by hand: power on the mall's ground, parts in chests beside it
    local m = st.designs[1].mall
    local ex, ey, px, py = m.x + 9, m.y + 13, m.x + 12, m.y + 13
    if m.ring then ex, ey, px, py = m.x + 29, m.y + 21, m.x + 28, m.y + 23 end
    local eei = s.create_entity{name = "electric-energy-interface", position = {ex, ey}, force = f}
    local p = s.create_entity{name = "substation", position = {px, py}, force = f}
    eei.electric_buffer_size = 1e10; eei.power_production = 1e10; st.anchor = p
    st.grid[#st.grid + 1] = {x = px, y = py, r = 18}
    for _, n in pairs{"steel-plate", "stone-brick", "advanced-circuit"} do st.tapped[n] = game.tick end
  else
  f.worker_robots_speed_modifier = 20
  st.eei.electric_buffer_size = 1e10; st.eei.power_production = 1e10
  s.find_entities_filtered{name = "roboport", force = "player"}[1].insert{name = "construction-robot", count = 200}
  end
  st.gen_bench = 1e5
  st.cfg.window_units = 200
  local names, bill = {}, {}
  for _, u in ipairs(st.units) do for n in pairs(u.bom) do if not bill[n] then bill[n] = true; names[#names + 1] = n end end end
  if st.hand then for _, n in pairs{"fast-inserter", "iron-chest", "coal", "stone", "passive-provider-chest", "requester-chest", "roboport", "construction-robot", "logistic-robot", "electric-furnace", "storage-chest"} do
    if not bill[n] then bill[n] = true; names[#names + 1] = n end
  end end
  table.sort(names)
  for i = 1, #names, 4 do
    local at = st.hand and {st.designs[1].mall.x + 4, st.designs[1].mall.y + 4} or {st.base_port.x, st.base_port.y + 5}
    local c = s.create_entity{name = "infinity-chest", position = s.find_non_colliding_position("infinity-chest", at, 30, 1), force = f}
    if st.hand then st.hand.out[#st.hand.out + 1] = {ent = {n = "infinity-chest", x = c.position.x, y = c.position.y}, x = c.position.x, y = c.position.y, store = true} end
    c.override_logistic_mode = defines.logistic_mode.passive_provider
    local list = {}
    for k = i, min(i + 3, #names) do list[#list + 1] = {index = #list + 1, name = names[k], count = 10 * prototypes.item[names[k]].stack_size, mode = "at-least"} end
    c.infinity_container_filters = list
  end
end

-- Test bench: home as it is late in a game. Silo, pad and power stand, every part lies in endless chests; only the journeys are real.
local function harbour(st)
  local s, f = E.surface(), E.force()
  for _, t in pairs(f.technologies) do t.researched = false end
  -- all that needs no other planet
  local memo = {}
  local function known(t)
    if memo[t.name] ~= nil then return memo[t.name] end
    local y = not t.name:find("^planet")
    for _, g in pairs(t.research_unit_ingredients or {}) do if X.OUTER[g.name] or g.name:find("electromagnetic") or g.name:find("cryogenic") or g.name:find("promethium") then y = false end end
    memo[t.name] = false
    for _, p in pairs(t.prerequisites) do y = known(p) and y end
    memo[t.name] = y
    return y
  end
  local list = {}
  for _, t in pairs(f.technologies) do if known(t) and not (st.cfg.guns and t.name:find("^physical%-projectile") and t.level > st.cfg.guns) then list[#list + 1] = t end end
  -- (each once: a technology without an end is open again at its next level. Forty rounds of that gave the guns of the bench damage 740, and its ship to Aquilo flew on a tenth of the magazines)
  local got = {}
  for _ = 1, 40 do for _, t in ipairs(list) do if not t.researched and not got[t.name] then local open = true; for _, p in pairs(t.prerequisites) do open = open and p.researched end; if open then t.researched = true; got[t.name] = true end end end end
  -- (and all that the way to Aquilo teaches, when the game begins there. No connection leads to it from home: with neither Gleba nor Fulgora found the ship had its orders and lay still for good)
  if st.cfg.planets and st.cfg.planets[1] == "aquilo" then
    K.learnt()
    for _, n in ipairs(K.road({}, {"planet-discovery-aquilo"})) do if n ~= "planet-discovery-aquilo" then f.technologies[n].researched = true end end
  end
  K.learnt()
  local m = st.designs[1].mall
  local port = s.create_entity{name = "roboport", position = {m.x + 21, m.y + 13}, force = f}
  port.insert{name = "construction-robot", count = 50}; port.insert{name = "logistic-robot", count = 100}
  st.robots_up, st.posts.p0 = true, {active = true}
  local function power(x, y)
    local a = s.create_entity{name = "electric-energy-interface", position = s.find_non_colliding_position("electric-energy-interface", {x, y}, 30, 1), force = f}
    a.electric_buffer_size = 1e10; a.power_production = 1e9
    s.create_entity{name = "substation", position = s.find_non_colliding_position("substation", {a.position.x + 3, a.position.y}, 6, 1), force = f}
  end
  st.silo = s.create_entity{name = "rocket-silo", position = {m.x + 10, m.y + 19}, force = f}
  st.silo.use_transitional_requests = true
  for x = m.x + 3, m.x + 18 do for y = m.y + 11, m.y + 26 do st.occ[x * 4096 + y] = nil end end
  E.claim(st, {{n = "rocket-silo", x = st.silo.position.x, y = st.silo.position.y}})
  power(m.x + 16, m.y + 13)
  power(m.x + 2, m.y + 12)
  st.pad = s.create_entity{name = "cargo-landing-pad", position = s.find_non_colliding_position("cargo-landing-pad", {m.x + 11, m.y - 12}, 60, 2), force = f}
  st.miles.space, st.miles.mp4 = 0, 0
  -- The harbour grants these to start the journeys. Neither was earned on this run.
  if st.miles[st.cfg.stop_at] == 0 then st.cfg.stop_at = "none" end
  local names = {}
  for n, r in pairs(f.recipes) do if r.enabled and prototypes.item[n] and prototypes.item[n].weight <= 1e6 then names[#names + 1] = n end end
  for _, n in pairs{"coal", "stone", "iron-ore", "copper-ore"} do names[#names + 1] = n end
  -- (a game that has to do with Aquilo alone: what the other planets would have sent by then. Without the four turrets its ship lay over home for one and a half million ticks.)
  if st.cfg.planets and st.cfg.planets[1] == "aquilo" then
    local there = {}; for _, n in ipairs(names) do there[n] = true end
    for _, n in ipairs{"rocket-turret", "carbon-fiber", "solid-fuel", "superconductor", "holmium-plate", "tungsten-carbide", "tungsten-plate", "electromagnetic-plant", "supercapacitor"} do if not there[n] then names[#names + 1] = n end end
  end
  table.sort(names)
  for i = 1, #names, 4 do
    local c = s.create_entity{name = "infinity-chest", position = s.find_non_colliding_position("infinity-chest", {m.x + 9, m.y + 3}, 30, 1), force = f}
    if st.hand then st.hand.out[#st.hand.out + 1] = {ent = {n = "infinity-chest", x = c.position.x, y = c.position.y}, x = c.position.x, y = c.position.y, store = true} end
    c.override_logistic_mode = defines.logistic_mode.passive_provider
    local l = {}
    for k = i, min(i + 3, #names) do l[#l + 1] = {index = #l + 1, name = names[k], count = 10 * prototypes.item[names[k]].stack_size, mode = "at-least"} end
    c.infinity_container_filters = l
  end
end

---------------------------------------------------------------- lifecycle
-- A new game on this map: the test base, its robots, its power and its research go, and one engineer starts with what the game gives.
local function scratch(st)
  local s, f = E.surface(), E.force()
  local base = s.find_entities_filtered{force = "player"}
  local mine = {}
  for _, e in pairs(base) do if e.type ~= "character" then mine[#mine + 1] = e end end
  if #mine > 150 then error("forge: there is a factory here already; start it with {\"start\": \"base\"}") end
  local x, y = 0, 0
  for _, e in pairs(mine) do if e.valid and e.name == "roboport" then x, y = e.position.x, e.position.y end end
  for _, e in pairs(mine) do if e.valid then e.destroy() end end
  st.base_port = {x = x, y = y}
  st.cfg.known = st.cfg.known or "none"
  st.wait_ports = {}
  Hand.start(st, x, y)
  E.log{event = "scratch", cleared = #mine, items = st.cfg.scratch.items}
end
local function start()
  local s = E.surface()
  local st = {cfg = Config.load(script.test_arg or storage.arg), designs = {}, t0 = game.tick, units = {}, queue = {}, active = {}, built = {}, planned = {}, occ = {}, fl = {}, ug = {}, ugb = {},
    grid = {}, ports = {}, posts = {}, pairs = {}, made = {}, stuck = {}, ghosted = {}, wip = {}, pending = {}, rate = {}, tended = {}, boots = {}, boot_taken = {}, studied = {}, dark = {}, depot_site = {}, depots = {}, reserved = {}, lack = {}, pulls = {}, tap_belt = {}, tap_chest = {}, part_chest = {}, tapped = {}, base = {}, miles = {}, live_mw = 5, plan_mw = 4, fresh = {}}
  storage.F = st
  for _, p in pairs(game.players) do if p.character then p.character.allow_dispatching_robots = false end end
  if st.cfg.speed then game.speed = st.cfg.speed end
  if script.test_arg and st.cfg.scout == "terrain" then
    E.log(Scout.terrain(s, st.cfg.min_ore))
    st.dead = true
    script.finish_test(true)
    return
  end
  if st.cfg.start == "scratch" then scratch(st) end
  local port = s.find_entities_filtered{name = "roboport", force = "player"}[1]
  -- the starting chest: `kit` replaces what the save put there
  if st.cfg.kit then
    for _, c in pairs(s.find_entities_filtered{type = "logistic-container", force = "player"}) do
      local inv = c.get_inventory(defines.inventory.chest)
      if not inv.is_empty() then
        inv.clear()
        for n, q in pairs(st.cfg.kit) do if q > 0 and c.insert{name = n, count = q} < q then error("forge: the kit does not fit the chest") end end
        break
      end
    end
  end
  st.base_port = port and {x = port.position.x, y = port.position.y} or st.base_port
  st.eei = s.find_entities_filtered{name = "electric-energy-interface", force = "player"}[1]
  for _, n in ipairs(st.cfg.forget) do E.force().technologies[n].researched = false end
  st.level0 = E.force().technologies[st.cfg.research].level
  K.rollback(st)
  if st.cfg.red_hops == true and K.locked("fast-underground-belt") then st.cfg.red_hops = "last" end
  if st.cfg.feed == nil then st.cfg.feed = MRP.slow() > 1 end
  if st.hand then
    for k, v in pairs(st.cfg.scratch.set) do if not st.cfg.given[k] then st.cfg[k] = v end end
    local m = {}
    for k, v in pairs(st.cfg.mall) do m[k] = v end
    for k, v in pairs(st.cfg.scratch.mall_also) do m[k] = max(m[k] or 0, v) end
    st.cfg.mall = m
  end
  if MRP.slow() > 1.5 then for k, v in pairs(st.cfg.slow) do if not st.cfg.given[k] then st.cfg[k] = v end end end
  if not st.cfg.order then
    local have, pick = {}, "full"
    for _, c in pairs(s.find_entities_filtered{type = "logistic-container", force = "player"}) do
      for _, i in pairs(c.get_inventory(defines.inventory.chest).get_contents()) do have[i.name] = (have[i.name] or 0) + i.count end
    end
    for n, q in pairs(st.cfg.order_full) do if (have[n] or 0) < q then pick = "lean" end end
    if st.hand then pick = "handmade" elseif K.locked("electric-furnace") then pick = "climb" elseif MRP.slow() > 1.5 and pick == "full" then pick = "steady" end
    if type(st.cfg.use) == "string" then pick = st.cfg.use end
    st.cfg.order = st.cfg.orders[pick]
    -- the two older orders count on ten machines from the start
    if pick == "full" or pick == "lean" then st.cfg.open_mall = st.cfg.given.open_mall and st.cfg.open_mall or 10 end
    E.log{event = "order", pick = pick}
  end
  st.plain = K.locked("assembling-machine-2")
  st.req_left = E.count(st, "requester-chest") - (Pilot.known() and 0 or 1)
  T.survey(s)
  local mine = {}
  for _, e in pairs(s.find_entities_filtered{force = "player"}) do
    if e.type ~= "character" and prototypes.entity[e.name].tile_width > 0 and not e.name:find("robot") then mine[#mine + 1] = {n = e.name, x = e.position.x, y = e.position.y, d = e.direction} end
  end
  E.claim(st, mine)
  if not D.plan(st) then E.log{event = "design_failed"}; st.dead = true; if script.test_arg then script.finish_test(false) end return end
  for _, e in pairs(s.find_entities_filtered{name = "substation", force = "player"}) do st.grid[#st.grid + 1] = {x = e.position.x, y = e.position.y, r = 18} end
  st.ports[1] = {x = st.base_port.x, y = st.base_port.y, k = "p0"}
  st.posts.p0 = {active = true}
  site_mall(st)
  st.designs = {st.D}
  -- a second bus is drawn while the ground is still free, and built later
  if st.cfg.campus and not D.campus(st) then E.log{event = "campus_failed"} end
  D.link(st)
  D.lap("release")
  if st.cfg.bench == "planets" then harbour(st) elseif st.cfg.bench then bench(st) else release(st) end
  if st.cfg.dump == 2 and st.D2 then open_campus(st) end
  D.lap(nil)
  if st.cfg.dump then
    local o = {}
    for _, u in ipairs(st.units) do for _, e in ipairs(u.ents) do o[#o + 1] = {e.n, e.x, e.y, e.d or 0, u.kind, u.id, e.recipe or false, e.io or false} end end
    local ore = {}
    for _, n in pairs{"iron-ore", "copper-ore", "coal", "stone", "crude-oil"} do for _, r in pairs(s.find_entities_filtered{name = n, area = {{-384, -384}, {384, 384}}}) do ore[#ore + 1] = {n, r.position.x, r.position.y} end end
    helpers.write_file("plan.json", helpers.table_to_json({ents = o, ore = ore}))
  end
  local total = {}
  for _, u in ipairs(st.units) do for n, q in pairs(u.bom) do total[n] = (total[n] or 0) + q end end
  if st.cfg.dump then
    local steps = {}
    for _, u in ipairs(st.units) do local k = u.stage or 0; steps[k + 1] = steps[k + 1] or {step = st.cfg.order[k], bill = {}}; for n, q in pairs(u.bom) do steps[k + 1].bill[n] = (steps[k + 1].bill[n] or 0) + q end end
    helpers.write_file("steps.json", helpers.table_to_json(steps))
  end
  if script.test_arg and st.cfg.scout == "plan" then E.log(Scout.plan(st, s)) end
  E.log{event = "start", mall = st.mall, units = #st.units, bill = total, fail = st.fail or 0, cfg = st.cfg}
end

script.on_event(defines.events.on_rocket_launched, function(e)
  local st = storage.F
  if st and st.cfg.scout == "play" and not st.miles.launch and e.rocket and e.rocket.valid and e.rocket.surface.name == "nauvis" then
    st.miles.launch = game.tick - st.t0
    E.log{event = "milestone", name = "launch"}
  end
end)

-- `clock`: where the time of the machine goes, every eighteen thousand ticks into the log of the game: three parts of the script beside the whole. (Several games crawled at a tenth of their pace for ten
-- minutes and more, and the same save, loaded again, ran as fast as ever.) Nothing of it is saved or read.
local CLOCK, WHOLE = {}, nil
local function timed(name, f, st)
  local p = helpers.create_profiler()
  f(st)
  p.stop()
  if CLOCK[name] then CLOCK[name].add(p) else CLOCK[name] = p end
end
local function clock_out(t)
  if WHOLE then
    WHOLE.stop()
    log({"", "CLOCK ", tostring(t), " whole ", WHOLE, " hand ", CLOCK.hand or "-", " plan ", CLOCK.plan or "-", " planets ", CLOCK.planets or "-"})
  end
  CLOCK, WHOLE = {}, helpers.create_profiler()
end
script.on_event(defines.events.on_tick, function(e)
  local st = storage.F
  if not st then
    -- never touch a world that did not ask for it: a test argument or the /forge command arms the director
    if not (script.test_arg or storage.arg) or not E.surface() then return end
    start(); return
  end
  if st.dead then return end
  local t = e.tick - st.t0
  if st.cfg.bench == "planets" then
    if t % 60 == 0 and st.silo.valid and st.silo.rocket_silo_status == defines.rocket_silo_status.building_rocket then st.silo.rocket_parts = 50 end
    local way = st.cfg.learn_at or 600   -- the labs find the planets
    local w = way > 0 and t % way == 0 and st.cfg.planets and st.cfg.planets[t / way]
    if w then E.force().technologies["planet-discovery-" .. w].researched = true end
  end
  if st.cfg.clock then
    if st.hand then timed("hand", Hand.tick, st) end
    if t % st.cfg.plan_every == 0 then timed("plan", plan, st) end
    timed("planets", X.tick, st)
    if t % 18000 == 0 then clock_out(t) end
  else
    if st.hand then Hand.tick(st) end
    if t % st.cfg.plan_every == 0 then plan(st) end
    X.tick(st)
  end
  if st.cfg.trace_ticks then Trace.tick(st, t, network) end
  if t % st.cfg.report_every == 0 then report(st) end
  -- test aid: write a save in the middle of a run (a server is the only place scripts may do that)
  if st.cfg.save_at and t == st.cfg.save_at then game.server_save("forge-mid") end
  if st.cfg.save_every and t > 0 and t % st.cfg.save_every == 0 then game.server_save("forge-" .. t / 1000) end
  if script.test_arg and (t >= st.cfg.max_ticks or st.miles[st.cfg.stop_at]) then
    if t % st.cfg.report_every ~= 0 then report(st) end
    script.finish_test(true)
  end
end)

script.on_event(defines.events.on_entity_died, function(e)
  if storage.F and e.entity.force.name == "player" then
    E.untouch(e.entity)
    X.died(storage.F, e.entity)
    E.log{event = "died", n = e.entity.name, x = e.entity.position.x, y = e.entity.position.y, cause = e.cause and e.cause.name}
  end
end)
script.on_event(defines.events.on_robot_built_entity, function(e)
  if storage.F then E.untouch(e.entity) end
end)
script.on_event(defines.events.on_object_destroyed, function(e)
  if storage.F then E.destroyed(e.registration_number) end
end)
script.on_event(defines.events.on_research_finished, function(e)
  if storage.F and e.research.force == E.force() then
    storage.F.fitted = nil
    storage.F.recipes = nil   -- the mall may know new ones
    storage.F.study_wait = nil   -- (the labs look round for the next thing at once)
    for _, t in ipairs(storage.F.trips or {}) do if t.col then t.col.recipes = nil end end
    K.learnt()
    if storage.F.mall_wait and not K.locked("requester-chest") then
      local wait = storage.F.mall_wait
      storage.F.mall_wait = nil
      for pair = 0, 40 do for _, slot in ipairs(wait[pair] or {}) do mall_unit(storage.F, slot) end end
    end
    E.log{event = "researched", name = e.research.name, level = e.research.level}
  end
end)
script.on_event(defines.events.on_script_path_request_finished, function(e)
  local st = storage.F
  if not st or not st.hand then return end
  Hand.path_done(st, e)
  for _, t in ipairs(st.trips or {}) do if t.col and t.col.hand then Hand.path_done(t.col, e) end end
end)
script.on_event(defines.events.on_cargo_pod_delivered_cargo, function(e) if storage.F then X.delivered(storage.F, e) end end)
commands.add_command("forge", "Let Forge build this factory. Optional argument: JSON configuration.", function(c) storage.arg = c.parameter or "{}" end)
