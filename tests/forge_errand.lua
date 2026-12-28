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
assert(H.urgent{kind = "camp"} and H.urgent{kind = "freight"} and H.urgent{kind = "pad"} and H.urgent{kind = "shop", first = true})
assert(not H.urgent{kind = "shop"} and not H.urgent{kind = "c-iron3-mine", first = false})
-- the chest of a bench: with nothing short it counts for more the longer it is empty
local st, bench = {short = {}}, {give = {["processing-unit"] = 0.15}}
local function fill(lack) return {item = "electronic-circuit", keep = 800, lack = lack} end
local f = fill(800)
assert(H.feed(st, bench, f, 0, 600, 0) == 200 and H.feed(st, bench, f, 0, 600, 4000) == 1200 and H.feed(st, bench, f, 300, 600, 4020) == 60 and not f.dry_t)
-- when the factory lacks what it makes, it comes before other work and before it is empty, but not for a handful
st.short["processing-unit"] = 92
assert(H.feed(st, bench, fill(800), 0, 600, 0) == 15000 and H.feed(st, bench, fill(650), 150, 600, 0) == 15000)
assert(H.feed(st, bench, fill(500), 300, 600, 0) == 60 and H.feed(st, bench, fill(800), 0, 40, 0) == 200)
st.short = {["steel-plate"] = 50}
assert(H.feed(st, bench, fill(800), 0, 600, 0) == 200)
-- what has lain in the bag for half an hour beats a hot errand next door, however far it is; younger work does not
assert(H.stale(90000, 3000) == 0 and H.stale(110000, 3000) / 3060 > 15000 / 760 and H.stale(110000, 0) > 0)
-- ore for a bench whose product the factory lacks is worth a walk; without that need, or with the chest full, it is not
local mixer = {on = true, give = {concrete = 0.75}, fill = {{item = "iron-ore", keep = 60, lack = 60}, {item = "stone-brick", keep = 300}}}
local yard = {short = {concrete = 200}, benches = {mixer}}
assert(H.dug(yard, "iron-ore") and not H.dug(yard, "stone-brick") and not H.dug(yard, "stone"))
yard.short = {}; assert(not H.dug(yard, "iron-ore"))
yard.short, mixer.fill[1].lack = {concrete = 200}, nil; assert(not H.dug(yard, "iron-ore"))
-- the chest beside the silo as before
assert(H.feed(st, {give = {["rocket-part"] = 0}, silo = true}, {keep = 100, lack = 100}, 0, 20, 0) == 15000)
-- two machines side by side share what the engineer brings, and one with plenty leaves it to the other
local a, b2, r2 = {item = "green", lack = 800, has = 0}, {item = "green", lack = 700, has = 100}, {item = "red", lack = 80, has = 5}
local two = {fill = {a, b2, r2}}
local function held(f) return f.has end
assert(H.share(two, a, 600, held) == 350 and H.share(two, b2, 600, held) == 250, "both end up with 350")
b2.has = 700; assert(H.share(two, a, 600, held) == 600 and H.share(two, b2, 600, held) == 0)
b2.has = nil; assert(H.share(two, a, 600, held) == 600, "a chest that does not stand yet gets no share")
assert(H.share(two, r2, 300, held) == 80 and H.share(two, r2, 30, held) == 30)
-- a well far off that waits for three pipes: after five minutes worth more than a cell full of work round the corner
assert(H.vital{kind = "c-crude"} and H.vital{kind = "jack"} and not H.vital{kind = "c-iron-mine"} and not H.vital{kind = "steam"} and H.vital({kind = "steam"}, true) and not H.vital({kind = "c-iron-mine"}, true))
local far = 370 / 0.15
assert(H.overdue(17000, far) == 0 and H.overdue(19000, far) / (far + 60) > 220 / (10 / 0.15 + 60))
print("ok")
