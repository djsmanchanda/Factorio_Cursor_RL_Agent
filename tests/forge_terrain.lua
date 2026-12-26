-- Path: tests/forge_terrain.lua | Purpose: Compare sparse survey queries and direct grid reads with a tile census.
local T = require("terrain")
storage = {F = {wide = 5}}
local ore = {{-5, -5, 3}, {-2, -5, 24}, {0, -1, 10}, {4, 4, 5}}
local wet = function(x, y) return x == -2 and y == 0 end
local function scan(q, tiles)
  if q.collision_mask ~= "water_tile" then return 0 end
  local a, b = q.area[1], q.area[2]
  local n = 0
  for y = a[2], b[2]-1 do for x = a[1], b[1]-1 do
    if wet(x, y) then
      n = n + 1
      if tiles then tiles[n] = {position = {x = x, y = y}} end
    end
  end end
  return n
end
local surface = {
  is_chunk_generated = function() return true end,
  count_tiles_filtered = scan,
  find_tiles_filtered = function(q)
    local tiles = {}
    scan(q, tiles)
    return tiles
  end,
  find_entities_filtered = function(q)
    local found = {}
    if q.type == "tree" then return {{position = {x = -4.5, y = -4.5}}, {position = {x = -3, y = -3}}} end
    if q.name == "scrap" then return {{position = {x = 383.5, y = -383.5}, amount = 37}} end
    if q.name == "iron-ore" then
      for _, v in ipairs(ore) do
        found[#found + 1] = {position = {x = v[1] + 0.5, y = v[2] + 0.5}, amount = v[3]}
      end
    end
    return found
  end
}
T.survey(surface)
local blocked, any, counts, amounts, r = T.grids()
assert(r == 5)
assert(T.trees(-5, -5, 4, 4) == 2 and T.trees(-1, -1, 4, 4) == 0)
local iron = counts["iron-ore"]
assert(iron.columns == amounts["iron-ore"].columns)
assert(iron.columns[1] == iron.columns[3] and iron.columns[10] == 4)
assert(#iron[10] == 4 and #counts.coal[10] == 0)
assert(counts.coal[0] == counts.coal[10])
assert(counts["iron-ore"][1] == counts["iron-ore"][4])
local taken = T.counter({[-2 * 4096] = true, [5 * 4096] = true})
for x = -r, r - 1 do for y = -r, r - 1 do
  for w = 1, r - x do for h = 1, r - y do
    local function inside(a, b) return x <= a and a < x+w and y <= b and b < y+h end
    local n, total = 0, 0
    for _, tile in ipairs(ore) do
      if inside(tile[1], tile[2]) then n, total = n+1, total+tile[3] end
    end
    assert(T.ore("iron-ore", x, y, w, h) == n and T.any_ore(x, y, w, h) == n)
    assert(T.amount("iron-ore", x, y, w, h) == total)
    assert(T.ore("coal", x, y, w, h) == 0)
    local water = inside(-2, 0) and 1 or 0
    assert(T.blocked(x, y, w, h) == water and taken(x, y, w, h) == water)
    if x == -r and y == -r then
      assert(blocked[h][w] == water and any[h][w] == n and amounts["iron-ore"][h][iron.columns[w]] == total)
    end
  end end
end end
assert(T.blocked(-6, 0, 2, 1) == 2 and T.ore("iron-ore", -6, -5, 2, 1) == 0)
-- Keep a cold planet on the shelf through replacement of the active survey.
T.use("fulgora")
assert(not T.ready() and T.R == 384)
T.survey(surface)
assert(T.amount("scrap", 383, -384, 1, 1) == 37)
T.use("nauvis")
assert(T.ready() and T.R == 5 and T.amount("iron-ore", -5, -5, 1, 1) == 3)
ore[1][3] = 2
T.survey(surface)
assert(T.amount("iron-ore", -5, -5, 1, 1) == 2)
T.use("fulgora")
assert(T.ready() and T.ore("scrap", -384, -384, 768, 768) == 1)
T.use("nauvis")
assert(T.amount("iron-ore", -5, -5, 1, 1) == 2)
ore = {}
T.survey(surface)
assert(T.amount("iron-ore", -5, -5, 10, 10) == 0)

-- At the centre of this pool every possible outlet is blocked. One step
-- east, a pump offset by a tile can just reach dry ground at (3, 0).
storage.F.wide = 49
wet = function(x, y) return y == -49 or (math.abs(x) <= 2 and math.abs(y) <= 2) end
T.survey(surface)
assert(#T.water == 98 + 25)
for x = -49, 48 do assert(T.water[x + 50] == x * 4096 - 49) end
assert(T.water[99] == -2 * 4096 - 2 and T.water[123] == 2 * 4096 + 2)
defines = {build_check_type = {manual = 1}}
prototypes = {entity = {["offshore-pump"] = {fluidbox_prototypes = {{pipe_connections = {{direction = 0}}}}}}}
package.loaded.frame, package.loaded.blocks = {}, {}
package.loaded.engine = {surface = function() return surface end, free = function() return true end}
local D = require("design")
local calls = 0
surface.can_place_entity = function(q)
  calls = calls + 1
  return q.position[1] == 2.5 and q.position[2] == 0.5 and q.direction == 4
end
local st = {occ = {}, pumps = {}}
T.water = {0}
assert(not D.shore(st, 0, 0) and calls == 0)
T.water = {4096}
local pump = D.shore(st, 0, 0)
assert(pump.x == 3 and pump.y == 0 and pump.e.d == 4)
