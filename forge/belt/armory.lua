-- Path: forge/belt/armory.lua | Purpose: Supply a finite run of quantum processors and railguns on Aquilo.
local E = require("engine")
local M = {EMP = "electromagnetic-plant", CHIP = "quantum-processor", GUN = "railgun-turret", COUNT = 4}
local CRYO, PLATE, COLD = "cryogenic-plant", "lithium-plate", "fluoroketone-cold"
local ceil, min, max = math.ceil, math.min, math.max
local function live(x) return x and x.valid end
local function count(x, n) return live(x) and x.get_item_count(n) or 0 end

-- Reserve and pave both footprints with the works. Neither machine belongs
-- in the landing manifest or the engineer's unfinished work before it exists.
function M.reserve(col)
  local keep = {}
  for _, id in ipairs(col.queue) do
    local u = col.units[id]
    if u.kind == "armory" then col.armory.waiting[u.ents[1].n] = id
    else keep[#keep + 1] = id end
  end
  col.queue = keep
end

-- One rocket per tonne. Count the parts for the next railgun launch
-- separately from the rocket already standing, and only goods the silo can reach.
local function launch(col, net)
  local silo, gap = col.silo, {}
  if not (net and live(silo) and silo.use_transitional_requests) then return false, gap end
  local ready = silo.rocket_silo_status == defines.rocket_silo_status.rocket_ready
  local unpaid = max(0, M.COUNT * 50 - silo.rocket_parts - (ready and 50 or 0))
  local inside = silo.get_inventory(defines.inventory.crafter_input)
  for _, g in ipairs(prototypes.recipe["rocket-part"].ingredients) do
    -- (the network counts the chest at the silo already. Counted twice, three rockets passed for four: the ship for the Edge took three guns and hung over Aquilo for the last one)
    local q = unpaid * g.amount - inside.get_item_count(g.name) - max(net.get_item_count(g.name), count(col.role.launchFeed, g.name))
    if q > 0 then gap[g.name] = q end
  end
  return ready and not next(gap), gap
end

-- The requester and machine contain stock not available to the rest of
-- the network. Reserve only the remaining batches, including the last one.
local function feed(col, recipe, box, crafts, imports, batch)
  local m, req = col.role[recipe], col.role[box]
  local on = live(m) and m.get_recipe() and live(req)
  local left = max(0, crafts - (on and m.crafting_progress > 0 and 1 or 0))
  local point = on and req.get_requester_point()
  if point then point.trash_not_requested = true end
  local section = point and (point.sections[1] or point.add_section())
  local slot = 0
  for _, g in ipairs(prototypes.recipe[recipe].ingredients) do
    if g.type == "item" then
      local n = g.name
      local need = left * g.amount - count(m, n)
      if imports and n ~= PLATE and n ~= M.CHIP then
        imports[n] = (imports[n] or 0) + max(0, need - count(req, n))
      end
      slot = slot + 1
      if section then
        if need > 0 then
          section.set_slot(slot, {value = {type = "item", name = n, quality = "normal"}, min = min(need, batch * g.amount)})
        elseif slot <= section.filters_count then section.clear_slot(slot) end
      end
    end
  end
end

local function diagnostic(m)
  if not live(m) then return end
  local state = {cold = m.get_fluid_count(COLD), status = m.status, inputs = {}}
  for _, i in pairs(m.get_inventory(defines.inventory.crafter_input).get_contents()) do state.inputs[i.name] = i.count end
  return state
end

-- Steam needs a continuous ice supply. Stop lower-priority requests before
-- the last ice in the boiler hopper is used. A blackout also stops the bots
-- and separator that would otherwise deliver the next batch.
local function reserve_ice(a, r, net)
  if not (live(r.hopper) and live(r.scienceIce) and live(r.floorIce)) then return end
  local fuel = count(r.hopper, "ice")
  for _, k in ipairs{"hopper1", "hopper2"} do
    if live(r[k]) then fuel = min(fuel, count(r[k], "ice")) end
  end
  local available = net.get_item_count("ice")
  local hold = fuel < 16 or available < 25 or (a.conserve == true and (fuel < 32 or available < 100))
  if hold == (a.conserve == true) then return end
  local jobs = {{r.scienceIce, 12}, {r.floorIce, 50}}
  for _, k in ipairs{"scienceIce2", "scienceIce3"} do if live(r[k]) then jobs[#jobs + 1] = {r[k], 12} end end
  for _, job in ipairs(jobs) do
    local sec = job[1].get_requester_point().sections[1]
    if hold then
      if sec and sec.filters_count > 0 then sec.clear_slot(1) end
    else
      E.ask(job[1], {ice = job[2]})
    end
  end
  a.conserve = hold
  E.log{event = "polar_ice", hold = hold, hopper = fuel, stock = available}
end

function M.tend(col)
  local a, r = col.armory, col.role
  local shop, chip, gun = r[CRYO], r[M.CHIP], r[M.GUN]
  local net = live(col.silo) and col.silo.surface.find_logistic_network_by_position(col.silo.position, "player")
  local base = live(r["cryogenic-science-pack"]) and live(shop) and shop.products_finished >= 3 and net
  local research = E.force().recipes
  -- The original three machines always get first call on the landing kit.
  -- Once base science stands, also craft any deferred science2/lithium2 expansion cryos alongside the armory's gun plant.
  local extra = base and research[M.CHIP].enabled
  local scale_n = base and (col.scale_cryo or 0) or 0
  local cryo_goal = 3 + (extra and 1 or 0) + scale_n
  local imports = {}
  if live(shop) then feed(col, CRYO, "workshop", cryo_goal - shop.products_finished, (extra or scale_n > 0) and imports, 1) end
  if not base then
    a.ready, a.home, a.imports, a.launch = false, nil, nil, nil
    return
  end
  reserve_ice(a, r, net)
  for name, id in pairs(a.waiting) do
    -- (the plant that will make the guns has nothing to do before the processors are known: it took the fifth of five, and the second one for science, which doubles the packs, was never built)
    local early = name == CRYO and (not extra or col.scale_waiting and #col.scale_waiting > 0)
    if not early and net.get_item_count(name) > 0 then
      col.queue[#col.queue + 1] = id
      a.waiting[name] = nil
    end
  end
  if a.waiting[M.EMP] then imports[M.EMP] = 1 end

  -- Production statistics include the EM plant's 50% bonus, even after
  -- processors have been carried away or consumed by the gun plant.
  local stats = E.force().get_item_production_statistics(col.silo.surface)
  local made = stats.get_input_count(M.CHIP)
  local packs = stats.get_input_count("cryogenic-science-pack") or 0
  local guns = stats.get_input_count(M.GUN)
  local target = 0
  for _, g in ipairs(prototypes.recipe[M.GUN].ingredients) do
    if g.name == M.CHIP then target = g.amount * M.COUNT end
  end
  feed(col, M.CHIP, "chipFeed", ceil((target - made) / 1.5), imports, 8)
  feed(col, M.GUN, "gunFeed", M.COUNT - guns, imports, 1)
  -- While quantum processors are actively crafting, prioritize lithium-plate to chipFeed whenever network stock is low so 40+ Cryo SPM doesn't starve quantum processors.
  local chip_priority = live(chip) and made < target and net.get_item_count(PLATE) < 20
  if live(r.sciencePlate1) then r.sciencePlate1.set_filter(1, chip_priority and "wood" or PLATE) end
  for _, k in ipairs{"sciencePlate2", "sciencePlate3"} do if live(r[k]) then
    local sec = r[k].get_requester_point().sections[1]
    if chip_priority then
      if sec and sec.filters_count > 0 then sec.clear_slot(1) end
    elseif not (sec and sec.filters_count > 0 and sec.get_slot(1).min == 8) then
      E.ask(r[k], {[PLATE] = 8})
    end
  end end
  -- Commit home supplies once the imported plant has been installed, and forward off-world armory imports
  -- once the liner has delivered them to Nauvis stock so the polar ship hauls them to Aquilo automatically.
  a.home = {}
  local nauvis = storage and storage.F
  local function nauvis_has(n)
    if not nauvis then return false end
    local q = (nauvis.stock_seen or {})[n] or 0
    if nauvis.pad and nauvis.pad.valid then
      q = max(q, nauvis.pad.get_inventory(defines.inventory.cargo_landing_pad_main).get_item_count(n))
    end
    -- (and what the ship over Aquilo has aboard: a hundred and twenty plates of tungsten hung there for fifty thousand ticks, nobody asked for them as home had none left, and they flew back)
    local ship = nauvis.ship and nauvis.ship.p
    return q > 0 or live(ship) and live(ship.hub) and count(ship.hub, n) > 0 or false
  end
  for n, q in pairs(imports) do
    local gap = q - net.get_item_count(n)
    imports[n] = gap > 0 and gap or nil
  end
  if extra or scale_n > 0 or packs >= 300 then
    for n, q in pairs(imports) do
      if n == "refined-concrete" or n == "processing-unit" then
        if live(chip) or scale_n > 0 then a.home[n] = min(40, q) end
      -- (what only guns are made of stays at home until the labs know how: tungsten and fiber flew three times while holmium for the packs was left behind)
      -- (or until a few hundred packs are made: the study of processors is one flight away then. And a tenth more than it takes: three pieces of carbide and eighteen of fiber were short after one
      -- flight, and the next came three hundred thousand ticks later)
      elseif nauvis_has(n) and (extra or n == "superconductor" or packs >= 300) then
        a.home[n] = n == M.EMP and 1 or min(400, ceil(1.1 * q) + 10)
      end
    end
  end
  local rockets, parts = launch(col, net)
  local available = net.get_item_count(M.GUN)
  if (available >= M.COUNT or made >= target) and not rockets then
    for n, q in pairs(parts) do a.home[n] = max(a.home[n] or 0, min(100, q)) end
  end
  local step
  if not research[M.CHIP].enabled then step = "quantum research"
  elseif not live(chip) then step = "electromagnetic plant"
  elseif made < target then step = "processors"
  elseif not research[M.GUN].enabled then step = "railgun research"
  elseif not live(gun) then step = "fourth cryogenic plant"
  elseif available < M.COUNT then step = "turrets"
  elseif not rockets then step = "launch supplies"
  else step = "ready" end
  a.imports, a.launch, a.ready = imports, parts, step == "ready"
  if a.step ~= step or game.tick >= (a.report or 0) then
    E.log{event = "armory", step = step, processors = made, guns = guns, available = available,
      imports = imports, home = a.home, launch = parts, chip = diagnostic(chip), gun = diagnostic(gun)}
    a.report, a.step = game.tick + 18000, step
  end
end

return M
