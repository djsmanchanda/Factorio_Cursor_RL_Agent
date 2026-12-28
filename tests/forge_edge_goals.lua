-- Path: tests/forge_edge_goals.lua | Purpose: With `edge` the last technology follows Aquilo, before the endless goal, and nothing changes without it.
package.path = "./?.lua;" .. package.path
helpers = {json_to_table = function(arg) return arg end}
local Config = require("config")
local EDGE = "stellar-discovery-solar-system-edge"
local function goals(over, landed)
  local cfg = Config.load(over)
  if not over.goals then cfg.goals = cfg.scratch.set.goals end
  local st = {cfg = cfg, study_i = #cfg.goals, trips = {{col = landed and {landed = 1} or {}}}}
  local g = Config.research_goals(st)
  local at = {}
  for i, n in ipairs(g) do assert(not at[n], n .. " twice"); at[n] = i end
  return g, at, st
end
local all = {"vulcanus", "gleba", "fulgora", "aquilo"}
local g, at = goals({planets = all, edge = true}, false)
assert(not at[EDGE], "the first journey keeps its research")
local st
g, at, st = goals({planets = all, edge = true}, true)
assert(at[EDGE] == #g - 1 and at["planet-discovery-aquilo"] < at[EDGE], "the edge comes last, before the endless goal")
assert(st.study_i == #g)
assert(Config.research_goals(st) == g, "added once")
-- Bullets take the place of the endless goal once Aquilo is found, up to their level, and are no goal of their own meanwhile.
do
  local B = Config.BULLETS
  local tech = {[B] = {name = B, level = 8, prototype = {level = 7}}, ["planet-discovery-aquilo"] = {researched = false}}
  local list = {"a", B, "b", "mining-productivity-3"}
  local s = {cfg = {bullet_level = 9}}
  assert(Config.bullets(s, list, tech) == list, "not before")
  tech["planet-discovery-aquilo"].researched = true
  local l = Config.bullets(s, list, tech)
  assert(table.concat(l, ",") == "a,b," .. B and Config.bullets(s, list, tech) == l and not Config.past_goal(tech[B], l))
  assert(Config.past_goal({name = "mining-productivity-3", level = 6, prototype = {level = 3}}, l), "what was begun waits")
  tech[B].level = 10; assert(Config.bullets(s, list, tech) == list, "then the endless goal again")
  tech[B].level = 7; assert(Config.bullets(s, list, tech) == list, "the first level is a goal like others")
end
g, at = goals({planets = all}, true)
assert(not at[EDGE])
g, at = goals({planets = {"vulcanus", "gleba"}, edge = true}, true)
assert(not at[EDGE], "without Aquilo there are no packs for it")
-- With goals of its own a campaign keeps their order; what it leaves out is added.
g, at = goals({planets = all, edge = true, goals = {"planet-discovery-aquilo", "mining-productivity-3"}}, true)
assert(at[EDGE] == #g - 1 and at["planet-discovery-aquilo"] == 1)
for _, name in ipairs{"automation-3", "inserter-capacity-bonus-2", "weapon-shooting-speed-6", "stronger-explosives-5"} do
  assert(at[name] and at[name] < at[EDGE], name .. " before the last journey")
end
g, at = goals({planets = all, edge = true, goals = {"weapon-shooting-speed-6", "mining-productivity-3"}}, true)
assert(at["weapon-shooting-speed-6"] == 1 and at[EDGE] == #g - 1)
-- The labs look for the planets in the order of the itinerary: on the way to the first one, among the goals and among the extras.
local function find(l, w) for i, n in ipairs(l) do if n == "planet-discovery-" .. w then return i end end end
local function order(planets, extra)
  local over = {planets = planets}; for k, v in pairs(extra or {}) do over[k] = v end
  local cfg = Config.load(over)
  return cfg.scratch.path, cfg.scratch.set.goals, cfg.scratch.set.extras, cfg
end
local path, first, more = order(all)
assert(find(path, "vulcanus") and find(first, "vulcanus") < find(first, "gleba") and find(more, "fulgora"), "as before")
path, first, more = order({"vulcanus", "fulgora", "gleba", "aquilo"})
assert(find(path, "vulcanus") and find(first, "vulcanus") < find(first, "fulgora") and find(more, "gleba") and not find(first, "gleba"))
path, first, more = order({"fulgora", "vulcanus"})
assert(find(path, "fulgora") and not find(path, "vulcanus") and find(first, "fulgora") < find(first, "vulcanus") and find(more, "gleba"))
path, first = order(all); assert(find(path, "vulcanus") and find(first, "gleba"), "the defaults are left alone")
local _, _, _, own = order({"fulgora"}, {goals = {"planet-discovery-gleba", "mining-productivity-3"}})
assert(own.goals[1] == "planet-discovery-gleba", "goals of its own stay")
local _, partial, extras = order({"fulgora"}, {scratch = {set = {platforms = 2}}})
assert(partial == nil and extras == nil, "a partial scratch override must not erase inherited goals or extras")
print("edge goals: ok")
