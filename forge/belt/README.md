<!-- Path: forge/belt/README.md | Purpose: How the belt factory is drawn, built and enlarged, the rules it follows and how to check a design. -->
# Belt factory

The belt version of Forge. Robots build, and carry items only for the mall. Ore, plates, parts, coal and science travel
by belt. The older robot-fed version stays in [../mod](../mod).

```bash
python3 forge/forge.py demo --mod belt --ticks 600000 --every 20
python3 forge/forge.py draw --mod belt --ticks 60 --cfg '{"dump":true}'             # draw only
python3 forge/check_plan.py data/forge-lab/runs/draw/script-output/plan.json        # follow every belt, pipe and wire
python3 forge/cohort.py NAME ARMS.json --ticks 900000 --host miniship --workers 6   # many worlds on another machine, about 2 GB each
```

To watch it, load `saves/mod_playground.zip` with this mod and type `/forge {"speed": 10}`. For everything up to white science:
`/forge {"speed": 10, "campus": true, "space": true}`.

## Rules

1. **Ore is for mining.** A patch holds drills, their belts and poles. Furnaces, boilers and everything else stand off it.
2. **Belts carry production.** Requester and provider chests exist only in the mall and at the taps that feed it. The one exception is
   the rocket silo: robots load it with building material for the platform, as the game does by itself.
3. **One area feeds at most three others** (`fan`). When more areas need an item, a second producer with its own lane is drawn.
   Consumers branch off below the point where the last producer joins.
4. **Taps are splitters.** One branch ends in a passive chest for the mall, the other runs on. The mall does not count towards
   rule 3. Taps carry construction materials and precursors, never science.
5. **Sized from the target.** `rate` packs of each colour a second fixes every lane, row, furnace column and drill strip.
6. **Full size on paper, partly filled on the ground.** Areas are drawn complete and opened piece by piece. Belts grow with their row.
7. **Robots start it, belts take over.** Two iron clusters, one copper cluster and a steel cell of drill, furnace and chest
   feed the mall until the belt lines run. The clusters stand on ore reserved for later strips, so they are always taken down.
8. **50 + 50 robots.** None are added unless `bots` is set (see below).

## How a design is made

Everything is drawn before the first item is placed, on one occupancy grid ([design.lua](design.lua)):

1. Rates run backwards from the science target to every lane and row.
2. A clear site for the bus is picked near the ore. Rows are placed down both sides. Inputs branch off through splitters and
   cross other lanes underground.
3. Every ore line gets a straight strip of drills with a clear way out of the patch, a furnace column, and a run to its lane.
   Furnace columns grow from the ore end, so each chunk of four works as soon as it stands.
4. Water and crude pipes go in before the long belts. Runs are searched twice: once quickly, then for the fewest bends in the
   corridor that was found. Red underground belts are used where their two extra tiles save a detour.

| File | Holds |
|---|---|
| [blocks.lua](blocks.lua) | shapes: strips, furnace columns, rows, fluid rows, refineries, silo, landing pad |
| [router.lua](router.lua) | belt and pipe runs |
| [engine.lua](engine.lua) | power, robot coverage, paying for each piece, swaps and modules |
| [mrp.lua](mrp.lua) | the mall |
| [control.lua](control.lua) | the director |
| [grow.lua](grow.lua) | upgrades |
| [space.lua](space.lua) | rocket cargo and the platform |
| [fleet.lua](fleet.lua) | more robots, solar farms |
| [tech.lua](tech.lua) | what is known at the start and what to study next |
| [pilot.lua](pilot.lua) | the first, robot-fed labs |

## How it is built

`orders` in [config.lua](config.lua) is the build as data. `full` is the quicker one; `lean` opens the road to advanced circuits first and is
picked when the starting chest is short. Asking a lane for more items a second first opens whatever feeds it, back to
the drills. Mall demand comes in bursts, so it is smoothed: an area is pulled forward only when an idle mall has waited
for its product for a couple of minutes.

Poles are pieces of their own, ahead of the machines beside them. Power lines may hang from any planned pole, and a pole must
never wait for a furnace nobody can pay for yet.

Far roboports get a buffer chest. Logistic robots stock it four items a trip, so construction robots make short hops.

## How it grows

The layout is drawn for `rate`; upgrades carry it to `target` in the same places. Every ten seconds each area is asked how many of
its machines work and what the idle ones wait for. When the labs go hungry, the search walks upstream from the missing pack to the
area that never rests. That area gets its next step:

1. a supply line that was drawn but left out because its belts are long
2. speed modules, and fast inserters where machines hand parts to each other
3. better assemblers
4. fast belts from the producers to the heavy users, where the makers rest although the item is missed

In a mixed row every recipe counts by itself. Helpers that rest would otherwise hide the machine that never does.

When a third of a line's drills stand on bare ground, a fresh strip is drawn on what is left of the patches. It feeds the old strip
from behind, and the idle drills are taken up.

## The second bus: military and utility science

`campus = true` draws a second bus on the ground the first one leaves, near ore and oil nobody has claimed. It is built once
`campus_from` is reached (`mp4` or `research`). It has its own mines, smelters and refineries and makes 0.25 of each pack a second.

- Acid and lubricant come from one plant each and reach their rows by pipe.
- Lubricant needs advanced oil, and advanced oil stops when any product backs up. Everything left over becomes solid fuel, and what
  the rockets do not take burns in a steam block. The refineries never stall and the surplus is power.
- Batteries and electric engines share a lane, half each.
- The packs travel by belt to the far end of the lab row and are handed on from lab to lab.

Research goals are a list (`goals`). A goal waits until every pack it needs is being made; the last one fills the time until then.

## Space

`space = true` adds concrete, rocket fuel, a silo and a landing pad to the second bus.

The cargo for the platform is made first, so no rocket waits for the mall. The rest is the game's own automation: the platform asks for
what it still misses, robots load the silo, and it launches by itself. By default a silo waits for a full rocket, so every request also
says that whatever is left is enough.

The platform stands round its hub. Three arms each hold an asteroid collector and a crusher for one kind of chunk; one furnace and two
assemblers take the other places. Inserters stop on a circuit condition, so the hub never fills with one product. The landing pad asks
for packs, and one belt takes them to the labs.

## The starting chest

`kit` replaces what the save's chest holds. Before advanced circuits flow the mall cannot make furnaces, roboports or logistic chests, so
those set the floor. [minkit.py](../minkit.py) finds it by cohorts: cut every item alone, then all passing cuts together, until none passes in
all of three layouts.

| Item | Save | `least` | `small` |
|---|---|---|---|
| Roboport | 30 | 14 | 15 |
| Electric furnace | 50 | 24 | 26 |
| Substation | 50 | 0 | 0 |
| Passive provider / requester chest | 14 / 10 | 8 / 2 | 10 / 3 |
| Medium / big pole | 75 / 18 | 19 / 5 | 25 / 10 |
| Inserter | 30 | 8 | 12 |
| Drill / assembler | 5 / 6 | 4 / 1 | 5 / 2 |

`least` has no slack: it reached MP4 in 3 of 8 layouts. `small` is the one to use. It reached MP4 in all ten layouts tried, between 518,610 and 583,080, against 419,760 with the full chest, and went on
to white science and research on all six packs in both worlds that tried.

```bash
/forge {"speed": 10, "kit": "small"}
```

## Starting with less research

The save has 253 technologies done. `known` forgets everything that costs a pack beyond a level, with its bonuses:

| `known` | Technologies left | Robot speed | Items a trip | Lab speed | Drill output |
|---|---|---|---|---|---|
| nil (the save) | 253 | +370% | 4 | +250% | +30% |
| `"yellow"` | 174 | +240% | 4 | +250% | +30% |
| `"purple"` | 148 | +75% | 3 | +190% | +30% |
| `"blue"` | 133 | +75% | 2 | +140% | +20% |
| `"green"` | 80 | +0% | 1 | +50% | +10% |
| `"red"` | 19 | +0% | 1 | +0% | +0% |
| `"none"` | 0 | +0% | 1 | +0% | +0% |

```bash
/forge {"speed": 10, "known": "none"}
```

**What to study** comes from the build itself ([tech.lua](tech.lua)). The first pieces in line that nobody can make yet name the technologies, prerequisites
first; of the first six that can start, the cheapest wins. Then come the goals, then whatever makes work quicker. A machine may stand with a
recipe that is still locked: it starts by itself once the labs are done.

**The first labs** ([pilot.lua](pilot.lua)) are four labs round one requester chest. The mall makes red and green packs for them, and they study only what
belt-fed science needs: automation, logistics, drills, fast inserters, steel, `automation-2` and the pole technology. They are taken down when the belts deliver.

**Two build orders** take over when robots are slow. `climb` is for starts that cannot make furnaces, roboports and logistic chests yet (green and
below): science opens colour by colour, and every kind of smelter gets its first four furnaces before any gets more. `steady` is for
purple and blue. A short chest uses `lean`.

What the chest's contents have to cover until the labs catch up:

- 50 furnaces until `advanced-material-processing-2` (blue packs)
- 14 provider chests until `construction-robotics` (blue packs) and advanced circuits
- requester chests until `logistic-system`, which takes white packs: the mall stays at the size the chest allows, and grows after that

The `small` chest is enough from purple and blue. Below that its 26 furnaces run out before blue science.

**Slow robots changed more than the missing recipes.** Without bonuses a robot carries one item at 3 tiles a second, and habits that cost nothing before
stop the factory:

- Plates reach the mall by belt (`feed`): the branch at each smelter runs on to a dock beside the mall.
- Mall batches and their patience grow with the trip time.
- At most 14 pieces are open while every robot is out (`crew`).
- A blueprint is only put down again while robots are free. A slow robot would lose its target on the way and carry its load back.
- The robot-fed cells go in steps: drills, furnaces once they are empty, the chest once the mall has drunk it. Fifty robots hauling two
  thousand plates one by one take longer than building the first science row, and with a full storage chest they hover for ever.
- A mine never starts on ground where such a cell still stands.

## More robots and solar power

Both need the second bus, which makes robot frames and batteries.

- `bots = {strain = 0.6, step = 10, most = 200}`: when every robot of a kind has been out for minutes while work waited, ten more are made. A
  requester chest and an inserter beside a roboport put them to work.
- `solar = {away = 200}`: when every steam block stands and power is still short, fields of 24 panels and 26 accumulators go up on clear ground at
  least that far from the factory. A field gives one megawatt, day and night.

## Measured

Start save, 2.1.28. Runs are in [belt_runs_20261223.json](../../docs/overhaul/evidence/belt_runs_20261223.json).

| | Tick |
|---|---|
| MP4 with the save's research, rate 0.7 (default) / 0.65 / 0.6 | 419,760 / 452,280 / 467,730 |
| Research on all six packs with the save's research, second bus from first science | 1,200,695 |
| MP4 before upgrades existed (rate 1.0) | 496,950 |
| MP4, robot-fed version | 672,750 |
| First research on military and utility packs finished, second bus from MP4 | 815,118 / 884,476 / 892,062 |
| First research on white packs finished, second bus from MP4 / from first science | 1,533,795 / 1,183,979 |
| Research on all six (red, green, military, blue, utility, white; 2,000 units) finished | 1,752,121 / 1,402,245 |
| The same, second bus from first science: rate 0.65 / more robots | 1,345,750 / 1,284,798 |
| The same from the `small` chest: default with more robots / rate 0.65 without | 1,354,329 / 1,435,225 |
| White packs land in a world with solar fields and only three steam blocks | 940,500 |

The first design for 1 pack a second is no longer the default. Drawn for 0.7 it needs a third fewer belts and starts sooner; upgrades in
place take it from 0.75 to 0.93 packs a second by tick 882,600.

Building takes most of the time. The mall and the fifty construction robots set that pace, not ore.

With less research at the start, full starting chest unless noted. Runs are in
[belt_less_research_20261223.json](../../docs/overhaul/evidence/belt_less_research_20261223.json).

| Known at the start | Belt-fed labs run | MP4 | White packs land | A technology on all six packs |
|---|---|---|---|---|
| yellow and below | 330,240 | 541,740 | | |
| purple and below | 599,730 | 807,060 | | |
| purple and below, `small` chest | 628,740 | 1,025,460 | | |
| blue and below | 831,210 | 1,201,860 | 2,620,320 | 2,831,422 |
| blue and below, `small` chest | 644,070 | 1,167,780 | | |
| green and below | 795,300 | 1,764,090 | 3,176,280 | 3,404,494 |
| red only | | 2,156,190 | | |
| nothing | | 2,168,940 | 3,767,700 | 4,403,587 |
| nothing, second bus from first science, more robots | | 2,910,150 | 3,318,720 | 4,011,764 |

MP4 is from runs that stop there; the last two columns are from runs that go on to space, one line of code earlier. From nothing, the other layouts reach MP4 at 2,232,840 (rate 0.7), 2,607,060 (0.6) and 3,109,020 (0.5, an earlier version of the code). Red and nothing
run their first labs from robots at 64,260 and 25,140.

Not done yet: maps other than the start save.

## Checks

`check_plan.py` follows every belt from drill to consumer, every pipe from well or pump to machine and every wire from the start grid.
It fails on overlapping belts, broken underground pairs, inserters over belts nothing reaches, coal on ore belts, mixed fluids, pieces
drawn twice, unpowered machines, loose poles and pumps too close to build. Each of these once stopped a real run. Run it after any change
to the drawing code; `{"campus": true, "space": true, "dump": 2}` draws everything.

`{"campus": true, "space": true, "bench": true}` builds only the second bus from unlimited parts. White science lands near tick 220,000,
which takes about four minutes.

| Test | Proves |
|---|---|
| `tests/test_forge_check_plan.py` | the checker catches those breaks |
| `tests/test_forge_save_reload.py` | a world saved in the middle of its build carries on identically, with all research and with none |
| `tests/test_forge_space.py` | the platform builds itself from cargo and lands science |
| `tests/test_forge_tech.py` | a start without research earns its first technologies, and a normal start keeps its own |

Whatever goes into `storage` must be plain data: frames keep their methods in a registered metatable for that reason.

Things the game does that cost a run each:

- An assembler without a recipe has no direction. With a fluid recipe it must be turned again, or its inlet misses the pipe.
- A pipeline that spans more than 320 tiles stops flowing.
- A landing pad only builds with its middle on even coordinates.
- One robot swaps both ends of an underground belt and takes both parts from one chest. Two single leftovers in different chests hang
  for ever.
- A pipe ordered twice stands, but joins nothing.
- A silo launches only full rockets by itself. The last few inserters for a platform never leave unless the request says how few are enough.
- Robots with nowhere to put their load hover with it for ever. The start has one storage chest; ore that lands in it never leaves again.
- A lab needs all its packs at once. With exactly as many as a technology takes, the last red one can lie in one lab and the last green one in another.
- Crushers and asteroid collectors can only be made once a platform exists, so the first rocket carries nothing but the platform.
- All steam engines share the load evenly. Fuel that must be burned needs a block large enough to burn it when the factory is quiet.
