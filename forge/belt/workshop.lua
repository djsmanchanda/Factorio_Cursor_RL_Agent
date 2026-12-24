-- Path: forge/belt/workshop.lua | Purpose: The parts of the first robots, made by the handful long before the lines that make them by the hundred.
--
-- The engineer brings engines, circuits and plates and fetches what comes out. Reserve lubricant for the robots and silo,
-- then crack the surplus to gas for sulfur. The gas tank lets engines run even between deliveries to the battery plant.
local T = require("terrain")
local E = require("engine")
local D = require("design")
local R = require("router")
local B = require("blocks")
local K = require("tech")
local M = {}
local floor, abs, max, min = math.floor, math.abs, math.max, math.min
local N, EA, SO, W = 0, 4, 8, 12
local function k2(x, y) return x * 4096 + y end
M.W, M.H, M.X, M.Y = 30, 19, -8, 1

-- Local tiles. Bottom left the refinery, above it lubricant and the assembler; sulfur, acid and batteries follow to the right.
function M.plan(F)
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
  put("chemical-plant", 5, 13, SO, 3, 3, {recipe = "light-oil-cracking"})   -- gas straight into the tank above
  -- heavy, light, gas, lubricant, acid
  for _, p in ipairs{{0, 9}, {0, 8}, {2, 9}, {4, 9}, {5, 9}, {6, 9}, {7, 9}, {7, 8}, {0, 4}, {13, 4}} do pipe("pipe", p[1], p[2]) end
  for x = -3, -1 do pipe("pipe", x, 4) end
  -- Reserve buried tiles on the same axis as the router, including the spans under empty ground.
  local function tunnel(x, y, x1, y1)
    local d = x == x1 and N or W
    pipe("pipe-to-ground", x, y, d); pipe("pipe-to-ground", x1, y1, (d + 8) % 16)
    local axis = F:dir(d) % 8 == 0 and "y" or "x"
    for i = x, x1 do for j = y, y1 do o.ug[#o.ug + 1] = axis .. k2(F:tile(i, j)) end end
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
  local function chest(x, y, items)
    local e = put("iron-chest", x, y, nil, 1, 1, {role = "hamper", fixed = true})
    for n, q in pairs(items) do o.fill[#o.fill + 1] = {ent = e, x = e.x, y = e.y, item = n, keep = q} end
  end
  -- (half an hour's work in each chest: with thirty engines the assembler stood still whenever the engineer was away)
  chest(-3, 2, {["engine-unit"] = 100, ["electronic-circuit"] = 200}); chest(15, 6, {["iron-plate"] = 40}); chest(15, 2, {["iron-plate"] = 100, ["copper-plate"] = 100})
  put("iron-chest", 3, 2, nil, 1, 1, {fixed = true}); put("iron-chest", 9, 2, nil, 1, 1, {fixed = true})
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
  chest(14, 11, {["stone-brick"] = 300, ["iron-ore"] = 60}); put("iron-chest", 11, 14, nil, 1, 1, {fixed = true})
  end)
  -- Two hundred blue chips for the silo and ten for the pad: the acid is here. (The row that makes them for the rockets is one of the last things of the second factory
  -- to run: two silos of five stood without theirs for two hundred thousand ticks, concrete and steel in plenty beside them.)
  more("processing-unit", 0.15, 260, function()
    for x = 14, 18 do pipe("pipe", x, 4) end
    put("assembling-machine-2", 17, 1, SO, 3, 3, {recipe = "processing-unit", fixed = true}); put("assembling-machine-2", 17, 5, N, 3, 3, {recipe = "processing-unit", fixed = true})
    put("medium-electric-pole", 20, 4)
    for _, y in ipairs{3, 7} do put("inserter", 20, y, EA, 1, 1, {fixed = true}); chest(21, y, {["electronic-circuit"] = 800, ["advanced-circuit"] = 80}) end
    for _, y in ipairs{1, 5} do put("inserter", 20, y, W, 1, 1, {fixed = true}); put("iron-chest", 21, y, nil, 1, 1, {fixed = true}) end
  end)
  o.crude, o.water = {3, 19}, {10, 16}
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
  local axis = F:dir(N) % 8 == 0 and "y" or "x"
  for y = exit + 1, 6 do
    local key = axis .. k2(F:tile(6, y))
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
  for _, exit in ipairs{0, 3} do
    for row = 4, 2, -1 do
      local link, pump = gas_branch(st, F, o, oil, row, exit)
      if link then return link, pump end
    end
  end
end

-- Blue science flows and the oil field is tapped: a place near the mall, crude from the pipes that lie there, water from the shore.
function M.open(st, promote)
  -- the later pieces as soon as what they make is known
  for i = #(st.shop and st.shop.later or {}), 1, -1 do
    local q = st.shop.later[i]
    if not K.locked(q.item) then
      local n0, ids = #st.units, {}
      E.emit(st, "shop", q.works)
      st.benches[#st.benches + 1] = {give = {[q.item] = q.rate}, cap = q.cap, fill = q.fill}
      table.remove(st.shop.later, i)
      for k = n0 + 1, #st.units do ids[#ids + 1] = k end
      promote(st, ids)
    end
  end
  if not st.hand or st.shop or not st.cfg.scratch.workshop or not st.miles.blue or game.tick % 300 >= st.cfg.plan_every then return end
  local nets, fields = {}, {}
  for _, o in ipairs(st.D.oils or {}) do if o.drawn then nets[#nets + 1] = o.crude; fields[o.crude] = o; for _, j in ipairs(o.jacks) do nets[#nets + 1] = j.pipes; fields[j.pipes] = o end end end
  if #nets == 0 then return end
  st.shop = {}
  T.survey(E.surface())
  local plain = {}
  -- (only pipes that stand: the next wells have theirs drawn already, and a workshop on one of those stayed dry for good)
  local own = {}
  for _, l in ipairs(nets) do for _, e in ipairs(l) do if e.n == "pipe" and E.surface().find_entity("pipe", {e.x, e.y}) then plain[#plain + 1] = e; own[k2(floor(e.x), floor(e.y))] = fields[l] end end end
  if #plain == 0 then st.shop = nil; return end
  local mx, my = st.mall[1].x + 9, st.mall[1].y + 9
  local shut, why = {}, "no ground"
  for _ = 1, 4 do
    st.journal = {}
    local F = D.find_block(st, M.W, M.H, M.X, M.Y, mx, my, 150, function(F)
      local x, y = F:at(6, 10)
      for _, s in ipairs(shut) do if abs(s[1] - x) + abs(s[2] - y) < 30 then return 1e9 end end
      local d = 1e9
      for _, e in ipairs(plain) do d = min(d, abs(e.x - x) + abs(e.y - y)) end
      return abs(x - mx) + abs(y - my) + 0.7 * d
    end)
    if not F then break end
    local o = M.plan(F)
    -- what the plan leaves free is open to the two pipes that come in
    local x0, y0, w0, h0 = F:rect(M.X, M.Y, M.W, M.H)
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
        if not st.occ[k2(ax, ay)] and T.clear(ax, ay, 1, 1) and D.alone(st, ax, ay, nets) then ends[#ends + 1] = {ax, ay, abs(ax - cx) + abs(ay - cy), own[k2(floor(e.x), floor(e.y))]} end
      end end
      table.sort(ends, function(p, q) if p[3] ~= q[3] then return p[3] < q[3] end return k2(p[1], p[2]) < k2(q[1], q[2]) end)
      for t = 1, min(9, #ends), 4 do if not run then
        run, field = R.pipe(st, {{cx, cy, floor(F:dir(SO) / 4) + 1}}, ends[t][1], ends[t][2]), ends[t][4]
        -- the net it joins must stay within what a pipeline spans (one with a pump in it is two nets)
        if run and field then
          local all, pumped = {run, D.hung(field), field.crude}, false
          for _, j in ipairs(field.jacks) do all[#all + 1] = j.pipes; all[#all + 1] = {j.jack} end
          for _, l in ipairs(all) do for _, e in ipairs(l) do pumped = pumped or e.n == "pump" end end
          if not pumped and D.span(all) > D.PIPE_SPAN + 10 then
            -- a pump makes two nets of it; it pushes away from the wells, not towards them as for a field that joins
            local net = {}
            for i = 2, #all do for _, e in ipairs(all[i]) do net[#net + 1] = e end end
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
      E.log{event = "shop", pieces = #o.pipes + #o.works, water = #wet, crude = #run, gas = link and #link + 1 or 0}
      return
    end
    why = not clear and "buried pipe" or wet and "no crude, or too far for one pipeline" or "no water"
    local x, y = F:at(6, 10)
    shut[#shut + 1] = {x, y}
    E.rollback(st, 0); st.journal = nil
  end
  if st.journal then E.rollback(st, 0); st.journal = nil end
  E.log{event = "shop", why = why}
end
return M
