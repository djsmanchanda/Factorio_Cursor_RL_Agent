-- Path: forge/belt/router.lua | Purpose: Shortest legal belt and pipe runs between blocks, crossing others underground.
local T = require("terrain")
local R = {}
local floor, abs, min, max = math.floor, math.abs, math.min, math.max
local DX, DY = {0, 1, 0, -1}, {-1, 0, 1, 0}
local DIR = {0, 4, 8, 12}
R.DIR, R.DX, R.DY = DIR, DX, DY
local PIPE_HOP, BELT_HOP = 10, 5
local function k2(x, y) return x * 4096 + y end
local function ent(n, x, y, d) return {n = n, x = x + 0.5, y = y + 0.5, d = d} end
R.ORE_COST = 4   -- ore is for drills: a run crosses it only when going round is much longer

local function heap()
  local q, n = {}, 0
  local H = {}
  function H.push(f, node)
    n = n + 1; local i = n
    while i > 1 do local p = floor(i / 2); if q[p][1] <= f then break end q[i] = q[p]; i = p end
    q[i] = {f, node}
  end
  function H.pop()
    if n == 0 then return nil end
    local top, last = q[1][2], q[n]; q[n] = nil; n = n - 1
    if n > 0 then
      local i = 1
      while true do
        local c = i * 2
        if c > n then break end
        if c < n and q[c + 1][1] < q[c][1] then c = c + 1 end
        if q[c][1] >= last[1] then break end
        q[i] = q[c]; i = c
      end
      q[i] = last
    end
    return top
  end
  return H
end
local function toll(x, y) return T.any_ore(x, y, 1, 1) > 0 and R.ORE_COST or 0 end

local function trace(c, out)
  local node = c
  while node do
    if node.e then
      for q = #node.e, 1, -1 do out[#out + 1] = node.e[q] end
      if node.e[2] then out.spans = out.spans or {}; out.spans[#out.spans + 1] = node.e end
    end
    if not node.from then return out, node.tag end
    node = node.from
  end
end

local function search_belt(st, sx, sy, sd, gx, gy, gd, ban)
  local H = heap()
  local function h(x, y) return (abs(x - gx) + abs(y - gy)) * 1.6 end
  local function ok(x, y) return not st.occ[k2(x, y)] and not ban[k2(x, y)] and T.clear(x, y, 1, 1) end
  if not ok(sx, sy) then R.why = "start taken"; return nil end
  if not ok(gx, gy) then R.why = "goal taken"; return nil end
  local open_side = false
  for q = 1, 4 do if ok(gx + DX[q], gy + DY[q]) then open_side = true end end
  if not open_side and not (sx == gx and sy == gy) then R.why = "goal sealed"; return nil end
  local best, steps = {}, 0
  H.push(h(sx, sy), {x = sx, y = sy, d = sd, g = 0})
  while true do
    local c = H.pop()
    if not c then R.why = "enclosed"; return nil end
    local key = k2(c.x, c.y) * 4 + c.d - 1
    if not best[key] then
      best[key] = true
      steps = steps + 1
      if steps > 15000 + 60 * h(sx, sy) then R.why = "budget"; return nil end
      if c.x == gx and c.y == gy and c.d ~= (gd + 1) % 4 + 1 then return trace(c, {ent("transport-belt", gx, gy, DIR[gd])}) end
      local function go(x, y, d, g, e)
        if ok(x, y) and not best[k2(x, y) * 4 + d - 1] then H.push(g + h(x, y), {x = x, y = y, d = d, g = g, from = c, e = e}) end
      end
      for d = 1, 4 do
        if d ~= (c.d + 1) % 4 + 1 then
          go(c.x + DX[d], c.y + DY[d], d, c.g + 1 + (d ~= c.d and 0.6 or 0) + toll(c.x, c.y), {ent("transport-belt", c.x, c.y, DIR[d])})
        end
      end
      -- the very first tile stays a plain belt: an underground entrance would block half of a side feed
      if c.from then
        local axis = DX[c.d] ~= 0 and "x" or "y"
        for k = 1, BELT_HOP do
          local ex, ey = c.x + DX[c.d] * k, c.y + DY[c.d] * k
          if st.ugb[axis .. k2(ex, ey)] or st.ugb[axis .. k2(c.x, c.y)] then break end
          if k >= 2 and ok(ex, ey) then
            local a, b = ent("underground-belt", c.x, c.y, DIR[c.d]), ent("underground-belt", ex, ey, DIR[c.d])
            a.io, b.io = "input", "output"
            go(ex + DX[c.d], ey + DY[c.d], c.d, c.g + k + 6, {a, b})
          end
        end
      end
    end
  end
end

-- starts: list of {x, y, heading, tag}. Pipes must not touch foreign pipework on the way.
local function search_pipe(st, starts, gx, gy, ban, open_start)
  local H = heap()
  local function h(x, y) return (abs(x - gx) + abs(y - gy)) * 0.7 end
  local function ok(x, y) return not st.occ[k2(x, y)] and not ban[k2(x, y)] and T.clear(x, y, 1, 1) end
  local function lonely(x, y, d)
    for q = 1, 4 do
      if q ~= (d + 1) % 4 + 1 and st.fl[k2(x + DX[q], y + DY[q])] and not (x + DX[q] == gx and y + DY[q] == gy) then return false end
    end
    return true
  end
  if not ok(gx, gy) then R.why = "goal taken"; return nil end
  local open_side = false
  for q = 1, 4 do if ok(gx + DX[q], gy + DY[q]) then open_side = true end end
  if not open_side then R.why = "goal sealed"; return nil end
  local far, best, steps = 0, {}, 0
  for _, s in pairs(starts) do
    if ok(s[1], s[2]) then H.push(h(s[1], s[2]), {x = s[1], y = s[2], d = s[3], g = 0, tag = s.tag}) end
    far = max(far, abs(s[1] - gx) + abs(s[2] - gy))
  end
  while true do
    local c = H.pop()
    if not c then R.why = "enclosed"; return nil end
    local key = k2(c.x, c.y) * 4 + c.d - 1
    if not best[key] then
      best[key] = true
      steps = steps + 1
      if steps > 15000 + 200 * far then R.why = "budget"; return nil end
      if c.x == gx and c.y == gy then return trace(c, {ent("pipe", gx, gy)}) end
      local function go(x, y, d, g, e)
        if ok(x, y) and not best[k2(x, y) * 4 + d - 1] then H.push(g + h(x, y), {x = x, y = y, d = d, g = g, from = c, e = e, tag = c.tag}) end
      end
      if lonely(c.x, c.y, c.d) then
        for d = 1, 4 do
          if d ~= (c.d + 1) % 4 + 1 then go(c.x + DX[d], c.y + DY[d], d, c.g + 1 + toll(c.x, c.y), {ent("pipe", c.x, c.y)}) end
        end
      end
      local axis = DX[c.d] ~= 0 and "x" or "y"
      if not st.ug[axis .. k2(c.x, c.y)] and not (open_start and not c.from) then
        for k = 1, PIPE_HOP do
          local ex, ey = c.x + DX[c.d] * k, c.y + DY[c.d] * k
          if st.ug[axis .. k2(ex, ey)] then break end
          if k >= 2 and ok(ex, ey) then
            go(ex + DX[c.d], ey + DY[c.d], c.d, c.g + 3.2,
              {ent("pipe-to-ground", c.x, c.y, DIR[(c.d + 1) % 4 + 1]), ent("pipe-to-ground", ex, ey, DIR[c.d])})
          end
        end
      end
    end
  end
end

-- A path may cross itself inside one search: accept only runs whose tiles and buried spans are disjoint.
local function settle(st, search, tab)
  local ban = {}
  for _ = 1, 16 do
    local out, tag = search(ban)
    if not out then return nil end
    local used, span, bad = {}, {}, nil
    for _, e in ipairs(out) do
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
      for k in pairs(span) do if st.journal then st.journal[#st.journal + 1] = {tab, k, st[tab][k]} end; st[tab][k] = true end
      out.spans = nil
      return out, tag
    end
    ban[bad] = true
  end
  R.why = "self crossing"
end
-- Belt from tile (sx, sy), entered with heading index sd, to tile (gx, gy), left with heading index gd. Goal first.
function R.belt(st, sx, sy, sd, gx, gy, gd) return settle(st, function(ban) return search_belt(st, sx, sy, sd, gx, gy, gd, ban) end, "ugb") end
function R.pipe(st, starts, gx, gy, open_start) return settle(st, function(ban) return search_pipe(st, starts, gx, gy, ban, open_start) end, "ug") end
return R
