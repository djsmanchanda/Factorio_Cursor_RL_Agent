-- Path: tests/forge_errand.lua | Purpose: The engineer gives up an errand at which there is nothing to do, for a while (see test_forge_errand.py).
package.path = "./?.lua;" .. package.path
storage, prototypes, game = {}, {item = {}, entity = {}, recipe = {}}, {tick = 0}
defines = setmetatable({}, {__index = function(t, k) t[k] = setmetatable({}, getmetatable(t)); return t[k] end})
for _, n in ipairs{"engine", "mrp", "tech", "camp"} do package.loaded[n] = {} end
local H = require("hand")
local h, mall, silo = {}, {what = "mall", x = 18.5, y = 8.5}, {what = "silo", x = 40, y = 8}
local function dull(b, now) return (h.dull and h.dull[H.spot(b.what, b.x, b.y)] or 0) > now end
-- waiting a little is fine
for t = 0, 580, 20 do assert(not H.in_vain(h, mall, t)) end
assert(not dull(mall, 580))
-- then the place is left alone, that errand only, and not for good
assert(H.in_vain(h, mall, 600) and dull(mall, 601) and not dull(silo, 601) and not dull({what = "bench", x = 18.5, y = 8.5}, 601))
assert(not dull(mall, 4200))
-- another errand starts its own count, and the first one is still remembered
assert(not H.in_vain(h, silo, 620) and not H.in_vain(h, silo, 1200))
assert(H.in_vain(h, silo, 1220) and dull(silo, 1221) and dull(mall, 1221))
-- something handed over in between: the count begins anew
h.stand = nil
assert(not H.in_vain(h, mall, 5000)); h.stand = nil; assert(not H.in_vain(h, mall, 5700))
-- what has run out is forgotten
assert(H.in_vain(h, mall, 6300)); local n = 0; for _ in pairs(h.dull) do n = n + 1 end; assert(n == 1, n)
-- what something waits for stays urgent once it is marked on the ground, whatever kind it is; the rest of a factory is not
assert(H.urgent{kind = "camp"} and H.urgent{kind = "freight"} and H.urgent{kind = "shop", first = true})
assert(not H.urgent{kind = "shop"} and not H.urgent{kind = "c-iron3-mine", first = false})
print("ok")
