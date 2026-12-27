-- Path: tests/forge_wire.lua | Purpose: Check that an early pole chain can escape a narrow approach before steel poles exist.
local E, T = require("engine"), require("terrain")
local wood = "small-electric-pole"
prototypes = {entity = {[wood] = {tile_width = 1, tile_height = 1}}}
T.ready = function() return true end
T.clear = function() return true end
T.firm = function(x, y) return x < 270 or x > 280 or math.abs(y) > 36 end
E.log = function(row) error(row.event) end
local start = {n = wood, x = 0.5, y = 0.5}
local target = {n = wood, x = 320.5, y = 0.5}
local st = {pole = wood, grid = {{x = start.x, y = start.y, e = start, r = 7.5},
  {x = 316, y = 0, e = {n = "big-electric-pole"}, r = 32}}, occ = {}, fl = {}}
E.claim(st, {start, target})
local run = E.wire(st, target.x, target.y, 7.5)
assert(run.dep == start and #run > 0)
local prev = start
for _, e in ipairs(run) do
  assert(e.n == wood and T.firm(math.floor(e.x), math.floor(e.y)))
  assert((e.x - prev.x)^2 + (e.y - prev.y)^2 <= 7.5^2)
  prev = e
end
assert((target.x - prev.x)^2 + (target.y - prev.y)^2 <= 7.5^2)

-- Regression: odd-aligned big-pole escape through a tight belt wall when even grid spots are occupied
prototypes.entity["big-electric-pole"] = {tile_width = 2, tile_height = 2}
prototypes.entity["medium-electric-pole"] = {tile_width = 1, tile_height = 1}
T.firm = function() return true end
local st2 = {grid = {{x = 0, y = 0, e = {n = "big-electric-pole"}, r = 32}}, occ = {}, fl = {}}
-- Block every tile in a 14-tile band x in [20, 34] except a 2x2 odd-aligned hole at (25, 0)..(26, 1)
for a = 18, 36 do for b = -70, 70 do
  if not (a >= 25 and a <= 26 and b >= 0 and b <= 1) then st2.occ[a * 4096 + b] = "belt" end
end end
local run2 = E.wire(st2, 48.5, 0.5, 9)
assert(#run2 > 0, "odd-aligned big-pole span must bridge walled-in target without wire_gap")
