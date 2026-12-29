-- Path: forge/belt/nuclear.lua | Purpose: Pick a uranium strip on Nauvis, pipe acid through the drills and feed the nuclear kit workshop.
local E, D, R, T = require("engine"), require("design"), require("router"), require("terrain")
local frame = require("frame")
local K = require("tech")
local N = {}
local floor, abs, min, ceil = math.floor, math.abs, math.min, math.ceil
local ORE, ACID, CELL = "uranium-ore", "sulfuric-acid-barrel", "uranium-fuel-cell"
local BOX, REQ, ARM = "passive-provider-chest", "requester-chest", "fast-inserter"
local function key(x, y) return x * 4096 + y end

-- Consecutive drills share their side fluid connections. The entire row has one
-- acid inlet, one ore belt and no centrifuge standing on unmined ore.
local function strips(st)
  local list = {}
  local origin = st.ports[1]
  for _, r in ipairs(E.surface().find_entities_filtered{name = ORE, area = {{-T.R + 10, -T.R + 10}, {T.R - 10, T.R - 10}}}) do
    local x, y = floor(r.position.x), floor(r.position.y)
    if x%2 == 0 and y%2 == 0 then
      for rot = 0, 3 do
        local g = frame(nil, x, y, rot)
        local n = 0
        for i = 0, 9 do
          local a, b, w, h = g:rect(3 * i - 1, -1, 5, 5)
          if T.amount(ORE, a, b, w, h) < 3000 or T.any_ore(a, b, w, h) ~= T.ore(ORE, a, b, w, h)
            or not T.clear(a, b, w, h) or not E.rect_free(st, g:rect(3 * i, -1, 3, 5)) then break end
          n = n + 1
        end
        if n >= 3 then
          local ex, ey = g:tile(n * 3, -1)
          list[#list + 1] = {g = g, n = n, x = ex, y = ey, score = abs(ex - origin.x) + abs(ey - origin.y) - n * 28, index = #list + 1}
        end
      end
    end
  end
  table.sort(list, function(a, b) if a.score ~= b.score then return a.score < b.score end return a.index < b.index end)
  return list
end
local function connect(st, p)
  local mine, g = {}, p.g
  for i = 0, p.n - 1 do
    mine[#mine + 1] = g:ent("electric-mining-drill", 3 * i, 0, 0, 3, 3)
    mine[#mine + 1] = g:ent("medium-electric-pole", 3 * i, 3)
    for x = 3 * i, 3 * i + 2 do mine[#mine + 1] = g:ent("transport-belt", x, -1, 4) end
  end
  E.claim(st, mine)
  local n = min(6, ceil(p.n * 0.25 * 1.5 * 12 / 10))
  local G = D.find_block(st, 4 * n + 9, 10, 0, 0, p.x, p.y, 65, function(F)
    local x, y = F:tile(0, 0)
    return abs(x - p.x) + abs(y - p.y)
  end)
  if not G then return end
  local line, lab = {}, {}
  for x = 0, n * 4 - 1 do line[#line + 1] = G:ent("transport-belt", x, 0, 4) end
  for i = 0, n - 1 do
    local x = 4 * i
    lab[#lab + 1] = G:ent("centrifuge", x, 2, 0, 3, 3, {recipe = "uranium-processing"})
    lab[#lab + 1] = G:ent(ARM, x + 1, 1, 0)
    lab[#lab + 1] = G:ent("medium-electric-pole", x + 3, 3)
    for j, item in ipairs{"uranium-235", "uranium-238"} do
      lab[#lab + 1] = G:ent(ARM, x + j - 1, 5, 0, 1, 1, {filter = item})
      lab[#lab + 1] = G:ent(BOX, x + j - 1, 6)
    end
  end
  local x = 4 * n + 2
  local unload = {G:ent("assembling-machine-2", x, 3, 0, 3, 3, {recipe = "empty-" .. ACID}),
    G:ent(REQ, x - 2, 4, nil, 1, 1, {ask = {[ACID] = 20}}), G:ent(ARM, x - 1, 4, 12), G:ent(ARM, x + 3, 4, 12), G:ent(BOX, x + 4, 4),
    G:ent("medium-electric-pole", x + 1, 2)}
  local a, b = G:tile(-1, 0)
  local belt = D.run_belt(st, "uranium", p.x, p.y, 1 + g:dir(4) / 4, a, b, 1 + G:dir(4) / 4)
  if not belt then return end
  local tx, ty = g:tile(1, 3)
  for i = 6, 10 do E.set(st, "occ", key(G:tile(x + 1, i)), nil) end
  local sx, sy = G:tile(x + 1, 6)
  E.refluid(st)
  local pipes = R.pipe(st, {{sx, sy, 1 + G:dir(8) / 4}}, tx, ty)
  if not pipes then return end
  E.claim(st, pipes)
  return {mine = mine, belt = belt, line = line, lab = lab, unload = unload, pipes = pipes}
end

-- A single batch of any kit part. The same recipe quantities drive the requests
-- and the expedition's bill. Limit the number of large capital items in progress.
function N.workshop(g, recipes)
  local list, machines = {}, {}
  for i, item in ipairs(recipes) do
    local y = 4 * (i - 1)
    local m = g:ent("assembling-machine-2", 2, y, 0, 3, 3, {recipe = item})
    local req = g:ent(REQ, 0, y + 1)
    machines[#machines + 1] = {m = m, req = req, item = item}
    for _, e in ipairs{m, req, g:ent(ARM, 1, y + 1, 12), g:ent(ARM, 5, y + 1, 12), g:ent(BOX, 6, y + 1, nil, 1, 1, {bar = 2}), g:ent("medium-electric-pole", 3, y + 3)} do list[#list + 1] = e end
  end
  return list, machines
end
function N.order(machines, targets)
  for _, q in ipairs(machines) do
    local m, req = q.m.e, q.req.e
    if m and req and m.valid and req.valid and m.get_recipe() then
      local recipe = prototypes.recipe[q.item]
      local need = ceil((targets[q.item] or 0) / recipe.products[1].amount) - m.products_finished
      local point = req.get_requester_point()
      local sec = point.sections[1] or point.add_section()
      for i, g in ipairs(recipe.ingredients) do
        local k = min(g.amount, g.amount * (need - (m.crafting_progress > 0 and 1 or 0)) - m.get_item_count(g.name))
        if k > 0 then sec.set_slot(i, {value = {type = "item", name = g.name, quality = "normal"}, min = k})
        else sec.clear_slot(i) end
      end
    end
  end
end

function N.draw(st, acid)
  if not T.ready() then T.survey(E.surface()) end
  local options = strips(st)
  if #options == 0 then return nil, "no uranium strip" end
  local saved, tag = st.journal, st.tag
  st.journal = {}
  local plan
  for i = 1, min(#options, 16) do
    plan = connect(st, options[i])
    if plan then break end
    E.rollback(st, 0)
  end
  local tap = plan and D.sip(st, acid, ACID, {barrel = 20}, 4)
  local base = st.ports[1]
  local site = tap and D.find_block(st, 7, 4, 0, 0, base.x, base.y, 100, function(g)
    local x, y = g:at(3, 2);return abs(x - base.x) + abs(y - base.y)
  end)
  if not site then E.rollback(st, 0) end
  st.journal, st.tag = saved, tag
  if not site then return nil, not plan and "no route" or not tap and "no acid tap" or "no workshop" end
  local kit, machines = N.workshop(site, {CELL})
  local n0 = #st.units
  local function emit(kind, list, opts)
    for _, e in ipairs(list) do if e.n == REQ or e.n == BOX then E.cover(st, e.x, e.y, 23) end end
    E.emit(st, kind, list, opts)
  end
  emit("uranium-acid", tap)
  emit("uranium-acid", plan.unload)
  emit("uranium-pipe", plan.pipes, {nowire = true})
  emit("uranium-mine", plan.mine)
  emit("uranium-belt", plan.belt, {nowire = true})
  emit("uranium-belt", plan.line, {nowire = true})
  emit("uranium-processing", plan.lab)
  emit("nuclear-cells", kit)
  E.lead(st, n0)
  return machines
end
-- Every inner planet has had its engineer: no kit waits for red circuits any more.
local function settled(st)
  for _, t in ipairs(st.trips or {}) do if t.world ~= "aquilo" and t.step ~= "dead" and not (t.col and t.col.landed) then return false end end
  return st.trips ~= nil
end
N.settled = settled

---------------------------------------------------------------- power for home
-- Two reactors side by side give a hundred and sixty megawatts. (From 2.7 million ticks on home was short of power in every look at it: 246 megawatts, a new solar field gives one, and the boilers that burn
-- solid fuel wait for what the rockets leave. A hundred pieces stayed in the queue and the robots at six hundred, while a hundred pieces of uranium-235 and twenty-two thousand of the other lay in the chests.)
-- Heat runs along y = 0 to both sides, exchangers stand above and below it, two turbines behind each. The water goes round the top. `(-14, 0)` is where it comes in. In one column of every quarter a substation
-- stands in place of the second turbine: 28 of them take 163 megawatts.
N.W, N.H, N.X, N.Y = 37, 27, -14, -14
function N.pile(F)
  local HEAT, S = "heat-pipe", 8
  local reactors, heat, boil, spin, wires, pipes, fuel = {}, {}, {}, {}, {}, {}, {}
  for i = 0, 1 do
    local x = 5 * i
    reactors[i + 1] = F:ent("nuclear-reactor", x, -2, nil, 5, 5)
    fuel[#fuel + 1] = F:ent(REQ, x + 2, -4, nil, 1, 1, {ask = {[CELL] = 3}})
    fuel[#fuel + 1] = F:ent(ARM, x + 2, -3, 0)
    fuel[#fuel + 1] = F:ent(ARM, x + 4, -3, S)
    fuel[#fuel + 1] = F:ent(BOX, x + 4, -4)
  end
  for _, x0 in ipairs{-12, 10} do
    for x = x0, x0 + 11 do heat[#heat + 1] = F:ent(HEAT, x, 0) end
    for c = 0, 3 do
      local x, sub = x0 + 3 * c, x0 < 0 and c == 2 or x0 > 0 and c == 1
      boil[#boil + 1] = F:ent("heat-exchanger", x, -2, 0, 3, 2)
      boil[#boil + 1] = F:ent("heat-exchanger", x, 1, S, 3, 2)
      spin[#spin + 1] = F:ent("steam-turbine", x, -7, 0, 3, 5)
      spin[#spin + 1] = F:ent("steam-turbine", x, 3, 0, 3, 5)
      if sub then
        wires[#wires + 1] = F:ent("substation", x, -10, nil, 2, 2); wires[#wires + 1] = F:ent("substation", x, 8, nil, 2, 2)
      else
        spin[#spin + 1] = F:ent("steam-turbine", x, -12, 0, 3, 5)
        spin[#spin + 1] = F:ent("steam-turbine", x, 8, 0, 3, 5)
      end
    end
  end
  wires[#wires + 1] = F:ent("substation", 5, -6, nil, 2, 2); wires[#wires + 1] = F:ent("substation", 5, 7, nil, 2, 2)
  for y = -14, 1 do pipes[#pipes + 1] = F:ent("pipe", -13, y); pipes[#pipes + 1] = F:ent("pipe", 22, y) end
  for x = -12, 21 do pipes[#pipes + 1] = F:ent("pipe", x, -14) end
  return reactors, heat, boil, spin, wires, pipes, fuel
end
local function build(st)
  if not T.ready() then T.survey(E.surface()) end
  local base = st.ports[1]
  local saved, tag = st.journal, st.tag
  st.journal = {}
  local pumps, coast = #st.pumps, {}
  for i = 1, #T.water, 40 do local k = T.water[i]; local wx = floor(k / 4096 + 0.5); coast[#coast + 1] = {wx, k - wx * 4096} end
  local F = D.find_block(st, N.W, N.H, N.X, N.Y, base.x, base.y, 200, function(F)
    local x, y = F:at(N.X, 0)
    local s = 1e9
    for _, w in ipairs(coast) do local d = abs(w[1] - x) + abs(w[2] - y); if d < s then s = d end end
    return 0.5 * (abs(x - base.x) + abs(y - base.y)) + s
  end)
  local run
  if F then
    local x, y = F:tile(N.X, 0)
    E.set(st, "occ", key(x, y), nil)
    run = D.water(st, "reactors", x, y)
  end
  if not run then
    E.rollback(st, 0); st.journal, st.tag = saved, tag
    while #st.pumps > pumps do table.remove(st.pumps) end
    return nil, F and "no way for water" or "no ground"
  end
  st.journal, st.tag = saved, tag
  local reactors, heat, boil, spin, wires, pipes, fuel = N.pile(F)
  local n0 = #st.units
  E.emit(st, "pile", wires)
  E.emit(st, "pile", reactors, {nowire = true})
  E.emit(st, "pile", boil, {nowire = true})
  E.emit(st, "pile", heat, {nowire = true})
  E.emit(st, "pile", pipes, {nowire = true})
  E.emit(st, "pile-water", run, {nowire = true})
  E.emit(st, "pile", spin, {nowire = true, size = 7})
  E.emit(st, "pile", fuel, {nowire = true})
  for _, e in ipairs(fuel) do if e.n == REQ or e.n == BOX then E.cover(st, e.x, e.y, 23) end end
  -- (before what waits for power: it is what that waits for)
  -- (Without the poles and roboports they hang from the plant stood after 200,000 ticks and its chests for fuel outside the network of the robots.)
  E.lead(st, n0)
  return {r = reactors, t = spin}
end
-- What it gives now, in megawatts: hot reactors, as far as there are turbines.
function N.power(st)
  local p = st.pile
  if not p then return 0 end
  local hot, turn = 0, 0
  for _, e in ipairs(p.r) do local x = e.e; if x and x.valid and x.temperature >= 500 and x.burner and x.burner.remaining_burning_fuel > 0 then hot = hot + 1 end end
  if hot == 0 then return 0 end
  for _, e in ipairs(p.t) do if e.e and e.e.valid then turn = turn + 1 end end
  return min(hot == 2 and 160 or 40, 5.82 * turn)
end
-- (With one inner planet still to come: steam is at its end from 1.3 million ticks on, and all that is drawn after that waits for power.)
local function near(st)
  local n, all = 0, 0
  for _, t in ipairs(st.trips or {}) do if t.world ~= "aquilo" and t.step ~= "dead" then all = all + 1; if t.col and t.col.landed then n = n + 1 end end end
  return all > 0 and n >= math.max(1, all - 1)
end
-- (Before the block of the second bus, not after its last piece: that one took from 1.94 to 2.38 million ticks, half of it held back for want of power, with forty cells in the chests all the while. Steam gave its
-- 188 megawatts from 1.8 million on and no more, and at night the machines ran at four fifths.)
function N.due(st)
  if st.pile or st.cfg.home_pile == false or game.tick < (st.next_pile or 0) or not st.cells or not st.crew_up or not near(st) then return false end
  return not (K.locked("nuclear-reactor") or K.locked("steam-turbine") or K.locked("heat-exchanger")) and (st.stock_seen[CELL] or 0) >= 20
end
local function pile(st)
  if not N.due(st) then return end
  local why
  st.pile, why = build(st)
  st.next_pile = game.tick + 36000
  E.log{event = "pile", ok = st.pile ~= nil, why = why, at = st.pile and {st.pile.r[1].x, st.pile.r[1].y} or nil}
end
function N.tick(st)
  if st.cfg.polar_pending or not st.robots_up then return end
  if not st.cells and game.tick >= (st.next_uranium or 0) then
    local acid = st.D2 and st.D2.acid
    local tech = E.force().technologies
    if not acid or not acid.pipes or not tech["uranium-mining"].researched or not tech["logistic-system"].researched then return end
    local why
    st.cells, why = N.draw(st, acid.pipes)
    st.next_uranium = game.tick + 36000
    E.log{event = "uranium", ok = not not st.cells, why = why}
  end
  -- Three pieces of uranium-235 in a hundred thousand ticks: fifteen go into the first biolabs, one into every ten cells, and the drills set the pace.
  -- (Forty modules, two hundred red circuits: ordered while the kit for Gleba was made they helped to hold it up, forty thousand ticks for two requester chests.)
  if st.cells and not st.cells_fast and st.cfg.uranium_fast ~= false and st.crew_up and st.silo and st.silo.valid and not K.locked("speed-module") and settled(st) then
    local list, all = {}, true
    for _, u in ipairs(st.units) do if u.kind == "uranium-mine" or u.kind == "uranium-processing" then
      all = all and u.done ~= nil
      for _, e in pairs(u.ents) do if (e.n == "electric-mining-drill" or e.n == "centrifuge") and e.e and e.e.valid then list[#list + 1] = {n = e.n, x = e.x, y = e.y, e = e.e} end end
    end end
    if all and #list > 0 then
      st.cells_fast = true
      E.modules(st, "up-speed", list, "speed-module")
      E.log{event = "uranium", step = "modules", machines = #list}
    end
  end
  pile(st)
  if st.cells then
    local delivered = st.cells[1].m.e
    local made = delivered and delivered.valid and delivered.products_finished or 0
    -- (every ten of them take a piece of uranium that a third of a biolab is made of)
    local keep = st.cfg.biolabs and K.locked("rocket-turret") and 20 or 100
    if st.bio_short then keep = st.cfg.biolabs and K.locked("rocket-turret") and 12 or 40 end   -- (`B.short`: the labs' share of the uranium first)
    local need = math.max(0, keep - (st.stock_seen[CELL] or 0))
    N.order(st.cells, {[CELL] = 10 * made + need})
  end
end
return N
