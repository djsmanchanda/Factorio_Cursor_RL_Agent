-- Path: forge/belt/starter.lua | Purpose: The first base of a new game, put up by hand: burner drills, a few furnaces, a steam engine or two, labs.
--
-- A cell is a burner drill that drops straight into a stone furnace (metal) or a chest (coal, stone). The smithy is a row of furnaces the engineer
-- fills by hand with whatever is wanted: iron plates for steel, stone for brick. The plant is a pump, boilers and engines; coal comes in chests.
-- All of it is taken down once the belts deliver.
local T = require("terrain")
local E = require("engine")
local D = require("design")
local frame = require("frame")
local S = {}
local floor, abs, max, min, ceil = math.floor, math.abs, math.max, math.min, math.ceil
local PRODUCT = {["iron-ore"] = "iron-plate", ["copper-ore"] = "copper-plate"}

-- Where a drill at (x, y) facing direction q drops its ore, and the furnace or chest that takes it.
local OUT = {{0, -1, 0, -2}, {2, 0, 2, 0}, {1, 2, 0, 2}, {-1, 1, -2, 0}}
-- The ground under a cell is only borrowed: what it was before is written down, and it is that again when the cell is taken down.
local function borrow(st, ents)
  st.lent = st.lent or {}
  for _, e in ipairs(ents) do
    local w, h = E.size(e.n, e.d)
    for x = floor(e.x - w / 2 + 0.01), ceil(e.x + w / 2 - 0.01) - 1 do for y = floor(e.y - h / 2 + 0.01), ceil(e.y + h / 2 - 0.01) - 1 do
      st.lent[x * 4096 + y] = st.occ[x * 4096 + y] or false
    end end
  end
end
function S.cell(st, ore, electric)
  if electric then return S.power_cell(st, ore) end
  if ore == "coal" and S.coal_pair(st) then return end
  local metal = PRODUCT[ore]
  local cx, cy = st.mall[1].x + 9, st.mall[1].y + 9
  -- (all of one kind side by side: strewn round the rim of the field in four heaps, every round with coal went once about the whole of it)
  st.heap = st.heap or {}
  local heap = st.heap[ore]
  local best
  for _, pass in ipairs{"none", "late " .. ore} do
    if best then break end
    for x = floor(cx) - 150, floor(cx) + 150 do for y = floor(cy) - 150, floor(cy) + 150 do
      if T.ore(ore, x, y, 2, 2) == 4 then
        local v = abs(x - cx) + abs(y - cy) + (heap and 3 * max(abs(x - heap[1]), abs(y - heap[2])) or 0)
        if not best or v < best.v then
          for q = 1, 4 do
            local o = OUT[q]
            local e = {{n = "burner-mining-drill", x = x + 1, y = y + 1, d = (q - 1) * 4}}
            local bx, by, w
            if metal then e[2] = {n = "stone-furnace", x = x + o[3] + 1, y = y + o[4] + 1}; bx, by, w = x + o[3], y + o[4], 2
            else e[2] = {n = "iron-chest", x = x + o[1] + 0.5, y = y + o[2] + 0.5}; bx, by, w = x + o[1], y + o[2], 1 end
            if T.clear(x, y, 2, 2) and T.clear(bx, by, w, w) and E.free(st, e, pass) then best = {v = v, e = e}; break end
          end
        end
      end
    end end
  end
  if not best then E.log{event = "no_cell", ore = ore}; return end
  borrow(st, best.e)
  E.claim(st, best.e)
  st.heap[ore] = heap or {best.e[1].x, best.e[1].y}
  best.e[1].pit = ore == "coal" or nil
  E.add(st, {kind = "cell", ents = best.e, yields = PRODUCT[ore] or ore})
  local gone = {item = metal or (ore == "stone" and "stone-brick" or "coal")}
  for i, e in ipairs(best.e) do gone[i] = e end
  st.boots[#st.boots + 1] = gone
end
-- Two drills on coal that face each other: each drops into the fire of the other, so neither ever runs out, and each keeps up to fifty pieces for whoever comes
-- by. (A drill with a chest had to be fed like all the others.)
function S.coal_pair(st)
  local cx, cy = st.mall[1].x + 9, st.mall[1].y + 9
  st.heap = st.heap or {}
  local heap = st.heap.coal
  local best
  for _, pass in ipairs{"none", "late coal"} do
    if best then break end
    for x = floor(cx) - 150, floor(cx) + 150 do for y = floor(cy) - 150, floor(cy) + 150 do
      if T.ore("coal", x, y, 4, 2) == 8 then
        local v = abs(x - cx) + abs(y - cy) + (heap and 3 * max(abs(x - heap[1]), abs(y - heap[2])) or 0)
        if not best or v < best.v then
          local e = {{n = "burner-mining-drill", x = x + 1, y = y + 1, d = 4}, {n = "burner-mining-drill", x = x + 3, y = y + 1, d = 12}}
          if T.clear(x, y, 4, 2) and E.free(st, e, pass) then best = {v = v, e = e} end
        end
      end
    end end
  end
  if not best then return false end
  borrow(st, best.e)
  E.claim(st, best.e)
  for _, e in ipairs(best.e) do e.pit, e.twin = true, true end
  st.heap.coal = heap or {best.e[1].x, best.e[1].y}
  E.add(st, {kind = "cell", ents = best.e, yields = "coal"})
  st.boots[#st.boots + 1] = {item = "coal", best.e[1], best.e[2]}
  return true
end
-- An electric drill and a chest: twice as quick, and no fire to feed.
function S.power_cell(st, ore)
  local cx, cy = st.mall[1].x + 9, st.mall[1].y + 9
  local best
  for _, pass in ipairs{"none", "late " .. ore} do
    if best then break end
    for x = floor(cx) - 150, floor(cx) + 150 do for y = floor(cy) - 150, floor(cy) + 150 do
      if T.ore(ore, x - 1, y - 1, 5, 5) >= 18 then
        local v = abs(x - cx) + abs(y - cy)
        if not best or v < best.v then
          for q = 1, 4 do
            local dx, dy = ({0, 1, 0, -1})[q], ({-1, 0, 1, 0})[q]
            local e = {{n = "electric-mining-drill", x = x + 1.5, y = y + 1.5, d = (q - 1) * 4}, {n = "iron-chest", x = x + 1.5 + 2 * dx, y = y + 1.5 + 2 * dy},
              {n = "small-electric-pole", x = x + 1.5 + 2 * dx + abs(dy), y = y + 1.5 + 2 * dy + abs(dx)}}
            local ok = T.clear(x, y, 3, 3) and E.free(st, e, pass)
            for i = 2, 3 do ok = ok and T.clear(floor(e[i].x), floor(e[i].y), 1, 1) end
            if ok then best = {v = v, e = e}; break end
          end
        end
      end
    end end
  end
  if not best then E.log{event = "no_cell", ore = ore}; return end
  borrow(st, best.e)
  E.claim(st, best.e)
  E.join(st, best.e, true)
  best.e[1].pit = ore == "coal" or nil
  E.add(st, {kind = "cell", ents = best.e, yields = PRODUCT[ore] or ore})
  local gone = {item = ore == "stone" and "stone-brick" or "coal"}
  for i, e in ipairs(best.e) do gone[i] = e end
  st.boots[#st.boots + 1] = gone
end
local function spot(st, w, h, x, y)
  local best
  for a = floor(x) - 60, floor(x) + 60 do for b = floor(y) - 60, floor(y) + 60 do
    local v = abs(a + w / 2 - x) + abs(b + h / 2 - y)
    if (not best or v < best.v) and E.buildable(a - 1, b - 1, w + 2, h + 2) and E.rect_free(st, a - 1, b - 1, w + 2, h + 2) then best = {v = v, x = a, y = b} end
  end end
  return best
end
-- Furnaces for the hand: two rows of four with room to walk between.
function S.smithy(st, n)
  st.smithy = st.smithy or {}
  if not st.smithy.site then
    local p = spot(st, 11, 5, st.mall[1].x + 9, st.mall[1].y + 9)
    if not p then return end
    st.smithy.site = p
    E.claim_rect(st, p.x, p.y, 11, 5)
  end
  local p = st.smithy.site
  for i = #st.smithy, min(8, n) - 1 do
    local e = {n = "stone-furnace", x = p.x + 1 + 3 * (i % 4), y = p.y + 1 + 3 * floor(i / 4)}
    st.smithy[#st.smithy + 1] = e
    E.add(st, {kind = "smithy", ents = {e}})
    st.boots[#st.boots + 1] = {item = "stone-brick", e}   -- it goes with the last cell
  end
end
function S.store(st)
  local e = E.spot(st, st.mall[1].x + 9, st.mall[1].y - 3, "iron-chest", 40)
  if e then e.n, e.store = "passive-provider-chest", true; E.claim(st, {e}); E.add(st, {kind = "store", ents = {e}}) end
end
-- `n` boilers in all; two engines each.
function S.plant(st, n)
  if not st.plant then
    local why
    st.plant, why = D.plant(st, st.cfg.scratch.boilers, st.mall[1].x + 9, st.mall[1].y + 9)
    if not st.plant then E.log{event = "no_plant", why = why}; return end
    E.add(st, {kind = "plant", ents = st.plant.water})
    st.plant.up = 0
  end
  local p = st.plant
  while p.up < min(n, #p.parts) do
    p.up = p.up + 1
    for _, ents in ipairs(p.parts[p.up]) do
      E.join(st, ents, nil, true)
      local u = E.add(st, {kind = "plant", ents = ents})
      if not st.root then st.root = u.id end
    end
    st.base_mw = 1.8 * p.up
  end
end
return S
