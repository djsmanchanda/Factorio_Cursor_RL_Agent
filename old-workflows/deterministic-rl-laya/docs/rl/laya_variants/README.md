<!-- Path: docs/rl/laya_variants/README.md | Purpose: How Laya variants and experiments work, and the adoption rule. -->
# Laya variants

A variant is one small, recorded tweak to what Laya reads or how it runs,
tested against the current workflow (the baseline) on the same seeds.
For a comparison with several variations, use about ten matched seeds by
default. Run every variation and one common control on each seed, with the
starting save, runtime, observation window and other inputs matched outside
the declared variation.
Reuse that seed's single control result in every variation comparison. Three
variations on ten seeds therefore require 40 jobs. When the user asks for
helpers, cover the same selected seed in every variation and in control.

### Science core and tweaks (2026-12-22)

Cohort shape set by the user: every treated run carries one shared core, and
the runs differ only by small tweaks. A small control runs
[commissioning](ops-science-commissioning.json) alone. The core adds
`ops_pack_input_progress`, `ops_raw_stone_from_rocks` and
`ops_steel_outlet_room`.

The eight files in [science-core](science-core) are a balanced half of all
sixteen mixes of four tweaks. Each tweak is on in four mixes and off in four,
and every pair is balanced too. Judge a tweak by comparing all runs with it
against all runs without it, blocked by seed. That uses every treated run for
every tweak. Pairs of tweaks are mixed up with each other (steam-chest with
growth-calm, and so on), so a surprising pair needs its own follow-up.

| Tweak | Change | Why |
|---|---|---|
| Steam | `steady_power_percent` 80 | The steam builder plans a 25% margin and accepts a job at 80% load, but the menu waited for 100%. Median load held above 8 MW from tick 122,000. Steam was first asked for at 391,000 and brownouts began at 428,000 |
| Chest | `ops_duplicate_cells_last` | The closed cohort's rule without the filter that broke it |
| Growth | Weight x3 on `ops-extend` and `ops-foundation` | 1,467 choices were refused for plate capacity with an expansion on the menu in 1,454. Replayed, growth goes from 7% to 13% of choices |
| Calm | `epsilon` 0.05 | 15% of choices were random |

Markers: `PACK INPUTS`, `RAW STONE FROM ROCKS`, `STEEL OUTLET ROOM`,
`DUPLICATE CELLS LAST`, and the first steam choice.

**Parallel inputs and the oil site.** Starting sulfur early met an old gap:
feedstock pipes ignored the saved plastic oil plan. In smoke run 206215
sulfur's pipe took a planned pumpjack tile and the base never made plastic.
With `ops_pack_input_progress` on, feedstock sources now stay one tile clear of
that plan, and an unsent draft that overlaps it is dropped and sited again.

**Raw stone.** All mined stone goes to brick. In the supply chain cohort 19 runs
were refused a boiler or stone furnace 116 times for want of five raw stone,
and no run finished a steam plant. When the loan gate refuses a craft for
stone, robots now mine the nearest map rocks, about 50 stone in all. On eight
stalled saves the first five stone reached stock after 722 ticks.

**Steel room.** An iron outlet checked only its own two-tile exit. While the
branch was being built, a science row took the land the steel furnace needed,
so 16 of 43 long runs could not place one. The outlet now goes where a furnace
and its pole fit, on either side and up to 16 belts further on, and keeps that
land. The strip ahead of the iron trunk also stays clear of rows.

### Science supply chain (2026-12-22, closed)

**Do not reuse the last two arms at `307efdc8`.** Its menu filter hid the second
choice of a new mall cell. That choice confirms the cell and opens every
construction item, so 27 of 40 runs stalled before 110,000 ticks. The filter is
gone. Commissioning held up: red in 17 of 20 runs and C4 in 20 of 20, with no
proven speed gain over control at equal ticks. The chest rule showed no lasting
gain and is out of the next cohort.

Three nested arms over the [compact layout](ops-forecast-compact-science-rows.json).
Each adds one lever to the one before. All are off by default.

| Arm | Adds | How to tell it acted |
|---|---|---|
| [Commissioning](ops-science-commissioning.json) | `ops_science_commissioning`, without the plate split | See the next section |
| [Duplicates last](ops-science-duplicates-last.json) | `ops_duplicate_cells_last` | `DUPLICATE CELLS LAST`, then smelter growth submitted |
| [Pack inputs](ops-science-pack-inputs.json) | `ops_pack_input_progress` | `PACK INPUTS`, sulfur sourced before engines finish |

**Duplicates last.** Mall cells reserve parts at priority 100 and smelters at 50.
In 54 of 90 compact runs an unbuilt second cell, usually circuits, gears or
cable, held the one provider chest a smelter needed. First cells, starters and
smelters use the whole starter kit of chests, so all 90 runs ran short, first at
a median of 68,000 ticks. By the time the base could make chests, 82 had spent
kit chests on second cells. Now a second cell waits behind every other project,
and gets no chest at all until the base has made one. A cell counts as standing
while it is lent out for a batch, since that is when second cells get ordered.
Dispatched cells, first producers, demand slots and required dependencies are
unaffected. `replay_ledger.py` and `replay_purchases.py`, beside the cohort's
launch files, replay the rule over recorded allocations and purchases.

The same chest gates raw stone. It reaches the network only when the pioneer
stone drill retires, and that needs the brick refinery. All 23 runs that held
raw stone got it that way, so watch boilers and steam in this arm too.

**Pack inputs.** Blue worked on red circuits, then engines, then sulfur, and
stopped at the first wait. Every one of the 90 runs tried blue and 12 reached
sulfur. A pack now takes one step on each input while another only waits. A
shortage or a tooling fault on the first input still stops the attempt. Rows
below the pack keep their order. An installed feed outlet also outranks the
unused growth land of a neighbouring row, which had left 206170 without a
legal route for its engines.

Compare each arm with the one before it on shared seeds at equal elapsed
ticks. Judge smelter capacity, first delivery of each colour, blue inputs,
consumption and brownouts. More smelters also draw more power.

### Science commissioning (2026-12-22)

[Science commissioning](ops-science-commissioning.json) adds only
`ops_science_commissioning` to the [compact layout](ops-forecast-compact-science-rows.json).
Off by default. It bundles four fixes for faults seen across 140 finished
science runs, none of which consumed a pack. The aim is that every machine
built joins a chain that reaches a lab.

The first trial, at a57ef7a4, also split plates before the provider chest.
Plastic was fixed in 30 of 30 runs, against 6 of 10 controls, but none of the 30
made a science pack. The split line crosses two later furnaces at every growth
step, and the growth check mistakes its belt for the smelter's. The split has
been removed. Coal coverage and cliff avoidance worked in that trial. Lab siting
was never reached. **Do not use [the split variant](ops-balanced-plate-outlet.json)**
until its line clears every later furnace.

| Fix | What the runs showed | How to tell it acted |
|---|---|---|
| Square coverage and real mine geometry | 34 plastic coal mines never powered. All 34 runs missed C4 | A coal mine over 55 tiles from its port reaches `stage_power` |
| Blocked bridge poles | 4 poles on a cliff, 1 between two ports | `POWER BRIDGE REROUTE`, `POWER BRIDGE GAP` |
| Lab beside its packs, lanes kept clear | 31 of 89 red makers never delivered to a lab | `LAB SITE RECOVERY` on a legal default site |
| Steady generation | 46 brownouts, 4 steam plants | `steady_generation_w`, steam offered at satisfaction 1 |

* A corner outside the 55-tile circle counts only when Factorio confirms
  that a powered port serves it. Otherwise the stage still asks for coverage.
* Only our own unbuilt pole ghosts are withdrawn, only on a cliff, and only
  after everything else in that bridge is built.
* A lab moves only before anything is saved, funded, submitted or built.
  Other belts avoid its lanes once a lab packet exists.
* Steam is offered after load exceeds steady supply for 1,800 ticks over
  three samples. The operation still measures the deficit itself.

One steam unit adds 1.8 MW. The stall guard, funding, row sizing,
steel and the mall are unchanged. Compare against the compact layout on
fresh matched starts at equal elapsed ticks. Packs made mostly fill belts,
so judge C4, labs placed, first delivery of each colour, starved rows,
brownouts and consumption. The bundle cannot credit a single fix.

### Science expansion trials (2026-12-22)

[Expansion evidence and capacity plan](../Laya_Science_Expansion.md) lists
nine independent comparisons against the packet forecast on the same new
revision. Each changes one setting. The larger layout combines several
geometry changes, so a result for that option only tests the whole layout.
None has been adopted.

### Forecast routed science packets (2026-12-21)

[Science packet forecast](ops-science-packet-forecast.json) adds only
`ops_science_packet_forecast` to [roboport area](ops-roboport-area.json).
Compare it against area on matched fresh C0 seeds. The frozen 30/10 area
comparison excludes this change. Check time from first draft to live output,
construction shortages, wasted expansion room, ports built, planning time,
pack delivery and consumption, and strict earned and held checkpoints.
The treatment now tests the full forecast as one package. Individual
component effects require separate comparisons. Normal funding, placement,
service and progress checks apply.

* Over the last 128 decisions, two different stages short of the same
  common construction part can enlarge an outstanding finite mall batch.
  The `forecast_buffer` is capped by the smaller bill, one stack and the
  current target. It creates no separate order, reservation or stall credit.
* `science_plate_forecast` uses the current recipe graph to price up to
  one machine per direct plate consumer. Compare fresh ore-limited supply
  with mall demand plus the larger of each booking and its projected draw.
  A deficit offers normal extension earlier. Missing surveys, saturated
  output belts and unfinished installations do not justify new expansion.
* Site search includes unbuilt claims and preserves other source exits.
  Each new solid feed must route before saving its row. Row searches can
  switch to focused routing halfway through their existing budget. Smelters
  prefer sites that leave another waiting tap a viable footprint. A later
  power and construction check still applies to that tap. The
  `SCIENCE FORECAST` line gives the evaluated ranks and selected bill.

### Roboport area planning (2026-12-21)

[Roboport area](ops-roboport-area.json) enables only
`ops_roboport_area_planning` on the [direct control](ops-purple-w6-direct.json).
The default is off. Confirm existing service before extending near a
corner. Allow up to 50 tiles per axis between connected port centres,
including diagonal links, and budget extra medium poles inside existing
construction reach. Prefer science sites with existing service and one
connected port for a group of pending targets. Minimize duplicate 50×50
logistics area before 110×110 construction overlap. Count additional copies
of already shared supply tiles separately. Require native logistics coverage
for every new logistic chest before placement. When overlap ties, favor sites
serving future paired mall chests farther along the expansion direction.
A preview alone cannot trigger construction. Track `ROBOPORT AREA` and
`ROBOPORT LOGISTICS` proposals separately from installed ports. Compare
actual duplicated area by service,
ports and poles spent, unbuilt science requests, powered machines, actual
delivery, consumption and strict research outcomes on matched starts.
The offline placement replay does not establish a live saving.

### Shared science demand during construction (2026-12-21)

[Draft demand](ops-science-draft-demand.json) enables only
`ops_science_draft_demand` on the [Wave 7 control](ops-purple-w6-direct.json).
With plate trunks and propagated demand enabled, a new shared row saves
the first named consumer's draw with the port. A retry after a materials
or construction wait can then use the original draw. Existing reservations
can grow. Older ports without rates still use nominal demand. Funding,
placement acknowledgment, craft checks and lane limits stay unchanged.

Count `SCIENCE DRAFT DEMAND` events as saved bookings only. Compare retry
rates, capacity refusals, completed builds and lab consumption across all
matched starts. This setting defaults to off.

### Modular science starts (2026-12-20)

[Modular science](ops-modular-science.json) enables only
`ops_modular_science` relative to the [Wave 7 control](ops-purple-w6-direct.json).
It offers larger first builds for intermediate products when the shared
iron and copper outlets have room. The original one-machine choice stays
available. The policy weights and the deterministic construction checks
stay the same. The setting defaults to off.

For a matched fresh C0 comparison, record each offer, selection, funded
build, bot completion and first craft. Compare pack production, first
purple delivery, actual lab intake, consumption, earned research and strict
C9 across every planned job. The [runner contract](../Laya_Clean_Runner.md#modular-science-starts)
describes which supplies constrain the proposal. No adoption decision has
been made.

### C0 purple science Wave 9 (2026-12-19)

Compare [parallel smelting](ops-purple-w8-bank.json) with the
[provider buffer](ops-purple-w9-buffer.json). Both arms include straight
tunnel support. Only `ops_foundation_provider_buffer` differs. After
verifying flow to a consumer, the opt-in setting limits storage in the
owned refinery provider to half its slots, rounded up, or more if current
reservations and requests require it. It leaves existing stock and
tighter limits in place. A later increase in demand cannot loosen the bar.

In private copies of Wave 8 control 206152, both layouts made 1,404 iron
plates over 21,600 ticks. With a 24-slot limit the circuit assembler
completed 78 crafts, compared with zero without the limit. Check actual
bar changes, first circuit crafts, material shortages, science production,
lab delivery and earned research across both seeds. Discovery only.

### Straight tunnel intake follow-up (2026-12-19)

After the Wave 8 freeze, `ops_science_smelter_bank` also accepts a
straight underground inlet on a fresh foundation-fed smelter. The
entrance, exit and discharge tile stay fixed. The planner checks the
full layout and the plate supply before reserving additional throughput.
A turned inlet or outlet still uses one furnace. Existing placements
are unchanged.

On a private copy of Wave 7 control 206152, a placement survey with
the original cell and its outlet approach cleared selected two furnaces
and booked 1.25 iron plates/s on a copy of the original port ledger.
In a separate 7,200-tick comparison, the original layout completed
16 steel crafts. Adding the second furnace and its belts and inserters
by script gave 31 combined crafts. Removing the tunnel exit broke
verification in both copies. This measures local throughput only.
Autonomous construction and research still need a fresh C0 trial.

### C0 purple science Wave 8 (2026-12-19)

Compare [Wave 7 control settings](ops-purple-w6-direct.json) with
[parallel science smelting](ops-purple-w8-bank.json). Only
`ops_science_smelter_bank` differs. A fresh, straight processed-plate
source can feed parallel electric furnaces from the same foundation
outlet. The planner checks room, power sites and full plate admission
before dispatch. It tries smaller groups when necessary. Turned or
tunnelled intakes and existing single cells keep their original layout.

In Wave 7 control 206152, rails and electric furnaces shared one
steel furnace. At 0.1375 steel/s including productivity and 25 steel
per three purple packs, that supply supports 0.0165 purple/s after
buffers drain. That particular intake was tunnelled. Measure actual
eligible placements, admitted draw, crafts, power, downstream delivery
and any cost to other consumers. Compare first purple, lab consumption
and earned MP4 across both matched seeds. Discovery only.

### C0 purple science Wave 5 candidate (2026-12-19)

Compare `ops-purple-w3-funding` with `ops-purple-w5-spendable` on
matched fresh starts. Both use construction funding for this discovery
test. The sole change is `ops_post_ac_spendable_inputs`, off by default.
When a permanent cell is unaffordable after advanced circuits unlock,
a new direct order must have transferable inputs for the remaining
crafts after construction obligations and other owners' claims. A
shortfall leaves the existing assembler alone and reports the missing
inputs. Existing loans and orders that first make a prerequisite keep
their normal behavior.

Check whether fewer borrowed machines sit at zero crafts and whether
splitters and assemblers arrive sooner. Watch for delayed pole orders
while steel arrives gradually. Count every job, first purple, lab
delivery, native consumption and strict C9. No adoption.

### C0 purple science Wave 4 (2026-12-19)

Repeat the Wave 3 funding comparison on both seeds with shared routing
changes. A plate trunk can stop short of a foreign line and continue
from the empty tip through one or two tunnels. Steel intakes may turn
after a crossing, preferring space for other waiting taps. Compare
delivered materials, first purple and actual consumption. Verify that
the new layout served a consumer before crediting it with recovery.
The only setting difference remains `ops_science_construction_funding`.

### C0 purple science Wave 3 (2026-12-19)

Both arms use the [Wave 2 research settings](ops-purple-w2-research.json)
and the same new planner revision. After adjacent sites and straight
tunnels fail, a chemical plant with one solid input can turn the belt
beside the tunnel exit. The tunnel still faces the verified source.
New pipe routes avoid neutral clutter because the final placement
survey checks for a clear path. Both arms check the recorded steel
outlet before crediting a cached seed. If only its provider is missing,
request a funded replacement at the original site and wait for bots.
Check network steel delivery separately from the construction receipt.

[Construction funding](ops-purple-w3-funding.json) alone enables
`ops_science_construction_funding`. A finite order can use a borrowed
assembler when its permanent cell lacks construction parts. Verify
the parts available after existing commitments, then check that the
blocked order actually receives its parts. Count a temporary batch as
an attempt. Compare first purple production, lab consumption, strict
C8 and earned C9 from the same C0 baseline. The two discovery seeds
cannot establish adoption.

### Wave 2 progression fixes (2026-12-17)

Each default-off candidate starts from [finite mall batches](ops-steel-seed-finite.json) and adds one opt-in flag targeting a verified `steel-40` failure mechanism:

| Candidate | What changes | Primary check |
| --- | --- | --- |
| [C6 consumer preserve](ops-steel-c6-consumer-preserve.json) | Offer and retain the compact `productivity-module` consumer service once advanced circuits are produced, even under `ops_dedicated_science_lines`, until the first module is crafted. | Strict C6 completion on C4/C6a factories where `op.production_service.productivity-module` was previously stripped. |
| [Trunk science draw](ops-steel-trunk-science-draw.json) | In `foundation_plate_trunks._require_capacity`, count sibling shared-intermediate ports at `min(booked, science_derived_draw)` without altering stored bookings. | Green-science `electronic-circuit` admission without starving live demand. |
| [Power-bridge tail restock](ops-steel-power-bridge-tail-restock.json) | Report the full remaining bridge tail plus waiting-project pole deficit on `power_bridge` material shortages while preserving all funding and legality checks. | Multi-hop bridge completion in one restock batch instead of one pole per attempt. |
| [PPC ladder reserve](ops-steel-ppc-ladder-reserve.json) | Hold one last-resort passive-provider-chest ladder slot (3/14 total with steel seed and plastic output) for missing steel/plastic/steam mall hardware until build, plastic, or first PPC craft. | Oil/power mall funding without C39 over-hold deadlock. |
| [Stocked ingredient loan](ops-steel-stocked-ingredient-loan.json) | When ordinary bootstrap borrowing fails with no active loan, allow lending a stocked direct-ingredient gear or cable cell whose inventory covers the requested batch. | Drill/belt batch funding when gear cells monopolize iron plate. |
| [Steam kit finite batch](ops-steel-steam-kit-finite-batch.json) | Include `boiler`, `steam-engine`, and `stone-furnace` in finite borrowed mall batches alongside `offshore-pump` and `chemical-plant`. | Eliminate pre-AC 8-slot `bootstrap_mall_slot_cap` and boiler PPC stalls after independent steel. |
| [Prestaged roboport footprint](ops-steel-prestaged-roboport-footprint.json) | Pass the planned 4×4 roboport footprint when pre-staging power hookups before placing the port ghost. | Expose the outer power-pole ring (reach 5.5 vs 4.0) to clear reservation-blocked `power_bridge_anchor_wait`. |
| [Belt upgrade on saturation](ops-steel-belt-upgrade-on-saturation.json) | Attempt owned `fast-transport-belt` upgrades before raising `refinery_capacity_limit` when a 24-furnace basic iron refinery saturates its 15/s yellow belt. | Lift the 15 plates/s ceiling once fast belts are available instead of deadlocking before `_upgrade_owned_plate_transport`. |
| [Protect uncommissioned mall](ops-steel-protect-uncommissioned-mall.json) | Exclude active `dispatch_started` paired-mall cell origins from bootstrap loan borrowing until commissioning completes. | Eliminate `owned_mall_resume_wait (assembler_or_requester_changed)` when a loan steals a newly built paired cell before commissioning. |
| [Provider logistic before retire](ops-steel-require-provider-logistic-before-retire.json) | Verify the replacement refinery's passive provider is covered by a logistic network before retiring the pioneer starter. | Eliminate stranded 4,800-plate providers (`transferable > 0, reachable == 0`) when lab-site protection shifts a refinery outside the starter logistic box. |

Also fixed `ops_science_source_retry` to compare stable refusal identity keys `(extraction, target_item, reason, consumer)` rather than live tick-stamped `details`, and to retain `needs_extend_for` across interleaved non-plate refusals within `WAIT_EXPIRY`.

### Recovering stalled construction and first labs (2026-12-15)

Each candidate starts from [finite mall batches](ops-steel-seed-finite.json)
and changes exactly one flag. They are independent, default-off comparisons.
Use a shared finite control on identical starting saves and separate
discovery 99615 from new seeds. The completed steel comparison predates
these changes. No candidate has been adopted.

| Candidate | What changes | Primary check |
| --- | --- | --- |
| [Lab site](ops-steel-lab-site-recovery.json) | New mines, refinery growth and ore routes protect the lab reservation. An entirely uncommitted grid can move after a collision or failed route. | Legal, funded, powered intake with actual delivery. Existing packets stay put. |
| [Lab outlet](ops-steel-lab-outlet-recovery.json) | An acknowledged pack row with live matching machines and positive crafts can offer a first intake check after a shortage. | Source verification still rejects disconnected feeds. |
| [Independent steel](ops-steel-independent-steel-seed.json) | Hold the seed's finite chest and allow a fully funded, self-mined seed before replacement iron. | New steel, plastic, circuits and replacement chests. Belt pickups retain the pioneer guard. |
| [Loan recovery](ops-steel-stalled-loan-recovery.json) | Exclude borrowed cells from standing maintenance. Recheck identity, controls, inputs and craft counters before bounded refresh or guarded restoration. | A restored donor retains its recipe and work in progress. Unknown controls stay blocked. |
| [Upstream mall preview](ops-steel-upstream-mall-preview.json) | Preview a complete paired cell through the allocator before rejecting parts held by the projects waiting for its output. | No loss to dispatched, unrelated, ready or protected projects. |
| [Blocked orders](ops-steel-blocked-order-recovery.json) | Link recent unchanged shortages to offered suppliers outside a reverse handoff. Apply existing queue preferences, with no new hard filter. | The named part gets produced, the gap closes and the original order resumes. |
| [Mall capacity](ops-steel-mall-capacity-retry.json) | Run the existing capacity retry check on the finite control. | A full pool discourages blind retries until capacity changes. |
| [Science source](ops-steel-science-source-retry.json) | Run the existing source retry check on the finite control. | A repeated foundation refusal points to the available plate operation. |
| [Shared requester](ops-steel-quad-request-continuity.json) | Verify the vertical machine and its pickup, then add a missing request group on the shared chest. | Both machines retain their requests through a loan or conversion and the surviving consumer crafts. |
| [Pipe recovery](ops-steel-pipe-tail-recovery.json) | Requeue a last uncarried pipe behind an unbuildable robot order after checking the original receipt, funding and assignment. | A different order can install the pipe and the plant produces with the existing fleet. |
| [Smelter belt](ops-steel-smelter-belt-extension.json) | After adjacent sites fail, run the iron intake underground to a clear furnace site. | Verify both tunnel ends, the pure upstream feed, power and steel production. |
| [Refinery growth corridor](ops-steel-refinery-growth-corridor.json) | Place the first new plate branch beyond the 36-furnace outlet if the extra belt and branch fit. Try 30 then the legacy layout if crowded. Never move a saved branch. | Compare the extra 24 or 12 belts against first gear delivery, cutovers and measured plate flow. The basic belt limit still applies. |
| [Provider pressure](ops-steel-provider-pressure.json) | Compare unreserved passive providers with estimated startup cell costs before spending another one. Lower the weight of competing duplicate cells and optional new refinery outlets. | Check first advanced circuit, replacement providers, earlier milestones and plate delivery at matched ticks. |
| [Storage before teardown](ops-steel-storage-proven-teardown.json) | Enable the existing storage check for mine and machine retirement. Count the removed entities and their contents against usable storage before dispatching bots. | No order when the recovered load will not fit. Retry after stock drains or room opens. |

The provider pressure estimate applies only during bootstrap. It counts
the outstanding provider bills of declared dependency cells, then prices
one compact cell for each remaining chest recipe, its steel chest and
advanced circuit inputs, and long-handed inserters. A standing cell,
active loan or already funded project reduces this estimate. Temporary
batches and shared providers may make real demand smaller. No materials
are reserved. The quoted preference multiplies competing weights by 0.25.
A bound refinery expansion, a plate shortage or an explicit request for
more supply keeps its existing weight.

In a 2026-12-16 sensitivity replay of 17,375 decisions across the closed
steel cohort, the duplicate-only comparison applied in three decisions
and zero selected actions. For refinery growth the historical menus did
not preserve a separate binding field. Treating only new smelter offers
before the first extension attempt as unbound affected 162 decisions in
15 jobs. With the rule shown, the policy assigned lower probabilities to
all 14 selected offers in 13 jobs. Nine had positive unreserved stock.
The replay used the repository recipe catalog and did not advance the
game. It cannot establish how many chests would have been saved.

[Central yellow storage](ops-steel-central-storage.json) adds only
`ops_central_storage` to the storage-before-teardown candidate. For an
already selected removal with insufficient space, it requests one chest
once the recipe and advanced circuits are available. It places one funded
ghost at a time on a clear 2×2 pad near the reference point, leaving a
one-tile margin. A later survey must show enough usable space for the
entire batch. A pending ghost cannot satisfy that check. Unrelated chests
and retained providers that are still draining stay in place.

In a 2026-12-16 offline 2.1.26 replay of finite 99615, a stocked assembler
was switched to yellow chests and given a one-item network gate. The
fixture applied the controller's site and capacity surveys, with no
historical reservation ledger. A bot built a chest by tick 953280. Space
rose from 15 to 63 slots against 49 required. The fixture then ordered
the provider removed. It was gone at tick 1018800, with 49/50 construction
bots free. The long haul still occupied the fleet for much of the interval.
The fixture supplied the recipe change, ghost and removal order. Autonomous
selection, reservation handling and progression require matched trials.

In a reduced offline replay, each of the five strict C6 terminal layouts
overlapped 443 of 584 lab tiles with the iron district. With recorded
science geometry and bootstrap district reservations, all five original
sites hit a collision. The new search found five alternative red routes
costing 34–56 surface belts and four underground belts each. The replay
assumes the outlet verifies, omits live terrain and other commitments,
and stops before payment. On mining 206158 decision 428, a menu replay
shifted construction priority from advanced circuits to the missing
long-handed inserter. Neither replay establishes autonomous progress.

**Delivery checks, 2026-12-16 00:04 IST.** Offline Factorio 2.1.26
benchmarks used copies of the closed steel cohort's terminal saves.
At matching observations in 7,200-tick runs, adding the missing vertical
request yielded nine additional advanced-circuit crafts on priority 206154
and eight on mining 206156. On finite 99615, a robot carrying a roboport
could not place it over an existing port. The last petroleum pipe was
third in that robot's queue while 49 construction robots were free.
Requeuing only that ghost yielded eight plastic crafts. The three
unchanged copies made zero additional crafts at those machines. These
tests applied individual actions without running the autonomous policy.
A separate 12,000-tick fixture on finite 99615 used the observed crossing
and a separately selected power pole. Bots built the new underground
intake and the furnace completed 23 steel crafts by the last sample.

Of 597 individual provider chests in 40 terminal copies, 79 across 23
jobs would have exceeded usable storage if deconstructed alone. Only
finite 206158 actually had a provider marked. All 28 construction fleet
members had orders for it. It cleared within 3,600 more ticks. A separate
stress test on finite 99615 ordered a 4,800-item provider removed with
15 slots free and 49 required. By the last sample of 54,000 ticks,
2,972 remained and zero construction bots were free. Leaving the
provider in place kept 49 free. Storage pressure can tie up the fleet
even while recovered items continue to trickle through.

The journal had zero free construction bots in 1,009 of 17,375 decisions.
Historical logistic availability is unknown. Each terminal copy had at
least 32 free logistic bots. Nineteen jobs ended below the starting 50
construction robots, a combined shortfall of 198. All 19 recorded
roboport relocation. On separate copies of finite 99615, port 20416
held 27 construction robots. Leaving it alone kept 50 in the network.
Direct removal via the executor's destroy primitive left 23 in the
network and none in storage. Native deconstruction left 30 in the
network and 20 in storage after 3,600 ticks. All three copies had one
network. This isolates the risk without proving the cause of historical
losses. A port move must also return stored robots to active service.
No robot manufacture was observed. These findings do not establish a
change in MP4 attainment or simultaneous game speed.

[Roboport transfer](ops-steel-roboport-transfer.json) adds only
`ops_roboport_transfer` to central storage. Resume the acknowledged
replacement for the exact source, verify power, network and links, then
use temporary native requests for existing robots. Each fleet must fit
one stack. A fresh authorized retry must verify storage space and an
empty robot inventory before bots can retire the port. An unchanged
temporary request expires after 600 ticks, checked every 30 ticks.
No robot manufacturing is needed.

On another isolated finite 99615 copy the Lua helper transferred the
robots from 20416 to an eligible existing neighbor. After 3,600 ticks
one network still held 50 construction and 50 logistic robots with the
old port removed. Without a retry, the request expired and both ports
remained. The fixture selected the neighbor and issued the removal on
readiness. Autonomous placement and retries still need a matched test.

Measure first delivery for each lane, native pack consumption, strict
C7–C9 and MP4, tool faults, earlier milestones and simultaneous 360 UPS
windows at matched elapsed ticks. Keep every planned job in the comparison.

### First steel and the plastic supply chain (2026-12-14)

Run the following default-off experiments in sequence. Each adds one
setting to its predecessor.

1. [Steel priority](ops-steel-seed-priority.json) builds on
   [science orders](ops-science-order-queue.json). When the only missing
   part for a new steel line is its provider chest, check whether an
   undispatched duplicate mall cell holds it. Verify a standing producer,
   paired chests and transferable output. Move that cell to the back of
   its priority class only if the projected allocation funds the entire
   line and costs exactly that one chest. The cell keeps its site, recipe,
   first craft and outstanding order. Normal stock, construction
   and placement checks still apply.
2. [Direct mining](ops-steel-seed-direct-mining.json) adds a preference
   for the existing drill and two-furnace layout over a passing belt of
   iron plates. Survey up to 32 starts and check both pole positions per
   unique footprint. Keep the belt option if the site is blocked or the
   extra equipment is committed elsewhere. Reuse saved sites unchanged.
3. [Finite mall batches](ops-steel-seed-finite.json) adds
   `ops_dedicated_mall_batch`. A dedicated belt assembler can coexist
   with a finite logistics request for the same item. If a separate
   mall cell is still waiting for an outlet chest, the existing loan
   allocator can fill that order from an eligible temporary cell.
   This leaves the dedicated belt and the queued placement alone.

Test actual steel delivery, plastic production, replacement chests and
the deferred cell's resumption. Compare science output and consumption
at equal game ticks too. A faster steel opening can delay red science.
Use fresh frozen disposable runners. Keep scripted supply requests
separate from autonomous decisions and rate proxies separate from earned
checkpoints.

### Science construction and survey cost (2026-12-14)

Compare each of these three independent, default-off variants to
[construction queue](ops-construction-queue.json). Each changes one setting.

- [Science orders](ops-science-order-queue.json) gives an existing production
  order construction priority when a refused science or lab request still
  owns a matching reservation. The receipt must name the same request,
  stage and missing part, with required units equal to held plus missing.
  `science_order_gaps` records the owners. The largest gap counts toward
  the shortfall without adding overlapping commitments or increasing stock
  targets. The queue still checks active loans and working mall cells.
- [Source retries](ops-science-source-retry.json) links an unchanged science
  request to the offered plate operation in `awaiting_plate_operation`.
  Two identical zero-output `needs_extend` failures within 1,800 ticks
  activate the existing soft retry preference. Progress on the relevant
  plate, a changed request or absence of a remedy clears the link. The
  policy can still retry.
- [Batched consumer demand](ops-queue-batch-demand.json) tests the existing
  `ops_batch_intermediate_demand` survey on this control. A single read
  per ingredient measures working consumers' effective speeds at one tick.
  The two copper-cable checks from the decision 419 workload in
  `C0-starter-s99615` took 28 single-recipe commands. The catalog regression
  reproduced both checks in two commands with simulated machine states.

In the December 14 outlets replay (six jobs at `2a8b35ce`, 2,692 menus),
802 decisions had confirmed supply gaps and reproducible probabilities.
Mean probability assigned to those parts moved from 16.0% to 41.3%
(678 higher, 111 equal, 13 lower). There were 1,845 menus without such
gaps, 26 control mismatches and 19 sensitive to unknown working status.
In a separate replay, 74 decisions matched the retry conditions. Mean
probability of repeating the blocked request fell from 35.8% to 5.4%.
Recorded menus remain fixed. These projections cannot establish delivery,
research progress or sustained 6× speed.

Use matched seeds and equal tick budgets to measure installed lines, first
production and lab consumption by pack, native MP4 completion, and later
victory milestones. Record control-loop time and the number of concurrent
worlds actually sustaining 360 UPS over the same window. Keep stalled and
failed runs in the denominator.

### Balanced science starts (2026-12-14)

[Balanced starts](ops-science-balanced-start.json) adds just
`ops_science_balanced_start` to [science supply graph](ops-science-supply-graph.json).
It is off by default. An unbuilt, eligible row can offer a larger first
packet alongside one machine. The controller combines the pack demands
using observed yields and assembler speeds, then scales the whole graph
to the most constrained lane or 12-machine packet. The selected executor
still checks the site and full bill. A shared source construction, power
or foundation verification wait keeps both initial sizes eligible. A
row-specific refusal preserves the attempted option. An uncommissioned
draft matching a failed larger request retains its exact size and bill.
Growing a producing row still requires measured evidence.

In 24 archived C6 terminal projections with an assumed unfinished MP4
request, every prior option remained available. The guided policy gave
positive probability to starting two purple science assemblers in 24/24
and eight advanced circuit assemblers in 20/24. The replay stopped before
making a choice.

The [physical fixture](../../../tests/fixtures/science_bus.lua) separately
tests the [offline layout](../../deterministic/planning.md#offline-four-pack-factory).
In one paired Factorio 2.1.26 test on seed 9, the same mines, smelters,
chemistry, five labs, equipment stock and terrain supplied both designs.
With one assembler for each of 16 recipes, labs consumed 324 complete sets
by tick 1,620,000. With 29 assemblers and their associated belts, poles
and inserters, they consumed 1,819 and earned MP4 at tick 1,445,308.
Bots built the factory. Only the construction network, power, resource
patches, equipment, earlier research and bonuses were supplied. Production
materials and science moved through machines and belts.

These are separate integration checks. No autonomous C9 or native victory
was measured. Before adoption compare all planned jobs on matched frozen
copies, including material shortfalls, funded placements, consumption,
strict progression and simultaneous sustained 6× worlds.

### Science supply graph candidate (2026-12-14)

[Science supply graph](ops-science-supply-graph.json) adds only
`ops_science_supply_graph` to [rate frontier](ops-science-rate-frontier.json).
This is an opt-in research experiment for S1 and R1. A fresh, unfinished
research sample, matching pack set and readable episode census allow the
runner to trace enabled assembler recipes back to physical feedstocks.
An incomplete graph keeps the previous behavior.

All unfinished pack chains can compete even after a sibling fails. Before
the first pack, Laya can also choose independent intermediate rows with
feedstock inputs or observed crafts on acknowledged supplier machines.
Pending rows can be reconciled. Capacity growth still needs measured
shortfall and advancing counters. A shared ingredient appears once.
The construction mall retains orders for real bills, active projects,
loans and prerequisites. Science-only demand no longer creates a standing
mall request for an assembler product that needs a belt-fed row.

On 24 archived C6 end states from `mp4-frontier-24-20261212`, a controlled
menu replay assumed an unfinished MP4 request and reused science receipts.
The policy could select the purple pack row on 24/24 projections, up from
0/24. This counts offers. No subsequent choices or outcomes were replayed.

The [native fixture](../../../tests/fixtures/science_supply.lua) gives a
separate test force seven feedstocks, prerequisite research and bonuses,
power, construction parts, robots and a lab. It moves counted outputs
between row endpoints and into the lab. The short test checks native
crafts and lab use across 16 bot-built rows. In an extended local 2.1.26
fixture, native MP4 research finished at tick 6,562,676 with 1,819 of each
pack consumed. This isolates assembly and research from exploration,
material acquisition, inter-row routing and autonomous construction order.

For adoption, freeze matched disposable copies of earned C6 and fresh
starts separately. Compare funded packets, distinct products delivered,
the first complete set consumed, useful research units per game minute,
strict milestones and native victory over the common window. Include
stalls and failures. Keep the same runner speed and host admission policy.

### Construction queue candidate (2026-12-12)

[Construction queue](ops-construction-queue.json) adds only
`ops_construction_queue` to [rate frontier](ops-science-rate-frontier.json).
Compare on matched C0 starts. Measure time from missing part to installation,
time to finish the outstanding balance after partial installation, actual
prerequisite crafts, repeat selections while a matching order advances
and lab consumption in packs per game second.
Both arms retain district completion checks and the same routing code.
The candidate is off by default.

### Science throughput candidates (2026-12-12)

Each candidate adds one setting to
[`ops-dedicated-science-seq-shared-no-scoped-loan-recovery`](ops-dedicated-science-seq-shared-no-scoped-loan-recovery.json).
All are off by default. SPS observation and the first bounded search failure
capture on `scale_production` are common instrumentation.

- [Rate frontier](ops-science-rate-frontier.json) exposes direct assembler
  inputs of unfinished packs. Expansion requires a recent production deficit,
  nominal capacity below both demand and the output lane limit, and advancing
  craft counters on the same working units across two surveys of the entire
  acknowledged row. A draft can be reconciled and cannot authorize growth.
- [Route focus](ops-science-route-focus.json) switches science row and lab
  belt searches to weighted A* (1.5) after half the expansion budget. It can
  change route cost. The invocation journal records the first actual switch
  as `science_route_focus`, including the expansion count and search result.
  A route can still fail validation. Check both the bill and funded dispatch. The label cap,
  live reach, pairing, footprint and construction checks still apply.
- [Repair budget](ops-science-repair-budget.json) checks fresh replacement
  drills when tunnel ends are short. It considers up to six surveyed centers
  at the same inlet with at most 2,000 expansions each. It charges the new
  cell, surface link and turn, rechecks the proposed owner's full bill and
  retains the original proposal if no funded alternative passes. Existing
  pinned plans and final submission guards remain authoritative.

Use a new frozen disposable cohort for each contrast. Measure offers, picks,
funded packets, commissioning, rate by pack, complete sets/s and useful
research over the common paired interval. See the [SPS contract](../Laya_Clean_Runner.md).

Format and fields: `training/laya_variants.py`. Runner: `tools/laya_experiment.py`.
Adopted, null and superseded variants live in [`archive/`](archive/README.md) with their verdicts.

Declare its action path (`geometry` or `deterministic`) and predicate/window.
Matching policy RNG seeds on one copied save is not unseen-terrain evaluation.
What a variant may change:

- **Docs and rules:** `catalog` (another catalog quoting the docs) or
  `catalog_patch` (per-rule overrides, usually `prefer` weights). Quotes are
  still verified against their source documents.
- **Context sent to Laya:** `settings.guideline_limit`, `per_need_checked`,
  `per_need_shown`, `stock_rate`, `rate_window_ticks`.
- **Policy:** `policy.epsilon` (exploration floor, 0–1). Zero removes the uniform component but preserves seeded weighted sampling; the default remains 0.15.
  Learned variants also declare `policy.model_path` and `policy.model_sha256`,
  the full lowercase SHA-256 of the inference JSON. Paths can be absolute,
  home-relative (`~/...`), or repository-relative. The cohort freeze copies
  the verified bytes per arm. Both runners verify those bytes before connecting
  to the world. Exact ops checkpoints include the verified model and preserve
  policy parameters and RNG state across recovery.
- **Runtime:** `runtime.speed`; geometry uses `settings.stall_decisions`.
  Ops has a separate 18,000-tick stall constant; that setting does not tune it.
- **Optional ops mechanics:** `settings.mall_loan_reconciliation` exposes a
  measured ready-loan choice; `settings.decision_wait_schedule` shortens selected
  waits on the elapsed game clock. Defaults are false/off. See the
  [October 23 contracts and proposed contrasts](../Laya_Mall_Utilization_2026-10-23.md).
  `ops-ready-loans` and the user-selected `ops-wait-linear3` isolate those factors;
  `ops-wait-growth5` and `ops-wait-sqrt` retain earlier timing alternatives.
  These files use the standard ops catalog. To compare against another admitted
  baseline, overlay only their named settings onto that baseline's full variant.
- **Default-off deterministic levers (2026-11-18):**
  `settings.ops_ac_loan_unlocks_slots` (`ops-ac-loan-unlocks-slots`) counts a
  completed advanced-circuit bootstrap loan as "AC production started" for the
  bootstrap-mall slot cap only, unblocking the C6 consumer cell;
  `settings.ops_oil_kit_caps` (`ops-oil-kit-caps`) pins bill-sized standing mall
  caps on the oil-ladder kit (pipe, poles, refinery, pumpjack,
  pipe-to-ground, chemical-plant, offshore-pump) while the bootstrap mall
  rations, so one batch covers the whole ladder. Neither changes
  production-capability semantics or default behavior; both act inside the
  deterministic runtime and log their action lines
  ("AC BOOTSTRAP SEED DELIVERED", "OIL KIT MALL CAP") to the runner log.
- **`settings.ops_kit_loan_promotion` (`ops-kit-loan-promotion`, 2026-11-18):**
  a construction-kit item that has been re-borrowed 3+ times
  (assembling-machine-1, electronic-circuit) keeps its next FULFILLED loan
  cell as a standing producer, behind the same baseline-quota guard as the
  core-mall promotion; hosts below quota still restore. Default off; logs
  "KIT LOAN PROMOTION" per conversion. Targets G1's C6 proposal 3 (the
  post-C6a kit re-borrow churn: s85327 re-borrowed assembling-machine-1 6
  times and electronic-circuit 12 times while every fulfilled loan
  restored).
- **`settings.ops_ac_consumer_batch` (`ops-ac-consumer-batch`, 2026-11-19):**
  with the independent mall not ready and no module stocked, the
  productivity-module AC consumer is made as a finite borrowed-cell batch (the
  rationed-batch loan assembling-machine-1 uses) instead of a standing
  consumer cell with its own construction kit bill. Default off; logs "AC
  CONSUMER BATCH (ops_ac_consumer_batch)" once per run. Targets the
  laya-lever-screen-90 finding that 21/21 AC-seed runs chose a consumer
  option 215 times and built none (`material_shortage` on the standing cell's
  kit, mainly passive-provider-chest). `ops-ac-consumer-batch-slots` combines
  it with `ops-ac-loan-unlocks-slots`.
  `ops-plate-capacity-gate` (plate-gate repeat: C6a 10/40 against 13/40, C6
  0/80) and its stack on that combo (`ops-plate-gate-ac-consumer-slots`) are
  [archived](archive/README.md).
- **`ops-service-kit-stock` (2026-11-20):** applies a 0.05 weight to a
  permanent service when the network counts of the components short in its
  last matching construction refusal are unchanged. This patch leaves the
  option available for exploration. Overlay only the preference onto a
  matched baseline. See the [performance plan](../Laya_Performance_Plan_2026-11-20.md).
- **`settings.ops_post_ac_finite_batch` (`ops-ladder-post-ac-finite-batch`, 2026-11-26):**
  after advanced circuits unlock the independent mall, finite demand-owned
  rationed items (such as `chemical-plant` and `pipe-to-ground` for the sulfur
  cell) fall back to borrowing an idle mall half for their exact finite target
  whenever a dedicated cell cannot be funded without stealing reserved hardware
  or no open slot remains, and the sole `advanced-circuit` cell is protected
  from being borrowed. Default off; logs `POST-AC FINITE BATCH (ops_post_ac_finite_batch)`.
  Targets the `laya-c7-scaleup-200c-20261125` and `laya-c7-threads-pilot-12-20261126`
  finding that `op.produce.chemical-plant` succeeded 0/20 times because
  `paired_mall_*` stacked 18–24 chest/AM1 reservations behind earlier cells.
  `ops-ladder-post-ac-finite-batch-fast-loan` adds only `ops_fast_loan_poll`
  on top of `ops-ladder-post-ac-finite-batch` for single-factor stacking tests.
- **`settings.ops_shared_intermediate_lines` ([treatment](ops-shared-intermediate-lines.json)).**
  Adds a choice for a funded belt-fed row for eligible single-input
  intermediates such as gears and cable. The first row targets combined named
  consumer demand with normal production headroom. Observed upstream capacity
  and the supported belt lanes cap the offered size. The funded planner
  rechecks the selected size, and a submitted plan keeps its original count
  on retry. Planned and observed draw for the same consumer count once.
  Repeated starvation must identify the same missing input on the same
  installed consumer. The row prioritizes its onward belt and makes surplus
  available to the construction mall through a provider. Mall growth stays
  available while the row commissions. A retry works from the acknowledged
  layout and resumes energizing its installed hardware before registering
  supply. An ongoing need whose recipe uses a registered shared output can
  select the permanent production operation. Its belt input uses the named
  tap after the executor confirms the tap's installation and connection.
  A matched trial should measure actual
  deliveries to the downstream consumer and mall before shifting production
  out of the mall. The separate fixed six-machine gear comparison retains its
  explicit size and common iron-supply requirement.
- **`settings.ops_conversion_input_resume` ([treatment](ops-ladder-post-ac-finite-batch-conversion-input-resume.json)).**
  Adds one setting to [standard post-AC finite batching](ops-ladder-post-ac-finite-batch.json)
  with identical guidance and sampler settings. Starship control seed 99408
  installed its productivity-module row at decision 390 before returning a
  substation wait, leaving both steel inputs without incoming bridges.
  The runner offers the acknowledged row's remaining input work at the first
  eligible decision. Each selected belt leg uses the normal funded planner.
  Ghosts and connected transport in transit keep their original work and
  expose wait facts. The offer covers acknowledged chest-fed assembler rows
  pending their first craft. A distinct service target or a blocked row keeps
  its existing service options. Steel feeds require a connected route and
  loading inserter. An existing requester feed requires an active request, a
  serving logistic network and observed input or delivery to count as delivering.
- **`settings.ops_stage_delivery_yield`** controls how long a selected operation holds
  the decision loop for a funded stage delivery provider. If the chest is pending after
  the first construction diagnosis, the operation returns a typed construction wait. An observed
  coverage or material requirement takes precedence. Both arms use the same native
  placement centre, journalled owner, and reservation. The stage transfers items only
  after reading back the chest and matching its network. Measure time from submission
  to bot build, selected operation wall time, and the first independent operation
  that makes observed progress during the pending interval. [Control](ops-ladder-post-ac-finite-batch.json) · [Treatment](ops-ladder-post-ac-finite-batch-stage-delivery-yield.json)
- **`settings.ops_quad_mall_packing` ([treatment](ops-ladder-post-ac-finite-batch-quad-mall-packing.json)).**
  Compare with [standard post-AC finite batching](ops-ladder-post-ac-finite-batch.json).
  Starship seed 99408 had eight horizontal assemblers using five requesters and
  eight providers. The treatment tries a single north or south position around
  either of the first two paired requesters before spending another chest.
  Four built horizontal producers and four successful vertical additions can
  serve eight recipes with two requesters and four providers. Count
  `QUAD MALL PACKED` events, then read back occupied positions and actual chest
  counts. Funding, existing topology, loan tags, blocked ground, and provider
  contents can prevent exposure. Use the same executor with
  `container_configuration_preconditions` in both arms.
  See the [mechanism](../../deterministic/planning.md#packed-quad-mall).
- **`ops_research_supply_deficit` ([treatment](ops-postac-research-supply-deficit.json)).**
  Adds per-pack research supply facts to the post-AC finite-batch baseline when
  the requested research is running and its occupied labs are idle. Existing
  production operations can serve the deficit before S1. The report records
  first-craft prerequisites in the observed provider scope, with lab reachability
  and fluid delivery left unknown. The existing rules and seeded sampler still
  select among the available operations.
- **`settings.ops_loan_input_recovery` ([matched treatment](ops-ladder-post-ac-finite-batch-loan-recovery.json))**
  uses the tagged requester's own inventory and assigned bot deliveries, the
  assembler's input and feeding hands, and the material ledger's transferable
  allowance. A starved cell can receive a small transfer from the requester's network
  while preserving construction bills, foreign reservations and bot pickups. An unstarted final step can remake a
  credited ingredient after a guarded exhaustion check. A partial batch keeps
  its generation and exposes a measured missing input when it needs a feeder.
  A finished batch waits for physical output reconciliation before ordering
  more or yielding. A stocked pipe bill with a protected sole donor reports
  `pipe_durable_supply_unavailable`. Compare on matching seeds with
  `ops-ladder-post-ac-finite-batch`. Both worlds need the same executor version.
- **`settings.ops_reconcile_superseded_pipe_claim` ([treatment](ops-postac-reconcile-pipe-transfer.json), 2026-11-28)**
  adds guarded reconciliation to [standard post-AC finite batching](ops-ladder-post-ac-finite-batch.json).
  When a dispatched paired-mall donor's original slot is unavailable, its
  construction hold can be retired after the native journal confirms both the
  donor placement and a guarded permanent pipe transfer at that exact position.
  The promotion compares the surveyed assembler and requester unit IDs in the
  executor and stores the guard with the acknowledged submission. Readback must
  show both IDs still match, the original placed hardware is installed, and the
  standing pipe recipe and requester group have no loan on that side.
  The reconciliation invocation durably records its authorization before the
  allocator can reuse the old project ID. In chestbridge seed
  95459 the standard arm converted its electric-furnace cell to pipe and
  subsequently blocked nine purple selections on that obsolete claim. The
  arm logs `COMPACT PIPE TRANSFER VERIFIED` with the retired owner and
  transfer receipt. Use that event as exposure and require a native donor
  retry to get past the obsolete claim in validation.
- **Merged-main semantics (`ops-main-geometry-safety`, `ops-main-full-semantics`, 2026-11-27):**
  inside an operation session every merged-`main` builder behaviour in
  `orchestrator/session_semantics.py` follows `integrate` by default.
  `settings.ops_main_geometry_safety` re-enables Group 2A (geometric legality
  and diagnostics); `settings.ops_main_full_semantics` re-enables Groups 2A
  and 2B (layout, gate, retirement and reservation policy).
  `settings.main_behavior_overrides` (comma-separated names) re-enables single
  behaviours for bisection. The protected Nov 18 starter-chest return
  (`starter_provider_retention`) never flips. Default off; the runner logs the
  armed settings on its `LEVER:` line.
- **AC-phase gate levers (2026-11-27):** three single-factor arms. Each
  removes one September gate's wait for advanced-circuit production and uses a
  measured fact instead. All are default off; each logs its gate line and
  appears on the runner's `LEVER:` line.
  - `settings.ops_power_shortfall_unlocks_power_district`
    (`ops-power-shortfall-gate`): before AC, power-district construction
    proceeds only on a strict measured shortfall: load > 0 and
    1.25 × load > firm + 0.7 × solar, with the measured one-minute load and no
    load floor or tolerance. Firm generation includes any steam bridge. Zero
    load, equality, healthy headroom, and missing or malformed telemetry keep
    `POWER DISTRICT DEFERRED`. The arm logs `POWER SHORTFALL GATE`.
  - `settings.ops_steel_demand_unlocks_promotion`
    (`ops-steel-demand-promotion`): before AC, the compact steel seed is
    promoted to the six-furnace district when unmet steel demand exceeds five
    minutes of seed output. Unmet demand is requested stock above live steel
    plus open, unreserved steel bills. The built iron line must also cover the
    district's draw: 6 furnaces and 8 drills. After the seed succeeds, the ops
    menu offers `op.steel.promote` (`steel` with `promote` and the real steel
    target from bills, transactions or named prerequisites), and keeps it
    offered to resume an unfinished promotion until one succeeds. An explicit
    request is refused with a type, never answered with the seed's output:
    `needs_extend` names iron-plate when iron is short, and
    `steel_promotion_within_seed` means demand is within the seed's capacity.
    The arm logs `STEEL DEMAND GATE`.
  - `settings.ops_expandable_mall_grid` (`ops-expandable-mall-grid`): after
    AC, once neither fixed paired-mall bank (3 × 10 grid) has a legal half,
    the allocator takes empty sites in up to 10 overflow rows past the fixed
    grid's last row. Overflow cells use the same pitch, layout and an own
    substation, and pass the same footprint, collision, reserved-patch and
    reserved-district checks. The run records each overflow cell it places in
    `<ledger>.mall-overflow.json`, beside the run's material ledger and scoped
    to its episode, surface and force. Only those owned cells join counts,
    lookup, borrowing, upgrade areas and substation discovery. Hardware on an
    unclaimed overflow site is never paired with or counted. Without the run's
    ledger, no overflow is offered. The demand bank and pre-AC caps are
    unchanged.
- **Reservation lifecycle levers (2026-11-27):** three single-factor arms on the
  material reservation ledger. All are default off and appear on the runner's
  `LEVER:` line. The ledger's added project fields (`first_craft`,
  `released_hardware`, `produces`, `depends_on`) are written only when an arm
  sets them, so default ledgers stay byte-stable.
  - `settings.ops_release_placed_mall_bill` (`ops-release-placed-mall-bill`):
    a paired-mall half records its first-craft ingredient reserve. Its
    submission gate re-declares the surveyed still-owed hardware with that
    reserve on top. The reserve is held but never gates placing hardware.
    Survey-installed hardware joins the released record. Once the half is
    `constructing`, the session's post-operation upkeep reads back the cell's
    own placements. Held hardware above what the cell still owes (ghosted or
    unplaced parts) returns to the pool, capped by the parts read back
    installed. Ghosts never count as installed. The first-craft reserve stays
    held until the producer runs and the project closes. Unreadable telemetry
    releases nothing. The arm logs `MATERIAL PROJECT HARDWARE RELEASED`.
  - `settings.ops_dependency_depth_reservations`
    (`ops-dependency-depth-reservations`): committed construction is funded
    first in scalar order. Every waiting reservation is then funded in a stable
    topological order. A project producing an item (its target item, the
    products of the recipes its plan's machines run, or explicit `produces`)
    comes before every project whose outputs need that item (the recipe
    closure of its target item and `produces`, plus explicit `depends_on`),
    even at equal scalar priority. Unrelated projects keep
    `(-priority, sequence)`, and any cycle falls back to it.
    `material_reservations.audit_reservations(ledger)` is a read-only view of
    each project's priority, state, reserved and missing items, hold, and
    upstream projects.
  - `settings.ops_per_packet_oil_precheck` (`ops-per-packet-oil-precheck`):
    the opening oil cell's spine (coal belt, power backbone, crude and water
    sources, refinery, plastic, and their crude and petroleum pipelines) still
    passes one all-or-nothing material precheck. Each downstream sulfur packet
    is then checked alone against the stock its submission could claim: stock
    less foreign pending ghosts (the transaction's own exact ghosts keep their
    credit), less the spine and earlier admitted packets, then the real
    allocator on a never-saved ledger projection at packet priority. Funded
    packets submit, and so do packets whose short items are scheduled and held
    by no other reservation. Any other short packet is skipped. So is a packet
    the submission gate still refuses. The stage's `material_shortage` carries
    a typed `packet_blocked` entry naming each skipped packet and its missing
    items. The arm logs `OIL PACKET BLOCKED`. Other oil callers keep one
    all-or-nothing precheck.

- **C7–C9 scaling levers (2026-11-27)** are four default-off single-factor arms.
  - [`ops-scale-oil`](ops-scale-oil.json) offers `op.scale_oil` when the
    opening district stands and planned petroleum demand exceeds 36/s. The
    opening standard is four refineries, two plastic plants and an 80 crude/s
    target. Expansion uses the reserved growth corridor, validates both fluid
    links, and records the selected packets for replay. When local crude
    capacity is short, scaling surveys beyond the standard 120-tile radius
    (240 by default) and adds one patch at a time.
  - [`ops-unbounded-plate-extraction`](ops-unbounded-plate-extraction.json)
    advances copper and stone past the 96-drill phase once the post-plastic
    factory is independently supplied. A bounded second-collector refusal
    reports `search_exhausted`, `attempts`, `row_limit` (8) and
    `site_probe_limit` (300).
  - [`ops-measured-belt-furnace-gates`](ops-measured-belt-furnace-gates.json)
    uses measured iron-plate throughput for fast belts after electric-furnace
    production starts. It sizes stock-funded furnace headroom from measured
    draw. Missing, idle or non-finite telemetry uses the nominal 24 furnaces
    and 24 drills or the bootstrap caps of 12 iron, six copper, six stone
    and six steel furnaces, with the stock exception. The default steel
    seed cap is one furnace.
  - [`ops-hard-filter-dead-extensions`](ops-hard-filter-dead-extensions.json)
    withholds an extension with an unchanged terminal blocker while another
    non-wait option is available. Calling the ops runner with
    `force_extend=True` keeps those extensions eligible. Every arm also gets
    `no_progress_band` alongside the original capped `no_progress` count
    (`none` at 0, `repeat` at 1–4, `severe` at 5 and above).

Windows:

- **Local:** `--until-phase C0` or `C1` with a tick cap; fast, many seeds.
- **Long:** a later phase and a larger cap; fewer seeds.
- **Shared acceptance:** `--actions deterministic --until-accepted C2` with
  a larger tick cap continues through proxy C2 until the unchanged shared
  predicate passes or another bounded stop occurs. Keep these results
  separate from earlier proxy-terminated windows.

The harness supports up to 40 isolated worlds with explicit disjoint game/RCON
port ranges. Capacity is not proof of sustained throughput: check runtime
health before increasing a live fleet. Generated catalogs are atomically
replaced so simultaneous episode startup cannot read a partial file.

Matched cohorts run under `tools/run_laya_batch.py` with a fixed worker pool
and the shared host admission gate described in [the scheduler runbook](../Laya_Host_Scheduler.md).
For a separately planned full cohort, size scales with arm count, including
validation (user, 2026-11-27): **2 arms → 120, 3 → 150, 4 → 180, 5 → 200** jobs. Run an 18–20 job
validation stage first (3 arms: 18 validation + 132 continuation) to catch
major regressions or unseen bugs, then the continuation once it clears. The
table and split live in `COHORT_SIZE_BY_ARMS` / `cohort_size_rule()` in
`tools/laya_regression_scheduler.py` and are recorded in each `freeze.json`.
They apply to measurement and saved-world cohorts; `mixed-start-v1` keeps its
120–150 job band. See [the scheduler runbook](../Laya_Host_Scheduler.md#full-cohort-size-by-arm-count-2026-11-27).
Arms rotate within successive seeds. Every planned job remains in status and
`report.json`, including interrupted, failed and unstarted jobs. `until` is the
hard cohort deadline: the harness stops admitting a job unless its wall window
fits and caps running jobs at that deadline. A partially admitted seed is not
a complete pair; the report explicitly counts complete pairs. Do not claim
whole-seed completion from job order alone.

Strict ever-passed, strict fresh-final, and `laya-c6-choice-output-v2` are
reported separately, with observed denominators. Missing observations remain
unknown. `failures` is a caught-exception count; typed outcome codes and bug
classifications are separate evidence. Archived independent per-cohort scaling
is under `experimental/old_workflows/per_cohort_adaptive_batch/`.

Run retention: when a host-budget cohort finishes, its controller runs
`tools/laya_run_retention.py` over the registry. The newest 300 runs on the
host stay whole, as do each cohort's best and median runs (strict final
milestones, then proxy phases, then game time to the top phase). Older runs
of terminal cohorts keep only their fine-tuning data (`evidence/`, decision
records, outcomes and manifests), zstd-compressed and hash-verified, in
`data/laya-finetune-corpus/<hostname>/`; the world directory becomes a
`CONDENSED.json` pointer. Cohorts with active or resumable (interrupted) jobs
are never touched, so their checkpoints survive. The `zstd` CLI must be on
`PATH` (the Python 3.11 campaign venv has no `compression.zstd`); retention
preflights it and refuses to copy or delete anything when it is missing. Override
with batch `"retention": {"keep_recent_runs": N}` or `{"enabled": false}`, and
preview with `--dry-run`.

Per-file index rows retain the corpus's byte counts and SHA-256 format. The
source ledger may contain archive summaries from the initial cleanup and
per-run records from retention (`files`, `bytes`, `index`, `condensed_at`).
Refresh mirror-comparison manifests after adding runs; an old snapshot
manifest intentionally rejects new rows. If a run fails verification, the pass
stops before deleting it and the controller logs `retention_error`; repair the
reported data before retrying.

Before comparing, inspect effective option weights: every matching preference
multiplies, including overlapping entries in one rule. Change only the intended
factor, or declare all affected groups. The archived all-slot x1 arms
(`archive/ops-slots-others-1.json`, `archive/ops-no-idle-loans-others-1.json`) also
reduce gear/cable/circuit factors from 180 to 30; `ops-other-slots-1` isolates other slots.

Default adoption requires more long-window target completions on matched
conditions, no increase in safety/tool failures, and no earlier-service
regression. Preserve every planned job's terminal status; omitted crashes or
interrupted jobs cannot silently improve a denominator. The harness reports all planned statuses and complete pairs;
contract-bound reports retain every planned job and keep missing or inconsistent
evidence unknown. Legacy exports may lack final, C6 or typed-outcome evidence, and
legacy counters may include waits and shortages; keep them separate from typed
faults and caught exceptions. Check raw outcomes and observed
denominators alongside the report. Changing rate windows
changes acceptance conditions and is not a like-for-like promotion comparison.

An explicitly recorded early-milestone default is **provisional**, not evidence
that the long-window gate passed. Record the limited objective, full cohort,
known missing gates and required recheck. The October 7 mf30 adoption is such
an exception: Laya C1 improved, C2 remained zero. This cleanup preserves its
weights; it grants no additional variant adoption or production promotion.

Record experiment, report, decision and predicate version in `CURRENT_STATUS.md`,
then move the variant to [`archive/`](archive/README.md) with a one-line verdict. Generated catalogs (`generated/`) are disposable and
must be regenerated from synchronized sources for new runs.

### Declared contracts

A regression spec may opt in to `experiment_contract` version 1. It declares
`hypothesis`, `factor`, `arms` (one `control` and a `treatment` list covering
all other arms), `action_path` (the scheduler currently dispatches only `deterministic`),
`eligible_start`, `endpoint`, `predicate_version`, `window` (`game_ticks` and
`wall_seconds` matching the spec budgets), `sampling_unit`, `sampling_rule`,
`missing_outcome_rule` (`retain_all_planned_jobs`), and `adoption_rule`.
The scheduler binds canonical declaration bytes to the ordered plan and frozen
arm source identities before ready, and checks the binding before reservation.
The artifact is published exclusively after flushing its complete bytes. Reports
group jobs by the bound plan, preserving missing, conflicting and duplicate
status evidence as unknown. A damaged plan projection cannot change this
denominator; an unreadable binding makes the denominator unavailable explicitly.
A valid declaration does not establish effective factors, exposure, efficacy or
adoption eligibility. Older roots remain descriptive with eligibility unknown.
An optional contract `assignment` declaration uses `{"method":
"sha256-rotations-v1", "seed": 123}` (nonnegative integer seed; booleans are
invalid). Without it, existing ordering remains unchanged. The method groups
ordinary rows by origin, immutable checkpoint digest and seed, and mixed rows by pair ID; every
block must contain exactly one row per arm with matching remaining source,
seed and target identity. It sorts blocks and arms by SHA-256 of compact UTF-8
JSON arrays `[seed, "block", canonical_block_key]` and `[seed, "arm", arm]`,
with lexical tie breaks. The canonical block key is the compact JSON string
`[origin, bundle_sha256, seed]` (null digest for a full origin) or `[pair_id]`.
A checkpoint directory may relocate during freezing without changing its digest.
The sorted arm sequence rotates left by the zero-based
block index modulo arm count. Thus each arm occurs in each position equally
across every complete cycle of N blocks; across a remainder, position counts
for any two arms differ by at most one. This is a global guarantee, not a
per-origin guarantee. The declared method and seed and resulting exact plan
are bound before ready and the assignment is recomputed before admission.
This scheduling assignment does not establish exposure, effective factors,
inference eligibility, efficacy or adoption. Effective-factor validation and
runtime exposure telemetry remain follow-up work; RC11 is incomplete.

### Fresh C0 runs with a control subset

When the user explicitly requests fewer fresh controls than treatments,
declare `sha256-control-subset-v1` with the assignment seed, the exact
`control` arm name and distinct `control_seeds` drawn from the policy seeds.
Only full C0 starts are eligible. Every seed gets every treatment.
Selected seeds also receive a control in that seed's contiguous block.
Use the same hashed block order as above. Rotate the arms independently
within each block size, preserving the original two-arm order. For a
10/20/20/20 comparison this yields ten four-arm and ten three-arm blocks.
Freeze the subset before dispatch. Report fresh control comparisons separately from
the additional treatment starts and any historical same-seed comparisons.
Never fill a failed or missing fresh job with a historical observation.

### Manipulation check

A treatment arm may declare `manipulation_check` in its `arms` entry: the
exposure that must be observed for the treatment to count. Forms, all measured
per job from `evidence/decision-states.jsonl` (`tools/laya_manipulation_check.py`):
`offered`, `chosen` or `succeeded` (`outcome.ok`) with one `option_id` or
`family`; `rule_applied` with `rule` (in `choice.rules`); `network_stock` with
`item` (largest provider network stock in any decision record). A job shows the
exposure when its measure reaches `at_least` (default 1). After the arm's first
`after_jobs` (K, default 6) finished jobs that have decision records, fewer than
`min_jobs` (default 1) showing it fails the check: the arm's queued jobs become
`cancelled` with `manipulation_check_failed`, running jobs are untouched, and
the verdict is kept in the status `manipulation_checks` and the report's
`manipulation_check`. Freeze refuses an unknown form, K above the arm's planned
jobs, and a family, option family or rule absent from the frozen arm. It cannot
see a default-off switch, so declare an exposure the control cannot produce.
Arms without the field, and cohorts with none, behave as before. A passed check
shows exposure only, not efficacy or adoption eligibility.

## MP4 planner diagnostics — 2026-12-12 (not adopted)

Against `ops-dedicated-science-seq-shared-no-scoped-loan-recovery` on the **same code**,
each of the following changes one setting. Use disposable C6 reloads only, not inherited
MP4, and keep the native grid, pack consumption, research, timing and stall receipts.

- `ops-sustained-grid-deficit`: qualify the explicit steam option by observed load and
  same-grid satisfaction below 95% for at least 3,600 ticks across four or more distinct
  samples, maximum gap 1,800 ticks. A healthy or unknown sample resets the streak.
  Expose the streak in `physical_supply.grids`. This rejects short bursts, not all
  possible roboport charging. It does not change nested deterministic power paths,
  the one-minute consumption check, or the independent local wiring option.
- `ops-remote-power-consumers`: include distressed drills and labs on the same native
  survey as the assemblers. Keep them out of product delivery totals. Measure verified
  reconnections, not just option selections or pole placements.
- `ops-science-workfront`: permit a second chain in pack order when the selected
  final pack row is under construction or awaiting first craft. Retain both resumptions;
  do not treat a shared precursor, shortage or uncertain readback as permission to open
  another chain. Lab source repairs remain independent. Check first physical delivery,
  unfunded bills and whether the earlier chain loses service.
- `ops-early-input-capacity`: before lab readiness, use the same repeated single-input
  shortage and theoretical rate test as after readiness, but require all owned suppliers
  to be working on both samples. Do not grow a blocked source to fix a dry destination.
- `ops-batch-intermediate-demand`: group compatible working consumer surveys into one
  read at a single tick. Keep unknown speed unknown. Compare operation wall and RCON
  counts as well as goal outcomes; batching does not change any construction check.
- `ops-chemical-source-power`: check pole footprints for the plant/refinery and
  inserters after pipe routing and again before first dispatch. If medium poles
  cannot reach an installed load, allow a perimeter substation covering the cell.
  A site is not a wire route, funded build, or delivery: check native power, first
  output transfer and downstream science separately. Explicit bridge calls are unchanged.
- `ops-mall-capacity-retry`: a newly observed full bootstrap bank matching the last
  refusal's cap and occupancy is a site-retry fact for that exact zero-output request.
  Use the existing soft retry preference. Forget the fact on a newer request, observed
  build progress, changed or unknown budget, or after 7,200 ticks. No slots are freed,
  no menu entries removed, and material reservations do not establish admission.
  Check actual refusals, productive alternatives and lab deliveries, not just weights.
- `ops-first-lab-arrival`: credit the first observed supply of each required pack to
  an owned, powered lab frontier once per episode, including verified installed lanes
  while other lanes are missing. Require new production and no initial lab stock of
  that pack. Persist receipts across resumes. This changes stall timing alone, not
  research acceptance, and never credits continuing output or rebuilding the lane.
- `ops-science-belt-budget`: for a new science row or lab feed short of underground
  belts, compare one surface-favoring route on the same survey. Require fewer pairs and
  enough owner-available surface belts after obligations and earlier work. No edits
  to installed feeds; dispatch still verifies the full bill and route legality.
- `ops-science-flow-trace`: on a dry first-craft handoff, sample verified upstream
  producers, competing provider and directed belt segments together. Sparse samples
  are not proof of disconnection. Use this as the **control** for
  `ops-provider-cap-before-power`: same trace, but set the unit-guarded inventory
  bar on a verified installed tap before power repair can yield to the mall. Keep the
  power wait and require independent physical delivery. Check the actual bar and
  downstream flow; an inventory bar restricts slots, not the total rate of withdrawals.
- `ops-science-project-demand`: mark an existing `produce` offer as serving a goal
  when a current goal lab or dedicated science request last reported that item short
  and its exact owner still has a matching, balanced `supply_wait` deficit. Unrelated
  decisions do not erase the link. This is goal ancestry, not proof of transferable
  stock or delivery. It adds no offers and changes no stock targets, reservations,
  legality checks, weights or exploration. Check funded dispatch, physical lab feeds
  and native research against the same-code control; watch for displaced science work.
- `ops-science-feed-capacity`: if the same acknowledged science machine twice
  lacks only its plate input, compare its row's reserved science demand to the
  single bound furnace, not global smelting or logistic inventory. A compatible
  inlet can request a supplementary foundation branch at the uncovered rate.
  Recheck connected ore and competing draws, installed unit identities, headings,
  route legality and full funding. Preserve the original feed; do not join mixed
  lanes. A verified route is not proof of additional throughput. Compare physical
  branch activation, downstream crafts, deliveries and earned research against
  the same-build control, including costs to other foundation users.
- `ops-power-bridge-continuation`: against `ops-sustained-grid-deficit`, carry
  an acknowledged partial bridge across unrelated operations. Re-offer the
  existing bridge action at its exact pole only when a current same-grid drill
  or lab is unpowered with demand but no generation or delivery. Keep one offer
  per grid; record the prefix, outstanding bill and consumer units. The bill
  does not grant stock. Check new pole installation, generation and consumer
  operation separately; ignore transient low satisfaction on generating grids.
- `ops-mall-outlet-clearance`: against `ops-sustained-grid-deficit`, check
  each configured lender's actual output arm and provider for room for its
  held stack followed by one craft. Keep the existing order and protections;
  recheck the selected outlet before configuring the next step or promoting
  a loan. A blocked in-flight batch stays owned. Compare observed refusals,
  use of alternate halves, first provider delivery and downstream progress,
  not merely the count of completed crafts or total network stock.
- `ops-mall-displaced-input` against `ops-mall-outlet-clearance`: before a
  new direct loan consumes the lender's product, separate live machines on
  acknowledged belt-only science rows from potential logistic alternatives.
  If the only other machine is the owned lender, price its gross input bill
  against transferable stock after pending work and foreign reservations.
  Only a verified shortfall can select a finite prerequisite on the same
  machine. Require matching network counts and an open outlet for that step.
  Keep existing loans, other inputs, credit, eligibility and release guards
  unchanged. Compare `mall_displaced_input` facts, actual deliveries, displaced
  work and native research at the earlier paired endpoint. No inventory move.
- `ops-mall-donor-gate`: against `ops-sustained-grid-deficit`, retain the
  verified original stop condition of a standing, non-anchor machine across
  a temporary loan. The requester tag references the episode's acknowledged
  guarded borrow, not a target inferred from a sibling. A current bill-backed
  target takes precedence. Compare gate readbacks, idle overproduction and
  legitimate shortfalls, then plastic delivery, pack consumption and MP4.
  Legacy loans do not acquire a guessed condition.
- `ops-mall-cap-ownership` against `ops-mall-donor-gate`: exclude just the
  live assembler sides with a guarded donor marker from routine chest-cap
  maintenance, including release-pending sides. A survey failure defers
  the refresh, not the normal release checks. `MALL CAP HELD` records the
  native tick, recipe, unit, requester and receipt. Compare borrower and
  standing-neighbor cap readbacks, same-unit returns, retained markers and
  downstream production. This neither clears existing circuit conditions
  nor promotes an unverified return to success.
- `ops-finish-science-provider`: against `ops-provider-cap-before-power`,
  expose the outstanding slot bar on an installed, fully open science tap
  even when fallback to the mall has satisfied the stock request. Require
  the acknowledged pair, the exact live belt, arm and provider units and
  a native bar readback. Neither a slot limit nor mall stock proves that a
  circuit reached the belt-fed consumer. Compare those separately.
- `ops-observe-science-feed`: common control for `ops-observe-feed-chemical-power`.
  Both run `ops-science-feed-capacity` and record `outcome.feed_readback` at
  acknowledged construction, verified installation and up to 12 later samples.
  Native tick, belt lanes, participating units and craft deltas are diagnostic,
  never progress credit. A merge does not establish which source supplied a
  craft. Only `ops_chemical_source_power` differs. Check installed power at
  the plastic discharge arm, delivered input, blue consumption and earned MP4;
  an unexposed chemical treatment cannot test the physical hypothesis.
- `ops-paid-mall-hardware` against `ops-observe-feed-chemical-power`:
  deterministic paired-cell upkeep. When the assembler tier differs from
  today's catalog, match the unique paid submission to this episode, owner,
  sequence, half and hardware bill. Only installed hardware can be released;
  pending ghosts and the first-craft reserve stay held. Compare the next
  funded packet and displaced holds, not just the released count. Require
  actual provider stock and lab progress at equal native tick cutoffs.
- `ops-science-feed-reprice` against `ops-observe-science-feed`: after a
  verified supplement, a larger committed science draw can expose a separate
  `reprice_science_feed` choice for the same consumer. Require the exact
  acknowledged route, native row and belt checks, unchanged prior reservation,
  connected ore and room after other branches and the mall. Increase only
  that booked rate; never place a second route or debit construction stock.
  Compare the review and its refusals (`tools.laya_feed_report`), subsequent
  branch admissions and research end points. This is accounting, not belt
  throttling, delivery, or production credit.
- `ops-district-relief` against `ops-science-feed-capacity`: report a ceiling
  for the marginal gain of a furnace tier at the *current connected ore rate*.
  Two consecutive fresh surveys of the same district with majority full output
  and no starved or unpowered furnace distinguish backpressure from a measured
  smelting bottleneck. A new tier on an otherwise satisfied plate no longer
  inherits the global delivery-short bonus in that case. Keep the expansion
  legal, preserve explicit and pending work, and restart the sample pair on
  resume. Compare material spend, actual connections and science delivery.
- `ops-power-bridge-receipts` against `ops-power-bridge-continuation`:
  retain the acknowledged prefix even if a powered frontier immediately
  discovers a shortage for the next hop. The remaining route bill is not a
  reservation or a network stock target. In both arms, `bridge_survey` in the decision
  journal distinguishes requested anchors, actual pole units, matched
  low-power loads and eligible flow grids, including null for a missing read.
  Check subsequent paid poles and actual consumer power and output separately.
  No new route, generation criterion, supply authority or progress credit.

- `ops-power-bridge-projection` against `ops-power-bridge-receipts`: after a
  powered, acknowledged prefix, check the **one next hop** as a fresh submission
  on an isolated ledger. `next_hop_preview` is neither a reservation nor a
  placement. Keep every physical commitment and rerun ordinary funding at
  dispatch. Compare predicted shortages with actual paid hops, powered loads
  and science, not with gross network inventory.
- `ops-power-bridge-pairs` against `ops-power-bridge-projection`: record
  `bridge_survey.machine_pairs` for the actual arm targeted by a paid bridge.
  One surveyed assembler, its attached arm and the original pole must share
  a native network; both loads must have no power on the same dead flow grid.
  Reuse the pole continuation, one option per grid, without changing power
  geometry or weights. Compare actual powered units, crafts and delivered
  science by the earlier native cutoff. A surveyed link is not a repair.
- `ops-power-bridge-finish` against `ops-power-bridge-pairs`: once a prior
  segment is verified installed and powered, try one projected declaration
  for the whole remaining route before cutting it short. Keep the ordinary
  prefix if a hold on a bridge material would shrink, the owner is busy,
  or the full quote fails. Recheck at submission before acquiring a hold;
  do not relocate an obstructing pole for a longer route. Normal geometry,
  funding, ghost and installation checks still apply. Measure connected
  loads and resumed work at matched ticks, not projected affordability.
- `ops-funded-compact-seed` against `ops-science-project-demand`: let a
  new, fully reserved finite paired half use stocked inputs before establishing
  their permanent production. Price the hardware, every craft still owed and
  a bounded requester refill against the owner's actual spendable stock after
  ghosts and other holds. Recheck before dispatch; the first craft is not
  charged twice. Keep the output gate, normal placement checks and unbacked
  input flag. Compare planned and verified `funded_compact_seed` facts in the
  invocation journal with paid ghosts, commissioned recipes, transfer to the
  consumer and eventual replenishment. No effect on a pending commissioning,
  an existing or promoted line, or a standing production request.

Non-goals: automatic adoption, exemptions from material ownership or site validation,
and changing what counts as C7–C9. End-to-end evidence is newly made and consumed
science and native MP4 completion under equal budgets, not the option count.
- `ops-steel-seed-readback` against `ops-science-project-demand`: diagnostic
  only. On a disposable research run, after the draw and before execution,
  `steel_seed_readback` records one native survey of the eight units in the
  acknowledged direct-mining seed. Its `tick` is not the decision tick. Empty
  mining area, absent target **and** `no_minable_resources` identify depletion;
  a low buffer, idle recipe or historical craft count cannot. Adjacent same-unit
  counters and provider net change are separate from delivery and production
  capacity. Missing observations break the interval. No site, funding, gate,
  score, menu or milestone changes. Use identical instrumentation in both arms
  of a subsequent repair test; additional read time is not a treatment gain.
- `ops-steel-lab-relocate-only`, `ops-steel-protect-uncommissioned-mall`, and
  `ops-steel-require-provider-logistic-before-retire` against
  `ops-steel-seed-finite`: opt-in Wave 3 safety levers isolated from Wave 2
  findings (`laya-miniship-2126-drive-w2-24-20261217`). `ops_lab_relocate_only`
  enables uncommitted lab grid relocation on collision or failed belt routing
  without reserving lab tiles during initial iron refinery siting;
  `ops_protect_uncommissioned_mall` excludes active `dispatch_started` paired
  mall cells from bootstrap loan borrowing until commissioned;
  `ops_require_provider_logistic_before_retire` defers pioneer starter
  retirement when the replacement refinery's provider chest lacks logistic
  network coverage.
- `ops-steel-roboport-hookup-siting`, `ops-steel-quota-aware-loan-borrow`, and
  `ops-steel-exhausted-loan-restore` against `ops-steel-seed-finite`: opt-in
  Wave 4 levers from `steel-40` and `laya-miniship-2126-drive-w3-24-20261217`.
  `ops_roboport_hookup_siting` sites coverage roboports outside district
  placement claims with a free terminal-pole ring, falls back once to the
  unclaimed-tile site, and pre-stages port power with the 4×4 footprint
  (219 `power_bridge_anchor_wait` rings in steel-40);
  `ops_quota_aware_loan_borrow` lets permanent pipe conversion borrow only
  donors its standing-quota guard converts and otherwise opens a standing pipe
  cell (38 borrow-and-restore decisions on the sole transport-belt cell in
  `C0-w3_full_scale-s206152`); `ops_exhausted_loan_restore` returns the donor
  of an unstarted loan step on a verifiably absent raw input and refuses fresh
  borrows while a needed raw input is absent from the network (105 boiler and
  stone-furnace decisions on `stone: verified_exhaustion` in
  `C0-w3_c6_green_labs-s206152`).
- `ops-steel-pole-self-borrow-fallback` against `ops-steel-seed-finite`: opt-in
  Wave 4 lever (`ops_pole_self_borrow_fallback`) that falls back to borrowing an
  already-powered mall cell when building `medium-electric-pole` fails with a
  `material_shortage` referencing `medium-electric-pole` (breaking the circular
  `power_bridge` self-deadlock seen 30× in `C0-w3_c6_green_labs-s206153` and
  20× in `s99615`).
- Staged diagnostic ladder bundles (`ops-steel-w2-c6-boot`,
  `ops-steel-w2-green-labs`, `ops-steel-w2-full-scale`,
  `ops-steel-w3-c6-green-labs`, `ops-steel-w3-full-scale`,
  `ops-steel-w4-full-scale`, `ops-steel-w5-blue-purple`): multi-flag diagnostic
  variants evaluated across the 2026-12-17 8-hour Miniship improvement drive;
  non-adopting and not single-factor causal proofs.
- `ops-steel-propagated-science-demand` and `ops-steel-parallel-science-packs`
  against `ops-steel-seed-finite`: opt-in science planning fixes targeting why
  blue and purple science failed to start after the redesign.
  `ops_propagated_science_demand` propagates effective downstream science
  demand (instead of full 1-machine nominal rates) through dedicated
  intermediates (`inserter`, `electronic-circuit`, `iron-stick`, `pipe`,
  `copper-cable`, `iron-gear-wheel`) and recursively across all plate-trunk
  ports, fixing the 12×–18× over-booking that triggered false `needs_extend`
  refusals on 6-furnace iron and copper refineries. Shared belt admission
  uses the same bounded draw, retaining higher prior bookings, other
  consumers and the provider allowance. Without a bound, the whole-machine
  limit still applies.
  `ops_parallel_science_packs` opens green, blue, and purple pack operations in
  parallel once `automation-science-pack` is commissioned, removing the
  sequential pack lockout when green stalls or before phase `S1`.
- `ops-steel-exclude-steel-seed-drills`,
  `ops-steel-shared-requester-loan-delivery`, and
  `ops-steel-steel-trunk-tail-feed` against `ops-steel-seed-finite` (plus
  diagnostic bundle `ops-steel-w5-frontier`): opt-in Wave 5 frontier fixes
  from Wave 2–4 journals. `ops_exclude_steel_seed_drills` excludes independent
  steel-seed drills in `.steel-seed.json` from `iron-plate` mining stage scans
  (fixing `bootstrap_lifecycle_conflict: iron-plate transport source moved` and
  `iron-ore refinery feed requires an existing source belt` across 4 Wave 2–3
  runs); `ops_shared_requester_loan_delivery` permits loan input delivery and
  reclaim on a paired mall requester shared only with its opposite-side standing
  mall sibling (fixing 35× `mall_loan_input_unavailable: request_ownership_unverified`
  in `C0-w4_full_scale-s206152`); `ops_steel_trunk_tail_feed` allocates
  `steel_district` a shared `"steel-plate"` port on `foundation_plate_trunks`
  whenever an `iron-plate` trunk row already exists (fixing `steel_district`
  splitter collisions on `iron-plate` science trunks while keeping downstream
  science trunk extensions unblocked).
- `ops-steel-transitive-stocked-loan` and
  `ops-steel-trunk-head-underground-bypass` against `ops-steel-seed-finite`
  (also bundled in `ops-steel-w5-frontier`): opt-in Wave 5B fixes from Wave 3
  journals. `ops_transitive_stocked_loan` lets stocked-ingredient loans borrow a
  transitive gear/cable anchor when every direct ingredient depending on it is
  already stocked for the batch, or a stocked non-circuit direct assembler
  ingredient (fixing 330+ `rationed_mall_borrow_deferred` `splitter` deadlocks
  across `s206151` and `s206156`); `ops_trunk_head_underground_bypass` lets
  `foundation_plate_trunks` convert the owned terminal trunk belt into an
  underground-belt entrance to jump perpendicular obstructions immediately
  adjacent to `trunk_head` (fixing 17× `foundation_branch_iron-plate_3: blocked
  plate trunk placement` over `feed_iron-plate` in `C0-w3_full_scale-s206155`).
- `ops-steel-exclude-science-feedstock-chemical` against `ops-steel-seed-finite`
  (also bundled in `ops-steel-w5-frontier`): opt-in Wave 5C isolation lever
  (`ops_exclude_science_feedstock_chemical`) excluding dispatched
  `science_feedstocks` chemical plants (`plastic-bar`, `sulfur`, `sulfuric-acid`)
  from `stage_chemical` oil-cell checks and `autonomous_builder` chemical-ladder
  capability queries (fixing the `C0-w3_full_scale-s99615` deadlock where a
  belt-only dedicated science `plastic-bar` plant prevented the logistics-network
  oil cell from being built and starved `advanced-circuit` on
  `plastic-bar: verified_exhaustion`).
- `ops-steel-trunk-outlet-source-interface` and
  `ops-steel-suppress-raw-input-loan-retry` against `ops-steel-seed-finite`
  (plus diagnostic bundle `ops-steel-w6-frontier` = `ops-steel-w5-frontier` +
  both): opt-in Wave 6 levers from the `drive2-w5-12` journals.
  `ops_trunk_outlet_source_interface` rebuilds an owned plate-trunk outlet as
  an underground pair when its approach tile carries a foreign entity, and
  starts the dedicated row's route after the tunnel exit. In `s206153` the
  `iron-gear-wheel` outlet at (18.5, -21.5) was installed facing a pre-existing
  westbound `bridge_advanced-circuit_to_productivity-module` belt: it side-loaded
  plate into that belt and gave red science no legal source tile. Only a row's
  first packet converts; the trunk identity and science manifest stay unchanged.
  When `ops_trunk_head_underground_bypass` is also enabled and the trunk
  tip was deliberately left empty, the planner can tunnel both the trunk
  and a new outlet if every ordinary crossing fails. It verifies underground
  pairs together and reserves the tile beyond the outlet exit. Existing
  belts stay in place. The full packet still requires funding.
  `ops_suppress_raw_input_loan_retry` sets `unchanged_failure` on an option
  whose last refusal was `loan_raw_input_unavailable` while every named raw
  input is still absent from network stock. In `s206159`, 32 boiler or
  stone-furnace refusals on raw `stone` were each retried at full weight. The
  option stays explorable. Wave 6 also fixes two Wave 5 levers in place: the
  `ops_steel_trunk_tail_feed` site key (12× `unhashable type: 'list'` in
  `s206152`), and the `ops_trunk_head_underground_bypass` head check, which read
  native integer directions as the string `"east"` and never fired live
  (49× `foundation_branch_iron-plate_3` in `s99615`).
- `ops-steel-science-steel-power-fallback`, `ops-steel-verify-managed-ac-live`,
  `ops-steel-second-collector-own-corridor`, `ops-steel-trunk-surplus-rate` and
  `ops-steel-network-aware-construction-funding` against `ops-steel-seed-finite`
  (all five added to `ops-steel-w6-frontier`): opt-in Wave 6 package 2 levers
  from the `drive2-w5-12` journals.
  `ops_science_steel_power_fallback`: in `s206151` the steel-plate science
  source taps the iron trunk port at (36.5, -21.5), which stands on the iron-ore
  field. A dedicated belt row at y=-19.5 blocks the three adjacent cells. Every
  tunnel layout is placeable but has no ore-free pole site in reach, giving 8×
  `science_source_site_wait` "no ore-safe power hookup" for blue and engine-unit.
  After every ore-safe layout fails only its power check, a steel cell may take
  its terminal pole on ore, and dispatch wires it with an ore-permitting hookup.
  Entity collisions and reservations stay blocked. The tunnel layouts need
  `ops_smelter_belt_extension`, so the single-flag arm is a wiring check.
  `ops_verify_managed_ac_live`: in `s206155` the cached advanced-circuit cell at
  (55.5, 45.5) stayed `disabled_by_control_behavior` at 0 crafts. Its stock gate
  had closed at network stock. `op.produce.advanced-circuit` returned the cached
  `producing` 71×, and the ladder refused passive-provider-chest 88× until that
  cell crafted. The lever opens the gate one unit above network stock and holds
  that as a raised floor. It returns `managed_producer_first_craft` until the
  first craft proves the rung.
  `ops_second_collector_own_corridor`: `s206151`'s 10× iron
  `district_expansion_unbuildable` never reached the 8-row limit (1–3 rows
  surveyed). Rows at (30, 13) and (50, 4) were found, but every link failed
  `blocked_destination` at the owned tail (40, -9). That tile lies in the mine's
  own `mining_iron-ore` growth band, which a verified growth limit had removed
  from the owned corridor. The link may now cross that band; row siting, live
  entities and other claims are unchanged.
  `ops_steel_trunk_surplus_rate`: the tail trunk port is fed first, so booking
  less than the 6-furnace draw (3.75/s) would starve upstream science ports.
  When the trunk surplus cannot carry the full draw (`s206151`: 0.56/s;
  `s206159`: 24× `needs_extend`), the district uses the provider feed it uses
  without `ops_steel_trunk_tail_feed`. It acts only with that lever.
  `ops_network_aware_construction_funding`: in `s206152` a pending
  `passive-provider-chest` ghost waited 22× with `network_item_count=0`,
  `owner_allocatable=1`. The owner's funded stock sat outside the ghost's
  construction network, which the evidence shows held none. The wait now
  publishes that stock into the ghost's network once, using a storage chest
  before a passive provider. If nothing moves, it returns the bill to the mall.
- `ops-steel-prune-stale-same-side-loan-sections`, `ops-steel-seed-starvation-refeed`,
  `ops-steel-seed-capability-credit` and `ops-steel-partial-stocked-ladder-batch`
  against `ops-steel-seed-finite` (plus diagnostic bundle `ops-steel-w7-frontier` =
  `ops-steel-w6-frontier` + all four): opt-in Wave 7 levers from the `drive2-w6-12`
  journals.
  `ops_prune_stale_same_side_loan_sections`: in `s206151` 128 loan passes stopped at
  `request_ownership_unverified` while the network held 3,000–4,800 iron plates. Bots
  could not reach the requester, so delivery depended on the ownership check. Two of
  three cells had been converted to pipe by `PIPE MALL PERMANENT` from a loan that was
  never configured. That conversion clears only the loan tag, so `mall:inserter:left`
  and `mall:transport-belt:left` stayed active beside the next borrower's iron-plate
  request. The third cell shared its requester with the opposite half's live
  `mall-bootstrap:v4:…:right:…` loan tag, which the sibling rule did not cover. Borrow
  and promotion plans now clear every other same-side `mall:*:<side>` group on the
  shared requester. Python and native delivery accept an opposite-side v4 loan tag
  as the sibling.
  `ops_steel_seed_starvation_refeed`: the same one-drill mined seed at (18.5, 4.5)
  starved in `s206152`, `s99615` (iron furnace at 0 ore) and `s206155` (steel furnace
  at 4/5 iron for 500 s). It had made 630–984 steel. The seed stays the managed steel
  source, so nothing re-checked it. Poles (72× `existing_line_repair_wait` in
  `s206152`) and the six-furnace district starved on that same steel: `s206155`
  logged 60+ `steel_district` shortages of 6 electric furnaces plus 19–23 poles, and
  `s206152`/`s99615` had no district site in 240 candidates. Before any steel or
  steel-consumer production, one health read checks the seed. An exhausted drill, or
  an unchanged steel craft counter over 7,200 ticks while the furnace waits for
  ingredients, adds the existing one-inserter, one-requester intake. It feeds that
  furnace iron plate from the network and needs no iron belt terminal or steel. The
  feed is removed with the seed when the district retires it.
  `ops_steel_seed_capability_credit`: `s99615` parked oil-refinery 7× on
  `chemical_capability_wait: steel-plate` because the idle seed furnace has no recipe
  and the line survey misses it. A positive craft counter on the seed's steel furnace
  now credits the rung, so steel supply surfaces as a typed material shortage.
  `ops_partial_stocked_ladder_batch`: in `s206159`, `paired_mall_advanced-circuit`
  needed total stock `passive-provider-chest=5` (26× `material_shortage`). The
  passive-provider-chest batch at target 6 needed 6 advanced circuits but had 5 in
  stock, so the all-or-nothing rung check parked it as
  `chemical_capability_handoff: advanced-circuit`. A blocked finite batch now runs at
  the largest target that its stocked unstarted rungs fully cover (5 chests). Any
  rung outside the direct bill still parks it.
  Not fixed (Wave 8): `s206155` retried `extend iron-plate` 31× into
  `refinery_capacity_limit` (`needs_fast_belt`) while all 24 iron furnaces were
  output-blocked. Fast belts would not raise consumption, which was starved by the
  steel drought. `s206152` retried `extend iron-plate` 15× into
  `managed_extension_infrastructure_conflict` against a substation at (-16, -12) and
  a belt at (-13.5, -16.5) inside the extension footprint, although the terminal
  extension filter withheld the same option 159× in that run.
- `ops-steel-priority-respects-unchanged-failure`, `ops-steel-trunk-head-pole-clear-or-reserve`,
  `ops-steel-science-avoid-drill-drop-tiles` and `ops-steel-refinery-cutover-and-provider-guard`
  against `ops-steel-seed-finite` (plus diagnostic bundle `ops-steel-w8-frontier` =
  `ops-steel-w7-frontier` + all four): opt-in Wave 8 levers from the `drive2-w7-12`
  journals. Wave 8 also repairs `ops_steel_seed_starvation_refeed` in place.
  `ops_steel_seed_starvation_refeed` (repair): five W7 feeds were submitted
  (`s99615`, `s206151`, `s206152`, `s206153`, `s206159`) and added +0/+18/+0/+14/+0
  steel. The ghost did carry `iron-plate x100`: the executor configures and verifies it,
  and destroys a ghost that fails. The mod's `on_robot_built_entity` hook
  (`factorio_mod/control.lua` → `trash_requesters.revive_with_trash`) then recreates every
  bot-built player requester with only the trash flag and drops the request. After
  submission, the lever now checks the feed each pass. It resubmits missing owned ghosts,
  writes the request to the built chest with `configure_entity`, and stops only once the
  steel furnace's counter rises after configuration. The old `submitted` flag no longer
  ends recovery. No mod change is needed.
  `ops_priority_respects_unchanged_failure`: `mission.ops-construction-queue`
  `priority_over` floors an option at 4× its best ordinary peer, after
  `mission.ops-no-blind-retry` applied 0.05×. In `s206152` #571, boiler and
  stone-furnace carried `raw_input_unchanged` and `unchanged_failure`. Their weight still
  returned to 40.0 (4 × the 10.0 requester-chest peer), and the raw-stone loan was
  retried 19 times (#546–#591). W7 chose 254 options marked `unchanged_failure`. The
  runner now marks such options `priority_floor_suppressed`. The policy never lifts a
  marked option and never uses one as the peer floor.
  `ops_trunk_head_pole_clear_or_reserve`: in `s99615` the copper trunk row was saved at
  +263s, but its coverage wait yielded before any trunk ghost existed. At +281s the coal
  mine's `entity_power` bridge chained poles south from (133.5, 12.5) through spine tile
  (133.5, 20.5). That caused 89 `foundation_trunk_site_wait` outcomes at that tile
  (#111–#907, 606,755 ticks) and no red science. `extend_power` now blocks every saved
  row's whole spine plus its branch claims. `reserved_branch_tiles` alone never covered
  the spine. A trunk placement occupied only by own electric poles goes through the
  shared `relocate_obstructing_poles` path, which keeps wire links and dependents
  powered or refuses. Any other occupant keeps the site wait.
  `ops_science_avoid_drill_drop_tiles`: in `s206152` the electronic-circuit row's iron
  feed (placed +1264s) ran east along y=-13.5. The drills at (36.5..42.5, -15.5/-11.5)
  did not exist yet. The +1315s iron mine batch ("filling the current reserved
  corridor") then treated those same-tier, eastbound science belts as reusable
  collector, because `blocked_collector_belt_tiles` checks only name, heading and force.
  It placed six drills dropping onto them, which caused 23 `foreign_item_feed`
  refusals. The +1580s 12→24 batch extended the collector into (30.5, -13.5), which
  caused 8 `foreign_belt` refusals. Mine collector growth now refuses straight
  columns, parallel bands and second-collector sites on dedicated-science-owned tiles.
  Dedicated-science routing also reserves live drill (including ghost drill) and
  inserter drop tiles. Already contaminated rows are not repaired.
  `ops_refinery_cutover_and_provider_guard`: in `s206155`, `require_provider_link` read
  the installed replacement provider (-33.5, -24.5) on network 2. The previous outlet
  (-45.5, -24.5) had no logistic network: an +809s coverage gap was never closed. The
  check needs the two networks to be equal, so it could never pass. That caused 8
  `refinery_provider_coverage_wait` outcomes (#455–#493), the cutover never ran, six new
  furnaces stayed unfed, network iron stayed 0, and the run stalled at 496 decisions.
  A covered replacement now satisfies the link when the previous outlet is uncovered.
  The audit's over-credit premise is false: `capacity_fact` already takes
  min(connected ore, furnace ore), and `s206152` reported 6 connected drills at
  3.9 ore/s against 15 ore/s of furnaces. Its 18 idle furnaces were ore-starved
  because six drills fed the science belt and the 12→24 mine batch lacked 10 drills.
  Not fixed: the unfunded mine batch, the MEP/exclusive-loan `stock_outside_owner_scope`
  chain (`s206153`) and the `s206159` AC output route.

## Isolated follow-ups to Wave 8 (2026-12-18)

Each file adds one default-off setting to [Wave 8 frontier](ops-steel-w8-frontier.json).
The four changes postdate the campaign. None has passed the adoption gate.

| Candidate | Exposure to check | Native outcome |
|---|---|---|
| [Shorter power routes](ops-steel-w8-costly-bridge-route-search.json) | Expensive initial route or retry from a partially built bridge | Fewer paid poles and earlier power and pack delivery to the lab |
| [Uncommitted steel draw](ops-steel-w8-steel-port-uncommitted-release.json) | An unbuilt steel district reserves iron needed for circuits | Green production and delivery while steel still fits on recheck |
| [Steel requester coverage](ops-steel-w8-steel-seed-refeed-logistic-coverage.json) | An exhausted or starved seed has an uncovered intake | A covered requester receives iron and the furnace crafts beyond its buffer |
| [Steel site reselection](ops-steel-w8-unavailable-site-reselect.json) | The planner rejects the exact carried site as unavailable | A legal alternate district builds and produces steel |

Use identical C0 copies, matched elapsed windows and a shared Wave 8 control.
Keep discovery seed 99615 separate. A historical runner comparison requires
a separate frozen pre-redesign arm. Track science consumption, MP4 progress,
earlier services and faults across all planned jobs, including timeouts.

### Purple science rail supply (2026-12-18)

[Science smelter draw](ops-steel-w8-science-smelter-draw.json) adds
`ops_science_smelter_draw` to [uncommitted steel release](ops-steel-w8-steel-port-uncommitted-release.json).
The dedicated source builds one electric furnace. Its upstream request is
the smaller of the consumer's recipe-derived demand and that furnace's
nominal ingredient rate. The downstream goal stays unchanged. Existing
larger port bookings stay in place. This does not expand smelting capacity.

Wave 8 seed 206152 made no rail. Decision 514 requested 5 iron/s for one
steel furnace capable of using 0.625/s. Replaying the observed totals, the
smaller request passed at decisions 514 and 561. Neither change alone was
enough for the four refusals matching the terminal booking table (702, 705,
711, 716). Together they passed all four capacity checks. No claim about
releasing earlier reservations follows from the terminal table.

For an autonomous comparison, freeze the same starting world and compare
with uncommitted steel release alone. Track first rail, first purple craft,
pack consumption, steel service and MP4. The separate offline science bus
benchmark supplies its own construction stock and cannot establish adoption.

### Late smelter extension

The experimental `ops-purple-late-smelter.json` variant adds only
`ops_science_smelter_extension` to `ops-purple-w6-direct.json`. The
default is off. During a build, a verified shared smelter can add one
furnace beside its existing intake and return product to the same outlet.
Both consumers must already have a verified route. Combined demand must
exceed one furnace, with room, materials, power access and plate capacity
available on the same port. A dropped draft leaves its larger port booking
in place. A resumed repair requests only the missing pieces.

Compare on the same revision and fresh C0 seeds. Record whether the
opportunity arose, whether the extra furnace actually crafted, first
purple production and delivery, native consumption of each science pack
and earned research. A copied-save construction check cannot establish
an improvement in autonomous play.
