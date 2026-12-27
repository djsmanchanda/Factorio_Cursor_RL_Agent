-- Path: forge/belt/biolabs.lua | Purpose: Prepare a spawner capture and feed one biolab from a working Nauvis row.
local E, T = require("engine"), require("terrain")
local Exports = require("exports")
local B = {}
local AG, FLUX, ROCKET = "agricultural-science-pack", "bioflux", "capture-robot-rocket"
local EGG, LAB, FUEL = "biter-egg", "biolab", "uranium-fuel-cell"
local LOAD = 80  -- three rockets and twenty bioflux left to feed the spawner
local function live(x) return x and x.valid end
local function known(name)
  local t = E.force().technologies[name]
  return t and t.researched
end

-- The ordinary cheapest-tech fallback can otherwise pay for captivity before
-- the experiment has an import. Optional research uses the director's extra
-- slot, so a newly available goal can interrupt it without losing progress.
function B.allowed(st, name)
  if not st.cfg.biolabs or name ~= "captivity" and name ~= LAB then return true end
  return st.biolabs and st.biolabs.goal == name
end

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
  if st.bio_pad ~= st.pad then
    local sec = st.pad.get_requester_point().sections[1]
    sec.set_slot(7, {value = {type = "item", name = FLUX, quality = "normal"}, min = LOAD, import_from = storage.world or "nauvis"})
    st.bio_pad = st.pad
  end
  for _, t in ipairs(st.trips or {}) do if t.world == "gleba" and t.first then
    local c = t.col
    local r = c.role
    b.gleba = c.stock_seen[FLUX] or 0
    if b.gleba >= LOAD then st.bio_staged = true end
    if st.bio_staged then
      b.tap = b.gleba >= LOAD and "waiting for spare return" or "shipped or spoiled"
      return close(st)
    end
    if not live(st.bio_arm) then st.bio_arm = tap(c) end
    local a = st.bio_arm
    if not a then b.tap = "no provider"; return end
    local supply = live(r.flux) and a.pickup_target == r.flux and live(a.drop_target)
      and not c.cold_t and not c.egg_t and (not c.fiber or c.fiber.done)
      and live(r.rich) and r.rich.get_item_count(FLUX) >= 5
      and live(r.science) and r.science.get_item_count(FLUX) >= 2
      and r.flux.get_output_inventory().get_item_count(FLUX) >= 8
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
    or (not st.cfg.biolabs_early and not st.ship.polar) or st.ship.pick or science >= 200 or not live(st.bio_pad) or st.bio_pad ~= st.pad
    or not st.bio_staged or st.bio_received or game.tick < (t.export_retry or 0) then return end
  local silo = t.col.silo
  if not live(silo) or silo.rocket_silo_status ~= defines.rocket_silo_status.rocket_ready then return end
  local n = LOAD - holds(st, FLUX)
  if n > 0 and (t.col.stock_seen[FLUX] or 0) >= n then return {name = FLUX, target = LOAD, amount = n} end
end

-- In a joint row the C and D packs share q=7. A long arm at q=6
-- reaches from the lab at q=4 across that belt to q=8. The existing
-- medium pole on the right at q=5 reaches the edge of the new lab.
local function site(st)
  local surface = E.surface()
  if not T.ready() then T.survey(surface) end
  for _, row in ipairs(st.designs[1].labs or {}) do
    if row.row.joint and row.row.joint.D then
      local F = row.F
      for i = math.min(row.drawn or 0, row.cells - 1) - 1, 0, -1 do
        local p = 4 * i + 4
        local lab = F:ent(LAB, p - 2, 8, 0, 5, 5)
        local arm = F:ent("long-handed-inserter", p, 6, 0)
        -- q=8 is inside the row's own reservation. The other four
        -- rows of tiles must also be free of any future blueprint.
        if E.rect_free(st, F:rect(p - 2, 9, 5, 4)) and E.buildable(F:rect(p - 2, 8, 5, 5))
          and surface.find_entity("lab", {F:at(p - 0.5, 4.5)})
          and surface.find_entity("medium-electric-pole", {F:at(p + 1.5, 5.5)})
          and surface.can_place_entity{name = LAB, position = {lab.x, lab.y}, force = E.force()}
          and surface.can_place_entity{name = arm.n, position = {arm.x, arm.y}, direction = arm.d, force = E.force()} then
          return {lab, arm}
        end
      end
    end
  end
end

local function progress(st, b, needs, left, pressed)
  local target = math.max(1, st.cfg.biolabs_count or (st.cfg.biolabs_early and 4 or 1))
  if not st.bio_build then st.bio_builds = {} end
  st.bio_builds = st.bio_builds or {st.bio_build}
  local built = #st.bio_builds
  if built > 0 then
    local last = st.bio_builds[built]
    local m, a = last[1].e, last[2].e
    if not live(m) or not live(a) then return "construction" end
    if a.drop_target ~= m or not live(a.pickup_target) or a.pickup_target.name ~= "lab" then return "check inserter" end
    if built >= target then
      if m.status == defines.entity_status.working then b.worked = b.worked or game.tick - st.t0; return "working" end
      return m.energy > 0 and "installed" or "unpowered"
    end
  end
  if not st.cfg.biolabs_early and not known("planet-discovery-aquilo") then return "Aquilo discovery" end
  if not (st.outer_in and st.outer_in[AG]) then return "agricultural packs in home labs" end
  local function count(n) return left[n] or 0 end
  b.bioflux, b.rockets, b.eggs, b.uranium, b.cells = count(FLUX), count(ROCKET), count(EGG), count("uranium-235"), count(FUEL)
  if b.bioflux >= 20 then st.bio_received = true end
  local captured = known("biter-egg-handling")
  if not st.bio_received and b.rockets < (captured and 2 or 1) and count(LAB) == 0 then stage(st, b) else close(st) end
  if pressed or st.blackout then return "freight or power" end
  if captured and known(LAB) and count(LAB) > 0 then
    local parts = site(st)
    if not parts then return "no free joint lab row" end
    E.MW[LAB] = 0.3
    E.emit(st, LAB, parts, {nowire = true})
    st.bio_build = parts
    st.bio_builds[#st.bio_builds + 1] = parts
    return "construction"
  end
  if (st.wip[LAB] or 0) > 0 then return "making biolab" end
  if (st.made[LAB] or 0) > 0 then return "collect biolab" end
  if not known("captivity") then
    if b.bioflux < 20 then return "import bioflux" end
    b.goal = "captivity"
    return "research captivity"
  end
  -- Request a target, not a deficit. MRP deducts stock and jobs already
  -- underway and gives all earlier work first claim on ingredients.
  local function order(name, amount)
    if (st.wip[name] or 0) == 0 and E.force().recipes[name].enabled then
      needs[#needs + 1] = {{name, amount}, quiet = true}
    end
  end
  if not captured then
    if b.rockets == 0 and (st.made[ROCKET] or 0) == 0 then
      if b.bioflux < 20 then return "import bioflux" end
      order(ROCKET, 1)
      return "make capture rocket"
    end
    if count("rocket-launcher") == 0 then order("rocket-launcher", 1) end
    return "capture-spawner required"
  end
  if not known("uranium-processing") then return "uranium processing" end
  if b.cells < 100 then return "reserve nuclear fuel" end
  if b.uranium < 3 then return "uranium-235" end
  if b.rockets < 2 then
    if b.bioflux < 20 * (2 - b.rockets) then return "import bioflux" end
    order(ROCKET, 2)
    return "make two lab rockets"
  end
  if not known(LAB) then b.goal = LAB; return "research biolab" end
  if count("refined-concrete") < 25 then return "refined concrete" end
  if count("lab") == 0 then order("lab", 1); return "make lab" end
  if b.eggs < 10 then return "ten biter eggs" end
  if not site(st) then return "no free joint lab row" end
  order(LAB, 1)
  return "make biolab"
end

function B.plan(st, needs, left, pressed)
  if not st.cfg.biolabs then return end
  local b = st.biolabs or {}
  st.biolabs, b.goal, b.tap = b, nil, nil
  b.step = progress(st, b, needs, left, pressed)
end
return B
