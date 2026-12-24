<!-- Path: forge/belt/OIL_DISTRICT.md | Purpose: Connect the workshop today and specify the staged layout for a shared oil district. -->

# One oil district

## Implemented bridge

`Workshop.open` first secures water and crude. `Workshop.export_gas` then tries the first bus's sulfur block.
A northbound pump at workshop (6,7..8) feeds an underground pair (6,6) to (6,1).
The first bus accepts gas through `B.gas_inlet` inside the strip already reserved by `place_oil`.
With f = 4 + 5 nr, its four pipes are (f,5) and (f..f+2,4). The routed endpoints are (6,0) and (f+3,4).
If obstructed, turn at (6,3) instead or move the receiver up to q=3 or q=2, extending its vertical pipe.
Total cost is seven to nine pieces plus the length returned by `R.pipe`. The workshop pole at (5,8) powers the pump.

The pump exports above 3,000 gas, about 100 batteries' worth. It prevents basic refining from filling the workshop tank and blocking lubricant at startup.
A blocked or overlong route rolls back. The workshop can run alone. The shop event's gas count includes the pump.
Existing saves with a planned workshop keep their layout. The rest of this document is a proposed replacement for separate siting.

## Where to put it

In `design.lua`, have `attempt` reserve bays as it picks the first bus, before strip and long belt routing.
Keep `place_oil`'s three bus connections and score candidate placements by the sum of routed pieces for water,
crude, coal and both product belts, then by mall walking distance and stable site order.
Shortlist with `find_wells`, `shore`, `clusters` and straight-line distances before trying routes.
Use `E.buildable` and `E.rect_free` on individual bays with a one-tile border. Leave ore untouched.
Keep unbuilt bays in `st.D.district` across `D.campus` and save/load. Try rotations as a unit.
If a bay cannot fit, keep its fluid junctions and search for that bay only, using `find_block`.
Never make blue science wait for space infrastructure.

The following is a worked site for two plastic plants per bus. Coordinates are district tiles, with y increasing south.
Local (p,q) in a vertically flipped bay at (x,y) maps to (x+p,y-1-q). Flip only the existing bus blocks that expect it.
Piece counts exclude inter-bay runs, power links, wells, shore pumps, robot coverage and bus connectors.

| Phase | Bay and dimensions | Fixed pieces |
|---|---|---|
| Blue | `B.oil(F,7,2)` at (0,14), vertically flipped, 45×14. Plastic, coal and sulfur at west edge y=2,1,0 respectively. Crude (40,13), water (41,7), gas (42,9). | 160 plus four gas inlet pipes |
| Robots | `Workshop.plan` at (56,0), x=48..71, y=1..19. Keep all three input chests and the two outputs by the mall. | 93 plus the outlet pump and pair |
| Second bus | Another `B.oil` at (0,86), flipped. Share crude, water and gas. Open extra basic refineries only if advanced gas falls short. | 160 plus four inlet pipes at full size |
| Fuel | `B.fuel` at (0,63), flipped. Extend gas along q=10, p=13..29, and heavy along q=14, p=26..29. | 177 plus 21 pipes |
| Acid | `B.acid` at (50,42), 6×9, water (55,44), acid (55,48). Keep sulfur and iron belts. | 12 |
| Consumers | `B.fluid_belts` and `B.fluid_cells` at (76,0), (76,12), (76,24), (76,36) for battery, electric engine, rocket fuel, processing unit. Width 4n+2, height 9. Feed fluid at (4n+2,1) locally. | With separate lanes, 3(4n+1)+4n belts/pipes and 7n cell pieces for batteries, 6n for engines and processors. Rocket fuel uses 2(4n+1)+4n and 5n. |

Use `demand` to resize bays and shift the following origins before committing. Seven basic refineries give 63 gas/s,
enough for four plastic and 1.5 sulfur per second. A second bus can reuse the existing gas supply even while its own wells wait.
Keep the first basic machines. Turn off basic refining first when the gas tank is high so advanced oil retains an outlet.

## Joining and expanding

Reserve y=22,24,26,28,30,32,34 between the first and fuel bays for crude, water, gas, heavy, light, lubricant and acid respectively.
Use paired undergrounds for crossings. Lay only the portions required by each phase.
The fuel outlets in district tiles are crude (29,60), water (29,62), gas (30,52), heavy (30,48), light (29,50), lubricant (25,42).
The workshop already exposes crude and water. Branch heavy west at local (-9,12), lubricant west at (-7,2),
light south at (5,18) and acid east at (14,4), moving the pole there to (14,3) in the district drawing.
Retain the gas pump as a one-way connection to the common header. Each fluid has one connected supply network, with pumps separating flow segments.

For additional capacity in `blocks.lua`, use these unmirrored rows south of the consumer bays.

* Advanced strip at (76,50), 6n×15. For c=2+6i place a north-facing refinery at (c-2,6), pole at (c+3,8).
  Full-width pipes on y=0,2,4,12,14 carry gas, light, heavy, water, crude.
  Plain stubs (c-2,5) and (c-1,11). Underground pairs at x=c+2 from y=1 to 5, x=c from 3 to 5, x=c+1 from 11 to 13.
  Upper ends open north. Each cell costs 32 pipes, six underground ends, one pole and one refinery.
* Cracking strips at (76,70) and (76,82), 4n×9. For p=4i put the north-facing plant at (p,4), pole at (p+3,5).
  Full-width pipes y=0,2,8 carry oil input, water and output. Plain stubs (p,3),(p,7). Pair (p+2,1) N to (p+2,3) S.
  Each cell costs 14 pipes, two underground ends, one pole and one plant.
  N advanced refineries produce 5N heavy and 9N light/s. Count the workshop's crackers first.
  At zero competing demand allow ceil(5N/20) heavy and ceil(12.75N/15) light crackers.
* Add a 3×3 tank by each new oil header. Wire heavy cracking to the lubricant reserve and light cracking to a light reserve
  of 110 times the next rocket-fuel batch in items, allowing ten solid fuel and ten light per item.
  Run gas-to-solid only above a gas reserve. Give rocket fuel first pick of solids, then steam. Keep the light-to-solid plants.
  Use `stocked` within nine tiles or chain same-color connectors on poles. Keep different controls on separate wires.

In `design.lua` extend `net` to accept named ports and route in stable order with `D.alone` at joins.
Track each connected segment including every earlier branch and both endpoint headers.
Check `D.span` against `D.PIPE_SPAN` (300, with 20 tiles of game margin).
Keep the common headers pump-free. For a remote one-way branch use `D.relay` with the receiving header as goal,
then recheck each segment split at pumps. Reject a failed or reversed route and restore occupancy, undergrounds, wells and pumps.
In `control.lua`, let `oil_base`, `oil_gas`, `open_fluid` and `more_oil` use one district owner and one emitted flag per run.
Charge wells once against combined crude demand. Open the next section only when its first consumer opens.

Before adoption, dump both buses in every rotation, verify port connectivity, span and power, then replay through
robots, silo and first launch with each output alternately backed up. Compare delivered products, crude, walks and milestone ticks.
