-- Path: tests/forge_armory.lua | Purpose: Exercise Aquilo's finite armament order and draw the works in all four orientations.
script = {register_metatable = function() end}
defines = {inventory = {crafter_input = 1}, rocket_silo_status = {rocket_ready = 8}}
local sizes = {["electromagnetic-plant"] = 4, ["cryogenic-plant"] = 5, ["chemical-plant"] = 3,
  ["electric-furnace"] = 3, ["assembling-machine-2"] = 3, ["assembling-machine-3"] = 3, ["storage-tank"] = 3}
local function size(n) return sizes[n] or 1, sizes[n] or 1 end
local force, logs = {recipes = {}}, {}
package.loaded.engine = {size = size, force = function() return force end, log = function(e) logs[#logs + 1] = e end}
package.loaded.colony = {PLANET = {}}
package.loaded.design, package.loaded.terrain = {}, {}
local A, M, frame = require("aquilo"), require("armory"), require("frame")
local CRYO, CHIP, GUN = "cryogenic-plant", M.CHIP, M.GUN
local function key(x, y) return math.floor(x) * 4096 + math.floor(y) end
prototypes = {entity = {}, recipe = {}}
for turn = 0, 3 do
  local g, list, occ = frame(nil, 0, 0, turn), {}, {}
  A.cell(g, list, {}, true)
  for _, e in ipairs(list) do
    local w = size(e.n)
    for x = e.x - w / 2, e.x + w / 2 - 1 do for y = e.y - w / 2, e.y + w / 2 - 1 do
      local k = key(x, y)
      assert(not occ[k], e.n .. " overlapping " .. tostring(occ[k]))
      occ[k] = e.n
    end end
    prototypes.entity[e.n] = {heating_energy = e.n:find("chest") and 0 or 1}
    print(turn, e.n, e.x, e.y, e.d or 0, e.process or "-", e.io or "-", e.filter or "-")
  end
  local hx, hy = g:at(10.5, 21.5)
  local pipes, why = A.heat({occ = occ}, list, {{n = "heat-pipe", x = hx, y = hy}}, {})
  assert(pipes, why)
  local plain = {}
  A.cell(g, plain, {})
  for _, e in ipairs(plain) do assert(e.process ~= CHIP and e.process ~= GUN) end
end

-- The engineer can finish the base even if no foreign plant ever arrives.
local function recipe(n, items)
  force.recipes[n] = {enabled = false}
  local list = {}
  for item, q in pairs(items) do list[#list+1] = {name = item, amount = q, type = item == "fluoroketone-cold" and "fluid" or "item"} end
  prototypes.recipe[n] = {ingredients = list}
end
recipe(CRYO, {["refined-concrete"] = 40, ["lithium-plate"] = 20, superconductor = 20, ["processing-unit"] = 20})
recipe(CHIP, {["tungsten-carbide"] = 1, ["processing-unit"] = 1, superconductor = 1, ["carbon-fiber"] = 1, ["lithium-plate"] = 2, ["fluoroketone-cold"] = 10})
recipe(GUN, {[CHIP] = 100, ["tungsten-plate"] = 30, superconductor = 50, ["carbon-fiber"] = 20, ["fluoroketone-cold"] = 100})
recipe("rocket-part", {["processing-unit"] = 1, ["low-density-structure"] = 1, ["rocket-fuel"] = 1})
local function inventory()
  local i = {valid = true, get_contents = function() return {} end}
  i.get_item_count = function(n) return i[n] or 0 end
  return i
end
local function requester()
  local box, sec = inventory(), {filters_count = 0}
  box.ask = {}
  sec.set_slot = function(i, q) box.ask[i] = q; sec.filters_count = math.max(i, sec.filters_count) end
  sec.clear_slot = function(i) box.ask[i] = nil end
  box.get_requester_point = function() return {sections = {sec}} end
  return box
end
local function asks(box, n)
  for _, q in pairs(box.ask) do if q.value.name == n then return q.min end end
  return 0
end
local function machine(n)
  local m = inventory()
  m.get_inventory = function() return m end
  m.get_recipe = function() return force.recipes[n].enabled and {name = n} end
  m.get_fluid_count = function() return 0 end
  m.products_finished, m.crafting_progress = 0, 0
  return m
end
local r, stock, made = {workshop = requester(), chipFeed = requester(), gunFeed = requester()}, inventory(), {}
force.get_item_production_statistics = function() return {get_input_count = function(n) return made[n] or 0 end} end
local a, silo = {waiting = {}}, machine("rocket-part")
local col = {armory = a, role = r, queue = {1,2,3}, want = {}, silo = silo,
  units = {{kind = "floor"}, {kind = "armory", ents = {{n = M.EMP}}}, {kind = "armory", ents = {{n = CRYO}}}}}
silo.rocket_silo_status, silo.rocket_parts, silo.use_transitional_requests = 8, 50, true
silo.surface = {find_logistic_network_by_position = function() return stock end}
game = {tick = 0}
M.reserve(col)
assert(#col.queue == 1 and col.queue[1] == 1 and A.DUG[M.EMP])
r[CRYO] = machine(CRYO)
force.recipes[CRYO].enabled = true
M.tend(col)
assert(asks(r.workshop, "superconductor") == 20)
r[CRYO].products_finished, r["cryogenic-science-pack"] = 3, {valid = true}
M.tend(col)
assert(not next(r.workshop.ask) and a.step == "quantum research" and #col.queue == 1)
r.hopper, r.scienceIce, r.floorIce = inventory(), requester(), requester()
package.loaded.engine.ask = function(box, q) box.get_requester_point().sections[1].set_slot(1, {value={name="ice"},min=q.ice}) end
package.loaded.engine.ask(r.scienceIce, {ice=12})
package.loaded.engine.ask(r.floorIce, {ice=50})
r.hopper.ice, stock.ice = 12, 55
M.tend(col)
assert(a.conserve and asks(r.scienceIce,"ice")==0 and asks(r.floorIce,"ice")==0)
r.hopper.ice = 35
M.tend(col)
assert(a.conserve, "do not reopen both consumers before the ice reserve recovers")
stock.ice = 110
M.tend(col)
assert(not a.conserve and asks(r.scienceIce,"ice")==12 and asks(r.floorIce,"ice")==50)
force.recipes[CHIP].enabled = true
M.tend(col)
assert(a.step == "electromagnetic plant" and a.imports[M.EMP] == 1)
assert(not next(A.reserve(col)))
assert(a.imports.superconductor == 487 and a.imports["processing-unit"] == 287 and a.imports["refined-concrete"] == 40)
assert(a.imports["carbon-fiber"] == 347 and a.imports["tungsten-carbide"] == 267 and a.imports["tungsten-plate"] == 120)
assert(not a.imports["lithium-plate"] and not a.imports[CHIP] and not a.imports["fluoroketone-cold"] and not next(col.want))
-- The next cryogenic plants are for science; the gun plant comes when processors are known and those stand.
stock[CRYO], col.scale_waiting = 1, {99}; M.tend(col); assert(a.waiting[CRYO], "science first")
col.scale_waiting, force.recipes[CHIP].enabled = {}, false; M.tend(col); assert(a.waiting[CRYO], "nothing to make guns of yet")
force.recipes[CHIP].enabled = true
stock[M.EMP], stock[CRYO] = 1, 1
M.tend(col); M.tend(col)
assert(#col.queue == 3 and not next(a.waiting) and not a.imports[M.EMP])
r[CRYO].products_finished, r[CHIP], r[GUN] = 4, machine(CHIP), machine(GUN)
M.tend(col)
assert(a.step == "processors" and not next(r.workshop.ask) and not next(r.gunFeed.ask))
assert(A.reserve(col)["processing-unit"] == 40 and not A.reserve(col).superconductor)
assert(asks(r.chipFeed, "lithium-plate") == 16 and a.imports.superconductor == 467)
made[CHIP] = 399
M.tend(col)
assert(asks(r.chipFeed, "lithium-plate") == 2 and asks(r.chipFeed, "superconductor") == 1)
r[CHIP].crafting_progress = .5
M.tend(col)
assert(not next(r.chipFeed.ask))
made[CHIP], r[CHIP].crafting_progress = 400, 0
M.tend(col)
assert(a.step == "railgun research" and not next(r.gunFeed.ask))
force.recipes[GUN].enabled = true
r[GUN].superconductor, r.gunFeed.superconductor, stock.superconductor = 10, 20, 30
M.tend(col)
assert(a.step == "turrets" and asks(r.gunFeed, CHIP) == 100 and a.imports.superconductor == 140)
made[GUN], stock[GUN] = 4, 3
M.tend(col)
assert(not a.ready and not next(r.gunFeed.ask))
stock[GUN] = 4
M.tend(col)
assert(a.step == "launch supplies" and a.launch["rocket-fuel"] == 100)
for _, g in ipairs(prototypes.recipe["rocket-part"].ingredients) do stock[g.name] = 100 end
M.tend(col)
assert(a.ready and logs[#logs].step == "ready" and not next(a.imports) and not next(col.want))
stock["rocket-fuel"] = 99
M.tend(col)
assert(not a.ready and a.launch["rocket-fuel"] == 1)

-- A pending shipment must not take the only hauler out of service.
package.loaded.ship, package.loaded.polar, package.loaded.space = {AMMO = "firearm-magazine"}, {}, {}
local Edge = require("edge")
force.technologies = {[Edge.TECH] = {researched = true}}
local st = {cfg = {edge = true, aquilo_armory = true}, ship = {polar = true}, trips = {{step = "run", world = "aquilo", col = col}}}
local asked
local X = {where = function() return "nauvis" end, holds = function() return 0 end, orders = function(_, _, q) asked = q end}
storage = {}
Edge.kit = function() return {["cargo-bay"] = 1, [GUN] = 4} end
assert(not Edge.tick(st, X) and not st.edge)
stock["rocket-fuel"] = 100
M.tend(col)
assert(Edge.tick(st, X) and not asked[GUN] and asked["cargo-bay"] == 1)
st.edge = {step = "arm"}
X.where = function() return "aquilo" end
Edge.tend, Edge.ready, Edge.brew = function() return 1 end, function() return false, GUN end, function() end
package.loaded.space.lay = function() end
package.loaded.space.missing = function() return {[GUN] = 4, ["cargo-bay"] = 1} end
assert(Edge.tick(st, X) and asked[GUN] == 4 and not asked["cargo-bay"])
