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

-- A fuel row that has locked itself up: only when every machine lacks light oil and every refinery is full, twice in a row, are the refineries emptied.
do
  defines.entity_status = {full_output = 1, fluid_ingredient_shortage = 2, working = 3}
  local emptied = 0
  local function plant(name, status)
    local m = {valid = true, name = name, type = "assembling-machine", status = status, direction = 4, mirroring = true}
    m.get_recipe = function() return "advanced-oil-processing" end
    m.set_recipe = function(r) if not r then emptied = emptied + 1; m.direction, m.mirroring = 0, false end end
    return {n = name, e = m}
  end
  local a, b, f = plant("oil-refinery", 1), plant("oil-refinery", 1), plant("assembling-machine-3", 2)
  local g = {t0 = 0, robots_up = true, units = {{kind = "k-fuel", ents = {a, b, plant("chemical-plant", 3)}}, {kind = "k-rocketfuel", ents = {f}}}}
  local function look() game.tick = game.tick + 1800 - game.tick % 1800; M.unlock(g) end
  look(); assert(emptied == 0, "one look proves nothing"); look(); assert(emptied == 2 and a.e.direction == 4 and a.e.mirroring)
  f.e.status = 3; look(); look(); assert(emptied == 2 and not g.locked_up["k-"])
  f.e.status, b.e.status = 2, 3; look(); look(); assert(emptied == 2, "a refinery that works helps by itself")
end
