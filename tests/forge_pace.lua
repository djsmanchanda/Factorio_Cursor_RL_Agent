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
local st = {cfg = {upgrade = true, plan_every = 60, grow_blend = 1, grow_every = 1e9}, t0 = 0, lab_up = true, hand = {}, crew_up = true, miles = {utility = 1}, queue = {1}, active = {}, learnt = 1,
  units = {{kind = "belt", ents = {}}}, stock_seen = {["advanced-circuit"] = 100}, areas = {[a.key] = a}}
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
print("ok")
