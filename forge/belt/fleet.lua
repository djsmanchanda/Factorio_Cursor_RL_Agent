-- Path: forge/belt/fleet.lua | Purpose: More robots when the work outruns them, and solar farms when the boilers do.
local T = require("terrain")
local E = require("engine")
local frame = require("frame")
local K = require("tech")
local B = require("blocks")
local M = {}
local floor, ceil, abs, max, min, huge = math.floor, math.ceil, math.abs, math.max, math.min, math.huge

---------------------------------------------------------------- robots
-- A hangar is a requester chest and an inserter beside a roboport: robots bring new robots, the inserter puts them to work.
local SIDE = {{1, 0, 4}, {-1, 0, 12}, {0, -1, 0}, {0, 1, 8}}
local function hangar(st)
  -- (the survey is not part of a save)
  if not T.ready() then T.survey(E.surface()) end
  for _, p in ipairs(st.ports) do if st.posts[p.k].active then
    for _, d in ipairs(SIDE) do for _, s in ipairs{-1.5, -0.5, 0.5, 1.5} do
      local function at(name, f, dir, opt) local e = {n = name, x = p.x + d[1] * f + abs(d[2]) * s, y = p.y + d[2] * f + abs(d[1]) * s, d = dir}; for k, v in pairs(opt or {}) do e[k] = v end return e end
      local ents = {at("inserter", 2.5, d[3]), at("requester-chest", 3.5, nil, {hangar = true})}
      local ok = E.free(st, ents)
      for _, e in ipairs(ents) do ok = ok and T.clear(floor(e.x), floor(e.y), 1, 1) end
      if ok then
        local finish = E.provisional(st, ents)
        local pole = E.spot(st, ents[1].x, ents[1].y, "medium-electric-pole", 3)
        finish(pole ~= nil)
        if pole then
          E.claim(st, {pole}); ents[3] = pole; E.join(st, ents)
          return E.add(st, {kind = "hangar", ents = ents, frame = p.k})
        end
      end
    end end
  end end
end
-- Do robots get there from a port that stands?
local function within(x, y)
  for _, n in ipairs(E.surface().find_logistic_networks_by_construction_area({x, y}, E.force())) do if n.all_construction_robots > 0 then return true end end
  return false
end
-- With the engineer on another planet only robots build. A piece they cannot reach stays in line until a port stands near enough. (Eighty-seven such pieces once lay open and took every
-- place there was: two hundred robots slept for four hundred thousand ticks, and the port that would have brought them there was not put down either.)
function M.reaches(u)
  for _, e in pairs(u.ents) do if not (e.e and e.e.valid) and not within(e.x, e.y) then return false end end
  return true
end
-- How many of the pieces that lie open wait for nothing but robots to get there.
function M.beyond(st)
  local home = st.hand and not st.hand.away
  if not st.hand or home and not (st.crew_up and st.cfg.scratch.outside) then st.beyond = nil; return 0 end
  if not st.beyond or game.tick - st.beyond[1] >= 600 then
    local n = 0
    for _, id in ipairs(st.active) do if not M.reaches(st.units[id]) then n = n + 1 end end
    st.beyond = {game.tick, n}
  end
  -- (the engineer at home builds out there as well, but no more of it at a time than one pair of hands can do. Eighty pieces four hundred tiles off took every place there was: eighty robots
  -- slept for four hundred thousand ticks beside a hundred and seventy-five furnaces, and the copper those were for was what the rocket parts waited for)
  return min(max(0, st.beyond[2] - (home and st.cfg.scratch.outside or 0)), #st.active)
end
-- A far site frees a place for robots only. Check the live queue on every placement:
-- the coverage census can be ten seconds old and many pieces open in one pass.
function M.can_open(st, u, cap)
  if not st.hand or #u.ents == 0 then return true end
  if not st.hand.away and (not st.beyond or #st.active < cap or u.vital or u.first) then return true end
  return M.reaches(u)
end
-- A port gets its electricity from what stands on the grid now, not from a line that was drawn for later and starts where no robot comes.
local function rewire(st, u, promote)
  local main = E.anchor(st)
  local p = main and u.ents[1]
  if not p then return end
  local all, here, n0, ids = st.grid, {}, #st.units, {}
  for _, g in ipairs(all) do local x = g.e and g.e.e; if x and x.valid and x.electric_network_id == main.electric_network_id and within(g.x, g.y) then here[#here + 1] = g end end
  if #here == 0 then return end
  if not T.ready() then T.survey(E.surface()) end
  local k = #here
  st.grid = here
  st.tag = "port line"
  local way = E.wire(st, p.x, p.y, 4)
  for i = k + 1, #here do all[#all + 1] = here[i] end
  st.grid = all
  way.dep, p.dep, u.deps = nil, nil, nil
  if #way > 0 then E.emit(st, "port-line", way, {nowire = true}) end
  for i = n0 + 1, #st.units do u.deps = u.deps or {}; u.deps[i] = true; ids[#ids + 1] = i end
  ids[#ids + 1] = u.id
  promote(st, ids)
  E.log{event = "robots", name = "wire", want = #way, x = p.x, y = p.y}
end
-- A new game has no robots until the labs know them and the second bus makes their frames. The engineer then sets the mall's roboport and puts the
-- first ones in; the other ports follow where the lines run. Robots build whatever blueprint they reach, beside the engineer.
function M.first(st, promote)
  if not st.hand or game.tick % 300 >= st.cfg.plan_every then return end
  local h = st.hand
  if not h.port then
    if K.locked("construction-robot") or K.locked("roboport") or not (st.tapped["flying-robot-frame"] or st.shop and st.shop.x and (st.stock_seen["electric-engine-unit"] or 0) > 0) then return end
    local m = st.designs[1].mall
    if not m.port then m.port, m.pole = B.OLD_MALL.port, B.OLD_MALL.pole end   -- (a world that was begun before there was a loop)
    local px, py = m.x + m.port[1], m.y + m.port[2]
    local ents = {{n = "roboport", x = px, y = py}, {n = "big-electric-pole", x = m.x + m.pole[1], y = m.y + m.pole[2]}}
    E.join(st, ents, nil, true)
    st.robots_up = true
    h.port = E.add(st, {kind = "port", key = "p0", ents = ents}).id
    local c = st.cfg.scratch.robots
    local ids = {h.port}
    for _, n in ipairs{"construction-robot", "logistic-robot"} do if not K.locked(n) then
      -- (a few at a time: the first five already build)
      for _ = 1, c.first / 5 do
        local u = E.add(st, {kind = "robots", ents = {}, extra = {[n] = 5}, loads = {{n = n, q = 5, x = px, y = py}}})
        u.deps = {[h.port] = true}
        ids[#ids + 1] = u.id
      end
    end end
    promote(st, ids)
    E.log{event = "robots", name = "first", want = c.first}
  elseif st.units[h.port].done and #st.wait_ports > 0 and (st.port_t or 0) + 1800 < game.tick then
    -- One port at a time, and first of all towards the chests with belts, inserters and plates: a hundred robots that see no parts build nothing, however
    -- much of the work lies within their reach. After that the nearest to those that stand.
    local open = 0
    for _, l in ipairs{st.queue, st.active} do for _, id in ipairs(l) do local u = st.units[id]; if u.waited then
      if h.away and not u.rewired then
        for d in pairs(u.deps or {}) do if not st.units[d].done and not M.reaches(st.units[d]) then u.rewired = true end end
        if u.rewired then st.port_t = game.tick; rewire(st, u, promote); return end
      end
      -- (one that lies where robots cannot come keeps no other from being built)
      if not h.away or M.reaches(u) then open = open + 1 end
    end end end
    if open >= 2 then return end
    local s, far = E.surface(), {}
    -- (a building camp has a network of its own that sees no chest of the mall)
    local function net(x, y) local n = s.find_logistic_network_by_position({x, y}, E.force()); return n and n.network_id end
    local home = net(st.ports[1].x, st.ports[1].y)
    local function seen(x, y) if net(x, y) ~= home then far[#far + 1] = {x, y} end end
    local function outside(e, x, y, mall)
      if not mall and net(x, y) == home then return end
      far[#far + 1] = {x, y, mall = mall}
      -- (no port is drawn near enough: one more, once)
      local near = false
      for _, q in ipairs(st.ports) do near = near or max(abs(q.x - x), abs(q.y - y)) <= 24 end
      if not near and not e.unseen then
        e.unseen = true
        if not T.ready() then T.survey(s) end
        E.cover(st, x, y, 24)
        E.log{event = "robots", name = "eyes", want = 1, x = x, y = y}
      end
    end
    for _, q in ipairs(st.part_chest) do if q[2].valid then seen(q[3], q[4]) end end
    for _, c in pairs(st.tap_chest) do if c.valid then seen(c.position.x, c.position.y) end end
    -- (the two machines for what takes a fluid as well: the one for lubricant stood full of it and asked for empty barrels six tiles out of sight, and the first ship waited for two of them)
    -- (every chest of the mall, and all of those that gather steel: nine in one factory were seen by no robot. Two crushers lay in one, half a tile too far out, for a hundred
    -- thousand ticks beside a full rocket, and a thousand plates of steel in another. Coal is for the engineer's fires)
    for _, u in ipairs(st.units) do if u.done and not u.swap and (u.kind == "mall" or u.kind == "wet" or u.kind == "tap" and u.tag ~= "coal") then for _, e in pairs(u.ents) do
      local x = e.e
      if x and x.valid and x.type == "logistic-container" and not x.logistic_network then outside(e, x.position.x, x.position.y, u.kind ~= "tap") end
    end end end
    -- (What feeds the reactors, before anything else: they stood finished and cold for four hundred thousand ticks, forty cells lay in the mall, and their chests were twenty tiles out of sight. Whatever builds
    -- robots reach is built; chests are served only from half as far. The biolabs' as well.)
    for _, u in ipairs(st.units) do if u.done and (u.kind == "pile" or u.kind == "bio-feed" or u.kind == "bio-drain") then for _, e in pairs(u.ents) do
      local x = e.e
      if x and x.valid and x.type == "logistic-container" and not x.logistic_network then
        local n = #far
        outside(e, x.position.x, x.position.y)
        if far[n + 1] then far[n + 1].first = true end
      end
    end end end
    -- (and the workshop: once robots can fill its chests nobody else has to come by, and the engineer can leave)
    if not K.locked("requester-chest") then for _, u in ipairs(st.units) do if u.done and not u.swap and u.kind == "shop" then for _, e in pairs(u.ents) do
      if e.want == "requester-chest" or e.want == "passive-provider-chest" then outside(e, e.x, e.y) end
    end end end end
    -- (robots load the rockets)
    local site = st.D2 and st.D2.silo and st.D2.silo.ents[1]
    if site then local n = #far; seen(site.x, site.y); if far[n + 1] then
      -- (while the labs are still at the silo: four ports take a hundred and eighty red circuits and as many gears, and one starter pack lay in the pockets for a
      -- hundred and forty thousand ticks because no robot could get at the rocket)
      local known = true
      for _, p in pairs(E.force().technologies["rocket-silo"].prerequisites) do known = known and p.researched end
      far[n + 1].first, far[n + 1].site = known, true
    end end
    -- the shortest chain of ports from those that stand to one of these places, by breadth. (Going straight for the nearest place, whatever came closer to
    -- it, got stuck behind the first detour: two silos of six stood finished for hundreds of thousands of ticks, and no robot could reach them.)
    local wait, hops, via, list = {}, {}, {}, {}
    for i, w in ipairs(st.wait_ports) do wait[w.key] = i end
    for _, q in ipairs(st.ports) do if st.posts[q.k] and st.posts[q.k].active then list[#list + 1] = q; hops[q.k] = 0 end end
    local i = 1
    while list[i] do
      local q = list[i]
      for _, p in ipairs(st.ports) do if not hops[p.k] and max(abs(p.x - q.x), abs(p.y - q.y)) <= 49 then
        hops[p.k] = hops[q.k] + 1; via[p.k] = via[q.k] or wait[p.k]; list[#list + 1] = p
      end end
      i = i + 1
    end
    -- The chain drawn with the second bus may run all round it. When the rocket needs its robots a straight one is worth its few ports.
    if site and not st.port_way and far[#far] and far[#far].site and far[#far].first then
      st.port_way = true
      local function near(p) return max(abs(p.x - site.x), abs(p.y - site.y)) end
      local n, up, d = huge, {off = 0}, huge
      for _, p in ipairs(st.ports) do
        if hops[p.k] and near(p) <= 24 then n = min(n, hops[p.k]) end
        if hops[p.k] == 0 then up[#up + 1] = p; d = min(d, near(p)) end
      end
      if n > 1 + ceil(max(0, d - 22) / 46) then
        T.survey(s)
        local all, m = st.ports, #up
        up.off = #all - m
        st.ports = up
        E.cover(st, site.x, site.y, 22)
        up.off, st.ports = nil, all
        for i = m + 1, #up do all[#all + 1] = up[i] end
        E.log{event = "robots", name = "chain", want = #up - m, instead = n < huge and n or nil}
        return
      end
    end
    local best, bd
    for _, f in ipairs(far) do for _, p in ipairs(st.ports) do if via[p.k] and max(abs(p.x - f[1]), abs(p.y - f[2])) <= 24 then
      local d = hops[p.k] - (f.first and 100 or f.mall and 50 or 0)
      if not bd or d < bd then best, bd = via[p.k], d end
    end end end
    -- With robots to spare the next one goes to where most of the open work lies, for each port it takes to get there. (A hundred and nineteen of them slept while the engineer
    -- laid a thousand belts by hand, and two of those lay within their reach: the ports for the others were drawn, and none was ever put up for work alone)
    if not best and st.crew_up then
      local idle = 0
      for _, n in pairs(E.force().logistic_networks[s.name] or {}) do if n.network_id == home then idle = n.available_construction_robots end end
      if idle >= (h.away and 10 or 30) then
        local at = {}
        -- (while the engineer is away what cannot be reached is still in line)
        for _, l in ipairs{st.active, h.away and st.queue or nil} do for _, id in ipairs(l) do local u = st.units[id]
          if not u.swap and not u.waited then for _, e in pairs(u.ents) do if not (e.e and e.e.valid) then
            local k = floor(e.x / 16) * 4096 + floor(e.y / 16)
            at[k] = at[k] or {floor(e.x / 16) * 16 + 8, floor(e.y / 16) * 16 + 8, 0}; at[k][3] = at[k][3] + 1
          end end end
        end end
        local top
        for _, p in ipairs(st.ports) do if via[p.k] and hops[p.k] > 0 then
          local n = 0
          for _, c in pairs(at) do if max(abs(p.x - c[1]), abs(p.y - c[2])) <= 47 then
            -- (what a port that stands reaches is no reason for another one)
            local seen_ = false
            for _, q in ipairs(st.ports) do if hops[q.k] == 0 and max(abs(q.x - c[1]), abs(q.y - c[2])) <= 47 then seen_ = true; break end end
            if not seen_ then n = n + c[3] end
          end end
          if n >= (h.away and 1 or 40 * hops[p.k]) and (not top or n / hops[p.k] > top) then top = n / hops[p.k]; best, bd = via[p.k], 500 end
        end end
        if best then E.log{event = "robots", name = "work", want = floor(top), idle = idle} end
      end
    end
    -- everything within reach: the nearest to those that stand
    if not best then for i, w in ipairs(st.wait_ports) do for _, q in ipairs(st.ports) do if st.posts[q.k] and st.posts[q.k].active then
      local d = max(abs(q.x - w.e.x), abs(q.y - w.e.y))
      if d <= 49 and (not bd or 1000 + d < bd) then best, bd = i, 1000 + d end
    end end end end
    -- (the others take red circuits and steel from the silo: they have time)
    local n = 0
    for _, p in pairs(st.posts) do if p.active then n = n + 1 end end
    if best and (bd < 1000 or n < 4 or h.away or (st.front or E.LATER) >= E.LATER) then
      local w = table.remove(st.wait_ports, best)
      st.port_t = game.tick
      local u = E.add(st, {kind = "port", key = w.key, ents = {w.e}, waited = true})
      local pole = w.road and not st.units[w.road].done and w.road or nil
      if pole then u.deps = u.deps or {}; u.deps[pole] = true end
      if bd < 1000 then promote(st, {pole or u.id, pole and u.id or nil}) end
    end
  end
end
-- Takes back what the hangar asks for once that many fly.
function M.enough(st, net)
  local want = st.fleet and st.fleet.want
  if not want or not (st.hangar and st.hangar.valid) then return end
  local sec = st.hangar.get_requester_point().sections[1]
  if not sec then return end
  local have = {net.all_construction_robots, net.all_logistic_robots}
  for i, n in ipairs{"construction-robot", "logistic-robot"} do if have[i] >= (want[n] or 0) then sec.clear_slot(i) end end
end
M.MORE = 600
M.CREW = 400     -- carriers from the day the first engineer has landed somewhere, whatever the settings say
M.LOADS = 50     -- so many more of them at a time
-- Is power really short, and not only by what everything drawn would take together? A roboport that cannot fill itself says so. (By the reckoning of the plan it was short from 1.5 to 1.9 million ticks: 140 megawatts used
-- of 175. No carrier was added in all that time, 276 of them, and not one was free in any look: finished rockets stood waiting for their loads, with 640 engines and 142 frames in the chests.)
local function dim(st)
  local low, n = 0, 0
  for i = 1, min(6, #(st.ports or {})) do
    local q = st.ports[i]
    local x = E.surface().find_entity("roboport", {q.x, q.y})
    if x and x.valid and (x.electric_buffer_size or 0) > 0 then n = n + 1; if x.energy < 0.5 * x.electric_buffer_size then low = low + 1 end end
  end
  return n == 0 or 2 * low >= n
end
M.dim = dim
-- `strain`: how long every robot of a kind has been out while work was waiting, smoothed over some minutes.
function M.robots(st, net, promote)
  local c = st.cfg.bots
  -- (the workshop's engines and batteries make frames too, long before the second bus does)
  local frames = st.tapped["flying-robot-frame"] or st.hand and st.shop and st.shop.x and (st.stock_seen["electric-engine-unit"] or 0) >= 5
  if not c or st.hand and not st.robots_up or not frames or game.tick % 60 >= st.cfg.plan_every then return end
  -- A hundred robots draw as much as a hundred furnaces, and the boilers are behind already. (Builders up to `dim` all the same: the boilers were what waited for them. In one opening a hundred and
  -- five were out from 770,000 to 1,035,000 with thirty boilers and forty engines still to place, and none was added all that time; with a hundred and eighty the shortage was over in 40,000. Off by default: with this and robot speed learnt before the silo two
  -- games out of two landed 47,000 and 56,000 ticks later than the same without.)
  local short = st.hand and st.held and dim(st)
  -- (Before anything returns: the order of the hangar stood as it was for as long as power was short and the engineer away, and the inserter emptied the chest as fast as it was filled. One home had
  -- two thousand and five hundred carriers instead of two hundred and fifty, and the kit for Gleba waited three hundred and thirty thousand ticks for its last fifteen.)
  M.enough(st, net)
  if short and (st.hand.away or not st.fleet or st.fleet.want["construction-robot"] >= (c.dim or 0)) then return end
  local waiting = #st.queue + #st.active
  st.strain = st.strain or {["construction-robot"] = 0, ["logistic-robot"] = 0}
  local out = {["construction-robot"] = net.available_construction_robots == 0 and #st.active > 6, ["logistic-robot"] = net.available_logistic_robots == 0 and waiting > 0}
  local have = {["construction-robot"] = net.all_construction_robots, ["logistic-robot"] = net.all_logistic_robots}
  if not st.fleet then st.fleet = {want = {}}; for n, q in pairs(have) do st.fleet.want[n] = q end end
  local f = st.fleet
  -- Robots that got into a chest or were lost on the way are put back. (The fleet only grew while none was missing: one camp took forty along, and the
  -- factory made do with seven for the rest of the game.)
  if st.hand and not st.hand.away then
    local open = {}
    for _, l in ipairs{st.queue, st.active} do for _, id in ipairs(l) do local u = st.units[id]; if u.kind == "robots" then for n in pairs(u.extra or {}) do open[n] = true end end end end
    for _, n in ipairs{"construction-robot", "logistic-robot"} do
      local lack = f.want[n] - have[n]
      if lack >= 3 and not open[n] and not K.locked(n) then
        local p, q = st.ports[1], min(lack, 30)
        promote(st, {E.add(st, {kind = "robots", ents = {}, extra = {[n] = q}, loads = {{n = n, q = q, x = p.x, y = p.y}}}).id})
        E.log{event = "robots", name = "back", what = n, want = f.want[n], q = q}
        return
      end
    end
  end
  -- Reserve 200 electric engines for the first rocket silo once LDS is unlocked so robot expansion never delays silo placement.
  local saving_silo = st.hand and not (st.silo and st.silo.valid) and not K.locked("low-density-structure")
  if st.cfg.engine_reserve and saving_silo and (st.stock_seen["electric-engine-unit"] or 0) < 225 then return end
  -- A new game takes the first early construction robots as fast as their parts come, in larger batches once basic coverage stands.
  if st.hand and not st.hand.away and f.want["construction-robot"] < (st.cfg.scratch.robots.early or 0) and have["construction-robot"] >= f.want["construction-robot"] - 2 and
    (st.tapped["flying-robot-frame"] or (st.stock_seen["electric-engine-unit"] or 0) >= 5 and (st.stock_seen.battery or 0) >= 10) then
    local n, p = "construction-robot", st.ports[1]
    local batch = min(st.cfg.scratch.robots.early - f.want[n], have[n] < 40 and 10 or 20)
    f.want[n] = f.want[n] + batch
    promote(st, {E.add(st, {kind = "robots", ents = {}, extra = {[n] = batch}, loads = {{n = n, q = batch, x = p.x, y = p.y}}}).id})
    E.log{event = "robots", name = n, want = f.want[n], waiting = waiting}
    return
  end
  -- Before the engineer leaves: from then on robots carry everything the mall, the benches and the rockets take. (Seventy-five of them at departure, not one ever at rest, and two hundred and forty of
  -- the others asleep: the first supply load of ten kinds took fifty-five thousand ticks to reach the silo, with all of it in the chests.)
  local crew = "logistic-robot"
  local carriers = st.cfg.carriers or 0
  if carriers > 0 and st.ship then carriers = max(carriers, M.CREW) end
  -- (Never while the builders have their hands full: made from the day the ship was begun they took the frames of a hundred of those, and the engineer left with a hundred and thirty-eight sites
  -- open instead of nine. The factory made a fifth less from then on, and the first load waited longer than before.)
  if st.hand and not short and not st.hand.away and st.ship and not K.locked("requester-chest") and f.want[crew] < carriers and have[crew] >= f.want[crew] - 2
    and 2 * net.available_construction_robots >= net.all_construction_robots
    and (st.stock_seen["electric-engine-unit"] or 0) >= 80 and (st.stock_seen.battery or 0) >= 150 and (st.stock_seen["advanced-circuit"] or 0) >= 100 then
    local p, k = st.ports[1], min(50, carriers - f.want[crew])
    f.want[crew] = f.want[crew] + k
    -- (By hand, one lot after the other. Through the hangar, all at once from 1,084,000 on, they took what the kit for the first planet waits for: he left 45,000 ticks later, and no more of them flew.)
    promote(st, {E.add(st, {kind = "robots", ents = {}, extra = {[crew] = k}, loads = {{n = crew, q = k, x = p.x, y = p.y}}}).id})
    E.log{event = "robots", name = "carriers", want = f.want[crew], waiting = waiting}
    return
  end
  -- (while the engineer is away the inserter of the hangar puts in what is missing: a fleet of fifty that was ordered to be sixty never grew again, and with every
  -- robot out feeding the mall the freighter left with three rockets' worth instead of ten)
  if st.hand and st.hand.away and not f.unit and max(f.want["logistic-robot"] - have["logistic-robot"], f.want["construction-robot"] - have["construction-robot"]) >= 3 then
    f.unit = hangar(st)
    if f.unit then promote(st, {f.unit.id}) end
  end
  -- Before the rocket silo stands, allow moderate robot growth (up to 160) once frames or surplus engines exist so bus-2 and silo construction don't stall at 60 bots.
  local pre_silo = st.hand and not (st.silo and st.silo.valid) and not K.locked("rocket-silo")
  local cap = pre_silo and min(c.most, 160) or c.most
  -- (Carriers above that once the second bus has its block. Six hundred was the end of it at two million ticks; from 3.4 million on not one was free for a third to nine tenths of the time, and all that ships, benches
  -- and silos wait for came by them: a ship for Aquilo hung over home for 258,000 ticks with everything on its list in the chests, beside a thousand electric engines nobody used.)
  local more = {["logistic-robot"] = st.block_t and not pre_silo and M.MORE or 0}
  if pre_silo and not st.tapped["flying-robot-frame"] and (st.stock_seen["electric-engine-unit"] or 0) < 25 then return end
  for _, n in ipairs(short and {"construction-robot"} or {"construction-robot", "logistic-robot"}) do
    local step = n == crew and st.silo and st.silo.valid and max(c.step, M.LOADS) or c.step
    st.strain[n] = st.strain[n] + ((out[n] and 1 or 0) - st.strain[n]) * 0.02
    if st.strain[n] > c.strain and have[n] >= f.want[n] and f.want[n] < cap + (more[n] or 0) then
      if st.hand and not st.hand.away then
        local p = st.ports[1]
        f.want[n] = f.want[n] + step; st.strain[n] = 0
        promote(st, {E.add(st, {kind = "robots", ents = {}, extra = {[n] = step}, loads = {{n = n, q = step, x = p.x, y = p.y}}}).id})
        E.log{event = "robots", name = n, want = f.want[n], waiting = waiting}
        return
      end
      if not f.unit then f.unit = hangar(st); if not f.unit then return end; promote(st, {f.unit.id}) end
      f.want[n] = f.want[n] + step
      st.strain[n] = 0
      promote(st, {E.add(st, {kind = "robots", ents = {}, extra = {[n] = step}}).id})
      E.log{event = "robots", name = n, want = f.want[n], waiting = waiting}
    end
  end
  if st.hangar and st.hangar.valid then
    local point = st.hangar.get_requester_point()
    local sec = point.sections[1] or point.add_section()
    for i, n in ipairs{"construction-robot", "logistic-robot"} do
      local lack = f.want[n] - have[n]
      if lack > 0 then sec.set_slot(i, {value = {type = "item", name = n, quality = "normal", comparator = "="}, min = lack}) else sec.clear_slot(i) end
    end
  end
end

---------------------------------------------------------------- solar farm
-- A field is 18 x 18: four rows of six panels, a band of accumulators between them and a substation in the middle that powers all of it.
-- Over a day and a night it gives one megawatt, and the accumulators carry it through the night. Roboports stand round the farm.
M.FIELD, M.FIELD_MW = 18, 1.0
function M.field(F)
  local e = {F:ent("substation", 8, 8, nil, 2, 2)}
  for _, b in ipairs{0, 3, 12, 15} do for a = 0, 15, 3 do e[#e + 1] = F:ent("solar-panel", a, b, nil, 3, 3) end end
  for b = 6, 10, 2 do for a = 0, 16, 2 do
    if not (a == 8 and b == 8) then e[#e + 1] = F:ent("accumulator", a, b, nil, 2, 2) end
  end end
  return e
end
-- Ground for `nx` by `ny` fields, well away from the factory. The nearest one beyond `st.cfg.solar.away` wins.
local function site(st, nx, ny)
  local w, h, best = nx * M.FIELD, ny * M.FIELD, nil
  for x = -T.R + 10, T.R - 10 - w, 6 do for y = -T.R + 10, T.R - 10 - h, 6 do
    local d = max(abs(x + w / 2 - st.hub.x), abs(y + h / 2 - st.hub.y))
    if d >= st.cfg.solar.away then
      local near = 1e9
      for _, p in ipairs(st.ports) do near = min(near, max(abs(p.x - x - w / 2), abs(p.y - y - h / 2))) end
      if (not best or near < best.v) and E.buildable(x - 5, y - 5, w + 10, h + 10) and E.rect_free(st, x, y, w, h) then best = {v = near, x = x, y = y, nx = nx, ny = ny, used = 0} end
    end
  end end
  return best
end
-- One more field, or nil when there is no ground left.
function M.solar(st)
  if not st.cfg.solar or not st.tapped.battery then return end
  local s = st.farm
  if not s or s.used >= s.nx * s.ny then
    if not T.ready() then T.survey(E.surface()) end
    s = site(st, 5, 4) or site(st, 3, 3) or site(st, 2, 2)
    if not s then return end
    st.farm = s
    -- all of it is taken at once, so that no pole or roboport of the first field stands in the next one
    st.tag = "farm"
    E.claim_rect(st, s.x, s.y, s.nx * M.FIELD, s.ny * M.FIELD)
    E.log{event = "farm", x = s.x, y = s.y, fields = s.nx * s.ny}
  end
  local i, j = s.used % s.nx, floor(s.used / s.nx)
  s.used = s.used + 1
  local F = frame(nil, s.x + i * M.FIELD, s.y + j * M.FIELD, 0)
  E.emit(st, "solar", M.field(F), {size = 30})
  st.solar_planned = (st.solar_planned or 0) + M.FIELD_MW
  return true
end
return M
