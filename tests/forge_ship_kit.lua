-- Path: tests/forge_ship_kit.lua | Purpose: Unit tests for Fix B: early freighter hub, locked-part separation, colony-order kit piggybacking, hub-slot and processing-unit guards, and step.find delta loading.
package.path = "./?.lua;" .. package.path

defines = {
  inventory = {hub_main = 1, rocket_silo_rocket = 2, chest = 3, cargo_unit = 4, turret_ammo = 5},
  rocket_silo_status = {rocket_ready = 1, building_rocket = 2},
  cargo_destination = {station = 1, surface = 2},
  wire_connector_id = {circuit_red = 1},
}
table_size = function(t) local n = 0; for _ in pairs(t) do n = n + 1 end return n end
storage = {}

local techs = {
  ["space-platform-thruster"] = {researched = false},
  ["planet-discovery-vulcanus"] = {researched = false},
  ["planet-discovery-gleba"] = {researched = false},
}
local created_platforms = {}
local force_stub = {
  technologies = techs,
  recipes = {},
  create_space_platform = function(opts)
    local p = {valid = true, name = opts.name, hub = nil, space_location = {name = "nauvis"}}
    created_platforms[#created_platforms + 1] = p
    return p
  end,
}
game = {tick = 10000, surfaces = {nauvis = {}}, forces = {player = force_stub}}

local ITEM_SPEC = {
  ["space-platform-foundation"] = {weight = 20000, stack_size = 100},
  ["space-platform-starter-pack"] = {weight = 1000000, stack_size = 1},
  ["cargo-landing-pad"] = {weight = 1000000, stack_size = 1},
  ["asteroid-collector"] = {weight = 100000, stack_size = 10},
  thruster = {weight = 200000, stack_size = 10},
  ["gun-turret"] = {weight = 100000, stack_size = 50},
  ["solar-panel"] = {weight = 20000, stack_size = 50},
  accumulator = {weight = 20000, stack_size = 50},
  roboport = {weight = 100000, stack_size = 10},
  substation = {weight = 20000, stack_size = 50},
  ["storage-chest"] = {weight = 20000, stack_size = 50},
  ["medium-electric-pole"] = {weight = 20000, stack_size = 50},
  ["big-electric-pole"] = {weight = 20000, stack_size = 50},
  ["construction-robot"] = {weight = 20000, stack_size = 50},
  ["logistic-robot"] = {weight = 20000, stack_size = 50},
  ["transport-belt"] = {weight = 10000, stack_size = 100},
  ["underground-belt"] = {weight = 20000, stack_size = 50},
  ["fast-underground-belt"] = {weight = 20000, stack_size = 50},
  pipe = {weight = 5000, stack_size = 100},
  ["pipe-to-ground"] = {weight = 10000, stack_size = 50},
  inserter = {weight = 20000, stack_size = 50},
  ["fast-inserter"] = {weight = 20000, stack_size = 50},
  ["long-handed-inserter"] = {weight = 20000, stack_size = 50},
  ["bulk-inserter"] = {weight = 20000, stack_size = 50},
  ["passive-provider-chest"] = {weight = 20000, stack_size = 50},
  ["assembling-machine-2"] = {weight = 50000, stack_size = 50},
  ["chemical-plant"] = {weight = 100000, stack_size = 10},
  pumpjack = {weight = 50000, stack_size = 20},
  ["offshore-pump"] = {weight = 50000, stack_size = 20},
  ["electric-mining-drill"] = {weight = 20000, stack_size = 50},
  ["repair-pack"] = {weight = 10000, stack_size = 100},
  ["iron-gear-wheel"] = {weight = 10000, stack_size = 100},
  ["iron-plate"] = {weight = 1000, stack_size = 100},
  ["firearm-magazine"] = {weight = 10000, stack_size = 200},
  ["speed-module"] = {weight = 20000, stack_size = 50},
  ["processing-unit"] = {weight = 1000, stack_size = 100},
}
local RECIPES = {
  ["cargo-landing-pad"] = {ingredients = {{type = "item", name = "processing-unit", amount = 10}, {type = "item", name = "steel-plate", amount = 40}}, products = {{amount = 1}}},
  ["asteroid-collector"] = {ingredients = {{type = "item", name = "processing-unit", amount = 5}, {type = "item", name = "electric-engine-unit", amount = 8}}, products = {{amount = 1}}},
  ["solar-panel"] = {ingredients = {{type = "item", name = "steel-plate", amount = 5}}, products = {{amount = 1}}},
  thruster = {ingredients = {{type = "item", name = "steel-plate", amount = 10}}, products = {{amount = 1}}},
}
prototypes = {
  item = setmetatable({}, {__index = function(_, k) return ITEM_SPEC[k] or {weight = 20000, stack_size = 50} end}),
  recipe = setmetatable({}, {__index = function(_, k) return RECIPES[k] end}),
}

-- Minimal stubs for dependencies of expedition.lua
local logs = {}
local E_stub = {
  force = function() return force_stub end,
  surface = function() return game.surfaces.nauvis end,
  log = function(x) logs[#logs + 1] = x end,
  add = function(st, u)
    u.id = #st.units + 1
    u.bom = {}
    for n, q in pairs(u.extra or {}) do u.bom[n] = (u.bom[n] or 0) + q end
    st.units[u.id] = u
    st.queue[#st.queue + 1] = u.id
    return u
  end,
  cover = function() end,
  emit = function() end,
  reorder = function() end,
  free = function() return true end,
  claim = function() end,
  spot = function() end,
  ask = function() end,
}
local locked = {thruster = true, ["gun-turret"] = true}
local K_stub = {
  locked = function(n) return locked[n] or false end,
}
local missing_map, open_count = {}, 1
local S_stub = {
  solid = function(t) return t end,
  bill = function(ents) local b = {}; for _, e in ipairs(ents) do b[e.n] = (b[e.n] or 0) + 1 end return b end,
  lay = function() return 0 end,
  tend = function() return open_count end,
  missing = function() local m = {}; for k, v in pairs(missing_map) do m[k] = v end return m end,
  spare = function() end,
}
local Ship_stub = {
  AMMO = "firearm-magazine", REACH = 1500, leg = function() return 450 end,
  KEEP = 1000,
  SPARE = {["transport-belt"] = 20, ["repair-pack"] = 50},
  plan = function() return {{n = "asteroid-collector", x = 0, y = -10}, {n = "thruster", x = 0, y = 10}}, {} end,
}
local C_new_calls = 0
local C_stub = {
  PLANET = {},
  new = function(st, w)
    C_new_calls = C_new_calls + 1
    return {
      world = w,
      units = {{bom = {["cargo-landing-pad"] = 1}}, {bom = {roboport = 1, ["solar-panel"] = 24}}},
      queue = {1, 2},
    }
  end,
  bill = function(col, n)
    local b = {}
    for i = 1, n do for k, v in pairs(col.units[col.queue[i]].bom) do b[k] = (b[k] or 0) + v end end
    return b
  end,
  tick = function() end,
}

package.loaded.terrain = {ready = function() return true end}
package.loaded.engine = E_stub
package.loaded.router = {}
package.loaded.tech = K_stub
package.loaded.space = S_stub
package.loaded.ship = Ship_stub
package.loaded.hand = {stash = function() end}
package.loaded.colony = C_stub
package.loaded.blocks = {}
package.loaded.design = {}
package.loaded.frame = function() return {} end

local X = require("expedition")
local V = require("vulcanus")
local G = require("gleba")

assert(V.OPEN and V.OPEN[1][1] == "cargo-landing-pad" and V.OPEN[2][1] == "roboport", "Vulcanus OPEN starts with pad then roboport")
assert(G.OPEN and G.OPEN[1][1] == "cargo-landing-pad", "Gleba OPEN starts with pad")

local function make_hub(contents, empty_stacks)
  local items = {}
  for k, v in pairs(contents or {}) do items[k] = v end
  local inv = {
    get_item_count = function(n) return items[n] or 0 end,
    get_contents = function()
      local out = {}
      for k, v in pairs(items) do if v > 0 then out[#out + 1] = {name = k, count = v, quality = "normal"} end end
      return out
    end,
    count_empty_stacks = function() return empty_stacks end,
  }
  return {
    valid = true,
    request_missing_construction_materials = true,
    get_inventory = function() return inv end,
    _items = items,
    _set_empty = function(n) empty_stacks = n end,
  }
end

local function make_platform(h, ghosts)
  local g_list = {}
  for name, q in pairs(ghosts or {}) do
    for _ = 1, q do g_list[#g_list + 1] = {ghost_name = name} end
  end
  return {
    valid = true,
    hub = h,
    space_location = {name = "nauvis"},
    surface = {
      find_entities_filtered = function(opts)
        if opts and opts.type then return g_list end
        return {}
      end,
    },
  }
end

local function make_state(opts)
  opts = opts or {}
  local st = {
    t0 = 0,
    cfg = {plan_every = 30, planets = {"vulcanus"}},
    miles = opts.miles or {},
    orbit = opts.orbit or {step = "run"},
    hand = opts.hand or {c = {valid = true}},
    silo = {valid = true, position = {x = 0, y = 0}, rocket_parts = opts.rocket_parts or 0, rocket_silo_status = opts.silo_status or defines.rocket_silo_status.building_rocket, use_transitional_requests = true},
    units = {},
    queue = {},
    active = {},
    stock_seen = opts.stock or {},
    ghosted = opts.ghosted or {},
    pending = opts.pending or {},
    reserved = opts.reserved or {},
    dock = {},
    trips = opts.trips or {{world = "vulcanus", step = "find"}},
  }
  return st
end

-- 1. Processing unit cost & budget calculations.
assert(X.pu_cost("processing-unit") == 1, "PU itself costs 1")
assert(X.pu_cost("cargo-landing-pad") == 10, "landing pad costs 10 PU")
assert(X.pu_cost("asteroid-collector") == 5, "asteroid collector costs 5 PU")
assert(X.pu_cost("solar-panel") == 0, "solar panel costs 0 PU")

local st_pu = make_state{stock = {["processing-unit"] = 120, ["asteroid-collector"] = 1}, rocket_parts = 30}
local pu_have, pu_need = X.pu_budget(st_pu, {["asteroid-collector"] = 4, thruster = 1})
assert(pu_have == 150, "pu_have sums stock + silo rocket_parts, got " .. pu_have)
-- 4 collectors (400kg) + 1 thruster (200kg) = 1 rocket (50 PU) + 3 uncrafted collectors * 5 = 65 PU
assert(pu_need == 65, "pu_need sums ship rockets + uncrafted ship PU recipes, got " .. pu_need)

-- 2. Freighter hub starts on miles.space + orbit.step == "run" while thruster is STILL locked, and NOT while orbit is building.
local st1 = make_state{miles = {space = 10000}, orbit = {step = "build"}, stock = {["space-platform-starter-pack"] = 1}}
game.tick = 10200
X.tick(st1)
assert(st1.ship == nil, "hub does not start while science platform is still building")

st1.orbit.step, st1.orbit.up = "run", game.tick
game.tick = 10260
X.tick(st1)
assert(st1.ship and st1.ship.step == "pack", "hub draws as soon as white science flows and orbit runs, even with thruster locked")
-- Next tick: starter pack in stock -> platform created and enters starter.
game.tick = 10320
X.tick(st1)
assert(st1.ship.step == "starter" and #created_platforms == 1, "freighter platform ordered while thruster is still locked")

-- 2b. If starter pack is missing in s.step == "pack", queued starter-pack unit is promoted to index 1.
local st1b = make_state{miles = {space = 10000}, orbit = {up = 1, step = "run"}, stock = {}}
E_stub.add(st1b, {kind = "other", extra = {pipe = 1}})
local sp_u = E_stub.add(st1b, {kind = "cargo", own = "ship", extra = {["space-platform-starter-pack"] = 1}})
st1b.ship_parts = {["space-platform-starter-pack"] = 1}
st1b.ship = {step = "pack"}
game.tick = 10380
X.tick(st1b)
assert(st1b.queue[1] == sp_u.id and sp_u.first == true, "starter pack unit moved to front of queue and marked first")

-- 3. In s.step == "build", locked parts (thruster, gun-turret) stay out of freight and go into st.asleep,
--    while unlocked ship parts launch immediately AND ready kit items piggyback in the SAME rockets in colony order!
local h3 = make_hub({}, 59)
local p3 = make_platform(h3, {["space-platform-foundation"] = 30, thruster = 1, ["gun-turret"] = 4})
local st3 = make_state{
  miles = {space = 10000},
  orbit = {up = 1, step = "run"},
  stock = {
    ["space-platform-foundation"] = 30,
    ["cargo-landing-pad"] = 0,          -- NOT ready, must NOT be added during top_up
    roboport = 1,                       -- READY (100 kg, priority #2)
    ["medium-electric-pole"] = 12,      -- READY (240 kg, priority #3)
    ["transport-belt"] = 100,           -- READY (60 * 10kg = 600 kg, later priority)
    ["iron-plate"] = 500,               -- READY (200 * 1kg = 200 kg, later priority)
    ["processing-unit"] = 50,           -- tight PUs: piggybacking uses 0 extra rockets so still allowed!
  },
}
st3.ship = {step = "build", p = p3, ents = {}, tiles = {}, first = true}
missing_map = {["space-platform-foundation"] = 30, thruster = 1, ["gun-turret"] = 4}
open_count = 5
game.tick = 15000
X.tick(st3)
assert(st3.asleep and st3.asleep.thruster and st3.asleep["gun-turret"], "locked ship parts recorded in st.asleep")
assert(#st3.queue == 1, "exactly 1 ship rocket created (zero extra rockets for piggybacking), got " .. #st3.queue)
local r3 = st3.units[st3.queue[1]].extra
assert(r3["space-platform-foundation"] == 30, "rocket carries unlocked ship foundation")
assert(r3.thruster == nil and r3["gun-turret"] == nil, "locked ship parts do not enter freight rocket")
assert(r3["cargo-landing-pad"] == nil, "uncrafted landing pad is NOT added during top_up")
assert(r3.roboport == 1, "ready roboport piggybacks first in colony order")
assert(r3["medium-electric-pole"] == 12, "ready medium poles piggyback next in colony order")
-- Remaining weight on rocket: 1000kg - 30*20kg(600kg) - 100kg(roboport) - 240kg(12 poles) = 60kg -> 6 belts (60kg)!
assert(r3["transport-belt"] == 6, "remaining 60kg filled by 6 ready belts in order, got " .. tostring(r3["transport-belt"]))

-- 4. Hub slot reserve guard: with only 18 empty slots during build, top_up adds 0 new stacks,
--    but CAN still top up a partial stack already in the hub (0 new hub slots)!
local h4 = make_hub({["transport-belt"] = 20}, 18)
local p4 = make_platform(h4, {["space-platform-foundation"] = 20})
local st4 = make_state{
  miles = {space = 10000},
  stock = {roboport = 1, ["transport-belt"] = 100},
}
st4.ship = {step = "build", p = p4, ents = {}, tiles = {}}
local list4 = {{items = {["space-platform-foundation"] = 20}, w = 400000, slots = 1}}
local added4 = X.top_up(st4, list4, {["space-platform-foundation"] = 20}, {["space-platform-foundation"] = 20})
assert(list4[1].items.roboport == nil, "no new stack (roboport) added when hub is at 18-slot reserve")
assert(list4[1].items["transport-belt"] == 60 and added4 == 60, "existing partial belt stack topped up from 20 to 80 (60 kit + 20 ship spare) using 0 new hub slots, got " .. tostring(added4))

-- 5. PU guard on extra preload rockets:
--    When ship still needs 1 thruster rocket (50 PU) and we only have 80 PU total (< 50 + 50), preload does NOT launch.
local h5 = make_hub({}, 59)
local p5 = make_platform(h5, {thruster = 1})
local st5 = make_state{
  miles = {space = 10000},
  stock = {["processing-unit"] = 80, ["transport-belt"] = 100, pipe = 50, ["medium-electric-pole"] = 20},
}
st5.ship = {step = "build", p = p5, ents = {}, tiles = {}}
game.tick = 20000
local pre5 = X.preload(st5, {thruster = 1}, true)
assert(pre5 == 0 and #st5.queue == 0, "preload blocks extra kit rocket when PUs are needed for thruster")

--    With 110 PU (>= 50 thruster + 50 kit rocket), ready-only preload launches 1 kit rocket!
st5.stock_seen["processing-unit"] = 110
game.tick = 22000
local pre5b = X.preload(st5, {thruster = 1}, true)
assert(pre5b > 0 and #st5.queue == 1, "ready-only preload launches 1 kit rocket when surplus PUs >= 50")

-- 6. In s.step == "ready" waiting on planet-discovery-vulcanus, preload crafts/packs cargo-landing-pad ONLY when PU >= 50 + 10 = 60,
--    and launches 1 rocket at a time in colony order!
local h6 = make_hub({}, 59)
local p6 = make_platform(h6, {})
local st6 = make_state{
  miles = {space = 10000},
  stock = {["processing-unit"] = 55},  -- enough for rocket (50) but NOT rocket + landing-pad (60)!
}
st6.ship = {step = "ready", p = p6, ents = {}, tiles = {}}
game.tick = 30000
local pre6a = X.preload(st6, nil, false)
assert(pre6a > 0 and #st6.queue == 1, "preload launches non-PU colony items when PU=55")
assert(st6.units[st6.queue[1]].extra["cargo-landing-pad"] == nil, "landing pad skipped when pu_free=5 < 10")
assert(st6.units[st6.queue[1]].extra.roboport == 1, "next colony item (roboport) packed instead")

--    With PU = 65 (pu_free = 15 >= 10), cargo-landing-pad IS packed first!
local st6b = make_state{miles = {space = 10000}, stock = {["processing-unit"] = 65}}
st6b.ship = {step = "ready", p = p6, ents = {}, tiles = {}}
game.tick = 35000
local pre6b = X.preload(st6b, nil, false)
assert(pre6b == 1 and st6b.units[st6b.queue[1]].extra["cargo-landing-pad"] == 1, "landing pad packed first when pu_free >= 10")

--    Preload yields when a 2nd science platform is building (orbit.step ~= "run") or when planet tech is researched.
local st6c = make_state{miles = {space = 10000}, orbit = {step = "build"}, stock = {["processing-unit"] = 200}}
st6c.ship = {step = "ready", p = p6, ents = {}, tiles = {}}
game.tick = 40000
assert(X.preload(st6c, nil, false) == 0, "preload yields while a second science platform is building")

-- 7. iron-plate pre_iron guard prevents infinite re-sending when ship assembler consumes plates.
local h7 = make_hub({["iron-plate"] = 0}, 59)
local p7 = make_platform(h7, {})
local st7 = make_state{miles = {space = 10000}, stock = {["iron-plate"] = 500, ["space-platform-foundation"] = 20}}
local open_iron = 0
for _, q in ipairs(V.OPEN) do if q[1] == "iron-plate" then open_iron = open_iron + q[2] end end
st7.ship = {step = "build", p = p7, ents = {}, tiles = {}, pre_iron = open_iron}
local list7 = {{items = {["space-platform-foundation"] = 20}, w = 400000, slots = 1}}
X.top_up(st7, list7, {["space-platform-foundation"] = 20}, {["space-platform-foundation"] = 20})
assert(list7[1].items["iron-plate"] == nil, "pre_iron prevents re-sending iron-plate after ship assembler consumes it")

-- 8. step.find reuses t.col and subtracts already-loaded holds(st, n) from freight while keeping full t.kit!
prototypes.space_location = {nauvis = {solar_power_in_space = 300}, vulcanus = {solar_power_in_space = 600}}
techs["planet-discovery-vulcanus"].researched = true
local h8 = make_hub({["cargo-landing-pad"] = 1, roboport = 1, ["solar-panel"] = 24, ["firearm-magazine"] = 800, ["transport-belt"] = 80, ["repair-pack"] = 100}, 25)
local p8 = make_platform(h8, {})
local st8 = make_state{miles = {space = 10000}, stock = {["processing-unit"] = 400}}
st8.ship = {step = "ready", p = p8, ents = {}, tiles = {}, sped = true, slots = 0}
C_new_calls = 0
st8.trips[1].col = C_stub.new(st8, "vulcanus")
game.tick = 50040
-- A discovery can become actionable after a supply departure has been ordered.
st8.ship.to = "gleba"
X.tick(st8)
assert(st8.trips[1].step == "find" and #st8.queue == 0, "the ship is committed even before its location changes")
p8.space_location = nil
X.tick(st8)
assert(st8.trips[1].step == "find" and #st8.queue == 0, "finish the flight before packing")
p8.space_location = {name = "gleba"}
X.tick(st8)
assert(st8.trips[1].step == "find" and #st8.queue == 0, "a hauler above another planet is unavailable")
p8.space_location, st8.ship.to = {name = "nauvis"}, "nauvis"
X.tick(st8)
assert(C_new_calls == 1, "step.find reuses existing t.col instead of recreating colony")
assert(st8.trips[1].step == "kit", "step.find advances to kit")
assert(st8.trips[1].kit["cargo-landing-pad"] == 1 and st8.trips[1].kit["solar-panel"] == 24, "t.kit keeps full target counts for step.kit and step.settle")
-- Verify queued freight rockets do NOT re-request already-loaded landing pad, roboport, or solar panels!
for _, id in ipairs(st8.queue) do
  local ex = st8.units[id].extra
  assert(ex["cargo-landing-pad"] == nil, "already-loaded landing pad not sent again")
  assert(ex.roboport == nil, "already-loaded roboport not sent again")
  assert(ex["solar-panel"] == nil, "already-loaded solar panels not sent again")
end

-- A larger ship for a dim world can take the kit and the extra hull parts together.
do
  local st = make_state{miles = {space = 10000}}
  local inv = {["cargo-landing-pad"] = 1, roboport = 1, ["firearm-magazine"] = 1000, ["repair-pack"] = 50, ["transport-belt"] = 20}
  st.ship = {step = "ready", hauler = true, big = true, growing = game.tick, p = make_platform(make_hub(inv, 40), {["solar-panel"] = 6}), ents = {}, tiles = {}, sped = true, slots = 0}
  prototypes.space_location.vulcanus.solar_power_in_space = 150
  X.tick(st)
  local trip, panels = st.trips[1], 0
  for _, id in ipairs(st.queue) do panels = panels + (st.units[id].extra["solar-panel"] or 0) end
  assert(trip.step == "kit" and trip.kit["solar-panel"] == 24 and panels == 30, "six for the ship in addition to the twenty-four for the colony")
  st.queue = {}
  for n, q in pairs(trip.kit) do st.ship.p.hub._items[n] = q end
  X.tick(st)
  assert(trip.step == "kit", "do not board while the hull is unfinished")
  st.ship.growing = nil
  X.tick(st)
  assert(trip.step == "board", "board when the ship and kit are ready")
  prototypes.space_location.vulcanus.solar_power_in_space = 600
end

-- 9. Newly unlocked ship part (thruster) queues immediately while Wave 1 is still pending, without duplicating Wave 1 items.
techs["planet-discovery-vulcanus"].researched = false
locked.thruster = true
local h9 = make_hub({}, 59)
local p9 = make_platform(h9, {["space-platform-foundation"] = 30, thruster = 1})
local st9 = make_state{miles = {space = 10000}, stock = {["space-platform-foundation"] = 30, pipe = 20}}
st9.ship = {step = "build", p = p9, ents = {}, tiles = {}, first = true}
missing_map = {["space-platform-foundation"] = 30, thruster = 1}
open_count = 2
game.tick = 60000
X.tick(st9)
assert(#st9.queue == 1 and st9.ship.locked_seen and st9.ship.locked_seen.thruster, "Wave 1 queues unlocked foundation and tracks locked thruster")
-- Now thruster unlocks while Wave 1 is still in st9.queue (pending == 1).
locked.thruster = false
game.tick = 60060
X.tick(st9)
assert(#st9.queue == 2, "newly unlocked thruster queues immediately while Wave 1 is pending, got " .. #st9.queue)
local r_thr = st9.units[st9.queue[1]].extra
assert(r_thr.thruster == 1 and r_thr["space-platform-foundation"] == nil, "fresh rocket carries thruster without duplicating Wave 1 foundation")

-- 10. Launching the final ship rocket refreshes st.ship.sent so mid-air items are not immediately duplicated.
local h10 = make_hub({}, 59)
local p10 = make_platform(h10, {thruster = 1})
local st10 = make_state{miles = {space = 10000}, stock = {}, silo_status = defines.rocket_silo_status.rocket_ready}
st10.silo.get_inventory = function() return {get_contents = function() return {} end, is_empty = function() return false end} end
st10.silo.launch_rocket = function() return true end
st10.ship = {step = "build", p = p10, ents = {}, tiles = {}, first = true, sent = 50000}
st10.launch = 1
missing_map = {thruster = 1}
open_count = 1
game.tick = 70020
X.tick(st10)
assert(st10.launch == 0 and st10.ship.sent == 70020, "launch refreshes st.ship.sent")
assert(#st10.queue == 0, "mid-air thruster is not duplicated immediately after launch")

-- 10b. While the hauler is built and the way is still studied, home is asked for the colony's things: once each, less what is aboard or has been sent, and no longer once the kit is packed.
local h10b = make_hub({["solar-panel"] = 30, ["medium-electric-pole"] = 5}, 59)
local st10b = make_state{miles = {space = 10000}}
st10b.ship = {step = "build", p = make_platform(h10b, {["medium-electric-pole"] = 5}), ents = {}, tiles = {}, pre = {roboport = 4}}
local function cargo10() local o = {}; for _, q in ipairs(X.cargo(st10b) or {}) do assert(not o[q[1]], q[1] .. " twice"); o[q[1]] = q[2] end return o end
local c10 = cargo10()
assert(c10["cargo-landing-pad"] == 1 and c10["solar-panel"] == 72 - 30 and c10.roboport == 11 - 4 and c10["iron-plate"] == 1060, "what is aboard or sent is not asked for again")
assert(c10["medium-electric-pole"] == 24, "poles aboard that the ship itself waits for are not the colony's, got " .. tostring(c10["medium-electric-pole"]))
assert(X.cargo(st10b).quiet, "nobody holds back for it")
st10b.trips[1].kit = {}; assert(X.cargo(st10b) == nil, "from then on rockets ask")
st10b.trips[1].kit, st10b.hand.away = nil, true; assert(X.cargo(st10b) == nil, "nobody at home")

-- 11. The hauler, with ninety-nine slots: plates for its magazines first, then up to three rockets in line, the later ones of what lies ready, and nothing twice, not even what is in the air.
local function slots(h, n) local inv = h.get_inventory(); for i = 1, n do inv[i] = false end return h end
local h11 = slots(make_hub({}, 95), 99)
local st11 = make_state{miles = {space = 10000}, stock = {["processing-unit"] = 1000, ["iron-plate"] = 4000, ["solar-panel"] = 72, accumulator = 78, roboport = 12, ["steel-plate"] = 400}}
st11.ship = {step = "ready", hauler = true, p = make_platform(h11, {}), ents = {}, tiles = {}}
local total, tick = {}, 80000
for i = 1, 5 do
  tick = tick + 3000; game.tick = tick
  X.preload(st11, nil, false)
end
assert(#st11.queue == 3, "three rockets in line, got " .. #st11.queue)
-- all three go up and are still in the air: no item is ordered a second time
for round = 1, 60 do
  for _, id in ipairs(st11.queue) do for n, q in pairs(st11.units[id].extra) do total[n] = (total[n] or 0) + q end end
  st11.queue = {}
  tick = tick + 3000; game.tick = tick
  X.preload(st11, nil, false)
end
assert(total["iron-plate"] == 1000 + open_iron, "plates for magazines and the colony, once: " .. tostring(total["iron-plate"]))
assert(total["solar-panel"] == 72 and total.accumulator == 78, "the whole colony's panels and accumulators, once: " .. tostring(total["solar-panel"]) .. " " .. tostring(total.accumulator))

-- 12. Home lacks something of the second half: the hauler goes without it, but not without the first half and not at once.
techs["physical-projectile-damage-4"] = {researched = true}
local function late(have, since)
  local st = make_state{miles = {space = 10000}, trips = {{world = "vulcanus", step = "kit", kit = {roboport = 2, ["refined-concrete"] = 80}, core = {roboport = 2}, kit_t = 0, col = C_stub.new(nil, "vulcanus")}}}
  st.pairs = {}
  st.ship = {step = "ready", hauler = true, sped = true, slots = 0, p = make_platform(slots(make_hub(have, 40), 99), {}), ents = {}, tiles = {}, sent = game.tick - since}
  E_stub.add(st, {kind = "freight", extra = {["refined-concrete"] = 80}})
  X.tick(st)
  return st
end
game.tick = 200040
local st12 = late({roboport = 2}, 20000)
assert(st12.trips[1].step ~= "kit" and #st12.queue == 0 and st12.trips[1].kit["refined-concrete"] == 0, "goes without what home lacks")
assert(late({roboport = 1}, 20000).trips[1].step == "kit", "not without the first half")
assert(late({roboport = 2}, 5000).trips[1].step == "kit", "not at once")

print("ok")
