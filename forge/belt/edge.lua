-- Path: forge/belt/edge.lua | Purpose: The last journey: railguns for the outer freighter, what it must carry, and the flight to the solar system edge.
--
-- Huge asteroids take 99% less from rockets and lasers and 3,000 off every bullet, so only a railgun breaks them; one shell of 10,000 is enough, and for a
-- big one too. The ship is the one that flew to Aquilo (polar.lua): everything of it stays but one gun beside the hub, whose arm hands out shells instead.
-- A railgun turns 36 degrees to either side and its beam goes through whatever is ahead of it, so they stand in pairs at the bow, nothing in front of
-- them, one pair on either side: from the middle alone the far corner of the deck lies outside the cone.
local Ship = require("ship")
local Polar = require("polar")
local E = require("engine")
local S = require("space")
local frame = require("frame")
local K = require("tech")
local M = {PLACE = "solar-system-edge", TECH = "stellar-discovery-solar-system-edge", GUN = "railgun-turret", SHELL = "railgun-ammo"}
local N, EA, SO, W = 0, 4, 8, 12
local FASTER = "speed-module-2"
-- Shells on the way from the hub to the guns. A lane full of them would be a hundred that never get fired.
M.STREAM = 8
M.targets = {}
for _, size in ipairs{"huge", "big"} do for _, k in ipairs{"metallic", "carbonic", "oxide"} do M.targets[#M.targets + 1] = size .. "-" .. k .. "-asteroid" end end

-- A belt that goes to the bow with a railgun on either side of its end. `from` is where it starts, `y` the row of the arms.
local function pair(put, x, from, y, k)
  for b = from, y, -1 do put("transport-belt", x, b, N, 1, 1, b == y and {meter = k} or nil) end
  put("inserter", x - 1, y, EA, 1, 1, {filter = M.SHELL}); put(M.GUN, x - 4, y - 2, N, 3, 5)
  put("inserter", x + 1, y, W, 1, 1, {filter = M.SHELL}); put(M.GUN, x + 2, y - 2, N, 3, 5)
end
-- Grow the hold from the starboard face of the hub. Each bay adds twenty slots. Prefer length over width
-- (drag and gun coverage), but go around the solar panels at the stern. Check the whole footprint before refitting.
local function hold(ents, put, count)
  local sites = {{6, 0}}
  local function fits(x, y)
    for _, e in ipairs(ents) do
      local w, h = E.size(e.n, e.d)
      if math.abs(e.x - x) < w / 2 + 2 and math.abs(e.y - y) < h / 2 + 2 then return false end
    end
    return true
  end
  for i = 1, count do
    local best
    for _, q in ipairs(sites) do
      if (not best or q[1] < best[1] or q[1] == best[1] and q[2] < best[2]) and fits(q[1], q[2]) then best = q end
    end
    if not best then return false end
    local x, y = best[1], best[2]
    put("cargo-bay", x - 2, y - 2, N, 4, 4)
    sites[#sites + 1] = {x, y + 4}
    sites[#sites + 1] = {x + 4, y}
  end
  return true
end
-- Adds railguns and hold to the hull `ents`. The flight takes more shells and magazines than the hub has room for, so on the starboard side bays and a second machine for ammunition stand where
-- the furnaces made magazines from ore, a fifth of what the guns use. Shells share the belt of the rockets on the port side, a lane each: rockets come in from the right, so shells
-- have to come from the left, and only a belt that also runs straight on keeps the lanes apart.
function M.arm(ents)
  local F, top = frame(nil, 0, 0, 0), 1e9
  local function put(n, x, y, d, w, h, extra) ents[#ents + 1] = F:ent(n, x, y, d, w, h, extra) end
  -- what goes: the ore line, the two guns beside the hub and the last one of the wing. The machine and the arm that takes magazines from it stay.
  local gone = {{9, 1, 16, 13}, {8, 1, 9, 5}, {4, 1, 8, 2}, {4, -3, 7, 1}, {7, -2, 11, 1}}
  for i = #ents, 1, -1 do
    local e = ents[i]
    if e.recipe == Ship.AMMO then e.n, e.mods, e.module = "assembling-machine-3", 4, FASTER end
    if e.n == "transport-belt" and e.x == -13.5 and e.y < top then top = e.y end
    for _, q in ipairs(gone) do if e.x >= q[1] and e.y >= q[2] and e.x < q[3] and e.y < q[4] then table.remove(ents, i); break end end
  end
  put("fast-inserter", 4, 2, W, 1, 1, {filter = "iron-plate", gate = "iron-plate", above = 0})
  put("fast-inserter", 4, -3, W, 1, 1, {filter = M.SHELL, stream = "right"})
  put("transport-belt", 5, -3, EA)
  put("fast-underground-belt", 6, -3, EA, 1, 1, {io = "input"}); put("fast-underground-belt", 11, -3, EA, 1, 1, {io = "output"})
  pair(put, 12, -3, -12, "right")
  put("fast-inserter", -5, 0, EA, 1, 1, {filter = M.SHELL, stream = "left"})
  put("transport-belt", -6, 0, W)
  put("fast-underground-belt", -7, 0, W, 1, 1, {io = "input"}); put("fast-underground-belt", -14, 0, W, 1, 1, {io = "output"})
  put("transport-belt", -15, 0, N); put("transport-belt", -15, -1, N); put("transport-belt", -15, -2, EA)
  put("transport-belt", -14, -1, N); put("transport-belt", -14, -2, N)
  pair(put, -14, math.floor(top) - 1, math.floor(top) - 4, "left")
  -- every shot takes ten megajoules out of the net at once
  for x = 13, 15, 2 do for y = -9, -5, 2 do put("accumulator", x, y, N, 2, 2) end end
  if not hold(ents, put, 9) then return nil, "no room for cargo bays" end
  -- Two machines make all the shells, and an arm reaches into the hub only, never into a bay of a ship: three more that stood beside bays made not one piece in 800,000 ticks. So those two are as quick as
  -- they can be: the better modules, and a beacon where the nearer one is reached.
  -- (One, and no more: with three of them its turbines used up all the ice there is over home, everything went on by its panels alone, and a shell took 1,290 ticks and not 225.)
  if not K.locked("beacon") then put("beacon", 8, 2, N, 3, 3, {mods = 2, module = FASTER}) end
  return ents
end
function M.plan()
  local ents, why = Polar.plan(true, 5)
  if not ents then return nil, why end
  ents, why = M.arm(ents)
  if not ents then return nil, why end
  local tiles = Ship.deck(ents)
  -- what runs underground needs deck above it: under empty space the two ends do not find each other, and nothing says so
  for _, a in ipairs(ents) do if a.io == "input" then for _, b in ipairs(ents) do
    if b.io == "output" and b.n == a.n and b.d == a.d and b.y == a.y then
      for x = math.floor(math.min(a.x, b.x)) + 1, math.floor(math.max(a.x, b.x)) - 1 do local y = math.floor(a.y); if x < -5 or x > 4 then tiles[x .. "," .. y] = {x, y} end end
    end
  end end end
  return ents, S.solid(tiles)
end

-- Settings that no blueprint carries: what the railguns shoot at, and arms that stop while enough shells are under way.
function M.tend(p, ents)
  local open, roles = Polar.tend(p, ents)
  local green = defines.wire_connector_id.circuit_green
  local meter = {}
  for _, e in ipairs(ents) do if e.meter and e.e and e.e.valid then meter[e.meter] = e.e end end
  for _, e in ipairs(ents) do
    local x = e.e and e.e.valid and e.e
    if x and e.n == M.GUN and e.configured ~= x then
      for i, n in ipairs(M.targets) do x.set_priority_target(i, n) end
      x.ignore_unprioritised_targets = true
      e.configured = x
    elseif x and e.stream and meter[e.stream] and (e.configured ~= x or e.meters ~= meter[e.stream]) then
      local belt = meter[e.stream]
      local b = belt.get_or_create_control_behavior()
      b.read_contents, b.read_contents_mode = true, defines.control_behavior.transport_belt.content_read_mode.entire_belt_hold
      belt.get_wire_connector(green, true).connect_to(x.get_wire_connector(green, true))
      local c = x.get_or_create_control_behavior()
      c.circuit_enable_disable = true
      c.circuit_condition = {first_signal = {type = "item", name = M.SHELL}, comparator = "<", constant = M.STREAM}
      e.configured, e.meters = x, belt
    end
  end
  return open, roles
end
local max = math.max
-- (Ten shells to a slot, a hundred of everything else. With twelve hundred and fifty of them asked for, 188 of 239 slots were ammunition and 47 what a freighter gathers on its way: the four that were
-- left did not take the next two hundred and fifty explosives, and the ship stood over home for 1.6 million ticks.)
-- (Shells are what it waits for last, 270 ticks each. Five ships left Aquilo with 1,003 to 1,017 of them after 1,040 at home, used 754 to 800 and arrived with 217 to 249: a hundred and twenty fewer leave some seventy.)
M.stores = {[M.SHELL] = 920, rocket = 1560, [Ship.AMMO] = 7400, ["uranium-fuel-cell"] = 40, ["repair-pack"] = 50, ["cargo-bay"] = 3, ["space-platform-foundation"] = 100}   -- (the pad on Aquilo takes twenty of the cells for its own reactors; the bays stand furthest out and are what is shot off, and none is put back without the tiles below it)
-- Allow for the first leg and the wait at Aquilo. Beyond it the measured burn is about 750 shells, 630 rockets and 5,100 magazines.
-- (Two ships that arrived burned 765 and 786 shells, 874 and 1,088 rockets on the last leg. The four guns take some 170 shells out of the hold before it is counted, the way to Aquilo and the wait there five
-- hundred rockets: one ship with a thousand shells had 810 left of the nine hundred asked for, and stood over Aquilo till the end of the game.)
M.need = {[M.SHELL] = 810, rocket = 1050, [Ship.AMMO] = 6000, ["uranium-fuel-cell"] = 5, ["repair-pack"] = 20}
-- Those were flown with the seventh level for bullets. Each one more saves a quarter of them (2,000 to Aquilo and back with the seventh, 1,450 with the eighth), and a rocket lifts a hundred.
-- `level`: the next one to learn.
-- (With 5,800 and the eighth level two ships left Aquilo with 4,900: one arrived with 456, the other with none, and with 161 and 78 shells.)
local LOADS = {{10, 5400, 4400}, {9, 6800, 5600}, {0, M.stores[Ship.AMMO], M.need[Ship.AMMO]}}
function M.tune(level) for _, q in ipairs(LOADS) do if level >= q[1] then M.stores[Ship.AMMO], M.need[Ship.AMMO] = q[2], q[3]; return end end end
-- It may leave when it is whole, every gun is loaded, what the last leg uses is aboard and the reactor runs with cells for the way.
-- (Not for what only holds or makes things: with every gun loaded one hung over Aquilo for a million ticks, as two bays of its hold were gone, and was lost there.)
local IDLE = {["cargo-bay"] = true, ["assembling-machine-3"] = true, accumulator = true, ["solar-panel"] = true, ["space-platform-foundation"] = true}
function M.ready(p, ents, roles)
  local hub = p.hub.get_inventory(defines.inventory.hub_main)
  for _, e in ipairs(ents) do
    local up = e.e and e.e.valid
    if not up and not IDLE[e.n] then return false, e.n end
    local shot = up and (e.n == M.GUN and M.SHELL or e.n == "rocket-turret" and "rocket" or e.n == "gun-turret" and Ship.AMMO)
    if shot and e.e.get_inventory(defines.inventory.turret_ammo).get_item_count(shot) < 5 then return false, "load " .. e.n end
  end
  for n, q in pairs(M.need) do if hub.get_item_count(n) < q then return false, n end end
  if Ship.reach(p) < Ship.REACH then return false, "fuel" end
  if roles.boiler.temperature < 500 or roles.turbine0.get_fluid_count("steam") <= 0 or roles.water.get_fluid_count("water") < 150 or roles.reactor.burner.remaining_burning_fuel <= 0 then return false, "steam" end
  return true
end

---------------------------------------------------------------- ammunition made on board
-- A rocket lifts five finished shells or 25 rockets, but what fifty shells or 250 rockets are made of. The machine beside the hub that makes magazines from plates makes
-- them too, one kind after the other, whichever the hold is shortest of.
local function makers(ents)
  local list = {}
  for _, m in ipairs(ents) do if m.recipe == Ship.AMMO then
    local feed, out
    for _, e in ipairs(ents) do
      local dx, dy = math.abs(e.x - m.x), math.abs(e.y - m.y)
      if e.n:find("inserter") and dx <= 2 and dy <= 2 and dx + dy < 4 and e.gate then if e.above then feed = e else out = e end end
    end
    if feed and out then list[#list + 1] = {m, feed, out} end
  end end
  return list
end
function M.recipe(item)
  local r = prototypes.recipe[item]
  local list = {}
  for i, g in ipairs(r.ingredients) do list[i] = {g.name, g.amount} end
  return list, r.products[1].amount
end
-- What has to be carried so that the stores can be made: ingredients for what is not there yet. `made`: which stores the ship makes itself.
M.made = {M.SHELL, "rocket"}
-- Keep inputs for a batch at a time. All the raw materials together can fill the last slot
-- before the final ingredient arrives, leaving neither assembler able to put its product back.
-- (A hundred at a time were nine rounds of three rockets that each held a part of one, for the shells alone. The nine bays of this hull take more.)
M.BATCH = 250
-- (Shells are what it waits for last, and need nothing but a railgun's study to begin: more of what they are made of lies ready, as long as there is room.)
M.SHELLS, M.LOW = 500, 100
-- `room`: free slots of the hold. A batch is no bigger than what it leaves one of them free with.
local function slots(parts, runs, holds)
  local n = 0
  for _, g in ipairs(parts) do
    local size, has = prototypes.item and prototypes.item[g[1]] and prototypes.item[g[1]].stack_size or 100, holds(g[1])
    n = n + math.max(0, math.ceil(math.max(has, runs * g[2]) / size) - math.ceil(has / size))
  end
  return n
end
function M.materials(want, holds, room)
  local list = {}
  for n, q in pairs(want) do list[n] = q end
  for _, n in ipairs(M.made) do
    local k = math.min(n == M.SHELL and M.SHELLS or M.BATCH, (want[n] or 0) - holds(n))
    -- (What is made takes room as well. With 890 shells, a full batch beside them and not one slot free neither machine could lay down another for 70,000 ticks.)
    local each = prototypes.item and prototypes.item[n] and prototypes.item[n].stack_size or 100
    list[n] = nil
    if k > 0 then
      local parts, gives = M.recipe(n)
      while room and k > 10 and slots(parts, math.ceil(k / gives), holds) + (n == M.SHELL and math.ceil(k / each) or 0) > math.max(1, room - 1) do k = math.ceil(k / 2) end
      if room then room = room - slots(parts, math.ceil(k / gives), holds) end
      for _, g in ipairs(parts) do list[g[1]] = (list[g[1]] or 0) + math.ceil(k / gives) * g[2] end
    end
  end
  return list
end
local function up(e) return e.e and e.e.valid end
local function brew(hub, m, feed, out, want)
  if not (up(m) and up(feed) and up(out)) then return end
  local x, now, to, least = m.e, m.e.get_recipe(), nil, 1
  now = now and now.name
  for _, n in ipairs(M.made) do
    local ready = hub.get_item_count(n) / math.max(1, want[n] or 0)
    if (want[n] or 0) > 0 and E.force().recipes[n].enabled and ready < 1 then
      local can = true
      for _, g in ipairs(M.recipe(n)) do can = can and hub.get_item_count(g[1]) + x.get_item_count(g[1]) >= g[2] end
      -- (it stays with what it is at until there is enough of that: every change empties the machine)
      if can and (n == now and least >= 0 or ready < least) then to, least = n, n == now and -1 or ready end
    end
  end
  local goal = to or Ship.AMMO
  if now ~= goal then
    -- (one kind after the other without a pause it never comes to rest between two looks: with an open arm it ate the eight hundred plates of iron the colony below waited for, twice, and explosives with
    -- them. The arm gets its own rule back at once, and the machine runs dry)
    if x.is_crafting() then if to == nil then feed.e.get_or_create_control_behavior().circuit_enable_disable = true end return to end
    for _, i in pairs(x.set_recipe(goal)) do hub.insert(i) end
    local hand = feed.e.held_stack
    if hand.valid_for_read then hub.insert(hand); hand.clear() end
    for i = 1, feed.e.filter_slot_count do feed.e.set_filter(i, nil) end
    for i, g in ipairs(M.recipe(goal)) do feed.e.set_filter(i, g[1]) end
    -- (both arms ask the hub how many plates and magazines there are, which says nothing about the rest)
    for _, arm in ipairs{feed, out} do arm.e.get_or_create_control_behavior().circuit_enable_disable = to == nil end
    E.log{event = "edge", step = "makes", item = goal}
  end
  return to
end
-- Sets every machine beside the hub to what is lacking most. Returns what one of them works on, or nil when all of it lies there and they are back at their magazines.
function M.brew(p, ents, want)
  local hub, to = p.hub.get_inventory(defines.inventory.hub_main), nil
  for _, q in ipairs(makers(ents)) do to = brew(hub, q[1], q[2], q[3], want) or to end
  return to
end

-- Exchange the hull under way for the one with railguns. What stays keeps its settings; the game puts back into the hub what is taken down.
function M.refit(ship)
  local plan, tiles = M.plan()
  if not plan then return false end
  local function slot(e) return e.n .. ":" .. e.x .. ":" .. e.y .. ":" .. (e.d or 0) .. ":" .. (e.filter or "") end
  local keep = {}
  for _, e in ipairs(plan) do keep[slot(e)] = e end
  for _, old in ipairs(ship.ents) do
    local new = keep[slot(old)]
    if new then new.e, new.g = old.e, old.g
    elseif old.e and old.e.valid then old.e.order_deconstruction(ship.p.force) end
  end
  ship.ents, ship.tiles, ship.edge = plan, tiles, true
  return true
end
-- What the refit takes, as items: the new hull less the old one.
function M.kit(ship)
  local plan, tiles = M.plan()
  if not plan then return nil end
  local want, old, n = S.bill(plan), S.bill(ship.ents), 0
  S.modules(plan, want)
  for k, q in pairs(want) do want[k] = q > (old[k] or 0) and q - (old[k] or 0) or nil end
  for k in pairs(tiles) do if not ship.tiles[k] then n = n + 1 end end
  want["space-platform-foundation"] = n
  return want
end

---------------------------------------------------------------- the journey
-- One way: the game is won when a platform comes to a halt there. Everything but the railguns comes from home, those are made on Aquilo.
-- `X` lends what an expedition has: where the ship is, `fly`, `orders` for the hub, and what it `holds`. Returns true as long as the ship is taken.
local step = {}
-- What Aquilo lacks to send up the guns comes with the ship that fetches them; its pad takes it from orbit.
local function gift(st, list)
  for _, t in ipairs(st.trips or {}) do local a = t.world == "aquilo" and t.col and t.col.armory
    for n, q in pairs(a and a.launch or {}) do if q > 0 then list[n] = (list[n] or 0) + q end end
  end
  return list
end
local function lack(st, X, want) local l; for n, q in pairs(want) do local k = q - X.holds(st, n); if k > 0 then l = l or {}; l[n] = q end end return l end
-- `S.missing` says how many more of each, with what lies aboard taken off. An order says how many there shall be in all: with one machine aboard and one still missing "one" was no order at all.
local function gross(st, X, miss) local all = {}; for n, q in pairs(miss) do all[n] = q + X.holds(st, n) end return all end
local function at_home(st, X)
  local home = storage.world or "nauvis"
  if X.where(st) == home then return true end
  if X.where(st) and st.ship.to ~= home then X.fly(st, home) end
end
-- (Written anew every minute the list sent every robot back to the stores, and rockets stood half full for what home did not have: a hundred and thirty thousand ticks over home for five hundred
-- explosives and four hundred plates of steel, with fifteen hundred chips for thirty launches in the chests.)
local function order(st, X, o, list, from)
  local s = st.ship
  s.all = list
  if from == (storage.world or "nauvis") and X.unstick then
    local held = {}
    for _, i in pairs(s.p.hub.get_inventory(defines.inventory.hub_main).get_contents()) do held[i.name] = i.count end
    if X.unstick(st, s, held) then o.ask = math.max(o.ask or 0, game.tick + 1200) end
  end
  if game.tick < (o.ask or 0) or X.loading and X.loading(st) and game.tick - (o.wrote or -1e9) < 12000 then return end
  o.ask, o.wrote = game.tick + 3600, game.tick
  X.orders(st, s, list, from)
end
-- The parts first, and the refit over home: only then is there room for the stores.
function step.kit(st, X, o)
  if not at_home(st, X) then return end
  if not o.kit then
    o.kit = M.kit(st.ship)
    if not o.kit then return end
    o.kit[M.GUN] = nil
  end
  local list = lack(st, X, o.kit)
  if list then return order(st, X, o, list, storage.world or "nauvis") end
  if not M.refit(st.ship) then return end
  st.ship.p.hub.request_missing_construction_materials = false
  o.ask = nil
  return "stock"
end
local function free(p) return p.hub.get_inventory(defines.inventory.hub_main).count_empty_stacks() end
-- What its reactor has burnt goes down to the pad at home: six slots of it lay in the hold of one, for nothing.
local SPENT = "depleted-uranium-fuel-cell"
local function tidy(st, X, o)
  if o.tidy or not (st.pad and st.pad.valid) or X.holds(st, SPENT) == 0 then return end
  o.tidy = true
  local sec = st.pad.get_requester_point().add_section()
  if sec then sec.set_slot(1, {value = {type = "item", name = SPENT, quality = "normal"}, min = 1000, import_from = storage.world or "nauvis"}) end
  E.log{event = "edge", step = "tidies", cells = X.holds(st, SPENT), free = free(st.ship.p)}
end
function step.stock(st, X, o)
  local s, home = st.ship, storage.world or "nauvis"
  tidy(st, X, o)
  S.lay(s.p, s.ents, s.tiles)
  local open = M.tend(s.p, s.ents)
  local miss = S.missing(s.p)
  local guns = miss[M.GUN] or 0
  miss[M.GUN] = nil
  if next(miss) then
    -- (and home has to make what it does not have)
    st.standing = {{"barrel", 4}, {"iron-stick", 64}}
    for n, q in pairs(miss) do st.standing[#st.standing + 1] = {n, q} end
    table.sort(st.standing, function(a, b) return a[1] < b[1] end)
    return order(st, X, o, gross(st, X, miss), home)
  end
  if open > guns then return end
  local busy = M.brew(s.p, s.ents, M.stores)
  local list = lack(st, X, gift(st, M.materials(M.stores, function(n) return X.holds(st, n) end, free(s.p)))) or (busy or lack(st, X, M.stores)) and {}
  -- (and home makes what is on this list: it had neither cable nor magazines left after the first thousands, and nothing more came up)
  st.standing = {{"barrel", 4}, {"iron-stick", 64}}
  for n, q in pairs(list or {}) do st.standing[#st.standing + 1] = {n, q - X.holds(st, n)} end
  table.sort(st.standing, function(a, b) return a[1] < b[1] end)
  if list then return order(st, X, o, list, home) end
  X.orders(st, s, {}, home)
  o.ask = nil
  X.fly(st, "aquilo")
  return "arm"
end
-- While this ship is on its way there and overhead the pad asks for parts of rockets only.
local function guest(st, on) for _, t in ipairs(st.trips or {}) do if t.world == "aquilo" and t.col then t.col.guest = on or nil end end end
function step.arm(st, X, o)
  local s = st.ship
  guest(st, true)
  local open, roles = M.tend(s.p, s.ents)
  M.brew(s.p, s.ents, M.stores)
  if game.tick % 300 < 60 then S.lay(s.p, s.ents, s.tiles) end
  if X.where(st) ~= "aquilo" then return end
  s.to = nil
  local ok, why = M.ready(s.p, s.ents, roles)
  if why ~= o.why then E.log{event = "edge", step = "waits", what = why, lacks = S.missing(s.p)} end
  o.why = why
  if ok and E.force().technologies[M.TECH].researched then
    X.orders(st, s, {}, "aquilo")
    guest(st, false)
    X.fly(st, M.PLACE)
    o.left = game.tick
    E.log{event = "edge", step = "leaves", shells = X.holds(st, M.SHELL), rockets = X.holds(st, "rocket"), magazines = X.holds(st, Ship.AMMO)}
    return "fly"
  end
  -- Whole, every gun loaded, and too little left for the way: nothing here will ever fill it up again, and each hour takes more. Home, and once more.
  if not ok and M.need[why] and st.cfg.edge_restock ~= false then
    o.short_t = o.short_t or game.tick
    if game.tick - o.short_t > 6000 then
      X.orders(st, s, {}, "aquilo")
      guest(st, false)
      o.short_t, o.ask = nil, nil
      E.log{event = "edge", step = "turns back", lacks = why, shells = X.holds(st, M.SHELL), rockets = X.holds(st, "rocket"), magazines = X.holds(st, Ship.AMMO)}
      X.fly(st, storage.world or "nauvis")
      return "restock"
    end
  else o.short_t = nil end
  local miss = S.missing(s.p)
  -- Aquilo can only replace the railguns. Damage elsewhere is reported by
  -- readiness and cannot be repaired by ordering Nauvis parts here.
  if st.cfg.aquilo_armory then miss = {[M.GUN] = miss[M.GUN]} end
  if next(miss) then order(st, X, o, gross(st, X, miss), "aquilo") end
end
function step.restock(st, X, o)
  M.tend(st.ship.p, st.ship.ents)
  if at_home(st, X) then st.ship.to = nil; return "stock" end
end
function step.fly(st, X, o)
  local s = st.ship
  M.tend(s.p, s.ents)
  M.brew(s.p, s.ents, M.stores)
  if game.tick % 300 < 60 then S.lay(s.p, s.ents, s.tiles) end
  -- The location changes while the ship is still approaching. Freeplay awards victory on the visit.
  local visited = s.p.last_visited_space_location
  if X.where(st) ~= M.PLACE or not visited or visited.name ~= M.PLACE or s.p.speed > 0 then return end
  s.to = nil
  E.log{event = "edge", step = "reached", ticks = game.tick - o.left, shells = X.holds(st, M.SHELL), rockets = X.holds(st, "rocket"), magazines = X.holds(st, Ship.AMMO)}
  E.log{event = "milestone", name = "edge"}
  st.miles = st.miles or {}
  st.miles.edge = game.tick - st.t0
  return "done"
end
-- Without steam the panels carry everything, slowly, the crushers that find ice as well, and it never comes back by itself: then the beacons are what can go. (Seen with two and three of them.)
function M.shed(y)
  if game.tick - (y.shed_t or 0) < 1800 then return false end
  local weak, beacons = false, {}
  for i, e in ipairs(y.ents) do
    if e.n == "beacon" then beacons[#beacons + 1] = i
    elseif e.n == "assembling-machine-3" and up(e) and e.e.status == defines.entity_status.low_power then weak = true end
  end
  y.weak = weak and (y.weak or 0) + 1 or nil
  y.shed_t = game.tick
  if #beacons == 0 or (y.weak or 0) < 4 then return false end
  local i = beacons[#beacons]
  local e = table.remove(y.ents, i)
  if up(e) then e.e.order_deconstruction(y.p.force) elseif e.g and e.g.valid then e.g.destroy() end
  y.weak = nil
  E.log{event = "edge", step = "sheds", what = e.n, left = #beacons - 1}
  return true
end
-- A ship of its own for the last journey, built and loaded in orbit over home while the last studies run. (The one ship there was supplied Aquilo until those were through. Only then was it rebuilt, with
-- nine more bays, and took on four thousand magazines, thirteen hundred rockets and nine hundred shells that its two machines make at one in three hundred ticks: more than half a million ticks, with
-- fifteen hundred blue chips in full chests for all that time.)
-- It begins when Aquilo sends packs and home has chips to spare, and takes only silos nobody else is waiting for.
-- (`KEEP`: it stops loading below that many chips. Down to a hundred and fifty it took them all, the liner flew to Gleba four times without those for the rocket there, and the labs stood for four hundred and
-- fifty thousand ticks with twenty-six hundred packs on the ground.)
M.SPARE, M.KEEP = 600, 450
M.FREE = 150   -- both of them, once the last study is through: nobody else needs a chip then but the base on Aquilo
local function learned() local t = E.force().technologies["physical-projectile-damage-7"]; if t and t.level then M.tune(t.level) end end
local function armed(st) for _, t in ipairs(st.trips or {}) do if t.world == "aquilo" and t.col and t.col.armory then return t.col.armory.ready or false end end return not st.cfg.aquilo_armory end
-- (Or everything is learnt: its science rests from then on, all its packs are home, and "none lies there" kept this ship from ever being begun.)
local function sends(st) if E.force().technologies[M.TECH].researched then return true end for _, t in ipairs(st.trips or {}) do if t.world == "aquilo" then return t.col and t.col.stock_seen and (t.col.stock_seen["cryogenic-science-pack"] or 0) > 0 or false end end return false end
-- Has the last study been learnt, and is everything ready on Aquilo? Then the ship that supplied it rests.
function M.rest(st) return st.edge_yard ~= nil and E.force().technologies[M.TECH].researched and armed(st) end
function M.spare(keep) return E.force().technologies[M.TECH].researched and M.FREE or keep and M.KEEP or M.SPARE end
function M.yard(st, X)
  if st.cfg.edge_yard == false or not st.cfg.edge or not (st.ship and st.ship.polar) or st.ship.edge or st.edge or st.miles and st.miles.edge then return end
  local Yard, home = X.Yard, storage.world or "nauvis"   -- (nothing can be required while the game runs)
  local y, stock = st.edge_yard, st.stock_seen or {}
  if y and y.p and not y.p.valid then
    E.log{event = "edge", step = "lost", at = y.step}
    st.edge_yard, st.edge_lost, y = nil, (st.edge_lost or 0) + 1, nil
  end
  if not y then
    if (st.edge_lost or 0) >= 2 or not sends(st) or (stock["processing-unit"] or 0) < M.spare(false) or (stock["low-density-structure"] or 0) < M.spare(false) / 2 then return end
    local ents, tiles = M.plan()
    if not ents then st.edge_lost = 2; return end
    y = {step = "pack", ents = ents, tiles = tiles, big = true, polar = true, hauler = true, edge = true, o = {}}
    st.edge_yard = y
    E.log{event = "edge", step = "yard"}
  end
  learned()
  local learnt = E.force().technologies[M.TECH].researched
  local v = setmetatable({ship = y}, {__index = st})
  if y.step == "arm" or y.step == "fly" or y.step == "restock" then
    local to = step[y.step](v, X, y.o)
    if to then E.log{event = "edge", step = to}; y.step = to end
    return
  end
  if y.step == "done" then return end
  local can = M.rest(st) or (stock["processing-unit"] or 0) >= M.spare(true) and Yard.can(st, y)
  if y.step == "pack" then
    local want = S.bill(y.ents)
    want["space-platform-starter-pack"], want["space-platform-foundation"], want[M.GUN] = 1, 0, nil
    for _, q in pairs(y.tiles) do if q[1] < -5 or q[1] > 4 or q[2] < -5 or q[2] > 4 then want["space-platform-foundation"] = want["space-platform-foundation"] + 1 end end
    S.modules(y.ents, want)
    Yard.publish(st, want)
    if not can or (stock["space-platform-starter-pack"] or 0) < 1 then return end
    y.p = E.force().create_space_platform{name = "Edge", planet = home, starter_pack = "space-platform-starter-pack"}
    y.step = "hub"
    return
  end
  if not y.p.hub then return end
  -- (Its hub asks for tiles and parts by itself unless told not to, whatever our own list says: every rocket of three silos went up with fifty tiles for it, fourteen and more one after the other, while this yard thought
  -- it had stepped aside for the ship to Aquilo. That one hung over home for 258,000 ticks.)
  if y.p.hub.request_missing_construction_materials then y.p.hub.request_missing_construction_materials = false end
  if y.step == "hub" then
    S.lay(y.p, y.ents, y.tiles)
    y.step = "build"
    E.log{event = "edge", step = "build"}
    return
  end
  local open = M.tend(y.p, y.ents)
  if open > 0 and game.tick % 300 < 60 then S.lay(y.p, y.ents, y.tiles) end
  local miss = S.missing(y.p, y.ents)
  local guns = miss[M.GUN] or 0
  miss[M.GUN] = nil
  local list, ground = nil, {}
  if next(miss) then list, ground = gross(v, X, miss), miss
  elseif y.step == "build" and open <= max(guns, 4) then y.step = "stock"; E.log{event = "edge", step = "stocks"} end
  if y.step == "stock" then
    M.shed(y)
    local holds = function(n) return X.holds(v, n) end
    local want = {}
    for n, q in pairs(M.stores) do want[n] = q end
    -- (finished rockets only out of a full chest of chips: twenty-five fly at a time, or what five hundred are made of)
    local lift = (stock["processing-unit"] or 0) >= 1200 and (stock.rocket or 0) >= 50
    M.brew(y.p, y.ents, {[M.SHELL] = want[M.SHELL], rocket = not lift and want.rocket or nil})
    if not next(miss) then
      local full = M.materials(want, holds, free(y.p))
      if lift then full.rocket = want.rocket end
      -- (Magazines come finished, a hundred to a rocket, while the two machines are at the shells: asked for only when those were done they took 290,000 ticks more.)
      -- (the reactor burns one in twelve thousand ticks from the first on: a few for the machines, all of them at the end)
      local short = false
      for n, q in pairs(want) do short = short or n ~= "uranium-fuel-cell" and holds(n) < q end
      if short then full["uranium-fuel-cell"] = 6 end
      if not short then gift(st, full) end
      list = lack(v, X, full)
      -- Once railguns are known and little is left to make shells of, that comes before everything else and out of the last chips: a rocket lifts what a hundred of them are made of. (Below 450 chips nothing came
      -- up. The hold had 98 of its shells for 160,000 ticks, with eight thousand pieces of cable at home, and the ship left that much after the guns were ready and the last study was through.)
      if holds(M.SHELL) < want[M.SHELL] and (E.force().recipes or {})[M.SHELL] and E.force().recipes[M.SHELL].enabled then
        local need, low = {}, false
        for _, g in ipairs(M.recipe(M.SHELL)) do
          need[g[1]] = full[g[1]]
          low = low or holds(g[1]) < math.min(M.LOW, want[M.SHELL] - holds(M.SHELL)) * g[2]
        end
        local first = low and lack(v, X, need)
        if first then list, can = first, can or (stock["processing-unit"] or 0) >= M.LOW end
      end
      for n, q in pairs(list or {}) do ground[n] = q - holds(n) end
      if not list and not short and learnt and armed(st) then
        X.orders(v, y, {}, home)
        Yard.publish(st, nil)
        X.fly(v, "aquilo")
        y.o, y.step = {}, "arm"
        E.log{event = "edge", step = "arm", yard = true}
        return
      end
    end
  end
  Yard.publish(st, list and ground or nil)
  if can and list then order(v, X, y.o, list, home)
  elseif (y.slots or 0) > 0 and not can then X.orders(v, y, {}, home); y.o.ask = nil end
end
function M.report(st)
  local y = st.edge_yard
  if not y then return st.edge and st.edge.step or nil end
  local h, o = y.p and y.p.valid and y.p.hub and y.p.hub.get_inventory(defines.inventory.hub_main), {step = y.step}
  if h then
    for n in pairs(M.stores) do o[n] = h.get_item_count(n) end
    o.free, o.lacks = h.count_empty_stacks(), y.all
  end
  return o
end
function M.tick(st, X)
  if st.edge or st.edge_yard then learned() end
  if st.edge_yard then
    local rest = M.rest(st)
    if rest and (st.ship.slots or 0) > 0 and X.where(st) == (storage.world or "nauvis") then X.orders(st, st.ship, {}, storage.world or "nauvis") end
    return rest
  end
  if not st.cfg.edge or not st.ship or not st.ship.polar then return false end
  local edge_tech = E.force().technologies[M.TECH].researched
  if not edge_tech then
    local railgun = E.force().technologies.railgun
    if not (st.cfg.aquilo_armory and railgun and railgun.researched) then return false end
  end
  if not st.edge then
    local supplied = not st.cfg.aquilo_armory
    for _, t in ipairs(st.trips or {}) do
      if t.step ~= "run" then return false end
      if t.world == "aquilo" and t.col and t.col.armory then supplied = t.col.armory.ready end
    end
    -- Keep the supply ship working until the real colony can arm it, and if starting early before M.TECH,
    -- only take the polar ship off Aquilo once home already has enough cryogenic packs to finish the last research.
    if not supplied then return false end
    if not edge_tech then
      local cryo_have = (st.stock_seen and st.stock_seen["cryogenic-science-pack"] or 0)
        + (st.pad and st.pad.valid and st.pad.get_inventory(defines.inventory.cargo_landing_pad_main).get_item_count("cryogenic-science-pack") or 0)
        + X.holds(st, "cryogenic-science-pack")
      local need_cryo = E.force().technologies[M.TECH].research_unit_count or 2500
      local prog = E.force().technologies[M.TECH].saved_progress or 0
      if cryo_have < math.ceil(need_cryo * (1 - prog) / 1.12) then return false end
    end
    if not X.where(st) or st.ship.to then return false end
    st.edge = {step = "kit"}
  end
  local o = st.edge
  local f = step[o.step]
  if not f then return false end
  local to = f(st, X, o)
  if to then E.log{event = "edge", step = to}; o.step = to end
  return true
end
return M
