<!-- Path: forge/belt/FULGORA.md | Purpose: How to choose, protect and supply a scrap colony and get its science home. -->

# Fulgora

Include `"fulgora"` in `planets` and `"planet-discovery-fulgora"` in `goals`. The shared expedition handles the manifest, engineer and pickup. The existing freighter must already have grown for the weaker sun. The default itinerary remains Vulcanus and Gleba. The isolated test supplies the arriving kit and a return freighter and measures delivery to the Nauvis pad.

## Choose a plateau

In the 2.1.28 playground survey, the largest connected clear plateau held 15,537 tiles and 1,835,443 scrap. A 2,455-tile vault island held 82,314,146 scrap. The oil ocean covers 457,544 of the 589,824 surveyed tiles. Both depths (including the `-2` variants) allow walking, at 80% and 50% speed respectively. Only shallow water takes ordinary elevated rail supports. Cliff edges still require a path around them.

Use the shared water, cliff and ore survey across all eight land tiles (sand, dunes, rock, dust, paving, walls, conduit and machinery). Rank four orientations of the works by nearby scrap and the walk to a vault. Try different approaches to each patch. Keep the pad under an ancient attractor, find the best short drill row by reserves and exit distance, and require an actual belt and a pump route. Route five separate fluids through the remaining gaps. Discard the whole candidate on failure. There is no rail or foundation prerequisite. If no plateau fits, the survey fails explicitly. The engineer walks to a remote vault once to unlock recycling.

## Protect the grid

A day is 10,800 ticks. During storms the nominal rate is one strike per chunk per 600 ticks. Each strike carries 1,000 MJ and does 100 electric damage. Search radius is 10. Rods extend it by 15, collectors by 25. They capture 20% and 40% respectively into 500 and 1,000 MJ buffers with a 2.5 MW drain. Do not count the outer search band as guaranteed protection against a strike aimed at a nearby tile. Keep even the farthest corner of every planned footprint within 15 tiles of a rod. Build the rods before releasing the rest of the queue. Protect the pad with a surviving ruin until the first rod stands.

Budget 8 MW average for 110 seconds without a strike. At 5 MJ and 300 kW each, 176 accumulators store 880 MJ and can discharge at 52.8 MW. Four simultaneously active plants alone draw 8 MW. The bank covers typical duty, with possible slowdown through a long lull. The 20% sun is unnecessary.

### Separate quality experiment

The production line feeds ordinary accumulators to science. Keep it normal. The disposable
`tests/test_forge_quality.py` fixture has its own surface, plants, supplies and power. Each plant
has an independent filtered inserter and chest for each of normal, uncommon and rare. An item
in the wrong bin fails the run. The target is 1,430 MJ, the shortfall after the 110 normal
accumulators in the kit for a 396-unit red-belt bank. The game measured 5, 10 and 15 MJ per tier.

On 28 December 2026, `rec28-quality-r4` and `rec28-quality-meter` measured mean ticks to deliver
that capacity to chests, sampled every 30 ticks. Each arm used four separate electromagnetic
plants, each with five matching modules or none. These are four lines in one game per condition.

| Supply per plant | Empty | Speed 1 | Quality 1 | Quality 2 |
|---|---:|---:|---:|---:|
| All inputs available at start | 57,450 | 28,800 | 72,345 | 70,035 |
| Five batteries every 600 ticks | 114,450 | 114,300 | 107,197.5 | 102,690 |

All 32 plants delivered 396 items each from 264 crafts. With metered batteries, Quality 2
reached the target with 256.25 items on average. Its 11,610-tick gain over Speed 1 excludes
research, module supplies, buildings, discharge limits and competition for science ingredients.
This measures storage delivered in a fixture. A separate layout and a matched full game would
be needed to measure an expedition benefit.

## Keep the scrap moving

Survey both three and seven end sinks. When both layouts fit, choose seven only with at least ten drills, no reduction in the main drill count and no loss of the optional second line. Keep the only viable layout if one survey fails.
When the build queue and active work are empty, the colony checks its scrap drills every 3,600 ticks. It surveys again when the number of drills with scrap left falls to half the original drill count or less. It searches for a replacement strip with a belt entering the side of an existing scrap line. An established colony can use shorter seams. The plan reuses existing lightning coverage and orders extra rods before new work. The scrap_refill event records the drill count and whether the layout passed the protection check. If the search fails while some drills still have scrap, the colony tries again after 36,000 ticks.

Once all drills are exhausted and no new strip is reachable, the hauler accepts the same 200-pack minimum as a first pickup. The usual hub and destination demand checks still apply.


A normal electric drill mines one scrap per second before bonuses. Each of six recyclers does 0.5 / 0.2 = 2.5 rolls/s. The 2.1.28 recipe makes **one shared roll** per scrap.

| Chance | Product |
|---|---|
| 20% | iron gears |
| 7% | solid fuel |
| 6% | concrete |
| 5% | ice |
| 4% each | steel, batteries, stone |
| 3% each | advanced circuits, copper cable |
| 2% | processing units |
| 1% each | low density structures, holmium ore |
| 40% | nothing |

A full filtered tap simply misses the next item. Barred providers reserve silo stock. Recycle gears, red circuits, cable and surplus blue circuits onto the other belt lane for iron, green circuits, plastic and copper. The chemical plants and assemblers take directly from the passing belt. Each overflow arm feeds a private steel chest. A red wire permits new intake only while every item count is below ten. An independent return belt always feeds that chest's recycler, which ejects back into the chest. Even a multi-product breakdown has many spare slots. Recycling base materials returns only 25% in expectation. A slow drain can throttle the mine. No drain depends on a consumer, rocket, robot or free storage elsewhere. The accumulators stand last on the belt, so the drains above them leave iron plates and batteries. Without that, three holmium ore in five were recycled while science waited for accumulators, at 310 to 420 scrap a pack. The recipes need about 110.

## Bootstrap and export

When a landing pad lacks space for outstanding deliveries, its logistics point temporarily moves unrequested stacks to the colony storage chests. Existing partial stacks count toward available space. This starts only once the colony has a storage chest and logistic robots: trashed goods sit in separate slots that the engineer and the stock count do not see.

The engineer mines a vault for recycling, crafts rods and recyclers from the kit, and builds with robots. A first recovered ore unlocks solution. Melt one ice to 20 water. Two ore, one stone and 10 water make 100 solution. A plate costs 20 solution. After 50 plates the workshop can assemble plants, each costing 150 plates, 50 steel, 50 blue circuits and 50 imported refined concrete. Release the plate belt when all four stand. Once the engineer has left and the last plant is complete, the workshop can switch to making lightning rods for new strips. These rods must be made on Fulgora.

* Crack 40 pumped heavy oil with 30 water into 30 light oil. Make electrolyte from one stone, 10 heavy oil and 10 solution for 10 base output. Both inlet pipes wait until the plant has its recipe and orientation. Building them earlier let heavy oil into the solution line on a rotated plan.
* One plate, copper, plastic and five light oil give two superconductors. Two conductors, two plates, four green circuits, a battery and 10 electrolyte give a supercapacitor. The first unlocks science.
* Make accumulators from two iron plates and five batteries. Each science craft takes one accumulator, one capacitor and 25 each of electrolyte and solution. All four electromagnetic steps benefit from speed 2 and 50% innate productivity.
* Craft the silo locally with 1,000 steel, 1,000 concrete, 200 blue circuits, 100 pipes and 200 imported electric engines. Pipes are hand crafts from kit iron. Each of 50 rocket parts takes one blue circuit, one low density structure and one fuel (10 solid fuel plus 10 light oil). The silo has a dedicated requester and automatic platform requests. The kit carries no finished rocket fuel, structures, plants or science.

## Integration points

* The expedition can request additional plants by budgeting another 50 refined concrete each and increasing the workshop target. Five module slots and innate productivity make them candidates for Nauvis circuit rows and accumulators. Replan the 4×4 footprint, ports and 2 MW supply. Recyclers can also be built at home once unlocked.
* Collectors need a rod, eight capacitors, an accumulator and 80 electrolyte. Upgrade only after research and a new coverage calculation. Mech armor grants flight, 50 inventory slots and a 10×12 grid. Budget a power armor MK2, 200 plates, 100 blue circuits and 50 each of conductors and capacitors before changing the engineer's movement model. Tesla turrets compete for 50 conductors, 10 capacitors, 10 blue circuits, a teslagun and 500 electrolyte each.
* The Nauvis planner still needs a dedicated lab feed for electromagnetic packs. Keep it independent of the two existing planet lanes. The expedition can use the first completed silo and the empty build queue for handoff. Speedrun notes put Nefrums's electromagnetic milestone at 6:01:36 and AntiElitz's island-to-departure interval at 6:35. Early departure and the first delivery measure different things.
