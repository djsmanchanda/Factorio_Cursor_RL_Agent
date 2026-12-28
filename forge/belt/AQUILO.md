<!-- Path: forge/belt/AQUILO.md | Purpose: Commission the outer freighter, supply nuclear power and reach cryogenic science. -->

# Aquilo

Append `"aquilo"` to an itinerary that already grows the freighter. The default itinerary is unchanged. With an explicit research order, include uranium mining, nuclear power and Aquilo discovery. Otherwise a scratch campaign adds these goals after the first inner-planet landing so the first flight keeps its research priorities. An Aquilo-first itinerary adds them immediately. Discovery requires rocket turrets, advanced asteroid processing, heating towers, asteroid reprocessing and electromagnetic science.

The isolated checks in [test_forge_aquilo.py](../../tests/test_forge_aquilo.py) cover three stages. The Nauvis test begins with a working starter grid, supplied construction parts, sulfur, metals, circuits, concrete and rocket ingredients. It must mine the ore, process both isotopes, make the kit and launch it. The colony test supplies its initial pad and inbound orders, including interplanetary intermediates. A separately supplied platform starts at Nauvis, refits, flies out, receives an actual silo launch and brings packs to the Nauvis pad. The restart test interrupts orbital supplies. None of these tests supplies heat, electricity or fluids to the reactors or the Aquilo grid.

## From ore to orbit

[Nuclear](nuclear.lua) samples four orientations of a uranium drill strip, scores adjoining drills against distance and requires room for the processing block off ore. The second bus retains its sulfuric acid pipe locations after it issues the construction order. A tap on that network fills acid barrels once uranium mining and logistic systems are available. A local unbarreller returns barrels to the network and feeds acid through the side ports of consecutive drills. Ore goes by belt to centrifuges. Separate arms extract each isotope. A centrifuge consumes ten ore every twelve seconds before speed bonuses. The shared roll gives U-235 with probability 0.007. Budget roughly 1,429 ore per ten cells on average. Each batch takes one U-235, 19 U-238 and ten iron plates.

The normal mall supplies construction orders and the expedition loads them. The isolated kit test uses the same recipe-driven requester logic for reactors, exchangers and turbines. There is a finite buffer for surplus U-238. Sustained operation beyond the first missions needs a consumer or enrichment.

## Commission at Nauvis

[Polar](polar.lua) takes the grown freighter plan as input. Call `refit(ship, nuclear)` only in home orbit. It retains matching parts and orders ordinary platform deconstruction for displaced ones. Lay the changed deck until the ghosts can be built, run `tend` to set targets and water controls, then require `ready` before departure. The fission arrangement uses the current hull's port-side ice machine and hub arm positions. A different base hull needs a compatible opening and a repeat of the deck and flight tests.

* Both Aquilo connections are 30,000 km, via Gleba or Fulgora. Orbit has 60% solar output. A large asteroid has 2,000 HP and a flat 2,000 physical resistance. Four rocket turrets have an independent belt and fire only at big asteroids. Guns take medium and small fragments. Spending bullets on big targets exhausted the first test ship.
* The default refit uses a reactor, a 10 MW exchanger, two 5.82 MW turbines and an ice melter with a water tank. Long arms load cells from the hub and return spent cells. Retained panels start the arms and ice plant. Both propellant feeds yield below 100 water. The speed limiter still applies. The solar comparison uses `polar_solar = true` and expands the rear panel area.
* The fission hull keeps two cargo bays, on the starboard side where the freighter made magazines from ore. Bays keep to even tiles. Without them the hub has 59 slots, and rockets, magazines and the 16 stacks of the landing kit do not fit together.
* While Polar is away, idle mall machines can replace magazines spent on the voyage. The forecast asks for the difference between the magazine target and what remains aboard. At Nauvis the ordinary loading order takes over. Edge owns its own supply plan.
* Load 1,600 rockets, 2,500 magazines and 20 cells: `Polar.stores`, `Polar.least` for departure. On rich-4 with explosives three the way out took 600 rockets and 1,000 magazines, the wait over Aquilo a hundred rockets, the way back 600 to more than a thousand. Aquilo has neither. Ships that left with 780 and 1,300 landed the engineer and were lost on their way home; one with 500 added over Aquilo came home with 54. The cells come last, as the reactor burns one every 12,000 ticks from the first on.
* Most rockets are made on board (`brew` in [expedition.lua](expedition.lua), `polar_brew=false` switches it off): one launch lifts 25 rockets, or explosives for five hundred. The machine beside the hub works on them in batches of 350, as an assembling machine 3 with four speed modules once that is known, and goes back to magazines afterwards.
* The refit first sends down whatever this ship has no use for, and nothing is ordered beyond the free slots. What rises into a full hold is lost.
* Water in the tank counts as propellant for `ready`. The tank takes about 1,250 pieces of ice before one stays in the hub.
* `weapon-shooting-speed-5` and `stronger-explosives-4` are studied right after Aquilo is found, and the engineer does not board without them (`Config.POLAR_STUDY`, 1,600 units, 400 of them with utility packs). With speed 3 and explosives 2 a big asteroid went through all four launchers and the hub. Goals given by hand are left alone. Flying at half the speed took more rockets, not fewer.
* The three arms that feed ice, carbon and ore take nothing else. One of them had picked a cargo bay out of the hub during a refit; the ship ran out of water and drifted home. An arm that holds what its machine cannot use puts it back.
* The fission check also requires an actively burning cell, at least twelve more cells, over 150 water, a hot exchanger and steam. Recheck after delays.
* The ship observed in [Nefrums's run](https://youtu.be/yU7WrBmoacs?t=23420) had a hot exchanger and steam despite a fuel warning. [AntiElitz's non-default run](https://youtu.be/SEREHL9qDKk?t=9990) showed a lit reactor before its first trip. Neither view established how the first cell got there. Solar startup, the long arms, reserve thresholds and interruption test are Forge's design. An edge flight also needs defenses against huge asteroids.

## Thaw the colony

[Aquilo](aquilo.lua) ranks rotating blocks against the surveyed coast. The pad must fit on solid ground. Find actual brine and fluorine deposits, turn the pumpjacks towards the works and keep the offshore pump's intake open. Grow a connected heat network from the reactor outlets to each freezable footprint, charging more for ocean tiles. Connect relay ports first. Separate construction batches by reach so a distant well cannot hold up the port that builds it.

1. The engineer mines lithium icebergs for research, ice and initial platforms. Order startup equipment first to leave room in the pad. On the surface solar output is 1% and robots consume five times normal energy. Twenty panels offer 12 kW at noon. Prime the melter and both reactors by hand. Wait for steam before admitting the roboports and factory load. Fuel requesters then maintain the cores. At full duty two reactors burn a pair of cells every 12,000 ticks. Ten reserve cells alone buy 60,000 ticks, so replenish before an extended delay.
2. Pay for a locally made ice platform over ocean and a separate concrete layer wherever a footprint cannot stand on meltable terrain. Separate 50 ammoniacal solution into five ice and 50 ammonia. Another platform takes 50 ice and 400 ammonia. A tank buffers the surplus. The tank and the platform store are finite. Plan for more ammonia consumption before long unattended campaigns.
3. Combine 50 brine, 50 ammonia and a Fulgoran holmium plate for five lithium. Smelt plates. Each of the three cryogenic plants needs 20 plates, 20 superconductors, 20 processing units and 40 refined concrete. The first plant unlocks science.
4. Fluoroketone uses 50 fluorine, 50 ammonia, one solid fuel and one lithium for 50 hot fluid. In 2.1.28 the first fluid uses two adjacent ports and ammonia uses the third. Cool ten at a time. Each pack uses six cold fluid, three ice and one lithium plate and returns three hot fluid. A tank circuit stops new lithium entering coolant production above 250 hot fluid so the science machine always has room to return its coolant.
5. Assemble the silo locally from imported components. Supply processing units, low density structures and rocket fuel through its requester. The silo builds its rocket parts and handles the platform order automatically.

## Integration boundary

The isolated games end at delivery to the Nauvis pad. A full campaign still needs the other planets' exports, including holmium plates and superconductors from Fulgora and carbon fiber for rocket turrets, and verification of late science delivery to Nauvis labs. The tests do not establish a tick-zero campaign, a fleet schedule, or an edge-capable ship.

## Isolated evidence, 25 December 2026

All times below are game ticks from landing. The freighter begins its refit when 200 packs and a return rocket are ready. A single solar comparison on the playground map came home 5,700 ticks sooner. These runs measure the complete refit and journey, with different hulls and asteroid encounters. They do not isolate the effect of the power source.

| Map and ship | Surface steam | First pack | Ready at Nauvis | Rocket cargo in orbit | 200 at home | Spent cells aboard |
|---|---:|---:|---:|---:|---:|---:|
| Playground, fission, reloaded | 11,700 | 116,940 | 267,840 | 307,380 | 342,540 | 8 |
| Playground, solar | 11,700 | 116,940 | 258,120 | 299,520 | 336,840 | 0 |
| Rich-1, fission | 13,200 | 169,740 | 320,220 | 359,040 | 394,260 | 8 |

Each produced 180 more packs over its last 108,000 ticks. Peak sampled turbine generation in flight was 1.48 MW and 1.75 MW on the two fission ships. Neither lost a part. In the interruption test the core began at 15 °C with no fuel, water or steam. Reclaiming all but two panels and closing the ice arm left an empty core, an empty steam circuit and a 720 °C exchanger. After resupply the ship had power, 114 water and two more loaded cells 660 ticks later. Stored heat helped the restart. The separate initial startup took 8,100 ticks after the empty hull was built.

The Nauvis supply run processed ore mined with 424 filled barrels of acid. At tick 389,520 the platform held 140 cells, three reactors, three exchangers and six turbines. In the separate Aquilo tests the two surface cores requested 96 and 104 cells including stock, and the ship provisioned 20. These amounts leave a margin for that first delivery. Longer delays need replenishment.
