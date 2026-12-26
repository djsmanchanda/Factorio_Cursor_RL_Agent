-- Path: tests/fixtures/science_supply.lua | Purpose: Exercise bot-built rows using supplied feedstocks and counted belt transfers.
script.on_init(function()
  local f=game.create_force('test')
  local s=game.create_surface('test',{width=128,height=128})
  s.request_to_generate_chunks({0,0},2)
  s.force_generate_chunk_requests()
  game.speed=6
  for _,e in pairs(s.find_entities_filtered{area={{-40,-40},{40,40}}}) do e.destroy() end
  local tiles={}
  for x=-40,40 do for y=-40,40 do tiles[#tiles+1]={name='landfill',position={x,y}} end end
  s.set_tiles(tiles)
  local function create(name,x,y,d)
      return assert(s.create_entity{name=name,force=f,position={x,y},direction=defines.direction[d or 'north']},name)
  end
  -- Isolate the MP4 bill. The fixture supplies earlier unlocks, power, a lab and construction parts.
  f.research_all_technologies()
  local tech=f.technologies['mining-productivity-3']
  tech.researched=false
  tech.level=4
  f.research_queue={}
  assert(f.add_research(tech))
  local source=create('electric-energy-interface',3,0)
  source.power_production=100000000
  source.electric_buffer_size=100000000
  create('substation',-3,0)
  local port=create('roboport',0,0)
  port.energy=100000000
  assert(port.insert{name='construction-robot',count=100}==100)
  local provider=create('passive-provider-chest',.5,2.5)
  storage.lab=create('lab',-4.5,-3.5)
  storage.inputs={}
  storage.next_input={}
  storage.stock={}
  storage.rows={}
  local total=0
  for _,row in ipairs(design.rows) do
      local x,y=row.origin[1],row.origin[2]
      create('substation',x+5,y+3)
      storage.rows[row.item]=row.output
      storage.stock[row.item]=0
      for item,ing in pairs(row.feeds) do
          local belt=create('transport-belt',ing[1][1],ing[1][2],ing[2])
          storage.inputs[item]=storage.inputs[item] or {}
          table.insert(storage.inputs[item],belt)
          storage.next_input[item]=1
      end
      for _,a in ipairs(row.actions) do
          assert(a.action_type=='place_ghost')
          assert(provider.insert{name=a.entity,count=1}==1)
          local g=assert(s.create_entity{name='entity-ghost',inner_name=a.entity,position=a.position,
                        direction=defines.direction[a.direction or 'north'],force=f,expires=false})
          if a.recipe then g.set_recipe(a.recipe) end
          total=total+1
      end
  end
  log('SCIENCE init '..total..' '..f.current_research.name..' '..tech.level..' '..f.research_progress)
end)
-- The fixture replaces inter-row routes. Remove each crafted item before crediting it
-- once to another belt or the lab. Rotate the first consumer of each shared ingredient.
script.on_nth_tick(10,function(ev)
  local s=game.surfaces.test
  local f=game.forces.test
  for item,pos in pairs(storage.rows) do
      local belt=s.find_entity('transport-belt',pos)
      if belt then
          for i=1,2 do
              local line=belt.get_transport_line(i)
              storage.stock[item]=storage.stock[item]+line.remove_item{name=item,count=4}
          end
          if design.packs[item] and storage.stock[item]>0 then
              storage.stock[item]=storage.stock[item]-storage.lab.insert{name=item,count=storage.stock[item]}
          end
      end
  end
  for item,belts in pairs(storage.inputs) do
      local start=storage.next_input[item]
      for i=1,#belts do
          if not design.raw[item] and storage.stock[item]==0 then break end
          local index=1+((start+i-2)%#belts)
          local lane=belts[index].get_transport_line(1)
          if lane.can_insert_at_back() and lane.insert_at_back({name=item,count=1}) then
              if not design.raw[item] then storage.stock[item]=storage.stock[item]-1 end
              storage.next_input[item]=1+(index%#belts)
          end
      end
  end
  if ev.tick%18000==0 then
    local stats=f.get_item_production_statistics(s)
    local made,used={},{}
    for item in pairs(storage.rows) do
        made[item]=stats.get_input_count(item)
        if design.packs[item] then used[item]=stats.get_output_count(item) end
    end
    log('SCIENCE '..ev.tick..' '..helpers.table_to_json{ghosts=s.count_entities_filtered{type='entity-ghost'},produced=made,consumed=used,progress=f.research_progress})
  end
end)
