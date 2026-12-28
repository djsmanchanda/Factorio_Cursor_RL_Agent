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
  return machines
end
-- Every inner planet has had its engineer: no kit waits for red circuits any more.
local function settled(st)
  for _, t in ipairs(st.trips or {}) do if t.world ~= "aquilo" and t.step ~= "dead" and not (t.col and t.col.landed) then return false end end
  return st.trips ~= nil
end
N.settled = settled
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
  if st.cells then
    local delivered = st.cells[1].m.e
    local made = delivered and delivered.valid and delivered.products_finished or 0
    local need = math.max(0, 100 - (st.stock_seen[CELL] or 0))
    N.order(st.cells, {[CELL] = 10 * made + need})
  end
end
return N
