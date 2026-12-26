-- Path: hop/control.lua | Purpose: Probe on a disposable Fulgora: do robots alone build a chain of ports over the oil, and what do they haul across it?
-- cfg: hops = {{x,y},...} (first = at the pad, scripted; the others only ghosts), robots, item, grid (true: ports get outside power after the chain stands), max_ticks
local function log(t) t.tick = game.tick; helpers.write_file("forge.jsonl", helpers.table_to_json(t) .. "\n", true) end
local CELLS = 6     -- accumulators at each hop

local function box(x, y, w, h) return {{x + 0.05, y + 0.05}, {x + w - 0.05, y + h - 0.05}} end

-- Draw one hop as ghosts: port, then pole, rod and accumulators where the ground allows; ruins in the way are marked for the robots.
local function draw(st, i, x, y)
  local s, used, made = st.s, {}, {}
  local function free(px, py, w, h)
    for a = 0, w - 1 do for b = 0, h - 1 do
      local t = s.get_tile(px + a, py + b)
      if used[(px + a) * 4096 + py + b] or not t.valid or t.collides_with("water_tile") then return false end
    end end
    for _, e in pairs(s.find_entities(box(px, py, w, h))) do
      if e.type == "cliff" or e.name == "fulgoran-ruin-attractor" then return false end
    end
    return true
  end
  local function put(n, px, py, w, h)
    for _, e in pairs(s.find_entities_filtered{area = box(px, py, w, h), force = "neutral"}) do
      if e.type ~= "resource" and e.prototype.mineable_properties.minable then e.order_deconstruction("player") end
    end
    for a = 0, w - 1 do for b = 0, h - 1 do used[(px + a) * 4096 + py + b] = true end end
    local g = s.create_entity{name = "entity-ghost", inner_name = n, position = {px + w / 2, py + h / 2}, force = "player"}
    made[n] = (made[n] or 0) + (g and 1 or 0)
    return g
  end
  if not free(x - 2, y - 2, 4, 4) then log{event = "no room", hop = i}; return end
  put("roboport", x - 2, y - 2, 4, 4)
  local best, plan
  -- a pole reaches 3 tiles past its own: it must touch the port; take the one with room for most cells
  for px = x - 6, x + 5 do for py = y - 6, y + 5 do
    if free(px, py, 1, 1) and px >= x - 5 and px <= x + 4 and py >= y - 5 and py <= y + 4 then
      local was, list = used, {}
      used = setmetatable({[px * 4096 + py] = true}, {__index = was})
      local rod
      for ax = px - 3, px + 3 do for ay = py - 3, py + 3 do if not rod and free(ax, ay, 1, 1) then rod = {ax, ay}; used[ax * 4096 + ay] = true end end end
      for ax = px - 4, px + 3 do for ay = py - 4, py + 3 do
        if #list < CELLS and free(ax, ay, 2, 2) then
          list[#list + 1] = {ax, ay}
          for a = 0, 1 do for b = 0, 1 do used[(ax + a) * 4096 + ay + b] = true end end
        end
      end end
      used = was
      if rod and (not best or #list > best) then best, plan = #list, {pole = {px, py}, rod = rod, cells = list} end
    end
  end end
  if not plan then log{event = "no pole", hop = i}; return end
  put("medium-electric-pole", plan.pole[1], plan.pole[2], 1, 1)
  put("lightning-rod", plan.rod[1], plan.rod[2], 1, 1)
  for _, c in ipairs(plan.cells) do put("accumulator", c[1], c[2], 2, 2) end
  log{event = "drawn", hop = i, at = {x, y}, made = made}
end

local function setup(cfg)
  local f, s = game.forces.player, game.planets.fulgora.create_surface()
  local st = {s = s, cfg = cfg, up = {}, got = 0}
  for _, n in ipairs{"construction-robotics", "logistic-robotics", "logistic-system", "worker-robots-speed-1", "worker-robots-speed-2", "worker-robots-storage-1",
    "electric-energy-accumulators", "electric-energy-distribution-1"} do if f.technologies[n] then f.technologies[n].researched = true end end
  local t = cfg.hops
  for _, h in ipairs(t) do s.request_to_generate_chunks({h[1], h[2]}, 3) end
  s.force_generate_chunk_requests()
  local x, y = t[1][1], t[1][2]
  for _, e in pairs(s.find_entities_filtered{area = {{x - 9, y - 9}, {x + 9, y + 9}}}) do if e.type ~= "character" then e.destroy() end end
  local port = s.create_entity{name = "roboport", position = {x, y}, force = f}
  s.create_entity{name = "electric-energy-interface", position = {x + 5, y}, force = f}
  s.create_entity{name = "substation", position = {x + 4, y + 4}, force = f}
  local box1 = s.create_entity{name = "storage-chest", position = {x - 3.5, y + 0.5}, force = f}
  local n = #t
  for item, q in pairs{roboport = n, ["medium-electric-pole"] = n, ["lightning-rod"] = n, accumulator = CELLS * n} do box1.insert{name = item, count = q} end
  s.create_entity{name = "storage-chest", position = {x - 3.5, y + 1.5}, force = f}
  s.create_entity{name = "storage-chest", position = {x - 3.5, y - 1.5}, force = f}
  port.insert{name = "construction-robot", count = 30}
  port.insert{name = "logistic-robot", count = cfg.robots}
  st.home = port
  log{event = "start", port = port ~= nil, robots = cfg.robots, item = cfg.item, links = {port.logistic_cell.logistic_radius, port.logistic_cell.construction_radius}}
  for i = 2, n do draw(st, i, t[i][1], t[i][2]) end
  storage.s = st
end

local function tick(st)
  local t, s, cfg = game.tick, st.s, st.cfg
  local net = st.home.logistic_network
  local all = true
  for i = 2, #cfg.hops do
    local h = cfg.hops[i]
    local p = s.find_entity("roboport", {h[1], h[2]})
    local on = p and p.logistic_network == net or false
    if p and not st.up[i] then
      st.up[i] = t; log{event = "port", hop = i, joined = on, energy = p.energy, took = t}
    end
    if not on then all = false end
  end
  if all and not st.done then
    st.done = t
    local ghosts = s.count_entities_filtered{name = "entity-ghost", force = "player"}
    log{event = "chain", took = t, ghosts = ghosts, cells = #net.cells}
    if cfg.grid then for i = 2, #cfg.hops do
      -- outside power at the pole, so that only the robots limit the haul
      local h = cfg.hops[i]
      local pole = s.find_entities_filtered{name = "medium-electric-pole", position = {h[1], h[2]}, radius = 9}[1]
      local at = pole and s.find_non_colliding_position("electric-energy-interface", pole.position, 40, 1)
      local e = at and s.create_entity{name = "electric-energy-interface", position = at, force = "player"}
      if e then
        local q = s.create_entity{name = "medium-electric-pole", position = s.find_non_colliding_position("medium-electric-pole", {at.x + 1.5, at.y}, 4, 1), force = "player"}
        if q and pole then q.get_wire_connector(defines.wire_connector_id.pole_copper, true).connect_to(pole.get_wire_connector(defines.wire_connector_id.pole_copper, true), false) end
      end
      log{event = "grid", hop = i, power = e ~= nil}
    end end
    local far, a = cfg.hops[#cfg.hops], cfg.hops[1]
    local from = s.find_non_colliding_position("passive-provider-chest", {far[1] + 3, far[2]}, 10, 1)
    st.from, st.to = {}, {}
    st.from[1] = s.create_entity{name = "passive-provider-chest", position = from, force = "player"}
    for k = 1, 6 do
      local c = s.create_entity{name = "requester-chest", position = {a[1] - 6.5 + k, a[2] + 6.5}, force = "player"}
      c.get_requester_point().sections[1].set_slot(1, {value = cfg.item, min = 4000}); st.to[k] = c
    end
    st.t1 = t
  end
  if st.done then
    for _, c in pairs(st.from) do c.insert{name = cfg.item, count = 5000} end
    for _, c in pairs(st.to) do local v = c.get_inventory(defines.inventory.chest); st.got = st.got + v.get_item_count(cfg.item); v.clear() end
  end
  if t % 1800 == 0 then
    local e = {}
    for i = 2, #cfg.hops do local p = s.find_entity("roboport", {cfg.hops[i][1], cfg.hops[i][2]}); e[#e + 1] = p and math.floor(p.energy / 1e6) or -1 end
    log{event = "report", got = st.got, since = st.t1, idle = {net.available_construction_robots, net.available_logistic_robots}, all = {net.all_construction_robots, net.all_logistic_robots}, port_MJ = e,
      ghosts = s.count_entities_filtered{name = "entity-ghost", force = "player"}, dark = s.darkness}
  end
end

script.on_event(defines.events.on_tick, function(ev)
  if not storage.s then
    if script.test_arg then setup(type(script.test_arg) == "string" and helpers.json_to_table(script.test_arg) or script.test_arg) end
    return
  end
  if ev.tick % 60 == 0 then tick(storage.s) end
  if ev.tick >= storage.s.cfg.max_ticks then script.finish_test(true) end
end)
