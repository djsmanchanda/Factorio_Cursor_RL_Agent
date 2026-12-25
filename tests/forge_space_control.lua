-- Path: tests/forge_space_control.lua | Purpose: Hands Forge's platform plan a silo, its cargo and a landing pad, lets it grow once, and reports what comes down.
local S = require("space")
local function put(t) t.tick = game.tick - (storage.t0 or game.tick); helpers.write_file("forge.jsonl", helpers.table_to_json(t) .. "\n", true) end

local function count(l) local n = 0; for _ in pairs(l) do n = n + 1 end return n end
local function store(cargo)
  local s, at = game.surfaces.nauvis, storage.chests
  for n, q in pairs(cargo) do
    while q > 0 do q = q - s.create_entity{name = "passive-provider-chest", position = s.find_non_colliding_position("passive-provider-chest", {at[1] + 5, at[2] + 8}, 40, 1), force = "player"}.insert{name = n, count = q} end
  end
end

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
  local ents, tiles = S.plan(1)
  storage.o = {ents = ents, tiles = tiles, size = 1, more = S.step(1)}
  -- machines and panels for the second size lie ready too and are to fly along; of crushers and collectors there is not one more than the first needs
  local cargo = S.bill(ents)
  for n in pairs(cargo) do if n ~= "crusher" and n ~= "asteroid-collector" then cargo[n] = cargo[n] + (storage.o.more[n] or 0) end end
  cargo["space-platform-starter-pack"], cargo["space-platform-foundation"], cargo["speed-module"] = 1, count(tiles), 4
  storage.chests = {x, y}
  store(cargo)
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
  local p, o = storage.p, storage.o
  o.p = p
  local hub = p.hub and p.hub.get_inventory(defines.inventory.hub_main)
  if hub and not storage.laid then storage.laid = true; o.step = "build"; put{event = "hub", tiles = S.lay(p, o.ents, o.tiles)} end
  if not hub then return end
  S.steer(p, o.ents)
  if o.step == "build" then
    local open, want = S.tend(p, o.ents), S.missing(p)
    if t % 600 == 0 then S.request(p, want, o) end
    if open == 0 and not next(want) then
      o.step, storage.up, storage.first = "run", t, S.count(p)
      S.request(p, {}, o)
      local rest = {}
      for _, c in pairs(hub.get_contents()) do rest[c.name] = c.count end
      put{event = "built", size = o.size, flights = game.forces.player.rockets_launched, hub = rest}
    end
  end
  -- a while at the first size, then the next one: what is still missing for it comes with other rockets
  if o.step == "run" and t - storage.up >= 18000 then
    local rate = (S.count(p) - storage.first) / (t - storage.up) * 60
    put{event = "rate", size = o.size, rate = rate, landed = storage.pad.get_inventory(defines.inventory.cargo_landing_pad_main).get_item_count(S.PACK)}
    if o.size == 1 then
      local list, held = S.step(1), {}
      for _, c in pairs(hub.get_contents()) do held[c.name] = c.count end
      local rest = {}
      for n, q in pairs(list) do if q > (held[n] or 0) then rest[n] = q - (held[n] or 0) end end
      store(rest)
      S.enlarge(o)
      put{event = "grows", rest = rest}
      return
    end
    t = 1e9
  end
  if t >= 90000 then
    local rest = {}
    for _, c in pairs(hub.get_contents()) do rest[c.name] = c.count end
    put{event = "end", landed = storage.pad.get_inventory(defines.inventory.cargo_landing_pad_main).get_item_count(S.PACK), hub = rest}
    script.finish_test(true)
  end
end)
