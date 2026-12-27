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
