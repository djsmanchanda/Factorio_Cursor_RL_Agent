-- Path: tests/forge_outside.lua | Purpose: Sites that only the engineer reaches do not keep idle robots from building (see test_forge_liner.py).
game, storage = {tick = 60000}, {}
defines = setmetatable({}, {__index = function() return {} end})
prototypes = {entity = {}, item = {}}
local any = setmetatable({}, {__index = function() return function() end end})
for _, n in ipairs{"terrain", "router", "blocks", "frame", "design", "tech", "tiers", "grow", "mrp", "hand", "expedition"} do package.loaded[n] = any end
local covered = function(x) return x < 100 end
package.loaded.engine = setmetatable({LATER = 1000, force = function() return "player" end,
  surface = function() return {find_logistic_networks_by_construction_area = function(p) return covered(p[1]) and {{all_construction_robots = 80}} or {} end} end}, {__index = function() return function() end end})
local M = require("fleet")
local function world(near, far, hand)
  local st = {cfg = {scratch = {outside = 40, bulk = 80}}, hand = hand, crew_up = true, units = {}, active = {}}
  for i = 1, near + far do st.units[i] = {ents = {{x = i <= near and 10 or 400, y = 0}}}; st.active[i] = i end
  return st
end
local st = world(10, 70, {away = false})
assert(M.beyond(st) == 30 and not M.outside_full(st), "forty count as before, the other thirty take nobody's place")
st = world(10, 80, {away = false}); assert(M.beyond(st) == 40 and M.outside_full(st), "eighty is all there ever was out there")
st = world(60, 20, {away = false}); assert(M.beyond(st) == 0 and not M.outside_full(st), "there is room for more of them")
st = world(10, 70, {away = false}); st.crew_up = false; assert(M.beyond(st) == 0 and not M.outside_full(st), "nobody but the engineer builds yet")
st = world(10, 70, {away = true}); assert(M.beyond(st) == 70 and not M.outside_full(st), "nobody goes there from another planet")
st = world(10, 70); assert(M.beyond(st) == 0 and not M.outside_full(st))
print("ok")
