-- Path: forge/belt/vulcanus.lua | Purpose: The colony on Vulcanus: metal from lava, tungsten from the ground, metallurgic science packs.
--
-- Four foundries and two small machines stand in one block beside a lava lake. Lava and acid come by pipe, calcite, coal and tungsten ore by belt; the
-- stone that metal from lava leaves behind goes back into the lava. Foundries and big drills are only made here, from tungsten the engineer first
-- breaks out of boulders. Tungsten patches lie where demolishers patrol: nothing is built near the line they walk, except the belt that crosses it.
local T = require("terrain")
local E = require("engine")
local D = require("design")
local R = require("router")
local C = require("colony")
local K = require("tech")
local Exports = require("exports")
local frame = require("frame")
local floor, abs, max, min, ceil = math.floor, math.abs, math.max, math.min, math.ceil
local N, EA, SO, W = 0, 4, 8, 12
local V = {}
V.PACK = "metallurgic-science-pack"
V.FLOW = {"tungsten-carbide", "tungsten-plate"}
V.DIG = {["tungsten-ore"] = true, calcite = true}   -- by the engineer's hand
V.GATHER = {"calcite", "tungsten-ore"}
V.DUG = {["tungsten-ore"] = true, calcite = true, ["tungsten-carbide"] = true}   -- never ordered from home
-- made on the spot, and what of it comes from home
V.MADE = {
  foundry = {}, ["big-mining-drill"] = {},   -- their parts are ordered by the pieces that fill the machines
  ["rocket-silo"] = {["steel-plate"] = 1000, concrete = 1000, pipe = 100, ["processing-unit"] = 200, ["electric-engine-unit"] = 200},
}
V.SILO_KIT = true   -- its silo flies with the landing kit (manifest.lua): with the concrete made there the rest of it has room in the hold
V.STOCK = {["processing-unit"] = 100, ["low-density-structure"] = 100, ["rocket-fuel"] = 100}   -- for two rockets
-- to mend what a demolisher flattens: comes with the first load and is kept in stock
V.LOAD = 800                        -- packs that are worth a flight
V.SPARE = {["transport-belt"] = 60, ["underground-belt"] = 12, ["fast-underground-belt"] = 8, ["medium-electric-pole"] = 5, ["big-electric-pole"] = 5, pipe = 20, ["pipe-to-ground"] = 6, ["electric-mining-drill"] = 1, inserter = 2, ["repair-pack"] = 50,
  -- (seven underground belts broke one after the other, and the works stood still for a hundred thousand ticks: the engineer makes them by hand, but the last plates were gone)
  ["iron-plate"] = 300, ["iron-gear-wheel"] = 60}
-- Guaranteed opening items in build order, for pre-loading the freighter before the planet is surveyed.
V.OPEN = {
  {"cargo-landing-pad", 1}, {"roboport", 1}, {"medium-electric-pole", 12}, {"storage-chest", 2},
  {"substation", 2}, {"solar-panel", 48}, {"accumulator", 52},
  {"construction-robot", 30}, {"logistic-robot", 10},
  {"pumpjack", 1}, {"offshore-pump", 1}, {"assembling-machine-2", 1}, {"chemical-plant", 1},
  {"passive-provider-chest", 1}, {"long-handed-inserter", 4}, {"inserter", 7}, {"bulk-inserter", 1},
  {"transport-belt", 60}, {"underground-belt", 12}, {"fast-underground-belt", 8},
  {"pipe", 20}, {"pipe-to-ground", 6}, {"big-electric-pole", 5}, {"electric-mining-drill", 1},
  {"repair-pack", 50}, {"iron-gear-wheel", 20}, {"iron-plate", 200},
  -- the rest of the colony without its silo, the least it took on three maps: a hold with bays has room for it, and the rockets are free while the labs still look for the way
  {"solar-panel", 24}, {"accumulator", 26}, {"roboport", 10}, {"electronic-circuit", 120}, {"steel-plate", 200}, {"refined-concrete", 80}, {"lubricant-barrel", 2}, {"assembling-machine-2", 2},
  {"electric-engine-unit", 40}, {"advanced-circuit", 40}, {"electric-mining-drill", 14}, {"iron-gear-wheel", 400}, {"iron-plate", 860}, {"medium-electric-pole", 12}, {"big-electric-pole", 24},
  {"inserter", 3}, {"bulk-inserter", 1}, {"substation", 1}, {"speed-module", 2},
  -- what the slabs for the silo are made of, and the silo itself with the parts of its first rocket. (The ship hangs over home for seventy thousand ticks before the labs find the way.)
  {"stone-brick", 520}, {"assembling-machine-2", 4}, {"chemical-plant", 2}, {"inserter", 9},
  {"electric-engine-unit", 200}, {"processing-unit", 250}, {"low-density-structure", 50}, {"pipe", 100}, {"steel-plate", 1000}, {"rocket-fuel", 50},
}
V.WATCH = {"tungsten-ore", "calcite", "coal", "carbon", "tungsten-carbide", "tungsten-plate", V.PACK, "foundry", "big-mining-drill"}
local function k2(x, y) return x * 4096 + y end
local function h(F, d) return floor(F:dir(d) / 4) + 1 end

---------------------------------------------------------------- the works
-- Local tiles; the copper foundry stands on -2 .. 2 both ways. Copper and iron foundries below, science and tungsten plate above them, carbide to
-- the left. Pipes: lava along y = 3, acid along y = -9. Belts: stone down x = 4, calcite up x = 5, ore along y = -11, coal along y = -4.
V.W, V.H, V.X, V.Y = 28, 19, -15, -13
local function works(F, export)
  local o = {pipes = {}, belts = {}, small = {}, late = {}, export = {}, F = {}}
  local function put(l, n, x, y, d, w, q, extra) l[#l + 1] = F:ent(n, x, y, d, w, q, extra) end
  local P, L, S = o.pipes, o.belts, o.small
  for x = -1, 2 do put(P, "pipe", x, 3) end
  put(P, "pipe-to-ground", 3, 3, W); put(P, "pipe-to-ground", 6, 3, EA); put(P, "pipe", 7, 3); put(P, "pipe", 8, 3)
  for _, x in ipairs{-1, 8} do put(P, "pipe", x, -3); put(P, "pipe", x, -4) end
  for x = -10, -5 do put(P, "pipe", x, -9) end
  for y = 4, -1, -1 do put(L, "transport-belt", 5, y, N) end
  for y = -2, 4 do put(L, "transport-belt", 4, y, SO) end
  for x = -12, 9 do put(L, "transport-belt", x, -11, EA) end
  for x = -14, -9 do put(L, "transport-belt", x, -4, EA) end
  put(L, "transport-belt", 5, -7, W); put(L, "transport-belt", 4, -7, W)
  -- Calcite in, stone out. Lava leaves far more stone than metal: 5.6 pieces a second from the copper foundry, 3.8 from the iron one. A foundry that cannot get
  -- rid of it stands still. So the stone runs right beside the copper foundry, where one bulk arm keeps up; the other one has two long arms.
  put(S, "long-handed-inserter", 3, 0, EA); put(S, "inserter", 6, -1, W)
  put(S, K.locked("bulk-inserter") and "fast-inserter" or "bulk-inserter", 3, 1, W)
  for _, y in ipairs{1, 2} do put(S, "long-handed-inserter", 6, y, EA) end
  -- tungsten ore to the carbide machine and the plate foundry; plates and carbide to the science foundry
  put(S, "long-handed-inserter", -4, -9, N); put(S, "inserter", 9, -10, N)
  -- (these three only when the plate foundry makes plates: before that they would carry off the drills it makes and the carbide)
  put(o.late, "inserter", 6, -7, EA); put(o.late, "inserter", 3, -7, EA); put(o.late, "inserter", -3, -7, W)
  put(S, "inserter", -7, -7, W); put(S, "inserter", -9, -5, SO)
  put(S, "inserter", 0, -4, N); put(S, "passive-provider-chest", 0, -3, nil, 1, 1, {role = "packs"})
  for _, p in ipairs{{-3, -5}, {-7, -8}, {3, -1}, {6, 0}, {6, -8}} do put(S, "medium-electric-pole", p[1], p[2]) end
  put(S, "assembling-machine-2", -6, -8, N, 3, 3, {recipe = "tungsten-carbide", role = "carbide", takes = true})
  o.carbide = S[#S]
  put(S, "chemical-plant", -10, -8, N, 3, 3, {recipe = "carbon"})
  o.F.copper = F:ent("foundry", -2, -2, N, 5, 5, {recipe = "molten-copper-from-lava"})
  o.F.iron = F:ent("foundry", 7, -2, N, 5, 5, {recipe = "molten-iron-from-lava"})
  o.F.science = F:ent("foundry", -2, -9, N, 5, 5, {recipe = V.PACK, role = V.PACK})
  o.F.plate = F:ent("foundry", 7, -9, N, 5, 5, {recipe = "big-mining-drill", role = "plate", takes = true})
  if export then
    put(o.export, "inserter", -5, -5, N, 1, 1, {role = "carbide_export", filter = {}})
    put(o.export, "passive-provider-chest", -5, -4, nil, 1, 1, {role = "carbide_store", bar = 7})
    put(o.export, "inserter", 6, -6, EA, 1, 1, {role = "plate_export", filter = {}})
    put(o.export, "passive-provider-chest", 5, -6, nil, 1, 1, {role = "plate_store", bar = 4})
  end
  return o
end
-- Barrels are emptied into the machine that makes foundries.
local function yard(F)
  return {F:ent("assembling-machine-2", 0, 0, N, 3, 3, {recipe = "empty-lubricant-barrel", role = "barrels"}), F:ent("pipe", 1, 3),
    F:ent("assembling-machine-2", 0, 4, N, 3, 3, {recipe = "foundry", role = "maker", takes = true}), F:ent("medium-electric-pole", 3, 3)}
end

---------------------------------------------------------------- tungsten
-- The line demolishers walk, as pieces of straight line.
local function patrols()
  local s, seen, out = E.surface(), {}, {}
  for x = -floor(T.R / 32), floor(T.R / 32) - 1 do for y = -floor(T.R / 32), floor(T.R / 32) - 1 do
    local t = s.get_territory_for_chunk{x, y}
    if t and t.valid then
      local p = t.get_patrol_path()
      local key = #p .. ":" .. floor(p[1].x) .. ":" .. floor(p[1].y)
      if not seen[key] then
        seen[key] = true
        for i = 1, #p do local q = p[i % #p + 1]; out[#out + 1] = {p[i].x, p[i].y, q.x, q.y} end
      end
    end
  end end
  return out
end
local function clear_of(lines, x, y, w, q, gap)
  local cx, cy = x + w / 2, y + q / 2
  for _, l in ipairs(lines) do
    local dx, dy = l[3] - l[1], l[4] - l[2]
    local len = dx * dx + dy * dy
    local k = len > 0 and max(0, min(1, ((cx - l[1]) * dx + (cy - l[2]) * dy) / len)) or 0
    if max(abs(l[1] + k * dx - cx) - w / 2, abs(l[2] + k * dy - cy) - q / 2) < gap then return false end
  end
  return true
end
-- Two pairs of big drills along a belt. Returns the frame: the belt leaves at (0, 11) heading +b.
local function tungsten_site(col, lines, tx, ty)
  local best
  for rot = 0, 3 do for x = -T.R + 20, T.R - 20, 2 do for y = -T.R + 20, T.R - 20, 2 do
    if T.ore("tungsten-ore", x - 6, y - 6, 12, 12) >= 60 then
      local F = frame(nil, x, y, rot)
      local rx, ry, rw, rh = F:rect(-5, 0, 11, 12)
      if T.clear(rx, ry, rw, rh) and E.rect_free(col, rx, ry, rw, rh) then
        local least = 1e9
        for _, a in ipairs{-5, 1} do for _, b in ipairs{0, 6} do local ox, oy, ow, oh = F:rect(a - 4, b - 4, 13, 13); least = min(least, T.ore("tungsten-ore", ox, oy, ow, oh)) end end
        if least >= 50 then
          local ex, ey = F:tile(0, 13)
          local v = abs(ex - tx) + abs(ey - ty) - min(least, 120) * 0.5
          if (not best or v < best.v) and T.clear(ex, ey, 1, 1) and clear_of(lines, rx, ry, rw, rh, 9) then best = {v = v, x = x, y = y, rot = rot} end
        end
      end
    end
  end end end
  return best and frame(nil, best.x, best.y, best.rot)
end

---------------------------------------------------------------- concrete
-- A thousand slabs for the silo are ten rockets out of sixteen, and the silo at home takes five thousand ticks for each: the first big load stood there for a hundred and seventy thousand. Bricks for all
-- of them fit into one. The iron ore lies in the hold of every ship, water comes from acid and calcite. Local tiles: acid goes in at the top (0, -1), one plant turns it into steam, the
-- one below that into water, and `MIX` machines hang from the pipe under them.
local MIX, SLABS = 4, 1000
V.MW, V.MH, V.MX, V.MY = 3 * MIX + 2, 13, -2, -1
function V.mixer(F)
  local o = {pipes = {}, works = {}}
  local function put(l, n, x, y, d, w, q, extra) l[#l + 1] = F:ent(n, x, y, d, w, q, extra); return l[#l] end
  local P, L = o.pipes, o.works
  put(P, "pipe", 0, -1)
  o.acid = put(L, "chemical-plant", 0, 0, N, 3, 3, {recipe = "acid-neutralisation"})
  put(L, "chemical-plant", 0, 3, N, 3, 3, {recipe = "steam-condensation"})
  put(L, "inserter", -1, 1, W); o.calcite = put(L, "iron-chest", -2, 1, nil, 1, 1, {role = "hamper_calcite"})   -- (a plain chest is a store: the engineer took out for the last machine what lay there for the first)
  put(L, "medium-electric-pole", -1, 4)
  for x = 0, 3 * MIX - 2 do put(P, "pipe", x, 6) end
  o.bins = {}
  for i = 0, MIX - 1 do
    put(L, "assembling-machine-2", 3 * i, 7, N, 3, 3, {recipe = "concrete"})
    put(L, "inserter", 3 * i, 10, SO); o.bins[i + 1] = put(L, "iron-chest", 3 * i, 11, nil, 1, 1, {role = "hamper_mix" .. i})
    put(L, "inserter", 3 * i + 2, 10, N); put(L, "passive-provider-chest", 3 * i + 2, 11)
    put(L, "medium-electric-pole", 3 * i + 1, 10)
  end
  return o
end
-- Beside the works, with a branch from the acid that is there anyway. Without room or a way for the pipe nothing is changed, and the slabs come from home.
local function concrete(col, lines, cx, cy, first)
  if not col.cfg.local_concrete then return end
  local plain, own = {}, {}
  for _, u in ipairs(col.units) do if u.kind == "acid" then for _, e in ipairs(u.ents) do
    own[k2(floor(e.x), floor(e.y))] = true
    if e.n == "pipe" then plain[#plain + 1] = e end
  end end end
  if #plain == 0 then return "no plain pipe" end
  R.norm_ug(col.ug)
  local outer, why = col.journal, "no room"
  col.journal = {}
  local F = D.find_block(col, V.MW, V.MH, V.MX, V.MY, cx, cy, 60, function(G)
    local x, y = G:at(0, -1)
    local x0, y0, w, q = G:rect(V.MX, V.MY, V.MW, V.MH)
    if not clear_of(lines, x0, y0, w, q, 9) then return 1e9 end
    local d = 1e9
    for _, e in ipairs(plain) do d = min(d, abs(e.x - x) + abs(e.y - y)) end
    return 2 * d + 0.3 * (abs(x - cx) + abs(y - cy))
  end)
  local o, run = F and V.mixer(F), nil
  if o then
    why = "no way for the acid"
    local ix, iy = F:tile(0, -1)
    table.remove(o.pipes, 1)
    local x0, y0, w, q = F:rect(V.MX, V.MY, V.MW, V.MH)
    for x = x0, x0 + w - 1 do for y = y0, y0 + q - 1 do E.set(col, "occ", k2(x, y), nil) end end
    E.claim(col, o.pipes); E.claim(col, o.works)
    local ends = {}
    for _, e in ipairs(plain) do for t = 1, 4 do
      local ax, ay = floor(e.x) + R.DX[t], floor(e.y) + R.DY[t]
      if not col.occ[k2(ax, ay)] and T.clear(ax, ay, 1, 1) and D.alone(col, ax, ay, own) then ends[#ends + 1] = {ax, ay, abs(ax - ix) + abs(ay - iy)} end
    end end
    table.sort(ends, function(p, t) if p[3] ~= t[3] then return p[3] < t[3] end return k2(p[1], p[2]) < k2(t[1], t[2]) end)
    for i = 1, min(9, #ends) do run = run or R.pipe(col, {{ix, iy, h(F, N)}}, ends[i][1], ends[i][2]) end
  end
  if not run then E.rollback(col, 0); col.journal = outer; E.log{event = "vulcanus", concrete = why}; return why end
  E.claim(col, run)
  col.journal = outer
  local after = {[first.id] = true}
  E.emit(col, "mixer-pipe", o.pipes, {nowire = true}); E.emit(col, "mixer-pipe", run, {nowire = true})
  local u = E.emit(col, "mixer", o.works, {size = 60})
  for _, q in ipairs(col.units) do if q.kind == "mixer" and not q.poles then q.deps = q.deps or {}; q.deps[first.id] = true end end   -- (the labs learn of both recipes from the first piece of calcite)
  after = {[u.id] = true}
  local function feed(e, n, q) E.add(col, {kind = "mixer-feed", ents = {}, extra = {[n] = q}, loads = {{n = n, q = q, at = e.n, x = e.x, y = e.y}}, deps = after}) end
  for _ = 1, 4 do feed(o.calcite, "calcite", ceil(SLABS / 36) + 2) end   -- ninety of water from each, ten for a slab. (A few at a time: the machines begin with the first of them)
  for _, e in ipairs(o.bins) do feed(e, "stone-brick", ceil(SLABS / 2 / MIX) + 5); feed(e, "iron-ore", ceil(SLABS / 10 / MIX) + 1) end
  col.cast = {concrete = {}}
  E.log{event = "vulcanus", concrete = "here", pipe = #run, at = {F:at(0, 0)}}
end

---------------------------------------------------------------- stone back into the lava
-- The nearest place where a belt can end two tiles from lava: belt, inserter, lava in a row.
local function dump(col, x, y)
  local best
  for _, k in ipairs(T.water) do
    local wx = floor(k / 4096 + 0.5); local wy = k - wx * 4096
    local d = abs(wx - x) + abs(wy - y)
    if (not best or d < best.d) and d > 6 then for q = 1, 4 do
      local ix, iy, bx, by = wx - R.DX[q], wy - R.DY[q], wx - 2 * R.DX[q], wy - 2 * R.DY[q]
      if (not best or d < best.d) and T.clear(ix, iy, 1, 1) and T.clear(bx, by, 1, 1) and not col.occ[k2(ix, iy)] and not col.occ[k2(bx, by)] and T.clear(bx - R.DX[q], by - R.DY[q], 1, 1) and not col.occ[k2(bx - R.DX[q], by - R.DY[q])] then
        best = {d = d, bx = bx, by = by, q = q, arm = {n = K.locked("bulk-inserter") and "fast-inserter" or "bulk-inserter", x = ix + 0.5, y = iy + 0.5, d = R.DIR[(q + 1) % 4 + 1]}}
      end
    end end
  end
  return best
end

---------------------------------------------------------------- what only this ground can make
-- Orders for the engineer: ore into the carbide machine, parts into the machine that makes foundries, parts into the foundry that makes drills.
local function order(col, kind, to, parts, deps)
  local l, names = {}, {}
  for n in pairs(parts) do names[#names + 1] = n end
  table.sort(names)
  for _, n in ipairs(names) do l[#l + 1] = {n = n, q = parts[n], at = to.n, x = to.x, y = to.y} end
  return E.add(col, {kind = kind, ents = {}, extra = parts, loads = l, deps = deps, makes = true})
end
local function dig_carbide(col, k, deps) return order(col, "carbide", col.at.carbide, {["tungsten-ore"] = 2 * k}, deps) end
local function make_foundry(col, deps) return order(col, "foundry", col.at.maker, {["tungsten-carbide"] = 50, ["steel-plate"] = 50, ["electronic-circuit"] = 30, ["refined-concrete"] = 20}, deps) end
local function make_drill(col, deps) return order(col, "drill", col.at.plate, {["electric-mining-drill"] = 1, ["tungsten-carbide"] = 20, ["electric-engine-unit"] = 10, ["advanced-circuit"] = 10}, deps) end
-- One more of something that got lost. (Drills only while the plate foundry still makes them.)
V.REMAKE = {foundry = true, ["big-mining-drill"] = true}
function V.remake(col, item)
  if item == "foundry" then dig_carbide(col, 50); make_foundry(col)
  elseif item == "big-mining-drill" then dig_carbide(col, 20); make_drill(col) end
end
function V.design(col)
  local lines = patrols()
  T.bad = {}
  for _, l in ipairs(lines) do
    local n = max(1, ceil(max(abs(l[3] - l[1]), abs(l[4] - l[2])) / 2))
    -- Keep the wide exclusion for poles. Give belt mouths a narrower
    -- high-risk core that one red underground pair can actually span.
    for i = 0, n do
      local x, y = floor(l[1] + (l[3] - l[1]) * i / n), floor(l[2] + (l[4] - l[2]) * i / n)
      for a = -5, 5 do for b = -5, 5 do
        local k = k2(x + a, y + b)
        T.bad[k] = max(T.bad[k] or 0, max(abs(a), abs(b)) <= 2 and 4 or 1)
      end end
    end
  end
  -- a place between what is needed most: lava beside it, the other ores not far
  local function near(name) local b; for x = -T.R + 20, T.R - 36, 16 do for y = -T.R + 20, T.R - 36, 16 do local q = T.ore(name, x, y, 16, 16); if q > 60 then local d = abs(x) + abs(y); if not b or d < b.d then b = {d = d, x = x + 8, y = y + 8} end end end end return b end
  local cal, coal = near("calcite"), near("coal")
  if not cal or not coal then return false, "no calcite or coal" end
  local pools = {}
  for i = 1, #T.water, 23 do local k = T.water[i]; local x = floor(k / 4096 + 0.5); pools[#pools + 1] = {x, k - x * 4096} end
  local geyser = E.surface().find_entities_filtered{name = "sulfuric-acid-geyser", area = {{-T.R + 40, -T.R + 40}, {T.R - 40, T.R - 40}}}
  if #geyser == 0 then return false, "no acid" end
  local best, sites = nil, {}
  for _, g in pairs(geyser) do sites[#sites + 1] = g.position end
  for x = -T.R + 60, T.R - 60, 8 do for y = -T.R + 60, T.R - 60, 8 do
    local lower = abs(cal.x - x) + abs(cal.y - y) + abs(coal.x - x) + abs(coal.y - y)
    if (not best or lower < best.v) and E.buildable(x - 18, y - 16, 36, 26) then
      local lava, acid = 1e9, 1e9
      for _, p in ipairs(pools) do lava = min(lava, abs(p[1] - x) + abs(p[2] - y)) end
      for _, g in ipairs(sites) do acid = min(acid, abs(g.x - x) + abs(g.y - y)) end
      local v = 2 * lava + 0.7 * acid + lower
      if (not best or v < best.v) and clear_of(lines, x - 18, y - 16, 36, 26, 9) then best = {v = v, x = x, y = y} end
    end
  end end
  if not best then return false, "no site" end
  col.hub = {x = best.x, y = best.y}
  local F = D.find_block(col, V.W, V.H, V.X, V.Y, best.x, best.y, 24, function(F) local a, b = F:at(0, 0); return abs(a - best.x) + abs(b - best.y) end, nil, 5)
  if not F then return false, "no room for the works" end
  if not C.base(col, best.x, best.y, 70) then return false, "no landing site" end
  local armory = col.cfg and Exports.on(col.cfg) and (col.cfg.edge or col.cfg.aquilo_armory)
  local o = works(F, armory)
  -- the ground of the block opens for what comes in; its pieces are claimed as they are emitted
  local x0, y0, w0, h0 = F:rect(V.X, V.Y, V.W, V.H)
  for a = x0, x0 + w0 - 1 do for b = y0, y0 + h0 - 1 do col.occ[k2(a, b)] = nil end end
  for _, l in ipairs{o.pipes, o.belts, o.small, o.late, o.export, {o.F.copper, o.F.iron, o.F.science, o.F.plate}} do E.claim(col, l) end
  local function tile(a, b) return F:tile(a, b) end
  -- a few tiles before every way in and out stay closed until it is that one's turn, so that no other run walls it in
  local WAY = {acid = {-11, -9, -1, 0}, lava = {-2, 3, -1, 0}, calcite = {5, 5, 0, 1}, stone = {4, 5, 0, 1}, coal = {-15, -4, -1, 0}, tungsten = {-13, -11, -1, 0}}
  local function way(n, shut) local w = WAY[n]; for q = 0, 3 do local k = k2(tile(w[1] + q * w[3], w[2] + q * w[4])); if shut then col.occ[k] = col.occ[k] or "way" elseif col.occ[k] == "way" then col.occ[k] = nil end end end
  for n in pairs(WAY) do way(n, true) end

  local first = E.add(col, {kind = "sample", ents = {}, extra = {calcite = 1}})   -- the first piece teaches what calcite is good for
  -- power first: robots, pumps and drills live on it
  C.fields(col, 1)
  C.robots(col, 30, 10)
  C.fields(col, 1)
  way("acid"); way("lava")
  local gx, gy = tile(-11, -9)
  local ok, why = C.wells(col, "acid", "sulfuric-acid-geyser", 1, gx, gy)
  if not ok then return false, why end
  gx, gy = tile(-2, 3)
  ok, why = C.pump(col, "lava", gx, gy)
  if not ok then return false, why end
  E.emit(col, "works-pipe", o.pipes, {nowire = true})
  E.emit(col, "works-belt", o.belts, {nowire = true, size = 60})
  local small = E.emit(col, "works", o.small, {size = 40})
  -- stone: from the works to the nearest lava
  way("stone")
  local sx, sy = tile(4, 5)
  local q = dump(col, sx, sy)
  if not q then return false, "no place for stone" end
  E.claim(col, {q.arm})
  local run = D.run_belt(col, "stone", sx, sy, h(F, SO), q.bx, q.by, q.q)
  if not run then return false, "stone run" end
  E.emit(col, "stone-belt", run, {nowire = true, size = 40})
  E.emit(col, "stone", {q.arm, E.spot(col, q.arm.x, q.arm.y, "medium-electric-pole", 3)})
  way("coal")
  gx, gy = tile(-15, -4)
  ok, why = C.mine(col, "coal", "coal", 4, gx, gy, h(F, EA)); if not ok then return false, why end
  way("calcite")
  gx, gy = tile(5, 5)
  ok, why = C.mine(col, "calcite", "calcite", 4, gx, gy, h(F, N)); if not ok then return false, why end
  -- the tungsten mine and its long belt
  way("tungsten")
  gx, gy = tile(-13, -11)
  local M = tungsten_site(col, lines, gx, gy)
  if not M then return false, "no tungsten" end
  local mine, belt = {}, {}
  for m = 0, 1 do
    for _, a in ipairs{-5, 1} do mine[#mine + 1] = M:ent("big-mining-drill", a, 6 * m, a < 0 and EA or W, 5, 5) end
    belt[#belt + 1] = M:ent("medium-electric-pole", 1, 6 * m + 5)
  end
  local mb = {}
  for b = 0, 11 do mb[#mb + 1] = M:ent("transport-belt", 0, b, SO) end
  E.claim(col, mine); E.claim(col, belt); E.claim(col, mb)
  sx, sy = M:tile(0, 12)
  run = D.run_belt(col, "tungsten", sx, sy, h(M, SO), gx, gy, h(F, EA))
  if not run then return false, "tungsten run" end
  E.emit(col, "tungsten-belt", mb, {nowire = true}); E.emit(col, "tungsten-belt", run, {nowire = true, size = 40})
  E.emit(col, "tungsten-pole", belt)
  -- the yard, close to the works so that the engineer's rounds stay short
  local cx, cy = F:at(0, 0)
  local Y = D.find_block(col, 4, 7, 0, 0, cx, cy, 40, function(G) local a, b = G:at(2, 3); return abs(a - cx) + abs(b - cy) end, nil, 1)
  if not Y then return false, "no yard" end
  local yd = yard(Y)
  E.emit(col, "yard", yd)

  -- what only the engineer can do. Each step waits for what it needs: ore for carbide, carbide for a foundry, a foundry and its iron for the drills
  local function at(e) return {n = e.n, x = e.x, y = e.y} end
  local em = yd[1]
  col.at = {carbide = at(o.carbide), maker = at(yd[3]), plate = at(o.F.plate)}
  small = {[small.id] = true}
  E.add(col, {kind = "barrels", ents = {}, extra = {["lubricant-barrel"] = 2}, loads = {{n = "lubricant-barrel", q = 2, at = em.n, x = em.x, y = em.y}}})
  local function stand(e, after) make_foundry(col, after); return E.add(col, {kind = "works", ents = {e}}) end
  dig_carbide(col, 50, small); stand(o.F.iron)
  dig_carbide(col, 50, small)
  local plate = stand(o.F.plate)
  local dug = {}
  for i, e in ipairs(mine) do
    -- (a foundry gives half as much again, and one or two spare drills are worth having)
    if i <= ceil((#mine + 1) / 1.5) then dig_carbide(col, 20, small); make_drill(col, {[plate.id] = true}) end
    dug[E.add(col, {kind = "tungsten-mine", ents = {e}}).id] = true
  end
  local turn = E.add(col, {kind = "recipe", ents = {}, act = {role = "plate", recipe = "tungsten-plate"}, deps = dug})
  E.add(col, {kind = "works", ents = o.late, frame = "p0", deps = {[turn.id] = true}})
  stand(o.F.copper, {[turn.id] = true})
  local sci_u = stand(o.F.science, {[turn.id] = true})   -- the drills come before these: from then on ore and carbide come by themselves
  if #o.export > 0 then E.add(col, {kind = "export", ents = o.export, frame = "p0", deps = {[sci_u.id] = true}}) end
  col.carbide_ent = o.carbide
  col.tungsten_drills = mine
  concrete(col, lines, cx, cy, first)
  C.silo(col)
  C.fields(col, 1)
  return true
end
-- Speed modules go into carbide and tungsten drills only after those entities actually exist (fixing the silent pre-build module completion bug).
local function modules(col)
  if K.locked("speed-module") then return end
  local carbide = col.role and col.role.carbide
  if not col.carbide_mod and carbide and carbide.valid and col.carbide_ent then
    col.carbide_mod = true
    E.modules(col, "speed", {col.carbide_ent}, "speed-module")
  end
  if not col.drill_mod and col.silo and col.silo.valid and col.tungsten_drills then
    local list, all = {}, true
    for _, e in ipairs(col.tungsten_drills) do
      all = all and e.e and e.e.valid
      list[#list + 1] = e
    end
    if all and #list > 0 then
      col.drill_mod = true
      E.modules(col, "drill-speed", list, "speed-module")
    end
  end
end
-- Meter tungsten-carbide (280) and tungsten-plate (120) exports for Aquilo's railgun armory without starving early metallurgic science.
local function exports(col)
  local r = col.role
  if not (r and r.carbide_export and r.carbide_export.valid and r.carbide_store and r.carbide_store.valid
      and r.plate_export and r.plate_export.valid and r.plate_store and r.plate_store.valid) then return end
  local packs = r[V.PACK]
  local done = packs and packs.valid and (packs.products_finished or 0) or 0
  if done < 200 then return end
  col.export_stock = col.export_stock or {}
  local function meter(arm, box, item, cap, divisor)
    local step = floor((done - 200) / divisor)
    local q = col.export_stock[item] or {held = 0, step = 0}
    col.export_stock[item] = q
    local earned = max(0, step - q.step)
    q.step = step
    local stock = box.get_item_count(item)
    local collected = max(0, q.held - stock)
    local remaining = max(0, cap - (col.exported and col.exported[item] or 0))
    local target = min(remaining, step, (q.target or 0) - collected + earned)
    q.held = min(stock, target, q.target or 0)
    local red = defines.wire_connector_id.circuit_red
    local a, b = arm.get_wire_connector(red, true), box.get_wire_connector(red, true)
    if not a.is_connected_to(b) then a.connect_to(b) end
    local c = arm.get_control_behavior()
    if not c or q.target ~= target then
      c = arm.get_or_create_control_behavior()
      arm.inserter_stack_size_override = 1
      c.circuit_enable_disable = true
      c.circuit_condition = {first_signal = {type = "item", name = item}, comparator = "<", constant = target}
      arm.set_filter(1, item)
      q.target = target
    end
  end
  meter(r.carbide_export, r.carbide_store, "tungsten-carbide", 280, 5)
  meter(r.plate_export, r.plate_store, "tungsten-plate", 120, 12)
end
-- Slabs that are not there after three quarters of an hour are ordered from home after all.
local function slabs(col)
  if col.cast and col.cast.concrete and col.landed and game.tick - col.landed > V.PATIENT and not (col.silo and col.silo.valid) and (col.stock_seen.concrete or 0) < SLABS then
    col.cast = nil
    E.log{event = "vulcanus", concrete = "from home", have = col.stock_seen.concrete or 0}
  end
end
V.PATIENT = 230000
function V.tend(col)
  slabs(col)
  modules(col)
  exports(col)
end
C.PLANET.vulcanus = V
return V
