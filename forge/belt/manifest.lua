-- First cargo and follow-up loads use the same survey, without reordering construction.
local M = {}
local ceil = math.ceil
local rank = {
  pad = 0, robots = 2, ["boiler-water"] = 3, boilers = 3, solar = 3,
  concrete = 4, acid = 4, lava = 4, ["works-pipe"] = 4, works = 4,
  yard = 4, barrels = 4, foundry = 5, drill = 5, ["coal-mine"] = 5,
  ["coal-belt"] = 5, water = 5, chamber = 5, yumako = 5, jellynut = 5,
  river = 6, ["river-belt"] = 6, ["river-pipe"] = 6, speed = 9,
}
-- Pull the dependencies of each stage with it (e.g. landfill under a boiler).
function M.order(col)
  local order, pending, priority, seen = {}, {}, {}, {}
  for i, id in ipairs(col.queue) do
    local u = col.units[id]
    priority[id] = id == col.root and 1 or rank[u.kind] or 7
    pending[id] = i
    order[i] = id
  end
  local function before(a,b)
    if priority[a] ~= priority[b] then return priority[a] < priority[b] end
    return pending[a] < pending[b]
  end
  table.sort(order, before)
  local out = {}
  local function add(id)
    if seen[id] then return end
    seen[id] = true
    local deps = {}
    for d in pairs(col.units[id].deps or {}) do if pending[d] then deps[#deps+1] = d end end
    table.sort(deps, before)
    for _, d in ipairs(deps) do add(d) end
    out[#out+1] = id
  end
  for _, id in ipairs(order) do add(id) end
  return out
end

local function stacks(b)
  local n = 0
  for k,q in pairs(b) do n = n + ceil(q / prototypes.item[k].stack_size) end
  return n
end

function M.kit(C, col, room)
  local P = C.PLANET[col.world]
  local ranked = col.cfg and col.cfg.export_kit
  local order = ranked and M.order(col) or col.queue
  local function bill(n)
    local b = C.bill(col, n, order)
    for k,q in pairs(P.SPARE) do b[k] = (b[k] or 0) + q end
    return b
  end
  -- Keep complete work units together. When a large unit does not fit, keep
  -- looking for later jobs that share stacks with the ones already on board.
  local kit, part = {}, 0
  if ranked then
    local chosen = {}
    for _,id in ipairs(order) do
      if col.units[id].kind ~= "silo" then
        chosen[part+1] = id
        local b = C.bill(col, part+1, chosen)
        for k,q in pairs(P.SPARE) do b[k] = (b[k] or 0) + q end
        if stacks(b) <= room then kit, part = b, part+1 else chosen[part+1] = nil end
      end
    end
    order = chosen
  else
    for i = #order, 1, -1 do
      kit, part = bill(i), i
      if stacks(kit) <= room then break end
    end
  end
  return kit, part, order
end

return M
