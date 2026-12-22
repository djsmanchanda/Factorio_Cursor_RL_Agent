-- Path: forge/mod/lattice.lua | Purpose: One global layout grid. Every module lands with robot and power coverage by construction.
--
-- Superblock 42x47: [18 left half][6 aisle][18 right half] x 45 rows + 2 lane rows.
-- The aisle holds a roboport, a trunk substation and two pipe lanes. Each half takes one layout:
--   M  three 15-row mine strips (ore smelted by direct insertion, or raw ore)
--   S  craft strip + one 23-row steel strip + craft strip
--   C  five 9-row craft strips (machine pairs sharing one requester and one provider)
-- Substation positions coincide across layouts, so neighbours always connect (<= 18 tiles).
local T = require("terrain")
local L = {}
L.PX, L.PY = 42, 47
local N, S = defines.direction.north, defines.direction.south
local floor = math.floor

local RAW = {iron = "iron-ore", copper = "copper-ore", brick = "stone", steel = "iron-ore", coal = "coal", stone = "stone", ore = "iron-ore"}
L.RAW = RAW

function L.origin(st, i, j) return st.px + i * L.PX, st.py + j * L.PY end
function L.half_x(st, i, side) return st.px + i * L.PX + (side == 1 and 24 or 0) end

local function ent(name, x, y, dir) return {n = name, x = x, y = y, d = dir} end
L.ent = ent

-- Only one resource may lie under a drill, with enough tiles to matter.
local function drill_ok(ore, cx, cy)
  local x, y = floor(cx) - 2, floor(cy) - 2
  local n = T.ore(ore, x, y, 5, 5)
  -- a drill works about 15 tiles of its own; under 200 ore a tile it would run dry within the hour
  return n >= 13 and T.any_ore(x, y, 5, 5) == n and T.amount(ore, x, y, 5, 5) >= L.min_ore
end
L.min_ore = 5000

-- Unit cell for `kind` in strip row r (relative to the half), column c, side 0 top / 1 bottom.
-- Returns entities or nil. The shared chest is listed as `chest`.
function L.mine_cell(st, kind, hx, oy, r, c, side)
  local ore = RAW[kind]
  local x = hx + 3 * c + 1.5
  local e, top, h
  if kind == "coal" or kind == "stone" or kind == "ore" then
    if side == 0 then e = {ent("electric-mining-drill", x, oy + r + 5.5, S)}
    else
      if c == 2 or c == 3 then return nil end
      e = {ent("electric-mining-drill", x, oy + r + 9.5, N)}
    end
    top, h = oy + r + 4 + (side == 1 and 3 or 0), 4
    e.chest = ent("passive-provider-chest", x, oy + r + 7.5)
  elseif kind == "steel" then
    if side == 0 then
      if c == 0 then return nil end -- outside the second substation's reach
      e = {ent("electric-mining-drill", x, oy + r + 1.5, S), ent("electric-furnace", x, oy + r + 4.5),
        ent("inserter", x, oy + r + 6.5, N), ent("electric-furnace", x, oy + r + 8.5), ent("inserter", x, oy + r + 10.5, N)}
      top, h = oy + r, 12
    else
      e = {ent("electric-mining-drill", x, oy + r + 21.5, N), ent("electric-furnace", x, oy + r + 18.5),
        ent("inserter", x, oy + r + 16.5, S), ent("electric-furnace", x, oy + r + 14.5), ent("inserter", x, oy + r + 12.5, S)}
      top, h = oy + r + 11, 12
    end
    e.chest = ent("passive-provider-chest", x, oy + r + 11.5)
  else
    if side == 0 then
      e = {ent("electric-mining-drill", x, oy + r + 1.5, S), ent("electric-furnace", x, oy + r + 4.5), ent("inserter", x, oy + r + 6.5, N)}
      top, h = oy + r, 8
    else
      e = {ent("electric-mining-drill", x, oy + r + 13.5, N), ent("electric-furnace", x, oy + r + 10.5), ent("inserter", x, oy + r + 8.5, S)}
      top, h = oy + r + 7, 8
    end
    e.chest = ent("passive-provider-chest", x, oy + r + 7.5)
  end
  if not drill_ok(ore, e[1].x, e[1].y) then return nil end
  if not T.clear(floor(x) - 1, top, 3, h) then return nil end
  return e
end

-- Machine pair sharing chests. Returns {a, b, chests} entity lists, or nil when blocked.
function L.craft_pair(hx, oy, r, c, machine)
  local x0 = hx + 3 * c
  if not T.clear(x0, oy + r, 3, 9) then return nil end
  local rx, px = x0 + 1.5, x0 + (c <= 2 and 0.5 or 2.5)
  local y = oy + r
  return {
    req = ent("requester-chest", rx, y + 4.5), prov = ent("passive-provider-chest", px, y + 4.5),
    a = {ent(machine, rx, y + 1.5, N), ent("inserter", rx, y + 3.5, S), ent("inserter", px, y + 3.5, N)},
    b = {ent(machine, rx, y + 7.5, S), ent("inserter", rx, y + 5.5, N), ent("inserter", px, y + 5.5, S)},
  }
end

-- Cable machine feeding a circuit machine directly: one long-handed inserter spans the 3-row gap.
function L.circuit_pair(hx, oy, r, c, machine, product)
  if c == 2 or c == 3 then return nil end
  local p = L.craft_pair(hx, oy, r, c, machine)
  if not p then return nil end
  local x0, y = hx + 3 * c, oy + r
  return {p.a[1], p.b[1], ent("inserter", p.req.x, y + 3.5, S), ent("inserter", p.req.x, y + 5.5, N), ent("inserter", p.prov.x, y + 5.5, S),
    ent("long-handed-inserter", x0 + (c <= 2 and 2.5 or 0.5), y + 4.5, N), p.req, p.prov}
end

-- One boiler and two steam engines; six columns share water by standing side by side (rows 9..35).
function L.steam_cell(hx, oy, c, side)
  local x, r = hx + 3 * c + 1.5, oy + 9
  if not T.clear(hx + 3 * c, r, 3, 27) then return nil end
  local e
  if side == 0 then
    e = {ent("boiler", x, r + 11, N), ent("inserter", x, r + 12.5, S), ent("steam-engine", x, r + 7.5, N), ent("steam-engine", x, r + 2.5, N)}
  else
    e = {ent("boiler", x, r + 16, S), ent("inserter", x, r + 14.5, N), ent("steam-engine", x, r + 19.5, N), ent("steam-engine", x, r + 24.5, N)}
  end
  return e, ent("requester-chest", x, r + 13.5)
end

-- Coal drill -> boiler -> two engines in one 15-row column: no chest, no robot, no belt.
-- up: engines above the boiler. Boilers standing side by side pass water along the row.
function L.power_cell(st, hx, oy, r, c, up)
  local x, y = hx + 3 * c + 1.5, oy + r
  local d = up and y + 13.5 or y + 1.5
  if not drill_ok("coal", x, d) or not T.clear(hx + 3 * c, y, 3, 15) then return nil end
  if up then return {ent("boiler", x, y + 11, N), ent("electric-mining-drill", x, d, N), ent("steam-engine", x, y + 7.5, N), ent("steam-engine", x, y + 2.5, N)} end
  return {ent("boiler", x, y + 4, S), ent("electric-mining-drill", x, d, S), ent("steam-engine", x, y + 7.5, N), ent("steam-engine", x, y + 12.5, N)}
end
function L.power_water_row(up) return up and 11 or 3 end

function L.strip_sub(hx, oy, layout, r)
  if layout == "M" then return ent("substation", hx + 9, oy + r + 8) end
  if layout == "S" then return ent("substation", hx + 9, oy + 23) end
  return ent("substation", hx + 9, oy + r + 5)
end

-- Frame: roboport + trunk substation + both link substations.
function L.frame(st, i, j)
  local ox, oy = L.origin(st, i, j)
  if not T.clear(ox + 18, oy + 22, 6, 7) then return nil end
  if not (T.clear(ox + 8, oy + 22, 2, 2) and T.clear(ox + 32, oy + 22, 2, 2)) then return nil end
  return {ent("substation", ox + 21, oy + 23), ent("roboport", ox + 21, oy + 27),
    ent("substation", ox + 9, oy + 23), ent("substation", ox + 33, oy + 23)}
end
-- Trunk substations that join this superblock to the one below it.
function L.vertical_link(st, i, j)
  local ox, oy = L.origin(st, i, j)
  return {ent("substation", ox + 21, oy + 39), ent("substation", ox + 21, oy + 54)}
end

-- Choose the industrial hub: the point closest to all four solid resources, with a pull towards the start.
function L.choose_hub(cfg)
  local bin = 16
  local n = floor(T.R / bin) - 1
  local spots = {}
  for _, ore in pairs{"iron-ore", "copper-ore", "coal", "stone"} do
    local s = {}
    for bx = -n, n - 1 do for by = -n, n - 1 do
      if T.ore(ore, bx * bin, by * bin, bin, bin) > 120 then s[#s + 1] = {bx * bin + 8, by * bin + 8} end
    end end
    spots[ore] = s
  end
  local weight = {["iron-ore"] = 2.2, ["copper-ore"] = 1.2, coal = 0.6, stone = 0.6}
  local best, bx0, by0
  for hx = -256, 256, 8 do for hy = -256, 256, 8 do
    local c = 0.15 * (math.abs(hx) + math.abs(hy))
    for ore, w in pairs(weight) do
      local d = 1e9
      for _, s in pairs(spots[ore]) do
        local dd = math.max(math.abs(s[1] - hx), math.abs(s[2] - hy)); if dd < d then d = dd end
      end
      c = c + w * d
    end
    if not best or c < best then best, bx0, by0 = c, hx, hy end
  end end
  return {x = bx0, y = by0}
end

local WANT = {{"iron", 90}, {"copper", 40}, {"coal", 20}, {"brick", 14}}
-- Slide the lattice so the ore patches hold as many legal cells as possible near the hub.
function L.choose_phase(st, bonus)
  local best, bpx, bpy
  local hub = st.hub
  for px = 0, L.PX - 1, 3 do for py = 0, L.PY - 1, 4 do
    st.px, st.py = px, py
    local got = {iron = 0, copper = 0, coal = 0, brick = 0}
    local i0, i1 = floor((hub.x - 110 - px) / L.PX), floor((hub.x + 110 - px) / L.PX)
    local j0, j1 = floor((hub.y - 110 - py) / L.PY), floor((hub.y + 110 - py) / L.PY)
    for i = i0, i1 do for j = j0, j1 do
      local ox, oy = L.origin(st, i, j)
      if T.any_ore(ox, oy, L.PX, L.PY) > 40 and L.frame(st, i, j) then
        for side = 0, 1 do
          local hx = L.half_x(st, i, side)
          if T.any_ore(hx, oy, 18, 45) > 40 then
            for _, w in pairs(WANT) do
              if T.ore(RAW[w[1]], hx, oy, 18, 45) > 20 then
                local n = 0
                for r = 0, 30, 15 do for c = 0, 5 do for s = 0, 1 do
                  if L.mine_cell(st, w[1], hx, oy, r, c, s) then n = n + 1 end
                end end end
                got[w[1]] = got[w[1]] + n
              end
            end
          end
        end
      end
    end end
    local v = 0
    for _, w in pairs(WANT) do v = v + math.min(1, got[w[1]] / w[2]) + 0.05 * got[w[1]] / w[2] end
    if bonus then v = v + bonus(st) end
    if not best or v > best then best, bpx, bpy = v, px, py end
  end end
  st.px, st.py = bpx, bpy
  return best
end
return L
