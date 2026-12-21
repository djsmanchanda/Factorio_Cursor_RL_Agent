<!-- Path: docs/rl/Laya_Current_Handoff.md | Purpose: Route resumption to the latest dated evidence for each Laya runtime without stale lifecycle instructions. -->

# Laya current evidence index

## 2026-12-21 15:35 IST — Queue independent comparisons for backfill

For future independent Miniship regression cohorts, declare the ongoing
campaign in [`backfill_after`](Laya_Host_Scheduler.md#backfill-independent-regression-cohorts-2026-12-21).
Keep validation and result dependencies in `after`. Freeze and launch with
the updated coordinator. The 40-job roboport comparison below remains on
its original strict schedule. An offline copy of that queue admitted seven
reservations at four occupied slots with a host cap of eleven. No additional
live worlds were started.

## 2026-12-21 13:36 IST — Roboport area comparison queued on Miniship

`laya-miniship-2126-roboport-area-40-20261221` runs from 4bfbdccd.
Admission waits on release of the modular recovery continuation. There are
30 fresh C0 area jobs and 10 fresh direct controls on a preselected subset
of those seeds. Assignment seed 41 alternates the lead arm within matched
pairs. Only `ops_roboport_area_planning` differs. Report all 40 outcomes,
the ten pairs, and the historical direct baselines separately. The latter
are indexed in `data/laya-orchestration/roboport-area-40-20261221/plan.json`
in the original project. At 13:37 IST all jobs were queued. The autoscaler
can admit up to 30 workers subject to host limits. Each job requests 6×
and 7,200 wall seconds. Cutoff is 2026-12-24 13:36:40 IST plus ten minutes
for cleanup. No automatic adoption or change to the active predecessor.

## 2026-12-21 08:37 IST — Shared science draft validation started on Miniship

The 80-job comparison uses c17858a9 in both arms. Only the draft arm enables
`ops_science_draft_demand` relative to the Wave 7 direct control. Both use
the prior 2.1.26 source, mods and 40 seeds, fresh C0, 6× requested speed,
7,200 wall seconds and no tick cap. Host admission controls concurrency.
At 08:38 IST five starts across both arms had eligible first decisions.

- `laya-miniship-2126-modular-recovery-val-18-20261221` covers 206151–206159.
  Admission closes on 2026-12-21 at 20:36:30 IST.
- `laya-miniship-2126-modular-recovery-cont-62-20261221` covers 206160–206190
  only after validation and release. Admission closes on 2026-12-23 at
  08:36:30 IST. Each stage has ten minutes for cleanup.

The original project pins the helpers and plan in
`data/laya-orchestration/modular-recovery-20261221/validation/`.
The screen requires valid evidence, draft exposure and no deficit of six
or more jobs at C2, C4 or C6. Count all 80 identities. Compare saved draws,
capacity refusals, actual crafts, lab deliveries, native consumption and
earned MP4 with strict C9. No automatic adoption or additional launch.

## 2026-12-21 08:34 IST — Modular comparison released on Miniship

Both ecfb9730 stages below closed with 80 eligible starts and 80 stall stops.
Across 40 matched pairs, control and modular earned and held strict C6 in
30 and 19 runs. At 300,000 elapsed ticks C6 had appeared in zero and one.
Eight of ten matching multi-machine drafts later crafted. Neither arm made
blue packs or consumed science. Only control 206173 made purple (30 packs).
No earned MP4, strict C7–C9 or adoption. See the original project's
`data/laya-orchestration/modular-followup-20261221/` for the per-job review.
The next comparison isolates shared row demand persistence on the direct
control. The Miniship scheduler and temporary private dashboard were updated
after release at 08:24 IST.

## 2026-12-20 22:11 IST — Modular science validation launched on Miniship

The user selected 80 fresh C0 starts, 40 per arm. Both arms use ecfb9730,
Factorio 2.1.26, the Wave 7 source save and the same private mod snapshot.
Only `ops_modular_science` changes from the Wave 7 direct control settings.
Each trial has 7,200 wall seconds with no tick cap. Host admission applies.

`laya-miniship-2126-modular-science-val-18-20261220` covers seeds
206151–206159. After validation and release, the conditional
`laya-miniship-2126-modular-science-cont-62-20261220` covers 206160–206190.
The original project records both in
`data/laya-orchestration/modular-cohort-20261220/validation/plan.json`.
Count every job and distinguish proposals, selections, completed builds,
crafts, pack delivery and consumption, earned research and strict C9.
This entry records launch only. No adoption or deployment.

## 2026-12-20 01:28 IST — Wave 14 verified on Miniship

All eight fresh starts in `laya-miniship-2126-purple-mp4-w14-8-20261219`
were eligible and released. Six stalled. Entry 206151 and 206153 reached
the 2,400-second wall limit while active. Both have terminal saves and
partial strict polls but lack final runner acceptance. The automatic
receipt validated. The eight independent native checks cover 6,576
decisions and 195 purple choices.

Control ee8ead88 and entry d8fc55d4 each earned strict C6 in two of
four runs. At the common 403,531-tick bound, only control 206154 had
made science (33 red in the preceding sample). Its save had 187 red,
four in the lab. Entry 206152 made 248 red and 208 green with four
of each in a lab. The two timeouts made 16 red each and 206151 also
made nine green. Neither had a lab. No blue, purple, pack consumption,
research units, earned MP4 or strict C7 through C9. No first purple time.

All 114 acknowledged initial furnace positions had installed, energized
machines with crafts. None of 172 observed approach surveys stopped
before planning. There was no observed approach rejection or wait,
so the trial cannot establish a benefit from the entry change.

Across Waves 11–14, 28 eligible starts produced 26 stalls and two wall
timeouts. Fourteen delivered red to a lab and two delivered green. None
reproduced Wave 7's all-pack production. The final wave was shorter
than the earlier 3,621.5 seconds to purple. No further full matched wave
fit. No adoption, deployment or restart. For all jobs see the follow-up
drive's `reconciled.json` and per-wave `checked-terminal.json`.

## 2026-12-19 23:51 IST — Wave 14 running on Miniship

The eight fresh C0 jobs in `laya-miniship-2126-purple-mp4-w14-8-20261219`
compare ee8ead88 with d8fc55d4 on the Wave 7 direct settings. The treatment
checks both inline belt tiles before choosing a new refinery site. Both
arms of 206152 and 206153 started eligible with zero counters. Both arms
of 206154 and 206151 are queued. Four host slots allow two batches with
eight workers maximum. Each job has 2,400 seconds, enough to test the
early obstruction but shorter than Wave 7's 3,621.5 seconds to purple.
On 2026-12-20 the coordinator deadline is 01:25 IST and systemd begins
shutdown by 01:30 IST. Retain all eight outcomes including timeouts.
No adoption or deployment.

## 2026-12-19 23:47 IST — Wave 13 verified on Miniship

All eight eligible fresh C0 runs stalled, with no timeouts. Control and
mall each earned strict C6 in two of four runs. Three controls and two
mall runs delivered four red packs to a lab. No green, blue or purple,
pack consumption, research units or strict C7 through C9. Across 6,599
decisions including 242 purple choices, neither arm reproduced the
Wave 12 pattern of empty stick orders returning a cached provider.
Two runs lost 813.74 seconds across 165 blocked refinery approach waits.
The original closeout receipt validated. The terminal saves supply
the final counts. No adoption or deployment.

## 2026-12-19 22:11 IST — Wave 13 running on Miniship

The eight fresh C0 jobs in `laya-miniship-2126-purple-mp4-w13-8-20261219`
compare the Wave 12 site control (ee8ead88) with mall source ownership
checks (b4192fee). Both use the Wave 7 direct settings. The treatment
excludes belt-only science rows from cached and recursive mall supply
decisions. Both arms of 206152 and 206153 started eligible with zero
counters. Both arms of 206154 and 206151 are queued. Four host slots,
eight workers maximum, 5,400 seconds per trial. The coordinator deadline
is 01:25 IST on 2026-12-20 and systemd starts shutdown by 01:30 IST.
Verify every start and all eight retained outcomes before closing.
No adoption or deployment.

## 2026-12-19 22:08 IST — Wave 12 verified and closed on Miniship

All eight eligible fresh C0 jobs stalled, with no timeouts. The matched
window at 368,289 elapsed ticks had no packs. Five jobs eventually
delivered four red to a lab. Only control 206154 also delivered four
green (136 red and 112 green made). Neither arm produced blue or purple,
consumed packs, earned research or reached strict C7 through C9. Three
jobs ended at proxy S1. The validated receipt and each earned and held
checkpoint are under the follow-up drive in wave12.

Three stalls included a false iron-stick supplier for pole requests.
Site 206151 made 229 red but had 146 cable capacity refusals. The
retained site drafts show no overlap with registered science rows.
That check cannot establish how often a reservation prevented overlap.
No adoption, deployment or restart.

## 2026-12-19 20:29 IST — Wave 12 running on Miniship

Eight fresh C0 jobs in `laya-miniship-2126-purple-mp4-w12-8-20261219`
pair the Wave 7 pulse control (7e7cf7bc) with full pending source site
protection (ee8ead88). Both run `ops-purple-w6-direct`. Both arms started
eligible with zero counters on 206152 and 206153. The pairs for 206154
and 206151 are queued under normal four-slot admission. Each trial has
7,200 seconds. The coordinator deadline is 00:45:17 IST on 2026-12-20
and the unit cutoff is 00:50:17. Verify each remaining start and all
eight native outcomes. No adoption or deployment.

## 2026-12-19 20:26 IST — Wave 11 closed on Miniship

All four jobs stalled with proxy C3 and zero consumption, research units
or strict C7 through C9. At 496,457 common elapsed ticks, only pulse
206152 had made any packs (172 red). At release it had made 204 red
and 16 green. Pulse 206151 made 168 red. Both pulse jobs delivered four
red to a lab. Control 206152 made 16 red and control 206151 made none.
No blue or purple was produced, so fourth-lane behavior remains untested.
The validated receipt is in the follow-up drive under wave11.

The steel belt serving engine units crossed nine planned plastic source
tiles in pulse 206152. Test full pending site protection first. The
second furnace lacked a free site in the sole eligible Wave 11 layout.
No promotion, deployment or change to the frozen cohort.

## 2026-12-19 19:45 IST — Wave 11 running on Miniship

The six-hour Wave 7 follow-up runs until 2026-12-20 01:38:25 IST.
`laya-miniship-2126-purple-mp4-w11-4-20261219` pairs seeds 206152
and 206151 on the original Wave 7 control (3dd01806) and the isolated
pumpjack pulse fix (7e7cf7bc). Both use `ops-purple-w6-direct`.
All four eligible fresh C0 starts were verified. Each gets up to 7,200
seconds. The unit deadline is 22:05:18 IST. The test asks whether
correctly observing a working pumpjack between output pulses lets the
fourth lab lane connect and all four packs enter research. No adoption.
See `data/laya-orchestration/purple-w7-followup-20261219/drive-state.json`
in the original project.

## 2026-12-19 11:53 IST — Wave 10 closed on Miniship

All four fresh C0 jobs in `laya-miniship-2126-purple-mp4-w10-4-20261219`
reached the 1,140-second wall budget and released. The coordinator
completed. The validated receipt covers 2,021 complete decisions,
60 purple selections and a common window of 324,704 ticks. The control
ran `9fc41d05` and anchor ran `890a7a00` with the same catalog and settings.

| Arm and seed | Decisions | Proxy | Strict earned | Held at last poll | Last purple constraint |
| --- | ---: | --- | --- | --- | --- |
| Control 206152 | 494 | C3 | None | C0 | Power poles under construction |
| Anchor 206152 | 503 | C2 | None | C0 | Plastic source short 27 inserters |
| Anchor 206151 | 517 | C2 | None | C0 | Power bridge short one pole |
| Control 206151 | 507 | C2 | C4 | C0 C4 | Power poles under construction |

C0 was inherited. C5 was unknown and C7–C9 false at the last strict
polls. Runner acceptance summaries were absent after timeout. Native
readback of all four retained saves showed no labs, no production or
consumption of any pack and unchanged MP4 technology level and progress.
No first purple latency was observed. Construction was still advancing.

The anchor 206152 mall restored cable producers three times after
dedicated cable placement. No job permanently converted a circuit
producer. The intended circuit protection remains inconclusive.
Anchor 206151 installed a two-furnace rail bank, but only one furnace
made steel (103 crafts). The other had no power. Steel construction
also reused a retiring iron starter footprint, causing 47 retirement
failures. No active campaign, deployment or adoption.

The eight waves launched during the 05:16–12:00 IST drive accounted
for 32 eligible C0 jobs and 24,563 decisions. Twenty-eight stalled
and four hit their wall limits. Two jobs delivered purple to labs.
Wave 7 control 206152 made all four packs, but its lab lacked blue.
No job consumed science or earned C7, C8, C9 or MP4. Scripted replays
are excluded.

## 2026-12-19 11:28 IST — Wave 9 closed and Wave 10 underway on Miniship

Wave 9 at `32e0870b` stalled and released all four eligible C0 jobs.
The validated receipt covers 3,506 decisions, 117 purple choices and
604,528 common ticks. All inherited C0. The table separates strict
milestones earned during each trial from those held at the end.

| Arm and seed | Decisions | Proxy | Earned | Held | Red made / in lab |
| --- | ---: | --- | --- | --- | ---: |
| Control 206152 | 849 | C3 | C2 C4 C6a | C0 C2 C4 C6a | 0 / 0 |
| Buffer 206152 | 762 | S1 | C2 C3 C4 C5 C6a C6 | C0 C3 C4 C5 C6a C6 | 216 / 4 |
| Buffer 206151 | 975 | S1 | C3 C4 C6a C6 | C0 C3 C4 C5 C6a C6 | 0 / 0 |
| Control 206151 | 920 | C4 | C2 C3 C4 C6a | C0 C2 C3 C4 C5 C6a | 136 / 4 |

No green, blue or purple was produced. No first purple latency,
consumption, research gain or strict C7–C9. Both buffer jobs ended with
iron and copper provider bars at 25 versus 49 in controls. Both 206152
jobs ended with full dedicated circuit outputs and zero circuits in
logistics. Buffer lacked splitters and furnaces for construction. Control
made 32 rails but lacked a roboport and waited for plastic delivery.
Engine readback on released 206151 copies found an extra foundation
feed into the control circuit belt and a reversed gear belt in buffer.

`laya-miniship-2126-purple-mp4-w10-4-20261219` started at 11:24:52 IST
with four verified fresh C0 starts, the same seeds, speed 6 and identical
Wave 8 bank settings. Control `9fc41d05` and anchor `890a7a00` differ
in whether dedicated science assemblers count toward mall donor quotas.
The 1,140-second window can expose early science construction but may
miss permanent conversions. Coordinator cutoff 11:49 IST, systemd
deadline 11:54 IST. No deployment or adoption.

## 2026-12-19 10:42 IST — Wave 9 launched on Miniship

`laya-miniship-2126-purple-mp4-w9-4-20261219` started at 10:40:19 IST
from `32e0870b`. All four jobs verified fresh, eligible C0 with zero
pack counters. Seeds 206151 and 206152, speed 6, 3,540 seconds per job,
no tick cap. Coordinator cutoff 11:49 IST, systemd deadline 11:54 IST.

Both arms use Wave 8 bank settings with straight tunnel support.
Only buffer enables `ops_foundation_provider_buffer`. Catalogues and
patches match and the runner logs confirm the setting. Check actual
bar changes, circuit crafts and delivery to logistics separately.
At 10:41:48 all four held C0, with no new strict milestones or science.
No adoption.

## 2026-12-19 10:38 IST — Wave 8 closed on Miniship

All four eligible C0 jobs stalled and released at revision `e8e6e5ab`.
The validated receipt covers 3,195 decisions, 96 purple choices and a
common window of 492,967 ticks. Counts below are from retained terminal
saves, in red, green, blue, purple order. Every job inherited C0.

| Job | Proxy | Strict earned | Strict held | Produced | Lab inventory |
|---|---|---|---|---|---|
| Control 206151 | C4 | C2 C4 C6a | C0 C2 C4 C5 C6a | 216/0/0/0 | 4/0/0/0 |
| Control 206152 | C2 | C2 C4 C6a | C0 C2 C4 C6a | 0/0/0/0 | No lab |
| Bank 206151 | S1 | C3 C4 C6a | C0 C4 C5 C6a | 16/0/0/0 | No lab |
| Bank 206152 | C4 | C2 C4 C6a C6 | C0 C2 C4 C5 C6a C6 | 192/127/0/0 | 4/4/0/0 |

No first purple, consumption, earned research or strict C7–C9. Neither
treatment placed a parallel bank. Their steel sources had turned inlets
or outlets. Both encountered copper cable capacity refusals. Control
206151 converted its circuit mall cell to pipe before the dedicated
line delivered circuits to logistics. In control 206152, a fast inserter
collected the iron supply upstream of the installed circuit feed.

## 2026-12-19 09:53 IST — Wave 8 launched on Miniship

`laya-miniship-2126-purple-mp4-w8-4-20261219` started at 09:52:03 IST
from `e8e6e5ab`. By 09:53:20 all four jobs were running with eligible
C0 starts and zero initial pack counters. Seeds 206151 and 206152,
speed 6, 6,420 seconds per job, no tick cap. Coordinator cutoff 11:49 IST,
unit deadline 11:54 IST.

Both arms use the Wave 7 control settings, the corrected pump readback
and finite construction orders for hardware that only a belt row makes.
Only bank enables `ops_science_smelter_bank`. Check for actual parallel
furnaces on straight foundation intakes, steel throughput and lab delivery.
The earlier route focus proposal remains untested. No adoption.

## 2026-12-19 09:40 IST — Wave 7 closed on Miniship

All four fresh C0 jobs at `3dd01806` stalled and released. The local
receipt reconciled 3,936 decisions and 152 purple choices. Each job
had one lab. Pack order is red, green, blue, purple.

| Job | Proxy | Strict earned | Strict held | Native production | Lab inventory |
|---|---|---|---|---|---|
| Control 206152 | S1 | C1 C2 C3 C4 C6a C6 | C0 C3 C4 C5 C6a C6 | 136/709/22/45 | 4/4/0/4 |
| Trunk 206152 | S1 | C2 C3 C4 | C0 C2 C3 C4 C5 | 88/16/0/0 | 0/0/0/0 |
| Trunk 206151 | C3 | C2 C4 C6a C6 | C0 C2 C4 C6a C6 | 83/0/0/0 | 4/0/0/0 |
| Control 206151 | C3 | C1 C4 C6a C6 | C0 C4 C6a C6 | 74/56/0/0 | 4/4/0/0 |

At 494,865 common elapsed ticks only trunk 206152 had made science
(83 red and 16 green). Neither trunk job reached a sulfur tap. The
last blockers were a mall gate on a science assembler in trunk 206152,
an excessive cable capacity estimate in trunk 206151 and occupied
steel sites in control 206151.

Control 206152 first showed purple at +1,134,724 ticks (3,621.5 wall
seconds), then purple at the lab 29 seconds later. Blue appeared at
4,128.5 seconds. After funding the fourth lane, the last three lab
attempts refused an empty crude segment. A separate inserter order
kept counting a belt-only producer toward its own construction bill.
All consumption, research units and strict C7–C9 remained zero.

On a private copy the engine reported a working pump with an empty
segment on 2,641 of 3,600 ticks. The corrected check verified the
active target and extraction progress on each. In a scripted projection
bots built all 250 missing belts from stock. The lab used six of each
pack after 18,000 ticks versus zero in the passive copy, and 17 after
30,000. This establishes feasibility only. No adoption.

## 2026-12-19 08:29 IST — Wave 6 closed and Wave 7 started

Wave 6 on Miniship ended at 08:25 IST. All four eligible jobs
stalled and released after 3,242 decisions and 106 purple choices.
The direct-order lever never fired. At 564,277 matched elapsed ticks
the last red samples were 147, 0, 56 and 140 in the order below.

| Job | Proxy | Strict earned | Strict held | Red made | Red SPS | Lab red |
|---|---|---|---|---:|---:|---:|
| Control 206152 | C6 | C4 C6a | C0 C4 C5 C6a | 202 | 0.020348 | 4 |
| Direct 206152 | C4 | C2 C3 C4 C6a C6 | C0 C3 C4 C5 C6a C6 | 16 | 0.001472 | 0 |
| Direct 206151 | C3 | C4 C6a | C0 C4 C6a | 95 | 0.009710 | 4 |
| Control 206151 | C3 | C1 C2 C4 C6a | C0 C2 C4 C6a | 172 | 0.017689 | 4 |

Rates use load through retained save. All consumption and green,
blue and purple production were zero. No purple arrival, research
units or strict C7–C9. The last purple attempts needed splitters in
control 206152 and iron capacity in both 206151 jobs. Direct 206152
had a northbound belt across the planned fourth iron splitter.

Miniship launched `laya-miniship-2126-purple-mp4-w7-4-20261219`
at 08:27:29 IST from `3dd01806`. Both arms use the experimental
Wave 6 direct settings and the verified replacement chest and belt
approach changes. Only trunk adds `ops_science_fluid_trunk`.
A Wave 4 replay reduced sulfur from 386 to 152 pipes. A follow-up
blue assembly draft still lacked a clear site on that terminal copy.
Check gas route use, plant output and downstream delivery separately.
All four original C0 starts were eligible with zero pack counters by
08:28:47 IST. Same seeds, speed 6, 7,200 seconds per job, no tick cap.
Cutoff 10:44:58 IST and unit deadline 10:49:58 IST. No adoption.

## 2026-12-19 07:48 IST — Wave 5 closed and Wave 6 launched

Wave 5 on Miniship ended at 07:45:09 IST. All four jobs stalled
and released their slots after 3,131 decisions and 94 purple choices.
At 407,259 matched elapsed ticks no job had made science. Native
terminal saves showed only red packs. Each control made 16, spendable
206151 made 212 and spendable 206152 made none. Only spendable 206151
delivered science to a lab, four red by 1,861.7 seconds. No consumption,
research units, purple latency or strict C7–C9. The spendable guard
deferred 36 orders. No adoption.

Spendable 206152 left 7,311 iron plates in two uncovered providers.
A 7,200-tick replay produced zero new steel. Adding one powered
roboport on a separate copy allowed 14 new steel. A replay of the
retirement path with terminal network membership reached teardown
without requesting coverage. Network membership at the original
decision remains unverified. This correction is pending.

Miniship launched `laya-miniship-2126-purple-mp4-w6-4-20261219` at
07:48:17 IST from `34540de9`. Both arms protect draft pipe routes,
reuse verified chest bridges and allow borrowing for funded pole
shortages. Only direct enables `ops_funded_direct_ladder_batch`.
The experiment tests fully stocked finite orders despite an upstream
chemical wait. Unreserved inputs covered 13 of 17 provider orders in
Wave 4 funding 206151 and none of 31 in Wave 5. Check exposure before
drawing conclusions. Both arms start from original C0 with seeds
206152 and 206151, speed 6 and 7,200 seconds per job without a tick
cap. Campaign cutoff 10:05:47 IST, unit deadline 10:10:47 IST.
At 07:49:42 IST all four jobs had eligible C0 starts, 38 decisions,
zero science deltas and only inherited C0 held.

## 2026-12-19 07:01 IST — Wave 4 closed and Wave 5 started

Wave 4 finished at 06:49:32 IST with four cleanly released stalls,
2,858 decisions and 102 purple selections. Only funding 206151 made
purple. Its retained save showed 160 red, 414 green, zero blue and
63 purple. Four purple reached the lab by tick 958963, 2,354.7 seconds
after launch. Nobody consumed science or earned research. All four
missed strict C7, C8 and C9. At 313,670 matched ticks the only science
was 16 red in funding 206151. Sixteen pipe orders hit a provider chest
shortage while the sulfur source needed 98 more pipes.

Miniship started `laya-miniship-2126-purple-mp4-w5-4-20261219` at
07:00:30 IST from `64b184bc`. Both arms include funding for finite
mall orders alongside dedicated belt producers and a check for new
side feeds before science construction. Only spendable enables
`ops_post_ac_spendable_inputs`. Both use seeds 206151 and 206152,
the original C0 save, speed 6 and 7,200 seconds per job without a
tick cap. The campaign cutoff is 09:17:59 IST and the unit deadline
is 09:22:59 IST. At 07:01:44 IST all four starts were eligible with
29 decisions, zero pack deltas and no earned milestones. No adoption.

## 2026-12-19 06:47 IST — Wave 4 native purple production

On the original C0 save, `C0-funding-s206151` first recorded three
production science packs at decision 844, tick 899919, at 06:45:21 IST.
The preceding sample was zero. That bounds first production to
660351–661384 elapsed game ticks, observed between 2161.7 and 2166.7
wall seconds after job start. Decision 864 showed 160 red, 339 green,
zero blue and 30 purple produced. One lab held four red and four green.
All consumption counters and MP4 units were zero. At tick 930333 this
job had earned C2, C5, C6a and C6. C7, C8 and C9 were false. The other
three jobs stalled. This is one observed success for production among
four planned jobs, with no claim about the effect of funding.
The active freeze remains unchanged.

## 2026-12-19 06:08 IST — Wave 4 launched after Wave 3 closed

Miniship started `laya-miniship-2126-purple-mp4-w4-4-20261219` at
06:08:17 IST on `88d50f18` from the same original C0 save. Both arms
have protected plate trunk tips, linked underpasses and turned steel
intakes. Only funding enables `ops_science_construction_funding`.
Seeds 206151 and 206152 have a 7,200-second wall cap per job at
requested speed 6 without a tick cap. The scheduler deadline is
08:25:46 IST and the unit deadline is 08:30:46 IST. By 06:09 IST all
four jobs had eligible MP4 starts, zero pack counters and 31 guided
decisions combined. No adoption.

Wave 3 on `ddabb757` ended at 06:06 IST. All four jobs stalled,
released their reservations and retained verified saves. No packs
appeared by the common 251,490 elapsed tick cutoff. Only funding
206151 produced packs later. First red appeared after 1,633.2 wall
seconds and four red were in the lab by 1,737.2 seconds. The last
decision recorded 79 red and the retained save 84. No job consumed
packs, made purple, advanced MP4 or earned C7, C8 or C9.

| Wave 3 job | Decisions | Proxy phase at end | Newly earned strict | Held at end |
| --- | ---: | --- | --- | --- |
| control 206152 | 774 | C4 | C1, C2, C4, C6a | C0, C2, C4, C5, C6a |
| funding 206152 | 730 | C2 | C2, C4, C6a | C0, C2, C4, C6a |
| funding 206151 | 726 | C3 | none | C0 |
| control 206151 | 444 | C2 | none | C0 |

All inherited C0 only. The two funding jobs triggered six finite
long-handed inserter orders. Control 206151 had 11 steel site refusals
and a copper foundation waiting on seven inserters and one provider.
Funding 206151 had 17 blocked trunk placements and 23 rejected ghost
placements. The control 206152 gear crossing had recovered to one input
by the retained save. Distinguish placement, delivery and consumption
when assessing the next cohort.

## 2026-12-19 05:36 IST — Wave 3 running from the original C0 save

Miniship started `laya-miniship-2126-purple-mp4-w3-4-20261219` at
05:35 IST on `ddabb757`. All four worlds made guided decisions by
05:36 IST. Each began eligible for mining-productivity-4 with zero
production and consumption of the four packs. No strict C8 or C9
result at launch. The same two seeds, 206152 and 206151, run on both
arms at requested speed 6 with a 7,200-second wall limit per job and
no tick limit. Scheduler deadline 07:53 IST, unit limit 07:58 IST.

Both arms use early research, turning solid intakes, pipe routing around
clutter and repair of a missing owned steel provider. Only funding enables
`ops_science_construction_funding`. The copied Wave 2 save passed all
378 chemical placement checks. The steel repair passed the allocation
preview only after using the original project as the reservation owner.
A separate ghost fixture delivered steel after 5,268 ticks. These are
offline checks. Verify actual delivery and first purple from the native
samples. Count earned MP4 only with four-pack production and consumption
deltas and strict C9. No automatic adoption.

## 2026-12-19 05:22 IST — Wave 2 closed, no purple or MP4

All four guided C0 jobs stopped as genuine stalls by 04:47 IST and
released their reservations. The controller verified closeout at 04:51.
No timeouts or runner exceptions. All four retained saves passed hash
and ZIP verification. Strict C6 was earned and held by both research
jobs and control 206152. Strict C7 through C9 failed throughout.

Research seeds 206151 and 206152 selected purple work 25 and 23 times.
Neither control selected it. No wire reach errors in 2,535 decisions.
Research 206151 produced 134 red packs by its last decision, 135 at the
last research sample and 137 at the retained save. Four were observed
in its lab. The remaining runs produced none. No green, blue or purple,
no consumption and zero research units in any job.

The dedicated coal source in research 206152 at decision 44 lacked one
belt and one drill. The 158-belt shortfall was network-wide and that
source later advanced. At 705, the advanced circuit row still lacked
one long-handed inserter and two medium poles. On research 206151, the
coal crossing and mining drills blocked the straight plastic inlet on
eleven purple attempts. No adoption from these two discovery pairs.

## 2026-12-19 04:17 IST — Autonomous C0 Wave 2 running

Miniship started `laya-miniship-2126-purple-mp4-w2-4-20261219` at
04:16 IST. All four jobs were making guided decisions at 04:17 IST.
Frozen revision `4d8b6f40` uses C0 save `347eba65`, Factorio 2.1.26
and mods `4ed2856c`. Both arms use seeds 206151 and 206152. All four
starts had zero required pack counters and eligible MP4 research.

Both arms validate wire paths before ranking, allow steel substation
hookups, extend blocked chemical inlets and repair acknowledged installed
lab power during supply loss. The construction queue prices missing parts
and their precursors from active reservations. The research arm alone
adds `ops_research_commitment` to make lab work and the science supply
graph follow selected research before the late science phase.

Each trial has 7,200 wall seconds at requested speed 6 with no tick cap.
Campaign deadline 06:40 IST, systemd limit 06:45 IST on 2026-12-19.
Report first native purple production, lab consumption and strict C8 and C9
separately. No purple or MP4 at launch verification. These are discovery
runs. Preserve the frozen copies. No adoption or deployment.

## 2026-12-19 03:48 IST — Autonomous C0 to MP4 closed

Miniship ran `laya-miniship-2126-purple-mp4-w1-4-20261219` from 01:41
to 02:14 IST. All four runs stalled and cleaned up before the 7,200-second
allowance. No timeouts, cancellations or runner exceptions. Guided Laya
at `83b87f47` used Factorio 2.1.26, C0 save `347eba65`, mods `4ed2856c`,
requested speed 6 and no tick cap. Two matched discovery seeds tested
`ops_science_smelter_draw`. Each row ends at its own stop time.

| Arm and seed | Last planning phase | Strict C6 earned and held | Red at last research sample | Red at save |
|---|---|---|---:|---:|
| Control 206151 | C4 | No | 247 | 249 |
| Control 206152 | C3 | Yes | 16 | 16 |
| Smelter 206151 | C2 | Yes | 0 | 0 |
| Smelter 206152 | C3 | Yes | 0 | 0 |

All four inherited C0 and started eligible for MP4 with zero pack counters.
No run made green, blue or purple, consumed any of the four packs or
advanced research. Strict C7, C8 and C9 failed in every run. There is no
first-purple time. All four retained saves passed SHA-256 and ZIP checks.
Control 206151 recorded two additional red packs between the last research
sample at tick 731831 and the retained save at tick 732882.

Control 206151 ended with one unpowered lab. Control 206152 hit the same
16-tile wire gap on nine-tile poles 78 times, including a purple-line
attempt at decision 523. Synthetic geometry reproduced the gap. The exact
decision-time survey remains unverified. Neither smelter run attempted
rail, so the intended effect on rail admission remains unmeasured.

The existing controller receipt in the main checkout under
`data/laya-orchestration/purple-mp4-20261219/wave1/closeout/` validated.
Follow-up remains blocked pending replay evidence and host admission
and hold checks. No adoption, successor launch or runtime change.

## 2026-12-18 11:50 IST — Miniship Waves 5–8 closed

The second drive ran from 04:10 to 11:50 IST. All 48 jobs started and
cleaned up. There were 38 stalls and ten wall timeouts. All terminal
save hashes and ZIPs verified, including timeouts. Timeouts lack final
runner acceptance. The saved worlds show no science consumption and
the last observations show no MP4 progress. No rollout or successor.

Each wave used a frozen copy of the same C0 save (347eba65), Factorio
2.1.26 and the same mods (4ed2856c). Within a wave, both arms share
the revision. Control uses finite batches, treatment uses that wave's
frontier bundle. The following cells give control / treatment counts
by each run's own endpoint. Each side has six jobs. Strict events
exclude inherited C0. Earlier completed-only figures omitted timeouts.

| Wave | Revision | Wall seconds | Timeouts | C4 earned | C6 earned | Red packs | Green packs | Labs |
|---|---|---:|---|---|---|---|---|---|
| 5 | 88abe2c1 | 2400 | 1 / 0 | 2 / 6 | 1 / 2 | 131 / 848 | 0 / 46 | 1 / 4 |
| 6 | 5cd6ea38 | 2400 | 2 / 0 | 3 / 6 | 2 / 3 | 148 / 252 | 0 / 0 | 1 / 1 |
| 7 | c8be72d7 | 2400 | 1 / 0 | 2 / 6 | 1 / 2 | 32 / 188 | 0 / 0 | 0 / 1 |
| 8 | 357f4c74 | 1800 | 2 / 4 | 2 / 6 | 1 / 2 | 48 / 511 | 0 / 0 | 0 / 3 |

Across 24 jobs per arm, strict C6 earned was 5 / 9, held at last
observation 5 / 8, and proxy phase C6 reached 5 / 7. Median elapsed
ticks were 190,398 / 507,216. New advanced circuits totaled 728 / 1,250
and passive providers 169 / 350. Five treatment jobs showed red in a
lab, one also showed green (Wave 5, 206151). No job made blue or purple.
All three Wave 8 treatment labs were unpowered on copied-save inspection.

### Paired elapsed time

Stop both arms at the earlier terminal prefix elapsed tick of each pair.
Bound cumulative pack counts with surrounding native observations.
Repeated policy seeds on one map are descriptive. Bundles changed
between waves. Counts below are control / treatment.

| Seeds | Pairs | Strict C4 | Strict C6 | Proxy C6 | Red packs | Green packs |
|---|---:|---|---|---|---|---|
| 206151, 206152, 206153, 206155, 206159 | 20 | 7 / 8 | 3 / 1 | 3 / 4 | 211–212 / 394–395 | 0 / 16 |
| 99615 discovery | 4 | 2 / 2 | 2 / 1 | 2 / 1 | 32 / 66 | 0 / 0 |

The matched red advantage depends on Wave 5 seed 206155 alone
(16 / 266). Wave 8 evaluation pairs produced 32 / 0 red by their
matched cutoffs. Avoid an aggregate speed or adoption claim.
Wave 8 matched journal faults totaled 99 / 9 typed and 0 / 2 untyped.
One control accounted for 92 retirement failures after an inserter
occupied the expected furnace position.

### Historical comparison

Only discovery seed 99615 overlaps the six December 12–14 Miniship
2.1.26 fresh MP4 cohorts. Those 39 jobs ended with no labs and used
different mod snapshots. The outlets starter at 2a8b35ce reached C6
after 299,443 ticks. Wave 5 reached it after 359,140. By the same
505,491-tick horizon the older job had zero red, while Wave 5 made
164 and delivered red to a lab. Wave 8 earned no strict C6 on that
seed. The November 30 Starship validation made 24 blue in nine
treatments. The December 12 job with 98 blue started at C6.
None of this establishes superiority over the old code.

Local evidence lives under
`data/laya-orchestration/improve-8h-20261218/wave8/closeout/` in the
main checkout. See `matched.json`, `all-wave-prefixes.json`,
`outcomes.json`, and the validated `closeout-receipt.json`. The
`completed-only` export is incomplete for endpoint analysis.
The configured 6× multiplier does not establish sustained capacity.

### What the isolated repairs changed

At the Wave 8 seed 206152 terminal save (tick 790,695), the powered
end of the partly built route was at (157.5, 12.5). Replaying the
original anchor alone missed the expensive retry. With the remaining
route planned from the new anchor, `4a50de83` cut 12 poles to six.
Two offline 2.1.26 benchmarks started with nine poles, six held by
other projects. A fixture offered each route its funded prefix every
60 ticks using the saved reservation projection and native outstanding
ghosts. Both had 50 construction robots throughout and received no
items. The old route first powered the lab at +285 seconds and showed
red at +286. The shorter route did both by +91. Both had four red in
the lab at +600. The fixture submitted planner-generated ghosts on a
copy. Autonomous selection, later competing orders and live changes
to the ledger were outside this test.

The same run reserved 3.75 iron/s for an unbuilt steel district.
The terminal booking table reproduced two circuit-feed refusals at
decisions 709 and 726. Both passed capacity under `82ac6c8b`. Steel
must pass the full check on reuse. A district record conservatively
keeps the booking even if that district used the provider fallback.
No green craft is established by these planner checks.

At seed 99615 tick 722,392 the installed steel requester had no
logistic coverage and held zero iron. The network had 4,800 iron,
nine roboports and zero medium poles. With `7d55c4b3`, the planner
requests coverage for that paid chest. The shared siting routine
chose a clear site at (20, 9). The power check accepted the existing
pole on replay of the native queries. A fixture placed one funded
roboport ghost there on a private copy. Bots built it by +3 seconds,
iron reached the chest by +14 and the next steel craft finished by
+23. Over 36,000 ticks the furnace went from 742 to 822 crafts.
An unchanged copy stayed at 742. The gain is 80 crafts, with no
claim of surplus network stock. This measures the effect of the
order after submission. Autonomous dispatch remains untested.

On seed 206152, `9e7f3432` cleared the rejected site from the next
retry in 25/25 recorded refusals at decisions 570–623. That restores
search eligibility. No replacement district was observed on that save.
See the [four isolated comparisons](laya_variants/README.md#isolated-follow-ups-to-wave-8-2026-12-18).
Local receipts in this checkout are under
`data/mod_redesign_helper_runs/2026-12-18/{replay,steel}-receipt.json`.
Validate them against the main checkout.

The existing [prepared factory test](../../tests/test_science_bus.py)
reproduced MP4 at tick 1,445,308 on both 2.1.26 and 2.1.27. Labs consumed
1,819 complete sets by tick 1,620,000. The test supplies a layout,
terrain, power, construction stock, robots and earlier research.
The 48 autonomous jobs above did not reproduce that result.

The recorded controller timestamps also support an estimate of
simultaneous speed. Across 42 nonoverlapping 180-second windows with
four reporting worlds, median per-world speed was 299.75 ticks/s.
No window showed all four at 360. These are end-of-decision samples
with one-second timestamps and interpolation across at most 12 seconds.
They cannot establish a hardware ceiling or isolate simulation load.

## 2026-12-17 09:00 IST — 8-hour progression drive closed on Miniship (Waves 1–4)

Four sequential frozen 2.1.26 disposable cohorts ran on Miniship (`01:17–08:55 IST`) over the exact copied C0 source (`347eba65...`) and three-mod snapshot from `laya-miniship-2126-steel-40-20261215`:

| Wave / Cohort | Revision | Planned / Run / Cancel | Cleanup / Receipt | Best Arm (All / Unseen Eval) | Matched Control (All / Eval) |
|---|---|---:|---|---|---|
| Baseline `steel-40-20261215` | `cfdc2b9c` | 40 / 40 / 0 | 0 issues | `finite` (`n=10`/9): C4 `7/10` (`6/9`), C6 `2/10` (`1/9`), red `4`, grn `1`, labs `0` | `control` (`n=10`/9): C4 `3/10` (`2/9`), C6 `0/10` (`0/9`), labs `0` |
| Wave 1 `drive-w1-50-20261217` | `32875dc0` | 50 / 19 / 31 | 0 issues | `lab_site` (`n=4`): `1` lab + `90` red (`s206159`); `upstream` (`n=4`): C6 `2/4` | `control` (`n=4`): C4 `3/4`, C6 `2/4`, labs `0` |
| Wave 2 `drive-w2-24-20261217` | `859b67ec` | 24 / 24 / 0 | 0 issues, receipt valid | **`w2_c6_boot`** (`n=6`/5): **C4 `6/6` (`5/5`), C6 `5/6` (`4/5`), red `4/6`**, labs `0`, typed faults `23` | `control` (`n=6`/5): C4 `2/6` (`1/5`), C6 `1/6` (`0/5`), red `2`, grn `1` (`s99615`), labs `0`, faults `92` |
| Wave 3 `drive-w3-24-20261217` | `06bcf762` | 24 / 24 / 0 | 0 issues, receipt valid | **`w3_full_scale`** (`n=8`/7): **C4 `6/8` (`6/7`), C6 `3/8` (`3/7`), red `4/8` (`362` total), labs `3/8` (`2/7` eval: `132`, `115`, `99` red)** | `control` (`n=8`/7): C4 `3/8` (`2/7`), C6 `2/8` (`1/7`), red `3/8`, labs `1/8` (`s206151`) |
| Wave 4 `drive-w4-10-20261217` | `5720b6e0` | 10 / 4 / 6 | 0 issues | **`w4_full_scale`** (`n=2`/1): `s99615` strict **C2/C4/C6/C6a + `1` lab + `139` red** (matched-tick beat control C6 `1 vs 0`, labs `1 vs 0`); `s206152` stalled on `request_ownership_unverified` | `control` (`n=2`/1): C4 `2/2` (`1/1`), C6 `1/2` (`1/1`), red `2/2` (`16` each), labs `0/2` (`3×`/`4× dedicated_belt_route_wait`) |

Across all 71 executed jobs (49.1 mean effective UPS / `~295` measured UPS at `6×`), native pack consumption and MP4 units remained `0`. Multi-flag rungs are diagnostic only (no automatic adoption or single-flag causal claim). Key verified fixes landed on `design/mod-redesign` through `5720b6e0`:
- Pre-C4 & C6 boot (`c8c4944f`, `90302d3f`): `ops_c6_consumer_preserve`, `ops_science_source_retry` matcher/retention fix, `ops_trunk_science_draw`, `ops_power_bridge_tail_restock`, `ops_ppc_ladder_reserve`, `ops_stocked_ingredient_loan`, `ops_steam_kit_finite_batch`, `ops_prestaged_roboport_footprint`, `ops_belt_upgrade_on_saturation`.
- Lab & mall safety (`44075bd0`, `62ecdd9d`): `ops_lab_relocate_only` (decoupled uncommitted lab relocation from `ops_lab_site_recovery`'s iron-refinery displacement regression, eliminating `research_lab_collision_wait` and `dedicated_belt_route_wait` across all Wave 3/4 treatment runs), `ops_protect_uncommissioned_mall`, `ops_require_provider_logistic_before_retire`.
- Wave 4 siting & loan guards (`a1720ee9`, `5720b6e0`): `ops_roboport_hookup_siting`, `ops_quota_aware_loan_borrow`, `ops_exhausted_loan_restore`, `ops_pole_self_borrow_fallback` — eliminated `pipe_permanent_slot_conversion` (`38× → 0`), `stone: verified_exhaustion` loan hostage (`105× → 0`), and `medium-electric-pole` power-bridge self-deadlock (`20–30× → 0`) on matched Wave 4 seeds.

Remaining active frontier before green/blue/purple science + lab consumption + MP4:
1. `steel-plate` promotion collision (`steel_district: footprint blocked`) starving post-lab green science (`w3_full_scale-s206153`).
2. `foundation_trunk_site_wait` (`foundation_branch_iron-plate_3: blocked plate trunk placement`, `w3_full_scale-s206155`) and `copper-plate` foundation `needs_extend` (`w4_full_scale-s99615`).
3. `bootstrap_lifecycle_conflict: iron-plate transport source moved` (`w2_full_scale-s206152`, `w3_c6_green_labs-s206155`, `w3_full_scale-s206159`).
4. `pipe loan: iron-plate: request_ownership_unverified` (`w4_full_scale-s206152`).
5. No live lab consumption yet because MP4 requires all 4 packs (red + green + blue + purple) simultaneously.

## 2026-12-15 03:56 IST — Steel comparison closed on Miniship

The 40 jobs in `laya-miniship-2126-steel-40-20261215` at `cfdc2b9c`
all stalled after 17,375 decisions in total. Each inherited C0. The
registry cleanup gate passed, admission was released and all 40 terminal
ZIPs passed hash and integrity checks. The coordinator and observer
exited successfully. No cancellation, timeout or runner exception.
The freeze starts with `ef98921d3bea` and terminal status with
`db204e7a2e42`. Retained prefixes have no restart validation.

Each entry below counts **jobs** on the nine new policy seeds 206151
through 206159. Production means a positive change from initial state to
the retained prefix. Strict C4, C6a and C6 were newly earned and held at
the last check. The phase proxy uses the runner's separate events.

| Arm | Steel | Plastic | Advanced circuits | New providers / requesters | Strict C4 / C6a / C6 | Proxy C4 / C6 | Lab |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Control | 4 | 2 | 2 | 2 / 0 | 2 / 2 / 0 | 0 / 0 | 0 |
| Priority | 3 | 3 | 3 | 3 / 2 | 3 / 3 / 1 | 1 / 1 | 0 |
| Mining | 5 | 4 | 4 | 3 / 3 | 4 / 3 / 2 | 2 / 2 | 1 |
| Finite | 6 | 6 | 6 | 6 / 0 | 6 / 4 / 1 | 1 / 1 | 0 |

The four runs on discovery seed **99615** are separate. Control and
finite produced steel, plastic, advanced circuits and provider chests,
and earned strict C4 and C6a. Mining made steel. Priority made none of
those items. Only finite made requester chests and green science, reached
proxy C4 and C6, and earned strict C6. None built a lab.

For the paired analysis, stop counting events at the earlier elapsed
game tick from load to final objective observation for each seed pair.
The nine new-seed pairs per comparison give the following counts.

| Earlier arm → later arm | Strict C4 | Strict C6a | Strict C6 | Proxy C4 and C6, each |
| --- | ---: | ---: | ---: | ---: |
| Control → priority | 1 → 1 | 1 → 1 | 0 → 0 | 0 → 0 |
| Priority → mining | 1 → 1 | 1 → 0 | 0 → 0 | 0 → 0 |
| Mining → finite | 4 → 4 | 2 → 3 | 1 → 0 | 1 → 0 |

The common windows ranged from 35,375 to 581,808 ticks. On 99615,
the first two comparisons were all zero at 49,273 ticks. Mining → finite
was 0 → 1 on each measure at 379,894 ticks. Terminal material totals use
unequal windows and cannot establish a paired improvement. Across all
40 jobs, strict C4 / C6a / C6 were 17 / 14 / 5, proxy C4 / C6 were
5 / 5. Seven had final C5 with no C5 earned event. No strict C7–C9.

Only mining 206156 logged priority funding. Explicit direct-mining
selection appeared 42 times across three jobs, 39 on mining 99615.
Twenty saved seed plans were mined, including fallback choices. Ten
finite orders across finite 206152 and 206157 cited an unfunded mall
outlet. These are exposures. Repeated selections can describe one site.
There were 147 typed fault events across 18 jobs and 68 untyped stuck
events across four. Counts of affected jobs by arm in table order were
1 / 4 / 7 / 6 typed and one each untyped.

Of 75 lab invocations, 47 failed routing, 13 reported collisions and nine
failed source verification. Finite 99615 decision 602, tick 697257,
operation `6a224a39fe0d4e12bb738ef65c39291e` could not route the red
outlet. The remaining six calls all came from mining 206151. One was
short of parts, four waited for construction and decision 646 at tick
725184 confirmed one lab in `e09251a13a8846349056f93eb494b331`. Its
inventory held four red packs. The grid reported missing lanes. The last
decisions reported insufficient iron capacity and no power anchor.
Thirteen runs produced red, one green, none blue or purple. Native
consumption, MP4 units and MP4 completions were zero throughout.

**Copper and blue science, checked 2026-12-15 04:14 IST.** Across
17,375 recorded decisions, 12 jobs attempted green 184 times. One
received a producing receipt. The frozen sequential pack menu offered
blue only in finite 99615, 29 times. The other four strict C6 jobs never
got a blue option. No job received a purple option.

Copper delayed the inserter precursor in finite 99615 at decisions
605 and 608. Connected supply was 1.95 plates/s against 2.117 plates/s
including existing demand. Green waited for a copper branch at 619
and reached production at 884. The only two green attempts across the
cohort reporting copper `needs_extend` both cited pending refinery
cutover. Low output transfer alone cannot distinguish a missing feed
from a backed-up belt.

All four blue attempts in finite 99615 (894, 896, 897, 908) stopped at
the same dedicated plastic source with zero submissions. During those
attempts the copper delivery estimate was 1.223–1.626 of 7.292 plates/s,
with 4,814 plates in network stock and ten of twelve furnaces reporting
full output. Stock in the network does not establish belt delivery.
The plastic plan had been short one plant and 90 pipes at decision 726.
At tick 848761 the executor acknowledged the full 363-pipe plan.
The retained prefix shows the dedicated plant at (35.5, −48.5) with
zero crafts and a fluid shortage. Two other plastic plants had completed
2,670 crafts between them. One pipe and one roboport were reserved
network-wide. No evidence identifies the specific unfinished tile.
Trace pending placements, petroleum connectivity and first plastic
output on this exact route before treating copper expansion as the
remedy. This is a diagnosis of one exposed seed.

**Shared requester follow-up, 2026-12-15 04:26 IST.** Four of the 40
runner logs recorded a permanent conversion of a borrowed advanced-circuit
assembler. In priority 206154 the left assembler became a requester-chest
producer at decision 501. In mining 206156 it became a provider-chest
producer at 440. The top assembler still needed the shared requester's
inputs. Its first repair waits were at 519 and 443 respectively, before
the later mining pipe loan at 559.

All 36 priority and 32 mining repair calls reported four missing cables.
Unreserved network stock at those decisions never fell below 1,702 and
1,039 cables respectively. Mining also lacked two plastic bars at the line
with at least 4,410 free in storage. The shared chest had no observed
named advanced-circuit group at any of the 68 calls. None submitted a
requester update. In 60 calls the input trace also showed zero cables at
the top machine. Control and mining 206151 had similar conversions with
zero such repair calls. The histories do not establish the contents of
unnamed sections or prove that restoring a group would clear the stall.

Test a shared chest through borrowing, restoration and permanent
conversion. Verify the remaining machine receives inputs and crafts while
the new producer retains its own requests. Check the dedicated plastic
route independently. In finite 99615, 16 dedicated advanced-circuit
attempts from decision 784 also waited for plastic hardware. At 907 the
engine line found no free steel source site.

**2026-12-16 00:04 IST update.** Subsequent [isolated save tests](laya_variants/README.md#recovering-stalled-construction-and-first-labs-2026-12-15)
located the unfinished petroleum pipe, demonstrated renewed circuit
and plastic production, and tested a belt crossing for steel. The storage
stress test reproduced prolonged fleet saturation. The original cohort
remains closed. The new variants are unadopted.

The 62 observer samples include 26 four-world windows with all four
decision logs bracketing the same 180 wall seconds. Mean per-world rate
over the brackets was 291.7 ticks/s. None confirmed 360. Bounds with a
two-second timestamp allowance ruled it out in 103/104 world-windows.
The remaining one was indeterminate. No simultaneous 6× pair was observed.

**Decision.** No adoption or successor. The completion gate failed.
Protecting and rerouting the first lab merits a matched test. Track paid
installation, pack arrivals on every required lane and native consumption
separately. New fixes on the redesign branch were absent from this freeze.

## 2026-12-15 00:51 IST — Miniship steel and research comparison started

`laya-miniship-2126-steel-40-20261215` started at 00:49 IST. All 40
disposable C0 jobs share commit `cfdc2b9c`, Factorio 2.1.26, one source
save and one three-mod snapshot. The four arms form a sequence. Compare
steel priority with the science order queue control, direct mining with
priority, and finite mall batches with direct mining. Each step adds one
setting. Pair by policy seed at the earlier elapsed game tick. Report
discovery seed 99615 separately from 206151 through 206159.

Each run targets Mining Productivity 4 at requested 6× for up to 1,200,000
game ticks or 7,200 wall seconds. Preserve all outcomes, including failures.
Measure steel, plastic, advanced circuits, replacement chests, lab consumption
and native research. Report strict milestones separately from runner phases.

At 00:51 IST the first four jobs on seed 206152 were advancing with 36
queued. All four reported the C1 proxy and zero research units. Record
actual 6× windows in `data/laya-orchestration/steel-40-20261215/six-x.jsonl`.
The deadline is 2026-12-16 09:00 IST. Leave the frozen runners unchanged.
No promotion, production restart or deployment.

## 2026-12-12 19:48 IST — Miniship science and mall trials closed

All 68 planned jobs below ended in genuine stalls. The registries record
cleanup and reservation release. All 68 terminal saves passed SHA-256 and
ZIP integrity checks. Every run had zero purple SPS, zero lab consumption,
zero native MP4 research units and no earned MP4. No final strict C7–C9.

| Disposable cohort | Frozen source | Strict C6 at end | Final proxy S1 |
| --- | --- | --- | --- |
| SPS 40 from C6 | `379e98d1` | 40/40 inherited | 40/40 |
| C0 mall pilot | `e6166056` | 3/4 | 3/4 |
| Additional C0 mall pairs | `e6166056` | control 4/10, queue 4/10 | control 3/10, queue 4/10 |
| C0 gated assembler coverage | control `3c47b4ae`, coverage `282f93e3` | 1/2 each | 1/2 each |

Both 99605 runs in the coverage comparison reached strict C6. Neither
99607 run did. All four final slot traces were available with zero unknown
slots. Different end ticks preclude a throughput comparison from these
totals. Check whether coverage repair actually executed and measure the
same supplier's subsequent crafts and requester delivery at paired ticks.

The integrated source combines later fixes across branches. These jobs
used their original freezes. No variant was adopted, no replacement run
was queued and no live runtime was changed. A future disposable comparison
needs a fresh code freeze and matching mod snapshot for atomic belt checks.

## 2026-12-12 17:46 IST — stock-controlled assembler coverage pilot

The diagnostic cohort `laya-miniship-2126-mp4-mall-coverage-4-20261212`
is queued behind the 20-job comparison. Both arms use the construction
queue and corrected trace, paired C0 seeds 99605 and 99607 at 6×.
Control `3c47b4ae` and treatment `282f93e3` differ in coverage handling
for gated mall assemblers. Preserve all four outcomes. Measure coverage
repair costs, renewed crafting and downstream delivery within matched
windows, and report lab SPS, strict and proxy milestones separately.
Cutoff 2026-12-13 09:00 IST. No treatment conclusion or adoption.

## 2026-12-12 17:37 IST — C0 mall pilot closed and trace loss reproduced

All four pilot jobs on `e6166056` stalled, with cleanup recorded. Strict final
C6 held in three. Final proxy phases were S1 in three and C4 in one. No lab
consumption or earned MP4. Of 2,970 decisions with a trace tick and nonempty
slot list, 1,664 lacked a usable trace. Factorio 2.1.26 replay on copied
terminal saves reproduced the previous-recipe wrapper failure on all four.
The corrected trace read 42/42 slot identities. This checks terminal snapshots,
not the missing historical readings. The separate 20-job campaign retains
its original code and interpreter. No adoption.

## 2026-12-12 15:47 IST — 20 additional C0 mall trials

Miniship launched `laya-miniship-2126-mp4-mall-20-20261212` at 15:47:11 IST.
The [opening check](../../data/laya-orchestration/mp4-sps-20261212/mall-20/opening-1797070634.json) verified all 20 jobs
queued under normal host admission. Seeds 99608–99617 each have a control and
a construction queue arm. The cohorts share code, source, mods, settings
and job budgets, with 12 distinct matched seeds overall. Keep all planned
outcomes by cohort. The added cohort has a 2026-12-13 06:00 IST cutoff.
Pilot control 99607 recorded six slots, four waiting and zero unknown at
tick 291862. No treatment conclusion or adoption.

## 2026-12-12 15:40 IST — C0 mall priority pilot submitted

Miniship launched `laya-miniship-2126-mp4-mall-4-20261212` at 15:39:42 IST.
The [opening check](../../data/laya-orchestration/mp4-sps-20261212/mall-pilot/opening-1797070223.json) verified the coordinator and all four queued jobs.
Both arms pin `e6166056`, with mall input traces and expansion checks.
Only `ops_construction_queue` differs from the rate frontier control.
Fresh C0 seeds 99605 and 99607 use 6× with 1,200,000 ticks or 7,200 seconds
per job, scheduler cutoff 20:15 IST. Compare completion of partially filled
construction orders, precursor crafts and lab SPS within paired windows.
No admission or native trace was observed at opening. No adoption.

## 2026-12-12 14:42 IST — fresh C0 spectator closed

Seed 99605 on `379e98d1` stalled after 198 decisions. Strict C1 was earned
and lost, strict C0 held, proxy C2 reached. No lab or native MP4 progress,
0 produced and consumed SPS. Cleanup and reservation release are recorded
in the [fresh closeout](../../data/laya-orchestration/mp4-sps-20261212/fresh/closeout/closeout.md).
The late provider chest, plastic and steel dependency cycle is distinct
from the earlier splitter delay. Offline changes check district completion,
price ore routes and expose a construction queue candidate. The existing
SPS cohort retains its own freeze. No viewer restart or adoption.

## 2026-12-12 14:17 IST — fresh spectator and copper outlet replay

The requested C6 viewer stop ended view2 after 52 decisions. Its terminal
save held 618 copper plates in the new passive provider and zero on the
network. See the [verified replay](../../data/laya-orchestration/mp4-sps-20261212/provider/receipt.json).
A separate fresh C0 viewer joined at zero decisions, seed 99605 at 3×,
scheduler deadline 16:45 IST. Both that viewer and SPS-40 remain on
`379e98d1`. The new pre-removal network check is offline only. A future
disposable trial must check pickup and requester receipt separately from
furnace discharge and compare lab-consumed science packs per game second.

## 2026-12-12 14:02 IST — science throughput comparison running

Miniship `laya-miniship-2126-mp4-sps-40-20261212` compares ten paired seeds
on `379e98d1` at 6× from C6 with the pinned 2.1.26 runtime. Control, early
precursor work, focused routing and ore repair each have ten jobs. Twelve
jobs verified and advancing at opening, 28 queued. Scheduler cutoff 21:00 IST.
Use produced and lab-consumed SPS on common native windows. No results yet.

The separate Starship spectator uses the early precursor variant at 3× on
seed 99605. First viewer failed before runner startup and released its lease.
The replacement joined in spectator mode with a 16:30 IST scheduler deadline.
Neither viewer belongs in the matched comparison. See the
[opening receipt](../../data/laya-orchestration/mp4-sps-20261212/opening-receipt.json).

## 2026-12-12 09:28 IST — Miniship MP4 closed at completed level 3

All 76 headless starts and the separate spectator run began and ended with
**3 completed**; 4 was open, not earned. Native research and final strict
C9 agree on zero consumption in every run. No purple packs, research units
or MP4. The later strict poll saw additional production in 35 of 77 runs;
keep its counters separate from the research endpoint and paused save.

Only `C6-sequential_packs-s205003-s205003-1797023324` (`53cd9315`) made
blue: 52 red, 184 green, 98 blue and no purple at tick 1375488. The lab
held 4/4/4/0. Strict C9 at 1375509 confirmed the same production; the
physical prefix was saved at 1376604. This is a single C6 continuation,
not a treatment result. All 14 scopes inactive and released. No successor,
restart, deployment or adoption. The OUTLET controller receipt remains
absent; its independent matched evidence and cleanup are verified.

[Native and strict readback](../../data/laya-orchestration/mp4-first-20261212/tracks/evidence-index/native-closeout.json) · [Validated receipt](../../data/laya-orchestration/mp4-first-20261212/tracks/evidence-index/native-closeout-receipt.json) · [Physical audit](../../data/laya-orchestration/mp4-first-20261212/tracks/evidence-index/all.json)

## 2026-12-12 09:12 IST — distinguish idle pickups from work between full outputs

`python -m tools.laya_feed_report WORLD` now breaks valid craft windows
out by assembler and arm. DISCHARGE (`0c90e1c0`): three verified feeds,
25 comparable intervals, 75 unit deltas. Of 27 unit intervals with full
output at both ends, 10 still made cable. On 99607 the three downstream
units made 208, 228 and 344 crafts between ticks 910126 and 946573 despite
all six endpoint readings being full. No attribution at the merge. Offline
only; no changes to a runner, saved world or campaign.

## 2026-12-12 09:07 IST — size a connected power bridge against real claims

`ops-power-bridge-finish` vs `ops-power-bridge-pairs` (default off) tests
one complete remaining bill from an installed, generating prefix. Fresh
submission rechecks other projects' holds on all proposed materials. Of
31 independent TAP 99607 replays, only d254 grew from one to three poles;
a foreign ghost prevented the increase. Stock transfer, terrain and power
were modeled. No corresponding choice in the actual run. Fresh disposable
Python runner required; no live change or adoption.

## 2026-12-12 08:56 IST — bind a paid bridge to the machine and its arm

TAP 99607 (`801db407`) offered the red row's input arm 31 times after
a partial bridge, zero selections. The decision tape did not join the
assembler to the pole. `ops-power-bridge-pairs` (default off) records that
join and reuses the verified pole on a dead network only. Synthetic
same-network, split-network and retiring-arm replays discriminate the cases;
none proves a historical hookup. Fresh disposable Python runner only.

## 2026-12-12 08:48 IST — disposable endpoints and paired-cell hardware

December 12 Miniship headless runs: 76/76 accounted for at the 08:31 audit
(75 stalls, one tick-window timeout). Strict final and proxy C6 76/76,
no newly earned C6–9 or MP4, no science consumption. The separate sampled
spectator run stalled; final capture timed out. All 77 paused prefixes
passed hash and ZIP integrity checks; these are not restart tests.

DISCHARGE (`0c90e1c0`) did not expose the treated chemical placement in
either seed. Both paid for AM1 hardware while upkeep looked for AM2.
`ops-paid-mall-hardware` checks the submitted tier on a held paired half.
In 17 independent recorded gear-packet shortages, projecting the terminal
AM1 as installed cleared the material check, but nine subsequent declarations
reduced another owner's pole allocation. Installation at the decision tick
is not established. No run, adoption or provider delivery is inferred.

## 2026-12-12 08:29 IST — reserve against the current science draw

`ops-science-feed-reprice` is an opt-in comparison against the monitored
feed. After a verified branch falls behind new science commitments, the
planner can review its booked draw on that exact outlet. A valid increase
changes a ledger rate, not hardware. Compare actual downstream receipt
separately. No backfill or adoption; fresh disposable Python runner only.

## 2026-12-12 08:22 IST — keep temporary loans out of standing chest caps

GATE 99605 (`a505d1c2`) donor 3486 changed to cable with circuit control
off at d48; the maintenance reservation covered its footprint, and d49
saw control on again. Its return failed verification 167 times. The upkeep
payload was not retained. `ops-mall-cap-ownership` tests prevention, not
clearing a possibly unrelated circuit on return. Fresh disposable Python
runner only, no deployment or in-place repair.

## 2026-12-12 08:16 IST — inspect the wire supply by physical row

`python -m tools.laya_feed_report WORLD` reads the completed disposable
world without a runner. Spectator terminal t1090131: furnace 5673, four
wire machines, 0.625 plate/s nominal vs 3.167/s committed and 4/s at full
speed. All four were output-full at that instant, not input-starved.
DISCHARGE (`0c90e1c0`) control 99605 and treatment 99607 verified an extra
1.042/s reservation before the row required 2.542/s more than its original
furnace. The 1.5/s ledger gap does not establish a belt-flow gap. Neither
treatment reached chemical siting. No deployment, relaunch or adoption.

## 2026-12-12 08:03 IST — Miniship pilot endpoints and supply continuity

All eleven Miniship MP4 mini-cohorts (44 jobs, C6 reload at 672420, 6×,
seeds 99605 and 99607) are released. `laya-miniship-2126-mp4-mini-tap-4-20261212`
(`801db407`) had three stalls and one control window timeout; DISCHARGE
(`0c90e1c0`) had four stalls. All 44 held strict final C6 and reached proxy
C6. No strict C7–C9, blue/purple, consumption or MP4 RU. All physical saves
verified; this is not controller restart validation. Keep prior freezes;
no backfill, deployment, adoption or production action.

GATE restored seven of eight tracked donors. One belt machine kept circuit
control on and its release marker persisted. Do not disable verification.
In OUTLET the inherited science cable assembler was not another mall outlet.
Use `ops-mall-displaced-input` only as an offline-tested candidate against
`ops-mall-outlet-clearance`, not as a fix proven on the four jobs.

## 2026-12-12 07:44 IST — power reporting and GATE release

`python -m tools.laya_power_report WORLD/evidence/decision-states.jsonl`
separates sustained grid shortfalls from outages at observed drill outlets
and labs. In the 404-decision spectator journal, the grid survey missed
the remote copper network but three linked outlets each reported two
unpowered drills on 325 observations. The lab's last status was missing
science, not missing electricity. The separate spectator census confirmed
the drill island; the decision journal alone cannot assign its grid ID.

`laya-miniship-2126-mp4-mini-gate-4-20261212` at `a505d1c2` closed 4/4
stalled with C6 retained, no C7–9 or MP4 RU, four verified terminal saves.
TCP 32775 was released and leased to DISCHARGE about 987 seconds later.
At 07:39 IST TAP and DISCHARGE each had three terminal runs and one
active control, scheduler deadline 08:15 IST. Keep the TAP 99607 control's
window timeout distinct from a stall. No adoption, new run or deployment.

## 2026-12-12 06:57 IST — bridge accounting and discharge pilot

`laya-miniship-2126-mp4-mini-outlet-4-20261212` closed: four stalls,
strict C6 only, zero native RU, four verified saves and cleanup. TCP 32775
was leased to GATE after release. BRIDGE `971379e6`: ten of 34 paid prefix
ACKs survived as retry identities in the treatment; no exact continuation
offers. One lab received five poles before a two-pole shortage in the same
operation. Compare receipts, current stranded consumers, installation and
actual power separately. A large restock target is not a route length.

`laya-miniship-2126-mp4-mini-discharge-4-20261212` opened at 06:43:52 IST
on `0c90e1c0` with common paid feed and readbacks; chemical power only in
treatment. GATE and TAP are also active. At 06:56 IST across those three:
one completion, four running and seven queued. GATE 99607 confirmed belt
unit 3486 <206 and engine unit 10871 <1 after return, not evidence of saved
inputs. Paired seeds 99605/99607, 6×, scheduler cutoff 08:15 and systemd
08:20 plus 25 seconds. No further queue entries while backlogged. RELIEF
`6da04836` is an offline attribution replay only. No adoption or deployment.

## 2026-12-12 06:38 IST — physical copper feed, separate plastic discharge fault

Both `6bd07a77` FEED treatments installed supplemental belts. The 99607
selection at tick 902961 got its actual 112-ghost ACK at **903974**. All
180 later decision samples showed no dry cable; 153 had all four outputs
full. This was beyond the control endpoint. Both treatments later hit the
same unpowered plastic output arm after eight crafts. No blue, purple,
consumption or MP4. Next test holds the new feed and native readback common
and varies whole-cell chemical power only. No attribution from a merged
belt to an individual source or promotion from a two-seed pilot.

`laya-miniship-2126-mp4-mini-bridge-4-20261212`: four stalls at C6, four
physical prefixes, released (one legitimate later port re-lease). Outlet
`b450231b` remains live. Gate `a505d1c2` opened 06:26 and tap `801db407`
queued 06:37, independent 6× pairs 99605/99607. Tap targets the paid but
unconfigured circuit chest concealed by a successful mall fallback (circuit
99605, after matched cutoff). Inspect the native bar separately from receipt
at the downstream inserter. Scheduler 08:15, systemd 08:20 + 25 s. Preserve
all freezes and controllers. No adoption, grants or production action.

## 2026-12-12 06:20 IST — supplemental copper belt installed; two separate mall faults

Belt, circuit, owner and feed pilots: 16/16 completed stalls, retained physical
saves and released jobs. Strict final C6, no earned C7–C9 or MP4. A later
bridge server legitimately reused one released belt port. Feed 99607 funded
108 belts + four underground endpoints at tick 902961; installation verified
932750, after the control endpoint 835032. Four cable machines had accumulated
1,887 crafts but zero were working at that check. Do not equate installation
with relief, or compare unpaired endpoints as a treatment win.

The GUI terminal save showed the left belt provider was full (4,600 belts
plus two other occupied slots), its output hand still holding an old belt.
The other half had 48 free slots. In 32/33 earlier runs (frontier, lab,
power, GUI), at least one of the belt and engine donors lost its logistic
condition after lending. The engine donor and the two belt halves had distinct
inherited limits; no item-wide cap reconstructs them. Test the verified
per-loan fallback separately from the outlet preflight.

`laya-miniship-2126-mp4-mini-{bridge,outlet}-4-20261212`: 99605/99607 paired
6× C6, 600k/2700s, same sustained-deficit control. Bridge `971379e6` opened
05:56 (07:55/08:00+25s); outlet `b450231b` opened 06:11 (08:15/08:20+25s).
At 06:20, bridge two stalled/two running; outlet two running/two queued.
Outlet 99607's first 39 retained reads reported room after the held stack,
not 39 avoided failures. See the local MP4-first handoff for the pilots and
deadlines. No changes to defaults, production, active freezes or controllers.

## 2026-12-12 05:41 IST — Miniship visual run closed; four fresh paired diagnostics

The 6× GUI job on `604da225` (99607) stopped after 404 decisions. The final
image timed out **after** the stall; count the registry timeout, not a completion.
Last research observation at 1,084,826: 291 red and 92 green made, four of each
in one lab, no blue, purple or consumption, zero MP4. The paused physical save
at 1,090,131 is not controller recovery. Verified cleanup and 1280×720 restoration.
The observed cable expansion shared one 0.625 plate/s furnace across four AM1s
with a combined 4/s inlet. Six different copper drills had no power on grid 26.
Later all four cable assemblers backed up; the last incomplete chemical build
needed pipe while a borrowed cell was output blocked.

The lab and power pilots stalled 8/8, fully cleaned with 8/8 terminal prefixes,
strict and proxy C6, no new C7–9 or native RU. One verified arrival reset on
lab 99605. Neither power treatment reached the tested chemical operation.
`laya-miniship-2126-mp4-mini-{belt,circuit,owner,feed}-4-20261212` started
05:34–41 on `a5755463`, `604da225`, `3de182cd`, `6bd07a77`, respectively.
Each has two control/treatment pairs (99605, 99607), C6, 6×, 600k ticks or
2,700 s. Check earlier matched native endpoints and mechanism exposure, not
unmatched totals. Scheduler cutoff 07:55 IST, scoped systemd stops 08:00 plus
25s. Separate frozen Python copies only. No default adoption or production change.

## 2026-12-12 05:13 IST — Miniship MP4 pilots, in progress

`laya-miniship-2126-mp4-mini-{lab,power}-4-20261212` opened 04:53–55 IST
on `88d37534` and `ddcd3242` respectively. Four planned each: C6, 99605 and
99607, paired, 600k ticks/2700 s, 6×, strict C7–9 and native MP4. Belt
`a5755463` and circuit `604da225` are separate diagnostics, not adopted.
`laya-miniship-2126-mp4-gui-1-20261212` opened 05:07 IST, `604da225`, one
C6 trace-only 99607 at 6×. An isolated spectator changes the run conditions;
this is for visual diagnosis, not a matched control. Check the registry and
closeout receipts before inferring any outcome. No production authority.

## 2026-12-07 03:15 IST — complete the midnight Miniship cutoff

The recurring review is disabled and independent scheduler readback showed no next run. All five cohorts cleaned up. The 20 jobs ended with 19 completions and one wall timeout. The cutoff census verified zero scoped units, processes, cgroups, listeners, or reservations. The four trial commits have archive tags. All 16 matched pairs held strict C6 and C6a. Labs consumed zero packs and completed zero research levels. Default adoption remains on hold. [Final audit](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-3h-20261207-0015/final-audit.json) · [Matched seed results](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-3h-20261207-0015/matched-seed-results.md) · [Later observations](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-3h-20261207-0015/later-observations.md)

## 2026-12-07 02:45 IST — close midnight Wave 2

Both Wave 2 cohorts cleaned up, and the treatment receipt pins the fresh 4,200-second control binding. Matched stock waits fell from 40 to 5. Matched pack output fell from 196 to 120, and labs consumed zero packs. All four same-seed comparisons held strict C6 and C6a. The last control reached its wall cap and lost C6a in a later sample. Treatment menu means were 61–66 ms. Hold the trial variant under the long-window rule. [Terminal review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-3h-20261207-0015/wave2-tap-stock-on-sulfur/main-terminal-review.json) · [Native and host snapshot](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-3h-20261207-0015/observed-024553.json)

## 2026-12-07 01:28 IST — verify midnight Wave 2 openings

Four stock-recovery treatments and four fresh sulfur-retry controls passed native opening checks. Each job has a 4,200-second cap, and the last start was 01:27:21 IST. The treatment adds the existing intermediate stock recovery factor to exact b20bdfc4. Its opening receipt pins the fresh control freeze. The 03:15 IST cutoff is armed. [Opening evidence](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-3h-20261207-0015/observed-012834.json)

## 2026-12-07 01:22 IST — close midnight Wave 1

All 12 Wave 1 jobs cleaned up and all three closeout receipts validated. Every arm preserved strict C6/C6a on all four seeds. At matched terminal polls, Arm 1 produced 160 packs against 154 in control, Arm 2 produced 326 against 203, and Arm 3 produced 376 against 216. All three ended with zero pack consumption or completed research. The Wave 1 variants are held under the long-window rule. [Matched native and host snapshot](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-3h-20261207-0015/observed-012232.json) · [Wave state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-3h-20261207-0015/state.json)

## 2026-12-07 00:29 IST — verify midnight Wave 1 openings

All 12 treatment jobs started by 00:29:14 IST. Native readback verified tick 528,350, 21/50 robots, zero grants and 24 distinct listening endpoints. The stock recovery, requester hardware and deferred sulfur arms each have a passing focused and fast gate on exact parent `a00bfe88` and use the archived 7,200-second control. Gameplay is capped at 02:55 IST and the hard cutoff is 03:15 IST. [Opening snapshot](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-3h-20261207-0015/observed-opening-wave1.json) · [Wave state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-3h-20261207-0015/state.json)

## 2026-12-07 00:15 IST — transition to the midnight Miniship wave

The prior evening wave closed with all 16 jobs clean and both schedules disabled. The new wave pins the completed a00bfe88 7,200-second control, with all four strict C6/C6a outcomes. Three Claude Opus 5.5 workers are preparing one-factor options. The 03:15 IST cutoff is armed. [Prior audit](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-2105/final-audit.json) · [Control binding](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-3h-20261207-0015/controls/a00bfe88-7200s-control/terminal-control-binding.json) · [Wave state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-3h-20261207-0015/state.json)

## 2026-12-06 22:32 IST — close the evening Wave 1 cohorts

All 16 Wave 1 jobs ended in stalls and cleaned up. All four receipts and the fresh 7,200-second control binding validated. The cutoff preflight found zero scoped units, processes, cgroups, listeners and reservations across 32 recorded endpoints. Arm 2 produced 292 matched red packs against 168 in control. All three steel promotions on its exposed seed failed to find a site. The Blue-producing seed chose no promotion and produced 56 Blue after the matched edge. All three treatments are archived and held. The recurring review and 01:05 IST cutoff audit remain armed. [Matched seed results](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-2105/wave1-matched-seed-results.md) · [Pre-cutoff census](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-2105/terminal-preflight-223204.json)

## 2026-12-06 21:24 IST — verify all Wave 1 openings

The fresh control and all three 7,200-second treatments verified four native openings each. All 32 scoped endpoints were distinct, and all 12 treatment logs confirmed the declared lever. The gameplay deadline is 00:50 IST, with the 01:05 IST independent cutoff audit armed. Matched treatment results remain provisional while the cohorts run. [Native opening readback](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-2105/observed-212418.json) · [Wave state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-2105/state.json)

## 2026-12-06 21:10 IST — open the evening Miniship wave

All four fresh `fbe1d13b` control seeds opened from the original tick-528350 save with 21/50 robots and zero grants. The 7,200-second control matches the three planned Opus 5.5 arms. Eight scoped endpoints are listening. The review runs every 15 minutes, and the cutoff audit is armed for 01:05 IST. The three treatments are under offline validation. [Wave state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-2105/state.json) · [Fresh control opening readback](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-2105/observed-211017.json)

## 2026-12-06 20:00 IST — complete the Miniship composition cutoff

The recurring review is disabled and has no next run. All 28 jobs from seven cohorts are clean, including one wall timeout. The cutoff census found zero scoped units, processes, cgroups, listeners and reservations. All seven receipts validated. Across 20 matched comparisons, both sides recorded zero pack consumption, working lab-ticks, sustained research and completed levels. All five treatments are held. The timeout retained its matched window and left one treatment menu mean unavailable. The 19 measured means ranged from 60.3 to 75.1 ms/call. No runtime lifecycle action was needed. [Final audit](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/final-audit.json) · [SHA-256](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/final-audit.sha256) · [Wave 1 per-seed results](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/matched-seed-results.md) · [Wave 2 per-seed results](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/wave2-matched-seed-results.md)

## 2026-12-06 19:27 IST — close both Wave 2 pairs

All 28 wave jobs have terminal outcomes and cleaned up. Twenty-seven ended as stalls and Arm 5 seed 101031 hit its wall cap. Arm 4 reduced matched blocked extension choices from 301 to 23 and added one typed fault. Arm 5 produced zero matched science. Beyond its control’s terminal tick, the timed-out seed produced 136 red and 15 green packs and consumed zero. Its matched endpoint was fully observed, and a treatment end poll and whole-run menu mean are unavailable. The guarded sibling acknowledgement was never observed. All five integrations are held. The 20:00 IST audit will refresh the teardown census and confirm the recurring review has no next run. [Wave 2 per-seed results](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/wave2-matched-seed-results.md) · [Pre-cutoff census](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/wave2-terminal-preflight-192714.json) · [Arm 5 closeout](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/arm5-owned-mall-resume/closeout-receipt.json)

## 2026-12-06 18:14 IST — verify the Arm 5 native openings

Arm 5's fresh control and treatment verified all eight openings on the original C6 zero-grant save. All 16 Wave 2 jobs were running with 32 unique listening endpoints. The reviewed Arm 5 revision requires the acknowledged requester-configuration and assembler-ghost action types and passed retained replay, 391 focused cases and the fast gate. Both sides hold strict C6/C6a on every seed at the early matched edges. The 19:45 IST gameplay stop and 20:00 IST audit remain in force. [Matched opening readback](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/observed-wave2-181426.json) · [Arm 5 review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/arm5-owned-mall-resume/main-review.json)

## 2026-12-06 18:03 IST — open the fresh R30 composition pair

The fresh Arm 4 control and treatment are running under equal 5,400-second caps and a 19:45 IST gameplay deadline. Main verified eight native openings and 16 scoped listeners. The treatment adds only the R30 backoff to exact Arm 1. The Arm 1 trace found all 39 matched resume waits followed an acknowledged sibling's change to a shared requester. Opus is testing an ownership-preserving Arm 5 fix offline against the retained records. Arm 5 admission is conditional. [Wave 2 state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/state.json) · [Native openings](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/observed-wave2-180330.json)

## 2026-12-06 17:29 IST — close all 12 composition jobs

All 12 jobs are clean, all three closeout receipts validate, and all three frozen sources are archived. Arm 3 retained strict C6/C6a on all four seeds and recorded zero red packs against 16 matched on exact C6-2. None of its native menus exposed the proposed supply-wait eligibility rule. All three treatments are held. The 20:00 IST cutoff wake remains armed. [Closeout](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/closeout-summary.md) · [Per-seed results](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/matched-seed-results.md)

## 2026-12-06 16:50 IST — close and hold the stock-tap AC priority arm

Arm 1 cleaned all four jobs, its closeout validated, and its frozen revision `118ac279` is archived. Strict C6 held in 4/4 and C6a improved from 3/4 to 4/4 by recovering seed 101030. That seed's terminal log shows two pipeline-ready events and zero fully funded permanent AC startup events. Seed 101031 produced 49 matched red packs against 46 and reached four in labs 1,442 ticks earlier. It added one science-source verification fault. Both sides recorded zero consumption, working lab-ticks, sustained RU and completed levels. Seed 101810 stalled 176,146 ticks before its control. Integration is held. One Arm 3 seed remained active. [Matched review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/arm1-ac-priority-stock-tap/main-terminal-review.json) · [Source archive](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/source-archive-receipt.json)

## 2026-12-06 16:39 IST — close and hold the R30 extension backoff

Arm 2 completed and cleaned all four jobs. The exact C6-1 comparison shows 169 → 19 choices for extensions already marked blocked, 16 → 56 red packs, and 0 → 4 red packs seen in labs. Both sides recorded zero consumption, working lab-ticks, sustained RU and completed levels. Treatment held C6 in 4/4 and C6a in 3/4. Seed 101030 gained C6a and added two sulfur petroleum-header faults, and 101031 lost C6a. Main held integration and tagged the exact frozen source. [Matched review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/arm2-r30-extension-backoff/main-terminal-review.json) · [Source archive](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/source-archive-receipt.json)

## 2026-12-06 16:07 IST — verify all 12 composition openings

All three cohorts are running. Twelve native openings verified on the original tick-528350 save with 21/50 robots and zero grants. Twenty-four unique scoped listeners verified. Arm 3 `652ac07c` uses exact C6-2 `2267fe77`; its replay restores Blue after Purple's recorded supply wait. Each job's full cap fits with at least 113 minutes left for cleanup. At the opening snapshot all three treatments held strict C6/C6a on four seeds. No working labs or lab arrivals were measured at the provisional matched edges. [Opening verification](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/opening-verification-160756.json) · [Arm 3 review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/arm3-blue-menu-visibility/main-review.json)

## 2026-12-06 16:01 IST — open the Miniship composition wave

Controller A published both exact closed C6 bindings. Main verified the four seeds per control, original save and runtime hashes, archive refs, native evidence and prior cutoff. Arm 1 `118ac279` and Arm 2 `0b5e3252` passed their focused and fast gates and have conditional approval for Controller A's scoped admission checks. Arm 3 remains under offline review. The 20:00 IST cutoff wake is armed. [Wave state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/state.json) · [Arm 1 review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/arm1-ac-priority-stock-tap/main-review.json) · [Arm 2 review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/arm2-r30-extension-backoff/main-review.json)

## 2026-12-06 05:37 IST — close the December 6 01:35 Miniship wave

The recurring review is disabled with no next run. Main and Controller A verified all 12 jobs clean, all three closeout receipts valid and all 24 recorded endpoints free. The 12 matched native comparisons reproduced. All treatments remain held and the frozen sources are archived. [Final audit](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-0135/final-audit.json) · [SHA-256](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-0135/final-audit.sha256) · [Per-seed results](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-0135/matched-seed-results.md)

## 2026-12-06 03:45 IST — hold the midpoint follow-up and rehearse cutoff

The trace found distinct blockers across five C6 terminals. The 101030 replay improved AC startup reservations but did not establish permanent placement or strict C6a recovery. No new cohort was approved. All 12 completed jobs remain clean and the 05:35 IST audit remains armed. [Main review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-0135/c6-wave2-stall-trace/main-review.json) · [Cutoff procedure](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-0135/README.md)

## 2026-12-06 03:09 IST — close and archive all three December 6 cohorts

All 12 jobs are clean, all three receipts validate, and all three frozen revisions are archived. The 12 final same-seed comparisons show no pack consumption, working lab-ticks, sustained research or completed levels. All three treatments remain held after matched earlier-service regressions. The 05:35 IST audit remains armed. [Closeout](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-0135/closeout-summary.md) · [Per-seed results](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-0135/matched-seed-results.md) · [Source archive](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-0135/source-archive-receipt.json)

## 2026-12-06 02:22 IST — verify native retirement and host-guard exposure

C0-4 seed 204109 released the iron starter after verifying the acknowledged successor at the former provider tile. Its exact C0-1 control had one typed retirement failure in the same window. The treatment held C2 and cleaned after stalling. C6-1 seed 101030 restored the borrowed cable slot and recorded a host count of 0/2. Ten jobs remain live. The matched windows still report zero produced and consumed packs, lab arrivals, working lab-ticks and research. [Native witnesses](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-0135/mechanism-witness-022222.json) · [Matched metrics](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-0135/review-022222.json)

## 2026-12-06 01:56 IST — verify the eight next-wave openings

C0-4 and C6-2 verified all four native starts each against the exact closed C0-1 and shared C6 controls. All 16 scoped endpoints were listening. C6-2 recorded priority 105 in all four reservation ledgers, and seed 101810 placed four funded AC ghosts. The first matched windows still report zero packs, working lab-ticks, sustained research and completed levels. [Host and native evidence](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-0135/observed-015639.json) · [AC kit evidence](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-0135/ac-kit-native-015639.json) · [State](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-0135/state.json)

## 2026-12-06 01:50 IST — finalize the evening cutoff and clear next-wave preflight

The evening recurring review is disabled with no next run. The hash-pinned cutoff confirms 28 clean jobs, seven validated receipts, zero scoped residuals and 20 reproduced native comparisons. All five treatments remain held. Controller A has approval to admit C0-4 `572793c1` and C6-2 `2267fe77` after capacity and full-budget checks for the 05:35 IST wave. [Final evening audit](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-2150/final-audit.json) · [Checksum](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-2150/final-audit.sha256) · [Next wave](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-0135/state.json)

## 2026-12-06 01:35 IST — begin offline preflight for the next Miniship wave

Three Claude Opus 5.5 workers are preparing the live mall-host guard, permanent advanced-circuit funding and the exact C0 starter-retirement replay. The 01:50 IST audit for the prior wave remains armed. New gameplay requires that audit and Main's reviewed candidate approval. The new wave's hard cutoff is 05:35 IST and its four-seed admission limit is 05:00 IST, subject to full cap and cleanup time. [Next-wave state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-0135/state.json) · [Prior closeout](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-2150/closeout-summary.md)

## 2026-12-06 00:05 IST — close all 28 evening jobs

All seven receipts validate and all seven frozen revisions are archived. The scoped census found zero active units, processes, cgroups, listeners and reservations. All five treatments remain held. C6-1c reduced matched occupied-tile faults from 23 to zero, lost matched C6a in 101029 and recorded zero produced packs against the control’s 42 red. The 01:50 IST cutoff audit will recheck scoped cleanup and disable the recurring review. [Closeout summary](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-2150/closeout-summary.md) · [Source archive](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-2150/source-archive-receipt.json)

## 2026-12-06 00:03 IST — verify the C6 downstream trace

Twenty-seven of 28 jobs are clean. Only C6-1c seed 101810 remains active. The trace verified that seed 101029 lost C6a after the cable slot was converted and the advanced-circuit loan starved. The two transient sulfur attachment faults occurred on 101031. The evidence supports testing a live-donor quota guard in a separate exact match. C6-1c remains held with zero matched packs and 0 working of 3,857,562 installed lab-ticks. [Trace](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-2150/c6-next-downstream-trace/trace.md) · [Matches](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-2150/review-000229.json) · [Reconciliation](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-2150/controller-reconciliation-000229.json)

## 2026-12-05 23:53 IST — reconcile six evening cohort closeouts

Controller A’s six receipts validate. Twenty-five of 28 jobs are clean, and only C6-1c seeds 101030, 101031 and 101810 are live. In the provisional C6-1c comparison, 101029 lost matched strict C6a. The sampled treatment windows have zero production, delivery and consumption, 0 working of 3,411,828 installed lab-ticks, zero sustained research and zero levels. Local integration remains held. An Opus 5.5 worker is tracing the first downstream blockage using retained evidence. The recurring review and 01:50 IST cutoff wake are armed. [Reconciliation](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-2150/controller-reconciliation-235250.json) · [Paired metrics](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-2150/review-235250.json)

## 2026-12-05 23:33 IST — bind the shared controls and open C6-1c

Both exact shared controls are closed and archived. C0-1 and C6-1b remain held after earlier-service regressions. C6-1c starts from the exact closed C6-1b source and tests the requester site occupancy guard only. All four openings verified. C0-2 seed 204105 is still live. The latest frozen wall stop is 01:30:06 IST with 19 minutes 54 seconds for cleanup. [Evening session](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-2150/README.md) · [Evidence and wakes](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-2150/state.json)

## 2026-12-05 22:31 IST — review owned stock-tap commissioning

All three treatments opened. Eight of 20 jobs have cleaned. The shipped requester rebuild hook removed ghost requests, and an isolated reproduction verified post-build configuration on the same chest. C6-1b `d17aee2f` has conditional admission approval against the exact C6-1 terminal binding, subject to scoped capacity and deadline checks. Controller A owns lifecycle. [Review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-2150/c6-1b-stock-tap-commissioning/main-review.json) · [State](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-2150/state.json)


## 2026-12-05 21:50 IST — start the evening Miniship improvement wave

Both four-seed `30e463f9` control units froze and started on Miniship. C6 uses the integrated incremental feeds preset and the original tick-528350 checkpoint. C0 uses the shared-lines finite AC consumer preset and the original zero-grant source. Controller A owns lifecycle. The three first candidates are with Claude Opus 5.5 workers. Four-seed admissions close at 01:15 IST, subject to full wall cap and cleanup margin before the 01:50 IST hard cutoff. [Evening session](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-2150/README.md) · [State and schedules](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-2150/state.json)

## 2026-12-05 15:45 IST — verify Miniship cutoff and disable recurring review

The cutoff census verified 48 cleaned jobs, 12 validated receipts and three immutable control bindings. All scoped units, processes, cgroups, ports and reservations cleared. The recurring review is disabled with no next run. Original inputs and archive tags verified. The local feature head is `30e463f9` and default adoption remains held. No runtime lifecycle action is required. [Final audit](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/final-audit.json) · [SHA-256 checksum](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/final-audit.sha256) · [Closeout summary](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/closeout-summary.md)

## 2026-12-05 14:35 IST — reconcile all 12 Miniship cohorts

All 48 jobs completed and cleaned. Controller A validated all 12 closeout receipts and published the exact C0, C6 and A2 terminal bindings. Main verified zero live Dec 5 reservations, processes and listeners and archived all 12 frozen revisions. The 15:45 IST audit above confirms recurring-review disablement. [Reconciled cleanup](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/controller-reconciliation-143443.json) · [Closeout summary](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/closeout-summary.md)

A8 kept every held matched strict milestone against exact A2, avoided its earlier tool error and delivered four red packs into labs. The tested A2 prerequisite and A8 repair landed together as the default-off `30e463f9`. A6’s drill readback landed separately as `c0eaab33`. A7 remains held after seed 101810 lost 56 matched red packs. B3 remains held after zero smaller-tier fallback acknowledgements and 56 matched typed events against 17 on control. All 40 matches recorded zero pack consumption, working lab-ticks, sustained research and completed levels. The default adoption gate still applies. [A8 integration receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/a8-c6-pack-outlet-before-growth/main-integration-receipt.json) · [Native paired results](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/main-native-143232.json)

## 2026-12-05 14:17 IST — verify B3 lab arrivals and A7 fallback choices

The scoped census counted 43 cleaned and five active of 48 jobs. B3 seed 204105 produced 132 red packs and reached a lab inventory of 10 before its matched terminal tick 608558. It recorded zero consumption, 0 working of 933,920 installed lab-ticks, zero sustained research and zero levels. The expected smaller-tier fallback has no native acknowledgement in the current logs. [Scoped reconciliation](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/controller-reconciliation-141600.json) · [Matched readback](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/main-native-141600.json)

A7 exposed alternate pack choices in 28 matched menus across its four seeds. Seven were selected and two selected operations submitted source construction. Its sampled matches recorded 124 red packs and zero lab arrivals or consumption. A7 and A8 each have seed 101029 still live. B3 has three live seeds. [A7 alternate-choice readback](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/a7-c6-scoped-pack-fallback/native-alternates-141600.json) · [Session state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/state.json)

## 2026-12-05 14:06 IST — integrate the verified A6 drill readback locally

A6’s four-seed cleanup and closeout validated. All held matched strict milestones were preserved. The matched windows produced 112 red packs, with zero lab arrivals and consumption, 0 working of 5,503,914 installed lab-ticks, 0 sustained RU per game minute and 0 levels. The four paired windows had zero typed and four untyped stuck events. In seed 101029, copper-ore hardware readback advanced to copper-plate construction with no disconnected-drill fault. [A6 closeout](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/a6-c6-science-drill-connectivity/closeout-receipt.json) · [Matched readback](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/main-native-140451.json)

The verified source change landed locally as `c0eaab33` on the feature branch after 39 focused passes and a fast gate with 2,215 passes and two skips. Existing variants retain their settings and the adoption rule still governs their promotion. Controller A’s existing freezes continue to cleanup. The scoped census counted 40 cleaned and 8 active of 48 jobs. [Integration receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/a6-c6-science-drill-connectivity/main-integration-receipt.json) · [Scoped reconciliation](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/controller-reconciliation-140451.json)

## 2026-12-05 13:59 IST — close A4 and B4

The scoped census counted 38 cleaned and 10 active of 48 jobs. All eight physically closed cohorts have validated Controller A receipts. A4 held strict C6 on all four native end polls, with two C6a losses and one additional typed fault across the earlier matched edges. Controller A verified at 14:00 IST that its earlier “present C6” count of 1/4 came from a live snapshot. The terminal ledger and raw end polls agree on C6 4/4 and C6a 2/4. A4 produced 112 red and 56 green packs in matched windows, plus 16 green in continuation. [Scoped reconciliation](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/controller-reconciliation-1400.json) · [A4 clarification](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/a4-c6-logistic-lender-count/closeout-clarification-strict-end.json) · [Paired readback](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/main-native-135743.json)

B4’s matched 53 green packs and peak lab inventory of 16 came from seed 204105. In the exact full-run terminal records, B4 held C6 in two seeds and the control held in all four. Seed 204103 lost matched C6a. Neither arm logged a furnace-stock denial. Local integration stays held for A4 and B4. Neither trial recorded pack consumption, working lab-ticks, sustained research or completed levels. [B4 receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/b4-c0-furnace-stock-gate/closeout-receipt.json) · [Session state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/state.json)

## 2026-12-05 13:56 IST — reconcile terminal receipts and review service gates

The scoped census counted 37 cleaned and 11 active of 48 jobs. The reconciler verified six Controller A receipts against their frozen and terminal ledgers. Seven cohorts had physically closed. B4 is the one awaiting its controller receipt. All existing jobs retain their frozen deadlines. [Controller reconciliation](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/controller-reconciliation-135453.json) · [Session state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/state.json)

A4 remains held after seed 101029 lost strict C6a at its matched terminal edge. A6 and A8 each have one seed still live, and both retain C6 and C6a on all four observed matched edges. A8 seed 101031 remains the terminal red-pack arrival witness, with four seen in labs. All matched observations still show zero consumption, zero working lab-ticks, zero sustained RU per game minute and zero completed levels. [Matched readback](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/main-native-135453.json)

## 2026-12-05 13:49 IST — close A1 and verify A8 red-pack delivery

The full-budget admission window closed at 13:45 IST. The scoped census counted 35 cleaned and 13 active of 48. A1’s validated closeout shows four cleaned seeds and matched production of 68 red and 56 green packs with zero arrivals, consumption, working lab-ticks, sustained research or levels. Local integration is held. The matched 101810 paths diverged at iron-stick mall allocation before dedicated-row construction, no terminal runner log shows a route-budget refusal, and A1 has one additional typed fault at the earlier matched edges. [A1 closeout](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/a1-c6-first-slice-routing/closeout-receipt.json) · [Scope and decisions](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/state.json)

A8 seed 101031 verified one producing red machine at tick 677566, submitted a lab lane at 696257 and reached an observed lab inventory of four at 697825. It ended its match at tick 737501 with 56 red packs produced, zero consumed, 0 working of 1,286,271 installed lab-ticks and zero levels. B4’s four runs have physically cleaned and its Controller A receipt is pending. B4 seed 204105 retains the matched green-pack arrival. The terminal stock-gate scan found zero furnace-supply denials in either arm. [Native readback](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/main-native-134815.json) · [B4 stock-gate scan](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/b4-c0-furnace-stock-gate/observer-stock-gate-terminal-1348.json)

## 2026-12-05 13:34 IST — open A7 and verify B4 green-pack arrival

A7 opened all four seeds on the exact closed C6 control. The last slot started at 13:33:21 IST and has 11 minutes 38 seconds between its full wall cap and the hard cutoff. The scoped census counted 31 cleaned and 17 active of 48 jobs. The original C6 save, 21/50 robots, zero grants, engine and runtime mods matched the frozen control. [A7 opening receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/a7-c6-scoped-pack-fallback/controller.json) · [Scoped census](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/host-133353.json)

B4 seed 204105 produced 53 green packs and reached a lab inventory of 16 at tick 612788, before its matched terminal tick 651028. It recorded zero consumption, 0 working of 1,983,278 installed lab-ticks, 0 sustained RU per game minute and zero levels. The current C0 and B4 scans have zero furnace-supply denials, and seed 204103 lost matched C6a. Local integration remains held pending the terminal and mechanism review. [Matched native readback](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/main-native-133353.json) · [Stock-gate scan](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/b4-c0-furnace-stock-gate/observer-stock-gate-1331.json)

## 2026-12-05 13:22 IST — open A8 and B3 on exact closed controls

The four validated closeouts cover the C0 control, A2, B1 and B2. A2 made 36 red packs and never offered a partial lab feed. A8 opened all four seeds against its exact A2 terminal binding to test verification of the first outlet before growth. B3 opened all four against the closed C0 control to test a paid, pole-preserving fallback iron tier. The current C0 control reached ordinary expansion. The retained R49 encounter supplies the specific collision witness. The scoped census counted 27 cleaned and 17 active of 44 jobs. [Scope and decisions](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/state.json) · [A8 openings](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/a8-c6-pack-outlet-before-growth/controller.json) · [B3 openings](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/b3-c0-iron-service-tiers/controller.json)

B1 is rejected after all four jobs closed without a funding acknowledgement and the whole-run strict C6 retention count was 1/4. B2 integration is held for the matched C6a loss and typed fault increase. In the C0 control seed 204109 continuation after the B1 matched cutoff, 163 red packs were produced and lab inventory reached 12 at tick 667679. There was zero consumption, zero working lab-ticks, zero sustained RU per game minute and zero levels completed. [Paired and continuation evidence](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/main-native-131630.json)

## 2026-12-05 13:03 IST — review the first terminal B2 service loss

B2 seed 101810 lost strict C6a plastic consumption by the earlier terminal tick 710368. Its exact control still held C6a. Seed 101030’s sibling commissioning acknowledgement remains verified, and local integration is held. The scoped census counted 21 cleaned and 15 active jobs. A8 has four effective slots available and awaits exact A2 seed 101029’s terminal binding. [Paired evidence](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/main-native-130101.json) · [Controller queue and scope](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/state.json)

## 2026-12-05 12:58 IST — open A6 and close the C6 control

All four A6 jobs opened with the original C6 save, 21/50 robots and zero grants. Controller A validated the exact C6 control closeout and pinned its terminal binding. It produced 108 red packs over four completed runs, with zero lab arrivals, consumption or completed levels. All four B1 treatments cleaned up without a rung-cell funding acknowledgement. That candidate remains held. Miniship has 20 cleaned and 16 active jobs across 36 starts. A8 preflight passed against exact A2 and awaits its terminal binding, four free slots and full wall-budget headroom. [A6 openings](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/a6-c6-science-drill-connectivity/controller.json) · [C6 terminal binding](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/controls/c6-aa84-control/terminal-control-binding.json) · [Scoped census](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/host-125807.json)

The latest provisional A1 readback records 68 red and 56 green packs made, zero arriving or consumed, 0 of 6,417,954 installed lab-ticks working, 0 sustained RU per game minute and zero levels. B2’s native sibling commissioning acknowledgement remains the one verified mechanism change. Review the final matched evidence before any gameplay integration. [Paired native readback](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/main-native-125818.json)

## 2026-12-05 12:54 IST — open A4 and verify the first native sibling reconciliation

A4 opened the four exact C6 seeds with the original tick-528350 save, 21/50 robots and zero grants. The Miniship census counted 18 cleaned and 14 running of 32 starts. The C6 control is inactive and all four control jobs have released their reservations. Controller A has the A6 admission request and owns its capacity and deadline checks. A8 is staged for exact A2 comparison, pending A2’s terminal binding and sufficient time and capacity. [A4 opening receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/a4-c6-logistic-lender-count/controller.json) · [Scope and queue](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/state.json)

B2 seed 101030 acknowledged its electric-furnace recipe on the original devices after the sibling rail group joined the shared requester. A1 produced 68 red and 56 green packs at the provisional paired endpoints, versus 56 red and zero green on the control. Its treatment lab utilization was 0 of 6,173,970 installed lab-ticks. All six comparisons had zero observed lab arrivals and pack consumption, zero sustained RU per game minute and zero completed levels. Candidate integrations remain held pending complete paired evidence. [Matched native readback](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/main-native-125243.json) · [B2 commissioning readback](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/b2-owned-mall-support-reconcile/commissioning-125243.json)

## 2026-12-05 12:33 IST — open the mall-resumption and furnace-stock cohorts

C6 B2 opened all four Miniship seeds against exact `aa84a154` using the original 21/50 robot checkpoint and zero grants. At the first matched cutoff its commissioning guard had no live reconciliation receipt. C0 B4 also opened all four original 50/50 robot seeds with zero grants. It gives the furnace cap check access to the current growth transaction’s own paid stock. A2 seed 101810 ended with 36 red packs and zero lab offers. Its follow-up stages one verified outlet before growth. The current comparisons have zero pack arrivals, consumption, working lab-ticks, sustained RU per game minute and completed levels. [B2 openings](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/b2-owned-mall-support-reconcile/controller.json) · [B4 review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/b4-c0-furnace-stock-gate/main-admission-review.json) · [A2 follow-up](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/a8-c6-pack-outlet-before-growth/main-review.json)

## 2026-12-05 12:05 IST — start the matched Miniship improvement wave

The 11:45–15:45 IST Miniship window has two four-seed controls at `aa84a154`. The C6 first-slice routing and C0 rung-cell funding treatments each opened four seeds. C6 incremental lab feed opened its fourth seed when B1 seed 204103 stalled before chemical funding and released its slot. All 20 jobs opened. The first complete 12-pair provisional readback measured zero sustained RU per game minute, zero working lab-ticks and zero completed levels. The next starts require live capacity and sufficient time for the frozen budget. Controller A owns all unit lifecycle and cleanup. The next admissions close by 15:10 IST and the independent cutoff is 15:45 IST. [Scope, freezes and readback](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/state.json)

Revision `6db1a277` adds opt-in wall-only budgeting on the feature branch. The two capped runner replays retain identical decision signatures. Existing campaign freezes keep their original launchers and budgets. [Wall-budget receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/wall-bounded-budget/integration-receipt.json)

## 2026-12-03 15:52 IST — close the Miniship major-upgrades session

Final audit verified all 37 session units, zero scoped processes or live reservations, and all eight Round 56 ports free. The recurring review is disabled. The 160 frozen jobs account for 140 completed runs, eight prelaunch failures, eight reboot interruptions and four cancellations. Recorded research was 0 RU per game minute with zero sustained windows, zero working lab-ticks in the matched readbacks, and zero completed levels. Local integration ends at `aa84a154` with three changes. Default adoption remained held, and 33 frozen cohort-arm revisions are archived. The independent paid MP4 continuation and six-machine gear preparation are reported separately. Lifecycle is closed. [Final report](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/closeout-summary.md) · [Audit receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/final-audit.json)

## 2026-12-03 14:58 IST — retire archived temporary review branches

The session has 33 exact cohort-arm archive tags. Twenty clean temporary review worktrees are preserved as detached checkouts at their tested revisions, bringing the total retired branch count to 22. Ten remaining branches belong to provider-managed worktrees and remain attached. Local main still has the original source tree. The final cutoff audit remains scheduled for 15:50 IST. [Branch retirement receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/source-archive-branch-retirement.json)

## 2026-12-03 14:43 IST — close the Round 56 terminal-extension trial

All four jobs stalled, cleaned up and released their reservations. The frozen variant armed the filter and logged zero withholds in 1,564 decisions. Seed 204109 reached strict C6 in its treatment-only continuation. Both arms had 0 research units per game minute, zero qualifying sustained windows and zero completed levels. Matched working lab-ticks were 0 of 3,276,246 in R49 and 0 of 3,668,618 in R56. Local integration and default adoption are held for lack of live exposure. The exact source is archived and there are no active Miniship cohorts in the session. The independent report confirmed the four paired outcomes and cleanup. The 15:50 IST cutoff verification remains scheduled. [Independent terminal report](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-56/c0-terminal-extension-filter/observer-terminal-summary.md) · [Main terminal review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-56/c0-terminal-extension-filter/main-terminal-review.json) · [Scoped closeout](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-56/c0-terminal-extension-filter/closeout-receipt.json)

## 2026-12-03 14:23 IST — archive closed Miniship experiment source

Archived 32 frozen cohort arms in local Git at their exact tested revisions. The history-only merge moved local main to `14c267cc` with the same source tree. Two unattached experiment branches were retired, and 29 remain attached to preserved worktrees. The protected `7152f26c` archive still resolves to its original revision. Round 56 remains active with two cleaned stalls and two active seeds. Lifecycle was limited to local Git history and tags. [Archive receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/source-archive-receipt.json)

## 2026-12-03 14:05 IST — close the Round 54 cable-capacity trial

All four Round 54 jobs stalled, cleaned and released admission. The verified filter withheld 205 automatic cable offers while retaining acknowledged repairs. Whole-menu wall time increased and three seeds stalled earlier. Red packs reached labs once in a matched window and once in treatment continuation. The matched arrival was on a seed with zero withholds. Both arms recorded 0 RU per game minute, zero sustained windows and zero completed levels. R54 had 0 working of 6,579,684 installed lab-ticks. Local integration and default adoption are held. The independent terminal report confirmed all four matched endpoints and the scoped cleanup. Round 56 is the remaining active cohort. [Independent terminal report](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-54/c6-existing-cable-capacity/observer-terminal.md) [Main terminal review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-54/c6-existing-cable-capacity/main-terminal-review.json) · [Scoped closeout](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-54/c6-existing-cable-capacity/closeout-receipt.json)

## 2026-12-03 13:42 IST — verify Round 52 scoped closeout

Round 52 closed with all four jobs stalled, cleaned and unreserved. Main rehashed all five distinct receipt pins and verified that the two reassigned ports belong to Round 54 and Round 56. Integration remains held after two matched red-pack arrivals, zero pack consumption or working lab-ticks, and seven matched source-verification faults. Controller A owns the remaining cohort cleanups. [Round 52 scoped closeout](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-52/c6-preserve-sole-logistic-loan-supplier/closeout-receipt.json)

## 2026-12-03 13:36 IST — verify all four Round 56 starts

Round 56 at `98407c14` started all four original C0 seeds before the 13:47 IST full-start limit. Main verified their exact R49 pairs and equal retained starter inventories, with 50/50 robots and zero grants. A read-only observer is assigned through terminal evidence and the independent 15:50 IST cutoff. Controller A owns cleanup. [Controller receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-56/c0-terminal-extension-filter/controller.json) · [Native opening comparison](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-56/c0-terminal-extension-filter/main-native-admission-1335.json)

## 2026-12-03 13:34 IST — close Round 52 terminal review and approve Round 56

Round 52’s final paired review verified alternate lenders and new native crafts in two seeds. Two treatments delivered red in matched windows and green in continuation. Neither arm consumed packs. Both recorded 0 RU per game minute, zero sustained windows and zero levels, with 0 working of 7,039,896 installed lab-ticks in R50 and 0 of 7,039,284 in R52. Seven matched source-verification faults and regressions in early material service leave the combination held. All four jobs reached terminal and the ledger shows cleanup and admission released. [Round 52 terminal review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-52/c6-preserve-sole-logistic-loan-supplier/main-terminal-review.json)

Round 56 at `98407c14` enables the existing terminal-extension-block filter as its only effective preset change on exact R49. The retained replay reproduced 2,091 choices and withheld 46 historical selections, including 26 unbuildable retries. Focused and fast tests passed. Controller A has the approved four-seed spec and all four must start by 13:47 IST. [Round 56 admission review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-56/c0-terminal-extension-filter/main-admission-review.json)

## 2026-12-03 13:24 IST — hold sulfur suppression and check the terminal extension filter

Round 55 replayed the exact R50 sulfur decision and preserved its 7.1694% choice probability. Chemical science explicitly needed sulfur, its construction project was active, and the decision-time transferable sulfur count was unavailable. The candidate is held at diagnosis. Round 56 will replay the existing terminal-extension-block filter as one C0 preset change after reading all four closed R49 controls. Three R49 seeds selected flagged extensions. Any admission requires the native replay and test gates before the full-start limit at 13:47 IST. Round 53’s independent terminal result exactly matched the four native pair records in Main’s review. [Round 55 hold](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-55/c6-satisfied-optional-sulfur/hold.json) · [Round 53 observer report](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-53/c0-waiting-mall-partial-holds/observer-terminal-summary.md) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 13:20 IST — close Round 53 and start the sulfur stock investigation

Round 53 cleanly closed all four jobs and removed waiting compact partial holds in the native evidence. Matched C2 held in 3/4 treatments and 1/4 controls. Three treatments stalled before their control’s full endpoint, and strict C6 was 0/4 in the matched windows. No treatment reached C6 in continuation. Working lab-ticks were 0 of 2,293,343 in control and 0 of 2,386,053 in treatment. Both arms recorded 0 RU per game minute, no sustained window and zero completed levels. Local integration and default adoption are held. Round 55 is checking an optional sulfur choice on the same closed R50 controls used for R52 and R54. The last full-budget start is 13:47 IST. [Round 53 terminal review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-53/c0-waiting-mall-partial-holds/main-terminal-review.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 13:09 IST — verify the four Round 54 openings

Round 54 at `a9932613` started all four disposable C6 jobs against the exact R50 control set shared with Round 52. Each opening verified the original tick-528350 save, identity-v1 70-to-72 migration, 21/50 robots, zero grants and full start budget. A read-only observer is assigned to compare native cable withholds and repair, readback costs and downstream production. Controller A owns cleanup at or before the fixed 15:50 IST cutoff. [Controller receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-54/c6-existing-cable-capacity/controller.json) · [Native openings](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-54/c6-existing-cable-capacity/main-native-admission-1309.json)

## 2026-12-03 13:05 IST — approve the Round 54 cable capacity trial

Round 54 at `a9932613` withholds the automatic six-machine cable choice only when a live readback supports the executor’s healthy provider path. The retained R50 replay removed six no-submission offers and kept both earlier repair selections. Dedicated red-science selection rose from 27.14% to 38.60% in five retained menus. The exact working count was unavailable, so the replay covered the consistent range of one to six. Main rechecked 44 focused tests. The worker fast gate passed 2,216 with three skips. Controller A has the approved four-seed spec on the same exact R50 controls as Round 52. All four must start by 13:47 IST, with the hard stop at 15:50 IST. Live readback overhead and downstream factory outcomes remain to measure. [Admission review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-54/c6-existing-cable-capacity/main-admission-review.json) · [Reproduced policy replay](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-54/c6-existing-cable-capacity/main-replay.json)

## 2026-12-03 12:53 IST — close Round 51 and start the cable-capacity investigation

Round 51 stalled and cleaned all four jobs. Seed 204105 verified storage-backed stone release and held strict C3 to terminal. Matched C3 rose from 0/4 to 1/4, C2 fell from 3/4 to 2/4, and C6a fell from 1/4 to 0/4. Working lab-ticks were 0 of 4,340,659 in control and 0 of 5,075,836 in treatment. Both arms recorded 0 RU per game minute, no qualifying sustained window, zero levels, and zero paid MP4 completions. Fixed six-machine gear was outside scope. The combination is held for local integration and default adoption. The Round 54 worker is verifying whether the automatic six-machine cable capacity choice can be suppressed when it would do no work, using the same exact four closed R50 controls as Round 52. [Round 51 terminal review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-51/c0-r47-storage-backed-starter-release/main-terminal-review.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 12:24 IST — verify the four Round 53 starts

Round 53 at `7cb58c0d` started all four disposable C0 seeds against the exact closed R49 controls. All four native openings verified 50 construction and 50 logistic robots, zero grants and full-budget starts. The read-only observer will compare physical allocations and downstream service with continuations separated. Controller A retains the immutable 15:50 IST cleanup cutoff. [Controller receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-53/c0-waiting-mall-partial-holds/controller.json) · [Native opening verification](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-53/c0-waiting-mall-partial-holds/main-native-admission-1223.json)

Round 51 seed 204105 verified its stone provider release at tick 565980 and earned strict C3 at 568583. The exact R47 control had 18 stone retirement selections and still lacked a release through the provisional paired cutoff. The other three Round 51 seeds stalled and cleaned before selecting stone retirement. No working labs or completed levels were observed in the paired windows. [Round 51 paired progress](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-51/c0-r47-storage-backed-starter-release/replacement-observation-20261203-122128.json)

## 2026-12-03 12:21 IST — approve the Round 53 material reservation trial

Round 53 at `7cb58c0d` releases physical partial holds from ordinary unfunded, undispatched compact mall claims. Its exact R49 replay reproduced the original holdings and released 108 units at seed 204110 decision 478. Main replayed the two native lab-reconciliation refusals at decisions 407 and 434 and cleared their requester-chest shortage under both retained stock censuses. Both still lacked one lab. The focused gate passed 361 with one skip, the Main recheck passed 42 with one skip, and the fast gate passed 2,214 with three skips. Controller A has the four-seed original C0 spec and exact R49 binding for disposable admission by 13:47 IST with the 15:50 IST cutoff. The worker will measure whether the new allocation leads to funded native work. The recorded Codex fallback also replaced the Round 51 observer after its Claude quota failure. [Round 53 admission review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-53/c0-waiting-mall-partial-holds/main-admission-review.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 12:04 IST — verify Round 52 openings and resume Round 53

Round 52 at `6da1589f` is running all four exact R50 pairs. Main required a peer provider in the same logistic network or enough allocatable stock in the requester’s network for the remaining batch. The retained replay chose the engine-unit lender instead of the gear lender under both provider-sharing reconstructions. Main passed 15 focused tests and the fast gate passed 2,217 with two skips. All four native openings verified the tick-528350 original save, identity-v1 70-to-72 mod migration, 21/50 robots, zero grants and the full start budget. The opening windows recorded 0 working of 81,636 installed lab-ticks, 0 RU per game minute, no sustained window and zero levels. Controller A owns cleanup at or before 15:50 IST. The recorded Codex fallback replaced the Round 52 observer and the Round 53 single-factor implementation after Claude reported a 15:10 IST quota reset. [Round 52 admission review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-52/c6-preserve-sole-logistic-loan-supplier/main-admission-review.json) · [Native openings](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-52/c6-preserve-sole-logistic-loan-supplier/main-native-admission-1202.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

Round 49 closed all four jobs and released their scoped resources. The AC latch fired in three seeds and strict C6 held in 3/4 matched treatments versus 2/4 controls. Iron remained capped and seed 204105 missed matched C2 and recorded 15 matched starter-deconstruction faults. Both arms recorded 0 RU per game minute, no qualifying sustained window, zero completed levels and zero paid MP4. Working lab-ticks were 0 of 3,817,544 in control and 0 of 4,559,191 in treatment. Fixed six-machine gear was outside the R49 observer’s scope. Integration and default adoption are held. The immutable R49 binding serves the Round 53 investigation. [Round 49 terminal review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-49/c0-r45-ac-loan-unlocks-slots/main-terminal-review.json)

Round 51 had two stalled and cleaned treatments and two running at 12:00 IST. Copper teardown included and released the provider in all four seeds. Two iron providers released. No seed had yet selected the stone retirement under test. [Round 51 paired progress](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-51/c0-r47-storage-backed-starter-release/main-progress-1200.json)

## 2026-12-03 11:43 IST — close Round 50 and isolate the loan-supplier failure

All four R50 jobs stalled and cleaned. The treatment recorded 16 matched red packs versus 92 in R48. The target seed borrowed its gear supplier for assembling machines, counted six prerequisite crafts, then recorded 21 empty gear deliveries and zero assembling-machine crafts. It never got a publication offer. Both matched arms recorded 0 RU per game minute, no qualifying sustained window and zero levels. Working lab-ticks were 0 of 6,272,496 in control and 0 of 6,277,890 in treatment. Integration is held. Round 52 is checking one change to preserve the sole reachable ingredient supplier on the four exact closed R50 controls. [Terminal review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-50/c6-publication-provider-funding/main-terminal-review.json)

## 2026-12-03 11:31 IST — verify the Round 51 admissions

All four Round 51 treatments are running on the exact closed R47 same-seed controls. All four native openings verified the original 50 construction and 50 logistic bots with zero grants. The admission retry succeeded after the controller provider quota reset. The hard cutoff is 15:50 IST. The observer will track storage proof, verified teardown and release, paid steel and downstream outcomes. [Four native openings](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-51/c0-r47-storage-backed-starter-release/main-native-admission-1131.json) · [Controller admission](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-51/c0-r47-storage-backed-starter-release/controller.json)

## 2026-12-03 11:19 IST — approve the storage-backed starter trial

Round 51 at `668614d8` applies the exact Round 29 storage-backed starter retirement change to the closed Round 47 parent. All four Round 47 controls ended with owned stone providers still stocked and the machinery absent. The replay verified a single bot order and ordinary release when storage was supplied, and a typed wait when storage or network coverage was insufficient. Native free storage remained unrecorded. The focused gate passed 220 tests, Main rechecked 62 and the fast gate passed 2,215 with two skips. Main verified the exact closed control binding from Controller A’s scoped closeout and sent the approval to Controller A. The fresh disposable trial awaits admission. [Admission review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-51/c0-r47-storage-backed-starter-release/main-admission-review.json)

## 2026-12-03 11:09 IST — close Round 47 and prepare the stone-retirement successor

Round 47 stalled and cleaned all four jobs. Matched C2 went from 1/4 to 3/4 and the steel retirement footprint waits went from 21 to zero. Seed 204110 demonstrated the paid reconciliation path. The two additional matched C2 holds used the ordinary steel path, and seed 204110 commissioned steel earlier in control. C3 and C6 remained zero. Working lab-ticks were 0 of 2,596,950 in control and 0 of 2,947,970 in treatment. Neither arm recorded a qualifying sustained research window or a completed level. Integration and default adoption are held. Round 51 is testing only the R29 storage-backed starter retirement on the same four closed R47 controls. [Terminal review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-47/c0-reconcile-completed-iron-teardown/main-terminal-review.json)

## 2026-12-03 10:35 IST — verify all four Round 50 openings

Four Round 50 treatments are running on Miniship against the exact closed Round 48 controls. All four native openings verified the original tick-528350 save, identity-v1 70-to-72 mod migration, 21 construction and 50 logistic bots and zero grants. A read-only observer is assigned through terminal cleanup and the fixed 15:50 IST cutoff. These opening windows recorded 0 research units per game minute, no sustained window, 0 working of 49,866 installed lab-ticks, and zero research levels. [Native opening](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-50/c6-publication-provider-funding/main-native-admission-1034.json) · [Controller admission](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-50/c6-publication-provider-funding/controller.json)

## 2026-12-03 10:32 IST — approve Round 50 on the closed Round 48 controls

Round 50 at `f42c37b5` changes only how existing mall loans select prerequisite recipes. The R48 provider-chest loan counted steel chests outside transferable stock and never crafted. Main reproduced the original configuration and validated the candidate configuration requests using reconstructed pre-loan stock and the next retained refusal stock. Those inputs produced steel-chest and electronic-circuit prerequisite steps respectively. The exact pre-loan census is unavailable. The focused gate passed 202 tests, Main rechecked nine and the fast gate passed 2,217 with two skips. Controller A has the four-seed spec, the exact R48 control binding and the original C6 save and migration pins. The hard cutoff is 15:50 IST. [Admission review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-50/c6-publication-provider-funding/main-admission-review.json)

## 2026-12-03 10:25 IST — verify the first guarded paid steel placement

Round 47 seed 204110 verified completed iron teardown at tick 330272 and recorded the ordinary district release. The same steel invocation paid for eight ghosts at tick 330355, and the site reported producing at tick 331700. Its exact control used ordinary steel placement and reported producing at tick 301279. Two other treatment seeds acknowledged and commissioned steel within the compared windows without using the new release path. The provisional windows recorded 0 working of 1,408,232 installed lab-ticks in treatment, no qualifying sustained research window and zero levels. All four treatment worlds continue. [Four-pair native checkpoint](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-47/c0-reconcile-completed-iron-teardown/main-progress-1024.json)

## 2026-12-03 10:22 IST — close the saturated-iron preference comparison

Round 46 stalled and cleaned all four treatments. Both arms retained the paid pole-preserving iron cutover. One matched full/flat menu lowered iron to 3.00% from a reconstructed 4.93% and the selected chemical-science operation obtained a coverage-bridge acknowledgement. The exact matched pairs recorded no lab pack arrivals or completed levels, 0 observed RU per game minute and no sustained window. Working lab-ticks were 0 of 6,472,224 in control and 0 of 6,481,722 in treatment. Integration is held for lack of matched downstream gains. [Terminal review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-46/c6-saturated-iron-growth-preference/main-terminal-review.json)

## 2026-12-03 10:21 IST — approve Round 49 and review Round 48 delivery

Round 49 is approved at `f0b26fdb` on four exact closed Round 45 seeds. Seed 204103 verified paid advanced-circuit delivery and four fully reserved electric-furnace requests refused at the 8/8 mall cap. The variant enables only the existing advanced-circuit delivery slot unlock. Paid placement and furnace output remain to be observed. Sulfur's separate chemical capability prerequisite remains in force. The focused gate passed 69 tests. The fast gate passed 2,215 with two skips. Controller A owns Miniship admission. [Admission review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-49/c0-r45-ac-loan-unlocks-slots/main-admission-review.json)

All four Round 48 treatments stalled and cleaned. Seed 101810 had 26 publication selections by its matched cutoff, all refused. In treatment continuation, the lab census reached 24 red packs and a successful publication receipt followed. Both matched arms had 0 observed research units per game minute, no sustained window and zero completed levels. Working lab-ticks were 0 of 6,321,936 in control and 0 of 6,326,424 in treatment. Local integration and default adoption are held. The closed R48 binding is ready for Round 50. [Terminal review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-48/c6-r30-paid-pack-publication/main-terminal-review.json) · [Four completed controls](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-48/c6-r30-paid-pack-publication/terminal-control-binding.json)

## 2026-12-03 10:15 IST — retain the Round 45 finite module consumer as an opt-in variant

All four Round 45 treatments stalled and cleaned. The local opt-in variant at `aa84a154` retains the exact tested setting on the shared-lines variant. Paid one-module crafts with restored lender recipes produced strict C6 in 2/4 matched treatments versus 0/4 controls. Matched C2 fell from 4/4 to 3/4, with seed 204109 stopping one drill short at compact-steel preflight. Its control earned strict C6 in continuation. Seed 204105 produced 56 green packs and had 12 in labs at terminal. Both arms observed 0 RU per game minute, zero qualifying sustained windows and zero levels. Working lab-ticks were 0 of 4,577,051 in control and 0 of 3,462,282 in treatment. The fast gate passed 2,215 tests with 2 skips. Default adoption remains held. [Integration review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-45/c0-r29-finite-ac-consumer/main-terminal-integration-review.json) · [Exact terminal control](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-45/c0-r29-finite-ac-consumer/terminal-control-binding.json)

Round 49 is checking whether a retained R45 advanced-circuit delivery can unlock a legal bootstrap-mall action. Round 50 is tracing the paid provider-chest decision on R48 to distinguish a real shortage from a mistaken reservation. Both are one-factor Opus 5.5 high normal worktrees. The Round 48 control binding follows scoped terminal cleanup. [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json) · [Current ledgers](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-ledger-review-1014.json)

## 2026-12-03 09:59 IST — verify the first paid module witnesses

Round 45 seeds 204103 and 204105 each counted one module and five advanced circuits used in their provisional paired windows. Both held strict C6, compared with zero matched controls. Both lenders returned to standing inserter configuration. Renewed inserter production was observed in the matched 204105 window and later 204103 continuation. Ingredient-transfer telemetry remains force-scoped. Round 45 has one cleaned stall and three active seeds. Its provisional treatment windows recorded 0 of 3,290,028 installed lab-ticks working, no qualifying sustained rate and no level completed. [Native module witnesses](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-45/c0-r29-finite-ac-consumer/observer-module-witnesses.md) · [Paired snapshot](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-45/c0-r29-finite-ac-consumer/main-paired-checkpoint-0955.json)

Round 46 has two cleaned paired stalls. Both retained the paid cutover and showed zero full-flat saturation triggers by their matched endpoints. Their 3,011,994 treatment installed lab-ticks recorded zero working ticks, zero research and zero levels. Two seeds continue. Round 47 and Round 48 remain under native observation. [Round 46 matched snapshot](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-46/c6-saturated-iron-growth-preference/observer-main-paired-checkpoint-0958.json) · [Current ledgers](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-ledger-review-0959.json)

## 2026-12-03 09:52 IST — verify the four Round 47 admissions

All four Round 47 treatments are running on Miniship against the closed same-seed Round 40 endpoints. The original C0 save, pinned mods and frozen deadline verified. A read-only observer is assigned to confirm the native 50/50, zero-grant openings and track fresh target absence, exact release and paid steel commissioning through the four matched endpoints and their continuations. [Controller admission](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-47/c0-reconcile-completed-iron-teardown/controller.json) · [Native observer handoff](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-47/c0-reconcile-completed-iron-teardown/observer-handoff.json) · [Ledger review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-ledger-review-0952.json)

## 2026-12-03 09:49 IST — approve Round 47 on the closed Round 40 controls

All four Round 40 jobs stalled and cleaned up. Two seeds verified all teardown targets physically absent while the district still held the footprint. Seed 204103 recorded 11 affordable waits through its matched endpoint. Seed 204109 recorded 10 later waits. Both exposed seeds ended without a paid steel layout after release. Round 40 standalone integration stays held. Its matched windows recorded 0 of 1,802,350 installed treatment lab-ticks working, zero observed research units per game minute, no sustained window and zero levels completed. [Round 40 review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-40/c0-pending-starter-teardown-footprint/main-terminal-review.json) · [Exact terminal control](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-40/c0-pending-starter-teardown-footprint/terminal-control-binding.json)

Round 47 at `e41f570b` is approved for a four-seed disposable trial on the exact closed Round 40 parent. The focused gate passed 87 tests and the fast gate passed 2,215 with two skips. Replays verified a fresh exact absence observation reaches ordinary release and the existing paid steel submission boundary. Controller A has the reviewed spec and owns admission. Full-budget starts remain due by 13:47 IST and the hard cutoff stays 15:50 IST. [Round 47 admission review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-47/c0-reconcile-completed-iron-teardown/main-admission-review.json)

## 2026-12-03 09:23 IST — observe Round 48 and review two terminal campaigns

All four Round 48 treatments started against the exact closed Round 30 controls with the original C6 source, 21/50 starter robots and zero grants. The early paired samples showed zero pack production, delivery or consumption. The original worker published the four-row observation and registered 09:40 IST and 15:50 IST read-only wakes. [Round 48 observation](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-48/c6-r30-paid-pack-publication/observer-progress.md) · [Controller admission](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-48/c6-r30-paid-pack-publication/controller.json)

Round 11 completed and cleaned all four wall-only treatments. Each stalled below the historical tick cap. The wiring verified on all four, but there was no native post-cap exposure. Round 42 completed and cleaned all four treatments, with zero matched sibling-resume exposures. Both local integrations remain held. They recorded 0 observed research units per game minute, no qualifying sustained window and zero levels completed. Working lab-ticks were 0 of 1,954,012 in Round 11 and 0 of 4,889,556 in Round 42. Round 47 continues to await the last exact Round 40 control. [Round 11 terminal review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-11/wall-bounded-no-tick-cap/main-terminal-review.json) · [Round 42 terminal review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-42/c6-advanced-circuit-sibling-resume/main-terminal-review.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 09:18 IST — approve paid pack publication on the closed Round 30 parent

Round 48 at `e950519a` adds the existing guarded publication capability to the exact Round 30 preset. The replay reproduced 1,328 recorded decision distributions and added 164 publication offers across two seeds. Both first same-draw publication choices had all passive-provider chests reserved. The native trial will measure whether ordinary funding, placement and pack delivery proceed. The focused gate passed 38 tests, and the fast gate passed 2,216 with three skips. Controller A has the approved four-seed specification and the exact closed R30 binding. [Round 48 admission review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-48/c6-r30-paid-pack-publication/main-admission-review.json) · [Round 30 control](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-30/c6-blocker-backoff-policy/terminal-control-binding.json)

Controller A verified cleanup of all four treatments in each of Rounds 30, 32 and 39. Round 11 has three cleaned stalls and one running seed. None has reached the removed cap. Its next read-only check is 09:35 IST. The hard cutoff stays 15:50 IST. [Round 32 closeout](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-32/c6-stalled-pack-menu/closeout-receipt.json) · [Round 39 closeout](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-39/c0-installed-furnace-dispatch-readback/closeout-receipt.json) · [Round 11 checkpoint](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-11/wall-bounded-no-tick-cap/observation-replacement-091512.json) · [Current ledgers](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-ledger-review-0918.json)

## 2026-12-03 09:12 IST — review Round 32 and verify early C6 iron service

All four Round 32 treatments stalled and cleaned. Their 92 verified alternate menus yielded five choices and four native feedstock acknowledgements. The ordinary red row in seed 101031 produced 20 packs by its paired cutoff. Alternate-row production remained unverified, and matched labs recorded 0 of 5,438,820 treatment lab-ticks working, 0 observed research units per game minute, no sustained window and zero levels completed. Integration is held. [Round 32 terminal review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-32/c6-stalled-pack-menu/main-terminal-review.json)

All four Round 46 treatments completed the early paid cutover and retained the generating pole. The preference trigger remains unexposed at the current provisional matched ticks. The control binding labels the seed 101030 pole sample at tick 537952. Its native cutover acknowledgement is tick 538040. Round 47 still awaits the last Round 40 control. Round 42 has three cleaned terminal pairs with zero matched exposures of the sibling-resume factor. [Round 46 progress](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-46/c6-saturated-iron-growth-preference/observer-progress-20261203-0908.md) · [Round 40 progress](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-40/c0-pending-starter-teardown-footprint/native-progress.md) · [Ledgers](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-ledger-review-0912.json)

## 2026-12-03 09:08 IST — admit Round 46 and review the two terminal comparisons

Round 46 started all four C6 treatments on exact closed Round 37, with pinned save, mods and copper probe environment. A native observer is assigned. Round 45 verified all four original C0 starts against closed Round 29, including the full starter kit and 50/50 bots with zero grants. Both arms have the same departures from the reference starter template. Its next read-only observation is 09:55 IST. [Round 46 controller](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-46/c6-saturated-iron-growth-preference/controller.json) · [Round 45 progress](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-45/c0-r29-finite-ac-consumer/observer-progress.md)

Round 30 reduced the matched repeat extension count from 403 to 31 and produced 52 additional red packs in seed 101810. No packs reached labs. Matched C6a held in 2/4 treatments and 3/4 controls. Round 39 recorded zero guarded retirements, including continuation. Its seed 204110 produced 18 purple packs through ordinary paid routing and had 12 in labs at terminal. Both cohorts recorded zero observed research units per game minute, qualifying sustained windows and levels completed. Working lab-ticks were 0 of 6,948,300 for Round 30 and 0 of 7,288,981 for Round 39. Both local integrations are held. [Round 30 review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-30/c6-blocker-backoff-policy/main-terminal-review.json) · [Round 39 review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-39/c0-installed-furnace-dispatch-readback/main-terminal-review.json)

Round 48 is replaying existing paid pack publication at the verified red outlet on the exact Round 30 parent. It remains pre-admission. Round 47 awaits the final scoped-clean Round 40 control. The full-budget start limit is 13:47 IST and all active freezes retain their cutoffs. [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json) · [Round 47 review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-47/c0-reconcile-completed-iron-teardown/main-pre-admission-review.json)

## 2026-12-03 09:02 IST — integrate the paid iron cutover locally

All four Round 37 treatments kept the same 10 MW generating pole through a paid cutover. Their six added furnaces produced 6,595–14,978 crafts per seed in the measured matched windows, at 143.9–201.6 crafts per game minute. All four jobs cleaned up. Both arms recorded zero research units, zero qualifying sustained windows and zero levels completed. Working lab-ticks were 0 of 6,149,502 in control and 0 of 6,130,020 in treatment. The local opt-in integration at `aa78f009` passed 32 focused tests and 2,215 fast tests with two skips. The default adoption gate is held. A fresh disposable freeze is required for a trial on the integration branch. [Terminal integration review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-37/c6-pole-preserving-iron-cutover/main-terminal-review.json) · [Scoped cleanup](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-37/c6-pole-preserving-iron-cutover/closeout-receipt.json)

Round 45's four finite-module worlds are running against the exact closed Round 29 control and have a read-only observer assigned. Round 46 is approved for a disposable trial against the four closed Round 37 controls after a repeatable saturation preference replay. Round 47 at `e41f570b` is held while the last exact Round 40 control is active. Round 31 closed with zero menu exposure and held integration. The 13:47 IST full-start limit and 15:50 IST cutoff remain binding. [Round 45 handoff](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-45/c0-r29-finite-ac-consumer/observer-handoff.json) · [Round 46 review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-46/c6-saturated-iron-growth-preference/main-admission-review.json) · [Round 47 hold](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-47/c0-reconcile-completed-iron-teardown/main-pre-admission-review.json) · [Round 31 closeout](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-31/c6-incremental-paid-lab-feed/main-terminal-review.json) · [Ledgers](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-ledger-review-0902.json)

## 2026-12-03 08:49 IST — trace the verified teardown release behind Round 40

Round 40 seed 204103 showed its targets absent by tick 311151, then 11 affordable steel attempts deferred on the still-retiring ownership record. Round 47 is replaying the normal release step after exact native verification. Its proposed control is the four original Round 40 treatments, once terminal cleanup is complete. [Round 40 native evidence](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-40/c0-pending-starter-teardown-footprint/native-provenance-0840.json) · [Ledger review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-ledger-review-0849.json)

Round 42 seed 101030 stalled and cleaned up at its earlier paired tick 648775. The treatment did not exercise the sibling-group resume factor in that matched window. It recorded 0 of 716,070 installed lab-ticks working, zero levels completed and no qualifying sustained rate. Three seeds continue. [Round 42 observation](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-42/c6-advanced-circuit-sibling-resume/treatment-observation-latest.json)

## 2026-12-03 08:47 IST — start two successor replays with available Miniship capacity

Controller A reported 16 active slots against a target of 27 and no queued jobs at 08:45 IST. Round 45 tests the finite productivity-module consumer as one existing setting against the exact closed Round 29 control. Round 46 tests one soft iron-growth preference against Round 37 once all four control slots have cleaned up. Round 42 verified all four native starts. Admission remains subject to the 04:58 rule, the 13:47 IST latest full-budget start and the 15:50 IST hard cutoff. [Round 29 terminal pairs](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-29/revert-starter-drain/main-terminal-matched-0810.json) · [Round 37 observation](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-37/c6-pole-preserving-iron-cutover/native-progress.json) · [Round 42 observation](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-42/c6-advanced-circuit-sibling-resume/treatment-observation-latest.json) · [Capacity and ledgers](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-ledger-review-0847.json)

## 2026-12-03 08:42 IST — hold the undispatched dedicated gear packet

Round 44 verified five exact C6 readback refusals at the pre-submit guard for seed 101810. The saved one-machine gear packet had its bill reserved and zero submissions. Two separately acknowledged copper plans intersected its footprint. The retained survey omits per-action placement state, native direction and ownership, so the saved packet cannot safely be acknowledged, retried or released on this evidence. Seed 101031 acknowledged all 97 actions of the identical plan in its own world. The baseline passed 37 focused cases. Four treatments stay unstarted, with no candidate revision. [Round 44 hold](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-44/c6-dedicated-gear-packet-readback/hold.md) · [Audit receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-44/c6-dedicated-gear-packet-readback/audit-receipt.json)

## 2026-12-03 08:35 IST — verify first C6 backoff production and trace gear-row recovery

Round 30 seed 101810 produced 52 red packs by the terminal matched cutoff at tick 771745. The paired control produced zero. No treatment lab arrival, consumption or research was observed for that seed. Round 31 produced 36 red packs in one ongoing treatment checkpoint, with zero publication offers in all four observed windows. Round 32 recorded five alternate picks across 93 verified menus and four clean paid placement acknowledgements. Three Round 32 treatments and two Round 37 treatments are terminal. Across the latest 16 C6 samples, research averaged 0 units per game minute, 0 of 22,838,364 installed lab-ticks worked, no sustained window qualified and zero levels completed. Running treatment samples are provisional. [C6 checkpoint](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-c6-treatment-checkpoint-0835.json)

Round 44 is tracing five exact gear-row readback refusals on the closed C6 control, starting at seed 101810 decision 213. A separate worktree will verify whether acknowledgement and ownership can be recovered without duplicate dispatch. This track uses the recorded Codex fallback during the Opus rate limit. [Retained decisions](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-44/c6-dedicated-gear-packet-readback/main-native-trigger-review.json) · [Ledger review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-ledger-review-0835.json)

## 2026-12-03 08:32 IST — hold the dedicated steel source power alternative

Round 43 reproduced eight zero-submission refusals on the frozen C6 control. The affected load is the dedicated steel source's input inserter on the engine-unit chain. All 49 medium-pole sites were blocked. The retained blockers also rule out small and big pole terminals. Substation geometry could cover the load, but the retained census cannot establish a legal 2×2 footprint and funded reachability. Four treatments stay held, with no candidate revision. The exact-control baseline passed 66 focused cases and 2,218 fast cases with two skips. [Round 43 hold](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-43/c6-chemical-line-protected-power/hold.md)

Rounds 40 and 42 each have three verified starts in their latest native observations. Round 40 has reached verified owned iron in seed 204103 and has yet to record a footprint guard wait. [Round 40 observation](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-40/c0-pending-starter-teardown-footprint/native-observation-0825.json) · [Round 42 observation](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-42/c6-advanced-circuit-sibling-resume/treatment-observation-latest.json)

## 2026-12-03 08:25 IST — close two C0 comparisons and verify the first paired C6 iron result

Rounds 33 and 38 both stalled and cleaned up all four treatments. Round 33 recorded 13 preference exposures in two matched seeds with no strict C3 or C6 gain. Round 38 recorded no funded purple half and retained strict C6 at 1/4 in both arms. Matched strict C6a fell from 1/4 to 0/4. Both integrations are held. Controller A verified both scoped closeouts and clean listener ownership. [Round 33 terminal comparison](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-33/c0-scoped-stall-intervention/main-terminal-matched-0822.json) · [Round 38 terminal comparison](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-38/c0-purple-mall-allocation/main-terminal-matched-0822.json) · [Round 33 cleanup](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-33/c0-scoped-stall-intervention/closeout-receipt.json) · [Round 38 cleanup](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-38/c0-purple-mall-allocation/closeout-receipt.json)

Round 37 now has verified cutovers on all four treatment seeds. Its first terminal pair, seed 101810, retained the original generating pole and made 9,222 crafts in the six added furnaces through an aligned positive window at 196.6 crafts per game minute. The control showed no cutover by tick 721851. Three treatment pairs are still provisional. Across the mixed matched and current treatment windows, 0 of 4,741,416 installed lab-ticks worked, no sustained research rate qualified and zero levels completed. [Round 37 native comparison](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-37/c6-pole-preserving-iron-cutover/main-first-terminal-pair-0824.json)

Round 42 has its first verified native start. Round 43 is replaying eight refusals on the exact C6 control where chemical-science commissioning found all 49 surveyed medium-pole anchor tiles blocked. The new track will qualify a legal paid service approach or record a hold. [Round 42 observation](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-42/c6-advanced-circuit-sibling-resume/treatment-observation-latest.json) · [Round 43 native witnesses](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-43/c6-chemical-line-protected-power/main-native-trigger-review.json) · [Ledger review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-ledger-review-0825.json)

## 2026-12-03 08:18 IST — verify Round 42 freeze and Round 35 cleanup

Round 42 is frozen at `70144700` and has four queued treatment seeds. The existing worktree observer verified all four rows against the immutable shared C6 control. The original save, pinned mods, probe environment and 15:50 IST cutoff apply. Round 35's scoped closeout verified all four stalls, cleanup and no surviving cohort processes or listeners. Its local integration hold remains. [Round 42 observer handoff](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-42/c6-advanced-circuit-sibling-resume/observer-handoff.json) · [Round 35 closeout receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-35/c0-paid-sulfur-after-c6/closeout-receipt.json) · [Ledger review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-ledger-review-0818.json)

## 2026-12-03 08:15 IST — verify the first Round 11 wall-only start

Seed 204103 started at 08:12:40 IST. The other three seeds remained queued at the first check. The job, attempt and live runner argv confirm 7,200 wall seconds and the 15:50 IST deadline, with no game-tick cap. The first sample records 14,734 elapsed game ticks and zero ticks beyond +720,000. At provisional paired tick 253262, both arms held C0, recorded no typed or untyped operation faults, had no qualifying sustained research rate, and recorded zero lab time and zero completed levels. Next read-only observation at 08:35 IST. [First native snapshot](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-11/wall-bounded-no-tick-cap/observation-replacement-081510.json)

## 2026-12-03 08:14 IST — approve the C6 paired-mall resume trial

Round 42 is committed at `70144700` on the exact shared C6 control parent. Acknowledged sibling setup added the engine-unit group on the same requester at seed 101030 decision 136. The reviewed guard reaches ordinary bring-up and still refuses the known 14-pole funding shortfall with zero submissions. Malformed recorded groups remain held. Both native replays reproduced, and Main passed 23 focused tests and 2,216 fast tests with two skips. Controller A has the four-seed spec, original save and mod pins, and the 15:50 IST cutoff. Native commissioning and delivery remain to be measured. [Round 42 admission review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-42/c6-advanced-circuit-sibling-resume/main-admission-review.json)

## 2026-12-03 08:14 IST — verify Round 29 cleanup and close Round 35 observation

Round 29's scoped receipt verified all four cleanup outcomes and no surviving processes. Round 11 released through its existing guard with one seed running. Round 35 ended in four stalls and cleaned all four worlds. Seed 204110 verified powered petroleum and three paid sulfur packets inside the final matched window. No linked sulfur provider stock or chemical packs were observed in those matched treatment samples. The baseline's sulfur and chemical science appeared after the pair cutoff. Integration is held. Both arms had no qualifying sustained research rate and zero levels. Working lab time was 0 of 3,324,677 in control and 0 of 2,685,086 in treatment. [Round 29 cleanup](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-29/revert-starter-drain/closeout-receipt.json) · [Round 35 final paired observation](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-35/c0-paid-sulfur-after-c6/main-terminal-matched-0813.json)

The latest C6 checkpoints cover 14 treatment seeds. They record 0 of 9,883,896 installed lab-ticks working, no qualifying sustained research window, and zero completed levels. Round 32 had 63 verified alternate menus and three alternate selections in the latest checkpoint. [C6 observations](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-c6-treatment-checkpoint-0814.json)

## 2026-12-03 08:12 IST — integrate the Round 29 starter recovery locally

All four Round 29 treatments stalled and cleaned up. The integration branch fast-forwarded to `c75599d3` on the exact tested parent. Three matched seeds held strict C3 after stocked providers were ordered with their starter machinery and later verified absent. No paired control held C3. Matched C2 improved from 2/4 to 3/4, C6a held at 1/4, and C6 remained 0/4 on both arms. Seed 204109 first commissioned 10,629 ticks later and missed the control's brief C1 hold. Its strict C3 and C6 came after the paired cutoff. Neither arm recorded a sustained research rate or completed a level. Working lab-ticks were 0 of 2,744,025 in control and 0 of 3,235,587 in treatment. All 19 focused integration tests passed. The existing default adoption gate remains held. Controller A owns scoped closeout and the existing Round 11 release. [Integration review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-29/revert-starter-drain/main-terminal-integration-review.json) · [Terminal pairs](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-29/revert-starter-drain/main-terminal-matched-0810.json)

## 2026-12-03 08:00 IST — trace 117 C6 paired-mall resume refusals

Closed C6 control seed 101030 refused the same advanced-circuit cell resume in 69 advanced-circuit and 48 sulfur decisions between ticks 643880 and 1051663. Round 42 is tracing retained requester identities, configuration groups, and the native acknowledgement. It will test the single sibling-group resume change only if this is the same mechanism that Round 34 reproduced offline. That C0 trial had zero native exposure. [Native witnesses](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-42/c6-advanced-circuit-sibling-resume/main-native-trigger-review.json)

Round 39 now has two terminal cleaned seeds. Seed 204105 held strict C6 at its matched tick, compared with C6 not held in the control at that tick. It installed and configured a paid furnace cell. Native positive furnace craft, purple delivery and guarded claim retirement remain unverified. The additional C6 result does not establish that the guarded pipe-transfer factor fired. The Round 40 controller handoff duplicate digest is corrected. Round 11 remains queued behind the final Round 29 slot, with its next observation at 08:15 IST. [Round 39 native observation](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-39/c0-installed-furnace-dispatch-readback/native-observation-0757.json) · [Round 40 controller handoff](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-40/c0-pending-starter-teardown-footprint/controller.json) · [Current ledgers](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-ledger-review-0800.json)

## 2026-12-03 07:58 IST — verify the first three C6 iron cutovers

Rounds 30, 31, 32 and 37 account for 12 running and four queued treatments at the observer checkpoint. Round 37 verified three paid cutovers that retained original medium-pole unit 5339 on grid 1 at 10 MW. The six added furnaces recorded 213–225 crafts per game minute across the longest observed positive-counter windows. Direct ore-route counters remain unavailable. The treatment observations are provisional and have no qualifying sustained research rate, 0 of 3,678,876 installed lab-ticks working, and zero completed levels. Round 32's first selected green alternate refused copper-ore funding with zero submissions. Next C6 observation at 08:08 IST. [Native checkpoint](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-c6-treatment-checkpoint-0758.json)

Round 40 reported four queued slots and a duplicate closeout digest discrepancy in the Controller handoff. The frozen R10 binding matches the actual receipt. Controller A has the metadata correction request, and the next read-only observation is at 08:10 IST. [Round 40 progress](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-40/c0-pending-starter-teardown-footprint/native-progress.md)

## 2026-12-03 07:56 IST — review the four terminal Round 27 pairs

All four protected stone coverage treatments stalled and cleaned up. Powered dispatch and complete installation were verified in three matched pairs and all four complete runs. Two matched seeds showed provider inflow. Seed 204105 received at least 4,294 bricks in partial-census windows. Seed 204110 received at least 2,967 bricks in complete six-furnace windows and 1,400 in a separate partial window. Downstream consumer receipt remains unverified. One control held strict C6a at its matched cutoff and no treatment held it. Integration is held. Both arms recorded zero research units, qualifying sustained windows and completed levels, with 0 of 2,658,305 control and 0 of 3,327,801 treatment installed lab-ticks working. [Round 27 terminal review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-27/c0-owned-coverage-service-proof/main-terminal-review-0755.json) · [Controller cleanup receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-27/c0-owned-coverage-service-proof/closeout-receipt.json)

## 2026-12-03 07:55 IST — bind the C6 controls and hand off Round 40 observation

The shared C6 control receipt pins four cleaned native endpoints. Main matched all four terminal ticks, verified the controller's three journal digests and recorded the fourth from retained seed 101810 evidence. Rounds 30, 31, 32 and 37 use the common binding and have running treatments. Round 40 is frozen at `fce7d301` against the exact closed Round 10 control. Its four slots have a read-only observer and retain their 15:50 IST cutoff. [C6 terminal binding](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/prepared-handbacks-0500/c6-shared-control-720k-terminal-binding.json) · [Round 40 observer handoff](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-40/c0-pending-starter-teardown-footprint/observer-handoff.json) · [Ledger review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-ledger-review-0755.json)

Round 41 held four unstarted treatments. The retained replay reproduced the installed refinery pole refusal and showed that the initial network lookup preceded the placement survey. The original pole's unit and network at the later installed read remain unknown, so the archive cannot show an immediate refresh changing dispatch. A later Round 39 stone decision funded the ordinary four-pole bridge. [Round 41 handback](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-41/c0-fresh-refinery-power-anchor/hold.md)

## 2026-12-03 07:50 IST — approve Round 40 for a matched disposable trial

Round 40 is committed at `fce7d301` on `22fb8ce6`. The guard defers a paid compact steel plan that overlaps pending iron teardown until native release. Main reproduced both retained replays byte for byte and passed 48 focused tests. The worker passed 138 focused tests and 2,215 fast tests with two skips. Three historical paid conflicts reproduced. The exact current controls had one footprint overlap and zero exact-centre conflicts, so the trial will measure potential steel delay as well as teardown protection. Controller A has the four-seed specification using the closed Round 10 control and the existing 15:50 IST cutoff. [Admission review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-40/c0-pending-starter-teardown-footprint/main-admission-review.json)

## 2026-12-03 07:48 IST — close the shared C6 control and observe the treatments

All four shared C6 controls stalled and cleaned up. The unit is inactive with no remaining reservation. Main verified the exact `a180d5c8` freeze, original tick-528350 save, 70 source mod files, 72 pinned runtime mod files from the identity-v1 migration, 21/50 starting bots and zero grants. Seed 101030 made 56 red and 36 green packs. No pack reached a lab in the sampled native censuses and consumption was zero. Observed research was 0 units per game minute across all four seeds, with no qualifying sustained window, 0 of 8,666,154 estimated installed lab-ticks working, and zero completed levels. [Terminal native sample](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-shared-c6-terminal-0748.json)

Controller A has the request to publish one immutable terminal-control binding for Rounds 30, 31, 32 and 37. The ledger shows two running worlds each in Rounds 31, 32 and 37, with one additional Round 37 world preparing. Round 30 remains queued. A read-only observer covers all four seeds per treatment, retaining the earlier paired ticks and separate later outcomes. The 15:50 IST hard cutoff still applies to the frozen cohorts. [Ledger review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-ledger-review-0748.json)

Round 41 is replaying the installed refinery pole whose initial network read disagreed with the later placement check in C0 seed 204105. Round 40 continues testing protection of the pending iron starter teardown footprint. Both worktrees use the recorded Codex fallback during the Opus rate limit.

## 2026-12-03 07:39 IST — close Round 34 observation and verify stone provider inflow

Round 34 stalled and cleaned up in all four treatments. No matched run exercised the sibling-group resume fix, so local integration is held. Neither arm had a qualifying sustained research rate or completed a level. Working lab time was 0 of 1,397,153 installed ticks in control and 0 of 662,255 in treatment. Controller A verified zero reservations and zero surviving cohort processes or listeners. [Round 34 terminal observation](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-34/c0-paired-mall-yield/native-terminal.md) · [Round 34 closeout receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-34/c0-paired-mall-yield/closeout-receipt.json)

Round 29 holds strict C3 in all three terminal treatment pairs and in none of their controls. Seed 204109 remains active, with no C3 at its paired cutoff. Round 27 seed 204110 recorded at least 2,967 bricks reaching provider 6669 across two matched windows with all six furnaces accounted for. Downstream consumption remains unverified. Round 35 seed 204103 verified powered petroleum and recorded three paid sulfur placement receipts during its treatment-only continuation. [Round 29 paired results](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-29/revert-starter-drain/main-paired-observation-0734.json) · [Round 27 provider evidence](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-27/c0-owned-coverage-service-proof/progress-matched.json) · [Round 35 observation](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-35/c0-paid-sulfur-after-c6/native-progress.md)

Two shared C6 controls remain running. The latest four-seed sample shows 0 research units per game minute, no qualifying sustained window, 0 of 7,899,300 estimated installed lab-ticks working, and zero levels completed. The Opus rate limit interrupted Round 11 observation. The Codex replacement verified the four queued slots against their closed controls and set read-only checks for 07:55 and 15:50 IST. A separate Round 40 worktree is testing ownership of the pending iron teardown footprint before compact-steel placement. Its launch remains subject to review and Controller A admission. [C6 control observations](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-shared-c6-live-0735.json) · [Round 11 observer handoff](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-11/wall-bounded-no-tick-cap/observation-replacement-handoff.md) · [Ledger review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-ledger-review-0739.json)

## 2026-12-03 07:23 IST — verify early C3 gains and the second C6 control stop

Round 29 holds strict C3 in three of four treatments at the latest paired samples, compared with zero controls. Seed 204103 is the first terminal pair and retained the gain. The other three pairs are provisional. The native traces show stocked stone providers marked alongside remaining starter machinery, then verified absent. The treatment recorded 0 working of 2,750,269 installed lab-ticks, no qualifying sustained rate, and zero new levels. Round 27 seed 204105 now has a 2,410-brick lower bound at its owned provider across three non-overlapping matched intervals. The aligned furnace census remains partial and the downstream consumer is unverified. C6 seed 101031 stalled at tick 705354 and cleaned up. The other two live controls continue. There is no sampled research gain, working lab time, or new level across the shared controls. [Round 29 comparison](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-29/revert-starter-drain/main-paired-observation-0722.json) · [Stone provider windows](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-27/c0-owned-coverage-service-proof/main-matched-provider-readback-0722.json) · [C6 control samples](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-shared-c6-live-0722.json)

## 2026-12-03 07:11 IST — verify stone provider intake and the first C6 control stop

Round 27 seed 204105 showed a lower bound of 1,263 stone bricks reaching the exact owned provider over two contiguous matched windows. Two of six furnaces had aligned same-unit counters, and no downstream consumer receipt is verified. Shared C6 seed 101810 stalled at tick 771745 and cleaned up. The other three controls continue. Across their observed intervals, the four C6 controls recorded zero research units per game minute, no qualifying sustained window, zero new levels and 0 working of 5,613,960 estimated installed lab-ticks. Round 33's first two treatments stalled after exposing the guard preference. Its remaining two remain queued. [Stone provider observation](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-27/c0-owned-coverage-service-proof/main-matched-provider-readback-0710.json) · [C6 control observations](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-shared-c6-live-0710.json) · [Live ledgers](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-ledger-review-0710.json)

## 2026-12-03 07:00 IST — verify native stone dispatches and start Round 39 observation

Round 27 verified powered construction service before two matched stone refinery acknowledgements. Seed 204103 dispatched 97 placements and seed 204105 dispatched 158. Seed 204109 acknowledged 97 after its paired cutoff. The observer has yet to verify a matched downstream stone receiver window. Round 39 is frozen at `3506fd95` with one running world and three queued, and its four-slot observer is assigned. Round 38 has three running and one queued, with no purple allocation exposure yet and its next observation at 07:12 IST. [Stone proof review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-27/c0-owned-coverage-service-proof/main-native-dispatch-review-0659.json) · [Round 39 freeze](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-39/c0-installed-furnace-dispatch-readback/controller.json) · [Round 38 observation](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-38/c0-purple-mall-allocation/native-observer-20261203-065900.json)

## 2026-12-03 06:58 IST — approve guarded pipe transfer and attach Round 38 observer

Round 39 is committed at `3506fd95` and submitted for a four-seed trial against the closed restored-scale control. The native furnace slot was converted to standing pipe. The existing guard lets a fresh promotion record exact identity evidence before releasing the old furnace reservation. Main reproduced the replay and passed 33 focused tests. Round 38 has started two worlds, with a read-only observer assigned to all four slots. All four shared C6 controls are running and have recorded zero research units per game minute, no qualifying sustained rate, zero new levels and 0 working out of 4,320 installed lab observations. These are unpaired samples. [Round 39 review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-39/c0-installed-furnace-dispatch-readback/main-admission-review.json) · [Live C6 sample](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-shared-c6-live-0658.json) · [Live ledgers](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-ledger-review-0658.json)

## 2026-12-03 06:47 IST — trace electric-furnace readback and resample C6

Round 39 is inspecting the same installed electric-furnace slot named in 27 direct and 10 production-science prerequisite waits in closed Round 10 seed 204110. It verifies the intended recipe and paid owner before testing commissioning recovery. The three running C6 controls have recorded 52 iron expansion infrastructure refusals, zero research units per game minute, no qualifying sustained windows, and zero new levels. Their censuses contain 0 working out of 2,328 installed lab observations. Seed 101031 and all four Round 38 treatments remain queued. [Furnace trigger evidence](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-39/c0-installed-furnace-dispatch-readback/main-native-trigger-review.json) · [Provisional C6 sample](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-shared-c6-live-0647.json)

## 2026-12-03 06:45 IST — bind restored-scale controls to sulfur and mall trials

Controller A validated the four terminal restored-scale runs and bound that exact ledger to Rounds 35 and 38. Round 10 held strict C6 in 2/4 treatments at their own terminal ticks, with 1/4 at the earlier paired cutoffs. Round 35 has three worlds running and one queued. All four Round 38 slots are eligible and queued for capacity. Round 37 has four frozen slots behind the shared C6 control. [Controller receipt reconciliation](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-controller-confirmed-0645.json)

## 2026-12-03 06:43 IST — verify Round 37 and 38 freezes and C6 reloads

Round 37 is frozen at `3e53ab04` and its four slots wait for the shared C6 control to finish and clean up. Round 38 is frozen at `cb3504bc` and all four slots are queued for capacity using the closed restored-scale control. Three shared C6 worlds verified the original tick-528350 save, identity-v1 migration from 70 source to 72 runtime mod files, 21/50 bots, and zero grants. Seed 101031 is queued. The early C0 observation across rounds 33–35 recorded nine native starts with the original 50/50 kits and zero grants. [Frozen and live ledgers](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-ledger-review-0643.json) · [C6 reload observations](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-shared-c6-control-0642.json)

## 2026-12-03 06:41 IST — approve the funded pole-preserving cutover

Round 37 is committed at `3e53ab04` and submitted to Controller A behind the shared C6 control. Main verified 65 retained pole-only triggers across the four seeds, reproduced the opening payment replay and corrected acknowledgement recovery before the superseded belts are validated. A changed pole unit blocks ownership commit. The focused suite passed 38 tests and the fast gate passed 2,216 with two skips. Native ore service, site, payment and power are checked at dispatch. The Round 33–35 observer verified all nine started C0 worlds had 50/50 bots and zero grants. Its next read-only wake is 06:52 IST. [Round 37 admission review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-37/c6-pole-preserving-iron-cutover/main-admission-review.json) · [Observer wakes](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-35/c0-paid-sulfur-after-c6/native-observer-wakes.json)

## 2026-12-03 06:38 IST — close Round 10 and approve funded purple allocation

All four Round 10 treatments closed and cleaned up. Two stalled and two reached their native tick limit. At the earlier paired ticks, strict C6 was 1/4 treatments and 0/4 controls. Both arms earned zero research units, no qualifying sustained rate, and zero completed levels. Working lab time was 0 of 3,616,885 installed ticks in treatment and 0 of 2,721,510 in control. In its own continuation, seed 204105 made 15 production science packs and seed 204110 made two chemical packs. Neither seed consumed packs. The default adoption gate remains held. The restored-scale runs are the exact parent controls for Round 35 and Round 38. [Terminal review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-10/c0-restored-scale-variant/main-terminal-review.json) · [Treatment continuation](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-10/c0-restored-scale-variant/main-terminal-continuation.json)

Round 38 is committed at `cb3504bc` and sent to Controller A. In the retained decision, red science used the funded purple project’s exact half. The replay preserves that claim and confirms the ordinary build bill. The separate electric-furnace wait remains measurable in the trial. Round 33, 34 and 35 have native admissions and an observer. The shared C6 control has also started. [Round 38 review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-38/c0-purple-mall-allocation/main-admission-review.json) · [Cohort ledgers](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-ledger-review-0635.json)

## 2026-12-03 06:23 IST — verify sulfur freeze and record first chemical packs

Round 35 is frozen at `d93c1604` with four queued worlds. The freeze matches the exact Round 10 restored-scale control, whose two remaining worlds continue. Seed 204110 produced 418 red, 468 green, and two chemical packs after its matched cutoff. Seed 204105 produced 125 red and 167 green packs after its cutoff. Consumption and research remain zero. Matched strict C6 is 1/4 treatments and 0/4 controls. Round 38 investigates four paid production-science requests that could not allocate a compact mall cell. Round 37 continues on the separate C6 iron cutover. [Matched observation](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-10/c0-restored-scale-variant/main-matched-progress-0622.json) · [Continuation](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-10/c0-restored-scale-variant/main-treatment-continuation-0622.json) · [Sulfur freeze](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-35/c0-paid-sulfur-after-c6/controller.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 06:18 IST — approve verified petroleum for deferred sulfur

Round 35 is committed as `d93c1604` on the restored-scale `a2754586` parent. The candidate verifies charged petroleum from the exact powered refinery outlet before deferred sulfur construction. The retained d575 bill still refused one missing chemical plant and eight underground pipes. The parent later paid for all 294 placements and showed four sulfur in provider stock. Earlier dispatch is a native trial question. Main independently passed 31 focused tests and the fast gate with 2,215 passes and two skips. Controller A has the four-seed proposal behind the exact Round 10 terminal cleanup. [Admission review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-35/c0-paid-sulfur-after-c6/main-admission-review.json) · [Reviewed spec](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-35/c0-paid-sulfur-after-c6/treatment.reviewed.json)

## 2026-12-03 06:12 IST — close smaller iron tier and test a pole-preserving cutover

Round 36 held all four C6 treatments. Main reproduced all 172 retained refusals. The ordinary six-to-twelve-furnace layout avoids the poles that block the larger tier, but its cutover removes a district-owned medium pole on a generating grid. The saved iron reservation covers the refinery-only bill when credited to the exact owner at reload. Later affordability remains unknown. Round 37 tests a paid cutover that keeps the installed pole in service. [Round 36 terminal report](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-36/c6-smaller-iron-growth/terminal.md) · [Main replay](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-36/c6-smaller-iron-growth/main-replay.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 06:02 IST — reconcile the frozen queue and replace two workers

Round 34 is frozen at `5c742c21`, with four queued worlds. Its release follows Round 10 terminal cleanup. The shared C6 control also waits behind Round 10, and the three C6 treatments wait behind that shared control. The 06:00 Round 10 comparison has strict C6 in 1/4 treatments and 0/4 controls, with strict C3 and C7 at 0/4 in both arms. The treatments recorded 0 of 3,616,885 installed lab-ticks working. The controls recorded 0 of 2,721,510. Both arms have zero research units, no qualifying sustained rate, and zero levels completed. Two treatments are still running.

Opus 5.5 hit its rate limit on the paid sulfur (Round 35) and smaller iron growth footprint (Round 36) worktrees. GPT‑6.2 Sol High replacements have both tracks. Opus reported a 10:00 IST reset. Controller A retains the 13:47 IST latest full-budget start and 15:50 IST hard cutoff. [Matched observation](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-10/c0-restored-scale-variant/treatment-progress-0600.json) · [Ledger review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-ledger-review-0600.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 05:57 IST — approve owned paired requester resume

Round 34 is committed at `5c742c21`. Both archived seed-204106 resume checks pass when exact later sibling layout acknowledgements explain the added group. Unexplained changes still wait. The four exact Round 10 controls showed no such wait, and the historical C2 losses involved iron starter retirement. Controller A has the four-seed proposal. Round 10 seed 204110 held strict C6 in the matched window and later produced 175 red and 99 green packs in its own continuation. The matched arms still recorded zero research. [Round 34 review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-34/c0-paired-mall-yield/main-admission-review.json) · [Round 10 continuation](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-10/c0-restored-scale-variant/main-treatment-continuation-0556.json)

## 2026-12-03 05:44 IST — verify a Round 10 C6 pass and approve guard backoff

Round 10 seed 204110 reached strict C6 at tick 563,533 and held it through the latest sample in the matched window. Seeds 204105 and 204110 continue. The treatment has zero research units or levels completed. Round 33 is committed at `61f047fb`. Main tied the guard preference to the actual zero-submission receipt and exact operation parameters, replayed 23 changed choices, and passed the focused and fast gates. Controller A has the reviewed four-seed proposal. Round 34 is auditing paired mall commissioning at the separate C2 regression. [Round 10 sample](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-10/c0-restored-scale-variant/main-matched-progress-0541.json) · [Guard review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-33/c0-scoped-stall-intervention/main-admission-review.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 05:29 IST — approve two independent C6 treatments

Round 31 pack publication `585dd6ce` and Round 32 pack scheduling `8db05f9c` are committed on separate exact-parent branches and sent to Controller A. The publication review tightened tap ownership and service reservations, reran the gates and reproduced the paid dispatch fixture byte for byte. Scheduling keeps the normal build guards and tests what happens when purple takes the active pack slot after a gear refusal. Both treatments wait for the shared C6 control. Round 33 is implementing one bounded C0 stall intervention against the closed Round 10 controls. [Publication review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-31/c6-incremental-paid-lab-feed/main-admission-review.json) · [Scheduling review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-32/c6-stalled-pack-menu/main-admission-review.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 05:22 IST — verify two Round 10 closeouts and stage C6 backoff

Round 10 seeds 204103 and 204109 stalled and completed scoped cleanup. Seeds 204105 and 204110 continue. Through the earlier paired ticks, the treatments had zero research units, no qualifying sustained rate, zero levels completed and 0 of 1,657,819 installed lab-ticks working. Controller A froze four Round 30 blocker-backoff slots behind the exact shared C6 controls. The two Opus worktrees continue the paid lab feed and independent pack scheduling. [Matched sample](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-10/c0-restored-scale-variant/main-matched-progress-0521.json) · [Round 30 freeze](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-30/c6-blocker-backoff-policy/controller.json)

## 2026-12-03 05:14 IST — commit C6 blocker backoff for a matched trial

Round 30 is committed at `1cfd6786` on the exact C6 parent. Main verified 53 focused passes and the worker fast result of 2,216 passes with two skips. Controller A has the reviewed four-seed treatment and the exact shared C6 control dependency. The test measures the filter and its scoped preference as one preset. Opus workers continue incremental lab feeding and independent pack scheduling. Round 10 still has four active treatments, with 0 of 997,665 installed lab-ticks working, zero research units, no qualifying sustained rate and zero completed levels. [Admission review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-30/c6-blocker-backoff-policy/main-admission-review.json) · [Matched sample](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-10/c0-restored-scale-variant/main-matched-progress-0514.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 05:09 IST — verify four staged cohorts and sample Round 10

All four Round 10 treatments were active. Matched samples found zero research units, qualifying sustained windows, completed levels, and strict C3 or C6 passes. Working utilization was 0 of 488,708 installed lab-ticks. Controller A staged Round 27 protected coverage, Round 29 starter recovery and a shared C6 control behind Round 10. The wall-only cohort also waits for Round 29. Opus 5.5 high in normal mode is implementing blocker backoff and incremental lab feeding against the shared C6 control. [Matched sample](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-10/c0-restored-scale-variant/main-matched-progress-0509.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 05:05 IST — approve two matched C0 treatments

The experiment branches carry protected stone coverage at `ce06b917` and storage-backed starter recovery at `c75599d3`. Both passed the focused and fast gates and use the same four closed Round 10 controls. Controller A has both proposals for admission after active Round 10, with starter recovery first if capacity allows one cohort. Native coverage and delivery are trial measurements. The Opus 5.5 high, normal-mode worker is preparing the C6 blocker-backoff preset. Controller A is preparing its shared 720,000-tick control and checking the wall-only launcher. Default adoption awaits matched evidence. [Stone coverage review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-27/c0-owned-coverage-service-proof/main-admission-review.json) · [Starter release review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-29/revert-starter-drain/main-admission-review.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 04:52 IST — hold standalone advanced-circuit gate and replay scoped backoff

Round 26 reproduced 1,157 decisions. Raising the advanced-circuit gate on the installed module bill still lacked electronic circuits and confirmed delivery. The existing raise also kept its higher floor after the finite bill ended. All four treatments are held. Round 28 is replaying C6 terminal extension retries with an exact scope for the obstruction while Round 27 checks native coverage service. All four Round 10 treatments remained active at the first progress sample. [Gate hold](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-26/c0-ac-gate-consumer-demand/terminal-report.md) · [Treatment snapshot](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-10/c0-restored-scale-variant/main-treatment-progress-0452.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 04:49 IST — close exact C0 controls and hand off restored preset treatment

All four Round 10 controls stalled and completed physical cleanup. Strict C2 held in two and strict C6a held in one. All had zero research units, qualifying sustained-rate windows, and completed levels. Working utilization was 0 of 2,744,025 installed lab-ticks. Controller A froze and started all four treatments on the restored four-setting preset. Each verified 50/50 starting bots and zero grants against the exact controls. The comparison preparation preserves the reviewed hashes on rerun. Round 25 held four treatments after 47 handoffs yielded no verified funded alternate. Round 27 is replaying native coverage verification for the paid stone refinery, while Round 26 traces standing circuit demand. [Control closeout](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-10/c0-restored-scale-variant/control-closeout-receipt.json) · [Treatment specification](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-10/c0-restored-scale-variant/treatment.proposed.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 04:43 IST — replay protected coverage and trace standing circuit demand

Main reproduced the Round 24 siting-only replay on the exact parent. One pole and one port cleared the retained claims and preceded the 97-placement refinery. Paid fixture dispatch advanced once per packet. Four treatments are held pending native powered coverage and logistics proof. Round 25 separated three actual loan restores from 16 zero-submission AC proposals. Round 26 is testing a scoped standing gate for the installed consumer's bill. Three Round 10 controls have stalled and cleaned up. Seed 204105 continues. [Protected siting report](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-24/c0-protected-powered-roboport-site/terminal-report.md) · [Standing circuit evidence](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-26/c0-ac-gate-consumer-demand/main-leverage.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 04:39 IST — hold first lab manufacture and replay finite circuit handoffs

Round 23 reproduced 1,183 C6 menus. The inherited requester-fed plan retains the first lab allocation, and the new receiver still lacks long-handed inserters and verified chemical science. Four treatments are held. Round 25 is tracing 19 observed advanced-circuit handoffs in two exact C0 controls to determine whether the finite recipe can be paid and delivered independently of the missing standing rung. Round 24 continues the protected coverage replay. [Lab hold](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-23/c6-first-lab-hardware-supply/hold.json) · [Handoff evidence](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-25/c0-finite-ac-chemical-handoff/main-leverage.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 04:31 IST — reproduce planned roboport power and hold native admission

Main reproduced the baseline wait and the Round 21 fixture's paid pole, port and 97-placement refinery. The patch applies to the exact parent. Its selected coverage port occupies 16 tiles of retained stone growth claims, and the retained pole site survey is incomplete. Four treatments are held and the patch remains available for review. Round 24 tests routing the coverage port outside those claims. Round 23 continues the first-lab hardware replay. Two Round 10 controls still run and two have cleaned up. [Round 21 receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-21/c0-planned-roboport-power-footprint/terminal-receipt.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 04:27 IST — hold inherited steel outlet and replay first lab manufacture

The exact 204103 replay reproduced 18 provider-only steel refusals. The iron pioneer chest still serves iron on two faces. The retained evidence leaves spare capacity, a powered approach and oil requester delivery unverified. Round 22 held all four treatments. Round 23 is replaying ordinary manufacture of the first owned lab from the pinned C6 opening, where the one-lab ingredient bill fits surveyed unreserved stock. The maker, delivery and receiver still need proof. Round 21 has an offline treatment replay in review. [Steel outlet hold](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-22/c0-pre-ac-steel-outlet/receipt.json) · [Lab supply evidence](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-23/c6-first-lab-hardware-supply/main-leverage.json)

## 2026-12-03 04:19 IST — close drill and steel site replays and trace two funded paths

Round 19 traced the carried drills to separate growth obligations. Round 20 found that its strongest paid stock projection lacked a verified protected steel site. Both held four treatments. Round 21 is replaying the planned roboport footprint at the repeated stone coverage wait. Round 22 is tracing publication for the compact steel seed when only its provider is missing and plastic holds the sole transferable chest. Two Round 10 controls have stalled and cleaned up. The remaining two continue. The controls recorded zero research units, zero sustained rungs and zero completed levels by 04:19 IST, with zero working lab-ticks out of 725,715 installed. [Drill hold](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-19/c6-first-source-reservation/hold.json) · [Steel site hold](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-20/c0-compact-steel-siting/terminal.md) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 04:08 IST — review copper and circuit holds and start two upstream replays

Both C6 copper tap exits crossed protected district tiles. The smaller C0 circuit row still owed an AM2, five bulk inserters and one provider at both retained attempts, and its ordinary recovery rejected the bulk layout. Both replays held all four treatments. Two successors are replaying the inherited drill holds that blocked the first C6 science source in all four histories and the compact steel fallback that refused in two active C0 controls. Round 10 has four active controls and zero research units or completions. Its only installed lab time so far is 33,710 lab-ticks on 204110 with zero working lab-ticks. [Copper hold](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-17/c6-copper-feedstock-reuse/hold.json) · [Consumer hold](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-18/first-funded-shared-consumer-slice/terminal.md) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 03:59 IST — hold row growth and replay the first funded consumer slice

Round 16 found five registered shared rows across 27 retained histories. No row had verified spare input and a connected consumer constrained by producer capacity. The held circuit consumer first lacked construction materials. Round 18 is testing a fully funded smaller first circuit row with the same verified cable tap. The long controls are running and the C6 copper reuse replay continues. [Growth hold](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-16/funded-shared-line-growth/main-hold-receipt.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 03:57 IST — hold alternate pack scheduling and trace native copper reuse

Round 15 reproduced 1,183 exact menus and choices. Green’s small first packet passes 13 earlier stock screens, while the paid chain to its first native pack had 799 belts and other hardware. An earlier independent complete chain is unproved and no new worlds started. Round 17 is replaying use of an existing verified copper outlet for the first red pack without reducing existing service. The longer C0 controls and shared-row growth replay continue. [Round 15 hold](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-15/dedicated-science-blocked-pack-alternative/main-hold-receipt.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 03:53 IST — close mall reuse replay and trace shared-row growth

Round 14 replay authorized the retained refinery bills with paid three-inserter and five-circuit then ten-inserter projections. Native donor delivery before restoration remains unverified. Four treatments are held. Round 16 is isolating additional funded capacity after an already working shared row, with new paired admission only after exact C0 controls close. [Mall reuse hold](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-14/bootstrap-mall-slot-reuse/main-hold-receipt.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 03:50 IST — close Round 05 and verify the longer C0 control starts

All four Round 05 worlds stalled and cleaned up. Both matched arms recorded zero research units and working labs and zero completed levels. Strict C2 held in 3/4 controls and 2/4 treatments. The 204110 guard allowed an expansion outside its matched cut. Adoption remains held. All four new 720,000-tick C0 controls started with 50/50 bots and zero grants. Separate workers continue mall slot reuse and dedicated pack scheduling. [Round 05 closeout](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-05/owned-stone-output-backpressure/main-closeout-receipt.json) · [Longer control ledger](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-r10-shared-scale-control-720k-4-20261203/job-status.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 03:38 IST — hold the early chest path and replay mall slot reuse

Round 13 found no funded single outlet change that preserves iron publication, pays the compact steel bill and serves the oil ladder. Its four treatments remain held. Round 14 is replaying reversible use of one eligible owned bootstrap slot for a bill-blocking batch while preserving prior service. Round 05 still has two live worlds and Round 10 remains queued behind their cleanup. [Early steel hold](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-13/early-steel-container-path/main-hold-receipt.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 03:31 IST — close the stall-recovery replay and trace a paid steel path

Round 12 reproduced the chest cycle and paired all 172 C6 corridor refusals with zero-submission invocations. The successful copper belt recovery filled its owner from 19 to 109 reserved belts. The evidence leaves exact guard-time local funding and delivery unknown. Four treatments are held. Round 13 is testing a funded early steel path that avoids a new passive provider and preserves actual downstream service. [Round 12 receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-12/bounded-stall-recovery/receipt.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 03:24 IST — commit wall-only runtime support and start the recovery replay

Revision `815975bb` supports explicit null ticks with a finite wall allowance and campaign deadline. Both entry fixtures reached +1,200,000 ticks and the capped signatures were unchanged at +720,000. Focused tests passed 232 and fast passed 2,215 with two skips. Four native treatments remain held pending cap exposure. Round 12 independently replays scoped diagnosis and a bounded legal recovery at the inactivity guard. Round 05 still has two live worlds, and the staged Round 10 controls await their cleanup. [Wall-only review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-11/wall-bounded-no-tick-cap/main-review.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 03:12 IST — commit the restored C0 scale-up preset

Revision `a2754586` adds one variant file to `22fb8ce6`. The normal mixed runner fixture reproduced catalog, guided sampler, menu, probability and selection across arms, with the four deterministic flags toggled in the new preset. Focused checks passed 106 and the fast gate passed 2,215 with two skips. Controller A has the four 720,000-tick controls staged behind Round 05. Native treatment waits for matched control cleanup. [Main review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-10/c0-restored-scale-variant/main-review.json) · [Control stage](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-10/c0-restored-scale-variant/controller-control.json)

## 2026-12-03 03:08 IST — hold terminal backoff and begin wall-bounded runner work

Round 08 replay changed 616 of 800 matched menus. All 62 reopenings followed generic progress and the six immediately retried iron expansions hit the same geometry. Four treatments are held. Round 11 is implementing an opt-in, finite wall-bounded path through scheduling and checkpoint recovery. Round 10 has four control jobs staged, awaiting Round 05 physical cleanup. Its composed candidate will preserve the control catalog omission because explicitly pinning the operations catalog also changes the guided sampler preferences. [Policy hold](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-08/terminal-extension-policy-backoff/receipt.json) · [Control stage](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-10/c0-restored-scale-variant/controller-control.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 03:06 IST — stage the longer C0 scale-up control

The current C0 shared-line preset omits four scale-up settings. The deterministic runner resolves the same effective operations catalog as the earlier preset. Round 10 is composing the four settings in a separate variant and Controller A has the 720,000-tick shared-control spec. Round 05 retains its freeze. Round 09 remains held because the replay lacks a funded owned receiver and verified later attachment. Wall-only operation and bounded recovery are planned as separate changes. [Configuration review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-10/c0-restored-scale-variant/config-review.json) · [Runner design](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/progress-gated-runner.md) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 02:58 IST — hold stocked-provider release and replay incremental lab feeding

Round 07 reproduced six empty-gate waits on `358e0aa6`. Matched Dec 1 strict C3 was 7/10 control and 0/10 starter-drain. The retained runs lack exact provider identity, destination headroom and replacement continuity at dispatch, so four treatments are held. Round 09 will replay a funded physical feed for one verified owned science output before all four outlets exist. Track pack arrival, later attachment and actual consumption separately. Round 08 policy replay and Round 05 native observations continue. [Round 07 hold](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-07/c0-bounded-starter-provider-release/receipt.json) · [C6 terminal report](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-04/c6-copper-native-probe-receipt/terminal.md) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 02:57 IST — hold iron corridor changes and replay policy backoff

Round 06 replayed 172/172 C6 iron expansion refusals on `a180d5c8`. The two existing power poles block the 18-furnace plan and the established lab row also blocks the 24-furnace plan. No funded, service-preserving alternate qualified. All four planned treatments are held. Round 08 will measure whether the existing unchanged terminal-extension filter frees decisions for actionable alternatives. Round 05 continues under its frozen cutoff. [Round 06 report](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-06/c6-existing-iron-corridor-obstruction/terminal.md) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 02:51 IST — close C6 copper probes and start structural replay

Round 04 closed with three stalls and one tick-window exit. Both arms recorded 0 research units per game minute and 0 completed levels over four matched windows. Working lab samples were 0/4,578 control and 0/4,800 diagnostic. All four jobs cleaned up and an unrelated process reused one released port. Round 05 continues under its existing cutoff. The December 1 ledger confirms strict final C3 at 8/10 control and 0/10 starter-drain, with C6 at 4/10 and 1/10. Round 07 is replaying a bounded provider-release path on the exact starter-ownership parent. Policy backoff and incremental lab feeding are queued as separate factors. [C6 closeout](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-04/c6-copper-native-probe-receipt/main-closeout-receipt.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 02:45 IST — verify Round 05 stone backpressure starts

All four `c2f220fa` treatments started with the matched Round 03 save, mods and policy. Each verified 50 construction robots, 50 logistic robots, zero grants and the diagnostic flag. The frozen cutoff is 05:10 IST. The next worker observation is due at 03:10 IST. Native behavior and default adoption remain pending matched evidence. [Controller receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-05/owned-stone-output-backpressure/controller.json) · [Startup observations](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-05/owned-stone-output-backpressure/treatment-launch.json)

## 2026-12-03 02:42 IST — close the native stone-output diagnostic

All four Round 03 worlds stalled and cleaned up. Three seeds showed a full exact provider, and 204109 repeated its canonical mine-only plan and failure within the matched window. None of the 24 scoped room probes observed capacity. Controller A froze `c2f220fa` with the same inputs, four exact controls and a 05:10 IST cutoff. Native start receipts are pending. [Round 03 terminal report](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-03/owned-output-native-measurement/terminal.md) · [Round 05 freeze](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-r05-owned-stone-output-backpressure-4-20261203/freeze.json)

## 2026-12-03 02:32 IST — complete Round 05 code review

Round 05 stone output candidate `c2f220fa` defers an expansion only after fresh proof that the exact owned, powered outlet is saturated. The paired replay produced zero submissions in two saturated attempts and restored the ordinary plan with synthetic room and measured craft. Focused tests passed 122, and the fast gate passed 2,216 with two skips. Controller A admission awaits the four terminal Round 03 controls and their cleanup. [Main review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-05/owned-stone-output-backpressure/main-review.json)

## 2026-12-03 01:45 IST — verify the four C6 copper-probe starts

All four `a180d5c8` worlds passed the pinned C6-v4 reload and made a gameplay decision with the diagnostic flag active. The first three retained transition pairs show a furnace power failure in the strict read followed by a complete installed census 39–40 ticks later. The historical hardware fault has not recurred in this sample. The native cutoff remains 04:45 IST. All four C0 stone-output worlds also remain active. [Copper launch](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-04/c6-copper-native-probe-receipt/controller.json) · [Native transition sample](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-04/c6-copper-native-probe-receipt/native-observation-014453.json)

## 2026-12-03 01:40 IST — start the stone output diagnostic and approve copper probe capture

All four `bb21de48` stone worlds passed the original 50/50 starter and zero-grant checks and recorded their diagnostic enable receipt. Their cutoff is 04:15 IST. The copper-source replay found that installation between two probes and a wrong-way installed belt can produce the same fault. Revision `a180d5c8` retains both original query ticks and their five scoped placement rows. Twenty synthetic Lua cases preserved the original results and command counts. Controller A has the reviewed four-seed C6 spec with a 04:45 IST cutoff. Both tracks collect evidence for behavior decisions. [Stone launch](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-03/owned-output-native-measurement/controller.json) · [Copper spec](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-04/c6-copper-native-probe-receipt/regression.reviewed.json) · [Copper verification](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-04/c6-copper-native-probe-receipt/pre-admission.md)

## 2026-12-03 01:25 IST — close the C6 transport diagnostic

All eight C6 baseline and installed-transport worlds stalled and cleared their reservations and all 16 assigned ports. At the four matched cutoffs both arms gained zero research units, reached zero sustained rungs and completed zero MP4 levels. Working lab observations were 0/5,760 in baseline and 0/5,640 in treatment. The treatment verified one red-science outlet and logged two additional copper-source hardware readback faults. Its repeat 199-belt repair recovered after the matched cutoff, leaving the reset attribution unknown. The transport change remains diagnostic, and a separate worker is tracing the two exact source readback failures. [C6 terminal report](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/science-c6/terminal.md) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 01:10 IST — hold both funding trials and replay the stone extension

Both Round 02 treatments remain offline and their eight planned native jobs are unstarted. The exact shared-consumer bill appeared in 52 of 1,072 replayed decisions without changing any option weight, rule or probability. The iron–plastic cycle replay confirms the competing reservation and adds a scoped wait receipt. Existing finite chest production still depends on plastic, and the nearest copper retirement attempt found a stocked provider. A separate worker is replaying the seed 204109 stone extension that returned an untyped stall at six owned, full-output furnaces. [Shared-consumer replay](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-02/shared-consumer-funding/policy-replay.json) · [Iron–plastic replay](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-02/iron-plastic-provider-cycle/progress.md) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

Three C6 installed-transport treatments remain active and one stalled. Across the four matched cuts both arms gained zero research units, sustained no rate rung and completed zero levels. Working lab samples were 0/5,760 in baseline and 0/5,640 in treatment. The treatment's 101029 repeat belt acknowledgement was inside its matched cutoff and its verified recovery was after it. [C6 observations](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/science-c6/progress.md)

## 2026-12-03 00:59 IST — close Round 01 and start two C0 follow-ups

All eight fresh C0 treatments ended and released their reservations. Seven stalled and the 204110 line treatment reached its tick limit. At matched endpoints, line commissioning held strict C2 in 1/4 versus 2/4 controls, and starter ownership held it in 2/4 versus 3/4 controls. No matched job held C7–C9. The line treatment restored its existing cable row's power within the matched window. A first cable craft and three tap acknowledgements followed the cutoff, with delivery still unknown. Starter ownership eliminated the seed 204105 identity conflict and encountered a separate chest reservation cycle before usable steel. [Line terminal evidence](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-01/line-commissioning/terminal.md) · [Starter terminal evidence](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-01/starter-ownership/terminal.md) · [Physical closeout](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-01/postreboot-closeout-receipt.json)

Two primary Codex workers are replaying consumer funding and the iron/plastic chest cycle separately. The four just-completed worlds per parent revision are the exact controls for their respective successors. The C6 installed-transport treatment continues its matched comparison. [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 00:33 IST — verify all four C6 treatment starts

All four `34d525f7` treatments passed paused native preflight and C6-v4 ownership reload at tick 528350, then reached gameplay after baseline closeout. Each restored the same 21/50 sampled bot network with zero grants. Current research is zero units with 0 of 1,080 known lab observations working. The native treatment cutoff remains 15:15:30 IST. The three remaining C0 treatments are still advancing toward their 02:30 IST cutoff. [C6 launch receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/science-c6/controller-treatment.json) · [Review state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 00:27 IST — close the C6 baseline and request treatment admission

All four `22fb8ce6` baselines stalled, reached a native terminal tick and released their reservations. The unit is inactive and all eight scoped ports had no listeners at closeout. At the observed endpoints no baseline reached the 15-unit sustained rung or completed an MP level. Lab utilization was 0 working observations out of 6,048. Seed 101029 verified refinery construction, five basic-oil crafts and 100 petroleum in its owned outlet. The four matching `34d525f7` treatments are frozen under the same launcher. Controller A owns native admission and cleanup under their 15:15:30 IST cutoff. [C6 terminal observations](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/science-c6/progress.md) · [Treatment receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/science-c6/controller-treatment.json)

## 2026-12-02 23:50 IST — extend the Miniship loop through December 3 at 15:50 IST

The operator authorized another 16 hours of continued work. The review interval and final audit now use that deadline. All eight fresh C0 jobs are running with their 02:30 IST cutoff. All four C6 `22fb8ce6` baselines passed native reload at tick 528350 and reached gameplay, with restored C6-v4 ownership, the inherited 21/50 robot sample, and zero grants. The cohort cutoff is 15:15:30 IST. In the startup windows, 0 of 102 known lab status samples were working and zero levels completed. The sustained window is pending. [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json) · [C6 controller receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/science-c6/controller-baseline.json) · [C6 observation](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/science-c6/progress.md)

## 2026-12-02 23:46 IST — reconcile the Miniship reboot

Host shutdown interrupted all eight native C0 recovery jobs at 23:39:46 IST. The retained strict polls give provisional matched cutoffs from tick 260581 to 263468. Controller A verified that the old processes and host allocations cleared, recorded all eight interruptions separately, and preserved the old ledger and scratch evidence. The fresh freeze retains the same revisions, inputs, budgets and historical controls. All eight new worlds reached gameplay and verified the original 50/50 robots with zero grants. [Post-reboot controller receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-01/controller-post-reboot.json)

C6's shared launcher at `dc83ae53` pins the approved migration and checks the prepared world's identity and capability before the measured arm validates its paused reload. Two focused tests and the fast gate passed with 2,215 tests and two skips in the latter. Controller A has the corrected four-seed baseline spec for measured revision `22fb8ce6`. [Corrected launcher spec](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/science-c6/baseline-spec-launcher.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-02 23:36 IST — recover the first 16-hour Miniship round

All eight initial C0 attempts stopped before world preparation. The older enqueue left runner and mission capability fields out of the freeze, and the newer scheduler refused dispatch. Controller A preserved that ledger, then used scheduler revision `2532b793` for both enqueue and run under a fresh cohort identity. Native starts confirm the original source save, 50 construction and 50 logistic robots, and zero grants. The recovery runs the same two candidates, four seeds, and 02:30 IST campaign cutoff against the retained `3b03ca2d` controls. [Original ledger](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-major-commissioning-16h-r01-8-20261202-231830/job-status.json) · [Recovery controller receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-01/controller-recovery.json) · [Recovery ledger](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-major-commissioning-16h-r01-recovery-8-20261202-2334/job-status.json)

Two primary Codex workers own matched C0 observation. A third verifies the native C6 checkpoint and migration pins before measured admission because the archived executor lacks the loan craft baseline required by current Python. Keep those findings within the Dec 3 15:18:30 IST loop cutoff and the existing default adoption gate. [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-02 17:06 IST — begin the next major upgrades on Miniship

Shared commissioning at `c5a553e2` reuses the funded row after a power wait and exposes permanent service for active consumers of a registered shared input in the shared-line variant. The regression reaches an installed, verified pipe tap without another tap placement. Starter ownership at `f9c95d8e` records a native acknowledgement before coverage work. The 204105 replay recovered the original stone provider without another starter submission. The integrated fast gate passed 2,215 with two skips. Native verification needs new scoped frozen runners. [Replays and matching plan](/home/miniship/.t3/worktrees/Factorio_Cursor_RL_Agent/feat-laya-weekly-struct-0b6bfe5d8f6d8458/docs/handoffs/2026-12-02-miniship-commissioning-upgrades.md)

The pinned 97102 C6-v4 start at tick 528350 is ready for a disposable science replay. The prior pilot reached a refinery funding shortage. Follow the next funded refinery through installation and verified petroleum delivery. Throughput reports now use exact research window ticks and report research units per game minute. [C6 source and native proof targets](/home/miniship/.t3/worktrees/Factorio_Cursor_RL_Agent/feat-laya-weekly-struct-0b6bfe5d8f6d8458/docs/handoffs/2026-12-02-miniship-c6-science-scale-replay.md)

## 2026-12-02 09:46 IST — close the 30-job shared-control comparison

Miniship finished all 30 jobs by 06:12:55 IST. Ten matched seeds each ran one control (`a8c4aaaa`), one first-row sizing revision (`3b03ca2d`), and one starter-provider facts revision (`f4beda68`). All ten controls stalled. Each treatment had nine stalls and one tick-limit exit. There were zero infrastructure failures, interruptions or unstarted jobs. [Frozen contract](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-major-upgrades-shared-30-20261202-044211/experiment-contract.json) · [Terminal receipt with all 20 same-seed comparisons](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-major-upgrades-shared-30-20261202-044211/terminal-receipt.json)

At the same-seed cutoffs, line sizing held strict C2 in 3/10 versus 1/10 controls. Retirement facts and its controls each held C2 in 2/10. All sides had zero strict C3 and C6–C9 holds. Control seed 204103 made 80 red packs through the line-sizing cutoff and 52 through the retirement cutoff. Both treatments made zero packs through those cutoffs. At their longer individual endpoints, line-sizing seed 204109 made 81 red and 69 green packs, and retirement-facts seed 204102 made 170 red and 61 green. The latter first held strict C6 at tick 638991, after its control stopped at 342480. Across the 30 runs, native consumption of all four packs and MP4 progress stayed at zero. Both arms remain diagnostic under the existing adoption rule. [Terminal receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-major-upgrades-shared-30-20261202-044211/terminal-receipt.json)

**Line sizing.** Shared lines appeared in 6/10 treatments versus 0/10 controls in matched windows. Two seeds selected a shared line, one paid for and installed a two-machine cable row, and zero had a verified first craft by the cutoff. Seed 204105 had a power-anchor wait. Later, seed 204110 installed a one-machine pipe row and recorded a finished pipe by tick 562390. The pipe row had no registered consumer ports. No invocation submitted a consumer tap and no downstream craft was attributable to the row. [Sizing, funding and native evidence](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-major-upgrades-shared-30-20261202-044211/line-sizing-terminal-receipt.json)

**Starter retirement.** Five treatment seeds had exact stock in the stone starter provider after machinery removal within the matched window. One, seed 204103, showed an assigned stone pickup. Its chest at (54.5, −70.5) went from 1,278 to 1,244 bricks, with eight assigned at an intermediate sample. The terminal stone ledger remained in retirement in seven treatment jobs and in provisioning in three. Neither treatment nor control recorded a verified stone release. Two seeds selected six tagged consumer options. Matching oil-refinery loans verified at least four crafts versus five in controls. The source chest for those crafts remains unknown. Stone had zero provider storage checks or removal orders. Matched copper releases were six versus five controls, and iron releases were two versus five. Two metal orders lacked retained native acknowledgements, with storage and later physical release independently recorded. [Retirement evidence](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-major-upgrades-shared-30-20261202-044211/retirement-facts-terminal-receipt.json)

All 30 worlds used the same original save, 50 construction robots, 50 logistic robots, and zero item grants. The coordinator, unit, cgroup, 30 runners and 30 engines cleared. All 60 port assignments and 30 released job reservations were verified. RCON ports 32775 and 32777 were each reassigned after the earlier job released them. The archived `7152f26c`, paid MP4 and dedicated six-machine gear evidence remain separate. [Scoped provenance and cleanup](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-major-upgrades-shared-30-20261202-044211/provenance-cleanup-terminal-receipt.json)

## 2026-12-02 04:48 IST — start two major upgrades against a shared control

Miniship started 30 disposable C0 jobs across seeds 204101–204110. Each seed gets one common control (`a8c4aaaa`), one demand- and supply-sized belt-line treatment (`3b03ca2d`), and one stocked-provider observation treatment (`f4beda68`). The same shared-line policy is enabled in every arm. Each job gets 480,000 game ticks or two wall-clock hours. The cohort deadline is 09:42:11 IST and the terminal check is scheduled for 09:46 IST. [Contract](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-major-upgrades-shared-30-20261202-044211/experiment-contract.json) · [Job ledger](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-major-upgrades-shared-30-20261202-044211/job-status.json)

At 04:48:16 IST, 15 jobs had reached a gameplay decision, one was preparing and 14 were queued. All 15 native starts matched the frozen save hash and showed 50 construction robots, 50 logistic robots and zero grants. Their stock differed from the generic starter reference. Each frozen revision passed 2,215 fast tests with two skips. At reconciliation, compare each treatment with its same-seed control through the common tick cutoff. Verify actual installation, belt deliveries and consumer crafts for sizing, and exact pickups, drawdown and physical removal for retirement. Count pack consumption and MP4 from native counters. [Launch receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-major-upgrades-shared-30-20261202-044211/launch-receipt.json)

## 2026-12-02 02:31 IST — reconcile the 40-job shared-control cohort

All 40 Miniship jobs closed by December 1 at 23:35:21 IST, ahead of the December 2 02:15:48 IST deadline. Each of the ten seeds 204101–204110 ran one common control at `8c31f104` and three independent fixes. The coordinator recorded 28 gameplay stalls, 12 tick-limit exits, zero infrastructure failures, zero interruptions and zero unstarted jobs. The frozen original save, engine and three-mod snapshot matched all 40 world manifests. Factorio startup verified build 88022 and the three mod scripts. Each copy started with 50 construction robots, 50 logistic robots and zero item grants. The native inventory checks agreed across all copies and recorded the same differences from the starter-kit template. Both observed robot totals stayed at or below 50 throughout. [Frozen inputs](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-review-fixes-shared-control-40-20261201-211548/freeze.json) · [Terminal receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-review-fixes-shared-control-40-20261201-211548/terminal-receipt.json)

Matched milestone counts use the latest strict poll at or before the earlier terminal tick within each seed pair. Each treatment has its own ten matched cutoffs and uses the same ten control runs. C5 pairs with an unknown status are excluded from the C5 pass comparison, and shown in the receipt alongside their source polls.

| Fix revision | Stalls / 10 at exit | Matched C2 control → fix | Matched C3 | Matched C4 | Matched C5, known pairs | Matched C6 |
|---|---:|---:|---:|---:|---:|---:|
| Stone heading `744f1ab0` | 7 → 7 | 6 → 6 | 6 → 6 | 3 → 2 | 3 → 2 of 6 | 0 → 1 |
| Starter drain `903c3a70` | 7 → 8 | 7 → 5 | 7 → 0 | 4 → 2 | 3 → 2 of 5 | 1 → 1 |
| Paired-mall yield `5c29f5b7` | 7 → 6 | 9 → 5 | 7 → 8 | 5 → 4 | 5 → 4 of 9 | 2 → 0 |

At exit, strict C6 held in 4/10 control, 4/10 stone heading, 1/10 starter drain and 4/10 paired-mall yield. Final native red/green production was 72/0, 48/1, 48/0 and 64/0 respectively. Across all 40 runs, there were zero blue or purple packs produced, zero packs of any color consumed, zero labs, zero MP4 research units and zero strict C7–C9 passes. The receipt includes all strict milestones, observed denominators, per-seed tick windows and native polls. [Terminal receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-review-fixes-shared-control-40-20261201-211548/terminal-receipt.json)

- **Stone heading.** Control seed 204101 D128 put nine eastbound placements over westbound foundation belts. The native report at tick 363681 logged nine direction mismatches and seven new ghosts. The treatment recreated the foundation and ran the heading check before D380 acknowledged a clean collector four tiles north at tick 574054, with 12 new ghosts and four existing matches. Its matched cutoff was 462472 and exact installation of the new route remains unverified. Control seed 204105 also retained nine placement failures for that geometry. Its matching treatment never selected stone growth. Across treatment, six jobs selected growth and submitted collector layouts, with the heading preflight recorded in five. [Native trigger receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-review-fixes-shared-control-40-20261201-211548/trigger-terminal-receipt.json)
- **Starter drain.** Six treatments each acknowledged one stone deconstruction order covering four machinery targets and subsequently read the exact provider as stocked. There were 159 stocked readbacks, 92 within matched windows, with no provider-only stone order or exact stone release. Eight controls verified stone release by their own endpoints. Five of the six treatments later sampled 50 available construction robots. Seed 204109 sampled zero twice after the order and finished with 32 available. Staged copper and iron each reached eight verified releases, and strict C3 still requires stone starter absence. Per-chest stock quantity, bot cargo, charging and power attribution were unobserved. [Native trigger receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-review-fixes-shared-control-40-20261201-211548/trigger-terminal-receipt.json)
- **Paired-mall yield.** There were ten explicit background waits across four seeds and seven exact plans. The waits spent 5.08–5.26 seconds polling, and five of those seven plans later commissioned. In seed 204107, the funded iron-stick layout submitted under rail D418 acknowledged four ghosts and two existing matches at 659585. D418, D425 and D433 retained the same plan and reservation. D449 configured the installed supports and recipe at 686804 and 686947 with one journaled placement. That example came after the matched cutoff. Overall, 49 of 53 journaled treatment placements acknowledged both configuration phases, and 37 did so by their matched cutoffs. Seed 204106 logged 32 resume holds for pipe and electric furnaces under `configured_supports_changed`, after support acknowledgement and before recipe acknowledgement. Terminal typed faults include 247 starter deconstruction failures in the mall arm and 23 in the common control. The counts reflect the full run lengths and repeated decisions. [Native trigger receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-review-fixes-shared-control-40-20261201-211548/trigger-terminal-receipt.json) · [Terminal receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-review-fixes-shared-control-40-20261201-211548/terminal-receipt.json)

The existing adoption rule leaves all three comparisons diagnostic. The archived `7152f26c` baseline, paid MP4 scaling, six-machine gear and recipe-attribution studies keep their separate evidence. The scoped unit and cgroup were clear, as were coordinator PID 617189, 40 runner PIDs, 40 engine PIDs, 80 socket assignments and 40 job reservations. The socket scan found no live owner on any assigned protocol and port. This audit required no runtime action. [Frozen contract](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-review-fixes-shared-control-40-20261201-211548/experiment-contract.json) · [Terminal receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-review-fixes-shared-control-40-20261201-211548/terminal-receipt.json)

## 2026-12-01 21:18 IST — start 40 matched runs with a shared control

The Miniship cohort runs seeds 204101–204110 from the original starter save. Each seed has one shared control at `8c31f104` and one run with each isolated fix. The stone collector arm uses `744f1ab0`, staged starter retirement uses `903c3a70`, and funded paired-mall yield uses `5c29f5b7`. The latter two are single-patch commits directly on the control. All four use Factorio 2.1.25, the same three-mod snapshot, guided policy, strict predicates and 480,000 game ticks at 2× with a 7,200-second wall cap per job. Admission rotates arm order within each seed and the pool admits up to 20 workers through the host scheduler. [Frozen plan](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-review-fixes-shared-control-40-20261201-211548/freeze.json) · [Arm provenance](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/laya-miniship-c0-review-fixes-shared-control-40-20261201-211548/arm-provenance.json) · [Job ledger](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-review-fixes-shared-control-40-20261201-211548/job-status.json)

All four frozen arms passed the fast gate with 2,214 passes and two skips each. The three treatment-focused suites passed 109, 41 and 65 cases. The disposable unit started at 21:18 IST on December 1. Hard deadline is December 2 at 02:15:48 IST. Reconciliation is scheduled at 02:19 IST. Compare all planned jobs by their same-seed control, report separate trigger exposure and exact pack use, and use the existing matched adoption rule. [Experiment contract](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-review-fixes-shared-control-40-20261201-211548/experiment-contract.json)

## 2026-12-01 07:33 IST — reconcile all eight Miniship review jobs

All eight planned jobs closed. Four reached their tick limits and four hit the gameplay stall guard. The ledger records zero infrastructure failures. Each used the original `7152f26c` starter save hash, Factorio 2.1.25 and the same frozen mods. Native starter readbacks showed 50 construction and 50 logistic robots with zero grants. Observed fleet totals never exceeded either starting count, and the recorded decisions contain zero robot production selections. Both starter-drain controls made 16 red packs. Seed 204106 control also made 16 green packs and held C6a. All eight recorded zero pack consumption, zero labs and mining productivity at completed level 3. The post-deadline check verified all three units, their cgroups, scoped PIDs, assigned sockets and reservations cleared. [Eight-job receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/20261201-review-fixes-terminal-receipt.json)

Staged stone retirement exercised the machinery-first order on treatment seed 204106. Decision 170 acknowledged four exact machinery removals. Decision 172 verified that the remaining provider still held stock, with quantity unrecorded. The intervening stone expansion acknowledged 12 new ghosts and four existing matches. Free construction robots recovered from 19 at decision 171 to 50 at decision 173. The stone provider's drain, empty check, return slot and physical removal remained unverified. Treatment seed 204102 exercised the complete machinery-first sequence on copper and verified release after a separate empty-provider order. It reached no stone retirement. Both controls ordered all five stone targets together, sampled zero free construction bots for five and six consecutive decisions respectively, then recovered and verified release. These are unequal gameplay paths. Cargo, charging and power as causes of availability changes remain unknown. [Retirement receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-starter-drain-pairs-4-20261201-042556/starter-drain-terminal-receipt.json)

The starter-drain treatments stalled on different sides of the steel lifecycle gate. Seed 204102's unsubmitted iron replacement lacked one passive provider, while manufacturing that chest requested plastic and plastic waited on steel. Seed 204106 ordered its empty iron provider at decision 160 after the storage check. Iron stayed recorded as retiring. Later decisions repeatedly tried steel and left the retirement option unselected. Final physical absence of the iron provider is unknown. The control steel seeds produced. No retained outcome identifies a steel footprint collision. At the treatment cutoff for 204102, both arms held C0. At the treatment cutoff for 204106, the control's latest strict poll held C0/C2/C3 and treatment held C0. [Retirement and steel evidence](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-starter-drain-pairs-4-20261201-042556/starter-drain-terminal-receipt.json)

The stone-heading pair left the historical D120 collision unexercised in Factorio. The paired-mall treatment verified three same-decision hardware and support commissions and left the long pending wait unexercised. These are separate diagnostic outcomes under the matched adoption rule. Recipe attribution, paid MP4 and the gear study keep their own receipts. The existing ready-mine, bounded readback and refinery output changes await fresh native verification. The terminal audit required no runtime action. [Stone heading](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-stone-haul-heading-pair-2-20261201-042155/stone-heading-terminal-receipt.json) · [Paired mall](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-paired-mall-yield-pair-2-20261201-043158/paired-mall-terminal-receipt.json)

## 2026-12-01 05:14 IST — close the stone-heading and paired-mall diagnostics

Both stone-heading arms finished 313 decisions. Neither selected stone collector expansion. The control recreated the nine westbound foundation tiles from the original collision. The treatment rejected all nine opposite-heading placements in the offline replay with mocked drill eligibility. The live treatment chose a 17-belt foundation haul and fed six working stone furnaces by tick 380297. The choice preceded any expansion. Both arms recorded a splitter ghost with zero local stock, selected splitter production, and later verified stone starter release. At the common cutoff, control held strict C0/C2/C3, treatment held C0/C3, and both had zero science production and consumption. The cohort's unit, owned processes, sockets and reservations cleared. [Stone terminal receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-stone-haul-heading-pair-2-20261201-042155/stone-heading-terminal-receipt.json)

In the paired-mall test, treatment recorded one funded dispatch and one support acknowledgement in each of its copper-cable, gear and transport-belt decisions. The intervals between the native placement and support acknowledgements were 295, 417 and 538 ticks. Recipe configuration followed within each decision. The historical four-support iron-stick wait and cross-decision resume were unexercised. Both arms stalled with strict C0 and zero science production or consumption. The scoped unit, processes, sockets and reservations cleared. The starter-drain cohort retains its own terminal audit at 07:26 IST. [Paired-mall terminal receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-paired-mall-yield-pair-2-20261201-043158/paired-mall-terminal-receipt.json)

## 2026-12-01 04:58 IST — reconcile ready growth and retain funded mine work

Seed 204101 on `51a14ab4` started at 00:09:06 IST after the same-seed district-power cohort finished. The original save, runtime mods, engine and seed matched. Copper extension appeared at decisions 70–77 and went unselected. Neither iron nor copper opened a refinery growth project. The earlier copper regression remains verified through the archived offline menu at decisions 92 and 136. Both live runs retained six-furnace copper foundations. The replay's replacement provider at `(97.5,-93.5)` passed its output gate before pioneer release. Its final strict census counted 6,108 finished products across the six original replacement furnaces. [Terminal comparison](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-ready-growth-trace-1-20261201-000457/ready-growth-terminal-receipt.json)

The replay held strict C4 at tick 473826 with 428 plastic produced and 416 delivered. Strict C5 through C9 failed. Its later finite loan reported one circuit at tick 475003. Both runs had zero pack production or consumption and zero labs. Decision 209 refused the permanent cable row on its equipment bill. Decision 215 acknowledged one science power pole ghost at tick 478714, then the construction census raised `TelemetryError` and the next observation failed with a missing file. The GUI joined during that interval. The logs leave the readback loss unresolved. The infrastructure exit followed 215 completed decisions. The unit, cgroup, three owned PIDs and reservation cleared. Later socket occupants were identified by their own current units and job ledgers. [Terminal evidence and cleanup](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-ready-growth-trace-1-20261201-000457/ready-growth-terminal-receipt.json)

Iron extension decision 75 reported an ore-mine equipment shortage. Its existing project became ready at decision 77 and stayed ready for 137 observations. Revision `98640d2b` keeps the ordinary extension available when its latest material shortage names that ready ore-mine project. The archived menu replays at decisions 77, 78 and 214. Revision `c0a7e5c7` retries an empty line read or a missing observation once and raises a typed error if readback remains unavailable. Revision `fbe9810e` attaches scoped refinery output statuses to extension choices. The integrated verification passed 126 focused cases and 2,214 fast cases with two skips. Native validation needs fresh frozen Python runners. [Regression](/home/miniship/.t3/worktrees/Factorio_Cursor_RL_Agent/feat-laya-weekly-struct-0b6bfe5d8f6d8458/tests/test_laya_ops_decision_facts.py:450) · [Runner contract](/home/miniship/.t3/worktrees/Factorio_Cursor_RL_Agent/feat-laya-weekly-struct-0b6bfe5d8f6d8458/docs/rl/Laya_Clean_Runner.md:213)

## 2026-12-01 04:46 IST — verify native recipe-switch craft attribution

Both headless seed 97102 arms restored earned C6 at tick 528350 on Factorio 2.1.25. The control ran `e991163c` and the treatment ran `986bfa9e`. Both used the same donor save, controller settings and 28,800-tick measurement window. Each mod migration bound the donor file hashes to the staged three-mod snapshot. Between the arms, only the two namespaced copies of `layout_executor.lua` differed in the runtime mods. [Paired freeze and mod delta](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/20261201-loan-baseline-mod-snapshot/paired-replay-20261201-044041.json)

Both opening circuit loans delivered the nine-circuit bill and returned their transport-belt cells. Both arms selected sulfur at decision 12 and borrowed the inserter assembler at `(33.5,57.5)` for two advanced-circuit crafts. The control credited four crafts and restored the inserter 193 ticks after the recipe switch. One circuit needs 720 ticks on that assembler. The treatment replaced the sampled baseline of 146 with a native baseline of 149. Readbacks at 149 and 591 ticks after application showed zero credited crafts. The next poll showed one craft and ten circuits available. The runner verified delivery against its eleven-circuit bill and restored the inserter after 1,859 ticks. [Native reports and observed tags](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/20261201-loan-baseline-mod-snapshot/native-trigger-20261201-044041.json)

Both arms finished their window with strict C6 held after 38 control and 36 treatment decisions. Both produced and consumed zero red, green, blue and purple packs. The units, cgroups, owned PIDs, sockets and shared reservations were verified clear at 04:46 IST. The donor save hash still matched. This is native validation of the recipe change on copied worlds. Future affected runtimes need the rebuilt mod snapshot and matching Python runner. [Terminal receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/20261201-loan-baseline-mod-snapshot/terminal-replay-20261201-044041.json)

## 2026-12-01 04:32 IST — test the funded paired-mall continuation

The managed iron-stick mall build on historical seed 204102 spent 150.95 s in a construction wait while four furnished supports remained pending. Revision `e991163c` retains the selected exact placement, reservation, and deferred chest settings in the invocation journal. The offline replay reopened the journal and material ledger, verified the original placements with no second bill, and commissioned the cell after installation. The 100 integrated focused checks and the fast gate passed. [Regression](/home/miniship/.t3/worktrees/Factorio_Cursor_RL_Agent/feat-laya-weekly-struct-0b6bfe5d8f6d8458/tests/test_actionable_construction_wait.py) · [Historical terminal receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-retirement-yield-trace-1-20261130-235842/retirement-terminal-receipt.json)

The new seed 204102 diagnostic compares `fd6f82c1` with `e991163c` on the same C0 save and mods. The deadline is 07:01:58 IST. Reconcile both jobs with the stone and retirement cohorts at 07:26 IST. Native exposure is pending. [Frozen inputs](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-paired-mall-yield-pair-2-20261201-043158/freeze.json) · [Job ledger](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-paired-mall-yield-pair-2-20261201-043158/job-status.json)

The earlier shared-intermediate trial offered belt-fed production in all nine Miniship treatment jobs. It selected a shared row 403 times. In 346 cases the upstream plate source failed its capacity check, and the remaining 57 waited for planning or a source. None commissioned a row. The first copper-cable refusal in seed 204120 measured 3.75 copper plates per game second against a six-machine slice requiring 9, while the menu estimated 2.5 cable per second of combined consumer demand. Use that gap to distinguish upstream service from selection when testing a smaller belt-fed first slice. The six-machine gear study and paid MP4 continuation remain separate. [Shared-intermediate cohort](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-2125-c0-shared-intermediates-val-18-20261129-200439/job-status.json) · [First cable refusal](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-2125-c0-shared-intermediates-val-18-20261129-200439/arms/treatment/code/data/laya-saved-world/laya-miniship-2125-c0-shared-intermediates-val-18-20261129-200439/C0-treatment-s204120/evidence/decision-states.jsonl:276)

## 2026-12-01 04:27 IST — observe the stone routing and starter drain fixes

Opus 5.5 High reviewed 20 commits and reconciled two Haiku 5.5 High audits. In 16 traced jobs, 81 dips in free construction robots followed large submissions and recovered. Thirteen followed retirement. The only three unrecovered drops immediately followed stone retirement. The old order included its passive provider. Per-chest contents and robot cargo were unavailable. Longer routes, charging and generation remain hypotheses for other slow deliveries. [Root-cause review](/home/miniship/.t3/worktrees/Factorio_Cursor_RL_Agent/feat-laya-weekly-struct-0b6bfe5d8f6d8458/docs/handoffs/2026-12-01-laya-20-commit-root-cause-review.md)

Revision `744f1ab0` checks the native belt footprint and heading before choosing a straight collector prefix. The offline test reproduces the nine west-facing stone belts from seed 204101 and routes incompatible columns to existing growth handling. Revision `fd6f82c1` rechecks exact starter machinery, keeps a stocked passive provider serving logistics, and orders the empty chest after confirming storage room. The 109 focused collector checks and 132 focused retirement checks passed. The fast gate passed with two skips. Both Python revisions are frozen in fresh disposable runners. [Collector test](/home/miniship/.t3/worktrees/Factorio_Cursor_RL_Agent/feat-laya-weekly-struct-0b6bfe5d8f6d8458/tests/test_batch_prefix.py) · [Retirement test](/home/miniship/.t3/worktrees/Factorio_Cursor_RL_Agent/feat-laya-weekly-struct-0b6bfe5d8f6d8458/tests/test_recoverable_retirement.py)

The stone cohort matches seed 204101 on `8c31f104` and `744f1ab0`, with a deadline of 07:21:55 IST. The retirement cohort matches seeds 204102 and 204106 on `744f1ab0` and `fd6f82c1`, with a deadline of 07:00:56 IST. All arms use the same original starter save, 50 construction and 50 logistic robots, and ordinary funded production for further robots. Trace observers cover the two treatment seeds closest to the historical failures. Reconcile all six jobs at 07:26 IST. These are diagnostics under the existing adoption rule. [Stone freeze and jobs](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-stone-haul-heading-pair-2-20261201-042155/job-status.json) · [Retirement freeze and jobs](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-starter-drain-pairs-4-20261201-042556/job-status.json)

At the 04:47 IST check, the staged-retirement treatment for seed 204102 had stalled after 151 decisions at tick 378270 with strict C0 held. The observer verified its copper machinery order, separate provider order after the storage check, and native absence before district release. The copper provider's stocked interval was unobserved. The iron replacement remained in provisioning with zero replacement submissions, and the final steel attempts waited on that iron district. The historical stone retirement was unexercised in this arm. [Observer evidence](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/20261201-starter-drain-s204102-observer.md) · [Run ledger](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-starter-drain-pairs-4-20261201-042556/job-status.json)

## 2026-12-01 03:08 IST — reconcile the exterior anchor replay and yield for power

Seed 204106 on `55b499c5` closed at 01:14:49 IST with 405 decisions. Decision 17 chose green science, and all 59 science selections stayed on that chain. The predecessor had selected red. It refused the same gear power route 65 times beginning at decision 132, tick 366335, because all 252 medium-pole exits from `(92.5,23.5)` touched the copper claim. The revised run did not exercise the exterior-primary fallback. That route is still verified only with offline claim geometry. [Terminal comparison](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-power-anchor-trace-1-20261201-001250/power-anchor-terminal-receipt.json)

The revised seed acknowledged a different gear row at tick 563009. Decision 337 powered it through a big pole at `(8,-26)` and a medium pole at `(7.5,-27.5)`, acknowledged at 574467. Their full footprints cleared the retained terminal district claims. Decision 345 advanced past the native gear craft gate. Both runs passed strict C4 and C5 and failed C6a and C6–C9. The replay made 3,998 plastic and delivered 3,980, with five advanced circuits. The predecessor made 3,304 plastic and delivered 3,290, with one advanced circuit. The terminal windows differed. Both made and consumed zero packs and made zero MP4 progress. [Native and layout receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-power-anchor-trace-1-20261201-001250/power-anchor-terminal-receipt.json)

Decision 404 acknowledged the perimeter substation at `(19,-14)` at tick 660399. It remained pending after 150.94 s of polling with 39 allocatable substations, one assigned bot and zero idle bots. The full decision consumed 18,568 ticks and triggered the stall guard. Revision `8c31f104` uses the existing diagnostic yield for acknowledged power bridges and binds the exact plan to the consumer in the invocation journal. Retry observes the original ghosts before routing or rebilling, and completion requires positive generation on the exact pole. In the offline regression the decision and retry each yielded in under 10 simulated seconds. The original single order survived journal reopen and completed after the fixture installed and energized its substation. The 103 focused checks and fast gate passed with two skips in the latter. Native validation needs a fresh frozen Python runner. [D404 regression and timing receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-power-anchor-trace-1-20261201-001250/power-anchor-terminal-receipt.json) · [Regression source](../../tests/test_actionable_construction_wait.py)

The post-deadline check verified all owned units inactive, all recorded coordinator, runner and engine PIDs gone, and all listeners and reservations clear. The replay owned game/RCON `50329/39249`. The predecessor's RCON `32769` was reused by the separate seed 204101 ready-growth engine PID 3483266. That run stopped on a missing observation file after decision 215's power acknowledgement and released the port too. The retirement replay already recorded the related paired-mall wait. Seed 204101's earlier stone extension is separately reproducible from retained plans. The foundation acknowledgement at 361542 placed nine west-facing belts at `x=50.5–58.5, y=-79.5`. Decision 120 submitted east-facing placements on the same tiles and the native report at 374461 refused all nine with direction mismatch. The archived `7152f26c` reference and matched adoption rule still apply. The paid MP4 and six-machine gear tracks keep their own acceptance conditions. [Cleanup and stone heading trace](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-power-anchor-trace-1-20261201-001250/power-anchor-terminal-receipt.json) · [Ready-growth runner exit](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-ready-growth-trace-1-20261201-000457/logs/C0-trace-s204101.log) · [Adoption rule](laya_variants/README.md)

## 2026-12-01 02:50 IST — retirement yield and dedicated gear routing

Seed 204102 on `895603e0` closed at 00:51:50 IST after 447 decisions. Decision 441 at tick 595748 received five native deconstruction acknowledgements at tick 595813 and yielded after 1.174 s and 151 ticks. Decision 442 at tick 595941 received two at tick 595968 and yielded after 0.459 s and 65 ticks. The predecessor's decision 304 at tick 537721 received five at tick 537786 and one at tick 545272 within 124.22 s and 14,917 ticks. The revised runner selected other work after decision 442. Both ledgers ended `retiring` with healthy replacement furnaces. The last exact revised readback had two targets outstanding. Physical release remains unverified. [Native orders and timings](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-retirement-yield-trace-1-20261130-235842/retirement-terminal-receipt.json)

The revised final poll at tick 615716 held C0/C2/C4/C5/C6a/C6, with 20 advanced circuits and one productivity module. Its predecessor held C0/C2/C4/C5 and made 16 red packs. The revised run made zero packs. Both had zero labs, zero pack consumption and zero MP4 gain. The revised sulfur draft used the opening petroleum header and was short one passive-provider chest. Neither run exercised sulfur coexistence. The terminal check at 02:47 IST verified all three scoped units, cgroups, coordinator/runner/engine PIDs, listeners and reservations released, including the intervening 204106 exterior-anchor replay. That replay held C0/C2/C4/C5 and did not exercise the fallback. [Terminal and lifecycle receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-retirement-yield-trace-1-20261130-235842/retirement-terminal-receipt.json)

At decision 89, tick 337474, the dedicated gear draft crossed 25 tiles reserved by copper. Copper subsequently installed three belts with matching prototypes and different headings. The draft hit the readback fence 49 times. Revision `b92433cb` routes new dedicated packets around district claims and releases a displaced draft and its bill when the dispatch journal is clear. Offline replay of the retained geometry released the draft with zero submissions and planned 133 actions with zero claim overlap. Revision `8f06218e` preserves the rail bill's raw-stone shortage without offering a craft the deterministic builder cannot perform. The 162 focused checks passed. The fast gate collected 2,216 cases with two skips. [Dedicated route replay](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-retirement-yield-trace-1-20261130-235842/dedicated-district-replay.json)

The terminal decisions in 204102 and 204106 exceeded the 18,000-tick stall window while polling funded, covered construction with assigned bots. The 204102 wait concerned four supports for an iron-stick mall prerequisite. The 204106 wait concerned a substation. The traces leave the delivery delay unresolved. A fresh frozen Miniship runner is needed for native gear-route validation. The reused-seed comparison is diagnostic. The archived `7152f26c` reference and matched adoption rule still govern comparison. The paid MP4 continuation and six-machine gear study retain their own evidence and acceptance conditions. [Terminal wait diagnostics](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-retirement-yield-trace-1-20261130-235842/retirement-terminal-receipt.json) · [Adoption rule](laya_variants/README.md)

## 2026-12-01 01:27 IST — observe a restored C6 factory on Miniship

Seed 97102 restored strict C6 and its saved ownership at tick 528350. The measurement-only run reached its tick limit after 40 traced decisions. At the final poll C6 held. Six labs recorded zero chemical science produced or consumed. Two existing poles blocked all eight requests for the 18-furnace iron layout before submission. A native screenshot and census located both poles on the obstructing footprints. [Reload receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-gui-c6-trace-s97102-20261201-012201/results/reload.json) · [Iron footprint view](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/miniship-gui-s97102-20261201-1NSLmE/factory-iron-footprints.png)

Stone decision 24 dispatched 12 new ghosts at tick 545981. The later GUI snapshot showed all six new drills installed and waiting for destination space. All six stone furnaces held full outputs. The operation returned `untyped_stuck`. Preserve installed expansion state, record output backpressure, and check the downstream sink before selecting more mining capacity. [Trace and native census](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/miniship-gui-s97102-20261201-1NSLmE/trace-to-visual-receipt.json) · [Stone collector and refinery view](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/miniship-gui-s97102-20261201-1NSLmE/factory-stone-service.png)

Sulfur decision 12 entered the advanced-circuit prerequisite at the borrowed inserter cell. Maintenance credited four circuit crafts during the 190 ticks between the native recipe change and restoration. One advanced circuit needs 720 ticks on that assembler. The recorded lifetime baseline was sampled before the recipe change. Replay the exact invocation with intervening inserter crafts and verify completion against a baseline taken at native recipe change. A separate circuit loan earlier in the same run verified four real crafts and fulfilled its bill. [Sol visual and trace review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/miniship-gui-s97102-20261201-1NSLmE/visual-and-trace.md)

The first launch stopped at argument validation and released its reservation. The corrected run and owned GUI closed. The engine, sockets and reservation cleared, the display returned to 1280×720 at 60 Hz, and the no-sleep lock was verified. [Run cleanup](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/miniship-gui-s97102-20261201-1NSLmE/run-cleanup.json) · [Desktop cleanup](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/miniship-gui-s97102-20261201-1NSLmE/desktop-cleanup.json)

## 2026-12-01 01:00 IST — trace seed 204101 with a separate GUI

The original traced C0 run held strict C4. It acknowledged a science power-pole ghost, then lost a construction census and its next observation file during a GUI join. A replacement with the client already connected exited on an empty plastic-line reply during Python initialization. Both failures were scoped to disposable worlds. The retained logs do not isolate the RCON failure mechanism. [Original trace review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/miniship-gui-s204101-20261201-1EZIIP/inspection.md) · [Replacement startup traceback](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-gui-continuation-s204101-20261201-005059/results/runner.log)

The GUI recovered the tick-478946 save. A headless measurement run used the recovered save and frozen revision with fresh controller state. Decision 6 submitted nine iron-starter ghosts following its power hookup. A copied native snapshot showed two new furnaces with 30 completed products each, alongside an inherited six-furnace row with three furnaces blocked on full output. Use the inherited row and ownership state to distinguish this fresh-controller result from an exact restart. The original oil route was working. Its 151.6-second operation used 1.7 seconds of runner-thread CPU and spent most of its elapsed time on construction waits. [Trace-to-visual receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/miniship-gui-s204101-20261201-1EZIIP/trace-to-visual-receipt.json) · [Oil screenshot](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/miniship-gui-s204101-20261201-1EZIIP/factory-oil.png) · [Job ledger](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-gui-layout-trace-s204101-20261201-005422/job-status.json)

The 1080p review verified the planned crude and petroleum headers, the coal belt into plastic, and the science power pole installed in the reopened copy. The observer identified output backpressure on one bank of the inherited iron row. Measure lane contents and provider uptake under sustained demand before adding capacity. [Observer review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/miniship-gui-s204101-20261201-1EZIIP/visual-and-trace.md)

The GUI closed at 01:00 IST. The display returned to 1280×720 at 60 Hz and the no-sleep lock was verified. The headless run closed at 01:02 IST after 21 decisions at the game-tick limit. The final native poll held C4 and C5 with C6 failed. The engines, sockets and reservations for these three attempts cleared. [Desktop receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/miniship-gui-s204101-20261201-1EZIIP/desktop-cleanup.json) · [Run cleanup](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/miniship-gui-s204101-20261201-1EZIIP/run-cleanup.json)

## 2026-12-01 00:13 IST — reconnect a science row from an exterior power pole

Both district power replays closed as gameplay stalls. Both held strict C3, C4 and C5 at the final poll. Seed 204101 verified the revised copper bridge, and seed 204106 powered and ran six stone replacement furnaces. The latter selected no copper expansion. The old unit, all owned PIDs and reservations cleared. The ready-growth replay then reused RCON port 32769 and released it at exit. [Terminal receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-power-claims-trace-2-20261130-232013/power-claims-terminal-receipt.json) · [Post-deadline check](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-power-anchor-trace-1-20261201-001250/power-anchor-terminal-receipt.json)

Seed 204106's first of 65 `power_route_unavailable` outcomes occurred at decision 132, tick 366335, while powering the iron-gear-wheel row for red science. The source pole at `(92.5,23.5)` had all 252 possible medium-pole exits within the retained copper claim. Revision `55b499c5` retries from an exterior pole on the primary generating network. The offline route clears the claims. Exact live selection, funding and production remain the targets of a fresh traced Miniship run. All 138 focused tests and the fast gate passed. The deadline is 02:42:50 IST with reconciliation at 02:47 IST. [Freeze](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-power-anchor-trace-1-20261201-001250/freeze.json) · [Status](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-power-anchor-trace-1-20261201-001250/job-status.json) · [Focused tests](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-power-anchor-trace-1-20261201-001250/focused-tests.log)

## 2026-12-01 00:05 IST — preserve ready refinery work across phase changes

On seed 204101, the two copper-extension operations acknowledged 15 pole placements that all cleared the dispatch-time district claims. The second operation built the mine packet and reached the 6→12 refinery growth bill, which was two splitters short. Decision 90 moved to C3 and dropped the copper extension option. By decision 92, tick 341648, the ledger held the full bill, including two splitters. At decision 136 the same bill was still held and the dedicated electronic-circuit packet wanted four splitters with three available. The completed copper cutover remains unverified. [Job ledger](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-power-claims-trace-2-20261130-232013/job-status.json) · [Exact menu and bill replay](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-power-claims-trace-2-20261130-232013/s204101-ready-growth-menu-replay.json)

Revision `51a14ab4` keeps the ordinary legal extend alternative available when its existing refinery growth bill is ready, recording the observed bill state in the option. Offline replay restores the option at decisions 92 and 136, while the still-unfunded bill at decision 90 leaves it absent. The policy can choose the option and the executor rechecks the plan. All 182 focused tests and the fast gate passed. The fresh diagnostic seed is queued behind the power cohort's physical cleanup in Miniship. Its hard deadline is 04:34:57 IST, with reconciliation at 04:38 IST. [Frozen inputs](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-ready-growth-trace-1-20261201-000457/freeze.json) · [Job ledger](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-ready-growth-trace-1-20261201-000457/job-status.json) · [Fast gate](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-ready-growth-trace-1-20261201-000457/fast-gate.log)

## 2026-11-30 23:59 IST — yield while bots retire the starter

Seed 204102 completed its shared opening oil transaction. It finished with 2,862 plastic bars produced and 2,842 delivered, strict C4 and C5 held, and zero blue packs made or consumed. Neither the dedicated petroleum refinery nor deferred sulfur was selected, so the original sulfur fault remains unexercised. The unit, engine, listener pair and reservation cleared. [Terminal receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-sulfur-ownership-trace-1-20261130-230644/sulfur-terminal-receipt.json)

Decision 304 entered stone-brick retirement at tick 537721. Two deconstruction orders were acknowledged during the same operation and 121 seconds went into bot polling. The whole operation took 124.22 wall seconds and 14,917 game ticks, leaving one unidentified exact target. Revision `895603e0` yields after one immediate readback in the operation session and keeps persisted retirement eligible until native absence verifies release. All 125 focused tests and the fast gate passed. The new traced seed 204102 is frozen under the shared Miniship gate. Its deadline is December 1 at 02:28:42 IST and its terminal check is at 02:32 IST. [Replay freeze](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-retirement-yield-trace-1-20261130-235842/freeze.json) · [Job ledger](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-retirement-yield-trace-1-20261130-235842/job-status.json) · [Fast gate](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-retirement-yield-trace-1-20261130-235842/fast-gate.log)

## 2026-11-30 23:20 IST — preserve refinery footprints and close the paid electronics pair

In seed 204101, a copper-expansion roboport bridge acknowledged a big pole at `(96,-82)` across the existing copper growth reservation. In seed 204106, a copper mine connection acknowledged two poles on exact belt tiles in the recorded stone-brick foundation, while that foundation was still unfunded. Both collision paths reproduced through the default session with mocked native surveys. Revision `a7ce25cd` always binds the scoped district ledger to the power router. Both regressions now produce bridges whose full pole footprints clear the claims. All 146 focused tests and the fast gate passed. The two disposable seeds have a December 1 01:50:13 IST deadline and 01:54 IST terminal check. Actual routing and native refinery service remain the validation targets. [Replay freeze](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-power-claims-trace-2-20261130-232013/freeze.json) · [Job ledger](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-power-claims-trace-2-20261130-232013/job-status.json) · [Focused tests](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-power-claims-trace-2-20261130-232013/focused-tests.log)

The paid electronics diagnostic finished both arms of its 7,200-tick and 21,600-tick windows, releasing the four units, engines, slots and listener pairs. The treatment paid for and installed one extra assembler through the original output belt. Over 21,600 matched ticks, buffer-adjusted delivery to advanced circuits was 304 control and 496 treatment. Native output was 148 and 241 advanced circuits, then six and eight productivity modules. Both made 18 purple packs, consumed 11 of each required pack and gained 11.88 MP4 units. At the last readback, the purple assembler had rails and furnaces but zero modules buffered. Only the first of three module assemblers crafted, and the other two had at most one of the five required advanced circuits. The next paid experiment needs to increase sustained advanced-circuit delivery into the module row and account for its sibling consumers. The paid and C0 results remain diagnostic. [Control delivery](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-paid-electronics-long-control-20261130-231743/results/delivery-summary.json) · [Treatment delivery](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-paid-electronics-long-treatment-20261130-231743/results/delivery-summary.json) · [Paid construction](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-paid-electronics-long-treatment-20261130-231743/results/production-outcome.json)

## 2026-11-30 23:12 IST — test paid electronic-circuit delivery

Revision `68d28893` checks supplemental feeds against acknowledged row packets. Unfunded drafts retain their route reservations. The saved paid advanced-circuit row contained 13 acknowledged machines and a two-machine draft. The old guard refused the row before observing the endpoints. The regression now verifies one submission across a lost response and retry with the draft intact. All 63 focused tests and the fast gate passed. [Feed regression](/home/miniship/.t3/worktrees/Factorio_Cursor_RL_Agent/feat-laya-weekly-struct-0b6bfe5d8f6d8458/tests/test_dedicated_science.py:513) · [Fast gate](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-paid-electronics-treatment-20261130-231143/results/fast-gate.log)

A separate two-arm paid diagnostic uses the same tick-2249250 save with fresh control and treatment runners under the Miniship shared gate. Treatment preflights one extra dedicated electronic-circuit assembler against the inherited iron and cable inputs, original circuit outlet and exact advanced-circuit intake. Both arms sample the same 7,200 ticks through the module row, purple consumption and MP4. The deadline is 23:21:43 IST. [Control freeze](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-paid-electronics-control-20261130-231143/freeze.json) · [Treatment freeze](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-paid-electronics-treatment-20261130-231143/freeze.json)

## 2026-11-30 23:07 IST — close the stock-gate replay and recover the shared oil row

Seed 204106 used the cached file fallback twice. Both gate changes had one durable returned submission and verified native readback, followed by 106 and 47 further acknowledged layouts. Seed 204101 verified a first-use file report and did not select another eligible raise. Both runs completed and released their slots. They recorded zero uncertain submissions and zero global readback fences. Both missed final C6 and consumed zero packs. Two copper power bridges preceded repeated refinery collisions, and the 204106 stone-brick refusal recurred 144 times. [Terminal ledger](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-stock-gate-trace-2-20261130-212355/job-status.json) · [Native stock-gate report](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-stock-gate-trace-2-20261130-212355/arms/trace/code/data/laya-saved-world/laya-miniship-c0-stock-gate-trace-2-20261130-212355/C0-trace-s204106/server/script-output/factorio_mod/layout_reports/layout_645914.json)

In seed 204102's prior trace, four owned opening refineries faced south. A dedicated petroleum refinery at `(-272.5,-105.5)` entered the same-recipe lookup, so the combined layout had no valid transform and fell back to wrong north-facing header tiles. Revision `2f80bb5e` scopes recovery to the opening transaction and requires the entire recorded row to stand. The exact-geometry regression and 134 focused tests passed, including native Factorio 2.1.25 fluid-network checks. The fast gate passed 2,214 with two skips. The new disposable seed is admitted and tracing. Its deadline is December 1 at 01:36:44 IST, with reconciliation at 01:40 IST. Native sulfur and downstream lab results are pending. [Opening plan](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-route-fix-trace-3-20261130-115651/arms/trace/code/data/laya-saved-world/laya-miniship-c0-route-fix-trace-3-20261130-115651/C0-trace-s204102/server/logs/oil-transactions/12df620c408dede8e96bfa30eed12592a2db8eeec5b8d7be0db05df3917c8cbe.json) · [Replay freeze](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-sulfur-ownership-trace-1-20261130-230644/freeze.json) · [Tests](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-sulfur-ownership-trace-1-20261130-230644/focused-tests.log)

## 2026-11-30 21:24 IST — fix stock-gate dispatch and start two traced replays

All three prior routing replays held strict C4, C5 and C6 at the final poll, with zero science packs consumed. Seed 204102 exercised the owned perimeter-pole hookup. Seeds 204101 and 204106 reached a new stock-gate failure at ticks 574487 and 606979. Their cached inline fallback re-entered the public file method after the outer invocation journal had marked its own dispatch uncertain. The inner guard stopped the command before it reached Factorio. The resulting records blocked later actions with 171 and 154 `readback_required` outcomes. [Terminal ledger](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-route-fix-trace-3-20261130-115651/job-status.json) · [204101 trace](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-route-fix-trace-3-20261130-115651/arms/trace/code/data/laya-saved-world/laya-miniship-c0-route-fix-trace-3-20261130-115651/C0-trace-s204101/evidence/python-process-trace.jsonl:1038) · [204106 trace](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-route-fix-trace-3-20261130-115651/arms/trace/code/data/laya-saved-world/laya-miniship-c0-route-fix-trace-3-20261130-115651/C0-trace-s204106/evidence/python-process-trace.jsonl:1242)

Revision `88debf75` routes both layout methods through a private file dispatcher when collecting a file-backed acknowledgement. The regression reopens the durable journal after two commands and recovers both acknowledgements. All 70 focused tests passed, and the fast gate passed 2,214 with two skips. Both new Miniship worlds are running and writing Python traces on the same starter, engine, mod and policy inputs. They were admitted through the shared gate with dynamic ports. The deadline is 23:53:55 IST, with terminal reconciliation scheduled for 23:57 IST. Live verification requires the cached fallback to execute, one acknowledgement per command and a later successful dispatch. This reused-seed diagnostic precedes matched validation. [Frozen inputs](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-stock-gate-trace-2-20261130-212355/freeze.json) · [Job ledger](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-stock-gate-trace-2-20261130-212355/job-status.json) · [Fast gate](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-stock-gate-trace-2-20261130-212355/fast-gate.log)

The earliest retained sulfur-header fault in seed 204102 occurred at decision 384, tick 641206. It submitted zero plans. Trace the refinery ownership and its standing petroleum connection before changing the layout. The paid C7/C8 checkpoint already verified blue and purple consumption. Its next throughput measurement is electronic-circuit delivery to the advanced-circuit row, followed by productivity-module crafts, purple pack consumption and MP4 research gain. [Sulfur invocation](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-route-fix-trace-3-20261130-115651/arms/trace/code/data/laya-saved-world/laya-miniship-c0-route-fix-trace-3-20261130-115651/C0-trace-s204102/server/script-output/operation-invocations-a9435a152dea3a761bca/3972cbeb5c0d4e29b8a5489dfc4bd410.json)

## 2026-11-30 11:57 IST — route refinery power through the owned district edge

Revision `5cc50b92` connects the first refinery through an installed perimeter pole on the original anchor's native network. The bridge preserves the saved growth and haul claims, yields for pending owned poles, and verifies the original anchor against live generation after the connection. The seed 204102 offline replay used the recorded layout and simulated native surveys. It selected the owned pole at `(-59.5, -17.5)` and planned two big poles outside all 4,259 reserved tiles. All 156 focused tests and the fast gate passed. [Power replay](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/miniship-python-trace-20261130-110859/s204102-refinery-power-replay.json)

Three fresh traced Miniship replays for seeds `204101, 204102, 204106` are frozen on the three routing fixes. They retain the starter, mods, policy and clock settings from the five-run diagnostic. The new unit is active and waiting for that cohort's physical cleanup before admission. The new deadline is 16:56:51 IST. Native verification needs the corresponding failure paths to be exercised again. [Frozen follow-up](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-route-fix-trace-3-20261130-115651/freeze.json) · [Status ledger](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-route-fix-trace-3-20261130-115651/job-status.json)

## 2026-11-30 11:37 IST — protect the shared haul from dedicated science siting

On traced seed 204106, decision 55 saved the 132-action iron haul. Decision 76 acknowledged a dedicated drill at `(17.5, -4.5)` across three reserved haul tiles. Decision 77 mistook it for the shared source and decision 78 found the physical obstruction after returning to the original source. Dedicated feedstock placement now reads the scoped district ledger and rechecks unfunded drafts against newly reserved tiles before dispatch. The exact drill footprint was refused offline with the retained reservation. All 100 focused tests and the fast gate passed. The fix needs a fresh Miniship runner for native validation. [Recorded claims and replay](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/miniship-python-trace-20261130-110859/district-placement-replay.json)

On traced seed 204102, decision 55's own power bridge placed the pole at `(-40, -14)` that blocked its 6→12 expansion at decision 115. The saved reservation covers all four pole tiles. Applying the full district keepout to the power hookup also blocked all 49 geometric medium-pole anchors in the simulated survey at `(-48.5, -25.5)`. A power recheck needs to preserve the expansion footprint while finding a legal connection to the district's own anchor. The current frozen cohort continues collecting evidence.

## 2026-11-30 11:29 IST — keep dedicated drills out of shared mine discovery

The traced seed 204101 reserved a copper refinery route from `(89.5, -39.5)` at decision 32. The executor acknowledged the dedicated drill at `(60.5, 22.5)` and its belt after decision 37. At decision 40, tick 281897, the shared planner classified that drill as an incomplete mine at `(64.5, 24.5)` and the reserved-route guard refused the new source with zero submissions. The operation session now excludes drills with recorded dispatch ownership before physical verification, including pending replacements. Dedicated feeds still require their physical verification before use. The offline replay reproduced the refusal with ghost and installed unpowered hardware. Both cases kept the original source and exact 56-action route with the fix. All 52 focused tests and the fast gate passed. The running trace cohort uses its own frozen revision. Native validation of the fix requires a fresh Miniship runner. [Recorded decisions and replay](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/miniship-python-trace-20261130-110859/s204101-decision40.json)

## 2026-11-30 11:11 IST — launch five traced Miniship runs

Five disposable C0 worlds are running on frozen `86f90079` with Python tracing and the same Factorio 2.1.25 starter, mods and dedicated-science variant. Seeds `204101, 204102, 204105, 204106, 204107` target policy and C6 routing, oil and plastic, ore readback, copper foundation retries, and science source ownership. All five produced live Python traces joined to a decision, operation invocation and native executor acknowledgement. Each has one read-only GPT-6.2 Sol observer assigned an initial diagnostic window of up to 15 minutes. The shared admission gate controls the cohort. Its hard deadline is 14:08:59 IST. The profiled replays diagnose execution on previously observed seeds. [Frozen inputs](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-python-trace-5-20261130-110859/freeze.json) · [Launch verification](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-python-trace-5-20261130-110859/python-trace-launch.json) · [Observer bindings](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-python-trace-5-20261130-110859/python-trace-observers.json)

The fast gate passed. Tracing is enabled in the frozen process at startup. The existing mod receipts provide Lua executor evidence and separate native readback confirms installation or production. Starship has no role in these runs. Paid MP4 scaling and the six-machine gear study retain separate acceptance rules. [Trace format and join keys](Laya_Clean_Runner.md#operation-and-evidence)

## 2026-11-30 10:29 IST — route new Factorio work to Miniship

Use Miniship for all new Factorio runs, retries, continuations and backfill until the operator explicitly restores Starship admissions. Starship had zero active and queued worlds at the switch. Its scheduler holds admissions at zero without expiry. The shared queue routes new cohorts to Miniship. Use Miniship's shared admission lock for the next paid C7/C8 circuit-feed trial. [Shared queue policy](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/laya-loop/queue.json)

## 2026-11-30 10:39 IST — reconcile the Starship funded-dispatch replay

All 18 planned jobs and nine pairs for `204100–204108` reconciled to a 208-record journal and 18 fresh native terminal polls. Admissions ran from November 29 at 23:58:57 to November 30 at 01:05:03 IST, ahead of the 08:27:14 full-window cutoff. The coordinator completed at 01:46:21 IST. Direct SSH after the 10:27:14 deadline verified the inactive unit, all 19 recorded PIDs absent, all 36 ports clear and all 18 reservations released. Peak occupancy was 12 reservations and wall throughput was 10.06 jobs per hour. All 18 runs stopped as gameplay stalls. The freeze matched on starter, engine, mods, policy and predicate. This was a within-Starship diagnostic replay of the earlier Miniship seed block. The separate Miniship historical comparison normalized only the evaluator on its control and kept the original `7152f26c` archive intact. [Matched terminal ledger and cleanup](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/c6-regression-20261129-pk88vF/starship-c6-post-deadline.json)

Strict C6-v4 ever and fresh final was 0/9 control versus 1/9 treatment. Seed 204101 was the only strict C6 success, with 44 new advanced circuits and one new productivity module at the final poll. Strict C4 and C5 each went from 1/9 to 2/9 ever and final, with four versus five unknown final C5 evaluations. Earlier C2 and C3 fell from 8/9 to 7/9 and 5/9 to 3/9. The arms made 74 versus 45 advanced circuits and 48 versus 32 red packs, and consumed zero packs. Typed faults fell from 35 to 8, including 25 versus 3 source-readback events. The treatment added one untyped stone-refinery full-output refusal. The retrospective sampling and earlier-service regressions keep adoption and the 102-job continuation on hold. [Per-pair outcomes and native counters](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/c6-regression-20261129-pk88vF/starship-c6-post-deadline.json) · [Adoption rule](laya_variants/README.md)

The first reproducible treatment fault by wall clock appeared on seed 204106 at decision 54, tick 268173. Its unfunded copper foundation reserved the 66-action route from `(89.5, -39.5)`. A retry selected `(64.5, 24.5)` for the same refinery and hit `bootstrap_lifecycle_conflict` twice with zero submissions. The original route later received executor acknowledgement, and the same conflict recurred five times in the later coal validation. An offline replay reproduced both refusals and recovered the original route. The first typed bug by game tick was seed 204105's dedicated coal readback at tick 251513. The frozen message combined missing ore and a mismatched outlet, and the retained receipt cannot determine which condition occurred. On the bound observer seed 204107, the distinct resited copper source was acknowledged, the owned red row verified three crafts and the final native sample recorded 16 red packs. No runtime action was required. Any new retry validation uses Miniship. Paid MP4 circuit-feed scaling and the six-machine common iron study retain their own acceptance criteria. [Failure, replay and craft receipts](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/c6-regression-20261129-pk88vF/starship-c6-failure-trace.json) · [Observer binding](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/c6-regression-20261129-pk88vF/validation-observers.json)

The operator closed the preceding campaigns on both hosts on November 29. Miniship's nine stages retained ten completed jobs, three interrupted attempts and 599 cancellations before launch. Starship's final grid stage retained nine completed jobs and three interrupted attempts. The two spectator clients also closed. [Miniship closure receipt](../../data/laya-orchestration/overhaul-20261129_helper_runs/miniship-pre-overhaul-stop.json) · [Starship closure receipt](../../data/laya-orchestration/weekly-structural-20261128/post-observation/starship-2125-c0-native-grid-tail-12-20261129/cutoff-cleanup-receipt.json)

## 2026-11-30 09:06 IST — reconcile the Starship coal validation after deadline

The 200-record journal reconciled all 18 jobs and nine pairs for `204100–204108`. All jobs were admitted by 03:18:35 IST, ahead of the 06:54:03 full-window cutoff. The coordinator closed at 04:36:30, ahead of the 08:54:03 deadline. The direct post-deadline check found the unit inactive with no live cgroup, coordinator PID 1952851 and all 18 exact engine PIDs gone, all 36 ports clear, and all 18 reservations released. The cohort finished 17 gameplay stalls and one tick-window exit at 10.55 jobs per wall hour. The frozen arm hashes verified and the only code differences were in the coal discovery, retirement and construction paths. [Matched terminal ledger](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/c6-coal-isolated-20261130-vz3K8F/terminal-post-deadline.json) · [Cleanup and hash checks](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/c6-coal-isolated-20261130-vz3K8F/post-deadline-verification.json)

Strict C4 ever and fresh final rose from 1/9 control to 5/9 treatment. Strict C6 ever and fresh final rose from 1/9 to 3/9. Seeds 204100, 204101 and 204102 held C6 only in treatment, and 204107 held it only in control. Strict C5 held in 1/9 versus 5/9, with six and two unknowns respectively. Treatment made 24 blue packs across the cohort. Both arms consumed zero packs and reached zero strict C7, C8 or C9 passes. Typed fault events were 22 versus 36, including 10 versus 19 sulfur petroleum header faults. Untyped events were zero versus 103, of which 102 came from repeated oil-refinery siting refusals on treatment seed 204105. The retrospective diagnostic stays below the continuation gate. The archived `7152f26c` reference is intact. The Miniship corridor, paid MP4 and six-machine gear results retain their own denominators. [Strict pair outcomes and fault counts](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/c6-coal-isolated-20261130-vz3K8F/terminal-post-deadline.json) · [Adoption rule](laya_variants/README.md)

Control recorded 130 typed coal construction waits with zero observed nearby ghosts across six jobs. Its runner logs recorded 139 zero-ghost waits across eight jobs, including 107 at the dedicated drill's inferred output. Treatment recorded zero in both sources and logged 216 orphan skips across five jobs. Both arms submitted separate dedicated science coal plans in seven jobs. The shared haul passed installed readback in one control and seven treatments. Native plastic service verified delivery from the shared collector in one and five, respectively. Two treatment jobs had installed hauls with no verified shared consumer service. Seed 204108 went from 25 zero-ghost control waits to an installed shared haul from `(-325.5, 12.5)` and 4,880 plastic bars made, with a provider delivery delta of 4,804. Per-collector coal item counts and rates are unavailable. [Decision, installation and service trace](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/c6-coal-isolated-20261130-vz3K8F/native-coal-trace.json) · [Ghostless log and haul audit](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/c6-coal-isolated-20261130-vz3K8F/native-coal-log-reconciliation.json)

Starship climbed from an 11-slot target to 17, its observed peak. Four consecutive samples from 03:19:47 to 03:22:48 covered all 17 worlds with no scheduler constraints. During those samples, temperature was 61–69°C, available memory was 14.70–14.92 GiB, normalized p95-tail UPS was 59.31–59.44 and aggregate measured UPS was 2,032–2,034 at the cohort's 2× speed. The queue was empty at 17, so the configured limit of 20 remains unmeasured. The active scheduler still publishes a fresh 17-slot idle gate. Lifecycle checks are complete. [Measured occupancy and host gate](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/c6-coal-isolated-20261130-vz3K8F/post-deadline-verification.json) · [Current gate readback](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/c6-coal-isolated-20261130-vz3K8F/native-coal-log-reconciliation.json)

## 2026-11-30 07:49 IST — reconcile the Miniship corridor validation after deadline

The 200-record journal matched all 18 planned jobs and nine seed pairs for `205000–205008`. Hashes verified the frozen inputs and both arms. The arm diff contains only `orchestrator/bootstrap_district.py`. All jobs were admitted by 03:27:38 IST, ahead of the 05:40:19 full-window cutoff. The coordinator closed at 05:07:56, before the 07:40:19 deadline. The post-deadline check found all 18 recorded engine PIDs and coordinator PID 2197467 gone, all 36 ports clear, all 18 reservations released, and the unit inactive with no live cgroup. Fifteen gameplay stalls and three tick-window exits account for the 18 completed jobs. Peak occupancy was 18 owned slots, with 10.39 jobs per wall hour from first admission to last reap. [Post-deadline ledger](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/c6-refinery-corridor-20261130-UxzCHH/terminal-post-deadline.json)

All 18 logs retained a fresh end-of-run strict poll. Control versus treatment earned and held C4 in 7/9 each. C6 ever was 6/9 in each arm and fresh final was 5/9 versus 6/9. Seeds 205003 and 205004 held C6 only in treatment, 205002 only in control. Earlier final C2 was 9/9 versus 8/9, C3 was 7/9 each, and C5 was 6/9 each with two unknowns per arm. Last native polls counted 35,828 versus 36,106 newly made plastic bars and 853 versus 997 advanced circuits. Median runner wall time was 89.7 versus 72.4 minutes across mixed stop reasons. Control logged five typed events and 18 untyped events. Treatment logged 15 and 26, including 13 belt-route refusals and one power connection failure. The frozen contract is retrospective and the result did not clear the continuation gate. The `7152f26c` archive is intact. [Pair, earlier-service and fault evidence](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/c6-refinery-corridor-20261130-UxzCHH/terminal-post-deadline.json) · [Adoption rule](laya_variants/README.md)

Iron corridor refusals numbered 301 across nine controls and 368 across seven treatments. At 6→12 the refusals affected 7/9 controls and 3/9 treatments, with 188 and 168 events respectively. At 6→18 they affected 2/9 and 4/9, with 113 and 200 events. Each of the 669 refusals matched a distinct finished invocation with zero submissions. Poles and a steel-feed splitter were the observed iron obstacles. The arms had unequal retained windows and exposure to both sizes. Seed 205001 alone accounted for all 230 control and 348 treatment stone refusals, with a big pole at `(84, -82)` in both arms. Treatment seed 205002 still hit the 6→18 iron obstruction. The later saved-growth reservation fix is outside this freeze. [Corridor decisions and invocation checks](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/c6-refinery-corridor-20261130-UxzCHH/terminal-post-deadline.json)

Each arm recorded four acknowledged copper cutovers across three jobs. Five of the eight operations returned after post-cutover service checks. Three ended in a coverage wait after acknowledgement. Treatment seed 205004 went from six to 12 and then 24 owned furnaces, with live production read back after the first extension. Starship coal ownership, paid MP4 progression, and the six-machine gear study remain separate. [Cutover status](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/c6-refinery-corridor-20261130-UxzCHH/terminal-post-deadline.json) · [First verified copper expansion](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-2125-c0-refinery-corridor-val-18-20261130-032019/arms/treatment/code/data/laya-saved-world/laya-miniship-2125-c0-refinery-corridor-val-18-20261130-032019/C0-treatment-s205004/logs/laya-runner.log:1436)

## 2026-11-30 06:40 IST — close the isolated C6 validations and trace the MP4 feed

Both isolated cohorts finished all 18 planned jobs and closed their 72 owned listeners. Miniship's corridor treatment held strict C6 in 6/9 versus 5/9 controls, with C4 at 7/9 and C5 at 6/9 in each arm. Starship's coal treatment held C6 in 3/9 versus 1/9 and C4 in 5/9 versus 1/9. Miniship treatment logged 15 typed events versus five. Starship treatment logged 36 versus 22. Both cohorts fell short of the existing adoption gate. The historical `7152f26c` comparator remains archived. [Miniship pair ledger](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/neon-phase2-20261130-aXnJL3/miniship-terminal.json) · [Starship pair ledger](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/neon-phase2-20261130-aXnJL3/starship-terminal.json)

Miniship seed 205002's coal fallback identified a drill at `(40.5, -73.5)`. The stone-brick foundation's exact plan funded that drill at tick 352123, and the construction readback verified the stone invocation installed at tick 356373. The coal operation first waited at tick 374064 and repeated the wait 13 times. The nearby ghosts lacked drills in stock. Their exact positions and ownership remain unknown. The next coal repair needs to distinguish acknowledged mining ownership from the currently reported native mining target. [Coal provenance](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/neon-phase2-20261130-aXnJL3/coal-drill-provenance.json)

In the paid MP4 world, a 7,200-tick continuation with zero placements recorded 120 electronic-circuit crafts, 48 advanced-circuit crafts, one productivity-module craft, three purple packs made and three of each required pack consumed. Research rose by 2.753 of 2,000 units. At every sample, 8–11 of 13 advanced-circuit assemblers were short of electronic circuits. All 13 had enough cable and plastic. The sole dedicated electronic-circuit assembler stayed working across the samples. The next paid comparison should increase electronic-circuit delivery to the existing advanced-circuit row and measure the effect at both the module row and the labs. The gear study still requires 18 plates per game second from a common iron outlet. The post-C9 collector has an existing paid native fixture with prepared starting materials. Continuous progression from the current paid save is still unverified. [Native MP4 trace and cleanup](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-module-feed-trace-20261130-M5Isl1/results/summary.json) · [Collector fixture](../deterministic/rocket_feed.md#paid-asteroid-collector-and-v4)

In the completed Miniship corridor cohort, operations accounted for 62–65% of decision-loop wall time and selected waits for 22–24%. Some plastic operations ending in a roboport construction wait took 60–95 seconds. The opt-in fast runner now reads the newly submitted port once and yields while it builds. The next pass re-observes the pending wave and checks actual coverage. All 137 focused tests and 2,214 fast tests passed, with two fast skips. Fresh Python runners use the change. End-to-end throughput for the new revision remains unmeasured. [Timing breakdown](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/neon-phase2-20261130-aXnJL3/performance.json) · [Fast gate](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/neon-phase2-20261130-aXnJL3/fast.log)

## 2026-11-30 04:40 IST — enforce the saved refinery growth reservation

The earliest shared placement conflict in the two historical control-only seeds was the mirrored 6→12 iron refinery at tick 323370 in 205004 and tick 327142 in 205000. A later run of the corridor-only treatment reproduced the mechanism at 6→18 on 205002. A funded power bridge installed a pole at `(-34, -16)` at tick 336475, and the extension first refused it at tick 344257. All four pole tiles were already inside the saved refinery growth reservation. The placement ledger exposed none of them because it only reconstructed the 12-furnace envelope. The ledger now exposes the saved growth reservation alongside the existing minimum envelope. [First iron refusal](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-2125-c0-c6-history-common-evaluator-val-18-20261129-235811/arms/treatment/code/data/laya-saved-world/laya-miniship-2125-c0-c6-history-common-evaluator-val-18-20261129-235811/C0-treatment-s205004/evidence/decision-states.jsonl:94) · [18-furnace replay](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/c6-refinery-corridor-20261130-UxzCHH/refinery-persisted-envelope-replay.json)

Offline replay exposed all four reserved tiles after the change and reproduced the original refusal when the pole was already installed. All 182 focused tests passed. The fast gate passed 2,214 with two skips. The fix applies in fresh Python runners. The existing corridor and coal cohorts retain their frozen revisions. The 205002 follow-up separately logged 13 waits at a coal mine with three nearby ghosts and zero identified mine-component ghosts. The ghosts' identities remain unknown. [Focused tests](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/c6-refinery-corridor-20261130-UxzCHH/refinery-persisted-envelope-focused.log) · [Fast gate](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/c6-refinery-corridor-20261130-UxzCHH/refinery-persisted-envelope-fast.log) · [Coal wait](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-2125-c0-refinery-corridor-val-18-20261130-032019/arms/treatment/code/data/laya-saved-world/laya-miniship-2125-c0-refinery-corridor-val-18-20261130-032019/C0-treatment-s205002/evidence/decision-states.jsonl:183)

## 2026-11-30 04:29 IST — reconcile Miniship C6 after the frozen deadline

The 200-record journal replay exactly reproduced all 18 terminal rows and nine seed pairs for `205000–205008`. Admissions ran from November 29 at 23:58:57 to November 30 at 00:02:34 IST, ahead of the 02:18:11 full-window cutoff. The last job was reaped at 01:43:24, ahead of the 04:18:11 deadline. Each arm had seven gameplay stalls and two tick-window exits. All 18 engines stopped and reservations cleared. Four of the 36 released port numbers had been rebound by the newer corridor cohort when checked. The review verified the engine, mods, starter, policy variant and both frozen code hashes. The archived `7152f26c` control differs from the normalized `7afd11dd` control only in the shared evaluator file. [After-deadline receipt with all pairs and port ownership](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/c6-regression-20261129-pk88vF/miniship-c6-post-deadline.json)

Historical control versus overhaul ever earned strict C6 in **8/9 versus 6/9** and held it at final in **7/9 versus 6/9**. Seeds 205000 and 205004 held C6 only in control, 205007 only in treatment, and 205002 in neither arm. C4 held in 9/9 versus 7/9. C5 held in 8/9 versus 6/9, with one versus two unknown. Last strict polls recorded 1,010 versus 740 newly produced advanced circuits and 33 versus 13 observed downstream machine crafts in the retained windows. The force counters recorded 14 versus six productivity modules. The recorded typed faults were 32 belt-route refusals across two controls, versus two stock-gate refusals and one sulfur-header fault across three treatment runs. Both stock-gate refusals submitted nothing and those jobs later held C6. The full overhaul stays below the adoption gate. [Pair outcomes, native counters and faults](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/c6-regression-20261129-pk88vF/miniship-c6-post-deadline.json) · [Adoption rule](laya_variants/README.md)

On seed 205000, the stone-brick refinery expansion first refused two blocking poles at tick 332179, and the same obstruction blocked 28 selections. Seed 205004 refused the incomplete coal mine at tick 372836 and repeated the same refusal 15 times. Both first invocations submitted zero plans and both targeted regressions pass on current code. The active corridor validation has seen both arms of 205000 pass C6 so far. The separate Starship funded-dispatch replay reused Miniship's earlier `204100–204108` dedicated-science seeds and closed with C6 held in 0/9 controls and 1/9 treatments. Continue the isolated gate reviews before expanding. The separate sulfur refusal on 205001 has an exact invocation at tick 539190. Its live petroleum survey is unavailable for geometry replay. Paid MP4 and the six-machine gear supply study retain their separate objectives. [Decision and invocation trace](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/c6-regression-20261129-pk88vF/miniship-c6-post-deadline.json) · [Starship replay closure](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/c6-regression-20261129-pk88vF/starship-c6-terminal.json)

## 2026-11-30 03:58 IST — verify the funded copper feed after restart

The opt-in `science_input_feed` operation plans and funds one supplemental feed per dedicated row. The episode record binds the ingredient, supplier and intake belt units, exact plan and executor acknowledgement. The first native build exposed a verifier error at the first underground entrance. The verifier now checks that hop through Factorio's underground pairing API and checks surface neighbors elsewhere. The corrected trial replayed the same ten placements, delivered 981 plates to the seven added machines and repeated their 970 crafts. It made three purple packs, consumed three of each required pack and gained 3.30 MP4 units. The earlier matched pair establishes the comparative throughput result. This repeat verifies the operation and records its own research observation. [First native refusal](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-copper-owned-probe-20261130-7nInuI/results/restart-readback.json) · [Funded operation](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-copper-owned-build-20261130-75zXIC/results/outcome.json) · [Native counters](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-copper-owned-build-20261130-75zXIC/results/throughput-summary.json)

A fresh disposable engine loaded the treatment save and hash-bound sidecar at tick 2,249,250 and verified the route. A readback without the declaration still reported `foreign_belt`, and a changed supplier unit reported `belt_identity`. The probe advanced zero ticks and submitted zero placements. At that same tick all three productivity-module assemblers lacked enough advanced circuits and held enough electronic circuits. The purple assembler held 60 rails and two electric furnaces, with zero modules buffered. Measure advanced-circuit delivery to the module row and the resulting purple pack supply next. [Restart proof](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-copper-owned-reload-20261130-xFuxJ9/results/restart-readback.json) · [Native ingredient counts](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-copper-owned-reload-20261130-xFuxJ9/results/purple-inputs.json)

All 63 focused tests and the fast gate with 2,214 passes and two skips succeeded. All four ownership diagnostics released their private units, engines, ports and reservations. Use a fresh Python runner for the opt-in operation. Both frozen C6 cohorts continued independently, with 4 of 18 completed on Miniship and 10 of 18 on Starship at this check. The historical reference remains `archive/20261129/c6-baseline/7152f26c`. [Fast gate](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-copper-owned-build-20261130-75zXIC/results/fast.log) · [Cleanup](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-copper-owned-reload-20261130-xFuxJ9/results/cleanup.txt)

## 2026-11-30 03:43 IST — pay for a supplemental copper feed to the existing cable row

On Miniship, six existing copper furnaces had a common belt outlet. Early attempts stopped at the saved-world placement allowlist and then at a four-underground-belt funding shortage. The ordinary mall made 16 underground belts and both final arms loaded that same prepared checkpoint at tick 2,227,650. Treatment funded six surface belts and four underground endpoints between the furnace outlet and the cable intake. Control kept the original feed. Both arms ran for 21,600 ticks and released their slots. [First refusal](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-copper-feed-belt-20261130-qKhWXp/results/runner.log) · [Funding refusal](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-funded-copper-belt-20261130-eT4X1f/results/runner.log) · [Common preparation](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-copper-common-stock-20261130-F3CjGK/results/common-stock.json)

The seven added assemblers in treatment received 981 copper plates, inferred from craft counts and changes in input inventory, and completed 970 crafts for 1,940 cable. Control had zero added crafts. Delivery was 2.73 plates per game second over the full window and 2.86 after installation. The six source furnaces completed 972 crafts versus 81 in control, with 4,800 plates in the mall provider at every sample. The original cable assembler fell from 225 crafts in control to 58 in treatment. It and five of the added assemblers ended at full output. Electronic-circuit crafts were 294 versus 103 and advanced-circuit crafts were 46 versus 19. Each arm made three purple packs and consumed three of each required pack. This pair has no MP4 progress telemetry. [Throughput and exact plan](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-copper-common-pair-20261130-8Y3ryz/comparison.json) · [Control counters](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-live-copper-control-20261130-tMtuht/results/terminal-checkpoint.json) · [Treatment counters](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-live-copper-belt-20261130-FPKdGi/results/terminal-checkpoint.json)

A paused treatment reload reproduced `foreign_belt` at intake unit 36684. The verifier had no declaration for the funded join. The initial result establishes delivery and additional circuit crafts for one checkpoint. Adoption still requires matched long-window outcomes. The six-machine gear study still requires a common iron outlet delivering 18 plates per game second under draw. [Ownership refusal](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-copper-ownership-readback-20261130-CoN9Vk/results/ownership-readback.json) · [Adoption rule](laya_variants/README.md)

## 2026-11-30 03:24 IST — paid cable line installed and both C6 fixes in validation

The cable continuation paid for and installed its 187-placement packet. Native belt unit 36683 curves into original unit 17142. All seven new assemblers installed. The first completed four crafts and the other six completed zero. The paused terminal census found the replacement copper drill and old furnace working, nine plates on the original feed, and all eight cable assemblers missing inputs. None of the samples saw cable on the new return corner. The current feed has one furnace, so the next MP4 iteration needs more delivered copper upstream before adding more cable assemblers. [Paid build](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-cable-return-paid-20261130-TOrPC9/results/paid-cable-return.json) · [Paused feed census](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-cable-feed-native-20261130-Mxtum2/results/native-feed-readback.json)

The same long-handed inserter assembler filled two successive finite orders and raised transferable stock from 11 to 15 with four additional crafts. The recipe and unit survived both orders. The paid diagnostics and paused probes released their reservations and listeners. The Miniship and Starship schedulers now run `848383e9` with their existing configuration. [Inserter reuse](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-long-handed-standing-20261130-IwcmXM/results/standing-result.json) · [Miniship installation](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/c6-coal-isolated-20261130-vz3K8F/miniship-scheduler-install.txt)

Miniship launched a corridor-only fix against `4e16ef09` on nine paired C0 seeds with common mods and policy. Its terminal review is scheduled for 07:42 IST. Starship has admitted all 18 coal-only jobs and held 17 active slots; its review is scheduled for 08:56 IST. Keep the archived historical reference and retain both complete denominators. The paid six-machine gear comparison still requires a common iron outlet measured at 18 plates per game second under draw. [Miniship freeze](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-2125-c0-refinery-corridor-val-18-20261130-032019/freeze.json) · [Starship freeze](/home/djsm/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-starship-2125-c0-coal-ownership-val-18-20261130-025403/freeze.json)

## 2026-11-30 03:10 IST — verify the stall fix and the cable return

The fresh Miniship retry retained the paid source, seed, mods, fast execution and tick budget. A 49-second cable siting refusal crossed the stall interval again. The runner re-observed research, reset its guard for earned research units and ended at the tick window. Native readback measured 54 purple packs made, 52 of each pack consumed and 57.22 MP4 units gained. The runner credited 56.10. The unit released its engine, ports and reservation, and all 54 terminal payloads matched. [Native retry](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-mp4-stall-refresh-20261130-aYaoM2/results/iteration-summary.json)

At paused tick 2084185, the cable return targeted a westbound outlet whose straight approach was already occupied by a southbound belt. The prior planner spent 55.52 seconds on 48 searches and found no packet. The revised planner kept the outlet heading and accepted a new surface corner from the north. Two searches in 1.29 seconds yielded a legal seven-assembler packet, and native readback found all 187 proposed placements clear. Both probes made zero submissions. Paid build and live delivery still need commissioning. Use a fresh frozen Python runner for the route fix. Starship's coal cohort will be reconciled at 08:56 IST. [Old route](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-cable-route-retry-20261130-IcwYf3/results/route-replay.json) · [Revised route](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-cable-return-fixed-20261130-UogIhN/results/route-replay.json)

## 2026-11-30 02:55 IST — paid ore repair and integrated MP4 trial

Miniship's reusable ore repair made eight missing underground belts and funded the 20-placement feeder. Ore arrived on belt 17277 and the original furnace completed 18 more crafts. Native RCON read 24,593 bytes intact and the inline research command returned all four reports. The guided trial then imported 34 feedstocks, 16 rows and the owned lab. It regained the electronic-circuit iron feed in normal play and retained the verified replacement in its 62-payload checkpoint. Over 163,410 native ticks it made 48 purple packs, consumed 46 of each pack and gained 50.62 of 2,000 MP4 units. The runner's final decision sample credited 29.70 units. A 49.85-second copper-cable detour search crossed the stall interval while research still advanced. Both units, engines, sockets and reservations cleared. The pilot changed code, mods and execution mode, so its results are descriptive. [Native ore repair](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-durable-ore-repair-native-20261130-0QiVQn/results/ore-repair.json) · [Integrated MP4 summary](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-mp4-integrated-repair-20261130-daPvzc/iteration-summary.json)

Starship started an 18-job C0 validation at 02:54 IST with nine matched seed pairs from the preceding dedicated-science comparison. It holds the starter, engine, mods and policy fixed while varying shared coal discovery and ghostless-mine recovery. Its recorded hard deadline is 08:54 IST. The installed Starship scheduler now uses `848383e9` and retains its existing configuration. Miniship's installed scheduler remains on its prior revision. Keep the gear comparison separate until a paid common outlet sustains 18 plates per game second. [Starship freeze](/home/djsm/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-starship-2125-c0-coal-ownership-val-18-20261130-025403/freeze.json) · [Scheduler installation](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/c6-coal-isolated-20261130-vz3K8F/starship-scheduler-install.txt)

## 2026-11-30 02:41 IST — both C6 validation cohorts closed

All 36 planned jobs completed and released their world reservations and 72 ports. Among Miniship's nine fresh matched pairs, the historical reference ever earned strict C6 in eight and held it in seven. The overhaul earned and held it in six. Two seeds earned C6 only on the reference. Of nine matched Starship pairs, one resiting treatment earned and held C6 and all reference jobs stayed below it. The original best control remains archived. No validation earned adoption of the full treatment. [Miniship terminal ledger](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/c6-regression-20261129-pk88vF/miniship-c6-terminal.json) · [Starship terminal ledger](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/c6-regression-20261129-pk88vF/starship-c6-terminal.json)

Two Miniship jobs consumed all four packs. Archived-control seed 205003 consumed twelve of each and gained 13.2 MP4 units. Overhaul seed 205006 consumed three of each and gained 3.3 units. All Starship jobs recorded zero pack consumption. Starship seed 204107 made 16 red packs in each arm. Both comparisons remain separate from the paid C7–C9 continuation and the six-machine gear supply study.

## 2026-11-30 01:22 IST — paid replacement supplies the original iron outlet

The paused tick-2102490 replay measured zero ore around drill unit 17279 and verified its drop target was still belt unit 17277. A final surface turn admitted an additive route. The first site lacked an ore-safe power terminal after all 55 placements installed. Both medium-pole and perimeter-substation retries refused that site. Joint siting selected a fresh drill under an existing powered substation and a 20-placement route to the same outlet. The ordinary mall made the eight missing underground belts and funded the drill, eleven surface belts and eight undergrounds. Native readback traced the complete installed path to the original outlet and recorded 13 additional iron-plate crafts at the original furnace. The private run closed at 01:22:15 IST. Integrate the verified route and power preflight into an owned, restartable repair before the next guided MP4 trial. [Joint terrain and power survey](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-mp4-depletion-power-route-20261130-K9pxmN/results/depletion-route.json) · [Paid transport and furnace readback](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-mp4-paid-replenishment-20261130-vQhm8i/results/ore-refeed.json)

The gear survey on the alternate tick-842476 save found separate lawful footprints and mine-to-furnace paths rated for 24 furnaces at 15 plates per second and 18 furnaces at 11.25 plates per second. The larger one-row survey found no 30-furnace site. Both viable districts need construction and a common outlet measurement, including normal mall draw, before freezing the gear pair. [Separate iron sites](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-gear-iron-geometry-20261130-Luh8YD/results/iron-geometry.json) · [Larger row refusals](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-gear-iron-full-capacity-20261130-H2uS7j/results/iron-geometry.json)

The C6 comparisons continued with 13 of 18 jobs completed on Miniship and 10 of 18 on Starship at 01:22 IST. Among Miniship's five completed pairs, the reference held C6 in four, the overhaul in two, and two pairs held it in both arms. The historical archive stays at `archive/20261129/c6-baseline/7152f26c`. The host scheduler fix is ready for a scheduler-only update at the campaign boundary. [Miniship ledger](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-2125-c0-c6-history-common-evaluator-val-18-20261129-235811/job-status.json) · [Scheduler evidence](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/c6-regression-20261129-pk88vF/miniship-scheduler-stale-ledger.json)

## 2026-11-30 01:02 IST — the precursor trial identifies an exhausted iron source

The third paid trial funded and installed two additional productivity-module assemblers. All terminal module crafts came from the original assembler. Advanced-circuit growth first hit an occupied corridor. Beginning at decision 55, the electronic-circuit iron source failed readback on 201 choices across the remaining operations. Both this and the previous pilot found drill unit 17279 out of ore, with belt unit 17277 and its downstream connection still installed. The third pilot made 164 blue and 33 purple packs, consumed 32 of each pack and gained 34.15 MP4 units. Its tick-2102490 checkpoint verified 253 payloads and the unit, engine, sockets and reservation cleared. The depleted source now reports a typed supply shortage. The next probe surveys replacement feed routes into the existing outlet on a paused copy. [Third pilot](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-mp4-precursor-20261130-doiUnX/iteration-summary.json) · [Native installed hardware](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-mp4-precursor-20261130-doiUnX/results/guided-terminal-native.json)

The independent gear search found no retained paid checkpoint with 18 plates per second of common supply. The strongest saves have 16 iron furnaces and at most 10 plates per second across the entire force. The earlier Miniship paid save at tick 842476 has an identified common six-furnace provider and spare construction stock. It is the next alternate layout for a geometry-only expansion survey. [Common-supply gate](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/four-pack-continuation-Em1hoT/gear-pair-readiness.json)

## 2026-11-30 00:51 IST — pack-capacity trial closed and precursor choices verified

Miniship's second paid continuation consumed 35 of each pack and gained 38.46 of 2,000 MP4 units over 157,336 native ticks. The first gained 34.67 units and consumed 32 of each. At the last decision samples at or before the first run's final decision tick 2100657, the second had made 160 additional blue and 36 purple packs and consumed 33 of each, versus 106 blue, 33 purple and 30 of each consumed in the first. The second sample was 1,749 ticks earlier. The terminal purple row had three assemblers with different input shortages. The existing productivity-module assembler lacked advanced circuits. The final checkpoint verified 59 payloads at tick 2103500. Its unit, engine, ports and host reservation cleared. [Native and decision evidence](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-mp4-pack-capacity-20261130-1TstBC/iteration-summary.json)

The next precursor change exposes a dedicated expansion only when the same acknowledged consumer reports the same sole missing solid input at consecutive observations, and that ingredient's own dedicated capacity is below the research requirement. Automated verification covered 94 focused cases and the fast gate with 2,201 passes and two skips. A fresh paid checkpoint trial is needed to measure physical delivery and research gain.

## 2026-11-30 00:40 IST — MP4 lab repair verified and pack-demand trial launched

The first Miniship continuation loaded the native paid checkpoint at tick 1946192 and verified 34 feedstocks, 16 production rows and the owned lab packet. All 111 decisions observed a ready packet and offered no lab reconciliation. The single lab consumed 32 of each pack and MP4 rose from 94.58 to 129.25 units. After the four inherited pack rows were reverified, 106 decisions selected waits. The early C1 phase board omitted science expansion choices. The tick-2103050 checkpoint verified all 16 payloads. The isolated unit, Factorio PID, two listeners and host reservation cleared. [Verified first iteration](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-paid-mp4-20261130-Ryu9Zq/iteration-summary.json)

The next Miniship run uses `b4dd0fd0` with the same paid checkpoint, seed, mods, game window and wall budget. It exposes independent pack capacity after verified lab readiness. It has one isolated host reservation and a hard deadline of 00:49:57 IST. Review offered and selected pack work and compare native output across a common game-tick window. [Frozen comparison](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-mp4-pack-capacity-20261130-1TstBC/freeze.json)

## 2026-11-30 00:02 IST — C6 regression and dedicated source validations active

Miniship is running nine fresh C0 pairs under the archived finite-batch policy and original native mod snapshot. Its reference `7afd11dd` changes only the evaluator file on `7152f26c` so both arms run the same strict `c6-v4` checker. The exact original reference remains separately archived with its full Git history. The first freeze refused the evaluator mismatch and launched zero jobs. The ready cohort closes by 04:18:11 IST. [Preserved baseline and freeze inputs](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/c6-regression-20261129-pk88vF/)

Starship is replaying nine matched seeds from the earlier Miniship dedicated cohort, comparing the unfunded-source resiting fix in `4e16ef09` with `5ddb7ee0`. Its deadline is 10:27:14 IST. The new admission cutoff is active in both frozen coordinators. Both hosts use adaptive admission and private dynamic sockets. At 00:02 IST the job ledgers showed 16 active runs on Miniship and five on Starship. One read-only Terra observer is assigned to a treatment run per cohort. [Frozen cohorts and observer assignments](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/c6-regression-20261129-pk88vF/validation-observers.json)

The Starship sentinel `204107` moved its unfunded dedicated copper source after the starter took the original site. Decision 49 funded the new drill at `(60.5, 22.5)` and belt at `(62.5, 22.5)`. The native executor acknowledged both ghosts at tick 268247. Decision 58 read the new cell as installed and reached the power gate. By decision 71 the sentinel had yet to report a dedicated red craft. [Live invocation and readback](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/c6-regression-20261129-pk88vF/starship-source-s204107-live.json)

The paid MP4 run spent 194 of 312 decisions on `op.research_labs.reconcile`, totaling 193 seconds of operation time. The terminal packet records one complete owned belt-fed lab alongside nine inherited labs missing blue and purple packs. The next scaling pass needs an episode-owned lab and feed observation to distinguish repairs from pack production limits. The fixed-window gear comparison separately still needs 18 iron plates per second available to both arms. [MP4 resumption evidence](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/c6-regression-20261129-pk88vF/mp4-lab-reconciliation-frontier.json)

## 2026-11-29 23:07 IST — both-host validation closed

All 72 planned jobs have terminal records. Miniship completed 36 of 36. Starship completed 20 of 36, with five wall-budget timeouts and 11 cancellations before launch. All 56 completed runners reported `stalled`. All four coordinator units exited successfully. Cleanup released every reservation and all Factorio processes and owned listeners cleared. Starship finished cleanup at 23:05:07 IST, 11 seconds after the final gameplay deadline. The frozen checkpoint supervisor admitted 12 Starship jobs after 21:04:56 IST and shortened their budgets to the remaining cohort time. All five timeouts were among those jobs. [Terminal operations and per-job dispositions](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/max-host-wave-I3uvmb/terminal-operations-20261129.json)

Miniship averaged 21.5 completed jobs per wall-hour. It held 30 active jobs within all scheduler limits for eight minutes before falling below the UPS floor. Starship averaged 6.7 completed jobs per wall-hour. It peaked at 12 active jobs and 100°C. Five was its highest fixed load within limits for a full 180-second measurement window. The schedulers ended idle, with admission targets of 27 and four. No runtime lifecycle action is needed for the closed wave.

Dedicated science regressed on strict C6 in the observed pairs. Miniship recorded C6 in four of nine controls and one of nine treatments. Starship recorded it in three of five observed controls and zero of five observed treatments. Shared-intermediate treatment reached strict C4 in eight of nine Miniship runs versus four of nine controls. On Starship, the seven observed pairs split evenly on C4, with four reaching it in both arms and one in each arm alone. The Starship comparisons each had only three pairs whose starts allowed the full wall budget. None of the 61 observed runs reached strict C7–C9. The 56 retained native research summaries all recorded zero pack consumption and zero MP4 units. [Matched predicates and native counters](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/max-host-wave-I3uvmb/terminal-matched-progression-20261129.json)

The dedicated option was chosen in all 14 observed treatment runs. Two Miniship runs and one Starship run verified a working dedicated red row, with 3, 13 and 6 crafts at their first successful readbacks. Each reached 16 native red packs. Shared-intermediate options appeared in nine of nine observed Miniship treatments and seven of eight observed Starship treatments. Eight and two runs chose them, respectively. Of 596 shared-line choices, 539 returned `needs_extend`, 49 waited on planning and eight waited on a source. The capacity refusals measured 3.75–7.50 upstream items per game-second against a requirement of 9 or 18. The invocation audit found zero shared-row plan submissions, so downstream and mall delivery rates remain unmeasured. Neither control exposed the corresponding treatment option. [Decision-ledger exposure and craft receipts](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/max-host-wave-I3uvmb/terminal-manipulation-20261129.json)

Neither validation cleared for a 102-job continuation. Dedicated science regressed on both hosts. The shared-intermediate progression difference did not repeat on Starship and the shared-row mechanism remained unverified. The next MP4 scaling trial starts from the verified tick-1946192 Starship checkpoint. The separate paid six-machine gear comparison still needs both arms to start with at least 18 iron plates per second of verified supply.

## 2026-11-29 20:10 IST — two validation cohorts per host

Each host owns 36 planned jobs, split between dedicated science and shared intermediate options. Each comparison freezes `5ddb7ee0` and runs nine matched C0 seed pairs at 2× game speed with one update thread. Miniship reached 30 simultaneous runs. Starship filled 12 slots after cooling, then its scheduler lowered admission to 10 at 97°C. Its adaptive ceiling under healthy conditions is 20. The frozen deadlines are 23:04:39 IST on Miniship and 23:04:56 IST on Starship. The shared-intermediate comparison tests option exposure and progression from C0. The separate paid six-machine gear comparison still needs a common iron source. [Miniship cohorts](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/max-host-wave-I3uvmb/cohorts.json) · [Starship cohorts](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/max-host-wave-I3uvmb/starship-cohorts.json)

## 2026-11-29 19:23 IST — paid Starship lab run closes with strict C7 and C8

Revision `9b8499d7` funded the 361-placement belt-fed lab from the tick-1655666 checkpoint. At the end of 312 decisions, native counters recorded 87 of each pack consumed and 94.6 of 2,000 Mining Productivity 4 units. Strict C7 and C8 were accepted. The tick-1946192 checkpoint passed verification for all 212 payloads. The private unit and both sockets cleared. The verified checkpoint is available for MP4 continuation. [Terminal summary](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-starship-paid-labs-20261129-2F0OYQ/summary.json) · [Cleanup](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-starship-paid-labs-20261129-2F0OYQ/cleanup.txt)

## 2026-11-29 18:57 IST — Starship has four dedicated pack outlets

Revision 34d6d0d5 funded and built the ore-safe rail feed and the 213-target purple row. The row made 15 packs and had four on the outlet. The native observation certified 34 feedstock records and 16 production rows. The nine inherited labs consumed zero packs and MP4 stayed at 0 of 2,000. The tick-1620423 checkpoint verified 152 payloads. The unit and both listeners closed at zero global admission. A fresh compatible continuation can attempt the first funded belt-fed lab. [Paid outcome](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-starship-paid-purple-20261129-ZjNzGK/summary.json) · [Lab admission replay](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/four-pack-continuation-Em1hoT/lab-menu-replay.json)

## 2026-11-29 18:39 IST — first Starship purple continuation

The paid blue checkpoint yielded six dedicated electric furnaces and four productivity modules. The rail precursor's iron smelter stalled in a dense ore patch. A paused survey found no ore-safe medium-pole or substation terminal for the installed cell. The latest paid checkpoint was tick 1513506 with 97 verified payloads. The unit and both listeners cleared at zero global admission. The planned rerun starts from the earlier paid blue checkpoint so the adjusted drill and smelter can be selected before spending materials. [Paid outcome](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-starship-paid-purple-20261129-Sw7eOA/summary.json) · [Power-site replay](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/four-pack-continuation-Em1hoT/smelter-probe.json)

## 2026-11-29 16:33 IST — Starship blue line verified, purple ore site replayed

On frozen 1427b50d, the mall funded 287 sulfur placements and 295 chemical-science placements, and bots installed both packets. The sulfur branch produced 306 sulfur. The verified blue row completed six crafts, making 12 packs with four on the outlet. Nine labs consumed zero packs and MP4 stayed at 0 of 2,000. Six purple attempts stopped at the next iron-drill site. The shared clearance check resolves the refusal on the paused tick-1429285 checkpoint, and the same probe found a compatible smelter site. The checkpoint verified 109 payloads. All private units and listeners cleared at zero global admission. A fresh compatible continuation can fund and build the purple prerequisites. [Factory and checkpoint](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-starship-paid-blue-20261129-zqhYTo/summary.json) · [Drill replay](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/science-outlet-apron-JWyof2/mine-fixed.json)

## 2026-11-29 16:17 IST — Starship pays for sulfur

The compatible continuation funded and installed all 283 sulfur targets and powered the plant. It completed 27 crafts, yielding 54 sulfur with three on the outlet belt. Six chemical-science attempts refused the blocked sulfur belt connection. Blue and purple output, lab consumption and MP4 gains stayed zero. The tick-1403193 checkpoint verified 79 payloads. Both private listeners closed and global admission stayed at zero. [Paid production and terminal checkpoint](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-starship-paid-sulfur-20261129-NhqdS5/summary.json)

## 2026-11-29 15:18 IST — Starship green science and sulfur water

Two compatible continuations from the paid advanced-circuit factory installed separate inserter and belt rows, powered the belt row and built the 109-placement green row. The green row made 16 packs, with four at its outlet. A newly funded mall pipe cell supplied the pump batch, and bots installed the water source. The sulfur planner could not route water to any of five candidate sites. Zero lab consumption and MP4 gains were observed. Tick 1325111 is the latest verified checkpoint, with 76 payloads. Both runs and the paused probe closed at zero global admission. [Factory evidence](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-starship-pole-isolation-20261129-TtmXws/summary.json) · [Sulfur route capture](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-starship-pole-isolation-20261129-TtmXws/sulfur-route-probe/route-probe.json)

## 2026-11-29 08:40 IST — Starship advanced circuits built and crafting

The guided compatible import from tick 1084746 used frozen `bb79ce67` and verified two existing rows and eight feedstock sources. The mall funded and bots installed all 278 advanced-circuit targets. The row made 78 circuits, and new rows made 16 red packs and 20 engine units. Strict C6a passed. The sulfur water source still needed an offshore pump and pipe after 166 decisions. The borrowed pump cell recorded zero reachable pipe. Blue and purple production, lab consumption and MP4 gains remained zero. The tick-1199392 terminal checkpoint verified 142 payloads. Both private units and all four listeners cleared, and global admission remained zero. [Native outcomes and cleanup](../handoffs/2026-11-29-starship-paid-advanced-circuits.md)

## 2026-11-29 08:13 IST — Starship copper outlet powered

The standard mixed-runner import exposed the two-pole order. The mall funded it, the bots installed it, and the copper outlet began unloading. Guided play produced 429 additional copper plates, 552 dedicated cable, 319 dedicated iron plates and 76 dedicated electronic circuits. The advanced-circuit row's belt route exhausted 12,000 labels in six attempts. All nine labs recorded zero consumption and MP4 stayed at 0 of 2,000. The tick-1084746 checkpoint verified 62 payload hashes. The private unit and both listeners closed, and global admission stayed at zero. [Paid production, route refusal and closure](../handoffs/2026-11-29-starship-pole-outlet.md)

## 2026-11-29 07:44 IST — Starship copper smelter closed

A compatible import from the paid plastic factory reached tick 1022095 after 44 guided decisions. Bots installed all five copper-smelter targets. Its furnace made 100 plates, which stayed buffered behind an unpowered outlet inserter. Lab consumption and MP4 gains were zero. The copied-save prepare path omitted the import lineage field and excluded an otherwise eligible two-pole order. A menu replay on the same facts restored the order using standard mixed-runner lineage. All 47 payload hashes verified and all four listeners cleared. [Factory, import and cleanup evidence](../handoffs/2026-11-29-starship-paid-plastic-advance.md)

## 2026-11-29 07:25 IST — Miniship red-science continuation closed

Miniship loaded the earned red-science world at tick 748569 with a fresh controller and seed 101810. It reached tick 842476 after 222 decisions. Red crafts rose from 27 to 36. The second outlet remained unbuilt, six labs consumed zero packs, and MP4 stayed at 0 of 2,000 units. Strict C6 and C6a held.

The paid refinery completed 40 cycles. Bots installed 194 of 363 pipes for the plastic row. Seventeen retries reported a pending pipe from that row as a foreign supplier. The paused terminal reload reproduced the refusal and confirmed the route was incomplete. It verified 674 checkpoint files. The initial attempt stopped at decision 89 at the 512-sidecar limit, and the successful replay used the 2,048-file limit. All owned instances closed and released their listeners. Global admission remained at zero. [Factory and cleanup evidence](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-miniship-dedicated-progression-20261129-070423/result.json) · [Paused terminal verification](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-miniship-dedicated-progression-20261129-070423/retry-receipt/final-checkpoint.json)

## 2026-11-29 07:21 IST — dedicated plastic on Starship

Guided Laya funded 377 placements for a plastic feed from its existing refinery. After 36,000 passive ticks all 372 pipes had installed and the chemical plant had made 16 bars. The exact controller resume funded a copper drill and belt toward advanced circuits. Its latest checkpoint is tick 996942. Four-pack consumption and MP4 gains were zero. Global admission remained closed and all six trial units cleared. [Factory, controller and cleanup evidence](../handoffs/2026-11-29-starship-paid-plastic.md)

## 2026-11-29 07:08 IST — Starship petroleum routing

The compatible import at 0a29ae4d retained the first paid refinery and used a fresh controller. It funded a second installation and reached petroleum. The plastic route then failed 33 times in 84 decisions. Dedicated pack crafts, lab consumption and MP4 progress stayed at zero through tick 916393 and the subsequent 18,000 passive ticks. A span-aware route from the terminal geometry produced plastic on a separate prepared map. [Run and source lineage](../handoffs/2026-11-29-starship-blue.md) · [Prepared native fixture](../../data/laya-plastic-extent-20261129-CIGpZ6/facts.json)

## 2026-11-29 06:59 IST — native verification of the repaired red outlet

Using the original frozen runtime and mods, both observers read the same paused factory at tick 748569. The original returned no endpoint. The 0a29ae4d observer returned (13.5, 39.5, west), where four packs sat on the belt. Two owned machines had made 16 and 11 packs. Consumption was zero. The comparison executed zero decisions and both probe worlds closed. [Native comparison](../../data/laya-overhaul-native-outlet-20261129-rzhpji/result.json)

## 2026-11-29 05:56 IST — first dedicated red packs and paid crude recovery

Miniship seed 101810 started from C6 at tick 528350. The ordinary mall funded the remaining red-row bill, bots installed the new hardware, and two owned assemblers reached 20 crafts at tick 744576. Copper and gears arrived over verified direct belts. Four packs reached the output belt. The journal recorded 24 red packs at tick 746969. At the saved tick 748569 the two assemblers had made 16 and 11, with zero packs consumed. An unfunded extension hid the working outlet from the original public lookup. The physical belt proof at tick 744576 covered the two acknowledged machines. This diagnostic seed favored an early red-science decision. A paused reload with the original frozen source, mods and LiveWorld observer matched the save and controller at tick 748569 and executed zero continuation decisions. [Run history and scope](../handoffs/2026-11-29-dedicated-science-autonomous-pilot.md) · [Pack evidence](../../data/laya-first-dedicated-pack-miniship-20261129-0532/first-paid-pack-confirmed.json)

On Starship the s98005 baseline selected lab growth 158 times despite nine idle labs. The dedicated arm selected it zero times and encountered the same one-pumpjack shortage 136 times. With only the imported-mall fix added to 50af4631, the same starting world and seed crafted one pumpjack in an existing mall cell, funded its construction and delivered crude to a refinery for five cycles. The run reached its window while the roboport serving the funded plastic bill was charging. Its inherited mall cells added 41 red and 136 green packs. The run consumed zero, and the terminal reload sampled only two ticks. Neither host played the integrated acceptance revision 8abe9193. All three runs gained zero MP4 units. The trials closed and the prior global admission gates stayed at zero. [Frontier audit](../handoffs/2026-11-29-starship-fourpack-frontier.md) · [Matched native receipts](../../data/laya-pumpjack-matched-20261129/starship-receipts/results/summary.json)

## 2026-11-29 05:27 IST — Miniship mine-side power replay closed

The ore-safe perimeter substation powered the dedicated iron furnace and both inserters with one funded bot placement. The native sample counted 233 iron plates and 90 dedicated gear crafts. The red-pack row reached its construction bill before the tick limit and crafted zero packs. The disposable unit exited, its sockets closed, and both global gates read zero. [Survey, native samples, and cleanup](../handoffs/2026-11-29-dedicated-science-autonomous-pilot.md#2026-11-29-0527-ist--mine-side-power-replay)

## 2026-11-29 05:09 IST — Miniship dedicated red-science diagnostic

The refinery journal replay reproduced the accepted mall configuration. A fresh C6 run then exposed an inherited drill that the dedicated source had mistaken for its own. A second disposable run with the siting fix mined iron onto its own belt. The installed iron smelter lacked power, and four retries found all 81 medium-pole candidate anchors blocked under the ore-preservation survey. No packs were crafted. Both units and sockets cleared, and global admission stayed at zero. [Replay, native evidence, and cleanup](../handoffs/2026-11-29-dedicated-science-autonomous-pilot.md#2026-11-29-0509-ist--miniship-red-chain-follow-up)

## 2026-11-29 05:07 IST — Starship speed experiment closed

A 27,000-tick matched pair saw 8× finish the run window 3.80× faster than 2×, with 1.70× as many decisions per wall second and 56% fewer decisions inside the window. The 2× arm installed the coal source, while 8× ended one drill short. Both consumed zero science. The pilot units and ports closed. [Receipts and speed measurements](../handoffs/2026-11-29-starship-native-speed-pilot.md)

## 2026-11-29 04:52 IST — dedicated science C6 pilot closed on both hosts

Four disposable Factorio 2.1.25 worlds ran from C6-v4 tick 528350 at `383549c3`, with the same inputs and policy seed `101029`. Both treatments selected blue science, recovered from a one-drill shortage, and mined coal onto the dedicated belt. Miniship also extracted crude and reached a one-refinery shortage. Starship reached a one-pumpjack shortage. Only the Miniship control crafted science during the sampled window, with 41 green packs crafted and 12 in labs at tick 582205. No pack consumption, MP4 progress, or strict C7–C9 was observed. Three worlds reached the game-tick limit and the Miniship control hit its wall limit before writing a final summary. All reservations and pilot sockets were released. Both global gates stayed at zero. [Pilot handoff](../handoffs/2026-11-29-dedicated-science-autonomous-pilot.md)

## 2026-11-29 02:00 IST — Starship three-hour extension

Three grid validation pairs completed before the original deadline. Starship carried the six untouched pairs into a 12-job comparison with identical arms, save, mods and engine. Control seed 100107 started at 01:59:20 IST and its native game and RCON sockets were verified. The host pauses admission at 04:50 IST, ends the cohort at 04:55 and schedules cleanup at 04:56 before the 05:00 cutoff. The mall-loan continuation closed with all 102 jobs unstarted. [Extension receipt](../../data/laya-orchestration/weekly-structural-20261128/post-observation/starship-2125-c0-native-grid-tail-12-20261129/extension-receipt.json)

## 2026-11-28 23:36 IST — spectator review and new C0 validations

Starship admitted the native power-centre comparison at `30f2c74e` and `0f65b598` for nine matched seeds, 100100–100108. Miniship admitted the common finite-batch control, vertical mall packing, and conversion input resumption at `7152f26c` for nine matched seeds, 100200–100208. Both treatment switches appeared in their respective runner logs and the Miniship servers verified the guarded chest configuration capability. Starship's admission pause is 23:53 IST and its cleanup is scheduled before 02:00 IST on November 29. The Miniship deadline is 18:00 IST on November 29. [Matched experiments and receipts](../../data/laya-orchestration/weekly-structural-20261128/post-observation/results.md)

The preceding Starship loan validation earned strict C6 on 7/9 control versus 0/9 treatment. Miniship idle-lab validation earned C6 on 6/9 versus 5/9. Each control earned strict C7/C8 on 1/9, and each treatment on 0/9. Miniship C0 control seed 99505 consumed six of each pack and registered 6.6 of 2,000 MP4 units. Both earlier continuations remain held. [Starship results](../../data/laya-orchestration/weekly-structural-20261128/post-observation_helper_runs/starship.md) · [Miniship results](../../data/laya-orchestration/weekly-structural-20261128/post-observation_helper_runs/miniship.md)

## 2026-11-28 18:23 IST — matched C0 validation on both hosts

Both controllers admitted their first treatment world at revision `13017cd7` on disposable Factorio 2.1.25. Both live servers returned the expected executor capabilities. Each comparison uses the finite-batch control, nine paired validation seeds and a separately frozen 51-pair continuation. The host controller reviews native outcomes and physical cleanup before release.

- Starship tests finite mall loan input recovery. First treatment seed 99403 started from the 99400–99408 validation block. The shared ceiling is 20. New admissions pause November 28 at 23:53 IST, with scoped cleanup scheduled November 29 at 01:56 IST ahead of the 02:00 cutoff. [Dispatch and timers](../../data/laya-orchestration/weekly-structural-20261128/starship-mall-loan-recovery/dispatch-receipt.json)
- Miniship tests science-pack supply options for idle labs. First treatment seed 99508 started from the 99500–99508 validation block. [Dispatch and native check](../../data/laya-orchestration/weekly-structural-20261128/idle-lab-c0/dispatch-receipt.json)

Construction resumption, routing and iron replacement admission are common to both arms. Their events can supply native readbacks when encountered. The paired comparisons estimate the effect of the mall and idle-lab settings individually.

## Weekly results through 2026-11-28 05:03 IST

- **Published code and frozen runs.** Published `main` reached `5c980070` on
  November 28. The first Miniship Factorio 2.1.25 mall-bill cohort froze both
  arms at `a5dcdc0f`. The separate prerequisite and offline-policy branch
  froze at `139c3127`. Read the arm freeze when attributing a result.
  [Mall-bill freeze](../../data/laya-experiments/laya-main-2125-release-mall-bill-120-20261128/freeze.json)
- **Strict frontier.** Nine completed runs earned both C7-v1 and C8-v1
  during the seven-day audit. All nine restored C6, across three factory
  generations. Six used 2.1.24 and three used 2.1.25. None of the 652
  completed C0 starts earned the pair, and 69 had an explicit research
  mission. The highest observed mining-productivity-4 progress was 22 of
  2,000 units (1.1%). The audit found zero strict C9 completions.
  [Weekly audit and job identities](../handoffs/2026-11-28-weekly-performance-audit.md)
- **Purple science.** On the 2.1.24 chestbridge factory, fast polling earned
  strict C7/C8 on 1/66 seeds and standard polling on 0/66. Ready Loans on
  that factory retained 60 matched pairs and cut 30 jobs before start.
  Reference earned C7/C8 on 2/60 and treatment on 1/60. Four selected
  operations advanced a prerequisite and zero verified a release. The
  default policy awaits a positive matched adoption result.
  [Chestbridge decision](../../data/laya-orchestration/c7-alternate-c6-20261127/chest-bridge-132-terminal-decision.json)
  · [Ready Loans decision](../../data/laya-orchestration/miniship-2125-20261128/ready-loans-2124-terminal-decision.json)
- **Disposable host and inputs.** Controller A owns future Miniship cohorts.
  At 05:16 IST it verified one qualified local 2.1.25 build 88022
  C6-v4 factory, `laya-59c53c0c75f041c987e56e2680c9c205`, at tick
  528350. Four reloads are evidence for that one factory. Starship was on
  hold at the audit cutoff. Check the controller queue, physical predecessor closure and each
  validation decision before interpreting any continuation as released.
  [Controller input and queue receipt](../../data/laya-orchestration/miniship-2125-20261128/purple-science-planning-handoff-20261128.md)
- **Cohort sizing.** A two-arm comparison uses 120 jobs, three arms 150,
  four arms 180 and five arms 200. The controller freezes validation and
  continuation separately and accounts for every planned trial.
  [Host scheduler](Laya_Host_Scheduler.md) · [Variant rules](laya_variants/README.md)

## Miniship experiments armed on 2026-11-28 at 05:53 IST

Controller A verified 240 planned trials in four disposable build 88022 stages.
At registration both validation coordinators were waiting and both continuation
units were waiting for review. All rows had zero attempts and reservations.

| Comparison | Common frozen revision | Validation seeds | Continuation seeds |
| --- | --- | --- | --- |
| Standard vs guarded pipe transfer | `849c7133` | 98300–98308 (18 jobs) | 98309–98359 (102 jobs) |
| Science-v3 guided vs AWR, beta 2 / epsilon 0.04 | `59fb17bf` | 98400–98408 (18 jobs) | 98409–98459 (102 jobs) |

Purple validation follows physical closure of the existing AWR v2 continuation.
Science-v3 validation follows physical closure of purple validation. Each
continuation requires its own positive native mechanism review, terminal
validation status hash, frozen continuation spec hash and physical cleanup.
The deadline is December 8 at 18:00 IST. The native drill identity probe returned
a negative result on all four builds, so automatic reclamation skips unbound
drills. [Queue, unit and model receipts](../../data/laya-orchestration/weekly-structural-20261128/purple-and-science-v3-miniship-arm-receipt-20261128.json)
· [Drill qualification](../../data/laya-orchestration/weekly-structural-20261128/managed-drill-binding-native-12a05ea7-20261128/receipt.json)

Controller A owns both terminal reviews. It will report lab inventory and
working status by lab ID and tick, with force-wide consumption recorded
separately. The queue has one qualified C6 factory. A second independent
capture and exact reload are documented for the next authorized C0 opportunity.
[Controller follow-up](../../data/laya-orchestration/miniship-2125-20261128/purple-science-planning-handoff-20261128.md#follow-up-for-the-first-different-c6-factory)

## Starship resumed on 2026-11-28

The user authorized up to 30 concurrent disposable worlds. Controller B
verified the adaptive ceiling and independently reloaded C6-v4 generation
`laya-424e4455968e45fa92325800a4434c08` on build 88022 at tick 592087.
Its creator seed 97100 differs from Miniship's 97102. Both factories share
the same C0 starter map.

At 12:22 IST four of the 18 purple pipe-transfer validation jobs were
running and 14 were queued. The arms share revision `849c7133` and use
nine matched seed pairs, 98501–98509. Controller B owns the terminal
native review before continuation. Controller A retains the Miniship
freezes and reviews. [Qualification and launch receipt](../../data/laya-orchestration/weekly-structural-20261128/starship-independent-origin/purple-independent-origin-receipt-20261128.json)

On November 28 at 12:37 IST, every purple validation row had been admitted.
Controller B added a parallel science-v3 validation on the same qualified
Starship factory, plus a guided C0 reference to measure full-start MP4 and
strict C9. The initial science-v3 coordinator omitted the model pin. Its
13 infrastructure failures and five pre-start cancellations are retained.
The replacement uses the pinned coordinator and arms at `59fb17bf`, on
nine matched seeds 98700–98708. B verified the live AWR model argument.

The C0 reference covers seeds 98800–98829 in three identical 10-job
shards to fit the launcher's single-arm limit. The first admissions reached
the running state. Purple and science-v3 each have 102 more jobs frozen
behind their own terminal native review and physical cleanup.
[Starship queue registry](../../data/starship-sync/laya-orchestration/laya-loop/queue.json)

## Where to read

- Contracts: [runner contract](Laya_Clean_Runner.md), [strategy rules](Laya_Strategy_Guidelines.md),
  [architecture](../architecture.md), [variant adoption](laya_variants/README.md).
- Results: [cohort results index](Laya_Cohort_Results_Index.md) and `CURRENT_STATUS.md`.
- History: the [October 2026 ledger](../archive/rl/Laya_Handoff_Ledger_2026-10.md) holds the October 8–21 evidence
  index and the dated campaign records through October 29; dated October reports are in
  [`docs/archive/rl/`](../archive/rl/README.md); the September 21 stopped-state handoff is
  [archived](../archive/rl/Laya_Current_Handoff_2026-09-21.md). Dated handoffs and reports are evidence; do not treat
  their start/stop instructions as current service ownership or reset authority. No real-base promotion is authorized.

## 2026-11-09 22:40 IST — running cohorts and converged history

Running from frozen copies: C85 A/A calibration (`ccbecab` ×2), C86c requester-free PM cell (`ccbecab` / `5e3e3c1` / `caf4b7b`) and C87 long-handed inserter stock (`ccbecab` / `b42adaf` / `48cc79f`); C83 stays paused by its manipulation gate. The experiment control is the reference line `ccbecab`; main's runtime is not the experiment baseline. All experiment branches through C87 are in the history of `convergence/laya-experiments-20261109`, and per-arm results are in [cohort performance](Laya_Cohort_Performance.md).

### 2026-11-17 01:00 IST — scoped item production counter verified offline

Replaced plastic/advanced-circuit recipe-labelled machine lifetime totals with
force/surface per-item production statistics. Recorded basis, scope, query tick
and sampled generation; observed reset/scope/clock boundaries persist through
unavailable intervals, bounded-history eviction and restart. Modern/legacy
baselines remain incomparable (unknown), with no silent rebase or fence change.
Independent review found one P2 gap; parent reproduced all nine boundary/gap
cases failing, corrected it, and verified session/sidecar/monitor regressions.
147 focused and 1,994 fast tests passed, one skipped, exit 0. C6 consumer rule,
predicate versions and factory/cap/loan/research decisions are unchanged.

The prior 90-minute diagnostic is fully assessed and physically cleaned:
101-ghost copper route completed, 10,513 cable crafts; PM remained unplaced
with zero cumulative crafts. Steel's direct-mining seed exhausted accessible
ore; exact rung reselection still needs retained source/capability facts.
Lifecycle: no active campaign changed. Commit before a short separate frozen
2.1.24 counter smoke; live candidate evidence remains pending. Research stays
off, no push, controller freezes untouched. Local evidence:
`data/laya-orchestration/parent-next-setup-20261116/item_production_helper_runs/`.

### 2026-11-17 01:45 IST — optional native steel capability/source evidence verified offline

Native counter smoke `09da1aaf` is fully assessed and cleaned: recipe retarget credited 0, real AC output credited 1,
PM unplaced with 0 crafts. The next steel fact capture is default OFF (`--capability-facts`): exact native line
query/reply/scope/tick, the actual capability boolean/basis and first missing rung, and the exact saved steel-plan hash
plus native seed/source/recipe/inventory/power read states. Independent review found two P2 evidence gaps; the parent
reproduced 8 failures and corrected correlation and absence/error coverage without a second delegate. Final: 118
focused and 2,019 fast passed, 1 skip, exit 0. No recovery, geometry, gate, cap, loan, persistent, donor, catalog,
reclaim or release policy change. Native diagnostic validation is pending; no active freeze changed. The next separate
diagnostic retains the missing steel measurements from the same validated version-4 C4 (tick 495062, private pack),
bounded to 60 game minutes, 200 steps and 7,200 s wall. Research OFF, standard research retained, no push,
controllers untouched.

### 2026-11-17 03:49 IST — exhausted owned steel source recovery verified offline

The `f0dcd7ad` diagnostic is terminal, physically cleaned and assessed: the exact native line query plus owned health
proves drill exhaustion, a drained feed, an absent current furnace recipe, steel rung reselection and 12 unchanged
spent-plan retries. Shared recovery now recognizes the original constructor-owned mined seed, verifies the empty
native drill census, and uses a funded pure-iron side pickup and shared belt route into its existing steel furnace.
Every seed entity and provider remains. Explicit source/pickup belts and two inserters are priced; the source pickup
uses an ordinary funded power connection. The original iron through-terminal and splitter seam remain available to
unchanged normal steel promotion. Unit/plan bindings and the route persist in the existing version-4 seed sidecar
across funding waits and restart. Submission and full construction observations establish later output baselines;
buffered earlier crafts cannot earn delivery credit.

Independent review found 1 P1, 2 P2 and a conditional promotion objection; the parent corrected these without another
delegate. Eleven regressions failed before correction; 136 focused and 2,066 fast passed, 1 skip, exit 0. Native
intake/routing/power/crafts/provider-delivery efficacy and PM acceptance remain unverified. No cap, persistent, donor,
catalog, reclaim, release or promotion-admission changes. Lifecycle: commit, then one frozen diagnostic using the exact
version-4 C4 (tick 495062, private matching mods) with a validated 90-game-minute budget, 200 steps, 7,200 s wall and
7,500 s unit cap. No active freeze changed; research OFF, standard research retained, no push, controllers untouched.
Evidence: `data/laya-orchestration/parent-next-setup-20261116/steel_source_recovery_helper_runs/`.

### 2026-11-17 18:54 IST — stocked logistic alternative for retained steel seed verified offline

The completed `5ebb136b` replay is assessed and physically cleaned: 200 attempts, 153 source waits, zero selected feed
plans, PM unplaced. Both source-side pickups conflict with iron-district reservations before furnace routing. New
shared recovery keeps legal belt routing first; one-furnace low-demand logistics can instead use an existing
allocatable requester beside its powered intake. The construction allocator excludes requester/buffer WIP, foreign
reservations and other pending ghosts. Funded retries keep the stock-only constraint and cannot request logistic-chest
manufacture. Plan/hash/seed/source bindings, construction and later craft/provider baselines persist. Native delivery
remains unverified.

Independent review found 2 P2 (no P1); the parent reproduced 5 failing regressions and corrected the stock/funding
recursion plus requester/inserter retirement after proven replacement steel delivery, without another delegate. 119
focused and 2,086 fast passed, 1 skip, exit 0. No cap, catalog, loan, donor, persistent or promotion-admission change.
Existing belt recovery records without `transport_mode` still resume. C5-v3 integration is inherited; the completed
replay's C5-v2 evidence stays separate. Latest integration `c2ee6a2b` includes the owner's `4f872643`; primary
unrecognized changes preserved.

Lifecycle: commit, then a separate frozen disposable 90-game-minute / 200-step / 7,200 s diagnostic from the exact
version-4 C4 (tick 495062, private matching mods); existing active cohorts and freezes untouched. Predicted
observation: funded two-entity input, bot completion, later retained-furnace steel crafts and an exact-provider
increase, then PM progression or the next measured dependency. No live efficacy or adoption yet. Research OFF,
standard research retained, no push, one-shot assessment only. Evidence:
`data/laya-orchestration/parent-next-setup-20261116/steel_logistic_recovery_helper_runs/` (primary checkout); previous
terminal assessment `data/laya-orchestration/pm-steel-source-recovery-20261117/`.

### 2026-11-22 18:45 IST — C7 frontier and compact mall reservation reconciliation

Five frozen C0 observations reached strict C6 in three runs and strict C7
in zero. All five ended with zero chemical pack production, zero consumption
and zero labs. In the three C6 runs, 25 selected chemical production actions
returned 19 material shortages, four prerequisite deferrals and two
prerequisite advances. The measurement-only objective exposed no lab or
research menu across 1,559 decisions.

The planner now scopes reservations to the selected compact half, keeps
another plan from silently reusing that bill, and checks the booked machines
for production before release. The scheduler records both the declared and
observed missions. Fast verification passed 2,148 checks with one skip.
Mining Productivity 4 was queueable on the unchanged standard origin in an
isolated paused preflight. Its actual lab bill requires red, green, blue and
purple packs. The ensuing paired C0 smoke uses the same research mission in
both arms and stops on strict C7 or its time budget. Its job plan lives in
the local experiment registry under laya-c7-cell-reservations-smoke-20261122.

### 2026-12-09 03:36 IST — Wave 18 started (C6 resume, 3 arms x 4 seeds, 6x)

Cohort `laya-miniship-2126-c6-seq-shared-w18-12-20261209`, unit
`laya-miniship-2126-c6-seq-shared-w18-12-20261209.service`, frozen `65c7ab19`,
deadline 2026-12-09 09:00 IST, 1M ticks, `max_workers` 4, dynamic ports
40000-46999, C6 checkpoint generation `laya-542ea1b0b8b4474681076e01757ae58a`.

Wave 18 verifies three Wave 17 findings that are not yet live-confirmed: starved
loan donors return their native feedstock cells, repeated `producing` pokes cool
down for 1,800 ticks, and paired-mall resume tolerates a sibling chest section.
It is also the first live exercise of the reproducible 20% helper sample:
`freeze.json` records `helper_sampled_jobs` `C6-seq_shared-s99602` and
`C6-control-s99602`, which run the post-run helper on `opencode/muse-ember-1.1-free`
with reports, state and transcripts under the cohort's `laya_helper_runs/`.
The other ten jobs keep `--no-helper`; all twelve stay in cohort accounting.

Wave 17 (`3e35b540`) closed 12/12 without progressing past red science: every job
still showed `copper-cable:output_blocked` with `copper-ore:short`,
`copper-plate:under_capacity` or `power_limited` chains. A read-only forensic
audit of that copper and power wall is running; its ranked fixes are queued
behind this cohort.

### 2026-12-09 04:06 IST — Wave 19 queued behind Wave 18 (59286b7f)

Cohort `laya-miniship-2126-c6-seq-shared-w19-12-20261209`, unit
`laya-miniship-2126-c6-seq-shared-w19-12-20261209.service`, frozen `59286b7f`,
`after: laya-miniship-2126-c6-seq-shared-w18-12-20261209`, deadline
2026-12-09 10:30 IST, same C6 checkpoint, seeds, 6x speed and 1M ticks.
Helper sample (`helper_sample_rate` 0.20): `C6-seq_shared-s99607` and
`C6-seq_shared-s99602`.

Wave 19 verifies five fixes, each with a falsifiable live signal:
1. Dedicated science reserves the next owned trunk branch footprint, and a
   blocked unsubmitted branch recovers through a funded underground bypass.
   Signal: `foundation_trunk_site_wait` must not reappear on the two Wave 17
   collision jobs, and green science must commission.
2. Packet rows expose the unreserved bill, supplier reachability, cargo, craft
   and delivery deltas; the board exposes per-outlet occupancy and per-grid
   generation, load and satisfaction. Signal: the menu must distinguish a
   filling bill from a starved supplier and an unresolvable placement.
3. Loan telemetry separates net, transferable, locked and sourceable stock, and
   the bounded transfer reclaims one craft's worth from a stalled sibling loan.
   Signal on seed 99602: a positive reclaim receipt and advancing pole and
   advanced-circuit craft counters. Network `reachable` may stay zero while a
   direct reclaim delivers; repeated `moved 0` with positive `sourceable` stock
   and flat craft counters would confirm a delivery defect.
4. `power_bridge` and `bootstrap_steam` are selectable operations offered from a
   dead local grid or a measured joined-network deficit. Signal: after a
   dead-grid observation, usable pole stock must rise or a bridge must power
   the affected grid before the next science-line attempt.
5. No option IDs, weights or selection rules were added; the healthy-world menu
   is unchanged.

Wave 18 (`65c7ab19`) remains the live cohort: `owned_mall_resume_wait` fell
27 -> 0, `producing` 167 -> 87, `mall_loan_input_unavailable` 72 -> 42, and both
sampled jobs produced Muse Ember helper findings under the cohort's own
`laya_helper_runs/`. No job progressed past red science.

### 2026-12-09 06:40 IST — Wave 20 queued behind Wave 19 (6f07dc61)

Cohort `laya-miniship-2126-c6-seq-shared-w20-12-20261209`, unit
`laya-miniship-2126-c6-seq-shared-w20-12-20261209.service`, frozen `6f07dc61`,
`after: laya-miniship-2126-c6-seq-shared-w19-12-20261209`, deadline
2026-12-09 12:00 IST, same C6 checkpoint, seeds, 6x speed and 1M ticks.
Helper sample: `C6-seq_shared-s99605` and `C6-seq_shared-s99607`.

Wave 20 verifies six changes, each with a falsifiable live signal:
1. Typed faults attach to the attempted option, so a repeated
   `infrastructure_collision` with unchanged stock, allocation and site sets the
   unchanged-failure fact and the existing `mission.ops-no-blind-retry` rule
   fires. Signal: identical collisions before an alternate or wait fall from
   19 to <= 3.
2. Steel checks its full footprint against live occupancy and reservations
   before funding, and a blocked site with no legal alternate returns
   `details.cause = "no_alternate_site"`.
3. The board reports outlet delivery separately from installed capacity.
   Signal: copper plate reports a delivery shortfall whenever measured delivery
   is below 10% of demand.
4. The lab grid reserves each of its twelve lane entrances and the upstream
   tile. Signal: a validated green route, green and red in the same lab, and
   continued red delivery. An already-installed belt on a lane predecessor
   still blocks that lane, so this cannot rescue an existing world.
5. Loan refusals name the ownership case, and donor probes report the candidate
   and first rejected guard. Signal: a named ownership refusal followed by a
   donor check once exclusive; a positive donor count followed by a reclaim
   receipt and an advancing receiver craft.
6. A blocked steel site offers an alternate `steel_site` parameter.
   Signal: an attempt with a different `steel_site`, then steel past 5/10 rungs
   or pumpjack stock 1.

Wave 19 (`59286b7f`) remains the live cohort. Its audit corrected an earlier
misread: the first lab IS built in every started job (eight in Wave 18, six in
Wave 19) and red reaches it; "0 entities" was only the placement
acknowledgement. The green route was the real gap.
