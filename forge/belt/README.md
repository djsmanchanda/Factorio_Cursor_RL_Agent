<!-- Path: forge/belt/README.md | Purpose: How the belt factory is drawn and built, the rules it follows and how to check a design. -->
# Belt factory

The belt version of Forge. Robots build, and carry items only for the mall. Ore, plates, parts, coal and science travel
by belt. The older robot-fed version stays in [../mod](../mod); it is the only one that reaches a rocket so far.

```bash
python3 forge/forge.py demo --mod belt --ticks 600000 --every 20
python3 forge/forge.py draw --mod belt --ticks 60 --cfg '{"dump":true}'                        # draw only
python3 forge/check_plan.py data/forge-lab/runs/draw/script-output/plan.json                   # follow every belt and pipe
```

## Rules

1. **Ore is for mining.** A patch holds drills, their belts and poles. Furnaces, boilers and everything else stand off it.
2. **Belts carry production.** Requester and provider chests exist only in the mall and at the taps that feed it.
3. **One area feeds at most three others** (`fan`). When more areas need an item, a second producer with its own lane is drawn.
4. **Taps are splitters.** One branch ends in a passive chest for the mall, the other runs on. The mall does not count towards
   rule 3. Taps carry construction materials and precursors, never science.
5. **Sized from the target.** `rate = 1` pack of each colour a second fixes every lane, row, furnace column and drill strip.
   The figures match a standard calculator: 72 iron, 29.2 copper, 12.3 circuits, 4.83 advanced circuits a second.
6. **Full size on paper, partly filled on the ground.** Areas are drawn complete and opened piece by piece.
7. **Robots start it, belts take over.** Two iron clusters, one copper cluster and two steel cells of drill, furnace and chest
   feed the mall until the belt lines run. The clusters stand on ore reserved for later strips, so they are always taken down.
8. **50 + 50 robots.** None are added.

## How a design is made

Everything is drawn before the first item is placed, on one occupancy grid ([design.lua](design.lua)):

1. Rates run backwards from the science target to every lane and row.
2. A clear site for the bus is picked near the ore. Rows are placed down both sides. Inputs branch off through splitters and
   cross other lanes underground.
3. Every ore line gets a straight strip of drills with a clear way out of the patch, a furnace column, and a run to its lane.
   Furnace columns grow from the ore end, so each chunk of four works as soon as it stands.
4. Water and crude pipes go in before the long belts.

[blocks.lua](blocks.lua) holds the shapes, [router.lua](router.lua) finds belt and pipe runs, [engine.lua](engine.lua) handles power,
robot coverage and paying for each piece, [mrp.lua](mrp.lua) runs the mall, [control.lua](control.lua) is the director.

## How it grows

`order` in [config.lua](config.lua) is the build as data. Asking a lane for more items a second first opens whatever feeds it, back to
the drills. Mall demand comes in bursts, so it is smoothed: an area is pulled forward only when an idle mall has waited
for its product for a couple of minutes.

Far roboports get a buffer chest. Logistic robots stock it four items a trip, so construction robots make short hops.

## Measured

Start save, 2.1.28, no arguments: MP4 at tick **496,950**. Four copies with timing nudged: 489,583, 491,580, 492,942 and 499,590.
The robot-fed version needs 672,750. Runs are in
[belt_runs_20261223.json](../../docs/overhaul/evidence/belt_runs_20261223.json).

Finished, it makes about 70 iron, 28 copper, 9.9 steel and 4.75 advanced circuits a second, and 1.2 red, 1.0 green, 0.9 purple and
0.6 to 0.85 blue packs. Blue is the pack that still misses 1 a second.

Building takes most of the time: research starts near tick 270,000 and the last piece stands near 430,000. The mall and the fifty
construction robots set that pace, not ore.

Not done yet: the rocket, maps other than the start save, and refilling a strip whose ore runs out.

## Watching it

Load `saves/mod_playground.zip` with this mod and type `/forge {"speed": 10}`.

## Checks

`check_plan.py` follows every belt from drill to consumer and every pipe from well or pump to machine. It fails on overlapping
belts, broken underground pairs, inserters over belts nothing reaches, mixed fluids and pumps too close to build. Each of these
once stopped a real run. Run it after any change to the drawing code.

`tests/test_forge_save_reload.py` saves a world in the middle of its build, reloads it and checks that both build on identically. Whatever
goes into `storage` must be plain data: frames keep their methods in a registered metatable for that reason.
