-- Path: tests/forge_aquilo_control.lua | Purpose: Cold landfall, Nauvis commissioning, pickup by rocket and the real return trip.
local A = require("aquilo")
local E = require("engine")
local S = require("space")
local Ship = require("ship")
local P = require("polar")
local C = require("colony")
local run = require("colony_test")
local load = 200
local CELL = "uranium-fuel-cell"
commands.add_command("forge-aquilo", "", function(cmd) storage.arg = cmd.parameter end)
script.on_event(defines.events.on_entity_damaged, function(e)
  if e.entity.force.name == "player" and (e.entity.surface.name == "aquilo" or e.entity.surface.platform) then E.log{event = "hit", name = e.entity.name, at = e.entity.position} end
end)

local function start(st)
  local f, s = E.force(), game.surfaces.nauvis
  st.home = s.create_entity{name = "cargo-landing-pad", position = s.find_non_colliding_position("cargo-landing-pad", {0, 0}, 150, 2), force = f}
  st.home.get_requester_point().add_section().set_slot(1, {value = {type = "item", name = A.PACK, quality = "normal"}, min = load, import_from = "nauvis"})
  local p = f.create_space_platform{name = "Polar", planet = "nauvis", starter_pack = "space-platform-starter-pack"}
  p.apply_starter_pack()
  st.p = p
  st.ents, st.tiles = Ship.plan(true)
  S.solid(st.tiles)
  S.lay(p, st.ents, st.tiles)
  p.hub.request_missing_construction_materials = false
  local inv = p.hub.get_inventory(defines.inventory.hub_main)
  for n, q in pairs(S.missing(p)) do assert(inv.insert{name = n, count = q} == q, n) end
end

local function fly(st, to)
  st.to = to
  st.p.schedule = {current = 1, records = {{station = to, wait_conditions = {{type = "time", ticks = 4000000}}}}}
  st.p.paused = false
  E.log{event = "departure", to = to}
end

local function visit(st, t)
  local p = st.p
  assert(p.valid, "lost platform")
  if not st.polar then
    if S.tend(p, st.ents) > 0 then return end
    assert(P.refit(st, not st.cfg.solar_test))
    E.log{event = "refit"}
  end
  if not st.loaded then
    S.lay(p, st.ents, st.tiles)
    for n, q in pairs(S.missing(p)) do assert(p.hub.get_inventory(defines.inventory.hub_main).insert{name = n, count = q} == q, n) end
  end
  local open, r = P.tend(p, st.ents)
  local inv = p.hub.get_inventory(defines.inventory.hub_main)
  local at = p.space_location and p.space_location.name
  if not st.loaded and open == 0 then
    local cargo = {rocket = 900, ["firearm-magazine"] = 3200, ice = 60, carbon = 100, ["iron-ore"] = 120}
    if not st.cfg.solar_test then cargo[CELL] = 20 end
    for n, q in pairs(cargo) do assert(inv.insert{name = n, count = q} == q, n) end
    st.loaded = t
  end
  if not st.loaded then return end
  if r.turbine0 and r.turbine1 and not at then
    local watts = 60 * (r.turbine0.energy_generated_last_tick + r.turbine1.energy_generated_last_tick)
    st.peak = math.max(st.peak or 0, watts)
  end
  if r.reactor and not st.burn and r.reactor.burner.remaining_burning_fuel > 0 then
    st.burn = t
    E.log{event = "ignition", temperature = r.reactor.temperature}
  end
  if not st.to and open == 0 and t - st.loaded > 12000 and P.ready(p, st.ents, r) then
    E.log{event = "commission", water = r.water and r.water.get_fluid_count("water"), steam = r.turbine0 and r.turbine0.get_fluid_count("steam"),
      temperature = r.boiler and r.boiler.temperature, spare = inv.get_item_count(CELL)}
    fly(st, "aquilo")
  elseif at == "aquilo" and st.to == "aquilo" then
    if not st.pickup then st.pickup = {}; S.request(p, {[A.PACK] = load}, st.pickup); E.log{event = "pickup"} end
    if inv.get_item_count(A.PACK) >= load then
      E.log{event = "export", packs = inv.get_item_count(A.PACK)}
      S.request(p, {}, st.pickup)
      fly(st, "nauvis")
    end
  elseif at == "nauvis" and st.to == "nauvis" then
    local q = st.home.get_inventory(defines.inventory.cargo_landing_pad_main).get_item_count(A.PACK)
    if q >= load then
      E.log{event = "home", peak = st.peak, count = q, spent = inv.get_item_count("depleted-uranium-fuel-cell"), open = open, rockets = inv.get_item_count("rocket"), magazines = inv.get_item_count("firearm-magazine")}
      script.finish_test(true)
    end
  end
  if t%3600 == 0 then E.log{event = "ship", at = at, open = open, rockets = inv.get_item_count("rocket"), magazines = inv.get_item_count("firearm-magazine"),
    temperature = r.boiler and r.boiler.temperature, water = r.water and r.water.get_fluid_count("water"), steam = r.turbine0 and r.turbine0.get_fluid_count("steam")} end
end

run(function(st, col, t)
  if t == st.cfg.save_at then game.server_save("forge-mid") end
  if t%60 ~= 0 then return end
  local stats = E.force().get_item_production_statistics(game.surfaces.aquilo)
  local n = stats.get_input_count(A.PACK)
  if not st.first and n > 0 then st.first = t; E.log{event = "first"} end
  if t%1800 == 0 then
    local r = C.report(col)
    r.event, r.packs, r.frozen, r.sent = "report", n, 0, st.sent
    for _, u in ipairs(col.units) do for _, e in ipairs(u.ents) do if e.e and e.e.valid and e.e.frozen then r.frozen = r.frozen + 1 end end end
    E.log(r)
  end
  if not st.p and n >= load and col.silo and col.silo.rocket_parts >= 50 then start(st) end
  if st.p then visit(st, t) end
  if t + 60 > st.cfg.max_ticks and script.test_arg then script.finish_test(false) end
end)
