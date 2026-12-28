-- Path: tests/forge_rocketry.lua | Purpose: The rocket bench as drawn, and when it is due: not before the last inner landing, not without a flight to Aquilo.
script = {register_metatable = function() end}
defines = {inventory = {}, direction = {}}
storage = {world = "nauvis", F = {}}
game = {tick = 100000, forces = {player = {technologies = {}}}}
prototypes = {entity = setmetatable({}, {__index = function(_, n) local w = n == "assembling-machine-2" and 3 or 1; return {tile_width = w, tile_height = w} end})}
package.loaded.design, package.loaded.terrain = {}, {survey = function() error("drawn") end}
local locked = {}
package.loaded.tech = {locked = function(n) return locked[n] or false end}
local frame, E, M = require("frame"), require("engine"), require("rocketry")
E.log, E.surface, E.rollback = function() end, function() end, function() end

if arg[1] == "plan" then
  for _, e in ipairs(M.bench(frame(nil, 71, -60, tonumber(arg[2])))) do print(e.n, e.x, e.y, e.d or 0) end
  return
end
local v, a = {world = "vulcanus", step = "stay", col = {}}, {world = "aquilo", step = "find"}
local st = {cfg = {}, robots_up = true, trips = {v, a}}
local function due() st.next_rocketry = nil; return not pcall(M.tick, st) end
assert(not due(), "the engineer has not landed on the last inner planet")
v.col.landed = 1
assert(due())
v.col, v.step = nil, "dead"
assert(due(), "a planet that was given up holds nothing back")
locked.rocket = true; assert(not due()); locked.rocket = nil
st.cfg.rocketry = false; assert(not due()); st.cfg.rocketry = nil
st.rocketry = true; assert(due(), "solid fuel is tapped by itself, and the ground is surveyed first: after a reload there is no map yet")
st.rocketry, st.fuel_tap = true, true; st.next_powder = nil; assert(due(), "two more plants once the first ones stand")
st.powder = true; assert(not due()); st.rocketry, st.fuel_tap, st.powder = nil, nil, nil
st.trips = {v}; assert(not due(), "no flight to Aquilo")
