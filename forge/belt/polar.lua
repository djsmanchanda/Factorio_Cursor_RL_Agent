-- Path: forge/belt/polar.lua | Purpose: Extend a grown freighter for the 30,000 km outer leg to Aquilo.
local Ship = require("ship")
local E = require("engine")
local S = require("space")
local frame = require("frame")
local K = require("tech")
local P = {targets = {"big-oxide-asteroid", "big-carbonic-asteroid", "big-metallic-asteroid"}}
local N, EAST, SOUTH, W = 0, 4, 8, 12

-- A new hull may exchange its port gun bank for fission. Two long arms reach
-- directly between hub and core. Its water comes from a second outlet of the
-- melter; the preferred flow goes to the steam generator.
local function fission(ents, advance)
  -- Use the grown planner's melter and propellant inlets as the datum. The
  -- exchanger faces away from the reactor; size the return around the turbines.
  local melt, fuel
  for _,e in ipairs(ents) do
    if e.recipe=="ice-melting" then melt=e end
    if e.recipe=="thruster-oxidizer" then fuel=e end
  end
  if not melt or not fuel then return nil,"missing fuel plant" end
  local g=frame(nil,melt.x+6.5,melt.y-3.5)
  local banks=math.ceil(10/5.82)
  local tail=3+5*banks
  for i = #ents, 1, -1 do
    local e = ents[i]
    local x,y=e.x-g.ox,e.y-g.oy
    local wing=x < -7 and y < -4 and (e.n=="fast-inserter" or e.n=="gun-turret" or e.n=="transport-belt")
    local bank=x < -4 and y >= -4 and y < 1 and not (x > -5 and y < -3) and
        (e.n=="gun-turret" or e.n=="fast-inserter" or e.n=="transport-belt" and x < -7)
    if wing or bank or x < -5 and e.n=="solar-panel" then
      table.remove(ents, i)
    elseif e.recipe == "ice-melting" then e.d = N; e.y = e.y - 1; e.role = "melt"
    elseif e.x == fuel.x+1 and e.y == fuel.y-2 and e.n == "inserter" then e.role = "oxidizer"
    elseif e.gate == "signal-V" then e.role = "propellant" end
  end
  local function put(n, x, y, d, opt)
    local w, h = E.size(n, d)
    ents[#ents + 1] = g:ent(n, x, y, d, w, h, opt)
  end
  -- (the last tile turns away: straight on it would run into the side of the rocket belt, and magazines that no launcher takes would fill its lane)
  -- Follow a longer bow with the fragment guns. A railgun too far ahead is exposed even with a full magazine belt.
  local row = -6 - (advance or 0)
  for y = -6, row + 1, -1 do put("transport-belt", -8, y, N) end
  for x = -13, -8 do put("transport-belt", x, row, x == -13 and N or W) end
  for x = -13, -9, 2 do
    put("fast-inserter", x, row - 1, SOUTH, {filter = Ship.AMMO})
    put("gun-turret", x, row - 3, N)
  end
  -- The two bays of the hauler find a new place on the other side of the hub, where its furnaces made a few magazines from ore. A leg out there takes six hundred
  -- rockets and a thousand magazines, and there are none on Aquilo: without the forty slots there was room for the way out or for the colony, never for the way home.
  -- (The hull for the edge has bays of its own there.)
  -- (Bays keep to even tiles. A panel and an accumulator make way: the turbines give a hundred times as much.)
  if not advance then
    for i = #ents, 1, -1 do
      local e = ents[i]
      local w, h = E.size(e.n, e.d)
      local ore = e.y >= 1 and e.y < 13 and e.x >= 9 and e.x < 16 or e.y >= 1 and e.y < 5 and e.x >= 4 and e.x < 9
      if ore or e.x + w / 2 > 4 and e.x - w / 2 < 12 and e.y + h / 2 > 2 and e.y - h / 2 < 14 then table.remove(ents, i) end
    end
    put("cargo-bay", 4, 2, N); put("cargo-bay", 8, 2, N)
    -- (and four more astern of them, where panels and accumulators stood: what the works out there are made of filled three flights of a hundred and seventy thousand ticks each. No wider than that: with a
    -- column of three to starboard, out in front of nobody's guns, the ship was lost on its first way out, and the engineer with it)
    for x = 4, 8, 4 do for y = 6, 10, 4 do put("cargo-bay", x, y, N) end end
    -- (Its last machine makes most of the rockets, see `brew` in expedition.lua: the better kind with modules is three times as fast.)
    if not K.locked("automation-3") then for _, e in ipairs(ents) do if e.recipe == Ship.AMMO then e.n, e.mods = "assembling-machine-3", 4 end end end
  end
  put("nuclear-reactor", -12, -4, N, {role = "reactor"})
  put("long-handed-inserter", -6, -2, EAST, {filter = "uranium-fuel-cell", role = "feed"})
  put("long-handed-inserter", -6, -1, W, {filter = "depleted-uranium-fuel-cell"})
  put("heat-exchanger", -11, 1, SOUTH, {role = "boiler"})
  for i = 0, banks-1 do put("steam-turbine", -11, 3 + 5 * i, N, {role = "turbine" .. i}) end
  for x = -8, -6 do put("pipe", x, 4) end
  put("storage-tank", -8, 5, N, {role = "water"})
  put("pipe-to-ground", -6, 8, N); put("pipe-to-ground", -6, 12, SOUTH)
  put("pipe", -12, tail); put("pipe", -6, tail)
  for x = -12, -6 do put("pipe", x, tail+1) end
  for y = 1, tail-1 do put("pipe", -12, y) end
  put("fast-inserter", -5, -3, EAST, {filter = "rocket"})
  put("transport-belt", -6, -3, W)
  put("fast-underground-belt", -7, -3, W, {io = "input"})
  put("fast-underground-belt", -13, -3, W, {io = "output"})
  for i = 0, 3 do
    local y = -3 - 3 * i
    for j = 0, 2 do put("transport-belt", -14, y - j, N) end
    put("fast-inserter", -15, y - 1, EAST, {filter = "rocket"})
    put("rocket-turret", -18, y - 2, N)
  end
  -- A live solar supply in Nauvis orbit is enough to insert the first cell
  -- and melt the first ice. Keep it for the next cold start.
  for i = 0, 3 do put("solar-panel", 1 + 3 * i, 14, N) end
  for i = 0, 2 do put("solar-panel", -15, 2 + 3 * i, N) end
  return ents, S.solid(Ship.deck(ents))
end

-- Keep every existing entity. Find a free arm on the hub with a straight exit through
-- the gun belt. Rockets get a separate stream so they cannot plug the magazine feed.
function P.plan(nuclear, advance)
  local ents = Ship.plan(true)
  if nuclear then return fission(ents, advance) end
  local used, half, bottom = {}, 4, 0
  local function occupy(e)
    local w, h = E.size(e.n, e.d)
    for x = e.x - w / 2, e.x + w / 2 - 1 do for y = e.y - h / 2, e.y + h / 2 - 1 do used[x * 4096 + y] = true end end
    if e.n == "gun-turret" then half = math.max(half, math.abs(e.x) + w / 2) end
    bottom = math.max(bottom, e.y + h / 2)
  end
  for _, e in ipairs(ents) do occupy(e) end
  local G
  for _, mirror in ipairs{true, false} do
    for y = -4, 3 do
      local g, clear = frame(nil, 0, y, 0, mirror), true
      for x = 4, half do local a, b = g:tile(x, 0); if used[a * 4096 + b] then clear = false end end
      if clear then G = g; break end
    end
    if G then break end
  end
  if not G then return nil, "no ammunition exit" end
  local function put(n, x, y, d, w, h, extra) ents[#ents + 1] = G:ent(n, x, y, d, w, h, extra) end
  put("fast-inserter", 4, 0, W, 1, 1, {filter = "rocket"})
  for x = 5, half - 1 do put("transport-belt", x, 0, EAST) end
  for i = 0, 3 do
    local y = -3 * i
    for j = 0, 2 do put("transport-belt", half, y - j, N) end
    put("fast-inserter", half + 1, y - 1, W, 1, 1, {filter = "rocket"})
    put("rocket-turret", half + 2, y - 2, N, 3, 3)
  end
  -- The freighter stays narrow. Put the additional generation aft, clear of the nozzle.
  for _, mirror in ipairs{true, false} do
    G = frame(nil, 0, bottom, 0, mirror)
    for i = 0, 3 do for j = 0, 3 do put("solar-panel", 4 + 3 * i, 3 * j, N, 3, 3) end end
  end
  return ents, S.solid(Ship.deck(ents))
end

-- Match by physical footprint and direction. Clear only parts of the old drawing
-- that have no successor. The game returns their contents to the hub.
function P.refit(ship, nuclear)
  local plan, tiles = P.plan(nuclear)
  if not plan then return false end
  local function slot(e) return e.n .. ":" .. e.x .. ":" .. e.y .. ":" .. (e.d or 0) end
  local keep = {}
  for _, e in ipairs(plan) do keep[slot(e)] = e end
  for _, old in ipairs(ship.ents) do
    local new = keep[slot(old)]
    if new and new.filter == old.filter then
      new.e, new.g = old.e, old.g
    elseif old.e and old.e.valid then
      old.e.order_deconstruction(ship.p.force)
    end
  end
  ship.ents, ship.tiles, ship.polar = plan, tiles, true
  return true
end

-- Whoever gives his own goals is not held up by a study that is not among them.
P.STUDY = require("config").POLAR_STUDY
function P.armed(st)
  local t = E.force().technologies
  for _, n in ipairs(P.STUDY) do
    if not t[n].researched then for _, g in ipairs(st.cfg.goals or {}) do if g == n then return false end end end
  end
  return true
end
local fragments = {}
for _, size in ipairs{"medium", "small"} do
  for _, material in ipairs{"oxide", "carbonic", "metallic"} do
    fragments[#fragments + 1] = size .. "-" .. material .. "-asteroid"
  end
end

-- An arm that has taken what its machine has no use for never moves again. Back into the hub with it.
local function free(p, ents)
  local hub = p.hub.get_inventory(defines.inventory.hub_main)
  for _, e in ipairs(ents) do
    local held = e.n == "inserter" and e.e and e.e.valid and e.e.held_stack
    local to = held and held.valid_for_read and e.e.drop_target
    local recipe = to and to.type == "assembling-machine" and to.get_recipe()
    if recipe then
      local fits = false
      for _, i in pairs(recipe.ingredients) do fits = fits or i.name == held.name end
      if not fits and hub.insert(held) == held.count then
        E.log{event = "ship", step = "frees an arm", item = held.name, at = {e.x, e.y}}
        held.clear()
      end
    end
  end
end
function P.tend(p, ents)
  local open = S.tend(p, ents)
  local roles = {}
  if game.tick % 600 < 60 then free(p, ents) end
  for _, e in ipairs(ents) do if e.role == "melt" and e.e and e.e.valid and e.e.direction ~= e.d then e.e.direction = e.d end end
  for _, e in ipairs(ents) do if e.role and e.e and e.e.valid then roles[e.role] = e.e end end
  if roles.water and roles.propellant and roles.oxidizer and not roles.oxidizer.get_control_behavior() then
    local green = defines.wire_connector_id.circuit_green
    roles.propellant.get_wire_connector(green, true).connect_to(roles.water.get_wire_connector(green, true))
    roles.oxidizer.get_wire_connector(green, true).connect_to(roles.propellant.get_wire_connector(green, true))
    local b = roles.oxidizer.get_or_create_control_behavior()
    b.circuit_enable_disable = true
    b.circuit_condition = {first_signal = {type = "fluid", name = "water"}, comparator = ">", constant = 100}
  end
  for _, e in ipairs(ents) do
    if (e.n == "rocket-turret" or e.n == "gun-turret") and e.e and e.e.valid and e.configured ~= e.e then
      for i, n in ipairs(e.n == "rocket-turret" and P.targets or fragments) do e.e.set_priority_target(i, n) end
      e.e.ignore_unprioritised_targets = true
      e.configured = e.e
    end
  end
  if roles.propellant and roles.water then
    -- Reserve water before either propellant arm can drain the steam loop.
    local b = roles.propellant.get_or_create_control_behavior()
    local speed = roles.water.get_fluid_count("water") > 100 and Ship.PACE or 0
    if b.circuit_condition.constant ~= speed then b.circuit_condition = {first_signal = {type = "virtual", name = "signal-V"}, comparator = "<", constant = speed} end
  end
  return open, roles
end

-- What lies in the hub before it leaves: enough for both ways. (Six hundred rockets go on the way out, a hundred while it hangs over Aquilo and six hundred to a thousand on
-- the way back, with explosives three. Of two ships that left with thirteen hundred one came home with fifty and one was lost on its last third.) Guns and belts fill from it first.
P.stores = {rocket = 1600, ["firearm-magazine"] = 2500, ["uranium-fuel-cell"] = 20}
P.least = {rocket = 1500, ["firearm-magazine"] = 2400}
P.spare = {["transport-belt"] = 4, ["repair-pack"] = 20, ["space-platform-foundation"] = 10}
-- (What the turbines need stays in the tank. It swallows twelve hundred pieces of ice before one is left in the hub: the hub alone said for good that there was no fuel.)
function P.reach(p, roles) return Ship.reach(p, roles.water and math.max(0, roles.water.get_fluid_count("water") - 250) or 0) end
-- (Seventeen round trips with the best explosives took 260 to 730 rockets, and the last three hundred cost thirty thousand ticks at home each time)
P.ENOUGH = 1200
-- Magazines by how much damage bullets have learnt to do: there and back it was 2,000 with the seventh level and 1,450 with the eighth. (It never left with less than 2,400, half of them for nothing, and a
-- rocket lifts a hundred.) `level`: the next one to learn.
local AMMO = Ship.AMMO
local LOADS = {{10, 1700, 1600}, {9, 2100, 2000}, {0, P.stores[AMMO], P.least[AMMO]}}
function P.tune(level)
  for _, q in ipairs(LOADS) do if level >= q[1] then P.stores[AMMO], P.least[AMMO] = q[2], q[3]; return end end
end
function P.floor()
  local t = E.force and E.force().technologies["stronger-explosives-5"]
  return t and t.researched and P.ENOUGH or P.least.rocket
end
function P.ready(p, ents, roles)
  local hub = p.hub.get_inventory(defines.inventory.hub_main)
  if hub.get_item_count("rocket") < P.floor() or hub.get_item_count(Ship.AMMO) < P.least[Ship.AMMO] or P.reach(p, roles) < 1500 then return false end
  local guns = 0
  for _, e in ipairs(ents) do
    if not (e.e and e.e.valid) then return false end
    if e.n == "rocket-turret" then
      if e.e.get_inventory(defines.inventory.turret_ammo).get_item_count("rocket") < 5 then return false end
      guns = guns + 1
    end
  end
  if guns < 4 then return false end
  if not roles.reactor then return true end
  return roles.boiler.temperature >= 500 and roles.turbine0.get_fluid_count("steam") > 0 and roles.water.get_fluid_count("water") > 150
    and roles.reactor.burner.remaining_burning_fuel > 0 and hub.get_item_count("uranium-fuel-cell") + roles.reactor.get_fuel_inventory().get_item_count() >= 12
end
return P
