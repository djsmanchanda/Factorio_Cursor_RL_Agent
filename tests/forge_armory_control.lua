-- Path: tests/forge_armory_control.lua | Purpose: Verify real Aquilo manufacturing and launches with finite industrial imports and supplied research.
local A, M = require("aquilo"), require("armory")
local E, S = require("engine"), require("space")
local run = require("colony_test")

run(function(st, col, t)
  if t % 60 ~= 0 then return end
  local f = E.force()
  local stats = f.get_item_production_statistics(game.surfaces.aquilo)
  if not st.cargo and stats.get_input_count(A.PACK) > 0 and col.silo and col.silo.valid then
    f.technologies[M.CHIP].researched = true
    f.technologies.railgun.researched = true
    -- Shared inputs can be in transit or sitting in another plant's input
    -- slots. Bound these buffers too. Tungsten fixes the exact craft limits.
    st.cargo = {[M.EMP] = 1, ["tungsten-carbide"] = 267, ["tungsten-plate"] = 120,
      ["carbon-fiber"] = 360, superconductor = 525}
  end
  if st.cargo and t % 600 == 0 then
    for n, q in pairs(st.cargo) do
      if q > 0 then st.cargo[n] = q - col.pad.insert{name = n, count = q} end
    end
  end
  if not st.p and col.armory.ready then
    local p = f.create_space_platform{name = "Pickup", planet = "aquilo", starter_pack = "space-platform-starter-pack"}
    p.apply_starter_pack()
    p.hub.request_missing_construction_materials = false
    S.request(p, {[M.GUN] = M.COUNT}, {})
    st.p = p
  end
  local aboard = st.p and st.p.hub.get_inventory(defines.inventory.hub_main).get_item_count(M.GUN) or 0
  local done = aboard >= M.COUNT
  if done or t % 3600 == 0 then
    E.log{event = "pickup", aboard = aboard, packs = stats.get_input_count(A.PACK), processors = stats.get_input_count(M.CHIP),
      guns = stats.get_input_count(M.GUN), plants = stats.get_input_count("cryogenic-plant"), sent = st.sent,
      pending = st.cargo, queue = #col.queue, active = #col.active, step = col.armory.step}
  end
  if done or t + 60 > st.cfg.max_ticks then script.finish_test(done) end
end)
