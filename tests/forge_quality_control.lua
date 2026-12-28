-- Path: tests/forge_quality_control.lua | Purpose: Isolated Factorio test of storage per tile and time to supply a Fulgora bank.
-- A generated test mod uses this as its entire control.lua. Never loaded by the running factory.
local tiers = {"normal", "uncommon", "rare"}
local arms = {"empty", "speed-module", "quality-module", "quality-module-2"}
local function log_row(r)
  r.tick = game.tick - storage.start
  helpers.write_file("forge.jsonl", helpers.table_to_json(r) .. "\n", true)
end

local function start()
  local cfg = helpers.json_to_table(script.test_arg)
  storage.period = cfg.battery_period or 0
  assert(storage.period == 0 or storage.period == 600)
  storage.limit = cfg.max_ticks
  storage.start, storage.lines, storage.joules = game.tick, {}, {}
  local f = game.forces.player
  -- The test grants machines, power, ingredients and the first two quality unlocks only.
  f.technologies["quality-module"].researched = true
  f.technologies["quality-module-2"].researched = true
  f.recipes.accumulator.enabled = true
  local s = game.create_surface("forge-quality-test", {width=160, height=160, autoplace_settings={
    entity={treat_missing_as_default=false}, decorative={treat_missing_as_default=false}}})
  s.request_to_generate_chunks({0,0}, 2)
  s.force_generate_chunk_requests()
  local tiles = {}
  for x=-44,44 do for y=-44,44 do tiles[#tiles+1] = {name="lab-dark-1", position={x,y}} end end
  s.set_tiles(tiles, true)
  local function put(name,x,y,quality)
    local entity = assert(s.create_entity{name=name, position={x,y}, direction=defines.direction.north,
      quality=quality or "normal", force=f}, name)
    assert(entity.position.x==x and entity.position.y==y, "misaligned " .. name)
    return entity
  end
  -- Read the installed engine's capacity, never count these measurement devices as production.
  for i,tier in ipairs(tiers) do
    local meter = put("accumulator", 3*i, -40, tier)
    storage.joules[tier] = assert(meter.electric_buffer_size)
  end
  assert(storage.joules.normal > 0 and storage.joules.uncommon > storage.joules.normal)
  for i,arm in ipairs(arms) do for trial=1,4 do
    local x,y = (i-2)*18-9, (trial-2)*18-9
    local plant = put("electromagnetic-plant",x,y)
    plant.set_recipe("accumulator")
    assert(plant.get_recipe().name == "accumulator")
    if arm ~= "empty" then assert(plant.get_module_inventory().insert{name=arm,count=5} == 5) end
    put("substation",x+4,y)
    put("electric-energy-interface",x+6,y)
    -- Separate supplies for exactly 264 crafts per plant. The built-in 50% productivity yields 396 items.
    local battery
    for k,item in ipairs{{"iron-plate",528},{"battery",storage.period > 0 and 5 or 1320}} do
      local a = x+k-1.5
      local c = put("steel-chest",a,y-3.5)
      if item[1] == "battery" then battery = c end
      assert(c.insert{name=item[1],count=item[2]} == item[2])
      put("fast-inserter",a,y-2.5)
    end
    local bins = {}
    for k,tier in ipairs(tiers) do
      local a = x+k-2.5
      local out = put("fast-inserter",a,y+2.5)
      out.use_filters = true
      out.set_filter(1,{name="accumulator",quality=tier,comparator="="})
      bins[tier] = put("steel-chest",a,y+3.5).get_inventory(defines.inventory.chest)
    end
    storage.lines[#storage.lines+1] = {arm=arm,trial=trial,bins=bins,battery=battery}
  end end
  log_row{event="setup",joules=storage.joules, lines=#storage.lines, crafts=264, battery_period=storage.period}
end

script.on_event(defines.events.on_tick, function()
  if not storage.start then start(); return end
  local t = game.tick-storage.start
  if t%30 ~= 0 then return end
  local done = 0
  for _,line in ipairs(storage.lines) do
    if not line.finished then
      -- Meter only the battery supply. The first set was in the chest at tick zero.
      if storage.period > 0 and t % storage.period == 0 and t < 264*storage.period then
        assert(line.battery.insert{name="battery",count=5} == 5)
      end
      local counts, total, joules = {},0,0
      for tier,bin in pairs(line.bins) do
        local q = bin.get_item_count{name="accumulator", quality=tier}
        assert(q == bin.get_item_count(), "mixed qualities in " .. tier .. " bin")
        counts[tier], total, joules = q,total+q,joules+q*storage.joules[tier]
      end
      -- The standard red-belt colony arrives with 110 normal units toward a 396-unit target.
      if not line.bank and joules >= 286*storage.joules.normal then
        line.bank = t
        log_row{event="bank",arm=line.arm,trial=line.trial,counts=counts,items=total,joules=joules}
      end
      if total == 396 then
        assert(line.bank)
        if line.arm=="empty" or line.arm=="speed-module" then assert(counts.normal==total) end
        log_row{event="batch",arm=line.arm,trial=line.trial,counts=counts,items=total,joules=joules}
        line.finished = true
      end
      line.total = total
    end
    if line.finished then done=done+1 end
  end
  if done==#storage.lines then
    log_row{event="end",finished=done}
    script.finish_test(true)
  elseif t+30 >= storage.limit then
    error("incomplete quality batch")
  elseif t%6000==0 then
    local totals = {}
    for i,line in ipairs(storage.lines) do totals[i]=line.total end
    log_row{event="report",totals=totals,finished=done}
  end
end)
