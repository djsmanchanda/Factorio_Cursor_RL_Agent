-- Path: forge/belt/workshop.lua | Purpose: The parts of the first robots, made by the handful long before the lines that make them by the hundred.
--
-- The engineer brings engines, circuits and plates and fetches what comes out, until robots do both (`M.tend`). Reserve lubricant for the robots and silo,
-- then crack the surplus to gas for sulfur. The gas tank lets engines run even between deliveries to the battery plant.
local T = require("terrain")
local E = require("engine")
local D = require("design")
local R = require("router")
local Pipes = require("pipenet")
local B = require("blocks")
local K = require("tech")
local M = {}
local floor, ceil, abs, max, min = math.floor, math.ceil, math.abs, math.max, math.min
local N, EA, SO, W = 0, 4, 8, 12
local function k2(x, y) return x * 4096 + y end
M.W, M.H, M.X, M.Y = 30, 19, -8, 1
M.DEEP = 25   -- rows with the corner for rocket fuel

-- `deep`: with a tank of light oil and two machines for rocket fuel in six more rows below.
-- Local tiles. Bottom left the refinery, above it lubricant and the assembler; sulfur, acid and batteries follow to the right.
function M.plan(F, deep, vent)
  local o = {pipes = {}, works = {}, fill = {}, ug = {}}
  local function pipe(n, x, y, d) o.pipes[#o.pipes + 1] = F:ent(n, x, y, d) end
  local function put(n, x, y, d, w, h, extra) local e = F:ent(n, x, y, d, w, h, extra); o.works[#o.works + 1] = e; return e end
  put("oil-refinery", 0, 10, N, 5, 5, {recipe = "advanced-oil-processing"})
  put("chemical-plant", -2, 5, SO, 3, 3, {recipe = "lubricant"})
  put("assembling-machine-2", -1, 1, SO, 3, 3, {recipe = "electric-engine-unit", fixed = true})
  put("chemical-plant", 7, 5, SO, 3, 3, {recipe = "sulfur"})
  put("chemical-plant", 11, 5, SO, 3, 3, {recipe = "sulfuric-acid"})
  put("chemical-plant", 11, 1, SO, 3, 3, {recipe = "battery"})
  local tank = put("storage-tank", -6, 2, N, 3, 3)
  o.gas = put("storage-tank", 5, 10, N, 3, 3)
  put("chemical-plant", -7, 10, SO, 3, 3, {recipe = "heavy-oil-cracking", box = tank, stock = {"lubricant", 4500, type = "fluid", comparator = ">"}})
  -- Light oil is what rocket fuel is made of, a hundred and ten for each: twenty thousand of it are laid by from the first day, and only the rest is cracked.
  local light = deep and put("storage-tank", 5, 18, N, 3, 3) or nil
  put("chemical-plant", 5, 13, SO, 3, 3, {recipe = "light-oil-cracking", box = light, stock = light and {"light-oil", 20000, type = "fluid", comparator = ">"}})   -- gas straight into the tank above
  -- heavy, light, gas, lubricant, acid
  for _, p in ipairs{{0, 9}, {0, 8}, {2, 9}, {4, 9}, {5, 9}, {6, 9}, {7, 9}, {7, 8}, {0, 4}, {13, 4}} do pipe("pipe", p[1], p[2]) end
  for x = -3, -1 do pipe("pipe", x, 4) end
  -- Reserve buried tiles on the same axis as the router, including the spans under empty ground.
  local function tunnel(x, y, x1, y1)
    local d = x == x1 and N or W
    pipe("pipe-to-ground", x, y, d); pipe("pipe-to-ground", x1, y1, (d + 8) % 16)
    local axis = F:dir(d) % 8 == 0 and 1 or 0
    for i = x, x1 do for j = y, y1 do o.ug[#o.ug + 1] = k2(F:tile(i, j)) * 2 + axis end end
  end
  -- Heavy to the west of the cracker. Its light output meets the refinery's on the way south.
  tunnel(-7, 8, -1, 8)
  for y = 8, 13 do pipe("pipe", -8, y) end
  pipe("pipe", -7, 13)
  tunnel(-2, 9, 1, 9)
  for x = -5, -3 do pipe("pipe", x, 9) end
  tunnel(-3, 10, -3, 16)
  pipe("pipe", -3, 17); tunnel(-2, 17, 4, 17); pipe("pipe", 5, 17); pipe("pipe", 5, 16)
  -- Water passes under both light pipes. Crude dives below the water.
  for _, p in ipairs{{9, 8}, {10, 9}, {11, 9}, {12, 9}, {13, 9}, {13, 8}, {1, 15}} do pipe("pipe", p[1], p[2]) end
  for y = 9, 16 do pipe("pipe", 9, y) end
  for x = -1, 3 do pipe("pipe", x, 16) end
  tunnel(-4, 16, -2, 16); tunnel(4, 16, 6, 16)
  for y = 13, 16 do pipe("pipe", -5, y) end
  pipe("pipe", 7, 16); pipe("pipe", 8, 16)
  tunnel(3, 15, 3, 18)
  for _, q in ipairs{{-2, 2, W}, {2, 2, W}, {10, 6, W}, {14, 6, EA}, {14, 2, EA}, {10, 2, EA}} do put("inserter", q[1], q[2], q[3], 1, 1, {fixed = true}) end
  for _, p in ipairs{{1, 4}, {5, 8}, {-2, 12}, {8, 13}, {10, 4}, {14, 3}} do put("medium-electric-pole", p[1], p[2]) end
  -- Gas that nobody takes any more stops the refinery, and with it the light oil for the first rockets and the lubricant for their engines: with sulfur, batteries and plastic lying full not one can
  -- of fuel was made for two hundred thousand ticks before the freighter left. From the free side of the tank it goes under the water to a plant that makes solid fuel of it, two chests full.
  if vent then
    tunnel(8, 12, 15, 12)
    put("chemical-plant", 16, 10, W, 3, 3, {recipe = "solid-fuel-from-petroleum-gas"})
    for _, y in ipairs{10, 11} do put("inserter", 19, y, W, 1, 1, {fixed = true}); put("passive-provider-chest", 20, y, nil, 1, 1) end
    put("medium-electric-pole", 19, 12)
  end
  local function chest(x, y, items)
    local e = put("requester-chest", x, y, nil, 1, 1, {role = "hamper"})
    for n, q in pairs(items) do o.fill[#o.fill + 1] = {ent = e, x = e.x, y = e.y, item = n, keep = q} end
    return e
  end
  -- (half an hour's work in each chest: with thirty engines the assembler stood still whenever the engineer was away)
  chest(-3, 2, {["engine-unit"] = 100, ["electronic-circuit"] = 200}); local acid = chest(15, 6, {["iron-plate"] = 40}); chest(15, 2, {["iron-plate"] = 100, ["copper-plate"] = 100})
  put("passive-provider-chest", 3, 2, nil, 1, 1); put("passive-provider-chest", 9, 2, nil, 1, 1)
  -- What the workshop makes later, each piece as soon as the labs know it.
  o.later = {}
  local function more(item, rate, cap, draw)
    local pipes, works, fill = o.pipes, o.works, o.fill
    o.works, o.fill = {}, {}; o.pipes = o.works
    draw()
    o.later[#o.later + 1] = {item = item, rate = rate, cap = cap, works = o.works, fill = o.fill}
    o.pipes, o.works, o.fill = pipes, works, fill
  end
  -- Concrete for the first silo and its landing pad: twelve hundred slabs are six hundred bricks and a hundred and twenty pieces of ore. (The line that makes it by the
  -- thousand has a quarry, a smelter and a mine of its own. In one forest it took three hundred thousand ticks, with everything else for the silo lying ready.)
  more("concrete", 0.75, 1250, function()
  put("assembling-machine-2", 10, 10, N, 3, 3, {recipe = "concrete", fixed = true})
  put("inserter", 13, 11, EA, 1, 1, {fixed = true}); put("inserter", 11, 13, N, 1, 1, {fixed = true}); put("medium-electric-pole", 13, 13)
  chest(14, 11, {["stone-brick"] = 300, ["iron-ore"] = 60}); put("passive-provider-chest", 11, 14, nil, 1, 1)
  end)
  -- Two hundred blue chips for the silo, ten for the pad and the rest for the first rockets: the acid is here. (The row that makes them for the rockets is one of the last things of the second factory
  -- to run: two silos of five stood without theirs for two hundred thousand ticks, concrete and steel in plenty beside them.)
  more("processing-unit", 0.15, 460, function()
    for x = 14, 18 do pipe("pipe", x, 4) end
    put("assembling-machine-2", 17, 1, SO, 3, 3, {recipe = "processing-unit", fixed = true}); put("assembling-machine-2", 17, 5, N, 3, 3, {recipe = "processing-unit", fixed = true})
    put("medium-electric-pole", 20, 4)
    -- (twenty-two pieces for every chip: a plain inserter moves half of that. Both machines stood still every other minute beside full chests, and two hundred chips took a hundred and sixty thousand ticks)
    for _, y in ipairs{3, 7} do put("fast-inserter", 20, y, EA, 1, 1, {fixed = true}); chest(21, y, {["electronic-circuit"] = 800, ["advanced-circuit"] = 80}) end
    -- (their acid takes iron too. With engines and batteries enough nobody brought any, and sixteen hundred green circuits lay here for three hundred thousand ticks without a drop)
    o.fill[#o.fill + 1] = {ent = acid, x = acid.x, y = acid.y, item = "iron-plate", keep = 40}
    for _, y in ipairs{1, 5} do put("inserter", 20, y, W, 1, 1, {fixed = true}); put("passive-provider-chest", 21, y, nil, 1, 1) end
  end)
  -- Fuel for the first rockets, solid fuel straight from hand to hand. (The rows for it run fifteen to two hundred thousand ticks after the silo stands. The chests are
  -- barred at a hundred and sixty each, or all light oil would end up in them.)
  if deep then more("rocket-fuel", 0.08, 900, function()
    for x = 8, 17 do pipe("pipe", x, 20) end
    put("chemical-plant", 8, 21, N, 3, 3, {recipe = "solid-fuel-from-light-oil"}); put("inserter", 11, 22, W, 1, 1, {fixed = true})
    put("assembling-machine-2", 12, 21, N, 3, 3, {recipe = "rocket-fuel", fixed = true})
    put("inserter", 15, 22, W, 1, 1, {fixed = true}); put("passive-provider-chest", 16, 22, nil, 1, 1, {bar = 25})
    put("chemical-plant", 12, 17, SO, 3, 3, {recipe = "solid-fuel-from-light-oil"}); put("inserter", 15, 18, W, 1, 1, {fixed = true})
    put("assembling-machine-2", 16, 17, SO, 3, 3, {recipe = "rocket-fuel", fixed = true})
    put("inserter", 19, 18, W, 1, 1, {fixed = true}); put("passive-provider-chest", 20, 18, nil, 1, 1, {bar = 25})
    for _, q in ipairs{{4, 18}, {11, 21}, {15, 21}, {19, 20}} do put("medium-electric-pole", q[1], q[2]) end
  end) end
  o.crude, o.water = {3, 19}, {10, 16}
  if deep then tunnel(10, 17, 10, 24); pipe("pipe", 10, 16); o.water = {10, 25} end
  return o
end

-- Only export surplus. Backflow from basic refining could fill the gas tank before the first drop of lubricant.
-- Try a branch after both essential routes stand on the grid. Give back even the underground spans on failure.
local function gas_branch(st, F, o, oil, row, exit)
  local neck, gx, gy = B.gas_inlet(oil.F, oil.row.nr, row)
  local sx, sy = F:tile(6, exit)
  local pump = F:ent("pump", 6, 7, N, 1, 2, {box = o.gas, stock = {"petroleum-gas", 3000, type = "fluid", comparator = ">"}})
  local head = {pump, F:ent("pipe-to-ground", 6, 6, SO), F:ent("pipe-to-ground", 6, exit + 1, N)}
  if not E.free(st, head) or not D.alone(st, gx, gy, {}) or not D.alone(st, sx, sy, {}) then return end
  local mark = #st.journal
  local axis = F:dir(N) % 8 == 0 and 1 or 0
  for y = exit + 1, 6 do
    local key = k2(F:tile(6, y)) * 2 + axis
    if st.ug[key] then E.rollback(st, mark); return end
    E.set(st, "ug", key, true)
  end
  E.claim(st, head); E.claim(st, neck)
  local link = R.pipe(st, {{sx, sy, floor(F:dir(N) / 4) + 1}}, gx, gy)
  if not link or D.span{link, neck, head, oil.o.pipes} > D.PIPE_SPAN then E.rollback(st, mark); return end
  E.claim(st, link)
  for _, e in ipairs(neck) do link[#link + 1] = e end
  link[#link + 1] = head[2]; link[#link + 1] = head[3]
  return link, pump
end

-- The strip between crude and sulfur water has three possible exits. The other end can turn inside the workshop.
function M.export_gas(st, F, o, oil)
  R.norm_ug(st.ug)
  for _, exit in ipairs{0, 3} do
    for row = 4, 2, -1 do
      local link, pump = gas_branch(st, F, o, oil, row, exit)
      if link then return link, pump end
    end
  end
end

-- Structures for the first rockets: three machines side by side near the mall, plates and plastic in one chest, what they make in the other. (The rows for them open with the
-- last steps of the second factory. On two maps of five the silo stood for a hundred and seventy thousand ticks without a single one, with seven thousand
-- plates of copper in the chests from long before.)
M.FW, M.FH = 9, 5
function M.frames(F)
  local e, fill = {}, {}
  for x = 0, 6, 3 do
    e[#e + 1] = F:ent("assembling-machine-2", x, 2, N, 3, 3, {recipe = "low-density-structure", fixed = true})
    e[#e + 1] = F:ent("fast-inserter", x, 1, N, 1, 1, {fixed = true}); e[#e + 1] = F:ent("inserter", x + 2, 1, SO, 1, 1, {fixed = true})
    local c = F:ent("requester-chest", x, 0, nil, 1, 1, {role = "hamper"})
    e[#e + 1] = c; e[#e + 1] = F:ent("passive-provider-chest", x + 2, 0, nil, 1, 1)
    for _, q in ipairs{{"copper-plate", 1000}, {"steel-plate", 100}, {"plastic-bar", 250}} do fill[#fill + 1] = {ent = c, x = c.x, y = c.y, item = q[1], keep = q[2]} end
  end
  e[#e + 1] = F:ent("medium-electric-pole", 1, 1); e[#e + 1] = F:ent("medium-electric-pole", 7, 1)
  return e, fill
end
-- Tiles for the first platforms: a machine for cable between two for tiles, copper and steel in chests. (Twenty cables go into every tile, and one machine beside the loop of the mall
-- makes them for everybody: four fifths of the time the one machine for tiles stood still for want of cable, with three thousand plates of copper in the chests. The
-- first pack was ready up to a hundred thousand ticks after its silo.)
M.TW, M.TH = 11, 5
function M.tiles(F)
  local e, fill = {}, {}
  local function put(n, x, y, d, w, h, extra) local q = F:ent(n, x, y, d, w, h, extra); e[#e + 1] = q; return q end
  local function chest(x, item, keep)
    local c = put("requester-chest", x, 0, nil, 1, 1, {role = "hamper"})
    fill[#fill + 1] = {ent = c, x = c.x, y = c.y, item = item, keep = keep}
    put("fast-inserter", x, 1, N, 1, 1, {fixed = true})
  end
  for _, x in ipairs{0, 8} do
    put("assembling-machine-2", x, 2, N, 3, 3, {recipe = "space-platform-foundation", fixed = true})
    chest(x, "steel-plate", 400)
    put("inserter", x + 2, 1, SO, 1, 1, {fixed = true}); put("passive-provider-chest", x + 2, 0, nil, 1, 1)
  end
  put("assembling-machine-2", 4, 2, N, 3, 3, {recipe = "copper-cable", fixed = true})
  chest(5, "copper-plate", 800)
  put("fast-inserter", 3, 3, EA, 1, 1, {fixed = true}); put("fast-inserter", 7, 3, W, 1, 1, {fixed = true})
  put("medium-electric-pole", 3, 1); put("medium-electric-pole", 7, 1)
  return e, fill
end
-- One machine, one chest for what it takes and one for what it makes.
M.RW, M.RH = 3, 5
function M.single(recipe, parts)
  return function(F)
    local c = F:ent("requester-chest", 0, 0, nil, 1, 1, {role = "hamper"})
    local fill = {}
    for _, q in ipairs(parts) do fill[#fill + 1] = {ent = c, x = c.x, y = c.y, item = q[1], keep = q[2]} end
    return {F:ent("assembling-machine-2", 0, 2, N, 3, 3, {recipe = recipe, fixed = true}), F:ent("fast-inserter", 0, 1, N, 1, 1, {fixed = true}), F:ent("inserter", 2, 1, SO, 1, 1, {fixed = true}),
      c, F:ent("passive-provider-chest", 2, 0, nil, 1, 1), F:ent("medium-electric-pole", 1, 1)}, fill
  end
end
-- The first closed slot of a tap's chest, from when somebody at a bench wants what is in it by the hundred. (Plastic closed at two hundred bars, forty structures, and stood full for
-- a hundred thousand ticks beside machines that wanted six hundred; green circuits at four hundred, twenty blue chips, while sixteen hundred were asked for.)
-- (And gears from the day the silo is known. The kit for Fulgora takes nine hundred, packed from what lies there: two hundred each time, and fifteen to twenty-seven thousand ticks till the next round. Three
-- games loaded it for two hundred thousand ticks beside a chest that was full with two hundred and a row that stood behind it.)
local WIDE = {{"plastic-bar", 10, "low-density-structure"}, {"electronic-circuit", 7, "processing-unit"}, {"iron-gear-wheel", 13, "rocket-silo"}}
-- What rockets are made of, once every inner planet has sent packs: the ship to Aquilo takes forty launches in a burst and then none for seventy thousand ticks. (With eight launches in the chests the
-- rows for them stood full in between, and the ship waited at home for more than a hundred thousand ticks each time.)
local BANK = {{"processing-unit", 16}, {"low-density-structure", 31}, {"rocket-fuel", 48}}
M.BANK = {}
for _, q in ipairs(BANK) do M.BANK[q[1]] = q[2] end
local function inner(st)
  local n = 0
  for _, t in ipairs(st.trips or {}) do if t.world ~= "aquilo" and t.step ~= "dead" then n = n + 1; if not t.first then return false end end end
  return n > 0
end
local function widen(st)
  local list = {}
  for _, q in ipairs(WIDE) do list[#list + 1] = q end
  if inner(st) then for _, q in ipairs(BANK) do list[#list + 1] = {q[1], q[2], q[1]} end end
  for _, q in ipairs(list) do
    local c = not K.locked(q[3]) and st.tap_chest[q[1]]
    if c and c.valid then
      local inv = c.get_inventory(defines.inventory.chest)
      if #inv >= q[2] and inv.get_bar() < q[2] then inv.set_bar(q[2]) end
    end
  end
end
local function open(st, promote, mark, item, w, h, draw, rate, cap)
  if st[mark] or K.locked(item) then return end
  st[mark] = true
  T.survey(E.surface())
  local mx, my = st.mall[1].x + 9, st.mall[1].y + 9
  local F = D.find_block(st, w, h, 0, 0, mx, my, 150, function(F) local x, y = F:at(4, 2); return abs(x - mx) + abs(y - my) end)
  E.log{event = "shop", item = item, why = not F and "no ground" or nil}
  if not F then return end
  local e, fill = draw(F)
  local n0, ids = #st.units, {}
  E.emit(st, "shop", e)
  st.benches = st.benches or {}
  st.benches[#st.benches + 1] = {give = {[item] = rate}, cap = cap, fill = fill}
  for i = n0 + 1, #st.units do ids[#ids + 1] = i end
  promote(st, ids)
end
-- Red belts: three thousand of them for the lanes of the second bus. (The mall makes a dozen at a time between everything else, five hundred in a hundred thousand ticks, and the last lane was done
-- eight hundred thousand ticks after the first. Circuits rose by half then.)
local function reds(st, promote)
  if not st.reds_on then return end
  open(st, promote, "reds", "fast-transport-belt", M.RW, M.RH, M.single("fast-transport-belt", {{"iron-gear-wheel", 400}, {"transport-belt", 100}}), 0.6, 300)
  open(st, promote, "reds2", "fast-underground-belt", M.RW, M.RH, M.single("fast-underground-belt", {{"iron-gear-wheel", 400}, {"underground-belt", 50}}), 0.1, 40)
end
local function frames(st, promote)
  -- Keep pre-space LDS banking modest (250) so plastic, steel & copper never starve blue science or the first starter pack/white platform;
  -- expand to 2x1500 LDS + 2x tiles once space science is flowing to accelerate the freighter and planet kits.
  -- (`lds_bank`: from the day the silo is known. What the silo's own construction takes, chips and engines, leaves copper and plastic in the chests)
  local banked = st.miles and st.miles.space or st.cfg.lds_bank and not K.locked("rocket-silo")
  open(st, promote, "frames", "low-density-structure", M.FW, M.FH, M.frames, 0.11, 250)
  if banked then
    for _, b in ipairs(st.benches or {}) do if b.give and b.give["low-density-structure"] and (b.cap or 0) < 1500 then b.cap = 1500 end end
    open(st, promote, "frames2", "low-density-structure", M.FW, M.FH, M.frames, 0.11, 1500)
  end
  open(st, promote, "tiles", "space-platform-foundation", M.TW, M.TH, M.tiles, 0.15, 300)
  if st.miles and st.miles.space then open(st, promote, "tiles2", "space-platform-foundation", M.TW, M.TH, M.tiles, 0.15, 300) end
end
-- A chest beside the silo, filled by hand and later by robots with what lies in other chests. (Every tap takes half of what comes by until its own chest is full: rockets took twenty-nine thousand
-- ticks each instead of nine, with three hundred and fifty blue chips and a hundred structures in those chests.) The robots' own two chests stand left and right of it.
function M.hopper(st, silo)
  local c = silo.F:ent("requester-chest", 2, 7, nil, 1, 1, {role = "hamper"})
  E.emit(st, silo.key, {silo.F:ent("fast-inserter", 3, 7, W, 1, 1, {fixed = true}), c}, {nowire = true})
  local fill = {}
  for i, n in ipairs{"low-density-structure", "processing-unit", "rocket-fuel"} do fill[i] = {ent = c, x = c.x, y = c.y, item = n, keep = st.cfg.hopper_keep or 200} end
  st.benches = st.benches or {}
  -- (no `cap`: the mall makes nothing for it)
  st.benches[#st.benches + 1] = {give = {["rocket-part"] = 0}, silo = true, fill = fill}
end

-- A second silo near the first, for loads that lie ready: robots put it up once the engineer has left for the first planet, and feed it from the chests. (While a kit went up seven to fourteen
-- hundred structures, four hundred and fifty blue chips and a thousand cans of fuel lay in them, and every rocket took five to six thousand ticks. Behind the first silo on the same belts
-- it would change the drawing of everything else.)
function M.twin(F)
  local e, fill = {F:ent("rocket-silo", 0, 0, N, 9, 9, {recipe = "rocket-part", silo_extra = true})}, {}
  for i, n in ipairs{"low-density-structure", "processing-unit", "rocket-fuel"} do
    local y = 3 * i - 2
    e[#e + 1] = F:ent("fast-inserter", 9, y, EA, 1, 1, {fixed = true})
    local c = F:ent("requester-chest", 10, y, nil, 1, 1, {role = "hamper"})
    e[#e + 1] = c
    fill[i] = {ent = c, x = c.x, y = c.y, item = n, keep = 100}
  end
  e[#e + 1] = F:ent("medium-electric-pole", 9, 2); e[#e + 1] = F:ent("medium-electric-pole", 9, 5)
  return e, fill
end
function M.pair(st)
  if st.twin or st.cfg.twin_silo == false or not (st.hand and st.hand.away and st.crew_up and st.silo and st.silo.valid) or st.silos and st.silos[2] or K.locked("requester-chest") then return end
  -- (it takes as many electric engines and blue chips as the silo of a colony, and those go first: ordered at once it stood after 365,000 ticks and one kit had waited for the same engines)
  if (st.stock_seen["electric-engine-unit"] or 0) < 300 or (st.stock_seen["processing-unit"] or 0) < 400 then return end
  T.survey(E.surface())
  local mx, my = st.silo.position.x, st.silo.position.y
  local F = D.find_block(st, 11, 9, 0, 0, mx, my, 90, function(F) local x, y = F:at(4, 4); return abs(x - mx) + abs(y - my) end)
  E.log{event = "shop", item = "rocket-silo", why = not F and "no ground" or nil}
  if not F then st.twin = {}; return end
  local e, fill = M.twin(F)
  st.twin = e[1]
  E.cover(st, fill[2].x, fill[2].y, 20)
  E.emit(st, "twin", e)
  st.benches = st.benches or {}
  st.benches[#st.benches + 1] = {give = {["rocket-part"] = 0}, silo = true, fill = fill}
end
-- And a third one for the burst of forty launches that every flight to Aquilo takes, when the chests are full of what rockets are made of. The orders of the ships find it by themselves; nobody loads it by
-- hand, so nothing else has to know of it. (Two of them put up fifteen each in a hundred thousand ticks.)
function M.burst(st)
  -- (With a bus of their own for chips and structures it is silos that rockets wait for: three of them built without a pause for 300,000 ticks beside 550 chips and 330 structures. Up to five then, a while apart.)
  local more = st.third and st.block_t and (st.burst_n or 1) < 3 and game.tick - (st.burst_t or st.block_t) > 36000 and #(st.silos or {}) >= 2 + (st.burst_n or 1)
  if st.third and not more or st.cfg.third_silo == false or not (st.crew_up and st.silo and st.silo.valid and st.twin and st.twin.e and st.twin.e.valid and inner(st)) then return end
  local seen = st.stock_seen
  -- (Not while a landing kit goes up: a silo takes a thousand slabs of concrete, and two of them took all there was from the kit for Aquilo at 2,890,000 ticks.)
  for _, t in ipairs(st.trips or {}) do if t.step == "kit" then return end end
  -- (the chest for steel holds a thousand: twelve hundred were never there, and fifty-seven rockets for the landing on Aquilo went up from three silos)
  if (seen["electric-engine-unit"] or 0) < 300 or (seen["processing-unit"] or 0) < (more and 400 or 800) or (seen["steel-plate"] or 0) < ((seen["processing-unit"] or 0) >= 1000 and 500 or more and 900 or 1200) then return end
  -- (With a thousand chips five hundred plates are enough to begin with: from 2,460,000 to 2,940,000 ticks steel stood between 570 and 950, chips and structures lay there by the thousand, and two silos sent up all that
  -- the ship to Aquilo takes. It was not armed when the planet was found, and its kit took another 184,000 ticks.)
  T.survey(E.surface())
  local mx, my = st.silo.position.x, st.silo.position.y
  local F = D.find_block(st, 11, 9, 0, 0, mx, my, 90, function(F) local x, y = F:at(4, 4); return abs(x - mx) + abs(y - my) end)
  if more then st.burst_n = (st.burst_n or 1) + 1 end
  st.burst_t = game.tick
  E.log{event = "shop", item = "rocket-silo", nth = 2 + (st.burst_n or 1), why = not F and "no ground" or nil}
  st.third = true
  if not F then return end
  local e, fill = M.twin(F)
  E.cover(st, fill[2].x, fill[2].y, 20)
  E.emit(st, "twin", e)
  st.benches[#st.benches + 1] = {give = {["rocket-part"] = 0}, silo = true, fill = fill}
end

-- Once the labs know requester chests robots fill all of these, and take what comes out: plain chests until then, swapped like those of the mall (tiers.lua). (After the engineer
-- had left, a rocket took thirty to eighty thousand ticks instead of five, with a hundred and fifty structures and four hundred blue chips in the chests of the taps.)
function M.robots(x) return x and x.valid and x.name == "requester-chest" and x.logistic_network ~= nil or false end
-- (a world that was begun with plain chests for good)
local function adopt(st)
  st.bench_chests = true
  for _, u in ipairs(st.units) do for _, e in pairs(u.ents) do
    if e.n == "iron-chest" and e.fixed and (e.role == "hamper" or u.kind == "shop") then e.want, e.fixed, u.better = e.role == "hamper" and "requester-chest" or "passive-provider-chest", nil, nil end
  end end
  for _, q in ipairs(st.shop and st.shop.later or {}) do for _, e in ipairs(q.works) do
    if e.n == "iron-chest" and e.fixed then e.want, e.fixed = e.role == "hamper" and "requester-chest" or "passive-provider-chest", nil end
  end end
  local acid
  for _, b in ipairs(st.benches) do if b.give.battery then for _, f in ipairs(b.fill) do if f.item == "iron-plate" and f.keep == 40 then acid = f end end end end
  local function add(fill)
    for _, f in ipairs(fill) do if f.ent == acid.ent then return end end
    fill[#fill + 1] = {ent = acid.ent, x = acid.x, y = acid.y, item = acid.item, keep = acid.keep}
  end
  if acid then
    for _, b in ipairs(st.benches) do if b.give["processing-unit"] then add(b.fill) end end
    for _, q in ipairs(st.shop and st.shop.later or {}) do if q.item == "processing-unit" then add(q.fill) end end
  end
end
-- Which benches work, and what the robots are asked for. A thousand plates are a thousand trips as long as a robot carries one thing: a bench gets what half of the idle ones can bring,
-- and a tenth of a full chest in any case, as long as a quarter of a load stays where it lies. (Blue chips alone took the last green circuit from the mall, for a hundred thousand
-- ticks.) The rocket does not wait.
function M.lends(st)
  local s, out = st.silo, {}
  if not (st.ride_fuel or st.chips_t) then return out end
  if not (s and s.valid and s.rocket_silo_status == defines.rocket_silo_status.rocket_ready) then return out end
  for item, t in pairs{["rocket-fuel"] = st.ride_fuel or false, ["processing-unit"] = st.chips_t or false} do if t and game.tick - t < 1200 then out[item] = true end end
  return out
end
function M.tend(st, net, requests, standing)
  if not st.benches then return end
  if not st.bench_chests then adopt(st) end
  for _, b in ipairs(st.benches) do
    b.on = b.always or false
    for n in pairs(b.give) do
      local cap = b.caps and b.caps[n] or b.cap or 400
      -- What a line brings on its belt is made here only while it runs short once nobody but robots carries. (Twenty circuits for every blue chip, two at a time: a third of two hundred
      -- robots flew for this bench with three hundred chips in the chests, while the freighter waited two journeys out of three for plates.)
      if not b.silo and st.hand and st.hand.away and st.tapped[n] and game.tick - st.tapped[n] < 1200 then cap = cap / 4 end
      if n == "space-platform-foundation" and st.tile_held then cap = 0 end
      b.on = b.on or (not b.silo or st.silo and st.silo.valid) and not K.locked(n) and (st.stock_seen and st.stock_seen[n] or 0) < cap
    end
  end
  -- The chest beside the silo keeps two hundred cans, on nobody's list, while a ship waits for a hundred. With a rocket standing ready they go back to the others.
  local lend = M.lends(st)
  if game.tick % 120 < st.cfg.plan_every then
    local list, at = {}, {}
    for _, b in ipairs(st.benches) do if not b.hamper then for _, f in ipairs(b.fill) do   -- (what the loop of the mall asks for is seen to there)
      local x = f.ent.e
      f.due = nil
      if M.robots(x) then
        local a = at[x.unit_number]
        if not a then a = {x = x, e = f.ent, full = {}, hold = {}, by = {}, now = b.silo}; at[x.unit_number] = a; list[#list + 1] = a end
        a.hold[f.item] = max(a.hold[f.item] or 0, f.keep + 20)
        if b.silo then x.get_requester_point().trash_not_requested = next(lend) ~= nil end
        if b.on and not (b.silo and lend[f.item]) then a.full[f.item] = max(a.full[f.item] or 0, f.keep); a.by[f.item] = f end
      end
    end end end
    local carry = 1 + E.force().worker_robots_storage_bonus
    local spare = net and floor(net.available_logistic_robots / 2) * carry or 0
    for _, a in ipairs(list) do
      local want, coming, sig = {}, {}, ""
      if a.now then want = a.full else a.e.low = a.e.low or {}; standing(a.x, a.e.low, a.full, want) end
      for _, t in pairs(a.x.get_requester_point().targeted_items_deliver) do coming[t.name] = (coming[t.name] or 0) + t.count end
      for n, q in pairs(want) do
        local have = a.x.get_item_count(n) + (coming[n] or 0)
        if not a.now then
          local step, there = ceil(q / 10), net and net.get_item_count(n) - ceil(q / 4) or 0
          local more = max(0, min(q - have, spare, there))
          spare = spare - more
          want[n] = min(q, max(there > 0 and step or 0, floor((have + more) / step) * step))
        end
        if want[n] > have then a.by[n].due = want[n] - have end
      end
      for n in pairs(a.hold) do sig = sig .. n .. (want[n] or 0) .. ";" end
      if sig ~= a.e.sig then a.e.sig = sig; a.e.slots = a.e.slots or {}; requests(a.x, want, a.e.slots, a.hold) end
    end
  end
  -- (plates on their way to a bench are nobody else's; what the mall makes for it is asked for in `needs`)
  for _, b in ipairs(st.benches) do if b.cap then for _, f in ipairs(b.fill) do if f.due and f.item:find("%-plate$") then st.pending[f.item] = (st.pending[f.item] or 0) + f.due end end end end
end

-- For the log: what each machine of the workshop is doing, and what lies in the pipes of its refinery. (One stood dry for a whole game, and nothing said so.)
function M.report(st)
  if not (st.shop and st.shop.x) then return end
  local names, o = {}, {}
  for k, v in pairs(defines.entity_status) do names[v] = k end
  for _, u in ipairs(st.units) do if u.kind == "shop" then for _, e in pairs(u.ents) do if e.recipe then
    local x = e.e and e.e.valid and e.e
    local k = e.recipe .. "@" .. floor(e.x) .. "," .. floor(e.y)
    o[k] = x and (names[x.status] or "?") or "not built"
    if x and e.n == "oil-refinery" then for n, q in pairs(x.get_fluid_contents()) do o[k] = o[k] .. " " .. n .. " " .. floor(q) end end
  end end end end
  return o
end

-- Eighty slabs of refined concrete go into the first foundries. The machine made for them takes its orders from robots only, which the labs learn last of all: every engineer waited fifty to a hundred
-- thousand ticks for them beside a full ship. The mixer has nothing to do once silo and pad stand.
M.FINE = 100
local function refine(st)
  local q = st.shop
  local x = q and q.mixer and q.mixer.e
  if not q or q.refined or not (x and x.valid) or not st.hand or K.locked("refined-concrete") then return end
  local fine, plain = st.stock_seen["refined-concrete"] or 0, st.stock_seen.concrete or 0
  local function turn(recipe, rate, cap, list)
    for _, i in pairs(x.set_recipe(recipe) or {}) do local c = q.mix.fill[1].ent.e; if c and c.valid then c.insert{name = i.name, count = i.count} end end
    q.mixer.recipe = recipe
    local e = q.mix.fill[1].ent
    q.mix.give, q.mix.cap, q.mix.fill = {[recipe] = rate}, cap, {}
    for _, l in ipairs(list) do q.mix.fill[#q.mix.fill + 1] = {ent = e, x = e.x, y = e.y, item = l[1], keep = l[2]} end
    E.log{event = "shop", mixer = recipe}
  end
  if not q.fine then
    if fine >= M.FINE then q.refined = true
    elseif st.silo and st.silo.valid and st.pad and st.pad.valid and plain >= 300 then
      q.fine = true
      turn("refined-concrete", 0.5, M.FINE, {{"concrete", 200}, {"iron-stick", 80}, {"steel-plate", 10}})
    end
  elseif fine >= M.FINE then
    q.refined = true
    turn("concrete", 0.75, 1250, {{"stone-brick", 300}, {"iron-ore", 60}})
  end
end

M.refine = refine

-- Blue science flows and the oil field is tapped: a place near the mall, crude from the pipes that lie there, water from the shore.
function M.open(st, promote)
  -- the later pieces as soon as what they make is known
  for i = #(st.shop and st.shop.later or {}), 1, -1 do
    local q = st.shop.later[i]
    if not K.locked(q.item) then
      local n0, ids = #st.units, {}
      E.emit(st, "shop", q.works, {size = 14})   -- (the first half need not wait for the parts of the second)
      st.benches[#st.benches + 1] = {give = {[q.item] = q.rate}, cap = q.cap, fill = q.fill}
      if q.item == "concrete" then st.shop.mixer, st.shop.mix = q.works[1], st.benches[#st.benches] end
      table.remove(st.shop.later, i)
      for k = n0 + 1, #st.units do ids[#ids + 1] = k end
      promote(st, ids)
    end
  end
  if not st.hand or not st.cfg.scratch.workshop or not st.miles.blue or game.tick % 300 >= st.cfg.plan_every then return end
  widen(st); frames(st, promote); reds(st, promote); refine(st); M.pair(st); M.burst(st)
  if st.shop then return end
  local nets, fields = {}, {}
  for _, o in ipairs(st.D.oils or {}) do if o.drawn then nets[#nets + 1] = o.crude; fields[o.crude] = o; for _, j in ipairs(o.jacks) do nets[#nets + 1] = j.pipes; fields[j.pipes] = o end end end
  if #nets == 0 then return end
  R.norm_ug(st.ug)
  local lost = E.refluid(st)
  st.shop = {}
  T.survey(E.surface())
  local plain = {}
  -- (only pipes that stand: the next wells have theirs drawn already, and a workshop on one of those stayed dry for good)
  local own = {}
  for _, l in ipairs(nets) do for _, e in ipairs(l) do
    own[k2(floor(e.x), floor(e.y))] = fields[l]
    if e.n == "pipe" and E.surface().find_entity("pipe", {e.x, e.y}) then plain[#plain + 1] = e end
  end end
  if #plain == 0 then st.shop = nil; return end
  local mx, my = st.mall[1].x + 9, st.mall[1].y + 9
  local shut, why = {}, "no ground"
  -- (without the corner for rocket fuel where there is no room for it)
  local deep = true
  for try = 1, 8 do
    if deep and try > 4 then deep, shut = false, {} end
    st.journal = {}
    local F = D.find_block(st, M.W, deep and M.DEEP or M.H, M.X, M.Y, mx, my, 150, function(F)
      local x, y = F:at(6, 10)
      for _, s in ipairs(shut) do if abs(s[1] - x) + abs(s[2] - y) < 30 then return 1e9 end end
      local d = 1e9
      for _, e in ipairs(plain) do d = min(d, abs(e.x - x) + abs(e.y - y)) end
      return abs(x - mx) + abs(y - my) + 0.7 * d
    end)
    if not F and not deep then break end
    if not F then deep, shut = false, {} else
    local o = M.plan(F, deep, st.cfg.gas_vent ~= false)
    -- what the plan leaves free is open to the two pipes that come in
    local x0, y0, w0, h0 = F:rect(M.X, M.Y, M.W, deep and M.DEEP or M.H)
    for x = x0, x0 + w0 - 1 do for y = y0, y0 + h0 - 1 do E.set(st, "occ", k2(x, y), nil) end end
    E.claim(st, o.pipes); E.claim(st, o.works); for _, q in ipairs(o.later) do E.claim(st, q.works) end
    local cx, cy = F:tile(o.crude[1], o.crude[2]); local wx, wy = F:tile(o.water[1], o.water[2])
    st.occ[k2(wx, wy)] = nil
    local clear = true
    for _, k in ipairs(o.ug) do
      if st.ug[k] then clear = false; break end
      E.set(st, "ug", k, true)
    end
    local wet = clear and D.water(st, "workshop", wx, wy)
    local run, field
    if wet then
      st.occ[k2(cx, cy)] = nil
      local ends = {}
      for _, e in ipairs(plain) do for q = 1, 4 do
        local ax, ay = floor(e.x) + R.DX[q], floor(e.y) + R.DY[q]
        if not st.occ[k2(ax, ay)] and T.clear(ax, ay, 1, 1) and D.alone(st, ax, ay, own) then ends[#ends + 1] = {ax, ay, abs(ax - cx) + abs(ay - cy), own[k2(floor(e.x), floor(e.y))]} end
      end end
      table.sort(ends, function(p, q) if p[3] ~= q[3] then return p[3] < q[3] end return k2(p[1], p[2]) < k2(q[1], q[2]) end)
      for t = 1, min(9, #ends), 4 do if not run then
        run, field = R.pipe(st, {{cx, cy, floor(F:dir(SO) / 4) + 1}}, ends[t][1], ends[t][2]), ends[t][4]
        -- the net it joins must stay within what a pipeline spans
        if run and field then
          local all = {D.hung(field), field.crude}
          for _, j in ipairs(field.jacks) do all[#all + 1] = j.pipes end
          local net = Pipes.net(all, run[1].x, run[1].y)
          if Pipes.span{run, net} > D.PIPE_SPAN + 10 then
            -- a pump makes two nets of it; it pushes away from the wells, not towards them as for a field that joins
            if D.relay(st, run, net, true) then for _, e in ipairs(run) do if e.n == "pump" then e.d = (e.d + 8) % 16; field = nil end end else run = nil end
          end
        end
      end end
    end
    if run then
      E.claim(st, run)
      local link, pump
      for _, oil in ipairs(st.D.oils) do
        if oil.sulfur_drawn then link, pump = M.export_gas(st, F, o, oil); if link then break end end
      end
      st.journal = nil
      if field then field.extra = field.extra or {}; for _, e in ipairs(run) do field.extra[#field.extra + 1] = e end end
      local n0 = #st.units
      E.emit(st, "shop", o.pipes, {nowire = true, size = 60}); E.emit(st, "shop", wet, {nowire = true, size = 40}); E.emit(st, "shop", run, {nowire = true, size = 40})
      E.emit(st, "shop", o.works, {size = 60})
      if link then
        E.emit(st, "shop", link, {nowire = true, size = 40})
        E.emit(st, "shop", {pump})
      end
      st.shop = {x = F:at(6, 10), later = o.later}
      st.benches = st.benches or {}
      st.benches[#st.benches + 1] = {give = {["electric-engine-unit"] = 0.07, battery = 0.25}, cap = 80, caps = {["electric-engine-unit"] = 260}, fill = o.fill}   -- a silo takes two hundred engines
      local ids = {}
      for i = n0 + 1, #st.units do ids[#ids + 1] = i end
      promote(st, ids)
      E.log{event = "shop", pieces = #o.pipes + #o.works, deep = deep, water = #wet, crude = #run, gas = link and #link + 1 or 0, lost = lost}
      return
    end
    why = not clear and "buried pipe" or wet and "no crude, or too far for one pipeline" or "no water"
    local x, y = F:at(6, 10)
    shut[#shut + 1] = {x, y}
    end
    E.rollback(st, 0); st.journal = nil
  end
  if st.journal then E.rollback(st, 0); st.journal = nil end
  E.log{event = "shop", why = why}
end
return M
