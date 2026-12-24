-- Path: tests/forge_decks.lua | Purpose: Check the decks of both space platforms without the game (see test_forge_decks.py).
-- Run in forge/belt. Everything stands on foundation in one piece, nothing overlaps, no pole is taken along (a platform is one electric network), and what
-- runs underground has deck above it all the way: with two tiles missing there the magazines reached one turret of fifteen. Every arm takes from something and
-- drops onto something: one furnace of four once laid its first plate on the bare floor and never made another.
package.path = "./?.lua;" .. package.path
local floor = math.floor
local SIZE = {crusher = {2, 3}, ["asteroid-collector"] = {3, 3}, ["solar-panel"] = {3, 3}, ["chemical-plant"] = {3, 3}, ["assembling-machine-2"] = {3, 3},
  ["electric-furnace"] = {3, 3}, ["storage-tank"] = {3, 3}, thruster = {4, 5}, ["gun-turret"] = {2, 2}}
local function size(n, d) local s = SIZE[n] or {1, 1}; if d == 4 or d == 12 then return s[2], s[1] end return s[1], s[2] end
local HOLDS = {hub = true, crusher = true, ["asteroid-collector"] = true, ["chemical-plant"] = true, ["assembling-machine-2"] = true, ["electric-furnace"] = true, ["gun-turret"] = true,
  ["transport-belt"] = true, ["underground-belt"] = true}
local any = setmetatable({}, {__index = function() return setmetatable({}, {__index = function() return 0 end}) end})
script, defines, prototypes = setmetatable({}, {__index = function() return function() end end}), any, any
package.loaded.engine = {size = size}
for _, m in ipairs{"terrain", "router", "tech", "design", "mrp", "hand", "blocks"} do package.loaded[m] = {} end
local DIR = {[0] = {0, -1}, [4] = {1, 0}, [8] = {0, 1}, [12] = {-1, 0}}
local function check(name, ents, tiles, h0, h1)
  local deck, occ = {}, {}
  local function key(x, y) return x .. "," .. y end
  for _, t in pairs(tiles) do deck[key(t[1], t[2])] = true end
  for x = h0, h1 do for y = h0, h1 do deck[key(x, y)] = true end end   -- the hub and what comes with it
  for _, e in ipairs(ents) do
    assert(not e.n:find("pole"), name .. ": takes a pole along")
    local w, h = size(e.n, e.d)
    local x, y = floor(e.x - w / 2 + 0.01), floor(e.y - h / 2 + 0.01)
    for a = x, x + w - 1 do for b = y, y + h - 1 do
      local k = key(a, b)
      assert(not occ[k], name .. ": " .. e.n .. " on " .. tostring(occ[k]) .. " at " .. k)
      occ[k] = e.n
      -- (a collector's mouth hangs over the edge)
      assert(deck[k] or e.n == "asteroid-collector", name .. ": no foundation under " .. e.n .. " at " .. k)
    end end
  end
  for _, e in ipairs(ents) do
    local d = e.n == "underground-belt" and e.io == "input" and DIR[e.d] or e.n == "pipe-to-ground" and DIR[(e.d + 8) % 16]
    if d then
      local x, y, k = floor(e.x), floor(e.y), 0
      repeat
        k, x, y = k + 1, x + d[1], y + d[2]
        assert(k <= 10, name .. ": " .. e.n .. " has no other end")
        assert(deck[key(x, y)], name .. ": empty space above " .. e.n .. " at " .. key(x, y))
      until occ[key(x, y)] == e.n
    end
  end
  for x = -4, 3 do for y = -4, 3 do occ[key(x, y)] = "hub" end end
  for _, e in ipairs(ents) do if e.n:find("inserter") then
    local r = e.n == "long-handed-inserter" and 2 or 1
    for side, way in pairs{["takes from"] = r, ["drops onto"] = -r} do
      local k = key(floor(e.x) + way * DIR[e.d][1], floor(e.y) + way * DIR[e.d][2])
      assert(HOLDS[occ[k]], name .. ": the " .. e.n .. " at " .. key(floor(e.x), floor(e.y)) .. " " .. side .. " " .. (occ[k] or "the floor") .. " at " .. k)
    end
  end end
  local seen, list, i = {["0,0"] = true}, {{0, 0}}, 1
  while list[i] do
    for _, d in pairs(DIR) do
      local x, y = list[i][1] + d[1], list[i][2] + d[2]
      if deck[key(x, y)] and not seen[key(x, y)] then seen[key(x, y)] = true; list[#list + 1] = {x, y} end
    end
    i = i + 1
  end
  for k in pairs(deck) do assert(seen[k], name .. ": tile not joined to the hub at " .. k) end
end
local ents, tiles = require("ship").plan(); check("freighter", ents, tiles, -4, 3)
for panels = 1, 4 do ents, tiles = require("space").plan(panels); check("science platform", ents, tiles, -5, 4) end
