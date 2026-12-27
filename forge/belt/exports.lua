-- Path: forge/belt/exports.lua | Purpose: Collect off-world supplies before the Aquilo refit monopolises the hauler.
local M = {}
local fiber, turret = "carbon-fiber", "rocket-turret"
-- One pickup per stop. The Fulgora items stay aboard for the landing kit.
local goods = {
  gleba = {{fiber, 80}},
  fulgora = {{"superconductor", 60}, {"holmium-plate", 100}},
}
-- An itinerary with Aquilo collects them unless told otherwise: without the fiber no ship leaves for
-- it, and nothing at home can make that. What a game says itself counts, either way.
function M.on(cfg)
  if not cfg then return false end
  if cfg.industrial_exports or cfg.given and cfg.given.industrial_exports ~= nil then return cfg.industrial_exports == true end
  for _,w in ipairs(cfg.planets or {}) do if w == "aquilo" then return true end end
  return false
end
function M.enabled(st)
  if not M.on(st.cfg) then return false end
  for _,t in ipairs(st.trips or {}) do if t.world == "aquilo" then return true end end
  return false
end
-- Can this colony ever give it? One that was drawn without the chests cannot, and nobody waits for that.
local function gives(t, n)
  if t.step ~= "run" or not t.col then return false end
  return t.world ~= "fulgora" or t.col.role and t.col.role.conductor_store ~= nil or (t.col.stock_seen or {})[n] and t.col.stock_seen[n] > 0 or false
end

-- A landing pad is a provider to robots. Register it for the home engineer
-- too, since the hand planner counts only the inventories it can visit.
function M.receive(st)
  if not M.enabled(st) or not st.pad_outer or not st.pad or not st.pad.valid or st.export_pad == st.pad then return end
  local point = st.pad.get_requester_point()
  local sec = point.sections[1] or point.add_section()
  sec.set_slot(6, {value={type="item",name=fiber,quality="normal"}, min=80, import_from=storage.world or "nauvis"})
  if st.hand then
    local found = false
    for _,q in ipairs(st.hand.out) do if q.ent.e == st.pad then found = true end end
    if not found then
      local x,y = st.pad.position.x,st.pad.position.y
      st.hand.out[#st.hand.out+1] = {ent={n=st.pad.name,e=st.pad,x=x,y=y},x=x,y=y}
    end
  end
  st.export_pad = st.pad
end

local function home(st,n)
  local stock = (st.stock_seen or {})[n] or 0
  if st.pad and st.pad.valid then
    stock = math.max(stock,st.pad.get_inventory(defines.inventory.cargo_landing_pad_main).get_item_count(n))
  end
  return stock
end
local function required(st,n,amount,holds)
  if n ~= fiber then return amount end
  return math.max(0,amount - 20 * (home(st,turret) + holds(st,turret)) - home(st,fiber))
end

-- Run this check before any platform deconstruction or manual freight order.
-- The home mall can build the turrets only after the fiber has landed.
function M.gap(st,holds)
  if not M.enabled(st) or st.ship.polar then return end
  for _,world in ipairs{"gleba","fulgora"} do for _,t in ipairs(st.trips) do if t.world == world then
    for _,v in ipairs(goods[world]) do
      local n = v[1]
      local gap = required(st,n,v[2],holds) - (n == fiber and 0 or holds(st,n))
      if gap > 0 and gives(t,n) then return world,n,gap end
    end
  end end end
end

function M.pick(st,t,holds,now)
  if not M.enabled(st) or st.ship.polar or not t.first or not goods[t.world] then return end
  if now < (t.export_retry or 0) or not (t.col.silo and t.col.silo.valid) then return end
  if st.ship.pick and st.trips[st.ship.pick] == t then return end
  if t.world == "fulgora" then
    local m = t.col.role["electromagnetic-science-pack"]
    if not m or not m.valid or m.products_finished == 0 then return end
  end
  for _,v in ipairs(goods[t.world]) do
    local n = v[1]
    local target = required(st,n,v[2],holds)
    local delta = target - holds(st,n)
    if delta > 0 and (t.col.stock_seen[n] or 0) >= delta then
      return {name=n, target=target, amount=delta}
    end
  end
end
return M
