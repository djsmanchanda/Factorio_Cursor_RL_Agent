-- Path: tests/forge_freight.lua | Purpose: Exercise the real landing bill, repacker and engineer against small inventories.
game, storage = {tick = 20000}, {}
defines = {cargo_destination = {surface = 1}, inventory = {hub_main = 1, chest = 2, rocket_silo_rocket = 3}, rocket_silo_status = {rocket_ready = 7}}
prototypes = {item = setmetatable({}, {__index = function() return {stack_size = 100, weight = 1000} end}), entity = {character = {}}}
for _, n in ipairs{"terrain","router","space","blocks","frame","design","fleet","camp","handoff","ship","gleba","fulgora","aquilo","polar","nuclear","edge","exports"} do package.loaded[n] = {} end
package.loaded.polar = {floor = function() return 1200 end, stores = {rocket = 1300, ["firearm-magazine"] = 2000, ["uranium-fuel-cell"] = 20}, spare = {["repair-pack"] = 20}}
package.loaded.ship.AMMO, package.loaded.ship.SPARE = "firearm-magazine", {inserter = 2}
local surface = {entity_prototype_collides = function() return false end, find_non_colliding_position = function(_, p) return {x=p[1], y=p[2]} end}
local logs = {}
package.loaded.engine = {
  surface = function() return surface end,
  log = function(e) logs[e.step] = e end, reorder = function() end,
  add = function(st, u)
    u.bom, u.id = u.extra, #st.units + 1
    st.units[u.id], st.queue[#st.queue+1] = u, u.id
  end,
}
package.loaded.tech = {locked = function() return false end}
package.loaded.mrp = {recipes = function() return {} end}
local C, H, M, X = require("colony"), require("hand"), require("manifest"), require("expedition")
X.may_go = function() return true end
local function upvalue(fn, name)
  for i = 1, math.huge do
    local k, v = debug.getupvalue(fn, i)
    assert(k, name)
    if k == name then return v end
  end
end
local step = upvalue(X.tick, "step")
local pad, barrel, concrete, gear = "cargo-landing-pad", "lubricant-barrel", "refined-concrete", "iron-gear-wheel"
local function inventory(stock)
  return {
    get_item_count = function(n) return stock[n] or 0 end,
    count_empty_stacks = function() return 20 end,
    get_contents = function()
      local out = {}
      for n, q in pairs(stock) do if q > 0 then out[#out+1] = {name=n, count=q} end end
      return out
    end,
    insert = function(i) stock[i.name] = (stock[i.name] or 0) + i.count; return i.count end,
    remove = function(i) assert(stock[i.name] >= i.count); stock[i.name] = stock[i.name] - i.count; return i.count end,
  }
end
local aboard = {[pad]=1}
local hub = {get_inventory = function() return inventory(aboard) end}
local st = {queue={}, active={}, units={}, stock_seen={}, pairs={}, cfg={scratch={trip=1}, plan_every=30},
  silo={valid=true, position={x=300,y=0}, rocket_silo_status=7}, ship={hauler=true, p={valid=true, hub=hub}}}
local t = {kit_t=0, step="kit", world="vulcanus", whole=true, kit={[pad]=1,[barrel]=2,[concrete]=80}, core={[pad]=1,[barrel]=2,[concrete]=80}}
local case = arg[1]
if case == "hop" then
  local eng, known = package.loaded.engine, {}
  eng.force = function() return {technologies = setmetatable({}, {__index = function(_, n) return {researched = known[n] or false} end})} end
  local gap = {["processing-unit"] = 20}
  package.loaded.handoff.ride_gap = function() return gap end
  local a = {world = "vulcanus", step = "run", col = {hand = {}, silo = {valid = true}, want = {[gear] = 5}}}
  local b = {world = "gleba", step = "find"}
  st.cfg.hop = true
  st.trips, st.hand, st.ship.step = {a, b, {world = "fulgora", step = "find"}}, {away = true}, "ready"
  C.PLANET.vulcanus = C.PLANET.vulcanus or {}
  known["planet-discovery-gleba"] = true
  assert(not X.hop_to(st), "the rocket that lifts him comes first")
  gap = {}
  local i, k = X.hop_to(st); assert(i == 1 and k == 2)
  st.hand.away = nil; assert(not X.hop_to(st), "he is at home"); st.hand.away = true
  known["planet-discovery-gleba"] = nil; assert(not X.hop_to(st), "nobody has found it yet"); known["planet-discovery-gleba"] = true
  st.ship.polar = true; assert(not X.hop_to(st)); st.ship.polar = nil
  -- what he goes on with: the next kit and what the first planet still lacks, in one load
  local want = M.kit
  M.kit = function() return {[pad] = 1, [concrete] = 80, [gear] = 10}, 3, nil, {[pad] = 1, [gear] = 10}, {} end
  b.col = {queue = {1, 2, 3}}
  local load, _, first = X.hop_load(st, a, b); M.kit = want
  assert(load[pad] == 1 and load[concrete] == 80 and load[gear] == 15 and first[gear] == 15 and not first[concrete] and b.whole and b.kit[gear] == 10)
  -- over the first planet its pad takes what is over, and nothing of the next kit
  aboard[concrete], aboard[gear], aboard.pipe = 80, 15, 4
  st.ship.hop, st.ship.p.space_location = 2, {name = "vulcanus"}
  local ask = C.passing({world = "vulcanus"}, {{concrete, 50}, {gear, 9}, {"pipe", 3}}, st)
  assert(#ask == 2 and ask[1][1] == gear and ask[1][2] == 5 and ask[2][1] == "pipe" and ask[2][2] == 3)
  assert(#C.passing({world = "gleba"}, {{concrete, 50}}, st) == 1, "elsewhere everything as before")
  -- a third of what a rocket takes is enough to begin with
  local function r(share) return X.ready_first({[concrete] = 100, [gear] = 10}, function() return 0 end, function(n) return n == concrete and 40 or 10 end, function() return 1000 end, share) end
  assert(r()[gear] and not r()[concrete] and not r(0.3), "with a share both are ready, and nothing is put in front")
  -- aboard: on to the next planet with what has come, and no pick-up is open any more
  aboard[concrete], aboard[gear] = 30, 10
  hub.valid = true
  hub.get_requester_point = function() return {sections = {}, add_section = function() return {index = 1, clear_slot = function() end, set_slot = function() end} end} end
  st.ship.p.space_location = {name = "vulcanus"}
  st.silo.surface = {find_logistic_network_by_position = function() end}
  st.ship.hop, st.ship.aboard, st.ship.pick, st.ship.route, st.transfer = 2, true, 1, 1, {step = "fetch"}
  X.hop_off(st, a)
  assert(b.step == "fly" and st.ship.to == "gleba" and st.ship.p.schedule.records[1].station == "gleba" and b.kit[concrete] == 30 and b.kit[gear] == 10)
  assert(not st.transfer and not st.ship.pick and not st.ship.hop and not st.ship.aboard and not st.ship.route and st.ship.last == 1 and logs.hops.from == "vulcanus")
  print("freight: ok"); return
end
if case == "assembly" then
  -- A long belt before the yard pushed all four assembly jobs past stack 30.
  local col = {cfg={}, world=t.world, active={}, queue={}, units={}, stock_seen={}, crafts=true}
  local function add(kind, bom, deps, makes)
    local id = #col.queue+1
    col.units[id], col.queue[id] = {kind=kind, bom=bom, deps=deps, makes=makes}, id
    return id
  end
  add("pad", {[pad]=1})
  add("belt", {["transport-belt"]=3400})
  local base = add("floor", {landfill=10})
  local yard = add("yard", {["assembling-machine-2"]=2}, {[base]=true})
  add("barrels", {[barrel]=2})
  for _ = 1, 4 do
    add("foundry", {[concrete]=20, ["steel-plate"]=50, ["electronic-circuit"]=30, ["tungsten-carbide"]=50}, {[yard]=true}, true)
    add("works", {foundry=1})
  end
  add("silo", {["rocket-silo"]=1})
  assert(C.PLANET.vulcanus.SILO_KIT, "with its own concrete the first colony brings its silo along")
  C.PLANET[t.world].SILO_KIT = nil
  for _, ranked in ipairs{false,true} do
    col.cfg.export_kit = ranked
    local kit, _, order, core = M.kit(C, col, 63)
    assert(core[barrel]==2 and core[concrete]==80 and core["steel-plate"]==200 and core["electronic-circuit"]==120)
    assert(core.landfill==10 and core["assembling-machine-2"]==2 and not core.foundry and not core["tungsten-carbide"])
    assert(not core[gear] and kit[gear]>=1700 and not kit["rocket-silo"] and col.queue[2]==2 and order[2]==base)
    local tiny = M.kit(C, col, 2)
    assert(tiny[pad]==1 and tiny.landfill==10 and not tiny[concrete] and not tiny["assembling-machine-2"])
    -- Where the silo flies with the kit it brings the parts of its first rocket, comes last and never holds up the core.
    local P = C.PLANET[t.world]
    P.SILO_KIT = true
    local all, _, last, first = M.kit(C, col, 200)
    assert(all["rocket-silo"]==1 or all["steel-plate"]>kit["steel-plate"], "the silo is in the kit")
    for _, n in ipairs{"low-density-structure", "rocket-fuel"} do assert(all[n]==(kit[n] or 0)+P.STOCK[n]/2, "one rocket of "..n) end
    assert(col.units[last[#last]].kind=="silo" and not first["rocket-silo"] and first["steel-plate"]==core["steel-plate"])
    local small = M.kit(C, col, 2)
    assert(small[pad]==1 and not small["rocket-silo"], "a full hold leaves the silo behind, not the colony")
    -- A few spare plates always, and of the silo as much as there is room for: what is light first.
    P.MARGIN = {["electronic-circuit"] = 7}
    local need = 0; for _, q in pairs(kit) do need = need + math.ceil(q / 100) end
    local some, _, _, _, extra = M.kit(C, col, need + 3)
    assert(some["electronic-circuit"]==kit["electronic-circuit"]+7 and next(extra), "the margin and a part of the silo")
    for n, q in pairs(extra) do assert(some[n]>=q and not (n=="electronic-circuit")) end
    P.MARGIN = nil
    col.cfg.silo_kit = false
    assert(not M.kit(C, col, 200)["rocket-silo"], "unless told otherwise")
    col.cfg.silo_kit, P.SILO_KIT = nil, nil
  end
elseif case == "reservations" then
  st.stock_seen = {[concrete]=80,[gear]=632}
  st.ghosted, st.pending, st.aside, st.reserved = {[gear]=10}, {[gear]=20}, {[gear]=30}, {[gear]=40}
  st.standing, st.standing_more = {{gear,60}}, {{gear,100},{concrete,80}}
  st.liner = {step="run", p={valid=true, space_location={name="nauvis"}}}
  t.kit[gear] = 596
  X.freight(st, {[gear]=596,[barrel]=2,[concrete]=80})
  step.kit(st, t)
  local r = assert(logs.repacks)
  assert(r.go[gear]==432 and not r.go[concrete] and r.stay[barrel]==2 and r.stay[concrete]==80)
  assert(st.units[st.queue[1]].bom[gear]==432 and t.kit[gear]==432 and not t.whole)
  assert(t.kit[barrel]==2 and t.kit[concrete]==80 and t.step=="kit")
  aboard[gear], st.liner.p.space_location = 432, nil
  table.remove(st.queue, 1)
  game.tick = game.tick + 15000
  step.kit(st, t)
  assert(logs.repacks.go[concrete]==80 and logs.repacks.stay[barrel]==2)
elseif case == "retry" then
  -- A lost pod leaves nothing queued. Give the flight time to land,
  -- then order only the shortfall and keep a ready load independent.
  aboard[concrete] = 20
  st.stock_seen[concrete] = 60
  step.kit(st, t)
  assert(#st.queue==0 and t.step=="kit")
  game.tick = game.tick + 7300
  step.kit(st, t)
  assert(#st.queue==2 and st.units[st.queue[1]].bom[concrete]==60 and st.units[st.queue[2]].bom[barrel]==2)
  assert(t.kit[concrete]==80 and t.kit[barrel]==2)
  -- Partial success resets the wait for the remaining barrel order.
  aboard[concrete] = 80
  table.remove(st.queue, 1)
  game.tick = 56000
  step.kit(st, t)
  game.tick = 70000
  step.kit(st, t)
  assert(t.step=="kit" and t.kit[barrel]==2 and #st.queue==1)
elseif case == "partial" then
  X.freight(st, {[concrete]=80})
  st.active, st.queue = st.queue, {}
  st.silo.get_inventory = function() return {is_empty=function() return false end} end
  local line = st.units[1].loads[1]
  step.kit(st, t)
  game.tick, line.q = 61000, 30
  step.kit(st, t)
  assert(line.q==30 and not logs.partial, "recent delivery still progressing")
  game.tick = 78000
  step.kit(st, t)
  assert(line.q==0 and logs.partial.left==30 and #st.active==1 and t.step=="kit", "finish the real partial launch")
  assert(t.kit[concrete]==80 and not aboard[concrete], "do not credit the missing concrete")
elseif case == "stall" then
  X.freight(st, {[barrel]=2,[concrete]=80})
  step.kit(st, t)
  assert(t.step=="kit" and #st.queue==1 and t.kit[barrel]==2)
  game.tick = 61000
  step.kit(st, t)
  assert(t.step=="wait" and #st.queue==0 and not t.whole and t.kit[barrel]==0)
  -- Even the timeout cannot waive the pad.
  aboard[pad], t.step, t.least = nil, "kit", nil
  X.freight(st, {[pad]=1})
  game.tick = 90000
  step.kit(st, t)
  assert(t.step=="kit" and t.kit[pad]==1)
  game.tick = 98000
  step.kit(st, t)
  assert(#st.queue==1 and st.units[st.queue[1]].bom[pad]==1)
elseif case == "handoff" then
  -- Losing readiness while the hauler is in orbit should delay the ride, without cancelling a brief interruption.
  local transfer = upvalue(X.tick, "transfer")
  defines.cargo_destination = {station=1}
  local ready, launches = false, 0
  package.loaded.handoff.ready = function() return ready, ready and "ready" or "local work" end
  X.fit, C.with = function() return true end, function() end
  local cargo = inventory({})
  cargo.is_empty = function() return true end
  local silo = {valid=true, rocket_parts=0, rocket_silo_status=7, get_inventory=function() return cargo end,
    launch_rocket=function() launches = launches + 1; return true end}
  t.col = {silo=silo, hand={c={}, walk_to={}, there=true}}
  st.hand, st.trips = {away=true}, {t}
  st.transfer = {step="fetch", early=true, start=game.tick}
  st.ship.p.space_location = {name=t.world}
  st.ship.pick, st.ship.route, st.ship.there, st.ship.goal, st.ship.slots = 1, 1, game.tick-2000, 0, 0
  assert(transfer(st) and st.transfer and launches == 0, "local work still needs the engineer")
  ready, game.tick = true, game.tick + 60
  assert(transfer(st) and launches == 1, "the same pickup resumes when ready")
elseif case == "unloading" then
  local line = upvalue(X.tick, "line")
  X.fit, X.BACK = function() return true end, 500
  package.loaded.handoff.ride_gap = function() return {} end
  package.loaded.engine.force = function() return {technologies={["planet-discovery-gleba"]={researched=true}}} end
  hub.get_requester_point = function() return {add_section=function() return {index=1} end} end
  st.silo = nil
  t.step = "run"
  t.col = {silo={valid=true, rocket_parts=50, get_inventory=function() return inventory({}) end},
    hand={}, handoff="local work", queue={1,2,3}}
  st.trips = {t, {world="gleba", step="find"}}
  local function leaving(stay, cargo, low)
    local s = {p={valid=true, hub=hub, space_location={name=t.world}}, route=1, there=game.tick-stay, goal=0, load=cargo}
    st.ship = s
    aboard["firearm-magazine"] = low and 390 or 750
    if low then s.mags = {to=t.world, n=500, t=game.tick-3700} end
    line(st)
    return s.to == "nauvis"
  end
  local cargo = {[gear]=100}
  assert(not leaving(1860, cargo), "let the pod reach the ground before judging the remaining local queue")
  assert(leaving(5400, cargo), "do not wait for a long build")
  assert(leaving(1860, {}), "no delivery to settle")
  assert(leaving(3900, cargo, true), "a retreat takes precedence")
  t.col.handoff = "power"
  assert(leaving(1860, cargo), "power failure cannot be treated as local construction")
elseif case == "first-return" then
  local line, pack = upvalue(X.tick, "line"), "electromagnetic-science-pack"
  X.fit, X.BACK = function() return true end, 500
  local gap, request
  package.loaded.handoff.ride_gap = function() return gap end
  hub.get_requester_point = function()
    return {add_section=function() return {index=1, set_slot=function(_, q) request=q end} end}
  end
  st.hand, st.silo = {c={surface=surface}}, nil
  C.PLANET.fulgora = {PACK=pack}
  t.world, t.step = "fulgora", "run"
  t.col = {silo={valid=true,rocket_parts=8,get_inventory=function() return inventory({}) end}, hand={},stock_seen={}}
  st.trips = {t}
  local function pickup(n, missing, low)
    request, gap = nil, missing or {}
    t.col.stock_seen[pack] = n
    local s = {p={valid=true,hub=hub,surface=surface,space_location={name=t.world}},route=1,pick=1,
      there=game.tick-5000,up=game.tick-3600,goal=0,load={}}
    st.ship = s
    aboard["firearm-magazine"] = low and 390 or 750
    if low then s.mags = {to=t.world, n=500, t=game.tick-3700} end
    line(st)
    assert(s.aboard, "passenger must already be on the ship")
    return s.post_lift and request
  end
  assert(not pickup(49), "leave a trickle for the liner")
  assert(not pickup(197, {["rocket-fuel"]=1}), "no funded second rocket")
  assert(not pickup(197, nil, true), "leave if the ammunition is falling")
  local q = pickup(197)
  assert(q and q.value.name==pack and q.min==197 and q.minimum_delivery_count==197, "take a useful first batch after boarding")
  assert(pickup(50).min==50 and pickup(300).minimum_delivery_count==200)
  t.first=1; assert(not pickup(197), "later shipments follow normal dispatch")
elseif case == "pickup" then
  local pocket, cargo, stock = {[gear]=98}, {[gear]=2,["processing-unit"]=47}, {[gear]=534}
  local inv = inventory(pocket)
  local function chest(x, contents)
    return {x=x,y=0,ent={e={valid=true,type="container",get_inventory=function() return inventory(contents) end}}}
  end
  local c = {valid=true,position={x=0,y=0},get_main_inventory=function() return inv end,insert=inv.insert,remove_item=inv.remove}
  local h = {c=c,geared=true,burn={},cool=0,stats={},out={chest(20,{[gear]=1}),chest(80,stock)},goal={x=-500,y=0}}
  st.hand, st.silo.get_inventory, storage.F = h, function() return inventory(cargo) end, st
  st.crew_up, st.stock_seen[gear] = true, 632
  local feed = {valid=true,type="container",get_inventory=function() return inventory({}) end,insert=function() error("mall took committed gears") end}
  st.pairs[1] = {req=feed,at={x=0,y=0},want={[gear]=100}}
  X.freight(st, {[gear]=596})
  st.active, st.queue = st.queue, {}
  local u = st.units[st.active[1]]
  -- First pass has not charged the new order yet. After tracking it,
  -- only this order's own 596 may be credited back.
  u.placed, st.ghosted, st.standing_more = game.tick, {[gear]=10}, {{gear,100}}
  step.kit(st, t)
  assert(u.loads[1].commit==522)
  st.ghosted[gear], game.tick = 606, game.tick + 60
  step.kit(st, t)
  assert(u.loads[1].commit==522)
  st.standing_more, game.tick = nil, game.tick + 60
  step.kit(st, t)
  assert(u.loads[1].commit==596)
  H.plan(st)
  assert(not h.goal)
  local function act(x)
    c.position.x, h.goal, game.tick = x, nil, game.tick + 7
    H.tick(st)
  end
  act(0)
  assert(h.doing=="freight" and h.final.x==80)
  act(80)
  assert(pocket[gear]==596 and stock[gear]==36)
  st.silo.rocket_silo_status = 0
  act(80)
  assert(h.doing=="stage" and h.final.x==300)
  st.silo.rocket_silo_status = 7
  act(80)
  assert(h.doing=="rocket" and h.final.x==300)
  act(300)
  assert(cargo[gear]==598 and pocket[gear]==0 and st.units[1].loads[1].q==0)
elseif case == "twin" then
  -- Two silos: a load for each, one walk for both, each into its own rocket, and both leave.
  defines.cargo_destination = {station = 1}
  local tube, hoe = "pipe", "inserter"
  local pocket, one, two, stock, off = {}, {}, {}, {[gear] = 400, [tube] = 60, [hoe] = 90}, {}
  local inv = inventory(pocket)
  local c = {valid = true, position = {x = 0, y = 0}, crafting_queue_size = 1, get_main_inventory = function() return inv end, insert = inv.insert, remove_item = inv.remove}
  local function silo_at(x, cargo, name)
    local box = inventory(cargo); box.is_empty = function() return next(cargo) == nil end
    return {valid = true, position = {x = x, y = 0}, rocket_silo_status = 7, rocket_parts = 0, get_inventory = function() return box end,
      launch_rocket = function() off[name] = (off[name] or 0) + 1; for k in pairs(cargo) do cargo[k] = nil end; return true end}
  end
  st.silo = silo_at(300, one, "one")
  assert(#X.silos(st) == 1 and X.free_silo(st) == 1)
  st.twin = {e = silo_at(330, two, "two")}
  local h = {c = c, geared = true, burn = {}, cool = 0, stats = {}, out = {{x = 10, y = 0, ent = {e = {valid = true, type = "container", get_inventory = function() return inventory(stock) end}}}}}
  st.hand, storage.F, st.crew_up = h, st, true
  X.freight(st, {[gear] = 100, [tube] = 10}); X.freight(st, {[gear] = 50, [hoe] = 20}); X.freight(st, {[gear] = 30})
  for i = 1, 2 do local u = st.units[i]; X.berth(st, u, assert(X.free_silo(st))); u.placed = game.tick; st.active[i] = i end
  st.queue = {3}
  assert(not X.free_silo(st) and st.units[1].loads[1].x == 300 and st.units[2].loads[1].x == 330, "each load has its silo")
  local function act(x)
    c.position.x, h.goal, game.tick = x, nil, game.tick + 7
    H.tick(st)
  end
  H.plan(st)
  for _ = 1, 8 do act(10) end
  assert(pocket[gear] == 150 and pocket[tube] == 10 and pocket[hoe] == 20, "one walk collects both loads and nothing of the third")
  act(12); assert(h.doing == "rocket")
  for _ = 1, 4 do act(300) end
  assert(one[gear] == 100 and one[tube] == 10 and not one[hoe] and pocket[gear] == 50, "the first rocket gets its own share")
  -- The next load opens while he still has one for the other rocket: that one goes in first.
  X.loaded(st, st.units[1]); table.remove(st.active, 1)
  assert(X.busy(st) and not X.free_silo(st), "not before the first one has left")
  local launch, space = upvalue(X.tick, "launch"), 40
  hub.get_inventory = function() local q = inventory(aboard); q.count_empty_stacks = function() return space end; return q end
  launch(st); assert(off.one == 1 and not off.two and X.free_silo(st) == 1)
  X.berth(st, st.units[3], 1); st.units[3].placed = game.tick; st.active[2], st.queue = 3, {}
  h.pass = nil; H.plan(st); act(301)
  assert(h.doing == "rocket" and h.final.x == 330, "not back to the mall with a load for a rocket next door")
  for _ = 1, 4 do act(330) end
  assert(two[gear] == 50 and two[hoe] == 20 and (pocket[gear] or 0) == 0)
  game.tick = game.tick + 200; act(330); assert(h.doing == "freight" and h.final.x == 10, "then for the third")
  -- With little room in the hold the second pod waits until the first has docked.
  X.loaded(st, st.units[2]); space = 30; launch(st); assert(not off.two)
  game.tick = game.tick + 2500; launch(st); assert(off.two == 1 and st.launch_two == 0)
elseif case == "delivery" then
  -- The pack the labs are out of is worth a small load; what the pad is full of is worth none.
  local EM, V = "electromagnetic-science-pack", "metallurgic-science-pack"
  storage.world = "nauvis"
  local lying = {}
  st.pad = {valid = true, get_inventory = function() return inventory(lying) end}
  st.outer_in, st.bare = {[EM] = 5}, {[EM] = 0.5, [V] = 0}
  assert(X.starved(st, EM) and not X.starved(st, V), "half of the labs hold none, and none is about")
  lying[EM] = 50; assert(not X.starved(st, EM), "enough lies on the pad"); lying[EM] = 0
  aboard[EM] = 50; assert(not X.starved(st, EM), "the hauler brings some"); aboard[EM] = nil
  local cargo = {[EM] = 60}
  st.liner = {p = {valid = true, hub = {get_inventory = function() return inventory(cargo) end}}}
  assert(not X.starved(st, EM), "the liner brings some"); cargo[EM] = 0
  st.outer_in[EM] = nil; assert(not X.starved(st, EM), "the first ones are another matter"); st.outer_in[EM] = 5
  package.loaded.exports.pick = function() end
  local worth = upvalue(upvalue(X.tick, "line"), "worth")
  local function lies(world, pack, q) return {world = world, step = "run", first = 1, col = {want = {}, stock_seen = {[pack] = q}, silo = {valid = true}}} end
  C.PLANET.fulgora, C.PLANET.vulcanus = {PACK = EM, LOAD = 400, SPARE = {}}, {PACK = V, LOAD = 400, SPARE = {}}
  st.trips = {}
  assert(worth(st, lies("fulgora", EM, 212)) and not worth(st, lies("fulgora", EM, 40)))
  st.bare[EM] = 0; assert(not worth(st, lies("fulgora", EM, 212)), "with enough at home a full load is waited for")
  assert(worth(st, lies("vulcanus", V, 900))); lying[V] = 400
  assert(not worth(st, lies("vulcanus", V, 900)), "nobody wants more of these")
  -- An urgent flight used to come back with fiber alone while agricultural packs lay ready.
  local load = upvalue(upvalue(X.tick, "line"), "return_load")
  local ag, fiber = "agricultural-science-pack", {name = "carbon-fiber", amount = 80, target = 80}
  local farm = lies("gleba", ag, 843)
  C.PLANET.gleba = {PACK = ag, LOAD = 1000, SPARE = {}}
  package.loaded.exports.pick = function() return fiber end
  package.loaded.exports.enabled = function() return true end
  local route = upvalue(upvalue(X.tick, "line"), "priority_route")
  st.trips, st.outer_in[ag], st.bare[ag] = {lies("fulgora", EM, 0), farm}, 1, 0.8
  route(st, function() return true end)
  assert(st.ship.route == 2 and st.ship.urgent_pack == ag, "an export elsewhere cannot divert the flight")
  -- with no study in any lab that pack goes before the engineer who wants something, twice in a row
  do
    local eng = package.loaded.engine; local was = eng.force
    local busy = lies("vulcanus", V, 0); busy.col.hand, busy.col.want = {c = {valid = true}}, {pipe = 1}
    local list, yes = st.trips, function() return true end
    st.trips, st.ship.urged = {busy, farm}, 2
    eng.force = function() return {technologies = {}, current_research = {}} end
    route(st, yes); assert(st.ship.route == 1, "the engineer first while the labs have something")
    eng.force = function() return {technologies = {}} end
    route(st, yes); assert(st.ship.route == 2 and st.ship.urgent_pack == ag); route(st, yes); assert(st.ship.route == 2)
    route(st, yes); assert(st.ship.route == 1, "then he has his turn")
    eng.force, st.trips, st.ship.urged, st.ship.route, st.ship.idled, st.ship.urgent_pack = was, list, 1, 2, nil, ag
  end
  farm.col.silo.rocket_parts = 50
  assert(X.hurry(st.ship, farm), "what lies ready there is fetched without waiting for the load")
  farm.col.silo.rocket_parts = 10; assert(not X.hurry(st.ship, farm), "its rocket has to be paid for")
  farm.col.silo.rocket_parts = nil
  local goal, export = load(st, farm, ag, 843)
  assert(goal == 843 and not export, "bring what the labs sent us for")
  assert(select(2, load(st, farm, ag, 49)) == fiber, "too few packs for the rocket")
  do   -- a flight nobody called urgent brings what it came for and the packs home runs out of
    local why = st.ship.urgent_pack; st.ship.urgent_pack = nil
    local n, e = load(st, farm, ag, 843); assert(n == 843 and e == fiber, "both, in a rocket each")
    st.ship.urgent_pack = why
  end
  -- The first packs of Aquilo come home with the first ship, though the engineer still stands there and there are not two hundred of them.
  do
    local cp, was = "cryogenic-science-pack", package.loaded.exports.pick
    package.loaded.exports.pick = function() end
    C.PLANET.aquilo = {PACK = cp, LOAD = 1000, SPARE = {}, STOCK = {["rocket-fuel"] = 100}}
    local cold = lies("aquilo", cp, 193); cold.col.hand = {c = {valid = true}}
    local n, was_pick2 = nil, st.ship.pick
    st.ship.pick = nil
    n = load(st, cold, cp, 193); assert(n == 193, "a hundred and ninety-three stayed behind: " .. tostring(n))
    n = load(st, cold, cp, 20); assert(n == 0, "a handful waits")
    lying[cp] = 400; n = load(st, cold, cp, 193); assert(n == 0, "while home has some a full load is waited for"); lying[cp] = nil
    st.ship.pick, package.loaded.exports.pick = was_pick2, was
  end
  -- Bioflux that has lain there for long goes up beside the packs, not in their place.
  local flux, bio = {name = "bioflux", amount = 60, target = 60}, require("biolabs")
  local was_over, was_pick = bio.overdue, bio.pick
  bio.overdue, bio.pick = function() return true end, function() return flux end
  farm.col.silo.rocket_silo_status, farm.col.silo.rocket_parts = 7, 50
  goal, export = load(st, farm, ag, 843); assert(goal == 843 and export == flux, "both on one visit")
  goal, export = load(st, farm, ag, 20); assert(goal == 0 and export == flux)
  bio.overdue, bio.pick = was_over, was_pick
  cargo[ag] = 60
  assert(select(2, load(st, farm, ag, 843)) == fiber, "the liner already has the packs")
  cargo[ag] = nil
  route(st, function() return true end)
  assert(st.ship.route == 2 and st.ship.urged == 2)
  route(st, function() return true end)
  assert(st.ship.route == 1 and not st.ship.urgent_pack, "on the third trip exports get a turn")
  assert(select(2, load(st, farm, ag, 843)) == fiber, "regular trips still collect industry")
  st.ship.pick = 2
  route(st, function() return true end)
  assert(st.ship.route == 2 and not st.ship.urgent_pack)
  goal, export = load(st, farm, ag, 843)
  assert(goal == 0 and not export, "the engineer needs the rocket")
  assert(not X.rots(st, farm))
  -- Labs that were without them not long ago: fiber goes beside the packs, and it does not matter that the liner has some.
  st.ship.pick, st.bare_t = nil, {[ag] = game.tick - 30000}
  assert(X.rots(st, farm) and not X.rots(st, lies("fulgora", EM, 900)))
  goal, export = load(st, farm, ag, 843); assert(goal == 843 and export == fiber)
  goal, export = load(st, farm, ag, 40); assert(goal == 0 and export == fiber, "too few for a rocket of their own")
  cargo[ag] = 500; st.ship.urged = nil
  route(st, function() return true end); assert(st.ship.route == 2 and st.ship.urgent_pack == ag); cargo[ag] = nil
  st.bare_t[ag] = game.tick - 50000; lying[ag] = 700; assert(not X.rots(st, farm), "they have had enough for a while"); lying[ag] = 300; assert(X.rots(st, farm), "and are through with it before a ship is back"); lying[ag] = nil
  -- Fulgora's packs are laid by until Aquilo is found: two loads of them, and the next flight is theirs when less than one is about.
  do
    local E, was = require("engine"), require("engine").force
    local found = {researched = false}
    E.force = function() return {technologies = {["planet-discovery-aquilo"] = found}} end
    st.ship.pick, lying[EM], cargo[EM] = nil, 300, 0
    st.trips = {{world = "fulgora", first = 1}, {world = "gleba"}}; assert(not X.short(st, EM), "Gleba has sent none yet")
    st.trips[2].first = 1; assert(X.hoard(st, EM) and X.short(st, EM) and not X.hoard(st, V))
    cargo[EM] = 800; assert(not X.short(st, EM), "a load is on its way"); cargo[EM] = 0
    local last = {researched = true}
    E.force = function() return {technologies = {["planet-discovery-aquilo"] = found, ["rocket-turret"] = last}} end
    assert(X.hoard(st, V), "and those of Vulcanus while Aquilo is the only study left")
    found.researched = true; assert(not X.hoard(st, EM) and not X.hoard(st, V))
    -- Nobody takes Gleba's packs between that day and the first of Aquilo's own.
    farm.first, st.bare_t, st.bare[ag], st.outer_in[ag] = 1, {[ag] = game.tick}, 1, 1
    assert(not X.eats(st) and not X.rots(st, farm) and not X.starved(st, ag))
    st.trips[3] = {world = "aquilo", col = {stock_seen = {["cryogenic-science-pack"] = 10}}}
    assert(X.eats(st) and X.rots(st, farm) and X.starved(st, ag)); st.trips[3], st.bare_t = nil, nil
    -- While the last studies run Aquilo's own packs go first, twice at most, then the others.
    local cp, edge = "cryogenic-science-pack", {researched = false}
    E.force = function() return {technologies = {["planet-discovery-aquilo"] = found, ["stellar-discovery-solar-system-edge"] = edge}} end
    st.ship.polar, st.ship.urged, st.received = true, nil, {[cp] = 700}
    st.trips[3] = {world = "aquilo", step = "run", first = 1, col = {want = {}, stock_seen = {[cp] = 1800}, silo = {valid = true}}}
    farm.first, st.trips[2] = 1, farm
    assert(X.final(st) and X.cold(st) == 3)
    for _ = 1, 2 do st.ship.route = nil; route(st, function() return true end); assert(st.ship.route == 3) end
    st.ship.route = nil; route(st, function() return true end); assert(st.ship.route ~= 3)
    edge.researched = true; assert(X.final(st), "its guns are still to come"); st.miles = {edge = 1}; assert(not X.final(st)); st.miles = nil
    st.trips[3], st.ship.polar, st.ship.urged, st.received = nil, nil, nil, nil
    E.force, lying[EM] = was, 0
  end
  -- What comes down over home is counted once, whatever stays in the hold.
  local receive = upvalue(X.tick, "receive")
  st.liner, st.ship.p.space_location = nil, nil
  aboard[EM] = 300; receive(st); st.ship.p.space_location = {name = "nauvis"}; receive(st)
  aboard[EM] = 180; receive(st); receive(st)
  st.ship.p.space_location = nil; aboard[EM] = 170; receive(st); aboard[EM] = 100; receive(st)
  assert(st.received[EM] == 130, "a hundred and twenty over home, ten as it left, none that rotted on the way")
elseif case == "bulk" then
  -- Whole rockets of one kind go up by robots from every silo but the first; the engineer keeps that one and the mixed rest.
  storage.world, game.tick = "nauvis", 60000
  local slots = {}
  hub.get_requester_point = function() return {sections = {}, add_section = function() return {index = 1, clear_slot = function(k) slots[k] = nil end, set_slot = function(k, v) slots[k] = v end} end} end
  package.loaded.polar_yard.rich = function() return st.rich end
  package.loaded.liner.reserve, package.loaded.liner.borrow = function() end, function() end
  local heavy = {concrete = 10000, ["nuclear-reactor"] = 1000000}
  prototypes.item = setmetatable({}, {__index = function(_, n) return {stack_size = n == "nuclear-reactor" and 1 or 100, weight = heavy[n] or 1000} end})
  st.silo.surface = {find_logistic_network_by_position = function() return {get_item_count = function(n) return st.stock_seen[n] or 0 end} end}
  st.twin = {e = {valid = true, position = {x = 320, y = 0}, rocket_silo_status = 7}}
  st.stock_seen = {concrete = 2050, ["nuclear-reactor"] = 1, [gear] = 50}
  st.ship.polar, aboard.concrete = true, 300
  local function kit() return {concrete = 1950, ["nuclear-reactor"] = 2, [gear] = 50, [pad] = 1} end
  local all = kit()
  assert(X.bulk(st, t, all) == 0 and all.concrete == 1950 and not st.ship.bulk, "not while parts are short")
  st.rich = true
  assert(X.bulk(st, t, all) == 20 and all.concrete == 50 and all["nuclear-reactor"] == 1 and all[gear] == 50 and all[pad] == 1, "nineteen of concrete and the one reactor that is there")
  assert(st.ship.bulk.concrete == 2200 and next(slots))
  assert(X.free_silo(st) == 1); st.launch = 1; assert(not X.free_silo(st), "the second one is for robots"); st.launch = nil
  -- it is waited for as long as something comes, and then not for ever
  local open = upvalue(step.kit, "bulk_open")
  assert(open(st)); aboard.concrete = 1300; game.tick = game.tick + 17000; assert(open(st)); game.tick = game.tick + 17000; assert(open(st))
  game.tick = game.tick + 18001; assert(not open(st) and not st.ship.bulk)
  st.launch = 1; assert(X.free_silo(st) == 2); st.launch = nil
  all = kit(); X.bulk(st, t, all)
  for n, q in pairs(st.ship.bulk) do aboard[n] = q end
  assert(not open(st) and not st.ship.bulk, "all there")
  -- What the base runs on goes along: as much as home has beside the kit, as far as the hold has room, and nobody waits for it.
  local free = 40
  local inv = inventory(aboard); inv.count_empty_stacks = function() return free end
  hub.get_inventory = function() return inv end
  for k in pairs(aboard) do aboard[k] = nil end
  st.stock_seen = {["holmium-plate"] = 400, concrete = 2090, ["speed-module-2"] = 30}
  local function go() local k = {kit = {concrete = 2000, ["holmium-plate"] = 100}, part = 3, col = {queue = {1, 2, 3}}}; X.ahead(st, k); return k end
  local k = go()
  assert(k.kit["holmium-plate"] == 400 and k.extra["holmium-plate"] == 300 and k.kit.concrete == 2090 and k.kit["speed-module-2"] == 21 and not k.kit["solid-fuel"])
  free = 25; k = go(); assert(k.kit["holmium-plate"] == 100 and k.kit["speed-module-2"] == nil and k.kit.concrete == 2000, "the kit itself fills the hold")
  free = 27; k = go(); assert(k.kit["holmium-plate"] == 100 and k.kit["speed-module-2"] == 21, "small things fit where large ones do not")
elseif case == "hold" then
  -- The ship to Aquilo: what it has no use for goes down, and nothing is launched for which there is no slot.
  storage.world, game.tick = "nauvis", 60000
  local fits, tidy = upvalue(step.commission, "fits"), X.tidy
  local free, below, sent = 5, {}, {}
  for k in pairs(aboard) do aboard[k] = nil end
  aboard["firearm-magazine"], aboard.belt, aboard.inserter, aboard.rocket = 250, 54, 15, 100
  local inv = inventory(aboard); inv.count_empty_stacks = function() return free end
  hub.get_inventory = function() return inv end
  local want = {["firearm-magazine"] = 900, rocket = 800, ["rocket-turret"] = 4}
  local go = fits(st, want)
  assert(go["rocket-turret"] == 4 and go.rocket == 200 and go["firearm-magazine"] == 50, "turrets first, then two stacks of rockets, and magazines fill up their stack")
  free = 2; go = fits(st, want); assert(not go["rocket-turret"] and not go.rocket and go["firearm-magazine"] == 50)
  free = 60; go = fits(st, want); assert(go.rocket == 800 and go["firearm-magazine"] == 900)
  local ghosts = {{ghost_name = "belt"}, {ghost_name = "belt"}}
  st.ship.p.surface = {find_entities_filtered = function() return ghosts end}
  st.ship.p.space_location = {name = "nauvis"}
  local room = true
  st.pad = {valid = true, get_inventory = function() return {can_insert = function() return room end} end}
  hub.create_cargo_pod = function() return {get_inventory = function() return inventory(sent) end} end
  assert(tidy(st) and sent.belt == 52 and sent.inserter == 13 and not sent.rocket and aboard.belt == 2, "what the hull still takes, its spares and its ammunition stay")
  assert(not tidy(st), "nothing more")
  -- On a supply stop the load stays, and of the plates what its machine still works up.
  aboard["iron-plate"], aboard["speed-module-2"], aboard["iron-gear-wheel"] = 777, 23, 152
  sent["iron-plate"], sent["iron-gear-wheel"] = nil, nil
  assert(tidy(st, {["iron-plate"] = 300, ["speed-module-2"] = 23}) and aboard["iron-plate"] == 400 and aboard["speed-module-2"] == 23 and aboard["iron-gear-wheel"] == 0)
  aboard["iron-plate"], aboard["speed-module-2"], aboard["iron-gear-wheel"] = nil, nil, nil
  aboard.belt, room = 50, false; assert(not tidy(st) and aboard.belt == 50, "the pad is full")
  -- Seven hundred of its rockets are made on board, in two batches; the rest comes up finished.
  local brew, orders = upvalue(step.commission, "brew"), {}
  X.freight = function(_, items) orders[#orders + 1] = items end
  st.cfg, st.stock_seen, st.queue, st.active, free = st.cfg or {}, {explosives = 400}, {}, {}, 60
  aboard.rocket, aboard.explosives, aboard["iron-plate"] = 100, nil, 100
  st.ship.ents = {{n = "assembling-machine-2", recipe = "firearm-magazine"}}
  assert(brew(st) == 350 and #orders == 1 and orders[1].explosives == 350 and orders[1]["iron-plate"] == 600)
  assert(brew(st) == 350 and #orders == 1, "what is in the air is not ordered again")
  aboard.explosives, game.tick = 40, game.tick + 8000
  assert(brew(st) == 40 and #orders == 2 and orders[2].explosives == 350)
  -- What came up for them became magazines: without plates they would lie there for ever, too many for the next batch.
  aboard.explosives, aboard["iron-plate"], st.stock_seen["iron-plate"], game.tick = 55, 0, 500, game.tick + 8000
  assert(brew(st) == 55 and #orders == 3 and orders[3]["iron-plate"] == 310 and not orders[3].explosives, "plates again")
  assert(brew(st) == 55 and #orders == 3, "once"); aboard["iron-plate"] = 300
  aboard.explosives, game.tick = 0, game.tick + 8000
  assert(brew(st) == 0 and #orders == 3, "and then it is done")
  local later = upvalue(step.commission, "polar_stores")(st, {})
  assert(later.rocket == 600 and later.explosives == 150 and later["iron-plate"] == 300, "on later rounds too")
  -- Of what is free its own stores come first: what they still take is not there for a colony.
  local due = upvalue(upvalue(X.tick, "line"), "berth")
  aboard.rocket, aboard["firearm-magazine"], aboard["uranium-fuel-cell"], free = 600, 1000, 20, 25
  st.ship.polar = true
  assert(due(st, {world = "gleba"}) > due(st, {world = "aquilo"}) + 15)
  -- While Polar is away the mall can use spare capacity for the next turnaround.
  st.ship.step, st.ship.p.space_location = "ready", nil
  local preview = X.cargo(st)
  assert(preview and preview.quiet and #preview == 1 and preview[1][1] == "firearm-magazine" and preview[1][2] == 1000,
    "forecast only the missing magazines in flight")
  st.ship.p.space_location = {name="aquilo"}
  aboard["firearm-magazine"] = 2000; assert(not X.cargo(st), "already stocked")
  aboard["firearm-magazine"] = 1000; st.ship.edge = true; assert(not X.cargo(st), "Edge sets its own target")
  st.ship.edge = nil; st.ship.p.space_location = {name="nauvis"}
  assert(not X.cargo(st), "home loading owns the order")
  aboard.rocket = 1580; local small = upvalue(step.commission, "polar_stores")(st, {})
  assert(not small.explosives and not small["iron-plate"], "nothing to brew, nothing in the way")
  -- An order is not written anew before the silo had time to fill a rocket, and what lies at home stands in front.
  local again, wrote = upvalue(step.wait, "again"), {}
  for i = 1, 20 do if debug.getupvalue(again, i) == "orders" then debug.setupvalue(again, i, function(_, _, _, _, _, ahead) wrote[#wrote + 1] = ahead end) end end
  st.stock_seen["firearm-magazine"], aboard["firearm-magazine"] = 900, 100
  for _ = 1, 3 do again(st, st.ship, {["firearm-magazine"] = 900, ["solid-fuel"] = 40}) end
  assert(#wrote == 1 and wrote[1]["firearm-magazine"] and not wrote[1]["solid-fuel"])
  st.cfg.polar_brew, st.ship.brew = false, nil
  assert(upvalue(step.commission, "polar_stores")(st, {}).rocket == 1300)
  assert(brew(st) == 0 and #orders == 3)
else error(case) end
do   -- while the ship over home lacks solid fuel the chests rocket fuel is made from ask for none, those for other things go on
  local eng, aboard, where = package.loaded.engine, 0, "nauvis"
  local function box(n) local sec = {active = true, filters_count = 1, get_slot = function() return {value = {name = n}} end}; return sec, {get_requester_point = function() return {sections = {sec}} end} end
  local fuel, a = box("solid-fuel"); local plate, b = box("iron-plate")
  surface.find_entities_filtered = function() return {a, b} end
  storage.world = "nauvis"
  local p = {valid = true, hub = {get_inventory = function() return {get_item_count = function() return aboard end} end}, space_location = {name = "nauvis"}}
  local home = {cfg = {}, silo = {position = {}, force = "player"}, ship = {p = p, step = "ready"}}
  X.set_aside(home); assert(fuel.active)
  home.ship.all = {["solid-fuel"] = 100}; X.set_aside(home); assert(not fuel.active and plate.active)
  aboard = 100; X.set_aside(home); assert(fuel.active)
  aboard, p.space_location = 0, nil; X.set_aside(home); assert(fuel.active, "under way it needs none from here")
end
do   -- lightning rods are made by hand where there are hands; with nobody there they come whole
  C.PLANET.bare = {MADE = {["lightning-rod"] = {["stone-brick"] = 4}}, DUG = {}}
  local col = {world = "bare", queue = {1}, active = {}, units = {{bom = {["lightning-rod"] = 1}, ents = {}}}, stock_seen = {}, hand = {c = {crafting_queue = {}}}}
  local b = C.bill(col); assert(b["stone-brick"] == 4 and not b["lightning-rod"])
  col.hand.away = true; b = C.bill(col); assert(b["lightning-rod"] == 1 and not b["stone-brick"])
end
do   -- a load whose silo builds no rocket goes to the one where a rocket stands, after a while and not before
  local function silo(status, x) local empty = true; return {valid = true, rocket_silo_status = status, rocket_parts = 3, energy = 1, position = {x = x, y = 0}, get_inventory = function() return {is_empty = function() return empty end, get_contents = function() return {} end} end} end
  local one, two = silo(7, 1), silo(0, 9)
  local u = {kind = "freight", silo_no = 2, loads = {{n = "processing-unit", q = 82, x = 9, y = 0, two = true}}}
  local home = {silo = one, twin = {e = two}, active = {1}, units = {u}}
  game.tick = 50000; assert(not X.move_over(home))
  game.tick = 50000 + X.PATIENCE - 60; assert(not X.move_over(home), "a rocket takes a while")
  game.tick = 50000 + X.PATIENCE; home.launch = 1; assert(not X.move_over(home), "that one is about to leave")
  home.launch = 0; assert(X.move_over(home) and u.silo_no == 1 and u.loads[1].x == 1 and not u.loads[1].two)
  assert(not X.move_over(home), "it stays there")
end
