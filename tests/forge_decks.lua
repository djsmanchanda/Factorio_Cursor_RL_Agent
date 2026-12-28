-- Path: tests/forge_decks.lua | Purpose: Check the decks of both space platforms without the game (see test_forge_decks.py).
-- Run in forge/belt. Everything stands on foundation in one piece, nothing overlaps, no pole is taken along (a platform is one electric network), and what
-- runs underground has deck above it all the way: with two tiles missing there the magazines reached one turret of fifteen. Every arm takes from something and
-- drops onto something: one furnace of four once laid its first plate on the bare floor and never made another. The science platform is
-- checked at every size it grows through, with what rides on each lane of its line.
package.path = "./?.lua;" .. package.path
local floor = math.floor
local SIZE = {crusher = {2, 3}, ["asteroid-collector"] = {3, 3}, ["solar-panel"] = {3, 3}, ["chemical-plant"] = {3, 3}, ["assembling-machine-2"] = {3, 3},
  ["electric-furnace"] = {3, 3}, ["storage-tank"] = {3, 3}, thruster = {4, 5}, ["gun-turret"] = {2, 2}, accumulator = {2, 2}, ["cargo-bay"] = {4, 4}}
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
  for x = -4, 3 do for y = -4, 3 do occ[key(x, y)] = "hub" end end
  for _, e in ipairs(ents) do
    assert(not e.n:find("pole"), name .. ": takes a pole along")
    assert(e.n ~= "cargo-bay" or e.x % 2 == 0 and e.y % 2 == 0, name .. ": a bay off its grid at " .. e.x .. "," .. e.y)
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
  for _, e in ipairs(ents) do if e.n:find("inserter") then
    local r = e.n == "long-handed-inserter" and 2 or 1
    for side, way in pairs{["takes from"] = r, ["drops onto"] = -r} do
      local k = key(floor(e.x) + way * DIR[e.d][1], floor(e.y) + way * DIR[e.d][2])
      if side == "takes from" and occ[k] == "hub" then local b = occ[key(floor(e.x) - r * DIR[e.d][1], floor(e.y) - r * DIR[e.d][2])]; assert(b ~= "transport-belt" or e.filter, name .. ": an arm without a filter puts anything on a belt at " .. e.x .. "," .. e.y) end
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
-- Where fluid goes in and out of a machine that looks north, from its middle: x, y, the way out of it, and what may flow there.
local TAPS = {["chemical-plant"] = {{-1, -1, 0, "in"}, {1, -1, 0, "in"}, {-1, 1, 8, "out"}}, thruster = {{-1.5, -2, 12, "thruster-fuel"}, {1.5, 0, 4, "thruster-fuel"}, {1.5, -2, 4, "thruster-oxidizer"}, {-1.5, 0, 12, "thruster-oxidizer"}}}
-- Follows every pipe: each kind of fluid reaches the machines that take it and no others.
local function plumbing(name, ents)
  local ends, made = {}, {["ice-melting"] = "water", ["thruster-fuel"] = "thruster-fuel", ["thruster-oxidizer"] = "thruster-oxidizer"}
  local function key(x, y, d) return floor(x) .. "," .. floor(y) .. "," .. d end
  local link, group = {}, {}
  local function root(k) while link[k] do k = link[k] end return k end
  for i, e in ipairs(ents) do
    local list = {}
    if e.n == "pipe" then for d = 0, 12, 4 do list[#list + 1] = {e.x, e.y, d} end
    elseif e.n == "pipe-to-ground" then
      local x, y, back = e.x, e.y, DIR[(e.d + 8) % 16]
      for _ = 1, 10 do
        x, y = x + back[1], y + back[2]
        for _, o in ipairs(ents) do if o.n == e.n and floor(o.x) == floor(x) and floor(o.y) == floor(y) and o.d == (e.d + 8) % 16 then list[#list + 1] = {e.x, e.y, "u" .. math.min(e.x, x)}; x = 1e9 end end
      end
      list[#list + 1] = {e.x, e.y, e.d}
    end
    for _, c in ipairs(list) do ends[key(c[1], c[2], c[3])] = "p" .. i end
    for _, t in ipairs(TAPS[e.n] or {}) do
      local x, y, d = t[1], t[2], t[3]
      for _ = 1, (e.d or 0) / 4 do x, y, d = -y, x, (d + 4) % 16 end
      ends[key(e.x + x, e.y + y, d)] = {what = t[4] == "in" and (e.recipe ~= "ice-melting" and "water" or nil) or t[4] == "out" and made[e.recipe] or t[4], gives = t[4] == "out"}
    end
  end
  local function join(a, b) a, b = root(a), root(b); if a ~= b then link[a] = b end end
  local under = {}
  for k, v in pairs(ends) do local u = type(v) == "string" and k:match("u.*$"); if u then if under[u] then join(under[u], v) end under[u] = v end end
  local taps = {}
  for k, v in pairs(ends) do
    local x, y, d = k:match("^(-?%d+),(-?%d+),(%d+)$")
    if d then
      d = tonumber(d)
      local w = DIR[d]
      local o = ends[(x + w[1]) .. "," .. (y + w[2]) .. "," .. (d + 8) % 16]
      if o and type(v) == "string" and type(o) == "string" then join(v, o)
      elseif o and type(v) == "table" then taps[#taps + 1] = {v, o} end
    end
  end
  for _, t in ipairs(taps) do
    local v, o = t[1], t[2]
    local r = type(o) == "table" and o or root(o)
    group[r] = group[r] or {}; table.insert(group[r], v)
    if type(o) == "table" then table.insert(group[r], o) end
  end
  local fed = {}
  for _, g in pairs(group) do
    local what, source
    for _, v in ipairs(g) do if v.what then assert(not what or what == v.what, name .. ": " .. v.what .. " runs into " .. tostring(what)); what = v.what end; source = source or v.gives end
    if source then for _, v in ipairs(g) do if not v.gives then fed[what] = (fed[what] or 0) + 1 end end end
  end
  assert((fed.water or 0) >= 2 and fed["thruster-fuel"] and fed["thruster-oxidizer"], name .. ": a fluid goes nowhere")
end
local ship = require("ship")
local small, tiles = ship.plan(); check("freighter", small, tiles, -4, 3); plumbing("freighter", small)
local big, more = ship.plan(true); check("grown freighter", big, more, -4, 3); plumbing("grown freighter", big)
local S = require("space")
local function count(tiles) local n = 0; for _, t in pairs(tiles) do if t[1] < -5 or t[1] > 4 or t[2] < -5 or t[2] > 4 then n = n + 1 end end return n end
-- The hauler: every bay touches the hub or a bay that does, no arm looks into one, and it has as many guns as the freighter.
local haul, haul_deck = ship.plan(false, true); check("hauler", haul, haul_deck, -4, 3); plumbing("hauler", haul)
local sun, sun_deck = ship.plan(true, false, true); check("freighter with more panels", sun, sun_deck, -4, 3); plumbing("freighter with more panels", sun)
local sun2, sun2_deck = ship.plan(true, true, true); check("hauler with more panels", sun2, sun2_deck, -4, 3); plumbing("hauler with more panels", sun2)
assert(#sun == #big + 14 and #sun2 == #ship.plan(true, true) + 14)
for _, d in ipairs{sun_deck, sun2_deck} do for _, t in pairs(d) do assert(t[2] < 13 or t[1] < -3 or t[1] > 0, "a tile in the flame") end end
local haul2, haul2_deck = ship.plan(true, true); check("grown hauler", haul2, haul2_deck, -4, 3); plumbing("grown hauler", haul2)
do
  local bill, plain, b2, p2 = S.bill(haul), S.bill(small), S.bill(haul2), S.bill(big)
  assert(bill["cargo-bay"] == ship.BAYS + ship.MORE and not plain["cargo-bay"], "bays")
  for _, n in ipairs{"gun-turret", "solar-panel", "accumulator", "crusher", "thruster"} do assert(bill[n] == plain[n] and b2[n] == p2[n], "the hauler has fewer of " .. n) end
  local box, joined = {{-4, -4, 3, 3}}, {true}
  for _, e in ipairs(haul) do if e.n == "cargo-bay" then box[#box + 1] = {e.x - 2, e.y - 2, e.x + 1, e.y + 1} end end
  for _ = 1, #box do for i, a in ipairs(box) do for k, b in ipairs(box) do if joined[k] and not joined[i] then
    local dx, dy = math.max(a[1], b[1]) - math.min(a[3], b[3]), math.max(a[2], b[2]) - math.min(a[4], b[4])
    if dx == 1 and dy <= -2 or dy == 1 and dx <= -2 then joined[i] = true end
  end end end end
  assert(#joined == #box, "a bay that touches nothing")
  S.solid(haul_deck); local w = S.solid(ship.plan(false) and select(2, ship.plan(false)))
  print("hauler tiles", count(haul_deck), "freighter tiles", count(w))
  assert(count(haul_deck) <= 372, "the hauler has grown to " .. count(haul_deck) .. " tiles")
end
for _, pair in ipairs{{haul, haul2, "hauler"}} do
  local there = {}
  for _, e in ipairs(pair[2]) do there[e.n .. e.x .. "," .. e.y .. "," .. (e.d or 0) .. (e.recipe or "")] = true end
  for _, e in ipairs(pair[1]) do assert(there[e.n .. e.x .. "," .. e.y .. "," .. (e.d or 0) .. (e.recipe or "")], "the grown " .. pair[3] .. " has no " .. e.n .. " at " .. e.x .. "," .. e.y) end
end
-- It grows without taking anything down, and nothing but asteroids comes before a collector's mouth or behind the thruster.
local there = {}
for _, e in ipairs(big) do there[e.n .. e.x .. "," .. e.y .. "," .. (e.d or 0) .. (e.recipe or "")] = true end
for _, e in ipairs(small) do assert(there[e.n .. e.x .. "," .. e.y .. "," .. (e.d or 0) .. (e.recipe or "")], "the grown freighter has no " .. e.n .. " at " .. e.x .. "," .. e.y) end
for _, d in ipairs{{big, more}, {haul2, haul2_deck}} do for _, t in pairs(d[2]) do for _, e in ipairs(d[1]) do if math.abs(t[1] + 0.5 - e.x) < 2 then
  assert(e.n ~= "asteroid-collector" or t[2] + 0.5 > e.y - 1 or t[2] < e.y - 6, "foundation before a collector at " .. t[1] .. "," .. t[2])
  assert(e.n ~= "thruster" or t[2] < e.y + 2.5, "foundation behind the thruster at " .. t[1] .. "," .. t[2])
end end end end
-- The tiles are what it costs: a rocket lifts fifty of them.
local n = 0
for _, t in pairs(tiles) do if t[1] < -5 or t[1] > 4 or t[2] < -5 or t[2] > 4 then n = n + 1 end end
assert(n <= 320, "the first freighter has grown to " .. n .. " tiles")
local ents
-- What rides where: every arm takes from something and gives to something, and no lane of a belt ever holds two kinds of things. `arms`: how far each reaches.
local ARMS = {inserter = 1, ["fast-inserter"] = 1, ["long-handed-inserter"] = 2}
local function lanes(name, ents)
  local at, belt, list = {}, {}, {}
  local function key(x, y) return x .. "," .. y end
  for x = -4, 3 do for y = -4, 3 do at[key(x, y)] = "hub" end end
  for _, e in ipairs(ents) do
    local w, h = size(e.n, e.d)
    local x, y = floor(e.x - w / 2 + 0.01), floor(e.y - h / 2 + 0.01)
    for a = x, x + w - 1 do for b = y, y + h - 1 do at[key(a, b)] = e end end
    if e.n == "transport-belt" then belt[key(x, y)] = {x = x, y = y, d = e.d, [1] = {}, [2] = {}}; list[#list + 1] = belt[key(x, y)] end   -- 1: left lane, 2: right lane
  end
  -- the lane of a belt that runs along d on the side of (dx, dy)
  local function side(d, dx, dy) local r = DIR[(d + 4) % 16]; return r[1] == dx and r[2] == dy and 2 or 1 end
  local out = {}   -- machines that give: {belt, lane, item}
  local fed = {}   -- arms that take from belts
  for _, e in ipairs(ents) do if ARMS[e.n] then
    local v, k = DIR[e.d], ARMS[e.n]
    local x, y = floor(e.x), floor(e.y)
    local from, to = at[key(x + k * v[1], y + k * v[2])], at[key(x - k * v[1], y - k * v[2])]
    assert(from and (from == "hub" or not ARMS[from.n]), name .. ": arm takes from nothing at " .. key(x, y))
    assert(to and (to == "hub" or not ARMS[to.n]), name .. ": arm gives to nothing at " .. key(x, y))
    local b = belt[key(x - k * v[1], y - k * v[2])]
    if b then
      local w = DIR[b.d]
      -- across a belt an arm fills the far lane, along it the right one
      local lane = (w[1] * v[1] + w[2] * v[2] ~= 0) and 2 or side(b.d, -v[1], -v[2])
      b[lane][e.filter or from.recipe] = true
    end
    b = belt[key(x + k * v[1], y + k * v[2])]
    if b then fed[#fed + 1] = {b, to, e} end
  end end
  for _ = 1, #list do for _, b in ipairs(list) do
    local v = DIR[b.d]
    local q = belt[key(b.x + v[1], b.y + v[2])]
    if q and q.d ~= (b.d + 8) % 16 then
      local w = DIR[q.d]
      local behind, other = belt[key(q.x - w[1], q.y - w[2])], belt[key(q.x + v[1], q.y + v[2])]
      local straight = q.d == b.d or not (behind and behind.d == q.d) and not (other and other.d == (b.d + 8) % 16)
      for l = 1, 2 do for n in pairs(b[l]) do q[straight and l or side(q.d, -v[1], -v[2])][n] = true end end
    end
  end end
  for _, b in ipairs(list) do for l = 1, 2 do
    local n = 0
    for _ in pairs(b[l]) do n = n + 1 end
    assert(n <= 1, name .. ": two things on one lane at " .. key(b.x, b.y))
  end end
  local gets, home = {}, 0
  for _, f in ipairs(fed) do
    if f[2] == "hub" then assert((f[1][1][f[3].filter] or f[1][2][f[3].filter]), name .. ": nothing to bring home"); home = home + 1
    else gets[f[2]] = gets[f[2]] or {}; for l = 1, 2 do for n in pairs(f[1][l]) do gets[f[2]][n] = true end end end
  end
  local n = 0
  for _, g in pairs(gets) do n = n + 1; assert(g["iron-plate"] and g.ice and g.carbon, name .. ": a machine of the line lacks something") end
  return n, home
end
-- The science platform grows: each size holds all of the one before it, leaves the mouths of its collectors open and encloses no empty space.
local before, deck = {}, {}
for i, z in ipairs(S.SIZES) do
  local name = "science platform " .. i
  ents, tiles = S.plan(i); check(name, ents, tiles, -5, 4)
  local now, makes, panels, n = {}, 0, 0, 0
  for _, e in ipairs(ents) do
    now[e.n .. e.x .. "," .. e.y] = true
    if e.recipe == S.PACK then makes = makes + 0.25 * (1 + 0.2 * (e.mods or 0)) end
    if e.n == "solar-panel" then panels = panels + 1 end
    if e.n == "asteroid-collector" then
      local v = DIR[e.d]
      for a = -1, 1 do for b = 1, 4 do local x, y = floor(e.x) + b * v[1] + a * v[2], floor(e.y) + b * v[2] + a * v[1]; assert(not tiles[x .. "," .. y], name .. ": a collector looks at the deck") end end
    end
  end
  for k in pairs(before) do assert(now[k], name .. ": gone is " .. k) end
  for k in pairs(deck) do assert(tiles[k], name .. ": tile gone at " .. k) end
  -- (what it is counted on for is what the bench measured: chunks set a limit of their own)
  assert(z.gives <= makes + 0.01 and z.gives > 0.8 * makes, name .. ": makes " .. makes)
  assert(panels == z.panels, name .. ": panels")
  local had = 0
  for _ in pairs(tiles) do had = had + 1 end
  for _ in pairs(S.solid(tiles)) do n = n + 1 end
  assert(n == had, name .. ": encloses empty space")
  local fed, home = lanes(name, ents)
  assert(fed == 2 * (z.line or 0) and (home > 0) == (z.line ~= nil), name .. ": the line")
  print(name, "tiles", n, "pieces", #ents, "packs a second", makes)
  before, deck = now, tiles
end
