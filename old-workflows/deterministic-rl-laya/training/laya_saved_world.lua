-- Path: training/laya_saved_world.lua | Purpose: Read facts and validate funded plans on an owned, paused saved-world copy.
-- Executed by the Python adapter through guarded RCON; this is not a deployed mod.
local surface = assert(game.surfaces.nauvis)
local force = assert(game.forces.player)
assert(game.tick_paused and game.ticks_to_run == 0, "saved-world clock must be paused")

-- A plan query needs exact identities, not an index of the entire factory.
-- The radius is only a broad phase. A neighbour must never count as built.
local function plan_target(action)
  local pos = action.position
  local pending = false
  for _, e in pairs(surface.find_entities_filtered{force=force, position=pos, radius=0.05}) do
    local center = e.position
    if center.x == pos.x and center.y == pos.y then
      if e.type == "entity-ghost" then
        if e.ghost_name == action.entity then pending = true end
      elseif e.name == action.entity then
        return "built"
      end
    end
  end
  return pending and "pending" or "missing"
end

if request.inspect then
  local result = {built=0, pending=0, missing=0}
  for _, phase in ipairs(request.inspect.phases) do
    for _, action in ipairs(phase.actions) do
      local state = plan_target(action)
      result[state] = result[state] + 1
    end
  end
  return result
end

local function contents(inventory)
  local result = {}
  for key, v in pairs(inventory.get_contents()) do
    if type(v) == "number" then result[key] = v
    elseif v.quality == "normal" then result[v.name] = (result[v.name] or 0) + v.count end
  end
  return result
end

local facts = {version="saved-world-v1", tick=game.tick, surface="nauvis", force="player",
  mods=script.active_mods, networks={}, ports={}, poles={}, machines={}, resources={},
  player_stock={}, production={}, consumption={}, researched={}, pending_ghosts=0,
  infrastructure_counts={}, recipes={}, recipe_observations={}, enabled_recipes={}}
local generation = {}
local containers = {}
local ghosts = {}
local filter = {force=force}
if request.candidates then
  -- Funding depends on the whole network, including outstanding ghosts.
  filter.type = {"roboport", "logistic-container", "entity-ghost"}
end
local status_names = {}
for name, id in pairs(defines.entity_status) do status_names[id] = name end
for _, e in pairs(surface.find_entities_filtered(filter)) do
  local name = e.name
  facts.infrastructure_counts[name]=(facts.infrastructure_counts[name] or 0)+1
  local etype = e.type
  if etype == "generator" or etype == "solar-panel" or etype == "electric-energy-interface" then
    local ok, id = pcall(function() return e.electric_network_id end)
    if ok and id then generation[tostring(id)] = true end
  elseif etype == "roboport" and e.logistic_network then
    local net = e.logistic_network; local id = tostring(net.network_id)
    if not facts.networks[id] then facts.networks[id] = {items={}, reserved={},
      construction_robots=net.all_construction_robots, available_construction_robots=net.available_construction_robots,
      logistic_robots=net.all_logistic_robots, available_logistic_robots=net.available_logistic_robots} end
    table.insert(facts.ports, {position=e.position, network=id, energy=e.energy,
      construction_radius=e.prototype.construction_radius, logistic_radius=e.prototype.logistic_radius})
  elseif etype == "electric-pole" then
    table.insert(facts.poles, {name=e.name, position=e.position, wire=e.prototype.get_max_wire_distance(),
      supply=e.prototype.get_supply_area_distance(), grid=tostring(e.electric_network_id),
      generated=false})
  elseif etype == "mining-drill" or etype == "furnace" or etype == "assembling-machine" or etype == "rocket-silo" then
    local m={name=e.name, position=e.position, energy=e.energy,status=status_names[e.status] or "unknown"}
    if e.type~="mining-drill" then local recipe=e.get_recipe(); m.recipe=recipe and recipe.name end
    if etype~="mining-drill" then
      m.unit_number=e.unit_number
      local ok, count=pcall(function() return e.products_finished end)
      if ok then m.products_finished=count end
    end
    if request.include_ingredient_shortages and etype=="assembling-machine" and
        (m.status=="item_ingredient_shortage" or m.status=="no_ingredients") then
      local recipe=e.get_recipe()
      local inv=e.get_inventory(defines.inventory.crafter_input)
      if recipe and inv then
        local missing={}
        for _, part in pairs(recipe.ingredients) do
          if part.type=="item" and inv.get_item_count({name=part.name, quality="normal"})<part.amount then
            missing[part.name]=true
          end
        end
        if next(missing) then m.missing_solid_ingredients=missing end
      end
    end
    table.insert(facts.machines,m)
  elseif etype == "logistic-container" then
    table.insert(containers, e)
  elseif etype == "entity-ghost" then
    facts.pending_ghosts = facts.pending_ghosts + 1
    table.insert(ghosts, e)
  end
end
for _, pole in ipairs(facts.poles) do
  pole.generated = generation[pole.grid] == true
end
local function logistic_network_for(pos)
  for _, port in ipairs(facts.ports) do
    if port.energy > 0 and math.abs(pos.x - port.position.x) <= port.logistic_radius
      and math.abs(pos.y - port.position.y) <= port.logistic_radius then
      return port.network
    end
  end
  return nil
end
local function in_logistic_network(pos, id)
  for _, port in ipairs(facts.ports) do
    if port.network == id and port.energy > 0
      and math.abs(pos.x - port.position.x) <= port.logistic_radius
      and math.abs(pos.y - port.position.y) <= port.logistic_radius then
      return true
    end
  end
  return false
end
-- Provider/storage inventories are transferable. Requester/buffer inventories,
-- machine WIP, player inventories and flying-bot cargo stay separate.
for _, e in ipairs(containers) do
  local mode=e.prototype.logistic_mode
  if mode=="passive-provider" or mode=="active-provider" or mode=="storage" then
    local net=e.logistic_network
    local net_id=net and tostring(net.network_id) or logistic_network_for(e.position)
    local entry=net_id and facts.networks[net_id]
    if entry then
      for name,count in pairs(contents(e.get_inventory(defines.inventory.chest))) do
        entry.items[name]=(entry.items[name] or 0)+count
      end
    end
  end
end
-- Iterate ghosts only after collecting every network, independent of entity order.
for _, e in ipairs(ghosts) do
  local gpos = e.position
  local seen_nets = {}
  for _, port in ipairs(facts.ports) do
    if not seen_nets[port.network]
      and math.abs(gpos.x - port.position.x) <= port.construction_radius
      and math.abs(gpos.y - port.position.y) <= port.construction_radius then
      seen_nets[port.network] = true
      local entry = facts.networks[port.network]
      if entry then
        for _, item in pairs(e.ghost_prototype.items_to_place_this or {}) do
          entry.reserved[item.name] = (entry.reserved[item.name] or 0) + item.count
        end
      end
    end
  end
end

local function in_network(pos, id)
  for _, port in ipairs(facts.ports) do
    if port.network==id and port.energy>0 and math.abs(port.position.x-pos.x)<=port.construction_radius-2
      and math.abs(port.position.y-pos.y)<=port.construction_radius-2 then return true end
  end
  return false
end
local function validate(candidate)
  local bounds = request.bounds
  local network=candidate.network
  if candidate.network_anchor then
    network=nil
    for _,port in ipairs(facts.ports) do
      if port.position.x==candidate.network_anchor.x and port.position.y==candidate.network_anchor.y then network=port.network end
    end
  end
  local net=network and facts.networks[network]
  if not net or net.construction_robots==0 then return "no_construction_network" end
  local bill={}
  for _, phase in ipairs(candidate.plan.phases) do
    for _, a in ipairs(phase.actions) do
      if a.action_type~="place_ghost" then return "ghosts_only" end
      local p=a.position
      if p.x<bounds.x_min+2 or p.y<bounds.y_min+2 or p.x>=bounds.x_max_exclusive-2 or p.y>=bounds.y_max_exclusive-2 then return "scope" end
      if not in_network(p,network) then return "construction_coverage" end
      local prototype=prototypes.entity[a.entity]
      if not prototype then return "prototype" end
      if prototype.type=="logistic-container" then
        if not in_logistic_network(p,network) then return "logistic_coverage" end
        if net.logistic_robots==0 then return "no_logistic_robots" end
      end
      local item=(prototype.items_to_place_this or {})[1]
      if not item then return "unfundable_prototype" end
      if plan_target(a) ~= "built" then
        bill[item.name]=(bill[item.name] or 0)+item.count
        if not surface.can_place_entity{name=a.entity,position=p,direction=defines.direction[a.direction or "north"],force=force} then return "collision" end
      end
      if a.recipe then
        local r=force.recipes[a.recipe]
        if not r or not r.enabled then return "recipe_unavailable" end
        local supported=false
        for _,category in pairs(r.categories or r.prototype.categories or {}) do
          if prototype.crafting_categories and prototype.crafting_categories[category] then supported=true end
        end
        if not supported then return "recipe_category" end
        if prototype.ingredient_count and prototype.ingredient_count>0 and #r.ingredients>prototype.ingredient_count then return "recipe_ingredients" end
      end
    end
  end
  for name,count in pairs(bill) do
    if (net.items[name] or 0)-(net.reserved[name] or 0)<count then return "item_shortfall:"..name end
  end
  return nil,bill
end
if request.candidates then
  local results={}
  for _, c in ipairs(request.candidates) do local reason,bill=validate(c); results[c.option_id]={reason=reason,bill=bill} end
  return {tick=game.tick, validations=results}
end

for _, p in pairs(game.players) do
  local inv=p.get_main_inventory()
  if inv then facts.player_stock[p.name]=contents(inv) end
end
local tech_count = 0
local tech_level_sum = 0
for name, tech in pairs(force.technologies) do
  if tech.researched then
    facts.researched[name]=true
    tech_count = tech_count + 1
  end
  if tech.level then tech_level_sum = tech_level_sum + tech.level end
end
local stats=force.get_item_production_statistics(surface)
local recipe_names={"iron-plate","copper-plate","stone-brick","steel-plate","iron-gear-wheel","copper-cable",
  "electronic-circuit","transport-belt","inserter","long-handed-inserter","medium-electric-pole",
  "assembling-machine-1","electric-mining-drill","electric-furnace","requester-chest","passive-provider-chest",
  "roboport","pipe","underground-belt","splitter","assembling-machine-2","chemical-plant","oil-refinery","pumpjack"}
-- Full observation catalog is separate from the solid-only operation menu.
-- No route selection: multi-product oil recipes remain raw observed metadata.
-- When the caller holds an unchanged recipe catalog (verified by exact
-- recipe-state signature), skip rebuilding and transferring the ~390 KB
-- recipe_observations blob while still reading fresh item statistics.
local use_cached_catalog = false
local catalog_sig = nil
if request.include_catalog_sig then
  local mods_parts = {}
  for mname, mver in pairs(script.active_mods or {}) do
    table.insert(mods_parts, "m:" .. tostring(mname) .. "=" .. tostring(mver))
  end
  table.sort(mods_parts)
  local state_key = table.concat(mods_parts, ";") .. "#" .. tostring(tech_count) .. ":" .. tostring(tech_level_sum)
  local cached_entry = type(storage) == "table" and storage._laya_saved_world_catalog_sig and storage._laya_saved_world_catalog_sig[force.name or "player"] or nil
  if cached_entry and cached_entry.state_key == state_key then
    catalog_sig = cached_entry.catalog_sig
  else
    local sig_parts = {}
    for _, mp in ipairs(mods_parts) do
      table.insert(sig_parts, mp)
    end
    for name, r in pairs(force.recipes) do
      table.insert(sig_parts, name .. ":" .. (r.enabled and "1" or "0") .. ":" .. tostring(r.productivity_bonus or 0))
    end
    table.sort(sig_parts)
    local h1, h2 = 5381, 2166136261
    for _, entry in ipairs(sig_parts) do
      for i = 1, #entry do
        local b = string.byte(entry, i)
        h1 = (h1 * 33 + b) % 4294967296
        h2 = (h2 * 16777619 + b) % 4294967296
      end
    end
    catalog_sig = tostring(#sig_parts) .. ":" .. tostring(h1) .. ":" .. tostring(h2)
    if type(storage) == "table" then
      storage._laya_saved_world_catalog_sig = storage._laya_saved_world_catalog_sig or {}
      storage._laya_saved_world_catalog_sig[force.name or "player"] = {state_key = state_key, catalog_sig = catalog_sig}
    end
  end
  facts.catalog_sig = catalog_sig
  if request.cached_catalog_sig and request.cached_catalog_sig == catalog_sig and request.cached_product_items then
    use_cached_catalog = true
  end
end
if use_cached_catalog then
  facts.recipe_observations = nil
  facts.recipe_observations_cached = true
  for _, item_name in ipairs(request.cached_product_items) do
    facts.production[item_name] = stats.get_input_count(item_name)
    facts.consumption[item_name] = stats.get_output_count(item_name)
  end
else
  -- Index crafting prototypes once per survey, rather than scanning every entity
  -- prototype again for each recipe.
  local crafting_machines={}
  for machine,p in pairs(prototypes.entity) do
    if p.type=="assembling-machine" or p.type=="furnace" then
      crafting_machines[machine]={categories=p.crafting_categories or {},
        ingredient_count=p.ingredient_count or 0,speed=p.get_crafting_speed("normal")}
    end
  end
  for name,r in pairs(force.recipes) do
    local ingredients={}; local products={}
    for _,part in pairs(r.ingredients) do
      table.insert(ingredients,{name=part.name,type=part.type,amount=part.amount})
    end
    for _,part in pairs(r.products) do
      table.insert(products,{name=part.name,type=part.type,amount=part.amount,
        amount_min=part.amount_min,amount_max=part.amount_max,probability=part.probability,
        independent_probability=part.independent_probability,shared_probability=part.shared_probability,
        extra_count_fraction=part.extra_count_fraction,
        ignored_by_productivity=part.ignored_by_productivity})
      if part.type=="item" then
        facts.production[part.name]=stats.get_input_count(part.name)
        facts.consumption[part.name]=stats.get_output_count(part.name)
      end
    end
    local categories=r.categories or r.prototype.categories or {}
    local speeds={}
    for machine,p in pairs(crafting_machines) do
      local compatible=false
      for _,category in pairs(categories) do
        if p.categories[category] then compatible=true end
      end
      if compatible and p.speed>0 and (p.ingredient_count==0 or #r.ingredients<=p.ingredient_count) then
        speeds[machine]=p.speed
      end
    end
    facts.recipe_observations[name]={enabled=r.enabled,ingredients=ingredients,products=products,
      category=categories[1],categories=categories,machine_speeds=speeds,
      energy_ticks=r.energy*60,productivity_bonus=r.productivity_bonus}
  end
end
-- Query observed demand and its enabled item-recipe closure, including recipes machines already use.
-- Fluid recipes are enabled capabilities, but stay out of the solid-only geometry recipe map.
local seen={}
for _,name in ipairs(recipe_names) do seen[name]=true end
local function include(name)
  if name and not seen[name] then seen[name]=true; table.insert(recipe_names,name) end
end
for _,name in ipairs(request.extra_recipes or {}) do include(name) end
for _,machine in ipairs(facts.machines) do include(machine.recipe) end
local index=1
while index<=#recipe_names do
  local name=recipe_names[index]; index=index+1
  local r=force.recipes[name]
  if r and r.enabled then
    facts.enabled_recipes[name]=true
    local obs_ingredients = nil
    if facts.recipe_observations and facts.recipe_observations[name] then
      obs_ingredients = facts.recipe_observations[name].ingredients
    else
      obs_ingredients = {}
      for _,part in pairs(r.ingredients) do
        table.insert(obs_ingredients,{name=part.name,type=part.type,amount=part.amount})
      end
    end
    local solid=true
    for _,part in pairs(obs_ingredients) do
      if part.type=="fluid" then solid=false end
      if part.type=="item" then include(part.name) end
    end
    if solid then
      local amount=0
      for _,part in pairs(r.products) do if part.name==name then amount=part.amount or 0 end end
      if amount>0 then facts.recipes[name]={ingredients=obs_ingredients,product_amount=amount,
        energy_ticks=math.max(1,math.floor(r.energy*60+.5))} end
    end
  end
end
for _, name in ipairs({"iron-ore","copper-ore","coal","stone"}) do
  facts.production[name]=stats.get_input_count(name); facts.consumption[name]=stats.get_output_count(name)
end
for _,name in ipairs(recipe_names) do
  if prototypes.item[name] then
    facts.production[name]=stats.get_input_count(name); facts.consumption[name]=stats.get_output_count(name)
  end
end
local bounds = request.bounds
-- Survey generated terrain only. No fixture, resource or item creation.
if request.survey_terrain == false then
  facts.resources = nil
  facts.observation_scope = "deterministic_operations"
else
  local function sample(x, y)
    local resources=surface.find_entities_filtered{type="resource",area={{x-1.4,y-1.4},{x+1.4,y+1.4}}}
    local amount={}
    for _, e in pairs(resources) do
      if e.name=="iron-ore" or e.name=="copper-ore" or e.name=="coal" or e.name=="stone" then
        amount[e.name]=(amount[e.name] or 0)+e.amount
      end
    end
    for name, count in pairs(amount) do table.insert(facts.resources,{item=name,position={x=x,y=y},remaining=count}) end
  end
  -- Discard empty 8x8 groups of samples with one native query. In occupied
  -- groups keep the exact engine intersection test and original x-major order.
  local xmax, ymax = bounds.x_max_exclusive-2, bounds.y_max_exclusive-2
  for left=bounds.x_min+2.5,xmax,32 do
    local right = math.min(left+28,xmax)
    local rows = {}
    for top=bounds.y_min+2.5,ymax,32 do
      local bottom = math.min(top+28,ymax)
      local area = {{left-1.4,top-1.4},{right+1.4,bottom+1.4}}
      if surface.count_entities_filtered{type="resource",area=area,limit=1} > 0 then
        rows[#rows+1] = top
      end
    end
    for x=left,right,4 do
      for _, top in ipairs(rows) do
        for y=top,math.min(top+28,ymax),4 do
          sample(x, y)
        end
      end
    end
  end
end

return facts
