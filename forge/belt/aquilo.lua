-- Path: forge/belt/aquilo.lua | Purpose: Build a heated landing site and a cold fluoroketone circuit on Aquilo.
local D = require("design")
local E, C, R, T, K = require("engine"), require("colony"), require("router"), require("terrain"), require("tech")
local frame = require("frame")
local Armory = require("armory")
local abs, floor, min, max = math.abs, math.floor, math.min, math.max
local N, EAST, S, W = 0, 4, 8, 12
local CRYO, PACK, ICE = "cryogenic-plant", "cryogenic-science-pack", "ice-platform"
local BOX, REQ, ARM = "passive-provider-chest", "requester-chest", "fast-inserter"
local HEAT, ROD, PLATE = "heat-pipe", "uranium-fuel-cell", "lithium-plate"
local A = {PACK = PACK, LOAD = 1000, FLOW = {"lithium", PLATE}, DIG = {}, GATHER = {}, DUG = {[ICE] = true, [CRYO] = true, ice = true}}
A.MADE = {["rocket-silo"] = {["steel-plate"] = 1000, concrete = 1000, pipe = 100, ["processing-unit"] = 200, ["electric-engine-unit"] = 200}}
A.STOCK = {["processing-unit"] = 100, ["low-density-structure"] = 100, ["rocket-fuel"] = 100}
A.SILO_KIT = true   -- its silo flies with the landing kit as far as there is room (manifest.lua)
-- (parts for one more rocket a visit once its packs go home: those take as many as it needs)
local MORE = {["processing-unit"] = 150, ["low-density-structure"] = 150, ["rocket-fuel"] = 150}
-- Until its three plants stand sixty of the chips there are theirs. (They counted as stock, the first supply ship brought none, and the first rocket stood at thirty parts of fifty for 400,000 ticks beside a
-- thousand packs.)
local FIRST = {["processing-unit"] = 170, ["low-density-structure"] = 100, ["rocket-fuel"] = 100}
function A.stock(col) return col.stock_seen and (col.stock_seen[PACK] or 0) > 0 and MORE or col.landed and not col.feeds and FIRST or A.STOCK end
A.SPARE = {[ROD] = 20, ["holmium-plate"] = 100, ["solid-fuel"] = 40}
-- (Two plates of iron short, the engineer stood beside a cold reactor for three hundred thousand ticks. The next ship knew of nothing else he lacked, and brought those two plates.)
A.MARGIN = {["iron-plate"] = 100, pipe = 40, ["steel-plate"] = 20}
A.VITAL = {["holmium-plate"] = true, ["solid-fuel"] = true, [ROD] = true}
A.OPEN = {{"cargo-landing-pad", 1}, {"nuclear-reactor", 2}, {ROD, 40}, {"heat-exchanger", 1}, {"steam-turbine", 2}}
A.WATCH = {"ice", "lithium", PLATE, CRYO, PACK, "rocket-part", ICE}
A.DUG[Armory.EMP] = true  -- only Fulgora can supply the plant, never order it at home
local function key(x, y) return x * 4096 + y end
local function coords(k) local x = floor(k / 4096 + 0.5); return x, k - x * 4096 end
local function size(e)
  local w, h = E.size(e.n, e.d)
  return floor(e.x - w / 2), floor(e.y - h / 2), w, h
end
local function cost(a, b) return abs(a.x - b.x) + abs(a.y - b.y) end

-- Attach a machine to a local frame. Recipes with triggers are set only once earned.
local function part(g, list)
  return function(name, x, y, d, extra)
    local w, h = E.size(name, d)
    local e = g:ent(name, x, y, d, w, h, extra)
    list[#list + 1] = e
    return e
  end
end
function A.quick() return K.locked("speed-module-2") and "speed-module" or "speed-module-2" end
local function a_steam(col) local t = col.role.steam1; return t and t.valid and (t.get_fluid_count("steam") > 0 or t.energy > 0) end
function A.cell(g, list, ports, armory, scale2, scale3)
  local put = part(g, list)
  local function mouth(name, x, y, d)
    local a, b = g:tile(x, y)
    ports[name] = ports[name] or {}
    table.insert(ports[name], {a, b, 1 + g:dir(d) / 4})
  end
  local function arm(x, y, d, item) put(ARM, x, y, d, {filter = item}) end
  local function machine(n, x, y, d, r) put(n, x, y, d, {process = r, role = r}) end
  -- Fold the hot return back under the lithium belt. Each long straight leaves
  -- space above its buried section for a heat branch.
  local function pipe(x, y) put("pipe", x, y) end
  local function span(x, y, d, length)
    local dx, dy = R.DX[1 + d / 4], R.DY[1 + d / 4]
    while length > 0 do
      local n = min(length, 11)
      if n < 4 then
        for i = 1, n do pipe(x + i * dx, y + i * dy) end
      else
        put("pipe-to-ground", x + dx, y + dy, (d + 8)%16)
        put("pipe-to-ground", x + (n - 1) * dx, y + (n - 1) * dy, d)
        pipe(x + n * dx, y + n * dy)
      end
      length = length - n; x, y = x + n * dx, y + n * dy
    end
  end
  local fluoro, furnace, science = 6, 14, 20
  local cool = furnace
  machine("chemical-plant", 0, 2, N, "lithium")
  if scale2 then
    -- Brine tee feeding both the starter chemical lithium plant and the deferred cryogenic lithium plant at (-8,0).
    mouth("brine", -2, -2, N)
    pipe(0, 1); pipe(0, 0); pipe(0, -1)
    for x = -4, -1 do pipe(x, -1) end
    local l2 = put(CRYO, -8, 0, S, {process = "lithium", role = "lithium2", scale2 = true})
    put(REQ, -10, 3, nil, {ask = {["holmium-plate"] = 10}}); arm(-9, 3, W, "holmium-plate")
    arm(-5, 5, N, "lithium")
    put("transport-belt", -5, 6, EAST)
    put("underground-belt", -4, 6, EAST, {io = "input"})
    put("underground-belt", 0, 6, EAST, {io = "output"})
    put("electric-furnace", -5, 8, N, {role = "lithiumFurnace2"})
    arm(-5, 7, N, "lithium"); arm(-2, 9, W, PLATE)
    put(BOX, -1, 9, nil, {bar = 3})
  else
    mouth("brine", 0, 1, N)
  end
  put(REQ, -2, 3, nil, {ask = {["holmium-plate"] = 10}}); arm(-1, 3, W, "holmium-plate")
  arm(1, 5, N, "lithium")
  for x = 1, furnace do
    if x == fluoro or x == furnace - 5 then put("underground-belt", x, 6, EAST, {io = "input"})
    elseif x == fluoro + 2 or x == furnace then put("underground-belt", x, 6, EAST, {io = "output"})
    elseif x < fluoro then put("transport-belt", x, 6, EAST) end
  end
  machine(CRYO, fluoro, 0, S, "fluoroketone")
  mouth("fluorine", fluoro + 4, -1, N)
  put(ARM, fluoro + 2, 5, S, {filter = "lithium", role = "makeup"})
  put(REQ, fluoro - 2, 2, nil, {ask = {["solid-fuel"] = 5}}); arm(fluoro - 1, 2, W, "solid-fuel")
  put("electric-furnace", furnace, 2, N, {role = "lithiumFurnace"})
  arm(furnace, 5, S, "lithium"); arm(furnace + 3, 3, W, PLATE)
  put(BOX, furnace + 4, 3, nil, {bar = 3}); put(ARM, science - 1, 3, W, {filter = PLATE, role = "sciencePlate1"})
  machine(CRYO, science, 0, S, PACK)
  arm(science + 2, 5, N, PACK); put(BOX, science + 2, 6, nil, {role = "packs"})
  arm(science, -1, N, "ice"); put(REQ, science, -2, nil, {ask = {ice = 12}, role = "scienceIce"})
  machine(CRYO, cool - 4, 10, S, "fluoroketone-cooling")
  local a, b = fluoro + 4, science + 4
  put("pipe-to-ground", a, 5, N); put("pipe-to-ground", a, 7, S)
  put("storage-tank", a - 3, 7, N, {role = "returnTank"}); pipe(a, 9)
  pipe(a, 8); span(a, 8, EAST, cool - a)
  if armory then
    -- In 2.1.28 the south-facing EM plant takes cold fluid on its east side
    -- and returns hot fluid at the top. Leave gaps for the heat branches.
    span(cool, 8, EAST, 3); span(17, 8, EAST, b - 17); pipe(17, 9)
    machine(Armory.EMP, 16, 10, S, Armory.CHIP)
    put(REQ, 19, 8, nil, {role = "chipFeed"}); arm(19, 9, N)
    arm(17, 14, N, Armory.CHIP); put(BOX, 17, 15, nil, {bar = 5, role = "chips"})
    machine(CRYO, 22, 10, N, Armory.GUN)
    put(REQ, 22, 8, nil, {role = "gunFeed"}); arm(22, 9, N)
    arm(26, 9, S, Armory.GUN); put(BOX, 26, 8, nil, {bar = 2, role = "guns"})
  else
    span(cool, 8, EAST, b - cool)
  end
  pipe(cool, 9); pipe(b, 5); pipe(b, 6); pipe(b, 7)
  pipe(cool, 15)
  if armory then
    span(cool, 15, EAST, 6); span(20, 15, EAST, 2); span(22, 15, EAST, 5)
    for y = 11, 14 do pipe(20, y) end
  else
    span(cool, 15, EAST, b + 3 - cool)
  end
  span(b + 3, 15, N, 18); span(b + 3, -3, W, 3); span(b, -3, S, 2)
  if scale2 then
    -- Second cryogenic science plant at (30,0), branching off the cold line at (27,-3) and hot return at (24,8).
    span(27, -3, EAST, 7); span(34, -3, S, 2)
    put(CRYO, 30, 0, S, {process = PACK, role = "science2", scale2 = true})
    arm(30, -1, N, "ice"); put(REQ, 30, -2, nil, {ask = {ice = 12}, role = "scienceIce2"})
    arm(29, 3, W, PLATE); put(REQ, 28, 3, nil, {ask = {[PLATE] = 8}, role = "sciencePlate2"})
    arm(32, 5, N, PACK); put(BOX, 32, 6, nil, {role = "packs2"})
    for y = 5, 8 do pipe(34, y) end
    put("pipe-to-ground", 33, 8, EAST); put("pipe-to-ground", 25, 8, W)
    -- And a third one, ten tiles on. (Both science plants never rested for a million ticks while lithium, coolant and ice stood full behind them: five hundred packs in ninety thousand ticks, and the last
    -- studies take fifty-five hundred.)
    if scale3 then
      span(34, -3, EAST, 10); span(44, -3, S, 2)
      put(CRYO, 40, 0, S, {process = PACK, role = "science3", scale2 = true})
      arm(40, -1, N, "ice"); put(REQ, 40, -2, nil, {ask = {ice = 12}, role = "scienceIce3"})
      arm(39, 3, W, PLATE); put(REQ, 38, 3, nil, {ask = {[PLATE] = 8}, role = "sciencePlate3"})
      arm(42, 5, N, PACK); put(BOX, 42, 6, nil, {role = "packs3"})
      for y = 5, 8 do pipe(44, y) end
      put("pipe-to-ground", 43, 8, EAST); put("pipe-to-ground", 35, 8, W)
    end
  end
  machine("chemical-plant", 4, -7, N, "ammoniacal-solution-separation")
  mouth("sea", 4, -8, N)
  arm(7, -6, W, "ice"); put(BOX, 8, -6, nil, {bar = 8})
  put("storage-tank", -1, -9, N, {role = "gasTank"})
  pipe(1, -6); span(1, -6, S, 3)
  if scale2 then span(1, -3, W, 9); span(-8, -3, S, 2) end
  pipe(2, -3); pipe(3, -3); pipe(4, -3); pipe(4, -4)
  span(2, -3, S, 4); span(4, -3, EAST, 2); span(6, -3, S, 2)
  -- (Ninety platforms at twenty-four hundred ticks each, one after the other: two thirds of the time from the landing to the first pack, with everything else for the base lying there. The best machine with
  -- four modules makes one in six hundred and fifty, about as fast as there is ice for them.)
  machine(K.locked("automation-3") and "assembling-machine-2" or "assembling-machine-3", 14, -4, W, ICE)
  span(6, -3, EAST, 7)
  put(REQ, 15, -6, nil, {ask = {ice = 50}, role = "floorIce"}); arm(15, -5, N, "ice")
  arm(17, -3, W, ICE); put(BOX, 18, -3, nil, {bar = 3})
  machine("assembling-machine-2", 1, 10, N, CRYO)
  put(REQ, -1, 11, nil, {role = "workshop"}); arm(0, 11, W)
  arm(4, 11, W, CRYO); put(BOX, 5, 11)
end

-- Solar starts the first melt before any other electrical load is admitted.
-- The two reactors share an edge. A cell burns for 200 s, even at no load.
local function station(g, list)
  local put = part(g, list)
  for i = -1, 0 do
    put("nuclear-reactor", 5 * i, 0, N, {role = "core" .. i})
    put(ARM, 5 * i + 2, 5, N, {filter = "depleted-uranium-fuel-cell"})
    put("steel-chest", 5 * i + 2, 6)
    put(HEAT, 5 * i + 4, 5); put(HEAT, 5 * i + 3, 5)
  end
  put("heat-exchanger", 1, -2, N)
  for i = 1, 2 do put("steam-turbine", 1, -2 - 5 * i, N, {role = "steam" .. i}) end
  for y = -9, -1 do put(HEAT, 0, y) end
  put("chemical-plant", 5, -4, N, {recipe = "ice-melting", role = "melt"})
  put("pipe", 5, -1); put("pipe", 4, -1)
  for x = 5, 8 do put(HEAT, x, 0) end
  for y = -5, -1 do put(HEAT, 8, y) end
  put(HEAT, 7, -5)
  put(ARM, 6, -5, N, {filter = "ice"})
  put(REQ, 6, -6, nil, {ask = {ice = 40}, role = "hopper"})
  put("substation", 4, -8)
end

-- Additional 10 MW steam annex repeating the station's right half, joined to the reactor heat tree at (0,0).
function A.annex(g, list, k)
  local put = part(g, list)
  put("heat-exchanger", 1, -2, N, {role = "boiler" .. k})
  for i = 1, 2 do put("steam-turbine", 1, -2 - 5 * i, N, {role = "steam_a" .. k .. "_" .. i}) end
  put("chemical-plant", 5, -4, N, {recipe = "ice-melting", role = "melt" .. k})
  put("pipe", 5, -1); put("pipe", 4, -1)
  for x = 0, 8 do put(HEAT, x, 0, nil, x == 0 and {heat_anchor = true} or nil) end
  for y = -12, -1 do put(HEAT, 0, y) end
  for y = -5, -1 do put(HEAT, 8, y) end
  put(HEAT, 7, -5)
  put(ARM, 6, -5, N, {filter = "ice"})
  put(REQ, 6, -6, nil, {ask = {ice = 40}, role = "hopper" .. k})
  put("substation", 4, -8)
end
A.station = station

local function block(col, w, h, x0, y0, near, margin)
  local best, score
  for r = 0, 3 do
    local g = frame(nil, 0, 0, r)
    for x = -48, 48, 2 do for y = -48, 48, 2 do
      g.ox, g.oy = x, y
      local a, b, u, v = g:rect(x0 - margin, y0 - margin, w + 2 * margin, h + 2 * margin)
      local dx, dy = a + u / 2 - near.x, b + v / 2 - near.y
      local price = abs(dx) + abs(dy) + T.blocked(a, b, u, v) * 6
      if (not score or price < score) and T.any_ore(a, b, u, v) == 0 and E.rect_free(col, a, b, u, v) then
        best, score = frame(nil, x, y, r), price
      end
    end end
  end
  return best
end

-- How many of its slots are for productivity. (Full of modules for speed both science plants and both for lithium stood still for three quarters of the time, a million ticks on end, for want of brine:
-- 270 packs in a hundred thousand ticks where the same works on the bench made 1,100. What is left for speed is still twice what the well gives.)
-- `wells`: with two and more the plants for lithium rest half of the time, and the science plants are all that is slow: those are for speed then.
function A.thrift(e, wells)
  if e.well or e.process ~= PACK and e.process ~= "lithium" then return 0 end
  if e.process == PACK and (wells or 1) >= 2 then return 0 end
  return e.n ~= CRYO and 3 or e.process == PACK and 3 or 5
end
-- More wells of the same field on the pipe of the first. (One gave 45% of what it is rated for after two million ticks and set the pace of the whole planet, with 256% more in three others ten to twenty
-- tiles further on.) What does not fit is left out.
A.WELLS, A.FIELD = 2, 32
local function more_wells(col, layout, first, run)
  local owned, joints, n = {}, {}, 0
  local function learn(list) for _, e in ipairs(list) do
    owned[key(floor(e.x), floor(e.y))] = true
    if e.n == "pipe" then joints[#joints + 1] = {floor(e.x), floor(e.y)} end
  end end
  learn(run)
  local near = {}
  for _, e in ipairs(E.surface().find_entities_filtered{name = "lithium-brine", position = {first.x, first.y}, radius = A.FIELD}) do
    local p = e.position
    if p.x ~= first.x or p.y ~= first.y then near[#near + 1] = {x = p.x, y = p.y, v = abs(p.x - first.x) + abs(p.y - first.y) - min(40, e.amount / 1e4)} end
  end
  table.sort(near, function(a, b) if a.v ~= b.v then return a.v < b.v end return key(a.x, a.y) < key(b.x, b.y) end)
  for _, w in ipairs(near) do
    if n >= A.WELLS then break end
    local jack = {n = "pumpjack", x = w.x, y = w.y, role = "brine" .. n + 2}
    if E.free(col, {jack}) then
      local ends = {}
      for _, j in ipairs(joints) do for q = 1, 4 do
        local x, y = j[1] + R.DX[q], j[2] + R.DY[q]
        local own = not col.occ[key(x, y)] and T.clear(x, y, 1, 1)
        for d = 1, 4 do local k = key(x + R.DX[d], y + R.DY[d]); if col.fl[k] and not owned[k] then own = false end end
        if own then ends[#ends + 1] = {x, y, abs(x - w.x) + abs(y - w.y)} end
      end end
      table.sort(ends, function(a, b) if a[3] ~= b[3] then return a[3] < b[3] end return key(a[1], a[2]) < key(b[1], b[2]) end)
      local finish, pipes = E.provisional(col, {jack}), nil
      for t = 1, min(3, #ends) do
        local tag
        pipes, tag = R.pipe(col, D.jack_starts(w), ends[t][1], ends[t][2], true)
        if pipes then jack.d = R.DIR[tag]; E.claim(col, pipes); break end
      end
      finish(pipes ~= nil)
      if pipes then
        learn(pipes); n = n + 1
        layout[#layout + 1] = jack
        for _, e in ipairs(pipes) do layout[#layout + 1] = e end
      end
    end
  end
  col.wells = 1 + n
end
-- Start at the works so the first piece can dive beneath surrounding machines.
-- A clear tile beside each actual well and the shore pump is the other end.
local function plumbing(col, layout, ports)
  local s = E.surface()
  local first, field
  for _, name in ipairs{"brine", "fluorine"} do
    local goal = ports[name][1]
    local choices = {}
    for _, e in ipairs(s.find_entities_filtered{name = name == "brine" and "lithium-brine" or "fluorine-vent", position = {0, 0}, radius = 180}) do
      choices[#choices + 1] = {p = e.position, v = abs(e.position.x - goal[1]) + abs(e.position.y - goal[2]) - min(20, e.amount / 30000)}
    end
    table.sort(choices, function(a, b) if a.v ~= b.v then return a.v < b.v end return key(a.p.x, a.p.y) < key(b.p.x, b.p.y) end)
    for _, c in ipairs(choices) do
      local p = c.p
      local e = {n = "pumpjack", x = p.x, y = p.y, role = name}
      if E.free(col, {e}) then
        local d = 0
        if abs(p.x - goal[1]) > abs(p.y - goal[2]) then d = p.x < goal[1] and EAST or W
        elseif p.y < goal[2] then d = S end
        e.d = d
        local g = frame(nil, floor(p.x) + 0.5, floor(p.y) + 0.5, d / 4)
        local x, y = g:at(1, -2)
        ports[name][2] = {floor(x), floor(y), 1 + d / 4}
        E.claim(col, {e}); layout[#layout + 1] = e
        if name == "brine" then first = e end
        break
      end
    end
    if not ports[name][2] then return false, name end
  end
  local sea = ports.sea[1]
  local water = T.water
  local near = {}
  for _, k in ipairs(water) do
    local x, y = coords(k)
    local d = abs(x - sea[1]) + abs(y - sea[2])
    if d <= 48 then near[#near + 1] = {k, d} end
  end
  table.sort(near, function(a, b) if a[2] ~= b[2] then return a[2] < b[2] end return a[1] < b[1] end)
  T.water = {}
  for i, q in ipairs(near) do T.water[i] = q[1] end
  local shore = D.shore(col, sea[1], sea[2])
  T.water = water
  if not shore then return false, "shore" end
  -- The intake is outside the pump footprint and must remain ocean.
  for k = -1, 1 do
    local dx, dy = R.DX[shore.q], R.DY[shore.q]
    local inlet = key(shore.x - 2 * dx + k * dy, shore.y - 2 * dy + k * dx)
    if col.occ[inlet] then return false, "pump inlet" end
    col.occ[inlet] = true
  end
  E.claim(col, {shore.e}); layout[#layout + 1] = shore.e
  ports.sea[2] = {shore.x, shore.y, shore.q}
  for _, line in pairs(ports) do for _, p in ipairs(line) do
    local k = key(p[1], p[2])
    if col.occ[k] then return false, "mouth" end
    col.occ[k], col.fl[k] = true, true
  end end
  for _, name in ipairs{"brine", "fluorine", "sea"} do
    local a, b = ports[name][1], ports[name][2]
    for _, p in ipairs{a, b} do col.occ[key(p[1], p[2])], col.fl[key(p[1], p[2])] = nil, nil end
    local run = R.pipe(col, {a}, b[1], b[2])
    if not run then return false, name .. " " .. R.why end
    E.claim(col, run)
    for _, e in ipairs(run) do layout[#layout + 1] = e end
    if name == "brine" then field = run end
  end
  more_wells(col, layout, first, field)
  return true
end

-- Connect each freezable footprint back to a hot branch. Search from every edge tile,
-- preferring dry ground to an equally short crossing. The heat tree itself never jumps.
local steps = {1, -1, 4096, -4096}
function A.heat(col, layout, power, wet)
  local hot, pipes = {}, {}
  for _, e in ipairs(power) do if e.n == HEAT then hot[key(floor(e.x), floor(e.y))] = true end end
  local function attach(e, diagonal)
    local x, y, w, h = size(e)
    local queue, from, count = {}, {}, 0
    local function offer(k, via, d)
      if from[k] ~= nil or col.occ[k] then return end
      local score = d + (wet[k] and 6 or 1)
      local bucket = queue[score] or {}
      bucket[#bucket + 1] = k
      queue[score], from[k], count = bucket, via, count + 1
    end
    local function start(a, b)
      local k = key(a, b)
      if hot[k] then return true end
      offer(k, false, 0)  -- every number, including zero, can be a predecessor
    end
    for i = x, x + w - 1 do if start(i, y - 1) or start(i, y + h) then return true end end
    for j = y, y + h - 1 do if start(x - 1, j) or start(x + w, j) then return true end end
    if diagonal then
      for _, i in ipairs{x - 1, x + w} do if start(i, y - 1) or start(i, y + h) then return true end end
    end
    local d = 1
    while count > 0 and d < 1200 do
      local bucket = queue[d] or {}
      for _, k in ipairs(bucket) do
        count = count - 1
        for _, step in ipairs(steps) do
          local a = k + step
          if hot[a] then
            while k do
              local px, py = coords(k)
              pipes[#pipes + 1] = {n = HEAT, x = px + 0.5, y = py + 0.5}
              hot[k], col.occ[k], k = true, true, from[k]
            end
            return true
          end
          offer(a, k, d)
        end
      end
      d = d + 1
    end
  end
  -- Route annex heat anchors cardinally first, then flood-fill connected annex heat pipes into `hot`
  -- so annex turbines/exchangers/melters see their own connected heat network instead of being blocked by it.
  local layout_heat = {}
  for _, e in ipairs(layout) do
    if e.n == HEAT then layout_heat[key(floor(e.x), floor(e.y))] = true end
  end
  local function flood_heat()
    local q = {}
    for k in pairs(layout_heat) do
      if not hot[k] then
        for _, step in ipairs(steps) do
          if hot[k + step] then q[#q + 1] = k; hot[k] = true; break end
        end
      end
    end
    local h = 1
    while h <= #q do
      local k = q[h]; h = h + 1
      for _, step in ipairs(steps) do
        local n = k + step
        if layout_heat[n] and not hot[n] then hot[n] = true; q[#q + 1] = n end
      end
    end
  end
  for _, e in ipairs(layout) do
    if e.heat_anchor then
      if not attach(e, false) then return nil, "no heat route to " .. e.n end
      hot[key(floor(e.x), floor(e.y))] = true
    end
  end
  flood_heat()
  for _, e in ipairs(layout) do
    if not e.heat_anchor and (prototypes.entity[e.n].heating_energy or 0) > 0 then
      if not attach(e) and not attach(e, true) then
        return nil, "no heat route to " .. e.n
      end
    end
  end
  return pipes
end

-- An ice platform fills the ocean. Concrete then insulates anything with the meltable
-- collision layer. Neither layer is free, and a machine waits on its own footing.
local function paving(col)
  local s = E.surface()
  local function layer(u, item, tiles, deps)
    if #tiles == 0 then return deps end
    local after = {}
    for i = 1, #tiles, 20 do
      local part = {}
      for j = i, min(i + 19, #tiles) do part[#part + 1] = tiles[j] end
      local id = E.add(col, {kind = "floor", early = u.early, remote = u.remote, tile = item, tiles = part, ents = {}, extra = {[item] = #part}, deps = deps}).id
      after[id] = true
    end
    return after
  end
  local order, held = col.queue, {}
  col.queue = {}
  -- (the second plants as well: they wait outside the queue for their machines, nobody laid concrete for them, and what stood ready was refused by the ice for good)
  for _, id in ipairs(col.scale_waiting or {}) do order[#order + 1] = id; held[id] = true end
  for _, id in ipairs(order) do
    local u = col.units[id]
    local ocean, ice = {}, {}
    for _, e in ipairs(u.ents) do
      local x, y, w, h = size(e)
      local pave = prototypes.entity[e.n].collision_mask.layers.meltable
      for a = x, x + w - 1 do for b = y, y + h - 1 do
        local t = s.get_tile(a, b)
        local wet = t.collides_with("water_tile")
        if wet then ocean[#ocean + 1] = {a, b} end
        if pave and (wet or t.collides_with("meltable")) then ice[#ice + 1] = {a, b, layer = "meltable"} end
      end end
    end
    col.crossing = col.crossing + #ocean
    u.deps = layer(u, "concrete", ice, layer(u, ICE, ocean, u.deps))
    if not held[id] then col.queue[#col.queue + 1] = id end
  end
end

local function draw(col, center, wet)
  local s = E.surface()
  local base = C.base(col, center.x, center.y, 38, function(g)
    local x, y = g:rect(0, 1, 8, 8)
    if s.count_tiles_filtered{area = {{x, y}, {x + 8, y + 8}}, collision_mask = "meltable", limit = 1} > 0 then return 1e6 end
    return 0
  end)
  if not base then return false, "camp" end
  local x, y = base:rect(0, 1, 8, 8)
  if s.count_tiles_filtered{area = {{x, y}, {x + 8, y + 8}}, collision_mask = "meltable", limit = 1} > 0 then return false, "pad on ice" end
  local camp = col.units[col.root]
  local silo = {base:ent("rocket-silo", 9, 1, N, 9, 9, {recipe = "rocket-part", role = "silo"}),
    base:ent(ARM, 18, 7, EAST), base:ent(REQ, 19, 7, nil, 1, 1, {role = "launchFeed", ask = {["rocket-fuel"] = 50, ["low-density-structure"] = 50}})}   -- (chips later: `A.tend`)
  local power, works, ports, annexes = {}, {}, {}, {}
  local g = block(col, 14, 19, -5, -12, center, 0)
  if not g then return false, "no power site" end
  station(g, power)
  E.claim(col, power)
  local scale2 = col.cfg.aquilo_scale2 ~= false
  local scale3 = scale2 and center.wide and col.cfg.aquilo_scale3 ~= false
  local row = scale3 and block(col, 56, 25, -10, -9, center, center.margin) or nil
  if scale3 and not row then return false, "no room for three" end
  row = row or scale2 and block(col, 46, 25, -10, -9, center, center.margin) or nil
  if not row then
    scale2 = false
    row = block(col, 30, 25, -2, -9, center, center.margin)
  end
  if not row then return false, "no works site" end
  col.scale2 = scale2 or nil
  if col.cfg.aquilo_armory then
    col.armory = {waiting = {}}
    silo[3].role = "launchFeed"
  end
  col.scale3 = scale3 or nil
  A.cell(row, works, ports, col.armory, scale2, scale3)
  -- Fuel is primed by hand. Later deliveries reach the cores by ordinary arms.
  local add = part(g, works)
  add(ARM, -3, -1, N, {filter = ROD}); add(REQ, -3, -2, nil, {ask = {[ROD] = 5}})
  add(ARM, 5, 2, EAST, {filter = ROD}); add(REQ, 6, 2, nil, {ask = {[ROD] = 5}})
  col.occ = {}
  for _, list in ipairs{camp.ents, col.units[col.pad_unit].ents, silo, power, works} do E.claim(col, list) end
  -- Add up to two 10 MW steam annexes (20->30 MW total) so speed-moduled cryo plants never trip the 10 MW starter exchanger.
  col.annex_count = 0
  for k = 1, 2 do
    local ag = block(col, 9, 13, 0, -12, center, 1)
    if ag then
      local list = {}
      A.annex(ag, list, k)
      E.claim(col, list)
      annexes[#annexes + 1] = list
      col.annex_count = col.annex_count + 1
    end
  end
  local panels = {}
  local pole = power[#power]
  T.wet = wet
  -- Reserve the axes of the process pipes so a well cannot steal an endpoint.
  for _, e in ipairs(works) do if e.n == "pipe-to-ground" then
    local d = 1 + (e.d + 8)%16 / 4
    for i = 0, 10 do
      local x, y = floor(e.x) + R.DX[d] * i, floor(e.y) + R.DY[d] * i
      col.ug[key(x, y) * 2 + (R.DX[d] == 0 and 1 or 0)] = true
      if i > 0 and col.occ[key(x, y)] and col.fl[key(x, y)] then break end
    end
  end end
  local patience, haste, wetCost = R.PATIENCE, R.HASTE, R.WET_COST
  R.PATIENCE, R.HASTE, R.WET_COST = 0.3, 1.3, 0.35
  local ok, why = plumbing(col, works, ports)
  R.PATIENCE, R.HASTE, R.WET_COST = patience, haste, wetCost
  T.wet = nil
  if not ok then return false, why end
  -- The rest of the grid waits for the starter turbine, even the first roboport.
  local root = table.remove(col.queue)
  local first = E.add(col, {kind = "power", ents = power})
  local loads = {}
  for _, e in ipairs(power) do
    if e.n == "nuclear-reactor" or e.role == "melt" then
      local fuel = e.role == "melt" and "ice" or ROD
      loads[#loads + 1] = {n = fuel, q = fuel == "ice" and 3 or 20, at = e.n, x = e.x, y = e.y}
    end
  end
  E.add(col, {kind = "start", ents = {}, extra = {[ROD] = 40, ice = 3}, loads = loads, deps = {[first.id] = true}})
  col.grid = {}
  local function wire(e, list)
    for _, p in ipairs(col.grid) do
      if max(abs(e.x - p.x), abs(e.y - p.y)) <= (p.e.n == "substation" and 9 or 2) then return true end
    end
    local post = E.spot(col, e.x, e.y, "substation", 8)
    if not post then return false end
    local poles = {post}
    E.claim(col, poles); E.join(col, poles)
    for _, q in ipairs(poles) do list[#list + 1] = q end
    return true
  end
  E.join(col, {pole})
  col.queue[#col.queue + 1] = root
  C.robots(col, 28, 20)
  local feed = {camp.ents[2], camp.ents[3]}
  E.join(col, feed)
  for i = 3, #feed do E.add(col, {kind = "feed", ents = {feed[i]}}) end
  local layout = {}
  local lists = {camp.ents, silo, works}
  for _, al in ipairs(annexes) do lists[#lists + 1] = al end
  for _, list in ipairs(lists) do for _, e in ipairs(list) do
    layout[#layout + 1] = e
    if e.n == REQ or e.n == BOX then E.cover(col, e.x, e.y, 23) end
    if e.n == "pumpjack" then E.cover(col, e.x, e.y, 48) end
  end end
  for _, e in ipairs(power) do if e.n == REQ then E.cover(col, e.x, e.y, 23) end end
  for i = root + 1, #col.units do local u = col.units[i]
    if u.kind == "port" then for _, e in ipairs(u.ents) do layout[#layout + 1] = e end end
  end
  -- Heat each relay port from the landing network before a well can draw a
  -- detour through ground that only this port can reach.
  local priority = {}
  for _, e in ipairs(layout) do if e.n == "roboport" then priority[#priority + 1] = e end end
  for _, e in ipairs(layout) do if e.n ~= "roboport" then priority[#priority + 1] = e end end
  local pipes, fail = A.heat(col, priority, power, wet)
  if not pipes then return false, fail end
  for i = 1, 20 do
    local panel = E.spot(col, pole.x, pole.y, "solar-panel", 32)
    if not panel then return false, "solar" end
    E.claim(col, {panel}); panels[i] = panel
  end
  local later = col.grid
  col.grid = {later[1]}
  for _, e in ipairs(panels) do if e.n == "solar-panel" and not wire(e, panels) then return false, "panels" end end
  E.add(col, {kind = "solar", ents = panels})
  for i = 2, #col.grid do later[#later + 1] = col.grid[i] end
  col.grid = later

  local poles = {}
  for _, e in ipairs(power) do if e.n == ARM then layout[#layout + 1] = e end end
  T.wet = wet
  for _, e in ipairs(layout) do
    if (e.n == ARM or e.n == "pumpjack" or e.n == "electric-furnace" or e.process) and not wire(e, poles) then
      T.wet = nil; return false, "wire"
    end
  end
  T.wet = nil
  if col.fail then return false, "grid" end
  local function batch(name, list, n)
    local group, sector = {}, nil
    for _, e in ipairs(list) do
      local zone = floor(e.x / 24) * 256 + floor(e.y / 24)
      for i, p in ipairs(col.ports) do
        if max(abs(e.x - p.x), abs(e.y - p.y)) < 53 then zone = zone * 16 + i; break end
      end
      if e.role == "gasTank" then zone = "reserve" end
      if #group > 0 and (#group >= n or zone ~= sector) then
        E.add(col, {kind = name, ents = group}); group = {}
      end
      group[#group + 1], sector = e, zone
    end
    if #group > 0 then E.add(col, {kind = name, ents = group}) end
  end
  -- A missing causeway must not hold up local power or the platform press.
  local function near(a, b)
    local function rank(e)
      return max(abs(floor(e.x / 24)), abs(floor(e.y / 24))) * 10000 + floor(e.x / 24) * 256 + floor(e.y / 24)
    end
    if rank(a) ~= rank(b) then return rank(a) < rank(b) end
    return key(a.x, a.y) < key(b.x, b.y)
  end
  table.sort(poles, near); table.sort(pipes, near)
  batch("grid", poles, 2)
  batch("heat", pipes, 12)
  local machines, plants, scale_plants = {}, {}, {}
  col.process = {}
  col.furnace_ents = {}
  for _, e in ipairs(works) do
    if e.role == "gasTank" then col.gas_tank_ent = {n = e.n, x = e.x, y = e.y, d = e.d} end
    if e.role == "lithiumFurnace" then col.furnace_ent = e; col.furnace_ents[#col.furnace_ents + 1] = e end
    if e.role == "lithiumFurnace2" then col.furnace_ents[#col.furnace_ents + 1] = e end
    if e.process then col.process[#col.process + 1] = e end
    if e.process == Armory.CHIP or e.process == Armory.GUN then
      E.add(col, {kind = "armory", ents = {e}})
    elseif e.scale2 then scale_plants[#scale_plants + 1] = e
    elseif e.n == CRYO then plants[#plants + 1] = e else machines[#machines + 1] = e end
  end
  table.sort(machines, near)
  batch("works", machines, 8)
  for k, al in ipairs(annexes) do E.add(col, {kind = "annex", ents = al}) end
  E.add(col, {kind = "kit", ents = {}, extra = {["refined-concrete"] = 120, superconductor = 60, ["processing-unit"] = 60, [A.quick()] = not K.locked("speed-module") and (K.locked("automation-3") and 2 or 4) or nil}})
  batch("cryo", plants, 1)
  col.scale_waiting = {}
  for _, e in ipairs(scale_plants) do
    local u = E.add(col, {kind = "cryo2", ents = {e}})
    col.scale_waiting[#col.scale_waiting + 1] = table.remove(col.queue)
  end
  col.scale_cryo = #col.scale_waiting > 0 and #col.scale_waiting or nil
  E.add(col, {kind = "silo", ents = silo})
  for _, u in ipairs(col.units) do
    u.early = u.kind == "pad" or u.kind == "power" or u.kind == "start" or u.kind == "solar"
    for _, e in ipairs(u.ents) do if not u.early and max(abs(e.x), abs(e.y)) > 45 then u.remote = true end end
  end
  col.crossing = 0
  -- (Everything the base needs comes with the first ship. With only what heats the place on it, five more flights followed in nine hundred thousand ticks, each with twenty-five rockets of ammunition, for
  -- goods that went into fifty: the first pack came at 4.55 million, and the engineer had landed at 3.64.)
  col.initial_only = col.cfg.aquilo_whole == false or nil
  paving(col)
  if col.armory then Armory.reserve(col) end
  col.heat = #pipes
  return true
end

function A.design(col)
  local wet = {}
  for _, k in ipairs(T.water) do wet[k] = true end
  local best, best_score
  for i = 1, 32 do
    if i == 17 and best then break end
    -- (with a third science plant first, and as it was before when there is no ground for that)
    local center = {x = floor(20 * math.cos(i * 2.4)), y = floor(20 * math.sin(i * 2.4)), wide = i <= 16}
    center.margin = i%3
    local q = {}
    for k, v in pairs(col) do q[k] = type(v) == "table" and k ~= "cfg" and {} or v end
    local ok, why = draw(q, center, wet)
    E.log{event = "aquilo", try = i, ok = ok, why = why, heat = q.heat, crossing = q.crossing, annexes = q.annex_count, wells = q.wells, science = q.scale3 and 3 or q.scale2 and 2 or 1}
    if ok then
      local score = (q.heat or 0) + 4 * (q.crossing or 0) - (q.annex_count or 0) * 150 - 60 * ((q.wells or 1) - 1)
      if not best_score or score < best_score then best, best_score = q, score end
    end
  end
  if best then for k, v in pairs(best) do col[k] = v end; return true end
  return false, "no heated site"
end

function A.ready(col, u)
  return u.early or col.hot and (not u.remote or col.cleared)
end

-- Only Nauvis goods go through the normal resupply route. The colony
-- orders these in addition to its standing rocket-part buffer.
-- (Once the first science plant works, holmium for two thousand packs lies there, not for five hundred: a plate makes five lithium and a round trip takes a hundred and twenty thousand ticks. On the bench
-- one plant made nine hundred packs in a hundred thousand ticks, and then two made three hundred and fifty, standing still between the ships.)
A.STEADY = {["holmium-plate"] = 500, ["solid-fuel"] = 60}
function A.reserve(col)
  local home = col.armory and col.armory.home or {}
  if not col.hot then return home end
  local all = {}
  for n, q in pairs(home) do all[n] = q end
  for n, q in pairs(A.STEADY) do all[n] = (all[n] or 0) + q end
  -- (What the plants after the first three are made of. They came with the second supply ship, 300,000 ticks after the first pack, and with them three times as much lithium and twice as many packs.)
  local more = col.scale_waiting and #col.scale_waiting or 0
  if more > 0 then
    for n, q in pairs{superconductor = 20, ["refined-concrete"] = 40, ["processing-unit"] = 20} do all[n] = (all[n] or 0) + q * more end
  end
  -- (and the modules of the first plants with them. Asked for once the silo stood they came two flights later: the science plant worked without a pause at a third of its pace, 170 packs in a hundred
  -- thousand ticks for four hundred thousand)
  if not col.cryo_mod and not K.locked("speed-module-2") then
    all["speed-module-2"] = 21
    if not K.locked("productivity-module-2") then all["productivity-module-2"] = 6 end
  end
  return all
end

-- The way to the Edge is learnt: lithium, coolant and holmium are for the guns now, not for packs nobody studies with. (A condition on the network that never holds, as a player would set it.)
function A.rest_science(col)
  if col.science_off or not (col.cfg and col.cfg.edge) or col.cfg.edge_only == false then return end
  local t = E.force().technologies["stellar-discovery-solar-system-edge"]
  if not t or type(t) == "number" or not t.researched then return end
  col.science_off = true
  local n = 0
  for _, m in pairs(E.surface().find_entities_filtered{name = CRYO, force = "player"}) do
    local r = m.get_recipe()
    if r and r.name == PACK then
      local ok = pcall(function()
        local c = m.get_or_create_control_behavior()
        c.logistic_condition = {first_signal = {type = "item", name = PACK}, comparator = "<", constant = 0}
        c.connect_to_logistic_network = true
      end)
      if ok then n = n + 1 end
    end
  end
  E.log{event = "armory", step = "science rests", plants = n}
end
function A.tend(col)
  if col.landed and game.tick % 600 < 60 then A.rest_science(col) end
  -- (what came with the first ship was only what heats the place: from the day he stands there everything is ordered, warm or not)
  if col.landed and col.initial_only then col.initial_only = nil end
  local h, f = col.hand, E.force()
  local t = col.role.steam1
  local tank, arm = col.role.returnTank, col.role.makeup
  if tank and arm and tank.valid and arm.valid and not col.regulated then
    local red = defines.wire_connector_id.circuit_red
    arm.get_wire_connector(red, true).connect_to(tank.get_wire_connector(red, true))
    local c = arm.get_or_create_control_behavior()
    c.circuit_enable_disable = true
    c.circuit_condition = {first_signal = {type = "fluid", name = "fluoroketone-hot"}, comparator = "<", constant = 250}
    col.regulated = true
  end
  local hopper = col.role.hopper
  local empty = hopper and hopper.valid and not hopper.logistic_network and hopper.get_item_count("ice") == 0
  if (not col.prime or col.prime.done and empty) and hopper and h and not h.away then
    local box = col.role.hopper
    local amount = min(80, h.c.get_item_count("ice") - 3)
    if amount >= 10 then
      col.prime = E.add(col, {kind = "prime", early = true, ents = {}, extra = {ice = amount}, loads = {{n = "ice", q = amount, at = REQ, x = box.position.x, y = box.position.y}}})
    end
  end
  if not col.hot and col.prime and col.prime.done and t and t.valid and (t.get_fluid_count("steam") > 0 or t.energy > 0) then
    col.hot, col.initial_only = true, nil
    E.log{event = "steam"}
  end
  local rock = {"lithium-iceberg-big", "lithium-iceberg-huge"}
  local need_ice = h and not h.away and (not col.prime or empty) and h.c.get_item_count("ice") < 15
  local need_floor = h and not h.away and (h.need[ICE] or 0) > 0 and (col.stock_seen[ICE] or 0) < h.need[ICE] and not col.cleared
  if h and not h.away and not h.dig and col.pad and col.pad.valid and (not f.technologies["lithium-processing"].researched or need_ice or need_floor) then
    local best, d
    for _, e in ipairs(E.surface().find_entities_filtered{name = rock, position = h.c.position, radius = 70}) do
      local v = cost(h.c.position, e.position) + cost(col.land, e.position) / 2
      if not d or v < d then d, best = v, e end
    end
    if best then
      h.dig = {x = best.position.x, y = best.position.y, n = best.name, t = game.tick, from = {h.c.position.x, h.c.position.y}}
      h.dig_e = best
    end
  end
  if col.built.robots and not col.returns then
    col.returns = {substation = 1, ["big-electric-pole"] = 1, ["medium-electric-pole"] = 1, ice = 1, [ICE] = 1, lithium = 1, concrete = 1, [HEAT] = 1, pipe = 1, ["pipe-to-ground"] = 1}
  end
  if not col.cleared and col.built.robots and hopper and hopper.valid and hopper.logistic_network then
    for _, e in ipairs(E.surface().find_entities_filtered{name = rock, position = {col.base.x, col.base.y}, radius = 52}) do e.order_deconstruction(f) end
    col.cleared = true
  end
  for _, e in ipairs(col.process) do
    if e.e and e.e.valid and f.recipes[e.process].enabled and not e.e.get_recipe() then
      e.e.set_recipe(e.process)
      if e.e.supports_direction then e.e.direction = e.d end
    end
  end
  -- Break the ammonia/ice lock: when the ammonia tank fills up, separation halts and ice starves nuclear steam.
  -- Deconstruct and rebuild the dead-end storage tank with robots to vent excess ammonia cleanly.
  local gas = col.role.gasTank
  if col.venting then
    if not (gas and gas.valid) and col.gas_tank_ent then
      col.venting = nil
      local gt = col.gas_tank_ent
      E.add(col, {kind = "vent-tank", ents = {{n = gt.n, x = gt.x, y = gt.y, d = gt.d, role = "gasTank"}}})
    end
  elseif gas and gas.valid and col.gas_tank_ent and gas.get_fluid_count("ammonia") > 22000 and (col.stock_seen.ice or 0) < 200 then
    col.venting = game.tick
    gas.order_deconstruction(f)
    E.log{event = "polar_vent", ammonia = gas.get_fluid_count("ammonia"), ice = col.stock_seen.ice or 0}
  end
  -- The first three plants before any rocket: twenty chips go into each of them. (The silo took all that lay there for a rocket that had nothing to carry yet. The base stood after a hundred and sixty
  -- thousand ticks, and its plants waited a hundred and ninety thousand more for two ships with chips.)
  local feed, maker = col.role.launchFeed, col.role[CRYO]
  if feed and feed.valid and not col.feeds and (maker and maker.valid and maker.products_finished >= 3 or (col.stock_seen and col.stock_seen[PACK] or 0) > 0) then
    col.feeds = true
    E.ask(feed, {["rocket-fuel"] = 50, ["low-density-structure"] = 50, ["processing-unit"] = 50})
  end
  if not col.ice_mod and not K.locked("speed-module") and a_steam(col) then
    for _, e in ipairs(col.process or {}) do if e.process == ICE and e.e and e.e.valid then
      local item = (col.stock_seen["speed-module-2"] or 0) >= 2 and "speed-module-2" or (col.stock_seen["speed-module"] or 0) >= 2 and "speed-module" or nil
      if item then col.ice_mod = item; E.modules(col, "ice-speed", {e}, item) end
    end end
  end
  -- Speed-module the cryogenic science chain once power annex 1 has steam (5.6 -> 20..40 Cryo SPM).
  -- Re-check when science2/lithium2 come online so deferred expansion plants also receive speed modules.
  if not K.locked("speed-module") then
    local mod = not K.locked("speed-module-2") and "speed-module-2" or "speed-module"
    local a1 = col.role.steam_a1_1
    local power_ok = (col.annex_count or 0) == 0 or (a1 and a1.valid and (a1.get_fluid_count("steam") > 0 or a1.energy > 0))
    if power_ok then
      local sci, lith, furn = col.role[PACK], col.role.lithium, col.role.lithiumFurnace
      if sci and sci.valid and lith and lith.valid and furn and furn.valid then
        local list = {}
        for _, e in ipairs(col.process or {}) do
          if (e.process == PACK or e.process == "lithium" or e.process == "fluoroketone-cooling") and e.e and e.e.valid then list[#list + 1] = e end
        end
        for _, fe in ipairs(col.furnace_ents or (col.furnace_ent and {col.furnace_ent} or {})) do
          if fe.e and fe.e.valid then list[#list + 1] = fe end
        end
        -- (the pump as well: all of it hangs on one well that gives less from day to day)
        for _, k in ipairs{"brine", "brine2", "brine3"} do
          local well = col.role[k]
          if well and well.valid then list[#list + 1] = {n = well.name, x = well.position.x, y = well.position.y, e = well, well = true} end
        end
        local prod = not K.locked("productivity-module-2") and "productivity-module-2" or nil
        local key_m = mod .. ":" .. #list .. (prod and "+" or "") .. (col.wells or 1)
        if #list > 0 and col.cryo_mod ~= key_m then
          col.cryo_mod = key_m
          local thrift = {}
          for _, e in ipairs(list) do if prod and A.thrift(e, col.wells) > 0 then thrift[#thrift + 1] = e end end
          E.modules(col, "cryo-speed", list, mod, nil, function(e) return prototypes.entity[e.n].module_inventory_size - (prod and A.thrift(e, col.wells) or 0) end)
          if #thrift > 0 then E.modules(col, "cryo-yield", thrift, prod, nil, function(e) return A.thrift(e, col.wells) end) end
        end
      end
    end
    local chip = col.role[Armory.CHIP]
    if power_ok and chip and chip.valid and col.chip_mod ~= mod then
      for _, e in ipairs(col.process or {}) do
        if e.process == Armory.CHIP and e.e and e.e.valid then
          col.chip_mod = mod
          E.modules(col, "chip-speed", {e}, mod)
          break
        end
      end
    end
  end
  -- Release deferred science2/lithium2 units once the base 3 cryos stand and a new cryogenic plant is in network stock.
  if col.scale_waiting and #col.scale_waiting > 0 and col.silo and col.silo.valid then
    local net = col.silo.surface.find_logistic_network_by_position(col.silo.position, "player")
    local shop = col.role[CRYO]
    if net and shop and shop.valid and shop.products_finished >= 3 and net.get_item_count(CRYO) > 0 then
      local id = table.remove(col.scale_waiting, 1)
      col.queue[#col.queue + 1] = id
    end
  end
  if col.armory then
    Armory.tend(col)
  elseif col.role.workshop and not col.ordered and f.recipes[CRYO].enabled then
    E.ask(col.role.workshop, {[PLATE] = 20, superconductor = 20, ["refined-concrete"] = 40, ["processing-unit"] = 20})
    col.ordered = true
  end
end
C.PLANET.aquilo = A
return A
