-- Path: factorio_mod/deconstruction.lua
-- Purpose: Validate and execute authorized deterministic deconstruction plans.


local command_support = require("command_support")
local transfer = require("roboport_transfer")
local namespace = require("namespace")
local shared = require("sandbox_shared")
local get_or_create_sandbox_surface = shared.get_or_create_sandbox_surface
local get_or_create_planner_force = shared.get_or_create_planner_force
local find_exact_entity = shared.find_exact_entity

local function execute_deconstruction(authorization, plan, surface, force)
  local approved = {}
  for _, action in ipairs(authorization.approved_actions) do
    approved[action] = true
  end

  if not approved["apply_deconstruction"] then
    error("Authorization does not permit apply_deconstruction")
  end

  local scope_limits = authorization.scope_limits or {}
  local max_count = scope_limits.max_count
  local block_filter = {}
  if type(scope_limits.block_filter) == "table" then
    for _, block in ipairs(scope_limits.block_filter) do
      block_filter[block] = true
    end
  end

  local results = {}
  local processed = 0
  local function compare_entities_for_deconstruction(a, b)
    if a.name ~= b.name then
      return a.name < b.name
    end
    if a.type ~= b.type then
      return a.type < b.type
    end
    if a.position.x ~= b.position.x then
      return a.position.x < b.position.x
    end
    if a.position.y ~= b.position.y then
      return a.position.y < b.position.y
    end
    local a_force = (a.force and a.force.name) or ""
    local b_force = (b.force and b.force.name) or ""
    if a_force ~= b_force then
      return a_force < b_force
    end
    local a_unit = a.unit_number or -1
    local b_unit = b.unit_number or -1
    return a_unit < b_unit
  end

  local function select_target(entry, position)
    if entry.name ~= nil then
      return find_exact_entity(surface, force, entry.name, position)
    end

    local candidates = surface.find_entities_filtered({ position = position, force = force })
    if #candidates == 0 then
      return nil
    end

    local exact = {}
    for _, candidate in ipairs(candidates) do
      if candidate.position.x == position.x and candidate.position.y == position.y then
        table.insert(exact, candidate)
      end
    end

    if #exact > 0 then
      table.sort(exact, compare_entities_for_deconstruction)
      return exact[1]
    end

    table.sort(candidates, compare_entities_for_deconstruction)
    return candidates[1]
  end

  for _, entry in ipairs(plan.actions) do
    if max_count and processed >= max_count then
      break
    end

    if type(entry) ~= "table" then
      error("Deconstruction action must be an object")
    end

    if entry.block and next(block_filter) ~= nil and not block_filter[entry.block] then
      goto continue
    end

    local position = entry.position
    if type(position) ~= "table" or position.x == nil or position.y == nil then
      error("Deconstruction action must include position")
    end

    local target = select_target(entry, position)
    if not target then
      table.insert(results, { action = entry.action, status = "failed", reason = "entity_not_found" })
      goto continue
    end

    if entry.transfer ~= nil then
      local guard = entry.transfer
      local reason = "invalid_transfer"
      if namespace.is_active() and entry.name == "roboport" and entry.action == "deconstruct_entity"
          and type(guard) == "table" and type(guard.position) == "table" then
        local receiver = find_exact_entity(surface, force, "roboport", guard.position)
        reason = transfer.prepare(target, receiver, guard)
      end
      if reason ~= "ready" or not target.order_deconstruction(force) then
        table.insert(results, {action=entry.action, status="failed",
                               reason=reason == "ready" and "order_rejected" or reason})
        processed = processed + 1
        goto continue
      end
    else
      target.order_deconstruction(force)
    end
    table.insert(results, { action = entry.action, status = "success" })
    processed = processed + 1
    ::continue::
  end

  return results
end

local function wants_inline_parameter(raw)
  if type(raw) ~= "string" or raw == "" then return false end
  local ok, decoded = pcall(helpers.json_to_table, raw)
  return ok and type(decoded) == "table" and decoded.inline == true
end

local function emit_inline_error(message)
  rcon.print("__RCON_JSON__:" .. helpers.table_to_json({
    tick = game.tick, ok = false, error = message,
  }))
end

commands.add_command("execute_deconstruction_plan", "Execute authorized deterministic deconstruction via construction bots.", function(command)
  local payload, err = command_support.parse_authorized_payload(
    command.parameter, "Deconstruction", "deconstruction_plan", "actions", "DeconstructionPlan must include actions"
  )
  if err then
    if wants_inline_parameter(command.parameter) then
      emit_inline_error("Deconstruction error: " .. err)
      return
    end
    command_support.feedback(command, "Deconstruction error: " .. err)
    return
  end

  local inline = payload.inline == true
  local surface = payload.surface and game.surfaces[payload.surface] or nil
  local force = payload.force and game.forces[payload.force] or nil
  if payload.surface and not surface then
    local msg = "Unknown deconstruction surface: " .. tostring(payload.surface)
    if inline then emit_inline_error(msg); return end
    error(msg)
  end
  if payload.force and not force then
    local msg = "Unknown deconstruction force: " .. tostring(payload.force)
    if inline then emit_inline_error(msg); return end
    error(msg)
  end
  surface = surface or get_or_create_sandbox_surface()
  force = force or get_or_create_planner_force()
  local ok, results = pcall(function()
    return execute_deconstruction(
      payload.authorization, payload.deconstruction_plan, surface, force
    )
  end)
  if not ok then
    if inline then
      emit_inline_error("Deconstruction error: " .. tostring(results))
      return
    end
    error(results)
  end

  local report = {
    tick = game.tick,
    surface = surface.name,
    actions = results
  }

  local json = helpers.table_to_json(report)
  if #results == 0 then
    json = json:gsub('"actions":{}', '"actions":[]')
  end
  if inline then
    rcon.print("__RCON_JSON__:" .. json)
  end
  if not inline or payload.write_file == true then
    local path = "factorio_mod/execution_reports/deconstruction_report_" .. game.tick .. ".json"
    helpers.write_file(path, json, false)
    command_support.feedback(command, "Deconstruction report written to script-output/" .. path)
  end
end)
