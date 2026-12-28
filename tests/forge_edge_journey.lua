-- Path: tests/forge_edge_journey.lua | Purpose: The steps of the last journey in their order, with what each one asks of the ground and what it must not begin without.
package.path = "./?.lua;" .. package.path
script, defines = {register_metatable = function() end}, {inventory = {hub_main = 1, turret_ammo = 2}}
local SIZE = {["solar-panel"] = {3, 3}, ["gun-turret"] = {2, 2}, ["rocket-turret"] = {3, 3}, ["railgun-turret"] = {3, 5}, ["steam-turbine"] = {3, 5}, ["nuclear-reactor"] = {5, 5}}
local log, tech = {}, {researched = false}
package.loaded.engine = {size = function(n) local s = SIZE[n] or {1, 1}; return s[1], s[2] end, log = function(e) log[#log + 1] = (e.event or "") .. ":" .. (e.step or e.name or "") end,
  force = function() return {technologies = setmetatable({}, {__index = function() return tech end})} end}
for _, m in ipairs{"terrain", "router", "tech", "design", "mrp", "hand", "blocks", "colony"} do package.loaded[m] = {} end
package.loaded.tech.locked = function() return true end
prototypes = {recipe = {
  ["railgun-ammo"] = {ingredients = {{name = "steel-plate", amount = 5}, {name = "copper-cable", amount = 10}, {name = "explosives", amount = 2}}, products = {{amount = 1}}},
  rocket = {ingredients = {{name = "explosives", amount = 1}, {name = "iron-plate", amount = 2}}, products = {{amount = 1}}},
  ["firearm-magazine"] = {ingredients = {{name = "iron-plate", amount = 4}}, products = {{amount = 1}}}}}
local S = require("space")
local M, Polar = require("edge"), require("polar")
game, storage = {tick = 0}, {}
local missing = {}
S.lay, S.missing = function() return 0 end, function() return missing end
local ready = false
local real_ready = M.ready
M.tend, M.ready = function() return 0, {} end, function() return ready, "guns" end
local brew = M.brew
M.brew = function() end
local hub, at, asked = {}, "nauvis", nil
local X = {where = function() return at end, holds = function(_, n) return hub[n] or 0 end, fly = function(st, to) st.ship.to, at = to, nil end,
  orders = function(_, _, list, from) asked = {list = list, from = from} end}
local ents, tiles = Polar.plan(true)
local st = {cfg = {edge = true}, t0 = 0, trips = {{step = "run"}, {step = "find"}}, ship = {polar = true, ents = ents, tiles = tiles, p = {hub = {get_inventory = function() return {count_empty_stacks = function() return 60 end} end}, force = {}}}}
local function tick() game.tick = game.tick + 3600; return M.tick(st, X) end
assert(not tick(), "not before the technology"); tech.researched = true
assert(not tick(), "not while a colony is still to be founded"); st.trips[2].step = "run"
st.ship.to = "gleba"; assert(not tick(), "not in the middle of a delivery"); st.ship.to = nil
assert(tick() and st.edge.step == "kit" and asked.from == "nauvis" and not st.ship.edge, "the parts come first, from home")
assert(not asked.list[M.GUN], "railguns are not made at home")
assert(asked.list["assembling-machine-3"] == 2 and asked.list["speed-module"] == 8, "both ammunition machines are refitted")
assert(st.edge.kit["space-platform-foundation"] > 50)
for n, q in pairs(st.edge.kit) do assert(q > 0, n); hub[n] = q end
tick(); assert(st.edge.step == "stock" and st.ship.edge, "refit over home: only the new hull has room for the stores")
missing = {[M.GUN] = 4, ["cargo-bay"] = 1}
tick(); assert(asked.list["cargo-bay"] == hub["cargo-bay"] + 1 and not asked.list[M.GUN] and not asked.list["steel-plate"], "nothing for the hold before it is built")
-- One machine aboard, one still to come: the order is for two, home makes one, and both are off the lists once it is there.
do
  local AM, was = "assembling-machine-3", hub["assembling-machine-3"]
  local function due(n) for _, q in ipairs(st.standing) do if q[1] == n then return q[2] end end end
  hub[AM], missing = 1, {[M.GUN] = 4, [AM] = 1}
  tick(); assert(asked.list[AM] == 2 and due(AM) == 1 and st.edge.step == "stock", "what lies aboard is no part of what is missing")
  hub[AM], missing = was, {[M.GUN] = 4}
  tick(); assert(not asked.list[AM] and not due(AM), "the old order is gone")
end
missing = {[M.GUN] = 4}; tick()
local shells, rockets = M.stores[M.SHELL], M.stores.rocket
assert(asked.from == "nauvis" and not asked.list[M.SHELL] and not asked.list.rocket and asked.list["steel-plate"] == 5 * M.BATCH
  and asked.list.explosives == 3 * M.BATCH and asked.list["iron-plate"] == 2 * M.BATCH, "one batch of each recipe, sharing explosives")
local due = {}; for _, q in ipairs(st.standing) do due[q[1]] = q[2] end
assert(due["copper-cable"] == 10 * M.BATCH and due["firearm-magazine"] == M.stores["firearm-magazine"], "home makes what is on the list")
for n, q in pairs(M.stores) do hub[n] = q end
hub[M.SHELL], hub["steel-plate"], hub["copper-cable"], hub.explosives = shells - 1, 5, 10, 2
tick(); assert(st.edge.step == "stock" and not next(asked.list), "waits for the last of them, with nothing more to ask for")
hub[M.SHELL] = shells; tick(); assert(st.edge.step == "arm" and st.ship.to == "aquilo" and not next(asked.list))
for n, q in pairs(M.need) do assert(q < M.stores[n], n .. ": the way to Aquilo takes some") end
at, missing = "aquilo", {[M.GUN] = 4}
tick(); assert(st.ship.edge and st.edge.step == "arm" and asked.from == "aquilo" and asked.list[M.GUN] == 4)
-- Whole and too short of shells for the way: home for more after a while, and back.
do
  local was = M.ready
  missing = {}
  M.ready = function() return false, M.SHELL end
  tick(); assert(st.edge.step == "arm", "it may be only for a moment")
  tick(); tick(); assert(st.edge.step == "restock" and st.ship.to == "nauvis", "nothing there fills it up")
  at = "nauvis"; hub[M.SHELL] = 600; tick(); assert(st.edge.step == "stock"); tick(); assert(st.edge.step == "stock" and asked.from == "nauvis")
  hub[M.SHELL] = shells; tick(); assert(st.edge.step == "arm" and st.ship.to == "aquilo"); at = "aquilo"
  M.ready = was
end
ready, missing = true, {}
tick(); assert(st.edge.step == "fly" and st.ship.to == M.PLACE)
tick(); assert(not st.miles)
at = M.PLACE; st.ship.p.last_visited_space_location = {name = "aquilo"}
tick(); assert(not st.miles, "the location changed before the platform completed the trip")
st.ship.p.last_visited_space_location = {name = M.PLACE}
st.ship.p.speed = 1
tick(); assert(not st.miles, "wait until the ship is stationary")
st.ship.p.speed = 0
tick(); assert(st.miles.edge and st.edge.step == "done" and log[#log - 1] == "milestone:edge")
assert(not tick(), "the ship is free again")
-- The machine beside the hub: what is lacking most first, one kind to its end, then back to magazines.
defines.inventory.hub_main = 1
M.brew = brew
local recipe, crafting, on = M and "firearm-magazine", false, {}
local function arm(n) return {valid = true, filter_slot_count = 5, held_stack = {}, set_filter = function(i, v) on[n .. i] = v end, get_or_create_control_behavior = function() on[n] = on[n] or {}; return on[n] end} end
for _, e in ipairs(st.ship.ents) do
  if e.recipe == "firearm-magazine" and e.x < 0 then
    e.e = {valid = true, get_recipe = function() return {name = recipe} end, is_crafting = function() return crafting end, get_item_count = function() return 0 end, set_recipe = function(n) recipe = n; return {} end}
  elseif e.above == 0 and e.gate == "iron-plate" then e.e = arm("feed") elseif e.x == -0.5 and e.y == 4.5 then e.e = arm("out") end
end
package.loaded.engine.force = function() return {recipes = setmetatable({}, {__index = function() return {enabled = true} end})} end
hub = {["steel-plate"] = 500, ["copper-cable"] = 500, explosives = 500, ["iron-plate"] = 500, rocket = 10, [M.SHELL] = 0}
local p = {hub = {get_inventory = function() return {get_item_count = function(n) return hub[n] or 0 end, insert = function() end} end}}
local want = {[M.SHELL] = 20, rocket = 40}
crafting = true; M.brew(p, st.ship.ents, want); assert(recipe == "firearm-magazine", "what is begun is finished"); crafting = false
assert(M.brew(p, st.ship.ents, want) == M.SHELL and recipe == M.SHELL and on.feed1 == "steel-plate" and on.feed3 == "explosives" and on.out.circuit_enable_disable == false)
hub[M.SHELL] = 10; assert(M.brew(p, st.ship.ents, want) == M.SHELL, "no change halfway")
hub[M.SHELL] = 20; assert(M.brew(p, st.ship.ents, want) == "rocket" and on.feed3 == nil)
hub.explosives = 0; assert(M.brew(p, st.ship.ents, want) == nil and recipe == "firearm-magazine" and on.feed1 == "iron-plate" and on.out.circuit_enable_disable == true)
-- A ship of its own: drawn once Aquilo sends packs and chips are spare, built and loaded while the studies run, and off as soon as the last one is learnt and the guns are there.
do
  local list_of, published, asked2, flown = nil, nil, nil, {}
  local Yard = {can = function() return true end, publish = function(_, w) published = w end}
  tech.researched, missing, ready = false, {}, false
  local cargo, made = {}, 0
  local plat = {valid = true, surface = {}, hub = {get_inventory = function() return {get_item_count = function(n) return cargo[n] or 0 end, get_contents = function() return {} end, count_empty_stacks = function() return 60 end} end}}
  package.loaded.engine.force = function() return {technologies = setmetatable({}, {__index = function() return tech end}), create_space_platform = function(q) made = made + 1; assert(q.name == "Edge"); return plat end} end
  local open = 5
  M.tend, M.brew = function() return open, {} end, function() end
  local aq = {world = "aquilo", step = "run", col = {stock_seen = {}, armory = {ready = false}}}
  local X2 = {Yard = Yard, where = function(v) return v.ship.at end, holds = function(v, n) return v.ship.edge and cargo[n] or 0 end, fly = function(v, to) v.ship.at, v.ship.to = nil, to; flown[#flown + 1] = to end,
    orders = function(v, s, list, from) assert(s.edge and v.ship == s); asked2 = {list = list, from = from}; s.slots = 1 end}
  local yard = {cfg = {edge = true, aquilo_armory = true}, trips = {aq}, stock_seen = {["processing-unit"] = 900, ["low-density-structure"] = 900}, ship = {polar = true, at = "nauvis"}, miles = {}, t0 = 0}
  local function go() game.tick = game.tick + 14400; M.yard(yard, X2) end
  go(); assert(not yard.edge_yard, "Aquilo has sent nothing yet")
  aq.col.stock_seen["cryogenic-science-pack"] = 100
  go(); assert(yard.edge_yard.step == "pack" and published["space-platform-starter-pack"] == 1 and not published[M.GUN] and published["cargo-bay"] == 9 and made == 0)
  do   -- with everything learnt it begins though no pack lies on Aquilo, and with a quarter of the chips
    local late = {cfg = yard.cfg, trips = {{world = "aquilo", step = "run", col = {stock_seen = {}, armory = {}}}}, stock_seen = {["processing-unit"] = 160, ["low-density-structure"] = 80}, ship = {polar = true}, miles = {}, t0 = 0}
    M.yard(late, X2); assert(not late.edge_yard)
    tech.researched = true; M.yard(late, X2); assert(late.edge_yard); tech.researched = false
  end
  yard.stock_seen["space-platform-starter-pack"] = 1; go(); go(); assert(made == 1 and yard.edge_yard.step == "build")
  missing = {["cargo-bay"] = 2, [M.GUN] = 4}; go(); assert(asked2.list["cargo-bay"] == 2 and not asked2.list[M.GUN])
  cargo["cargo-bay"], missing = 1, {["cargo-bay"] = 1, [M.GUN] = 4}; go(); assert(asked2.list["cargo-bay"] == 2 and published["cargo-bay"] == 1, "one aboard, one to come"); cargo["cargo-bay"] = nil
  missing, open = {[M.GUN] = 4}, 4; go(); assert(yard.edge_yard.step == "stock" and asked2.list["steel-plate"] and asked2.list["uranium-fuel-cell"] == 6 and asked2.list["firearm-magazine"] == M.stores["firearm-magazine"])
  do   -- once railguns are known shells come first, and out of the last chips
    local force, chips = package.loaded.engine.force, yard.stock_seen["processing-unit"]
    package.loaded.engine.force = function() local f = force(); f.recipes = {[M.SHELL] = {enabled = true}}; return f end
    yard.stock_seen["processing-unit"], asked2 = 200, nil
    go(); assert(asked2.list["steel-plate"] and asked2.list["copper-cable"] and not asked2.list["firearm-magazine"], "nothing but what shells are made of")
    yard.stock_seen["processing-unit"], asked2 = 50, nil; go(); assert(not (asked2 and asked2.list["steel-plate"]), "not the very last ones")
    package.loaded.engine.force, yard.stock_seen["processing-unit"] = force, chips
  end
  for n, q in pairs(M.stores) do cargo[n] = q end
  go(); assert(yard.edge_yard.step == "stock" and #flown == 0 and not M.tick(yard, X2), "the last study is not learnt")
  tech.researched = true; go(); assert(#flown == 0, "no guns yet")
  aq.col.armory.ready = true; go(); assert(flown[1] == "aquilo" and yard.edge_yard.step == "arm" and M.tick(yard, X2), "the other ship rests")
  yard.edge_yard.at, missing = "aquilo", {[M.GUN] = 4}; go(); assert(asked2.from == "aquilo" and asked2.list[M.GUN] == 4 and aq.col.guest, "its fuel is not for the pad")
  ready, missing = true, {}; go(); assert(yard.edge_yard.step == "fly" and flown[2] == M.PLACE and not aq.col.guest)
  plat.last_visited_space_location, plat.speed = {name = M.PLACE}, 0
  yard.edge_yard.at = M.PLACE; go(); assert(yard.miles.edge and yard.edge_yard.step == "done")
  plat.valid = false; go(); assert(made == 1, "it has arrived"); yard.miles.edge = nil; go(); assert(made == 2 and yard.edge_lost == 1, "a lost one is built again")
end
do   -- a bay that is gone keeps nobody from leaving, a gun does
  local function inv(q) return {get_item_count = function() return q end} end
  local function thing(n, up) return {n = n, e = {valid = up, get_inventory = function() return inv(10) end}} end
  local reach = package.loaded.ship.reach; package.loaded.ship.reach = function() return 1e9 end
  local roles = {boiler = {temperature = 900}, turbine0 = {get_fluid_count = function() return 9 end}, water = {get_fluid_count = function() return 900 end}, reactor = {burner = {remaining_burning_fuel = 9}}}
  local p = {hub = {get_inventory = function() return inv(1e5) end}}
  local ok, why = real_ready(p, {thing(M.GUN, true), thing("cargo-bay", false)}, roles); assert(ok, why)
  ok, why = real_ready(p, {thing(M.GUN, false), thing("cargo-bay", true)}, roles); assert(not ok and why == M.GUN)
  package.loaded.ship.reach = reach
end
print("edge journey: ok")
do   -- a ship whose turbines stand still takes its beacons down, one after the other, and not for a moment's weakness
  local was, gone = defines.entity_status, 0
  defines.entity_status = {low_power = 7, working = 1}
  local function thing(status) return {valid = true, status = status, order_deconstruction = function() gone = gone + 1 end} end
  local am = {n = "assembling-machine-3", e = thing(7)}
  local y = {p = {}, ents = {am, {n = "beacon", e = thing(7)}, {n = "beacon", e = thing(7)}}}
  for _ = 1, 3 do game.tick = game.tick + 1800; assert(not M.shed(y)) end
  am.e.status = 1; game.tick = game.tick + 1800; M.shed(y); am.e.status = 7
  for _ = 1, 3 do game.tick = game.tick + 1800; assert(not M.shed(y)) end
  game.tick = game.tick + 1800; assert(M.shed(y) and gone == 1 and #y.ents == 2)
  for _ = 1, 4 do game.tick = game.tick + 1800; M.shed(y) end
  assert(gone == 2 and #y.ents == 1 and not M.shed(y))
  defines.entity_status = was
end
do   -- all stores together leave room in the hold for the materials of a batch (ten shells to a slot)
  M.tune(9)   -- (bullets are at the eighth level by then)
  local slots = 0
  for n, q in pairs(M.stores) do slots = slots + math.ceil(q / (n == M.SHELL and 10 or 100)) end
  local batch = math.ceil(5 * M.BATCH / 100) + math.ceil(10 * M.BATCH / 200) + math.ceil(2 * M.BATCH / 50)
  assert(slots + batch <= 244 - 8, "the hold is too small: " .. slots .. " + " .. batch)
  -- (an old freighter has forty of its slots full of other things: the ammunition fits beside them, and a batch is as big as what is left takes)
  assert(slots + 47 - 6 <= 239 - 4, "no room beside what a freighter carries: " .. slots)
  prototypes.item = setmetatable({}, {__index = function(_, n) return {stack_size = n == "explosives" and 50 or 100} end})
  local has = {[M.SHELL] = M.stores[M.SHELL], rocket = M.stores.rocket - 300}
  local function parts(room) return M.materials(M.stores, function(n) return has[n] or 0 end, room) end
  assert(parts(nil).explosives == M.BATCH and parts(40).explosives == M.BATCH, "a whole batch into an empty hold")
  local q = parts(5)
  assert(q.explosives <= 150 and q.explosives >= 50 and math.ceil(q.explosives / 50) + math.ceil(q["iron-plate"] / 100) <= 4, "a small one into four free slots")
  assert(parts(1).explosives > 0, "never nothing at all")
end
