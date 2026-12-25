-- Path: tests/forge_nuclear_control.lua | Purpose: Exercise real acid mining, centrifuges, kit production and normal rocket delivery on disposable Nauvis.
local D = require("design")
local E, T, N = require("engine"), require("terrain"), require("nuclear")
local Config = require("config")
local S = require("space")
local kit = {["nuclear-reactor"] = 3, ["heat-exchanger"] = 3, ["steam-turbine"] = 6, ["uranium-fuel-cell"] = 140}
local function start()
  local s, f = game.surfaces.nauvis, game.forces.player
  local st = {pumps = {}, built = {}, dark = {}, cfg = Config.load(script.test_arg), t0 = game.tick, units = {}, queue = {}, occ = {}, fl = {}, ug = {}, ugb = {}, grid = {}, ports = {}, posts = {}, depot_site = {}, planned = {}, active = {}, ghosted = {}, reserved = {}}
  storage.F = st
  for _, t in pairs(f.technologies) do t.researched = false end
  for i = 1, 30 do for _, t in pairs(f.technologies) do if not t.researched and t.level <= 5 then
    local ok = true
    for _, q in pairs(t.research_unit_ingredients or {}) do
      if q.name == "metallurgic-science-pack" or q.name == "electromagnetic-science-pack" or q.name == "agricultural-science-pack" or q.name == "cryogenic-science-pack" then ok = false end
    end
    for _, q in pairs(t.prerequisites) do ok = ok and q.researched end
    if ok then t.researched = true end
  end end end
  T.survey(s)
  local root = s.find_entities_filtered{name = "roboport", force = f}[1]
  local x, y = root.position.x, root.position.y
  st.ports[1] = {x = x, y = y, k = "p0"}; st.posts.p0 = {}
  for _, o in ipairs(s.find_entities_filtered{force = f, position = {x, y}, radius = 50}) do
    if o.type == "electric-pole" then st.grid[#st.grid + 1] = {x = o.position.x, y = o.position.y, r = E.WIRE[o.name]} end
    E.claim(st, {{n = o.name, d = o.direction, x = o.position.x, y = o.position.y}})
  end
  local function site(w, h)
    local g = D.find_block(st, w, h, 0, 0, x, y, 70, function(q)
      local a, b = q:at(w / 2, h / 2);return math.abs(a - x) + math.abs(b - y)
    end)
    assert(g)
    return g
  end
  local G = site(8, 10)
  local lab = {G:ent("chemical-plant", 2, 3, 0, 3, 3, {recipe = "sulfuric-acid"}),
    G:ent("requester-chest", 0, 4, nil, 1, 1, {ask = {sulfur = 100, ["iron-plate"] = 30}}), G:ent("fast-inserter", 1, 4, 12),
    G:ent("medium-electric-pole", 4, 2), G:ent("pipe", 2, 6)}
  local a, b = G:tile(2, -1)
  for i = 0, 2 do lab[#lab + 1] = G:ent("pipe", 2, i) end
  local pipes = D.water(st, "test-water", a, b)
  assert(pipes, "no water")
  local acid = {}
  for i = 7, 14 do acid[#acid + 1] = G:ent("pipe", 2, i) end
  E.claim(st, acid)
  E.emit(st, "water", pipes, {nowire = true})
  E.emit(st, "acid", lab)
  E.emit(st, "acid", acid, {nowire = true})
  -- Start through the campaign entry point, with the pipe order consumed.
  st.D2 = {acid = {pipes = acid}, nets = {["sulfuric-acid"] = false}}
  st.robots_up, st.stock_seen = true, {}
  N.tick(st)
  E.log{event = "nuclear", units = #st.units, fail = st.fail}
  assert(st.cells, "no acid tap after opening the second bus")
  local rack
  rack, st.machines = N.workshop(site(7, 12), {"nuclear-reactor", "heat-exchanger", "steam-turbine"})
  E.emit(st, "kit", rack)
  local B = site(12, 12)
  st.silo = B:ent("rocket-silo", 1, 1, 0, 9, 9, {recipe = "rocket-part"})
  E.emit(st, "silo", {st.silo, B:ent("medium-electric-pole", 10, 4), B:ent("fast-inserter", 10, 6, 4),
    B:ent("requester-chest", 11, 6, nil, 1, 1, {ask = {["low-density-structure"] = 50, ["rocket-fuel"] = 50, ["processing-unit"] = 50}})})
  for _, u in ipairs(st.units) do for _, e in ipairs(u.ents) do
    if e.n:find("chest") or e.n == "rocket-silo" then E.cover(st, e.x, e.y, 22) end
  end end
  local input = {["steel-plate"] = 2100, ["copper-plate"] = 3000, ["advanced-circuit"] = 1500, concrete = 1500, pipe = 300,
    ["iron-gear-wheel"] = 600, ["iron-plate"] = 2200, sulfur = 5000, barrel = 120, ["low-density-structure"] = 1200, ["rocket-fuel"] = 1200, ["processing-unit"] = 1200}
  for _, u in ipairs(st.units) do for n, q in pairs(u.bom) do input[n] = (input[n] or 0) + q end end
  local box
  for n, q in pairs(input) do
    while q > 0 do
      if not box or not box.can_insert{name = n, count = 1} then
        local e = assert(E.spot(st, x, y, "passive-provider-chest", 20))
        E.claim(st, {e})
        box = assert(s.create_entity{name = e.n, position = {e.x, e.y}, force = f})
      end
      q = q - box.insert{name = n, count = q}
    end
  end
  for _, u in ipairs(st.units) do E.place(st, u) end
  st.p = f.create_space_platform{name = "Kit", planet = "nauvis", starter_pack = "space-platform-starter-pack"}
  st.p.apply_starter_pack()
  S.request(st.p, kit, {})
end

local function finish(st, u)
  for _, e in ipairs(u.ents) do
    if e.recipe then e.e.set_recipe(e.recipe); if e.e.supports_direction then e.e.direction = e.d end end
    if e.ask then E.ask(e.e, e.ask) end
    if e.bar then e.e.get_inventory(defines.inventory.chest).set_bar(e.bar) end
    if e.n == "rocket-silo" then e.e.use_transitional_requests = true end
  end
end
script.on_event(defines.events.on_tick, function()
  if not storage.F then start(); return end
  local st = storage.F
  local t = game.tick - st.t0
  if t%60 ~= 0 then return end
  E.track(st, finish)
  N.order(st.machines, kit); N.order(st.cells, kit)
  local inv = st.p.hub.get_inventory(defines.inventory.hub_main)
  local done = true
  for n, q in pairs(kit) do if inv.get_item_count(n) < q then done = false end end
  if done or t%6000 == 0 then
    local prod = E.force().get_item_production_statistics(game.surfaces.nauvis)
    local made, miss = {}, {}
    for _, n in ipairs{"uranium-ore", "sulfuric-acid-barrel", "uranium-235", "uranium-238", "uranium-fuel-cell", "steam-turbine", "heat-exchanger", "nuclear-reactor", "rocket-part"} do made[n] = prod.get_input_count(n) end
    for _, id in ipairs(st.active) do for _, e in ipairs(st.units[id].ents) do if not e.e then miss[e.n] = (miss[e.n] or 0) + 1 end end end
    for _, u in ipairs(st.units) do for _, e in ipairs(u.ents) do if e.recipe == "sulfuric-acid-barrel" and e.e then made[e.recipe] = e.e.products_finished end end end
    E.log{event = "supply", made = made, miss = miss, delivered = inv.get_contents(), done = done}
  end
  if done or t >= st.cfg.max_ticks then script.finish_test(done) end
end)
