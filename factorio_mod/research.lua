-- Path: factorio_mod/research.lua
-- Purpose: Set and report force-specific research state without creating real-base forces.

local shared = require("sandbox_shared")
local science_telemetry = require("science_telemetry")
local get_or_create_planner_force = shared.get_or_create_planner_force

local function parse_force(payload)
  if payload.force ~= nil and (type(payload.force) ~= "string" or payload.force == "") then
    return nil, "Research force must be a non-empty string"
  end
  return payload.force, nil
end

local function parse_research_payload(json_text)
  if not json_text or json_text == "" then
    return nil, "Missing research payload JSON"
  end

  local ok, payload = pcall(function()
    return helpers.json_to_table(json_text)
  end)
  if not ok or type(payload) ~= "table" then
    return nil, "Invalid research payload JSON"
  end
  if type(payload.technology) ~= "string" or payload.technology == "" then
    return nil, "Research payload must include technology"
  end
  local _, force_err = parse_force(payload)
  if force_err then
    return nil, force_err
  end
  return payload, nil
end

local function parse_status_payload(json_text)
  if not json_text or json_text == "" then
    return {}, nil
  end

  local ok, payload = pcall(function()
    return helpers.json_to_table(json_text)
  end)
  if not ok or type(payload) ~= "table" then
    return nil, "Invalid research-status payload JSON"
  end
  local _, force_err = parse_force(payload)
  if force_err then
    return nil, force_err
  end
  if payload.technology ~= nil and (type(payload.technology) ~= "string" or payload.technology == "") then
    return nil, "Research technology must be a non-empty string"
  end
  if payload.request_id ~= nil and (
    type(payload.request_id) ~= "string" or payload.request_id == ""
    or #payload.request_id > 64 or not payload.request_id:match("^[%w_-]+$")
  ) then
    return nil, "Research request_id must contain 1-64 filename-safe characters"
  end
  return payload, nil
end

local function emit_report(path, json, payload)
  local inline = type(payload) == "table" and payload.inline == true
  if inline then
    rcon.print("__RCON_JSON__:" .. json)
  end
  if not inline or (type(payload) == "table" and payload.write_file == true) then
    helpers.write_file(path, json, false)
  end
end

local function split_level_name(name)
  local stem, level_text = name:match("^(.*)%-(%d+)$")
  if not stem then
    return nil, nil
  end
  return stem, tonumber(level_text)
end

local function same_level_stem(name, stem)
  if name == stem then
    return true
  end
  return name:match("^(.*)%-%d+$") == stem
end

local function stem_candidates(force, stem)
  -- Cache per-force ranged technology names by stem on Factorio userdata
  -- tables so repeatable lookups avoid scanning ~250 technologies per call.
  if type(force.technologies) == "userdata" then
    local state = shared.ensure_storage()
    state.research_stem_cache = state.research_stem_cache or {}
    local ok_len, tech_count = pcall(function() return #force.technologies end)
    local count_key = ok_len and tech_count or nil
    local cached = state.research_stem_cache[force.name]
    if not cached or cached.count ~= count_key then
      local stems = {}
      for name, technology in pairs(force.technologies) do
        local prototype = technology.prototype
        if prototype and prototype.max_level > prototype.level then
          local tech_stem = split_level_name(name) or name
          local bucket = stems[tech_stem]
          if not bucket then
            bucket = {}
            stems[tech_stem] = bucket
          end
          table.insert(bucket, name)
        end
      end
      cached = { count = count_key, stems = stems }
      state.research_stem_cache[force.name] = cached
    end
    local names = cached.stems[stem]
    if not names then
      return {}
    end
    local entries = {}
    for _, name in ipairs(names) do
      local technology = force.technologies[name]
      if technology then
        table.insert(entries, technology)
      end
    end
    return entries
  end

  local entries = {}
  for name, technology in pairs(force.technologies) do
    local prototype = technology.prototype
    if same_level_stem(name, stem) and prototype.max_level > prototype.level then
      table.insert(entries, technology)
    end
  end
  return entries
end

local function resolve_research(force, requested_name)
  local exact = force.technologies[requested_name]
  local stem, requested_level = split_level_name(requested_name)

  -- Repeatable LuaTechnology.level advances while its ranged prototype keeps
  -- the original table key (for example mining-productivity-3).
  if exact then
    local prototype = exact.prototype
    local is_ranged = prototype.max_level > prototype.level
    return exact, exact.name, (is_ranged and requested_level or nil)
  end
  if not stem then
    error("Unknown technology: " .. tostring(requested_name))
  end

  local matches = {}
  for _, technology in ipairs(stem_candidates(force, stem)) do
    local prototype = technology.prototype
    if prototype.max_level > prototype.level
      and prototype.level <= requested_level
      and requested_level <= prototype.max_level then
      table.insert(matches, technology)
    end
  end
  if #matches == 0 then
    error("Unknown technology: " .. tostring(requested_name))
  end
  if #matches > 1 then
    error("Ambiguous ranged technology: " .. tostring(requested_name))
  end
  return matches[1], matches[1].name, requested_level
end

local function target_state(technology, requested_level)
  if requested_level == nil then
    return technology.researched, technology.researched and "completed" or "available"
  end
  if requested_level < technology.level then
    return true, "completed"
  end
  if requested_level > technology.level then
    -- A repeatable technology's immediate next level is the open target. A
    -- later level is genuinely future until every preceding level is done.
    if requested_level == technology.level + 1
      and technology.prototype.max_level > technology.prototype.level then
      return false, "available"
    end
    return false, "future"
  end
  if technology.researched then
    return true, "completed"
  end
  return false, "current"
end

local function research_targets()
  local state = shared.ensure_storage()
  state.research_targets = state.research_targets or {}
  return state.research_targets
end

local function queued_or_current(force, canonical_name)
  if force.current_research and force.current_research.name == canonical_name then
    return true
  end
  for _, technology in ipairs(force.research_queue) do
    if technology.name == canonical_name then
      return true
    end
  end
  return false
end

local function set_research(requested_name, force_name)
  -- A supplied name resolves an existing force only. The legacy nil argument
  -- retains planner-force creation for older sandbox callers.
  local force = get_or_create_planner_force(force_name)
  local technology, canonical_name, requested_level = resolve_research(force, requested_name)
  local completed, state = target_state(technology, requested_level)
  if completed then
    error("Technology target already researched: " .. requested_name)
  end
  if state == "future" then
    error("Technology target is future: " .. requested_name .. " (current level " .. technology.level .. ")")
  end
  if queued_or_current(force, canonical_name) then
    research_targets()[force.name] = requested_name
    return canonical_name, true
  end

  -- Factorio 2.0 appends with add_research, so explicit requests replace the queue.
  force.research_queue = {}
  local added = force.add_research(canonical_name)
  if added ~= true then
    error("Failed to add research target: " .. requested_name)
  end
  if not queued_or_current(force, canonical_name) then
    error("Research target was not queued after add_research: " .. requested_name)
  end
  research_targets()[force.name] = requested_name
  return canonical_name, false
end

commands.add_command("set_research", "Set a research target. Parameter: JSON {technology,force?}.", function(command)
  local payload, parse_err = parse_research_payload(command.parameter)
  local report = {
    tick = game.tick,
    technology = payload and payload.technology or nil,
    force = payload and payload.force or "planner"
  }

  if parse_err then
    report.ok = false
    report.error = parse_err
  else
    local ok, canonical_name, idempotent = pcall(function()
      return set_research(payload.technology, payload.force)
    end)
    report.ok = ok
    if ok then
      report.canonical_name = canonical_name
      report.idempotent = idempotent
    else
      report.error = tostring(canonical_name)
    end
  end

  local json = helpers.table_to_json(report)
  emit_report("factorio_mod/research_reports/research_" .. game.tick .. ".json", json, payload)
end)

local function science_packs_for(technology)
  local science_packs = {}
  for _, ingredient in pairs(technology.research_unit_ingredients) do
    science_packs[ingredient.name] = ingredient.amount
  end
  return science_packs
end

local function science_pack_totals_for(technology, research_unit_count)
  local totals = {}
  if type(research_unit_count) ~= "number" then
    return totals
  end
  for _, ingredient in pairs(technology.research_unit_ingredients) do
    totals[ingredient.name] = ingredient.amount * research_unit_count
  end
  return totals
end

local function build_research_status(force_name, technology_name, request_id)
  local force = get_or_create_planner_force(force_name)
  local current = force.current_research
  local queue = {}
  for _, tech in ipairs(force.research_queue) do
    table.insert(queue, tech.name)
  end

  local technology = nil
  if technology_name then
    local requested, canonical_name, requested_level = resolve_research(force, technology_name)
    local completed, state = target_state(requested, requested_level)
    local research_unit_count = requested.research_unit_count
    technology = {
      name = requested.name,
      researched = requested.researched,
      enabled = requested.enabled,
      science_packs = science_packs_for(requested),
      requested_name = technology_name,
      canonical_name = canonical_name,
      requested_level = requested_level,
      current_level = requested.level,
      prototype_level = requested.prototype.level,
      max_level = requested.prototype.max_level,
      target_completed = completed,
      state = state,
      research_unit_count = research_unit_count,
      science_pack_totals = science_pack_totals_for(requested, research_unit_count)
    }
  end

  return {
    tick = game.tick,
    force = force.name,
    current_research = current and current.name or nil,
    research_progress = force.research_progress or 0,
    research_queue = queue,
    current_target = research_targets()[force.name],
    science_packs = current and science_packs_for(current) or {},
    technology = technology,
    request_id = request_id
  }
end

local function split_requested_name(name)
  local stem, level = split_level_name(name)
  if not stem or not level then
    return nil, nil
  end
  return stem, level
end

local function build_research_options(force_name, canonical_filter)
  local force = get_or_create_planner_force(force_name)
  local options = {}
  local seen = {}

  local function add_option(technology, requested_name, state)
    if canonical_filter and technology.name ~= canonical_filter then
      return
    end
    if seen[requested_name] then
      return
    end
    seen[requested_name] = true
    table.insert(options, {
      technology = requested_name,
      canonical_name = technology.name,
      state = state,
      current_level = technology.level,
      max_level = technology.prototype.max_level,
      science_packs = science_packs_for(technology),
    })
  end

  local tech_source = force.technologies
  if canonical_filter then
    local only = force.technologies[canonical_filter]
    tech_source = only and { [canonical_filter] = only } or {}
  end
  for _, technology in pairs(tech_source) do
    local prototype = technology.prototype
    if technology.enabled then
      if prototype.max_level > prototype.level and technology.level < prototype.max_level then
        local stem = split_requested_name(technology.name)
        if stem then
          if not technology.researched then
            local state = queued_or_current(force, technology.name) and "running" or "available"
            add_option(technology, stem .. "-" .. technology.level, state)
          else
            add_option(technology, stem .. "-" .. (technology.level + 1), "available")
          end
        end
      elseif not technology.researched then
        add_option(technology, technology.name, "available")
      end
    end
  end

  -- The mod remembers the explicit target so the console can expose the next
  -- repeatable level while the current level is still running.
  local remembered = research_targets()[force.name]
  if remembered then
    pcall(function()
      local technology, canonical_name, requested_level = resolve_research(force, remembered)
      if requested_level and queued_or_current(force, canonical_name) then
        local stem = split_requested_name(remembered)
        local next_level = requested_level + 1
        if stem and next_level <= technology.prototype.max_level then
          add_option(technology, stem .. "-" .. next_level, "queued-next")
        end
      end
    end)
  end

  -- A target selected before this version of the mod was deployed may not be
  -- present in storage yet. Infer its successor from the live repeatable
  -- technology entry so the console still offers the next queueable level.
  local active = force.current_research
  local active_technology = active and force.technologies[active.name]
  if active_technology and active_technology.enabled
    and active_technology.prototype.max_level > active_technology.prototype.level then
    local stem = split_requested_name(active_technology.name)
    local next_level = active_technology.level + 2
    if stem and next_level <= active_technology.prototype.max_level then
      add_option(active_technology, stem .. "-" .. next_level, "queued-next")
    end
  end

  table.sort(options, function(left, right)
    return left.technology < right.technology
  end)
  local queue = {}
  for _, technology in ipairs(force.research_queue) do
    table.insert(queue, technology.name)
  end
  return {
    tick = game.tick,
    force = force.name,
    current_research = force.current_research and force.current_research.name or nil,
    current_target = remembered,
    research_queue = queue,
    options = options,
  }
end

commands.add_command("research_status", "Export research state. Parameter: optional JSON {force?,technology?}.", function(command)
  local payload, parse_err = parse_status_payload(command.parameter)
  local status = { tick = game.tick, force = payload and payload.force or "planner" }
  if parse_err then
    status.ok = false
    status.error = parse_err
  else
    local ok, result = pcall(function()
      return build_research_status(payload.force, payload.technology, payload.request_id)
    end)
    if ok then
      status = result
      status.ok = true
    else
      status.ok = false
      status.error = tostring(result)
    end
  end

  local json = helpers.table_to_json(status)
  if status.research_queue and #status.research_queue == 0 then
    json = json:gsub('"research_queue":{}', '"research_queue":[]')
  end
  local suffix = status.request_id or tostring(game.tick)
  local path = "factorio_mod/research_reports/research_status_" .. suffix .. ".json"
  emit_report(path, json, payload)
end)

commands.add_command("research_options", "List open research targets. Parameter: optional JSON {force?}.", function(command)
  local payload, parse_err = parse_status_payload(command.parameter)
  local status = { tick = game.tick, force = payload and payload.force or "planner" }
  if parse_err then
    status.ok = false
    status.error = parse_err
  else
    local ok, result = pcall(function()
      return build_research_options(payload.force)
    end)
    if ok then
      status = result
      status.ok = true
    else
      status.ok = false
      status.error = tostring(result)
    end
  end

  local json = helpers.table_to_json(status)
  json = json:gsub('"research_queue":{}', '"research_queue":[]')
  json = json:gsub('"options":{}', '"options":[]')
  local path = "factorio_mod/research_reports/research_options_" .. game.tick .. ".json"
  emit_report(path, json, payload)
end)

local function parse_bundle_payload(json_text)
  local payload, err = parse_status_payload(json_text)
  if err then
    return nil, err
  end
  if type(payload.surface) ~= "string" or payload.surface == "" then
    return nil, "Research-bundle payload must include a non-empty surface"
  end
  if type(payload.force) ~= "string" or payload.force == "" then
    return nil, "Research-bundle payload must include a non-empty force"
  end
  if type(payload.technology) ~= "string" or payload.technology == "" then
    return nil, "Research-bundle payload must include a non-empty technology"
  end
  return payload, nil
end

local function build_research_bundle(payload)
  local research = build_research_status(payload.force, payload.technology, payload.request_id)
  research.ok = true
  local science = science_telemetry.build_status({
    surface = payload.surface,
    force = payload.force,
  })
  local canonical = research.technology and research.technology.canonical_name or nil
  local canonical_filter = (payload.filter_canonical ~= false) and canonical or nil
  local options = build_research_options(payload.force, canonical_filter)
  options.ok = true
  local force = get_or_create_planner_force(payload.force)
  local tech_proto = canonical and force.technologies[canonical] or nil
  local lab_proto = prototypes and prototypes.entity and prototypes.entity.lab or nil
  local lab_speed = lab_proto and lab_proto.get_researching_speed
    and lab_proto.get_researching_speed("normal") or nil
  local capacity = {
    tick = game.tick,
    force = force.name,
    canonical = canonical,
    unit_energy = tech_proto and tech_proto.research_unit_energy or nil,
    lab_speed = lab_speed,
    speed_bonus = force.laboratory_speed_modifier,
  }
  return {
    ok = true,
    tick = game.tick,
    research = research,
    science = science,
    options = options,
    capacity = capacity,
  }
end

commands.add_command("research_bundle", "Export research, science, options, and capacity in one call. Parameter: JSON {surface,force,technology}.", function(command)
  local payload, parse_err = parse_bundle_payload(command.parameter)
  local bundle = { tick = game.tick, ok = false }
  if parse_err then
    bundle.error = parse_err
  else
    local ok, result = pcall(function()
      return build_research_bundle(payload)
    end)
    if ok then
      bundle = result
    else
      bundle.error = tostring(result)
    end
  end

  local json = helpers.table_to_json(bundle)
  if bundle.ok then
    json = json:gsub('"research_queue":{}', '"research_queue":[]')
    json = json:gsub('"options":{}', '"options":[]')
    json = json:gsub('"queue":{}', '"queue":[]')
    json = json:gsub('"entries":{}', '"entries":[]')
    if science_telemetry.NULL_CURRENT_SENTINEL then
      json = json:gsub('"' .. science_telemetry.NULL_CURRENT_SENTINEL .. '"', "null")
    end
  end
  local suffix = (payload and payload.request_id) or tostring(game.tick)
  local path = "factorio_mod/research_reports/research_bundle_" .. suffix .. ".json"
  emit_report(path, json, payload)
end)
