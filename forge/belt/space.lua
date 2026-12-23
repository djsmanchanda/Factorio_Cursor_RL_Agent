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
    e[#e + 1] = F:ent("medium-electric-pole", -3, -5)
    e[#e + 1] = F:ent("inserter", -3, -8, N)
    e[#e + 1] = F:ent("medium-electric-pole", -4, -8)
    e[#e + 1] = F:ent("asteroid-collector", -4, -11, N, 3, 3, {chunk = q.chunk})
  end
  for _, q in ipairs(PLACES) do
    local F = frame(nil, 0, 0, q.rot)
    pave(F, 1, -8, 3, 4)
    e[#e + 1] = F:ent(q.n, 1, -8, N, 3, 3, {recipe = q.recipe})
    e[#e + 1] = F:ent("inserter", 1, -5, SO, 1, 1, q.recipe and {} or {filter = "iron-ore"})
    e[#e + 1] = F:ent("inserter", 3, -5, N, 1, 1, {gate = q.gives, keep = q.keep})
    e[#e + 1] = F:ent("medium-electric-pole", 2, -5)
  end
  -- power: four panels a row with a pole column in the middle
  local F = frame(nil, 0, 0, 0)
  pave(F, -7, 4, 14, 1); pave(F, -7, 5, 13, 3 * panels)
  for r = 0, panels - 1 do
    for _, a in ipairs{-7, -4, 0, 3} do e[#e + 1] = F:ent("solar-panel", a, 5 + 3 * r, N, 3, 3) end
    e[#e + 1] = F:ent("medium-electric-pole", -1, 6 + 3 * r)
  end
  e[#e + 1] = F:ent("medium-electric-pole", -5, 4); e[#e + 1] = F:ent("medium-electric-pole", 4, 4)
  return e, tiles
end

-- What the finished platform needs beyond its hub, as items.
function S.bill(ents) local b = {}; for _, e in ipairs(ents) do b[e.n] = (b[e.n] or 0) + 1 end return b end

-- Put the blueprint down round the hub; the platform builds it from what the rockets bring.
function S.lay(p, ents, tiles)
  local s, n = p.surface, 0
  for _, t in pairs(tiles) do
    if s.get_tile(t[1], t[2]).name ~= "space-platform-foundation" then
      if s.create_entity{name = "tile-ghost", inner_name = "space-platform-foundation", position = {t[1] + 0.5, t[2] + 0.5}, force = p.force} then n = n + 1 end
    end
  end
  for _, e in ipairs(ents) do s.create_entity{name = "entity-ghost", inner_name = e.n, position = {e.x, e.y}, direction = e.d, force = p.force} end
  return n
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
        if e.filter then x.use_filters = true; x.set_filter(1, e.filter) end
        if e.gate then
          x.get_wire_connector(red, true).connect_to(hub.get_wire_connector(red, true))
          local c = x.get_or_create_control_behavior()
          c.circuit_enable_disable = true
          c.circuit_condition = {first_signal = {type = "item", name = e.gate}, comparator = "<", constant = e.keep}
        end
      end
    end
  end
  return open
end

---------------------------------------------------------------- on the ground
-- Silo, concrete, landing pad and the cargo for the platform, queued behind the second bus. `do_` holds the director's own steps.
function S.open(st, do_)
  local d = st.D
  for _, p in ipairs(d.rows) do if p.spec.chest then
    for slot, l in pairs(p.row.inp) do do_.require(st, l, p.row.need[slot] * p.row.take) end
    do_.row_base(st, p)
    while p.drawn < p.cells do do_.row_unit(st, p) end
    for _, e in ipairs(B.fluid_cells(p.F, p.spec, 0, p.cells - 1, st.cfg.machine)) do if e.part then E.cover(st, e.x, e.y, 23) end end
  end end
  local s, lab = d.silo, st.designs[1].lab
  for _, l in pairs(s.row.inp) do do_.require(st, l, l.zones.silo) end
  for _, c in ipairs(s.cuts) do do_.lane_to(st, c[1], c[2]) end
  E.emit(st, s.key .. "-belt", s.runs, {nowire = true}); E.emit(st, s.key .. "-belt", s.belts, {nowire = true, size = 40})
  E.cover(st, s.ents[1].x, s.ents[1].y, 20)
  E.emit(st, s.key, s.ents)
  E.emit(st, "pad-belt", d.pad.run, {nowire = true, size = 40})
  E.emit(st, "pad-belt", B.lab_feed(lab.F, lab.cells, d.pad.k), {nowire = true})
  E.emit(st, "pad", B.pad(d.pad.F))
  -- cargo is made before the first launch, so that no rocket waits for the mall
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

-- The platform's life: ordered when its cargo lies ready, laid out when its hub stands, tended until every piece works.
function S.tick(st)
  local o = st.orbit
  if not o or game.tick % 60 >= st.cfg.plan_every then return end
  local f = E.force()
  if o.step == "cargo" then
    if not (st.silo and st.silo.valid) then return end
    -- crushers and collectors can only be made once a platform exists: those pieces follow with later rockets
    for _, id in ipairs(st.queue) do
      local u = st.units[id]
      if u.kind == "cargo" then
        local later = false
        for n in pairs(u.bom) do later = later or K.locked(n) end
        if not later then return end
      end
    end
    for _, id in ipairs(st.active) do if st.units[id].kind == "cargo" then return end end
    f.unlock_space_platforms()
    o.p = f.create_space_platform{name = "Forge", planet = storage.world or "nauvis", starter_pack = "space-platform-starter-pack"}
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
    for n, q in pairs(want) do
      local have = st.stock_seen and st.stock_seen[n] or 0
      st.reserved[n] = math.min(q, have)
      if have >= q then o.t = game.tick end
      if game.tick - o.t > 7200 and q > have then st.orbit_lack = st.orbit_lack or {}; st.orbit_lack[n] = q - have end
    end
    if open == 0 and not next(want) then
      o.step = "run"
      S.request(o.p, {}, o)
      E.log{event = "orbit", step = "built"}
    end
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
  local o = st.orbit
  return o and o.p and o.p.valid and o.p.surface and E.force().get_item_production_statistics(o.p.surface).get_input_count(S.PACK) or 0
end
return S
