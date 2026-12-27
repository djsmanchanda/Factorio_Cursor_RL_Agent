-- Path: forge/belt/gleba_farms.lua | Purpose: Compare paired orchards before and after the colony is routed.
local T = require("terrain")
local E = require("engine")
local F = {}
local abs, min, floor = math.abs, math.min, math.floor

local function key(x, y) return x * 4096 + y end
local function distance(a, b) return abs(a.x - b.x) + abs(a.y - b.y) end
local function free(occ, x, y)
  for i = x, x + 2 do for j = y, y + 2 do if occ[key(i,j)] then return false end end end
  return T.clear(x, y, 3, 3)
end

-- The tower stands on the middle bed. After routing, also exclude the arms,
-- belts and other construction, using the actual rotated tower centre.
function F.beds(count, x, y, occ)
  local n = 0
  for i = -3, 3 do for j = -3, 3 do
    local a, b = x - 1 + 3 * i, y - 1 + 3 * j
    if (i ~= 0 or j ~= 0) and count(a, b, 3, 3) == 9 and (not occ or free(occ, a, b)) then n = n + 1 end
  end end
  return n
end

local function shortlist(list, legacy)
  table.sort(list, function(a, b)
    local p, q = a.n, b.n
    if legacy then
      p, q = min(p, 14) * 24 - a.d, min(q, 14) * 24 - b.d
    elseif p == q and a.d ~= b.d then return a.d < b.d end
    if p ~= q then return p > q end
    return key(a.x, a.y) < key(b.x, b.y)
  end)
  local out = {}
  for _, c in ipairs(list) do
    local far = true
    for _, o in ipairs(out) do if distance(o, c) < 30 then far = false; break end end
    if far then out[#out + 1] = c; if #out == 5 then break end end
  end
  return out
end

function F.soils(name, legacy)
  local set, seen, list = {}, {}, {}
  local r = T.R - 30
  for _, t in pairs(E.surface().find_tiles_filtered{name = name, area = {{-r, -r}, {r, r}}}) do set[key(t.position.x, t.position.y)] = true end
  local count = T.counter(set)
  for k in pairs(set) do
    local x = floor(k / 4096 + 0.5); local y = k - x * 4096
    for _, d in ipairs{{0, 0}, {4, 0}, {-4, 0}, {0, 4}, {0, -4}} do
      local a, b = x + d[1], y + d[2]
      local id = key(a,b)
      if (a + b) % 2 == 0 and not seen[id] then
        seen[id] = true
        if T.clear(a - 1, b - 1, 3, 3) then
          local n = F.beds(count, a, b)
          if n >= 6 then list[#list + 1] = {x = a, y = b, n = n, d = abs(a) + abs(b)} end
        end
      end
    end
  end
  return {count = count, near = shortlist(list, true), rich = not legacy and shortlist(list, false) or nil}
end

-- One abundant fruit cannot replace a shortage of the other. Compare the
-- smaller orchard first, then the total, then the cost of the connection.
function F.better(p, q)
  local a, b = min(p.y, p.j), min(q.y, q.j)
  if a ~= b then return a > b end
  if p.y + p.j ~= q.y + q.j then return p.y + p.j > q.y + q.j end
  if p.fill ~= q.fill then return p.fill < q.fill end
  if p.d ~= q.d then return p.d < q.d end
  if p.a ~= q.a then return key(p.a.x, p.a.y) < key(q.a.x, q.a.y) end
  return key(p.b.x, p.b.y) < key(q.b.x, q.b.y)
end

function F.pairs(ys, js, legacy)
  local out = {}
  for _, a in ipairs(ys) do for _, b in ipairs(js) do
    local d = distance(a,b) + (abs(a.x + b.x) + abs(a.y + b.y)) / 4
    if legacy then d = d - 3 * min(a.n, 12) - 3 * min(b.n, 12) end
    out[#out + 1] = {a = a, b = b, d = d, y = a.n, j = b.n}
  end end
  table.sort(out, function(p, q)
    if legacy and p.d ~= q.d then return p.d < q.d end
    return F.better(p, q)
  end)
  return out
end
return F
