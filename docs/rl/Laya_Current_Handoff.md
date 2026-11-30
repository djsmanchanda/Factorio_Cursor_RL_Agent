<!-- Path: docs/rl/Laya_Current_Handoff.md | Purpose: Route resumption to the latest dated evidence for each Laya runtime without stale lifecycle instructions. -->

# Laya current evidence index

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
