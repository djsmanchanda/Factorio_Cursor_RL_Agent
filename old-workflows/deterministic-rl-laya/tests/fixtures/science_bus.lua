-- Path: tests/fixtures/science_bus.lua | Purpose: Native readbacks from a blank test surface after initial construction funding.
script.on_init(function()
  local f=game.create_force('test')
  local s=game.create_surface('test',{width=256,height=768})
  s.request_to_generate_chunks({0,90},8)
  s.force_generate_chunk_requests()
  game.speed=6
  for _,e in pairs(s.find_entities_filtered{area={{-90,-91},{90,293}}}) do e.destroy() end
  local tiles={}
  for x=-90,90 do for y=-90,292 do
    local water=x>=-11 and x<=-5 and y>=-66 and y<=-63
    tiles[#tiles+1]={name=water and 'water' or 'landfill',position={x,y}}
  end end
  s.set_tiles(tiles)
  f.research_all_technologies()
  local tech=f.technologies['mining-productivity-3']
  tech.researched=false
  tech.level=4
  f.research_queue={}
  assert(f.add_research(tech))
  for _,r in ipairs(design.resources) do assert(s.create_entity{name=r[1],position=r[2],amount=1000000}) end
  local chests={}
  for _,a in ipairs(design.stations) do
    local e=assert(s.create_entity{name=a.entity,position=a.position,force=f},a.entity)
    if a.entity=='roboport' then
      e.energy=100000000
      assert(e.insert{name='construction-robot',count=100}==100)
    elseif a.entity=='passive-provider-chest' then
      chests[#chests+1]=e
    elseif a.entity=='electric-energy-interface' then
      e.power_production=10000000
      e.electric_buffer_size=10000000
    end
  end
  for item,n in pairs(design.bill) do
    for i,chest in ipairs(chests) do
      local count=math.ceil(n/(#chests-i+1))
      if count>0 then assert(chest.insert{name=item,count=count}==count) n=n-count end
    end
    assert(n==0)
  end

  local inv=game.create_inventory(1)
  local stack=inv[1]
  assert(stack.import_stack(design.blueprint)==0)
  assert(stack.get_blueprint_entity_count()==design.stamp_count)
  -- The stamp is centered on the default four-pack layout. Align its five inlets with the patch.
  local ghosts=stack.build_blueprint{surface=s,force=f,position={x=-7,y=121}}
  assert(#ghosts==design.stamp_count)
  inv.destroy()
  for _,a in ipairs(design.parts) do
    local g=assert(s.create_entity{name='entity-ghost',inner_name=a.entity,position=a.position,
          direction=defines.direction[a.direction or 'north'],type=a.underground_type,
          force=f,expires=false,mirroring=a.mirroring},helpers.table_to_json(a))
    if a.mirroring~=nil then g.mirroring=a.mirroring end
    if a.recipe then g.set_recipe(a.recipe) end
  end
  assert(s.count_entities_filtered{type='entity-ghost'}==design.stamp_count+#design.parts)
  assert(f.research_progress==0 and tech.level==4)
end)

-- After setup the only interaction with the world is readback.
script.on_event(defines.events.on_research_finished,function(event)
  if game.tick>0 and event.research.force.name=='test' then
    log('EARNED '..game.tick..' '..event.research.name..' '..event.research.level..' '..tostring(event.by_script))
  end
end)

script.on_nth_tick(18000,function(ev)
  local s=game.surfaces.test
  local f=game.forces.test
  local stats=f.get_item_production_statistics(s)
  local made,used={},{}
  for _,item in ipairs(design.packs) do
    made[item]=stats.get_input_count(item)
    used[item]=stats.get_output_count(item)
  end
  local sample={ghosts=s.count_entities_filtered{type='entity-ghost'},made=made,used=used,progress=f.research_progress}
  log('SCIENCE '..ev.tick..' '..helpers.table_to_json(sample))
end)
