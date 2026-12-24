-- Path: forge/belt/engine.lua | Purpose: Occupancy, robot and power coverage, and the queue of blueprint ghosts paid with real items.
local T = require("terrain")
local E = {}
local floor, abs, max, min, ceil = math.floor, math.abs, math.max, math.min, math.ceil

function E.force() return game.forces.player end
function E.surface() return game.surfaces[storage.world or "nauvis"] end
function E.log(t)
  t.tick = game.tick - (storage.F and storage.F.t0 or game.tick)
  helpers.write_file("forge.jsonl", helpers.table_to_json(t) .. "\n", true)
end

---------------------------------------------------------------- occupancy
-- All grid writes go through here, so a failed drawing step can be rolled back.
function E.set(st, tab, k, v)
  local j = st.journal
  if j then j[#j + 1] = {tab, k, st[tab][k]} end
  st[tab][k] = v
end
function E.rollback(st, n)
  local j = st.journal
  for i = #j, n + 1, -1 do st[j[i][1]][j[i][2]] = j[i][3]; j[i] = nil end
end
-- What the logistic chests of the start hold of an item.
function E.count(st, name)
  local n = 0
  for _, c in pairs(E.surface().find_entities_filtered{type = "logistic-container", force = "player"}) do n = n + c.get_inventory(defines.inventory.chest).get_item_count(name) end
  return n
end
local dims = {}
function E.size(name, dir)
  local d = dims[name]
  if not d then local p = prototypes.entity[name]; d = {p.tile_width, p.tile_height}; dims[name] = d end
  if dir == 4 or dir == 12 then return d[2], d[1] end
  return d[1], d[2]
end
local size = E.size
local function each_tile(e, f)
  local w, h = size(e.n, e.d)
  local x0, y0 = floor(e.x - w / 2 + 0.01), floor(e.y - h / 2 + 0.01)
  for x = x0, x0 + w - 1 do for y = y0, y0 + h - 1 do if f(x * 4096 + y) then return true end end end
end
local FLUID = {pipe = true, ["pipe-to-ground"] = true, pumpjack = true, ["oil-refinery"] = true, ["chemical-plant"] = true, boiler = true,
  ["steam-engine"] = true, ["offshore-pump"] = true, pump = true, foundry = true, biochamber = true, ["storage-tank"] = true}
-- `pass`: a tag that does not count, e.g. ground reserved for a mine that comes later.
function E.free(st, ents, pass)
  for _, e in pairs(ents) do if each_tile(e, function(k) return st.occ[k] and st.occ[k] ~= pass end) then return false end end
  return true
end
function E.claim(st, ents)
  for _, e in pairs(ents) do
    local fluid = FLUID[e.n]
    each_tile(e, function(k) E.set(st, "occ", k, st.tag or true); if fluid then E.set(st, "fl", k, true) end end)
  end
end
function E.rect_free(st, x, y, w, h)
  for a = x, x + w - 1 do for b = y, y + h - 1 do if st.occ[a * 4096 + b] then return false end end end
  return true
end
function E.claim_rect(st, x, y, w, h)
  for a = x, x + w - 1 do for b = y, y + h - 1 do E.set(st, "occ", a * 4096 + b, st.tag or true) end end
end
-- Clear ground without ore: ore patches hold drills and their belts, nothing else.
function E.buildable(x, y, w, h) return T.clear(x, y, w, h) and T.any_ore(x, y, w, h) == 0 end

---------------------------------------------------------------- coverage
-- Any free spot near (tx, ty) for `name`, optionally within `reach` of (px, py).
function E.spot(st, tx, ty, name, rad, px, py, reach, ore_ok, wet)
  if not T.ready() then T.survey(E.surface()) end   -- the survey is not part of a save
  local w, h = size(name)
  local fx, fy = w % 2 == 1 and 0.5 or 0, h % 2 == 1 and 0.5 or 0
  tx, ty = floor(tx), floor(ty)
  for r = 0, rad do for dx = -r, r do for dy = -r, r do
    if max(abs(dx), abs(dy)) == r then
      local e = {n = name, x = tx + dx + fx, y = ty + dy + fy}
      local x0, y0 = floor(e.x - w / 2 + 0.01), floor(e.y - h / 2 + 0.01)
      if (not px or (e.x - px) ^ 2 + (e.y - py) ^ 2 <= reach * reach) and (T.clear(x0, y0, w, h) or wet and T.firm(x0, y0, w, h)) and not T.bad[x0 * 4096 + y0] and not T.bad[(x0 + w - 1) * 4096 + y0 + h - 1]
        and (ore_ok or T.any_ore(x0, y0, w, h) == 0) and E.free(st, {e}) then return e end
    end
  end end end
  -- in a marsh, failing dry ground: on landfill
  if T.wet and not wet then return E.spot(st, tx, ty, name, rad, px, py, reach, ore_ok, true) end
end

local WIRE = {["small-electric-pole"] = 7.5, ["medium-electric-pole"] = 9, ["big-electric-pole"] = 32, substation = 18}
E.WIRE = WIRE
local function node(st, e) st.grid[#st.grid + 1] = {x = e.x, y = e.y, r = WIRE[e.n], e = e} end
-- Shortest chain of medium poles from node c to within reach of (x, y): best-first over free tiles.
local RING = {}
for dx = -9, 9 do for dy = -9, 9 do local r = (dx * dx + dy * dy) ^ 0.5; if r >= 2 and r <= 9.5 then RING[#RING + 1] = {dx, dy} end end end
local function chain(st, c, x, y, r, steps)
  local open, seen = {{x = c.x, y = c.y, r = c.r, n = 0}}, {}
  local kind = st.pole or "medium-electric-pole"
  local span = WIRE[kind]
  for _ = 1, steps or st.pole and 1200 or 150 do
    local bi, bv
    for i, q in ipairs(open) do
      local v = q.n * (span - 0.4) + ((q.x - x) ^ 2 + (q.y - y) ^ 2) ^ 0.5
      if not bv or v < bv then bi, bv = i, v end
    end
    if not bi then return nil end
    local q = table.remove(open, bi)
    if ((q.x - x) ^ 2 + (q.y - y) ^ 2) ^ 0.5 <= min(q.r, r) then
      local out = {}
      while q.up do table.insert(out, 1, {n = kind, x = q.x, y = q.y}); q = q.up end
      return out
    end
    -- keep only the dozen free tiles that get closest, or the search drowns in near-identical spots
    local near = {}
    for _, o in ipairs(RING) do
      local tx, ty = floor(q.x) + o[1], floor(q.y) + o[2]
      local k = tx * 4096 + ty
      if not seen[k] and not st.occ[k] and not T.bad[k] and (tx + 0.5 - q.x) ^ 2 + (ty + 0.5 - q.y) ^ 2 <= min(q.r, span) ^ 2 and T.firm(tx, ty, 1, 1) then
        near[#near + 1] = {(tx + 0.5 - x) ^ 2 + (ty + 0.5 - y) ^ 2, tx, ty, k}
      end
    end
    table.sort(near, function(a, b) if a[1] ~= b[1] then return a[1] < b[1] end return a[4] < b[4] end)
    for i = 1, min(12, #near) do
      local c2 = near[i]
      seen[c2[4]] = true
      open[#open + 1] = {x = c2[2] + 0.5, y = c2[3] + 0.5, r = span, n = q.n + 1, up = q}
    end
  end
end
-- Fewest big poles from the grid to within reach of (x, y): breadth-first over free 2x2 spots, for pieces walled in by belts.
function E.span(st, x, y, r)
  local spots = {}
  local x0, y0 = floor(x), floor(y)
  for a = x0 - 66, x0 + 66, 2 do for b = y0 - 66, y0 + 66, 2 do
    if T.firm(a - 1, b - 1, 2, 2) and not st.occ[(a - 1) * 4096 + b - 1] and not st.occ[a * 4096 + b - 1] and not st.occ[(a - 1) * 4096 + b] and not st.occ[a * 4096 + b] then
      spots[#spots + 1] = {x = a, y = b}
    end
  end end
  local reach, q, head = min(r, 32) ^ 2, {}, 1
  for _, s in ipairs(spots) do if (s.x - x) ^ 2 + (s.y - y) ^ 2 <= reach then s.seen = true; q[#q + 1] = s end end
  while q[head] do
    local s = q[head]; head = head + 1
    for _, g in ipairs(st.grid) do
      if (g.x - s.x) ^ 2 + (g.y - s.y) ^ 2 <= min(g.r, 32) ^ 2 then
        local out = {}
        while s do out[#out + 1] = {n = "big-electric-pole", x = s.x, y = s.y}; s = s.up end
        return out, g
      end
    end
    for _, n in ipairs(spots) do
      if not n.seen and (n.x - s.x) ^ 2 + (n.y - s.y) ^ 2 <= 1024 then n.seen = true; n.up = s; q[#q + 1] = n end
    end
  end
end
-- While only wooden poles can be made (`st.pole`) nothing may hang from a better one.
local function firm_node(st, g) return not st.pole or not g.e or g.e.n == st.pole end
-- Poles joining a new pole to the planned grid. Returns the extra entities, already claimed.
function E.wire(st, x, y, r)
  local best
  for _, g in ipairs(st.grid) do if firm_node(st, g) then
    local d = ((g.x - x) ^ 2 + (g.y - y) ^ 2) ^ 0.5
    local v = d - min(g.r, r) + (g.road and 0 or 6)
    if not best or v < best.v then best = {v = v, g = g, d = d} end
  end end
  local out = {}
  if not best then return out end
  out.dep = best.g.e
  if best.d <= min(best.g.r, r) then return out end
  local c = best.g
  local function add(e) E.claim(st, {e}); node(st, e); out[#out + 1] = e; c = st.grid[#st.grid] end
  -- long gaps go on big poles, the rest on a chain of medium ones
  -- (the first base of a new game has only small ones)
  for _ = 1, st.pole and 0 or 12 do
    local d = ((c.x - x) ^ 2 + (c.y - y) ^ 2) ^ 0.5
    if d <= 26 then break end
    local put
    for _, k in ipairs{min(c.r, 32) - 1, min(c.r, 32) * 0.6} do
      put = put or E.spot(st, c.x + (x - c.x) * k / d, c.y + (y - c.y) * k / d, "big-electric-pole", 6, c.x, c.y, min(c.r, 32), true)
      if put and (put.x - x) ^ 2 + (put.y - y) ^ 2 > (d - 1) ^ 2 then put = nil end
    end
    if not put then break end
    add(put)
  end
  -- A second attempt from another pole starts afresh. What the first one put on paper goes with it, unless the new one hangs from just that:
  -- poles nobody builds would pass for part of the grid.
  local function afresh(g)
    for _, e in ipairs(out) do if e == g.e then return end end
    for _, e in ipairs(out) do
      for i = #st.grid, 1, -1 do if st.grid[i].e == e then table.remove(st.grid, i) end end
      each_tile(e, function(k) E.set(st, "occ", k, nil) end)
    end
    out = {dep = g.e}
  end
  local last = chain(st, c, x, y, r)
  if not last and not st.pole then
    local far
    last, far = E.span(st, x, y, r)
    if last then afresh(far) end
  end
  -- walled in on this side: from other poles nearby, and with more patience
  if not last then
    local list = {}
    for _, g in ipairs(st.grid) do if g ~= c and firm_node(st, g) then list[#list + 1] = {((g.x - x) ^ 2 + (g.y - y) ^ 2) ^ 0.5, g} end end
    table.sort(list, function(p, q) if p[1] ~= q[1] then return p[1] < q[1] end return p[2].x * 4096 + p[2].y < q[2].x * 4096 + q[2].y end)
    local tried = {c}
    for _, l in ipairs(list) do
      local g, new = l[2], true
      for _, q in ipairs(tried) do if abs(q.x - g.x) + abs(q.y - g.y) < 14 then new = false end end
      if new and not last and #tried < 8 then
        tried[#tried + 1] = g
        last = chain(st, g, x, y, r, 600)
        if last then afresh(g) end
      end
    end
    if not last then last = chain(st, c, x, y, r, 3000) end
  end
  if not last then local m, tags = {}, {}
    for a = floor(x) - 14, floor(x) + 14 do for b = floor(y) - 14, floor(y) + 6 do local o = st.occ[a * 4096 + b]; if type(o) == "string" then tags[o] = (tags[o] or 0) + 1 end end end
    for b = floor(y) - 14, floor(y) + 6 do local r = ""; for a = floor(x) - 14, floor(x) + 14 do local o = st.occ[a * 4096 + b]; r = r .. (o and (o == true and "#" or o:sub(1, 1)) or T.clear(a, b, 1, 1) and "." or "~") end m[#m + 1] = r end
    E.log{event = "wire_gap", x = x, y = y, from = {c.x, c.y}, map = m, tags = tags}; st.fail = (st.fail or 0) + 1; return out end
  for _, e in ipairs(last) do add(e) end
  return out
end
-- Register the poles of a block and join it to the grid once. The block then waits for the piece that powers it.
-- `temp`: the block will be taken down again, so nothing may ever hang from it.
function E.join(st, ents, temp, road)
  if not T.ready() then T.survey(E.surface()) end
  local best
  for _, e in ipairs(ents) do
    local r = WIRE[e.n]
    if r then
      for _, g in ipairs(st.grid) do if firm_node(st, g) then
        local v = ((g.x - e.x) ^ 2 + (g.y - e.y) ^ 2) ^ 0.5 - min(g.r, r) + (g.road and 0 or 6)
        if not best or v < best.v then best = {v = v, e = e, r = r} end
      end end
    end
  end
  local n0 = #st.grid
  if best then
    local w = E.wire(st, best.e.x, best.e.y, best.r)
    for _, p in ipairs(w) do p.noded = true; ents[#ents + 1] = p end
    for _, e in ipairs(ents) do e.dep = w.dep end
  end
  if temp then for i = #st.grid, n0 + 1, -1 do st.grid[i] = nil end
  else
    for _, e in ipairs(ents) do if WIRE[e.n] and not e.noded then e.noded = true; node(st, e) end end
    if road then for i = n0 + 1, #st.grid do st.grid[i].road = true end end
  end
end

-- Roboports in a line towards (x, y) until it lies within `reach` of one. 55 tiles for building, 23 for chests.
function E.cover(st, x, y, reach)
  if st.no_ports then return "p0" end
  -- roboports are for later and hang from better poles
  if st.pole then local was = st.pole; st.pole = nil; local k = E.cover(st, x, y, reach); st.pole = was; return k end
  for _ = 1, 24 do
    local best
    for _, q in ipairs(st.ports) do
      local d = max(abs(q.x - x), abs(q.y - y))
      if not best or d < best.d then best = {d = d, q = q} end
    end
    if best.d <= reach then return best.q.k end
    -- places kept free along a bus come first: they never stand in anyone's way
    local slot, sv
    for i, s in ipairs(st.slots or {}) do
      local d = max(abs(s[1].x - x), abs(s[1].y - y))
      if d < best.d - 25 or d <= reach then
        for _, q in ipairs(st.ports) do
          if max(abs(q.x - s[1].x), abs(q.y - s[1].y)) <= 49 and (not sv or d < sv) then sv = d; slot = {i = i, s = s, from = q.k} end
        end
      end
    end
    if slot then
      table.remove(st.slots, slot.i)
      local ents = {slot.s[1], slot.s[2]}
      E.join(st, ents, nil, true)
      local key = "p" .. #st.ports + (st.ports.off or 0)
      st.ports[#st.ports + 1] = {x = slot.s[1].x, y = slot.s[1].y, k = key}
      st.posts[key] = {}
      E.add(st, {kind = "port", key = key, ents = ents, frame = slot.from})
      goto again
    end
    do
    local q = best.q
    local f = min(1, 46 / best.d)
    local port
    for _, k in ipairs{f, f * 0.85, f * 0.7, f * 0.5} do
      port = port or E.spot(st, q.x + (x - q.x) * k, q.y + (y - q.y) * k, "roboport", k == f and 9 or 14)
      if port and (max(abs(port.x - q.x), abs(port.y - q.y)) > 49 or max(abs(port.x - x), abs(port.y - y)) >= best.d - 2) then port = nil end
    end
    -- nothing along the straight line: any free spot in reach of both ends
    if not port then
      local bv
      for a = floor(q.x) - 48, floor(q.x) + 48, 2 do for b = floor(q.y) - 48, floor(q.y) + 48, 2 do
        local v = max(abs(a - x), abs(b - y))
        if v < best.d - 1 and (not bv or v < bv) and T.firm(a - 2, b - 2, 4, 4) and T.any_ore(a - 2, b - 2, 4, 4) == 0 and E.free(st, {{n = "roboport", x = a, y = b}}) then bv = v; port = {n = "roboport", x = a, y = b} end
      end end
    end
    if not port then E.log{event = "port_gap", x = x, y = y, from = {q.x, q.y}}; st.fail = (st.fail or 0) + 1; return q.k end
    local ents = {port}
    E.claim(st, {port})
    -- a substation both powers the port and joins either pole type
    local pole = E.spot(st, port.x - 3, port.y, "big-electric-pole", 0) or E.spot(st, port.x + 3, port.y, "big-electric-pole", 0)
      or E.spot(st, port.x, port.y - 3, "big-electric-pole", 0) or E.spot(st, port.x, port.y + 3, "big-electric-pole", 0)
      or E.spot(st, port.x - 3, port.y, "medium-electric-pole", 3)
    if pole then
      E.claim(st, {pole})
      ents[#ents + 1] = pole
      E.join(st, ents, nil, true)
      local d = E.spot(st, port.x + 2.5, port.y + 2.5, "buffer-chest", 3)
      if d then E.claim(st, {d}); st.depot_site[#st.depot_site + 1] = {x = port.x, y = port.y, e = d, k = "p" .. #st.ports + (st.ports.off or 0)} end
    end
    local key = "p" .. #st.ports + (st.ports.off or 0)
    st.ports[#st.ports + 1] = {x = port.x, y = port.y, k = key}
    st.posts[key] = {}
    E.add(st, {kind = "port", key = key, ents = ents, frame = q.k})
    end
    ::again::
  end
end
local function port_for(st, e, prefer)
  if st.no_ports then return "p0" end
  local best
  for _, q in ipairs(st.ports) do
    local d = max(abs(q.x - e.x), abs(q.y - e.y))
    if d <= 53 then
      if q.k == prefer then return prefer end
      if not best or d < best.d then best = {d = d, k = q.k} end
    end
  end
  return best and best.k
end

---------------------------------------------------------------- units
-- Average electrical draw per entity, MW.
local MW = {["electric-mining-drill"] = 0.09, ["electric-furnace"] = 0.18, ["assembling-machine-1"] = 0.075, ["assembling-machine-2"] = 0.15, ["assembling-machine-3"] = 0.375,
  ["chemical-plant"] = 0.21, ["oil-refinery"] = 0.42, lab = 0.06, inserter = 0.008, ["long-handed-inserter"] = 0.008, ["fast-inserter"] = 0.02, pumpjack = 0.09, pump = 0.03, roboport = 0.1, ["rocket-silo"] = 3}
E.MW = MW
-- Landfill for whatever stands in a marsh: a piece of its own that this one waits for.
local function fill(st, u)
  local tiles, seen = {}, {}
  for _, e in pairs(u.ents) do each_tile(e, function(k)
    if T.wet[k] and not seen[k] and not (st.filled and st.filled[k]) then seen[k] = true; local x = floor(k / 4096 + 0.5); tiles[#tiles + 1] = {x, k - x * 4096} end
  end) end
  if #tiles == 0 then return end
  st.filled = st.filled or {}
  for k in pairs(seen) do st.filled[k] = true end
  local f = E.add(st, {kind = "fill", ents = {}, tiles = tiles, tile = "landfill", extra = {landfill = #tiles}, frame = u.frame})
  st.landfill = (st.landfill or 0) + #tiles
  return f.id
end
function E.add(st, u)
  if T.wet and #u.ents > 0 then
    local id = fill(st, u)
    if id then u.deps = u.deps or {}; u.deps[id] = true end
  end
  -- An engineer needs only the pole of a roboport: the wires of everything around hang from it. The port itself waits until the chain from the mall gets
  -- there (fleet.lua): fifteen that stood wherever something was being built, in four nets, once cost seven hundred red circuits and served nobody.
  local wait
  if u.kind == "port" and st.hand and st.wait_ports and not u.waited and u.key ~= "p0" then
    local rest = {}
    for _, e in pairs(u.ents) do if e.n == "roboport" then wait = {e = e, key = u.key, frame = u.frame}; st.wait_ports[#st.wait_ports + 1] = wait else rest[#rest + 1] = e end end
    if #rest == 0 then return end
    u.ents, u.kind = rest, "road"
  end
  u.id = #st.units + 1
  if wait then wait.road = u.id end
  u.gives, u.chunk, u.lane, u.stage = st.gives, st.chunk, st.lane_now, st.stage
  u.bom = {}
  for _, e in pairs(u.ents) do
    local item = e.item or e.n
    u.bom[item] = (u.bom[item] or 0) + 1
  end
  for n, q in pairs(u.extra or {}) do u.bom[n] = (u.bom[n] or 0) + q end
  -- (only what stands here draws power, not what a rocket takes away)
  local w = 0
  for _, e in pairs(u.ents) do w = w + (MW[e.item or e.n] or 0) end
  -- a swap adds only the difference; every speed module adds half of its machine's draw
  if u.swap then for _, e in pairs(u.ents) do w = w - (MW[e.was] or 0) end end
  for _, q in ipairs(u.mods or {}) do w = w + 0.5 * q.slots * (MW[q.n] or 0) end
  u.mw = w
  st.plan_mw = (st.plan_mw or 1) + w
  for _, e in pairs(u.ents) do
    e.unit = u.id
    if e.dep and e.dep.unit and e.dep.unit ~= u.id then u.deps = u.deps or {}; u.deps[e.dep.unit] = true end
  end
  st.units[u.id] = u
  if u.kind == "port" then st.posts[u.key].unit = u.id end
  st.queue[#st.queue + 1] = u.id
  st.planned[u.kind] = (st.planned[u.kind] or 0) + 1
  return u
end
-- Queue a block: joined to the grid, covered by roboports, cut into pieces one port can build.
-- `size` caps a piece. Every piece carries the block's tag.
function E.emit(st, kind, ents, opt)
  opt = opt or {}
  -- on wooden poles: the same places, and a few more (`wood`) where the shorter reach leaves a gap
  local list = {}
  for _, e in ipairs(ents) do
    if e.wood == nil or st.pole then
      if st.pole and (e.n == "medium-electric-pole" or e.n == "big-electric-pole") then e.x, e.y, e.n = floor(e.x) + 0.5, floor(e.y) + 0.5, st.pole end
      list[#list + 1] = e
    end
  end
  for i = #ents, 1, -1 do ents[i] = nil end
  for i, e in ipairs(list) do ents[i] = e end
  E.claim(st, ents)
  if not opt.nowire then E.join(st, ents) end
  local part, key, last = {}, nil, nil
  local function flush()
    if #part > 0 then
      -- poles are a piece of their own: whatever hangs from them must not wait for machines nobody can pay for yet
      local poles, rest, chest = {}, {}, false
      for _, e in ipairs(part) do
        if WIRE[e.n] then poles[#poles + 1] = e else rest[#rest + 1] = e end
        if e.n == "passive-provider-chest" then chest = true end
      end
      if #poles > 0 then last = E.add(st, {kind = kind, ents = poles, frame = key, tag = opt.tag, poles = true}) end
      if #rest > 0 then last = E.add(st, {kind = kind, ents = rest, frame = key, tag = opt.tag, vital = opt.vital and chest or nil}) end
      if last.vital then st.vital_open = (st.vital_open or 0) + 1 end
      part = {}
    end
  end
  for _, e in ipairs(ents) do
    local k = port_for(st, e, key)
    if not k then E.cover(st, e.x, e.y, 50); k = port_for(st, e, key) end
    if k ~= key or #part >= (opt.size or 24) then flush() end
    key = k
    part[#part + 1] = e
  end
  flush()
  -- the pumps of a long pipeline each want a pole
  if opt.nowire then for _, e in ipairs(ents) do if e.n == "pump" then
    local pole = E.spot(st, e.x, e.y, "medium-electric-pole", 4)
    if pole then E.emit(st, kind, {pole}) else E.log{event = "wire_gap", x = e.x, y = e.y, what = "pump"}; st.fail = (st.fail or 0) + 1 end
  end end end
  return last
end

-- Swap standing entities for better ones, or fill module slots. Robots do both and take the old part back to storage.
-- list: planned entities {n, x, y, d}; `to` maps the old name to the new one.
function E.upgrade(st, kind, list, to, tag)
  local part = {}
  local function flush() if #part > 0 then E.add(st, {kind = kind, ents = part, swap = true, tag = tag}); part = {} end end
  for _, e in ipairs(list) do
    local n = to[e.n]
    if n then
      part[#part + 1] = {n = n, was = e.n, x = e.x, y = e.y, d = e.d, io = e.io, recipe = e.recipe, orig = e.ent}
      if #part >= 20 then flush() end
    end
  end
  flush()
end
function E.modules(st, kind, list, item, tag)
  local part, n = {}, 0
  local function flush() if #part > 0 then E.add(st, {kind = kind, ents = {}, mods = part, item = item, extra = {[item] = n}, tag = tag}); part, n = {}, 0 end end
  for _, e in ipairs(list) do
    local slots = prototypes.entity[e.n].module_inventory_size or 0
    if e.e and e.e.valid and e.e.name == e.n and e.e.get_module_inventory() and e.e.get_module_inventory().get_item_count(item) >= slots then slots = 0 end
    if slots > 0 then part[#part + 1] = {n = e.n, x = e.x, y = e.y, slots = slots}; n = n + slots; if n >= 16 then flush() end end
  end
  flush()
end
local function request_modules(s, u)
  for _, q in ipairs(u.mods) do
    local m = s.find_entity(q.n, {q.x, q.y})
    if m then
      local inv = m.get_module_inventory()
      -- a lesser module goes out as the better one comes in
      local items, old = {}, {}
      for i = 1, #inv do
        local x = inv[i].valid_for_read and inv[i].name
        if x ~= u.item then
          items[#items + 1] = {inventory = inv.index, stack = i - 1, count = 1}
          if x then old[x] = old[x] or {}; table.insert(old[x], {inventory = inv.index, stack = i - 1, count = 1}) end
        end
      end
      if #items > 0 and not s.find_entities_filtered{name = "item-request-proxy", position = m.position, radius = 0.5, limit = 1}[1] then
        local out = {}
        for n, l in pairs(old) do out[#out + 1] = {id = {name = n}, items = {in_inventory = l}} end
        s.create_entity{name = "item-request-proxy", position = m.position, force = E.force(), target = m, modules = {{id = {name = u.item}, items = {in_inventory = items}}}, removal_plan = #out > 0 and out or nil}
      end
    end
  end
end

-- What lies about and goes when something is built there: trees, rocks and the wreck a new game begins with.
local WRECK
function E.litter(s, area)
  if not WRECK then WRECK = {}; for n in pairs(prototypes.entity) do if n:find("^crash%-site") and prototypes.entity[n].mineable_properties.minable then WRECK[#WRECK + 1] = n end end end
  local list = s.find_entities_filtered{area = area, type = {"tree", "simple-entity", "plant"}}
  for _, o in pairs(s.find_entities_filtered{area = area, name = WRECK}) do list[#list + 1] = o end
  return list
end
-- What an arm may take. It has to be on the blueprint already: an arm that stands for a moment without it picks up anything, and may never get rid of it.
function E.filter(x, e)
  x.use_filters = true
  for i, n in ipairs(type(e.filter) == "table" and e.filter or {e.filter}) do x.set_filter(i, n) end
  if e.but then x.inserter_filter_mode = "blacklist" end
end
-- What a requester chest keeps in stock.
function E.ask(x, ask)
  local point = x.get_requester_point()
  local sec, i = point.sections[1] or point.add_section(), 0
  for n, q in pairs(ask) do i = i + 1; sec.set_slot(i, {value = {type = "item", name = n, quality = "normal", comparator = "="}, min = q}) end
end
function E.ghost(s, e, force)
  local g = s.create_entity{name = "entity-ghost", inner_name = e.n, position = {e.x, e.y}, direction = e.d, force = force or E.force(), type = e.io}
  if g and e.filter then E.filter(g, e) end
  return g
end
function E.place(st, u)
  local s = E.surface()
  -- (what is laid aside for the freighter has a book of its own: the platform rewrites the other one as long as it is being built)
  local book = u.own == "ship" and st.aside or st.reserved
  for n, q in pairs(u.keep or {}) do book[n] = (book[n] or 0) + q end
  if u.mods then
    request_modules(s, u)
    u.placed = game.tick; st.active[#st.active + 1] = u.id
    return
  end
  if u.swap then
    for _, e in pairs(u.ents) do
      local x = s.find_entity(e.was, {e.x, e.y})
      if x then x.order_upgrade{target = e.n, force = E.force()} end
    end
    u.placed = game.tick; st.active[#st.active + 1] = u.id
    return
  end
  if u.remove then
    -- without a `drain` everything goes at once
    if not u.drain then for _, e in pairs(u.remove) do
      local x = s.find_entity(e.n, {e.x, e.y})
      if x then x.order_deconstruction(E.force()) end
    end end
    u.placed = game.tick; st.active[#st.active + 1] = u.id
    return
  end
  for _, t in pairs(u.tiles or {}) do s.create_entity{name = "tile-ghost", inner_name = u.tile, position = {t[1] + 0.5, t[2] + 0.5}, force = E.force()} end
  for _, e in pairs(u.ents) do
    -- a bigger machine on the place of a smaller one: that one goes first
    if e.over then local x = s.find_entity(e.over.n, {e.over.x, e.over.y}); if x and (not st.hand or st.hand.away) then x.order_deconstruction(E.force()) end end
    local w, h = size(e.n, e.d)
    local area = {{e.x - w / 2, e.y - h / 2}, {e.x + w / 2, e.y + h / 2}}
    for _, o in pairs(E.litter(s, area)) do o.order_deconstruction(E.force()) end
    E.ghost(s, e)
  end
  u.placed = game.tick
  st.active[#st.active + 1] = u.id
end

-- Empty stacks in the storage chests: robots with nowhere to put their load hover with it for ever.
function E.room()
  local free, n = 0, 0
  for _, c in pairs(E.surface().find_entities_filtered{name = "storage-chest", force = "player"}) do n = n + 1; free = free + c.get_inventory(defines.inventory.chest).count_empty_stacks() end
  return free, n
end
-- Slow robots carry off one or two items a trip, and the start has a single storage chest. Whatever still lies in a cell when it goes
-- keeps them busy for ages, and ore stays in that chest for good. So the drills go first; the chest takes all it can, which lets the furnaces
-- smelt what they hold; then they go; the chest follows when the mall has drunk it nearly empty. Only when a mine waits for the ground (`urgent`)
-- do robots carry the rest away, and only when storage has room for it.
local function take_down(stand, age, drain, urgent)
  local f, hot, left = E.force(), 0, 0
  for _, x in ipairs(stand) do
    if x.type == "mining-drill" and not x.to_be_deconstructed() then x.order_deconstruction(f) end
    if x.type == "logistic-container" then x.get_inventory(defines.inventory.chest).set_bar() end
    if x.type == "furnace" and not x.to_be_deconstructed() then
      if age > 600 and x.get_inventory(defines.inventory.crafter_input).is_empty() and x.get_output_inventory().is_empty() and not x.is_crafting() or age > 4 * drain then x.order_deconstruction(f) else hot = hot + 1 end
    end
  end
  for _, x in ipairs(stand) do
    if x.type == "inserter" and hot == 0 and not x.to_be_deconstructed() then x.order_deconstruction(f) end
    if x.type == "logistic-container" and hot == 0 and not x.to_be_deconstructed() then
      local inv = x.get_inventory(defines.inventory.chest)
      local q = inv.get_item_count()
      if q <= 50 or age > 2 * drain and (q <= 200 or urgent) and E.room() > #inv - inv.count_empty_stacks() + 12 then x.order_deconstruction(f) end
    end
    if x.type ~= "electric-pole" then left = left + 1 end
  end
  for _, x in ipairs(stand) do if left == 0 and not x.to_be_deconstructed() then x.order_deconstruction(f) end end
end
-- Notes down what makes power as it is built (see `generation`).
function E.stands(st, x) local l = st.powers and st.powers[x.name]; if l then l[#l + 1] = x end end
function E.track(st, finish)
  local s = E.surface()
  local keep = {}
  -- `lost`: of pieces that have been open for two minutes
  st.ghosted, st.lost = {}, {}
  -- the engineer notes down what it has built; the ground is only searched now and then
  st.look = (st.look or 0) + 1
  local blind = st.hand and not st.robots_up and st.look % 20 ~= 0
  for _, id in ipairs(st.active) do
    local u = st.units[id]
    local open, late = 0, game.tick - u.placed > 7200
    local function lacks(n, q) st.ghosted[n] = (st.ghosted[n] or 0) + q; if late then st.lost[n] = (st.lost[n] or 0) + q end end
    if u.remove then
      local stand = {}
      for _, e in pairs(u.remove) do
        local x = s.find_entity(e.n, {e.x, e.y})
        if x then open = open + 1; stand[#stand + 1] = x end
      end
      if u.drain then take_down(stand, game.tick - u.placed, u.drain, u.urgent and game.tick - u.urgent > u.drain) end
    end
    for _, e in pairs(u.ents) do
      if not (e.e and e.e.valid) then
        e.e = not blind and s.find_entity(e.n, {e.x, e.y}) or nil
        if e.e then E.stands(st, e.e) else
          open = open + 1
          lacks(e.n, 1)
          if blind then goto next end
          local old = u.swap and s.find_entity(e.was, {e.x, e.y})
          if old then
            if (game.tick - u.placed) % 1800 < st.cfg.plan_every and not old.to_be_upgraded() then old.order_upgrade{target = e.n, force = E.force()} end
            goto next
          end
          -- a blueprint placed before its roboport had power can stay unnoticed: put it down again
          -- (only while robots are free: a slow one is on its way for minutes, and would carry its load back)
          -- (a robot needs four thousand ticks to the second bus. Every 3,600 the plan was taken away from under all of them: a hundred and eighty placed twelve
          -- pieces in the time that ought to have been enough for hundreds, the rest carried their belts home again)
          if (game.tick - u.placed) % 3600 < st.cfg.plan_every and game.tick > u.placed + 3500 and not st.robots_out then
            for _, g in pairs(s.find_entities_filtered{ghost_name = e.n, position = {e.x, e.y}, radius = 0.6}) do
              if not st.hand or not st.robots_up or g.is_registered_for_construction() then g.destroy() end
            end
          end
          if (game.tick - u.placed) % 1200 < st.cfg.plan_every and game.tick > u.placed + 600
            and not s.find_entities_filtered{ghost_name = e.n, position = {e.x, e.y}, radius = 0.6, limit = 1}[1] then
            E.ghost(s, e)
          end
        end
      end
      ::next::
    end
    for _, t in pairs(u.tiles or {}) do if s.get_tile(t[1], t[2]).collides_with("water_tile") then
      open = open + 1
      if (game.tick - u.placed) % 3600 < st.cfg.plan_every and game.tick > u.placed + 3500 then s.create_entity{name = "tile-ghost", inner_name = u.tile, position = {t[1] + 0.5, t[2] + 0.5}, force = E.force()} end
    end end
    -- (the engineer still has them, or they are lost and must be made again)
    -- (`free`: parts for pieces that count them already)
    for _, l in ipairs(u.loads or {}) do if l.q > 0 then open = open + 1; if not l.free then lacks(l.n, l.q) end end end
    for _, l in ipairs(u.takes or {}) do if l.q > 0 then open = open + 1 end end
    for _, e in ipairs(u.fold or {}) do if s.find_entity(e.n, {e.x, e.y}) then open = open + 1 end end
    if u.mods then
      for _, q in ipairs(u.mods) do
        local m = s.find_entity(q.n, {q.x, q.y})
        local lack = m and q.slots - m.get_module_inventory().get_item_count(u.item) or 0
        if lack > 0 then open = open + 1; lacks(u.item, lack) end
      end
      if open > 0 and (game.tick - u.placed) % 1800 < st.cfg.plan_every then request_modules(s, u) end
    end
    if open == 0 then
      u.done = game.tick
      st.built[u.kind] = (st.built[u.kind] or 0) + 1
      if u.kind == "port" then st.posts[u.key].active = true end
      finish(st, u)
    else u.open = open; keep[#keep + 1] = id end
  end
  st.active = keep
end
-- What is still in line, without the steps that were put off until there is a way to space.
E.LATER = 1000
function E.line(st)
  local n = 0
  for _, id in ipairs(st.queue) do if (st.units[id].stage or 0) < E.LATER then n = n + 1 end end
  return n
end
-- Poles stop wiring themselves to a neighbour that already carries five wires, so hub poles leave new pieces dark.
-- Like a blueprint, wire them explicitly: every pole off the main grid is joined to one that is on it.
-- A pole of the main grid: a substation of the test base, or the first pole of the first plant.
function E.anchor(st)
  if not (st.anchor and st.anchor.valid) then
    if st.hand then
      for _, e in pairs(st.root and st.units[st.root].ents or {}) do if WIRE[e.n] and e.e and e.e.valid then st.anchor = e.e end end
    else st.anchor = E.surface().find_entities_filtered{name = "substation", force = "player", limit = 1}[1] end
  end
  return st.anchor and st.anchor.valid and st.anchor or nil
end
-- Poles that lost the main grid, because one that linked them was taken down.
function E.strays(st)
  local a = E.anchor(st)
  if not a then return end
  local main = a.electric_network_id
  st.dark = {}
  for _, u in ipairs(st.units) do if u.done and not u.remove then for _, e in pairs(u.ents) do
    if WIRE[e.n] and e.e and e.e.valid and e.e.electric_network_id ~= main then st.dark[#st.dark + 1] = e.e end
  end end end
end
function E.light(st)
  local s = E.surface()
  if not E.anchor(st) then return end
  local main, keep = st.anchor.electric_network_id, {}
  local copper = defines.wire_connector_id.pole_copper
  for _, e in ipairs(st.dark) do if e.valid then
    if e.electric_network_id ~= main then
      local a, done = e.get_wire_connector(copper, true), false
      for _, o in ipairs(s.find_entities_filtered{type = "electric-pole", force = "player", position = e.position, radius = min(WIRE[e.name] or 9, 32)}) do
        if not done and o ~= e and o.electric_network_id == main then
          local b = o.get_wire_connector(copper, true)
          if a.can_wire_reach(b) and a.connect_to(b) then done = true end
        end
      end
      if not done then keep[#keep + 1] = e end
    end
  end end
  st.dark = keep
end
return E
