-- Path: tests/forge_biolabs.lua | Purpose: The biolab row against real lab rows in eight frames, the capture errand, and the valve that sends agricultural packs there alone.
package.path = "./?.lua;" .. package.path
script = {register_metatable = function() end}
defines = {inventory = {character_guns = "guns", character_ammo = "ammo", cargo_landing_pad_main = 1}, entity_status = {working = 2}, rocket_silo_status = {rocket_ready = 3},
  shooting = {not_shooting = 0, shooting_enemies = 1, shooting_selected = 2}}
local tech, recipes, surface = {}, {}, {}
setmetatable(recipes, {__index = function() return {enabled = false} end})
local force = {technologies = tech, recipes = recipes}
game = {tick = 1200, forces = {player = force}, surfaces = {nauvis = surface}}
storage = {}
math.atan2 = math.atan2 or math.atan   -- (the game runs Lua 5.2)
helpers = {write_file = function() end, table_to_json = function() return "" end}
package.loaded.terrain = {ready = function() return true end, clear = function() return true end, any_ore = function() return 0 end}
local B, E, Capture = require("biolabs"), require("engine"), require("capture")
local frame, blocks = require("frame"), require("blocks")
E.log = function() end
local AG = "agricultural-science-pack"
local SIZE = {biolab = 5, beacon = 3, lab = 3}
prototypes = {entity = setmetatable({}, {__index = function(_, n) local k = SIZE[n] or 1; return {tile_width = k, tile_height = k, module_inventory_size = n == "beacon" and 2 or 4} end})}

---------------------------------------------------------------- geometry
local checked = 0
for _, deep in ipairs{false, true, 3} do for rotation = 0, 3 do for _, mirror in ipairs{false, true} do for cells = 13, 11, -2 do
  local F = frame(nil, 0, 0, rotation, mirror)
  local joint = {A = true, B = true, C = true, D = true}
  local spec = {cells = {L = {machine = "lab", inp = joint}}, belts = joint}
  local seq = {}; for i = 1, cells do seq[i] = "L" end
  local occ, poles, all = {}, {}, {}
  local function at(x, y) return math.floor(x) * 4096 + math.floor(y) end
  local function add(e)
    if e.wood then return end
    local r = ((SIZE[e.n] or 1) - 1) / 2
    for x = -r, r do for y = -r, r do local k = at(e.x + x, e.y + y); assert(not occ[k], e.n .. " on " .. tostring(occ[k] and occ[k].n)); occ[k] = e end end
    if e.n == "medium-electric-pole" then poles[#poles + 1] = e end
    all[#all + 1] = e
  end
  local function lay(l) for _, e in ipairs(l) do add(e) end end
  lay(blocks.row_cells(F, spec, seq, 0, cells - 1, nil, joint)); lay(blocks.row_belts(F, spec, 0, cells - 1, joint))
  lay(blocks.lab_chain(F, cells)); lay(blocks.lab_outer(F, cells, {}))
  for k = 1, 3 do lay(blocks.lab_feed(F, cells, k)) end
  lay(blocks.lab_drain(F, cells, 2))
  local labs, gaps, drains = B.layout(F, cells, cells, 6, nil, deep)
  local rows = deep == true and 2 or deep or 1
  local n1 = math.min(6, math.floor((cells - 1) / 2))
  assert(#labs == n1 * rows and #gaps == n1 + 1 + (rows - 1) * (n1 + 1))
  local fresh = {}
  for _, q in ipairs(labs) do for _, e in ipairs(q) do add(e); fresh[#fresh + 1] = e end end
  for _, q in ipairs(gaps) do for _, e in ipairs(q) do add(e); fresh[#fresh + 1] = e end end
  for _, q in ipairs(drains) do for _, e in ipairs(q) do add(e); fresh[#fresh + 1] = e end end
  -- every arm lifts from the right thing and puts down into a biolab, every lab gets a chest and two beacons
  local D = {[0] = {0, -1}, [4] = {1, 0}, [8] = {0, 1}, [12] = {-1, 0}}
  local chest, clean = {}, {}
  for _, e in ipairs(fresh) do if e.n:find("inserter") then
    local r, v = e.n:find("long") and 2 or 1, D[e.d]
    local from, to = occ[at(e.x + r * v[1], e.y + r * v[2])], occ[at(e.x - r * v[1], e.y - r * v[2])]
    if e.filter == "spoilage" then
      assert(from and from.n == "biolab" and to and to.n == "passive-provider-chest" and not clean[from], "what has spoiled goes from one lab into a chest")
      clean[from] = true
      goto next
    end
    assert(to and to.n == "biolab", "drop")
    local first = r == 1 and from and from.n == "biolab"
    assert(first and deep and to ~= from or from and from.n == (r == 2 and "lab" or "requester-chest"), "pickup")
    if r == 1 then chest[to] = true end
    ::next::
  end end
  for _, q in ipairs(labs) do
    assert(chest[q[1]], "a lab without a chest")
    assert(clean[q[1]], "a lab that keeps what has spoiled")
    local n = 0
    for _, g in ipairs(gaps) do local b = g[1]; if math.max(math.abs(b.x - q[1].x), math.abs(b.y - q[1].y)) < 1.5 + 3 + 2.5 then n = n + 1 end end
    assert(n >= (q.second and 2 or rows > 1 and 4 or 2), "beacons on a lab: " .. n)
  end
  -- power: each new consumer touches the supply square of a pole that hangs on the row
  for _, e in ipairs(fresh) do
    local half, ok = (SIZE[e.n] or 1) / 2, e.n:find("chest") ~= nil
    for _, p in ipairs(poles) do
      local d = math.max(math.abs(p.x - e.x), math.abs(p.y - e.y))
      if e.n == "medium-electric-pole" then ok = ok or p ~= e and ((p.x - e.x) ^ 2 + (p.y - e.y) ^ 2) ^ 0.5 <= 9
      else ok = ok or d < 3.5 + half - 0.01 end
    end
    assert(ok, e.n .. " has no power")
  end
  -- nothing outside the ground that `site` asks for
  local lo, hi = labs[#labs].p - 5, labs[1].p + 5
  local x, y, w, h = F:rect(lo, 6, hi - lo + 1, 3 + B.depth(rows))
  for _, e in ipairs(fresh) do assert(e.x > x and e.x < x + w and e.y > y and e.y < y + h) end
  checked = checked + 1
  if cells == 13 then   -- (a drawing of each for the plan checker)
    for _, e in ipairs(all) do if ({lab = 1, biolab = 1, beacon = 1, ["medium-electric-pole"] = 1, ["requester-chest"] = 1, inserter = 1, ["long-handed-inserter"] = 1})[e.n] then print(e.n, e.x, e.y, e.d or 0) end end
    print("end")
  end
end end end end
assert(checked == 48)

---------------------------------------------------------------- capture
local function stack(name, count)
  return {valid_for_read = name ~= nil, name = name, count = count, set_stack = function(q) end}
end
local function gear()
  local l = {}
  for i = 1, 3 do local s = {valid_for_read = false}
    s.set_stack = function(v) s.valid_for_read, s.name, s.count = true, v.name, v.count end
    s.clear = function() s.valid_for_read, s.name, s.count = false, nil, nil end
    l[i] = s end
  return l
end
local function run(opt)
  game.tick = 6000
  local bag, guns, ammo = {["rocket-launcher"] = 1, ["capture-robot-rocket"] = 1, bioflux = 100}, gear(), gear()
  guns[1].set_stack{name = "submachine-gun", count = 1}; ammo[1].set_stack{name = "firearm-magazine", count = 10}
  local c = {valid = true, position = {x = 0, y = 0}, health = 250, selected_gun_index = 1, selected = nil, shooting_state = {state = 0}}
  c.get_inventory = function(k) return k == "guns" and guns or ammo end
  c.get_main_inventory = function() return {insert = function(q) bag[q.name] = (bag[q.name] or 0) + q.count; return q.count end, get_item_count = function(n) return bag[n] or 0 end} end
  if opt.belt then   -- the game puts both where they are worn
    bag["rocket-launcher"], bag["capture-robot-rocket"] = nil, nil
    guns[2].set_stack{name = "rocket-launcher", count = 1}; ammo[2].set_stack{name = "capture-robot-rocket", count = 3}
  end
  c.insert = function(q) bag[q.name] = (bag[q.name] or 0) + q.count; return q.count end
  c.update_selected_entity = function() end
  local wild = {valid = true, name = "biter-spawner", position = {x = 650, y = 0}}
  local fuel, eggs = 0, 0
  local tame = {valid = true, name = "captive-biter-spawner", force = force, position = wild.position,
    get_fuel_inventory = function() return {get_item_count = function() return fuel end, insert = function(q) fuel = fuel + q.count; return q.count end} end,
    get_output_inventory = function() return {get_item_count = function() return eggs end, remove = function(q) eggs = eggs - q.count; return q.count end} end}
  local shot
  surface.request_to_generate_chunks = function() end
  surface.find_entities_filtered = function(f)
    if f.type == "unit-spawner" then return wild.valid and f.radius >= 650 and {wild} or {} end
    return opt.worm and {{position = {x = 640, y = 0}, prototype = {attack_parameters = {range = 48}}}} or {}
  end
  surface.find_non_colliding_position = function(_, p) return {x = p[1], y = p[2]} end
  surface.find_entity = function(n) return n == tame.name and shot and not opt.miss and game.tick - shot > 1300 and tame or nil end
  local st = {hand = {c = c, out = {}, stats = {squeezed = 0}}, cool = 0}
  local h = st.hand
  local A = {go = function(_, q, x, y, r) q.goal = {x = x, y = y, r = r} end, halt = function(q) q.goal = nil end, alive = function() end, bag = function() end,
    count = function(_, n) return bag[n] or 0 end, give = function(_, n, q) local k = math.min(q, bag[n] or 0); bag[n] = (bag[n] or 0) - k; return k end,
    walk = function(_, q) if opt.lost then q.stats.squeezed = q.stats.squeezed + 1; return end
      local g = q.goal; local dx, dy = g.x - c.position.x, g.y - c.position.y; local d = (dx * dx + dy * dy) ^ 0.5
      if d <= g.r then q.goal = nil else c.position = {x = c.position.x + dx / d * 0.15, y = c.position.y + dy / d * 0.15} end end}
  Capture.start(st)
  local j, seen = st.capture, {}
  for _ = 1, 60000 do
    game.tick = game.tick + 1
    Capture.tick(st, h, A)
    seen[j.step] = seen[j.step] or game.tick
    -- the engine's side: a shot takes the one rocket, a captive lays and eats
    if c.shooting_state.state == 2 and c.selected == wild and ammo[c.selected_gun_index].valid_for_read then
      assert(((c.position.x - 650) ^ 2 + c.position.y ^ 2) ^ 0.5 <= 36, "out of range")
      ammo[c.selected_gun_index].clear(); shot = game.tick
    end
    if shot and not opt.miss and game.tick - shot == 1300 then wild.valid = false end
    if not wild.valid and game.tick % 600 == 0 then eggs = math.min(100, eggs + 5) end
    if j.step == "captive" and not j.took and game.tick > 30000 then j.eggs = 60 end
  end
  return j, seen, bag, guns, ammo, c, h, fuel
end
local j, seen, bag, guns, ammo, c, h, fuel = run{}
assert(h.captured and j.step == "captive" and j.shots == 1 and j.took == 60 and bag["biter-egg"] == 60)
assert(bag["capture-robot-rocket"] == 0 and bag["rocket-launcher"] == 1 and c.selected_gun_index == 1 and guns[1].name == "submachine-gun" and ammo[1].count == 10, "his own gun is back in hand")
assert(fuel == 100 and seen.captive - seen.walk < 9000)
j, seen, bag, guns, ammo, c, h = run{lost = true}
assert(not h.captured and j.fails >= 1 and (j.shots or 0) == 0 and bag["capture-robot-rocket"] == 1, "nobody is put down beside a nest he cannot walk to")
j, seen, bag, guns, ammo, c, h = run{miss = true}
assert(not h.captured and j.shots == 1 and j.fails == 1 and c.shooting_state.state == 0, "one paid shot, then a new search")
j, seen, bag, guns, ammo, c, h = run{belt = true}
assert(h.captured and j.shots == 1 and bag["capture-robot-rocket"] == 2, "a launcher on the belt is as good as one in the bag, and the other rockets are kept")
j, seen, bag, guns, ammo, c, h = run{worm = true}
assert(not h.captured and j.step == "find" and (j.shots or 0) == 0, "not within reach of a worm")

-- What the errand takes stays in the bag as long as it lasts, and nothing before or after.
do
  local Capture = require("capture")
  do   -- launcher and rocket for the first nest stand before everything the mall makes, and only until he has them
    local was, wasr = force.technologies, force.recipes
    local learnt = {["uranium-processing"] = {researched = true}, captivity = {researched = false}, ["biter-egg-handling"] = {researched = false}}
    force.technologies, force.recipes = learnt, setmetatable({}, {__index = function() return {enabled = true} end})
    local bag = {}
    local st = {crew_up = true, trips = {}, wip = {}, hand = {c = {valid = true, get_main_inventory = function() return {get_item_count = function(n) return bag[n] or 0 end} end}}}
    local function first(left) local needs = {{{"solar-panel", 9}}}; B.gear(st, needs, left); return needs[1][1][1], #needs end
    assert(first{} == "rocket-launcher"); learnt.captivity.researched = true
    local name, n = first{bioflux = 40}; assert(name == "capture-robot-rocket" and n == 3)
    bag["rocket-launcher"], st.wip["capture-robot-rocket"] = 1, 1; assert(first{bioflux = 40} == "solar-panel")
    force.technologies, force.recipes = was, wasr
  end
  do   -- the labs take their order back while he is on the way: he turns round
    local body, halted = {valid = true, health = 250, position = {x = 40, y = 0}}, false
    local st = {capture = {step = "fetch", e = {valid = true, name = "captive-biter-spawner"}, x = 0, y = 0, t = 0, bad = {}, c = body}}
    assert(Capture.tick(st, {c = body, goal = {}, stats = {}}, {halt = function() halted = true end}) == false and st.capture.step == "captive" and halted)
  end
  local function keeps(step, eggs) return Capture.keeps{capture = {step = step, eggs = eggs}} end
  assert(next(Capture.keeps{}) == nil and next(keeps("find")) == nil and next(keeps("captive")) == nil)
  assert(next(Capture.keeps{capture = {step = "kit", ready = false}}) == nil, "nothing is carried before the rocket is there")
  do
    local w = {capture = {step = "captive", bad = {}}}
    local c = {valid = true}
    assert(Capture.tick(w, {c = c}, {}) == false and w.capture.step == "captive", "nobody wants another nest once every lab stands")
    w = {capture = {step = "kit", bad = {}}, biolabs = {rockets = 0}}
    assert(Capture.tick(w, {c = c}, {count = function() return 0 end}) == false and w.capture.ready == false and w.capture.lack == "capture-robot-rocket")
  end
  for _, step in ipairs{"kit", "walk", "shoot"} do assert(keeps(step)["rocket-launcher"] == 1 and keeps(step)["capture-robot-rocket"] == 1 and keeps(step).bioflux == 40, step) end
  assert(keeps("captive", 60).bioflux == 60 and not keeps("captive", 60)["rocket-launcher"])
end

---------------------------------------------------------------- the plan, step by step
local left, needs = {}, nil
local filter = AG
local arm = {valid = true, set_filter = function(i, n) assert(i == 1); filter = n end}
surface.find_entity = function(n) return n == "fast-inserter" and arm or {valid = true} end
surface.can_place_entity = function() return true end
surface.count_tiles_filtered = function() return 0 end
E.rect_free, E.buildable, E.claim_rect, E.cover = function() return true end, function() return true end, function() end, function() end
local emitted, modules = {}, {}
E.emit = function(_, kind, l) emitted[#emitted + 1] = {kind, l} end
E.modules = function(_, _, l, item) modules[#modules + 1] = {l[1].n, item} end
E.ask = function(x, ask) x.asked = ask end
local point = {}
local st = {cfg = {biolabs = true, biolabs_early = true, biolabs_count = 6, industrial_exports = true}, outer_in = {}, wip = {}, made = {}, ship = {}, t0 = 0, hand = {c = {valid = true}}, trips = {},
  pad = {valid = true, get_inventory = function() return {get_item_count = function() return 0 end} end, get_requester_point = function() return {sections = {{set_slot = function(i, v) assert(i == 7); point.min = v.min end}}} end},
  D2 = {pad = {F = frame(nil, 0, 0, 0), third = {}}}}
st.export_pad, st.units, st.queue = st.pad, {}, {}
local F = frame(nil, 0, 0, 0)
st.designs = {{labs = {{F = F, cells = 13, drawn = 13, row = {joint = {A = true, B = true, C = true, D = true}}}}}}
local function plan() needs = {}; B.plan(st, needs, left, false); B.gear(st, needs, left); return st.biolabs.step end
assert(plan() == "agricultural packs in home labs" and not B.first(st))
st.outer_in[AG] = 1
st.cfg.biolabs_deep = false
assert(plan() == "uranium processing" and st.bio_row and #st.bio_row.labs == 6 and #st.bio_row.gaps == 7)
assert(point.min == 360, "13 rockets and a stack for the nest: " .. tostring(point.min))
tech["uranium-processing"] = {researched = true}
assert(plan() == "research captivity" and B.first(st) == "captivity")
do   -- until the row works no other study gets a pack from Gleba, but not for ever
  local far, near = {research_unit_ingredients = {{name = "chemical-science-pack"}, {name = AG}}}, {research_unit_ingredients = {{name = "chemical-science-pack"}}}
  assert(B.hold(st, far) and not B.hold(st, near))
  st.bio_on = 1; assert(not B.hold(st, far)); st.bio_on = nil
  st.cfg.biolabs_first = false; assert(not B.hold(st, far)); st.cfg.biolabs_first = nil
  local was = game.tick
  game.tick = was + B.HOLD + 1; assert(not B.hold(st, far), "a nest that is not to be had does not hold up the game")
  game.tick, st.biolabs.hold_t = was, nil
end
tech.captivity = {researched = true}; recipes["capture-robot-rocket"], recipes["rocket-launcher"], recipes.lab, recipes.biolab = {enabled = true}, {enabled = true}, {enabled = true}, {enabled = true}
left.bioflux = 360
assert(plan() == "make capture rocket" and needs[1][1][2] == 1)
left["capture-robot-rocket"], left.bioflux = 1, 340
assert(plan():find("^capture") and needs[1][1][1] == "rocket-launcher")
tech["biter-egg-handling"] = {researched = true}
st.capture.fed, st.capture.e, st.capture.step = 1, {valid = true, name = "captive-biter-spawner"}, "captive"
left["capture-robot-rocket"], left.bioflux = 0, 240
assert(plan() == "research biolab" and B.first(st) == "biolab" and st.biolabs.want == 0, "the bill is paid: " .. st.biolabs.want)
assert(needs[1][1][2] == 12)
-- An hour before the nest runs out sixty pieces are ordered for it, and no rocket is made of the last ones.
do
  local was = game.tick
  st.capture.food, game.tick = 40, was + 60; plan(); assert(st.biolabs.want == 60 and Capture.fuel(st) < 41, "what lies here is for the rockets")
  left.bioflux = 0; plan(); assert(st.biolabs.want == 60 + 20 * 12, "food for the nest as well: " .. st.biolabs.want)
  left.bioflux = 60; plan(); for _, q in ipairs(needs) do assert(q[1][1] ~= "capture-robot-rocket", "its food is not for rockets") end
  st.capture.food, game.tick, left.bioflux = nil, was, 240; plan()
  -- Packs lie on Gleba all the time: after five minutes a full order of bioflux gets its rocket all the same.
  local silo = {valid = true, rocket_silo_status = defines.rocket_silo_status.rocket_ready}
  local t = {world = "gleba", first = 1, col = {silo = silo, stock_seen = {bioflux = 130}}}
  local b, have = st.biolabs, function() return 0 end
  local want, lies = b.want, b.lies
  b.want, b.lies = 300, game.tick
  assert(not B.pick(st, t, have, 900) and B.pick(st, t, have, 0).amount == 130)
  b.lies = game.tick - 18001; assert(B.pick(st, t, have, 900).amount == 130)
  t.col.stock_seen.bioflux = 60; assert(not B.pick(st, t, have, 0), "a handful is not worth it")
  b.want, b.lies = want, lies
  left.bioflux, game.tick, st.capture.food = 105, was + 60, 40; plan()
  local made; for _, q in ipairs(needs) do if q[1][1] == "capture-robot-rocket" then made = q[1][2] end end
  assert(made == 2, "of a hundred and five, sixty are the nest's: " .. tostring(made)); left.bioflux, game.tick, st.capture.food = 240, was, nil; plan()
end
tech.biolab, tech["effect-transmission"] = {researched = true}, {researched = true}
do   -- the row is known and does not work yet: bioflux before packs, and by the half hundred
  local silo = {valid = true, rocket_silo_status = defines.rocket_silo_status.rocket_ready}
  local t = {world = "gleba", first = 1, col = {silo = silo, stock_seen = {bioflux = 45}}}
  local b, none = st.biolabs, function() return 0 end
  local want, lies = b.want, b.lies
  b.want, b.lies = 300, game.tick
  assert(B.urgent(st) and B.pick(st, t, none, 900).amount == 45)
  st.bio_on = 1; assert(not B.urgent(st) and not B.pick(st, t, none, 900)); st.bio_on = nil
  b.want, b.lies = want, lies
end
left["capture-robot-rocket"], left.bioflux, left.lab, left["refined-concrete"], left["uranium-235"], left["uranium-fuel-cell"] = 12, 0, 6, 200, 18, 100
assert(plan() == "fetch eggs" and st.capture.eggs == 60)
left["uranium-fuel-cell"] = 5; assert(plan() ~= "reserve nuclear fuel", "the ships that burn it are far away"); tech["rocket-turret"] = {researched = true}; assert(plan() == "reserve nuclear fuel"); left["uranium-235"] = 23; assert(plan() == "fetch eggs", "the ore for more is as good")
left["uranium-fuel-cell"], left["uranium-235"] = 100, 18; plan()
left["biter-egg"] = 60
assert(plan() == "make biolab" and needs[#needs][1][1] == "biolab" and needs[#needs][1][2] == 6 and not st.capture.eggs)
left["biter-egg"], left.biolab, left["capture-robot-rocket"], left["uranium-235"], left.lab = 0, 6, 0, 0, 0
plan()
local function kinds() local n = {}; for _, q in ipairs(emitted) do n[q[1]] = (n[q[1]] or 0) + 1 end return n end
local k = kinds()
assert(k.biolab == 6 and k["bio-beacon"] == 7 and k["bio-feed"] == 3 and k["bio-drain"] == 4)
for i, q in ipairs(emitted) do assert(q[1] ~= "biolab" or i > 14, "beacons, chests and drains do not wait for the first lab") end
left.biolab = 0
for _, q in ipairs(st.bio_row.labs) do
  local inv = {get_item_count = function() return 4 end}
  q[1].e = {valid = true, status = 2, get_module_inventory = function() return inv end}; q[2].e = {valid = true}
end
plan()
recipes["productivity-module-2"], recipes["speed-module-2"] = {enabled = true}, {enabled = true}
plan()
assert(#modules == 0 and filter == AG and not st.bio_on, "no switch before the chests stand")
assert(st.bio_saves and needs[1][1][1] == "speed-module-2" and needs[1][1][2] == 14, "modules for the beacons are made meanwhile, and no ship takes them")
local filled = 0
for _, g in ipairs(st.bio_row.gaps) do
  g[1].e = {valid = true, get_module_inventory = function() return {get_item_count = function(n) return n == "speed-module-2" and filled or 0 end} end}
  if g.box then g.box.e = {valid = true, get_requester_point = function() return point end} end
end
plan(); plan()
assert(#modules == 7 and modules[1][1] == "beacon" and st.bio_saves, "the beacons first: modules for yield alone slow a lab down")
filled = 2; plan(); plan()
assert(#modules == 13 and modules[13][1] == "biolab" and not st.bio_saves)
assert(st.bio_on and filter == nil and point.trash_not_requested and st.bio_row.gaps[2].box.e.asked[AG] == 12)
assert(plan() == "working" and st.biolabs.worked)
assert(not B.short(st)); st.bio_row.labs[1].done = nil; assert(B.short(st), "uranium is for the labs until the last one stands"); st.bio_row.labs[1].done = true
st.blackout = true
plan(); game.tick = game.tick + 3601; plan()
assert(not st.bio_on and filter == AG, "the ordinary labs get theirs back")
-- A row begun on wooden poles gives ground all the same, and robots put better ones there first; without any pole there is none.
do
  local swapped, real, up = nil, surface.find_entity, E.upgrade
  E.upgrade = function(_, kind, list, to) swapped = {kind, #list, to["small-electric-pole"]} end
  surface.find_entity = function(n) return n ~= "medium-electric-pole" and {valid = true} or nil end
  local wood = {}; for i = 0, 12 do wood[i + 1] = {n = "small-electric-pole", x = 4 * i + 5.5, y = 5.5} end
  st.bio_row, st.biolabs, st.units, st.blackout = nil, nil, {{ents = wood}}, nil
  plan(); assert(st.bio_row and #st.bio_row.labs == 6 and swapped[1] == "bio-pole" and swapped[2] == 13 and swapped[3] == "medium-electric-pole", swapped and swapped[2])
  surface.find_entity = function(n) return not n:find("pole") and {valid = true} or nil end
  st.bio_row, st.biolabs, swapped = nil, nil, nil
  assert(plan() == "no free joint lab row" and not swapped)
  surface.find_entity, E.upgrade, st.units = real, up, nil
end
-- late in the way to Aquilo it no longer pays before the discovery, and pays again behind it
st.bio_row, st.biolabs, tech.captivity, st.blackout = nil, nil, nil, nil
tech["advanced-asteroid-processing"] = {researched = true}
assert(plan():find("too late"))
tech["planet-discovery-aquilo"] = {researched = true}
assert(plan() == "research captivity" and not B.first(st) and st.biolabs.goal == "captivity")
do   -- modules for the uranium mine wait until no kit for an inner planet does
  local N = require("nuclear")
  assert(not N.settled{} and not N.settled{trips = {{world = "gleba", step = "kit"}}})
  assert(N.settled{trips = {{world = "gleba", step = "build", col = {landed = 1}}, {world = "aquilo", step = "find"}}})
end
