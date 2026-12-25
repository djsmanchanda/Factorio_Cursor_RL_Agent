-- Path: forge/belt/tiers.lua | Purpose: Build with the best machine known today, and swap it for a better one when the labs allow.
--
-- The layout names the last version of everything. A start from scratch puts down what it can make now in the same place: a stone furnace
-- where an electric one will stand, an iron chest where robots will fetch. As technologies come in, what stands is upgraded a few pieces at a time.
local E = require("engine")
local K = require("tech")
local M = {}
local min, max = math.min, math.max
M.FAMILY = {
  ["electric-furnace"] = {"stone-furnace", "steel-furnace", "electric-furnace"},
  ["assembling-machine-2"] = {"assembling-machine-1", "assembling-machine-2"},
  ["fast-inserter"] = {"inserter", "fast-inserter"},
  ["passive-provider-chest"] = {"iron-chest", "passive-provider-chest"},
  ["requester-chest"] = {"iron-chest", "requester-chest"},
}
local RANK = {}
for _, l in pairs(M.FAMILY) do for i, n in ipairs(l) do RANK[n] = i end end
-- Knowing how is not enough: a better furnace takes steel or advanced circuits by the hundred, a logistic chest only helps robots.
local function can(st, n)
  if K.locked(n) then return false end
  -- (in a new game steel is the scarcest thing of all before blue science: poles, pumpjacks, refineries and engines wait for it.
  -- Steel-line furnaces still upgrade early below; once blue science runs and steel is plentiful, new Bus-1 smelters use steel furnaces too.)
  if n == "steel-furnace" and st.hand then
    if not st.miles.blue then return false end
    local s = st.stock_seen and st.stock_seen["steel-plate"] or 0
    local b = st.stock_seen and st.stock_seen["stone-brick"] or 0
    st.steely = s > (st.steely and 80 or 160)
    return st.steely and st.tapped["steel-plate"] ~= nil and (st.tapped["stone-brick"] ~= nil or b >= 60) or false
  end
  if n == "steel-furnace" then return st.tapped["steel-plate"] ~= nil and st.tapped["stone-brick"] ~= nil end
  -- (two plates of steel each: with none being made, every machine still in line would wait for ever)
  if n == "assembling-machine-2" and st.hand then return st.tapped["steel-plate"] ~= nil or (st.stock_seen and st.stock_seen["steel-plate"] or 0) >= 100 end
  if n == "electric-furnace" then return st.tapped["advanced-circuit"] ~= nil end
  if n == "passive-provider-chest" or n == "requester-chest" then return st.robots_up or false end
  return true
end
function M.best(st, want)
  local l = M.FAMILY[want]
  if not l then return want end
  local pick = l[1]
  for _, n in ipairs(l) do if can(st, n) then pick = n end end
  return pick
end
-- A furnace of two tiles takes the corner of the three-tile place that touches the same inserters (`alt`).
local function shape(e, n)
  e.n = n
  e.x0, e.y0 = e.x0 or e.x, e.y0 or e.y
  if e.alt and prototypes.entity[n].tile_width == 2 then e.x, e.y = e.alt[1], e.alt[2] else e.x, e.y = e.x0, e.y0 end
end
local function sums(u)
  u.bom, u.k = {}, nil
  for _, e in pairs(u.ents) do local item = e.item or e.n; u.bom[item] = (u.bom[item] or 0) + 1 end
  for n, q in pairs(u.extra or {}) do u.bom[n] = (u.bom[n] or 0) + q end
  local w = 0
  for _, e in pairs(u.ents) do w = w + (E.MW[e.item or e.n] or 0) end
  u.mw = w
end
function M.fit(st, u)
  if u.swap or u.placed then return end
  local changed
  for _, e in pairs(u.ents) do
    local want = e.want or M.FAMILY[e.n] and e.n
    if want and not e.fixed then
      e.want = want
      local n = M.best(st, want)
      -- (the second bus is begun just before the labs know electric furnaces. Seventy-four stone ones stood there without ore or coal, and each was a fire
      -- more to walk to, for hours: that bus waits for the real ones, and what else belongs to it goes up first)
      if want == "electric-furnace" and st.hand and u.kind:sub(1, 2) == "c-" then n = want end
      if n ~= e.n or e.alt and not e.x0 then shape(e, n); changed = true end
    end
  end
  if changed then sums(u); E.reorder(st) end
end
-- Fit everything still in line whenever what we can make has changed.
function M.refresh(st)
  local sig = ""
  for _, w in ipairs{"electric-furnace", "assembling-machine-2", "fast-inserter", "passive-provider-chest", "requester-chest"} do sig = sig .. M.best(st, w) .. ";" end
  if sig ~= st.tier_sig then
    st.tier_sig, st.fitted = sig, #st.units
    for _, id in ipairs(st.queue) do M.fit(st, st.units[id]) end
    return true
  end
  for i = (st.fitted or 0) + 1, #st.units do M.fit(st, st.units[i]) end
  st.fitted = #st.units
end
-- What stands and could be better, a few pieces at a time: they share the line with new ones. One batch of each kind, and assemblers first:
-- every row runs at two thirds of its speed until it has the second kind, while a stone furnace only burns more coal.
local function better(u)
  if not u.better then u.better = {}; for _, e in pairs(u.ents) do if e.want then u.better[#u.better + 1] = e end end end
  return u.better
end
local ORDER = {"assembling-machine-2", "electric-furnace", "fast-inserter", "passive-provider-chest", "requester-chest"}
-- Maintain a compact list of units that can still be upgraded, preserving exact unit-id order.
local function up_candidates(st)
  local cand = st._up_units
  if not cand then
    cand = {}
    for i = 1, #st.units do
      local u = st.units[i]
      if not u.swap and not u.remove and u.kind ~= "cell" and u.kind ~= "smithy" and #better(u) > 0 then cand[#cand + 1] = i end
    end
    st._up_units, st._up_seen = cand, #st.units
  elseif (st._up_seen or 0) < #st.units then
    for i = (st._up_seen or 0) + 1, #st.units do
      local u = st.units[i]
      if not u.swap and not u.remove and u.kind ~= "cell" and u.kind ~= "smithy" and #better(u) > 0 then cand[#cand + 1] = i end
    end
    st._up_seen = #st.units
  end
  -- Periodically prune units whose upgradeable entities are all done/fixed/dead
  if game.tick % 3600 < st.cfg.plan_every then
    local keep = {}
    for _, id in ipairs(cand) do
      local u, any = st.units[id], false
      for _, e in ipairs(better(u)) do if not e.fixed and not e.dead and e.n ~= e.want then any = true; break end end
      if any then keep[#keep + 1] = id end
    end
    cand = keep; st._up_units = cand
  end
  return cand
end
function M.upgrade(st)
  if game.tick % 600 >= st.cfg.plan_every then return end
  local open, busy, fires = 0, {}, 0
  for _, l in ipairs{st.queue, st.active} do for _, id in ipairs(l) do local u = st.units[id]; if u.kind == "up-tier" then open = open + 1; busy[u.tag] = true; if u.tag == "electric-furnace" then fires = fires + 1 end end end end
  -- (one batch of eight at a time left two hundred and fifty fires burning seven hundred thousand ticks after electric furnaces were known)
  if st.hand and fires > 0 and fires < 3 and st.stock_seen and (st.stock_seen["steel-plate"] or 0) >= 250 and (st.stock_seen["advanced-circuit"] or 0) >= 120 and (st.stock_seen["stone-brick"] or 0) >= 100 then
    busy["electric-furnace"] = nil; open = min(open, 2)
  end
  -- (new furnaces first for the line in front that has everything else: swaps stand at the head of the queue and would take every one that is made. A precaution)
  if st.cold and game.tick - st.cold < 1200 and not (st.stock_seen and (st.stock_seen["steel-plate"] or 0) < 100) then busy["electric-furnace"] = true end
  if open >= 3 then return end
  local cand = up_candidates(st)
  local list, what = {}, nil
  -- the first robots can only take from chests they see: those of the mall and the taps come before everything else
  if st.hand and st.robots_up and not st.crew_up and not busy["passive-provider-chest"] and M.best(st, "passive-provider-chest") == "passive-provider-chest" then
    what = "passive-provider-chest"
    for _, id in ipairs(cand) do local u = st.units[id]; if u.done and (u.kind == "mall" or u.kind == "tap" or u.kind == "belt" or u.kind == "inserter") and #list < 8 then for _, e in ipairs(better(u)) do
      if e.want == what and not e.fixed and not e.up and not e.dead and #list < 8 and RANK[what] > (RANK[e.n] or 0) then list[#list + 1] = e end
    end end end
  end
  -- Then the machines that make the packs. The labs take every pack from the first belt-fed green one to blue science, and those machines work without a pause,
  -- while the rows before them stand on full belts: with their turn after belts, gears and circuits they came a hundred thousand ticks late.
  local packs = false
  if st.hand and #list == 0 and not busy["assembling-machine-2"] and M.best(st, "assembling-machine-2") == "assembling-machine-2" then
    for _, u in ipairs(st.units) do if u.done and not u.swap and not u.remove and u.kind ~= "mall" and #list < 8 then for _, e in ipairs(better(u)) do
      if e.want == "assembling-machine-2" and e.n == "assembling-machine-1" and e.recipe and e.recipe:find("%-science%-pack$") and not e.fixed and not e.up and not e.dead and #list < 8 then list[#list + 1] = e end
    end end end
    if #list > 0 then what, packs = "assembling-machine-2", true end
  end
  -- Next the stone furnaces of the steel lines, a few at a time and out of the first steel there is. (They used to wait until a hundred plates lay ready. One factory never
  -- had those: it made half its steel for four hundred thousand ticks, on twenty-eight stone furnaces, and the silo stood three hundred thousand ticks late.)
  if st.hand and #list == 0 and not busy["electric-furnace"] and M.best(st, "electric-furnace") == "electric-furnace" and (st.stock_seen and st.stock_seen["steel-plate"] or 0) < 100 then
    for _, u in ipairs(st.units) do if u.done and not u.swap and not u.remove and u.kind:find("steel") and #list < 4 then for _, e in ipairs(better(u)) do
      if e.n == "stone-furnace" and e.want == "electric-furnace" and not e.fixed and not e.up and not e.dead and #list < 4 then list[#list + 1] = e end
    end end end
    if #list > 0 then what = "electric-furnace" end
  end
  -- A stone furnace in a steel line is half as quick as the line is drawn for. A steel one is paid back in three minutes, and all that is built after it
  -- waits for steel: those go first. Electric ones follow as soon as their steel and red circuits are there: every one is a fire less to walk to, and stone
  -- furnaces, which are also half as quick, go before steel ones.
  local plenty, steel = true, st.stock_seen and st.stock_seen["steel-plate"] or 0
  local brick = st.stock_seen and st.stock_seen["stone-brick"] or 0
  local red_c = st.stock_seen and st.stock_seen["advanced-circuit"] or 0
  local lines = st.hand and st.designs[1].lines or {}
  local function unlit(u) local L = lines[u.kind:match("^(.*)%-smelt$") or ""]; return L and L.coal and not L.lit end
  if st.hand then
    plenty = steel >= 100 and red_c >= 40
    -- Fast-replace stone -> steel furnaces on steel lines (same 2x2 footprint, 2x steel output, ~96s payback, 0 red circuits, 0 power)
    -- until electric furnaces are actually buildable. Avoid hand-upgrading 80+ iron/copper furnaces pre-blue so the engineer stays on oil/blue.
    local elec_ready = not K.locked("electric-furnace") and st.tapped["advanced-circuit"] ~= nil
    if #list == 0 and not busy["steel-furnace"] and not K.locked("steel-furnace") and not elec_ready and steel >= 18 and brick >= 40 then
      what = "steel-furnace"
      for _, id in ipairs(cand) do local u = st.units[id]; if u.done and u.kind:find("steel") and #list < 8 then for _, e in ipairs(better(u)) do
        if e.n == "stone-furnace" and e.want and not e.fixed and not e.up and not e.dead and #list < 8 then list[#list + 1] = e end
      end end end
    end
  end
  if #list == 0 then for _, want in ipairs(ORDER) do
    what = M.best(st, want)
    -- (as many as lie ready, a whole smelter in one visit: a hundred new furnaces once lay in the chests while they were put up by eights)
    local most = st.hand and what == "electric-furnace" and max(8, min(24, st.stock_seen and st.stock_seen[what] or 0)) or 8
    -- Pass 0: unlit smelters (eliminates manual coal carrying). Pass 1: remaining stone furnaces (doubles speed).
    -- Pass 2: lit steel furnaces already run at 2.0 speed with zero electric draw and zero manual fueling, so defer their electric swap
    -- until bots fly and steel/red circuits are genuinely plentiful (still unlocks coal-belt sweep() late game without starving rockets/bots).
    local swap_lit = not st.hand or (st.crew_up and steel >= 400 and red_c >= 150 and not (st.wanting and game.tick - st.wanting < 1200))
    for pass = st.hand and want == "electric-furnace" and 0 or 2, 2 do
      if #list == 0 and not busy[what] and (plenty or want ~= "electric-furnace") and (pass < 2 or want ~= "electric-furnace" or swap_lit) then
        for _, id in ipairs(cand) do
          local u = st.units[id]
          if u.done and #list < most then for _, e in ipairs(better(u)) do
            if e.want == want and (pass == 2 or pass == 1 and e.n == "stone-furnace" or pass == 0 and unlit(u)) and not e.fixed and not e.up and not e.dead and #list < most and RANK[what] > (RANK[e.n] or 0) then list[#list + 1] = e end
          end end
        end
      end
    end
    if #list > 0 then break end
  end end
  if #list == 0 then return end
  local part, over = {}, false
  for _, e in ipairs(list) do
    e.up = true
    local q = {n = what, want = e.want, x = e.x, y = e.y, d = e.d, io = e.io, recipe = e.recipe, orig = e, fixed = true}
    if prototypes.entity[what].tile_width ~= prototypes.entity[e.n].tile_width then
      over = true
      q.x, q.y = e.x0, e.y0
      q.over = {n = e.n, x = e.x, y = e.y}
    else q.was = e.n end
    part[#part + 1] = q
  end
  local u = E.add(st, {kind = "up-tier", ents = part, swap = not over or nil, tag = what})
  table.remove(st.queue)
  -- (in a new game electric furnaces go before everything else: the coal ones are to be gone as soon as that can be)
  table.insert(st.queue, (packs or what == "steel-furnace" or what == "electric-furnace" and st.hand) and 1 or min(4, #st.queue + 1), u.id)
  E.reorder(st)
end
return M
