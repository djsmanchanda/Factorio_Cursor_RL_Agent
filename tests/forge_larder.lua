-- Path: tests/forge_larder.lua | Purpose: The next load is gathered beside the silo while the freighter is away, heaps go through both arms (see test_forge_rocket.py).
-- Run in forge/belt. The real expedition.lua with a make-believe game.
package.path = "./?.lua;" .. package.path
local any = setmetatable({}, {__index = function() return 1 end})
defines = setmetatable({rocket_silo_status = {rocket_ready = 7}, inventory = {hub_main = 1, chest = 2, rocket_silo_rocket = 3}, cargo_destination = {station = 1}}, {__index = function() return any end})
script, storage = setmetatable({}, {__index = function() return function() end end}), {}
prototypes = {item = setmetatable({}, {__index = function() return {weight = 1000, stack_size = 100} end}), space_location = any, entity = any}
local function box(q) return {q = q, is_empty = function() return next(q) == nil end, count_empty_stacks = function() return 30 end, get_item_count = function(n) return q[n] or 0 end,
  get_contents = function() local l = {}; for n, v in pairs(q) do l[#l + 1] = {name = n, count = v} end return l end} end
local function chest()
  local c = {valid = true, slots = {}, box = box{}}
  local sec = {set_slot = function(i, v) c.slots[i] = {v.value.name, v.min} end, clear_slot = function(i) c.slots[i] = nil end, filters_count = 0}
  c.point = {sections = {sec}}
  c.get_requester_point = function() return c.point end
  c.get_inventory = function() return c.box end
  c.get_item_count = c.box.get_item_count
  c.wants = function() local o = {}; for _, s in pairs(c.slots) do o[s[1]] = s[2] end return o end
  return c
end
local hold, at = box{["steel-plate"] = 300}, nil
local hub = {get_inventory = function() return hold end}
local silo = {valid = true, rocket_silo_status = 7, position = {x = 0, y = 0}, get_inventory = function() return box{} end}
game = {tick = 0, forces = {player = {technologies = any}}}
local asked = {}
package.loaded.engine = {force = function() return game.forces.player end, log = function() end, reorder = function() end, upgrade = function() end,
  spot = function() return {} end, emit = function(st, kind, ents) for _, e in ipairs(ents) do e.e = chest() end end, ask = function(c, l) asked[c] = l end}
package.loaded.ship = {AMMO = "firearm-magazine", KEEP = 1000, REACH = 1, SPARE = {}, leg = function() return 500 end, reach = function() return 9 end}
package.loaded.space = {tend = function() return 0 end, missing = function() return {} end, spare = function() end}
package.loaded.tech = {locked = function() return false end}
local want = {["steel-plate"] = 700, concrete = 101}
package.loaded.colony = {PLANET = {vulcanus = {SPARE = {}, PACK = "metallurgic-science-pack"}}, tick = function() end, soon = function() return {} end}
for _, m in ipairs{"terrain", "router", "hand", "blocks", "vulcanus", "gleba"} do package.loaded[m] = {} end
local X = require("expedition")
local docks = {}
for k = 1, 2 do docks[k] = {arm = {n = "fast-inserter", e = {valid = true, energy = 1, held_stack = {}}}, chest = {e = chest()}} end
local st = {cfg = {planets = {}, plan_every = 60}, t0 = 1, miles = {space = 1}, silo = silo, hand = {c = {valid = true}, away = true}, dock = docks, queue = {}, active = {}, units = {}, wet = true, stock_seen = {["steel-plate"] = 5000, concrete = 5000},
  trips = {{step = "run", world = "vulcanus", col = {landed = 1, want = want, first = {}, stock_seen = {}}}}, pad_outer = true,
  ship = {step = "ready", p = {valid = true, hub = hub}, ents = {}, sped = true, big = true, route = 1, load = {["steel-plate"] = 300}}}
X.OUTER = {}
local function look() game.tick = game.tick + 600; st.t0 = game.tick; X.tick(st); local s = {}; for _, e in ipairs(st.larder) do for n, q in pairs(e.e.wants()) do s[n] = (s[n] or 0) + q end end return s end
look()
local s = look()
assert(#st.larder == 2 and st.silo.request_from_buffers and docks[1].chest.e.request_from_buffers, "arms and silo take from the chests")
assert(s["steel-plate"] == 400 and s.concrete == 101, "what the colony lacks, less what is on its way")
assert(not s["iron-plate"], "plates for magazines come last")
for _, e in ipairs(st.larder) do for n, q in pairs(e.e.wants()) do e.e.box.q[n] = q end end
assert(look()["iron-plate"] == 1000, "and then they come")
-- Robots left over from a load are kept a while and then go back; what is on the list never does, however much of it lies there.
local e = st.larder[1].e
e.box.q["logistic-robot"], e.box.q.concrete = 6, 400
look(); assert(e.wants()["logistic-robot"] == 6 and e.wants().concrete == 400 and e.point.trash_not_requested, "nothing is thrown out at once")
for _ = 1, 16 do look() end
assert(not e.wants()["logistic-robot"] and e.wants().concrete == 400, "what no load has asked for in a while goes back")
st.hand.away = false; assert(next(look()) == nil and not e.point.trash_not_requested, "nothing is gathered while the engineer loads by hand, and what lies there stays")
print("ok")

-- The smallest load: a few plates may go up by themselves, but nothing a rocket is made of flies in handfuls. Fifty go into the rocket.
local least, lies = {}, {["processing-unit"] = 7, ["iron-plate"] = 500, ["low-density-structure"] = 600}
local sec = {is_manual = true, index = 1, clear_slot = function() end, set_slot = function(_, v) least[v.value.name] = v.minimum_delivery_count end}
local point = {sections = {}}
function point.add_section() point.sections[1] = sec; return sec end
hub.get_requester_point = function() return point end
silo.surface = {find_logistic_network_by_position = function() return {get_item_count = function(n) return lies[n] or 0 end} end}
X.orders(st, {}, {["processing-unit"] = 247, ["iron-plate"] = 1000, ["low-density-structure"] = 1000, ["rocket-fuel"] = 28}, "nauvis")
assert(least["iron-plate"] == 400, "plates: what lies there")
assert(least["processing-unit"] == 100, "seven processing units are not worth a rocket")
assert(least["low-density-structure"] == 480, "what lies there, when it is plenty")
assert(least["rocket-fuel"] == 28, "never more than what is still missing")
