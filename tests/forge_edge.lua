-- Path: tests/forge_edge.lua | Purpose: Check the deck of the edge ship without the game (see test_forge_edge.py).
-- Run in forge/belt. Nothing overlaps, everything has foundation, each railgun looks past the whole ship, each turret is fed from the hub, and no lane
-- carries two kinds of ammunition: the one nobody takes would keep the other away for ever.
package.path = "./?.lua;" .. package.path
local floor = math.floor
local SIZE = {crusher = {2, 3}, ["asteroid-collector"] = {3, 3}, ["solar-panel"] = {3, 3}, ["chemical-plant"] = {3, 3}, ["assembling-machine-2"] = {3, 3}, ["assembling-machine-3"] = {3, 3}, ["electric-furnace"] = {3, 3},
  ["storage-tank"] = {3, 3}, thruster = {4, 5}, ["gun-turret"] = {2, 2}, accumulator = {2, 2}, ["cargo-bay"] = {4, 4}, ["rocket-turret"] = {3, 3}, ["railgun-turret"] = {3, 5},
  ["steam-turbine"] = {3, 5}, ["nuclear-reactor"] = {5, 5}, ["heat-exchanger"] = {3, 2}}
local function size(n, d) local s = SIZE[n] or {1, 1}; if d == 4 or d == 12 then return s[2], s[1] end return s[1], s[2] end
script, defines = {register_metatable = function() end}, {inventory = {hub_main = 1, turret_ammo = 2}}
package.loaded.engine = {size = size}
for _, m in ipairs{"terrain", "router", "tech", "design", "mrp", "hand", "blocks", "colony"} do package.loaded[m] = {} end
package.loaded.tech.locked = function() return true end
local M = require("edge")
local DIR = {[0] = {0, -1}, [4] = {1, 0}, [8] = {0, 1}, [12] = {-1, 0}}
local ents, tiles = M.plan()
local deck, occ = {}, {}
local function key(x, y) return floor(x) .. "," .. floor(y) end
for _, t in pairs(tiles) do deck[key(t[1], t[2])] = true end
for x = -4, 3 do for y = -4, 3 do deck[key(x, y)], occ[key(x, y)] = true, {n = "hub"} end end
local top, left, right = 0, 0, 0
for _, e in ipairs(ents) do
  local w, h = size(e.n, e.d)
  for a = floor(e.x - w / 2 + 0.01), floor(e.x + w / 2 - 0.99) do for b = floor(e.y - h / 2 + 0.01), floor(e.y + h / 2 - 0.99) do
    local k = key(a, b)
    assert(not occ[k], e.n .. " on " .. (occ[k] or e).n .. " at " .. k)
    occ[k] = e
    assert(deck[k] or e.n == "asteroid-collector", "no foundation under " .. e.n .. " at " .. k)
    top, left, right = math.min(top, b), math.min(left, a), math.max(right, a + 1)
  end end
end
-- Every railgun has open space ahead, and a huge asteroid that would touch the deck comes into the cone of one before it is there.
local guns = {}
for _, e in ipairs(ents) do if e.n == M.GUN then
  guns[#guns + 1] = e
  for x = floor(e.x) - 1, floor(e.x) + 1 do for y = top, floor(e.y) - 3 do assert(not occ[key(x, y)], "a railgun shoots at " .. (occ[key(x, y)] or e).n) end end
end end
assert(#guns == 4)
local slope, reach, rock = math.tan(0.2 / 2 * 2 * math.pi), 40, 4.5
for x = left - rock, right + rock do
  local seen = 0
  for _, g in ipairs(guns) do
    local side = math.abs(x - g.x)
    -- (tiles of its way during which this gun can hit it, less the last ten: whatever breaks there still comes down on the deck)
    seen = math.max(seen, math.sqrt(math.max(0, reach ^ 2 - side ^ 2)) - math.max(side / slope, 10))
  end
  assert(seen >= 15, "nobody watches the way in at " .. x .. ": " .. seen)
end
-- Follow what each arm of the hub puts on a belt: side 1 is the left lane, 2 the right one. Coming from the side, everything ends up on the near lane.
local lanes = {}
local function belt(k) local e = occ[k]; return e and e.n:find("belt") and e end
local function straight(e) local b = belt(key(e.x - DIR[e.d][1], e.y - DIR[e.d][2])); return b and b.d == e.d and b.io ~= "input" end
local function ride(item, e, lane)
  while e do
    local k = key(e.x, e.y)
    lanes[k] = lanes[k] or {}
    assert((lanes[k][lane] or item) == item, item .. " and " .. tostring(lanes[k][lane]) .. " on one lane at " .. k)
    if lanes[k][lane] then return end
    lanes[k][lane] = item
    local d, n = DIR[e.d]
    if e.io == "input" then
      for i = 1, 7 do
        assert(deck[key(e.x + i * d[1], e.y + i * d[2])], "empty space above the belt that dives at " .. k)
        local o = belt(key(e.x + i * d[1], e.y + i * d[2])); if o and o.n == e.n and o.io == "output" and o.d == e.d then n = o; break end
      end
      assert(n, "no way out for the belt at " .. k)
    else
      n = belt(key(e.x + d[1], e.y + d[2]))
      if n and (n.d - e.d) % 16 == 8 then n = nil end
      if n and n.d ~= e.d and (straight(n) or n.io) then
        lane = (n.d - e.d) % 16 == 4 and 2 or 1   -- (it turns right, so it comes from the right)
        assert(not n.io, "a side belt runs into an underground one at " .. key(n.x, n.y))
      end
    end
    e = n
  end
end
local AMMO = {["gun-turret"] = "firearm-magazine", ["rocket-turret"] = "rocket", [M.GUN] = M.SHELL}
local fed = {}
local function arms(f) for _, e in ipairs(ents) do if e.n:find("inserter") then
  local r, d = e.n == "long-handed-inserter" and 2 or 1, DIR[e.d]
  f(e, occ[key(e.x + r * d[1], e.y + r * d[2])], occ[key(e.x - r * d[1], e.y - r * d[2])], key(e.x + r * d[1], e.y + r * d[2]))
end end end
arms(function(e, from, to)
  assert(from and to, "an arm works on the bare floor at " .. key(e.x, e.y))
  if from.n == "hub" and to.n:find("belt") and to.d then
    local turn = (to.d - (e.d + 8)) % 16
    assert(turn ~= 8)
    -- (across a belt it reaches the far lane; on one that runs away from it, the right one)
    ride(assert(e.filter), to, turn == 4 and 1 or 2)
  end
end)
arms(function(e, from, to, at) if AMMO[to.n] then
  local ammo = AMMO[to.n]
  assert(e.filter == ammo or from.n == "hub" or not e.filter, to.n .. " gets " .. tostring(e.filter))
  if from.n:find("belt") then
    local l = lanes[at] or {}
    assert(l[1] == ammo or l[2] == ammo, ammo .. " does not come by at " .. at)
    assert(e.filter == ammo or (l[1] or ammo) == ammo and (l[2] or ammo) == ammo, "an arm without a filter takes anything at " .. at)
  end
  fed[to] = true
end end)
for _, e in ipairs(ents) do if AMMO[e.n] then assert(fed[e], "nobody loads the " .. e.n .. " at " .. key(e.x, e.y)) end end
local streams = {}
for _, e in ipairs(ents) do local s = e.stream or e.meter; if s then streams[s] = (streams[s] or 0) + (e.stream and 1 or 10) end end
assert(streams.left == 11 and streams.right == 11, "every stream has one arm and one belt that counts")
print("edge ship: deck ok")
