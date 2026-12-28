-- Path: forge/belt/fiber.lua | Purpose: Make the polar refit's carbon fiber from surplus mash and asteroid carbon on Gleba.
local E = require("engine")
local Ship = require("ship")
local Exports = require("exports")
local frame = require("frame")
local M = {}
local FIBER, TARGET = "carbon-fiber", 80
-- Four hundred processors take one each, four guns twenty, and four turrets on each of two ships twenty again: 640, and a hundred and sixty for a hull that is lost. (With 510 the plant had stopped for good
-- when a ship of its own for the Edge came into it: that one lacked its last turret for a million ticks, with 229 empty slots, and Aquilo seventeen pieces for its last processors.)
local function target(col)
  return col.cfg and (col.cfg.edge or col.cfg.aquilo_armory) and 800 or TARGET
end
local function carbon_for(col)
  return math.ceil(target(col) / 1.5)
end
local N, EA, SO, W = 0, 4, 8, 12
local function live(x) return x and x.valid end
local function enabled(col)
  if not Exports.on(col.cfg) then return false end
  for _, world in ipairs(col.cfg.planets or {}) do if world == "aquilo" then return true end end
  return false
end

-- This gap lies between bioflux and science. The nutrient starter and both consumers of mash
-- get first pick. The first egg chamber also takes nutrients before this one.
function M.reserve(col, F)
  col.fiber = nil  -- each trial of the river has its own occupancy map
  if not enabled(col) then return end
  local parts = {
    F:ent("biochamber", 10, -4, N, 3, 3, {role = "fiber", process = FIBER}),
    F:ent("fast-inserter", 10, -1, SO, 1, 1, {role = "fiber_mash", filter = {}}),
    F:ent("inserter", 11, -1, N, 1, 1, {filter = "spoilage"}),
    F:ent("inserter", 12, -1, SO, 1, 1, {role = "fiber_fuel", filter = {}}),
    F:ent("inserter", 13, -4, EA, 1, 1, {filter = "carbon"}),
    F:ent("requester-chest", 14, -4, nil, 1, 1, {role = "fiber_carbon", ask = {carbon = carbon_for(col)}}),
    F:ent("inserter", 13, -3, W, 1, 1, {filter = FIBER}),
    F:ent("passive-provider-chest", 14, -3, nil, 1, 1, {role = "fiber_out", bar = target(col) > 100 and 7 or 2}),
  }
  if not E.free(col, parts) then return end
  E.claim(col, parts)
  col.fiber = {parts = parts}
end

function M.draw(col, F)
  if not enabled(col) then return end
  if not col.fiber and F then M.reserve(col, F) end
  local shop = col.fiber
  if not shop or not shop.parts then return end
  -- An egg is needed to build the chamber. The breeder holds eggs for late jobs.
  -- Wait for the science chamber, and leave this one without a recipe until research.
  local deps = {}
  for id, role in pairs(col.up) do if role == "science" then deps[id] = true end end
  local chamber = table.remove(shop.parts, 1)
  -- (`aside`: the engineer does not stay for it. What is not done when his rocket stands there waits until he comes back for it.)
  local n0 = #col.units
  E.add(col, {kind = "chamber", ents = {chamber}, frame = "p0", deps = deps, late = true})
  E.emit(col, "fiber", shop.parts, {nowire = true})
  -- (`stay`: but for a while he does. The ship for Aquilo is built of this fiber. One left Gleba with the chamber still waiting for its egg; it stood there for 900,000 ticks, and he came back
  -- for it when Aquilo was found: the landing came 658,000 ticks after that. Where he happened to stay 20,000 longer the ship lay ready.)
  for i = n0 + 1, #col.units do col.units[i].aside, col.units[i].stay = true, true end
  if col.landed then
    col.index = nil  -- the damage lookup may already exist on an older save
    for _, e in ipairs(shop.parts) do if e.n:find("%-chest$") then E.cover(col, e.x, e.y, 23) end end
  end
  shop.parts = nil
end

-- An older save can still pay for the extra chamber while the engineer is there.
-- Recover the original frame from the science chamber's center and orientation.
local function retrofit(col)
  if not (col.hand and not col.hand.away and col.up) then return end
  for id, role in pairs(col.up) do if role == "science" then
    local e = col.units[id].ents[1]
    local F = frame(nil, 0, 0, e.d / 4)
    local x, y = F:at(16.5, -2.5)
    F.ox, F.oy = e.x - x, e.y - y
    M.draw(col, F)
    if not col.fiber then col.fiber = {blocked = true} end
    return
  end end
end

-- The ship already crushes carbon. Drop only its surplus in a real pod, without
-- adding a Nauvis order or leaving a standing pad request that could drain fuel.
local function drop(col, ship, need)
  local p = ship and ship.p
  if not (live(p) and p.space_location and p.space_location.name == col.world and live(p.hub)) then return end
  local hold = p.hub.get_inventory(defines.inventory.hub_main)
  local q = math.min(need, hold.get_item_count("carbon") - math.ceil(Ship.REACH / 37.5))
  if q <= 0 or not col.pad.get_inventory(defines.inventory.cargo_landing_pad_main).can_insert{name = "carbon", count = q} then return end
  local pod = p.hub.create_cargo_pod()
  if not pod then return end
  local taken = hold.remove{name = "carbon", count = q}
  local sent = pod.get_inventory(defines.inventory.cargo_unit).insert{name = "carbon", count = taken}
  if sent < taken then hold.insert{name = "carbon", count = taken - sent} end
  pod.cargo_pod_destination = {type = defines.cargo_destination.surface, surface = col.world}
  col.fiber.drop = game.tick
  E.log{event = "fiber", step = "carbon", world = col.world, sent = sent}
  return true
end

local function supply(col, chamber, made)
  local shop, st = col.fiber, storage.F
  if not (st and live(col.pad) and live(col.role.fiber_carbon)) then return end
  if shop.drop and game.tick - shop.drop < 3600 then return end
  -- Recount after delivery so a lost load can be replaced. The requester and
  -- chamber are outside the available stock measured by the logistic network.
  local need = carbon_for(col) - math.ceil(made / 1.5) - (chamber.crafting_progress > 0 and 1 or 0)
    - (col.stock_seen.carbon or 0) - col.role.fiber_carbon.get_item_count("carbon") - chamber.get_item_count("carbon")
  if need > 0 and not drop(col, st.ship, need) then drop(col, st.liner, need) end
end

local function feed(col, m)
  local r = col.role
  if not (live(m) and live(r.fiber_out) and live(r.fiber_mash) and live(r.fiber_fuel)) then return end
  local made = E.force().get_item_production_statistics(E.surface()).get_input_count(FIBER)
  if made >= target(col) then
    col.fiber.done, col.fiber.enough = game.tick, target(col)
    E.log{event = "fiber", step = "made", world = col.world, count = made}
    return
  end
  supply(col, m, made)
  local recipe = E.force().recipes[FIBER]
  if not (recipe and recipe.enabled) then return end
  if not m.get_recipe() then m.set_recipe(FIBER) end
  local running = m.get_recipe()
  if not running or running.name ~= FIBER or col.cold_t or col.egg_t then return end
  if not live(r.science) or r.science.status == defines.entity_status.no_fuel then return end
  -- No fruit until carbon arrives. Finish the last craft even after its carbon
  -- has disappeared from the input inventory, including a mid-craft fuel outage.
  local mash = m.get_item_count("carbon") > 0
  local fuel = m.crafting_progress > 0 or m.is_crafting() or mash and m.get_item_count("yumako-mash") >= 10
  return mash, fuel
end

-- The ground is kept from the start and the chamber comes with the first science. (In the first bill it took a ninth egg and Gleba two hundred and forty thousand ticks longer.)
local function due(col)
  local m = col.role and col.role.science
  return live(m) and m.products_finished > 0
end

-- He has been gone from here for a while, every colony before Aquilo stands, and he is at home: nothing better to do than to finish the chamber.
function M.idle(col)
  local st = storage.F
  local tech = E.force().technologies[FIBER]
  if not (st and st.trips and st.hand and not st.hand.away and tech and tech.researched and col.departed and game.tick - col.departed > 60000) then return false end
  for _, t in ipairs(st.trips) do if t.world ~= "aquilo" and (t.step ~= "run" or t.col and t.col.hand and not t.col.hand.away) then return false end end
  return true
end
function M.tend(col)
  local on = enabled(col)
  if on and col.fiber and col.fiber.parts and col.landed and due(col) and col.hand and not col.hand.away then M.draw(col) end
  if on and not col.fiber then retrofit(col) end
  -- Aquilo is known, its ship waits for the fiber and there is no chamber for it: the engineer comes back.
  local way = E.force and E.force().technologies and E.force().technologies["planet-discovery-aquilo"]
  local shop, r = col.fiber, col.role
  if shop and shop.done and (shop.enough or 0) < target(col) then shop.done = nil end   -- (a save from when fewer were thought to be enough)
  local lacks = on and not (shop and (shop.done or shop.blocked)) and not live(r.fiber)
  col.crew_for = lacks and way and (way.researched or M.idle(col)) and "carbon-fiber" or nil
  if not shop or shop.blocked or shop.done then return end
  local mash, fuel
  if on then mash, fuel = feed(col, r.fiber) end
  -- Both are built with an empty whitelist. The spoilage arm always runs.
  if live(r.fiber_mash) then r.fiber_mash.set_filter(1, mash and "yumako-mash" or nil) end
  if live(r.fiber_fuel) then r.fiber_fuel.set_filter(1, fuel and "nutrients" or nil) end
end

return M
