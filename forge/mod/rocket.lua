-- Path: forge/mod/rocket.lua | Purpose: The space stage: heavy-oil products, processing units, rocket fuel, concrete, silo and launch.
--
-- One 18x45 half becomes a fluid works. Each row is one fluid: a straight pipe line with 3x3 machines hanging below it,
-- every machine with its own requester and provider. A second site holds the advanced refinery, a third the silo.
local T = require("terrain")
local L = require("lattice")
local F = require("fluids")
local R = {}
local ent = L.ent
local floor, max, min, abs = math.floor, math.max, math.min, math.abs
local N, S = defines.direction.north, defines.direction.south

-- One full product stops an advanced refinery, so surplus is cracked onwards: heavy to light, light to gas. Each cracker
-- hangs on a pump wired to its tank and runs only above CRACK_ABOVE, which leaves a deep reserve of heavy oil for
-- lubricant and of light oil for rocket fuel. Water is expendable. Gas ends as solid fuel, which rockets need.
local CRACK_ABOVE = 20000                              -- of a 25,000 tank
-- Rows clear the frame's link substation (rows 21-24 of the half).
local ROWS = {
  acid = {y = 1, cells = {{"assembling-machine-2", "processing-unit"}, {"assembling-machine-2", "processing-unit"}, {"assembling-machine-2", "processing-unit"},
    {"assembling-machine-2", "processing-unit"}, {"assembling-machine-2", "processing-unit"}}},
  lube = {y = 8, cells = {{"assembling-machine-2", "electric-engine-unit"}, {"assembling-machine-2", "electric-engine-unit"}, nil,
    {"assembling-machine-2", "electric-engine-unit"}}},
  light = {y = 15, cells = {{"assembling-machine-2", "rocket-fuel"}, {"assembling-machine-2", "rocket-fuel"}, {"chemical-plant", "light-oil-cracking", crack = "light-oil", to = "gas"},
    {"storage-tank"}, {"chemical-plant", "light-oil-cracking", crack = "light-oil", to = "gas"}}},
  water = {y = 25, cells = {{"assembling-machine-2", "concrete"}, {"assembling-machine-2", "concrete"}, nil, {"chemical-plant", "sulfuric-acid", out = "acid"}}},
  heavy = {y = 32, cells = {nil, {"storage-tank"}, {"chemical-plant", "heavy-oil-cracking", crack = "heavy-oil", to = "light"}, {"chemical-plant", "lubricant", out = "lube"}}},
  gas = {y = 39, cells = {{"chemical-plant", "solid-fuel-from-petroleum-gas", bar = 6}, {"chemical-plant", "solid-fuel-from-petroleum-gas", bar = 6}, {"storage-tank"}}},
}
R.ORDER = {"water", "heavy", "light", "gas", "acid", "lube"}

local function clear_half(st, K, h, y, rows, w)
  return K.rect_free(st, h.hx, h.oy + y, w or 18, min(rows, 21 - y > 0 and y < 22 and 21 - y or rows)) and (y + rows <= 24 or K.rect_free(st, h.hx, h.oy + max(y, 25), w or 18, y + rows - max(y, 25)))
end

-- Nearest free halves to the oil strip.
local function pick(st, K, test, skip)
  local list = {}
  for i, g in ipairs(st.sites.craft) do
    local h = K.half(st, g.i, g.j, g.side)
    if not h.layout and not (skip and skip[h.k]) and test(h) then list[#list + 1] = {abs(h.hx - st.oil.h.hx) + abs(h.oy - st.oil.h.oy) + 0.4 * g.score, i, h} end
  end
  table.sort(list, function(a, b) if a[1] ~= b[1] then return a[1] < b[1] end return a[2] < b[2] end)
  -- the frame test queues real roboports, so only the first reachable site is opened
  for _, q in ipairs(list) do if K.ensure_frame(st, q[3].i, q[3].j) then return q[3] end end
end

-- One attempt on one pair of sites. Nothing is queued until every internal route exists.
local function attempt(st, K, skip_works, skip_plant, sited)
  local works = pick(st, K, function(h) return clear_half(st, K, h, 0, 45) end, skip_works)
  if not works then return nil end
  works.layout = "R"
  local plant = pick(st, K, function(h) return clear_half(st, K, h, 24, 21) end, skip_plant)
  if not plant then return nil, works end
  plant.layout = "R"
  sited()                                             -- frames are open; everything after this can be undone
  local fw, fp = works.i .. "," .. works.j, plant.i .. "," .. plant.j
  local x0, y0 = works.hx, works.oy
  local units = {}

  -- fluid rows
  local outs, tanks, cracks, nets = {}, {}, {}, {}
  for _, name in ipairs(R.ORDER) do
    local row = ROWS[name]
    local y = y0 + row.y
    local line = {}
    for x = 0, 14 do line[#line + 1] = ent("pipe", x0 + x + 0.5, y + 0.5) end
    if name == "water" then K.need_link(st, works.i, works.j, works.side, line) end
    K.claim(st, line)
    nets[name] = {}
    for _, e in ipairs(line) do if e.n == "pipe" then table.insert(nets[name], e) end end
    st.fl[(x0 + 14) * 4096 + y] = nil                 -- the supply joins at the right end
    units[#units + 1] = {kind = "works", ents = line, frame = fw}
    for c = 0, 4 do
      local cell = row.cells[c + 1]
      local x = x0 + 3 * c
      if cell and cell[1] == "storage-tank" then
        units[#units + 1] = {kind = "works", ents = {ent("storage-tank", x + 1.5, y + 2.5, N)}, frame = fw}
        tanks[name] = {x + 1.5, y + 2.5}
      elseif cell and cell.crack then
        -- line, pump, machine: oil enters on the right port through the pump, water on the left
        local e = {ent("chemical-plant", x + 1.5, y + 4.5, N), ent("pump", x + 2.5, y + 2, S), ent("medium-electric-pole", x + 1.5, y + 1.5)}
        e[1].recipe = cell[2]
        units[#units + 1] = {kind = "works", ents = e, frame = fw, valve = {row = name, fluid = cell.crack, above = CRACK_ABOVE}}
        cracks[#cracks + 1] = {water = {x, y + 2}, out = {x + 2, y + 6}, to = cell.to}
      elseif cell then
        local e = {ent(cell[1], x + 1.5, y + 2.5, N)}
        if cell.out == "lube" then
          e[1].recipe = cell[2]
          units[#units + 1] = {kind = "works", ents = e, frame = fw}
          outs.lube = {x + 2, y + 4}
        elseif cell.out == "acid" then
          -- its south side carries acid, so ingredients come in through the middle only
          e[2] = ent("inserter", x + 1.5, y + 4.5, S); e[3] = ent("requester-chest", x + 1.5, y + 5.5)
          e[4] = ent("medium-electric-pole", x - 0.5, y + 4.5)
          units[#units + 1] = {kind = "works", ents = e, frame = fw, solo = cell[2]}
          outs.acid = {x + 2, y + 4}
        else
          e[2] = ent("inserter", x + 0.5, y + 4.5, S); e[3] = ent("inserter", x + 2.5, y + 4.5, N)
          e[4] = ent("requester-chest", x + 0.5, y + 5.5); e[5] = ent("passive-provider-chest", x + 2.5, y + 5.5); e[5].bar = cell.bar
          units[#units + 1] = {kind = "works", ents = e, frame = fw, solo = cell[2]}
        end
      end
    end
    -- pole spine: every second machine, close enough to chain along and between rows
    local poles = {}
    for c = 0, 4 do
      local p = ent("medium-electric-pole", x0 + 3 * c + 1.5, y + 5.5)
      local cell = row.cells[c + 1]
      local machine = cell and cell[1] ~= "storage-tank"
      if (machine or c % 2 == 0) and not (cell and (cell.out or cell.crack)) then poles[#poles + 1] = p end
    end
    units[#units + 1] = {kind = "works", ents = poles, frame = fw}
  end

  for _, u in ipairs(units) do if u.valve then u.valve.tank = tanks[u.valve.row] end end

  -- Three advanced refineries side by side. Every port dives and surfaces at its own collector line, so heavy, light
  -- and gas (above) and crude and water (below) never touch.
  local px, py = plant.hx, plant.oy + 35
  local LINE = {heavy = py - 6, light = py - 8, gas = py - 10, crude = py + 6, water = py + 8}
  for name, y in pairs(LINE) do
    local line = {}
    for x = 0, 14 do line[#line + 1] = ent("pipe", px + x + 0.5, y + 0.5) end
    K.claim(st, line)
    st.fl[(px + 14) * 4096 + y] = nil
    units[#units + 1] = {kind = "works", ents = line, frame = fp}
  end
  for k = 0, 2 do
    local c = px + 5 * k + 2
    local e = {ent("oil-refinery", c + 0.5, py + 0.5, N)}
    e[1].recipe = "advanced-oil-processing"
    local function dive(x, from, to, up)
      e[#e + 1] = ent("pipe-to-ground", x + 0.5, from + 0.5, up and S or N)
      e[#e + 1] = ent("pipe-to-ground", x + 0.5, to + 0.5, up and N or S)
    end
    dive(c - 2, py - 3, LINE.heavy + 1, true); dive(c, py - 3, LINE.light + 1, true); dive(c + 2, py - 3, LINE.gas + 1, true)
    dive(c + 1, py + 3, LINE.crude - 1, false); dive(c - 1, py + 3, LINE.water - 1, false)
    e[#e + 1] = ent("medium-electric-pole", c + 1.5, py - 3.5)
    if k == 0 then K.need_link(st, plant.i, plant.j, plant.side, e) end
    units[#units + 1] = {kind = "works", ents = e, frame = fp, advanced = true}
  end
  for _, u in ipairs(units) do K.claim(st, u.ents) end

  -- every row's inlet stays off limits to the other nets until its own turn
  local inlets = {}
  for _, name in ipairs(R.ORDER) do inlets[name] = (x0 + 15) * 4096 + y0 + ROWS[name].y; st.occ[inlets[name]] = true end
  local routes = {}
  local function pipe(name, from, heading, gx, gy)
    if inlets[name] then st.occ[inlets[name]] = nil end
    local p = F.route(st, {{from[1], from[2], heading}}, gx, gy)
    K.log{event = "rocket_pipe", net = name, pipes = p and #p or "failed"}
    if not p then return false end
    K.claim(st, p); routes[#routes + 1] = p
    if nets[name] then for _, e in ipairs(p) do if e.n == "pipe" then table.insert(nets[name], e) end end end
    return true
  end
  local gx = x0 + 15
  -- cracker ports join the nearest open pipe of the right net
  local function join(label, net, from, heading)
    local ends = {}
    for _, e in ipairs(nets[net]) do for d = 1, 4 do
      local x, y = floor(e.x) + ({0, 1, 0, -1})[d], floor(e.y) + ({-1, 0, 1, 0})[d]
      if not st.occ[x * 4096 + y] and T.clear(x, y, 1, 1) then ends[#ends + 1] = {x, y, abs(x - from[1]) + abs(y - from[2])} end
    end end
    table.sort(ends, function(a, b) if a[3] ~= b[3] then return a[3] < b[3] end return a[1] * 4096 + a[2] < b[1] * 4096 + b[2] end)
    for t = 1, min(8, #ends) do
      -- the joining tile must not touch any other fluid
      local clean = true
      for d = 1, 4 do
        local k = (ends[t][1] + ({0, 1, 0, -1})[d]) * 4096 + ends[t][2] + ({-1, 0, 1, 0})[d]
        if st.fl[k] then
          local own = false
          for _, e in ipairs(nets[net]) do if floor(e.x) * 4096 + floor(e.y) == k then own = true end end
          if not own then clean = false end
        end
      end
      local p = clean and F.route(st, heading and {{from[1], from[2], heading}} or from.starts, ends[t][1], ends[t][2])
      if p then
        K.claim(st, p); routes[#routes + 1] = p
        for _, e in ipairs(p) do if e.n == "pipe" then table.insert(nets[net], e) end end
        K.log{event = "rocket_pipe", net = label, pipes = #p}
        return true
      end
    end
    K.log{event = "rocket_pipe", net = label, pipes = "failed"}
    return false
  end
  -- cracker water has the least room to manoeuvre, so it goes first
  st.occ[inlets.water] = true
  for _, c in ipairs(cracks) do
    if not join("crack-water", "water", c.water, 1) then return false, works, plant end
  end
  local ok = pipe("lube", outs.lube, 3, gx, y0 + ROWS.lube.y) and pipe("acid", outs.acid, 3, gx, y0 + ROWS.acid.y)
    and pipe("heavy", {px + 15, LINE.heavy}, 2, gx, y0 + ROWS.heavy.y)
    and pipe("light", {px + 15, LINE.light}, 2, gx, y0 + ROWS.light.y)
    and pipe("gas", {px + 15, LINE.gas}, 2, gx, y0 + ROWS.gas.y)
  if not ok then return false, works, plant end
  for _, c in ipairs(cracks) do
    if not join("crack-" .. c.to, c.to, c.out, 3) then return false, works, plant end
  end
  -- crude joins the existing network at any plain pipe near the strip
  local best
  for _, j in ipairs(st.oil.taps) do for d = 1, 4 do
    local x, y = j[1] + ({0, 1, 0, -1})[d], j[2] + ({-1, 0, 1, 0})[d]
    if not st.occ[x * 4096 + y] and T.clear(x, y, 1, 1) then
      local v = abs(x - px - 15) + abs(y - LINE.crude)
      if not best or v < best[3] then best = {x, y, v} end
    end
  end end
  if not best or not pipe("crude", {px + 15, LINE.crude}, 2, best[1], best[2]) then return false, works, plant end
  st.occ[inlets.water] = nil
  if not K.add_water(st, px + 15, LINE.water, fp) or not K.add_water(st, gx, y0 + ROWS.water.y, fw) then return false, works, plant end
  -- the plastic plants change over to this gas; the basic refineries can then go (see R.changeover)
  nets.plastic = {}
  for _, e in pairs(st.oil.gas) do nets.plastic[#nets.plastic + 1] = e end
  -- start beside plain pipes of the new gas line only: an underground end does not connect sideways
  local from = {px + 7, LINE.gas, starts = {}}
  for x = 0, 14 do
    from.starts[#from.starts + 1] = {px + x, LINE.gas - 1, 1}
  end
  from.starts[#from.starts + 1] = {px - 1, LINE.gas, 4}
  local linked = join("plastic-gas", "plastic", from)
  for _, p in ipairs(routes) do K.lay_pipes(st, p, "works") end
  K.claim_rect(st, works.hx, works.oy, 18, 45)
  for _, u in ipairs(units) do K.add_unit(st, u) end
  st.rocket = {works = works, linked = linked, gas_new = {px + 0.5, LINE.gas + 0.5}, gas_old = {st.oil.gas[1].x, st.oil.gas[1].y}}
  return true, works, plant
end

local MAPS = {"occ", "fl", "ug", "links"}
function R.start(st, K)
  -- a failed attempt must leave no trace, or its reservations would block the next one
  local bad_plants = {}
  local bad_works = {}
  for try = 1, 9 do
    local saved, units, queued, water
    local ok, works, plant = attempt(st, K, bad_works, bad_plants, function()
      saved = {}
      for _, m in ipairs(MAPS) do local c = {}; for k, v in pairs(st[m]) do c[k] = v end; saved[m] = c end
      units, queued, water = #st.units, #st.queue, st.water and #st.water or 0
    end)
    if ok then K.log{event = "rocket_site", try = try, works = works.k, plant = plant.k}; return true end
    if not works then break end
    if saved and #st.units == units and #st.queue == queued and (st.water and #st.water or 0) == water then
      for _, m in ipairs(MAPS) do st[m] = saved[m] end
    end
    works.layout = nil
    if plant then plant.layout = nil; bad_plants[plant.k] = true else bad_works[works.k] = true; bad_plants = {} end
    if try % 3 == 0 then bad_works[works.k] = true; bad_plants = {} end
  end
  K.log{event = "rocket_no_site", part = "works"}
  return false
end

-- Basic refineries make gas only. Once advanced ones run and feed the plastic plants, robots take the basic ones away.
function R.changeover(st, K)
  local r = st.rocket
  if not r or r.done or not r.linked or game.tick % 600 >= 30 then return end
  local running, total, basic = 0, 0, {}
  for _, u in pairs(st.units) do
    if u.advanced then
      total = total + 1
      local e = u.ents[1].e
      if e and e.valid and e.products_finished > 5 then running = running + 1 end
    elseif u.kind == "refinery" then
      if not u.done then return end                       -- let robots finish what they started
      for _, e in pairs(u.ents) do if e.n == "oil-refinery" and e.e and e.e.valid then basic[#basic + 1] = e.e end end
    end
  end
  if total == 0 or running < total then return end
  -- proof, not assumption: both gas lines must be one fluid segment before anything is taken away
  local a, b = game.surfaces.nauvis.find_entity("pipe", r.gas_new), game.surfaces.nauvis.find_entity("pipe", r.gas_old)
  if not a or not b or a.get_fluid_segment_id(1) ~= b.get_fluid_segment_id(1) then
    if not r.warned then r.warned = true; K.log{event = "changeover_waiting", reason = "gas lines not joined"} end
    return
  end
  -- a basic refinery has a single product, so the few that stay keep gas flowing even when nobody wants heavy or light
  local keep = min(#basic, st.cfg.keep_basic)
  for i = keep + 1, #basic do basic[i].order_deconstruction(basic[i].force) end
  r.done = true
  K.log{event = "changeover", advanced = running, basic_removed = #basic - keep, basic_kept = keep}
end

-- Silo on clear ground beside a frame, fed by its own requester.
function R.silo(st, K)
  local h = pick(st, K, function(q) return clear_half(st, K, q, 25, 14) end)
  if not h then K.log{event = "rocket_no_site", part = "silo"}; return nil end
  h.layout = "R"
  local x, y = h.hx + 9.5, h.oy + 31.5
  local e = {ent("rocket-silo", x, y), ent("requester-chest", x - 1, y - 6), ent("inserter", x - 1, y - 5, N), ent("requester-chest", x + 1, y - 6), ent("inserter", x + 1, y - 5, N)}
  K.need_link(st, h.i, h.j, h.side, e)
  return K.add_unit(st, {kind = "silo", ents = e, frame = h.i .. "," .. h.j})
end

-- Called every pass once the silo stands: count parts, then launch.
function R.tick(st, K)
  local s = st.silo
  if not s or not s.valid or (st.miles.rocket and not st.cfg.continuous) then return end
  if s.rocket_parts ~= st.silo_parts then
    st.parts_made = (st.parts_made or 0) + max(0, s.rocket_parts - (st.silo_parts or 0))
    st.silo_parts = s.rocket_parts
  end
  if s.rocket_silo_status == defines.rocket_silo_status.rocket_ready and game.tick % 60 < 30 then
    K.log{event = "launch", accepted = s.launch_rocket() or false}
  end
end
return R
