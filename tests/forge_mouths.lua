-- Path: tests/forge_mouths.lua | Purpose: A belt keeps off the tile that a dead end of another belt points at (see test_forge_liner.py).
package.path = "./?.lua;" .. package.path
local big = setmetatable({}, {__index = function() return 0 end})
package.loaded.terrain = {hot = {}, bad = {}, trunks = function() return {} end, raw = function() return nil, nil, 512, 1024 end, firm = function() return true end, thin = function() return false end, any_ore = function() return 0 end,
  clear = function() return true end}
local R = require("router")
local function run(mouth, walls)
  local st = {occ = walls or {}, ug = {}, ugb = {}, fl = {}, mouth = mouth}
  return R.belt(st, 100, 120, 1, 100, 100, 1)
end
local function on(e, x, y) for _, q in ipairs(e) do if q.n == "transport-belt" and math.floor(q.x) == x and math.floor(q.y) == y then return true end end return false end
local free = assert(run(nil), "an old save knows of no mouths")
assert(on(free, 100, 110), "straight ahead")
local e = assert(run({[100 * 4096 + 110] = true}))
assert(not on(e, 100, 110), "a dead end pushes its plates onto that tile")
assert(on(assert(run({[100 * 4096 + 100] = true})), 100, 100), "the goal itself is meant to be reached")
print("ok")
