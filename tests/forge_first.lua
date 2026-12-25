-- Path: tests/forge_first.lua | Purpose: The freighter goes before a larger science platform. Checked without the game (see test_forge_decks.py); run in forge/belt.
package.path = "./?.lua;" .. package.path
local any = setmetatable({}, {__index = function() return setmetatable({}, {__index = function() return 0 end}) end})
script, defines, prototypes = setmetatable({}, {__index = function() return function() end end}), any, any
storage, game = {}, {tick = 600000}
local packs, steel = 0, 4
local tech = {["space-platform-thruster"] = {researched = false, saved_progress = 0, research_unit_count = 500}, ["planet-discovery-vulcanus"] = {researched = false, saved_progress = 0, research_unit_count = 1000}}
local force = {technologies = tech, get_item_production_statistics = function()
  return {get_flow_count = function(q) return q.name == "steel-plate" and steel * 60 or q.name:find("science") and packs * 60 or 0 end} end}
package.loaded.engine = {force = function() return force end, log = function() end}
for _, m in ipairs{"terrain", "router", "design", "mrp", "hand", "blocks"} do package.loaded[m] = {} end
package.loaded.tech = {locked = function() return false end}
local S = require("space")
local grown
S.enlarge = function() grown = true end
local function case(ship)
  packs, grown = 2, false
  local o = {step = "run", size = 1, up = 0, ents = {}, p = {valid = true, hub = {}}}
  S.grow({orbit = o, ship = ship, miles = {space = 1}, cfg = {plan_every = 30, planets = {"vulcanus"}}, queue = {}, units = {}, stock_seen = {["steel-plate"] = 20000}}, 2)
  return grown
end
assert(not case(nil), "no freighter yet: it goes first")
assert(not case({step = "build"}), "the freighter is being built")
assert(case({step = "ready"}), "it stands, and more white packs are wanted")
