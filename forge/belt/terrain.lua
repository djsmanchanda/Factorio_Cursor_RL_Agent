-- Path: forge/belt/terrain.lua | Purpose: Prefix-sum grids of ore and obstacles, so any footprint test is O(1).
local T = {}
local R = 384            -- half size of the surveyed square, tiles; `storage.F.wide` holds a larger one for maps with little ore nearby
local W = 2 * R + 1
local ORES = {"iron-ore", "copper-ore", "coal", "stone", "uranium-ore", "calcite", "tungsten-ore"}
local WELLS = {"crude-oil", "sulfuric-acid-geyser"}
T.R = R

local grids              -- derived cache; rebuilt lazily after a load
-- Every planet has its own survey. `T.use` puts one away and takes out another.
local here, shelf = "nauvis", {}
T.hot = {}               -- tiles nothing can be dug under: lava
T.wet = nil              -- tiles a belt may cross once they are filled in: Gleba's marshes
T.bad = {}               -- patrol exposure per tile, highest near the centre of a demolisher's path
function T.use(name)
  if name == here then return end
  local cur = shelf[here]
  if cur then
    cur.grids, cur.water, cur.hot, cur.bad, cur.wet, cur.slim, cur.r = grids, T.water, T.hot, T.bad, T.wet, T.slim, R
  else
    shelf[here] = {grids = grids, water = T.water, hot = T.hot, bad = T.bad, wet = T.wet, slim = T.slim, r = R}
  end
  local q = shelf[name]
  if not q then q = {r = 384, hot = {}, bad = {}}; shelf[name] = q end
  T.bad, T.wet = q.bad, q.wet
  T.slim = q.slim
  here, grids, T.water, T.hot, R, T.R, W = name, q.grids, q.water, q.hot, q.r, q.r, 2 * q.r + 1
end
-- One table per row: a flat one has more than 2^20 entries on a wide map, and from there on Lua takes minutes to fill it.
local function prefix(cells, width)
  local W = width or W
  -- An empty source row leaves every prefix unchanged. The survey and router
  -- only read completed rows, so the previous row can stand for the whole gap.
  local used = {}
  for k in pairs(cells) do used[math.floor(k / W) + 1] = true end
  local top = {[0] = 0}
  for x = 1, W - 1 do top[x] = 0 end
  local p = {[0] = top}
  for y = 1, W - 1 do
    if used[y] then
      local sum, line, from = 0, {[0] = 0}, (y - 1) * W - 1
      for x = 1, W - 1 do
        sum = sum + (cells[from + x] or 0)
        line[x] = top[x] + sum
      end
      top = line
    end
    p[y] = top
  end
  return p
end

-- An ore patch usually touches only a small fraction of the survey columns.
-- Map each x boundary to the number of nonempty columns to its left. Counts
-- and amounts use the same coordinates, including across empty strips.
local function deposit(cells)
  local xs, ys, columns, source = {}, {}, {[0] = 0}, {}
  for k in pairs(cells) do
    xs[k % W + 1] = true
    ys[math.floor(k / W) + 1] = true
  end
  for x = 1, W - 1 do
    if xs[x] then source[#source + 1] = x end
    columns[x] = #source
  end
  local count, amount = {[0] = 0}, {[0] = 0}
  for x = 1, #source do count[x], amount[x] = 0, 0 end
  local counts = {[0] = count, columns = columns}
  local amounts = {[0] = amount, columns = columns}
  for y = 1, W - 1 do
    if ys[y] then
      local n, sum, from = 0, 0, (y - 1) * W - 1
      local next_count, next_amount = {[0] = 0}, {[0] = 0}
      for x = 1, #source do
        local value = cells[from + source[x]]
        if value then n, sum = n + 1, sum + value end
        next_count[x], next_amount[x] = count[x] + n, amount[x] + sum
      end
      count, amount = next_count, next_amount
    end
    counts[y], amounts[y] = count, amount
  end
  return counts, amounts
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
    local a, b = p[y0], p[y1]
    return b[x1] - a[x1] - b[x0] + a[x0]
  end
end
local function key(x, y) return (y + R) * W + (x + R) end

-- Preserve the engine's row-major water order for pump ties and stride
-- sampling. Only mixed stretches need individual LuaTile objects.
local function water(surface, blocked)
  local function mark(x, y)
    local k = x * 4096 + y
    blocked[key(x, y)] = 1
    T.water[#T.water + 1] = k
    if T.wet then T.wet[k] = true end
  end
  local lo, hi = {}, {}
  local query = {area = {lo, hi}, collision_mask = "water_tile"}
  for y = -R, R - 1 do
    lo[2], hi[2] = y, y + 1
    for x = -R, R - 1, 16 do
      local stop = math.min(x + 16, R)
      lo[1], hi[1] = x, stop
      local n = surface.count_tiles_filtered(query)
      if n == stop - x then
        for a = x, stop - 1 do mark(a, y) end
      elseif n > 0 then
        for _, t in ipairs(surface.find_tiles_filtered(query)) do mark(t.position.x, y) end
      end
    end
  end
end

function T.survey(surface)
  local wide = here == "nauvis" and storage.F and storage.F.wide
  if wide and wide ~= R then R, T.R, W = wide, wide, 2 * wide + 1 end
  local area = {{-R, -R}, {R, R}}
  local floor = math.floor
  -- a map nobody has walked yet exists only round the start
  if not surface.is_chunk_generated{floor((R - 1) / 32), floor((R - 1) / 32)} or not surface.is_chunk_generated{-floor(R / 32), -floor(R / 32)} then
    surface.request_to_generate_chunks({0, 0}, floor(R / 32) + 1)
    surface.force_generate_chunk_requests()
  end
  local blocked, slim = {}, {}
  T.water, T.hot = {}, {}
  T.wet = here == "gleba" and {} or nil
  for _, t in pairs(surface.find_tiles_filtered{area = area, collision_mask = "lava_tile"}) do T.hot[t.position.x * 4096 + t.position.y] = true end
  water(surface, blocked)
  for _, e in pairs(surface.find_entities_filtered{area = area, type = "cliff"}) do
    local b = e.bounding_box
    for x = floor(b.left_top.x) - 1, floor(b.right_bottom.x) + 1 do
      for y = floor(b.left_top.y) - 1, floor(b.right_bottom.y) + 1 do
        if x >= -R and x < R and y >= -R and y < R then
          blocked[key(x, y)] = 1
          -- (the box round a cliff is far wider than the cliff, which often lies across it. Buildings and whoever walks between them keep that distance; a belt
          -- needs only its own tile, and can dive under what is really there: on Vulcanus it went round every ridge, three times as far as the crow flies)
          if here ~= "nauvis" and slim[x * 4096 + y] == nil then
            slim[x * 4096 + y] = surface.count_entities_filtered{area = {{x + 0.1, y + 0.1}, {x + 0.9, y + 0.9}}, type = "cliff", limit = 1} == 0
          end
        end
      end
    end
  end
  for _, q in pairs(T.water) do slim[q] = nil end
  T.slim = slim
  -- nests stay where they are: nothing is built on them or right beside them
  for _, e in pairs(surface.find_entities_filtered{area = area, type = {"unit-spawner", "turret"}, force = "enemy"}) do
    local w = e.type == "turret" and 3 or 6
    for x = floor(e.position.x) - w, floor(e.position.x) + w do for y = floor(e.position.y) - w, floor(e.position.y) + w do
      if x >= -R and x < R and y >= -R and y < R then blocked[key(x, y)] = 1; slim[x * 4096 + y] = nil end
    end end
  end
  grids = {blocked = prefix(blocked), ore = {}, amount = {}, any = nil}
  -- Four-tile bins keep this soft placement cost small even on a wide survey.
  if here == "nauvis" then
    grids.trunks = {}
    local trees, width = {}, math.ceil(2 * R / 4) + 1
    for _, e in pairs(surface.find_entities_filtered{area = area, type = "tree"}) do
      local x, y = e.position.x + R, e.position.y + R
      if x >= 0 and y >= 0 and x < 2 * R and y < 2 * R then
        local k = floor(y / 4) * width + floor(x / 4)
        trees[k] = (trees[k] or 0) + 1
        -- Construction clears by footprint. A trunk straddling tiles can block either.
        local box = e.bounding_box
        for tx = floor(box.left_top.x), math.ceil(box.right_bottom.x) - 1 do
          for ty = floor(box.left_top.y), math.ceil(box.right_bottom.y) - 1 do
            grids.trunks[tx * 4096 + ty] = true
          end
        end
      end
    end
    grids.trees = prefix(trees, width)
  end
  local any = {}
  for _, name in pairs(here == "fulgora" and {"scrap"} or ORES) do
    local rich = {}
    for _, e in pairs(surface.find_entities_filtered{area = area, name = name}) do
      local k = key(floor(e.position.x), floor(e.position.y))
      any[k] = 1; rich[k] = e.amount
    end
    grids.ore[name], grids.amount[name] = deposit(rich)
  end
  for _, e in pairs(surface.find_entities_filtered{area = area, name = WELLS}) do
    for dx = -1, 1 do for dy = -1, 1 do any[key(floor(e.position.x) + dx, floor(e.position.y) + dy)] = 1 end end
  end
  grids.any = prefix(any)
end

local function sum(p, x, y, w, h)
  local x0, y0 = x + R, y + R
  local x1, y1 = x0 + w, y0 + h
  if x0 < 0 or y0 < 0 or x1 >= W or y1 >= W then return nil end
  if p.columns then x0, x1 = p.columns[x0], p.columns[x1] end
  local a, b = p[y0], p[y1]
  return b[x1] - a[x1] - b[x0] + a[x0]
end

-- Sparse and survey-local, so switching planets also switches clearing costs.
local empty = {}
function T.trunks() return grids and grids.trunks or empty end

-- Count trees in bins touching the footprint, including its immediate fringe.
function T.trees(x, y, w, h)
  if not grids or not grids.trees then return 0 end
  local x0, y0 = math.floor((x + R) / 4), math.floor((y + R) / 4)
  local x1, y1 = math.ceil((x + w + R) / 4), math.ceil((y + h + R) / 4)
  local a, b = grids.trees[y0], grids.trees[y1]
  if not a or not b or not a[x0] or not b[x1] then return 0 end
  return b[x1] - a[x1] - b[x0] + a[x0]
end
function T.ready() return grids ~= nil end
function T.raw() if not grids then return nil, nil, R, W end return grids.blocked, grids.any, R, W end
function T.grids() if not grids then return nil, nil, nil, nil, R, W end return grids.blocked, grids.any, grids.ore, grids.amount, R, W end
-- Tiles of `name` in the rectangle, or 0 outside the survey.
function T.ore(name, x, y, w, h) return sum(grids.ore[name], x, y, w, h) or 0 end
function T.amount(name, x, y, w, h) return sum(grids.amount[name], x, y, w, h) or 0 end
function T.any_ore(x, y, w, h) return sum(grids.any, x, y, w, h) or 0 end
-- True when no water or cliff touches the rectangle.
function T.clear(x, y, w, h) return sum(grids.blocked, x, y, w, h) == 0 end
-- One tile for a belt or a pipe: beside a cliff there is room for it.
function T.thin(x, y) return T.slim and T.slim[x * 4096 + y] or false end
-- The same, but marsh counts as ground: it can be filled in.
function T.firm(x, y, w, h)
  if T.clear(x, y, w, h) then return true end
  if not T.wet then return false end
  for a = x, x + w - 1 do for b = y, y + h - 1 do if not T.clear(a, b, 1, 1) and not T.wet[a * 4096 + b] then return false end end end
  return true
end
function T.blocked(x, y, w, h) return sum(grids.blocked, x, y, w, h) or w * h end
-- What lies round a tile, for the log.
function T.picture(occ, x, y, r)
  local m = {}
  for b = y - r, y + r do
    local l = ""
    for a = x - r, x + r do local o = occ[a * 4096 + b]; l = l .. (o and (o == true and "#" or o:sub(1, 1)) or T.clear(a, b, 1, 1) and "." or "~") end
    m[#m + 1] = l
  end
  return m
end
return T
