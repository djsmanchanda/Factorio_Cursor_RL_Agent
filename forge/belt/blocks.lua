-- Path: forge/belt/blocks.lua | Purpose: The shapes the factory is made of. Each is drawn once in local tiles and returned as entity lists.
--
-- Directions are Factorio's: an inserter faces the tile it picks from. Belts, pipes and poles are included in every block;
-- no block contains a requester or provider chest except the mall and the taps that feed it.
local B = {}
local N, E, S, W = 0, 4, 8, 12
local floor = math.floor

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
-- A column grows from the ore end. Return plates in stages, or lay the whole forward belt at once.
-- Head rows b = -5 .. -1; ore enters at (4, -6), plates leave at (5, -6). `tap` adds the mall's splitter branch and chest.
B.SMELT_HEAD = 6
-- `coal`: the ore comes in two tiles further left and turns into the column from there. Alone it keeps both lanes; once coal enters the same turn from the
-- other side, each of the two gets a lane of its own, and the arms of the furnaces take what they need from either.
function B.smelter_head(F, tap, item, bar, coal, through)
  local e = {}
  if coal then for a = 2, 3 do e[#e + 1] = F:ent("transport-belt", a, -5, E) end end
  for b = -5, -1 do
    if not through then e[#e + 1] = F:ent("transport-belt", 4, b, S) end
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
-- Coal for one column and for those after it: in at (-1, -4), one branch into the turn of the ore, the other one out again at (-1, -2).
function B.fire_head(F)
  return {F:ent("splitter", 0, -4, E, 1, 2), F:ent("transport-belt", 1, -4, E), F:ent("transport-belt", 2, -4, N), F:ent("transport-belt", 1, -3, S),
    F:ent("transport-belt", 1, -2, W), F:ent("transport-belt", 0, -2, W)}
end
local function furnace_belts(F, e, start, length, through)
  for b = start, start + length - 1 do
    e[#e + 1] = F:ent("transport-belt", 4, b, S)
    if not through then e[#e + 1] = F:ent("transport-belt", 5, b, N) end
  end
end
function B.smelter_pair(F, k, through)
  local e = {}
  furnace_belts(F, e, 6 * k, 6, through)
  return e
end
-- A place for a furnace: three tiles for an electric one; a stone or steel one takes the two by two tiles from (sa, sb) beside the same inserters.
local function furnace(F, a, b, sa, sb)
  local x, y = F:at(sa + 1, sb + 1)
  return F:ent("electric-furnace", a, b, N, 3, 3, {alt = {x, y}})
end
-- Steel: ore furnace, inserter, steel furnace in line along the same two belts. A chunk is 8 rows and gives 0.25 steel a second.
-- (`coal`: the second furnace of a pair never sees the ore belt; an arm that takes nothing but coal feeds its fire)
function B.steel_chunk(F, k, coal, through)
  local b, e = 8 * k, {}
  furnace_belts(F, e, b, 8, through)
  for _, a in ipairs{0, 7} do
    local s = a == 0 and 1 or a
    e[#e + 1] = furnace(F, a, b, s, b + 1); e[#e + 1] = F:ent("inserter", a + 1, b + 3, N); e[#e + 1] = furnace(F, a, b + 4, s, b + 4)
  end
  e[#e + 1] = F:ent("inserter", 3, b + 1, E); e[#e + 1] = F:ent("long-handed-inserter", 3, b + 5, W)
  e[#e + 1] = F:ent("long-handed-inserter", 6, b + 1, W); e[#e + 1] = F:ent("inserter", 6, b + 5, E)
  if coal then
    e[#e + 1] = F:ent("inserter", 3, b + 4, E, 1, 1, {filter = "coal"}); e[#e + 1] = F:ent("long-handed-inserter", 6, b + 4, W, 1, 1, {filter = "coal"})
  end
  e[#e + 1] = F:ent("medium-electric-pole", 3, b + 3); e[#e + 1] = F:ent("medium-electric-pole", 6, b + 3)
  e[#e + 1] = F:ent("small-electric-pole", 3, b + 7, nil, 1, 1, {wood = true})
  return e
end
function B.smelter_chunk(F, k)
  local e = {}
  for j = 2 * k, 2 * k + 1 do
    local b = 3 * j
    e[#e + 1] = furnace(F, 0, b, 1, b); e[#e + 1] = furnace(F, 7, b, 7, b)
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
B.SLOT_Q = {A = 0, B = 1, C = 7, D = 8, X = 3, Y = 4, Z = 5}
-- A pair shares its centre pole. For a three-machine pattern the two
-- handoffs sit beside the poles. Adjacent groups need no separating gap.
-- Store the geometry on the drawn spec so old saves finish their original rows.
function B.compact(spec)
  if not spec.product or spec.fluid or spec.export or spec.tail then return spec end
  local n = #spec.pattern
  if n ~= 1 and n ~= 3 and n ~= 5 then return spec end
  for i, key in ipairs(spec.pattern) do
    local c = spec.cells[key]
    if c.stock or c.machine then return spec end
    if c.feeds and (n == 5 and i % 2 == 0 or n ~= 5 and i ~= 2) then return spec end
    -- A doubled outer input needs the two columns nearest the shared pole.
    if c.inp2 then
      if not c.inp[c.inp2] or c.inp2 ~= "B" and (c.inp2 ~= "A" or i == 1 or i == n) then return spec end
      for slot in pairs(c.inp) do if slot ~= c.inp2 then return spec end end
    end
    if c.out2 and i == n and n > 1 then return spec end
  end
  local copy = {}
  for k, v in pairs(spec) do copy[k] = v end
  copy.group = n == 1 and 2 or n
  return copy
end
local function cell_start(spec, i)
  return 2 + 4 * i - (spec.group and floor(i / spec.group) or 0)
end
function B.row_len(n, spec)
  if not spec or not spec.group then return 4 * n + 2 end
  return cell_start(spec, n - 1) + (n % spec.group == 0 and 3 or 4)
end
-- Two parts on one belt, a lane each: `joint` names the slots that share (A with B, D with C). Both supplies still arrive where they would alone, but at
-- the head of the row they enter the nearer belt from either side, which gives each its own lane, and one short arm takes both. A row has five belts to
-- a machine otherwise, and belts were four pieces in ten of a whole factory. (Seen in a factory that makes a hundred times as much.)
local NEAR = {A = "B", B = "B", C = "C", D = "C"}
local HEAD = {A = {{0, 0, E}, {1, 0, S}}, B = {{0, 1, S}, {0, 2, E}, {1, 2, N}}, C = {{0, 7, N}, {0, 6, E}, {1, 6, S}}, D = {{0, 8, E}, {1, 8, N}}}
-- `laid`: slots that were there before (labs get their colours one after the other).
local function lanes(F, e, belts, from, last, joint, laid)
  local done = {}
  for slot in pairs(belts) do
    local near = joint and joint[slot] and NEAR[slot]
    if near then
      if from == 0 then for _, h in ipairs(HEAD[slot]) do e[#e + 1] = F:ent("transport-belt", h[1], h[2], h[3]) end end
      if not done[near] and not (laid and (laid[near] or laid[near == "B" and "A" or "D"])) then
        done[near] = true
        for p = math.max(from, 1), last do e[#e + 1] = F:ent("transport-belt", p, B.SLOT_Q[near], E) end
      end
    else for p = from, last do e[#e + 1] = F:ent("transport-belt", p, B.SLOT_Q[slot], E) end end
  end
end
-- Belts beside cells i0 .. i1; they grow with the row, so a short start needs only short belts.
function B.row_belts(F, spec, i0, i1, joint, laid, feed)
  local e, from, last = {}, i0 == 0 and 0 or cell_start(spec, i0 - 1) + 3, cell_start(spec, i1) + 2
  -- The longer bank grows first. Its neighbour only adds outer belts.
  local belts = spec.outer or spec.belts
  if feed then
    -- Shared outside belt between successive pairs. Build only a missing suffix.
    for p = feed.drawn, last do e[#e + 1] = F:ent("transport-belt", p, 8, E) end
    feed.drawn = math.max(feed.drawn, last + 1)
    belts = {A = belts.A, B = belts.B}
  end
  lanes(F, e, belts, from, last, joint, laid)
  -- an exported product leaves at the far end instead of the bus
  if spec.product then for p = from, last do e[#e + 1] = F:ent("transport-belt", p, 7, spec.export and E or W) end end
  return e
end
-- Across two shared belts the near and far arms trade reach, not columns.
local function arm(spec, slot)
  if spec.reverse_inputs then
    if slot == "A" then return SLOT.B[1] end
    if slot == "B" then return SLOT.A[1] end
  end
  return SLOT[slot][1]
end
-- cells i0..i1 (0-based) of the row; `seq` lists the cell type at every index.
function B.row_cells(F, spec, seq, i0, i1, machine, joint)
  local e = {}
  for i = i0, i1 do
    local c, p = spec.cells[seq[i + 1]], cell_start(spec, i)
    local group = spec.group
    local first = group and i % group == 0
    local last = group and i % group == group - 1
    -- Keep both outer inserters within two tiles of a wooden pole.
    local shift = first and 1 or 0
    e[#e + 1] = F:ent(c.machine or machine, p, 3, N, 3, 3, {recipe = c.recipe})
    local armed = {}
    for slot in pairs(c.inp or {}) do
      local at = joint and joint[slot] and NEAR[slot] or slot
      local s = SLOT[at]
      if not armed[at] then armed[at] = true; e[#e + 1] = F:ent(arm(spec, at), p + s[2] + (at == "D" and (last and -1 or 0) or shift), s[3], s[4]) end
    end
    if c.inp2 then
      local at = joint and joint[c.inp2] and NEAR[c.inp2] or c.inp2
      local s = SLOT[at]
      e[#e + 1] = F:ent(arm(spec, at), p + (last and 1 or 2), s[3], s[4])
    end
    local box = spec.chest and F:ent("passive-provider-chest", p, 7, nil, 1, 1, {bar = 6, part = spec.chest}) or c.stock and F:ent("passive-provider-chest", p, 7, nil, 1, 1, {part = c.recipe}) or nil
    if c.out then e[#e + 1] = F:ent("inserter", p + shift, 6, N, 1, 1, c.stock and {stock = {c.recipe, c.stock}, box = box} or nil) end
    if c.out and c.out2 then e[#e + 1] = F:ent("inserter", p + 1 + shift, 6, N) end
    if box then e[#e + 1] = box end
    -- hand over to the neighbours that take this part
    if c.feeds then
      local right, left = seq[i + 2], seq[i]
      if right and spec.cells[right].takes and spec.cells[right].takes[c.recipe] then
        e[#e + 1] = F:ent("inserter", p + 3, group and 5 or 4, W)
        if c.feeds2 then e[#e + 1] = F:ent("inserter", p + 3, 3, W) end
      end
      if left and spec.cells[left].takes and spec.cells[left].takes[c.recipe] then
        e[#e + 1] = F:ent("inserter", p - 1, group and 5 or 4, E)
        if c.feeds2 then e[#e + 1] = F:ent("inserter", p - 1, 3, E) end
      end
    end
    if group then
      if not last then e[#e + 1] = F:ent("medium-electric-pole", p + 3, 4) end
    else
      -- a lab row keeps the side of its last lab free for packs that come from elsewhere
      e[#e + 1] = F:ent("medium-electric-pole", p + 3, c.machine == "lab" and i == #seq - 1 and 6 or 5)
      e[#e + 1] = F:ent("small-electric-pole", p + 3, 2, nil, 1, 1, {wood = true})
      if i == 0 then for _, q in ipairs{2, 5} do e[#e + 1] = F:ent("small-electric-pole", q == 2 and joint and joint.A and 3 or 1, q, nil, 1, 1, {wood = true}) end end
    end
  end
  return e
end

---------------------------------------------------------------- fluid row
-- Machines that also need a fluid. q0 product belt (towards the bus), q1 pipe along the row, q2 stubs and long inserters,
-- q3..5 machines, q7 and q8 the two solid inputs. The pipe is fed from the far end at (row_len, 1).
function B.fluid_belts(F, spec, n, joint)
  local e, last = {}, 4 * n
  lanes(F, e, spec.belts, 0, last, joint)
  if spec.product then for p = 0, last do e[#e + 1] = F:ent("transport-belt", p, 0, W) end end
  for p = 2, B.row_len(n) - 1 do e[#e + 1] = F:ent("pipe", p, 1) end
  return e
end
function B.fluid_cells(F, spec, i0, i1, machine, joint)
  local e = {}
  for i = i0, i1 do
    local p = 2 + 4 * i
    local plant = spec.machine == "chemical-plant"
    e[#e + 1] = F:ent(spec.machine or machine, p, 3, N, 3, 3, {recipe = spec.product or spec.chest})
    if spec.chest then e[#e + 1] = F:ent("passive-provider-chest", p, 0, nil, 1, 1, {bar = 8, part = spec.chest}) end
    if plant then e[#e + 1] = F:ent("pipe", p, 2); e[#e + 1] = F:ent("pipe", p + 2, 2) else e[#e + 1] = F:ent("pipe", p + 1, 2) end
    e[#e + 1] = F:ent("long-handed-inserter", plant and p + 1 or p, 2, S)
    if spec.belts.C then e[#e + 1] = F:ent("inserter", p, 6, S) end
    if spec.belts.C and spec.c2 then e[#e + 1] = F:ent("inserter", p + 1, 6, S) end
    if spec.belts.D and not (joint and joint.D) then e[#e + 1] = F:ent("long-handed-inserter", p + 2, 6, S) end
    e[#e + 1] = F:ent("medium-electric-pole", p + 3, 5)
  end
  return e
end

---------------------------------------------------------------- acid plant
-- One chemical plant fed from the bus side: iron on q3, sulfur on q5. Water enters at (5, 2), acid leaves at (5, 6).
B.ACID_W, B.ACID_H = 6, 9
function B.acid(F)
  return {belts = {F:ent("transport-belt", 0, 3, E), F:ent("transport-belt", 0, 5, E)},
    plant = {F:ent("chemical-plant", 2, 3, N, 3, 3, {recipe = "sulfuric-acid"}), F:ent("inserter", 1, 3, W), F:ent("inserter", 1, 5, W), F:ent("medium-electric-pole", 1, 6),
      F:ent("pipe", 2, 2), F:ent("pipe", 3, 2), F:ent("pipe", 4, 2), F:ent("pipe", 2, 6), F:ent("pipe", 3, 6), F:ent("pipe", 4, 6)},
    water_goal = {5, 2}, acid_start = {5, 6, E}}
end

---------------------------------------------------------------- fuel block
-- Two refineries on advanced oil. q0 water, q2 crude, q4..8 refineries, q10 gas, q12 light, q14 heavy, q17..19 chemical plants, q21 solid
-- fuel towards the bus. Plants from the bus outwards: gas, gas, light, light, heavy (all to solid fuel) and lubricant.
-- Every fluid has a use of its own, so no surplus can stop the refineries while fuel is wanted.
B.FUEL_W, B.FUEL_H = 30, 22
function B.fuel(F)
  local o = {pipes = {}, machines = {}, belt = {}}
  local function P(n, p, q, d) o.pipes[#o.pipes + 1] = F:ent(n, p, q, d) end
  local function M(...) o.machines[#o.machines + 1] = F:ent(...) end
  for p = 3, 28 do P("pipe", p, 0) end
  for p = 5, 28 do P("pipe", p, 2) end
  for _, c in ipairs{4, 10} do
    M("oil-refinery", c - 2, 4, S, 5, 5, {recipe = "advanced-oil-processing"})
    P("pipe-to-ground", c - 1, 1, N); P("pipe-to-ground", c - 1, 3, S); P("pipe", c + 1, 3)
    P("pipe", c + 2, 9)
    P("pipe-to-ground", c, 9, N); P("pipe-to-ground", c, 11, S)
    P("pipe-to-ground", c - 2, 9, N); P("pipe-to-ground", c - 2, 13, S)
  end
  for p = 5, 12 do P("pipe", p, 10) end
  for p = 4, 28 do P("pipe", p, 12) end
  for p = 2, 25 do P("pipe", p, 14) end
  M("medium-electric-pole", 7, 5); M("medium-electric-pole", 7, 11)
  for i, k in ipairs{"gas", "gas", "light", "light", "heavy", "lubricant"} do
    local p = 3 + 4 * (i - 1)
    local r = k == "gas" and "solid-fuel-from-petroleum-gas" or k == "light" and "solid-fuel-from-light-oil" or k == "heavy" and "solid-fuel-from-heavy-oil" or "lubricant"
    M("chemical-plant", p, 17, N, 3, 3, {recipe = r})
    if k == "gas" then P("pipe-to-ground", p + 2, 16, S); P("pipe-to-ground", p + 2, 11, N)
    elseif k == "light" then P("pipe-to-ground", p + 2, 16, S); P("pipe-to-ground", p + 2, 13, N)
    else P("pipe", p + 2, 16); P("pipe", p + 2, 15) end
    if k ~= "lubricant" then M("inserter", p + 1, 20, N) end
    M("medium-electric-pole", p + 3, 18)
  end
  for p = 0, 20 do o.belt[#o.belt + 1] = F:ent("transport-belt", p, 21, W) end
  o.water_goal, o.crude_goal, o.light_start, o.lube_start = {29, 0}, {29, 2}, {29, 12, E}, {25, 20, S}
  return o
end

-- Two more refineries in the empty bay beside the first two: the rows for water, crude, light and heavy oil run past it already, the one for gas grows. (Those two never rested, and with them rocket fuel
-- stayed at 900 cans in a hundred thousand ticks, eighteen launches, with fifteen hundred chips and thirteen hundred structures lying ready.) The plants behind them have room for twice as much.
function B.more_fuel(F)
  local e = {}
  for _, c in ipairs{16, 22} do
    e[#e + 1] = F:ent("oil-refinery", c - 2, 4, S, 5, 5, {recipe = "advanced-oil-processing"})
    for _, q in ipairs{{"pipe-to-ground", c - 1, 1, N}, {"pipe-to-ground", c - 1, 3, S}, {"pipe", c + 1, 3}, {"pipe", c + 2, 9}, {"pipe-to-ground", c, 9, N}, {"pipe-to-ground", c, 11, S},
      {"pipe-to-ground", c - 2, 9, N}, {"pipe-to-ground", c - 2, 13, S}} do e[#e + 1] = F:ent(q[1], q[2], q[3], q[4]) end
  end
  for p = 13, 24 do e[#e + 1] = F:ent("pipe", p, 10) end
  e[#e + 1] = F:ent("medium-electric-pole", 13, 5); e[#e + 1] = F:ent("medium-electric-pole", 19, 5)
  return e
end

---------------------------------------------------------------- rocket silo
-- Processing units on q0 (long-handed), low-density structures on q1, rocket fuel on q13; each silo fills q3..11.
-- Multiple silos share the three horizontal feed belts with a 1-tile gap between 9x9 hulls (stride 10).
B.SILO_W, B.SILO_H = 14, 14
function B.silo_w(n) return B.SILO_W + 10 * ((n or 1) - 1) end
function B.silo(F, count)
  count = count or 1
  local belts, e, more = {}, {}, {}
  local span = 10 * (count - 1)
  for p = 0, 7 + span do belts[#belts + 1] = F:ent("transport-belt", p, 0, E); belts[#belts + 1] = F:ent("transport-belt", p, 13, E) end
  for p = 0, 9 + span do belts[#belts + 1] = F:ent("transport-belt", p, 1, E) end
  e[1] = F:ent("rocket-silo", 4, 3, N, 9, 9, {recipe = "rocket-part", silo = true})
  e[2] = F:ent("long-handed-inserter", 6, 2, N); e[3] = F:ent("inserter", 8, 2, N); e[4] = F:ent("inserter", 6, 12, S)
  e[5] = F:ent("medium-electric-pole", 7, 2); e[6] = F:ent("medium-electric-pole", 7, 12); e[7] = F:ent("medium-electric-pole", 3, 6)
  for i = 2, count do
    local dx = 10 * (i - 1)
    more[#more + 1] = {
      F:ent("rocket-silo", 4 + dx, 3, N, 9, 9, {recipe = "rocket-part", silo_extra = true}),
      F:ent("long-handed-inserter", 6 + dx, 2, N),
      F:ent("inserter", 8 + dx, 2, N),
      F:ent("inserter", 6 + dx, 12, S),
      F:ent("medium-electric-pole", 2 + dx, 2),
      F:ent("medium-electric-pole", 7 + dx, 2),
      F:ent("medium-electric-pole", 2 + dx, 12),
      F:ent("medium-electric-pole", 7 + dx, 12),
    }
  end
  return belts, e, #more > 0 and more or nil
end
-- Two chests on its free side and an arm each, for mixed loads; the pole between them reaches both. (An arm with filters and nothing on them takes nothing.)
function B.silo_docks(F)
  local list = {}
  for i, q in ipairs{4, 8} do list[i] = {F:ent("fast-inserter", 3, q, W, 1, 1, {filter = {}}), F:ent("requester-chest", 2, q)} end
  return list
end

---------------------------------------------------------------- landing pad
-- Packs from orbit land here. Their belt starts at (10, 3) and is filled from both sides, one kind a lane: white ones from above, metallurgic ones, once
-- there are any, from below. A third belt starts at (9, 6).
B.PAD_W, B.PAD_H = 11, 8
-- (The empty piece at (9, 3) makes that start a straight one. Without it white packs would come round a corner and fill the lane of the others.)
function B.pad(F)
  return {F:ent("transport-belt", 9, 3, E), F:ent("cargo-landing-pad", 0, 0, N, 8, 8, {pad = true}), F:ent("fast-inserter", 8, 2, W, 1, 1, {filter = "space-science-pack"}), F:ent("transport-belt", 9, 2, E), F:ent("transport-belt", 10, 2, S), F:ent("medium-electric-pole", 8, 5)}
end
function B.pad_outer(F, third)
  local e = {F:ent("fast-inserter", 8, 4, W, 1, 1, {filter = "metallurgic-science-pack"}), F:ent("transport-belt", 9, 4, E), F:ent("transport-belt", 10, 4, N)}
  if third then e[4] = F:ent("fast-inserter", 8, 6, W, 1, 1, {filter = "agricultural-science-pack"}) end
  return e
end

---------------------------------------------------------------- packs from elsewhere into a lab row
-- Up to three more packs arrive at the row's far end on q3, q4 and q5. Inserters hand them to the last lab and on from lab to lab.
-- `cut`: the outermost one forks right here, on its free side.
B.FEED = 8
function B.lab_feed(F, n, k, cut)
  local e, p = {F:ent("inserter", 4 * n + 1, 2 + k, E)}, 4 * n + 2
  for a = 0, B.FEED - 1 do e[#e + 1] = cut and a == 6 and F:ent("splitter", p + a, 2 + k, W, 1, 2) or F:ent("transport-belt", p + a, 2 + k, W) end
  return e
end
-- The two export belts have a spare lane for perishable packs. Draw from the last
-- tile so that even the first spoiled item at the lab arm can be taken away.
function B.lab_drain(F, n, k)
  local p = B.row_len(n)
  local reach, direction = k == 1 and -1 or 2, k == 1 and S or N
  return {F:ent(k == 1 and "fast-inserter" or "long-handed-inserter", p, 2 + k + reach, direction, 1, 1, {filter = "spoilage"}),
          F:ent("steel-chest", p, 2 + k + 2 * reach)}
end
function B.lab_chain(F, n)
  local e = {}
  for i = 0, n - 2 do e[#e + 1] = F:ent("inserter", 5 + 4 * i, 3, E) end
  return e
end
-- Requester chest and long-handed inserter into the last lab for outer packs that have no belt of their own (electromagnetic, cryogenic).
-- Sits on q = 0 (free when A and B share q = 1) and q = 2 (free beside the last lab); `lab_chain` hands them down the row.
function B.lab_outer(F, n, ask)
  return {F:ent("requester-chest", 4 * n, 0, nil, 1, 1, {ask = ask}), F:ent("long-handed-inserter", 4 * n, 2, N)}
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

-- Spare gas enters the reserved strip beyond the last refinery, between the crude and water lines.
function B.gas_inlet(F, nr, row)
  local far, neck = 4 + 5 * nr, {}
  for q = 5, row + 1, -1 do neck[#neck + 1] = F:ent("pipe", far, q) end
  for p = far, far + 2 do neck[#neck + 1] = F:ent("pipe", p, row) end
  return neck, F:tile(far + 3, row)
end

---------------------------------------------------------------- steam block
-- The first plant of a new game: boilers in pairs, two engines each, coal from chests that are filled by hand. Water enters at (-1, -2).
function B.plant(F, n)
  local parts = {}
  for i = 0, n - 1 do
    local a = 7 * math.floor(i / 2) + 3 * (i % 2)
    local first = {F:ent("boiler", a, -3, N, 3, 2), F:ent("burner-inserter", a + 1, -1, S), F:ent("iron-chest", a + 1, 0, nil, 1, 1, {bunker = true}), F:ent("steam-engine", a, -8, N, 3, 5)}
    if i == 0 then first[#first + 1] = F:ent("pipe", -1, -2) end
    if i % 2 == 0 then first[#first + 1] = F:ent("small-electric-pole", i == 0 and -1 or a - 1, -8) end
    if i > 0 and i % 2 == 0 then first[#first + 1] = F:ent("pipe", a - 1, -2) end
    if i % 2 == 1 then first[#first + 1] = F:ent("small-electric-pole", a + 3, -8) end
    parts[i + 1] = {first, {F:ent("steam-engine", a, -13, N, 3, 5)}}
  end
  return parts
end
-- Coal belt along b = 0, boilers and two engines on each side. A module is 7 tiles: two boilers a side and a pipe-and-pole gap.
-- Coal enters at (-1, 0) heading +a, water at (-1, -2).
B.STEAM_TOP, B.STEAM_H = -13, 27
function B.steam_head(F)
  return {F:ent("pipe", -1, -2), F:ent("pipe-to-ground", -1, -1, N), F:ent("pipe-to-ground", -1, 1, S), F:ent("pipe", -1, 2), F:ent("transport-belt", -1, 0, E),
    F:ent("medium-electric-pole", -1, -4), F:ent("medium-electric-pole", -1, 4),
    F:ent("medium-electric-pole", -1, -9), F:ent("medium-electric-pole", -1, 9),
    F:ent("small-electric-pole", -1, -3, nil, 1, 1, {wood = true}), F:ent("small-electric-pole", -1, 3, nil, 1, 1, {wood = true})}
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
  e[#e + 1] = F:ent("small-electric-pole", 7 * m + 6, 1, nil, 1, 1, {wood = true})
  return e
end

---------------------------------------------------------------- mall (the only bot-fed block)
-- Six machine pairs per 18 x 9 strip. A pair shares one requester, one provider and a medium pole on the tile that is left: steel makes
-- those, while a substation would need advanced circuits before the first one is made.
function B.mall_pair(x, y, c, machine, pole)
  local x0 = x + 3 * c
  local rx, px = x0 + 1.5, x0 + (c <= 2 and 0.5 or 2.5)
  local function e(n, ax, ay, d) return {n = n, x = ax, y = ay, d = d} end
  return {
    a = {e(machine, rx, y + 1.5, N), e("inserter", rx, y + 3.5, S), e("inserter", px, y + 3.5, N), e("requester-chest", rx, y + 4.5), e("passive-provider-chest", px, y + 4.5),
      e(pole or "medium-electric-pole", x0 + (c <= 2 and 2.5 or 0.5), y + 4.5)},
    b = {e(machine, rx, y + 7.5, S), e("inserter", rx, y + 5.5, N), e("inserter", px, y + 5.5, S)},
  }
end
---------------------------------------------------------------- mall on a belt loop
-- One closed belt with machines on both sides of it. What nearly every part is made of goes round on it, and an arm at each machine takes what its batch
-- still lacks; the chest beside the machine is left for the rest. (Carried in by one engineer, plates and gears kept the machines waiting nine looks out
-- of ten, a few steps away from belts and chests full of them.)
-- Tiles: x 2 and 27 and y 6 and 18 are the loop, clockwise. Eight pairs of machines inside it, eight single ones with chests of their own below, and above
-- it the works: machines that make gears, cable, circuits, sticks and pipes for the loop. At both ends docks, where a belt runs into it from the side: a wired piece
-- of belt lets in ten times what an arm does, stops at the very piece wanted, and takes no power.
-- What runs in lies on the outer lane, what arms bring from outside on the inner one, so neither can shut the other out.
B.RING = {w = 31, h = 25, slots = 24, port = {29, 2}, pole = {28, 5}, mast = {31, 12}, docks = {{29, 7}, {29, 10}, {29, 13}, {29, 16}, {0, 7}, {0, 10}, {0, 13}, {0, 16}}}
B.OLD_MALL = {w = 23, h = 27, port = {21, 13}, pole = {21, 16}, mast = {18, -1}}
local function tile(x, y, n, a, b, d, extra)
  local e = {n = n, x = x + a + 0.5, y = y + b + 0.5, d = d}
  for k, v in pairs(extra or {}) do e[k] = v end
  return e
end
-- Slot 0, 1, 2 ..: both halves of the pairs inside the loop from the right to the left, then the single machines below.
-- Returns the parts, the two arms to the loop, the pair they belong to and which half of it they are.
local FREE = {3, 6, 11, 12, 15, 20, 21, 24}   -- beside the first arm of each machine, where no pole stands
function B.ring_slot(x, y, slot, machine, pole)
  if slot >= B.RING.slots then return end
  local pair, half, c, top, row = floor(slot / 2), slot % 2, nil, 8, nil
  if slot < 16 then c, row = 7 - pair, half == 0 and 7 or 17
  else pair, half, c, top, row = slot - 8, 0, 23 - slot, 20, 19 end
  local p = B.mall_pair(x + 3, y + top, c, machine, pole)
  local ents = half == 0 and p.a or p.b
  -- (two of them: a drill takes twenty-three pieces, half a minute's work for one plain arm and four seconds' for the machine)
  local arms = {}
  for i, a in ipairs{4 + 3 * c, FREE[c + 1]} do arms[i] = tile(x, y, "fast-inserter", a, row, (row == 7 or row == 19) and N or S, {filter = {}, take = {pair + 1, half + 1, 2 + i}}) end
  return ents, arms, pair, half
end
function B.ring(x, y)
  local o = {belts = {}, poles = {}, read = {}, makers = {}}
  local function put(l, ...) l[#l + 1] = tile(x, y, ...); return l[#l] end
  -- (three pieces count, each for the arms and belts its wire reaches)
  for a = 2, 26 do local e = put(o.belts, "transport-belt", a, 6, E); if a == 12 then o.read[3] = e end end
  for b = 6, 17 do local e = put(o.belts, "transport-belt", 27, b, S); if b == 12 then o.read[1] = e end end
  for a = 27, 3, -1 do put(o.belts, "transport-belt", a, 18, W) end
  for b = 18, 7, -1 do local e = put(o.belts, "transport-belt", 2, b, N); if b == 12 then o.read[2] = e end end
  for _, b in ipairs{7, 17} do for _, a in ipairs{5, 9, 14, 18, 23} do put(o.poles, "medium-electric-pole", a, b) end end
  for _, a in ipairs{6, 10, 15, 21, 26} do put(o.poles, "medium-electric-pole", a, 1) end
  -- The works run by themselves: the arm that lays a part on the loop stops while enough of it goes round, and then the machine is full and stops too.
  -- (An arm without a filter takes just what its machine can use.)
  local function maker(l, item, a, out, side)
    l[#l + 1] = {n = "assembling-machine-2", x = x + a + 1.5, y = y + 3.5, d = N, recipe = item, maker = item}
    for q = 0, 2 do if q == out then put(l, "fast-inserter", a + q, 5, N, {filter = {}, gate = item, side = side or 3}) else put(l, "fast-inserter", a + q, 5, S) end end
  end
  -- cable goes straight on to the circuits between the two machines that make it: three to a circuit are more than an arm fishes off a belt
  local wire = {}
  maker(wire, "copper-cable", 3, 2); maker(wire, "electronic-circuit", 7, 2); maker(wire, "copper-cable", 11, 0)
  for b = 2, 3 do put(wire, "fast-inserter", 6, b, W); put(wire, "fast-inserter", 10, b, E) end
  o.makers["electronic-circuit"] = wire
  local gear, stick, pipe = {}, {}, {}
  maker(gear, "iron-gear-wheel", 14, 0); maker(gear, "iron-gear-wheel", 17, 0); maker(stick, "iron-stick", 20, 0); maker(pipe, "pipe", 23, 2, 1)
  o.makers["iron-gear-wheel"], o.makers["iron-stick"], o.makers.pipe = gear, stick, pipe
  return o
end
-- A dock: the belt that comes in, the wired piece that lets it onto the loop, and an arm that fills the chest the engineer takes from. `hand`: a chest and an
-- arm in the place of the belts, for what no belt brings. Returns what stands without the loop, and what needs it.
function B.ring_dock(x, y, i, item, bar, hand)
  local a, b = B.RING.docks[i][1], B.RING.docks[i][2]
  local at, d, side = a == 0 and 1 or 28, a == 0 and W or E, a == 0 and 2 or 1
  local pole = tile(x, y, "medium-electric-pole", at, b + 1)
  if hand then return {tile(x, y, "requester-chest", a, b, nil, {role = "hamper", feeds = item}), pole}, {tile(x, y, "fast-inserter", at, b, d, {filter = {}, gate = item, side = side})} end
  return {tile(x, y, "fast-inserter", a, b + 1, N), tile(x, y, "passive-provider-chest", a, b + 2, nil, {bar = bar, tap = item}), pole},
    {tile(x, y, "transport-belt", at, b, (d + 8) % 16, {gate = item, side = side})}
end
return B
