-- Path: forge/belt/config.lua | Purpose: Settings of the belt factory; every value can be overridden per run by JSON.
local M = {}
M.defaults = {
  plan_every = 30, report_every = 1800,
  industrial_exports = nil,               -- polar cargo from the inner planets before the refit: by itself with Aquilo in `planets`, true or false decides (exports.lua)
  trace_ticks = false,                     -- opt-in state changes every tick in ticks.tsv (forge/README.md)
  biolabs = false,                        -- capture a nest and move research into beaconed biolabs, in the gap behind the discovery of Aquilo (BIOLABS.md)
  biolabs_early = true,                   -- the same before it, as soon as Gleba's packs are in the labs and the engineer is home
  biolabs_count = 6,                      -- labs in the row
  biolabs_keep = true,                    -- the four tiles beside the lab rows stay free for them when the second bus is drawn
  biolabs_strip = false,                  -- ground for them kept free behind every lab row when the factory is drawn
  max_ticks = 400000, stop_at = "mp4",
  clock = nil,                             -- where the machine's time goes, into the log of the game
  speed = nil,                             -- game speed to set at the start, for watching: /forge {"speed": 10}
  research = "mining-productivity-3",      -- its fourth completed level is mining productivity 4
  -- research in this order, each as soon as its packs are made; the last one fills the time and repeats
  goals = {"mining-productivity-3", "mining-productivity-3"},
  forget = {},                             -- test aid: technologies to research again
  -- "scratch": a new game. The test base goes with its robots, power, chest and research; one engineer starts with what the game gives and does
  -- by hand what no machine does yet. "base": the playground's base, with whatever `known` and `kit` leave of it.
  start = "scratch",
  scratch = {
    items = {["iron-plate"] = 8, wood = 1, ["stone-furnace"] = 1, ["burner-mining-drill"] = 1},
    build = 6,                             -- ticks between two things put down by hand
    round = 60,                            -- seconds of work a machine is given at a time: the engineer comes by about this often
    open = 12, window = {6, 16},           -- pieces open at once, and how far ahead parts are made: for the first base, and after it
    bulk = 80,                             -- pieces open at once when their parts lie about in plenty
    outside = 40,                          -- of those where no robot comes, as many as take a place from the others (nil: all of them)
    wood = 18,                             -- so many steps of the order stand on wooden poles
    ease = 1,                              -- so many steps more at once while there is enough of everything
    strict = true, rest = 12,              -- the next step begins when no more than so many pieces of this one are missing
    fires = true,                          -- stone furnaces get their coal by belt, from the line to the first boilers; false: the engineer carries it
    focus = true,                          -- until there are robots: one step of the order after the other, never two at a time
    spill = 1800,                          -- when nothing of it could be started for so long, whatever lies ready for later steps
    look = 60,                             -- pieces beyond the window an idle mall already makes parts for
    trip = 40, keen = 6,                   -- parts that make a building trip worth it, and how much more it then counts than small errands
    workshop = true,                       -- parts of the first robots from a small hand-fed plant, as soon as blue science runs
    ring = true,                           -- a belt loop past every machine of the mall brings what most parts are made of (ring.lua); false: all of it is carried
    haul = 250,                            -- the same for places far away: more than a part for every tile of the way, up to this many
    packs = 40,                            -- science packs in the works at once for the first labs
    boilers = 2, labs = 8, camp = 60, robots = {first = 20, early = 80}, fly = {"construction-robotics", "logistic-robotics"},
    lift = {"research-speed-3"},  -- fallback when blue science runs and nothing on the main path can start
    first = {"electric-mining-drill", "automation", "logistics"},  -- in this order, before the cheapest one
    -- what the labs study first, with all it takes: whatever can start comes in this order. Lab speed fills the wait for the first blue pack
    path = {"automation-2", "fast-inserter", "oil-processing", "electric-energy-distribution-1", "plastics", "sulfur-processing", "chemical-science-pack",
      -- (electric furnaces before robots: two hundred fires take more of the engineer's time than the first twenty robots give back)
      "advanced-material-processing-2", "construction-robotics",
      -- (walking is three quarters of the engineer's day, and the exoskeleton makes it a third faster. Behind the silo it came four hundred thousand ticks later)
      "battery-equipment", "exoskeleton-equipment",
      "research-speed-1", "research-speed-2", "rocket-silo",
      -- (ten red packs, and the freighter does not leave without turrets. Behind the white and military packs they came up to a hundred and seventy thousand ticks after its hub)
      "gun-turret", "inserter-capacity-bonus-2", "solar-energy", "speed-module", "worker-robots-speed-1", "worker-robots-speed-2",
      -- (the freighter takes accumulators: red and green packs only, and they are there before its parts are ordered)
      "electric-energy-accumulators",
      -- (the slowest pack first: what waits for it gets all of it, and the time in between is for the white ones)
      "physical-projectile-damage-4", "space-platform-thruster", "planet-discovery-vulcanus", "logistic-system",
      -- (four of them in the silo: every rocket stands there a fifth less long. Red, green and blue packs, and it came five hundred thousand ticks after the first load for a colony)
      "speed-module-2"},
    learn = {"advanced-material-processing", "fast-inserter"},  -- what the first labs study beyond what the build waits for
    -- coal for the engineer, as a hundred furnaces burn two pieces a second; gears are what everything built by hand takes
    mall_also = {coal = 2, ["iron-gear-wheel"] = 2},
    -- the first base, in the order it is put up
    order = {
      {"cell", "iron-ore"}, {"cell", "coal"}, {"smithy", 2}, {"cell", "iron-ore"}, {"cell", "stone"}, {"cell", "iron-ore", 2}, {"cell", "coal"}, {"cell", "coal"},
      {"cell", "copper-ore"}, {"cell", "iron-ore"}, {"store"}, {"cell", "coal"}, {"plant", 1}, {"labs", 2}, {"cell", "copper-ore"}, {"cell", "iron-ore", 2}, {"mall", 2},
      {"cell", "coal", 2, true}, {"cell", "iron-ore", 4}, {"cell", "copper-ore"}, {"mall", 4}, {"cell", "iron-ore", 2}},
    -- a new game plays on by itself: second bus as soon as the first one stands, robots, rocket and white science
    -- (belts lie about by the thousand before science asks for its next supply line: five hundred of them are no reason to do without it. Of the five steel lines
    -- that purple science would like only two are drawn: it comes last, and the others would take the ground and the ore of the second bus)
    set = {rate = 0.65, joint = true, longest_run = 600, steel_lines = 2, parts = {belt = 3, kit = 1}, parts_rate = {belt = 1.8}, feed = true, duty = 0.5, power_margin = 1.6, depots = false, campus = true, campus_from = "research", space = true, silo_rate = 0.5, silos = 1, fulgora_scale = true, export_kit = true,
      campus_rate = {["military-science-pack"] = 0.5, ["utility-science-pack"] = 0.45}, bots = {strain = 0.45, step = 25, most = 600},
      climb = {per = 1 / 60, most = 3}, solar = {away = 200, share = 0.5, most = 40},
      planets = {"vulcanus", "gleba"}, platforms = 4,
      goals = {"physical-projectile-damage-5", "electric-energy-distribution-2", "electric-energy-accumulators", "weapon-shooting-speed-2", "repair-pack", "logistic-system", "planet-discovery-vulcanus", "planet-discovery-gleba", "physical-projectile-damage-6", "tree-seeding", "asteroid-reprocessing",
        "carbon-fiber", "physical-projectile-damage-7", "mining-productivity-3"},
      quick = {"advanced-material-processing"},
      extras = {"research-speed-1", "research-speed-2", "construction-robotics", "logistic-robotics", "worker-robots-speed-1", "worker-robots-storage-1", "worker-robots-speed-2", "research-speed-3",
        "research-speed-4", "mining-productivity-1", "mining-productivity-2", "speed-module", "logistics-2", "worker-robots-storage-2", "worker-robots-speed-3", "effect-transmission", "automation-3", "research-speed-5", "worker-robots-speed-4", "speed-module-2",
        -- (what still helps when all of the above waits for purple packs: pockets, arms, the ship's guns, the next planet)
        "toolbelt", "inserter-capacity-bonus-3", "weapon-shooting-speed-3", "military-3", "planet-discovery-fulgora", "productivity-module-2"}},
  },
  -- What is researched at the start: nil keeps the save's state. Otherwise every technology that costs a pack beyond the level is forgotten
  -- together with its bonus: "yellow", "purple", "blue", "green" (each with the packs before it), "red" or "none". The build then says what to study.
  known = nil, known_also = {},            -- `known_also`: exceptions that stay known
  -- `quick` counts as part of the build: robots set its pace. `extras` are studied when nothing the build waits for and no goal can be.
  quick = {"worker-robots-speed-1", "worker-robots-speed-2", "worker-robots-storage-1"},
  extras = {"research-speed-1", "research-speed-2", "research-speed-3", "mining-productivity-1", "research-speed-4", "mining-productivity-2", "speed-module", "logistics-2", "worker-robots-storage-2",
    "research-speed-5", "worker-robots-speed-3", "worker-robots-speed-4"},
  -- what changes when robots have yet to be improved: they place about one belt a second, and cannot carry off what a second iron cluster piles
  -- up. Machines wait for deliveries most of the time, so power is planned for a smaller share of what they could draw.
  slow = {rate = 0.65, open_mall = 8, parts_rate = {belt = 1.5, inserter = 0.75}, boot = {1, 1, 1}, duty = 0.35, power_margin = 2.0},
  ahead = 1,                               -- steps of the order robots may build beyond the first piece that waits for the labs
  lab_speed = 1.4,                         -- lab rows are drawn for at least this bonus: it comes with the first extras
  rate = 0.7,                              -- packs of each colour per second the factory is drawn for
  shares = {1, 0.75, 0.55, 0.4, 0.25},     -- ground that does not carry the full factory gets this share of it, the largest that fits
  wide = 576,                              -- half size of the square searched for ore when the usual 384 tiles do not hold enough
  machine = "assembling-machine-2", mall_machine = "assembling-machine-2",
  row_cells = 18,                          -- longest assembly row
  lanes = 19,                              -- widest bus, in lanes
  spine = 165,                             -- clear length the bus must find
  mall_at = 1 / 3,                         -- where the mall stands between the start (0) and the bus (1)
  feed = nil,                              -- plates reach the mall by belt instead of from the smelter's chest; nil: only when robots are slow
  lane_cap = 14.2, fan = 3,                -- items a second on one supply lane, and how many zones one lane may feed
  -- smoothed allowance for the mall, items a second: mostly precursors, nothing for science
  -- (copper: the loop turns three plates a second into cable. With one, on two of five maps nothing was left for it behind the red circuits)
  mall = {["iron-plate"] = 3, ["copper-plate"] = 3, ["steel-plate"] = 1, ["stone-brick"] = 0.5, stone = 0.2, ["iron-gear-wheel"] = 1, ["electronic-circuit"] = 1, ["advanced-circuit"] = 0.5, ["electric-furnace"] = 0.12, ["plastic-bar"] = 0.2},
  steel_line = 2.0,                        -- steel a second from one supply line
  longest_run = 300,                       -- belts an extra supply line may need; longer ones wait until science needs them
  red_hops = true,                         -- runs may dive under wider obstacles with red underground belts (7 tiles, yellow 5)
  by_need = false,                         -- hand long ore strips to the hungriest lines first
  parts = {belt = 1, inserter = 1}, parts_rate = {belt = 3, inserter = 1.5},  -- machines and output of the construction-part areas
  open_mall = 10,                          -- mall machines that stand before the first belt line
  boot = {2, 1, 2},                        -- robot-fed opening: iron crosses, copper crosses, steel cells
  crew = 14,                               -- pieces open at once while slow robots are all out
  drain = 7200,                            -- how long the mall may drink from the chest of a robot-fed cell before robots carry the rest away
  depots = true, depot_from = 60, depot_ahead = 40,  -- buffer chests beside roboports farther than this from the mall, stocked for the pieces in line
  tap_slots = 3,                           -- the first closed slot of a tap's chest: a product may fill the two before it
  -- the mall starts a piece only when everything for it lies ready, so a chest must hold the largest order: a silo takes 200 of each
  tap_hold = {["electric-engine-unit"] = 9, ["processing-unit"] = 5, ["low-density-structure"] = 7, ["rocket-fuel"] = 21},
  steam_blocks = 5, steam_modules = 5,     -- a module is 7.2 MW
  window_units = 24,                       -- queued pieces funded at once
  pull_at = 0.25,                          -- share of an idle mall waiting for one material before its area is pulled forward
  duty = 0.6, duty_late = 0.48,            -- share of its nameplate power the factory draws: at the start, and measured once everything runs
  power_ceiling = 0.85, power_margin = 1.2,
  -- The build after the robot-fed opening, in the order it is paid for. tap: open a line for the mall at so many items a second;
  -- more: widen it; zone: an area for construction parts; retire: take that metal's robot cells down; mall: machine slots; science: share of the full rate.
  -- The kit holds only 50 furnaces, so brick, plastic and steel come before anything that needs more of them.
  -- `full` is the quicker one and needs a well-filled starting chest. `lean` opens the road to advanced circuits first, as narrow as it goes:
  -- furnaces, roboports and logistic chests cannot be made before those flow. `order = nil` picks by what the chest holds.
  order = nil, order_full = {["electric-furnace"] = 45, ["passive-provider-chest"] = 14, roboport = 16},
  orders = {
    full = {
      {"tap", "iron-plate", 2.4}, {"more", "iron-plate", 2.4}, {"tap", "copper-plate", 1.2}, {"retire", "copper-plate"}, {"tap", "steel-plate", 0.75}, {"retire", "steel-plate"},
      {"more", "iron-plate", 4.8}, {"tap", "stone-brick", 0.5}, {"retire", "iron-plate"}, {"mall", 10, 15}, {"tap", "iron-gear-wheel"}, {"zone", "belt"}, {"more", "steel-plate", 0.25},
      {"tap", "plastic-bar"}, {"tap", "electronic-circuit", 1}, {"tap", "advanced-circuit", 0.5}, {"more", "steel-plate", 1.5}, {"mall", 16, 21}, {"mall", 22, 29},
      {"more", "iron-plate", 4}, {"tap", "stone"}, {"science", 0.25}, {"science", 0.25}, {"science", 0.25}, {"science", 0.25},
    },
    -- `climb` is for starts that have yet to learn how furnaces, roboports and logistic chests are made: science comes colour by colour, so that the
    -- labs earn what the next step needs, and every kind of smelter gets its first four furnaces before any of them gets more.
    climb = {
      {"tap", "iron-plate", 2.4}, {"retire", "iron-plate"}, {"tap", "copper-plate", 1.2}, {"retire", "copper-plate"}, {"tap", "iron-gear-wheel", 0.5}, {"zone", "belt"}, {"tap", "electronic-circuit", 0.4}, {"science", 0.5, "rg"},
      {"tap", "steel-plate", 0.25}, {"retire", "steel-plate"}, {"tap", "stone-brick", 0.3}, {"tap", "plastic-bar", 0.2}, {"tap", "advanced-circuit", 0.2},
      {"science", 0.5, "b"}, {"more", "iron-plate", 2.4}, {"mall", 8, 13}, {"science", 0.5, "rg"}, {"more", "steel-plate", 0.75}, {"more", "iron-plate", 4.8}, {"mall", 14, 21},
      {"science", 0.5, "p"}, {"science", 0.5, "b"}, {"science", 0.5, "p"}, {"mall", 22, 29}, {"tap", "stone"},
    },
    -- `handmade`: a new game behind a first base built by hand, one step after the other. Belts and inserters get their own areas first, as two thirds of
    -- all pieces are belts; steel comes between the halves of the first science area, and coal before the first drills by hand are given up. The stone drill
    -- stays to the end: furnaces are made of what it digs.
    handmade = {
      -- (`ring`: the belt loop of the mall, as soon as there are plates to put on it)
      {"tap", "iron-plate", 2.4}, {"fires", 130}, {"tap", "copper-plate", 1.2}, {"ring"}, {"mall", 6, 9}, {"tap", "iron-gear-wheel", 2}, {"zone", "belt", 0.5}, {"retire", "iron-plate"},
      {"retire", "copper-plate"}, {"tap", "electronic-circuit", 1.2}, {"zone", "kit", 0.4}, {"science", 0.5, "rg"}, {"fires", 400}, {"tap", "steel-plate", 1}, {"science", 0.5, "rg"},
      {"more", "iron-plate", 2.4}, {"tap", "stone-brick", 0.3}, {"tap", "coal", 3}, {"retire", "coal"}, {"tap", "plastic-bar", 0.2}, {"tap", "advanced-circuit", 0.6}, {"ring", "advanced-circuit"}, {"ring", "iron-stick"}, {"ring", "pipe"},
      {"science", 0.5, "b"}, {"arm", "engine-unit"}, {"feed", "kit"}, {"feed", "belt"}, {"mall", 10, 15}, {"science", 0.5, "b"},
      -- (three red circuits go into two blue packs, and what is built takes them too: the silo is 2,400 blue packs away)
      {"more", "advanced-circuit", 0.6}, {"more", "steel-plate", 0.75}, {"more", "iron-plate", 4.8},
      {"mall", 16, 21}, {"tap", "stone"}, {"retire", "stone-brick"},
      -- no journey needs purple science, and it eats eight plates of steel a pack: the second bus and its silo come first
      {"later"}, {"mall", 22, 29}, {"science", 0.5, "p"}, {"science", 0.5, "p"},
    },
    -- `steady` knows all of that but has slow robots: belts are two thirds of all pieces, so the area that makes them comes early.
    steady = {
      {"tap", "iron-plate", 2.4}, {"retire", "iron-plate"}, {"tap", "copper-plate", 1.2}, {"retire", "copper-plate"}, {"tap", "steel-plate", 0.25}, {"retire", "steel-plate"}, {"tap", "iron-gear-wheel", 0.5}, {"zone", "belt"},
      {"tap", "stone-brick", 0.3}, {"tap", "plastic-bar", 0.2}, {"tap", "electronic-circuit", 0.5}, {"tap", "advanced-circuit", 0.2}, {"more", "iron-plate", 2.4}, {"mall", 8, 13},
      {"more", "steel-plate", 0.75}, {"science", 0.5}, {"more", "iron-plate", 4.8}, {"mall", 14, 21}, {"science", 0.5}, {"mall", 22, 29}, {"tap", "stone"},
    },
    lean = {
      {"tap", "iron-plate", 2.4}, {"tap", "copper-plate", 1.2}, {"retire", "copper-plate"}, {"tap", "steel-plate", 0.25}, {"retire", "steel-plate"}, {"tap", "stone-brick", 0.3},
      {"more", "iron-plate", 2.4}, {"retire", "iron-plate"}, {"mall", 10, 13}, {"tap", "plastic-bar", 0.2}, {"tap", "electronic-circuit", 0.5}, {"tap", "advanced-circuit", 0.2},
      {"more", "steel-plate", 0.25}, {"more", "iron-plate", 4.8}, {"more", "steel-plate", 0.5}, {"tap", "iron-gear-wheel"}, {"zone", "belt"}, {"mall", 14, 15}, {"more", "steel-plate", 1.5}, {"mall", 16, 21}, {"mall", 22, 29},
      {"more", "iron-plate", 4}, {"tap", "stone"}, {"science", 0.25}, {"science", 0.25}, {"science", 0.25}, {"science", 0.25},
    },
  },
  -- Upgrades once everything stands: the area that never rests while the labs go hungry gets better parts, one step at a time.
  planets = nil,                           -- other planets to settle, in this order: {"vulcanus"}
  edge = false,                            -- after Aquilo: study the last technology and fly to the solar system edge (edge.lua)
  climb = nil,                             -- {per = ..., most = ...}: the target is `per` packs a second for every technology learnt, up to `most`
  upgrade = true, target = 1.0,            -- until the labs use so many packs of every colour a second; labs are drawn for it
  grow_every = 1800, grow_busy = 0.85, grow_blend = 0.3, grow_steps = 2,
  refill = true,                           -- draw fresh mining strips when a third of a line's drills stand on bare ground
  -- The second bus: military and utility science. Drawn with the first, built once `campus_from` is reached.
  campus = false, campus_from = "mp4", campus_target = 0.25,
  campus_rate = {["military-science-pack"] = 0.25, ["utility-science-pack"] = 0.25},
  -- (structures: five machines of thirteen came with a tenth, worked without a pause for three hundred thousand ticks, and every rocket of the first ship and its kit waited for them.
  -- And `logistic-system` before the first planet: the barrels of lubricant for its foundry are filled on request only, and two of them kept a loaded ship for a hundred and thirty thousand ticks)
  campus_mall = {["processing-unit"] = 0.15, ["low-density-structure"] = 0.22, ["electric-engine-unit"] = 0.15, ["steel-plate"] = 2.5, ["rocket-fuel"] = 0.05},
  -- Habits of the opening, tried on rich-4 with this drawing, one run each. No pause and an early exoskeleton: first landing at tick 1,345,000, and none by 1,650,000 with neither. With `fuel_fast`
  -- besides, the engineer was home at 1,575,000, and not by 1,645,000 without. Fewer modules, no reserve of engines and a smaller hopper on top: 113,000 later. On rich-1 all of it landed at
  -- 1,275,000, the larger drawing with the old habits at 1,458,000.
  gas_vent = true,                         -- the workshop makes solid fuel of the gas nobody takes, so that its refinery goes on (workshop.lua)
  local_concrete = true,                   -- slabs for the first silo on Vulcanus made there, from bricks, ore and acid (vulcanus.lua)
  armory_after = 2700,                     -- electromagnetic packs made before Fulgora lays plates and conductors aside for Aquilo's armory (fulgora.lua)
  fulgora_open_pad = true,                 -- the wide scrap line may land where no ancient attractor stands
  carriers = 250,                          -- logistic robots at home before the engineer leaves with the freighter (0: as many as the strain asks for)
  scraps = true,                           -- a ship does not wait for what home makes by the handful (expedition.lua)
  ready_first = true,                      -- ships load what lies ready for a whole rocket before what is short (expedition.lua)
  tile_hold = true,                        -- no platform tiles beyond what is drawn while structures are short (ahead.lua)
  silo_share = 0.8,                        -- of what the silo eats at full speed: the mines and furnaces that are built before it, the rest after the first platform
  utility_late = false,                    -- the row for utility packs only once the first colony has its silo (2: once the second has its engineer)
  study_pause = false,                     -- no studies beyond the silo until the first platform is ordered
  early_modules = true,                    -- speed modules in the first science rows and the workshop while the factory is still being built
  engine_reserve = true,                   -- electric engines for the silo before robots
  hopper_keep = 200,                       -- of each rocket part in the chest beside the silo
  parts_first = false,                     -- the rows for structures and rocket fuel before military science
  bullets_to = 8,                          -- up to this level bullets come before the endless goal once Aquilo is found
  ship_panels = true,                      -- fourteen more solar panels on both supply ships once the inner planets have sent packs
  yield = true,                            -- productivity modules in every row of the second bus between ore and rocket, once the inner planets are settled
  silo_prod = false,                       -- productivity modules in the silos at home, not speed
  fuel_fast = true,                        -- speed modules in the machines behind the first rockets: solid fuel, rocket fuel, structures
  lds_bank = false,                        -- the second bench for structures as soon as the silo is known, not after the first white packs
  space = false, silo_rate = 0.3,         -- rocket silo, platform and space science; rocket parts a second the silo is fed for
  -- (24 and 175 draw a second bus half as large again. With the same settings the first landing on rich-4 came 135,000 ticks later: nothing of it works before it stands)
  campus_lanes = 19, campus_spine = 150,
  -- A second bus that is drawn for the end of the game and built for its beginning: `silo`: rocket parts a second its rows and lanes are drawn for, the first of them that fits a spine that long; `first`: what
  -- is built with the silo; `share`: of `campus_rate`, for its packs. The rest is built once the inner planets are settled. (Drawn for what fitted 150 tiles that map got 55 %: eight machines for blue
  -- chips that worked 93 to 99 % of the time from 3.0 to 6.2 million ticks, and every rocket waited for those. Built at once the bigger one cost the first landing 135,000 ticks.)
  campus_grow = {silo = {0.65, 0.5, 0.4}, spine = 210, first = 0.275, share = 0.55},
  -- steam modules on surplus solid fuel, so that no refinery ever stops on a full belt. All steam shares the load evenly: with half of
  -- these, a quiet factory burned too little, lubricant ran out and utility science with it
  burn_modules = 8,
  -- More robots when every one has been out while work waited, and solar farms once the steam sites are used up. Both need the second bus:
  -- it makes the robot frames and the batteries. e.g. bots = {strain = 0.6, step = 10, most = 200}, solar = {away = 200}. With `share` fields
  -- also replace boilers while nothing else is to be built, up to that share of the load and `most` megawatts
  bots = nil, solar = nil,
  -- What the starting chest holds: {item = count}, a name from `kits`, or nil to leave it as the save has it. `least` came out of
  -- forge/minkit.py: taking one more piece of anything away locks up the start in at least one of three layouts. It has no slack, and other
  -- layouts can lock up on it. `small` adds a few cheap parts, one roboport and two furnaces and holds in the others too.
  kit = nil,
  kits = {
    least = {inserter = 8, ["medium-electric-pole"] = 19, ["big-electric-pole"] = 5, ["passive-provider-chest"] = 8, ["requester-chest"] = 2, roboport = 14,
      ["electric-mining-drill"] = 4, ["electric-furnace"] = 24, ["assembling-machine-1"] = 1},
    small = {inserter = 12, ["medium-electric-pole"] = 25, ["big-electric-pole"] = 10, ["passive-provider-chest"] = 10, ["requester-chest"] = 3, roboport = 15,
      ["electric-mining-drill"] = 5, ["electric-furnace"] = 26, ["assembling-machine-1"] = 2},
  },
  -- mall planning
  batch_seconds = 10, stuck_ticks = 2400, buffer_seconds = 40,  -- both of the first two stretch while robots are slow
  batch_load = 16,                         -- but no batch of a quick recipe asks for more robot trips than this
  min_batch = {["iron-gear-wheel"] = 5, ["copper-cable"] = 6, ["electronic-circuit"] = 5, pipe = 10, ["iron-stick"] = 10, ["advanced-circuit"] = 2, ["transport-belt"] = 10},
  tap_rate = 3,                            -- items per second a tap is trusted for before the mall makes its own
  cap = {}, defer = {}, packs = {},
}
-- The labs look for the planets in the order in which they are to be settled.
local INNER = {"vulcanus", "gleba", "fulgora"}
function M.follow(cfg)
  local order, seen, slot, usual = {}, {}, {}, true
  for _, w in ipairs(cfg.planets or {}) do for _, i in ipairs(INNER) do if i == w and not seen[w] then seen[w] = true; order[#order + 1] = w end end end
  for _, w in ipairs(INNER) do if not seen[w] then order[#order + 1] = w end end
  for i, w in ipairs(order) do slot["planet-discovery-" .. INNER[i]] = "planet-discovery-" .. w; usual = usual and w == INNER[i] end
  if usual or cfg.given.goals then return end
  local function swap(list)
    if not list then return nil end
    local out = {}
    for i, n in ipairs(list) do out[i] = slot[n] or n end
    return out
  end
  cfg.goals, cfg.extras, cfg.scratch.path = swap(cfg.goals), swap(cfg.extras), swap(cfg.scratch.path)
  -- (a new game takes its goals from here when it begins)
  local set = {}
  for k, v in pairs(cfg.scratch.set or {}) do set[k] = v end
  set.goals, set.extras = swap(set.goals), swap(set.extras)
  cfg.scratch.set = set
end
function M.load(arg)
  local cfg = {given = {}}
  for k, v in pairs(M.defaults) do cfg[k] = v end
  cfg.scratch = {}
  for k, v in pairs(M.defaults.scratch) do cfg.scratch[k] = v end
  if arg and arg ~= "" then
    local over = helpers.json_to_table(arg)
    if type(over) ~= "table" then error("forge: configuration is not a JSON object") end
    -- settings of the new game may be given one by one
    for k, v in pairs(over.scratch or {}) do cfg.scratch[k] = v end
    over.scratch = nil
    for k, v in pairs(over) do cfg[k] = v; cfg.given[k] = true end
  end
  M.follow(cfg)
  -- Keep the first flight's research path intact. Goals are searched for
  -- prerequisites even when all of the earlier goals are waiting on science.
  if cfg.given.planets and not cfg.given.goals then
    for _, name in ipairs(cfg.planets or {}) do
      if name == "aquilo" then cfg.polar_pending = true end
    end
  end
  for _, name in ipairs(cfg.planets or {}) do if name == "aquilo" and cfg.edge then cfg.edge_pending = true end end
  if cfg.edge and cfg.given.aquilo_armory == nil then cfg.aquilo_armory = true end
  if type(cfg.kit) == "string" then cfg.kit = cfg.kits[cfg.kit] or error("forge: no such kit: " .. cfg.kit) end
  return cfg
end
-- Repeatable technologies stay unresearched at the next level. Only the last goal is meant to repeat.
function M.past_goal(t, goals)
  return t.name ~= goals[#goals] and t.level > t.prototype.level
end
-- Between the discovery of Aquilo and its first pack the labs only have the endless goal to fill the time. One more level for bullets comes first there: it makes a magazine do half as much again. (The one after it took four thousand utility packs, and the last studies waited for those.)
-- (Four levels of mining productivity went into those seven hundred thousand ticks, while every round trip to Aquilo took 2,200 magazines, most of them a hundred to a rocket: twenty-two launches.)
M.BULLETS = "physical-projectile-damage-7"
function M.bullets(st, goals, techs)
  local t, way = techs[M.BULLETS], techs["planet-discovery-aquilo"]
  -- (until Aquilo's own packs come. From then on every study that is left takes utility packs, and the tenth level had burned eight thousand of them)
  if goals[#goals] == M.BULLETS or (st.received and st.received["cryogenic-science-pack"] or 0) > 0 or not (t and way and way.researched) or t.level <= t.prototype.level or t.level > (st.cfg.bullets_to or 8) then return goals end
  local memo = st.bullet_goals
  if not (memo and memo.of == goals) then
    memo = {of = goals, list = {}}
    for i = 1, #goals - 1 do if goals[i] ~= M.BULLETS then memo.list[#memo.list + 1] = goals[i] end end
    memo.list[#memo.list + 1] = M.BULLETS
    st.bullet_goals = memo
  end
  return memo.list
end
-- What the launchers have to have learnt before they meet the big asteroids. (With weapon speed three and explosives two one of those went through all four of them and
-- then the hub; with these the same ship arrived without a scratch.)
-- Explosives four brings a big one down with seven rockets, not nine.
M.POLAR_STUDY = {"weapon-shooting-speed-5", "stronger-explosives-3", "stronger-explosives-4"}
function M.research_goals(st)
  local cfg = st.cfg
  if cfg.polar_pending then
    local first = st.trips and st.trips[1]
    -- An Aquilo-only voyage needs the prerequisites before its own landing.
    if cfg.start ~= "scratch" or cfg.planets[1] == "aquilo" or (first and first.col and first.col.landed) then
      local goals, old = {}, cfg.goals
      for i = 1, #old - 1 do goals[i] = old[i] end
      for _, tech in ipairs{"uranium-mining", "nuclear-power", "planet-discovery-aquilo", old[#old]} do
        goals[#goals + 1] = tech
      end
      if st.study_i == #old then st.study_i = #goals end
      cfg.goals, cfg.polar_pending = goals, nil
    end
  end
  -- What the launchers of the ship to Aquilo need runs BEFORE Aquilo discovery in pre-discovery research gaps (saves ~69k ticks after discovery).
  if cfg.given and cfg.given.planets and not cfg.given.goals and not cfg.polar_pending and not cfg.polar_study then
    for i, tech in ipairs(cfg.goals or {}) do if tech == "planet-discovery-aquilo" then
      local goals = {}
      for k = 1, i - 1 do goals[k] = cfg.goals[k] end
      for _, n in ipairs(M.POLAR_STUDY) do goals[#goals + 1] = n end
      for k = i, #cfg.goals do goals[#goals + 1] = cfg.goals[k] end
      if (st.study_i or 0) >= i then st.study_i = st.study_i + #goals - #cfg.goals end
      cfg.goals, cfg.polar_study = goals, true
      break
    end end
  end
  -- The end of the game: put railgun ahead of fusion-reactor so Edge can start brewing railgun shells during the 2,000-unit fusion study.
  if cfg.edge_pending and not cfg.polar_pending then
    local goals, old = {}, cfg.goals
    local present = {}
    for i = 1, #old do
      present[old[i]] = true
      if i < #old then goals[i] = old[i] end
    end
    -- The prerequisite tree alone leaves the ship without the weapon and feed rates used in flight tests.
    for _, tech in ipairs{"automation-3", "inserter-capacity-bonus-2", "weapon-shooting-speed-6", "stronger-explosives-5", "quantum-processor", "railgun", "fusion-reactor", "stellar-discovery-solar-system-edge"} do
      if not present[tech] then goals[#goals + 1] = tech end
    end
    goals[#goals + 1] = old[#old]
    if st.study_i == #old then st.study_i = #goals end
    cfg.goals, cfg.edge_pending = goals, nil
  end
  return cfg.goals
end
return M
