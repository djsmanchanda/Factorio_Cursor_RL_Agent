-- Path: tests/forge_terrain.lua | Purpose: Compare sparse survey queries and direct grid reads with a tile census.
local T = require("terrain")
storage = {F = {wide = 5}}
local ore = {{-5, -5, 3}, {-2, -5, 24}, {0, -1, 10}, {4, 4, 5}}
local surface = {
  is_chunk_generated = function() return true end,
  find_tiles_filtered = function(q)
    if q.collision_mask == "water_tile" then return {{position = {x = -2, y = 0}}} end
    return {}
  end,
  find_entities_filtered = function(q)
    local found = {}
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
      assert(blocked[h][w] == water and any[h][w] == n and amounts["iron-ore"][h][w] == total)
    end
  end end
end end
assert(T.blocked(-6, 0, 2, 1) == 2 and T.ore("iron-ore", -6, -5, 2, 1) == 0)
ore = {}
T.survey(surface)
assert(T.amount("iron-ore", -5, -5, 10, 10) == 0)
