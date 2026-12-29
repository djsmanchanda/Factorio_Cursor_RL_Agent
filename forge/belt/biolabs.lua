-- Path: forge/belt/biolabs.lua | Purpose: Capture a spawner, build a beaconed row of biolabs beside a lab row, and send agricultural science only there.
local E, T = require("engine"), require("terrain")
local Exports, Capture, Blocks = require("exports"), require("capture"), require("blocks")
local B = {}
local AG, FLUX, ROCKET = "agricultural-science-pack", "bioflux", "capture-robot-rocket"
local EGG, LAB, FUEL = "biter-egg", "biolab", "uranium-fuel-cell"
local PROD, SPEED, BEACON = "productivity-module-2", "speed-module-2", "beacon"
local FEED = 100                 -- one stack in the nest is a hundred minutes: long enough for the lab's own study
local MIN_LABS = 4               -- four with two beacons each out-research the 26 ordinary labs' real 24 units a minute twice over
local OWN = {AG, "electromagnetic-science-pack", "cryogenic-science-pack", "metallurgic-science-pack"}
local floor, min, max, ceil = math.floor, math.min, math.max, math.ceil
local function target(st) return max(1, st.cfg.biolabs_count or 6) end
-- What the nest still wants: a stack before the first shot, sixty pieces more whenever it has less than an hour's food. (Fed once with forty it went wild again after 165,000 ticks, five minutes of
-- lab time before the first biolab was known, and nobody had ordered any for it.)
local function food(st) local left = Capture.fuel(st); return not left and FEED or left < 60 and 60 or 0 end
-- Bioflux for the shot, two rockets a lab and the nest's food, less what is made of it already.
local function owed(st, b)
  local rockets = (b.captured and 0 or 1) + 2 * max(0, target(st) - (b.made or 0)) - (b.rockets or 0)
  return 20 * max(0, rockets) + food(st)
end
B.owed = owed
local function live(x) return x and x.valid end
local function known(name)
  local t = E.force().technologies[name]
  return t and t.researched
end

-- Labs are still to be built and known how: uranium-235 is theirs first, three pieces each. (The machine for fuel cells took every piece as it came, up to a hundred cells once rocket turrets were known, and eleven
-- trips for eggs in two hundred thousand ticks made two labs.) Two reactors burn a cell in six thousand ticks: twelve last them 72,000.
function B.short(st)
  local b, r = st.biolabs, st.bio_row
  if not (st.cfg.biolabs and b and r and b.captured and known(LAB)) then return false end
  for _, q in ipairs(r.labs) do if not q.done then return true end end
  return false
end
-- The ordinary cheapest-tech fallback can otherwise pay for captivity before
-- the experiment has an import. Optional research uses the director's extra
-- slot, so a newly available goal can interrupt it without losing progress.
function B.allowed(st, name)
  if not st.cfg.biolabs or name ~= "captivity" and name ~= LAB then return true end
  return st.biolabs and st.biolabs.goal == name
end

-- The biolab is known and the row does not work yet: Gleba's packs are of no use to anybody (`B.hold`), and two rockets for every lab are all that is waited for. (Bioflux came as science left some:
-- the fourth lab stood 206,000 ticks after the study.)
local function urgent(st) return st.cfg.biolabs_early and known(LAB) and not st.bio_on and not known("planet-discovery-aquilo") or false end
B.urgent = urgent
-- Gleba already drains spoiled items from the bioflux chamber into a provider.
-- Leave that filter in place. Allow a second one only with both consumers
-- supplied and a full craft in reserve. Never move inventory in script.
local function tap(col)
  if not live(col.role.flux) then return end
  for _, u in ipairs(col.units) do if u.kind == "river" then
    for _, e in ipairs(u.ents) do
      local a = e.e
      if e.filter == "spoilage" and live(a) and a.type == "inserter" and a.pickup_target == col.role.flux
        and live(a.drop_target) and a.drop_target.name == "passive-provider-chest" and not a.get_filter(2) then return a end
    end
  end end
end
local function close(st)
  if live(st.bio_arm) then st.bio_arm.set_filter(2, nil) end
  st.bio_arm = nil
end
local function stage(st, b)
  if not Exports.on(st.cfg) or not live(st.pad) or st.export_pad ~= st.pad then
    b.tap = "industrial exports unavailable"
    return close(st)
  end
  if st.bio_pad ~= st.pad or st.bio_ask ~= b.want then
    local sec = st.pad.get_requester_point().sections[1]
    sec.set_slot(7, {value = {type = "item", name = FLUX, quality = "normal"}, min = b.want, import_from = storage.world or "nauvis"})
    st.bio_pad, st.bio_ask = st.pad, b.want
  end
  for _, t in ipairs(st.trips or {}) do if t.world == "gleba" and t.first then
    local c = t.col
    local r = c.role
    b.gleba = c.stock_seen[FLUX] or 0
    b.lies = b.gleba >= min(FEED, b.want) and (b.lies or game.tick) or nil
    if b.gleba >= b.want then b.tap = "waiting for a ship"; return close(st) end
    if not live(st.bio_arm) then st.bio_arm = tap(c) end
    local a = st.bio_arm
    if not a then b.tap = "no provider"; return end
    local supply = live(r.flux) and a.pickup_target == r.flux and live(a.drop_target)
      and not c.cold_t and not c.egg_t
      and live(r.rich) and r.rich.get_item_count(FLUX) >= 5
      and live(r.science) and r.science.get_item_count(FLUX) >= 2
      and r.flux.get_output_inventory().get_item_count(FLUX) >= (st.cfg.biolabs_early and 3 or 8)   -- (at eight it let go of forty-four in sixty thousand ticks; the row takes three hundred and sixty)
    supply = supply or urgent(st) and live(r.flux) and a.pickup_target == r.flux and live(a.drop_target) and not c.cold_t and not c.egg_t
    a.set_filter(2, supply and FLUX or nil)
    b.tap = supply and "collecting" or "reserved for colony"
    return
  end end
  b.tap = "first Gleba shipment"
  close(st)
end

-- Only at an existing stop with no passenger, mandatory export or science
-- shipment due. This is never a reason to send a ship or delay the refit.
function B.pick(st, t, holds, science)
  if not st.cfg.biolabs or not Exports.on(st.cfg) or t.world ~= "gleba" or not t.first
    or (not st.cfg.biolabs_early and not st.ship.polar) or st.ship.pick or not live(st.bio_pad) or st.bio_pad ~= st.pad
    or game.tick < (t.export_retry or 0) then return end
  local silo = t.col.silo
  if not live(silo) or silo.rocket_silo_status ~= defines.rocket_silo_status.rocket_ready then return end
  local b = st.biolabs
  if not b or (b.want or 0) <= 0 then return end
  -- (packs come first, but not every time: there are always two hundred of them, and a full order of bioflux lay there for 210,000 ticks)
  if science >= 200 and not B.overdue(st) and not urgent(st) then return end
  local n = min(b.want - holds(st, FLUX), t.col.stock_seen[FLUX] or 0)
  if n >= min(urgent(st) and 40 or FEED, b.want) then return {name = FLUX, target = holds(st, FLUX) + n, amount = n} end
end

function B.overdue(st) local b = st.biolabs; return b and b.lies and game.tick - b.lies > (st.cfg.biolabs_early and 6000 or 18000) or false end

-- The liner calls at Gleba anyway and never flies for this alone.
function B.liner_pick(st, t, holds)
  local b = st.biolabs
  if not (st.cfg and st.cfg.biolabs) or not b or (b.want or 0) <= 0 or not t or t.world ~= "gleba" or not t.first or st.bio_pad ~= st.pad then return end
  local n = min(b.want - holds(FLUX), t.col.stock_seen and t.col.stock_seen[FLUX] or 0)
  if n >= min(20, b.want) then return {name = FLUX, target = holds(FLUX) + n, amount = n} end
end

-- One row of biolabs along the free side of a joint lab row (local tiles, F of that row).
--   lab  i = 11, 9, 7, 5, 3, 1 -> centre column p = 4i + 4, 5x5 from (p-2, 8); long arm (p, 6) lifts packs out of the ordinary lab across the belt at q = 7
--   gap  between two labs, three tiles wide, a = p + 3 of the lower one: beacon 3x3 from (a, 8), which reaches both; chest (a+1, 11) with an arm to either side
--        and a pole (a+1, 12). Beacons at both ends too, so every lab stands in the reach of two.
-- The row's own medium poles (4i+5, 5) reach q = 8, hence the labs, the long arms and the beacons.
-- `deep`: a second lab behind each of these, 5x5 from (p-2, 14). An arm at q = 13 hands it what the first one holds, on the side of the pole (a+1, 12), which is as far as its power goes. A beacon at
-- (a, 14) beside that pole reaches four labs. (Five alone do sixteen hundred units in a hundred thousand ticks with modules and beacons, and nine hundred before: Gleba sent more than they could eat.)
-- `deep` is how many labs stand one behind the other (true: two). The third in the line gets its power from a pole (a+1, 18). (Ten of them did 45 units in a thousand ticks at best. A thousand of Gleba's packs lay
-- on the pad for want of labs, and the ship came home from there without any on seven of twelve calls, as home had no room for more: half of all their worth was lost to age.)
-- What spoils in a lab stays in it, no arm that hands packs on takes it out, and a lab full of it stands still: in the gaps that hold a beacon only, an arm for either neighbour and a chest between them.
B.DEEP, B.FLAT, B.ROWS = 10, 4, 3
function B.depth(rows) return B.FLAT + 6 * (rows - 1) end
local SPOILT = "spoilage"
function B.layout(F, drawn, cells, n, from, deep)
  local labs, gaps, drains = {}, {}, {}
  local rows = deep == true and 2 or deep or 1
  local top = from or (min(drawn or 0, cells - 1) - 1)
  for i = top, 1, -2 do
    if #labs >= n then break end
    local p = 4 * i + 4
    labs[#labs + 1] = {p = p, i = i, F:ent(LAB, p - 2, 8, 0, 5, 5), F:ent("long-handed-inserter", p, 6, 0)}
  end
  if #labs == 0 then return labs, gaps, drains end
  local wide = #labs
  for k = 0, #labs do
    local a = labs[1].p + 3 - 8 * k
    local g = {after = k, F:ent(BEACON, a, 8, nil, 3, 3)}
    if k % 2 == 1 then
      g.box = F:ent("requester-chest", a + 1, 11, nil, 1, 1, {biochest = true})
      g[#g + 1] = g.box
      g[#g + 1] = F:ent("medium-electric-pole", a + 1, 12)
      g[#g + 1] = F:ent("inserter", a + 2, 11, 12)                       -- to the lab above it
      if k < #labs then g[#g + 1] = F:ent("inserter", a, 11, 4) end      -- and to the one below
    end
    gaps[#gaps + 1] = g
  end
  for r = 2, rows do
    local y = 6 * (r - 2)
    for j = 1, wide do
      local p = labs[j].p
      labs[#labs + 1] = {p = p, i = labs[j].i, second = true, F:ent(LAB, p - 2, 14 + y, 0, 5, 5), F:ent("fast-inserter", j % 2 == 0 and p + 1 or p - 1, 13 + y, 0)}
    end
    -- (In every gap: the ones between, powered by the pole of the arms that take out what has spoiled, were left bare.)
    for k = 0, wide do
      local a = labs[1].p + 3 - 8 * k
      gaps[#gaps + 1] = {after = k, second = true, F:ent(BEACON, a, 14 + y, nil, 3, 3), k % 2 == 1 and r < rows and F:ent("medium-electric-pole", a + 1, 18 + y) or nil}
    end
  end
  for r = 1, rows do for k = 0, wide, 2 do
    local a, y = labs[1].p + 3 - 8 * k, 11 + 6 * (r - 1)
    local d = {F:ent("passive-provider-chest", a + 1, y), F:ent("medium-electric-pole", a + 1, y + 1)}
    if k < wide then d[#d + 1] = F:ent("inserter", a, y, 12, 1, 1, {filter = SPOILT}) end
    if k > 0 then d[#d + 1] = F:ent("inserter", a + 2, y, 4, 1, 1, {filter = SPOILT}) end
    drains[#drains + 1] = d
  end end
  return labs, gaps, drains
end
local function bio_rect_free(st, x, y, w, h)
  for ix = x, x + w - 1 do for iy = y, y + h - 1 do
    local v = st.occ and st.occ[ix * 4096 + iy]
    if v and v ~= "biolabs" then return false end
  end end
  return true
end
-- The pole beside lab `i` of the row, whatever it is made of. (A row that was begun before steel stands on wooden poles for good. They were taken for no poles at all, and a game that
-- asked for biolabs found no place for one, with sixteen free ones beside its second row.)
local WOOD, IRON = "small-electric-pole", "medium-electric-pole"
local function pole(s, F, i)
  local at = {F:at(4 * i + 5.5, 5.5)}
  return s.find_entity(IRON, at) or s.find_entity(WOOD, at)
end
-- Wooden ones reach five tiles by five: robots put better ones in their place before the first lab comes.
local function sturdy(st, r)
  local s, at, list = E.surface(), {}, {}
  for i = max(0, r.labs[#r.labs].i - 1), r.labs[1].i + 1 do
    local x, y = r.F:at(4 * i + 5.5, 5.5)
    if s.find_entity(WOOD, {x, y}) then at[x .. "," .. y] = true end
  end
  if next(at) then for _, u in ipairs(st.units or {}) do for _, e in pairs(u.ents) do
    if e.n == WOOD and at[e.x .. "," .. e.y] then list[#list + 1] = {n = WOOD, x = e.x, y = e.y, ent = e}; at[e.x .. "," .. e.y] = nil end
  end end end
  if #list > 0 then E.upgrade(st, "bio-pole", list, {[WOOD] = IRON}) end
  return #list
end
-- The best stretch over all lab rows: ground nobody has reserved, and a real lab and pole behind every arm.
local function site(st)
  local surface, best = E.surface(), nil
  if not T.ready() then T.survey(surface) end
  local want = target(st)
  for _, row in ipairs(st.designs[1].labs or {}) do if row.row.joint and row.row.joint.D then
    local F = row.F
    local top = min(row.drawn or 0, row.cells - 1) - 1
    for n = want, 1, -1 do
      if best and n <= best.n then break end
      for from = top, 1, -1 do
        local labs = B.layout(F, row.drawn, row.cells, n, from)
        if #labs < n then break end
        local lo, hi = labs[n].p - 5, labs[1].p + 5
        local ok = bio_rect_free(st, F:rect(lo, 9, hi - lo + 1, 4)) and E.buildable(F:rect(lo, 8, hi - lo + 1, 5))
        for k = 1, ok and n or 0 do
          local q = labs[k]
          local gplace = defines and defines.build_check_type and defines.build_check_type.ghost_place
          ok = ok and surface.find_entity("lab", {F:at(q.p - 0.5, 4.5)}) and pole(surface, F, q.i)
            and surface.can_place_entity{name = LAB, position = {q[1].x, q[1].y}, force = E.force(), build_check_type = gplace}
            and surface.can_place_entity{name = q[2].n, position = {q[2].x, q[2].y}, direction = q[2].d, force = E.force(), build_check_type = gplace}
        end
        if ok then
          local rows = 1
          for q = st.cfg.biolabs_deep ~= false and (st.cfg.biolabs_rows or B.ROWS) or 1, 2, -1 do
            if bio_rect_free(st, F:rect(lo, 9, hi - lo + 1, B.depth(q))) and E.buildable(F:rect(lo, 8, hi - lo + 1, B.depth(q) + 1)) then rows = q; break end
          end
          local l, g, d = B.layout(F, row.drawn, row.cells, n, from, rows > 1 and rows or false)
          best = {row = row, F = F, labs = l, gaps = g, drains = d, n = n, deep = rows > 1 and rows or false}
          break
        end
      end
    end
  end end
  return best
end
B.site = site

local function standing(st)
  local r, up, work = st.bio_row, {}, 0
  for _, q in ipairs(r and r.labs or {}) do
    local m = q.done and q[1].e
    if live(m) then up[#up + 1] = m; if m.status == defines.entity_status.working then work = work + 1 end end
  end
  return up, work
end
B.standing = standing

-- Two fills beside each other: four productivity modules in a lab, two speed modules in a beacon.
-- (The beacons first, before everything else at home, and the labs only then. Nine beacons stood empty for four hundred thousand ticks behind ninety-five and a hundred and eleven of the same modules that went to
-- Fulgora, while the labs had theirs, which slow them down: ten labs did the work of three, twelve units in a thousand ticks, and three thousand for the discovery of Aquilo took them 280,000.)
local function fed(q)
  local m = live(q[1].e) and q[1].e.get_module_inventory and q[1].e.get_module_inventory()
  return m and E.fitted(m, SPEED) >= 2 or false
end
local function equip(st)
  local r, n0, all = st.bio_row, st.units and #st.units or 0, true
  for _, q in ipairs(r.gaps) do all = all and fed(q) end
  r.fed = r.fed or all
  local function fill(name, item, list)
    if not E.force().recipes[item].enabled then return end
    for _, q in ipairs(list) do
      if q.done and live(q[1].e) and not q.mods then q.mods = true; E.modules(st, "bio-mods", {{n = name, x = q[1].x, y = q[1].y, e = q[1].e}}, item) end
    end
  end
  fill(BEACON, SPEED, r.gaps)
  if r.fed then fill(LAB, PROD, r.labs) end
  E.lead(st, n0)
end
-- Its beacons are not full yet: no ship takes these modules away (requests, colony.lua).
function B.saves(st)
  local b, r = st.biolabs, st.bio_row
  return b and b.captured and r and not r.fed and known("effect-transmission") and E.force().recipes[SPEED].enabled or false
end
-- Every technology still ahead takes agricultural packs. The one arm that puts those on the belt for the ordinary labs stops, and the robots bring them
-- from the landing pad to the biolabs instead. The ordinary labs stand without one pack and so spend none of the others; they go on handing them down
-- the row and across to the biolabs. One filter, undone the same way.
local function valve(st, open)
  local d = st.D2 and st.D2.pad
  if not d then return false end
  local x, y = d.F:at(8.5, 6.5)
  local a = E.surface().find_entity("fast-inserter", {x, y})
  if not a then return not d.third end      -- (without a third belt none ever went that way)
  a.use_filters = true
  a.inserter_filter_mode = "whitelist"
  a.set_filter(1, open and AG or nil)        -- (an arm that filters for nothing takes nothing)
  return true
end
local function steer(st, b)
  local up, work = standing(st)
  local n = #up
  b.labs, b.working = n, work
  local fed, full = 0, 0
  for _, g in ipairs(st.bio_row and st.bio_row.gaps or {}) do if g.box and live(g.box.e) then fed = fed + 1 end end
  for _, m in ipairs(up) do if m.get_module_inventory().get_item_count(PROD) >= 4 then full = full + 1 end end
  if not st.bio_on then
    -- (Without waiting for modules: half the packs and half as much again for them are there from the first day. Five labs stood at 2.70 million ticks, their twenty modules came at 2.87, and for all that
    -- time the ordinary labs ate what Gleba sent. And with nothing to study none of them works, which is no sign of anything.)
    if n >= min(MIN_LABS, #st.bio_row.labs) and 2 * fed >= min(n, st.bio_row.n or n) and (work >= 1 or not E.force().current_research) and not st.blackout and valve(st, false) then
      st.bio_on, st._labs = game.tick, nil
      E.log{event = "biolabs", step = "only", labs = n, modules = full}
    end
  elseif n < max(1, floor((st.bio_row.n or #st.bio_row.labs) / 2)) or st.blackout then
    st.bio_dark = st.bio_dark or game.tick
    if game.tick - st.bio_dark > 3600 and valve(st, true) then
      st.bio_on, st.bio_dark, st._labs = nil, nil, nil
      E.log{event = "biolabs", step = "shared", labs = n}
    end
  else st.bio_dark = nil end
end

-- Which study goes before the goals. Early, only while enough is left to earn the 2,000 units back; late, in the gap between the discovery of Aquilo and
-- its first pack, when nothing else on the way can start.
function B.first(st)
  local b = st.biolabs
  if not st.cfg.biolabs or not b or not b.goal then return end
  if known("planet-discovery-aquilo") then return end    -- (the ship's weapon studies come first there; `goal` is taken up behind them)
  return st.cfg.biolabs_early and b.goal or nil
end
-- Until the row works, no other study gets a pack from Gleba. An ordinary lab does with one what a biolab does with a third of it, and in the same time a sixth of the work: 52 of them paid some ten
-- thousand packs and nine hundred thousand ticks for the 6,500 units between the first load and the discovery of Aquilo. (The one game that had the row early let two studies of that way eat beside
-- its own: captivity known 150,000 ticks after the first load, the biolab 510,000 after that.) Not for ever: a nest that is not to be had must not hold up the game.
B.HOLD, B.RAISE = 500000, 150000
function B.hold(st, t)
  local b = st.biolabs
  if not st.cfg.biolabs or not st.cfg.biolabs_early or st.cfg.biolabs_first == false or not b or st.bio_on or known("planet-discovery-aquilo") then return false end
  if not (st.outer_in and st.outer_in[AG]) or b.step == "no free joint lab row" or b.step and b.step:find("^too late") then return false end
  b.hold_t = b.hold_t or game.tick
  if known(LAB) then b.known_t = b.known_t or game.tick end
  if game.tick - b.hold_t > B.HOLD or b.known_t and game.tick - b.known_t > B.RAISE then return false end
  for _, g in pairs(t.research_unit_ingredients or {}) do if g.name == AG then return true end end
  return false
end
local function gate(st)
  if known("planet-discovery-aquilo") then return true end
  if not st.cfg.biolabs_early then return false, "Aquilo discovery" end
  -- The nest needs the engineer. He comes home by himself once Gleba runs (`early_home`, expedition.lua).
  if not known("captivity") and known("advanced-asteroid-processing") then return false, "too late for early, waits for the discovery" end
  return true
end

local function build(st, b, count)
  local r = st.bio_row
  local n0 = st.units and #st.units or 0
  E.MW[LAB], E.MW[BEACON] = 1.8, 0.48
  for i, q in ipairs(r.labs) do
    if not q.done and q.asked and live(q[1].e) and live(q[2].e) then q.done = true end
    if not q.asked and count(LAB) > (b.asked or 0) then
      q.asked = true; b.asked = (b.asked or 0) + 1
      E.emit(st, LAB, {q[1], q[2]}, {nowire = true})
      E.log{event = "biolabs", step = "lab", n = i}
    end
  end
  b.asked = 0
  for _, q in ipairs(r.labs) do if q.asked and not q.done then b.asked = b.asked + 1 end end
  -- (beacons, chests and what takes out the rot stand before the first lab does: from the day the nest is ours nothing about them is left to find out)
  if b.captured and known("effect-transmission") then for _, g in ipairs(r.gaps) do
    if not g.asked then
      g.asked = true
      if g.box then E.cover(st, g.box.x, g.box.y, 23) end
      -- (the chest and its arms do not wait for the beacon)
      local list = {}; for i = 2, #g do list[#list + 1] = g[i] end
      if #list > 0 then E.emit(st, "bio-feed", list, {nowire = true}) end
      E.emit(st, "bio-beacon", {g[1]}, {nowire = true})
    end
    if not g.done and live(g[1].e) then g.done = true end
    if not g.asks and r.labs[1].done and (not g.box or live(g.box.e)) then
      g.asks = true
      if g.box then
        local ask = {}; for _, n in ipairs(OWN) do ask[n] = 12 end
        E.ask(g.box.e, ask)
        g.box.e.get_requester_point().trash_not_requested = true   -- (what spoils in it is carried off)
      end
    end
  end end
  if b.captured then for _, d in ipairs(r.drains or {}) do if not d.asked then
    d.asked = true
    local list = {}; for i, e in ipairs(d) do list[i] = e end
    E.cover(st, d[1].x, d[1].y, 23)
    E.emit(st, "bio-drain", list, {nowire = true})
  end end end
  E.lead(st, n0)
  equip(st)
end

local function progress(st, b, needs, left, pressed)
  local ok, why = gate(st)
  if not ok then return why end
  if not (st.outer_in and st.outer_in[AG]) then return "agricultural packs in home labs" end
  local function count(n) return left[n] or 0 end
  -- (put before the mall by `gear`, at every look and not one in ten: with fifty eggs at home, which rot, the first of these labs came 64,000 ticks later)
  b.bioflux, b.rockets, b.eggs, b.uranium, b.cells = count(FLUX), count(ROCKET), count(EGG), count("uranium-235"), count(FUEL)
  b.launchers = count("rocket-launcher")
  b.captured = known("biter-egg-handling")
  local asked = 0
  for _, q in ipairs(st.bio_row and st.bio_row.labs or {}) do if q.asked then asked = asked + 1 end end
  b.made = asked + max(0, count(LAB) - (b.asked or 0)) + (st.wip[LAB] or 0)
  local N = st.bio_row and #st.bio_row.labs or target(st)
  if st.bio_row then build(st, b, count); steer(st, b) end
  local function order(name, amount)
    if (st.wip[name] or 0) == 0 and E.force().recipes[name].enabled then b.asks[#b.asks + 1] = {name, amount} end
  end
  -- (the modules are made while the beacons go up)
  if B.saves(st) then
    local open = 0
    for _, g in ipairs(st.bio_row.gaps) do if not g.mods then open = open + 2 end end
    if count(SPEED) < open then order(SPEED, open - count(SPEED)) end
  end
  local rest = max(0, N - b.made)
  if rest == 0 then
    b.want = 0; close(st)
    if st.capture then st.capture.keep, st.capture.eggs = nil, nil end      -- (the last egg is out: the nest may go wild again)
    local n, work = #standing(st), b.working or 0
    if work > 0 then b.worked = b.worked or game.tick - st.t0 end
    return n < N and "construction" or st.bio_on and "working" or "installed"
  end
  b.want = max(0, owed(st, b) - b.bioflux - 20 * (st.wip[ROCKET] or 0))
  if b.want > 0 then stage(st, b) else close(st) end
  if pressed or st.blackout then return "freight or power" end
  -- (no ground for them: said before the first pack is spent)
  if not st.bio_row then
    if game.tick < (b.look or 0) then return "no free joint lab row" end
    local r = site(st)
    if not r then b.look = game.tick + 36000; return "no free joint lab row" end
    E.claim_rect(st, r.F:rect(r.labs[#r.labs].p - 5, 9, r.labs[1].p - r.labs[#r.labs].p + 11, B.depth(r.deep == true and 2 or r.deep or 1)))
    st.bio_row = r
    E.log{event = "biolabs", step = "site", labs = #r.labs, beacons = #r.gaps, poles = sturdy(st, r)}
    st.cfg.biolabs_count = #r.labs
  end
  if not known("captivity") then
    if not known("uranium-processing") then return "uranium processing" end
    -- (the launcher needs nothing new: ordered with the rocket it came sixty-five thousand ticks after it)
    if count("rocket-launcher") == 0 and (st.wip["rocket-launcher"] or 0) == 0 and E.force().recipes["rocket-launcher"] and E.force().recipes["rocket-launcher"].enabled then needs[#needs + 1] = {{"rocket-launcher", 1}, quiet = true} end
    b.goal = "captivity"
    if st.hand and not st.hand.away then Capture.start(st) end                 -- (looks for a nest meanwhile)
    return "research captivity"
  end
  if not b.captured then
    Capture.start(st)
    -- (what is there counts, on the shelf or in the bag, not what was once finished: the one rocket on the books was nowhere to be found, and for a million ticks nobody made another)
    local c = st.hand and st.hand.c
    local bag = 0
    if live(c) and c.get_inventory then
      Capture.unbelt(st.hand)
      local main = c.get_main_inventory()
      bag = main and main.get_item_count(ROCKET) or 0
    end
    if b.rockets + bag == 0 and (st.capture.step == "find" or st.capture.step == "kit") then
      if b.bioflux < 20 then return "import bioflux" end
      order(ROCKET, 1)
      return "make capture rocket"
    end
    if count("rocket-launcher") == 0 then order("rocket-launcher", 1) end
    return "capture: " .. st.capture.step
  end
  if st.capture then st.capture.keep = true end
  if not known("effect-transmission") then b.goal = "effect-transmission" end
  if not known(LAB) then b.goal = LAB end
  -- What does not age is laid in while that is studied: eggs come last, for as many labs as the rest is there for.
  if b.rockets < 2 * rest and b.bioflux >= 20 + food(st) then order(ROCKET, min(2 * rest, floor((b.bioflux - food(st)) / 20))) end   -- (never of the nest's own food)
  if count("lab") < rest then order("lab", rest) end
  if count(PROD) < 4 * min(rest, 5) then order(PROD, 4 * min(rest, 5)) end
  if not known(LAB) then return "research biolab" end
  -- (home keeps fifty cells and no more: the ore for the others counts, one piece of uranium-235 for ten. Waited for as cells they never came, with ninety-two pieces lying there)
  -- (Twenty are enough until rocket turrets are known: the ships that burn them are half a million ticks away. Four and then six pieces of 235 lay idle for 100,000 ticks beside eggs, rockets and fifty cells.)
  if b.cells + 10 * max(0, b.uranium - 3 * min(rest, 5)) < (known("rocket-turret") and 40 or 12) then return "reserve nuclear fuel" end
  -- (Forty and not a hundred for the ships: sixty-eight lay there from 2,580,000 ticks on and the tenth lab was never built.)
  local n = min(rest, floor(b.rockets / 2), floor(b.uranium / 3), floor(count("refined-concrete") / 25), count("lab"), 10)
  b.ready = n
  if n == 0 then
    return b.uranium < 3 and "uranium-235" or b.rockets < 2 and (b.bioflux < 20 and "import bioflux" or "make lab rockets") or count("refined-concrete") < 25 and "refined concrete" or "make lab"
  end
  local have = floor(b.eggs / 10)
  if have > 0 then
    st.capture.eggs = nil
    order(LAB, min(n, have))
    return "make biolab"
  end
  -- (a trip for one lab only when nothing more can come soon. The way there and back takes some three thousand ticks, and packs from Gleba rot meanwhile: three labs waited for the fourth.)
  if n < min(rest, MIN_LABS) and game.tick - (b.trip_t or game.tick) < 9000 then b.trip_t = b.trip_t or game.tick; return "parts for more labs" end
  b.trip_t = nil
  if Capture.tame(st) then st.capture.eggs = 10 * n; st.capture.food_spare = max(0, b.bioflux) end
  return "fetch eggs"
end

-- What the first nest is captured with goes before everything else the mall makes. (Asked for once in ten looks and behind all the rest, a launcher, five plates, five gears and five circuits, came 195,000 ticks
-- after the engineer had begun to wait for it, and the study of the labs waited 85,000 of them for the nest.)
function B.gear(st, needs, left)
  local j, b = st.capture, st.biolabs
  for i, q in ipairs(b and b.asks or {}) do if (st.wip and st.wip[q[1]] or 0) == 0 then table.insert(needs, i, {{q[1], q[2]}}) end end
  if not (st.crew_up and st.trips and known("uranium-processing")) or known("biter-egg-handling") or j and j.step ~= "find" and j.step ~= "kit" then return end
  local c, bag = st.hand.c, nil
  if live(c) and c.get_main_inventory then bag = c.get_main_inventory() end
  local function lacks(n) local r = E.force().recipes[n]; return r and r.enabled and (left[n] or 0) + (st.wip and st.wip[n] or 0) + (bag and bag.get_item_count(n) or 0) == 0 end
  if lacks("rocket-launcher") then table.insert(needs, 1, {{"rocket-launcher", 1}}) end
  if known("captivity") and (left[FLUX] or 0) >= 20 and lacks(ROCKET) then table.insert(needs, 1, {{ROCKET, 1}}) end
end
function B.plan(st, needs, left, pressed)
  if not st.cfg.biolabs then return end
  local b = st.biolabs or {}
  st.biolabs, b.goal, b.tap, b.asks = b, nil, nil, {}
  b.step = progress(st, b, needs, left, pressed)
  st.bio_saves, st.bio_short = B.saves(st) or nil, B.short(st) or nil
end
return B
