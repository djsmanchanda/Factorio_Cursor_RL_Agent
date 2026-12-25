-- Path: tests/forge_plates.lua | Purpose: A rocket for the freighter leaves with all that was ordered and does not wait to be topped up (see test_forge_rocket.py).
-- Run in forge/belt. The real expedition.lua with a make-believe game: robots bring ten plates a second to a chest that asks for them, an arm hands them on.
package.path = "./?.lua;" .. package.path
local any = setmetatable({}, {__index = function() return 1 end})
defines = setmetatable({rocket_silo_status = {rocket_ready = 7}, inventory = {hub_main = 1, chest = 2, rocket_silo_rocket = 3, cargo_unit = 4, turret_ammo = 5}, cargo_destination = {station = 1, surface = 2}}, {__index = function() return any end})
script = setmetatable({}, {__index = function() return function() end end})
storage = {}
local PLATE, AMMO = "iron-plate", "firearm-magazine"
prototypes = {item = setmetatable({}, {__index = function(_, n) return {weight = 1000, stack_size = 100} end}), space_location = any, entity = any}
local function box(q) q = q or {}; return {q = q, is_empty = function() return next(q) == nil end, count_empty_stacks = function() return 30 end,
  get_item_count = function(n) if n then return q[n] or 0 end local k = 0; for _, v in pairs(q) do k = k + v end return k end, get_contents = function() local l = {}; for n, v in pairs(q) do l[#l + 1] = {name = n, count = v} end return l end} end
local hold, rocket, launches = box{[AMMO] = 200}, box(), {}
local asked = {}
local hub = {get_inventory = function() return hold end, get_requester_point = function() return {get_section = function() end, add_section = function() return {index = 1, clear_slot = function() end, set_slot = function(_, v) asked[v.value.name] = v.min end} end} end}
local plat = {valid = true, hub = hub, space_location = {name = "nauvis"}, surface = {find_entities_filtered = function() return {} end}}
local silo = {valid = true, rocket_silo_status = 7, position = {x = 0, y = 0}, get_inventory = function() return rocket end}
function silo.launch_rocket() launches[#launches + 1] = rocket.q[PLATE] or 0; for n, v in pairs(rocket.q) do hold.q[n] = (hold.q[n] or 0) + v; rocket.q[n] = nil end return true end
game = {tick = 0, surfaces = {}, forces = {player = {technologies = setmetatable({}, {__index = function() return {researched = true} end})}}}
local docks = {}
for k = 1, 2 do
  local b, want = box(), {}
  local sec = {filters_count = 0, clear_slot = function() end}
  docks[k] = {want = want, box = b, arm = {e = {valid = true, energy = 1, use_filters = true, held_stack = {valid_for_read = false}}},
    chest = {e = {valid = true, dock = k, get_item_count = b.get_item_count, get_inventory = function() return b end, get_requester_point = function() docks[k].want = {}; return {sections = {sec}, add_section = function() return sec end} end}}}
end
package.loaded.engine = {force = function() return game.forces.player end, surface = function() return any end, log = function() end, ask = function(c, l) docks[c.dock].want = l or {} end}
package.loaded.ship = {AMMO = AMMO, KEEP = 1000, REACH = 1, SPARE = {}, leg = function() return 500 end, reach = function() return 9 end}
package.loaded.space = {tend = function() return 0 end, missing = function() return {} end, spare = function() end}
package.loaded.colony = {PLANET = {}, tick = function() end, soon = function() return {} end}
package.loaded.tech = {locked = function() return true end}
for _, m in ipairs{"terrain", "router", "hand", "blocks", "vulcanus", "gleba"} do package.loaded[m] = {} end
local X = require("expedition")
local away = {step = "run", world = "vulcanus"}
local st = {cfg = {planets = {}, plan_every = 60}, t0 = 0, miles = {space = 1}, silo = silo, hand = {c = {valid = true}, away = true}, trips = {}, dock = docks, queue = {}, active = {}, units = {}, stock_seen = {},
  ship = {step = "ready", p = plat, ents = {}, sped = true, home_t = 1, last = 1, route = nil, slots = 0}}
local function run(ticks)
  for _ = 1, ticks / 60 do
    game.tick = game.tick + 60
    for _, d in ipairs(docks) do
      local k = math.min(10, (d.want[PLATE] or 0) - (d.box.q[PLATE] or 0)); if k > 0 then d.box.q[PLATE] = (d.box.q[PLATE] or 0) + k end
      if not d.arm.e.use_filters and d.box.q[PLATE] then local m = math.min(25, d.box.q[PLATE], 1000 - (rocket.q[PLATE] or 0)); rocket.q[PLATE] = (rocket.q[PLATE] or 0) + m; d.box.q[PLATE] = d.box.q[PLATE] > m and d.box.q[PLATE] - m or nil end
    end
    X.tick(st)
  end
end
-- Without the chests: a rocket with all that was ordered leaves, though the silo would like to top it up; one that lacks something waits.
local CIRCUIT, ENGINE = "electronic-circuit", "electric-engine-unit"
st.dock, hold.q[AMMO], st.trips[1] = nil, 200, away
local s = st.ship
s.route, s.all, s.load, s.asked, s.home_t, s.load_t, s.rounds = 1, {[CIRCUIT] = 120, [ENGINE] = 40}, {[CIRCUIT] = 120}, true, game.tick, game.tick, 0
rocket.q[CIRCUIT], rocket.q[ENGINE] = 119, 60; run(12000)
assert(rocket.q[CIRCUIT] == 119, "a rocket that lacks a circuit waits")
rocket.q[CIRCUIT] = 140; run(1200)
assert(not rocket.q[CIRCUIT] and hold.q[CIRCUIT] == 140, "a rocket with everything in it leaves")
print("ok")
