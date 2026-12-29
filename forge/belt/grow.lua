-- Path: forge/belt/grow.lua | Purpose: Raise output in place: find the link that holds science back and give it better parts.
--
-- Every few seconds each area is asked how many of its machines are working and what the idle ones wait for. When the labs go
-- hungry the search walks upstream from them: from the missing pack to the area that makes it, on to what that area misses, until
-- it reaches one that never rests. That area gets the next step of its ladder: a waiting supply line, speed modules and faster
-- inserters, better assemblers, or faster belts. Then the measurement starts afresh.
local E = require("engine")
local B = require("blocks")
local R = require("router")
local T = require("terrain")
local K = require("tech")
local Biolabs = require("biolabs")
local G = {}
local floor, min, max, huge = math.floor, math.min, math.max, math.huge
local abs = math.abs
local FAST = {["transport-belt"] = "fast-transport-belt", ["underground-belt"] = "fast-underground-belt", splitter = "fast-splitter"}
local BETTER = {["assembling-machine-2"] = "assembling-machine-3"}
local WORKER = {["stone-furnace"] = true, ["steel-furnace"] = true, ["assembling-machine-1"] = true, ["electric-mining-drill"] = true, ["electric-furnace"] = true, ["assembling-machine-2"] = true, ["assembling-machine-3"] = true,
  ["chemical-plant"] = true, ["oil-refinery"] = true, lab = true, pumpjack = true}
local SKIP = {shop = true, cell = true, smithy = true, plant = true, pilot = true, store = true, clear = true, road = true, ["mall-pole"] = true, ["up-tier"] = true, ["up-arms"] = true, mall = true, boot = true, retire = true, port = true, feeder = true, depot = true, steam = true, ["steam-mine"] = true}

-- Is there work in line that comes before upgrades? Swaps for a better kind and solar fields go on for ever, and a piece whose last part was lost
-- can stay open for a long time: none of those may keep the factory from growing.
local SIDE = {["up-tier"] = true, ["up-arms"] = true, ["up-prod"] = true, solar = true, freight = true, cargo = true, wet = true, dock = true, clear = true, road = true, port = true}
-- Everything that stands, by area. In a mixed row every recipe is an area of its own: helpers that rest would hide the machine
-- that never does. Belts and inserters are kept with the row. Areas keep their own records, because a swap changes a piece's name.
local function area(st, key, kind)
  local a = st.areas[key] or {key = key, kind = kind, work = {}, arms = {}, belts = {}, step = 0, busy = 0, miss = {}}
  st.areas[key] = a
  return a
end
local function learn(st)
  st.areas = st.areas or {}
  local late = st.learn_late or {}
  st.learn_late = late
  local function take(u)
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
  -- (What was put off for later may wait for ever, and nothing behind it was looked at: the row that makes rocket fuel stood behind three steam modules that never came,
  -- worked without a pause and never got a module, while every rocket waited for its last cans.)
  for k = #late, 1, -1 do
    local u = st.units[late[k]]
    if u.done then table.remove(late, k); take(u) end
  end
  for i = (st.learnt or 0) + 1, #st.units do
    local u = st.units[i]
    if u.done then if not (st.pack_learnt and st.pack_learnt[i]) then take(u) end
    elseif (u.stage or 0) >= E.LATER or SIDE[u.kind] then late[#late + 1] = i
    else break end
    st.learnt = i
  end
  -- Also register completed early science/intermediate rows ahead of st.learnt so PACK_PACE can speed-module them while building.
  local EARLY = {green = true, blue = true, red = true, engine = true, advanced = true}
  st.pack_learnt = st.pack_learnt or {}
  for i = (st.learnt or 0) + 1, #st.units do
    local u = st.units[i]
    -- (nor does the bus for rockets wait for every piece before it: three hundred thousand ticks after it was drawn no row of it was known, and none got a better machine)
    if u.done and (EARLY[u.kind] or u.kind:sub(1, 2) == "k-") and not st.pack_learnt[i] then
      st.pack_learnt[i] = true
      take(u)
    end
  end
end

-- What an idle machine waits for, as item or fluid names.
local LAB_IN, CRAFT_IN = defines.inventory.lab_input, defines.inventory.crafter_input
local function lacks(e, r, kind, miss, no_ing)
  if e.name == "lab" or e.name == "biolab" then
    local tech = E.force().current_research
    local inv = e.get_inventory(LAB_IN)
    if tech then for _, g in pairs(tech.research_unit_ingredients or {}) do if inv.get_item_count(g.name) == 0 then miss[g.name] = (miss[g.name] or 0) + 1 end end end
  elseif r.recipe then
    local inv = e.get_inventory(CRAFT_IN)
    for _, g in pairs(prototypes.recipe[r.recipe].ingredients) do
      local have = g.type == "fluid" and e.get_fluid_count(g.name) or inv and inv.get_item_count(g.name) or 0
      if have < g.amount then miss[g.name] = (miss[g.name] or 0) + 1 end
    end
  elseif e.type == "furnace" and e.status == no_ing then local k = "ore " .. kind:sub(1, -7); miss[k] = (miss[k] or 0) + 1 end
end
local function sync_list(l)
  for _, r in ipairs(l) do local e = r.ent; if e and (r.n ~= e.n or r.x ~= e.x) then r.n, r.x, r.y, r.e = e.n, e.x, e.y, nil end end
end
local function sample(st)
  local s, code, blend = E.surface(), defines.entity_status, st.cfg.grow_blend
  local working, low_power, no_ing = code.working, code.low_power, code.no_ingredients
  local hand = st.hand
  for _, a in pairs(st.areas) do
    local n, k, miss = 0, 0, {}
    -- in a new game the same place holds a better machine from time to time (sync arms/belts only when upgraded)
    if hand then sync_list(a.work) end
    -- (the ordinary labs rest on purpose then, and nothing upstream is to blame)
    local work = a.work
    if a.kind == "lab" and st.bio_on then work = {}; for _, m in ipairs(Biolabs.standing(st)) do work[#work + 1] = {n = m.name, x = m.position.x, y = m.position.y, e = m} end end
    for _, r in ipairs(work) do
      if not (r.e and r.e.valid) then r.e = s.find_entity(r.n, {r.x, r.y}) end
      local e = r.e
      if e then
        n = n + 1
        local status = e.status
        if status == working or status == low_power then k = k + 1
        else lacks(e, r, a.kind, miss, no_ing) end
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
-- Who can have made it: the lines whose belts end at these rows, or else the rows of the same bus. (The first bus has a row for red circuits as well. It rested half of the time, and none of it
-- ever reached the second one.)
local function makers(st, a, item)
  local all, lines, near = {}, {}, {}
  for _, D in ipairs(st.designs or {}) do for _, p in ipairs(D.rows or {}) do if p.key == a.kind and p.drawn then
    for _, l in pairs(p.row.inp or {}) do for _, L in ipairs(l.lines or {}) do lines[L.key .. "-smelt"] = true end end
  end end end
  for _, o in pairs(st.areas) do if o.makes == item and #o.work > 0 and o ~= a then
    all[#all + 1] = o
    if lines[o.kind] then near[#near + 1] = o end
  end end
  if near[1] then return near end
  -- (the letter before the name says which bus)
  local own = a.kind:match("^%a%-")
  for _, o in ipairs(all) do if own and o.kind:sub(1, 2) == own then near[#near + 1] = o end end
  return near[1] and near or all
end
-- From a hungry area upstream to the one that sets the pace. Returns an area, or a lane whose belt is the limit.
-- (`spent`: areas that count as raised to the end for this search)
local YIELDS, thrifty
-- (and a row that still has a step of its own in `raise`, half its slots for speed, is not full. One flag from before kept the chips of a whole game at their slowest for nine hundred thousand ticks)
local function culprit(st, a, seen, spent)
  if seen[a.key] then return end
  seen[a.key] = true
  local full = a.full and not (spent and YIELDS[a.key] and not a.mixed and thrifty(st)) or spent and spent[a.key]
  if a.busy >= st.cfg.grow_busy and not full then return a end
  local want = {}
  for name, q in pairs(a.miss) do if q > 0.05 then want[#want + 1] = {name, q} end end
  table.sort(want, function(p, q) if p[2] ~= q[2] then return p[2] > q[2] end return p[1] < q[1] end)
  for _, w in ipairs(want) do
    local from, own = {}, st.areas[a.kind .. "/" .. w[1]]
    -- a part made inside the row comes from there and nowhere else
    if own and own ~= a then from[1] = own else from = makers(st, a, w[1]) end
    table.sort(from, function(p, q) if p.busy ~= q.busy then return p.busy > q.busy end return p.key < q.key end)
    for _, o in ipairs(from) do
      local c, lane = culprit(st, o, seen, spent)
      if c or lane then return c, lane end
    end
    -- its makers rest although it is missed here: the belt between them is the limit
    if from[1] and from[1].busy < 0.75 then
      for _, D in ipairs(st.designs) do for _, l in ipairs(D.demand.lanes[w[1]] or {}) do if l.id and not l.fast and l.load * 1.7 > room(l) then return nil, l end end end
    end
  end
  if a.busy >= 0.6 and not full then return a end
end

-- What the labs should use of every pack, a second. With `climb` it rises with every technology learnt and every level of an endless one: what is
-- plenty for the first drills would take days for the last ones. The packs of the second bus start low and catch up.
local learnt_age, learnt_n
local function learnt()
  local age = storage.age or 0
  if learnt_age == age and learnt_n then return learnt_n end
  local n = 0
  for name, t in pairs(E.force().technologies) do
    local first = prototypes.technology[name].level
    n = n + (t.researched and 1 or 0) + max(0, t.level - first)
  end
  learnt_age, learnt_n = age, n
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
-- (Not before the engineer has landed on the last of the inner planets: until then rockets and kits wait for those units. Eighty-four of these modules were ordered for steel
-- furnaces, four hundred and twenty units, while the last rocket for Fulgora stood seventy-five thousand ticks for thirty-six.)
local function settled(st)
  if not st.cfg.planets or st.cfg.modules_wait == false then return true end
  if not st.trips then return false end
  for _, t in ipairs(st.trips) do if t.world ~= "aquilo" and t.step ~= "dead" and not (t.col and t.col.landed) then return false end end
  return true
end
-- From when on what holds chips, structures and the two scarce packs back is raised, link by link. (Once it was when the last inner planet had its engineer. From 1.2 million ticks to two structures lacked copper
-- for half of the time, as their machines took more than a yellow belt carries, while the furnaces behind it stood full, and three lines for steel had nothing to do at all.)
G.settled = settled
local function grown(st) return settled(st) or st.miles and st.miles.utility and st.cfg.raise_early ~= false or false end
local function known() local st = storage.F; return st and st.miles.utility and not K.locked("speed-module-2") and settled(st) and 2 or 1 end
local function speed_up(st, list, k, n) E.modules(st, "up-speed", list, MODULE[k or 1], nil, n and function() return n end) end
local function swap(st, kind, list, to)
  if #list == 0 then return end
  E.upgrade(st, kind, list, to)
  for _, r in ipairs(list) do if to[r.n] and not r.ent then r.n = to[r.n]; r.e = nil end end
end

-- Between ore and rocket every row of the second bus gets productivity modules, once the inner planets are settled. That bus lives on one belt of iron, and what each step saves multiplies: a sixth
-- in the circuits and a sixth in the chips. (With speed modules in their place the chip row worked half of the time and made no chip more.) Of the first kind, as the
-- second takes five chips and a quarter of the pace.
local YIELD = {"c-processing/processing-unit", "c-structure/low-density-structure", "c-utility/utility-science-pack", "c-advanced/advanced-circuit", "c-circuit/electronic-circuit",
  "c-circuit/copper-cable", "c-advanced/copper-cable"}
for i = 1, #YIELD do if not YIELD[i]:find("utility") then YIELD[#YIELD + 1] = YIELD[i]:gsub("^c", "k") end end   -- (the bus for rockets has the same rows)
-- Production science lives on two lines of steel that never rest: ten rails and a third of a furnace for every pack. Its rows stand still for four fifths of the time, so theirs are the better modules,
-- as soon as there are chips to spare. (With speed modules in their place 580 packs in a hundred thousand ticks became 300.)
local STEELY = {"purple/production-science-pack", "rail/rail", "furnace/electric-furnace", "rail/iron-stick"}
YIELDS = {}
for _, l in ipairs{YIELD, STEELY} do for _, key in ipairs(l) do YIELDS[key] = true end end
function thrifty(st) return st.trips and st.cfg.yield ~= false and settled(st) and not K.locked("productivity-module") end
-- The ladder of one area. Returns a word for the log, or nil when nothing is left to improve.
local function improve(st, a, open_line)
  -- Labs are almost always pack-limited rather than lab-count-limited; keep productivity modules in labs instead of overwriting with speed.
  if a.kind == "lab" and not K.locked("productivity-module") then return nil end
  a.step = a.step + 1
  local key, part = a.kind:match("^(.+)%-(%a+)$")
  if part == "mine" or part == "smelt" then
    local L = open_line(key)
    if L then a.step = a.step - 1; return "line " .. L end
    if a.step <= known() then speed_up(st, a.work, a.step); return "modules" end
    return nil
  end
  if a.work[1].recipe and a.work[1].n:find("^assembling") then
    local row, thrift = st.areas[a.kind], YIELDS[a.key] and thrifty(st)
    if a.step == 1 then
      if not row.armed then row.armed = true; if st.hand then sync_list(row.arms) end; swap(st, "up-inserters", row.arms, {inserter = "fast-inserter"}) end
      if not thrift then speed_up(st, a.work); return "modules" end
      a.step = 2
    end
    if a.step == 2 then swap(st, "up-assemblers", a.work, BETTER); if not thrift then speed_up(st, a.work) end return "assemblers" end
    if a.step == 3 and known() >= 2 and not thrift then speed_up(st, a.work, 2); return "modules" end
    return nil
  end
  if a.step <= known() then speed_up(st, a.work, a.step); return "modules" end
end
-- The two ends of a tunnel go together: a fast one and a slow one do not find each other. (Halves lay in different orders, and those came one after the other: the best line of copper was cut for a
-- hundred and fifty thousand ticks, and all circuits of the second bus with it.) What is left over comes last, so that no order ends in the middle of a pair.
local function couples(list)
  local plain, dives, alone, by, seen = {}, {}, {}, {}, {}
  local function ent(r) local e = r.ent and r.ent.e or r.e; return e and e.valid and e or nil end
  for _, r in ipairs(list) do local e = r.n == "underground-belt" and ent(r); if e then by[e.unit_number] = r end end
  for _, r in ipairs(list) do
    if r.n ~= "underground-belt" then plain[#plain + 1] = r
    elseif not seen[r] then
      local e = ent(r)
      local far = e and e.underground_belt_neighbour
      local o = far and by[far.unit_number]
      seen[r] = true
      if o and not seen[o] then seen[o] = true; dives[#dives + 1] = r; dives[#dives + 1] = o else alone[#alone + 1] = r end
    end
  end
  for _, r in ipairs(alone) do dives[#dives + 1] = r end
  return plain, dives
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
  for _, a in pairs(st.areas) do
    if st.hand and #a.belts > 0 then sync_list(a.belts) end
    for _, r in ipairs(a.belts) do if r.lane == l.id or kinds[a.kind] then list[#list + 1] = r end end
  end
  local plain, dives = couples(list)
  swap(st, "up-belts", plain, FAST); swap(st, "up-belts", dives, FAST)
  st.reds_on = st.trips and grown(st) or st.reds_on   -- (a bench of its own for them, workshop.lua)
end
-- What lies there for the next launch: in the chest of the bus, that is. (The count of everything has the two hundred cans in it that the arm beside the silo keeps for itself. It never fell below three
-- hundred while the other chest stood empty for a million ticks.)
local function lying(st, item)
  local c = st.tap_chest and st.tap_chest[item]
  return c and c.valid and c.get_item_count(item) or st.stock_seen and st.stock_seen[item] or 0
end
-- Proactive productivity modules once bots fly: labs first (+8%/+12% free science on every pack), then rocket-part workshop benches,
-- then high-value bus rows. One batch at a time, yielding whenever a rocket load is waiting or red circuits are tight.
G.couples = couples
local PROD_MOD = {"productivity-module", "productivity-module-2"}
local PROD_SHOP = {["processing-unit"] = true, ["low-density-structure"] = true, ["rocket-fuel"] = true}
local PROD_AREAS = {
  "lab",
  "c-processing/processing-unit", "c-structure/low-density-structure", "c-rocketfuel/rocket-fuel",
  "purple/production-science-pack", "c-utility/utility-science-pack", "blue/chemical-science-pack",
  "c-advanced/advanced-circuit", "advanced/advanced-circuit",
}
local function prods(st)
  if not st.hand or not st.crew_up or K.locked("productivity-module") then return end
  if st.wanting and game.tick - st.wanting < 1200 then return end
  local red = st.stock_seen and st.stock_seen["advanced-circuit"] or 0
  if red < 60 then return end
  for _, l in ipairs{st.queue, st.active} do
    for _, id in ipairs(l) do if st.units[id].kind == "up-prod" then return end end
  end
  local tier = not K.locked("productivity-module-2") and settled(st) and (st.stock_seen and st.stock_seen["processing-unit"] or 0) >= 40 and 2 or 1
  local item, s = PROD_MOD[tier], E.surface()
  local function need_mod(m)
    if not (m and m.valid) then return false end
    local inv = m.get_module_inventory()
    if not inv or #inv == 0 or inv.get_item_count(item) >= #inv then return false end
    if inv.get_item_count(PROD_MOD[2]) >= #inv then return false end
    if s.find_entities_filtered{name = "item-request-proxy", position = m.position, radius = 0.5, limit = 1}[1] then return false end
    return inv.can_insert{name = item, count = 1} or (tier > 1 and inv.get_item_count(PROD_MOD[1]) > 0)
  end
  local list, slots, tag = {}, 0, nil
  local function push(n, x, y, m)
    local k = prototypes.entity[n] and prototypes.entity[n].module_inventory_size or 0
    if k > 0 and slots < 16 and need_mod(m) then
      list[#list + 1] = {n = n, x = x, y = y, e = m}
      slots = slots + k
    end
  end
  -- 1. Labs first (highest multiplier in the game: stretches every science pack color).
  -- Scan st.units directly so labs get moduled immediately at crew_up instead of waiting for learn() to pass every earlier undone unit.
  for _, u in ipairs(st.units) do
    if u.done and u.kind == "lab" and not u.remove then
      for _, e in pairs(u.ents) do
        if e.n == "lab" then
          local m = (e.e and e.e.valid) and e.e or s.find_entity("lab", {e.x, e.y})
          push("lab", e.x, e.y, m)
        end
      end
    end
  end
  if #list > 0 then tag = "lab" end
  local space_busy = (st.orbit and st.orbit.step ~= "run")
    or (st.ship and st.ship.step ~= "ready" and not (st.hand and st.hand.away))
    or (st.wanting and game.tick - st.wanting < 1200)
  -- 2. Workshop rocket-part benches (PU, LDS, rocket-fuel) — only once red circuits have headroom and no platform/ship is waiting
  if #list == 0 and not space_busy and red >= 100 then
    for _, u in ipairs(st.units) do
      if u.done and u.kind == "shop" and not u.remove then
        for _, e in pairs(u.ents) do
          if e.recipe and PROD_SHOP[e.recipe] then
            local m = (e.e and e.e.valid) and e.e or s.find_entity(e.n, {e.x, e.y})
            push(e.n, e.x, e.y, m)
          end
        end
      end
    end
    if #list > 0 then tag = "shop" end
  end
  -- 3. High-value bus rows — once the rocket silo stands and no platform/ship is building
  if #list == 0 and not space_busy and st.silo and st.silo.valid and red >= 120 and st.areas then
    for i = 2, #PROD_AREAS do
      local key = PROD_AREAS[i]
      local a = st.areas[key]
      if a and a.step == 0 and #a.work > 0 and not (YIELDS[key] and thrifty(st)) then
        for _, r in ipairs(a.work) do
          local m = (r.e and r.e.valid) and r.e or s.find_entity(r.n, {r.x, r.y})
          push(r.n, r.x, r.y, m)
        end
        if #list > 0 then tag = key; break end
      end
    end
  end
  -- 4. All rows between ore and rocket, whatever is in them. (Not the silos: what the ships load comes in bursts, and with three of these a rocket takes seven thousand ticks and not four.)
  local upto
  if #list == 0 and not space_busy and red >= 120 and thrifty(st) then
    local rich = not K.locked(PROD_MOD[2]) and lying(st, "processing-unit") >= 600
    local best
    local function few(m)
      local inv = m and m.valid and m.get_module_inventory()
      if not inv or #inv == 0 or (best and 0 or inv.get_item_count(PROD_MOD[1])) + inv.get_item_count(PROD_MOD[2]) >= #inv then return false end
      return not s.find_entities_filtered{name = "item-request-proxy", position = m.position, radius = 0.5, limit = 1}[1]
    end
    -- (the best machine first: it has four slots and not two, and is as quick with four of these as the lesser one with two for speed. One row at a time.)
    local swaps = K.locked("automation-3")
    for _, l in ipairs{st.queue, st.active} do for _, id in ipairs(l) do swaps = swaps or st.units[id].kind == "up-assemblers" end end
    local all = {}
    for _, key in ipairs(STEELY) do all[#all + 1] = {key, rich} end
    for _, key in ipairs(YIELD) do all[#all + 1] = {key, false} end
    for _, q in ipairs(all) do
      local key = q[1]
      best, item = q[2], PROD_MOD[q[2] and 2 or 1]
      local a, n0 = st.areas and st.areas[key], #st.units
      if a and a.work[1] and a.work[1].n == "assembling-machine-2" and a.step < 2 and not swaps then
        E.log{event = "grow", area = key, step = improve(st, a), units = #st.units - n0}
        return
      end
      for _, r in ipairs(a and not a.mixed and a.work or {}) do
        local m = (r.e and r.e.valid) and r.e or s.find_entity(r.n, {r.x, r.y})
        if m and m.name == "assembling-machine-3" and slots < 16 and few(m) then list[#list + 1] = {n = m.name, x = r.x, y = r.y, e = m}; slots = slots + #m.get_module_inventory() end
      end
      if #list > 0 then tag = key; break end
    end
    upto = function(e) local inv = e.e.get_module_inventory(); return best and #inv or #inv - inv.get_item_count(PROD_MOD[2]) end
  end
  if #list > 0 then
    E.modules(st, "up-prod", list, item, tag, upto)
    E.log{event = "grow", area = tag, step = item, units = #list}
  end
end
-- Utility packs set the pace of the way to Aquilo, and structures that of utility packs. The search above starts from what most labs miss: that was always another pack, and while
-- anything is being built it does not start at all. Two and a half million ticks long every structure machine worked without a pause and one utility machine in four stood
-- without structures, with the labs at a tenth of what they can do. These two areas are looked at by themselves, a step at a time.
-- So is rocket fuel, from the day the silo stands: its row makes two cans for every three of the other parts of a rocket. With none in the chests and four hundred units lying ready
-- the hauler waited seventy thousand ticks for a hundred cans, and the engineer on Vulcanus two hundred thousand for his ride.
local PACK_PACE = {"green/logistic-science-pack", "blue/chemical-science-pack", "red/automation-science-pack", "engine/engine-unit", "advanced/advanced-circuit"}
-- And blue chips, fifty to a rocket: eight plain machines gave a thousand in a hundred thousand ticks from the first launch to the fourth planet, never resting, and home had not one to spare.
local PACE = {"c-rocketfuel/rocket-fuel", "c-processing/processing-unit", "c-structure/low-density-structure", "k-rocketfuel/rocket-fuel", "k-processing/processing-unit", "k-structure/low-density-structure", "c-utility/utility-science-pack"}
-- (`fuel_fast`: everything the first rockets wait for. Fuel most of all: two refineries and five plants make fourteen cans a minute on the second bus where its silo takes thirty, and the bench
-- five. Structures and chips lay by the hundred for four hundred thousand ticks while the engineer on Vulcanus waited for one load of a hundred cans.)
local SHOP_FAST = {["electric-engine-unit"] = 1, ["processing-unit"] = 1, ["rocket-fuel"] = 2, ["solid-fuel-from-light-oil"] = 2, ["low-density-structure"] = 2, ["advanced-oil-processing"] = 2}
local FUEL_FAST = {["solid-fuel-from-petroleum-gas"] = true, ["solid-fuel-from-light-oil"] = true, ["solid-fuel-from-heavy-oil"] = true, ["advanced-oil-processing"] = true}
-- Orders written since unit `n0` go to the front of the line. (At its end, modules for four machines waited two hundred thousand ticks behind a thousand furnaces.)
local function forward(st, n0)
  local q, rest = {}, {}
  for _, id in ipairs(st.queue) do if id > n0 then st.units[id].first = true; q[#q + 1] = id else rest[#rest + 1] = id end end
  if #q == 0 then return end
  for _, id in ipairs(rest) do q[#q + 1] = id end
  st.queue = q; E.reorder(st)
end
local function fuel_mods(st)
  if not st.cfg.fuel_fast or not (st.hand and st.crew_up) or K.locked("speed-module") then return end
  local tier = not K.locked("speed-module-2") and settled(st) and 2 or 1
  local item, list = MODULE[tier], {}
  st.fuel_mod = st.fuel_mod or {}
  for _, u in ipairs(st.units) do if u.done and not u.remove and u.kind:find("%-fuel$") then for _, e in pairs(u.ents) do
    local m = e.recipe and FUEL_FAST[e.recipe] and e.e
    if m and m.valid and (st.fuel_mod[m.unit_number] or 0) < tier then
      st.fuel_mod[m.unit_number] = tier
      list[#list + 1] = {n = e.n, x = e.x, y = e.y, e = m}
    end
  end end end
  if #list > 0 then
    local n0 = #st.units
    E.modules(st, "up-speed", list, item, "c-fuel")
    forward(st, n0)
    E.log{event = "grow", area = "fuel", step = item, units = #list}
  end
end
local function shop_engine_mods(st)
  if not (st.hand and st.crew_up) or K.locked("speed-module") then return end
  local level = st.cfg.fuel_fast and 2 or 1
  st.shop_speed_ids = st.shop_speed_ids or {}
  local s, list = E.surface(), {}
  for _, u in ipairs(st.units) do
    if u.done and u.kind == "shop" and not u.remove then
      for _, e in pairs(u.ents) do
        if (SHOP_FAST[e.recipe or ""] or 9) <= level then
          local m = (e.e and e.e.valid) and e.e or s.find_entity(e.n, {e.x, e.y})
          local key = m and m.valid and (m.unit_number or (e.x .. "," .. e.y))
          if key and not st.shop_speed_ids[key] and m.get_module_inventory then
            local inv = m.get_module_inventory()
            if inv and #inv > 0 and inv.get_item_count("speed-module") < #inv then
              st.shop_speed_ids[key] = true
              list[#list + 1] = {n = e.n, x = e.x, y = e.y, e = m}
            end
          end
        end
      end
    end
  end
  if #list > 0 then
    local n0 = #st.units
    E.modules(st, "up-speed", list, "speed-module")
    if level > 1 then forward(st, n0) end
    E.log{event = "grow", area = "shop-speed", step = "speed-module", units = #list}
  end
end
local function silo_mods(st)
  if not st.hand or not st.crew_up or not (st.silo and st.silo.valid) or K.locked("speed-module") or st.cfg.silo_prod then return end
  -- (not after the last colony has its engineer, like all the others: four of them, for every load that goes there)
  local tier = not K.locked("speed-module-2") and (st.stock_seen and st.stock_seen["processing-unit"] or 0) >= 40 and 2 or 1
  -- (and again for every silo that comes later: the second one stood after the modules had been handed out, had none in any game, and took nine thousand ticks for a rocket and not four)
  local n = #(st.silos or {st.silo})
  if (st.silo_mod_tier or 0) >= tier and (st.silo_mod_n or 1) >= n then return end
  local item, s, list = MODULE[tier], E.surface(), {}
  for _, silo in ipairs(st.silos or {st.silo}) do
    if silo and silo.valid and silo.get_module_inventory then
      local inv = silo.get_module_inventory()
      if inv and #inv > 0 and inv.get_item_count(item) < #inv and not s.find_entities_filtered{name = "item-request-proxy", position = silo.position, radius = 1, limit = 1}[1] then
        list[#list + 1] = {n = silo.name, x = silo.position.x, y = silo.position.y, e = silo}
      end
    end
  end
  st.silo_mod_tier, st.silo_mod_n = tier, n
  if #list > 0 then
    E.modules(st, "up-speed", list, item)
    E.log{event = "grow", area = "silo", step = item, units = #list}
  end
end
-- What rockets are made of, whenever home has little left of it: from its row upstream to whatever holds it back. (The labs were the only ones that asked. The row for blue chips made 1,230 in a hundred
-- thousand ticks for three million ticks, twenty-four rockets, and got better machines, modules and red belts for nothing: it lacked red circuits, those lacked green ones, and those iron, of which the
-- second bus had one line that never rested. Its drills and the pumps for its plastic had never been given a module.)
-- The second kind of speed modules is left out: five chips each.
local PARTS = {["processing-unit"] = "c-processing/processing-unit", ["low-density-structure"] = "c-structure/low-density-structure", ["rocket-fuel"] = "c-rocketfuel/rocket-fuel"}
-- What the rows of the first bus make and nobody there takes lies in the chests by the hundred. A chest that asks robots for it, and an arm on the lane that brings the same to the second bus. (Chips stood
-- still for a third of the time for want of red circuits, and structures half of it for want of plastic, with four hundred and nine hundred of them in the chests and half of the machines for them at rest.)
-- An arm and a chest beside one of these belts, and a pole for the arm: `give`, from the chest onto the belt, else from the belt into the chest.
-- (The ground of the two is taken while a place for the pole is looked for: the search began on the tile of the arm, found it free every time, and no feeder was ever built.)
-- An arm drops on the far lane of a belt, and on some the other lane is spoken for: `lane_of` tells on which one this item rides (nil: on both, or none is there). (Utility packs came back on the lane that brings Gleba's to the
-- labs. It filled up, those rotted on their belt before it, and with a thousand on the pad the labs had nothing to study for half a million ticks.)
local function lane_of(belts, item)
  local n = {0, 0}
  for _, e in ipairs(belts) do local x = e.e
    if x and x.valid and x.type == "transport-belt" and x.get_transport_line then for i = 1, 2 do n[i] = n[i] + (x.get_transport_line(i).get_item_count(item) or 0) end end
  end
  return n[1] > 0 and n[2] == 0 and 1 or n[2] > 0 and n[1] == 0 and 2 or nil
end
local function beside(st, belts, give, chest)
  local lane = give and lane_of(belts, chest.ask and next(chest.ask))
  local s = E.surface()
  if not T.ready() then T.survey(s) end
  for _, e in ipairs(belts) do
    local belt = e.e
    if belt and belt.valid and belt.type == "transport-belt" then for q = 1, 4 do if (R.DIR[q] - belt.direction) % 8 ~= 0 and (not lane or lane == ((R.DIR[q] - belt.direction) % 16 == 4 and 1 or 2)) then
      local x, y = e.x + R.DX[q], e.y + R.DY[q]
      local ents = {{n = chest.arm or "fast-inserter", x = x, y = y, d = give and R.DIR[q] or (R.DIR[q] + 8) % 16}, {n = chest.n, x = x + R.DX[q], y = y + R.DY[q], ask = chest.ask, bar = chest.bar}}
      local free = E.free(st, ents)
      for _, z in ipairs(ents) do free = free and E.buildable(floor(z.x), floor(z.y), 1, 1) and s.count_entities_filtered{force = "player", position = {z.x, z.y}, radius = 0.4, limit = 1} == 0 end
      if free then
        local a, b = floor(x) * 4096 + floor(y), floor(ents[2].x) * 4096 + floor(ents[2].y)
        st.occ[a], st.occ[b] = "feeder", "feeder"
        local pole = E.spot(st, x, y, "medium-electric-pole", 3)
        st.occ[a], st.occ[b] = nil, nil
        if pole then ents[3] = pole; return ents, e end
      end
    end end end
  end
end
local function lane_belts(st, id)
  local out = {}
  for _, u in ipairs(st.units) do if u.lane == id and u.done and not u.swap then for _, e in pairs(u.ents) do out[#out + 1] = e end end end
  return out
end
local STORE
local MOST = 3
local function feeder(st, a, item)
  st.fed = st.fed or {}
  for _, D in ipairs(st.designs or {}) do for _, p in ipairs(D.rows or {}) do if p.key == a.kind and p.drawn then for _, l in pairs(p.row.inp or {}) do
    -- (one strong arm brings a sixth of the green circuits that eight good machines for blue chips take: up to three of them, a while apart)
    local n0 = st.fed[l.id] == true and 1 or st.fed[l.id] or 0
    if l.id and l.id:sub(1, #item + 1) == item .. "@" and n0 < MOST and game.tick - (st.fed_t and st.fed_t[l.id] or -1e9) >= 20000 then
      st.fed_t = st.fed_t or {}
      st.fed[l.id], st.fed_t[l.id] = n0 + 1, game.tick
      local ents = beside(st, lane_belts(st, l.id), true, {n = "requester-chest", ask = {[item] = 800}, arm = not K.locked("bulk-inserter") and "bulk-inserter" or nil})
      if ents then
        E.cover(st, ents[2].x, ents[2].y, 23)
        local n = #st.units
        E.emit(st, "feeder", ents)
        forward(st, n)
      end
      E.log{event = "grow", area = a.key, step = "feeder", part = item, lane = l.id, why = not ents and "no room" or nil, units = ents and 1 or nil}
      if ents then return true end
    end
  end end end end
end
-- A feeder and the tap it lives on get the strong arms, and the chest asks for more. (One quick arm brings two in a second, a tenth of the green circuits that the row for blue chips takes: the row stood
-- still for a third of the time, twelve hundred of them lay full in the chest at the first bus, and three quarters of the machines there rested.)
-- The arms at the taps from the first rocket on: all that the mall makes comes through them. (Two in a second are thirty-eight hundred plates of copper in a hundred thousand ticks. The heat pipes for
-- Aquilo take fifteen thousand: fifty of them were made in every twenty thousand ticks, and three flights waited for the rest.)
-- (The one for green circuits is of the slowest kind, and the mall ate all it brought: the chest never held the hundred and fifty that a feeder takes, and blue chips lacked them for a million ticks.)
local function strong(st, power_up)
  if K.locked("bulk-inserter") or not (st.crew_up and st.miles and st.miles.space) or game.tick - (st.strong_t or -1e9) < 7200 then return end
  st.strong_t = game.tick
  -- (Not at the tap for iron: with a strong arm there the mall took all that the first line still gave, its ore half gone, and green science had not one plate from 1.6 million ticks on. A quick one it is.)
  local mild = {}
  local list = {}
  for _, u in ipairs(st.units) do if u.kind == "feeder" and u.done and not u.swap then
    local box = u.ents[2]
    local item = box and box.n == "requester-chest" and next(box.ask or {})
    if item and not STORE[item] then
      if u.ents[1].n == "fast-inserter" then
        list[#list + 1] = u.ents[1]
        if box.e and box.e.valid then box.ask = {[item] = 800}; E.ask(box.e, box.ask) end
      end
    end
  end end
  for _, u in ipairs(st.units) do if u.done and not u.swap then for _, t in pairs(u.ents) do if t.tap == "iron-plate" then
    for _, a in pairs(u.ents) do if (a.n == "bulk-inserter" or a.n == "inserter") and math.abs(a.x - t.x) + math.abs(a.y - t.y) < 1.5 then mild[#mild + 1] = a end end
  elseif t.tap and not STORE[t.tap] then
    for _, a in pairs(u.ents) do if (a.n == "fast-inserter" or a.n == "inserter") and math.abs(a.x - t.x) + math.abs(a.y - t.y) < 1.5 then list[#list + 1] = a end end
  end end end end
  -- (Quick arms from lab to lab, and where the belts of packs end. Utility packs, white ones and all from other planets go down the row from hand to hand, five and more kinds, through arms that turn
  -- once in seventy ticks: with ten biolabs a third of the labs had no utility pack while nineteen hundred of them lay in the chest beside their belt.)
  if st.cfg.lab_arms ~= false then for _, u in ipairs(st.units) do if u.done and not u.swap and not u.remove and (u.kind == "lab-chain" or u.kind:find("^bio") or u.kind == "outer" or u.kind:find("%-belt$")) then
    for _, a in pairs(u.ents) do if a.n == "inserter" then mild[#mild + 1] = a end end
  end end end
  if #mild > 0 then swap(st, "up-arms", mild, {["bulk-inserter"] = "fast-inserter", inserter = "fast-inserter"}) end
  if #list == 0 then return end
  local n = #st.units
  swap(st, "up-arms", list, {["fast-inserter"] = "bulk-inserter", inserter = "bulk-inserter"})   -- (a kind of its own: tiers.lua counts every "up-tier" by its tag)
  forward(st, n); power_up(st)
  E.log{event = "grow", area = "feeder", step = "strong arms", units = #list}
  return true
end
G.strong = strong
-- The last four studies before the Edge take 5,500 packs of utility science and 3,500 of production science. Between the discovery of Aquilo and the first pack from there no study needs either one: the row
-- for production packs stood still behind a full belt for a million ticks, long enough for five thousand of them, and then made two hundred in a hundred thousand while the labs waited for each.
-- So they are laid by: an arm takes them off the belt into a chest, and another puts them back on from a chest that asks for them. It takes from a belt that stands full only (`gate`), and gives where the
-- lane begins. (It took each one that came by, and gave behind the fork to the second row of labs: half of them had no production pack from three million ticks to three and a half.)
local FULL = 4
local function gate(st)
  for _, q in ipairs(st.store_arms or {}) do
    local arm, belt = q.arm.e, q.belt.e
    -- (utility packs are blue chips and structures: only while there are enough of both for what flies)
    local least = q.item == "utility-science-pack" and lying(st, "processing-unit") < 300 and 1000 or FULL
    if arm and arm.valid and belt and belt.valid and (q.on ~= belt.unit_number or q.least ~= least) then
      local green, c = defines.wire_connector_id.circuit_green, belt.get_or_create_control_behavior()
      c.read_contents, c.read_contents_mode = true, defines.control_behavior.transport_belt.content_read_mode.hold
      belt.get_wire_connector(green, true).connect_to(arm.get_wire_connector(green, true))
      local a = arm.get_or_create_control_behavior()
      a.circuit_enable_disable = true
      a.circuit_condition = {first_signal = {type = "item", name = q.item}, comparator = ">=", constant = least}
      if q.on ~= belt.unit_number then E.log{event = "grow", step = "store gate", part = q.item} end
      q.on, q.least = belt.unit_number, least
    end
  end
end
G.gate = gate
STORE = {["utility-science-pack"] = 28, ["production-science-pack"] = 18}
-- With three silos it is parts that rockets wait for, not silos: chips and structures go as fast as they are made. Two of the four slots for productivity then, a ninth less of everything in each rocket,
-- and each silo still takes no more than seven thousand ticks for one.
-- The two slots for speed in the chip machines take the better kind once all inner planets are settled: sixteen modules for a seventh more of what everything waits for.
local function chips_brisk(st)
  local a = st.areas["c-processing/processing-unit"]
  -- (not while a landing kit goes up: it wants some of the same modules, and the first rocket stood for them)
  for _, t in ipairs(st.trips or {}) do if t.step == "kit" then return end end
  if st.chips_brisk or st.cfg.chips_brisk == false or not a or not a.mixed or #a.work == 0 or a.busy < 0.95 or K.locked("speed-module-2") or not settled(st) then return end
  st.chips_brisk = true
  E.modules(st, "brisk", a.work, "speed-module-2", nil, function() return 2 end)
  E.log{event = "grow", area = a.key, step = "better half for speed", units = #a.work}
end
-- The circuits of the block for rockets and the cable for them, better machines for both at once. (Side by side each waits for the other and neither ever passes for busy: four fifths of the time at work, copper
-- furnaces full behind them, and the chip machines without circuits for half of it. One row at a time, a step every two minutes, they had plain machines a million ticks after they were built.)
local function twins(st, power_up)
  local a, b = st.areas["k-circuit/electronic-circuit"], st.areas["k-circuit/copper-cable"]
  if st.twins_up or st.cfg.twins == false or not a or not b or #a.work == 0 or #b.work == 0 or K.locked("automation-3") or not settled(st) or min(a.busy, b.busy) < 0.6 then return end
  st.twins_up = true
  local n, count = #st.units, 0
  for _, o in ipairs{b, a} do
    count = count + #o.work
    if o.step < 2 then o.step = 2; swap(st, "up-assemblers", o.work, BETTER) end
    o.busy = 0.5 * o.busy
  end
  E.lead(st, n)
  E.log{event = "grow", area = a.key, step = "assemblers", part = "with its cable", units = count}
  power_up(st)
end
-- Up to two beacons beside every silo, two of the better modules in each: a rocket takes 5,700 ticks in one of them and three thousand with these. (Fifty-seven rockets for the landing on Aquilo took 157,000
-- ticks from three silos, beside 1,300 structures and 1,600 cans of fuel. A fourth one takes two hundred chips, and those lay in the chests of the other three.)
-- A beacon reaches three tiles past its own edge, a silo is nine wide: their middles are six to eight apart.
local BEACONS = 2
local function silo_beacons(st)
  -- (After the last study before Aquilo: the biolabs need the same beacons and modules, and theirs came 290,000 ticks later for these.)
  if st.cfg.silo_beacons == false or K.locked("rocket-turret") or K.locked("beacon") or K.locked("speed-module-2") or not st.robots_up or not settled(st) then return end
  local rows = st.silo_beacons
  if not rows then rows = {n = 0}; st.silo_beacons = rows end
  for _, b in ipairs(rows) do
    if not b.fed and b.e and b.e.valid then b.fed = true; E.modules(st, "silo-mods", {{n = "beacon", x = b.x, y = b.y, e = b.e}}, "speed-module-2") end
  end
  local silos = st.silos or {st.silo}
  if rows.n >= #silos or (st.stock_seen and st.stock_seen["processing-unit"] or 0) < 100 then return end
  local silo = silos[rows.n + 1]
  rows.n = rows.n + 1
  if not (silo and silo.valid) then return end
  if not T.ready() then T.survey(E.surface()) end
  local mx, my, spots, got = silo.position.x, silo.position.y, {}, 0
  for dx = -8, 8 do for dy = -8, 8 do if max(abs(dx), abs(dy)) >= 6 then spots[#spots + 1] = {dx, dy} end end end
  table.sort(spots, function(p, q) local a, b = abs(p[1]) + abs(p[2]), abs(q[1]) + abs(q[2]); if a ~= b then return a < b end if p[1] ~= q[1] then return p[1] < q[1] end return p[2] < q[2] end)
  local function open(e, r) return T.clear(floor(e.x - r), floor(e.y - r), 2 * r + 1, 2 * r + 1) and E.free(st, {e}) end
  for _, q in ipairs(spots) do
    if got == BEACONS then break end
    local b = {n = "beacon", x = floor(mx) + q[1] + 0.5, y = floor(my) + q[2] + 0.5}
    if open(b, 1) then
      local pole
      for i = -1, 1 do for _, c in ipairs{{2, i}, {-2, i}, {i, 2}, {i, -2}} do
        local p = {n = "medium-electric-pole", x = b.x + c[1], y = b.y + c[2]}
        if not pole and open(p, 0) then pole = p end
      end end
      if pole then
        got = got + 1
        E.MW.beacon = 0.48
        -- (its ground is taken before a roboport looks for some: one was drawn right under the first of these, and never stood)
        E.emit(st, "silo-beacon", {b, pole})
        E.cover(st, b.x, b.y, 20)
        rows[#rows + 1] = b
      end
    end
  end
  E.log{event = "grow", area = "silo", step = "beacon", nth = rows.n, units = got}
end
local function silo_yield(st)
  -- (With five of them all four slots: a rocket takes twelve thousand ticks in each, that is still forty in a hundred thousand, and a quarter less of everything.)
  -- (Not while all three parts lie there by the thousand: then time is what a rocket costs. With 1,600 chips, 3,000 structures and 2,900 cans of fuel at home the ship to Aquilo lay there for a hundred thousand ticks
  -- a round for its magazines, and all five silos were building.)
  local seen = st.stock_seen or {}
  if (seen["processing-unit"] or 0) >= 1000 and (seen["low-density-structure"] or 0) >= 1000 and (seen["rocket-fuel"] or 0) >= 1000 then return end
  if st.silo_yield == true and #(st.silos or {}) >= 5 and st.cfg.silo_yield ~= false then
    local all = {}
    for _, silo in ipairs(st.silos) do if silo.valid then all[#all + 1] = {n = silo.name, x = silo.position.x, y = silo.position.y, e = silo} end end
    if #all < 5 then return end
    st.silo_yield = #all
    E.modules(st, "yield", all, "productivity-module-2")
    E.log{event = "grow", area = "silo", step = "productivity-module-2", units = #all, slots = "all"}
    return
  end
  if st.silo_yield or st.cfg.silo_yield == false or st.cfg.silo_prod or #(st.silos or {}) < 3 or K.locked("productivity-module-2") or not settled(st) or (st.silo_mod_tier or 0) < 2 then return end
  local list = {}
  for _, silo in ipairs(st.silos) do if silo.valid and silo.get_module_inventory then list[#list + 1] = {n = silo.name, x = silo.position.x, y = silo.position.y, e = silo} end end
  if #list < 3 then return end
  st.silo_yield = true
  E.modules(st, "yield", list, "productivity-module-2", nil, function() return 2 end)
  E.log{event = "grow", area = "silo", step = "productivity-module-2", units = #list}
end
local function store(st)
  if st.cfg.pack_store == false or K.locked("requester-chest") or not (st.trips and settled(st)) then return end
  st.stored = st.stored or {}
  for item, slots in pairs(STORE) do if not st.stored[item] then
    local belts, from
    for _, D in ipairs(st.designs or {}) do
      for _, x in pairs(D.exports or {}) do if x.item == item then
        belts = {}; for _, e in ipairs(x.run or {}) do belts[#belts + 1] = e end
        for _, p in ipairs(D.rows or {}) do if p.spec and p.spec.product == item and p.F and p.cells then from = {p.F:at(B.row_len(p.cells) - 1, 7)} end end
      end end
      for _, p in ipairs(D.rows or {}) do local l = p.spec and p.spec.product == item and p.drawn and p.row and p.row.out; if l and l.id and not belts then belts, from = lane_belts(st, l.id), {p.F:at(0, 7)} end end
    end
    if belts and #belts > 0 then
      st.stored[item] = true
      if from then
        local x, y = from[1], from[2]
        table.sort(belts, function(a, b) return math.abs(a.x - x) + math.abs(a.y - y) < math.abs(b.x - x) + math.abs(b.y - y) end)
      end
      local give, take, at = beside(st, belts, true, {n = "requester-chest", ask = {[item] = 200}}), nil, nil
      if give then
        -- (each is claimed before the next is looked for)
        for _, e in ipairs(give) do st.occ[floor(e.x) * 4096 + floor(e.y)] = "feeder" end
        take, at = beside(st, belts, false, {n = "passive-provider-chest", bar = slots})
        for _, e in ipairs(give) do st.occ[floor(e.x) * 4096 + floor(e.y)] = nil end
      end
      if take then
        st.store_arms = st.store_arms or {}
        table.insert(st.store_arms, {arm = take[1], belt = at, item = item})
        local n = #st.units
        for _, ents in ipairs{give, take} do E.cover(st, ents[2].x, ents[2].y, 23); E.emit(st, "feeder", ents) end
        forward(st, n)
      end
      E.log{event = "grow", step = "store", part = item, why = not take and "no room" or nil, at = take and {take[2].x, take[2].y, give[2].x, give[2].y} or nil, belts = #belts}
      return true
    end
  end end
end
G.store = store
local function refineries(st, power_up)
  for _, D in ipairs(st.designs or {}) do local f = D.fuel
    if f and f.drawn and f.F and f.o and not f.more then
      f.more = true
      local list = B.more_fuel(f.F)
      -- (the block holds this ground for itself: what counts is that nothing stands there)
      local own, s = st.occ[floor(list[1].x) * 4096 + floor(list[1].y)], E.surface()
      local free = E.free(st, list, own)
      for _, e in ipairs(list) do
        local w, h = E.size(e.n, e.d)
        free = free and s.count_entities_filtered{force = "player", area = {{e.x - w / 2 + 0.1, e.y - h / 2 + 0.1}, {e.x + w / 2 - 0.1, e.y + h / 2 - 0.1}}, limit = 1} == 0
      end
      E.log{event = "grow", area = f.key, step = "refineries", part = "rocket-fuel", why = not free and "no room" or nil, units = 2}
      if free then
        local n = #st.units
        for _, e in ipairs(list) do if e.n == "oil-refinery" then f.o.machines[#f.o.machines + 1] = e end end   -- (their crude is seen to with that of the first two, `more_oil`)
        E.emit(st, f.key, list)
        forward(st, n); power_up(st)
        return true
      end
    end
  end
end
-- One step for whatever holds area `root` back, nearest to the ground first. True when something was ordered.
-- (Better modules for speed, five chips each, only out of a full chest.)
local function raise(st, root, part, spent, open_line, power_up)
  local most = lying(st, "processing-unit") >= 1000 and known() or 1
  for _ = 1, 8 do
    local a, lane = culprit(st, root, {}, spent)
    if not a and not lane then return end
    local n, what = #st.units, nil
    -- (a row that never rests with productivity modules in all four slots gets speed into two of them. Structures stood at 1,270 in a hundred thousand ticks like that, with 1,900 before, and none lay
    -- there for the ship to Aquilo)
    if a and YIELDS[a.key] and thrifty(st) and a.work[1].n == "assembling-machine-3" and a.busy >= 0.9 and not a.mixed then
      a.mixed, what = true, "half for speed"
      speed_up(st, a.work, 1, 2)
    elseif lane then widen(st, lane); what = "belts"
    elseif a.step < (a.work[1].recipe and a.work[1].n:find("^assembling") and (K.locked("automation-3") and 1 or 2) or most) and not (K.locked("automation-3") and YIELDS[a.key]) then what = improve(st, a, open_line) end
    if what then
      forward(st, n)
      E.log{event = "grow", area = a and a.key, busy = a and floor(a.busy * 100) / 100, step = what, lane = lane and lane.id, part = part, units = #st.units - n}
      if a then a.busy = 0.5 * a.busy end
      power_up(st)
      return true
    end
    spent[a.key] = true
  end
end
-- The two packs the way to Aquilo and everything after it takes by the thousand. The labs hold the scarcest pack against the row, and that is Gleba's: nobody saw that utility science stood at 450 in a
-- hundred thousand ticks for a million and a half, since two plants for batteries that never rested had not been given one module. A row that rests with full outlets is let be.
local PACKS = {"c-utility/utility-science-pack", "purple/production-science-pack"}
local function packs(st, open_line, power_up)
  if not (st.trips and grown(st)) or game.tick - (st.packs_t or -1e9) < 7200 then return end
  st.packs_i = (st.packs_i or 0) % #PACKS + 1
  for k = 0, #PACKS - 1 do
    local key = PACKS[(st.packs_i + k - 1) % #PACKS + 1]
    local a, short = st.areas[key], 0
    for _, q in pairs(a and a.miss or {}) do short = max(short, q) end
    if a and #a.work > 0 and (a.busy >= st.cfg.grow_busy or short > 0.15) and raise(st, a, key:match("/(.+)$"), {}, open_line, power_up) then st.packs_t = game.tick; return end
  end
end
local function parts(st, open_line, power_up)
  if st.trips and settled(st) and lying(st, "rocket-fuel") < 300 and refineries(st, power_up) then return end
  if store(st) then return end
  if not (st.trips and grown(st)) or game.tick - (st.parts_t or -1e9) < 7200 then return end
  local low = {}
  for item, key in pairs(PARTS) do
    local q = lying(st, item)
    for _, a in ipairs{st.areas[key] or false, st.areas[key:gsub("^c", "k")] or false} do if a and q < 300 then low[#low + 1] = {q = q, item = item, a = a} end end
  end
  table.sort(low, function(p, q) if p.q ~= q.q then return p.q < q.q end return p.item < q.item end)
  local spent = {}
  for _, l in ipairs(low) do for item, q in pairs(l.a.miss) do
    local c = q > 0.15 and st.tap_chest and st.tap_chest[item]
    if c and c.valid and c.get_item_count(item) >= 150 and not K.locked("requester-chest") and feeder(st, l.a, item) then return end
  end end
  for _, l in ipairs(low) do if raise(st, l.a, l.item, spent, open_line, power_up) then st.parts_t = game.tick; return end end
end
-- Any row that stands still for want of something that lies in the chests by the hundred gets a feeder for it. (Utility science lacked structures for four fifths of a million ticks, with twenty-five hundred
-- of them at home: the arm of the tap takes them off the belt before it comes to that row. Structures lacked plastic for half of it, beside a chest that was full.)
-- Plates are for what is built, and those belts are wide.
local ENOUGH = 400
local function relieve(st)
  if st.cfg.relieve == false or K.locked("requester-chest") or not (st.miles and st.miles.space) or game.tick - (st.relief_t or -1e9) < 3600 then return end
  local best, bq, bi
  for key, a in pairs(st.areas) do if #a.work > 0 and a.kind ~= "lab" then for item, q in pairs(a.miss or {}) do
    -- (Coal once the inner planets are settled, when no furnace at home burns any: the plants for plastic stood two fifths of their time for want of it, structures half of theirs for want of plastic, and
    -- five hundred and fifty pieces lay at the tap from the first day to the last.)
    if q > 0.2 and not item:find("%-plate$") and item ~= "stone-brick" and (item ~= "coal" or st.trips and settled(st)) and (st.stock_seen and st.stock_seen[item] or 0) >= ENOUGH and not (st.unfed and (st.unfed[key .. item] == true or game.tick - (st.unfed[key .. item] or -1e9) < 20000))
      and (not best or q > bq or q == bq and key .. item < best.key .. bi) then best, bq, bi = a, q, item end
  end end end
  if not best then return end
  st.relief_t = game.tick
  if feeder(st, best, bi) then return true end
  st.unfed = st.unfed or {}
  st.unfed[best.key .. bi] = game.tick   -- (it has all it may have, or there is no lane or no room for it: something else has its turn)
end
G.relieve = relieve
-- From the day Aquilo is found until its engineer stands there rockets come before utility science. Some eighty-five of them go up in that time, one as soon as its chips and structures are made, and the row
-- for those packs took 2,350 structures and 1,560 chips meanwhile, enough for thirty and more, for studies that wait for Aquilo themselves. Its machines work only while structures lie free: a condition on
-- the logistic network, as any player can set one.
local SPARED, FREE = "c-utility/utility-science-pack", 400
local function rockets_first(st)
  if st.cfg.rockets_first == false or not st.trips or st.rf_off then return end
  local f = E.force and E.force()
  local t = f and f.technologies and f.technologies["planet-discovery-aquilo"]
  local cold
  for _, q in ipairs(st.trips) do if q.world == "aquilo" then cold = q end end
  local last = f and f.technologies and f.technologies["stellar-discovery-solar-system-edge"]
  local on = t and type(t) ~= "number" and t.researched and cold and (not (cold.col and cold.col.landed) or st.cfg.edge and last and last.researched) or false   -- (and for good once nothing is left to learn)
  if on == (st.rf_on or false) then return end
  local a, n = st.areas[SPARED], 0
  if not a or #a.work == 0 then return end
  for _, w in ipairs(a.work) do
    local e = w.e and w.e.valid and w.e or E.surface().find_entity(w.n, {w.x, w.y})
    if e then
      local ok, why = pcall(function()
        local c = e.get_or_create_control_behavior()
        if on then c.logistic_condition = {first_signal = {type = "item", name = "low-density-structure"}, comparator = ">=", constant = FREE} end
        c.connect_to_logistic_network = on
      end)
      if ok then n = n + 1 else st.rf_off = true; E.log{event = "grow", step = "rockets first", why = tostring(why)}; break end
    end
  end
  st.rf_on = on
  E.log{event = "grow", area = SPARED, step = "rockets first", on = on, units = n}
end
G.rockets_first = rockets_first
-- Military packs: two machines of the second kind made five hundred in a hundred thousand ticks from the day they stood, never idle, and nobody ever gave them anything. Captivity and the biolab take a
-- thousand each, and both waited for those with Gleba's packs lying ready. (On its own, not behind the sixty red circuits the others wait for: from 1.3 million ticks on the modules for the colonies took
-- every one there was, and this row wants no more than that once.)
local ARMS = "c-military/military-science-pack"
local function arms(st, open_line, power_up)
  local a = st.areas[ARMS]
  if not a or #a.work == 0 or a.full or (a.busy or 0) < 0.9 or not (st.silo and st.silo.valid) or a.step >= 1 and K.locked("automation-3") or game.tick - (st.arms_t or -1e9) < 14400 then return end
  st.arms_t = game.tick
  local n = #st.units
  local what = improve(st, a, open_line)
  if not what then a.full = true; return end
  -- (a few pieces, and studies wait for them: in front of the queue)
  local new = {}
  for i = #st.queue, 1, -1 do if st.queue[i] > n then table.insert(new, 1, table.remove(st.queue, i)) end end
  for i, id in ipairs(new) do table.insert(st.queue, i, id) end
  E.reorder(st)
  E.log{event = "grow", area = a.key, busy = floor(a.busy * 100) / 100, step = what, pace = true, units = #st.units - n}
  a.busy = 0.5 * a.busy
  power_up(st)
  return true
end
local function pace(st, open_line, power_up)
  if st.cfg.pace == false or not (st.hand and st.crew_up) or K.locked("speed-module") then return end
  if st.cfg.early_modules or st.cfg.fuel_fast then shop_engine_mods(st) end
  fuel_mods(st)
  silo_mods(st)
  silo_yield(st)
  silo_beacons(st)
  chips_brisk(st)
  twins(st, power_up)
  rockets_first(st)
  if arms(st, open_line, power_up) then return end
  -- (No row is raised while a kit for one of the inner planets goes up: gears, red circuits and arms are the same ones. The rows can wait for a hundred thousand ticks, the planets cannot.)
  if st.trips and st.cfg.kit_first ~= false and not settled(st) then for _, t in ipairs(st.trips) do if t.step == "kit" then return end end end
  -- (Sixty red circuits to spare, or four minutes since the last step: home had none at all from 1.3 to 3.1 million ticks in one game, and in all that time no row was raised. The chips stood at 1,460 in a
  -- hundred thousand ticks with every machine at work, and each of eighty-five rockets to Aquilo waited for them.)
  if (st.stock_seen and st.stock_seen["advanced-circuit"] or 0) < 60 and not (st.trips and grown(st) and st.cfg.pace_poor ~= false and game.tick - (st.poor_t or -1e9) >= 14400) then return end
  if (st.stock_seen and st.stock_seen["advanced-circuit"] or 0) < 60 then st.poor_t = game.tick end
  gate(st)
  if strong(st, power_up) or relieve(st) then return end
  parts(st, open_line, power_up)
  packs(st, open_line, power_up)
  if game.tick - (st.pace_t or -1e9) < 7200 then return end
  -- Unfreeze early science pack rows (step 0 speed modules only) while the factory is still building.
  for _, key in ipairs(st.cfg.early_modules and PACK_PACE or {}) do
    local a = st.areas[key]
    if a and a.step == 0 and #a.work > 0 and a.busy >= 0.9 and not a.full then
      st.pace_t = game.tick
      local n = #st.units
      local what = improve(st, a, open_line)
      if what then
        E.log{event = "grow", area = a.key, busy = floor(a.busy * 100) / 100, step = what, pace = true, units = #st.units - n}
        a.busy = 0.5 * a.busy
        power_up(st)
        return
      end
      a.full = true
    end
  end
  for _, key in ipairs(PACE) do
    local a = st.areas[key]
    local time = st.miles.utility or key ~= PACE[#PACE] and st.silo and st.silo.valid
    if time and a and #a.work > 0 and a.busy >= 0.9 and not a.full and not (a.step >= 1 and K.locked("automation-3")) then
      st.pace_t = game.tick
      local n = #st.units
      local what = improve(st, a, open_line)
      if what then
        E.log{event = "grow", area = a.key, busy = floor(a.busy * 100) / 100, step = what, pace = true, units = #st.units - n}
        a.busy = 0.5 * a.busy
        power_up(st)
        return
      end
      a.full = true
    end
  end
end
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
  prods(st)
  pace(st, open_line, power_up)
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
    -- (Belts wait for the inner planets as modules do: five gears a tile. A hundred and twenty-five tiles of iron lanes went in just before the kit for Fulgora in two games, and both lacked some six
    -- hundred gears for it: 200,000 ticks for what took 107,000 in the game that left its belts alone.)
    if lane and st.cfg.belts_wait ~= false and st.miles.space and not settled(st) then break end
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
    st.queue = q; E.reorder(st)
    return
  end
  st.rested = game.tick
  local miss = {}
  for n, q in pairs(labs.miss) do if q > 0.05 then miss[n] = floor(q * 100) / 100 end end
  E.log{event = "grow", step = "none", share = floor(now * 100) / 100, labs = floor(labs.busy * 100) / 100, miss = miss}
end
-- For the log: how busy the rows are that set the pace of rockets and packs, and what their idle machines wait for.
local LINKS = {"k-rocketfuel/rocket-fuel", "k-processing/processing-unit", "k-structure/low-density-structure", "k-circuit/electronic-circuit", "k-plastic/plastic-bar", "c-processing/processing-unit", "c-structure/low-density-structure", "c-rocketfuel/rocket-fuel", "c-utility/utility-science-pack", "purple/production-science-pack", "c-military/military-science-pack",
  "c-frame/flying-robot-frame", "c-battery/battery", "c-motor/electric-engine-unit", "c-engine/engine-unit", "c-plastic/plastic-bar", "c-fuel/advanced-oil-processing", "blue/chemical-science-pack", "lab"}
function G.links(st)
  local o = {}
  for _, key in ipairs(LINKS) do
    local a = st.areas and st.areas[key]
    if a and #a.work > 0 then
      local miss = {}
      for n, q in pairs(a.miss) do if q > 0.05 then miss[n] = floor(q * 100) / 100 end end
      o[key] = {n = #a.work, busy = floor(a.busy * 100) / 100, step = a.step, miss = miss}
    end
  end
  return o
end
return G
