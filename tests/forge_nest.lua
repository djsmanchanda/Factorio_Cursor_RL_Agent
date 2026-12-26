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
    assert(set.unit and set["spider-unit"], "stompers are spider units")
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
H.fell(h); assert(H.nest({}, h) == big)
assert(H.guarded(60, 0) and not H.guarded(150, 0))
-- none left
world.dry = function() return false end
assert(H.nest({}, fresh()) == nil)
-- no more nests from the first egg in our own chamber on, whether it has begun or not
for _, n in ipairs{"terrain", "router", "frame", "design", "colony"} do package.loaded[n] = package.loaded[n] or {} end
package.loaded.colony.PLANET = {}
local G = require("gleba")
local function inv(q) return {get_item_count = function() return q end} end
local function chamber(busy, out, inside) return {valid = true, is_crafting = function() return busy end, get_output_inventory = function() return inv(out) end, get_inventory = function() return inv(inside) end} end
assert(G.lays(chamber(false, 0, 1)) and G.lays(chamber(true, 0, 0)) and G.lays(chamber(false, 2, 0)))
assert(not G.lays(chamber(false, 0, 0)) and not G.lays(nil))
print("ok")
