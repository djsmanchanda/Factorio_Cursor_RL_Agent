-- Path: tests/forge_edge_control.lua | Purpose: A finished edge ship over Aquilo starts its reactor, takes on its stores and flies to the solar system edge.
-- With `journey` the ship that went to Aquilo waits over Nauvis instead, and edge.lua itself does the rest: the ground only sends what the hub asks for.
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
local Polar = require("polar")
local function start(cfg)
  local f = E.force()
  known(f, cfg.known or {"physical-projectile-damage-7", "weapon-shooting-speed-3", "repair-pack"})
  local p = f.create_space_platform{name = "Edge", planet = cfg.journey and "nauvis" or "aquilo", starter_pack = "space-platform-starter-pack"}
  p.apply_starter_pack()
  local ents, tiles = (cfg.journey and Polar.plan or M.plan)(true)
  storage.F = {cfg = cfg, p = p, t0 = game.tick, ents = ents, tiles = tiles, died = {}, used = {}, hits = 0}
  p.hub.request_missing_construction_materials = false
  S.lay(p, ents, tiles)
  local inv = p.hub.get_inventory(HUB)
  for n, q in pairs(S.missing(p)) do local k = inv.insert{name = n, count = q}; assert(k == q, n .. " " .. k .. " of " .. q) end
end
-- What an expedition lends the journey. Three thousand ticks after an order its goods are aboard, as the rockets of a silo would bring them.
local X = {}
function X.where(st) return st.ship.p.space_location and st.ship.p.space_location.name end
function X.holds(st, n) return st.ship.p.hub.get_inventory(HUB).get_item_count(n) end
function X.fly(st, to)
  st.ship.to = to
  st.ship.p.schedule = {current = 1, records = {{station = to, wait_conditions = {{type = "time", ticks = 4e9}}}}}
  st.ship.p.paused = false
  E.log{event = "ship", step = "leaves", to = to}
end
function X.orders(st, s, list, from)
  storage.memo = storage.memo or {}
  S.request(s.p, list, storage.memo)
  storage.due = next(list) and {t = game.tick + 3000, from = from} or nil
end
local function ground(st)
  local due = storage.due
  if not due or game.tick < due.t or X.where(st) ~= due.from then return end
  storage.due = nil
  local inv = st.p.hub.get_inventory(HUB)
  for _, f in pairs(st.p.hub.get_requester_point().get_section(storage.memo.section).filters) do if f.value then
    assert(due.from == "aquilo" or f.value.name ~= M.GUN, "nobody makes railguns there")
    local k = f.min - inv.get_item_count(f.value.name)
    if k > 0 then
      local got = inv.insert{name = f.value.name, count = k}
      storage.sent = storage.sent or {}
      storage.sent[f.value.name] = (storage.sent[f.value.name] or 0) + got
      if got < k then E.log{event = "full", name = f.value.name, took = got, of = k} end
    end
  end end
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
  if cfg.journey then
    if not st.loaded then
      local open, r = Polar.tend(p, st.ents)
      if open == 0 then
        local inv = p.hub.get_inventory(HUB)
        for n, q in pairs{["uranium-fuel-cell"] = 12, ice = 100, carbon = 100, ["iron-ore"] = 200, [Ship.AMMO] = 1000, rocket = 200} do inv.insert{name = n, count = q} end
        st.loaded = t
        st.trips, st.ship = {{world = "aquilo", step = "run"}}, {p = p, ents = st.ents, tiles = st.tiles, polar = true}
        cfg.edge = true
        state(st, "built")
      end
      return
    end
    M.tick(st, X)
    ground(st)
    st.ents = st.ship.ents
    st.roles = select(2, (st.ship.edge and M or Polar).tend(p, st.ents))
    st.wait = st.edge and st.edge.why
    if t % 3000 == 0 then state(st, "way") end
    if st.miles then E.log{event = "sent", items = storage.sent}; state(st, "edge"); script.finish_test(true); return end
    if t + 60 > cfg.max_ticks then state(st, "late"); script.finish_test(false) end
    return
  end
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
      local w = {}
      for _, n in ipairs{"steel-plate", "copper-cable", "explosives", "iron-plate", "copper-plate", "superconductor", "processing-unit", "tungsten-plate", "tungsten-carbide", "carbon-fiber", "accumulator", M.SHELL, M.GUN, "rocket"} do w[n] = prototypes.item[n].weight / 1000 end
      E.log{event = "weights", kg = w, slots = #inv}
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
