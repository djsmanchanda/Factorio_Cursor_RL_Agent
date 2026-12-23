-- Path: tests/forge_space_control.lua | Purpose: Hands Forge's platform plan a silo, its cargo and a landing pad, and reports what comes down.
local S = require("space")
local function put(t) t.tick = game.tick - (storage.t0 or game.tick); helpers.write_file("forge.jsonl", helpers.table_to_json(t) .. "\n", true) end

local function start()
  local s, f = game.surfaces.nauvis, game.forces.player
  storage.t0 = game.tick
  local port = s.find_entities_filtered{name = "roboport", force = "player"}[1]
  local x, y = port.position.x, port.position.y
  for _, e in pairs(s.find_entities_filtered{area = {{x - 60, y - 60}, {x + 60, y + 60}}, type = {"tree", "simple-entity", "cliff"}}) do e.destroy() end
  local at = s.find_non_colliding_position("rocket-silo", {x + 16, y - 10}, 60, 1)
  storage.silo = s.create_entity{name = "rocket-silo", position = at, force = f}
  s.create_entity{name = "substation", position = {at.x - 6, at.y}, force = f}
  s.create_entity{name = "electric-energy-interface", position = {at.x - 8, at.y + 4}, force = f}
  storage.silo.use_transitional_requests = true
  -- the save's own chest holds spare inserters and poles: the cargo must do without them
  for _, c in pairs(s.find_entities_filtered{type = "logistic-container", force = "player"}) do c.get_inventory(defines.inventory.chest).clear() end
  storage.ents, storage.tiles = S.plan(2)
  local cargo = S.bill(storage.ents)
  cargo["space-platform-starter-pack"], cargo["space-platform-foundation"] = 1, 163
  for n, q in pairs(cargo) do
    while q > 0 do q = q - s.create_entity{name = "passive-provider-chest", position = s.find_non_colliding_position("passive-provider-chest", {x + 5, y + 8}, 40, 1), force = f}.insert{name = n, count = q} end
  end
  storage.p = f.create_space_platform{name = "Test", planet = "nauvis", starter_pack = "space-platform-starter-pack"}
  storage.pad = s.create_entity{name = "cargo-landing-pad", position = s.find_non_colliding_position("cargo-landing-pad", {x - 14, y + 14}, 40, 2), force = f}
  local point = storage.pad.get_requester_point()
  local sec = point.sections[1] or point.add_section()
  sec.set_slot(1, {value = {type = "item", name = S.PACK, quality = "normal"}, min = 200, import_from = "nauvis"})
end

script.on_event(defines.events.on_tick, function(e)
  if not storage.t0 then start() return end
  local t = e.tick - storage.t0
  if storage.silo.rocket_silo_status == defines.rocket_silo_status.building_rocket then storage.silo.rocket_parts = 50 end
  if t % 60 ~= 0 then return end
  local p = storage.p
  if p.hub and not storage.laid then storage.laid = true; put{event = "hub", tiles = S.lay(p, storage.ents, storage.tiles)} end
  if storage.laid and not storage.built and t % 600 == 0 then storage.memo = storage.memo or {}; S.request(p, S.missing(p), storage.memo) end
  if storage.laid and not storage.built and S.tend(p, storage.ents) == 0 then storage.built = true; put{event = "built"} end
  local n = storage.pad.get_inventory(defines.inventory.cargo_landing_pad_main).get_item_count(S.PACK)
  if n >= 200 or t >= 90000 then
    local hub = {}
    for _, c in pairs(p.hub and p.hub.get_inventory(defines.inventory.hub_main).get_contents() or {}) do hub[c.name] = c.count end
    put{event = "end", landed = n, hub = hub}
    script.finish_test(true)
  end
end)
