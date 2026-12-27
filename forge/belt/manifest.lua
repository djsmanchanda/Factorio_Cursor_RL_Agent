-- Path: forge/belt/manifest.lua | Purpose: Stage a landing from the colony survey without changing construction order.
local M = {}
local ceil = math.ceil
local rank = {
  pad = 0, robots = 2, ["boiler-water"] = 3, boilers = 3, solar = 3,
  bank = 3, grid = 3, concrete = 4, acid = 4, lava = 4, ["works-pipe"] = 4, ["works-belt"] = 4, works = 4,
  yard = 4, shop = 4, barrels = 4, foundry = 5, drill = 5, ["coal-mine"] = 5,
  ["coal-belt"] = 5, water = 5, chamber = 5, yumako = 5, jellynut = 5,
  river = 6, ["river-belt"] = 6, ["river-pipe"] = 6, speed = 9,
}

-- A locally built machine may have an empty recipe in MADE. Its inputs
-- travel as separate orders for the machines that make it, including the
-- order to empty barrels in the yard. Keep those jobs and their deps.
local function bootstrap(u, P)
  if u.early or u.makes or u.loads then return true end
  for n in pairs(u.bom) do if P.MADE and P.MADE[n] then return true end end
end

-- Pull the dependencies of each stage with it (e.g. landfill under a boiler).
function M.order(col, landing)
  local order, pending, priority, seen = {}, {}, {}, {}
  for i, id in ipairs(col.queue) do
    local u = col.units[id]
    local p = id == col.root and 1 or rank[u.kind] or 7
    if landing then
      if u.kind == "silo" or col.initial_only and not u.early then p = 10
      elseif bootstrap(u, landing) then p = math.min(p, 4)
      elseif p > 4 and not (col.cfg and col.cfg.export_kit) then p = 7 end
    end
    priority[id] = p
    pending[id] = i
    order[i] = id
  end
  local function before(a,b)
    if priority[a] ~= priority[b] then return priority[a] < priority[b] end
    return pending[a] < pending[b]
  end
  table.sort(order, before)
  local out, core = {}, 0
  local function add(id)
    if seen[id] then return end
    seen[id] = true
    local deps = {}
    for d in pairs(col.units[id].deps or {}) do if pending[d] then deps[#deps+1] = d end end
    table.sort(deps, before)
    for _, d in ipairs(deps) do add(d) end
    out[#out+1] = id
  end
  for _, id in ipairs(order) do
    add(id)
    if priority[id] <= 4 then core = #out end
  end
  return out, core
end

local function stacks(b)
  local n = 0
  for k,q in pairs(b) do n = n + ceil(q / prototypes.item[k].stack_size) end
  return n
end

-- What the silo takes, and its first rocket. (All of it used to follow on a second flight. The engineer stood on Gleba for a hundred thousand ticks and more meanwhile: robots
-- brought the steel and the bricks to a waiting rocket one kind after the other, and the last chips or cans of fuel went into the silo at home instead of the hold.)
local function silo_bill(C, P, col, order)
  if not P.SILO_KIT or col.cfg and col.cfg.silo_kit == false then return {} end
  local there = false
  for _, id in ipairs(order) do there = there or col.units[id].kind == "silo" end
  if not there then return {} end
  local with, without = C.bill(col, #order, order, true), C.bill(col, #order, order)
  for item, q in pairs(P.STOCK) do with[item] = (with[item] or 0) + ceil(q / 2) end
  for item, q in pairs(without) do with[item] = (with[item] or 0) - q end
  return with
end

-- The fifth value is what of the kit only the silo needs: nobody waits long for that.
function M.kit(C, col, room)
  local P = C.PLANET[col.world]
  local order, core = M.order(col, P)
  local kit = C.bill(col, #order, order)
  local silo, extra = silo_bill(C, P, col, order), {}
  -- Most haulers fit the whole survey. For smaller holds skip a unit
  -- together with anything that needs it, then try the next complete unit.
  if stacks(kit) > room then
    local chosen, skipped, first = {}, {}, 0
    kit = {}
    for i, id in ipairs(order) do
      for d in pairs(col.units[id].deps or {}) do if skipped[d] then skipped[id] = true end end
      if not skipped[id] then
        chosen[#chosen+1] = id
        local b = C.bill(col, #chosen, chosen)
        if stacks(b) <= room then
          kit = b
          if i <= core then first = #chosen end
        else
          chosen[#chosen], skipped[id] = nil, true
        end
      end
    end
    order, core = chosen, first
  end
  -- Repair stock uses spare room, never displacing a construction order.
  local left = room - stacks(kit)
  local function fill(n, q)
    local have, size = kit[n] or 0, prototypes.item[n].stack_size
    local add = math.min(q, left * size + (-have) % size)
    if add <= 0 then return 0 end
    kit[n] = have + add
    left = left - ceil(kit[n] / size) + ceil(have / size)
    return add
  end
  for n, q in pairs(P.SPARE) do fill(n, q) end
  -- A little more than the drawing asks for. (Three plates short, the last chamber of one colony waited a hundred and twenty thousand ticks for the next ship.)
  for n, q in pairs(P.MARGIN or {}) do fill(n, q) end
  -- And of the silo whatever still fits, small loads first.
  local names = {}
  for n, q in pairs(silo) do if q > 0 then names[#names + 1] = n end end
  local function load(n) return silo[n] / prototypes.item[n].stack_size end
  table.sort(names, function(a, b) if load(a) ~= load(b) then return load(a) < load(b) end return a < b end)
  for _, n in ipairs(names) do local add = fill(n, silo[n]); if add > 0 then extra[n] = add end end
  return kit, #order, order, C.bill(col, core, order), extra
end

return M
