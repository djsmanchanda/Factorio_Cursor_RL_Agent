-- Path: verification/belt/scenario/control.lua | Purpose: Observe checked belt routes in a disposable headless test scenario.

local function position(tile)
  return {x = tile.x + 0.5, y = tile.y + 0.5}
end

local function key(tile)
  return tile.x .. ":" .. tile.y
end

local function place(surface, spec)
  assert(surface.can_place_entity(spec), "blocked fixture placement: " .. spec.name ..
    " at " .. spec.position.x .. "," .. spec.position.y)
  return assert(surface.create_entity(spec), "fixture placement failed")
end

local function connected(first, second)
  if first.type == "underground-belt" and first.belt_to_ground_type == "input" then
    return first.underground_belt_neighbour == second
  end
  for _, output in pairs(first.belt_neighbours.outputs) do
    if output == second then return true end
  end
  return false
end

script.on_init(function()
  local payload = assert(helpers.json_to_table(script.test_arg))
  local cert = payload.certificate
  local underground = payload.belt:gsub("transport%-belt", "underground-belt")
  local reach = prototypes.entity[underground].max_underground_distance
  assert(reach == cert.reach, "certificate reach disagrees with loaded prototype")

  local surface = game.create_surface("belt-pilot", {
    seed = 1,
    default_enable_all_autoplace_controls = false,
    autoplace_settings = {entity = {treat_missing_as_default = false, settings = {}}},
  })
  surface.request_to_generate_chunks({0, 0}, 1)
  surface.force_generate_chunk_requests()

  local tiles = {}
  for _, tile in ipairs(payload.obstacles) do
    tiles[#tiles + 1] = {name = "landfill", position = tile}
  end
  for _, belt in ipairs(cert.world) do
    tiles[#tiles + 1] = {name = "landfill", position = belt.tile}
  end
  surface.set_tiles(tiles)

  for _, tile in ipairs(payload.obstacles) do
    place(surface, {name = "steel-chest", position = position(tile), force = "player"})
  end

  local belts = {}
  for _, belt in ipairs(cert.world) do
    local is_surface = belt.kind == "surface"
    belts[key(belt.tile)] = place(surface, {
      name = is_surface and payload.belt or underground,
      position = position(belt.tile), direction = defines.direction[belt.direction],
      type = not is_surface and belt.kind or nil, force = "player",
    })
  end

  local source = assert(belts[key(cert.source)])
  local previous = source
  local tunnels = 0
  for _, tile in ipairs(cert.steps) do
    local next_belt = assert(belts[key(tile)])
    assert(connected(previous, next_belt), "engine sees no output to " .. key(tile))
    if previous.type == "underground-belt" and previous.belt_to_ground_type == "input" then
      tunnels = tunnels + 1
    end
    previous = next_belt
  end
  storage.sink = assert(belts[key(cert.destination)])
  assert(previous == storage.sink and source ~= storage.sink, "invalid delivery fixture endpoints")
  assert(source.get_transport_line(1).insert_at_back({name = "iron-plate", count = 1}),
    "could not inject test item")
  storage.report = {
    engine_version = script.active_mods.base, mods = script.active_mods,
    belt = payload.belt, surface = surface.name, force = source.force.name,
    prototype_reach = reach, observed_edges = #cert.steps, observed_tunnels = tunnels,
    start_tick = game.tick,
  }
end)

script.on_event(defines.events.on_tick, function(event)
  local sink = storage.sink
  for lane = 1, 2 do
    if sink.get_transport_line(lane).get_item_count("iron-plate") > 0 then
      storage.report.delivered = 1
      storage.report.delivery_tick = event.tick
      helpers.write_file("belt-pilot.json", helpers.table_to_json(storage.report), false)
      script.finish_test(true)
      return
    end
  end
  assert(event.tick - storage.report.start_tick < 900, "no delivery within 900 game ticks")
end)
