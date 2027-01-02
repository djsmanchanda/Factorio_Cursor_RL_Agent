# Path: Factorio_Cursor_RL_Agent/CURRENT_STATUS.md
# Purpose: Log of recent Forge milestones, newest at the bottom.

# CURRENT_STATUS

Newest entries are at the BOTTOM: read `tail -n 40 CURRENT_STATUS.md`, not the whole file. Append only, a few lines an entry.
Everything before 2026-12-22 21:52 IST (before Forge) is in `docs/archive/status/<YYYY-MM>.md`. Move entries older than two weeks there.

## 2026-12-22 21:52 IST — Forge continuous research
Opt-in continuous mode keeps science and launches active, selects affordable research by pack cost
and learns supply priorities. Six focused tests and a 205k-tick smoke passed. A separate shortened
MP4 fixture switched to steel productivity 2. Fast gate failed only on the existing 945/940 budget.
New frozen worlds only. The earlier continuous comparison still targets mining alone.

## 2026-12-23 07:15 IST — Forge belt factory: upgrades in place, second bus
The layout is drawn for 0.7 packs a second and upgraded in place (modules, assemblers, belts, held-back lines) where the labs' shortage
points. MP4 at 423,810 to 453,720 for rates 0.6 to 0.7, before 496,950. A second bus makes military and utility science by belt; three full
worlds finished a technology on them (815,118 to 892,062). Evidence: docs/overhaul/evidence/belt_runs_20261223.json. 15 focused tests passed.
Opt-in: `campus`, `space`. Lifecycle: new Forge worlds only.

## 2026-12-23 08:40 IST — Forge belt factory: white science, small starting chest, robots, solar
With `campus` and `space` the factory builds a rocket, a platform that crushes asteroid chunks, and lands white packs by itself. Full worlds
finished a technology on all six packs at 1,284,798 to 1,752,121. Cohorts cut the starting chest to 15 roboports, 26 furnaces and a handful
of cheap parts (`kit = "small"`); it reached MP4 in all ten layouts tried, 519,450 to 583,080. `bots` and `solar` add robots and solar fields when
work or power runs short. Evidence: docs/overhaul/evidence/belt_runs_20261223.json. 15 focused tests passed. Lifecycle: new Forge worlds only.

## 2026-12-23 14:58 IST — Forge belt factory: starts with less research, down to none
`known` forgets every technology beyond a level with its bonuses. The build queue names what to study, four robot-fed labs earn the first
technologies, and the order opens science colour by colour. From nothing the final code reached MP4 in all three layouts tried (2,168,940 to
2,607,060) and white science at 3,767,700; from blue MP4 at 1,201,860. The normal start stays at 419,760. The small chest works down to blue.
Evidence: docs/overhaul/evidence/belt_less_research_20261223.json. 18 focused tests passed; fast gate failed only on its case budget
(952/940, over before this change). Opt-in: `known`. Lifecycle: new Forge worlds only.

## 2026-12-23 18:57 IST — Forge belt factory: a new game from empty hands
`/forge` now clears the test base and plays a new game: vanilla starting items, one engineer who walks, mines, crafts, fuels and builds by hand, no
research, no robots, no free power. Burner drills, steam and hand-fed labs earn the belt factory; machines are swapped for better ones as the labs
unlock them; robots join when the second bus makes their frames. Final code, default settings: blue 605,220, MP4 1,570,830, white science 1,572,960,
a technology on all six packs 2,356,304 (first bus only at rate 0.7: MP4 1,202,670). Two other layouts, run just before the last few fixes,
also reached white science (1,704,240 and 1,783,560). The old start is `{"start": "base"}` and still reaches MP4 at 419,760. A save in the middle of
the second bus reloads identically. One map, in peaceful mode: nothing is built against biters.
Evidence: docs/overhaul/evidence/belt_from_scratch_20261223.json. 20 focused tests passed; fast gate failed only on its case budget (952/940, over
before this change). Lifecycle: new Forge worlds only.

## 2026-12-24 06:45 IST — Forge belt factory: other maps, solar, Vulcanus and Gleba, targets that rise
`"map": "rich-N"` or `"plain-N"` plays a new game on other ground. A freighter with its own fuel, guns and spare parts takes the engineer to Vulcanus and
Gleba; each colony is drawn from orbit, builds itself and sends its packs home, where they reach all labs. The target climbs a sixtieth of a pack a second
with every technology. Solar fields join when power runs short. Mines and oil wells that run dry are replaced.
Evidence: six new games of 5.5M ticks on six maps (docs/overhaul/evidence/belt_planets_20261224.json, one version earlier): all reached MP4 (1,181,580 to
2,562,600), five white science, and two finished technologies on metallurgic packs (first at 2,903,156); no agricultural pack arrived. The faults behind that are fixed here and checked on benches with endless parts: both colonies make packs on every map tried and a kit takes
10 rockets instead of 20. Full new games with this code are still to be run. The start with the test base reaches MP4 at 428,970 (419,760 before). All Forge tests and the fast gate (940) passed.
Lifecycle: new Forge worlds only.

## 2026-12-24 21:58 IST — Forge belt factory: space first, four rounds of removing what holds it up
A new game now goes for the rocket silo right after robots; purple science, half of the second bus and utility science wait. New: coal by belt to stone furnaces,
a row of building parts, two items on one belt, a building camp for robots, a freighter with fifteen guns, a hand-fed workshop that makes the silo's engines. Largest
faults found by playing six maps, measuring and playing again: no chain of roboports to the silo, a silo that waited for 1,000 plates of steel to lie ready at
once, a rocket nobody walked to, labs that studied one thing to the end while its packs were missing, coal left on ore belts.
Evidence (docs/overhaul/evidence/belt_space_first_20261224.json): by tick 1,900,000 four of five maps land on Vulcanus (1,461,000 to 1,733,000), against none in round 3;
silo on the playground at 972,000 (1,380,000 in round 2), white science at 1,083,000 (1,477,000). Not solved: plain-2 gets no second bus (no way for its oil pipe), and no
colony had sent packs by then. The start with the test base reaches MP4 at 434,160 (428,970 before).
Speed (forge_threads_20261224.json): more update threads make a Forge world slower; caching in the script +39%, large memory pages +13%. `cohort.py --mode many|single`.
All Forge tests and the fast gate (940) passed. Lifecycle: new Forge worlds only.

## 2026-12-25 00:42 IST — Forge belt factory: no electric poles on space platforms
A platform is one electric network from end to end, so the science platform (13 poles) and the freighter (24, 6 spare) no longer take any; solar panels stand
closer. Foundation: 191 to 171 and 527 to 488 tiles. Undergrounds need deck above them all the way: the first draft cut both magazine belts and left 14 of 15
turrets empty, which test flights showed; `tests/test_forge_decks.py` now checks both decks without the game.
Evidence: 8 trips to Vulcanus or Gleba and back with the new freighter and 8 with the old, nothing lost on any. Deck, space, planet (4), plan and continuous
tests and the fast gate (940) passed. Lifecycle: new Forge worlds only; platforms in running games keep their poles.

## 2026-12-25 01:07 IST — Forge belt factory: colony belts dive under cliffs
On other planets a belt went round every ridge. Cliffs count now as the tiles they really cover (buildings still keep their distance), red undergrounds are
allowed whenever a colony is drawn, and the first search is nearly exact. Calcite on the playground's Vulcanus: 157 pieces instead of 296 for 180 tiles; stone 73
instead of 97; rich-1 calcite 72 for 104, rich-4 stone 52 for 90. A belt round lava stays long: nothing passes below lava. Nauvis layouts are unchanged.
Evidence: planet tests (4, both colonies make their packs), space, deck, plan, search tests and the fast gate (940) passed; not yet played in a full game.
Lifecycle: colonies drawn from now on.

## 2026-12-25 01:50 IST — Forge belt factory: the silo's parts first, a full freighter, the first boiler
The rocket silo in the mall now gets its parts before anything else: one had waited a hundred thousand ticks for 25 pipes with a hundred in the chests. With
that alone, continued from tick 800,000, the silo stands sooner on all five maps: 945/1,002/928/1,071/1,222 thousand instead of 972/1,022/1,002/1,193/1,245.
Repairs a fault of 30cb572e: the freighter without poles is finished sooner, was loaded before it had magazines, and with a full hold neither ice nor magazines
found room, so in the planets bench it never left. A full ship in want of either now sends 400 iron plates down. The first boiler is no longer passed over when
the engineer carries fewer than twenty pieces of coal (the check used a field nobody set); blue science from scratch is unchanged by it (495,000 against 498,000
on average over five maps).
Evidence: all Forge tests (28, among them save and reload 4 and planets 4) and the fast gate (940) passed. Lifecycle: new Forge worlds only.

## 2026-12-25 04:25 IST — Forge belt factory: a silo on all five maps, about a hundred thousand ticks sooner
Found by watching one game from the start to Vulcanus and by eight helpers looking for causes. What changed:
- The workshop also makes the 1,200 slabs of concrete and 210 blue chips of the first silo; the rows of the second bus came up to 300,000 ticks too late for it.
  Its light and heavy oil are cracked now, so the refinery no longer stops (batteries 1.6 to 3.4 a thousand ticks), and spare gas goes to the first bus.
- Surplus steel and copper is kept for silo, platforms and freighter ([ahead.lua](forge/belt/ahead.lua)), tiles are made ahead, the starter pack flies alone.
- Coal furnaces go as soon as electric ones can be made, which the labs study before robots; no steel ones once blue science is known; the engineer no longer
  fuels boilers meant for solid fuel. Electric furnaces wait for the belts of their line. Coal drills in pairs at the start; each smelter gets its coal the shortest way.
- The labs study the silo before inserter upgrades and never stand still. The second bus is drawn for 0.25 instead of 0.45 rocket parts a second.
- Repairs: parts for a colony that take a fluid were never ordered when the freighter stood before `logistic-system`; its loads left without iron plates; one
  furnace of the freighter dropped its plates on the floor; the belt for a third pack was walled in on two maps.
Evidence, five maps, from tick 400,000 (games of the same version up to there): silo at 874/860/849/1,002/999 thousand, against 946/995/1,090/986/none by 1.1 million
for a6c4bd19 (from other saves). First platform 892/884/1,060/none/none by 1.15 million; white science 1,075/1,038 on maps 1 and 2, none by 1.1 million before. Blue science from
scratch is unchanged (490 against 495). All Forge tests and the fast gate (940) passed. Open: rockets lack structures and tiles lack steel after the silo, maps 4 and 5 worst.
Lifecycle: new Forge worlds only.

## 2026-12-25 05:35 IST — Forge belt factory: parts for the first rockets are ready, white science about 120 thousand ticks sooner
- A chest beside the silo that the engineer fills with rocket parts, so a silo no longer waits for one part that lies in a chest elsewhere. Three machines near the
  mall make low density structures and the workshop makes rocket fuel; their lines on the second bus opened too late for the first rocket. The starter pack is fetched at once.
- The first platform starts at 99 tiles and grows in steps (0.65 to 2.4 white packs a second) once the freighter stands. The first freighter has 314 tiles, with
  4 accumulators and 7 panels, loads its chests first and leaves when everything ordered is aboard.
Evidence, five maps, from tick 400,000 to 1.4 million. The rocket parts alone (same version with and without them): white science 979/914/1,005/1,073/1,150 thousand
against 955/1,032/1,142/1,236/1,365; freighter finished 1,215/1,166/1,220/none/none against 1,204/1,221/1,383/none/none. Landed on Vulcanus on map 2 at 1,289 (1,379
without); map 1 landed at 1,351 without them and not by 1.4 million with them. Purple science is later on four maps and missing on maps 4 and 5.
All 12 Forge test files and the fast gate (940) passed. Open: the finished freighter waits for 10 to 11 rockets of cargo for Vulcanus, over 100 thousand ticks.
Lifecycle: new Forge worlds only.

## 2026-12-25 08:45 IST — Forge belt factory: two faults that stopped games for good
- The engineer walked to the silo for ever: `walk` was content 8.5 tiles away, boarding asked for 7, and the chest beside the silo (0bea5510) stands in the way of the last
  step. A finished freighter and a full rocket waited beside them (maps 3 of `rp` and `bc`). Copies of both saves leave for Vulcanus within 9,000 ticks now.
- A net of pipes that spans more than 320 tiles stops flowing. Nets with a pump in them were not measured, so the workshop joined a crude pipe that a second field had already
  stretched: 320.8 tiles, no plastic and no research from tick 555,000 on (map 4). [pipenet.lua](forge/belt/pipenet.lua) follows the pipes tile by tile, underground too, up to
  the pumps; all three places that join crude pipes measure that. If no buried stretch is near enough for the first pump, it takes two tiles of straight pipe.
Evidence: map 4 replayed from tick 400,000 has the silo researched at 780,000 (never in the stopped game, 852,000 without the belt-fed parts area). All 13 Forge test files and the
fast gate (940) passed. Lifecycle: new Forge worlds only.

## 2026-12-25 11:40 IST — Forge belt factory: parts by belt, and an end to the long standstills
- **The mall is fed by a belt loop** ([ring.lua](forge/belt/ring.lua)): plates run onto it, seven machines beside it make cable, gears, circuits, sticks and pipes, red circuits come by a
  belt of their own. It counts what goes round and what its machines really bring, at most two machines wait for a thing it has run out of, copper follows what cable is owed,
  and it becomes a red belt as soon as there are any. The iron line that feeds it is laid out for stone furnaces, the copper share is three plates a second.
- **Standstills**, found with a search through all games (`stalls.py`, local tools): pockets full of needed things and "go and unload" for ever (up to 246,000 ticks); parts in chests
  no roboport reaches (four to nine a map, some with a thousand plates of steel; each gets a port now, and the engineer empties them until then); one clock for all missing platform
  parts, so speed modules were never asked for; a panel carried from a camp to a rocket and back; steel lines on stone furnaces for want of a hundred plates of steel.
- Order: machines that make packs get their upgrade first; steel is shared until the first crew of robots flies; gun turrets are studied right after the silo; the freighter is loaded
  while it is built. If a smelter leaves no way out for the belt to the mall, it goes through the gaps in its head (map 5 had its copper carried by hand for whole games).
Evidence, five maps, one game each, from scratch to 1.4 million, against 0bea5510 (from saves at 400,000, so not an exact match). Silo 752/835/887/813/1,114 thousand against
867/847/869/1,024/975. White science 885/913/1,010/1,067/1,195 against 979/914/1,005/1,073/1,150. Freighter finished 1,118/1,148/1,229/1,300/1,344 against 1,215/1,166/1,220/none/none.
Landed on Vulcanus 1,266/1,317 on maps 1 and 2 against 1,289 on map 2 only. Blue science 411/428/400/450/526 against 492/440/453/517/549. Map 5 is worse for the silo and white
science. All 15 Forge test files and the fast gate (940) passed. Maps 1 to 4 were played without the last change (the gaps in the smelter head), which alters only layouts that fail.
Open: building stops for want of power (30% of the time on map 2), and the freighter waits for the weapon upgrade.
Lifecycle: new Forge worlds only.

## 2026-12-25 12:12 IST — Forge belt factory: building no longer waits for power
- A circle: a rocket waited for its load, that for new lines, those for power, and the next boilers, short of four poles, were put off because a rocket waited. What makes steam is
  never put off now while blocks are held back for want of power.
- The next steam module is begun when three quarters of the plant are in use, not when nothing can be switched on any more, and fields of panels in the queue no longer count as power
  on its way once the shortage lasts.
- Military science is built before the second half of the silo's supply: its packs pay for the weapon upgrade that the engineer waits for before leaving.
Evidence, five maps, one game each from the same saves at 400,000 (map 5: another save) to 1.4 million, against the same version without the two power changes: reports with blocks
held back 4/12/1/0/5% against 32/34/17/12/15%. White science 843/945/1,100/1,083/1,120 thousand against 891/922/1,009/1,064/1,195, freighter 1,092/1,184/1,264/1,313/1,348 against
1,087/1,108/1,240/1,273/1,344, landing 1,220/1,380/1,398/none/none against 1,245/1,401/1,368/none/none. So the shortage is gone, and the games are not faster on average yet: maps 1
and 5 gain, 3 and 4 lose. (Map 5's comparison is 4d46589f, which builds military science later.) All 15 Forge test files and the fast gate (940) passed. A new game of this version
plays on the desktop since 11:58. Lifecycle: new Forge worlds only.

## 2026-12-25 13:00 IST — Forge belt factory: an area for platform tiles, and no cargo is lost at a full hold
- Platform tiles have an area of their own on the second bus: one machine for cable between two for tiles, steel and copper by belt, chests that robots empty. The mall made two tiles
  in a thousand ticks, the freighter takes 374 with its starter pack, and a full rocket waited for them 51 to 70% of the time.
- What a rocket brings to a full hold is lost. Four landing pads were made in one game, none was on board, and the freighter left without one: the game broke off over Vulcanus. Before
  a rocket goes, plates beyond the first few hundred go down now, and nobody leaves without the pad.
- At most ten solar fields are in line while power is short: e4a76cec drew five more every 1,800 ticks once there was no room for boilers, 536 in one game and about a thousand in others.
Evidence: tile area, five maps, one game each from scratch to 1.4 million, against e4a76cec (from saves at 400,000): freighter finished 1,124/1,054/1,229/1,130/1,223 thousand against
1,092/1,184/1,264/1,313/1,348; white science 953/930/1,105/974/1,079 against 843/945/1,100/1,083/1,120. The other two changes came after that round and were checked on copies of
saves only (the pad is on board, no fields without limit). All 15 Forge test files and the fast gate (940) passed. The game of e4a76cec on the desktop landed on Vulcanus at 1,216,000.
Open: the weapon upgrade waits for military science, whose bricks wait for the engineer. Lifecycle: new Forge worlds only.

## 2026-12-25 13:12 IST — Forge belt factory: robots build where the work lies
- With thirty robots idle at home the next roboport goes to where most open work lies, for each port it takes to get there. Before, ports were put up for chests and the silo only: on
  map 5 a hundred and nineteen robots slept, two of 1,104 open pieces lay within their reach, and the engineer laid a thousand belts.
- Military science is laid out for 0.5 packs a second instead of 0.3.
Evidence, five maps, one game each from scratch to 1.4 million, against f1aa31c2 without its changes to launches and solar fields: landed on Vulcanus at 1,220/1,344/1,397 thousand on
maps 1 to 3 against 1,340 on map 2 (map 1 broke off on arrival, which f1aa31c2 mends); freighter finished 1,054/1,040/1,241/1,182/1,254 against 1,124/1,054/1,229/1,130/1,223, so no
gain there; silo 806/786/892/939/988 against 788/802/907/851/936. No standstill over 30,000 ticks after 400,000 but one at the end of map 1. In a copy of a save of map 5, 661 open
pieces were within reach of robots after 45,000 ticks and none was idle. All 15 Forge test files and the fast gate (940) passed.
Open: the weapon upgrade (maps 2, 3), white science for the last technologies (maps 4, 5); a colony on Vulcanus gets its parts in slices and sends no pack within 700,000 ticks.
Lifecycle: new Forge worlds only.

## 2026-12-25 13:35 IST — Forge belt factory: bricks first for military science, landings 25 to 63 thousand ticks sooner
- Inside the step for military science the line for bricks is opened before all the others: its mine, belts and furnaces came last, and areas that were finished and full stood without
  one wall for a hundred thousand ticks, while the engineer waited for their packs.
Evidence, five maps, one game each from scratch to 1.4 million, against 9fddde76 (the games are alike until that step): landed on Vulcanus at 1,195/1,281/1,342 thousand on maps 1 to 3
against 1,220/1,344/1,397; none on maps 4 and 5 in either. Freighter finished 1,089/1,029/1,221/1,201/1,351 against 1,054/1,040/1,241/1,182/1,254, so later on maps 1, 4 and 5.
All 15 Forge test files and the fast gate (940) passed. Open: maps 4 and 5 wait for technologies that take white science; rocket launches fall from about six to one in
50,000 ticks on maps 1 and 3 once the engineer has left. Lifecycle: new Forge worlds only.

## 2026-12-25 15:04 IST — Forge belt factory: the mod computes less, five test games in 14 minutes instead of 22
- Merged the speed patch of the performance study on Miniship (made for 0bea5510 with later changes; six places clashed with newer rules): faster belt and pipe routing, rows that cannot
  fit are given up at once, a grid for the engineer's work, building sites followed by event, remembered lists for queue, stock and research. Its launcher settings (fixed cores, another
  allocator) are left out.
- The remembered list of the queue was out of date after a piece was finished, moved in line or refitted for a better machine: the engineer made the wrong things by hand. Whoever changes
  the order now says so (`E.reorder` in [engine.lua](forge/belt/engine.lua)).
Evidence, against the recorded games of ce602a01, line by line. Final version, maps 2 and 4 from scratch: every log line alike to 957,600 and 1,006,000 ticks. The version one repair
before it, all five maps to 1.4 million: map 1 alike to the end; maps 3, 4 and 5 alike to 1,281,600, 1,006,000 and 1,006,000 (failed-row notes aside); silo and first platform in the same
thousand on all maps. Later the games drift apart: landings 1,195/1,283/1,345 against 1,195/1,281/1,342, on map 4 Vulcanus is known 127,000 later, on map 5 the freighter is done 87,000
sooner. Traced on map 2 to a robot that sets off for the same site a moment sooner, with engineer, mall and sites alike; why is not known. So a single late milestone can move by about
a hundred thousand ticks without cause. Longest game of a round 846 s against 1,320 s. All 15 Forge test files (planets repeated on Starship after the memory guard had stopped it on
Miniship) and the fast gate (940) passed.
Lifecycle: new Forge worlds only.

## 2026-12-25 15:09 IST — Forge belt factory: military science before the silo, all five maps land on Vulcanus
- The area for military science is built before the silo. Its packs are there when the labs have little else to study on the way to space, so the weapon upgrade no longer comes last.
- Robots fill the chests of the workshop and the one beside the silo (`Workshop.tend` in [workshop.lua](forge/belt/workshop.lua)): the engineer did that by hand, and it ended when
  they left.
Evidence, five maps, one game each from saves at 400,000 to 1.5 million. Military science first against the same version without it: landed at 1,188/1,202/1,400/1,389/1,453 thousand
against 1,200/1,397/1,450/1,501/none; weapon upgrade 891/1,016/1,289/1,008/1,293 against 1,124/1,379/1,432/1,334/1,392; silo 763/810/838/952/973 against 761/783/815/937/959, so a little
later. Chests alone against ce602a01: map 1 launched 3.0 and 1.5 rockets in 50,000 ticks after the engineer left instead of 0.5 and 0.5; maps 2 and 3 landed about 110,000 later, which
did not show again in the next two rounds that had them. These games were played with the code before 13d4bae9; the two were joined afterwards and tested, not played in full.
All 16 Forge test files and the fast gate (940) passed.
Open: on map 2 the home base died after the engineer had left (1,186,000): electric coal drills slow down with the grid, the boilers get less coal, from 88 MW to nothing by 1,249,000.
Rockets after leaving stay at 0 to 1.6 in 50,000 ticks. Lifecycle: new Forge worlds only.

## 2026-12-25 15:53 IST — Forge belt factory: coal drills on networks of their own, no factory dies after the engineer has left
- Fault: the electric drills that feed the boilers hung on the grid they feed. On map 2 some 135 MW were wanted of 102, the drills slowed down, the boilers got less coal, and by 1,249,000
  the grid was dead for good. The engineer had hidden it by feeding boilers by hand.
- The first boiler of each steam block now drives only the coal drills of that block, over a line of big poles ([coalnet.lua](forge/belt/coalnet.lua)); every other wire is cut. If that
  boiler goes out they are joined to the grid again. It gives nothing to the rest, and the reckoning of power leaves it out.
- A steam block whose strip of coal is too short for its five modules gets a second strip, once, before solar fields; boilers put off until later that burn solid fuel wait until the
  rockets leave some.
Evidence, five maps, one game each from saves of the version before at 800,000 to 1.5 million. Networks alone: no blackout, map 2 87 to 107 MW from 1.2 million on instead of 0 from 1.3
million on. With the second strip (this version): no blackout; pieces held for want of power in 4/4/2/10/5% of the reports against 30/45/13/10/5% with networks alone; map 2 gives 59,000 and
56,000 iron plates in the two 100,000 ticks after the engineer has left. Landed at 1,209/1,219/1,397/1,453/1,486 thousand against 1,188/1,202/1,400/1,389/1,453: all five, four of them
later, which may be chance or the price of 24 to 35 big poles and the new coal lines. All 16 Forge test files and the fast gate (940) passed; coalnet.lua has no test of its own yet.
Also tried, on ce602a01: growth beside building at three levels (modules, faster arms, better machines, red belts). Landed by 1.4 million: 2, 0 and 0 of five against 3 without. They want more
power than there is and take circuits from the rockets. To be repeated on this version.
Open: rockets after leaving 0.7 to 2.5 in 50,000 ticks. Lifecycle: new Forge worlds only.

## 2026-12-25 16:37 IST — Forge belt factory: the freighter takes what the colony needs next, packs of Vulcanus about 100 thousand ticks sooner
- After the engineer has left a finished rocket stands in the silo nearly all the time: it is the freighter that waits, some 70,000 ticks a round, until its time is up, and then it flew
  without what the colony waited for (thirty circuits for the first foundry, packed last, three times in one game). What the next pieces need and small orders go first now, the freighter
  waits while packs are being loaded, and the first rocket parts of the colony are ordered together with its silo ([expedition.lua](forge/belt/expedition.lua), [colony.lua](forge/belt/colony.lua)).
Evidence, five maps, one game each from saves of fe9df4a3 after the engineer has left (1.3 to 1.5 million) to 1.9 million: first packs of Vulcanus at home on map 1 at 1,761,000 (664, and 600
more by 1,839,000) against none; on map 2 at 1,721,000 against 1,835,000. None on maps 3 to 5 in either, where the engineer landed at 1,397,000 or later. All 16 Forge test files and the
fast gate (940) passed.
Also tried, on fe9df4a3: growth beside building, with power to spare. Without modules until the engineer has left three of five maps landed by 1.5 million, with them four, against five
without growth. Begun after the engineer has left: iron plates +19% on map 1, +8% on map 3, -34% on map 2, whose power sank to 61 MW. Not adopted.
Open: after the engineer has left robots build nearly nothing (repair in test). Lifecycle: new Forge worlds only.

## 2026-12-25 16:52 IST — Forge belt factory: robots go on building after the engineer has left
- On map 5 two hundred robots slept for 400,000 ticks beside eleven hundred open pieces: 87 pieces that no robot could reach took every place among the open ones (80), so that not even the
  roboport was put down that would have brought robots there. On map 1 two ports waited for poles of a solar field that lay out of reach itself.
- With the engineer on another planet a piece is only begun when every part of it lies within the construction area of a standing port; what lies open out of reach takes nobody's place;
  the next port goes to where most work waits, at most 49 tiles from one that stands, and gets its electricity from poles that stand ([fleet.lua](forge/belt/fleet.lua)).
Evidence: from two saves at 1.9 million, 40,000 ticks on: 2,219 things built on map 5 against 63, ports 51 to 57; open blueprints on map 1 59 against 344. No piece begun after the change
lay out of reach, no port further than 50 tiles from the next. Five maps from after departure to 1.9 million, together with the new packing of 84623b51: pieces finished 220/272/75/162/269
against 39/271/127/171/58 before both; iron plates +17% on map 1 and +10% on map 5, about the same on maps 2 and 4, -8% on map 3. First packs of Vulcanus at 1,810,000 on map 1 (1,761,000 with
the packing alone) and 1,687,000 on map 2 (1,721,000). In those games up to seven parts of a piece were looked at, now all are: that was tried on the two saves only. All 16 Forge test files
and the fast gate (940) passed.
Open: loading the freighter takes 36,000 to 126,000 ticks a round beside a finished rocket; in 24 to 58% of that time no logistic robot is free. Lifecycle: new Forge worlds only.

## 2026-12-25 17:17 IST — Forge belt factory: a loaded game no longer breaks off at the coal networks
- The survey of the ground is not part of a save, and `E.wire` ([engine.lua](forge/belt/engine.lua)) was the only one of its kind that did not draw it anew: a game loaded from a save broke off
  ("attempt to index upvalue 'grids'") when a line of poles for the coal drills was the first thing it drew. Since fe9df4a3.
Evidence: seen once, in a game continued from 1.3 million, at 1,518,000. All 16 Forge test files and the fast gate (940) passed. Lifecycle: saves of versions since fe9df4a3 should be
continued with this one.

## 2026-12-25 17:31 IST — Forge belt factory: the unloading bay is studied last
- `landing-pad-unloading-bay` (750 packs each of red, green, blue and white) is no goal any more but the last of the extras: nothing Forge draws uses it. In five games from scratch it was
  done 60,000 to 290,000 ticks after `planet-discovery-gleba`, before the weapon upgrade and asteroid reprocessing.
Evidence: all 16 Forge test files and the fast gate (940) passed; not played in full. Lifecycle: new Forge worlds only.

## 2026-12-25 17:41 IST — Forge belt factory: belts of refilled mines are no longer cut in two
- When a mine got a fresh strip, `D.refill` ([design.lua](forge/belt/design.lua)) forgot which tiles its new belt runs under. The next line dived in between the two ends of such a belt, and
  the game joined the wrong ones: on map 5 660 tiles of iron ore stood still from 1,530,000 on in front of sixteen empty furnaces.
Evidence: that game continued from 1.1 to 1.6 million with the repair: no buried belt without its other end, none of the sixteen furnaces without ore. The saves of the other four maps at 1.8
million had no such cut. All 16 Forge test files and the fast gate (940) passed.
Open: bare drills stand until a third of a line is bare, and many mines of the second factory are too small for their furnaces from the first day (in test). Lifecycle: new Forge worlds;
belts that are cut already stay so.

## 2026-12-25 19:26 IST — Forge belt factory: bare drills go at once, mines grow with their furnaces
- Drills on bare ground are taken up as soon as the first crew of robots flies and no longer pass for drills that dig; before, they stood until a third of the line was bare. A fresh strip
  comes when a fifth of what a line once had is gone and its belt is not full all the same.
- Many mines are too small from the first day (ten drills for twenty-four electric furnaces, fifteen of them empty). Once the engineer has left, a mine grows when a third of its furnaces
  stay without ore for half an hour while no drill waits. One strip at a time.
Evidence, five maps from saves at 1.2 million to 1.9 million against the same version without it, per 100,000 ticks from 100,000 after landing on: iron plates +8/+5/+6/+3%, copper plates
+17/+7/+10/+5%, processing units +32/+5/+17/+17% on maps 1 to 4; landed at 1,203/1,256/1,341/1,407/1,500 thousand against 1,203/1,254/1,341/1,428/1,483. The memory guard stopped map 1 at 1.6
and map 5 at 1.5 million: map 5 has no figure. The version against which it was compared lacked 277596a9 and ff89d0c9 as well. Growing before the engineer has left gave more still (map 5: iron
+30%, processing units +46%) but landed 98,000 later there. First packs of Vulcanus: not sooner (map 2 1,797,000 against 1,765,000). All 17 Forge test files and the fast gate (940) passed.
Lifecycle: new Forge worlds; saves can be continued with it.

## 2026-12-25 19:45 IST — Forge belt factory: rockets load themselves, the engineer reaches a second planet
- Everything a colony needs stands on the request list of the hub, with "Automatic requests from space platforms" on in the silo (the user's way). Mixed loads used to go through two chests
  and their arms with that option off, and one missing part held a finished rocket for up to 18,000 ticks, four times a round.
- Orders ask for no fuller rocket than what robots see at home can fill; two buffer chests beside the silo gather the next load while the freighter is away (robots carrying parts were 63% of
  the loading time); the ship leaves when nothing has come for 5,000 ticks and nothing is on its way; plates for magazines are no longer ordered twice.
Evidence, five maps, one game each from saves after the engineer has left (1.3 to 1.5 million) to 1.9 million, against b3d0c113 but for how the reach of robots is checked: loading 41,000 ticks
a round on average against 56,000, 33 journeys to Vulcanus against 28. First packs of Vulcanus at home 1,800/1,708/1,822 thousand on maps 1 to 3 against 1,810/1,687/none; none on maps 4 and
5. The colony done and the engineer called back at 1,841/1,708/1,854 against none/1,848/none; on map 2 they landed on Gleba at 1,835,000. The requests alone loaded slower and gave packs on two
maps, the buffer chests alone (with the old way of loading) on four, but freed the engineer on one map only. Played without 48e946b8. All 17 Forge test files and the fast gate (940) passed.
Open: finished rockets are now what is waited for more often; the fleet of logistic robots is at its limit of 200. Lifecycle: new Forge worlds; saves can be continued with it.

## 2026-12-25 21:27 IST — Forge belt factory: second arms and a lighter engineer, everything up to the freighter sooner on all five maps
Worked out and offered by the thread "Boosting player productivity", tested here.
- Machines whose one arm could not keep up get a second at a free place: gears, circuits (now three of cable to two), rails, structures, processing units; four machines for platform tiles.
- The engineer carries what the present stage takes, nothing for space, looks ahead at the next eight pieces when at the chests, counts what the pockets hold only once, and makes things while
  walking. The mall puts no third machine on a part when two already wait for its ingredients. The tile area is opened together with the silo.
Evidence, five maps, one game each from scratch to 1.5 million, against 6e5f41a3: blue science 388/421/348/452/435 thousand against 411/452/392/461/488; silo 730/801/765/815/900 against
748/810/811/919/943; white science 811/1,006/954/1,018/1,066 against 933/981/938/1,055/1,228; freighter finished 964/1,114/1,073/1,131/1,255 against 1,057/1,160/1,082/1,208/1,418; landed at
1,126/1,280/-/1,285/1,467 against 1,178/1,262/1,218/1,415/none (map 3 was stopped by the memory guard at 1,168,000). All 17 Forge test files and the fast gate (940) passed.
Tried and dropped the same evening: fast inserters before automation-2 with the belt zone opened whole (landings between 101,000 sooner and 179,000 later); 350 instead of 200 logistic robots
after departure (no milestone sooner). Lifecycle: new Forge worlds only.

## 2026-12-25 22:00 IST — Forge belt factory: a hauler for the first journey, a freighter on a fixed schedule after it
- The engineer rides on a hauler of its own with two cargo bays (99 slots): it takes all that Vulcanus begins with, and on its second journey the material of the rocket silo there. Then a smaller
  freighter is built and flies between the two for good, on the game's own schedule and conditions ([liner.lua](forge/belt/liner.lua)). The user's way.
Evidence, five maps, one game each from saves of 6e5f41a3 before its ship was drawn (900,000 to 1.2 million) to 2.0 million, against 6e5f41a3: first packs of Vulcanus at home
1,639/1,507/1,460/1,729 thousand on maps 1 to 4 against 1,662/1,767/1,625/1,742; the colony done 1,670/1,538/1,500/1,764 against 1,709/1,767/1,669/1,836. The memory guard stopped maps 2 and 5 at
1,539,000 and 1,596,000; map 5 has no packs in either by then. The engineer leaves 35,000 to 114,000 later. Joined with f77bbe7b afterwards and tested, not played yet. All 18 Forge test files
and the fast gate (940) passed.
Open: Gleba is reached no sooner (1,920/1,785/1,996 against 1,847/1,801/1,951 on maps 1, 3 and 4): the engineer is flown home first and the next kit is loaded only then. Lifecycle: new Forge
worlds; in a running game only before its first ship is drawn.

## 2026-12-26 00:13 IST — Forge belt factory: a missing barrel no longer holds the hauler
- A load waited until all of it lay at home: on map 5 two barrels of lubricant and some red circuits kept the last three rockets on the ground for 290,000 ticks, with robots and a port for the
  colony in them. After 15,000 ticks without a rocket the waiting loads are packed anew: what is there goes, what the colony cannot begin without waits by itself, the rest comes later
  (`repack` in [expedition.lua](forge/belt/expedition.lua)).
Evidence, five maps from saves of 0564e077 before the hauler was loaded (1.0 to 1.3 million) to 1.85 million: landed at 1,589,000 on map 5 against 1,805,000; 1,237/1,308 on maps 1 and 2 against
1,237/1,301; 1,322 on map 3, where the round before was stopped. The memory guard stopped map 4. On map 2 Gleba was reached at 1,712,000, the soonest so far.
0564e077 from scratch to 2.0 million, for the record: silo 732/788/765/842/918, white science 885/988/914/981/1,159, landed 1,237/1,301/-/1,325/1,805, first packs of Vulcanus at home
1,656/1,510/-/1,530/none (maps 2, 3 and 4 stopped by the memory guard at 1,756, 1,193 and 1,672 thousand).
Tried and kept back: steel that no longer dries up on the mall loop (on it in 98% of the reports against 46%): from scratch silo 748/802/820/829/932, no gain. All 18 Forge test files and the
fast gate (940) passed. Open: why no lubricant was barrelled on map 5 for 300,000 ticks. Lifecycle: new Forge worlds; saves can be continued with it.

## 2026-12-26 00:24 IST — Forge belt factory: robots see the chests for barrels and refined concrete
- The machine for lubricant barrels on map 5 stood full of lubricant for 300,000 ticks: its chest asked for empty barrels 31 tiles from the nearest roboport. Ports for chests out of sight were
  put up for the mall, the taps and the workshop only; machines that take a fluid count now as well ([fleet.lua](forge/belt/fleet.lua)).
Evidence: that game continued from 1.4 million: the port stands and four barrels lie in the chest at 1.5 million; before, nothing by 1.7 million. Landing unchanged (1,589,000), as the hauler no
longer waits for them. All 18 Forge test files and the fast gate (940) passed. Lifecycle: new Forge worlds; saves can be continued with it.

## 2026-12-26 00:46 IST — Forge: a limit for games at once on one machine
- `forge.turn()` ([forge.py](forge/forge.py)): with a number in `data/forge-lab/at_once` no more games of the lab's engine than that run at once, tests and a visible one included. Starship has 2 (user).
Evidence: three games started at once ran two and one; all 18 Forge test files passed with two at most at any moment; fast gate (940) passed. Lifecycle: nothing.

## 2026-12-25 21:19 IST — Forge belt factory brings electromagnetic science home from Fulgora
- [Fulgora](forge/belt/FULGORA.md) chooses a scrap plateau, builds under lightning rods and recycles excess on independent loops. The electrolyte plant gets its inlet pipes last, keeping oil out of the solution line while it turns.
Evidence: isolated 2.1.28 landings on Miniship with supplied kit and pickup ship. Playground (test-fulgora-85192, saved at 46,800 and reloaded) and rich-1 (fg96-rich8) made their first packs at 182,700/191,640 and delivered 200 to Nauvis at 540,720/535,560. No damage or day without recycling after startup. With all useful taps closed for three days they consumed another 4,012/3,184 scrap. Both plans, 10 Lua tests, 40 non-slow Forge tests and the fast gate (939 passed, one skipped) passed.
Lifecycle: update the mod and include Fulgora in a new itinerary. Default route unchanged. Full journeys from tick zero and a Nauvis lab feed remain unverified or outstanding.

## 2026-12-25 22:34 IST — Forge belt factory returns cryogenic science from Aquilo
- [Aquilo](forge/belt/AQUILO.md) adds a uranium line, cold-start fission on land and in orbit, rocket defenses, heated crossings and a metered coolant return. Opt in with Aquilo after the inner planets. The default route is unchanged.
Evidence: isolated 2.1.28 tests on Miniship. In test-aq-383233, Nauvis launched 140 cells, three reactors, three exchangers and six turbines. A dry, spent reactor recovered steam in 660 ticks. With supplied inbound orders, playground (reloaded) and rich-1 (aq96-rich8) returned 200 packs at 342,540 and 394,260 ticks after landing, both at six packs/min over the last 30 minutes. No hits or frozen machines at completion. The solar comparison returned at 336,840 on playground. Both plans, all 11 Lua tests, 41 Forge contract tests and the fast gate (939 passed, one skipped) passed.
Lifecycle: use a new itinerary with the updated mod. The full campaign still needs interplanetary supplies and lab feeds. No tick-zero campaign or edge flight tested.

## 2026-12-26 02:54 IST — Forge belt factory: leftovers of a load no longer hold the fleet back
- Six logistic robots left over from a load lay in the buffer chests beside the silo, from which only the silo may take. The hangar waited for four, and with six in stock nobody made any: the fleet stayed
  at 56 instead of 200 for 600,000 ticks and finished rockets waited for cargo. What no load has asked for in 9,000 ticks now goes back; what is on the list stays (`gather` in [expedition.lua](forge/belt/expedition.lua)).
Evidence: that game (map 2) continued from 1.4 million: fleet 60 to 200 by 1,466,000, and 496 packs home at 1,547,000 where the ship had brought none. One game; a round on five maps is running. All 18 Forge
test files and the fast gate (940) passed. Lifecycle: new Forge worlds; saves can be continued with it.

## 2026-12-26 02:59 IST — Forge passenger pickups and Aquilo research
- Reserve the engineer’s rocket, retry supply when it cannot be built, retain the second bus acid tap and delay automatic polar research until landfall. Improve belt crossings near patrols and wait for a quiet interval at nests.
Evidence: 12 standalone Lua scripts, four focused pytest checks, fast gate (939 passed, one skipped), rich plan check and isolated 2.1.28 games. The uranium fixture launched 140 cells at 389,520. Vulcanus made 61 packs by 113,400 and Gleba 175 by 174,600. The two tick-zero checks ended early at 344,580 and 353,880 during wrap-up, before pickup. Full-route recovery remains unverified.
Lifecycle: use a fresh scratch campaign for the changed research order and retained pipe locations. No save migration.

## 2026-12-26 03:00 IST — Forge consolidated parent branch (`design/forge-integrated`)
- Unified `design/mod-redesign` (`0958d700`, hauler/liner/larder robot-return fix + `at_once` cap), `design/forge-fulgora` (`0de96712`, Fulgora + Aquilo/nuclear/polar + campaign pickup/acid-tap/nest/patrol fixes), Pillar 2 (Nauvis planner, lab uptime, steel furnaces, prod modules, mobility gear), Pillar 3 (autonomous handoff + export-first manifest), Nauvis EM/cryogenic lab feeds (`B.lab_outer` + `import_late`), and the upstream Factorio 2.0 `orders()` manual-section-ordinal fix (`f973fb63`, preventing `request_missing_construction_materials` toggles from shifting indices and wiping Liner science requests).
Evidence: 53/53 `luac -p`, 12/12 standalone Lua suites, Pillar 3 state-machine suite, live Factorio engine probe for `orders()` section stability, 42/42 non-slow Forge pytest tests, and targeted headless Factorio regression suites (`test_forge_scratch.py`, `test_forge_save_reload.py` colony reload, `test_forge_planets.py`).
Lifecycle: new Forge worlds on `design/forge-integrated`; no save migration for worlds that already discarded acid tap locations.

## 2026-12-26 03:27 IST — Forge belt factory: three changes tried and left out, work handed over
Five maps each. Judged against rounds of the same code line; single late milestones move by up to 100,000 ticks by chance. Patches and reports lie in `data/forge-lab/helpers/<name>/`.
- **Platforms drawn by a planner** (`platform`, 1.5 million): the first platform makes 0.50 packs a second instead of 0.65 for one rocket less. Vulcanus was researched later on all five maps, by 23,000 to
  88,000 ticks. Left out as it is; not tried: `S.RATES[1] = 0.65`.
- **Concrete and steel for the colony's silo made on Vulcanus** (`concrete`): the lead of the first trials on map 1 is gone with the fleet repaired (first packs home 1,594,000 against 1,580,000). The base round broke
  off, so maps 3 to 5 have no full pair.
- **Two belts instead of three at the silo** (`silos/belts.patch`, from scratch to 1.1 million): 139 to 365 belt pieces less; the silo stands 5,000 and 23,000 ticks sooner on two maps, 21,000 to 61,000 later on three.
  **Several silos** (`silos/silos.patch`): no game ever built a second one.
- **Open:** a game on map 4 went on without a log line after 1,357,200 (`route_failed` for "iron1 refill") while one game of the round grew to 8.4 GB and Starship ran out of memory. From its save at 1.3 million it
  passes the spot with 3.9 GB. Play no more than about six late games at once there.
Lifecycle: nothing.

## 2026-12-26 04:34 IST — Forge combined campaign validation
- Merged the three histories at `1c5ef439` on `design/forge-integrated`. Code and tests match `7a069969`. No deferred experiment was added.
- Factorio 2.1.28 scratch runs `merge-1c5e-1226` and `mergecheck-1c5e-1226` finished 7/7 with 360,006 continuous samples. All five reference maps delivered metallurgic science to labs (four by 2.4M ticks, plain-1716983420 at 2,569,200). Four reached Gleba, one delivered agricultural science, none reached Fulgora. Both resupply pickups succeeded. Extra plain-1 reproduced 18 disconnected poles. Export-first reached Gleba sooner on rich-1 but delayed metallurgic science at labs by 360,600 ticks.
- Both rich-1 runs stopped advancing at Fulgora freight. The default replay matched all 42,501 samples through 2.55M. In 412/412 eligible first freight checks from 2,303,400 the absent liner's standing order reserved enough iron to prevent loading. Test releasing that reservation during staffed loading. Four reference maps produced fuel cells. Rich-3051748211 had no uranium in either search window.
- Lua syntax, all 12 standalone suites and 42 non-slow Forge tests passed. Fast gate 939 passed, one skipped. Lifecycle: validation only, no save changes. Use new scratch worlds for the merged uranium handoff.

## 2026-12-26 05:50 IST: Forge edge ship, first flights

- With `edge` on, the Aquilo ship is refitted at home, makes shells and rockets on board, takes railguns over Aquilo and flies to the solar system edge. In fixture games it arrived with stores topped up on the way (98,340 ticks, no hit). On its own stores it was lost at about 95%: the magazines ran out. It now waits at Aquilo instead of leaving short. Chain, flights and gaps: `forge/belt/EDGE.md`.
- Lifecycle: `edge` is off by default; needs new worlds and a mod update. No game from tick 0 has come near it.

## 2026-12-26 05:58 IST — Forge resumes pre-cargo saves
Rebuild the cached materials forecast if a save predates the cargo field. The unmodified rich control crashed at ahead.lua:131 on the 1.2M save. The regression test reproduced it, the fast gate passed (939 passed, one skipped), and dry26brichctrl-1 advanced past 1.21M. Update the mod on older saves, no new world required.

## 2026-12-26 06:02 IST — Shared Starship FIFO
The lab now admits at most seven games. forge/fifo.py freezes each submission and counts live processes and available RAM before admission. Duplicate refusal and ordering test passed, fast gate passed (939 passed, one skipped). The first no-camp game started alongside six others and the next waited. Use the shared worker for new jobs. No game changes.

## 2026-12-26 06:30 IST — Tick recorder and campaign profiles
Opt in with trace_ticks for state changes on every game tick. On ticks26-rich, 37,377 rows cover ticks 1–480,000 and 16,000 plans. All 1,426 gameplay events before the cutoff matched feed-b11ae-1226-rich after removing launch metadata. forge/critical.py covers the older 60-tick traces, 315 target paths over seven archived runs. Widths checked against logged ticks. Focused tests and fast gate passed (939 passed, one skipped). Use an updated mod and a new run for exact tracing. The offline profiles need no game changes.

## 2026-12-26 06:54 IST — Keep intermediate research from repeating
Only the final goal repeats, including after a reload while an older game is studying another level. The Aquilo check and fast gate passed (939 passed, one skipped). From lnseedrich1 at 2.15M after damage 7 finished, the control selected more damage levels. late26-goals-rich instead began advanced asteroid processing by 3,075,540. First electromagnetic packs reached labs at 2,976,600 vs 3,203,400, agricultural packs later at 2,517,600 vs 2,228,400. One replay pair, no general speed claim. Update the mod on existing games.

## 2026-12-26 07:36 IST — The hauler can spend its own reservation
At 2.9M in the kit replay the ship claimed 1,006 of 1,129 iron plates and its own two rockets could not start. The matched blocked26-priority-kit replay landed on Gleba at 2,933,880. Control never landed through 3.25M. From 2M, late26-priority-kit landed at 2,029,560 and delivered electromagnetic packs at 3,303,000. The goals-only arm missed Gleba by 3.7M. Rich first electromagnetic packs were unchanged at 2,976,600. Three focused tests and the fast gate passed. Update the mod on existing saves.

## 2026-12-26 07:43 IST — Clear spoiled packs from the lab belts
The first spoiled stack on a shared science lane now calls for a filtered inserter and a steel chest. The rich 6.1M replay built both outlets. The probes saw 1,054 spoiled items and no fresh packs on belts before, 38 spoiled and 845 fresh after, with 52 agricultural packs in labs. This alone does not restore electromagnetic science. Rotation checks, 43 non-game Forge checks, the fast gate (939 passed, one skipped) and the rich plan check passed. Update the mod on an existing save. Each chest holds 9,600 items.

## 2026-12-26 08:19 IST — Confirmed headless edge victories from the polar flight fixture
Nine bays, batch orders, two upgraded ammunition machines with speed modules, forward fragment guns and matching research. The fixture requires a stationary ship and a game finish. Without the shortcut filling ammunition, edge-nine26 won on playground, rich-1 and rich-4 at 576,060 / 572,820 / 572,880. Four edge tests, the rich plan check and the fast gate passed (939 passed, one skipped). Update the mod before the refit and enable edge on a fresh itinerary. Ground deliveries and research are simulated in this test. No full campaign victory yet.

## 2026-12-26 08:24 IST — Fulgora surveys again after exhausting a seam
An idle colony with no working seam can connect a new strip to its existing belt. In the both26-rich replay with lab outlets, three additional strips brought scrap mined to 433,071 and electromagnetic packs to 1,158 by 7.2M. The strip-only 6.1M replay ordered one but waited for plates. Kit encountered a full pad. Local seams are finite. Fulgora unit checks, rich plan check and fast gate passed. Update the mod on existing saves.

## 2026-12-26 08:26 IST — Make room for incoming colony freight
Count partial stacks and enable the pad's automatic removal of unrequested items only while outstanding deliveries need more slots. In padcheck26-kit the full pad blocked five units through 7.32M. From the same 7.2M checkpoint, slots26-kit completed them by 7,209,600 and restored pack production. 43 non-game Forge tests and the fast gate passed. Update the mod on existing colonies with logistic robots and storage.

## 2026-12-26 08:45 IST — Local campaign integration
The session branch combines the edge ship, exoskeleton, cargo cache, research, freight reservations, lab outlets, Fulgora refills, pad storage, FIFO and profiler. The optional courier, scarce-pack and liner experiments remain separate. Lua syntax, 49 non-game Forge tests, fast gate (939 passed, one skipped) and rich plan check passed. The integrated kit reload restored mining and reached 606 electromagnetic packs by 7,550,400. The nine-bay edge fixture won on three more maps, six overall. A campaign victory from scratch remains open. Start a fresh scratch itinerary with all four planets and edge enabled for the complete set.

## 2026-12-26 09:04 IST — Keep spoiled bioflux off Gleba’s ingredient feeds
Four spoiled items blocked the science inserter while both egg chambers ran. The new filtered outlet was ordered at 9,252,000 and built by 9,325,200. From the 9.25M rich checkpoint to 10.3M, agricultural production increased by 5,383 packs vs zero for control. Aquilo research reached 51.84% vs 16.791%. All 49 non-game Forge tests, the rich plan check and the fast gate passed. Update the mod on existing colonies. Construction needs two free tiles and the chest has finite capacity.

## 2026-12-26 09:13 IST — Collect a partial shipment when no replacement seam is available
A depleted colony uses the first-load minimum of 200 packs. From the 10.3M rich checkpoint lastload26-rich collected the remaining 231 electromagnetic packs at 10,357,860, bringing Aquilo research to 60.156% vs 51.84% in push26-rich. The local landmass had 62,626 scrap left in the survey. No campaign win. All 49 non-game Forge tests and the fast gate passed. Update the mod on existing colonies.

## 2026-12-26 10:46 IST — Forge Fulgora: overflow drains leave what the accumulators need
- A census of rich at 10.35M found 3,681 of 6,027 holmium ore destroyed in the overflow recyclers. Two drains stood above the accumulator machine and took its iron and batteries, and science waited for accumulators.
- The two upper drains now leave those two items, also in a colony that stands already. Matched replays of `b6c1b8c2`: rich 2.6M to 3.1M makes 444 packs against 242 (167 scrap a pack against 314). Kit from 2.85M has 287 against 174 at 3.2M. Fast gate passed, and a new layout check guards the order on the belt.
- Survey of rich-1, rich-4 and rich305: the way from the colony to an island of 10M to 21M scrap is 242 to 284 tiles over land and shallow oil, where rail supports can stand. None stand on deep oil.
- Lifecycle: mod update, old worlds gain too. Open: Aquilo discovery on local scrap, and a round from tick zero.

## 2026-12-26 11:40 IST — Combined branch b6c1b8c2 validated from tick zero on five maps
All five games ran to 5.3M without a crash; none discovered Aquilo. rich and rich4 delivered all three planets' science and made 766 and 829 electromagnetic packs (earlier combined starts: 471 and 895). playground did too (588), then lost its Gleba brood at about 3.24M. rich305 and plain never laid a pentapod egg. On rich, plain and playground the first Vulcanus landing lost 11–14 roboports, the substations and the storage chests; robots came with a later freighter.
A crowded pad throws unrequested goods into its trash slots, which neither the engineer nor the stock count sees, before robots can empty them. `a53e50f9` waits for logistic robots and a storage chest. Four replays from 1.3M: no goods thrown out with the fix, robots 3,600 and 6,000 ticks sooner, level after 72k. From tick zero on rich, the unfixed pad put all 11 roboports and both chests in the trash and had 36 pieces built 72k ticks after landing; the fix had 86, with robots after 15k. On playground the fix had robots after 20k. Fast gate and 49 non-game Forge tests passed. Update the mod; colonies already past their first robots gain nothing.

## 2026-12-26 17:05 IST — Forge Fulgora: the drain fix over 3.4M ticks
- Four replays to 6.0M, `0b361159` against `b6c1b8c2`. Rich from 2.6M: 2,442 electromagnetic packs against 899 (72 against 26 in 100k ticks). Kit from 2.85M: 2,201 against 839 (70 against 27). Scrap a pack 130 and 134, against 349 and 348. Kit's first 500k ticks ended at 441 against 228.
- No arm finished Aquilo's discovery by 6.0M: 54% and 67% with the fix, 18% and 27% without. Scrap now sets the pace: about 9,300 in 100k ticks, with long pauses between one strip and the next.
- Lifecycle: mod update. Open: more scrap, by a railway to a rich island (`claude/forge-fulgora-rail`).

## 2026-12-26 17:10 IST — Gleba starts on four wild eggs and its own
The engineer robs only nests with turret ground, guarded ones last, and the first egg chamber supplies the eggs for the other five. In rich305 replays to 2.3M, packs went from none to 555 (from the 1.5M save, no death) and 456 (from 1.8M, two deaths against nine). Four short Gleba maps passed: two clearly faster, two level. Fast gate and planet tests passed. Tick-zero games are still running. A yumako shortage that can starve a working colony is not solved. New colonies get the whole fix; existing ones need the mod update and keep their old build order.

## 2026-12-26 17:24 IST — Shared Forge base
`codex/forge-session-1226` keeps the Fulgora, Gleba and landing-pad fixes at `b9269693` and adds only the started-job repair from `f275b756` to the playing mod. The [consolidation record](forge/BASELINE.md) covers the diagnostics, seven reports and parked work. Offline checks passed on two saved plans, all 52 quick Forge cases and 939 fast cases with one known legacy skip. No new games or deployment. The held five-map round predates the repair. Testing all four fixes together requires a new frozen copy.

## 2026-12-26 17:30 IST — First hours of Forge: ten fixes on `design/forge-next`, based on b6c1b8c2
Fixed with replay or game evidence: a crash in mrp.lua, starter packs lost in a plain store chest, hand-made science packs that slowed building, a far well never joined up, slow arms at the benches for blue chips and structures. New: a bench for platform tiles, solar fields and furnace upgrades wait for the first platform, drills for the copper of rocket structures before the engineer leaves. The nest and liner fixes have not been seen in a game.
From the same saves at 500,000 the wait rule brings the first Vulcanus landing 39,000 ticks sooner (four of four maps), the copper drills 20,000 on average (eight pairs, mixed). Against five full games of b6c1b8c2 the landing is level: 1,331,000 against 1,329,000 on four maps, plain-1716983420 not by 1,700,000. The final commit has had no full game: fast gate, Forge tests, two plan checks and 150,000 ticks from scratch passed. Update the mod; new worlds for the early changes.

## 2026-12-26 17:52 IST — First hours merged into the shared Forge base
Merged the eleven commits through `8be13d35` onto `dff5b2b9`. The engineer keeps the safe turret approach and forgets rejected nests without losing unrelated dig targets. The regression failed before the cache fix and passed afterward. All 56 offline Forge checks and 939 fast tests passed with one legacy skip. Fresh playground, rich-4 and plain drawings passed the plan checker. Use new worlds for the opening changes. Landing time and campaign progress still need full games.

## 2026-12-26 17:52 IST — Forge compute audit
The [capacity audit](forge/COMPUTE.md) records per-game growth, FIFO delays and shared launch checks. A disposable parallel opening pair peaked at 4.03 vs 1.95 GiB with shared survey rows. Combined offline checks passed 64 Forge tests and 939 fast tests with one fast skip. Freeze the new runner and worker together for future work. The terrain change requires the new belt mod in disposable games. No active campaign was changed.

## 2026-12-26 18:01 IST — Forge compute changes integrated with the redesign
Combined the six compute PRs at `6a88cb3d` with `9022c57b`. All 68 offline Forge tests passed, with 939 fast passes including the checkout-only case check and one legacy skip. The five-map redesign round remains frozen at `9022c57b`. Use the new belt mod, cohort runner and FIFO worker together for future runs. Keep existing limits until late-game memory is measured. Deadline draining and early refill are opt-in.

## 2026-12-26 19:14 IST — Forge Operations
[Forge Operations](forge/OPERATIONS.md) routes runs through one bounded worker with adaptive or exclusive scheduling and frozen source identity. The PR base passed 81 offline Forge tests and 939 fast tests with one skip. On the local redesign build, four 360k-tick games had identical event logs and the save/reload check passed. Drain existing launchers before starting the new worker on each host. No campaign or installed mod changed.

## 2026-12-26 19:16 IST — First Forge audit fixes
Protected active runs and frozen cohorts, corrected research and placement retries, and added a separate offline Forge CI job. All 126 offline Forge tests passed both here and in a Forge-only copy. The fast gate passed 939 with one known skip. Three earlier plans passed the checker. No new game ran with these changes. Use the updated belt mod, runner and FIFO worker together in the next disposable freeze. The five-game round remains on `9022c57b`.

## 2026-12-26 20:19 IST — Archived deterministic, RL and Laya
Preserved 1,302 original files in [old-workflows](old-workflows/README.md). Forge keeps both mods, the playground and all 150 test IDs. The independent belt pilot generated identical fixtures. Offline checks passed (138 active, 938 historical with two skips). No worker, queue or save changes.

## 2026-12-26 20:21 IST — Forge cleanup
Removed dead branches and unused calculations, and shared script loading and Lua fixture execution. All 138 offline checks passed with and without the archive and planner modules. All 150 Forge test IDs and the retained 19,227-belt plan report matched the baseline. No live games or rollout. Use the new revision for future validation.

## 2026-12-26 20:41 IST — Late-game Forge memory
[Compact ore grids and bulk water scans](forge/COMPUTE.md#late-replay-capacity-on-26-december-2026) cut median peak game RSS by 25.8% across seven matched-window replays. Both batches reached three concurrent games. All events matched. Freeze the new belt mod for future games and keep long-run limits unchanged.

## 2026-12-26 20:47 IST — Labs switch research when production science runs short
When more than half the labs lack purple packs, they can switch to available research. The offline regression checks the switch, recovery and behavior without an alternative.
In paired replays from 1.2M saves on `5844e772`, rich-1 discovered Gleba at 1,272k vs 1,457k and returned from Vulcanus at 1,672k vs 1,735k. Rich-4 returned at 1,711k vs 1,717k but discovered Fulgora 28k later. One pair per map, no game from tick zero. Use a new belt mod freeze for future games or continued saves.

## 2026-12-26 22:06 IST — Host-specific long-game reservations
[Forge Operations](forge/COMPUTE.md#what-the-launch-check-does) now budgets at least 4 GiB per long game on Miniship and 6 GiB on Starship. Host reserves stay at 3 and 6 GiB. Both admission boundaries, short backfills and larger operator overrides passed. Drain games and freeze a new worker to activate the policy.

## 2026-12-26 23:40 IST — Fulgora makes twice the electromagnetic packs of the same scrap line
Three drains past the accumulators instead of one, and ten productivity modules in the plants for solution, plates and packs once a rocket is in the making. Isolated colonies to 800k ticks, packs per
100k: 83/95/89 on rich-1, rich-4 and playground become 196/189/195, scrap a pack 161/148/158 become 103/109/106. To 3M ticks 4,717/4,654/4,826 packs against 2,206/2,329/2,299. Campaigns continued from
1.5M saves to 3.4M, base a16a233a: rich-4 1,286 packs against 879 and in the labs at 2,692k against 2,782k; playground 904 against 501, first pack 21k later. rich-3051748211 never left Gleba in either.
Open: on rich-4 the first strip runs low from 3.0M on, scrap falls from 21k to 3k per 100k ticks, and a new strip is only drawn when every drill is empty. No game from tick zero.
Tried and left out: modules in all six machines (dark 14 to 25% of the time), 88 or 176 more accumulators, a plant for the accumulators. Lifecycle: mod update. The drains need a colony that is not drawn yet, the modules reach standing ones.

## 2026-12-27 00:50 IST — Desktop slot recovery
[Forge Operations](forge/OPERATIONS.md) allows one throttled slot at 93–96 °C on Starship with verified 100 °C CPU limits. Starts pause at 97 °C and can resume after three healthy readings. CPU and memory holds still apply. The console separates the adaptive target from the worker cap. Starship sensor detection and simulated heat passed, along with 87 offline Forge tests and 939 fast passes, one skip. Freeze the worker at idle and open the updated console to see the cap.

## 2026-12-27 01:20 IST — Fulgora scrap replacement and colony roboport fix

Colony pad requests now use a separate count from roboport locations. Three of four replays without this fix crashed. All five with it finished. Older saves migrate on the first colony tick.
[Fulgora](forge/belt/FULGORA.md#keep-the-scrap-moving) looks for more scrap at half the original drill count or below. Its workshop can make lightning rods after the engineer leaves.
In one replay pair per map from 1.5M saves, electromagnetic packs rose from 2,402 to 3,332 on rich-4 and 2,434 to 3,301 on rich-1 at tick 4,599,600, and from 2,684 to 4,294 on playground by 5.4M.
Rich-4 completed Aquilo research at tick 4,414,810. Its control on `d58fcb45` peaked at 75.72%. The other controls also included the crash fix. Agricultural science supply still needs investigation.
All 145 fast tests passed. Use a new belt mod freeze for continued saves and new games. These replays did not cover a start from tick zero or a flight to Aquilo.

- 2026-12-27 03:21 IST — Steam banks compare routed coal and water feeds. Nauvis sites account for trees and the belt client can scout seeds with `--maps`. All 147 fast tests and the offline steam drawing check passed. Rich-4 in-game comparison pending. Use a fresh drawing with the updated mod.

- 2026-12-27 04:19 IST — Added staged seed scouting and compact solid rows. Rich-4 drawings kept 170 engines and 28 labs, with 103 fewer surface belts and 51 fewer poles. Both passed the checker with 21 unmatched pipe runs. Starship smoke reached red at tick 96,060. 149 fast tests passed. Use the updated client and mod on fresh starts. No full seed sweep or sustained throughput result yet.

2026-12-27 05:14 IST — Forge compares connections on both eligible bus sides, turns final branches on ordinary belts and shares poles across paired inserter rows. Fast 150/150. Replaying both opening circuit rows plus their extension on plain-3820122461 passed check_plan with 8 instead of 24 opening row poles. Fresh drawings only. Starship clean27-draw1 and clean27-play1 queued for full verification.

2026-12-27 05:18 IST — Forge weights forest on the fixed spine and row sites, and charges for trunk footprints along surface belts, pipes and underground ends. Fast 150/150, four-tree route passed check_plan. Full plain-3820122461 drawing grove27-draw1 queued. Fresh plans only.

2026-12-27 05:32 IST — Mirrored assembly banks reuse centre supplies and the third belt between pairs. Six-bank dedicated-input fixture used 384 vs 576 row belts and 46 vs 54 tiles of depth, passed check_plan and fast 150/150. Fresh plans only. Full seed comparison repeat27-draw1 queued.

2026-12-27 05:37 IST — Forge compares furnace exits and moves the tap with the output on eligible lines. Offline plain-3820122461 steel replay saved 77 belts, preserved all destinations and passed check_plan. Fast 150/150. Fresh plans only, exit27-draw1 queued.

2026-12-27 06:00 IST — Forge ranks connected starter reserves and drill capacity for iron, copper, coal and stone. Checked drawings now charge for missing drills, including dropped lines. Fast 151/151. The live plain-3820122461 drawing fits 22 of 46 drills on its first two copper lines. New seed searches only, existing frozen runs unchanged.

## 2026-12-27 06:10 IST — Forge no longer cuts down its own farm on Gleba
Sent for two hundred fruit, the engineer took the nearest trees: the saplings its own towers had just planted. It now leaves every tree that is still growing. Isolated colonies to 1.5M ticks, agricultural
packs before and after: playground 1,537 and 5,212, plain-1716983420 2,614 and 6,234, rich-3051748211 145 and 3,420, rich-1 5,251 and rich-4 8,196 unchanged. Campaigns from saves at 1.5M on 7cac45f1, read while
still running to 4.6M: rich-3051748211 6,136 against 36 at 3.54M, and it goes on to Fulgora; playground 3,340 against 2,827 at 3.35M; rich-1 the same game as before at 3.86M. One run each.
Open: rich-3051748211's farm of 6 and 11 plots loses its last egg near 1.0M in the isolated colony. A start with too few eggs can still wait for ever: the first version of this fix met that on playground and made
no pack by 5.4M. No game from tick zero. Lifecycle: mod update, standing colonies gain at once.

2026-12-27 06:07 IST — Three plain-3820122461 drawings had 37 disconnected wooden poles even though the finished grid passed. Forge now retries the wire search from the destination. Long-barrier regression and fast 152/152 passed. Fresh drawings only. Exact map rerun pending.

## 2026-12-27 06:21 IST — Interplanetary supply trials integrated

[Staged kits and rotating freight](forge/belt/INTERPLANETARY.md) retain the current Gleba harvest rule. Ranked farms remain opt-in because five earlier paired colonies all made their first packs later. Industrial exports, breeding, the second scrap line, biolabs and the Aquilo armory also require explicit settings. A supplied Aquilo trial loaded four railguns. No full victory was verified. Offline integration checks and the Fulgora supply plan passed. Freeze a new belt mod before colony surveys.

## 2026-12-27 06:21 IST — Per-game CPU controls integrated

[Forge Operations](forge/OPERATIONS.md#slow-selected-games-while-they-keep-running) can throttle selected games and let slots drain on exit. A prior Miniship trial finished 360,000 ticks with the same PID across two limits and restoration. The combined offline checks cover Starship's thermal cap, long-game reservations and restoring individual games. Start a newly frozen worker after games drain to enable these controls. No live settings changed.

## 2026-12-27 12:10 IST — Forge journeys and the way to Aquilo
Merged the journey changes from `59697886`. The engineer uses the first rocket when ready, Gleba can take silo parts in the landing kit,
and the labs reserve utility packs for Aquilo. The default itinerary stays the same. Nine replays finished, one per arm and map.
Comparing the old itinerary and code with Fulgora second and the earlier v8 build, rich-4 discovered Aquilo at 4,006,486 ticks
versus 4,352,921 (order alone 4,328,227). Sampled research units out of 6,000 through 4.6M went from 4,211 to 4,853 on playground,
306 to 3,053 on rich305 and 3,165 to 3,106 on rich-1. Playground and rich-4 used later checkpoints for v8.
On rich305, electromagnetic production fell from 2,957 to 1,670. The new ten-drill rule for choosing between layouts and the
pickup readiness fix came after these replays. Use a fresh mod freeze for future games. Existing colonies keep their drawings.

## 2026-12-27 13:15 IST — Forge labs prioritize goals when packs are scarce
Merged `1caa64df` via `deee3402`. Labs reconsider goals while running repeatable research. All 188 fast tests passed.
Three replays resumed the v8VF saves at 2.9M. Through tick 4,000,000 (last sample 3,999,600), Aquilo research out of 6,000
went from 2,358 to 5,380 on rich-1, 3,008 to 3,321 on rich305 and 5,959 to 5,991 on rich-4. The frozen builds also differed
in configuration, pickups and Fulgora planning. On rich-4 the baseline discovered Aquilo at 4,006,486. The replay ended at
4,104,600 without discovery. Progress stalled at 99.684% while 212 electromagnetic packs waited on Fulgora at 3,999,600.
Separately, rich305 made 3,229 electromagnetic packs with the ten-drill rule versus 1,670 by 4.6M. The earlier tick-zero rich-4
game reached 3,747 units by 4.7M. Its repeat with the fix (`zero27-lab2-rich-4`) is running. Freeze the new mod for future games.

## 2026-12-28 03:12 IST — Forge construction work beyond the normal queue
The home planner now checks live queue length before spending an extra construction slot.
In spd28ou-new-rich-4 at tick 559,800 all 80 builders were idle with 98 sites open.
The offline regression covers two placements within a coverage survey. All 204 fast tests passed.
Use a fresh Forge freeze to measure the timing change against Wave 1. No live game changed.

## 2026-12-28 03:16 IST — Forge urgent science flights
An industrial export could override both an urgent destination and the load on arrival.
In verify27-5fe322df-rich-4 the hauler answered Gleba at 2,988,480 but returned with zero packs at 3,047,160.
Priority now lasts through pickup if the labs still need those packs, with a regular turn after two urgent flights.
All 204 fast tests passed. Use fresh freezes to measure the effect on research and polar cargo.

## 2026-12-28 03:36 IST — Forge colony loading in home orbit
In rec28-w1cfg-r4 the hauler departed for Vulcanus at 1,777,440 and opened a 22-rocket Fulgora kit in flight at 1,782,060.
Kit planning now checks home orbit and outbound orders. Hull upgrades can load alongside the kit while boarding waits.
All 204 fast tests passed. Measure arrival times in new frozen games. Existing games are unchanged.

## 2026-12-28 04:02 IST — Forge Polar turret accounting
Both rec28-w1cfg-r4 and rec28-slots-r4 collected 81 fiber and built the Polar hull, then waited for 79 more while it stood ready.
The hauler now credits installed rocket turrets on a promotable hull toward the refit supply check. Landing supplies and liner targets remain unchanged.
The regression failed before the fix. All 204 fast tests passed afterward. Verify promotion and landing on a fresh freeze.

## 2026-12-28 04:05 IST — Forge Fulgora accumulator supply
In rec28-w1cfg-r4 the colony still wanted 81 accumulators from 2,196,000 through 2,328,000 while already ordering tier-two upgrades.
Opening imports now keeps the local bank feed running and defers those upgrades until construction finishes.
The regression failed before the fix. All 204 fast tests passed afterward, including the Fulgora supply plan check. Test timing in new freezes.

## 2026-12-28 04:33 IST — Forge landing cargo already at home
In rec28-haul-packs the hauler brought 68 superconductors at 3,070,500 and ordered them again at 3,190,320 after unloading.
Hauler pickups now share the refit check's count of Fulgora supplies at home and aboard. The liner retains its separate armory target.
The split-inventory test failed before the fix and all 204 fast tests passed afterward. Measure the next pickup in a new replay.

## 2026-12-28 04:41 IST — Forge platform module orders
In rec28-slots-r4 the freighter waited 76,080 ticks after the first white packs. Only four speed modules were missing across 68 reports. Wave 1 waited 6,420 ticks and rec28-w1cfg-r4 had no wait.
The platform now keeps orders for researched modules while their machines are ghosts, then counts live requests less hub stock. The reconciliation test failed before the change and all 204 fast tests passed afterward. Measure timing in a new tick-zero game.

## 2026-12-28 04:15 IST — Forge speed work: what each gate on the way to Aquilo cost
Branch `feat/forge-speed-wins-1227`. No game has reached the Edge. With `19dc391c`, rich-4 found Aquilo at 3,729k and 3,687k ticks
(two configurations run by the recovery thread) against 3,898k in w12 and 3,736k in Wave 1, although Vulcanus, Fulgora and Gleba were
reached later than in Wave 1. Fulgora set the pace: its wide scrap line now also stands without an ancient attractor, with a speed module
in each plant that held it up (bench 383 packs in 100k ticks, 235 before the modules). The opening is still slower than Wave 1.
Fixed and seen in a game: iron ore for the silo's concrete (plain-3820122461 ordered its first platform at 923k, not 1,441k), spare gas
that stopped the workshop's refinery, the limit on far building sites that slowed rich-4. Fixed, not yet seen in a full game: silo in the
first landing kit, water of the workshop on plain-3923243918, supplies for the ship to Aquilo, biolab capture. All 205 fast tests pass.
Games run on Miniship only. Nothing is pushed. Freeze a new mod copy for the next games.

## 2026-12-28 05:02 IST — Forge supply pods and passenger pickup
In rec28-kit-r4 the empty hauler left Fulgora at 2,119,920. The engineer was ready 2,100 ticks later and boarded at 2,177,700 on another visit.
With the next planet researched and the ride funded, a supply visit can now allow local construction up to 5,400 ticks from arrival before flying back empty. Emergency retreat and boarding checks still apply.
The departure test failed first, then 16 focused and all 205 fast tests passed. Timing requires a new game.

## 2026-12-28 06:05 IST — Forge isolated accumulator quality trials
All 32 lines in rec28-quality-r4 and rec28-quality-meter delivered 396 items each into grade-specific bins.
Quality 2 reached 1,430 MJ 11,610 ticks sooner than Speed 1 with metered batteries and 41,235 ticks later at full supply.
Seven focused and 205 fast tests passed. The separate test mod leaves normal layouts and running games unchanged.

## 2026-12-28 06:06 IST — Forge Polar turnaround
With credit for installed turrets, rec28-fiber-r4 landed on Aquilo at 3,932,880. Wave 1 and rec28-slots-r4 had no landing by 4.7M. No cryogenic packs were made.
The first two return loads had their cargo aboard 79,200 and 54,780 ticks before departure while magazines remained below 2,400 in the last samples.
The home mall now forecasts spent Polar magazines in flight. The regression failed first, then 15 focused and 205 fast tests passed. Measure turnaround in new games.

## 2026-12-28 06:33 IST — Forge first shipment after passenger pickup
In rec28-unload-r4 the engineer reached home 59,760 ticks earlier than in rec28-kit-r4. The hauler left empty with 197 packs observed just before departure. First electromagnetic science reached home 176,400 ticks later than the control and 132,000 later than Wave 1.
The first shipment after boarding now accepts the existing small-load threshold of 50. The regression failed first, then 16 focused and 206 fast tests passed. Measure delivery and subsequent landings in a new game.

## 2027-01-02 16:52 IST — Tick-zero Edge record
Documented the rich-4 victory at tick 4,428,900 in the README. The frozen belt mod matched all 57 files in the published build. The victory preceded ticket cancellation. Documentation only, no runtime action.

## 2027-01-02 16:56 IST — Permission and contributor credit
Added written permission and contributor credit requirements to LICENSE and the README. Verified the public profile and issue tracker. Documentation only, no runtime action.
