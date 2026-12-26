-- Path: forge/belt/tech.lua | Purpose: What the factory knows: start it with less research, and let it study what its own build needs.
--
-- `known` names how far research has come at the start. Everything beyond is forgotten, with its bonuses. From then on the build queue
-- decides what to study: the first piece in line that nobody can make yet names the technology, and its prerequisites come first.
local E = require("engine")
local K = {}
local PACK = {red = "automation-science-pack", green = "logistic-science-pack", grey = "military-science-pack", blue = "chemical-science-pack", purple = "production-science-pack", yellow = "utility-science-pack"}
-- each level knows every technology that costs only these packs
local LEVELS = {none = {}, red = {"red"}, green = {"red", "green", "grey"}, blue = {"red", "green", "grey", "blue"}, purple = {"red", "green", "grey", "blue", "purple"},
  yellow = {"red", "green", "grey", "blue", "purple", "yellow"}}

-- Forget everything beyond the level, except what `known_also` lists.
function K.rollback(st)
  local cfg, f = st.cfg, E.force()
  if not cfg.known then return end
  local have, also = {}, {}
  for _, c in ipairs(LEVELS[cfg.known] or error("forge: no such level: " .. cfg.known)) do have[PACK[c]] = true end
  for _, n in ipairs(cfg.known_also) do also[n] = true end
  local memo = {}
  local function keep(t)
    if memo[t.name] ~= nil then return memo[t.name] end
    memo[t.name] = false
    local ok = cfg.known ~= "none"
    for _, g in pairs(t.research_unit_ingredients or {}) do ok = ok and have[g.name] or false end
    -- a technology earned by doing something is known when everything before it is
    for _, p in pairs(t.prerequisites) do ok = keep(p) and ok end
    memo[t.name] = ok or also[t.name] or false
    return memo[t.name]
  end
  local n, left = 0, 0
  f.cancel_current_research()
  for _, t in pairs(f.technologies) do
    if keep(t) then left = left + 1
    elseif t.researched or t.level > t.prototype.level then
      t.researched = false
      if t.level > t.prototype.level then t.level = t.prototype.level end
      n = n + 1
    end
  end
  K.learnt()
  for _, t in pairs(f.technologies) do if t.saved_progress > 0 then t.saved_progress = 0 end end
  E.log{event = "rollback", level = cfg.known, forgotten = n, known = left, labs = f.laboratory_speed_modifier, robots = f.worker_robots_speed_modifier, cargo = f.worker_robots_storage_bonus, mining = f.mining_drill_productivity_bonus}
end

-- recipe -> the technologies that unlock it
local function sources()
  if K.src then return K.src end
  local src = {}
  for n, t in pairs(prototypes.technology) do
    for _, e in pairs(t.effects) do if e.type == "unlock-recipe" then src[e.recipe] = src[e.recipe] or {}; table.insert(src[e.recipe], n) end end
  end
  for _, l in pairs(src) do table.sort(l) end
  K.src = src
  return src
end
-- Nobody can make it yet: the recipe is known to the game but not to us.
-- The director asks this for every waiting piece, so answers are kept until the next technology is done (K.learnt).
local memo = {}
function K.locked(recipe)
  local v = memo[recipe]
  if v == nil then
    local r = E.force().recipes[recipe]
    v = r and not r.enabled or false
    memo[recipe] = v
  end
  return v
end
local state   -- see K.road
local road_cache, road_age = {}, -1
function K.learnt() memo = {}; state = nil; road_cache = {}; storage.age = (storage.age or 0) + 1 end
-- Can everything in a piece be made, and may all of it work? Asked for every piece in line on every pass, half a million questions in a minute and a half, and
-- answered anew only when the labs have finished something (or the piece has got other parts: `u.k` is wiped then).
function K.piece(u)
  local k, age = u.k, storage.age or 0
  if k and k[1] == age then return k[2], k[3] end
  local open, asleep = true, u.gives and K.locked(u.gives) or false
  for n in pairs(u.bom) do open = open and not K.locked(n) end
  for _, e in pairs(u.ents) do asleep = asleep or e.recipe and K.locked(e.recipe) or false end
  u.k = {age, open, asleep}
  return open, asleep
end
-- The tree as plain tables: asking the game for it at every step of every search took nine tenths of the running time. What is done and what a
-- repeating technology costs changes only when one is finished.
local tree
local function graph()
  if not tree then
    tree = {}
    for n, t in pairs(prototypes.technology) do
      local pre, packs = {}, {}
      for p in pairs(t.prerequisites) do pre[#pre + 1] = p end
      table.sort(pre)
      for _, g in pairs(t.research_unit_ingredients or {}) do packs[#packs + 1] = g.name end
      tree[n] = {pre = pre, packs = packs, trigger = t.research_trigger ~= nil}
    end
  end
  if not state then
    state = {}
    for n, t in pairs(E.force().technologies) do state[n] = {done = t.researched, units = tree[n].trigger and 0 or t.research_unit_count} end
  end
  return tree, state
end
function K.packs(n) return graph()[n].packs end
-- Every locked recipe on the way to an item, deepest first.
local parts = {}
local function wants(item, out, seen)
  if seen[item] then return end
  seen[item] = true
  local r = parts[item]
  if r == nil then
    local q = prototypes.recipe[item]
    r = q and {} or false
    for _, g in pairs(q and q.ingredients or {}) do r[#r + 1] = g.name end
    parts[item] = r
  end
  if not r then return end
  for _, n in ipairs(r) do wants(n, out, seen) end
  if K.locked(item) then out[#out + 1] = item end
end
-- Technologies to study for a list of recipes, prerequisites before what needs them.
function K.road(recipes, techs)
  -- Pure-tech roads are shared until research changes. Callers must copy before appending build needs.
  if #recipes == 0 and techs then
    local age = storage.age or 0
    if road_age ~= age then road_cache, road_age = {}, age end
    local ck = #techs == 1 and techs[1] or table.concat(techs, "\0")
    local cached = road_cache[ck]
    if cached then return cached end
    local G, done = graph()
    local out, seen = {}, {}
    local function add(n)
      if seen[n] then return end
      seen[n] = true
      if done[n].done then return end
      for _, p in ipairs(G[n].pre) do add(p) end
      out[#out + 1] = n
    end
    for _, n in ipairs(techs) do add(n) end
    road_cache[ck] = out
    return out
  end
  local G, done = graph()
  local src, out, seen, looked = sources(), {}, {}, {}
  -- packs still to pay for a technology and everything before it that is not on the road yet
  local function price(n, been)
    if been[n] or seen[n] then return 0 end
    been[n] = true
    if done[n].done then return 0 end
    local t = G[n]
    local sum = #t.packs * done[n].units + 1
    for _, p in ipairs(t.pre) do sum = sum + price(p, been) end
    return sum
  end
  local function add(n)
    if seen[n] then return end
    seen[n] = true
    if done[n].done then return end
    for _, p in ipairs(G[n].pre) do add(p) end
    out[#out + 1] = n
  end
  for _, r in ipairs(recipes) do
    local list = {}
    wants(r, list, looked)
    -- first the parts that only one technology gives; what several give then often comes along with those
    for _, single in ipairs{true, false} do for _, x in ipairs(list) do
      local best, least
      for _, n in ipairs(src[x] or {}) do local v = price(n, {}); if not least or v < least then best, least = n, v end end
      if best and (#src[x] == 1) == single then add(best) end
    end end
  end
  for _, n in ipairs(techs or {}) do add(n) end
  return out
end
-- What the pieces in line still need, in their order. Stock counts once: a part that lies there for the first piece is gone for the next.
-- `upto`: only pieces of steps up to this one.
function K.needs(st, upto)
  local list, seen, have = {}, {}, {}
  local age = storage.age or 0
  local units = st.units
  local function note(n) if not seen[n] then seen[n] = true; if K.locked(n) then list[#list + 1] = n end end end
  -- machines that stand and cannot start yet come first
  for r in pairs(not upto and st.asleep or {}) do if K.locked(r) then list[#list + 1] = r end end
  table.sort(list)
  for _, r in ipairs(list) do seen[r] = true end
  for _, id in ipairs(st.active) do
    local u = units[id]
    local k = u.k
    if not (k and k[1] == age and not k[3]) then
      for _, e in pairs(u.ents) do if e.recipe then note(e.recipe) end end
    end
  end
  for _, id in ipairs(st.queue) do
    local u = units[id]
    if not upto or (u.stage or 0) <= upto then
      local k = u.k
      if not (k and k[1] == age and k[2] and not k[3]) then
        for n, q in pairs(u.kind == "up-tier" and {} or u.bom) do
          if not seen[n] and K.locked(n) then
            have[n] = (have[n] or st.stock_seen and st.stock_seen[n] or 0) - q
            if have[n] < 0 then note(n) end
          end
        end
        for _, e in pairs(u.ents) do if e.recipe then note(e.recipe) end end
      end
    end
  end
  return list
end
return K
