-- Path: tests/forge_fulgora_supply.lua | Purpose: Draw an expanded scrap colony on synthetic ground and exercise its export and power controls.
script = {register_metatable = function() end}
defines = {inventory = {}, build_check_type = {}, wire_connector_id = {circuit_red = 1}, entity_status = {no_minable_resources = 1}}
storage = {}
local dimensions = {["cargo-landing-pad"] = 8, ["rocket-silo"] = 9, roboport = 4, accumulator = 2, substation = 2,
  ["big-electric-pole"] = 2, ["assembling-machine-2"] = 3, ["electric-mining-drill"] = 3, ["chemical-plant"] = 3, ["electromagnetic-plant"] = 4}
prototypes = {recipe = {["scrap-recycling"] = {energy = 0.2}}, entity = setmetatable({}, {__index = function(t, n)
  local size = dimensions[n] or 1
  t[n] = {tile_width = size, tile_height = size, type = n:find("provider") and "logistic-container" or n}
  return t[n]
end})}
prototypes.entity.recycler = {tile_width = 2, tile_height = 4, get_crafting_speed = function() return 0.5 end}
prototypes.entity["offshore-pump"].fluidbox_prototypes = {{pipe_connections = {{direction = 0}}}}
local scrap = {}
for x = -27, -8 do for y = -18, 15 do scrap[#scrap+1] = {position = {x = x, y = y}, amount = 1800} end end
local surface = {
  is_chunk_generated = function() return true end,
  count_tiles_filtered = function(q) return q.area[1][2] == 52 and 16 or 0 end,
  find_tiles_filtered = function() return {} end,
  can_place_entity = function(q) return q.direction == 0 and q.position[2] == 52.5 end,
  find_entities_filtered = function(q)
    if q.name == "scrap" then return scrap end
    if q.name == "fulgoran-ruin-vault" then return {{position = {x = 36, y = 0}}} end
    if q.name == "fulgoran-ruin-attractor" then return {{position = {x = 25, y = 22}, unit_number = 1}} end
    return {}
  end,
}
game = {tick = 100, planets = {fulgora = {surface = surface}}, surfaces = {fulgora = surface},
  forces = {player = {technologies = {recycling = {researched = true}}}}}
package.loaded.hand, package.loaded.fleet = {}, {}
local E, F, C = require("engine"), require("fulgora"), require("colony")
E.log = function() end
local col = assert(C.new({cfg = {industrial_exports = true, fulgora_scale = true}}, "fulgora"))
assert(col.aux and col.aux.drills >= 5 and col.drills >= 5 and col.sinks == 6 + F.LONG)
local counts, roles, occupied = {}, {}, {}
for _, u in ipairs(col.units) do for _, e in ipairs(u.ents) do
  counts[e.n] = (counts[e.n] or 0) + 1
  if e.role then assert(not roles[e.role], e.role); roles[e.role] = e end
  local w, h = E.size(e.n, e.d)
  for x = e.x-w/2, e.x+w/2-1 do for y = e.y-h/2, e.y+h/2-1 do
    local k = x*4096+y
    assert(not occupied[k], e.n .. " overlapped " .. tostring(occupied[k]))
    occupied[k] = e.n
  end end
end end
assert(counts.accumulator == 308 and counts.recycler == 19 + F.LONG and roles.aux_charge)
assert(roles.conductor_store and roles.plate_store and roles.aux_solution)
if arg[1] then
  local file = assert(io.open(arg[1], "w"))
  file:write('{"ents":[')
  local sep = ""
  for _, u in ipairs(col.units) do for _, e in ipairs(u.ents) do
    file:write(sep, string.format('[%q,%g,%g,%d,%q,%d,%q,%q]', e.n, e.x, e.y, e.d or 0, u.kind, u.id, e.process or "", e.io or ""))
    sep = ","
  end end
  file:write("]}")
  file:close()
end

-- No replacement cargo in the first kit. A spare strip should cover the documented
-- six-drill, 59-belt and four-underground shortfall, including its power poles.
assert(not next(F.reserve(col)) and not next(F.SPARE))
col.silo, col.yield, col.haste = {valid = true, rocket_parts = 0}, true, true
local spare = F.reserve(col)
assert(spare["transport-belt"] >= 59 and spare["underground-belt"] >= 4 and spare["electric-mining-drill"] >= 6)
assert(spare["medium-electric-pole"] >= 3 and spare["stone-brick"] >= 4 and spare["copper-cable"] >= 12)

-- Circuit settings are evaluated in game between calls to tend. Observe only actual chest
-- contents, including intervals longer than one planner sample without a single new item.
local function device()
  local d, wire = {valid = true, stock = 0}, {}
  wire.is_connected_to = function(b) return b == wire.other end
  wire.connect_to = function(b) wire.other = b end
  d.get_wire_connector = function() return wire end
  d.get_control_behavior = function() return d.control end
  d.get_or_create_control_behavior = function() d.control = {}; return d.control end
  d.set_filter = function(i, n) assert(i == 1); d.filter = n end
  d.get_item_count = function() return d.stock end
  return d
end
local r = col.role
for _, name in ipairs{"plate_feed", "plate_store", "conductor_export", "conductor_store", "aux_feed0", "aux_feed1", "aux_feed2"} do
  r[name] = device()
end
r.aux_charge = {valid = true, energy = 2e6}
r[F.PACK] = {valid = true, products_finished = 0}
col.bred = true
local function sample(n, plates, conductors)
  game.tick = game.tick + 300
  r[F.PACK].products_finished = n
  F.tend(col)
  local a, b = r.plate_feed.control.circuit_condition, r.conductor_export.control.circuit_condition
  assert(a.constant == plates and a.comparator == ">" and a.first_signal.name == "holmium-plate")
  assert(b.constant == conductors and b.comparator == "<" and b.first_signal.name == "superconductor")
end
sample(0, 0, 0)
assert(not r.aux_feed0.filter)
r.aux_charge.energy = 3e6
sample(6, 1, 1)
assert(r.aux_feed2.filter == "scrap")
r.aux_charge.energy = 2e6
sample(6, 1, 1)
assert(r.aux_feed1.filter == "scrap")
r.aux_charge.energy = 1e6
sample(6, 1, 1)
assert(not r.aux_feed0.filter)
sample(600, 100, 60)
sample(600, 100, 60)
r.plate_store.stock, r.conductor_store.stock = 100, 60
sample(600, 100, 60)
r.plate_store.stock, r.conductor_store.stock = 70, 0
sample(600, 70, 0)
sample(606, 71, 1) -- without a launch confirmation, missing stock can be replaced
col.exported = {["holmium-plate"] = 100, superconductor = 60}
sample(1200, 0, 0)
-- Under armory/edge exports (cap=1200), plate_feed's `>` floor must stay capped <= 250 (< bar 4 = 400) so plate_store can never jam EM science.
col.cfg.edge, col.exported = true, {}
sample(2400, 250, 560)
-- Not before the packs for the way to Aquilo are made: until then the small allowance stands.
local Engine, made = require("engine"), 2000
local force = Engine.force
Engine.force = function() return setmetatable({get_item_production_statistics = function() return {get_input_count = function(n) return n == F.PACK and made or 0 end} end}, {__index = force()}) end
col.cfg.armory_after, col.export_step, col.export_stock = 2700, nil, {}
sample(2400, 100, 60)
made = 2700; sample(2406, 250, 560)
Engine.force, col.cfg.armory_after = force, nil
col.cfg.edge, col.exported = nil, {["holmium-plate"] = 100, superconductor = 60}
col.main_strip.no_strip = true
sample(1300, 0, 0)
assert(col.no_strip and not next(F.reserve(col)))

-- The export arm must face a plant and an actual provider in every orientation, and
-- leave the existing direct transfer to the capacitor in place.
local frame = require("frame")
for rot = 0, 3 do
  local G = frame(nil, 0, 0, rot)
  local base = F.line(G, 6, 3)
  local all = F.line(G, 6, 3, true)
  assert(#all == #base)
  local arm, box, machine, direct
  for _, e in ipairs(all) do
    if e.role == "conductor_export" then arm = e end
    if e.role == "conductor_store" then box = e end
    if e.process == "superconductor" then machine = e end
    if e.filter == "superconductor" then direct = e end
  end
  assert(box.n == "passive-provider-chest" and arm.d == G:dir(4) and direct.d == G:dir(12))
  local dx, dy = arm.x - box.x, arm.y - box.y
  assert(math.abs(dx) + math.abs(dy) == 1)
  assert(math.abs(arm.x + dx - machine.x) < 2 and math.abs(arm.y + dy - machine.y) < 2)
end

-- An island with no second site still gets the ordinary line and the two export controls.
local D = require("design")
local find, refused = D.find_block, 0
D.find_block = function(c, w, h, ...)
  if h == 13 then refused = refused + 1; return end
  return find(c, w, h, ...)
end
local single = assert(C.new({cfg = {industrial_exports = true, fulgora_scale = true}}, "fulgora"))
assert(refused > 0 and not single.aux and single.sinks == 2 + F.LONG)
local stores, bank = 0, 0
for _, u in ipairs(single.units) do for _, e in ipairs(u.ents) do
  if e.n == "accumulator" then bank = bank + 1 end
  if e.role == "plate_store" or e.role == "conductor_store" then stores = stores + 1 end
  assert(e.role ~= "aux_solution" and u.tag ~= "aux")
end end
assert(stores == 2 and bank == 264)
