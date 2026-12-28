-- Path: tests/forge_liner.lua | Purpose: Exercise liner construction, shared rockets and recurring service (see test_forge_liner.py).
package.path = "./?.lua;" .. package.path
storage, defines = {}, {rocket_silo_status = {rocket_ready = 7}, inventory = {rocket_silo_rocket = 3}}
prototypes = {item = setmetatable({}, {__index = function() return {weight = 1000, stack_size = 100} end})}
game = {tick = 6000, forces = {player = {}}}
local P = "metallurgic-science-pack"
local gone = {}
package.loaded.engine = {log = function() end, force = function() return {create_space_platform = function(o) return {valid = true} end} end}
package.loaded.space = {solid = function(t) return t end, lay = function() return 0 end, tend = function() return 0 end, missing = function() return gone end, spare = function() end, bill = function() return {thruster = 1} end}
package.loaded.ship = {KEEP = 1000, AMMO = "firearm-magazine", SPARE = {pipe = 5}, plan = function() return {{n = "thruster", x = 0, y = 0}}, {{9, 9}} end}
package.loaded.colony = {PLANET = {vulcanus = {PACK = P}}}
local L = require("liner")
local asked, mags, aboard, liner = {}, 0, {}, {}
local open = {concrete = 1000}
local lacking = {}
local X = {starved = function(_, n) return lacking[n] or false end, silo_open = function() return open end, OUT = 800, FULL = 700, BACK = 480, holds = function(v, n) if v.ship.hauler then return aboard[n] or 0 end return n == "firearm-magazine" and mags or liner[n] or 0 end, orders = function(_, memo, list, from) asked[from] = list; asked.n = (asked.n or 0) + 1 end}
local function ship(where) return {step = "ready", hauler = true, p = {valid = true, space_location = where and {name = where}}} end
local st = {silo = {rocket_silo_status = 7, get_inventory = function() return {is_empty = function() return true end} end}, ship = ship("vulcanus"), stock_seen = {}, trips = {{world = "vulcanus", step = "run", col = {landed = 1, stock_seen = {[P] = 640}, want = {concrete = 9000, inserter = 3, ["steel-plate"] = 500}}}}}
-- its parts are ordered at once, the hub as soon as its pack is there and no rocket is needed for the hauler
L.tick(st, X); assert(not st.liner, "not while the silo still lacks something")
open, aboard = {}, {["steel-plate"] = 500, concrete = 1000}
L.tick(st, X)
local function ground(n) for _, q in ipairs(st.standing_more) do if q[1] == n then return q[2] end end end
assert(ground("space-platform-starter-pack") == 1 and ground("space-platform-foundation") == 1 and ground("thruster") == 1, "parts")
assert(st.liner.step == "pack")
st.stock_seen["space-platform-starter-pack"] = 1
st.ship = ship("nauvis"); st.ship.route, st.ship.load = 1, {["steel-plate"] = 500, concrete = 1000}
L.tick(st, X); assert(st.liner.step == "pack", "the hauler loads: its rockets go first")
st.ship.p.space_location = nil
L.tick(st, X); assert(st.liner.step == "hub")
local hub = {get_item_count = function() return 0 end}
st.liner.p.hub, st.liner.p.space_location = hub, {name = "nauvis"}
L.tick(st, X)
gone = {thruster = 1}
L.tick(st, X); assert(st.liner.step == "build" and hub.request_missing_construction_materials == false and asked.nauvis.thruster == 1, "its last part is ordered by name")
st.ship.p.space_location, st.ship.to = {name = "nauvis"}, "vulcanus"
L.tick(st, X); assert(not next(asked.nauvis), "one silo: the hauler's load goes first")
st.twin = {e = {valid = true}}
L.tick(st, X); assert(asked.nauvis.thruster == 1, "with a second silo it does not wait for that")
st.trips[2] = {world = "fulgora", step = "kit"}
L.tick(st, X); assert(not next(asked.nauvis), "a landing kit goes before it, second silo or not")
st.trips[2] = nil
L.tick(st, X); assert(asked.nauvis.thruster == 1, "and then it goes on")
st.twin, st.ship.p.space_location, st.ship.to = nil, nil, nil
gone = {}
L.tick(st, X); assert(not next(asked.nauvis) and st.liner.step == "run" and #st.liner.p.schedule.records == 2 and L.serves(st, st.trips[1]) and not L.serves(st, {}), "two stops for good")
-- every group of conditions looks at the magazines, but for the last way out
for i, r in ipairs(st.liner.p.schedule.records) do
  local groups, ok = 1, {}
  for k, c in ipairs(r.wait_conditions) do
    if k > 1 and c.compare_type == "or" then groups = groups + 1 end
    if c.type == "item_count" and c.condition.first_signal.name == "firearm-magazine" then ok[groups] = true end
    assert(c.type ~= "fuel_full" and c.type ~= "damage_taken", "never comes true, or for the wrong reason")
  end
  assert(ok[1] and ok[2], "leaves without magazines")
end
L.tick(st, X)
assert(asked.nauvis["iron-plate"] == 1000 and not asked.nauvis.inserter, "plates for magazines first")
mags = 1000; L.tick(st, X)
assert(asked.nauvis["iron-plate"] == nil, "enough magazines: no more plates")
assert(asked.nauvis["steel-plate"] == nil and asked.nauvis.inserter == 3, "what the hauler brings is not ordered twice")
assert(asked.nauvis.concrete <= 2000 and asked.nauvis.concrete > 1000, "as far as the hold goes")
assert(asked.vulcanus[P] == 640, "the packs that lie there")
aboard = {}; st.liner.list = nil; game.tick = 6100; L.tick(st, X)
st.liner.at = nil; game.tick = 6600; L.tick(st, X)
assert(asked.nauvis["steel-plate"] == 500, "but it is once the hauler no longer has it aboard")
local n = asked.n
game.tick = 9000; L.tick(st, X); assert(asked.n == n, "the same list is not written again while the silo loads for it")
game.tick = 15000; L.tick(st, X); assert(asked.n == n + 1, "but when nothing comes of it")
st.ship.pick = 1
st.liner.p.space_location = {name="vulcanus"}
L.tick(st, X)
assert(not next(asked.vulcanus), "the liner relinquishes a rocket already reserved for the engineer")

local H = require("handoff")
local function store(items)
  return {valid=true, get_inventory=function() return {get_item_count=function(k) return items[k] or 0 end} end}
end
local stock = {fuel=100, plates=100}
prototypes.recipe = {["rocket-part"]={ingredients={{name="fuel",amount=1},{name="plates",amount=1}}}}
local col = {pad=store{fuel=2},silo=store{fuel=2}}
col.silo.rocket_parts = 46
local gap = H.ride_gap(col, {STOCK=stock})
assert(gap.plates==4 and not gap.fuel, "count only the silo and the pad")
local s = {load={}, first={}, all={}}
local wait, rewrite = H.reserve(s, gap, {plates=3})
assert(wait and rewrite and s.all.plates==4 and s.first.plates==4)
assert(not H.reserve(s, gap, {plates=4}), "the last four parts pay for the ride")
assert(not next(H.ride_gap(col, {STOCK={}})), "local rocket production")
col.silo.rocket_silo_status = defines.rocket_silo_status.rocket_ready
assert(not next(H.ride_gap(col, {STOCK=stock})), "a ready rocket needs no extra delivery")

-- what is set aside for its next stop: only while it is under way, and only as much as the load lacks
st.liner.p.space_location = {name = "nauvis"}; assert(not L.lends(st), "at home its plates are its own")
st.liner.p.space_location = {name = "vulcanus"}; assert(L.lends(st))
st.liner.p.space_location = nil; assert(L.lends(st), "in flight")
st.liner.step = "build"; assert(not L.lends(st), "a ship that is being built needs its parts"); st.liner.step = "run"
local lent, left = {["iron-plate"] = 974}, {["iron-plate"] = 0, pipe = 7}
L.borrow(lent, left, {["iron-plate"] = 818, pipe = 5})
assert(left["iron-plate"] == 818 and lent["iron-plate"] == 156 and left.pipe == 7)
L.borrow(lent, left, {["iron-plate"] = 1000})
assert(left["iron-plate"] == 974 and lent["iron-plate"] == 0, "never more than lies there")

-- The hauler's rocket may use its own stock even with a liner waiting beside it.
st.liner.p.space_location = {name = "nauvis"}
st.standing, st.standing_more = {{"plate", 10}}, {{"plate", 6}}
local free = {plate = 14}
local order, share = L.reserve(st, free)
assert(free.plate == 0 and order[1][2] == 2, "the home build cannot spend reserved stock")
L.borrow(share, free, {plate = 8})
assert(free.plate == 8 and share.plate == 2)
free.plate = 0
L.borrow(share, free, {plate = 8})
assert(free.plate == 2 and share.plate == 0, "leave the liner's four plates alone")

-- A saved single route comes home with science just as two more colonies open.
local o = st.liner
local G, F = "agricultural-science-pack", "electromagnetic-science-pack"
prototypes.space_location = {nauvis = {solar_power_in_space = 100}, vulcanus = {solar_power_in_space = 200},
  gleba = {solar_power_in_space = 80}, fulgora = {solar_power_in_space = 50}}
local function colony(world, pack)
  package.loaded.colony.PLANET[world] = {PACK = pack}
  return {world = world, step = "run", col = {landed = 1, pad = {valid = true}, silo = {valid = true},
    stock_seen = {[pack] = 600}, want = {}}}
end
local v, g, f = colony("vulcanus", P), colony("gleba", G), colony("fulgora", F)
st.trips = {v, g, f, colony("aquilo", "cryogenic-science-pack")}
st.trips[4].step = "commission"
st.ship = ship("nauvis")
local function visit(world, elapsed)
  game.tick = game.tick + (elapsed or 600)
  o.p.space_location = world and {name = world}
  L.tick(st, X)
end
local function roundtrip(t)
  visit(nil)
  assert(L.serves(st, t), "keep the route in flight")
  visit(t.world)
  visit(nil)
  assert(not L.serves(st, t), "release the silo to industrial pickups on the return leg")
  visit("nauvis")
end
st.cfg = {recurring_liner = false}
visit("nauvis")
assert(L.serves(st, v) and not o.multi and o.p.schedule.records[2].station == "vulcanus", "fixed schedule opt-out")
st.cfg.recurring_liner = nil
o.route, o.at, o.had = nil, nil, 400
visit("nauvis")
assert(v.first == game.tick and not g.first, "credit the previous destination before rotating")
assert(o.big and o.step == "build" and o.p.paused, "grow before the first dim route")
assert(not L.serves(st, g) and not next(asked.nauvis), "keep other shipping available during growth")
gone = {["solar-panel"] = 1}
visit("nauvis")
assert(o.step == "build" and ground("solar-panel") == 1)
gone = {}
visit("nauvis")
visit("nauvis")
assert(L.serves(st, g) and not L.serves(st, v) and o.p.schedule.records[2].station == "gleba")
assert(asked.gleba[G] == 600 and not o.p.paused)
local schedule = o.p.schedule
visit("nauvis")
assert(o.p.schedule == schedule, "do not restart the dwell timer")
roundtrip(g)
assert(L.serves(st, f) and asked.fulgora[F] == 600)
roundtrip(f)
assert(L.serves(st, v), "two other busy colonies cannot starve Vulcanus")

-- The labs are out of one pack: its colony goes before the next in turn, with a small load too, three times out of four.
do
  local keep = {o.last, o.route, f.col.stock_seen[F], g.col.stock_seen[G]}
  lacking[F], f.col.stock_seen[F] = true, 60
  o.last, o.route, o.urged = 3, 0, nil
  visit("nauvis"); assert(L.serves(st, f) and asked.fulgora[F] == 60, "sixty that are missing before six hundred that are not")
  for _ = 1, 2 do o.last, o.route = 3, 0; visit("nauvis"); assert(L.serves(st, f), "again while the labs still stand") end
  o.last, o.route = 3, 0
  visit("nauvis"); assert(not L.serves(st, f), "then the others have their turn")
  -- two that are missing take turns
  lacking[G] = true
  o.last, o.route, o.urged = 3, 0, nil
  visit("nauvis"); assert(L.serves(st, g))
  o.last, o.route = 2, 0
  visit("nauvis"); assert(L.serves(st, f), "not the one it came from")
  lacking[G] = nil
  lacking[F], f.col.stock_seen[F] = nil, keep[3]
  o.last, o.route, o.urged, o.list = 3, 1, nil, nil
  visit("nauvis")
end

-- A passenger or a hauler collecting industrial cargo preempts the local silo.
st.ship.route, st.ship.pick = 2, 3
roundtrip(v)
assert(L.serves(st, v) and not next(asked.nauvis), "the hauler has priority at both ends")
st.ship.route, st.ship.pick = nil, nil
roundtrip(v)
visit(nil)
visit("gleba")
st.ship.pick = 2
visit("gleba", 60)
assert(not next(asked.gleba), "cancel an existing request promptly at the second colony")
visit(nil, 540)
visit("nauvis")
assert(L.serves(st, f))

-- During commissioning only supply demand remains. A different ship's cargo cannot cover it.
st.ship.pick, st.ship.route = nil, nil
v.col.stock_seen, g.col.stock_seen, f.col.stock_seen = {}, {}, {}
v.col.want, f.col.want, aboard = {concrete = 2000}, {drill = 6}, {drill = 6}
roundtrip(f)
assert(o.p.paused and asked.nauvis.concrete == 2000, "wait for useful cargo")
v.col.want.belt = 500
visit("nauvis")
assert(not asked.nauvis.belt, "late changes still fit the same twenty stacks")
visit("nauvis", 60000)
assert(L.serves(st, f) and asked.nauvis.drill == 6, "rotate after one unfilled load")
liner.drill = 6
visit("nauvis")
assert(not o.p.paused, "a replacement load alone is a useful flight")
v.col.want, f.col.want = {}, {}
st.trips[4].step = "run"
roundtrip(f)
assert(o.p.paused and not L.serves(st, f) and not L.serves(st, st.trips[4]) and not st.standing_more, "idle instead of flying to Aquilo")
liner[P], g.col.stock_seen[G] = 2000, 500
visit("nauvis")
assert(o.p.paused, "science remaining from other routes counts against the hold")
liner[P] = 0
st.cfg, st.pad = {export_kit = true}, store{[G] = 1000}
visit("nauvis")
assert(o.p.paused, "the pad already has enough")
st.pad = store{[G] = 700}
visit("nauvis")
assert(L.serves(st, g) and asked.gleba[G] == 300 and not o.p.paused, "fresh science restarts the line")
st.silo.use_transitional_requests = false
visit("nauvis")
assert(not next(asked.nauvis) and not next(st.standing_more), "a manual load can use home stock")
st.silo.use_transitional_requests = true
st.ship = nil
visit("nauvis")
assert(asked.nauvis.pipe and L.serves(st, g), "keep running while the hauler is unavailable")

-- Fuel for a rocket that home has no use for is no reason to fly.
local PL = package.loaded.colony.PLANET
PL.vulcanus.STOCK = {fuel = 100}
st.pad = store{[P] = 1000}
v.col.want, v.col.stock_seen, g.col.stock_seen, f.col.stock_seen = {fuel = 60}, {[P] = 900}, {}, {}
o.last, o.route, o.urged = 3, 0, nil
visit("nauvis")
assert(not L.serves(st, v) and o.p.paused, "the pad is full of its packs")
st.pad = store{}
visit("nauvis")
assert(L.serves(st, v) and asked.nauvis.fuel == 60)
-- Packs wait for the parts of the rocket that is to lift them, but not for ever.
v.col.silo.rocket_parts, v.col.silo.rocket_silo_status = 1, 0
visit("nauvis"); assert(o.p.paused, "forty lie there, forty-nine are missing")
liner.fuel = 20
visit("nauvis"); assert(not o.p.paused, "enough with what is aboard")
liner.fuel = nil
visit("nauvis", 36001); assert(not o.p.paused, "whatever there is after ten minutes")
-- Gleba lays while the ship flies: an empty chest does not keep it at home when the labs stand.
lacking[G], g.first, v.col.want = true, 1, {}
v.col.stock_seen = {}
o.last, o.route, o.urged = 2, 0, nil
visit("nauvis")
assert(L.serves(st, g) and not o.p.paused and asked.gleba[G] == 200)
-- What guns are made of comes beside the packs, not only when there are none.
do
  local Ex = require("exports"); local was = Ex.liner_pick
  Ex.liner_pick = function(_, t) return t.world == "gleba" and {name = "carbon-fiber", target = 400, amount = 400} or nil end
  st.pad = store{}; g.col.stock_seen, g.col.want, lacking[G], g.first = {[G] = 900}, {}, true, 1
  o.last, o.route, o.urged = 1, 0, nil; visit("nauvis"); assert(L.serves(st, g))
  assert(asked.gleba[G] == 900 and asked.gleba["carbon-fiber"] == 400, "both on one visit")
  Ex.liner_pick, lacking[G] = was, nil
end
-- Everything is learnt: no flight for belts or packs.
do
  st.pad = store{}; v.col.want, v.col.stock_seen = {pipe = 3}, {[P] = 900}
  g.col.stock_seen, f.col.stock_seen, g.col.want, f.col.want, lacking[G], lacking[F] = {}, {}, {}, {}, nil, nil
  o.last, o.route, o.urged = 3, 0, nil; visit("nauvis"); assert(L.serves(st, v))
  X.learnt = function() return true end
  o.last, o.route, o.urged = 3, 0, nil; visit("nauvis"); assert(not L.serves(st, v) and o.p.paused, "its rockets are for the last ship")
  X.learnt = nil
end
-- Stuck over a colony: the rocket that stands loaded for it goes up, and later the ship is torn loose.
do
  local t = v
  st.ship, st.cfg, st.liner = ship("nauvis"), {}, o
  st.trips = {v}; o.route, o.multi = 1, true
  defines.cargo_destination = {station = 1}
  local shot, rocket = 0, {is_empty = function() return false end}
  t.col.hand, t.col.silo = nil, {valid = true, rocket_silo_status = 7, get_inventory = function() return rocket end, launch_rocket = function() shot = shot + 1; return true end}
  o.p.space_location = {name = "vulcanus"}; visit("vulcanus"); assert(shot == 0)
  visit("vulcanus", L.LOADED + 600); assert(shot == 1, "a loaded rocket is sent after ten minutes")
  local plan = o.p.schedule
  visit("vulcanus", 600 * math.ceil(L.STUCK / 600)); assert(o.p.schedule ~= plan and o.p.schedule.current == 1 and o.p.schedule.records[1].station == "nauvis", "torn loose")
end
print("ok")
