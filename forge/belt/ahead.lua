-- Path: forge/belt/ahead.lua | Purpose: Gathers what the way to space is known to take long before it can be built, out of what nobody else wants.
--
-- A silo, its pad and two platforms take fifteen thousand plates of steel and more. The chests at the taps closed at nine hundred, so for four hundred thousand
-- ticks plates piled up on belts and in furnaces, and then the whole build waited for as long again. So the same chests simply stay open further while the belt
-- behind their tap stands still, that is, while everybody on the bus has all he can take.
local E = require("engine")
local K = require("tech")
local S = require("space")
local Ship = require("ship")
local A = {}
local max, min, ceil, floor = math.max, math.min, math.ceil, math.floor
local TILE, PACK, CHEST = "space-platform-foundation", "space-platform-starter-pack", defines.inventory.chest
A.KEEP = {"steel-plate", "copper-plate", "iron-plate", "stone-brick"}   -- what tiles, silo and furnaces are made of, and what no other chest holds enough of (five hundred and twenty bricks fly to Vulcanus, the chest closed at three hundred)
A.FLOOR, A.TILES = 1000, 30                -- plates of steel that stay for the build, and tiles in the works at once
A.NEAR = 120                               -- tiles from the mall within which a chest is of use to it

-- Everything drawn and not begun, as parts, and the freighter as soon as anybody means to fly.
local function known(st)
  local list = {}
  local function add(n, q) list[n] = (list[n] or 0) + q end
  for _, id in ipairs(st.queue) do local u = st.units[id]; if (u.stage or 0) < E.LATER then for n, q in pairs(u.bom) do add(n, q) end end end
  if st.cfg.planets and not st.ship_parts and not st.ship then
    if not st.ship_bill then
      local ents, tiles = Ship.plan(false, true); S.solid(tiles)
      st.ship_bill = S.bill(ents)
      local n = 0
      for _, t in pairs(tiles) do if t[1] < -5 or t[1] > 4 or t[2] < -5 or t[2] > 4 then n = n + 1 end end
      st.ship_bill[TILE], st.ship_bill[PACK] = n, 1
    end
    for n, q in pairs(st.ship_bill) do add(n, q) end
  end
  return list
end
-- What flies next, or stands in line for a rocket: that opens the chests even while the belt moves. (Its four thousand plates of iron are what the furnaces give in a minute. The chests
-- closed at five hundred, no load could begin with so few, and so they lay there while a finished rocket waited.)
local function cargo(st)
  local list = {}
  for _, q in ipairs(st.cargo or {}) do list[q[1]] = (list[q[1]] or 0) + q[2] end
  for _, l in ipairs{st.queue, st.active or {}} do for _, id in ipairs(l) do local u = st.units[id]; if u.kind == "freight" then for n, q in pairs(u.bom) do list[n] = (list[n] or 0) + q end end end end
  return list
end
-- What of it has yet to come out of a line with a tap: recipes are followed down to there, and whatever lies about is used up on the way.
local function raw(st, list)
  local out, have, tiles = {}, {}, 0
  -- (what is laid aside belongs to pieces that are no longer in line)
  for n, q in pairs(st.stock_seen or {}) do have[n] = max(0, q - (st.reserved[n] or 0) - (st.aside and st.aside[n] or 0)) end
  for n, q in pairs(st.wip or {}) do have[n] = (have[n] or 0) + q end
  local function take(n, q, deep)
    local a = min(have[n] or 0, q)
    if a > 0 then have[n] = have[n] - a; q = q - a end
    if q <= 0 then return end
    if n == TILE then tiles = tiles + q end
    local r = prototypes.recipe[n]
    for _, d in ipairs(st.designs) do if d.taps[n] then r = nil end end
    if not r or deep > 8 then out[n] = (out[n] or 0) + q; return end
    local p = r.main_product or r.products[1]
    for _, i in pairs(r.ingredients) do if i.type == "item" then take(i.name, i.amount * ceil(q / (p.amount or 1)), deep + 1) end end
  end
  local names = {}
  for n in pairs(list) do names[#names + 1] = n end
  table.sort(names)
  for _, n in ipairs(names) do take(n, list[n], 0) end
  return out, tiles
end

-- The belt of a supply line stands where it meets the bus: everybody there has all he can take.
local function stands(line)
  local seen = 0
  for i, e in ipairs(line.trunk or {}) do
    if i > 8 or seen == 4 then break end
    if e.n == "transport-belt" then
      local x = e.e and e.e.valid and e.e or E.surface().find_entity(e.n, {e.x, e.y})
      if not x or x.type ~= "transport-belt" then return false end
      if x.get_transport_line(1).get_item_count() < 4 and x.get_transport_line(2).get_item_count() < 4 then return false end
      seen = seen + 1
    end
  end
  return seen > 0
end
-- (lines that share a lane: when one of them cannot get rid of what it makes, nobody misses what the others give away)
local function spare(d, line)
  for _, L in pairs(d.lines) do if L.lane == line.lane and L.trunk_drawn and stands(L) then return true end end
  return line.drawn and not line.trunk_drawn or false
end
local function away(st, e) local m = st.designs[1].mall; return max(math.abs(e.x - m.x - 21), math.abs(e.y - m.y - 13)) end
-- Chests at the taps of plates, with the line each of them stands at.
local function boxes(st)
  if st.boxes and st.boxes.n == st.built.tap then return st.boxes end
  local out = {n = st.built.tap}
  for _, item in ipairs(A.KEEP) do for k, d in ipairs(st.designs) do
    local line
    for _, L in pairs(d.lines) do if L.item == item and L.tap and (L.trunk_drawn or L.drawn) then line = L end end
    if line and d.taps[item] and d.taps[item].drawn then for _, u in ipairs(st.units) do
      if u.kind == "tap" and u.tag == item and u.done and not u.swap and ((u.stage or 0) > #st.cfg.order) == (k == 2) then
        for _, e in ipairs(u.ents) do if e.bar then out[#out + 1] = {e = e, item = item, d = d, line = line, bar = e.bar, far = away(st, e) > A.NEAR} end end
      end
    end end
  end end
  st.boxes = out
  return out
end
-- Tiles enough for all that is drawn, and hardly a structure in the chests: then the copper of ten plates a tile is worth more in the next rocket. (The row for tiles fills its chests whatever is
-- asked for. It made four hundred that nobody had a use for, as much copper as in two hundred structures, while the freighter waited two hundred thousand ticks for those.)
A.SCARCE, A.SPARE = 200, 100
function A.hold(st)
  if st.cfg.tile_hold == false or not st.hand or not st.ahead or K.locked("low-density-structure") then return false end
  local seen, due = st.stock_seen or {}, A.SPARE
  -- (what the ships in orbit ask the ground for stands on lists of its own, not in the line)
  for _, l in ipairs{st.standing or {}, st.standing_more or {}, st.standing_yard or {}, st.cargo or {}} do for _, q in ipairs(l) do if q[1] == TILE then due = due + q[2] end end end
  due = due + ((st.orbit and st.orbit.want or {})[TILE] or 0)
  return (st.ahead.tiles or 0) <= 0 and (seen["low-density-structure"] or 0) < A.SCARCE and (seen[TILE] or 0) >= due
end
-- `counter(run, item, n)` puts arms with chests along a belt, ahead of everything in line (control.lua).
function A.tick(st, counter)
  if not st.hand or not st.miles.blue or not st.stock_seen or game.tick % 300 >= st.cfg.plan_every then return end
  if not st.ahead or not st.ahead.fly or game.tick - st.ahead.t >= 1800 then
    local want, tiles = raw(st, known(st))
    local fly = cargo(st)
    st.ahead = {t = game.tick, want = want, tiles = tiles, fly = next(fly) and raw(st, fly) or {}}
    -- The second line of a lane has no tap. Its belt stood for hours with four thousand plates on it, a few steps from the mall, while the mall waited for steel, and the second
    -- bus has its only chest three to six hundred tiles away. So this one gets a few chests as well, where it passes the mall.
    local d = st.designs[1]
    for _, L in pairs(d.lines) do if L.item == "steel-plate" and not L.tap and not L.store and L.trunk_drawn and (want[L.item] or 0) > 0 and stands(L) then
      local run = {}
      for i, e in ipairs(L.trunk) do if i > 12 and away(st, e) <= A.NEAR then run[#run + 1] = e end end   -- (below the arms the belt has to show whether it stands)
      table.sort(run, function(p, q) local x, y = away(st, p), away(st, q); if x ~= y then return x < y end return p.x * 4096 + p.y < q.x * 4096 + q.y end)
      L.store = true
      if #run > 0 then counter(run, L.item, 3) end
      break
    end end
  end
  local hold = A.hold(st)
  if hold ~= (st.tile_held or false) then
    st.tile_held = hold or nil
    for _, q in ipairs(st.part_chest or {}) do if q[1] == TILE and q[2].valid then
      st.tile_bar = st.tile_bar or {}
      local inv, k = q[2].get_inventory(CHEST), q[2].unit_number
      if hold then st.tile_bar[k] = inv.get_bar(); inv.set_bar(1) elseif st.tile_bar[k] then inv.set_bar(st.tile_bar[k]); st.tile_bar[k] = nil end
    end end
  end
  st.ahead.open, st.ahead.far = 0, 0
  local free = {}
  for _, b in ipairs(boxes(st)) do
    local x = b.e.e
    if x and x.valid and (x.type == "container" or x.type == "logistic-container") then
      if free[b.line] == nil then free[b.line] = spare(b.d, b.line) end
      -- (the loop of the mall drinks from the same belt, and what builds today comes before what is saved up: it once went without a plate of steel for a hundred thousand
      -- ticks while two thousand of them were laid aside in the chests before it)
      local r = b.d == st.designs[1] and st.ring
      local dry = r and r.on and r.top[b.item] and (r.n[b.item] or 0) < 0.8 * r.top[b.item]
      local open = not dry and (free[b.line] and b.item ~= "iron-plate" and (st.ahead.want[b.item] or 0) > 0 or (st.ahead.fly[b.item] or 0) > 0)
      local inv = x.get_inventory(CHEST)
      local bar = open and #inv + 1 or b.bar
      if open then st.ahead.open = st.ahead.open + 1 end
      if b.far and b.item == "steel-plate" then st.ahead.far = st.ahead.far + inv.get_item_count(b.item) end
      if inv.get_bar() ~= bar then inv.set_bar(bar) end
    end
  end
end
-- Tiles for the platforms, a few at a time and after everything else, as soon as anybody knows how and as long as there is far more steel than the build asks for.
function A.order(st, left)
  if not st.ahead or K.locked(TILE) or A.hold(st) then return end
  local k = min(st.ahead.tiles or 0, A.TILES, floor(((left["steel-plate"] or 0) - (st.ahead.far or 0) - A.FLOOR) / 20), floor(((left["copper-plate"] or 0) - A.FLOOR / 2) / 10))
  if k > 0 then return {{TILE, (left[TILE] or 0) + k}} end
end
return A
