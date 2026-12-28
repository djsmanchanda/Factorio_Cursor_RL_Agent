-- Path: tests/forge_aquilo.lua | Purpose: Check both hulls, their ammunition and their independent commissioning requirements.
script = {register_metatable = function() end}
defines = {inventory = {hub_main = 1, turret_ammo = 2}}
local sizes = {["solar-panel"] = {3, 3}, ["gun-turret"] = {2, 2}, ["rocket-turret"] = {3, 3}, ["electric-furnace"] = {3, 3},
  ["chemical-plant"] = {3, 3}, ["asteroid-collector"] = {3, 3}, ["assembling-machine-2"] = {3, 3}, ["assembling-machine-3"] = {3, 3}, crusher = {2, 3}, thruster = {4, 5},
  ["steam-turbine"] = {3, 5}, ["cargo-bay"] = {4, 4}, ["nuclear-reactor"] = {5, 5}, ["heat-exchanger"] = {3, 2}, ["storage-tank"] = {3, 3}, accumulator = {2, 2}}
local function size(n, d)
  local s = sizes[n] or {1, 1}
  if d == 4 or d == 12 then return s[2], s[1] end
  return s[1], s[2]
end
package.loaded.engine = {size = size}
for _, k in ipairs{"terrain", "design", "router", "hand", "tech", "mrp", "blocks", "colony"} do package.loaded[k] = {} end
package.loaded.tech.locked = function() return false end
local P = require("polar")
local Ship = require("ship")
local function key(x, y) return math.floor(x) * 4096 + math.floor(y) end
local dir = {[0] = {0, -1}, [4] = {1, 0}, [8] = {0, 1}, [12] = {-1, 0}}
local function check(nuclear)
  local ents, tiles = P.plan(nuclear)
  local deck, occ, roles = {}, {}, {}
  for x = -4, 3 do for y = -4, 3 do occ[key(x, y)] = "hub";deck[key(x, y)] = true end end
  for _, t in pairs(tiles) do deck[key(t[1], t[2])] = true end
  local turrets, panels, bays = 0, 0, 0
  for _, e in ipairs(ents) do
    local w, h = size(e.n, e.d)
    for x = e.x - w / 2, e.x + w / 2 - 1 do for y = e.y - h / 2, e.y + h / 2 - 1 do
      local k = key(x, y)
      assert(not occ[k], e.n .. " overlaps " .. tostring(occ[k]) .. " at " .. x .. "," .. y)
      assert(deck[k] or e.n == "asteroid-collector", e.n)
      occ[k] = e.n
    end end
    if e.n == "rocket-turret" then turrets = turrets + 1 end
    if e.n == "solar-panel" then panels = panels + 1 end
    if e.n == "cargo-bay" then bays = bays + 1; assert(e.x % 2 == 0 and e.y % 2 == 0, "bays keep to even tiles"); assert(occ[key(e.x - 3, e.y - 1)] == (bays == 1 and "hub" or "cargo-bay") or bays > 1 and occ[key(e.x - 1, e.y - 3)] == "cargo-bay", "a bay stands at the hub or at another bay") end
    if e.role then roles[e.role] = e end
  end
  assert(turrets == 4 and panels > 0)
  for _, e in ipairs(ents) do
    if e.n:find("inserter") then
      local d, r = dir[e.d], e.n == "long-handed-inserter" and 2 or 1
      local a = assert(occ[key(e.x + d[1] * r, e.y + d[2] * r)])
      local b = assert(occ[key(e.x - d[1] * r, e.y - d[2] * r)])
      if e.filter == "uranium-fuel-cell" then assert(a == "hub" and b == "nuclear-reactor") end
      if e.filter == "depleted-uranium-fuel-cell" then assert(a == "nuclear-reactor" and b == "hub") end
    elseif e.n == "pipe-to-ground" or e.io == "input" then
      local d = dir[e.io and e.d or (e.d + 8)%16]
      for i = 1, 11 do
        local k = key(e.x + i * d[1], e.y + i * d[2])
        assert(i <= 10 and deck[k], "buried run missing foundation")
        if occ[k] == e.n then break end
      end
    end
  end
  assert((roles.reactor ~= nil) == nuclear and bays == (nuclear and Ship.BAYS + 4 or 0))
  if nuclear then
    assert(roles.water and roles.melt and roles.feed and roles.boiler and roles.turbine0)
    local inv = {get_item_count = function() return 3200 end}
    local p = {hub = {get_inventory = function() return inv end}}
    for _, e in ipairs(ents) do e.e = {valid = true, get_inventory = function() return inv end} end
    Ship.reach = function() return 2000 end
    local tank = 400
    local r = {reactor = {burner = {remaining_burning_fuel = 1}, get_fuel_inventory = function() return inv end}, boiler = {temperature = 800},
      turbine0 = {get_fluid_count = function() return 100 end}, water = {get_fluid_count = function() return tank end}}
    assert(P.ready(p, ents, r))
    r.reactor.burner.remaining_burning_fuel = 0
    assert(not P.ready(p, ents, r), "stored heat cannot certify a fresh fuel supply")
    r.reactor.burner.remaining_burning_fuel = 1; tank = 0
    assert(not P.ready(p, ents, r), "propulsion has taken the water reserve")
  end
end
check(false);check(true)

local Config = require("config")
helpers = {json_to_table = function(arg) return arg end}
local cfg = Config.load{planets={"vulcanus","gleba","fulgora","aquilo"}}
cfg.goals = cfg.scratch.set.goals
local old = cfg.goals
local st = {cfg=cfg, study_i=#old, trips={{col={}}}}
assert(Config.research_goals(st)==old, "leave the first research path alone")
st.trips[1].col.landed = 1
local goals = Config.research_goals(st)
assert(st.study_i==#goals and Config.research_goals(st)==goals, "preserve the repeatable goal across activation")
assert(#goals==#old+6 and goals[#old]=="uranium-mining" and goals[#goals]==old[#old])
assert(goals[#goals-4]==P.STUDY[1] and goals[#goals-2]==P.STUDY[3] and goals[#goals-1]=="planet-discovery-aquilo")
local known = {[P.STUDY[1]] = {}, [P.STUDY[2]] = {}, [P.STUDY[3]] = {researched = true}}
package.loaded.engine.force = function() return {technologies = known} end
assert(not P.armed(st), "big asteroids go through launchers that fire too slowly")
known[P.STUDY[1]].researched, known[P.STUDY[2]].researched = true, true
assert(P.armed(st))
-- a game saved before those studies were among its goals
cfg.polar_study, cfg.goals, st.study_i = nil, {"a", "planet-discovery-aquilo", "z"}, 3
goals = Config.research_goals(st)
assert(#goals==6 and goals[2]==P.STUDY[1] and goals[5]=="planet-discovery-aquilo" and goals[6]=="z" and st.study_i==6 and Config.research_goals(st)==goals)
known[P.STUDY[1]].researched = false
assert(P.armed{cfg={goals={"planet-discovery-aquilo"}}}, "goals given by hand are not held up")
goals = {"x", "last"}
local damage = {name = "physical-projectile-damage-7", level = 7, prototype = {level = 7}}
assert(not Config.past_goal(damage, goals), "finish the requested level even after an interruption")
damage.level = 8
assert(Config.past_goal(damage, goals), "the next damage level cannot preempt the way to Aquilo")
assert(not Config.past_goal(damage, {"other", damage.name}), "an explicit last goal can repeat")
do   -- fewer magazines as bullets do more
  local A = Ship.AMMO
  P.tune(7); assert(P.stores[A] == 2500 and P.least[A] == 2400)
  P.tune(9); assert(P.stores[A] == 2100 and P.least[A] == 2000)
  P.tune(11); assert(P.least[A] == 1600); P.tune(0)
end
local custom = Config.load{planets={"aquilo"},goals={"custom"}}
assert(Config.research_goals{cfg=custom}==custom.goals and #custom.goals==1)
print("ok")
