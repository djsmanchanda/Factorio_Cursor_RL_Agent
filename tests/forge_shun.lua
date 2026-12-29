-- Path: tests/forge_shun.lua | Purpose: A mall machine that gave a thing up does not get the same order again while another stands idle (mrp.lua).
package.path = "./?.lua;" .. package.path
script, defines = {}, {inventory = {chest = 1, crafter_input = 2}, entity_status = {item_ingredient_shortage = 9}}
storage = {F = {}}
game = {tick = 100000, forces = {player = {worker_robots_storage_bonus = 0, worker_robots_speed_modifier = 0, recipes = {}}}}
package.loaded.ring = {room = function() return {}, {} end, QUEUE = 1}
local M = require("mrp")
local function machine() return {m = {valid = true, products_finished = 0, set_recipe = function() return {} end}, ins = {}, speed = 1, t = 10, pair = {}} end
local a, b = machine(), machine()
local st = {cfg = {batch_seconds = 10, batch_load = 16, min_batch = {}, stuck_ticks = 2400}, wip = {}, rate = {}, bench = {}, pass = 0, pairs = {{req = {valid = true}, a, b}},
  recipes = {biolab = {t = 10, y = 1, i = {lab = 1}}}}
local function order() a.job, b.job = nil, nil; M.plan(st, {{{"biolab", 1}}}, {lab = 1}); assert((a.job ~= nil) ~= (b.job ~= nil)); return a.job and a or b end
local first = order()
assert(order() == first, "the one that is set to it already")
first.shun = {biolab = game.tick}
local other = order(); assert(other ~= first, "it gave the same thing up a moment ago")
other.shun = {biolab = game.tick}; order()                          -- (both did: somebody has to try)
other.shun, game.tick = nil, game.tick + M.SHUN + 1; first.shun = {biolab = 100000}; other.recipe = nil
assert(order() == first, "and after a while it may try again")
print("ok")
-- An order whose missing part is in the engineer's bag is not taken back.
do
  local bag = {["biter-egg"] = 10}
  local s = {hand = {c = {valid = true, get_main_inventory = function() return {get_item_count = function(n) return bag[n] or 0 end} end}}}
  assert(M.carried(s, {["biter-egg"] = 10, ["uranium-235"] = 1})); assert(not M.carried(s, {["biter-egg"] = 11})); assert(not M.carried(s, {}))
  s.hand.away = true; assert(not M.carried(s, {["biter-egg"] = 10}), "he is on another planet"); assert(not M.carried({}, {["biter-egg"] = 1}))
end
print("bag ok")
