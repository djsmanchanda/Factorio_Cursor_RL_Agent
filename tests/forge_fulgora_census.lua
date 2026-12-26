-- Path: tests/forge_fulgora_census.lua | Purpose: Every 100,000 ticks, what Fulgora's machines and drills were doing. Reads only.
-- Copy it into the colony fixture (tests/test_forge_fulgora.py shows how) as census.lua and add require("census") to its control.lua.
local E = require("engine")
local H, names, list, n = {}, {}, nil, 0
for k, v in pairs(defines.entity_status) do names[v] = k end
script.on_nth_tick(601, function(e)
  local s = game.surfaces.fulgora; if not s then return end
  if not list or n % 20 == 0 then list = s.find_entities_filtered{type = {"assembling-machine", "furnace", "mining-drill"}, force = "player"} end
  n = n + 1
  for _, m in ipairs(list) do if m.valid then
    local r = m.type == "assembling-machine" and m.get_recipe()
    local k = m.name .. (r and (" " .. r.name) or "")
    if m.name == "recycler" then   -- the scrap row, the recovery row and each drain by itself
      local col = storage.F and storage.F.col
      for i = 1, col and col.sinks or 0 do local b = col.role["hamper" .. i]; if b and b.valid and (b.position.x - m.position.x)^2 + (b.position.y - m.position.y)^2 < 8 then k = "drain" .. i end end
      if k == "recycler" then k = m.get_recipe() and k .. " " .. m.get_recipe().name or k end
    end
    H[k] = H[k] or {}; local q = names[m.status] or "?"; H[k][q] = (H[k][q] or 0) + 1
  end end
  local col = storage.F and storage.F.col
  for i = 1, col and col.sinks or 0 do local a = col.role["in" .. i]; if a and a.valid then
    local k = "arm" .. i; H[k] = H[k] or {}; local q = names[a.status] or "?"; H[k][q] = (H[k][q] or 0) + 1
  end end
  if n % 166 == 0 then
    local st = game.forces.player.get_item_production_statistics(s)
    E.log{event = "census", h = H, made = st.input_counts, used = st.output_counts}
    H = {}
  end
end)
