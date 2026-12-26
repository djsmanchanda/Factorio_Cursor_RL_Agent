<!-- Path: forge/belt/EDGE.md | Purpose: The chain from the last state that works to the solar system edge, what Forge can do of it, and the ship that flies there. -->

# The solar system edge

The game is won when a platform comes to a halt at `solar-system-edge` (`core/lualib/space-finish-script.lua`: `on_space_platform_changed_state` with that place as the last one visited). A
way back is not needed, nor is promethium. Technologies, recipes and asteroids below are from the data of 2.1.28.

`edge = true` with `"aquilo"` in `planets` adds the last technology to the goals once the first planet is reached. The default is unchanged.

## Research

Each row holds what comes on top of the rows before it. Lab seconds are for one lab without bonus.

| Up to | Technologies | Red, green, blue | Purple | Yellow | Military | White | Metallurgic | Agricultural | Electromagnetic | Cryogenic | Lab seconds |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Vulcanus and Gleba | 35 | 6,775 / 6,640 / 5,150 | | | | 2,500 | | | | | 306,575 |
| Fulgora | 3 | 1,270 / 1,270 / 1,000 | | | | 1,000 | | | | | 68,100 |
| What Aquilo builds on, and nuclear power | 39 | 6,160 / 6,095 / 5,100 | 2,000 | 2,000 | 1,320 | 4,000 | 500 | 3,500 | | | 269,600 |
| `planet-discovery-aquilo` | 5 | 3,000 each | 3,000 | 3,000 | | 3,000 | 3,000 | 3,000 | 3,000 | | 180,000 |
| Cryogenic science | 3 | earned on Aquilo | | | | | | | | | |
| `quantum-processor` | 1 | 500 each | 500 | 500 | | 500 | 500 | 500 | 500 | 500 | 30,000 |
| `railgun` | 1 | 2,000 each | | 2,000 | 2,000 | 2,000 | 2,000 | 2,000 | 2,000 | 2,000 | 120,000 |
| `fusion-reactor` | 1 | 2,000 each | 2,000 | 2,000 | | 2,000 | 2,000 | 2,000 | 2,000 | 2,000 | 120,000 |
| `stellar-discovery-solar-system-edge` | 1 | 1,000 each | 1,000 | 1,000 | | 1,000 | 1,000 | 1,000 | 1,000 | 1,000 | 60,000 |

The four planets have to send 9,000 metallurgic, 12,000 agricultural, 8,500 electromagnetic and 5,500 cryogenic packs. **At the rates measured so far** the cryogenic ones take 3.3 million ticks (six
a minute) and the agricultural ones 2.1 to 3.6 million (0.2 to 0.35 a second), if the colony makes them all that time. The packs set the pace, not the labs: 330,000 lab seconds after Aquilo are 400,000 ticks for
twenty labs at speed 2.5.

## Things to make

Fusion is only a technology on the way: the ship flies on the uranium it already uses. What it needs beyond the ship that went to Aquilo is four railguns and shells.

| Item | Made of | Where | For four railguns |
|---|---|---|---|
| Quantum processor | tungsten carbide, processing unit, superconductor, carbon fiber, 2 lithium plates, 10 cold fluoroketone (5 come back hot) | electromagnetic plant; pressure up to 600: Aquilo or a platform | 400, or 267 crafts with its 50% bonus: 67 minutes for one plant |
| Railgun | 100 quantum processors, 30 tungsten plates, 50 superconductors, 20 carbon fiber, 100 cold fluoroketone | cryogenic plant, anywhere; Aquilo has the coolant | 4 |
| Shell | 5 steel, 10 copper cable, 2 explosives | any assembler, 25 seconds | see "The ship" |

So Aquilo has to be sent 267 tungsten carbide and 120 tungsten plates (Vulcanus), 467 superconductors (Fulgora), 347 carbon fiber (Gleba) and 267 processing units, some five rockets. It makes 534 lithium plates
and 3,070 cold fluoroketone itself.

**Where on Aquilo:** the works have a free field of 11 by 6 tiles right of the cooler, between the line of hot coolant (y = 8 in the frame of `cell`) and the cold one (y = 15). An electromagnetic plant turned south there has its
outlet towards the hot line and an inlet beside the cold one. The plant that makes science takes cold coolant already and can make the four railguns when the processors are there. Not drawn yet.

A finished shell weighs 200 kg, five to a rocket. A rocket for the launcher weighs 40 kg.

## Steps

| # | Step | State | Check |
|---|---|---|---|
| 1 | Packs of all four planets in the labs at home | Metallurgic on all maps, agricultural on one. Electromagnetic and cryogenic: code, only tested one planet at a time | events `milestone` with the name of the pack |
| 2 | The labs go on to the last technology | done, `config.lua` | `tests/forge_edge_goals.lua` |
| 3 | Enough packs: about one a second of each | **missing** | packs a minute in the reports of the colonies |
| 4 | Aquilo makes quantum processors and railguns | **missing** | fixture game on Aquilo: 4 railguns in orbit |
| 5 | A ship that survives the way | **not on its own stores**: arrives with stores topped up, runs out of magazines at about 91% without | `tests/forge_edge.lua`, flight test (expected to fail) |
| 6 | Its journey: parts and refit at home, stores, railguns over Aquilo, flight | works in the fixture game, as far as the ship lasts | `tests/forge_edge_journey.lua`, flight test |
| 7 | Shells and rockets made on board | works in the fixture game (one shell in about 2,000 ticks a machine); nothing at home makes the explosives for them yet | stores aboard before it leaves |

## The ship

The Aquilo ship is refitted over Nauvis: four railguns, six cargo bays, a second ammunition machine and six more accumulators instead of the ore line and three guns. All flights are fixture games with
`tests/forge_edge_control.lua`: finished ammunition put aboard, parts delivered 3,000 ticks after an order, `physical-projectile-damage-7`, `weapon-shooting-speed-6`, `stronger-explosives-5`.

| Flight, 2026-12-26 | Result |
|---|---|
| `j1`: `weapon-shooting-speed-3`, no `stronger-explosives` | lost before Aquilo, on the second leg: the rocket turrets are too slow for big asteroids |
| `j4`: earlier hull with the ore line, stores topped up on the way | **arrived** 98,340 ticks after Aquilo, no hit, 232 of 232 parts, about 61 km/s. Used 720 to 735 shells, 634 rockets, 3,830 magazines beside about 980 from ore |
| `k1`: new hull, 700 rockets, 4,900 magazines | reached Aquilo unhurt, then waited for rockets it cannot get there |
| `k2`: new hull, 1,300 rockets, 5,600 magazines, no topping up | left Aquilo with 785 shells, 905 rockets, 4,591 magazines; at 91% 130, 207 and 17 were left; **lost** 3,985 ticks later. 13 hits, one railgun lost near 30% |
| `k3`: a seventh bay at (14, 16), 7,000 magazines | never left home: the bay has no free place there |

The last leg takes about 5,100 magazines and the way to Aquilo about 1,000. The hold was full with 5,200 aboard at the start. `M.need` therefore asks for 5,200 at Aquilo, and until there is more room or less use
**the ship waits at Aquilo**. Ways out, none tried: bays at free places the planner finds itself; the ore line back beside the bays; fewer slots for leftovers of the old hull (ore, carbon, furnaces, belts).

## What would stop a game from tick 0

Largest first, beside the ship's hold (above).

1. **No game has reached Fulgora.** Two games stood still at its freight: the standing order of the liner kept back the iron the load needed (`CURRENT_STATUS.md`, 2026-12-26 04:34).
2. **Nothing flies from one colony to another.** What a colony lacks is ordered at home. Aquilo takes superconductors and holmium plates from Fulgora all the time, and its rocket turrets carbon fiber from Gleba,
   which home cannot make. Quantum processors add tungsten and more carbon fiber. The colonies have to export goods beside their packs, and one ship has to collect them on its way.
3. **Too few packs** (see "Research"): cryogenic ones would take 3.3 million ticks. Aquilo needs several science plants, Fulgora and Gleba several times what they make, and the ships room for them.
4. **Uranium.** One of five reference maps has none in either search window, and without cells there is neither the ship nor heat on Aquilo.
5. **Electromagnetic and cryogenic packs in the labs** ride through one requester chest a row and from lab to lab. Drawn, but no game has shown that this carries a pack a second.
6. **Ammunition from home.** The flight to Aquilo loads 900 finished rockets and 3,200 magazines, 68 launches. Made on board from their materials that is about 17 (`M.brew` in [edge.lua](edge.lua) does it for the edge).
7. **Weapon technologies.** The goals ask for none of the levels the flights had. The smallest set that brings the ship to Aquilo is not known: `j1` was too little, the set above is enough.
8. **One ship for two jobs.** The edge takes the ship that supplies Aquilo, one way. It should be a second one.
