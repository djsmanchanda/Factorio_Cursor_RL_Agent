-- Path: tests/forge_fiber.lua | Purpose: Exercise the real Gleba river layout and control a finite fiber order offline.
script = {register_metatable = function() end}
defines = {inventory = {hub_main = 1, cargo_landing_pad_main = 2, cargo_unit = 3},
  cargo_destination = {surface = 4}, entity_status = {no_fuel = 5}}
storage = {world = "gleba", F = {}}
game = {forces = {player = {technologies = {}, recipes = {}}}}
local sizes = {biochamber = 3, ["heating-tower"] = 3, ["assembling-machine-2"] = 3}
prototypes = {entity = setmetatable({}, {__index = function(_, n)
  return {tile_width = sizes[n] or 1, tile_height = sizes[n] or 1}
end})}
package.loaded.colony = {PLANET = {}}
package.loaded.design = {}
local frame, E, G, fiber = require("frame"), require("engine"), require("gleba"), require("fiber")
E.log = function() end
local function colony()
  return {cfg = {industrial_exports = true, planets = {"gleba", "aquilo"}}, world = "gleba", units = {}, planned = {},
    up = {}, occ = {}, fl = {}, role = {}, queue = {}, no_ports = true, stock_seen = {}}
end

-- Use the shipping drawing (including its poles and bioflux belts) without exporting a test hook.
local function river(F)
  for i = 1, math.huge do
    local name, fn = debug.getupvalue(G.draw, i)
    assert(name, "river missing")
    if name == "river" then return fn(F) end
  end
end
local function site(rot)
  local F, col = frame(nil, 71, -60, rot), colony()
  local o = river(F)
  for _, list in ipairs{o.belts, o.pipes, o.C, o.small, o.towers} do E.claim(col, list) end
  local u = E.add(col, {kind = "chamber", ents = {o.C.science}})
  col.up[u.id] = "science"
  return col, F, o
end

if arg[1] == "plan" then
  local col, F, o = site(tonumber(arg[2]))
  fiber.reserve(col, F)
  assert(col.fiber and not E.free(col, col.fiber.parts))
  fiber.draw(col)
  fiber.draw(col, F)
  assert(#col.queue == 3 and col.units[2].late and col.units[2].deps[1])
  local m, parts = col.units[2].ents[1], col.units[3].ents
  assert(not m.recipe and m.process == "carbon-fiber" and #parts == 7)
  local function key(x, y) return math.floor(x) * 4096 + math.floor(y) end
  local occupied = {}
  local function record(e)
    local radius = ((sizes[e.n] or 1) - 1) / 2
    for x = -radius, radius do for y = -radius, radius do
      local k = key(e.x + x, e.y + y)
      assert(not occupied[k], "overlap at " .. k)
      occupied[k] = e
    end end
    print(e.n, e.x, e.y, e.d or 0)
  end
  for _, list in ipairs{o.belts, o.pipes, o.C, o.small, o.towers, {m}, parts} do for _, e in pairs(list) do record(e) end end
  local d = {[0] = {0,-1}, [4] = {1,0}, [8] = {0,1}, [12] = {-1,0}}
  for _, e in ipairs(parts) do if e.d then
    local dx, dy = table.unpack(d[e.d])
    local src, dst = occupied[key(e.x+dx,e.y+dy)], occupied[key(e.x-dx,e.y-dy)]
    if e.role then
      assert((e.role == "fiber_mash" or e.role == "fiber_fuel") and not next(e.filter))
      assert(src.n == "fast-transport-belt" and dst == m)
    elseif e.filter == "spoilage" then assert(src == m and dst.n == "fast-transport-belt")
    elseif e.filter == "carbon" then assert(src.n == "requester-chest" and src.ask.carbon == 54 and dst == m)
    else assert(e.filter == "carbon-fiber" and src == m and dst.n == "passive-provider-chest") end
  end end
elseif arg[1] == "late" then
  -- The ground is kept, and nothing of it is built before the first science.
  local col, F = site(0)
  local n = #col.queue
  fiber.reserve(col, F)
  assert(col.fiber.parts and #col.queue == n)
  col.landed, col.hand, col.role.science = 1, {}, {valid = true, products_finished = 0}
  game.surfaces = {gleba = {}}
  fiber.tend(col); assert(#col.queue == n, "science first")
  col.hand.away, col.role.science.products_finished = true, 1
  fiber.tend(col); assert(#col.queue == n and not col.crew_for, "nobody is there, and nobody waits for it yet")
  -- With every other colony standing and nothing to do at home he goes back at once, not only when Aquilo is found.
  local was, home, techs, left, t0 = storage.F, {hand = {}, trips = {{world = "gleba", step = "run", col = col}, {world = "aquilo", step = "find"}}}, E.force().technologies, col.departed, game.tick
  local known = techs["carbon-fiber"]; techs["carbon-fiber"] = {researched = true}
  storage.F, col.departed, game.tick = home, 0, 60001
  assert(fiber.idle(col)); home.trips[3] = {world = "fulgora", step = "find"}; assert(not fiber.idle(col), "one planet is still to come")
  home.trips[3], home.hand.away = nil, true; assert(not fiber.idle(col))
  storage.F, techs["carbon-fiber"], col.departed, game.tick = was, known, left, t0
  game.forces.player.technologies["planet-discovery-aquilo"] = {researched = true}
  fiber.tend(col); assert(col.crew_for == "carbon-fiber", "now somebody has to come back")
  col.hand.away = nil
  fiber.tend(col); assert(#col.queue > n and not col.fiber.parts)
  for i = n + 1, #col.queue do assert(col.units[col.queue[i]].aside, "he need not stay for it") end
  col.role.fiber = {valid = true, get_item_count = function() return 0 end, crafting_progress = 0}
  fiber.tend(col); assert(not col.crew_for, "it stands")
elseif arg[1] == "saves" then
  local col, F = site(0)
  col.cfg.industrial_exports, col.cfg.given = false, {industrial_exports = true}
  fiber.reserve(col, F); fiber.draw(col, F); fiber.tend(col)
  assert(not col.fiber and #col.queue == 1)
  col.cfg.industrial_exports, col.cfg.given, col.cfg.planets = nil, nil, {"gleba"}
  fiber.reserve(col, F); fiber.draw(col, F); fiber.tend(col)
  assert(not col.fiber and #col.queue == 1)
  for rot = 0, 3 do
    col, F = site(rot)
    col.hand, col.landed = {away = true}, 1
    fiber.tend(col)
    assert(not col.fiber, "no unreachable hand job")
    col.hand.away = false
    fiber.tend(col); fiber.tend(col)
    local x, y = F:at(11.5, -2.5)
    local m = col.units[2].ents[1]
    assert(#col.queue == 3 and m.x == x and m.y == y)
  end
  col, F = site(1)
  col.hand = {}
  E.claim(col, {F:ent("pipe", 10, -1)})
  fiber.tend(col)
  assert(#col.queue == 1 and col.fiber.blocked)
else
  local col, F = site(0)
  fiber.draw(col, F)
  local made, selected, enabled = 0, nil, {enabled = false}
  local force = {recipes = {["carbon-fiber"] = enabled}, get_item_production_statistics = function()
    return {get_input_count = function(n) assert(n == "carbon-fiber"); return made end}
  end}
  game = {tick = 1, forces = {player = force}, surfaces = {gleba = {}}}
  local function arm()
    local a = {valid = true}
    a.set_filter = function(i, n) assert(i == 1); a.filter = n end
    return a
  end
  local items = {}
  local m = {valid = true, crafting_progress = 0, get_item_count = function(n) return items[n] or 0 end,
    get_recipe = function() return selected end, set_recipe = function(n) assert(enabled.enabled); selected = {name = n} end}
  m.is_crafting = function() return m.crafting_progress > 0 end
  local r = col.role
  r.fiber, r.fiber_mash, r.fiber_fuel = m, arm(), arm()
  r.science, r.fiber_out = {valid = true}, {valid = true}
  r.fiber_carbon = {valid = true, get_item_count = function() return 0 end}
  local carbon, sent, pad_room = 40, 0, false
  local inv = {get_item_count = function(n) assert(n == "carbon"); return carbon end,
    remove = function(q) carbon = carbon - q.count; return q.count end}
  local pod = {get_inventory = function() return {insert = function(q) sent = sent + q.count; return q.count end} end}
  local hub = {valid = true, get_inventory = function() return inv end, create_cargo_pod = function() return pod end}
  local p = {hub = hub, valid = true, space_location = {name = "gleba"}}
  storage.F.ship = {p = p}
  col.pad = {valid = true, get_inventory = function() return {can_insert = function() return pad_room end} end}
  fiber.tend(col)
  assert(sent == 0 and not selected)
  carbon = 70
  fiber.tend(col)
  assert(sent == 0, "full pad")
  pad_room = true
  fiber.tend(col)
  assert(carbon == 40 and sent == 30 and pod.cargo_pod_destination.surface == "gleba")
  carbon = 100
  fiber.tend(col)
  assert(sent == 30 and not selected, "carbon in flight, recipe locked")
  game.tick, col.stock_seen.carbon, enabled.enabled = 3700, 30, true
  fiber.tend(col)
  assert(sent == 54 and carbon == 76 and selected.name == "carbon-fiber")
  assert(not r.fiber_mash.filter and not r.fiber_fuel.filter, "no local carbon")
  items.carbon = 1
  fiber.tend(col)
  assert(r.fiber_mash.filter == "yumako-mash" and not r.fiber_fuel.filter)
  items["yumako-mash"], r.science.status = 10, defines.entity_status.no_fuel
  fiber.tend(col)
  assert(not r.fiber_mash.filter and not r.fiber_fuel.filter, "science has priority")
  r.science.status = nil
  fiber.tend(col)
  assert(r.fiber_fuel.filter == "nutrients")
  col.egg_t = game.tick
  fiber.tend(col)
  assert(not r.fiber_mash.filter and not r.fiber_fuel.filter, "protect a recovering breeder")
  col.egg_t, r.fiber_out.valid = nil, false
  fiber.tend(col)
  assert(not r.fiber_mash.filter and not r.fiber_fuel.filter, "no provider")
  r.fiber_out.valid = true
  made, items.carbon, m.crafting_progress = 79, 0, 0.5
  m.is_crafting = function() return false end
  fiber.tend(col)
  assert(not r.fiber_mash.filter and r.fiber_fuel.filter == "nutrients", "finish the last craft")
  made, m.crafting_progress, col.stock_seen = 81, 0, {}
  fiber.tend(col)
  assert(col.fiber.done and not r.fiber_mash.filter and not r.fiber_fuel.filter)
  game.tick = 8000
  fiber.tend(col)
  assert(sent == 54, "no replacement order after export")
  col.cfg.edge = true
  fiber.tend(col)
  assert(not col.fiber.done, "a journey that takes more begins again where it had been enough")
end
