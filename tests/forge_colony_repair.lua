-- Path: tests/forge_colony_repair.lua | Purpose: A started job can lose its belts to crafting before the builder reaches it.
game, storage, defines = {}, {}, {inventory = {}}
local stock = {}
local network = {get_contents = function() return stock end}
local surface = {find_logistic_network_by_position = function() return network end}
local pocket = {get_contents = function() return {} end}
for _, name in ipairs{"design", "blocks", "router", "fleet", "manifest", "handoff"} do package.loaded[name] = {} end
local function noop() end
package.loaded.terrain = {use = noop}
package.loaded.engine = {track = noop, surface = function() return surface end}
local making = {}
package.loaded.hand = {recipes = function() return {} end, tick = noop, triggers = noop, plan = noop, wip = function(_, o) for n, q in pairs(making) do o[n] = (o[n] or 0) + q end end}

local C = require("colony")
C.PLANET.aquilo = {MADE = {}, DIG = {}, DUG = {}}
local col = {
  world = "aquilo", cfg = {plan_every = 30}, landed = 1, crafts = true, base = {},
  hand = {out = {}, c = {valid = true, get_main_inventory = function() return pocket end}},
  dark = {}, ghosted = {}, queue = {}, active = {1, 2},
  units = {
    {placed = 30, ents = {{n = "pipe"}, {n = "transport-belt"}, {n = "fast-inserter"}}},
    {placed = 30, ents = {{n = "pipe", e = {valid = false}}, {n = "pipe", e = {valid = true}}}},
  },
}
local function check(tick, pipes, belts)
  game.tick = tick
  C.tick({t0 = 0}, col)
  local jobs = {}
  for _, job in ipairs(col.by_hand) do jobs[job.item] = (jobs[job.item] or 0) + job.n end
  assert(jobs.pipe == pipes and jobs["transport-belt"] == belts and not jobs["fast-inserter"], tick)
end
check(3630) -- exactly one minute
stock = {{name = "pipe", quality = "normal", count = 1}}
check(3660, 1, 1)
stock = {{name = "pipe", quality = "normal", count = 2}, {name = "transport-belt", quality = "normal", count = 1}}
check(3690)
-- What is being crafted is not asked for a second time, nor are the parts for it. (One tower was wanted and two were made.)
stock, making = {}, {pipe = 1, ["transport-belt"] = 1}
check(3690, 1)
making = {}
stock, col.hand.away = {}, true
check(3720)
col.hand.away, col.crafts = false, false
check(3750)
-- An older save kept the number of its requests where roads look for places for roboports.
col.slots = 7
C.tick({t0 = 0}, col)
assert(col.slots == nil and col.asks == 7, "preserve the old pad request count")
local places = {{{x = 5, y = 9}}}
col.slots = places
C.tick({t0 = 0}, col)
assert(col.slots == places and col.asks == 7, "keep roboport locations separate from pad requests")
-- Chambers take an egg each. With plates for two of five: none is begun and no egg fetched as long as eggs come from nests, two once the colony breeds its own.
C.PLANET.gleba = {MADE = {chamber = {}}, DIG = {}, DUG = {}, FRESH = {egg = true}}
package.loaded.hand.recipes = function() return {chamber = {i = {plate = 20, egg = 1}, y = 1}} end
local far = {world = "gleba", cfg = {plan_every = 30}, landed = 1, crafts = true, base = {}, hand = col.hand, dark = {}, ghosted = {}, active = {}, units = {}, queue = {}}
far.hand.away = false
for i = 1, 5 do far.units[i], far.queue[i] = {kind = "chamber", bom = {chamber = 1}, ents = {}}, i end
local function eggs(plates, breeds)
  stock, far.breeds = {{name = "plate", quality = "normal", count = plates}}, breeds
  C.tick({t0 = 0}, far)
  return far.wish.egg, far.fresh_due
end
local n, due = eggs(40, nil); assert(not n and due == false, "all of them at once from a nest")
n, due = eggs(40, true); assert(n == 2 and due == true, "as many as are paid for")
n, due = eggs(19, true); assert(not n and due == false)
n, due = eggs(100, nil); assert(n == 5 and due == true)
