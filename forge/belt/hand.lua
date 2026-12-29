-- Path: forge/belt/hand.lua | Purpose: The engineer: a character that walks, mines, crafts, fuels, carries and builds, as a player would.
--
-- A new game has no robots. The director still lays out blueprints, marks and orders; one engineer carries them out with the game's own
-- means: real walking on real paths, hand crafting and mining at their real speed, ten tiles of reach, eighty slots, and items that
-- come out of its own pockets. Each decision goes to the place with the most work for the time it takes to get there, and whatever
-- lies within reach on the way is done in passing.
local E = require("engine")
local MRP = require("mrp")
local K = require("tech")
local Camp = require("camp")
local Capture = require("capture")
local H = {}
local floor, abs, max, min, ceil, huge = math.floor, math.abs, math.max, math.min, math.ceil, math.huge
local CHEST, FUEL = defines.inventory.chest, defines.inventory.fuel
local STEP = 0.15                 -- tiles a tick, the game's own running speed
-- (With five, stompers trampled them and the engineer three and four times in two games of six, a supply flight each time, and both came home from Gleba 200,000 ticks and more after the others.)
local GUNS = 8                    -- turrets for a nest
local REACH = 9.4                 -- the game allows ten to the edge of a thing

function H.recipes(st) return MRP.recipes(st) end
function H.on(st) return st.hand and st.hand.c and st.hand.c.valid or false end
function H.start(st, x, y)
  local s = E.surface()
  local c = s.create_entity{name = "character", position = s.find_non_colliding_position("character", {x, y}, 40, 0.5), force = E.force()}
  for n, q in pairs(st.cfg.scratch.items) do c.insert{name = n, count = q} end
  st.hand = {c = c, burn = {}, out = {}, need = {}, todo = {}, jobs = {}, cool = 0, stats = {walked = 0, built = 0, mined = 0, squeezed = 0}}
end

---------------------------------------------------------------- what lies where
local function alive(q)
  local e = q.ent
  if e.dead then return nil end
  if not (e.e and e.e.valid) then e.e = E.surface().find_entity(e.n, {e.x, e.y}) end
  return e.e
end
local function slots(h) return h.c.get_main_inventory().count_empty_stacks() end
local PAD_INV, CORPSE_INV = defines.inventory.cargo_landing_pad_main, defines.inventory.character_corpse
local function bag(q, x)
  if q.twin then return x.get_fuel_inventory() end
  if q.furnace then return x.get_output_inventory() end
  if q._bag_e ~= x then
    q._bag_e = x
    local t = x.type
    q._bag_i = t == "cargo-landing-pad" and PAD_INV or t == "character-corpse" and CORPSE_INV or CHEST
  end
  return x.get_inventory(q._bag_i)
end
-- Every item the engineer holds or can fetch.
function H.stock(st)
  local o, h, kept = {}, st.hand, {}
  h.kept = kept
  local function add(inv, keep)
    for _, i in pairs(inv.get_contents()) do
      local n, cnt = i.name, i.count
      o[n] = (o[n] or 0) + cnt
      if keep then kept[n] = (kept[n] or 0) + cnt end
    end
  end
  if not h.away and h.c.valid then add(h.c.get_main_inventory(), false) end
  for _, q in ipairs(h.out) do local x = alive(q); if x then
    if q.twin then o.coal = (o.coal or 0) + max(0, x.get_fuel_inventory().get_item_count("coal") - 6)
    else add(bag(q, x), q.store) end
  end end
  return o
end
-- A finished piece hands its machines over: what burns fuel, and what gives something to fetch.
function H.adopt(st, u)
  local h = st.hand
  for _, e in pairs(u.ents) do
    local x = e.e
    if x and x.valid and not u.swap then
      local role = e.want or e.n
      if x.type == "mining-drill" and x.burner or x.type == "furnace" and x.burner or x.type == "boiler" then h.burn[#h.burn + 1] = {ent = e, x = e.x, y = e.y, boiler = x.type == "boiler", unit = u.id, yields = u.yields, pit = e.pit} end
      if x.type == "furnace" and (u.kind == "cell" or u.kind == "smithy") then h.out[#h.out + 1] = {ent = e, x = e.x, y = e.y, furnace = true} end
      if (x.type == "container" or x.type == "logistic-container") and role ~= "requester-chest" and not e.bunker and not (e.role and (e.role == "packs" or e.role:find("^hamper"))) then h.out[#h.out + 1] = {ent = e, x = e.x, y = e.y, store = e.store, camp = e.camp} end
      if u.kind == "smithy" then h.smith = h.smith or {}; h.smith[#h.smith + 1] = {ent = e, x = e.x, y = e.y} end
      if e.pit then h.pits = (h.pits or 0) + 1 end
      if e.twin then h.out[#h.out + 1] = {ent = e, x = e.x, y = e.y, twin = true} end
      if e.bunker then h.bunker = h.bunker or {}; h.bunker[#h.bunker + 1] = {ent = e, x = e.x, y = e.y} end
    end
  end
end

---------------------------------------------------------------- walking
local function away(c, x, y) return ((c.position.x - x) ^ 2 + (c.position.y - y) ^ 2) ^ 0.5 end
local function halt(h) h.path = nil; h.c.walking_state = {walking = false, direction = 0} end
-- The game's pathfinder gets slow over long distances, so far places are reached in legs of sixty tiles.
local LEG = 60
local function ask(st, h)
  local p = prototypes.entity.character
  local f, c = h.final, h.c.position
  if f then
    local d = ((f.x - c.x) ^ 2 + (f.y - c.y) ^ 2) ^ 0.5
    if d > LEG + 20 then
      local k = LEG / d
      local q = E.surface().find_non_colliding_position("character", {c.x + (f.x - c.x) * k, c.y + (f.y - c.y) * k}, 15, 1)
      h.goal = q and {x = q.x, y = q.y, r = 5, leg = true} or {x = f.x, y = f.y, r = f.r}
    else h.goal = {x = f.x, y = f.y, r = f.r} end
  end
  -- nothing in the way: straight there
  local s, d = E.surface(), away(h.c, h.goal.x, h.goal.y) - h.goal.r + 0.5
  local n, clear = ceil(d / 0.6), d > 0
  if clear then
    local ux, uy = (h.goal.x - c.x) / away(h.c, h.goal.x, h.goal.y), (h.goal.y - c.y) / away(h.c, h.goal.x, h.goal.y)
    for i = 1, n do
      local k = min(d, 0.6 * i)
      if s.entity_prototype_collides("character", {c.x + ux * k, c.y + uy * k}, false) then clear = false; break end
    end
    if clear and h.tries == 0 then
      h.path, h.leg, h.asked = {{c.x + ux * d, c.y + uy * d}}, 1, nil
      h.mark = {c.x, c.y, game.tick}
      return
    end
  end
  h.asked = E.surface().request_path{bounding_box = p.collision_box, collision_mask = p.collision_mask, start = h.c.position, goal = {h.goal.x, h.goal.y}, force = E.force(),
    radius = h.goal.r, entity_to_ignore = h.c, pathfind_flags = {cache = false}}
  h.ask_t = game.tick
end
local function go(st, h, x, y, r) h.final = {x = x, y = y, r = r}; h.goal = h.final; h.path, h.tries, h.last = nil, 0, nil; ask(st, h) end
function H.path_done(st, e)
  local h = st.hand
  if not h or h.away or e.id ~= h.asked then return end
  h.asked = nil
  if e.path then
    h.path, h.leg = {}, 1
    for i, q in ipairs(e.path) do h.path[i] = {q.position.x, q.position.y} end
    h.mark = {h.c.position.x, h.c.position.y, game.tick}
  elseif h.goal then h.lost = true end
end
-- Boxed in, or no way there: after the time the walk would have taken the engineer turns up at the goal. Rare, and counted.
local function squeeze(st, h, x, y)
  -- the same goal over and over: the last step does not work out (a ledge of rock in the lava). Straight to it then, and if that is no better either,
  -- something else for a while
  local f = h.final
  if f then
    local k = floor(f.x) .. "," .. floor(f.y)
    if h.slip and h.slip.k == k and game.tick - h.slip.t < 3600 then h.slip.n = h.slip.n + 1; h.slip.t = game.tick else h.slip = {k = k, n = 1, t = game.tick} end
    if h.slip.n >= 3 then x, y = f.x, f.y end
    if h.slip.n >= 5 then
      for _, q in ipairs(h.todo) do if abs(q.x - f.x) < 12 and abs(q.y - f.y) < 12 then if q.e then q.e.skip = game.tick + 7200 else q.skip = game.tick + 7200 end end end
      E.log{event = "gave_up", at = {floor(f.x), floor(f.y)}, doing = h.doing}
      h.path, h.lost, h.tries, h.goal, h.slip = nil, nil, 0, nil, nil
      h.c.walking_state = {walking = false, direction = 0}
      return
    end
  end
  local p = E.surface().find_non_colliding_position("character", {x, y}, 12, 0.5)
  if p then
    E.log{event = "squeeze", from = {floor(h.c.position.x), floor(h.c.position.y)}, to = {floor(p.x), floor(p.y)}, goal = h.final and {floor(h.final.x), floor(h.final.y)}, doing = h.doing}
    h.cool = game.tick + ceil(away(h.c, p.x, p.y) / (h.c.character_running_speed or STEP))
    h.c.teleport(p); h.stats.squeezed = h.stats.squeezed + 1
  end
  h.path, h.lost, h.tries = nil, nil, 0
  h.goal = h.goal and h.goal.leg and h.final or nil
end
local DIR8 = {[0] = 4, 6, 8, 10, 12, 14, 0, 2}
local WALK_STATE = {}
for _, d in pairs(DIR8) do WALK_STATE[d] = {walking = true, direction = d} end
local HALT_STATE = {walking = false, direction = 0}
-- One step. Returns true when the goal is within its radius.
local function walk(st, h, cx, cy)
  local c, g = h.c, h.goal
  if not cx then local pos = c.position; cx, cy = pos.x, pos.y end
  local gx, gy = g.x, g.y
  if ((cx - gx) ^ 2 + (cy - gy) ^ 2) ^ 0.5 <= g.r then
    if g.leg then h.path = nil; ask(st, h); return end
    halt(h); h.goal = nil; return true
  end
  if h.lost then
    h.lost = nil; h.tries = h.tries + 1
    if h.tries > 2 then squeeze(st, h, gx, gy); return not h.goal end
    -- the middle of the mall is only within reach from the lanes beside it
    h.final.r = min(9.2, h.final.r + 2.2); ask(st, h); return
  end
  if not h.path then
    if not h.asked then ask(st, h) elseif game.tick - h.ask_t > 900 then h.asked = nil; h.lost = true end
    return
  end
  local wp = h.path[h.leg]
  while wp and abs(wp[1] - cx) < 0.3 and abs(wp[2] - cy) < 0.3 do h.leg = h.leg + 1; wp = h.path[h.leg] end
  if not wp then h.path = nil; if ((cx - gx) ^ 2 + (cy - gy) ^ 2) ^ 0.5 <= g.r + 1.5 then if g.leg then ask(st, h); return end halt(h); h.goal = nil; return true end ask(st, h); h.tries = h.tries + 1; if h.tries > 4 then squeeze(st, h, gx, gy) end return end
  local dx, dy = wp[1] - cx, wp[2] - cy
  local d
  if abs(dx) < 0.12 then d = dy > 0 and 8 or 0 elseif abs(dy) < 0.12 then d = dx > 0 and 4 or 12
  else d = DIR8[floor(math.atan2(dy, dx) / (math.pi / 4) + 0.5) % 8] end
  c.walking_state = WALK_STATE[d]
  h.stats.walked = h.stats.walked + (c.character_running_speed or STEP)
  local mark = h.mark
  if game.tick - mark[3] >= 45 then
    if abs(cx - mark[1]) + abs(cy - mark[2]) < 0.8 then
      h.tries = h.tries + 1; h.path = nil
      if h.tries > 3 then squeeze(st, h, wp[1], wp[2]); if h.slip then h.goal = g end end
      if h.goal then ask(st, h) end
    end
    mark[1], mark[2], mark[3] = cx, cy, game.tick
  end
end

---------------------------------------------------------------- plan: what is needed, by whom
local SMELT = {{gives = "iron-plate", takes = "iron-ore", n = 1, early = true}, {gives = "steel-plate", takes = "iron-plate", n = 5}, {gives = "stone-brick", takes = "stone", n = 2}}
-- Items that belong strictly to space platforms / interplanetary logistics; the engineer never hoards, pre-loads, or hand-crafts them on Nauvis.
local SPACE_ITEM = {
  ["space-platform-starter-pack"] = true, ["space-platform-foundation"] = true, thruster = true,
  ["asteroid-collector"] = true, crusher = true, ["cargo-bay"] = true,
  ["space-science-pack"] = true, ["metallurgic-science-pack"] = true, ["agricultural-science-pack"] = true,
  ["electromagnetic-science-pack"] = true, ["cryogenic-science-pack"] = true, ["promethium-science-pack"] = true,
  ["carbonic-asteroid-chunk"] = true, ["metallic-asteroid-chunk"] = true, ["oxide-asteroid-chunk"] = true,
  ice = true, carbon = true,
}
local CARRY = {["iron-plate"] = 300, ["copper-plate"] = 200, ["steel-plate"] = 150, ["stone-brick"] = 100,
  ["transport-belt"] = 400, ["iron-gear-wheel"] = 200, ["electronic-circuit"] = 200}
local BUILD_KIT = {
  ["transport-belt"] = 500, ["underground-belt"] = 50, splitter = 20,
  inserter = 50, ["fast-inserter"] = 80, ["long-handed-inserter"] = 30,
  ["medium-electric-pole"] = 80, ["big-electric-pole"] = 25,
  pipe = 50, ["pipe-to-ground"] = 20,
  ["electric-mining-drill"] = 30, ["assembling-machine-2"] = 30, ["steel-furnace"] = 30, ["electric-furnace"] = 20,
}
local CREW_CARRY = {["iron-plate"] = 100, ["copper-plate"] = 100, ["steel-plate"] = 50, ["transport-belt"] = 200, ["iron-gear-wheel"] = 100, ["electronic-circuit"] = 100}
-- Real crafted engineer mobility kit (exact 5x5 modular-armor grid: 1x 2x4 exo + 2x 1x2 battery + 13x 1x1 solar = 25 cells, 390kW >= 200kW exo).
local GEAR_SPEC = {
  {"modular-armor", 1},
  {"exoskeleton-equipment", 1},
  {"battery-equipment", 2},
  {"solar-panel-equipment", 13},
}
local GEAR_SET = {}
for _, g in ipairs(GEAR_SPEC) do GEAR_SET[g[1]] = g[2] end
local function gear_missing(h)
  local ainv = h.c.get_inventory(defines.inventory.character_armor)
  local armor = ainv and ainv[1]
  local worn = armor and armor.valid_for_read and armor.name == "modular-armor"
  local have_grid = {}
  if worn and armor.grid then
    for _, eq in pairs(armor.grid.equipment) do
      have_grid[eq.name] = (have_grid[eq.name] or 0) + 1
    end
  end
  local miss = {}
  if not worn then miss["modular-armor"] = 1 end
  for i = 2, #GEAR_SPEC do
    local n, want_n = GEAR_SPEC[i][1], GEAR_SPEC[i][2]
    local rem = want_n - (have_grid[n] or 0)
    if rem > 0 then miss[n] = rem end
  end
  return miss, worn, armor
end
-- Where each piece goes in the five by five cells of the armor: the exoskeleton in the corner, the batteries beside it, panels on every cell left over.
-- (`put` without a place takes the first free cells. Nine panels that came before the exoskeleton left no room for it, and it was carried about in the bag for five hundred
-- thousand ticks.)
local GEAR_AT = {["exoskeleton-equipment"] = {{0, 0}}, ["battery-equipment"] = {{2, 0}, {3, 0}}, ["solar-panel-equipment"] = {}}
for y = 0, 4 do for x = 0, 4 do
  if not (x < 2 and y < 4) and not ((x == 2 or x == 3) and y < 2) then table.insert(GEAR_AT["solar-panel-equipment"], {x, y}) end
end end
local GEAR_SIZE = {["exoskeleton-equipment"] = {2, 4}, ["battery-equipment"] = {1, 2}, ["solar-panel-equipment"] = {1, 1}}
-- One piece into its place. What lies in the way of a bigger one goes back into the bag and finds another cell later.
local function fit_gear(grid, main, n)
  for _, at in ipairs(GEAR_AT[n]) do
    local now = grid.get(at)
    if not (now and now.name == n) then
      local w, room = GEAR_SIZE[n], true
      for dx = 0, w[1] - 1 do for dy = 0, w[2] - 1 do
        local x = grid.get{at[1] + dx, at[2] + dy}
        if x and (x.name ~= "solar-panel-equipment" or n == "solar-panel-equipment") then room = false
        elseif x and main.can_insert{name = x.name, count = 1} then local m = x.name; grid.take{equipment = x}; main.insert{name = m, count = 1}
        elseif x then room = false end
      end end
      if room and grid.put{name = n, position = at} then return true end
    end
  end
  return grid.put{name = n} ~= nil
end
-- Puts on what the bag holds of the armor and its equipment. What is worn counts, not what was worn once: armor can be lost with its owner.
local function equip_gear(st, h)
  if st.outpost or not (h.c and h.c.valid) then return end
  local miss, worn, armor = gear_missing(h)
  local main = h.c.get_main_inventory()
  if next(miss) and not worn and main.get_item_count("modular-armor") > 0 then
    local ainv = h.c.get_inventory(defines.inventory.character_armor)
    if ainv and ainv.insert{name = "modular-armor", count = 1} > 0 then
      h.c.remove_item{name = "modular-armor", count = 1}
      miss, worn, armor = gear_missing(h)
    end
  end
  if next(miss) and worn and armor.grid then
    for i = 2, #GEAR_SPEC do
      local n = GEAR_SPEC[i][1]
      for _ = 1, miss[n] or 0 do
        if main.get_item_count(n) == 0 or not fit_gear(armor.grid, main, n) then break end
        h.c.remove_item{name = n, count = 1}
      end
    end
    miss = gear_missing(h)
  end
  local full = not next(miss)
  if full and not h.geared then
    h.gear_want = nil
    E.log{event = "gear", armor = "modular-armor", speed = floor((h.c.character_running_speed or STEP) * 1000) / 1000}
  end
  h.geared = full or nil
end
-- The same person in another body (`step_out`, expedition.lua): what is worn comes along with all that is in it.
function H.dress(old, new)
  local a, b = old.get_inventory(defines.inventory.character_armor), new.get_inventory(defines.inventory.character_armor)
  if a and b and a[1].valid_for_read then b[1].swap_stack(a[1]) end
end
H.equip = equip_gear
-- Phase-aware smart carry target: what the engineer should keep in pockets (and how much) given current tech & base stage.
local function carry_cap(st, h, n)
  if SPACE_ITEM[n] then return 0 end
  local early = not (st.tapped and st.tapped["iron-plate"])
  if n == "coal" then local lc = h.low_cnt or 0; return early and 200 or lc > 0 and min(200, max(30, lc * 6)) or 0 end
  if n == "wood" or n == "small-electric-pole" then return K.locked("medium-electric-pole") and 50 or 0 end
  if n == "assembling-machine-1" then return K.locked("assembling-machine-2") and 15 or 0 end
  if n == "stone" then return early and 100 or h.melt and 50 or 0 end
  if n == "iron-ore" or n == "copper-ore" then return (h.melt or early) and 50 or 0 end
  if early then
    if n == "iron-plate" then return 400 end
    if n == "copper-plate" then return 300 end
  end
  if st.crew_up then return (not h.geared and GEAR_SET[n]) or CREW_CARRY[n] or 0 end
  if BUILD_KIT[n] then return (st.ring and st.ring.on) and not K.locked(n) and BUILD_KIT[n] or 0 end
  return CARRY[n] or 0
end
-- What is worth taking along in passing. Phase-aware and excludes all space items. What store chests hold counts too.
local function spare(st, h, n, mine)
  local cap = carry_cap(st, h, n)
  return cap > 0 and max(0, cap - mine - (h.kept and h.kept[n] or 0)) or 0
end
-- Raw parts missing for `q` of an item, given what is in the pockets (`have` is used up on the way).
local function explode(st, rec, item, q, have, raw, depth)
  local a = min(have[item] or 0, q)
  if a > 0 then have[item] = have[item] - a; q = q - a end
  if q <= 0 then return end
  local r = rec[item]
  if not r or depth > 10 then raw[item] = (raw[item] or 0) + q; return end
  local n = ceil(q / r.y)
  for g, amt in pairs(r.i) do explode(st, rec, g, amt * n, have, raw, depth + 1) end
end
-- What a fire is worth. Coal drills keep all the others going; a furnace whose plates lie about by the hundred can stay cold: walking from fire to fire took
-- a third of the engineer's time.
-- Furnaces with a coal belt look after themselves, but somebody has to light them: ore that came first lies on both lanes and keeps the coal out until it is burnt away.
local function lit(st, q)
  if q._lit then return true end
  local key = q._skey
  if key == nil then
    local u = q.unit and st.units[q.unit]
    key = not q.boiler and not q.yields and u and u.kind:match("^(.*)%-smelt$") or false
    q._skey = key
  end
  if not key or not st.fire then return false end
  st.lit = st.lit or {}
  if not st.lit[key] then
    for _, c in ipairs(st.fire.chain) do
      for i = c.from, c.to do if not st.units[i].done then return false end end
      if c.key == key then st.lit[key] = true; break end
    end
  end
  if st.lit[key] then q._lit = true; return true end
  return false
end
-- The boilers everything electric hangs from until coal comes by belt.
local function hearth(st, q) local u = q.boiler and q.unit and st.units[q.unit]; return u and u.kind == "plant" or false end
local function fire(st, h, q, f)
  -- (boilers on solid fuel are an extra, and wait until there is some to spare: twenty pieces of coal last one of them for three quarters of a minute, and
  -- carrying those to thirty of them took up to a fifth of the engineer's day)
  if q.boiler and q.unit and st.units[q.unit].kind == "burn" then return 0 end
  if q.pit then return 4 end
  if lit(st, q) then return f == 0 and 1 or 0 end
  local n = q.yields
  if not n then return 1 end
  local have, need = st.stock_seen and st.stock_seen[n] or 0, h.need and h.need[n] or 0
  return have > 300 and have > 1.5 * need and 0 or need > have and 3 or 1
end
-- What `q` more of an item take. Those already in the pockets are spoken for: counting them kept one last furnace waiting for a stone for half an hour.
local function parts(st, rec, item, q, have, raw)
  local r = rec[item]
  if not r then raw[item] = (raw[item] or 0) + q; return end
  local n = ceil(q / r.y)
  for g, amt in pairs(r.i) do explode(st, rec, g, amt * n, have, raw, 1) end
end
-- The rocket silo in the mall: everything after it waits for this one machine. (One stood there for a hundred thousand ticks for want of twenty-five pipes, with a
-- hundred of them in a chest next to it: such a handful never was worth the walk.)
-- The first roboport was no better off: thirty gears short for a hundred thousand ticks, with twenty-one robots in the engineer's pockets. So the same goes for robots
-- and their ports until the first crew flies.
local WINGS = {["flying-robot-frame"] = true, ["construction-robot"] = true, roboport = true}
local function silo_job(p)
  local st = storage.F
  local plain = p.req and p.req.valid and p.req.type ~= "logistic-container"
  for i = 1, 2 do local j = p[i] and p[i].job; if j and (j.item == "rocket-silo" or plain and j.item == "space-platform-starter-pack" or st.hand.port and not st.crew_up and WINGS[j.item]) then return j end end
end
function H.plan(st)
  local h, s = st.hand, E.surface()
  local pocket = {}
  for _, i in pairs(h.c.get_main_inventory().get_contents()) do pocket[i.name] = i.count end
  h.pocket = pocket
  local need, todo, free_map, hot_map = {}, {}, {}, {}
  local function want(n, q) need[n] = (need[n] or 0) + q end
  -- the list of what is to be done is long and changes little: most passes only cross off
  local sig = #st.active .. ":" .. (st.active[#st.active] or 0)
  h.pass = (h.pass or 0) + 1
  local same = sig == h.sig and h.pass % 6 ~= 0
  h.sig = sig
  if same and h._td_clean == (h._td_dirty or 0) and h._td_need then
    todo = h.todo
    for k, v in pairs(h._td_need) do need[k] = v end
    for k, v in pairs(h._td_free) do free_map[k] = v end
    for k, v in pairs(h._td_hot) do hot_map[k] = v end
  elseif same then
    local old_todo = h.todo
    for i = 1, #old_todo do
      local q = old_todo[i]
      if not q.gone then
        todo[#todo + 1] = q
        local qi = q.item
        if qi then
          local qt = q.t
          want(qi, qt == "mods" and q.q.slots or qt == "load" and q.l.q or 1)
          if q.hot then hot_map[qi] = (q.rocket or hot_map[qi] == 2) and 2 or 1 end
        end
        if q.t == "load" and q.l.free then local ln = q.l.n; free_map[ln] = (free_map[ln] or 0) + q.l.q end
      end
    end
    local cn, cf, ch = {}, {}, {}
    for k, v in pairs(need) do cn[k] = v end
    for k, v in pairs(free_map) do cf[k] = v end
    for k, v in pairs(hot_map) do ch[k] = v end
    h._td_need, h._td_free, h._td_hot, h._td_clean = cn, cf, ch, (h._td_dirty or 0)
  else
    local camp = st.camp
    local camp_up = camp and camp.step == "up"
    local camp_x, camp_y, camp_has = camp_up and camp.x, camp_up and camp.y, camp_up and camp.has
    local tick = game.tick
    local units = st.units
    for k, id in ipairs(st.active) do
      local u, n0 = units[id], #todo
      if u.remove then for _, e in pairs(u.remove) do local x = s.find_entity(e.n, {e.x, e.y}); if x then todo[#todo + 1] = {t = "mine", e = e, x = e.x, y = e.y, k = k} end end end
      if u.mods then
        for _, q in ipairs(u.mods) do
          local m = q.m
          if not (m and m.valid) then m = s.find_entity(q.n, {q.x, q.y}); q.m = m end
          local lack = m and q.slots - E.fitted(m.get_module_inventory(), u.item) or 0
          if lack > 0 then todo[#todo + 1] = {t = "mods", q = q, item = u.item, x = q.x, y = q.y, k = k}; want(u.item, lack) end
        end
      end
      if u.tiles and not u.remote then for _, q in ipairs(u.tiles) do if E.needs_tile(s, q) then todo[#todo + 1] = {t = "tile", item = u.tile, q = q, x = q[1] + 0.5, y = q[2] + 0.5, k = k}; want(u.tile, 1) end end end
      if u.loads then for _, l in ipairs(u.loads) do if l.q > 0 then
        todo[#todo + 1] = {t = "load", l = l, item = l.n, x = l.x, y = l.y, k = 1}; want(l.n, l.q)
        if l.free then free_map[l.n] = (free_map[l.n] or 0) + l.q end
      end end end
      if u.takes then for _, l in ipairs(u.takes) do if l.q > 0 then todo[#todo + 1] = {t = "take", l = l, x = l.x, y = l.y, k = 1} end end end
      if u.fold then for _, e in ipairs(u.fold) do if s.find_entity(e.n, {e.x, e.y}) then todo[#todo + 1] = {t = "mine", e = e, x = e.x, y = e.y, k = 1} end end end
      -- (what the robots of the camp have parts for is theirs, unless they leave it lying)
      local chk_camp = camp_up and not u.swap and tick - u.placed < 5400
      local ents = u.remote and {} or u.ents
      local etype = u.swap and "swap" or "build"
      for i = 1, #ents do
        local e = ents[i]
        if not (e.e and e.e.valid) then
          local item = e.item or e.n
          if not (chk_camp and abs(e.x - camp_x) < 53 and abs(e.y - camp_y) < 53 and (camp_has[item] or 0) > 0) then
            todo[#todo + 1] = {t = etype, e = e, item = item, x = e.x, y = e.y, k = k}
            want(item, 1)
          end
        end
      end
      -- (a camp that comes up one errand sooner has fifty robots building in the meantime, and a rocket that waits for its load keeps the next from being built)
      -- (so does all that was moved to the front of the queue because something waits for it: once marked on the ground it was one among a thousand pieces again, and the two machines
      -- for the blue chips of the silo stood sixty-seven thousand ticks after their technology, with four hundred red circuits and a thousand green ones lying ready)
      local uhot, uvital = H.urgent(u), H.vital(u, st.thin)
      local uroc = u.kind == "freight" or nil
      local upl = u.placed
      for i = n0 + 1, #todo do
        local q = todo[i]
        q.old = upl; q.hot = uhot; q.rocket = uroc; q.vital = uvital
        if uhot and q.item then hot_map[q.item] = (uroc or hot_map[q.item] == 2) and 2 or 1 end
      end
      -- (twenty robots went for a walk of half an hour in the bag, while six did all the work at home)
      -- (nor was a finished silo: it lay in the bag for up to forty thousand ticks)
      -- The first crude oil teaches how to refine it, and everything up to blue science waits for that. (The first pumpjack was ready within ten thousand ticks and then lay in the bag
      -- for forty thousand, because there was always something to build nearer by.)
      if u.kind == "jack" and K.locked("oil-refinery") then for i = n0 + 1, #todo do local q = todo[i]; q.hot = true; q.port = q.t == "build" and (pocket[q.item] or 0) > 0 and (pocket.pumpjack or 0) > 0 or nil end end
      if u.kind == "robots" or u.kind == "pad" or u.waited and not st.crew_up or st.D2 and st.D2.silo and u.kind == st.D2.silo.key then for i = n0 + 1, #todo do local q = todo[i]
        if q.t == "load" and (pocket[q.item] or 0) >= min(q.l.q, 5) or q.t == "build" and (q.item == "roboport" or q.item == "rocket-silo" or q.item == "cargo-landing-pad") and (pocket[q.item] or 0) > 0 then q.port = true end
      end end
    end
    local cn, cf, ch = {}, {}, {}
    for k, v in pairs(need) do cn[k] = v end
    for k, v in pairs(free_map) do cf[k] = v end
    for k, v in pairs(hot_map) do ch[k] = v end
    h._td_need, h._td_free, h._td_hot, h._td_clean = cn, cf, ch, (h._td_dirty or 0)
  end
  -- One manual rocket is active in each silo, and he collects for both on one walk: the mall lies up to three hundred and forty tiles away. (With one the rocket
  -- stood ready and empty for six tenths of the time.) The load records are live, so a partial delivery immediately releases exactly what went into the silo.
  local freight, laden = nil, true
  if st.silo and not st.outpost then
    for _, q in ipairs(todo) do if q.rocket and not q.gone then
      freight = freight or {}
      q.mate = freight[q.item]   -- the same thing for the other silo
      freight[q.item] = q
      if q.l.commit then want(q.item, q.l.commit - q.l.q) end
    end end
    for n, q in pairs(freight or {}) do
      local sum = 0
      while q do sum = sum + q.l.q; q = q.mate end
      if (pocket[n] or 0) < sum then laden = false end
    end
  end
  -- Stop an old errand when the order opens, or a long fetch when
  -- the last stack was picked up along the way.
  if freight and (not h.freight or laden and h.goal and h.doing ~= "rocket" and h.doing ~= "stage"
      and (H.waits(st.silo) or H.waits(H.silo_of(st, {two = true}))))
      and not h.walk_to and not h.dig then
    halt(h)
    h.goal, h.final, h.asked, h.lost, h.idle = nil, nil, nil, nil, nil
    h.doing = "freight"
  end
  h.freight = freight
  -- Cap total mall/bench demand per item so one material never eats 20+ inventory slots, and never ask for space items on Nauvis.
  local mall_want = {}
  for _, p in pairs(st.pairs) do if p.req and p.req.valid then
    local inv = p.req.get_inventory(CHEST)
    local plain_req = p.req.type ~= "logistic-container"
    p.lacks = nil
    local is_silo = not st.outpost and silo_job(p) ~= nil
    for n, q in pairs(p.want or {}) do
      local d = q - inv.get_item_count(n)
      if d > 0 then
        p.lacks = p.lacks or {}; p.lacks[n] = d
        -- Robots deliver space items to logistic requester chests; only feed a plain chest that robots cannot reach (e.g. starter pack before logistic-system)
        if st.outpost or not SPACE_ITEM[n] or plain_req then
          local cap = (is_silo and 6 or 4) * (prototypes.item[n] and prototypes.item[n].stack_size or 50)
          local cur = mall_want[n] or 0
          local add = min(d, max(0, cap - cur))
          if add > 0 then mall_want[n] = cur + add; want(n, add) end
        end
      end
    end
  end end
  -- parts for the workshop, as long as what it makes is still wanted (`on`: workshop.lua)
  local bench_want = {}
  for _, b in ipairs(st.benches or {}) do
    for _, f in ipairs(b.fill) do
      local x = alive(f)
      if b.hamper then f.keep = b.hamper.keep or 0 end
      -- (robots see to it from then on, but for ore: that lies in no chest, and somebody has to dig it)
      if x and x.name == "requester-chest" and (b.hamper or x.logistic_network and f.item ~= "iron-ore") then x = nil end
      local d = x and b.on and f.keep - x.get_item_count(f.item) or 0
      f.lack = d > 0.3 * f.keep and d or nil
      if f.lack and (st.outpost or not SPACE_ITEM[f.item]) then
        local cap = 3 * (prototypes.item[f.item] and prototypes.item[f.item].stack_size or 50)
        local cur = bench_want[f.item] or 0
        local add = min(d, max(0, cap - cur))
        if add > 0 then bench_want[f.item] = cur + add; want(f.item, add) end
      end
    end
  end
  for _, l in ipairs(st.pilot and st.pilot.labs or {}) do for n, q in pairs(st.pilot.feed or {}) do
    local x = alive({ent = l})
    if x then local d = q - x.get_inventory(defines.inventory.lab_input).get_item_count(n); if d > 0 then want(n, d) end end
  end end
  if st.capture and not st.outpost then for n, q in pairs(Capture.keeps(st)) do want(n, q) end end
  -- what the ground of another planet has to give first
  for n, q in pairs(st.wish or {}) do want(n, q) end
  if (st.wish or {})["pentapod-egg"] and not st.breeds and not (h.dig and h.dig.guns) then want("gun-turret", GUNS); want("firearm-magazine", 10 * GUNS) end
  -- coal in the pockets for a round of refuelling, bounded so coal never clogs 20+ inventory slots
  local low, burn = 0, h.burn
  for i = 1, #burn do local q = burn[i]; if not q.boiler and not (q._lit or lit(st, q)) then low = low + 1 end end
  h.low_cnt = low
  h.bin = (st.stock_seen and st.stock_seen.coal or 0) > 5 * low + 60 and 150 or 25
  -- (once no fire is fed by hand, only when it is half empty, as nobody brings any before: every piece it burnt was an errand of its own, a tenth of all walking)
  for _, b in ipairs(h.bunker or {}) do local x = alive({ent = b.ent}); if x then
    local f = x.get_inventory(CHEST).get_item_count("coal")
    if low > 0 or f < h.bin / 2 then want("coal", min(150, max(0, h.bin - f))) end
  end end
  -- (a stone furnace burns fifty pieces in half an hour: filled to the brim it is a walk saved, and walking from fire to fire took a quarter of the day)
  -- (and when coal is short some burn for long and the rest stay cold: four pieces for each of a hundred would be a day of nothing but fires)
  h.full = max(st.lab_up and 15 or 3, min(45, floor((st.stock_seen and st.stock_seen.coal or 0) / max(1, low))))
  -- (until a drill brings it, every piece of coal is two seconds of digging; once no hand-fed burners remain, don't carry coal)
  local plenty = (st.stock_seen and st.stock_seen.coal or 0) > 5 * low + 20
  if not st.outpost and low > 0 then want("coal", plenty and min(300, max(5, min(15, h.full)) * low + 5) or 3 * low + 3) end
  h.low = plenty and 0 or low
  -- (for the log: furnaces without fuel, smelter by smelter)
  if game.tick % 1800 < st.cfg.plan_every then
    h.cold = {}
    for _, q in ipairs(h.burn) do local x = not q.boiler and alive(q); if x and x.get_fuel_inventory() and x.get_fuel_inventory().get_item_count() == 0 then
      local k = q.pit and "coal drill" or q.yields and "cell" or st.units[q.unit] and st.units[q.unit].kind or "?"
      h.cold[k] = (h.cold[k] or 0) + 1
    end end
  end
  -- small poles are made of wood: a tree or two in reserve while they are the only ones
  -- (an errand to the trees brings enough for a line or two: every step before belt science stands on wooden poles)
  if K.locked("medium-electric-pole") and not K.locked("small-electric-pole") then
    local top = st.sticks and max(10, min(100, ceil(st.sticks / 2))) or st.front and 24 or 10
    h.felling = (pocket.wood or 0) < 6 or h.felling and (pocket.wood or 0) < top
    if h.felling then want("wood", top) end
  end
  -- the hands make what the first pieces in line want and no machine is on
  local rec, have, raw = MRP.recipes(st), {}, {}
  for n, q in pairs(pocket) do have[n] = q end
  -- the smithy: furnaces filled by hand with whatever the line is short of
  h.melt = nil
  if h.smith then
    local inside, busy = {}, 0
    for _, q in ipairs(h.smith) do local x = alive(q); if x then
      local inv = x.get_inventory(defines.inventory.crafter_input)
      local i = inv and inv.get_contents()[1]
      if i then inside[i.name] = (inside[i.name] or 0) + i.count; busy = busy + 1 end
    end end
    for _, m in ipairs(SMELT) do
      local r = E.force().recipes[m.gives]
      -- iron ore from the ground by hand only until electric drills are known: until then it is worth two burner drills
      local lack = r and r.enabled and not (m.early and not K.locked("electric-mining-drill")) and (st.short and st.short[m.gives] or 0) - (inside[m.takes] or 0) / m.n or 0
      if lack > 0 then
        h.melt = h.melt or {}
        local q = min(lack * m.n, 400)
        h.melt[#h.melt + 1] = {takes = m.takes, n = q}
        want(m.takes, min(q, m.early and 30 or 200))
      end
    end
  end
  h.jobs = {}
  h.first = nil
  for i, j in ipairs(st.by_hand or {}) do if i <= 8 and (st.outpost or not SPACE_ITEM[j.item]) then
    h.jobs[#h.jobs + 1] = j
    -- (far from home the parts come ready made)
    if st.outpost then for g, amt in pairs(rec[j.item] and rec[j.item].i or {[j.item] = 1}) do if not (st.wish and st.wish[g]) then want(g, amt * ceil(j.n / (rec[j.item] and rec[j.item].y or 1))) end end
    else parts(st, rec, j.item, j.n, have, raw) end
    -- what the very next piece lacks comes before anything else
    if not h.first and next(raw) then h.first = {}; for n in pairs(raw) do h.first[n] = true end end
  end end
  -- a machine waits for a part that lies nowhere and that no other machine is on: the hands make it
  if not st.outpost then
    local miss = {}
    for _, p in pairs(st.pairs) do for n, d in pairs(p.lacks or {}) do if not SPACE_ITEM[n] then miss[n] = (miss[n] or 0) + d end end end
    for n, d in pairs(miss) do
      local lack = d - (st.stock_seen and st.stock_seen[n] or 0) - (st.wip and st.wip[n] or 0)
      if lack > 0 and rec[n] and rec[n].hand and #h.jobs < 12 then
        h.jobs[#h.jobs + 1] = {item = n, n = lack}
        parts(st, rec, n, lack, have, raw)
      end
    end
  end
  for n, q in pairs(raw) do if st.outpost or not SPACE_ITEM[n] then want(n, st.outpost and q or min(q, 200)) end end
  -- Real crafted mobility gear (modular armor + exoskeleton + batteries + solar), as soon as it is known. In the order of what the mall makes it stands behind all that is
  -- in line to be built, the silo too (control.lua), so it takes parts from none of it.
  h.gear_want = nil
  if not st.outpost and not h.geared and not K.locked("exoskeleton-equipment") then
    local miss = gear_missing(h)
    if not next(miss) then
      h.geared = true
    else
      local gw = {}
      for _, g in ipairs(GEAR_SPEC) do
        local n = g[1]
        local rem = miss[n] or 0
        if rem > 0 then
          want(n, rem)
          local stock_n = st.stock_seen and st.stock_seen[n] or 0
          local need_make = rem - stock_n
          if need_make > 0 then gw[#gw + 1] = {n, need_make} end
        end
      end
      if #gw > 0 then h.gear_want = gw end
    end
  end
  -- (nobody empties the chest of the camp to fill it: from there only what is wanted somewhere else)
  h.free, h.need, h.todo, h.hot = free_map, need, todo, hot_map
  -- Lookahead shopping list: pre-load items for the next queued units at st.front when already visiting chests/mall,
  -- so one trip out builds 3-5 consecutive units on site instead of bouncing back and forth. Never includes space items.
  local ahead = {}
  if not st.outpost and not st.crew_up and st.queue then
    local front, seen_u = (st.front or 0) + 1, 0
    for i = 1, #st.queue do
      local u = st.units[st.queue[i]]
      if u and not u.done and not u.swap and (u.stage or 0) <= front and u.kind ~= "road" and u.kind ~= "cargo" and u.kind ~= "freight" then
        seen_u = seen_u + 1
        for n, q in pairs(u.bom or {}) do
          if not SPACE_ITEM[n] and not K.locked(n) then
            local ss = prototypes.item[n] and prototypes.item[n].stack_size or 50
            ahead[n] = min(min(2 * ss, 200), (ahead[n] or 0) + q)
          end
        end
        if seen_u >= 8 then break end
      end
    end
  end
  h.ahead = ahead
  if not st.outpost then for _, p in pairs(st.pairs) do local j = p.lacks and silo_job(p); if j then for n in pairs(j.i) do if p.lacks[n] then h.hot[n] = 2 end end end end end
  -- (a rocket that stands half built holds up everybody who wants to leave)
  for _, b in ipairs(st.benches or {}) do if b.silo then for _, f in ipairs(b.fill) do local x = f.lack and alive(f); if x and x.get_item_count(f.item) < f.keep / 4 then h.hot[f.item] = 2 end end end end
  for _, b in ipairs(st.benches or {}) do if not b.silo and H.wanted(st, b) then for _, f in ipairs(b.fill) do if f.lack then h.hot[f.item] = h.hot[f.item] or 1 end end end end
  -- (and a full load for the workshop is worth a walk to the far end of the bus: seven hundred bars of plastic lay ready there for eighty thousand ticks, and there was always something
  -- to do nearer by. Never for a handful, or the road would take the whole day.)
  local load = {}
  for _, b in ipairs(st.benches or {}) do if b.cap and b.on then for _, f in ipairs(b.fill) do if f.lack then load[f.item] = (load[f.item] or 0) + f.lack end end end end
  for n, q in pairs(load) do local mine = pocket[n] or 0; if q >= 300 and mine < 100 and (st.stock_seen and st.stock_seen[n] or 0) - mine >= 300 then h.hot[n] = 2 end end
  -- what has been missing for a while counts for more and more: two hundred fires always have something to say, and a full chest has to wait for ever
  h.since = h.since or {}
  for n, q in pairs(need) do h.since[n] = st.lab_up and (pocket[n] or 0) < q and (h.since[n] or game.tick) or nil end
  for n in pairs(h.since) do if not need[n] then h.since[n] = nil end end
  -- what a platform, the freighter or a machine fed by robots waits for goes where they find it
  local o = {}
  if st.robots_up and not st.outpost then
    if st.orbit and st.orbit.step == "starter" or st.ship and st.ship.step == "starter" then o["space-platform-starter-pack"] = 1 end
    if st.orbit or st.ship then o["space-platform-foundation"] = 1 end
    for n, q in pairs(st.orbit and st.orbit.step == "build" and st.orbit.want or {}) do o[n] = q end
    for _, q in ipairs(st.standing or {}) do o[q[1]] = q[2] end
  end
  for n in pairs(o) do h.hot[n] = max(h.hot[n] or 0, n == "space-platform-starter-pack" and 2 or 1) end
  h.ship = st.outpost and st.idle and pocket or next(o) and o or st.returns
  -- (far from home there is nowhere to put the rubble that comes with what is wanted)
  if st.outpost and slots(h) < 20 then for _, n in ipairs{"iron-ore", "copper-ore", "stone", "wood", "coal", "spoilage"} do
    local rest = (pocket[n] or 0) - (need[n] or 0)
    if rest > 0 then h.c.remove_item{name = n, count = rest}; h.stats.dropped = (h.stats.dropped or 0) + rest end
  end end
  -- full pockets and full chests: another one beside them
  if not st.outpost and slots(h) < 14 and (h.store_t or 0) < game.tick then
    local room = 0
    for _, q in ipairs(h.out) do if q.store then local x = alive(q); if x then room = room + x.get_inventory(CHEST).count_empty_stacks() end end end
    if room < 8 then h.store_t = game.tick + 3600; h.more = true end
    -- no room anywhere for a minute: raw stuff nobody waits for is thrown away, or the hands could never pick up what a new chest is made of
    h.full_t = room == 0 and slots(h) <= 2 and (h.full_t or game.tick) or nil
    if h.full_t and game.tick - h.full_t > 3600 then
      for _, n in ipairs{"iron-ore", "copper-ore", "stone", "wood", "coal"} do
        local rest = (pocket[n] or 0) - max(need[n] or 0, n == "coal" and 200 or 50)
        if rest > 0 then h.c.remove_item{name = n, count = rest}; h.stats.dropped = (h.stats.dropped or 0) + rest; E.log{event = "dropped", item = n, n = rest} end
      end
      h.full_t = nil
    end
  end
  -- what was taken down is forgotten, and so is a fire that an electric furnace has replaced
  if game.tick % 1800 < st.cfg.plan_every then
    for _, l in ipairs{h.burn, h.out, h.smith or {}, h.bunker or {}} do for i = #l, 1, -1 do if l[i].ent.dead then table.remove(l, i) end end end
    for i = #h.burn, 1, -1 do local x = h.burn[i].ent.e; if x and x.valid and not x.burner then table.remove(h.burn, i) end end
    h._bgrid, h._ogrid = nil, nil
  end
  -- Build 16x16 spatial index for h.todo only when todo list was rebuilt (same==true only crosses off q.gone, which work_here already skips).
  if not same or not h._tgrid then
    local tgrid = {}
    for i = 1, #todo do
      local q = todo[i]
      q._i = i
      local k = floor(q.x / 16) * 4096 + floor(q.y / 16)
      local b = tgrid[k]
      if b then b[#b + 1] = q else tgrid[k] = {q} end
    end
    h._tgrid = tgrid
  end
end

---------------------------------------------------------------- doing
local function give(h, n, q) return h.c.remove_item{name = n, count = q} end
-- what lies in the chest of a bench, nil while there is none
local function held(f) local x = alive(f); return x and x.get_item_count(f.item) or nil end
local function count(h, n) return h.c.get_main_inventory().get_item_count(n) end
local function put(h, x, n, q)
  q = min(q, count(h, n))
  if q <= 0 then return 0 end
  local d = x.insert{name = n, count = q}
  if d > 0 then give(h, n, d) end
  return d
end
-- The engineer leaves for another planet: pockets go into the chests here, the rest is left on the ground for robots. Only then do the hands stop
-- counting as part of this factory.
function H.stash(st)
  local h = st.hand
  for _, i in pairs(h.c.get_main_inventory().get_contents()) do
    -- (where robots find it: what lies in a plain chest is lost to them)
    for _, q in ipairs(h.out) do if q.store and count(h, i.name) > 0 then local x = alive(q); if x and x.type ~= "container" then put(h, x, i.name, count(h, i.name)) end end end
    local rest = count(h, i.name)
    if rest > 0 then
      E.surface().spill_item_stack{position = h.c.position, stack = {name = i.name, count = rest}, force = E.force(), allow_belts = false}
      give(h, i.name, rest)
    end
  end
end
-- A fresh pair of hands for the same person on other ground.
function H.move(h) return {c = h.c, burn = {}, out = {}, need = {}, todo = {}, jobs = {}, cool = 0, stats = h.stats, crafted = h.crafted, mined = h.mined, sites = {}} end
-- Swapped machines keep their place in every record that points at them.
function H.replaced(st, e, new)
  e.e = new
  local o = e.orig
  if o then o.n, o.x, o.y, o.e, o.up = e.n, e.x, e.y, new, nil end
  -- better than the layout asked for: nobody swaps it back
  if o and not e.want then o.fixed = true end
  if o and o.tap then st.tap_chest[o.tap] = new end
  if o and o.tapbelt then st.tap_belt[o.tapbelt] = new end
  for _, q in ipairs(st.part_chest) do if not q[2].valid and q[3] == e.x and q[4] == e.y then q[2] = new end end
  for _, p in pairs(st.pairs) do
    for i = 1, 2 do local c = p[i]
      if c and not c.m.valid and abs(c.x - e.x) < 0.6 and abs(c.y - e.y) < 0.6 then
        c.m, c.speed = new, new.crafting_speed
        if c.job then c.job.f0 = new.products_finished - (c.job.seen or 0) end
      end
      if c then for k, ins in pairs(c.ins) do if not ins.valid then c.ins[k] = E.surface().find_entities_filtered{type = "inserter", position = c.at[k], radius = 0.4, limit = 1}[1] or ins end end end
    end
    if p.req and not p.req.valid and p.rx == e.x and p.ry == e.y then p.req = new; p.sig, p.slots = nil, nil end
    if p.prov and not p.prov.valid and p.px == e.x and p.py == e.y then p.prov = new end
  end
end
local function chop(h, x) h.dig = {x = x.position.x, y = x.position.y, n = x.name, t = game.tick, from = {h.c.position.x, h.c.position.y}}; h.dig_e = x end
local function reserved(h, n)
  local q, sum = h.freight and h.freight[n], 0
  while q do sum = sum + (q.l.commit or q.l.q); q = q.mate end
  return sum
end

local ACT = {}
-- Not now: a later look, longer each time, and a word in the log about what is in the way.
local function put_off(q, why, x)
  local e = q.e
  e.fails = (e.fails or 0) + 1
  e.skip = game.tick + 300 * min(e.fails, 12)
  if e.fails == 2 or e.fails == 20 then
    local there = {}
    if x then for _, o in pairs(E.surface().find_entities_filtered{area = x}) do there[#there + 1] = o.name .. (o.type == "entity-ghost" and ":" .. o.ghost_name or "") end end
    E.log{event = "blocked", n = e.n, x = e.x, y = e.y, why = why, there = there}
  end
  return false
end
function ACT.build(st, h, q)
  local e, s = q.e, E.surface()
  if e.over then
    local old = s.find_entity(e.over.n, {e.over.x, e.over.y})
    if old then if h.c.mine_entity(old, false) then h.stats.mined = h.stats.mined + 1; h.cool = game.tick + 18 else return put_off(q, "pockets full") end return true end
  end
  local g = s.find_entities_filtered{ghost_name = e.n, position = {e.x, e.y}, radius = 0.6, limit = 1}[1]
  if not g then
    -- the blueprint is not down, or somebody stands on it
    if s.find_entity(e.n, {e.x, e.y}) then q.gone = true; h._td_dirty = (h._td_dirty or 0) + 1; return false end
    g = E.ghost(s, e)
    if not g then return put_off(q, "no blueprint", {{e.x - 1, e.y - 1}, {e.x + 1, e.y + 1}}) end
  end
  local box = g.bounding_box
  for _, o in pairs(E.litter(s, box)) do
    if h.dig then return false end
    chop(h, o); h.dig.limit = 900; return true
  end
  if h.c.position.x > box.left_top.x - 0.3 and h.c.position.x < box.right_bottom.x + 0.3 and h.c.position.y > box.left_top.y - 0.3 and h.c.position.y < box.right_bottom.y + 0.3 then
    -- the game moves a player out of the way of what is built
    g.destroy()
    -- (in a field of solar panels that closes round the engineer the nearest free spot is the very hole to fill: further and further out, then)
    local cx, cy, p = (box.left_top.x + box.right_bottom.x) / 2, (box.left_top.y + box.right_bottom.y) / 2, nil
    for _, far in ipairs{3, 6, 10, 16, 24, 40} do for a = 0, 7 do
      local q = not p and s.find_non_colliding_position("character", {cx + far * math.cos(a * math.pi / 4), cy + far * math.sin(a * math.pi / 4)}, 2, 0.5)
      if q and max(abs(q.x - cx) - (box.right_bottom.x - box.left_top.x) / 2, abs(q.y - cy) - (box.right_bottom.y - box.left_top.y) / 2) > 0.5 then p = q end
    end end
    if p then h.c.teleport(p) end
    g = E.ghost(s, e)
    if not g then return put_off(q, "stood on it", box) end
  end
  -- (arms that stand before their machine lay things down where it belongs: ice and plates kept the second science plant on Aquilo off its ground for good)
  for _, o in pairs(s.find_entities_filtered{name = "item-on-ground", area = box}) do
    local k = o.valid and o.stack
    if k and k.valid_for_read and h.c.insert{name = k.name, count = k.count} >= k.count then o.destroy() end
  end
  local _, x = g.revive{raise_revive = false}
  if not x then return put_off(q, "blocked", box) end
  give(h, q.item, 1)
  e.e, e.g, q.gone = x, nil, true
  h._td_dirty = (h._td_dirty or 0) + 1
  if e.unit and st.units[e.unit] then st.units[e.unit]._tracked = nil end
  E.stands(st, x)
  h.stats.built = h.stats.built + 1
  h.cool = game.tick + st.cfg.scratch.build
  return true
end
function ACT.swap(st, h, q)
  local e, s = q.e, E.surface()
  local old = s.find_entity(e.was, {e.x, e.y})
  if not old then return put_off(q, "nothing to upgrade", {{e.x - 1, e.y - 1}, {e.x + 1, e.y + 1}}) end
  local new = s.create_entity{name = e.n, position = {e.x, e.y}, direction = old.direction, force = E.force(), fast_replace = true, character = h.c, spill = false, type = e.io}
  if not new then return put_off(q, "no upgrade", {{e.x - 1, e.y - 1}, {e.x + 1, e.y + 1}}) end
  give(h, q.item, 1)
  q.gone = true
  h._td_dirty = (h._td_dirty or 0) + 1
  H.replaced(st, e, new)
  h.stats.built = h.stats.built + 1
  h.cool = game.tick + st.cfg.scratch.build
  return true
end
function ACT.mine(st, h, q)
  local x = E.surface().find_entity(q.e.n, {q.e.x, q.e.y})
  if not x then q.gone = true; h._td_dirty = (h._td_dirty or 0) + 1; return false end
  if slots(h) < 3 or not h.c.mine_entity(x, false) then return put_off(q, "pockets full") end
  q.gone, q.e.dead = true, true
  h._td_dirty = (h._td_dirty or 0) + 1
  h.stats.mined = h.stats.mined + 1
  h.cool = game.tick + 18
  return true
end
function ACT.mods(st, h, q)
  local m = E.surface().find_entity(q.q.n, {q.q.x, q.q.y})
  if not m then q.gone = true; h._td_dirty = (h._td_dirty or 0) + 1; return false end
  local inv = m.get_module_inventory()
  for _, g in pairs(E.surface().find_entities_filtered{name = "item-request-proxy", position = {q.x, q.y}, radius = 0.6}) do g.destroy() end
  local room = count(h, q.item) - reserved(h, q.item)
  for i = 1, #inv do if room > 0 and inv[i].valid_for_read and inv[i].name ~= q.item and h.c.insert{name = inv[i].name, count = 1} > 0 then inv[i].clear(); room = room - 1 end end
  local d = inv.insert{name = q.item, count = min(q.q.slots, count(h, q.item) - reserved(h, q.item))}
  if d > 0 then give(h, q.item, d) end
  if inv.get_item_count(q.item) >= q.q.slots then q.gone = true; h._td_dirty = (h._td_dirty or 0) + 1 end
  h.cool = game.tick + 10
  return d > 0
end

function ACT.tile(st, h, q)
  local s = E.surface()
  if E.needs_tile(s, q.q) then s.set_tiles{{name = q.item, position = {q.q[1], q.q[2]}}}; give(h, q.item, 1); h.stats.built = h.stats.built + 1 end
  for _, g in pairs(s.find_entities_filtered{type = "tile-ghost", position = {q.x, q.y}, radius = 0.4}) do g.destroy() end
  q.gone = true
  h._td_dirty = (h._td_dirty or 0) + 1
  h.cool = game.tick + st.cfg.scratch.build
  return true
end
-- Robots into a roboport, cargo into a rocket, parts into a machine.
function ACT.load(st, h, q)
  local l = q.l
  local x = l.rocket and H.silo_of(st, l) or E.surface().find_entity(l.at or "roboport", {q.x, q.y})
  if l.rocket then x = x and x.valid and x.get_inventory(defines.inventory.rocket_silo_rocket) end
  if not x then q.skip = game.tick + 300; return false end
  if l.inlet == "input" then x = x.get_inventory(defines.inventory.crafter_input)
  elseif l.inlet == "fuel" then x = x.get_fuel_inventory() end
  if not x then q.skip = game.tick + 300; return false end
  local most = l.commit or l.q
  most = min(most, count(h, l.n) - (l.rocket and (q.due or 0) or reserved(h, l.n)))
  local d = put(h, x, q.l.n, most)
  q.l.q = q.l.q - d
  if l.commit then l.commit = l.commit - d end
  if d > 0 then h._td_dirty = (h._td_dirty or 0) + 1 end
  if q.l.q <= 0 then q.gone = true; h._td_dirty = (h._td_dirty or 0) + 1 end
  h.cool = game.tick + 6
  if d == 0 then q.skip = game.tick + 300 end
  return d > 0
end
-- Robots out of a roboport, as many as there are.
function ACT.take(st, h, q)
  local l = q.l
  local x = E.surface().find_entity("roboport", {q.x, q.y})
  local inv = x and x.get_inventory(defines.inventory.roboport_robot)
  local k = inv and min(l.q, inv.get_item_count(l.n)) or 0
  if k > 0 then k = h.c.insert{name = l.n, count = k}; if k > 0 then inv.remove{name = l.n, count = k} end end
  l.q, q.gone = 0, true
  h._td_dirty = (h._td_dirty or 0) + 1
  h.cool = game.tick + 6
  return true
end
-- What a rocket waits for and no robot can see, as it lies in a plain chest of the mall. (The first starter pack lay in one for eighty thousand ticks beside a finished rocket, until
-- that chest was swapped for a better one.)
-- Nor can they see a chest that no roboport reaches. (Two crushers lay in one, half a tile too far out, for a hundred thousand ticks beside a full rocket.)
local function blind(x) return x.type == "container" or x.type == "logistic-container" and not x.logistic_network end
-- (Nor one that was put down in a plain chest for odds and ends: two packs lay there for six hundred thousand ticks, with a rocket ready and nothing else left to do.)
local function stranded(h, q, x, i, mine)
  local want = not q.camp and blind(x) and h.ship and h.ship[i.name]
  return want and min(i.count, want - mine) or 0
end
-- One thing within reach, or nothing. Called again as soon as the hands are free.
local REACH2 = REACH * REACH
local function build_grid(list)
  local g = {}
  for i = 1, #list do
    local q = list[i]
    q._i = i
    local k = floor(q.x / 16) * 4096 + floor(q.y / 16)
    local b = g[k]
    if b then b[#b + 1] = q else g[k] = {q} end
  end
  return g
end
local function cmp_idx(a, b) return a._i < b._i end
local function work_here(st, h, moving, px, py)
  local c, now = h.c, game.tick
  if not px then local pos = c.position; px, py = pos.x, pos.y end
  local main_inv = c.get_main_inventory()
  local bags = {}
  local function qcount(n) local v = bags[n]; if v == nil then v = main_inv.get_item_count(n); bags[n] = v end return v end
  local function qput(x, n, q)
    q = min(q, qcount(n) - reserved(h, n))
    if q <= 0 then return 0 end
    local d = x.insert{name = n, count = q}
    if d > 0 then give(h, n, d); bags[n] = bags[n] - d end
    return d
  end
  local function near(q) local dx, dy = q.x - px, q.y - py; return abs(dx) < REACH and abs(dy) < REACH and dx * dx + dy * dy <= REACH2 end
  for n, first in pairs(h.freight or {}) do
    local q = first
    while q do
      q.due = H.due(q)
      if not q.gone and (q.l.commit or q.l.q) > 0 and (q.skip or 0) <= now and near(q) and qcount(n) > q.due and H.waits(H.silo_of(st, q.l)) then return ACT.load(st, h, q) end
      q = q.mate
    end
  end
  -- the mall: parts in, leftovers out
  for _, p in pairs(st.pairs) do if p.req and p.req.valid and near(p.at) then
    -- a silo takes 2,500 parts, an hour's work for the inserter: big lots go straight into the machine
    for i = 1, 2 do local m = p[i] and p[i].job and p[i].m; if m and m.valid then
      for n, a in pairs(p[i].job.i) do if a >= 100 and qcount(n) > 0 then
        local d = MRP.remaining(p[i])[n]
        local k = d and qput(m, n, d) or 0
        if k > 0 then
          if p.lacks and p.lacks[n] then p.lacks[n] = p.lacks[n] > k and p.lacks[n] - k or nil end
          h.cool = now + 6; return true
        end
      end end
    end end
    if p.lacks then for n, d in pairs(p.lacks) do
      local k = qput(p.req, n, d)
      if k > 0 then p.lacks[n] = d > k and d - k or nil; h.cool = now + 6; if not next(p.lacks) then p.lacks = nil end return true end
    end end
    if not moving and p.want and (p.swept or 0) < now - 600 and main_inv.count_empty_stacks() > 6 then
      p.swept = now
      local inv = p.req.get_inventory(CHEST)
      for _, i in pairs(inv.get_contents()) do if not p.want[i.name] then
        local k = c.insert{name = i.name, count = i.count}
        if k > 0 then inv.remove{name = i.name, count = k}; h.cool = now + 6; return true end
      end end
    end
  end end
  if st.pilot and st.pilot.labs then for _, l in ipairs(st.pilot.labs) do if near(l) then
    local x = alive({ent = l})
    if x then
      local inv = x.get_inventory(defines.inventory.lab_input)
      for n, q in pairs(st.pilot.feed or {}) do
        local d = q - inv.get_item_count(n)
        if d > 0 and d >= min(q, 3) and qput(x, n, d) > 0 then h.cool = now + 6; return true end
      end
    end
  end end end
  if st.benches then for _, b in ipairs(st.benches) do for _, f in ipairs(b.fill) do if f.lack and near(f) then
    local x = alive(f)
    local q = x and H.share(b, f, count(h, f.item), held) or 0
    if q > 0 and qput(x, f.item, q) > 0 then f.lack = nil; h.cool = now + 6; return true end
  end end end end
  local gx0, gx1 = floor((px - REACH) / 16), floor((px + REACH) / 16)
  local gy0, gy1 = floor((py - REACH) / 16), floor((py + REACH) / 16)
  if #h.burn > 0 then
    if not h._bgrid or h._bn ~= #h.burn then h._bgrid = build_grid(h.burn); h._bn = #h.burn end
    local bg, cand = h._bgrid, nil
    for gx = gx0, gx1 do local g4 = gx * 4096; for gy = gy0, gy1 do
      local cell = bg[g4 + gy]
      if cell then for i = 1, #cell do local q = cell[i]; if (q.look or 0) <= now and near(q) then cand = cand or {}; cand[#cand + 1] = q end end end
    end end
    if cand then
      if #cand > 1 then table.sort(cand, cmp_idx) end
      for i = 1, #cand do
        local q = cand[i]
        local x = alive(q)
        q.look = now + 240
        if x then
          local inv = x.get_fuel_inventory()
          local f = inv and inv.get_item_count() or 99
          local full = q.boiler and 20 or lit(st, q) and 5 or q.pit and max(10, h.full) or h.full
          -- boilers on a belt look after themselves once they run; when already stopped beside burners, top them up fully
          if f < (hearth(st, q) and 10 or q.boiler and 2 or full * (moving and 0.6 or 0.9)) and fire(st, h, q, f) > 0 and qput(x, qcount("coal") > 0 and "coal" or "wood", full - f) > 0 then h.cool = now + 5; return true end
        end
      end
    end
  end
  if h.melt then for _, q in ipairs(h.smith) do if near(q) and (q.busy or 0) <= now then
    local x = alive(q)
    if x then
      local inv = x.get_inventory(defines.inventory.crafter_input)
      local i = inv.get_contents()[1]
      q.busy = now + 180
      for _, m in ipairs(h.melt) do
        if m.n > 0 and (not i or i.name == m.takes and i.count < 20) and qcount(m.takes) >= 5 then
          local k = qput(x, m.takes, min(50, ceil(m.n)))
          if k > 0 then m.n = m.n - k; h.cool = now + 6; return true end
        end
      end
    end
  end end end
  if h.bunker then for _, b in ipairs(h.bunker) do if near(b) and (b.look or 0) <= now then
    b.look = now + 240
    local x = alive(b)
    local left = x and x.get_item_count("coal") < 4 and 0 or 5
    if x and qcount("coal") > left and qput(x, "coal", min(qcount("coal") - left, h.bin - x.get_item_count("coal"))) > 0 then
      -- (the arm that feeds the boiler burns coal itself, and once it has none it never moves again)
      for _, a in pairs(E.surface().find_entities_filtered{name = "burner-inserter", position = {b.x, b.y}, radius = 1.8}) do if a.get_fuel_inventory().is_empty() then qput(a, "coal", 1) end end
      h.cool = now + 6; return true
    end
  end end end
  local free = main_inv.count_empty_stacks()
  -- coal nobody burns any more, off the belt by hand
  if free > 3 and st.combs then for _, q in ipairs(st.combs) do if st.units[q.after].done then
    local got = 0
    for _, t in ipairs(q.tiles) do local dx, dy = t[1] - px, t[2] - py; if abs(dx) < REACH and abs(dy) < REACH and dx * dx + dy * dy <= REACH2 then
      local x = E.surface().find_entity("transport-belt", t)
      for i = 1, x and 2 or 0 do local l = x.get_transport_line(i); local n = l.get_item_count("coal"); if n > 0 then got = got + c.insert{name = "coal", count = l.remove_item{name = "coal", count = n}} end end
    end end
    if got > 0 then h.cool = now + 60; return true end
  end end end
  if #h.out > 0 then
    if not h._ogrid or h._on ~= #h.out then h._ogrid = build_grid(h.out); h._on = #h.out end
    local og, cand = h._ogrid, nil
    for gx = gx0, gx1 do local g4 = gx * 4096; for gy = gy0, gy1 do
      local cell = og[g4 + gy]
      if cell then for i = 1, #cell do local q = cell[i]; if (q.look or 0) <= now and near(q) then cand = cand or {}; cand[#cand + 1] = q end end end
    end end
    if cand then
      if #cand > 1 then table.sort(cand, cmp_idx) end
      for ci = 1, #cand do
        local q = cand[ci]
        q.look = now + 120
        local x = alive(q)
        if x then
          local inv = bag(q, x)
          for _, i in pairs(inv.get_contents()) do
            local mine = qcount(i.name)
            local is_sp = not st.outpost and SPACE_ITEM[i.name]
            local lack = max((h.need[i.name] or 0) - mine - (q.camp and h.free[i.name] or 0), stranded(h, q, x, i, mine))
            local no_spec = q.store or is_sp or st.crew_up and not blind(x) or h.ship and h.ship[i.name]
            local want_ah = not no_spec and free > 10 and h.ahead and h.ahead[i.name] and max(0, h.ahead[i.name] - mine) or 0
            local spec = not no_spec and free > 12 and spare(st, h, i.name, mine) or 0
            local top = max(lack, want_ah, spec)
            if h.freight and (h.doing == "freight" or h.doing == "rocket" or h.doing == "stage") then top = reserved(h, i.name) - mine end
            local k = ceil(min(q.twin and max(0, i.count - 6) or q.brood and i.count - 1 or i.count, top))   -- (what keeps the pair going stays in it)
            if k > 0 and (free > 2 or mine > 0) then
              k = c.insert{name = i.name, count = k}
              if k > 0 then
                inv.remove{name = i.name, count = k}
                if q.brood then H.brood(x, inv, i.name) end
                q.look = now; h.cool = now + 6; return true
              end
            end
          end
          -- Immediately return space items and ship items to logistic/store chests whenever passing by
          -- (any chest that robots see will do where every store is a plain one)
          if not q.camp and (q.store or h.no_store) and not blind(x) and h.ship then for n in pairs(h.ship) do
            local rest = qcount(n) - (h.need[n] or 0)
            if rest > 0 and qput(x, n, rest) > 0 then q.look = now; h.cool = now + 6; return true end
          end end
          if q.store and not q.camp then
            for _, i in pairs(main_inv.get_contents()) do
              local n = i.name
              local keep_n = max(h.need[n] or 0, h.ahead and h.ahead[n] or 0, carry_cap(st, h, n))
              -- Always dump space items, obsolete starter items, excess coal/wood/ore, or non-staples once robots fly
              local dump = (not st.outpost and SPACE_ITEM[n])
                or (n == "burner-mining-drill" and st.tapped and st.tapped["iron-plate"])
                or (n == "stone-furnace" and not K.locked("steel-furnace") and st.tapped and st.tapped["steel-plate"])
                or (n == "wood" and not K.locked("medium-electric-pole"))
                or (n == "coal" and i.count > max(h.need.coal or 0, carry_cap(st, h, "coal")) + 50)
                or ((n == "iron-ore" or n == "copper-ore") and not h.melt and st.tapped and st.tapped["iron-plate"])
                or (not blind(x) and st.robots_up and carry_cap(st, h, n) == 0)
                or (free < 20)
              -- (never what a rocket waits for into a chest that no robot sees)
              if dump and i.count > keep_n and not (blind(x) and h.ship and h.ship[n]) then
                local k = qput(x, n, i.count - keep_n)
                if k > 0 then q.look = now; h.cool = now + 6; return true end
              end
            end
          end
        end
      end
    end
  end
  local best
  local tg = h._tgrid
  if tg then
    for gx = gx0, gx1 do local g4 = gx * 4096; for gy = gy0, gy1 do
      local cell = tg[g4 + gy]
      if cell then for i = 1, #cell do
        local q = cell[i]
        if not q.rocket and not q.gone and (q.e and q.e.skip or q.skip or 0) <= now and near(q) and (q.t == "mine" or q.t == "take" or qcount(q.item) > reserved(h, q.item)) and not (moving and q.e and q.e.over) then
          if not best or q.k < best.k or (q.k == best.k and q._i < best._i) then best = q end
        end
      end end
    end end
  else
    for _, q in ipairs(h.todo) do
      if not q.rocket and not q.gone and (q.e and q.e.skip or q.skip or 0) <= now and near(q) and (q.t == "mine" or q.t == "take" or qcount(q.item) > reserved(h, q.item)) and not (moving and q.e and q.e.over) then
        if not best or q.k < best.k then best = q end
        if best.k == 1 then break end
      end
    end
  end
  if best then return ACT[best.t](st, h, best) end
end

---------------------------------------------------------------- deciding
-- By hand from the ground: what nobody delivers yet. Trees and rocks count too.
local ORE = {coal = "coal", stone = "stone", ["iron-ore"] = "iron-ore", calcite = "calcite"}
-- What grows, stands or lives on other planets and gives an item.
local WILD = {["iron-ore"] = "iron-stromatolite", ["copper-ore"] = "copper-stromatolite", yumako = "yumako-tree", jellynut = "jellystem"}
local ROTS                               -- trees that give spoilage (a boompuff blows up in the face of whoever cuts it)
-- What was out of reach, behind lava or a lake, is not tried for ever.
local function tough(h, x) return h.tough and h.tough[floor(x.position.x) .. "," .. floor(x.position.y)] end
local function spare_it(h, x, y)
  h.tough = h.tough or {}
  h.tough[floor(x) .. "," .. floor(y)] = true
  -- A cached site bypasses the next search. Keep other sites already offered in this decision.
  for item, site in pairs(h.sites or {}) do
    if not site.valid or tough(h, site) then h.sites[item] = nil end
  end
end
-- What defends a nest: wrigglers, and on legs (another type) stompers and strafers, which take five turrets apart.
local FOES = {"unit", "spider-unit"}
local function foes(x, y, r) return E.surface().find_entities_filtered{type = FOES, force = "enemy", position = {x, y}, radius = r} end
-- Turrets stand on dry ground only, and nests lie in the marsh. The best place for them beside the nest at (x, y): within gun range (18 tiles), with room for several. Nil: there is none.
function H.firm(s, x, y, cx, cy)
  local dry, best = {}, nil
  for i = -14, 14, 2 do for j = -14, 14, 2 do
    local d = (i * i + j * j) ^ 0.5
    if d >= 8 and d <= 14 and s.can_place_entity{name = "gun-turret", position = {x + i, y + j}, force = E.force()} then dry[#dry + 1] = {i, j} end
  end end
  for _, p in ipairs(dry) do
    local room = 0
    for _, q in ipairs(dry) do if abs(p[1] - q[1]) <= 3 and abs(p[2] - q[2]) <= 3 then room = room + 1 end end
    local v = min(room, GUNS + 1) * 20 - ((x + p[1] - cx) ^ 2 + (y + p[2] - cy) ^ 2) ^ 0.5
    if room >= 3 and (not best or v > best.v) then best = {x = x + p[1], y = y + p[2], v = v} end
  end
  return best
end
-- The nest that costs least: near by, small, and nobody at home who takes five turrets apart.
function H.nest(st, h)
  local s, c, best, bv = E.surface(), h.c.position, nil, nil
  local list = {}
  for _, x in pairs(s.find_entities_filtered{type = "unit-spawner", force = "enemy", position = c, radius = 800}) do if not tough(h, x) then
    local p, legs = x.position, 0
    for _, u in pairs(foes(p.x, p.y, 40)) do if u.type == "spider-unit" then legs = legs + 1 end end
    list[#list + 1] = {x = x, v = ((p.x - c.x) ^ 2 + (p.y - c.y) ^ 2) ^ 0.5 + 200 * legs + (x.name:find("small") and 0 or 200), k = p.x * 4096 + p.y}
  end end
  table.sort(list, function(a, b) if a.v ~= b.v then return a.v < b.v end return a.k < b.k end)
  for _, q in ipairs(list) do
    local p = q.x.position
    local at = H.firm(s, p.x, p.y, c.x, c.y)
    if at then h.stand_at = at; return q.x end
    spare_it(h, p.x, p.y)
  end
end
-- A tree that has not grown up gives nothing. (The nearest fruit was always the colony's own farm: sent for two hundred of them because that gave too little, the engineer felled every
-- sapling as it came up, thirty-seven in one go. Three colonies of five starved that way, and nothing grew there again. Grown trees there are fair game: the first fruit comes from them.)
function H.unripe(x) return x.type == "plant" and x.tick_grown > game.tick end
local function dig_site(st, h, n)
  local s, c = E.surface(), h.c
  if st.outpost and (WILD[n] or n == "spoilage" or n == "pentapod-egg") then
    if not ROTS then
      ROTS = {}
      for k, q in pairs(prototypes.entity) do if q.type == "tree" and k ~= "boompuff" then for _, r in pairs(q.mineable_properties.products or {}) do if r.name == "spoilage" then ROTS[#ROTS + 1] = k end end end end
    end
    local near, bd
    if n == "pentapod-egg" then near = H.nest(st, h)
    else for _, r in ipairs{30, 80, 200, 400, 800} do if not near then
      local f = {name = WILD[n] or ROTS}
      f.position, f.radius = c.position, r
      for _, x in pairs(s.find_entities_filtered(f)) do
        local d = away(c, x.position.x, x.position.y)
        if (not bd or d < bd) and not tough(h, x) and not H.unripe(x) then near, bd = x, d end
      end
    end end end
    -- no nest left in the known land: a look further out, and those that were too much once get another try
    if not near and n == "pentapod-egg" and (h.scout_t or 0) < game.tick then
      h.scout_t, h.tough = game.tick + 18000, nil
      s.request_to_generate_chunks(c.position, 20)
    end
    return near
  end
  local best, bd
  local function look(list, bonus) for _, x in pairs(list) do local d = away(c, x.position.x, x.position.y) - bonus; if (not bd or d < bd) and not tough(h, x) then best, bd = x, d end end end
  if n == "tungsten-ore" then
    for _, r in ipairs{40, 100, 250} do if not best then
      for _, x in pairs(s.find_entities_filtered{type = "simple-entity", position = c.position, radius = r}) do if x.name:find("volcanic%-rock") then look({x}, x.name:find("^huge") and 12 or 0) end end
    end end
  elseif n == "wood" then look(s.find_entities_filtered{type = "tree", position = c.position, radius = 60, limit = 300}, 0); if not best then look(s.find_entities_filtered{type = "tree", position = c.position, radius = 200, limit = 2000}, 0) end
  else
    if n == "stone" then
      for _, x in pairs(s.find_entities_filtered{type = "simple-entity", position = c.position, radius = 90}) do
        if x.prototype.mineable_properties.minable then look({x}, 40) end
      end
    end
    -- ore nobody has built on: the cursor would find the drill instead
    for _, r in ipairs{12, 30, 60, 120, 250} do if not best then
      local list = {}
      for _, x in pairs(s.find_entities_filtered{name = ORE[n], position = c.position, radius = r}) do list[#list + 1] = {away(c, x.position.x, x.position.y), x.position.x * 4096 + x.position.y, x} end
      table.sort(list, function(a, b) if a[1] ~= b[1] then return a[1] < b[1] end return a[2] < b[2] end)
      for i = 1, #list do
        local x = list[i][3]
        local free = not tough(h, x)   -- (a boulder on top of it: the cursor finds that instead)
        for _, o in pairs(s.find_entities_filtered{position = x.position, force = "player"}) do if o.type ~= "character" then free = false end end
        if free then best, bd = x, list[i][1]; break end
      end
    end end
  end
  return best
end
-- Killed: the nest whose guards did it is left alone, and nobody goes back for what lies among them.
function H.fell(h) if h.dig and h.dig.guns then spare_it(h, h.dig.x, h.dig.y) end end
function H.guarded(x, y) return #foes(x, y, 36) > 0 end
-- Where demolishers are right now: a point every few tiles of each body. Nobody works within forty tiles of one.
local function beasts(h)
  if not h.beast_t or game.tick - h.beast_t >= 60 then
    h.beast_t, h.beasts = game.tick, {}
    for _, u in pairs(E.surface().get_segmented_units()) do
      local l = u.get_body_nodes()
      for i = 1, #l, 6 do h.beasts[#h.beasts + 1] = {l[i].x or l[i][1], l[i].y or l[i][2]} end
    end
  end
  return h.beasts
end
local function danger(h, x, y, r)
  for _, b in ipairs(beasts(h)) do if abs(b[1] - x) < r and abs(b[2] - y) < r then return true end end
  return false
end
-- A place to run to: thirty to fifty tiles off, with the widest berth round every body on the way.
local function refuge(h)
  local c, best = h.c.position, nil
  for i = 0, 15 do for _, r in ipairs{30, 50} do
    local a = i * math.pi / 8
    local x, y = c.x + r * math.cos(a), c.y + r * math.sin(a)
    local p = E.surface().find_non_colliding_position("character", {x, y}, 6, 1)
    if p then
      local room = 99
      for k = 1, 5 do local px, py = c.x + (p.x - c.x) * k / 5, c.y + (p.y - c.y) * k / 5; for _, b in ipairs(beasts(h)) do room = min(room, max(abs(b[1] - px), abs(b[2] - py)) + 4 * k) end end
      if not best or room > best.room then best = {room = room, x = p.x, y = p.y} end
    end
  end end
  return best
end
-- How much of `mine` goes into the chest `f`: machines side by side get the same. (All went into the first chest: one of two machines for blue chips had six hundred green circuits and no
-- red one, the other red ones only. Each stood still for two thirds of the time, and the silo waited a hundred thousand ticks for its chips.)
function H.share(b, f, mine, held)
  local n, sum = 0, mine
  for _, q in ipairs(b.fill) do if q.item == f.item then local k = held(q); if k then n, sum = n + 1, sum + k end end end
  return min(f.lack or 0, mine, max(0, ceil(sum / max(1, n)) - (held(f) or 0)))
end
-- An errand that comes to nothing: arrived, and there is nothing to put down or take. For ten seconds that can be a matter of waiting; then the same place is left alone for a minute.
-- (The nearest errand always won again: one engineer stood for two hundred thousand ticks before a full chest of the mall with parts for it, and a half loaded rocket waited.)
-- What the engineer builds and fetches for before all that merely lies nearer: a camp, a rocket's load, and whatever was moved to the front of the queue (`promote`, control.lua).
-- The silo that a load is for, and whether a rocket stands in it.
function H.silo_of(st, l)
  local two = l.two and st.twin and st.twin.e
  if l.two and not (two and two.valid) then return nil end
  return two or st.silo
end
-- What he carries of a thing for the load that was opened before this one (a list of loads begins with the youngest): that one is made whole first.
function H.due(q)
  local sum = 0
  q = q.mate
  while q do sum = sum + (q.l.commit or q.l.q); q = q.mate end
  return sum
end
function H.waits(silo) return silo and silo.valid and silo.rocket_silo_status == defines.rocket_silo_status.rocket_ready or false end
function H.urgent(u) return u.kind == "camp" or u.kind == "freight" or u.kind == "pad" or u.first or nil end
-- What the rest of the factory runs on: a well that is not joined up, or its pipe.
-- (`thin`: power is nearly used up. The next boilers stood in blueprints for a hundred and thirty thousand ticks on the far side of the base, their parts lying ready, while he built the second factory on the
-- other: it held back every piece that takes power, and once somebody went there it had twice as much within three thousand ticks)
local POWER = {steam = true, water = true, ["steam-belt"] = true, ["steam-mine"] = true}
function H.vital(u, thin) return u.kind:find("crude$") ~= nil or u.kind:find("jack$") ~= nil or thin and POWER[u.kind] or false end
-- What such a place is worth once its parts have lain in the bag for five minutes, `way` ticks off: more than anything that merely lies nearer. (Three pipes to a well three hundred and seventy
-- tiles off were never worth the walk. Without its oil the workshop made no engine and no battery for four hundred thousand ticks, and there was not one robot.)
function H.overdue(age, way) return age > 18000 and 6 * (way + 60) or 0 end
-- Anything else that has lain in the bag for half an hour: from then on nothing at home goes before it. (Three lines four hundred tiles off, all their parts in the pockets, waited four hundred
-- thousand ticks for the engineer: there was always a chest to fill near by. One of them was the only quarry, and without its bricks there was no furnace either.)
function H.stale(age, way) return age > 100000 and 25 * (way + 60) or 0 end
-- Does the factory lack what a bench makes (`short`: mrp.lua)?
function H.wanted(st, b)
  for n in pairs(b.give) do if (st.short and st.short[n] or 0) > 0 then return true end end
  return false
end
-- Is `n`, which has to be dug by hand, all that keeps such a bench from its work? (Sixty pieces of iron ore for the concrete of the silo. To dig them was worth less than any other errand, and
-- in a busy base there is always another one: the silo waited seven hundred thousand ticks for them, with its engines, chips and steel lying ready.)
function H.dug(st, n)
  for _, b in ipairs(st.benches or {}) do if b.on and H.wanted(st, b) then for _, f in ipairs(b.fill) do if f.item == n and f.lack then return true end end end end
  return false
end
-- What it is worth to bring `mine` pieces to the chest `f` of a bench that holds `has`. One that makes what the factory lacks is filled before it runs dry, but not for a handful. (Two
-- machines stood still for fifty-four thousand ticks for want of circuits. The silo waited for ninety blue chips and nothing else, and the engineer had the circuits in the bag all the time.)
function H.feed(st, b, f, has, mine, now)
  local wanted = b.silo or H.wanted(st, b)
  local low = has < (wanted and max(10, f.keep / 4) or 10)
  f.dry_t = low and (f.dry_t or now) or nil
  if low and (b.silo or wanted and mine >= min(f.lack, max(20, f.lack / 4))) then return 15000 end
  return low and 200 + min(3000, (now - f.dry_t) / 4) or 60
end
-- What a chamber makes out of its own kind: one goes back in by hand. (On the belt a single egg drifted past the arm that should have caught it, and the brood was lost.)
function H.brood(x, out, n)
  if x.get_inventory(defines.inventory.crafter_input).get_item_count(n) > 0 or out.get_item_count(n) == 0 then return end
  local k = x.insert{name = n, count = 1}
  if k > 0 then out.remove{name = n, count = k} end
end
function H.spot(what, x, y) return what .. ":" .. floor(x) .. ":" .. floor(y) end
function H.in_vain(h, b, now)
  local k = H.spot(b.what, b.x, b.y)
  if h.stand ~= k then h.stand, h.stand_t = k, now; return false end
  if now - h.stand_t < 600 then return false end
  local dull = {[k] = now + 3600}
  for q, t in pairs(h.dull or {}) do if t > now then dull[q] = dull[q] or t end end
  h.dull, h.stand = dull, nil
  return true
end
local function decide(st, h, hx, hy)
  local c, now = h.c, game.tick
  if not hx then local pos = c.position; hx, hy = pos.x, pos.y end
  -- the pockets are looked through once per decision, not once per blueprint
  local bags, inv = {}, c.get_main_inventory()
  local function count(_, n) local q = bags[n]; if not q then q = inv.get_item_count(n); bags[n] = q end return q end
  local function dist(x, y) return ((hx - x) ^ 2 + (hy - y) ^ 2) ^ 0.5 end
  local best, bs
  local spd = c.character_running_speed or STEP
  local function offer(x, y, value, what, work)
    if st.outpost and danger(h, x, y, 40) then return end
    if h.dull and (h.dull[H.spot(what, x, y)] or 0) > now then return end
    local v = value / (max(0, dist(x, y) - 7) / spd + 60 + (work or 0))
    if not bs or v > bs then best, bs = {x = x, y = y, what = what}, v end
  end
  -- Collect one order before comparing ordinary errands. A nearby trickle
  -- should not beat a chest that can finish the load in one stop. If only
  -- part fits or is available, unload it and free the pockets for more.
  if h.freight then
    local free, carrying, ready_t, missing, laden = inv.count_empty_stacks(), nil, false, {}, true
    for n, first in pairs(h.freight) do
      local mine, claim, q, open, sum = count(h, n), reserved(h, n), first, false, 0
      while q do
        if not q.gone and (q.skip or 0) <= now then
          open, sum = true, sum + q.l.q
          -- (the silo that waits comes before the one that is still at work)
          if mine > H.due(q) and (q.l.commit or q.l.q) > 0 then
            local up = H.waits(H.silo_of(st, q.l))
            if not carrying or up and not ready_t then carrying, ready_t = q, up end
          end
        end
        q = q.mate
      end
      if open and mine < sum then laden = false end
      if open and mine < claim and (free > 2 or mine % prototypes.item[n].stack_size > 0) then missing[n] = claim - mine end
    end
    -- (what he has for a rocket near by goes in before he sets out for the next load)
    if st.twin and carrying and ready_t and next(missing) and dist(carrying.x, carrying.y) < 80 then
      offer(carrying.x, carrying.y, 1, "rocket")
      if best then return best end
    end
    if next(missing) then
      for _, q in ipairs(h.out) do
        local x = (q.look or 0) <= now and alive(q)
        if x then
          local value = 0
          for _, i in pairs(bag(q, x).get_contents()) do
            local d = missing[i.name]
            if d then value = value + min(1, max(0, i.count - (q.twin and 6 or q.brood and 1 or 0)) / d) end
          end
          if value > 0 then offer(q.x, q.y, value, "freight") end
        end
      end
    end
    -- Stage the full load within reach while the rocket finishes. The
    -- ordinary in-vain cooldown lets us leave to help a stalled silo.
    if not best and carrying and (ready_t or laden) then offer(carrying.x, carrying.y, 1, ready_t and "rocket" or "stage") end
    if best then return best end
  end
  local function cell(x, y) return floor(x / 12) * 4096 + floor(y / 12) end
  local coal = count(h, "coal") + count(h, "wood")
  -- fires that go out
  local spots = {}
  if coal > 0 then for _, q in ipairs(h.burn) do if (q.look or 0) <= now then
    local x = alive(q)
    local inv = x and x.get_fuel_inventory()
    local f = inv and inv.get_item_count() or 9
    local first = hearth(st, q)
    if f <= (first and 3 or q.boiler and 0 or 1) and not (q.boiler and not first and coal < 20) then
      local k = cell(q.x, q.y)
      -- (which kind of fire, for the log: that is where the engineer's time goes)
      spots[k] = spots[k] or {q.x, q.y, 0, q.pit and "coal drill" or q.boiler and "boiler" or q.yields and "cell" or "smelter", now}
      if f == 0 and fire(st, h, q, f) > 0 then q.dark = q.dark or now; spots[k][5] = min(spots[k][5], q.dark) else q.dark = nil end
      -- (without power nothing works, and every fire but these can wait: the first boiler used to get coal only from pockets with twenty pieces in them, which
      -- they never hold in the first hour, and the lights went out for up to a quarter of an hour)
      spots[k][3] = spots[k][3] + (first and (f == 0 and 2500 or 400) or (f == 0 and 150 or 20) * fire(st, h, q, f))
    end
  end end end
  for _, b in ipairs(h.bunker or {}) do
    local x = (b.look or 0) <= now and alive(b)
    if x then local f = x.get_item_count("coal"); if f < h.bin / 2 and count(h, "coal") > (f < 4 and 3 or 10) then offer(b.x, b.y, f < 4 and 2500 or f < 8 and 600 or 60, "bunker") end end
  end
  -- (a furnace that went cold counts for more the longer it stands: sixteen of them once gave no plates for a hundred thousand ticks, with a pocket full of coal two
  -- hundred tiles off, and no gears meant no science)
  for _, q in pairs(spots) do if q[3] > 0 then offer(q[1], q[2], q[3] + (st.lab_up and coal >= 40 and min(20000, (now - q[5]) / 2) or 0), "fuel " .. q[4]) end end
  if slots(h) > 3 then for _, q in ipairs(st.combs or {}) do if st.units[q.after].done then
    for _, t in ipairs(q.tiles) do local x = E.surface().find_entity("transport-belt", t); if x and x.get_item_count("coal") > 0 then offer(t[1], t[2], 500 + min(3000, (now - q.t) / 4), "sweep"); break end end
  end end end
  if h.melt then for _, m in ipairs(h.melt) do if m.n >= 5 and count(h, m.takes) >= 10 then
    for _, q in ipairs(h.smith) do if (q.busy or 0) <= now then local x = alive(q); if x and x.get_inventory(defines.inventory.crafter_input).get_item_count() < 5 then offer(q.x, q.y, 60, "smithy"); break end end end
  end end end
  -- (a machine that stands for want of parts holds up the building, and twenty of them stand side by side: one visit serves them all. It counts for more the
  -- longer it waits: five machines once stood for ten thousand ticks while the steel for them went for a walk)
  local idle = 0
  for _, p in pairs(st.pairs) do if p.lacks then
    p.idle = false
    for i = 1, 2 do if p[i] and p[i].job and not p[i].m.is_crafting() then p.idle = true end end
    p.has = false
    for n in pairs(p.lacks) do if count(h, n) > 0 then p.has = true; break end end
    if p.idle and p.has then idle = idle + 1; p.hung = p.hung or now else p.hung = nil end
  end end
  for _, p in pairs(st.pairs) do if p.lacks and p.has then offer(p.at.x, p.at.y, p.idle and 80 + 40 * idle + min(2000, (now - p.hung) / 4) or 40, "mall") end end
  -- (Eggs for a biolab before anything else: they came past the mall in the bag, on the way to a pole three hundred tiles further on, and nobody else has any.)
  if not st.outpost and count(h, "biter-egg") > 0 then for _, p in pairs(st.pairs) do if p.lacks and p.lacks["biter-egg"] then offer(p.at.x, p.at.y, 15000, "eggs") end end end
  -- (with a tenth of what one of its parts lacks, or all of it, in the pockets)
  if not st.outpost then for _, p in pairs(st.pairs) do local j = p.lacks and silo_job(p); if j then for n in pairs(j.i) do
    local d = p.lacks[n]
    if d and count(h, n) >= min(d, max(20, d / 10)) then offer(p.at.x, p.at.y, 15000, "silo"); break end
  end end end end
  -- (an empty chest counts for more the longer it is empty: fifty engines once went for a walk of half an hour while the silo waited for what is made of them)
  for _, b in ipairs(st.benches or {}) do for _, f in ipairs(b.fill) do if f.lack and H.share(b, f, count(h, f.item), held) >= min(20, f.lack) then
    local x = alive(f)
    if x then
      offer(f.x, f.y, H.feed(st, b, f, x.get_item_count(f.item), H.share(b, f, count(h, f.item), held), now), "bench")   -- (every one of them: a hundred engines in the chest once hid that there was not one circuit)
    end
  end end end
  for _, l in ipairs(st.pilot and st.pilot.labs or {}) do
    local x = alive({ent = l})
    if x then for n, q in pairs(st.pilot.feed or {}) do if count(h, n) > 0 and x.get_inventory(defines.inventory.lab_input).get_item_count(n) < 1 and q > 0 then offer(l.x, l.y, 100, "labs"); break end end end
  end
  -- blueprints, marks and orders
  spots = {}
  for _, q in ipairs(h.todo) do if not q.gone and (q.e and q.e.skip or q.skip or 0) <= now and (q.t == "mine" or q.t == "take" or count(h, q.item) > reserved(h, q.item)) and not q.rocket then
    local k = cell(q.x, q.y)
    local o = spots[k]
    if not o then o = {q.x, q.y, 0, now, sx = 0, sy = 0, cnt = 0, used = {}}; spots[k] = o end
    if (q.old or now) < o[4] then o[4] = q.old end
    local usable = true
    if q.t ~= "mine" and q.t ~= "take" then
      local u = o.used[q.item] or 0
      if u < count(h, q.item) then o.used[q.item] = u + 1 else usable = false end
    end
    if usable then
      o.sx, o.sy, o.cnt = o.sx + q.x, o.sy + q.y, o.cnt + 1
      if o[3] < 200 then o[3] = o[3] + (q.k <= 3 and 12 or 5) end
    end
    if q.hot then o.hot = true end
    if q.vital and usable then o.first = min(o.first or now, q.old or now) end
    if q.port then o.port = true end
  end end
  -- With most of the parts in the bag it is time to go and use them up: a trip for a handful costs as much as one for a hundred. The further the place,
  -- the more has to be in the bag, or most of the day goes by on the road. What is still being made is waited for, but not for ever.
  local ready, all, gap, rem = 0, 0, 1e9, {}
  for _, q in ipairs(h.todo) do if not q.gone and q.t ~= "mine" and q.t ~= "take" then
    -- (a load for the camp counts by the piece)
    local n = q.t == "load" and q.l.free and q.l.q or 1
    all = all + n
    local have = rem[q.item]
    if have == nil then have = count(h, q.item); rem[q.item] = have end
    if have > 0 then
      local take = min(n, have)
      rem[q.item] = have - take
      ready = ready + take
      gap = min(gap, dist(q.x, q.y))
    end
  end end
  local tapped = st.tapped and st.tapped["iron-plate"]
  local load = tapped and max(st.cfg.scratch.trip, min(st.cfg.scratch.haul or 250, (st.outpost and 0 or 1.2) * gap)) or min(st.cfg.scratch.trip, 4)
  h.held_t = ready > 0 and gap > 45 and (h.held_t or now) or nil
  local waited = h.held_t and now - h.held_t > 3000 + 10 * gap
  local go_out = ready >= load and ready >= 0.6 * all or (not tapped and ready > 0 and (ready >= all or ready >= 2 or not h.first)) or ready > 0 and (h.out_on or waited)
  h.out_on = go_out and ready > (tapped and 5 or 1)
  if go_out then h.held_t = nil end
  -- (one pole at the far end of the line never pays; after two minutes it counts for more the longer it waits)
  for _, q in pairs(spots) do
    local tx = q.cnt > 0 and q.sx / q.cnt or q[1]
    local ty = q.cnt > 0 and q.sy / q.cnt or q[2]
    local old = min(3000, max(0, now - q[4] - 7200) / 15)
    if q.port then offer(q[1], q[2], 15000, "port")
    elseif q.first and H.overdue(now - q.first, 0) > 0 then offer(tx, ty, max(1500 + q[3], H.overdue(now - q.first, max(0, dist(tx, ty) - 7) / spd)), "build")
    elseif q.hot then offer(tx, ty, 1500 + q[3], "camp")
    elseif not st.outpost and q.cnt > 0 and H.stale(now - q[4], 0) > 0 then offer(tx, ty, H.stale(now - q[4], max(0, dist(tx, ty) - 7) / spd), "build")
    elseif go_out or st.outpost or old > 0 or dist(tx, ty) < 45 then offer(tx, ty, (q[3] + 20) * (go_out and st.cfg.scratch.keen or 1) + old, "build") end
  end
  -- fetching: first what is missing, then what piles up
  spots = {}
  local seen, free = {}, inv.count_empty_stacks()
  for _, q in ipairs(h.out) do
    local x = (q.look or 0) <= now and alive(q)
    if x then for _, i in pairs(bag(q, x).get_contents()) do
      if q.twin then i.count = max(0, i.count - 6) end
      if q.brood then i.count = i.count - 1 end   -- (the last egg is for the chamber itself)
      local mine = count(h, i.name)
      local lack = max((h.need[i.name] or 0) - mine - (q.camp and h.free[i.name] or 0), stranded(h, q, x, i, mine))
      seen[i.name] = (seen[i.name] or 0) + i.count
      -- (with full pockets there is no point in going)
      local takes = free > 2 or mine % prototypes.item[i.name].stack_size > 0
      local v = lack > 0 and not takes and 0 or lack > 0 and (70 + (h.hot[i.name] and not q.camp and (h.hot[i.name] == 2 and i.count >= min(lack, 50) and 15000 or 1200) or 0) + min(1500, (now - (h.since and h.since[i.name] or now)) / 4)) * min(1, i.count / min(lack, 50)) or not q.store and not (not st.outpost and SPACE_ITEM[i.name]) and not (st.crew_up and not blind(x)) and free > 14 and spare(st, h, i.name, mine) > 0 and (q.furnace and i.count >= 30 and 12 or i.count >= 200 and 10) or 0
      if v > 0 then local k = cell(q.x, q.y); spots[k] = spots[k] or {q.x, q.y, 0}; spots[k][3] = max(v, min(160, spots[k][3] + v)) end
    end end
  end
  for _, q in pairs(spots) do offer(q[1], q[2], q[3], "fetch") end
  local ship = false
  for n in pairs(h.ship or {}) do ship = ship or count(h, n) > (h.need[n] or 0) end
  if ship then
    h.no_store = true
    for _, q in ipairs(h.out) do local x = q.store and not q.camp and alive(q); if x and not blind(x) then h.no_store = nil; break end end
  end
  if ship then for _, q in ipairs(h.out) do if (q.store or h.no_store) and not q.camp and not q.corpse then
    local x = alive(q)
    if x and not blind(x) and x.get_inventory(CHEST).count_empty_stacks() > 0 then offer(q.x, q.y, h.ship["space-platform-starter-pack"] and count(h, "space-platform-starter-pack") > 0 and 15000 or 200, "ship") end
  end end end
  -- (only with something to put down. Pockets full of what is needed are a reason to go and build: one engineer stood beside the chests for two hundred and forty thousand
  -- ticks, with sixty-four electric furnaces and five hundred belts in the bag, as there was nothing to spare)
  local over = false
  local coal_excess = count(h, "coal") > max(h.need.coal or 0, carry_cap(st, h, "coal")) + 300
  if free < 14 or coal_excess then for _, i in pairs(c.get_main_inventory().get_contents()) do over = over or i.count > max(h.need[i.name] or 0, h.ahead and h.ahead[i.name] or 0, carry_cap(st, h, i.name)) end end
  if (free < 14 or coal_excess) and over then for _, q in ipairs(h.out) do if q.store and not q.camp then local x = alive(q); if x and x.get_inventory(CHEST).count_empty_stacks() > 0 then offer(q.x, q.y, free <= 2 and 3000 or 150, "unload") end end end end
  -- no coal left in or before the first boilers, and none in the pockets
  h.dry = false
  if not st.outpost and coal < 5 and (st.stock_seen and st.stock_seen.coal or 0) < 10 then for _, q in ipairs(h.burn) do if hearth(st, q) then
    local x = alive(q)
    if x and x.get_fuel_inventory() and x.get_fuel_inventory().get_item_count() == 0 then h.dry = true; break end
  end end end
  -- By hand from the ground, when nothing gives it. Five pieces of coal keep a drill and its furnace going for two minutes, which is worth more
  -- than the ore one could dig meanwhile: fires first, then what the next piece lacks, ore last.
  local function VALUE(n)
    if st.outpost then return 60 end
    if n == "coal" then return h.dry and 1500 or coal < max(3, h.low or 0) and 200 or 15 end
    if H.dug(st, n) then return 15000 end
    if n == "iron-ore" then return h.first and h.first["iron-plate"] and 50 or 10 end
    -- what the very next piece lacks and nothing else gives: with nothing else to build the way there does not count, or the nearest errand always wins
    return h.first and h.first[n] and (ready == 0 and 6000 or 250) or 15
  end
  -- (three will do when some are lost)
  local armed = count(h, "gun-turret") >= 3 and count(h, "firearm-magazine") >= 24
  for _, n in ipairs(st.outpost and st.dig or {"coal", "stone", "wood", "iron-ore"}) do
    local lack = (h.need[n] or 0) - count(h, n)
    -- with drills on it, coal is only dug by hand when the pockets are empty
    if n == "coal" and (h.pits or 0) >= 2 then lack = (coal < 3 or h.dry and coal < 8) and min(lack, 8) or 0 end
    -- (nor are nests robbed while a chamber of our own lays)
    if n == "pentapod-egg" and (st.breeds or not armed) then lack = 0 end
    if lack > 0 and (seen[n] or 0) < min(lack, 10) then
      local spot = h.sites and h.sites[n]
      if not (spot and spot.valid) then h.sites = h.sites or {}; spot = dig_site(st, h, n); h.sites[n] = spot end
      -- two seconds a piece; a tree or a rock falls sooner
      -- (what has been missing for a while counts for more and more: every pole of a step once waited a hundred thousand ticks for wood, as there was always
      -- something to build nearer by)
      h.short = h.short or {}
      h.short[n] = h.short[n] or now
      if spot then offer(spot.position.x, spot.position.y, VALUE(n) + (n == "wood" and h.first and h.first.wood and max(0, min(2000, (now - h.short[n] - 5000) / 4)) or 0), "dig " .. n, spot.type == "resource" and 120 * min(15, lack) or 60) end
    elseif h.short then h.short[n] = nil end
  end
  return best
end

---------------------------------------------------------------- hand crafting
local function craft(st, h)
  if h.c.crafting_queue_size > 0 then return end
  local jobs = h.jobs
  local rec = MRP.recipes(st)
  local age = storage.age or 0
  local contents = h.c.get_main_inventory().get_contents()
  local cinv, ccnt = h._cinv, #contents
  local same_inv = cinv ~= nil and h._cage == age and h._ccnt == ccnt
  if same_inv then
    for i = 1, ccnt do
      local it = contents[i]
      local ck = (it.quality == nil or it.quality == "normal") and it.name or (it.name .. ":" .. tostring(it.quality))
      if cinv[ck] ~= it.count then same_inv = false; break end
    end
  end
  if not same_inv then
    cinv = {}
    for i = 1, ccnt do
      local it = contents[i]
      local ck = (it.quality == nil or it.quality == "normal") and it.name or (it.name .. ":" .. tostring(it.quality))
      cinv[ck] = (cinv[ck] or 0) + it.count
    end
    h._cinv, h._ccnt, h._cage, h._czero = cinv, ccnt, age, {}
  end
  local czero = h._czero
  local function start_craft(item, want_n, secs)
    if not st.outpost and SPACE_ITEM[item] then return false end
    local r = want_n > 0 and rec[item]
    if not (r and r.hand) then return false end
    local name = r.name or item
    if czero[name] then return false end
    local can = h.c.get_craftable_count(name)
    if can == 0 then czero[name] = true; return false end
    local k = min(ceil(want_n / r.y), can, max(1, ceil(secs / r.t)))
    -- Automatic subcrafts can spend reserved cargo as well. While
    -- collecting a load, use only uncommitted direct ingredients.
    if h.freight then
      for n, amt in pairs(r.i) do k = min(k, floor(((cinv[n] or 0) - reserved(h, n)) / amt)) end
    end
    if k <= 0 then return false end
    k = h.c.begin_crafting{recipe = name, count = k, silent = true}
    if k > 0 then
      h._cinv = nil
      h.crafted = h.crafted or {}
      if h.making then h.crafted[h.making[1]] = (h.crafted[h.making[1]] or 0) + h.making[2]; h._tv = (h._tv or 0) + 1 end
      h.making = {item, k * r.y}
      return k * r.y
    end
    return false
  end
  -- Until the first iron line runs, prevent later gear/sub-jobs from robbing plates needed by jobs[1] (e.g. burner drill).
  local lead = not st.outpost and not (st.tapped and st.tapped["iron-plate"]) and jobs[1] and rec[jobs[1].item]
  local function robs(r)
    if not (r and lead and lead.i and r.i) then return false end
    for n, a in pairs(lead.i) do
      if r.i[n] and (cinv[n] or 0) - r.i[n] < a then return true end
    end
    return false
  end
  for i = 1, #jobs do
    local j = jobs[i]
    if i == 1 or not robs(rec[j.item]) then
      local made = start_craft(j.item, j.n, 6)
      if made then j.n = j.n - made; return true end
    end
  end
  -- Zero-idle pocket factory: once the mall ring is up and nothing in h.jobs is craftable, use spare raw/intermediate items in pockets
  -- to craft missing active-build, lookahead, or mall-waiting items in parallel with walking/building without starving bootstrap science.
  if st.outpost or not h._td_need or not (st.ring and st.ring.on) then return false end
  local keep, td_keys = {}, {}
  for n, q in pairs(h._td_need) do keep[n] = q; td_keys[#td_keys + 1] = n end
  table.sort(td_keys)
  if h.hot then for n in pairs(h.hot) do keep[n] = max(keep[n] or 0, cinv[n] or 0) end end
  keep.coal = max(keep.coal or 0, 50)
  local function safe_crafts(r)
    local lim = huge
    for ing, amt in pairs(r.i) do
      local prot = keep[ing]
      if prot and prot > 0 then
        local spare_i = (cinv[ing] or 0) - prot
        if spare_i < amt then return 0 end
        lim = min(lim, floor(spare_i / amt))
      end
    end
    return lim
  end
  -- First: items directly needed for active h.todo placements that are short in pocket
  for _, n in ipairs(td_keys) do
    local miss = h._td_need[n] - (cinv[n] or 0)
    local r = miss > 0 and rec[n]
    if r and r.hand then
      local lim = safe_crafts(r)
      if lim > 0 and start_craft(n, min(miss, lim * r.y), 3) then return true end
    end
  end
  -- Second: items the mall is waiting to produce, lookahead next-unit items, or starved mall jobs
  for _, n in ipairs(st.waiting or {}) do
    local r = rec[n]
    if r and r.hand and not SPACE_ITEM[n] and (cinv[n] or 0) < (prototypes.item[n].stack_size or 50) then
      local lim = safe_crafts(r)
      if lim > 0 and start_craft(n, min(r.y * 4, lim * r.y), 3) then return true end
    end
  end
  if h.ahead then
    local akeys = {}
    for n in pairs(h.ahead) do akeys[#akeys + 1] = n end
    table.sort(akeys)
    for _, n in ipairs(akeys) do
      local miss = h.ahead[n] - (cinv[n] or 0)
      local r = miss > 0 and rec[n]
      if r and r.hand and not SPACE_ITEM[n] then
        local lim = safe_crafts(r)
        if lim > 0 and start_craft(n, min(miss, lim * r.y), 3) then return true end
      end
    end
  end
  local now_t, starved = game.tick, {}
  local SHORT_ST = defines and defines.entity_status and defines.entity_status.item_ingredient_shortage
  for _, p in pairs(st.pairs or {}) do for s = 1, 2 do local c = p[s]; if c and c.job and c.m and c.m.valid and SHORT_ST and c.m.status == SHORT_ST and now_t - (c.job.t or now_t) > 300 then
    starved[c.job.item] = true
  end end end
  local skeys = {}
  for n in pairs(starved) do skeys[#skeys + 1] = n end
  table.sort(skeys)
  for _, n in ipairs(skeys) do
    local r = rec[n]
    if r and r.hand and not SPACE_ITEM[n] and (cinv[n] or 0) < (prototypes.item[n].stack_size or 50) then
      local lim = safe_crafts(r)
      if lim > 0 and start_craft(n, min(r.y * 4, lim * r.y), 3) then return true end
    end
  end
  return false
end
-- The game credits what a player crafts by hand to technologies that are earned by making something. This character has no player, so what it
-- has made is counted here, by the same rule.
local TRIGGER
function H.triggers(st)
  local h, f = st.hand, E.force()
  if not h.c.valid then return end
  if h.c.crafting_queue_size == 0 and h.making then h.crafted = h.crafted or {}; h.crafted[h.making[1]] = (h.crafted[h.making[1]] or 0) + h.making[2]; h.making = nil; h._tv = (h._tv or 0) + 1 end
  local tv = (h._tv or 0) * 65536 + (storage.age or 0)
  if st._trig_tv == tv then return end
  st._trig_tv = tv
  if not TRIGGER then
    TRIGGER = {}
    for n, t in pairs(prototypes.technology) do
      local g = t.research_trigger
      if g and g.type == "mine-entity" then
        local set = {}
        for _, e in pairs(g.entities or {g.entity}) do set[type(e) == "table" and e.name or e] = true end
        TRIGGER[#TRIGGER + 1] = {tech = n, mined = set}
      end
      if g and g.type == "capture-spawner" then TRIGGER[#TRIGGER + 1] = {tech = n, capture = true} end
      if g and g.type == "craft-item" then TRIGGER[#TRIGGER + 1] = {tech = n, item = type(g.item) == "table" and g.item.name or g.item, count = g.count or 1} end
    end
    table.sort(TRIGGER, function(a, b) return a.tech < b.tech end)
  end
  local rem = st._trig_rem
  if not rem then
    rem = {}
    local techs = f.technologies
    for i = 1, #TRIGGER do if not techs[TRIGGER[i].tech].researched then rem[#rem + 1] = i end end
    st._trig_rem = rem
  end
  if #rem == 0 then return end
  local crafted, mined, techs = h.crafted, h.mined, f.technologies
  local keep = {}
  for _, idx in ipairs(rem) do
    local g = TRIGGER[idx]
    local t = techs[g.tech]
    if not t.researched then
      local ok = false
      if g.capture then ok = h.captured or false
      elseif not g.mined then ok = (crafted and crafted[g.item] or 0) >= g.count
      elseif mined then for e in pairs(mined) do if g.mined[e] then ok = true; break end end end
      if ok then
        local open = true
        for _, p in pairs(t.prerequisites) do if not p.researched then open = false; break end end
        if open then t.researched = true else keep[#keep + 1] = idx end
      else keep[#keep + 1] = idx end
    end
  end
  st._trig_rem = keep
end
-- What the hands are on, as finished items to come.
function H.wip(st, wip)
  if st.hand.away or not st.hand.c.valid then return end
  local rec = MRP.recipes(st)
  for _, q in pairs(st.hand.c.crafting_queue or {}) do
    if not q.prerequisite and rec[q.recipe] then wip[q.recipe] = (wip[q.recipe] or 0) + q.count * rec[q.recipe].y end
  end
end

MRP.by_hand = H.wip

-- What an errand of its own may use (capture.lua).
local LEND = {go = go, walk = walk, halt = halt, give = give, count = count, alive = alive, bag = bag}
---------------------------------------------------------------- every tick
function H.tick(st)
  local h = st.hand
  local c, now = h.c, game.tick
  if h.away or not c.valid then return end
  -- on the way to a rocket nothing else matters
  if h.walk_to then
    if not h.goal then
      -- (`walk` is content with a tile and a half more: a chest in the way kept one engineer arriving beside a finished rocket for ever)
      if away(c, h.walk_to.x, h.walk_to.y) <= h.walk_to.r + 1.5 then h.there = true; return end
      go(st, h, h.walk_to.x, h.walk_to.y, h.walk_to.r)
    end
    walk(st, h)
    return
  end
  if st.capture and not st.outpost and now >= h.cool and not h.flee and not h.dig and Capture.tick(st, h, LEND) then h.doing = "capture"; return end
  if now % 60 == 0 then equip_gear(st, h) end
  if c.crafting_queue_size == 0 and now >= (h._craft_t or 0) then
    if not craft(st, h) then h._craft_t = now + 10 end
  end
  if now % 10 == 0 then
    -- where the time goes, for the log
    local w = h.dig and "dig " .. (h.dig.item or h.dig.n:find("tree") and "tree" or "rock") or h.goal and "walk " .. (h.doing or "") or now < h.cool and "work " .. (h.doing or "") or "idle"
    h.time = h.time or {}
    h.time[w] = (h.time[w] or 0) + 10
    if c.crafting_queue_size > 0 then h.time["(crafting)"] = (h.time["(crafting)"] or 0) + 10 end
  end
  -- a demolisher comes this way: drop everything and run for the base
  if st.outpost and now % 30 == 0 and not h.flee and danger(h, c.position.x, c.position.y, 32) then
    h.flee = true; h.dig, h.dig_e = nil, nil; c.mining_state = {mining = false}
    h.stats.fled = (h.stats.fled or 0) + 1
    local p = refuge(h)
    if p then go(st, h, p.x, p.y, 3) else go(st, h, st.base.x + 6, st.base.y + 8, 5) end
  end
  if h.flee then
    -- (still too close on arrival: on to the next place)
    if not h.goal or walk(st, h) then h.flee = nil; h.idle = now + 30 end
    return
  end
  -- a nest: turrets beside it do the shooting. Nobody there minds a visitor until the first shot. Then the eggs are picked up, and the turrets too.
  if h.dig and h.dig.n:find("spawner") then
    local x, s = h.dig_e, E.surface()
    local d = h.dig
    if not d.guns then
      d.at = d.at or h.stand_at or H.firm(s, d.x, d.y, c.position.x, c.position.y)
      if not (x and x.valid) or not d.at or now - d.t > 7200 then
        -- (no way there, or no ground for a turret: another one next time)
        if x and x.valid then
          spare_it(h, d.x, d.y)
          E.log{event = "nest", n = d.n, eggs = 0, took = now - d.t, why = "no way there"}
        end
        h.sites["pentapod-egg"] = nil
        h.dig, h.dig_e, h.goal = nil, nil, nil
        return
      end
      if away(c, d.at.x, d.at.y) > 4 then
        if not h.goal then go(st, h, d.at.x, d.at.y, 2.5) end
        walk(st, h)
        return
      end
      if h.goal then halt(h); h.goal = nil end
      d.guns, d.quiet, d.had = {}, now, count(h, "pentapod-egg")
      for _ = 1, min(GUNS, count(h, "gun-turret")) do
        local p = s.find_non_colliding_position("gun-turret", {d.at.x, d.at.y}, 6, 0.5)
        if p and ((p.x - d.x) ^ 2 + (p.y - d.y) ^ 2) ^ 0.5 > 17 then p = nil end
        local q = min(10, count(h, "firearm-magazine"))
        local g = p and q > 0 and s.create_entity{name = "gun-turret", position = p, force = E.force()}
        if g then give(h, "gun-turret", 1); g.insert{name = "firearm-magazine", count = q}; give(h, "firearm-magazine", q); d.guns[#d.guns + 1] = g end
      end
      h.cool = now + 60
      return
    end
    -- A second wave can arrive from beyond the nest. Keep the guns
    -- deployed through a quiet interval and check again before retrieval.
    if not d.check or now >= d.check then
      d.check = now + 15
      if x and x.valid or #foes(c.position.x, c.position.y, 30) > 0 then d.safe = nil
      else d.safe = d.safe or now end
    end
    if not d.safe or now - d.safe < 180 then
      if now - d.quiet < 5400 then return end
      -- Do not walk into a defended nest just because the timer expired.
      spare_it(h, d.x, d.y)
      h.sites["pentapod-egg"] = nil
      for _, g in ipairs(d.guns) do if g.valid then c.mine_entity(g, true) end end
      h.dig, h.dig_e, h.flee = nil, nil, true
      go(st, h, st.base.x + 6, st.base.y + 8, 5)
      return
    end
    if not d.loot then d.loot = now; h.mined = h.mined or {}; h.mined[d.n] = true; h._tv = (h._tv or 0) + 1; go(st, h, d.x, d.y, 2) end
    if h.goal and now - d.loot < 1200 then walk(st, h); return end
    for _, i in pairs(s.find_entities_filtered{type = "item-entity", position = {d.x, d.y}, radius = 14}) do
      if i.valid and i.stack.valid_for_read and i.stack.name == "pentapod-egg" then
        local q = c.insert{name = i.stack.name, count = i.stack.count}
        if q >= i.stack.count then i.destroy() elseif q > 0 then i.stack.count = i.stack.count - q end
      end
    end
    -- (what lies at the feet has been picked up on the way)
    d.got = count(h, "pentapod-egg") - d.had
    for _, g in ipairs(d.guns) do if g.valid then c.mine_entity(g, true) end end
    h.stats.nests = (h.stats.nests or 0) + 1
    E.log{event = "nest", n = d.n, eggs = d.got or 0, took = now - d.t}
    h.sites["pentapod-egg"] = nil
    h.dig, h.dig_e, h.goal = nil, nil, nil
    if (d.got or 0) > 0 then
      h.flee = true
      go(st, h, st.base.x + 6, st.base.y + 8, 5)
    end
    return
  end
  if h.dig then
    -- mining goes on until the tree falls or enough ore is in the bag
    local x = h.dig_e
    if not (x and x.valid) or h.dig.until_ and count(h, h.dig.item) >= h.dig.until_ or now - h.dig.t > (h.dig.limit or 3600) then
      -- a minute's walk and still not there, though it is close by or nobody has moved: something lies in between
      if x and x.valid and not h.dig.limit and not h.dig.since and now - h.dig.t > 3600 and (away(c, h.dig.x, h.dig.y) < 40 or away(c, h.dig.from[1], h.dig.from[2]) < 10) then
        spare_it(h, h.dig.x, h.dig.y)
      end
      -- a tree boxed in by what was built round it: it falls from where the engineer stands, or it would hold up that place for ever
      if x and x.valid and h.dig.limit then
        E.log{event = "felled", n = x.name, away = floor(away(c, x.position.x, x.position.y))}
        if not c.mine_entity(x, true) and x.valid then x.destroy() end
      end
      if not (x and x.valid) or x.type == "resource" and h.dig.until_ and count(h, h.dig.item) >= h.dig.until_ then h.mined = h.mined or {}; h.mined[h.dig.n] = true; h._tv = (h._tv or 0) + 1 end
      h.dig, h.dig_e = nil, nil
      c.mining_state = {mining = false}
      return
    end
    -- (a boulder is wider than a tree, and within reach from further off)
    local rock = x.name:find("^fulgoran%-ruin") or x.name:find("volcanic") or x.name:find("stromatolite") or x.type == "plant"
    if away(c, h.dig.x, h.dig.y) > (x.type == "resource" and 2.4 or rock and 6 or 2.6) then
      if not h.goal then go(st, h, h.dig.x, h.dig.y, x.type == "resource" and 2 or rock and 5 or 2.2) end
      walk(st, h)
      if now >= h.cool and now >= (h._wscan or 0) then if not work_here(st, h, true) then h._wscan = now + 4 end end
      return
    end
    if h.goal then halt(h); h.goal = nil end
    h.dig.since = h.dig.since or now
    c.update_selected_entity(x.position)
    if c.selected == x and (x.type == "resource" or now - h.dig.since < 600) then
      c.mining_state = {mining = true, position = x.position}
      if now >= h.cool and now >= (h._wscan or 0) then if not work_here(st, h, true) then h._wscan = now + 4 end end
    elseif now - h.dig.since > 60 * (x.prototype.mineable_properties.mining_time or 1) / 0.5 then
      -- something else covers it: the same time, without the cursor
      -- (ore that cannot be picked is left for good: the nearest tile was the same one again every time, and an engineer stood before it for two hundred thousand ticks)
      if x.type == "resource" then spare_it(h, x.position.x, x.position.y); h.sites[h.dig.item] = nil else h.mined = h.mined or {}; h.mined[x.name] = true; h._tv = (h._tv or 0) + 1; c.mine_entity(x, true) end
      h.dig, h.dig_e = nil, nil
      c.mining_state = {mining = false}
    end
    return
  end
  if h.goal then
    local pos = c.position
    local cx, cy = pos.x, pos.y
    if walk(st, h, cx, cy) then h.idle = nil
    elseif now >= h.cool and now >= (h._wscan or 0) then if not work_here(st, h, true, cx, cy) then h._wscan = now + 4 end end
    return
  end
  if now < h.cool then return end
  if h.idle and now < h.idle then return end
  local pos = c.position
  local cx, cy = pos.x, pos.y
  if work_here(st, h, false, cx, cy) then h.stand = nil; return end
  if h.dig then return end
  local b = decide(st, h, cx, cy)
  h.doing = b and b.what or "idle"
  if not b then h.idle = now + 30; return end
  if b.what:sub(1, 3) == "dig" then
    local n = b.what:sub(5)
    local x = h.sites[n]
    chop(h, x)
    if x.type == "resource" then h.dig.item, h.dig.until_ = n, count(h, n) + min(15, max(5, (h.need[n] or 0) - count(h, n))) end
    return
  end
  local stop_r = b.what == "build" and 3.5 or 7
  if ((cx - b.x) ^ 2 + (cy - b.y) ^ 2) ^ 0.5 <= stop_r + 0.5 then
    -- in reach already and still nothing to do: look somewhere else for a while
    if H.in_vain(h, b, now) then E.log{event = "in_vain", what = b.what, x = floor(b.x), y = floor(b.y)} else h.idle = now + 20 end
    return
  end
  h.stand = nil
  go(st, h, b.x, b.y, stop_r)
end
return H
