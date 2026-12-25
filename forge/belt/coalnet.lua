-- Path: forge/belt/coalnet.lua | Purpose: The drills that feed the boilers run on a small network of their own, so that a short grid never slows down its own coal.
-- With one grid for everything a shortage feeds itself: less power, slower coal drills, less steam, less power. Fifty-one drills dig just what fifty-six boilers burn; one
-- factory wanted a third more than that, and seventy thousand ticks after the engineer had left it stood dark for good, on four million pieces of coal.
-- So the first boiler of a block, which gets the coal first, keeps its two engines and its own arm for the drills of that block. A line of big poles joins the two, and the
-- wires between them and everything else are cut. A shortage then slows the factory down and no more.
local E = require("engine")
local M = {EVERY = 600}
local floor, abs, min = math.floor, math.abs, math.min
local BIG, HEAD = 32, {-9, -4, -3}   -- (the third one only stands where the poles were wooden once)
local ENGINE, DRILL, ARM = 0.9, 0.09, 0.02

local function pole_at(x, y) return E.surface().find_entities_filtered{type = "electric-pole", force = "player", area = {{x - 0.6, y - 0.6}, {x + 0.6, y + 0.6}}, limit = 1}[1] end
local function near(a, b, r) return (a.x - b.x) ^ 2 + (a.y - b.y) ^ 2 <= r * r end
-- Poles of the strips of a block as they are drawn, strip by strip; how many drills hang from them; and whether all of it is ordered.
local function strips(s)
  local out, n = {}, 0
  for i, q in ipairs(s.strips or {s.strip}) do
    local l, first = {}, i == 1 and s.mod + 1 or 1
    if q.run[first] then for m = q.run[first].m, q.run[#q.run].m do l[#l + 1] = q.F:ent("medium-electric-pole", 1, 7 * m + 3) end end
    for j = first, #q.run do n = n + q.run[j].n end
    if #l > 0 then out[#out + 1] = l end
  end
  return out, n
end
-- What the engines of the first boiler on one side give the drills. An engine that a pole of the grid covers as well gives most of its power away: it does not count.
local function engines(s, side, own)
  local k = 0
  for _, b in ipairs(side < 0 and {-8, -13} or {4, 9}) do
    local e = s.F:ent("steam-engine", 0, b, 0, 3, 5)
    local w, h = E.size(e.n, e.d)
    local free = true
    for _, p in ipairs(E.surface().find_entities_filtered{type = "electric-pole", force = "player", position = {e.x, e.y}, radius = 14}) do
      local r, mine = p.prototype.get_supply_area_distance(p.quality), false
      for _, q in ipairs(own) do if abs(q.x - p.position.x) < 0.6 and abs(q.y - p.position.y) < 0.6 then mine = true end end
      if not mine and abs(p.position.x - e.x) < r + w / 2 - 0.15 and abs(p.position.y - e.y) < r + h / 2 - 0.15 then free = false end
    end
    if free then k = k + 1 end
  end
  return k * ENGINE
end
local function heads(s, n)
  local out = {}
  for _, b in ipairs(HEAD) do out[#out + 1] = s.F:ent("medium-electric-pole", -1, b) end
  -- (more drills than these engines can drive: the boiler across the belt joins them)
  if n * DRILL + ARM > engines(s, -1, out) then for _, b in ipairs(HEAD) do out[#out + 1] = s.F:ent("medium-electric-pole", -1, -b) end end
  return out
end

-- A free spot from which the pole feeds no big consumer: two engines are not there for a roboport.
local HUNGRY = {"roboport", "rocket-silo", "assembling-machine", "furnace", "lab", "mining-drill"}
local function spot(st, x, y, name, ...)
  local e = E.spot(st, x, y, name, ...)
  local r = name == "big-electric-pole" and 2 or 3.5
  if e and E.surface().count_entities_filtered{type = HUNGRY, force = "player", area = {{e.x - r, e.y - r}, {e.x + r, e.y + r}}, limit = 1} == 0 then return e end
end
-- Fewest big poles from one of `from` to one of `to`, over free ground.
local function line(st, from, to)
  for _, p in ipairs(from) do for _, q in ipairs(to) do if near(p, q, min(p.r, q.r)) then return {} end end end
  local function around(list)
    local out, seen = {}, {}
    for _, p in ipairs(list) do for dx = -8, 8, 2 do for dy = -8, 8, 2 do
      local e = spot(st, p.x + dx, p.y + dy, "big-electric-pole", 0, p.x, p.y, min(p.r, 9), true)
      local k = e and e.x * 4096 + e.y
      if e and not seen[k] then seen[k] = true; out[#out + 1] = e end
    end end end
    -- walled in: a medium pole first, for which one tile is enough
    if #out == 0 then for _, p in ipairs(list) do for dx = -8, 8 do for dy = -8, 8 do
      local m = #out < 40 and dx * dx + dy * dy > 16 and spot(st, p.x + dx, p.y + dy, "medium-electric-pole", 0, p.x, p.y, min(p.r, 9), true)
      if m then for a = -8, 8, 4 do for b = -8, 8, 4 do
        local e = spot(st, m.x + a, m.y + b, "big-electric-pole", 0, m.x, m.y, 9, true)
        local k = e and e.x * 4096 + e.y
        if e and not seen[k] and (abs(e.x - m.x) > 1 or abs(e.y - m.y) > 1) then seen[k] = true; e.via = {n = m.n, x = m.x, y = m.y}; out[#out + 1] = e end
      end end end
    end end end end
    return out
  end
  local open, goals, seen = around(from), around(to), {}
  if #goals == 0 or #open == 0 then return nil, {#open, #goals} end
  local gx, gy = 0, 0
  for _, g in ipairs(goals) do gx, gy = gx + g.x / #goals, gy + g.y / #goals end
  for _, o in ipairs(open) do o.hops, o.up = 1, o.via end
  for _ = 1, 400 do
    local bi, bv
    for i, q in ipairs(open) do
      local v = q.hops * BIG + ((q.x - gx) ^ 2 + (q.y - gy) ^ 2) ^ 0.5
      if not bv or v < bv then bi, bv = i, v end
    end
    if not bi then return nil, {-1, #goals} end
    local q, last = table.remove(open, bi), nil
    for _, g in ipairs(goals) do if near(q, g, BIG) then last = last or g; if g.x == q.x and g.y == q.y then last = g; break end end end
    if last then
      local out = {}
      if last.x ~= q.x or last.y ~= q.y then out[1] = {n = last.n, x = last.x, y = last.y} end
      if last.via then out[#out + 1] = last.via end
      while q do table.insert(out, 1, {n = q.n, x = q.x, y = q.y}); q = q.up end
      return out
    end
    for r = 31, 7, -8 do for a = 0, 23 do
      local e = spot(st, q.x + r * math.cos(a * math.pi / 12), q.y + r * math.sin(a * math.pi / 12), "big-electric-pole", 0, q.x, q.y, BIG, true)
      local k = e and floor(e.x / 4) * 4096 + floor(e.y / 4)
      if e and not seen[k] then seen[k] = true; e.hops, e.up = q.hops + 1, q; open[#open + 1] = e end
    end end
  end
end

local function connector(p) return p.get_wire_connector(defines.wire_connector_id.pole_copper, true) end
local function join(a, b)
  local p, q = connector(a), connector(b)
  return p.is_connected_to(q) or p.can_wire_reach(q) and p.connect_to(q)
end
-- One piece out of all these poles, whatever they are wired to now.
local function knit(list)
  local inside, rest = {list[1]}, {}
  for i = 2, #list do rest[#rest + 1] = list[i] end
  while #rest > 0 do
    local hit
    for i, p in ipairs(rest) do
      for _, q in ipairs(inside) do if near(p.position, q.position, BIG) and join(q, p) then hit = i; break end end
      if hit then break end
    end
    if not hit then return false end
    inside[#inside + 1] = table.remove(rest, hit)
  end
  return true
end
-- Cuts every wire that leaves the group. Returns the ends outside, to see whether they still hang from the grid.
local function cut(list)
  local own, out = {}, {}
  for _, p in ipairs(list) do own[p.unit_number] = true end
  for _, p in ipairs(list) do
    local c = connector(p)
    for _, w in pairs(c.connections) do
      local o = w.target.owner
      if not own[o.unit_number] then c.disconnect_from(w.target); if o.type == "electric-pole" then out[#out + 1] = {p, o} end end   -- (blueprints hold wires too)
    end
  end
  return out
end

-- Everything that has to stand: the poles, or nil while one is missing.
local function standing(s)
  local out = {}
  for _, e in ipairs(s.net.poles) do
    local p = e.e
    if not (p and p.valid) then p = pole_at(e.x, e.y); e.e = p end
    if p then out[#out + 1] = p elseif not e.maybe then return nil end
  end
  return out
end
-- The first boiler has coal and water: the drills may live on it.
local function lit(s)
  local n = s.net
  if not (n.boiler and n.boiler.valid) then local e = s.F:ent("boiler", 0, -3, 0, 3, 2); n.boiler = E.surface().find_entity("boiler", {e.x, e.y}) end
  local b = n.boiler
  return b and b.get_fuel_inventory().get_item_count() or 0, b and b.get_fluid_count("water") > 1
end
local function known(l) local out = {}; for _, e in ipairs(l) do if e.r then out[#out + 1] = e end end; return out end
local function draw(st, s, promote)
  local lists, n = strips(s)
  if #lists == 0 or s.mod > 0 and s.drawn < s.modules then return end
  local head = heads(s, n)
  for _, e in ipairs(head) do e.maybe = true end
  -- (only what already stands: a line to a strip that is still on paper would be in the way of it)
  -- (and how far a wire reaches is a matter of what stands there: many a block still has its wooden poles)
  local function up(e) local p = pole_at(e.x, e.y); e.r = p and E.WIRE[p.name]; return e.r end
  for _, e in ipairs(head) do up(e) end
  if not head[1].r or not head[2].r then return end
  for _, l in ipairs(lists) do for _, e in ipairs(l) do if not up(e) then return end end end
  local all, new = {}, {}
  for _, e in ipairs(head) do all[#all + 1] = e end
  for _, e in ipairs(s.net and s.net.poles or {}) do if e.line then all[#all + 1] = {n = e.n, x = e.x, y = e.y, r = E.WIRE[e.n], line = true} end end
  st.tag = "coal line"
  for _, l in ipairs(lists) do
    local way, why = line(st, #all == #head and {head[1], head[2]} or known(all), l)
    if not way then s.net = {no = true, drills = n}; E.log{event = "coal_net", step = "no way", drills = n, why = why}; return end
    E.claim(st, way)
    for _, e in ipairs(way) do e.line, e.r = true, E.WIRE[e.n]; all[#all + 1] = e; new[#new + 1] = e end
    for _, e in ipairs(l) do all[#all + 1] = e end
  end
  -- nothing new may hang from any of these, and strays among them are none (engine.lua)
  st.private = st.private or {}
  for _, e in ipairs(all) do st.private[e.x * 4096 + e.y] = true end
  for i = #st.grid, 1, -1 do if st.private[st.grid[i].x * 4096 + st.grid[i].y] then table.remove(st.grid, i) end end
  s.net = {poles = {}, drills = n, boilers = #head > #HEAD and 2 or 1, on = s.net and s.net.on, wires = s.net and s.net.wires}
  for i, e in ipairs(all) do s.net.poles[i] = {n = e.n, x = e.x, y = e.y, maybe = e.maybe, line = e.line} end
  local n0, ids = #st.units, {}
  if #new > 0 then E.emit(st, "coal-line", new, {nowire = true}) end
  for i = n0 + 1, #st.units do ids[#ids + 1] = i end
  if #ids > 0 then promote(st, ids) end
  E.log{event = "coal_net", step = "drawn", poles = #new, drills = n}
  return true
end
-- A pole that hangs from the grid only through ours gets another way there, from what is on the grid while ours are cut off.
local function around(st, pole, id, promote)
  local all, here, n0, ids = st.grid, {}, #st.units, {}
  for _, g in ipairs(all) do local p = g.e and g.e.e; if p and p.valid and p.electric_network_id == id then here[#here + 1] = g end end
  st.grid = here
  local k = #here
  st.tag = "coal line"
  local way = E.wire(st, pole.position.x, pole.position.y, E.WIRE[pole.name] or 9)
  for i = k + 1, #here do all[#all + 1] = here[i] end
  st.grid = all
  way.dep = nil
  if #way > 0 then E.emit(st, "coal-line", way, {nowire = true}) end
  for i = n0 + 1, #st.units do ids[#ids + 1] = i end
  if #ids > 0 then promote(st, ids) end
  return ids
end
-- Whatever hangs together with this pole is joined to the grid by the first wire that reaches.
local function reach(pole, id)
  local s, isle = E.surface(), pole.electric_network_id
  for _, p in ipairs(s.find_entities_filtered{type = "electric-pole", force = "player", position = pole.position, radius = 64}) do if p.electric_network_id == isle then
    for _, o in ipairs(s.find_entities_filtered{type = "electric-pole", force = "player", position = p.position, radius = min(E.WIRE[p.name] or 9, BIG)}) do
      if o.electric_network_id == id and join(p, o) then return true end
    end
  end end
end
local function tend(st, s, promote)
  local n = s.net
  local list, coal, water = standing(s), lit(s)
  if not list then return end
  local main = E.anchor(st)
  if not main then return end
  -- The boiler went out, whatever the reason: back to the grid with it, or nobody would ever light it again.
  if n.on and coal == 0 then
    n.on, n.out = nil, (n.out or 0) + 1
    for _, w in ipairs(n.wires) do if w[1].valid and w[2].valid then join(w[1], w[2]) end end
    E.log{event = "coal_net", step = "joined", drills = n.drills}
    return
  end
  if not n.on and (coal < 3 or not water) then return end
  if not knit(list) then if not n.torn then n.torn = true; E.log{event = "coal_net", step = "torn", poles = #list} end; return end
  local out = cut(list)
  if #out == 0 then n.on = true; return end
  local id = main.electric_network_id
  -- whatever hung from the grid through these poles alone takes another way there, or all stays as it was
  local dark
  for _, w in ipairs(out) do if w[2].electric_network_id ~= id and not reach(w[2], id) then dark = dark or w[2] end end
  if dark then
    n.on = nil
    local busy
    for _, i in ipairs(n.way or {}) do if not st.units[i].done then busy = true end end
    if not busy and (n.vain or 0) < 6 then n.vain, n.way = (n.vain or 0) + 1, around(st, dark, id, promote); E.log{event = "coal_net", step = "in use", at = dark.position, poles = #n.way} end
    for _, v in ipairs(out) do join(v[1], v[2]) end
    return
  end
  if not n.on then n.on, n.wires = true, out; E.log{event = "coal_net", step = "own", drills = n.drills, poles = #list, cut = #out} end
end
-- From the first robots on: before that every pole is a walk, and the grid has room.
function M.tick(st, promote)
  if not st.hand or not st.crew_up or game.tick - (st.coal_net_t or -1e9) < M.EVERY then return end
  st.coal_net_t = game.tick
  local drawn
  st.coal_own = 0
  for _, d in ipairs(st.designs or {st.D}) do for _, s in ipairs(d.steam or {}) do if s.drawn and s.drawn > 0 then
    -- a strip that came later belongs to it as well
    if not s.net or s.net.drills ~= select(2, strips(s)) then drawn = drawn or draw(st, s, promote) elseif not s.net.no then tend(st, s, promote) end
    if s.net and s.net.on then st.coal_own = st.coal_own + (s.net.boilers or 1) end
  end end end
end
return M
