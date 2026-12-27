-- Path: tests/forge_biolabs.lua | Purpose: Exercise the finite bioflux tap, research and mall gates, and placement against actual joint rows.
package.path = "./?.lua;" .. package.path
script = {register_metatable = function() end}
defines = {inventory = {}, entity_status = {working = 2}, rocket_silo_status = {rocket_ready = 3}}
local tech, recipes, surface = {}, {}, {}
local force = {technologies = tech, recipes = recipes, worker_robots_speed_modifier = 2, worker_robots_storage_bonus = 1}
game = {tick = 1200, forces = {player = force}, surfaces = {nauvis = surface}}
storage = {}
package.loaded.terrain = {ready = function() return true end, clear = function() return true end, any_ore = function() return 0 end}
local B, E, Config, MRP = require("biolabs"), require("engine"), require("config"), require("mrp")
local AG, CAP, LAB, ROCKET = "agricultural-science-pack", "captivity", "biolab", "capture-robot-rocket"
local st = {cfg = Config.load(), outer_in = {}, wip = {}, made = {}, ship = {}, t0 = 0}
local left = {}
local function plan(busy)
  local needs = {}
  B.plan(st, needs, left, busy)
  return needs
end
assert(#plan() == 0 and not st.biolabs and B.allowed(st, CAP))
st.cfg.biolabs, st.cfg.industrial_exports = true, true
local goals = st.cfg.goals
assert(#plan() == 0 and not B.allowed(st, CAP) and not B.allowed(st, LAB))
assert(Config.research_goals(st) == goals and B.allowed(st, "planet-discovery-aquilo"))
tech["planet-discovery-aquilo"] = {researched = true}
assert(#plan() == 0 and not st.biolabs.goal)
st.outer_in[AG] = 10
local slot, filter, out = nil, nil, 8
st.pad = {valid = true, get_requester_point = function()
  return {sections = {{set_slot = function(i, v) assert(i == 7); slot = v end}}}
end}
st.export_pad = st.pad
local flux = {valid = true, get_output_inventory = function() return {get_item_count = function() return out end} end}
local a = {valid = true, type = "inserter", pickup_target = flux, drop_target = {valid = true, name = "passive-provider-chest"},
  get_filter = function(i) return i == 1 and "spoilage" or filter end, set_filter = function(i, n) assert(i == 2); filter = n end}
local rich = {valid = true, get_item_count = function() return 5 end}
local c = {units = {{kind = "river", ents = {{filter = "spoilage", e = a}}}}, role = {flux = flux, rich = rich, science = rich},
  stock_seen = {}, silo = {valid = true, rocket_silo_status = 3}, fiber = {}}
local trip = {world = "gleba", first = 1, col = c}
st.trips = {trip}
assert(#plan() == 0 and not filter and not B.allowed(st, CAP))
c.fiber.done = 1
plan()
assert(slot.value.name == "bioflux" and slot.min == 80 and filter == "bioflux")
out = 7
plan()
assert(not filter and not st.biolabs.goal)
out = 8
c.stock_seen.bioflux = 80
plan()
assert(not filter and not st.biolabs.goal, "colony stock cannot pay for research")
local function pickup(n) return B.pick(st, trip, function(_, name) assert(name == "bioflux"); return 0 end, n) end
assert(not pickup(0))
st.ship.polar, st.ship.pick = true, 1
assert(not pickup(0))
st.ship.pick = nil
assert(not pickup(200) and pickup(199).amount == 80)
left.bioflux = 80
plan()
assert(B.allowed(st, CAP) and not B.allowed(st, LAB) and not pickup(0))
tech[CAP] = {researched = true}
recipes[ROCKET], recipes[LAB], recipes["rocket-launcher"] = {enabled = true}, {enabled = true}, {enabled = true}
assert(#plan(true) == 0)
local needs = plan()
assert(needs[1].quiet and needs[1][1][1] == ROCKET and needs[1][1][2] == 1)
-- Exercise the real shared mall. One missing frame prevents the job.
local cell = {m = {valid = true, products_finished = 0}, recipe = ROCKET, speed = 0.75}
st.recipes = {[ROCKET] = {i = {bioflux = 20, ["steel-plate"] = 2, ["processing-unit"] = 2, ["flying-robot-frame"] = 1}, t = 10, y = 1}}
st.pairs, st.rate, st.pass = {{req = {valid = true}, cell}}, {}, 1
storage.F = st
left["steel-plate"], left["processing-unit"] = 2, 2
MRP.plan(st, needs, left)
assert(not cell.job)
left["flying-robot-frame"] = 1
MRP.plan(st, needs, left)
assert(cell.job.item == ROCKET and cell.job.n == 1)
st.wip[ROCKET] = 1
assert(#plan() == 0)
left[ROCKET], st.wip[ROCKET] = 1, nil
assert(plan()[1][1][1] == "rocket-launcher" and not B.allowed(st, LAB))
left["rocket-launcher"], left["biter-egg"] = 1, 10
assert(#plan() == 0 and not B.allowed(st, LAB), "eggs do not complete the capture trigger")
tech["biter-egg-handling"], tech["uranium-processing"] = {researched = true}, {researched = true}
left[ROCKET], left["uranium-fuel-cell"], left["uranium-235"] = 0, 99, 3
assert(#plan() == 0 and not B.allowed(st, LAB))
left["uranium-fuel-cell"] = 100
assert(plan()[1][1][2] == 2)
left[ROCKET] = 2
plan()
assert(B.allowed(st, LAB))
tech[LAB] = {researched = true}
left.lab, left["refined-concrete"], left["biter-egg"] = 1, 25, 9
assert(#plan() == 0 and st.biolabs.step == "ten biter eggs")
left["biter-egg"] = 10

local frame, blocks = require("frame"), require("blocks")
prototypes = {entity = {biolab = {tile_width = 5, tile_height = 5}, ["long-handed-inserter"] = {tile_width = 1, tile_height = 1}}}
for rotation = 0, 3 do for _, mirror in ipairs{false, true} do
  local F = frame(nil, 0, 0, rotation, mirror)
  local joint = {A = true, B = true, C = true, D = true}
  local row = {F = F, cells = 3, drawn = 3, row = {joint = joint}}
  st.designs, st.occ, st.fl, st.no_ports = {{labs = {row}}}, {}, {}, true
  st.units, st.queue, st.planned, st.bio_build, st.biolabs = {}, {}, {}, nil, nil
  local spec = {cells = {L = {machine = "lab", inp = joint}}, belts = joint}
  local cells = blocks.row_cells(F, spec, {"L","L","L"}, 0, 2, nil, joint)
  local occupied = {}
  local function at(x,y) return math.floor(x) * 4096 + math.floor(y) end
  local function add(e)
    local r = e.n == "lab" and 1 or e.n == LAB and 2 or 0
    for x = -r, r do for y = -r, r do
      local k = at(e.x+x, e.y+y)
      assert(not occupied[k], e.n .. " overlaps " .. tostring(occupied[k]))
      occupied[k] = e.n
    end end
  end
  for _, e in ipairs(cells) do if not e.wood then add(e) end end
  for _, e in ipairs(blocks.row_belts(F, spec, 0, 2, joint)) do add(e) end
  surface.find_entity = function(n, p) return occupied[at(p[1], p[2])] == n end
  E.claim_rect(st, F:rect(0, 0, blocks.row_len(3), 9))
  surface.can_place_entity = function() return false end
  left[LAB] = nil
  assert(#plan() == 0 and #st.queue == 0)
  surface.can_place_entity = function() return true end
  local prior = st.occ
  st.occ = {}
  E.claim_rect(st, F:rect(2, 9, 9, 4))
  assert(#plan() == 0 and #st.queue == 0, "reserved ground")
  st.occ = prior
  assert(plan()[1][1][1] == LAB and #st.queue == 0)
  left[LAB] = 1
  assert(#plan() == 0 and #st.queue == 1)
  local u = st.units[1]
  assert(u.bom.biolab == 1 and u.bom["long-handed-inserter"] == 1 and math.abs(u.mw - 0.308) < 0.00001)
  local m, arm = u.ents[1], u.ents[2]
  add(m); add(arm)
  local d = ({[0]={0,-2},[4]={2,0},[8]={0,2},[12]={-2,0}})[arm.d]
  assert(occupied[at(arm.x+d[1], arm.y+d[2])] == "lab")
  assert(occupied[at(arm.x-d[1], arm.y-d[2])] == LAB)
  local powered = false
  for _, pole in ipairs(cells) do if pole.n == "medium-electric-pole" then
    local function distance(e) return math.max(math.abs(pole.x-e.x), math.abs(pole.y-e.y)) end
    if distance(m) <= 5 and distance(arm) <= 3 then powered = true end
  end end
  assert(powered, "the standing row pole must reach both the 5x5 lab and the arm")
  m.e = {valid = true, status = 2}
  arm.e = {valid = true, pickup_target = {valid = true, name = "lab"}, drop_target = m.e}
  assert(#plan() == 0 and #st.queue == 1 and st.biolabs.worked == game.tick)
  -- A plan fragment for the grid and duplicate checks, with the real donor and pole.
  for _, e in ipairs(cells) do if e.n == "medium-electric-pole" or e.n == "lab" then print(e.n, e.x, e.y, e.d or 0) end end
  for _, e in ipairs(u.ents) do print(e.n, e.x, e.y, e.d) end
  print("end")
end end

-- Regression: biolabs_early allows bioflux pickup and captivity before Aquilo discovery.
do
  local early_st = {
    cfg = {biolabs = true, biolabs_early = true, industrial_exports = true},
    outer_in = {[AG] = 10}, wip = {}, made = {}, ship = {polar = nil}, t0 = 0,
    pad = st.pad, export_pad = st.pad, bio_pad = st.pad, bio_staged = true,
    trips = {trip},
  }
  tech["planet-discovery-aquilo"] = {researched = false}
  tech[CAP] = {researched = false}
  local pick = B.pick(early_st, trip, function() return 0 end, 0)
  assert(pick and pick.name == "bioflux" and pick.amount == 80, "biolabs_early must pick up bioflux before polar refit")
  local n = {}
  B.plan(early_st, n, {bioflux = 80}, false)
  assert(early_st.biolabs.goal == CAP and B.allowed(early_st, CAP), "biolabs_early must unlock captivity before Aquilo discovery")
end
