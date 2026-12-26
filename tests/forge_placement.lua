-- Path: tests/forge_placement.lua | Purpose: Rejected drawings leave the previous grid intact, and heat can cross tile zero.
defines = {inventory = {}}
local tile = {tile_width = 1, tile_height = 1, heating_energy = 1}
prototypes = {entity = {pumpjack = {tile_width = 3, tile_height = 3}, pipe = tile, ["pipe-to-ground"] = tile,
  inserter = tile, ["requester-chest"] = tile, ["medium-electric-pole"] = tile}}
for _, k in ipairs{"blocks", "frame", "tech", "hand", "handoff", "manifest"} do package.loaded[k] = {} end
local function corridor(x, y) return y == 0 and x > 0 end
local T = {R = 100, bad = {}, hot = {}, clear = corridor, firm = corridor, thin = function() return false end,
  ready = function() return true end, survey = function() end, raw = function() return nil, nil, 100, 201 end,
  trunks = function() return {} end, any_ore = function() return 0 end}
package.loaded.terrain = T
local E, D, C = require("engine"), require("design"), require("colony")
local function key(x, y) return x * 4096 + y end
local function well(x, y) return {position = {x = x + 0.5, y = y + 0.5}, amount = 300000} end
local wells = {well(16, 1)}
E.surface = function() return {find_entities_filtered = function() return wells end} end
local st = {occ = {}, fl = {}, ug = {}, wells = {}, grid = {}, queue = {}, units = {}, planned = {}}
local function unchanged()
  local before, journal = {}, st.journal
  for _, name in ipairs{"occ", "fl", "ug", "wells", "journal"} do
    before[name] = {}
    for k, v in pairs(st[name] or {}) do before[name][k] = v end
  end
  return function()
    assert(st.journal == journal, "replaced outer journal")
    for name, old in pairs(before) do
      for k, v in pairs(st[name] or {}) do assert(old[k] == v, "unexpected " .. name .. " at " .. k) end
      for k, v in pairs(old) do assert(st[name][k] == v, "lost " .. name .. " at " .. k) end
    end
  end
end
-- Inspect local planners without exporting test hooks in the mod.
local function upvalue(fn, name)
  for i = 1, math.huge do
    local k, v = debug.getupvalue(fn, i)
    assert(k, name)
    if k == name then return v end
  end
end

local case = arg[1]
if case == "geyser" or case == "relay" then
  local relay = D.relay
  if case == "geyser" then wells = {well(6, 7)} -- no outlet on the corridor
  else D.relay = function() assert(next(st.ug)); return false end end
  local check = unchanged()
  local ok, why = C.wells(st, "acid", "geyser", 1, 1, 0)
  assert(not ok and why == (case == "geyser" and "no geyser" or "acid too far"))
  check()
  D.relay, E.emit = relay, function() end
  wells = {well(6, 7), well(16, 1)}
  assert(C.wells(st, "acid", "geyser", 1, 1, 0))
  assert(not st.occ[key(6, 7)] and not st.fl[key(6, 7)])
  assert(st.occ[key(16, 1)] and st.fl[key(16, 1)] and next(st.ug))
elseif case == "sealed" or case == "wide" or case == "foreign" then
  local P = require("pipenet")
  local limit = P.LIMIT
  local o = {crude = {{n = "pipe", x = 0.5, y = 0.5}}, jacks = {{jack = {x = -2.5, y = 1.5}, pipes = {}}}}
  st.journal = {}
  E.claim(st, o.crude)
  E.set(st, "fl", key(16, 1), "prior")
  local mark = #st.journal
  if case == "sealed" then st.occ[key(1, 0)] = "reserved"
  elseif case == "foreign" then E.claim(st, {{n = "pipe", x = 1.5, y = 1.5}})
  else P.LIMIT = 10 end
  local check = unchanged()
  local n, why = D.more_oil(st, o, 1)
  assert(not n and why == "field" and #o.jacks == 1)
  check()
  E.rollback(st, mark)
  st.occ[key(1, 0)], P.LIMIT = nil, limit
  assert(D.more_oil(st, o, 1) == 1 and #o.jacks == 2)
  assert(st.occ[key(16, 1)] and st.fl[key(1, 0)] and next(st.ug))
  E.rollback(st, mark)
  assert(st.fl[key(16, 1)] == "prior")
  assert(st.occ[0] and st.fl[0] and not next(st.ug) and not st.occ[key(16, 1)])
elseif case == "hangar" or case == "alternate" then
  local hangar = upvalue(require("fleet").robots, "hangar")
  st.ports, st.posts = {{x = 0, y = 0, k = 1}}, {{active = true}}
  local last = 3
  T.clear = function(x, y)
    return y == -2 and (x >= 2 and x <= last or case == "alternate" and x >= -5 and x <= -3)
  end
  if case == "hangar" then
    local check = unchanged()
    assert(not hangar(st) and #st.units == 0)
    check()
    last = 4
    local unit = assert(hangar(st))
    assert(#unit.ents == 3 and st.occ[key(2, -2)] and st.occ[key(3, -2)] and st.occ[key(4, -2)])
  else
    local unit = assert(hangar(st), "a pole fits on the opposite side")
    assert(unit.ents[1].x < 0 and not st.occ[key(2, -2)] and not st.occ[key(3, -2)])
  end
elseif case == "heat" then
  local heat = upvalue(upvalue(require("aquilo").design, "draw"), "heat")
  for _, y in ipairs{1, 0} do for _, width in ipairs{1, 3} do
    local left = -(width + 1) / 2
    local layout = {{n = "inserter", x = left + 0.5, y = y + 0.5}}
    local power = {{n = "heat-pipe", x = left + width + 1.5, y = y + 0.5}}
    st.occ = {[key(left, y)] = true, [key(left + width + 1, y)] = true}
    local pipes = assert(heat(st, layout, power, {}))
    assert(#pipes == width, "expected " .. width .. " heat pipes at y=" .. y .. ", got " .. #pipes)
    for x = left + 1, left + width do assert(st.occ[key(x, y)]) end
  end end
else error(case) end
