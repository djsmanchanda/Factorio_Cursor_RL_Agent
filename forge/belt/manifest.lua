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

function M.kit(C, col, room)
  local P = C.PLANET[col.world]
  local order, core = M.order(col, P)
  local kit = C.bill(col, #order, order)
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
  for n, q in pairs(P.SPARE) do
    local have, size = kit[n] or 0, prototypes.item[n].stack_size
    local add = math.min(q, left * size + (-have) % size)
    if add > 0 then
      kit[n] = have + add
      left = left - ceil(kit[n] / size) + ceil(have / size)
    end
  end
  return kit, #order, order, C.bill(col, core, order)
end

return M
