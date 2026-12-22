-- Path: forge/mod/continuous.lua | Purpose: Learn a supply priority from completed work in this world.
local M = {}
local modes = {"balanced", "science", "rocket"}
local building = {"balanced", "construction"}
local rocket_inputs = {["rocket-fuel"] = true, ["low-density-structure"] = true, ["processing-unit"] = true}
local window = 36000 -- ten simulated minutes, long enough to draw down requester buffers

-- Upper confidence bounds keep alternatives in play as the factory changes.
function M.observe(st, tick, science, parts, log, construction)
  local p = st.policy
  if not p or p.construction ~= construction then
    st.policy = {construction = construction, mode = modes[1], since = tick, science = science, parts = parts, trials = 0, scores = {}}
    return
  end
  if tick - p.since < window then return end
  local ds, dp = science - p.science, parts - p.parts
  -- Diminishing returns on both outputs reward progress on both without requiring either.
  local reward = math.log(1 + ds) + math.log(1 + dp)
  local a = p.scores[p.mode] or {n = 0, mean = 0}
  p.scores[p.mode] = a
  a.n = a.n + 1
  a.mean = a.mean + (reward - a.mean) / a.n
  p.trials = p.trials + 1
  local best, next_mode = -1
  for _, mode in ipairs(construction and building or modes) do
    local b = p.scores[mode]
    local score = b and b.mean + math.sqrt(2 * math.log(p.trials) / b.n) or math.huge
    if score > best then best, next_mode = score, mode end
  end
  log{event = "priority", previous = p.mode, selected = next_mode, science = ds, parts = not construction and dp or nil, builds = construction and dp or nil, reward = reward}
  p.mode, p.since, p.science, p.parts = next_mode, tick, science, parts
end

-- Only consider research whose entire bill the factory can supply. Re-evaluate costs
-- after each level because the two repeatable Nauvis technologies scale differently.
function M.choose(force, packs)
  local available, best, cost = {}, nil, math.huge
  for _, name in ipairs(packs) do available[name] = true end
  for name, tech in pairs(force.technologies) do
    if tech.enabled and not tech.researched and tech.research_unit_count > 0 then
      local units, ready = 0, true
      for _, pre in pairs(tech.prerequisites) do if not pre.researched then ready = false end end
      for _, item in pairs(tech.research_unit_ingredients) do
        if not available[item.name] then ready = false end
        units = units + item.amount
      end
      local price = units * tech.research_unit_count
      if ready and units > 0 and (price < cost or (price == cost and name < best)) then
        best, cost = name, price
      end
    end
  end
  return best
end

function M.tick(st, force, tick, log)
  if st.built.lab and not force.current_research and tick >= (st.retry_research or 0) then
    local name = M.choose(force, st.cfg.packs)
    if name and force.add_research(name) then
      log{event = "research_selected", name = name, level = force.technologies[name].level}
    else
      st.retry_research = tick + 600
    end
  end
  if not st.miles.research then return end
  local construction = not (st.silo and st.silo.valid)
  if st.policy and st.policy.construction == construction and tick - st.policy.since < window then return end
  local stats = force.get_item_production_statistics("nauvis")
  local sets = math.huge
  for _, pack in ipairs(st.cfg.packs) do sets = math.min(sets, stats.get_output_count(pack)) end
  M.observe(st, tick, sets, construction and st.completed_units or st.parts_made or 0, log, construction)
end

function M.pause(st, item, tick)
  -- Temporarily reduce competing requests, never disable either line for a whole window.
  local p = st.policy
  if not p or (tick - p.since) % 3600 >= 1800 then return false end
  if p.mode == "construction" then return #st.queue > 0 and st.cfg.defer[item] end
  return (p.mode == "science" and rocket_inputs[item]) or (p.mode == "rocket" and st.cfg.defer[item])
end
return M
