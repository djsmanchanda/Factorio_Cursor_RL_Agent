-- Path: forge/belt/expedition.lua | Purpose: Other planets: the freighter, its cargo, the engineer's journeys and the packs that come home.
--
-- After white science the labs learn thrusters and the way to the first planet. Its colony is drawn from orbit, and the first ship, a hauler with cargo bays, carries on its first
-- flight everything the colony takes but the material of its rocket silo: thirteen rockets, five more than the few pieces a hold without bays had room for. Nothing on the spot has to wait
-- for the next round then; the silo's fourteen rockets come with the second flight, while the colony is built. While the engineer is at home rockets are loaded by hand, each with whatever mix it lifts; once it is gone the silo loads by itself,
-- one kind of thing at a time. The freighter flies when its tanks, its magazines and its orders are filled.
local T = require("terrain")
local E = require("engine")
local R = require("router")
local K = require("tech")
local S = require("space")
local Ship = require("ship")
local Hand = require("hand")
local C = require("colony")
local Liner = require("liner")
local B = require("blocks")
require("vulcanus")
require("gleba")
require("fulgora")
require("aquilo")
local Polar, Nuclear, Edge = require("polar"), require("nuclear"), require("edge")
local PolarYard = require("polar_yard")
local Manifest = require("manifest")
local Handoff = require("handoff")
local Exports = require("exports")
local Rocketry = require("rocketry")
local Biolabs = require("biolabs")
local X = {}
local floor, abs, max, min, ceil = math.floor, math.abs, math.max, math.min, math.ceil
local LIFT, SLOTS = 1e6, 18          -- grams and stacks a rocket takes
local HUB = defines.inventory.hub_main

---------------------------------------------------------------- freight
-- Rockets for a list of things, each as full as its weight allows. `ahead`: what has to leave with the first ones.
-- `soon`: before everything else, what the next pieces in line lack; after it small orders first, by the weight of all of it. (With the light things last a hundred
-- and twenty circuits, all that the first foundry on Vulcanus lacked, stayed behind on three flights in a row: every time the ship left before the last rocket.
-- With the small orders first and nothing else it was the plates and gears for forty belts, and no coal came.) `stock`: what is not at hand comes last.
local function pack(items, ahead, soon, stock)
  local parts, order = {}, {}
  for n, q in pairs(items) do
    local w, k = prototypes.item[n].weight, soon and min(q, soon[n] or 0) or 0
    local out = stock and (stock[n] or 0) < q and 1 or 0
    if k > 0 then parts[#parts + 1] = {n = n, q = k, rank = {ahead and ahead[n] and 0 or 1, out, 0, k * w}} end
    if q > k then parts[#parts + 1] = {n = n, q = q - k, rank = {ahead and ahead[n] and 0 or 1, out, 1, soon and (q - k) * w or -w}} end   -- (by hand heavy things first, so that small ones fill the gaps)
  end
  table.sort(parts, function(a, b)
    for i = 1, 4 do if a.rank[i] ~= b.rank[i] then return a.rank[i] < b.rank[i] end end
    return a.n < b.n
  end)
  local list = {}
  for _, p in ipairs(parts) do
    local n, q = p.n, p.q
    local w, stack = prototypes.item[n].weight, prototypes.item[n].stack_size
    for _, r in ipairs(list) do
      local had = r.items[n] or 0
      local k = min(q, floor((LIFT - r.w) / w + 1e-6), max(0, SLOTS - r.slots) * stack + (-had) % stack)
      if k > 0 then r.items[n] = had + k; r.w = r.w + k * w; r.slots = r.slots + ceil((had + k) / stack) - ceil(had / stack); q = q - k end
    end
    while q > 0 do
      local k = min(q, max(1, floor(LIFT / w + 1e-6)), SLOTS * stack)
      list[#list + 1] = {items = {[n] = k}, w = k * w, slots = ceil(k / stack)}
      q = q - k
    end
  end
  return list
end
-- Orders for rockets that the engineer loads.
local function queue_rockets(st, list)
  local n0 = #st.queue
  for _, r in ipairs(list) do
    local loads = {}
    for n, q in pairs(r.items) do loads[#loads + 1] = {n = n, q = q, rocket = true, x = st.silo.position.x, y = st.silo.position.y} end
    table.sort(loads, function(a, b) return a.n < b.n end)
    E.add(st, {kind = "freight", ents = {}, extra = r.items, loads = loads})
  end
  -- ahead of everything at home: upgrades and solar fields take the same parts
  local q = {}
  for i = n0 + 1, #st.queue do q[#q + 1] = st.queue[i] end
  for i = 1, n0 do q[#q + 1] = st.queue[i] end
  st.queue = q; E.reorder(st)
  return #list
end
-- (with `soon`, for the hauler: its plates go with the first rockets. In the last ones they left it with a third of the magazines after forty thousand ticks, and it does not fly without)
function X.freight(st, items, soon, stock) return queue_rockets(st, pack(items, {["cargo-landing-pad"] = true, ["iron-plate"] = soon and true or nil}, soon, stock)) end
-- Rockets go up from the first silo and, once it stands, from a second one near it (`twin`, workshop.lua). Every load is for one of them.
function X.silos(st)
  local two = st.twin and st.twin.e
  return {st.silo, st.silo and st.silo.valid and two and two.valid and two or nil}
end
local COUNT = {"launch", "launch_two"}   -- loaded and not off yet
-- The director calls this when a rocket has everything in it.
function X.loaded(st, u) local k = COUNT[u and u.silo_no or 1]; st[k] = (st[k] or 0) + 1 end
-- The silo that takes the next load, if there is one: each gets one at a time.
function X.free_silo(st)
  local taken = {}
  for i, k in ipairs(COUNT) do taken[i] = (st[k] or 0) > 0 end
  for _, id in ipairs(st.active) do local u = st.units[id]; if u.kind == "freight" then taken[u.silo_no or 1] = true end end
  for i in ipairs(X.silos(st)) do if not taken[i] and (i == 1 or not (st.ship and st.ship.bulk)) then return i end end
end
function X.berth(st, u, i)
  local at = X.silos(st)[i].position
  u.silo_no = i
  for _, l in ipairs(u.loads) do l.x, l.y, l.two = at.x, at.y, i == 2 or nil end
end
-- A load that waits for a silo without a rocket goes to one that has one. (The last eighty-two chips for Aquilo were booked for the second silo. That one built nothing for two hundred and seventy thousand ticks,
-- with fifteen hundred of everything in the chests, and in the first a rocket stood ready and empty all the while. What the idle one holds goes into the log.)
X.PATIENCE = 12000
function X.move_over(st)
  local silos, ready = X.silos(st), defines.rocket_silo_status.rocket_ready
  if #silos < 2 then return end
  local units, used = {}, {}
  for _, id in ipairs(st.active) do local u = st.units[id]; if u.kind == "freight" then units[#units + 1] = u; used[u.silo_no or 1] = true end end
  for _, u in ipairs(units) do
    local i = u.silo_no or 1
    local mine, k = silos[i], 3 - i
    if not mine or mine.rocket_silo_status == ready then u.idle_t = nil
    else
      u.idle_t = u.idle_t or game.tick
      local other = silos[k]
      if game.tick - u.idle_t >= X.PATIENCE and other and other.rocket_silo_status == ready and not used[k] and (st[COUNT[k]] or 0) == 0
        and other.get_inventory(defines.inventory.rocket_silo_rocket).is_empty() then
        local held = {}
        pcall(function() for _, c in pairs(mine.get_inventory(defines.inventory.crafter_input).get_contents()) do held[c.name] = c.count end end)
        E.log{event = "ship", step = "moves over", from = i, to = k, waited = game.tick - u.idle_t, status = mine.rocket_silo_status, parts = mine.rocket_parts, energy = mine.energy, held = held}
        X.berth(st, u, k)
        u.idle_t, used[k] = nil, true
        return true
      end
    end
  end
end
local function pending(st)
  local n = (st.launch or 0) + (st.launch_two or 0)
  for _, l in ipairs{st.queue, st.active} do for _, id in ipairs(l) do if st.units[id].kind == "freight" then n = n + 1 end end end
  return n
end
-- Is any of them being loaded or about to leave?
function X.busy(st)
  if (st.launch or 0) + (st.launch_two or 0) > 0 then return true end
  for _, id in ipairs(st.active) do if st.units[id].kind == "freight" then return true end end
  return false
end
local function hub(st) local s = st.ship; return s and s.p and s.p.valid and s.p.hub or nil end
local function holds(st, n) local h = hub(st); return h and h.get_inventory(HUB).get_item_count(n) or 0 end
-- Pre-loading colony kit while the freighter is built or waits on planet discovery, without crowding the hub or starving ship PUs.
local DISCOVERY = {vulcanus = "planet-discovery-vulcanus", gleba = "planet-discovery-gleba", fulgora = "planet-discovery-fulgora", aquilo = "planet-discovery-aquilo"}
local function spare(st) return st.ship and st.ship.polar and Polar.spare or Ship.SPARE end
-- Stacks of cargo that go in beside what the ship keeps for itself: magazines, plates for more, fuel, spares. (With both bays of the hauler sixty, and a whole colony is fifty)
local function cap(st)
  local h = hub(st)
  -- (the ship to Aquilo has no bays, and its rockets and magazines fill two thirds of the hub: what is free now is what there is)
  -- (and what it took on ahead of the kit is part of the kit: that room is not gone)
  if h and st.ship.polar then
    local n = 0
    for item in pairs(PolarYard.KIT) do n = n + ceil(holds(st, item) / prototypes.item[item].stack_size) end
    return max(8, h.get_inventory(HUB).count_empty_stacks() - 1 + n)
  end
  return h and max(30, #h.get_inventory(HUB) - 36) or 30
end
-- What rockets have been ordered with and has not come up yet.
local function on_way(st)
  local o = {}
  for _, l in ipairs{st.queue, st.active} do for _, id in ipairs(l) do local u = st.units[id]; if u.kind == "freight" then for n, q in pairs(u.bom) do o[n] = (o[n] or 0) + q end end end end
  return o
end
local pu_memo = {}
local function pu_cost(n, d)
  if n == "processing-unit" then return 1 end
  if pu_memo[n] ~= nil then return pu_memo[n] end
  if (d or 0) >= 3 then return 0 end
  local r = prototypes.recipe[n]
  if not r then pu_memo[n] = 0; return 0 end
  local p = r.main_product or r.products and r.products[1]
  local y = p and p.amount or 1
  local sum = 0
  for _, g in pairs(r.ingredients or {}) do
    if g.type == "item" then sum = sum + g.amount * pu_cost(g.name, (d or 0) + 1) end
  end
  local v = sum / y
  if not d or d == 0 then pu_memo[n] = v end
  return v
end
local function pu_budget(st, want)
  local paid = 0
  for _, s in pairs(X.silos(st)) do if s.valid then
    paid = paid + (s.rocket_parts or 0) + (s.rocket_silo_status == defines.rocket_silo_status.rocket_ready and 50 or 0)
  end end
  local have = (st.stock_seen and st.stock_seen["processing-unit"] or 0) + paid
  local need = 0
  if want and next(want) then
    need = 50 * #pack(want)
    for n, q in pairs(want) do
      local c = pu_cost(n)
      if c > 0 then need = need + ceil(max(0, q - (st.stock_seen and st.stock_seen[n] or 0)) * c) end
    end
  end
  return have, need
end
local function extra_slots(have_q, add_q, stack) return ceil((have_q + add_q) / stack) - ceil(have_q / stack) end
local function max_for_slots(have_q, free_slots, stack)
  local partial = (stack - (have_q % stack)) % stack
  return partial + max(0, free_slots) * stack
end
local function at_home(st)
  local p = st.ship and st.ship.p
  return p and p.valid and p.space_location and p.space_location.name == (storage.world or "nauvis") or false
end
local function first_trip(st)
  if not st.trips or #st.trips == 0 or st.hand and st.hand.away or not at_home(st) then return nil end
  for _, q in ipairs(st.trips) do if q.step ~= "find" then return nil end end
  return st.trips[1]
end
local function ship_ghosts(p)
  local g = {}
  for _, e in pairs(p.surface.find_entities_filtered{type = {"entity-ghost", "tile-ghost"}}) do g[e.ghost_name] = (g[e.ghost_name] or 0) + 1 end
  return g
end
local function kit_order(st, t)
  local P, out, kit_items, tot, KIT_CAP = C.PLANET[t.world], {}, {}, {}, cap(st)
  local tech = E.force().technologies[DISCOVERY[t.world]]
  if tech and tech.researched and not t.col then t.col = C.new(st, t.world) end
  local function push(n, q, is_kit)
    tot[n] = (tot[n] or 0) + q
    out[#out + 1] = {n, tot[n], is_kit}
    if is_kit then kit_items[n] = true end
  end
  -- (the plates of the ship's own magazines first: nine hundred of those take it fifty thousand ticks, and it does not leave without)
  if st.ship.hauler and st.ship.step == "ready" then push("iron-plate", 1000, false) end
  if t.col then
    local kit, part, order = Manifest.kit(C, t.col, KIT_CAP)
    local seen = {}
    for i = 1, part do
      local names = {}
      for n in pairs(t.col.units[order[i]].bom) do names[#names + 1] = n end
      table.sort(names)
      for _, n in ipairs(names) do if kit[n] and not seen[n] then seen[n] = true; push(n, kit[n], true) end end
    end
    local rest = {}
    for n in pairs(kit) do if not seen[n] then rest[#rest + 1] = n end end
    table.sort(rest)
    for _, n in ipairs(rest) do push(n, kit[n], true) end
  else
    for _, q in ipairs(P and P.OPEN or {}) do push(q[1], q[2], true) end
  end
  if st.ship and not st.ship.sped and not K.locked("speed-module") then push("speed-module", 2, false) end
  local sp = {}
  for n in pairs(spare(st)) do sp[#sp + 1] = n end
  table.sort(sp)
  for _, n in ipairs(sp) do push(n, spare(st)[n], false) end
  return out, kit_items
end
local function hub_state(st, reserve, kit_items)
  local inv = hub(st).get_inventory(HUB)
  local in_hub, kit_used = {}, 0
  for _, i in pairs(inv.get_contents()) do
    in_hub[i.name] = (in_hub[i.name] or 0) + i.count
  end
  local free = inv.count_empty_stacks()
  for n, q in pairs(on_way(st)) do
    local size, had = prototypes.item[n].stack_size, in_hub[n] or 0
    in_hub[n] = had + q; free = free - ceil((had + q) / size) + ceil(had / size)
  end
  for n, q in pairs(in_hub) do if kit_items[n] then kit_used = kit_used + ceil(q / prototypes.item[n].stack_size) end end
  return max(0, free - reserve), max(0, cap(st) - kit_used), in_hub
end
local function ready_stock(st, ship_send)
  local avail = {}
  for n, v in pairs(st.stock_seen or {}) do
    local free = v - (st.ghosted and st.ghosted[n] or 0) - (st.pending and st.pending[n] or 0)
      - (st.reserved and st.reserved[n] or 0) - (ship_send and ship_send[n] or 0)
    if free > 0 then avail[n] = free end
  end
  return avail
end
-- What has been sent of the kit: a pod in the air is in no list, and plates that have become magazines are no longer plates. (What gets lost is ordered again when the kit is closed)
local function sent_of(s, n) return s.pre and s.pre[n] or n == "iron-plate" and s.pre_iron or 0 end
local function note(s, n, k) s.pre = s.pre or {}; s.pre[n] = sent_of(s, n) + k end
-- Fill spare weight/slots of already-planned ship rockets with ready kit items in colony build order.
local function top_up(st, list, want, ship_send)
  local t = first_trip(st)
  if not t or not hub(st) or #list == 0 then return 0 end
  local order, kit_items = kit_order(st, t)
  local ghosts, avail = ship_ghosts(st.ship.p), ready_stock(st, ship_send)
  local empty_room, kit_room, in_hub = hub_state(st, 18, kit_items)
  local pu_have, pu_need = pu_budget(st, want)
  -- Prefer rockets whose ship items are already mostly in stock so early kit items arrive first.
  local idx, miss = {}, {}
  for i, r in ipairs(list) do
    idx[i] = i
    local m = 0
    for n, q in pairs(r.items) do m = m + max(0, q - (st.stock_seen and st.stock_seen[n] or 0)) end
    miss[i] = m
  end
  table.sort(idx, function(a, b) if miss[a] ~= miss[b] then return miss[a] < miss[b] end return a < b end)
  local sent, total = {}, 0
  for _, entry in ipairs(order) do
    local n, target, is_kit = entry[1], entry[2], entry[3]
    if not K.locked(n) and (avail[n] or 0) > 0 then
      local surplus = max(0, (in_hub[n] or 0) - (ghosts[n] or 0))
      if not t.kit then surplus = max(surplus, sent_of(st.ship, n)) end
      local take_max = min(target - surplus - (sent[n] or 0), avail[n])
      if n == "processing-unit" then take_max = min(take_max, max(0, pu_have - pu_need)) end
      if take_max > 0 then
        local w, stack = prototypes.item[n].weight, prototypes.item[n].stack_size
        for _, ri in ipairs(idx) do
          local r = list[ri]
          local r_have, h_have = r.items[n] or 0, (in_hub[n] or 0) + (sent[n] or 0)
          local h_room = is_kit and min(empty_room, kit_room) or empty_room
          local k = min(take_max, floor((LIFT - r.w) / w + 1e-6), max_for_slots(r_have, SLOTS - r.slots, stack), max_for_slots(h_have, h_room, stack))
          if k > 0 then
            local r_ds, h_ds = extra_slots(r_have, k, stack), extra_slots(h_have, k, stack)
            r.items[n], r.w, r.slots = r_have + k, r.w + k * w, r.slots + r_ds
            empty_room = empty_room - h_ds
            if is_kit then kit_room = kit_room - h_ds end
            avail[n], sent[n], take_max, total = avail[n] - k, (sent[n] or 0) + k, take_max - k, total + k
            if n == "processing-unit" then pu_have = pu_have - k end
          end
          if take_max <= 0 then break end
        end
      end
    end
  end
  if not t.kit then for n, q in pairs(sent) do note(st.ship, n, q) end end
  return total
end
-- (Two more may wait with it, of things that lie ready: one rocket that waited for a landing pad kept the silo idle for thirty thousand ticks.)
-- Launch one colony-kit rocket when the silo is idle and hub slots and processing units have room beyond what the ship needs.
local function preload(st, want, ready_only)
  local s = st.ship
  local open = pending(st)
  if not s or not hub(st) or open > (s.hauler and s.step == "ready" and 2 or 0) or st.orbit and st.orbit.step ~= "run" then return 0 end
  if game.tick <= (s.pre_t or -1e9) + 1800 then return 0 end
  local t = first_trip(st)
  if not t then return 0 end
  local tech = E.force().technologies[DISCOVERY[t.world]]
  if not ready_only and tech and tech.researched then return 0 end
  local pu_have, pu_need = pu_budget(st, want)
  ready_only = ready_only or open > 0
  local pu_free = pu_have - pu_need - 50 * (1 + open)
  if pu_free < 0 then return 0 end
  local order, kit_items = kit_order(st, t)
  local ghosts, avail = ship_ghosts(s.p), ready_stock(st, nil)
  local empty_room, kit_room, in_hub = hub_state(st, ready_only and 18 or 14, kit_items)
  if empty_room <= 0 then return 0 end
  local r, added, more = {items = {}, w = 0, slots = 0}, 0, false
  for _, entry in ipairs(order) do
    local n, target, is_kit = entry[1], entry[2], entry[3]
    if not K.locked(n) then
      local surplus = max(0, (in_hub[n] or 0) - (ghosts[n] or 0))
      if not t.kit then surplus = max(surplus, sent_of(s, n)) end
      local need = target - surplus - (r.items[n] or 0)
      if need > 0 then
        local take_max = ready_only and min(need, avail[n] or 0) or need
        local c_pu = pu_cost(n)
        if n == "processing-unit" then take_max = min(take_max, pu_free)
        elseif c_pu > 0 then take_max = min(take_max, min(take_max, avail[n] or 0) + floor(pu_free / c_pu)) end
        local w, stack = prototypes.item[n].weight, prototypes.item[n].stack_size
        local r_have, h_have = r.items[n] or 0, (in_hub[n] or 0) + (r.items[n] or 0)
        local h_room = is_kit and min(empty_room, kit_room) or empty_room
        local k = min(take_max, floor((LIFT - r.w) / w + 1e-6), max_for_slots(r_have, SLOTS - r.slots, stack), max_for_slots(h_have, h_room, stack))
        if k < need then more = true end
        if k > 0 then
          local r_ds, h_ds = extra_slots(r_have, k, stack), extra_slots(h_have, k, stack)
          r.items[n], r.w, r.slots = r_have + k, r.w + k * w, r.slots + r_ds
          empty_room = empty_room - h_ds
          if is_kit then kit_room = kit_room - h_ds end
          local used_ready = min(k, avail[n] or 0)
          avail[n] = (avail[n] or 0) - used_ready
          if n == "processing-unit" then pu_free = pu_free - k elseif c_pu > 0 then pu_free = pu_free - ceil((k - used_ready) * c_pu) end
          added = added + k
        end
      end
    end
  end
  if added == 0 or (r.w < 0.4 * LIFT and r.slots < 6 and (ready_only or more)) then return 0 end
  if not t.kit then for n, q in pairs(r.items) do note(s, n, q) end end
  s.pre_t = game.tick
  s.rockets = (s.rockets or 0) + queue_rockets(st, {r})
  E.log{event = "ship", step = "kit", items = added, rockets = 1, preload = true}
  return added
end
-- What the first colony is going to ask for and has not been sent: {item, how many should lie at home}. The way to the planet is studied for a hundred thousand ticks while the hauler is
-- built. Up to twenty machines of the mall stood idle in that time, and then not one of the colony's thirty kinds of things was there. (nil once the kit is packed: from then on rockets ask)
function X.cargo(st)
  local s = st.ship
  if not s or not (s.step == "build" or s.step == "ready") or not hub(st) then return end
  -- Polar spends most of its magazines on the round trip. Give idle mall machines
  -- the observed shortfall while it flies. At home the loading order takes over.
  if s.polar and not s.edge and not at_home(st) then
    local missing = Polar.stores[Ship.AMMO] - holds(st, Ship.AMMO)
    if missing > 0 then return {quiet = true, {Ship.AMMO, missing}} end
    return
  end
  local t = first_trip(st)
  if not t or t.kit then return end
  local order, kit_items = kit_order(st, t)
  local ghosts, total, names, out = ship_ghosts(s.p), {}, {}, {quiet = true}
  for _, q in ipairs(order) do if kit_items[q[1]] and not K.locked(q[1]) then
    if not total[q[1]] then names[#names + 1] = q[1] end
    total[q[1]] = q[2]
  end end
  for _, n in ipairs(names) do
    local k = total[n] - max(holds(st, n) - (ghosts[n] or 0), sent_of(s, n), 0)
    if k > 0 then out[#out + 1] = {n, k} end
  end
  return out
end
X.pu_cost, X.pu_budget, X.kit_order, X.top_up, X.preload, X.pack = pu_cost, pu_budget, kit_order, top_up, preload, pack
-- What comes up to a hold without room for it is lost. (Three landing pads went that way, one after the other, while nineteen hundred plates of iron lay in there; then the
-- freighter left without any.) So before a rocket goes the plates beyond the first few hundred go down, and after them of the largest heap. Returns true when there is room.
local function room_for(st, load)
  local h = hub(st)
  local inv, need = h.get_inventory(HUB), 0
  for _, c in pairs(load) do
    local size = prototypes.item[c.name].stack_size
    need = need + ceil(max(0, c.count - (-inv.get_item_count(c.name)) % size) / size)
  end
  need = need - inv.count_empty_stacks()
  if need <= 0 then return true end
  local p = st.ship.p
  if not p.space_location then return false end
  local out, spare = "iron-plate", floor((inv.get_item_count("iron-plate") - 400) / 100)
  if spare < 1 then
    spare = 0
    for _, c in pairs(inv.get_contents()) do
      local n = floor(c.count / prototypes.item[c.name].stack_size) - 1
      if c.name ~= Ship.AMMO and n > spare then out, spare = c.name, n end
    end
    if spare < 1 then return true end
  end
  local pod = h.create_cargo_pod()
  if not pod then return false end
  local n = inv.remove{name = out, count = min(spare, need) * prototypes.item[out].stack_size}
  if n > 0 then pod.get_inventory(defines.inventory.cargo_unit).insert{name = out, count = n} end
  pod.cargo_pod_destination = {type = defines.cargo_destination.surface, surface = p.space_location.name}
  E.log{event = "ship", step = "makes room", item = out, n = n}
  return need <= spare
end
local function launch(st)
  if not hub(st) then return end
  for i, silo in ipairs(X.silos(st)) do
    local k = COUNT[i]
    local bare = k .. "_bare"
    if (st[k] or 0) > 0 then
      if silo.rocket_silo_status == defines.rocket_silo_status.rocket_ready then
        local load = silo.get_inventory(defines.inventory.rocket_silo_rocket)
        if not load.is_empty() then
          -- (a pod in the air takes slots that still look free: with little room left the other rocket waits until it has docked)
          local tight = i == 2 or (st.launch_two or 0) > 0 or st.two_t and game.tick - st.two_t < 2400
          tight = tight and st.ship.sent and game.tick - st.ship.sent < 2400 and hub(st).get_inventory(HUB).count_empty_stacks() < 2 * SLOTS
          if not tight and room_for(st, load.get_contents()) and silo.launch_rocket({type = defines.cargo_destination.station, station = hub(st)}) then
            st[k], st[bare] = st[k] - 1, nil; st.flights = (st.flights or 0) + 1
            if i == 2 then st.two_t = game.tick end
            if st.ship then st.ship.sent = game.tick end
          end
        else
          -- (a silo that found an order for what was in it has sent it off by itself: nothing is left to wait for)
          st[bare] = st[bare] or game.tick
          if game.tick - st[bare] > 600 then st[k], st[bare] = st[k] - 1, nil end
        end
      else st[bare] = nil end
    end
  end
end

---------------------------------------------------------------- mixed loads
-- Hands load a rocket with whatever mix it lifts. A silo by itself takes one kind of thing at a time: an order of fourteen small things costs fourteen
-- rockets. Two chests beside it collect a mix, and an arm each hands it over: robots fill the next load while the rocket for it is being built.
local function docks(st)
  local d = st.D2 and st.D2.silo
  if d then
    local list = {}
    for i, e in ipairs(B.silo_docks(d.F)) do
      E.cover(st, e[2].x, e[2].y, 23)
      E.emit(st, "dock", e, {nowire = true})
      list[i] = {arm = e[1], chest = e[2]}
    end
    return list
  end
  -- (on a bench the silo stands anywhere)
  if not T.ready() then T.survey(E.surface()) end
  local cx, cy, s, list = floor(st.silo.position.x), floor(st.silo.position.y), E.surface(), {}
  for q = 1, 4 do for i = -4, 4 do if #list < 2 then
    local dx, dy = R.DX[q], R.DY[q]
    local x, y = cx + 5 * dx + i * abs(dy), cy + 5 * dy + i * abs(dx)
    local e = {{n = "fast-inserter", x = x + 0.5, y = y + 0.5, d = R.DIR[q], filter = {}}, {n = "requester-chest", x = x + dx + 0.5, y = y + dy + 0.5}}
    if T.clear(x, y, 1, 1) and T.clear(x + dx, y + dy, 1, 1) and E.free(st, e) and s.can_place_entity{name = "requester-chest", position = {x + 0.5, y + 0.5}} and s.can_place_entity{name = "requester-chest", position = {x + dx + 0.5, y + dy + 0.5}} then
      E.claim(st, e)
      local pole = E.spot(st, x, y, "medium-electric-pole", 3)
      if pole then
        E.claim(st, {pole})
        e[3] = pole
        E.cover(st, x, y, 23)
        E.emit(st, "dock", e, {nowire = #st.grid == 0})
        list[#list + 1] = {arm = e[1], chest = e[2]}
      end
    end
  end end end
  return list
end
-- (what a rocket is built from an arm puts into the works, not into the hold: the silo has to order that by itself)
local PART = {["processing-unit"] = true, ["low-density-structure"] = true, ["rocket-fuel"] = true}
local WORTH = 100   -- a rocket is made of fifty of each: with fewer aboard it takes more of them away than it brings
local function docked(st)
  local d = st.dock
  if not d or #d == 0 then return false end
  for _, q in ipairs(d) do if not (q.arm.e and q.arm.e.valid and q.chest.e and q.chest.e.valid and q.arm.e.energy > 0) then return false end end
  return true
end
local function shut(st, ask)
  for k, q in ipairs(st.dock) do
    q.arm.e.use_filters = true
    local sec = q.chest.e.get_requester_point().sections[1] or q.chest.e.get_requester_point().add_section()
    for i = 1, sec.filters_count do sec.clear_slot(i) end
    if ask then E.ask(q.chest.e, ask[k]) end
  end
end
-- One rocket after the other. True as long as there is one to come.
local function mix(st)
  local s = st.ship
  if not s.mix then return false end
  local r = s.mix[1]
  -- (a pod that finds no room in the hold hangs in the air)
  if r and not r.t and hub(st).get_inventory(HUB).count_empty_stacks() < r.slots then s.crammed, r = true, nil end
  if not r or not docked(st) then
    if docked(st) then shut(st) end
    s.mix = nil; st.silo.use_transitional_requests = true
    return false
  end
  st.silo.use_transitional_requests = false
  if not r.t then
    -- half of the load in either chest
    local names = {}
    for n in pairs(r.items) do names[#names + 1] = n end
    table.sort(names, function(a, b) if r.items[a] ~= r.items[b] then return r.items[a] > r.items[b] end return a < b end)
    r.t, r.part = game.tick, {}
    local sum = {}
    for k in ipairs(st.dock) do r.part[k], sum[k] = {}, 0 end
    for _, n in ipairs(names) do
      local k, q = #sum > 1 and sum[2] < sum[1] and 2 or 1, r.items[n]
      -- (a heap goes through both: four hundred plates of steel in one chest kept one arm at work for five thousand ticks while the other had nothing to do)
      if #sum > 1 and q >= 20 then
        local half = floor(q / 2)
        r.part[3 - k][n] = half; sum[3 - k] = sum[3 - k] + half; q = q - half
      end
      r.part[k][n] = q; sum[k] = sum[k] + q
    end
    shut(st, r.part)
  elseif not r.open then
    local all = true
    for k, q in ipairs(st.dock) do
      local coming
      for n, want in pairs(r.part[k]) do if q.chest.e.get_item_count(n) < want then
        -- (what lies in no chest at home and is on no robot does not come: the rocket goes without it. Two barrels of lubricant kept a finished one for eighteen thousand ticks, three rounds in a row.
        -- That the chests have not grown for a while says nothing: the first plates of a load are four thousand ticks on their way)
        coming = coming or q.chest.e.get_requester_point().targeted_items_deliver or {}
        local due = (st.stock_seen[n] or 0) > 0 or game.tick - r.t < 1200
        for _, i in pairs(coming) do due = due or i.name == n and i.count > 0 end
        all = all and not due
      end end
    end
    if all or game.tick - r.t > 18000 then
      shut(st)
      for _, q in ipairs(st.dock) do q.arm.e.use_filters = false end
      r.open = true
    end
  elseif st.silo.rocket_silo_status == defines.rocket_silo_status.rocket_ready then
    -- (robots bring a few more than asked for, and what weighs too much stays behind for the next one)
    local rest, empty = 0, true
    for _, q in ipairs(st.dock) do rest = rest + q.chest.e.get_inventory(defines.inventory.chest).get_item_count(); empty = empty and not q.arm.e.held_stack.valid_for_read end
    if r.rest ~= rest then r.rest, r.still = rest, game.tick end
    if empty and rest == 0 or game.tick - r.still > 900 then
      local none = st.silo.get_inventory(defines.inventory.rocket_silo_rocket).is_empty()
      if none or st.silo.launch_rocket({type = defines.cargo_destination.station, station = hub(st)}) then
        if not none then st.flights = (st.flights or 0) + 1; s.shot = game.tick end
        table.remove(s.mix, 1)
        shut(st)
      end
    end
  end
  return true
end

---------------------------------------------------------------- the freighter
local function where(st) local p = st.ship.p; return p.space_location and p.space_location.name end
-- (`home_t` begins anew with every return: after the very first journey it did not, and no plates were ordered on the way in)
-- (and the count of magazines over a planet with every departure: `homeward` still knew those of the last visit. A ship that came with fewer took that for a loss, turned
-- round where it stood, and left the engineer waiting beside a finished rocket for another seventy thousand ticks)
local function fly(st, to) st.ship.to, st.ship.home_t, st.ship.mags = to, nil, nil; st.ship.p.schedule = {current = 1, records = {{station = to, wait_conditions = {{type = "time", ticks = 4e9}}}}}; st.ship.p.paused = false; E.log{event = "ship", step = "leaves", to = to} end
local function fuel(st)
  local s = st.ship
  if s.polar then for _, e in ipairs(s.ents) do if e.role == "water" and e.e and e.e.valid then return Polar.reach(s.p, {water = e.e}) end end end
  return Ship.reach(s.p)
end
-- Ready to leave: fuel, magazines in the hold, and some in every turret. On the way its machine makes a hundred and fifty, over another planet hardly more
-- than the guns use there. So the freighter goes out with enough for both ways: a rocket at home lifts iron plates for 250.
local function supply(st)
  local leg, big = Ship.leg(E.force(), st.ship.big), st.ship.big
  X.OUT, X.BACK = floor(leg * (big and 1.5 or 1.6)), floor(leg * 0.9)
  if st.ship and st.ship.polar then PolarYard.OUT = X.OUT end
  -- Keep the grown-ship departure floor well above X.BACK so outbound shots never trigger an immediate empty retreat at the colony.
  X.FIRST, X.FULL = X.OUT - 50, big and max(X.BACK + 100, floor(leg * 1.2)) or floor(leg * 1.3)
end
-- `share` of the guns that has to be there and loaded. (One once flew home with four of its seven left empty by a broken belt, and lost its furnaces too.)
-- `ahead`: plates for another hundred and fifty have to be there too. Its furnaces are slow: it makes the magazines of the way home from what it carries.
function X.fit(st, magazines, share, ahead)
  local s = st.ship
  local m, ammo = magazines or X.OUT, holds(st, Ship.AMMO)
  if ammo < m then return false end
  if ahead and not s.big and ammo + (holds(st, "iron-plate") - (s.kept or 0)) / 4 < m + 150 then return false end
  local n, all, need_scan = 0, 0, false
  local TAMMO = defines.inventory.turret_ammo
  for _, e in ipairs(s.ents) do
    if e.n == "gun-turret" then
      if not (e.later and s.growing) then all = all + 1 end
      if e.e and e.e.valid then
        if e.e.get_inventory(TAMMO).get_item_count() >= 8 then n = n + 1 end
      else need_scan = true end
    end
  end
  if need_scan then
    n = 0
    for _, t in pairs(s.p.surface.find_entities_filtered{type = "ammo-turret"}) do if t.get_inventory(TAMMO).get_item_count() >= 8 then n = n + 1 end end
  end
  if n < (share or 1) * all then return false end
  return fuel(st) >= Ship.REACH
end
-- A full hold stops the ship for good: ice finds no room on its way to the tanks and magazines none on theirs, while seventeen hundred plates wait to be made into
-- them. Four stacks of plates go back down then. (One lay in orbit like that for ever, with its engineer in it: it had been finished before it had any magazines.)
local function ease(st)
  local s, h, at = st.ship, hub(st), where(st)
  if not h or not at or game.tick - (s.eased or 0) < 1800 then return end
  local inv = h.get_inventory(HUB)
  if inv.count_empty_stacks() > 0 or inv.get_item_count("iron-plate") < 200 or fuel(st) >= Ship.REACH and holds(st, Ship.AMMO) >= X.OUT then s.tight = nil; return end
  -- (as long as magazines come out of it the plates make room by themselves. Sixteen hundred of them once went down that way while the kit was still coming up)
  local mags = holds(st, Ship.AMMO)
  if not s.tight or mags > s.tight.n then s.tight = {n = mags, t = game.tick} end
  if game.tick - s.tight.t < 1800 then return end
  local pod = h.create_cargo_pod()
  if not pod then return end
  s.eased = game.tick
  local n = inv.remove{name = "iron-plate", count = 400}
  pod.get_inventory(defines.inventory.cargo_unit).insert{name = "iron-plate", count = n}
  pod.cargo_pod_destination = {type = defines.cargo_destination.surface, surface = at}
  E.log{event = "ship", step = "eased", plates = n}
end
-- The way home from a colony. In some orbits the guns use more than the machines make: once the magazines no longer grow in number, waiting makes it worse.
local function homeward(st)
  local s, n = st.ship, holds(st, Ship.AMMO)
  if not s.mags or s.mags.to ~= where(st) then s.mags = {to = where(st), n = n, t = game.tick} end
  local m = s.mags
  local worse = false
  -- Only trigger an early ammo-escape retreat when magazines are actively falling or well below X.BACK, not when flat near X.BACK during a rocket load.
  if game.tick - m.t > 3600 then worse = n < m.n - 10 or n < X.BACK - 40; m.n, m.t = n, game.tick end
  return X.fit(st, X.BACK, 0.75) or worse and X.fit(st, 350, 0.75), worse and n < X.BACK and X.fit(st, 350, 0.75)
end
X.homeward, X.fly = homeward, fly
-- What the ground needs for the colonies, as soon as the labs know requester chests: whether the freighter still has to be built or has long been waiting. (It was
-- once part of building the ship. One that stood before that research was through never got any refined concrete, and the first foundry on Vulcanus waited for ever.)
local function ground(st)
  -- the two parts that take a fluid, ready before the first kit is packed
  local wet = st.D2 and st.D2.wet
  if wet and not st.wet and st.campus_t and not K.locked("requester-chest") then
    st.wet = true
    local n0 = #st.queue
    local d2 = st.D2
    if d2.nets and d2.nets.lubricant then
      E.emit(st, (d2.pre or "c-") .. "pipe", d2.nets.lubricant, {nowire = true, size = 30})
      d2.nets.lubricant = false
    end
    for _, k in ipairs{"oil", "stone"} do
      if wet[k] then for _, e in ipairs(wet[k]) do if e.ask or e.bar then E.cover(st, e.x, e.y, 23) end end; E.emit(st, "wet", wet[k])
      else E.log{event = "ship", step = "no pipe", what = k} end
    end
    local q = {}
    for i = n0 + 1, #st.queue do q[#q + 1] = st.queue[i] end
    for i = 1, n0 do q[#q + 1] = st.queue[i] end
    st.queue = q; E.reorder(st)
    st.standing = {{"barrel", 4}, {"iron-stick", 64}}
  end
  if not st.dock and not K.locked("requester-chest") and not K.locked("thruster") then
    -- (ahead of everything in line: with fifty pieces before them and no free robot they were not up after seventy thousand ticks, and no rocket left all that time)
    local n0 = #st.queue
    st.dock = docks(st)
    local q = {}
    for i = n0 + 1, #st.queue do q[#q + 1] = st.queue[i] end
    for i = 1, n0 do q[#q + 1] = st.queue[i] end
    st.queue = q; E.reorder(st)
    if #st.dock == 0 then E.log{event = "ship", step = "no place for a dock"} end
  end
end
-- A dim opener must pay for the full freighter from the first bill.
local function dim(world)
  local place = prototypes.space_location
  return world and place and place[world].solar_power_in_space < place[storage.world or "nauvis"].solar_power_in_space
end
-- Have all the inner planets sent packs? Then the ships get more panels: rockets have time, and from now on nothing counts like the flights between Gleba and home.
function X.bright(st)
  if st.cfg.ship_panels == false or not st.trips then return false end
  local n = 0
  for _, t in ipairs(st.trips) do if t.world ~= "aquilo" and t.step ~= "dead" then n = n + 1; if not t.first then return false end end end
  return n > 0
end
-- The first ship is the smallest that flies. Once the first colony has its silo the rockets have time, and it grows: more turrets, more panels.
-- What it lacks then comes up with the loads it flies anyway, and it keeps flying meanwhile.
local function grow(st)
  local s = st.ship
  if s.growing then
    if S.tend(s.p, s.ents) == 0 and not next(S.missing(s.p)) then s.growing = nil; E.log{event = "ship", step = "grown"} end
    return
  end
  if s.polar or where(st) ~= (storage.world or "nauvis") then return end
  local sunny = s.big and not s.sunny and X.bright(st)
  if s.big and not sunny then return end
  local first
  -- (From the first landing on. It waited for the silo out there, and took 193,000 ticks for 99 pieces: the kit for Gleba was aboard, and he rode up the moment the last of them stood.)
  for _, t in ipairs(st.trips) do first = first or t.first or t.col and (t.col.landed or t.col.silo and t.col.silo.valid); if t.step ~= "run" and t.step ~= "find" and t.step ~= "dead" then return end end
  if not first and not (st.trips[1] and st.trips[1].step == "find" and dim(st.trips[1].world)) then return end
  s.big, s.growing, s.sunny = true, game.tick, sunny or nil
  local small = {}
  for _, e in ipairs(s.ents) do small[e.n .. e.x .. "," .. e.y] = e end
  s.ents, s.tiles = Ship.plan(true, s.hauler, sunny); S.solid(s.tiles)
  for i, e in ipairs(s.ents) do local q = small[e.n .. e.x .. "," .. e.y]; if q then s.ents[i] = q else e.later = true end end
  E.log{event = "ship", step = "grows", pieces = S.lay(s.p, s.ents, s.tiles)}
  if not first then s.step = "build" end  -- resumed small ship with a dim opener
end
local function ship(st)
  local s = st.ship
  -- The labs take a while to find out about thrusters. Meanwhile the mall makes everything else the freighter is built of, first of all three hundred tiles.
  -- (from the moment the first platform has its cargo: five hundred tiles take ten thousand plates of steel, and those lay idle until white science landed.
  -- A step of its own, after military science and before everything that was put off.)
  if not s and st.hand and not st.ship_parts and st.orbit and (st.orbit.step == "build" or st.orbit.step == "run") and K.locked("thruster") then
    local ents, tiles = Ship.plan(dim(st.cfg.planets[1]), true); S.solid(tiles)
    local list, n = S.bill(ents), 0
    for _, t in pairs(tiles) do if t[1] < -5 or t[1] > 4 or t[2] < -5 or t[2] > 4 then n = n + 1 end end
    list["space-platform-foundation"], list["space-platform-starter-pack"] = n, 1
    local names = {}
    st.last = (st.last or 0) + 1
    st.stage, st.aside = st.last, {}
    for item in pairs(list) do if not K.locked(item) then names[#names + 1] = item end end
    -- (the pack its hub comes in goes up first, and the tiles last)
    local rank = {["space-platform-starter-pack"] = 0, ["space-platform-foundation"] = 2}
    table.sort(names, function(a, b) local p, q = rank[a] or 1, rank[b] or 1; if p ~= q then return p < q end return a < b end)
    st.ship_parts = {}
    for _, item in ipairs(names) do
      local q = list[item]
      st.ship_parts[item] = q
      while q > 0 do local k = min(q, 25); E.add(st, {kind = "cargo", own = "ship", ents = {}, extra = {[item] = k}, keep = {[item] = k}}); q = q - k end
    end
    st.stage = nil
    E.log{event = "ship", step = "parts", tiles = n}
  end
  if not s then
    -- (as soon as white packs come: its tiles need no thruster, and the way to a planet is studied meanwhile)
    if not (st.miles.space or st.cfg.bench == "planets") or st.orbit and not st.orbit.up then return end
    s = {step = "pack", hauler = true, big = dim(st.cfg.planets[1])}; st.ship = s
    s.ents, s.tiles = Ship.plan(s.big, true); S.solid(s.tiles)
    if not st.ship_parts then E.add(st, {kind = "cargo", first = true, ents = {}, extra = {["space-platform-starter-pack"] = 1}, keep = {["space-platform-starter-pack"] = 1}}) end
    E.log{event = "ship", step = "drawn", ents = #s.ents}
  elseif s.step == "pack" then
    if (st.stock_seen["space-platform-starter-pack"] or 0) < 1 then
      local has
      for i, id in ipairs(st.queue) do
        local u = st.units[id]
        if u.bom and u.bom["space-platform-starter-pack"] then
          u.first, has = true, true
          if i > 1 then table.remove(st.queue, i); table.insert(st.queue, 1, id) end
          E.reorder(st)
          break
        end
      end
      if not has then for _, id in ipairs(st.active) do if st.units[id].bom and st.units[id].bom["space-platform-starter-pack"] then has = true end end end
      if not has then
        local u = E.add(st, {kind = "cargo", own = "ship", first = true, ents = {}, extra = {["space-platform-starter-pack"] = 1}, keep = {["space-platform-starter-pack"] = 1}})
        table.remove(st.queue); table.insert(st.queue, 1, u.id); E.reorder(st)
      end
      return
    end
    s.p = E.force().create_space_platform{name = "Freighter", planet = storage.world or "nauvis", starter_pack = "space-platform-starter-pack"}
    s.step = "starter"
  elseif s.step == "starter" then
    if not (s.p.valid and s.p.hub) then return end
    S.lay(s.p, s.ents, s.tiles)
    s.p.hub.request_missing_construction_materials = false
    -- What was made ahead is there for the taking now, and the rockets ask for the rest themselves. (What was still laid aside after this belonged to nobody:
    -- three hundred and fifty tiles lay in their chest while the mall made as many new ones.)
    st.aside = nil
    local q = {}
    for _, id in ipairs(st.queue) do local u = st.units[id]; if u.own == "ship" then u.done = game.tick else q[#q + 1] = id end end
    st.queue = q; E.reorder(st)
    s.step = "build"
    E.log{event = "ship", step = "hub"}
  elseif s.step == "build" then
    local open = S.tend(s.p, s.ents)
    local want = S.missing(s.p)
    if open == 0 and not next(want) then s.step = "ready"; E.log{event = "ship", step = "built"}; return end
    local send, locked = {}, {}
    for n, q in pairs(want) do if K.locked(n) then locked[n] = q else send[n] = q end end
    if next(locked) then
      st.asleep, s.locked_seen = st.asleep or {}, s.locked_seen or {}
      for n in pairs(locked) do st.asleep[n], s.locked_seen[n] = true, true end
    end
    -- Newly unlocked ship parts (e.g. thruster, gun-turret) queue immediately instead of waiting for earlier rockets to finish.
    local fresh
    if s.locked_seen and pending(st) > 0 then
      for n in pairs(s.locked_seen) do if send[n] then fresh = fresh or {}; fresh[n] = send[n]; s.locked_seen[n] = nil end end
    end
    if fresh then
      local list = pack(fresh)
      local kit = top_up(st, list, want, fresh)
      s.rockets = (s.rockets or 0) + queue_rockets(st, list)
      if kit > 0 then E.log{event = "ship", step = "kit", items = kit, rockets = #list} end
    elseif next(send) and pending(st) == 0 and game.tick > (s.sent or -1e9) + 3600 then
      s.sent = game.tick
      if s.locked_seen then for n in pairs(send) do s.locked_seen[n] = nil end end
      -- a few magazines until its own machines have made some
      if not s.first and not K.locked(Ship.AMMO) then s.first = true; send[Ship.AMMO] = 60 end
      local list = pack(send)
      local kit = top_up(st, list, want, send)
      s.rockets = (s.rockets or 0) + queue_rockets(st, list)
      if kit > 0 then E.log{event = "ship", step = "kit", items = kit, rockets = #list} end
    elseif not next(send) and pending(st) == 0 then
      preload(st, want, true)
    end
  end
end

---------------------------------------------------------------- the packs at home
-- Whatever the hub brings goes down to the pad near the labs.
-- (a whole rocket of each: with four hundred the rest stayed in the hold of the ship, and Gleba's packs rotted there on the way to the next planet)
X.PAD_PACKS = 1000
local COLD_ROOM = 4000
local function import(st)
  if not (st.pad and st.pad.valid) or st.pad_outer then return end
  -- and from there to the labs, on lanes that were kept free
  local d = st.D2 and st.D2.pad
  if d then
    local out = false
    for _, t in ipairs(st.trips) do out = out or t.col and t.col.landed end
    if not out then return end
    if d.third then E.emit(st, "outer-belt", d.third, {nowire = true, size = 40}) end
    E.emit(st, "outer", B.pad_outer(d.F, d.third))
  end
  local point = st.pad.get_requester_point()
  local sec = point.sections[1] or point.add_section()
  for i, n in ipairs(X.PACKS) do sec.set_slot(1 + i, {value = {type = "item", name = n, quality = "normal"}, min = X.PAD_PACKS, import_from = storage.world or "nauvis"}) end
  st.pad_outer = true
end
local LATE_PACKS = {["electromagnetic-science-pack"] = 100, ["cryogenic-science-pack"] = 100}
local function import_late(st)
  if st.lab_outer or not st.pad_outer or K.locked("requester-chest") then return end
  local labs = st.designs and st.designs[1] and st.designs[1].labs or st.D and st.D.labs
  if not labs or #labs == 0 then st.lab_outer = true; return end
  if st.pad and st.pad.valid then E.cover(st, st.pad.position.x, st.pad.position.y, 23) end
  local placed = 0
  for _, l in ipairs(labs) do
    if l.row and l.row.joint and l.row.joint.A then
      local e = B.lab_outer(l.F, l.cells, LATE_PACKS)
      E.cover(st, e[1].x, e[1].y, 23)
      E.emit(st, "outer-lab", e)
      placed = placed + 1
    end
  end
  st.lab_outer = true
  if placed > 0 then E.log{event = "outer_lab", rows = placed} end
end
X.PACKS = {"metallurgic-science-pack", "agricultural-science-pack", "electromagnetic-science-pack", "cryogenic-science-pack"}
-- What the labs get of them is what the freighter brings: the factory at home is not to blame when it is little.
X.OUTER = {["metallurgic-science-pack"] = 0.1, ["agricultural-science-pack"] = 0.1, ["electromagnetic-science-pack"] = 0.1, ["cryogenic-science-pack"] = 0.1}
-- Agricultural packs can spoil on either export belt. Detect the actual feed on old and new drawings.
local function drain(st)
  local d = st.D2 and st.D2.pad
  if not (d and d.third) then return end
  for _, lab in ipairs(st.designs[1].labs) do
    if not lab.drain then
      for k = 1, 2 do
        local x, y = lab.F:tile(B.row_len(lab.cells), 2 + k)
        local belt = E.surface().find_entities_filtered{position = {x + 0.5, y + 0.5}, type = "transport-belt", limit = 1}[1]
        if belt and belt.get_item_count("spoilage") > 0 then
          E.emit(st, "lab-drain", B.lab_drain(lab.F, lab.cells, k))
          lab.drain = k
          E.log{event = "drain", lane = k, at = {x, y}}
          break
        end
      end
    end
  end
end
-- Kinds that have reached a lab: from then on technologies that take them can be studied.
local function arrive(st)
  drain(st)
  -- (what nobody asked the pad for, and what rots in it, goes to the chests of the robots. A pad's own `logistic_network` is nil.)
  local point = st.pad_outer and st.pad and st.pad.valid and st.pad.get_requester_point()
  if point and not point.trash_not_requested and C.can_clear(st.pad.surface.find_logistic_network_by_position(st.pad.position, st.pad.force)) then point.trash_not_requested = true; E.log{event = "pad", step = "clears itself"} end
  if point and not st.cold_room and (st.received and st.received["cryogenic-science-pack"] or 0) > 0 then
    -- (it asks for a thousand of each kind; the rest of a bigger load would fly back to where it was made)
    for _, sec in pairs(point.sections) do for i, q in pairs(sec.filters) do if q.value and q.value.name == "cryogenic-science-pack" then
      q.min = COLD_ROOM; sec.set_slot(i, q); st.cold_room = true
    end end end
  end
  st.outer, st.outer_in = X.OUTER, st.outer_in or {}
  for n in pairs(X.OUTER) do if not st.outer_in[n] then
    for _, l in pairs(E.surface().find_entities_filtered{name = {"lab", "biolab"}}) do if l.get_item_count(n) > 0 then st.outer_in[n] = game.tick; E.log{event = "milestone", name = n}; break end end
  end end
end

-- What the hub asks of the ground below, beside its own needs.
-- (a silo works through the slots from the first to the last: `ahead` holds what has to be loaded before everything else)
-- Of what is asked of home, the kinds that lie there for a whole rocket (or for all that is missing): those go first. nil when that is all or none of them.
-- (A finished rocket stood for fifty thousand ticks with ninety electric engines in it and waited for ten more, beside two thousand slabs of concrete and a thousand plates of steel that were
-- on the same list. What is short is asked for as soon as the rest is up: a list nothing comes of is written anew.)
-- (`share`: how much of that is enough. For the kit of the next planet a third: 1,100 plates of steel, 51 poles, ten roboports and twenty robots never lay there all at once, as the mall takes of them all the time. In
-- 150,000 ticks not one came up, and he stood on Gleba without them for a hundred thousand.)
function X.ready_first(list, held, stock, per_rocket, share)
  local ready, some, short = {}, false, false
  for n, q in pairs(list) do
    local miss = q - held(n)
    if miss <= 0 then ready[n] = true
    elseif stock(n) >= max(1, ceil((share or 1) * min(miss, per_rocket(n)))) then ready[n], some = true, true
    else short = true end
  end
  return some and short and ready or nil
end
-- What robots can take of an item: the count of a whole network has more in it.
function X.supply(net, n)
  if not net.get_supply_counts then return net.get_item_count(n) end
  local q = net.get_supply_counts(n)
  return (q.storage or 0) + (q["passive-provider"] or 0) + (q["active-provider"] or 0)
end
local function rows(sec, list, from, least, ahead, st)
  local names, i = {}, 0
  for n in pairs(list) do names[#names + 1] = n end
  -- (explosives before anything: a silo sends five hundred of them at once, ten slots, and behind the cargo there was no room for them. The ship waited for its rockets for 325,000 ticks)
  local function rank(n) return n == "explosives" and -1 or n == "firearm-magazine" and st and st.ship and st.ship.edge and 3 or ahead and ahead[n] and 0 or n == "iron-plate" and 1 or 2 end   -- (plates are magazines, and those take long: next after what the colony waits for)
  table.sort(names, function(a, b) local p, q = rank(a), rank(b); if p ~= q then return p < q end return a < b end)
  -- (a rocket begins only when all of its smallest load lies where robots see it. Home keeps some five hundred plates there and was asked for a thousand at a time: they never came)
  local net = st.silo and st.silo.valid and st.silo.surface.find_logistic_network_by_position(st.silo.position, st.silo.force)
  -- (What rockets are made of lies in the chests beside the silos as well, and the network counts those: nobody takes anything out of them. By that count 484 structures were ready, the silos waited for the first
  -- hundred and fifty, and four hundred superconductors behind them on the list stayed on the ground for 190,000 ticks. What is free counts.)
  -- (For those three only. What lies in the landing pad is in none of the engine's four kinds: by this count home had no superconductors, 680 lay in the pad, and the ship left without the 460 on its list.)
  local function free_of(n) return net and (PART[n] and X.supply(net, n) or net.get_item_count(n)) or 0 end
  if net and not least and from == (storage.world or "nauvis") and st.cfg and st.cfg.ready_first ~= false then
    local ready = X.ready_first(list, function(n) return holds(st, n) end, free_of, function(n)
      -- (explosives are never there by the five hundred: a hundred of them fly with whatever else is on the list)
      return n == "explosives" and 100 or max(1, floor(LIFT / prototypes.item[n].weight))
    end, st.ship and st.ship.hop and 0.3 or nil)
    if ready then local some = {}; for _, n in ipairs(names) do if ready[n] then some[#some + 1] = n end end; names = some end
  end
  for _, n in ipairs(names) do
    i = i + 1
    local miss = max(1, list[n] - holds(st, n))
    local there = free_of(n)
    -- (never for what rockets are made of. One to seven processing units flew at a time, for fifty each, and a colony waited eight hundred thousand ticks for two hundred and forty-seven)
    if there > 0 then miss = min(miss, max(PART[n] and WORTH or 1, floor(0.8 * there))) end
    if st.cfg and st.cfg.export_kit and from == (storage.world or "nauvis") and not least then
      -- The engine will not start an automatic delivery whose minimum
      -- exceeds the free hub slots. Accept a partial load in a crowded hub.
      local size = prototypes.item[n].stack_size
      local free = hub(st).get_inventory(HUB).count_empty_stacks()
      miss = min(miss, max(1, free * size + (-holds(st, n)) % size))
    end
    sec.set_slot(i, {value = {type = "item", name = n, quality = "normal"}, min = list[n], minimum_delivery_count = type(least) == "table" and least[n] or type(least) == "number" and least or min(miss, max(1, floor(LIFT / prototypes.item[n].weight))), import_from = from})
  end
  return i
end
local AUTO = true
-- Toggling hub.request_missing_construction_materials inserts/removes an automatic non-manual section at index 1,
-- shifting every manual section index by 1. Keying by 1-based manual section ordinal keeps separate out/back sections stable.
local function manual_section(point, ordinal)
  local k = 0
  for _, sec in ipairs(point.sections or {}) do
    if sec.is_manual ~= false then
      k = k + 1
      if k == ordinal then return sec end
    end
  end
end
local function orders(st, s, list, from, least, ahead)
  local point = hub(st).get_requester_point()
  local sec = s.m_section and manual_section(point, s.m_section)
  if not sec then
    sec = point.add_section()
    local k = 0
    for _, x in ipairs(point.sections or {}) do if x.is_manual ~= false then k = k + 1 end end
    s.m_section = k > 0 and k or sec.index
  end
  for k = 1, s.slots or 0 do sec.clear_slot(k) end
  s.slots = rows(sec, list, from, least, ahead, st)
end

-- Does the first colony still wait for its silo? Its three hundred processing units and the structures of its rocket are what utility packs are made of too, and nothing on the way there
-- studies with those. (The row for them came up while the engineer stood on Vulcanus with everything built but the silo, and took every other processing unit.)
X.PATIENT = 2400000
function X.first_silo(st)
  if not st.cfg.utility_late or not st.cfg.planets or not st.cfg.planets[1] or game.tick - (st.t0 or 0) > X.PATIENT then return false end
  -- (`2`: until the second colony has its engineer. Two thousand packs lay full on the belt by then, and nothing took any before Gleba's came: chips and structures of twenty rockets, while the kit
  -- for Fulgora took twenty-two and waited for both.)
  local second = st.cfg.utility_late == 2 and st.cfg.planets[2]
  local t = st.trips and st.trips[second and 2 or 1]
  if second then return not (t and t.col and t.col.landed) end
  return not (t and t.col and t.col.silo and t.col.silo.valid)
end
-- The labs stand without this pack, it lies ready and so does the rocket for it: the ship leaves with what is aboard. (Labs that wait for nothing else, and three urgent flights stood at home for forty
-- thousand ticks each with ammunition and fuel, for forty-eight blue chips of which home had none. Packs from Gleba lose their worth meanwhile: of 4,270 the last study got 2,500.)
function X.hurry(s, t)
  local silo = t and t.col and t.col.silo
  return s.urgent_pack ~= nil and s.pick ~= s.route and silo and silo.valid and (silo.rocket_silo_status == defines.rocket_silo_status.rocket_ready or (silo.rocket_parts or 0) >= 50) or false
end
-- What this load still lacks of the parts for the rocket of an engineer who waits beside his silo, nil when nothing.
function X.ride_lacks(col, load, held)
  if not (col and col.silo and col.silo.valid and (col.silo.rocket_parts or 0) < 50 and col.hand and not col.hand.away) then return nil end
  local out
  for n in pairs(PART) do if (held[n] or 0) < min(50, load[n] or 0) then out = out or {}; out[n] = true end end
  return out
end
-- Is all that this load still lacks made at home by the handful while the ship waits for it? What the next pieces in line or the silo need (`must`) is worth the wait, and so is whatever lies
-- ready. (Seventy-four better modules for Fulgora kept the only supply ship at home for seventy thousand ticks, three times in one game, while packs lay ready on two planets.)
X.SCRAPS = 9000
function X.scraps(load, held, stock, must)
  local some = false
  for n, q in pairs(load) do
    local d = q - (held[n] or 0)
    if d > 0 then
      if (must[n] or 0) > (held[n] or 0) or (stock[n] or 0) >= d then return false end
      some = true
    end
  end
  return some
end
-- Has a rocket stood here half loaded for two minutes and more, with nothing in it but what this ship asked for, while the one after it is finished already? (Four chests, a few pipes and one arm lay
-- in one for sixty thousand ticks, as three machines the same list asked for had yet to be made. Fuel, steel and chips for the whole silo of a colony lay ready beside it.)
X.STALL = 7200
function X.stalled(st, s, held, silo, k)
  silo, k = silo or st.silo, k or "box"
  if silo.rocket_silo_status ~= defines.rocket_silo_status.rocket_ready then s[k] = nil; return false end
  local some = false
  for _, i in pairs(silo.get_inventory(defines.inventory.rocket_silo_rocket).get_contents()) do
    if (s.all[i.name] or 0) <= (held[i.name] or 0) then s[k] = nil; return false end
    some = true
  end
  if not some then s[k] = nil; return false end
  s[k] = s[k] or game.tick
  return game.tick - s[k] > X.STALL and (silo.rocket_parts or 0) >= 50 and (st.stock_seen["processing-unit"] or 0) >= 100
end
-- Are robots on their way to the silo? Orders written anew send every one of them back to the stores with what it carries.
function X.fed(silo)
  local point = silo.get_requester_point and silo.get_requester_point()
  for _, q in pairs(point and point.targeted_items_deliver or {}) do if q.count > 0 then return true end end
  return false
end
-- The silo of the two that holds such a rocket.
function X.half(st, s, held)
  for i, silo in ipairs(X.silos(st)) do if X.stalled(st, s, held, silo, i == 2 and "box_two" or nil) then return silo end end
end
local function any(st, f) for _, silo in ipairs(X.silos(st)) do if f(silo) then return true end end return false end
-- Is this cargo of a waiting rocket something the ship ordered and still lacks, and all of that?
function X.ours(asked, held, count) local left = (asked or 0) - (held or 0); return left > 0 and count >= left end
-- A rocket for the ship to Aquilo that holds the same for half a minute goes up as it is, if it holds anything the ship still lacks. The engine fills it for the order of the moment: with a hundred and
-- twenty-nine chips and plates in it the second silo stood for fifty thousand ticks before a hundred and ten plates of holmium that home did not have, and the third loaded and unloaded a thousand plates of
-- iron for thirty thousand. (Of 170,000 ticks that the ship lay over home on every round.) Robots on their way to it do not count: three plates were always coming. Next to nothing waits
-- five times as long: one went up with a single cell of fuel.
X.QUIET = 1800
-- Is any rocket being filled?
function X.loading(st)
  for _, silo in ipairs(st.silos or X.silos(st)) do
    if silo.valid and (X.fed(silo) or silo.rocket_silo_status == defines.rocket_silo_status.rocket_ready and not silo.get_inventory(defines.inventory.rocket_silo_rocket).is_empty()) then return true end
  end
  return false
end
-- (`small`: how many times as long next to nothing waits. Also: does any of them hold something of this ship's?)
function X.unstick(st, s, held, small)
  local h, sent, holding = hub(st), false, false
  s.quiet = s.quiet or {}
  for i, silo in ipairs(st.silos or X.silos(st)) do
    local pod = silo.valid and silo.rocket_silo_status == defines.rocket_silo_status.rocket_ready and silo.get_inventory(defines.inventory.rocket_silo_rocket)
    local sig, lacks, own, mass, few = nil, false, true, 0, 1
    for _, c in pairs(pod and pod.get_contents() or {}) do
      -- (one or two cells for the reactor, as they come from the centrifuge, are heavy and a rocket each: ten of those in 300,000 ticks burned a fifth of all the fuel there was)
      few = not sig and c.name == "uranium-fuel-cell" and c.count < 10 and 10 or 1
      sig = (sig or "") .. c.name .. c.count .. ";"
      own, mass = own and s.all[c.name] ~= nil, mass + c.count * prototypes.item[c.name].weight
      lacks = lacks or (s.all[c.name] or 0) > (held[c.name] or 0)
    end
    local q = s.quiet[i]
    holding = holding or sig ~= nil and own and lacks
    if not sig or not q or q[1] ~= sig then s.quiet[i] = sig and {sig, game.tick} or nil
    elseif own and lacks and game.tick - q[2] >= (mass >= LIFT / 10 and few or small or 5) * X.QUIET and h.get_inventory(HUB).count_empty_stacks() >= 5 then
      if silo.launch_rocket({type = defines.cargo_destination.station, station = h}) then
        s.quiet[i], s.shot, sent = nil, game.tick, true
        E.log{event = "ship", step = "sends", what = "as it is", silo = i, load = sig}
      end
    end
  end
  return sent, holding
end
X.Yard = PolarYard
X.orders, X.holds, X.where, X.fly = orders, holds, where, fly   -- (for the liner and the last journey)

---------------------------------------------------------------- one planet after the other
local TECH = DISCOVERY
local step = {}
-- Out of the pod on other ground. A hub does not let go of a character without a player, so the pod comes down empty and the engineer stands where it
-- landed, with the empty pockets it left with and the armor it wore.
local function step_out(st, world, x, y)
  local h, s = st.hand, game.surfaces[world]
  local c = s.create_entity{name = "character", position = s.find_non_colliding_position("character", {x, y}, 30, 0.5), force = E.force()}
  Hand.dress(h.c, c)
  h.c.destroy()
  h.c = c
end
-- drawn as soon as the labs have found the planet
-- Home must run without its engineer: robots feed the mall, which takes requester chests.
local function minds_itself(st)
  if not st.hand then return true end
  if K.locked("requester-chest") then return false end
  for _, p in pairs(st.pairs) do if p.req and p.req.valid and p.req.name ~= "requester-chest" then return false end end
  return true
end
-- What of the hold is for the colony. (Its pad takes all the cells it asks for, and the ship's own dozen would go with them: it would fly home on a cold reactor. Twenty are
-- ordered for it, as it burns some while the kit comes up: two rockets went up for the last few.)
local function cargo(st, n, own)
  return max(0, holds(st, n) - (st.ship.polar and n == "uranium-fuel-cell" and not (st.cfg and st.cfg.polar_solar) and (own or 12) or 0))
end
-- Use the same stock and lending rules as the director when deciding
-- which loads can actually be collected. Never spend the liner's home order.
local function freight_stock(st, want, tracked)
  local free = {}
  for n, q in pairs(want) do
    -- E.track includes the open load in ghosted on the planning pass
    -- after admission. Credit only its own remaining claim, once.
    local other = max(0, (st.ghosted and st.ghosted[n] or 0) - (tracked and q or 0))
    free[n] = max(0, (st.stock_seen[n] or 0) - other - (st.pending and st.pending[n] or 0)
      - (st.reserved and st.reserved[n] or 0) - (st.aside and st.aside[n] or 0))
  end
  local _, lent = Liner.reserve(st, free)
  Liner.borrow(lent, free, want)
  return free
end
-- Do not fill the last few slots of a ready rocket with a part still
-- in production. Keep the outstanding order intact for the mall.
local function kit_freight(st, want, core)
  local free, ready, later = freight_stock(st, want), {}, {}
  for n, q in pairs(want) do
    if (free[n] or 0) >= q then ready[n] = q else later[n] = q end
  end
  local count = next(later) and X.freight(st, later, core, free) or 0
  if next(ready) then count = count + X.freight(st, ready, core) end
  return count
end
local function growing_for_trip(s, world)
  return s.growing and game.tick - s.growing <= 150000 and dim(world)
end
-- What the base on Aquilo asks for first once it stands, as far as home has it and the hold has room. (Three landings had 23 to 26 slots free, and it stood waiting for just these: they came with the second flight, and the
-- first pack 200,000 to 250,000 ticks after the engineer.) It counts as what nobody waits for.
X.AHEAD = {{"holmium-plate", 520}, {"speed-module-2", 21}, {"concrete", 100}, {"processing-unit", 120}, {"solid-fuel", 80}, {"productivity-module-2", 6}, {"low-density-structure", 50}, {"rocket-fuel", 50}}
X.SPACE = 4   -- slots that stay empty all the same
function X.ahead(st, t)
  if st.cfg.kit_ahead == false or not t.whole and t.part ~= #t.col.queue then return end
  local room = hub(st).get_inventory(HUB).count_empty_stacks() - X.SPACE
  local function slots(n, q) return ceil(q / prototypes.item[n].stack_size) end
  for n, q in pairs(t.kit) do room = room - max(0, slots(n, q) - slots(n, holds(st, n))) end
  t.extra = t.extra or {}
  for _, v in ipairs(X.AHEAD) do
    local n, had = v[1], t.kit[v[1]] or 0
    -- (what home has over the kit itself)
    local q = min(v[2], max(0, (st.stock_seen[n] or 0) - max(0, had - holds(st, n))))
    local need = slots(n, had + q) - slots(n, had)
    if q > 0 and need <= room then t.kit[n] = had + q; t.extra[n] = (t.extra[n] or 0) + q; room = room - need end
  end
end
-- What fills whole rockets of one kind goes up by robots, from every silo but the first, while the engineer loads the mixed rest there. (Forty-four loads to Aquilo by hand took 184,000 ticks beside 1,500 chips, 2,900
-- structures and 2,800 cans of fuel, with a finished rocket standing empty for more than half of the time.) Takes them off `all`, returns how many rockets that is.
function X.bulk(st, t, all)
  local s, n_rockets, list = st.ship, 0, {}
  if st.cfg.kit_bulk == false or not s.polar or not PolarYard.rich(st) or not X.silos(st)[2] then return 0 end
  local free = freight_stock(st, all)
  for n, q in pairs(all) do
    local item = prototypes.item[n]
    local per = min(floor(LIFT / item.weight + 1e-6), SLOTS * item.stack_size)
    local k = per > 0 and floor(min(q, free[n] or 0) / per) or 0
    if k > 0 and n ~= "uranium-fuel-cell" and n ~= "cargo-landing-pad" then
      list[n] = holds(st, n) + k * per
      all[n] = q > k * per and q - k * per or nil
      n_rockets = n_rockets + k
    end
  end
  if n_rockets == 0 then return 0 end
  s.bulk, s.bulk_n, s.bulk_t = list, nil, game.tick
  orders(st, s, list, storage.world or "nauvis")
  E.log{event = "ship", step = "bulk", rockets = n_rockets, list = list}
  return n_rockets
end
-- Is any of it still to come? (Nothing for five minutes: what is missing is left to the hands.)
local function bulk_open(st)
  local s = st.ship
  if not s.bulk then return false end
  local open, sum = false, 0
  for n, q in pairs(s.bulk) do local h = holds(st, n); open = open or h < q; sum = sum + min(h, q) end
  if sum ~= s.bulk_n then s.bulk_n, s.bulk_t = sum, game.tick end
  if open and game.tick - s.bulk_t < 18000 then return true end
  orders(st, s, {}, storage.world or "nauvis")
  E.log{event = "ship", step = "bulk", open = open}
  s.bulk = nil
  return false
end
function step.find(st, t)
  if not E.force().technologies[TECH[t.world]].researched or st.ship.step ~= "ready" then return end
  if st.hand and st.hand.away then return end
  -- A supply flight owns the hauler until it returns. Its departure order can
  -- precede the change of location, and its destination can still be set on arrival.
  local s, at = st.ship, where(st)
  if at ~= (storage.world or "nauvis") or s.to and s.to ~= at then return end
  if t.world == "aquilo" and (s.to or s.growing or pending(st) > 0) then return end
  -- A dim planet needs the larger hull. Once drawn, its parts can ride with
  -- the colony kit instead of sending the hauler on another supply round.
  if dim(t.world) and (not s.big or not s.hauler and growing_for_trip(s, t.world)) then return end
  if t.world == "aquilo" and not s.polar then
    local world, item, missing = Exports.gap(st, holds)
    if world then
      if t.waiting_for ~= item then
        E.log{event = "refit_wait", from = world, item = item, missing = missing}
        t.waiting_for = item
      end
      return -- stay in find so line() can still collect the missing supplies
    end
    t.waiting_for = nil
    -- (before its bays go, with all that lies in them)
    if s.slots ~= 0 then orders(st, s, {}, at) end
    -- If a dedicated Polar hull was built in orbit during Aquilo research, swap straight to it instead of spending 400k+ ticks refitting the Hauler.
    local promoted = PolarYard.promote(st, X)
    if promoted == "wait" then return
    elseif promoted == "commission" then t.step = "commission"; return
    elseif promoted == "ready" then return end
    if (s.tidied or 0) + 1200 > game.tick then return end
    s.tidied = game.tick
    if X.tidy(st) then return end
    if Polar.refit(s, not st.cfg.polar_solar) then t.step = "commission" end
    return
  end
  t.arm_t = t.arm_t or game.tick
  -- (what lies there as plates counts: the ship works them up while the kit is still on the ground)
  -- (the kit brings another thousand plates, and loading it takes longer than working these up)
  -- (two rockets of plates are five hundred, and a hundred of those go into the turrets and onto their belts)
  -- (the hauler has room for both, and its plates went up first)
  if not s.hauler and holds(st, Ship.AMMO) + holds(st, "iron-plate") / 4 < 380 and game.tick - t.arm_t < 60000 then
    -- (robots bring them one by one; an engineer has room for two rockets' worth)
    if st.hand and not st.hand.away then if not t.plates then t.plates = true; X.freight(st, {["iron-plate"] = 2000}) end
    elseif at and (s.slots or 0) == 0 then orders(st, s, {["iron-plate"] = 2000}, at) end
    return
  end
  if s.slots ~= 0 then orders(st, s, {}, at) end
  t.col = t.col or C.new(st, t.world)
  if not t.col then t.step = "dead"; return end
  if s.hauler and game.tick - (s.sent or -1e9) < 2400 then return end   -- (what is in the air is on nobody's list)
  if s.polar and X.tidy(st) then return end
  -- Select the core from the same units that actually fit this hold.
  local kit, part, _, core, extra = Manifest.kit(C, t.col, cap(st))
  t.kit, t.part, t.core, t.extra = kit, part, core, extra
  -- (Of the cells for its reactor the last twenty are for later: with fifty-eight of sixty aboard he stood at home from 3,042,000 to 3,084,000 ticks.)
  if s.polar then t.extra = t.extra or {}; t.extra["uranium-fuel-cell"] = max(t.extra["uranium-fuel-cell"] or 0, 20); X.ahead(st, t) end
  -- spare parts for the freighter come on top
  local all, way = {}, on_way(st)
  for n, q in pairs(t.kit) do local d = q - cargo(st, n, Polar.stores[n]) - (way[n] or 0); if d > 0 then all[n] = d end end
  for n, q in pairs(spare(st)) do all[n] = (all[n] or 0) + max(0, q - holds(st, n)) end
  -- (and plates for the magazines of both ways, only up to actual deficit so the ship never ships a ton of plates just to dump them for room)
  if not s.polar then
    local plate_need = max(0, ceil(4 * (X.OUT + 200 - holds(st, Ship.AMMO)) - holds(st, "iron-plate") - (way["iron-plate"] or 0)))
    if plate_need > 0 then all["iron-plate"] = (all["iron-plate"] or 0) + plate_need end
  end
  if not st.ship.sped and not K.locked("speed-module") then all["speed-module"] = max(0, 2 - holds(st, "speed-module")) end
  if st.ship.mix then st.ship.mix = {}; mix(st) end
  if growing_for_trip(s, t.world) then
    for n, q in pairs(ship_ghosts(s.p)) do
      local needed = (t.kit[n] or 0) + q - holds(st, n) - (way[n] or 0)
      if needed > 0 then all[n] = max(all[n] or 0, needed) end
    end
  end
  local bulk = X.bulk(st, t, all)
  t.rockets = (s.hauler and kit_freight(st, all, t.core) or X.freight(st, all)) + bulk
  t.step, t.kit_t, t.whole = "kit", game.tick, s.hauler and t.part == #t.col.queue or nil
  E.log{event = "trip", world = t.world, step = "kit", rockets = t.rockets, pieces = {t.part, #t.col.queue}, kit = t.kit}
end
-- On the way back: the line picks the engineer up, and over home a pod goes down.
function step.fetch(st, t)
  if not st.ship.aboard or where(st) ~= (storage.world or "nauvis") or st.ship.to and st.ship.to ~= where(st) then return end
  local pod = hub(st).create_cargo_pod()
  if not pod then return end
  -- open ground: a pod crushes what it lands on
  local at = E.surface().find_non_colliding_position("rocket-silo", st.silo.position, 200, 2)
  t.pod = pod
  pod.cargo_pod_destination = {type = defines.cargo_destination.surface, surface = storage.world or "nauvis", position = at, land_at_exact_position = true}
  st.ship.aboard, st.ship.pick, t.step = nil, nil, "down"
end
function step.down(st, t)
  if not t.down then return end
  step_out(st, storage.world or "nauvis", t.down.x, t.down.y)
  local h = st.hand
  t.down, h.away = nil, nil
  for _, k in ipairs{"goal", "final", "path", "dig", "dig_e", "flee", "asked", "lost", "idle", "slip"} do h[k] = nil end
  h.todo, h.sites, h.cool = {}, {}, 0
  t.step, st.transfer = "find", nil
  st.standing = {{"barrel", 4}, {"iron-stick", 64}}
  E.log{event = "trip", world = t.world, step = "is home"}
end
-- After one quiet interval isolate missing assembly inputs from ready
-- cargo. After four without a smaller shortfall, let resupply take over.
local REPACK = 15000
X.DEAD = 12000
local function repack(st, t, expired)
  local want, core = on_way(st), t.core or t.kit
  local free, go_, stay, short = freight_stock(st, want), {}, {}, false
  for n, q in pairs(want) do
    local k = min(q, free[n] or 0)
    if k > 0 then go_[n] = k end
    if q > k then
      short = true
      local need = min(q - k, max(0, (core[n] or 0) - holds(st, n) - k))
      if need > 0 then stay[n] = need end
    end
  end
  t.packed = game.tick
  if not expired and not short then return end
  local leave = (expired or st.ship.hauler and not next(go_) and not next(stay)) and X.may_go(st)
  if not leave and not next(go_) then return end
  local keep = {}
  for _, id in ipairs(st.queue) do local u = st.units[id]; if u.kind == "freight" then u.done = game.tick else keep[#keep + 1] = id end end
  st.queue = keep; E.reorder(st)
  if leave then
    E.log{event = "trip", world = t.world, step = "goes without", lack = want}
  else
    if next(stay) then X.freight(st, stay) end
    X.freight(st, go_, core) -- the later order goes to the front
    E.log{event = "trip", world = t.world, step = "repacks", go = go_, stay = stay}
  end
  -- A rocket may also carry ship spares. Only defer the part of the
  -- colony order that really was cut, and keep lost core cargo on the bill.
  for n, q in pairs(t.kit) do
    local keep_n = leave and 0 or (go_[n] or 0) + (stay[n] or 0)
    if leave or want[n] then
      local floor_n = n == "cargo-landing-pad" and q or not expired and core[n] or 0
      t.kit[n] = min(q, max(floor_n, holds(st, n) + keep_n))
      if t.kit[n] < q then t.whole = nil end
    end
  end
  return leave
end

local function kit_gap(st, t)
  local lack, missing = {}, 0
  for n, q in pairs(t.kit) do
    local d = q - cargo(st, n)
    if d > 0 then lack[n] = d; missing = missing + d end
  end
  return lack, missing
end

-- A job admitted on partial stock may lose its source. Only close
-- an unchanged order, and send any cargo through the normal launch path.
local function check_load(st, t, expired)
  local taken, i = {}, 1   -- (what lies here once is not promised to both rockets)
  while st.active[i] do
    local u, gone = st.units[st.active[i]], false
    if u.kind == "freight" then
      local left, want = 0, {}
      local silo = u.silo_no == 2 and X.silos(st)[2] or st.silo
      for _, l in ipairs(u.loads) do left, want[l.n] = left + l.q, l.q end
      local free = freight_stock(st, want, u.placed ~= game.tick)
      for _, l in ipairs(u.loads) do l.commit = min(l.q, max(0, free[l.n] - (taken[l.n] or 0))); taken[l.n] = (taken[l.n] or 0) + l.commit end
      if left ~= u.left then u.left, u.changed = left, game.tick end
      -- (Nothing of what it still lacks lies anywhere, nothing has come for three minutes, and others wait behind it: it goes as it is, and the rest with a later one. A rocket stood sixty-two thousand ticks for
      -- a few modules nobody had made, with fifty-five loads behind it. Not for what rockets are made of: that comes all the time.)
      local dead = left > 0 and game.tick - u.changed >= X.DEAD and pending(st) > #st.active - i + 1
      for _, l in ipairs(u.loads) do if l.q > 0 and (l.commit > 0 or PART[l.n]) then dead = false end end
      if (expired and game.tick - u.changed >= REPACK or dead) and silo.rocket_silo_status == defines.rocket_silo_status.rocket_ready then
        for _, l in ipairs(u.loads) do l.q, l.commit = 0, 0 end
        if silo.get_inventory(defines.inventory.rocket_silo_rocket).is_empty() then
          table.remove(st.active, i)
          u.done, gone = game.tick, true
        end
        E.log{event = "trip", world = t.world, step = "partial", left = left}
      end
    end
    if not gone then i = i + 1 end
  end
end

-- The ship digs its own iron ore, and its furnaces take what lies above sixty pieces. What the kit wants of it is left alone until the colony has it: nothing at home has any to send.
local ORE = "iron-ore"
local function spare_ore(st, t, keep)
  local n = 60 + (keep and t.kit and t.kit[ORE] or 0)
  if st.ship.ents and st.ship.ore_kept ~= n and S.spare then st.ship.ore_kept = n; S.spare(st.ship.ents, ORE, n) end
end
function step.kit(st, t)
  spare_ore(st, t, true)
  local more = bulk_open(st)
  local lack, missing = kit_gap(st, t)
  if not t.least or missing < t.least then
    t.progress = t.least and game.tick or max(st.ship.sent or 0, t.kit_t or game.tick)
    t.least = missing
  end
  -- (for what only the silo takes, or what is laid by out there, nobody waits that long: it can come on the next flight. The ship to Aquilo stood ready for a hundred thousand ticks for want of the
  -- hundred plates of holmium its science will take half a million ticks later)
  local late, by = next(lack) ~= nil, C.PLANET[t.world] and C.PLANET[t.world].SPARE or {}
  for n, d in pairs(lack) do late = late and d <= max(t.extra and t.extra[n] or 0, by[n] or 0) end
  -- (Chips are another matter: the chests at the silos hold two hundred each and hand theirs over, see M.lends in workshop.lua. The ship to Gleba left without three hundred of them. All but the silo
  -- stood after seventy thousand ticks, and the engineer waited a hundred and thirty thousand for two more flights.)
  if (lack["processing-unit"] or 0) >= 40 then st.chips_t, late = game.tick, false end
  local expired = game.tick - t.progress >= (late and 1 or 4) * REPACK
  if pending(st) > 0 then
    if X.busy(st) then check_load(st, t, expired); return end
    if game.tick - max(st.ship.sent or 0, t.kit_t or 0, t.packed or 0) < REPACK then return end
    if not repack(st, t, expired) then return end
    lack, missing = kit_gap(st, t)
  end
  if more then return end
  if missing > 0 then
    -- A pod in flight is in neither inventory. A missing pad always
    -- warrants a retry, even after other loads have been deferred.
    t.miss_t = t.miss_t or game.tick
    if game.tick - t.miss_t <= 7200 then return end
    t.miss_t = nil
    if not expired or lack["cargo-landing-pad"] then
      if expired then lack = {["cargo-landing-pad"] = lack["cargo-landing-pad"]} end
      E.log{event = "trip", world = t.world, step = "again", lack = lack}
      kit_freight(st, lack, t.core)
      return
    end
    t.whole = nil
    for n in pairs(lack) do t.kit[n] = cargo(st, n) end
    E.log{event = "trip", world = t.world, step = "goes without", lack = lack}
  end
  if growing_for_trip(st.ship, t.world) then return end
  t.step = st.hand and "board" or "wait"
end
-- Weaker guns lose pieces on every second flight. (Six hundred test flights; see README.)
function X.may_go(st) return E.force().technologies["physical-projectile-damage-4"].researched and minds_itself(st) end
-- The engineer walks to the silo, empties the pockets (nobody travels to space with items) and rides up with the next rocket.
function step.board(st, t)
  local h = st.hand
  if not X.may_go(st) or t.world == "aquilo" and not Polar.armed(st) then return end
  if not h.walk_to then h.walk_to = {x = st.silo.position.x, y = st.silo.position.y, r = 7}; h.goal, h.dig, h.dig_e = nil, nil, nil; h.c.mining_state = {mining = false} end
  if not h.there then return end
  st.silo.use_transitional_requests = false
  if st.silo.rocket_silo_status ~= defines.rocket_silo_status.rocket_ready then return end
  if not st.silo.get_inventory(defines.inventory.rocket_silo_rocket).is_empty() then return end
  Hand.stash(st)
  if st.silo.launch_rocket({type = defines.cargo_destination.station, station = hub(st)}, h.c) then
    h.away, h.walk_to, h.there = true, nil, nil
    st.silo.use_transitional_requests = true
    -- what only these hands could have filled in stays undone: robots start without it
    for _, l in ipairs{st.active, st.queue} do for _, id in ipairs(l) do for _, q in ipairs(st.units[id].loads or {}) do q.q = 0 end end end
    t.step, t.t = "ride", game.tick
    E.log{event = "trip", world = t.world, step = "rides up"}
  end
end
function step.ride(st, t)
  -- in the pod the engineer counts as being on the platform before it has arrived
  if st.hand.c.surface ~= st.ship.p.surface or game.tick - t.t < 3600 then return end
  t.step = "wait"
end
-- One rocket lifts 25 rockets, or what five hundred are made of. The machine of the hub that makes magazines from plates makes most of them on board (`Edge.brew`, X.tick),
-- a batch at a time, while the rest comes up finished. How many that are:
local BREW, BATCH, LATER = {["assembling-machine-2"] = 700, ["assembling-machine-3"] = 1100}, 350, 150
local function brewed(st)
  local n = 0
  if st.cfg.polar_brew ~= false then for _, e in ipairs(st.ship.ents) do if e.recipe == Ship.AMMO then n = max(n, BREW[e.n] or 0) end end end
  return n
end
-- On later rounds the hub keeps a small batch of what they are made of on its list, and no more than there are rockets to make: in the end nothing of it takes up room.
local function batch(st, list, load)
  local k = brewed(st) > 0 and min(LATER, max(0, Polar.stores.rocket - holds(st, "rocket"))) or 0
  list.explosives, list["iron-plate"] = k > 0 and k or nil, load + 2 * k > 0 and load + 2 * k or nil
end
-- Slots that its own stores will still take before it leaves.
local function due_stores(st)
  local n = brewed(st) > 0 and ceil(LATER / prototypes.item.explosives.stack_size) + ceil(2 * LATER / prototypes.item["iron-plate"].stack_size) or 0
  for i, q in pairs(Polar.stores) do
    local size, have = prototypes.item[i].stack_size, holds(st, i)
    n = n + max(0, ceil(q / size) - ceil(have / size))
  end
  return n
end
-- The first kit is freighted by hand. Subsequent orders specify total stock,
-- including the cells for the surface as well as those for the voyage.
-- (With `missing` the cells come last: its reactor burns one every two hundred seconds from the first on, and all twenty were gone before the last rockets had come up.)
local function polar_stores(st, list, missing)
  local early = missing and (holds(st, "rocket") < Polar.least.rocket or holds(st, Ship.AMMO) < Polar.least[Ship.AMMO])
  for n, q in pairs(Polar.stores) do
    if n ~= "uranium-fuel-cell" or not st.cfg.polar_solar and not early then
      local k = q - (missing and holds(st, n) or 0)
      if k > 0 then list[n] = (list[n] or 0) + k end
    end
  end
  if not missing and brewed(st) > 0 then
    list.rocket = list.rocket - brewed(st)
    batch(st, list, 0)
  end
  return list
end
-- What the ship to Aquilo has no use for goes down to the pad, a pod at a time: packs nobody took, what is left of the old hull, spent cells. It loses the forty slots of its bays.
-- (Whatever rose into a full hold was gone: eight hundred rockets, launched again and again, and all four rocket turrets with the only fiber there was.)
local KEEP = {[Ship.AMMO] = Polar.stores[Ship.AMMO] + 100, rocket = Polar.stores.rocket + 100, ["uranium-fuel-cell"] = 1e9, ["cargo-landing-pad"] = 1e9, carbon = 200, ice = 200, ["iron-ore"] = 200, ["iron-plate"] = 1000, explosives = 500,
  superconductor = 60, ["holmium-plate"] = 100, ["carbonic-asteroid-chunk"] = 20, ["oxide-asteroid-chunk"] = 20, ["metallic-asteroid-chunk"] = 20}
-- (`load`: on a supply stop. What was asked for stays, of the plates only what the machine still works up. A hold without a slot takes nothing more, and no silo sends anything: with burnt cells, gears and
-- seven hundred plates in there the ship lay over home for 440,000 ticks, eighty-six rockets short, and the speed modules of the whole colony with it)
function X.founded(st) for _, t in ipairs(st.trips or {}) do if t.world == "aquilo" then return t.col and t.col.landed or false end end return true end
local function tidy(st, load)
  local h, pad = hub(st), st.pad
  if not (h and pad and pad.valid) or where(st) ~= (storage.world or "nauvis") then return false end
  local inv, below = h.get_inventory(HUB), pad.get_inventory(defines.inventory.cargo_landing_pad_main)
  local need, pod, sum = {}, nil, 0
  for _, g in pairs(st.ship.p.surface.find_entities_filtered{type = {"entity-ghost", "tile-ghost"}}) do need[g.ghost_name] = (need[g.ghost_name] or 0) + 1 end
  for _, i in ipairs(inv.get_contents()) do
    local n = i.name
    -- (what the base takes stays aboard until it stands)
    local kit = not load and PolarYard.KIT[n] and not X.founded(st) and PolarYard.KIT[n] or 0
    local keep = load and n == "iron-plate" and (load[n] or 0) + 100 or max(KEEP[n] or 0, load and load[n] or 0, kit)
    local q = inv.get_item_count(n) - max(keep, (spare(st)[n] or 0) + (need[n] or 0))
    if (i.quality or "normal") == "normal" and q > 0 and below.can_insert{name = n, count = q} then
      pod = pod or h.create_cargo_pod()
      if not pod then return false end
      local box = pod.get_inventory(defines.inventory.cargo_unit)
      local put = box.insert{name = n, count = q}
      if put > 0 then inv.remove{name = n, count = put}; sum = sum + put end
      if put < q then break end
    end
  end
  if not pod then return false end
  pod.cargo_pod_destination = {type = defines.cargo_destination.surface, surface = storage.world or "nauvis"}
  E.log{event = "ship", step = "clears", items = sum, free = inv.count_empty_stacks()}
  return true
end
X.tidy = tidy
-- As much of an order as there are free slots for: parts of the hull, then rockets, cells and magazines.
local LAST = {rocket = 1, ["uranium-fuel-cell"] = 2, [Ship.AMMO] = 3}
local function fits(st, want)
  local inv, names, out = hub(st).get_inventory(HUB), {}, {}
  local room = inv.count_empty_stacks() - 2
  for n in pairs(want) do names[#names + 1] = n end
  table.sort(names, function(a, b) local p, q = LAST[a] or 0, LAST[b] or 0; if p ~= q then return p < q end return a < b end)
  for _, n in ipairs(names) do
    local size = prototypes.item[n].stack_size
    local have = inv.get_item_count(n)
    local k = min(want[n], max(0, room) * size + (-have) % size)
    if k > 0 then out[n] = k; room = room - (ceil((have + k) / size) - ceil(have / size)) end
  end
  return out
end
-- Its first load. Returns how many rockets are still to come out of the machine.
local function brew(st)
  local s = st.ship
  if st.cfg.polar_brew == false then return 0 end
  if not s.brew then s.brew = max(0, min(brewed(st), Polar.stores.rocket - holds(st, "rocket"))) end
  local way = on_way(st)
  local parts = holds(st, "explosives") + (way.explosives or 0)
  -- (the machine makes magazines too, and those took the plates that came up for the rockets: fifty-five explosives lay there without one, too many for a new batch, and as the rockets of all batches
  -- were counted on, nobody ordered anything. The ship lay over home for one and a half million ticks)
  local plates = holds(st, "iron-plate") + (way["iron-plate"] or 0)
  if parts > 0 and plates < min(2 * parts, 20) and game.tick >= (s.brew_t or 0) and (st.stock_seen["iron-plate"] or 0) >= 100 then
    X.freight(st, {["iron-plate"] = 2 * parts + 200})
    s.brew_t = game.tick + 7200
  end
  if s.brew > 0 and parts < 50 and game.tick >= (s.brew_t or 0) then
    local k = min(BATCH, s.brew)
    if (st.stock_seen.explosives or 0) >= k and hub(st).get_inventory(HUB).count_empty_stacks() > 30 then
      X.freight(st, {explosives = k, ["iron-plate"] = max(0, 2 * (parts + k) - holds(st, "iron-plate") - (way["iron-plate"] or 0))})
      s.brew = s.brew - k
      -- (what is in the air is on nobody's list)
      s.brew_t = game.tick + 7200
    end
  end
  return s.brew + parts
end
-- What the ship to Aquilo still lacks is written anew now and then, with what lies ready at home in front. (It was written anew every second, and the silo began anew as
-- often: a finished rocket stood before two thousand magazines for four hundred thousand ticks, and the cells ran out over that.)
local function again(st, s, list, from)
  if game.tick < (s.again_t or 0) then return end
  s.again_t = game.tick + 7200
  local ready = {}
  for n, q in pairs(list) do
    local d = q - holds(st, n)
    if d > 0 and (st.stock_seen[n] or 0) >= min(d, LIFT / prototypes.item[n].weight) then ready[n] = true end
  end
  orders(st, s, list, from, nil, ready)
end
function step.commission(st, t)
  local s = st.ship
  -- (the last rocket has left, but what it carries docks half a minute later: ordered again at once, four more rocket turrets waited for fiber there was none of)
  local made = s.whole and brew(st) or 0
  if pending(st) > 0 then s.recheck = game.tick + 3600; return end
  if game.tick % 600 < 60 and tidy(st) then return end
  S.lay(s.p, s.ents, s.tiles)
  local open, roles = Polar.tend(s.p, s.ents)
  local want = S.missing(s.p)
  if open == 0 then
    if not s.whole then s.whole = true; made = brew(st) end
    polar_stores(st, want, true)
    if want.rocket then want.rocket = want.rocket > made and want.rocket - made or nil end
  end
  if open == 0 and Polar.ready(s.p, s.ents, roles) then t.step = "find"
  elseif next(want) and game.tick >= (s.recheck or 0) then
    want = fits(st, want)
    if next(want) then X.freight(st, want) end
    s.recheck = game.tick + 3600
  end
end
function step.wait(st, t)
  local s, crowded = st.ship, hub(st).get_inventory(HUB).count_empty_stacks() == 0
  if t.world == "aquilo" then
    local _, roles = Polar.tend(s.p, s.ents)
    if not Polar.ready(s.p, s.ents, roles) then
      local at, home_world = where(st), storage.world or "nauvis"
      if at and at ~= home_world and not s.to then
        orders(st, s, {}, at)
        fly(st, home_world)
      elseif at == home_world then
        again(st, s, polar_stores(st, {}), at)
      end
      return
    end
  end
  t.wait_t = t.wait_t or game.tick
  local long = game.tick - t.wait_t
  if X.fit(st, (crowded or long > 60000) and X.FULL or X.FIRST, nil, long < 40000) then
    if s.slots ~= 0 then orders(st, s, {}, where(st)) end
    fly(st, t.world); t.step = "fly"
  elseif not crowded and (s.slots or 0) == 0 then
    -- (nobody is left at home to load a rocket by hand: the silo sends plates by itself. One that left without them hung over Vulcanus with ever fewer magazines)
    local lack = 4 * (X.OUT + 150 - holds(st, Ship.AMMO))
    if holds(st, "iron-plate") - (s.kept or 0) < lack then orders(st, s, {["iron-plate"] = lack + (s.kept or 0)}, where(st)) end
  end
end
function step.fly(st, t)
  if where(st) ~= t.world then return end
  st.ship.to = nil
  local h, land = hub(st), t.col.land
  E.log{event = "trip", world = t.world, step = "arrives", magazines = holds(st, Ship.AMMO), fuel = floor(fuel(st))}
  if t.revisit then t.step = "drop"; return end
  -- the landing pad first, then the engineer beside it
  if holds(st, "cargo-landing-pad") < 1 then return end
  local pod = h.create_cargo_pod()
  if not pod then return end
  pod.get_inventory(defines.inventory.cargo_unit).insert{name = "cargo-landing-pad", count = h.get_inventory(HUB).remove{name = "cargo-landing-pad", count = 1}}
  pod.cargo_pod_destination = {type = defines.cargo_destination.surface, surface = t.world, position = {t.col.land.x, land.y}, land_at_exact_position = true}
  t.step, t.t = "drop", game.tick
end
function step.drop(st, t)
  -- not before the box is down, and well away from it: a pod crushes what it lands on
  if not t.box and not t.revisit then return end
  if st.hand then
    local at = {t.col.land.x + 4, t.col.land.y - 14}
    if t.revisit then
      at = game.surfaces[t.world].find_non_colliding_position("rocket-silo", at, 200, 2)
      if not at then return end
    end
    local pod = hub(st).create_cargo_pod()
    if not pod then return end
    t.pod = pod
    pod.cargo_pod_destination = {type = defines.cargo_destination.surface, surface = t.world, position = at, land_at_exact_position = true}
  end
  t.step = "land"
end
function step.land(st, t)
  if st.hand then
    if not t.down then return end
    step_out(st, t.world, t.down.x, t.down.y)
  end
  local c = st.hand and st.hand.c
  if t.revisit then
    -- Keep this world's inventory sources, tasks and survey. The old
    -- character was replaced by the real passenger at the pod's position.
    local h = t.col.hand
    h.c, h.away, h.walk_to, h.there = c, nil, nil, nil
    t.revisit, t.col.rescue, t.col.departed, t.col.stay_t, t.down, t.step = nil, nil, nil, nil, nil, "settle"
    t.col.flow.last, t.col.repaired = game.tick, true
    st.ship.route, st.ship.there, st.ship.load = nil, nil, nil
    E.log{event = "trip", world = t.world, step = "returned"}
    t.quiet = nil
    return
  end
  t.down = nil
  t.col.landed = game.tick
  if c then
    t.col.hand = Hand.move(st.hand)
    t.col.hand.out[1] = {ent = t.box, x = t.box.x, y = t.box.y}
  end
  t.step = "settle"
  E.log{event = "trip", world = t.world, step = "lands", at = c and {floor(c.position.x), floor(c.position.y)}}
end
X.UNLOAD = 7200
X.HOLD = 60000   -- how long the ship waits over a planet with the next kit aboard for whom it came to fetch
-- The freighter unloads as long as the pad asks for something it has, then goes home.
function step.settle(st, t)
  local col = t.col
  if not (col.pad and col.pad.valid) then return end
  local open = false
  local left = 0
  for n in pairs(t.kit) do if n ~= "cargo-landing-pad" and holds(st, n) > 0 and col.want and (col.want[n] or 0) > 0 then open, left = true, left + holds(st, n) end end
  -- (what a ship keeps for its own repairs does not come down, whoever asks for it. Two inserters and an accumulator, of which the colony wanted more, held the only supply ship over Fulgora for
  -- four hundred and ninety thousand ticks, with the engineer idle below)
  if not t.sinks or left ~= t.sinks.n then t.sinks = {n = left, t = game.tick} end
  -- (the pad on Aquilo takes the rest of a whole base only as fast as its concrete is laid)
  if game.tick - t.sinks.t > (t.world == "aquilo" and 5 or 1) * X.UNLOAD then open = false end
  -- (fewer and fewer magazines: home it goes with what is still on board, as long as they last for that. It once waited to be unloaded until it had none)
  local fit, flee = homeward(st)
  if flee then spare_ore(st, t, false); t.step = "run"; fly(st, storage.world or "nauvis"); return end
  if open or game.tick - col.landed < 5400 then t.quiet = nil; return end
  t.quiet = t.quiet or game.tick
  if game.tick - t.quiet < 1800 or not fit and game.tick - t.quiet < 60000 then return end
  spare_ore(st, t, false)
  t.step = "run"
  fly(st, storage.world or "nauvis")
end

X.settle = step.settle

---------------------------------------------------------------- the line between home and the colonies
-- Out with what a colony misses, back with its packs.
local PACK_LOAD = 1000
-- (Of Aquilo's own packs all that lie there, in as many rockets as it takes: they keep, every last study waits for them, and the round trip costs a hundred thousand ticks and more. The ship took one
-- thousand each time, eighteen hundred stayed behind, and the labs stood without for four fifths of the time.)
local COLD_LOAD = 4000
-- The pad asks for 400. Do not request another rocket for a full pad
-- on a supply visit. Old science in the hold can displace an entire kit.
local function on_pad(st, pack) return st.pad and st.pad.valid and st.pad.get_inventory(defines.inventory.cargo_landing_pad_main).get_item_count(pack) or 0 end
-- The way to Aquilo takes three thousand of Fulgora's packs in its last study alone, and those keep: they are laid by from the day all inner planets send some. (With both ships at Gleba two loads came in
-- six hundred thousand ticks. The labs did other things, and Gleba's own packs rotted beside them.) `short`: is a load of it worth the next flight?
local STATIC = "electromagnetic-science-pack"
-- (Those of Vulcanus in the last study only: a thousand lay at home from the first landing on, and that study took a few more than it. It stood at 99 % for 41,000 ticks, with eight thousand of them ready there.)
function X.hoard(st, pack)
  local f = (pack == STATIC or pack == "metallurgic-science-pack") and E.force and E.force()
  local t = f and f.technologies and f.technologies["planet-discovery-aquilo"]
  if pack ~= STATIC then local last = t and f.technologies["rocket-turret"]; if not (last and last.researched) then return false end end
  return t and not t.researched and X.bright(st) or false
end
function X.short(st, pack)
  local o = st.liner
  return X.hoard(st, pack) and on_pad(st, pack) + holds(st, pack) + (o and o.p and o.p.valid and holds({ship = o}, pack) or 0) < PACK_LOAD
end
-- The way to the Edge is learnt: no pack is worth a rocket any more. (After that study four flights went to Gleba and two to Fulgora for packs, the labs went on with mining productivity, and the ship for the
-- last journey was not begun for want of six hundred chips.)
function X.learnt(st)
  if not (st.cfg and st.cfg.edge) or st.cfg.edge_only == false then return false end
  local f = E.force and E.force()
  local t = f and f.technologies and f.technologies["stellar-discovery-solar-system-edge"]
  return t and type(t) ~= "number" and t.researched or false
end
local function demand(st, pack)
  if X.learnt(st) then return 0 end
  if pack == "agricultural-science-pack" and not X.eats(st) then return 0 end
  if not (st.pad and st.pad.valid) then return PACK_LOAD end
  local cap_n = (pack == "cryogenic-science-pack" or pack == "agricultural-science-pack") and PACK_LOAD or X.hoard(st, pack) and 2 * PACK_LOAD or 400
  -- (belts and labs have had all they take when the pad keeps its four hundred: sixteen hundred more of Vulcanus were fetched while two hundred lay on Fulgora that the last
  -- of a study waited for)
  if pack == "cryogenic-science-pack" then return max(0, COLD_LOAD - on_pad(st, pack) - holds(st, pack)) end
  if not st.cfg.export_kit then return on_pad(st, pack) < cap_n and PACK_LOAD or 0 end
  return min(PACK_LOAD, max(0, cap_n - on_pad(st, pack) - holds(st, pack)))
end
-- Do the labs stand without this pack, and none is on its way? (`st.bare`, control.lua: the share of them that hold none.) Then a small load is worth a flight.
local SMALL = 50
function X.starved(st, pack)
  if X.learnt(st) then return false end
  if pack == "agricultural-science-pack" and not X.eats(st) then return false end
  if not (st.bare and (st.bare[pack] or 0) >= 0.3 and st.outer_in and st.outer_in[pack]) or on_pad(st, pack) >= SMALL then return false end
  local o = st.liner
  local coming = holds(st, pack) + (o and o.p and o.p.valid and holds({ship = o}, pack) or 0)
  return coming < SMALL
end
-- Is there a study that takes Gleba's packs? Until Aquilo is found, and from the day its own packs come: every one in between only rots. (Both ships brought nineteen thousand of them meanwhile. What was
-- left of those filled the landing pad to its last slot with four thousand pieces of rot, later loads went into chests no arm takes them from, and the labs stood without any beside thirty thousand.)
local AGRI, COLD = "agricultural-science-pack", "cryogenic-science-pack"
function X.eats(st)
  local f = E.force and E.force()
  local t = f and f.technologies and f.technologies["planet-discovery-aquilo"]
  if not t or type(t) == "number" or not t.researched then return true end
  for _, q in ipairs(st.trips or {}) do if q.world == "aquilo" and q.col and (q.col.stock_seen and q.col.stock_seen[COLD] or 0) > 0 then return true end end
  return (st.received and st.received[COLD] or 0) > 0 or holds(st, COLD) > 0
end
-- Gleba's packs rot from the hour they are made, and the labs stood without any for two thirds of the way to Aquilo while six to twelve hundred lay there: of 12,700 packs that arrived two and a half
-- did the work of one. So while labs ran out of them not long ago both ships go there, one behind the other, each with what there is. (Not to a colony whose rocket waits for the engineer.)
function X.rots(st, t)
  if X.learnt(st) then return false end
  local s, o = st.ship, st.liner
  if not (t.world == "gleba" and X.eats(st) and t.first and t.col and t.col.silo and t.col.silo.valid) or s and s.pick and st.trips[s.pick] == t then return false end
  if st.bare_t and game.tick - (st.bare_t[AGRI] or -1e9) < 40000 then return true end
  -- (And before the labs run dry, not after: the way there and back takes fifty thousand ticks. With eight hundred on the pad both ships went elsewhere, one twice to Fulgora with modules, and the study of the
  -- biolab stood for forty thousand ticks with a thousand packs on Gleba.)
  return on_pad(st, AGRI) + holds(st, AGRI) + (o and o.p and o.p.valid and holds({ship = o}, AGRI) or 0) < 600
end
-- What has really come down: whatever leaves the hold of a ship over home. Production and loads say little, as packs travel to and fro in a full hold.
local function receive(st)
  local home = storage.world or "nauvis"
  st.received = st.received or {}
  for _, o in ipairs{st.ship or false, st.liner or false} do if o and o.p and o.p.valid and o.p.hub then
    local at = o.p.space_location and o.p.space_location.name == home
    local seen = o.packs_seen or {}
    for _, n in ipairs(X.PACKS) do
      local q = holds({ship = o}, n)
      if (at or seen.at) and q < (seen[n] or 0) then st.received[n] = (st.received[n] or 0) + seen[n] - q end
      seen[n] = q
    end
    seen.at = at
    o.packs_seen = seen
  end end
end
-- The engineer goes up with a rocket of the colony. His pockets go into the landing pad first, and so does what the rocket already holds.
local function lift(st, t)
  local s, col, h = st.ship, t.col, t.col.hand
  if s.up then
    -- in the pod the engineer counts as being on the platform before it has arrived
    if st.hand.c.surface ~= s.p.surface or game.tick - s.up < 3600 then return false end
    s.up, s.aboard = nil, true
    return true
  end
  -- Keep the pickup booked during a brief interruption, but launch only after the colony is ready again.
  if st.transfer and st.transfer.doubt then return false end
  if not h.walk_to then h.walk_to = {x = col.silo.position.x, y = col.silo.position.y, r = 7}; h.goal, h.dig, h.dig_e = nil, nil, nil; h.c.mining_state = {mining = false} end
  if not h.there then return false end
  col.silo.use_transitional_requests = false
  if col.silo.rocket_silo_status ~= defines.rocket_silo_status.rocket_ready then return false end
  local inv = col.silo.get_inventory(defines.inventory.rocket_silo_rocket)
  for _, i in pairs(inv.get_contents()) do inv.remove{name = i.name, count = h.c.insert{name = i.name, count = i.count}} end
  if not inv.is_empty() then return false end
  C.with(col, Hand.stash)
  if col.silo.launch_rocket({type = defines.cargo_destination.station, station = hub(st)}, h.c) then
    h.away, h.walk_to, h.there, s.up = true, nil, nil, game.tick
    st.hand.c = h.c
    if st.cfg.handoff ~= false then col.departed = game.tick end
    col.silo.use_transitional_requests = true
    E.log{event = "trip", world = t.world, step = "rides up"}
  end
  return false
end
local HOLD = 22                      -- (and of the bays all but five slots) stacks of cargo the hub has room for beside what the freighter keeps for itself, and ten of plates for magazines: none came up into a full hold
-- A flight takes magazines and a rocket at either end: it has to bring a load of packs or something the colony cannot do without.
local function worth(st, t)
  local P = C.PLANET[t.world]
  local n = t.col.stock_seen[P.PACK] or 0
  -- (not for more while the last load still lies up there: the labs have enough)
  if st.trips[st.ship.pick or 0] == t then return true end
  if Exports.pick(st, t, holds, game.tick) then return true end
  if n >= SMALL and X.starved(st, P.PACK) then return true end
  -- With no further mining strip, the last batch may never reach the usual dispatch quantity.
  if n >= (t.first and not t.col.no_strip and P.LOAD or 200) and holds(st, P.PACK) < P.LOAD and demand(st, P.PACK) >= 200 then return true end
  -- whatever it is, after ten minutes somebody is standing about for want of it
  -- (Better machines for what works already come along with a flight, they are no reason for one: of seven flights to the outer planets three went to Fulgora with modules alone, sixty thousand ticks
  -- each, while the labs stood without what lay on Gleba.)
  local lacks = false
  for n in pairs(t.col.want or {}) do lacks = lacks or not n:find("%-module") end
  t.want_t = lacks and (t.want_t or game.tick) or nil
  if t.want_t and game.tick - t.want_t > 36000 then return true end
  local reserve = P.reserve and P.reserve(t.col) or {}
  for item, q in pairs(t.col.want or {}) do
    if not item:find("%-module") and q >= ((P.SPARE[item] or 0) + (reserve[item] or 0)) / 2 then return true end
  end
  return false
end
-- Room for cargo: the hauler's bays count in full.
-- (The first load of the ship to Aquilo filled it to the last slot, and none was left for its magazines and rockets: it hung over home for eight hundred thousand ticks.)
local function berth(st, t)
  local h = hub(st)
  local room = HOLD + (h and max(0, #h.get_inventory(HUB) - 64) or 0)
  return h and st.ship.polar and min(room, max(4, h.get_inventory(HUB).count_empty_stacks() - 3 - (t and t.world == "aquilo" and due_stores(st) or 0))) or room
end
-- What the next flight takes to a colony. `aboard`: what is on its way there already.
-- What builds the colony comes before what builds its silo, and small orders first: a colony that lacks a few belts should not wait for a thousand
-- slabs of concrete.
local function choose(t, aboard, hold)
  hold = hold or HOLD
  local load, room = {}, hold
  local function less(want)
    if not aboard then return want end
    local o = {}
    for n, q in pairs(want) do local d = q - (aboard[n] or 0); if d > 0 then o[n] = d end end
    return o
  end
  local function stacks(n, q) return q / prototypes.item[n].stack_size end
  local function take(want)
    local names = {}
    for n in pairs(want) do names[#names + 1] = n end
    table.sort(names, function(a, b) local p, q = stacks(a, want[a]), stacks(b, want[b]); if p ~= q then return p < q end return a < b end)
    for _, n in ipairs(names) do
      local k = min(want[n], room * prototypes.item[n].stack_size)
      if k > 0 then load[n] = (load[n] or 0) + k; room = room - ceil(k / prototypes.item[n].stack_size) end
    end
  end
  -- What the packs themselves are made of goes before everything on a colony that has none of its own (`VITAL`): four hundred plates of holmium stayed at home three times in a row, as small orders go first.
  local vital = {}
  for n in pairs(C.PLANET[t.world].VITAL or {}) do if (t.col.want or {})[n] then vital[n] = t.col.want[n] end end
  if next(vital) then take(less(vital)) end
  local function others(want) local o = {}; for n, q in pairs(want) do if not vital[n] then o[n] = q end end return o end
  -- (what the next pieces in line take, as many of them as fit, comes first of all. Small orders alone once filled the hold twice over, the few hundred iron plates everything there
  -- waited for stayed below, and the colony stood still for two hundred thousand ticks)
  take(less(others(C.soon(t.col, hold))))
  local soon, first, more = C.soon(t.col, 8), less(t.col.first or {}), {}
  for n, q in pairs(first) do local d = q - (load[n] or 0); if d > 0 then more[n] = d end end
  take(more)
  local urgent, rush = {}, nil
  local P = C.PLANET[t.world]
  local reserve = P.reserve and P.reserve(t.col) or {}
  for n, q in pairs(load) do
    urgent[n] = q
    if q > (P.SPARE[n] or 0) + (reserve[n] or 0) then rush = true end
  end
  local rest = {}
  for n, q in pairs(less(others(t.col.want or {}))) do local d = q - (first[n] or 0); if d > 0 then rest[n] = d end end
  take(rest)
  return load, soon, urgent, rush
end
-- Two chests beside the silo gather the next load while the freighter is away. (Parts lie two to four hundred tiles from there and a robot carries two: one rocket of steel is a journey
-- of nine thousand ticks for all two hundred of them. That began only when the ship was back, with a finished rocket waiting beside empty chests for most of forty to a hundred and twenty
-- thousand ticks a round.) The chests at the arms, and the silo itself, are filled from here.
local function gather(st)
  if game.tick % 600 >= st.cfg.plan_every or not st.dock or #st.dock == 0 or K.locked("buffer-chest") then return end
  local s, d = st.ship, st.larder
  if st.hand and not st.hand.away then
    -- (the engineer loads rockets by hand)
    for _, e in ipairs(d or {}) do
      if (e.slots or 0) > 0 and e.e and e.e.valid then
        local point = e.e.get_requester_point(); local sec = point.sections[1]
        point.trash_not_requested = false
        for i = 1, e.slots do sec.clear_slot(i) end
      end
      e.slots = 0
    end
    return
  end
  if not d then
    d = {}; st.larder = d
    local n0 = #st.queue
    for _, q in ipairs(st.dock) do
      local e = E.spot(st, q.chest.x, q.chest.y, "buffer-chest", 8)
      if e then d[#d + 1] = e; E.emit(st, "larder", {e}, {nowire = true}) end
    end
    local q = {}
    for i = n0 + 1, #st.queue do q[#q + 1] = st.queue[i] end
    for i = 1, n0 do q[#q + 1] = st.queue[i] end
    st.queue = q; E.reorder(st)
    E.log{event = "ship", step = "larder", chests = #d}
  end
  -- Stronger arms as well, but not while a load is due soon: without its arms the silo threw back five hundred plates and loaded the rest of that round by itself.
  if not AUTO and not st.dock_arms and not K.locked("bulk-inserter") and s.to ~= (storage.world or "nauvis") and where(st) ~= (storage.world or "nauvis") then
    st.dock_arms = true
    local n0, arms = #st.queue, {}
    for _, q in ipairs(st.dock) do if q.arm.n == "fast-inserter" then arms[#arms + 1] = {n = q.arm.n, x = q.arm.x, y = q.arm.y, d = q.arm.d, ent = q.arm} end end
    E.upgrade(st, "dock-arms", arms, {["fast-inserter"] = "bulk-inserter"})
    for i = n0 + 1, #st.queue do table.insert(st.queue, i - n0, table.remove(st.queue, i)) end
    E.reorder(st)
  end
  if #d == 0 then return end
  for _, e in ipairs(d) do if not (e.e and e.e.valid) then return end end
  if not d.open then
    d.open = true
    for _, q in ipairs(st.dock) do if q.chest.e and q.chest.e.valid then q.chest.e.request_from_buffers = true else d.open = nil end end
    st.silo.request_from_buffers = true
  end
  local list = {}
  local at_home = where(st) == (storage.world or "nauvis")
  if at_home and s.route and s.all then
    for n, q in pairs(s.all) do list[n] = q - holds(st, n) end
    local function out(inv) for _, i in pairs(inv.get_contents()) do if list[i.name] then list[i.name] = list[i.name] - i.count end end end
    for _, x in ipairs(X.silos(st)) do out(x.get_inventory(defines.inventory.rocket_silo_rocket)) end
    -- (nor is what robots are carrying to the silo just now: a hundred cans came to both, and went back to the stores from here)
    local point = st.silo.get_requester_point and st.silo.get_requester_point()
    for _, q in pairs(point and point.targeted_items_deliver or {}) do if list[q.name] then list[q.name] = list[q.name] - q.count end end
    for _, q in ipairs(st.dock) do if q.chest.e and q.chest.e.valid then out(q.chest.e.get_inventory(defines.inventory.chest)) end end
  else
    local t = st.trips[s.route or s.last or 0]
    if not (t and t.col and t.col.landed) then t = nil; for _, q in ipairs(st.trips) do if q.col and q.col.landed and q.col.want then t = q; break end end end
    if not t or not t.col.want then return end
    -- (what the hold still has for them is as good as there)
    local aboard = {}
    if not at_home then for n in pairs(s.load or t.kit or {}) do aboard[n] = holds(st, n) end end
    list = choose(t, aboard, berth(st, t))
    -- set aside, and made if it is not there
    st.standing = {{"barrel", 4}, {"iron-stick", 64}}
    for n, q in pairs(list) do st.standing[#st.standing + 1] = {n, q} end
    -- Plates for the magazines of the way once all of that lies there: a thousand of them take the whole fleet two journeys and more.
    local all = true
    for n, q in pairs(list) do
      local have = 0
      for _, e in ipairs(d) do have = have + e.e.get_item_count(n) end
      all = all and have >= min(q, st.stock_seen[n] or 0)
    end
    -- (or at once, when there are robots enough: every round takes them, and a round waited fifteen to twenty-five thousand ticks for its magazines while five hundred trips brought the plates)
    if all or st.fleet and (st.fleet.want["logistic-robot"] or 0) >= 150 then list["iron-plate"] = (list["iron-plate"] or 0) + 1000 end
    table.sort(st.standing, function(a, b) if a[1] ~= b[1] then return a[1] < b[1] end return a[2] < b[2] end)
  end
  local names = {}
  for n, q in pairs(list) do if q > 0 then names[#names + 1] = n end end
  table.sort(names)
  for k, e in ipairs(d) do
    local point = e.e.get_requester_point()
    local sec, i = point.sections[1] or point.add_section(), 0
    local function ask(n, q) if q > 0 then i = i + 1; sec.set_slot(i, {value = {type = "item", name = n, quality = "normal", comparator = "="}, min = q}) end end
    -- What no load has asked for in a while goes back. (Six robots left over from one lay here for six hundred thousand ticks: only the silo may take from these chests, the hangar waited
    -- for four, and as there were six in stock nobody made any. The fleet stayed at 56 instead of 200.) Not at once, and nothing that is still on the list: that changes with every rocket,
    -- and hundreds of plates would be carried away and back.
    e.seen = e.seen or {}
    for j, n in ipairs(names) do
      e.seen[n] = game.tick
      ask(n, max(floor((list[n] + (j + k) % #d) / #d), e.e.get_item_count(n)))
    end
    for _, c in ipairs(e.e.get_inventory(defines.inventory.chest).get_contents()) do
      e.seen[c.name] = e.seen[c.name] or game.tick
      if (list[c.name] or 0) <= 0 and game.tick - e.seen[c.name] < 9000 then ask(c.name, c.count) end
    end
    if not point.trash_not_requested then point.trash_not_requested = true end
    for j = i + 1, e.slots or 0 do sec.clear_slot(j) end
    e.slots = i
  end
end
-- What a colony still lacks for its silo.
function X.silo_open(t)
  local o, col, P = {}, t.col, C.PLANET[t.world]
  if col.silo and col.silo.valid then return o end
  -- (less what is ordered beside it: spares, and the parts of the first rocket)
  for n in pairs(P.MADE["rocket-silo"] or {}) do
    local q = ((col.want or {})[n] or 0) - max(P.SPARE[n] or 0, ceil((P.STOCK or {})[n] and P.STOCK[n] / 2 or 0))
    if q > 0 then o[n] = q end
  end
  return o
end
local function col_ready(t) return t.col.silo and t.col.silo.valid end
-- A pickup or a stranded engineer takes priority. Give the labs at most two
-- consecutive urgent trips, then leave a turn for normal freight and exports.
-- (Five flights in a row took better modules to Fulgora, a quarter of a million ticks, while the last study of all waited for the packs that lay on Aquilo. The liner sees to the inner planets.)
function X.final(st)
  -- (and after the last study until the ship for the Edge has its guns: twelve pieces of fiber and a rocket's fuel were missing on Aquilo, and it flew to Fulgora with modules)
  local s = st.ship
  return s and s.polar and st.liner and not (st.miles and st.miles.edge) and (st.received and st.received[COLD] or 0) > 0 or false
end
function X.cold(st) for i, q in ipairs(st.trips or {}) do if q.world == "aquilo" and q.step == "run" and q.col and q.col.stock_seen and q.col.stock_seen[COLD] then return i end end end
local function priority_route(st, due)
  local s = st.ship
  s.urgent_pack = nil
  if s.pick then s.route = s.pick; return end
  -- Aquilo's packs before anything else while the last studies run, as long as a load of them lies there.
  local cold = X.final(st) and X.cold(st)
  if cold and (st.trips[cold].col.stock_seen[COLD] >= 500 or X.starved(st, COLD) and st.trips[cold].col.stock_seen[COLD] >= 200) and due(st.trips[cold]) and (s.urged or 0) < 2 then
    s.route, s.urged, s.urgent_pack = cold, (s.urged or 0) + 1, X.starved(st, COLD) and COLD or nil
    return
  end
  -- With no study at all in the labs the pack they stand without comes before everything, the engineer's wants on Aquilo too. (Four rounds went there one after the other for him, past twenty-five hundred
  -- packs on Gleba, and the first of the last studies began five hundred thousand ticks after its packs were home.)
  local f = E.force and E.force()
  if f and f.technologies and not f.current_research and st.cfg.idle_first ~= false and (s.idled or 0) < 2 then
    for i, q in ipairs(st.trips) do
      local pack = q.step == "run" and q.col and C.PLANET[q.world].PACK
      -- (and not for any other pack while those of Aquilo have never come: the labs stand without these alone. One flight to Gleba took ninety thousand ticks for nothing, and the first load from Aquilo came as much later)
      if s.polar and pack ~= COLD and (st.received and st.received[COLD] or 0) == 0 then pack = nil end
      if pack and (q.col.stock_seen[pack] or 0) >= 200 and X.starved(st, pack) and due(q) then
        s.route, s.idled, s.urgent_pack = i, (s.idled or 0) + 1, pack
        E.log{event = "ship", step = "urged", to = q.world, packs = q.col.stock_seen[pack], why = "no study"}
        return
      end
    end
  end
  s.idled = nil
  if st.cfg.crew_first ~= false then
    for i, q in ipairs(st.trips) do
      local h = q.step == "run" and q.col and q.col.hand
      if h and not h.away and h.c.valid and not q.col.idle and next(q.col.want or {}) and due(q) then
        s.route = i
        return
      end
    end
  end
  if (s.urged or 0) < 2 then
    for i, q in ipairs(st.trips) do
      local pack = q.step == "run" and q.col and C.PLANET[q.world].PACK
      if pack and (q.col.stock_seen[pack] or 0) >= SMALL and (X.starved(st, pack) or X.rots(st, q) and q.col.stock_seen[pack] >= 200) and due(q) then
        s.route, s.urged, s.urgent_pack = i, (s.urged or 0) + 1, pack
        E.log{event = "ship", step = "urged", to = q.world, packs = q.col.stock_seen[pack]}
        return
      end
    end
  end
  s.urged = nil
  if Exports.enabled(st) and not s.polar then
    for i, q in ipairs(st.trips) do
      if q.step == "run" and not Liner.serves(st, q) and Exports.pick(st, q, holds, game.tick) then
        s.route = i
        return
      end
    end
  end
end
-- A flight sent for a missing pack should bring it home. Check again on arrival:
-- the liner may have supplied the labs, or the colony may need its rocket for the engineer.
local function return_load(st, t, pack, n)
  local s, h = st.ship, t.col.hand
  if s.pick == s.route then return 0 end
  -- (Not on Aquilo: he stays there for good reasons and a long time. One ship left with nothing while a hundred and ninety-three packs lay beside a finished rocket, every lab at home stood without a
  -- study, and the next round took a hundred and sixty thousand ticks. The first ones count as well as any: nobody can run out of what has never come.)
  local cold = pack == COLD and st.cfg.cold_first ~= false
  local crew = not cold and h and not h.away and st.cfg.export_first ~= true and not Handoff.spare(t.col, C.PLANET[t.world])
  local starving = X.starved(st, pack) or cold and on_pad(st, pack) + holds(st, pack) < SMALL
  local science = not crew and n >= (starving and SMALL or 200)
  -- (an order of bioflux that has lain there for five minutes goes before even that, once: three urgent flights in a row left it behind, and the captured nest starved)
  local fed = not crew and Biolabs.overdue(st) and Biolabs.pick(st, t, holds, n)
  if fed then return science and n + holds(st, pack) or 0, fed end   -- (and the packs with it, in a rocket of their own: one flight came home with forty-four pieces of it and none of a thousand packs)
  if science and starving and s.urgent_pack == pack then return n + holds(st, pack) end
  local export = Exports.pick(st, t, holds, game.tick) or Biolabs.pick(st, t, holds, n)
  -- (the only rocket went up with eighty pieces of carbon fiber, 890 packs stayed behind, and the next ones reached the labs a hundred and eleven thousand ticks after the last)
  -- (Fulgora's the same: 60 superconductors went up alone, 1,130 packs stayed, and the study of Aquilo stood at two hundredths for want of them, with labs three times as fast as before.)
  if export and science and (X.rots(st, t) or starving or X.short(st, pack)) then return n + holds(st, pack), export end
  return not export and science and n + holds(st, pack) or 0, export
end
-- From planet to planet. (He flew home from each of the inner planets, and only then began to carry the next kit to the silo by hand, a rocket in 5,700 ticks: 143,000 and 121,000 ticks for two of them, and all that
-- time before, his stay of 125,000 to 160,000, a finished rocket stood at home with nobody to load it.) While he is at work on one planet robots load the kit for the next, together with what the first still lacks;
-- the ship picks him up with that aboard and goes on from there.
-- Returns where he is and where he goes next, as indices of trips. Not before the rocket that lifts him is paid for: that comes with a flight of its own.
function X.hop_to(st)
  local s, h = st.ship, st.hand
  -- (Off unless asked for: side by side with the same game without it he landed on Gleba at 1,636,000 and 1,635,000 ticks. The kit takes as long to come up for robots as for him.)
  if st.cfg.hop ~= true or not (h and h.away and s and s.hauler and s.step == "ready") or s.polar or s.no_hop then return end
  local owner, target
  for i, t in ipairs(st.trips) do
    if t.step == "run" and t.col then if t.col.hand and not t.col.hand.away then owner = i end
    elseif t.step == "find" then target = target or i
    elseif t.step ~= "dead" then return end
  end
  if not owner or not target then return end
  local a, b = st.trips[owner], st.trips[target]
  -- (Not from Gleba: its packs rot, and he is wanted at home for the nest. The ship was 150,000 ticks about the kit for Fulgora, and 2,543 packs lay there at 44 percent, not one of them at home at 2,075,000 ticks.)
  if a.world == "gleba" or b.world == "aquilo" or a.revisit or not E.force().technologies[TECH[b.world]].researched or dim(b.world) and not s.big then return end
  local silo = a.col.silo
  if not (silo and silo.valid) or next(Handoff.ride_gap(a.col, C.PLANET[a.world])) and (s.hop or 0) ~= target then return end
  return owner, target
end
function X.hop_load(st, a, b)
  b.col = b.col or C.new(st, b.world)
  if not b.col then b.step = "dead"; return end
  local own, n = {}, 0
  for i, q in pairs(a.col.want or {}) do own[i] = q; n = n + ceil(q / prototypes.item[i].stack_size) end
  local kit, part, _, core, extra = Manifest.kit(C, b.col, max(30, cap(st) - n))
  b.kit, b.part, b.core, b.extra, b.whole = kit, part, core, extra, part == #b.col.queue or nil
  local load, first = {}, {}
  for i, q in pairs(kit) do load[i] = q + (own[i] or 0) end
  for i, q in pairs(own) do load[i] = load[i] or q end
  for i, q in pairs(core) do first[i] = q + (own[i] or 0) end
  E.log{event = "trip", world = b.world, step = "kit", hop = a.world, pieces = {part, #b.col.queue}, kit = kit}
  return load, {}, first, nil
end
-- He is aboard: what a flight home would have ended ends here.
function X.hop_off(st, a)
  local s = st.ship
  local b = st.trips[s.hop]
  for i, t in ipairs(st.trips) do if t == a then s.last = i end end
  for n, q in pairs(b.kit) do b.kit[n] = min(q, holds(st, n)); if b.kit[n] <= 0 then b.kit[n] = nil end end
  st.transfer, s.pick, s.aboard, s.route, s.there, s.home_t, s.load, s.hop = nil, nil, nil, nil, nil, nil, nil, nil
  b.step = "fly"
  E.log{event = "trip", world = b.world, step = "hops", from = a.world}
  orders(st, s, {}, a.world)
  fly(st, b.world)
end
local function depart(st, t)
  if st.ship.hop and st.ship.aboard then X.hop_off(st, t) else fly(st, storage.world or "nauvis") end
end
local function line(st)
  local s = st.ship
  local at = where(st)
  -- the order to leave takes a moment
  if not at or s.to and s.to ~= at then return end
  s.to = nil
  local t = s.route and st.trips[s.route]
  if at == (storage.world or "nauvis") then
    -- (it comes home with next to no magazines, and makes them half as fast again with plates from below: those come up before anything else is decided)
    if not s.home_t then
      s.home_t = game.tick; s.route, t = nil, nil
      local few = 4 * (Ship.KEEP - holds(st, Ship.AMMO))
      orders(st, s, few > 1000 and not (st.hand and not st.hand.away) and {["iron-plate"] = min(1000, few)} or {}, at)
    end
    -- the packs go down first
    for _, n in ipairs(X.PACKS) do if holds(st, n) > 0 and game.tick - s.home_t < 3600 then return end end
    if not t then
      -- the colony that waits for something, or has packs to give
      -- (a colony with a freighter of its own needs the hauler only to fetch the engineer)
      local final = X.final(st)
      local function due(q)
        local pack = final and q.world ~= "aquilo" and q.step == "run" and q.col and C.PLANET[q.world].PACK
        if pack and not s.pick and not (X.starved(st, pack) and (q.col.stock_seen[pack] or 0) >= SMALL) then return false end
        return q.step == "run" and game.tick >= (q.retry or 0) and (not Liner.serves(st, q) or X.rots(st, q)) and worth(st, q) end
      local hop, goal = X.hop_to(st)
      s.hop = goal
      if hop then s.route = hop
      else
        for i, q in ipairs(st.trips) do if i ~= s.last and due(q) then s.route = i end end
        priority_route(st, due)
        if not s.route and st.trips[s.last or 0] and due(st.trips[s.last]) then s.route = s.last end
      end
      if not s.route then
        -- nothing to fly for: what it lacks itself the game asks for by itself
        if s.hauler and st.liner then
          local fix = S.missing(s.p)
          hub(st).request_missing_construction_materials = next(fix) ~= nil
          st.standing = {{"barrel", 4}, {"iron-stick", 64}}
          for n, q in pairs(fix) do st.standing[#st.standing + 1] = {n, q} end
          table.sort(st.standing, function(a, b) return a[1] < b[1] end)
        end
        return
      end
      if s.hauler then hub(st).request_missing_construction_materials = false end
      t = st.trips[s.route]
      if hop then
        s.load, s.soon, s.first, s.rush = X.hop_load(st, t, st.trips[goal])
        if not s.load then s.route, s.hop, s.load = nil, nil, {}; return end
      elseif st.transfer and st.transfer.early and s.pick == s.route then
        -- The colony already has a second rocket. Fetch the passenger
        -- without waiting for the stockpile or for a load of science.
        s.load, s.soon, s.first, s.rush = {}, {}, {}, true
      else
        s.load, s.soon, s.first, s.rush = choose(t, nil, berth(st, t))
      end
      -- (a hauler that brought the whole colony comes back while most of it is still in the hands of robots, on nobody's list. Called urgent, two poles and an inserter sent it off with an empty
      -- hold, and the material of the silo came seventy thousand ticks later)
      if t.whole then s.rush, t.whole = nil, nil end
      s.load_t = game.tick
      -- what asteroids have knocked off comes along with the same order
      -- (what makes it bigger is no part of a flight that fetches somebody: thirty-five thousand ticks went by with new panels going up before the plates for its magazines, and the engineer's
      -- rocket stood ready all that time)
      local fetch = s.growing and st.transfer and st.transfer.early and s.pick == s.route
      local list, fix = {}, fetch and {} or S.missing(s.p)
      s.fix = next(fix) and fix or nil
      for n, k in pairs(s.load) do list[n] = k end
      if t.world == "aquilo" then
        polar_stores(st, list)
        if brewed(st) > 0 then batch(st, list, s.load["iron-plate"] or 0) end
        -- (Rockets made aboard take a hundred and seven ticks each, seventy thousand for one round, while twelve hundred finished ones lay in the chests and all silos stood ready nine tenths of the time.
        -- What home has of them comes up beside those, as long as there are parts to launch with.)
        local lots = st.stock_seen
        if (lots.rocket or 0) >= 200 and (lots["processing-unit"] or 0) >= 300 and (lots["low-density-structure"] or 0) >= 200 then
          list.rocket = max(list.rocket or 0, min(Polar.floor() + 25, holds(st, "rocket") + lots.rocket))
        end
      end
      for n, k in pairs(fix) do list[n] = (list[n] or 0) + k end
      for n, q in pairs(spare(st)) do if holds(st, n) < q / 2 then list[n] = (list[n] or 0) + q end end
      if s.fix and holds(st, Ship.AMMO) < 100 then list[Ship.AMMO] = 200 end
      local few = Ship.KEEP - holds(st, Ship.AMMO) - 25
      if few > 0 and not (s.polar and t.world == "aquilo") then -- (what came up on arrival counts. It was ordered twice, and nine to eighteen stacks of plates nobody had asked for left the concrete of a silo behind)
        list["iron-plate"] = (list["iron-plate"] or 0) + min(1000, max(0, 4 * few - holds(st, "iron-plate"))); s.first["iron-plate"] = s.first["iron-plate"] or 0 end
      s.all, s.crammed, s.asked, s.parted, s.direct, s.rounds, s.mix, s.on, s.on_t = list, nil, nil, nil, nil, 0, nil, nil, game.tick
      E.log{event = "ship", step = "loads", to = t.world, list = s.load, fix = s.fix}
      return
    end
    -- (enough magazines: no more plates for them. The rest of a thousand, no longer of any use, kept the silo from the steel for thirty thousand ticks)
    local own = s.load["iron-plate"] or 0
    if s.all and not (s.polar and t.world == "aquilo") and (s.all["iron-plate"] or 0) > own and holds(st, Ship.AMMO) >= Ship.KEEP - 25 and st.silo.get_inventory(defines.inventory.rocket_silo_rocket).is_empty() then
      s.all["iron-plate"] = own > 0 and own or nil
      if s.asked then orders(st, s, s.all, at, nil, s.first) end
    end
    -- what is not on board yet is kept for it on the ground
    local h_ent = hub(st)
    local held = {}
    if h_ent then for _, i in pairs(h_ent.get_inventory(HUB).get_contents()) do held[i.name] = i.count end end
    -- A pickup can supersede a supply order while rockets are loading.
    -- Never let the ordinary partial-load timeout waive its return ticket.
    local passenger = s.pick == s.route
    local missing, changed
    if passenger then
      missing, changed = Handoff.reserve(s, Handoff.ride_gap(t.col, C.PLANET[t.world]), held)
      if changed and s.asked then orders(st, s, s.all, at, nil, s.first) end
    end
    st.standing = {{"barrel", 4}, {"iron-stick", 64}}
    for n, k in pairs(s.all or {}) do local q = k - (held[n] or 0); if q > 0 then st.standing[#st.standing + 1] = {n, q} end end
    table.sort(st.standing, function(a, b) return a[1] < b[1] end)
    -- (what its own machine still makes rockets of is written anew as they are made: without plates it hung over home for three hundred thousand ticks, seventy-five short)
    if t.world == "aquilo" and s.polar and s.all and brewed(st) > 0 then batch(st, s.all, s.load["iron-plate"] or 0) end
    if t.world == "aquilo" and s.polar and s.all and game.tick - (s.tidied or 0) > 3600 and hub(st).get_inventory(HUB).count_empty_stacks() < 6 then
      s.tidied = game.tick; tidy(st, s.all)
    end
    if s.polar and t.world == "aquilo" and s.all and s.asked and st.cfg.unstick ~= false then X.unstick(st, s, held) end
    -- waits for its orders, but not for ever; for what the colony cannot go on without, twice as long. A silo is of no use before its last slab is
    -- there: for that alone it flies once, full, instead of five times with a few rockets' worth.
    local full, most = true, true
    for n, q in pairs(s.load) do if (held[n] or 0) < q then full = false; break end end
    for n, q in pairs(s.first or {}) do if (held[n] or 0) < q then most = false; break end end
    -- (Sent for a hundred cans of fuel, the ship left twice without them after twenty minutes, a hundred thousand ticks each time, and the engineer stood beside a silo that lacked nothing else)
    local ride = s.hauler and game.tick - s.load_t < 210000 and X.ride_lacks(t.col, s.load, held) or false
    if ride and ride["rocket-fuel"] then st.ride_fuel = game.tick end
    -- (blue chips by the hundred for what a colony builds: the chests beside the silos hand theirs over, see M.lends in workshop.lua. The first plants of Aquilo wait for three hundred and sixty; home made
    -- twelve hundred in a hundred thousand ticks, all of them went into rockets, and four flights in a row left without one)
    if (s.load["processing-unit"] or 0) - (held["processing-unit"] or 0) >= 40 then st.chips_t = game.tick end
    -- (cans for the rockets of Aquilo as well: two hundred were on the list for 700,000 ticks, five flights left without one, and the silos at home kept as many in the chests beside them)
    if t.world == "aquilo" and (s.load["rocket-fuel"] or 0) - (held["rocket-fuel"] or 0) >= 40 then st.ride_fuel = game.tick end
    if X.hurry(s, t) then full = true end
    -- What home has none of is not waited for once the rest is up, if that is at least half of the load.
    if not full and not s.mix and s.rounds > 0 and st.silo.get_inventory(defines.inventory.rocket_silo_rocket).is_empty() then
      local none, up, sum = true, 0, 0
      for n, q in pairs(s.load) do
        local size, got = prototypes.item[n].stack_size, min(q, held[n] or 0)
        up, sum = up + got / size, sum + q / size
        if got < q and (st.stock_seen[n] or 0) > 0 then none = false end
      end
      s.none_t = none and up >= sum / 2 and (s.none_t or game.tick) or nil
      if s.none_t and not ride and game.tick - s.none_t > 3000 then full = true end
    else s.none_t = nil end
    if AUTO and not full and not ride and st.cfg.scraps ~= false then
      local must = {}
      -- (better modules are never what a colony stands still for, though they are next in line when it has nothing else left to build: called urgent, ninety-four of them held the ship for
      -- seventy-two thousand ticks, twice)
      for n, q in pairs(s.first or {}) do if not n:find("%-module") then must[n] = q end end
      for n, q in pairs(t.col and X.silo_open(t) or {}) do must[n] = max(must[n] or 0, min(q, s.load[n] or 0)) end
      s.scrap_t = X.scraps(s.load, held, st.stock_seen, must) and (s.scrap_t or game.tick) or nil
      if s.scrap_t and game.tick - s.scrap_t > X.SCRAPS then full = true end
    else s.scrap_t = nil end
    -- (a wreck stays where it is until it is whole again, but a few panels are not worth more than ten minutes)
    local waited = game.tick - s.load_t
    local broken = s.fix and not s.growing and waited < 36000 and (S.tend(s.p, s.ents) > 0 or next(S.missing(s.p)))
    -- (with his next kit aboard it does not come home again before a dimmer planet: what it grows by goes along, and it builds that on the way)
    if s.hop and s.growing and waited < 90000 and next(S.missing(s.p)) then broken = true end
    -- (a full hold has no room for more magazines)
    local crowded = h_ent.get_inventory(HUB).count_empty_stacks() == 0
    local aloft = s.shot and game.tick - s.shot < 2400   -- a rocket is still on its way up
    -- Nothing has come for a while and nothing is on its way: home does not have the rest, or there is no room for it. (With all but forty red circuits on board, of which home had none,
    -- the ship waited until its time was up.)
    local done = false
    if AUTO and s.asked then
      local on = 0
      -- (what gathers on the ground for a load that is worth a rocket is on its way too)
      for n, q in pairs(s.all) do on = on + (held[n] or 0) + (PART[n] and (held[n] or 0) < q and min(st.stock_seen[n] or 0, WORTH) or 0) end
      if on ~= s.on or any(st, function(x) local pod = x.get_inventory(defines.inventory.rocket_silo_rocket); return pod and not pod.is_empty() or x.transitional_request_target end) then s.on, s.on_t = on, game.tick end
      done = game.tick - s.on_t > 5000
      -- a silo is of no use before its last slab is there, nor before the colony gets its first rocket's fuel and parts
      if done and s.hauler and not s.rush then
        for n, q in pairs(X.silo_open(t)) do if (held[n] or 0) < min(q, s.load[n] or 0) then done = false end end
        if done and waited < 90000 and t.col and not (t.col.silo and t.col.silo.valid and (t.col.silo.rocket_parts or 0) >= 50) then
          for _, n in ipairs{"rocket-fuel", "low-density-structure", "processing-unit"} do
            local need = min(50, s.load[n] or 0)
            if need > 0 and (held[n] or 0) < need then done = false; break end
          end
        end
      end
    end
    local fit = X.fit(st, (crowded or waited > 108000) and X.FULL or (waited > 72000 or done) and X.FIRST or X.OUT, nil, waited < 36000 and not done)
    local silo_busy = AUTO and s.hauler and not s.rush and not done and waited < 210000
    if silo_busy then
      local need_silo = false
      for n, q in pairs(X.silo_open(t)) do if (held[n] or 0) < min(q, s.load[n] or 0) then need_silo = true; break end end
      silo_busy = need_silo
    end
    if ride then done = false end
    -- (what the next base cannot begin without is worth waiting for: nobody brings it after him for sixty thousand ticks)
    if s.hop and not most and waited < 90000 then done = false end
    -- (For packs home runs out of, with a rocket standing ready beside them, it does not wait for the last of its load: it hung over home for 62,000 ticks for a hundred and twenty-two modules to Fulgora.)
    if not done and s.hauler and not s.polar and not s.hop and not ride and t.first and waited > 15000 and t.col and col_ready(t) and t.col.silo.rocket_silo_status == defines.rocket_silo_status.rocket_ready then
      local pack = C.PLANET[t.world].PACK
      done = (t.col.stock_seen[pack] or 0) >= 500 and (X.starved(st, pack) or X.short(st, pack)) or false
    end
    local late = done or not ride and not silo_busy and waited > (not s.rush and 150000 or most and 36000 or 72000)
    if missing or not s.crammed and not (late and fit) and (broken or not full or not fit) then
      if s.asked then
        -- An order says how few are enough, counted when it was written, and the silo waits at the first one it cannot fill. When nothing has come for a
        -- while it is written anew for what is left, with what lies ready at home in front.
        local left, ready = 0, {}
        for n, q in pairs(s.all) do
          local d = q - (held[n] or 0)
          if d > 0 then left = left + d; if (st.stock_seen[n] or 0) >= min(d, LIFT / prototypes.item[n].weight) then ready[n] = true end end
        end
        local half
        if left == s.left then half = X.half(st, s, held) end
        if left ~= s.left then s.left, s.left_t = left, game.tick
        elseif half then
          -- (the next rocket is finished and has no place to stand: what this one holds goes up as it is)
          if half.launch_rocket({type = defines.cargo_destination.station, station = h_ent}) then s.shot, s.left_t, s.box, s.box_two = game.tick, game.tick, nil, nil; E.log{event = "ship", step = "sends", what = "half"} end
        elseif game.tick - s.left_t < 12000 and any(st, X.fed) then return   -- (it is on its way)
        elseif game.tick - s.left_t > (AUTO and 1800 or 6000) and st.silo.rocket_silo_status == defines.rocket_silo_status.rocket_ready and st.silo.get_inventory(defines.inventory.rocket_silo_rocket).is_empty() then
          s.left_t = game.tick
          orders(st, s, s.all, at, nil, ready)
        elseif game.tick - s.left_t > 6000 and any(st, function(x) return x.rocket_silo_status == defines.rocket_silo_status.rocket_ready end) then
          -- Off it goes with all of what was ordered. (The silo tops a rocket up to its full weight: it held everything, and waited for ever for three hundred circuits nobody wanted.)
          for _, silo in ipairs(X.silos(st)) do
          local cargo_in = silo.get_inventory(defines.inventory.rocket_silo_rocket)
          local all = silo.rocket_silo_status == defines.rocket_silo_status.rocket_ready and (silo == st.silo or not cargo_in.is_empty())
          -- (only what this ship ordered: a load for the white platform passed as "all of it", and the hauler took thirty such rockets, 546 panels, in five hundred thousand ticks)
          for _, i in pairs(cargo_in.get_contents()) do all = all and X.ours(s.all[i.name], held[i.name], i.count) end
          if all and silo.launch_rocket({type = defines.cargo_destination.station, station = h_ent}) then s.shot, s.left_t = game.tick, game.tick end
          end
        end
        return
      end
      -- Everything the hub wants stands on its list, and the silo sees to it: robots bring it, small orders share a rocket. (Loads mixed by hand, through two chests and their arms, held a
      -- finished rocket for up to eighteen thousand ticks each when one part was missing, four times a round.)
      if AUTO then st.silo.use_transitional_requests = true; s.asked = true; orders(st, s, s.all, at, nil, s.first); return end
      -- one rocket or three that the silo orders by itself, then the mixed ones
      local parts = {}
      -- (a silo begins with nothing that does not lie there for a whole rocket. Home keeps five hundred plates and was asked for a thousand: twenty thousand ticks of
      -- every round went by like that)
      if not s.direct then
        s.direct = {}
        for n, q in pairs(s.all) do if PART[n] or n == "iron-plate" then s.direct[n] = (st.stock_seen[n] or 0) >= min(q - holds(st, n), LIFT / prototypes.item[n].weight) end end
      end
      for n, ok in pairs(s.direct) do if ok and s.all[n] > holds(st, n) then parts[n] = s.all[n] end end
      if docked(st) and next(parts) and waited < 20000 then
        if not s.parted then s.parted = true; orders(st, s, parts, at) end
        return
      end
      if docked(st) and s.rounds < 4 then
        if s.rounds == 0 and s.slots ~= 0 then orders(st, s, {}, at) end
        if mix(st) or aloft then return end
        -- what did not fit into its rocket goes with another one
        local miss = {}
        for n, q in pairs(s.all) do local d = q - (held[n] or 0); if d > 0 and not PART[n] then miss[n] = d end end
        s.rounds = s.rounds + 1
        if next(miss) then s.mix = pack(miss, s.first, s.soon or {}, st.stock_seen); return end
      end
      -- the rest, and plates for more magazines
      if s.mix then s.mix = {}; mix(st) end
      s.asked = true
      orders(st, s, s.all, at, nil, s.first)
      return
    end
    if s.mix then s.mix = {}; mix(st) end
    if t.world == "aquilo" then
      local _, roles = Polar.tend(s.p, s.ents)
      if not Polar.ready(s.p, s.ents, roles) then
        if brewed(st) > 0 then batch(st, s.all, s.load["iron-plate"] or 0) end
        again(st, s, s.all, at)
        return
      end
    end
    if fit and not broken and not aloft then
      -- Reconsider an empty supply run instead of spending two flights on
      -- a manifest the silo could not fill. A science pickup is useful too.
      if not passenger and next(s.load) then
        local pack = C.PLANET[t.world].PACK
        local useful = min(demand(st, pack), t.col.stock_seen[pack] or 0) >= (X.starved(st, pack) and SMALL or 200)
        for n in pairs(s.load) do if (held[n] or 0) > 0 and (t.col.want[n] or 0) > 0 then useful = true end end
        if not useful and not Exports.pick(st, t, holds, game.tick) then
          t.retry, s.route = game.tick + 3600, nil
          orders(st, s, {}, at)
          return
        end
      end
      s.last, s.home_t, s.gone, t.want_t = s.route, nil, game.tick, nil
      st.standing = {{"barrel", 4}, {"iron-stick", 64}}
      orders(st, s, {}, at)
      fly(st, t.world)
    end
  elseif t and at == t.world then
    local pack = C.PLANET[t.world].PACK
    -- whatever lies ready goes up in one rocket
    if s.post_lift then
      local fit, flee = homeward(st)
      local got_now = holds(st, pack)
      local in_rocket = col_ready(t) and t.col.silo.get_inventory(defines.inventory.rocket_silo_rocket).get_item_count(pack) or 0
      local sum = got_now + (col_ready(t) and t.col.silo.rocket_parts or 0) + in_rocket
      if sum ~= s.post_lift.seen then s.post_lift.seen, s.post_lift.seen_t = sum, game.tick end
      -- Do not abort an actively loading science rocket at 24k ticks (e.g. 860/1000 packs); extend up to 48k while packs keep arriving.
      local cap_t = (in_rocket > 0 and game.tick - s.post_lift.seen_t < 2400) and 48000 or 24000
      local done_lift = flee or got_now >= (s.post_lift.goal or s.post_lift.base + 1) or game.tick - s.post_lift.t > cap_t or game.tick - s.post_lift.seen_t > 6000
      if not done_lift then return end
      if got_now > 0 then t.first = t.first or game.tick end
      E.log{event = "ship", step = "brings", from = t.world, pack = pack, n = got_now}
      s.post_lift, s.there = nil, nil
      orders(st, s, {}, at)
      fly(st, storage.world or "nauvis")
      return
    elseif s.up then
      if not lift(st, t) then return end
      local fit, flee = homeward(st)
      local avail = min(demand(st, pack), t.col.stock_seen[pack] or 0)
      local spare_rocket = col_ready(t) and (t.col.silo.rocket_silo_status == defines.rocket_silo_status.rocket_ready
        or not next(Handoff.ride_gap(t.col, C.PLANET[t.world])))
      -- The passenger is aboard. A small first shipment can reach the labs
      -- before the next freight round, even as the colony builds its next rocket.
      -- (Aquilo's packs always: a flight that fetched only the engineer left eighteen hundred there, and the labs stood without for a hundred and seventy thousand ticks)
      if not s.hop and (not t.first or pack == COLD and avail >= 200) and not flee and fit and spare_rocket and avail >= SMALL
        and hub(st).get_inventory(HUB).count_empty_stacks() >= 5 then
        local base = holds(st, pack)
        s.post_lift = {t = game.tick, base = base, seen = base, seen_t = game.tick, goal = pack == COLD and base + avail or nil}
        orders(st, s, {[pack] = base + avail}, at, min(avail, 200))
        return
      end
    elseif not s.there then
      -- (it does not wait for packs that are not there: every thousand ticks over another planet cost its guns five magazines)
      local n = min(demand(st, pack), t.col.stock_seen[pack] or 0)
      -- A requested pickup reserves the ready rocket for the passenger.
      s.there = game.tick
      s.goal, s.export = return_load(st, t, pack, n)
      if s.export then
        local both = s.goal > 0
        orders(st, s, {[s.export.name] = s.export.target, [pack] = both and s.goal or nil}, at, both and {[s.export.name] = s.export.amount, [pack] = min(n, PACK_LOAD)} or s.export.amount)
        E.log{event = "export", step = "ordered", world = t.world, item = s.export.name, amount = s.export.amount}
      else
        orders(st, s, s.goal > 0 and {[pack] = s.goal} or {}, at, s.goal > 0 and min(n, PACK_LOAD) or nil)
      end
    end
    local open = false
    local kept = s.hop and st.trips[s.hop].kit or {}   -- (what stays aboard for the next planet is not waited for)
    for n in pairs(s.load or {}) do if holds(st, n) > (kept[n] or 0) and (t.col.want or {})[n] then open = true end end
    local got = holds(st, pack)
    local stay = game.tick - s.there
    -- Packs that are on their way into the rocket are waited for, and so is the rocket they need. (Ten robots carry a thousand in twenty thousand ticks: twice the ship left
    -- after eighteen thousand, with seven hundred and forty of them in a rocket on the ground, and came for them again eighty thousand ticks later.)
    local item = s.export and s.export.name or pack
    local sum = holds(st, item)
    local loaded = sum >= (s.export and s.export.target or s.goal)
    if s.export and (s.goal or 0) > 0 then
      loaded = loaded and got >= s.goal; sum = sum + got
      if col_ready(t) then sum = sum + t.col.silo.get_inventory(defines.inventory.rocket_silo_rocket).get_item_count(pack) end
    end
    if col_ready(t) then sum = sum + t.col.silo.rocket_parts + t.col.silo.get_inventory(defines.inventory.rocket_silo_rocket).get_item_count(item) end
    if not s.seen or s.seen.at ~= s.there or s.seen.n ~= sum then s.seen = {at = s.there, n = sum, t = game.tick} end
    local coming = not loaded and game.tick - s.seen.t < 6000 and stay < 60000
    -- it leaves with a full load, or when nothing more comes, but not without magazines for the way
    local fit, flee = homeward(st)
    if flee or (not open and loaded and stay > 1800 or stay > 18000 and not coming) and (fit or stay > 60000 and X.fit(st, 250, 0.5) or stay > 240000) then
      -- A supply pod can empty the hold before the colony can use its contents.
      -- Give local work the same arrival window as a booked passenger's rocket.
      local settling = stay < 5400 and not s.export and got == 0 and s.goal == 0
        and t.col.handoff == "local work" and next(s.load or {})
      if s.export then
        E.log{event = "export", step = loaded and "loaded" or "retry", world = t.world, item = item, aboard = holds(st, item)}
        if loaded then
          t.col.exported = t.col.exported or {}
          t.col.exported[item] = holds(st, item)
        else
          t.export_retry = game.tick + 36000
        end
        s.export = nil
      end
      if got > 0 then t.first = t.first or game.tick end
      if st.trips[s.pick or 0] == t and not s.aboard then
        if s.slots ~= 0 then orders(st, s, {}, at) end
        -- Stock can change en route. Keep the pickup, but let the only
        -- supply ship fetch its missing ingredients rather than orbit forever.
        -- (what has just been thrown off is in the air for a while, on nobody's list: twice the hauler left for parts of which the rocket was built a minute later)
        if open or not s.bare or s.bare[1] ~= s.there then s.bare = {s.there, game.tick} end
        -- (Fifty parts are a rocket: it stands in a minute. One ship left at the very tick they were complete, and the engineer waited 65,000 for the next.)
        if not flee and (stay < 5400 or open or stay < 40000 and (t.col.silo.rocket_parts or 0) >= 50 or game.tick - s.bare[2] < 5400 or not next(Handoff.ride_gap(t.col, C.PLANET[t.world]))) then
          lift(st, t)
          return
        end
        E.log{event = "trip", world = t.world, step = "resupply pickup", parts = t.col.silo.rocket_parts}
      elseif not s.pick and not s.hop and not X.hop_to(st) and not flee and stay < 18000 and t.col.hand and not t.col.hand.away and col_ready(t)
        and (settling or #(t.col.queue or {}) <= 1) and not next(Handoff.ride_gap(t.col, C.PLANET[t.world])) then
        -- Final supply visit just finished installing/funding the silo while the next planet is already discovered: hold briefly for pickup instead of a full empty round trip.
        local next_ready = false
        for _, q in ipairs(st.trips) do
          if q.step == "find" then next_ready = E.force().technologies[TECH[q.world]].researched; break end
        end
        if next_ready then return end
      end
      -- (with his next kit aboard it waits for him, as long as its magazines last)
      if s.hop and not s.aboard and not flee and stay < X.HOLD then return end
      if s.hop and not s.aboard then s.hops = (s.hops or 0) + 1; s.no_hop = s.hops >= 2 or nil; s.hop = nil end
      E.log{event = "ship", step = "brings", from = t.world, pack = pack, n = got}
      s.there = nil
      orders(st, s, {}, at)
      depart(st, t)
    end
  end
end

-- Passenger scheduling is independent of the next survey. Even the last
-- planet may have to send the engineer back to a stalled earlier colony.
local function transfer(st)
  local s, h, r = st.ship, st.hand, st.transfer
  if not h then return false end
  if r then
    if not s.aboard and not s.up and r.step == "fetch" then
      local q = st.trips[s.pick]
      if not q then st.transfer = nil; return false end
      local c = q.col
      local ok = c.silo and c.silo.valid
      -- (It was ready when the ship was called. An animal passing by, a dark minute or a pause of the machines is no reason to send it back: pickups were called off for
      -- those seven times in three games, and one engineer stood on Fulgora for half a million ticks. What lasts is.)
      if ok and r.early then
        ok, c.handoff = Handoff.ready(c, C.PLANET[q.world], game.tick)
        r.doubt = not ok and (r.doubt or game.tick) or nil
        ok = ok or game.tick - r.doubt < 18000
      end
      if not ok or game.tick - r.start > 180000 then
        -- Reopen the silo and give the engineer back to the local planner.
        if c.silo and c.silo.valid then c.silo.use_transitional_requests = true end
        c.hand.walk_to, c.hand.there, st.transfer, s.pick = nil, nil, nil, nil
        E.log{event = "trip", world = q.world, step = "pickup cancelled", why = c.handoff}
        return false
      end
      if s.route == s.pick and s.there and ((s.goal or 0) > 0 or s.export) then
        s.goal, s.export = 0, nil
        orders(st, s, {}, where(st))
      end
    end
    step[r.step](st, r)
    if r.step == "fetch" then line(st) end
    return true
  end
  local target, owner, rescue
  for i, t in ipairs(st.trips) do
    if t.step == "find" then target = target or t
    elseif t.step == "run" and t.col then
      local c = t.col
      if c.hand and not c.hand.away then owner = i end
      if c.rescue and game.tick - c.rescue >= 1800 and (not rescue or c.rescue < rescue.col.rescue) then rescue = t end
    elseif t.step ~= "dead" then return false end
  end
  if rescue and not h.away and at_home(st) and not s.to and pending(st) == 0 then
    -- No second pad, survey or colony. Reuse board, ride and pod descent.
    if s.slots ~= 0 then orders(st, s, {}, where(st)) end
    rescue.revisit, rescue.step, rescue.wait_t = true, "board", nil
    s.route, s.home_t = nil, nil
    E.log{event = "trip", world = rescue.world, step = "rescue"}
    return true
  end
  if not owner or not h.away then return false end
  local q = st.trips[owner]
  local c = q.col
  local early_home = target and target.world == "aquilo" and (q.first or q.world ~= "gleba") and st.cfg.handoff ~= false
    -- (nor is he kept until somebody has fetched the first packs: with Fulgora last that took from 1,937,000 to 2,273,000 ticks, and the nest for the biolabs waited for him)
    -- (the fiber is Gleba's: with Fulgora last he stood there from 1,950,000 ticks until Aquilo was found, 1,400,000 later. Nobody caught a nest, and not one biolab was built)
    and (q.world ~= "gleba" or not Exports.on(st.cfg) or (c.fiber and (c.fiber.done or c.fiber.blocked or (c.role and c.role.fiber and c.role.fiber.valid))))
  if not rescue and not c.repaired and not early_home and not (target and E.force().technologies[TECH[target.world]].researched) then return false end
  local ready = false
  if st.cfg.handoff ~= false then ready, c.handoff = Handoff.ready(c, C.PLANET[q.world], game.tick) end
  if not ready and not (c.idle and q.first and c.silo and c.silo.valid) then return false end
  if c.repaired and not ready then return false end
  -- (the ship comes with the next kit, or not at all: called now it would fly out empty)
  if X.hop_to(st) and not (s.hop and (s.to == q.world or where(st) == q.world)) then return false end
  if at_home(st) and not s.to and (s.route ~= owner or ready) then s.route = nil end
  s.pick = owner
  -- This includes the scheduled liner's orders, even if it got here first.
  c.silo.use_transitional_requests = false
  st.transfer = {world = q.world, step = "fetch", start = game.tick, early = ready}
  E.log{event = "trip", world = q.world, step = "pickup", early = ready, queue = #c.queue, active = #c.active}
  return false
end

-- Whoever dies wakes up at the landing site, or at home beside the mall, ten seconds later and with empty pockets.
local function respawn(st)
  local h = st.hand
  if not h or h.c.valid then return end
  h.dead_t = h.dead_t or game.tick
  if game.tick - h.dead_t < 600 then return end
  h.dead_t = nil
  local far
  for _, t in ipairs(st.trips or {}) do if t.col and t.col.landed and t.col.hand and not t.col.hand.away then far = t.col end end
  h.stats.died = (h.stats.died or 0) + 1
  if far then h.c = C.respawn(far)
  else
    local at = st.ports[1]
    h.c = E.surface().create_entity{name = "character", position = E.surface().find_non_colliding_position("character", {at.x, at.y}, 40, 0.5), force = E.force()}
    h.goal, h.path, h.dig, h.dig_e = nil, nil, nil, nil
  end
  E.log{event = "respawn", world = h.c.surface.name}
end
-- Solid fuel for Aquilo. At home every piece of it goes into the chests that rocket fuel is made from: seven hundred and fifty lay in those, four in the open, and a ship can only order what lies in the
-- open. Six loads in a row left without the hundred they asked for, no fluoroketone came of it, and after 196 packs the labs stood for eight hundred thousand ticks. While the
-- ship lies over home and still lacks some of it those chests ask for none. (Not all the time: let go they take all that lies free at once, and a stock of a hundred kept them shut for half of the time.)
local SOLID = "solid-fuel"
function X.set_aside(st)
  if st.cfg.set_aside == false then return end
  local s, o = E.surface(), st.ship
  local lack = o and o.p and o.p.valid and at_home(st) and o.all and (o.all[SOLID] or 0) - holds(st, SOLID) or 0
  local hold = lack > 0
  if hold == (st.fuel_aside or false) then return end
  st.fuel_aside = hold
  local n = 0
  for _, c in pairs(s.find_entities_filtered{name = "requester-chest", force = "player"}) do
    local point = c.get_requester_point()
    for _, sec in pairs(point and point.sections or {}) do
      local own = false
      for i = 1, sec.filters_count do local f = sec.get_slot(i); own = own or f and f.value and f.value.name == SOLID or false end
      if own then sec.active = not hold; n = n + 1 end
    end
  end
  E.log{event = "ship", step = "sets aside", what = SOLID, on = hold, lack = lack, chests = n}
end
function X.tick(st)
  if not st.cfg.planets or not (st.silo and st.silo.valid) then return end
  receive(st)
  if (game.tick - st.t0) % 600 == 0 then
    if st.ship and st.ship.polar or st.polar_yard then Polar.tune(E.force().technologies["physical-projectile-damage-7"].level) end
    for _, world in ipairs(st.cfg.planets) do if world == "aquilo" then Nuclear.tick(st); Rocketry.tick(st); if st.trips then X.set_aside(st) end end end
  end
  if not (st.miles.space or st.cfg.bench == "planets") then
    if st.hand and not st.ship and not st.ship_parts and game.tick % 600 < st.cfg.plan_every then ship(st) end
    return
  end
  respawn(st)
  if st.hand and not st.hand.c.valid then return end
  if st.trips then for _, t in ipairs(st.trips) do if t.col and t.col.landed then C.tick(st, t.col) end end end
  if (game.tick - st.t0) % 60 >= st.cfg.plan_every or (game.tick - st.t0) % st.cfg.plan_every ~= 0 then return end
  if not st.trips then st.trips = {}; for i, w in ipairs(st.cfg.planets) do st.trips[i] = {world = w, step = "find"} end end
  import(st)
  Exports.receive(st)
  if Exports.leave then Exports.leave(st) end
  import_late(st)
  X.move_over(st)
  if game.tick % 60 < st.cfg.plan_every and (st.liner or st.ship and st.ship.step == "ready") then
    supply({ship = st.liner or st.ship})
    Liner.tick(st, X)
    PolarYard.tick(st, X)
    PolarYard.early(st)
    Edge.yard(st, X)
  end
  if st.pad_outer and game.tick % 600 < 60 then arrive(st) end
  launch(st)
  if st.hand and not st.hand.away then
    local free = pending(st) == 0 or st.liner and st.liner.multi and not X.busy(st)
    for i, x in ipairs(X.silos(st)) do x.use_transitional_requests = i > 1 and st.ship and st.ship.bulk ~= nil or not not free and not (st.ship and st.ship.mix) end
  end
  if st.ship and st.ship.p and not st.ship.p.valid then E.log{event = "ship", step = "lost"}; st.ship = nil; return end
  ground(st)
  if not st.ship or st.ship.step ~= "ready" then ship(st); return end
  supply(st)
  if st.ship.polar then
    Polar.tend(st.ship.p, st.ship.ents)
    -- (not from the plates a colony waits for: for the sake of two of them another rocket went up)
    if hub(st) and not st.ship.edge and st.cfg.polar_brew ~= false then
      Edge.brew(st.ship.p, st.ship.ents, {rocket = holds(st, "iron-plate") > (st.ship.kept or 0) + 1 and Polar.stores.rocket or 0})
    end
  end
  if game.tick % 600 < 60 then ease(st) end
  -- what asteroids have knocked off is marked at once; the platform puts it back from what it carries
  if game.tick % 300 < 60 and hub(st) and S.tend(st.ship.p, st.ship.ents) > 0 then
    local n = S.lay(st.ship.p, st.ship.ents, st.ship.tiles)
    if n > 0 then E.log{event = "ship", step = "mends", pieces = n, at = where(st)} end
  end
  if game.tick % 600 < 60 and hub(st) then grow(st); if st.ship.step ~= "ready" then return end end
  -- two speed modules for the machine that makes the magazines: the platform puts in what a proxy asks for
  if not st.ship.sped and hub(st) and holds(st, "speed-module") >= 2 then
    for _, m in pairs(st.ship.p.surface.find_entities_filtered{name = "assembling-machine-2"}) do if m.position.x < 4 then   -- (the one that works from the hub: the other waits for its furnaces)
      local k, list = m.get_module_inventory().index, {}
      for i = 0, 1 do list[#list + 1] = {inventory = k, stack = i, count = 1} end
      st.ship.p.surface.create_entity{name = "item-request-proxy", position = m.position, force = m.force, target = m, modules = {{id = {name = "speed-module"}, items = {in_inventory = list}}}}
      st.ship.sped = true
    end
    end
  end
  -- plates that a colony is waiting for are not for magazines
  local kept = 0
  for _, t in ipairs(st.trips) do if t.kit and t.step ~= "run" and not t.revisit then kept = t.kit["iron-plate"] or 0 end end
  if kept == 0 and st.ship.route and not (st.ship.there and game.tick - st.ship.there > 3600) then kept = st.ship.load and st.ship.load["iron-plate"] or 0 end
  S.spare(st.ship.ents, "iron-plate", kept)
  st.ship.kept = kept
  gather(st)
  if st.cfg.export_kit and (st.transfer and st.transfer.early or st.hand and st.hand.away and not (at_home(st) and st.ship.route)) then
    -- While the pilot is away or returning, pre-stage the next planet's bootstrap at home.
    -- These are ordinary mall reservations; merge without displacing active hauler cargo.
    for _, t in ipairs(st.trips) do
      if t.step == "find" then
        local merged = {}
        st.standing = st.standing or {{"barrel", 4}, {"iron-stick", 64}}
        for _, q in ipairs(st.standing) do merged[q[1]] = max(merged[q[1]] or 0, q[2]) end
        for _, item in ipairs(C.PLANET[t.world].OPEN) do
          if not K.locked(item[1]) then merged[item[1]] = max(merged[item[1]] or 0, item[2]) end
        end
        local list = {}
        for n, q in pairs(merged) do list[#list + 1] = {n, q} end
        table.sort(list, function(a, b) return a[1] < b[1] end)
        st.standing = list
        break
      end
    end
  end
  if transfer(st) then return end
  -- A return to an existing colony takes precedence over a fresh survey.
  for _, t in ipairs(st.trips) do
    if t.revisit then step[t.step](st, t); return end
  end
  -- one journey at a time; the line runs in between
  for _, t in ipairs(st.trips) do
    if step[t.step] then
      local was = t.step
      step[was](st, t)
      if was == "commission" or (t.step ~= "find" and t.step ~= "fetch") then return end
      if t.world == "aquilo" and st.ship.polar and E.force().technologies[TECH.aquilo].researched then return end
      break
    end
  end
  if pending(st) == 0 and Edge.tick(st, X) then return end
  -- (what lies ready first, and while one waits for a part two more of what lies ready. One load of sixty-three small things kept a finished rocket empty for forty-five thousand ticks, with the steel,
  -- the chips, the engines and the bricks of the same kit beside it: eighteen rockets of it went up only after the planet was found.)
  if preload(st, nil, true) == 0 and pending(st) == 0 then preload(st, nil, false) end
  line(st)
end
-- A pod that came down without a pad leaves its load in a box.
function X.delivered(st, e)
  local r = st.transfer
  if r and r.pod and r.pod == e.cargo_pod then
    r.down, r.pod = {x = e.cargo_pod.position.x, y = e.cargo_pod.position.y}, nil
    return
  end
  for _, t in ipairs(st.trips or {}) do
    if t.pod and e.cargo_pod == t.pod then t.down = {x = e.cargo_pod.position.x, y = e.cargo_pod.position.y}; t.pod = nil
    elseif t.step == "drop" then
      local b = e.spawned_container
      if b and b.valid and b.surface.name == t.world and b.get_inventory(defines.inventory.chest) and not t.box then t.box = {n = b.name, x = b.position.x, y = b.position.y, e = b} end
    end
  end
end
function X.died(st, e)
  for _, t in ipairs(st.trips or {}) do if t.col and e.surface.name == t.world then C.died(t.col, e) end end
end
function X.report(st)
  local s = st.ship
  if not s then return nil end
  local rocket = st.silo.valid and st.silo.get_inventory(defines.inventory.rocket_silo_rocket)
  local o = {step = s.step, sent = st.flights, pending = pending(st), launch = (st.launch or 0) + (st.launch_two or 0), silo = st.silo.valid and st.silo.rocket_silo_status, twin = X.silos(st)[2] and X.silos(st)[2].rocket_silo_status, cargo = rocket and rocket.get_contents() or nil, open = {}, line = {route = s.route, to = s.to, home = s.home_t and game.tick - s.home_t, there = s.there and game.tick - s.there, load = s.load}}
  -- what the next rocket still lacks, and what else is open
  for _, id in ipairs(st.queue) do local u = st.units[id]; if u.kind == "freight" and not o.lacks then
    o.lacks = {}
    for n, q in pairs(u.bom) do if (st.stock_seen[n] or 0) < q then o.lacks[n] = {q, st.stock_seen[n] or 0} end end
  end end
  for i = 1, min(6, #st.active) do local u = st.units[st.active[i]]; o.open[i] = {u.kind, u.loads, game.tick - u.placed} end
  if hub(st) then
    o.free = hub(st).get_inventory(HUB).count_empty_stacks()
    o.at, o.fuel, o.hub = where(st) or "flight", floor(s.p.surface and fuel(st) or 0), {}
    for _, i in pairs(hub(st).get_inventory(HUB).get_contents()) do o.hub[i.name] = i.count end
  end
  -- what turrets hold and what does not run, for the log
  if hub(st) and s.step == "ready" then
    o.guns = {}
    for _, t in pairs(s.p.surface.find_entities_filtered{type = "ammo-turret"}) do o.guns[#o.guns + 1] = t.get_inventory(defines.inventory.turret_ammo).get_item_count() end
  end
  -- (a ship that has waited at home for long: what its hub asks for, and how few are enough)
  if s.home_t and game.tick - s.home_t > 40000 and hub(st) and s.m_section then
    local sec = manual_section(hub(st).get_requester_point(), s.m_section)
    o.asks = {}
    for i = 1, sec and s.slots or 0 do local f = sec.get_slot(i); if f and f.value then o.asks[f.value.name] = {f.min, f.minimum_delivery_count} end end
  end
  -- (what robots can take of these, and what the network counts)
  local net = st.silo and st.silo.valid and st.silo.surface.find_logistic_network_by_position(st.silo.position, st.silo.force)
  if net then o.supply = {}; for n in pairs(PART) do o.supply[n] = {X.supply(net, n), net.get_item_count(n)} end end
  o.trips, o.liner, o.polar_yard = {}, Liner.report(st), PolarYard.report(st)
  o.edge = Edge.report(st)
  if Exports.enabled(st) then
    local world, item, missing = Exports.gap(st, holds)
    o.industrial = {from = world, item = item, missing = missing, loading = s.export}
  end
  if s.mix and docked(st) then
    o.mix = {n = #s.mix, open = s.mix[1] and s.mix[1].open, items = s.mix[1] and s.mix[1].items}
    for i, q in ipairs(st.dock) do o.mix[i] = {arm = q.arm.e.status, energy = q.arm.e.energy, chest = q.chest.e.get_inventory(defines.inventory.chest).get_contents(), net = q.chest.e.logistic_network and q.chest.e.logistic_network.network_id, held = q.arm.e.held_stack.valid_for_read and q.arm.e.held_stack.name} end
  end
  for i, t in ipairs(st.trips or {}) do o.trips[i] = {t.world, t.step, t.col and t.col.landed and C.report(t.col) or nil} end
  o.received, o.bare = st.received, st.bare
  -- (Gleba's packs wherever they lie, and how fresh they are. What is lost in a hundred thousand ticks is all of them over 2.16, whatever is used first: they lose worth in a straight line for an hour.)
  local function look(name, inv)
    if not inv then return end
    local n, w = 0, 0
    for i = 1, #inv do local q = inv[i]; if q.valid_for_read and q.name == AGRI then n = n + q.count; w = w + q.count * (1 - q.spoil_percent) end end
    if n > 0 then o.fresh = o.fresh or {}; local f = o.fresh[name] or {0, 0}; o.fresh[name] = {f[1] + n, floor(100 * (f[2] * f[1] / 100 + w) / (f[1] + n) + 0.5)} end
  end
  pcall(function()
    for _, t in ipairs(st.trips or {}) do local c = t.world == "gleba" and t.col and t.col.landed and t.col; if c then
      local x = c.role and c.role.packs
      look("gleba", x and x.valid and x.get_inventory(defines.inventory.chest))
      look("rocket", c.silo and c.silo.valid and c.silo.get_inventory(defines.inventory.rocket_silo_rocket))
    end end
    look("ship", hub(st) and hub(st).get_inventory(HUB))
    look("liner", st.liner and st.liner.p and st.liner.p.valid and st.liner.p.hub and st.liner.p.hub.get_inventory(HUB))
    look("pad", st.pad and st.pad.valid and st.pad.get_inventory(defines.inventory.cargo_landing_pad_main))
    for _, l in pairs(E.surface().find_entities_filtered{name = {"lab", "biolab"}}) do look(l.name, l.get_inventory(defines.inventory.lab_input)) end
  end)
  return o
end
return X
