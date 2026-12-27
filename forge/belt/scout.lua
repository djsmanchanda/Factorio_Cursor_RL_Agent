-- Path: forge/belt/scout.lua | Purpose: Measure disposable seed previews without changing the worlds used for play.
local E = require("engine")
local M = {}
local floor, abs, min, max = math.floor, math.abs, math.min, math.max
local function distance(a, b) return abs(a.x - b.x) + abs(a.y - b.y) end
local origin = {x = 0, y = 0}
local function generate(s, radius)
  s.request_to_generate_chunks({0, 0}, math.ceil(radius / 32))
  s.force_generate_chunk_requests()
  return {{-radius, -radius}, {radius, radius}}
end
local function nearest(list, target)
  local best, d = nil, math.huge
  for _, e in pairs(list) do
    local v = distance(e.position, target)
    if v < d then best, d = e.position, v end
  end
  return best, best and d or 512
end

-- Separate disconnected ore before counting reserves. Sample non-overlapping
-- 3x3 footprints with the strip planner's 5x5 ore and purity requirements.
local function starter(tiles, target, other, minimum)
  local best, at, total = nil, nil, 0
  for first in pairs(tiles) do
    local queue, patch = {first}, {[first] = tiles[first]}
    tiles[first] = nil
    local amount, sites, near, dist = 0, 0, nil, math.huge
    for _, k in ipairs(queue) do
      local e = patch[k]
      amount = amount + e.amount
      local d = distance(e.position, target)
      if d < dist then near, dist = e.position, d end
      for dx = -1, 1 do for dy = -1, 1 do
        local j = k + dx*4096 + dy
        if tiles[j] then
          queue[#queue+1], patch[j], tiles[j] = j, tiles[j], nil
        end
      end end
    end
    for k, e in pairs(patch) do
      if floor(e.position.x) % 3 == 1 and floor(e.position.y) % 3 == 1 then
        local count, reserve, mixed = 0, 0, false
        for dx = -2, 2 do for dy = -2, 2 do
          local j = k + dx*4096 + dy
          if patch[j] then
            count, reserve = count + 1, reserve + patch[j].amount
          elseif other[j] and other[j] ~= other[k] then mixed = true end
        end end
        if not mixed and count >= 12 and reserve >= minimum then sites = sites + 1 end
      end
    end
    if sites > 0 then
      total = total + #queue
      if not best or dist < best.distance or dist == best.distance and sites > best.sites then
        best, at = {distance = dist, tiles = #queue, amount = amount, sites = sites}, near
      end
    end
  end
  best = best or {distance = 512, tiles = 0, amount = 0, sites = 0}
  return best, at, total - best.tiles
end

function M.terrain(s, minimum)
  local area = generate(s, 192)
  local function ore(name) return s.find_entities_filtered{name = name, area = area} end
  local deposits, kinds = {}, {}
  for _, name in ipairs{"iron-ore", "copper-ore", "coal", "stone", "uranium-ore"} do
    local tiles = {}
    for _, e in pairs(ore(name)) do
      local k = floor(e.position.x)*4096 + floor(e.position.y)
      tiles[k], kinds[k] = e, name
    end
    deposits[name] = tiles
  end
  minimum = minimum or 5000
  local iron, hub, extra_iron = starter(deposits["iron-ore"], origin, kinds, minimum)
  hub = hub or origin
  local copper, _, extra_copper = starter(deposits["copper-ore"], hub, kinds, minimum)
  local fuel, coal = starter(deposits.coal, hub, kinds, minimum)
  local stone = starter(deposits.stone, hub, kinds, minimum)
  local oil = ore("crude-oil")
  local _, crude = nearest(oil, hub)
  local yield = 0
  for _, e in pairs(oil) do yield = yield + e.amount end
  local centre = coal or hub
  local _, water = nearest(s.find_tiles_filtered{collision_mask = "water_tile", position = centre, radius = 128}, centre)
  local function nearby(kind) return s.count_entities_filtered{type = kind, position = hub, radius = 80} end
  return {event = "terrain", spawn = iron.distance, cluster = fuel.distance + copper.distance + stone.distance,
    patches = {iron = iron, copper = copper, coal = fuel, stone = stone},
    drills = iron.sites, expansion = extra_iron + extra_copper,
    oil = crude, oil_amount = yield, water = water, trees = nearby("tree"), cliffs = nearby("cliff"),
    wet = s.count_tiles_filtered{collision_mask = "water_tile", position = hub, radius = 80},
    wood = s.count_entities_filtered{type = "tree", position = origin, radius = 200, limit = 1}}
end

local resources = {
  vulcanus = {"coal", "calcite", "sulfuric-acid-geyser", "tungsten-ore"},
  fulgora = {"scrap", "fulgoran-ruin-vault"},
  gleba = {"natural-yumako-soil", "natural-jellynut-soil", "stone"},
  aquilo = {"crude-oil", "lithium-brine", "fluorine-vent"},
}
local function planet(name)
  local p = game.planets[name]
  if not p.surface then p.create_surface() end
  local s = p.surface
  local area = generate(s, 192)
  local out, first = {}, nil
  for _, item in ipairs(resources[name]) do
    local q = {name = item, area = area}
    local list = item:find("soil") and s.find_tiles_filtered(q) or s.find_entities_filtered(q)
    local at, d = nearest(list, first or origin)
    out[item] = d
    if not first then first = at end
    if item == "scrap" then out.scrap_tiles = #list end
  end
  if name == "gleba" then
    local _, d = nearest(s.find_entities_filtered{type = "unit-spawner", area = area}, first or origin)
    out.eggs = d
  end
  -- Largest connected set of dry 8x8 plots, so separate islands don't add up.
  local free = {}
  for x = -16, 15 do for y = -16, 15 do
    local box = {{8*x, 8*y}, {8*x+8, 8*y+8}}
    if s.count_tiles_filtered{area = box, collision_mask = "water_tile", limit = 1} == 0
        and s.count_tiles_filtered{area = box, collision_mask = "lava_tile", limit = 1} == 0
        and s.count_entities_filtered{area = box, type = "cliff", limit = 1} == 0 then free[x*64+y] = true end
  end end
  local largest = 0
  for k in pairs(free) do
    local queue = {k}
    free[k] = nil
    for _, a in ipairs(queue) do
      for _, step in ipairs{1,-1,64,-64} do
        if free[a+step] then free[a+step] = nil; queue[#queue+1] = a+step end
      end
    end
    largest = max(largest, #queue)
  end
  out.plots = largest
  return out
end

function M.plan(st, s)
  local occupied = {}
  for _, u in ipairs(st.units) do for _, e in ipairs(u.ents) do
    local w, h = E.size(e.n, e.d)
    local x, y = floor(e.x - w/2 + 0.01), floor(e.y - h/2 + 0.01)
    for a = x, x+w-1 do for b = y, y+h-1 do occupied[a*4096+b] = true end end
  end end
  local function intersects(b)
    for x = floor(b.left_top.x), math.ceil(b.right_bottom.x)-1 do
      for y = floor(b.left_top.y), math.ceil(b.right_bottom.y)-1 do
        if occupied[x*4096+y] then return true end
      end
    end
  end
  local trees = 0
  for _, e in pairs(s.find_entities_filtered{type = "tree", area = {{-600,-600},{600,600}}}) do
    if intersects(e.bounding_box) then trees = trees + 1 end
  end
  local worlds = {}
  for _, name in ipairs(st.cfg.planets or {}) do
    if resources[name] then worlds[name] = planet(name) end
  end
  return {event = "scout", trees = trees, worlds = worlds, rate = st.cfg.rate,
    missing_drills = st.D and st.D.short or 0, campus_missing_drills = st.D2 and st.D2.short or 0,
    campus = not st.cfg.campus or st.D2 ~= nil, fail = st.fail or 0}
end
return M
