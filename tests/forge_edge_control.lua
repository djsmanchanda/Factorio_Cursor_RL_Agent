-- Path: tests/forge_edge_control.lua | Purpose: A finished edge ship over Aquilo starts its reactor, takes on its stores and flies to the solar system edge.
-- Known are only the technologies the way there takes, with the weapon upgrades that Forge studies anyway. `inf` counts what a flight uses instead of what it needs.
local M = require("edge")
local S = require("space")
local E = require("engine")
local Ship = require("ship")
local HUB = defines.inventory.hub_main
local function known(f, extra)
  local seen = {}
  local function learn(n)
    if seen[n] or not f.technologies[n] then return end
    seen[n] = true
    for q in pairs(f.technologies[n].prerequisites) do learn(q) end
    f.technologies[n].researched = true
  end
  for _, t in pairs(f.technologies) do t.researched = false end
  learn(M.TECH)
  for _, n in ipairs(extra) do learn(n) end
end
local function start(cfg)
  local f = E.force()
  known(f, cfg.known or {"physical-projectile-damage-7", "weapon-shooting-speed-3", "repair-pack"})
  local p = f.create_space_platform{name = "Edge", planet = "aquilo", starter_pack = "space-platform-starter-pack"}
  p.apply_starter_pack()
  local ents, tiles = M.plan()
  storage.F = {cfg = cfg, p = p, t0 = game.tick, ents = ents, tiles = tiles, died = {}, used = {}, hits = 0}
  p.hub.request_missing_construction_materials = false
  S.lay(p, ents, tiles)
  local inv = p.hub.get_inventory(HUB)
  for n, q in pairs(S.missing(p)) do local k = inv.insert{name = n, count = q}; assert(k == q, n .. " " .. k .. " of " .. q) end
end
local function stock(st)
  local out = {}
  for _, c in pairs(st.p.hub.get_inventory(HUB).get_contents()) do out[c.name] = c.count end
  return out
end
local function killed(st)
  local out = {}
  for n, q in pairs(E.force().get_kill_count_statistics(st.p.surface).input_counts) do if n:find("asteroid") then out[n] = q end end
  return out
end
local function state(st, event)
  local p, shots, charge, left = st.p, {}, 0, 0
  for _, e in ipairs(st.ents) do local x = e.e
    if x and x.valid then
      left = left + 1
      if e.n:find("turret") then shots[e.n] = shots[e.n] or {}; table.insert(shots[e.n], x.get_inventory(defines.inventory.turret_ammo).get_item_count()) end
      if e.n == "accumulator" then charge = charge + x.energy / 1e6 end
    end
  end
  local r = st.roles or {}
  E.log{event = event, t = game.tick - st.t0, at = p.space_location and p.space_location.name, way = p.distance, speed = p.speed * 60, weight = p.weight, hub = stock(st), guns = shots,
    charge = charge, peak = st.peak, water = r.water and r.water.get_fluid_count("water"), steam = r.turbine0 and r.turbine0.get_fluid_count("steam"), reach = Ship.reach(p), stands = left, of = #st.ents,
    killed = killed(st), died = st.died, used = st.used, wait = st.wait, hits = st.hits, holes = #p.damaged_tiles, won = game.finished}
  st.peak = 0
end
script.on_event(defines.events.on_entity_died, function(e)
  local st = storage.F
  if st and e.entity.surface == st.p.surface and e.entity.force == E.force() then st.died[e.entity.name] = (st.died[e.entity.name] or 0) + 1
    E.log{event = "died", name = e.entity.name, at = e.entity.position, cause = e.cause and e.cause.name} end
end)
script.on_event(defines.events.on_entity_damaged, function(e)
  local st = storage.F
  if st and e.entity.force == E.force() and e.entity.surface == st.p.surface then
    st.hits = st.hits + 1
    if st.hits <= 40 then E.log{event = "hit", name = e.entity.name, at = e.entity.position, by = e.cause and e.cause.name, n = e.final_damage_amount} end
  end
end)
script.on_event(defines.events.on_tick, function()
  if not storage.F then start(helpers.json_to_table(script.test_arg)); return end
  local st = storage.F
  local t, p, cfg = game.tick - st.t0, st.p, st.cfg
  if not p.valid then E.log{event = "lost", died = st.died}; script.finish_test(false); return end
  if t % 10 == 0 and st.roles then local w = 0; for i = 0, 1 do local x = st.roles["turbine" .. i]; if x then w = w + x.energy_generated_last_tick * 60 / 1e6 end end; st.peak = math.max(st.peak or 0, w) end
  if t % 60 ~= 0 then return end
  local open, r = M.tend(p, st.ents)
  st.roles = r
  local inv = p.hub.get_inventory(HUB)
  if cfg.inf and st.loaded then for n, q in pairs(M.stores) do
    local k = q - inv.get_item_count(n)
    if k > 0 then k = inv.insert{name = n, count = k}; st.used[n] = (st.used[n] or 0) + k end
  end end
  if not st.loaded then
    if open == 0 then
      for n, q in pairs(cfg.stores or M.stores) do local k = inv.insert{name = n, count = q}; if k ~= q then E.log{event = "full", name = n, took = k, of = q} end end
      st.loaded = t; state(st, "built")
    end
  elseif not st.gone then
    local ok, why = M.ready(p, st.ents, r)
    st.wait = why
    if ok then
      st.gone, st.used = t, {}; state(st, "departure")
      p.schedule = {current = 1, records = {{station = M.PLACE, wait_conditions = {{type = "time", ticks = 4000000}}}}}
      p.paused = false
    end
  else
    S.lay(p, st.ents, st.tiles)
    if p.space_location and p.space_location.name == M.PLACE then
      state(st, "edge")
      script.finish_test(true)
      return
    end
  end
  if t % 3000 == 0 then state(st, "way") end
  if t + 60 > cfg.max_ticks then state(st, "late"); script.finish_test(false) end
end)
