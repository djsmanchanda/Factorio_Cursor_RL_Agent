-- Path: forge/belt/capture.lua | Purpose: The engineer captures one real spawner on Nauvis, feeds it by hand and fetches eggs on demand.
--
-- No feeder, arms, poles or roboport stand at the nest. A captive burns one bioflux a minute, one stack is a hundred minutes, and it keeps
-- up to a hundred eggs that do not age until they are taken out. Two visits are enough for ten labs. The nest is never created by script.
local E = require("engine")
local C = {}
local NEST, ROCKET, GUN, FLUX, EGG = "captive-biter-spawner", "capture-robot-rocket", "rocket-launcher", "bioflux", "biter-egg"
local STAND, HOLD, SHOT, WALK = 30, 3600, 600, 21600   -- launcher range is 36; flight and capture take about 1,300 ticks
C.LAYS, C.KEEPS = 5 / 600, 100                       -- eggs a tick, and what the nest holds
local floor, min, max, huge = math.floor, math.min, math.max, math.huge
local function live(x) return x and x.valid end
local function dist(a, x, y) return ((a.x - x) ^ 2 + (a.y - y) ^ 2) ^ 0.5 end
local function key(p) return floor(p.x) .. "," .. floor(p.y) end
local function say(j, step, more)
  local e = {event = "capture", step = step, at = j.x and {floor(j.x), floor(j.y)} or nil}
  for k, v in pairs(more or {}) do e[k] = v end
  E.log(e)
  j.step, j.t = step, game.tick
end

-- The nearest wild nest with a place to stand thirty tiles off, on the near side, out of reach of every worm.
function C.choose(st, j, from)
  local s, list = E.surface(), {}
  for _, x in pairs(s.find_entities_filtered{type = "unit-spawner", force = "enemy", position = from, radius = j.look}) do
    local p = x.position
    if not j.bad[key(p)] then list[#list + 1] = {x = x, d = dist(p, from.x, from.y), k = p.x * 4096 + p.y} end
  end
  table.sort(list, function(a, b) if a.d ~= b.d then return a.d < b.d end return a.k < b.k end)
  for i = 1, min(#list, 24) do
    local p = list[i].x.position
    local a0 = math.atan2(from.y - p.y, from.x - p.x)
    for _, turn in ipairs{0, 0.5, -0.5, 1, -1, 1.6, -1.6} do
      local q = s.find_non_colliding_position("character", {p.x + STAND * math.cos(a0 + turn), p.y + STAND * math.sin(a0 + turn)}, 3, 0.5)
      if q and dist(p, q.x, q.y) < 34 then
        local safe = true
        for _, w in pairs(s.find_entities_filtered{type = "turret", force = "enemy", position = q, radius = 52}) do
          local ap = w.prototype.attack_parameters
          if dist(w.position, q.x, q.y) <= (ap and ap.range or 48) + 3 then safe = false; break end
        end
        if safe then return list[i].x, q end
      end
    end
  end
end

-- Paid items only: out of chests the engineer may visit.
-- (What lies nowhere is looked for every five seconds. A look goes through every chest there is: done every tick, while the first bioflux was still on Gleba, it slowed a whole game to a tenth.)
local function fetch(st, h, A, kit)
  local now = game.tick
  if now < (st.capture.look_t or 0) then return false, "nothing yet" end
  for n, q in pairs(kit) do
    local lack = q - A.count(h, n)
    if lack > 0 then
      local best, bd
      for _, o in ipairs(h.out) do
        local x = A.alive(o)
        if x and A.bag(o, x) and A.bag(o, x).get_item_count(n) > 0 then
          local d = dist(h.c.position, o.x, o.y)
          if not best or d < bd then best, bd = o, d end
        end
      end
      if not best then st.capture.look_t = now + 300; return false, n end
      if bd > 8 then
        if not h.goal then A.go(st, h, best.x, best.y, 7) end
        A.walk(st, h)
        return false
      end
      if h.goal then A.halt(h); h.goal = nil end
      local inv = A.bag(best, A.alive(best))
      local k = h.c.insert{name = n, count = min(lack, inv.get_item_count(n))}
      if k == 0 then return false, "pockets" end
      inv.remove{name = n, count = k}
      h.cool = now + 10
      return false
    end
  end
  return true
end
-- Whoever is handed a launcher or its rocket gets it into the belt, not into the bag, and only the bag is looked through. (Eight rockets went that way one after the other, each of them "nowhere to
-- be found", and the first nest was never shot at.) Everything the errand counts on goes back into the bag first.
function C.unbelt(h)
  local main = h.c.get_main_inventory()
  if not main then return 0 end
  local n = 0
  for _, kind in ipairs{"character_guns", "character_ammo"} do
    local inv = h.c.get_inventory(defines.inventory[kind])
    for i = 1, inv and #inv or 0 do
      local q = inv[i]
      if q.valid_for_read and (q.name == GUN or q.name == ROCKET) then
        local k = main.insert{name = q.name, count = q.count}
        n = n + k
        if k >= q.count then q.clear() elseif k > 0 then q.count = q.count - k end
      end
    end
  end
  return n
end
-- Walk there honestly. `squeeze` would put a lost engineer down at the goal: that counts as no way.
local function reach(st, h, A, j, x, y, r)
  if dist(h.c.position, x, y) <= r then if h.goal then A.halt(h); h.goal = nil end; return true end
  if not h.goal then j.squeezed = h.stats.squeezed; A.go(st, h, x, y, r - 0.5) end
  A.walk(st, h)
  if h.stats.squeezed ~= j.squeezed then return nil end
  return false
end
local function drop(st, h, A, j, why)
  if j.x then j.bad[key(j)] = true end
  h.c.shooting_state = {state = defines.shooting.not_shooting, position = h.c.position}
  if h.goal then A.halt(h); h.goal = nil end
  j.fails = (j.fails or 0) + 1
  say(j, "find", {why = why, fails = j.fails})
  j.x, j.y, j.e, j.fed, j.food = nil, nil, nil, nil, nil
  j.rest = game.tick + (j.fails >= 4 and 36000 or 600)
end
-- The gun that was in hand comes back afterwards. Nothing is loaded that was not paid for.
local function arm(h, A, j)
  local guns, ammo = h.c.get_inventory(defines.inventory.character_guns), h.c.get_inventory(defines.inventory.character_ammo)
  for i = 1, #guns do
    if not guns[i].valid_for_read and not ammo[i].valid_for_read then
      if A.give(h, GUN, 1) == 0 then return end
      guns[i].set_stack{name = GUN, count = 1}
      A.give(h, ROCKET, 1)
      ammo[i].set_stack{name = ROCKET, count = 1}
      j.slot, j.was = i, h.c.selected_gun_index
      h.c.selected_gun_index = i
      return true
    end
  end
end
local function disarm(h, j)
  local c = h.c
  c.shooting_state = {state = defines.shooting.not_shooting, position = c.position}
  for _, kind in ipairs{"character_guns", "character_ammo"} do
    local q = c.get_inventory(defines.inventory[kind])[j.slot]
    if q.valid_for_read then local k = c.insert{name = q.name, count = q.count}; if k >= q.count then q.clear() end end
  end
  c.selected_gun_index, j.slot, j.was = j.was or 1, nil, nil
end

local STEP = {}
function STEP.find(st, h, A, j)
  local now, c = game.tick, h.c
  if now < (j.rest or 0) or now % 60 ~= 0 then return false end
  local x, q = C.choose(st, j, c.position)
  if not x then
    if j.look < 1500 then
      j.look = j.look + 200
      E.surface().request_to_generate_chunks(c.position, math.ceil(j.look / 32))
      j.rest = now + 1200
    else j.bad, j.rest, j.why = {}, now + 72000, "no reachable spawner"; say(j, "find", {why = j.why}) end
    return false
  end
  j.x, j.y, j.e, j.at = x.position.x, x.position.y, x, {q.x, q.y}
  say(j, "kit", {away = floor(dist(c.position, j.x, j.y))})
  return true
end
-- (Nothing of it before the rocket is there. For as long as he waited for these three things the whole game ran at a tenth of its pace, 160 seconds for 18,000 ticks and not 15, in every game: from the day a nest
-- was chosen to the day it was his, and again from 3.0 million ticks on.)
local function made(st, h, A)
  local b = st.biolabs
  if not b or b.rockets == nil then return true end
  return (b.rockets > 0 or A.count(h, ROCKET) > 0) and ((b.bioflux or 0) + A.count(h, FLUX) >= 40) and ((b.launchers or 1) > 0 or A.count(h, GUN) > 0)
end
function STEP.kit(st, h, A, j)
  j.ready = made(st, h, A)
  if not j.ready then
    if j.lack ~= ROCKET then j.lack = ROCKET; E.log{event = "capture", step = "lacks", what = ROCKET} end
    return false
  end
  C.unbelt(h)
  local ok, lack = fetch(st, h, A, {[GUN] = 1, [ROCKET] = 1, [FLUX] = 40})
  if ok then say(j, "walk"); return true end
  -- (for the log: what he waits for)
  if lack and lack ~= "nothing yet" and lack ~= j.lack then j.lack = lack; E.log{event = "capture", step = "lacks", what = lack} end
  return lack == nil
end
function STEP.walk(st, h, A, j)
  if not live(j.e) or game.tick - j.t > WALK then return drop(st, h, A, j, "gone or too far") end
  local there = reach(st, h, A, j, j.at[1], j.at[2], 2.5)
  if there == nil then return drop(st, h, A, j, "no way there") end
  if there then
    C.unbelt(h)
    if dist(h.c.position, j.x, j.y) > 35.5 or not arm(h, A, j) then return drop(st, h, A, j, "cannot aim") end
    say(j, "shoot")
  end
  return true
end
function STEP.shoot(st, h, A, j)
  local c = h.c
  local ammo = c.get_inventory(defines.inventory.character_ammo)[j.slot]
  if not ammo.valid_for_read then
    disarm(h, j); j.shots = (j.shots or 0) + 1
    say(j, "wait"); return true
  end
  if not live(j.e) or game.tick - j.t > SHOT then disarm(h, j); return drop(st, h, A, j, "no shot") end
  c.selected = j.e
  if c.selected ~= j.e then c.update_selected_entity(j.e.position) end
  if c.selected == j.e then c.shooting_state = {state = defines.shooting.shooting_selected, position = j.e.position} end
  return true
end
function STEP.wait(st, h, A, j)
  if game.tick % 30 ~= 0 then return true end
  local e = E.surface().find_entity(NEST, {j.x, j.y})
  if e and e.force == E.force() then
    j.e, h.captured = e, true
    h._tv = (h._tv or 0) + 1          -- (H.triggers: the engine credits a player's capture; a character has none)
    say(j, "feed", {shots = j.shots}); return true
  end
  if game.tick - j.t > HOLD then drop(st, h, A, j, "not captured"); return false end
  return true
end
-- A hungry nest dies in 350 seconds, so the first meal is part of the capture.
function STEP.feed(st, h, A, j)
  if not live(j.e) then return drop(st, h, A, j, "lost the nest") end
  local there = reach(st, h, A, j, j.x, j.y, 7)
  if there == nil then return drop(st, h, A, j, "no way to the nest") end
  if not there then return true end
  local n = min(100 - j.e.get_fuel_inventory().get_item_count(FLUX), A.count(h, FLUX))
  if n > 0 then local k = j.e.get_fuel_inventory().insert{name = FLUX, count = n}; if k > 0 then A.give(h, FLUX, k) end end
  j.fed = game.tick
  j.food = j.e.get_fuel_inventory().get_item_count(FLUX)
  say(j, "captive", {food = j.food}); return false
end
-- Everything is at home by itself. Called out again for food, or when the labs' other parts lie ready.
function STEP.captive(st, h, A, j)
  -- (Once every lab stands nobody wants its eggs, and nobody feeds it. Another one was looked for all the same.)
  if not live(j.e) and not j.keep and not j.eggs then return false end
  if not live(j.e) then j.fails = 0; j.bad = {}; return drop(st, h, A, j, "went wild") end
  if j.eggs and j.eggs > 0 then
    local ok, lack = fetch(st, h, A, {[FLUX] = j.food_spare and min(40, j.food_spare) or 0})
    if ok or lack then say(j, "fetch", {eggs = j.eggs}) end
    return true
  end
  if j.keep and game.tick - j.fed > 3600 * max(1, j.food - 15) then
    local ok, lack = fetch(st, h, A, {[FLUX] = 60})
    if ok then say(j, "feed"); return true end
    return lack == nil
  end
  return false
end
function STEP.fetch(st, h, A, j)
  if not live(j.e) then return drop(st, h, A, j, "went wild") end
  -- (the labs take an order back when their last egg is out or their parts are gone, also while he is on the way: one game ended there, at 3,051,883)
  if not j.eggs then
    if h.goal then A.halt(h); h.goal = nil end
    say(j, "captive", {why = "nobody wants them"}); return false
  end
  local there = reach(st, h, A, j, j.x, j.y, 7)
  if there == nil then return drop(st, h, A, j, "no way to the nest") end
  if not there then return true end
  local n = min(40, A.count(h, FLUX), 100 - j.e.get_fuel_inventory().get_item_count(FLUX))
  if n > 0 then local k = j.e.get_fuel_inventory().insert{name = FLUX, count = n}; if k > 0 then A.give(h, FLUX, k); j.fed, j.food = game.tick, j.e.get_fuel_inventory().get_item_count(FLUX) end end
  local out, want = j.e.get_output_inventory(), j.eggs - A.count(h, EGG)
  local k = want > 0 and min(want, out.get_item_count(EGG)) or 0
  if k > 0 then k = h.c.insert{name = EGG, count = k}; if k > 0 then out.remove{name = EGG, count = k} end end
  if A.count(h, EGG) >= j.eggs or game.tick - j.t > WALK then
    j.took, j.eggs_t, j.eggs = A.count(h, EGG), game.tick, nil
    say(j, "captive", {took = j.took}); return false
  end
  return true
end

-- What the engineer keeps in the bag for it. (Whatever nobody needs goes into the next chest in passing: launcher and rocket were put down again as often as they were picked up.)
function C.keeps(st)
  local j = st.capture
  if not j or j.step == "find" or j.step == "captive" and not j.eggs then return {} end
  if j.step == "captive" or j.step == "fetch" or j.step == "feed" then return {[FLUX] = 60} end
  if j.step == "kit" and j.ready == false then return {} end
  return {[GUN] = 1, [ROCKET] = 1, [FLUX] = 40}
end

-- True while the errand has the engineer. `A` is what hand.lua lends: walking, pockets and chests.
function C.tick(st, h, A)
  local j = st.capture
  if not j or not live(h.c) then return false end
  if h.c ~= j.c then       -- killed on the way: the next one starts from the shelf
    if j.c and j.step ~= "captive" and j.step ~= "find" then j.slot = nil; drop(st, h, A, j, "killed") end
    j.c = h.c
  end
  -- hurt: nothing here is worth the engineer
  if j.step ~= "captive" and j.step ~= "find" and h.c.health and j.hp and h.c.health < j.hp - 40 then
    if j.slot then disarm(h, j) end
    drop(st, h, A, j, "attacked"); h.flee = true
  end
  j.hp = h.c.health
  return STEP[j.step](st, h, A, j) and true or false
end
-- Minutes of food left in the nest, one piece a minute. nil before the first meal.
function C.fuel(st) local j = st.capture; return j and j.fed and max(0, (j.food or 100) - (game.tick - j.fed) / 3600) end
function C.start(st) if not st.capture then st.capture = {step = "find", look = 700, bad = {}, t = game.tick} end end
function C.tame(st) local j = st.capture; return j and live(j.e) and j.e.name == NEST or false end
return C
