-- Path: forge/mod/control.lua | Purpose: Forge director: site, fund, place and run a whole factory from inside the game.
local generation
local Config = require("config")
local T = require("terrain")
local L = require("lattice")
local MRP = require("mrp")
local F = require("fluids")
local B = require("band")
local Rocket = require("rocket")
local Continuous = require("continuous")
local floor, abs, max, min = math.floor, math.abs, math.max, math.min
local ent = L.ent

local function force() return game.forces.player end
local function nauvis() return game.surfaces.nauvis end
local function log_line(t)
  t.tick = game.tick - storage.F.t0
  helpers.write_file("forge.jsonl", helpers.table_to_json(t) .. "\n", true)
end

---------------------------------------------------------------- occupancy
local dims = {}
local function size(name, dir)
  local d = dims[name]
  if not d then local p = prototypes.entity[name]; d = {p.tile_width, p.tile_height}; dims[name] = d end
  if dir == defines.direction.east or dir == defines.direction.west then return d[2], d[1] end
  return d[1], d[2]
end
local function each_tile(e, f)
  local w, h = size(e.n, e.d)
  local x0, y0 = floor(e.x - w / 2 + 0.01), floor(e.y - h / 2 + 0.01)
  for x = x0, x0 + w - 1 do for y = y0, y0 + h - 1 do if f(x * 4096 + y) then return true end end end
end
local function free(st, ents)
  for _, e in pairs(ents) do
    if each_tile(e, function(k) return st.occ[k] end) then return false end
  end
  return true
end
local FLUID = {pipe = true, ["pipe-to-ground"] = true, pumpjack = true, ["oil-refinery"] = true, ["chemical-plant"] = true, boiler = true, ["steam-engine"] = true, ["offshore-pump"] = true, pump = true}
local function claim(st, ents)
  for _, e in pairs(ents) do
    local fluid = FLUID[e.n]
    each_tile(e, function(k) st.occ[k] = true; if fluid then st.fl[k] = true end end)
  end
end

local function rect_free(st, x, y, w, h)
  if not T.clear(x, y, w, h) then return false end
  for a = x, x + w - 1 do for b = y, y + h - 1 do if st.occ[a * 4096 + b] then return false end end end
  return true
end
local function claim_rect(st, x, y, w, h)
  -- frame link substations stay claimable: they belong to the superblock, not to the strip
  for a = x, x + w - 1 do for b = y, y + h - 1 do
    local rx, ry = (a - st.px) % L.PX, (b - st.py) % L.PY
    if not ((rx == 8 or rx == 9 or rx == 32 or rx == 33) and (ry == 22 or ry == 23)) then st.occ[a * 4096 + b] = true end
  end end
end

---------------------------------------------------------------- units
-- Average electrical draw per entity, MW. Robots and roboports are a flat allowance.
local MW = {["electric-mining-drill"] = 0.09, ["electric-furnace"] = 0.18, ["assembling-machine-1"] = 0.075, ["assembling-machine-2"] = 0.15,
  ["chemical-plant"] = 0.21, ["oil-refinery"] = 0.42, lab = 0.06, inserter = 0.008, pumpjack = 0.09, roboport = 0.1}
local PRODUCT = {iron = "iron-plate", copper = "copper-plate", steel = "steel-plate", brick = "stone-brick", stone = "stone", coal = "coal", ore = "iron-ore"}
local function add_unit(st, u)
  u.id = #st.units + 1
  u.vital = st.vital_now
  claim(st, u.ents)
  u.bom = {}
  for _, e in pairs(u.ents) do
    u.bom[e.n] = (u.bom[e.n] or 0) + 1
    if e.n == "substation" then st.grid[#st.grid + 1] = {x = e.x, y = e.y} end
  end
  st.units[u.id] = u
  local gives = u.fixed or u.pairkind or PRODUCT[u.kind]
  if gives and (u.slot or 1) == 1 then
    local list = st.sources[gives] or {}; st.sources[gives] = list
    list[#list + 1] = {u.ents[1].x, u.ents[1].y}
  end
  for n, q in pairs(u.bom) do st.planned_mw = (st.planned_mw or 0) + (MW[n] or 0) * q end
  st.queue[#st.queue + 1] = u.id
  return u
end

local function module_inventory(m)
  return m.get_inventory(m.type == "lab" and defines.inventory.lab_modules or defines.inventory.crafter_modules)
end
local function place(st, u)
  local s = nauvis()
  if u.target then
    -- robots bring the modules through an ordinary item request
    local slots = {}
    for i = 1, u.bom["productivity-module"] do slots[i] = {inventory = u.target.type == "lab" and defines.inventory.lab_modules or defines.inventory.crafter_modules, stack = i - 1, count = 1} end
    s.create_entity{name = "item-request-proxy", position = u.target.position, force = force(), target = u.target,
      modules = {{id = {name = "productivity-module"}, items = {in_inventory = slots}}}}
  end
  for _, e in pairs(u.ents) do
    local w, h = size(e.n, e.d)
    local area = {{e.x - w / 2, e.y - h / 2}, {e.x + w / 2, e.y + h / 2}}
    for _, o in pairs(s.find_entities_filtered{area = area, type = {"tree", "simple-entity"}}) do o.order_deconstruction(force()) end
    s.create_entity{name = "entity-ghost", inner_name = e.n, position = {e.x, e.y}, direction = e.d, force = force(), type = e.io}
  end
  u.placed = game.tick
  st.active[#st.active + 1] = u.id
end

local MODULE_WORTH = {purple = 8, blue = 7, green = 4, red = 3, advanced = 6, circuit = 5, module = 2}
local function finish(st, u)
  u.done = game.tick
  if st.cfg.continuous then st.completed_units = (st.completed_units or 0) + 1 end
  st.built[u.kind] = (st.built[u.kind] or 0) + 1
  if u.kind == "frame" then (st.frames[u.key] or st.posts[u.key]).active = true end
  if u.craft then
    local p = st.pairs[u.pair]
    if not p then p = {}; st.pairs[u.pair] = p end
    for _, e in pairs(u.ents) do
      if e.n == "requester-chest" then p.req = e.e elseif e.n == "passive-provider-chest" then p.prov = e.e end
    end
    local m = u.ents[1].e
    local function fix(slot, machine, recipe, inputs)
      machine.set_recipe(recipe)
      local r = prototypes.recipe[recipe]
      local item = r.products[1].name
      local i = inputs or {}
      if not inputs then for _, g in pairs(r.ingredients) do if g.type == "item" then i[g.name] = g.amount end end end
      p.fixed = p.fixed or {}
      local crafts = machine.crafting_speed / r.energy
      p.fixed[slot] = {m = machine, item = item, i = i, crafts = crafts, rate = crafts * r.products[1].amount}
    end
    -- the machine that turns inputs into the final product is worth two modules
    local worker = u.pairkind and u.ents[2].e or m
    if u.lab or (MODULE_WORTH[u.kind] and #module_inventory(worker) >= 2) then
      st.modable[#st.modable + 1] = {e = worker, worth = u.lab and 10 or MODULE_WORTH[u.kind]}
    end
    if u.lab then
      p.labs = (p.labs or 0) + 1
      if not st.cfg.continuous and not force().current_research then force().add_research(st.cfg.research) end
    elseif u.pairkind then
      -- feeder first, consumer second; inputs are per finished consumer craft
      m.set_recipe(u.feeder)
      local r, fr = prototypes.recipe[u.pairkind], prototypes.recipe[u.feeder]
      local i, fed, y = {}, 0, fr.products[1].amount
      for _, g in pairs(r.ingredients) do if g.name == u.feeder then fed = g.amount else i[g.name] = g.amount end end
      for _, g in pairs(fr.ingredients) do i[g.name] = (i[g.name] or 0) + g.amount * fed / y end
      fix(2, u.ents[2].e, u.pairkind, i)
      p.fixed[2].crafts = min(p.fixed[2].crafts, m.crafting_speed / fr.energy * y / fed)
      p.fixed[2].rate = p.fixed[2].crafts * r.products[1].amount
    elseif u.fixed then fix(u.slot, m, u.fixed)
    else p[u.slot] = {m = m, speed = m.crafting_speed, pair = p, ins = {u.ents[2].e, u.ents[3].e}} end
  end
  if u.solo then
    -- a fluid machine with its own chests: standing orders like any dedicated line
    local r, i, item = prototypes.recipe[u.solo], {}, prototypes.recipe[u.solo].products[1].name
    local m = u.ents[1].e
    m.set_recipe(u.solo)
    for _, g in pairs(r.ingredients) do if g.type == "item" then i[g.name] = g.amount end end
    local crafts = m.crafting_speed / r.energy
    local p = {fixed = {{m = m, item = item, i = i, crafts = crafts, rate = crafts * r.products[1].amount}}}
    for _, e in pairs(u.ents) do if e.n == "requester-chest" then p.req = e.e elseif e.n == "passive-provider-chest" then p.prov = e.e end end
    st.npairs = st.npairs + 1
    st.pairs[st.npairs] = p
  end
  -- Drills have no ingredients to withhold, so the planner cannot pause them. A logistic condition can: the drill
  -- stops by itself while the network already holds enough of what this cell makes.
  local made = st.cfg.gates and PRODUCT[u.kind]
  if made and st.cfg.gate[made] then
    local c = u.ents[1].e.get_or_create_control_behavior()
    c.connect_to_logistic_network = true
    c.logistic_condition = {comparator = "<", first_signal = {type = "item", name = made}, constant = st.cfg.gate[made]}
  end
  if u.valve then
    -- a red wire from the tank opens the pump only while that tank is nearly full
    local tank, pump = nauvis().find_entity("storage-tank", u.valve.tank), u.ents[2].e
    local red = defines.wire_connector_id.circuit_red
    if tank then
      tank.get_wire_connector(red, true).connect_to(pump.get_wire_connector(red, true))
      local c = pump.get_or_create_control_behavior()
      c.circuit_enable_disable = true
      c.circuit_condition = {comparator = ">", first_signal = {type = "fluid", name = u.valve.fluid}, constant = u.valve.above}
      st.valves[#st.valves + 1] = {tank = tank, pump = pump, fluid = u.valve.fluid}
    end
  end
  if u.kind == "silo" then
    st.silo = u.ents[1].e
    st.silo.set_recipe("rocket-part")
    local want = {{"low-density-structure", 10}, {"rocket-fuel", 10}, {"processing-unit", 10}}
    st.tended[#st.tended + 1] = {req = u.ents[2].e, fill = {}, slots = {}, item = "low-density-structure", full = 10}
    MRP.set_requests(u.ents[4].e, {["rocket-fuel"] = 10, ["processing-unit"] = 10}, {})
  end
  if u.kind == "steam" and not u.direct then
    st.built_chest_steam = (st.built_chest_steam or 0) + 1
    local r = nauvis().find_entity("requester-chest", u.chestpos)
    if r and not u.shared then st.tended[#st.tended + 1] = {req = r, fill = {}, slots = {}, item = "coal", full = 48} end
  end
  for _, e in pairs(u.ents) do
    if e.recipe then e.e.set_recipe(e.recipe) end
    if e.plastic then st.tended[#st.tended + 1] = {req = e.e, fill = {}, slots = {}, item = "plastic-bar", full = 16} end
  end
  for _, e in pairs(u.ents) do if e.bar then e.e.get_inventory(defines.inventory.chest).set_bar(e.bar) end end
  if u.adv then st.band_adv = (st.band_adv or 0) + u.adv end
end

local function track(st)
  local s = nauvis()
  local keep = {}
  st.ghosted = {}
  for _, id in ipairs(st.active) do
    local u = st.units[id]
    local open = 0
    for _, e in pairs(u.ents) do
      if not (e.e and e.e.valid) then
        e.e = s.find_entity(e.n, {e.x, e.y})
        if not e.e then
          open = open + 1
          st.ghosted[e.n] = (st.ghosted[e.n] or 0) + 1
          if (game.tick - u.placed) % 1200 < st.cfg.plan_every and game.tick > u.placed + 600
            and not s.find_entities_filtered{ghost_name = e.n, position = {e.x, e.y}, radius = 0.6, limit = 1}[1] then
            s.create_entity{name = "entity-ghost", inner_name = e.n, position = {e.x, e.y}, direction = e.d, force = force(), type = e.io}
          end
        end
      end
    end
    if u.target and u.target.valid and module_inventory(u.target).get_item_count("productivity-module") < u.bom["productivity-module"] then open = open + 1 end
    if open == 0 then finish(st, u) else keep[#keep + 1] = id end
  end
  st.active = keep
end

---------------------------------------------------------------- frames: robot + power coverage
local function fkey(i, j) return i .. "," .. j end
-- The link substation of one half, once: strips and horizontal neighbours hang off it.
local function need_link(st, i, j, side, ents)
  local k = fkey(i, j) .. "," .. side
  if st.links[k] then return end
  st.links[k] = true
  ents[#ents + 1] = L.frame(st, i, j)[side == 0 and 3 or 4]
end
local function queue_frame(st, i, j, extra)
  local all = L.frame(st, i, j)
  claim(st, all)                      -- both link sites stay reserved until something needs them
  local ents = {all[1], all[2]}
  if extra then for _, e in pairs(extra) do ents[#ents + 1] = e end end
  st.frames[fkey(i, j)] = {i = i, j = j}
  local ox, oy = L.origin(st, i, j)
  st.ports[#st.ports + 1] = {x = ox + 21, y = oy + 27, k = fkey(i, j), wx = ox + 21, wy = oy + 23, wr = 18}
  add_unit(st, {kind = "frame", key = fkey(i, j), ents = ents})
end

local function base_port(st)
  return st.base_port
end
-- Substations joining the nearest planned or existing one to any substation in `targets`.
local function bridge(st, targets)
  local best
  for _, s in pairs(st.grid) do
    for _, e in pairs(targets) do
      if e.n == "substation" then
        local d = ((s.x - e.x) ^ 2 + (s.y - e.y) ^ 2) ^ 0.5
        if not best or d < best.d then best = {d = d, a = s, b = e} end
      end
    end
  end
  local out, n = {}, math.ceil(best.d / 16.5)
  local px, py = best.a.x, best.a.y
  for k = 1, n - 1 do
    local tx, ty = floor(best.a.x + (best.b.x - best.a.x) * k / n + 0.5), floor(best.a.y + (best.b.y - best.a.y) * k / n + 0.5)
    local put
    for rad = 0, 6 do
      for dx = -rad, rad do for dy = -rad, rad do
        if not put and max(abs(dx), abs(dy)) == rad and T.clear(tx + dx - 1, ty + dy - 1, 2, 2)
          and (tx + dx - px) ^ 2 + (ty + dy - py) ^ 2 <= 324
          and free(st, {ent("substation", tx + dx, ty + dy)}) then
          put = ent("substation", tx + dx, ty + dy)
        end
      end end
      if put then break end
    end
    if put then out[#out + 1] = put; px, py = put.x, put.y end
  end
  return out
end

local function frame_ents(st, i, j)
  local e = L.frame(st, i, j)
  return e and free(st, e) and e or nil
end
-- Breadth-first path of superblocks from the active set (or the start) to (i, j); queues what is missing.
local function ensure_frame(st, i, j)
  if st.frames[fkey(i, j)] then return true end
  local seen, q, head = {}, {}, 1
  local target = fkey(i, j)
  local bp = st.base_port
  if next(st.frames) then
    for k, f in pairs(st.frames) do seen[k] = {}; q[#q + 1] = {f.i, f.j} end
  else
    for a = -12, 12 do for b = -12, 12 do
      local ox, oy = L.origin(st, a, b)
      if abs(ox + 21 - bp.x) <= 48 and abs(oy + 27 - bp.y) <= 48 and frame_ents(st, a, b) then
        seen[fkey(a, b)] = {root = true}; q[#q + 1] = {a, b}
      end
    end end
  end
  while q[head] and not seen[target] do
    local c = q[head]; head = head + 1
    for _, d in pairs{{1, 0}, {-1, 0}, {0, 1}, {0, -1}} do
      local a, b = c[1] + d[1], c[2] + d[2]
      local k = fkey(a, b)
      if not seen[k] and frame_ents(st, a, b) then
        local link
        if d[2] ~= 0 then link = L.vertical_link(st, a, min(b, c[2])) end
        if not link or T.clear(link[1].x - 1, link[1].y - 1, 2, 2) and T.clear(link[2].x - 1, link[2].y - 1, 2, 2) and free(st, link) then
          seen[k] = {from = c, link = link}; q[#q + 1] = {a, b}
        end
      end
    end
  end
  if not seen[target] then return false end
  local path, a = {}, {i, j}
  while a do
    local k = fkey(a[1], a[2])
    if st.frames[k] then break end
    table.insert(path, 1, a)
    a = seen[k].from
  end
  for _, p in ipairs(path) do claim(st, L.frame(st, p[1], p[2])) end
  for _, p in ipairs(path) do
    local s = seen[fkey(p[1], p[2])]
    local extra = {}
    for _, e in pairs(s.root and bridge(st, {L.frame(st, p[1], p[2])[1]}) or s.link or {}) do extra[#extra + 1] = e end
    if s.from and s.from[1] ~= p[1] then
      local left, right = min(s.from[1], p[1]), max(s.from[1], p[1])
      need_link(st, left, p[2], 1, extra)
      need_link(st, right, p[2], 0, extra)
    end
    queue_frame(st, p[1], p[2], extra)
  end
  return true
end

---------------------------------------------------------------- siting
local STRIPS = {M = {0, 15, 30}, S = {11}, C = {0, 9, 18, 27, 36}, SC = {0, 36}}
local function half(st, i, j, side)
  local k = i .. "," .. j .. "," .. side
  local h = st.halves[k]
  if not h then h = {i = i, j = j, side = side, k = k, hx = L.half_x(st, i, side), subs = {}, chests = {}}; _, h.oy = L.origin(st, i, j); st.halves[k] = h end
  return h
end
-- Halves used only in part (band, power) accept other strips; the tile map settles what still fits.
local function fits(h, want)
  local l = h.layout
  return not l or l == want or l == "B" or l == "P"
end
local function sub_free(st, h, layout, r)
  local s = L.strip_sub(h.hx, h.oy, layout, r)
  local rel = s.y - h.oy
  if rel == 23 or h.subs[rel] then return true end
  return T.clear(s.x - 1, s.y - 1, 2, 2) and free(st, {s})
end
local function sub_for(st, h, layout, r, ents)
  local s = L.strip_sub(h.hx, h.oy, layout, r)
  need_link(st, h.i, h.j, h.side, ents)
  local rel = s.y - h.oy
  -- the 23-row steel strip is taller than one supply area, so its upper drills get a second substation
  if layout == "S" and r == 11 and not h.subs.top then h.subs.top = true; ents[#ents + 1] = ent("substation", h.hx + 12, h.oy + 22) end
  if rel ~= 23 and not h.subs[rel] then h.subs[rel] = true; ents[#ents + 1] = s end
end

-- All legal cells per resource, grouped by half and ordered nearest-richest first.
local function site_mines(st, kind)
  local layout = kind == "steel" and "S" or "M"
  local list = {}
  local hub = st.hub
  for i = floor((-T.R + 60 - st.px) / L.PX), floor((T.R - 60 - st.px) / L.PX) do
    for j = floor((-T.R + 60 - st.py) / L.PY), floor((T.R - 60 - st.py) / L.PY) do
      local ox, oy = L.origin(st, i, j)
      if T.ore(L.RAW[kind], ox, oy, 42, 45) > 40 and L.frame(st, i, j) then
        for side = 0, 1 do
          local hx = L.half_x(st, i, side)
          local cells = {}
          -- columns with two legal cells first: they share one chest
          local single = {}
          for _, r in pairs(STRIPS[layout]) do for c = 0, 5 do
            local a, b = L.mine_cell(st, kind, hx, oy, r, c, 0), L.mine_cell(st, kind, hx, oy, r, c, 1)
            if a and b then cells[#cells + 1] = {r, c, 0}; cells[#cells + 1] = {r, c, 1}
            elseif a or b then single[#single + 1] = {r, c, a and 0 or 1} end
          end end
          for _, x in ipairs(single) do cells[#cells + 1] = x end
          if #cells >= 2 then
            local d = max(abs(hx + 9 - hub.x), abs(oy + 22 - hub.y))
            local rich = T.amount(L.RAW[kind], hx, oy, 18, 45) / #cells
            list[#list + 1] = {i = i, j = j, side = side, cells = cells, score = d - 1.5 * min(#cells, 24) - min(rich, 30000) / 1500, next = 1, layout = layout}
          end
        end
      end
    end
  end
  table.sort(list, function(a, b) if a.score ~= b.score then return a.score < b.score end return a.i * 100 + a.j * 10 + a.side < b.i * 100 + b.j * 10 + b.side end)
  return list
end

-- Order sites by distance plus the price of any roboport frame still missing there.
local function by_coverage(st, list)
  local function cost(g) return g.score + (st.frames[fkey(g.i, g.j)] and 0 or st.cfg.frame_cost) end
  local out = {}
  for i, g in ipairs(list) do out[i] = {g, cost(g), i} end
  table.sort(out, function(a, b) if a[2] ~= b[2] then return a[2] < b[2] end return a[3] < b[3] end)
  local i = 0
  return function() i = i + 1; if out[i] then return i, out[i][1] end end
end

local function add_mine(st, kind)
  local list = st.sites[kind]
  if not list then list = site_mines(st, kind); st.sites[kind] = list end
  for _, g in by_coverage(st, list) do
    local h = half(st, g.i, g.j, g.side)
    if fits(h, g.layout) then
      while g.next <= #g.cells do
        local cell = g.cells[g.next]; g.next = g.next + 1
        local r, c, s = cell[1], cell[2], cell[3]
        local e = L.mine_cell(st, kind, h.hx, h.oy, r, c, s)
        local ck = r .. "," .. c
        local chest = e.chest; e.chest = nil
        local own = h.chests[ck]
        if (own == nil or own == kind) and sub_free(st, h, g.layout, r) and free(st, e) and (own or free(st, {chest})) then
          if not ensure_frame(st, g.i, g.j) then break end
          h.layout = h.layout or g.layout
          if not own then h.chests[ck] = kind; e[#e + 1] = chest end
          sub_for(st, h, g.layout, r, e)
          return add_unit(st, {kind = kind, ents = e, frame = fkey(g.i, g.j)})
        end
      end
    end
  end
end

local function site_craft(st)
  local list, hub = {}, st.hub
  for i = floor((-T.R + 60 - st.px) / L.PX), floor((T.R - 60 - st.px) / L.PX) do
    for j = floor((-T.R + 60 - st.py) / L.PY), floor((T.R - 60 - st.py) / L.PY) do
      local ox, oy = L.origin(st, i, j)
      if L.frame(st, i, j) then
        for side = 0, 1 do
          local hx = L.half_x(st, i, side)
          local ore = T.any_ore(hx, oy, 18, 45)
          local d = max(abs(hx + 9 - hub.x), abs(oy + 22 - hub.y))
          if d < 260 then list[#list + 1] = {i = i, j = j, side = side, score = d + min(ore, 300) * 0.5, next = 1, layout = "C"} end
        end
      end
    end
  end
  table.sort(list, function(a, b) if a.score ~= b.score then return a.score < b.score end return a.i * 100 + a.j * 10 + a.side < b.i * 100 + b.j * 10 + b.side end)
  return list
end

local function add_craft(st, opt)
  opt = opt or {}
  local machine = opt.lab and "lab" or (st.miles.advanced and st.cfg.machine_late or "assembling-machine-1")
  if st.half_lab and opt.lab then
    local hp = st.half_lab; st.half_lab = nil
    return add_unit(st, {kind = "lab", ents = hp.ents, pair = hp.pair, slot = 2, frame = hp.frame, craft = true, lab = true})
  end
  if not opt.lab and st.half_pair and not opt.pairkind then
    local hp = st.half_pair; st.half_pair = nil
    return add_unit(st, {kind = opt.kind or "craft", ents = hp.ents, pair = hp.pair, slot = 2, frame = hp.frame, fixed = opt.fixed, craft = true})
  end
  if not st.sites.craft then st.sites.craft = site_craft(st) end
  -- every free slot in the nearest halves, priced by how far its ingredients (and robots) must travel
  local haul = {}
  for item, amt in pairs(opt.inputs or {["iron-plate"] = 1, ["iron-gear-wheel"] = 0.3}) do
    if st.sources[item] then haul[#haul + 1] = {amt, st.sources[item]} end
  end
  local function price(x, y)
    local sum, mass = 0, 0
    for _, q in ipairs(haul) do
      local d1, d2 = 1e9, 1e9
      for _, p in ipairs(q[2]) do
        local d = max(abs(p[1] - x), abs(p[2] - y))
        if d < d1 then d1, d2 = d, d1 elseif d < d2 then d2 = d end
      end
      sum = sum + q[1] * (d1 + min(d2, d1 + 40)) / 2; mass = mass + q[1]
    end
    return mass > 0 and sum / mass or max(abs(st.hub.x - x), abs(st.hub.y - y))
  end
  local best
  local seen = 0
  for _, g in by_coverage(st, st.sites.craft) do
    local h = half(st, g.i, g.j, g.side)
    if fits(h, "C") or h.layout == "S" then
      seen = seen + 1
      if seen > 14 then break end
      local base = (st.frames[fkey(g.i, g.j)] and 0 or st.cfg.frame_cost) + (h.layout and 0 or 4)
      for ri, r in ipairs(STRIPS[h.layout == "S" and "SC" or "C"]) do
        -- a strip already holding a substation is cheaper than opening another
        local strip = (h.subs[r + 5] or r == 18) and 0 or 3
        for c = 0, 5 do
          if not h.chests["c" .. r .. "," .. c] then
            local v = base + strip + price(h.hx + 3 * c + 1.5, h.oy + r + 4.5)
            if not best or v < best.v then
              local p = L.craft_pair(h.hx, h.oy, r, c, machine)
              local whole = p and opt.pairkind and L.circuit_pair(h.hx, h.oy, r, c, machine)
              if p and (whole or not opt.pairkind) and sub_free(st, h, "C", r) and free(st, p.a) and free(st, p.b) and free(st, {p.req, p.prov}) then
                best = {v = v, g = g, h = h, r = r, c = c, p = p, whole = whole}
              end
            end
          end
        end
      end
    end
  end
  if not best or not ensure_frame(st, best.g.i, best.g.j) then return nil end
  local g, h, r, p, whole = best.g, best.h, best.r, best.p, best.whole
  local frame = fkey(g.i, g.j)
  h.layout = h.layout or "C"
  h.chests["c" .. r .. "," .. best.c] = true
  st.npairs = (st.npairs or 0) + 1
  if whole then
    sub_for(st, h, "C", r, whole)
    return add_unit(st, {kind = opt.kind, ents = whole, pair = st.npairs, pairkind = opt.pairkind, feeder = opt.feeder, frame = frame, craft = true})
  end
  local e = p.a
  if opt.lab then e[3] = nil; p.b[3] = nil end
  e[#e + 1] = p.req
  if not opt.lab then e[#e + 1] = p.prov end
  sub_for(st, h, "C", r, e)
  claim(st, p.b)
  st[opt.lab and "half_lab" or "half_pair"] = {ents = p.b, pair = st.npairs, frame = frame}
  return add_unit(st, {kind = opt.kind or "craft", ents = e, pair = st.npairs, slot = 1, frame = frame, fixed = opt.fixed, craft = true, lab = opt.lab})
end

---------------------------------------------------------------- oil and plastic
local function frame_at(st, x, y) return floor((x - st.px) / L.PX), floor((y - st.py) / L.PY) end
-- Roboports and big poles in a line from the nearest frame to (x, y): cheap coverage for remote wells.
local function outpost(st, x, y)
  local best
  for _, q in ipairs(st.ports) do
    local d = max(abs(q.x - x), abs(q.y - y))
    if not best or d < best.d then best = {d = d, x = q.x, y = q.y, k = q.k, q = q} end
  end
  local function spot(tx, ty, name, r2, px, py, reach, near)
    for rad = 0, r2 do for dx = -rad, rad do for dy = -rad, rad do
      if max(abs(dx), abs(dy)) == rad then
        local e = ent(name, tx + dx, ty + dy)
        local w = size(name)
        local fi, fj = floor((e.x - st.px) / L.PX), floor((e.y - st.py) / L.PY)
        local rx, ry = (e.x - st.px) % L.PX, (e.y - st.py) % L.PY
        local on_site = rx > 16 and rx < 26 and ry > 19 and ry < 32 and not st.frames[fi .. "," .. fj] and max(abs(e.x - st.hub.x), abs(e.y - st.hub.y)) < 170
        if not on_site and T.clear(floor(e.x - w / 2), floor(e.y - w / 2), w, w) and free(st, {e}) and (not px or (e.x - px) ^ 2 + (e.y - py) ^ 2 <= reach * reach)
          and (not near or max(abs(e.x - near.x), abs(e.y - near.y)) <= 48) then return e end
      end
    end end end
  end
  local n = max(1, math.ceil((best.d - 20) / 40))
  local px, py, prev = best.x, best.y, best.k
  -- wire anchor: the frame's trunk substation
  local wx, wy, wr = best.q.wx, best.q.wy, best.q.wr
  for s = 1, n do
    local f = min(1, s * 40 / best.d)
    local tx, ty = floor(best.x + (x - best.x) * f + 0.5), floor(best.y + (y - best.y) * f + 0.5)
    local port = spot(tx, ty, "roboport", 14, nil, nil, nil, {x = px, y = py})
    if not port then log_line{event = "outpost_port_gap", x = px, y = py}; break end
    px, py = port.x, port.y
    local ents = {port}
    claim(st, {port})
    local pole = spot(port.x + (wx < port.x and -3 or 3), port.y, "big-electric-pole", 0) or spot(port.x, port.y - 3, "big-electric-pole", 0) or spot(port.x, port.y + 3, "big-electric-pole", 0)
    -- wire from whichever planned pole or substation is nearest
    local src
    for _, g in ipairs(st.grid) do
      local d = ((pole.x - g.x) ^ 2 + (pole.y - g.y) ^ 2) ^ 0.5 - (g.r or 18)
      if not src or d < src.d then src = {d = d, x = g.x, y = g.y, r = g.r or 18} end
    end
    wx, wy, wr = src.x, src.y, src.r
    while (pole.x - wx) ^ 2 + (pole.y - wy) ^ 2 > wr * wr do
      local d = ((pole.x - wx) ^ 2 + (pole.y - wy) ^ 2) ^ 0.5
      local m
      for _, reach in ipairs{wr - 3, wr - 8, wr * 0.4} do
        local step = min(reach, d - 1) / d
        m = m or spot(floor(wx + (pole.x - wx) * step + 0.5), floor(wy + (pole.y - wy) * step + 0.5), "big-electric-pole", 9, wx, wy, wr)
        if m and (m.x - pole.x) ^ 2 + (m.y - pole.y) ^ 2 >= d * d - 1 then m = nil end
      end
      if not m then log_line{event = "outpost_power_gap", x = wx, y = wy, wr = wr}; break end
      claim(st, {m}); ents[#ents + 1] = m
      st.grid[#st.grid + 1] = {x = m.x, y = m.y, r = 32}
      wx, wy, wr = m.x, m.y, 32
    end
    st.grid[#st.grid + 1] = {x = pole.x, y = pole.y, r = 32}
    claim(st, {pole})
    ents[#ents + 1] = pole
    wx, wy, wr = pole.x, pole.y, 32
    local key = "out" .. (st.nout or 0); st.nout = (st.nout or 0) + 1
    st.posts[key] = {}
    st.ports[#st.ports + 1] = {x = port.x, y = port.y, k = key, wx = pole.x, wy = pole.y, wr = 32}
    add_unit(st, {kind = "frame", key = key, ents = ents, frame = prev})
    prev = key
  end
  return prev
end

-- Queue a pipe run (goal end first), extending robot coverage wherever the run leaves it.
local function lay_pipes(st, pipes, kind)
  local function port_for(e)
    local best
    for _, q in ipairs(st.ports) do
      local d = max(abs(q.x - e.x), abs(q.y - e.y))
      if d < 52 and (not best or d < best.d) then best = {d = d, k = q.k} end
    end
    return best and best.k
  end
  local part, key = {}, nil
  local function flush() if #part > 0 then add_unit(st, {kind = kind or "pipe", ents = part, frame = key}); part = {} end end
  for _, e in ipairs(pipes) do
    local k = port_for(e)
    if not k then outpost(st, e.x, e.y); k = port_for(e) end
    if k ~= key or #part >= 14 then flush() end
    key = k
    part[#part + 1] = e
  end
  flush()
  return key
end

local function cover(st, x, y)
  -- the superblock holding (x, y), or its nearest neighbour that can hold a roboport within reach
  local i, j = frame_at(st, x, y)
  local best
  for a = i - 1, i + 1 do for b = j - 1, j + 1 do
    local ox, oy = L.origin(st, a, b)
    local d = max(abs(ox + 21 - x), abs(oy + 27 - y))
    if d < 50 and L.frame(st, a, b) and (not best or d < best.d) then best = {d = d, i = a, j = b} end
  end end
  return best
end

local function wells(st)
  if st.wells then return st.wells end
  local all = nauvis().find_entities_filtered{name = "crude-oil", area = {{-T.R + 30, -T.R + 30}, {T.R - 30, T.R - 30}}}
  local best
  for _, w in pairs(all) do
    local group, sum = {}, 0
    for _, o in pairs(all) do
      if abs(o.position.x - w.position.x) < 24 and abs(o.position.y - w.position.y) < 24 then group[#group + 1] = {x = o.position.x, y = o.position.y, a = o.amount}; sum = sum + o.amount end
    end
    local d = abs(w.position.x - st.hub.x) + abs(w.position.y - st.hub.y)
    local v = d - min(sum / 3e5, 25) * 6
    if not best or v < best.v then best = {v = v, g = group} end
  end
  table.sort(best.g, function(a, b) return a.a > b.a end)
  st.wells = best.g
  return st.wells
end

local function reserve_oil(st)
    local w = wells(st)
    if not st.sites.craft then st.sites.craft = site_craft(st) end
    local best
    for _, g in ipairs(st.sites.craft) do
      local h = half(st, g.i, g.j, g.side)
      if g.side == 0 and not h.layout and rect_free(st, h.hx, h.oy + 11, 18, 11) and rect_free(st, h.hx, h.oy + 24, 18, 10) then
        local v = g.score + 0.25 * (abs(h.hx - w[1].x) + abs(h.oy - w[1].y))
        -- one fluid segment may span at most 320 tiles
        if max(abs(h.hx - w[1].x), abs(h.oy - w[1].y)) > 285 then v = v + 1000 end
        if not best or v < best.v then best = {v = v, h = h} end
      end
    end
    local h = best.h
    h.layout = "S"
    -- the whole strip is spoken for, except the open slot that lets water reach the sulfur plant
    claim_rect(st, h.hx + 5, h.oy + 11, 13, 23)
    claim_rect(st, h.hx, h.oy + 18, 5, 16)
    st.oil_site = h
end
local function add_oil(st)
  local o = st.oil
  if not o then
    local h, w = st.oil_site, wells(st)
    o = {h = h, refineries = 0, chem = 0, jacks = 0}
    st.oil = o
    ensure_frame(st, h.i, h.j)
    o.frame = fkey(h.i, h.j)
    local ents = F.oil_part(h.hx, h.oy, h.side, 1)
    claim(st, ents)
    local gx, gy = F.oil_entry(h.hx, h.oy, h.side)
    -- first well: route from whichever side of the pumpjack is cheapest
    local jack = ent("pumpjack", w[1].x, w[1].y)
    claim(st, {jack})
    local starts = {}
    for q = 1, 4 do local x, y, d = F.jack_out(w[1].x, w[1].y, q); starts[q] = {x, y, d, tag = q} end
    local mx, my = floor((w[1].x + gx) / 2), floor((w[1].y + gy) / 2)
    local pipes, tag = F.route(st, starts, gx, gy, true)
    if not pipes then log_line{event = "oil_route_failed"}; return nil end
    jack.d = F.DIR[tag]
    claim(st, pipes)
    log_line{event = "oil", x = h.hx, y = h.oy, well = w[1], pipes = #pipes, side = h.side}
    -- coverage along the pipe, then the pipe in robot-reachable pieces
    need_link(st, h.i, h.j, h.side, ents)
    add_unit(st, {kind = "refinery", ents = ents, frame = o.frame})
    o.refineries = 1
    o.field = lay_pipes(st, pipes)
    local first = {jack}
    for _, e in pairs(bridge(st, {ent("substation", w[1].x + 4, w[1].y)})) do first[#first + 1] = e end
    first[#first + 1] = ent("substation", w[1].x + 4.5, w[1].y + 0.5)
    o.jacks = 1
    o.joints, o.taps, o.gas = {}, {}, {}
    for _, e in ipairs(ents) do if e.n == "pipe" and e.y == h.oy + 17.5 then o.gas[#o.gas + 1] = e end end
    for _, e in ipairs(pipes) do if e.n == "pipe" and abs(e.x - h.hx) < 80 and abs(e.y - h.oy) < 80 then o.taps[#o.taps + 1] = {floor(e.x), floor(e.y)} end end
    for _, e in ipairs(ents) do if e.n == "pipe" and e.y < h.oy + 12 then o.taps[#o.taps + 1] = {floor(e.x), floor(e.y)} end end
    for _, e in ipairs(pipes) do if e.n == "pipe" and max(abs(e.x - jack.x), abs(e.y - jack.y)) < 30 then o.joints[#o.joints + 1] = {floor(e.x), floor(e.y)} end end
    return add_unit(st, {kind = "pumpjack", ents = first, frame = o.field})
  end
end
-- One more well, piped to the nearest plain pipe of the field.
local function add_jack(st)
  local o = st.oil
  if not o then return nil end
  local w = wells(st)
  while o.jacks < #w do
    o.jacks = o.jacks + 1
    local q = w[o.jacks]
    local jack = ent("pumpjack", q.x, q.y)
    if free(st, {jack}) then
      local ends = {}
      for _, j in ipairs(o.joints) do for d = 1, 4 do
        local x, y = j[1] + ({0, 1, 0, -1})[d], j[2] + ({-1, 0, 1, 0})[d]
        if not st.occ[x * 4096 + y] and T.clear(x, y, 1, 1) then ends[#ends + 1] = {x, y, abs(x - q.x) + abs(y - q.y)} end
      end end
      table.sort(ends, function(a, b) if a[3] ~= b[3] then return a[3] < b[3] end return a[1] * 4096 + a[2] < b[1] * 4096 + b[2] end)
      claim(st, {jack})
      for t = 1, min(3, #ends) do
        local starts = {}
        for d = 1, 4 do local x, y, h = F.jack_out(q.x, q.y, d); starts[d] = {x, y, h, tag = d} end
        local pipes, tag = F.route(st, starts, ends[t][1], ends[t][2], true)
        if pipes then
          jack.d = F.DIR[tag]
          claim(st, pipes)
          for _, e in ipairs(pipes) do if e.n == "pipe" then o.joints[#o.joints + 1] = {floor(e.x), floor(e.y)} end end
          local key = lay_pipes(st, pipes)
          local s
          for rad = 2, 7 do for dx = -rad, rad do for dy = -rad, rad do
            local c = ent("substation", floor(q.x) + dx, floor(q.y) + dy)
            if not s and max(abs(dx), abs(dy)) == rad and T.clear(c.x - 1, c.y - 1, 2, 2) and free(st, {c}) then s = c end
          end end end
          local e = {jack}
          for _, b in pairs(bridge(st, {s})) do e[#e + 1] = b end
          e[#e + 1] = s
          return add_unit(st, {kind = "jack", ents = e, frame = key})
        end
      end
    end
  end
end

local function add_plastic(st)
  local o = st.oil
  if not o then return nil end
  if o.half_chem then
    local hp = o.half_chem; o.half_chem = nil
    return add_unit(st, {kind = "plastic", craft = true, fixed = "plastic-bar", ents = hp.ents, pair = hp.pair, slot = 2, frame = o.frame})
  end
  local cols = {4, 3, 2, 1}
  if o.chem >= 4 then return nil end
  o.chem = o.chem + 1
  local p = F.chem_pair(o.h.hx, o.h.oy, o.h.side, cols[o.chem])
  local e = p.a; e[#e + 1] = p.req; e[#e + 1] = p.prov
  st.npairs = (st.npairs or 0) + 1
  claim(st, p.b)
  if o.refineries >= 3 then o.half_chem = {ents = p.b, pair = st.npairs} else (o.later or (function() o.later = {}; return o.later end)())[#o.later + 1] = {ents = p.b, pair = st.npairs} end
  return add_unit(st, {kind = "plastic", craft = true, fixed = "plastic-bar", ents = e, pair = st.npairs, slot = 1, frame = o.frame})
end

local function add_refinery(st)
  local o = st.oil
  if not o or o.refineries >= 5 or st.rocket then return nil end   -- no new basic refineries once advanced oil exists
  o.refineries = o.refineries + 1
  local part = F.oil_part(o.h.hx, o.h.oy, 0, o.refineries)
  local u = add_unit(st, {kind = "refinery", ents = part, frame = o.frame})
  for _, e in ipairs(part) do if e.n == "pipe" and (e.y == o.h.oy + 27.5 or e.x == o.h.hx + 15.5 and e.y > o.h.oy + 17) and e.x < o.h.hx + 16 then o.gas[#o.gas + 1] = e end end
  if o.refineries == 3 and o.later then
    -- the lower gas row now exists, so the lower halves of earlier plastic pairs can run
    for _, hp in ipairs(o.later) do add_unit(st, {kind = "plastic", craft = true, fixed = "plastic-bar", ents = hp.ents, pair = hp.pair, slot = 2, frame = o.frame}) end
    o.later = nil
  end
  return u
end

-- Route water from the nearest shore (or an existing water line) to tile (gx, gy).
local function add_water(st, gx, gy, frame)
  local starts = {}
  if st.water then
    -- branch from any earlier lonely end: water lines keep one open junction next to their goal
    for _, j in pairs(st.water) do for q = 1, 4 do starts[#starts + 1] = {j[1] + ({0, 1, 0, -1})[q], j[2] + ({-1, 0, 1, 0})[q], q} end end
  end
  local shore = F.shore(nauvis(), st, gx, gy)
  local pipes
  if st.water then
    for _, j in pairs(st.water) do st.fl[j[1] * 4096 + j[2]] = nil end
    pipes = F.route(st, starts, gx, gy)
  end
  local first
  if not pipes and shore then
    pipes = F.route(st, {{shore.x, shore.y, shore.q}}, gx, gy)
    first = shore.e
  end
  if not pipes then log_line{event = "water_route_failed", gx = gx, gy = gy, why = F.why, shore = shore or "none", goal_taken = st.occ[gx * 4096 + gy] or false, goal_clear = T.clear(gx, gy, 1, 1)}; return false end
  claim(st, pipes)
  st.water = st.water or {}
  st.water[#st.water + 1] = {gx, gy}
  log_line{event = "water", pipes = #pipes, gx = gx, gy = gy, shore = first and {first.x, first.y}}
  local last = lay_pipes(st, pipes)
  if first then
    claim(st, {first})
    local e = {first}
    local s
    for rad = 2, 8 do for dx = -rad, rad do for dy = -rad, rad do
      local c = ent("substation", floor(first.x) + dx, floor(first.y) + dy)
      if not s and max(abs(dx), abs(dy)) == rad and T.clear(c.x - 1, c.y - 1, 2, 2) and free(st, {c}) then s = c end
    end end end
    for _, b in pairs(bridge(st, {s})) do e[#e + 1] = b end
    e[#e + 1] = s
    add_unit(st, {kind = "waterpump", ents = e, frame = last})
  end
  return true
end

local function add_sulfur(st)
  local o = st.oil
  if not o or o.sulfur then return nil end
  o.sulfur = true
  local gx, gy, inlet = F.sulfur_water(o.h.hx, o.h.oy)
  claim(st, {inlet})
  local p = F.chem_pair(o.h.hx, o.h.oy, 0, 0)
  local e = p.a; e[#e + 1] = p.req; e[#e + 1] = p.prov; e[#e + 1] = inlet
  claim(st, e)
  st.fl[inlet.x * 4096 + inlet.y] = nil
  if not add_water(st, gx, gy, o.frame) then return nil end
  st.npairs = (st.npairs or 0) + 1
  return add_unit(st, {kind = "sulfur", craft = true, fixed = "sulfur", ents = e, pair = st.npairs, slot = 1, frame = o.frame})
end

-- Strips of coal-fed power cells, best first: near the hub, many columns, existing coverage.
local function site_power(st)
  local list = {}
  for i = floor((-T.R + 60 - st.px) / L.PX), floor((T.R - 60 - st.px) / L.PX) do
    for j = floor((-T.R + 60 - st.py) / L.PY), floor((T.R - 60 - st.py) / L.PY) do
      local ox, oy = L.origin(st, i, j)
      if T.ore("coal", ox, oy, 42, 45) > 60 and L.frame(st, i, j) then
        for side = 0, 1 do
          local hx = L.half_x(st, i, side)
          for _, r in pairs{0, 15, 30} do for _, up in pairs{true, false} do
            local cols = {}
            for k = 0, 5 do
              local c = side == 0 and 5 - k or k
              if c ~= 2 and not (r == 15 and c == 3) and L.power_cell(st, hx, oy, r, c, up) then cols[#cols + 1] = c end
            end
            local d = max(abs(hx + 9 - st.hub.x), abs(oy + r + 7 - st.hub.y))
            if #cols >= 3 and d < st.cfg.power_radius then
              list[#list + 1] = {i = i, j = j, side = side, hx = hx, oy = oy, r = r, up = up, cols = cols, score = d - 14 * #cols}
            end
          end end
        end
      end
    end
  end
  table.sort(list, function(a, b) if a.score ~= b.score then return a.score < b.score end return (a.i * 1e4 + a.j * 100 + a.side * 40 + a.r + (a.up and 0.5 or 0)) < (b.i * 1e4 + b.j * 100 + b.side * 40 + b.r + (b.up and 0.5 or 0)) end)
  return list
end

local function add_power_cell(st)
  local p = st.power
  if not p then
    st.sites.power = st.sites.power or site_power(st)
    local list = st.sites.power
    while list[1] and not p do
      local g = table.remove(list, 1)
      local h = half(st, g.i, g.j, g.side)
      local row = g.oy + g.r + L.power_water_row(g.up)
      local lane = g.side == 0 and g.hx + 18 or g.hx - 1
      if (g.held or fits(h, "M") and rect_free(st, g.hx, g.oy + g.r, 18, 7) and rect_free(st, g.hx, g.oy + g.r + 9, 18, 6))
        and not st.occ[lane * 4096 + row] and ensure_frame(st, g.i, g.j) then
        claim_rect(st, g.hx, g.oy + g.r, 18, 15)
        st.fl[(g.hx + (g.side == 0 and 17 or 0)) * 4096 + row] = nil
        if add_water(st, lane, row, fkey(g.i, g.j)) then
          h.layout = h.layout or "M"
          p = {g = g, n = 0, row = row, h = h, reach = g.side == 0 and g.hx + 18 or g.hx - 1}
        end
      end
    end
    if not p then return nil end
    st.power = p
  end
  local g = p.g
  p.n = p.n + 1
  local c = g.cols[p.n]
  local e = L.power_cell(st, g.hx, g.oy, g.r, c, g.up)
  -- plain pipes carry water across columns that hold no boiler
  local dir = g.side == 0 and -1 or 1
  local from, to = p.reach + dir, g.side == 0 and g.hx + 3 * c + 3 or g.hx + 3 * c - 1
  for x = from, to, dir do e[#e + 1] = ent("pipe", x + 0.5, p.row + 0.5) end
  p.reach = g.side == 0 and g.hx + 3 * c or g.hx + 3 * c + 2
  if p.n == 1 then need_link(st, g.i, g.j, g.side, e) end
  if p.n == 1 and g.r ~= 15 then e[#e + 1] = ent("substation", g.hx + 8, g.oy + g.r + 8 + (g.up and -1 or 1)) end
  local u = add_unit(st, {kind = "steam", ents = e, frame = fkey(g.i, g.j), direct = true})
  if p.n >= #g.cols then st.power = nil end
  return u
end

-- Nearest free strip of raw coal with at least `least` drills. Its tiles are claimed at once.
local function coal_strip(st, least, reach)
  local coal
  for i = floor((-T.R + 60 - st.px) / L.PX), floor((T.R - 60 - st.px) / L.PX) do
    for j = floor((-T.R + 60 - st.py) / L.PY), floor((T.R - 60 - st.py) / L.PY) do
      local _, oy = L.origin(st, i, j)
      if L.frame(st, i, j) then for side = 0, 1 do
        local hx = L.half_x(st, i, side)
        local lay = half(st, i, j, side).layout
        if T.ore("coal", hx, oy, 18, 45) > 40 and lay ~= "S" and lay ~= "C" then for _, r in ipairs{0, 15, 30} do
          -- drills and collector need rows 4..10; the link substation shares the middle strip
          if rect_free(st, hx, oy + r + 4, 18, r == 15 and 3 or 7) then
            local n = 0
            for c = 0, 5 do for q = 0, 1 do if L.mine_cell(st, "coal", hx, oy, r, c, q) then n = n + 1 end end end
            local d = max(abs(hx + 9 - st.hub.x), abs(oy + r + 7 - st.hub.y))
            if n >= least and d < reach and (not coal or d - 10 * n < coal.v) then coal = {v = d - 10 * n, i = i, j = j, side = side, hx = hx, oy = oy, r = r, n = n} end
          end
        end end
      end end
    end
  end
  if coal then
    claim_rect(st, coal.hx, coal.oy + coal.r + 4, 18, 7)
    local ch = half(st, coal.i, coal.j, coal.side); ch.layout = ch.layout or "M"
  end
  return coal
end

-- Belt-fed boiler block: a coal strip, a belt, twelve boilers. Ground for it is held from the start.
local function reserve_steam(st)
  st.blocks = {}
  if not st.sites.craft then st.sites.craft = site_craft(st) end
  for _ = 1, st.cfg.steam_blocks do
    local coal = coal_strip(st, 6, 200)
    if not coal then log_line{event = "steam_no_coal"}; break end
    local spot
    for _, g in ipairs(st.sites.craft) do
      local h = half(st, g.i, g.j, g.side)
      if g.side == 0 and not h.layout and rect_free(st, h.hx, h.oy + 9, 18, 13) and rect_free(st, h.hx, h.oy + 24, 18, 12)
        and rect_free(st, h.hx + 18, h.oy + 19, 1, 6) and rect_free(st, h.hx - 2, h.oy + 22, 2, 1)
        and rect_free(st, h.hx + 19, h.oy + 10, 2, 2) and rect_free(st, h.hx - 2, h.oy + 10, 2, 2) then
        local v = abs(h.hx - coal.hx) + abs(h.oy + 22 - coal.oy - coal.r) + 0.3 * g.score
        if not spot or v < spot.v then spot = {v = v, h = h} end
      end
    end
    if not spot then log_line{event = "steam_no_ground", coal = coal}; break end
    claim_rect(st, spot.h.hx, spot.h.oy + 9, 18, 27)
    claim_rect(st, spot.h.hx + 18, spot.h.oy + 20, 1, 5)
    claim_rect(st, spot.h.hx + 19, spot.h.oy + 10, 2, 2); claim_rect(st, spot.h.hx - 2, spot.h.oy + 10, 2, 2)
    spot.h.layout = "S"
    st.blocks[#st.blocks + 1] = {coal = coal, h = spot.h, n = 0}
    log_line{event = "steam_block", coal = coal, x = spot.h.hx, y = spot.h.oy + 9}
  end
end

local function open_block(st, b)
  local c, h = b.coal, b.h
  if not ensure_frame(st, c.i, c.j) or not ensure_frame(st, h.i, h.j) then return false end
  local dir = h.hx > c.hx and 1 or -1
  local sx = dir == 1 and c.hx + 18 or c.hx - 1
  local route = F.route_belt(st, sx, c.oy + c.r + 7, dir == 1 and 2 or 4, h.hx - 1, h.oy + 22, 2)
  if not route then log_line{event = "coal_route_failed"}; return false end
  claim(st, route)
  local link = {}
  for y = 20, 24 do link[#link + 1] = ent("pipe", h.hx + 18.5, h.oy + y + 0.5) end
  claim(st, link)
  st.fl[(h.hx + 18) * 4096 + h.oy + 20] = nil
  if not add_water(st, h.hx + 18, h.oy + 19, fkey(h.i, h.j)) then return false end
  add_unit(st, {kind = "pipe", ents = link, frame = fkey(h.i, h.j)})
  local strip = B.mine_half(st, "coal", c.hx, c.oy, c.r, dir)
  need_link(st, c.i, c.j, c.side, strip[1].ents)
  for _, u in ipairs(strip) do u.kind = u.kind == "bandmine" and "coalbelt" or u.kind; u.frame = fkey(c.i, c.j); add_unit(st, u) end
  lay_pipes(st, route, "band")
  local e = B.boiler_belt(h.hx, h.oy + 22)
  need_link(st, h.i, h.j, 0, e)
  -- the upper engines stand one tile beyond the link substation's reach
  e[#e + 1] = ent("substation", h.hx + 20, h.oy + 11)
  e[#e + 1] = ent("substation", h.hx - 1, h.oy + 11)
  add_unit(st, {kind = "band", ents = e, frame = fkey(h.i, h.j)})
  b.open = true
  log_line{event = "steam_open", belts = #route}
  return true
end

local function add_block_cell(st)
  for _, b in ipairs(st.blocks) do
    if not b.dead and b.n < 12 and b.n < math.ceil(b.coal.n * 0.65 / 0.45) then
      if not b.open and not open_block(st, b) then b.dead = true
      else
        local c, s = 5 - floor(b.n / 2), b.n % 2
        b.n = b.n + 1
        local e = L.steam_cell(b.h.hx, b.h.oy, c, s)
        return add_unit(st, {kind = "steam", ents = e, frame = fkey(b.h.i, b.h.j), direct = true})
      end
    end
  end
end

local add_steam
function add_steam(st)
  if not st.steam then
    -- cheapest first: self-fed cells, then belt-fed blocks, robots only as a last resort
    local u = add_power_cell(st) or add_block_cell(st)
    if u then return u end
  end
  local w = st.steam
  if not w then
    if not st.sites.craft then st.sites.craft = site_craft(st) end
    -- boilers fed from chests belong next to coal: hauling it across the base would take most of the robots
    st.sites.coal = st.sites.coal or site_mines(st, "coal")
    local near = {}
    for _, g in ipairs(st.sites.craft) do
      local d = 1e9
      for q = 1, min(4, #st.sites.coal) do
        local c = st.sites.coal[q]
        d = min(d, max(abs(L.half_x(st, c.i, c.side) - L.half_x(st, g.i, g.side)), abs(c.j - g.j) * L.PY) + 0.3 * c.score)
      end
      near[#near + 1] = {i = g.i, j = g.j, side = g.side, v = d + (st.frames[fkey(g.i, g.j)] and 0 or 15)}
    end
    table.sort(near, function(a, b) if a.v ~= b.v then return a.v < b.v end return a.i * 1000 + a.j * 10 + a.side < b.i * 1000 + b.j * 10 + b.side end)
    for _, g in ipairs(near) do
      local h = half(st, g.i, g.j, g.side)
      if g.side == 0 and not h.layout and rect_free(st, h.hx, h.oy + 9, 18, 13) and rect_free(st, h.hx, h.oy + 24, 18, 12)
        and rect_free(st, h.hx + 18, h.oy + 19, 1, 6) and ensure_frame(st, g.i, g.j) then
        h.layout = "S"
        w = {h = h, n = 0, frame = fkey(g.i, g.j)}
        break
      end
    end
    if not w then return nil end
    claim_rect(st, w.h.hx, w.h.oy + 9, 18, 27)
    st.steam = w
    local link = {}
    for y = 20, 24 do link[#link + 1] = ent("pipe", w.h.hx + 18.5, w.h.oy + y + 0.5) end
    claim(st, link)
    for c = 0, 5 do for s = 0, 1 do local e, r = L.steam_cell(w.h.hx, w.h.oy, c, s); claim(st, e); claim(st, {r}) end end
    st.fl[(w.h.hx + 18) * 4096 + w.h.oy + 20] = nil
    if not add_water(st, w.h.hx + 18, w.h.oy + 19, w.frame) then return nil end
    add_unit(st, {kind = "pipe", ents = link, frame = w.frame})
  end
  if w.n >= 12 then st.steam = nil; return add_steam(st) end
  local c, s = 5 - floor(w.n / 2), w.n % 2
  w.n = w.n + 1
  local e, r = L.steam_cell(w.h.hx, w.h.oy, c, s)
  if s == 0 then e[#e + 1] = r end
  need_link(st, w.h.i, w.h.j, w.h.side, e)
  -- the outer engines need their own supply area
  if w.n == 1 then e[#e + 1] = ent("substation", w.h.hx + 12, w.h.oy + 22) elseif w.n == 11 then e[#e + 1] = ent("substation", w.h.hx + 6, w.h.oy + 22) end
  st.chest_steam = (st.chest_steam or 0) + 1
  return add_unit(st, {kind = "steam", ents = e, frame = w.frame, chestpos = {r.x, r.y}, shared = s == 1})
end

local ADD = {craft = function(st) return add_craft(st) end, coal = function(st) return add_mine(st, "coal") end, oil = add_oil, jack = add_jack, plastic = add_plastic,
  steam = add_steam, sulfur = add_sulfur, refinery = add_refinery,
  gear = function(st) return add_craft(st, {kind = "gear", fixed = "iron-gear-wheel"}) end}
-- Dedicated lines: kind -> product, and the feeder machine that inserts straight into it.
local LINES = {
  gear = {"iron-gear-wheel"}, circuit = {"electronic-circuit", "copper-cable"}, advanced = {"advanced-circuit", "copper-cable"},
  red = {"automation-science-pack", "iron-gear-wheel"}, green = {"logistic-science-pack", "transport-belt"},
  blue = {"chemical-science-pack", "engine-unit"}, purple = {"production-science-pack", "rail"},
  module = {"productivity-module"}, furnace = {"electric-furnace"}, inserter = {"inserter"}, pipe = {"pipe"}, stick = {"iron-stick"}, lds = {"low-density-structure"}, engine = {"engine-unit"},
}
local function line_inputs(line)
  local out, r = {}, prototypes.recipe[line[1]]
  for _, g in pairs(r.ingredients) do
    if g.name == line[2] then
      local fr = prototypes.recipe[line[2]]
      for _, f in pairs(fr.ingredients) do out[f.name] = (out[f.name] or 0) + f.amount * g.amount / fr.products[1].amount end
    else out[g.name] = (out[g.name] or 0) + g.amount end
  end
  return out
end
for kind, line in pairs(LINES) do
  ADD[kind] = function(st)
    if line[2] then return add_craft(st, {kind = kind, pairkind = line[1], feeder = line[2], inputs = line_inputs(line)}) end
    return add_craft(st, {kind = kind, fixed = line[1], inputs = line_inputs(line)})
  end
end
ADD.lab = function(st)
  local i = {}; for _, k in pairs(st.cfg.packs) do i[k] = 1 end
  return add_craft(st, {kind = "lab", lab = true, inputs = i})
end
local plain_coal = ADD.coal
ADD.coal = function(st)
  local q = st.coal_hold
  while q and q.next < 12 do
    local c, side = floor(q.next / 2), q.next % 2
    q.next = q.next + 1
    local e = L.mine_cell(st, "coal", q.hx, q.oy, q.r, c, side)
    if e then
      if not ensure_frame(st, q.i, q.j) then st.coal_hold = nil; break end
      local chest = e.chest; e.chest = nil
      q.chests = q.chests or {}
      if not q.chests[c] then q.chests[c] = true; e[#e + 1] = chest end
      sub_for(st, half(st, q.i, q.j, q.side), "M", q.r, e)
      return add_unit(st, {kind = "coal", ents = e, frame = fkey(q.i, q.j)})
    end
  end
  return plain_coal(st)
end
-- Two productivity modules for the most valuable machine that has none.
ADD.mods = function(st)
  local best
  for i, q in pairs(st.modable) do if q.e.valid and (not best or q.worth > st.modable[best].worth) then best = i end end
  if not best then return nil end
  local q = table.remove(st.modable, best)
  local u = add_unit(st, {kind = "mods", ents = {}, target = q.e})
  u.bom = {["productivity-module"] = 2}
  return u
end
for _, k in pairs{"iron", "copper", "brick", "steel", "stone", "ore"} do ADD[k] = function(st) return add_mine(st, k) end end

---------------------------------------------------------------- belt band
-- Pick the band and its iron strip once, at the start, and keep every other builder off them.
local function reserve_band(st)
  local b = st.cfg.band_halves > 0 and B.site(st, st.cfg.band_halves)
  if not b then log_line{event = "no_band"}; return end
  for _, h in ipairs(b.halves) do claim_rect(st, h.hx, b.oy + b.r, 18, 15); half(st, h[1], b.j, h[2]).layout = "B" end
  local ex = b.dir == 1 and b.halves[3].hx - 1 or b.halves[3].hx + 18
  local ey = b.oy + b.r + 6
  local best
  for i = floor((-T.R + 60 - st.px) / L.PX), floor((T.R - 60 - st.px) / L.PX) do
    for j = floor((-T.R + 60 - st.py) / L.PY), floor((T.R - 60 - st.py) / L.PY) do
      local _, oy = L.origin(st, i, j)
      if L.frame(st, i, j) then for side = 0, 1 do
        local hx = L.half_x(st, i, side)
        if T.ore("iron-ore", hx, oy, 18, 45) > 60 and not half(st, i, j, side).layout then
          for _, r in ipairs{0, 30} do
            local n = 0
            for c = 0, 5 do for s = 0, 1 do if L.mine_cell(st, "iron", hx, oy, r, c, s) then n = n + 1 end end end
            local d = abs(hx + 9 - ex) + abs(oy + r + 7 - ey)
            if n >= 7 and rect_free(st, hx, oy + r, 18, 15) and (not best or d - 8 * n < best.v) then best = {v = d - 8 * n, i = i, j = j, side = side, hx = hx, oy = oy, r = r, n = n} end
          end
        end
      end end
    end
  end
  if not best then log_line{event = "no_band_iron"}; return end
  claim_rect(st, best.hx, best.oy + best.r, 18, 15)
  half(st, best.i, best.j, best.side).layout = "M"
  st.band_site = {b = b, iron = best}
  local tap = B.tap(st, b)
  if tap then claim(st, tap) end
  log_line{event = "band", x = b.halves[3].hx, y = b.oy + b.r, dir = b.dir, copper = b.cells, iron = best}
end

local function queue_stage(st, list, j)
  local last
  for _, u in ipairs(list) do
    ensure_frame(st, u.col, j)
    if u.side then need_link(st, u.col, j, u.side, u.ents) end
    u.frame = fkey(u.col, j)
    if u.adv then st.planned.advanced = (st.planned.advanced or 0) + u.adv end
    last = add_unit(st, u)
  end
  return last
end
local function add_band(st)
  if st.band then
    local list = table.remove(st.band.stages, 1)
    return list and queue_stage(st, list, st.band.j)
  end
  local q = st.band_site
  if not q then return nil end
  local b, ir = q.b, q.iron
  local stages, gx, gy, gd = B.plan(st, b, "assembling-machine-2")
  local idir = ir.side == 0 and 1 or -1      -- the iron strip drains towards its aisle
  local iron = B.mine_half(st, "iron", ir.hx, ir.oy, ir.r, idir)
  local sx = idir == 1 and ir.hx + 18 or ir.hx - 1
  local route = F.route_belt(st, sx, ir.oy + ir.r + 7, idir == 1 and 2 or 4, gx, gy, gd)
  log_line{event = "band_route", belts = route and #route or "failed", from = {sx, ir.oy + ir.r + 7}, to = {gx, gy}}
  if not route or not ensure_frame(st, ir.i, ir.j) then return nil end
  for _, h in ipairs(b.halves) do if not ensure_frame(st, h[1], b.j) then log_line{event = "band_frame_failed", i = h[1], j = b.j}; return nil end end
  st.band_site = nil
  claim(st, route)
  st.band = {stages = stages, j = b.j}
  lay_pipes(st, route, "band")
  need_link(st, ir.i, ir.j, ir.side, iron[1].ents)
  for _, u in ipairs(iron) do u.frame = fkey(ir.i, ir.j); add_unit(st, u) end
  return queue_stage(st, table.remove(stages, 1), b.j)
end
ADD.band = add_band

---------------------------------------------------------------- space
local K = {half = half, rect_free = rect_free, claim_rect = claim_rect, claim = claim, ensure_frame = ensure_frame, need_link = need_link,
  add_unit = add_unit, lay_pipes = lay_pipes, add_water = add_water, log = log_line}
ADD.works = function(st) if st.rocket or not st.oil then return nil end; return Rocket.start(st, K) and st.units[#st.units] or nil end
ADD.silo = function(st) return not st.silo_planned and Rocket.silo(st, K) or nil end

---------------------------------------------------------------- director
local STEAM_MW, COAL_PER_STEAM = 1.8, 0.45
-- Queue generation (and the coal it burns) ahead of the load that will need it.
-- A drained drill no longer counts, so the director replaces it.
local MINES = {iron = true, copper = true, steel = true, brick = true, stone = true, coal = true}
local function retire_mines(st)
  local empty = defines.entity_status.no_minable_resources
  -- Coal drills that feed a boiler or a boiler belt take generation with them when they run dry.
  local function lose_steam(n)
    st.planned.steam = st.planned.steam - n
    st.built.steam = st.built.steam - n
    st.retired.steam = (st.retired.steam or 0) + n
    st.nosite.steam = nil
  end
  for _, u in pairs(st.units) do
    if u.done and not u.retired and (u.kind == "coalbelt" or u.kind == "steam" and u.direct) then
      for _, e in pairs(u.ents) do
        if e.n == "electric-mining-drill" and e.e and e.e.valid and e.e.status == empty then
          u.retired = true
          if u.kind == "steam" then lose_steam(1)
          else
            -- one belt drill carries about 1.4 boilers
            st.belt_loss = (st.belt_loss or 0) + 0.65 / COAL_PER_STEAM
            while st.belt_loss >= 1 do st.belt_loss = st.belt_loss - 1; lose_steam(1) end
          end
          break
        end
      end
    end
  end
  for _, u in pairs(st.units) do
    if u.done and not u.retired and MINES[u.kind] then
      local d = u.ents[1].e
      if d and d.valid and d.status == empty then
        u.retired = true
        st.planned[u.kind] = st.planned[u.kind] - 1
        st.retired[u.kind] = (st.retired[u.kind] or 0) + 1
      end
    end
  end
end
local function balance_power(st)
  st.load = st.cfg.robot_mw + (st.planned_mw or 0)
  st.supply = 10 + STEAM_MW * (st.planned.steam or 0)
  if st.load <= st.supply * st.cfg.power_margin then return end
  local coal_units = 0
  if (st.chest_steam or 0) > 0 then coal_units = math.ceil(((st.chest_steam + 1) * COAL_PER_STEAM + (st.plastic_coal or 0)) / 0.65) end
  if not st.miles.advanced then
    -- every quarry costs a chest, and chests need advanced circuits
    coal_units = min(coal_units, 2)
  end
  for _, k in pairs{"steam", "coal"} do
    local want = k == "steam" and (st.planned.steam or 0) + 1 or coal_units
    while (st.planned[k] or 0) < want and not st.nosite[k] do
      if not ADD[k](st) then st.nosite[k] = true; log_line{event = "no_site", kind = k}; break end
      st.planned[k] = (st.planned[k] or 0) + 1
    end
  end
end
-- Machines of each kind needed for one unit per second of every pack, from the recipe graph.
local function per_unit(st)
  if st.unit_need then return st.unit_need end
  local rate, gas = {}, 0
  local RAWS = {["iron-plate"] = "iron", ["copper-plate"] = "copper", ["steel-plate"] = "steel", ["stone-brick"] = "brick", stone = "stone"}
  local feeder = {}
  for _, l in pairs(LINES) do if l[2] then feeder[l[1]] = l[2] end end
  local function walk(item, q, inline)
    if not inline then rate[item] = (rate[item] or 0) + q end
    if RAWS[item] or item == "coal" then return end
    local r = prototypes.recipe[item]
    for _, g in pairs(r.ingredients) do
      local a = g.amount * q / r.products[1].amount
      -- a feeder's output never leaves its pair, so it adds no standalone demand
      if g.name == "petroleum-gas" then gas = gas + a elseif g.type == "item" then walk(g.name, a, feeder[item] == g.name) end
    end
  end
  for _, k in pairs(st.cfg.packs) do walk(k, 1) end
  local drill = 0.5 * (1 + force().mining_drill_productivity_bonus)
  local n = {sulfur = 1, iron = rate["iron-plate"] / 0.625, copper = rate["copper-plate"] / 0.625, steel = rate["steel-plate"] / 0.125, brick = rate["stone-brick"] / 0.3125,
    stone = rate.stone / drill, coal = rate.coal / drill, plastic = rate["plastic-bar"] / 2, refinery = gas / 9, jack = gas / 9 * 20 / st.cfg.crude_per_jack, lab = 60 / (1 + force().laboratory_speed_modifier)}
  local speed = prototypes.entity[st.cfg.machine_late].get_crafting_speed()
  for kind, l in pairs(LINES) do
    local r = prototypes.recipe[l[1]]
    local out = speed / r.energy
    if l[2] then
      local fr = prototypes.recipe[l[2]]
      for _, g in pairs(r.ingredients) do if g.name == l[2] then out = min(out, speed / fr.energy * fr.products[1].amount / g.amount) end end
    end
    n[kind] = (rate[l[1]] or 0) / (out * r.products[1].amount)
  end
  -- feeders supply their own consumer directly, so standalone gear demand excludes red science
  st.unit_need = n
  log_line{event = "per_unit", need = n, rate = rate}
  return n
end

-- Book one more of `kind`, first booking whatever it cannot work without.
local NEEDS = {oil = {"brick", "coal", "craft"}, plastic = {"oil", "coal"}, refinery = {"oil"}, works = {"advanced", "sulfur"}, jack = {"oil"}, sulfur = {"oil"}, advanced = {"plastic"}, band = {"advanced"},
  red = {"lab"}, green = {"lab"}, blue = {"sulfur", "lab"}, purple = {"module", "stick", "lab"}, module = {"advanced"}, furnace = {"advanced", "brick"}}
local ROAD = {brick = true, coal = true, oil = true, plastic = true, steel = true, iron = true, copper = true, gear = true, craft = true}
local book
function book(st, kind)
  for _, k in ipairs(NEEDS[kind] or {}) do
    if (st.planned[k] or 0) == 0 and not st.nosite[k] then
      if not book(st, k) then return false end
    end
  end
  -- the first of each of these, with every frame and pipe it drags along, is the road to advanced circuits
  local outer = st.vital_now
  st.vital_now = outer or (ROAD[kind] and (st.planned[kind] or 0) == 0) or nil
  local ok = ADD[kind](st)
  st.vital_now = outer
  if not ok then
    -- a missing dependency is temporary; an exhausted map is not
    st.nosite[kind] = true
    log_line{event = "no_site", kind = kind}
    return false
  end
  st.planned[kind] = (st.planned[kind] or 0) + 1
  balance_power(st)
  return true
end

-- Grow the factory in balanced steps: each rung adds upstream capacity before the machines that use it.
local function climb(st, room)
  local n = per_unit(st)
  for _, s in ipairs(st.cfg.ladder) do
    if st.cfg.mods and s >= st.cfg.mods_rung then
      while room > 0 and #st.modable > 0 and (st.built.module or 0) > 0 do
        if not ADD.mods(st) then break end
        st.planned.mods = (st.planned.mods or 0) + 1
        room = room - 1
      end
    end
    for _, kind in ipairs(st.cfg.flow) do
      local target = math.ceil(s * n[kind] * (st.cfg.boost[kind] or 1) - 0.05)
      if kind == "plastic" then st.plastic_coal = s * n.coal * 0.65
      elseif kind == "coal" then target = target + math.ceil((st.chest_steam or 0) * COAL_PER_STEAM / 0.65) end
      while room > 0 and (st.planned[kind] or 0) < target and not st.nosite[kind] do
        local before = #st.queue
        if not book(st, kind) then break end
        room = room - (#st.queue - before)
      end
      if room <= 0 then st.rung = s; return end
      st.rung = s + 0.001
    end
  end
end

local function direct(st)
  local t = game.tick - st.t0
  st.growing = #st.queue > 0 and (st.rung or 0) <= st.cfg.invest_rung and t < st.cfg.invest_ticks
  -- afterwards expansion keeps a share of steel and circuits by pausing packs for part of every minute
  if not st.growing and #st.queue > 0 and t < st.cfg.grow_until then st.growing = (t % 3600) < st.cfg.growth_share * 3600 end
  local room = st.cfg.window_units - #st.queue
  for _, o in ipairs(st.cfg.order) do
    local kind, target = o[1], o[2]
    while room > 0 and (st.planned[kind] or 0) < target do
      local before = #st.queue
      if st.nosite[kind] or not book(st, kind) then break end
      room = room - (#st.queue - before)
    end
    if room <= 0 then return end
  end
  -- Once labs are working, rocket infrastructure can compete for construction slots.
  local works_ready = st.cfg.continuous and st.miles.research
  if works_ready or st.miles.mp4 or st.cfg.rocket_only then
    for _, o in ipairs(st.cfg.rocket_order) do
      while (st.planned[o[1]] or 0) < o[2] and room > 0 and not st.nosite[o[1]] do
        local before = #st.queue
        if not book(st, o[1]) then break end
        room = room - (#st.queue - before)
      end
      if room <= 0 then return end
    end
    if not st.cfg.continuous then return end
  end
  climb(st, room)
end

local function network() return nauvis().find_logistic_network_by_position(storage.F.base_port, "player") end

-- First tick each milestone is met, measured from native production and research state.
local function milestones(st)
  local stats = force().get_item_production_statistics("nauvis")
  local function hit(name) if not st.miles[name] then st.miles[name] = game.tick - st.t0; log_line{event = "milestone", name = name} end end
  for name, item in pairs{plastic = "plastic-bar", advanced = "advanced-circuit", red = "automation-science-pack", green = "logistic-science-pack",
    blue = "chemical-science-pack", purple = "production-science-pack", steel = "steel-plate"} do
    if not st.miles[name] then
      st.base[item] = st.base[item] or stats.get_input_count(item)
      if stats.get_input_count(item) > st.base[item] then hit(name) end
    end
  end
  if force().research_progress > 0 and force().current_research then hit("research") end
  if force().technologies[st.cfg.research].level > st.level0 then hit(st.level0 == 4 and "mp4" or "level_" .. st.level0 .. "_done") end
end

-- Generation the fuel can sustain: self-fed cells count in full, chest-fed boilers only up to the coal mined for them.
function generation(st)
  local direct = (st.built.steam or 0) - (st.built_chest_steam or 0)
  local coal = max(0, (st.built.coal or 0) * 0.65 - (st.plastic_coal or 0))
  return 10 + STEAM_MW * direct + min(STEAM_MW * (st.built_chest_steam or 0), coal * 4)
end
local function unit_mw(u) local w = 0; for n, q in pairs(u.bom) do w = w + (MW[n] or 0) * q end return w end
local function plan(st)
  st.held = 0
  local net = network()
  if not net then return end
  milestones(st)
  Rocket.tick(st, K)
  Rocket.changeover(st, K)
  if st.cfg.continuous then Continuous.tick(st, force(), game.tick - st.t0, log_line) end
  if game.tick % 1800 < st.cfg.plan_every then retire_mines(st) end
  track(st)
  MRP.refresh(st)
  MRP.tend(st)
  direct(st)
  local stock = {}
  for _, c in pairs(net.get_contents()) do if c.quality == "normal" then stock[c.name] = c.count end end
  st.stock_seen = stock
  local free_stock = {}
  for k, v in pairs(stock) do free_stock[k] = max(0, v - (st.ghosted[k] or 0) - (st.pending[k] or 0)) end
  local needs, keep = {}, {}
  -- Until advanced circuits exist, chests and substations cannot be replaced. Keep back what the shortest path to
  -- them still needs: brick and coal for the oil strip, then the plastic plant itself.
  local hold = {}
  if not st.miles.advanced then
    local function open(kind) return (st.placed[kind] or 0) == 0 end
    hold["passive-provider-chest"] = (open("brick") and 1 or 0) + (open("coal") and 1 or 0) + (open("plastic") and 1 or 0)
    hold["requester-chest"] = open("plastic") and 1 or 0
    hold.substation = (open("pumpjack") and st.cfg.hold_subs or 2) + (open("coal") and 2 or 0) + (open("brick") and 2 or 0)
    hold.roboport = open("pumpjack") and st.cfg.hold_ports or 0
  end
  for _, id in ipairs(st.queue) do
    local u = st.units[id]
    local ready = not u.frame or (st.frames[u.frame] or st.posts[u.frame]).active
    if u.kind == "frame" and not u.frame and st.last_frame and not st.units[st.last_frame].done then ready = false end
    local ok = true
    local vital = u.vital
    for n, q in pairs(u.bom) do if (free_stock[n] or 0) - (vital and 0 or hold[n] or 0) < q then ok = false; break end end
    -- never energise more than the running generators can carry
    local mw = unit_mw(u)
    if mw > 0.2 and u.kind ~= "steam" and u.kind ~= "coalbelt" and u.kind ~= "waterpump" and u.kind ~= "coal" and u.kind ~= "frame"
      and st.live_mw + mw > generation(st) * st.cfg.power_ceiling then ready = false; st.held = (st.held or 0) + 1 end
    if ok and ready then
      st.live_mw = st.live_mw + mw
      st.placed[u.kind] = (st.placed[u.kind] or 0) + 1
      place(st, u)
      if u.kind == "frame" and not u.frame then st.last_frame = u.id end
      for n, q in pairs(u.bom) do free_stock[n] = free_stock[n] - q end
    else
      keep[#keep + 1] = id
      local group = {}
      for n, q in pairs(u.bom) do
        local have = min(max(0, (free_stock[n] or 0) - (vital and 0 or hold[n] or 0)), q)
        if have > 0 then free_stock[n] = free_stock[n] - have end
        if q > have then group[#group + 1] = {n, q - have} end
      end
      if #group > 0 then needs[#needs + 1] = group end
    end
  end
  st.queue = keep
  MRP.plan(st, needs, free_stock)
  -- loose rocks supply the first stone, long before a quarry pays off
  if st.short and (st.short.stone or 0) > 0 and (st.built.stone or 0) == 0 and game.tick > (st.rock_t or 0) then
    st.rock_t = game.tick + 900
    local n = 0
    for _, q in ipairs(st.ports) do
      for _, r in pairs(nauvis().find_entities_filtered{type = "simple-entity", position = {q.x, q.y}, radius = 50}) do
        if n < 4 and not r.to_be_deconstructed() and r.prototype.mineable_properties.minable and r.order_deconstruction(force()) then n = n + 1 end
      end
    end
  end
end

local function report(st)
  local net = network()
  local stats = force().get_item_production_statistics("nauvis")
  local made = {}
  for _, n in pairs{"iron-plate", "copper-plate", "steel-plate", "stone-brick", "coal", "plastic-bar", "electronic-circuit", "advanced-circuit",
    "automation-science-pack", "logistic-science-pack", "chemical-science-pack", "production-science-pack"} do 
    st.base[n] = st.base[n] or stats.get_input_count(n)
    made[n] = stats.get_input_count(n) - st.base[n]
  end
  local stock = {}
  for _, n in pairs{"iron-plate", "copper-plate", "steel-plate", "stone-brick", "electronic-circuit", "electric-mining-drill", "inserter", "electric-furnace", "iron-gear-wheel"} do stock[n] = (st.stock_seen or {})[n] end
  local tech = (st.cfg.continuous and force().current_research) or force().technologies[st.cfg.research]
  -- measured network flow over the last minute, MW
  local flow = {}
  local pole = nauvis().find_entities_filtered{name = "substation", force = "player", limit = 1}[1]
  if pole then
    local es = pole.electric_network_statistics
    for side, cat in pairs{use = "input", gen = "output"} do
      local t = {}
      for n in pairs(es[cat .. "_counts"]) do
        local w = es.get_flow_count{name = n, category = cat, precision_index = defines.flow_precision_index.one_minute, count = false} * 60 / 1e6
        if w > 0.3 then t[type(n) == "string" and n or tostring(n)] = floor(w * 10) / 10 end
      end
      flow[side] = t
    end
  end
  local tanks = {}
  for _, v in pairs(st.valves) do if v.tank.valid and v.pump.valid then
    tanks[v.fluid] = {level = floor(v.tank.get_fluid_count(v.fluid)), cracking = not v.pump.get_or_create_control_behavior().disabled}
  end end
  log_line{event = "report", tanks = tanks, retired = st.retired, rung = st.rung, flow = flow, technology = st.cfg.continuous and tech.name or nil, research = {tech.level, force().research_progress}, rate = st.rate, built = st.built, planned = st.planned, queue = #st.queue, active = #st.active, idle = st.idle, made = made, stock = stock,
    short = st.short, waiting = st.why, held = st.held, load = st.live_mw, supply = generation(st), robots = net and {net.all_construction_robots, net.all_logistic_robots}, stuck = st.stuck, ghosted = st.ghosted, power = st.eei.valid and st.eei.energy / 5e8,
    bots = net and {net.available_construction_robots, net.available_logistic_robots}}
end

local function inspect()
  local out = {}
  for _, e in pairs(nauvis().find_entities_filtered{force = "player", type = {"mining-drill", "assembling-machine", "boiler", "generator", "offshore-pump", "lab", "furnace"}}) do
    local n
    for k, v in pairs(defines.entity_status) do if v == e.status then n = k end end
    local r = (e.type == "assembling-machine") and e.get_recipe()
    local fl = {}
    for i = 1, e.fluids_count do local f = e.get_fluid(i); fl[#fl + 1] = f and (f.name .. ":" .. floor(f.amount)) or "-" end
    local key = e.name .. "|" .. (r and r.name or "") .. "|" .. tostring(n) .. (#fl > 0 and "|" .. table.concat(fl, ",") or "")
    out[key] = (out[key] or 0) + 1
  end
  return out
end

-- What the logistic robots are doing: cargo, load size and trip length.
local function traffic()
  local out, idle = {}, 0
  for _, r in pairs(nauvis().find_entities_filtered{name = "logistic-robot", force = "player"}) do
    local q = r.robot_order_queue
    local inv = r.get_inventory(defines.inventory.robot_cargo)
    local c = inv and inv[1].valid_for_read and inv[1]
    local o = q and q[1]
    if o then
      local item = c and c.name or (o.target_item and (o.target_item.name.name or o.target_item.name)) or "?"
      local tgt = o.target and o.target.valid and o.target.name or "none"
      local names = {}
      for k, v in pairs(defines.robot_order_type) do names[v] = k end
      local key = tostring(names[o.type]) .. " " .. tostring(item) .. " " .. (c and "loaded" or "empty") .. " -> " .. tgt
      local t = out[key] or {n = 0, q = 0, d = 0}; out[key] = t
      t.n = t.n + 1; t.q = t.q + (c and c.count or o.target_count or 0)
      if o.target and o.target.valid then t.d = t.d + ((o.target.position.x - r.position.x) ^ 2 + (o.target.position.y - r.position.y) ^ 2) ^ 0.5 end
    else idle = idle + 1 end
  end
  return out, idle
end

local function crew(st)
  local out = {}
  for i, p in pairs(st.pairs) do for s = 1, 2 do local c = p.req and p[s]; if c then
    local st_name
    for k, v in pairs(defines.entity_status) do if v == c.m.status then st_name = k end end
    local r = {}
    for _, x in pairs(p.req.get_inventory(1).get_contents()) do r[x.name] = x.count end
    local a = {}
    for _, x in pairs(c.m.get_inventory(defines.inventory.crafter_input).get_contents()) do a[x.name] = x.count end
    out[#out + 1] = {i, s, c.recipe, c.job and (c.job.n .. "/" .. (c.m.products_finished - c.job.f0) .. " age " .. game.tick - c.job.t) or "idle", st_name, a, r, p.sig}
  end end end
  return out
end

---------------------------------------------------------------- lifecycle
local function start()
  local s = nauvis()
  local st = {cfg = Config.load(script.test_arg or storage.arg, s.map_gen_settings.seed), t0 = game.tick, units = {}, queue = {}, active = {}, built = {}, planned = {}, occ = {},
    frames = {}, posts = {}, halves = {}, sites = {}, pairs = {}, made = {}, stuck = {}, nosite = {}, ghosted = {}, wip = {}, pending = {}, rate = {}, fl = {}, ug = {}, grid = {}, sources = {}, tended = {}, valves = {}, links = {}, modable = {}, placed = {}, retired = {}, ugb = {}, ports = {}, base = {}}
  storage.F = st
  st.miles = {}
  st.live_mw = st.cfg.robot_mw
  st.level0 = force().technologies[st.cfg.research].level
  -- The start kit is what the network holds. The player's own pockets and personal robots stay out of the run.
  for _, p in pairs(game.players) do
    if p.character then p.character.allow_dispatching_robots = false end
  end
  local port = s.find_entities_filtered{name = "roboport", force = "player"}[1]
  st.base_port = port.position
  st.eei = s.find_entities_filtered{name = "electric-energy-interface", force = "player"}[1]
  T.survey(s)
  st.hub = L.choose_hub(st.cfg)
  -- the grid offset must also leave room for the belt band
  local score = st.cfg.px and 0 or L.choose_phase(st, st.cfg.band_halves > 0 and function(q)
    local b = B.site(q, q.cfg.band_halves)
    local v = b and 0.8 + b.cells / 24 - max(0, b.v) / 200 or 0
    -- and for coal strips that power themselves
    local cols, used = 0, {}
    for _, g in ipairs(site_power(q)) do
      local k = g.i .. "," .. g.j .. "," .. g.side .. "," .. g.r
      local clash = false
      if b and g.j == b.j and g.r == b.r then for _, h in ipairs(b.halves) do if h[1] == g.i and h[2] == g.side then clash = true end end end
      if not used[k] and not clash then used[k] = true; cols = cols + #g.cols end
    end
    return v + min(cols, 20) * 0.08
  end)
  if st.cfg.scan then
    -- offline aid: what every grid offset offers near the hub
    for px = 0, L.PX - 1 do for py = 0, L.PY - 1 do
      st.px, st.py, st.halves = px, py, {}
      local b = B.site(st, 2)
      if b then
        local cols, used = 0, {}
        for _, g in ipairs(site_power(st)) do local k = g.i .. "," .. g.j .. "," .. g.side .. "," .. g.r; if not used[k] and g.score < 60 then used[k] = true; cols = cols + #g.cols end end
        local st1, near = site_mines(st, "steel"), 0
        for q = 1, min(2, #st1) do near = near + #st1[q].cells - st1[q].score / 20 end
        local iron, ni = site_mines(st, "iron"), 0
        for q = 1, min(3, #iron) do ni = ni + #iron[q].cells end
        log_line{event = "scan", px = px, py = py, v = b.v, cells = b.cells, x = b.halves[3].hx, y = b.oy + b.r, dir = b.dir, power = cols, steel = near, iron = ni}
      end
    end end
    script.finish_test(true); return
  end
  if st.cfg.px then st.px, st.py = st.cfg.px, st.cfg.py end
  for _, e in pairs(s.find_entities_filtered{force = "player"}) do
    if e.type ~= "character" and prototypes.entity[e.name].tile_width > 0 and not e.name:find("robot") then claim(st, {ent(e.name, e.position.x, e.position.y, e.direction)}) end
  end
  for _, e in pairs(s.find_entities_filtered{name = "substation", force = "player"}) do st.grid[#st.grid + 1] = {x = e.position.x, y = e.position.y} end
  reserve_band(st)
  reserve_oil(st)
  -- coal, best use first: a strip for plastic, belt-fed boiler blocks, and what is left for self-fed cells
  st.coal_hold = coal_strip(st, 4, 160)
  if st.coal_hold then st.coal_hold.next = 0; log_line{event = "coal_hold", strip = st.coal_hold} end
  reserve_steam(st)
  -- self-fed power: hold the best coal strips, and the lane tile their water comes through
  st.sites.power = site_power(st)
  local held, taken = 0, {}
  for _, g in ipairs(st.sites.power) do
    local h = half(st, g.i, g.j, g.side)
    local k = h.k .. "," .. g.r
    if held < st.cfg.power_cells and not taken[k] and fits(h, "P")
      and rect_free(st, g.hx, g.oy + g.r, 18, 7) and rect_free(st, g.hx, g.oy + g.r + 9, 18, 6) then
      taken[k] = true; h.layout = h.layout or "P"; g.held = true
      claim_rect(st, g.hx, g.oy + g.r, 18, 15)
      held = held + #g.cols
    end
  end
  table.sort(st.sites.power, function(a, b)
    if (a.held or false) ~= (b.held or false) then return a.held or false end
    if a.score ~= b.score then return a.score < b.score end
    return (a.i * 1e4 + a.j * 100 + a.side * 40 + a.r + (a.up and 0.5 or 0)) < (b.i * 1e4 + b.j * 100 + b.side * 40 + b.r + (b.up and 0.5 or 0))
  end)
  log_line{event = "power_reserved", cells = held}
  -- steel cells need tall strips on iron ore; plain iron fits anywhere, so steel chooses first
  st.sites.steel = site_mines(st, "steel")
  local got = 0
  for _, g in ipairs(st.sites.steel) do
    local h = half(st, g.i, g.j, g.side)
    if got < st.cfg.steel_halves and #g.cells >= 6 and not h.layout then h.layout = "S"; got = got + 1 end
  end
  local net0 = s.find_logistic_network_by_position(st.base_port, "player")
  local kit = {}
  for _, c in pairs(net0.get_contents()) do kit[c.name] = c.count end
  log_line{event = "origin", level = st.level0, progress = force().research_progress, robots = {net0.all_construction_robots, net0.all_logistic_robots}, kit = kit}
  log_line{event = "start", hub = st.hub, px = st.px, py = st.py, score = score, cfg = st.cfg}
end

script.on_event(defines.events.on_tick, function(e)
  local st = storage.F
  if not st then
    -- never touch a world that did not ask for it: a test argument or the /forge command arms the director
    if not (script.test_arg or storage.arg) or not nauvis() then return end
    start(); return
  end
  if not T.ready() then T.survey(nauvis()) end
  local t = e.tick - st.t0
  if t % st.cfg.plan_every == 0 then plan(st) end
  if t % st.cfg.report_every == 0 then report(st) end
  if st.cfg.crew_at and t >= st.cfg.crew_at and t <= st.cfg.crew_at + 600 and t % 60 == 0 then local tr, idle = traffic(); log_line{event = "crew", c = crew(st), traffic = tr, idle = idle, frames = st.frames} end
  if (t >= st.cfg.max_ticks or st.miles[st.cfg.stop_at]) and script.test_arg then report(st); if not st.cfg.debug then script.finish_test(true); return end log_line{event = "inspect", e = inspect()}
    local shown = 0
    local segs = {}
    for _, e in pairs(nauvis().find_entities_filtered{force = "player", name = {"pipe", "pipe-to-ground", "pumpjack", "oil-refinery", "boiler"}}) do
      for i = 1, e.fluids_count do
        local id = e.has_fluid_segment(i) and e.get_fluid_segment_id(i)
        if id then
          local f = e.get_fluid(i)
          local q = segs[tostring(id)] or {n = 0, f = f and f.name, bb = e.get_fluid_segment_extent_bounding_box(i)}; segs[tostring(id)] = q
          q.n = q.n + 1; if e.name ~= "pipe" and e.name ~= "pipe-to-ground" then q[e.name] = (q[e.name] or 0) + 1 end
        end
      end
    end
    for _, u in pairs(st.units) do if u.done and (u.kind == "plastic" or u.kind == "steam" or u.kind == "gear") then
      local o = {}
      for _, e in pairs(u.ents) do o[#o + 1] = e.n .. "@" .. e.x .. "," .. e.y .. "=" .. ((e.e and e.e.valid) and e.e.name .. "@" .. e.e.position.x .. "," .. e.e.position.y or "INVALID") end
      log_line{event = "unit", k = u.kind, o = o}
    end end
    log_line{event = "segments", s = segs}
    local coal = {}
    for _, e in pairs(nauvis().find_entities_filtered{force = "player", type = "logistic-container"}) do
      if e.name == "requester-chest" then
        local fs, have = {}, {}
        for _, f in pairs(e.get_requester_point().filters or {}) do fs[#fs + 1] = (f.name or "?") .. ":" .. f.count end
        for _, x in pairs(e.get_inventory(1).get_contents()) do have[#have + 1] = x.name .. ":" .. x.count end
        coal[#coal + 1] = {e.position.x, e.position.y, e.logistic_network and e.logistic_network.network_id or -1, table.concat(fs, " "), table.concat(have, " ")}
      end
    end
    local near = {}
    for _, e in pairs(nauvis().find_entities_filtered{area = {{-31, -66}, {-24, -60}}, force = "player"}) do near[#near + 1] = {e.name == "entity-ghost" and "ghost " .. e.ghost_name or e.name, e.position.x, e.position.y, e.direction} end
    local head = {}
    for n = 1, min(6, #st.queue) do local u = st.units[st.queue[n]]; head[n] = {u.kind, u.frame, u.frame and (st.frames[u.frame] or st.posts[u.frame]).active or false, u.bom} end
    log_line{event = "queue", q = head}
    log_line{event = "coal", c = coal, main = network().network_id}
    for _, id in ipairs(st.active) do local u = st.units[id]; for _, e in pairs(u.ents) do if not (e.e and e.e.valid) and shown < 8 then
      shown = shown + 1
      local s = nauvis()
      local near = {}
      for _, o in pairs(s.find_entities_filtered{position = {e.x, e.y}, radius = e.n == "roboport" and 3.2 or 1.6}) do near[#near + 1] = o.name .. (o.type == "entity-ghost" and ":" .. o.ghost_name or "") .. (o.type ~= "resource" and o.to_be_deconstructed() and "!" or "") .. "@" .. o.position.x .. "," .. o.position.y end
      local w, hh = size(e.n, e.d)
      local hit = {}
      for _, o in pairs(s.find_entities({{e.x - w / 2 + 0.05, e.y - hh / 2 + 0.05}, {e.x + w / 2 - 0.05, e.y + hh / 2 - 0.05}})) do if o.type ~= "resource" then hit[#hit + 1] = o.name .. "/" .. o.type end end
      log_line{event = "open", hit = hit, can = s.can_place_entity{name = e.n, position = {e.x, e.y}, direction = e.d, force = "player", build_check_type = defines.build_check_type.manual}, have = network().get_item_count(e.n), n = e.n, x = e.x, y = e.y, d = e.d, age = game.tick - u.placed, near = near, cn = s.find_logistic_networks_by_construction_area({e.x, e.y}, "player")[1] ~= nil}
    end end end
    script.finish_test(true) end
end)

-- Losses are never silent: anything of ours that dies or is mined is logged with its cause.
script.on_event(defines.events.on_entity_died, function(e)
  if storage.F and e.entity.force.name == "player" then
    log_line{event = "died", n = e.entity.name, x = e.entity.position.x, y = e.entity.position.y, cause = e.cause and e.cause.name}
  end
end)
script.on_event(defines.events.on_robot_mined_entity, function(e)
  if storage.F and e.entity.force.name == "player" then log_line{event = "mined", n = e.entity.name, x = e.entity.position.x, y = e.entity.position.y} end
end)

commands.add_command("forge", "Let Forge build this factory. Optional argument: JSON configuration.", function(c)
  storage.arg = c.parameter or "{}"
end)

script.on_event(defines.events.on_research_finished, function(e)
  local st = storage.F
  if st and st.cfg.continuous and e.research.force == force() then
    log_line{event = "research_finished", name = e.research.name, level = e.research.level - (e.research.researched and 0 or 1)}
  end
end)

script.on_event(defines.events.on_rocket_launched, function(e)
  local st = storage.F
  if st and st.cfg.continuous then
    st.launches = (st.launches or 0) + 1
    log_line{event = "rocket_launched", count = st.launches}
  end
  if st and not st.miles.rocket then st.miles.rocket = game.tick - st.t0; log_line{event = "milestone", name = "rocket"} end
end)
