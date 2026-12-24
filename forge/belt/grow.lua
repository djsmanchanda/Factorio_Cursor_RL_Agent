-- Path: forge/belt/grow.lua | Purpose: Raise output in place: find the link that holds science back and give it better parts.
--
-- Every few seconds each area is asked how many of its machines are working and what the idle ones wait for. When the labs go
-- hungry the search walks upstream from them: from the missing pack to the area that makes it, on to what that area misses, until
-- it reaches one that never rests. That area gets the next step of its ladder: a waiting supply line, speed modules and faster
-- inserters, better assemblers, or faster belts. Then the measurement starts afresh.
local E = require("engine")
local K = require("tech")
local G = {}
local floor, min, max, huge = math.floor, math.min, math.max, math.huge
local FAST = {["transport-belt"] = "fast-transport-belt", ["underground-belt"] = "fast-underground-belt", splitter = "fast-splitter"}
local BETTER = {["assembling-machine-2"] = "assembling-machine-3"}
local WORKER = {["stone-furnace"] = true, ["steel-furnace"] = true, ["assembling-machine-1"] = true, ["electric-mining-drill"] = true, ["electric-furnace"] = true, ["assembling-machine-2"] = true, ["assembling-machine-3"] = true,
  ["chemical-plant"] = true, ["oil-refinery"] = true, lab = true, pumpjack = true}
local SKIP = {shop = true, cell = true, smithy = true, plant = true, pilot = true, store = true, clear = true, road = true, ["mall-pole"] = true, ["up-tier"] = true, mall = true, boot = true, retire = true, port = true, depot = true, steam = true, ["steam-mine"] = true}

-- Everything that stands, by area. In a mixed row every recipe is an area of its own: helpers that rest would hide the machine
-- that never does. Belts and inserters are kept with the row. Areas keep their own records, because a swap changes a piece's name.
local function area(st, key, kind)
  local a = st.areas[key] or {key = key, kind = kind, work = {}, arms = {}, belts = {}, step = 0, busy = 0, miss = {}}
  st.areas[key] = a
  return a
end
local function learn(st)
  st.areas = st.areas or {}
  for i = (st.learnt or 0) + 1, #st.units do
    local u = st.units[i]
    if not u.done then return end
    st.learnt = i
    if not SKIP[u.kind] and not u.swap and not u.mods and not u.remove then
      local row = area(st, u.kind, u.kind)
      -- drills that came later get the same treatment as the first ones
      if u.kind:find("%-mine$") and row.step > 0 then row.step = 0; row.full = nil end
      for _, e in pairs(u.ents) do
        local r = {n = e.n, x = e.x, y = e.y, d = e.d, io = e.io, recipe = e.recipe, ent = st.hand and e or nil}
        if WORKER[e.n] then
          local part = u.kind:match("%-(mine)$") or u.kind:match("%-(smelt)$")
          local a = e.recipe and area(st, u.kind .. "/" .. e.recipe, u.kind) or row
          a.work[#a.work + 1] = r
          a.makes = part == "mine" and "ore " .. u.kind:sub(1, -6) or part == "smelt" and u.gives or e.recipe and prototypes.recipe[e.recipe].products[1].name or e.n == "pumpjack" and "crude-oil" or nil
        elseif e.n == "inserter" then row.arms[#row.arms + 1] = r
        elseif FAST[e.n] then r.lane = u.lane; row.belts[#row.belts + 1] = r end
      end
    end
  end
end

-- What an idle machine waits for, as item or fluid names.
local function lacks(e, r, kind, note)
  if e.name == "lab" then
    local tech = E.force().current_research
    local inv = e.get_inventory(defines.inventory.lab_input)
    for _, g in pairs(tech and tech.research_unit_ingredients or {}) do if inv.get_item_count(g.name) == 0 then note(g.name) end end
  elseif r.recipe then
    local inv = e.get_inventory(defines.inventory.crafter_input)
    for _, g in pairs(prototypes.recipe[r.recipe].ingredients) do
      local have = g.type == "fluid" and e.get_fluid_count(g.name) or inv and inv.get_item_count(g.name) or 0
      if have < g.amount then note(g.name) end
    end
  elseif e.type == "furnace" and e.status == defines.entity_status.no_ingredients then note("ore " .. kind:sub(1, -7)) end
end
local function sample(st)
  local s, code, blend = E.surface(), defines.entity_status, st.cfg.grow_blend
  for _, a in pairs(st.areas) do
    local n, k, miss = 0, 0, {}
    -- in a new game the same place holds a better machine from time to time
    if st.hand then for _, l in ipairs{a.work, a.arms, a.belts} do for _, r in ipairs(l) do local e = r.ent; if e and (r.n ~= e.n or r.x ~= e.x) then r.n, r.x, r.y, r.e = e.n, e.x, e.y, nil end end end end
    for _, r in ipairs(a.work) do
      if not (r.e and r.e.valid) then r.e = s.find_entity(r.n, {r.x, r.y}) end
      if r.e then
        n = n + 1
        if r.e.status == code.working or r.e.status == code.low_power then k = k + 1
        else lacks(r.e, r, a.kind, function(name) miss[name] = (miss[name] or 0) + 1 end) end
      end
    end
    if n > 0 then
      a.busy = a.busy + (k / n - a.busy) * blend
      for name in pairs(miss) do a.miss[name] = a.miss[name] or 0 end
      for name, q in pairs(a.miss) do a.miss[name] = q + ((miss[name] or 0) / n - q) * blend end
    end
  end
end

-- What a lane's yellow belt can carry. Rows on one side of the bus fill only half of it.
local function room(l)
  local side, both = nil, not l.rows
  for _, p in ipairs(l.rows or {}) do both = both or side and side ~= p.sd; side = p.sd end
  return both and 14.5 or 7.25
end
-- From a hungry area upstream to the one that sets the pace. Returns an area, or a lane whose belt is the limit.
local function culprit(st, a, seen)
  if seen[a.key] then return end
  seen[a.key] = true
  if a.busy >= st.cfg.grow_busy and not a.full then return a end
  local want = {}
  for name, q in pairs(a.miss) do if q > 0.05 then want[#want + 1] = {name, q} end end
  table.sort(want, function(p, q) if p[2] ~= q[2] then return p[2] > q[2] end return p[1] < q[1] end)
  for _, w in ipairs(want) do
    local from, own = {}, st.areas[a.kind .. "/" .. w[1]]
    -- a part made inside the row comes from there and nowhere else
    if own and own ~= a then from[1] = own
    else for _, o in pairs(st.areas) do if o.makes == w[1] and #o.work > 0 and o ~= a then from[#from + 1] = o end end end
    table.sort(from, function(p, q) if p.busy ~= q.busy then return p.busy > q.busy end return p.key < q.key end)
    for _, o in ipairs(from) do
      local c, lane = culprit(st, o, seen)
      if c or lane then return c, lane end
    end
    -- its makers rest although it is missed here: the belt between them is the limit
    if from[1] and from[1].busy < 0.75 then
      for _, D in ipairs(st.designs) do for _, l in ipairs(D.demand.lanes[w[1]] or {}) do if l.id and not l.fast and l.load * 1.7 > room(l) then return nil, l end end end
    end
  end
  if a.busy >= 0.6 and not a.full then return a end
end

-- What the labs should use of every pack, a second. With `climb` it rises with every technology learnt and every level of an endless one: what is
-- plenty for the first drills would take days for the last ones. The packs of the second bus start low and catch up.
local function learnt()
  local n = 0
  for name, t in pairs(E.force().technologies) do
    local first = prototypes.technology[name].level
    n = n + (t.researched and 1 or 0) + max(0, t.level - first)
  end
  return n
end
function G.target(st)
  local c = st.cfg.climb
  if not c then return st.cfg.target, st.cfg.campus_target end
  if not st.aim_t or game.tick - st.aim_t > 3600 then
    st.aim_t = game.tick
    st.aim = max(st.cfg.rate, min(c.most, learnt() * c.per))
  end
  return st.aim, min(st.aim, st.cfg.campus_target * max(1, st.aim) ^ 2)
end
-- How much of its goal the scarcest pack of the present research reaches, measured at the labs over ten minutes.
local function score(st)
  local stats, tech, low = E.force().get_item_production_statistics(storage.world or "nauvis"), E.force().current_research, nil
  local target, campus = G.target(st)
  for _, g in pairs(tech and tech.research_unit_ingredients or {}) do
    local goal = target
    for _, D in ipairs(st.designs) do for _, n in ipairs(D.demand.packs) do if n == g.name and D.pre ~= "" then goal = campus end end end
    if st.outer and st.outer[g.name] then goal = st.outer[g.name] end
    local q = stats.get_flow_count{name = g.name, category = "output", precision_index = defines.flow_precision_index.ten_minutes, count = false} / 60
    low = min(low or huge, q / goal)
  end
  return low or 1
end

-- The best speed module there is, as its number. The second kind takes processing units, which only the second bus makes.
local MODULE = {"speed-module", "speed-module-2"}
local function known() local st = storage.F; return st and st.miles.utility and not K.locked("speed-module-2") and 2 or 1 end
local function speed_up(st, list, k) E.modules(st, "up-speed", list, MODULE[k or 1]) end
local function swap(st, kind, list, to)
  if #list == 0 then return end
  E.upgrade(st, kind, list, to)
  for _, r in ipairs(list) do if to[r.n] and not r.ent then r.n = to[r.n]; r.e = nil end end
end

-- The ladder of one area. Returns a word for the log, or nil when nothing is left to improve.
local function improve(st, a, open_line)
  a.step = a.step + 1
  local key, part = a.kind:match("^(.+)%-(%a+)$")
  if part == "mine" or part == "smelt" then
    local L = open_line(key)
    if L then a.step = a.step - 1; return "line " .. L end
    if a.step <= known() then speed_up(st, a.work, a.step); return "modules" end
    return nil
  end
  if a.work[1].recipe and a.work[1].n:find("^assembling") then
    local row = st.areas[a.kind]
    if a.step == 1 then
      if not row.armed then row.armed = true; swap(st, "up-inserters", row.arms, {inserter = "fast-inserter"}) end
      speed_up(st, a.work); return "modules"
    end
    if a.step == 2 then swap(st, "up-assemblers", a.work, BETTER); speed_up(st, a.work); return "assemblers" end
    if a.step == 3 and known() >= 2 then speed_up(st, a.work, 2); return "modules" end
    return nil
  end
  if a.step <= known() then speed_up(st, a.work, a.step); return "modules" end
end
-- A lane that runs full gets fast belts all the way: the belts of the areas that fill it, the lane, and the rows that draw heavily.
local function widen(st, l)
  l.fast = true
  local list, kinds = {}, {}
  for _, p in ipairs(l.rows or {}) do kinds[p.key .. "-belt"] = true end
  for _, L in ipairs(l.lines or {}) do kinds[L.key .. "-belt"] = true; kinds[L.key .. "-mine"] = true end
  for _, D in ipairs(st.designs) do for _, p in ipairs(D.rows) do for slot, o in pairs(p.row.inp) do
    if o == l and p.row.need[slot] * p.row.take > 5 then kinds[p.key .. "-belt"] = true end
  end end end
  for _, a in pairs(st.areas) do for _, r in ipairs(a.belts) do if r.lane == l.id or kinds[a.kind] then list[#list + 1] = r end end end
  swap(st, "up-belts", list, FAST)
end
-- Is there work in line that comes before upgrades? Swaps for a better kind and solar fields go on for ever, and a piece whose last part was lost
-- can stay open for a long time: none of those may keep the factory from growing.
local SIDE = {["up-tier"] = true, solar = true, freight = true, cargo = true, wet = true, dock = true, clear = true, road = true, port = true}
function G.building(st)
  -- (in a new game what was put off until later has time: the labs have none)
  for _, id in ipairs(st.queue) do local u = st.units[id]; if not SIDE[u.kind] and (u.stage or 0) < E.LATER then return true end end
  for _, id in ipairs(st.active) do local u = st.units[id]; if not SIDE[u.kind] and (u.stage or 0) < E.LATER and game.tick - u.placed < 7200 then return true end end
  return false
end
function G.tick(st, open_line, power_up)
  local t = game.tick - st.t0
  if not st.cfg.upgrade or not st.lab_up or t % 600 >= st.cfg.plan_every then return end
  learn(st); sample(st)
  if G.building(st) then return end
  st.grow_t = st.grow_t or game.tick
  if game.tick - st.grow_t < st.cfg.grow_every then return end
  st.grow_t = game.tick
  local now, labs = score(st), st.areas.lab
  if st.full_at ~= known() then
    st.full_at = known()
    for _, a in pairs(st.areas) do if a.full then a.full = nil; a.step = a.step - 1 end end
  end
  if now >= 1 or not labs then st.rested = game.tick; return end
  local steps, spent = 0, {}
  for _ = 1, 12 do
    local a, lane = culprit(st, labs, spent)
    if not a and not lane then break end
    local n = #st.units
    local what
    if lane then widen(st, lane); what = "belts" else what = improve(st, a, open_line) end
    if what then
      E.log{event = "grow", area = a and a.key, busy = a and floor(a.busy * 100) / 100, step = what, lane = lane and lane.id, share = floor(now * 100) / 100, units = #st.units - n}
      steps = steps + 1
      if a then a.busy = 0.5 * a.busy end
      if steps >= st.cfg.grow_steps then break end
    elseif a then a.full = true end
    spent = {}
  end
  if steps > 0 then
    local m = #st.queue
    power_up(st)
    -- boilers go in before the machines that need them
    local q = {}
    for i = m + 1, #st.queue do q[#q + 1] = st.queue[i] end
    for i = 1, m do q[#q + 1] = st.queue[i] end
    st.queue = q
    return
  end
  st.rested = game.tick
  local miss = {}
  for n, q in pairs(labs.miss) do if q > 0.05 then miss[n] = floor(q * 100) / 100 end end
  E.log{event = "grow", step = "none", share = floor(now * 100) / 100, labs = floor(labs.busy * 100) / 100, miss = miss}
end
return G
