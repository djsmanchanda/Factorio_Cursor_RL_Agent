-- Path: tests/forge_gleba.lua | Purpose: Run the Gleba design and job gates with synthetic soil, inventory, and machine states.
local case = arg[1]
local function noop() end
local function yes() return true end
script, defines, storage = {register_metatable = noop}, {inventory = {crafter_input = 1}}, {}
local egg = "pentapod-egg"
local world = {find_logistic_network_by_position = noop}
game = {tick = 0, surfaces = {gleba = world}, forces = {player = {recipes = {biochamber = {enabled = true}, [egg] = {enabled = true}}}}}
local T, E, frame = require("terrain"), require("engine"), require("frame")
T.clear, T.use = yes, noop
local log = {}
E.log = function(t) log[#log + 1] = t end
local F = require("gleba_farms")
if case == "orchards" then
  local a, b, c = {x = 0, y = 0, n = 14}, {x = 240, y = 0, n = 23}, {x = 10, y = 0, n = 19}
  assert(F.pairs({a,b}, {c})[1].a == b, "distance must not cap yield at twelve")
  assert(F.pairs({a,b}, {c}, true)[1].a == a)
  assert(F.better({y = 16, j = 16}, {y = 7, j = 40}), "one fruit cannot cover for the other")
  local function count() return 9 end
  assert(F.beds(count, 0, 0) == 48)
  assert(F.beds(count, 0, 0, {[2*4096] = true, [3*4096] = true, [-3*4096] = true}) == 46)
  -- Six patches compete for five places. The far productive site survives pruning.
  local tiles = {}
  for _, p in ipairs{-100, -50, 0, 50, 100, 300} do
    local r = p == 300 and 10 or 7
    for x = p-r,p+r do for y = -r,r do tiles[#tiles+1] = {position = {x=x,y=y}} end end
  end
  storage.world = "gleba"
  world.find_tiles_filtered = function() return tiles end
  local soil = F.soils("natural-yumako-soil")
  assert(soil.rich[1].x == 300 and soil.rich[1].n == 48)
  for _, p in ipairs(soil.near) do assert(p.x < 200) end
  return
end

local hand, blocks, design = {wip = function() end}, {}, {}
package.loaded.hand, package.loaded.blocks, package.loaded.design, package.loaded.fleet = hand, blocks, design, {}
package.loaded.handoff, package.loaded.manifest = {}, {}
local C, G = require("colony"), require("gleba")
if case == "routes" then
  local a,b,c = {x=0,y=0,n=40}, {x=40,y=0,n=28}, {x=80,y=0,n=20}
  local j = {x=120,y=0,n=30}
  F.soils = function(name)
    if name == "natural-yumako-soil" then return {rich={a,b}, near={c}} end
    return {rich={j}, near={j}}
  end
  F.beds = function(_, x) return ({[0]=9, [40]=21, [80]=16, [120]=25})[x] end
  local blocked = false
  G.draw = function(col, y, nut)
    if blocked and y ~= c then col.occ[1] = true; return false, "disconnected" end
    assert(not col.occ[1], "failed plans must not leak claims")
    col.grove = {yumako = {x=y.x,y=0}, jellynut = {x=nut.x,y=0}}
    col.landfill = y == b and 70 or 0
    return true
  end
  local col = {cfg={}}
  assert(G.design(col) and col.grove.yumako.x == c.x and log[#log].policy == "near", "keep nearby farms by default")
  col.cfg.gleba_farms = true
  assert(G.design(col) and col.grove.yumako.n == 21, "choose usable beds after routing")
  blocked = true
  assert(G.design(col) and col.grove.yumako.n == 16, "retry near sites")
  assert(log[#log].event == "gleba-farms" and log[#log].tries == 3)
  -- Verify enlarged local-jelly-fuel river geometry has zero overlaps across all 4 rotations and switches G.stock off rocket-fuel once active.
  local sizes = {biochamber = 3, ["assembling-machine-2"] = 3, ["heating-tower"] = 3}
  for rot = 0, 3 do
    local fr = frame(nil, 11, -7, rot)
    local o = G._river(fr, true)
    local occ = {}
    local function mark(list)
      for _, e in ipairs(list) do
        local sz = sizes[e.n] or 1
        for x = e.x - sz / 2, e.x + sz / 2 - 1 do for y = e.y - sz / 2, e.y + sz / 2 - 1 do
          local k = math.floor(x) * 4096 + math.floor(y)
          assert(not occ[k], "gleba local_fuel overlap rot=" .. rot .. " " .. e.n .. " vs " .. tostring(occ[k]))
          occ[k] = e.n
        end end
      end
    end
    local ch = {}
    for _, v in pairs(o.C) do ch[#ch + 1] = v end
    mark(o.belts); mark(o.pipes); mark(o.small); mark(ch); mark(o.towers); mark(o.fuel_parts)
    assert(o.C.jelly_fuel and #o.fuel_parts > 20)
  end
  local fc = {local_fuel = true, role = {
    jelly_fuel = {valid = true, products_finished = 25},
    fuel_out = {valid = true, get_item_count = function() return 30 end},
  }}
  local st1 = G.stock(fc)
  assert(not st1["rocket-fuel"] and st1["processing-unit"] == 100 and fc.local_fuel_on)
  fc.role.fuel_out.get_item_count = function() return 5 end
  assert(G.stock(fc)["rocket-fuel"] == 100 and not fc.local_fuel_on)
  return
end

-- Use the real river, E.add, and colony planner. Only geography, construction
-- and the engineer's physical actions are supplied by the fixture.
local water, food, fuel, out, inside = 60, 30, 2, 0, 0
local function fluid() return water end
local function inv(f) return {get_item_count = f} end
local m = {valid=true, get_fluid_count=fluid, is_crafting=function() return false end,
  get_inventory=function() return inv(function(n) if n == egg then return inside end; return food end) end,
  get_fuel_inventory=function() return inv(function() return fuel end) end,
  get_output_inventory=function() return inv(function() return out end) end}
local pocket = {spoilage=400, nutrients=15, ["iron-plate"]=60, ["electronic-circuit"]=15, landfill=3}
local function contents()
  local list = {}
  for n,q in pairs(pocket) do list[#list+1]={name=n,count=q} end
  return list
end
local col = {world="gleba", cfg={gleba_breeder=case~="normal", handoff=false, plan_every=30}, landed=true,
  role={}, occ={}, units={}, queue={}, planned={}, active={}, dark={}, ghosted={}, base={x=0,y=0},
  hand={out={},c={valid=true,get_main_inventory=function() return {get_contents=contents} end}}}
hand.tick, hand.plan, hand.triggers = noop,noop,noop
hand.recipes = function() return {biochamber={i={[egg]=1,nutrients=5,landfill=1,["iron-plate"]=20,["electronic-circuit"]=5},y=1}} end
E.claim, E.free, E.track = noop,yes,noop
E.place = function(_, u) u.placed, u.done = game.tick, game.tick end
E.emit = function(_, _, es)
  for _,e in ipairs(es) do
    e.e = {valid=true,energy=500,get_fluid_count=fluid}
    if e.role then col.role[e.role] = e.e end
  end
end
C.silo, C.base, C.fields, C.robots, C.pump = noop,yes,noop,noop,function() return true,{} end
blocks.STEAM_TOP, blocks.STEAM_H = 0, 10
blocks.steam_head, blocks.steam_module = function() return {} end,function() return {} end
design.find_block = function() return frame(nil,0,0) end
design.run_belt, design.sip = function() return {} end, noop
assert(G.draw(col,{x=60,y=60,n=10},{x=-60,y=-60,n=10}))
local pending, roles, chamberCount = {}, {}, 0
for _,u in ipairs(col.units) do
  local k = col.up[u.id]
  if k then
    roles[k], chamberCount = u, chamberCount + 1
    assert(u.ents[1].role == k)
  end
  if k or u.loads or col.breeder and u == col.breeder.pair then pending[#pending+1] = u.id else u.done=1 end
end
assert(chamberCount == 8 and roles.science.ents[1].recipe == G.PACK and roles.egg1.ents[1].takes)
if case == "harvest" then
  storage.world, game.tick, col.queue = "gleba", 300, {}
  col.breeder = nil
  world.find_entities_filtered = function() return {} end
  local trees = 3
  world.count_entities_filtered = function(p) return p.name == "yumako-tree" and trees or 10 end
  for _, box in ipairs{"hamper1", "hamper2", "seeds1", "seeds2"} do
    col.role[box] = {valid=true, name="steel-chest", position={x=0,y=0}, get_item_count=function() return 4 end}
  end
  G.tend(col)
  assert(#col.queue == 1 and col.units[col.queue[1]].bom.yumako == 200)
  assert(log[#log-1].low and log[#log-1].seeds==4 and not log[#log].low)
  col.queue, trees = {}, 8
  G.tend(col)
  assert(not log[#log].low and log[#log].fruit=="yumako" and #col.queue==0)
  local n = #log
  G.tend(col)
  assert(#log==n, "do not log unchanged tree status")
  return
end
col.queue = pending
local function tick(t) game.tick=t; C.tick({t0=0},col) end
local s = col.breeder
if case=="dry" then water=59 elseif case=="starved" then pocket.spoilage=359 elseif case=="power" then s.arm.e.energy=0 end
tick(30)
if case=="normal" or case=="dry" or case=="starved" or case=="power" then
  assert(not col.breeder and col.wish[egg]==3, "restore the three pilot crafts")
  if s then assert(s.rot.bom.spoilage==300 and s.laid.deps[s.light.id] and log[#log].step=="fallback") end
  return
end
assert(col.wish[egg]==2 and #col.by_hand==0)
pocket[egg]=1; tick(60)
assert(col.wish[egg]==2 and not s.pair.done, "one drop must keep the next hunt active")
if case=="one" then
  tick(18300); tick(18330)
  assert(not col.breeder and s.pair.done and not next(s.pair.bom) and col.wish[egg]==3)
  return
end
pocket[egg]=2; tick(90)
assert(s.pair.done and not roles.food.done and not roles.mash.done)
tick(120)
assert(#col.by_hand==1 and col.by_hand[1].item=="biochamber")
pocket.biochamber, pocket[egg]=1,1; tick(150)
assert(roles.egg1.done and not roles.food.done and not roles.mash.done)
pocket.biochamber, col.role.egg1 = nil, m
water=59; tick(180); assert(not s.rot.done and not s.laid.done)
assert(s.rot.bom.nutrients==33 and s.rot.loads[1].inlet=="input" and s.rot.loads[2].inlet=="fuel")
assert(s.rot.loads[1].q==30 and s.rot.loads[2].q==3 and s.old_rot.n=="spoilage")
pocket.nutrients=33; tick(210); assert(s.rot.done); pocket.nutrients=15
water, food=60,29; tick(240); assert(not s.laid.done)
food,fuel=30,1; tick(270); assert(not s.laid.done)
if case=="timeout" then
  tick(18300); tick(18330)
  assert(not col.breeder and s.laid.deps[s.light.id] and not s.laid.done and col.wish[egg]==2)
  return
end
fuel=2; tick(300)
assert(s.laid.done and col.role.lay.use_filters)
pocket[egg], inside = 0,1; tick(600)
assert(col.breeder and col.breeds and col.role.lay.use_filters and not col.wish[egg])
inside,out=0,2; tick(900)
assert(not col.breeder and col.role.lay.use_filters and not roles.science.done)
assert(roles.science.deps[s.light.id] and roles.science.deps[s.laid.id])
local refill = col.units[#col.units]
pocket.spoilage = 0
tick(930); assert(col.wish[egg]==2 and col.wish.spoilage==360, "food and mash released only after output")
tick(18930); assert(refill.done and not refill.loads and not col.wish.spoilage, "optional refill must expire")
