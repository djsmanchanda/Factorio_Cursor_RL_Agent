-- Path: forge/belt/design.lua | Purpose: Draw the whole belt factory before the first item is placed.
--
-- Order of work: rates from the recipes, a bus site, assembly rows down the bus, mining strips, smelters between the two,
-- then the belt and pipe runs that join them. Everything is claimed on one occupancy grid, so later pieces cannot collide.
local T = require("terrain")
local E = require("engine")
local B = require("blocks")
local Pipes = require("pipenet")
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
  {key = "circuit", product = "electronic-circuit", y = 4, pattern = {"W", "C", "W", "C", "W"}, inline = {["copper-cable"] = true},
    belts = {A = "iron-plate", B = "copper-plate"},
    cells = {W = cell("copper-cable", {B = true}, {feeds = true, feeds2 = true, inp2 = "B"}), C = cell("electronic-circuit", {A = true}, {out = true, out2 = true, inp2 = "A", takes = {["copper-cable"] = true}})}},
  {key = "gear", product = "iron-gear-wheel", y = 2, pattern = {"G"}, belts = {B = "iron-plate"}, cells = {G = cell("iron-gear-wheel", {B = true}, {out = true, out2 = true, inp2 = "B"})}},
  -- construction parts the mall uses by the hundred get their own area; the product goes straight into a passive chest
  {key = "belt", chest = "transport-belt", pattern = {"T"}, belts = {A = "iron-gear-wheel", B = "iron-plate"}, cells = {T = cell("transport-belt", {A = true, B = true}, {out = true})}},
  {key = "inserter", chest = "inserter", pattern = {"I"}, belts = {A = "iron-gear-wheel", B = "iron-plate", D = "electronic-circuit"},
    cells = {I = cell("inserter", {A = true, B = true, D = true}, {out = true})}},
  -- What a new game builds with, made from belts: until robots may fill chests the engineer has to feed the mall, came by every four minutes, and all twenty
  -- machines stood still in between. Every cell makes something else, keeps `stock` of it, and hands parts on to its neighbours.
  {key = "kit", kit = {A = 3, B = 1, D = 0.5}, pattern = {"E", "P", "Q", "U", "T", "S", "L", "I", "F", "M", "R"},
    belts = {A = "iron-plate", B = "iron-gear-wheel", D = "electronic-circuit"},
    cells = {E = cell("steam-engine", {A = true, B = true}, {out = true, takes = {pipe = true}, stock = 8}), P = cell("pipe", {A = true}, {out = true, feeds = true, stock = 100}),
      Q = cell("pipe-to-ground", {A = true}, {out = true, takes = {pipe = true}, stock = 40}), U = cell("underground-belt", {A = true}, {out = true, takes = {["transport-belt"] = true}, stock = 40}),
      T = cell("transport-belt", {A = true, B = true}, {out = true, feeds = true, stock = 200}), S = cell("splitter", {A = true, D = true}, {out = true, takes = {["transport-belt"] = true}, stock = 10}),
      L = cell("long-handed-inserter", {A = true, B = true}, {out = true, takes = {inserter = true}, stock = 30}), I = cell("inserter", {A = true, B = true, D = true}, {out = true, feeds = true, stock = 60}),
      F = cell("fast-inserter", {A = true, D = true}, {out = true, takes = {inserter = true}, stock = 30}), M = cell("assembling-machine-1", {A = true, B = true, D = true}, {out = true, stock = 12}),
      R = cell("electric-mining-drill", {A = true, B = true, D = true}, {out = true, stock = 16})}},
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
  {key = "furnace", product = "electric-furnace", y = 0.2, pattern = {"P"}, belts = {A = "advanced-circuit", B = "steel-plate", D = "stone-brick"},
    cells = {P = cell("electric-furnace", {A = true, B = true, D = true}, {out = true})}},
  {key = "rail", product = "rail", y = 8, pattern = {"P", "S", "P"}, inline = {["iron-stick"] = true},
    belts = {A = "iron-plate", B = "stone", D = "steel-plate"},
    cells = {S = cell("iron-stick", {A = true}, {feeds = true, feeds2 = true, inp2 = "A"}), P = cell("rail", {B = true, D = true}, {out = true, out2 = true, inp2 = "B", takes = {["iron-stick"] = true}})}},
  {key = "purple", product = "production-science-pack", y = 1 / 7, pattern = {"P"}, belts = {A = "electric-furnace", B = "rail", D = "productivity-module"},
    cells = {P = cell("production-science-pack", {A = true, B = true, D = true}, {out = true})}},
  {key = "lab", pattern = {"L"}, belts = {A = "automation-science-pack", B = "logistic-science-pack", C = "chemical-science-pack", D = "production-science-pack"},
    cells = {L = cell(nil, {A = true, B = true, C = true, D = true}, {machine = "lab"})}},
}
local BY = {}
for _, r in ipairs(ROWS) do BY[r.key] = r end
D.STOCK = {}   -- at how many of a part the arm to its chest stops
for _, c in pairs(BY.kit.cells) do D.STOCK[c.recipe] = c.stock end
-- The second bus: military and utility science. Rows with `fluid` take it from a pipe at their far end; `with` keeps rows that
-- share a pipe on the same side of the bus; `export` sends the product out at the far end instead of back to the bus.
-- Batteries and electric engines share one lane, a half each: the engines join it from the side.
local FRAME_PARTS = {lane = "frame-parts", items = {"battery", "electric-engine-unit"}}
local ROWS2 = {
  BY.circuit, BY.gear, {key = "oil"}, BY.engine, BY.advanced, {key = "acid"}, {key = "fuel", with = "acid"},
  {key = "processing", with = "acid", fluid = "sulfuric-acid", product = "processing-unit", y = 0.1, c2 = true, pattern = {"P"}, belts = {C = "electronic-circuit", D = "advanced-circuit"}},
  {key = "battery", with = "acid", fluid = "sulfuric-acid", machine = "chemical-plant", product = "battery", lane = "frame-parts", y = 0.25, pattern = {"P"}, belts = {C = "iron-plate", D = "copper-plate"}},
  {key = "motor", with = "acid", fluid = "lubricant", product = "electric-engine-unit", lane = "frame-parts", flank = true, y = 0.1, pattern = {"P"}, belts = {C = "engine-unit", D = "electronic-circuit"}},
  {key = "structure", product = "low-density-structure", y = 1 / 15, pattern = {"P"}, belts = {A = "steel-plate", B = "copper-plate", D = "plastic-bar"},
    cells = {P = cell("low-density-structure", {A = true, B = true, D = true}, {out = true, inp2 = "B"})}},
  {key = "frame", product = "flying-robot-frame", y = 1 / 20, pattern = {"P"}, belts = {A = "steel-plate", B = FRAME_PARTS, D = "electronic-circuit"},
    cells = {P = cell("flying-robot-frame", {A = true, B = true, D = true}, {out = true})}},
  {key = "utility", product = "utility-science-pack", export = true, y = 1 / 7, pattern = {"P"}, belts = {A = "processing-unit", B = "low-density-structure", D = "flying-robot-frame"},
    cells = {P = cell("utility-science-pack", {A = true, B = true, D = true}, {out = true})}},
  {key = "ammo", product = "piercing-rounds-magazine", y = 2 / 3, pattern = {"P", "F", "P"}, inline = {["firearm-magazine"] = true},
    belts = {A = "iron-plate", B = "copper-plate", D = "steel-plate"},
    cells = {F = cell("firearm-magazine", {A = true}, {feeds = true}), P = cell("piercing-rounds-magazine", {B = true, D = true}, {out = true, takes = {["firearm-magazine"] = true}})}},
  {key = "grenade", product = "grenade", y = 1 / 8, pattern = {"P"}, belts = {A = "coal", B = "iron-plate"}, cells = {P = cell("grenade", {A = true, B = true}, {out = true})}},
  {key = "military", product = "military-science-pack", export = true, y = 0.4, pattern = {"P", "W", "P"}, inline = {["stone-wall"] = true},
    belts = {A = "piercing-rounds-magazine", B = "grenade", D = "stone-brick"},
    cells = {W = cell("stone-wall", {D = true}, {feeds = true}), P = cell("military-science-pack", {A = true, B = true}, {out = true, takes = {["stone-wall"] = true}})}},
  -- what a rocket takes: concrete for the silo and the landing pad, fuel, and the silo itself
  {key = "concrete", space = true, fluid = "water", chest = "concrete", take = 2, rate = 0.75, pattern = {"P"}, belts = {C = "stone-brick", D = "iron-ore"}},
  -- Tiles for the platforms: three hundred for the freighter alone, twenty plates of steel and twenty cables each. Made in the mall between everything else they came by twos in a
  -- thousand ticks, and full rockets waited for them more than half of the time. (Two machines, three plates of steel a second.)
  {key = "tile", space = true, chest = "space-platform-foundation", take = 2, rate = 0.075, pattern = {"P", "W", "P"}, inline = {["copper-cable"] = true},
    belts = {A = "steel-plate", B = "copper-plate"},
    cells = {W = cell("copper-cable", {B = true}, {feeds = true, feeds2 = true, inp2 = "B"}), P = cell("space-platform-foundation", {A = true}, {out = true, inp2 = "A", takes = {["copper-cable"] = true}})}},
  {key = "rocketfuel", space = true, with = "acid", fluid = "light-oil", product = "rocket-fuel", y = 1 / 15, pattern = {"P"}, belts = {C = "solid-fuel"}},
  {key = "silo", space = true, belts = {A = "processing-unit", B = "low-density-structure", D = "rocket-fuel"}},
}
local PACKS = {"automation-science-pack", "logistic-science-pack", "chemical-science-pack", "production-science-pack"}
local PACKS2 = {"military-science-pack", "utility-science-pack"}
local RAW = {"steel-plate", "iron-plate", "copper-plate", "stone", "stone-brick", "coal", "iron-ore"}
D.PACKS, D.PACKS2 = PACKS, PACKS2
-- What tells the two buses apart.
local function base_plan(cfg)
  return {pre = "", rows = ROWS, packs = PACKS, rate = cfg.rate, mall = cfg.mall, lanes = cfg.lanes, spine = cfg.spine, arm = 4 * cfg.row_cells + 4}
end
local function campus_plan(cfg)
  local rows = {}
  for _, r in ipairs(ROWS2) do if cfg.space or not r.space then rows[#rows + 1] = r end end
  local mall = {}
  for n, q in pairs(cfg.campus_mall) do mall[n] = q end
  if not cfg.space then mall["rocket-fuel"] = nil end
  if cfg.bots then mall["flying-robot-frame"] = 0.05 end
  if cfg.solar then mall.battery = 0.15 end
  return {pre = "c-", rows = rows, silo = cfg.silo_rate, packs = PACKS2, rate = cfg.campus_rate, mall = mall, lanes = cfg.campus_lanes, spine = cfg.campus_spine, arm = 44, campus = true}
end

-- More of what every rocket is made of: a bus of its own, drawn when the inner planets are settled, on the ground that is left then. `rate`: blue chips and structures a second.
-- (The second bus got 55 % of its size on one map: eight machines for blue chips that worked 93 to 99 % of the time from 3.0 to 6.2 million ticks, and every rocket waited for those. Drawn bigger from the
-- start its site lay further off, and the first landing came 168,000 ticks later.) `cfg.block = false`: none.
-- (`fuel`: with a refinery and a row for rocket fuel of its own. The second bus makes 1,150 cans in a hundred thousand ticks, twenty-three rockets, whatever else there is: from 4.5 to 5.8 million not one lay
-- to spare beside 1,900 chips, and the ship for the Edge waited 300,000 ticks for forty-seven of them. That is a bus of its own, sixty-three pieces, and comes before the five hundred of the other.)
D.BLOCK = {{0.6}, {0.45}, {0.3}}   -- the first of these that finds ground
local ROCKETS = {circuit = true, oil = true, advanced = true, acid = true, processing = true, structure = true}
D.FUEL_BUS = {{0.6, fuel = "only"}, {0.45, fuel = "only"}, {0.3, fuel = "only"}}
local FUEL = {fuel = true, rocketfuel = true}
local function block_plan(cfg, rate, fuel)
  local rows, only = {}, fuel == "only"
  for _, r in ipairs(ROWS2) do if ROCKETS[r.key] and not only or fuel and FUEL[r.key] then rows[#rows + 1] = r end end
  return {pre = "k-", rows = rows, silo = 0, packs = {}, rate = {}, mall = {["processing-unit"] = not only and rate or nil, ["low-density-structure"] = not only and rate or nil, ["rocket-fuel"] = fuel and rate or nil}, lanes = only and 5 or cfg.campus_lanes, spine = only and 60 or cfg.campus_spine, arm = 44, campus = true, block = true}
end
-- Work backwards from the science rate to every supply lane and assembly row.
-- A lane is one production area's output. It carries at most `cap` items a second and feeds at most `fan` different zones;
-- when more zones want the item, another area with its own lane is drawn. The mall is a zone like any other.
local function demand(st, P)
  local lanes, rows, total, fluids = {}, {}, {}, {}
  local cfg, ROWS = st.cfg, P.rows
  local function pace(r) return prototypes.entity[r.machine or cfg.machine].get_crafting_speed() end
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
  local function mall(item, lane)
    local q = P.mall[item]
    if q then
      local l = want(lane or item, "mall", q)
      l.mall = item; l.uses = l.uses - 1
      l.malls = l.malls or {}; l.malls[#l.malls + 1] = item
      if lane then l.part = l.part or {}; l.part[item] = (l.part[item] or 0) + q end
    end
  end
  -- parts a recipe takes from belts per product, looking through parts made inside the row
  local function parts(item, inline)
    local out, gas = {}, 0
    local function walk(it, q)
      local rec = prototypes.recipe[it]
      for _, g in pairs(rec.ingredients) do
        local n = g.amount * q / rec.products[1].amount
        if g.name == "petroleum-gas" then gas = gas + n
        elseif g.type == "fluid" then fluids[g.name] = (fluids[g.name] or 0)
        elseif inline and inline[g.name] then walk(g.name, n)
        elseif g.type == "item" then out[g.name] = (out[g.name] or 0) + n end
      end
    end
    walk(item, 1)
    return out, gas
  end
  -- what a row of `take` patterns, each making `rate` a second, draws from its belts. A belt may be shared by two items.
  local function feed(r, per, rate, take)
    local inp, need = {}, {}
    for slot, item in pairs(r.belts) do
      if type(item) == "table" then
        need[slot] = 0
        for _, n in ipairs(item.items) do need[slot] = need[slot] + per[n] * rate end
        local l = want(item.lane, r.key, need[slot] * take)
        l.part = l.part or {}
        for _, n in ipairs(item.items) do l.part[n] = (l.part[n] or 0) + per[n] * rate * take end
        inp[slot] = l
      else
        need[slot] = per[item] * rate
        inp[slot] = want(item, r.key, need[slot] * take)
      end
    end
    return inp, need
  end
  local function use_fluid(r, q)
    for _, g in pairs(prototypes.recipe[r.product].ingredients) do
      if g.type == "fluid" then fluids[g.name] = (fluids[g.name] or 0) + q * g.amount / prototypes.recipe[r.product].products[1].amount end
    end
  end
  for i = #ROWS, 1, -1 do
    local r = ROWS[i]
    rows[i] = {}
    if r.kit then
      if cfg.parts.kit then
        local inp = {}
        for slot, item in pairs(r.belts) do inp[slot] = want(item, r.key, r.kit[slot]) end
        rows[i][1] = {take = 1, inp = inp, side = 1, need = r.kit, rate = 1}
      end
    elseif r.chest then
      local take = r.take or cfg.parts[r.key]
      if take then
        local per, inp, need = parts(r.chest, r.inline), {}, {}
        local rate = r.rate or cfg.parts_rate[r.key]
        for slot, item in pairs(r.belts) do need[slot] = per[item] * rate; inp[slot] = want(item, r.key, need[slot] * take) end
        rows[i][1] = {take = take, inp = inp, side = 1, need = need, rate = rate}
      end
    elseif r.key == "silo" then
      local inp = {}
      for slot, item in pairs(r.belts) do inp[slot] = want(item, "silo", P.silo) end
      rows[i][1] = {inp = inp, side = 1}
    elseif r.key == "acid" then
      -- one plant makes fifty a second, far more than anyone asks for
      local q = fluids["sulfuric-acid"] or 0
      rows[i][1] = {inp = {X = want("iron-plate", "acid", q / 50), Z = want("sulfur", "acid", q / 10)}, side = 1}
    elseif r.key == "fuel" then
      local l = want("solid-fuel", "burn", P.block and 0.01 or 1)
      rows[i][1] = {out = l, inp = {}, side = 1}
    elseif r.export then
      local q = P.rate[r.product]
      local n = max(1, ceil(q / (r.y * pace(r)) - 0.02))
      local inp, need = feed(r, (parts(r.product, r.inline)), q / n, n)
      rows[i][1] = {inp = inp, take = n, side = 1, need = need, rate = q / n}
    elseif r.key == "lab" then
      local n = ceil(max(P.rate, cfg.upgrade and cfg.target or 0) * 60 / (1 + max(cfg.lab_speed, E.force().laboratory_speed_modifier)) + 0.4)
      local k = ceil(n / cfg.row_cells)
      for q = 1, k do
        local take = ceil(n / k)
        local inp = {}
        for slot, item in pairs(r.belts) do inp[slot] = want(item, "lab", P.rate / k) end
        local need = {}
        for slot in pairs(r.belts) do need[slot] = P.rate / k / take end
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
      mall(r.product, r.lane)
      local per = parts(r.product, r.inline)
      local most = floor((cfg.row_cells - (r.tail and 1 or 0)) / #r.pattern)
      for q, l in ipairs(lanes[r.lane or r.product] or {}) do
        local load = l.part and l.part[r.product] or l.load
        if r.fluid then use_fluid(r, load) end
        local n = max(1, ceil(load / (r.y * pace(r)) - 0.02))
        -- inserters fill one half of a belt: above 6.5 items a second the rows stand on both sides of the bus
        local k = max(ceil(n / most), load > 6.5 and 2 or 1)
        n = max(n, k)
        local left, rate = n, load / n
        for j = 1, k do
          local take = ceil(left / (k - j + 1))
          left = left - take
          local inp, need = feed(r, per, rate, take)
          rows[i][#rows[i] + 1] = {out = l, inp = inp, take = take, side = j, need = need, rate = rate}
        end
      end
    end
  end
  for _, item in ipairs(RAW) do mall(item) end
  -- which rows bring two parts on one belt: when each fits on its lane
  if cfg.joint then for i, r in ipairs(ROWS) do for _, row in ipairs(rows[i]) do
    local function one(slot) return type(r.belts[slot]) == "string" and (row.need[slot] or 0) * (row.take or 1) <= 6.5 end
    if r.belts and row.need then
      local j = {}
      if r.belts.A and r.belts.B and one("A") and one("B") then j.A, j.B = true, true end
      if (r.fluid or r.key == "lab") and r.belts.C and r.belts.D and one("C") and one("D") then j.C, j.D = true, true end
      row.joint = next(j) and j or nil
    end
  end end end
  return {lanes = lanes, rows = rows, total = total, fluids = fluids, packs = P.packs}
end

---------------------------------------------------------------- bus
local function lane_live(b, k, v)
  for _, l in ipairs(b.lanes[k] or {}) do if v >= l.v0 and (not l.v1 or v <= l.v1) then return true end end
  return false
end
local GROUND = setmetatable({}, {__mode = "k"})   -- by bus; never saved
local function open(st, b, tmp, u, v)
  if u >= 0 and u < b.w and u % 3 == 1 then
    if lane_live(b, (u - 1) / 3, v) then return false end
    for _, n in pairs(tmp.new or {}) do if n.k == (u - 1) / 3 and v >= n.v0 then return false end end
  end
  -- (asked twenty million times for one factory: what the ground is like never changes, so each tile of a bus is looked up once)
  local c = GROUND[b]
  if not c then c = {}; GROUND[b] = c end
  local id = u * 8192 + v
  local k = c[id]
  if k == nil then
    local x, y = b.F:tile(u, v)
    k = T.clear(x, y, 1, 1) and T.any_ore(x, y, 1, 1) == 0 and k2(x, y) or false
    c[id] = k
  end
  return k and not st.occ[k] and not tmp.occ[k] or false
end
local function note(tmp, tab, k, val) tmp.log[#tmp.log + 1] = {tab, k, tmp[tab][k]}; tmp[tab][k] = val end
local function undo(tmp, n) for i = #tmp.log, n + 1, -1 do local j = tmp.log[i]; tmp[j[1]][j[2]] = j[3]; tmp.log[i] = nil end end
local function mark(b, tmp, u, v) local x, y = b.F:tile(u, v); note(tmp, "occ", k2(x, y), true) end
-- Straight run along v from u0 to u1, ducking under whatever is in the way. Returns local entities or nil.
local function across(st, b, tmp, u0, u1, v)
  local s = tmp.step
  if (u1 - u0) * s < 0 then return {} end
  local d = s == 1 and 4 or 12
  local aoff = b.axis_off
  local st_ugb, tmp_ugb, F = st.ugb, tmp.ugb, b.F
  local ox, oy, rot = F.ox, F.oy, F.rot
  local ok_u, ug_u = {}, {}
  if rot == 0 then
    local y = oy + v
    for u = u0, u1, s do
      ok_u[u] = open(st, b, tmp, u, v)
      local uk = ((ox + u) * 4096 + y) * 2 + aoff
      ug_u[u] = st_ugb[uk] or tmp_ugb[uk] or false
    end
  elseif rot == 1 then
    local x = ox - v - 1
    for u = u0, u1, s do
      ok_u[u] = open(st, b, tmp, u, v)
      local uk = (x * 4096 + (oy + u)) * 2 + aoff
      ug_u[u] = st_ugb[uk] or tmp_ugb[uk] or false
    end
  elseif rot == 2 then
    local y = oy - v - 1
    for u = u0, u1, s do
      ok_u[u] = open(st, b, tmp, u, v)
      local uk = ((ox - u - 1) * 4096 + y) * 2 + aoff
      ug_u[u] = st_ugb[uk] or tmp_ugb[uk] or false
    end
  else
    local x = ox + v
    for u = u0, u1, s do
      ok_u[u] = open(st, b, tmp, u, v)
      local uk = (x * 4096 + (oy - u - 1)) * 2 + aoff
      ug_u[u] = st_ugb[uk] or tmp_ugb[uk] or false
    end
  end
  local cost, how = {[u1 + s] = 0}, {}
  for u = u1, u0, -s do
    if ok_u[u] then
      if cost[u + s] then cost[u] = cost[u + s] + 1; how[u] = 0 end
      if (u ~= u0 or not tmp.turn) and not ug_u[u] then
        for h = 1, 5 do
          local e = u + s * h
          if (u1 - e) * s < 0 then break end
          if ug_u[e] then break end
          if h >= 2 and ok_u[e] and cost[e + s] then
            local c = cost[e + s] + 6 + 0.1 * h
            if c < (cost[u] or huge) then cost[u] = c; how[u] = h end
          end
        end
      end
    end
  end
  if not cost[u0] then return nil end
  local out, u = {}, u0
  while (u1 - u) * s >= 0 do
    if how[u] == 0 then out[#out + 1] = F:ent("transport-belt", u, v, d); mark(b, tmp, u, v); u = u + s
    else
      local e = u + s * how[u]
      out[#out + 1] = F:ent("underground-belt", u, v, d, 1, 1, {io = "input"})
      out[#out + 1] = F:ent("underground-belt", e, v, d, 1, 1, {io = "output"})
      mark(b, tmp, u, v); mark(b, tmp, e, v)
      for q = u, e, s do local x, y = F:tile(q, v); note(tmp, "ugb", (x * 4096 + y) * 2 + aoff, true) end
      u = e + s
    end
  end
  return out
end

-- Branch of `item` to the bus edge on side `sd` (1 right, -1 left) at row v. The splitter sits one row above.
local function branch_(st, b, tmp, l, sd, v)
  -- a lane is complete only below the point where its last producer joins
  if v - 1 <= (l.joined or 0) then return nil end
  local ck = l.k * 65536 + (v - 1)
  if not l.v0 or v - 1 <= l.v0 or l.flank and (l.flank[v - 1] or l.flank[v]) or l.cuts[v - 1] or tmp.cuts[ck] then return nil end
  local u = 3 * l.k + 1
  if not open(st, b, tmp, u + sd, v - 1) or not open(st, b, tmp, u + sd, v) then return nil end
  mark(b, tmp, u + sd, v - 1)
  tmp.step, tmp.turn = sd, true
  local run = across(st, b, tmp, u + sd, sd == 1 and b.w - 1 or 0, v)
  tmp.turn = nil
  if not run then return nil end
  note(tmp, "cuts", ck, {lane = l, v = v - 1, sd = sd})
  return run
end
-- Product of a row on side `sd` leaves at row v: opens a lane, or merges into the item's lane through a splitter.
local function deliver_(st, b, tmp, l, sd, v, sideload)
  tmp.step = -sd
  if sideload then
    -- straight into the flank of the lane: fills the half nearest to this side, which the first producer leaves empty
    local ck = l.k * 65536 + v
    if not l.v0 or v <= l.v0 + 1 or l.cuts[v] or l.cuts[v - 1] or tmp.cuts[ck] then return nil end
    local u = 3 * l.k + 1 + sd
    local run = across(st, b, tmp, sd == 1 and b.w - 1 or 0, u, v)
    if not run then return nil end
    note(tmp, "cuts", -ck - 1, {lane = l, v = v, sd = 0})
    return run
  end
  -- A mirrored pair opens and joins the same output in one trial.
  local head = tmp.new[l] or l
  if head.v0 then
    if v <= head.v0 or l.cuts[v + 1] then return nil end
    local u = 3 * head.k + 1 + sd
    if not open(st, b, tmp, u, v) or not open(st, b, tmp, u, v + 1) or not open(st, b, tmp, u, v + 2) then return nil end
    local from = sd == 1 and b.w - 1 or 0
    local run = across(st, b, tmp, from, u + sd, v)
    if not run then return nil end
    run[#run + 1] = b.F:ent("transport-belt", u, v, 8)
    for q = 0, 2 do mark(b, tmp, u, v + q) end
    note(tmp, "cuts", head.k * 65536 + (v + 1), {lane = l, v = v + 1, sd = sd, join = true})
    return run
  end
  local best
  for k = 0, b.k - 1 do
    local ok, u = true, 3 * k + 1
    for _, o in pairs(tmp.new) do if o.k == k then ok = false end end
    for _, o in ipairs(b.lanes[k] or {}) do if not o.v1 or o.v1 >= v - 2 then ok = false end end
    -- the whole new lane must be free as far as anyone has built already
    if ok then for q = v, max(v + 10, b.deep or 0) do if not open(st, b, tmp, u, q) then ok = false; break end end end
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
    if c.join then c.lane.joined = max(c.lane.joined or 0, c.v) end
    if c.sd ~= 0 then c.lane.cuts[c.v] = c.sd else c.lane.flank = c.lane.flank or {}; c.lane.flank[c.v] = true; c.lane.joined = max(c.lane.joined or 0, c.v) end
    -- Only ordinary outbound cuts may become elbows. Merges and mall taps stay splitters.
    if not c.join and c.sd ~= 0 then c.lane.last_branch = max(c.lane.last_branch or 0, c.v) end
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
local COLUMN = {A = 1, B = 0, C = 1, D = 0, X = 0, Z = 0}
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
    end
    e[i] = b.F:ent("transport-belt", tile(s[1]), s[2], d)
  end
  for _, s in ipairs(list) do mark(b, tmp, tile(s[1]), s[2]) end
  return e
end
local branch, deliver = branch_, deliver_
-- ports: list of {slot, item, line, out}. Depth-first over the crossing lines each belt may use.
local RANGE = {A = {0, -1, -2, -3, -4, -5, -6}, B = {0, -1, -2, -3, -4, -5}, C = {0, -1, -2, -3, -4}, D = {0, 1, 2, 3, 4, 5}, X = {0, -1, -2, -3}, Z = {0, 1, 2, 3}, SELF = {0}}
local function connect(st, b, tmp, sd, ports, i, acc, bcache)
  local q = ports[i]
  if not q then return acc end
  acc.deep = max(acc.deep or 0, i)
  local pc = bcache and bcache[i] and bcache[i][sd]
  for _, dv in ipairs(RANGE[q.range or q.slot]) do
    if q.flip then dv = -dv end
    local v, n = q.line + dv, #tmp.log
    if v >= 5 and v < b.len + 8 and (not pc or pc[v] ~= false) then
      local s = step_over(st, b, tmp, sd, COLUMN[q.slot], v, q.line, q.out)
      local r = s and (q.out and deliver or branch)(st, b, tmp, q.lane, sd, v, q.sideload)
      if r then
        acc[i] = {s, r}
        local done = connect(st, b, tmp, sd, ports, i + 1, acc, bcache)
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
local function add_tap(st, b, l, bar, item)
  local u = 3 * l.k + 1
  item = item or l.item
  local top = l.part and l.joined or l.v0
  for v = top + 1, top + 40 do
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
          return {lane = l, v = v, item = item, ents = {b.F:ent("transport-belt", u + sd, v + 1, 8), b.F:ent("transport-belt", u + sd, v + 2, 8, 1, 1, {tapbelt = item}),
            b.F:ent("fast-inserter", u + sd, v + 3, 0, 1, 1, l.part and {filter = item} or nil), b.F:ent("passive-provider-chest", u + sd, v + 4, nil, 1, 1, {bar = bar, tap = item}),
            b.F:ent("medium-electric-pole", pole[1], pole[2])}}
        end
      end
    end
  end
end

-- Memoize bus-crossing feasibility per (port_index, side, v) across all v0 in a placement call.
-- Since step_over uses margin columns outside [0, b.w - 1] and branch/deliver use [0, b.w - 1], they are disjoint on an empty probe.
local function bus_feasible(st, b, sd, port, v, probe, pc)
  local ok = pc[v]
  if ok ~= nil then return ok end
  if port.out then
    if port.lane.v0 or port.sideload then
      ok = deliver(st, b, probe, port.lane, sd, v, port.sideload) ~= nil
    else
      probe.step = -sd
      local from = sd == 1 and b.w - 1 or 0
      ok = false
      for k = 0, b.k - 1 do
        local free, u = true, 3 * k + 1
        for _, o in ipairs(b.lanes[k] or {}) do
          if not o.v1 or o.v1 >= v - 2 then free = false; break end
        end
        if free then
          for j = v, max(v + 10, b.deep or 0) do
            if not open(st, b, probe, u, j) then free = false; break end
          end
        end
        if free and across(st, b, probe, from, u + sd, v) then ok = true; break end
        undo(probe, 0)
      end
    end
  else
    ok = branch(st, b, probe, port.lane, sd, v) ~= nil
  end
  undo(probe, 0)
  pc[v] = ok
  return ok
end

local function port_available(st, b, sd, port, probe, pc)
  for _, dv in ipairs(RANGE[port.range or port.slot]) do
    if port.flip then dv = -dv end
    local v = port.line + dv
    if v >= 5 and v < b.len + 8 and bus_feasible(st, b, sd, port, v, probe, pc) then
      if step_over(st, b, probe, sd, COLUMN[port.slot], v, port.line, port.out) then undo(probe, 0); return true end
      undo(probe, 0)
    end
  end
  return false
end

-- Only combine consecutive banks of one output. require_ finishes the longer
-- bank first, so its centre feed always extends as far as the second needs.
local function shareable(cfg, r, row, peer)
  if not peer or not row.out or row.out ~= peer.out or row.side % 2 == 0 or row.take < peer.take
      or not r.product or r.fluid or r.export or r.tail or r.lane or not r.belts.B or r.belts.C then return false end
  for _, slot in ipairs{"A", "B"} do
    if r.belts[slot] then
      if type(r.belts[slot]) ~= "string" or row.inp[slot] ~= peer.inp[slot] then return false end
      local load = row.need[slot] * row.take + peer.need[slot] * peer.take
      if load > cfg.lane_cap then return false end
    end
  end
  return true
end

-- The belts beside a row end behind its last machine and point at the tile after it. A belt that is laid across that tile gets all they carry: iron and copper of a row of circuits
-- went to the labs on the belt for military packs, stood before the arm there, and no ship ever left. Pipes, poles and belts underground may pass.
local function mouths(st, p)
  if not st.mouth then return end
  local spec = setmetatable({product = false, export = false}, {__index = p.spec})
  local list = p.spec.fluid and B.fluid_belts(p.F, spec, p.cells, p.row.joint) or B.row_belts(p.F, spec, 0, p.cells - 1, p.row.joint)
  local d, own = p.F:dir(4), {}
  local dx, dy = R.DX[floor(d / 4) + 1], R.DY[floor(d / 4) + 1]
  for _, e in ipairs(list) do own[k2(floor(e.x), floor(e.y))] = true end
  for _, e in ipairs(list) do
    local k = k2(floor(e.x) + dx, floor(e.y) + dy)
    if e.n == "transport-belt" and e.d == d and not own[k] then E.set(st, "mouth", k, true) end
  end
end
D._mouths = mouths
local function place_row(st, b, r, row, peer, previous)
  local cells = row.take * #r.pattern + (r.tail and 1 or 0)
  if st.cfg.compact_rows ~= false then r = B.compact(r) end
  local len = B.row_len(cells, r)
  -- Local q=7 is the product, q=8 an optional outer feed. The top bank
  -- faces down towards the bottom bank across one or two input belts.
  local edge = r.belts.D and 1 or 0
  local centre = edge + 6
  local mixed = peer and row.joint and peer.joint and row.joint.A and peer.joint.A
  if mixed then
    for _, slot in ipairs{"A","B"} do
      if row.need[slot] * row.take + peer.need[slot] * peer.take > 6.5 then mixed = false end
    end
  end
  local lower = centre - (r.belts.A and not mixed and 0 or 1)
  -- (only when asked for: beside the second row there is room as it is, and a wider first one moves everything behind it)
  local bio_pad = (r.key == "lab" and st.cfg.biolabs and st.cfg.biolabs_strip) and 5 or 0
  local height = (peer and lower + 8 + edge or B.ROW_H) + bio_pad
  -- room beyond the far end: for a pipe, for the way out of an exported pack, or for packs coming in from the second bus
  local wide = len + (r.fluid and 2 or r.export and 1 or r.key == "lab" and st.cfg.campus and B.FEED + 3 or 0)
  local sides = row.want and {row.want} or b.flip and {1, -1} or {-1, 1}
  local first = 6
  for _, slot in ipairs{"A", "B", "C", "D"} do
    if r.belts[slot] then
      local l = row.inp[slot]
      if not l.v0 then return nil end
      first = max(first, max(l.v0, l.joined or 0) + 2 - B.SLOT_Q[slot] - (slot == "D" and 5 or 0))
    end
  end
  local probe, bcache = new_tmp(), {}
  -- Continue A/B/A/B along the same bus edge. The previous B owns the
  -- footprint of the common third input, but either bank may open it.
  local repeat_pair = peer and previous and previous.spec.outer and (not row.want or row.want == previous.sd)
  local link = repeat_pair and edge == 1 and previous.cells >= cells and previous.row.inp.D == row.inp.D
      and previous.row.need.D * previous.row.take + row.need.D * row.take <= st.cfg.lane_cap
  local adjacent = repeat_pair and previous.v0 + 8 + (link and 0 or edge)
  local limit = b.len - height - 2
  if adjacent and (adjacent < first or adjacent > limit) then adjacent = nil end
  for step = adjacent and first - 1 or first, limit do
    local continuing = step < first
    local reuse = continuing and link
    local skip = reuse and 1 or 0
    local v0 = continuing and adjacent or step
    local best
    for _, sd in ipairs(sides) do
      local F = frame(b.F, sd == 1 and b.w + B.MARGIN or -B.MARGIN, v0, 0, sd == -1)
      if (not continuing or sd == previous.sd) and rect_ok(st, F, 0, skip, wide, height - skip) then
        local tmp, ports = new_tmp(), {}
        if peer then
          -- Fixed exits keep the two product lanes on opposite halves through the merge.
          local function port(slot, lane, offset, out)
            ports[#ports + 1] = {slot = slot, lane = lane, line = v0 + offset, out = out, range = "SELF"}
          end
          port("C", row.out, edge, true)
          if continuing then ports[1].range, ports[1].flip = "C", true end
          if r.belts.A then port("A", row.inp.A, mixed and centre + 1 or centre) end
          port("B", row.inp.B, lower + 1)
          if r.belts.D and not reuse then port("D", row.inp.D, 0) end
          port("C", peer.out, lower + 7, true)
          if r.belts.D then
            port("D", peer.inp.D, lower + 8)
            ports[#ports].range = "D"  -- step past the output merge if it blocks the crossing
          end
        else
          for _, slot in ipairs{"A", "B", "C", "D"} do
            if r.belts[slot] then ports[#ports + 1] = {slot = slot, lane = row.inp[slot], line = v0 + B.SLOT_Q[slot]} end
          end
          if r.fluid and r.product then ports[#ports + 1] = {slot = "A", lane = row.out, line = v0, out = true, sideload = r.flank}
          elseif r.product and not r.export then ports[#ports + 1] = {slot = "C", lane = row.out, line = v0 + 7, out = true} end
        end
        for pi = 1, #ports do
          local bc = bcache[pi]
          if not bc then bc = {[-1] = {}, [1] = {}}; bcache[pi] = bc end
        end
        local try, acc, fail_idx = {}, nil, nil
        if not peer and #ports > 1 then
          for pi = #ports, 2, -1 do
            if not port_available(st, b, sd, ports[pi], probe, bcache[pi][sd]) then fail_idx = pi; break end
          end
        end
        if fail_idx then
          try.deep = fail_idx
        else
          acc = connect(st, b, tmp, sd, ports, 1, try, bcache)
        end
        if not acc then
          local w = ports[try.deep]
          local k = (w.out and "out:" or "in:") .. w.lane.item
          st.why_not = st.why_not or {}; st.why_not[r.key] = st.why_not[r.key] or {}
          st.why_not[r.key][k] = (st.why_not[r.key][k] or "") .. v0 .. (sd == 1 and "R" or "L") .. " "
        end
        if acc then
          local runs = flatten(acc)
          -- (labs get the belts of a colour when that colour is made)
          local arms
          if r.key == "lab" then arms = {}; for i, w in ipairs(ports) do arms[w.slot] = flatten{acc[i]} end end
          -- Compare complete connections at equal depth before claiming either side.
          local trunks = T.trunks()
          local cost = T.trees(F:rect(0, 0, len, height))
          for _, e in ipairs(runs) do
            cost = cost + (e.n == "underground-belt" and 4 or 1)
            if trunks[k2(floor(e.x), floor(e.y))] then cost = cost + R.TREE_COST end
          end
          if not best or cost < best.cost then
            best = {cost = cost, tmp = tmp, sd = sd, F = F, runs = runs, arms = arms, paths = acc}
          end
        end
      end
    end
    if best then
      local tmp, sd, F, runs, arms = best.tmp, best.sd, best.F, best.runs, best.arms
      local cuts = commit(st, b, tmp)
      b.deep = max(b.deep or 0, v0 + height + 5)
      local core_h = height - bio_pad
      local x, y, w, h = F:rect(0, skip, r.key == "lab" and wide or len, peer and centre + 2 - skip or core_h)
      E.claim_rect(st, x, y, w, h)
      if peer then
        E.claim_rect(st, F:rect(0, centre + 2, B.row_len(peer.take * #r.pattern, r), core_h - centre - 2))
      end
      if bio_pad > 0 then
        local bx, by, bw, bh = F:rect(0, core_h, len, bio_pad)
        for ix = bx, bx + bw - 1 do for iy = by, by + bh - 1 do
          local k = ix * 4096 + iy
          if not st.occ[k] then st.occ[k] = "biolabs" end
        end end
      end
      adopt(b, tmp)
      if r.fluid then for _, e in ipairs(B.fluid_belts(F, r, cells)) do if e.n == "pipe" then E.claim(st, {e}) end end end
      local seq = {}
      for _ = 1, row.take do for _, c in ipairs(r.pattern) do seq[#seq + 1] = c end end
      if r.tail then seq[#seq + 1] = r.tail end
      b.flip = sd == -1
      local p = {key = b.pre .. r.key, spec = r, F = F, seq = seq, cells = cells, runs = runs, arms = arms, cuts = cuts, v0 = v0, sd = sd, row = row, pre = b.pre}
      if not peer then return p end
      local top, bottom = {}, {}
      for k, value in pairs(r) do top[k], bottom[k] = value, value end
      top.reverse_inputs = r.belts.A ~= nil and not mixed
      bottom.outer = {D = r.belts.D}
      if not mixed then row.joint, peer.joint = nil, nil end
      p.F, p.spec = frame(F, 0, edge + 8, 0, false, true), top
      local other = {key = p.key, spec = bottom, F = frame(F, 0, lower), seq = seq,
        cells = peer.take * #r.pattern, cuts = {}, v0 = v0 + lower, sd = sd, row = peer, pre = b.pre}
      local paths, later = best.paths, {}
      for i = 1, 1 + edge do table.insert(later, 1, table.remove(paths)) end
      p.runs, other.runs = flatten(paths), flatten(later)
      for i = #cuts, 1, -1 do
        if cuts[i][2] >= v0 + lower + 7 then table.insert(other.cuts, table.remove(cuts, i)) end
      end
      if edge == 1 then
        other.edge_count = #later[2][1] + #later[2][2]
        if reuse then
          local feed = {runs = {}, drawn = 0}
          for i = 1, previous.edge_count do table.insert(feed.runs, 1, table.remove(previous.runs)) end
          for i, cut in ipairs(previous.cuts) do
            if cut[1] == row.inp.D then feed.cut = table.remove(previous.cuts, i); break end
          end
          previous.feed, p.feed = feed, feed
        end
      end
      return p, other
    end
  end
end

-- A block of its own shape beside the bus. `flip`: on the right it is turned upside down, which keeps fluid ports on the same hand.
local function place_shape(st, b, row, w, h, flip, ports_of)
  local probe, bcache = new_tmp(), {}
  for v0 = 6, b.len - h - 2 do
    for _, sd in ipairs(row.want and {row.want} or {-1, 1}) do
      local turn = flip and sd == 1
      local F = frame(b.F, sd == 1 and b.w + B.MARGIN or -B.MARGIN, turn and v0 + h or v0, 0, sd == -1, turn)
      if rect_ok(st, F, 0, 0, w + 3, h) then
        local ports = ports_of(function(q) return turn and v0 + h - 1 - q or v0 + q end, turn)
        for pi = 1, #ports do
          if not bcache[pi] then bcache[pi] = {[-1] = {}, [1] = {}} end
        end
        local ok_all = true
        for pi = #ports, 1, -1 do
          if not port_available(st, b, sd, ports[pi], probe, bcache[pi][sd]) then ok_all = false; break end
        end
        if ok_all then
          local tmp = new_tmp()
          local acc = connect(st, b, tmp, sd, ports, 1, {}, bcache)
          if acc then
            local cuts = commit(st, b, tmp)
            b.deep = max(b.deep or 0, v0 + h + 5)
            adopt(b, tmp)
            local x, y, rw, rh = F:rect(0, 0, w, h)
            E.claim_rect(st, x, y, rw, rh)
            return {F = F, runs = flatten(acc), cuts = cuts, v0 = v0, sd = sd, row = row, pre = b.pre}
          end
        end
      end
    end
  end
end
local function place_acid(st, b, row)
  local p = place_shape(st, b, row, B.ACID_W, B.ACID_H, false, function(line)
    return {{slot = "X", lane = row.inp.X, line = line(3)}, {slot = "Z", lane = row.inp.Z, line = line(5)}}
  end)
  if p then p.o = B.acid(p.F); p.key = b.pre .. "acid"; E.claim(st, p.o.plant) end
  return p
end
local function place_silo(st, b, row)
  local want = math.max(1, math.min(4, st.cfg.silos or 1))
  for n = want, 1, -1 do
    local p = place_shape(st, b, row, B.silo_w(n), B.SILO_H, false, function(line)
      return {{slot = "A", lane = row.inp.A, line = line(0)}, {slot = "B", lane = row.inp.B, line = line(1)}, {slot = "D", lane = row.inp.D, line = line(13)}}
    end)
    if p then
      p.belts, p.ents, p.extra_silos = B.silo(p.F, n)
      p.key, p.silo_n = b.pre .. "silo", n
      return p
    end
  end
end
local function place_fuel(st, b, row)
  local p = place_shape(st, b, row, B.FUEL_W, B.FUEL_H, true, function(line, turn)
    return {{slot = "D", lane = row.out, line = line(21), out = true, flip = turn}}
  end)
  if p then p.o = B.fuel(p.F); p.key = b.pre .. "fuel"; E.claim(st, p.o.pipes); E.claim(st, p.o.machines) end
  return p
end

local function place_oil(st, b, row)
  local len = B.oil_len(row.nr)
  local probe, bcache = new_tmp(), {}
  for v0 = 6, b.len - B.OIL_H - 2 do
    for _, sd in ipairs(row.want and {row.want} or {-1, 1}) do
      -- mirrored vertically on the right, so the sulfur plant's water port always faces away from the bus
      local flip = sd == 1
      local F = frame(b.F, sd == 1 and b.w + B.MARGIN or -B.MARGIN, flip and v0 + B.OIL_H or v0, 0, sd == -1, flip)
      local function line(q) return flip and v0 + B.OIL_H - 1 - q or v0 + q end
      if rect_ok(st, F, 0, 0, len, B.OIL_H) then
        -- three belts leave the block side by side: plastic, coal, sulfur
        local ports = {{slot = "C", lane = row.out, line = line(11), out = true, flip = flip, sideload = row.side % 2 == 0}, {slot = "D", lane = row.inp.coal, line = line(12), flip = flip, range = "SELF"}}
        if row.sulfur then ports[3] = {slot = "D", lane = row.sulfur, line = line(13), out = true, flip = flip} end
        for pi = 1, #ports do if not bcache[pi] then bcache[pi] = {[-1] = {}, [1] = {}} end end
        local ok_all = true
        for pi = #ports, 1, -1 do
          if not port_available(st, b, sd, ports[pi], probe, bcache[pi][sd]) then ok_all = false; break end
        end
        if ok_all then
          local tmp = new_tmp()
          local acc = connect(st, b, tmp, sd, ports, 1, {}, bcache)
          if acc then
            local cuts = commit(st, b, tmp)
            b.deep = max(b.deep or 0, v0 + B.OIL_H + 5)
            adopt(b, tmp)
            local o = B.oil(F, row.nr, row.np)
            local x, y, w, h = F:rect(0, 0, len - 3, B.OIL_H)
            E.claim_rect(st, x, y, w, h)
            return {F = F, o = o, runs = {plastic = flatten{acc[1]}, coal = flatten{acc[2]}, sulfur = acc[3] and flatten{acc[3]}}, cuts = cuts, v0 = v0, sd = sd, row = row, pre = b.pre}
          end
        end
      end
    end
  end
end

---------------------------------------------------------------- ore, smelters, blocks beside the bus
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
-- Best straight strip of up to `n` drills on `ore`, with its exit towards (tx, ty). Only when nothing lies within 230 tiles is the whole survey searched.
local find_strip
function find_strip(st, ore, n, tx, ty, tag, reach)
  local best
  reach = reach or 230
  local cx, cy, min_ore = st.hub.x, st.hub.y, st.cfg.min_ore or 5000
  local blk_g, any_g, ore_gs, amt_gs, TR, TW = T.grids()
  local ore_g, amt_g = ore_gs[ore], amt_gs[ore]
  local columns = ore_g.columns
  local lim_lo, lim_hi = -TR + 1, TR - 1
  local occ = st.occ
  local strip_defs = B.STRIP
  local n_strip = #strip_defs
  local min_n6 = min(n, 6)

  local function gsum(g, x, y, w, h)
    local x0, y0 = x + TR, y + TR
    local x1, y1 = x0 + w, y0 + h
    if x0 < 0 or y0 < 0 or x1 >= TW or y1 >= TW then return nil end
    if g == ore_g then x0, x1 = columns[x0], columns[x1] end
    local a, b = g[y0], g[y1]
    return b[x1] - a[x1] - b[x0] + a[x0]
  end
  local function drill_fast(dx, dy)
    local x0, y0 = dx - 1 + TR, dy - 1 + TR
    local x1, y1 = x0 + 5, y0 + 5
    if x0 < 0 or y0 < 0 or x1 >= TW or y1 >= TW then return false end
    local oa, ob = ore_g[y0], ore_g[y1]
    local lo, hi = columns[x0], columns[x1]
    local cnt = ob[hi] - oa[hi] - ob[lo] + oa[lo]
    if cnt < 12 then return false end
    local aa, ab = any_g[y0], any_g[y1]
    if ab[x1] - aa[x1] - ab[x0] + aa[x0] ~= cnt then return false end
    local ma, mb = amt_g[y0], amt_g[y1]
    if mb[hi] - ma[hi] - mb[lo] + ma[lo] < min_ore then return false end
    local bx0, by0 = dx + TR, dy + TR
    local bx1, by1 = bx0 + 3, by0 + 3
    local ba, bb = blk_g[by0], blk_g[by1]
    return bb[bx1] - ba[bx1] - bb[bx0] + ba[bx0] == 0
  end
  local function rect_free7(x, y)
    for a = x, x + 6 do
      local a4 = a * 4096
      for b = y, y + 6 do if occ[a4 + b] then return false end end
    end
    return true
  end

  for rot = 0, 3 do
    local F0 = frame(nil, 0, 0, rot)
    local b0 = rot == 0 and cy or rot == 2 and -cy or rot == 1 and -cx or cx
    local base_a = rot == 0 and cx or rot == 2 and -cx or rot == 1 and cy or -cy
    local m0, m1 = floor((b0 - reach) / 7), floor((b0 + reach) / 7)
    local dir = rot == 0 and 3 or rot == 1 and 4 or rot == 2 and 1 or 2
    -- Precompute drill local offsets for this rotation to avoid F0:rect calls inside inner loops
    local dd_x, dd_y = {}, {}
    for q = 1, n_strip do
      local d = strip_defs[q]
      if rot == 0 then dd_x[q], dd_y[q] = d[1], d[2]
      elseif rot == 1 then dd_x[q], dd_y[q] = -d[2] - 3, d[1]
      elseif rot == 2 then dd_x[q], dd_y[q] = -d[1] - 3, -d[2] - 3
      else dd_x[q], dd_y[q] = d[2], -d[1] - 3 end
    end
    for c = -reach, reach do
      local a0 = base_a + c
      local wx, wy, ww, wh = F0:rect(a0 - 3, b0 - reach, 7, 2 * reach)
      local x2, y2 = min(wx + ww, lim_hi), min(wy + wh, lim_hi)
      wx, wy = max(wx, lim_lo), max(wy, lim_lo); ww, wh = x2 - wx, y2 - wy
      if ww > 0 and wh > 0 and (gsum(ore_g, wx, wy, ww, wh) or 0) >= 60 then
        -- Precompute 7x7 module validity once per integer b across [7*m0, 7*m1 + 6] by skipping empty 35-tile chunks.
        local b_lo, b_hi = 7 * m0, 7 * m1 + 6
        local mod_keep, mod_k = {}, {}
        local b = b_lo
        while b <= b_hi do
          -- Coarse 35-tile window check (covers b .. b + 28 inclusive with 7-tile module height)
          local span = min(35, b_hi - b + 7)
          local cx0, cy0, cw, ch
          if rot == 0 then cx0, cy0, cw, ch = a0 - 3, b, 7, span
          elseif rot == 1 then cx0, cy0, cw, ch = -b - span, a0 - 3, span, 7
          elseif rot == 2 then cx0, cy0, cw, ch = -a0 - 4, -b - span, 7, span
          else cx0, cy0, cw, ch = b, -a0 - 4, span, 7 end
          local sx1, sy1 = max(cx0, lim_lo), max(cy0, lim_lo)
          local sx2, sy2 = min(cx0 + cw, lim_hi), min(cy0 + ch, lim_hi)
          if sx2 > sx1 and sy2 > sy1 and (gsum(ore_g, sx1, sy1, sx2 - sx1, sy2 - sy1) or 0) >= 20 then
            local bend = min(b_hi, b + 27)
            for bb = b, bend do
              local x, y
              if rot == 0 then x, y = a0 - 3, bb
              elseif rot == 1 then x, y = -bb - 7, a0 - 3
              elseif rot == 2 then x, y = -a0 - 4, -bb - 7
              else x, y = bb, -a0 - 4 end
              if (gsum(ore_g, x, y, 7, 7) or 0) >= 20 and gsum(blk_g, x, y, 7, 7) == 0 and rect_free7(x, y) then
                local keep, k = {}, 0
                for q = 1, n_strip do
                  local dx, dy
                  if rot == 0 then dx, dy = a0 + dd_x[q], bb + dd_y[q]
                  elseif rot == 1 then dx, dy = -bb + dd_x[q], a0 + dd_y[q]
                  elseif rot == 2 then dx, dy = -a0 + dd_x[q], -bb + dd_y[q]
                  else dx, dy = bb + dd_x[q], -a0 + dd_y[q] end
                  if drill_fast(dx, dy) then keep[q] = true; k = k + 1 end
                end
                if k >= 2 then mod_keep[bb], mod_k[bb] = keep, k end
              end
            end
          end
          b = b + 28
        end
        if next(mod_k) then
          for phase = 0, 6 do
            local run, count = {}, 0
            local function close()
              if count >= min_n6 then
                local last = run[#run]
                local ex, ey = F0:tile(a0, 7 * last.m + phase + 7)
                if not occ[ex * 4096 + ey] and gsum(blk_g, ex, ey, 1, 1) == 0 then
                  local short = max(0, n - count)
                  local v = abs(ex - tx) + abs(ey - ty) + short * 30 + #run * 3
                  if not best or v < best.v then local way = corridor(st, ex, ey, dir); if way then best = {v = v, rot = rot, a = a0, phase = phase, run = run, count = count, exit = {ex, ey}, gate = way} end end
                end
              end
              run, count = {}, 0
            end
            for m = m0, m1 do
              local bb = 7 * m + phase
              local k = mod_k[bb]
              if k then
                run[#run + 1] = {m = m, keep = mod_keep[bb], n = k}; count = count + k
                while count - run[1].n >= n do count = count - run[1].n; table.remove(run, 1) end
                if count >= n then
                  local keep_run, keep_count = {}, count
                  for i = 1, #run do keep_run[i] = run[i] end
                  local last = run[#run]
                  local ex, ey = F0:tile(a0, 7 * last.m + phase + 7)
                  if not occ[ex * 4096 + ey] and gsum(blk_g, ex, ey, 1, 1) == 0 then
                    local v = abs(ex - tx) + abs(ey - ty) + #run * 3
                    if not best or v < best.v then local way = corridor(st, ex, ey, dir); if way then best = {v = v, rot = rot, a = a0, phase = phase, run = keep_run, count = keep_count, exit = {ex, ey}, gate = way} end end
                  end
                end
              elseif #run > 0 then close() end
            end
            close()
          end
        end
      end
    end
  end
  if not best then return reach == 230 and find_strip(st, ore, n, tx, ty, tag, T.R + 200) or nil end
  local F = frame(nil, 0, 0, best.rot)
  local G = frame(F, best.a, best.phase)
  best.F, best.ore = G, ore
  best.dir = best.rot == 0 and 3 or best.rot == 1 and 4 or best.rot == 2 and 1 or 2   -- router heading of +b
  st.tag = tag or "strip"
  for _, r in ipairs(best.run) do
    local x, y, w, h = G:rect(-3, 7 * r.m, 7, 7)
    E.claim_rect(st, x, y, w, h)
  end
  -- The far end of a strip opens last. Until then the first drills of a new game may stand there: without coal of its own a start by hand digs
  -- every piece from the ground.
  if ore == "coal" and not (tag and tag:find("^late")) then
    st.tag = "late coal"
    for i = 1, min(2, #best.run - 1) do E.claim_rect(st, G:rect(-3, 7 * best.run[i].m, 7, 7)) end
  end
  best.shut = {}
  for i, k in ipairs(best.gate) do if not st.occ[k] then st.occ[k] = true; best.shut[i] = k end end
  return best
end
local function unshut(st, s) for _, k in pairs(s.shut or {}) do E.set(st, "occ", k, nil) end s.shut = nil end
local function heading(rot) return rot == 0 and 3 or rot == 1 and 4 or rot == 2 and 1 or 2 end  -- +b
local function heading_a(rot) return rot == 0 and 2 or rot == 1 and 3 or rot == 2 and 4 or 1 end -- +a

-- Free rectangle for a block. `score(F)` gets the frame and returns a cost; the cheapest place that is really free wins.
local function find_block(st, w, h, a0, b0, cx, cy, reach, score, keepout, margin, shortlist)
  local list, F = {}, frame(nil, 0, 0, 0)
  margin = margin or 1
  local function box() return F:rect(a0 - margin, b0 - margin, w + 2 * margin, h + 2 * margin) end
  for rot = 0, 3 do
    for x = floor(cx) - reach, floor(cx) + reach, 3 do for y = floor(cy) - reach, floor(cy) + reach, 3 do
      F.ox, F.oy, F.rot = x, y, rot
      local rx, ry, rw, rh = box()
      if E.buildable(rx, ry, rw, rh) and not (keepout and rx < keepout[1] + keepout[3] and rx + rw > keepout[1] and ry < keepout[2] + keepout[4] and ry + rh > keepout[2]) then
        local trees = T.trees(rx, ry, rw, rh)
        list[#list + 1] = {score(F, rot) + trees, rx * 4096 + ry + rot * 0.1, x, y, rot}
      end
    end end
  end
  table.sort(list, function(p, q) if p[1] ~= q[1] then return p[1] < q[1] end return p[2] < q[2] end)
  for _, c in ipairs(list) do
    F.ox, F.oy, F.rot = c[3], c[4], c[5]
    if E.rect_free(st, box()) then
      if not shortlist then
        st.tag = "block"
        E.claim_rect(st, F:rect(a0, b0, w, h))
        return F, c[5], c[1]
      end
      -- Nearby translations usually face the same obstruction.
      local distinct = true
      for _, q in ipairs(shortlist) do
        if q.rot == F.rot and abs(q.ox - F.ox) + abs(q.oy - F.oy) < 16 then distinct = false; break end
      end
      if distinct then
        shortlist[#shortlist + 1] = frame(nil, F.ox, F.oy, F.rot)
        if #shortlist == 5 then return end
      end
    end
  end
end

local function run_belt(st, name, sx, sy, sd, gx, gy, gd, probe)
  local e = R.belt(st, sx, sy, sd, gx, gy, gd)
  -- Bus 1 must stay purely yellow while fast undergrounds are locked, or pre-logistics-2 iron/gear lines deadlock green science.
  if not e and not st.later and st.cfg.red_hops == "last" and R.PATIENCE < 3 then
    local p = R.PATIENCE
    R.PATIENCE = 3; e = R.belt(st, sx, sy, sd, gx, gy, gd); R.PATIENCE = p
  end
  -- red undergrounds nobody can make yet: only on the second bus (st.later), never on bus 1 or the mall
  if not e and st.cfg.red_hops == "last" and st.later and not name:find("mall") then
    R.FAST_COST = 12; e = R.belt(st, sx, sy, sd, gx, gy, gd); R.FAST_COST = nil
    if e and not probe then local n = 0; for _, q in ipairs(e) do if q.n:find("^fast") then n = n + 1 end end; E.log{event = "red", what = name, n = n} end
  end
  if probe and not e then return nil end
  if not e then E.log{event = "route_failed", what = name, why = R.why, from = {sx, sy}, to = {gx, gy}, at = {tostring(st.occ[k2(sx, sy)]), tostring(st.occ[k2(gx, gy)])}}; return nil end
  if st.outpost then local n = 0; for _, q in ipairs(e) do if q.io == "input" then n = n + 1 end end; E.log{event = "belt", what = name, pieces = #e, dives = n, direct = math.abs(sx - gx) + math.abs(sy - gy)} end
  st.tag = "run " .. name
  E.claim(st, e)
  return e
end

-- Count the whole journey including underground spans. The route lists run
-- backwards from the inlet and water ends with its offshore pump.
local function travel(run)
  local n = 0
  for i = 2, #run do
    local a, b = run[i - 1], run[i]
    n = n + abs(a.x - b.x) + abs(a.y - b.y)
  end
  return n
end

-- Compare exits after routing the ore. Trial underground spans and surface
-- claims must both disappear before trying the other end of the same site.
local function smelter_exit(st, name, F, last, hx, hy, gd)
  local near_x, near_y = F:tile(5, -B.SMELT_HEAD)
  local far_x, far_y = F:tile(5, last)
  local mark = #st.journal
  local function route(through)
    if through then
      E.set(st, "occ", k2(near_x, near_y), "block")
      E.set(st, "occ", k2(far_x, far_y), nil)
      return run_belt(st, name, far_x, far_y, heading(F.rot), hx, hy, gd, true)
    end
    return run_belt(st, name, near_x, near_y, heading((F.rot + 2) % 4), hx, hy, gd, true)
  end
  local function cost(run)
    if not run then return huge end
    local n, trunks = travel(run), T.trunks()
    for _, e in ipairs(run) do
      if e.io == "input" then n = n + (e.n == "fast-underground-belt" and 12 or 6) end
      if trunks[k2(floor(e.x), floor(e.y))] then n = n + R.TREE_COST end
    end
    return n
  end
  local near = route(false)
  local limit = cost(near)
  if abs(far_x - hx) + abs(far_y - hy) >= limit then return near, false end
  E.rollback(st, mark)
  local far = route(true)
  if cost(far) < limit then return far, true end
  E.rollback(st, mark)
  if near then return route(false), false end
end

-- Move the five head tiles to the far end. Lay the entire output with
-- the first chunk, so even a partial column can deliver.
local function through_column(F, last, L, bar)
  local offset = 1 - B.SMELT_HEAD
  local body = frame(F, 0, offset)
  local tail = frame(F, 0, last + offset, 0, false, true)
  local head, tap = B.smelter_head(tail, L.tap, L.item, bar, false, true)
  for q = 0, last - 1 do head[#head + 1] = body:ent("transport-belt", 5, q, 8) end
  return body, head, tap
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
    -- Reserve both possible exits inside the same rectangle.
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
    do local x, y = F:tile(4, last); E.set(st, "occ", k2(x, y), "stop") end
    -- (a new game burns coal for its first hours: a belt with it comes to every smelter of the first bus, and its way in and out stays open)
    line.coal = st.cfg.start == "scratch" and st.cfg.scratch.fires and b.pre == "" or nil
    local ix, iy = open_tile(line.coal and 2 or 4, b0)
    avoid[#avoid + 1] = {ix, iy}
    local function way(from, to)
      for q = from, to do for _, r in ipairs{-4, -2} do
        local k = k2(F:tile(-q, r))
        if not st.occ[k] then E.set(st, "occ", k, "way fire"); line.ways[#line.ways + 1] = {k, r} end
      end end
    end
    if line.coal then line.ways = {}; way(1, 2) end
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
    local bar = L.item == "iron-plate" and 12 or L.item == "steel-plate" and line.coal and 3 or 6
    -- Coal injection and the first mall's wired docks are anchored to the head.
    if not line.coal and (not L.tap or b.pre ~= "") then
      line.trunk, line.smelt.through = smelter_exit(st, L.key .. " out", F, last, hx, hy, L.goal and L.goal[3] or b.head)
      if not line.trunk then return nil end
      if line.smelt.through then
        line.smelt.F, line.head, line.tap = through_column(F, last, L, bar)
        E.log{event = "through_smelter", what = L.key, tiles = last, out = #line.trunk}
      else
        line.head, line.tap = B.smelter_head(F, L.tap, L.item, bar)
      end
      return line
    end
    line.head, line.tap = B.smelter_head(F, L.tap, L.item, bar, line.coal)
    sd = (heading(rot) + 1) % 4 + 1
    if line.coal then way(3, 6) end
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

-- Plates for the mall by belt: the branch at the smelter runs on to a dock beside the mall's roboport, so that robots only make short hops.
-- A branch that finds no way keeps its chest at the smelter.
-- With the belt loop round the mall the docks lie at its two ends (B.ring_dock): what arrives there goes onto the loop, and only what that leaves into the chest.
local DOCKS = {{19, 0, 1}, {21, 0, 1}, {19, 26, -1}, {21, 26, -1}}
local function feed_mall(st, d, plan)
  local cost = R.FAST_COST
  if st.cfg.red_hops == "last" then R.FAST_COST = nil end
  local docks, ring = d.mall.docks or DOCKS, d.mall.ring
  -- the way in to a dock of the loop stays open while the belts to the others are drawn
  local function door(i, val)
    local q = docks[i]
    for a = 1, 2 do local k = k2(d.mall.x + q[1] + (q[1] == 0 and -a or a), d.mall.y + q[2]); if val == nil and st.occ[k] == "way dock" or val and not st.occ[k] then st.occ[k] = val end end
  end
  local taken, poles = {}, {}
  if ring then for i in ipairs(docks) do door(i, "way dock") end end
  for _, item in ipairs{"iron-plate", "copper-plate", "steel-plate", "stone-brick"} do
    local t, F, head = d.taps[item], nil, nil
    for _, L in ipairs(plan) do local line = d.lines[L.key]; if L.item == item and L.tap and line and line.smelt then F, head = line.smelt.F, {line.head, line.tap} end end
    if t and t.smelter and F then
      local sx, sy = F:tile(6, -4)
      -- the nearest free dock
      local list = {}
      for i, q in ipairs(docks) do if not taken[i] then list[#list + 1] = {i = i, x = d.mall.x + q[1], y = d.mall.y + q[2], s = q[3] or 1, d = not q[3] and (q[1] == 0 and 2 or 4) or q[3] == 1 and 3 or 1} end end
      table.sort(list, function(p, q) return abs(p.x - sx) + abs(p.y - sy) < abs(q.x - sx) + abs(q.y - sy) end)
      local old = {}
      for _, q in ipairs{{6, -4}, {6, -5}, {6, -6}, {7, -4}} do local x, y = F:tile(q[1], q[2]); old[k2(x, y)] = st.occ[k2(x, y)] end
      local run
      -- (once more through the gaps in the head of the smelter, if there is no other way out: its whole ground is taken for one block. One factory had its copper carried by
      -- hand for the whole game, to a loop that turns three plates a second into cable, while the belt of the smelter stood full)
      local gaps = {}
      local function open_gaps()
        local used = {}
        for _, l in ipairs(head) do for _, e in ipairs(l or {}) do
          local p = prototypes.entity[e.n]
          local w, h = p.tile_width, p.tile_height
          if e.d == 4 or e.d == 12 then w, h = h, w end
          for x = floor(e.x - w / 2 + 0.1), floor(e.x + w / 2 - 0.1) do for y = floor(e.y - h / 2 + 0.1), floor(e.y + h / 2 - 0.1) do used[k2(x, y)] = true end end
        end end
        for a = 0, 9 do for bb = -B.SMELT_HEAD, -1 do
          local k = k2(F:tile(a, bb))
          if st.occ[k] == "block" and not used[k] then st.occ[k] = nil; gaps[#gaps + 1] = k end
        end end
      end
      for pass = 1, ring and 2 or 1 do if pass == 2 and not run then open_gaps() end; for _, c in ipairs(list) do
        if not run then
          for k in pairs(old) do st.occ[k] = nil end
          local was = st.occ[k2(c.x, c.y)]
          st.occ[k2(c.x, c.y)] = nil
          if ring then door(c.i) end
          run = run_belt(st, item .. " to mall", sx, sy, floor(F:dir(0) / 4) + 1, c.x, c.y, c.d)
          if run then
            taken[c.i] = item
            local last = table.remove(run, 1)
            last.tapbelt = item
            local up = c.s == 1 and 0 or 8
            local ents, gate = {t.ents[1], last, {n = "fast-inserter", x = c.x + 0.5, y = c.y + c.s + 0.5, d = up}, {n = "passive-provider-chest", x = c.x + 0.5, y = c.y + 2 * c.s + 0.5, bar = t.ents[4].bar, tap = item}}, nil
            if ring then
              local dock
              dock, gate = B.ring_dock(d.mall.x, d.mall.y, c.i, item, min(t.ents[4].bar, 4))
              for q = 1, 3 do ents[2 + q] = dock[q] end
            elseif not poles[c.s] then poles[c.s] = true; ents[5] = {n = "medium-electric-pole", x = d.mall.x + 20.5, y = c.y + c.s + 0.5} end
            t.ents, t.run, t.gate = ents, run, gate
            E.log{event = "feed", item = item, belts = #run}
          else
            st.occ[k2(c.x, c.y)] = was
            if ring then door(c.i, "way dock") end
            for k, v in pairs(old) do st.occ[k] = v end
          end
        end
      end end
      for _, k in ipairs(gaps) do if not st.occ[k] then st.occ[k] = "block" end end
    end
  end
  if ring then for i in ipairs(docks) do door(i) end end
  if ring then d.mall.taken = taken end
  R.FAST_COST = cost
end
-- What comes off the bus and is wanted in the mall all the time gets a belt as well, loaded by an arm from the chest at its tap. (Nineteen times in twenty when a
-- machine stood without red circuits enough of them lay in that chest, a hundred and fifty tiles off.)
-- (Drawn last of all, on ground both buses left free: drawn with the first one it cut off the water of the second, which had to go elsewhere.)
function D.link(st)
  local d = st.D
  local docks, taken = d.mall.docks, d.mall.taken
  if not d.mall.ring or not taken then return end
  local cost = R.FAST_COST
  if st.cfg.red_hops == "last" then R.FAST_COST = nil end
  for _, item in ipairs{"advanced-circuit"} do
    local t = d.taps[item]
    local box, pole = t and not t.smelter and t.ents[4], t and t.ents[5]
    local list, run = {}, nil
    for i, q in ipairs(box and docks or {}) do if not taken[i] then
      for h = 1, 4 do
        local ax, ay = floor(box.x) + R.DX[h], floor(box.y) + R.DY[h]
        local sx, sy = ax + R.DX[h], ay + R.DY[h]
        if not st.occ[k2(ax, ay)] and not st.occ[k2(sx, sy)] and T.clear(ax, ay, 1, 1) and T.clear(sx, sy, 1, 1) and max(abs(ax + 0.5 - pole.x), abs(ay + 0.5 - pole.y)) <= 2 then
          local gx, gy = d.mall.x + q[1], d.mall.y + q[2]
          list[#list + 1] = {v = abs(sx - gx) + abs(sy - gy), i = i, h = h, ax = ax, ay = ay, sx = sx, sy = sy, gx = gx, gy = gy, d = q[1] == 0 and 2 or 4}
        end
      end
    end end
    table.sort(list, function(p, q) if p.v ~= q.v then return p.v < q.v end return p.i * 5 + p.h < q.i * 5 + q.h end)
    for _, c in ipairs(list) do if not run then
      local was = st.occ[k2(c.gx, c.gy)]
      local arm = {n = "fast-inserter", x = c.ax + 0.5, y = c.ay + 0.5, d = R.DIR[(c.h + 1) % 4 + 1], filter = {}}
      st.occ[k2(c.gx, c.gy)] = nil; E.claim(st, {arm})
      run = run_belt(st, item .. " to mall", c.sx, c.sy, c.h, c.gx, c.gy, c.d)
      if run then
        taken[c.i] = item
        local _, gate = B.ring_dock(d.mall.x, d.mall.y, c.i, item)
        gate[1].pace = 1
        t.link = {run = run, arm = arm, gate = gate, belt = run[#run], item = item}
        E.log{event = "feed", item = item, belts = #run}
      else st.occ[k2(c.gx, c.gy)] = was; st.occ[k2(c.ax, c.ay)] = nil end
    end end
  end
  R.FAST_COST = cost
end
-- A fresh strip for a line whose ore gives out: it runs into the far end of the strip `old`. Returns strip and belts, or nil and why.
-- The far end is often walled in by then. So it may also join the belts of the line from the side, wherever there is room beside them, and when one
-- strip finds no way another one is tried.
local function doors(st, runs, x, y, most)
  local out = {}
  for _, run in ipairs(runs) do
    local at = {}
    for _, e in ipairs(run) do at[k2(floor(e.x), floor(e.y))] = e end
    for _, e in ipairs(run) do
      if e.n == "transport-belt" then
        local q, tx, ty = e.d / 4 + 1, floor(e.x), floor(e.y)
        local back = at[k2(tx - R.DX[q], ty - R.DY[q])]
        for side = -1, 1, 2 do
          local lx, ly = tx + side * R.DY[q], ty - side * R.DX[q]
          if back and back.n == e.n and back.d == e.d and not st.occ[k2(lx, ly)] and T.clear(lx, ly, 1, 1) then
            out[#out + 1] = {lx, ly, side > 0 and q % 4 + 1 or (q - 2) % 4 + 1, abs(lx - x) + abs(ly - y)}
          end
        end
      end
    end
  end
  table.sort(out, function(p, q) if p[4] ~= q[4] then return p[4] < q[4] end return k2(p[1], p[2]) < k2(q[1], q[2]) end)
  -- a few places well apart
  local pick = {}
  for _, c in ipairs(out) do
    local new = #pick < most
    for _, o in ipairs(pick) do if abs(o[1] - c[1]) + abs(o[2] - c[2]) < 12 then new = false end end
    if new then pick[#pick + 1] = c end
  end
  return pick
end
function D.refill(st, L, n, key)
  T.survey(E.surface())
  local old = L.strips[#L.strips]
  local gx, gy = old.F:tile(0, 7 * old.run[1].m - 1)
  local runs = {}
  for _, r in ipairs(L.runs or {}) do runs[#runs + 1] = r end
  if L.run then runs[#runs + 1] = L.run end
  -- (ore must not get onto the belts behind a furnace)
  if not L.smelt and L.trunk then runs[#runs + 1] = L.trunk end
  for _, r in ipairs(L.fills or {}) do runs[#runs + 1] = r end
  local got, run
  local dives = {}
  st.journal = {}
  for try = 1, 3 do
    local s = not got and find_strip(st, old.ore, n, gx, gy, "strip")
    if s then
      unshut(st, s)
      local goals = {{gx, gy, old.dir}}
      for _, d in ipairs(doors(st, runs, s.exit[1], s.exit[2], 4)) do goals[#goals + 1] = d end
      local n0 = #st.journal
      for _, g in ipairs(goals) do
        if not run then run = run_belt(st, key .. " refill", s.exit[1], s.exit[2], s.dir, g[1], g[2], g[3]) end
      end
      if run then for i = n0 + 1, #st.journal do local m = st.journal[i]; if m[1] ~= "occ" and m[1] ~= "fl" then dives[#dives + 1] = m end end end
      if run then got = s end
    elseif try == 1 then
      E.rollback(st, 0); st.journal = nil
      st.wide = st.wide or st.cfg.wide   -- the next look goes further
      return nil, "no ore"
    end
  end
  -- the ground of the strips that found no way is free again
  E.rollback(st, 0); st.journal = nil
  if not got then return nil, "no way" end
  -- (what runs below ground stays taken. It was forgotten here, and the next line dived in between the two ends of such a belt: four hundred tiles of iron ore stood still in front of
  -- sixteen empty furnaces for the rest of the game)
  for _, m in ipairs(dives) do st[m[1]][m[2]] = true end
  for _, r in ipairs(got.run) do E.claim_rect(st, got.F:rect(-3, 7 * r.m, 7, 7)) end
  E.claim(st, run)
  L.fills = L.fills or {}; L.fills[#L.fills + 1] = run
  return got, run
end

---------------------------------------------------------------- oil field and water
-- A pipeline stops flowing when it spans more than 320 tiles either way. A pump ends one and begins the next.
local PIPE_SPAN, PUMP_SPAN = 300, 250
local span = Pipes.span
-- Pumps for a run that is too long. `run` lists its pieces from the goal back; `block` is what the goal end already joins. A buried stretch gives
-- its first two tiles to the pump and dives behind it. Returns false when no stretch has the room.
-- `tie`: `block` is a net with a length of its own, so the first pump stands as close to it as it can. What counts of it is the part that `run` joins.
-- (That part was not measured: a field joined with its first pump 16 tiles out, the net came to 320.8 tiles, and plastic and all research stopped for good.)
local function relay(st, run, block, tie)
  if tie then local net = Pipes.net({block}, run[1].x, run[1].y); if #net > 0 then block = net end end
  if span{run, block} <= PIPE_SPAN then return true end
  local x0, x1, y0, y1 = huge, -huge, huge, -huge
  local function grow(e) x0, x1, y0, y1 = min(x0, e.x), max(x1, e.x), min(y0, e.y), max(y1, e.y); return max(x1 - x0, y1 - y0) end
  if not tie then for _, e in ipairs(block) do grow(e) end end
  local spot, i = nil, 1
  while i <= #run do
    if tie and spot and Pipes.span{block, {table.unpack(run, 1, spot)}} > Pipes.LIMIT then spot = nil end
    if tie and not spot and Pipes.span{block, {table.unpack(run, 1, i)}} > Pipes.LIMIT then
      -- no buried stretch is near enough: two tiles of straight pipe do as well
      local q, dx, dy = Pipes.straight(run, block)
      if not q then return false end
      local b, c = run[q], table.remove(run, q + 1)
      run[q] = {n = "pump", x = (b.x + c.x) / 2, y = (b.y + c.y) / 2, d = dx == 1 and 4 or dx == -1 and 12 or dy == 1 and 8 or 0}
      E.claim(st, {run[q]})
      x0, x1, y0, y1 = huge, -huge, huge, -huge
      i, tie = q + 1, nil
    end
    if grow(run[i]) > PUMP_SPAN or tie and spot then
      if not spot then return false end
      tie = nil
      local a, dx, dy = run[spot], spot and run[spot].px, run[spot].py
      local pump = {n = "pump", x = a.x + dx / 2, y = a.y + dy / 2, d = a.pd}
      local dive = {n = "pipe-to-ground", x = a.x + 2 * dx, y = a.y + 2 * dy, d = a.d}
      a.px, a.py, a.pd = nil, nil, nil
      run[spot] = dive
      table.insert(run, spot + 1, pump)
      E.claim(st, {pump, dive})
      x0, x1, y0, y1 = huge, -huge, huge, -huge
      i, spot = spot + 1, nil
    end
    local b, a = run[i], run[i + 1]
    if a and a.n == "pipe-to-ground" and b.n == "pipe-to-ground" and abs(a.x - b.x) + abs(a.y - b.y) >= 4 then
      local dx, dy = b.x > a.x and 1 or b.x < a.x and -1 or 0, b.y > a.y and 1 or b.y < a.y and -1 or 0
      local ok = true
      for q = 1, 2 do
        local x, y = floor(a.x) + q * dx, floor(a.y) + q * dy
        ok = ok and T.clear(x, y, 1, 1) and not st.occ[k2(x, y)]
      end
      if ok then spot = i + 1; a.px, a.py, a.pd = dx, dy, dx == 1 and 4 or dx == -1 and 12 or dy == 1 and 8 or 0 end
    end
    i = i + 1
  end
  for _, e in ipairs(run) do e.px, e.py, e.pd = nil, nil, nil end
  return true
end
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
  -- A long coastline can need thousands of engine probes. Only the pump
  -- coordinates and orientation change between synchronous calls.
  local probe = {name = "offshore-pump", position = {}, force = "player", build_check_type = defines.build_check_type.manual}
  -- a pump is a little wider than its tile: two side by side cannot both be built
  local function crowded(x, y) for _, p in ipairs(st.pumps) do if max(abs(p[1] - x), abs(p[2] - y)) < 4 then return true end end end
  for _, k in ipairs(T.water) do
    local wx = floor(k / 4096 + 0.5)
    local wy = k - wx * 4096
    local d = abs(wx - gx) + abs(wy - gy)
    -- The pump is at most one tile away, its required clear outlet one
    -- tile farther. Deep water cannot supply a legal outlet in any rotation.
    if (not best or d < best.d) and max(abs(wx), abs(wy)) < T.R - 40
        and T.blocked(wx - 2, wy - 2, 5, 5) < 25 then
      for try = 0, 19 do
        local q, side = try % 4 + 1, floor(try / 4)
        local x, y = wx + (side > 0 and R.DX[side] or 0), wy + (side > 0 and R.DY[side] or 0)
        probe.position[1], probe.position[2], probe.direction = x + 0.5, y + 0.5, R.DIR[q]
        if s.can_place_entity(probe) then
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
local function water(st, what, gx, gy, probe)
  local s = shore(st, gx, gy)
  if probe and not s then return nil end
  if not s then E.log{event = "no_shore", what = what}; return nil end
  E.claim(st, {s.e}); st.pumps[#st.pumps + 1] = {floor(s.e.x), floor(s.e.y)}
  local e = R.pipe(st, {{s.x, s.y, s.q}}, gx, gy)
  if probe and not e then return nil end
  if not e then E.log{event = "route_failed", what = what .. " water", why = R.why, from = {s.x, s.y}, to = {gx, gy}, round = {tostring(st.occ[k2(gx, gy - 1)]), tostring(st.occ[k2(gx + 1, gy)]), tostring(st.occ[k2(gx, gy + 1)]), tostring(st.occ[k2(gx - 1, gy)])}}; return nil end
  E.claim(st, e)
  if not relay(st, e, {}) then
    if not probe then E.log{event = "route_failed", what = what .. " water", why = "too long"} end
    return nil
  end
  e[#e + 1] = s.e
  return e
end

---------------------------------------------------------------- bus site
local function clusters(taken)
  local bin, n, spots = 16, floor(T.R / 16) - 1, {}
  for _, ore in pairs{"iron-ore", "copper-ore", "coal", "stone"} do
    local s = {}
    for bx = -n, n - 1 do for by = -n, n - 1 do if T.ore(ore, bx * bin, by * bin, bin, bin) > 120 and not (taken and taken(bx * bin, by * bin, bin, bin) > 60) then s[#s + 1] = {bx * bin + 8, by * bin + 8} end end end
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
-- `near`: where the packs must go, for a bus that stands beside the first one.
local function bus_sites(st, spots, P, near)
  local list, w, len, arm = {}, 3 * P.lanes, P.spine, P.arm
  local taken = P.campus and T.counter(st.occ)
  local wells = {}
  if P.campus then for _, w in pairs(E.surface().find_entities_filtered{name = "crude-oil", area = {{-T.R + 30, -T.R + 30}, {T.R - 30, T.R - 30}}}) do
    if not st.wells[w.position.x * 4096 + w.position.y] then wells[#wells + 1] = {w.position.x, w.position.y} end
  end end
  for rot = 0, 3 do for x = -240, 240, 8 do for y = -240, 240, 8 do
    local F = frame(nil, x, y, rot)
    local sx, sy, sw, sh = F:rect(-6, -10, w + 12, len + 10)
    if E.buildable(sx, sy, sw, sh) and not (taken and taken(sx, sy, sw, sh) > 0) then
      local ax, ay, aw, ah = F:rect(-arm, 6, w + 2 * arm, len)
      if ax > -T.R + 4 and ay > -T.R + 4 and ax + aw < T.R - 4 and ay + ah < T.R - 4 then
        local hx, hy = F:at(w / 2, -40)
        local bad = T.blocked(ax, ay, aw, ah) + T.any_ore(ax, ay, aw, ah) + T.trees(ax, ay, aw, ah)
        local v = ore_cost(spots, hx, hy) + bad * 0.4 + 0.5 * (abs(hx) + abs(hy))
        if P.campus then
          local ex, ey = F:at(w / 2, len)
          -- robots carry every piece from the mall: a near site is worth a lot
          local cx, cy = F:at(w / 2, len / 2)
          local oil = 400
          for _, w in ipairs(wells) do oil = min(oil, abs(w[1] - cx) + abs(w[2] - cy)) end
          v = 0.6 * oil + 0.6 * (abs(cx - near[3]) + abs(cy - near[4])) + 0.6 * ore_cost(spots, hx, hy) + 0.4 * bad + (st.cfg.crowd or 0.2) * taken(ax, ay, aw, ah) + 0.5 * (abs(ex - near[1]) + abs(ey - near[2]))
        end
        -- The spine carries every row. Its fixed lanes cannot skirt a forest later.
        v = v + T.trees(sx, sy, sw, sh)
        list[#list + 1] = {v = v, x = x, y = y, rot = rot}
      end
    end
  end end end
  table.sort(list, function(p, q) if p.v ~= q.v then return p.v < q.v end return p.x * 1000 + p.y * 10 + p.rot < q.x * 1000 + q.y * 10 + q.rot end)
  return list
end

---------------------------------------------------------------- the whole design
local function reset(st)
  st.occ, st.fl, st.ug, st.ugb, st.pumps, st.wells, st.mouth = {}, {}, {}, {}, {}, {}, {}
  for k in pairs(st.start_occ) do st.occ[k] = true end
  for tab, l in pairs(st.start_pipes or {}) do for k, v in pairs(l) do st[tab][k] = v end end
end

-- Supply lines of one raw lane: how many mining strips and smelter columns feed it.
-- The bonus drills will have when their line is built. The second bus comes after mining productivity 2 at the earliest.
local function mining(st) return max(E.force().mining_drill_productivity_bonus, st.later and 0.3 or 0) end
local function supply(st, item, l, idx, pre)
  local per = 0.5 * (1 + mining(st))
  local out = {}
  local function drills(q) return max(4, ceil(q * 1.06 / per)) end
  if item == "steel-plate" then
    -- rows count chunks here: four furnaces, a quarter of a plate a second
    local n = max(1, ceil(l.load / st.cfg.steel_line - 0.1))
    local s = l.load / n
    l.whole = n   -- what is asked of the lane is shared out among so many, even when fewer are drawn
    for q = 1, pre == "" and min(n, st.cfg.steel_lines or n) or n do out[q] = {key = "steel" .. idx .. "." .. q, ore = "iron-ore", n = drills(5 * s), rows = ceil(s / 0.25 - 0.05), pair = true} end
  elseif item == "stone" or item == "coal" or item == "iron-ore" then
    out[1] = {key = item .. idx, ore = item, n = drills(l.load)}
  else
    local ore = item == "iron-plate" and "iron-ore" or item == "copper-plate" and "copper-ore" or "stone"
    -- (a furnace as it will be. The iron belt that also feeds the parts area is laid out for the stone furnaces it starts with: the loop there never stops
    -- drawing, engines ran dry behind it, and without blue science no better furnace came to be.)
    local yield = (item == "stone-brick" or item == "iron-plate" and l.mall and st.cfg.ring ~= false) and 0.3125 or 0.625
    out[1] = {key = item:match("^%a+") .. (item == "stone-brick" and "-brick" or "") .. idx, ore = ore, n = drills(l.load * (item == "stone-brick" and 2 or 1)), rows = 2 * max(1, ceil(l.load / yield / 4 - 0.02))}
  end
  for i, L in ipairs(out) do L.key = pre .. L.key; L.item, L.lane = item, l; L.tap = i == 1 and l.mall and L.rows ~= nil end
  return out
end
-- The router allows the last tile to touch a pipe. Every fluid neighbour there
-- must belong to the crude line, including branches just added in this pass.
local function alone(st, x, y, owned)
  for q = 1, 4 do
    local k = k2(x + R.DX[q], y + R.DY[q])
    if st.fl[k] and not owned[k] then return false end
  end
  return true
end

local function crude_joints(nets, origin)
  local joints, owned = {}, {}
  local function learn(list)
    for _, e in ipairs(list) do
      owned[k2(floor(e.x), floor(e.y))] = true
      if e.n == "pipe" and (not origin or max(abs(e.x - origin.x), abs(e.y - origin.y)) < 45) then
        joints[#joints + 1] = {floor(e.x), floor(e.y)}
      end
    end
  end
  for _, l in ipairs(nets) do learn(l) end
  local function ends(st, w)
    local options = {}
    for _, j in ipairs(joints) do for q = 1, 4 do
      local ax, ay = j[1] + R.DX[q], j[2] + R.DY[q]
      if not st.occ[k2(ax, ay)] and T.clear(ax, ay, 1, 1) and alone(st, ax, ay, owned) then
        options[#options + 1] = {ax, ay, abs(ax - w.x) + abs(ay - w.y)}
      end
    end end
    table.sort(options, function(p, q) if p[3] ~= q[3] then return p[3] < q[3] end return k2(p[1], p[2]) < k2(q[1], q[2]) end)
    return options
  end
  return ends, learn
end

-- Wells `from` .. of a list join the nearest plain pipe of the field, until together they give `want` a second.
local function join_wells(st, o, wells, from, nets, want, leave, block)
  local ends_for, learn = crude_joints(nets, wells[1])
  local yield = 0
  for i = from, #wells do
    if yield >= want or #wells - i < (leave or 0) then break end
    local w = wells[i]
    local jk = {n = "pumpjack", x = w.x, y = w.y}
    if E.free(st, {jk}) then
      local ends = ends_for(st, w)
      local finish = E.provisional(st, {jk})
      local mark = #st.journal
      for t = 1, min(3, #ends) do
        local ps, tg = R.pipe(st, jack_starts(w), ends[t][1], ends[t][2], true)
        -- (a net that grows past its limit stops altogether)
        local wide = false
        if ps then
          local all = {ps, block or {}}
          for _, l in ipairs(nets) do all[#all + 1] = l end
          for _, j in ipairs(o.jacks) do all[#all + 1] = j.pipes end
          wide = Pipes.span{Pipes.net(all, ps[1].x, ps[1].y)} > Pipes.LIMIT - 5
          if wide then E.rollback(st, mark) end  -- release buried spans before trying the next joint
        end
        if ps and not wide then
          jk.d = R.DIR[tg]; E.claim(st, ps); learn(ps)
          o.jacks[#o.jacks + 1] = {jack = jk, pipes = ps, yield = w.a / 3e5 * 10}
          st.wells[w.x * 4096 + w.y] = true
          yield = yield + w.a / 3e5 * 10
          break
        end
      end
      finish(jk.d ~= nil)
    end
  end
  return yield
end

local prof, prof_name
local function lap(name) if prof then prof.stop(); log({"", "LAP ", prof_name, " ", prof}) end; prof_name = name; prof = name and helpers.create_profiler() or nil end
D.lap = lap
-- Crude for a block: the pipe goes from the best well of a field to tile (gx, gy), further wells join it. `leave`: wells of the field to keep for a
-- block that is still to come.
local function crude(st, o, gx, gy, want, leave)
  local used, shut = st.wells, {}
  local wells, jack, pipes, tag
  -- a field that later buildings have closed in is passed over
  for _ = 1, 4 do
    local skip = {}
    for k in pairs(used) do skip[k] = true end
    for k in pairs(shut) do skip[k] = true end
    wells = find_wells(st, gx, gy, skip)
    if #wells == 0 then
      if next(shut) then local n = 0; for _ in pairs(shut) do n = n + 1 end; E.log{event = "no_crude", why = R.why, goal = {gx, gy}, wells = n, jack = jack and {jack.x, jack.y}} end
      return next(shut) and "crude route " .. tostring(R.why) or "no oil"
    end
    jack = {n = "pumpjack", x = wells[1].x, y = wells[1].y}
    if E.free(st, {jack}) then
      local starts = jack_starts(wells[1])
      pipes, tag = R.pipe(st, starts, gx, gy, true)
      if not pipes and R.why == "budget" and R.PATIENCE < 6 then
        local op, oh = R.PATIENCE, R.HASTE
        R.PATIENCE, R.HASTE = 6, 1.6
        pipes, tag = R.pipe(st, starts, gx, gy, true)
        R.PATIENCE, R.HASTE = op, oh
      end
      if pipes then break end
    end
    for _, w in ipairs(wells) do shut[w.x * 4096 + w.y] = true end
  end
  if not pipes then
    E.log{event = "no_crude", why = R.why, goal = {gx, gy}, wells = wells and wells[1] and {wells[1].x, wells[1].y} or nil, tried = shut and (function() local n = 0; for _ in pairs(shut) do n = n + 1 end return n end)()}
    return "crude route " .. tostring(R.why)
  end
  E.claim(st, {jack}); used[wells[1].x * 4096 + wells[1].y] = true
  E.claim(st, pipes)
  jack.d = R.DIR[tag]
  o.crude, o.jacks = pipes, {{jack = jack, pipes = {}, yield = wells[1].a / 3e5 * 10}}
  join_wells(st, o, wells, 2, {pipes}, want - wells[1].a / 3e5 * 10, leave)
  if not relay(st, pipes, o.o.pipes) then return "crude too far" end
end
-- Wells give less the longer they are pumped, down to a fifth of what a plain one starts with. First come the wells left over beside the ones in use;
-- `far` lays a pipe to another field.
-- What hangs on the crude pipes of a block besides its wells: its refineries, and the workshop that was joined to them later. One well more once took such a
-- net past its limit, as nobody had counted the workshop, and plastic, red circuits and all research stopped for good.
local function hung(o)
  local l = {}
  for _, e in ipairs(o.o and o.o.pipes or {}) do l[#l + 1] = e end
  for _, e in ipairs(o.extra or {}) do l[#l + 1] = e end
  return l
end
D.hung = hung
function D.more_oil(st, o, want, far)
  T.survey(E.surface())
  local nets, n0 = {o.crude}, #o.jacks
  for _, j in ipairs(o.jacks) do nets[#nets + 1] = j.pipes end
  local near = {}
  for _, w in pairs(E.surface().find_entities_filtered{name = "crude-oil"}) do
    local x, y = w.position.x, w.position.y
    if not st.wells[x * 4096 + y] then
      local d = huge
      for _, j in ipairs(o.jacks) do d = min(d, max(abs(j.jack.x - x), abs(j.jack.y - y))) end
      if d < 40 then near[#near + 1] = {x = x, y = y, a = w.amount} end
    end
  end
  table.sort(near, function(p, q) if p.a ~= q.a then return p.a > q.a end return p.x < q.x end)
  if #near > 0 and join_wells(st, o, near, 1, nets, want, nil, hung(o)) > 0 then return #o.jacks - n0 end
  if not far then return nil, "field" end
  local ends_for = crude_joints(nets)
  local skip, why = {}, "no oil"
  for k in pairs(st.wells) do skip[k] = true end
  for _ = 1, 4 do
    local wells = find_wells(st, o.jacks[1].jack.x, o.jacks[1].jack.y, skip)
    if #wells == 0 then break end
    for _, w in ipairs(wells) do skip[w.x * 4096 + w.y] = true end
    local w = wells[1]
    local jack = {n = "pumpjack", x = w.x, y = w.y}
    st.journal = {}
    if E.free(st, {jack}) then
      local ends = ends_for(st, w)
      E.claim(st, {jack})
      why = "no way"
      for t = 1, min(9, #ends), 4 do
        local ps, tag = R.pipe(st, jack_starts(w), ends[t][1], ends[t][2], true)
        if ps then
          E.claim(st, ps)
          local all = {}
          for _, l in ipairs(nets) do for _, e in ipairs(l) do all[#all + 1] = e end end
          -- (the pipes of the block itself count too: without them a new field once took the net to 328 tiles, and every refinery on it fell dry)
          for _, e in ipairs(hung(o)) do all[#all + 1] = e end
          if relay(st, ps, all, true) then
            st.journal = nil
            jack.d = R.DIR[tag]
            st.wells[w.x * 4096 + w.y] = true
            o.jacks[#o.jacks + 1] = {jack = jack, pipes = ps, yield = w.a / 3e5 * 10}
            join_wells(st, o, wells, 2, {ps}, want - w.a / 3e5 * 10)
            return #o.jacks - n0
          end
          why = "too far"
          break
        end
      end
    end
    E.rollback(st, 0); st.journal = nil
  end
  if why == "no oil" then st.wide = st.wide or st.cfg.wide end   -- the next look goes further
  return nil, why
end
-- Water to local tile `goal`, kept clear of the crude inlet at `inlet`: pipes that merely stand side by side would join.
local function wash(st, F, goal, inlet, what)
  local shut = {}
  if inlet then for a = 1, 4 do for bb = -1, 1 do
    local k = k2(F:tile(inlet[1] - 1 + a, inlet[2] + bb))
    if not st.occ[k] then st.occ[k] = "crude"; shut[#shut + 1] = k end
  end end end
  local x, y = F:tile(goal[1], goal[2])
  st.occ[k2(x, y)] = nil
  local e = water(st, what, x, y)
  for _, k in ipairs(shut) do st.occ[k] = nil end
  return e
end
-- One producer, several rows: the first pipe runs from the producer to the nearest row, each further row joins the net.
-- Colonies order two things that take a fluid: refined concrete and barrels of lubricant. One machine each, beside a plain piece of a pipe that is
-- there anyway; robots bring what goes in and fetch what comes out.
-- (`bar` is the first slot that is closed. A chemical plant takes its one fluid at the first tile of its side, an assembler at the middle one.)
local function sip(st, pipes, recipe, ask, bar, machine)
  -- arms on both sides, or both on the far side where it is narrow
  for _, long in ipairs{false, true} do for _, p in ipairs(pipes or {}) do if p.n == "pipe" then for rot = 0, 3 do
    local ox, oy = frame(nil, 0, 0, rot):tile(machine and 0 or 1, -1)
    local G = frame(nil, floor(p.x) - ox, floor(p.y) - oy, rot)
    local x, y, w, h = G:rect(long and 0 or -2, 0, long and 3 or 7, long and 5 or 4)
    if T.clear(x, y, w, h) and E.rect_free(st, x, y, w, h) then
      local e = {G:ent(machine or "assembling-machine-2", 0, 0, 0, 3, 3, {recipe = recipe})}
      if long then
        e[2], e[3], e[4], e[5] = G:ent("inserter", 0, 3, 8), G:ent("requester-chest", 0, 4, nil, 1, 1, {ask = ask}), G:ent("inserter", 2, 3, 0), G:ent("passive-provider-chest", 2, 4, nil, 1, 1, {bar = bar})
      else
        e[2], e[3], e[4], e[5] = G:ent("inserter", -1, 1, 12), G:ent("requester-chest", -2, 1, nil, 1, 1, {ask = ask}), G:ent("inserter", 3, 1, 12), G:ent("passive-provider-chest", 4, 1, nil, 1, 1, {bar = bar})
      end
      e[6] = G:ent("medium-electric-pole", 1, 3)
      E.claim(st, e)
      return e
    end
  end end end end
end
local function net(st, F, start, rows)
  local sx, sy = F:tile(start[1], start[2])
  st.occ[k2(sx, sy)] = nil
  local out, joints = {}, {}
  local goals = {}
  for _, p in ipairs(rows) do local gx, gy = p.F:tile(B.row_len(p.cells), 1); goals[#goals + 1] = {gx, gy, p = p} end
  table.sort(goals, function(p, q) local a, c = abs(p[1] - sx) + abs(p[2] - sy), abs(q[1] - sx) + abs(q[2] - sy); if a ~= c then return a < c end return k2(p[1], p[2]) < k2(q[1], q[2]) end)
  for i, g in ipairs(goals) do
    local ps
    if i == 1 then
      ps = R.pipe(st, {{sx, sy, floor(F:dir(start[3]) / 4) + 1}}, g[1], g[2])
    else
      local ends = {}
      for _, j in ipairs(joints) do for q = 1, 4 do
        local ax, ay = j[1] + R.DX[q], j[2] + R.DY[q]
        if not st.occ[k2(ax, ay)] and T.clear(ax, ay, 1, 1) then ends[#ends + 1] = {ax, ay, abs(ax - g[1]) + abs(ay - g[2])} end
      end end
      table.sort(ends, function(p, q) if p[3] ~= q[3] then return p[3] < q[3] end return k2(p[1], p[2]) < k2(q[1], q[2]) end)
      local h = floor(g.p.F:dir(4) / 4) + 1
      for t = 1, min(6, #ends) do ps = ps or R.pipe(st, {{g[1], g[2], h}}, ends[t][1], ends[t][2]) end
    end
    if not ps then return nil end
    E.claim(st, ps)
    for _, e in ipairs(ps) do out[#out + 1] = e; if e.n == "pipe" then joints[#joints + 1] = {floor(e.x), floor(e.y)} end end
  end
  return out
end

-- Ways out: a few tiles in front of every port stay closed until that port is joined, so no other run can wall it in.
local function shut_way(st, ways, name, F, a, b, da, db)
  local w = {}
  for q = 0, 5 do
    local k = k2(F:tile(a + q * da, b + q * db))
    if not st.occ[k] then st.occ[k] = "way " .. name; w[#w + 1] = k end
  end
  ways[name] = w
end
local function open_way(st, ways, name)
  for _, k in ipairs(ways[name] or {}) do if st.occ[k] == "way " .. name then st.occ[k] = nil end end
end

-- Water and crude to a block. Water goes first; when the crude then finds no way (a pipe may not pass beside one that carries something else, so the first one
-- may have closed its only door), both are taken up and laid the other way round.
local function inlets(st, o, name, gx, gy, want, leave)
  local mark = name and D.mark(st)
  local function wet() o.water = wash(st, o.F, o.o.water_goal, o.o.crude_goal, name); return o.water end
  if not name then return crude(st, o, gx, gy, want, leave) end
  local why = not wet() and name .. " water" or crude(st, o, gx, gy, want, leave)
  if not why then return end
  D.restore(st, mark)
  o.water, o.crude, o.jacks = nil, nil, nil
  why = crude(st, o, gx, gy, want, leave)
  return why or not wet() and name .. " water" or nil
end
local function steam_routes(st, block, sites, modules)
  local s, best, winner = block.strip
  -- Trial claims include underground spans. Pump spacing and the strip gate
  -- live outside the grid journal, so restore them separately.
  local outer, tag, shut, pumps = st.journal, st.tag, s.shut, #st.pumps
  st.journal = outer or {}
  local mark = #st.journal
  local function draw(F, probe)
    st.tag = "block"
    E.claim_rect(st, F:rect(-2, B.STEAM_TOP, 7 * modules + 2, B.STEAM_H))
    unshut(st, s)
    local gx, gy = F:tile(-2, 0)
    st.occ[k2(gx, gy)] = nil
    local ways = {}
    shut_way(st, ways, "steam water", F, -3, -2, -1, 0)
    local belt = run_belt(st, "steam coal", s.exit[1], s.exit[2], s.dir, gx, gy, heading_a(F.rot), probe)
    open_way(st, ways, "steam water")
    if not belt then return end
    E.claim(st, B.steam_head(F))
    -- Reserve future steam connections before searching for water.
    for m = 0, modules - 1 do E.claim(st, B.steam_module(F, m)) end
    E.set(st, "occ", k2(F:tile(7 * modules, 0)), "stop")
    local wx, wy = F:tile(-2, -2)
    st.occ[k2(wx, wy)] = nil
    return belt, water(st, "steam", wx, wy, probe)
  end
  for _, F in ipairs(sites) do
    local belt, pipe = draw(F, true)
    if pipe then
      local cost = travel(belt) + travel(pipe) + #pipe + T.trees(F:rect(-2, B.STEAM_TOP, 7 * modules + 2, B.STEAM_H))
      if not best or cost < best then best, winner = cost, F end
    end
    E.rollback(st, mark)
    st.pumps[pumps + 1], st.tag, s.shut = nil, tag, shut
  end
  if winner then
    block.run, block.water = draw(winner)
    block.F, block.modules = winner, modules
  end
  st.journal = outer
end

local function attempt(st, site, P)
  lap("rows")
  st.why_not = nil
  if not P.campus then reset(st) end
  local dem = demand(st, P)
  local ROWS = P.rows
  local d = {rows = {}, oils = {}, taps = {}, lines = {}, demand = dem, pre = P.pre}
  local b = {F = frame(nil, site.x, site.y, site.rot), rot = site.rot, k = P.lanes, w = 3 * P.lanes, len = site.len or P.spine, lanes = {}, pre = P.pre}
  b.axis = (site.rot % 2 == 0) and "x" or "y"
  b.axis_off = (site.rot % 2 == 0) and 0 or 1
  R.norm_ug(st.ugb)
  b.head = heading(site.rot)
  local kx, ky, kw, kh = b.F:rect(-8, -24, b.w + 16, 30)
  b.keepout = {kx, ky, kw, kh}
  d.bus = b
  local hx, hy = b.F:tile(floor(b.w / 2), -8)
  if not P.campus then st.head = {x = hx, y = hy}
  else
    -- its mines are looked for round this bus, not round the first one
    local mx, my = b.F:tile(floor(b.w / 2), 0)
    st.hub = {x = mx, y = my}
  end

  local raw = {}
  for _, item in ipairs(RAW) do for i, l in ipairs(dem.lanes[item] or {}) do raw[#raw + 1] = {item = item, l = l, i = i} end end
  if #raw > b.k then return nil, "raw lanes " .. #raw end
  for i, q in ipairs(raw) do
    local i2 = site.mirror and #raw - i or i - 1
    q.l.k, q.l.v0 = i2 + floor((b.k - #raw) / 2), 0
    b.lanes[q.l.k] = {q.l}
    if q.l.mall and (q.item == "stone" or q.item == "coal") then d.taps[q.item] = add_tap(st, b, q.l, q.item == "coal" and 12 or 6) end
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
  local sides = {}
  for i, r in ipairs(ROWS) do
    local side, paired, previous
    for index, row in ipairs(dem.rows[i]) do
      if row.side > 1 and side and row.out then row.want = (row.side % 2 == 1) and side or -side end
      if r.key == "oil" and #dem.rows[i] > 1 then row.want = row.side % 2 == 1 and -1 or 1 end
      if r.with then row.want = sides[r.with] end
      local p
      if r.key == "acid" then p = place_acid(st, b, row); d.acid = p
      elseif r.key == "silo" then p = place_silo(st, b, row); d.silo = p
      elseif r.key == "fuel" then p = place_fuel(st, b, row); d.fuel = p; row.out.fuel = p
      elseif r.key == "oil" then
        p = place_oil(st, b, row)
        d.oils[#d.oils + 1] = p
        if p then
          row.out.oils = row.out.oils or {}; table.insert(row.out.oils, p)
          if row.sulfur then row.sulfur.oils = {p} end
        end
      else
        local peer = dem.rows[i][index + 1]
        if paired then p, paired = paired, nil
        elseif shareable(st.cfg, r, row, peer) then p, paired = place_row(st, b, r, row, peer, previous) end
        if not p then p = place_row(st, b, r, row) end
        if p then mouths(st, p) end
        if paired then mouths(st, paired) end
        previous = p
        d.rows[#d.rows + 1] = p
        if p and row.out then row.out.rows = row.out.rows or {}; table.insert(row.out.rows, p) end
      end
      if not p then return nil, "row " .. r.key .. " deep " .. (b.deep or 0) .. " " .. trail end
      if row.side == 1 then side = p.sd; sides[r.key] = p.sd end
      trail = trail .. r.key .. "@" .. p.v0 .. (p.sd == 1 and "R" or "L") .. (p.cells or "") .. (p.spec and p.spec.outer and "+shared " or " ")
      served(row)
      local l = row.out
      for _, l in pairs{row.sulfur} do if l.mall and not d.taps[l.item] then d.taps[l.item] = add_tap(st, b, l, st.cfg.tap_slots) end end
      -- a shared lane carries both parts only below its second producer
      if l and l.mall and (not l.part or r.flank) then for _, m in ipairs(l.malls) do
        if not d.taps[m] then d.taps[m] = add_tap(st, b, l, st.cfg.tap_hold[m] or st.cfg.tap_slots, l.part and m or nil) end
      end end
    end
  end
  d.trail = trail
  local ways = {}
  if P.campus then
    for _, p in ipairs(d.rows) do
      if p.spec.fluid then shut_way(st, ways, p.key, p.F, B.row_len(p.cells), 1, 1, 0) end
      if p.spec.export then shut_way(st, ways, p.key, p.F, B.row_len(p.cells), 7, 1, 0) end
    end
    local a, f = d.acid, d.fuel
    if a then
      shut_way(st, ways, "acid water", a.F, a.o.water_goal[1] + 1, a.o.water_goal[2], 1, 0)
      shut_way(st, ways, "acid", a.F, a.o.acid_start[1] + 1, a.o.acid_start[2], 1, 0)
    end
    if f then
    -- lubricant leaves along the belt line, beyond the belt's end
    for p = 21, B.FUEL_W - 1 do st.occ[k2(f.F:tile(p, 21))] = nil end
    shut_way(st, ways, "lube", f.F, 25, 21, 1, 0)
    for q = 21, B.FUEL_W - 1 do local k = k2(f.F:tile(q, 21)); if not st.occ[k] then st.occ[k] = "way lube"; table.insert(ways.lube, k) end end
    for n, g in pairs{["fuel water"] = f.o.water_goal, ["fuel crude"] = f.o.crude_goal, light = f.o.light_start} do shut_way(st, ways, n, f.F, g[1] + 1, g[2], 1, 0) end
    end
    for i, o in ipairs(d.oils) do
      shut_way(st, ways, "oil crude" .. i, o.F, o.o.crude_goal[1] + 1, o.o.crude_goal[2], 1, 0)
      if o.row.sulfur then shut_way(st, ways, "sulfur water" .. i, o.F, o.o.water_goal[1] + 1, o.o.water_goal[2], 1, 0) end
    end
  end
  -- surplus solid fuel leaves the far end of the bus for a steam block, so the refineries never stop on a full belt
  local burn = not P.block and dem.lanes["solid-fuel"] and dem.lanes["solid-fuel"][1]
  if burn then burn.last = max(burn.last or 0, (b.deep or 0) + 1) end

  -- lanes exist only as columns so far: put them on the grid, or later runs would cut straight through them
  for k = 0, b.k - 1 do for _, l in ipairs(b.lanes[k] or {}) do
    for v = l.v0, (l.last or l.v0) + 1 do local x, y = b.F:tile(3 * k + 1, v); st.occ[k2(x, y)] = "lane" end
  end end
  lap("mall")
  if not P.campus then
  -- the mall's ground: three strips of machine pairs and a roboport, kept clear with a border until the runs are drawn
  do
    local at = st.cfg.mall_at
    local ring = st.cfg.start == "scratch" and st.cfg.scratch.ring
    local M = ring and B.RING or B.OLD_MALL
    local cx, cy = st.base_port.x + (st.head.x - st.base_port.x) * at, st.base_port.y + (st.head.y - st.base_port.y) * at
    local best
    for x = floor(cx) - 60, floor(cx) + 60, 2 do for y = floor(cy) - 60, floor(cy) + 60, 2 do
      local v = abs(x + floor(M.w / 2) - cx) + abs(y + floor(M.h / 2) - cy) + T.trees(x, y, M.w, M.h)
      if (not best or v < best.v) and E.buildable(x, y, M.w, M.h) and E.rect_free(st, x - 2, y - 2, M.w + 4, M.h + 4) then best = {v = v, x = x, y = y} end
    end end
    if not best then return nil, "mall site" end
    st.tag = "mall"
    E.claim_rect(st, best.x - 2, best.y - 2, M.w + 4, M.h + 4)
    d.mall = {x = best.x, y = best.y, w = M.w, h = M.h, port = M.port, pole = M.pole, mast = M.mast, docks = M.docks, ring = ring or nil}
  end
  end

  lap("strips")
  -- strips first, so that every line knows where its ore comes from
  local plan = {}
  for _, q in ipairs(raw) do
    local list = supply(st, q.item, q.l, q.i, P.pre)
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
        L.merge = {b.F:ent("splitter", min(u, u + out), at, 8, 2, 1)}
        for y = at + 1, at + 3 do if y <= -1 then L.merge[#L.merge + 1] = b.F:ent("transport-belt", u, y, 8) end end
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
  local FIRST = {["iron-plate"] = 1, ["copper-plate"] = 2, ["steel-plate"] = 3, ["stone-brick"] = 4, coal = 5, stone = 6, ["iron-ore"] = 7}
  -- then the hungriest lines, while long columns of ore are still free
  local function order(L) return FIRST[L.item] + (L.lane.mall and 0 or 10) + (L.key:find("%.[2-9]") and 20 or 0) - ((st.cfg.by_need and not L.lane.mall and not L.key:find("%.[2-9]")) and min(L.n, 30) * 0.3 or 0) end
  table.sort(plan, function(p, q) if order(p) ~= order(q) then return order(p) < order(q) end return p.key < q.key end)
  for _, L in ipairs(plan) do
    L.strip = find_strip(st, L.ore, L.n, hx, hy, (not L.lane.mall or L.key:find("%.[2-9]")) and "late " .. L.ore or nil)
    if not L.strip then
      if not L.merge then return nil, "strip " .. L.key end
      L.dead = true; d.dropped = (d.dropped or "") .. L.key .. " "
    end
    d.short = (d.short or 0) + max(0, L.n - (L.strip and L.strip.count or 0))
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
  local per = 0.5 * (1 + mining(st))
  for q = 1, P.campus and 0 or st.cfg.steam_blocks do
    local s = find_strip(st, "coal", ceil(4 * st.cfg.steam_modules * 0.45 / per), hx, hy)
    if s then d.steam[q] = {strip = s} end
  end
  lap("oil")
  -- pipes between the areas, then crude and process water
  if d.acid or d.fuel then
    local by = {}
    for _, p in ipairs(d.rows) do if p.spec.fluid == "water" then
      open_way(st, ways, p.key)
      p.water = wash(st, p.F, {B.row_len(p.cells), 1}, nil, p.key)
      if not p.water then return nil, "water " .. p.key end
    elseif p.spec.fluid then by[p.spec.fluid] = by[p.spec.fluid] or {}; table.insert(by[p.spec.fluid], p) end end
    d.nets = {}
    for _, n in ipairs{{"sulfuric-acid", d.acid, "acid_start", "acid"}, {"lubricant", d.fuel, "lube_start", "lube"}, {"light-oil", d.fuel, "light_start", "light"}} do
      open_way(st, ways, n[4])
      if by[n[1]] then
        for _, p in ipairs(by[n[1]]) do open_way(st, ways, p.key) end
        d.nets[n[1]] = net(st, n[2].F, n[2].o[n[3]], by[n[1]])
        if not d.nets[n[1]] then return nil, "net " .. n[1] .. " " .. tostring(R.why) end
      end
    end
    if d.acid then
      open_way(st, ways, "acid water")
      d.acid.water = wash(st, d.acid.F, d.acid.o.water_goal, nil, "acid")
      if not d.acid.water then return nil, "acid water" end
    end
  end
  for i, o in ipairs(d.oils) do
    open_way(st, ways, "oil crude" .. i); open_way(st, ways, "sulfur water" .. i)
    E.claim(st, o.o.pipes)
    local gx, gy = o.F:tile(o.o.crude_goal[1], o.o.crude_goal[2])
    st.occ[k2(gx, gy)] = nil
    local ex, ey = o.F:tile(o.o.crude_goal[1] + 1, 0); st.occ[k2(ex, ey)] = nil
    for _, l in ipairs(o.o.refineries) do E.claim(st, l) end
    for _, l in ipairs(o.o.plastic) do E.claim(st, l) end
    local why = inlets(st, o, o.row.sulfur and "sulfur", gx, gy, o.row.nr * 20 * 1.1, d.fuel and 3)
    if why then return nil, why end
  end
  if d.fuel then
    local o = d.fuel
    open_way(st, ways, "fuel water"); open_way(st, ways, "fuel crude")
    local gx, gy = o.F:tile(o.o.crude_goal[1], o.o.crude_goal[2])
    st.occ[k2(gx, gy)] = nil
    local why = inlets(st, o, "fuel", gx, gy, 2 * 20 * 1.1)
    if why then return nil, why end
  end
  lap("steam")
  -- steam between coal and water
  local M = st.cfg.steam_modules
  for q, s0 in ipairs(d.steam) do
    local s = s0.strip
    d.shore = shore(st, floor((s.exit[1] + hx) / 2), floor((s.exit[2] + hy) / 2))
    if not d.shore then return nil, "no water" end
    local sites = {}
    find_block(st, 7 * M + 2, B.STEAM_H, -2, B.STEAM_TOP, floor((s.exit[1] + d.shore.x) / 2), floor((s.exit[2] + d.shore.y) / 2), 130, function(F)
      -- Both feeds must approach from outside the head of the engine bank.
      local ix, iy = F:tile(-3, 0)
      local wx, wy = F:tile(-3, -2)
      local w = d.shore
      return abs(ix - s.exit[1]) + abs(iy - s.exit[2]) + 1.5 * (abs(wx - w.x) + abs(wy - w.y))
    end, b.keepout, 1, sites)
    steam_routes(st, s0, sites, M)
    if not s0.water then if q == 1 then return nil, "steam block" end; s0.bad = true; d.dropped = (d.dropped or "") .. "steam" .. q .. " " end
  end
  for q = #d.steam, 1, -1 do if d.steam[q].bad then table.remove(d.steam, q) end end
  if #d.steam == 0 and not P.campus then return nil, "steam" end
  -- the packs of this bus go to the labs of the first one, side by side into the far end of the lab row
  if P.campus and not P.block then
    lap("packs")
    local lab, n = st.D.lab, 0
    local len, h = B.row_len(lab.cells), floor(lab.F:dir(12) / 4) + 1
    local function tile(k, q) return lab.F:tile(len + B.FEED + q, 2 + k) end
    for k = 1, 3 do for q = 0, 2 do st.occ[k2(tile(k, q))] = "lab gate" end end
    -- The labs stand in two rows. Every belt of packs forks shortly before the first one, and the other arm goes to the second.
    local other = st.D.labs[2]
    local function gate2(k, q) return other.F:tile(B.row_len(other.cells) + B.FEED + q, 2 + k) end
    if other then for k = 1, 3 do for q = 0, 2 do st.occ[k2(gate2(k, q))] = "lab gate" end end end
    local function fork(x, name)
      if not other then return end
      for q = 0, 2 do st.occ[k2(gate2(x.k, q))] = nil end
      local gx, gy = gate2(x.k, 0)
      local at, tries = {}, 0
      for _, e in ipairs(x.run) do at[k2(floor(e.x), floor(e.y))] = e end
      local function same(e, x1, y1) local o = at[k2(x1, y1)]; return o and o.n == "transport-belt" and o.d == e.d end
      -- (a run lists its pieces from the goal back; what joins it later joins further back)
      for i, e in ipairs(x.run) do
        if e.n == "transport-belt" and tries < 16 and i > (x.tried or -9) + 3 then
          local q, tx, ty = e.d / 4 + 1, floor(e.x), floor(e.y)
          local dx, dy = R.DX[q], R.DY[q]
          if same(e, tx - dx, ty - dy) and same(e, tx + dx, ty + dy) then for side = -1, 1, 2 do
            local sx, sy = tx + side * dy, ty - side * dx
            if not x.arm and T.clear(sx, sy, 1, 1) and T.clear(sx + dx, sy + dy, 1, 1) and not st.occ[k2(sx, sy)] and not st.occ[k2(sx + dx, sy + dy)] and not st.occ[k2(sx - dx, sy - dy)] then
              tries, x.tried = tries + 1, i
              st.occ[k2(sx, sy)] = "fork"
              x.arm = run_belt(st, name .. " fork", sx + dx, sy + dy, q, gx, gy, floor(other.F:dir(12) / 4) + 1)
              if x.arm then x.cut = i; x.run[i] = {n = "splitter", x = (tx + sx) / 2 + 0.5, y = (ty + sy) / 2 + 0.5, d = e.d}
              else st.occ[k2(sx, sy)] = nil end
            end
          end end
        end
      end
      if not x.arm and x.k == 3 then
        local was = {}
        for a = 2, 7 do for b = 6, 8 do local k = k2(lab.F:tile(len + a, b)); was[k] = st.occ[k]; st.occ[k] = nil end end
        local k = k2(lab.F:tile(len + 6, 6)); st.occ[k] = "fork"
        local sx, sy = lab.F:tile(len + 5, 6)
        x.arm = run_belt(st, name .. " fork", sx, sy, h, gx, gy, floor(other.F:dir(12) / 4) + 1)
        if x.arm then x.at_labs = true else for q, v in pairs(was) do st.occ[q] = v end end
      end
    end
    d.exports = {}
    for _, p in ipairs(d.rows) do if p.spec.export then
      n = n + 1
      for q = 0, 2 do st.occ[k2(tile(n, q))] = nil end
      open_way(st, ways, p.key)
      local sx, sy = p.F:tile(B.row_len(p.cells) - 1, 7)
      st.occ[k2(sx, sy)] = nil
      local gx, gy = tile(n, 0)
      local run = run_belt(st, p.key .. " to labs", sx, sy, floor(p.F:dir(4) / 4) + 1, gx, gy, h)
      if not run then return nil, "packs " .. p.key end
      d.exports[n] = {run = run, item = p.spec.product, k = n, F = p.F}
    end end
    if d.silo then
      -- packs from orbit: the landing pad stands near the first labs
      for q = 0, 2 do st.occ[k2(tile(3, q))] = nil end
      local gx, gy = tile(3, 0)
      local F = find_block(st, B.PAD_W, B.PAD_H, 0, 0, gx, gy, 60, function(F)
        -- the pad only builds with its middle on even coordinates
        local x, y = F:at(4, 4)
        if x % 2 ~= 0 or y % 2 ~= 0 then return huge end
        x, y = F:tile(10, 3); return abs(x - gx) + abs(y - gy)
      end, b.keepout, 2)
      local px, py = 1, 1
      if F then px, py = F:at(4, 4) end
      if not F or px % 2 ~= 0 or py % 2 ~= 0 then return nil, "landing pad" end
      E.claim(st, B.pad(F)); E.claim(st, B.pad_outer(F, true))
      local sx, sy = F:tile(9, 6)
      local doors
      local function white()
        local x, y = F:tile(10, 3)
        st.occ[k2(x, y)] = nil
        local run = run_belt(st, "space packs", x, y, floor(F:dir(4) / 4) + 1, gx, gy, h)
        d.pad = run and {F = F, run = run, k = 3} or nil
        return run
      end
      local function forks() for _, x in pairs(d.exports) do fork(x, x.item) end end
      local function wet()
        d.wet = {oil = sip(st, d.nets and d.nets.lubricant, "lubricant-barrel", {barrel = 4}, 3)}
        for _, p in ipairs(d.rows) do if p.water and not d.wet.stone then d.wet.stone = sip(st, p.water, "refined-concrete", {concrete = 60, ["steel-plate"] = 4, ["iron-stick"] = 32}, 3) end end
        if d.acid and not d.wet.stone then d.wet.stone = sip(st, d.acid.water, "refined-concrete", {concrete = 60, ["steel-plate"] = 4, ["iron-stick"] = 32}, 3) end
      end
      -- A third kind of pack from there. The packs of this bus keep to one lane of their belts: arms beside a row lay everything on the far side. So the
      -- third kind joins one of those belts from the side of the free lane. Without a way in it stays on the pad.
      local function third()
        st.occ[k2(sx, sy)] = nil; st.occ[k2(F:tile(10, 6))] = nil
        doors = {}
        for _, x in pairs(d.exports) do
          local at = {}
          for _, e in ipairs(x.run) do at[k2(floor(e.x), floor(e.y))] = e end
          -- which side of its way the row's far lane lies on: 1 right, -1 left
          local ox, oy = x.F:at(0, 0); local hx, hy = x.F:at(1, 0); local vx, vy = x.F:at(0, 1)
          local side = -(hy - oy) * (vx - ox) + (hx - ox) * (vy - oy) > 0 and 1 or -1
          for i, e in ipairs(x.run) do
            local q, tx, ty = e.d / 4 + 1, floor(e.x), floor(e.y)
            local back = at[k2(tx - R.DX[q], ty - R.DY[q])]
            local lx, ly = tx + side * R.DY[q], ty - side * R.DX[q]
            if i > (x.cut or 0) + 1 and e.n == "transport-belt" and back and back.n == e.n and back.d == e.d and not st.occ[k2(lx, ly)] and T.clear(lx, ly, 1, 1) then doors[#doors + 1] = {lx, ly, side > 0 and q % 4 + 1 or (q - 2) % 4 + 1, abs(lx - sx) + abs(ly - sy), x, i} end
          end
        end
        table.sort(doors, function(a, c) if a[4] ~= c[4] then return a[4] < c[4] end return k2(a[1], a[2]) < k2(c[1], c[2]) end)
        for i = 1, min(#doors, 40), 5 do
          local run = run_belt(st, "third pack", sx, sy, floor(F:dir(4) / 4) + 1, doors[i][1], doors[i][2], doors[i][3])
          if run then return {run = run, x = doors[i][5], i = doors[i][6]} end
        end
      end
      -- White packs go first. On two maps of five their belt and its branch walled in the way out of the third kind, and with that one first a branch to the second row
      -- of labs found none. So the order changes until everything has its way; if it never does, the order that joins most of it is kept, the usual one before others.
      local was, runs = {occ = {}, ug = {}, ugb = {}, fl = {}}, {}
      for tab, copy in pairs(was) do for q, v in pairs(st[tab]) do copy[q] = v end end
      for i, x in pairs(d.exports) do runs[i] = {}; for n, e in ipairs(x.run) do runs[i][n] = e end end
      local function undo()
        for tab, copy in pairs(was) do
          for q in pairs(st[tab]) do if copy[q] == nil then st[tab][q] = nil end end
          for q, v in pairs(copy) do st[tab][q] = v end
        end
        for i, x in pairs(d.exports) do x.arm, x.cut, x.tried, x.at_labs = nil, nil, nil, nil; x.run = {}; for n, e in ipairs(runs[i]) do x.run[n] = e end end
        d.pad = nil
      end
      local ORDERS = {"wfpt", "ftwp", "wtfp", "fwtp", "twfp", "wptf", "tfwp"}   -- white, forks of the others, its own fork (p), third
      local function lay(order)
        local way
        for step in order:gmatch(".") do
          if step == "w" then if not white() then return -1 end
          elseif step == "f" then forks()
          elseif step == "p" then fork(d.pad, "space packs")
          else way = third() end
        end
        wet()
        -- (the third kind has to join before the branch to the other labs)
        if way and not (way.x.cut and way.i <= way.x.cut + 1) then d.pad.third = way.run end
        local n = (d.pad.third and 1 or 0) + (d.wet.oil and 1 or 0) + (d.wet.stone and 1 or 0) + (d.pad.arm and 1 or 0)
        for _, x in pairs(d.exports) do n = n + (x.arm and 1 or 0) end
        return n
      end
      local all = 3 + (other and 1 + #d.exports or 0)
      local best, pick, last = -1, nil, nil
      for q, order in ipairs(ORDERS) do
        if q > 1 then undo() end
        local n = lay(order)
        last = order
        if n > best then best, pick = n, order end
        if n == all then break end
      end
      if pick and pick ~= last then undo(); lay(pick) end
      local good = best >= 0
      if not good then return nil, "packs from orbit" end
      E.log{event = "extras", order = pick, forks = {d.exports[1] and d.exports[1].arm and true or false, d.exports[2] and d.exports[2].arm and true or false, d.pad.arm and true or false}, third = d.pad.third and #d.pad.third or false, oil = d.wet.oil and true or false, stone = d.wet.stone and true or false, doors = #doors, map = not d.pad.third and T.picture(st.occ, sx, sy, 24) or nil}
    end
  end
  if burn then
    lap("burn")
    local M = st.cfg.burn_modules
    local sx, sy = b.F:tile(3 * burn.k + 1, burn.last + 1)
    local near = shore(st, sx, sy)
    if not near then return nil, "no water" end
    local F, rot = find_block(st, 7 * M + 2, B.STEAM_H, -2, B.STEAM_TOP, floor((sx + near.x) / 2), floor((sy + near.y) / 2), 110, function(F)
      local ix, iy = F:tile(-2, 0)
      return abs(ix - sx) + abs(iy - sy) + abs(ix - near.x) + abs(iy - near.y)
    end, b.keepout, 1)
    if not F then return nil, "burn block" end
    local gx, gy = F:tile(-2, 0); st.occ[k2(gx, gy)] = nil
    st.occ[k2(sx, sy)] = nil
    local s0 = {F = F, modules = M, burn = true}
    -- the water inlet lies two tiles beside the belt's: keep the way to it open while the belt is drawn
    local ways = {}
    shut_way(st, ways, "burn water", F, -3, -2, -1, 0)
    s0.run = run_belt(st, "solid fuel", sx, sy, b.head, gx, gy, heading_a(rot))
    open_way(st, ways, "burn water")
    if not s0.run then return nil, "burn run" end
    E.claim(st, B.steam_head(F))
    for m = 0, M - 1 do E.claim(st, B.steam_module(F, m)) end
    st.occ[k2(F:tile(7 * M, 0))] = "stop"
    local wx, wy = F:tile(-2, -2); st.occ[k2(wx, wy)] = nil
    s0.water = water(st, "burn", wx, wy)
    if not s0.water then return nil, "burn water" end
    d.burn = s0
  end

  for _, L in ipairs(plan) do
    gate(L, false)
    lap("line " .. L.key)
    local line = ore_line(st, b, L)
    if line then
      d.lines[L.key] = line; line.lead = L.lead
      if line.tap then d.taps[L.item] = {lane = L.lane, ents = line.tap, item = L.item, smelter = true} end
    elseif L.merge then
      -- A dropped connection also loses the drills that fit on its strip.
      d.short = d.short + min(L.n, L.strip.count)
      L.dead = true; d.dropped = (d.dropped or "") .. L.key .. " "
    else return nil, "line " .. L.key end
  end

  lap(nil)
  -- the border opens again: poles and pipes may use it
  if d.mall then local m = d.mall; for x = m.x - 2, m.x + m.w + 1 do for y = m.y - 2, m.y + m.h + 1 do
    -- (and beside the docks, below the roboport, the last column: their belts come in there)
    if x < m.x or x >= m.x + m.w or y < m.y or y >= m.y + m.h or m.ring and x == m.x + m.w - 1 and y >= m.y + m.docks[1][2] - 1 then if st.occ[k2(x, y)] == "mall" then st.occ[k2(x, y)] = nil end end
  end end end
  if d.mall and st.cfg.feed then feed_mall(st, d, plan) end
  -- how far each supply line's belts run. A very long one ties up the robots for too long: it waits until science needs it
  local lens = {}
  for _, L in ipairs(plan) do
    local line = d.lines[L.key]
    if line then
      local n = #(line.trunk or {}) + #(line.lead or {})
      for _, r in ipairs(line.runs) do n = n + #r end
      lens[L.key] = {n, L.strip.count, L.n}
      if L.merge and n > st.cfg.longest_run then L.long = n; d.cut = (d.cut or "") .. L.key .. " " end
    end
  end
  E.log{event = "lines", len = lens, cut = d.cut}
  for _, q in ipairs(raw) do
    local ls = q.l.lines
    for i = #ls, 1, -1 do
      if ls[i].long and not ls[i].dead then q.l.spare = q.l.spare or {}; table.insert(q.l.spare, ls[i]); ls[i].wait = true end
      if ls[i].dead or ls[i].wait then table.remove(ls, i) end
    end
    if q.l.spare then table.sort(q.l.spare, function(p, r) return p.long < r.long end) end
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

local function shape_of(dem)
  local shape = {}
  for item, ls in pairs(dem.lanes) do for i, l in ipairs(ls) do local z = {}; for k, q in pairs(l.zones) do z[k] = floor(q * 100 + 0.5) / 100 end; shape[item .. i] = {load = floor(l.load * 100 + 0.5) / 100, zones = z} end end
  return shape
end
-- Walk the sites from best to worst until one takes the whole plan.
local function settle(st, P, sites, most)
  local tried, seen, bare = 0, {}, {}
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
        s.len = P.spine + extra
        local x, y, w, h = frame(nil, s.x, s.y, s.rot):rect(-6, -10, 3 * P.lanes + 12, s.len + 10)
        if extra > 0 and not (E.buildable(x, y, w, h) and (not P.campus or E.rect_free(st, x, y, w, h))) then break end
        local mark = P.campus and D.mark(st)
        d, why = attempt(st, s, P)
        -- a site that only fails for want of longer undergrounds is still better than the next one (second bus only; bus 1 stays yellow while locked)
        if not d and st.cfg.red_hops == "last" and st.later and why:find("^line") then
          R.FAST_COST = 12; d, why = attempt(st, s, P); R.FAST_COST = nil
        end
        if mark and not d then D.restore(st, mark) end
        -- oil far off behind lakes and mines: a longer search before the whole second bus is given up
        -- (once: what the first site cannot reach the next ones do not reach either)
        if not d and why == "crude route budget" and not st.searched then
          st.searched = true
          mark = mark and D.mark(st)   -- (a mark is used up by going back to it)
          R.PATIENCE, R.HASTE = 4, 1.5; d, why = attempt(st, s, P); R.PATIENCE, R.HASTE = 1, 0.7
          if mark and not d then D.restore(st, mark) end
        end
        if d or not why:find("^row") then break end
      end
      -- the other way round when a supply line found no way in
      if d and d.dropped and st.cfg.try_mirror and not P.campus then
        local n = select(2, d.dropped:gsub("%S+", ""))
        s.mirror = true
        local e = attempt(st, s, P)
        local m = e and select(2, (e.dropped or ""):gsub("%S+", "")) or 99
        E.log{event = "mirror", dropped = {d.dropped, e and e.dropped or "failed"}}
        if m < n then d = e else s.mirror = nil; d = attempt(st, s, P) end
      end
      E.log{event = "attempt", bus = P.pre, n = tried, x = s.x, y = s.y, rot = s.rot, score = s.v, why = why or ("ok " .. d.trail), short = d and d.short, dropped = d and d.dropped, why_not = not d and tried <= 2 and st.why_not or nil}
      if d then return d end
      -- ore that is short on three sites is short everywhere
      if why:find("^strip") or why == "no oil" or why:find("^crude route") then bare[why] = (bare[why] or 0) + 1 end
      if tried >= most or (bare[why] or 0) >= 3 then break end
    end
  end
end
-- The steam plant of a new game: beside the nearest water, with its pipe. Returns the pipe and the parts boiler by boiler.
function D.plant(st, n, x, y)
  local near = shore(st, x, y)
  if not near then return nil, "no shore" end
  local w, tried, done = 7 * ceil(n / 2), {}, nil
  -- a site whose pipe finds no way stays closed while the next one is tried
  for _ = 1, 8 do
    local F = find_block(st, w + 2, 14, -2, -13, floor((near.x + x) / 2), floor((near.y + y) / 2), 60, function(F)
      local ix, iy = F:tile(-2, -2)
      return 2 * (abs(ix - near.x) + abs(iy - near.y)) + 0.5 * (abs(ix - x) + abs(iy - y))
    end, nil, 2)
    if not F then break end
    local gx, gy = F:tile(-2, -2)
    st.occ[k2(gx, gy)] = nil
    local pipe = water(st, "plant", gx, gy)
    if pipe then done = {F = F, water = pipe, parts = B.plant(F, n)}; break end
    tried[#tried + 1] = {F:rect(-2, -13, w + 2, 14)}
  end
  for _, q in ipairs(tried) do for a = q[1], q[1] + q[3] - 1 do for b = q[2], q[2] + q[4] - 1 do if st.occ[k2(a, b)] == "block" then st.occ[k2(a, b)] = nil end end end end
  return done, not done and "no site" or nil
end
-- The grid as it stands, to come back to when a second bus does not fit.
local GRIDS = {"occ", "fl", "ug", "ugb", "wells", "mouth"}
function D.mark(st)
  local m = {pumps = #st.pumps}
  for _, g in ipairs(GRIDS) do local c = {}; for k, v in pairs(st[g] or {}) do c[k] = v end; m[g] = c end
  return m
end
function D.restore(st, m)
  for _, g in ipairs(GRIDS) do st[g] = m[g] end
  for i = #st.pumps, m.pumps + 1, -1 do st.pumps[i] = nil end
end

-- Where the ground does not carry the full factory: first ground further away, then a smaller one.
local function fitting(st, draw)
  if not st.wide then
    local d = draw(st.cfg.shares[1])
    if d then return d end
    st.wide = st.cfg.wide
    T.survey(E.surface())
    E.log{event = "survey", half = st.wide}
  end
  for _, share in ipairs(st.cfg.shares) do local d = draw(share); if d then return d end end
end

function D.plan(st)
  R.FAST_COST = (st.cfg.red_hops == true or st.cfg.red_hops == "always") and 12 or nil
  local spots = clusters()
  st.start_occ = {}
  for k in pairs(st.occ) do st.start_occ[k] = true end
  -- (and what of it carries a fluid, above the ground and under it. Of the first steam engines only the ground was remembered: the water for a workshop ran past the open end of one, took its steam
  -- instead, and the refinery got not a drop. No engines, no silo: one map of five stood still for good.)
  st.start_pipes = {fl = {}, ug = {}, ugb = {}}
  for tab, l in pairs(st.start_pipes) do for k, v in pairs(st[tab] or {}) do l[k] = v end end
  local best, hx, hy
  for x = -200, 200, 16 do for y = -200, 200, 16 do
    local c = ore_cost(spots, x, y) + 0.3 * (abs(x) + abs(y))
    if not best or c < best then best, hx, hy = c, x, y end
  end end
  st.hub = {x = hx, y = hy}
  return fitting(st, function(share)
    local full = st.cfg.rate
    st.cfg.rate = full * share
    local P = base_plan(st.cfg)
    local sites = bus_sites(st, spots, P)
    E.log{event = "design", rate = st.cfg.rate, lanes = shape_of(demand(st, P)), hub = st.hub, sites = #sites}
    if st.cfg.site then table.insert(sites, 1, {x = st.cfg.site[1], y = st.cfg.site[2], rot = st.cfg.site[3], v = 0}) end
    st.D = settle(st, P, sites, 12)
    if not st.D then st.cfg.rate = full end
    if st.D and st.cfg.dump then
      for i, bank in ipairs(st.D.steam) do
        E.log{event = "steam_route", bank = i, coal = travel(bank.run), water = travel(bank.water)}
      end
    end
    return st.D
  end)
end
-- The second bus. Drawn on whatever ground the first one left; its packs end at the far end of the first lab row.
function D.campus(st)
  local lab
  st.D.labs = {}
  for _, p in ipairs(st.D.rows) do if p.key == "lab" then lab = lab or p; table.insert(st.D.labs, p) end end
  st.D.lab = lab
  -- The free side of the lab rows belongs to the biolabs (biolabs.lua), ten tiles deep where there is room and four elsewhere, before the first belt of the second bus looks for its way. (The one for utility packs took it over its whole
  -- length, fifty tiles beside the labs, and a game that had the packs, the uranium and the engineer for them found no place for one.)
  if st.cfg.biolabs and st.cfg.biolabs_keep ~= false then for _, p in ipairs(st.D.labs) do if p.row.joint and p.row.joint.D then
    for _, deep in ipairs{10, 4} do
      local x, y, w, h = p.F:rect(3, 9, 4 * (p.cells - 2) + 6, deep)
      local keys, taken = {}, 0
      for ix = x, x + w - 1 do for iy = y, y + h - 1 do local k = ix * 4096 + iy; if st.occ[k] then taken = taken + 1 else keys[#keys + 1] = k end end end
      local kept = taken <= 0.1 * w * h
      if kept then for _, k in ipairs(keys) do st.occ[k] = "biolabs" end end
      E.log{event = "biolabs", step = "ground", deep = deep, taken = taken, kept = kept and #keys or 0}
      if kept then break end
    end
  end end end
  local lx, ly = lab.F:tile(B.row_len(lab.cells) + B.FEED, 4)
  st.first_hub = st.hub
  -- by the time it is built the labs have long done red undergrounds
  R.FAST_COST = st.cfg.red_hops and 12 or nil
  st.later = true
  local rate, silo = st.cfg.campus_rate, st.cfg.silo_rate
  fitting(st, function(share)
    local spots = clusters(T.counter(st.occ))
    st.cfg.campus_rate, st.cfg.silo_rate = {}, silo * share
    for n, q in pairs(rate) do st.cfg.campus_rate[n] = q * share end
    local P = campus_plan(st.cfg)
    local sites = bus_sites(st, spots, P, {lx, ly, st.D.mall.x + floor(st.D.mall.w / 2), st.D.mall.y + floor(st.D.mall.h / 2)})
    E.log{event = "design", bus = P.pre, share = share, lanes = shape_of(demand(st, P)), sites = #sites, labs = {lx, ly}}
    st.D2 = settle(st, P, sites, 16)
    return st.D2
  end)
  st.later = nil
  st.hub = st.first_hub
  return st.D2
end
-- That bus for rockets. What stands by now without having been claimed (the feet of a camp, a chest put down by hand) keeps its ground while the site is looked for.
function D.block(st, list)
  local cfg, s, marks = st.cfg, E.surface(), {}
  T.survey(s)
  local MOVES = {character = true, ["construction-robot"] = true, ["logistic-robot"] = true, ["tile-ghost"] = true, ["item-request-proxy"] = true, car = true}
  for _, e in pairs(s.find_entities_filtered{force = "player"}) do if not MOVES[e.type] then
    local a = e.bounding_box
    for x = floor(a.left_top.x + 0.01), ceil(a.right_bottom.x - 0.01) - 1 do for y = floor(a.left_top.y + 0.01), ceil(a.right_bottom.y - 0.01) - 1 do
      local k = x * 4096 + y
      if not st.occ[k] then st.occ[k] = "stands"; marks[#marks + 1] = k end
    end end
  end end
  local hub, bus, at = st.hub, st.D, st.silo and st.silo.valid and st.silo.position or st.first_hub
  R.FAST_COST = cfg.red_hops and 12 or nil
  st.later = true
  local got
  for _, q in ipairs(list or cfg.block or D.BLOCK) do
    local P, spots = block_plan(cfg, q[1], q.fuel), clusters(T.counter(st.occ))
    local sites = bus_sites(st, spots, P, {at.x, at.y, at.x, at.y})
    E.log{event = "design", bus = P.pre, share = q[1], fuel = q.fuel, lanes = shape_of(demand(st, P)), sites = #sites}
    got = settle(st, P, sites, 10)
    if got then got.block, got.fueled = q[1], q.fuel; break end
  end
  st.later = nil
  st.hub, st.D = hub, bus
  for _, k in ipairs(marks) do if st.occ[k] == "stands" then st.occ[k] = nil end end
  return got
end
-- The same tools for the ground of other planets.
D.find_strip, D.find_block, D.run_belt, D.unshut, D.shore, D.relay, D.jack_starts, D.span, D.PIPE_SPAN, D.sip, D.water, D.alone = find_strip, find_block, run_belt, unshut, shore, relay, jack_starts, span, PIPE_SPAN, sip, water, alone
return D
