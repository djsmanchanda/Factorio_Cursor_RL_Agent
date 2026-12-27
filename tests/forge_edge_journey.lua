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
M.tend, M.ready = function() return 0, {} end, function() return ready, "guns" end
local brew = M.brew
M.brew = function() end
local hub, at, asked = {}, "nauvis", nil
local X = {where = function() return at end, holds = function(_, n) return hub[n] or 0 end, fly = function(st, to) st.ship.to, at = to, nil end,
  orders = function(_, _, list, from) asked = {list = list, from = from} end}
local ents, tiles = Polar.plan(true)
local st = {cfg = {edge = true}, t0 = 0, trips = {{step = "run"}, {step = "find"}}, ship = {polar = true, ents = ents, tiles = tiles, p = {hub = {}, force = {}}}}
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
tick(); assert(asked.list["cargo-bay"] == 1 and not asked.list[M.GUN] and not asked.list["steel-plate"], "nothing for the hold before it is built")
missing = {[M.GUN] = 4}; tick()
local shells, rockets = M.stores[M.SHELL], M.stores.rocket
assert(asked.from == "nauvis" and not asked.list[M.SHELL] and not asked.list.rocket and asked.list["steel-plate"] == 5 * M.BATCH
  and asked.list.explosives == 3 * M.BATCH and asked.list["iron-plate"] == 2 * M.BATCH, "one batch of each recipe, sharing explosives")
for n, q in pairs(M.stores) do hub[n] = q end
hub[M.SHELL], hub["steel-plate"], hub["copper-cable"], hub.explosives = shells - 1, 5, 10, 2
tick(); assert(st.edge.step == "stock" and not next(asked.list), "waits for the last of them, with nothing more to ask for")
hub[M.SHELL] = shells; tick(); assert(st.edge.step == "arm" and st.ship.to == "aquilo" and not next(asked.list))
for n, q in pairs(M.need) do assert(q < M.stores[n], n .. ": the way to Aquilo takes some") end
at, missing = "aquilo", {[M.GUN] = 4}
tick(); assert(st.ship.edge and st.edge.step == "arm" and asked.from == "aquilo" and asked.list[M.GUN] == 4)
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
print("edge journey: ok")
