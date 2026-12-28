-- Path: forge/belt/ship.lua | Purpose: The hauler and the freighter: platforms that make their own fuel from asteroids, defend themselves and carry goods between planets.
--
-- Every tile costs twenty plates of steel and a fiftieth of a rocket, so the first ship is as small as it can be, and `plan(true)` is the same ship grown:
-- everything of the small one stays where it is.
-- Three arms at the bow catch and crush one kind of chunk each. The hub is the store: its arms load the turrets beside it without a belt, and it holds the
-- fuel as ice, carbon and ore. Two chemical plants make fuel and oxidizer from those and pump it straight into the thruster. That is a third of what the
-- thruster could burn, and it flies nearly as fast: a full thruster gets only half as much out of its fuel, and drag grows with the square of the speed.
-- Magazines come from plates that fly along, as a rocket lifts plates for 250 of them but only 100 magazines, and from the ore that drifts by.
-- Solar panels carry the average load, accumulators the peaks, when all crushers run at once.
-- The hauler, which takes the engineer and everything a colony begins with, is the same ship with cargo bays (`plan(grown, true)`).
local frame = require("frame")
local E = require("engine")
local M = {}
local N, EA, SO, W = 0, 4, 8, 12
M.AMMO, M.KEEP, M.PACE, M.PACE_GROWN, M.WING = "firearm-magazine", 1000, 120, 150, 1
-- What flies along to put back what asteroids knock off: the platform does that by itself, in flight too.
M.SPARE = {["transport-belt"] = 4, inserter = 2, ["fast-inserter"] = 2, ["gun-turret"] = 2, ["asteroid-collector"] = 2, ["solar-panel"] = 1, accumulator = 1, ["repair-pack"] = 20, ["space-platform-foundation"] = 10}

-- A bay is hold and nothing else: no arm takes from it or puts into it, it has to touch the hub or another bay, and its middle lies on even coordinates (drawn on odd ones its blueprint
-- vanished as soon as the platform came to it). The hub has arms on all four sides, so on the left the two guns beside it go out to the belt of the wing, and two bays in a row lie in
-- their place. That is twice twenty slots for some forty tiles, less than one rocket.
M.BAYS, M.SLOTS = 2, 20
-- (A third one hangs below the outer of those, and the panels under it make room: with it the silo of the first colony flies with everything else, and the engineer need not stand there idle until the ship has been home
-- for it, two hundred and fifty thousand ticks on rich-4.)
M.MORE = 1
-- Panels astern on both sides of the flame, once the inner planets send packs. (Ten of them give 1.8 MW over Nauvis, 1.2 over Gleba and 0.7 over Fulgora. Both ships flew every leg there and back
-- with empty accumulators: furnaces, magazines and fuel at a crawl, and then stood at home for thirty thousand ticks to make up for it.) Nothing may stand on tiles -3 .. 0 behind the thruster.
M.SUN = {{4, 14}, {4, 17}, {7, 13}, {7, 16}, {10, 13}, {10, 16}, {13, 13}, {13, 16}}
M.SUN_PORT = {[true] = {{-8, 14}, {-8, 17}, {-11, 15}, {-14, 9}, {-14, 12}, {-14, 15}}, [false] = {{-8, 14}, {-8, 17}, {-11, 14}, {-11, 17}, {-14, 8}, {-14, 11}}}
-- Hub on tiles -4 .. 3 both ways, the bow at -y, the thruster at +y. The arms of the hub stand on the ring of deck that comes with it.
function M.plan(grown, hauler, sunny)
  local e, F = {}, frame(nil, 0, 0, 0)
  local function put(n, x, y, d, w, h, extra) e[#e + 1] = F:ent(n, x, y, d, w, h, extra) end
  local ammo = {filter = M.AMMO}
  -- ice is the rarest and in the middle
  for _, q in ipairs{{-4, "carbonic", "carbon", 100}, {-1, "oxide", "ice", 100}, {2, "metallic", "iron-ore", 200}} do
    local a, chunk = q[1], q[2] .. "-asteroid-chunk"
    put("crusher", a, -7, EA, 3, 2, {recipe = q[2] .. "-asteroid-crushing"})
    put("fast-inserter", a, -5, N, 1, 1, {gate = q[3], keep = q[4]})
    put("inserter", a + 1, -5, SO, 1, 1, {filter = chunk})   -- (three chunks in ten come out whole)
    put("inserter", a + 1, -8, N)
    put("asteroid-collector", a, -11, N, 3, 3, {chunk = chunk})
  end
  -- Four turrets on either side. Two have an arm of their own from the hub, the third stands beside the collectors: whatever flies at the bow comes into its
  -- range four tiles earlier.
  for _, s in ipairs{-1, 1} do
    local function at(x) return s == 1 and x or -1 - x end
    local function gun(x, y) put("gun-turret", s == 1 and x or -2 - x, y, N, 2, 2) end
    local out, back = s == 1 and EA or W, s == 1 and W or EA
    put("fast-inserter", at(4), -4, back, 1, 1, ammo)
    put("transport-belt", at(5), -4, N); put("transport-belt", at(5), -5, N); put("transport-belt", at(5), -6, out)
    put("fast-inserter", at(5), -7, SO); gun(5, -9)
    local bays = hauler and s == -1
    if not bays then for _, y in ipairs{-3, -1} do put("fast-inserter", at(4), y, back, 1, 1, ammo); gun(5, y) end end
    -- further out one more, and later three: the belt goes on and down between them
    local wing = bays and 2 or grown and 3 or M.WING
    if wing > 0 then
      put("transport-belt", at(6), -6, out)
      for y = -6, 3 * wing - 9 do put("transport-belt", at(7), y, SO) end
      for i = 1, wing do put("fast-inserter", at(8), 3 * i - 9, back); gun(9, 3 * i - 10) end
    end
    -- (the bays are in the way down: an arm hands the magazines over to a second belt, out between the two guns)
    if bays then
      put("fast-inserter", at(8), -5, back)
      for x = 9, grown and 14 or 11 do put("transport-belt", at(x), -5, out) end
      put("fast-inserter", at(11), -6, SO); gun(11, -8)
      if grown then put("fast-inserter", at(14), -6, SO); gun(14, -8); put("fast-inserter", at(14), -4, N); gun(14, -3) end
    end
  end
  -- ice to water, and that under the arms of the hub to both plants
  -- (each of these three arms takes its own kind only: while a refit moved the melter one of them took a cargo bay out of the hub, held it for good, and the ship drifted home without water)
  put("inserter", -5, 3, EA, 1, 1, {filter = "ice"}); put("chemical-plant", -8, 2, W, 3, 3, {recipe = "ice-melting"})
  if hauler then
    for i = 1, M.BAYS do put("cargo-bay", -4 - 4 * i, -2, N, 4, 4) end
    if M.MORE > 0 then put("cargo-bay", -4 - 4 * M.BAYS, 2, N, 4, 4) end
  end
  put("pipe", -5, 4); put("pipe-to-ground", -4, 4, W); put("pipe-to-ground", 0, 4, EA); put("pipe", 1, 4)
  -- Magazines from ore, on their own: down a belt past four furnaces, and the plates come back to a machine that puts nothing but magazines into the hub. (Plates
  -- in the hub go down to whoever asks for them below. A ship with one furnace, a quarter of the magazines, hung over Vulcanus until its guns were empty.)
  put("fast-inserter", 4, 1, W, 1, 1, {filter = "iron-ore", gate = "iron-ore", above = 60}); put("inserter", 4, 3, EA, 1, 1, {gate = M.AMMO, keep = M.KEEP})
  put("assembling-machine-2", 5, 2, N, 3, 3, {recipe = M.AMMO}); put("fast-inserter", 8, 3, EA)
  -- (plates from the hold as well: at home, where they come up by the thousand, it need not wait for the furnaces)
  if hauler then put("inserter", 4, 2, EA, 1, 1, {filter = "iron-plate", gate = "iron-plate", above = 0}) end
  for x = 5, 9 do put("transport-belt", x, 1, EA) end
  for y = 1, 12 do put("transport-belt", 10, y, SO) end
  for y = 3, 12 do put("transport-belt", 9, y, N) end
  for y = 1, 10, 3 do
    put("electric-furnace", 12, y, N, 3, 3)
    put("inserter", 11, y + 1, W); put("long-handed-inserter", 11, y + 2, EA)
  end
  -- fuel on the left, oxidizer on the right, magazines between them
  -- (at full speed the guns have too little time: no carbon goes into the fuel while it flies faster than its pace)
  put("inserter", -3, 4, N, 1, 1, {filter = "carbon", gate = "signal-V", virtual = true, keep = grown and M.PACE_GROWN or M.PACE}); put("chemical-plant", -5, 5, N, 3, 3, {recipe = "thruster-fuel"})
  put("inserter", 3, 4, N, 1, 1, {filter = "iron-ore"}); put("chemical-plant", 1, 5, N, 3, 3, {recipe = "thruster-oxidizer"})
  put("fast-inserter", -2, 4, N, 1, 1, {filter = "iron-plate", gate = "iron-plate", above = 0}); put("inserter", -1, 4, SO, 1, 1, {gate = M.AMMO, keep = M.KEEP})
  -- (a round trip takes seven hundred magazines and more. They were what the freighter waited for in a fifth of its time at home, with everything else on board)
  put("assembling-machine-2", -2, 5, N, 3, 3, {recipe = M.AMMO, mods = hauler and 2 or nil})
  put("pipe", -5, 8); put("pipe", -4, 8); put("pipe", 1, 8)
  put("thruster", -3, 8, N, 4, 5)
  -- power (no poles: a platform is one electric network from end to end)
  local low = hauler and M.MORE or 0   -- (one tile down, below the third bay)
  for _, p in ipairs{{-8, 5}, {4, 5}, {-8, 8}, {4, 8}, {-8, 11}, {4, 11}, {-11, 5 + low}} do put("solar-panel", p[1], p[2], N, 3, 3) end
  for _, p in ipairs{{2, 8}, {-5, 9}, {2, 10}, {-5, 11}} do put("accumulator", p[1], p[2], N, 2, 2) end
  if grown then
    for _, p in ipairs{low > 0 and {-14, 6} or {-11, 2}, {-11, 8 + low}, {-11, 11 + low}} do put("solar-panel", p[1], p[2], N, 3, 3) end
    -- (with four accumulators they run empty on two legs of three and the machines slow down; twice as many and two more panels carry every peak)
    for y = 5, 11, 2 do put("accumulator", 7, y, N, 2, 2) end
  end
  if grown and sunny then for _, l in ipairs{M.SUN, M.SUN_PORT[hauler and true or false]} do for _, p in ipairs(l) do put("solar-panel", p[1], p[2], N, 3, 3) end end end
  return e, M.deck(e)
end
-- What the way out and back takes. The numbers come from the flight bench (README.md): in flight more ice, carbon and ore come in than the thruster burns.
M.REACH = 1500   -- (with a thousand one leg in ten took twice to six times as long)
-- The most magazines one leg has taken, by how much damage the guns have learnt to do. A grown ship is wider and shoots at more.
function M.leg(force, grown) return (force.technologies["physical-projectile-damage-5"].researched and 450 or 540) * (grown and 1.1 or 1) end
-- How much of both propellants the ship can still burn: what is in the thruster and what the ice, carbon and ore in the hub make. One piece of ice gives
-- water for 150, two of carbon or ore make 75.
function M.reach(p, water)   -- (`water`: what lies in a tank; twenty of it are one piece of ice)
  local inv, fuel, ox = p.hub.get_inventory(defines.inventory.hub_main), 0, 0
  for _, t in pairs(p.surface.find_entities_filtered{name = "thruster"}) do fuel = fuel + t.get_fluid_count("thruster-fuel"); ox = ox + t.get_fluid_count("thruster-oxidizer") end
  return math.min(fuel + 37.5 * inv.get_item_count("carbon"), ox + 37.5 * inv.get_item_count("iron-ore"), (fuel + ox + 150 * inv.get_item_count("ice") + 7.5 * (water or 0)) / 2)
end
-- Foundation under everything. (A platform may not enclose empty space: see `solid` in space.lua.)
function M.deck(ents)
  local tiles = {}
  -- (the ring round the hub comes with it, but asteroids break it like the rest)
  for a = -5, 4 do for b = -5, 4 do if a < -4 or a > 3 or b < -4 or b > 3 then tiles[a .. "," .. b] = {a, b} end end end
  for _, q in ipairs(ents) do
    local w, h = E.size(q.n, q.d)
    local x, y = math.floor(q.x - w / 2 + 0.01), math.floor(q.y - h / 2 + 0.01)
    if q.n == "asteroid-collector" then y, h = y + 1, h - 1 end   -- its mouth hangs over the edge
    for a = x, x + w - 1 do for b = y, y + h - 1 do if a < -5 or a > 4 or b < -5 or b > 4 then tiles[a .. "," .. b] = {a, b} end end end
  end
  return tiles
end
return M
