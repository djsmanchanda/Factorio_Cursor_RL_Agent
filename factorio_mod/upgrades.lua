-- Path: factorio_mod/upgrades.lua
-- Purpose: Validate and execute authorized deterministic upgrade plans.


local command_support = require("command_support")
local shared = require("sandbox_shared")
local get_or_create_sandbox_surface = shared.get_or_create_sandbox_surface
local get_or_create_planner_force = shared.get_or_create_planner_force
local find_exact_entity = shared.find_exact_entity

local function recipe_categories(recipe)
  local categories = recipe and recipe.categories or nil
  if (not categories) and recipe and recipe.prototype then
    categories = recipe.prototype.categories
  end
  local result = {}
  for key, value in pairs(categories or {}) do
    local name = type(key) == "string" and key or value
    if type(name) == "string" then result[name] = true end
  end
  return result
end

local function replacement_supports_recipe(replacement, recipe)
  if not recipe then return true end
  local supported = replacement.crafting_categories or {}
  for category, _ in pairs(recipe_categories(recipe)) do
    if supported[category] then return true end
  end
  return false
end

local function current_recipe(entity)
  local ok, recipe = pcall(function() return entity.get_recipe() end)
  if not ok then return nil end
  return recipe
end

local function tier_upgrade_result(entry, force, target)
  local replacement = prototypes.entity[entry.to_name]
  if not replacement then
    return { action = entry.action, status = "failed", reason = "replacement_unknown" }
  end
  if target.type ~= replacement.type then
    return { action = entry.action, status = "failed", reason = "entity_type_mismatch" }
  end
  local source_group = target.prototype.fast_replaceable_group
  if not source_group or source_group ~= replacement.fast_replaceable_group then
    return { action = entry.action, status = "failed", reason = "not_fast_replaceable" }
  end
  if target.to_be_deconstructed() then
    return { action = entry.action, status = "failed", reason = "deconstruction_pending" }
  end
  if target.to_be_upgraded() then
    local pending_prototype, pending_quality = target.get_upgrade_target()
    if pending_prototype and pending_prototype.name == entry.to_name
      and pending_quality and pending_quality.name == target.quality.name then
      return { action = entry.action, status = "skipped", reason = "already_ordered" }
    end
    return { action = entry.action, status = "failed", reason = "different_upgrade_pending" }
  end

  local recipe = current_recipe(target)
  if entry.recipe and (not recipe or recipe.name ~= entry.recipe) then
    return { action = entry.action, status = "failed", reason = "recipe_mismatch" }
  end
  if recipe and not replacement_supports_recipe(replacement, recipe) then
    return { action = entry.action, status = "failed", reason = "recipe_not_supported" }
  end

  local ok, ordered = pcall(function()
    return target.order_upgrade({
      target = { name = entry.to_name, quality = target.quality.name },
      force = force,
    })
  end)
  if not ok then
    return {
      action = entry.action, status = "failed", reason = "upgrade_error",
      message = tostring(ordered),
    }
  end
  if not ordered then
    return { action = entry.action, status = "failed", reason = "upgrade_rejected" }
  end
  return { action = entry.action, status = "success", reason = "upgrade_ordered" }
end

local function execute_upgrades(authorization, upgrade_plan, surface, force)
  local approved = {}
  for _, action in ipairs(authorization.approved_actions) do
    approved[action] = true
  end

  if not approved["apply_upgrades"] then
    error("Authorization does not permit apply_upgrades")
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

  for _, entry in ipairs(upgrade_plan.actions) do
    if max_count and processed >= max_count then
      break
    end

    if type(entry) ~= "table" then
      error("Upgrade action must be an object")
    end
    if entry.block and next(block_filter) ~= nil and not block_filter[entry.block] then
      goto continue
    end

    local position = entry.position
    if type(position) ~= "table" or position.x == nil or position.y == nil then
      error("Upgrade action must include position")
    end

    if entry.action == "assembler_tier_upgrade" or entry.action == "entity_tier_upgrade" then
      if not entry.from_name or not entry.to_name then
        error("Entity tier upgrade requires from_name and to_name")
      end
      local upgraded = find_exact_entity(surface, force, entry.to_name, position)
      if upgraded then
        table.insert(results, {
          action = entry.action, status = "skipped", reason = "already_upgraded",
        })
        goto continue
      end
      local target = find_exact_entity(surface, force, entry.from_name, position)
      if not target then
        table.insert(results, {
          action = entry.action, status = "failed", reason = "target_missing",
        })
        goto continue
      end
      local result = tier_upgrade_result(entry, force, target)
      table.insert(results, result)
      if result.status == "success" then processed = processed + 1 end
    elseif entry.action == "module_upgrade" then
      local module_name = entry.module_to
      local module_count = entry.module_count
      if not entry.from_name or not module_name or not module_count then
        error("Module upgrade requires from_name, module_to and module_count")
      end
      local target = find_exact_entity(surface, force, entry.from_name, position)
      if not target then
        table.insert(results, {
          action = entry.action, status = "failed", reason = "target_missing",
        })
        goto continue
      end
      -- Factorio 2.0: module requests are BlueprintInsertPlan entries targeting
      -- explicit module-inventory slots, not a name→count map.
      local insert_plans = {}
      for slot = 1, module_count do
        table.insert(insert_plans, {
          id = { name = module_name },
          items = {
            in_inventory = {
              { inventory = defines.inventory.crafter_modules, stack = slot - 1, count = 1 }
            }
          }
        })
      end
      surface.create_entity({
        name = "item-request-proxy",
        position = target.position,
        force = force,
        target = target,
        modules = insert_plans
      })
      table.insert(results, { action = entry.action, status = "success" })
      processed = processed + 1
    else
      error("Unsupported upgrade action: " .. tostring(entry.action))
    end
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

commands.add_command("execute_upgrade_plan", "Execute authorized bot-driven entity upgrades.", function(command)
  local payload, err = command_support.parse_authorized_payload(
    command.parameter, "Upgrade", "upgrade_plan", "actions", "UpgradePlan must include actions"
  )
  if err then
    if wants_inline_parameter(command.parameter) then
      emit_inline_error("Upgrade error: " .. err)
      return
    end
    command_support.feedback(command, "Upgrade error: " .. err)
    return
  end

  local inline = payload.inline == true
  local surface = payload.surface and game.surfaces[payload.surface] or nil
  local force = payload.force and game.forces[payload.force] or nil
  if payload.surface and not surface then
    local msg = "Unknown upgrade surface: " .. tostring(payload.surface)
    if inline then emit_inline_error(msg); return end
    error(msg)
  end
  if payload.force and not force then
    local msg = "Unknown upgrade force: " .. tostring(payload.force)
    if inline then emit_inline_error(msg); return end
    error(msg)
  end
  surface = surface or get_or_create_sandbox_surface()
  force = force or get_or_create_planner_force()

  local ok, results = pcall(function()
    return execute_upgrades(
      payload.authorization, payload.upgrade_plan, surface, force
    )
  end)

  if not ok then
    local message = "Upgrade error: " .. tostring(results)
    if inline then
      emit_inline_error(message)
      return
    end
    command_support.feedback(command, message)
    return
  end

  local report = {
    tick = game.tick,
    surface = surface.name,
    force = force.name,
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
    local path = "factorio_mod/execution_reports/upgrade_report_" .. game.tick .. ".json"
    helpers.write_file(path, json, false)
    command_support.feedback(command, "Upgrade report written to script-output/" .. path)
  end
end)
