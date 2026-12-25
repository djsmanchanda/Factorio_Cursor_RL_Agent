-- Path: tests/forge_mall_ring.lua | Purpose: Check the mall on its belt loop without the game (see test_forge_mall_ring.py).
-- Run in forge/belt. The belt is one closed ring, nothing overlaps, every arm takes from something and drops onto something, wooden poles reach everything
-- that draws power and each other, and the wires from the belt that counts reach every arm it stops.
package.path = "./?.lua;" .. package.path
local floor, abs = math.floor, math.abs
local B = require("blocks")
local DIR = {[0] = {0, -1}, [4] = {1, 0}, [8] = {0, 1}, [12] = {-1, 0}}
local function size(n) return n:find("^assembling") and 3 or 1 end
local function key(x, y) return x .. "," .. y end
local X, Y = 100, -40   -- anywhere: the parts are placed in the world
local all, occ = {}, {}
local function add(list, what) for _, e in ipairs(list) do all[#all + 1] = e; e.what = what end end
local o = B.ring(X, Y)
add(o.belts, "ring"); add(o.poles, "pole")
for item, l in pairs(o.makers) do add(l, "maker " .. item) end
local seen = {}
for slot = 0, B.RING.slots - 1 do
  local ents, arms, pair, half = B.ring_slot(X, Y, slot, "assembling-machine-2", "medium-electric-pole")
  assert(not seen[pair .. ":" .. half], "slot " .. slot .. " twice"); seen[pair .. ":" .. half] = true
  assert(half == 0 or seen[pair .. ":0"], "the second machine of a pair comes before its chests")
  assert(ents[1].n:find("^assembling") and ents[2].n == "inserter" and ents[3].n == "inserter", "slot " .. slot .. ": the director counts on machine, arm in, arm out")
  add(ents, "slot " .. slot); assert(#arms == 2); add(arms, "slot " .. slot)
end
assert(not B.ring_slot(X, Y, B.RING.slots, "assembling-machine-2"), "more slots than places")
local dock = {}
for i in ipairs(B.RING.docks) do
  local ents, gate = B.ring_dock(X, Y, i, "iron-plate", 3, i == 8)
  add(ents, "dock " .. i); add(gate, "dock " .. i)
  -- the last piece of the run that comes from the smelter
  local q = B.RING.docks[i]
  if i < 8 then add({{n = "transport-belt", x = X + q[1] + 0.5, y = Y + q[2] + 0.5, d = q[1] == 0 and 4 or 12}}, "dock " .. i) end
  dock[i] = q
end
add({{n = "roboport", x = X + B.RING.port[1], y = Y + B.RING.port[2]}, {n = "big-electric-pole", x = X + B.RING.pole[1], y = Y + B.RING.pole[2]}}, "port")
for _, e in ipairs(all) do
  local w = e.n == "roboport" and 4 or e.n == "big-electric-pole" and 2 or size(e.n)
  local x, y = floor(e.x - w / 2 + 0.01), floor(e.y - w / 2 + 0.01)
  for a = x, x + w - 1 do for b = y, y + w - 1 do
    local k = key(a, b)
    assert(not occ[k], e.what .. ": " .. e.n .. " stands on " .. (occ[k] and occ[k].n .. " of " .. occ[k].what or "") .. " at " .. a - X .. "," .. b - Y)
    assert(a >= X and a < X + B.RING.w and b >= Y and b < Y + B.RING.h, e.what .. ": " .. e.n .. " outside the ground of the mall")
    occ[k] = e
  end end
end
-- one ring: round once and back at the start
local at, n = o.belts[1], 0
repeat
  local d = DIR[at.d]
  at, n = occ[key(floor(at.x) + d[1], floor(at.y) + d[2])], n + 1
  assert(at and at.what == "ring", "the loop is open after " .. n .. " belts")
until at == o.belts[1] or n > 500
assert(n == #o.belts, "round after " .. n .. " of " .. #o.belts .. " belts")
-- arms
local poles, HOLDS = {}, {["transport-belt"] = true, ["requester-chest"] = true, ["passive-provider-chest"] = true, ["assembling-machine-2"] = true}
for _, e in ipairs(all) do if e.n == "medium-electric-pole" then poles[#poles + 1] = e end end
for _, e in ipairs(all) do
  if e.n:find("inserter") then
    local r = e.n == "long-handed-inserter" and 2 or 1
    local d, ends = DIR[e.d], {}
    for i, way in ipairs{r, -r} do
      local q = occ[key(floor(e.x) + way * d[1], floor(e.y) + way * d[2])]
      assert(q and HOLDS[q.n], e.what .. ": the arm at " .. floor(e.x) - X .. "," .. floor(e.y) - Y .. (i == 1 and " takes from " or " drops onto ") .. (q and q.n or "the floor"))
      ends[i] = q
    end
    assert(not e.take or ends[1].what == "ring" and ends[2].what == e.what and ends[2].n:find("^assembling"), e.what .. ": the arm to the loop")
    assert(not e.gate or ends[2].what == "ring", e.what .. ": what it gives does not get onto the loop")
  end
  if e.gate and e.n == "transport-belt" then
    local d = DIR[e.d]
    local to, from = occ[key(floor(e.x) + d[1], floor(e.y) + d[2])], occ[key(floor(e.x) - d[1], floor(e.y) - d[2])]
    assert(to.what == "ring" and (to.d - e.d) % 8 == 4 and from.n == e.n and from.d == e.d, e.what .. ": does not run into the loop from the side")
  end
  if e.gate then assert((e.x - o.read[e.side].x) ^ 2 + (e.y - o.read[e.side].y) ^ 2 <= 81, e.what .. ": too far for a wire") end
  -- on wooden poles: two tiles and a half to each side
  if e.n:find("inserter") or e.n:find("^assembling") then
    local lit, r = false, 2.5 + size(e.n) / 2 - 0.01
    for _, p in ipairs(poles) do lit = lit or abs(p.x - e.x) < r and abs(p.y - e.y) < r end
    assert(lit, e.what .. ": no power for the " .. e.n .. " at " .. floor(e.x) - X .. "," .. floor(e.y) - Y)
  end
end
local net, i = {poles[1]}, 1
local joined = {[poles[1]] = true}
while net[i] do
  for _, p in ipairs(poles) do if not joined[p] and (p.x - net[i].x) ^ 2 + (p.y - net[i].y) ^ 2 <= 7.5 ^ 2 then joined[p] = true; net[#net + 1] = p end end
  i = i + 1
end
assert(#net == #poles, #net .. " of " .. #poles .. " poles hang together")
-- the first machines are built long before the loop: their poles must be reached from outside
local first = B.ring_slot(X, Y, 0, "assembling-machine-2", "medium-electric-pole")[6]
assert((first.x - X - B.RING.mast[1] - 0.5) ^ 2 + (first.y - Y - B.RING.mast[2] - 0.5) ^ 2 <= 7.5 ^ 2, "the first pole of the mall is out of reach")
print(#o.belts .. " belts, " .. #poles .. " poles, " .. #all .. " pieces")

-- Who takes what off the loop (ring.lua), with arms and chests of paper.
game = {tick = 0}
local Ring = require("ring")
local function machine(id, born)
  local arm = {valid = true, unit_number = id, held_stack = {valid_for_read = false}, filter_slot_count = 5, f = {}}
  function arm.set_filter(i, n) arm.f[i] = n end
  return {ins = {nil, nil, arm}, pair = {req = {valid = true, get_item_count = function() return 0 end}}, job = born and {born = born}, arm = arm}
end
local function world(n, live) n["iron-plate"], n["iron-gear-wheel"] = n["iron-plate"] or 0, n["iron-gear-wheel"] or 0; return {ring = {on = true, n = n, live = live, flow = {["steel-plate"] = 1, ["iron-plate"] = 3}, owed = {}, asks = {}}} end
local STEEL = {["steel-plate"] = true}
-- a silo that began first leaves steel for two others, and whoever began last waits
local st = world({["steel-plate"] = 5}, STEEL)
local crew = {}
for i = 1, 6 do crew[i] = machine(i, i); local rest = Ring.share(st, crew[i], {["steel-plate"] = i == 1 and 1000 or 20, stone = 5}); assert(rest.stone == 5 and rest["steel-plate"] == (i == 1 and 700 or nil), "what is left to carry") end
Ring.deal(st)
local fed = 0
for i = 1, 6 do if crew[i].arm.f[1] == "steel-plate" then fed = fed + 1; assert(i <= 3, "the oldest batches first") end end
assert(fed == 3, fed .. " machines may take steel")
-- a batch that is done takes nothing more
st.ring.asks = {}; crew[1].job = nil; Ring.share(st, crew[1], {}); Ring.deal(st)
assert(not crew[1].arm.f[1] and crew[1].arm.use_filters, "an arm without a batch takes nothing")
-- what does not go round, and what a machine has waited for too long, is carried
st = world({["iron-plate"] = 0}, {})
assert(Ring.share(st, machine(9, 1), {["iron-plate"] = 8})["iron-plate"] == 8, "no iron on the loop: by hand")
st = world({["iron-plate"] = 50}, {["iron-plate"] = true})
assert(not next(Ring.share(st, machine(9, 1), {["iron-plate"] = 8})) and Ring.share(st, machine(9, 1), {["iron-plate"] = 8}, true)["iron-plate"] == 8, "a machine that waits for long gets it by hand too")
-- the arm that loads the belt from far off: what the batches lack and a few, never more than two hundred
defines = {wire_connector_id = {circuit_red = 1}, control_behavior = {transport_belt = {content_read_mode = {entire_belt_hold = 1}}}}
local function thing(name, id, there)
  local k = {}
  return {valid = true, name = name, type = name == "transport-belt" and name or "inserter", unit_number = id, ctl = k, get_or_create_control_behavior = function() return k end,
    get_wire_connector = function() return {connect_to = function() end} end, get_signal = function(s) return there and there[s.name] or 0 end}
end
local red, arm = "advanced-circuit", thing("fast-inserter", 1)
local function load(owed, there)
  local r = {on = true, read = {{e = thing("transport-belt", 2, {[red] = there})}}, gates = {}, arms = {}, hampers = {}, works = {}, wired = {}, live = {}, seen = {}, owed = {[red] = owed}, top = {}, hard = {},
    links = {{arm = {e = arm}, belt = {e = thing("transport-belt", 3)}, item = red}}}
  Ring.tick({ring = r, pairs = {}}, function() end)
  return arm.ctl.circuit_condition.constant
end
assert(load(0, 0) == 60 and load(45, 5) == 100 and load(5000, 0) == 200 and load(0, 100) == 10 and arm.ctl.circuit_enable_disable and arm.use_filters == false, "how many red circuits are on their way")
-- without a loop nothing changes
local lack = {["iron-plate"] = 8}
assert(Ring.share({}, machine(9, 1), lack) == lack and not next((Ring.room({}))), "no loop")
