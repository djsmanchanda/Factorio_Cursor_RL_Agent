-- Path: forge/belt/blocks.lua | Purpose: The shapes the factory is made of. Each is drawn once in local tiles and returned as entity lists.
--
-- Directions are Factorio's: an inserter faces the tile it picks from. Belts, pipes and poles are included in every block;
-- no block contains a requester or provider chest except the mall and the taps that feed it.
local B = {}
local N, E, S, W = 0, 4, 8, 12

---------------------------------------------------------------- mining strip
-- One belt with drills on both sides, flowing towards +b. Module m covers b = 7m .. 7m+6: drill, pole row, drill.
B.STRIP = {{-3, 0, E}, {-3, 4, E}, {1, 0, W}, {1, 4, W}}
function B.strip_module(F, m, keep)
  local e = {}
  for q, d in ipairs(B.STRIP) do
    if keep[q] then e[#e + 1] = F:ent("electric-mining-drill", d[1], 7 * m + d[2], d[3], 3, 3) end
  end
  e[#e + 1] = F:ent("medium-electric-pole", 1, 7 * m + 3)
  for b = 0, 6 do e[#e + 1] = F:ent("transport-belt", 0, 7 * m + b, S) end
  return e
end

---------------------------------------------------------------- smelter column
-- Ore belt a = 4 and plate belt a = 5 side by side, furnaces on both sides. Rows are 3 tiles; a chunk is two rows, four furnaces.
-- Ore enters at (4, -1), plates leave at (5, 3 * rows).
B.SMELT_W = 10
function B.smelter_belts(F, rows)
  local e = {}
  for b = 0, 3 * rows - 1 do
    e[#e + 1] = F:ent("transport-belt", 4, b, S)
    e[#e + 1] = F:ent("transport-belt", 5, b, S)
  end
  return e
end
-- Single column that grows from its ore end: plates run back beside the ore, so every chunk works as soon as it stands.
-- Head rows b = -5 .. -1; ore enters at (4, -6), plates leave at (5, -6). `tap` adds the mall's splitter branch and chest.
B.SMELT_HEAD = 6
function B.smelter_head(F, tap, item, bar)
  local e = {}
  for b = -5, -1 do
    e[#e + 1] = F:ent("transport-belt", 4, b, S)
    if not (tap and b == -2) then e[#e + 1] = F:ent("transport-belt", 5, b, N) end
  end
  local t
  if tap then
    e[#e + 1] = F:ent("splitter", 5, -2, N, 2, 1)
    t = {F:ent("transport-belt", 6, -3, N), F:ent("transport-belt", 6, -4, N, 1, 1, {tapbelt = item}), F:ent("fast-inserter", 6, -5, S),
      F:ent("passive-provider-chest", 6, -6, nil, 1, 1, {bar = bar, tap = item}), F:ent("medium-electric-pole", 7, -4)}
  end
  return e, t
end
function B.smelter_pair(F, k)
  local e = {}
  for b = 6 * k, 6 * k + 5 do e[#e + 1] = F:ent("transport-belt", 4, b, S); e[#e + 1] = F:ent("transport-belt", 5, b, N) end
  return e
end
-- Steel: ore furnace, inserter, steel furnace in line along the same two belts. A chunk is 8 rows and gives 0.25 steel a second.
function B.steel_chunk(F, k)
  local b, e = 8 * k, {}
  for q = b, b + 7 do e[#e + 1] = F:ent("transport-belt", 4, q, S); e[#e + 1] = F:ent("transport-belt", 5, q, N) end
  for _, a in ipairs{0, 7} do
    e[#e + 1] = F:ent("electric-furnace", a, b, N, 3, 3); e[#e + 1] = F:ent("inserter", a + 1, b + 3, N); e[#e + 1] = F:ent("electric-furnace", a, b + 4, N, 3, 3)
  end
  e[#e + 1] = F:ent("inserter", 3, b + 1, E); e[#e + 1] = F:ent("long-handed-inserter", 3, b + 5, W)
  e[#e + 1] = F:ent("long-handed-inserter", 6, b + 1, W); e[#e + 1] = F:ent("inserter", 6, b + 5, E)
  e[#e + 1] = F:ent("medium-electric-pole", 3, b + 3); e[#e + 1] = F:ent("medium-electric-pole", 6, b + 3)
  return e
end
function B.smelter_chunk(F, k)
  local e = {}
  for j = 2 * k, 2 * k + 1 do
    local b = 3 * j
    e[#e + 1] = F:ent("electric-furnace", 0, b, N, 3, 3); e[#e + 1] = F:ent("electric-furnace", 7, b, N, 3, 3)
    e[#e + 1] = F:ent("inserter", 3, b, E); e[#e + 1] = F:ent("long-handed-inserter", 3, b + 1, W)
    e[#e + 1] = F:ent("long-handed-inserter", 6, b, W); e[#e + 1] = F:ent("inserter", 6, b + 1, E)
  end
  e[#e + 1] = F:ent("medium-electric-pole", 3, 6 * k + 2); e[#e + 1] = F:ent("medium-electric-pole", 6, 6 * k + 2)
  return e
end

---------------------------------------------------------------- assembly row
-- Belts run along p (away from the bus): A at q = 0 (long-handed), B at q = 1, D at q = 8 (long-handed). Machines fill q = 3..5.
-- The product leaves on C at q = 7, back towards the bus. Labs take a fourth input on C instead.
-- Neighbouring machines hand parts across the 1-tile gap, which also holds the pole.
B.ROW_H, B.CELL = 9, 4
local SLOT = {A = {"long-handed-inserter", 1, 2, N, 0}, B = {"inserter", 0, 2, N, 1}, C = {"inserter", 0, 6, S, 7}, D = {"long-handed-inserter", 2, 6, S, 8}}
B.SLOT_Q = {A = 0, B = 1, C = 7, D = 8}
function B.row_len(n) return 4 * n + 2 end          -- tiles p = 0 .. row_len - 1, the last one kept empty
function B.row_belts(F, spec, n)
  local e, last = {}, 4 * n
  for slot in pairs(spec.belts) do
    for p = 0, last do e[#e + 1] = F:ent("transport-belt", p, B.SLOT_Q[slot], E) end
  end
  if spec.product then for p = 0, last do e[#e + 1] = F:ent("transport-belt", p, 7, W) end end
  return e
end
-- cells i0..i1 (0-based) of the row; `seq` lists the cell type at every index.
function B.row_cells(F, spec, seq, i0, i1, machine)
  local e = {}
  for i = i0, i1 do
    local c, p = spec.cells[seq[i + 1]], 2 + 4 * i
    e[#e + 1] = F:ent(c.machine or machine, p, 3, N, 3, 3, {recipe = c.recipe})
    for slot in pairs(c.inp or {}) do
      local s = SLOT[slot]
      e[#e + 1] = F:ent(s[1], p + s[2], s[3], s[4])
    end
    if c.out then e[#e + 1] = F:ent("inserter", p, 6, N) end
    if spec.chest then e[#e + 1] = F:ent("passive-provider-chest", p, 7, nil, 1, 1, {bar = 6, part = spec.chest}) end
    -- hand over to the neighbours that take this part
    if c.feeds then
      local right, left = seq[i + 2], seq[i]
      if right and spec.cells[right].takes and spec.cells[right].takes[c.recipe] then e[#e + 1] = F:ent("inserter", p + 3, 4, W) end
      if left and spec.cells[left].takes and spec.cells[left].takes[c.recipe] then e[#e + 1] = F:ent("inserter", p - 1, 4, E) end
    end
    e[#e + 1] = F:ent("medium-electric-pole", p + 3, 5)
  end
  return e
end

---------------------------------------------------------------- oil block
-- q: 0 crude pipe, 1..5 refineries, 6 gas pipe, 7..9 chemical plants, 10 inserters, 11 plastic out, 12 coal in, 13 sulfur out.
-- The sulfur plant stands beyond the refineries; its gas port faces the bus and its water port faces away.
B.OIL_H = 14
function B.oil_len(nr) return 5 * nr + 10 end
function B.oil(F, nr, np)
  local out = {}
  local far = 4 + 5 * nr                       -- first tile after the last refinery
  local pipes = {}
  for p = 4, far do pipes[#pipes + 1] = F:ent("pipe", p, 0) end
  for p = 4, far do pipes[#pipes + 1] = F:ent("pipe", p, 6) end
  out.pipes = pipes
  out.refineries = {}
  for k = 0, nr - 1 do out.refineries[k + 1] = {F:ent("oil-refinery", 4 + 5 * k, 1, S, 5, 5, {recipe = "basic-oil-processing"})} end
  local poles = {}
  for p = 7, far - 1, 4 do poles[#poles + 1] = F:ent("medium-electric-pole", p, 7) end
  if (far - 1 - 7) % 4 ~= 0 then poles[#poles + 1] = F:ent("medium-electric-pole", far - 1, 7) end
  out.poles = poles
  out.plastic = {}
  for i = 0, np - 1 do
    local p = 4 + 4 * i
    out.plastic[i + 1] = {F:ent("chemical-plant", p, 7, N, 3, 3, {recipe = "plastic-bar"}), F:ent("inserter", p, 10, N), F:ent("long-handed-inserter", p + 2, 10, S)}
  end
  local last = 4 + 4 * (np - 1) + 2
  out.coal, out.plastic_belt = {}, {}
  for p = 0, last do
    out.coal[#out.coal + 1] = F:ent("transport-belt", p, 12, E)
    out.plastic_belt[#out.plastic_belt + 1] = F:ent("transport-belt", p, 11, W)
  end
  local s = {F:ent("chemical-plant", far, 7, N, 3, 3, {recipe = "sulfur"}), F:ent("long-handed-inserter", far + 1, 10, N), F:ent("transport-belt", far + 1, 12, S)}
  for p = far + 1, 0, -1 do s[#s + 1] = F:ent("transport-belt", p, 13, W) end
  out.sulfur = s
  out.crude_goal = {far + 1, 0}
  out.water_goal = {far + 2, 6}
  out.stops = {{last + 1, 12}, {far + 1, 6}}
  return out
end

---------------------------------------------------------------- steam block
-- Coal belt along b = 0, boilers and two engines on each side. A module is 7 tiles: two boilers a side and a pipe-and-pole gap.
-- Coal enters at (-1, 0) heading +a, water at (-1, -2).
B.STEAM_TOP, B.STEAM_H = -13, 27
function B.steam_head(F)
  return {F:ent("pipe", -1, -2), F:ent("pipe-to-ground", -1, -1, N), F:ent("pipe-to-ground", -1, 1, S), F:ent("pipe", -1, 2), F:ent("transport-belt", -1, 0, E),
    F:ent("medium-electric-pole", -1, -4), F:ent("medium-electric-pole", -1, 4)}
end
function B.steam_module(F, m)
  local e = {}
  for a = 7 * m, 7 * m + 6 do e[#e + 1] = F:ent("transport-belt", a, 0, E) end
  e[#e + 1] = F:ent("pipe", 7 * m + 6, -2); e[#e + 1] = F:ent("pipe", 7 * m + 6, 2)
  for _, a in ipairs{7 * m, 7 * m + 3} do
    e[#e + 1] = F:ent("boiler", a, -3, N, 3, 2); e[#e + 1] = F:ent("inserter", a + 1, -1, S)
    e[#e + 1] = F:ent("steam-engine", a, -8, N, 3, 5); e[#e + 1] = F:ent("steam-engine", a, -13, N, 3, 5)
    e[#e + 1] = F:ent("boiler", a, 2, S, 3, 2); e[#e + 1] = F:ent("inserter", a + 1, 1, N)
    e[#e + 1] = F:ent("steam-engine", a, 4, N, 3, 5); e[#e + 1] = F:ent("steam-engine", a, 9, N, 3, 5)
  end
  for _, b in ipairs{-8, -1, 8} do e[#e + 1] = F:ent("medium-electric-pole", 7 * m + 6, b) end
  return e
end

---------------------------------------------------------------- mall (the only bot-fed block)
-- Six machine pairs per 18 x 9 strip. A pair shares one requester and one provider; a substation powers the strip.
function B.mall_pair(x, y, c, machine)
  local x0 = x + 3 * c
  local rx, px = x0 + 1.5, x0 + (c <= 2 and 0.5 or 2.5)
  local function e(n, ax, ay, d) return {n = n, x = ax, y = ay, d = d} end
  return {
    a = {e(machine, rx, y + 1.5, N), e("inserter", rx, y + 3.5, S), e("inserter", px, y + 3.5, N), e("requester-chest", rx, y + 4.5), e("passive-provider-chest", px, y + 4.5)},
    b = {e(machine, rx, y + 7.5, S), e("inserter", rx, y + 5.5, N), e("inserter", px, y + 5.5, S)},
  }
end
function B.mall_sub(x, y) return {n = "substation", x = x + 9, y = y + 5} end
return B
