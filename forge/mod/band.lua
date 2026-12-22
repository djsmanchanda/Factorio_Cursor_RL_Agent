-- Path: forge/mod/band.lua | Purpose: Belt-fed copper -> cable -> circuit -> advanced circuit band, laid along one lattice row.
--
-- One 15-row strip runs through consecutive halves in the direction of flow:
--   [copper mine][copper mine] aisle [circuits] [advanced 1] aisle [advanced 2][advanced 3]
-- Row 7 is the copper belt for the whole band: the mines' own collector row. Row 6 carries iron into the circuit
-- half and circuits out of it. Machines on both sides reach the near belt with a plain inserter and the far one
-- with a long-handed inserter. Only plastic arrives, and only finished circuits leave, by robot.
local T = require("terrain")
local L = require("lattice")
local B = {}
local ent = L.ent
local floor, max, min, abs = math.floor, math.max, math.min, math.abs
local D = defines.direction
local N, S, E, W = D.north, D.south, D.east, D.west

-- Flow frame: u runs along the flow from the entry side of a half, v is the row inside the strip.
local function frame(hx, y0, dir)
  local f = {out = {}}
  function f.x(u) return dir == 1 and hx + u or hx + 17 - u end
  f.fwd, f.back = dir == 1 and E or W, dir == 1 and W or E
  function f.put(name, u, v, d, w, h, extra)   -- (u, v) = lowest tile in the flow frame, w x h tiles
    w, h = w or 1, h or 1
    local a, b = f.x(u), f.x(u + w - 1)
    local e = ent(name, math.min(a, b) + w / 2, y0 + v + h / 2, d)
    for k, x in pairs(extra or {}) do e[k] = x end
    f.out[#f.out + 1] = e
    return e
  end
  function f.take() local o = f.out; f.out = {}; return o end
  return f
end

local SPEC = {[true] = {asm = 2, belt = 5, out = 1, lane = 0, near = 6, inward = S, outward = N},   -- upper row
  [false] = {asm = 9, belt = 8, out = 12, lane = 13, near = 7, inward = N, outward = S}}

-- Machine with its belt inserter. `src` is the belt row it draws from.
local function machine(f, m, u, top, recipe, src, pick)
  local s = SPEC[top]
  f.put(m, u, s.asm, nil, 3, 3, {recipe = recipe})
  f.put(src == s.near and "inserter" or "long-handed-inserter", pick or u + 1, s.belt, s.inward)
end
local function feed(f, u, top, from_back) f.put("inserter", u, SPEC[top].asm + 1, from_back and f.back or f.fwd) end

-- Copper cells on the collector belt. Returns a list of units: belt first, then one per cell.
function B.mine_half(st, kind, hx, oy, r, dir, aisle_next)
  local units = {}
  local f = frame(hx, oy + r, dir)
  for u = 0, 17 do
    if (u < 7 or u > 10) and not (aisle_next and u == 17) then f.put("transport-belt", u, 7, f.fwd) end
  end
  -- under the strip substation; both ends still accept what the inserters drop
  f.put("underground-belt", 7, 7, f.fwd, 1, 1, {io = "input"})
  f.put("underground-belt", 10, 7, f.fwd, 1, 1, {io = "output"})
  local belt = f.take()
  if r ~= 15 then belt[#belt + 1] = ent("substation", hx + 9, oy + r + 8) end   -- the middle strip uses the frame's link
  units[1] = {kind = "band", ents = belt}
  for c = 0, 5 do for side = 0, 1 do
    local e = L.mine_cell(st, kind, hx, oy, r, c, side)
    if e then e.chest = nil; units[#units + 1] = {kind = "bandmine", ents = e} end
  end end
  return units
end

-- Belt through a boiler strip (its centre row), ducking under the frame's link substation.
function B.boiler_belt(hx, y)
  local f = frame(hx, y, 1)
  for u = 0, 17 do if u < 7 or u > 10 then f.put("transport-belt", u, 0, f.fwd) end end
  f.put("underground-belt", 7, 0, f.fwd, 1, 1, {io = "input"})
  f.put("underground-belt", 10, 0, f.fwd, 1, 1, {io = "output"})
  return f.take()
end

-- Two circuit machines a side: C>E<C and C>E. Output lanes run on the outer rows.
function B.circuit_half(hx, oy, r, dir, m)
  local units = {}
  for _, top in ipairs{true, false} do
    local f, s = frame(hx, oy + r, dir), SPEC[top]
    machine(f, m, 0, top, "copper-cable", 7); feed(f, 3, top, true)
    machine(f, m, 4, top, "electronic-circuit", 6); feed(f, 7, top, false)
    machine(f, m, 8, top, "copper-cable", 7)
    machine(f, m, 11, top, "copper-cable", 7); feed(f, 14, top, true)
    machine(f, m, 15, top, "electronic-circuit", 6)
    f.put("inserter", 5, s.out, s.inward); f.put("inserter", 16, s.out, s.inward)
    f.put("transport-belt", 5, s.lane, f.fwd); f.put("transport-belt", 6, s.lane, f.fwd)
    f.put("fast-underground-belt", 7, s.lane, f.fwd, 1, 1, {io = "input"})
    f.put("fast-underground-belt", 13, s.lane, f.fwd, 1, 1, {io = "output"})
    for u = 14, 17 do f.put("transport-belt", u, s.lane, f.fwd) end
    local e = f.take()
    e[#e + 1] = ent("substation", dir == 1 and hx + 10 or hx + 8, oy + r + (top and 1 or 13))
    units[#units + 1] = {kind = "band", ents = e}
  end
  local f = frame(hx, oy + r, dir)
  -- copper surfaces at u = 0 from under the aisle
  for u = 0, 16 do f.put("transport-belt", u, 6, f.fwd); if u > 0 then f.put("transport-belt", u, 7, f.fwd) end end
  -- copper dives under the junction column that follows
  f.put("underground-belt", 17, 7, f.fwd, 1, 1, {io = "input"})
  units[#units + 1] = {kind = "band", ents = f.take()}
  return units
end

-- One advanced-circuit machine: circuits from belt, cable from its neighbour, plastic by robot.
local function adv(f, m, u, top)
  local s = SPEC[top]
  machine(f, m, u, top, "advanced-circuit", 6)
  f.put("inserter", u, s.out, s.outward); f.put("inserter", u + 2, s.out, s.inward)
  f.put("requester-chest", u, s.lane, nil, 1, 1, {plastic = true}); f.put("passive-provider-chest", u + 2, s.lane)
end
-- first: the half right after the circuits, holding the junction column at u = 0.
function B.advanced_half(hx, oy, r, dir, m, first, aisle_before, aisle_after)
  local units = {}
  local f = frame(hx, oy + r, dir)
  local base = first and 1 or 0
  if first then
    for v = 0, 5 do f.put("transport-belt", 0, v, S) end
    for v = 13, 7, -1 do f.put("transport-belt", 0, v, N) end
    f.put("transport-belt", 0, 6, f.fwd)
    f.put("underground-belt", 1, 7, f.fwd, 1, 1, {io = "output"})
  end
  for u = (first or aisle_before) and 1 or 0, aisle_after and 16 or 17 do
    f.put("transport-belt", u, 6, f.fwd)
    if not (first and u == 1) then f.put("transport-belt", u, 7, f.fwd) end
  end
  units[1] = {kind = "band", ents = f.take()}
  for _, top in ipairs{true, false} do
    adv(f, m, base, top); feed(f, base + 3, top, false)
    machine(f, m, base + 4, top, "copper-cable", 7); feed(f, base + 7, top, true)
    adv(f, m, base + 8, top)
    if not first then adv(f, m, 11, top); feed(f, 14, top, false); machine(f, m, 15, top, "copper-cable", 7, 15) end
    local e = f.take()
    e[#e + 1] = ent("substation", dir == 1 and hx + base + 7 or hx + 11 - base, oy + r + (top and 1 or 13))
    units[#units + 1] = {kind = "band", ents = e, adv = first and 2 or 3}
  end
  return units
end

-- Belts across an aisle (rows 6 and 7), from u = 17 of one half to u = 0 of the next: 8 tiles.
function B.aisle(ax, oy, r, dir, rows)
  local out = {}
  for _, v in ipairs(rows) do
    local a, b = dir == 1 and ax - 1 or ax + 6, dir == 1 and ax + 6 or ax - 1
    out[#out + 1] = ent("fast-underground-belt", a + 0.5, oy + r + v + 0.5, dir == 1 and E or W); out[#out].io = "input"
    out[#out + 1] = ent("fast-underground-belt", b + 0.5, oy + r + v + 0.5, dir == 1 and E or W); out[#out].io = "output"
  end
  return out
end

-- Halves in flow order starting at superblock column i, side (0 left, 1 right).
local function step(i, side, dir)
  if dir == 1 then if side == 0 then return i, 1 end return i + 1, 0 end
  if side == 1 then return i, 0 end
  return i - 1, 1
end

-- Side tap: circuits the advanced machines leave on the belt end up in a provider chest for the mall.
function B.tap(st, b)
  local h = b.halves[#b.halves]
  local f = frame(h.hx, b.oy + b.r, b.dir)
  if not T.clear(math.min(f.x(18), f.x(21)), b.oy + b.r + 6, 4, 2) then return nil end
  f.put("inserter", 18, 6, f.back)
  f.put("passive-provider-chest", 19, 6, nil, 1, 1, {bar = 7})
  f.put("substation", 20, 6, nil, 2, 2)
  return f.take()
end

-- Every unit of the band in build order, plus the tile where iron must arrive and its heading.
function B.plan(st, b, m)
  -- stage 1 is the shortest working chain; each later stage extends it by one half
  local stages = {{}}
  local function add(list, h, k) stages[k] = stages[k] or {}; for q, u in ipairs(list) do u.col = h[1]; u.side = h[2]; table.insert(stages[k], u) end end
  add(B.mine_half(st, "copper", b.halves[2].hx, b.oy, b.r, b.dir, true), b.halves[2], 1)
  for k = 3, #b.halves do
    local stage = max(1, k - 3)
    local h, prev, nxt = b.halves[k], b.halves[k - 1], b.halves[k + 1]
    local before, after = prev[1] == h[1], nxt and nxt[1] == h[1]
    if before then
      local ax = L.origin(st, h[1], b.j) + 18
      add({{kind = "band", ents = B.aisle(ax, b.oy, b.r, b.dir, k == 3 and {7} or {6, 7})}}, h, stage)
    end
    if k == 3 then add(B.circuit_half(h.hx, b.oy, b.r, b.dir, m), h, stage)
    else add(B.advanced_half(h.hx, b.oy, b.r, b.dir, m, k == 4, before, after), h, stage) end
  end
  -- the second copper half only pays once later stages draw on it
  add(B.mine_half(st, "copper", b.halves[1].hx, b.oy, b.r, b.dir, false), b.halves[1], min(2, #stages))
  local tap = B.tap(st, b)
  if tap then add({{kind = "band", ents = tap}}, b.halves[#b.halves], #stages) end
  local h = b.halves[3]
  local gx = b.dir == 1 and h.hx - 1 or h.hx + 18
  return stages, gx, b.oy + b.r + 6, b.dir == 1 and 2 or 4
end

-- Best band site near the hub: enough copper upstream, clear ground downstream.
function B.site(st, count)
  local best
  for j = floor((-T.R + 80 - st.py) / L.PY), floor((T.R - 80 - st.py) / L.PY) do
    for i = floor((-T.R + 80 - st.px) / L.PX), floor((T.R - 80 - st.px) / L.PX) do
      for _, r in ipairs{30} do for _, dir in ipairs{1, -1} do
        -- the last mine half must touch an aisle on its downstream side
        local ms = dir == 1 and 0 or 1
        local halves, a, s = {}, i, ms
        local pi, ps = i, ms
        if dir == 1 then pi, ps = i - 1, 1 else pi, ps = i + 1, 0 end
        halves[1], halves[2] = {pi, ps}, {i, ms}
        for _ = 1, 1 + count do a, s = step(a, s, dir); halves[#halves + 1] = {a, s} end
        local _, oy = L.origin(st, i, j)
        local ok, cells = true, 0
        for k, h in ipairs(halves) do
          local hx = L.half_x(st, h[1], h[2])
          h.hx = hx
          if not L.frame(st, h[1], j) then ok = false; break end
          if k <= 2 then
            if T.clear(hx, oy + r + 7, 18, 1) then
              for c = 0, 5 do for side = 0, 1 do if L.mine_cell(st, "copper", hx, oy, r, c, side) then cells = cells + 1 end end end
            elseif k == 2 then ok = false end
          elseif not T.clear(hx, oy + r, 18, 14) then ok = false; break end
        end
        if ok and cells >= 10 then
          local mid = halves[4].hx + 9
          local v = max(abs(mid - st.hub.x), abs(oy + r + 7 - st.hub.y)) - 5 * cells
          for k = 3, #halves do v = v + T.any_ore(halves[k].hx, oy + r, 18, 14) * 0.1 end
          if not best or v < best.v then best = {v = v, i = i, j = j, r = r, dir = dir, oy = oy, halves = halves, cells = cells} end
        end
      end end
    end
  end
  return best
end
return B
