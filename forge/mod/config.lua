-- Path: forge/mod/config.lua | Purpose: Tunable policy parameters; every value can be overridden per run by JSON.
local Policy = require("policy")
local M = {}

M.defaults = {
  -- cadence (ticks)
  plan_every = 30, report_every = 1800,
  -- stop conditions
  max_ticks = 400000, stop_at = "mp4", continuous = false,
  research = "mining-productivity-3",   -- its fourth completed level is mining productivity 4
  packs = {"automation-science-pack", "logistic-science-pack", "chemical-science-pack", "production-science-pack"},
  power_cells = 12,       -- self-fed power cells whose ground is reserved at the start
  steam_blocks = 2,       -- belt-fed twelve-boiler blocks reserved for when those run out
  power_radius = 200,     -- how far from the hub coal-fed power may stand
  frame_cost = 40,        -- tiles of detour worth one new roboport frame
  robot_mw = 2.5, power_margin = 0.85, power_ceiling = 1.1,  -- robots' allowance; queue steam once planned load passes this share of supply
  -- planning
  window_units = 30,      -- how many queued units are funded in parallel
  batch_seconds = 10,     -- target length of one mall batch
  buffer_seconds = 40,    -- standing ingredient buffer of dedicated machines
  stuck_ticks = 2400,
  gates = false,          -- off: roughly halves science in long worlds. Would stop drills by logistic condition once the network holds this much of their product
  gate = {["iron-plate"] = 4000, ["copper-plate"] = 4000, ["steel-plate"] = 3000, ["stone-brick"] = 1500, stone = 1000, coal = 2000, ["iron-ore"] = 500},
  min_batch = {["iron-gear-wheel"] = 5, ["copper-cable"] = 6, ["electronic-circuit"] = 5, pipe = 10, ["iron-stick"] = 10, ["advanced-circuit"] = 2},
  cap = {["iron-gear-wheel"] = 60, ["electronic-circuit"] = 60, ["plastic-bar"] = 400, ["advanced-circuit"] = 200, sulfur = 100, ["processing-unit"] = 60, ["electric-engine-unit"] = 20, concrete = 100, ["rocket-fuel"] = 20, ["low-density-structure"] = 20, ["solid-fuel"] = 60, ["engine-unit"] = 20, ["productivity-module"] = 10, ["electric-furnace"] = 10, inserter = 40, pipe = 60, ["iron-stick"] = 60},  -- network stock at which dedicated lines pause
  -- packs that wait while the factory is still growing towards invest_rung
  defer = {["production-science-pack"] = true, ["chemical-science-pack"] = true, ["productivity-module"] = true, ["automation-science-pack"] = true, ["logistic-science-pack"] = true},
  invest_rung = 0.16, invest_ticks = 120000, growth_share = 0.3, grow_until = 250000,
  mods = true, mods_rung = 0.16,   -- productivity modules in labs, packs and circuits once this rung is under way
  keep_basic = 1,         -- basic refineries left running after the changeover to advanced oil
  crude_per_jack = 25,    -- sustained yield planned per well; fields deplete
  hold_subs = 12, hold_ports = 8,  -- kit kept back for the road to advanced circuits
  steel_halves = 2,       -- nearest halves of iron ore kept for steel
  band_halves = 3,        -- advanced-circuit halves on the belt band; 0 turns the band off
  -- after mining productivity 4: parts for one silo and one rocket
  rocket_order = {{"works", 1}, {"ore", 1}, {"engine", 2}, {"lds", 3}, {"circuit", 6}, {"sulfur", 1}, {"silo", 1}},
  -- after the opening: science rate rungs (packs per second of each colour), built upstream first
  ladder = {0.08, 0.16, 0.25, 0.35, 0.5},
  flow = {"iron", "copper", "steel", "brick", "stone", "coal", "jack", "refinery", "sulfur", "plastic", "gear", "pipe", "stick", "circuit", "advanced", "inserter", "furnace", "module",
    "lab", "red", "green", "blue", "purple"},
  boost = {iron = 1.2, copper = 1.2, circuit = 1.2, advanced = 1.2, gear = 1.5},
  machine_late = "assembling-machine-2",
  -- build order: cumulative capacity targets, met strictly in order for funding priority
  order = {
    {"iron", 3}, {"copper", 1}, {"gear", 1}, {"craft", 3}, {"iron", 6}, {"circuit", 1}, {"copper", 2}, {"iron", 8},
    {"steel", 3}, {"brick", 1}, {"coal", 1}, {"copper", 4}, {"steel", 4},
    {"oil", 1}, {"plastic", 1}, {"advanced", 1},
    {"iron", 10}, {"plastic", 2}, {"circuit", 3}, {"copper", 6}, {"craft", 7}, {"gear", 2}, {"advanced", 3}, {"steel", 6}, {"band", 1}, {"steel", 8}, {"iron", 12}, {"stone", 1}, {"band", 2}, {"band", 3},
  },
}

-- Lowest to highest: general defaults, the evolved policy for a known map, the caller's own values.
function M.load(arg, seed)
  local cfg = {}
  for k, v in pairs(M.defaults) do cfg[k] = v end
  if seed == Policy.seed then for k, v in pairs(helpers.json_to_table(Policy.values)) do cfg[k] = v end end
  if arg and arg ~= "" then
    local over = helpers.json_to_table(arg)
    if type(over) ~= "table" then error("forge: configuration is not a JSON object") end
    for k, v in pairs(over) do cfg[k] = v end
  end
  if cfg.continuous then
    if cfg.rocket_only then error("continuous and rocket_only are incompatible") end
    cfg.stop_at = "time_only"
  end
  return cfg
end

return M
