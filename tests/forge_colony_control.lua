-- Path: tests/forge_colony_control.lua | Purpose: Lands Forge's engineer on another planet with an endless freighter overhead and lets the colony grow.
local Config = require("config")
local E = require("engine")
local T = require("terrain")
local C = require("colony")
local Hand = require("hand")
local K = require("tech")
require("vulcanus")
local ok, _ = pcall(require, "gleba")
local names = {}
for k, v in pairs(defines.entity_status) do names[v] = k end

function s_find(col, n, x, y) return game.surfaces[col.world].find_entity(n, {x, y}) end
local bench
local function start()
  local f = game.forces.player
  local cfg = Config.load(script.test_arg or storage.arg)
  if cfg.speed then game.speed = cfg.speed end
  local st = {cfg = cfg, t0 = game.tick, units = {}, queue = {}, active = {}, hand = {}}
  storage.F = st
  -- everything that needs no other planet is known
  local memo = {}
  local OUT = {["metallurgic-science-pack"] = true, ["agricultural-science-pack"] = true, ["electromagnetic-science-pack"] = true, ["cryogenic-science-pack"] = true, ["promethium-science-pack"] = true}
  if cfg.world == "aquilo" then OUT = {["cryogenic-science-pack"] = true, ["promethium-science-pack"] = true} end
  local function known(t)
    if memo[t.name] ~= nil then return memo[t.name] end
    local y = true
    for _, g in pairs(t.research_unit_ingredients or {}) do if OUT[g.name] then y = false end end
    memo[t.name] = false
    for _, p in pairs(t.prerequisites) do y = (known(p) or p.name:find("^planet%-discovery") ~= nil and p.name ~= "planet-discovery-aquilo") and y end
    -- what is earned on the spot has to be earned
    local far = t.prototype.research_trigger and false
    for _, p in pairs(t.prerequisites) do if p.name:find("^planet%-discovery") and (cfg.world ~= "aquilo" or p.name == "planet-discovery-aquilo") then far = true end end
    if far then y = false end
    memo[t.name] = y
    return y
  end
  for _, t in pairs(f.technologies) do t.researched = false end
  for _ = 1, 40 do for _, t in pairs(f.technologies) do if not t.researched and (cfg.world ~= "aquilo" or t.level <= 7) and (known(t) or t.name:find("^planet%-discovery") and t.name ~= "planet-discovery-aquilo") then local open = true; for _, p in pairs(t.prerequisites) do open = open and p.researched end; if open then t.researched = true end end end end
  K.learnt()
  local w = cfg.world or "vulcanus"
  local p = helpers.create_profiler()
  local col = C.new(st, w)
  p.stop(); log({"", "COLONY ", p})
  if not col then script.finish_test(false); return end
  st.col = col
  local s = game.surfaces[w]
  local c = s.create_entity{name = "character", position = s.find_non_colliding_position("character", {col.land.x + 3, col.land.y - 3}, 20, 0.5), force = f}
  st.hand = {c = c, stats = {walked = 0, built = 0, mined = 0, squeezed = 0}}
  col.hand = Hand.move(st.hand)
  -- (on ground the colony has no plans for: once the chest stood where the calcite belt was to run)
  local at
  for r = 0, 20 do for a = -r, r do for b = -r, r do
    local x, y = math.floor(col.land.x) + a, math.floor(col.land.y) + b
    if not at and math.max(math.abs(a), math.abs(b)) == r and not col.occ[x * 4096 + y] and s.can_place_entity{name = "steel-chest", position = {x + 0.5, y + 0.5}, force = f} then at = {x + 0.5, y + 0.5} end
  end end end
  local box = s.create_entity{name = "steel-chest", position = at, force = f}
  box.insert{name = "cargo-landing-pad", count = 1}
  col.hand.out[1] = {ent = {n = box.name, x = box.position.x, y = box.position.y, e = box}, x = box.position.x, y = box.position.y}
  col.landed = game.tick
  if cfg.dump then
    local o, ore = {}, {}
    for _, u in ipairs(col.units) do for _, e in ipairs(u.ents) do o[#o + 1] = {e.n, e.x, e.y, e.d or 0, u.kind, u.id, e.recipe or e.process or false, e.io or false} end end
    for _, r in pairs(s.find_entities_filtered{type = "resource", area = {{-384, -384}, {384, 384}}}) do ore[#ore + 1] = {r.name, r.position.x, r.position.y} end
    helpers.write_file("plan.json", helpers.table_to_json{ents = o, ore = ore, base = col.base and {col.base.x, col.base.y}, hub = col.hub})
  end
end
script.on_event(defines.events.on_tick, function(e)
  local st = storage.F
  if not st then if script.test_arg or storage.arg then start() end; return end
  local t = e.tick - st.t0
  local col = st.col
  if not col then return end
  if not col.hand.c.valid then
    st.dead_t = st.dead_t or game.tick
    if game.tick - st.dead_t < 600 then return end
    st.dead_t = nil; st.hand.c = C.respawn(col); col.hand.stats.died = (col.hand.stats.died or 0) + 1
    E.log{event = "respawn"}
  end
  C.tick(st, col)
  -- the freighter overhead never runs out
  if t % 600 == 0 and col.pad and col.pad.valid and col.want then
    st.sent = st.sent or {}
    for n, q in pairs(col.want) do st.sent[n] = (st.sent[n] or 0) + col.pad.insert{name = n, count = q} end
  end
  if bench then bench(st, col, t); return end
  if col.silo and col.silo.valid and t % 600 == 0 then
    local n = col.silo.surface.find_logistic_network_by_position(col.base, "player")
    local pack = C.PLANET[col.world].PACK
    if n and n.get_item_count(pack) >= (st.cfg.packs_end or 1000) and col.silo.rocket_parts >= 40 then st.over = true end
  end
  if t % 1800 == 0 or st.over then
    local r = C.report(col)
    r.event, r.tick2, r.sent = "report", t, st.sent
    r.pocket, r.trees = col.hand.pocket, col.trees
    r.have = {}
    for i = 1, math.min(4, #col.queue) do for n in pairs(col.units[col.queue[i]].bom) do r.have[n] = col.stock_seen[n] or 0 end end
    -- what is open, by kind, and what each kind waits for
    r.open = {}
    for _, l in ipairs{col.active, col.queue} do for _, id in ipairs(l) do
      local u = col.units[id]
      local k = (l == col.active and "a:" or "q:") .. u.kind
      local dep = 0
      for d in pairs(u.deps or {}) do if not col.units[d].done then dep = dep + 1 end end
      r.open[k] = (r.open[k] or "") .. (dep > 0 and "d" or ".")
    end end
    r.todo = {}
    for _, q in ipairs(col.hand.todo) do if not q.gone and #r.todo < 6 then
      local x = q.l and s_find(col, q.l.at or "roboport", q.x, q.y)
      r.todo[#r.todo + 1] = {q.t, q.item, q.x, q.y, (q.e and q.e.skip or q.skip or 0) - game.tick, q.l and q.l.q, x and x.name or false, col.hand.c.get_main_inventory().get_item_count(q.item or "coal")}
    end end
    r.goal = col.hand.goal
    r.outs = {}
    for _, q in ipairs(col.hand.out) do local x = q.ent.e; r.outs[#r.outs + 1] = {q.ent.n, x and x.valid and (q.furnace and x.get_output_inventory().get_contents() or "chest") or "gone"} end
    r.stat = col.hand.stats
    local s = game.surfaces[col.world]
    r.machines = {}
    for _, m in pairs(s.find_entities_filtered{force = "player", type = {"assembling-machine", "mining-drill", "furnace", "rocket-silo", "agricultural-tower", "boiler", "generator", "lab"}}) do
      local k = m.name .. ":" .. ((m.type == "assembling-machine" and m.get_recipe() and m.get_recipe().name) or "") .. ":" .. (names[m.status] or "?")
      r.machines[k] = (r.machines[k] or 0) + 1
    end
    local n = s.find_logistic_network_by_position(col.base, "player")
    if col.silo and col.silo.valid then
      local o = {parts = col.silo.rocket_parts, status = names[col.silo.status], recipe = col.silo.get_recipe() and col.silo.get_recipe().name, inside = col.silo.get_inventory(defines.inventory.crafter_input) and col.silo.get_inventory(defines.inventory.crafter_input).get_contents(), arms = {}}
      for _, a in pairs(s.find_entities_filtered{type = "inserter", position = col.silo.position, radius = 9}) do o.arms[#o.arms + 1] = {a.position.x - col.silo.position.x, a.position.y - col.silo.position.y, names[a.status], a.pickup_target and a.pickup_target.name, a.drop_target and a.drop_target.name} end
      o.pad = col.pad.get_inventory(defines.inventory.cargo_landing_pad_main).get_contents()
      r.silo = o
    end
    r.packs = n and n.get_item_count(C.PLANET[col.world].PACK)
    r.robots = n and {n.available_construction_robots, n.all_construction_robots}
    local pole = E.anchor and s.find_entities_filtered{type = "electric-pole", force = "player", limit = 1}[1]
    if pole then local es, use, gen = pole.electric_network_statistics, 0, 0
      for q in pairs(es.input_counts) do use = use + es.get_flow_count{name = q, category = "input", precision_index = defines.flow_precision_index.one_minute, count = false} * 60 / 1e6 end
      for q in pairs(es.output_counts) do gen = gen + es.get_flow_count{name = q, category = "output", precision_index = defines.flow_precision_index.one_minute, count = false} * 60 / 1e6 end
      r.power = {use, gen}
    end
    E.log(r)
  end
  if st.cfg.dump and (st.over or t >= st.cfg.max_ticks) then
    local o = {}
    for _, b in pairs(game.surfaces[col.world].find_entities_filtered{type = {"transport-belt", "underground-belt", "splitter"}, force = "player"}) do
      local c = {}
      for i = 1, math.min(2, b.get_max_transport_line_index()) do for _, q in pairs(b.get_transport_line(i).get_contents()) do c[q.name] = (c[q.name] or 0) + q.count end end
      o[#o + 1] = {b.name, b.position.x, b.position.y, b.direction, c, b.type == "underground-belt" and b.belt_to_ground_type or false}
    end
    helpers.write_file("belts.json", helpers.table_to_json(o))
    -- everything else that holds things
    local m = {}
    for _, b in pairs(game.surfaces[col.world].find_entities_filtered{force = "player", type = {"container", "logistic-container", "assembling-machine", "inserter", "agricultural-tower", "reactor", "boiler"}}) do
      local c = {}
      for i = 1, b.get_max_inventory_index() do local v = b.get_inventory(i); if v then for _, q in pairs(v.get_contents()) do c[q.name] = (c[q.name] or 0) + q.count end end end
      if b.type == "inserter" and b.held_stack.valid_for_read then c[b.held_stack.name] = b.held_stack.count end
      m[#m + 1] = {b.name, b.position.x, b.position.y, b.direction, c, names[b.status] or "?", b.type == "assembling-machine" and b.get_recipe() and b.get_recipe().name or false}
    end
    helpers.write_file("things.json", helpers.table_to_json(m))
    local fl = game.forces.player.get_item_production_statistics(game.surfaces[col.world])
    helpers.write_file("flows.json", helpers.table_to_json{made = fl.input_counts, used = fl.output_counts, trees = col.trees})
  end
  if st.over or t >= st.cfg.max_ticks then script.finish_test(true) end
end)
script.on_event(defines.events.on_script_path_request_finished, function(e) local st = storage.F; if st and st.col then Hand.path_done(st.col, e) end end)
script.on_event(defines.events.on_research_finished, function(e) K.learnt(); if storage.F then storage.F.recipes = nil; if storage.F.col then storage.F.col.recipes = nil end; E.log{event = "researched", name = e.research.name} end end)
script.on_event(defines.events.on_entity_died, function(e) if storage.F and e.entity.force.name == "player" then if storage.F.col and e.entity.surface.name == storage.F.col.world then C.died(storage.F.col, e.entity) end; E.log{event = "died", n = e.entity.name, x = e.entity.position.x, y = e.entity.position.y, cause = e.cause and e.cause.name} end end)

-- A planet-specific test may keep the landing and supplies and measure a longer journey.
return function(tick) bench = tick end
