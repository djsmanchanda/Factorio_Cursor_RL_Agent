-- Path: tests/forge_pipenet.lua | Purpose: A net of pipes is followed tile by tile, underground too, and ends at a pump.
package.path = "./?.lua;" .. package.path
local P = require("pipenet")
local function pipe(x, y) return {n = "pipe", x = x + 0.5, y = y + 0.5} end
local function bury(x, y, d) return {n = "pipe-to-ground", x = x + 0.5, y = y + 0.5, d = d} end
-- west to east: three pipes, a dive of ten tiles, two pipes, a pump, one pipe
local field = {pipe(0, 0), pipe(1, 0), pipe(2, 0), bury(3, 0, 12), bury(13, 0, 4), pipe(14, 0), pipe(15, 0), {n = "pump", x = 17, y = 0.5, d = 12}, pipe(18, 0)}
local shop = {pipe(0, 1), pipe(0, 2)}
local other = {pipe(3, 1), bury(8, 1, 8), bury(8, -5, 0)}   -- (beside the first dive, across the second: neither joins)
assert(#P.net({field, shop, other}, 15.5, 0.5) == 9, "both sides of the dive and the shop, nothing behind the pump")
assert(P.span{P.net({field, shop, other}, 15.5, 0.5)} == 15)
assert(#P.net({field, shop, other}, 18.5, 0.5) == 1, "behind the pump lies another net")
assert(#P.net({field, shop}, -1, 0) == 8 or #P.net({field, shop}, -0.5, 0.5) == 9, "an empty tile stands for the net beside it")
assert(#P.net({field}, 50, 50) == 0)
assert(#P.net({{bury(0, 0, 12), bury(11, 0, 4)}}, 0.5, 0.5) == 1, "eleven tiles are too far to dive")

-- a run that begins at the net: a corner, then straight pipe
local run = {pipe(100, 0), pipe(100, 1), pipe(101, 1), pipe(102, 1), pipe(103, 1), pipe(104, 1)}
local i, dx, dy = P.straight(run, {pipe(0, 0)})
assert(i == 3 and dx == -1 and dy == 0, "the first two with a straight neighbour on either side")
assert(not P.straight(run, {pipe(-P.LIMIT + 99, 0)}), "not further out than the net may reach")
-- A saved workshop may have legacy spans mixed with the router's integer keys.
local R = require("router")
local mixed = {true, x123 = true, ["y-7"] = true}
R.norm_ug(mixed)
assert(mixed[1] and mixed[246] and mixed[-13] and not mixed.x123 and not mixed["y-7"])
print("ok")
