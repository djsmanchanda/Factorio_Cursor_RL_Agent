-- Path: forge/belt/gleba.lua | Purpose: The colony on Gleba: fruit, eggs and nutrients on one belt that never stops, agricultural science packs.
--
-- Everything here rots. So nothing may ever stand still: one belt, the river, runs past all biochambers. Each takes what it needs from it and puts back
-- what it makes, and whatever nobody wanted is burnt in two heating towers at the end, eggs before they hatch included. Bioflux does not burn: it has
-- two short belts of its own. Nutrients do not burn either: what is left of them rots in a chest, and rot burns. Two agricultural towers on
-- the natural soils feed it; robots only carry the few seeds back. The first chambers are started by hand, from then on the river keeps itself going.
-- The sun gives a quarter of what it gives at home, but one jellynut holds ten megajoules: on its way that belt runs past four boilers.
local T = require("terrain")
local E = require("engine")
local D = require("design")
local R = require("router")
local C = require("colony")
local B = require("blocks")
local K = require("tech")
local frame = require("frame")
local Farms = require("gleba_farms")
local Breeder = require("gleba_breeder")
local floor, abs, max, min, ceil = math.floor, math.abs, math.max, math.min, math.ceil
local N, EA, SO, W = 0, 4, 8, 12
local Fiber = require("fiber")
local G = {}
G.PACK = "agricultural-science-pack"
G.FLOW = {"bioflux", "nutrients", "pentapod-egg"}
-- what the engineer gathers, and from what
G.DIG = {spoilage = true, yumako = true, jellynut = true, ["iron-ore"] = true, ["copper-ore"] = true, ["pentapod-egg"] = true}
G.FRESH = {["pentapod-egg"] = true}
G.GATHER = {"iron-ore", "copper-ore", "yumako", "jellynut", "spoilage", "pentapod-egg"}
G.DUG = {spoilage = true, yumako = true, jellynut = true, ["iron-ore"] = true, ["copper-ore"] = true, ["pentapod-egg"] = true, nutrients = true, ["yumako-seed"] = true, ["jellynut-seed"] = true}
-- made by hand on the spot, with what has to come from home for one
G.MADE = {
  biochamber = {["iron-plate"] = 20, ["electronic-circuit"] = 5, landfill = 1}, nutrients = {}, ["agricultural-tower"] = {["steel-plate"] = 10, ["electronic-circuit"] = 3, landfill = 1},
  ["heating-tower"] = {boiler = 2, concrete = 20, ["heat-pipe"] = 5}, ["heat-pipe"] = {["steel-plate"] = 10, ["copper-plate"] = 20},
  ["rocket-silo"] = {["steel-plate"] = 1000, concrete = 1000, pipe = 100, ["processing-unit"] = 200, ["electric-engine-unit"] = 200},
}
G.WAYS = {nutrients = "nutrients-from-spoilage"}
G.STOCK = {["processing-unit"] = 100, ["low-density-structure"] = 100, ["rocket-fuel"] = 100}
G.SILO_KIT = true   -- its silo flies with the landing kit as far as there is room (manifest.lua); `silo_kit = false` sends all of it later
G.MARGIN = {["iron-plate"] = 60, ["electronic-circuit"] = 15, landfill = 4, ["steel-plate"] = 20}
G.LOAD = 200                        -- packs that are worth a flight: they rot within the hour
G.SPARE = {["transport-belt"] = 20, ["medium-electric-pole"] = 5, pipe = 10, inserter = 2, ["fast-inserter"] = 2, ["gun-turret"] = 8, ["firearm-magazine"] = 90, ["repair-pack"] = 50}
-- Guaranteed opening items in build order, for pre-loading the freighter before the planet is surveyed.
G.OPEN = {
  {"cargo-landing-pad", 1}, {"roboport", 1}, {"medium-electric-pole", 11}, {"storage-chest", 2},
  {"offshore-pump", 1}, {"boiler", 4}, {"steam-engine", 8},
  {"construction-robot", 30}, {"logistic-robot", 20},
  {"substation", 1}, {"solar-panel", 24}, {"accumulator", 26},
  {"assembling-machine-2", 1}, {"requester-chest", 1}, {"steel-chest", 3}, {"passive-provider-chest", 4},
  {"fast-transport-belt", 28}, {"fast-inserter", 14}, {"bulk-inserter", 4}, {"inserter", 22},
  {"transport-belt", 20}, {"pipe", 10}, {"gun-turret", 8}, {"firearm-magazine", 90}, {"repair-pack", 50},
}
G.WATCH = {"carbon", "carbon-fiber", "yumako", "jellynut", "yumako-mash", "jelly", "bioflux", "nutrients", "pentapod-egg", "spoilage", G.PACK, "rocket-fuel", "biochamber", "agricultural-tower"}
local function k2(x, y) return x * 4096 + y end
local function h(F, d) return floor(F:dir(d) / 4) + 1 end

---------------------------------------------------------------- the river
-- Local tiles: the river runs along y = 0 from x = -6 to 21 (or 28 with local jelly rocket fuel). Fruit has a belt of its own below, one kind a lane, that ends at the two chambers which
-- open it: what is not wanted yet waits there or on the tree instead of drifting off to the fire.
G.W, G.H, G.X, G.Y = 32, 16, -9, -7
G.FW, G.FH, G.FX, G.FY = 39, 20, -9, -11
local function river(F, local_fuel)
  local o = {belts = {}, pipes = {}, small = {}, C = {}, towers = {}, fuel_parts = {}}
  local function put(l, n, x, y, d, w, q, extra) l[#l + 1] = F:ent(n, x, y, d, w, q, extra) end
  local L, S = o.belts, o.small
  -- what an arm may take for its chamber: without a list it picks up whatever drifts by before the chamber stands, and holds it for ever
  local EAT = {filter = "nutrients"}
  -- (measured over ten minutes of a running colony, 321 packs before and 441 after: a chamber for eggs with four speed modules takes seven nutrients a second and the fast arm brings four; the
  -- chamber that makes them of bioflux stood four fifths of the time with its outlet full; science saw every other egg go by)
  local BULK = K.locked("bulk-inserter") and "fast-inserter" or "bulk-inserter"
  for x = -6, local_fuel and 28 or 21 do put(L, "fast-transport-belt", x, 0, EA) end
  for x = -8, 5 do put(L, "transport-belt", x, 6, EA) end
  for x = 6, -2, -1 do put(L, "transport-belt", x, -6, W) end           -- bioflux back to the head, for nutrients
  for x = 8, 15 do put(L, "transport-belt", x, -6, EA) end              -- and on to science
  local function chamber(key, x, y, d, recipe) o.C[key] = F:ent("biochamber", x, y, d, 3, 3, {recipe = recipe, role = key, takes = key == "food" or key == "egg1" or nil}) end
  -- a spoonful of nutrients from spoilage, all the time: whatever happens, the river can start again
  put(S, "assembling-machine-2", -7, -4, N, 3, 3, {recipe = "nutrients-from-spoilage"}); put(S, "inserter", -6, -1, N); put(S, "inserter", -6, -5, N, 1, 1, {filter = "spoilage"})
  put(S, "requester-chest", -6, -6, nil, 1, 1, {role = "rot", ask = {spoilage = 100}})
  -- two hampers of fruit to start with, each beside the lane that is not its own: arms lay things down on the far side
  put(S, "inserter", -5, 7, SO, 1, 1, {filter = "yumako"}); put(S, "steel-chest", -5, 8, nil, 1, 1, {role = "hamper1"})
  put(S, "inserter", -6, 5, N, 1, 1, {filter = "jellynut"}); put(S, "steel-chest", -6, 4, nil, 1, 1, {role = "hamper2"})
  -- nutrients from bioflux, before anybody who eats them
  chamber("rich", -3, -4, N, "nutrients-from-bioflux")
  put(S, BULK, -3, -1, N); put(S, BULK, -2, -1, N); put(S, "inserter", -1, -1, SO, 1, 1, EAT); put(S, "fast-inserter", -2, -5, N, 1, 1, {filter = "bioflux"})
  -- the pilot light: fruit to mash, and some of the mash straight to nutrients. The two keep each other going on yumako alone.
  chamber("mash", 1, 2, N, "yumako-processing"); put(S, "fast-inserter", 1, 5, SO, 1, 1, {filter = "yumako"}); put(S, "inserter", 3, 1, N, 1, 1, EAT)
  for q, x in ipairs{1, 2} do put(S, "fast-inserter", x, 1, SO, 1, 1, {role = "out1" .. q, filter = {"yumako-mash", "spoilage"}}) end
  chamber("food", 1, -4, N, "nutrients-from-yumako-mash"); put(S, "fast-inserter", 1, -1, SO, 1, 1, {filter = "yumako-mash"}); put(S, "fast-inserter", 2, -1, N); put(S, "inserter", 3, -1, SO, 1, 1, EAT)
  chamber("jelly", 5, 2, N, "jellynut-processing"); put(S, "fast-inserter", 5, 5, SO, 1, 1, {filter = "jellynut"}); put(S, "inserter", 5, 1, N, 1, 1, EAT)
  for q, x in ipairs{6, 7} do put(S, "fast-inserter", x, 1, SO, 1, 1, {role = "out2" .. q, filter = {"jelly", "spoilage"}}) end
  -- the few seeds straight into chests, for the towers; fruit that has rotted at the end of its belt goes there as well
  put(S, "inserter", 0, 3, EA, 1, 1, {filter = "yumako-seed"}); put(S, "passive-provider-chest", -1, 3, nil, 1, 1, {role = "seeds1"})
  put(S, "inserter", 7, 5, N, 1, 1, {filter = "jellynut-seed"}); put(S, "inserter", 6, 6, W, 1, 1, {filter = "spoilage"}); put(S, "passive-provider-chest", 7, 6, nil, 1, 1, {role = "seeds2"})
  -- before the eggs: they would take every nutrient. (Every item comes with an arm of its own: one that holds something the chamber is full of would
  -- keep what it lacks away for good.)
  chamber("flux", 6, -4, N, "bioflux")
  put(S, "inserter", 6, -1, SO, 1, 1, EAT); put(S, "fast-inserter", 7, -1, SO, 1, 1, {filter = "yumako-mash"}); put(S, "fast-inserter", 8, -1, SO, 1, 1, {filter = "jelly"})
  for _, x in ipairs{6, 8} do put(S, "inserter", x, -5, SO, 1, 1, {filter = "bioflux"}) end
  put(S, "inserter", 5, -3, EA, 1, 1, {filter = "spoilage"}); put(S, "passive-provider-chest", 4, -3, nil, 1, 1)
  -- eggs: each chamber takes one back for two and a half; what science leaves is burnt
  chamber("egg1", 9, 2, SO, "pentapod-egg"); put(S, "inserter", 9, 1, SO, 1, 1, {role = "lay"}); put(S, "inserter", 10, 1, N, 1, 1, {filter = "pentapod-egg"}); put(S, BULK, 11, 1, N, 1, 1, {filter = "nutrients", brood_feed = true})
  chamber("egg2", 13, 2, SO, "pentapod-egg"); put(S, "inserter", 13, 1, SO); put(S, "inserter", 14, 1, N, 1, 1, {filter = "pentapod-egg"}); put(S, BULK, 15, 1, N, 1, 1, EAT)
  chamber("science", 15, -4, N, G.PACK)
  put(S, "inserter", 15, -1, N, 1, 1, {filter = "spoilage"}); put(S, "fast-inserter", 16, -1, SO, 1, 1, {filter = "pentapod-egg"}); put(S, "inserter", 17, -1, SO, 1, 1, EAT); put(S, "inserter", 15, -5, N, 1, 1, {filter = "bioflux"})
  put(S, "inserter", 16, -5, SO, 1, 1, {filter = G.PACK}); put(S, "passive-provider-chest", 16, -6, nil, 1, 1, {role = "packs"})
  -- spoilage for the hand-made spoonful and for new machines
  put(S, "inserter", 18, -1, SO, 1, 1, {filter = "spoilage"}); put(S, "passive-provider-chest", 18, -2, nil, 1, 1, {bar = 4})
  -- the end of everything (shifted east by 7 tiles when local jelly rocket fuel is placed at (18, 2))
  local dx = local_fuel and 7 or 0
  o.towers = {F:ent("heating-tower", 19 + dx, -4, N, 3, 3), F:ent("heating-tower", 17 + dx, 2, N, 3, 3)}
  for x = 19 + dx, 21 + dx do put(S, "fast-inserter", x, -1, SO) end
  for x = 17 + dx, 19 + dx do put(S, "fast-inserter", x, 1, N) end
  put(S, "fast-inserter", 21 + dx, 1, N, 1, 1, {filter = {"nutrients", "bioflux"}}); put(S, "steel-chest", 21 + dx, 2); put(S, "fast-inserter", 20 + dx, 2, EA, 1, 1, {filter = "spoilage"})
  for x = 11, local_fuel and 20 or 15 do put(o.pipes, "pipe", x, 5) end
  local poles = {{-5, -1}, {-4, -5}, {-4, 5}, {8, 5}, {0, 2}, {0, -1}, {4, -2}, {7, -5}, {9, -3}, {13, -5}, {14, -2}, {18, -4}, {8, 2}, {12, 2}, {4, 2}, {16, 2}, {20 + dx, 1}}
  if local_fuel then
    o.C.jelly_fuel = F:ent("biochamber", 18, 2, SO, 3, 3, {role = "jelly_fuel", process = "rocket-fuel-from-jelly"})
    local FP = o.fuel_parts
    put(FP, "fast-inserter", 18, 1, N, 1, 1, {filter = "jelly"})
    put(FP, "inserter", 19, 1, SO, 1, 1, {filter = "spoilage"})
    put(FP, "inserter", 20, 1, N, 1, 1, {filter = "nutrients"})
    put(FP, "fast-inserter", 11, -7, SO, 1, 1, {role = "fuel_flux_tap", filter = {}})
    for y = -8, -10, -1 do put(FP, "transport-belt", 11, y, N) end
    for x = 11, 21 do put(FP, "transport-belt", x, -11, EA) end
    for y = -11, -2 do put(FP, "transport-belt", 22, y, SO) end
    put(FP, "underground-belt", 22, -1, SO, 1, 1, {io = "input"})
    put(FP, "underground-belt", 22, 1, SO, 1, 1, {io = "output"})
    put(FP, "transport-belt", 22, 2, SO)
    put(FP, "inserter", 21, 2, EA, 1, 1, {filter = "bioflux"})
    put(FP, "inserter", 21, 3, W, 1, 1, {filter = "rocket-fuel"})
    put(FP, "passive-provider-chest", 22, 3, nil, 1, 1, {role = "fuel_out", bar = 16})
    put(FP, "inserter", 23, 2, W, 1, 1, {filter = "spoilage"})
    for _, p in ipairs{{10, -8}, {17, 1}, {23, 1}, {24, -3}} do poles[#poles + 1] = p end
  end
  for _, p in ipairs(poles) do put(S, "medium-electric-pole", p[1], p[2]) end
  return o
end
G._river = river

---------------------------------------------------------------- the towers
-- The tower with its arms: seeds come in on one side, fruit leaves on the other. `rot` turns the fruit side.
local function tower(col, c, rot, seed, fruit)
  local F = frame(nil, c.x, c.y, rot)
  -- F's corner is a tile corner: the tower's middle tile is (0, 0) before turning
  local o = {F:ent("agricultural-tower", -1, -1, N, 3, 3), F:ent("inserter", 2, 0, W, 1, 1, {filter = fruit}), F:ent("inserter", -2, 0, W, 1, 1, {filter = seed}), F:ent("requester-chest", -3, 0, nil, 1, 1, {ask = {[seed] = 6}}), F:ent("medium-electric-pole", 2, -1), F:ent("medium-electric-pole", -2, -1),
    -- the wild trees in its beds fall too, and their wood would stay in its tray for ever
    F:ent("inserter", -2, 1, EA, 1, 1, {filter = fruit, but = true}), F:ent("steel-chest", -3, 1)}
  local x, y = F:tile(3, 0)
  return o, x, y, h(F, EA)
end

-- A second tower on the same soil. (A tower's arm takes thirty seconds for a tree and its seedling: sixteen beds and twenty-five gave the same 2,750 fruit in a hundred thousand ticks, and that fruit is
-- what everything here is made of.) Its fruit joins the belt of the first from the side. `soil`: how much of an area the plants grow on; never saved.
local soil = {}
local function second(col, c, run, seed, fruit)
  local count = soil[fruit]
  if col.cfg.gleba_towers == false or not count then return end
  local spots = {}
  for i = -15, 15 do for j = -15, 15 do if (i + j) % 2 == 0 and max(abs(i), abs(j)) >= 5 then
    local x, y = c.x + i, c.y + j
    if T.clear(x - 1, y - 1, 3, 3) then
      local n = Farms.beds(count, x, y, col.occ)
      if n >= 8 then spots[#spots + 1] = {x = x, y = y, n = n, d = abs(i) + abs(j)} end
    end
  end end end
  table.sort(spots, function(p, q) if min(p.n, 20) ~= min(q.n, 20) then return min(p.n, 20) > min(q.n, 20) end if p.d ~= q.d then return p.d < q.d end return k2(p.x, p.y) < k2(q.x, q.y) end)
  -- (a run lists its pieces from the goal back: where it begins is at the end of the list)
  local at, doors = {}, {}
  for _, e in ipairs(run) do at[k2(floor(e.x), floor(e.y))] = e end
  for i = #run - 1, max(2, #run - 40), -1 do
    local e = run[i]
    if e.n == "transport-belt" or e.n == "fast-transport-belt" then
      local q, tx, ty = e.d / 4 + 1, floor(e.x), floor(e.y)
      local back = at[k2(tx - R.DX[q], ty - R.DY[q])]
      if back and back.n == e.n and back.d == e.d then for side = -1, 1, 2 do
        local x, y = tx + side * R.DY[q], ty - side * R.DX[q]
        if T.clear(x, y, 1, 1) and not col.occ[k2(x, y)] then for g = 1, 4 do if R.DX[g] == tx - x and R.DY[g] == ty - y then doors[#doors + 1] = {x, y, g} end end end
      end end
    end
  end
  local outer = col.journal
  col.journal = outer or {}
  local found
  for i = 1, min(6, #spots) do for rot = 0, 3 do if not found then
    local s = spots[i]
    local e, sx, sy, sd = tower(col, s, rot, seed, fruit)
    local free = E.free(col, e) and T.clear(sx, sy, 1, 1) and not col.occ[k2(sx, sy)]
    for _, x in ipairs(e) do if x.n ~= "agricultural-tower" then free = free and T.clear(floor(x.x), floor(x.y), 1, 1) end end
    if free then
      local mark = #col.journal
      E.claim(col, e)
      table.sort(doors, function(p, q) local a, b = abs(p[1] - sx) + abs(p[2] - sy), abs(q[1] - sx) + abs(q[2] - sy); if a ~= b then return a < b end return k2(p[1], p[2]) < k2(q[1], q[2]) end)
      for k = 1, min(4, #doors) do
        local way = D.run_belt(col, fruit .. " two", sx, sy, sd, doors[k][1], doors[k][2], doors[k][3])
        if way then found = {e = e, run = way, x = s.x, y = s.y, n = s.n}; break end
      end
      if not found then E.rollback(col, mark) end
    end
  end end end
  col.journal = outer
  return found
end
-- Set the river going, all in one visit: fruit into the hampers and a few nutrients to burn into the pilot light. The others are fed by the river.
function G.light(col, fruit)
  local a, l, deps = col.at, {}, {}
  l[1] = {n = "yumako", q = fruit, at = a.hamper1.n, x = a.hamper1.x, y = a.hamper1.y}
  l[2] = {n = "jellynut", q = fruit, at = a.hamper2.n, x = a.hamper2.x, y = a.hamper2.y}
  for k, q in pairs{food = 7, mash = 7} do l[#l + 1] = {n = "nutrients", q = q, at = a[k].n, x = a[k].x, y = a[k].y} end
  table.sort(l, function(p, q) if p.n ~= q.n then return p.n > q.n end return p.x * 4096 + p.y < q.x * 4096 + q.y end)
  -- (these two keep each other going on yumako alone; the others may come later)
  for id, k in pairs(col.up) do if k == "food" or k == "mash" then deps[id] = true end end
  return E.add(col, {kind = "light", ents = {}, extra = {yumako = fruit, jellynut = fruit, nutrients = 14}, loads = l, deps = deps})
end
-- The engineer looks after the garden: fruit from the wild while its own trees are few, nuts for boilers that went out, a cold river lit again, an egg
-- for a chamber that has lost its own.
local FEW = 7
-- The river must have a working drain at both ends and both orchards
-- must be able to replace the engineer's starter fruit.
function G.safe(col, surface)
  if col.cold_t or col.egg_t or not col.trees then return false end
  for fruit,g in pairs(col.grove) do if (col.trees[fruit] or 0) < min(FEW,g.n) then return false end end
  for _,role in ipairs{"food","egg1","science","rot","seeds1","seeds2"} do
    local m = col.role[role]
    if not (m and m.valid) or m.status == defines.entity_status.no_fuel then return false end
  end
  return surface.count_entities_filtered{name="heating-tower",force="player",limit=2} == 2
end
local function feed(col, loads, kind)
  local extra = {}
  for _, l in ipairs(loads) do extra[l.n] = (extra[l.n] or 0) + l.q end
  E.add(col, {kind = kind or "feed", ents = {}, extra = extra, loads = loads})
end
-- The main river has burners. A short branch ending at an ingredient arm has no
-- such outlet, so a spoiled stack there can starve a chamber indefinitely.
local function drain_branches(col)
  for _, u in ipairs(col.units) do if u.kind == "river" then
    for _, e in ipairs(u.ents) do
      local arm = e.e
      if not e.drain and e.filter == "bioflux" and arm and arm.valid and arm.type == "inserter" then
        local belt = arm.pickup_target
        if belt and belt.type == "transport-belt" and belt.get_item_count("spoilage") > 0 then
          local d = e.d / 4 + 1
          local x, y = belt.position.x, belt.position.y
          local parts = {
            {n = "fast-inserter", x = x + R.DX[d], y = y + R.DY[d], d = (e.d + 8) % 16, filter = "spoilage"},
            {n = "steel-chest", x = x + 2 * R.DX[d], y = y + 2 * R.DY[d]},
          }
          if not T.ready() then T.survey(E.surface()) end
          if E.free(col, parts) and E.buildable(floor(parts[1].x), floor(parts[1].y), 1, 1)
            and E.buildable(floor(parts[2].x), floor(parts[2].y), 1, 1) then
            E.emit(col, "branch-drain", parts)
            e.drain = true
            E.log{event = "drain", world = col.world, at = {x, y}}
          end
        end
      end
    end
  end end
end

-- Does the first egg chamber lay, or has it an egg to begin with? Then nobody goes to a nest. (It waits for nutrients at first, and between two eggs it is empty for a moment;
-- one engineer went for more meanwhile and was killed.)
function G.lays(col)
  local m = col.role.egg1
  if not (m and m.valid) then col.lay_t = nil
  elseif m.is_crafting() or m.get_output_inventory().get_item_count("pentapod-egg") > 0 or m.get_inventory(defines.inventory.crafter_input).get_item_count("pentapod-egg") > 0 then col.lay_t = game.tick end
  col.breeds = col.lay_t and game.tick - col.lay_t < 3600 or nil
  -- While other chambers wait for an egg its arm lays none on the river, or they are gone before the engineer comes: one chamber laid two hundred and sixty and not one became a
  -- chamber. The engineer puts one back into it when it takes the others (`brood`, hand.lua).
  local arm = col.role.lay
  if not (arm and arm.valid) then return end
  local wait = col.breeder and col.breeder.primed ~= nil or false
  if col.breeds and col.hand and not col.hand.away then for _, id in ipairs(col.queue) do wait = wait or col.units[id].late or false end end
  -- (Only while nothing but the egg is missing: five chambers waited for plates from home, the eggs kept for them rotted in the tray, and with the last one the brood was gone. The
  -- engineer went to another nest, was killed there, and what followed him tore down the farm.)
  arm.use_filters = wait and (col.fresh_due ~= false or col.breeder ~= nil)   -- (with a filter and nothing on it, it takes nothing)
end
G.ready = Breeder.ready
-- Once local jelly rocket fuel is producing and stocked, stop importing rocket fuel from Nauvis.
function G.stock(col)
  local m = col.role and col.role.jelly_fuel
  if col.local_fuel and m and m.valid and (m.products_finished or 0) >= 20 then
    local out = col.role.fuel_out
    local req = col.role.local_fuel_req
    local have = (out and out.valid and out.get_item_count and out.get_item_count("rocket-fuel") or 0)
      + (req and req.valid and req.get_item_count and req.get_item_count("rocket-fuel") or 0)
    if have >= 20 or (col.local_fuel_on and have >= 10) then
      col.local_fuel_on = true
      return {["processing-unit"] = 100, ["low-density-structure"] = 100}
    end
    col.local_fuel_on = false
  end
  return G.STOCK
end
local function tend_jelly_fuel(col)
  if not col.local_fuel then return end
  local m = col.role and col.role.jelly_fuel
  local tap = col.role and col.role.fuel_flux_tap
  local out = col.role and col.role.fuel_out
  local req = col.role and col.role.local_fuel_req
  local rec = E.force().recipes and E.force().recipes["rocket-fuel-from-jelly"]
  if m and m.valid and m.get_recipe and rec and rec.enabled then
    if not m.get_recipe() or m.get_recipe().name ~= "rocket-fuel-from-jelly" then
      m.set_recipe("rocket-fuel-from-jelly")
    end
    if m.supports_direction and col.jelly_fuel_d ~= nil and m.direction ~= col.jelly_fuel_d then
      m.direction = col.jelly_fuel_d
    end
  end
  if tap and tap.valid and tap.set_filter then
    local sci = col.role and col.role.science
    local healthy = m and m.valid and m.get_recipe and m.get_recipe() and sci and sci.valid and not col.cold_t
    local stock = out and out.valid and out.get_item_count and out.get_item_count("rocket-fuel") or 0
    local want_flux = healthy and stock < 120
    tap.use_filters = true
    tap.set_filter(1, want_flux and "bioflux" or nil)
  end
  if req and req.valid and req.get_requester_point then
    local made = m and m.valid and (m.products_finished or 0) or 0
    local want = made > 0 and 50 or 0
    if col.local_fuel_req_min ~= want then
      E.ask(req, want > 0 and {["rocket-fuel"] = want} or {})
      col.local_fuel_req_min = want
    end
  end
end
function G.tend(col)
  G.lays(col)
  Fiber.tend(col)
  Breeder.tend(col)
  tend_jelly_fuel(col)
  if not col.egg_mod and col.silo and col.silo.valid and not K.locked("speed-module")
    and col.role.rich and col.role.rich.valid and col.role.egg1 and col.role.egg1.valid and col.role.egg2 and col.role.egg2.valid then
    col.egg_mod = true
    E.modules(col, "egg-speed", {
      {n = col.role.egg1.name, x = col.role.egg1.position.x, y = col.role.egg1.position.y, e = col.role.egg1},
      {n = col.role.egg2.name, x = col.role.egg2.position.x, y = col.role.egg2.position.y, e = col.role.egg2},
    }, "speed-module")
  end
  -- Science takes two eggs in the time of one with the same modules. The two chambers before it have time to spare and make a tenth more of the same mash.
  if col.egg_mod and not col.pack_mod and col.role.science and col.role.science.valid then
    col.pack_mod = true
    local m = col.role.science
    E.modules(col, "pack-speed", {{n = m.name, x = m.position.x, y = m.position.y, e = m}}, "speed-module")
  end
  if col.pack_mod and not col.yield_mod and not K.locked("productivity-module") then
    local list = {}
    for _, k in ipairs{"flux", "rich"} do local m = col.role[k]; if m and m.valid then list[#list + 1] = {n = m.name, x = m.position.x, y = m.position.y, e = m} end end
    -- (With two towers to each fruit the chamber that mashes yumako never rests, 3,333 in a hundred thousand ticks, and bioflux waits for it two thirds of the time: speed for the three that fruit goes through.)
    if #list == 2 then
      col.yield_mod = true
      if col.towers_two and col.cfg.gleba_flux ~= false then 
        local fast = {table.remove(list, 1)}
        for _, k in ipairs{"mash", "jelly"} do local m = col.role[k]; if m and m.valid then fast[#fast + 1] = {n = m.name, x = m.position.x, y = m.position.y, e = m} end end
        E.modules(col, "fruit-speed", fast, K.locked("speed-module-2") and "speed-module" or "speed-module-2")
      end
      E.modules(col, "yield", list, "productivity-module")
    end
  end
  -- The river carries no more nutrients than it does, and the second egg chamber went without for half of the time while science waited for eggs for more than half: what both make of the same counts
  -- now, not how fast. (Made by speed alone: 1,210 packs in a hundred thousand ticks, for a million and a half.)
  -- (Speed in every slot of the three, tried with two towers to each fruit: the egg chambers ate what the belt carries, science had nothing to burn for three quarters of the time and made half as many packs.)
  if col.yield_mod and not col.thrift_mod and col.cfg.gleba_thrift ~= false then
    local list = {}
    for _, k in ipairs{"science", "egg1", "egg2"} do
      local m = col.role[k]
      local inv = m and m.valid and m.get_module_inventory()
      if inv and inv.get_item_count("speed-module") == #inv then list[#list + 1] = {n = m.name, x = m.position.x, y = m.position.y, e = m} end
    end
    if #list == 3 then
      col.thrift_mod = true
      E.modules(col, "yield", list, "productivity-module", nil, function() return 2 end)
    end
  end
  -- (and two of the better ones for speed beside them. With two of the first kind the three were just as slow as they had been short of food before: 1,180 packs)
  if col.thrift_mod and not col.brisk_mod and not K.locked("speed-module-2") then
    local list = {}
    for _, k in ipairs{"science", "egg1", "egg2"} do
      local m = col.role[k]
      local inv = m and m.valid and m.get_module_inventory()
      if inv and inv.get_item_count("productivity-module") >= 2 then list[#list + 1] = {n = m.name, x = m.position.x, y = m.position.y, e = m} end
    end
    if #list == 3 then col.brisk_mod = true; E.modules(col, "brisk", list, "speed-module-2", nil, function(e) return #e.e.get_module_inventory() - e.e.get_module_inventory().get_item_count("productivity-module") end) end
  end
  if game.tick % 3600 < col.cfg.plan_every then drain_branches(col) end
  for _, l in ipairs{col.queue, col.active} do for _, id in ipairs(l) do local u = col.units[id]; if u.kind == "light" or u.kind == "feed" or u.kind == "chamber" and not u.late then col.cold_t = nil; return end end end
  local out = {}
  -- enough seeds in the chest: the rest goes down the river and is burnt, before the chamber chokes on it
  for i = 1, 2 do
    local box = col.role["seeds" .. i]
    for q = 1, 2 do local arm = col.role["out" .. i .. q]; if box and box.valid and arm and arm.valid then arm.use_filters = box.get_item_count(i == 1 and "yumako-seed" or "jellynut-seed") < 200 end end
  end
  for _, b in pairs(E.surface().find_entities_filtered{name = "boiler", force = "player"}) do
    if b.get_fuel_inventory().is_empty() then out[#out + 1] = {n = "jellynut", q = 10, at = "boiler", x = b.position.x, y = b.position.y} end
  end
  if #out > 0 then return feed(col, out) end
  local food = col.role.food
  local cold = food and food.valid and food.status == defines.entity_status.no_fuel
  col.cold_t = cold and (col.cold_t or game.tick) or nil
  if cold then
    if game.tick - col.cold_t > 1200 then
      col.cold_t = nil
      E.log{event = "relight", world = col.world}
      G.light(col, 150)
    end
    return
  end
  col.trees = col.trees or {}
  for i, q in ipairs{{"yumako", "yumako-tree"}, {"jellynut", "jellystem"}} do
    local g, m = col.grove[q[1]], col.role["hamper" .. i]
    col.trees[q[1]] = E.surface().count_entities_filtered{name = q[2], area = {{g.x - 10, g.y - 10}, {g.x + 11, g.y + 11}}}
    local low = col.trees[q[1]] < min(FEW, g.n)
    local fruit = m and m.valid and m.get_item_count(q[1])
    if low ~= g.low then
      local box = col.role["seeds" .. i]
      E.log{event = "gleba-orchard", fruit = q[1], beds = g.n, trees = col.trees[q[1]], low = low,
        hamper = fruit, seeds = box and box.valid and box.get_item_count(q[1] .. "-seed")}
      g.low = low
    end
    if low and fruit and fruit < 10 then out[#out + 1] = {n = q[1], q = 200, at = m.name, x = m.position.x, y = m.position.y} end
  end
  if #out > 0 then return feed(col, out) end
  -- (the second egg chamber picks its first egg from the river, once the first one works)
  local m = col.role.egg1
  if m and m.valid and m.status == defines.entity_status.item_ingredient_shortage and m.get_inventory(defines.inventory.crafter_input).get_item_count("pentapod-egg") == 0 then
    for _, id in ipairs(col.queue) do if col.units[id].kind == "egg" then return end end
    col.egg_t = col.egg_t or game.tick
    if game.tick - col.egg_t > 3600 then col.egg_t = nil; feed(col, {{n = "pentapod-egg", q = 1, at = m.name, x = m.position.x, y = m.position.y}}, "egg") end
    return
  end
  col.egg_t = nil
end
function G.design(col)
  local legacy = col.cfg.gleba_farms ~= true
  local ys, js = Farms.soils("natural-yumako-soil", legacy), Farms.soils("natural-jellynut-soil", legacy)
  if #ys.near == 0 or #js.near == 0 then return false, "no soil: " .. #ys.near .. " " .. #js.near end
  soil.yumako, soil.jellynut = ys.count, js.count
  local attempts, best, last, why = 0, nil, nil, nil
  local function try(p, pass)
    -- a try that fails leaves nothing behind
    col.occ, col.fl, col.ug, col.ugb, col.grid, col.ports, col.posts, col.units, col.queue, col.planned, col.pumps, col.depot_site = {}, {}, {}, {}, {}, {}, {}, {}, {}, {}, {}, {}
    col.nchunk, col.plan_mw, col.fail, col.filled, col.landfill, col.cast = nil, nil, nil, nil, nil, nil
    attempts, last = attempts + 1, p
    local ok, reason = G.draw(col, p.a, p.b)
    if ok and not legacy then
      local a, b = col.grove.yumako, col.grove.jellynut
      p.y, p.j = Farms.beds(ys.count, a.x, a.y, col.occ), Farms.beds(js.count, b.x, b.y, col.occ)
      a.n, b.n = p.y, p.j
      if min(p.y, p.j) == 0 then ok, reason = false, "no free fruit beds" end
    end
    p.fill, why = col.landfill or 0, reason
    E.log{event = "gleba", try = attempts, pass = pass, beds = {p.a.n, p.b.n}, free = ok and not legacy and {p.y, p.j} or nil,
      at = {p.a.x, p.a.y, p.b.x, p.b.y}, why = reason, landfill = col.landfill}
    return ok
  end
  local function search(near)
    local pairs_ = Farms.pairs(near and ys.near or ys.rich, near and js.near or js.rich, near)
    local good = 0
    for i = 1, min(8, #pairs_) do
      local p = pairs_[i]
      if try(p, near and "near" or "fruit") then
        if legacy and p.fill <= 60 then best = p; return end
        if not best or legacy and p.fill < best.fill or not legacy and Farms.better(p, best) then best = p end
        good = good + 1
        if good == 3 then break end
      end
    end
  end
  if not legacy then search(false) end
  -- A rich but isolated patch must not make an otherwise playable map fail.
  if not best or min(best.y, best.j) < FEW then search(true) end
  if not best then return false, why end
  if best ~= last and not try(best, "redraw") then return false, why end
  E.log{event = "gleba-farms", policy = legacy and "near" or "fruit", tries = attempts, yumako = col.grove.yumako,
    jellynut = col.grove.jellynut, landfill = best.fill}
  return true
end
function G.draw(col, a, b)
  local mx, my = (a.x + b.x) / 2, (a.y + b.y) / 2
  col.hub = {x = floor(mx), y = floor(my)}
  col.grove = {yumako = a, jellynut = b}
  -- the works between the soils, with some room round them (try enlarged local-fuel footprint first, fall back to standard)
  local local_fuel = col.cfg.gleba_local_fuel ~= false
  local F
  if local_fuel then
    F = D.find_block(col, G.FW, G.FH, G.FX, G.FY, mx, my, 130, function(B) local x, y = B:at(-8, 0); return abs(x - a.x) + abs(y - a.y) + abs(x - b.x) + abs(y - b.y) end, nil, 4)
  end
  if not F then
    local_fuel = false
    F = D.find_block(col, G.W, G.H, G.X, G.Y, mx, my, 130, function(B) local x, y = B:at(-8, 0); return abs(x - a.x) + abs(y - a.y) + abs(x - b.x) + abs(y - b.y) end, nil, 4)
  end
  if not F then return false, "no room for the works" end
  col.local_fuel = local_fuel or nil
  local cx, cy = F:at(6, 0)
  col.hub = {x = floor(cx), y = floor(cy)}
  if not C.base(col, cx, cy, 90) then return false, "no landing site" end
  local o = river(F, local_fuel)
  local x0, y0, w0, h0 = F:rect(local_fuel and G.FX or G.X, local_fuel and G.FY or G.Y, local_fuel and G.FW or G.W, local_fuel and G.FH or G.H)
  for x = x0, x0 + w0 - 1 do for y = y0, y0 + h0 - 1 do col.occ[k2(x, y)] = nil end end
  local chambers = {}
  for _, k in ipairs{"food", "mash", "jelly", "flux", "rich", "egg1", "egg2", "science"} do chambers[#chambers + 1] = o.C[k] end
  for _, l in ipairs{o.belts, o.pipes, o.small, chambers, o.towers} do E.claim(col, l) end
  if local_fuel then E.claim(col, {o.C.jelly_fuel}); E.claim(col, o.fuel_parts) end
  Fiber.reserve(col, F)
  -- Both dead ends of the bioflux belt get their drain now, while there is room. (Added later, when spoilage lay there, it found a power pole behind one of them and a chest beside
  -- it: science stood for a million ticks before four pieces of spoilage, with eggs and bioflux enough.)
  for _, x in ipairs{15, -2} do
    local parts = {F:ent("fast-inserter", x, -7, SO, 1, 1, {filter = "spoilage"}), F:ent("steel-chest", x, -8)}
    local fits = E.free(col, parts)
    for _, e in ipairs(parts) do fits = fits and T.ready() and E.buildable(floor(e.x), floor(e.y), 1, 1) end
    if fits then
      E.claim(col, parts)
      for _, e in ipairs(parts) do o.small[#o.small + 1] = e end
      local ax, ay = F:tile(x, -5)
      for _, e in ipairs(o.small) do if e.filter == "bioflux" and floor(e.x) == ax and floor(e.y) == ay then e.drain = true end end
    end
  end
  local WAY = {yumako = {-8, 5, 0, -1}, jellynut = {-8, 7, 0, 1}, water = local_fuel and {21, 5, 1, 0} or {16, 5, 1, 0}}
  local function way(n, shut) local w = WAY[n]; for q = 0, 3 do local x, y = F:tile(w[1] + q * w[3], w[2] + q * w[4]); local k = k2(x, y); if shut then col.occ[k] = col.occ[k] or "way" elseif col.occ[k] == "way" then col.occ[k] = nil end end end
  for n in pairs(WAY) do way(n, true) end
  -- the boilers, near the head of the fruit belt
  local bx, by = F:tile(-8, 7)
  local P = D.find_block(col, 9, B.STEAM_H, -2, B.STEAM_TOP, (bx + b.x) / 2, (by + b.y) / 2, 160, function(Q)
    local ix, iy = Q:at(-2, 0); local ox, oy = Q:at(7, 0)
    return abs(ix - b.x) + abs(iy - b.y) + 1.5 * (abs(ox - bx) + abs(oy - by))
  end, nil, 2)
  if not P then return false, "no room for boilers" end
  local px, py, pw, ph = P:rect(-2, B.STEAM_TOP, 9, B.STEAM_H)
  for x = px, px + pw - 1 do for y = py, py + ph - 1 do col.occ[k2(x, y)] = nil end end
  local head, block = B.steam_head(P), B.steam_module(P, 0)
  E.claim(col, head); E.claim(col, block)
  local heat = {{-2, 0}, {-3, 0}, {-2, -2}, {-3, -2}, {7, 0}, {8, 0}}
  for _, q in ipairs(heat) do local k = k2(P:tile(q[1], q[2])); col.occ[k] = col.occ[k] or "heat" end
  local function open_heat(a, c) for _, q in ipairs{{a, c}, {a < 0 and a - 1 or a + 1, c}} do local k = k2(P:tile(q[1], q[2])); if col.occ[k] == "heat" then col.occ[k] = nil end end return P:tile(a, c) end
  -- the towers and the belts that bring their fruit; the side the fruit leaves on is the one with the shortest way
  local fruit = {}
  for _, q in ipairs{{a, "yumako", {-8, 5}, SO, "yumako-seed"}, {b, "jellynut", {-8, 7}, N, "jellynut-seed"}} do
    local c, n, goal, gd, seed = q[1], q[2], q[3], q[4], q[5]
    local gx, gy = F:tile(goal[1], goal[2])
    way(n)
    local past
    if n == "jellynut" then
      -- from the boilers on to the river, then from the tower to the boilers
      local ox, oy = open_heat(7, 0)
      past = D.run_belt(col, "jellynut on", ox, oy, h(P, EA), gx, gy, h(F, gd))
      if not past then return false, "jellynut on" end
      gx, gy = open_heat(-2, 0)
    end
    local best
    for rot = 0, 3 do
      local e, sx, sy, sd = tower(col, c, rot, seed, n)
      local free = E.free(col, e) and T.clear(sx, sy, 1, 1) and not col.occ[k2(sx, sy)]
      for _, x in ipairs(e) do if x.n ~= "agricultural-tower" then free = free and T.clear(floor(x.x), floor(x.y), 1, 1) end end
      if free then
        local v = abs(sx + 6 * R.DX[sd] - gx) + abs(sy + 6 * R.DY[sd] - gy)
        if not best or v < best.v then best = {v = v, e = e, sx = sx, sy = sy, sd = sd} end
      end
    end
    if not best then return false, "no place for the " .. n .. " tower" end
    if col.cfg.gleba_farms == true then
      local t = best.e[1]
      col.grove[n] = {x = floor(t.x), y = floor(t.y), n = c.n}
    end
    E.claim(col, best.e)
    local run = D.run_belt(col, n, best.sx, best.sy, best.sd, gx, gy, past and h(P, EA) or h(F, gd))
    if not run then return false, n .. " run" end
    fruit[n] = {e = best.e, run = run, past = past, seed = seed, c = c}
  end
  way("water")
  local wx, wy = F:tile(local_fuel and 21 or 16, 5)

  -- Power first: boilers beside the landing site, lit with nuts from the wild trees. Samples teach what can be built here; the engineer gathers while
  -- robots build.
  E.add(col, {kind = "sample", ents = {}, extra = {["iron-ore"] = 1}})
  local hx, hy = open_heat(-2, -2)
  local taps = {}
  local ok, why = C.pump(col, "boiler-water", hx, hy)
  if not ok then return false, why end
  for _, e in ipairs(why) do taps[#taps + 1] = e end
  E.emit(col, "boilers", head, {size = 40})
  local lit = E.emit(col, "boilers", block, {size = 60})
  for _, e in ipairs(block) do if e.n == "boiler" then E.add(col, {kind = "feed", ents = {}, extra = {jellynut = 25}, loads = {{n = "jellynut", q = 25, at = "boiler", x = e.x, y = e.y}}, deps = {[lit.id] = true}}) end end
  C.robots(col, 30, 20)
  C.fields(col, 1)
  E.add(col, {kind = "sample", ents = {}, extra = {yumako = 50}}); E.add(col, {kind = "sample", ents = {}, extra = {["copper-ore"] = 1}})
  -- a sack of spoilage before the hunt for eggs, which do not keep; ten nutrients by hand teach how biochambers are made
  local larder = E.add(col, {kind = "larder", ents = {}, extra = {spoilage = 500}})
  local first = E.add(col, {kind = "larder", ents = {}, extra = {nutrients = 10}, deps = {[larder.id] = true}})
  E.emit(col, "river-belt", o.belts, {nowire = true, size = 60})
  E.emit(col, "river", o.small, {size = 40})
  ok, why = C.pump(col, "water", wx, wy)
  if not ok then return false, why end
  for _, l in ipairs{why, o.pipes} do for _, e in ipairs(l) do taps[#taps + 1] = e end end
  E.emit(col, "river-pipe", o.pipes, {nowire = true})
  -- a rocket lifts a hundred slabs of concrete, but bricks for a thousand
  local mix, n0 = {}, #col.queue
  for _ = 1, 2 do mix[#mix + 1] = D.sip(col, taps, "concrete", {["stone-brick"] = 100}) end
  for _, e in ipairs(mix) do
    local u, q = E.emit(col, "concrete", e), ceil(110 / #mix)
    E.add(col, {kind = "feed", ents = {}, extra = {["iron-ore"] = q}, loads = {{n = "iron-ore", q = q, at = e[3].n, x = e[3].x, y = e[3].y}}, deps = {[u.id] = true}})
    col.cast = {concrete = {["stone-brick"] = 0.5}}
  end
  -- it takes the longest of all, so it begins as soon as there is power
  local at = 1
  for i = 1, n0 do if col.units[col.queue[i]].kind == "solar" or col.units[col.queue[i]].kind == "boiler-water" then at = i + 1 end end
  for i = n0 + 1, #col.queue do table.insert(col.queue, at + i - n0 - 1, table.remove(col.queue, i)) end
  E.log{event = "gleba", mixers = #mix}
  for _, n in ipairs{"yumako", "jellynut"} do
    E.emit(col, n .. "-belt", fruit[n].run, {nowire = true, size = 40})
    if fruit[n].past then E.emit(col, n .. "-belt", fruit[n].past, {nowire = true, size = 40}) end
    E.emit(col, n, fruit[n].e)
  end
  for _, t in ipairs(o.towers) do E.add(col, {kind = "river", ents = {t}, frame = "p0"}) end
  col.at, col.up = {}, {}
  local starter = Breeder.plan(col, first, o)
  -- Every chamber is made with an egg. Three of them can do without the others, and the third one lays: four eggs from nests are enough, and the rest are our own. (Ten were asked for:
  -- one colony laid two hundred and forty while its last chamber waited forty thousand ticks for one from a nest, another found no more nests and never delivered a pack.)
  local late = {}
  for i, k in ipairs{"food", "mash", "egg1", "jelly", "flux", "rich", "egg2", "science"} do
    local c = o.C[k]
    col.at[k] = {n = c.n, x = c.x, y = c.y}
    local u = E.add(col, {kind = "chamber", ents = {c}, frame = "p0", deps = {[first.id] = true}, late = i > 3 or nil})
    if u.late then late[#late + 1] = u end
    col.up[u.id] = k
  end
  for _, e in ipairs(o.small) do if e.role and e.role:find("^hamper") then col.at[e.role] = {n = e.n, x = e.x, y = e.y} end end
  -- the rest of the sack goes where the spoonful is made
  local rot; for _, e in ipairs(o.small) do if e.role == "rot" then rot = e end end
  local sack = E.add(col, {kind = "larder", ents = {}, extra = {spoilage = 300}, loads = {{n = "spoilage", q = 300, at = rot.n, x = rot.x, y = rot.y}}, deps = {[first.id] = true}})
  local lit = G.light(col, 250)
  -- (the second egg chamber picks its first egg from the river)
  local deps = {[lit.id] = true}
  for id, k in pairs(col.up) do if k == "egg1" then deps[id] = true end end
  local laid = E.add(col, {kind = "feed", ents = {}, extra = {["pentapod-egg"] = 1}, loads = {{n = "pentapod-egg", q = 1, at = o.C.egg1.n, x = o.C.egg1.x, y = o.C.egg1.y}}, deps = deps})
  for _, u in ipairs(late) do u.deps[laid.id] = true end
  if starter then
    starter.light, starter.laid, starter.rot, starter.materials = lit, laid, sack, G.MADE.biochamber
    for _, u in ipairs(late) do u.deps[lit.id] = true end
  end
  if local_fuel and o.C.jelly_fuel then
    local sci_id
    for id, k in pairs(col.up) do if k == "science" then sci_id = id end end
    local fdeps = sci_id and {[sci_id] = true} or {}
    col.jelly_fuel_d = o.C.jelly_fuel.d
    local n0 = #col.units
    E.add(col, {kind = "chamber", ents = {o.C.jelly_fuel}, frame = "p0", deps = fdeps, late = true})
    E.emit(col, "jelly-fuel", o.fuel_parts, {nowire = true})
    for i = n0 + 1, #col.units do col.units[i].aside = true end
  end
  C.silo(col)
  local got, n0 = {}, #col.units
  for _, n in ipairs{"yumako", "jellynut"} do
    local s = second(col, fruit[n].c, fruit[n].run, fruit[n].seed, n)
    if s then
      got[n] = s.n
      E.emit(col, n .. "-belt", s.run, {nowire = true, size = 40})
      E.emit(col, n, s.e)
    end
  end
  for i = n0 + 1, #col.units do col.units[i].aside = true end
  col.towers_two = got.yumako and got.jellynut and true or nil
  E.log{event = "gleba", step = "second towers", yumako = got.yumako, jellynut = got.jellynut, units = #col.units - n0}
  return true
end
C.PLANET.gleba = G
return G
