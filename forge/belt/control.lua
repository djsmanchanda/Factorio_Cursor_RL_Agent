-- Path: forge/belt/control.lua | Purpose: Director of the belt factory: releases the drawn blocks in order, pays for them and reports.
--
-- Robots build, and carry items only for the mall. Ore, plates, parts, science and coal all travel by belt.
local Config = require("config")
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
local Hand = require("hand")
local X = require("expedition")
local floor, abs, max, min, ceil = math.floor, math.abs, math.max, math.min, math.ceil

local function network()
  local st = storage.F
  return E.surface().find_logistic_network_by_position(st.hand and st.ports[1] or st.base_port, "player")
end

---------------------------------------------------------------- mall
local function mall_unit(st, slot)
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
  if st.hand then
    -- by hand first: the roboport and its pole come with the robots
    st.ports[1] = {x = m.x + 21, y = m.y + 13, k = "p0"}
    for _, s in ipairs(st.mall) do s.port = "p0" end
    return true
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
  return true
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
    if l.cuts[q] then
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
local function counter(st, run, item)
  if not T.ready() then T.survey(E.surface()) end
  local list, last, pole = {}, nil, st.pole or "medium-electric-pole"
  for i = 1, min(#run, 60) do
    local e = run[i]
    if e.n == "transport-belt" then for side = -1, 1, 2 do if #list < COUNTER[item] then
      local px, py = (e.d == 0 or e.d == 8) and side or 0, (e.d == 4 or e.d == 12) and side or 0
      local two = {{n = "inserter", x = e.x + px, y = e.y + py, d = px == 1 and 12 or px == -1 and 4 or py == 1 and 0 or 8}, {n = "passive-provider-chest", x = e.x + 2 * px, y = e.y + 2 * py, bar = item == "coal" and 10 or 3}}
      local ok = E.free(st, two)
      for _, q in ipairs(two) do ok = ok and T.clear(floor(q.x), floor(q.y), 1, 1) end
      if ok then
        E.claim(st, two)
        if not last or max(abs(last.x - two[1].x), abs(last.y - two[1].y)) > 2.6 then
          last = E.spot(st, two[1].x, two[1].y, pole, 2)
          if last then E.claim(st, {last}); two[3] = last end
        end
        list[#list + 1] = two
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
local function row_base(st, p)
  if p.drawn then return end
  if p.spec.fluid then open_fluid(st, p.spec.fluid, p) end
  p.drawn = 0
  for _, c in ipairs(p.cuts) do lane_to(st, c[1], c[2]) end
  E.emit(st, p.key .. "-belt", p.runs, {nowire = true, size = 40})
  if p.spec.fluid then E.emit(st, p.key .. "-belt", B.fluid_belts(p.F, p.spec, p.cells), {nowire = true, size = 60}) end
end
-- Until research lets inserters carry more, a plain one hands over 0.8 pieces a second: a circuit takes three cables, a gear two plates, and
-- such a row gives a third of what it is drawn for. Fast ones go in there as soon as they are known.
local QUICK = {circuit = true, gear = true, belt = true, rail = true}
local function row_unit(st, p)
  local outer, giver = st.chunk, st.gives
  st.nchunk = (st.nchunk or 0) + 1; st.chunk, st.gives = st.nchunk, p.spec.product or p.spec.chest or "lab"
  local last = min(p.cells, p.drawn + #p.spec.pattern) - 1
  if p.spec.tail and last == p.cells - 2 then last = p.cells - 1 end
  if not p.spec.fluid then E.emit(st, p.key .. "-belt", B.row_belts(p.F, p.spec, p.drawn, last), {nowire = true, size = 60}) end
  local ents = p.spec.fluid and B.fluid_cells(p.F, p.spec, p.drawn, last, st.cfg.machine) or B.row_cells(p.F, p.spec, p.seq, p.drawn, last, st.cfg.machine)
  -- (three chests of three hundred belts are plenty: filling bigger ones takes the gears green science lives on)
  if st.hand and p.key == "belt" then for _, e in ipairs(ents) do if e.part then e.bar = 4 end end end
  if st.hand and QUICK[p.key] then for _, e in ipairs(ents) do if e.n == "inserter" then e.n = "fast-inserter" end end end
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
    -- the builders come first: what they do not take goes on to the bus
    if st.hand and L.item == "steel-plate" then for _, e in ipairs(L.head or {}) do if e.n == "splitter" then e.prio = "right" end end end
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
    if steel then E.emit(st, key .. "-smelt", B.steel_chunk(L.smelt.F, d.chunk), {size = 60})
    else
      E.emit(st, key .. "-belt", B.smelter_pair(L.smelt.F, d.chunk), {nowire = true})
      E.emit(st, key .. "-smelt", B.smelter_chunk(L.smelt.F, d.chunk), {size = 40})
    end
    d.chunk = d.chunk + 1
  end
  while d.mod >= 1 and d.drills < drills do mine() end
  st.chunk, st.gives = outer, giver
end
local function add_steam(st)
  for _, s in ipairs(st.D.steam) do
    if not s.drawn then
      s.drawn, s.mod, s.drills = 0, #s.strip.run, 0
      E.emit(st, "steam-belt", s.run, {nowire = true, size = 40})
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
      while s.drills < want and s.mod >= 1 do
        local r, below = s.strip.run[s.mod], s.strip.run[s.mod + 1]
        if below then for m = r.m + 1, below.m - 1 do E.emit(st, "steam-mine", B.strip_module(s.strip.F, m, {})) end end
        E.emit(st, "steam-mine", B.strip_module(s.strip.F, r.m, r.keep))
        s.drills = s.drills + r.n; s.mod = s.mod - 1
      end
      E.emit(st, "steam", B.steam_module(s.F, s.drawn), {size = 60})
      s.drawn = s.drawn + 1
      st.steam_planned = (st.steam_planned or 0) + 1
      return true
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
    local share = f * #l.lines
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
    E.emit(st, "steam-belt", s.run, {nowire = true, size = 40})
    E.emit(st, "water", s.water, {nowire = true, size = 20})
    E.emit(st, "steam-belt", B.steam_head(s.F))
    for m = 0, s.modules - 1 do E.emit(st, "burn", B.steam_module(s.F, m), {size = 60}) end   -- a bonus: nobody may count on it
  end
  -- once only: a pipe ordered twice stands, but joins nothing
  if d.nets[name] then E.emit(st, pre .. "pipe", d.nets[name], {nowire = true, size = 30}); d.nets[name] = false end
end
-- The second bus, opened from its last products back to the drills. Everything it hands to the first one runs by belt.
local function open_campus(st)
  local first, d = st.D, st.D2
  st.campus_t = game.tick
  st.D, st.designs, st.slots = d, {first, d}, d.ports
  local lab = first.lab
  -- by hand, robots come first: twenty of them build the rest beside the engineer
  -- (and here too one thing after the other)
  local function step() if st.hand then st.last = (st.last or #st.cfg.order) + 1; st.stage = st.last end end
  local wing = st.hand and d.taps["flying-robot-frame"]
  step()
  -- everything after it is made of steel
  local steel = st.hand and d.taps["steel-plate"]
  if steel then require_(st, steel.lane, st.cfg.campus_mall["steel-plate"] or 0.1); add_tap(st, "steel-plate"); power_up(st); step() end
  if wing then require_(st, wing.lane, 0.1); add_tap(st, "flying-robot-frame"); power_up(st) end
  for _, l in ipairs(first.labs) do E.emit(st, "lab-chain", B.lab_chain(l.F, l.cells), {nowire = true, size = 40}) end
  for _, x in ipairs(d.exports) do
    step()
    for _, p in ipairs(d.rows) do if p.spec.product == x.item then
      for slot, l in pairs(p.row.inp) do require_(st, l, p.row.need[slot] * p.row.take) end
      row_base(st, p)
      while p.drawn < p.cells do row_unit(st, p) end
      E.emit(st, p.key .. "-belt", x.run, {nowire = true, size = 40})
      E.emit(st, p.key .. "-belt", B.lab_feed(lab.F, lab.cells, x.k), {nowire = true, size = 40})
      if x.arm then E.emit(st, p.key .. "-belt", x.arm, {nowire = true, size = 40}); E.emit(st, p.key .. "-belt", B.lab_feed(first.labs[2].F, first.labs[2].cells, x.k), {nowire = true, size = 40}) end
      power_up(st)
    end end
  end
  local items = {}
  for item in pairs(d.taps) do items[#items + 1] = item end
  table.sort(items)
  step()
  for _, item in ipairs(items) do local t = d.taps[item]; if t ~= steel then require_(st, t.lane, st.cfg.campus_mall[item] or 0.1); add_tap(st, item) end end
  step()
  if d.silo then S.open(st, {require = require_, lane_to = lane_to, row_base = row_base, row_unit = row_unit}) end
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
  for _, u in ipairs(st.units) do if u.kind ~= "boot" and u.kind ~= "cell" and not u.remove then for _, e in ipairs(u.ents) do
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
  for y = m.y, m.y + 26 do st.occ[(m.x + 18) * 4096 + y] = nil end
  local mast = E.spot(st, m.x + 18, m.y - 1, "small-electric-pole", 3)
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
  local function zone(key)
    for _, p in ipairs(d.rows) do if p.key == key and not p.drawn then
      for slot, need in pairs(p.row.need) do require_(st, p.row.inp[slot], need * p.row.take) end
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
    -- labs open with red, the pack every technology takes
    if packs and not packs:find("r") then return end
    st.open_share = (st.open_share or 0) + share
    for _, p in ipairs(d.rows) do
      if p.key == "lab" then
        row_base(st, p)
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
    science = science,
    -- a chest beside a lane of the bus that has no tap: engines for the workshop, which the mall would make one at a time
    arm = function(item)
      local run = {}
      for _, l in ipairs(d.demand.lanes[item] or {}) do for q = l.v0, (l.drawn or l.v0) - 1 do if not l.cuts[q] then run[#run + 1] = d.bus.F:ent("transport-belt", 3 * l.k + 1, q, 8) end end end
      counter(st, run, item)
    end,
  }
  -- a new game puts its mines, smelters and boilers on wooden poles: medium ones cost 120 packs of two colours, which would have to be made by hand
  local wood = st.hand and st.cfg.scratch.wood or 0
  for i, o in ipairs(st.cfg.order) do
    st.stage, st.pole = i, i <= wood and "small-electric-pole" or nil
    DO[o[1]](o[2], o[3]); power_up(st)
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
  for _, e in pairs(u.ents) do if E.WIRE[e.n] then st.dark[#st.dark + 1] = e.e end end
  for _, e in pairs(u.ents) do
    if e.recipe and not (u.swap and e.e.get_recipe()) then
      e.e.set_recipe(e.recipe)
      if K.locked(e.recipe) then st.asleep = st.asleep or {}; st.asleep[e.recipe] = true end
      -- an assembler without a recipe has no direction; with a fluid recipe the inlet must face the pipe again
      if e.d and e.e.direction ~= e.d and e.e.supports_direction then e.e.direction = e.d end
    end
    if e.bar then e.e.get_inventory(defines.inventory.chest).set_bar(e.bar) end
    if e.prio then e.e.splitter_output_priority = e.prio end
    if e.ask then E.ask(e.e, e.ask) end
    if e.tapbelt then st.tap_belt[e.tapbelt] = e.e end
    if e.tap then st.tap_chest[e.tap] = e.e end
    if e.pad then st.pad = e.e end
    if e.hangar then st.hangar = e.e end
    if e.silo then st.silo = e.e; e.e.use_transitional_requests = true end
    if e.part then st.part_chest[#st.part_chest + 1] = {e.part, e.e, e.x, e.y} end
    if e.pilot == "lab" and st.hand then st.pilot.labs[#st.pilot.labs + 1] = e end
    if e.pilot == "chest" then st.pilot.chest = e.e elseif e.n == "lab" and not e.pilot then st.lab_up = true; st.pilot_from = st.pilot_from or e.e end
  end
  if u.kind == "freight" then X.loaded(st) end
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
      table.remove(st.queue); table.insert(st.queue, 1, s.unit.id)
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

-- What the grid can really give: boilers count once they hold both coal and water.
local function generation(st)
  if st.gen_bench then return st.gen_bench end
  if not st.gen_t or game.tick - st.gen_t >= 600 then
    st.gen_t = game.tick
    local n = 0
    for _, b in pairs(E.surface().find_entities_filtered{name = "boiler", force = "player"}) do
      if b.get_fuel_inventory().get_item_count() > 0 and b.get_fluid_count("water") > 1 then n = n + 1 end
    end
    -- a panel gives 42 kW over a day and a night
    st.gen = (st.hand and 0 or 10) + 1.8 * n + 0.042 * E.surface().count_entities_filtered{name = "solar-panel", force = "player"}
  end
  return st.gen
end

local function milestones(st)
  local f = E.force()
  local stats = f.get_item_production_statistics(storage.world or "nauvis")
  local function hit(name) if not st.miles[name] then st.miles[name] = game.tick - st.t0; E.log{event = "milestone", name = name} end end
  for name, item in pairs{plastic = "plastic-bar", advanced = "advanced-circuit", red = "automation-science-pack", green = "logistic-science-pack",
    blue = "chemical-science-pack", purple = "production-science-pack", steel = "steel-plate",
    military = "military-science-pack", utility = "utility-science-pack", processing = "processing-unit", structure = "low-density-structure"} do
    if not st.miles[name] then
      st.base[item] = st.base[item] or stats.get_input_count(item)
      if stats.get_input_count(item) > st.base[item] then hit(name) end
    end
  end
  -- from here on the mall makes every part itself, whatever the starting chest held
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
local function study(st)
  local f = E.force()
  if game.tick % 60 >= st.cfg.plan_every then return end
  if st.hand then Hand.triggers(st) end
  if not (st.lab_up or Pilot.stands(st)) then return end
  local goals = st.cfg.goals
  -- Packs from other planets come by the shipload. Labs that wait three minutes for the next one do something else for ten.
  st.stalled = st.stalled or {}
  local r, w = f.current_research, st.study_at
  if not r then st.study_at = nil
  elseif not w or w[1] ~= r.name or w[2] ~= f.research_progress then st.study_at = {r.name, f.research_progress, game.tick}
  elseif game.tick - w[3] > 10800 then
    for _, g in pairs(r.research_unit_ingredients) do if X.OUTER[g.name] then
      st.stalled[r.name], st.study_at = game.tick + 36000, nil
      if st.studied[st.study_i] then st.studied[st.study_i] = nil end
      f.research_queue = {}
      break
    end end
  end
  -- the endless goal at the end of the list, or an extra, fills the time until something better can start
  if f.current_research and st.study_i == -1 then st.learn_t = game.tick end
  -- nothing could be studied a moment ago: with an engineer the search is worth only one look in ten seconds
  if st.hand and (st.study_wait or 0) > game.tick and not f.current_research then return end
  st.study_wait = game.tick + 600
  -- a new game goes straight for blue science and from there for robots: one after the other, whatever else the build could use. What was begun while
  -- the packs for the next of them were not there yet keeps its progress and waits
  local begun = st.hand and st.cfg.known and not st.crew_up
  for _, n in ipairs(begun and st.cfg.scratch.first or {}) do begun = begun and f.technologies[n].researched end
  local path = begun and K.road({}, st.cfg.scratch.path) or {}
  if f.current_research and begun and game.tick % 300 < st.cfg.plan_every then
    local on = false
    for _, n in ipairs(path) do on = on or n == f.current_research.name end
    if not on then st.study_i = 0 end
  end
  if f.current_research and (not (st.study_i == #goals or st.study_i == 0) or game.tick % 300 >= st.cfg.plan_every) then return end
  local stats = f.get_item_production_statistics(storage.world or "nauvis")
  -- made at least once since the start: a full belt stops its machines, so what flows this minute says nothing
  local function made(name)
    if name == S.PACK then return st.miles.space end
    if X.OUTER[name] then return st.outer_in and st.outer_in[name] or false end
    if Pilot.stands(st) and Pilot.PACKS[name] then return not K.locked(name) end
    st.base[name] = st.base[name] or stats.get_input_count(name)
    return stats.get_input_count(name) > st.base[name]
  end
  local function open(n, packs)
    local t = f.technologies[n]
    if not t or not t.enabled or t.researched or t.prototype.research_trigger or (st.stalled[n] or 0) > game.tick then return false end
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
      local q = K.road({}, first)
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
  for i, n in ipairs(goals) do
    if i < #goals and not st.studied[i] then
      if open(n, i > 1 or st.cfg.known) then if take(n, i) then st.studied[i] = true; return end
      -- what later goals build on waits until mining productivity 4 is through
      elseif st.cfg.known and st.lab_up and (i == 1 or st.miles.mp4) then
        for _, p in ipairs(K.road({}, {n})) do if p ~= n and open(p, true) and take(p, -1) then return end end
      end
    end
  end
  -- the way to mining productivity 4 comes before anything that only helps, even when that is half done
  if st.cfg.known and not st.miles.mp4 and st.study_i == 0 and open(goals[#goals], true) and take(goals[#goals], #goals) then return end
  if st.cfg.known and st.lab_up and (not f.current_research or st.study_i == #goals) and (#st.queue > 0 or st.hand) and (st.miles.mp4 or not open(goals[#goals], true)) then
    for _, n in ipairs(st.cfg.extras) do if open(n, true) and take(n, 0) then return end end
    -- nothing better to do: a start on what later goals need, given up as soon as something of the above can go on
    for i = 2, #goals - 1 do for _, n in ipairs(K.road({}, {goals[i]})) do if open(n, true) and take(n, 0) then return end end end
  end
  if not f.current_research and open(goals[#goals], st.cfg.known) then take(goals[#goals], #goals) end
end
-- Ore runs out. When a third of a line's drills stand on bare ground a fresh strip is drawn on what is left of the patches and
-- feeds the old one from behind; the idle drills are taken up and used again.
local function strip_drills(s)
  local list = {}
  for _, r in ipairs(s.run) do for q, d in ipairs(B.STRIP) do if r.keep[q] then list[#list + 1] = s.F:ent("electric-mining-drill", d[1], 7 * r.m + d[2], d[3], 3, 3) end end end
  return list
end
local promote
local function refill(st)
  if not st.cfg.refill or (game.tick - st.t0) % 3600 >= st.cfg.plan_every then return end
  local s, dry = E.surface(), defines.entity_status.no_minable_resources
  local lines = {}
  for _, d in ipairs(st.designs) do
    for key, L in pairs(d.lines) do if L.drawn then lines[#lines + 1] = {key = key, line = L, strip = L.strip} end end
    for i, b in ipairs(d.steam or {}) do if b.mod == 0 or b.drawn == b.modules then lines[#lines + 1] = {key = "steam", line = b, strip = b.strip, i = i} end end
  end
  table.sort(lines, function(p, q) if p.key ~= q.key then return p.key < q.key end return (p.i or 0) < (q.i or 0) end)
  for _, x in ipairs(lines) do
    local L = x.line
    if game.tick - (L.dug or -1e9) > 36000 * min(4, 1 + (L.vain or 0)) then
      L.strips = L.strips or {x.strip}
      local dead, all = {}, 0
      for _, q in ipairs(L.strips) do for _, e in ipairs(strip_drills(q)) do
        local m = s.find_entity(e.n, {e.x, e.y})
        if m then all = all + 1; if m.status == dry then dead[#dead + 1] = e end end
      end end
      local rest = type(L.drawn) == "table" and L.drawn.mod or 0
      if #dead > 0 and #dead >= all / 3 and rest > 0 then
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
        E.log{event = "refill", line = x.key, dead = #dead, of = all, got = L.drawn.drills - all, opened = rest}
        E.add(st, {kind = "clear", ents = {}, remove = dead})
        local ids = {}
        for i = n0 + 1, #st.units do ids[#ids + 1] = i end
        promote(st, ids)
        return
      elseif #dead > 0 and #dead >= all / 3 then
        L.dug = game.tick
        local new, run = D.refill(st, L, max(6, #dead), x.key)
        E.log{event = "refill", line = x.key, dead = #dead, of = all, got = new and new.count, belts = run and #run, why = not new and run or nil}
        L.vain = not new and (L.vain or 0) + 1 or nil
        if new then
          L.strips[#L.strips + 1] = new
          local kind, n0 = x.key .. "-mine", #st.units
          E.emit(st, x.key .. "-belt", run, {nowire = true, size = 40})
          for i = #new.run, 1, -1 do
            local r, below = new.run[i], new.run[i + 1]
            if below then for m = r.m + 1, below.m - 1 do E.emit(st, kind, B.strip_module(new.F, m, {})) end end
            E.emit(st, kind, B.strip_module(new.F, r.m, r.keep))
          end
          E.add(st, {kind = "clear", ents = {}, remove = dead})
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

-- The second bus opens once the first one has reached its goal and the robots are free.
local function expand(st)
  if not st.D2 or st.campus_t then return end
  -- upgrades go on for ever: they keep nobody from building on
  -- (an engineer does not wait for the last piece either: once all that is left of the order waits for the labs, or for a roboport's red circuits, the
  -- next bus begins)
  for _, id in ipairs(st.queue) do
    local u = st.units[id]
    if not st.hand then return end
    local wait = not (u.stage or u.base)
    for n in pairs(u.bom) do wait = wait or K.locked(n) end
    for _, e in pairs(u.ents) do wait = wait or e.recipe and K.locked(e.recipe) end
    if not wait then return end
  end
  if st.hand and not (st.lab_up and st.robots_up) then return end
  if st.cfg.campus_from == "mp4" and not st.miles.mp4 or not st.miles.research then return end
  T.survey(E.surface())   -- the survey is not part of a save
  open_campus(st)
end
local STEADY = {cargo = true, robots = true, hangar = true, solar = true, steam = true, port = true, retire = true, ["steam-mine"] = true}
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
-- Red circuits go to blue science first. Until robots are known nothing that is built takes any, and a chest that fills with four hundred of them kept the
-- packs that lead to robots waiting for half an hour: its arm is wired to the chest and stops at twenty.
local function hold_back(st)
  if not st.hand or game.tick % 300 >= st.cfg.plan_every then return end
  local t = st.designs[1].taps["advanced-circuit"]
  local arm, box = t and t.drawn and t.ents[3].e, t and t.ents[4].e
  if not (arm and arm.valid and box and box.valid) then return end
  local want = K.locked("construction-robot")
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
  expand(st)
  S.tick(st); S.grow(st, select(2, G.target(st)))
  refill(st)
  more_oil(st)
  G.tick(st, function(key) return open_line(st, key) end, power_up)
  if st.hand and game.tick % 1200 < st.cfg.plan_every then E.strays(st) end
  if #st.dark > 0 then E.light(st) end
  sunrise(st)
  if net then depots(st, net); Fleet.robots(st, net, promote) end
  hold_back(st)
  Fleet.first(st, promote)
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
  MRP.refresh(st)
  -- a product with its own line is no longer made in the mall while its tap delivers
  for item, c in pairs(st.tap_belt) do if c.valid then
    -- a trickle is gone from the belt before anyone looks: what lies in the chest counts too
    local chest = st.tap_chest[item]
    if c.get_transport_line(1).get_item_count(item) + c.get_transport_line(2).get_item_count(item) > 0
      or chest and chest.valid and chest.get_inventory(defines.inventory.chest).get_item_count(item) > 0 then st.tapped[item] = game.tick end
    if st.tapped[item] and game.tick - st.tapped[item] < 1200 then st.rate[item] = st.cfg.tap_rate end
  end end
  for _, q in ipairs(st.part_chest) do if q[2].valid then
    if q[2].get_inventory(defines.inventory.chest).get_item_count(q[1]) > 0 then st.tapped[q[1]] = game.tick end
    if game.tick - (st.tapped[q[1]] or -1e9) < 1200 then st.rate[q[1]] = st.cfg.tap_rate end
  end end
  local stock = {}
  -- (an engineer counts every chest, those the robots see included; while it is on another planet only what robots reach is of any use)
  local alone = not st.hand or st.hand.away
  for _, c in pairs(net and alone and net.get_contents() or {}) do if c.quality == "normal" then stock[c.name] = c.count end end
  if not alone then for n, q in pairs(Hand.stock(st)) do stock[n] = (stock[n] or 0) + q end end
  st.stock_seen = stock
  local left = {}
  for k, v in pairs(stock) do left[k] = max(0, v - (st.ghosted[k] or 0) - (st.pending[k] or 0) - (st.reserved[k] or 0)) end
  -- What the colonies order comes first and is set aside: the freighter waits for it, while belts can be swapped for better ones and solar fields put up
  -- at home any time.
  local order = {}
  for _, q in ipairs(st.standing or {}) do
    local have = min(left[q[1]] or 0, q[2])
    if have > 0 then left[q[1]] = left[q[1]] - have end
    if q[2] > have then order[#order + 1] = {q[1], q[2] - have} end
  end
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
    for n, q in pairs(st.ghosted) do if (stock[n] or 0) < q then group[#group + 1] = {n, q - (stock[n] or 0)} end end
    if #group > 0 then needs[1] = group end
  end
  -- packs for the first labs come after the pieces of the opening that can be built, and before everything else
  local packs = Pilot.tend(st, MRP.set_requests, st.hand and st.cfg.scratch.packs or ceil(12 * MRP.slow()))
  -- what the workshop works up besides plates the mall makes
  for _, b in ipairs(st.benches or {}) do if b.cap then
    local group = {}
    for _, q in ipairs(b.fill) do if q.lack and not q.item:find("%-plate$") then group[#group + 1] = {q.item, q.lack} end end
    if #group > 0 then needs[#needs + 1] = group end
  end end
  if packs and #st.queue == 0 then needs[#needs + 1] = packs; packs = nil end
  if st.orbit_lack then local group = {}; for n, q in pairs(st.orbit_lack) do group[#group + 1] = {n, q} end; table.insert(needs, 1, group) end
  measure(st)
  -- machines that stand idle now will run later: hold back at the usual share of everything switched on, whatever flows today
  if #st.queue == 0 then st.settled = true end
  st.live_mw = max(live(st), (st.hand and 0 or 5) + (st.settled and st.cfg.duty_late or st.cfg.duty) * (st.full_mw or 0))
  local seen, cap = 0, generation(st) * st.cfg.power_ceiling
  -- pieces that wait for the labs let others pass, but only those of the next step: the further ahead robots build, the later the
  -- first step is done. The reach grows while there is nothing left to study, since then the way to the next pack lies further back.
  local wall, clear
  local ahead = st.cfg.ahead + (st.pilot and not st.pilot.chest and 0 or floor((game.tick - (st.learn_t or st.t0)) / 3600))
  local window = st.cfg.window_units
  if st.hand then local w = st.cfg.scratch.window; window = st.queue[1] and (st.units[st.queue[1]].stage or 0) == 0 and w[1] or w[2] end
  -- With parts lying about, an engineer loads up for many pieces and stays out: beyond the window whatever takes less than half of what is there
  -- may be put down as well.
  local bulk = st.hand and #st.active < st.cfg.scratch.bulk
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
  if st.hand and st.cfg.scratch.focus then
    local labs
    local steps = {}
    for _, id in ipairs(st.queue) do
      local u = st.units[id]
      if (u.stage or u.base) and u.kind ~= "retire" and u.kind ~= "clear" and u.kind ~= "up-tier" and u.kind ~= "store" then
        local open = true
        for n in pairs(u.bom) do open = open and not K.locked(n) end
        -- (machines that stand and may not work yet count for the labs too)
        local asleep = u.gives and K.locked(u.gives)
        for _, e in pairs(u.ents) do asleep = asleep or e.recipe and K.locked(e.recipe) end
        -- (a first cell stands on that ground and goes only when the belts bring what it digs: that may be many steps away)
        for d in pairs(u.after or {}) do asleep = asleep or not st.units[d].done; open = open and st.units[d].done end
        if asleep and not next(u.after or {}) then labs = min(labs or 1e9, u.stage or 0) end
        if u.kind == "road" then   -- (poles for roboports: only what hangs from them pulls them forward)
        elseif open then front = min(front or 1e9, u.stage or 0); steps[u.stage or 0] = true elseif not next(u.after or {}) then labs = min(labs or 1e9, u.stage or 0) end
      end
    end
    -- Packs made by hand are the dearest thing of all: they wait until a step close by cannot go on without the labs.
    if packs and front and (labs or 1e9) > front + 2 then packs = nil end
    st.labs_for = labs
    if front == 0 then front = nil end   -- (the first base has an order of its own)
    -- Nothing of the step in front could be started for two minutes: one part is missing, and the next step need not wait for it. After two more the one
    -- after that joins in.
    if front ~= st.low then st.low, st.front_t = front, game.tick end
    -- (with robots at work, two at a time)
    local more = front and floor((game.tick - st.front_t) / 7200) + (st.crew_up and 1 or 0) or 0
    for i = (front or 0) + 1, front and (st.last or #st.cfg.order) or 0 do if more > 0 and steps[i] then front = i; more = more - 1 end end
    -- wood for all the poles of this step and the next: one walk to the trees
    local sticks = 0
    for _, id in ipairs(st.queue) do local u = st.units[id]; if front and (u.stage or 0) <= front + 1 and u.kind ~= "road" then sticks = sticks + (u.bom["small-electric-pole"] or 0) end end
    st.sticks = front and sticks - (left["small-electric-pole"] or 0) or nil
  end
  st.front = front
  local hang = {}
  if front then
    local function pull(id) for d in pairs(st.units[id].deps or {}) do if not st.units[d].done and not hang[d] then hang[d] = true; pull(d) end end end
    for _, id in ipairs(st.queue) do local u = st.units[id]; if (u.stage or 0) <= front and u.kind ~= "road" then pull(id) end end
  end
  -- for the log: the steps of the order that stand
  if game.tick % 600 < st.cfg.plan_every then
    local open, last = {}, 0
    for _, u in ipairs(st.units) do if u.stage then last = max(last, u.stage); if not u.done then open[u.stage] = true end end end
    st.steps = st.steps or {}
    for i = 1, last do if not open[i] and not st.steps[i] then st.steps[i] = game.tick; local o = st.cfg.order[i]; E.log{event = "step", step = i, what = o and o[1] .. " " .. tostring(o[2])} end end
  end
  -- An idle mall works ahead of the window, so that a trip starts with full pockets. Only from plates nobody nearer is waiting for; and while the
  -- build waits for the labs only with gears and circuits to spare, which otherwise come out of green science.
  local plenty = st.study_why ~= "build" or (left["iron-gear-wheel"] or 0) > 150 and (left["electronic-circuit"] or 0) > 150
  local later, looked, look = {}, 0, st.hand and st.lab_up and plenty and (left["iron-plate"] or 0) > 300 and st.cfg.scratch.look or 0
  local spill = front and st.cfg.scratch.spill and game.tick - (st.front_t or 0) > st.cfg.scratch.spill
  for i, id in ipairs(st.queue) do
    local u = st.units[id]
    local rich = false
    if bulk and #st.active < st.cfg.scratch.bulk and not (wall and (u.stage or 0) > wall + ahead) and ((u.stage or 0) > 0 or st.lab_up or st.gen_bench) and next(u.bom) then
      rich = true
      for n, q in pairs(u.bom) do if (left[n] or 0) < 2 * q + 4 then rich = false; break end end
    end
    -- (rockets are loaded whatever else is stuck)
    local near = seen < window or rich
    -- (hands with next to nothing to do put down what lies ready for the steps after it: a step that waits for the labs or for steel would hold up everything)
    if front then near = (u.stage or 0) <= front and u.kind ~= "road" or hang[id] or u.first or u.kind ~= "road" and rich and spill and #st.active < 6 or false end
    if not near and u.kind ~= "freight" or wall and not front and (u.stage or 0) > wall + ahead then
      keep[#keep + 1] = id
      if looked < look and not wall then
        looked = looked + 1
        for n, q in pairs(u.bom) do if not K.locked(n) then later[n] = (later[n] or 0) + q end end
      end
    else
      local ready = st.hand and true or not u.frame or not st.posts[u.frame] or st.posts[u.frame].active
      -- (robots need the pole before the roboport; an engineer sets a whole line of poles on one walk)
      for id2 in pairs(u.deps or {}) do local v = st.units[id2]; if not v.done and not (st.hand and not st.hand.away and v.placed) then ready = false end end
      local ok = true
      -- a start that has yet to learn about chests spends them strictly in order: the build is laid out to come by with what there is
      local kept = not st.hand and not u.vital and not st.tapped["advanced-circuit"] and not K.locked("passive-provider-chest") and st.vital_open or 0
      local barred = false   -- a part nobody knows how to make yet: the piece waits for the labs and keeps no other one waiting
      local function usable(n) return max(0, (left[n] or 0) - (n == "passive-provider-chest" and kept or 0)) end
      for n, q in pairs(u.bom) do if usable(n) < q then ok = false; barred = barred or K.locked(n) end end
      if not u.poles and not barred then seen = seen + 1 end
      -- out of chests nobody can make yet: those of the robot-fed cells come back now
      if st.retire and MRP.slow() > 1 and not st.tapped["advanced-circuit"] and (u.bom["passive-provider-chest"] or 0) > usable("passive-provider-chest") then
        for _, id2 in pairs(st.retire) do local r = st.units[id2]; if r.placed then r.urgent = r.urgent or game.tick end end
      end
      -- (an engineer makes them by hand, one thing after another: they come right after the next piece)
      if packs and ((u.stage or 0) > 0 or st.hand and #needs >= 1) then needs[#needs + 1] = packs; packs = nil end
      -- (roboports have time: before the first robots nothing waits for the poles they will hang from)
      if barred and u.kind == "road" and st.hand and not st.crew_up then
      elseif barred then
        wall = wall or u.stage or 0
        -- what nobody can make again is kept for the first piece that needs it
        for n, q in pairs(u.bom) do if K.locked(n) then left[n] = max(0, (left[n] or 0) - q) end end
      end
      for id2 in pairs(u.after or {}) do
        local r = st.units[id2]
        if not r.done then ready = false; clear = clear or id2; r.urgent = r.urgent or game.tick end
      end
      if u.kind == "freight" and X.busy(st) then ready = false end
      if u.kind == "retire" and game.tick - (st.tapped[u.tag] or -1e9) > 1200 then ready = false end
      if u.mw > 0.2 and not STEADY[u.kind] and st.live_mw + u.mw > cap and u.mw > 0.2 and game.tick - st.t0 > 5400 then ready = false; held = held or i end
      -- with every robot out, one more open piece only holds up those before it
      if (st.robots_out and #st.active >= st.cfg.crew or st.hand and #st.active >= (front and st.cfg.scratch.bulk or st.cfg.scratch.open) and not rich) and not u.vital and not u.poles then ready = false end
      if ok and ready then
        st.live_mw = st.live_mw + u.mw
        st.full_mw = (st.full_mw or 0) + u.mw
        if u.mw > 0 then st.fresh[#st.fresh + 1] = {game.tick, u.mw} end
        E.place(st, u)
        if front and (u.stage or 0) <= st.low then st.front_t = game.tick end
        if u.vital then st.vital_open = st.vital_open - 1 end
        for n, q in pairs(u.bom) do left[n] = left[n] - q end
      else
        keep[#keep + 1] = id
        local group = {}
        if not barred then for n, q in pairs(u.bom) do
          local have = min(usable(n), q)
          if have > 0 then left[n] = left[n] - have end
          if q > have then group[#group + 1] = {n, q - have} end
        end end
        if #group > 0 then needs[#needs + 1] = group end
      end
    end
  end
  if packs then needs[#needs + 1] = packs end
  if #order > 0 then table.insert(needs, 1, order) end
  if next(later) then
    local names = {}
    for n in pairs(later) do names[#names + 1] = n end
    table.sort(names)
    for _, n in ipairs(names) do
      local lack = min(later[n], n == "transport-belt" and 400 or prototypes.item[n].stack_size) - (left[n] or 0)
      if lack > 0 then needs[#needs + 1] = {{n, lack}} end
    end
  end
  st.queue = keep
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
  if held and tight and game.tick - (st.promoted or -1e9) > 1800 then
    st.promoted = game.tick
    local first, on_way = {}, false
    for _, id in ipairs(st.queue) do
      local k = st.units[id].kind
      if k:find("^steam") or k == "water" then first[#first + 1] = id; if k == "steam" then promote(st, first); on_way = true; break end end
      if k == "solar" then on_way = true end
    end
    -- everything drawn already stands and it is still not enough: another steam module, or five more fields of panels
    if not on_way then
      local n0 = #st.units
      if not add_steam(st) then for _ = 1, 5 do if not Fleet.solar(st) then break end end end
      local ids = {}
      for i = n0 + 1, #st.units do ids[#ids + 1] = i end
      if #ids > 0 then promote(st, ids) end
    end
  end
  -- nothing placed for two minutes: what the first piece in line waits for may stand further back than the window reaches
  if #st.active > 0 or #st.queue == 0 then st.moved = game.tick end
  if game.tick - (st.moved or game.tick) > 7200 then st.moved = game.tick; promote(st, {st.queue[1]}) end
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
  "processing-unit", "low-density-structure", "flying-robot-frame", "battery", "electric-engine-unit", "solid-fuel"}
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
  for i = 1, #line do local u = st.units[line[i]]; head[i] = {u.kind, u.frame and not (st.posts[u.frame] or {active = true}).active and "port" or nil, u.bom} end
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
    local main = E.surface().find_entities_filtered{name = "substation", force = "player", limit = 1}[1].electric_network_id
    o.dark = {}
    for _, u in ipairs(st.units) do if u.done and not u.remove and #o.dark < 6 then for _, e in pairs(u.ents) do
      if E.WIRE[e.n] and e.e and e.e.valid and e.e.electric_network_id ~= main then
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
        late[#late].nets = q; late[#late].main = net.network_id; late[#late].frame = u.frame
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
    for _, u in ipairs(st.units) do if u.done and (u.kind == "green" or u.kind == "red" or u.kind == "gear" or u.kind == "belt" or u.kind == "circuit") then
      for _, e in pairs(u.ents) do if e.recipe and e.e and e.e.valid then
        local k = u.kind .. ":" .. e.recipe .. ":" .. e.e.name:sub(-1) .. ":" .. (names[e.e.status] or "?")
        rows[k] = (rows[k] or 0) + 1
      end end
    end end
  end
  -- what waits in the chests of the taps; -1: no chest yet
  local taps = {}
  for item, c in pairs(st.tap_chest) do taps[item] = c.valid and c.get_inventory(defines.inventory.chest).get_item_count(item) or -1 end
  E.log{event = "report", taps = taps, rows = rows, used = used, chests = chests, hand = st.hand and st.hand.c.valid and {doing = st.hand.doing, at = {floor(st.hand.c.position.x), floor(st.hand.c.position.y)}, stats = st.hand.stats, time = st.hand.time, need = st.hand.need, pocket = st.hand.pocket, craft = st.hand.c.crafting_queue_size, burn = #st.hand.burn, todo = #st.hand.todo, dig = st.hand.dig and st.hand.dig.n} or nil, orbit = st.orbit and {step = st.orbit.step, want = st.orbit.want, lack = st.orbit_lack, parts = st.silo and st.silo.valid and st.silo.rocket_parts} or nil, far = X.report(st), pulls = st.pulls, lack = st.lack, mall = busy, late = late, flow = flow, built = st.built, planned = st.planned, queue = #st.queue, active = #st.active, idle = st.idle, made = made, stock = stock, short = st.short, waiting = st.why,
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
    local eei = s.create_entity{name = "electric-energy-interface", position = {m.x + 9, m.y + 13}, force = f}
    local p = s.create_entity{name = "substation", position = {m.x + 12, m.y + 13}, force = f}
    eei.electric_buffer_size = 1e10; eei.power_production = 1e10; st.anchor = p
    st.grid[#st.grid + 1] = {x = m.x + 12, y = m.y + 13, r = 18}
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
  for _ = 1, 40 do for _, t in ipairs(list) do if not t.researched then local open = true; for _, p in pairs(t.prerequisites) do open = open and p.researched end; if open then t.researched = true end end end end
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
  local names = {}
  for n, r in pairs(f.recipes) do if r.enabled and prototypes.item[n] and prototypes.item[n].weight <= 1e6 then names[#names + 1] = n end end
  for _, n in pairs{"coal", "stone", "iron-ore", "copper-ore"} do names[#names + 1] = n end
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
  if not site_mall(st) then E.log{event = "design_failed", why = "mall"}; st.dead = true; if script.test_arg then script.finish_test(false) end return end
  st.designs = {st.D}
  -- a second bus is drawn while the ground is still free, and built later
  if st.cfg.campus and not D.campus(st) then E.log{event = "campus_failed"} end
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
  E.log{event = "start", mall = st.mall, units = #st.units, bill = total, fail = st.fail or 0, cfg = st.cfg}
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
  if st.cfg.bench == "planets" and t % 60 == 0 then
    if st.silo.valid and st.silo.rocket_silo_status == defines.rocket_silo_status.building_rocket then st.silo.rocket_parts = 50 end
    local way = st.cfg.learn_at or 600   -- the labs find the planets
    for i, w in ipairs(st.cfg.planets) do if t == way * i then E.force().technologies["planet-discovery-" .. w].researched = true end end
  end
  if st.hand then Hand.tick(st) end
  if t % st.cfg.plan_every == 0 then plan(st) end
  X.tick(st)
  if t % st.cfg.report_every == 0 then report(st) end
  -- test aid: write a save in the middle of a run (a server is the only place scripts may do that)
  if st.cfg.save_at and t == st.cfg.save_at then game.server_save("forge-mid") end
  if script.test_arg and (t >= st.cfg.max_ticks or st.miles[st.cfg.stop_at]) then report(st); script.finish_test(true) end
end)

script.on_event(defines.events.on_entity_died, function(e)
  if storage.F and e.entity.force.name == "player" then
    X.died(storage.F, e.entity)
    E.log{event = "died", n = e.entity.name, x = e.entity.position.x, y = e.entity.position.y, cause = e.cause and e.cause.name}
  end
end)
script.on_event(defines.events.on_research_finished, function(e)
  if storage.F and e.research.force == E.force() then
    storage.F.fitted = nil
    storage.F.recipes = nil   -- the mall may know new ones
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
