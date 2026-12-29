-- Path: tests/forge_crowd.lua | Purpose: Builders are added while power is short, up to a limit, and nobody else is.
package.path = "forge/belt/?.lua;" .. package.path
local units, promoted = {}, 0
package.loaded.terrain, package.loaded.frame, package.loaded.blocks = {}, {}, {}
package.loaded.tech = {locked = function() return false end}
package.loaded.engine = {log = function() end, add = function(st, u) units[#units + 1] = u; st.units[#st.units + 1] = u; u.id = #st.units; st.queue[#st.queue + 1] = u.id; return u end}
local full = 10
package.loaded.engine.surface = function() return {find_entity = function() return {valid = true, energy = full, electric_buffer_size = 100} end} end
local Fleet = require("fleet")
game = {tick = 60}
local dim = 180
local function run(want, held, carriers)
  units = {}
  local st = {cfg = {plan_every = 30, bots = {strain = 0.45, step = 25, most = 600, dim = dim}, scratch = {robots = {early = 80}}, carriers = carriers or 0, engine_reserve = true},
    hand = {}, robots_up = true, held = held, tapped = {["flying-robot-frame"] = 1}, stock_seen = {["electric-engine-unit"] = 300, battery = 500, ["advanced-circuit"] = 500},
    silo = {valid = true}, ship = {}, queue = {1, 2}, active = {1, 2, 3, 4, 5, 6, 7}, units = {}, ports = {{x = 0, y = 0}},
    fleet = {want = {["construction-robot"] = want, ["logistic-robot"] = 50}}}
  for i = 1, 7 do st.units[i] = {kind = "steam"} end
  local net = {available_construction_robots = 0, all_construction_robots = want, available_logistic_robots = 0, all_logistic_robots = 50}
  for _ = 1, 60 do Fleet.robots(st, net, function() promoted = promoted + 1 end) end
  local got = {}
  for _, u in ipairs(units) do for n, q in pairs(u.extra or {}) do got[n] = (got[n] or 0) + q end end
  return got["construction-robot"] or 0, got["logistic-robot"] or 0
end
local c, l = run(105, true)
assert(c == 25 and l == 0, "builders grow while the boilers wait for them, carriers do not")
c, l = run(180, true); assert(c == 0 and l == 0, "but not beyond the limit")
c, l = run(105, true, 250); assert(l == 0, "no carriers for the freighter either")
c, l = run(105, false); assert(c == 25 and l == 50, "with power to spare both grow")
full = 100; c, l = run(105, true, 250); assert(l > 0, "short on paper only: roboports are full, and carriers come")
full = 10
dim = nil; c, l = run(105, true); assert(c == 0 and l == 0, "nobody at all unless told so")
-- The hangar asks for nobody any more once enough fly, also while power is short and the engineer away.
local cleared = {}
local section = {clear_slot = function(i) cleared[i] = true end}
local st = {cfg = {plan_every = 30, bots = {strain = 0.45, step = 25, most = 600}}, hand = {away = true}, robots_up = true, held = true, tapped = {["flying-robot-frame"] = 1}, stock_seen = {},
  queue = {}, active = {}, units = {}, fleet = {want = {["construction-robot"] = 260, ["logistic-robot"] = 250}},
  hangar = {valid = true, get_requester_point = function() return {sections = {section}} end}}
Fleet.robots(st, {available_construction_robots = 0, all_construction_robots = 258, available_logistic_robots = 9, all_logistic_robots = 251}, function() end)
assert(cleared[2] and not cleared[1], "the order for carriers is taken back, the one for builders stands")
print("crowd: ok")
