-- Path: tests/forge_liner.lua | Purpose: The freighter with the fixed schedule: what it loads, when it leaves, and that the hauler's load goes first (see test_forge_liner.py).
package.path = "./?.lua;" .. package.path
storage, defines = {}, {rocket_silo_status = {rocket_ready = 7}, inventory = {rocket_silo_rocket = 3}}
prototypes = {item = setmetatable({}, {__index = function() return {weight = 1000, stack_size = 100} end})}
game = {tick = 6000, forces = {player = {}}}
local P = "metallurgic-science-pack"
local gone = {}
package.loaded.engine = {log = function() end, force = function() return {create_space_platform = function(o) return {valid = true} end} end}
package.loaded.space = {solid = function(t) return t end, lay = function() return 0 end, tend = function() return 0 end, missing = function() return gone end, spare = function() end, bill = function() return {thruster = 1} end}
package.loaded.ship = {KEEP = 1000, AMMO = "firearm-magazine", SPARE = {pipe = 5}, plan = function() return {{n = "thruster"}}, {{9, 9}} end}
package.loaded.colony = {PLANET = {vulcanus = {PACK = P}}}
local L = require("liner")
local asked, mags, aboard = {}, 0, {}
local open = {concrete = 1000}
local X = {silo_open = function() return open end, OUT = 800, FULL = 700, BACK = 480, holds = function(v, n) if v.ship.hauler then return aboard[n] or 0 end return n == "firearm-magazine" and mags or 0 end, orders = function(_, memo, list, from) asked[from] = list; asked.n = (asked.n or 0) + 1 end}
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
L.tick(st, X); assert(st.liner.step == "build" and hub.request_missing_construction_materials == true, "the game asks for the missing parts")
gone = {}
L.tick(st, X); assert(st.liner.step == "run" and #st.liner.p.schedule.records == 2 and L.serves(st, st.trips[1]) and not L.serves(st, {}), "two stops for good")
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
print("ok")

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
