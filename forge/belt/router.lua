-- Path: forge/belt/router.lua | Purpose: Shortest legal belt and pipe runs between blocks, crossing others underground.
local T = require("terrain")
local R = {}
local floor, abs, min, max = math.floor, math.abs, math.min, math.max
local DX, DY = {0, 1, 0, -1}, {-1, 0, 1, 0}
local DIR = {0, 4, 8, 12}
R.DIR, R.DX, R.DY = DIR, DX, DY
local PIPE_HOP, BELT_HOP, FAST_HOP = 10, 5, 7
R.FAST_COST = 12  -- a red underground pair costs some eighty gears: worth a dozen tiles of detour
local function k2(x, y) return x * 4096 + y end
local function ent(n, x, y, d) return {n = n, x = x + 0.5, y = y + 0.5, d = d} end
R.HASTE = 0.7    -- how strongly a pipe is drawn to its goal: above one it takes the first way it finds, however long the search would have been for the best
R.HURRY = 1.6    -- the same for a belt's first, rough way
R.PATIENCE = 1   -- how long a search may take: more where lava lies in the way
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
R.WET_COST = 6   -- a tile of marsh takes a landfill, and those are heavy
local function firm(x, y) return T.firm(x, y, 1, 1) or T.thin(x, y) end
R.BAD_COST = 12  -- and a demolisher's round is crossed by the shortest way
local function toll(x, y) return (T.any_ore(x, y, 1, 1) > 0 and R.ORE_COST or 0) + (T.bad[x * 4096 + y] and R.BAD_COST or 0) + (T.wet and T.wet[x * 4096 + y] and R.WET_COST or 0) end

-- Goal first, back to the start. Nodes only remember how they were reached (`hop`: tiles dived under, or nil), and the pieces are made
-- here: building them for every step tried cost each world more than a gigabyte. `piece(from, node)` returns one or two entities.
local function trace(c, out, piece)
  local node = c
  while node do
    if node.from then
      local a, b = piece(node.from, node)
      if b then out[#out + 1] = b; out.spans = out.spans or {}; out.spans[#out.spans + 1] = {a, b} end
      out[#out + 1] = a
    end
    if not node.from then return out, node.tag end
    node = node.from
  end
end

local function belt_piece(p, n)
  if not n.hop then return ent("transport-belt", p.x, p.y, DIR[n.d]) end
  local name = n.hop > BELT_HOP and "fast-underground-belt" or "underground-belt"
  local a, b = ent(name, p.x, p.y, DIR[p.d]), ent(name, p.x + DX[p.d] * n.hop, p.y + DY[p.d] * n.hop, DIR[p.d])
  a.io, b.io = "input", "output"
  return a, b
end
local function pipe_piece(p, n)
  if not n.hop then return ent("pipe", p.x, p.y) end
  return ent("pipe-to-ground", p.x, p.y, DIR[(p.d + 1) % 4 + 1]), ent("pipe-to-ground", p.x + DX[p.d] * n.hop, p.y + DY[p.d] * n.hop, DIR[p.d])
end

-- `lane`: tiles the search may use (the corridor of an earlier find). There it looks for the straightest run: a turn costs as much
-- as `TURN` tiles and the estimate is exact. Without it the estimate is weighted, which is quick but steps diagonally.
local TURN = 6
local function search_belt(st, sx, sy, sd, gx, gy, gd, ban, lane)
  local H = heap()
  local weight, turn = lane and 1 or R.HURRY, lane and TURN or 0.6
  local function h(x, y) return (abs(x - gx) + abs(y - gy)) * weight end
  local function ok(x, y) return not st.occ[k2(x, y)] and not ban[k2(x, y)] and firm(x, y) and (not lane or lane[k2(x, y)]) end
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
      if steps > ((lane and 60000 or 15000) + 60 * h(sx, sy)) * R.PATIENCE then R.why = "budget"; return nil end
      if c.x == gx and c.y == gy and c.d ~= (gd + 1) % 4 + 1 then return trace(c, {ent("transport-belt", gx, gy, DIR[gd])}, belt_piece) end
      local function go(x, y, d, g, hop)
        if ok(x, y) and not best[k2(x, y) * 4 + d - 1] then H.push(g + h(x, y), {x = x, y = y, d = d, g = g, from = c, hop = hop}) end
      end
      for d = 1, 4 do
        if d ~= (c.d + 1) % 4 + 1 then
          go(c.x + DX[d], c.y + DY[d], d, c.g + 1 + (d ~= c.d and turn or 0) + toll(c.x, c.y))
        end
      end
      -- the very first tile stays a plain belt: an underground entrance would block half of a side feed
      if c.from then
        local axis = DX[c.d] ~= 0 and "x" or "y"
        for k = 1, R.FAST_COST and FAST_HOP or BELT_HOP do
          local ex, ey = c.x + DX[c.d] * k, c.y + DY[c.d] * k
          if st.ugb[axis .. k2(ex, ey)] or st.ugb[axis .. k2(c.x, c.y)] or T.hot[k2(ex, ey)] then break end
          if k >= 2 and ok(ex, ey) then
            go(ex + DX[c.d], ey + DY[c.d], c.d, c.g + k + (k > BELT_HOP and R.FAST_COST or 6), k)
          end
        end
      end
    end
  end
end

-- starts: list of {x, y, heading, tag}. Pipes must not touch foreign pipework on the way.
local function search_pipe(st, starts, gx, gy, ban, open_start)
  local H = heap()
  local function h(x, y) return (abs(x - gx) + abs(y - gy)) * R.HASTE end
  local function ok(x, y) return not st.occ[k2(x, y)] and not ban[k2(x, y)] and firm(x, y) end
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
      if steps > (15000 + 200 * far) * R.PATIENCE then R.why = "budget"; return nil end
      if c.x == gx and c.y == gy then return trace(c, {ent("pipe", gx, gy)}, pipe_piece) end
      local function go(x, y, d, g, hop)
        if ok(x, y) and not best[k2(x, y) * 4 + d - 1] then H.push(g + h(x, y), {x = x, y = y, d = d, g = g, from = c, hop = hop, tag = c.tag}) end
      end
      if lonely(c.x, c.y, c.d) then
        for d = 1, 4 do
          if d ~= (c.d + 1) % 4 + 1 then go(c.x + DX[d], c.y + DY[d], d, c.g + 1 + toll(c.x, c.y)) end
        end
      end
      local axis = DX[c.d] ~= 0 and "x" or "y"
      if not st.ug[axis .. k2(c.x, c.y)] and not (open_start and not c.from) then
        for k = 1, PIPE_HOP do
          local ex, ey = c.x + DX[c.d] * k, c.y + DY[c.d] * k
          if st.ug[axis .. k2(ex, ey)] or T.hot[k2(ex, ey)] then break end
          if k >= 2 and ok(ex, ey) then
            go(ex + DX[c.d], ey + DY[c.d], c.d, c.g + 3.2, k)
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
    -- a run that crosses itself is searched again without the crossing tile; close to the goal that would close the only way
    -- in, so there the tile the run came from is taken out instead
    local g = out[1]
    local function pick(i)
      while out[i + 1] and abs(out[i].x - g.x) + abs(out[i].y - g.y) <= 3 do i = i + 1 end
      return k2(floor(out[i].x), floor(out[i].y))
    end
    for i, e in ipairs(out) do
      local k = k2(floor(e.x), floor(e.y))
      if used[k] then bad = pick(i); break end
      used[k] = i
    end
    for _, s in ipairs(out.spans or {}) do
      if bad then break end
      local a, b = s[1], s[2]
      local axis = a.y == b.y and "x" or "y"
      for x = floor(min(a.x, b.x)), floor(max(a.x, b.x)) do for y = floor(min(a.y, b.y)), floor(max(a.y, b.y)) do
        local k = axis .. k2(x, y)
        if span[k] then bad = pick(used[k2(floor(a.x), floor(a.y))]) end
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
function R.belt(st, sx, sy, sd, gx, gy, gd)
  return settle(st, function(ban)
    local rough = search_belt(st, sx, sy, sd, gx, gy, gd, ban)
    if not rough then return nil end
    local lane = {}
    local function open(x, y) for a = x - 9, x + 9 do for b = y - 9, y + 9 do lane[k2(a, b)] = true end end end
    for i, e in ipairs(rough) do if i % 4 == 1 or i == #rough then open(floor(e.x), floor(e.y)) end end
    for _, s in ipairs(rough.spans or {}) do open(floor(s[1].x), floor(s[1].y)); open(floor(s[2].x), floor(s[2].y)) end
    open(sx, sy); open(gx, gy)
    return search_belt(st, sx, sy, sd, gx, gy, gd, ban, lane) or rough
  end, "ugb")
end
function R.pipe(st, starts, gx, gy, open_start) return settle(st, function(ban) return search_pipe(st, starts, gx, gy, ban, open_start) end, "ug") end
return R
