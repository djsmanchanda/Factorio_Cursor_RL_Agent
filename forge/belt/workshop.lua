-- Path: forge/belt/workshop.lua | Purpose: The parts of the first robots, made by the handful long before the lines that make them by the hundred.
--
-- Twenty robots take twenty electric engines and forty batteries. One refinery gives the lubricant and the gas for the sulfur, four chemical plants and one
-- assembler do the rest. The engineer brings engines, circuits and plates and fetches what comes out. What is left of the oil goes into two tanks, which
-- hold more than this ever makes.
local T = require("terrain")
local E = require("engine")
local D = require("design")
local R = require("router")
local K = require("tech")
local M = {}
local floor, abs, max, min = math.floor, math.abs, math.max, math.min
local N, EA, SO, W = 0, 4, 8, 12
M.W, M.H, M.X, M.Y = 19, 19, -3, 1

-- Local tiles. Bottom left the refinery, above it lubricant and the assembler; sulfur, acid and batteries follow to the right.
local function plan(F)
  local o = {pipes = {}, works = {}, fill = {}}
  local function pipe(n, x, y, d) o.pipes[#o.pipes + 1] = F:ent(n, x, y, d) end
  local function put(n, x, y, d, w, h, extra) local e = F:ent(n, x, y, d, w, h, extra); o.works[#o.works + 1] = e; return e end
  put("oil-refinery", 0, 10, N, 5, 5, {recipe = "advanced-oil-processing"})
  put("chemical-plant", -2, 5, SO, 3, 3, {recipe = "lubricant"})
  put("assembling-machine-2", -1, 1, SO, 3, 3, {recipe = "electric-engine-unit", fixed = true})
  put("chemical-plant", 7, 5, SO, 3, 3, {recipe = "sulfur"})
  put("chemical-plant", 11, 5, SO, 3, 3, {recipe = "sulfuric-acid"})
  put("chemical-plant", 11, 1, SO, 3, 3, {recipe = "battery"})
  put("storage-tank", 2, 6, EA, 3, 3); put("storage-tank", 5, 10, N, 3, 3)
  -- heavy, light, gas, lubricant, acid
  for _, p in ipairs{{0, 9}, {0, 8}, {2, 9}, {4, 9}, {5, 9}, {6, 9}, {7, 9}, {7, 8}, {0, 4}, {13, 4}} do pipe("pipe", p[1], p[2]) end
  -- water to the sulfur, the acid and the refinery; crude dives below it
  for _, p in ipairs{{9, 8}, {10, 9}, {11, 9}, {12, 9}, {13, 9}, {13, 8}, {1, 15}} do pipe("pipe", p[1], p[2]) end
  for y = 9, 16 do pipe("pipe", 9, y) end
  for x = 1, 8 do pipe("pipe", x, 16) end
  pipe("pipe-to-ground", 3, 15, N); pipe("pipe-to-ground", 3, 18, SO)
  for _, q in ipairs{{-2, 2, W}, {2, 2, W}, {10, 6, W}, {14, 6, EA}, {14, 2, EA}, {10, 2, EA}} do put("inserter", q[1], q[2], q[3], 1, 1, {fixed = true}) end
  for _, p in ipairs{{1, 4}, {5, 8}, {10, 4}, {14, 4}} do put("medium-electric-pole", p[1], p[2]) end
  local function chest(x, y, items)
    local e = put("iron-chest", x, y, nil, 1, 1, {role = "hamper", fixed = true})
    for n, q in pairs(items) do o.fill[#o.fill + 1] = {ent = e, x = e.x, y = e.y, item = n, keep = q} end
  end
  chest(-3, 2, {["engine-unit"] = 30, ["electronic-circuit"] = 60}); chest(15, 6, {["iron-plate"] = 20}); chest(15, 2, {["iron-plate"] = 50, ["copper-plate"] = 50})
  put("iron-chest", 3, 2, nil, 1, 1, {fixed = true}); put("iron-chest", 9, 2, nil, 1, 1, {fixed = true})
  o.crude, o.water = {3, 19}, {10, 16}
  return o
end
local function k2(x, y) return x * 4096 + y end
-- Blue science flows and the oil field is tapped: a place near the mall, crude from the pipes that lie there, water from the shore.
function M.open(st, promote)
  if not st.hand or st.shop or not st.cfg.scratch.workshop or not st.miles.blue or game.tick % 300 >= st.cfg.plan_every then return end
  local nets = {}
  for _, o in ipairs(st.D.oils or {}) do if o.drawn then nets[#nets + 1] = o.crude; for _, j in ipairs(o.jacks) do nets[#nets + 1] = j.pipes end end end
  if #nets == 0 then return end
  st.shop = {}
  T.survey(E.surface())
  local plain = {}
  for _, l in ipairs(nets) do for _, e in ipairs(l) do if e.n == "pipe" then plain[#plain + 1] = e end end end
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
    local o = plan(F)
    -- what the plan leaves free is open to the two pipes that come in
    local x0, y0, w0, h0 = F:rect(M.X, M.Y, M.W, M.H)
    for x = x0, x0 + w0 - 1 do for y = y0, y0 + h0 - 1 do E.set(st, "occ", k2(x, y), nil) end end
    E.claim(st, o.pipes); E.claim(st, o.works)
    local cx, cy = F:tile(o.crude[1], o.crude[2]); local wx, wy = F:tile(o.water[1], o.water[2])
    st.occ[k2(wx, wy)] = nil
    local wet = D.water(st, "workshop", wx, wy)
    local run
    if wet then
      st.occ[k2(cx, cy)] = nil
      local ends = {}
      for _, e in ipairs(plain) do for q = 1, 4 do
        local ax, ay = floor(e.x) + R.DX[q], floor(e.y) + R.DY[q]
        if not st.occ[k2(ax, ay)] and T.clear(ax, ay, 1, 1) then ends[#ends + 1] = {ax, ay, abs(ax - cx) + abs(ay - cy)} end
      end end
      table.sort(ends, function(p, q) if p[3] ~= q[3] then return p[3] < q[3] end return k2(p[1], p[2]) < k2(q[1], q[2]) end)
      for t = 1, min(9, #ends), 4 do run = run or R.pipe(st, {{cx, cy, floor(F:dir(SO) / 4) + 1}}, ends[t][1], ends[t][2]) end
    end
    if run then
      st.journal = nil
      E.claim(st, run)
      local n0 = #st.units
      E.emit(st, "shop", o.pipes, {nowire = true, size = 60}); E.emit(st, "shop", wet, {nowire = true, size = 40}); E.emit(st, "shop", run, {nowire = true, size = 40})
      E.emit(st, "shop", o.works, {size = 60})
      st.shop = {x = F:at(6, 10)}
      st.benches = st.benches or {}
      st.benches[#st.benches + 1] = {give = {["electric-engine-unit"] = 0.07, battery = 0.25}, cap = 80, fill = o.fill}
      local ids = {}
      for i = n0 + 1, #st.units do ids[#ids + 1] = i end
      promote(st, ids)
      E.log{event = "shop", pieces = #o.pipes + #o.works, water = #wet, crude = #run}
      return
    end
    why = wet and "no crude" or "no water"
    local x, y = F:at(6, 10)
    shut[#shut + 1] = {x, y}
    E.rollback(st, 0); st.journal = nil
  end
  if st.journal then E.rollback(st, 0); st.journal = nil end
  E.log{event = "shop", why = why}
end
return M
