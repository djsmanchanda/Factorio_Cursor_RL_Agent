-- Path: forge/belt/colony.lua | Purpose: A factory on another planet: its own ground, queue, power and stock, supplied through its landing pad.
--
-- The design tools and the build queue are the ones used at home. They work on whatever `storage.world` names and on the state they are handed, so a
-- colony is a second state with its own grid. It has no mall: every part comes from home with the freighter, except what only this ground can make.
-- The engineer sets up the landing pad; robots build the rest around it and leave to it what no robot can: dig, fill machines, craft.
local T = require("terrain")
local E = require("engine")
local D = require("design")
local B = require("blocks")
local R = require("router")
local Hand = require("hand")
local Fleet = require("fleet")
local floor, abs, max, min, ceil = math.floor, math.abs, math.max, math.min, math.ceil
local Manifest = require("manifest")
local Handoff = require("handoff")
local C = {}
local N, EA, SO, W = 0, 4, 8, 12
C.PLANET = {}                      -- name -> how that planet is laid out (vulcanus.lua, gleba.lua)
-- What an engineer on the spot puts together from plates and gears: finished, it weighs three to ten times as much, and a rocket lifts no more than a
-- hundred belts.
C.LIGHT = {
  ["transport-belt"] = {["iron-gear-wheel"] = 0.5, ["iron-plate"] = 0.5}, pipe = {["iron-plate"] = 1},
  ["underground-belt"] = {["iron-gear-wheel"] = 1.25, ["iron-plate"] = 6.25}, ["pipe-to-ground"] = {["iron-plate"] = 7.5},
}
-- (`col.cast`: what machines on the spot make of lighter stuff, for the bill alone the same as made by hand)
-- (Rods are made by hand on Fulgora as long as there are hands: with nobody there home sends them whole, or what they protect is never begun.)
local function made(col, n)
  if n == "lightning-rod" and col.hand and col.hand.away then return nil end
  return C.PLANET[col.world].MADE[n] or col.cast and col.cast[n] or col.crafts and not (col.hand and col.hand.away) and C.LIGHT[n]
end

-- Everything about a colony happens in here: the shared tools look at its surface and its survey.
function C.with(col, f, ...)
  local was = storage.world
  storage.world = col.world
  T.use(col.world)
  R.PATIENCE = 8
  -- (few belts and long ones, with ridges in between: the best way is worth looking for, and so is a dive with red ones, which come along as spares)
  local red, hurry = R.FAST_COST, R.HURRY
  R.FAST_COST, R.HURRY = 12, 1.05
  if not T.ready() then T.survey(E.surface()) end
  local a, b = f(col, ...)
  storage.world = was
  T.use(was or "nauvis")
  R.PATIENCE, R.FAST_COST, R.HURRY = 1, red, hurry
  return a, b
end
function C.new(st, world)
  local col = {world = world, cfg = st.cfg, t0 = st.t0, outpost = true, crafts = st.hand and true or nil, units = {}, queue = {}, active = {}, built = {}, planned = {}, occ = {}, fl = {}, ug = {}, ugb = {}, grid = {},
    ports = {}, posts = {}, pairs = {}, ghosted = {}, pending = {}, reserved = {}, dark = {}, depot_site = {}, pumps = {}, wells = {}, tapped = {}, part_chest = {}, tap_chest = {}, tap_belt = {}, short = {},
    by_hand = {}, stock_seen = {}, hub = {x = 0, y = 0}, robots_up = true, lab_up = true, role = {}, out = {}, wish = {}}
  if not game.planets[world].surface then game.planets[world].create_surface() end
  col.ways = C.PLANET[world].WAYS
  local ok, why = C.with(col, C.PLANET[world].design)
  -- robots see a chest only near a roboport
  if ok then C.with(col, function()
    for i = 1, #col.units do for _, e in pairs(col.units[i].ents) do if e.n:find("%-chest$") and prototypes.entity[e.n].type == "logistic-container" then E.cover(col, e.x, e.y, 23) end end end
  end) end
  E.log{event = "colony", world = world, ok = ok or false, why = why, units = #col.units, bill = ok and C.bill(col) or nil, fail = col.fail}
  return ok and col or nil
end

---------------------------------------------------------------- drawing
-- Pad, silo and first roboport: the pad hands rocket parts straight to the silo. Local tiles 0 .. 22 by 0 .. 9.
C.BASE_W, C.BASE_H = 23, 10
function C.base(col, x, y, reach, score)
  local F = D.find_block(col, C.BASE_W, C.BASE_H, 0, 0, x, y, reach or 60, function(F, rot)
    -- a pad only builds with its middle on even coordinates
    local px, py = F:at(4, 5)
    if px % 2 ~= 0 or py % 2 ~= 0 or rot ~= 0 then return 1e9 end
    local cx, cy = F:at(11, 5)
    return abs(cx - x) + abs(cy - y) + (score and score(F) or 0)
  end, nil, 2)
  if not F then return end
  local px, py = F:at(4, 5)
  if px % 2 ~= 0 or py % 2 ~= 0 then return end
  local port = F:ent("roboport", 19, 1, nil, 4, 4)
  col.base = {F = F, x = port.x, y = port.y}
  col.ports[1] = {x = port.x, y = port.y, k = "p0"}
  col.posts.p0 = {}
  local sx, sy = F:at(4, -2)
  col.land = {x = sx, y = sy}
  col.pad_unit = E.add(col, {kind = "pad", ents = {F:ent("cargo-landing-pad", 0, 1, N, 8, 8, {role = "pad"})}, frame = "p0"}).id
  local camp = {port, F:ent("medium-electric-pole", 8, 0), F:ent("medium-electric-pole", 16, 0), F:ent("storage-chest", 19, 6), F:ent("storage-chest", 20, 6)}
  E.join(col, camp)
  col.root = E.add(col, {kind = "port", key = "p0", ents = camp, frame = "p0"}).id
  return F
end
-- The rocket silo and the arms that load its parts from the pad. It is far too heavy for a rocket and is put together here.
function C.silo(col)
  local F = col.base.F
  local e = {F:ent("rocket-silo", 9, 1, N, 9, 9, {recipe = "rocket-part", role = "silo"})}
  -- (without filters they pick up anything: a silo takes it for cargo)
  for b, n in ipairs{"processing-unit", "low-density-structure", "rocket-fuel"} do e[#e + 1] = F:ent("fast-inserter", 8, b, W, 1, 1, {filter = n}) end
  local u = E.add(col, {kind = "silo", ents = e, frame = "p0"})
  if col.local_fuel then
    local feed = {
      F:ent("fast-inserter", 18, 7, EA, 1, 1, {filter = "rocket-fuel"}),
      F:ent("requester-chest", 19, 7, nil, 1, 1, {role = "local_fuel_req"}),
      F:ent("medium-electric-pole", 18, 5),
    }
    local fu = E.add(col, {kind = "fuel-feed", ents = feed, frame = "p0", deps = {[u.id] = true}})
    fu.aside = true
  end
  return u
end
-- `n` solar fields near the base.
function C.fields(col, n, x, y)
  for _ = 1, n do
    local F = D.find_block(col, Fleet.FIELD, Fleet.FIELD, 0, 0, x or col.base.x, y or col.base.y, 110, function(F) local a, b = F:at(9, 9); return abs(a - (x or col.base.x)) + abs(b - (y or col.base.y)) end, nil, 1)
    if not F then return false end
    E.emit(col, "solar", Fleet.field(F), {size = 30})
  end
  return true
end
-- Robots for the first roboport.
function C.robots(col, build, carry)
  local p = col.ports[1]
  E.add(col, {kind = "robots", ents = {}, extra = {["construction-robot"] = build, ["logistic-robot"] = carry}, loads = {{n = "construction-robot", q = build, x = p.x, y = p.y}, {n = "logistic-robot", q = carry, x = p.x, y = p.y}}, deps = {[col.root] = true}})
end
-- Mining strip of electric drills with its belt to a place: (gx, gy) is the last tile, entered with heading gd.
function C.mine(col, kind, ore, n, gx, gy, gd)
  local s = D.find_strip(col, ore, n, gx, gy, "strip")
  if not s then return nil, "no " .. ore end
  D.unshut(col, s)
  local run = D.run_belt(col, kind, s.exit[1], s.exit[2], s.dir, gx, gy, gd)
  if not run then return nil, kind .. " run" end
  E.emit(col, kind .. "-belt", run, {nowire = true, size = 40})
  for i = #s.run, 1, -1 do
    local r, below = s.run[i], s.run[i + 1]
    if below then for m = r.m + 1, below.m - 1 do E.emit(col, kind .. "-mine", B.strip_module(s.F, m, {})) end end
    E.emit(col, kind .. "-mine", B.strip_module(s.F, r.m, r.keep))
  end
  return s
end
-- Pipe from the nearest shore to a tile. The pump gives whatever the shore holds.
function C.pump(col, kind, gx, gy)
  local s = D.shore(col, gx, gy)
  if not s then return nil, "no shore" end
  E.claim(col, {s.e}); col.pumps[#col.pumps + 1] = {floor(s.e.x), floor(s.e.y)}
  local e = R.pipe(col, {{s.x, s.y, s.q}}, gx, gy)
  if not e then return nil, kind .. " " .. tostring(R.why) end
  E.claim(col, e)
  if not D.relay(col, e, {}) then return nil, kind .. " too far" end
  e[#e + 1] = s.e
  E.emit(col, kind, e, {nowire = true, size = 30})
  return true, e
end
-- Pumpjacks on the best wells of the nearest field, with one pipe to a tile.
function C.wells(col, kind, name, n, gx, gy)
  local all, best = E.surface().find_entities_filtered{name = name, area = {{-T.R + 30, -T.R + 30}, {T.R - 30, T.R - 30}}}, nil
  local list = {}
  for _, w in pairs(all) do list[#list + 1] = {x = w.position.x, y = w.position.y, a = w.amount, v = abs(w.position.x - gx) + abs(w.position.y - gy) - min(w.amount / 3e5, 10) * 6} end
  table.sort(list, function(p, q) if p.v ~= q.v then return p.v < q.v end return p.x < q.x end)
  for i = 1, min(8, #list) do
    local w = list[i]
    local jack = {n = "pumpjack", x = w.x, y = w.y}
    if not best and E.free(col, {jack}) then
      local finish = E.provisional(col, {jack})
      local pipes, tag = R.pipe(col, D.jack_starts(w), gx, gy, true)
      if pipes then
        E.claim(col, pipes)
        jack.d = R.DIR[tag]
        if not D.relay(col, pipes, {}) then finish(false); return nil, kind .. " too far" end
        finish(true)
        E.emit(col, kind, pipes, {nowire = true, size = 30})
        E.emit(col, kind, {jack, E.spot(col, w.x + 2, w.y, "medium-electric-pole", 3)})
        best = w
      else finish(false) end
    end
  end
  if not best then return nil, "no " .. name end
  return true
end

---------------------------------------------------------------- stock and queue
local function network(col) return E.surface().find_logistic_network_by_position({col.base.x, col.base.y}, "player") end
local PAD = defines.inventory.cargo_landing_pad_main
local function stock(col)
  local o, net, h = {}, network(col), col.hand
  local function add(l) for _, i in pairs(l) do o[i.name] = (o[i.name] or 0) + i.count end end
  if net then for _, i in pairs(net.get_contents()) do if i.quality == "normal" then o[i.name] = (o[i.name] or 0) + i.count end end end
  if h and not h.away then
    add(h.c.get_main_inventory().get_contents())
    for _, q in ipairs(h.out) do local x = q.ent.e; if x and x.valid and (q.furnace or not net or x.type ~= "logistic-container" and x ~= col.pad) then add((q.furnace and x.get_output_inventory() or x == col.pad and x.get_inventory(PAD) or x.get_inventory(defines.inventory.chest)).get_contents()) end end
  elseif not net and col.pad and col.pad.valid then add(col.pad.get_inventory(PAD).get_contents()) end
  return o
end
-- Everything still to be put down or filled in, as items. `first`: only that many pieces of the queue, and without the silo, whose steel and concrete
-- fill a hold of their own.
-- (`silo`: count that too, although only the first pieces were asked for)
function C.bill(col, first, order, silo)
  local b = {}
  for i, id in ipairs(order or col.queue) do if not (first and (i > first or not silo and col.units[id].kind == "silo") or col.initial_only and not col.units[id].early or col.units[id].here) then for n, q in pairs(col.units[id].bom) do b[n] = (b[n] or 0) + q end end end
  for _, id in ipairs(col.active) do
    local u = col.units[id]
    for _, e in pairs(u.ents) do if not (e.e and e.e.valid) then b[e.item or e.n] = (b[e.item or e.n] or 0) + 1 end end
    for _, l in ipairs(u.loads or {}) do if l.q > 0 then b[l.n] = (b[l.n] or 0) + l.q end end
    for _, t in ipairs(u.tiles or {}) do if E.needs_tile(game.surfaces[col.world], t) then b[u.tile] = (b[u.tile] or 0) + 1 end end
  end
  -- what is made here is ordered as what goes into it, unless it is made already or the hands are on it
  local P = C.PLANET[col.world]
  local h = col.hand and not col.hand.away and col.hand.c.crafting_queue or {}
  for _, l in ipairs{P.MADE, col.cast or {}, C.LIGHT} do for n, q in pairs(l) do if b[n] and made(col, n) then
    b[n] = b[n] - (col.stock_seen[n] or 0)
    for _, c in pairs(h) do if c.recipe == n then b[n] = b[n] - c.count * prototypes.recipe[n].products[1].amount end end
    b[n] = max(0, b[n])
    for item, k in pairs(q) do b[item] = (b[item] or 0) + ceil(k * b[n]) end
    b[n] = nil
  end end end
  for n in pairs(P.DUG) do b[n] = nil end
  return b
end
-- What is missing for as many pieces in line, one after the other, as `room` stacks hold the parts of: what a ship should bring first.
function C.soon(col, room)
  local miss = {}
  local order = col.cfg.export_kit and Manifest.order(col)
  for n = #col.queue, 0, -1 do
    local s = 0
    miss = {}
    for item, q in pairs(C.bill(col, n, order)) do
      local lack = q - (col.stock_seen[item] or 0)
      if lack > 0 then miss[item] = lack; s = s + ceil(lack / prototypes.item[item].stack_size) end
    end
    if s <= room then break end
  end
  return miss
end
-- Something was flattened: back on the list it goes, ahead of everything else. (Robots put it up again; only what is lost for good has to be ordered.)
function C.died(col, x)
  col.hit = game.tick
  if not col.index then
    col.index = {}
    for _, u in ipairs(col.units) do for _, e in pairs(u.ents) do col.index[e.n .. ":" .. e.x .. ":" .. e.y] = e end end
  end
  local e = col.index[x.name .. ":" .. x.position.x .. ":" .. x.position.y]
  if not e or e.mend then return end
  e.e, e.dep, e.mend = nil, nil, true
  E.add(col, {kind = "mend", ents = {e}, frame = "p0"})
  table.insert(col.queue, 1, table.remove(col.queue))
end
local function finish(col, u)
  local h = col.hand
  for _, e in pairs(u.ents) do
    local x = e.e
    if E.WIRE[e.n] then col.dark[#col.dark + 1] = x end
    e.mend = nil
    if e.recipe then x.set_recipe(e.recipe); if e.d and x.direction ~= e.d and x.supports_direction then x.direction = e.d end end
    if e.bar then x.get_inventory(defines.inventory.chest).set_bar(e.bar) end
    if e.role then col.role[e.role] = x end
    if e.ask then E.ask(x, e.ask) end
    if e.role == "pad" then col.pad = x end
    if e.role == "silo" then col.silo = x; x.use_transitional_requests = true end
    if h and e.takes then h.out[#h.out + 1] = {ent = e, x = e.x, y = e.y, furnace = true, brood = e.role == "egg1" or nil} end
    if h and e.role == "pad" then h.out[#h.out + 1] = {ent = e, x = e.x, y = e.y, store = true} end
  end
  if u.act then
    local m = col.role[u.act.role]
    if m and m.valid then
      for _, i in pairs(m.set_recipe(u.act.recipe)) do if h then h.c.insert{name = i.name, count = i.count} end end
      -- nobody waits any longer for what it made before
      for _, l in ipairs{col.active, col.queue} do for _, id in ipairs(l) do for _, q in ipairs(col.units[id].loads or {}) do if q.x == m.position.x and q.y == m.position.y then q.q = 0 end end end end
    end
  end
  if h then Hand.adopt(col, u) end
end
-- The engineer again, after being killed. What was in the pockets lies where the body fell.
function C.respawn(col)
  local s, q = game.surfaces[col.world], col.hand
  Hand.fell(q)
  for _, b in pairs(s.find_entities_filtered{type = "character-corpse", limit = 3}) do
    if not Hand.guarded(b.position.x, b.position.y) and not b.get_inventory(defines.inventory.character_corpse).is_empty() then q.out[#q.out + 1] = {ent = {n = b.name, x = b.position.x, y = b.position.y, e = b}, x = b.position.x, y = b.position.y, store = true, corpse = true} end
  end
  q.c = s.create_entity{name = "character", position = s.find_non_colliding_position("character", {col.land.x, col.land.y}, 40, 0.5), force = E.force()}
  -- the turrets of the lost fight are still out there
  local left = {}
  for _, g in pairs(s.find_entities_filtered{name = "gun-turret", force = "player"}) do if not Hand.guarded(g.position.x, g.position.y) then left[#left + 1] = {n = g.name, x = g.position.x, y = g.position.y} end end
  if #left > 0 then E.add(col, {kind = "clear", ents = {}, remove = left}) end
  for _, k in ipairs{"goal", "final", "path", "dig", "dig_e", "flee", "asked", "lost", "idle", "slip"} do q[k] = nil end
  q.todo, q.sites, q.cool = {}, {}, 0
  return q.c
end
-- Count only additional slots. A part stack in the pad can still take the rest of its load.
function C.needs_room(inside, missing)
  local slots = 0
  for name, count in pairs(missing) do
    local have, size = inside.get_item_count(name), prototypes.item[name].stack_size
    slots = slots + ceil((have + count) / size) - ceil(have / size)
  end
  return slots > 0 and inside.count_empty_stacks() < slots
end
-- What a pad throws out goes to slots of its own, where neither the engineer nor the count of what is here looks: only robots with a chest to go to bring it back.
function C.can_clear(net) return net and net.valid and net.all_logistic_robots > 0 and #net.storages > 0 or false end
-- What of a list the pad has room for, small orders first and of the big ones as much as fits: the rest follows as those are used up. (A whole base is ninety-five stacks, a pad holds eighty. Concrete and
-- heat pipes filled it to the last slot, the one heat exchanger of the power station stayed in the ship, and the engineer stood idle for nine hundred thousand ticks and six more flights.)
-- What the next pieces take goes before everything (`next_`).
C.SPARE_SLOTS = 4
function C.fitting(ask, inside, next_)
  local room, size, need = #inside - C.SPARE_SLOTS, {}, {}
  local asked, sum = {}, 0
  for _, q in ipairs(ask) do asked[q[1]] = true; size[q[1]] = prototypes.item[q[1]].stack_size; need[q[1]] = ceil(q[2] / size[q[1]]); sum = sum + need[q[1]] end
  for _, i in pairs(inside.get_contents()) do if not asked[i.name] then room = room - ceil(i.count / prototypes.item[i.name].stack_size) end end
  if sum <= room then return ask end
  local order, out = {}, {}
  for _, q in ipairs(ask) do order[#order + 1] = q[1] end
  local given = {}
  local function give(n, stacks) local k = min(stacks, max(0, room), need[n] - (given[n] or 0)); if k > 0 then given[n] = (given[n] or 0) + k; room = room - k end end
  table.sort(order, function(a, b) if need[a] ~= need[b] then return need[a] < need[b] end return a < b end)
  for _, n in ipairs(order) do if next_ and next_[n] then give(n, ceil(next_[n] / size[n])) end end
  for _, n in ipairs(order) do give(n, min(3, need[n])) end
  -- (a stack each in turn, till nothing is left)
  local more = true
  while more and room > 0 do more = false; for _, n in ipairs(order) do if (given[n] or 0) < need[n] and room > 0 then give(n, 1); more = true end end end
  for _, q in ipairs(ask) do if (given[q[1]] or 0) > 0 then out[#out + 1] = {q[1], min(q[2], given[q[1]] * size[q[1]])} end end
  return out
end
-- What the landing pad asks of the ships overhead: whatever is still missing, and what the colony keeps in stock. The silo alone takes ten rockets of
-- concrete: `col.first` is what is missing without it, and is loaded before anything else.
function C.passing(col, ask, st)
  local s = st and st.ship
  local t = s and s.hop and st.trips and st.trips[s.hop]
  local p = s and s.p
  if not (t and t.kit and p and p.valid and p.hub and p.space_location and p.space_location.name == col.world) then return ask end
  local hold, some = p.hub.get_inventory(defines.inventory.hub_main), {}
  for _, q in ipairs(ask) do
    local spare = t.kit[q[1]] and hold.get_item_count(q[1]) - t.kit[q[1]] or q[2]
    if spare > 0 then some[#some + 1] = {q[1], min(q[2], spare)} end
  end
  return some
end
local function requests(col, have)
  if not (col.pad and col.pad.valid) then return end
  local P = C.PLANET[col.world]
  local inside = col.pad.get_inventory(PAD)
  -- (what the silo takes has to lie in the pad: in somebody's pockets it is of no use)
  local stock = P.stock and P.stock(col) or P.STOCK
  local stay = col.silo and col.silo.valid and stock or {}
  -- (its first rocket is ordered together with the silo: ordered after it, that came a whole round of the freighter later)
  local soon = {}
  if not next(stay) then for n, q in pairs(stock or {}) do soon[n] = col.cfg.export_kit and q or ceil(q / 2) end end
  local function lacks(want, stay)
    for n, q in pairs(P.SPARE) do want[n] = (want[n] or 0) + q end
    if P.reserve then for n, q in pairs(P.reserve(col)) do want[n] = (want[n] or 0) + q end end
    for n in pairs(stay) do want[n] = want[n] or 0 end
    local names, ask, miss = {}, {}, {}
    for n in pairs(want) do names[#names + 1] = n end
    table.sort(names)
    for _, n in ipairs(names) do
      -- the pad holds eighty stacks: what lies in the pockets and the machines already counts
      local lack = max(0, want[n] - ((have[n] or 0) - inside.get_item_count(n))) + (stay[n] or 0)
      if lack > 0 then ask[#ask + 1] = {n, lack}; if lack > inside.get_item_count(n) then miss[n] = lack - inside.get_item_count(n) end end
    end
    return ask, miss
  end
  local ask, all = lacks(C.bill(col), next(stay) and stay or soon)
  -- (no better machines for a colony whose packs lie there by the thousand: two hundred modules for Fulgora, a thousand chips, beside twenty-nine hundred packs)
  local seen = storage.F and storage.F.received
  -- (nor from the day Aquilo is found: a hundred and seventy-seven for Fulgora stood in line before the forty-eight that Aquilo's own machines wait for)
  local force = E.force and E.force()
  local cold = force and force.technologies and force.technologies["planet-discovery-aquilo"]
  if col.world ~= "aquilo" and ((have[P.PACK] or 0) >= 1500 or seen and (seen["cryogenic-science-pack"] or 0) > 0 or type(cold) ~= "number" and cold and cold.researched) then
    for i = #ask, 1, -1 do if ask[i][1]:find("%-module") then all[ask[i][1]] = nil; table.remove(ask, i) end end
  end
  local _, first = lacks(C.bill(col, #col.queue), stay)
  -- (nor the better ones for speed before the beacons of the biolabs at home have theirs)
  if storage.F and storage.F.bio_saves then
    for i = #ask, 1, -1 do if ask[i][1] == "speed-module-2" then table.remove(ask, i) end end
    all["speed-module-2"], first["speed-module-2"] = nil, nil
  end
  col.want, col.first = all, first
  -- (the ship for the Edge hangs overhead with what it needs for a journey nobody brings it anything on: the pad took all forty-two of its fuel cells, and it never left)
  if col.guest then
    local some = {}
    for _, q in ipairs(ask) do if (P.STOCK or {})[q[1]] then some[#some + 1] = q end end
    ask = some
  end
  -- (A ship that only passes with the kit for the next planet: what belongs to that stays aboard. The pad on Vulcanus took ten roboports, 51 poles, twenty robots and 1,140 plates of steel out of the one for Gleba, and
  -- he stood idle there for eighty thousand ticks, until another flight had brought the same again.)
  ask = C.passing(col, ask, storage and storage.F)
  local soon_ = {}
  for i = 1, min(6, #col.queue) do for n, q in pairs(col.units[col.queue[i]].bom or {}) do soon_[n] = (soon_[n] or 0) + q end end
  ask = C.fitting(ask, inside, soon_)
  local point = col.pad.get_requester_point()
  local sec = point.sections[1] or point.add_section()
  for i, q in ipairs(ask) do sec.set_slot(i, {value = {type = "item", name = q[1], quality = "normal"}, min = q[2], import_from = col.world}) end
  for k = #ask + 1, col.asks or 0 do sec.clear_slot(k) end
  col.asks = #ask
  -- A rocket cannot unload a new item into a full pad. While space is short,
  -- let robots move only unrequested surplus into the colony's storage chests.
  point.trash_not_requested = C.can_clear(network(col)) and C.needs_room(inside, all)
end
-- The game lets demolishers doze while no player looks, wherever they happen to be. With somebody on the planet they are awake and walk their rounds.
local function rouse(col)
  if col.world ~= "vulcanus" then return end
  if game.tick % 600 >= col.cfg.plan_every then return end
  local here = col.hand and not col.hand.away and col.hand.c.valid and col.hand.c.position
  for _, u in pairs(E.surface().get_segmented_units()) do
    local a = u.get_body_nodes()[1]
    local near = here and max(abs((a.x or a[1]) - here.x), abs((a.y or a[2]) - here.y)) < 400
    u.minimum_activity_mode = near and defines.segmented_unit_activity_mode.full or nil
  end
end
local function plan(col)
  rouse(col)
  E.track(col, finish)
  if #col.dark > 0 then E.light(col) end
  local have = stock(col)
  col.stock_seen = have
  local P = C.PLANET[col.world]
  local left, keep, wish, craft, dig = {}, {}, {}, {}, false
  local lost, making
  -- by hand, down to what has to be gathered for it
  local rec = Hand.recipes(col)
  local batch = {}
  -- What the hands are on already is not begun again. (One tower was wanted, a tower takes ten seconds and this is looked at every second: parts for a second one were
  -- fetched meanwhile, and it was made as well. The last chamber of the colony then waited sixty-five thousand ticks for three circuits.)
  local doing = {}
  if col.hand then Hand.wip(col, doing) end
  local function made_here(n, q, depth)
    local d = min(q, doing[n] or 0)
    if d > 0 then doing[n], q = doing[n] - d, q - d end
    if q <= 0 then return end
    craft[#craft + 1] = {item = n, n = q}
    local r = rec[n]
    if not r or depth > 4 then return end
    -- (what takes something that rots is looked at below, all of it together)
    if P.FRESH then for ing in pairs(r.i) do if P.FRESH[ing] then batch[n] = (batch[n] or 0) + q; return end end end
    for ing, amt in pairs(r.i) do
      local all = amt * ceil(q / r.y)
      local miss = all - (left[ing] or 0)
      if P.DIG[ing] then wish[ing] = (wish[ing] or 0) + all
      elseif miss > 0 and made(col, ing) then made_here(ing, miss, depth + 1) end
    end
  end
  for _, l in ipairs{col.queue, col.active} do for _, id in ipairs(l) do if col.units[id].makes then making = true end end end
  for n, q in pairs(have) do left[n] = max(0, q - (col.ghosted[n] or 0)) end
  -- what was at hand when a job began and has rotted on the way is made again
  for _, id in ipairs(col.active) do for _, l in ipairs(col.units[id].loads or {}) do
    if l.q > 0 and (have[l.n] or 0) < l.q then
      if made(col, l.n) then made_here(l.n, l.q - (have[l.n] or 0), 0) elseif P.DIG[l.n] then wish[l.n] = (wish[l.n] or 0) + l.q; dig = true end
    end
  end end
  -- So is what a piece takes that has been ordered for a minute: belts for it went into underground ones, and one that nobody made again stopped all of Aquilo.
  local gone = {}
  for _, id in ipairs(col.active) do local u = col.units[id]; if game.tick - (u.placed or game.tick) > 3600 then
    for _, e in pairs(u.ents) do local n = e.item or e.n; if C.LIGHT[n] and not (e.e and e.e.valid) then gone[n] = (gone[n] or 0) + 1 end end
  end end
  for n, q in pairs(gone) do if (have[n] or 0) < q and made(col, n) then made_here(n, q - (have[n] or 0), 0) end end
  for _, id in ipairs(col.queue) do
    local u = col.units[id]
    local ready, ok = not P.ready or P.ready(col, u), true
    for d in pairs(u.deps or {}) do if not col.units[d].done then ready = false end end
    if ready then for n, q in pairs(u.bom) do
      if (left[n] or 0) < q then
        ok = false
        -- things are gathered for one piece at a time; what the machines here make is taken out as it comes, or they stop on a full tray
        if P.DIG[n] then if not dig then dig = true; wish[n] = max(wish[n] or 0, q) end elseif P.DUG[n] and not u.remote and not made(col, n) then wish[n] = (wish[n] or 0) + q end
        if made(col, n) then
          made_here(n, q - (left[n] or 0), 0)
          -- lost on the way, and nobody is on another one
          if P.REMAKE and P.REMAKE[n] and not lost and not making then lost = n end
        end
      end
    end end
    if ready and ok and #col.active < 60 then
      E.place(col, u)
      for n, q in pairs(u.bom) do left[n] = left[n] - q end
    else keep[#keep + 1] = id end
  end
  -- What rots within minutes is fetched last: once everything else that goes with it lies ready for all of them.
  local function at_hand(n, q, depth)
    if (have[n] or 0) >= q then return true end
    local r = made(col, n) and depth < 4 and rec[n]
    if not r then return false end
    for ing, amt in pairs(r.i) do if not at_hand(ing, amt * ceil((q - (have[n] or 0)) / r.y), depth + 1) then return false end end
    return true
  end
  local due = false   -- a piece lacks nothing but what rots
  for n, q in pairs(batch) do
    local r, all = rec[n], true
    local k = ceil(q / r.y)
    -- (with a brood of our own as many as there is enough for: none of five chambers was made while plates for three lay there)
    local function paid(k) for ing, amt in pairs(r.i) do if not P.FRESH[ing] and not at_hand(ing, amt * k, 1) then return false end end return true end
    if col.breeds then local m = k; while m > 0 and not paid(m) do m = m - 1 end; if m > 0 then k = m end end
    for ing, amt in pairs(r.i) do if not P.FRESH[ing] and not at_hand(ing, amt * k, 1) then
      all = false
      if P.DIG[ing] then wish[ing] = (wish[ing] or 0) + amt * k elseif made(col, ing) then made_here(ing, amt * k - (have[ing] or 0), 1) end
    end end
    due = due or all
    if all then for ing, amt in pairs(r.i) do
      if P.FRESH[ing] then wish[ing] = (wish[ing] or 0) + amt * k
      elseif (have[ing] or 0) < amt * k then made_here(ing, amt * k - (have[ing] or 0), 1) end
    end end
  end
  col.queue, col.wish, col.by_hand, col.fresh_due = keep, wish, craft, due
  col.idle = #keep == 0 and #col.active == 0 or nil   -- nothing left to do: pockets go back into the chests
  col.lost_t = lost and (col.lost_t or game.tick) or nil
  if lost and game.tick - col.lost_t > 5400 then col.lost_t = nil; E.log{event = "remake", item = lost, world = col.world}; P.remake(col, lost) end
  if game.tick % 600 < col.cfg.plan_every then requests(col, have) end
  if P.tend and game.tick % 300 < col.cfg.plan_every then P.tend(col, have) end
  if col.cfg.handoff ~= false and game.tick % 300 < col.cfg.plan_every then
    Handoff.observe(col, P, E.force().get_item_production_statistics(E.surface()), game.tick)
  end
  if col.hand and not col.hand.away then col.dig = P.GATHER; Hand.triggers(col); Hand.plan(col) end
end
function C.tick(st, col)
  if not col.landed then return end
  -- (`slots` are places for roboports along a bus: a colony that kept the number of its requests there broke the game off as soon as it wanted another port. Older saves still do)
  if type(col.slots) == "number" then col.asks, col.slots = col.slots, nil end
  local h = col.hand
  if h and not h.away and not h.c.valid then return end
  local do_hand = h and not h.away
  local do_plan = (game.tick - st.t0) % col.cfg.plan_every == 0
  if not do_hand and not do_plan then return end
  local was = storage.world
  storage.world = col.world
  if do_hand then Hand.tick(col) end
  if do_plan then
    T.use(col.world)
    plan(col)
    T.use(was or "nauvis")
  end
  storage.world = was
end
-- What every machine with a name of its own is doing, for the log: which of them the others wait for.
function C.work(col)
  local names, out = {}, {}
  for k, v in pairs(defines.entity_status or {}) do names[v] = k end
  for k, e in pairs(col.role or {}) do
    if type(e) ~= "number" and e and e.valid and e.type == "assembling-machine" then out[k] = names[e.status] or "?" end
  end
  return out
end
function C.report(col)
  local head = {}
  for i = 1, min(4, #col.queue) do local u = col.units[col.queue[i]]; head[i] = {u.kind, u.bom} end
  local h = col.hand and not col.hand.away and col.hand.c.valid and col.hand
  local flow = {}
  local stats = E.force().get_item_production_statistics(game.surfaces[col.world])
  for _, n in ipairs(C.PLANET[col.world].WATCH) do flow[n] = stats.get_input_count(n) end
  local silo = nil
  if col.silo and col.silo.valid then
    local inv = col.silo.get_inventory(defines.inventory.rocket_silo_rocket)
    silo = {parts = col.silo.rocket_parts, status = col.silo.rocket_silo_status, load = inv and inv.get_contents() or nil, net = col.silo.logistic_network and col.silo.logistic_network.network_id or false, packs = col.stock_seen[C.PLANET[col.world].PACK],
      auto = col.silo.use_transitional_requests}
    local n = game.surfaces[col.world].find_logistic_network_by_position({col.base.x, col.base.y}, "player")
    silo.home = n and {n.network_id, n.available_logistic_robots, n.all_logistic_robots, n.get_item_count(C.PLANET[col.world].PACK)}
  end
  return {work = C.work(col), handoff = col.handoff, rescue = col.rescue, silo = silo, queue = #col.queue, active = #col.active, built = col.built, head = head, made = flow, want = col.want, wish = col.wish, doing = h and h.doing, at = h and {floor(h.c.position.x), floor(h.c.position.y)}, need = h and h.need, dark = #col.dark,
    hand = h and {goal = h.goal, final = h.final, asked = h.asked, ask_t = h.ask_t and game.tick - h.ask_t, path = h.path and #h.path, leg = h.leg, cool = h.cool - game.tick, idle = h.idle and h.idle - game.tick, dig = h.dig and h.dig.n, todo = #h.todo, tries = h.tries, pocket = h.pocket, stats = h.stats} or nil}
end
return C
