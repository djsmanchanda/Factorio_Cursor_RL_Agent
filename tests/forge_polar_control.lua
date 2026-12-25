-- Path: tests/forge_polar_control.lua | Purpose: Commission an unloaded cold hull, interrupt both supplies and prove a restart using real cargo and panel power.
local P = require("polar")
local S = require("space")
local E = require("engine")
local CELL = "uranium-fuel-cell"
local function start()
  local f = E.force()
  for _, t in pairs(f.technologies) do if not t.researched and t.level <= 7 then t.researched = true end end
  local p = f.create_space_platform{name = "Commissioning", planet = "nauvis", starter_pack = "space-platform-starter-pack"}
  p.apply_starter_pack()
  local ents, tiles = P.plan(true)
  storage.F = {p = p, t0 = game.tick, ents = ents}
  p.hub.request_missing_construction_materials = false
  S.lay(p, ents, tiles)
  local inv = p.hub.get_inventory(defines.inventory.hub_main)
  for n, q in pairs(S.missing(p)) do assert(inv.insert{name = n, count = q} == q) end
end
script.on_event(defines.events.on_tick, function()
  if not storage.F then start(); return end
  local st = storage.F
  local t, p = game.tick - st.t0, st.p
  if t%60 ~= 0 then return end
  local open, r = P.tend(p, st.ents)
  if open > 0 then return end
  local hub = p.hub.get_inventory(defines.inventory.hub_main)
  local c = r.reactor
  local steam = r.turbine0.get_fluid_count("steam")
  local water = r.water.get_fluid_count("water")
  local fuel = c.burner.remaining_burning_fuel
  local spent = hub.get_item_count("depleted-uranium-fuel-cell")
  local function report(event)
    E.log{event = event, temp = c.temperature, boiler = r.boiler.temperature, water = water, steam = steam, fuel = fuel, spent = spent,
      next_cell = c.get_fuel_inventory().get_item_count(), power = r.turbine0.energy}
  end
  if not st.stage then
    report("cold")
    assert(fuel == 0 and c.temperature < 30 and steam == 0)
    hub.insert{name = CELL, count = 1}
    hub.insert{name = "ice", count = 30}
    st.stage = 1
  elseif st.stage == 1 and steam > 0 and water > 100 then
    report("online")
    -- Close the hub's ice arm, and reclaim all but two panels. Real crafting
    -- and the idle drain use up the tank. No temperature or fluid is set.
    local panels = 0
    for _, e in ipairs(st.ents) do
      if e.n == "solar-panel" then
        panels = panels + 1
        if panels > 2 then e.e.order_deconstruction(p.force); e.removed = true end
      elseif e.n == "inserter" and e.x == -4.5 and e.y == 3.5 then
        st.arm = e.e
        st.arm.use_filters = true
      end
    end
    assert(st.arm)
    for i = #st.ents, 1, -1 do if st.ents[i].removed then table.remove(st.ents, i) end end
    st.stage = 2
  elseif st.stage == 2 and spent > 0 and fuel == 0 and water < 1 and steam < 1 then
    report("starved")
    hub.insert{name = CELL, count = 3}
    hub.insert{name = "ice", count = 60}
    st.arm.use_filters = false
    st.stage = 3
  elseif st.stage == 3 and water > 100 and steam > 0 and fuel > 0 and c.get_fuel_inventory().get_item_count() > 0 and r.turbine0.energy > 0 then
    report("restarted")
    script.finish_test(true)
  end
  if t%12000 == 0 then report("reserve") end
  if t >= 180000 then script.finish_test(false) end
end)
