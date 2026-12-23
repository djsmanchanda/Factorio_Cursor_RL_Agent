-- Path: forge/belt/hand.lua | Purpose: The engineer: a character that walks, mines, crafts, fuels, carries and builds, as a player would.
--
-- A new game has no robots. The director still lays out blueprints, marks and orders; one engineer carries them out with the game's own
-- means: real walking on real paths, hand crafting and mining at their real speed, ten tiles of reach, eighty slots, and items that
-- come out of its own pockets. Each decision goes to the place with the most work for the time it takes to get there, and whatever
-- lies within reach on the way is done in passing.
local E = require("engine")
local MRP = require("mrp")
local K = require("tech")
local H = {}
local floor, abs, max, min, ceil, huge = math.floor, math.abs, math.max, math.min, math.ceil, math.huge
local CHEST, FUEL = defines.inventory.chest, defines.inventory.fuel
local STEP = 0.15                 -- tiles a tick, the game's own running speed
local REACH = 9.4                 -- the game allows ten to the edge of a thing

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
local function bag(q, x) return q.furnace and x.get_output_inventory() or x.get_inventory(CHEST) end
-- Every item the engineer holds or can fetch.
function H.stock(st)
  local o, h = {}, st.hand
  local function add(inv) for _, i in pairs(inv.get_contents()) do o[i.name] = (o[i.name] or 0) + i.count end end
  add(h.c.get_main_inventory())
  h.kept = {}
  for _, q in ipairs(h.out) do local x = alive(q); if x then
    add(bag(q, x))
    if q.store then for _, i in pairs(bag(q, x).get_contents()) do h.kept[i.name] = (h.kept[i.name] or 0) + i.count end end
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
      if x.type == "mining-drill" and x.burner or x.type == "furnace" and x.burner or x.type == "boiler" then h.burn[#h.burn + 1] = {ent = e, x = e.x, y = e.y, boiler = x.type == "boiler", unit = u.id} end
      if x.type == "furnace" and (u.kind == "cell" or u.kind == "smithy") then h.out[#h.out + 1] = {ent = e, x = e.x, y = e.y, furnace = true} end
      if (x.type == "container" or x.type == "logistic-container") and role ~= "requester-chest" and not e.bunker then h.out[#h.out + 1] = {ent = e, x = e.x, y = e.y, store = e.store} end
      if u.kind == "smithy" then h.smith = h.smith or {}; h.smith[#h.smith + 1] = {ent = e, x = e.x, y = e.y} end
      if e.pit then h.pits = (h.pits or 0) + 1 end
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
  if not h or e.id ~= h.asked then return end
  h.asked = nil
  if e.path then
    h.path, h.leg = {}, 1
    for i, q in ipairs(e.path) do h.path[i] = {q.position.x, q.position.y} end
    h.mark = {h.c.position.x, h.c.position.y, game.tick}
  elseif h.goal then h.lost = true end
end
-- Boxed in, or no way there: after the time the walk would have taken the engineer turns up at the goal. Rare, and counted.
local function squeeze(st, h, x, y)
  local p = E.surface().find_non_colliding_position("character", {x, y}, 12, 0.5)
  if p then
    E.log{event = "squeeze", from = {floor(h.c.position.x), floor(h.c.position.y)}, to = {floor(p.x), floor(p.y)}, goal = h.final and {floor(h.final.x), floor(h.final.y)}, doing = h.doing}
    h.cool = game.tick + ceil(away(h.c, p.x, p.y) / STEP)
    h.c.teleport(p); h.stats.squeezed = h.stats.squeezed + 1
  end
  h.path, h.lost, h.tries = nil, nil, 0
  h.goal = h.goal and h.goal.leg and h.final or nil
end
local DIR8 = {[0] = 4, 6, 8, 10, 12, 14, 0, 2}
-- One step. Returns true when the goal is within its radius.
local function walk(st, h)
  local c, g = h.c, h.goal
  if away(c, g.x, g.y) <= g.r then
    if g.leg then h.path = nil; ask(st, h); return end
    halt(h); h.goal = nil; return true
  end
  if h.lost then
    h.lost = nil; h.tries = h.tries + 1
    if h.tries > 2 then squeeze(st, h, g.x, g.y); return not h.goal end
    -- the middle of the mall is only within reach from the lanes beside it
    h.final.r = min(9.2, h.final.r + 2.2); ask(st, h); return
  end
  if not h.path then
    if not h.asked then ask(st, h) elseif game.tick - h.ask_t > 900 then h.asked = nil; h.lost = true end
    return
  end
  local wp = h.path[h.leg]
  while wp and abs(wp[1] - c.position.x) < 0.3 and abs(wp[2] - c.position.y) < 0.3 do h.leg = h.leg + 1; wp = h.path[h.leg] end
  if not wp then h.path = nil; if away(c, g.x, g.y) <= g.r + 1.5 then if g.leg then ask(st, h); return end halt(h); h.goal = nil; return true end ask(st, h); h.tries = h.tries + 1; if h.tries > 4 then squeeze(st, h, g.x, g.y) end return end
  local dx, dy = wp[1] - c.position.x, wp[2] - c.position.y
  local d
  if abs(dx) < 0.12 then d = dy > 0 and 8 or 0 elseif abs(dy) < 0.12 then d = dx > 0 and 4 or 12
  else d = DIR8[floor(math.atan2(dy, dx) / (math.pi / 4) + 0.5) % 8] end
  c.walking_state = {walking = true, direction = d}
  h.stats.walked = h.stats.walked + STEP
  if game.tick - h.mark[3] >= 45 then
    if abs(c.position.x - h.mark[1]) + abs(c.position.y - h.mark[2]) < 0.8 then
      h.tries = h.tries + 1; h.path = nil
      if h.tries > 3 then squeeze(st, h, wp[1], wp[2]); h.goal = g end
      if h.goal then ask(st, h) end
    end
    h.mark = {c.position.x, c.position.y, game.tick}
  end
end

---------------------------------------------------------------- plan: what is needed, by whom
local SMELT = {{gives = "iron-plate", takes = "iron-ore", n = 1, early = true}, {gives = "steel-plate", takes = "iron-plate", n = 5}, {gives = "stone-brick", takes = "stone", n = 2}}
local CARRY = {["iron-plate"] = 400, ["copper-plate"] = 300, ["steel-plate"] = 200, ["stone-brick"] = 200, stone = 100, coal = 200, ["transport-belt"] = 400, ["iron-gear-wheel"] = 200, ["electronic-circuit"] = 200, wood = 50}
local function carry(n) return CARRY[n] or prototypes.item[n].stack_size end
-- What is worth taking along in passing. What the store chests hold counts too: taps would be emptied into them for ever, and science starved.
local function spare(h, n, mine) return max(0, carry(n) - mine - (h.kept and h.kept[n] or 0)) end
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
function H.plan(st)
  local h, s = st.hand, E.surface()
  local pocket = {}
  for _, i in pairs(h.c.get_main_inventory().get_contents()) do pocket[i.name] = i.count end
  h.pocket = pocket
  local need, todo = {}, {}
  local function want(n, q) need[n] = (need[n] or 0) + q end
  -- the list of what is to be done is long and changes little: most passes only cross off
  local sig = #st.active .. ":" .. (st.active[#st.active] or 0)
  h.pass = (h.pass or 0) + 1
  local same = sig == h.sig and h.pass % 6 ~= 0
  h.sig = sig
  if same then for _, q in ipairs(h.todo) do if not q.gone then todo[#todo + 1] = q; if q.item then want(q.item, q.t == "mods" and q.q.slots or q.t == "load" and q.l.q or 1) end end end end
  for k, id in ipairs(same and {} or st.active) do
    local u, n0 = st.units[id], #todo
    if u.remove then for _, e in pairs(u.remove) do local x = s.find_entity(e.n, {e.x, e.y}); if x then todo[#todo + 1] = {t = "mine", e = e, x = e.x, y = e.y, k = k} end end end
    if u.mods then
      for _, q in ipairs(u.mods) do
        local m = s.find_entity(q.n, {q.x, q.y})
        local lack = m and q.slots - m.get_module_inventory().get_item_count(u.item) or 0
        if lack > 0 then todo[#todo + 1] = {t = "mods", q = q, item = u.item, x = q.x, y = q.y, k = k}; want(u.item, lack) end
      end
    end
    if u.load and u.load.q > 0 then todo[#todo + 1] = {t = "load", l = u.load, item = u.load.n, x = u.load.x, y = u.load.y, k = 1}; want(u.load.n, u.load.q) end
    for _, e in pairs(u.ents) do if not (e.e and e.e.valid) then
      todo[#todo + 1] = {t = u.swap and "swap" or "build", e = e, item = e.item or e.n, x = e.x, y = e.y, k = k}
      want(e.item or e.n, 1)
    end end
    for i = n0 + 1, #todo do todo[i].old = u.placed end
  end
  for _, p in pairs(st.pairs) do if p.req and p.req.valid then
    local inv = p.req.get_inventory(CHEST)
    p.lacks = nil
    for n, q in pairs(p.want or {}) do
      local d = q - inv.get_item_count(n)
      if d > 0 then p.lacks = p.lacks or {}; p.lacks[n] = d; want(n, d) end
    end
  end end
  for _, l in ipairs(st.pilot and st.pilot.labs or {}) do for n, q in pairs(st.pilot.feed or {}) do
    local x = alive({ent = l})
    if x then local d = q - x.get_inventory(defines.inventory.lab_input).get_item_count(n); if d > 0 then want(n, d) end end
  end end
  -- coal in the pockets for a round of refuelling, more as there is more to fuel
  local low = 0
  for _, q in ipairs(h.burn) do if not q.boiler then low = low + 1 end end
  h.bin = (st.stock_seen and st.stock_seen.coal or 0) > 5 * low + 60 and 200 or 25
  for _, b in ipairs(h.bunker or {}) do local x = alive({ent = b.ent}); if x then want("coal", max(0, h.bin - x.get_inventory(CHEST).get_item_count("coal"))) end end
  h.full = max(3, min(20, floor((st.stock_seen and st.stock_seen.coal or 0) / max(1, low))))
  -- (until a drill brings it, every piece of coal is two seconds of digging)
  local plenty = (st.stock_seen and st.stock_seen.coal or 0) > 5 * low + 20
  want("coal", plenty and min(400, 5 * low + 5) or 3 * low + 3)
  h.low = plenty and 0 or low
  -- small poles are made of wood: a tree or two in reserve while they are the only ones
  if K.locked("medium-electric-pole") and not K.locked("small-electric-pole") and (pocket.wood or 0) < 6 then want("wood", 10) end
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
  for i, j in ipairs(st.by_hand or {}) do if i <= 8 then
    h.jobs[i] = j
    explode(st, rec, j.item, j.n, have, raw, 0)
    -- what the very next piece lacks comes before anything else
    if not h.first and next(raw) then h.first = {}; for n in pairs(raw) do h.first[n] = true end end
  end end
  for n, q in pairs(raw) do want(n, min(q, 200)) end
  h.need, h.todo = need, todo
  -- what has been missing for a while counts for more and more: two hundred fires always have something to say, and a full chest has to wait for ever
  h.since = h.since or {}
  for n, q in pairs(need) do h.since[n] = st.lab_up and (pocket[n] or 0) < q and (h.since[n] or game.tick) or nil end
  for n in pairs(h.since) do if not need[n] then h.since[n] = nil end end
  -- what the platform waits for goes where robots find it
  local o = st.robots_up and st.orbit
  h.ship = o and (o.step == "starter" and {["space-platform-starter-pack"] = 1} or o.step == "build" and o.want) or nil
  -- full pockets and full chests: another one beside them
  if slots(h) < 14 and (h.store_t or 0) < game.tick then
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
  end
end

---------------------------------------------------------------- doing
local function give(h, n, q) return h.c.remove_item{name = n, count = q} end
local function count(h, n) return h.c.get_main_inventory().get_item_count(n) end
local function put(h, x, n, q)
  q = min(q, count(h, n))
  if q <= 0 then return 0 end
  local d = x.insert{name = n, count = q}
  if d > 0 then give(h, n, d) end
  return d
end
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
local function chop(h, x) h.dig = {x = x.position.x, y = x.position.y, n = x.name, t = game.tick}; h.dig_e = x end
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
    if s.find_entity(e.n, {e.x, e.y}) then q.gone = true; return false end
    g = s.create_entity{name = "entity-ghost", inner_name = e.n, position = {e.x, e.y}, direction = e.d, force = E.force(), type = e.io}
    if not g then return put_off(q, "no blueprint", {{e.x - 1, e.y - 1}, {e.x + 1, e.y + 1}}) end
  end
  local box = g.bounding_box
  for _, o in pairs(s.find_entities_filtered{area = box, type = {"tree", "simple-entity"}}) do chop(h, o); h.dig.limit = 900; return true end
  if h.c.position.x > box.left_top.x - 0.3 and h.c.position.x < box.right_bottom.x + 0.3 and h.c.position.y > box.left_top.y - 0.3 and h.c.position.y < box.right_bottom.y + 0.3 then
    -- the game moves a player out of the way of what is built
    g.destroy()
    local p = s.find_non_colliding_position("character", {box.right_bottom.x + 1, box.right_bottom.y + 1}, 8, 0.5)
    if p then h.c.teleport(p) end
    g = s.create_entity{name = "entity-ghost", inner_name = e.n, position = {e.x, e.y}, direction = e.d, force = E.force(), type = e.io}
    if not g then return put_off(q, "stood on it", box) end
  end
  local _, x = g.revive{raise_revive = false}
  if not x then return put_off(q, "blocked", box) end
  give(h, q.item, 1)
  e.e, q.gone = x, true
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
  H.replaced(st, e, new)
  h.stats.built = h.stats.built + 1
  h.cool = game.tick + st.cfg.scratch.build
  return true
end
function ACT.mine(st, h, q)
  local x = E.surface().find_entity(q.e.n, {q.e.x, q.e.y})
  if not x then q.gone = true; return false end
  if slots(h) < 3 or not h.c.mine_entity(x, false) then return put_off(q, "pockets full") end
  q.gone, q.e.dead = true, true
  h.stats.mined = h.stats.mined + 1
  h.cool = game.tick + 18
  return true
end
function ACT.mods(st, h, q)
  local m = E.surface().find_entity(q.q.n, {q.q.x, q.q.y})
  if not m then q.gone = true; return false end
  local inv = m.get_module_inventory()
  for _, g in pairs(E.surface().find_entities_filtered{name = "item-request-proxy", position = {q.x, q.y}, radius = 0.6}) do g.destroy() end
  local d = inv.insert{name = q.item, count = min(q.q.slots, count(h, q.item))}
  if d > 0 then give(h, q.item, d) end
  if inv.get_item_count(q.item) >= q.q.slots then q.gone = true end
  h.cool = game.tick + 10
  return d > 0
end

-- Robots into a roboport.
function ACT.load(st, h, q)
  local x = E.surface().find_entity("roboport", {q.x, q.y})
  if not x then q.skip = game.tick + 300; return false end
  local d = put(h, x, q.l.n, q.l.q)
  q.l.q = q.l.q - d
  if q.l.q <= 0 then q.gone = true end
  h.cool = game.tick + 6
  if d == 0 then q.skip = game.tick + 300 end
  return d > 0
end
-- One thing within reach, or nothing. Called again as soon as the hands are free.
local function work_here(st, h, moving)
  local c, now = h.c, game.tick
  local px, py = c.position.x, c.position.y
  local function near(q) return abs(q.x - px) < REACH and abs(q.y - py) < REACH and (q.x - px) ^ 2 + (q.y - py) ^ 2 <= REACH * REACH end
  -- the mall: parts in, leftovers out
  for _, p in pairs(st.pairs) do if p.req and p.req.valid and near(p.at) then
    -- a silo takes 2,500 parts, an hour's work for the inserter: big lots go straight into the machine
    for i = 1, 2 do local m = p[i] and p[i].job and p[i].m; if m and m.valid then
      for n, a in pairs(p[i].job.i) do if a >= 100 and count(h, n) > 0 then
        local d = MRP.remaining(p[i])[n]
        local k = d and put(h, m, n, d) or 0
        if k > 0 then
          if p.lacks and p.lacks[n] then p.lacks[n] = p.lacks[n] > k and p.lacks[n] - k or nil end
          h.cool = now + 6; return true
        end
      end end
    end end
    if p.lacks then for n, d in pairs(p.lacks) do
      local k = put(h, p.req, n, d)
      if k > 0 then p.lacks[n] = d > k and d - k or nil; h.cool = now + 6; if not next(p.lacks) then p.lacks = nil end return true end
    end end
    if not moving and p.want and (p.swept or 0) < now - 600 and slots(h) > 6 then
      p.swept = now
      local inv = p.req.get_inventory(CHEST)
      for _, i in pairs(inv.get_contents()) do if not p.want[i.name] then
        local k = c.insert{name = i.name, count = i.count}
        if k > 0 then inv.remove{name = i.name, count = k}; h.cool = now + 6; return true end
      end end
    end
  end end
  for _, l in ipairs(st.pilot and st.pilot.labs or {}) do if near(l) then
    local x = alive({ent = l})
    if x then
      local inv = x.get_inventory(defines.inventory.lab_input)
      for n, q in pairs(st.pilot.feed or {}) do
        local d = q - inv.get_item_count(n)
        if d > 0 and d >= min(q, 3) and put(h, x, n, d) > 0 then h.cool = now + 6; return true end
      end
    end
  end end
  for _, q in ipairs(h.burn) do if near(q) and (q.look or 0) <= now then
    local x = alive(q)
    q.look = now + 240
    if x then
      local inv = x.get_fuel_inventory()
      local f = inv and inv.get_item_count() or 99
      local full = q.boiler and 20 or h.full
      -- boilers on a belt look after themselves once they run
      if f < (q.boiler and 2 or full * 0.6) and put(h, x, count(h, "coal") > 0 and "coal" or "wood", full - f) > 0 then h.cool = now + 5; return true end
    end
  end end
  if h.melt then for _, q in ipairs(h.smith) do if near(q) and (q.busy or 0) <= now then
    local x = alive(q)
    if x then
      local inv = x.get_inventory(defines.inventory.crafter_input)
      local i = inv.get_contents()[1]
      q.busy = now + 180
      for _, m in ipairs(h.melt) do
        if m.n > 0 and (not i or i.name == m.takes and i.count < 20) and count(h, m.takes) >= 5 then
          local k = put(h, x, m.takes, min(50, ceil(m.n)))
          if k > 0 then m.n = m.n - k; h.cool = now + 6; return true end
        end
      end
    end
  end end end
  for _, b in ipairs(h.bunker or {}) do if near(b) and (b.look or 0) <= now then
    b.look = now + 240
    local x = alive(b)
    if x and count(h, "coal") > 5 and put(h, x, "coal", min(count(h, "coal") - 5, h.bin - x.get_item_count("coal"))) > 0 then h.cool = now + 6; return true end
  end end
  local free = slots(h)
  for _, q in ipairs(h.out) do if near(q) and (q.look or 0) <= now then
    q.look = now + 120
    local x = alive(q)
    if x then
      local inv = bag(q, x)
      for _, i in pairs(inv.get_contents()) do
        local mine = count(h, i.name)
        local lack = (h.need[i.name] or 0) - mine
        local top = max(lack, (q.store or h.ship and h.ship[i.name]) and 0 or free > 14 and spare(h, i.name, mine) or 0)
        local k = min(i.count, top)
        if k > 0 and (free > 2 or mine > 0) then
          k = c.insert{name = i.name, count = k}
          if k > 0 then inv.remove{name = i.name, count = k}; q.look = now; h.cool = now + 6; return true end
        end
      end
      if q.store and h.ship and x.type ~= "container" then for n in pairs(h.ship) do
        local rest = count(h, n) - (h.need[n] or 0)
        if rest > 0 and put(h, x, n, rest) > 0 then q.look = now; h.cool = now + 6; return true end
      end end
      if q.store and free < 16 then
        for _, i in pairs(c.get_main_inventory().get_contents()) do
          local rest = i.count - max(h.need[i.name] or 0, min(carry(i.name), prototypes.item[i.name].stack_size) * (h.need[i.name] and 1 or 0))
          if rest > 0 then local k = put(h, x, i.name, rest); if k > 0 then q.look = now; h.cool = now + 6; return true end end
        end
      end
    end
  end end
  local best
  for _, q in ipairs(h.todo) do
    if not q.gone and (q.e and q.e.skip or q.skip or 0) <= now and near(q) and (q.t == "mine" or count(h, q.item) > 0) and not (moving and q.e and q.e.over) then
      if not best or q.k < best.k then best = q end
      if best.k == 1 then break end
    end
  end
  if best then return ACT[best.t](st, h, best) end
end

---------------------------------------------------------------- deciding
-- By hand from the ground: what nobody delivers yet. Trees and rocks count too.
local ORE = {coal = "coal", stone = "stone", ["iron-ore"] = "iron-ore"}
local function dig_site(st, h, n)
  local s, c = E.surface(), h.c
  local best, bd
  local function look(list, bonus) for _, x in pairs(list) do local d = away(c, x.position.x, x.position.y) - bonus; if not bd or d < bd then best, bd = x, d end end end
  if n == "wood" then look(s.find_entities_filtered{type = "tree", position = c.position, radius = 60, limit = 300}, 0); if not best then look(s.find_entities_filtered{type = "tree", position = c.position, radius = 200, limit = 2000}, 0) end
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
        local free = true
        for _, o in pairs(s.find_entities_filtered{position = x.position, force = "player"}) do if o.type ~= "character" then free = false end end
        if free then best, bd = x, list[i][1]; break end
      end
    end end
  end
  return best
end
local function decide(st, h)
  local c, now = h.c, game.tick
  -- the pockets are looked through once per decision, not once per blueprint
  local bags, inv = {}, h.c.get_main_inventory()
  local function count(_, n) local q = bags[n]; if not q then q = inv.get_item_count(n); bags[n] = q end return q end
  local best, bs
  local function offer(x, y, value, what, work)
    local v = value / (max(0, away(c, x, y) - 7) / STEP + 60 + (work or 0))
    if not bs or v > bs then best, bs = {x = x, y = y, what = what}, v end
  end
  local function cell(x, y) return floor(x / 12) * 4096 + floor(y / 12) end
  local coal = count(h, "coal") + count(h, "wood")
  -- fires that go out
  local spots = {}
  if coal > 0 then for _, q in ipairs(h.burn) do if (q.look or 0) <= now then
    local x = alive(q)
    local inv = x and x.get_fuel_inventory()
    local f = inv and inv.get_item_count() or 9
    if f <= (q.boiler and 0 or 1) and not (q.boiler and q.unit ~= h.plant and coal < 20) then
      local k = cell(q.x, q.y)
      spots[k] = spots[k] or {q.x, q.y, 0}
      spots[k][3] = spots[k][3] + (f == 0 and 150 or 20)
    end
  end end end
  for _, b in ipairs(h.bunker or {}) do
    local x = (b.look or 0) <= now and alive(b)
    if x and count(h, "coal") > 10 then local f = x.get_item_count("coal"); if f < h.bin / 2 then offer(b.x, b.y, f < 8 and 300 or 60, "bunker") end end
  end
  for _, q in pairs(spots) do offer(q[1], q[2], q[3], "fuel") end
  if h.melt then for _, m in ipairs(h.melt) do if m.n >= 5 and count(h, m.takes) >= 10 then
    for _, q in ipairs(h.smith) do if (q.busy or 0) <= now then local x = alive(q); if x and x.get_inventory(defines.inventory.crafter_input).get_item_count() < 5 then offer(q.x, q.y, 60, "smithy"); break end end end
  end end end
  for _, p in pairs(st.pairs) do if p.lacks then
    for n in pairs(p.lacks) do if count(h, n) > 0 then
      local wait = false
      for i = 1, 2 do if p[i] and p[i].job and not p[i].m.is_crafting() then wait = true end end
      offer(p.at.x, p.at.y, wait and 90 or 40, "mall"); break
    end end
  end end
  for _, l in ipairs(st.pilot and st.pilot.labs or {}) do
    local x = alive({ent = l})
    if x then for n, q in pairs(st.pilot.feed or {}) do if count(h, n) > 0 and x.get_inventory(defines.inventory.lab_input).get_item_count(n) < 1 and q > 0 then offer(l.x, l.y, 100, "labs"); break end end end
  end
  -- blueprints, marks and orders
  spots = {}
  for _, q in ipairs(h.todo) do if not q.gone and (q.e and q.e.skip or q.skip or 0) <= now and (q.t == "mine" or count(h, q.item) > 0) then
    local k = cell(q.x, q.y)
    local o = spots[k]
    if not o then o = {q.x, q.y, 0, now}; spots[k] = o end
    if (q.old or now) < o[4] then o[4] = q.old end
    if o[3] < 200 then o[3] = o[3] + (q.k <= 3 and 12 or 5) end
  end end
  -- with most of the parts in the bag it is time to go and use them up: a trip for a handful costs as much as one for a hundred
  local ready, all = 0, 0
  for _, q in ipairs(h.todo) do if not q.gone and q.t ~= "mine" then all = all + 1; if count(h, q.item) > 0 then ready = ready + 1 end end end
  local go_out = ready >= st.cfg.scratch.trip and ready >= 0.6 * all or ready > 0 and h.out_on
  h.out_on = go_out and ready > 5
  -- (one pole at the far end of the line never pays; after two minutes it counts for more the longer it waits)
  for _, q in pairs(spots) do offer(q[1], q[2], (q[3] + 20) * (go_out and st.cfg.scratch.keen or 1) + min(3000, max(0, now - q[4] - 7200) / 15), "build") end
  -- fetching: first what is missing, then what piles up
  spots = {}
  local seen, free = {}, slots(h)
  for _, q in ipairs(h.out) do
    local x = (q.look or 0) <= now and alive(q)
    if x then for _, i in pairs(bag(q, x).get_contents()) do
      local mine = count(h, i.name)
      local lack = (h.need[i.name] or 0) - mine
      seen[i.name] = (seen[i.name] or 0) + i.count
      -- (with full pockets there is no point in going)
      local takes = free > 2 or mine % prototypes.item[i.name].stack_size > 0
      local v = lack > 0 and not takes and 0 or lack > 0 and (70 + min(1500, (now - (h.since and h.since[i.name] or now)) / 4)) * min(1, i.count / min(lack, 50)) or not q.store and free > 14 and spare(h, i.name, mine) > 0 and (q.furnace and i.count >= 30 and 12 or i.count >= 200 and 10) or 0
      if v > 0 then local k = cell(q.x, q.y); spots[k] = spots[k] or {q.x, q.y, 0}; spots[k][3] = max(v, min(160, spots[k][3] + v)) end
    end end
  end
  for _, q in pairs(spots) do offer(q[1], q[2], q[3], "fetch") end
  local ship = false
  for n in pairs(h.ship or {}) do ship = ship or count(h, n) > (h.need[n] or 0) end
  if ship then for _, q in ipairs(h.out) do if q.store then
    local x = alive(q)
    if x and x.type ~= "container" and x.get_inventory(CHEST).count_empty_stacks() > 0 then offer(q.x, q.y, 200, "ship") end
  end end end
  if free < 12 then for _, q in ipairs(h.out) do if q.store then local x = alive(q); if x and x.get_inventory(CHEST).count_empty_stacks() > 0 then offer(q.x, q.y, free <= 2 and 3000 or 150, "unload") end end end end
  -- By hand from the ground, when nothing gives it. Five pieces of coal keep a drill and its furnace going for two minutes, which is worth more
  -- than the ore one could dig meanwhile: fires first, then what the next piece lacks, ore last.
  local function VALUE(n)
    if n == "coal" then return coal < max(3, h.low or 0) and 200 or 15 end
    if n == "iron-ore" then return h.first and h.first["iron-plate"] and 50 or 10 end
    return h.first and h.first[n] and 250 or 15
  end
  for _, n in ipairs{"coal", "stone", "wood", "iron-ore"} do
    local lack = (h.need[n] or 0) - count(h, n)
    -- with drills on it, coal is only dug by hand when the pockets are empty
    if n == "coal" and (h.pits or 0) >= 2 then lack = coal < 3 and min(lack, 8) or 0 end
    if lack > 0 and (seen[n] or 0) < min(lack, 10) then
      local spot = h.sites and h.sites[n]
      if not (spot and spot.valid) then h.sites = h.sites or {}; spot = dig_site(st, h, n); h.sites[n] = spot end
      -- two seconds a piece; a tree or a rock falls sooner
      if spot then offer(spot.position.x, spot.position.y, VALUE(n), "dig " .. n, spot.type == "resource" and 120 * min(15, lack) or 60) end
    end
  end
  return best
end

---------------------------------------------------------------- hand crafting
local function craft(st, h)
  if h.c.crafting_queue_size > 0 then return end
  local rec = MRP.recipes(st)
  for _, j in ipairs(h.jobs) do
    if j.n > 0 and rec[j.item] then
      local k = min(ceil(j.n / rec[j.item].y), h.c.get_craftable_count(j.item), max(1, ceil(6 / rec[j.item].t)))
      if k > 0 then
        k = h.c.begin_crafting{recipe = j.item, count = k, silent = true}
        if k > 0 then
          j.n = j.n - k * rec[j.item].y
          h.crafted = h.crafted or {}
          if h.making then h.crafted[h.making[1]] = (h.crafted[h.making[1]] or 0) + h.making[2] end
          h.making = {j.item, k * rec[j.item].y}
          return
        end
      end
    end
  end
end
-- The game credits what a player crafts by hand to technologies that are earned by making something. This character has no player, so what it
-- has made is counted here, by the same rule.
local TRIGGER
function H.triggers(st)
  local h, f = st.hand, E.force()
  if h.c.crafting_queue_size == 0 and h.making then h.crafted = h.crafted or {}; h.crafted[h.making[1]] = (h.crafted[h.making[1]] or 0) + h.making[2]; h.making = nil end
  if not TRIGGER then
    TRIGGER = {}
    for n, t in pairs(prototypes.technology) do
      local g = t.research_trigger
      if g and g.type == "craft-item" then TRIGGER[#TRIGGER + 1] = {tech = n, item = type(g.item) == "table" and g.item.name or g.item, count = g.count or 1} end
    end
    table.sort(TRIGGER, function(a, b) return a.tech < b.tech end)
  end
  for _, g in ipairs(TRIGGER) do if ((h.crafted or {})[g.item] or 0) >= g.count then
    local t = f.technologies[g.tech]
    if not t.researched then
      local open = true
      for _, p in pairs(t.prerequisites) do open = open and p.researched end
      if open then t.researched = true end
    end
  end end
end
-- What the hands are on, as finished items to come.
function H.wip(st, wip)
  local rec = MRP.recipes(st)
  for _, q in pairs(st.hand.c.crafting_queue or {}) do
    if not q.prerequisite and rec[q.recipe] then wip[q.recipe] = (wip[q.recipe] or 0) + q.count * rec[q.recipe].y end
  end
end

MRP.by_hand = H.wip

---------------------------------------------------------------- every tick
function H.tick(st)
  local h = st.hand
  local c, now = h.c, game.tick
  if not c.valid then return end
  if now % 10 == 0 then
    craft(st, h)
    -- where the time goes, for the log
    local w = h.dig and "dig " .. (h.dig.item or h.dig.n:find("tree") and "tree" or "rock") or h.goal and "walk " .. (h.doing or "") or now < h.cool and "work " .. (h.doing or "") or "idle"
    h.time = h.time or {}
    h.time[w] = (h.time[w] or 0) + 10
    if c.crafting_queue_size > 0 then h.time["(crafting)"] = (h.time["(crafting)"] or 0) + 10 end
  end
  if h.dig then
    -- mining goes on until the tree falls or enough ore is in the bag
    local x = h.dig_e
    if not (x and x.valid) or h.dig.until_ and count(h, h.dig.item) >= h.dig.until_ or now - h.dig.t > (h.dig.limit or 3600) then
      -- a tree boxed in by what was built round it: it falls from where the engineer stands, or it would hold up that place for ever
      if x and x.valid and h.dig.limit then
        E.log{event = "felled", n = x.name, away = floor(away(c, x.position.x, x.position.y))}
        if not c.mine_entity(x, true) and x.valid then x.destroy() end
      end
      h.dig, h.dig_e = nil, nil
      c.mining_state = {mining = false}
      return
    end
    if away(c, h.dig.x, h.dig.y) > (x.type == "resource" and 2.4 or 2.6) then
      if not h.goal then go(st, h, h.dig.x, h.dig.y, x.type == "resource" and 2 or 2.2) end
      walk(st, h)
      return
    end
    if h.goal then halt(h); h.goal = nil end
    h.dig.since = h.dig.since or now
    c.update_selected_entity(x.position)
    if c.selected == x and (x.type == "resource" or now - h.dig.since < 600) then c.mining_state = {mining = true, position = x.position}
    elseif now - h.dig.since > 60 * (x.prototype.mineable_properties.mining_time or 1) / 0.5 then
      -- something else covers it: the same time, without the cursor
      if x.type == "resource" then h.sites[h.dig.item] = nil else c.mine_entity(x, true) end
      h.dig, h.dig_e = nil, nil
      c.mining_state = {mining = false}
    end
    return
  end
  if h.goal then
    if walk(st, h) then h.idle = nil
    elseif now >= h.cool and now % 6 == 0 then work_here(st, h, true) end
    return
  end
  if now < h.cool then return end
  if h.idle and now < h.idle then return end
  if work_here(st, h) then return end
  if h.dig then return end
  local b = decide(st, h)
  h.doing = b and b.what or "idle"
  if not b then h.idle = now + 30; return end
  if b.what:sub(1, 3) == "dig" then
    local n = b.what:sub(5)
    local x = h.sites[n]
    chop(h, x)
    if x.type == "resource" then h.dig.item, h.dig.until_ = n, count(h, n) + min(15, max(5, (h.need[n] or 0) - count(h, n))) end
    return
  end
  if away(c, b.x, b.y) <= 7.5 then
    -- in reach already and still nothing to do: look somewhere else for a while
    h.idle = now + 20
    return
  end
  go(st, h, b.x, b.y, 7)
end
return H
