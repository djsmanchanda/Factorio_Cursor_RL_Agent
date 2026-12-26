-- Path: forge/belt/gleba_breeder.lua | Purpose: Try one chamber and one brood egg before opening the ordinary Gleba pilot.
local E = require("engine")
local B = {}
local EGG = "pentapod-egg"
-- Handcraft the first nutrient batch. The shared belt can be empty until
-- the pilot starts, and the breeding chamber needs food and fuel separately.
local SACK, LIMIT = 360, 18000
local function live(x) return x and x.valid end
local function powered(x) return live(x) and x.energy > 0 end

function B.plan(col, first, river)
  if col.cfg.gleba_breeder ~= true then return end
  -- Like the initial larder, this only asks the engineer to gather. Nothing
  -- gets loaded or consumed. A single drop leaves the second nest in demand.
  local pair = E.add(col, {kind = "larder", ents = {}, extra = {[EGG] = 2}, deps = {[first.id] = true}})
  local s = {pair = pair, first = first, pipe = river.pipes[1], belts = river.belts}
  for _, e in ipairs(river.small) do
    if e.recipe == "nutrients-from-spoilage" then s.source = e end
    if e.brood_feed then s.arm = e end
  end
  col.breeder = s
  return s
end

local function available(col, name)
  return (col.stock_seen[name] or 0) - (col.ghosted[name] or 0)
end

local function check(col, s)
  local recipes = E.force().recipes
  if not (col.hand and not col.hand.away and recipes.biochamber.enabled and recipes[EGG].enabled) then return "craft" end
  if not live(s.pipe.e) or s.pipe.e.get_fluid_count("water") < 60 then return "water" end
  if not (live(col.role.rot) and live(col.role.lay) and powered(s.source.e) and powered(s.arm.e)) then return "river" end
  for _, e in ipairs(s.belts) do if e.n == "fast-transport-belt" and not live(e.e) then return "belt" end end
  for n, q in pairs(s.materials) do if available(col, n) < q then return n end end
  if available(col, "nutrients") < 5 or available(col, "spoilage") < SACK then return "larder" end
end

local function report(col, s, step, why)
  local m = col.role.egg1
  E.log{event = "gleba-breeder", step = step, why = why, eggs = available(col, EGG), spoilage = available(col, "spoilage"),
    stock = available(col, "nutrients"),
    nutrients = live(m) and m.get_inventory(defines.inventory.crafter_input).get_item_count("nutrients") or 0,
    fuel = live(m) and m.get_fuel_inventory().get_item_count("nutrients") or 0,
    water = live(m) and m.get_fluid_count("water") or live(s.pipe.e) and s.pipe.e.get_fluid_count("water") or 0}
end

local function fallback(col, s, why)
  report(col, s, "fallback", why)
  if not s.pair.placed then s.pair.bom, s.pair.extra = {}, {} end
  if not s.laid.placed then s.laid.deps[s.light.id] = true end
  if s.old_rot then
    if not s.rot.placed then
      s.rot.bom, s.rot.extra, s.rot.loads = {spoilage=300}, {spoilage=300}, {s.old_rot}
    else
      -- A partially filled starter must not stay in the active work list.
      for _, load in ipairs(s.rot.loads) do load.q = 0 end
    end
  end
  col.breeder = nil
end

-- Called by colony.plan before it budgets each job. Only the three pilot
-- chambers, their larder and the egg feed change eligibility.
function B.ready(col, u)
  -- A second sack is useful only until the fruit-powered pilot is running.
  -- Drop an unfilled request instead of leaving a permanent gathering job.
  if u.brood_until and (game.tick >= u.brood_until or live(col.role.food) and live(col.role.mash) or not live(col.role.rot)) then
    u.bom, u.extra, u.loads, u.brood_until = {}, {}, nil, nil
  end
  local s = col.breeder
  if not s then return true end
  if u == s.pair then
    if not s.first.done then return false end
    if not s.start then
      local why = check(col, s)
      if why then fallback(col, s, why); return true end
      s.start = game.tick
      s.laid.deps[s.light.id] = nil
      s.old_rot = s.rot.loads[1]
      local m = col.at.egg1
      s.rot.bom, s.rot.extra = {nutrients=33}, {nutrients=33}
      s.rot.loads = {
        {n="nutrients", q=30, at=m.n, x=m.x, y=m.y, inlet="input"},
        {n="nutrients", q=3, at=m.n, x=m.x, y=m.y, inlet="fuel"},
      }
      report(col, s, "gather")
    end
    return true
  end
  local role = col.up[u.id]
  if role == "food" or role == "mash" then return false end
  if role == "egg1" then
    if not s.pair.done then return false end
    if not s.paired then s.paired = true; report(col, s, "pair") end
    return true
  end
  if u == s.rot then return live(col.role.egg1) end
  if u ~= s.laid then return true end
  -- Keep the brood egg in hand until the machine itself has a full craft.
  -- An egg in the input would suppress further hunts even if it never ran.
  local m, arm = col.role.egg1, col.role.lay
  if not (live(m) and live(arm) and m.get_fluid_count("water") >= 60 and
      m.get_inventory(defines.inventory.crafter_input).get_item_count("nutrients") >= 30 and
      m.get_fuel_inventory().get_item_count("nutrients") >= 2) then return false end
  arm.use_filters = true
  if not s.primed then s.primed = game.tick; report(col, s, "primed") end
  return true
end

function B.tend(col)
  local s = col.breeder
  if not (s and s.start) then return end
  local m = col.role.egg1
  if live(m) and m.get_output_inventory().get_item_count(EGG) > 0 then
    report(col, s, "first-output")
    -- The first craft can leave only one spare. Feed a second cycle so both
    -- food and mash can be made without taking the last egg from the tray.
    local l = s.old_rot or s.rot.loads[1]
    if available(col, EGG) < 3 then
      E.add(col, {kind = "larder", ents = {}, extra = {spoilage = SACK}, brood_until = game.tick + LIMIT,
        loads = {{n = "spoilage", q = SACK, at = l.at, x = l.x, y = l.y}}})
    end
    col.breeder = nil
  elseif game.tick - (s.pair.done or s.start) >= LIMIT then
    fallback(col, s, s.pair.done and "no output" or "no pair")
  end
end
return B
