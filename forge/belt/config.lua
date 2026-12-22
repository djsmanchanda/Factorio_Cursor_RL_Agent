-- Path: forge/belt/config.lua | Purpose: Settings of the belt factory; every value can be overridden per run by JSON.
local M = {}
M.defaults = {
  plan_every = 30, report_every = 1800,
  max_ticks = 400000, stop_at = "mp4",
  speed = nil,                             -- game speed to set at the start, for watching: /forge {"speed": 10}
  research = "mining-productivity-3",      -- its fourth completed level is mining productivity 4
  rate = 1.0,                              -- science packs of each colour per second the factory is drawn for
  machine = "assembling-machine-2", mall_machine = "assembling-machine-2",
  row_cells = 18,                          -- longest assembly row
  lanes = 19,                              -- widest bus, in lanes
  spine = 165,                             -- clear length the bus must find
  lane_cap = 14.2, fan = 3,                -- items a second on one supply lane, and how many zones one lane may feed
  -- smoothed allowance for the mall, items a second: mostly precursors, nothing for science
  mall = {["iron-plate"] = 3, ["copper-plate"] = 1, ["steel-plate"] = 1, ["stone-brick"] = 0.5, stone = 0.2, ["iron-gear-wheel"] = 1, ["electronic-circuit"] = 1, ["advanced-circuit"] = 0.5, ["electric-furnace"] = 0.12, ["plastic-bar"] = 0.2},
  steel_line = 2.0,                        -- steel a second from one supply line
  by_need = false,                         -- hand long ore strips to the hungriest lines first
  parts = {belt = 1, inserter = 1}, parts_rate = {belt = 3, inserter = 1.5},  -- machines and output of the construction-part areas
  boot = {2, 1, 2},                        -- robot-fed opening: iron crosses, copper crosses, steel cells
  depots = true, depot_from = 60, depot_ahead = 40,  -- buffer chests beside roboports farther than this from the mall, stocked for the pieces in line
  tap_slots = 3,                           -- chest slots a product may fill for the mall
  steam_blocks = 3, steam_modules = 5,     -- a module is 7.2 MW
  window_units = 24,                       -- queued pieces funded at once
  pull_at = 0.25,                          -- share of an idle mall waiting for one material before its area is pulled forward
  duty = 0.6,                              -- measured: at full tilt the factory draws about this share of its nameplate power
  power_ceiling = 0.85, power_margin = 1.0,
  -- The build after the robot-fed opening, in the order it is paid for. tap: open a line for the mall at so many items a second;
  -- more: widen it; zone: an area for construction parts; retire: take that metal's robot cells down; mall: machine slots; science: share of the full rate.
  -- The kit holds only 50 furnaces, so brick, plastic and steel come before anything that needs more of them.
  order = {
    {"tap", "iron-plate", 2.4}, {"more", "iron-plate", 2.4}, {"tap", "copper-plate", 1.2}, {"retire", "copper-plate"}, {"tap", "steel-plate", 0.75}, {"retire", "steel-plate"},
    {"more", "iron-plate", 4.8}, {"tap", "stone-brick", 0.5}, {"retire", "iron-plate"}, {"mall", 10, 15}, {"tap", "iron-gear-wheel"}, {"zone", "belt"}, {"more", "steel-plate", 0.25},
    {"tap", "plastic-bar"}, {"tap", "electronic-circuit", 1}, {"tap", "advanced-circuit", 0.5}, {"more", "steel-plate", 1.5}, {"mall", 16, 21}, {"mall", 22, 29},
    {"more", "iron-plate", 4}, {"tap", "stone"}, {"science", 0.25}, {"science", 0.25}, {"science", 0.25}, {"science", 0.25},
  },
  -- mall planning
  batch_seconds = 10, stuck_ticks = 2400, buffer_seconds = 40,
  min_batch = {["iron-gear-wheel"] = 5, ["copper-cable"] = 6, ["electronic-circuit"] = 5, pipe = 10, ["iron-stick"] = 10, ["advanced-circuit"] = 2, ["transport-belt"] = 10},
  tap_rate = 3,                            -- items per second a tap is trusted for before the mall makes its own
  cap = {}, defer = {}, packs = {},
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
