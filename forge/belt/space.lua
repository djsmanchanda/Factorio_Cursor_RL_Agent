-- Path: forge/belt/space.lua | Purpose: The space platform: collect asteroid chunks, crush them and turn them into science packs.
--
-- Everything stands round the hub, which is the platform's chest. Three arms each hold an asteroid collector and a crusher for
-- one kind of chunk; a furnace and assemblers take the other places. Circuit conditions keep the hub from filling up.
local frame = require("frame")
local E = require("engine")
local B = require("blocks")
local K = require("tech")
local S = {}
local N, EA, SO, W = 0, 4, 8, 12

-- Local frame: the hub's upper edge lies at b = -4, a runs -4 .. 3 along it. A side has two places, three tiles wide.
local ARMS = {
  {rot = 0, chunk = "metallic-asteroid-chunk", recipe = "metallic-asteroid-crushing", gives = "iron-ore", keep = 200},
  {rot = 1, chunk = "oxide-asteroid-chunk", recipe = "oxide-asteroid-crushing", gives = "ice", keep = 100},
  {rot = 3, chunk = "carbonic-asteroid-chunk", recipe = "carbonic-asteroid-crushing", gives = "carbon", keep = 100},
}
local PLACES = {
  {rot = 0, n = "electric-furnace", gives = "iron-plate", keep = 200},
  {rot = 1, n = "assembling-machine-2", recipe = "space-science-pack", gives = "space-science-pack", keep = 2000},
  {rot = 3, n = "assembling-machine-2", recipe = "space-science-pack", gives = "space-science-pack", keep = 2000},
}
S.PACK = "space-science-pack"
local STARTER = "space-platform-starter-pack"
local in_line

-- Returns entities and foundation tiles. `panels`: rows of four solar panels below the hub.
function S.plan(panels)
  local e, tiles = {}, {}
  local function pave(F, a, b, w, h)
    for x = a, a + w - 1 do for y = b, b + h - 1 do local tx, ty = F:tile(x, y); tiles[tx .. "," .. ty] = {tx, ty} end end
  end
  for _, q in ipairs(ARMS) do
    local F = frame(nil, 0, 0, q.rot)
    pave(F, -4, -11, 3, 7)
    e[#e + 1] = F:ent("crusher", -4, -7, EA, 3, 2, {recipe = q.recipe})
    e[#e + 1] = F:ent("inserter", -4, -5, N, 1, 1, {gate = q.gives, keep = q.keep})
    e[#e + 1] = F:ent("inserter", -2, -5, SO, 1, 1, {filter = q.chunk})
    e[#e + 1] = F:ent("inserter", -3, -8, N)
    e[#e + 1] = F:ent("asteroid-collector", -4, -11, N, 3, 3, {chunk = q.chunk})
  end
  for _, q in ipairs(PLACES) do
    local F = frame(nil, 0, 0, q.rot)
    pave(F, 1, -8, 3, 4)
    e[#e + 1] = F:ent(q.n, 1, -8, N, 3, 3, {recipe = q.recipe})
    e[#e + 1] = F:ent("inserter", 1, -5, SO, 1, 1, q.recipe and {} or {filter = "iron-ore"})
    e[#e + 1] = F:ent("inserter", 3, -5, N, 1, 1, {gate = q.gives, keep = q.keep})
  end
  -- power: four panels a row (no poles: a platform is one electric network from end to end)
  local F = frame(nil, 0, 0, 0)
  pave(F, -6, 5, 12, 3 * panels)
  for r = 0, panels - 1 do
    for _, a in ipairs{-6, -3, 0, 3} do e[#e + 1] = F:ent("solar-panel", a, 5 + 3 * r, N, 3, 3) end
  end
  return e, tiles
end

-- What the finished platform needs beyond its hub, as items.
function S.bill(ents) local b = {}; for _, e in ipairs(ents) do b[e.n] = (b[e.n] or 0) + 1 end return b end

-- Put the blueprint down round the hub; the platform builds it from what the rockets bring. The same again puts back what asteroids have knocked off.
function S.lay(p, ents, tiles)
  local s, n = p.surface, 0
  for _, t in pairs(tiles) do
    -- (a second blueprint on the same tile would be a second tile to order)
    if s.get_tile(t[1], t[2]).name ~= "space-platform-foundation" and not s.find_entities_filtered{type = "tile-ghost", position = {t[1] + 0.5, t[2] + 0.5}, radius = 0.4, limit = 1}[1] then
      if s.create_entity{name = "tile-ghost", inner_name = "space-platform-foundation", position = {t[1] + 0.5, t[2] + 0.5}, force = p.force} then n = n + 1 end
    end
  end
  for _, e in ipairs(ents) do
    if not s.find_entity(e.n, {e.x, e.y}) and not s.find_entities_filtered{ghost_name = e.n, position = {e.x, e.y}, radius = 0.4, limit = 1}[1] then E.ghost(s, e, p.force); n = n + 1 end
  end
  return n
end
-- A platform may not enclose empty space: the tile that would close a ring round a hole is never built. So holes are filled in.
function S.solid(tiles)
  local full, x0, x1, y0, y1 = {}, -5, 5, -5, 5
  local function key(x, y) return x * 4096 + y end
  for x = -5, 4 do for y = -5, 4 do full[key(x, y)] = true end end   -- the starter pack's own
  for _, t in pairs(tiles) do full[key(t[1], t[2])] = true; x0, x1, y0, y1 = math.min(x0, t[1]), math.max(x1, t[1]), math.min(y0, t[2]), math.max(y1, t[2]) end
  local seen, todo = {[key(x0 - 1, y0 - 1)] = true}, {{x0 - 1, y0 - 1}}
  while #todo > 0 do
    local c = table.remove(todo)
    for _, d in ipairs{{1, 0}, {-1, 0}, {0, 1}, {0, -1}} do
      local x, y = c[1] + d[1], c[2] + d[2]
      local k = key(x, y)
      if x >= x0 - 1 and x <= x1 + 1 and y >= y0 - 1 and y <= y1 + 1 and not full[k] and not seen[k] then seen[k] = true; todo[#todo + 1] = {x, y} end
    end
  end
  for x = x0, x1 do for y = y0, y1 do local k = key(x, y); if not full[k] and not seen[k] then tiles[x .. "," .. y] = {x, y} end end end
  return tiles
end
-- What the platform still misses, as items: blueprints less what its hub holds.
function S.missing(p)
  local want = {}
  for _, g in pairs(p.surface.find_entities_filtered{type = {"entity-ghost", "tile-ghost"}}) do want[g.ghost_name] = (want[g.ghost_name] or 0) + 1 end
  for _, c in pairs(p.hub.get_inventory(defines.inventory.hub_main).get_contents()) do if want[c.name] then want[c.name] = want[c.name] > c.count and want[c.name] - c.count or nil end end
  return want
end
-- Ask the ground for it. By itself a silo launches only full rockets, and the last few inserters would never leave: each request says that
-- what is left, or one rocket's worth of it, is enough.
local LIFT = 1e6
function S.request(p, want, memo)
  local point = p.hub.get_requester_point()
  local sec = memo.section and point.get_section(memo.section)
  if not sec then sec = point.add_section(); memo.section = sec.index end
  local names, i = {}, 0
  for n in pairs(want) do names[#names + 1] = n end
  table.sort(names)
  for _, n in ipairs(names) do
    i = i + 1
    sec.set_slot(i, {value = {type = "item", name = n, quality = "normal"}, min = want[n], minimum_delivery_count = math.min(want[n], math.max(1, math.floor(LIFT / prototypes.item[n].weight))), import_from = p.space_location})
  end
  for k = i + 1, memo.slots or 0 do sec.clear_slot(k) end
  memo.slots = i
end
local function limit(x, e) x.get_or_create_control_behavior().circuit_condition = {first_signal = {type = "item", name = e.gate}, comparator = e.above and ">" or "<", constant = e.above or e.keep} end
-- Another amount for an arm that takes from the hub only what lies there beyond it.
function S.spare(ents, item, n)
  for _, e in ipairs(ents) do if e.above and e.gate == item and e.above ~= n then e.above = n; if e.e and e.e.valid then limit(e.e, e) end end end
end
-- Recipes, filters and circuit conditions of whatever stands by now. Returns how many pieces are still missing.
function S.tend(p, ents)
  local s, hub, open = p.surface, p.hub, 0
  local red = defines.wire_connector_id.circuit_red
  hub.get_or_create_control_behavior().read_contents = true
  for _, e in ipairs(ents) do
    if not (e.e and e.e.valid) then
      local x = s.find_entity(e.n, {e.x, e.y})
      if not x then open = open + 1
      else
        e.e = x
        if e.recipe then x.set_recipe(e.recipe) end
        if e.chunk then x.set_filter(1, e.chunk) end
        if e.gate then
          x.get_wire_connector(red, true).connect_to(hub.get_wire_connector(red, true))
          local c = x.get_or_create_control_behavior()
          c.circuit_enable_disable = true
          limit(x, e)
        end
      end
    end
  end
  return open
end

---------------------------------------------------------------- on the ground
-- Everything one platform is made of.
local function cargo(st)
  -- it is made before the first launch, so that no rocket waits for the mall
  local ents, tiles = S.plan(st.cfg.panels)
  local n = 0
  for _, t in pairs(tiles) do if t[1] < -5 or t[1] > 4 or t[2] < -5 or t[2] > 4 then n = n + 1 end end
  local list = S.bill(ents)
  list["space-platform-starter-pack"], list["space-platform-foundation"] = 1, n
  local names = {}
  for item in pairs(list) do names[#names + 1] = item end
  table.sort(names)
  for _, item in ipairs(names) do
    local q = list[item]
    while q > 0 do local k = math.min(q, 25); E.add(st, {kind = "cargo", ents = {}, extra = {[item] = k}, keep = {[item] = k}}); q = q - k end
  end
  st.orbit = {step = "cargo"}
end
-- Silo, concrete, landing pad and the cargo for the platform, queued behind the second bus. `do_` holds the director's own steps.
-- `share` of what the silo eats is asked for now, and `step` begins the next step of the build: an engineer finishes one thing after the other.
function S.open(st, do_, share, step)
  local d = st.D
  if share then
    for _, l in pairs(d.silo.row.inp) do do_.require(st, l, l.zones.silo * share) end
    return
  end
  for _, p in ipairs(d.rows) do if p.spec.chest then
    for slot, l in pairs(p.row.inp) do do_.require(st, l, p.row.need[slot] * p.row.take) end
    do_.row_base(st, p)
    while p.drawn < p.cells do do_.row_unit(st, p) end
    for _, e in ipairs(B.fluid_cells(p.F, p.spec, 0, p.cells - 1, st.cfg.machine)) do if e.part then E.cover(st, e.x, e.y, 23) end end
  end end
  local s, lab = d.silo, st.designs[1].lab
  if step then step() end
  for _, l in pairs(s.row.inp) do do_.require(st, l, l.zones.silo * (step and 0.4 or 1)) end
  for _, c in ipairs(s.cuts) do do_.lane_to(st, c[1], c[2]) end
  E.emit(st, s.key .. "-belt", s.runs, {nowire = true}); E.emit(st, s.key .. "-belt", s.belts, {nowire = true, size = 40})
  E.cover(st, s.ents[1].x, s.ents[1].y, 20)
  E.emit(st, s.key, s.ents)
  E.emit(st, "pad-belt", d.pad.run, {nowire = true, size = 40})
  E.emit(st, "pad-belt", B.lab_feed(lab.F, lab.cells, d.pad.k, d.pad.at_labs), {nowire = true})
  local two = st.designs[1].labs[2]
  if d.pad.arm then E.emit(st, "pad-belt", d.pad.arm, {nowire = true, size = 40}); E.emit(st, "pad-belt", B.lab_feed(two.F, two.cells, d.pad.k), {nowire = true}) end
  E.emit(st, "pad", B.pad(d.pad.F))
  if step then step() end
  cargo(st)
end
-- One platform makes a third of a white pack a second in a new game, and half a one once inserters carry more. When the target has climbed well past
-- that, or the labs run short of them, another one goes up, as long as no journey needs the rockets.
S.EACH = 0.33
function S.grow(st, want)
  local o = st.orbit
  if not o or o.step ~= "run" or not st.miles.space or E.line(st) > 20 or game.tick - (o.up or st.miles.space + st.t0) < 36000 then return end
  local n = #(st.orbits or {}) + 1
  local labs = st.areas and st.areas.lab
  if n >= (st.cfg.platforms or 1) or want < 1.1 * S.EACH * n and not (labs and (labs.miss[S.PACK] or 0) > 0.15) then return end
  -- (every rocket for a second platform is one the freighter waits for)
  if st.ship and st.ship.step ~= "ready" or st.cfg.planets and not st.ship and (st.hand or not K.locked("thruster")) then return end
  for _, t in ipairs(st.trips or {}) do
    if t.step ~= "run" and t.step ~= "dead" and not (t.step == "find" and not E.force().technologies["planet-discovery-" .. t.world].researched) then return end
  end
  st.orbits = st.orbits or {}
  st.orbits[n] = o
  E.log{event = "orbit", step = "another", n = n + 1, want = want}
  cargo(st)
end

-- Two speed modules for each of the machines that make the packs. They work without a break and hold up the rest of the platform; and between the first white
-- pack and the first journey lie two thousand of them. The hub hands out what a proxy asks for.
local function speed(st, o)
  local list = {}
  for _, e in ipairs(o.ents) do if e.recipe == S.PACK and e.e and e.e.valid then list[#list + 1] = e.e end end
  local n, item = 2 * #list, "speed-module"
  local got = o.p.hub.get_inventory(defines.inventory.hub_main).get_item_count(item)
  local have = st.stock_seen and st.stock_seen[item] or 0
  st.orbit_lack = got < n and have < n - got and {[item] = n - got - have} or nil
  if got < n then st.reserved[item] = n - got; S.request(o.p, {[item] = n}, o); return end
  for _, m in ipairs(list) do
    local k = m.get_module_inventory().index
    o.p.surface.create_entity{name = "item-request-proxy", position = m.position, force = m.force, target = m, modules = {{id = {name = item}, items = {in_inventory = {{inventory = k, stack = 0, count = 1}, {inventory = k, stack = 1, count = 1}}}}}}
  end
  st.reserved[item] = nil
  S.request(o.p, {}, o)
  o.sped = true
  E.log{event = "orbit", step = "modules", n = n}
end
-- What of the platform's cargo has yet to be made. Pieces in line for more than it still misses are cut down to that: rockets take whatever lies there, also
-- what was made for a piece further back.
function in_line(st, want)
  local line, keep = {}, {}
  for _, id in ipairs(st.queue) do
    local u, none = st.units[id], false
    if u.kind == "cargo" and not u.own and not u.bom[STARTER] then
      none = true
      for n, q in pairs(u.bom) do
        local k = math.min(q, math.max(0, (want[n] or 0) - (line[n] or 0)))
        line[n] = (line[n] or 0) + k
        if k > 0 then none = false; u.bom[n], u.keep[n] = k, k end
      end
    end
    if none then u.done = game.tick; st.built[u.kind] = (st.built[u.kind] or 0) + 1 else keep[#keep + 1] = id end
  end
  st.queue = keep
  return line
end
-- The platform's life: ordered when its cargo lies ready, laid out when its hub stands, tended until every piece works.
-- (`promote` moves pieces to the front of the line.)
function S.tick(st, promote)
  local o = st.orbit
  if not o or game.tick % 60 >= st.cfg.plan_every then return end
  local f = E.force()
  -- A rocket takes nine thousand ticks to put together, longer than its parts take to make: four speed modules nearly halve that.
  if not st.silo_fast and st.silo and st.silo.valid and not K.locked("speed-module") then
    st.silo_fast = true
    E.modules(st, "silo-speed", {{n = "rocket-silo", x = st.silo.position.x, y = st.silo.position.y, e = st.silo}}, "speed-module")
  end
  if o.step == "cargo" then
    -- The first rocket carries nothing but the pack a hub comes in. (It used to wait for every tile and panel of the platform, up to fifty thousand ticks, with a
    -- rocket standing ready; those take many rockets anyway and follow as they are made.)
    local function pack(u) return u.kind == "cargo" and not u.own and u.bom[STARTER] ~= nil end
    if promote and not o.first and not st.orbits and not K.locked(STARTER) then
      o.first = true
      local ids = {}
      for _, id in ipairs(st.queue) do local u = st.units[id]; if u.kind == st.D2.silo.key or pack(u) then ids[#ids + 1] = id end end
      promote(st, ids)
    end
    if not (st.silo and st.silo.valid) then return end
    for _, l in ipairs{st.queue, st.active} do for _, id in ipairs(l) do if pack(st.units[id]) then return end end end
    f.unlock_space_platforms()
    o.p = f.create_space_platform{name = "Forge " .. #(st.orbits or {}) + 1, planet = storage.world or "nauvis", starter_pack = "space-platform-starter-pack"}
    o.step = "starter"
    E.log{event = "orbit", step = "ordered"}
  elseif o.step == "starter" then
    if not (o.p and o.p.valid and o.p.hub) then return end
    o.ents, o.tiles = S.plan(st.cfg.panels)
    local n = S.lay(o.p, o.ents, o.tiles)
    o.p.hub.request_missing_construction_materials = false
    o.step, o.t = "build", game.tick
    E.log{event = "orbit", step = "hub", tiles = n}
  elseif o.step == "build" then
    local open = S.tend(o.p, o.ents)
    -- what the platform still misses stays reserved on the ground; what is nowhere is made again
    local want = S.missing(o.p)
    if game.tick % 600 < st.cfg.plan_every then S.request(o.p, want, o) end
    st.reserved, st.orbit_lack, o.want = {}, nil, want
    local line = in_line(st, want)
    for n, all in pairs(want) do
      local q = all - (line[n] or 0)
      local have = st.stock_seen and st.stock_seen[n] or 0
      st.reserved[n] = math.min(q, have)
      if have >= q then o.t = game.tick end
      if game.tick - o.t > 7200 and q > have then st.orbit_lack = st.orbit_lack or {}; st.orbit_lack[n] = q - have end
    end
    if open == 0 and not next(want) then
      o.step, o.up = "run", game.tick
      S.request(o.p, {}, o)
      E.log{event = "orbit", step = "built"}
    end
  elseif o.step == "run" and not o.sped and not K.locked("speed-module") then
    if game.tick % 600 < st.cfg.plan_every then speed(st, o) end
  elseif o.step == "run" and game.tick % 7200 < 60 then
    for _, l in ipairs{st.orbits or {}, {o}} do for _, q in ipairs(l) do
      if q.p and q.p.valid and q.p.hub and S.tend(q.p, q.ents) > 0 then
        -- (one at a time: the rockets serve the platform that is being built)
        for i, x in ipairs(st.orbits or {}) do if x == q then st.orbits[i], st.orbit = o, q end end
        q.step, q.t = "build", game.tick
        E.log{event = "orbit", step = "mends", pieces = S.lay(q.p, q.ents, q.tiles)}
        return
      end
    end end
  end
  if o.p and o.p.valid and o.p.surface and st.pad and st.pad.valid and not st.pad_set then
    st.pad_set = true
    local point = st.pad.get_requester_point()
    local sec = point.sections[1] or point.add_section()
    sec.set_slot(1, {value = {type = "item", name = S.PACK, quality = "normal"}, min = 200, import_from = storage.world or "nauvis"})
  end
  if not st.miles.space and st.pad and st.pad.valid and st.pad.get_inventory(defines.inventory.cargo_landing_pad_main).get_item_count(S.PACK) > 0 then
    st.miles.space = game.tick - st.t0
    E.log{event = "milestone", name = "space"}
  end
end
-- Packs made in orbit so far.
function S.made(st)
  local n = 0
  for _, l in ipairs{st.orbits or {}, {st.orbit}} do for _, o in ipairs(l) do
    if o.p and o.p.valid and o.p.surface then n = n + E.force().get_item_production_statistics(o.p.surface).get_input_count(S.PACK) end
  end end
  return n
end
return S
