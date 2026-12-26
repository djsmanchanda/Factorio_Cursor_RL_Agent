<!-- Path: forge/README.md | Purpose: What Forge is, how to run it, how it plans, and what has been measured. -->
# Forge

Start new work from `codex/forge-session-1226`. The [shared base and evidence](BASELINE.md) identify the merged fixes, the frozen comparison build and the experiments still on separate branches.

Forge is a Factorio 2.1.28 mod that builds a factory by itself. The goal is to reach space and other planets in as
little game time as possible. All planning runs **inside the game**. There is no Python
controller, server, RCON or port. One world is one single-threaded process.

It is the repository's current implementation. `factorio_mod/` and the Laya runner are the previous one and stay as they were.

There are two factories. [belt/](belt/README.md) moves everything by belt and uses robots only to build and to feed the mall; it is the
one being developed, and plays a whole new game from hand-mined ore to white science and on to Vulcanus and Gleba. `mod/`, described below, feeds production by robot. Run the belt factory with
`python3 forge/forge.py demo --mod belt --ticks 600000 --every 20`.

## Run it

```bash
python3 forge/forge.py demo --ticks 400000 --every 20      # one world, prints a timeline
python3 forge/tl.py demo 20 -p                             # production rates and power flow of a finished run
python3 forge/evolve.py e1 --workers 12 --minutes 60       # evolve the policy on parallel worlds
python3 forge/events.py demo                               # which events the log holds, with their fields
python3 forge/events.py demo milestone,step --last 10      # a few rows of it, cut short
```

`FORGE_LAB` (default `data/forge-lab` in the main checkout) holds the private engine copy under `runtime/`, one
directory per run and the evolution archives. `--cfg '{"px":18,"py":18}'` overrides any value in
[config.lua](mod/config.lua).
If several arms request the same new seed, one creates it under a per-map lock and the rest reuse the completed zip.

To watch it, load `saves/mod_playground.zip` in a 2.1.28 client with this mod enabled and type `/forge` (or
`/forge {"band_halves":2}`). Without that command, or a test argument, the mod does nothing.

## How fast, and how many at once

One world is one process with one update thread, whichever factory it runs. Measured on 8 cores / 16 threads
([forge_threads_20261224.json](../docs/overhaul/evidence/forge_threads_20261224.json)):

| Update threads for one game | 1 | 2 | 4 | 8 | 16 |
|---|---|---|---|---|---|
| Forge at tick 660,000, ticks a second | 2,457 | 2,398 | 2,387 | 2,252 | 2,004 |
| A very large base, played by hand | 36 | 45 | 48 | 48 | |

Factorio can share out belts, power and fluid networks, but not the mod's script nor the inserters, and those are most of a Forge tick. So more threads only help
very large bases. (`max-threads` in the game's settings is about drawing the picture and does nothing without a window.)

`cohort.py --mode` picks how many games run at once:

| Mode | Games at once | Each game | All together |
|---|---|---|---|
| `single` | 2 | about 90% of its speed alone | 4,400 ticks a second |
| `many` (default) | initial estimate from available RAM and game_gib, up to 12 on this host | half of it | 12,000 to 14,000 |

Use a fresh cohort name for each submission. The worker [streams completed game logs](result-collection.md)
and retains one summary per arm, including crashes. Inspect `cohorts/NAME.partial` for progress.
Only a complete sweep publishes `cohorts/NAME.json`. Use `--wait` to collect an existing run.

Direct games lock their run name while staging and playing. A completed direct run can be replaced.
FIFO names remain reserved by their job records. The direct CLI returns the engine exit status,
124 for a timeout, or 128 plus the signal number when killed.

All games get large memory pages from Linux (`forge.env`): 13% faster, same results.

**Launch limits.** `at_once` still caps the number of lab games, including visible ones.
The runner now rechecks memory before launching, even without this file. The lab's optional
`game_gib` file sets a per-game reservation in GiB. The default of 2.5 is a starting estimate.
A malformed limit pauses new launches while the worker continues collecting finished games.
Long games on wide maps have exceeded 6 GiB each. See the [compute audit](COMPUTE.md)
for the admission calculation and the limits of the measurements.

### One queue for Starship

Use `python3 forge/fifo.py add NAME TICKS --cfg '{"start":"scratch","map":"rich-1","stop_at":"none"}'` from any worktree with this runner.
For another worktree, supply `--mod PATH/TO/forge/belt`. Use an existing lab map or omit the map for the playground.
To continue a Forge server save at its existing speed to an absolute tick, use `--resume PATH/TO/SAVE.zip` in place of `--cfg`.
The replay watches the saved game's forge.jsonl reports and stops at the first poll past the requested tick. Choose a save with reporting enabled.
Submissions copy the mod and save immediately. A name already on disk is refused. `python3 forge/fifo.py status` lists the tickets in submission order.
A failed or timed-out game keeps its run folder. Check stdout.txt and the last event for the actual outcome, especially for fixture games.

One operator starts one worker per lab from a frozen copy of forge.py and fifo.py. Use a user unit with a deadline long enough for the queue, e.g.
`systemd-run --user --collect --unit forge-fifo -p RuntimeMaxSec=8h --setenv=FORGE_LAB="$FORGE_LAB" /usr/bin/python3 "$PWD/forge/fifo.py" work --drain`
with FORGE_LAB set to an absolute path. With `--drain`, the worker reads the user service's finite `RuntimeMaxSec` and
monotonic start time via `busctl` on startup. When the next ticket's full `--seconds`
allowance plus cleanup (15 seconds per slot and 10 seconds polling margin) no longer fits,
the worker finishes active games and exits. That ticket and all successors stay queued.
Start the next bounded worker to continue. Use a realistic timeout per job and a unit
long enough to fit the largest one. An oversized timeout can leave a tail of idle time.
A manual stop or a shortened service deadline can still interrupt games.
Omit `--drain` to retain the original behavior of accepting work up to the deadline.

The default worker leaves 90 seconds between starts,
requires 7 GiB available and counts all Factorio processes against the lower of seven and at_once. The default game timeout is three hours after admission.
Older forge.run jobs share the launch lock but have no ticket. Submit all new Starship games through the FIFO for ordering.
For a queue of short fixtures, `work --refill` allows the next admission check as soon as the **most recently started**
game finishes successfully. Older completions, crashes and timeouts leave the start gap in effect. The ordering, available
memory floor, process cap and any deadline guard still apply. Leave this off to keep a strict gap between starts.

After an interrupted worker, inspect any .running tickets and their logs before resubmitting unfinished work under new names.

### Tracing a belt run

Set `"trace_ticks":true` on a disposable game to record the state after every simulation tick. The recorder writes
`script-output/ticks.tsv` on changes and every 600 ticks. Each row covers its tick through the tick before the next row.
The last observation alone says nothing about subsequent ticks. The tab-separated columns are

    tick  world  engineer  technology  lab_state  construction_total  available  silo_parts  silo_status  ship_location  queued  active  power_hold  research_wall  plan_tick

The walking flag means commanded movement. Lab progress means an increase since the previous tick on the same research.
Robot counts cover the home network. The last three flags mark a power constraint, a research constraint and a planner invocation.
A resource can be busy in parallel with another. This optional trace adds I/O and does not measure CPU time.

For campaign archives with the older 60-tick `script-output/trace.jsonl` and 600-tick `forge.jsonl` reports, use
`python3 forge/critical.py OUTPUT RUN_DIR ...`. Open OUTPUT/index.html to select a run and target.
Each stack follows the latest observed prerequisite back from that target. Its width is elapsed game time and its top
frame is the resource state sampled during that interval. This is a partial dependency graph for the default itinerary.
Missing dependencies, activity within a sample and alternative schedules cannot be recovered. Verify savings with paired games.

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

## Continuous operation

Pass `--cfg '{"continuous":true}'` to run until the tick limit. This overrides milestone stops and
cannot be combined with `rocket_only`. The normal command-line runner has a one-hour wall timeout.
For longer experiments use a frozen copy and a separately bounded systemd job.

The factory keeps supplying science after MP4 and launches again whenever the silo is ready.
When labs are idle, the director checks enabled, unfinished technologies, requires completed
prerequisites and a bill covered by the configured pack lines, and picks the lowest total pack
cost. Ties use the technology name. The start save has two remaining research lines that use only
Nauvis packs, mining and steel plate productivity. Both use red, green, blue and purple. No
remaining research can use military or utility science without imported packs on this save.
Watch `research_selected`, `research_finished` and the report's `technology` field.

Once research starts, the director can build rocket
infrastructure while continuing to expand science capacity. The existing construction order, power
checks and mine replacement logic still apply.

[continuous.lua](mod/continuous.lua) starts by comparing normal operation with reserving
materials for construction while the queue is nonempty. It measures completed construction
units alongside science consumption. Once the silo exists, it starts a fresh comparison of three priorities.
Balanced leaves both lines alone. The other two reduce requests for either rocket ingredients or
the configured deferred products for half of each simulated minute. Every ten simulated minutes,
the controller scores the last priority using `log(1 + science sets consumed) + log(1 + parts built)`.
Science sets use the minimum cumulative consumption across the four packs. Parts use positive
changes in the silo counter. A UCB policy tries each priority and revisits alternatives based on
their mean rewards and sample counts. Learning stays in that world. It cannot invent new objectives,
recipes or layouts. Inspect `priority` and `rocket_launched` events in `script-output/forge.jsonl`.

## Circuits and logistic conditions

The director reads the whole network twice a second, so wires earn their place only where it has no lever.

| Use | State | Measured |
|---|---|---|
| Oil balancer: each tank opens its own pump above 20,000 of 25,000 and the surplus is cracked, heavy to light and light to gas | On | Light oil holds at the threshold. Without it surplus gas stopped the refinery in 1 of 4 runs |
| Drills pause while the network holds enough of their product (`gates`) | Off | To MP4: no real change (675,810 against 672,750), about 12% less iron mined. Long worlds: purple packs by tick 3.3M fell from 6,909 to between 3,006 and 4,023 in all four variants. Cause not established; coal gating is ruled out |
| Lower stock cap on science packs | Off | No gain (678,360) |
| Recipe-setting circuits, robot-count signals, requester conditions | Not used | The director already does these with the same information |
| Speakers and displays | Not used | They change nothing in a headless run; the report log carries the same facts |

Circuits do not lift the science rate. That limit is 50 robots, and only belts take load off them.

### Changeover to advanced oil

Basic refineries make gas only, and their shared pipe cannot carry three products. When the space stage first needs
light or heavy oil, three advanced refineries are built with a line per product and joined to the plastic plants'
gas. Robots then remove the basic ones, but only after both gas lines are confirmed to be one fluid segment.
`keep_basic` (default 1) stay as a backstop: an earlier build that had not really joined the lines killed the world
that kept none, while the world that kept one carried on.

By tick 1.8 million plastic made was 40,844, 39,702 and 38,674 with 0, 1 and 4 basic refineries kept, one run each:
no real difference. The first rocket of the default run moves from tick 1,070,842 to 1,092,262, the price of building
the block.

### Continuous worlds trade science against rockets

One world per row, to tick 3.3 million. With the gates off, science keeps all 50 robots busy and the silo's concrete
never arrives. The gated worlds launched because science slowed, not because the gates helped rockets.

| Gates | Purple packs | Rockets |
|---|---|---|
| Off (default) | 6,909 | 0 |
| All products | 4,023 | 9 |
| All, higher limits | 4,020 | 0 |
| All except coal | 3,906 | 21 |
| Iron and copper plates only | 3,006 | 0 |

## Default policy

[policy.lua](mod/policy.lua) holds the evolved settings for this start save: MP4 at tick 672,750 and a rocket at
1,092,262 with no arguments. It applies only when the map seed matches. Any other map uses config.lua and chooses
its own sites. Runs and arms are in
[verified_runs_20261222.json](../docs/overhaul/evidence/verified_runs_20261222.json).

## Policy search

`evolve.py` treats the configuration (grid offset, build order, capacity multipliers, reinvestment) as a genome.
Cost is the tick MP4 completes, or a projection from the slower of two rate windows. A projection is labelled as
such. Rerun a winner to completion before quoting it. On an evaluation error (including fewer
than three reports), the search stops submitting, records every outstanding result and exits
nonzero. Failed evaluations stay in the archive and are excluded from selection and resume.

## Limits

- Tuned on this one start save. Other maps are untested.
- One oil strip holds five refineries, which caps plastic at roughly 4 per second.
- Science settles near 0.2 packs/s per colour. The 1/s goal needs purple science's steel, stone and rails on belts too.
