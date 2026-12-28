-- Path: forge/belt/space.lua | Purpose: The space platform: collect asteroid chunks, crush them and turn them into science packs.
--
-- Everything stands round the hub, which is the platform's chest. Each arm holds an asteroid collector and a crusher that works on whatever the hub is
-- short of (S.steer); a furnace and assemblers take the other places. Circuit conditions keep the hub from filling up. It begins small and grows
-- round the same hub, and nothing that stands is ever taken down for it (S.SIZES).
local frame = require("frame")
local E = require("engine")
local B = require("blocks")
local K = require("tech")
local S = {}
local N, EA, SO, W = 0, 4, 8, 12

-- Local frame: the hub's upper edge lies at b = -4, a runs -4 .. 3 along it. A side has three places, three tiles wide, at a = -5, -2 and 1. The fourth
-- side is kept free for the line of assemblers.
local ARMS = {0, 3, 1}
local KINDS = {
  {chunk = "metallic-asteroid-chunk", recipe = "metallic-asteroid-crushing", again = "metallic-asteroid-reprocessing", gives = "iron-ore", keep = 100},
  {chunk = "carbonic-asteroid-chunk", recipe = "carbonic-asteroid-crushing", again = "carbonic-asteroid-reprocessing", gives = "carbon", keep = 50},
  {chunk = "oxide-asteroid-chunk", recipe = "oxide-asteroid-crushing", again = "oxide-asteroid-reprocessing", gives = "ice", keep = 200},
}
S.PACK = "space-science-pack"
local STARTER = "space-platform-starter-pack"
local in_line
local AM, KEEP = "assembling-machine-2", 2000
local TILE = "space-platform-foundation"
-- Where the assemblers beside the hub stand, in the order they come: side and place.
local PLACES = {{1, 1}, {3, 1}, {0, -2}, {1, -2}, {3, -2}}
-- Solar panels fill the corners first, then the room behind the machines, then both sides of the line. Each joins what stands when its turn comes.
local PANELS = {{3, 5}, {4, -8}, {-8, -7}, {-8, 5}, {6, 5}, {1, -11}, {8, 1}, {-11, -4}, {-2, -11}, {8, -2}, {-11, -1}, {4, -11}, {9, 5},
  {-11, 5}, {6, 8}, {-8, 8}, {6, 11}, {-8, 11}, {6, 14}, {-8, 14}, {6, 17}, {-8, 17}, {-8, -10}}
-- The sizes a platform grows through, the cheapest step first. `gives`: packs a second; `machines` stand at the hub, the first `fast` ones hold speed modules;
-- `line`: pairs of assemblers along the belts (a third pair waited for chunks); `needs`: a recipe without which there is not enough ice for it.
S.SIZES = {
  {gives = 0.65, arms = 2, machines = 2, panels = 5, fast = 2},
  {gives = 1.25, arms = 3, machines = 5, panels = 8, fast = 2},
  {gives = 1.5, arms = 3, machines = 5, panels = 12, fast = 5},
  {gives = 2.5, arms = 3, machines = 5, panels = 19, fast = 5, line = 2, needs = "metallic-asteroid-reprocessing"},
}

-- The line: a belt runs out along the right-hand assemblers, turns round the end and comes back along the left-hand ones. Plates ride on its outer lane, and
-- the packs of both sides fall on the inner one, which ends at the hub. Between the two a second belt, for the long arms, has a lane of ice and one of carbon.
-- Each lane holds one thing, so none can jam. What is fed in stops when the hub has packs enough.
local function line(put, n)
  local full, take = {gate = S.PACK, keep = KEEP}, {filter = S.PACK}
  local function feed(item) return {filter = item, gate = full.gate, keep = full.keep} end
  put("inserter", 1, 4, N, 1, 1, feed("ice")); put("transport-belt", 1, 5, W); put("transport-belt", 0, 5, SO)
  put("long-handed-inserter", 0, 4, N, 1, 1, feed("carbon"))
  put("long-handed-inserter", 2, 4, N, 1, 1, feed("iron-plate")); put("transport-belt", 2, 6, W)
  put("inserter", -1, 4, SO, 1, 1, take); put("transport-belt", -1, 5, W)
  put("inserter", -2, 4, SO, 1, 1, take); put("transport-belt", -2, 5, W)
  local last = 7 + 3 * n
  for y = 6, last do
    put("transport-belt", 1, y, SO); put("transport-belt", -1, y, N)
    -- (the inner belt ends one tile early: the turn round the end would take what is on it)
    if y < last then put("transport-belt", 0, y, SO) end
  end
  put("transport-belt", 1, last + 1, W); put("transport-belt", 0, last + 1, W); put("transport-belt", -1, last + 1, N)
  for y = 8, last, 3 do
    put(AM, 3, y, N, 3, 3, {recipe = S.PACK}); put("inserter", 2, y, W); put("long-handed-inserter", 2, y + 1, W); put("inserter", 2, y + 2, EA)
    put(AM, -5, y, N, 3, 3, {recipe = S.PACK}); put("inserter", -2, y, EA); put("long-handed-inserter", -2, y + 1, EA); put("inserter", -2, y + 2, W)
  end
  -- plates for it: a second furnace
  put("electric-furnace", -5, 5, N, 3, 3); put("inserter", -4, 4, N, 1, 1, {filter = "iron-ore"}); put("inserter", -3, 4, SO, 1, 1, {gate = "iron-plate", keep = 100})
end

-- Returns entities and foundation tiles of a platform of that size. Every size holds all of the one before it.
function S.plan(size)
  local z, e, tiles = S.SIZES[size or 1], {}, {}
  local function pave(F, a, b, w, h)
    for x = a, a + w - 1 do for y = b, b + h - 1 do local tx, ty = F:tile(x, y); if tx < -5 or tx > 4 or ty < -5 or ty > 4 then tiles[tx .. "," .. ty] = {tx, ty} end end end
  end
  for i = 1, z.arms do
    local F, q = frame(nil, 0, 0, ARMS[i]), KINDS[i]
    local function part(n, a, b, d, w, h, name, extra) extra.arm, extra.part = i, name; e[#e + 1] = F:ent(n, a, b, d, w, h, extra) end
    -- (the mouth of a collector hangs over the edge)
    pave(F, -5, -10, 3, 2); pave(F, -4, -8, 1, 1); pave(F, -5, -7, 3, 2)
    part("crusher", -5, -7, EA, 3, 2, "crusher", {recipe = q.recipe})
    part("inserter", -4, -5, N, 1, 1, "out", {gate = q.gives, keep = q.keep})
    part("inserter", -3, -5, SO, 1, 1, "back", {filter = q.chunk})
    part("inserter", -4, -8, N, 1, 1, "feed", {filter = q.chunk})
    part("asteroid-collector", -5, -11, N, 3, 3, "catch", {chunk = q.chunk})
  end
  local function place(rot, a, n, gives, keep, recipe, mods)
    local F = frame(nil, 0, 0, rot)
    pave(F, a, -8, 3, 3)
    e[#e + 1] = F:ent(n, a, -8, N, 3, 3, {recipe = recipe, mods = mods and 2 or nil})
    e[#e + 1] = F:ent("inserter", a, -5, SO, 1, 1, recipe and {} or {filter = "iron-ore"})
    e[#e + 1] = F:ent("inserter", a + 2, -5, N, 1, 1, {gate = gives, keep = keep})
  end
  -- (a store of plates is a store of electricity: two hundred of them took the first machines a third of theirs for as long as it filled)
  place(0, 1, "electric-furnace", "iron-plate", 50, nil, z.fast == 5)
  for i = 1, z.machines do place(PLACES[i][1], PLACES[i][2], AM, S.PACK, KEEP, S.PACK, i <= z.fast) end
  local F = frame(nil, 0, 0, 0)
  if z.line then line(function(n, x, y, d, w, h, extra) pave(F, x, y, w or 1, h or 1); e[#e + 1] = F:ent(n, x, y, d, w, h, extra) end, z.line) end
  -- (no poles: a platform is one electric network from end to end)
  for i = 1, z.panels do local q = PANELS[i]; pave(F, q[1], q[2], 3, 3); e[#e + 1] = F:ent("solar-panel", q[1], q[2], N, 3, 3) end
  return e, S.solid(tiles)
end

-- What the finished platform needs beyond its hub, as items.
function S.bill(ents) local b = {}; for _, e in ipairs(ents) do b[e.n] = (b[e.n] or 0) + 1 end return b end

-- Put the blueprint down round the hub; the platform builds it from what the rockets bring. The same again puts back what asteroids have knocked off.
function S.lay(p, ents, tiles)
  local s, n, floor = p.surface, 0, math.floor
  local x0, y0, x1, y1 = 1e9, 1e9, -1e9, -1e9
  for _, t in pairs(tiles) do
    local tx, ty = t[1], t[2]
    if tx < x0 then x0 = tx end
    if tx > x1 then x1 = tx end
    if ty < y0 then y0 = ty end
    if ty > y1 then y1 = ty end
  end
  local area = x0 <= x1 and {{x0 - 4, y0 - 4}, {x1 + 5, y1 + 5}} or nil
  local have_tile, have_tghost, have_eghost = {}, {}, {}
  for _, ft in pairs(s.find_tiles_filtered{name = "space-platform-foundation", area = area}) do
    local pos = ft.position
    have_tile[pos.x * 4096 + pos.y] = true
  end
  for _, g in pairs(s.find_entities_filtered{type = "tile-ghost", area = area}) do
    local pos = g.position
    have_tghost[floor(pos.x) * 4096 + floor(pos.y)] = true
  end
  for _, t in pairs(tiles) do
    local k = t[1] * 4096 + t[2]
    if not have_tile[k] and not have_tghost[k] then
      if s.create_entity{name = "tile-ghost", inner_name = "space-platform-foundation", position = {t[1] + 0.5, t[2] + 0.5}, force = p.force} then n = n + 1 end
    end
  end
  local need_e
  for _, e in ipairs(ents) do
    if not (e.e and e.e.valid) and not (e.g and e.g.valid) then need_e = true; break end
  end
  if need_e then
    for _, g in pairs(s.find_entities_filtered{type = "entity-ghost", area = area}) do
      local pos = g.position
      have_eghost[g.ghost_name .. ":" .. floor(pos.x * 2 + 0.5) .. ":" .. floor(pos.y * 2 + 0.5)] = g
    end
    for _, e in ipairs(ents) do
      if not (e.e and e.e.valid) and not (e.g and e.g.valid) then
        local gk = e.n .. ":" .. floor(e.x * 2 + 0.5) .. ":" .. floor(e.y * 2 + 0.5)
        local g = have_eghost[gk]
        if g then e.g = g
        elseif not s.find_entity(e.n, {e.x, e.y}) then E.ghost(s, e, p.force); n = n + 1 end
      end
    end
  end
  return n
end
-- A platform may not enclose empty space: the tile that would close a ring round a hole is never built. So holes are filled in.
function S.solid(tiles)
  local full, x0, x1, y0, y1 = {}, -5, 5, -5, 5
  local function key(x, y) return x * 4096 + y end
  for x = -5, 4 do for y = -5, 4 do full[key(x, y)] = true end end   -- the starter pack's own
  for _, t in pairs(tiles) do full[key(t[1], t[2])] = true; x0, x1, y0, y1 = math.min(x0, t[1]), math.max(x1, t[1]), math.min(y0, t[2]), math.max(y1, t[2]) end
  local seen, todo = {[key(x0 - 1, y0 - 1)] = true}, {{x0 - 1, y0 - 1}}
  while #todo > 0 do
    local c = table.remove(todo)
    for _, d in ipairs{{1, 0}, {-1, 0}, {0, 1}, {0, -1}} do
      local x, y = c[1] + d[1], c[2] + d[2]
      local k = key(x, y)
      if x >= x0 - 1 and x <= x1 + 1 and y >= y0 - 1 and y <= y1 + 1 and not full[k] and not seen[k] then seen[k] = true; todo[#todo + 1] = {x, y} end
    end
  end
  for x = x0, x1 do for y = y0, y1 do local k = key(x, y); if not full[k] and not seen[k] then tiles[x .. "," .. y] = {x, y} end end end
  return tiles
end
-- What the platform still misses, as items: blueprints less what its hub holds.
-- Which modules a machine of a ship is meant to have (`mods` of them), and all of them for a list.
function S.module(e) return e.module and not K.locked(e.module) and e.module or "speed-module" end
function S.modules(ents, want) for _, e in ipairs(ents) do if e.mods then local n = S.module(e); want[n] = (want[n] or 0) + e.mods end end return want end
function S.missing(p, ents)
  local want = {}
  -- The proxy appears only after the machine stands. Until then keep its modules
  -- in the bill, or in_line cancels the ground order as soon as the hub arrives.
  if ents and not K.locked("speed-module") then
    for _, e in ipairs(ents) do
      if e.mods and e.g and e.g.valid then want[S.module(e)] = (want[S.module(e)] or 0) + e.mods end
    end
  end
  for _, g in pairs(p.surface.find_entities_filtered{type = {"entity-ghost", "tile-ghost"}}) do want[g.ghost_name] = (want[g.ghost_name] or 0) + 1 end
  for _, g in pairs(p.surface.find_entities_filtered{type = "item-request-proxy"}) do for _, c in pairs(g.item_requests) do want[c.name] = (want[c.name] or 0) + c.count end end
  for _, c in pairs(p.hub.get_inventory(defines.inventory.hub_main).get_contents()) do if want[c.name] then want[c.name] = want[c.name] > c.count and want[c.name] - c.count or nil end end
  return want
end
-- Ask the ground for it. By itself a silo launches only full rockets, and the last few inserters would never leave: each request says that
-- what is left, or one rocket's worth of it, is enough. Rockets go up by weight, with a mix in them: the room that is left in the last one goes to more
-- of the same for the next size (`memo.more`), which then needs fewer rockets of its own.
local LIFT = 1e6
-- Written only when it is another list, or when nothing has come of it for a while: a silo that is being loaded begins anew when its request is written again.
-- `stock`: what lies at home. Only what is there tops a rocket up, or a full one waits for crushers nobody has made yet.
function S.request(p, want, memo, stock)
  local key = {}
  for n, q in pairs(want) do key[#key + 1] = n .. q end
  table.sort(key); key = table.concat(key, " ")
  if key == memo.ask and game.tick - (memo.ask_t or 0) < 6000 then return end
  memo.ask, memo.ask_t = key, game.tick
  local point = p.hub.get_requester_point()
  local sec = memo.section and point.get_section(memo.section)
  if not sec then sec = point.add_section(); memo.section = sec.index end
  local names, i = {}, 0
  for n in pairs(want) do names[#names + 1] = n end
  table.sort(names)
  local room = 0
  for _, n in ipairs(names) do room = room - want[n] * prototypes.item[n].weight end
  room = room % LIFT
  for _, n in ipairs(names) do
    i = i + 1
    local load = math.max(1, math.floor(LIFT / prototypes.item[n].weight))
    local more = math.min(memo.more and memo.more[n] or 0, math.floor(room / prototypes.item[n].weight), stock and math.max(0, (stock[n] or 0) - want[n]) or math.huge)
    room = room - more * prototypes.item[n].weight
    sec.set_slot(i, {value = {type = "item", name = n, quality = "normal"}, min = want[n] + more, minimum_delivery_count = math.min(want[n], load), import_from = p.space_location})
  end
  for k = i + 1, memo.slots or 0 do sec.clear_slot(k) end
  memo.slots = i
end
local function limit(x, e) x.get_or_create_control_behavior().circuit_condition = {first_signal = {type = e.virtual and "virtual" or "item", name = e.gate}, comparator = e.above and ">" or "<", constant = e.above or e.keep} end
-- Another amount for an arm that takes from the hub only what lies there beyond it.
function S.spare(ents, item, n)
  for _, e in ipairs(ents) do if e.above and e.gate == item and e.above ~= n then e.above = n; if e.e and e.e.valid then limit(e.e, e) end end end
end
-- What the arms work on. In orbit round Nauvis six chunks come by for one with ice in it, and a small platform is passed by hardly three of those a minute,
-- however many collectors it has: one side that looked for ice gave enough for half a pack a second, while the other two let all of theirs go by. So every
-- collector takes every kind, a few of each, and its crusher takes on what the hub is shortest of. Once the labs know how, what is left of the
-- other kinds is worked over for ice: without a pause for a line (`eager`), otherwise only when ice is nearly gone, since it costs the assemblers power.
function S.steer(p, ents, eager)
  local hub, arms, level, low = p.hub.get_inventory(defines.inventory.hub_main), {}, {}, 1
  for _, e in ipairs(ents) do if e.arm and e.e and e.e.valid then arms[e.arm] = arms[e.arm] or {}; arms[e.arm][e.part] = e.e end end
  for j, k in ipairs(KINDS) do level[j] = hub.get_item_count(k.gives) / k.keep; if level[j] < level[low] then low = j end end
  local loose = 0
  for _, k in ipairs(KINDS) do loose = loose + hub.get_item_count(k.chunk) end
  for i = 1, #ARMS do local a = arms[i] or {}; if a.catch then
    -- Steer collector filters even before the crusher stands, so an early collector never fills all 39 slots with metallic/carbonic chunks and starves oxide.
    local box, lies, f = a.catch.get_inventory(defines.inventory.chest), {}, 0
    local free = box.count_empty_stacks()
    for j, k in ipairs(KINDS) do
      local n = box.get_item_count(k.chunk)
      lies[j] = n + hub.get_item_count(k.chunk)
      if n < 8 and (j == low or free > 10) then f = f + 1; a.catch.set_filter(f, k.chunk) end
    end
    -- Never clear all filters (an unfiltered collector grabs everything); fall back to the lowest-level chunk.
    if f == 0 then f = 1; a.catch.set_filter(1, KINDS[low].chunk) end
    for j = f + 1, #KINDS do a.catch.set_filter(j, nil) end
    if a.crusher and a.out and a.back and a.feed then
      local now = a.crusher.get_recipe()
      now = now and now.name
      local kind, over
      for j, k in ipairs(KINDS) do if now == k.recipe then kind = j elseif now == k.again then kind, over = j, true end end
      local to, again, flush = kind, over, false
      -- (it stays with what it is at until that is used up or there is enough of it, or something else is nearly gone)
      if not kind or over or lies[kind] == 0 or level[kind] >= 1 or level[low] < 0.25 and lies[low] > 0 then
        local best
        for j in ipairs(KINDS) do if level[j] < 1 and lies[j] > 0 and (not best or level[j] < level[best]) then best = j end end
        if best and (best == low or level[low] > 0.5 or K.locked(KINDS[1].again)) then to, again = best, false
        elseif level[low] < (eager and 1 or 0.3) and loose < 12 and not K.locked(KINDS[1].again) then
          local most
          for j in ipairs(KINDS) do if j ~= low and lies[j] > 0 and (not most or lies[j] > lies[most]) then most = j end end
          if most then to, again = most, true end
        elseif best then to, again = best, false end
      end
      -- Self-heal a full collector starving for the lowest-level chunk (e.g. ice): clear the fullest surplus kind to free slots.
      if (not to or lies[to] == 0) and lies[low] == 0 and free < 6 then
        local most, mc = nil, 0
        for j, k in ipairs(KINDS) do
          local n = box.get_item_count(k.chunk)
          if j ~= low and n > mc then most, mc = j, n end
        end
        if most then
          if not K.locked(KINDS[most].again) then to, again = most, true
          elseif hub.count_empty_stacks() > 8 then to, again, flush = most, false, true end
        end
      end
      -- (what one arm is at counts for the next: they would all go for the same thing)
      if to and not again and not flush then level[to] = level[to] + 0.3; for j in ipairs(KINDS) do if level[j] < level[low] then low = j end end end
      local k = KINDS[to or 1]
      local want = again and k.again or k.recipe
      local same = want == now
      -- Pause BOTH chunk feeders while draining the crusher so neither can pick up a mismatched chunk and deadlock set_recipe.
      -- Use "wood" as a never-present whitelist sentinel (empty whitelist can be treated as unfiltered in some inserter states).
      if not same then
        a.feed.use_filters = true; a.feed.inserter_filter_mode = "whitelist"; a.feed.set_filter(1, "wood")
        a.back.use_filters = true; a.back.inserter_filter_mode = "whitelist"; a.back.set_filter(1, "wood")
        local fh = a.feed.held_stack.valid_for_read and a.feed.held_stack.name or nil
        local bh = a.back.held_stack.valid_for_read and a.back.held_stack.name or nil
        if a.crusher.get_inventory(defines.inventory.crafter_input).is_empty() and a.crusher.get_output_inventory().is_empty() and not a.crusher.is_crafting() then
          if (not fh or fh == k.chunk) and (not bh or bh == k.chunk) then
            a.crusher.set_recipe(want); same = true
          else
            -- Self-heal any stray chunk already stuck in an inserter's hand by momentarily setting its crushing recipe.
            local stray = fh or bh
            for _, jk in ipairs(KINDS) do if jk.chunk == stray then a.crusher.set_recipe(jk.recipe); break end end
          end
        end
      end
      if same then
        a.feed.use_filters = true; a.feed.inserter_filter_mode = "whitelist"; a.feed.set_filter(1, k.chunk)
        a.back.use_filters = true; a.back.inserter_filter_mode = "whitelist"; a.back.set_filter(1, k.chunk)
      end
      a.out.get_or_create_control_behavior().circuit_condition = {first_signal = {type = "item", name = k.gives}, comparator = "<", constant = same and not again and not flush and k.keep or 1e6}
    end
  end end
end
-- Has it the speed modules it is meant to have? The hub hands out what a proxy asks for.
local function fast(e)
  local x, item = e.e, S.module(e)
  local inv = x.get_module_inventory()
  local have = inv.get_item_count(item)
  if have >= e.mods then return true end
  if not x.surface.find_entities_filtered{type = "item-request-proxy", position = x.position, radius = 0.6, limit = 1}[1] then
    local at, old, out = {}, {}, {}
    for i = 1, e.mods do local q = inv[i]; if not q.valid_for_read or q.name ~= item then
      local slot = {inventory = inv.index, stack = i - 1, count = 1}
      at[#at + 1] = slot
      if q.valid_for_read then old[q.name] = old[q.name] or {}; table.insert(old[q.name], slot) end
    end end
    for n, l in pairs(old) do out[#out + 1] = {id = {name = n}, items = {in_inventory = l}} end
    x.surface.create_entity{name = "item-request-proxy", position = x.position, force = x.force, target = x, modules = {{id = {name = item}, items = {in_inventory = at}}}, removal_plan = #out > 0 and out or nil}
  end
  return false
end
-- Recipes, filters and circuit conditions of whatever stands by now. Returns how many pieces are still missing.
function S.tend(p, ents)
  local s, hub, open = p.surface, p.hub, 0
  local red = defines.wire_connector_id.circuit_red
  local book = hub.get_or_create_control_behavior()
  book.read_contents, book.read_speed = true, true   -- (the speed as signal V, in km/s)
  for _, e in ipairs(ents) do
    if not (e.e and e.e.valid) then
      local x = not (e.g and e.g.valid) and s.find_entity(e.n, {e.x, e.y})
      if not x then open = open + 1
      else
        e.e, e.g = x, nil
        if e.recipe then x.set_recipe(e.recipe) end
        if e.chunk then x.set_filter(1, e.chunk) end
        if e.gate then
          x.get_wire_connector(red, true).connect_to(hub.get_wire_connector(red, true))
          local c = x.get_or_create_control_behavior()
          c.circuit_enable_disable = true
          limit(x, e)
        end
      end
    end
    if e.mods and e.e and e.e.valid and not K.locked("speed-module") and not fast(e) then open = open + 1 end
  end
  return open
end

---------------------------------------------------------------- on the ground
-- Everything one platform is made of.
local function cargo(st)
  -- it is made before the first launch, so that no rocket waits for the mall
  local ents, tiles = S.plan(1)
  local n = 0
  for _ in pairs(tiles) do n = n + 1 end
  local list, more = S.bill(ents), S.bill((S.plan(2)))
  -- (of machines, arms and panels as many as the second size takes: they fly on the same rockets)
  for item in pairs(list) do if not K.locked(item) then list[item] = more[item] end end
  -- (the modules too: asked for only once the machines stood, they came seventy thousand ticks after everything else)
  local fast = 0
  for _, e in ipairs(ents) do fast = fast + (e.mods or 0) end
  if fast > 0 then list["speed-module"] = fast end
  list["space-platform-starter-pack"], list[TILE] = 1, n
  local names = {}
  for item in pairs(list) do names[#names + 1] = item end
  table.sort(names)
  for _, item in ipairs(names) do
    local q = list[item]
    while q > 0 do local k = math.min(q, 25); E.add(st, {kind = "cargo", ents = {}, extra = {[item] = k}, keep = {[item] = k}}); q = q - k end
  end
  st.orbit = {step = "cargo"}
end
-- The line for concrete: a quarry, a mine and a smelter of its own.
function S.chests(st, do_)
  for _, p in ipairs(st.D.rows) do if p.spec.chest and p.spec.fluid then
    for slot, l in pairs(p.row.inp) do do_.require(st, l, p.row.need[slot] * p.row.take) end
    do_.row_base(st, p)
    while p.drawn < p.cells do do_.row_unit(st, p) end
    for _, e in ipairs(B.fluid_cells(p.F, p.spec, 0, p.cells - 1, st.cfg.machine)) do if e.part then E.cover(st, e.x, e.y, 23) end end
  end end
end
-- The area for platform tiles. Its chests hold as many as the freighter takes, and robots empty them.
function S.tiles(st, do_)
  for _, p in ipairs(st.D.rows) do if p.spec.chest == TILE then
    for slot, l in pairs(p.row.inp) do do_.require(st, l, p.row.need[slot] * p.row.take) end
    do_.row_base(st, p)
    while p.drawn < p.cells do do_.row_unit(st, p) end
    for _, e in ipairs(B.row_cells(p.F, p.spec, p.seq, 0, p.cells - 1, st.cfg.machine, p.row.joint)) do if e.part then E.cover(st, e.x, e.y, 23) end end
    return true
  end end
end
-- Silo, concrete, landing pad and the cargo for the platform, queued behind the second bus. `do_` holds the director's own steps.
-- `share` of what the silo eats is asked for now, and `step` begins the next step of the build: an engineer finishes one thing after the other.
-- `later`: the workshop makes concrete enough for silo and pad, and the line for it comes with the last taps.
function S.open(st, do_, share, step, later)
  local d = st.D
  if share then
    for _, l in pairs(d.silo.row.inp) do do_.require(st, l, l.zones.silo * share) end
    return
  end
  if not later then S.chests(st, do_) end
  local s, lab = d.silo, st.designs[1].lab
  if step then step() end
  for _, l in pairs(s.row.inp) do do_.require(st, l, l.zones.silo * (step and st.cfg.silo_share or 1)) end
  for _, c in ipairs(s.cuts) do do_.lane_to(st, c[1], c[2]) end
  E.emit(st, s.key .. "-belt", s.runs, {nowire = true}); E.emit(st, s.key .. "-belt", s.belts, {nowire = true, size = 40})
  E.cover(st, s.ents[1].x, s.ents[1].y, 20)
  E.emit(st, s.key, s.ents)
  E.emit(st, "pad-belt", d.pad.run, {nowire = true, size = 40})
  E.emit(st, "pad-belt", B.lab_feed(lab.F, lab.cells, d.pad.k, d.pad.at_labs), {nowire = true})
  local two = st.designs[1].labs[2]
  if d.pad.arm then E.emit(st, "pad-belt", d.pad.arm, {nowire = true, size = 40}); E.emit(st, "pad-belt", B.lab_feed(two.F, two.cells, d.pad.k), {nowire = true}) end
  E.emit(st, "pad", B.pad(d.pad.F))
  if step then step(); if S.tiles(st, do_) then step() end end
  cargo(st)
end
-- What the step to the next size takes beyond what stands, as items.
function S.step(size)
  local list, z = {}, S.SIZES[size + 1]
  if not z then return list end
  local a, at = {}, {}
  if size > 0 then a, at = S.plan(size) end
  local b, bt = S.plan(size + 1)
  local have = S.bill(a)
  for n, q in pairs(S.bill(b)) do if q > (have[n] or 0) then list[n] = q - (have[n] or 0) end end
  local n = 0
  for k in pairs(bt) do if not at[k] then n = n + 1 end end
  list[TILE] = n
  -- (a machine that gets modules now has none yet)
  n = 0
  for _, e in ipairs(b) do n = n + (e.mods or 0) end
  for _, e in ipairs(a) do n = n - (e.mods or 0) end
  if n > 0 then list["speed-module"] = n end
  if size == 0 then list["space-platform-starter-pack"], list[TILE] = 1, list[TILE] + 60 end
  return list
end
-- The next size of a platform: whatever is new is laid out beside what works, and the platform is `build`ing again until the rockets have brought it.
function S.enlarge(o)
  local size = o.size + 1
  local ents, tiles = S.plan(size)
  local have = {}
  for _, e in ipairs(o.ents) do have[e.n .. e.x .. "," .. e.y] = e end
  for _, e in ipairs(ents) do
    local old = have[e.n .. e.x .. "," .. e.y]
    if old then old.mods = e.mods else o.ents[#o.ents + 1] = e end
  end
  o.size, o.tiles, o.more, o.step, o.t = size, tiles, S.step(size), "build", game.tick
  E.log{event = "orbit", step = "grows", size = size, gives = S.SIZES[size].gives, pieces = S.lay(o.p, o.ents, tiles)}
end
-- Packs a second a platform is drawn for (one from before there were sizes makes half a one).
local function gives(o) return o.size and S.SIZES[o.size].gives or 0.5 end
local function flow(item, span) return E.force().get_item_production_statistics(storage.world or "nauvis").get_flow_count{name = item, category = "input", precision_index = defines.flow_precision_index[span], count = false} / 60 end

-- One more pack a second takes 100 to 240 tiles round the same hub, 175 on another platform, which also needs a rocket for its hub. It happens when the target
-- has climbed past what the platforms make, or the labs run short of white packs, as long as no journey needs the rockets.
function S.grow(st, want)
  local o = st.orbit
  if not o or o.step ~= "run" or not st.miles.space or game.tick % 600 >= st.cfg.plan_every then return end
  local all, out, small = {o}, 0, nil
  for _, q in ipairs(st.orbits or {}) do all[#all + 1] = q end
  for _, q in ipairs(all) do
    out = out + gives(q)
    local z = q.size and S.SIZES[q.size + 1]
    if not small and z and not (z.needs and K.locked(z.needs)) and q.p and q.p.valid and q.p.hub then small = q end
  end
  local bill = S.step(small and small.size or 0)
  for n in pairs(bill) do if K.locked(n) then return end end
  local labs = st.areas and st.areas.lab
  if want < 1.1 * out and not (labs and (labs.miss[S.PACK] or 0) > 0.15) or game.tick - (o.up or 0) < 36000 then return end
  -- (every rocket and every tile for it is one the freighter waits for. Three platforms of five once grew before it to save the labs not a second, and it waited three
  -- hundred thousand ticks behind them)
  if st.ship and st.ship.step ~= "ready" or st.cfg.planets and not st.ship then return end
  for _, t in ipairs(st.trips or {}) do
    if t.step ~= "run" and t.step ~= "dead" and not (t.step == "find" and not E.force().technologies["planet-discovery-" .. t.world].researched) then return end
    if t.step == "run" and not (t.col and t.col.silo and t.col.silo.valid) then return end
  end
  -- White packs are not what the labs wait for while most of them stand without a pack from another planet, and every rocket for a larger platform is one the ships wait for.
  -- (one grew for 670,000 ticks while the parts of Gleba's rocket lay beside the same silo)
  if st.cfg.planets then
    if small and labs and (labs.miss[S.PACK] or 0) <= 0.15 then return end
    for n in pairs(st.outer_in or {}) do if ((st.bare or {})[n] or 0) >= 0.3 then return end end
  end
  -- What it takes must come together within a quarter of an hour, or everything else would go without steel for longer.
  local seen = st.stock_seen or {}
  local steel = 20 * math.max(0, bill[TILE] - (seen[TILE] or 0))
  if (seen["steel-plate"] or 0) + 900 * flow("steel-plate", "ten_minutes") < steel then return end
  if small then
    for i, q in ipairs(st.orbits or {}) do if q == small then st.orbits[i], st.orbit = o, q end end
    S.enlarge(small)
    return
  end
  local n = #(st.orbits or {}) + 1
  if n >= (st.cfg.platforms or 1) or E.line(st) > 20 then return end
  -- One fully grown platform already produces 150 white SPM; avoid draining steel and rockets into extra platforms during interplanetary play unless labs actually miss white packs.
  if st.cfg.planets and not (labs and (labs.miss[S.PACK] or 0) > 0.15) then return end
  st.orbits = st.orbits or {}
  st.orbits[n] = o
  E.log{event = "orbit", step = "another", n = n + 1, want = want}
  cargo(st)
end

-- What of the platform's cargo has yet to be made. Pieces in line for more than it still misses are cut down to that: rockets take whatever lies there, also
-- what was made for a piece further back.
function in_line(st, want)
  local line, keep = {}, {}
  for _, id in ipairs(st.queue) do
    local u, none = st.units[id], false
    if u.kind == "cargo" and not u.own and not u.bom[STARTER] then
      none = true
      for n, q in pairs(u.bom) do
        local k = math.min(q, math.max(0, (want[n] or 0) - (line[n] or 0)))
        line[n] = (line[n] or 0) + k
        if k > 0 then none = false; u.bom[n], u.keep[n] = k, k end
      end
    end
    if none then u.done = game.tick; st.built[u.kind] = (st.built[u.kind] or 0) + 1 else keep[#keep + 1] = id end
  end
  st.queue = keep; E.reorder(st)
  return line
end
-- The platform's life: ordered when its cargo lies ready, laid out when its hub stands, tended until every piece works.
-- (`promote` moves pieces to the front of the line.)
function S.tick(st, promote)
  local o = st.orbit
  if not o or game.tick % 60 >= st.cfg.plan_every then return end
  local f = E.force()
  for _, l in ipairs{st.orbits or {}, {o}} do for _, q in ipairs(l) do if q.size and q.p and q.p.valid and q.p.hub then S.steer(q.p, q.ents, S.SIZES[q.size].line) end end end
  -- A rocket takes nine thousand ticks to put together, longer than its parts take to make: four speed modules nearly halve that.
  -- Give speed modules to every standing Nauvis silo (including parallel extra silos).
  -- (`silo_prod`: four for productivity instead. Where structures and fuel are what a rocket waits for, each of them does for one rocket in seven more)
  local mod = st.cfg.silo_prod and "productivity-module" or "speed-module"
  if not K.locked(mod) then
    st.silo_fast_ids = st.silo_fast_ids or {}
    local silos = st.silos or (st.silo and {st.silo} or {})
    local todo = {}
    for _, sl in ipairs(silos) do
      local key = sl and sl.valid and (sl.unit_number or (sl.position.x .. "," .. sl.position.y))
      if key and not st.silo_fast_ids[key] and not (st.silo_fast and sl == st.silo) then
        st.silo_fast_ids[key] = true
        if sl == st.silo then st.silo_fast = true end
        todo[#todo + 1] = {n = "rocket-silo", x = sl.position.x, y = sl.position.y, e = sl}
      end
    end
    if #todo > 0 then E.modules(st, "silo-speed", todo, mod) end
  end
  -- Once the first white science has landed, build the additional parallel silos drawn beside silo #1.
  if st.miles and st.miles.space and not st.silos_more and st.D2 and st.D2.silo and st.D2.silo.extra_silos then
    st.silos_more = true
    local s = st.D2.silo
    for _, ents in ipairs(s.extra_silos) do
      E.cover(st, ents[1].x, ents[1].y, 20)
      E.emit(st, s.key .. "-more", ents)
    end
  end
  if o.step == "cargo" then
    -- The first rocket carries nothing but the pack a hub comes in. (It used to wait for every tile and panel of the platform, up to fifty thousand ticks, with a
    -- rocket standing ready; those take many rockets anyway and follow as they are made.)
    local function pack(u) return u.kind == "cargo" and not u.own and u.bom[STARTER] ~= nil end
    if promote and not o.first and not st.orbits and not K.locked(STARTER) then
      o.first = true
      local ids, pre, tile_stage = {}, st.D2 and st.D2.pre or "c-", nil
      local t_row, t_belt = pre .. "tile", pre .. "tile-belt"
      local cu_pat = "^" .. pre:gsub("%-", "%%-") .. "copper"
      for _, id in ipairs(st.queue) do local u = st.units[id]; if u.kind == t_row then tile_stage = u.stage; break end end
      for _, id in ipairs(st.queue) do
        local u = st.units[id]
        if u.kind == st.D2.silo.key or u.kind == "pad" or u.kind == "pad-belt" or u.kind == t_row or u.kind == t_belt
          or (tile_stage and u.stage and u.stage <= tile_stage and u.stage >= tile_stage - 1
            and ((u.kind == "lane" and (u.tag == "steel-plate" or u.tag == "copper-plate")) or u.kind:find(cu_pat)))
          or pack(u) then
          ids[#ids + 1] = id
        end
      end
      promote(st, ids)
    end
    if not (st.silo and st.silo.valid) then return end
    for _, l in ipairs{st.queue, st.active} do for _, id in ipairs(l) do if pack(st.units[id]) then return end end end
    f.unlock_space_platforms()
    o.p = f.create_space_platform{name = "Forge " .. #(st.orbits or {}) + 1, planet = storage.world or "nauvis", starter_pack = "space-platform-starter-pack"}
    o.step = "starter"
    E.log{event = "orbit", step = "ordered"}
  elseif o.step == "starter" then
    if not (o.p and o.p.valid and o.p.hub) then return end
    o.ents, o.tiles = S.plan(1)
    o.size, o.more = 1, S.step(1)
    local n = S.lay(o.p, o.ents, o.tiles)
    o.p.hub.request_missing_construction_materials = false
    o.step, o.t = "build", game.tick
    -- Promote remaining platform cargo (crushers, collectors, furnace, panels) ahead of background bus units now that space entities are unlocked.
    if promote then
      local ids = {}
      for _, id in ipairs(st.queue) do
        local u = st.units[id]
        if u.kind == "cargo" and not u.own then ids[#ids + 1] = id end
      end
      if #ids > 0 then promote(st, ids) end
    end
    E.log{event = "orbit", step = "hub", tiles = n}
  elseif o.step == "build" then
    local open = S.tend(o.p, o.ents)
    -- what the platform still misses stays reserved on the ground; what is nowhere is made again
    local want = S.missing(o.p, o.ents)
    if game.tick % 600 < st.cfg.plan_every then S.request(o.p, want, o, st.stock_seen) end
    st.reserved, st.orbit_lack, o.want = {}, nil, want
    local line = in_line(st, want)
    for n, all in pairs(want) do
      local q = all - (line[n] or 0)
      local have = st.stock_seen and st.stock_seen[n] or 0
      st.reserved[n] = math.min(q, have)
      -- (each thing by itself: as long as two crushers lay ready the clock for all of them began anew, and four speed modules, known for two hundred thousand ticks, were
      -- not even asked for while a full rocket waited)
      o.since = o.since or {}
      if have >= q then o.since[n] = nil else o.since[n] = o.since[n] or game.tick end
      if q > have and game.tick - o.since[n] > 7200 then st.orbit_lack = st.orbit_lack or {}; st.orbit_lack[n] = q - have end
    end
    for n in pairs(o.since or {}) do if not want[n] then o.since[n] = nil end end
    if open == 0 and not next(want) then
      o.step, o.up = "run", game.tick
      S.request(o.p, {}, o)
      E.log{event = "orbit", step = "built", size = o.size}
    end
  elseif o.step == "run" and game.tick % 7200 < 60 then
    for _, l in ipairs{st.orbits or {}, {o}} do for _, q in ipairs(l) do
      if q.p and q.p.valid and q.p.hub and S.tend(q.p, q.ents) > 0 then
        -- (one at a time: the rockets serve the platform that is being built)
        for i, x in ipairs(st.orbits or {}) do if x == q then st.orbits[i], st.orbit = o, q end end
        q.step, q.t = "build", game.tick
        E.log{event = "orbit", step = "mends", pieces = S.lay(q.p, q.ents, q.tiles)}
        return
      end
    end end
  end
  if o.p and o.p.valid and o.p.surface and st.pad and st.pad.valid and not st.pad_set then
    st.pad_set = true
    local point = st.pad.get_requester_point()
    local sec = point.sections[1] or point.add_section()
    sec.set_slot(1, {value = {type = "item", name = S.PACK, quality = "normal"}, min = 200, import_from = storage.world or "nauvis"})
  end
  if not st.miles.space and st.pad and st.pad.valid and st.pad.get_inventory(defines.inventory.cargo_landing_pad_main).get_item_count(S.PACK) > 0 then
    st.miles.space = game.tick - st.t0
    E.log{event = "milestone", name = "space"}
  end
end
-- Packs made in orbit so far.
function S.count(p) return E.force().get_item_production_statistics(p.surface).get_input_count(S.PACK) end
function S.made(st)
  local n = 0
  for _, l in ipairs{st.orbits or {}, {st.orbit}} do for _, o in ipairs(l) do
    if o.p and o.p.valid and o.p.surface then n = n + S.count(o.p) end
  end end
  return n
end
function S.diag(o)
  if not (o and o.p and o.p.valid and o.p.hub) then return nil end
  local hub = o.p.hub.get_inventory(defines.inventory.hub_main)
  local arms, out = {}, {}
  for _, e in ipairs(o.ents or {}) do if e.arm and e.e and e.e.valid then arms[e.arm] = arms[e.arm] or {}; arms[e.arm][e.part] = e.e end end
  for i = 1, #ARMS do local a = arms[i]; if a and a.crusher then
    local r = a.crusher.get_recipe()
    local box = a.catch and a.catch.get_inventory(defines.inventory.chest)
    out[i] = {
      r = r and r.name or nil,
      inp = a.crusher.get_inventory(defines.inventory.crafter_input).get_item_count(),
      out = a.crusher.get_output_inventory().get_item_count(),
      fh = a.feed and a.feed.held_stack.valid_for_read and a.feed.held_stack.name or nil,
      bh = a.back and a.back.held_stack.valid_for_read and a.back.held_stack.name or nil,
      catch = box and {
        m = box.get_item_count("metallic-asteroid-chunk"),
        c = box.get_item_count("carbonic-asteroid-chunk"),
        o = box.get_item_count("oxide-asteroid-chunk"),
        free = box.count_empty_stacks(),
      } or nil,
    }
  end end
  return {arms = out, hub = {ore = hub.get_item_count("iron-ore"), carb = hub.get_item_count("carbon"), ice = hub.get_item_count("ice"), sp = hub.get_item_count(S.PACK), free = hub.count_empty_stacks()}}
end
return S
