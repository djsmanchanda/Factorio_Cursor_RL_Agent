-- Path: forge/mod/config.lua | Purpose: Tunable policy parameters; every value can be overridden per run by JSON.
local M = {}

M.defaults = {
  -- cadence (ticks)
  plan_every = 30, report_every = 1800,
  -- stop conditions
  max_ticks = 400000, stop_at = "mp4",
  research = "mining-productivity-3",   -- its fourth completed level is mining productivity 4
  packs = {"automation-science-pack", "logistic-science-pack", "chemical-science-pack", "production-science-pack"},
  robot_mw = 2.5, power_margin = 0.85, power_ceiling = 1.1,  -- robots' allowance; queue steam once planned load passes this share of supply
  -- planning
  window_units = 30,      -- how many queued units are funded in parallel
  batch_seconds = 10,     -- target length of one mall batch
  stuck_ticks = 2400,
  min_batch = {["iron-gear-wheel"] = 5, ["copper-cable"] = 6, ["electronic-circuit"] = 5, pipe = 10, ["iron-stick"] = 10, ["advanced-circuit"] = 2},
  cap = {["iron-gear-wheel"] = 60, ["electronic-circuit"] = 60, ["plastic-bar"] = 400, ["advanced-circuit"] = 200, sulfur = 100, ["productivity-module"] = 10, ["electric-furnace"] = 10, inserter = 40, pipe = 60, ["iron-stick"] = 60},  -- network stock at which dedicated lines pause
  -- build order: cumulative capacity targets, met strictly in order for funding priority
  order = {
    {"iron", 3}, {"copper", 1}, {"gear", 1}, {"craft", 3}, {"iron", 6}, {"circuit", 1}, {"copper", 2}, {"iron", 8},
    {"steel", 3}, {"brick", 1}, {"coal", 1}, {"copper", 4}, {"steel", 4},
    {"oil", 1}, {"plastic", 1}, {"advanced", 1},
    {"iron", 10}, {"plastic", 2}, {"copper", 6}, {"craft", 7}, {"copper", 8}, {"advanced", 3}, {"steel", 8}, {"iron", 12}, {"stone", 1},
    {"copper", 12}, {"circuit", 3}, {"sulfur", 1}, {"refinery", 2}, {"steel", 12}, {"lab", 2}, {"red", 1}, {"green", 1}, {"stick", 1}, {"pipe", 1}, {"inserter", 1},
    {"blue", 2}, {"module", 1}, {"purple", 1}, {"iron", 16}, {"brick", 2}, {"furnace", 1},
    {"advanced", 8}, {"circuit", 5}, {"steel", 20}, {"copper", 16}, {"lab", 6}, {"red", 2}, {"green", 3}, {"blue", 5}, {"purple", 3}, {"module", 2}, {"refinery", 3},
  },
}

function M.load(arg)
  local cfg = {}
  for k, v in pairs(M.defaults) do cfg[k] = v end
  if arg and arg ~= "" then
    local over = helpers.json_to_table(arg)
    if type(over) ~= "table" then error("forge: configuration is not a JSON object") end
    for k, v in pairs(over) do cfg[k] = v end
  end
  return cfg
end

return M
