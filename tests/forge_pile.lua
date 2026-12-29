-- Path: tests/forge_pile.lua | Purpose: The reactor plant for home: nothing overlaps, water and heat reach every exchanger, steam every turbine, power everything that takes some.
script = {register_metatable = function() end}
defines = {}
local SZ = {["nuclear-reactor"] = {5, 5}, ["heat-exchanger"] = {3, 2}, ["steam-turbine"] = {3, 5}, substation = {2, 2}}
local function size(n, d) local s = SZ[n] or {1, 1}; if (d or 0) % 8 == 4 then return s[2], s[1] end return s[1], s[2] end
package.loaded.engine = {size = size}
for _, m in ipairs{"design", "router", "terrain", "tech"} do package.loaded[m] = {} end
local frame, N = require("frame"), require("nuclear")
for rot = 0, 3 do
  local F = frame(nil, 0, 0, rot)
  local reactors, heat, boil, spin, wires, pipes, fuel = N.pile(F)
  assert(#reactors == 2 and #boil == 16 and #spin == 28 and #wires == 6)
  local at = {}
  local bx, by, bw, bh = F:rect(N.X, N.Y, N.W, N.H)
  local function rect(e) local w, h = size(e.n, e.d); return math.floor(e.x - w / 2 + 0.01), math.floor(e.y - h / 2 + 0.01), w, h end
  for _, l in ipairs{reactors, heat, boil, spin, wires, pipes, fuel} do for _, e in ipairs(l) do
    local x, y, w, h = rect(e)
    assert(x >= bx and y >= by and x + w <= bx + bw and y + h <= by + bh, e.n .. " outside its ground")
    for a = x, x + w - 1 do for b = y, y + h - 1 do local k = a .. "," .. b; assert(not at[k], e.n .. " on " .. tostring(at[k] and at[k].n) .. " at " .. k); at[k] = e end end
  end end
  local ix, iy = F:tile(N.X, 0)
  assert(not at[ix .. "," .. iy], "the way in for the water is free")
  -- the tile an exchanger or a turbine reaches out to: `along` its own axis and `side`ways, turned with it
  local function out(e, side, along)
    local q = math.floor((e.d or 0) / 4 + 0.5) % 4
    local x, y = side, along
    for _ = 1, q do x, y = -y, x end
    return at[math.floor(e.x + x) .. "," .. math.floor(e.y + y)]
  end
  local wet, todo = {}, {}
  local jx, jy = F:tile(-13, 0)
  todo[1] = assert(at[jx .. "," .. jy], "a pipe behind the way in"); wet[todo[1]] = true
  while #todo > 0 do
    local e = table.remove(todo)
    local near = {}
    if e.n == "pipe" then for _, d in ipairs{{1, 0}, {-1, 0}, {0, 1}, {0, -1}} do near[#near + 1] = at[math.floor(e.x) + d[1] .. "," .. math.floor(e.y) + d[2]] or false end
    else near = {out(e, 2, 0.5) or false, out(e, -2, 0.5) or false} end
    for _, o in ipairs(near) do if o and not wet[o] and (o.n == "pipe" or o.n == "heat-exchanger" and (e.n ~= "pipe" or out(o, 2, 0.5) == e or out(o, -2, 0.5) == e)) then wet[o] = true; todo[#todo + 1] = o end end
  end
  for _, e in ipairs(boil) do
    assert(wet[e], "an exchanger without water")
    assert((out(e, 0, 1.5) or {}).n == "heat-pipe", "an exchanger without heat")
    assert((out(e, 0, -1.5) or {}).n == "steam-turbine", "an exchanger without a turbine")
  end
  for _, e in ipairs(spin) do
    assert(not wet[out(e, 0, -3) or 0] or out(e, 0, -3).n == "heat-exchanger", "water in a turbine")
    assert(not wet[out(e, 0, 3) or 0] or out(e, 0, 3).n == "heat-exchanger", "water in a turbine")
  end
  local function near(e, r) for _, s in ipairs(wires) do if math.abs(s.x - e.x) < 9 + r and math.abs(s.y - e.y) < 9 + r then return true end end end
  for _, l in ipairs{spin, fuel} do for _, e in ipairs(l) do assert(near(e, 0.4), e.n .. " without a wire") end end
  for i = 2, #wires do local ok = false; for j = 1, #wires do if j ~= i then ok = ok or ((wires[i].x - wires[j].x) ^ 2 + (wires[i].y - wires[j].y) ^ 2) ^ 0.5 <= 18 end end; assert(ok) end
end
-- When it is due: with cells there and all but one of the inner planets settled, whatever comes after.
do
  game, package.loaded.tech.locked = {tick = 1600000}, function() return false end
  local v, g, f = {world = "vulcanus", step = "run", col = {landed = 1}}, {world = "gleba", step = "find"}, {world = "fulgora", step = "find"}
  local st = {cfg = {}, cells = {}, crew_up = true, stock_seen = {["uranium-fuel-cell"] = 20}, trips = {v, g, f, {world = "aquilo", step = "find"}}}
  assert(not N.due(st), "two planets still to come")
  g.step, g.col = "run", {landed = 1}; assert(N.due(st))
  st.stock_seen["uranium-fuel-cell"] = 19; assert(not N.due(st)); st.stock_seen["uranium-fuel-cell"] = 20
  st.pile = {}; assert(not N.due(st)); st.pile = nil
  st.trips = nil; assert(not N.due(st))
end
print("pile: ok")
