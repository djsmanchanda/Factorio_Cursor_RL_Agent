-- Path: tests/fixtures/managed_drill_binding.lua | Purpose: Qualify native bot-build provenance on a fresh, disposable Factorio save.

local probe = {}
local surface_name = "managed-drill-binding-probe"
local drill = "electric-mining-drill"
local tag = "managed_drill_binding_source"
local pads = {
  managed = {x=10.5, y=0.5},
  existing = {x=16.5, y=0.5},
  cancelled = {x=10.5, y=6.5},
  copied = {x=16.5, y=6.5},
}

local function pad_at(position)
  for name, pad in pairs(pads) do
    if position.x == pad.x and position.y == pad.y then
      return name
    end
  end
end

function probe.observe_created_ghost(ghost)
  if ghost.ghost_name ~= drill or ghost.surface.name ~= surface_name then
    return
  end
  local pad = assert(pad_at(ghost.position))
  assert(ghost.unit_number)
  local registration = script.register_on_object_destroyed(ghost)
  local source = {
    ghost = ghost,
    unit = ghost.unit_number,
    registration = registration,
    surface = ghost.surface.index,
    force = ghost.force.index,
    pad = pad,
  }
  storage.sources[pad] = source
  storage.by_registration[registration] = pad
  ghost.tags = {[tag]=source.unit}
end

local function create(surface, force, name, x, y, fields)
  fields = fields or {}
  fields.name, fields.force, fields.position = name, force, {x=x, y=y}
  return assert(surface.create_entity(fields), "could not create " .. name)
end

local function create_foreign_ghost(surface, force, pad, tags)
  local position = pads[pad]
  local ghost = create(surface, force, "entity-ghost", position.x, position.y,
    {inner_name=drill, direction=defines.direction.south})
  if tags then
    ghost.tags = tags
  end
  return ghost
end

local function initialise(execute_build_plan)
  storage.sources = {}
  storage.by_registration = {}
  storage.builds = {}
  storage.native_destroyed = {}
  local surface = game.create_surface(surface_name, {
    default_enable_all_autoplace_controls=false,
    autoplace_settings={entity={treat_missing_as_default=false}},
  })
  surface.request_to_generate_chunks({0, 0}, 2)
  surface.force_generate_chunk_requests()
  local tiles = {}
  for x = -10, 24 do
    for y = -12, 12 do
      tiles[#tiles+1] = {name="grass-1", position={x=x, y=y}}
    end
  end
  surface.set_tiles(tiles)

  local force = game.forces.player
  local port = create(surface, force, "roboport", 0, 0)
  create(surface, force, "electric-energy-interface", 0, -6)
  create(surface, force, "substation", 0, -4)
  port.energy = port.electric_buffer_size
  local provider = create(surface, force, "passive-provider-chest", 4.5, 4.5)
  assert(provider.insert{name=drill, count=4} == 4)
  for _, pad in pairs(pads) do
    assert(surface.create_entity{name="iron-ore", position=pad, amount=100000})
  end

  local foreign = create_foreign_ghost(surface, force, "existing")
  local actions = {}
  for _, pad in ipairs({"managed", "existing", "cancelled"}) do
    actions[#actions+1] = {action_type="place_ghost", entity=drill, direction="south", position=pads[pad]}
  end
  local report = execute_build_plan(
    {approved_actions={"project_more_ghosts"}},
    {surface=surface.name, force=force.name, phases={{name="qualify", actions=actions}}}
  )
  assert(report.placed_ghosts == 2 and report.already_present_ghosts == 1)
  assert(foreign.valid and storage.sources.existing == nil and next(foreign.tags or {}) == nil)
  storage.replay_already_present = report.already_present_ghosts

  local managed = storage.sources.managed
  local cancelled = storage.sources.cancelled
  create_foreign_ghost(surface, force, "copied", managed.ghost.tags)
  local copied_tags = cancelled.ghost.tags
  assert(cancelled.ghost.destroy())
  local replacement = create_foreign_ghost(surface, force, "cancelled", copied_tags)
  storage.replacement_ghost_unit = replacement.unit_number
  assert(storage.replacement_ghost_unit ~= cancelled.unit)
  assert(port.get_inventory(defines.inventory.roboport_robot).insert{
    name="construction-robot", count=8,
  } == 8)
end

local function bot_built(event)
  local entity = event.entity
  if not entity.valid or entity.name ~= drill or entity.surface.name ~= surface_name then
    return
  end
  local pad = assert(pad_at(entity.position))
  local token = event.tags and event.tags[tag]
  local source = storage.sources[pad]
  local matching_scope = source ~= nil and source.surface == entity.surface.index
    and source.force == entity.force.index
  local original_valid = source ~= nil and source.ghost.valid
  local native_unit_match = source ~= nil and entity.unit_number == source.unit
  local matching_ghost = false
  if original_valid then
    local ghosts = entity.surface.find_entities_filtered{
      name="entity-ghost", position=entity.position, radius=0.01, force=entity.force,
    }
    matching_ghost = #ghosts == 1 and ghosts[1].unit_number == source.unit
      and ghosts[1].ghost_name == drill
  end
  storage.builds[pad] = {
    tick=event.tick,
    real_robot=event.robot ~= nil and event.robot.valid,
    built_unit=entity.unit_number,
    event_tag=token or false,
    source_unit=source and source.unit or false,
    original_ghost_valid=original_valid,
    native_unit_match=native_unit_match,
    unique_original_ghost_at_event=matching_ghost,
    source_destruction_tick_at_build=storage.native_destroyed[pad] or false,
    exact_source=matching_scope and token == source.unit and native_unit_match,
  }
end

local function report(event)
  if storage.reported or event.tick < 1200 then
    return
  end
  local builds = storage.builds
  local complete = true
  for pad in pairs(pads) do
    local build = builds[pad]
    complete = complete and build ~= nil and build.real_robot and build.built_unit ~= nil
  end
  local replay_observed = complete and builds.cancelled.event_tag == builds.cancelled.source_unit
    and builds.copied.event_tag == builds.managed.source_unit and builds.existing.event_tag == false
  local qualified = replay_observed and builds.managed.exact_source
    and not builds.cancelled.exact_source and not builds.copied.exact_source
    and not builds.existing.exact_source

  helpers.write_file("managed-drill-binding.json", helpers.table_to_json{
    base_version=script.active_mods.base,
    qualified=qualified,
    status=qualified and "exact_source_observed" or
      (not complete and "incomplete_bot_builds" or
        (not replay_observed and "expected_event_tags_missing" or "exact_source_not_established")),
    replay_already_present=storage.replay_already_present,
    replacement_ghost_unit=storage.replacement_ghost_unit,
    ghost_destruction_ticks=storage.native_destroyed,
    builds=builds,
  }, false)
  storage.reported = true
end

function probe.install(execute_build_plan)
  script.on_init(function() initialise(execute_build_plan) end)
  script.on_event(defines.events.on_robot_built_entity, bot_built)
  script.on_event(defines.events.on_object_destroyed, function(event)
    local pad = storage.by_registration[event.registration_number]
    if pad then
      storage.native_destroyed[pad] = event.tick
    end
  end)
  script.on_event(defines.events.on_tick, report)
end

return probe
