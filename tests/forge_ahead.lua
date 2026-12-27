-- Path: tests/forge_ahead.lua | Purpose: Steel is gathered from a standing belt only, for as long as something known still takes it, and cargo is never ordered twice.
package.path = "./?.lua;" .. package.path
local R = {
  ["rocket-silo"] = {{"steel-plate", 1000}, {"pipe", 100}}, pipe = {{"iron-plate", 1}}, ["copper-cable"] = {{"copper-plate", 1}, y = 2},
  ["space-platform-foundation"] = {{"steel-plate", 20}, {"copper-cable", 20}}, ["space-platform-starter-pack"] = {{"space-platform-foundation", 60}, {"steel-plate", 20}},
}
table_size = function(t) local n = 0; for _ in pairs(t) do n = n + 1 end return n end
defines = {inventory = {chest = 1, hub_main = 2}, wire_connector_id = {}, entity_status = {}, direction = {}}
prototypes = {recipe = {}, entity = {}, item = {}, technology = {}}
for n, r in pairs(R) do
  local i = {}
  for k, q in ipairs(r) do i[k] = {type = "item", name = q[1], amount = q[2]} end
  prototypes.recipe[n] = {ingredients = i, products = {{type = "item", name = n, amount = r.y or 1}}}
end
game = {tick = 0, surfaces = {}, forces = {player = {}}}
storage = {}
local locked = {}
package.loaded.terrain = {ready = function() return true end}
package.loaded.engine = {LATER = 1000, surface = function() return {find_entity = function() end} end, log = function() end}
package.loaded.tech = {locked = function(n) return locked[n] or false end}
package.loaded.ship = {plan = function() error("no ship is wanted") end}
package.loaded.blocks, package.loaded.frame = {}, function() end
local A, S = require("ahead"), require("space")

local n, bar = 4, 6
local belt = {valid = true, type = "transport-belt", get_transport_line = function(k) return {get_item_count = function() return k == 1 and n or 0 end} end}
local chest = {valid = true, type = "container", get_inventory = function() return setmetatable({get_bar = function() return bar end, set_bar = function(b) bar = b end}, {__len = function() return 32 end}) end}
local lane = {}
local line, second = {item = "steel-plate", tap = true, trunk_drawn = true, trunk = {}, lane = lane}, {item = "steel-plate", trunk_drawn = true, trunk = {}, lane = lane}
for i = 1, 20 do line.trunk[i], second.trunk[i] = {n = "transport-belt", e = belt, x = 300, y = 0}, {n = "transport-belt", e = belt, x = 130 - i, y = 0} end
local put
local function counter(run, item, n) assert(item == "steel-plate" and n == 3 and not put); put = run end
local tap = {{kind = "tap", tag = "steel-plate", done = 1, ents = {{n = "passive-provider-chest", bar = 6, e = chest, x = 30, y = 10}}}}
local st = {hand = {}, miles = {blue = 1}, cfg = {plan_every = 30, order = {}}, stock_seen = {["steel-plate"] = 500, ["copper-cable"] = 100, ["space-platform-foundation"] = 25}, reserved = {["space-platform-foundation"] = 25}, wip = {}, built = {tap = 1},
  units = tap, designs = {{mall = {x = 0, y = 0}, lines = {["steel1.1"] = line, ["steel1.2"] = second}, taps = {["steel-plate"] = {drawn = true}, ["copper-plate"] = {}, ["iron-plate"] = {}}}}, queue = {2, 3, 4}}
st.units[2] = {id = 2, kind = "c-silo", bom = {["rocket-silo"] = 1}}
st.units[3] = {id = 3, kind = "cargo", bom = {["space-platform-foundation"] = 25}, keep = {["space-platform-foundation"] = 25}}
st.units[4] = {id = 4, kind = "cargo", bom = {["space-platform-starter-pack"] = 1}, keep = {}}

A.tick(st, counter)
-- a silo, 85 tiles and the pack itself, less what lies about; the 25 tiles there belong to a piece that is already on its way
assert(st.ahead.want["steel-plate"] == 1000 + 85 * 20 + 20 - 500, st.ahead.want["steel-plate"])
assert(st.ahead.want["copper-plate"] == 800, st.ahead.want["copper-plate"])
assert(st.ahead.tiles == 85 and bar == 33, "a standing belt opens the chest")
assert(#put == 8 and put[1].x == 110, "the line without a tap gets chests where it passes the mall")
st.ring = {on = true, n = {["steel-plate"] = 5}, top = {["steel-plate"] = 55}}; A.tick(st, counter)
assert(bar == 6, "the loop of the mall comes before what is saved up")
st.ring.n["steel-plate"] = 50; A.tick(st, counter)
assert(bar == 33, "and what it leaves is saved")
n = 2; game.tick = 300; A.tick(st, counter)
assert(bar == 6, "a moving belt belongs to those on the bus")
n = 4; game.tick = 2400; st.stock_seen = {["steel-plate"] = 9000, ["copper-cable"] = 9000}; A.tick(st, counter)
assert(bar == 6 and not st.ahead.want["steel-plate"], "enough is enough")

-- tiles ahead only from steel nobody else is after
assert(A.order(st, {["steel-plate"] = 1000, ["copper-plate"] = 1000}) == nil)
assert(A.order(st, {["steel-plate"] = 1200, ["copper-plate"] = 1000})[1][2] == 10)
assert(A.order(st, {["steel-plate"] = 9000, ["copper-plate"] = 9000, ["space-platform-foundation"] = 7})[1][2] == 37)
locked["space-platform-foundation"] = true
assert(A.order(st, {["steel-plate"] = 9000, ["copper-plate"] = 9000}) == nil)
-- what flies next opens the chest beside a moving belt, for as long as it is short of it, and the loop still comes first
n = 2; game.tick = 4500; st.stock_seen = {["steel-plate"] = 500}; st.cargo = {{"rocket-silo", 1}}; st.queue = {}; A.tick(st, counter)
assert(bar == 33 and st.ahead.fly["steel-plate"] == 500, "cargo opens the chest")
st.ahead.fly = nil  -- a save made before the cargo forecast was added
A.tick(st, counter)
assert(st.ahead.fly["steel-plate"] == 500 and bar == 33, "refresh an older forecast on resume")
st.ring.n["steel-plate"] = 5; A.tick(st, counter); assert(bar == 6, "not before the loop has some")
st.ring.n["steel-plate"] = 50; st.cargo = nil; st.queue = {5}; st.units[5] = {id = 5, kind = "freight", bom = {["steel-plate"] = 800}}; game.tick = 6600; A.tick(st, counter)
assert(bar == 33, "a rocket in line does as well")
st.stock_seen["steel-plate"] = 900; game.tick = 8700; A.tick(st, counter); assert(bar == 6, "until there is enough")
st.queue = {}; n = 4
-- Tiles nobody asks for wait while structures are short; tiles somebody asks for do not.
locked["space-platform-foundation"] = nil
local T, L, tbar = "space-platform-foundation", "low-density-structure", 3
st.part_chest = {{T, {valid = true, unit_number = 7, get_inventory = function() return {get_bar = function() return tbar end, set_bar = function(b) tbar = b end} end}, 0, 0}}
local function look(tiles, lds, more) st.stock_seen = {["steel-plate"] = 9000, [T] = tiles, [L] = lds}; st.standing_more = more; game.tick = game.tick + 2100; A.tick(st, counter); return tbar end
assert(look(400, 0) == 1 and A.order(st, {["steel-plate"] = 9000, ["copper-plate"] = 9000}) == nil, "enough tiles and no structures")
assert(look(400, 0) == 1 and look(400, 500) == 3, "open again as it was once there are structures")
assert(look(400, 0, {{T, 350}}) == 3, "the next ship asks for them")
assert(look(60, 0) == 3, "a few are always kept")
st.cfg.tile_hold = false; assert(look(400, 0) == 3); st.cfg.tile_hold = nil
locked[L] = true; assert(look(400, 0) == 3, "nobody can make structures yet")
print("ok")
