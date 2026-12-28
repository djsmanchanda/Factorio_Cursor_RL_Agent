-- Path: tests/forge_director_ticks.lua | Purpose: Run the real belt study, harbour and tick handler with offline game doubles.
package.path = "./?.lua;" .. package.path
local function noop() end
local tick, finished, reports = nil, nil, {}
defines = {events = {on_tick = 1}, logistic_mode = {passive_provider = 1}, rocket_silo_status = {building_rocket = 1}}
script = {
  test_arg = "{}",
  on_event = function(event, handler) if event == defines.events.on_tick then tick = handler end end,
  finish_test = function(ok) assert(ok); finished = game.tick end,
}
commands = {add_command = noop}
helpers = {json_to_table = function(t) return t end}
storage, game = {age = 15}, {tick = 0}
prototypes = {item = {}, technology = {}, recipe = {}}
local force = {technologies = {}, recipes = {}}
local surface = {
  create_entity = function(e) return {position = {x = e.position[1], y = e.position[2]}, insert = noop, valid = true} end,
  find_non_colliding_position = function(_, p) return p end,
  find_logistic_network_by_position = noop,
}
package.loaded.engine = {force = function() return force end, surface = function() return surface end, claim = noop, log = noop}
package.loaded.space = {PACK = "space-science-pack"}
package.loaded.expedition = {OUTER = {}, tick = noop}
package.loaded.pilot = {stands = noop}
for _, m in ipairs{"terrain", "blocks", "design", "mrp", "grow", "fleet", "tiers", "starter", "workshop",
                    "camp", "hand", "ring", "ahead", "liner", "coalnet", "router"} do package.loaded[m] = {} end
package.loaded.nuclear = {power = function() return 0 end}

-- Expose local functions only in this harness. Count report invocations without polling the whole factory.
local file = assert(io.open("control.lua"))
local control = assert(load(file:read("*a") .. [[
  return study, harbour, function(fn) report = fn end, report, lane_to
]], "@control.lua"))
file:close()
local study, harbour, set_report, report, lane_to = control()
set_report(function() reports[#reports + 1] = game.tick end)
local Config = require("config")
local function run(t)
  game.tick = t
  tick(game)
end

local cases = {}
function cases.lanes()
  script.register_metatable = noop
  local frame = require("frame")
  local run
  package.loaded.engine.emit = function(_, _, ents) run = ents end
  for rot = 0, 3 do for _, sd in ipairs{-1, 1} do
    local F = frame(nil, 0, 0, rot)
    local st = {D = {bus = {F = F}}}
    local l = {item = "iron-plate", k = 1, v0 = 1, cuts = {[2] = sd, [5] = sd}, last_branch = 5, last = 5, v1 = 5}
    lane_to(st, l, 2)
    assert(run[2].n == "splitter")
    lane_to(st, l, 5)
    assert(#run == 4 and run[3].n == "transport-belt" and run[4].n == "transport-belt")
    assert(run[3].d == F:dir(sd == 1 and 4 or 12) and run[4].d == F:dir(8))
    local x, y = F:at(4.5 + sd, 5.5)
    assert(run[4].x == x and run[4].y == y)
    l.drawn, l.last_branch = 5, nil
    lane_to(st, l, 5)
    assert(#run == 1 and run[1].n == "splitter")
  end end
end

function cases.study()
  for name, cost in pairs{a = 100, b = 50, c = 5} do
    local proto = {level = 1, prerequisites = {}, effects = {{type = "unlock-recipe", recipe = name}},
                   research_unit_ingredients = {{name = "pack"}}}
    prototypes.technology[name], prototypes.recipe[name] = proto, {}
    force.recipes[name] = {enabled = false}
    force.technologies[name] = setmetatable({name = name, enabled = true, level = 1, prototype = proto,
      research_unit_count = cost}, {__index = proto})
  end
  function force.get_item_production_statistics()
    return {get_input_count = function() return game.tick >= 420 and 1 or 0 end}
  end
  setmetatable(force, {__newindex = function(f, k, v)
    if k == "research_queue" then f.current_research = f.technologies[v[1]] else rawset(f, k, v) end
  end})
  local st = {cfg = Config.load{known = "none", quick = {"a"}, goals = {"a"}, extras = {}},
              lab_up = true, miles = {}, base = {}, active = {}, queue = {1}, units = {{bom = {b = 1}, ents = {}}}}
  for t = 60, 360, 60 do game.tick = t; study(st); assert(not force.current_research) end
  game.tick, st.units[1].bom = 420, {c = 1}
  local saved = {}
  for k, v in pairs(st) do saved[k] = v end
  study(st)
  local warm = force.current_research.name
  force.current_research, package.loaded.tech = nil, nil
  local reloaded = control()
  reloaded(saved)
  local cold = force.current_research.name
  assert(warm == cold and cold == "c", "research at tick 420: warm " .. warm .. ", reloaded " .. cold)
end

function cases.purple()
  local purple = "production-science-pack"
  local function tech(name, pack)
    local t = {name = name, enabled = true, level = 1, prototype = {level = 1},
               prerequisites = {}, research_unit_ingredients = {{name = pack}}}
    force.technologies[name] = t
    return t
  end
  local primary, other = tech("automation-3", purple), tech("planet-discovery-gleba", "space-science-pack")
  force.current_research = primary
  force.get_item_production_statistics = function() return {get_input_count = function() return 1 end} end
  package.loaded.hand.triggers = noop
  setmetatable(force, {__newindex = function(f, k, v)
    if k == "research_queue" then f.current_research = f.technologies[v[1]] else rawset(f, k, v) end
  end})
  local labs, bare = {}, 0
  for i = 1, 20 do
    labs[i] = {valid = true, get_item_count = function(n) return n == purple and i <= bare and 0 or 1 end}
  end
  local st = {cfg = {plan_every = 30, goals = {primary.name, other.name}}, hand = {}, campus_t = 1,
              lab_up = true, _labs = labs, studied = {true}, study_i = 1, miles = {space = 1}, base = {[purple] = 0}}
  local function check(tick, missing, expected)
    game.tick, bare = tick, missing
    study(st)
    assert(force.current_research == expected, "wrong research with " .. missing .. " empty labs at " .. tick)
  end
  check(1200, 10, primary)
  check(2400, 11, other)
  check(3600, 4, other)
  check(4800, 3, primary)
  other.enabled = false
  check(6000, 20, primary)  -- no alternative, so keep the current study
  -- The filler at the end of the list runs, and everything takes the pack that is short: the goal gets it, not what happened to run.
  local filler = tech("mining-productivity-3", purple)
  st.cfg.goals, st.studied = {primary.name, filler.name}, {}
  package.loaded.tech.road = function(_, l) return l end
  force.current_research, st.study_i, st.dry = filler, -1, {}
  check(7200, 20, primary)
  primary.researched, force.current_research = true, filler
  check(8400, 20, filler)  -- nothing but the filler is left
  primary.researched = false
  game.tick = 8700; study(st); assert(force.current_research == primary, "and only until the goal is open again")
end

-- Until Aquilo is found utility packs are for the way there, whatever the goals say first.
function cases.utility()
  local pack = "utility-science-pack"
  local function tech(name, pre)
    local t = {name = name, enabled = true, level = 1, prototype = {level = 1}, prerequisites = pre or {}, research_unit_ingredients = {{name = pack}}}
    force.technologies[name] = t
    return t
  end
  local guns, step, system = tech("physical-projectile-damage-7"), tech("advanced-asteroid-processing"), tech("logistic-system")
  local aquilo = tech("planet-discovery-aquilo", {step})
  aquilo.enabled = false   -- (its own time has not come: only the step before it can be studied)
  package.loaded.tech.road = function(_, l) local o = {}; for _, n in ipairs(l) do if n == aquilo.name then o[#o + 1] = step.name end; o[#o + 1] = n end; return o end
  force.get_item_production_statistics = function() return {get_input_count = function() return 1 end} end
  package.loaded.hand.triggers = noop
  setmetatable(force, {__newindex = function(f, k, v)
    if k == "research_queue" then f.current_research = f.technologies[v[1]] else rawset(f, k, v) end
  end})
  local function pick(planets, goals, off)
    force.current_research = nil
    local st = {cfg = {plan_every = 30, goals = goals, planets = planets, utility_far = off}, hand = {}, campus_t = 1, lab_up = true, _labs = {}, studied = {}, miles = {space = 1, utility = 1}, base = {[pack] = 0}}
    game.tick = game.tick + 1200
    study(st)
    return force.current_research and force.current_research.name
  end
  local all = {guns.name, step.name, "z"}
  assert(pick({"gleba", "aquilo"}, all) == step.name, "guns wait")
  assert(pick({"gleba", "aquilo"}, {system.name, step.name, "z"}) == system.name, "the ships need this one early")
  assert(pick({"gleba"}, all) == guns.name, "nobody goes to Aquilo")
  assert(pick({"gleba", "aquilo"}, all, false) == guns.name, "switched off")
  aquilo.researched = true
  assert(pick({"gleba", "aquilo"}, all) == guns.name, "found")
end

function cases.harbour()
  for _, n in ipairs{"coal", "stone", "iron-ore", "copper-ore"} do prototypes.item[n] = {stack_size = 50} end
  local function start(options)
    local cfg = Config.load(options)
    cfg.planets = cfg.scratch.set.planets
    storage.F = {cfg = cfg, t0 = 0, designs = {{mall = {x = 0, y = 0}}}, posts = {}, occ = {}, miles = {}}
    harbour(storage.F)
    assert(storage.F.miles.mp4 == 0 and storage.F.miles.space == 0)
  end
  start{bench = "planets"}
  run(1)
  assert(not finished, "the planets fixture finished at tick one on its own starting grants")
  start{bench = "planets", stop_at = "research"}
  storage.F.miles.research = 2
  run(2)
  assert(finished == 2, "the planets fixture must still stop on earned milestones")
end

function cases.discovery()
  for _, interval in ipairs{600, 1000} do
    local cfg = Config.load{bench = "planets", planets = {"vulcanus", "gleba"}, stop_at = "none",
                            learn_at = interval ~= 600 and interval or nil}
    local first, second = {}, {}
    force.technologies = {["planet-discovery-vulcanus"] = first, ["planet-discovery-gleba"] = second}
    storage.F = {cfg = cfg, t0 = 0, miles = {}, silo = {valid = true, rocket_silo_status = 1}}
    for t = 1, 2 * interval do
      run(t)
      assert((storage.F.silo.rocket_parts == 50) == (t >= 60))
      assert((first.researched == true) == (t >= interval), "Vulcanus discovery at tick " .. t)
      assert((second.researched == true) == (t >= 2 * interval), "Gleba discovery at tick " .. t)
    end
  end
end

function cases.probe()
  local function empty() return {} end
  local function zero() return 0 end
  surface.find_entities_filtered, surface.find_entities, surface.find_logistic_networks_by_construction_area = empty, empty, empty
  local E, events = package.loaded.engine, {}
  E.anchor, E.room, E.size = noop, zero, function() return 1, 1 end
  E.log = function(row) events[row.event] = row end
  package.loaded.space.made, package.loaded.grow.target, package.loaded.expedition.report = zero, noop, noop
  force.get_item_production_statistics = function() return {get_input_count = zero, get_output_count = zero} end
  defines.entity_status = {}
  local cfg = Config.load{probe = true, report_every = 1}
  force.technologies[cfg.research] = {level = 1}
  storage.F = {cfg = cfg, ports = {}, queue = {}, active = {}, base = {}, made = {}, units = {},
               dark = {}, tap_chest = {}, gen_bench = 0}
  game.tick = 1
  report(storage.F)
  assert(events.probe and events.report and not events.report.fleet)
  storage.F.units[1] = {kind = "build", placed = 0, ents = {{n = "pipe", x = 1, y = 1}}}
  storage.F.active[1], game.tick = 1, 3601
  report(storage.F)
  assert(events.report.late[1].main == nil and #events.report.late[1].nets == 0)
end

function cases.reports()
  storage.F = {cfg = Config.load{stop_at = "none", max_ticks = 3600}, t0 = 0, miles = {}}
  run(1800)
  assert(not finished and #reports == 1 and reports[1] == 1800)
  run(3600)
  assert(finished == 3600 and reports[2] == 3600 and #reports == 2, "expected two reports, got " .. #reports)
end

function cases.milestones()
  storage.F = {cfg = Config.load{}, t0 = 0, miles = {mp4 = 0}}
  run(1)
  assert(finished == 1 and #reports == 1 and reports[1] == 1, "real tick-zero milestone or off-cycle report lost")
end

function cases.speed_study()
  local cfg = Config.load{start = "scratch"}
  local banned = {["turbo-transport-belt"] = true, ["quality-module"] = true, laser = true, ["landing-pad-unloading-bay"] = true}
  for _, list in ipairs{cfg.goals, cfg.extras} do
    for _, n in ipairs(list or {}) do assert(not banned[n], "dead tech must stay pruned: " .. n) end
  end
  local ag = "agricultural-science-pack"
  package.loaded.expedition.OUTER = {[ag] = true}
  local aquilo = {name = "planet-discovery-aquilo", enabled = true, level = 1, prototype = {level = 1},
                  prerequisites = {}, research_unit_ingredients = {{name = ag}}}
  local mp5 = {name = "mining-productivity-3", enabled = true, level = 5, prototype = {level = 3},
               prerequisites = {}, research_unit_ingredients = {{name = "production-science-pack"}}}
  force.technologies = {[aquilo.name] = aquilo, [mp5.name] = mp5}
  force.current_research = nil
  force.get_item_production_statistics = function() return {get_input_count = function() return 1 end} end
  package.loaded.hand.triggers = noop
  package.loaded.tech.road = function(_, l) return l end
  setmetatable(force, {__newindex = function(f, k, v)
    if k == "research_queue" then f.current_research = f.technologies[v[1]] else rawset(f, k, v) end
  end})
  local labs = {}
  for i = 1, 10 do labs[i] = {valid = true, get_item_count = function(n) return n == ag and 1 or 1 end} end
  local st = {cfg = {plan_every = 30, planets = {"vulcanus", "gleba", "aquilo"}, goals = {aquilo.name, mp5.name}, extras = {}, quick = {}},
              hand = {}, campus_t = 1, lab_up = true, _labs = labs, studied = {}, outer_in = {[ag] = true},
              stalled = {[aquilo.name] = 50000}, miles = {space = 1},
              base = {["automation-science-pack"] = 0, ["utility-science-pack"] = 0, ["production-science-pack"] = 0}}
  game.tick = 1200
  study(st)
  assert(not st.stalled[aquilo.name], "stalled outer research must clear immediately once packs arrive")
  assert(force.current_research == aquilo, "aquilo must resume instead of falling back to MP5")
  -- Even if aquilo is stalled, MP5 and outer/utility/purple fallback side-techs must be spared before Aquilo discovery
  local em = "electromagnetic-science-pack"
  package.loaded.expedition.OUTER = {[ag] = true, [em] = true}
  package.loaded.tech.road = function(_, l) return l end
  local belt_eq = {name = "toolbelt-equipment", enabled = true, level = 1, prototype = {level = 1}, research_unit_count = 50,
                   prerequisites = {}, research_unit_ingredients = {{name = em}}}
  local eff3 = {name = "efficiency-module-3", enabled = true, level = 1, prototype = {level = 1}, research_unit_count = 50,
                prerequisites = {}, research_unit_ingredients = {{name = "utility-science-pack"}}}
  local rgb = {name = "steel-axe", enabled = true, level = 1, prototype = {level = 1}, research_unit_count = 200,
               prerequisites = {}, research_unit_ingredients = {{name = "automation-science-pack"}}}
  force.technologies[belt_eq.name], force.technologies[eff3.name], force.technologies[rgb.name] = belt_eq, eff3, rgb
  st.outer_in[em] = true
  force.current_research = nil
  st.stalled[aquilo.name] = 90000
  for i = 1, 10 do labs[i] = {valid = true, get_item_count = function(n) return n == ag and 0 or 1 end} end
  game.tick = 2400
  study(st)
  assert(force.current_research == rgb, "fallback must pick RGB filler instead of burning EM/utility/purple packs, got " .. tostring(force.current_research and force.current_research.name))
  -- Stale dry mark on military-science-pack clears after 18000 ticks when current_research does not consume it.
  local mil = {name = "physical-projectile-damage-3", enabled = true, level = 3, prototype = {level = 3}, research_unit_count = 200,
               prerequisites = {}, research_unit_ingredients = {{name = "military-science-pack"}}}
  force.technologies[mil.name] = mil
  st.dry = {["military-science-pack"] = true}
  st.dry_t = {["military-science-pack"] = 2400}
  for i = 1, 10 do labs[i] = {valid = true, get_item_count = function() return 0 end} end
  game.tick = 20400
  study(st)
  assert(not st.dry["military-science-pack"], "stale military dry flag must clear after 18000 ticks")
  -- A trickle of them moves the study all the time: the labs turn to something else all the same, and come back for what has piled up.
  st.dry, st.dry_t, st.scant, st.stalled = {}, {}, nil, {}
  force.current_research, st.study_i = mil, 0
  for i = 0, 3 do game.tick = 21600 + 1200 * i; force.research_progress = 0.1 + i / 100; study(st) end
  assert(st.dry["military-science-pack"] and force.current_research ~= mil, "a study that crawls gives the labs away")
end

assert(cases[arg[1]])()
