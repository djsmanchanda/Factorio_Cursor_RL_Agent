-- Path: tests/forge_workshop_plan.lua | Purpose: The pieces of the workshop, the early and the later ones, do not stand on each other (see test_forge_benches.py). Run in forge/belt.
package.path = "./?.lua;" .. package.path
script = {register_metatable = function() end}
local any = setmetatable({}, {__index = function() return setmetatable({}, {__index = function() return 0 end}) end})
defines, prototypes, storage, game = any, any, {}, {tick = 0}
local BIG = {["oil-refinery"] = 5, ["chemical-plant"] = 3, ["assembling-machine-2"] = 3, ["storage-tank"] = 3}
package.loaded.engine = {size = function(n) local s = BIG[n] or 1; return s, s end}
for _, m in ipairs{"terrain", "router", "design", "pipenet", "blocks", "ring"} do package.loaded[m] = {} end
package.loaded.tech = {locked = function() return false end}
local W, frame = require("workshop"), require("frame")
local floor = math.floor
for _, deep in ipairs{true, false} do for _, vent in ipairs{true, false} do for rot = 0, 3 do
  local F = frame(nil, 100, 50, rot)
  local o, at, n = W.plan(F, deep, vent), {}, 0
  local x0, y0, w0, h0 = F:rect(W.X, W.Y, W.W, deep and W.DEEP or W.H)
  local lists = {o.pipes, o.works}
  for _, q in ipairs(o.later) do lists[#lists + 1] = q.works end
  for _, l in ipairs(lists) do for _, e in ipairs(l) do
    n = n + 1
    local s = BIG[e.n] or 1
    for x = floor(e.x - s / 2 + 0.01), floor(e.x + s / 2 - 0.01) do for y = floor(e.y - s / 2 + 0.01), floor(e.y + s / 2 - 0.01) do
      local k = x * 4096 + y
      assert(not at[k], (e.recipe or e.n) .. " on " .. tostring(at[k]) .. (deep and " deep" or ""))
      at[k] = e.recipe or e.n
      assert(x >= x0 and x < x0 + w0 and y >= y0 and y < y0 + h0, (e.recipe or e.n) .. " outside")
    end end
  end end
  -- the gas for the solid fuel comes from the tank: its mouth, the dive and the plant's first inlet lie in one line
  local px, py = F:tile(8, 12); local ex, ey = F:tile(15, 12); local ix, iy = F:tile(16, 12)
  assert((at[px * 4096 + py] == "pipe-to-ground") == vent and (at[ex * 4096 + ey] == "pipe-to-ground") == vent)
  assert(not vent or at[ix * 4096 + iy] == "solid-fuel-from-petroleum-gas")
end end end
print("ok")
