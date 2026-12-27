-- Path: tests/forge_silo_share.lua | Purpose: One silo, several ships: requests that stand, growth that waits and cargo that stays with its owner (see test_forge_liner.py).
game, storage = {tick = 60000}, {}
defines = {cargo_destination = {surface = 1}, inventory = {hub_main = 1, chest = 2, rocket_silo_rocket = 3}, rocket_silo_status = {rocket_ready = 7}, flow_precision_index = {ten_minutes = 1}}
prototypes = {item = setmetatable({}, {__index = function() return {stack_size = 50, weight = 20000} end}), entity = {character = {}}}
for _, n in ipairs{"terrain", "router", "blocks", "frame", "design", "fleet", "camp", "handoff", "ship", "gleba", "fulgora", "aquilo", "polar", "nuclear", "edge", "exports"} do package.loaded[n] = {} end
package.loaded.ship.SPARE, package.loaded.ship.AMMO = {}, "firearm-magazine"
package.loaded.polar = {stores = {rocket = 1300, ["firearm-magazine"] = 2000}, spare = {}}
package.loaded.tech = {locked = function() return false end}
local logs = {}
package.loaded.engine = {surface = function() end, log = function(e) logs[#logs + 1] = e end, reorder = function() end, line = function() return 0 end,
  force = function() return {technologies = {}, get_item_production_statistics = function() return {get_flow_count = function() return 1e9 end} end} end}
local S = require("space")

-- A standing request is left alone: written again it makes the silo begin anew.
local writes, slots = 0, {}
local sec = {index = 1, set_slot = function(i, q) writes = writes + 1; slots[q.value.name] = q end, clear_slot = function() end}
local p = {space_location = "nauvis", hub = {get_requester_point = function() return {get_section = function() return sec end, add_section = function() return sec end} end}}
local o = {more = {crusher = 20}}
S.request(p, {crusher = 1}, o, {crusher = 3})
assert(writes == 1 and slots.crusher.min == 3, "a rocket is topped up with what lies there, not with what has yet to be made")
S.request(p, {crusher = 1}, o, {crusher = 9}); assert(writes == 1, "the same list stands")
game.tick = game.tick + 6000
S.request(p, {crusher = 1}, o, {crusher = 9}); assert(writes == 2 and slots.crusher.min == 9, "written again when nothing came of it")
S.request(p, {crusher = 2}, o, {}); assert(writes == 3 and slots.crusher.min == 2, "another list at once")

-- White platforms do not take rockets while the labs stand without packs of another planet.
local miss = 0.5
local function world(bare)
  logs = {}
  return {cfg = {planets = {"gleba"}, platforms = 4}, miles = {space = 1}, areas = {lab = {miss = {[S.PACK] = miss}}}, ship = {step = "ready"}, trips = {}, stock_seen = {["steel-plate"] = 1e6}, queue = {}, units = {},
    outer_in = {["agricultural-science-pack"] = 1}, bare = {["agricultural-science-pack"] = bare}, orbit = {step = "run", size = 1, up = 0, p = {valid = true, hub = {}}, ents = {}}}
end
local grown = 0
S.enlarge = function() grown = grown + 1 end
S.step = function() return {["space-platform-foundation"] = 0} end
game.tick = 60000
storage.world = "nauvis"
local function grow(bare) local st = world(bare); st.cfg.plan_every = 30; grown = 0; S.grow(st, 9); return grown end
assert(grow(0) == 1, "short of white packs and of nothing else")
assert(grow(1) == 0, "the labs wait for Gleba")
miss = 0
assert(grow(0) == 0, "a higher target alone is no reason during a journey")

-- A rocket filled for somebody else is not "all that was ordered".
local X = require("expedition")
assert(X.ours(100, 20, 80) and X.ours(100, 0, 300))
assert(not X.ours(nil, nil, 19), "panels the ship never asked for")
assert(not X.ours(nil, 9, 19) and not X.ours(5, 5, 1) and not X.ours(100, 20, 79))

-- The parts of the engineer's own rocket are what a rush flight is for.
local col = {silo = {valid = true, rocket_parts = 0}, hand = {away = false}}
local lack = X.ride_lacks(col, {["rocket-fuel"] = 100, pipe = 20}, {pipe = 20})
assert(lack and lack["rocket-fuel"] and not lack["processing-unit"], "it does not leave without the fuel it was sent for")
assert(not X.ride_lacks(col, {["rocket-fuel"] = 100}, {["rocket-fuel"] = 60}), "enough for one rocket")
assert(not X.ride_lacks(col, {pipe = 20}, {}), "nothing else is waited for")
col.hand.away = true; assert(not X.ride_lacks(col, {["rocket-fuel"] = 100}, {}), "nobody waits there")
col.hand.away, col.silo.rocket_parts = false, 50; assert(not X.ride_lacks(col, {["rocket-fuel"] = 100}, {}), "his rocket stands ready")

-- Utility packs wait for the first colony's silo, not for ever and not without a journey.
local far = {cfg = {utility_late = true, planets = {"vulcanus"}}, t0 = 0, trips = {}}
game.tick = 1000000
assert(X.first_silo(far), "nobody has landed yet")
far.trips[1] = {col = {}}; assert(X.first_silo(far), "landed, no silo")
far.trips[1].col.silo = {valid = true}; assert(not X.first_silo(far))
far.trips = {}; game.tick = 2400001; assert(not X.first_silo(far), "not for ever")
game.tick = 1000000; far.cfg.planets = nil; assert(not X.first_silo(far))
far.cfg = {planets = {"vulcanus"}}; assert(not X.first_silo(far), "off")
print("ok")
