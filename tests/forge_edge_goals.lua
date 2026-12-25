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
g, at = goals({planets = all}, true)
assert(not at[EDGE])
g, at = goals({planets = {"vulcanus", "gleba"}, edge = true}, true)
assert(not at[EDGE], "without Aquilo there are no packs for it")
-- With goals of its own a campaign keeps their order; what it leaves out is added.
g, at = goals({planets = all, edge = true, goals = {"planet-discovery-aquilo", "mining-productivity-3"}}, true)
assert(at[EDGE] == 2 and #g == 3)
print("edge goals: ok")
