-- Path: tests/forge_scout.lua | Purpose: Check connected ore reserves and drill capacity in the seed preview.
local scout = require("scout")
local deposits = {}
local function patch(name, x, y, w, h, amount)
  local list = deposits[name] or {}
  deposits[name] = list
  for i = x, x+w-1 do for j = y, y+h-1 do
    list[#list+1] = {position = {x = i+0.5, y = j+0.5}, amount = amount}
  end end
end
local surface = {
  request_to_generate_chunks = function() end, force_generate_chunk_requests = function() end,
  find_entities_filtered = function(q) return deposits[q.name] or {} end,
  find_tiles_filtered = function() return {} end,
  count_entities_filtered = function() return 0 end,
  count_tiles_filtered = function() return 0 end,
}
patch("iron-ore", 0, 0, 1, 1, 90000)  -- unusable speck
patch("iron-ore", -12, -12, 6, 6, 500)
patch("iron-ore", 18, 18, 9, 9, 1000) -- separate, within 64 tiles
patch("copper-ore", 90, 0, 6, 6, 500) -- the starter, even beyond 64
patch("coal", 0, 12, 6, 6, 100)      -- too thin
patch("stone", 0, 24, 6, 6, 500)
patch("uranium-ore", -1, 25, 1, 1, 1000)
local t = scout.terrain(surface)
local p = t.patches
assert(p.iron.tiles == 36 and p.iron.amount == 18000 and p.iron.sites == 4 and t.spawn == 13)
assert(t.expansion == 81 and p.copper.amount == 18000)
assert(p.coal.sites == 0 and p.coal.distance == 512 and p.stone.sites == 3)
assert(scout.terrain(surface, 1000).patches.coal.sites == 4)
local d = scout.plan({cfg = {}, units = {}, D = {short = 9}, D2 = {short = 3}}, surface)
assert(d.missing_drills == 9 and d.campus_missing_drills == 3)
