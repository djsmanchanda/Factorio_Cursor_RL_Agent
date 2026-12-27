-- Path: tests/forge_nest.lua | Purpose: Which nest the engineer robs, and from where (see test_forge_nest.py).
package.path = "./?.lua;" .. package.path
storage, prototypes, game = {}, {item = {}, entity = {}, recipe = {}}, {tick = 0}
defines = setmetatable({}, {__index = function(t, k) t[k] = setmetatable({}, getmetatable(t)); return t[k] end})
for _, n in ipairs{"mrp", "tech", "camp"} do package.loaded[n] = {} end
local world = {nests = {}, legs = {}, dry = function() return false end}
local function within(list, p, r)
  local o = {}
  for _, e in ipairs(list) do if ((e.position.x - (p.x or p[1])) ^ 2 + (e.position.y - (p.y or p[2])) ^ 2) ^ 0.5 <= r then o[#o + 1] = e end end
  return o
end
local surface = {
  can_place_entity = function(q) return world.dry(q.position.x or q.position[1], q.position.y or q.position[2]) end,
  find_entities_filtered = function(q)
    if q.type == "unit-spawner" then return within(world.nests, q.position, q.radius) end
    local set = {}; for _, t in ipairs(q.type) do set[t] = true end
    assert(set.unit and set["spider-unit"], "wrigglers and what walks on legs")
    return within(world.legs, q.position, q.radius)
  end,
}
package.loaded.engine = {surface = function() return surface end, force = function() return "player" end}
local H = require("hand")
local function nest(x, y, big) local e = {valid = true, name = big and "gleba-spawner" or "gleba-spawner-small", position = {x = x, y = y}}; world.nests[#world.nests + 1] = e; return e end
local function fresh() return {c = {position = {x = 0, y = 0}}} end
-- a nest in the middle of the marsh is no use, however near: the next one with dry ground beside it
local wet, good = nest(60, 0), nest(150, 0)
world.dry = function(x) return x > 100 end
local h = fresh()
assert(H.nest({}, h) == good)
local d = ((h.stand_at.x - 150) ^ 2 + (h.stand_at.y) ^ 2) ^ 0.5
assert(d >= 8 and d <= 14 and h.stand_at.x < 150, "within gun range, on the near side")
-- one dry tile holds no battery of turrets
world.dry = function(x, y) return x == 72 and y == 0 or x > 100 end
assert(H.nest({}, fresh()) == good)
-- the guards count for more than the way, and so does a big nest
world.dry = function() return true end
assert(H.nest({}, fresh()) == wet)
world.legs = {{type = "spider-unit", position = {x = 70, y = 10}}}
assert(H.nest({}, fresh()) == good)
world.legs, world.nests = {{type = "unit", position = {x = 70, y = 10}}}, {}
local big, small = nest(60, 0, true), nest(150, 0)
assert(H.nest({}, fresh()) == small)
-- after a death that nest is left alone
h = fresh(); h.dig = {x = 150, y = 0, guns = {}}
local tree = {valid = true, position = {x = 4, y = 7}}
h.sites = {["pentapod-egg"] = small, wood = tree}
H.fell(h)
assert(not h.sites["pentapod-egg"], "a cached nest must not bypass the exclusion")
assert(h.sites.wood == tree, "a different dig may already have won this decision")
assert(H.nest({}, h) == big)
assert(H.guarded(60, 0) and not H.guarded(150, 0))
-- none left
world.dry = function() return false end
assert(H.nest({}, fresh()) == nil)
-- no more nests from the first egg in our own chamber on, whether it has begun or not
for _, n in ipairs{"terrain", "router", "frame", "design", "colony"} do package.loaded[n] = package.loaded[n] or {} end
package.loaded.colony.PLANET = {}
local G = require("gleba")
local function inv(q) return {get_item_count = function() return q end} end
local egg = {busy = false, out = 0, inside = 1}
local col = {role = {lay = {valid = true}, egg1 = {valid = true, is_crafting = function() return egg.busy end, get_output_inventory = function() return inv(egg.out) end, get_inventory = function() return inv(egg.inside) end}},
  hand = {}, units = {{kind = "chamber", late = true}}, queue = {1}}
local function at(t, busy, out, inside) game.tick, egg.busy, egg.out, egg.inside = t, busy, out, inside; G.lays(col); return col.breeds, col.role.lay.use_filters end
local lays, held = at(0, false, 0, 1); assert(lays and held)
-- the eggs stay for the engineer; a moment without any is no reason for a nest
lays, held = at(300, false, 3, 0); assert(lays and held)
lays, held = at(900, false, 0, 0); assert(lays and held)
-- With plates still on the way nothing is kept in the tray: it would rot, and the brood with it.
col.fresh_due = false; lays, held = at(930, false, 2, 1); assert(lays and not held)
col.fresh_due = true; lays, held = at(960, false, 0, 1); assert(lays and held)
-- empty for a minute: from nests again. All chambers there: the arm is free
lays, held = at(4600, false, 0, 0); assert(not lays and not held)
col.queue = {}; lays, held = at(4900, true, 3, 0); assert(lays and not held)
-- one goes back into the chamber, unless it has one
local tray, fed = 1, 0
local out = {get_item_count = function() return tray end, remove = function(q) tray = tray - q.count end}
local cell = {get_inventory = function() return inv(fed) end, insert = function(q) fed = fed + q.count; return q.count end}
H.brood(cell, out, "pentapod-egg"); assert(tray == 0 and fed == 1)
tray = 2; H.brood(cell, out, "pentapod-egg"); assert(tray == 2 and fed == 1)
-- Fruit comes from grown trees, the farm's or not. Whatever is still growing stays.
game.tick = 5000
assert(H.unripe({type = "plant", tick_grown = 5001}) and not H.unripe({type = "plant", tick_grown = 5000}), "ripe on the tick it has grown")
assert(not H.unripe({type = "tree"}) and not H.unripe({type = "simple-entity"}), "only plants grow")
print("ok")
