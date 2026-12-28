-- Path: forge/belt/exports.lua | Purpose: Collect off-world supplies before the Aquilo refit monopolises the hauler.
local M = {}
local fiber, turret = "carbon-fiber", "rocket-turret"
-- One pickup per stop. Armory requests can draw landing supplies down to Nauvis.
local goods = {
  gleba = {{fiber, 80}},
  fulgora = {{"superconductor", 60}, {"holmium-plate", 100}},
}
-- Full Aquilo armory + cryogenic pack exports collected by the liner in parallel with polar runs and landed at Nauvis.
M.ARMORY = {
  vulcanus = {{"tungsten-carbide", 320}, {"tungsten-plate", 150}},
  fulgora = {{"electromagnetic-plant", 1}, {"superconductor", 560}, {"holmium-plate", 1200}},
  gleba = {{fiber, 500}},
}
-- An itinerary with Aquilo collects them unless told otherwise: without the fiber no ship leaves for
-- it, and nothing at home can make that. What a game says itself counts, either way.
function M.on(cfg)
  if not cfg then return false end
  if cfg.industrial_exports or cfg.given and cfg.given.industrial_exports ~= nil then return cfg.industrial_exports == true end
  for _,w in ipairs(cfg.planets or {}) do if w == "aquilo" then return true end end
  return false
end
function M.enabled(st)
  if not M.on(st.cfg) then return false end
  for _,t in ipairs(st.trips or {}) do if t.world == "aquilo" then return true end end
  return false
end
-- Can this colony ever give it? One that was drawn without the chests cannot, and nobody waits for that.
local function gives(t, n)
  if t.step ~= "run" or not t.col then return false end
  return t.world ~= "fulgora" or t.col.role and t.col.role.conductor_store ~= nil or (t.col.stock_seen or {})[n] and t.col.stock_seen[n] > 0 or false
end

-- A landing pad is a provider to robots. Register it for the home engineer
-- too, since the hand planner counts only the inventories it can visit.
function M.receive(st)
  if not M.enabled(st) or not st.pad_outer or not st.pad or not st.pad.valid then return end
  local armory = st.cfg and (st.cfg.edge or st.cfg.aquilo_armory)
  local want_ver = armory and 2 or 1
  if st.export_pad == st.pad and (st.export_pad_ver or 1) >= want_ver then return end
  local point = st.pad.get_requester_point()
  local sec = point.sections[1] or point.add_section()
  local loc = storage.world or "nauvis"
  sec.set_slot(6, {value={type="item",name=fiber,quality="normal"}, min=armory and 500 or 80, import_from=loc})
  if armory then
    local extra = {{"tungsten-carbide", 320}, {"tungsten-plate", 150}, {"superconductor", 560}, {"holmium-plate", 1200}, {"electromagnetic-plant", 1}}
    for i, item in ipairs(extra) do
      sec.set_slot(7 + i, {value={type="item",name=item[1],quality="normal"}, min=item[2], import_from=loc})
    end
  end
  if st.hand then
    local found = false
    for _,q in ipairs(st.hand.out) do if q.ent.e == st.pad then found = true end end
    if not found then
      local x,y = st.pad.position.x,st.pad.position.y
      st.hand.out[#st.hand.out+1] = {ent={n=st.pad.name,e=st.pad,x=x,y=y},x=x,y=y}
    end
  end
  st.export_pad, st.export_pad_ver = st.pad, want_ver
end

-- The pad takes what it asks for out of every ship overhead. What the one to Aquilo is loading, or has aboard, it therefore does not ask for. (Sixty superconductors for the landing went up and came straight down
-- again, as five hundred and sixty were to lie at home: 42,000 ticks, till the liner brought more. And Aquilo waited for superconductors, fiber and tungsten for its guns for 400,000, with hundreds at home.)
local SLOTS = {{6, fiber, 500}, {8, "tungsten-carbide", 320}, {9, "tungsten-plate", 150}, {10, "superconductor", 560}, {11, "holmium-plate", 1200}, {12, "electromagnetic-plant", 1}}
function M.leave(st)
  if (st.export_pad_ver or 1) < 2 or not st.export_pad or st.export_pad ~= st.pad or not st.pad.valid or game.tick % 60 >= 30 then return end
  local s, loc = st.ship, storage.world or "nauvis"
  local p = s and s.p and s.p.valid and s.p
  local near = s and s.polar and p and p.hub and p.hub.valid and (not p.space_location or p.space_location.name == loc)
  local inv = near and p.hub.get_inventory(defines.inventory.hub_main)
  local kit
  for _, t in ipairs(st.trips or {}) do if t.world == "aquilo" and t.step == "kit" then kit = t.kit end end
  st.pad_leaves = st.pad_leaves or {}
  local sec = st.pad.get_requester_point().sections[1]
  for _, q in ipairs(SLOTS) do
    local i, n, want = q[1], q[2], q[3]
    if near and (inv.get_item_count(n) > 0 or kit and (kit[n] or 0) > 0 or s.load and (s.load[n] or 0) > 0) then want = 0 end
    if sec and st.pad_leaves[n] ~= want then
      st.pad_leaves[n] = want
      if want > 0 then sec.set_slot(i, {value = {type = "item", name = n, quality = "normal"}, min = want, import_from = loc}) else sec.clear_slot(i) end
    end
  end
end

local function home(st,n)
  local stock = (st.stock_seen or {})[n] or 0
  if st.pad and st.pad.valid then
    stock = math.max(stock,st.pad.get_inventory(defines.inventory.cargo_landing_pad_main).get_item_count(n))
  end
  return stock
end
-- The parallel yard spends the same fiber before discovery. Only credit a
-- hull PolarYard.promote can use instead of refitting the hauler.
local function installed(st)
  local y = st.polar_yard
  if not (y and y.p and y.p.valid and y.p.hub and (y.step == "arm" or y.step == "ready")) then return 0 end
  local count = 0
  for _, e in ipairs(y.ents) do
    if e.n == turret and e.e and e.e.valid then count = count + 1 end
  end
  return count
end
local function required(st,n,amount,holds)
  if n ~= fiber then return math.max(0, amount - home(st,n)) end
  return math.max(0,amount - 20 * (home(st,turret) + holds(st,turret) + installed(st)) - home(st,fiber))
end

-- Run this check before any platform deconstruction or manual freight order.
-- The home mall can build the turrets only after the fiber has landed.
function M.gap(st,holds)
  if not M.enabled(st) or st.ship.polar then return end
  for _,world in ipairs{"gleba","fulgora"} do for _,t in ipairs(st.trips) do if t.world == world then
    for _,v in ipairs(goods[world]) do
      local n = v[1]
      local gap = required(st,n,v[2],holds) - (n == fiber and 0 or holds(st,n))
      if gap > 0 and gives(t,n) then return world,n,gap end
    end
  end end end
end

function M.pick(st,t,holds,now)
  if not M.enabled(st) or st.ship.polar or not t.first or not goods[t.world] then return end
  if now < (t.export_retry or 0) or not (t.col.silo and t.col.silo.valid) then return end
  if st.ship.pick and st.trips[st.ship.pick] == t then return end
  if t.world == "fulgora" then
    local m = t.col.role["electromagnetic-science-pack"]
    if not m or not m.valid or m.products_finished == 0 then return end
  end
  for _,v in ipairs(goods[t.world]) do
    local n = v[1]
    local target = required(st,n,v[2],holds)
    local delta = target - holds(st,n)
    if delta > 0 and (t.col.stock_seen[n] or 0) >= delta then
      return {name=n, target=target, amount=delta}
    end
  end
end
-- Aquilo stands without holmium and home has none for it: lithium is made of it, and coolant, science, chips and guns of that. (Six hundred plates were on its list for three hundred thousand ticks and not
-- one lay at home. Fulgora had a chest full, all its machines stood behind that, and the liner flew to Gleba and Vulcanus.) What a flight there takes along then, before anything else.
local HOLMIUM = "holmium-plate"
function M.pressing(st, t, holds)
  if not M.enabled(st) or not t or t.world ~= "fulgora" or not t.first or not (t.col and t.col.silo and t.col.silo.valid) then return end
  local want, there = 0, 0
  for _, q in ipairs(st.trips or {}) do if q.world == "aquilo" and q.col then want = (q.col.want or {})[HOLMIUM] or 0 end end
  if want < 300 then return end
  local hub = st.ship and st.ship.p and st.ship.p.valid and st.ship.p.hub and st.ship.p.hub.get_inventory(defines.inventory.hub_main)
  local coming = home(st, HOLMIUM) + holds(HOLMIUM) + (hub and hub.get_item_count(HOLMIUM) or 0)
  local take = math.min(want, (t.col.stock_seen or {})[HOLMIUM] or 0, 800, math.floor(1e6 / prototypes.item[HOLMIUM].weight))
  if coming >= 200 or take < 100 then return end
  return {name = HOLMIUM, target = holds(HOLMIUM) + take, amount = take, pressing = true}
end
-- Fiber for the turrets a ship for the Edge still lacks, beyond what lies at home.
function M.hull(st)
  local y = st.edge_yard
  if not y or not y.ents or y.step ~= "pack" and y.step ~= "hub" and y.step ~= "build" and y.step ~= "stock" then return 0 end
  local lacks = -home(st, turret)
  for _, e in ipairs(y.ents) do if e.n == turret and not (e.e and e.e.valid) then lacks = lacks + 1 end end
  return math.max(0, 20 * lacks - home(st, fiber))
end
-- Collect remaining armory and holmium supplies on the liner's regular inner-planet runs
-- and drop them at the Nauvis landing pad for the polar ship to carry to Aquilo.
function M.liner_pick(st, t, holds)
  if not M.enabled(st) or not st.cfg or not (st.cfg.edge or st.cfg.aquilo_armory) then return end
  if not t or not t.first or not M.ARMORY[t.world] or not (t.col and t.col.silo and t.col.silo.valid) then return end
  local aqu_col
  for _, q in ipairs(st.trips or {}) do if q.world == "aquilo" and q.col then aqu_col = q.col end end
  local aqu_done = aqu_col and aqu_col.armory and aqu_col.armory.ready
  local ship_hub = st.ship and st.ship.p and st.ship.p.valid and st.ship.p.hub and st.ship.p.hub.get_inventory(defines.inventory.hub_main)
  for _, v in ipairs(M.ARMORY[t.world]) do
    local n, total = v[1], v[2]
    -- (with the guns ready the turrets of that ship are all that fiber is still for)
    local hull = aqu_done and n == fiber and M.hull(st) or 0
    if hull > 0 then
      local take = math.min(hull - holds(n), (t.col.stock_seen or {})[n] or 0)
      if take > 0 then return {name = n, target = holds(n) + take, amount = take} end
    elseif not (aqu_done and n ~= "holmium-plate") then
      local in_polar = ship_hub and ship_hub.get_item_count(n) or 0
      local on_aqu = aqu_col and ((aqu_col.stock_seen or {})[n] or 0) or 0
      if n == "electromagnetic-plant" and aqu_col and aqu_col.role and aqu_col.role["quantum-processor"] and aqu_col.role["quantum-processor"].valid then on_aqu = on_aqu + 1 end
      local already = home(st, n) + holds(n) + in_polar + on_aqu
      if n == fiber then already = already + 20 * (home(st, turret) + (ship_hub and ship_hub.get_item_count(turret) or 0)) end
      local gap = total - already
      local min_lot = n == "electromagnetic-plant" and 1 or math.min(gap, 50)
      local stock = (t.col.stock_seen or {})[n] or 0
      if gap > 0 and stock >= min_lot then
        -- (all of the fiber in one rocket: five hundred pieces weigh a tonne)
        local take = math.min(gap, stock, n == "electromagnetic-plant" and 1 or n == fiber and 500 or 200)
        return {name = n, target = holds(n) + take, amount = take}
      end
    end
  end
end
return M
