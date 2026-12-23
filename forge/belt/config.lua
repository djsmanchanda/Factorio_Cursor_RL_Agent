-- Path: forge/belt/config.lua | Purpose: Settings of the belt factory; every value can be overridden per run by JSON.
local M = {}
M.defaults = {
  plan_every = 30, report_every = 1800,
  max_ticks = 400000, stop_at = "mp4",
  speed = nil,                             -- game speed to set at the start, for watching: /forge {"speed": 10}
  research = "mining-productivity-3",      -- its fourth completed level is mining productivity 4
  -- research in this order, each as soon as its packs are made; the last one fills the time and repeats
  goals = {"mining-productivity-3", "mining-productivity-3"},
  forget = {},                             -- test aid: technologies to research again
  rate = 0.7,                              -- packs of each colour per second the factory is drawn for
  machine = "assembling-machine-2", mall_machine = "assembling-machine-2",
  row_cells = 18,                          -- longest assembly row
  lanes = 19,                              -- widest bus, in lanes
  spine = 165,                             -- clear length the bus must find
  lane_cap = 14.2, fan = 3,                -- items a second on one supply lane, and how many zones one lane may feed
  -- smoothed allowance for the mall, items a second: mostly precursors, nothing for science
  mall = {["iron-plate"] = 3, ["copper-plate"] = 1, ["steel-plate"] = 1, ["stone-brick"] = 0.5, stone = 0.2, ["iron-gear-wheel"] = 1, ["electronic-circuit"] = 1, ["advanced-circuit"] = 0.5, ["electric-furnace"] = 0.12, ["plastic-bar"] = 0.2},
  steel_line = 2.0,                        -- steel a second from one supply line
  longest_run = 300,                       -- belts an extra supply line may need; longer ones wait until science needs them
  red_hops = true,                         -- runs may dive under wider obstacles with red underground belts (7 tiles, yellow 5)
  by_need = false,                         -- hand long ore strips to the hungriest lines first
  parts = {belt = 1, inserter = 1}, parts_rate = {belt = 3, inserter = 1.5},  -- machines and output of the construction-part areas
  boot = {2, 1, 2},                        -- robot-fed opening: iron crosses, copper crosses, steel cells
  depots = true, depot_from = 60, depot_ahead = 40,  -- buffer chests beside roboports farther than this from the mall, stocked for the pieces in line
  tap_slots = 3,                           -- the first closed slot of a tap's chest: a product may fill the two before it
  -- the mall starts a piece only when everything for it lies ready, so a chest must hold the largest order: a silo takes 200 of each
  tap_hold = {["electric-engine-unit"] = 7, ["processing-unit"] = 5, ["low-density-structure"] = 4},
  steam_blocks = 5, steam_modules = 5,     -- a module is 7.2 MW
  window_units = 24,                       -- queued pieces funded at once
  pull_at = 0.25,                          -- share of an idle mall waiting for one material before its area is pulled forward
  duty = 0.6, duty_late = 0.48,            -- share of its nameplate power the factory draws: at the start, and measured once everything runs
  power_ceiling = 0.85, power_margin = 1.2,
  -- The build after the robot-fed opening, in the order it is paid for. tap: open a line for the mall at so many items a second;
  -- more: widen it; zone: an area for construction parts; retire: take that metal's robot cells down; mall: machine slots; science: share of the full rate.
  -- The kit holds only 50 furnaces, so brick, plastic and steel come before anything that needs more of them.
  order = {
    {"tap", "iron-plate", 2.4}, {"more", "iron-plate", 2.4}, {"tap", "copper-plate", 1.2}, {"retire", "copper-plate"}, {"tap", "steel-plate", 0.75}, {"retire", "steel-plate"},
    {"more", "iron-plate", 4.8}, {"tap", "stone-brick", 0.5}, {"retire", "iron-plate"}, {"mall", 10, 15}, {"tap", "iron-gear-wheel"}, {"zone", "belt"}, {"more", "steel-plate", 0.25},
    {"tap", "plastic-bar"}, {"tap", "electronic-circuit", 1}, {"tap", "advanced-circuit", 0.5}, {"more", "steel-plate", 1.5}, {"mall", 16, 21}, {"mall", 22, 29},
    {"more", "iron-plate", 4}, {"tap", "stone"}, {"science", 0.25}, {"science", 0.25}, {"science", 0.25}, {"science", 0.25},
  },
  -- Upgrades once everything stands: the area that never rests while the labs go hungry gets better parts, one step at a time.
  upgrade = true, target = 1.0,            -- until the labs use so many packs of every colour a second; labs are drawn for it
  grow_every = 1800, grow_busy = 0.85, grow_blend = 0.3, grow_steps = 2,
  refill = true,                           -- draw fresh mining strips when a third of a line's drills stand on bare ground
  -- The second bus: military and utility science. Drawn with the first, built once `campus_from` is reached.
  campus = false, campus_from = "mp4", campus_target = 0.25,
  campus_rate = {["military-science-pack"] = 0.25, ["utility-science-pack"] = 0.25},
  campus_mall = {["processing-unit"] = 0.15, ["low-density-structure"] = 0.1, ["electric-engine-unit"] = 0.15, ["steel-plate"] = 2.5},
  space = false, silo_rate = 0.15,         -- rocket silo, platform and space science; rocket parts a second the silo is fed for
  panels = 2,                              -- rows of four solar panels on the platform
  campus_lanes = 19, campus_spine = 150,
  burn_modules = 4,                        -- steam modules on surplus solid fuel, so that no refinery ever stops on a full belt
  kit = nil,                               -- what the starting chest holds, {item = count}; nil leaves it as the save has it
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
