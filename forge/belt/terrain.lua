-- Path: forge/belt/terrain.lua | Purpose: Prefix-sum grids of ore and obstacles, so any footprint test is O(1).
local T = {}
local R = 384            -- half size of the surveyed square, tiles
local W = 2 * R + 1
local ORES = {"iron-ore", "copper-ore", "coal", "stone", "uranium-ore"}
T.R = R

local grids              -- derived cache; rebuilt lazily after a load
local function prefix(cells)
  local p = {}
  for i = 0, W do p[i] = 0 end
  for y = 1, W - 1 do
    local row, base, prev = 0, y * W, (y - 1) * W
    p[base] = 0
    for x = 1, W - 1 do
      row = row + (cells[(y - 1) * W + x - 1] or 0)
      p[base + x] = p[prev + x] + row
    end
  end
  return p
end

-- Prefix sums over any set of tiles keyed x * 4096 + y. Returns a counter for rectangles; outside the survey everything is taken.
function T.counter(set)
  local floor, cells = math.floor, {}
  for k in pairs(set) do
    local x = floor(k / 4096 + 0.5); local y = k - x * 4096
    if x >= -R and x < R and y >= -R and y < R then cells[(y + R) * W + x + R] = 1 end
  end
  local p = prefix(cells)
  return function(x, y, w, h)
    local x0, y0 = x + R, y + R
    local x1, y1 = x0 + w, y0 + h
    if x0 < 0 or y0 < 0 or x1 >= W or y1 >= W then return w * h end
    return p[y1 * W + x1] - p[y0 * W + x1] - p[y1 * W + x0] + p[y0 * W + x0]
  end
end
local function key(x, y) return (y + R) * W + (x + R) end

function T.survey(surface)
  local area = {{-R, -R}, {R, R}}
  local floor = math.floor
  local blocked, amount = {}, {}
  local count = {}
  T.water = {}
  for _, t in pairs(surface.find_tiles_filtered{area = area, collision_mask = "water_tile"}) do
    local p = t.position
    blocked[key(p.x, p.y)] = 1
    T.water[#T.water + 1] = p.x * 4096 + p.y
  end
  for _, e in pairs(surface.find_entities_filtered{area = area, type = "cliff"}) do
    local b = e.bounding_box
    for x = floor(b.left_top.x) - 1, floor(b.right_bottom.x) + 1 do
      for y = floor(b.left_top.y) - 1, floor(b.right_bottom.y) + 1 do
        if x >= -R and x < R and y >= -R and y < R then blocked[key(x, y)] = 1 end
      end
    end
  end
  grids = {blocked = prefix(blocked), ore = {}, amount = {}, any = nil}
  local any = {}
  for _, name in pairs(ORES) do
    local cells, rich = {}, {}
    for _, e in pairs(surface.find_entities_filtered{area = area, name = name}) do
      local k = key(floor(e.position.x), floor(e.position.y))
      cells[k] = 1; any[k] = 1; rich[k] = e.amount
    end
    grids.ore[name] = prefix(cells)
    grids.amount[name] = prefix(rich)
  end
  for _, e in pairs(surface.find_entities_filtered{area = area, name = "crude-oil"}) do
    for dx = -1, 1 do for dy = -1, 1 do any[key(floor(e.position.x) + dx, floor(e.position.y) + dy)] = 1 end end
  end
  grids.any = prefix(any)
end

local function sum(p, x, y, w, h)
  local x0, y0 = x + R, y + R
  local x1, y1 = x0 + w, y0 + h
  if x0 < 0 or y0 < 0 or x1 >= W or y1 >= W then return nil end
  return p[y1 * W + x1] - p[y0 * W + x1] - p[y1 * W + x0] + p[y0 * W + x0]
end

function T.ready() return grids ~= nil end
-- Tiles of `name` in the rectangle, or 0 outside the survey.
function T.ore(name, x, y, w, h) return sum(grids.ore[name], x, y, w, h) or 0 end
function T.amount(name, x, y, w, h) return sum(grids.amount[name], x, y, w, h) or 0 end
function T.any_ore(x, y, w, h) return sum(grids.any, x, y, w, h) or 0 end
-- True when no water or cliff touches the rectangle.
function T.clear(x, y, w, h) return sum(grids.blocked, x, y, w, h) == 0 end
function T.blocked(x, y, w, h) return sum(grids.blocked, x, y, w, h) or w * h end
return T
