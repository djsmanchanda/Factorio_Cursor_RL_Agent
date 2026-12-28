-- A landing is irreversible until there is a real rocket. The next one
-- belongs to science. Only pad and silo inventories can feed its inserters.
local H = {}
local function live(x) return x and x.valid end

-- Reserve just the passenger's rocket. The hauler can top up the export
-- buffer on a later visit. A colony with local rocket production has no
-- imported ingredients in STOCK and must not request them from Nauvis.
function H.ride_gap(col, P)
  local silo, pad = col.silo, col.pad
  local gap = {}
  if not live(silo) or not live(pad) or silo.rocket_silo_status == defines.rocket_silo_status.rocket_ready then return gap end
  local input = silo.get_inventory(defines.inventory.crafter_input)
  local inside = pad.get_inventory(defines.inventory.cargo_landing_pad_main)
  local parts = math.max(0, 50 - silo.rocket_parts)
  for _, ingredient in ipairs(prototypes.recipe["rocket-part"].ingredients) do
    local name = ingredient.name
    if P.STOCK[name] then
      local need = parts * ingredient.amount - inside.get_item_count(name) - input.get_item_count(name)
      if need > 0 then gap[name] = need end
    end
  end
  return gap
end

function H.reserve(ship, gap, held)
  local missing, changed = false, false
  for n, q in pairs(gap) do
    if (held[n] or 0) < q then
      missing = true
      if (ship.all[n] or 0) < q then ship.all[n], changed = q, true end
      ship.load[n] = math.max(q, ship.load[n] or 0)
      ship.first[n] = math.max(q, ship.first[n] or 0)
    end
  end
  return missing, changed
end
-- A silo with automatic requests can return nil for .logistic_network
-- even during a successful export. Check coverage on the actual surface.
local function same(surface, net, x)
  local n = live(x) and surface.find_logistic_network_by_position(x.position, "player")
  return n and n.network_id == net.network_id
end
H.STAY = 40000   -- how long a ready rocket waits for a piece that he should finish but the colony can do without (`stay`)
local function remote(col, net, surface, now)
  local need = {}
  for _,list in ipairs{col.queue,col.active} do
    for _,id in ipairs(list) do
      local u = col.units[id]
      -- (what is `aside` he may leave undone, unless he came back for just that)
      if u.aside and not col.crew_for then
        if u.stay then
          col.stay_t = col.stay_t or now
          if now - col.stay_t < H.STAY then return false end
        end
        goto next
      end
      -- Never strand gathering, a recipe change, terrain work or a hand load.
      if u.act or u.tiles or u.remove or u.takes or u.fold or u.swap then return false end
      for _,l in pairs(u.loads or {}) do if l.q > 0 then return false end end
      if u.extra and not u.mods then return false end
      for _,e in pairs(u.ents) do
        if not live(e.e) then
          local covered = false
          for _,n in pairs(surface.find_logistic_networks_by_construction_area({e.x,e.y},"player")) do
            if n.network_id == net.network_id then covered = true end
          end
          if not covered then return false end
          -- (what a demolisher broke robots put back when the part comes. One underground belt, of which there was no other, called off a pickup with the rocket ready and the ship on its way:
          -- a hundred thousand ticks)
          -- (nor accumulators that are still to come: the first hundred and ten stand, and robots put up the others. For those from home two engineers stood beside a ready rocket for 144,000 and
          -- 190,000 ticks, and the next planet waited for them)
          if u.kind ~= "mend" and not u.unmanned then
            local item = e.item or e.n
            need[item] = (need[item] or 0) + 1
          end
        end
      end
      ::next::
    end
  end
  for n,q in pairs(need) do if net.get_item_count(n) < q then return false end end
  return true
end

-- Is there enough for a rocket after the one on the launch pad? Parts assembled
-- for it count as well as what lies in the pad and in the silo.
function H.spare(col, P)
  local silo, pad = col.silo, col.pad
  if not live(silo) or not live(pad) then return false end
  local input, inside = silo.get_inventory(defines.inventory.crafter_input), pad.get_inventory(defines.inventory.cargo_landing_pad_main)
  for n,q in pairs(P.STOCK or {}) do
    if silo.rocket_parts + inside.get_item_count(n) + input.get_item_count(n) < math.ceil(q/2) then return false end
  end
  return true
end
-- No positive result is cached across a rocket launch or a new hand job.
function H.ready(col, P, now)
  local silo, pad, h = col.silo, col.pad, col.hand
  if not live(silo) or not live(pad) then return false,"port" end
  if not h or h.away or not live(h.c) or h.c.crafting_queue_size > 0 or h.flee then return false,"engineer" end
  if silo.rocket_silo_status ~= defines.rocket_silo_status.rocket_ready then return false,"ride" end
  if col.crew_for then return false, col.crew_for end
  local surface = silo.surface
  local net = surface.find_logistic_network_by_position({col.base.x,col.base.y},"player")
  if not net or net.all_construction_robots < 1 or net.all_logistic_robots < 1 or
    not same(surface, net, silo) or not same(surface, net, col.role.packs) then return false,"network" end
  local port = surface.find_entity("roboport",{col.base.x,col.base.y})
  if #col.dark > 0 or not live(port) or port.energy <= 0 or silo.energy <= 0 then return false,"power" end
  if not remote(col,net,surface,now) then return false,"local work" end
  -- The ready passenger rocket is already on its launch pad. The next one is for
  -- the packs, and a ship brings what it takes whether anybody stands there or not.
  -- (Waiting for that: the first rocket of three colonies in four left with a few
  -- hundred packs, and the engineer stood there for a hundred thousand ticks until
  -- the hauler had been home for a second one. `export_first = true` asks for it.)
  if col.cfg and col.cfg.export_first and not H.spare(col, P) then return false,"export rocket" end
  if col.hit and now - col.hit < 3600 or surface.count_entities_filtered{type="unit",force="enemy",position=pad.position,radius=64,limit=1} > 0 then
    return false,"threat"
  end
  if not col.flow or not col.flow.good or now-col.flow.good > 3600 then return false,"flow" end
  if P.safe and not P.safe(col,surface) then return false,"spoilage" end
  return true,"ready"
end

-- Sample counters, not inventory sizes. A chest full of yesterday's packs
-- does not prove production, and an export should not look like a failure.
function H.observe(col, P, stats, now)
  local f = col.flow or {last=now}
  col.flow = f
  local n = stats.get_input_count(P.PACK)
  if n > (f.packs or 0) then f.last, f.good = now, now end
  f.packs = n
  local flow = P.FLOW or {}
  local moving = #flow > 0
  for _,name in ipairs(flow) do
    local count = stats.get_input_count(name)
    if count > (f[name] or 0) then f[name .. "_t"] = now end
    f[name] = count
    if now - (f[name .. "_t"] or -1e9) > 1800 then moving = false end
  end
  if moving then f.good = now end
  if not col.departed then return end
  -- Once an export is waiting, a backed-up belt is a courier job.
  local waiting = (col.stock_seen[P.PACK] or 0) >= 200
  local broken = not live(col.silo) or not live(col.pad) or not live(col.role.packs)
  local stalled = broken or not waiting and now - math.max(col.departed,f.last) >= 18000
  if stalled or col.crew_for then col.rescue = col.rescue or now else col.rescue = nil end
end
return H
