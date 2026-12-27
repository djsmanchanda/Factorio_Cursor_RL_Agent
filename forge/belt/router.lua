-- Path: forge/belt/router.lua | Purpose: Shortest legal belt and pipe runs between blocks, crossing others underground.
local T = require("terrain")
local R = {}
local floor, abs, min, max, tonumber, type, pairs, ipairs = math.floor, math.abs, math.min, math.max, tonumber, type, pairs, ipairs
local DX, DY = {0, 1, 0, -1}, {-1, 0, 1, 0}
local DIR = {0, 4, 8, 12}
local OPP = {3, 4, 1, 2}
local AXIS_OFF = {1, 0, 1, 0} -- DX[d] ~= 0 -> 0 ("x"), else 1 ("y")
R.DIR, R.DX, R.DY = DIR, DX, DY
local PIPE_HOP, BELT_HOP, FAST_HOP = 10, 5, 7
R.FAST_COST = 12  -- a red underground pair costs some eighty gears: worth a dozen tiles of detour
local function k2(x, y) return x * 4096 + y end
local function ent(n, x, y, d) return {n = n, x = x + 0.5, y = y + 0.5, d = d} end
R.HASTE = 0.7    -- how strongly a pipe is drawn to its goal: above one it takes the first way it finds, however long the search would have been for the best
R.HURRY = 1.6    -- the same for a belt's first, rough way
R.PATIENCE = 1   -- how long a search may take: more where lava lies in the way
R.TREE_COST = 2  -- a short detour is cheaper than clearing a stand of trees
R.ORE_COST = 4   -- ore is for drills: a run crosses it only when going round is much longer
R.WET_COST = 6   -- a tile of marsh takes a landfill, and those are heavy
R.BAD_COST = 12  -- and a demolisher's round is crossed by the shortest way

-- Convert legacy string-keyed underground tables ("x123", "y123") from old saves into integer keys (k * 2 + axis_off).
-- Old saves can mix both forms. All new writes use integers, so scan each grid once.
local normalized = setmetatable({}, {__mode = "k"})
local function norm_ug(t)
  if normalized[t] then return end
  local moved = {}
  for sk, v in pairs(t) do
    if type(sk) == "string" then
      local num = tonumber(sk:sub(2))
      if num then moved[num * 2 + (sk:sub(1, 1) == "x" and 0 or 1)] = v end
      t[sk] = nil
    end
  end
  for ik, v in pairs(moved) do t[ik] = v end
  normalized[t] = true
end
R.norm_ug = norm_ug

-- Reconstruct a belt or pipe route from flat node arrays. Goal first, back to the start.
local function trace_belt(id, gx, gy, gd, nx, ny, nd, np, nh)
  local out = {ent("transport-belt", gx, gy, DIR[gd])}
  local spans
  while id > 0 do
    local p = np[id]
    if p > 0 then
      local hop = nh[id]
      if hop == 0 then
        out[#out + 1] = ent("transport-belt", nx[p], ny[p], DIR[nd[id]])
      else
        local pd = nd[p]
        local name = hop > BELT_HOP and "fast-underground-belt" or "underground-belt"
        local a = ent(name, nx[p], ny[p], DIR[pd])
        local b = ent(name, nx[p] + DX[pd] * hop, ny[p] + DY[pd] * hop, DIR[pd])
        a.io, b.io = "input", "output"
        out[#out + 1] = b
        out[#out + 1] = a
        if not spans then spans = {}; out.spans = spans end
        spans[#spans + 1] = {a, b}
      end
    end
    id = p
  end
  return out
end

local function trace_pipe(id, gx, gy, nx, ny, nd, np, nh, ntag)
  local out = {ent("pipe", gx, gy)}
  local spans
  local tag = ntag[id]
  while id > 0 do
    local p = np[id]
    if p > 0 then
      local hop = nh[id]
      if hop == 0 then
        out[#out + 1] = ent("pipe", nx[p], ny[p])
      else
        local pd = nd[p]
        local a = ent("pipe-to-ground", nx[p], ny[p], DIR[OPP[pd]])
        local b = ent("pipe-to-ground", nx[p] + DX[pd] * hop, ny[p] + DY[pd] * hop, DIR[pd])
        out[#out + 1] = b
        out[#out + 1] = a
        if not spans then spans = {}; out.spans = spans end
        spans[#spans + 1] = {a, b}
      end
    end
    id = p
  end
  return out, tag
end

-- `lane`: tiles the search may use (the corridor of an earlier find). There it looks for the straightest run: a turn costs as much
-- as `TURN` tiles and the estimate is exact. Without it the estimate is weighted, which is quick but steps diagonally.
local TURN = 6
local function search_belt(st, sx, sy, sd, gx, gy, gd, ban, lane)
  local occ, ugb = st.occ, st.ugb
  -- (tiles that a dead end of another belt pushes into: design.lua, `mouths`)
  local mouth, goal = st.mouth or {}, k2(gx, gy)
  norm_ug(ugb)
  local hot, bad, wet, slim = T.hot, T.bad, T.wet, T.slim
  local trunks, tree_cost = T.trunks(), R.TREE_COST
  local blk, anyg, TR, TW = T.raw()
  local ore_cost, bad_cost, wet_cost = R.ORE_COST, R.BAD_COST, R.WET_COST
  local weight = lane and 1 or R.HURRY
  local turn = lane and TURN or 0.6
  local fast_cost = R.FAST_COST
  local max_hop = fast_cost and FAST_HOP or BELT_HOP
  local max_coord = TW - 2 -- x0 + 1 < TW <=> x0 <= TW - 2

  -- Combined tile legality and traversal toll cache: >= 0 passable toll, -1 blocked.
  local tval = {}
  local tile_toll
  if blk then
    function tile_toll(x, y)
      local k = x * 4096 + y
      local v = tval[k]
      if v ~= nil then return v end
      if occ[k] or ban[k] or (lane and not lane[k]) or mouth[k] and k ~= goal then tval[k] = -1; return -1 end
      local x0, y0 = x + TR, y + TR
      if x0 < 0 or y0 < 0 or x0 > max_coord or y0 > max_coord then
        -- outside survey: clear=false, only wet/slim could allow (never populated outside survey)
        local ok = (wet and wet[k]) or (slim and slim[k])
        if not ok then tval[k] = -1; return -1 end
        v = (bad[k] and bad_cost or 0) + (wet and wet[k] and wet_cost or 0)
        tval[k] = v
        return v
      end
      local x1, y1 = x0 + 1, y0 + 1
      local ba, bb = blk[y0], blk[y1]
      if bb[x1] - ba[x1] - bb[x0] + ba[x0] ~= 0 then
        if not ((wet and wet[k]) or (slim and slim[k])) then tval[k] = -1; return -1 end
      end
      local aa, ab = anyg[y0], anyg[y1]
      v = (ab[x1] - aa[x1] - ab[x0] + aa[x0] > 0 and ore_cost or 0) + (bad[k] and bad_cost or 0) + (wet and wet[k] and wet_cost or 0)
      tval[k] = v
      return v
    end
  else
    function tile_toll(x, y)
      local k = x * 4096 + y
      local v = tval[k]
      if v ~= nil then return v end
      if occ[k] or ban[k] or (lane and not lane[k]) or mouth[k] and k ~= goal or not (T.firm(x, y, 1, 1) or T.thin(x, y)) then tval[k] = -1; return -1 end
      v = (T.any_ore(x, y, 1, 1) > 0 and ore_cost or 0) + (bad[k] and bad_cost or 0) + (wet and wet[k] and wet_cost or 0)
      tval[k] = v
      return v
    end
  end

  if tile_toll(sx, sy) < 0 then R.why = "start taken"; return nil end
  if tile_toll(gx, gy) < 0 then R.why = "goal taken"; return nil end
  local open_side = false
  for q = 1, 4 do if tile_toll(gx + DX[q], gy + DY[q]) >= 0 then open_side = true; break end end
  if not open_side and not (sx == gx and sy == gy) then R.why = "goal sealed"; return nil end

  local budget = ((lane and 60000 or 15000) + 60 * ((abs(sx - gx) + abs(sy - gy)) * weight)) * R.PATIENCE
  local opp_gd = OPP[gd]

  -- Flat-array binary min-heap (hf: priority, hi: node id) and SoA node arena.
  local hf, hi, hn = {(abs(sx - gx) + abs(sy - gy)) * weight}, {1}, 1
  local nx, ny, nd, ng, np, nh = {sx}, {sy}, {sd}, {0}, {0}, {0}
  local nn = 1
  local best, steps = {}, 0

  while hn > 0 do
    local cid = hi[1]
    local lf, li = hf[hn], hi[hn]
    hf[hn], hi[hn] = nil, nil
    hn = hn - 1
    if hn > 0 then
      local i = 1
      while true do
        local c = i + i
        if c > hn then break end
        local cf = hf[c]
        if c < hn and hf[c + 1] < cf then c = c + 1; cf = hf[c] end
        if cf >= lf then break end
        hf[i], hi[i] = cf, hi[c]
        i = c
      end
      hf[i], hi[i] = lf, li
    end

    local cx, cy, cd = nx[cid], ny[cid], nd[cid]
    local ck = cx * 4096 + cy
    local key = ck * 4 + cd - 1
    if not best[key] then
      best[key] = true
      steps = steps + 1
      if steps > budget then R.why = "budget"; return nil end
      if cx == gx and cy == gy and cd ~= opp_gd then return trace_belt(cid, gx, gy, gd, nx, ny, nd, np, nh) end

      local cg = ng[cid]
      local ctoll = tval[ck] or tile_toll(cx, cy)
      local opp_cd = OPP[cd]
      for d = 1, 4 do
        if d ~= opp_cd then
          local tx, ty = cx + DX[d], cy + DY[d]
          local tk = tx * 4096 + ty
          local tv = tval[tk]
          if tv == nil then tv = tile_toll(tx, ty) end
          if tv >= 0 and not best[tk * 4 + d - 1] then
            local g = cg + 1 + (d ~= cd and turn or 0) + ctoll + (trunks[ck] and tree_cost or 0)
            local f = g + (abs(tx - gx) + abs(ty - gy)) * weight
            nn = nn + 1
            nx[nn], ny[nn], nd[nn], ng[nn], np[nn], nh[nn] = tx, ty, d, g, cid, 0
            hn = hn + 1
            local i = hn
            while i > 1 do
              local p = floor(i * 0.5)
              if hf[p] <= f then break end
              hf[i], hi[i] = hf[p], hi[p]
              i = p
            end
            hf[i], hi[i] = f, nn
          end
        end
      end

      -- the very first tile stays a plain belt: an underground entrance would block half of a side feed
      if np[cid] > 0 then
        local aoff = AXIS_OFF[cd]
        if not ugb[ck * 2 + aoff] then
          local ddx, ddy = DX[cd], DY[cd]
          for k = 1, max_hop do
            local ex, ey = cx + ddx * k, cy + ddy * k
            local ek = ex * 4096 + ey
            if ugb[ek * 2 + aoff] or hot[ek] then break end
            if k >= 2 then
              local ev = tval[ek]
              if ev == nil then ev = tile_toll(ex, ey) end
              if ev >= 0 then
                local tx, ty = ex + ddx, ey + ddy
                local tk = tx * 4096 + ty
                local tv = tval[tk]
                if tv == nil then tv = tile_toll(tx, ty) end
                if tv >= 0 and not best[tk * 4 + cd - 1] then
                  local g = cg + k + (k > BELT_HOP and fast_cost or 6)
                  if trunks[ck] then g = g + tree_cost end
                  if trunks[ek] then g = g + tree_cost end
                  -- Only the buried span is safe. Both mouths used to be
                  -- free, so successive entrances sat on the patrol itself.
                  if bad[ck] or bad[ek] then g = g + bad_cost * ((bad[ck] or 0) + (bad[ek] or 0)) end
                  local f = g + (abs(tx - gx) + abs(ty - gy)) * weight
                  nn = nn + 1
                  nx[nn], ny[nn], nd[nn], ng[nn], np[nn], nh[nn] = tx, ty, cd, g, cid, k
                  hn = hn + 1
                  local i = hn
                  while i > 1 do
                    local p = floor(i * 0.5)
                    if hf[p] <= f then break end
                    hf[i], hi[i] = hf[p], hi[p]
                    i = p
                  end
                  hf[i], hi[i] = f, nn
                end
              end
            end
          end
        end
      end
    end
  end
  R.why = "enclosed"
  return nil
end

-- starts: list of {x, y, heading, tag}. Pipes must not touch foreign pipework on the way.
local function search_pipe(st, starts, gx, gy, ban, open_start)
  local occ, ug, fl = st.occ, st.ug, st.fl
  norm_ug(ug)
  local hot, bad, wet, slim = T.hot, T.bad, T.wet, T.slim
  local trunks, tree_cost = T.trunks(), R.TREE_COST
  local blk, anyg, TR, TW = T.raw()
  local ore_cost, bad_cost, wet_cost, haste = R.ORE_COST, R.BAD_COST, R.WET_COST, R.HASTE
  local max_coord = TW - 2

  local tval = {}
  local tile_toll
  if blk then
    function tile_toll(x, y)
      local k = x * 4096 + y
      local v = tval[k]
      if v ~= nil then return v end
      if occ[k] or ban[k] then tval[k] = -1; return -1 end
      local x0, y0 = x + TR, y + TR
      if x0 < 0 or y0 < 0 or x0 > max_coord or y0 > max_coord then
        local ok = (wet and wet[k]) or (slim and slim[k])
        if not ok then tval[k] = -1; return -1 end
        v = (bad[k] and bad_cost or 0) + (wet and wet[k] and wet_cost or 0)
        tval[k] = v
        return v
      end
      local x1, y1 = x0 + 1, y0 + 1
      local ba, bb = blk[y0], blk[y1]
      if bb[x1] - ba[x1] - bb[x0] + ba[x0] ~= 0 then
        if not ((wet and wet[k]) or (slim and slim[k])) then tval[k] = -1; return -1 end
      end
      local aa, ab = anyg[y0], anyg[y1]
      v = (ab[x1] - aa[x1] - ab[x0] + aa[x0] > 0 and ore_cost or 0) + (bad[k] and bad_cost or 0) + (wet and wet[k] and wet_cost or 0)
      tval[k] = v
      return v
    end
  else
    function tile_toll(x, y)
      local k = x * 4096 + y
      local v = tval[k]
      if v ~= nil then return v end
      if occ[k] or ban[k] or not (T.firm(x, y, 1, 1) or T.thin(x, y)) then tval[k] = -1; return -1 end
      v = (T.any_ore(x, y, 1, 1) > 0 and ore_cost or 0) + (bad[k] and bad_cost or 0) + (wet and wet[k] and wet_cost or 0)
      tval[k] = v
      return v
    end
  end

  if tile_toll(gx, gy) < 0 then R.why = "goal taken"; return nil end
  local open_side = false
  for q = 1, 4 do if tile_toll(gx + DX[q], gy + DY[q]) >= 0 then open_side = true; break end end
  if not open_side then R.why = "goal sealed"; return nil end

  local hf, hi, hn = {}, {}, 0
  local nx, ny, nd, ng, np, nh, ntag = {}, {}, {}, {}, {}, {}, {}
  local nn, far, best, steps = 0, 0, {}, 0
  for _, s in pairs(starts) do
    local sx, sy = s[1], s[2]
    if tile_toll(sx, sy) >= 0 then
      nn = nn + 1
      nx[nn], ny[nn], nd[nn], ng[nn], np[nn], nh[nn], ntag[nn] = sx, sy, s[3], 0, 0, 0, s.tag
      local f = (abs(sx - gx) + abs(sy - gy)) * haste
      hn = hn + 1
      local i = hn
      while i > 1 do
        local p = floor(i * 0.5)
        if hf[p] <= f then break end
        hf[i], hi[i] = hf[p], hi[p]
        i = p
      end
      hf[i], hi[i] = f, nn
    end
    local dist = abs(sx - gx) + abs(sy - gy)
    if dist > far then far = dist end
  end

  local budget = (15000 + 200 * far) * R.PATIENCE
  while hn > 0 do
    local cid = hi[1]
    local lf, li = hf[hn], hi[hn]
    hf[hn], hi[hn] = nil, nil
    hn = hn - 1
    if hn > 0 then
      local i = 1
      while true do
        local c = i + i
        if c > hn then break end
        local cf = hf[c]
        if c < hn and hf[c + 1] < cf then c = c + 1; cf = hf[c] end
        if cf >= lf then break end
        hf[i], hi[i] = cf, hi[c]
        i = c
      end
      hf[i], hi[i] = lf, li
    end

    local cx, cy, cd = nx[cid], ny[cid], nd[cid]
    local ck = cx * 4096 + cy
    local key = ck * 4 + cd - 1
    if not best[key] then
      best[key] = true
      steps = steps + 1
      if steps > budget then R.why = "budget"; return nil end
      if cx == gx and cy == gy then return trace_pipe(cid, gx, gy, nx, ny, nd, np, nh, ntag) end

      local cg, ctag = ng[cid], ntag[cid]
      local opp_cd = OPP[cd]
      local is_lonely = true
      for q = 1, 4 do
        if q ~= opp_cd then
          local qx, qy = cx + DX[q], cy + DY[q]
          if fl[qx * 4096 + qy] and not (qx == gx and qy == gy) then is_lonely = false; break end
        end
      end
      if is_lonely then
        local cost = cg + 1 + (tval[ck] or tile_toll(cx, cy)) + (trunks[ck] and tree_cost or 0)
        for d = 1, 4 do
          if d ~= opp_cd then
            local tx, ty = cx + DX[d], cy + DY[d]
            local tk = tx * 4096 + ty
            local tv = tval[tk]
            if tv == nil then tv = tile_toll(tx, ty) end
            if tv >= 0 and not best[tk * 4 + d - 1] then
              local f = cost + (abs(tx - gx) + abs(ty - gy)) * haste
              nn = nn + 1
              nx[nn], ny[nn], nd[nn], ng[nn], np[nn], nh[nn], ntag[nn] = tx, ty, d, cost, cid, 0, ctag
              hn = hn + 1
              local i = hn
              while i > 1 do
                local p = floor(i * 0.5)
                if hf[p] <= f then break end
                hf[i], hi[i] = hf[p], hi[p]
                i = p
              end
              hf[i], hi[i] = f, nn
            end
          end
        end
      end

      local aoff = AXIS_OFF[cd]
      if not ug[ck * 2 + aoff] and not (open_start and np[cid] == 0) then
        local ddx, ddy = DX[cd], DY[cd]
        local entrance = cg + 3.2 + (trunks[ck] and tree_cost or 0)
        for k = 1, PIPE_HOP do
          local ex, ey = cx + ddx * k, cy + ddy * k
          local ek = ex * 4096 + ey
          if ug[ek * 2 + aoff] or hot[ek] then break end
          if k >= 2 then
            local ev = tval[ek]
            if ev == nil then ev = tile_toll(ex, ey) end
            if ev >= 0 then
              local tx, ty = ex + ddx, ey + ddy
              local tk = tx * 4096 + ty
              local tv = tval[tk]
              if tv == nil then tv = tile_toll(tx, ty) end
              if tv >= 0 and not best[tk * 4 + cd - 1] then
                local ug_g = entrance + (trunks[ek] and tree_cost or 0)
                local f = ug_g + (abs(tx - gx) + abs(ty - gy)) * haste
                nn = nn + 1
                nx[nn], ny[nn], nd[nn], ng[nn], np[nn], nh[nn], ntag[nn] = tx, ty, cd, ug_g, cid, k, ctag
                hn = hn + 1
                local i = hn
                while i > 1 do
                  local p = floor(i * 0.5)
                  if hf[p] <= f then break end
                  hf[i], hi[i] = hf[p], hi[p]
                  i = p
                end
                hf[i], hi[i] = f, nn
              end
            end
          end
        end
      end
    end
  end
  R.why = "enclosed"
  return nil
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
      local aoff = a.y == b.y and 0 or 1
      for x = floor(min(a.x, b.x)), floor(max(a.x, b.x)) do for y = floor(min(a.y, b.y)), floor(max(a.y, b.y)) do
        local k = (x * 4096 + y) * 2 + aoff
        if span[k] then bad = pick(used[k2(floor(a.x), floor(a.y))]) end
        span[k] = true
      end end
    end
    if not bad then
      local tbl = st[tab]
      local j = st.journal
      if j then
        for k in pairs(span) do j[#j + 1] = {tab, k, tbl[k]}; tbl[k] = true end
      else
        for k in pairs(span) do tbl[k] = true end
      end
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
    local function open(x, y) for a = x - 9, x + 9 do local a4 = a * 4096; for b = y - 9, y + 9 do lane[a4 + b] = true end end end
    for i, e in ipairs(rough) do if i % 4 == 1 or i == #rough then open(floor(e.x), floor(e.y)) end end
    for _, s in ipairs(rough.spans or {}) do open(floor(s[1].x), floor(s[1].y)); open(floor(s[2].x), floor(s[2].y)) end
    open(sx, sy); open(gx, gy)
    return search_belt(st, sx, sy, sd, gx, gy, gd, ban, lane) or rough
  end, "ugb")
end
function R.pipe(st, starts, gx, gy, open_start) return settle(st, function(ban) return search_pipe(st, starts, gx, gy, ban, open_start) end, "ug") end
return R
