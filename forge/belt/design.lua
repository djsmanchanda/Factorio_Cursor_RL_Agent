-- Path: forge/belt/design.lua | Purpose: Draw the whole belt factory before the first item is placed.
--
-- Order of work: rates from the recipes, a bus site, assembly rows down the bus, mining strips, smelters between the two,
-- then the belt and pipe runs that join them. Everything is claimed on one occupancy grid, so later pieces cannot collide.
local T = require("terrain")
local E = require("engine")
local B = require("blocks")
local R = require("router")
local frame = require("frame")
local D = {}
local floor, ceil, abs, max, min, huge = math.floor, math.ceil, math.abs, math.max, math.min, math.huge
local function k2(x, y) return x * 4096 + y end

---------------------------------------------------------------- what to make
-- `y` is the output of one pattern in items per second at machine speed 1; a pattern repeats along the row.
-- `belts`: which of the row's belts carries which item. Parts in `inline` are made and handed over inside the row.
local function cell(recipe, inp, opt) local c = {recipe = recipe, inp = inp}; for k, v in pairs(opt or {}) do c[k] = v end; return c end
local ROWS = {
  {key = "circuit", product = "electronic-circuit", y = 4 / 3, pattern = {"W", "C"}, inline = {["copper-cable"] = true},
    belts = {A = "iron-plate", B = "copper-plate"},
    cells = {W = cell("copper-cable", {B = true}, {feeds = true}), C = cell("electronic-circuit", {A = true}, {out = true, takes = {["copper-cable"] = true}})}},
  {key = "gear", product = "iron-gear-wheel", y = 2, pattern = {"G"}, belts = {B = "iron-plate"}, cells = {G = cell("iron-gear-wheel", {B = true}, {out = true})}},
  -- construction parts the mall uses by the hundred get their own area; the product goes straight into a passive chest
  {key = "belt", chest = "transport-belt", pattern = {"T"}, belts = {A = "iron-gear-wheel", B = "iron-plate"}, cells = {T = cell("transport-belt", {A = true, B = true}, {out = true})}},
  {key = "inserter", chest = "inserter", pattern = {"I"}, belts = {A = "iron-gear-wheel", B = "iron-plate", D = "electronic-circuit"},
    cells = {I = cell("inserter", {A = true, B = true, D = true}, {out = true})}},
  {key = "oil"},
  {key = "advanced", product = "advanced-circuit", y = 1 / 3, pattern = {"A", "W", "A"}, inline = {["copper-cable"] = true},
    belts = {A = "electronic-circuit", B = "copper-plate", D = "plastic-bar"},
    cells = {W = cell("copper-cable", {B = true}, {feeds = true}), A = cell("advanced-circuit", {A = true, D = true}, {out = true, takes = {["copper-cable"] = true}})}},
  {key = "red", product = "automation-science-pack", y = 0.4, pattern = {"P", "G", "P"}, inline = {["iron-gear-wheel"] = true},
    belts = {A = "iron-plate", B = "copper-plate"},
    cells = {G = cell("iron-gear-wheel", {A = true}, {feeds = true}), P = cell("automation-science-pack", {B = true}, {out = true, takes = {["iron-gear-wheel"] = true}})}},
  {key = "green", product = "logistic-science-pack", y = 1 / 3, pattern = {"I", "P", "T", "P"}, tail = "I", inline = {inserter = true, ["transport-belt"] = true},
    belts = {A = "electronic-circuit", B = "iron-plate", D = "iron-gear-wheel"},
    cells = {I = cell("inserter", {A = true, B = true, D = true}, {feeds = true}), T = cell("transport-belt", {B = true, D = true}, {feeds = true}),
      P = cell("logistic-science-pack", nil, {out = true, takes = {inserter = true, ["transport-belt"] = true}})}},
  {key = "engine", product = "engine-unit", y = 0.2, pattern = {"P", "X", "P"}, inline = {pipe = true},
    belts = {A = "iron-plate", B = "steel-plate", D = "iron-gear-wheel"},
    cells = {X = cell("pipe", {A = true}, {feeds = true}), P = cell("engine-unit", {B = true, D = true}, {out = true, takes = {pipe = true}})}},
  {key = "blue", product = "chemical-science-pack", y = 1 / 12, pattern = {"P"}, belts = {A = "engine-unit", B = "advanced-circuit", D = "sulfur"},
    cells = {P = cell("chemical-science-pack", {A = true, B = true, D = true}, {out = true})}},
  {key = "module", product = "productivity-module", y = 1 / 15, pattern = {"P"}, belts = {A = "advanced-circuit", B = "electronic-circuit"},
    cells = {P = cell("productivity-module", {A = true, B = true}, {out = true})}},
  {key = "furnace", product = "electric-furnace", y = 0.2, pattern = {"P"}, belts = {A = "steel-plate", B = "advanced-circuit", D = "stone-brick"},
    cells = {P = cell("electric-furnace", {A = true, B = true, D = true}, {out = true})}},
  {key = "rail", product = "rail", y = 8, pattern = {"P", "S", "P"}, inline = {["iron-stick"] = true},
    belts = {A = "iron-plate", B = "stone", D = "steel-plate"},
    cells = {S = cell("iron-stick", {A = true}, {feeds = true}), P = cell("rail", {B = true, D = true}, {out = true, takes = {["iron-stick"] = true}})}},
  {key = "purple", product = "production-science-pack", y = 1 / 7, pattern = {"P"}, belts = {A = "electric-furnace", B = "rail", D = "productivity-module"},
    cells = {P = cell("production-science-pack", {A = true, B = true, D = true}, {out = true})}},
  {key = "lab", pattern = {"L"}, belts = {A = "automation-science-pack", B = "logistic-science-pack", C = "chemical-science-pack", D = "production-science-pack"},
    cells = {L = cell(nil, {A = true, B = true, C = true, D = true}, {machine = "lab"})}},
}
local PACKS = {"automation-science-pack", "logistic-science-pack", "chemical-science-pack", "production-science-pack"}
local RAW = {"steel-plate", "iron-plate", "copper-plate", "stone", "stone-brick", "coal"}
D.PACKS = PACKS

-- Work backwards from the science rate to every supply lane and assembly row.
-- A lane is one production area's output. It carries at most `cap` items a second and feeds at most `fan` different zones;
-- when more zones want the item, another area with its own lane is drawn. The mall is a zone like any other.
local function demand(st)
  local lanes, rows, total = {}, {}, {}
  local cfg = st.cfg
  local speed = prototypes.entity[cfg.machine].get_crafting_speed()
  local function want(item, zone, q)
    lanes[item] = lanes[item] or {}
    total[item] = (total[item] or 0) + q
    for _, l in ipairs(lanes[item]) do
      if l.load + q <= cfg.lane_cap and (l.zones[zone] or l.fan < cfg.fan or zone == "mall") then
        -- the mall drinks from a splitter tap, so it does not count as a zone
        if not l.zones[zone] then l.zones[zone] = 0; if zone ~= "mall" then l.fan = l.fan + 1 end end
        l.zones[zone] = l.zones[zone] + q; l.load = l.load + q; l.uses = l.uses + 1
        return l
      end
    end
    local l = {item = item, load = q, zones = {[zone] = q}, fan = zone == "mall" and 0 or 1, uses = 1, cuts = {}}
    lanes[item][#lanes[item] + 1] = l
    return l
  end
  local function mall(item) local q = cfg.mall[item]; if q then local l = want(item, "mall", q); l.mall = true; l.uses = l.uses - 1 end end
  -- parts a recipe takes from belts per product, looking through parts made inside the row
  local function parts(item, inline)
    local out, gas = {}, 0
    local function walk(it, q)
      local rec = prototypes.recipe[it]
      for _, g in pairs(rec.ingredients) do
        local n = g.amount * q / rec.products[1].amount
        if g.name == "petroleum-gas" then gas = gas + n
        elseif inline and inline[g.name] then walk(g.name, n)
        elseif g.type == "item" then out[g.name] = (out[g.name] or 0) + n end
      end
    end
    walk(item, 1)
    return out, gas
  end
  local packs = {}
  for i = #ROWS, 1, -1 do
    local r = ROWS[i]
    rows[i] = {}
    if r.chest then
      local take = cfg.parts[r.key]
      if take then
        local per, inp, need = parts(r.chest), {}, {}
        for slot, item in pairs(r.belts) do need[slot] = per[item] * cfg.parts_rate[r.key]; inp[slot] = want(item, r.key, need[slot] * take) end
        rows[i][1] = {take = take, inp = inp, side = 1, need = need, rate = cfg.parts_rate[r.key]}
      end
    elseif r.key == "lab" then
      local n = ceil(cfg.rate * 60 / (1 + E.force().laboratory_speed_modifier) + 0.4)
      local k = ceil(n / cfg.row_cells)
      for q = 1, k do
        local take = ceil(n / k)
        local inp = {}
        for slot, item in pairs(r.belts) do inp[slot] = want(item, "lab", cfg.rate / k) end
        local need = {}
        for slot in pairs(r.belts) do need[slot] = cfg.rate / k / take end
        rows[i][q] = {take = take, inp = inp, side = q, need = need}
      end
    elseif r.key == "oil" then
      mall("plastic-bar"); mall("sulfur")
      local per, gas = parts("plastic-bar")
      local sper, sgas = parts("sulfur")
      local n = 0
      for q, l in ipairs(lanes["plastic-bar"]) do
        -- one block gives 6 plastic a second on one side of the bus
        local k = max(1, ceil(l.load / 6.5))
        for _ = 1, k do
          n = n + 1
          local rate = l.load / k
          local g = rate * gas + (n == 1 and (total.sulfur or 0) * sgas or 0)
          rows[i][#rows[i] + 1] = {out = l, inp = {coal = want("coal", "plastic", rate * per.coal)}, np = ceil(rate / 2 - 0.02), nr = ceil(g / 9 - 0.02), sulfur = n == 1 and lanes.sulfur[1] or nil, side = n, gas = g, coal = per.coal, rate = rate}
        end
      end
    else
      mall(r.product)
      local per = parts(r.product, r.inline)
      local most = floor((cfg.row_cells - (r.tail and 1 or 0)) / #r.pattern)
      for q, l in ipairs(lanes[r.product] or {}) do
        local n = max(1, ceil(l.load / (r.y * speed) - 0.02))
        -- inserters fill one half of a belt: above 7 items a second the rows stand on both sides of the bus
        local k = max(ceil(n / most), l.load > 7 and 2 or 1)
        n = max(n, k)
        local left, rate = n, l.load / n
        for j = 1, k do
          local take = ceil(left / (k - j + 1))
          left = left - take
          local inp = {}
          for slot, item in pairs(r.belts) do inp[slot] = want(item, r.key, per[item] * rate * take) end
          local need = {}
          for slot, item in pairs(r.belts) do need[slot] = per[item] * rate end
          rows[i][#rows[i] + 1] = {out = l, inp = inp, take = take, side = j, need = need, rate = rate}
        end
      end
    end
  end
  for _, item in ipairs(RAW) do mall(item) end
  return {lanes = lanes, rows = rows, total = total}
end

---------------------------------------------------------------- bus
local function lane_live(b, k, v)
  for _, l in ipairs(b.lanes[k] or {}) do if v >= l.v0 and (not l.v1 or v <= l.v1) then return true end end
  return false
end
local function open(st, b, tmp, u, v)
  if u >= 0 and u < b.w and u % 3 == 1 then
    if lane_live(b, (u - 1) / 3, v) then return false end
    for _, n in pairs(tmp.new or {}) do if n.k == (u - 1) / 3 and v >= n.v0 then return false end end
  end
  local x, y = b.F:tile(u, v)
  local k = k2(x, y)
  return not st.occ[k] and not tmp.occ[k] and T.clear(x, y, 1, 1) and T.any_ore(x, y, 1, 1) == 0
end
local function note(tmp, tab, k, val) tmp.log[#tmp.log + 1] = {tab, k, tmp[tab][k]}; tmp[tab][k] = val end
local function undo(tmp, n) for i = #tmp.log, n + 1, -1 do local j = tmp.log[i]; tmp[j[1]][j[2]] = j[3]; tmp.log[i] = nil end end
local function mark(b, tmp, u, v) local x, y = b.F:tile(u, v); note(tmp, "occ", k2(x, y), true) end
-- Straight run along v from u0 to u1, ducking under whatever is in the way. Returns local entities or nil.
local function across(st, b, tmp, u0, u1, v)
  local s = tmp.step
  if (u1 - u0) * s < 0 then return {} end
  local d = s == 1 and 4 or 12
  local function buried(ua, ue)
    for u = ua, ue, s do
      local x, y = b.F:tile(u, v)
      local k = b.axis .. k2(x, y)
      if st.ugb[k] or tmp.ugb[k] then return true end
    end
  end
  local cost, how = {[u1 + s] = 0}, {}
  for u = u1, u0, -s do
    if open(st, b, tmp, u, v) then
      if cost[u + s] then cost[u] = cost[u + s] + 1; how[u] = 0 end
      if u ~= u0 or not tmp.turn then
        for h = 2, 5 do
          local e = u + s * h
          if (u1 - e) * s >= 0 and cost[e + s] and cost[e + s] + 6 + 0.1 * h < (cost[u] or huge) and open(st, b, tmp, e, v) and not buried(u, e) then
            cost[u] = cost[e + s] + 6 + 0.1 * h; how[u] = h
          end
        end
      end
    end
  end
  if not cost[u0] then return nil end
  local out, u = {}, u0
  while (u1 - u) * s >= 0 do
    if how[u] == 0 then out[#out + 1] = b.F:ent("transport-belt", u, v, d); mark(b, tmp, u, v); u = u + s
    else
      local e = u + s * how[u]
      out[#out + 1] = b.F:ent("underground-belt", u, v, d, 1, 1, {io = "input"})
      out[#out + 1] = b.F:ent("underground-belt", e, v, d, 1, 1, {io = "output"})
      mark(b, tmp, u, v); mark(b, tmp, e, v)
      for q = u, e, s do local x, y = b.F:tile(q, v); note(tmp, "ugb", b.axis .. k2(x, y), true) end
      u = e + s
    end
  end
  return out
end

-- Branch of `item` to the bus edge on side `sd` (1 right, -1 left) at row v. The splitter sits one row above.
local function branch_(st, b, tmp, l, sd, v)
  if not l.v0 or v - 1 <= l.v0 or l.flank and (l.flank[v - 1] or l.flank[v]) or l.cuts[v - 1] or tmp.cuts[l.k .. "," .. (v - 1)] then return nil end
  local u = 3 * l.k + 1
  if not open(st, b, tmp, u + sd, v - 1) or not open(st, b, tmp, u + sd, v) then return nil end
  mark(b, tmp, u + sd, v - 1)
  tmp.step, tmp.turn = sd, true
  local run = across(st, b, tmp, u + sd, sd == 1 and b.w - 1 or 0, v)
  tmp.turn = nil
  if not run then return nil end
  note(tmp, "cuts", l.k .. "," .. (v - 1), {lane = l, v = v - 1, sd = sd})
  return run
end
-- Product of a row on side `sd` leaves at row v: opens a lane, or merges into the item's lane through a splitter.
local function deliver_(st, b, tmp, l, sd, v, sideload)
  tmp.step = -sd
  if sideload then
    -- straight into the flank of the lane: fills the half nearest to this side, which the first producer leaves empty
    if not l.v0 or v <= l.v0 + 1 or l.cuts[v] or l.cuts[v - 1] or tmp.cuts[l.k .. "," .. v] then return nil end
    local u = 3 * l.k + 1 + sd
    local run = across(st, b, tmp, sd == 1 and b.w - 1 or 0, u, v)
    if not run then return nil end
    note(tmp, "cuts", l.k .. ",s" .. v, {lane = l, v = v, sd = 0})
    return run
  end
  if l.v0 then
    if v <= l.v0 or l.cuts[v + 1] then return nil end
    local u = 3 * l.k + 1 + sd
    if not open(st, b, tmp, u, v) or not open(st, b, tmp, u, v + 1) or not open(st, b, tmp, u, v + 2) then return nil end
    local from = sd == 1 and b.w - 1 or 0
    local run = across(st, b, tmp, from, u + sd, v)
    if not run then return nil end
    run[#run + 1] = b.F:ent("transport-belt", u, v, 8)
    for q = 0, 2 do mark(b, tmp, u, v + q) end
    note(tmp, "cuts", l.k .. "," .. (v + 1), {lane = l, v = v + 1, sd = sd})
    return run
  end
  local best
  for k = 0, b.k - 1 do
    local ok, u = true, 3 * k + 1
    for _, o in pairs(tmp.new) do if o.k == k then ok = false end end
    for _, o in ipairs(b.lanes[k] or {}) do if not o.v1 or o.v1 >= v - 2 then ok = false end end
    -- the whole new lane must be free as far as anyone has built already
    if ok then for q = v, max(v + 6, b.deep or 0) do if not open(st, b, tmp, u, q) then ok = false; break end end end
    if ok then
      local d = sd == 1 and b.k - k or k
      if not best or d < best.d then best = {k = k, d = d, u = u} end
    end
  end
  if not best then return nil end
  local from = sd == 1 and b.w - 1 or 0
  local run = across(st, b, tmp, from, best.u + sd, v)
  if not run then return nil end
  note(tmp, "new", l, {k = best.k, v0 = v})
  mark(b, tmp, best.u, v)
  return run
end

local function commit(st, b, tmp)
  for k in pairs(tmp.occ) do st.occ[k] = "bus" end
  for k in pairs(tmp.ugb) do st.ugb[k] = true end
  local cuts = {}
  for _, c in pairs(tmp.cuts) do
    if c.sd ~= 0 then c.lane.cuts[c.v] = c.sd else c.lane.flank = c.lane.flank or {}; c.lane.flank[c.v] = true end
    c.lane.last = max(c.lane.last or 0, c.v); cuts[#cuts + 1] = {c.lane, c.v}
  end
  return cuts
end
local function new_tmp() return {occ = {}, ugb = {}, cuts = {}, new = {}, log = {}} end
local function adopt(b, tmp)
  for l, n in pairs(tmp.new) do l.k, l.v0 = n.k, n.v0; b.lanes[l.k] = b.lanes[l.k] or {}; table.insert(b.lanes[l.k], l) end
end

-- Between the bus and a row lies a margin two tiles wide. A belt may cross the bus on any nearby line and then step along
-- its margin column to the line its row wants: A and C in the outer column, B and D in the inner one.
B.MARGIN = 2
local COLUMN = {A = 1, B = 0, C = 1, D = 0}
local function step_over(st, b, tmp, sd, m, v, goal, out)
  -- path from the bus edge at line v to the row edge at line `goal`; out: the product flows the other way
  local function tile(c) return sd == 1 and b.w + c or -1 - c end
  local list, away, down = {}, sd == 1 and 4 or 12, goal > v and 8 or 0
  if v == goal then for c = 0, 1 do list[#list + 1] = {c, v, away} end
  else
    for c = 0, m - 1 do list[#list + 1] = {c, v, away} end
    for q = v, goal + (goal > v and -1 or 1), goal > v and 1 or -1 do list[#list + 1] = {m, q, down} end
    for c = m, 1 do list[#list + 1] = {c, goal, away} end
  end
  local e = {}
  for i, s in ipairs(list) do
    if not open(st, b, tmp, tile(s[1]), s[2]) then return nil end
    -- reversed flow: every belt points at the tile before it
    local d = s[3]
    if out then
      local q = list[i - 1]
      if not q or q[2] == s[2] then d = 16 - away else d = q[2] > s[2] and 8 or 0 end
      if d == 16 then d = 0 end
    end
    e[i] = b.F:ent("transport-belt", tile(s[1]), s[2], d)
  end
  for _, s in ipairs(list) do mark(b, tmp, tile(s[1]), s[2]) end
  return e
end
local branch, deliver = branch_, deliver_
-- ports: list of {slot, item, line, out}. Depth-first over the crossing lines each belt may use.
local RANGE = {A = {0, -1, -2, -3, -4, -5, -6}, B = {0, -1, -2, -3, -4, -5}, C = {0, -1, -2, -3, -4}, D = {0, 1, 2, 3, 4, 5}, SELF = {0}}
local function connect(st, b, tmp, sd, ports, i, acc)
  local q = ports[i]
  if not q then return acc end
  acc.deep = max(acc.deep or 0, i)
  for _, dv in ipairs(RANGE[q.range or q.slot]) do
    if q.flip then dv = -dv end
    local v, n = q.line + dv, #tmp.log
    if v >= 5 and v < b.len + 8 then
      local s = step_over(st, b, tmp, sd, COLUMN[q.slot], v, q.line, q.out)
      local r = s and (q.out and deliver or branch)(st, b, tmp, q.lane, sd, v, q.sideload)
      if r then
        acc[i] = {s, r}
        local done = connect(st, b, tmp, sd, ports, i + 1, acc)
        if done then return done end
      end
      undo(tmp, n)
    end
  end
end
local function flatten(acc) local o = {}; for _, p in ipairs(acc) do for _, l in ipairs(p) do for _, e in ipairs(l) do o[#o + 1] = e end end end return o end

local function rect_ok(st, F, p, q, w, h)
  local x, y, rw, rh = F:rect(p, q, w, h)
  return E.buildable(x, y, rw, rh) and E.rect_free(st, x, y, rw, rh)
end

-- A tap: splitter on the lane, a short branch, one fast inserter, one passive chest for the mall.
local function add_tap(st, b, l, bar)
  local u = 3 * l.k + 1
  for v = l.v0 + 1, l.v0 + 40 do
    for _, sd in ipairs{1, -1} do
      local tmp, ok = new_tmp(), not l.cuts[v] and not (l.flank and (l.flank[v] or l.flank[v + 1]))
      for q = 0, 4 do ok = ok and open(st, b, tmp, u + sd, v + q) end
      if ok then
        for q = 0, 4 do mark(b, tmp, u + sd, v + q) end
        local pole
        for _, c in ipairs{{u + 2 * sd, v + 3}, {u + 2 * sd, v + 2}, {u + 2 * sd, v + 4}, {u + 2 * sd, v + 1}, {u + 2 * sd, v + 5}, {u - sd, v + 3}, {u - sd, v + 2}, {u - sd, v + 4}, {u - sd, v + 1}, {u + sd, v + 5}} do
          if not pole and open(st, b, tmp, c[1], c[2]) then pole = c; mark(b, tmp, c[1], c[2]) end
        end
        if pole then
          l.cuts[v] = sd; l.last = max(l.last or 0, v)
          commit(st, b, tmp)
          return {lane = l, v = v, item = l.item, ents = {b.F:ent("transport-belt", u + sd, v + 1, 8), b.F:ent("transport-belt", u + sd, v + 2, 8, 1, 1, {tapbelt = l.item}),
            b.F:ent("fast-inserter", u + sd, v + 3, 0), b.F:ent("passive-provider-chest", u + sd, v + 4, nil, 1, 1, {bar = bar, tap = l.item}),
            b.F:ent("medium-electric-pole", pole[1], pole[2])}}
        end
      end
    end
  end
end

-- First place down the bus where the row and all its branches fit. Rows sharing an output lane alternate sides.
local function place_row(st, b, r, row)
  local cells = row.take * #r.pattern + (r.tail and 1 or 0)
  local len = B.row_len(cells)
  local sides = row.want and {row.want} or b.flip and {1, -1} or {-1, 1}
  for v0 = 6, b.len - B.ROW_H - 2 do
    for _, sd in ipairs(sides) do
      local F = frame(b.F, sd == 1 and b.w + B.MARGIN or -B.MARGIN, v0, 0, sd == -1)
      if rect_ok(st, F, 0, 0, len, B.ROW_H) then
        local tmp, ports = new_tmp(), {}
        for _, slot in ipairs{"A", "B", "C", "D"} do
          if r.belts[slot] then ports[#ports + 1] = {slot = slot, lane = row.inp[slot], line = v0 + B.SLOT_Q[slot]} end
        end
        if r.product then ports[#ports + 1] = {slot = "C", lane = row.out, line = v0 + 7, out = true} end
        local try = {}
        local acc = connect(st, b, tmp, sd, ports, 1, try)
        if not acc then
          local w = ports[try.deep]
          local k = (w.out and "out:" or "in:") .. w.lane.item
          st.why_not = st.why_not or {}; st.why_not[r.key] = st.why_not[r.key] or {}
          st.why_not[r.key][k] = (st.why_not[r.key][k] or "") .. v0 .. (sd == 1 and "R" or "L") .. " "
        end
        if acc then
          local runs = flatten(acc)
          local cuts = commit(st, b, tmp)
          b.deep = max(b.deep or 0, v0 + B.ROW_H + 5)
          local x, y, w, h = F:rect(0, 0, len, B.ROW_H)
          E.claim_rect(st, x, y, w, h)
          adopt(b, tmp)
          local seq = {}
          for _ = 1, row.take do for _, c in ipairs(r.pattern) do seq[#seq + 1] = c end end
          if r.tail then seq[#seq + 1] = r.tail end
          b.flip = sd == -1
          return {key = r.key, spec = r, F = F, seq = seq, cells = cells, runs = runs, cuts = cuts, v0 = v0, sd = sd, row = row}
        end
      end
    end
  end
end

local function place_oil(st, b, row)
  local len = B.oil_len(row.nr)
  for v0 = 6, b.len - B.OIL_H - 2 do
    for _, sd in ipairs(row.want and {row.want} or {-1, 1}) do
      -- mirrored vertically on the right, so the sulfur plant's water port always faces away from the bus
      local flip = sd == 1
      local F = frame(b.F, sd == 1 and b.w + B.MARGIN or -B.MARGIN, flip and v0 + B.OIL_H or v0, 0, sd == -1, flip)
      local function line(q) return flip and v0 + B.OIL_H - 1 - q or v0 + q end
      if rect_ok(st, F, 0, 0, len, B.OIL_H) then
        local tmp = new_tmp()
        -- three belts leave the block side by side: plastic, coal, sulfur
        local ports = {{slot = "C", lane = row.out, line = line(11), out = true, flip = flip, sideload = row.side % 2 == 0}, {slot = "D", lane = row.inp.coal, line = line(12), flip = flip, range = "SELF"}}
        if row.sulfur then ports[3] = {slot = "D", lane = row.sulfur, line = line(13), out = true, flip = flip} end
        local acc = connect(st, b, tmp, sd, ports, 1, {})
        if acc then
          local cuts = commit(st, b, tmp)
          b.deep = max(b.deep or 0, v0 + B.OIL_H + 5)
          adopt(b, tmp)
          local o = B.oil(F, row.nr, row.np)
          local x, y, w, h = F:rect(0, 0, len - 3, B.OIL_H)
          E.claim_rect(st, x, y, w, h)
          return {F = F, o = o, runs = {plastic = flatten{acc[1]}, coal = flatten{acc[2]}, sulfur = acc[3] and flatten{acc[3]}}, cuts = cuts, v0 = v0, sd = sd, row = row}
        end
      end
    end
  end
end

---------------------------------------------------------------- ore, smelters, blocks beside the bus
local function drill_ok(ore, x, y, least)
  -- (x, y): lowest tile of the 3x3 body; the drill works 5x5
  local n = T.ore(ore, x - 1, y - 1, 5, 5)
  return n >= 12 and T.any_ore(x - 1, y - 1, 5, 5) == n and T.amount(ore, x - 1, y - 1, 5, 5) >= least and T.clear(x, y, 3, 3)
end
-- Tiles from a strip's exit straight on until the belt has left the ore, or nil when something stands in the way.
local function corridor(st, x, y, dir)
  local out = {}
  local dx, dy = R.DX[dir], R.DY[dir]
  for q = 0, 70 do
    local ax, ay = x + q * dx, y + q * dy
    if st.occ[k2(ax, ay)] or not T.clear(ax, ay, 1, 1) then return nil end
    out[#out + 1] = k2(ax, ay)
    if q >= 2 and T.any_ore(ax - 2, ay - 2, 5, 5) == 0 then return out end
  end
end
-- Best straight strip of up to `n` drills on `ore`, with its exit towards (tx, ty).
local function find_strip(st, ore, n, tx, ty, tag)
  local best
  local reach = 230
  for _, rot in ipairs{0, 1, 2, 3} do
    for c = -reach, reach, 1 do
      local wx, wy, ww, wh
      do
        local G = frame(nil, 0, 0, rot)
        local a = (rot == 0 and st.hub.x or rot == 2 and -st.hub.x or rot == 1 and st.hub.y or -st.hub.y) + c
        local bb = (rot == 0 and st.hub.y or rot == 2 and -st.hub.y or rot == 1 and -st.hub.x or st.hub.x)
        wx, wy, ww, wh = G:rect(a - 3, bb - reach, 7, 2 * reach)
        local x2, y2 = min(wx + ww, T.R - 1), min(wy + wh, T.R - 1)
        wx, wy = max(wx, -T.R + 1), max(wy, -T.R + 1); ww, wh = x2 - wx, y2 - wy
      end
      if ww > 0 and wh > 0 and T.ore(ore, wx, wy, ww, wh) >= 60 then for phase = 0, 6 do
      -- local b runs along the flow; modules at 7m + phase
      local F0 = frame(nil, 0, 0, rot)
      local run, count, gap = {}, 0, 0
      local cx, cy = st.hub.x, st.hub.y
      local a0 = (rot == 0 and cx or rot == 2 and -cx or rot == 1 and cy or -cy) + c
      local b0 = (rot == 0 and cy or rot == 2 and -cy or rot == 1 and -cx or cx)
      local m0, m1 = floor((b0 - reach) / 7), floor((b0 + reach) / 7)
      local function close()
        if count >= min(n, 6) then
          local last = run[#run]
          local ex, ey = F0:tile(a0, 7 * last.m + phase + 7)
          if not st.occ[k2(ex, ey)] and T.clear(ex, ey, 1, 1) then
            local way = nil
            local short = max(0, n - count)
            local v = abs(ex - tx) + abs(ey - ty) + short * 30 + #run * 3
            if not best or v < best.v then way = corridor(st, ex, ey, rot == 0 and 3 or rot == 1 and 4 or rot == 2 and 1 or 2); if way then best = {v = v, rot = rot, a = a0, phase = phase, run = run, count = count, exit = {ex, ey}, gate = way} end end
          end
        end
        run, count, gap = {}, 0, 0
      end
      for m = m0, m1 do
        local x, y, w, h = F0:rect(a0 - 3, 7 * m + phase, 7, 7)
        local keep, k = {}, 0
        if T.ore(ore, x, y, w, h) >= 20 and T.clear(x, y, w, h) and E.rect_free(st, x, y, w, h) then
          for q, d in ipairs(B.STRIP) do
            local dx, dy = F0:rect(a0 + d[1], 7 * m + phase + d[2], 3, 3)
            if drill_ok(ore, dx, dy, st.cfg.min_ore or 5000) then keep[q] = true; k = k + 1 end
          end
        end
        if k >= 2 then
          run[#run + 1] = {m = m, keep = keep, n = k}; count = count + k; gap = 0
          -- a full strip slides on towards the exit side: drop drills from the far end
          while count - run[1].n >= n do count = count - run[1].n; table.remove(run, 1) end
          if count >= n then
            local keep_run, keep_count = {}, count
            for i, r in ipairs(run) do keep_run[i] = r end
            local last = run[#run]
            local ex, ey = F0:tile(a0, 7 * last.m + phase + 7)
            if not st.occ[k2(ex, ey)] and T.clear(ex, ey, 1, 1) then
              local v = abs(ex - tx) + abs(ey - ty) + #run * 3
              if not best or v < best.v then local way = corridor(st, ex, ey, rot == 0 and 3 or rot == 1 and 4 or rot == 2 and 1 or 2); if way then best = {v = v, rot = rot, a = a0, phase = phase, run = keep_run, count = keep_count, exit = {ex, ey}, gate = way} end end
            end
          end
        elseif #run > 0 then close() end
      end
      close()
    end end end
  end
  if not best then return nil end
  local F = frame(nil, 0, 0, best.rot)
  -- shift the frame so that module 0 is the one furthest from the exit
  local G = frame(F, best.a, best.phase)
  best.F = G
  best.dir = best.rot == 0 and 3 or best.rot == 1 and 4 or best.rot == 2 and 1 or 2   -- router heading of +b
  st.tag = tag or "strip"
  for _, r in ipairs(best.run) do
    local x, y, w, h = G:rect(-3, 7 * r.m, 7, 7)
    E.claim_rect(st, x, y, w, h)
  end
  best.shut = {}
  for i, k in ipairs(best.gate) do if not st.occ[k] then st.occ[k] = true; best.shut[i] = k end end
  return best
end
local function unshut(st, s) for _, k in pairs(s.shut or {}) do E.set(st, "occ", k, nil) end s.shut = nil end
local function heading(rot) return rot == 0 and 3 or rot == 1 and 4 or rot == 2 and 1 or 2 end  -- +b
local function heading_a(rot) return rot == 0 and 2 or rot == 1 and 3 or rot == 2 and 4 or 1 end -- +a

-- Free rectangle for a block. `score(F)` gets the frame and returns a cost; the cheapest place that is really free wins.
local function find_block(st, w, h, a0, b0, cx, cy, reach, score, keepout, margin)
  local list = {}
  margin = margin or 1
  for rot = 0, 3 do
    for x = floor(cx) - reach, floor(cx) + reach, 3 do for y = floor(cy) - reach, floor(cy) + reach, 3 do
      local F = frame(nil, x, y, rot)
      local rx, ry, rw, rh = F:rect(a0 - margin, b0 - margin, w + 2 * margin, h + 2 * margin)
      if E.buildable(rx, ry, rw, rh) and not (keepout and rx < keepout[1] + keepout[3] and rx + rw > keepout[1] and ry < keepout[2] + keepout[4] and ry + rh > keepout[2]) then
        list[#list + 1] = {score(F, rot), F, rot, rx, ry, rw, rh}
      end
    end end
  end
  table.sort(list, function(p, q) if p[1] ~= q[1] then return p[1] < q[1] end return p[4] * 4096 + p[5] + p[3] * 0.1 < q[4] * 4096 + q[5] + q[3] * 0.1 end)
  for _, c in ipairs(list) do
    if E.rect_free(st, c[4], c[5], c[6], c[7]) then
      local x, y, rw, rh = c[2]:rect(a0, b0, w, h)
      st.tag = "block"
      E.claim_rect(st, x, y, rw, rh)
      return c[2], c[3], c[1]
    end
  end
end

local function run_belt(st, name, sx, sy, sd, gx, gy, gd)
  local e = R.belt(st, sx, sy, sd, gx, gy, gd)
  if not e then E.log{event = "route_failed", what = name, why = R.why, from = {sx, sy}, to = {gx, gy}, at = {tostring(st.occ[k2(sx, sy)]), tostring(st.occ[k2(gx, gy)])}}; return nil end
  st.tag = "run " .. name
  E.claim(st, e)
  return e
end

-- strip -> (smelter -> (second smelter)) -> bus lane, all drawn and joined.
local function draw_line(st, b, L, avoid)
  local hx, hy
  if L.goal then hx, hy = L.goal[1], L.goal[2] else hx, hy = b.F:tile(3 * L.lane.k + 1, -1) end
  local s = L.strip
  local line = {key = L.key, strip = s, runs = {}, item = L.item, lane = L.lane}
  unshut(st, s)
  local sx, sy, sd = s.exit[1], s.exit[2], s.dir
  if L.rows then
    local rows, pair = L.rows, L.pair
    -- ore goes in and plates come out at the same end, so the column can grow away from it
    local b0, last = -B.SMELT_HEAD, (pair and 8 or 3) * rows
    local F, rot = find_block(st, 10, last - b0 + 1, 0, b0, (sx + hx) / 2, (sy + hy) / 2, 110, function(F)
      local ix, iy = F:tile(4, b0)
      local far = 0
      for _, q in ipairs(avoid) do if abs(q[1] - ix) + abs(q[2] - iy) < 14 then far = far + 400 end end
      return far + abs(ix - sx) + abs(iy - sy) + (L.lane.mall and 0.6 or 1) * (abs(ix - hx) + abs(iy - hy))
    end, b.keepout, 2)
    if not F then E.log{event = "no_smelter_site", what = L.key}; return nil end
    local function open_tile(a, bb) local x, y = F:tile(a, bb); E.set(st, "occ", k2(x, y), nil); return x, y end
    line.smelt = {F = F, rows = rows, steel = pair}
    local ix, iy = open_tile(4, b0)
    avoid[#avoid + 1] = {ix, iy}
    -- keep the way out open while the way in is drawn
    local keep = {}
    for q = 0, 2 do
      local x, y = F:tile(5, b0 - q)
      if q == 0 or not st.occ[k2(x, y)] then E.set(st, "occ", k2(x, y), "exit"); keep[#keep + 1] = k2(x, y) end
    end
    local e = run_belt(st, L.key .. " ore", sx, sy, sd, ix, iy, heading(rot))
    if not e then return nil end
    line.runs[1] = e
    for _, k in ipairs(keep) do E.set(st, "occ", k, nil) end
    sx, sy = F:tile(5, b0)
    line.head, line.tap = B.smelter_head(F, L.tap, L.item, L.item == "iron-plate" and 12 or 6)
    sd = (heading(rot) + 1) % 4 + 1
  end
  local gd = L.goal and L.goal[3] or b.head
  local e = run_belt(st, L.key .. " out", sx, sy, sd, hx, hy, gd)
  if not e then return nil end
  line.trunk = e
  return line
end
-- A smelter site that cannot be reached is dropped and the next best one tried.
local function ore_line(st, b, L)
  local avoid = {}
  st.journal = {}
  for _ = 1, L.rows and (L.merge and 4 or 5) or 1 do
    local shut = L.strip.shut
    local line = draw_line(st, b, L, avoid)
    if line then st.journal = nil; return line end
    E.rollback(st, 0); L.strip.shut = shut
  end
  st.journal = nil
end

---------------------------------------------------------------- oil field and water
local function find_wells(st, tx, ty, used)
  local all = E.surface().find_entities_filtered{name = "crude-oil", area = {{-T.R + 30, -T.R + 30}, {T.R - 30, T.R - 30}}}
  local best
  for i = #all, 1, -1 do if used[all[i].position.x * 4096 + all[i].position.y] then table.remove(all, i) end end
  for _, w in pairs(all) do
    local g, sum = {}, 0
    for _, o in pairs(all) do
      if abs(o.position.x - w.position.x) < 24 and abs(o.position.y - w.position.y) < 24 then g[#g + 1] = {x = o.position.x, y = o.position.y, a = o.amount}; sum = sum + o.amount end
    end
    local v = abs(w.position.x - tx) + abs(w.position.y - ty) - min(sum / 3e5, 25) * 8
    if not best or v < best.v then best = {v = v, g = g} end
  end
  if not best then return {} end
  table.sort(best.g, function(p, q) if p.a ~= q.a then return p.a > q.a end return p.x < q.x end)
  return best.g
end
local JACK = {{1, -2}, {2, 1}, {-1, 2}, {-2, -1}}
local function jack_starts(w)
  local s = {}
  for q = 1, 4 do s[q] = {floor(w.x) + JACK[q][1], floor(w.y) + JACK[q][2], q, tag = q} end
  return s
end
local function shore(st, gx, gy)
  local proto = prototypes.entity["offshore-pump"].fluidbox_prototypes[1].pipe_connections[1]
  local s, best = E.surface(), nil
  -- a pump is a little wider than its tile: two side by side cannot both be built
  local function crowded(x, y) for _, p in ipairs(st.pumps) do if max(abs(p[1] - x), abs(p[2] - y)) < 4 then return true end end end
  for _, t in pairs(s.find_tiles_filtered{area = {{-T.R + 40, -T.R + 40}, {T.R - 40, T.R - 40}}, collision_mask = "water_tile"}) do
    local wx, wy = t.position.x, t.position.y
    local d = abs(wx - gx) + abs(wy - gy)
    if not best or d < best.d then
      for try = 0, 19 do
        local q, side = try % 4 + 1, floor(try / 4)
        local x, y = wx + (side > 0 and R.DX[side] or 0), wy + (side > 0 and R.DY[side] or 0)
        if s.can_place_entity{name = "offshore-pump", position = {x + 0.5, y + 0.5}, direction = R.DIR[q], force = "player", build_check_type = defines.build_check_type.manual} then
          local dq = (floor(proto.direction / 4) + q - 1) % 4 + 1
          local ox, oy = x + R.DX[dq], y + R.DY[dq]
          if T.clear(ox, oy, 1, 1) and not crowded(x, y) and E.free(st, {{n = "offshore-pump", x = x + 0.5, y = y + 0.5, d = R.DIR[q]}}) and not st.occ[k2(ox, oy)] and not st.occ[k2(x, y)] and not st.occ[k2(ox + R.DX[dq], oy + R.DY[dq])] then
            best = {d = d + 0.01, e = {n = "offshore-pump", x = x + 0.5, y = y + 0.5, d = R.DIR[q]}, x = ox, y = oy, q = dq}; break
          end
        end
      end
    end
  end
  return best
end
local function water(st, what, gx, gy)
  local s = shore(st, gx, gy)
  if not s then E.log{event = "no_shore", what = what}; return nil end
  E.claim(st, {s.e}); st.pumps[#st.pumps + 1] = {floor(s.e.x), floor(s.e.y)}
  local e = R.pipe(st, {{s.x, s.y, s.q}}, gx, gy)
  if not e then E.log{event = "route_failed", what = what .. " water", why = R.why, from = {s.x, s.y}, to = {gx, gy}}; return nil end
  E.claim(st, e)
  e[#e + 1] = s.e
  return e
end

---------------------------------------------------------------- bus site
local function clusters()
  local bin, n, spots = 16, floor(T.R / 16) - 1, {}
  for _, ore in pairs{"iron-ore", "copper-ore", "coal", "stone"} do
    local s = {}
    for bx = -n, n - 1 do for by = -n, n - 1 do if T.ore(ore, bx * bin, by * bin, bin, bin) > 120 then s[#s + 1] = {bx * bin + 8, by * bin + 8} end end end
    spots[ore] = s
  end
  return spots
end
local WEIGHT = {["iron-ore"] = 3, ["copper-ore"] = 1.4, coal = 1, stone = 0.8}
local function ore_cost(spots, x, y)
  local c = 0
  for ore, w in pairs(WEIGHT) do
    local d = 400
    for _, s in ipairs(spots[ore]) do d = min(d, abs(s[1] - x) + abs(s[2] - y)) end
    c = c + w * d
  end
  return c
end
local function bus_sites(st, spots)
  local list, w, len, arm = {}, 3 * st.cfg.lanes, st.cfg.spine, 4 * st.cfg.row_cells + 4
  for rot = 0, 3 do for x = -240, 240, 8 do for y = -240, 240, 8 do
    local F = frame(nil, x, y, rot)
    local sx, sy, sw, sh = F:rect(-6, -10, w + 12, len + 10)
    if E.buildable(sx, sy, sw, sh) then
      local ax, ay, aw, ah = F:rect(-arm, 6, w + 2 * arm, len)
      if ax > -T.R + 4 and ay > -T.R + 4 and ax + aw < T.R - 4 and ay + ah < T.R - 4 then
        local hx, hy = F:at(w / 2, -40)
        local bad = T.blocked(ax, ay, aw, ah) + T.any_ore(ax, ay, aw, ah)
        list[#list + 1] = {v = ore_cost(spots, hx, hy) + bad * 0.4 + 0.5 * (abs(hx) + abs(hy)), x = x, y = y, rot = rot}
      end
    end
  end end end
  table.sort(list, function(p, q) if p.v ~= q.v then return p.v < q.v end return p.x * 1000 + p.y * 10 + p.rot < q.x * 1000 + q.y * 10 + q.rot end)
  return list
end

---------------------------------------------------------------- the whole design
local function reset(st)
  st.occ, st.fl, st.ug, st.ugb, st.pumps = {}, {}, {}, {}, {}
  for k in pairs(st.start_occ) do st.occ[k] = true end
end

-- Supply lines of one raw lane: how many mining strips and smelter columns feed it.
local function supply(st, item, l, idx)
  local per = 0.5 * (1 + E.force().mining_drill_productivity_bonus)
  local out = {}
  local function drills(q) return max(4, ceil(q * 1.06 / per)) end
  if item == "steel-plate" then
    -- rows count chunks here: four furnaces, a quarter of a plate a second
    local n = max(1, ceil(l.load / st.cfg.steel_line - 0.1))
    local s = l.load / n
    for q = 1, n do out[q] = {key = "steel" .. idx .. "." .. q, ore = "iron-ore", n = drills(5 * s), rows = ceil(s / 0.25 - 0.05), pair = true} end
  elseif item == "stone" or item == "coal" then
    out[1] = {key = item .. idx, ore = item, n = drills(l.load)}
  else
    local ore = item == "iron-plate" and "iron-ore" or item == "copper-plate" and "copper-ore" or "stone"
    local yield = item == "stone-brick" and 0.3125 or 0.625
    out[1] = {key = item:match("^%a+") .. (item == "stone-brick" and "-brick" or "") .. idx, ore = ore, n = drills(l.load * (item == "stone-brick" and 2 or 1)), rows = 2 * max(1, ceil(l.load / yield / 4 - 0.02))}
  end
  for i, L in ipairs(out) do L.item, L.lane = item, l; L.tap = i == 1 and l.mall and L.rows ~= nil end
  return out
end

local prof, prof_name
local function lap(name) if prof then prof.stop(); log({"", "LAP ", prof_name, " ", prof}) end; prof_name = name; prof = name and helpers.create_profiler() or nil end
D.lap = lap
local function attempt(st, site)
  lap("rows")
  st.why_not = nil
  reset(st)
  local dem = demand(st)
  local d = {rows = {}, oils = {}, taps = {}, lines = {}, demand = dem}
  local b = {F = frame(nil, site.x, site.y, site.rot), rot = site.rot, k = st.cfg.lanes, w = 3 * st.cfg.lanes, len = site.len or st.cfg.spine, lanes = {}}
  b.axis = (site.rot % 2 == 0) and "x" or "y"
  b.head = heading(site.rot)
  local kx, ky, kw, kh = b.F:rect(-8, -24, b.w + 16, 30)
  b.keepout = {kx, ky, kw, kh}
  d.bus = b
  local hx, hy = b.F:tile(floor(b.w / 2), -8)
  st.head = {x = hx, y = hy}

  local raw = {}
  for _, item in ipairs(RAW) do for i, l in ipairs(dem.lanes[item] or {}) do raw[#raw + 1] = {item = item, l = l, i = i} end end
  if #raw > b.k then return nil, "raw lanes " .. #raw end
  for i, q in ipairs(raw) do
    local i2 = site.mirror and #raw - i or i - 1
    q.l.k, q.l.v0 = i2 + floor((b.k - #raw) / 2), 0
    b.lanes[q.l.k] = {q.l}
    if q.l.mall and q.item == "stone" then d.taps[q.item] = add_tap(st, b, q.l, q.item == "iron-plate" and 12 or 6) end
  end
  -- roboport slots on both edges of the bus, every 44 tiles
  d.ports = {}
  for v = 1, b.len, 44 do for _, sd in ipairs{-1, 1} do
    local F = frame(b.F, sd == 1 and b.w or 0, v, 0, sd == -1)
    if rect_ok(st, F, 2, 0, 7, 4) then
      local x, y, w, h = F:rect(2, 0, 7, 4)
      E.claim_rect(st, x, y, w, h)
      d.ports[#d.ports + 1] = {F:ent("roboport", 2, 0, nil, 4, 4), F:ent("big-electric-pole", 6, 1, nil, 2, 2), v = v}
    end
  end end

  local function served(row) for _, l in pairs(row.inp) do l.uses = l.uses - 1; if l.uses == 0 then l.v1 = l.last end end end
  local trail = ""
  for i, r in ipairs(ROWS) do
    local side
    for _, row in ipairs(dem.rows[i]) do
      if row.side > 1 and side and row.out then row.want = (row.side % 2 == 1) and side or -side end
      if r.key == "oil" and #dem.rows[i] > 1 then row.want = row.side % 2 == 1 and -1 or 1 end
      local p
      if r.key == "oil" then
        p = place_oil(st, b, row)
        d.oils[#d.oils + 1] = p
        if p then
          row.out.oils = row.out.oils or {}; table.insert(row.out.oils, p)
          if row.sulfur then row.sulfur.oils = {p} end
        end
      else
        p = place_row(st, b, r, row)
        d.rows[#d.rows + 1] = p
        if p and row.out then row.out.rows = row.out.rows or {}; table.insert(row.out.rows, p) end
      end
      if not p then return nil, "row " .. r.key .. " deep " .. (b.deep or 0) .. " " .. trail end
      if row.side == 1 then side = p.sd end
      trail = trail .. r.key .. "@" .. p.v0 .. (p.sd == 1 and "R" or "L") .. (p.cells or "") .. " "
      served(row)
      local l = row.out
      for _, l in pairs{row.sulfur} do if l.mall and not d.taps[l.item] then d.taps[l.item] = add_tap(st, b, l, st.cfg.tap_slots) end end
      if l and l.mall and not d.taps[l.item] then d.taps[l.item] = add_tap(st, b, l, st.cfg.tap_slots) end
    end
  end
  d.trail = trail

  -- lanes exist only as columns so far: put them on the grid, or later runs would cut straight through them
  for k = 0, b.k - 1 do for _, l in ipairs(b.lanes[k] or {}) do
    for v = l.v0, (l.last or l.v0) + 1 do local x, y = b.F:tile(3 * k + 1, v); st.occ[k2(x, y)] = "lane" end
  end end
  lap("mall")
  -- the mall's ground: three strips of machine pairs and a roboport, kept clear with a border until the runs are drawn
  do
    local cx, cy = (st.head.x + 2 * st.base_port.x) / 3, (st.head.y + 2 * st.base_port.y) / 3
    local best
    for x = floor(cx) - 60, floor(cx) + 60, 2 do for y = floor(cy) - 60, floor(cy) + 60, 2 do
      local v = abs(x + 11 - cx) + abs(y + 13 - cy)
      if (not best or v < best.v) and E.buildable(x, y, 23, 27) and E.rect_free(st, x - 2, y - 2, 27, 31) then best = {v = v, x = x, y = y} end
    end end
    if not best then return nil, "mall site" end
    st.tag = "mall"
    E.claim_rect(st, best.x - 2, best.y - 2, 27, 31)
    d.mall = best
  end

  lap("strips")
  -- strips first, so that every line knows where its ore comes from
  local plan = {}
  for _, q in ipairs(raw) do
    local list = supply(st, q.item, q.l, q.i)
    q.l.lines = list
    for j, L in ipairs(list) do
      plan[#plan + 1] = L
      local u, out = 3 * q.l.k + 1, site.mirror and 1 or -1
      -- further supplies join through splitters stacked above the lane head
      local v = -1 - 4 * (#list - 1)
      if j == 1 then L.goal = {b.F:tile(u, v)}; L.goal[3] = b.head
      else
        local at = -1 - 4 * (j - 2) - 1
        -- steel is the outermost lane, so its extra supplies come in from the open side
        L.goal = {b.F:tile(u + out, at - 1)}; L.goal[3] = b.head
        L.merge = {b.F:ent("splitter", min(u, u + out), at, 8, 2, 1)}
        for y = at + 1, at + 3 do if y <= -1 then L.merge[#L.merge + 1] = b.F:ent("transport-belt", u, y, 8) end end
        if at + 1 > -1 then L.merge[#L.merge + 1] = nil end
        L.merge[#L.merge + 1] = b.F:ent("transport-belt", u, at - 1, 8)
        L.merge[#L.merge + 1] = b.F:ent("transport-belt", u, at - 2, 8)
        L.stop = {b.F:tile(u + out, at + 1)}
        -- lead-in: a dozen tiles straight out from the bus, reserved before any other run can close it off
        local inward = out == 1 and 12 or 4
        L.lead, L.leadkeys = {b.F:ent("transport-belt", u + out, at - 1, 8), b.F:ent("transport-belt", u + out, at - 2, 8)}, {}
        for q = 2, 12 do L.lead[#L.lead + 1] = b.F:ent("transport-belt", u + out * q, at - 2, inward) end
        for _, e in ipairs(L.lead) do L.leadkeys[#L.leadkeys + 1] = k2(floor(e.x), floor(e.y)) end
        L.goal = {b.F:tile(u + out * 13, at - 2)}; L.goal[3] = floor(b.F:dir(inward) / 4) + 1
      end
    end
  end
  -- the lines that open first get the nearest ore
  local FIRST = {["iron-plate"] = 1, ["copper-plate"] = 2, ["steel-plate"] = 3, ["stone-brick"] = 4, coal = 5, stone = 6}
  -- then the hungriest lines, while long columns of ore are still free
  local function order(L) return FIRST[L.item] + (L.lane.mall and 0 or 10) + (L.key:find("%.[2-9]") and 20 or 0) - ((st.cfg.by_need and not L.lane.mall and not L.key:find("%.[2-9]")) and min(L.n, 30) * 0.3 or 0) end
  table.sort(plan, function(p, q) if order(p) ~= order(q) then return order(p) < order(q) end return p.key < q.key end)
  for _, L in ipairs(plan) do
    L.strip = find_strip(st, L.ore, L.n, hx, hy, (not L.lane.mall or L.key:find("%.[2-9]")) and "late " .. L.ore or nil)
    if not L.strip then
      if L.merge and d.lead_kept then end
      if not L.merge then return nil, "strip " .. L.key end
      L.dead = true; d.dropped = (d.dropped or "") .. L.key .. " "
    else d.short = (d.short or 0) + max(0, L.n - L.strip.count) end
  end
  local seen = {}
  for _, L in ipairs(plan) do
    if L.merge then
      local fresh = {}
      for _, e in ipairs(L.merge) do
        local k = floor(e.x * 2) * 65536 + floor(e.y * 2)
        if not seen[k] then seen[k] = true; fresh[#fresh + 1] = e end
      end
      L.merge = fresh
      E.claim(st, fresh); st.occ[k2(L.stop[1], L.stop[2])] = "stop"
      -- the stack stands even when this supply is dropped: the first supply runs through it
      L.lane.stack = L.lane.stack or {}
      for _, e in ipairs(fresh) do table.insert(L.lane.stack, e) end
    end
  end
  local function gate(L, shut)
    if L.leadkeys then
      if shut then
        for _, k in ipairs(L.leadkeys) do st.occ[k] = st.occ[k] or "lead" end
        for q = 0, 1 do local k = k2(L.goal[1] - q * R.DX[L.goal[3]], L.goal[2] - q * R.DY[L.goal[3]]); st.occ[k] = st.occ[k] or "gate " .. L.key end
      else for q = 0, 1 do local k = k2(L.goal[1] - q * R.DX[L.goal[3]], L.goal[2] - q * R.DY[L.goal[3]]); if st.occ[k] == "gate " .. L.key then st.occ[k] = nil end end end
      return
    end
    for q = 0, 2 do local k = k2(L.goal[1] - q * R.DX[b.head], L.goal[2] - q * R.DY[b.head])
      if shut then if not st.occ[k] then st.occ[k] = "gate " .. L.key end elseif st.occ[k] == "gate " .. L.key then st.occ[k] = nil end
    end
  end
  for i = #plan, 1, -1 do if plan[i].dead then table.remove(plan, i) end end
  for _, L in ipairs(plan) do gate(L, true) end
  d.steam = {}
  local per = 0.5 * (1 + E.force().mining_drill_productivity_bonus)
  for q = 1, st.cfg.steam_blocks do
    local s = find_strip(st, "coal", ceil(4 * st.cfg.steam_modules * 0.45 / per), hx, hy)
    if s then d.steam[q] = {strip = s} end
  end
  lap("oil")
  -- crude and process water
  local used = {}
  for n, o in ipairs(d.oils) do
    E.claim(st, o.o.pipes)
    local gx, gy = o.F:tile(o.o.crude_goal[1], o.o.crude_goal[2])
    st.occ[k2(gx, gy)] = nil
    local ex, ey = o.F:tile(o.o.crude_goal[1] + 1, 0); st.occ[k2(ex, ey)] = nil
    for _, l in ipairs(o.o.refineries) do E.claim(st, l) end
    for _, l in ipairs(o.o.plastic) do E.claim(st, l) end
    if o.row.sulfur then
      local x, y = o.F:tile(o.o.water_goal[1], o.o.water_goal[2])
      st.occ[k2(x, y)] = nil
      -- water stays clear of the crude inlet: pipes that merely stand side by side would join
      local shut = {}
      for a = 1, 4 do for bb = -1, 1 do
        local ax, ay = o.F:tile(o.o.crude_goal[1] - 1 + a, bb)
        if not st.occ[k2(ax, ay)] then st.occ[k2(ax, ay)] = "crude"; shut[#shut + 1] = k2(ax, ay) end
      end end
      o.water = water(st, "sulfur", x, y)
      for _, k in ipairs(shut) do st.occ[k] = nil end
      if not o.water then return nil, "sulfur water" end
    end
    local wells = find_wells(st, gx, gy, used)
    if #wells == 0 then return nil, "no oil" end
    local jack = {n = "pumpjack", x = wells[1].x, y = wells[1].y}
    E.claim(st, {jack}); used[wells[1].x * 4096 + wells[1].y] = true
    local pipes, tag = R.pipe(st, jack_starts(wells[1]), gx, gy, true)
    if not pipes then return nil, "crude route " .. tostring(R.why) end
    E.claim(st, pipes)
    jack.d = R.DIR[tag]
    o.crude, o.jacks = pipes, {{jack = jack, pipes = {}, yield = wells[1].a / 3e5 * 10}}
    -- further wells join the nearest plain pipe of the field
    local joints = {}
    local function learn(list) for _, e in ipairs(list) do if e.n == "pipe" and max(abs(e.x - jack.x), abs(e.y - jack.y)) < 45 then joints[#joints + 1] = {floor(e.x), floor(e.y)} end end end
    learn(pipes)
    local yield, want = wells[1].a / 3e5 * 10, o.row.nr * 20 * 1.1
    for i = 2, #wells do
      if yield >= want then break end
      local w = wells[i]
      local jk = {n = "pumpjack", x = w.x, y = w.y}
      if E.free(st, {jk}) then
        local ends = {}
        for _, j in ipairs(joints) do for q = 1, 4 do
          local ax, ay = j[1] + R.DX[q], j[2] + R.DY[q]
          if not st.occ[k2(ax, ay)] and T.clear(ax, ay, 1, 1) then ends[#ends + 1] = {ax, ay, abs(ax - w.x) + abs(ay - w.y)} end
        end end
        table.sort(ends, function(p, q) if p[3] ~= q[3] then return p[3] < q[3] end return k2(p[1], p[2]) < k2(q[1], q[2]) end)
        E.claim(st, {jk})
        for t = 1, min(3, #ends) do
          local ps, tg = R.pipe(st, jack_starts(w), ends[t][1], ends[t][2], true)
          if ps then
            jk.d = R.DIR[tg]; E.claim(st, ps); learn(ps)
            o.jacks[#o.jacks + 1] = {jack = jk, pipes = ps, yield = w.a / 3e5 * 10}
            used[w.x * 4096 + w.y] = true
            yield = yield + w.a / 3e5 * 10
            break
          end
        end
      end
    end
  end
  lap("steam")
  -- steam between coal and water
  local M = st.cfg.steam_modules
  for q, s0 in ipairs(d.steam) do
    local s = s0.strip
    d.shore = shore(st, floor((s.exit[1] + hx) / 2), floor((s.exit[2] + hy) / 2))
    if not d.shore then return nil, "no water" end
    local F, rot = find_block(st, 7 * M + 2, B.STEAM_H, -2, B.STEAM_TOP, floor((s.exit[1] + d.shore.x) / 2), floor((s.exit[2] + d.shore.y) / 2), 130, function(F)
      local ix, iy = F:tile(-2, 0)
      local w = d.shore
      return abs(ix - s.exit[1]) + abs(iy - s.exit[2]) + 1.5 * (abs(ix - w.x) + abs(iy - w.y))
    end, b.keepout, 1)
    if F then
      unshut(st, s)
      local function open_tile(a, bb) local x, y = F:tile(a, bb); st.occ[k2(x, y)] = nil; return x, y end
      local gx, gy = open_tile(-2, 0)
      s0.run = run_belt(st, "steam coal", s.exit[1], s.exit[2], s.dir, gx, gy, heading_a(rot))
      E.claim(st, B.steam_head(F))
      local wx, wy = open_tile(-2, -2)
      s0.water = s0.run and water(st, "steam", wx, wy)
      s0.F, s0.modules = F, M
    end
    if not s0.water then if q == 1 then return nil, "steam block" end; s0.bad = true; d.dropped = (d.dropped or "") .. "steam" .. q .. " " end
  end
  for q = #d.steam, 1, -1 do if d.steam[q].bad then table.remove(d.steam, q) end end
  if #d.steam == 0 then return nil, "steam" end

  for _, L in ipairs(plan) do
    gate(L, false)
    lap("line " .. L.key)
    local line = ore_line(st, b, L)
    if line then
      d.lines[L.key] = line; line.lead = L.lead
      if line.tap then d.taps[L.item] = {lane = L.lane, ents = line.tap, item = L.item, smelter = true} end
    elseif L.merge then L.dead = true; d.dropped = (d.dropped or "") .. L.key .. " "
    else return nil, "line " .. L.key end
  end

  lap(nil)
  -- the border opens again: poles and pipes may use it
  for x = d.mall.x - 2, d.mall.x + 24 do for y = d.mall.y - 2, d.mall.y + 28 do
    if x < d.mall.x or x > d.mall.x + 22 or y < d.mall.y or y > d.mall.y + 26 then if st.occ[k2(x, y)] == "mall" then st.occ[k2(x, y)] = nil end end
  end end
  for _, q in ipairs(raw) do
    local ls = q.l.lines
    for i = #ls, 1, -1 do if ls[i].dead then table.remove(ls, i) end end
    -- after the line the mall drinks from, the shortest runs open first: far mines cost the robots most
    local function far(L) local n = 0; for _, r in ipairs(d.lines[L.key].runs) do n = n + #r end return n + #(d.lines[L.key].trunk or {}) end
    if #ls > 2 then
      local first = table.remove(ls, 1)
      table.sort(ls, function(p, r) local a, c = far(p), far(r); if a ~= c then return a < c end return p.key < r.key end)
      table.insert(ls, 1, first)
    end
  end
  return d
end

function D.plan(st)
  local spots = clusters()
  local dem = demand(st)
  local shape = {}
  for item, ls in pairs(dem.lanes) do for i, l in ipairs(ls) do local z = {}; for k, q in pairs(l.zones) do z[k] = floor(q * 100 + 0.5) / 100 end; shape[item .. i] = {load = floor(l.load * 100 + 0.5) / 100, zones = z} end end
  st.start_occ = {}
  for k in pairs(st.occ) do st.start_occ[k] = true end
  st.hub = {x = 0, y = 0}
  local best, hx, hy
  for x = -200, 200, 16 do for y = -200, 200, 16 do
    local c = ore_cost(spots, x, y) + 0.3 * (abs(x) + abs(y))
    if not best or c < best then best, hx, hy = c, x, y end
  end end
  st.hub = {x = hx, y = hy}
  local sites = bus_sites(st, spots)
  E.log{event = "design", lanes = shape, hub = st.hub, sites = #sites}
  if st.cfg.site then table.insert(sites, 1, {x = st.cfg.site[1], y = st.cfg.site[2], rot = st.cfg.site[3], v = 0}) end
  local tried, seen = 0, {}
  for _, s in ipairs(sites) do
    -- neighbours 8 tiles apart fail alike: spread the attempts
    local near
    for _, q in ipairs(seen) do if q.rot == s.rot and max(abs(q.x - s.x), abs(q.y - s.y)) < 16 then near = true end end
    if not near then
      seen[#seen + 1] = s
      tried = tried + 1
      local d, why
      s.mirror = st.cfg.mirror or nil
      -- a crowded bus may run a little longer when the ground allows it
      for extra = 0, 36, 12 do
        s.len = st.cfg.spine + extra
        local x, y, w, h = frame(nil, s.x, s.y, s.rot):rect(-6, -10, 3 * st.cfg.lanes + 12, s.len + 10)
        if extra > 0 and not E.buildable(x, y, w, h) then break end
        d, why = attempt(st, s)
        if d or not why:find("^row") then break end
      end
      -- the other way round when a supply line found no way in
      if d and d.dropped and st.cfg.try_mirror then
        local n = select(2, d.dropped:gsub("%S+", ""))
        s.mirror = true
        local e = attempt(st, s)
        local m = e and select(2, (e.dropped or ""):gsub("%S+", "")) or 99
        E.log{event = "mirror", dropped = {d.dropped, e and e.dropped or "failed"}}
        if m < n then d = e else s.mirror = nil; d = attempt(st, s) end
      end
      E.log{event = "attempt", n = tried, x = s.x, y = s.y, rot = s.rot, score = s.v, why = why or ("ok " .. d.trail), short = d and d.short, dropped = d and d.dropped, why_not = not d and tried == 1 and st.why_not or nil}
      if d then st.D = d; return d end
      if tried >= 12 then break end
    end
  end
end
return D
