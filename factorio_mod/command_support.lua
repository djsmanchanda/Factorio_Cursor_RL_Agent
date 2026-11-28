-- Path: factorio_mod/command_support.lua
-- Purpose: Parse and report common construction command envelopes.

local function feedback(command, message)
  if command.player_index then
    local player = game.get_player(command.player_index)
    if player then
      player.print(message)
    end
  else
    game.print(message)
  end
end

local function parse_json_payload(json_text, label)
  if not json_text or json_text == "" then
    return nil, "Missing " .. label .. " JSON"
  end
  local ok, payload = pcall(function()
    return helpers.json_to_table(json_text)
  end)
  if not ok or type(payload) ~= "table" then
    return nil, "Invalid " .. label .. " JSON"
  end
  return payload
end

local function parse_authorized_payload(json_text, label, plan_key, entries_key, entries_error)
  local payload, err = parse_json_payload(json_text, string.lower(label) .. " payload")
  if err then
    return nil, err
  end
  local authorization = payload.authorization
  if type(authorization) ~= "table" then
    return nil, label .. " payload must include authorization"
  end
  local plan = payload[plan_key]
  if type(plan) ~= "table" then
    return nil, label .. " payload must include " .. plan_key
  end
  if type(authorization.approved_actions) ~= "table" then
    return nil, "Authorization must include approved_actions"
  end
  if type(plan[entries_key]) ~= "table" then
    return nil, entries_error
  end
  return payload
end

return {
  feedback = feedback,
  parse_json_payload = parse_json_payload,
  parse_authorized_payload = parse_authorized_payload
}
