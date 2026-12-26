-- Path: factorio_mod/roboport_transfer.lua | Purpose: Move docked robots through native requests before an authorized port removal.
local transfer = {}

local function clear()
  local pending = storage.port_transfer
  if not pending then return true end
  local section = pending.section
  if section.valid and pending.receiver.valid then
    -- Do not touch another section if a player has changed this one.
    if section.group ~= "" or section.filters_count ~= #pending.requests then return false end
    for i, request in ipairs(pending.requests) do
      local slot = section.get_slot(i)
      if not slot or not slot.value or slot.value.name ~= request.name or slot.min ~= request.count then
        return false
      end
    end
    if not pending.receiver.get_logistic_sections().remove_section(section.index) then return false end
  end
  storage.port_transfer = nil
  return true
end

function transfer.expire(tick)
  local pending = storage.port_transfer
  if pending and (tick >= pending.until_tick or not pending.source.valid or not pending.receiver.valid) then
    if not clear() then storage.port_transfer = nil end
  end
end

-- This function never schedules removal. The caller must explicitly retry
-- with a fresh storage proof and both unit numbers after robots depart.
function transfer.prepare(source, receiver, guard)
  if not source or not receiver or not source.valid or not receiver.valid
    or source.name ~= "roboport" or receiver.name ~= "roboport" or source == receiver
    or source.unit_number ~= guard.source_unit or receiver.unit_number ~= guard.receiver_unit
    or source.force ~= receiver.force or source.surface ~= receiver.surface
    or source.to_be_deconstructed() or receiver.to_be_deconstructed() then return "identity" end
  local network = source.logistic_network
  local cell = receiver.logistic_cell
  if not network or receiver.logistic_network ~= network or not cell or not cell.transmitting
    or receiver.energy <= 0 or not source.logistic_cell then return "network" end
  for _, other in pairs(source.logistic_cell.neighbours) do
    if other ~= cell and not cell.is_neighbour_with(other) then return "links" end
  end
  local pending = storage.port_transfer
  if pending and (pending.source ~= source or pending.receiver ~= receiver) then return "busy" end
  local robots = source.get_inventory(defines.inventory.roboport_robot)
  if robots.is_empty() then
    if clear() then return "ready" end
    return "section_changed"
  end
  if pending then return "draining" end
  local requests = {}
  for _, kind in ipairs({"construction", "logistic"}) do
    local item = kind .. "-robot"
    if robots.get_item_count(item) > 0 then
      local count = network["all_" .. kind .. "_robots"]
      if count < 1 or count > prototypes.item[item].stack_size then return "fleet_size" end
      requests[#requests+1] = {name=item, count=count}
    end
  end
  if #requests == 0 then return "unknown_inventory" end
  local sections = receiver.get_logistic_sections()
  if not sections then return "unsupported" end
  for _, existing in pairs(sections.sections) do
    if existing.filters_count > 0 or existing.group ~= "" then return "configured" end
  end
  local section = sections.add_section()
  if not section then return "unsupported" end
  local ok = pcall(function()
    for i, request in ipairs(requests) do
      section.set_slot(i, {value=request.name, min=request.count})
    end
  end)
  if not ok then
    sections.remove_section(section.index)
    return "unsupported"
  end
  storage.port_transfer = {source=source, receiver=receiver, section=section, requests=requests,
                           until_tick=game.tick + 600}
  return "draining"
end

return transfer
