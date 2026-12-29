-- Path: tests/forge_polar_yard.lua | Purpose: Exercise background Polar hull build, arming, export draining, and instant promotion at Aquilo discovery.
script = {register_metatable = function() end}
defines = {inventory = {hub_main = 1, cargo_landing_pad_main = 1, cargo_unit = 1, rocket_silo_rocket = 9}, cargo_destination = {surface = 1}, rocket_silo_status = {rocket_ready = 7}}
storage = {world = "nauvis"}
game = {tick = 1000}

local logs = {}
local E = {log = function(t) logs[#logs + 1] = t end}
local locked = {["rocket-turret"] = true, ["nuclear-reactor"] = false, ["speed-module"] = false}
local K = {locked = function(n) return locked[n] == true end}
local missing = {["nuclear-reactor"] = 1, ["solar-panel"] = 20}
local laid, brewed, ready = 0, 0, false
local S = {
  bill = function() return {["nuclear-reactor"] = 1, ["rocket-turret"] = 4} end,
  lay = function() laid = laid + 1 end,
  tend = function() return next(missing) and 21 or 0 end,
  missing = function() return missing end,
  spare = function() end,
}
local Ship = {AMMO = "firearm-magazine", KEEP = 1000}
local Polar = {
  plan = function() return {{n = "nuclear-reactor", mods = 4}}, {["6,6"] = {6, 6}} end,
  tend = function() return next(missing) and 1 or 0, {} end,
  ready = function() return ready end,
  stores = {rocket = 1600, ["firearm-magazine"] = 2500, ["uranium-fuel-cell"] = 20},
  least = {rocket = 1500, ["firearm-magazine"] = 2400},
  spare = {["repair-pack"] = 20},
  floor = function() return 1200 end,
}
local Edge = {brew = function() brewed = brewed + 1 end}
package.loaded.engine, package.loaded.tech, package.loaded.space = E, K, S
package.loaded.ship, package.loaded.polar, package.loaded.edge = Ship, Polar, Edge

local function make_inv(items)
  return {
    items = items,
    count_empty_stacks = function() return 60 end,
    get_item_count = function(n) return items[n] or 0 end,
    can_insert = function() return true end,
    insert = function(q) items[q.name] = (items[q.name] or 0) + q.count; return q.count end,
    remove = function(q) items[q.name] = (items[q.name] or 0) - q.count end,
  }
end

local polar_inv = make_inv({})
local polar_p = {
  valid = true,
  space_location = {name = "nauvis"},
  hub = {valid = true, request_missing_construction_materials = false, get_inventory = function() return polar_inv end},
}
local created = 0
E.force = function()
  return {create_space_platform = function() created = created + 1; return polar_p end}
end

local Y = require("polar_yard")
prototypes = prototypes or {}; prototypes.item = prototypes.item or setmetatable({}, {__index = function() return {stack_size = 100} end})

local old_inv = make_inv({["holmium-plate"] = 100, superconductor = 60, ["firearm-magazine"] = 500})
local pad_inv = make_inv({})
local pod_sent = false
local old_hub = {
  valid = true,
  get_inventory = function() return old_inv end,
  create_cargo_pod = function()
    pod_sent = true
    local pi = make_inv({})
    return {get_inventory = function() return pi end}
  end,
}
local old_p = {valid = true, space_location = {name = "nauvis"}, hub = old_hub}
local st = {
  cfg = {planets = {"vulcanus", "fulgora", "gleba", "aquilo"}, parallel_polar = true},
  silo = {valid = true, use_transitional_requests = true},
  orbit = {step = "run"},
  liner = {step = "run"},
  ship = {step = "ready", p = old_p, big = true, hauler = true},
  pad = {valid = true, get_inventory = function() return pad_inv end},
  stock_seen = {["space-platform-starter-pack"] = 1},
}
local ordered = nil
local X = {orders = function(_, out, list)
  ordered = list
  local n = 0
  for _ in pairs(list) do n = n + 1 end
  out.slots = n
end}

-- Locked rocket-turret: stays dormant.
Y.tick(st, X)
assert(not st.polar_yard and created == 0)

-- Unlock rocket-turret: draws, creates platform, lays blueprint, builds.
locked["rocket-turret"] = false
Y.tick(st, X)
assert(st.polar_yard and st.polar_yard.step == "hub" and created == 1)
Y.tick(st, X)
assert(st.polar_yard.step == "build" and laid == 1)
Y.tick(st, X)
assert(polar_p.hub.request_missing_construction_materials == false and st.standing_yard ~= nil and next(ordered), "ordered by name: by itself the game sends full rockets only")

-- Finish build -> enters arm, brews rockets, requests explosives & plates (NOT cells yet).
missing = {}
Y.tick(st, X)
assert(st.polar_yard.step == "arm")
Y.tick(st, X)
assert(brewed == 1 and ordered and ordered.explosives == 400 and ordered["iron-plate"] == 1000 and not ordered["uranium-fuel-cell"])

-- With chips to spare what the base takes comes up beside the rounds, as long as those keep their places.
do
  local free = polar_inv.count_empty_stacks
  assert(not ordered.concrete, "chips are short")
  st.stock_seen["processing-unit"], st.polar_yard.ord_t = 2 * Y.SPARE, 0
  polar_inv.count_empty_stacks = function() return 80 end; Y.tick(st, X); assert(ordered.concrete == 1900 and ordered.explosives == 400)
  st.polar_yard.ord_t = 0; polar_inv.count_empty_stacks = function() return 50 end; Y.tick(st, X); assert(not ordered.concrete, "sixteen hundred rockets and twenty-five hundred magazines need the room")
  st.stock_seen["processing-unit"], st.polar_yard.ord_t, polar_inv.count_empty_stacks = nil, 0, free
end
-- While a silo is being loaded the order stays as it is: a new one calls every robot back. Not for ever.
do
  local loading = true
  X.loading = function() return loading end
  st.polar_yard.ord_t, st.polar_yard.wrote, ordered = 0, game.tick, nil
  Y.tick(st, X); assert(not ordered)
  st.polar_yard.wrote = game.tick - Y.CALM; Y.tick(st, X); assert(ordered and st.polar_yard.wrote == game.tick)
  st.polar_yard.ord_t, ordered, loading = 0, nil, false; Y.tick(st, X); assert(ordered)
  X.loading, st.polar_yard.wrote = nil, nil
end
-- What lies finished at home is taken while launches cost nothing, even if the machine aboard has nothing to work with.
do
  local had = {rocket = polar_inv.items.rocket, plates = polar_inv.items["iron-plate"], e = polar_inv.items.explosives}
  polar_inv.items.rocket, polar_inv.items["iron-plate"], polar_inv.items.explosives = 1496, 0, 287
  st.polar_yard.ord_t = 0; Y.tick(st, X); assert(not ordered["firearm-magazine"] and not ordered.rocket, "chips are short: it makes its own")
  local seen = st.stock_seen
  st.stock_seen = {["processing-unit"] = 1500, ["low-density-structure"] = 2900, ["rocket-fuel"] = 2800, rocket = 900, ["firearm-magazine"] = 1309}
  st.polar_yard.ord_t = 0; Y.tick(st, X); assert(ordered["firearm-magazine"] and ordered.rocket)
  st.stock_seen, st.polar_yard.ord_t = seen, 0
  polar_inv.items.rocket, polar_inv.items["iron-plate"], polar_inv.items.explosives = had.rocket, had.plates, had.e
end
-- When Hauler is actively loading at Nauvis, PolarYard yields and clears its orbital requests.
st.ship.slots = 2
Y.tick(st, X)
assert(st.standing_yard == nil and not next(ordered) and st.polar_yard.out.slots == 0)

-- But a finished rocket that stands empty is lent, for long enough to be filled, and not while a hand loads it.
do
  local empty, load, shot = true, {}, 0
  st.silo.rocket_silo_status, st.silo.get_inventory = 7, function() return {is_empty = function() return empty end, get_contents = function() return load end} end
  st.silo.launch_rocket = function() shot = shot + 1; load = {}; return true end
  local t0 = game.tick
  Y.tick(st, X); assert(not next(ordered), "the hauler still has the first call on it")
  game.tick = t0 + Y.IDLE; Y.tick(st, X)
  assert(ordered.explosives == 400, "nobody took it for half a minute")
  empty = false; game.tick = game.tick + 600; Y.tick(st, X)
  assert(next(ordered), "its own first crate does not end the loan")
  game.tick = t0 + Y.IDLE + Y.LEASE; Y.tick(st, X)
  assert(not next(ordered), "then it goes back")
  empty = true; Y.tick(st, X); st.silo.use_transitional_requests = false; game.tick = game.tick + Y.IDLE; Y.tick(st, X)
  assert(not next(ordered), "the engineer's own load is left alone")
  st.silo.use_transitional_requests = true
  -- A small order goes up as it is, once nothing is added to it; somebody else's load is left alone, and the loan lasts until then.
  st.polar_yard.idle_t, st.polar_yard.lease = nil, game.tick + Y.LEASE
  Y.tick(st, X); assert(ordered["repair-pack"] == 20)
  load = {{name = "repair-pack", count = 12}}; Y.tick(st, X); game.tick = game.tick + Y.LEASE - 60; load[1].count = 20; Y.tick(st, X)
  game.tick = game.tick + Y.IDLE - 60; Y.tick(st, X); assert(shot == 0 and next(ordered), "eight more came just now")
  game.tick = game.tick + 60; Y.tick(st, X); assert(shot == 1, "all of it lies there")
  load = {{name = "repair-pack", count = 20}, {name = "roboport", count = 1}}
  st.polar_yard.lease = game.tick + 4 * Y.LEASE
  for _ = 1, 3 do game.tick = game.tick + Y.IDLE; Y.tick(st, X) end
  assert(shot == 1, "a roboport is for the hauler"); load = {}
  st.polar_yard.idle_t, st.polar_yard.lease = nil, nil
end
st.ship.slots = 0

-- Reach ready state -> clears orders and standing_yard.
polar_inv.items.rocket = 1600
polar_inv.items["firearm-magazine"] = 2500
ready = true
Y.tick(st, X)
assert(st.polar_yard.step == "ready" and st.standing_yard == nil and not next(ordered))

-- Promote at Aquilo discovery: swaps st.ship immediately and drains off-world exports off retired Hauler without blocking Exports.gap.
local r1 = Y.promote(st, X)
assert(r1 == "ready" and st.ship.polar and st.ship.p == polar_p and st.polar_yard == nil and st.retired_hauler.p == old_p)
assert(pod_sent and old_inv.items["holmium-plate"] == 0 and old_inv.items.superconductor == 0 and old_inv.items["firearm-magazine"] == 500)
Y.tick(st, X)
assert(st.retired_hauler == nil)

-- With all its rounds aboard and chips to spare the ship takes on what every base takes.
do
  local e = st.polar_yard and st.polar_yard.step
  assert(Y.KIT.concrete == 1900 and Y.KIT["heat-pipe"] == 750 and not Y.KIT["iron-plate"], "its own machine would eat the plates")
end
-- Long before its turrets are known: once every inner planet stands and the engineer is home. Finished magazines while chips are plenty, no cells for the reactor, and the kit for the ground with the rounds aboard.
do
  locked["rocket-turret"], missing, ready = true, {["rocket-turret"] = 4}, false
  for n in pairs(polar_inv.items) do polar_inv.items[n] = nil end
  S.tend = function() return 4 end
  Polar.tend = function() return 4, {} end
  local on = {col = {landed = true}, world = "gleba"}
  local w = {cfg = {planets = {"vulcanus", "fulgora", "gleba", "aquilo"}}, silo = {valid = true, use_transitional_requests = true}, orbit = {step = "run"}, liner = {step = "run"},
    ship = {step = "ready", p = old_p, big = true, hauler = true}, pad = st.pad, stock_seen = {["space-platform-starter-pack"] = 1, ["processing-unit"] = 900}, trips = {on, on}, hand = {away = false}, units = {{kind = "k-steel"}}, queue = {1, 1, 1, 1, 1, 1, 1, 1, 1}, active = {}}
  local function tick() game.tick = game.tick + 7200; Y.tick(w, X) end
  tick(); assert(not w.polar_yard, "Gleba is still to come")
  w.trips[3] = on; w.hand.away = "gleba"; tick(); assert(not w.polar_yard, "the engineer is still there")
  w.hand.away = false; tick(); assert(not w.polar_yard, "the block is not whole yet")
  w.queue = {}; w.stock_seen["processing-unit"] = 300; tick(); assert(not w.polar_yard, "no chips to spare")
  w.stock_seen["processing-unit"] = 900; tick(); tick(); tick(); assert(w.polar_yard.step == "arm", "four turrets are no reason to wait")
  for _, q in ipairs(w.standing_yard or {}) do assert(q[1] ~= "rocket-turret", "nobody can make them yet") end
  tick(); assert(not ordered["firearm-magazine"] and ordered.explosives == 400 and ordered["iron-plate"] == 1000, "first what its machine works on")
  polar_inv.items.explosives, polar_inv.items["iron-plate"] = 200, 700
  tick(); assert(ordered["firearm-magazine"] == 2500 and ordered.explosives == 400 and not ordered.concrete)
  w.stock_seen["processing-unit"] = 100; tick(); assert(not next(ordered), "the biolabs have the first call on the last chips")
  w.stock_seen["processing-unit"] = 900
  polar_inv.items.rocket, polar_inv.items["firearm-magazine"] = 1300, 2500; tick()
  assert(ordered.concrete == 1900 and ordered["heat-pipe"] == 750 and not ordered["uranium-fuel-cell"])
  locked["rocket-turret"] = false; tick(); assert(ordered["uranium-fuel-cell"] == 20)
end
-- Silos are not taken from the ship that supplies the colonies while home has what it lacks, and not for ever.
do
  local hub = {get_inventory = function() return make_inv({superconductor = 100}) end}
  local w = {ship = {route = 4, all = {superconductor = 400}, load_t = game.tick, p = {valid = true, space_location = {name = "nauvis"}, hub = hub}}, stock_seen = {superconductor = 300}}
  assert(Y.needs(w), "three hundred lie on the ground")
  w.stock_seen.superconductor = 0; assert(not Y.needs(w), "home has none")
  w.stock_seen.superconductor = 300; w.ship.to = "aquilo"; assert(not Y.needs(w), "it has left"); w.ship.to = nil
  w.ship.load_t = game.tick - Y.YIELD - 1; assert(not Y.needs(w), "it does not come for another reason")
  w.ship.polar, Y.OUT = true, 1900   -- (the hub above holds none)
  assert(Y.needs(w), "it cannot leave without magazines, however long the rest has taken")
  w.ship.load_t = game.tick - Y.ARMS - 1; assert(not Y.needs(w), "but not for ever"); Y.OUT = nil
end
-- Heat pipes for Aquilo are made from the day the ship is drawn until its first load is written.
do
  local q = {cfg = {}, polar_yard = {}, trips = {{world = "vulcanus", col = {}}, {world = "aquilo"}}}
  Y.early(q); assert(q.standing_early[1][1] == "heat-pipe" and q.standing_early[1][2] == 750)
  q.polar_yard, q.ship = nil, {polar = true}; Y.early(q); assert(q.standing_early)
  q.trips[2].col = {}; Y.early(q); assert(not q.standing_early)
  -- and its modules from the day it is found until its first packs are home
  local E = require("engine"); local was = E.force
  E.force = function() return {technologies = {["planet-discovery-aquilo"] = {researched = true}}} end
  Y.early(q); assert(q.standing_early == Y.MODULES)
  q.trips[2].first = 1; Y.early(q); assert(not q.standing_early); E.force = was
end
print("ok")
