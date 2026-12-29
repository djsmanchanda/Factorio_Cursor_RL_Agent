-- Path: forge/belt/polar_yard.lua | Purpose: Build and arm a dedicated Polar platform in Nauvis orbit during Aquilo research, saving 350-450k post-discovery ticks.
local E = require("engine")
local S = require("space")
local K = require("tech")
local Ship = require("ship")
local Polar = require("polar")
local Edge = require("edge")
local max, min = math.max, math.min
local Y = {}
local STARTER, TILE = "space-platform-starter-pack", "space-platform-foundation"
local HUB = defines and defines.inventory and defines.inventory.hub_main or 1
local PAD_INV = defines and defines.inventory and defines.inventory.cargo_landing_pad_main or 1
local POD_INV = defines and defines.inventory and defines.inventory.cargo_unit or 1

-- Off-world exports that might be sitting aboard the old Hauler before swapping to the pre-built Polar hull.
local EXPORTS = {"superconductor", "holmium-plate", "carbon-fiber", "tungsten-carbide", "tungsten-plate", "electromagnetic-plant"}

local function home() return storage and storage.world or "nauvis" end
local function at(o) return o and o.p and o.p.valid and o.p.space_location and o.p.space_location.name or nil end
local function holds(o, item)
  local h = o and o.p and o.p.valid and o.p.hub
  return h and h.get_inventory(HUB).get_item_count(item) or 0
end

local function has_aquilo(st)
  for _, w in ipairs(st.cfg and st.cfg.planets or {}) do if w == "aquilo" then return true end end
  return false
end

-- Yield Nauvis silos whenever the Hauler, Liner, or white-science platform is using them.
local function idle_silo(st)
  if not (st.silo and st.silo.valid and st.silo.use_transitional_requests) then return false end
  if st.orbit and st.orbit.step ~= "run" then return false end
  local s = st.ship
  if s and (s.mix or s.step ~= "ready") then return false end
  if s and s.p and s.p.valid and at(s) == home() and ((s.route and s.to ~= home()) or (s.slots or 0) > 0 or (s.load and next(s.load))) then return false end
  local l = st.liner
  if l and l.step ~= "run" then return false end
  if l and l.p and l.p.valid and at(l) == home() and (l.slots or 0) > 0 then return false end
  return true
end

-- A finished rocket that nobody loads belongs to whoever has something for it. The hauler hangs over home most of the time and waits for one thing or other that is not made yet: by the rule above
-- its claim kept the silo from this ship for four hundred and thirty thousand ticks, with an empty rocket standing ready nearly all the while, and Aquilo was found with not one round aboard.
-- What is granted is granted for a while: taken back as soon as the first crate lay in the rocket, no order would ever be filled.
Y.IDLE, Y.LEASE = 1800, 9000
local FIRST = {rocket = true, explosives = true, ["iron-plate"] = true, [Ship.AMMO] = true}   -- what the ship waits for goes up before its spare parts
local function spare_rocket(st, y)
  local s = st.silo
  if not (s and s.valid and s.use_transitional_requests) then y.idle_t, y.lease = nil, nil; return false end
  if y.lease and game.tick < y.lease then return true end
  local free = s.rocket_silo_status == defines.rocket_silo_status.rocket_ready and s.get_inventory(defines.inventory.rocket_silo_rocket).is_empty()
  y.idle_t = free and (y.idle_t or game.tick) or nil
  if not free or game.tick - y.idle_t < Y.IDLE then y.lease = nil; return false end
  y.idle_t, y.lease = nil, game.tick + Y.LEASE
  return true
end
Y._spare_rocket = spare_rocket
-- (With chips by the thousand and a second silo nobody has to yield: cable for the last shells lay at home for three hundred thousand ticks, beside three finished rockets and fifteen hundred chips.)
Y.PLENTY = 900
-- (But never past the ship that supplies the colonies, as long as home has what that one still lacks: the ship for the Edge took 1,070 rockets and 4,400 magazines one after the other, and beside it the one for
-- Aquilo hung over home for 234,000 ticks without a single piece of the superconductors, fiber and chips on its list, with all the packs of the last studies waiting there. Not for ever: a thing that does
-- not come for another reason holds nobody up.)
Y.YIELD = 60000
-- (And what it shoots with, for longer: with all its load aboard and 1,885 magazines it hung over home for a hundred thousand ticks for two hundred more, every one of which the ship for the Edge took, with every
-- structure there was. Aquilo's packs lay ready and the labs had nothing to study. `Y.OUT`: what it leaves with, set by expedition.lua.)
Y.ARMS = 120000
function Y.needs(st)
  local s, seen = st.ship, st.stock_seen or {}
  if not (s and s.route and s.all and s.load_t) or at(s) ~= home() or s.to and s.to ~= home() then return false end
  local age = game.tick - s.load_t
  if s.polar and Y.OUT and age <= Y.ARMS and holds(s, "firearm-magazine") < Y.OUT + 150 then return true end
  if age > Y.YIELD then return false end
  for n, q in pairs(s.all) do local d = q - holds(s, n); if d > 0 and (seen[n] or 0) >= min(d, 10) then return true end end
  return false
end
local function plenty(st) return not Y.needs(st) and st.silos and #st.silos > 1 and st.silo and st.silo.valid and st.silo.use_transitional_requests and (st.stock_seen and st.stock_seen["processing-unit"] or 0) >= (st.block_t and 400 or Y.PLENTY) or false end   -- (with a bus of their own for chips and structures four hundred are a sign of full chests)
-- (`Y.THRIFT`: before the rocket turrets are known the ship has time, and chips go to the biolabs and their modules first)
Y.THRIFT = 450
local function early(st) return K.locked("rocket-turret") end
-- With all three parts of a rocket lying there by the hundred nobody takes one away from anybody.
function Y.rich(st)
  local seen = st.stock_seen or {}
  return (seen["processing-unit"] or 0) >= 800 and (seen["low-density-structure"] or 0) >= 800 and (seen["rocket-fuel"] or 0) >= 500
end
function Y.can(st, y)
  if y.p and Y.rich(st) and st.silos and #st.silos > 1 and st.silo and st.silo.valid and st.silo.use_transitional_requests then return true end
  -- (once it is drawn from four hundred on, as `plenty`: 405 to 447 of them lay there for 90,000 ticks, and nothing went up)
  if early(st) and (st.stock_seen and st.stock_seen["processing-unit"] or 0) < (y.p and Y.SPARE or Y.THRIFT) and not (y.lease and game.tick < y.lease) then return false end
  return plenty(st) or idle_silo(st) or spare_rocket(st, y)
end
-- A silo sends a rocket off by itself only when it is full. Seventy repair packs and a few tiles lay in one until the loan was over, went back to the stores, and came again: the ship for Aquilo
-- hung over home for four hundred and eighty thousand ticks with nine hundred rockets for it in the chests, and not one on board. What lies in the rocket for half a minute, with nothing added to
-- it, and is all of it on this ship's list, goes up as it is; and as long as such a load lies there the silo stays lent.
local function push(st, y, list)
  local s = st.silo
  if not (list and s and s.valid and s.use_transitional_requests) or s.rocket_silo_status ~= defines.rocket_silo_status.rocket_ready then y.load_n = nil; return false end
  local n = 0
  for _, i in pairs(s.get_inventory(defines.inventory.rocket_silo_rocket).get_contents()) do
    if (list[i.name] or 0) <= 0 then y.load_n = nil; return false end
    n = n + i.count
  end
  if n == 0 then y.load_n = nil; return false end
  if n ~= y.load_n then y.load_n, y.load_t = n, game.tick end
  if y.lease then y.lease = max(y.lease, game.tick + Y.IDLE + 60) end
  if game.tick - y.load_t < Y.IDLE or not s.launch_rocket({type = defines.cargo_destination.station, station = y.p.hub}) then return false end
  E.log{event = "polar_yard", step = "sent", items = n}
  y.load_n, y.ord_t = nil, game.tick + 1200
  return true
end

local function publish(st, want)
  if not want or not next(want) then st.standing_yard = nil; return end
  local out = {}
  for n, q in pairs(want) do if q > 0 and not (n == "rocket-turret" and K.locked(n)) then out[#out + 1] = {n, q} end end
  table.sort(out, function(a, b) return a[1] < b[1] end)
  st.standing_yard = #out > 0 and out or nil
end

Y.publish = publish
-- The same for every silo but the first one, which `push` sees to. (The last turret, one machine, two guns and seven panels lay in the second and the third till the loan was over and went back to the stores,
-- for half a million ticks: Aquilo was found with an unfinished ship overhead, and all its stores came up after that.)
local function others(st, X, y, list, held)
  if not X.unstick or not (st.silos and #st.silos > 1) then return end
  local rest = {}
  for _, s in ipairs(st.silos) do if s ~= st.silo then rest[#rest + 1] = s end end
  y.all = list
  local _, holding = X.unstick({ship = y, silo = st.silo, silos = rest, cfg = st.cfg}, y, held, 1)
  if holding and y.lease then y.lease = max(y.lease, game.tick + Y.IDLE + 60) end
end
-- Drop any off-world exports left in a retired Hauler's hub down to Nauvis pad after swapping ships.
function Y.drain_old(st, ship)
  local s, pad = ship or st.retired_hauler or st.ship, st.pad
  local h = s and s.p and s.p.valid and s.p.hub
  if not (h and pad and pad.valid) or at(s) ~= home() then return false end
  local inv, below = h.get_inventory(HUB), pad.get_inventory(PAD_INV)
  local pod, sum = nil, 0
  for _, n in ipairs(EXPORTS) do
    local q = inv.get_item_count(n)
    if q > 0 and below.can_insert{name = n, count = q} then
      pod = pod or h.create_cargo_pod()
      if not pod then return false end
      local put = pod.get_inventory(POD_INV).insert{name = n, count = q}
      if put > 0 then inv.remove{name = n, count = put}; sum = sum + put end
      if put < q then break end
    end
  end
  if not pod then return false end
  pod.cargo_pod_destination = {type = defines.cargo_destination.surface, surface = home()}
  E.log{event = "polar_yard", step = "drains_old", items = sum}
  return true
end

-- What the base on Aquilo takes most of and the mall makes slowly, from the day this ship is drawn until its first load is written: seven hundred and fifty heat pipes. (The first of them was made when the
-- engineer stood on the ice.)
Y.EARLY = {{"heat-pipe", 750}}
function Y.early(st)
  local on = st.cfg.aquilo_whole ~= false and (st.polar_yard or st.ship and st.ship.polar) and not K.locked("heat-pipe")
  local f, there = E.force and E.force(), nil
  local found = f and f.technologies and f.technologies["planet-discovery-aquilo"]
  for _, t in ipairs(st.trips or {}) do if t.world == "aquilo" then there = t; if t.col then on = false end end end
  st.standing_early = on and Y.EARLY or nil
  -- (And the modules for its machines, from the day it is found until its first packs are home. Nobody began them before the base asked, the kit had taken 440,000 ticks by then, and with half of them
  -- missing it made 170 packs in a hundred thousand ticks where another made 360.)
  if not on and type(found) ~= "number" and found and found.researched and there and not there.first and not K.locked("speed-module-2") then st.standing_early = Y.MODULES end
end
Y.MODULES = {{"speed-module-2", 48}, {"productivity-module-2", 6}}
-- What every base on Aquilo takes by the rocket, whatever the ground is like: with all its rounds aboard the ship takes that up before the planet is found, as long as home has chips to spare. (Fourteen
-- hundred of them lay idle for three hundred thousand ticks of that study, and then fifty-nine rockets went up one after the other for two hundred thousand.)
Y.KIT = {concrete = 1900, ["heat-pipe"] = 750, ["steel-plate"] = 1000, ["electric-engine-unit"] = 200, ["refined-concrete"] = 120, substation = 16, ["requester-chest"] = 18, ["fast-inserter"] = 36,
  roboport = 4, ["nuclear-reactor"] = 2, ["heat-exchanger"] = 3, ["steam-turbine"] = 6, ["chemical-plant"] = 5, ["solar-panel"] = 20, ["construction-robot"] = 28, ["logistic-robot"] = 20,
  ["low-density-structure"] = 50, ["rocket-fuel"] = 50, superconductor = 60}
-- An order written anew sends every robot on its way to a silo back to the stores with what it carries. (Every 3,600 ticks: 1,309 magazines lay in the chests for 170,000 ticks, on the list all the while, two silos stood
-- with empty rockets, and not one of them came up.) So not while something is being loaded, for as long as a load may take.
Y.CALM = 12000
local function calm(st, X, y)
  return not (X.loading and X.loading(st) and game.tick - (y.wrote or -1e9) < Y.CALM)
end
Y.FREE = 12   -- slots that stay empty
local function preload(st, X, y)
  if st.cfg.aquilo_whole == false or st.cfg.aquilo_early == false then return end
  local h = y.p.hub.get_inventory(HUB)
  local list, ground = {}, {}
  for n, q in pairs(Y.KIT) do local d = q - holds(y, n); if d > 0 and not K.locked(n) then list[n], ground[n] = q, d end end
  local rich = (st.stock_seen and st.stock_seen["processing-unit"] or 0) >= Y.SPARE and h.count_empty_stacks() > Y.FREE
  if not next(list) or not rich or not Y.can(st, y) then
    if (y.out.slots or 0) > 0 then X.orders({ship = y, silo = st.silo, cfg = st.cfg}, y.out, {}, home()); y.ord_t = 0 end
    publish(st, next(list) and ground or nil)
    return
  end
  publish(st, ground)
  others(st, X, y, ground, {})
  if push(st, y, ground) or game.tick < (y.ord_t or 0) or not calm(st, X, y) then return end
  y.wrote = game.tick
  X.orders({ship = y, silo = st.silo, cfg = st.cfg}, y.out, list, home())
  y.ord_t = game.tick + 7200
end
Y.SPARE = 400
-- Every inner planet has its base, and nobody is under way: what rockets are made of has no better use.
function Y.settled(st)
  if st.hand and st.hand.away or st.cfg.polar_early == false then return false end
  local n = 0
  for _, t in ipairs(st.trips or {}) do if t.world ~= "aquilo" and t.col and t.col.landed then n = n + 1 end end
  return n >= #(st.cfg.planets or {}) - 1 and n > 0
end
-- And nothing else is waiting for what this ship is made of: the block of the second bus stands, every biolab has its beacons, and chips lie there. (Drawn before that, with beacons for the silos beside it, it took the
-- chips and the steel of both: six loads of modules in the biolabs at 2.95 million ticks and not eighteen, a thousand packs more for the last study, and Aquilo was found 109,000 ticks later.)
function Y.idle(st)
  if (st.stock_seen and st.stock_seen["processing-unit"] or 0) < Y.THRIFT then return false end
  -- (a few of its pieces that wait for one thing or other do not count)
  local left = 0
  for _, l in ipairs{st.queue or {}, st.active or {}} do for _, id in ipairs(l) do
    local u = st.units[id]
    if u and u.kind:find("^k%-") then left = left + 1 end
  end end
  if left > 8 then return false end
  if st.cfg.biolabs and not K.locked("biolab") then for _, g in ipairs(st.bio_row and st.bio_row.gaps or {}) do if not g.done then return false end end end
  return not st.cfg.biolabs or not K.locked("biolab")
end
-- Build and arm Polar in the background while Aquilo is being researched.
function Y.tick(st, X)
  if st.retired_hauler then
    if not Y.drain_old(st, st.retired_hauler) then st.retired_hauler = nil end
  end
  if st.cfg.parallel_polar == false or not has_aquilo(st) then return end
  if st.ship and st.ship.polar then
    st.standing_yard = nil
    local y = st.polar_yard
    if y then
      if y.p and y.p.valid and y.p.hub then
        y.p.hub.request_missing_construction_materials = false
        if (y.out and y.out.slots or 0) > 0 then X.orders({ship = y, silo = st.silo, cfg = st.cfg}, y.out, {}, home()) end
      end
      st.polar_yard = nil
    end
    return
  end
  local y = st.polar_yard
  if not y then
    -- Start once the inner Liner is running and Polar's weapons/reactor are unlocked.
    if not (st.liner and st.liner.step == "run") then return end
    -- (Not when rocket turrets are known: that study ends as the one for Aquilo begins. One machine aboard makes twelve hundred rockets in 190,000 ticks and then the magazines, so the planet was found with 961 and
    -- none, and the first piece for the ground went up 160,000 ticks later. Home had 2,500 structures and 2,000 cans of fuel lying idle for the 700,000 ticks before. The turrets come up last.)
    if K.locked("rocket") or K.locked("explosives") or (not st.cfg.polar_solar and K.locked("nuclear-reactor")) then return end
    if early(st) and not (Y.settled(st) and Y.idle(st)) then return end
    local ents, tiles = Polar.plan(not st.cfg.polar_solar)
    if not ents then return end
    y = {step = "pack", big = true, polar = true, hauler = true, ents = ents, tiles = tiles, out = {}}
    st.polar_yard = y
    E.log{event = "polar_yard", step = "drawn"}
  end
  if y.p and not y.p.valid then
    E.log{event = "polar_yard", step = "lost"}
    st.polar_yard, st.standing_yard = nil, nil
    return
  end
  local can = Y.can(st, y)
  if y.step == "pack" then
    local want = S.bill(y.ents)
    want[STARTER], want[TILE] = 1, 0
    for _, q in pairs(y.tiles) do if q[1] < -5 or q[1] > 4 or q[2] < -5 or q[2] > 4 then want[TILE] = want[TILE] + 1 end end
    local mods = 0
    if early(st) and not can then publish(st, nil); return end
    for _, e in ipairs(y.ents) do mods = mods + (e.mods or 0) end
    if mods > 0 and not K.locked("speed-module") then want["speed-module"] = mods end
    publish(st, want)
    if not can or (st.stock_seen and st.stock_seen[STARTER] or 0) < 1 then return end
    y.p = E.force().create_space_platform{name = "Polar", planet = home(), starter_pack = STARTER}
    y.step = "hub"
    E.log{event = "polar_yard", step = "hub"}
  elseif y.step == "hub" then
    if not (y.p and y.p.hub) then return end
    S.lay(y.p, y.ents, y.tiles)
    y.step = "build"
    E.log{event = "polar_yard", step = "build"}
  elseif y.step == "build" then
    local open = S.tend(y.p, y.ents)
    Polar.tend(y.p, y.ents)
    if open > 0 and game.tick % 300 < 60 then S.lay(y.p, y.ents, y.tiles) end
    local want = S.missing(y.p)
    publish(st, can and want or nil)
    -- (What the game asks for by itself comes in full rockets only. The last eleven parts lay at home for half a million ticks: ordered with a number that is enough they are up in ten thousand.)
    y.p.hub.request_missing_construction_materials = false
    if can and next(want) then
      push(st, y, want); others(st, X, y, want, {})
      if game.tick >= (y.ord_t or 0) and calm(st, X, y) then
        y.wrote = game.tick
        local list = {}
        for n, q in pairs(want) do list[n] = q + holds(y, n) end
        X.orders({ship = y, silo = st.silo, cfg = st.cfg}, y.out, list, home())
        y.ord_t = game.tick + 7200
      end
    elseif (y.out.slots or 0) > 0 then
      X.orders({ship = y, silo = st.silo, cfg = st.cfg}, y.out, {}, home()); y.ord_t = 0
    end
    -- (a dozen pieces are no reason to wait with twelve hundred rockets: they come up beside those)
    local few = 0
    for _, q in pairs(want) do few = few + q end
    if open <= 12 and few <= 12 then
      y.step, y.ord_t = "arm", 0
      E.log{event = "polar_yard", step = "arm"}
    end
  elseif y.step == "arm" or y.step == "ready" then
    if not (y.p and y.p.hub) then return end
    y.p.hub.request_missing_construction_materials = can and y.step == "arm"
    local open, roles = Polar.tend(y.p, y.ents)
    if open > 0 and game.tick % 300 < 60 then S.lay(y.p, y.ents, y.tiles) end
    S.spare(y.ents, "iron-plate", 0)
    if st.cfg.polar_brew ~= false then
      Edge.brew(y.p, y.ents, {rocket = holds(y, "iron-plate") > 1 and Polar.stores.rocket or 0})
    end
    local ready = open == 0 and Polar.ready(y.p, y.ents, roles)
    if ready and y.step == "arm" then
      y.step = "ready"
      publish(st, nil)
      X.orders({ship = y, silo = st.silo, cfg = st.cfg}, y.out, {}, home())
      y.kit_t = y.kit_t or game.tick
      E.log{event = "polar_yard", step = "ready", rockets = holds(y, "rocket"), mags = holds(y, Ship.AMMO)}
      return
    end
    if y.step == "ready" then
      -- Top up fuel cells if a long wait burns down the buffer below 16.
      if not st.cfg.polar_solar and can and holds(y, "uranium-fuel-cell") < 16 and game.tick >= (y.ord_t or 0) then
        X.orders({ship = y, silo = st.silo, cfg = st.cfg}, y.out, {["uranium-fuel-cell"] = Polar.stores["uranium-fuel-cell"]}, home())
        y.ord_t = game.tick + 7200
        return
      end
      preload(st, X, y)
      return
    end
    if can then
      local open_ = {}
      for n, q in pairs(y.list or {}) do open_[n] = q - holds(y, n) end
      others(st, X, y, open_, {})
      if push(st, y, open_) then return end
    end
    -- Order ammunition ingredients and stores on a calm cadence without colliding with Hauler flights.
    if can and game.tick >= (y.ord_t or 0) and calm(st, X, y) then
      y.wrote = game.tick
      local list, ground = {}, {}
      for n, q in pairs(open > 0 and S.missing(y.p) or {}) do list[n], ground[n] = q + holds(y, n), q end
      for n, q in pairs(Polar.spare) do
        if holds(y, n) < q then list[n] = q; ground[n] = q - holds(y, n) end
      end
      local r_have, m_have = holds(y, "rocket"), holds(y, Ship.AMMO)
      local r_need = max(0, Polar.stores.rocket - r_have)
      local m_need = max(0, Polar.stores[Ship.AMMO] - m_have)
      if r_need > 0 and st.cfg.polar_brew ~= false then
        local exp_have = holds(y, "explosives")
        local exp_want = min(r_need, 400)
        if exp_have < exp_want then list.explosives = exp_want; ground.explosives = exp_want - exp_have end
        if holds(y, "iron-plate") < 600 then list["iron-plate"] = 1000 end
      elseif r_need > 0 then
        list.rocket = Polar.stores.rocket
        ground.rocket = r_need
      end
      -- (And what home has finished, as long as launches cost nothing: 1,309 magazines and 900 rockets lay there from 2,700,000 to 2,870,000 ticks. The ship hung over them four rockets and eight hundred magazines short,
      -- waited for iron to make its own, and was not ready when the planet was found.)
      local lies, rich = st.stock_seen or {}, Y.rich(st)
      if rich and r_need > 0 and (lies.rocket or 0) >= min(r_need, 25) then list.rocket = Polar.stores.rocket; ground.rocket = r_need end
      if m_need > 0 then
        -- Local magazine maker caps at Ship.KEEP (1000); request finished magazines for the remainder.
        -- (with chips to spare they come up finished from the first on: the one machine aboard has its rockets to make)
        -- (but only while that machine has something to make them of: 2,500 magazines went up first, a hundred to a rocket, and Aquilo was found with 319 rockets aboard and a thousand explosives idle at home)
        local fed = r_need == 0 or st.cfg.polar_brew == false or holds(y, "explosives") >= 100 and holds(y, "iron-plate") >= 100 or rich and (lies[Ship.AMMO] or 0) >= min(m_need, 100)
        if not fed then
          if holds(y, "iron-plate") < 600 then list["iron-plate"] = 1000 end
        elseif m_have < Ship.KEEP - 50 and (st.stock_seen and st.stock_seen["processing-unit"] or 0) < Y.SPARE then
          if holds(y, "iron-plate") < 600 then list["iron-plate"] = 1000 end
        else
          list[Ship.AMMO] = Polar.stores[Ship.AMMO]
          ground[Ship.AMMO] = m_need
        end
      end
      -- Bring fuel cells once most ammo is aboard so the reactor doesn't burn cells while waiting for rockets.
      -- (and not before its turrets can be made: the reactor would burn one every two hundred seconds for half a million ticks)
      if not st.cfg.polar_solar and not K.locked("rocket-turret") and r_have >= Polar.least.rocket - 300 and m_have >= Polar.least[Ship.AMMO] - 400 then
        local c_have = holds(y, "uranium-fuel-cell")
        if c_have < Polar.stores["uranium-fuel-cell"] then
          list["uranium-fuel-cell"] = Polar.stores["uranium-fuel-cell"]
          ground["uranium-fuel-cell"] = Polar.stores["uranium-fuel-cell"] - c_have
        end
      end
      -- With its rounds aboard it takes on what the base takes, whatever else it still waits for.
      -- (With twice the chips it need not wait for the rounds, only keep their places free. They took from 2,522,000 to 2,781,000 ticks, with a thousand chips and eighteen hundred structures idle all that time. After the
      -- discovery forty-five loads went into the silos by hand, 3,300 ticks each, and a finished rocket stood empty for more than half of the time in both of them.)
      local chips = st.stock_seen and st.stock_seen["processing-unit"] or 0
      local function stacks(n, q) return math.ceil(q / prototypes.item[n].stack_size) end
      local rounds = r_have >= Polar.floor() and m_have >= Polar.least[Ship.AMMO]
      local kept = rounds and 0 or stacks("rocket", r_need) + stacks(Ship.AMMO, m_need) + 6   -- (and explosives and plates for them)
      if (rounds or open == 0 and chips >= 2 * Y.SPARE) and st.cfg.aquilo_whole ~= false and st.cfg.aquilo_early ~= false
        and chips >= Y.SPARE and y.p.hub.get_inventory(HUB).count_empty_stacks() > Y.FREE + kept then
        for n, q in pairs(Y.KIT) do local d = q - holds(y, n); if d > 0 and not K.locked(n) then list[n], ground[n] = max(list[n] or 0, q), max(ground[n] or 0, d) end end
        if not y.kit_t then y.kit_t = game.tick; E.log{event = "polar_yard", step = "loads ahead"} end
      end
      publish(st, ground)
      y.list = list
      X.orders({ship = y, silo = st.silo, cfg = st.cfg}, y.out, list, home(), nil, FIRST)
      y.ord_t = game.tick + 3600
    elseif not can then
      publish(st, nil)
      -- Clear active orbital requests while Hauler or Liner owns Nauvis silos so Polar never steals launches.
      if (y.out.slots or 0) > 0 then
        X.orders({ship = y, silo = st.silo, cfg = st.cfg}, y.out, {}, home())
        y.ord_t = 0
      end
    end
  end
end

-- Promote a pre-built Polar hull into st.ship at Aquilo discovery. Returns "ready", "commission", or nil (fall back to Polar.refit).
function Y.promote(st, X)
  local y = st.polar_yard
  if not (y and y.p and y.p.valid and y.p.hub) then return nil end
  if y.step ~= "ready" and y.step ~= "arm" then return nil end
  y.p.hub.request_missing_construction_materials = false
  X.orders({ship = y, silo = st.silo, cfg = st.cfg}, y.out or {}, {}, home())
  st.standing_yard = nil
  st.retired_hauler = st.ship
  -- Drain any off-world exports from the retired Hauler down to Nauvis pad (continues in Y.tick if multiple pods are needed).
  if not Y.drain_old(st, st.retired_hauler) then st.retired_hauler = nil end
  st.ship = {
    p = y.p, ents = y.ents, tiles = y.tiles, step = "ready",
    big = true, polar = true, hauler = true, whole = true,
    section = y.out and y.out.section or nil, slots = y.out and y.out.slots or 0,
  }
  local was_ready = y.step == "ready"
  st.polar_yard = nil
  E.log{event = "polar_yard", step = "promoted", ready = was_ready, rockets = holds(st.ship, "rocket"), mags = holds(st.ship, Ship.AMMO)}
  return was_ready and "ready" or "commission"
end

function Y.report(st)
  local y = st.polar_yard
  if not y then return nil end
  return {step = y.step, rockets = holds(y, "rocket"), mags = holds(y, Ship.AMMO)}
end

return Y
