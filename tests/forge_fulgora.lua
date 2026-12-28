-- Path: tests/forge_fulgora.lua | Purpose: Check belt continuity, overflow return, fluid access and lightning margin through every rotation.
script = {register_metatable = function() end}
for _, name in ipairs{"design", "router", "terrain", "engine"} do package.loaded[name] = {} end
package.loaded.colony = {PLANET = {}}
local frame = require("frame")
local F = require("fulgora")
-- When both lines fit, a longer belt must keep the mine and its second feed.
do
  local short, long = {drills = 9}, {drills = 9}
  assert(F.choose_line(short, long) == short)
  short.drills, long.drills = 10, 10
  assert(F.choose_line(short, long) == long)
  short.drills = 11
  assert(F.choose_line(short, long) == short)
  short.drills, short.aux = 10, {}
  assert(F.choose_line(short, long) == short)
  assert(F.choose_line(nil, long) == long and F.choose_line(short, nil) == short)
end
local floor = math.floor
local vectors = {[0] = {0, -1}, [4] = {1, 0}, [8] = {0, 1}, [12] = {-1, 0}}
local size = {recycler = {2, 4}, ["chemical-plant"] = {3, 3}, ["assembling-machine-2"] = {3, 3}, ["electromagnetic-plant"] = {4, 4}}
local function key(x, y) return floor(x) * 4096 + floor(y) end

local function check(rot, count, belt_name)
  local G = frame(nil, 17, -26, rot)
  local tail = belt_name and F.LONG or F.TAIL
  local all, groups, fluids = F.line(G, count, 3, nil, nil, tail, belt_name)
  local occ, out, drains = {}, {}, {}
  for _, e in ipairs(all) do
    local s = size[e.n] or {1, 1}
    local w, h = s[1], s[2]
    if e.d == 4 or e.d == 12 then w, h = h, w end
    for x = e.x - w / 2, e.x + w / 2 - 1 do for y = e.y - h / 2, e.y + h / 2 - 1 do
      assert(x == floor(x) and y == floor(y) and not occ[key(x, y)], e.n)
      occ[key(x, y)] = e
    end end
  end
  for _, e in ipairs(all) do
    local d = vectors[e.d]
    if e.n == "fast-inserter" then
      local a, b = occ[key(e.x + d[1], e.y + d[2])], occ[key(e.x - d[1], e.y - d[2])]
      assert(a and b, "unreachable arm")
      if not e.filter then
        out[a] = b
        if (a.n == "transport-belt" or a.n == "fast-transport-belt") and b.n == "steel-chest" then drains[a] = true end
      end
    elseif e.n == "transport-belt" or e.n == "fast-transport-belt" then
      out[e] = occ[key(e.x + d[1], e.y + d[2])] or out[e]
    elseif e.n == "recycler" then
      out[e] = assert(occ[key(e.x + 2.3 * d[1]+.35 * d[2], e.y + 2.3 * d[2]-.35 * d[1])])
    end
  end
  for _, name in ipairs{"scrap", "recover"} do
    for _, e in ipairs(groups[name]) do
      local seen, p = {}, e
      while not drains[p] do
        assert(p and not seen[p], "overflow never reaches a drain")
        seen[p], p = true, out[p]
      end
    end
  end
  -- Keep the main mixed belt straight (no side-loading chicane before recover join) so recover always merges into an empty south lane.
  if rot == 0 then
    local top = 1e9
    for _, e in ipairs(groups.drain) do if e.role and e.role:find("^in") then top = math.min(top, e.x) end end
    for _, e in ipairs(all) do
      if (e.n == "transport-belt" or e.n == "fast-transport-belt") and e.y == -25.5 then
        assert(e.d == 4, "mixed belt must stay straight to keep recover lane unobstructed")
      end
      if e.n == "fast-inserter" and e.filter and e.x >= top and (occ[key(e.x, e.y + vectors[e.d][2])].n == "transport-belt" or occ[key(e.x, e.y + vectors[e.d][2])].n == "fast-transport-belt") and vectors[e.d][1] == 0 then
        assert(e.filter == "iron-plate" or e.filter == "battery", e.filter .. " is taken below an overflow arm")
      end
    end
  end
  local n = 0
  for _, e in ipairs(groups.drain) do
    if e.n == "recycler" then
      n = n + 1
      local p = out[e]
      assert(p.n == "steel-chest")
      for _ = 1, 4 do p = assert(out[p]) end
      assert(p == e, "recycler does not return to its own input")
    end
  end
  assert(n == 3 + tail - 1 and #groups.scrap == count and #groups.plants == 5)
  for fluid, mouths in pairs(fluids) do for _, p in ipairs(mouths) do
    assert(not occ[key(p[1], p[2])], fluid)
    local d = vectors[(p[3] - 1) * 4]
    assert(occ[key(p[1] - d[1], p[2] - d[2])].process, fluid)
  end end
end
for i = 0, 3 do check(i, 4); check(i, 6); check(i, 10, "fast-transport-belt") end
assert(F.covers({x = 0, y = 0}, {x = 10, y = 0}, 8, 8))
assert(not F.covers({x = 0, y = 0}, {x = 11, y = 0}, 8, 8))

-- The return belt for perishable packs can join either secondary feed in either lab row.
local B = require("blocks")
for rot = 0, 3 do for k = 1, 2 do
  local g = frame(nil, 17, -26, rot)
  local end_tile = B.lab_feed(g, 8, k)[2]
  local parts = B.lab_drain(g, 8, k)
  local arm, bin = parts[1], parts[2]
  local v, reach = vectors[arm.d], arm.n == "long-handed-inserter" and 2 or 1
  assert(arm.filter == "spoilage" and bin.n == "steel-chest")
  assert(arm.x + v[1]*reach == end_tile.x and arm.y + v[2]*reach == end_tile.y)
  assert(arm.x - v[1]*reach == bin.x and arm.y - v[2]*reach == bin.y)
end end

-- A full landing pad can still take compatible partial stacks. Evict surplus only if freight needs new slots.
defines = {inventory = {}}
package.loaded.colony = nil
for _, n in ipairs{"hand", "fleet", "manifest", "handoff"} do package.loaded[n] = {} end
local C = require("colony")
prototypes = {item = {drill = {stack_size = 50}, brick = {stack_size = 100}}}
local free = 0
local pad = {get_item_count = function(n) return n == "drill" and 42 or 0 end, count_empty_stacks = function() return free end}
assert(not C.needs_room(pad, {}) and not C.needs_room(pad, {drill = 8}))
assert(C.needs_room(pad, {drill = 9}) and C.needs_room(pad, {brick = 1}))
free = 1
assert(not C.needs_room(pad, {drill = 8, brick = 100}) and C.needs_room(pad, {drill = 9, brick = 100}))
-- A base of more stacks than the pad has: one of everything, what the next piece takes in full, and of the bulk what fits.
do
  prototypes.item.exchanger, prototypes.item.pipe = {stack_size = 50}, {stack_size = 50}
  local inside = setmetatable({get_contents = function() return {{name = "ice", count = 1}} end}, {__len = function() return 20 end})
  prototypes.item.ice = {stack_size = 50}
  local few = {{"brick", 300}, {"exchanger", 1}}; assert(C.fitting(few, inside, {}) == few, "all of it fits")
  local got, n = {}, 0
  for _, q in ipairs(C.fitting({{"brick", 2000}, {"drill", 3}, {"exchanger", 1}, {"pipe", 800}}, inside, {pipe = 300})) do got[q[1]] = q[2]; n = n + math.ceil(q[2] / prototypes.item[q[1]].stack_size) end
  assert(got.exchanger == 1 and got.drill == 3 and got.pipe >= 300 and got.brick >= 300 and n == 15, n)
end
-- Before the first robots fly, nothing is thrown out: the roboports themselves would be lost in the pad's trash.
local function net(bots, chests) return {valid = true, all_logistic_robots = bots, storages = chests} end
assert(not C.can_clear(nil) and not C.can_clear(net(0, {1})) and not C.can_clear(net(5, {})) and C.can_clear(net(5, {1})))
-- Modules are asked for once, when a rocket is in the making and all three machines stand.
do
  local E, asked = package.loaded.engine, nil
  local fast
  E.modules = function(_, kind, list, item) if kind == "haste" then fast = {n = #list, item = item, what = list[1].process} else asked = {n = #list, item = item} end end
  E.force = function() return {technologies = {recycling = {researched = true}}, recipes = setmetatable({}, {__index = function() return {enabled = true} end})} end
  local lock = true
  package.loaded.tech.locked = function() return lock end
  local function m(p, there) return {process = p, e = there and {valid = true, get_recipe = function() return p end} or nil} end
  local col = {role = {}, sinks = 0, silo = {valid = true, rocket_parts = 1},
    process = {m("holmium-solution", true), m("holmium-plate", true), m("electromagnetic-science-pack"), m("electrolyte", true)}}
  local function tend() asked = nil; F.tend(col); return asked end
  assert(not tend(), "nobody knows them yet"); lock = false
  assert(not tend(), "the plant for packs does not stand yet")
  col.process[3] = m("electromagnetic-science-pack", true); col.silo.rocket_parts = 0
  assert(not tend(), "the rocket comes first"); col.silo.rocket_parts = 1
  local q = tend(); assert(q and q.n == 3 and q.item == "productivity-module")
  assert(not tend(), "once")
  -- The one machine that makes the accumulators gets speed, on its own account.
  assert(not fast, "there is none yet")
  col.process[5] = m("accumulator"); tend(); assert(not fast, "it does not stand yet")
  col.process[5] = m("accumulator", true); assert(not tend() and fast.n == 1 and fast.item == "speed-module" and fast.what == "accumulator")
  fast = nil; tend(); assert(not fast, "once")
  -- Once EM packs flow and tier-2 modules are unlocked, Fulgora upgrades to T2 modules across the mature chain (including electrolyte)
  -- and adds speed-module-2 to live scrap drills and drain/recover recyclers once the accumulator bank stands.
  local scrap_mod
  local orig_modules = E.modules
  E.modules = function(c, kind, list, item)
    if kind == "scrap-speed" then scrap_mod = {n = #list, item = item} else orig_modules(c, kind, list, item) end
  end
  col.units = {
    {kind = "scrap-mine", done = true, ents = {
      {n = "electric-mining-drill", e = {valid = true, status = 2}},
      {n = "electric-mining-drill", e = {valid = true, status = 1}}, -- dry drill skipped
    }},
    {kind = "drain", done = true, ents = {{n = "recycler", e = {valid = true}}}},
    {kind = "recover", done = true, ents = {{n = "recycler", e = {valid = true}}}},
  }
  defines = {entity_status = {no_minable_resources = 1, working = 2}}
  col.role["electromagnetic-science-pack"] = {valid = true, products_finished = 25}
  -- Imports can supplement a slow local bank without declaring the bank complete.
  local filter
  col.role.bank_export = {valid = true, set_filter = function(_, n) filter = n end}
  local bank = {kind = "bank", here = true, ents = {}}
  col.units[#col.units + 1] = bank
  game, col.landed = {tick = 145301}, 1000
  local premature = tend()
  assert(not bank.here, "home may send missing accumulators after the allowance")
  assert(not premature and not scrap_mod and not fast, "defer upgrades until the bank stands")
  assert(not tend() and filter == "accumulator", "the local machine keeps supplying the bank alongside imports")
  bank.done = true
  local q2 = tend()
  assert(filter == nil, "leave every accumulator for science when the bank is complete")
  assert(q2 and q2.n == 4 and q2.item == "productivity-module-2", "tier-2 prod upgrade once mature")
  assert(fast and fast.n == 1 and fast.item == "speed-module-2", "tier-2 speed upgrade once mature")
  assert(scrap_mod and scrap_mod.n == 3 and scrap_mod.item == "speed-module", "simple modules on live drills + drain/recover recyclers: home has them long before the better ones")
  scrap_mod = nil; tend(); assert(not scrap_mod, "each drill/recycler upgraded once per tier")
  storage = storage or {}; storage.F = {stock_seen = {["processing-unit"] = 1200}}   -- (only out of a full chest at home)
  col.role["electromagnetic-science-pack"].products_finished = 600; tend()
  assert(scrap_mod and scrap_mod.n == 3 and scrap_mod.item == "speed-module-2", "the better ones once a thousand packs are made")
  -- On the wide line the plants that everything waits for hold a speed module among the others.
  local got = {}
  E.modules = function(_, kind, list, item, _, upto) for _, e in ipairs(list) do if e.process then got[e.process] = got[e.process] or {}; got[e.process][item] = upto and upto(e) or 0 end end end
  col.red_belt, col.cfg, col.yield = true, {}, 1; tend()
  local pack = got["electromagnetic-science-pack"]
  assert(pack["productivity-module-2"] == 4 and pack["speed-module-2"] == 1)
  assert(got["holmium-solution"]["productivity-module-2"] == 1 and got["holmium-solution"]["speed-module-2"] == 2, "three slots")
  assert(got["holmium-plate"]["productivity-module-2"] >= 5 and not got["holmium-plate"]["speed-module-2"], "the others keep theirs")
  E.modules, col.red_belt = orig_modules, nil
end
-- Look for more scrap once at most half of the original drill count still has resources.
do
  local T, E = package.loaded.terrain, package.loaded.engine
  local surveys, logs = 0, {}
  T.survey = function() surveys = surveys + 1 end
  E.surface = function() return {} end
  E.log = function(e) logs[#logs + 1] = e end
  defines = {entity_status = {no_minable_resources = 1, working = 2}}
  game = {tick = 100000}
  local lock = package.loaded.tech.locked; package.loaded.tech.locked = function() return true end
  local function look(live, dry, open, red, bonus)
    surveys, logs = 0, {}
    local e = {}
    for i = 1, live + dry do e[i] = {n = "electric-mining-drill", e = {valid = true, status = i <= live and 2 or 1, speed_bonus = bonus}} end
    local col = {role = {}, sinks = 0, process = {}, queue = {}, active = {}, drills = 12, red_belt = red, units = {{kind = "scrap-mine", ents = e}}}
    for _, u in ipairs(open or {}) do col.units[#col.units + 1] = u; col.queue[#col.queue + 1] = #col.units end
    F.tend(col)
    return surveys > 0, col
  end
  assert(not look(12, 0) and not look(7, 5), "more than half of the drills still have scrap")
  assert(look(6, 6), "survey at exactly half capacity")
  -- Modules and accumulators on their way from home do not keep a dry strip waiting; works and strips under construction do.
  local mods, cells, belts = {kind = "scrap-speed", mods = {}, ents = {}}, {kind = "bank", ents = {}}, {kind = "scrap-belt", ents = {}}
  assert(look(5, 7, {mods, cells}) and not look(5, 7, {mods, belts}), "only what is built on the ground counts")
  -- The wide line takes twenty-five a second: ten bare drills do not fill it, ten with modules and mining studies do.
  assert(look(10, 0, nil, true) and not look(10, 2, nil, true, 1.6), "drawn before the line runs short")
  local found, col = look(5, 7)
  assert(found and not col.no_strip and #logs == 0 and col.scrap_check == game.tick + 36000, "nothing near by: what is left goes on")
  found, col = look(0, 12)
  assert(found and col.no_strip and logs[1].why == "no local strip", "and nothing at all is said once")
  package.loaded.tech.locked = lock
end
-- The workshop makes rods once its plants are done and nobody is there to make them by hand.
do
  prototypes = {recipe = {["electromagnetic-plant"] = {ingredients = {{name = "holmium-plate", amount = 150}, {name = "steel-plate", amount = 50}, {name = "processing-unit", amount = 50}, {name = "refined-concrete", amount = 50}}},
    ["lightning-rod"] = {ingredients = {{name = "copper-cable", amount = 12}, {name = "steel-plate", amount = 8}, {name = "stone-brick", amount = 4}}}}}
  local recipe, slots = "electromagnetic-plant", {}
  local sec = {filters_count = 4, set_slot = function(i, v) slots[i] = {v.value.name, v.min} end, clear_slot = function(i) slots[i] = nil end}
  local shop = {valid = true, products_finished = 4, crafting_progress = 0, get_recipe = function() return {name = recipe} end, set_recipe = function(n) recipe = n end,
    get_item_count = function() return 0 end, get_output_inventory = function() return {get_item_count = function() return 0 end} end}
  local col = {role = {["electromagnetic-plant"] = shop, kit = {valid = true, get_requester_point = function() return {sections = {sec}} end}}, sinks = 0, process = {}, plants = 4, yield = true,
    vault = {valid = false}, hand = {away = nil}, by_hand = {{item = "lightning-rod", n = 1}, {item = "lightning-rod", n = 1}}}
  F.tend(col); assert(recipe == "electromagnetic-plant", "the engineer is there")
  col.hand.away, shop.products_finished = true, 3; F.tend(col); assert(recipe == "electromagnetic-plant", "plants first")
  shop.products_finished = 4; F.tend(col)
  assert(recipe == "lightning-rod" and slots[1][1] == "copper-cable" and slots[1][2] == 12 and slots[3][2] == 4 and not slots[4], "all that one rod takes and nothing of the plants")
  col.by_hand = {}; F.tend(col); assert(next(slots) == nil, "no more than are wanted")
end
print("ok")
