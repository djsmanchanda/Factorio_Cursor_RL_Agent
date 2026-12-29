-- Path: forge/belt/liner.lua | Purpose: Recurring supplies and science for the inner colonies, independent of the passenger ship.
--
-- The hauler takes the engineer and everything the colony begins with. While it is away the silo at home has a rocket standing ready and nothing to send, so that is when this ship is
-- built, as soon as the material of the colony's own silo is on its way (both take processing units, and at home those are the shortest): a blueprint round a new hub, and the game itself asks for the missing building material and packs it, mixed, into rockets. Whatever the hauler loads goes first.
-- Each round trip gets a two-stop schedule, chosen only at home. The game leaves as soon as all that the planet below should give is aboard, with
-- magazines and fuel for the way. What asteroids knocked off counts as a request too, so it does not leave with a hole in it. (Two conditions of the game that look right are not: `fuel_full` never comes
-- true with chemical plants that pump straight into the thruster, and `damage_taken` makes a ship leave because it was hit.)
local E = require("engine")
local S = require("space")
local Ship = require("ship")
local C = require("colony")
local ok_exp, Exports = pcall(require, "exports")
local Biolabs = require("biolabs")
Exports = ok_exp and Exports or {}
local L = {}
local max, min, ceil, floor = math.max, math.min, math.ceil, math.floor
local PACKS, FEW, SMALL, HOLD, TILE, STARTER = 1000, 200, 50, 20, "space-platform-foundation", "space-platform-starter-pack"

local function home() return storage.world or "nauvis" end
local function at(o) return o.p.space_location and o.p.space_location.name end
-- The hauler hangs over home and loads: its rockets go first.
local function busy(st)
  local s = st.ship
  return st.silo.use_transitional_requests == false or s and s.p and s.p.valid and at(s) == home() and s.route and s.to ~= home() or false
end
-- Is a landing kit going up? The hauler has no route then, so between two of its rockets the silo looks free, and this ship slipped its own orders into every gap: from the same save the kit for Fulgora
-- was aboard after 107,000 ticks when it kept still, and not after 189,000 when it ordered by name beside it.
local KIT = {kit = true, board = true, ride = true, wait = true}
local function kitting(st) for _, t in ipairs(st.trips or {}) do if KIT[t.step] then return true end end return false end
-- What the mall has ready for it on the ground.
local function ground(st, want)
  -- A paused liner cannot spend its reservation while a manual load owns
  -- the silo. Keep that stock available to the engineer until it reopens.
  if st.liner.multi and busy(st) then st.standing_more = {}; return end
  local l = {}
  for n, q in pairs(want) do if q > 0 then l[#l + 1] = {n, q} end end
  table.sort(l, function(a, b) return a[1] < b[1] end)
  st.standing_more = l
end
-- What lies ready for its next stop, while it is under way: a rocket the engineer loads now may take of that.
-- (The mall's chests hold about a thousand plates, and the last list still claimed as many: loads for Gleba and Fulgora waited beside a ready silo for up to two million ticks.)
function L.lends(st) local o = st.liner; return o and o.step == "run" and o.p and o.p.valid and at(o) ~= home() or false end
-- Keep standing orders out of the home build. A rocket for the hauler can spend the
-- hauler's own reservation, plus the liner's share only while the liner is away.
function L.reserve(st, left)
  local order, lent, away = {}, {}, L.lends(st)
  for i, list in ipairs{st.standing or {}, st.standing_more or {}, st.standing_yard or {}, st.standing_early or {}} do
    for _, q in ipairs(list) do
      local n, count = q[1], q[2]
      local have = min(left[n] or 0, count)
      if have > 0 then
        left[n] = left[n] - have
        if i == 1 or i == 3 or away then lent[n] = (lent[n] or 0) + have end
      end
      if count > have then order[#order + 1] = {n, count - have} end
    end
  end
  return order, lent
end
function L.borrow(lent, left, bom)
  for n, q in pairs(bom) do
    local k = min(lent[n] or 0, q - (left[n] or 0))
    if k > 0 then left[n], lent[n] = (left[n] or 0) + k, lent[n] - k end
  end
end
-- Release a shared stop on departure, so the hauler can collect industrial
-- exports while this load is still on its way home. Old saves used route one.
function L.serves(st, t)
  local o = st.liner
  return o and o.step == "run" and not o.inbound and o.p and o.p.valid and st.trips and st.trips[o.route or 1] == t or false
end

local function running(t)
  return t and t.world ~= "aquilo" and t.step == "run" and t.col and t.col.landed and t.col.want
end
local function taken(st, i)
  local s = st.ship
  return s and (s.pick == i or s.to == st.trips[i].world or s.route == i and s.to ~= home())
end
local function dim(world)
  local loc = prototypes.space_location
  return loc and loc[world].solar_power_in_space < loc[home()].solar_power_in_space
end

local function has(n, q, how) return {type = "item_count", compare_type = how or "and", condition = {first_signal = {type = "item", name = n}, comparator = ">=", constant = q}} end
local function after(ticks) return {type = "time", ticks = ticks, compare_type = "or"} end
-- (`or` begins a new group of conditions. One thing home cannot make must not hold the ship for ever, and over the colony its guns eat what its furnaces make)
-- (at home it stays a minute at least: with nothing to load it left in the moment it came, and carried the same packs to and fro for two million ticks)
function L.schedule(world, X)
  local all = {type = "all_requests_satisfied", compare_type = "and"}
  local gleba = world == "gleba"
  return {
    {station = home(), wait_conditions = {{type = "time", ticks = 3600, compare_type = "and"}, all, has(Ship.AMMO, X.OUT), has("carbon", 40), has("iron-ore", 40), has("ice", 20), after(gleba and 18000 or 60000), has(Ship.AMMO, X.FULL), has("carbon", 40), has("iron-ore", 40), has("ice", 20)}},
    {station = world, wait_conditions = {{type = "time", ticks = gleba and 3600 or 7200, compare_type = "and"}, all, has(Ship.AMMO, X.BACK), after(gleba and 24000 or 60000), has(Ship.AMMO, 350), after(gleba and 48000 or 120000)}},
  }
end
-- What the colony lacks, the lightest orders first, as far as the hold goes; what the hauler is bringing is not ordered twice.
function L.load(st, col, X, prior)
  local s, names, list, room, coming = st.ship, {}, prior or {}, HOLD, {}
  for n, q in pairs(list) do room = room - ceil(q / prototypes.item[n].stack_size) end
  -- (what it is loading, or still has aboard. By its last order alone the parts of a rocket counted as on their way for a hundred thousand ticks, while the packs lay beside an empty silo)
  local trip = s and st.trips[s.route or 0]
  if trip and trip.col == col and s.to ~= home() then
    if busy(st) then coming = s.load or {} else for n in pairs(col.want or {}) do coming[n] = X.holds(st, n) end end
  end
  for n, q in pairs(col.want or {}) do if q > (coming[n] or 0) then names[#names + 1] = n end end
  local function stacks(n) return ceil((col.want[n] - (coming[n] or 0)) / prototypes.item[n].stack_size) end
  table.sort(names, function(a, b) local p, q = stacks(a), stacks(b); if p ~= q then return p < q end return a < b end)
  for _, n in ipairs(names) do
    local size = prototypes.item[n].stack_size
    local old = list[n] or 0
    local k = min(col.want[n] - (coming[n] or 0), (room + ceil(old / size)) * size)
    if k > old then list[n] = k; room = room + ceil(old / size) - ceil(k / size) end
  end
  return list
end

-- Writes a list of requests only when it is another one, or when nothing has come of it for a while: a silo that is being loaded for a request begins anew when the request is written again.
-- (Written every ten seconds not one plate came up in twenty thousand ticks, with a rocket standing ready.)
local function order(st, view, memo, list, from, least, X)
  local names, key, sum = {}, {}, 0
  for n in pairs(list) do names[#names + 1] = n end
  table.sort(names)
  for i, n in ipairs(names) do key[i] = n .. list[n]; sum = sum + X.holds(view, n) end
  key = #key > 0 and from .. " " .. table.concat(key, " ") or ""
  local s = st.silo
  if sum ~= memo.sum or from == home() and (s.rocket_silo_status ~= defines.rocket_silo_status.rocket_ready or not s.get_inventory(defines.inventory.rocket_silo_rocket).is_empty()) then memo.sum, memo.t = sum, game.tick end
  if key == memo.key and (from ~= home() or key == "" or game.tick - memo.t < 6000) then return end
  memo.key, memo.t = key, game.tick
  X.orders(view, memo, list, from, least)
end
-- A full Nauvis pad can leave several different sciences aboard between stops.
-- Keep a single shared allowance for them and never displace the next supply load.
-- Each kind may fill a rocket. (With one allowance for all, 750 metallurgic packs that home had no use for left room for 250 of the kind the labs stood without.)
local function science(st, view, t, X)
  if view.ship.multi and not (t.col.silo and t.col.silo.valid) then return 0 end
  local pack = C.PLANET[t.world].PACK
  if t.world == "gleba" and X.eats and not X.eats(st) or X.learnt and X.learnt(st) then return 0 end
  local room = 2 * PACKS
  for _, q in ipairs(st.trips) do
    if q.col then room = room - X.holds(view, C.PLANET[q.world].PACK) end
  end
  room = min(room, PACKS - X.holds(view, pack))
  -- (What lies at home when it leaves is eaten by the time it is back. Two of five flights to Gleba came home empty: the other ship had just brought a thousand.)
  if (view.ship.multi or st.cfg and st.cfg.export_kit) and st.pad and st.pad.valid and not (t.world == "gleba" and st.bio_on and X.rots and X.rots(st, t)) then
    local pad = st.pad.get_inventory(defines.inventory.cargo_landing_pad_main)
    room = min(room, (X.hoard and X.hoard(st, pack) and 2 or 1) * PACKS - pad.get_item_count(pack) - X.holds(view, pack))
  end
  return min(room, (t.col.stock_seen or {})[pack] or 0)
end

-- Round robin over colonies with work. A failed load takes a turn too.
-- Neither a continuously hungry colony nor an empty silo can pin the route.
-- (`X.rots`: packs that spoil are fetched by both ships in turn)
local function available(st, i, X)
  local t = st.trips[i]
  return running(t) and t.col.pad and t.col.pad.valid and (not taken(st, i) or X.rots and X.rots(st, t))
end
local function armory_pick(st, view, t, X)
  local first = Exports.pressing and Exports.pressing(st, t, function(n) return X.holds(view, n) end)
  if first then return first end
  if not Exports.liner_pick then return nil end
  return Exports.liner_pick(st, t, function(n) return X.holds(view, n) end)
end
-- Bioflux rides along with the packs and never sends the ship.
local function flux_pick(st, view, t, X)
  return Biolabs.liner_pick(st, t, function(n) return X.holds(view, n) end)
end
-- Can the colony send its packs up with what it has and what is aboard? (Twice in a row the ship reached Gleba without processing units: its silo had one part of fifty, and nine hundred
-- packs rotted on the ground while it hung there and flew home empty.)
local function lifts(view, t, X)
  local silo = t.col.silo
  if not (silo and silo.valid) then return true end
  if silo.rocket_silo_status == defines.rocket_silo_status.rocket_ready then return true end
  local P = C.PLANET[t.world]
  local lack = ceil((50 - (silo.rocket_parts or 0)) / (1 + (silo.productivity_bonus or 0)))
  for n, q in pairs(P.stock and P.stock(t.col) or P.STOCK or {}) do
    if q - min(q, (t.col.want or {})[n] or 0) + X.holds(view, n) < lack then return false end
  end
  return true
end
-- What makes a call worth the flight: packs home has room for, exports, or parts for the colony. Parts of its rocket count only if home has room for what that rocket would bring.
-- (Vulcanus always lacks a little fuel. Every other flight went there, seventeen in a row on one map, and came back with the packs it had left with.)
local function due(st, view, t, X)
  -- (Once everything is learnt only for what the guns are made of, and for nothing when those are ready: every flight takes two or three rockets that the ship for the Edge waits for, and one went to Fulgora
  -- with nine belts.)
  if X.learnt and X.learnt(st) then
    for _, q in ipairs(st.trips) do if q.world == "aquilo" and q.col and q.col.armory and q.col.armory.ready then return t.world == "gleba" and Exports.hull and Exports.hull(st) > 0 and armory_pick(st, view, t, X) ~= nil or false end end
    return armory_pick(st, view, t, X) ~= nil
  end
  if science(st, view, t, X) >= FEW or armory_pick(st, view, t, X) then return true end
  local P = C.PLANET[t.world]
  local parts = P.stock and P.stock(t.col) or P.STOCK or {}
  for n in pairs(t.col.want or {}) do if not parts[n] then return true end end
  if not next(t.col.want or {}) then return false end
  local pad = st.pad and st.pad.valid and st.pad.get_inventory(defines.inventory.cargo_landing_pad_main).get_item_count(P.PACK) or 0
  return PACKS - pad - X.holds(view, P.PACK) >= FEW
end
local URGED = 3
local function next_stop(st, o, view, X)
  local function open(i) return available(st, i, X) and (o.retry ~= i or game.tick >= o.retry_t) end
  -- First where the pack comes from that the labs stand without, three times out of four: a flight takes sixty thousand ticks and the labs are through with a load in thirty. Of two such
  -- colonies the one it did not just come from. (Every second flight only: a pack was on average half rotten when it reached a lab.)
  for i, t in ipairs(st.trips) do
    if i ~= o.last and open(i) and Exports.pressing and Exports.pressing(st, t, function(n) return X.holds(view, n) end) then
      E.log{event = "liner", step = "urged", to = t.world, why = "holmium"}
      return i
    end
  end
  for i, t in ipairs(st.trips) do
    local pack = C.PLANET[t.world] and C.PLANET[t.world].PACK
    if pack and i ~= o.last and open(i) and X.short and X.short(st, pack) and science(st, view, t, X) >= 600 then
      E.log{event = "liner", step = "urged", to = t.world, packs = (t.col.stock_seen or {})[pack]}
      return i
    end
  end
  if (o.urged or 0) < URGED then
    local pick
    for i, t in ipairs(st.trips) do
      local pack = C.PLANET[t.world] and C.PLANET[t.world].PACK
      if pack and open(i) and (X.starved(st, pack) or X.rots and X.rots(st, t)) and (science(st, view, t, X) >= SMALL or t.world == "gleba" and t.first and t.col.silo and t.col.silo.valid)
        and (not pick or pick == o.last) then pick = i end
    end
    if pick then
      o.urged = (o.urged or 0) + 1
      local t = st.trips[pick]
      E.log{event = "liner", step = "urged", to = t.world, packs = (t.col.stock_seen or {})[C.PLANET[t.world].PACK]}
      return pick
    end
  end
  o.urged = nil
  -- (Not to a planet whose packs lie at home by the hundred, as long as others rot elsewhere: it fetched fifteen hundred from Vulcanus, ninety thousand ticks there and back, with a thousand of them on the pad, and
  -- the study of Aquilo stood for want of Gleba's. A colony that lacks more than parts of its rocket has its turn all the same.)
  local rot
  for i, t in ipairs(st.trips) do if open(i) and X.rots and X.rots(st, t) and science(st, view, t, X) >= FEW then rot = i end end
  local pad = st.pad and st.pad.valid and st.pad.get_inventory(defines.inventory.cargo_landing_pad_main)
  local function idle(t)
    local P = C.PLANET[t.world]
    if not (rot and pad and t.world ~= "gleba") or pad.get_item_count(P.PACK) < 500 or X.short and X.short(st, P.PACK) then return false end
    local parts = P.stock and P.stock(t.col) or P.STOCK or {}
    for n in pairs(t.col.want or {}) do if not parts[n] and not n:find("%-module") then return false end end
    return armory_pick(st, view, t, X) == nil
  end
  for k = 1, #st.trips do
    local i = ((o.last or 0) + k - 1) % #st.trips + 1
    if open(i) and due(st, view, st.trips[i], X) and not idle(st.trips[i]) then return i end
  end
  return rot or 0
end

local function schedule(o, t, X)
  o.out_n = X.OUT
  o.p.schedule = {current = 1, records = L.schedule(t.world, X)}
  o.p.paused = false
end

local function dispatch(st, o, view, X)
  local i = o.route
  if o.multi and i ~= 0 then
    if o.p.paused and game.tick - o.came >= 60000 then
      o.retry, o.retry_t = i, game.tick + 3600
      o.last, i = i, 0
    elseif not available(st, i, X) then
      o.last, i = i, 0
    end
  end
  if i == 0 then i = next_stop(st, o, view, X) end
  local t = st.trips[i]
  if i ~= o.route or i == 0 then
    o.route, o.list, o.came = i, nil, game.tick
    if not t then
      o.p.paused, st.standing_more = true, nil
      S.spare(o.ents, "iron-plate", 0)
      order(st, view, o.out, {}, home(), nil, X)
      order(st, view, o.back, {}, home(), nil, X)
      return
    end
    schedule(o, t, X)
  end
  local sunny = o.big and not o.sunny and X.bright and X.bright(st)
  if sunny then
    -- (what it gets astern comes up on its ordinary calls, on a list of its own. Kept at home until all was there it waited four hundred and fifty thousand ticks for the last eight panels)
    o.sunny = true
    local old = {}
    for _, e in ipairs(o.ents) do old[e.n .. e.x .. "," .. e.y] = e end
    o.ents, o.tiles = Ship.plan(true, nil, true)
    for i, e in ipairs(o.ents) do o.ents[i] = old[e.n .. e.x .. "," .. e.y] or e end
    S.solid(o.tiles)
    S.lay(o.p, o.ents, o.tiles)
    E.log{event = "liner", step = "grows", to = "sun"}
  end
  if not o.big and dim(t.world) then
    -- The wider guns and extra panels must be built before visiting a dimmer planet.
    -- Reuse the same hub and request sections, including on a resumed small ship.
    o.p.paused, o.big, o.step = true, true, "build"
    order(st, view, o.out, {}, home(), nil, X)
    order(st, view, o.back, {}, home(), nil, X)
    o.ents, o.tiles = Ship.plan(true)
    S.solid(o.tiles)
    S.lay(o.p, o.ents, o.tiles)
    E.log{event = "liner", step = "grows", to = t.world}
    return
  end
  return t
end

-- Its timetable lets it go after a hundred and twenty thousand ticks whatever happens, and once it stayed over Vulcanus for one and a half million: a rocket with a thousand packs stood loaded for it all
-- the while and did not go up. Twenty-five hundred packs rotted on Gleba and every lab was without a study for five hundred thousand ticks. First that rocket is sent, then the ship.
L.LOADED, L.STUCK = 30000, 130000
local function free(st, o, t, view, X)
  local here = at(o)
  if not here or here == home() or not t or here ~= t.world or not o.since then return end
  local stay, silo = game.tick - o.since, t.col and t.col.silo
  if stay > L.LOADED and silo and silo.valid and silo.rocket_silo_status == defines.rocket_silo_status.rocket_ready and not (t.col.hand and not t.col.hand.away) then
    local inv = silo.get_inventory(defines.inventory.rocket_silo_rocket)
    if not inv.is_empty() and game.tick - (o.sent or -1e9) > 6000 then
      o.sent = game.tick
      local sent = silo.launch_rocket({type = defines.cargo_destination.station, station = o.p.hub})
      E.log{event = "liner", step = "sends", at = here, stay = stay, sent = sent, free = o.p.hub.get_inventory and o.p.hub.get_inventory(defines.inventory.hub_main).count_empty_stacks()}
    end
  end
  if stay > L.STUCK then
    o.since = game.tick
    order(st, view, o.back, {}, t.world, nil, X)
    schedule(o, t, X)   -- (its first stop is home)
    E.log{event = "liner", step = "torn loose", at = here, stay = stay}
  end
end

local function serve(st, o, X)
  local here, view = at(o), {ship = o, silo = st.silo, cfg = st.cfg}
  local t = st.trips[o.route]
  o.out, o.back = o.out or {}, o.back or {}
  -- (the pad takes four hundred the moment it arrives: what it brought is what it had in flight)
  if not here and t then o.had = X.holds(view, C.PLANET[t.world].PACK) end
  if here == home() and not o.multi and not (st.cfg and st.cfg.recurring_liner == false) then
    for i = 2, #st.trips do
      if running(st.trips[i]) then o.multi = true; break end
    end
  end
  if here ~= o.at then
    if o.multi and t and o.at == t.world and not here then o.inbound = true end
    o.at, o.since = here, game.tick
    if here then E.log{event = "liner", step = "at", at = here, magazines = X.holds(view, Ship.AMMO), packs = o.had or 0} end
    if here == home() then
      if t and (o.had or 0) > 0 then t.first = t.first or game.tick end
      o.list, o.came, o.had, o.inbound = nil, game.tick, nil, nil
      if o.multi then o.last, o.route = o.route, 0 end
    end
  end
  free(st, o, t, view, X)
  -- (missing pieces are asked for at home only: over the colony that request would never be met)
  local growing = o.sunny and next(S.missing(o.p)) ~= nil
  o.p.hub.request_missing_construction_materials = here == home() and not busy(st) and not growing
  if here == home() then
    t = dispatch(st, o, view, X)
    if t and o.out_n ~= X.OUT then schedule(o, t, X) end
  end
  if not t then return end
  local pack = C.PLANET[t.world].PACK
  local pickup = st.ship and st.ship.pick == o.route or o.multi and taken(st, o.route) and not (X.rots and X.rots(st, t))
  if here == t.world or o.inbound then
    if pickup or o.inbound then order(st, view, o.back, {}, t.world, nil, X) end
    return
  end
  -- plates for magazines, spare parts, and what the colony lacks. Keep the home load regeneration window short (6k vs 20k) so fresh Ag cycles stay under 40k.
  if here == home() and (not o.list or game.tick - (o.came or 0) < 6000) then
    local new = L.load(st, t.col, X, o.list)
    if not o.list then E.log{event = "liner", step = "loads", to = t.world, list = new} end
    o.list = new
  end
  -- (plates as long as magazines are missing: with a thousand of those aboard it once waited sixty thousand ticks for plates, and the silo looked at nothing else)
  local few, own = Ship.KEEP - X.holds(view, Ship.AMMO), o.list and o.list["iron-plate"] or 0
  local list = {["iron-plate"] = (few > 25 and 1000 or 0) + own}
  if list["iron-plate"] == 0 then list["iron-plate"] = nil end
  for n, q in pairs(Ship.SPARE) do list[n] = q end
  for n, q in pairs(o.list or {}) do if n ~= "iron-plate" then list[n] = (list[n] or 0) + q end end
  if growing and here == home() then for n, q in pairs(S.missing(o.p)) do list[n] = max(list[n] or 0, X.holds(view, n) + q) end end
  S.spare(o.ents, "iron-plate", o.list and o.list["iron-plate"] or 0)
  -- (chips for the rocket of a colony before those for the next one here: the chests at the silos hand theirs over, see M.lends in workshop.lua)
  if here == home() and o.list and (o.list["processing-unit"] or 0) - X.holds(view, "processing-unit") >= 30 then st.chips_t = game.tick end
  if here == home() then
    local want = S.missing(o.p)
    for n, q in pairs(list) do want[n] = (want[n] or 0) + max(0, q - X.holds(view, n)) end
    ground(st, want)
  end
  -- (a thousand plates before anything else: the magazines take longest, and the silo picks as it likes among what stands on one list)
  if here == home() and X.holds(view, Ship.AMMO) + (X.holds(view, "iron-plate") - own) / 4 < 250 then list = {["iron-plate"] = list["iron-plate"]} end
  -- (While the hauler loads the silos are its own, but for what this colony waits for. With one silo that was all of it. The ship to Aquilo lies here for a hundred and fifty thousand ticks a round, and four
  -- times the rocket on Gleba got no chips: the labs stood beside twenty-six hundred packs.)
  local mine = list
  if busy(st) then mine = {}; if st.twin and st.twin.e and st.twin.e.valid then for n, q in pairs(o.list or {}) do mine[n] = q end end end
  order(st, view, o.out, mine, home(), nil, X)
  -- (a hold that is all but full asks for no more: less than a rocket's smallest load never comes, and it waited its whole time for that)
  local held, there = X.holds(view, pack), pickup and 0 or science(st, view, t, X)
  -- (Gleba makes five hundred packs in the time of a flight there and back: an emptied chest is no reason to stay at home while the labs stand)
  if here == home() and not pickup and t.world == "gleba" and t.first and X.starved(st, pack) then there = max(there, FEW) end
  local few = X.starved(st, pack) and SMALL or FEW
  local exp = not pickup and (there < few or o.multi) and armory_pick(st, view, t, X) or nil
  -- (never without packs home runs out of: it brought one machine from Fulgora and left 780 of them there)
  local needed = there >= few and (X.starved(st, pack) or X.short and X.short(st, pack))
  if exp and not needed and (there < few or exp.pressing or (exp.name == "electromagnetic-plant")) then
    order(st, view, o.back, {[exp.name] = exp.target}, t.world, exp.amount, X)
  else
    local back = there >= few and {[pack] = held + there} or {}
    local flux = there >= few and not pickup and flux_pick(st, view, t, X) or nil
    if flux then back[flux.name] = flux.target end
    -- (What guns and turrets are made of comes in a rocket of its own beside the packs. It had to wait for a visit with fewer than two hundred of them, and there was none: nine landings on Gleba in five hundred
    -- thousand ticks, five hundred pieces of fiber there, and every processor and the last turret of the ship for the Edge waiting for it.)
    local least = flux and min(few, flux.amount) or few
    if exp and there >= few then back[exp.name] = exp.target; least = min(least, exp.amount) end
    order(st, view, o.back, back, t.world, least, X)
  end
  if here == home() and o.multi then
    -- (packs are of no use to a colony whose silo cannot lift them yet; after ten minutes whatever came up has to do)
    local useful = (there >= few or exp ~= nil) and (lifts(view, t, X) or game.tick - (o.came or 0) > 36000)
    if lifts(view, t, X) or game.tick - (o.came or 0) > 36000 then
      for n in pairs(o.list) do if t.col.want[n] and X.holds(view, n) > 0 then useful = true end end
    end
    if o.p.paused ~= (not useful) then o.p.paused = not useful end
  end
end

function L.tick(st, X)
  local o, t = st.liner, st.trips and st.trips[1]
  if not o then
    if not (st.ship and st.ship.hauler and running(t)) or busy(st) then return end
    for n, q in pairs(X.silo_open(t)) do if X.holds(st, n) < q then return end end
    o = {step = "pack", big = dim(t.world)}; st.liner = o
    o.ents, o.tiles = Ship.plan(o.big); S.solid(o.tiles)
    E.log{event = "liner", step = "drawn"}
  end
  o.route = o.route or 1
  if o.p and not o.p.valid then E.log{event = "liner", step = "lost"}; st.liner, st.standing_more = nil, nil; return end
  if o.step == "pack" then
    -- its parts are made meanwhile, and lie ready when the hub is up
    local want = S.bill(o.ents); want[STARTER], want[TILE] = 1, 0
    for _, q in pairs(o.tiles) do if q[1] < -5 or q[1] > 4 or q[2] < -5 or q[2] > 4 then want[TILE] = want[TILE] + 1 end end
    ground(st, want)
    if (st.stock_seen[STARTER] or 0) < 1 or busy(st) then return end
    o.p = E.force().create_space_platform{name = "Liner", planet = home(), starter_pack = STARTER}
    o.step = "hub"
  elseif o.step == "hub" then
    if not o.p.hub then return end
    S.lay(o.p, o.ents, o.tiles)
    o.step = "build"
    E.log{event = "liner", step = "hub"}
  elseif o.step == "build" then
    local open, want = S.tend(o.p, o.ents), S.missing(o.p)
    if open > 0 and game.tick % 300 < 60 then S.lay(o.p, o.ents, o.tiles) end
    ground(st, want)
    -- (By itself the game sends full rockets only. The last parts lay at home for a million ticks in one game, and one ship flew alone to three planets; in the others this one took a hundred and ten to four
    -- hundred and seventy thousand. Ordered by name, with a number that is enough, and not held back by the hauler once there is a second silo.)
    o.p.hub.request_missing_construction_materials = false
    o.out = o.out or {}
    local view = {ship = o, silo = st.silo, silos = st.silos, cfg = st.cfg}
    local two = st.twin and st.twin.e and st.twin.e.valid
    if next(want) and st.silo.use_transitional_requests ~= false and (two or not busy(st)) and not kitting(st) then
      o.all = want
      -- (half a rocket of a kind, or all that is missing of it, and as it is only at the very end: pieces of platform come out of the workshop one by one, and six rockets went up with four to twenty-eight)
      local mass, least = 0, {}
      for n, q in pairs(want) do
        local w = prototypes.item[n].weight
        mass, least[n] = mass + q * w, max(1, min(q, floor(500000 / w)))
      end
      if X.unstick and mass <= 500000 then X.unstick(view, o, {}, 1) end
      if game.tick >= (o.ord_t or 0) then
        local list = {}
        for n, q in pairs(want) do list[n] = q + X.holds(view, n) end
        X.orders(view, o.out, list, home(), least)
        o.ord_t = game.tick + 7200
      end
    elseif o.ord_t then X.orders(view, o.out, {}, home()); o.ord_t, o.out.key = nil, nil end
    if open > 0 or next(want) then return end
    o.step, o.came = "run", game.tick
    schedule(o, st.trips[o.route], X)
    E.log{event = "liner", step = "built"}
  elseif o.p.hub then
    if game.tick % 300 < 60 and S.tend(o.p, o.ents) > 0 then S.lay(o.p, o.ents, o.tiles) end
    local pickup = st.ship and st.ship.pick == o.route and o.back and o.back.key ~= ""
    if game.tick % 600 < 60 or at(o) ~= o.at or pickup then serve(st, o, X) end
  end
end
function L.report(st)
  local o = st.liner
  if not o then return nil end
  local t = st.trips and st.trips[o.route or 1]
  return {step = o.step, route = t and t.world, at = o.p and o.p.valid and (at(o) or "flight") or nil, mags = o.p and o.p.valid and o.p.hub and o.p.hub.get_item_count(Ship.AMMO) or nil}
end
return L
