-- Path: forge/belt/ship.lua | Purpose: The freighter: a platform that makes its own fuel from asteroids, defends itself and carries goods between planets.
--
-- Everything stands round the hub, as on the science platform. Four arms catch and crush one kind of chunk each, two of them ice, which is rare
-- and makes all the water. Two chemical plants turn water with carbon and with iron ore into fuel and oxidizer for one thruster; a tank of each
-- holds more than a trip takes. Furnaces and an assembler make magazines from the rest of the ore and from plates that come up as cargo: a rocket
-- lifts plates for 250 magazines but only 100 magazines. A belt along the front hands them to the turrets.
local frame = require("frame")
local E = require("engine")
local M = {}
local N, EA, SO, W = 0, 4, 8, 12
M.AMMO, M.KEEP = "firearm-magazine", 1000
-- What flies along to put back what asteroids knock off: the platform does that by itself, in flight too.
M.SPARE = {["transport-belt"] = 20, ["underground-belt"] = 4, ["solar-panel"] = 4, ["medium-electric-pole"] = 6, inserter = 4, ["fast-inserter"] = 6, ["gun-turret"] = 10, ["asteroid-collector"] = 2, ["electric-furnace"] = 1,
  ["repair-pack"] = 50, ["space-platform-foundation"] = 20}

-- The left tile of a turret whose inserter stands in column x.
local function min_x(x, s) return s == -1 and x - 1 or x end
-- Hub on tiles -4 .. 3 both ways, front at -y, thruster at +y.
local function arm(F, a, pole, chunk, recipe, gives, keep, out)
  out[#out + 1] = F:ent("crusher", a, -7, EA, 3, 2, {recipe = recipe})
  out[#out + 1] = F:ent("fast-inserter", a, -5, N, 1, 1, {gate = gives, keep = keep})
  out[#out + 1] = F:ent("inserter", a + 2, -5, SO, 1, 1, {filter = chunk})
  out[#out + 1] = F:ent("medium-electric-pole", a + 1, -5)
  out[#out + 1] = F:ent("inserter", a + 1, -8, N)
  out[#out + 1] = F:ent("medium-electric-pole", pole, -8)
  out[#out + 1] = F:ent("asteroid-collector", a, -11, N, 3, 3, {chunk = chunk})
end
function M.plan(guns, arms, walls)
  arms = arms or "fast-inserter"   -- a turret in full fire empties a magazine a second: a plain arm brings less than that, and the two at the hub feed a whole side each
  guns = guns or {0, 5, -5, 8, -8, 11, -11, 14}   -- columns of the turrets, counted from the middle; behind the belt if negative; 0: one between the collectors
  local e, F = {}, frame(nil, 0, 0, 0)
  local function put(n, x, y, d, w, h, extra) e[#e + 1] = F:ent(n, x, y, d, w, h, extra) end
  arm(F, -4, -4, "metallic-asteroid-chunk", "metallic-asteroid-crushing", "iron-ore", 150, e)
  arm(F, 1, 3, "carbonic-asteroid-chunk", "carbonic-asteroid-crushing", "carbon", 50, e)
  arm(frame(nil, 0, 0, 1), -4, -4, "oxide-asteroid-chunk", "oxide-asteroid-crushing", "ice", 50, e)
  arm(frame(nil, 0, 0, 3), 1, 3, "oxide-asteroid-chunk", "oxide-asteroid-crushing", "ice", 50, e)
  -- magazines for the front: up the gap between the arms, then under them to both sides
  local ammo = {filter = M.AMMO}
  for _, s in ipairs{-1, 1} do
    local x, way = s == -1 and -1 or 0, s == -1 and W or EA
    put(arms, x, -5, SO, 1, 1, {filter = M.AMMO})
    put("transport-belt", x, -6, N); put("transport-belt", x, -7, N); put("transport-belt", x, -8, way)
    put("underground-belt", x + s, -8, way, 1, 1, {io = "input"}); put("underground-belt", x + 4 * s, -8, way, 1, 1, {io = "output"})
    local function at(a) return s == -1 and -1 - a or a end   -- a tiles out from the gap
    local far = 0
    for _, g in ipairs(guns) do far = math.max(far, math.abs(g)) end
    for a = 5, far do put("transport-belt", at(a), -8, way) end
    for a = 7, far, 6 do put("medium-electric-pole", at(a), -9) end
    if far > 8 and far < 13 then put("medium-electric-pole", at(10), -9) end
    for _, g in ipairs(guns) do if g ~= 0 then
      local a = math.abs(g)
      put(arms, at(a), g > 0 and -9 or -7, g > 0 and SO or N)
      put("gun-turret", min_x(at(a), s), g > 0 and -11 or -6, N, 2, 2)
    else if s == 1 then put(arms, 0, -9, SO); put("gun-turret", -1, -11, N, 2, 2) end end end
  end
  -- a wall takes the blow in front of the first row
  if walls ~= false then
    local row = {}
    for _, q in ipairs(e) do if q.n == "gun-turret" and q.y < -9 then for x = math.floor(q.x) - 1, math.floor(q.x) do row[x] = true end end end
    for x in pairs(row) do put("stone-wall", x, -12) end
  end
  -- magazines: ore runs down a belt past four furnaces, their plates come back on the next one to an assembler beside the hub
  put("fast-inserter", 4, 1, W, 1, 1, {filter = "iron-plate", gate = "iron-plate", above = 0}); put("inserter", 4, 3, EA, 1, 1, {gate = M.AMMO, keep = M.KEEP})
  put("assembling-machine-2", 5, 1, N, 3, 3, {recipe = M.AMMO})
  put("fast-inserter", 4, -1, W, 1, 1, {filter = "iron-ore", gate = "iron-ore", above = 60})
  for x = 5, 9 do put("transport-belt", x, -1, EA) end
  for y = -1, 11 do put("transport-belt", 10, y, SO) end
  for y = 2, 11 do put("transport-belt", 9, y, N) end
  put("fast-inserter", 8, 2, EA)
  for y = 0, 9, 3 do
    put("electric-furnace", 12, y, N, 3, 3)
    put("long-handed-inserter", 11, y, EA); put("inserter", 11, y + 1, W); put("medium-electric-pole", 11, y + 2)
  end
  put("medium-electric-pole", -5, 0); put("medium-electric-pole", 4, 0); put("medium-electric-pole", 8, 0)
  -- ice to water
  put("inserter", -5, 2, EA); put("chemical-plant", -8, 1, N, 3, 3, {recipe = "ice-melting"})
  for x = -8, -4 do put("pipe", x, 4) end
  put("pipe-to-ground", -3, 4, W); put("pipe-to-ground", 0, 4, EA); put("pipe", 1, 4)
  -- fuel on the left, oxidizer on the right
  put("inserter", -2, 4, N); put("chemical-plant", -4, 5, N, 3, 3, {recipe = "thruster-fuel"})
  put("inserter", 3, 4, N); put("chemical-plant", 1, 5, N, 3, 3, {recipe = "thruster-oxidizer"})
  put("medium-electric-pole", 0, 5)
  for _, p in ipairs{{-4, 8}, {-4, 9}, {-3, 9}, {1, 8}, {2, 8}, {2, 9}, {3, 9}} do put("pipe", p[1], p[2]) end
  put("storage-tank", -7, 9, EA, 3, 3); put("storage-tank", 4, 9, N, 3, 3)
  put("thruster", -2, 9, N, 4, 5)
  -- power
  for _, y in ipairs{-1, 2, 5, 8} do for _, x in ipairs{-11, -15, -19} do put("solar-panel", x, y, N, 3, 3) end end
  for _, x in ipairs{-12, -16} do put("medium-electric-pole", x, 1); put("medium-electric-pole", x, 7) end
  -- foundation: under everything, and what joins it to the hub
  local tiles = {}
  local function pave(x, y, w, h) for a = x, x + w - 1 do for b = y, y + h - 1 do if a < -4 or a > 3 or b < -4 or b > 3 then tiles[a .. "," .. b] = {a, b} end end end end
  for _, q in ipairs(e) do
    local w, h = E.size(q.n, q.d)
    local x, y = math.floor(q.x - w / 2 + 0.01), math.floor(q.y - h / 2 + 0.01)
    -- a collector's mouth hangs over the edge
    if q.n == "asteroid-collector" then if q.d == N then y, h = y + 1, h - 1 elseif q.d == EA then w = w - 1 else x, w = x + 1, w - 1 end end
    pave(x, y, w, h)
  end
  pave(-12, -1, 1, 12); pave(-16, -1, 1, 12); pave(-8, -1, 3, 2); pave(4, 0, 7, 1); pave(-1, 4, 2, 5); pave(-5, 8, 3, 1); pave(3, 8, 2, 1)
  return e, tiles
end
return M
