-- Path: forge/belt/liner.lua | Purpose: The freighter that flies between home and the first colony by the game's own schedule, for good.
--
-- The hauler takes the engineer and everything the colony begins with. While it is away the silo at home has a rocket standing ready and nothing to send, so that is when this ship is
-- built, as soon as the material of the colony's own silo is on its way (both take processing units, and at home those are the shortest): a blueprint round a new hub, and the game itself asks for the missing building material and packs it, mixed, into rockets. Whatever the hauler loads goes first.
-- Then it gets one schedule, home and colony in turn, and requests for either end. Nobody tells it when to leave: it does as soon as all that the planet below should give is aboard, with
-- magazines and fuel for the way. What asteroids knocked off counts as a request too, so it does not leave with a hole in it. (Two conditions of the game that look right are not: `fuel_full` never comes
-- true with chemical plants that pump straight into the thruster, and `damage_taken` makes a ship leave because it was hit.)
local E = require("engine")
local S = require("space")
local Ship = require("ship")
local C = require("colony")
local L = {}
local max, min, ceil = math.max, math.min, math.ceil
local PACKS, FEW, HOLD, TILE, STARTER = 1000, 200, 20, "space-platform-foundation", "space-platform-starter-pack"

local function home() return storage.world or "nauvis" end
local function at(o) return o.p.space_location and o.p.space_location.name end
-- The hauler hangs over home and loads: its rockets go first.
local function busy(st) local s = st.ship; local p = s and s.p; return p and p.valid and p.space_location and p.space_location.name == home() and s.route and true or false end
-- What the mall has ready for it on the ground.
local function ground(st, want)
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
  for i, list in ipairs{st.standing or {}, st.standing_more or {}} do
    for _, q in ipairs(list) do
      local n, count = q[1], q[2]
      local have = min(left[n] or 0, count)
      if have > 0 then
        left[n] = left[n] - have
        if i == 1 or away then lent[n] = (lent[n] or 0) + have end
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
-- Does it look after this colony?
function L.serves(st, t) return st.liner and st.liner.step == "run" and st.trips and st.trips[1] == t or false end

local function has(n, q, how) return {type = "item_count", compare_type = how or "and", condition = {first_signal = {type = "item", name = n}, comparator = ">=", constant = q}} end
local function after(ticks) return {type = "time", ticks = ticks, compare_type = "or"} end
-- (`or` begins a new group of conditions. One thing home cannot make must not hold the ship for ever, and over the colony its guns eat what its furnaces make)
-- (at home it stays a minute at least: with nothing to load it left in the moment it came, and carried the same packs to and fro for two million ticks)
function L.schedule(world, X)
  local all = {type = "all_requests_satisfied", compare_type = "and"}
  return {
    {station = home(), wait_conditions = {{type = "time", ticks = 3600, compare_type = "and"}, all, has(Ship.AMMO, X.OUT), has("carbon", 40), has("iron-ore", 40), has("ice", 20), after(60000), has(Ship.AMMO, X.FULL), has("carbon", 40), has("iron-ore", 40), has("ice", 20)}},
    {station = world, wait_conditions = {{type = "time", ticks = 7200, compare_type = "and"}, all, has(Ship.AMMO, X.BACK), after(60000), has(Ship.AMMO, 350), after(120000)}},
  }
end
-- What the colony lacks, the lightest orders first, as far as the hold goes; what the hauler is bringing is not ordered twice.
function L.load(st, col, X)
  local s, names, list, room, coming = st.ship, {}, {}, HOLD, {}
  -- (what it is loading, or still has aboard. By its last order alone the parts of a rocket counted as on their way for a hundred thousand ticks, while the packs lay beside an empty silo)
  if busy(st) then coming = s.load or {} else for n in pairs(col.want or {}) do coming[n] = X.holds(st, n) end end
  for n, q in pairs(col.want or {}) do if q > (coming[n] or 0) then names[#names + 1] = n end end
  local function stacks(n) return ceil((col.want[n] - (coming[n] or 0)) / prototypes.item[n].stack_size) end
  table.sort(names, function(a, b) local p, q = stacks(a), stacks(b); if p ~= q then return p < q end return a < b end)
  for _, n in ipairs(names) do
    local size = prototypes.item[n].stack_size
    local k = min(col.want[n] - (coming[n] or 0), room * size)
    if k > 0 then list[n] = k; room = room - ceil(k / size) end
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
  key = table.concat(key, " ")
  local s = st.silo
  if sum ~= memo.sum or from == home() and (s.rocket_silo_status ~= defines.rocket_silo_status.rocket_ready or not s.get_inventory(defines.inventory.rocket_silo_rocket).is_empty()) then memo.sum, memo.t = sum, game.tick end
  if key == memo.key and (from ~= home() or key == "" or game.tick - memo.t < 6000) then return end
  memo.key, memo.t = key, game.tick
  X.orders(view, memo, list, from, least)
end
local function serve(st, o, t, X)
  local here, view = at(o), {ship = o, silo = st.silo, cfg = st.cfg}
  local pack = C.PLANET[t.world].PACK
  -- (the pad takes four hundred the moment it arrives: what it brought is what it had in flight)
  if not here then o.had = X.holds(view, pack) end
  if here ~= o.at then
    o.at = here
    if here then E.log{event = "liner", step = "at", at = here, magazines = X.holds(view, Ship.AMMO), packs = o.had or 0} end
    if here == home() then
      if (o.had or 0) > 0 then t.first = t.first or game.tick end
      o.list, o.came = nil, game.tick
    end
  end
  -- (missing pieces are asked for at home only: over the colony that request would never be met)
  o.p.hub.request_missing_construction_materials = here == home() and not busy(st)
  local pickup = st.ship.pick == 1
  if here == t.world then
    if pickup and o.back and o.back.key ~= "" then order(st, view, o.back, {}, t.world, nil, X) end
    return
  end
  -- plates for magazines, spare parts, and what the colony lacks. What comes up in the first minutes of a stop is still taken: a colony
  -- that finds something new to ask for all the time would keep it here
  if here == home() and (not o.list or game.tick - (o.came or 0) < 20000) then
    local new = L.load(st, t.col, X)
    if o.list then for n, q in pairs(new) do o.list[n] = max(o.list[n] or 0, q) end
    else o.list = new; E.log{event = "liner", step = "loads", list = new} end
  end
  -- (plates as long as magazines are missing: with a thousand of those aboard it once waited sixty thousand ticks for plates, and the silo looked at nothing else)
  local few, own = Ship.KEEP - X.holds(view, Ship.AMMO), o.list and o.list["iron-plate"] or 0
  local list = {["iron-plate"] = (few > 25 and 1000 or 0) + own}
  if list["iron-plate"] == 0 then list["iron-plate"] = nil end
  for n, q in pairs(Ship.SPARE) do list[n] = q end
  for n, q in pairs(o.list or {}) do if n ~= "iron-plate" then list[n] = (list[n] or 0) + q end end
  S.spare(o.ents, "iron-plate", o.list and o.list["iron-plate"] or 0)
  if here == home() then
    local want = S.missing(o.p)
    for n, q in pairs(list) do want[n] = (want[n] or 0) + max(0, q - X.holds(view, n)) end
    ground(st, want)
  end
  o.out, o.back = o.out or {}, o.back or {}
  -- (a thousand plates before anything else: the magazines take longest, and the silo picks as it likes among what stands on one list)
  if here == home() and X.holds(view, Ship.AMMO) + (X.holds(view, "iron-plate") - own) / 4 < 250 then list = {["iron-plate"] = list["iron-plate"]} end
  order(st, view, o.out, busy(st) and {} or list, home(), nil, X)
  -- (a hold that is all but full asks for no more: less than a rocket's smallest load never comes, and it waited its whole time for that)
  local held, there = X.holds(view, pack), pickup and 0 or t.col.stock_seen[pack] or 0
  order(st, view, o.back, there >= FEW and PACKS - held >= FEW and {[pack] = min(PACKS, held + there)} or {}, t.world, FEW, X)
end

function L.tick(st, X)
  local o, t = st.liner, st.trips and st.trips[1]
  if not o then
    if not (st.ship and st.ship.hauler and t and t.step == "run" and t.col and t.col.landed and t.col.want) or busy(st) then return end
    for n, q in pairs(X.silo_open(t)) do if X.holds(st, n) < q then return end end
    o = {step = "pack"}; st.liner = o
    o.ents, o.tiles = Ship.plan(); S.solid(o.tiles)
    E.log{event = "liner", step = "drawn"}
  end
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
    ground(st, want)
    o.p.hub.request_missing_construction_materials = not busy(st)
    if open > 0 or next(want) then return end
    o.step, o.out_n = "run", X.OUT
    o.p.schedule = {current = 1, records = L.schedule(t.world, X)}
    o.p.paused = false
    E.log{event = "liner", step = "built"}
  elseif o.p.hub then
    if o.out_n ~= X.OUT and at(o) == home() then o.out_n = X.OUT; o.p.schedule = {current = 1, records = L.schedule(t.world, X)} end
    if game.tick % 300 < 60 and S.tend(o.p, o.ents) > 0 then S.lay(o.p, o.ents, o.tiles) end
    if game.tick % 600 < 60 or at(o) ~= o.at then serve(st, o, t, X) end
  end
end
function L.report(st)
  local o = st.liner
  if not o then return nil end
  return {step = o.step, at = o.p and o.p.valid and (at(o) or "flight") or nil, mags = o.p and o.p.valid and o.p.hub and o.p.hub.get_item_count(Ship.AMMO) or nil}
end
return L
