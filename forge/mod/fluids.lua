-- Path: forge/mod/fluids.lua | Purpose: Pipe routing and the oil/plastic strip layout.
local T = require("terrain")
local L = require("lattice")
local F = {}
local floor, abs, min, max = math.floor, math.abs, math.min, math.max
local ent = L.ent
local DX, DY = {0, 1, 0, -1}, {-1, 0, 1, 0}
local DIR = {defines.direction.north, defines.direction.east, defines.direction.south, defines.direction.west}
local HOP = 10
local function k2(x, y) return x * 4096 + y end

-- Lane tiles are reserved for pipes; elsewhere in the industrial zone a pipe end blocks a cell.
local function tile_cost(st, x, y)
  local rx, ry = (x - st.px) % L.PX, (y - st.py) % L.PY
  if rx == 18 or rx == 23 or ry >= 45 then return 0 end
  if max(abs(x - st.hub.x), abs(y - st.hub.y)) < 150 then return 4 end
  return 0
end

-- A* over (tile, incoming direction). starts: {x, y, d}; goal(x, y, d) -> true when the tile completes the route.
-- Returns entities from start to goal, or nil. The goal tile itself always gets a plain pipe.
local function search_pipe(st, starts, gx, gy, ban, open_start)
  local open, n = {}, 0
  local function push(f, node)
    n = n + 1; local i = n
    while i > 1 do local p = floor(i / 2); if open[p][1] <= f then break end open[i] = open[p]; i = p end
    open[i] = {f, node}
  end
  local function pop()
    local top, last = open[1][2], open[n]; open[n] = nil; n = n - 1
    if n > 0 then
      local i = 1
      while true do
        local c = i * 2
        if c > n then break end
        if c < n and open[c + 1][1] < open[c][1] then c = c + 1 end
        if open[c][1] >= last[1] then break end
        open[i] = open[c]; i = c
      end
      open[i] = last
    end
    return top
  end
  local function h(x, y) return (abs(x - gx) + abs(y - gy)) * 0.35 end
  local function ok(x, y) return not st.occ[k2(x, y)] and not ban[k2(x, y)] and T.clear(x, y, 1, 1) end
  local function lonely(x, y, d)
    for q = 1, 4 do
      if q ~= (d + 1) % 4 + 1 and st.fl[k2(x + DX[q], y + DY[q])] and not (x + DX[q] == gx and y + DY[q] == gy) then return false end
    end
    return true
  end
  local best = {}
  for _, s in pairs(starts) do
    if ok(s[1], s[2]) then push(h(s[1], s[2]), {x = s[1], y = s[2], d = s[3], g = 0, tag = s.tag}) end
  end
  -- a goal walled in on every side would make the search flood the map; and effort scales with distance
  local open_side = false
  for q = 1, 4 do if ok(gx + DX[q], gy + DY[q]) then open_side = true end end
  local far = 0
  for _, s in pairs(starts) do far = max(far, abs(s[1] - gx) + abs(s[2] - gy)); if s[1] == gx and s[2] == gy then open_side = true end end
  if not open_side then F.why = "goal enclosed"; return nil end
  local limit = 15000 + 250 * far
  local steps, near = 0, nil
  F.why = "no legal start"
  while n > 0 do
    local c = pop()
    local key = k2(c.x, c.y) * 4 + c.d - 1
    if not best[key] then
      best[key] = true
      steps = steps + 1
      if steps > limit then F.why = "budget"; return nil end
      if not near or h(c.x, c.y) < near then near = h(c.x, c.y); F.why = {steps = steps, x = c.x, y = c.y} end
      if c.x == gx and c.y == gy then
        local out, node = {ent("pipe", gx + 0.5, gy + 0.5)}, c
        while node do
          if node.e then
            for _, e in pairs(node.e) do out[#out + 1] = e end
            if node.e[2] then out.spans = out.spans or {}; out.spans[#out.spans + 1] = node.e end
          end; if not node.from then return out, node.tag end; node = node.from end
      end
      local function go(x, y, d, g, e)
        if ok(x, y) and not best[k2(x, y) * 4 + d - 1] then push(g + h(x, y), {x = x, y = y, d = d, g = g, from = c, e = e, tag = c.tag}) end
      end
      if lonely(c.x, c.y, c.d) then
        local base = c.g + 1 + tile_cost(st, c.x, c.y)
        for d = 1, 4 do
          if d ~= (c.d + 1) % 4 + 1 then go(c.x + DX[d], c.y + DY[d], d, base, {ent("pipe", c.x + 0.5, c.y + 0.5)}) end
        end
      end
      local axis = DX[c.d] ~= 0 and "x" or "y"
      local reach = st.ug[axis .. k2(c.x, c.y)] and 0 or HOP
      for k = 1, HOP do if k <= reach and st.ug[axis .. k2(c.x + DX[c.d] * k, c.y + DY[c.d] * k)] then reach = k - 1 end end
      if open_start and not c.from then reach = 0 end   -- the first tile stays a plain pipe, so later wells can join it
      for k = 2, reach do
        local ex, ey = c.x + DX[c.d] * k, c.y + DY[c.d] * k
        if ok(ex, ey) then
          go(ex + DX[c.d], ey + DY[c.d], c.d, c.g + 3.2 + tile_cost(st, c.x, c.y) + tile_cost(st, ex, ey),
            {ent("pipe-to-ground", c.x + 0.5, c.y + 0.5, DIR[(c.d + 1) % 4 + 1]), ent("pipe-to-ground", ex + 0.5, ey + 0.5, DIR[c.d])})
        end
      end
    end
  end
end

-- Belt route from tile (sx, sy) entered with heading sd to tile (gx, gy), leaving it with heading gd.
-- Yellow undergrounds hop up to 5 tiles; buried spans on one axis never overlap.
local function search_belt(st, sx, sy, sd, gx, gy, gd, ban)
  local heap, n = {}, 0
  local function push(f, node)
    n = n + 1; local i = n
    while i > 1 do local p = floor(i / 2); if heap[p][1] <= f then break end heap[i] = heap[p]; i = p end
    heap[i] = {f, node}
  end
  local function pop()
    local top, last = heap[1][2], heap[n]; heap[n] = nil; n = n - 1
    if n > 0 then
      local i = 1
      while true do
        local c = i * 2
        if c > n then break end
        if c < n and heap[c + 1][1] < heap[c][1] then c = c + 1 end
        if heap[c][1] >= last[1] then break end
        heap[i] = heap[c]; i = c
      end
      heap[i] = last
    end
    return top
  end
  local function h(x, y) return abs(x - gx) + abs(y - gy) end
  local function ok(x, y) return not st.occ[k2(x, y)] and not ban[k2(x, y)] and T.clear(x, y, 1, 1) end
  local best, steps = {}, 0
  if not ok(sx, sy) or not ok(gx, gy) then return nil end
  push(h(sx, sy), {x = sx, y = sy, d = sd, g = 0})
  while n > 0 do
    local c = pop()
    local key = k2(c.x, c.y) * 4 + c.d - 1
    if not best[key] then
      best[key] = true
      steps = steps + 1
      if steps > 20000 + 300 * (abs(sx - gx) + abs(sy - gy)) then return nil end
      if c.x == gx and c.y == gy and c.d ~= (gd + 1) % 4 + 1 then
        local out, node = {ent("transport-belt", gx + 0.5, gy + 0.5, DIR[gd])}, c
        while node do
          if node.e then
            for q = #node.e, 1, -1 do out[#out + 1] = node.e[q] end
            if node.e[2] then out.spans = out.spans or {}; out.spans[#out.spans + 1] = node.e end
          end
          node = node.from
        end
        return out
      end
      local function go(x, y, d, g, e)
        if ok(x, y) and not best[k2(x, y) * 4 + d - 1] then push(g + h(x, y), {x = x, y = y, d = d, g = g, from = c, e = e}) end
      end
      for d = 1, 4 do
        if d ~= (c.d + 1) % 4 + 1 then
          go(c.x + DX[d], c.y + DY[d], d, c.g + 1 + (d ~= c.d and 0.3 or 0) + tile_cost(st, c.x, c.y) * 0.3, {ent("transport-belt", c.x + 0.5, c.y + 0.5, DIR[d])})
        end
      end
      local axis = DX[c.d] ~= 0 and "x" or "y"
      for k = 1, 5 do
        local ex, ey = c.x + DX[c.d] * k, c.y + DY[c.d] * k
        if st.ugb[axis .. k2(ex, ey)] or st.ugb[axis .. k2(c.x, c.y)] then break end
        if k >= 2 and ok(ex, ey) then
          local a, b = ent("underground-belt", c.x + 0.5, c.y + 0.5, DIR[c.d]), ent("underground-belt", ex + 0.5, ey + 0.5, DIR[c.d])
          a.io, b.io = "input", "output"
          go(ex + DX[c.d], ey + DY[c.d], c.d, c.g + k + 6, {a, b})
        end
      end
    end
  end
end

-- A path may cross itself inside one search. Accept only routes whose tiles and buried spans are disjoint;
-- otherwise forbid the offending tile and search again. `buried` is the span registry for that carrier.
local function settle(search, buried)
  local ban = {}
  for _ = 1, 12 do
    local out, tag = search(ban)
    if not out then return nil end
    local used, span, bad = {}, {}, nil
    for i, e in ipairs(out) do
      local k = k2(floor(e.x), floor(e.y))
      if used[k] then bad = k; break end
      used[k] = true
    end
    for _, s in ipairs(out.spans or {}) do
      if bad then break end
      local a, b = s[1], s[2]
      local axis = a.y == b.y and "x" or "y"
      for x = floor(min(a.x, b.x)), floor(max(a.x, b.x)) do for y = floor(min(a.y, b.y)), floor(max(a.y, b.y)) do
        local k = axis .. k2(x, y)
        if span[k] then bad = k2(floor(a.x), floor(a.y)) end
        span[k] = true
      end end
    end
    if not bad then
      for k in pairs(span) do buried[k] = true end
      out.spans = nil
      return out, tag
    end
    ban[bad] = true
  end
end
function F.route(st, starts, gx, gy, open_start) return settle(function(ban) return search_pipe(st, starts, gx, gy, ban, open_start) end, st.ug) end
function F.route_belt(st, sx, sy, sd, gx, gy, gd) return settle(function(ban) return search_belt(st, sx, sy, sd, gx, gy, gd, ban) end, st.ugb) end

-- Oil strip: 23 rows centred on the half (rows 11..33). x is mirrored so crude always enters from the aisle.
-- part 1: pipe rows + first refinery; parts 2..6: further refineries; plastic cells come from F.chem_cell.
function F.oil_part(hx, oy, side, part)
  local function X(x) return side == 0 and hx + x or hx + 17 - x end
  local y0 = oy + 11
  local e = {}
  local function pipe(x, y) e[#e + 1] = ent("pipe", X(x) + 0.5, y0 + y + 0.5) end
  local function refinery(k, bottom)
    -- tiles 10..14, 5..9, 0..4 counted from the aisle inwards
    local cx = 12 - 5 * k
    e[#e + 1] = ent("oil-refinery", X(cx) + 0.5, y0 + (bottom and 19.5 or 3.5), bottom and defines.direction.north or defines.direction.south)
    e[#e].recipe = "basic-oil-processing"
  end
  if part == 1 then
    -- the third upper slot stays open: water comes down through it to the sulfur plant
    for x = 6, 17 do pipe(x, 0) end
    for x = 2, 15 do pipe(x, 6) end
    refinery(0)
  elseif part == 2 then refinery(1)
  elseif part == 3 then
    for y = 1, 22 do pipe(17, y) end
    for x = 0, 16 do pipe(x, 22) end
    for x = 0, 15 do pipe(x, 16) end
    for y = 7, 15 do pipe(15, y) end
    refinery(0, true)
  else refinery(part - 3, true) end
  return e
end
-- Water arrives at the tile above the sulfur plant's own inlet pipe.
function F.sulfur_water(hx, oy) return hx, oy + 16, ent("pipe", hx + 0.5, oy + 17.5) end

-- Nearest legal offshore pump site to (gx, gy): returns pump entity, first pipe tile and heading.
function F.shore(surface, st, gx, gy)
  local proto = prototypes.entity["offshore-pump"].fluidbox_prototypes[1].pipe_connections[1]
  local best
  for _, t in pairs(surface.find_tiles_filtered{area = {{-T.R + 40, -T.R + 40}, {T.R - 40, T.R - 40}}, collision_mask = "water_tile"}) do
    local wx, wy = t.position.x, t.position.y
    local d = abs(wx - gx) + abs(wy - gy)
    if not best or d < best.d then
      for try = 0, 19 do
        local q = try % 4 + 1
        local side = floor(try / 4)              -- the water tile itself, then its four neighbours
        local x, y = wx + (side > 0 and DX[side] or 0), wy + (side > 0 and DY[side] or 0)
        if surface.can_place_entity{name = "offshore-pump", position = {x + 0.5, y + 0.5}, direction = DIR[q], force = "player", build_check_type = defines.build_check_type.manual} then
          local dq = (floor(proto.direction / 4) + q - 1) % 4 + 1
          local ox, oy = x + DX[dq], y + DY[dq]
          if T.clear(ox, oy, 1, 1) and not st.occ[k2(ox, oy)] and not st.occ[k2(x, y)] and not st.occ[k2(ox + DX[dq], oy + DY[dq])] then best = {d = d + 0.01, e = ent("offshore-pump", x + 0.5, y + 0.5, DIR[q]), x = ox, y = oy, q = dq}; break end
        end
      end
    end
  end
  return best
end
function F.oil_entry(hx, oy, side) return side == 0 and hx + 18 or hx - 1, oy + 11 end

-- Chemical pair sharing chests, between the two gas rows.
function F.chem_pair(hx, oy, side, c)
  local y = oy + 11 + 7
  local function X(x) return side == 0 and hx + x or hx + 17 - x end
  local rx = X(3 * c + 1) + 0.5
  local px = X(3 * c + (c <= 2 and 0 or 2)) + 0.5
  local N, S = defines.direction.north, defines.direction.south
  return {
    req = ent("requester-chest", rx, y + 4.5), prov = ent("passive-provider-chest", px, y + 4.5),
    a = {ent("chemical-plant", rx, y + 1.5, N), ent("inserter", rx, y + 3.5, S), ent("inserter", px, y + 3.5, N)},
    b = {ent("chemical-plant", rx, y + 7.5, S), ent("inserter", rx, y + 5.5, N), ent("inserter", px, y + 5.5, S)},
  }
end

local JACK = {{1, -2}, {2, 1}, {-1, 2}, {-2, -1}}
-- Output tile and heading for each pumpjack direction (1 north .. 4 west).
function F.jack_out(wx, wy, q) return floor(wx) + JACK[q][1], floor(wy) + JACK[q][2], q end
F.DIR = DIR
return F
