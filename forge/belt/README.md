<!-- Path: forge/belt/README.md | Purpose: How the belt factory is drawn, built and enlarged, the rules it follows and how to check a design. -->
# Belt factory

The belt version of Forge. It plays a new game from the first hand-mined ore: an engineer builds a first base by hand, then a belt factory, and
swaps machines for better ones as the labs unlock them. After white science the engineer flies to Vulcanus and Gleba, builds a factory on each and sends their packs
home. Ore, plates, parts, coal and science travel by belt. The older robot-fed version
stays in [../mod](../mod).

```bash
python3 forge/forge.py demo --mod belt --ticks 600000 --every 20
python3 forge/forge.py draw --mod belt --ticks 60 --cfg '{"dump":true}'             # draw only
python3 forge/check_plan.py "${FORGE_LAB:-$HOME/forge-lab}/runs/draw/script-output/plan.json"        # follow every belt, pipe and wire
python3 forge/forge.py demo --mod belt --ticks 600000 --cfg '{"map":"rich-1"}'      # another map
python3 forge/cohort.py NAME ARMS.json --ticks 900000 --host miniship   # many worlds on another machine, as many at once as fit; --mode single: two, each at full speed
```

To watch it, load `saves/mod_playground.zip` with this mod and type `/forge {"speed": 10}`. The playground's test base is cleared and a new game
begins. Drawing the layout takes about half a minute first, while the game stands still.

`/forge {"speed": 10, "start": "base"}` keeps the test base with its robots, power, chest and research instead. The sections on the starting chest and
on less research are about that start.

## A new game

Nothing is given but what the game gives: 8 iron plates, 1 wood, a burner drill and a stone furnace. No research, no robots, no power.

**The engineer** ([hand.lua](hand.lua)) is a character without a player. It walks at the game's speed on paths from the game's own pathfinder, mines and
crafts at hand speed, reaches ten tiles, has eighty slots, and builds only from its pockets. It puts down at most ten things a second. Every decision
goes to the place with the most work for the time it takes to get there and do it; whatever lies within reach on the way is done in passing. When it
is boxed in or finds no way, it steps through after the time the walk would have taken; every time is logged as `squeeze`.

**The first base** ([starter.lua](starter.lua)) goes up in the order of `scratch.order` in [config.lua](config.lua):

1. Burner drills that drop straight into stone furnaces, one each on stone and coal early. Ore is dug by hand until electric drills are known.
2. A pump, a boiler and two steam engines. Coal comes from a chest the engineer fills: one fire to look after instead of thirty.
3. Labs fed by hand, a mall fed by hand, and a row of furnaces for steel and brick.

It earns `electric-mining-drill`, `automation`, `logistics` and what else belt-fed science needs. When the belts deliver, all of it is taken down.

**Then the belts, one thing at a time.** From there on it is the same plan as with robots (`orders.handmade`), only that every part is made in the mall and carried by
hand. One person who builds a bit of everything finishes nothing, and an iron line gives nothing until its last furnace stands. So the first step of the order that
can go on gets every part, every walk and all of the mall until it stands, but for a handful of pieces (`scratch.strict`, `rest`); only then comes the next. What a finished
step makes builds the next one: iron first, then gears, belts, inserters, science, and steel between the two halves of the science area. A step waits for nobody for ever:

- Pieces that need a technology do not hold up what comes after them, and packs are made by hand only when the step in front or one of the next two needs the labs.
- When nothing of the step could be started for half a minute, parts that lie ready are used on later steps. After two minutes the next step joins in.
- A line of poles is set on one walk, all of it at once.

While plates, gears and circuits lie about in plenty two steps go on at a time (`ease`). The second bus is built the same way, its steel first, and nothing that the way to
space can do without comes before the rocket silo: purple science, half of the military and utility rows and the last mall cells wait (`later`). What is urgent goes ahead of
any step: boilers when power runs short (without them one factory lost all of its power for good: coal is dug with electricity), wells, fresh mines and robots.

**The mall is fed by a belt loop** ([ring.lua](ring.lua), drawn by `B.ring` in [blocks.lua](blocks.lua)). One closed belt of 74 pieces runs past every machine of the mall. Iron, copper and
steel plates and bricks run into it at docks, and seven machines beside it make gears, cable, circuits, iron sticks and pipes for it. Two arms at each machine take what its batch still lacks
(the director sets their filters with the recipe, so nothing is left over when the recipe changes). The chest beside the machine stays for everything else, by hand or robot.

- One piece of the loop reads all of it; red wires stop whatever brings a thing while enough of it goes round. A wired piece of belt that runs in from the side lets in several times what an
  arm does, and stops at the very piece wanted. Belts fill the outer lane, arms from outside the inner one.
- When there is too little of a thing the oldest batches get it first. What has not been seen on the loop for half a minute is carried by hand again until a dozen go round, and so is what a
  machine has waited for longer than a minute. Of a heap larger than 300 (the silo's steel) the rest is carried as well.
- Red circuits come by a belt of their own from the tap on the bus (`D.link` in [design.lua](design.lua)), drawn after both buses so that it stands in nobody's way. The first piece of it counts
  all that lies on it, and the arm that loads it stops at what the batches in hand take and a few more: a full belt would hold a thousand red circuits that blue science needs. Nineteen times in
  twenty when a machine stood without red circuits, enough of them lay in the chest at that tap.
- What finds no way by belt goes into one chest at a free dock, which the engineer keeps filled: one visit serves every machine.
- `"scratch": {"ring": false}` draws the older mall, fed by hand alone.

Before, machines with a job stood waiting nine looks out of ten, seven times in ten for plates, gears, cable or circuits, while two thousand iron plates lay in chests a few steps away.

**A row of building parts** stands on the first bus beside the belt row: arms of three kinds, pipes, underground belts, splitters, drills, steam engines and assemblers, one
machine each with a chest that stops its arms when it is full. The mall is one line of machines fed by hand or by robots, and these few kinds are most of what it was asked for.

**Two items on one belt.** Where a row needs little of a second thing it shares a belt with the first, a lane each (`joint`). What a row needs most of
lies nearest, where a quick arm reaches it; long arms fetch the rest.

**A building camp** ([camp.lua](camp.lua)): robots that live at the mall take five thousand ticks to the second bus and back. The engineer takes them along instead: a
roboport, up to sixty robots and a chest of parts go up where most of the next step lies, and move on when little is left to do there.

**Wooden poles carry the first 18 steps** by default (`scratch.wood`), as medium ones need steel and a technology.
If the search from the wooden grid runs out of steps, try from the new block back to the grid and emit the poles in grid order.
Check the wooden grid on its own. Later poles can conceal an early gap in a completed drawing.
The engineer fells enough for the poles of a step in one go.

What else differs from a start with research:

- Coal comes to the furnaces by belt (`fires`): the line to the first boilers forks to every furnace column. Nobody carries fuel to a furnace that has a belt. Coal and ore
  share the belt, a lane each. When a line has gone electric its coal belt is cut and the engineer picks the last coal off by hand. Furnaces no coal belt found its way to become
  electric first, and until then a cold one counts for more the longer it stands.
- More arms, each with a chest, stand along the last stretch of the iron and copper belts: one plain arm hands over 0.8 plates a second.
- Red circuits go to blue science first; the chest for the mall stops at twenty until robots are known.
- A purple pack takes eight plates of steel, and everything that is built takes some too. So the steel lines get steel furnaces before anything else is upgraded (twice as
  quick, paid back in three minutes), what is built has first pick, and supply lines may be six hundred belts long.
- Electric furnaces are no quicker than steel ones. They come when three hundred plates of steel lie about.
- Inserters carry one piece at a time. A plain one hands a circuit assembler enough cable for 0.3 circuits a second, so circuit, gear and belt rows get fast ones as
  soon as those are known. The gear and circuit taps keep slow ones: what they leave on the belt is science.
- An idle mall makes parts for the next sixty pieces, as long as gears and circuits are to spare.
- The labs study electric furnaces, then robots, then the rocket silo, and the inserter upgrades after it. Those upgrades can run while the silo is being built (`path`).
- What has waited long counts for more: the last pole at the far end of a line, a part nobody fetched. Otherwise two hundred fires always come first.
- **The labs study what they have packs for.** If more than half the labs lack a required space, military, production (purple) or utility pack,
  they switch to research that can proceed. Normally they reconsider the missing pack once at least 85% of labs have one.
  If every option needs a scarce pack, the labs first try unfinished goals and their prerequisites in order. If none can start,
  they resume the previous research. When that is the repeating final goal, they check again every five seconds.
- **What waits counts for more the longer it waits**: a machine without parts, a workshop without circuits, a pole at the far end of a line. And with its load in the pockets, the way
  to a rocket that stands ready comes before everything. There is always something to build nearer by, and one rocket stood for sixty thousand ticks because of that.
- **Nothing takes parts from a rocket.** While a rocket waits for its load, what was put off (`later`), solar fields and new furnaces ask for nothing.
- The labs study what the next pieces need and what stands there locked, then the way to robots.

**Things get better in place** ([tiers.lua](tiers.lua)). The layout names the last version of everything. What cannot be made yet stands in with the best
one that can, and is swapped a few pieces at a time:

| Place | First | Then | Last |
|---|---|---|---|
| Furnace | stone, fuelled by hand | steel | electric |
| Assembler | 1 | 2 | 3, where science waits for it |
| Inserter at a tap | plain | fast | |
| Belt | yellow | | red, where a lane is the limit |
| Chest | iron | | logistic, once robots fly |
| Power | hand-filled chests | coal by belt | the second bus's spare solid fuel, then solar farms |

**Robots come as early as the labs allow.** The labs go straight for blue science and from there for robots (`scratch.path`); what they began meanwhile keeps its progress
and waits. The first pumpjack is set ahead of its turn, as crude oil is what teaches refining. When blue science runs, a small workshop ([workshop.lua](workshop.lua))
goes up near the mall: one refinery, six chemical plants and an assembler, fed by hand with engines, circuits and plates. Light oil is cracked into the gas tank that
supplies sulfur. Above 4,500 lubricant (300 engines), the lubricant tank switches on heavy cracking too. Where a pipe fits,
a pump sends gas above 3,000 to the first bus's plastic and sulfur plants. See [the oil district](OIL_DISTRICT.md) for the plumbing
and proposed expansion. Once the labs know it, a mixer beside it makes the twelve hundred slabs of concrete for the first silo and its pad. Two more machines make the blue chips for silo, pad and first rockets.
Twenty thousand units of light oil are laid by before any is cracked, and become rocket fuel in a corner of the workshop (left out where there is no room for it). Three machines of their
own near the mall make low density structures from plates and plastic; the tap chests for plastic and green circuits open further for these. The workshop makes the electric engines and
batteries of the first robots, and the two hundred electric engines of the silo, long before the second bus does; a chest beside the engine lane saves the mall from making engines one by one. The engineer sets the first
roboport and puts them in five at a time, up to sixty. The chests of the mall become ones robots can take from, and roboports go up first where chests with parts
stand: a hundred robots that see no belts build nothing. Lab speed fills the wait for the first blue pack, and quicker robots come right after the robots themselves.

**The workshop runs without the engineer.** Its chests and the one beside the silo are plain ones filled by hand at first. With `logistic-system` known they are swapped like those of the
mall ([tiers.lua](tiers.lua)): requester chests for what goes in, provider chests for what comes out, inside the reach of roboports ([fleet.lua](fleet.lua)). `Workshop.tend` says what they
ask for: as much as the engineer brought, nothing while the bench is off, and only as much at once as half of the idle robots can carry. A chest no robot sees is still filled by hand.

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
8. **Robots are scarce.** A new game has none until they are researched. The test base has 50 + 50, and none are added unless `bots` is set.

## How a design is made

Everything is drawn before the first item is placed, on one occupancy grid ([design.lua](design.lua)):

1. Rates run backwards from the science target to every lane and row.
2. A clear site for the bus is picked near the ore. On Nauvis, the survey counts trees in four-tile squares
   for placement and records individual trunk footprints for routing. The fixed bus spine gets extra weight because
   lanes cannot move around trees once the site is chosen.
   Bus, mall and block sites pay a clearing cost, so a forest remains usable when there is no better ground. At the first depth where a row fits, compare both allowed sides.
   Count one per surface belt and four per underground endpoint across all connections, plus clearing for the row and its feeds.
   Keep the preferred side on ties.
   A final outbound branch turns within the splitter footprint. Through branches, merges and mall taps keep splitters.
3. Independent solid assemblers share a central pole per pair. Three- and five-machine groups put direct inserters beside
   the poles between machines. A bank of three cable and two circuit assemblers uses four poles and keeps both transfer arms at each handoff. Consecutive groups abut, with the outer arms shifted inward for wooden pole reach.
   Labs, fluid rows, exports and incompatible arm patterns retain their original spacing. Set `compact_rows` to false for comparison.
   Compatible banks of the same output alternate facing directions. The longer bank grows first and supplies
   the centre belts. For circuits the order is output, machines, iron, copper, machines, output. When each
   ingredient fits on half a belt (6.5/s across both banks), both use the same mixed belt. With a third input,
   the outside feed between neighbouring pairs grows once, from whichever pair opens first. Each product belt
   stays separate until the bus merge. Different input sources, excess load or obstructed connections retain
   independent rows.
4. Every ore line gets a straight strip of drills with a clear way out of the patch, a furnace column, and a run to its lane.
   Furnace columns grow from the ore end. Where coal injection and the first mall do not fix the head,
   compare routes from both ends, including underground spans and tree costs. A forward exit moves the
   splitter and chest to the far end and lays the output belt with the first chunk. A return exit grows
   both belts with each chunk.
5. Water and crude pipes go in before the long belts. Runs are searched twice: once quickly, then for the fewest bends in the
   corridor that was found. Belt and pipe searches charge two extra steps per surface tile touching a trunk,
   including both underground ends. Buried tiles stay free of clearing costs. Forests remain legal when unavoidable.
   Red underground belts are used where their two extra tiles save a detour.
6. For each coal-fired steam bank, up to five distinct placements compete on the routed length of both feeds,
   including underground spans, plus water parts and nearby trees. Only the winner keeps its claims.
   With `dump` enabled, `steam_route` records both lengths in tiles.

| File | Holds |
|---|---|
| [blocks.lua](blocks.lua) | shapes: strips, furnace columns, rows, fluid rows, refineries, silo, landing pad |
| [router.lua](router.lua) | belt and pipe runs |
| [engine.lua](engine.lua) | power, robot coverage, paying for each piece, swaps and modules |
| [mrp.lua](mrp.lua) | the mall |
| [ring.lua](ring.lua) | the belt loop that feeds it in a new game |
| [control.lua](control.lua) | the director |
| [grow.lua](grow.lua) | upgrades |
| [space.lua](space.lua) | rocket cargo and the platform |
| [fleet.lua](fleet.lua) | more robots, solar farms |
| [coalnet.lua](coalnet.lua) | the drills that feed the boilers on small networks of their own, so that a short grid never slows down its own coal |
| [ahead.lua](ahead.lua) | what the way to space is known to take, gathered from surplus |
| [hand.lua](hand.lua) | the engineer of a new game |
| [starter.lua](starter.lua) | the first base, put up by hand |
| [workshop.lua](workshop.lua) | the hand-fed plant that makes the parts of the first robots and of the silo |
| [camp.lua](camp.lua) | the building camp that goes where the work is |
| [tiers.lua](tiers.lua) | the best machine known today, and upgrades in place |
| [tech.lua](tech.lua) | what is known at the start and what to study next |
| [pilot.lua](pilot.lua) | the first, robot-fed labs |
| [terrain.lua](terrain.lua) | what the ground holds, on every planet |
| [ship.lua](ship.lua), [expedition.lua](expedition.lua) | the hauler, its cargo and the journeys |
| [liner.lua](liner.lua) | the freighter that rotates among inner colonies and yields to the passenger ship |
| [colony.lua](colony.lua), [vulcanus.lua](vulcanus.lua), [gleba.lua](gleba.lua) | factories on other planets |

## How it is built

`orders` in [config.lua](config.lua) is the build as data. `full` is the quicker one; `lean` opens the road to advanced circuits first and is
picked when the starting chest is short. Asking a lane for more items a second first opens whatever feeds it, back to
the drills. Mall demand comes in bursts, so it is smoothed: an area is pulled forward only when an idle mall has waited
for its product for a couple of minutes.

Poles are pieces of their own, ahead of the machines beside them. Power lines may hang from any planned pole, and a pole must
never wait for a furnace nobody can pay for yet.

Once a construction crew is working, distant sites can free extra places in the build queue.
Only sites the robots can reach use those extra places. The planner checks the number of active sites
after each placement, even between coverage surveys. Vital work and promoted dependencies still take
priority while the engineer is home. With the engineer away every new site must be in reach.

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

Drills on bare ground are taken up as soon as the first crew of robots flies, and count no more. When a fifth of what a line once had is gone and its belt is not full all the same, a fresh
strip is drawn on what is left of the patches. It feeds the old strip from behind or, where that end is walled in, joins the belt of the line from the side. Once the engineer has left, a mine
also grows when a third of its furnaces stay without ore for half an hour while no drill waits: many are too small from the first day. One strip at a time.

Oil wells give less the longer they are pumped. When the refineries of a block stand without crude and its wells give less than they burn, the wells left over
in the field join, then the pumpjacks get speed modules, then a pipe goes to the next field.

**The target rises with research.** `climb = {per = 1 / 60, most = 3}`: every technology learnt, and every level of an endless one, adds a sixtieth of a pack a
second. A new game starts at 0.65, stands near 0.85 at MP4 and passes 1.1 with white science. The packs of the second bus aim at the square of that times
0.25, so they start low and catch up. When `speed-module-2` is known and the second bus makes processing units, every area gets another step.

## Other maps

`"map": "rich-1"` or `"plain-1716983420"` plays on other ground; the number is the seed. `rich` has the playground's own settings, `plain` is what the game offers a new
player. Biters are peaceful on both. The maps are made on first use.

### Choosing a seed

With a live Forge Operations worker, compare a list or inclusive ranges of fresh starts.
This example ranks three default-resource seeds without launching a fourth game on the winner.

```bash
python3 forge/forge.py speed-seeds --mod belt --select-only \
  --maps plain-3923243918 plain-3820122461 plain-3319576852 \
  --plans 3 --plays 3 --trial-ticks 1800000
```

1. **Terrain.** Each distinct seed gets a disposable preview. Score the distance to iron, spacing of the four starting patches,
   ore reserves, drill space, expansion ore, water near coal, oil, cliffs, water cover and trees. Keep wood within 200 tiles.
   Inside the 192-tile half-width survey, group each ore by edge or corner contact. Use the nearest usable iron patch to spawn
   and the nearest usable copper, coal and stone patches to that iron. Only other usable iron and copper patches count as expansion.
   Each patch reports tiles, amount, distance and estimated sites. Sample 3×3 footprints centred on ore on a fixed grid.
   Require at least 12 matching tiles, no other solid ore and at least `min_ore` (default 5,000) in the 5×5 mining area.
   These estimates omit obstacles and space for belts and power. Missing usable deposits receive a distance penalty.
   Score space and reserves separately against soft targets of 80 iron, 48 copper, 16 coal and 20 stone sites and
   5,000 ore per site. Give the largest deficit double weight. The full drawing checks how many drills actually fit.
2. **Design.** Draw the best 50 by default. Reject failed drawings, missing requested campuses, wiring failures and
   [plan checker](../check_plan.py) errors. Prefer the highest primary science rate, then lower estimated construction cost.
   Charge 100 cost units per missing primary drill and 50 per missing campus drill, including dropped supply lines.
   Count trees intersecting occupied tiles, parts, poles, splitters and underground ends. Measure belt and pipe tiles including
   buried spans. Estimate walking by visiting placements in drawing order with ten-tile reach. The actual engineer can visit them in another order.
   Survey each requested planet in the disposable preview. Compare connected clear plots and access to ores, fluids, vaults,
   fruit soils and egg sources. These are bounded estimates, not a demonstration that a colony works.
3. **Play.** Start the best 10 checked designs from tick zero for 1.8M ticks apiece by default. Rank by first landing,
   ride, space science, rocket launch, construction robot crew, blue, green, red and electricity, in that order.
   Reaching a milestone beats missing it, then earlier wins. Drawing costs break ties. Failed and short games cannot win.

The weights in [seed_selection.py](../seed_selection.py) are initial heuristics. The gameplay stage measures progress independently.
Use `--cfg '{"planets":["vulcanus","gleba","fulgora","aquilo"]}'` for all four colony surveys.
A range like `rich-1..1000` creates up to 1,000 cached maps and preview tickets, plus drawings and validation games.
Use Miniship for these searches. Start small to check storage and worker time. Each stage goes through Operations.
The client writes settings, run names, costs, failures and ranking to `$FORGE_LAB/scouts/NAME.jsonl`.
Repeat an interrupted command with the same name and settings to reuse exact tickets. Repeated summaries append to the log.
Use a fresh name when changing settings or mod files. Without `--select-only` the winner starts again with the normal `--ticks` limit.
Explicit `map` settings remain pinned. Keep difficult seeds such as Rich-4 in matched regression rounds.

What ordinary ground needs that the playground did not:

- Patches are small and far apart. The survey reaches 384 tiles; when no design fits, it looks out to 576, and after that for smaller designs (`shares`).
- Oil may lie beyond the 320 tiles a pipeline spans. Pumps join the pieces, each with a pole of its own.
- Up to four oil fields are tried when the nearest one cannot be reached.
- It does not work everywhere: on `plain-2` no pipe finds a way from the oil to the second bus, so that world stays with the first one and never sees a rocket.
- Trees, rocks and the wrecks of the crash site are cleared where something is to stand.

## The second bus: military and utility science

`campus = true` draws a second bus on the ground the first one leaves, near ore and oil nobody has claimed. It is built once
`campus_from` is reached (`mp4` or `research`). It has its own mines, smelters and refineries. A new game plans for 0.30 military and 0.15 utility packs a second.
The test base defaults to 0.25 of each.

- Acid and lubricant come from one plant each and reach their rows by pipe.
- Lubricant needs advanced oil, and advanced oil stops when any product backs up. Everything left over becomes solid fuel, and what
  the rockets do not take burns in a steam block. The refineries never stall and the surplus is power.
- Batteries and electric engines share a lane, half each.
- The packs travel by belt to the far ends of both lab rows and are handed on from lab to lab. Each belt forks shortly before the labs.

Research goals are a list (`goals`). When every list waits for packs nobody makes yet, the labs of a new game study whatever else is open, the cheapest first: they never stand still. A goal waits until every pack it needs is being made; the last one fills the time until then.
Only the last goal repeats. An intermediate technology is complete once its named level has finished, even when its next level remains available. An unfinished level can resume after a pause.

## Space

`space = true` adds concrete, rocket fuel, a silo and a landing pad to the second bus. In Space Age the silo research needs only red, green and blue packs.
A new game budgets 0.25 rocket parts a second (`silo_rate`), enough inputs for 20 launches in 240,000 ticks at 50 parts per launch.
A chest beside the silo (`Workshop.hopper`) is filled by hand with structures, chips and fuel from other chests, as every tap keeps half of what passes until its own chest is full.
Where there is a workshop, the line for concrete comes with the last taps. The first step opens 40% of this supply. The rest follows the platform cargo order. The mall and science have separate allowances.
Four speed modules go into the silo as soon as they are known. Launches in quick succession rely on parts stocked ahead of time.

**Steel is gathered long before the silo** ([ahead.lua](ahead.lua)). Silo, pad and two platforms take fifteen thousand plates and more. The chests at the taps of the steel and
copper lines stay open to their last slot while the belt behind the tap stands still, that is, while everybody on the bus has all he can take, and until there is enough for everything
that is drawn and not begun. Otherwise they close where they always did. The second line of the first steel lane has no tap; once its belt has backed up, three arms with chests go up
where it passes the mall. As soon as the tiles of a platform can be made, the mall makes up to thirty at a
time after everything else, from what lies beyond a thousand plates. (In eleven games those chests held nine hundred plates, half of them three to six hundred tiles from the mall, while up to nineteen thousand lay on belts and in furnaces.)

Robots load the silo, so the first roboports make the shortest chain from the mall to it, from the moment the labs are at the silo itself. When the chain drawn with the second bus runs all round it, a
straight one is added. (Two finished silos of six once stood for hundreds of thousands of ticks because no robot could reach them.)

The first rocket takes nothing but the pack the hub comes in: silo and pack come before everything else once they are known. The rest of the cargo follows as it is made, and what
rockets have taken already is struck off. All of that is the game's own automation: the platform asks for what it still misses, robots load the silo, and it launches by itself. By default a silo waits for a full rocket, so every request also
says that whatever is left is enough. The first order includes the speed modules for machines that are still ghosts. Once a machine stands, its own request takes over. Both counts exclude modules already in the hub.

The platform stands round its hub. Each arm holds an asteroid collector and a crusher; one furnace and the assemblers take the other places. Inserters stop on
a circuit condition, so the hub never fills with one product. The landing pad asks for packs, and one belt takes them to the labs.

**Ice sets the pace.** Six chunks drift past for one with ice in it. A small platform in orbit round Nauvis is passed by 2.7 of those a minute, whether four, eight or
twelve collectors look out for them. One side that caught only ice made 0.4 to 0.5 packs a second, and more assemblers changed nothing. So every collector
takes every kind of chunk, and its crusher works on whatever the hub is shortest of (`S.steer`). Once `asteroid-reprocessing` is known, spare chunks of the
other kinds are turned into ice.

**It grows round the same hub** (`S.SIZES`), and nothing that stands is taken down or stopped for it:

| Size | Assemblers | Tiles | Packs a second, measured | Tiles for one more pack a second |
|---|---|---|---|---|
| 1 | 2 at the hub with speed modules | 99 | 0.65 | |
| 2 | 5 at the hub, a third arm | 169 | 1.3 | 110 |
| 3 | speed modules in all of them | 205 | 1.45, with reprocessing 1.65 | 100 to 240 |
| 4 | and a line of 4 | 361 | 2.4, needs reprocessing | 210 |

Counting the 60 tiles in its starter pack, a second platform of the second size takes 175 tiles for one more pack a second, about the same. (Before, with one kind of
chunk an arm and nothing but more platforms, it was 450.)

The line on the fourth side has two belts between two rows of assemblers, with one kind of thing on each lane: ice, carbon, plates, and the packs that ride back to
the hub. `tests/forge_decks.lua` follows every lane.

**The freighter goes first.** One silo serves both, and every rocket and tile for a larger platform is one the freighter waits for. In a game where the platform grew at once
it made 1.33 packs a second instead of 0.66, but green ones came at 0.75 and blue ones at 0.5: the study went no faster, and the freighter had half the loads. On another map it
waited three hundred thousand ticks. So a platform grows when the freighter stands, no journey needs the rockets, the labs run short of white packs, and its steel comes
together within a quarter of an hour. A second platform is only begun when none can grow
(`platforms = 4` in a new game).

## Other planets

`planets = {"vulcanus", "gleba"}`: once white science lands, the labs learn thrusters and the way to the next planet.
By default, discovery research follows the landing order. Explicit research goals keep their own order. For Aquilo use `{"vulcanus","fulgora","gleba","aquilo"}`:
electromagnetic packs are made slowest, and with Fulgora second they begin about 370,000 ticks sooner.

Switches of the journeys, all on by default: `silo_kit=false` sends Gleba's silo after the landing, `crew_first=false` lets the hauler
alternate between colonies while the engineer waits, `export_first=true` keeps the engineer until a second rocket can be built,
`utility_far=false` spends utility packs on anything before Aquilo is found, `pace=false` leaves the structure and utility rows to the
general search for bottlenecks and `modules_wait=false` allows second-tier modules before the last inner landing.

**The freighter** ([ship.lua](ship.lua)) is a second platform that makes its own fuel from asteroids. The first one is as small as it can be, because every tile costs twenty
plates of steel and a fiftieth of a rocket: 314 tiles instead of 488.

- *No tanks.* The hub keeps the fuel as ice, carbon and ore, and two chemical plants pump straight into the thruster. That is a third of what it could burn, and the ship is nearly as fast
  as the old one: a full thruster gets half as much out of its fuel, and drag grows with the square of the speed. In flight more chunks come in than it burns, so it may leave with
  little (`REACH`).
- *Turrets beside the hub.* Eight, four on either side. Two of them have an arm of their own straight from the hub, two hang on a belt of five tiles beside the collectors.
- *Pace.* The hub puts its speed on the circuit wire, and no carbon goes into the fuel above 80 km/s. Faster, the guns have too little time and the panels cannot keep up.
- *Accumulators.* Seven panels carry the average load and four accumulators the peaks, when three crushers and all plants run at once.
- *Four furnaces* with a magazine machine of their own, past the hub: ten magazines in a thousand ticks from ore alone, twice what the guns take over Vulcanus. With one furnace
  and its plates in the hub, the colony below took the plates and the ship hung there until its guns were empty.

`plan(true)` is the same ship grown: four more turrets and three more panels for the weaker sun over Gleba, 377 tiles, nothing taken down. It grows once the first colony has its silo, with what
flies along anyway, and goes to darker places only then.

On the flight bench this ship lost one furnace in 86 legs with `physical-projectile-damage-4` and nothing in 36 with `-5`; the old one nothing in 105. With six turrets it was a piece in
about every twelfth leg. It comes over Vulcanus with 500 magazines or more and home with 180 or more. In flight it uses 1.8 MW, 3.5 at the most; the panels give 1.26 at Nauvis, 1.9 on the way and 2.5 over
Vulcanus. (Without anything from home it still comes back, with 117.) The accumulators run empty near Nauvis; then its machines slow down, and no turret has missed a magazine. The grown ship lost nothing in 21 legs to Gleba and back.

**A journey** ([expedition.lua](expedition.lua)):

0. Its tiles and parts are made and laid aside from the moment the first platform goes up, not when the labs know thrusters. No poles: a platform is one electric network from end to end, and only what runs underground needs deck above it.
1. The colony is drawn from orbit, so the first flight carries exactly what it takes, in the order things are built in, as far as the hold allows.
2. The engineer loads the rockets by hand, each with whatever mix it lifts. A silo alone loads one kind of thing at a time.
3. With empty pockets the engineer rides up and flies along. The landing pad comes down first, the engineer beside it.
4. From then on robots run home, and the freighter shuttles: out with what the colony misses, back with its packs.
5. When the first packs are home and the colony has nothing left to build, the engineer rides up from there, packs at home and flies to the next planet.

The first rocket of a round carries what the next pieces in line lack, then come small orders, and heavy ones last, because the ship may leave before all are loaded:
what holds a colony up is usually a few circuits, or plates for forty belts. The parts of the colony's first rocket are ordered with its silo, not after it. Over a colony the freighter waits while
packs are still going into a rocket: ten robots take twenty thousand ticks for a thousand.

**Two ships.** The first one is a hauler: the drawing of the freighter with two cargo bays, 99 slots instead of 59. The engineer rides on it, and it carries everything the colony begins with but
the material of its rocket silo (13 rockets); that is its second load (14 more). When this is on its way, a freighter of the plain size is built round a hub of its own: the game asks for its parts by
itself. When another inner colony is running, the liner chooses its next stop at home. An unfilled load gives other colonies a turn.
Use `recurring_liner=false` for the original fixed route.

The engineer reserves the current rocket load while fetching parts. After 15,000 ticks without a shipment the hauler can repack the waiting loads.
After 60,000 ticks without progress it can defer missing supplies. The landing pad is always required.
See [interplanetary supply trials](INTERPLANETARY.md) for orchard selection, optional industrial pickups and the Aquilo armory.

The engineer starts packing the next colony kit when the hauler is in home orbit and has no outbound order.
For a dim planet the hauler can load the kit while its larger hull is being built. The rockets carry outstanding hull parts in addition to colony supplies.
Boarding still waits for the upgrade to finish or its 150,000-tick allowance to expire. The engineer leaves home only when every mall chest can take orders from robots, which needs `logistic-system`.

A rocket lifts a ton, and that is what a journey costs most of. It takes 100 belts, but plates and gears for 1,000. So belts and pipes are made on the spot by hand, and
on Gleba two machines beside the water pipe mix the concrete for the silo from bricks. A silo is of no use before its last part is there: when a colony lacks
nothing else, the freighter waits for the whole load.

**Loading is the game's own work.** Everything a colony needs stands on the list of the hub, and the silo has "Automatic requests from space platforms" on: robots fill the rockets, and small
orders share one. Three rules keep that going. An order never asks for a fuller rocket than what robots see at home can fill, or it would not begin. Two buffer chests beside the silo gather
the next load while the freighter is away, since the parts lie two to four hundred tiles off and carrying them was two thirds of all loading. And the ship leaves when nothing has come for
5,000 ticks and nothing is on its way. Supply flights must have useful cargo or a science pickup. For a passenger, the hauler checks the pad, silo inputs and assembled parts before departure. The liner yields the passenger rocket. If the next planet is known and the passenger rocket is funded, an empty hauler on a supply visit can stay up to 5,400 ticks from arrival while the colony puts the delivery to work. A retreat still takes priority. If a colony temporarily loses readiness during an early pickup, the hauler keeps the booking for up to 18,000 ticks. Launch waits for readiness to return. If the ingredients run short in flight, the hauler can go home for supplies and retry the pickup. While the engineer is at home, they load the rockets by hand.
A manual rocket can spend the stock set aside for its own hauler. The liner also lends its share while it is away. Ordinary home construction cannot draw on either reservation.

Refined concrete and barrels of lubricant take a fluid, which the mall has none of. One small machine each hangs on a pipe of the second bus.

**A colony** ([colony.lua](colony.lua)) is a second factory with its own ground, queue, power and stock. It has no mall. Every part comes through the landing pad, except
what only that ground can make; the pad also hands the parts for the next rocket straight to the silo beside it.

| | Vulcanus ([vulcanus.lua](vulcanus.lua)) | Gleba ([gleba.lua](gleba.lua)) |
|---|---|---|
| Pack | metallurgic | agricultural |
| Power | solar fields | four boilers on jellynuts, one solar field |
| Made on the spot | foundries, big drills, tungsten carbide | biochambers, nutrients, eggs from nests |
| Works | four foundries on lava, coal, calcite and tungsten by belt | eight biochambers along one belt that never stops |
| Trouble | demolishers: nothing stands on their rounds, belts across them are mended | everything rots, and eggs hatch: what nobody takes is burnt |
| Packs a second | 0.37 | 0.2 to 0.35 |
The two short bioflux belts on Gleba end at filtered inserters. The colony plans a second inserter and a steel chest opposite each arm when it draws the site, where land and space allow. It retries missing drains if spoilage blocks the pickup tile. The new arm removes only spoilage.


[Fulgora](FULGORA.md) is available as an additional destination. Its scrap belt feeds local rocket parts and electromagnetic science. The return path currently ends at the Nauvis pad.

[Aquilo](AQUILO.md) adds a uranium mine, a freighter refit with rocket turrets and optional solar comparison, and a heated cryogenic colony. Include it after the inner planets.

[The solar system edge](EDGE.md) is where the game is won. With `edge = true` the labs study on to it after Aquilo, and the ship that went there gets railguns for the last journey
([edge.lua](edge.lua)). The document lists what is still missing.

**Into the labs.** Metallurgic packs share the belt of the white ones, agricultural packs join the belt of the military or utility ones. Each kind keeps a lane to
itself, so one that no technology asks for cannot hold up the other. Research that has waited three minutes for a pack from another planet steps aside for ten.
A filtered inserter drains spoiled agricultural packs from the last belt tile at each lab row. It empties into a steel chest with room for 9,600 spoiled items. The chest will need emptying in a longer game.

`{"bench": "planets"}` starts with silo, pad, power and endless chests at home, for trying the journeys alone.
Its initial space and MP4 grants at tick zero cannot end the test. Use an earned milestone for
`stop_at` or let it run to `max_ticks`. Planet discoveries follow `learn_at` (default 600 ticks)
independently of the 60-tick rocket refill.

## The starting chest

This section and the next one are about `"start": "base"`.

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
/forge {"speed": 10, "start": "base", "kit": "small"}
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
/forge {"speed": 10, "start": "base", "known": "none"}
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
- A new game also has `share = 0.5, most = 60`: whenever nothing else is to be built, two more fields go up, until they give half of what the factory draws.

## Measured

A new game with nothing given, 2.1.28, in peaceful mode; nothing is built against biters. 216,000 ticks are an hour.

**On the way to other planets**, played to tick 1,900,000. Runs, with those of the rounds before, are in
[belt_space_first_20261224.json](../../docs/overhaul/evidence/belt_space_first_20261224.json).

| Map | Blue science | Silo stands | Platform in orbit | White science | Freighter built | Lands on Vulcanus |
|---|---|---|---|---|---|---|
| playground | 493,000 | 972,000 | 1,014,000 | 1,083,000 | 1,302,000 | 1,461,000 |
| rich-3051748211 | 513,000 | 1,022,000 | 1,044,000 | 1,188,000 | 1,449,000 | 1,598,000 |
| rich-1 | 442,000 | 1,002,000 | 1,151,000 | 1,215,000 | 1,578,000 | 1,696,000 |
| rich-4 | 517,000 | 1,193,000 | 1,215,000 | 1,275,000 | 1,602,000 | 1,733,000 |
| plain-1716983420 | 527,000 | 1,245,000 | 1,264,000 | 1,351,000 | | |

One change in the order of errands moves these by up to a fifth in either direction. No colony had sent packs by the end: it takes four or five loads from home before the first one, and a
round trip with its loading is about 100,000 ticks.

**The older order**, to mining productivity 4 first and one step at a time only until robots flew, on the playground. Runs are in
[belt_from_scratch_20261223.json](../../docs/overhaul/evidence/belt_from_scratch_20261223.json).

| | Default (0.65) | Only the first bus, rate 0.7 | Other layout, 0.65 | Rate 0.6 |
|---|---|---|---|---|
| First technology on belt-fed packs, `automation-2` | 447,582 | 429,404 | 447,811 | 413,350 |
| Blue science | 605,220 | 594,120 | 626,070 | 608,130 |
| Second bus begun | 770,910 | | 801,900 | 817,860 |
| Robots | 1,218,600 | | 1,177,800 | 1,261,500 |
| Military and utility science | 1,259,070 | | 1,296,900 | 1,329,630 |
| MP4 | 1,570,830 | 1,202,670 | 1,615,650 | 1,823,850 |
| White science lands | 1,572,960 | | 1,704,240 | 1,783,560 |
| A technology on all six packs | 2,356,304 | | 2,767,643 | |

The first two columns are the final code. The other two ran just before the last few fixes and never studied `inserter-capacity-bonus-2`.

The engineer walks some 220,000 tiles and puts down 22,000 pieces by hand on the way to white science. Now and then it is boxed in between machines and steps
through: 57 times in the default game, 8 times without the second bus.

The exoskeleton is studied right after the rocket silo and worn as soon as it is made. Its parts stand behind everything that is in line to be built. Each piece has a fixed place in the
armor (`GEAR_AT`, hand.lua), the armor flies along, and what is lost is made again.

**With the test base** (`"start": "base"`). Runs are in [belt_runs_20261223.json](../../docs/overhaul/evidence/belt_runs_20261223.json).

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

With the test base and less research at the start, full starting chest unless noted. Runs are in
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

## Survey memory

Terrain queries use cumulative counts and ore amounts. A row with no new tiles has the
same cumulative values as its predecessor. The grids expose those rows to the router
and strip search by reference, so readers must treat **all grid rows as immutable**.
Ore counts and amounts share a column map. For an x boundary `i` in survey
coordinates, `grid.columns[i]` counts occupied columns strictly to its left.
This keeps rectangle sums exact across gaps and at the last tile. Only the
per-resource grids use these indices. Blocked and combined resource grids
keep their original coordinates for direct router reads. Each survey still
scans the current surface and builds fresh grids.

The survey counts water in 16-tile runs from left to right, row by row.
It skips dry runs, expands full runs directly and requests individual tile
objects only for mixed runs. Preserve this order for pump ties and the
Vulcanus pool sampler. See the [late replay tests](../COMPUTE.md#late-replay-capacity-on-26-december-2026).

The offshore pump search considers the same water tiles in order. It skips a
tile when all 25 tiles around it are blocked. The candidate pump and its outlet
each move at most one tile, so none of those orientations could reach a clear
outlet. The search reuses one placement query per call and copies the winning
coordinates into a separate record.

On Miniship on 26 December 2026, one game per build per map from tick 0 through 18,000
with `{"start":"scratch","dump":2,"stop_at":"none","report_every":600}` gave these
Factorio process peaks. The control was `dff5b2b9`, one update thread, glibc huge pages.
Only the terrain module differed. Plans, step bills and complete event files matched
byte for byte within each pair, and all three plans passed the checker.

| Map | Control peak MiB | Shared rows MiB | CPU seconds, control → shared |
|---|---:|---:|---:|
| Playground | 1,182 | 728 | 22.87 → 20.51 |
| rich-1 | 2,008 | 1,082 | 44.37 → 36.66 |
| plain-1716983420 | 2,855 | 988 | 54.03 → 48.94 |

The separate `liner27-base-rich` save replay reported ticks 3,303,600 through
3,339,000. Its 73 event records matched and peak RSS barely changed (512 → 506 MiB).
Other jobs shared the host. Opening peaks cannot size a full campaign.

## Checks

`check_plan.py` follows every belt from drill to consumer, every pipe from well or pump to machine and every wire from the start grid.
It fails on overlapping belts, broken underground pairs, inserters over belts nothing reaches, coal on ore belts, mixed fluids, pieces
drawn twice, unpowered machines, loose poles and pumps too close to build. Each of these once stopped a real run. Run it after any change
to the drawing code; `{"campus": true, "space": true, "dump": 2}` draws everything.

`{"start": "base", "campus": true, "space": true, "bench": true}` builds only the second bus from unlimited parts. White science lands near tick 220,000,
which takes about four minutes.

| Test | Proves |
|---|---|
| `tests/test_forge_check_plan.py` | the checker catches those breaks |
| `tests/test_forge_placement_lua.py` | rejected placements release their claims, crude joints avoid other fluids and heat routes cross tile zero |
| `tests/test_forge_director_ticks.py` | repeated research scans agree with a reload, scratch probes tolerate missing networks and the planets fixture runs to an earned stop |
| `tests/test_forge_mall_ring.py` | the mall's loop is closed, every arm reaches from something to something, wooden poles and wires reach everything |
| `tests/test_forge_save_reload.py` | a world saved in the middle of its build carries on identically: with all research, with none, in a new game, and with the engineer on Vulcanus |
| `tests/test_forge_space.py` | the platform builds itself from cargo, lands science and grows once |
| `tests/test_forge_ahead.py` | steel is gathered from a standing belt only, and no longer than something known still takes it |
| `tests/test_forge_tech.py` | a start without research earns its first technologies, and a normal start keeps its own |
| `tests/test_forge_scratch.py` | a new game starts with the game's own items and gets to drills, assemblers and steam power by hand |
| `tests/test_forge_refill.py` | mines whose ore runs out are replaced before the line dries up |
| `tests/test_forge_planets.py` | both colonies make their packs and ready a rocket; both buses fit two maps nobody tuned them for |
| `tests/test_forge_edge.py` | the edge ship's deck, belts and cones, its research, and the journey from home by Aquilo to the edge |

Whatever goes into `storage` must be plain data: frames keep their methods in a registered metatable for that reason.

Things the game does that cost a run each:

- "Read entire belt" on a closed loop counts every piece on it, with belts running in from the side too (2.1.28).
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
- What a character crafts by hand does not count towards technologies that wait for an item to be crafted ("craft 50 gears"). The engineer credits them itself.
- A character without a player walks, mines and crafts like any other, but the pathfinder gives up on long ways. It walks in legs of 60 tiles.
- A small pole taken down can cut off a whole mine that hung from it. Poles of the first base stay, and whatever loses the grid is wired up again.
- An engineer who tidies its pockets into store chests and refills them at every tap empties the taps for ever: 7,000 belts in one world, and no green science.
- An inserter whose filter is set after it was built has already picked up something else, and may hold it for ever. Filters belong on the blueprint.
- The same goes for an inserter that serves two items: full of one, it keeps the other away. On Gleba every item has an arm of its own.
- Bioflux and nutrients do not burn in a heating tower. Nutrients rot, and rot burns.
- A platform may not enclose empty space, and a collector's mouth must hang over it.
- A hub does not let go of a character without a player. An empty pod goes down, and the engineer stands where it landed.
- Demolishers doze wherever they are until a player comes near. They walk fixed rounds and heal faster than 49 turrets hurt them.
- Undergrounds do not pass beneath lava.
- A cut boompuff blows up in the engineer's face.
- A steam engine has an open end. A water pipe that touches it fills with steam: one refinery block never made a drop, and that world never flew.
- A silo loads nothing for a hub that is nearly full, and a freighter without a free slot cannot store the magazines it makes.
- Over Vulcanus the guns take about five magazines in a thousand ticks. The freighter used to wait there five minutes on every visit for packs nobody had made yet.
- A freighter that ran out of magazines in mid flight lost up to 120 pieces; one with full guns never more than eleven. What it leaves with counts for more than the number of its guns.
- Robots bring four of a thing when one is ordered. What is over a rocket's weight stays in the loader's hand until the next one.
- A pipe beside another pipe joins it, whatever flows in it: crude in the water kept a whole workshop from starting.
- A pipeline of a hundred short branches still counts from end to end. One small workshop more made it too wide, and every refinery on it stopped.
- What stands in an assembler when its recipe changes comes out with everything else. A finished rocket silo once went into the chest for raw parts that way.
- A rocket silo takes a thousand plates of steel at once, about what all chests of the mall hold together. Waiting for the whole heap before the machine was set to it
  held up everything for up to 200,000 ticks; now it starts with 400.
- Leftover coal on an ore belt stops half of it for ever once nothing burns coal any more, and all of it when the drills on the other side run dry. No gears, no science, for
  350,000 ticks.
- All steam engines share the load evenly. Fuel that must be burned needs a block large enough to burn it when the factory is quiet.
