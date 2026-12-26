-- Path: tests/forge_industrial_control.lua | Purpose: Exercise real industrial pickups from supplied colonies, without a full campaign.
local C, E = require("colony"), require("engine")
local X, Exports = require("expedition"), require("exports")
local run = require("colony_test")
run(function(st, col, t)
  if t % 60 ~= 0 then return end
  local world = col.world
  local f = E.force()
  local stats = f.get_item_production_statistics(game.surfaces[world])
  local packs = stats.get_input_count(C.PLANET[world].PACK)
  -- The fixture supplies an unarmed pickup platform. Summon it at collection
  -- time so it does not spend the entire colony bootstrap under asteroid fire.
  if world == "fulgora" and not st.ship and t + 60 <= st.cfg.max_ticks and
    (packs < 200 or (col.stock_seen.superconductor or 0) < 60 or (col.stock_seen["holmium-plate"] or 0) < 100) then return end
  if not st.ship then
    local p = f.create_space_platform{name = "Collect", planet = world, starter_pack = "space-platform-starter-pack"}
    p.apply_starter_pack()
    p.hub.request_missing_construction_materials = false
    st.ship = {p = p}
    st.trips = {{world=world, col=col, step="run"}, {world="aquilo", step="find"}}
    if world == "gleba" then
      f.technologies["carbon-fiber"].researched = true
      p.hub.get_inventory(defines.inventory.hub_main).insert{name="carbon",count=100}
    end
  end
  local tr = st.trips[1]
  -- Only the prerequisite shipment is simulated. The material itself must
  -- travel through a provider, local silo and a real rocket to the hub.
  if packs >= 200 then tr.first = tr.first or game.tick end
  local order = st.order
  if order and X.holds(st,order.name) >= order.target then
    col.exported = col.exported or {}
    col.exported[order.name] = X.holds(st,order.name)
    X.orders(st,st.ship,{},world)
    st.order = nil
  end
  if not st.order then
    local q = Exports.pick(st,tr,X.holds,game.tick)
    if q then
      X.orders(st,st.ship,{[q.name]=q.target},world,q.amount)
      st.order = q
    end
  end
  local fiber = X.holds(st,"carbon-fiber")
  local sc, plates = X.holds(st,"superconductor"), X.holds(st,"holmium-plate")
  local done = world == "gleba" and fiber >= 80 or world == "fulgora" and sc >= 60 and plates >= 100
  if t % 6000 == 0 or done or t + 60 > st.cfg.max_ticks then
    local r = C.report(col)
    r.event,r.world,r.aboard,r.order,r.aux = "industrial",world,{fiber,sc,plates},st.order,col.aux and true or false
    r.stock = {col.stock_seen["carbon-fiber"] or 0,col.stock_seen.superconductor or 0,col.stock_seen["holmium-plate"] or 0}
    E.log(r)
  end
  if done or t + 60 > st.cfg.max_ticks then script.finish_test(done) end
end)
