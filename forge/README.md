<!-- Path: forge/README.md | Purpose: What Forge is, how to run it, how it plans, and what has been measured. -->
# Forge

Forge is a Factorio 2.1.28 mod that builds a factory by itself, from the repository's start save to
mining productivity 4 and a rocket launch. All planning runs **inside the game**. There is no Python
controller, server, RCON or port. One world is one single-threaded process.

It replaces neither `factorio_mod/` nor the Laya runner in place. Those stay as they were until you decide to
retire them.

## Run it

```bash
python3 forge/forge.py demo --ticks 400000 --every 20      # one world, prints a timeline
python3 forge/tl.py demo 20 -p                             # production rates and power flow of a finished run
python3 forge/evolve.py e1 --workers 12 --minutes 60       # evolve the policy on parallel worlds
```

`FORGE_LAB` (default `data/forge-lab` in the main checkout) holds the private engine copy under `runtime/`, one
directory per run and the evolution archives. `--cfg '{"px":18,"py":18}'` overrides any value in
[config.lua](mod/config.lua).

To watch it, load `saves/mod_playground.zip` in a 2.1.28 client with this mod enabled and type `/forge` (or
`/forge {"band_halves":2}`). Without that command, or a test argument, the mod does nothing.

## Rules it keeps

- Everything is a blueprint ghost, paid for with real items and built by robots. Nothing is spawned.
- The robot count stays at the kit's 50 + 50. It is logged at the start and in every report.
- Only the start network's contents are used. The save's player character also carries items. They are never
  touched, and that character's own robots are switched off.
- Changing a flexible assembler's recipe returns its contents to the requester beside it by script, the way a
  player would by hand. Whatever does not fit is spilled and marked for the robots.

## How it plans

| File | Role |
|---|---|
| [terrain.lua](mod/terrain.lua) | Ore, water and cliff grids, so any footprint test is constant time |
| [lattice.lua](mod/lattice.lua) | One 42x47 grid for everything. Modules get robot and power coverage by construction |
| [mrp.lua](mod/mrp.lua) | Explodes the build queue into batches for flexible assemblers; standing orders for dedicated lines |
| [band.lua](mod/band.lua) | Belt band: copper ore to cable to circuits to advanced circuits, plus belt-fed boilers |
| [fluids.lua](mod/fluids.lua) | A* for pipes and belts, oil strip |
| [rocket.lua](mod/rocket.lua) | Advanced oil, lubricant, acid, processing units, fuel, concrete, silo, launch |
| [control.lua](mod/control.lua) | Siting, funding, power balance, growth ladder, telemetry |

Four ideas do most of the work:

1. **Direct insertion.** One drill feeds one electric furnace almost exactly, so a mine cell needs no belt.
2. **No fixed mall slots.** Any flexible machine makes whatever the queue is short of.
3. **Robots are the scarce resource.** 50 logistic robots limit bot-fed science to about 0.2 packs/s. Coal,
   copper and circuits therefore move by belt or direct insertion, and robots only fly full loads.
4. **Reserve scarce ground first.** The band, coal, steel and oil claim their ore before anything flexible does.

## Policy search

`evolve.py` treats the configuration (grid offset, build order, capacity multipliers, reinvestment) as a genome.
Cost is the tick MP4 completes, or a projection from the slower of two rate windows. A projection is labelled as
such and is not a result: rerun a winner to completion before quoting it.

## Limits

- Tuned on this one start save. Other maps are untested.
- One oil strip holds five refineries, which caps plastic at roughly 4 per second.
- Science settles near 0.2 packs/s per colour. The 1/s goal needs purple science's steel, stone and rails on belts too.
