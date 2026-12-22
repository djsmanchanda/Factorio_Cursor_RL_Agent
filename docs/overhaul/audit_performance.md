<!-- Path: docs/overhaul/audit_performance.md | Purpose: Quantify Miniship Laya runtime and construction costs and bound the gains available from a rewrite. -->
# Laya performance audit · 2026-12-22 IST

**3.148 wall seconds, 829 game ticks and 4.06 net installations per decision.** Ten fresh C0 controls took **15,735 runner seconds** for **4,999 decisions** at **264 UPS** pooled. Control medians were **29m28s**, **535 decisions** and **483,962 ticks**. Across all 70 jobs the median was **29m49s**, **522 decisions**. All 70 hit the progress guard. **0/70 reached strict C9**. This measures time to stop. Time to finish mining-productivity-4 remains unknown.

**At least 35.8% of runner wall time was inside RCON.** One recipe lookup path used 15.9% alone. File arrival checks took 0.22% in retained traces. Over the full runner window, timed Python iterations consumed 27.5% of one logical CPU. A live pair averaged 0.83 logical CPU and 581 MiB proportional RAM. A single scheduled world delivered 310 UPS versus 266 at 14 worlds, both requesting 360.

## 1. Where the time went

Measured on Miniship, 2026-12-22 13:10–15:36 IST. Control arm, all ten seeds, Factorio 2.1.26, game speed 6×, live, 7,200 s allowance, no tick cap. Pooled per-decision rates divide totals by 4,999. Run columns are arithmetic means so they add. Concurrent jobs overlap in host time.

| Exclusive runner wall bucket | Total s | s/run | ms/decision | Share |
|---|---:|---:|---:|---:|
| Execute selected non-wait operation (4,776) | 10,034.1 | 1,003.4 | 2,007 | 63.77% |
| Other in-loop work, including economics and invocation readbacks | 2,349.0 | 234.9 | 470 | 14.93% |
| Menu construction, including live reads | 947.4 | 94.7 | 190 | 6.02% |
| Observations (10,108 timed calls) | 842.0 | 84.2 | 168 | 5.35% |
| Outside timed iterations, including status, checks and finalization | 778.7 | 77.9 | 156 | 4.95% |
| Explicit clock waits (223) | 662.0 | 66.2 | 132 | 4.21% |
| Research reads | 90.7 | 9.1 | 18 | 0.58% |
| Timed journal writes | 15.9 | 1.6 | 3 | 0.10% |
| Guided policy | 15.3 | 1.5 | 3 | 0.10% |
| **Runner total** | **15,735.0** | **1,573.5** | **3,148** | **100%** |

Coordinator `server_seconds` from preparation to recorded runner exit totaled 16,333.4 s (1,633.3 s/run, 3.267 s/decision). Of the extra 59.8 s/run, 23.4 s preceded coordinator `started`. Queue time excluded. All ten cleanup flags true. The last progress reset to stop spans 191,148 ticks pooled (4.61% of ticks), with 2–53 further decisions per run. Shortening this guard could change outcomes.

The following measurements **overlap** the buckets above. Runner work, socket waits and the unpaused simulator advance concurrently. Adding CPU, RCON wall, sleep and simulation would double count.

| Activity | Total s | s/run | ms/decision | Interpretation |
|---|---:|---:|---:|---|
| Timed loop thread CPU | 4,331.3 | 433.1 | 866 | Measured by thread clock over 14,956.3 wall s |
| Of which non-wait operation CPU | 2,499.0 | 249.9 | 500 | Includes planning, execution, serialization and profiler overhead |
| Retained calls entering `planners/` | 1,066.4 | 106.6 | 213 | Inclusive wall proxy for geometry and validation, across 3,357 operations |
| Loop off CPU | 10,625.0 | 1,062.5 | 2,125 | Wall less thread CPU, including descheduling, I/O and sleeping |
| RCON command spans | 5,631.6 | 563.2 | 1,127 | Lower bound, including 5,589.5 s receiving packets |
| Report collection | 147.6 | 14.8 | 29.5 | Includes retention and file checks |
| File wait helper | 35.3 | 3.53 | 7.1 | 8,588 retained calls, 4.11 ms each including stat and JSON parse |
| Exact infrastructure wait helper | 1,484.6 | 148.5 | 297 | 878 calls, mean 1.69 s, can yield while still pending |
| Area ghost wait helper | 271.1 | 27.1 | 54 | 411 calls, mean 0.66 s |
| Live simulation window | 15,718.1 | 1,571.8 | 3,144 | 4,146,340 ticks through final decision, wall starts before first sampled tick |

**CPU and idle limits.** The trace times whole stages with a CPU clock and call edges with a wall clock. The 213 ms proxy sums non-planner → planner edges, including validation, omitting work in `orchestrator/` and potentially counting re-entry. Pure planning CPU is unresolved. Operations containing visible planner calls consumed 2,183.8 CPU s altogether. Policy alone used 11.4 CPU s. At 6× the same tick span requires 11,518 s even at 360 UPS. The gap to 15,718 s includes command service and host contention. It cannot be labeled idle.

**Sleep estimate.** Explicit waits took 661.93 s inside the adapter, including 3.96 s in RCON and 0.46 CPU s, so about 658 s (132 ms/decision) were sleep or scheduling delay. In the two construction helpers, subtracting visible direct child edges leaves about 1,723 s (345 ms/decision) dominated by polling sleeps, with untraced work and scheduling mixed in. Built-in sleep calls are absent from the retained edges. Neither residual establishes wasted time or Factorio idle.

Timing sources at `bac5d652` are `training/laya_ops_runner.py:2883–2934,3609–3641,3703,4076–4082,4113–4160,4237–4265,4344–4358,4381–4388`, `training/laya_clean_runner.py:425–446`, `orchestrator/construction_coverage.py:276–316,390–454` and `orchestrator/stage_services.py:148–191`.

### RCON and file traffic

- **353,549 visible commands**, 35,355/run, 70.72/decision, **15.93 ms/call** weighted mean. Run means 12.75–19.82 ms. This includes Factorio scheduling, Lua and any file creation inside the command. No individual-call p95 is recoverable. 713,172 visible raw packet reads. Each command sends one request plus a pipelined marker and consumes through the marker, so packets and round trips differ (`tools/rcon_client.py:35–61,76–101`).
- `training/laya_run_log.py:101–154` records only project edges, top 128 by inclusive time. 4,748 of 4,776 non-wait operations truncated. The 14,997 spans cover policy, operation or wait, and post-observation. Pre-reads, research and menu calls lack full traces. The 353,549 count is a floor. It includes 346,969 operation calls, 4,999 post-read calls and 1,581 clock calls.
- **Byte sample, separate live jobs.** At 17:19:04 IST, 13 runners in `science-core-smoke2-8` and `science-plates-smoke-6` had 39 loopback sockets and 4,477 completed decisions. Linux TCP counters (`ss -ntip`, runner PIDs, bytes acknowledged less SYN, bytes received) averaged **72.31 MB sent and 25.68 MB received per active runner so far**, or **210.0 kB out + 74.6 kB in per decision**. At 499.9 decisions this projects to **105 + 37 MB/run** in decimal units. Includes setup and in-flight work, excludes closed connections, IP headers and file payloads. No historical byte ledger or exact bytes per command.
- The common observation sends Lua source plus JSON, writes a UUID report, tries an immediate read, polls only on failure and unlinks it (`training/laya_saved_world.py:418–485`). The source comment's ~400 kB would imply ~404 MB/run at 1,011 reads if all had that size. **Scenario only**. Scoped terrain and catalog caching change payload size. File polling begins at ≤10 ms and backs off (`orchestrator/game_bridge.py:161–200,309–318`). The 4,999 traced post-reads took 539.8 wall s and 363.8 CPU s, including 163.2 s in RCON. JSON conversion and validation merit separate timers.

### Hot paths

Retained inclusive wall seconds across ten runs. Rows nest and use different call edges. The traces report `operation_session.py:785` and `autonomous_builder.py:19020` in the freeze. Citations below use the requested worktree.

| Path | Calls | Wall s | Finding |
|---|---:|---:|---|
| `orchestrator/operation_session.py:788` → `orchestrator/autonomous_builder.py:15360` (`ensure_produced`, all callers) | 2,955 | 6,069 | Demand and prerequisites, including waits |
| `orchestrator/autonomous_builder.py:8882` produce_to_demand | 2,552 | 5,154 | Named produce operations alone used 3,917 s of RCON |
| `orchestrator/live_base.py:148,185–207` find_line → _sc | 51,790 | 2,503 | 48.3 ms/call, scans machine tiers and ghosts, filters recipe in Lua |
| `orchestrator/construction_coverage.py:801,1028–1039` _submit | 10,323 | 2,055 | Includes preflight and configuration. Calls do not equal new placements |
| `orchestrator/dedicated_science.py:2518` advance_science_line | 1,484 | 1,946 | Nested supply planning |
| `orchestrator/autonomous_builder.py:7702` _plan_line | 957 | 1,392 | 1.45 s/call including live work |
| `orchestrator/live_base.py:2243,2221` transferable_items + available_items → _sc | 44,790 | 758 | Distinct stock semantics must survive batching |
| `planners/plan_validation.py:117–145` validate_electric_plan_schema | 30,981 | 694 | 22.4 ms/check, nested within generators |
| `planners/smelter_block.py:397–414` generate_managed_refinery_plan | 3,760 | 517 | 138 ms/call, base then adapter validation |
| `planners/belt_bridge.py:373,437` plan_belt_route | 984 | 283 | 287 ms/call, 104 operations, 150 s in fresh route estimates |

The two largest callers into `find_line` were `_production_started` (`orchestrator/autonomous_builder.py:19026–19065`, 1,104 s) and `live_intermediate_demand` (`orchestrator/intermediate_scaling.py:110–142`, 1,077 s). The latter already has a batched branch. The hottest retained Python self times were `previous_steps` (18.6M calls, 59.8 s), `_advance` (131.2M, 58.7 s) and `queue_candidate` (2.74M, 38.9 s) in `planners/belt_bridge.py:389,210,626`. These are profiled wall times, sensitive to tracing overhead.

Operation outcomes give a separate view. Infrastructure construction waits cost 1,865 s over 453 decisions, temporary mall batches 1,505 s over 1,002 and material shortages 1,327 s over 535. Each includes the work before the result was known. A material refusal can happen before any ghost exists.

## 2. Decisions and placements

| Control seed | Decisions | Wall s | s/decision | Ticks | UPS | Ghosts placed | Net installed | Net/min | End ports |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 206193 | 233 | 633 | 2.72 | 136,098 | 215 | 355 | 351 | 33.3 | 7 |
| 206196 | 684 | 1,895 | 2.77 | 542,353 | 286 | 3,563 | 3,520 | 111.5 | 17 |
| 206197 | 343 | 1,083 | 3.16 | 264,573 | 245 | 1,406 | 1,394 | 77.2 | 14 |
| 206198 | 566 | 1,642 | 2.90 | 445,121 | 271 | 1,914 | 1,863 | 68.1 | 18 |
| 206199 | 639 | 2,125 | 3.32 | 572,789 | 270 | 3,630 | 3,595 | 101.5 | 17 |
| 206203 | 206 | 482 | 2.34 | 109,898 | 229 | 139 | 139 | 17.3 | 7 |
| 206205 | 708 | 2,079 | 2.94 | 522,803 | 252 | 1,945 | 1,919 | 55.4 | 18 |
| 206207 | 689 | 2,485 | 3.61 | 662,878 | 267 | 3,536 | 3,473 | 83.8 | 21 |
| 206208 | 427 | 1,341 | 3.14 | 339,427 | 253 | 1,487 | 1,461 | 65.4 | 17 |
| 206209 | 504 | 1,970 | 3.91 | 550,400 | 280 | 2,590 | 2,565 | 78.1 | 23 |

**20,565 acknowledged ghosts**, zero direct entities, **4.11/decision, 78.4/wall minute**. Sum the runner's successful placement messages. Only 8,242 remain in 1,833 layout reports because of retention. **20,280 net installations**, 2,028/run, **4.06/decision, 77.3/wall minute**, from terminal minus initial player infrastructure excluding robots and ghosts. Removals, replacements and still-pending work separate these counts. No inference that all placements delivered product.

The median of run means is 3.04 s and 790 ticks/decision. Across 4,989 actual consecutive decision gaps the median is 582 ticks, p95 1,988, max 37,668. Strict control reach C2 1/10, C4 5/10, C6a 5/10 and C6 3/10. All arms together took 102,006 runner seconds, 30,871 decisions, 27.11M ticks, 30,680 thread CPU s and 64,425 operation s. Arm medians varied from 341 s (duplicates) to 2,254 s (commission). Stopping early confounds apparent throughput.

## 3. Capacity, simulation and map

Measured 2026-12-22 00:00–17:18:39 IST from `data/laya-host/history.jsonl`. 596 scheduler records with positive slots, 6× only and one UPS sample per slot. Selected rows show medians of overlapping windows. One slot means one scheduled world, with possible unrelated host work. These are observational loads, with changing seeds, phases and ceilings.

| Scheduled worlds | Windows | Actual UPS/world | Effective speed | Total UPS | Slow-tail UPS¹ | Available GiB | Package °C |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1 | 49 | 309.9 | 5.16× | 310 | 310 | 17.1 | 76.5 |
| 4 | 32 | 306.1 | 5.10× | 1,224 | 296 | 18.1 | 89.3 |
| 8 | 53 | 280.5 | 4.67× | 2,244 | 258 | 14.2 | 94.8 |
| 12 | 33 | 270.8 | 4.51× | 3,250 | 236 | 12.1 | 95.2 |
| 13 | 186 | 267.7 | 4.46× | 3,480 | 228 | 11.6 | 95.2 |
| 14 | 104 | 266.2 | 4.44× | 3,727 | 224 | 11.2 | 95.2 |
| 15 | 17 | 258.6 | 4.31× | 3,879 | 215 | 11.1 | 95.2 |
| 16 | 19 | 244.4 | 4.07× | 3,911 | 213 | 14.3 | 95.2 |

¹ Scheduler `ups_p95` is the **5th percentile** of actual UPS divided by speed. Table multiplies back by six. `ups_p98` uses the 2nd percentile. Source `tools/laya_host_scheduler.py:202,420–473`. At 16 versus 14, median aggregate throughput rose just 4.9% while per-world UPS fell 8.2%.

**Live capacity.** At 17:19:04 IST, Ryzen 7 6800H, 16 threads, 28.1 GiB. Mean of 13 active science servers and their 13 Python runners, excluding other Factorio processes. Process CPU is lifetime CPU/elapsed (`ps`), memory from RSS and `/proc/PID/smaps_rollup`. Ages 633–1,640 s.

| Process | RSS MiB | PSS MiB | Logical CPU |
|---|---:|---:|---:|
| Factorio | 523.8 | 475.6 | 0.608 |
| Python runner | 118.2 | 105.2 | 0.226 |
| Pair | 642.0 | 580.8 | 0.834 |

At the observed duty cycle a typical 1,573.5 s run would use ~957 server CPU s (~191 ms/decision), **extrapolated** across different jobs. This combines simulation, Lua, RCON and engine work. Native simulation alone is unprofiled. Runners' loop CPU above is measured on completed controls. Frozen runtime settings specify one Factorio update thread, no CPU affinity.

**Admission.** Live `data/laya-host/config.json` supersedes the Dec 21 figures in `docs/rl/Laya_Host_Scheduler.md:11–31`. Performance mode, min 4, max 30, manual ceiling **16**. At 17:16:38, 13 active, target 12, 13 queued, 11.55 GiB available, 95.2°C. Hold floors 36.5/36 normalized (219/216 actual), growth 37.5 (225). Two unhealthy samples can cut one slot, settling 4 × 180 s. Soft thermal limit 96°C after three samples, hard 97°C cuts two, reserve 4.5 GiB. See `tools/laya_host_scheduler.py:475–502,530–615,1003`.

The day's filtered records include 18 unhealthy reductions and zero thermal or memory reductions. The UPS tail, controller ceiling and CPU demand constrain growth first. Temperature has little headroom. At 13 slots the median available memory above reserve could fit ~12 additional pairs on PSS alone. Even giving all 16 threads to the existing workload implies only ~19 pairs at unchanged demand. Both extrapolations ignore host overhead and load-dependent slowdown.

**World size.** Terminal saves were 3.73–3.92 MB compressed. Player-force entity counts ranged from 150 to 3,606 including ghosts and flying robots. Median stationary built count 1,900, starting at nine. Of 20,370 stationary entities total, 11,750 were transport belts and 3,637 pipes. Of 889 observed machines, 167 reported `working` at the terminal samples (median 16 working per world). That is a momentary production status, distinct from engine-active entities. See `training/laya_saved_world.lua:52–105`.

The 256×256 survey box (`training/laya_saved_world.py:29`) covers 64 chunk areas. It is **not a map boundary**. Terminal machine, pole and port centers alone occupied 17–68 distinct 32×32 chunks per world (median 52.5, floor coordinates divided by 32). Seed 206209 spanned x −420…196 and y −249…69. Generated chunk count, active chunks, all-force entity count, enemy state and pollution settings were absent from these records. No evidence supports attributing an UPS loss to them. Cropping to the survey box would remove real factories.

The measured command costs point to the repeated scan in `orchestrator/live_base.py:185–207` plus the player-force entity survey in `training/laya_saved_world.lua:52–105,144–161`. The scoped path skips resource sampling at line 382. The main mod checks transfer expiry every 30 ticks and production watches every 60 (`factorio_mod/control.lua:22–24`, `factorio_mod/production_startup.lua:36–43`). The loaded lab does call two fixtures and episode sampling **every tick**, plus orphan cleanup every 600 (`factorio_training_lab/control.lua:27–34`). Fixtures return early without state (`smelting_fixture.lua:123`, `production_fixture.lua:69`), and `episode_measurement.lua:558` iterates episodes. Measure their empty cost before changing the mod set.

## 4. Construction and delay attribution

**50 construction and 50 logistic bots**, one installed roboport and 30 in provider stock at the start. 50 construction bots in one network in **4,999/4,999** decision samples. Final ports 7–23, median 17. Initial `worker-robots-speed-1` through `-6` flags true in all ten. The flags omit the infinite technology level and exact speed modifier (`training/laya_saved_world.lua:229–234`). No basis to assume a further cheap 10× research gain.

The saved digest retains each network's actual `reserved` placement items (`training/laya_ops_runner.py:4026–4028`, `training/laya_saved_world.lua:129–161`). For these single-network builds this approximates covered ghosts at one item per placement. It excludes uncovered ghosts and differs from policy stock reservations. Use the earlier sample until the next decision, weighted by elapsed ticks across 4,111,222 ticks. Quarter boundaries are relative to each run's first and last decision, intervals assigned by start.

| Run quarter | Mean pending item units | Ticks with pending work | Mean busy bots | All 50 busy |
|---|---:|---:|---:|---:|
| First | 3.49 | 27.7% | 2.37 | 2.3% |
| Second | 8.38 | 44.1% | 5.72 | 5.6% |
| Third | 25.50 | 50.8% | 11.51 | 16.4% |
| Last | 18.13 | 39.4% | 7.64 | 12.3% |
| **All** | **13.85** | **40.5%** | **6.80** | **9.1%** |

Peak sampled pending bill 392. All bots available for 58.8% of sampled ticks. The ten terminal snapshots had ten actual ghosts total, nine in 206198 and one in 206208. Burst saturation matters much more than the full-run utilization suggests.

**Ghost to built, estimated.** Integrating the queue gives 56,947,017 pending item-ticks divided by 20,565 acknowledged ghosts ≈ **2,769 ticks, 46.2 game seconds or 10.5 wall seconds per ghost** at pooled UPS. Using the later sample yields 2,829 ticks. Both are occupancy/throughput proxies subject to sparse sampling, cancellations, unseen short jobs, outstanding endpoints and uncovered work. They do not bound the true mean.

**Independent readback.** Join `clean-decisions.jsonl` operation_observation to `server/script-output/operation-invocations-*/*.json` by operation ID, subtract each submission report tick from the first fully installed observation's decision tick and weight by ghost actions. 39 completed operation groups, 444 actions, mean **3,162 ticks**, median **885**. Starter actions averaged 587 (243), extensions 6,655 (186). Only 173 actions also had retained reports proving every action newly placed. Group completion, late polling and the decision timestamp preceding the survey distort individual latency (`orchestrator/operation_invocations.py:412–455`). Example 206193, invocation `2d7275a54500434489bae61ed26f9cb9`, ten placements at 239217 and 239407, all observed installed at decision tick 239727. The build event handler at `factorio_mod/control.lua:73–93` lacks a per-ghost timestamp journal for Nauvis.

**Items versus robots.** The true causal time split cannot be recovered. Two complementary estimates have different denominators.

- Across all pending item-ticks, **86.9%** occurred when no bot was available. **4.2%** were uncovered by provider/storage inventory, summing positive deficits per item. These overlap. Cargo in flight is outside provider stock. Across time with any pending work, **16.7%** had every bot idle and a stock deficit, a useful signal for investigating item availability or other dispatch barriers.
- In 422 infrastructure-wait decisions with diagnostics (853 ghost observations), **818 already assigned or in transit**, **35 stocked but zero spare bots**, **0 unassigned with explicit item deficit**. Weighting each observation by its enclosing wait gives **95.9% assigned, 4.1% busy without assignment, 0% item-only** of 1,472 sampled ghost-seconds. End-of-wait labels are retrospective proxies. All 20 raw `missing_material` labels fell into assigned/transit. These waits select funded infrastructure and exclude pre-submission shortages. See `orchestrator/construction_coverage.py:345–358,393–419`.

## 5. Ranked rewrite choices and 10× tests

Estimates below hold other costs fixed. Gains overlap. No treatment was deployed or benchmarked.

1. **Run speed — reduce repeated remote reads first, then game work per milestone.** Extend `orchestrator/operation_session.py:1105` and `orchestrator/live_base.py:308` to return recipe, production, loan, ghost and distinct stock facts in one tick-stamped response. Invalidate after mutations and recheck before dispatch. Cutting 90% of the measured line and two stock paths saves ~294 s/run, **1.23×** wall in isolation. Cutting 90% of all visible RCON gives **1.48×**. Even perfect 360 UPS gives only **1.36×** on the same ticks. To average 157 s at 360 UPS requires ≤56.6k ticks/run, **7.3× fewer**, or ~2,635 UPS at the same tick count. Test parallel upstream production and useful work during construction against time to the same strict checkpoint. Dropping decisions or stopping earlier can reduce reach.
2. **Planning latency — reuse validated templates and accelerate routing together.** Target **213 → 21 ms/decision** for visible planner entry time. Cache immutable layout variants, compile the validator once, reuse identical validated subplans, and keep live collision, power and material checks. Move route expansion and occupancy tests to compact arrays or a compiled kernel. Refinery generation, belt routing and line layouts account for 925/1,066 s. Even a 10× improvement to all three yields **4.6×** on the visible planner measure. Reaching 10× requires accelerating the remaining paths too. A 10× planner-only change saves ~96 s/run (**1.06×** overall). Separately time menu CPU and compare profiling on/off.
3. **Placement — overlap funded waves, shorten haul distance and stage stock near demand.** The target is **773 net installations/min** versus 77.3. At current cadence that requires ~41 installations/decision. The 6.8 mean busy bots suggest at most **7.35×** utilization gain at constant trip length, requiring another **1.36×** in service speed even at theoretical saturation. Full utilization is unrealistic. Prioritize provider locality, charging capacity and continuous independent queues over larger fleets alone. Replace blocking polls with resumable exact-target observations. Removing 90% of both measured construction wait helpers would yield only **1.11×** runner speed at fixed workload. Preserve real stock, bot construction and receipt verification.
4. **Concurrency — distribute isolated pairs for a credible 10×.** From 13 active to 130 at the same rate needs ~108 logical CPUs of observed demand and ~74 GiB PSS before host overhead. On one host that implies ≥6.8× CPU efficiency and ~5.1× smaller PSS given ~7.4 GiB for the existing pairs plus ~7.1 GiB available above reserve. Consider independent hosts with separate admission and worker namespaces. Ten equivalent hosts at 13 each are a sizing estimate. Raising the local ceiling alone cannot supply this. Sharing an engine between trials would need independent evidence for clock, force, surface and failure isolation.

**Next measurement.** On a future authorized disposable comparison, freeze identical source, mod set, seeds and tick windows. Record per-command family, encoded and decoded bytes, send-to-marker latency, file polling sleeps, planner CPU, process CPU and engine update time. Log ghost creation, assignment, cargo, cancellation and native build ticks by force, surface, position, prototype and generation. Count generated chunks once, record pollution, enemy and active-entity statistics, and compare one versus 13 worlds. Report strict milestone reach on all planned jobs, ticks and wall to matched checkpoints, net built/minute and successes per host-hour. The shortened-wait precedent in `docs/rl/Laya_Performance_Plan_2026-11-20.md:7–10` is a reason to retain both clocks.

## Evidence locations and scope

- Miniship repo `~/Github_Desktop/Factorio_Cursor_RL_Agent`. Experiment `E=data/laya-experiments/laya-miniship-2126-science-supply-chain-70-20261222`, freeze SHA-256 `b9f65cb610fecd1e12b615aa9d398cf1fb2f6673fd3a483757b357cdbb04e0da`, revision `307efdc8`, common source SHA prefix `347eba65`. See `E/freeze.json`, `E/job-status.journal.jsonl` final rows and `data/laya-orchestration/science-supply-chain-70-20261222/{owner-receipt.json,review/report.md}`.
- Under `E/arms/control/code/data/laya-saved-world/`, read `laya-runs.jsonl` and `<experiment-name>/C0-control-s<seed>/`. Per world use `initial-state.json`, `manifest.json`, `logs/laya-runner.log`, `evidence/{python-process-trace.jsonl,decision-states.jsonl,clean-decisions.jsonl,terminal-prefix.json}` and saved reports. First run ID `C0-control-s206193-s206193-1797925234`. All arms' run ledgers supplied the 70-job cross-check.
- The two named design documents in Miniship's frozen control code matched this worktree by SHA-256. The live host configuration differed from the documented thresholds. This is retrospective cohort evidence plus passive host snapshots. No live RCON commands, campaign changes, starts, stops, redeployments or restarts. No lifecycle action required.
