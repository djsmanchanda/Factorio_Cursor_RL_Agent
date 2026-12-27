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
local near, far = {ents = {{x = 10, y = 0}}}, {ents = {{x = 400, y = 0}}}
local st = world(9, 70, {away = false})
assert(M.beyond(st) == 30 and M.can_open(st, far, 80), "the engineer keeps the ordinary places")
st.active[80] = 80
st.units[80] = far
assert(not M.can_open(st, far, 80), "the next far site cannot consume a robot place in the same pass")
assert(M.can_open(st, near, 80), "robots can still take nearby work")
assert(M.can_open(st, far, 120), "later construction uses its own limit")
assert(M.can_open(st, {ents = far.ents, first = true}, 80), "promoted dependencies still go first")
st = world(10, 80, {away = false})
assert(M.beyond(st) == 40 and not M.can_open(st, far, 80))
st = world(10, 70, {away = false}); st.crew_up = false
assert(M.beyond(st) == 0 and M.can_open(st, far, 80), "nobody but the engineer builds yet")
st = world(10, 70, {away = true})
assert(M.beyond(st) == 70 and not M.can_open(st, far, 120), "nobody goes there from another planet")
assert(M.can_open(st, near, 80) and M.can_open(st, {ents = {}}, 80))
st = world(10, 70); assert(M.beyond(st) == 0 and M.can_open(st, far, 80))
print("ok")
