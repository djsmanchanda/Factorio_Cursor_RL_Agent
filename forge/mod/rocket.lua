-- Path: forge/mod/rocket.lua | Purpose: The space stage: heavy-oil products, processing units, rocket fuel, concrete, silo and launch.
--
-- One 18x45 half becomes a fluid works. Each row is one fluid: a straight pipe line with 3x3 machines hanging below it,
-- every machine with its own requester and provider. A second site holds the advanced refinery, a third the silo.
local T = require("terrain")
local L = require("lattice")
local F = require("fluids")
local R = {}
local ent = L.ent
local floor, max, min, abs = math.floor, math.max, math.min, math.abs
local N, S = defines.direction.north, defines.direction.south

-- Rows clear the frame's link substation (rows 21-24 of the half).
local ROWS = {
  acid = {y = 1, cells = {{"assembling-machine-2", "processing-unit"}, {"assembling-machine-2", "processing-unit"}, {"assembling-machine-2", "processing-unit"},
    {"assembling-machine-2", "processing-unit"}, {"assembling-machine-2", "processing-unit"}}},
  lube = {y = 8, cells = {{"assembling-machine-2", "electric-engine-unit"}, {"assembling-machine-2", "electric-engine-unit"},
    {"assembling-machine-2", "electric-engine-unit"}, {"assembling-machine-2", "electric-engine-unit"}}},
  light = {y = 15, cells = {{"assembling-machine-2", "rocket-fuel"}, {"assembling-machine-2", "rocket-fuel"}, {"chemical-plant", "solid-fuel-from-light-oil"},
    {"chemical-plant", "solid-fuel-from-light-oil"}, {"storage-tank"}}},
  water = {y = 25, cells = {{"assembling-machine-2", "concrete"}, {"assembling-machine-2", "concrete"}, nil, {"chemical-plant", "sulfuric-acid", out = "acid"}}},
  heavy = {y = 32, cells = {{"storage-tank"}, nil, {"chemical-plant", "lubricant", out = "lube"}}},
  gas = {y = 39, cells = {{"storage-tank"}, {"storage-tank"}}},
}
R.ORDER = {"water", "heavy", "light", "gas", "acid", "lube"}

local function clear_half(st, K, h, y, rows, w)
  return K.rect_free(st, h.hx, h.oy + y, w or 18, min(rows, 21 - y > 0 and y < 22 and 21 - y or rows)) and (y + rows <= 24 or K.rect_free(st, h.hx, h.oy + max(y, 25), w or 18, y + rows - max(y, 25)))
end

-- Nearest free halves to the oil strip.
local function pick(st, K, test)
  local list = {}
  for i, g in ipairs(st.sites.craft) do
    local h = K.half(st, g.i, g.j, g.side)
    if not h.layout and test(h) then list[#list + 1] = {abs(h.hx - st.oil.h.hx) + abs(h.oy - st.oil.h.oy) + 0.4 * g.score, i, h} end
  end
  table.sort(list, function(a, b) if a[1] ~= b[1] then return a[1] < b[1] end return a[2] < b[2] end)
  -- the frame test queues real roboports, so only the first reachable site is opened
  for _, q in ipairs(list) do if K.ensure_frame(st, q[3].i, q[3].j) then return q[3] end end
end

function R.start(st, K)
  local works = pick(st, K, function(h) return clear_half(st, K, h, 0, 45) end)
  if not works then K.log{event = "rocket_no_site", part = "works"}; return false end
  works.layout = "R"
  local plant = pick(st, K, function(h) return clear_half(st, K, h, 24, 21) end)
  if not plant then K.log{event = "rocket_no_site", part = "refinery"}; return false end
  plant.layout = "R"
  local fw, fp = works.i .. "," .. works.j, plant.i .. "," .. plant.j
  local x0, y0 = works.hx, works.oy
  local units = {}

  -- fluid rows
  local outs = {}
  for _, name in ipairs(R.ORDER) do
    local row = ROWS[name]
    local y = y0 + row.y
    local line = {}
    for x = 0, 14 do line[#line + 1] = ent("pipe", x0 + x + 0.5, y + 0.5) end
    if name == "water" then K.need_link(st, works.i, works.j, works.side, line) end
    K.claim(st, line)
    st.fl[(x0 + 14) * 4096 + y] = nil                 -- the supply joins at the right end
    units[#units + 1] = {kind = "works", ents = line, frame = fw}
    for c = 0, 4 do
      local cell = row.cells[c + 1]
      local x = x0 + 3 * c
      if cell and cell[1] == "storage-tank" then
        units[#units + 1] = {kind = "works", ents = {ent("storage-tank", x + 1.5, y + 2.5, N)}, frame = fw}
      elseif cell then
        local e = {ent(cell[1], x + 1.5, y + 2.5, N)}
        if cell.out == "lube" then
          e[1].recipe = cell[2]
          units[#units + 1] = {kind = "works", ents = e, frame = fw}
          outs.lube = {x + 2, y + 4}
        elseif cell.out == "acid" then
          -- its south side carries acid, so ingredients come in through the middle only
          e[2] = ent("inserter", x + 1.5, y + 4.5, S); e[3] = ent("requester-chest", x + 1.5, y + 5.5)
          e[4] = ent("medium-electric-pole", x - 0.5, y + 4.5)
          units[#units + 1] = {kind = "works", ents = e, frame = fw, solo = cell[2]}
          outs.acid = {x + 2, y + 4}
        else
          e[2] = ent("inserter", x + 0.5, y + 4.5, S); e[3] = ent("inserter", x + 2.5, y + 4.5, N)
          e[4] = ent("requester-chest", x + 0.5, y + 5.5); e[5] = ent("passive-provider-chest", x + 2.5, y + 5.5)
          units[#units + 1] = {kind = "works", ents = e, frame = fw, solo = cell[2]}
        end
      end
    end
    -- pole spine: every second machine, close enough to chain along and between rows
    local poles = {}
    for _, c in ipairs{0, 2, 4} do
      local p = ent("medium-electric-pole", x0 + 3 * c + 1.5, y + 5.5)
      local cell = row.cells[c + 1]
      if not (cell and cell.out) then poles[#poles + 1] = p end
    end
    units[#units + 1] = {kind = "works", ents = poles, frame = fw}
  end

  -- advanced refinery: ports face up (heavy, light, gas) and down (water, crude)
  local rx, ry = plant.hx + 8, plant.oy + 34
  local ref = ent("oil-refinery", rx + 0.5, ry + 0.5, N); ref.recipe = "advanced-oil-processing"
  K.claim(st, {ref})
  local re = {ref}
  K.need_link(st, plant.i, plant.j, plant.side, re)
  re[#re + 1] = ent("substation", rx + 5, ry + 1)
  units[#units + 1] = {kind = "works", ents = re, frame = fp}
  for _, u in ipairs(units) do K.claim(st, u.ents) end

  -- every row's inlet stays off limits to the other nets until its own turn
  local inlets = {}
  for _, name in ipairs(R.ORDER) do inlets[name] = (x0 + 15) * 4096 + y0 + ROWS[name].y; st.occ[inlets[name]] = true end
  local function pipe(name, from, heading, gx, gy)
    if inlets[name] then st.occ[inlets[name]] = nil end
    local p = F.route(st, {{from[1], from[2], heading}}, gx, gy)
    K.log{event = "rocket_pipe", net = name, pipes = p and #p or "failed"}
    if not p then return false end
    K.claim(st, p); K.lay_pipes(st, p, "works")
    return true
  end
  local gx = x0 + 15
  local ok = pipe("lube", outs.lube, 3, gx, y0 + ROWS.lube.y) and pipe("acid", outs.acid, 3, gx, y0 + ROWS.acid.y)
    and pipe("heavy", {rx - 2, ry - 3}, 1, gx, y0 + ROWS.heavy.y)
    and pipe("light", {rx, ry - 3}, 1, gx, y0 + ROWS.light.y)
    and pipe("gas", {rx + 2, ry - 3}, 1, gx, y0 + ROWS.gas.y)
  if not ok then return false end
  -- crude joins the existing network at any plain pipe near the strip
  local best
  for _, j in ipairs(st.oil.taps) do for d = 1, 4 do
    local x, y = j[1] + ({0, 1, 0, -1})[d], j[2] + ({-1, 0, 1, 0})[d]
    if not st.occ[x * 4096 + y] and T.clear(x, y, 1, 1) then
      local v = abs(x - rx) + abs(y - ry)
      if not best or v < best[3] then best = {x, y, v} end
    end
  end end
  if not best or not pipe("crude", {rx + 1, ry + 3}, 3, best[1], best[2]) then return false end
  st.occ[inlets.water] = nil
  if not K.add_water(st, rx - 1, ry + 3, fp) or not K.add_water(st, gx, y0 + ROWS.water.y, fw) then return false end
  K.claim_rect(st, works.hx, works.oy, 18, 45)
  for _, u in ipairs(units) do K.add_unit(st, u) end
  st.rocket = {works = works}
  return true
end

-- Silo on clear ground beside a frame, fed by its own requester.
function R.silo(st, K)
  local h = pick(st, K, function(q) return clear_half(st, K, q, 25, 14) end)
  if not h then K.log{event = "rocket_no_site", part = "silo"}; return nil end
  h.layout = "R"
  local x, y = h.hx + 9.5, h.oy + 31.5
  local e = {ent("rocket-silo", x, y), ent("requester-chest", x - 1, y - 6), ent("inserter", x - 1, y - 5, N), ent("requester-chest", x + 1, y - 6), ent("inserter", x + 1, y - 5, N)}
  K.need_link(st, h.i, h.j, h.side, e)
  return K.add_unit(st, {kind = "silo", ents = e, frame = h.i .. "," .. h.j})
end

-- Called every pass once the silo stands: count parts, then launch.
function R.tick(st, K)
  local s = st.silo
  if not s or not s.valid or (st.miles.rocket and not st.cfg.continuous) then return end
  if s.rocket_parts ~= st.silo_parts then
    st.parts_made = (st.parts_made or 0) + max(0, s.rocket_parts - (st.silo_parts or 0))
    st.silo_parts = s.rocket_parts
  end
  if s.rocket_silo_status == defines.rocket_silo_status.rocket_ready and game.tick % 60 < 30 then
    K.log{event = "launch", accepted = s.launch_rocket() or false}
  end
end
return R
