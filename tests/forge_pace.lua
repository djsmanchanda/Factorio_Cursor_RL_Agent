-- Path: tests/forge_pace.lua | Purpose: The rows that set the pace of utility science are raised when they never rest, whatever else is being built.
defines, storage, game = {inventory = {}, entity_status = {working = 1, low_power = 2, no_ingredients = 3}}, {}, {tick = 600}
prototypes = {entity = {}, recipe = {}}
local locked, log, mods, power = {}, nil, {}, 0
package.loaded.tech = {locked = function(n) return locked[n] or false end}
package.loaded.engine = {LATER = 9, reorder = function() end, surface = function() return {find_entity = function(_, p) return p[1] < 9 and {valid = true, status = 1} or {valid = true, status = 0, name = "x", get_inventory = function() end} end} end,
  log = function(e) log = e end, modules = function(st, kind, list, item) mods[#mods + 1] = {n = #list, item = item}; st.units[#st.units + 1] = {kind = kind, ents = {}} end,
  upgrade = function(st, kind) st.units[#st.units + 1] = {kind = kind, ents = {}} end}
local G = require("grow")
local function row(x) return {key = "", kind = "c-structure", work = {{n = "assembling-machine-2", x = x, y = 0, recipe = nil}}, arms = {}, belts = {}, step = 0, busy = 0, miss = {}} end
local a = row(1); a.key = "c-structure/low-density-structure"
local st = {cfg = {upgrade = true, plan_every = 60, grow_blend = 1, grow_busy = 0.85, grow_every = 1e9}, t0 = 0, lab_up = true, hand = {}, crew_up = true, miles = {utility = 1}, queue = {1}, active = {}, learnt = 1,
  units = {{kind = "belt", ents = {}}}, stock_seen = {["advanced-circuit"] = 100, ["processing-unit"] = 300, ["low-density-structure"] = 300, ["rocket-fuel"] = 300}, areas = {[a.key] = a}}
a.work[1].recipe = "low-density-structure"
st.areas["c-structure"] = row(1)
prototypes.recipe["low-density-structure"] = {ingredients = {}}
locked["productivity-module"] = true
local function tick(t) game.tick, log, mods = t, nil, {}; G.tick(st, function() end, function() power = power + 1 end) end
tick(600)
assert(log and log.pace and mods[1].item == "speed-module" and power == 1, "it never rests, and something is being built")
tick(1200); assert(not log, "a while between two steps")
locked["automation-3"] = true
tick(9000); assert(not log, "no better machine is known")
locked["automation-3"] = nil
tick(9600); assert(log and log.step == "assemblers", "then the better machine")
-- The second kind of modules takes processing units, and those are for the rockets until the last inner planet is settled.
storage.F, st.cfg.planets = st, {"vulcanus", "gleba", "aquilo"}
local function third(trips) st.trips, a.step, a.busy, a.full, st.pace_t = trips, 2, 1, nil, nil; tick(game.tick + 7200); return mods[1] and mods[1].item end
local down = {col = {landed = 1}, world = "vulcanus"}
assert(third({down, {world = "gleba", step = "find"}, {world = "aquilo", step = "find"}}) ~= "speed-module-2", "Gleba is still to come")
assert(third({down, {world = "gleba", step = "run", col = {landed = 5}}, {world = "aquilo", step = "find"}}) == "speed-module-2")
storage.F, st.cfg.planets, st.trips = nil, nil, nil
st.cfg.pace = false; a.step = 0; tick(30000); assert(not log, "switched off")
-- Both ends of a tunnel are ordered together, one without its other end comes last.
do
  local function end_(id, far) local e = {valid = true, unit_number = id}; e.underground_belt_neighbour = far and {unit_number = far}; return {n = "underground-belt", id = id, ent = {e = e}} end
  local b = {n = "transport-belt"}
  local plain, dives = G.couples({end_(1, 4), b, end_(2, 9), end_(3, 5), end_(4, 1), b, end_(5, 3)})
  assert(#plain == 2 and #dives == 5)
  local ids = {}; for i, r in ipairs(dives) do ids[i] = r.id end
  assert(table.concat(ids, ",") == "1,4,3,5,2")
end
-- What rockets are made of: when home has none, whatever holds its row back is raised, up to the mines. The rows of the first bus have no part in it.
do
  local function add(key, kind, makes, busy, miss, n, recipe)
    local r = row(1); r.key, r.kind, r.makes, r.busy, r.miss = key, kind, makes, busy, miss or {}
    r.work = {{n = n or "assembling-machine-2", x = 20, y = 0, recipe = recipe}}
    if recipe then prototypes.recipe[recipe] = {ingredients = {}}; st.areas[kind] = st.areas[kind] or row(1); st.areas[kind].work = {} end
    st.areas[key] = r
    return r
  end
  local old = st.areas
  st.areas, st.cfg.pace, st.cfg.grow_blend, st.cfg.planets = {}, nil, 0, {"vulcanus"}
  local chip = add("c-processing/processing-unit", "c-processing", "processing-unit", 0.5, {["advanced-circuit"] = 0.5}, "assembling-machine-3", "processing-unit")
  chip.full = true
  local first = add("advanced/advanced-circuit", "advanced", "advanced-circuit", 0.99, nil, nil, "advanced-circuit")
  local red = add("c-advanced/advanced-circuit", "c-advanced", "advanced-circuit", 0.7, {["electronic-circuit"] = 0.3}, nil, "advanced-circuit")
  local green = add("c-circuit/electronic-circuit", "c-circuit", "electronic-circuit", 0.6, {["iron-plate"] = 0.4}, nil, "electronic-circuit")
  local rest = add("c-iron1-smelt", "c-iron1-smelt", "iron-plate", 0.99, nil, "electric-furnace")
  local smelt = add("c-iron3-smelt", "c-iron3-smelt", "iron-plate", 0.8, {["ore c-iron3"] = 0.2}, "electric-furnace")
  local mine = add("c-iron3-mine", "c-iron3-mine", "ore c-iron3", 0.98, nil, "electric-mining-drill")
  st.designs = {{demand = {lanes = {}}, rows = {{key = "c-circuit", drawn = 5, row = {inp = {A = {id = "iron-plate@8,0", lines = {{key = "c-iron3"}}}}}}}}}
  st.trips, st.stock_seen["processing-unit"] = {{world = "vulcanus", step = "fly"}}, 0
  local function go() log = nil; tick(game.tick + 7200); return log end
  st.cfg.raise_early = false; assert(not go(), "the inner planets come first"); st.cfg.raise_early = nil
  st.trips[1] = {world = "vulcanus", step = "run", col = {landed = 1}}
  st.stock_seen["processing-unit"], st.stock_seen["low-density-structure"], st.stock_seen["rocket-fuel"] = 300, 300, 300
  assert(not go(), "there are some")
  st.stock_seen["processing-unit"] = 0
  assert(go() and log.area == mine.key and log.part == "processing-unit" and log.step == "modules")
  assert(first.step == 0 and rest.step == 0)
  assert(go() and log.area == smelt.key, "then the furnaces")
  assert(go() and log.area == green.key and log.step == "modules", "the mine has just been raised, and what it feeds counts again")
  mine.busy, green.busy, green.step, red.busy, red.step, smelt.step = 0.98, 0.6, 2, 0.7, 2, 1
  assert(not go() and mine.step == 1, "no modules of the second kind for this")
  -- The packs that Aquilo takes by the thousand: the same search from their rows, unless those rest because nobody takes any.
  st.areas = {}
  local util = add("c-utility/utility-science-pack", "c-utility", "utility-science-pack", 0.3, {["flying-robot-frame"] = 0.7}, "assembling-machine-3", "utility-science-pack")
  local frame = add("c-frame/flying-robot-frame", "c-frame", "flying-robot-frame", 0.3, {battery = 0.7}, "assembling-machine-3", "flying-robot-frame")
  local cell = add("c-battery/battery", "c-battery", "battery", 0.99, nil, "chemical-plant", "battery")
  st.stock_seen["processing-unit"], st.stock_seen["low-density-structure"], st.stock_seen["rocket-fuel"] = 300, 300, 300
  assert(go() and log.area == cell.key and log.part == "utility-science-pack" and util.step == 0 and frame.step == 0)
  cell.busy, cell.step, util.miss = 0.99, 0, {}
  assert(not go(), "full outlets")
  -- A row full of productivity modules that never rests gets speed into half of its slots, once.
  st.areas = {}
  locked["productivity-module"] = nil
  local frames = add("c-structure/low-density-structure", "c-structure", "low-density-structure", 0.99, nil, "assembling-machine-3", "low-density-structure")
  frames.step, st.stock_seen["low-density-structure"] = 2, 0
  assert(go() and log.area == frames.key and log.step == "half for speed" and mods[#mods].item == "speed-module" and frames.mixed)
  frames.busy = 0.99; assert(not go())
  locked["productivity-module"] = true
  st.areas, st.designs, st.trips, st.cfg.grow_blend, st.cfg.planets = old, nil, nil, 1, nil
end
-- A row behind a piece that was put off for later is learnt all the same, and that piece as soon as it stands. Fuel for rockets is raised as soon as there is a silo.
st.cfg.pace, st.miles, st.silo, st.pace_t, a.full = nil, {}, {valid = true}, nil, true
prototypes.recipe["rocket-fuel"] = {ingredients = {}, products = {{name = "rocket-fuel"}}}
local burn, open_ = {kind = "burn", stage = 9, ents = {}}, {kind = "c-other", ents = {}}
local fuel = {kind = "c-rocketfuel", done = 1, ents = {{n = "assembling-machine-2", x = 2, y = 0, recipe = "rocket-fuel"}}}
st.units, st.learnt, st.learn_late = {{kind = "belt", ents = {}, done = 1}, burn, fuel, open_, {kind = "c-last", done = 1, ents = {}}}, 1, nil
tick(60000)
assert(st.areas["c-rocketfuel/rocket-fuel"] and log and log.area == "c-rocketfuel/rocket-fuel" and log.pace, "its row waits behind steam modules nobody has time for")
assert(st.learnt == 3 and #st.learn_late == 1, "what is being built now is still waited for")
burn.done, open_.done = 1, 1; tick(60600)
assert(st.learnt >= 5 and #st.learn_late == 0 and st.areas.burn)

-- Regressions: learn() skips past a deferred unit; c-rocketfuel/rocket-fuel gets prod modules and pace;
-- Prod1 -> Prod2 swap works even when module inventory is full of Prod1.
prototypes.entity["lab"] = {module_inventory_size = 2}
prototypes.entity["assembling-machine-2"] = {module_inventory_size = 2}
local function fake_mod_ent(p1, p2, can_ins)
  local inv = {
    get_item_count = function(n) return n == "productivity-module" and p1 or n == "productivity-module-2" and p2 or 0 end,
    can_insert = function() return can_ins end,
  }
  setmetatable(inv, {__len = function() return 2 end})
  return {valid = true, status = 1, position = {x = 0, y = 0}, get_inventory = function() end, get_module_inventory = function() return inv end}
end
local fuel_e = fake_mod_ent(0, 0, true)
fuel_e.status = 3 -- idle so pace() does not race prods() on the same tick
local lab_e = fake_mod_ent(2, 0, false) -- full of Prod1: can_insert returns false, yet Prod2 upgrade must still trigger
package.loaded.engine.surface = function()
  return {
    find_entity = function(_, p) return p[1] == 20 and fuel_e or lab_e end,
    find_entities_filtered = function() return {} end,
  }
end
local st2 = {
  cfg = {upgrade = true, plan_every = 60, grow_blend = 1, grow_busy = 0.85, grow_every = 1e9, planets = {"vulcanus", "gleba", "aquilo"}},
  t0 = 0, lab_up = true, hand = {}, crew_up = true, miles = {utility = 1},
  silo = {valid = true}, queue = {}, active = {}, learnt = 0,
  trips = {{world = "vulcanus", col = {landed = 1}}, {world = "gleba", col = {landed = 2}}, {world = "aquilo", step = "find"}},
  units = {
    {kind = "deferred", stage = 9, done = nil, ents = {}},
    {kind = "c-rocketfuel", done = 100, ents = {{n = "assembling-machine-2", x = 20, y = 0, recipe = "rocket-fuel", e = fuel_e}}},
    {kind = "lab", done = 100, ents = {{n = "lab", x = 1, y = 0, e = lab_e}}},
  },
  stock_seen = {["advanced-circuit"] = 200, ["processing-unit"] = 300, ["low-density-structure"] = 300, ["rocket-fuel"] = 300},
  areas = {},
}
storage.F = st2
locked["productivity-module"], locked["productivity-module-2"] = nil, nil
game.tick, log, mods = 72000, nil, {}
G.tick(st2, function() end, function() end)
assert(st2.areas["c-rocketfuel/rocket-fuel"], "learn() must not stall behind an earlier deferred unit")
assert(log and log.area == "lab" and log.step == "productivity-module-2", "full Prod1 labs must upgrade to Prod2")
-- Once labs hold Prod2, c-rocketfuel/rocket-fuel receives Prod2 as well
lab_e = fake_mod_ent(0, 2, false)
st2.units[3].ents[1].e = lab_e
st2.units[#st2.units] = {kind = "done-prod", done = 72000, ents = {}}
game.tick, log, mods = 72600, nil, {}
G.tick(st2, function() end, function() end)
assert(log and log.area == "c-rocketfuel/rocket-fuel" and log.step == "productivity-module-2", "c-rocketfuel/rocket-fuel must receive productivity modules")
-- And when c-rocketfuel/rocket-fuel is >= 90% busy, pace() upgrades it
fuel_e = fake_mod_ent(0, 2, false)
fuel_e.status = 1
st2.units[2].ents[1].e = fuel_e
st2.areas["c-rocketfuel/rocket-fuel"].work[1].e = fuel_e
st2.units[#st2.units] = {kind = "done-prod", done = 72600, ents = {}}
game.tick, log, mods = 81000, nil, {}
G.tick(st2, function() end, function() end)
assert(log and log.pace and log.area == "c-rocketfuel/rocket-fuel", "busy c-rocketfuel/rocket-fuel must be paced")
storage.F = nil
-- Productivity in every row between ore and rocket once the inner planets are settled: the best machine first, then its modules, and the silos last.
do
  prototypes.entity["assembling-machine-3"], prototypes.entity["rocket-silo"] = {module_inventory_size = 4}, {module_inventory_size = 4}
  local function machine(name, have, x)
    local inv = setmetatable({get_item_count = function(n) return have[n] or 0 end, can_insert = function() return false end}, {__len = function() return 4 end})
    return {valid = true, name = name, status = 3, position = {x = x, y = 0}, get_inventory = function() end, get_module_inventory = function() return inv end}
  end
  local quick, silo1, silo2 = {["speed-module"] = 4}, {["speed-module-2"] = 4}, {["speed-module-2"] = 4}
  local chip, green = machine("assembling-machine-3", quick, 20), machine("assembling-machine-2", {["speed-module"] = 2}, 30)
  prototypes.recipe["processing-unit"], prototypes.recipe["electronic-circuit"] = {ingredients = {}}, {ingredients = {}}
  package.loaded.engine.surface = function() return {find_entity = function(_, p) return p[1] == 20 and chip or green end, find_entities_filtered = function() return {} end} end
  local function area(key, kind, n, x, recipe, step) return {key = key, kind = kind, makes = recipe, work = {{n = n, x = x, y = 0, recipe = recipe}}, arms = {}, belts = {}, step = step, busy = 0.5, miss = {}} end
  local P, C = "c-processing/processing-unit", "c-circuit/electronic-circuit"
  local st3 = {cfg = st2.cfg, t0 = 0, lab_up = true, hand = {}, crew_up = true, miles = {utility = 1}, queue = {}, active = {}, learnt = 0, units = {}, silo_mod_tier = 2,
    silo = machine("rocket-silo", silo1, 50), trips = {{world = "vulcanus", col = {landed = 1}}, {world = "gleba", step = "fly"}},
    stock_seen = {["advanced-circuit"] = 200, ["processing-unit"] = 300, ["low-density-structure"] = 300, ["rocket-fuel"] = 300},
    areas = {[P] = area(P, "c-processing", "assembling-machine-3", 20, "processing-unit", 4), [C] = area(C, "c-circuit", "assembling-machine-2", 30, "electronic-circuit", 1),
      ["c-circuit"] = area("c-circuit", "c-circuit", "x", 1, nil, 0), ["c-processing"] = area("c-processing", "c-processing", "x", 1, nil, 0)}}
  st3.areas["c-circuit"].work, st3.areas["c-processing"].work = {}, {}
  st3.silos = {st3.silo}
  storage.F = st3
  local at = 102000
  local function go() at = at + 7200; game.tick, log, mods = at, nil, {}; G.tick(st3, function() end, function() end); return log end
  local l = go(); assert(not l or l.step ~= "productivity-module", "not while Gleba is still to come")
  st3.trips[2].col = {landed = 1}
  l = go(); assert(l.area == P and l.step == "productivity-module" and mods[1].n == 1)
  st3.units, st3.queue = {}, {}
  quick["speed-module"], quick["productivity-module"] = nil, 4
  l = go(); assert(l.area == C and l.step == "assemblers" and #mods == 0, "no modules for speed with it")
  st3.areas[C].work[1].n, green.name = "assembling-machine-2", "assembling-machine-2"
  st3.units, st3.queue = {}, {}
  assert(not go(), "the new machine is on its way")
  -- What lives on steel gets the better ones once chips lie there by the hundred.
  st3.areas[C] = nil
  local R, held = "rail/rail", {["speed-module"] = 4}
  local rail = machine("assembling-machine-3", held, 20)
  package.loaded.engine.surface = function() return {find_entity = function(_, p) return p[1] == 20 and rail or green end, find_entities_filtered = function() return {} end} end
  prototypes.recipe["rail/rail"] = {ingredients = {}}; prototypes.recipe.rail = {ingredients = {}}
  st3.areas[P], st3.areas[R] = nil, area(R, "rail", "assembling-machine-3", 20, "rail", 2)
  l = go(); assert(l.area == R and l.step == "productivity-module")
  st3.units, st3.queue, st3.stock_seen["processing-unit"], held["speed-module"], held["productivity-module"] = {}, {}, 700, nil, 4
  l = go(); assert(l.area == R and l.step == "productivity-module-2")
  st3.units, st3.queue, st3.areas[R] = {}, {}, nil
  st3.silos[2] = machine("rocket-silo", {}, 60)
  l = go(); assert(l.area == "silo" and l.step == "speed-module-2" and l.units == 1, "the second silo gets its own")
  assert(not go(), "silos have to be quick")
end
storage.F = nil
-- What no study takes yet is laid by beside its belt: a chest that is filled from it and one that gives back. The poles stand on neither.
do
  local E, T = package.loaded.engine, require("terrain")
  local kept = {E.emit, E.cover, E.reorder, E.spot, E.free, E.buildable, E.surface, E.log, T.ready}
  local out, said = {}, nil
  T.ready = function() return true end
  E.surface = function() return {count_entities_filtered = function() return 0 end} end
  E.cover, E.reorder, E.log = function() end, function() end, function(q) said = q end
  E.emit = function(_, key, ents) assert(key == "feeder"); out[#out + 1] = ents end
  E.buildable = function() return true end
  E.free = function(st, ents) for _, e in ipairs(ents) do if st.occ[math.floor(e.x) * 4096 + math.floor(e.y)] then return false end end return true end
  E.spot = function(st, x, y, n, r)
    for d = 0, r do local e = {n = n, x = math.floor(x) + d + 0.5, y = math.floor(y) + 0.5}; if E.free(st, {e}) then return e end end
  end
  local st, run = {cfg = {}, trips = {}, occ = {}, units = {}, queue = {}}, {}
  for x = 1, 6 do st.occ[x * 4096 + 5] = "belt"; run[x] = {x = x + 0.5, y = 5.5, e = {valid = true, type = "transport-belt", direction = 4}} end
  st.designs = {{exports = {{item = "utility-science-pack", run = run}}, rows = {}}}
  -- (the packs ride on the left lane of an eastbound belt: what is given back comes from the south, and drops on the far side)
  for _, e in ipairs(run) do e.e.get_transport_line = function(i) return {get_item_count = function() return i == 1 and 4 or 0 end} end end
  assert(G.store(st) and not said.why and #out == 2)
  local at = {}
  for _, ents in ipairs(out) do for _, e in ipairs(ents) do local k = math.floor(e.x) * 4096 + math.floor(e.y); assert(not at[k] and not st.occ[k], "one place each"); at[k] = true end end
  local give, take = out[1], out[2]
  assert(give[2].n == "requester-chest" and give[2].ask["utility-science-pack"] == 200 and take[2].n == "passive-provider-chest" and take[2].bar == 28)
  local DY = {[0] = -1, [8] = 1}
  assert(give[1].y > 5.5, "the right lane is somebody else's")
  assert(give[1].y + DY[give[1].d] == give[2].y and take[1].y - DY[take[1].d] == take[2].y, "one takes from its chest, the other fills it")
  out = {}; assert(not G.store(st) and #out == 0, "once")
  -- The one that takes waits for a belt that stands full.
  do
    defines.wire_connector_id = {circuit_green = 1}
    defines.control_behavior = {transport_belt = {content_read_mode = {hold = 1}}}
    local ab, bb, wired = {}, {}, 0
    local q = st.store_arms[1]
    local wire = {connect_to = function() wired = wired + 1 end}
    q.arm.e = {valid = true, get_wire_connector = function() return wire end, get_or_create_control_behavior = function() return ab end}
    q.belt.e.get_wire_connector, q.belt.e.get_or_create_control_behavior, q.belt.e.unit_number = q.arm.e.get_wire_connector, function() return bb end, 7
    st.stock_seen = {["processing-unit"] = 400}; G.gate(st); G.gate(st)
    assert(wired == 1 and ab.circuit_condition.constant == 4 and bb.read_contents and ab.circuit_enable_disable and ab.circuit_condition.comparator == ">=" and ab.circuit_condition.first_signal.name == "utility-science-pack")
    st.stock_seen = {["processing-unit"] = 100}; G.gate(st); assert(ab.circuit_condition.constant == 1000, "chips are scarce")
  end
  -- The arms of a feeder and of the tap behind it become strong ones, those of the stores for packs stay.
  local was_up, asked, up = E.upgrade, nil, nil
  E.ask = function(_, q) asked = q end
  local milder
  E.upgrade = function(_, kind, list, to) assert(kind == "up-arms"); if to["fast-inserter"] == "bulk-inserter" then up = list else milder = #list end end
  local box = {n = "requester-chest", x = 1, y = 1, ask = {["electronic-circuit"] = 200}, e = {valid = true}}
  st.fed, st.crew_up, st.miles = {}, true, {space = 1}
  st.units = {{kind = "feeder", done = true, ents = {{n = "fast-inserter", x = 1, y = 2}, box}}, {kind = "feeder", done = true, ents = {{n = "fast-inserter", x = 5, y = 2}, {n = "requester-chest", x = 5, y = 1, ask = {["utility-science-pack"] = 200}}}},
    {kind = "tap", done = true, ents = {{n = "fast-inserter", x = 9, y = 1}, {n = "passive-provider-chest", x = 9, y = 2, tap = "electronic-circuit"}, {n = "fast-inserter", x = 12, y = 1}}}}
  st.units[4] = {kind = "tap", done = true, ents = {{n = "bulk-inserter", x = 19, y = 1}, {n = "passive-provider-chest", x = 19, y = 2, tap = "iron-plate"}}}
  assert(G.strong(st, function() end) and #up == 2 and asked["electronic-circuit"] == 800 and st.units[1].ents[1].n == "bulk-inserter" and st.units[3].ents[1].n == "bulk-inserter")
  assert(st.units[2].ents[1].n == "fast-inserter" and not G.strong(st, function() end), "once"); game.tick = game.tick + 7200; assert(not G.strong(st, function() end), "all of them are strong")
  assert(milder == 1 and st.units[4].ents[1].n == "fast-inserter", "iron is for the bus")
  E.upgrade = was_up
  -- A row that starves beside a full chest gets a feeder, once for each lane.
  do
    out = {}
    local lane = {id = "low-density-structure@1,1"}
    local ents = {}
    for x = 1, 6 do st.occ[x * 4096 + 25] = "belt"; ents[x] = {x = x + 0.5, y = 25.5, e = {valid = true, type = "transport-belt", direction = 4}} end
    st.designs = {{rows = {{key = "c-utility", drawn = 1, row = {inp = {B = lane}}}}}}
    st.units, st.fed, st.unfed, st.relief_t = {{kind = "lane", lane = lane.id, done = true, ents = ents}}, {}, nil, nil
    st.areas = {u = {key = "c-utility/utility-science-pack", kind = "c-utility", work = {1}, miss = {["low-density-structure"] = 0.8, ["iron-plate"] = 0.9}}}
    st.stock_seen = {["low-density-structure"] = 300, ["iron-plate"] = 9000}
    assert(not G.relieve(st), "too few of them")
    st.stock_seen["low-density-structure"] = 2500
    assert(G.relieve(st) and #out == 1 and out[1][2].ask["low-density-structure"] == 800 and out[1][1].n == "bulk-inserter")
    game.tick = game.tick + 3600; assert(not G.relieve(st) and #out == 1)
  end
  E.emit, E.cover, E.reorder, E.spot, E.free, E.buildable, E.surface, E.log, T.ready = (table.unpack or unpack)(kept, 1, 9)
end
-- Two more refineries stand in the bay beside the first two and touch the rows of the right fluid only.
do
  local B = require("blocks")
  local F = {ent = function(_, n, x, y, d, w, h) return {n = n, x = x, y = y, d = d or 0, w = w or 1, h = h or 1} end}
  local occ = {}
  local function add(list) for _, e in ipairs(list) do for x = e.x, e.x + e.w - 1 do for y = e.y, e.y + e.h - 1 do
    local k = x .. "," .. y; assert(not occ[k], e.n .. " on " .. tostring(occ[k] and occ[k].n) .. " at " .. k); occ[k] = e end end end end
  local o = B.fuel(F)
  add(o.pipes); add(o.machines); add(o.belt); add(B.more_fuel(F))
  for _, c in ipairs{16, 22} do
    for dx, q in pairs{[1] = 0, [-1] = 2} do assert(occ[c - dx .. "," .. q].n == "pipe") end   -- water above its tunnel, crude above its pipe
    assert(occ[c .. ",12"].n == "pipe" and occ[c - 2 .. ",14"].n == "pipe" and occ[c + 2 .. ",10"].n == "pipe", "light, heavy and gas")
  end
  for p = 5, 24 do assert(occ[p .. ",10"].n == "pipe") end
end
-- Utility science gives way to rockets from the discovery of Aquilo until the landing there, by a condition on its machines.
do
  local eng, was = package.loaded.engine, package.loaded.engine.force
  local c = {}
  local q = {cfg = {}, trips = {{world = "aquilo"}}, areas = {["c-utility/utility-science-pack"] = {work = {{n = "assembling-machine-3", x = 1, y = 1, e = {valid = true, get_or_create_control_behavior = function() return c end}}}}}}
  local tech = {researched = false}
  eng.force = function() return {technologies = {["planet-discovery-aquilo"] = tech}} end
  G.rockets_first(q); assert(not c.connect_to_logistic_network)
  tech.researched = true; G.rockets_first(q); assert(c.connect_to_logistic_network == true and c.logistic_condition.constant == 400)
  q.trips[1].col = {landed = 5}; G.rockets_first(q); assert(c.connect_to_logistic_network == false, "and goes on once he stands there")
  eng.force = was
end
print("ok")
