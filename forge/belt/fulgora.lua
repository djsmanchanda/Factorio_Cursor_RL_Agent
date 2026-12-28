-- Path: forge/belt/fulgora.lua | Purpose: Pick a scrap plateau, weather its storms and turn the mine into rockets and electromagnetic packs.
local C = require("colony")
local D = require("design")
local E = require("engine")
local K = require("tech")
local R = require("router")
local T = require("terrain")
local frame = require("frame")
local Exports = require("exports")
local abs, min, max, floor, ceil = math.abs, math.min, math.max, math.floor, math.ceil
local N, EAST, S, W = 0, 4, 8, 12
local EMP, PACK, PLATE = "electromagnetic-plant", "electromagnetic-science-pack", "holmium-plate"
local PU, LDS, STEEL = "processing-unit", "low-density-structure", "steel-plate"
local BELT, ARM, BOX = "transport-belt", "fast-inserter", "passive-provider-chest"
local ROD, VAULT = "lightning-rod", "fulgoran-ruin-vault"
local F = {PACK = PACK, LOAD = 400, FLOW = {PLATE, "superconductor", "supercapacitor"}, DIG = {}, GATHER = {}, DUG = {[EMP] = true}, STOCK = {}, SPARE = {}}
F.WATCH = {"scrap", "holmium-ore", PLATE, EMP, "superconductor", "supercapacitor", PACK, "rocket-fuel", "rocket-part", "accumulator"}
F.OPEN = {{"cargo-landing-pad", 1}, {"roboport", 1}, {"storage-chest", 2}, {"medium-electric-pole", 2},
  {"copper-cable", 24}, {STEEL, 16}, {"stone-brick", 8}, {"construction-robot", 30}, {"logistic-robot", 15}, {"accumulator", 110}}
-- Only the imported share. The recycler and rod are hand crafts. The four plants are assembled in the local mall.
F.MADE = {
  [ROD] = {["copper-cable"] = 12, [STEEL] = 8, ["stone-brick"] = 4},
  recycler = {[PU] = 6, [STEEL] = 20, ["iron-gear-wheel"] = 40, concrete = 20},
  ["rocket-silo"] = {pipe = 100, ["electric-engine-unit"] = 200}
}
-- Drains past the accumulators, which take whatever is left over there. (With one, all the iron and batteries nobody wants went through a single recycler: drills waited for room on the
-- belt for 85 of 100 ticks. Three make 156 to 168 packs in a hundred thousand ticks instead of 83 to 95, two make 132 to 135.
-- With seven the recyclers at the head of the belt wait for a tenth of the time and not for a quarter, and five colonies made 6 to 16 per cent more in two and a half million ticks.)
F.TAIL, F.LONG, F.WHOLE = 3, 7, 10
F.FAR = 110    -- tiles from a scrap belt to the last strips it looks for
F.BANK = 110   -- accumulators that come with the kit; the colony makes the rest
F.PROVEN = 600 -- crafts of packs, a thousand packs, before drills and drains get the better speed modules
-- Bring finished parts on a regular supply flight, after the landing kit. Once the engineer
-- leaves, even a short replacement strip needs real belts instead of their plates and gears.
local STRIP = {["transport-belt"] = 100, ["underground-belt"] = 12, ["fast-underground-belt"] = 4,
  ["medium-electric-pole"] = 10, ["big-electric-pole"] = 2, ["electric-mining-drill"] = 12,
  ["stone-brick"] = 8, ["copper-cable"] = 24}
local STRIP_RED = {["fast-transport-belt"] = 100, ["fast-underground-belt"] = 16,
  ["medium-electric-pole"] = 10, ["big-electric-pole"] = 2, ["electric-mining-drill"] = 16,
  ["stone-brick"] = 8, ["copper-cable"] = 24}
function F.reserve(col)
  return col.silo and col.silo.valid and not col.no_strip and (col.red_belt and STRIP_RED or STRIP) or {}
end
local function key(x, y) return x * 4096 + y end
local function dist(a, b) return (a.x - b.x)^2 + (a.y - b.y)^2 end
local function heading(d) return d / 4 + 1 end

-- A single belt passes all the consumers. Nothing is sorted into a branch that has to keep moving.
-- The second row eats the gears, cables and surplus circuits and side-loads the other lane.
function F.line(G, n, sinks, exports, offset, tail, belt_name)
  local bname = belt_name or BELT
  tail = tail or F.TAIL
  if not offset then sinks = sinks + tail - 1 end
  local all, groups, fluids = {}, {}, {}
  local function put(kind, name, x, y, d, w, h, opt)
    local e = G:ent(name, x, y, d, w, h, opt)
    groups[kind] = groups[kind] or {}
    table.insert(groups[kind], e)
    all[#all + 1] = e
    return e
  end
  local function belt(x, y, d) put("belt", bname, x, y, d) end
  local function arm(x, y, d, filter, kind)
    return put(kind or "arms", ARM, x, y, d, 1, 1, {filter = filter})
  end
  local function port(fluid, x, y, d, late)
    local a, b = G:tile(x, y)
    fluids[fluid] = fluids[fluid] or {}
    table.insert(fluids[fluid], {a, b, heading(G:dir(d)), late = late})
  end
  local function machine(name, recipe, x, y, d)
    local size = name == EMP and 4 or 3
    return put(name == EMP and "plants" or "works", name, x, y, d, size, size, {role = recipe, process = recipe})
  end
  -- Independent drains. Each recycler discharges into its own input store. The input arm
  -- stops well before any stack fills. Its two return arms never stop.
  local function finish(last)
    for i = 1, sinks do
      local x, id = last - 4 * (i - 1), (offset or 0) + i
      arm(x, 1, N, nil, "drain").role = "in"..id
      put("drain", "steel-chest", x, 2, nil, 1, 1, {role = "hamper"..id})
      put("drain", "recycler", x, 3, N, 2, 4)
      arm(x - 1, 2, EAST); belt(x - 2, 2, S); belt(x - 2, 3, S); belt(x - 2, 4, S)
      arm(x - 1, 4, W)
    end
    for x = 0, last do belt(x, 0, EAST) end
    return all, groups, fluids, last + 2
  end
  for i = 0, n - 1 do
    local x = i * 2
    belt(x, -6, EAST); belt(x + 1, -6, EAST)
    local feed = arm(x, -5, N, offset and {} or "scrap")
    if offset then feed.role = "aux_feed"..i end
    put("scrap", "recycler", x, -4, S, 2, 4)
  end
  if offset then
    -- The second belt contributes only solution. No mixed belt or robot transfer between
    -- lines, and no dependency on another set of four electromagnetic plants.
    local x = 2 * n + 2
    machine("chemical-plant", "holmium-solution", x, -4, EAST).role = "aux_solution"
    arm(x, -1, S, "holmium-ore"); arm(x + 2, -1, S, "stone")
    port("water", x + 3, -4, EAST); port("solution", x - 1, -4, W)
    return finish(x + 3 + 4 * (sinks - 1))
  end
  -- Allow the silo its steel, concrete and circuits before the second pass.
  local taps = {{STEEL, 28}, {"concrete", 14}, {PU, 6}, {LDS, 5}}
  for i, tap in ipairs(taps) do
    arm(2 * n + i - 1, 1, N, tap[1])
    put("stores", BOX, 2 * n + i - 1, 2, nil, 1, 1, {bar = tap[2]})
  end
  local recover = {"iron-gear-wheel", "advanced-circuit", "copper-cable", PU}
  local join = 2 * n + #taps + 2 * #recover
  for i, item in ipairs(recover) do
    local x = 2 * n + #taps + (i - 1) * 2
    arm(x, 1, N, item)
    put("recover", "recycler", x, 2, S, 2, 4)
    belt(x, 6, EAST); belt(x + 1, 6, EAST)
  end
  for y = 1, 6 do belt(join, y, N) end

  -- Chemical plants facing east take fluids on the right and deliver them on the left.
  local ice = join + 2
  local solution, plate = ice + 6, ice + 12
  machine("chemical-plant", "ice-melting", ice, -4, EAST)
  arm(ice + 1, -1, S, "ice")
  port("water", ice - 1, -4, W)
  machine("chemical-plant", "holmium-solution", solution, -4, EAST)
  arm(solution, -1, S, "holmium-ore"); arm(solution + 2, -1, S, "stone")
  arm(solution + 5, 1, N, "holmium-ore")
  put("stores", BOX, solution + 5, 2, nil, 1, 1, {bar = 2})
  put("stores", "requester-chest", solution + 1, -6, nil, 1, 1, {ask = {["holmium-ore"] = 10}})
  arm(solution + 1, -5, N, "holmium-ore")
  port("water", solution + 3, -4, EAST); port("solution", solution - 1, -4, W)
  machine("assembling-machine-2", PLATE, plate, -4, W)
  port("solution", plate - 1, -3, W)
  arm(plate + 1, -5, S, PLATE)
  put("stores", BOX, plate + 1, -6, nil, 1, 1, {bar = exports and 8 or 4, role = exports and "plate_store" or nil})
  -- The first plates all go to the plant workshop. Only then is the feed to the science line built.
  local release = arm(plate + 2, -6, W, PLATE, "release")
  belt(plate + 3, -6, N)
  local conductor = plate + 5
  local capacitor, science, cells = conductor + 5, conductor + 10, conductor + 15
  for x = plate + 3, capacitor + 3 do belt(x, -7, EAST) end
  for _, q in ipairs{{conductor, "superconductor", "light"}, {capacitor, "supercapacitor", "electrolyte"}, {science, PACK, "electrolyte"}} do
    local x = q[1]
    machine(EMP, q[2], x, -5, EAST)
    port(q[3], x + 1, -6, N)
    if x ~= science then
      arm(x + 3, -6, N, PLATE)
      arm(x + 4, -3, W, q[2])
    else
      port("solution", x + 2, -1, S)
      arm(x + 3, -6, S, PACK)
      put("stores", BOX, x + 3, -7, nil, 1, 1, {role = "packs"})
    end
  end
  arm(conductor, -1, S, "copper-plate"); arm(conductor + 2, -1, S, "plastic-bar")
  arm(conductor - 1, -3, EAST, {}).role = "conductor_export"
  put("stores", BOX, conductor - 2, -3, nil, 1, 1, {role = "conductor_store", bar = exports and 7 or 3})
  put("stores", "requester-chest", conductor - 2, -5, nil, 1, 1, {role = "breeder_kit"})
  arm(conductor - 1, -5, W)
  if exports then release.role = "plate_feed" end
  arm(capacitor, -1, S, "electronic-circuit"); arm(capacitor + 2, -1, S, "battery")
  machine(EMP, "accumulator", cells, -5, N)
  arm(cells, -1, S, "iron-plate"); arm(cells + 2, -1, S, "battery")
  arm(cells - 1, -3, EAST, "accumulator")
  arm(cells + 4, -3, W, {}).role = "bank_export"
  put("stores", BOX, cells + 5, -3, nil, 1, 1, {role = "bank_store", bar = 2})

  local crack, fuel, salt = ice + 1, ice + 7, ice + 13
  machine("chemical-plant", "heavy-oil-cracking", crack, 2, EAST)
  port("water", crack + 3, 2, EAST); port("heavy", crack + 3, 4, EAST)
  port("light", crack - 1, 4, W)
  machine("assembling-machine-2", "rocket-fuel", fuel, 2, S)
  port("light", fuel + 1, 5, S); arm(fuel, 1, N, "solid-fuel")
  arm(fuel + 3, 3, W, "rocket-fuel")
  put("stores", BOX, fuel + 4, 3, nil, 1, 1, {bar = 18})
  machine(EMP, "electrolyte", salt, 2, N)
  arm(salt + 1, 1, N, "stone")
  port("heavy", salt - 1, 4, W, true); port("solution", salt + 4, 3, EAST, true)
  port("electrolyte", salt + 2, 6, S)

  return finish(cells + 3 + 4 * (tail - 1))
end

-- Reserve every mouth before routing. Each new branch starts at the machine (an underground
-- pipe can start right there) and finishes on a surface pipe of this fluid's tree.
local function hold(col, fluids)
  for _, ports in pairs(fluids) do for _, p in ipairs(ports) do col.occ[key(p[1], p[2])] = "mouth" end end
end
local function plumb(col, fluids)
  local out, late = {}, {}
  for _, ports in pairs(fluids) do for _, p in ipairs(ports) do
    if p.late then late[key(p[1], p[2])] = true end
    col.occ[key(p[1], p[2])], col.fl[key(p[1], p[2])] = "mouth", true
  end end
  local h = fluids.heavy
  local shore = D.shore(col, h[1][1], h[1][2])
  if not shore then return false, "shore" end
  E.claim(col, {shore.e}); out[1] = shore.e
  h[#h + 1] = {shore.x, shore.y, shore.q}
  col.occ[key(shore.x, shore.y)] = "mouth"
  -- Route light and water before solution so solution does not box in water inlets on rotated islands.
  for _, name in ipairs{"electrolyte", "light", "water", "solution", "heavy"} do
    local ports = fluids[name]
    local tree = {ports[1]}
    for i = 2, #ports do
      local p = ports[i]
      local k = key(p[1], p[2])
      col.occ[k], col.fl[k] = nil, nil
      local choices = {}
      for _, q in ipairs(tree) do
        local v = abs(p[1] - q[1]) + abs(p[2] - q[2])
        choices[#choices + 1] = {v, key(q[1], q[2]), q}
      end
      table.sort(choices, function(a, b) if a[1] ~= b[1] then return a[1] < b[1] end return a[2] < b[2] end)
      local run
      for _, choice in ipairs(choices) do
        local goal, q = choice[2], choice[3]
        col.occ[goal], col.fl[goal] = nil, nil
        run = R.pipe(col, {p}, q[1], q[2])
        if run then break end
        col.occ[goal], col.fl[goal] = true, true
      end
      if not run then return false, name.." "..i.." "..R.why end
      E.claim(col, run)
      for j, e in ipairs(run) do if j > 1 or i == 2 then
        out[#out + 1] = e
        if e.n == "pipe" and j > 1 then tree[#tree + 1] = {floor(e.x), floor(e.y)} end
      end end
    end
  end
  -- The plant starts facing north with bidirectional ports. A live oil pipe can empty
  -- into the solution network before the plant has a recipe and its final rotation.
  -- Leave both input joints open until the workshop has made the plant.
  local joints, pipes = {}, {}
  for _, e in ipairs(out) do
    local here = key(floor(e.x), floor(e.y))
    if late[here] then
      joints[#joints + 1] = e
    else pipes[#pipes + 1] = e end
  end
  if #joints ~= 2 then return false, "electrolyte inlets" end
  col.joints = joints
  E.emit(col, "fluid", pipes, {nowire = true})
  return true
end

-- Score a whole rotating row against real drill ground. Keep different approaches to the patch
-- so a bad coast, cliff or inaccessible belt exit need not rule out an island.
local function sites(width, vaults)
  local best, list = {}, {}
  for rot = 0, 3 do
    local G = frame(nil, 0, 0, rot)
    for x = -T.R + 30, T.R - 30, 3 do for y = -T.R + 30, T.R - 30, 3 do
      G.ox, G.oy = x, y
      if E.buildable(G:rect(-1, -9, width + 2, 18)) then
        local a, b = G:tile(-1, -6)
        local ore = T.ore("scrap", a - 40, b - 40, 80, 80)
        if ore >= 100 and T.amount("scrap", a - 40, b - 40, 80, 80) >= 150000 then
          local vx, vy = G:at(width / 2, 0)
          local d, vault
          for _, e in ipairs(vaults) do
            local z = (vx - e.position.x)^2 + (vy - e.position.y)^2
            if not d or z < d then d, vault = z, e end
          end
          local score = math.sqrt(d) + 0.1 * (abs(x) + abs(y)) - min(ore, 320) * 0.2 - min(150, T.ore("scrap", a - 19, b - 19, 38, 38))
          local k = key(floor(x / 20), floor(y / 20)) * 4 + rot
          if not best[k] or score < best[k].score then best[k] = {score = score, G = frame(nil, x, y, rot), vault = vault, k = k} end
        end
      end
    end end
  end
  for _, p in pairs(best) do list[#list + 1] = p end
  table.sort(list, function(a, b) if a.score ~= b.score then return a.score < b.score end return a.k < b.k end)
  return list
end

local function powered(col, e)
  for _, p in ipairs(col.grid) do
    local r = p.e.n == "substation" and 9 or p.e.n == "medium-electric-pole" and 3.5 or 2
    if max(abs(e.x - p.x), abs(e.y - p.y)) <= r then return true end
  end
end
local function wire(col, e)
  if powered(col, e) then return true end
  local p = E.spot(col, e.x, e.y, "substation", 8)
  if not p then return false end
  E.emit(col, "grid", {p})
  return true
end
local function bank(col, count)
  -- For large banks (>264), pre-reserve lightning rods on a 16-tile lattice so dense accumulators cannot block rod placement later.
  if count > 264 then
    col.rods = col.rods or {}
    for dx = -40, 40, 16 do for dy = -40, 40, 16 do
      local p = E.spot(col, col.base.x + dx, col.base.y + dy, ROD, 4)
      if p then
        E.claim(col, {p})
        if wire(col, p) then
          col.rods[#col.rods + 1] = p
          local u = E.add(col, {kind = "rod", ents = {p}})
          local id = table.remove(col.queue)
          table.insert(col.queue, 1 + #col.rods, id)
        end
      end
    end end
  end
  local list = {}
  local max_r = count > 264 and 54 or 46
  for r = 0, max_r, 2 do for dx = -r, r, 2 do for dy = -r, r, 2 do
    if max(abs(dx), abs(dy)) == r then
      local e = E.spot(col, col.base.x + dx, col.base.y + dy, "accumulator", 0)
      if e then
        E.claim(col, {e})
        if not wire(col, e) then return false end
        list[#list + 1] = e
        if #list == count then
          if col.aux then list[min(count, F.BANK)].role = "aux_charge" end
          local first, rest = {}, {}
          for i, a in ipairs(list) do table.insert(i <= F.BANK and first or rest, a) end
          E.emit(col, "bank", first, {nowire = true, size = 12})
          local from = #col.units + 1
          E.emit(col, "bank", rest, {nowire = true, size = 12})
          for i = from, #col.units do col.units[i].here, col.units[i].unmanned = true, true end   -- (`unmanned`: nobody has to stay for them)
          return true
        end
      end
    end
  end end end
end
-- Protect even the far corners of the largest footprint. Rods go up before the ghosts they protect.
function F.covers(p, e, w, h)
  return (abs(e.x - p.x) + w / 2)^2 + (abs(e.y - p.y) + h / 2)^2 <= 15^2
end
local function protect(col, first)
  local rods = col.rods or {}
  local old = #rods
  local function add(e)
    local w, h = E.size(e.n, e.d)
    for _, p in ipairs(rods) do if F.covers(p, e, w, h) then return true end end
    local p = E.spot(col, e.x, e.y, ROD, 12)
    if not p or not F.covers(p, e, w, h) then return false end
    E.claim(col, {p}); rods[#rods + 1] = p
    return wire(col, p)
  end
  if not add(col.units[col.pad_unit].ents[1]) then return false end
  for i = first or 1, #col.units do for _, e in ipairs(col.units[i].ents) do if not add(e) then return false end end end
  local after = {}
  for i = old + 1, #rods do
    local p = rods[i]
    local u = E.add(col, {kind = "rod", ents = {p}})
    after[#after + 1] = u.id
    local id = table.remove(col.queue)
    table.insert(col.queue, first and #after or 1 + i, id)
  end
  for _, u in ipairs(col.units) do if (not first or u.id >= first) and u.kind ~= "pad" and u.kind ~= "rod" then
    u.deps = u.deps or {}
    for _, id in ipairs(after) do u.deps[id] = true end
  end end
  col.rods = rods
  return true
end
-- A long, narrow scrap seam can feed a drill standing beside it. Rank short double rows by
-- *distinct* reserves in their overlapping mining areas, then try the belt before committing.
-- `reach`: how far from the goal it looks. Beyond the usual distance every other tile will do, and roboports follow the strip.
-- `crumbs`: what is left between the old strips, down to a drill or two. (One island has 444,000 pieces within reach. Three hundred thousand were dug by three million ticks, the colony stopped for good, and
-- the last study before Aquilo never got the tenth of its packs that was missing.)
local function mine(col, gx, gy, gd, target, refill, tag, belt_name, reach, crumbs)
  local bname = belt_name or BELT
  local step = (reach or 45) > 45 and 2 or 1
  reach = reach or 45
  -- A starting mine has to pay for a colony. Once the base is there, a smaller leftover seam can feed it.
  local seam, per_drill, fewest = refill and 10000 or 80000, refill and 1000 or 3000, refill and 2 or 5
  if crumbs then seam, per_drill, fewest = 2500, 500, 1 end
  local candidates = {}
  for rot = 0, 3 do
    local G = frame(nil, 0, 0, rot)
    for x = gx - reach, gx + reach, step do for y = gy - reach, gy + reach, step do
      G.ox, G.oy = x, y
      if T.ore("scrap", x - 5, y - 5, 11, 11) > 0 then
        for length = 2, ceil(target / 2) do
          local a, b, w, h = G:rect(-3, 0, 7, 4 * length - 1)
          if not T.clear(a, b, w, h) or not E.rect_free(col, a, b, w, h) then break end
          local amount = T.amount("scrap", a - 1, b - 1, w + 2, h + 2)
          if amount >= seam then
            local count, reserve, keep = 0, 0, {}
            for m = 0, length - 1 do for _, side in ipairs{-3, 1} do
              local units = T.amount("scrap", G:rect(side - 1, 4 * m - 1, 5, 5))
              if units >= per_drill then
                count = count + 1
                keep[count] = {side, 4 * m}
                reserve = reserve + min(20000, units)
              end
            end end
            if count >= fewest then
              local ex, ey = G:tile(0, 4 * length - 1)
              local score = abs(ex - gx) + abs(ey - gy) + length - min(amount, 180000) / 3000 - reserve / 5000
              candidates[#candidates + 1] = {score = score, G = frame(nil, x, y, rot), keep = keep, length = length, x = ex, y = ey, index = #candidates + 1}
            end
          end
        end
      end
    end end
  end
  table.sort(candidates, function(a, b) if a.score ~= b.score then return a.score < b.score end return a.index < b.index end)
  for i = 1, min(6, #candidates) do
    local c = candidates[i]
    local G, row = c.G, {}
    for _, d in ipairs(c.keep) do row[#row + 1] = G:ent("electric-mining-drill", d[1], d[2], d[1] < 0 and EAST or W, 3, 3) end
    for m = 0, c.length - 2 do row[#row + 1] = G:ent("medium-electric-pole", 1, 4 * m + 3) end
    for y = 0, 4 * c.length - 2 do row[#row + 1] = G:ent(bname, 0, y, S) end
    col.journal = {}
    E.claim(col, row)
    local belt = R.belt(col, c.x, c.y, heading(G:dir(S)), gx, gy, gd)
    if belt then
      if bname == "fast-transport-belt" then
        for _, e in ipairs(belt) do
          if e.n == BELT then e.n = "fast-transport-belt"
          elseif e.n == "underground-belt" then e.n = "fast-underground-belt" end
        end
      end
      col.journal = nil
      E.emit(col, "scrap-belt", belt, {nowire = true, tag = tag})
      E.emit(col, "scrap-mine", row, {tag = tag})
      return #c.keep
    end
    E.rollback(col, 0)
    col.journal = nil
  end
end

-- A separate half belt of scrap (7.5/s, at most one item per roll) has its own four
-- overflow loops. The main ice plant supplies both solution plants through the pipe tree.
local function auxiliary(col, gx, gy, groups, fluids, n)
  local sinks = n + 1
  local _, _, _, width = F.line(frame(nil, 0, 0), n, sinks, false, col.sinks)
  -- Find a clear rectangle, then release its empty tiles for pipes and poles.
  col.journal = {}
  local G = D.find_block(col, width, 13, 0, -6, gx, gy, 42, function(B)
    local x, y = B:tile(-1, -6)
    local a, b = B:tile(2 * n + 2, -4)
    local q = fluids.solution[1]
    return abs(x - gx) + abs(y - gy) + abs(a - q[1]) + abs(b - q[2])
  end)
  E.rollback(col, 0)
  col.journal = nil
  if not G then return false, "auxiliary site" end
  local all, parts, ports = F.line(G, n, sinks, false, col.sinks)
  E.claim(col, all)
  hold(col, ports)
  local x, y = G:tile(-1, -6)
  local drills = mine(col, x, y, heading(G:dir(EAST)), n * 2, false, "aux")
  if not drills then return false, "auxiliary mine" end
  for kind, list in pairs(parts) do for _, e in ipairs(list) do table.insert(groups[kind], e) end end
  for fluid, list in pairs(ports) do table.insert(fluids[fluid], list[1]) end
  col.main_strip = {drills = col.drills, sinks = col.sinks}
  col.aux = {drills = drills, feeds = n}
  col.sinks = col.sinks + sinks
  return true
end

local function draw(col, site, n, sinks, scale, tail, belt_name)
  local G, s = site.G, E.surface()
  local red = belt_name == "fast-transport-belt"
  local all, groups, fluids, width = F.line(G, n, sinks, Exports.on(col.cfg), nil, tail, belt_name)
  local cx, cy = G:at(width / 2, 0)
  col.hub, col.vault, col.sinks, col.tail, col.red_belt = {x = cx, y = cy}, site.vault, sinks + tail - 1, tail, red or nil
  -- Ancient attractors aren't simple rocks and protect the initial drop before the first craft.
  local ancient = s.find_entities_filtered{name = "fulgoran-ruin-attractor", position = col.hub, radius = 110}

  E.claim(col, all)
  hold(col, fluids)
  local gx, gy = G:tile(-1, -6)
  col.occ[key(gx, gy)] = "gate"
  local clear = {}
  for _, e in ipairs(ancient) do
    local x, y = floor(e.position.x) - 2, floor(e.position.y) - 2
    if E.rect_free(col, x, y, 5, 5) then E.claim_rect(col, x, y, 5, 5)
    else clear[e.unit_number] = e end
  end
  local base = C.base(col, floor(cx), floor(cy), 45, function(B)
    local x, y = B:at(4, 5)
    for _, e in ipairs(ancient) do if not clear[e.unit_number] and (x - e.position.x)^2 + (y - e.position.y)^2 < 16^2 then return 0 end end
    return 500
  end)
  if not base then return false, "pad" end
  -- The landing pad and first port must fit before any construction robot can clear a ruin.
  for _, e in pairs(clear) do
    local x, y = base:at(0, 0)
    if e.position.x > x - 2 and e.position.x < x + C.BASE_W + 2 and e.position.y > y - 2 and e.position.y < y + C.BASE_H + 2 then return false, "blocked camp" end
  end
  local pad = col.units[col.pad_unit].ents[1]
  local shield
  for _, e in ipairs(ancient) do if not clear[e.unit_number] and dist(e.position, pad) < 16^2 then shield = true end end
  -- (The wide line may do without: a strike takes a fifteenth of the pad, and the first two rods are made as soon as it stands. On one map of three it found no other place, and the narrow one
  -- gives half as many packs for the rest of the game.)
  if not shield and not (red and col.cfg.fulgora_open_pad) then return false, "unprotected pad" end
  col.clear = clear

  C.robots(col, 30, 15)
  col.occ[key(gx, gy)] = nil
  col.drills = mine(col, gx, gy, heading(G:dir(EAST)), n * 2, false, nil, belt_name)
  if not col.drills then return false, "no local strip" end
  if red and col.drills < 10 then return false, "few red drills" end
  if scale then
    local ok, why = auxiliary(col, gx, gy, groups, fluids, floor(n / 2))
    if not ok then return false, why end
    -- Both mines must leave every fluid port free.
    for _, ports in pairs(fluids) do for _, p in ipairs(ports) do
      if col.occ[key(p[1], p[2])] ~= "mouth" then return false, "blocked port" end
    end end
  end
  local ok, why = plumb(col, fluids)
  if not ok then return false, why end
  local Y = D.find_block(col, 7, 4, 0, 0, col.base.x, col.base.y, 32, function(q)
    local x, y = q:at(3, 2); return abs(x - col.base.x) + abs(y - col.base.y)
  end)
  if not Y then return false, "workshop" end
  local shop = {Y:ent("assembling-machine-2", 2, 0, N, 3, 3, {process = EMP, role = EMP}),
    Y:ent("requester-chest", 0, 1, nil, 1, 1, {role = "kit"}), Y:ent(ARM, 1, 1, W), Y:ent(ARM, 5, 1, W), Y:ent(BOX, 6, 1)}
  E.add(col, {kind = "shop", ents = shop, extra = {["refined-concrete"] = 50 * (1 + ceil((#groups.plants - 1) / 1.5)) + 50}})
  col.breeder = true
  for _, kind in ipairs{"belt", "arms", "stores", "works", "scrap", "recover", "drain"} do E.emit(col, kind, groups[kind], {nowire = true}) end
  col.plants = #groups.plants
  local ready = {}
  for _, e in ipairs(groups.plants) do
    if e.process == "electrolyte" then e.recipe = e.process end
    local unit = E.add(col, {kind = "plant", ents = {e}})
    ready[unit.id] = true
    if e.process == "electrolyte" then E.add(col, {kind = "joints", ents = col.joints, deps = {[unit.id] = true}}) end
  end
  E.add(col, {kind = "release", ents = groups.release, deps = ready})
  -- All rocket ingredients are local. A separate requester feeds the silo, leaving the landing pad for imports.
  local silo = {base:ent("rocket-silo", 9, 1, N, 9, 9, {recipe = "rocket-part", role = "silo"}),
    base:ent(ARM, 18, 7, EAST), base:ent("requester-chest", 19, 7, nil, 1, 1, {ask = {[PU] = 50, [LDS] = 50, ["rocket-fuel"] = 50}})}
  E.add(col, {kind = "silo", ents = silo, deps = ready, frame = "p0"})
  col.process = {}
  for _, u in ipairs(col.units) do for _, e in ipairs(u.ents) do
    if e.process then col.process[#col.process + 1] = e end
    if e.n:find("%-chest$") and e.n ~= "steel-chest" then E.cover(col, e.x, e.y, 23) end
    if (e.process or e.n == ARM or e.n == "recycler") and not wire(col, e) then return false, "power" end
  end end
  -- Allow 18 MW for a 10-recycler red line, 14 MW for auxiliary scale, or 12 MW for a speed-modded 6-recycler line.
  local bank_mw = red and 18 or scale and 14 or 12
  if not bank(col, ceil(bank_mw * 110 / 5)) then return false, "bank" end
  -- A rod cannot wait on robots to clear its own site.
  for _, e in pairs(clear) do E.claim_rect(col, floor(e.position.x) - 2, floor(e.position.y) - 2, 5, 5) end
  if not protect(col) or col.fail then return false, "grid" end
  return true
end

-- Keep the only feasible layout. When both fit, the longer line must preserve the available mining capacity.
function F.choose_line(short, long)
  if not short or not long then return short or long end
  if long.drills < max(F.WHOLE, short.drills) or (short.aux and not long.aux) then return short end
  return long
end

function F.design(col)
  local vaults = E.surface().find_entities_filtered{name = VAULT, area = {{-T.R, -T.R}, {T.R, T.R}}}
  if #vaults == 0 then return false, "no vault" end
  -- Try a 10-recycler red-belt line (25 scrap/s on the north lane, leaving the south lane dedicated to recover) first when logistics-2 is unlocked and enabled; fall back cleanly to 6-recycler yellow.
  local force = E.force and E.force()
  local can_red = col.cfg.fulgora_red ~= false and force and force.recipes and not K.locked("fast-transport-belt")
  if can_red then
    local n10 = ceil(25 * prototypes.recipe["scrap-recycling"].energy / prototypes.entity.recycler.get_crafting_speed())
    for _, tail10 in ipairs{F.LONG, 5} do
      local sinks10 = 3
      local _, _, _, width10 = F.line(frame(nil, 0, 0), n10, sinks10, false, nil, tail10, "fast-transport-belt")
      local opts10 = sites(width10, vaults)
      for try = 1, min(#opts10, 16) do
        local candidate = {}
        for k, v in pairs(col) do candidate[k] = type(v) == "table" and k ~= "cfg" and {} or v end
        local ok, why = draw(candidate, opts10[try], n10, sinks10, false, tail10, "fast-transport-belt")
        E.log{event = "fulgora", try = try, tail = tail10, red = true, why = why, drills = candidate.drills, at = candidate.hub, rods = candidate.rods and #candidate.rods}
        if ok then for k, v in pairs(candidate) do col[k] = v end; return true end
      end
    end
  end
  -- A yellow input belt at 15 scrap/s. A recycler does 0.5 / 0.2 rolls/s.
  local n = ceil(15 * prototypes.recipe["scrap-recycling"].energy / prototypes.entity.recycler.get_crafting_speed())
  local sinks = ceil(n / 2)
  -- A line with the few end sinks that every colony gets, and the longer one where it stands beside a whole mine and no fewer drills. (Wider, it was put on other ground on one map:
  -- eight drills and not ten, and no scrap left within reach two million ticks later. On another, with eight for either, it stood on the ground of a later strip.)
  local function survey(tail)
    local _, _, _, width = F.line(frame(nil, 0, 0), n, sinks, false, nil, tail)
    local options = sites(width, vaults)
    -- A failed expansion is discarded in full. Retry the original survey from its first site.
    local trials = col.cfg.fulgora_scale and min(#options, 12) or 0
    for try = 1, trials + min(#options, 40) do
      local scale = try <= trials
      local i = scale and try or try - trials
      local candidate = {}
      for k, v in pairs(col) do candidate[k] = type(v) == "table" and k ~= "cfg" and {} or v end
      local ok, why = draw(candidate, options[i], n, sinks, scale, tail)
      E.log{event = "fulgora", try = try, tail = tail, scale = scale, why = why, drills = candidate.drills, aux = candidate.aux and candidate.aux.drills, at = candidate.hub, rods = candidate.rods and #candidate.rods}
      if ok then return candidate end
    end
  end
  local best = F.choose_line(survey(F.TAIL), survey(F.LONG))
  if best then for k, v in pairs(best) do col[k] = v end; return true end
  return false, "no protected scrap plateau"
end

-- When fewer than half as many drills still dig as the works were drawn for, feed a second strip into the side of a working scrap belt. (It used to wait for the very last one: on rich-4 two
-- drills went on for four hundred thousand ticks with an eighth of the scrap, while everything behind them stood still.)
-- Re-survey first, since the initial reserve map still includes the exhausted patch.
-- (Not while the works or another strip are being built. Modules and accumulators are no reason to wait: the strips of two games ran dry at 2,380,000 while 110 speed modules were still to come, and
-- the next one was drawn 310,000 and 370,000 ticks later. The colony made a quarter of its packs meanwhile, and they are the last ones that the way to Aquilo waits for.)
function F.settled(col)
  for _, list in ipairs{col.queue, col.active} do for _, id in ipairs(list) do
    local u = col.units[id]
    if u and not u.mods and u.kind ~= "bank" then return false end
  end end
  return true
end
-- Scrap a second that the recyclers at the head of the line take, and what one drill brings.
local function thirst(col, strip) return strip == col.aux and 7.5 or col.red_belt and 25 or 15 end
local function dig_rate(e)
  local f = E.force and E.force()
  return (1 + (e.speed_bonus or 0)) * (1 + (f and f.mining_drill_productivity_bonus or 0))
end
local function refill(col, strip)
  if not strip.drills or strip.no_strip or not F.settled(col) or game.tick < (strip.scrap_check or 0) then return end
  strip.scrap_check = game.tick + 3600
  local seen, live, flow = 0, 0, 0
  local tag = strip == col.aux and "aux" or nil
  for _, u in ipairs(col.units) do if u.kind == "scrap-mine" and u.tag == tag then
    for _, e in ipairs(u.ents) do if e.n == "electric-mining-drill" and e.e and e.e.valid then
      seen = seen + 1
      if e.e.status ~= defines.entity_status.no_minable_resources then live = live + 1; flow = flow + dig_rate(e.e) end
    end end
  end end
  -- (or as soon as they no longer fill the wide line: half of ten drills bring half of what it takes)
  if seen == 0 or live > strip.drills / 2 and (not col.red_belt or flow >= thirst(col, strip)) then return end
  T.survey(E.surface())
  local first = #col.units + 1
  -- Head-on into the dry row first: a side load fills one lane, 7.5 of the belt's 15 a second.
  local bname = col.red_belt and "fast-transport-belt" or BELT
  -- (when there is nothing left near by, once more and further out, from a few tiles only: a look that far takes a while. One wide colony had dug up all there was within forty-five tiles after two
  -- thousand packs of the three it takes to find Aquilo, and never made another)
  for _, pass in ipairs{{45}, {F.FAR}, {45, true}, {F.FAR, true}} do local reach, tries = pass[1], 0
  for _, way in ipairs{{"scrap-mine", {0}}, {"scrap-belt", {4, 12}}} do
  for _, u in ipairs(col.units) do if u.kind == way[1] and u.tag == tag then
    for _, e in ipairs(u.ents) do if (e.n == BELT or e.n == "fast-transport-belt") and e.e and e.e.valid then
      for _, turn in ipairs(way[2]) do
        local d = heading((e.d + turn) % 16)
        local x, y = floor(e.x) - R.DX[d], floor(e.y) - R.DY[d]
        if not col.occ[key(x,y)] and E.buildable(x,y,1,1) and (reach == 45 or tries < 8) then
          tries = tries + 1
          local count = mine(col, x, y, d, strip.drills, true, tag, bname, reach, pass[2])
          if count then
            local shield = protect(col, first)
            -- (Robots lay it when its belts and drills come from home, and nobody has to stay for that: it was drawn while two thirds of the drills still dug, and the engineer stood beside a finished
            -- rocket for 65,000 and 120,000 ticks until they came, with Gleba waiting for him.)
            if col.cfg.strip_unmanned ~= false then for i = first, #col.units do col.units[i].unmanned = true end end
            -- A side join caps a yellow belt to one lane (7.5/s); upgrade the receiving scrap belt to red (15/s per lane) when unlocked.
            if turn ~= 0 and not K.locked("fast-transport-belt") then
              local fast = {}
              for _, bu in ipairs(col.units) do if bu.kind == "scrap-belt" and bu.tag == tag and bu.done then
                for _, be in ipairs(bu.ents) do if be.n == BELT or be.n == "underground-belt" then fast[#fast + 1] = be end end
              end end
              if #fast > 0 then E.upgrade(col, "up-scrap-belt", fast, {[BELT] = "fast-transport-belt", ["underground-belt"] = "fast-underground-belt"}) end
            end
            -- (while most still dig one strip in ten minutes will do: each takes belts and drills that come by rocket)
            if live > strip.drills / 2 then strip.scrap_check = game.tick + 36000 end
            E.log{event = "scrap_refill", line = tag, reach = reach, crumbs = pass[2], drills = count, live = live, protected = shield, at = {x,y}, units = #col.units - first + 1, join = turn == 0 and "head" or "side"}
            return
          end
        end
      end
    end end
  end end
  end end
  -- (what still digs is no last batch: another look when it is gone, or in ten minutes)
  if live > 0 then strip.scrap_check = game.tick + 36000; return end
  strip.no_strip = true
  E.log{event = "scrap_refill", line = tag, why = "no local strip"}
end

-- Productivity modules where they give most for the current they draw: the plant that makes the solution, the one that casts it into plates and the one that makes the packs. A pack takes 103
-- scrap instead of 128. (With them in all six machines the colony used twice as much, and stood dark for a fifth of the time between the storms.) Asked for once there is a rocket in the
-- making, so that neither the first cargo nor the engineer waits for them, and put in by robots.
-- Productivity modules on the entire holmium-to-pack chain once the accumulator bank stands: stretches holmium ore & batteries across every EM plant.
F.YIELD = {["holmium-solution"] = true, [PLATE] = true, [PACK] = true}
F.YIELD_MATURE = {["holmium-solution"] = true, [PLATE] = true, [PACK] = true, superconductor = true, supercapacitor = true, electrolyte = true}
-- Every pack takes an accumulator, and one machine makes them all: a hundred in a hundred thousand ticks on every map, with half as much scrap again too, while
-- what comes after it stood full for more than half of the time. It gets speed modules.
F.HASTE = {accumulator = true}
-- Five productivity modules halve the speed of a plant. On one belt of scrap that did not matter; on the wide one three of them worked whenever there was power, and a third of the holmium went back
-- into the recyclers. With one speed module in each of those (two in the plant for the solution, which has three slots) nothing waits for them, for three packs in a hundred.
F.BRISK = {["holmium-solution"] = {1, 2}, electrolyte = {4, 1}, supercapacitor = {4, 1}, [PACK] = {4, 1}}   -- for yield, for speed
function F.brisk(col) return col.red_belt and col.cfg and col.cfg.fulgora_brisk ~= false and not K.locked("speed-module-2") end
-- After forty minutes home can help. Keep filling the bank locally until it actually stands.
local function banked(col)
  local open = false
  for _, u in ipairs(col.units or {}) do if u.kind == "bank" and not u.done then
    open = true
    if u.here and col.landed and game.tick - col.landed > 144000 then u.here = nil end
  end end
  local arm = col.role and col.role.bank_export
  if arm and arm.valid then arm.set_filter(1, open and "accumulator" or nil) end
  return not open
end
local function modules(col, bank_ready)
  if not (col.silo and col.silo.valid and col.silo.rocket_parts > 0) then return end
  local packs = col.role and col.role[PACK]
  local mature = packs and packs.valid and (packs.products_finished or 0) >= 20 and bank_ready
  for mark, q in pairs{yield = {mature and F.YIELD_MATURE or F.YIELD, "productivity-module", "productivity-module-2"}, haste = {F.HASTE, "speed-module", "speed-module-2"}} do
    local tier = mature and not K.locked(q[3]) and 2 or not K.locked(q[2]) and 1 or 0
    local want = tier > 0 and q[tier + 1] or nil
    local have = col[mark] == true and 1 or (col[mark] or 0)
    if want and have < tier then
      local list, whole = {}, true   -- (all of them stand)
      for _, e in ipairs(col.process) do if q[1][e.process] then
        whole = whole and e.e and e.e.valid
        list[#list + 1] = e
      end end
      if whole and #list > 0 then
        col[mark] = tier
        if tier == 2 and mark == "yield" and F.brisk(col) then
          local mixed = {}
          for _, e in ipairs(list) do if F.BRISK[e.process] then mixed[#mixed + 1] = e end end
          E.modules(col, mark, list, want, nil, function(e) local q = F.BRISK[e.process]; return q and q[1] or 1e9 end)
          E.modules(col, "brisk", mixed, "speed-module-2", nil, function(e) return F.BRISK[e.process][2] end)
        else E.modules(col, mark, list, want) end
      end
    end
  end
  -- Once the full accumulator bank stands, speed-module scrap drills, drain recyclers and recover recyclers
  -- so even 10-11 drill islands saturate the belt and drains never back up.
  if mature and (not col.cfg or col.cfg.fulgora_drill_speed ~= false) and col.units then
    -- (the simple ones first: home had 340 of them when it had made 15 of the better, and a hundred and ten of those came 450,000 ticks after the bank stood)
    -- (and those only out of a full chest at home: a hundred and seventy-seven of them are 4,400 red circuits and 900 chips. Home had no red one to spare for one and a half million ticks, its own chip
    -- machines waited for sixteen simple modules all that time, and every rocket waits for chips)
    local rich = storage and storage.F and storage.F.stock_seen and (storage.F.stock_seen["processing-unit"] or 0) >= 1000 or col.cfg and col.cfg.fulgora_rich == true
    local stier = rich and packs.products_finished >= F.PROVEN and not K.locked("speed-module-2") and 2 or not K.locked("speed-module") and 1 or 0
    if stier > 0 then
      local swant = stier == 2 and "speed-module-2" or "speed-module"
      local dry = defines and defines.entity_status and defines.entity_status.no_minable_resources
      local slist = {}
      for _, u in ipairs(col.units) do
        if u.done and (u.kind == "scrap-mine" or u.kind == "drain" or u.kind == "recover") then
          for _, e in ipairs(u.ents) do
            if (e.n == "electric-mining-drill" or e.n == "recycler") and e.e and e.e.valid and (e.mod_tier or 0) < stier then
              if e.n ~= "electric-mining-drill" or not dry or e.e.status ~= dry then
                e.mod_tier = stier
                slist[#slist + 1] = e
              end
            end
          end
        end
      end
      if #slist > 0 then E.modules(col, "scrap-speed", slist, swant) end
    end
  end
end

-- Leave the direct conductor handoff intact and keep feeding plates above the export floor.
-- Earn one of each per six science crafts. A slow machine keeps its unfilled allowance.
-- Drop the limit as robots collect the reserved stock. Until the hauler confirms receipt,
-- a failed pickup can earn replacements at the same gradual rate.
local function exports(col)
  local r = col.role
  if col.breeder and not col.bred then return end   -- the arm still carries plants
  if not (r.plate_feed and r.plate_feed.valid and r.plate_store and r.plate_store.valid
      and r.conductor_export and r.conductor_export.valid and r.conductor_store and r.conductor_store.valid) then return end
  local packs = r[PACK]
  local done_packs = packs and packs.valid and packs.products_finished or 0
  -- (The plates and conductors for the armory on Aquilo wait until the packs that lead there are made: three thousand of them, on one belt of scrap. Plates for it took a third of the holmium
  -- while the labs stood still for want of nothing else.)
  local armory = col.cfg and (col.cfg.edge or col.cfg.aquilo_armory) and (not col.cfg.armory_after or E.force().get_item_production_statistics(E.surface()).get_input_count(PACK) >= col.cfg.armory_after)
  local rate = armory and done_packs >= 200 and 2 or 6
  local step = Exports.on(col.cfg) and floor(done_packs / rate) or 0
  local earned = max(0, step - (col.export_step or 0))
  col.export_step = step
  col.export_stock = col.export_stock or {}
  local function limit(arm, box, item, sign, cap)
    local q = col.export_stock[item] or {held = 0}
    col.export_stock[item] = q
    local stock = box.get_item_count(item)
    local collected = max(0, q.held - stock)
    local remaining = max(0, cap - (col.exported and col.exported[item] or 0))
    -- Never set a release-gate floor (`>`) near or above plate_store's capacity (bar 4 = 400, bar 8 = 800), or the chest fills and permanently blocks all downstream EM science.
    local max_hold = sign == ">" and min(cap, 250) or cap
    local target = min(remaining, step, (q.target or 0) - collected + earned, max_hold)
    q.held = min(stock, target, q.target or 0)
    local red = defines.wire_connector_id.circuit_red
    local a, b = arm.get_wire_connector(red, true), box.get_wire_connector(red, true)
    if not a.is_connected_to(b) then a.connect_to(b) end
    local c = arm.get_control_behavior()
    if not c or q.target ~= target then
      c = arm.get_or_create_control_behavior()
      arm.inserter_stack_size_override = 1
      c.circuit_enable_disable = true
      c.circuit_condition = {first_signal = {type = "item", name = item}, comparator = sign, constant = target}
      arm.set_filter(1, item)
      q.target = target
    end
  end
  limit(r.plate_feed, r.plate_store, PLATE, ">", armory and 1200 or 100)
  limit(r.conductor_export, r.conductor_store, "superconductor", "<", armory and 560 or 60)
end

-- The first plant makes the others: half as much again out of every 150 plates.
local function breed(col)
  local r = col.role
  local m, box, arm = r.superconductor, r.breeder_kit, r.conductor_export
  if col.bred or not (m and m.valid and box and box.valid and arm and arm.valid) then return end
  if not m.get_recipe() then m.set_recipe(EMP) end
  if m.get_recipe().name ~= EMP then col.bred = true; return end
  local bpt = box.get_requester_point()
  if bpt then bpt.trash_not_requested = true end
  arm.set_filter(1, EMP)
  local made = E.force().get_item_production_statistics(E.surface()).get_input_count(EMP) + (m.bonus_progress or 0)
  local busy = m.crafting_progress > 0 and 1 or 0
  local left = max(0, ceil((col.plants - made) / 1.5 - 1e-6) - busy)
  local ask, held = {}, 0
  for _, i in ipairs(prototypes.recipe[EMP].ingredients) do
    local have = m.get_item_count(i.name) + box.get_item_count(i.name)
    held = held + have
    if left * i.amount > have then ask[i.name] = left * i.amount - m.get_item_count(i.name) end
  end
  if left == 0 and busy == 0 and m.get_output_inventory().is_empty() then
    local dump = m.set_recipe("superconductor")
    if dump and box.valid and box.get_inventory and defines and defines.inventory and defines.inventory.chest then
      local inv = box.get_inventory(defines.inventory.chest)
      if inv then for _, stack in ipairs(dump) do inv.insert(stack) end end
    end
    for _, e in ipairs(col.process or {}) do
      if e.process == "superconductor" and m.supports_direction and e.d ~= nil then m.direction = e.d; break end
    end
    arm.set_filter(1, nil); col.bred, ask = true, {}
  end
  E.ask(box, ask)
end

function F.tend(col)
  if col.breeder then breed(col) end
  local bank_ready = banked(col)
  refill(col, col.main_strip or col)
  if col.aux then
    -- The auxiliary depends on the main line for water, batteries and circuits.
    col.no_strip = col.main_strip.no_strip
    if not col.no_strip then refill(col, col.aux) end
    -- Shed the additional load in the last third of the bank. Restart above half charge.
    local charge = col.role.aux_charge
    col.aux.running = not col.no_strip and charge and charge.valid and charge.energy > (col.aux.running and 5e6 / 3 or 2.5e6)
    for i = 0, col.aux.feeds - 1 do
      local arm = col.role["aux_feed"..i]
      if arm and arm.valid then arm.set_filter(1, col.aux.running and "scrap" or nil) end
    end
  end
  modules(col, bank_ready)
  exports(col)
  if col.clear and col.units[col.root].done then
    for _, e in pairs(col.clear) do if e.valid then e.order_deconstruction(E.force()) end end
    col.clear = nil
  end
  local h, vault = col.hand, col.vault
  if not E.force().technologies.recycling.researched and h and not h.away and not h.dig and vault.valid and col.pad and col.pad.valid then
    h.dig = {x = vault.position.x, y = vault.position.y, n = VAULT, t = game.tick, from = {h.c.position.x, h.c.position.y}}
    h.dig_e = vault
  end
  for _, e in ipairs(col.process) do
    local x = e.e
    if x and x.valid and E.force().recipes[e.process].enabled then
      if not x.get_recipe() and not (col.breeder and not col.bred and e.process == "superconductor") then
        x.set_recipe(e.process)
      end
      local cur = x.get_recipe()
      if x.supports_direction and cur and cur.name == e.process and e.d ~= nil and x.direction ~= e.d then
        x.direction = e.d
      end
    end
  end
  -- Stop reserving plates when the last plant is paid for. Surplus stays on the science belt.
  local shop, kit = col.role[EMP], col.role.kit
  if shop and shop.valid and kit and kit.valid and shop.get_recipe() then
    local busy = shop.crafting_progress > 0 and 1 or 0
    local packs = col.role[PACK]
    local extra_emp = col.cfg and (col.cfg.edge or col.cfg.aquilo_armory) and (not col.breeder or col.bred)
      and packs and packs.valid and (packs.products_finished or 0) >= 20 and not (col.exported and (col.exported[EMP] or 0) >= 1) and 1 or 0
    local left = (col.breeder and 1 or col.plants) + extra_emp - shop.products_finished - busy
    -- Rods can only be made on Fulgora, and new drills wait for them. Once the engineer has left, the workshop that made the plants makes them. (Two colonies stood still for one and a half
    -- and two million ticks over a single rod, with all that goes into it in the chests.)
    local rods = 0
    if h and h.away then for _, q in ipairs(col.by_hand or {}) do if q.item == ROD then rods = rods + q.n end end end
    local make = shop.get_recipe().name
    if make == EMP and left <= 0 and busy == 0 and rods > 0 and E.force().recipes[ROD].enabled then shop.set_recipe(ROD); make = ROD end
    if make == ROD then left = max(0, rods - busy - shop.get_output_inventory().get_item_count(ROD)) end
    local point = kit.get_requester_point()
    if point then point.trash_not_requested = true end
    local sec = point.sections[1] or point.add_section()
    local list = prototypes.recipe[make].ingredients
    for i = #list + 1, sec.filters_count do sec.clear_slot(i) end
    for i, item in ipairs(list) do
      local need = min(item.amount, left * item.amount - shop.get_item_count(item.name))
      if need > 0 then sec.set_slot(i, {value = {type = "item", name = item.name, quality = "normal"}, min = need})
      elseif sec.filters_count >= i then sec.clear_slot(i) end
    end
  end
  for i = 1, col.sinks do
    local arm, box = col.role["in"..i], col.role["hamper"..i]
    -- The accumulators stand last on the belt. Overflow arms above them (all but the first) leave what those need: they took the batteries and the iron, science waited for
    -- accumulators, and three ore in five went into the recyclers meanwhile. (Set here, not in the drawing, so that a colony that stands already gets it too.)
    if i > (col.tail or 1) and (not col.main_strip or i <= col.main_strip.sinks) and arm and arm.valid and arm.inserter_filter_mode ~= "blacklist" then
      arm.inserter_filter_mode, arm.use_filters = "blacklist", true
      for k, item in ipairs(prototypes.recipe.accumulator.ingredients) do arm.set_filter(k, item.name) end
    end
    if arm and box and arm.valid and box.valid and not arm.get_control_behavior() then
      local red = defines.wire_connector_id.circuit_red
      arm.get_wire_connector(red, true).connect_to(box.get_wire_connector(red, true))
      local c = arm.get_or_create_control_behavior()
      c.circuit_enable_disable = true
      c.circuit_condition = {first_signal = {type = "virtual", name = "signal-everything"}, comparator = "<", constant = 10}
    end
  end
end
C.PLANET.fulgora = F
return F
