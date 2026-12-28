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

-- The ground must keep the module order while the machines are still ghosts.
do
  local item = "speed-module"
  local ghost = {valid = true, ghost_name = "assembling-machine-2"}
  local deck = {{mods = 2, g = ghost}, {mods = 2, g = {valid = true}}}
  local stock, proxies = {}, {}
  local platform = {surface = {find_entities_filtered = function(q)
    if q.type == "item-request-proxy" then return proxies end
    return {ghost, ghost}
  end}, hub = {get_inventory = function() return {get_contents = function() return stock end} end}}
  local orbit = {step = "build", p = platform, ents = deck}
  local order = {kind = "cargo", bom = {[item] = 4}, keep = {[item] = 4}}
  local st = {cfg = {plan_every = 30}, orbit = orbit, queue = {1}, units = {order}, built = {}, miles = {}}
  local tend = S.tend
  S.tend = function() return 2 end
  game.tick = 66060
  S.tick(st)
  S.tend = tend
  assert(orbit.want[item] == 4 and st.queue[1] == 1, "the initial platform bill must survive the first cargo reconciliation")
  deck[1] = {mods = 2, e = {valid = true}}
  proxies[1] = {item_requests = {{name = item, count = 1}}}
  stock[1] = {name = item, count = 1}
  assert(S.missing(platform, deck)[item] == 2, "count only the live proxy and the other ghost, less hub stock")
  assert(not S.missing(platform)[item], "ships without a deck forecast only count real requests")
  local locked = package.loaded.tech.locked
  package.loaded.tech.locked = function(n) return n == item end
  assert(not S.missing(platform, deck)[item], "unresearched modules must not hold up a working platform")
  package.loaded.tech.locked = locked
end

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

-- What home makes one at a time while the ship stands there is left for the next journey; what lies ready, what the next pieces take and what the silo lacks are not.
local list = {["speed-module-2"] = 74, accumulator = 20}
assert(X.scraps(list, {accumulator = 20}, {["speed-module-2"] = 9}, {}), "nine of seventy-four")
assert(not X.scraps(list, {accumulator = 5}, {accumulator = 40}, {}), "the rest lies in the chests")
assert(not X.scraps(list, {accumulator = 20}, {}, {["speed-module-2"] = 2}), "two of them are what the colony stands still for")
assert(X.scraps(list, {accumulator = 20, ["speed-module-2"] = 2}, {}, {["speed-module-2"] = 2}) and not X.scraps(list, list, {}, {}))
-- A half loaded rocket goes up as it is once the next one is finished; not at once, not with somebody else's load, and not when chips are short.
do
  local load = {{name = "iron-chest", count = 4}, {name = "pipe", count = 5}}
  local silo = {rocket_silo_status = 7, rocket_parts = 50, get_inventory = function() return {get_contents = function() return load end} end}
  local yard, ship = {silo = silo, stock_seen = {["processing-unit"] = 400}}, {all = {["iron-chest"] = 4, pipe = 19, ["steel-plate"] = 1000}}
  local t0 = game.tick
  assert(not X.stalled(yard, ship, {})); game.tick = t0 + X.STALL + 60; assert(X.stalled(yard, ship, {}), "pipes are still missing, and nobody waits for them")
  silo.rocket_parts = 20; assert(not X.stalled(yard, ship, {}), "nothing is gained before the next one is finished"); silo.rocket_parts = 50
  yard.stock_seen["processing-unit"] = 50; assert(not X.stalled(yard, ship, {})); yard.stock_seen["processing-unit"] = 400
  load[3] = {name = "solar-panel", count = 1}; assert(not X.stalled(yard, ship, {}), "the panel is somebody else's"); load[3] = nil
  assert(not X.stalled(yard, ship, {}), "and the clock begins again"); game.tick = t0
end
-- What stands in the rocket of any silo for half a minute goes up to the ship to Aquilo as it is, though a part of it is up there already and the rest is nowhere.
do
  local load, up = {{name = "processing-unit", count = 129}, {name = "holmium-plate", count = 76}}, 0
  local function silo(l) return {valid = true, rocket_silo_status = 7, get_inventory = function() return {get_contents = function() return l end} end, launch_rocket = function() up = up + 1; return true end} end
  local h = {get_inventory = function() return {count_empty_stacks = function() return 20 end} end}
  local s = {p = {valid = true, hub = h}, all = {["processing-unit"] = 129, ["holmium-plate"] = 186}}
  local yard = {ship = s, silos = {silo({}), silo({{name = "solar-panel", count = 5}}), silo(load)}}
  local t0, held = game.tick, {["processing-unit"] = 129, ["holmium-plate"] = 123}
  assert(not X.unstick(yard, s, held) and up == 0); game.tick = t0 + X.QUIET
  load[2].count = 80; assert(not X.unstick(yard, s, held), "something came"); game.tick = t0 + 2 * X.QUIET
  assert(X.unstick(yard, s, held) and up == 1, "not the panels, those are somebody else's")
  game.tick = t0 + 3 * X.QUIET; X.unstick(yard, s, s.all); game.tick = t0 + 5 * X.QUIET; assert(not X.unstick(yard, s, s.all), "nothing in it is lacking")
  game.tick = t0
end
-- A list is not written anew while robots carry something to the silo.
local point = {targeted_items_deliver = {}}
local pad = {get_requester_point = function() return point end}
assert(not X.fed(pad) and not X.fed{}); point.targeted_items_deliver = {{name = "concrete", count = 4}}; assert(X.fed(pad))

-- What the last visit left in the magazines says nothing about this one: a ship that comes with fewer stays, and flees only from what happens while it is there.
local mags = 520
local hull = {valid = true, space_location = {name = "vulcanus"}, hub = {valid = true, get_inventory = function() return {get_item_count = function(n) return n == "firearm-magazine" and mags or 0 end} end}}
local gun = {n = "gun-turret", e = {valid = true, health = 400, max_health = 400, get_inventory = function() return {get_item_count = function() return 10 end, is_empty = function() return false end} end}}
local trip = {ship = {p = hull, ents = {gun}}}
package.loaded.ship.reach, package.loaded.ship.REACH = function() return 9 end, 1
X.BACK, game.tick = 450, 100000
X.homeward(trip); game.tick = game.tick + 90000
X.fly(trip, "nauvis"); X.fly(trip, "vulcanus"); mags = 420
local _, flee = X.homeward(trip); assert(not flee, "it has only just arrived")
game.tick, mags = game.tick + 4000, 380
_, flee = X.homeward(trip); assert(flee, "forty gone in a minute, and nothing to replace them")

-- The ship unloads as long as something comes down; its own spare parts never do, however many of them the colony wants.
mags = 700
local hold = {["fast-inserter"] = 2, accumulator = 40}
hull.hub.get_inventory = function() return {get_item_count = function(n) return n == "firearm-magazine" and mags or hold[n] or 0 end} end
local down = {world = "fulgora", step = "settle", kit = {["fast-inserter"] = 73, accumulator = 110}, col = {landed = 0, pad = {valid = true}, want = {["fast-inserter"] = 73, accumulator = 396}}}
trip.ship.to, trip.ship.mags = nil, nil; game.tick = 200000
X.settle(trip, down); game.tick = game.tick + 5000; hold.accumulator = 1; X.settle(trip, down)
game.tick = game.tick + X.UNLOAD - 60; X.settle(trip, down); assert(down.step == "settle", "the last one came down two minutes ago")
for _ = 1, 40 do game.tick = game.tick + 60; X.settle(trip, down) end
assert(down.step == "run" and trip.ship.to == "nauvis", "two inserters and an accumulator are no reason to stay")

-- Utility packs wait for the first colony's silo, not for ever and not without a journey.
local far = {cfg = {utility_late = true, planets = {"vulcanus"}}, t0 = 0, trips = {}}
game.tick = 1000000
assert(X.first_silo(far), "nobody has landed yet")
far.trips[1] = {col = {}}; assert(X.first_silo(far), "landed, no silo")
far.trips[1].col.silo = {valid = true}; assert(not X.first_silo(far))
far.trips = {}; game.tick = 2400001; assert(not X.first_silo(far), "not for ever")
game.tick = 1000000; far.cfg.planets = nil; assert(not X.first_silo(far))
far.cfg = {planets = {"vulcanus"}}; assert(not X.first_silo(far), "off")
far.cfg = {utility_late = 2, planets = {"vulcanus", "fulgora"}}
far.trips = {{col = {silo = {valid = true}}}, {}}; assert(X.first_silo(far), "nobody on the second one")
far.trips[2].col = {landed = 5}; assert(not X.first_silo(far))
far.cfg.planets = {"vulcanus"}; assert(not X.first_silo(far), "with one planet the first silo is what counts")

-- Rockets are filled with what lies there before one is begun with what does not.
local stock = {concrete = 2600, engine = 80, plate = 40, chip = 300}
local function ready(list, held) return X.ready_first(list, function(n) return held and held[n] or 0 end, function(n) return stock[n] or 0 end, function(n) return n == "concrete" and 100 or 200 end) end
local r = assert(ready({concrete = 1000, engine = 190, plate = 40, chip = 300}))
assert(r.concrete and r.chip and r.plate and not r.engine, "eighty engines of a hundred and ninety wait, forty plates are all there is to bring")
assert(not ready({engine = 190}), "nothing else is left: then it begins with what there is")
assert(not ready({concrete = 1000, chip = 300}), "all of it is ready")
assert(not ready({concrete = 1000, engine = 190}, {concrete = 1000}), "the concrete is aboard")
print("ok")
