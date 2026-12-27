-- Path: tests/forge_packbelt.lua | Purpose: Plates that got onto a belt for packs are taken off and stored; packs stay (see test_forge_liner.py).
local kinds = {["military-science-pack"] = "tool", ["iron-plate"] = "item", ["copper-plate"] = "item"}
prototypes = {item = setmetatable({}, {__index = function(_, n) return kinds[n] and {type = kinds[n]} end})}
game = {tick = 1200}
local logs, tiles, store, room = {}, {}, {}, 1e9
local net = {insert = function(q) local n = math.min(room, q.count); room = room - n; store[q.name] = (store[q.name] or 0) + n; return n end,
  remove_item = function(q) store[q.name] = store[q.name] - q.count; return q.count end}
package.loaded.blocks = {FEED = 8}
package.loaded.engine = {log = function(e) logs[#logs + 1] = e end, force = function() return "player" end,
  surface = function() return {find_entities_filtered = function(f) return {tiles[f.position[1] .. "," .. f.position[2]]} end, find_logistic_network_by_position = function() return net end} end}
local P = require("packbelt")
local function belt(items)
  local line = {get_contents = function() local l = {}; for n, q in pairs(items) do if q > 0 then l[#l + 1] = {name = n, count = q} end end return l end,
    remove_item = function(q) local n = math.min(q.count, items[q.name]); items[q.name] = items[q.name] - n; return n end}
  return {valid = true, type = "transport-belt", items = items, get_max_transport_line_index = function() return 1 end, get_transport_line = function() return line end}
end
local F = {at = function(_, x, y) return x, y end}
local last, mid, fork = belt{["iron-plate"] = 1, ["copper-plate"] = 3}, belt{["military-science-pack"] = 4, ["iron-plate"] = 2}, belt{["iron-plate"] = 4}
tiles["10.5,3.5"] = last      -- two labs: the feed begins at 4 * 2 + 2, lane 1 at 2 + 1
local st = {campus_t = 1, cfg = {plan_every = 30}, mall = {{x = 0, y = 0}}, designs = {{labs = {{F = F, cells = 2}}}},
  D2 = {exports = {{k = 1, item = "military-science-pack", run = {{e = mid, x = 1, y = 2}, {e = nil}}, arm = {{e = fork, x = 3, y = 4}}}}}}
P.tick(st)
assert(last.items["iron-plate"] == 0 and last.items["copper-plate"] == 0 and mid.items["iron-plate"] == 0 and fork.items["iron-plate"] == 0, "nothing but packs is left")
assert(mid.items["military-science-pack"] == 4 and store["iron-plate"] == 7 and store["copper-plate"] == 3, "packs stay, plates are stored and none is lost")
assert(#logs == 1 and logs[1].taken["iron-plate"] == 7 and logs[1].from[1] == 1, "and where they got on is told")
P.tick(st); assert(#logs == 1, "a clean belt is left alone")
last.items["iron-plate"], room = 5, 2
P.tick(st); assert(last.items["iron-plate"] == 3 and store["iron-plate"] == 9, "no more than the chests take")
game.tick = 1300; P.tick(st); assert(last.items["iron-plate"] == 3, "looked at now and then only")
print("ok")
