-- Path: tests/forge_edge_journey.lua | Purpose: The steps of the last journey in their order, with what each one asks of the ground and what it must not begin without.
package.path = "./?.lua;" .. package.path
script, defines = {register_metatable = function() end}, {inventory = {hub_main = 1, turret_ammo = 2}}
local SIZE = {["solar-panel"] = {3, 3}, ["gun-turret"] = {2, 2}, ["rocket-turret"] = {3, 3}, ["railgun-turret"] = {3, 5}, ["steam-turbine"] = {3, 5}, ["nuclear-reactor"] = {5, 5}}
local log, tech = {}, {researched = false}
package.loaded.engine = {size = function(n) local s = SIZE[n] or {1, 1}; return s[1], s[2] end, log = function(e) log[#log + 1] = (e.event or "") .. ":" .. (e.step or e.name or "") end,
  force = function() return {technologies = setmetatable({}, {__index = function() return tech end})} end}
for _, m in ipairs{"terrain", "router", "tech", "design", "mrp", "hand", "blocks", "colony"} do package.loaded[m] = {} end
local S = require("space")
local M, Polar = require("edge"), require("polar")
game, storage = {tick = 0}, {}
local missing = {}
S.lay, S.missing = function() return 0 end, function() return missing end
local ready = false
M.tend, M.ready = function() return 0, {} end, function() return ready, "guns" end
local hub, at, asked = {}, "nauvis", nil
local X = {where = function() return at end, holds = function(_, n) return hub[n] or 0 end, fly = function(st, to) st.ship.to, at = to, nil end,
  orders = function(_, _, list, from) asked = {list = list, from = from} end}
local ents, tiles = Polar.plan(true)
local st = {cfg = {edge = true}, t0 = 0, trips = {{step = "run"}, {step = "find"}}, ship = {polar = true, ents = ents, tiles = tiles, p = {hub = {}, force = {}}}}
local function tick() game.tick = game.tick + 3600; return M.tick(st, X) end
assert(not tick(), "not before the technology"); tech.researched = true
assert(not tick(), "not while a colony is still to be founded"); st.trips[2].step = "run"
st.ship.to = "gleba"; assert(not tick(), "not in the middle of a delivery"); st.ship.to = nil
assert(tick() and st.edge.step == "stock" and asked.from == "nauvis", "stores come from home")
assert(asked.list[M.SHELL] and not asked.list[M.GUN], "railguns are not made at home")
for n, q in pairs(st.edge.kit) do assert(q > 0, n); hub[n] = q end
assert(st.edge.kit["space-platform-foundation"] > 50)
hub[M.SHELL] = hub[M.SHELL] - 1; tick(); assert(st.edge.step == "stock" and asked.list[M.SHELL] == M.stores[M.SHELL], "waits for the last of them")
hub[M.SHELL] = hub[M.SHELL] + 1; tick(); assert(st.edge.step == "arm" and st.ship.to == "aquilo" and not next(asked.list))
tick(); assert(not st.ship.edge, "no refit in flight")
at, missing = "aquilo", {[M.GUN] = 4}
tick(); assert(st.ship.edge and st.edge.step == "arm" and asked.from == "aquilo" and asked.list[M.GUN] == 4)
ready, missing = true, {}
tick(); assert(st.edge.step == "fly" and st.ship.to == M.PLACE)
tick(); assert(not st.miles)
at = M.PLACE; tick(); assert(st.miles.edge and st.edge.step == "done" and log[#log - 1] == "milestone:edge")
assert(not tick(), "the ship is free again")
print("edge journey: ok")
