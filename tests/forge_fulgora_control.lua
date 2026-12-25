-- Path: tests/forge_fulgora_control.lua | Purpose: Test a real scrap colony through rocket launch, flight, and delivery to the Nauvis pad.
local F = require("fulgora")
local E = require("engine")
local C = require("colony")
local S = require("space")
local Ship = require("ship")
local run = require("colony_test")
local pack = F.PACK
local load = 200

commands.add_command("forge-fulgora", "", function(cmd) storage.arg = cmd.parameter end)
script.on_event(defines.events.on_entity_damaged, function(e)
  local x = e.entity
  if x.force.name == "player" and x.surface.name == "fulgora" then
    E.log{event = "damage", name = x.name, at = x.position, damage = e.final_damage_amount, kind = e.damage_type.name}
  end
end)

-- The fixture supplies a freighter in orbit and a pad at home. No item is put in the ship
-- from the colony except by a rocket, and only the game's own cargo pods unload it.
local function pickup(st)
  local f, s = E.force(), game.surfaces.nauvis
  local at = s.find_non_colliding_position("cargo-landing-pad", {0,0}, 150, 2)
  st.home = s.create_entity{name = "cargo-landing-pad", position = at, force = f}
  local point = st.home.get_requester_point()
  point.add_section().set_slot(1, {value = {type = "item", name = pack, quality = "normal"}, min = load, import_from = "nauvis"})
  local p = f.create_space_platform{name = "Return", planet = "fulgora", starter_pack = "space-platform-starter-pack"}
  p.apply_starter_pack()
  st.p = p
  st.ents, st.tiles = Ship.plan(true)
  S.solid(st.tiles)
  S.lay(p, st.ents, st.tiles)
  p.hub.request_missing_construction_materials = false
  local hub = p.hub.get_inventory(defines.inventory.hub_main)
  for n, q in pairs(S.missing(p)) do hub.insert{name = n, count = q} end
  for n, q in pairs({[Ship.AMMO] = 1000, ice = 100, ["iron-ore"] = 200, carbon = 100}) do hub.insert{name = n, count = q} end
  S.request(p, {[pack] = load}, {})
  E.log{event = "pickup"}
end

run(function(st, col, t)
  if t == st.cfg.save_at then game.server_save("forge-mid") end
  if t % 60 ~= 0 then return end
  local s, f = game.surfaces.fulgora, E.force()
  local stats = f.get_item_production_statistics(s)
  local count = stats.get_input_count(pack)
  local used = stats.get_output_count("scrap")
  if not st.power and col.rods then
    for _, rod in ipairs(col.rods) do
      if rod.e and rod.e.valid and rod.e.energy > 0 then st.power = t; E.log{event = "power"}; break end
    end
  end
  if used > 0 and not st.loop then st.loop = t; E.log{event = "loop"} end
  if count > 0 and not st.first then st.first = t; E.log{event = "first"} end
  if t % 1800 == 0 then
    local r = C.report(col)
    r.event, r.used, r.sent, r.packs = "report", used, st.sent, count
    if st.p then r.location = st.p.space_location and st.p.space_location.name or "transit" end
    E.log(r)
  end
  if not st.p and (col.stock_seen[pack] or 0) >= load and col.silo and col.silo.rocket_parts >= 50 then pickup(st) end
  local p = st.p
  if st.stop then
    if t >= st.stop + 3 * 10800 then
      E.log{event = "overflow", consumed = used - st.before}
      if script.test_arg then script.finish_test(true) end
    end
    return
  end
  if p then
    local open = S.tend(p, st.ents)
    local got = p.hub.get_inventory(defines.inventory.hub_main).get_item_count(pack)
    if got >= load and not st.export then st.export = t; E.log{event = "export", packs = got} end
    if st.export and open == 0 and not st.left then
      p.schedule = {current = 1, records = {{station = "nauvis", wait_conditions = {{type = "time", ticks = 4e9}}}}}
      p.paused = false
      st.left = true
    end
    local home = st.home.get_inventory(defines.inventory.cargo_landing_pad_main).get_item_count(pack)
    if home >= load then
      E.log{event = "home", delivered = home, packs = count, used = used}
      -- With the launch already measured, close every filtered output tap together.
      -- Only the unfiltered drains can take a scrap product for the next three days.
      for _, u in ipairs(col.units) do for _, e in ipairs(u.ents) do
        if e.filter and e.filter ~= "scrap" then e.e.set_filter(1, nil) end
      end end
      st.stop, st.before = t, used
    end
  end
  if t + 60 > st.cfg.max_ticks and script.test_arg then script.finish_test(false) end
end)
