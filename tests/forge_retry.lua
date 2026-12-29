-- Path: tests/forge_retry.lua | Purpose: An order goes back to the mall machine that is set to it, and waits for what the engineer carries (mrp.lua).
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
assert(order() == first, "the one that is set to it already: it keeps what has come so far")
print("ok")
-- An order whose missing part is in the engineer's bag is not taken back.
do
  local bag = {["biter-egg"] = 10}
  local s = {hand = {c = {valid = true, get_main_inventory = function() return {get_item_count = function(n) return bag[n] or 0 end} end}}}
  assert(M.carried(s, {["biter-egg"] = 10, ["uranium-235"] = 1})); assert(not M.carried(s, {["biter-egg"] = 11})); assert(not M.carried(s, {}))
  s.hand.away = true; assert(not M.carried(s, {["biter-egg"] = 10}), "he is on another planet"); assert(not M.carried({}, {["biter-egg"] = 1}))
end
print("bag ok")
