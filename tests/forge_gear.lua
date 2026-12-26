-- Path: tests/forge_gear.lua | Purpose: The engineer's exoskeleton always finds its place, survives a flight and is made again when lost (see test_forge_gear.py).
package.path = "./?.lua;" .. package.path
storage, prototypes, game = {}, {item = {}, entity = {}, recipe = {}}, {tick = 0}
defines = {inventory = setmetatable({}, {__index = function(_, k) return k end})}
for _, n in ipairs{"mrp", "tech", "camp"} do package.loaded[n] = {} end
local logged = 0
package.loaded.engine = {log = function() logged = logged + 1 end}
local H = require("hand")
local SIZE = {["exoskeleton-equipment"] = {2, 4}, ["battery-equipment"] = {1, 2}, ["solar-panel-equipment"] = {1, 1}}
-- the grid of the armor as the game keeps it: without a place a piece takes the first free cells, row by row
local function new_grid()
  local g, cells = {equipment = {}}, {}
  local function can(n, x, y)
    for dx = 0, SIZE[n][1] - 1 do for dy = 0, SIZE[n][2] - 1 do
      if x + dx > 4 or y + dy > 4 or cells[(y + dy) * 5 + x + dx] then return false end
    end end
    return true
  end
  function g.get(p) return cells[p[2] * 5 + p[1]] end
  function g.put(q)
    local at = q.position
    if not at then for y = 0, 4 do for x = 0, 4 do if not at and can(q.name, x, y) then at = {x, y} end end end end
    if not at or not can(q.name, at[1], at[2]) then return nil end
    local e = {name = q.name}
    for dx = 0, SIZE[q.name][1] - 1 do for dy = 0, SIZE[q.name][2] - 1 do cells[(at[2] + dy) * 5 + at[1] + dx] = e end end
    g.equipment[#g.equipment + 1] = e
    return e
  end
  function g.take(q)
    for i, e in ipairs(g.equipment) do if e == q.equipment then table.remove(g.equipment, i) end end
    for k, e in pairs(cells) do if e == q.equipment then cells[k] = nil end end
    local name = q.equipment.name
    q.equipment.name = nil   -- (the game: what was taken out can no longer be read)
    return {name = name, count = 1}
  end
  return g
end
local function body()
  local bag, slot = {}, {valid_for_read = false}
  function slot.swap_stack(o) for _, k in ipairs{"valid_for_read", "name", "grid"} do slot[k], o[k] = o[k], slot[k] end end
  local main = {get_item_count = function(n) return bag[n] or 0 end, can_insert = function() return true end, insert = function(q) bag[q.name] = (bag[q.name] or 0) + q.count; return q.count end}
  local worn = {slot, insert = function(q) slot.valid_for_read, slot.name, slot.grid = true, q.name, new_grid(); return 1 end}
  return {valid = true, bag = bag, slot = slot, character_running_speed = 0.195, get_main_inventory = function() return main end,
    get_inventory = function() return worn end, remove_item = function(q) bag[q.name] = bag[q.name] - q.count; return q.count end}
end
local KIT = {["modular-armor"] = 1, ["exoskeleton-equipment"] = 1, ["battery-equipment"] = 2, ["solar-panel-equipment"] = 13}
local function has(c, n) local k = 0; for _, e in ipairs(c.slot.grid.equipment) do if e.name == n then k = k + 1 end end return k end
local function whole(c) return has(c, "exoskeleton-equipment") == 1 and has(c, "battery-equipment") == 2 and has(c, "solar-panel-equipment") == 13 end

-- the exoskeleton comes last, after every panel, and still fits
local h = {c = body()}
for _, n in ipairs{"modular-armor", "solar-panel-equipment", "battery-equipment", "exoskeleton-equipment"} do h.c.bag[n] = KIT[n]; H.equip({}, h) end
assert(whole(h.c) and h.geared and logged == 1)
-- once complete it is not announced again
H.equip({}, h); assert(logged == 1)

-- an armor filled up from an older save makes room: thirteen panels in the first free cells
local o = {c = body()}
o.c.bag["modular-armor"] = 1; H.equip({}, o)
for _ = 1, 13 do assert(o.c.slot.grid.put{name = "solar-panel-equipment"}) end
o.c.bag["exoskeleton-equipment"], o.c.bag["battery-equipment"] = 1, 2
for _ = 1, 3 do H.equip({}, o) end
assert(whole(o.c) and o.geared and (o.c.bag["solar-panel-equipment"] or 0) == 0)

-- a flight: another body, the same armor
local to = body()
H.dress(h.c, to); h.c = to
H.equip({}, h); assert(whole(to) and h.geared and logged == 2)
H.dress(body(), body())   -- (nothing worn: nothing happens)

-- a new body without it: it counts as missing again
h.c = body(); H.equip({}, h); assert(not h.geared)
-- on another planet nothing is asked for or changed
H.equip({outpost = true}, h); assert(not h.geared)
print("ok")
