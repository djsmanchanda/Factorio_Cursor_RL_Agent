# Path: Factorio_Cursor_RL_Agent/CURRENT_STATUS.md
# Purpose: Recent project status log. First thing any agent reads when resuming work.

# CURRENT_STATUS

Append-only. Newest entries at the bottom. Entries older than about two weeks
move to `docs/archive/status/<YYYY-MM>.md`; `tests/test_status_freshness.py`
checks this file against the declared cut-off.

Archive cut-off: 2026-11-13 (every entry dated before it is in the archive).

## 2026-11-13 02:49 IST — controller reporting and admission fixes

Isolated harness branch fixes completed-pair eligibility/treatment win direction, preserves unknown and early strict-latch evidence through C9, resolves per-arm research targets, distinguishes geometry runner errors from missing-ok receipts, validates full UDP/TCP port ranges before freezing, and separates coordinator heartbeat from job progress. Existing per-arm runner/target and waiting-publish changes are retained. Focused regressions: 36 passed; fast gate: 1,190 passed, one skipped, one pre-existing training import-firewall failure (unchanged training/laya_ops.py imports). Lifecycle: use the committed isolated coordinator for subsequent cohorts after current-headline cleanup; no active freeze or loaded coordinator changed. PM replay/repair proceeds on the separate c6-v3 candidate. See docs/rl/Laya_Controller_Continuation.md.

## 2026-11-13 02:52 IST — PM feed-contract repair and diagnostic gates

C6-v3 candidate derives recovery feed prototypes from the same constructed plan used at build time, accepting declared steel belt feeds while still rejecting mismatched endpoints. Added read-only C4 bank preflight and PM-specific consumption gate: generic bulk-inserter C6 cannot qualify. Target-line focused tests: 12 passed; fast gate: 1,355 passed, one skipped, one pre-existing import-firewall failure (unchanged operation_session/training boundaries). Real local C4 bundle hashes and one reload receipt verified; source remains diagnostic-only (acceptance_eligible false). No PM placement/consumption demonstrated and no speculative funding rule added: inspected C95b LH supply advances; PM waits on chemical capability. Lifecycle: candidate runner/replay only after active-headline terminal cleanup; no installed mod or live freeze changed. See docs/rl/Laya_PM_Replay.md.

## 2026-11-13 06:22 IST — restore host-adaptive dispatch and bounded cooling

Added coordinator-side, nonblocking reservation before worker submission and an explicit --adaptive-workers operational override, preserving frozen solver inputs. The pool can exceed the old eight-worker cap while the host still owns measured UPS/thermal/memory admission. Added a drain-safe coordinator handoff with cleanup/listener checks, rollback, superseding-ceiling handling and a two-hour admission-pause expiry. Evidence: 37 focused checks passed; fast gate 1,199 passed, one skipped, same pre-existing training/laya_ops.py import-firewall failure. Lifecycle: user requested cool mode applied at 06:15 IST until 08:15:40 IST with existing recovery timer; queue adaptive headline replacement only after current worlds finish and physically clean, with no Factorio/solver/mod restart. Future Controller B launches use --adaptive-workers. Runtime receipt: root data/laya-host/dispatch-handoff.json.

## 2026-11-14 — supervisor-driven controller wakes

User clarified that A/B must have no periodic schedules. Archived and removed the two remaining disabled controller schedules; only the existing 90-minute supervisor remains enabled. Its prompt now wakes owners after terminal accounting/cleanup and also wakes A when B completion releases the host for its queued PM replay, with deduplicated dependent notifications. Removed the obsolete hourly-continuation requirement from the controller contract. Evidence: scheduled-task inventory and updated supervisor prompt checked; documentation only, no test/runtime code change. Lifecycle: schedule configuration is effective immediately; no campaign/runner/mod restart.

## [2026-11-15 02:30 IST] PM replay clock lifecycle repaired
- What: verify the paused capture before live startup, require new observed ticks per production attempt, report clock stalls separately, close evidence/resources and stop the owned disposable server on exit.
- Evidence: 39 focused offline checks pass. Final fast gate: 1,366 passed, one skipped, one pre-existing import-firewall failure in unchanged operation_session restart imports; gate remains red. No live craft, PM placement or consumption was tested.
- Lifecycle: use a new frozen disposable replay when authorized; no deployed mod, service or existing campaign was changed.

## [2026-11-15 03:02 IST] Restart serializer owned by the active runtime
- What: move strict restart state to orchestrator with explicit training compatibility exports, preserve schema/class identity, and decode typing.Optional alongside PEP 604 unions. Session methods use the shared implementation.
- Evidence: 32 focused restart/isolation checks passed. Final settled PM source gate (including the reviewed mission patch): 1,394 passed, three skipped (two optional-lupa collection skips and one known fluid-chain case), exit 0. Critical restart tests are included in fast. This verifies tested state/ownership continuity, not full controller or live restart equivalence.
- Lifecycle: future frozen Python runners need this source; no mod deployment or Factorio reload. No runtime action performed.

## [2026-11-15 03:03 IST] Explicit research mission and initial eligibility
- What: advertise the mixed runner's versioned mission interface; validate mode/target before session creation; persist effective settings and initial level-aware eligibility so unknown/inherited starts cannot earn completion. Exact recovery retains eligibility and rejects mode changes.
- Evidence: 108 combined mission/research/runner/checkpoint/restart/isolation checks passed. Final settled PM fast gate: 1,394 passed, three skipped (two optional-lupa collection skips and one known fluid-chain case), exit 0. No full episode, live pack consumption or research completion was tested.
- Lifecycle: integrate the companion controller mission check and freeze/restart future runners after campaigns. No mod or Factorio reload and no runtime action performed.

## [2026-11-15 03:04 IST] Validate mission against the selected frozen runner
- What: require declared modes for new calibrations/research missions; read the selected frozen runner's versioned capability manifest; persist mission/runner/command evidence and forward the validated mode and effective target. Unknown capability cannot authorize explicit measurement or research completion. Preserve undeclared frozen legacy missions.
- Evidence: 38 focused controller/scheduler checks passed. Final fast gate remains red: 1,208 passed, three skipped and one unchanged import-firewall failure in training/laya_ops.py. No live dispatch or research completion was exercised.
- Lifecycle: integrate with PM runner commit 4275f690, freeze future runners and restart the affected controller after active campaigns; no service, campaign, mod or Factorio action performed.

## [2026-11-15 03:16 IST] Bounded alternate second-collector row/link search
- What: after a refused link, try a bounded set of nonoverlapping row candidates using the existing site and route validators. Refusal evidence records the eight-row and300-probe per-survey limits; bounded exhaustion leaves other layouts unexplored.
- Evidence: main14 focused composed-plan tests passed,including translated recorded copper geometry,owned haul continuity,reservation/occupancy protection and no mutation on refusal. Delegate fast gate1399 passed,one selected skip; other workers changed the shared source during that run,so a final settled combined gate remains required. Exact historical stone,physical provider delivery and cutover were not replayed.
- Lifecycle: use a newly frozen future Python runner and separately authorized disposable acceptance after campaigns; no installed-mod change or runtime action performed.

## [2026-11-15 03:16 IST] Restore active session ownership without a firewall exception
- What: extract this branch's unchanged deterministic session and economics projection into orchestrator; retain the training module as an identity-preserving compatibility alias. The import firewall is unchanged.
- Evidence: 50 focused initialization/runner/isolation checks passed; final combined controller fast gate1,215 passed,three skipped (two optional-lupa collection modules and one known fluid-chain case),exit0. The combined tree includes the uncommitted RC7 outcome work, which remains under separate review; this entry verifies the dependency repair only.
- Lifecycle: future frozen Python runners/controllers need the source; no mod deployment or Factorio reload. No runtime action or full controller restart-equivalence proof.

## [2026-11-15 03:25 IST] Loan recovery uses local and advancing evidence

- What: separate source stock from cell inputs and electrical identity; preserve unknowns and source staging; gate retries require supported readback, advancing ticks and monotonic crafts.
- Evidence: 308 focused loan/reservation/chemical-boundary tests passed; settled combined PM fast gate 1,420 passed, three skipped (two optional-lupa collection modules, one known fluid-chain case), exit 0. The combined gate includes separate uncommitted RC7 scaffolding. Full loan restart equivalence and live AC-to-PM acceptance remain open.
- Lifecycle: future affected runners need a matching frozen Python copy; no deployment, server, save or campaign action performed.

## [2026-11-15 03:49 IST] Durable checkpoint provenance and observation gaps

- What: shared session/sidecar evidence separates current predicates, inherited starts, observed transitions, explicit proxy phases and sampled consumer generations. Failed polls invalidate current evidence, exact duplicates share a sampling contract, and version2 restart state preserves evidence while version1 latches keep unknown origin.
- Evidence: main combined focused127passed; settled PM fast1437passed,3skipped(two optional-lupa collection modules and known fluid-chain case),exit0. Main additionally retained separate generic/PM recipe-generation events and clock-discontinuity boundaries. The gate includes separate uncommitted outcome work; historic C5/C6 predicates are preserved and continuity is not claimed.
- Lifecycle: future frozen runner/sidecar copies required; no runtime, service, save, deployment or campaign action performed.

## [2026-11-15 03:51 IST] Shared receipt reconciliation and explicit denominators

- What: validate contradictory envelopes; reconcile only actual invocation/transaction identities; retain initial and final receipt states, unknown and malformed slots, and duplicate/conflict counts. Runner summaries and collector use one function; controller publications count every immutable planned job and separate inherited/current milestone evidence from earned targets.
- Evidence: 127 combined focused passes; settled fast1437 passed,3 skipped(two optional-lupa collection modules,one fluid-chain case),exit0. PM invocation/observation wiring and retained stream replay remain open.
- Lifecycle: future matching frozen runner/controller copies required; no runtime, deployment, service, save or campaign action performed.
- Harness branch (291aa479) record of the same entry:
- Evidence: 43 focused passes before the final narrow latency projection adjustment, also covered by the fast gate; settled fast1226 passed,3 skipped(two optional-lupa collection modules,one fluid-chain case),exit0. PM observation emission and retained stream replay remain open; no cohort adoption is claimed.
- Lifecycle: future matching frozen runner/controller copies required; no runtime, deployment, service, save or campaign action performed.

## [2026-11-15 04:02 IST] Preserve explicit upstream-construction deferrals

- What: normalize the shared builder production_prerequisite_deferred receipt as deferred, preserving its cause and exception precedence. Unknown codes remain unknown. This repairs the concrete coverage gap found in retained C94 decisions317/318.
- Evidence:14 focused outcome/reconciliation tests passed; settled controller fast1,227 passed,3 skipped(two optional-lupa collection modules and one known fluid-chain case),exit0. Historical replay counts retain their original source hashes; no new replay or eventual-delivery claim.
- Lifecycle: future frozen controller and matching runner copies required; no runtime action.

## [2026-11-15 04:08 IST] Preserve explicit upstream-construction deferrals

- What: classify production_prerequisite_deferred as deferred, retaining cause and exception precedence; unknown codes stay unknown.
- Evidence:9 shared outcome/reconciliation checks passed. Combined settled PM fast gate1,453passed,3skipped(two optional-Lupa collection modules,one known fluid-chain selected case),exit0,including the separately reviewed invocation patch. Historical replay remains original hashed evidence.
- Lifecycle: future frozen Python runner required; no runtime action.

## [2026-11-15 04:08 IST] Persist selected invocations and reconcile observed construction

- What: selected-operation identities and exact submitted plans are flushed before dispatch; maintenance is outside the recorder. Reopened episode storage is surveyed without resubmission. The runner emits correlated construction observations; prerequisite delivery is not economic completion. Retirement requires a submitted released lifecycle. Unsupported configuration and ambiguous dispatch remain unresolved.
- Evidence:main23focused tests passed, covering maintenance isolation, unavailable/inconsistent telemetry, configuration-only/mixed plans, pending prerequisite construction, reopen/no resend, failed persistence, and actual runner emission/shared summaries. New invocation tests explicitly enter the fast tier; settled gate1,453passed,3skipped(two optional-Lupa collection modules,one known fluid chain),exit0. Delegate149focused result predates main hardening.
- Limits:readback establishes current matching placements rather than build provenance. Cross-storage checkpoint transfer, mixed plan configuration evidence and live acceptance remain open.
- Lifecycle:future matching frozen Python runner required; no runtime,Factorio,service,mod,save or campaign action.

## [2026-11-15 04:21 IST] Share conditional loan-step forecasts without acquiring holds

- What:observed loans expose identity,lender,progress,grounded dependency edges,and a conditional before-admission recipe/ingredient proposal in menu and decision records. Execution and observation share the same pure credit/target/persisted-step calculation. A read-only allocation projection runs the real allocator against copied state rather than rebalancing the live ledger. An inferred claimant is not a confirmed reservation owner.
- Evidence:141 focused preview/bootstrap/reservation/reconciliation tests passed,including two products through actual shared configuration boundary,scarce competing holds,repeated no-mutation projection,unknown progress and regressing clock. Settled PM fast1,461passed,3skipped(two optional-Lupa collections,one known fluid chain),exit0.
- Limits:gross recipe ingredients exclude requester headroom and are not construction cost,delivered inputs or new reservation. Actual admission/release/preemption,full cycle escape and durable mid-loan restart remain open;observations span a sampled tick interval. No live result.
- Lifecycle:future matching frozen Python runner required;no mod or Factorio reload;no runtime or campaign action.

- 2026-11-15: RC12 PM runner/strict-sidecar component manifests now link immutable source, mission and predicate evidence to outputs. Main hardened durable exclusive publication, checked mismatch before session construction, sourced versions from their owners and prevented frozen copies from claiming a parent repository. Focused checks: 76 passed. Settled fast gate: 1,472 passed, 3 skipped (2 optional-Lupa collection, 1 known fluid chain), exit 0. Source evidence only: loaded engine/mod identities, controller job binding, Track B integration and complete restart equivalence remain open. Lifecycle: future reviewed frozen runner/sidecar start; none performed.

- 2026-11-15: RC6 bounded extension refusal evidence reviewed and connected to the menu and journals, preserving the prerequisite-deferred outcome. Coverage names one standing-refinery candidate and remains explicitly historical until revalidated. Main focused geometry/session/runner checks: 106 passed, including translated geometry and stale-fact replacement. Settled fast gate: 1,477 passed, 3 skipped (2 optional-Lupa collection, 1 known fluid chain), exit 0. Refusal caching, a separate new-line/owned-transition capability and exact historical C92 replay remain open. Lifecycle: future frozen Python runner start; no runtime action performed.

## [2026-11-15 04:30 IST] Journal scheduler status before aggregate publication

- What:fsynced versioned baseline/job/metadata events precede aggregate replacement;publication and cleanup recovery restore stale/missing projections. Immutable planned identities bind the journal;missing legacy status remains unknown and blocks dispatch. A bounded validated-state cache avoids full replay on each own write;external file edits invalidate it. Ambiguous JSON,torn sequences and corrupt evidence fail visibly.
- Evidence:53 focused scheduler/journal/outcome tests passed;settled controller fast1,237passed,3skipped(two optional-Lupa collections,one fluid-chain case),exit0. Main added duplicate/nonfinite/bool-version rejection,cache invalidation/no-reparse checks,and explicit journal fast marker(the delegate gate excluded these tests).
- Limits:aggregate lock and serialization remain;boot/process/attempt lineage,exact command/exit provenance,independent liveness and full scale tests remain open.
- Lifecycle:future frozen controller/restart required;no runtime,service,campaign,Factorio,save or mod action.

- 2026-11-15: RC10 durable attempt/prepare/run provenance and interruption recovery reviewed. Main removed the false exit-zero default for missing executor return codes, handles returned nonzero/signal codes even if an injected executor ignores check=True, timestamps completion and marks unfinished receipts unknown during terminal-result recovery. Focused scheduler/journal boundary tests: 55 passed. Settled fast: 1,253 passed, 3 skipped (2 optional-Lupa collection, 1 known fluid chain), exit 0. Independent liveness and unobserved child/runner lineage remain open/unknown. Lifecycle: future reviewed frozen controller start; no service, Factorio or campaign action performed.

- 2026-11-15: RC11 declared contract freezes exact ordered jobs and arm source identities before admission. Main enforced the actual deterministic dispatch path, strict versions and fields, durable exclusive artifact publication, spec digest checks, and bound-plan report groups that retain missing/duplicate/conflicting outcomes as unknown. Focused scheduler/attempt/journal checks: 78 passed. Settled fast: 1,277 passed, 3 skipped (2 optional-Lupa collection, 1 known fluid chain), 2,984 deselected, exit 0. Effective-factor validation, runtime exposure and counterbalanced assignment remain open; inference eligibility is unknown. Lifecycle: future reviewed frozen controller start; no runtime action performed.

- 2026-11-15 05:03 IST: RC6 shared managed-refinery geometry reuse caches only bounded pure template deltas, with fresh template/build validation, ownership, occupancy and combined affordability on each attempt. Focused 9 passed; settled fast 1,482 passed, 3 skipped, exit 0 (two optional Lupa, one known fluid chain). No refusal or extraction plan is cached; no live result. Lifecycle: future reviewed frozen Python runner; no runtime action performed.

- 2026-11-15: RC7/RC12 uncertain-dispatch checkpoint fence reviewed. Version 3 transfers episode-owned invocation journals with full preflight, explicit new episode identity, strict payload/scope checks and durable file/directory sync. Legacy v1/v2 provenance stays unknown across re-export. Uncertainty blocks selected dispatch and constructor/maintenance paths; failed persistence cannot resend, and symlinks cannot change ownership. Focused:58 passed. Settled fast:1500 passed,3 skipped(two optional-Lupa collection,one known fluid chain),3118 deselected,exit0. Full loan restart, background dispatch journaling and correlated configuration readback remain open. Lifecycle: future matching frozen Python runner and authorized disposable replay, queued behind campaigns; no runtime action performed.

- 2026-11-15 05:48 IST: RC10 independent coordinator-health sidecar and explicit unavailable dashboard evidence reviewed. Main tightened cohort/source/process/clock identity, preserved original interruptions, repaired standalone dashboard imports, and bounded aggregate reads with malformed/duplicate/nonfinite rows reported unavailable. Main combined focused suite: 99 passed before final added cases; final health module: 19 passed. Final settled fast: 1,296 passed, 3 skipped (2 optional-Lupa collection, 1 known fluid chain), 2,984 deselected, exit 0; JavaScript syntax and diff checks passed. Liveness does not establish dispatch progress, admission, engine health or child/runner lineage. Lifecycle: future reviewed frozen coordinator/dashboard processes must load this source; no runtime action performed.

- 2026-11-15 06:07 IST: Main repaired durable loan-gate retry conservation after the scoped delegate returned without implementation. Episode/cell/loan/step-owned state now records each of the three permitted refreshes before dispatch, retains charged tick and craft high-water mark across real constructor reopen and v4 checkpoint transfer, and waits on unknown historical budgets. Both restart and ops-generation checkpoint paths carry the file; retired process counters were removed. Focused boundary suite: 312 passed. Final fast gate: 1,519 passed, 3 skipped (2 optional-Lupa collection, 1 known fluid chain), 3,118 deselected, exit 0; diff check passed. Full loan/controller equivalence and live efficacy remain unproved. Lifecycle: future reviewed frozen Python runner; no runtime or service action performed.

- 2026-11-15 06:21 IST: RC11 seeded counterbalanced assignment reviewed and bound to immutable plans. Main fixed checkpoint relocation identity, rejected nonfinite plans, and exercised real mixed-origin generation through freeze/reserve/report. Focused: 67 passed; settled fast: 1,307 passed, 3 skipped (2 optional-Lupa collection, 1 known fluid chain), 2,984 deselected, exit 0. Balance is global; effective-factor/exposure and inference eligibility remain unknown. Lifecycle: future reviewed frozen controller start; active campaigns unchanged.

- 2026-11-15 06:23 IST: Main reviewed ops-generation invocation transfer at actual capture/restore and fresh-session boundaries. Added source-symlink refusal, complete destination no-overwrite preflight, normalized duplicate rejection and interruption/directory-fsync rollback checks. Focused: 62 passed; settled fast: 1,533 passed, 3 skipped (2 optional-Lupa collection, 1 known fluid chain), 3,118 deselected, exit 0. Acceptance accumulator and full loan/controller restart equivalence remain open. Lifecycle: new reviewed frozen Python runner required; no runtime action performed.

### 2026-11-16 13:14 IST — copper promotion distinguishes ready output backpressure

Shared line observation now preserves live count and separately counts active,energized,full-output machines with solid inputs for their next craft. Promotion capacity includes those ready machines while retaining instantaneous working-count semantics; finite stock,pending ghosts,unpowered and input-starved machines add no rate. Feed validators remain required. Independent review found the removed inventory enums; corrected to2.1.24 crafter_input and hardened Lua fixture reproduced3failures before fix. Narrow40passed/1deselected; final fast1835passed/1skipped/3199deselected,exit0(100.66s). One unrelated dynamic-mall-anchor narrow test also fails on unchanged c987d141(incomplete command mock),retained outside the curated fast gate. Evidence: primary data/laya-orchestration/parent-next-setup-20261116/copper_supply_helper_runs/. Evidence level: unit/Lua,not live improvement. Remaining limit: aggregate nominal capacity does not prove sustained delivery or capacity of the selected source. Lifecycle: new frozen replay required after fresh C4 capture/baseline; active c987d141 worlds untouched,no push,researchOFF. Mall8cap work follows copper replay.

### 2026-11-16 15:09 IST — replay funding reads owned network stock

Live PM replay now obtains network stock from its owned saved-world adapter and the shared economics projection. Missing/failed/malformed surveys stay unknown; a valid empty survey means zero. Journaled pre-operation ticks, scope and counts distinguish network stock from transferable affordability and requester WIP; nested bills retain fixed absolute targets. Survey latency cannot bypass dispatch budgets. No cap, reclaim or feed-policy changes. Independent review: no P1/P2; documentation corrected to describe observations persisted with returned outcomes. Focused89passed; final fast1854passed/1skipped,exit0. Evidence: unit/offline contract; restored live loan behavior and PM outcome still unproven. Lifecycle: freeze this verified source for the same version4 C4 diagnostic replay; existing cohorts untouched, no push, researchOFF.

### 2026-11-16 16:50 IST — interrupted owned mall configuration resumes in place

Shared invocation observation retains scoped selected paired-mall intent and strict compact executor acknowledgements across checkpoint transfer. Ready owned cells expose guarded recipe resumption; repeated produce finishes that phase before another allocation. Exact assembler/requester identities, empty recipe, gate, requester groups, complete supports and no shared-cell loan are required; missing/unknown evidence cannot authorize configuration. Existing cap, persistent eligibility, borrowing/reclaim and feed modes are unchanged. Independent review raised two P2s; parent fixed raw duplicate/nonfinite JSON and unknown-disabled-gate handling with regressions. Focused195passed; final fast1900passed/1skipped/3199deselected,exit0(91.10s). Source/Lua evidence only: real producer rediscovery, target fulfillment and PM consumption remain unproven. Scope excludes deferred-tag new requesters and rebuilding missing support hardware. Lifecycle: commit/freeze private compatible mod pack, fresh earned version4 C4 and native hash-bound reload, then bounded replay; no old-mod/fence bypass, active campaigns untouched,no push,researchOFF.

### 2026-11-16 18:39 IST — preserve selected owned feed contracts during recovery

Scoped recovery resolves acknowledged construction intent, including outer shortage/wait outcomes, through the existing invocation journal. It proves the default chest-row feeder/lane/inserter topology and retains per-ingredient mode through endpoint validation and transport execution; uncertain, conflicting, superseded, removed/rotated or retargeted feeds fail closed. Upstream operations trigger a provenance and live-endpoint recheck. Independent review raised two P2s; parent corrected topology ambiguity and incompatible requester settings with regressions (not a second independent review). Focused54passed; fast1924passed/1skipped,exit0. Offline resolver checks all273captured invocation records and returns the intended steel/belt endpoint; real routing/crafts remain unproven. Other feeder-count tiers/sideload/full-bus remain unresolved. Cap/borrowing/reclaim/Lua unchanged. Lifecycle: separately freeze a Python replay against the exact validated version4C4 tick495062 and matching private pack; no recapture or fence bypass, no push, researchOFF.

### 2026-11-16 19:55 IST — explicit finite bill production verified; replay required

Added shared finite_batch_facts/produce_finite through existing loan/vacancy selection without new-cell admission. Replay opt-in --finite-bill-batches defaults OFF; runtime menus unchanged. Independent review P2 shortage accounting and malformed-facts objection corrected by parent: allocatable deficits/loan credits survive into failure-time network targets; unknown feasibility never dispatches. Focused213passed; fast1953passed/1skipped,exit0. Cap,persistent eligibility,donor/catalog/reclaim/release policies unchanged; LH remains unsupported. Python/invocation contract evidence only; atomic selector guards,live crafts/delivery/release efficacy unproven. Lifecycle: freeze committed source and launch one bounded replay from validated version4 C4 tick495062 with its matching pack; no Lua redeploy,controller/cohort intervention or research launch.

### 2026-11-16 21:10 IST — observed consumer demand uses effective machine speed

Corrected tier-spanning consumer demand: existing read-only survey retains working counts by prototype and summed effective crafting_speed; live input draw no longer charges an AM1 count at planned AM2 speed. Unknown speed yields typed consumer_demand_unknown; ghost/nonworking draw excluded; planned geometry/rates unchanged. Independent review verified exact2.1.24 API/units and90focused checks,no findings. Candidate47focused passed; new-base32focused and1978fast/1skip passed,exit0,on e9893836 including owner milestone2e51d7a0. One unrelated dynamic-belt anchor test also fails on frozen774base; not altered. Unit/mocked-Lua evidence only. Lifecycle: freeze reviewed source,required native C5-v2/C6a declaration/ops smoke,then separate exact version4 C4 PM replay; no mod deployment/controller restart/cohort adoption. Earlier C5-v1 results remain separately labelled. Standard save/research retained,researchOFF,nopush.


### 2026-11-16 22:22 IST — configurable finite PM replay simulation budget

The replay CLI now exposes the existing driver tick budget with --max-game-ticks, preserving108000(30game minutes) by default. Plans reject nonpositive/noninteger budgets before preflight; dry plans/provenance and the live driver retain the same value. Wall deadlines, nested funding guards, restore/retry/mod fences, decision logic and PM acceptance are unchanged. Parent95focused/1978fast1skip passed,exit0; independent review found no findings,18selected tests plus CLI/real-driver boundary probes passed. This is tooling evidence only. Previous1957687f replay was terminal/cleaned/assessed, funding progressed but PM remained0; no new runner defect was proved. Lifecycle: separately freeze one90game-minute(324000tick) diagnostic with200steps/7200s wall deadline/7500s unit cap from the same version4C4/private pack. No cohort adoption,mod deployment or controller restart; standardresearch retained,researchOFF,nopush.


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

- 2026-11-17 01:45 IST: Optional native steel capability/source evidence verified offline: strict query correlation and explicit health read states, independent review2P2 corrected by parent with8red/green regressions;118focused/2019fastpassed1skip exit0. Native counter smoke fully assessed/cleaned; PM0. Lifecycle: no activefreeze changed; commit then freeze separate bounded diagnostic. ResearchOFF,nopush.

- 2026-11-17 03:49 IST: Owned exhausted steel-seed recovery verified offline: exact empty native census; pure-iron side pickup/shared belt route to retained steel furnace/provider; funded endpoints and separate submission/construction/output baselines; iron through seam preserved for normal promotion. Independent review1P1/2P2 plus conditional promotion objection corrected by parent:11 red regressions,136 focused and2066 fast passed/1skip,exit0. Lifecycle: commit then new frozen disposable replay only; native efficacy pending, controller freezes untouched,researchOFF,nopush.


## [2026-11-17] Retained steel seed can use a stocked logistic input
- What: after the completed replay proved protected source-pickup conflicts, added the shared one-furnace logistic alternative without relaxing district reservations. Execution's allocator gates the requester; retries cannot manufacture it recursively. Normal seed retirement recovers the owned feed after replacement delivery.
- Evidence: independent review2P2 corrected by parent;5red/green regressions;119 focused and2086 fast passed,1skipped,exit0. Old replay200attempts/153sourcewaits/0plans/PMunplaced is fully assessed and physically cleaned; no candidate native delivery or adoption evidence yet.
- Lifecycle: commit then fresh frozen disposable diagnostic; existing active campaign freezes unchanged. C5-v3 inherited, earlier C5-v2 kept separate. Research off; no push.

## [2026-11-17 21:30 IST] main converged and pushed: integrate/laya-20261115 plus all branches since 10 November
- What: `integrate/laya-20261115` merged into `main` as content, on a rebuilt merge base because `main` held 5e3e3c14 only as history. It brings the Track A runner, the audit fixes, the parent's fixes, the scheduler fixes, C5 `c5-v4` (planned-rate, latched, exact under bounded history through a fold ledger) and C6a. `main`'s deterministic fixes, runtime/mod namespace split and dashboard/cohort tooling are kept; `main`'s competing c1-v2, plastic-startup c5-v2, own C7–C9 and acceptance packet are dropped. Track B, capacity, arm and side branches are merged as history only (tags `archive/20261117/branch/*`). Uncommitted worktrees are snapshotted to local `archive/20261117/worktree/*` tags (not pushed).
- Evidence: fast gate 2,315 passed, 1 skipped. Codex (gpt-6.1-sol) review: merge integrity, history-only merge, scheduler and stderr fixes passed; its C5 retention findings were fixed (`cb897a9b`, then `b35b85d7` with a property test). The `c5-v4` fold was not re-reviewed by Codex before the push. Resolution record: `data/review/merge-20261117/` (local).
- Open: the 6-job smoke `laya-main-merge-smoke-20261117` (merged `251b8c00`) had seed 85382 stall at 35 decisions in both arms, below anything seen on integrate (min 75 in 60 runs). A matched check of seed 85382 on integrate (`laya-integrate-seed85382-check-20261117`) is running to separate a seed property from a merge regression. Cohorts still freeze from `integrate/laya-20261115` until this is resolved.
- Lifecycle: a cohort frozen from `main` needs a mod snapshot with `factorio_laya_agent` (`tools/build_runtime_mods.py`). Running cohorts are untouched. Host scheduler deployed at `c2ee6a2b`.

## [2026-11-17 22:15 IST] Final Codex review of pushed main: safe after two C5 follow-ups, now fixed
- What: Codex (gpt-6.1-sol) final review of 0d3ce49d returned "safe after follow-up fixes", no revert, no P0. Fixed in `f0999bef`: C5 ends open windows on any observed clock rollback, including samples without a plastic counter (P1), and caps record windows kept before the first target declaration at 64, reading unknown past the cap (P2). Both are inside the fold, so bounded and full histories still agree. Ledgers from `b35b85d7` still validate. c5-v4 is kept; no cohort has measured it.
- Evidence: the review's c5-v4 exactness check passed over 100 adversarial streams and 500 restart round trips. The new regressions fail before and pass after. Fast gate 2,321 passed, 1 skipped.
- Lifecycle: none for running cohorts. Seed-85382 smoke check still open (see the previous entry).

## [2026-11-20 07:18 IST] Laya observation and service-kit planning
- Deterministic Laya reads skip 3,969 terrain queries per observation and record the time spent reading factory facts. Service options expose the last matching construction bill shortfall. The optional kit-stock preference retains seeded exploration.
- The Lua fixture preserved the remaining facts. Offline re-scoring of seed 85614 lowered the repeated service choice from 4.42% to 0.80%. Verification passed 180 focused checks and 2,141 fast checks, with one skip.
- The [performance plan](docs/rl/Laya_Performance_Plan_2026-11-20.md) records the same-tick benchmark, live speed comparison, and sustained production trial. Use matching Python and Lua query sources in a new frozen runner after the active campaigns.

## 2026-11-20 23:54 IST — Short pole hops recovered in shared bridge search
- The fixed-hop search missed a legal route when all eight- and nine-tile exits were blocked. Its fallback now tests legal wire lengths on the same surveyed grid and keeps the blocked tile and wire limits.
- A regression using recorded copper bridge endpoints and synthetic blockers failed before the fix. It now finds a legal chain. A fully blocked synthetic corridor still refuses. Focused verification passed 97 checks. Fast verification passed 2,142 with one skip.
- Existing cohort evidence identifies repeated copper-foundation routes but lacks the blocked-tile maps. Native efficacy remains unverified. Validate in a fresh matched disposable cohort using the same mods and engine.

## 2026-11-21 08:53 IST — Retirement receipts distinguish observed waits
- All 53 `retirement_pending` calls in the completed power-bridge cohort were for submitted replacements still provisioning. The receipt now reports a waiting state for known unreleased replacement stages. The lifecycle, success criterion, and retry policy are unchanged.
- Evidence: 70 focused checks and 2,142 fast checks passed with one skip. Future frozen runners carry the corrected receipt. The active 2×/4× pacing cohort uses its original snapshot.

## 2026-11-22 08:06 IST — Steel seed refusals identify failed site checks

- Both 93009 arms spent roughly eight combined operation minutes searching for compact steel before plastic. Site waits now retain the iron-bearing belt census, occupied and reserved candidate counts, four sampled belt refusals, and the outcome of the existing single mined fallback. Existing site enumeration and the ore and placement validators govern the choice.
- Two regression cases cover no observed feeder and every candidate rejected. The focused suites passed 44 checks. Fast verification passed 2,143 checks with one skip.
- Lifecycle requires fresh Python runners to collect the new receipts. A native trace that demonstrates a missed legal site is still needed to justify widening the search.

## 2026-11-22 08:17 IST — Finite mall loans replenish a verified depleted input

- Seed 93010's terminal pole loan had credit for 16 sticks and zero local, reachable or transferable supply. A zero-craft final step can now reopen its borrowed cell's prerequisite after an atomic inventory, status and targeted-delivery read confirms depletion. A resumed prerequisite needs actual crafts or transferable stock to advance.
- The pole fixture reopens eight iron-stick crafts on the same tagged cell and resumes without a second submission after restart. Cases with local, reachable, incoming or unknown supply and with existing final craft progress preserve the configured step. The read-only owner projection preserves foreign holds. The targeted tests passed, and the fast gate passed 2,143 checks with one skip.
- Lifecycle requires a fresh frozen Python runner. The matched trial includes the same steel-site diagnostics in both arms and measures native replenishment, craft and stock outcomes.

## 2026-11-22 18:45 IST — Compact mall construction retains its booked half

- The five-run C7 review measured zero chemical packs produced or consumed and zero labs. Control 93304 retained three concurrent chemical-science bills after its compact allocation changed. The shared planner now carries the exact half through prerequisite work, rebalances superseded unsubmitted bills in one ledger update and persists dispatch before the native call. Completion uses progress at the booked machines.
- Measurement-only mission receipts report zero active research families. The coordinator preserves separately what the runner observed, including starting eligibility. A full-origin run can declare a strict stop.
- The fast gate passed 2,148 checks with one skip. A paused copy of the exact cohort source verified that Mining Productivity 4 can be queued and requires production science as well as chemical science. Next use fresh frozen runners for a matched research-enabled smoke. Native C7 remains unverified.

## 2026-11-23 12:22 IST — Test district clearance on the research-enabled C7 baseline

- The 48-job district replication reached strict C6 in 10/24 clearance runs and 4/24 controls. Both arms of the separate C7 smoke built labs and produced and consumed zero chemical packs. This trial applies the verified power routing change to the research-enabled compact-claim baseline and measures the first unmet production or lab dependency.
- The integration fast suite passed 2,148 checks with one skip. Lifecycle uses fresh frozen disposable C0 jobs under host admission.

## 2026-11-23 14:00 IST — Preflight the full compact mall footprint before booking it

- Clearance 93417's quad substation overlapped four earlier paired placements. Control 93502's quad assembler overlapped a standing assembler. Captured layouts reproduce both invalid selections.
- Paired and quad allocation now checks the entire generated footprint before reserving materials, then checks again before placement. An invalid booked half defers at that allocation while a fresh selection can consider another candidate. Exact same-force replays keep existing shared hardware eligible.
- The focused run passed 169 tests. The fast gate passed 2,148 tests with one skip. Use fresh frozen Python runners for the matched live trial. Alternate bay availability, compact dispatch recovery, and C7 impact still need native evidence.

## 2026-11-23 23:03 IST — Preserve lab ownership and complete C6 decision journals in checkpoints

- The retained C6 sources restored 258 and 257 sidecars with all digests intact. Their payloads were under 1 MiB each. The prior file bound was 256, and the ownership registry did not recognize the lab packet file.
- Restart state v5 registers and validates episode-scoped lab packets. The file bound is 512 and the raw and serialized byte limits remain enforced. Older bundles are readable.
- The focused suites passed 103 checks. The fast gate passed 2,150 checks with one skip. Lifecycle uses fresh frozen disposable capture runners. Native capture and independent reload are pending.

## 2026-11-25 — Integrate the Laya runtime and storage work with main

- The merge preserves main's operation-session semantics, seedless producer funding, and starter provider recovery. It adds the tested Laya work through `cf454313`, including the multi-site routing and compact-cell legality, observation and scheduler performance, and terminal scratch retention changes.
- District clearance reached strict C6 in 13/24 versus 5/24 and 10/24 versus 4/24 across two full-origin trials. The AC batch-and-slots combination improved C6 in three matched comparisons, with earlier milestone regressions in two comparisons. Their settings are opt-in. Depleted-input recovery also stays opt-in after reaching C6 in 7/24 versus 9/24. The retirement retry-horizon and finite-credit trials remain on their side branches.
- Placed-rung credit increased sulfur-stage attachment from 0/66 to 25/66 on the completed ladder cohort. Strict C7 remained 0/66 in every arm. The ladder, engine batch, AC promotion, fast loan polling, and dead-retry preferences remain available as trial variants.
- Verification on the integrated tree passed 2,418 fast checks with 19 skips under Python 3.13, 116 Lua tests, and syntax checks for all generated runtime mods. Native merged-candidate gameplay remains unmeasured.
- The integrated Python and Lua changes apply to a newly frozen disposable run with a matching mod build. Existing campaign copies keep their frozen inputs. No service, server, save, or installed mod was changed by the merge.

## 2026-11-26 — Three-mod C6 capture, post-AC finite batch and arm-scaled cohort sizing

- `laya-main-c6-capture-8-20261126` ran main's lineage (`23a17d58`, ladder variant) with all three runtime mods on Factorio 2.1.24: 8/8 capture jobs completed, and two captured C6 checkpoints each completed a reload-only validation job. `laya-main-c7-val-18-20261126` then reloaded the C6 checkpoint `laya-2da8a83598894173821764ae6724ec61` (`6724ec61`, strict `c6-v4`) for all 18 jobs (three arms on `23a17d58`: ladder control, post-AC finite batch, plus fast loan poll). It is terminal: 18/18 completed, all stalled, strict C7 0/18 ever and 0/18 final.
- `ops_post_ac_finite_batch` (`f2b4ab0d`, variant `ops-ladder-post-ac-finite-batch`, plus a `-fast-loan` single-factor overlay) lets post-AC finite demand borrow an idle mall half and protects the sole advanced-circuit cell. Default off; see [variant rules](docs/rl/laya_variants/README.md).
- Cohort sizing follows the user's arm-scaled rule: 2 arms → 120 jobs, 3 → 150 (18-job validation + 132 continuation), 4 → 180, 5 → 200 ([host scheduler](docs/rl/Laya_Host_Scheduler.md)). `23a17d58` stops a wound-up predecessor's never-started rows from blocking its successor.
- Lifecycle: Python-only changes; new frozen cohorts pick them up. No server, save or installed mod changed.

## 2026-11-27 — C7 major fixes queued; modernization Waves 0A–0C

- `3c177de0` fixes post-AC mall overflow, sulfur packet priority, standing producer protection, pinned prerequisite loans and the batched borrow survey. It is under validation in `laya-main-majorfix-val-18-20261127`, reloading the same C6 checkpoint `laya-2da8a83598894173821764ae6724ec61` (three arms: `23a17d58` post-AC control, `3c177de0`, `3c177de0` + fast loan poll). At 03:54 IST it was in progress (13/18 completed, 5 running). The 132-job continuation `laya-main-majorfix-132-20261127` (same checkpoint) is queued behind stage 1 and its validation gate. No result yet.
- Branch `feat/rl-modernization-20261127` (not merged to `main`): Wave 0A `b7a7638a` (pure bug fixes, mission contract, resume probe, Lua surface quoting) and Wave 0B `82dd7e8e` (freeze mod-snapshot validator, port-block diagnostics, arm-scaled cohort sizing in the scheduler, git hygiene report). Wave 0C adds `MILESTONE_VERSIONS` with doc-contract tests, this archive pass (entries before 2026-11-13 moved to `docs/archive/status/`), October report archiving and the `Helper_Agent/` → `helper_agent_workspace/` case-collision fix.
- Lifecycle: nothing for active campaigns; they keep their frozen copies. Changes reach future frozen runners only after the branch merges.

## 2026-11-27 — RL modernization Waves 0A–3C complete

- `feat/rl-modernization-20261127` covers mission and scheduler contracts, test and RCON boundaries, scoped sessions, material reservation lifecycle, and the final oil, plate, fast-belt, furnace and extension-menu levers. Unit and contract tests cover the changes. Default deterministic and Laya behavior is preserved, with an additive blocked-attempt band in the ops menu.
- The single-factor variants are ready for matched disposable cohorts of 120, 150, 180 or 200 jobs. Lifecycle requires a freshly frozen runner for a future cohort. No active campaign was touched.

## 2026-11-28 01:06 IST — Factorio 2.1.25 runtime upgrade, Lua probability fix, dynamic ports and depleted drill reclamation

- Staged private Factorio **2.1.25 (build 88022)** runtimes on both Starship and Miniship (SHA-256 `81da0137dc2c707763b48db1a0af74a609a197ac85aa0bab2960765e8672cd6c`, preserving `factorio-2.1.24` rollback copies), upgraded Miniship's GUI selector and idle deterministic server/GUI mods on both hosts, and recorded upgrade receipts under `data/factorio-upgrades/2.1.25/`.
- `26c2f299` updates repo defaults to `factorio-2.1.25`, fixes `factorio_mod/recipe_catalog.lua` for Factorio 2.1 `LuaProduct` `independent_probability` / `shared_probability` (restoring 106 probabilistic recipes in live `/export_recipe_catalog player`), and refreshes `tests/fixtures/player_recipe_catalog.json` (652 recipes, 0 drift).
- `034ea159` adds Factorio 2.1.25 opt-in OS-assigned dynamic ports (`--fleet-mode --game-port 0 --rcon-port 0` / `"dynamic_ports": true`, persisted in `server/bound-ports.json` and `manifest.json`) and `reclaim_depleted_drills()` in `orchestrator/mine_retirement.py` (reclaiming ore-empty `electric-mining-drill` entities back to logistic storage without touching shared belts/poles). Verified live on Factorio 2.1.25 and via `-m fast` (2,196 passed, 1 pre-existing skip; 2,197/2,200).
- Queued 6-job 2.1.25 validation + native C1–C6 capture cohort `starship-2125-mod-validation-6-20261128` on Starship behind finishing 2.1.24 cohort `starship-mod-wave3b-r3-val-20-20261127`. Lifecycle: active frozen 2.1.24 cohorts finish untouched; restart any open GUI client to pick up 2.1.25 and the rebuilt 3-mod set; lift the 2.1.25 drain hold once Starship validation completes.

## 2026-11-28 — Weekly structural fixes and two armed Miniship comparisons

- The weekly audit found nine strict C7/C8 completions from restored C6 factories. The highest MP4 progress was 22/2,000 units. The native 2.1.25 drill probe found that a foreign ghost can copy the managed tag, so automatic reclamation skips unbound drills. The integration fixes saved-world geometry validation and measures the full decision loop through the journal write.
- Controller A armed 18 validation and 102 continuation jobs each for guarded pipe transfer at `849c7133` and matched guided versus learned science-v3 at `59fb17bf`. All 240 were queued at registration. Each continuation requires its own passing native review and physical validation closure. Both use the sole qualified 2.1.25 C6 factory. The controller owns both reviews. [Frozen revisions, trial settings and queue](docs/rl/Laya_Current_Handoff.md)
- Two offline fits produced identical model bytes. The full integration suite passed 6,036 tests with seven skips. The fast gate passed 2,199 with one skip, and all 67 shipped Lua files parsed. Future runner freezes pick up the later chest-bridge and options-only journal repairs. Starship remains on hold.

## 2026-11-28 12:22 IST — Starship resumed for independent purple validation

Controller B applied a 30-slot adaptive ceiling, independently reloaded the seed-97100 C6-v4 factory and launched 18 matched purple validation jobs at `849c7133`. Four were running and 14 queued at verification. B owns continuation review. Miniship retains its four structural stages. [Factory and launch evidence](docs/rl/Laya_Current_Handoff.md#starship-resumed-on-2026-11-28)

## 2026-11-28 12:47 IST — Starship validation and ready C0 backfill

All 18 replacement science-v3 validation jobs reached running with the frozen model verified on live AWR calls. The guided C0 reference admitted its first jobs from a 30-seed batch. Controller B registered both 102-job continuations with their own native review gates and terminal notifications. [Live queue and original attempt accounting](docs/rl/Laya_Current_Handoff.md#starship-resumed-on-2026-11-28)

## 2026-11-28 18:00 IST — fixes from ten observed Starship C0 runs

Integrated funded construction resumption, owner-scoped finite mall recovery, idle-lab supply choices, bridge funding and stone survey reuse, and iron/steel reservation diagnostics through `3551e6a8`. Run 10’s lab replay reported its coverage dependency after 12 simulated seconds. Run 07’s loan replay completed the twelfth circuit craft after the last input delivery. The full suite passed 6,076 with seven skipped, the fast suite passed 2,199 with one skipped, and all 67 generated or training Lua files parsed. Native throughput and strict milestone effects await matched disposable runs. Use a fresh Python freeze and load the same updated mod in both arms. The science-supply and mall-recovery variants are separate, default-off interventions.

## 2026-11-28 18:23 IST — matched C0 cohorts launched for the ten-run fixes

Starship admitted mall-loan recovery seed 99403 and Miniship admitted idle-lab supply seed 99508 on the same integrated 2.1.25 freeze at `13017cd7`. Both native servers verified the executor protocol. Each host owns 18 validation jobs and a 102-job continuation gated on its own review and cleanup. Starship's shared ceiling is 20 and scoped cleanup is scheduled before 02:00 IST on November 29. [Dispatch receipts](docs/rl/Laya_Current_Handoff.md#2026-11-28-1823-ist--matched-c0-validation-on-both-hosts)

## 2026-11-28 23:32 IST — conversion input resumption candidate

The opt-in continuation offers the remaining feed work on an installed, acknowledged assembler row. Seed 99408's retained native readback confirmed two PM steel inputs without incoming belts. The runner replay exposed the continuation at the first eligible decision, submitted each funded bridge once and observed a simulated first craft after a construction wait. Validation included 95 focused passes, 2,199 fast passes with one skip, and a separate native feed readback fixture. Activation uses a fresh deterministic Python runner with the [conversion input resume variant](docs/rl/laya_variants/ops-ladder-post-ac-finite-batch-conversion-input-resume.json).

## 2026-11-28 23:32 IST — guarded quad mall packing candidate

The opt-in allocator adds funded vertical assemblers around the first two paired requesters and reuses each horizontal provider with item-specific stock gates. Replay reached eight assemblers with two requesters and four providers and rejected a replaced unit before any settings changed. A separate Factorio 2.1.25 fixture verified all eight machines crafting and all four providers receiving output. A future matched comparison needs a fresh Python freeze and the same updated executor in both arms. [Quad mall packing variant](docs/rl/laya_variants/ops-ladder-post-ac-finite-batch-quad-mall-packing.json)

## 2026-11-28 23:36 IST — native grid, mall packing and conversion feed cohorts admitted

Terra's cross-host review and the watched save identified a false substation wait and two unserved steel inputs. The 2.1.25 grid fix found the installed entity on the saved factory. A separate native fixture supported eight working assemblers on two requesters and four providers. The integrated release passed 2,510 fast and policy tests with one skip. Starship admitted both grid arms, and Miniship admitted control and both individual treatments with verified executor capability. Review each of the 45 planned jobs at closure. [Results and campaign handoff](docs/rl/Laya_Current_Handoff.md#2026-11-28-2336-ist--spectator-review-and-new-c0-validations)

2026-11-29 02:00 IST — Starship resumed the six untouched grid seed pairs under the extended 05:00 cutoff. The first control world, seed 100107, opened both registered sockets at 01:59. See the current Laya handoff for the cleanup schedule.

## 2026-11-29 02:29 IST — dedicated belt-fed science candidate

The dedicated science variant builds one MP4 pack chain at a time with direct belts for solids and pipes for fluids. An isolated Factorio 2.1.25 test delivered all four crafted packs to two labs with zero chests and advanced research. Separate fixtures verified 13 feedstocks and all 16 assembler recipes. Verification passed 127 focused tests and 2,201 fast tests with one skip. Autonomous factory throughput remains unmeasured. Use a fresh disposable Python runner with the [dedicated variant](docs/rl/laya_variants/ops-dedicated-science-lines.json).

## 2026-11-29 04:52 IST — first autonomous dedicated science C6 comparison

Four disposable worlds ran at `383549c3` from one C6 save and policy seed. Both treatments produced dedicated coal. Miniship also extracted crude while the control crafted 41 green packs by the last native sample. No arm showed pack consumption or MP4 progress. All pilot units and sockets cleared, and both global gates stayed at zero. [Cohort closure](docs/rl/Laya_Current_Handoff.md#2026-11-29-0452-ist--dedicated-science-c6-pilot-closed-on-both-hosts)

## 2026-11-29 04:56 IST — physical rocket-feed candidate

The opt-in Laya operation funds direct inserter ghosts for a researched, powered, installed Space Age silo with adjacent recipe stock. An isolated Factorio 2.1.25 benchmark bot-built all three feeds and moved the silo's native count from zero to one from ingredients made by native assemblers. The benchmark started with research, equipment, precursor stock and construction supplies. Enable in a new disposable Python runner with the [rocket-feed variant](docs/rl/laya_variants/ops-rocket-feed.json). [Operation and evidence](docs/deterministic/rocket_feed.md)

## 2026-11-29 05:08 IST — first paid Space Age platform candidate

In the bounded native 2.1.25 fixture, funded bot-built inserters physically delivered all 50 ingredient sets and a native assembler built a paid starter pack. The guarded launch at tick 12,720 fired the native launch event at 13,882 and yielded one hub over Nauvis at 14,400. The fixture seeded research, hardware, 49 units per rocket ingredient, and precursor and starter-pack inputs. Enable the [launch variant](docs/rl/laya_variants/ops-platform-starter-launch.json) in a fresh disposable Python runner. [Engine evidence and scope](docs/deterministic/rocket_feed.md#first-paid-platform-launch)

## 2026-11-29 05:27 IST — dedicated smelter perimeter power verified

A Miniship Factorio 2.1.25 replay funded and built one ore-clear substation for the iron furnace and both inserters. Native readback counted 233 iron plates and 90 dedicated gear crafts. The red-pack construction bill was still short at its last check, and the run closed with zero packs. All 73 focused checks passed, and the frozen fast suite passed 2,201 with one skip. Pilot cleanup completed and both global gates read zero. [Run evidence](docs/rl/Laya_Current_Handoff.md#2026-11-29-0527-ist--miniship-mine-side-power-replay-closed)

## 2026-11-29 05:42 IST — paid orbital collector fixture

A portless Factorio 2.1.25 fixture used two paid rockets to establish a hub and deliver one crafted asteroid collector. Native platform construction spent the collector on a shared-executor ghost and triggered V4 at tick 23,944 with `by_script=false`. The scenario supplied a second rocket's ingredients and the collector bill at initialization. [Fixture evidence and scope](docs/deterministic/rocket_feed.md#paid-asteroid-collector-and-v4)

## 2026-11-29 06:10 IST — opt-in paid orbital collector operation

The collector variant exposes the verified second-rocket delivery and installation steps in the normal deterministic Laya menu. The native save binds an active shipment to its exact destination and an in-flight retry does not reorder it. The prepared 2.1.25 fixture again installed collector unit 64 and recorded native V4 at tick 23,944. Use a fresh disposable Python runner with the [collector variant](docs/rl/laya_variants/ops-platform-collector.json). [Operation and funding scope](docs/deterministic/rocket_feed.md#opt-in-laya-operation)

## 2026-11-29 06:21 IST — integrated overhaul acceptance

Miniship's dedicated belt-fed red row reached 20 native crafts on two owned machines at tick 744576. The last journal entry counted 24 red packs and the later save counted 27. Starship's matched pumpjack recovery supplied crude for five refinery cycles. Both recorded zero four-pack consumption and zero MP4 progress. The paid orbital collector operation reached the space-science unlock in a prepared native fixture. At 8abe9193 the full suite passed 6,229 with seven skips and the fast suite passed 2,197 with one skip. The source census grew by 6,519 lines over 383549c3, and 24 of 960 historical fix groups have explicit property links. Both prior campaign gates remain closed. Activation uses a fresh disposable runner and rebuilt Lua mods loaded on its server. [Trials and restart](docs/rl/Laya_Current_Handoff.md) · [Audit scope](docs/invariant_inventory.md) · [Overhaul evidence](docs/handoffs/2026-11-29-factorio-overhaul.md)

## 2026-11-29 06:34 IST — working science outlets during expansion

An unfunded expansion on Miniship hid a working red-science belt from the lab planner. The public lookup now surveys every acknowledged placement and its upstream sources while the expansion awaits funding. Replaying the saved manifest with the recorded native observations recovered the west outlet at (13.5, 39.5). The two machines had made 27 packs at the final save, with zero consumed. The focused suite passed 58 checks and the fast suite passed 2,197 with one skip. Activation requires a fresh disposable Python runner. [Recorded observations and replay](data/laya-first-dedicated-pack-miniship-20261129-0532/public-outlet-replay.json)

## 2026-11-29 06:46 IST — campaign closure and retry accounting

A frozen campaign now releases its successor after a deadline or manipulation check cancels the last unstarted job. Dynamic ports can be reused after verified cleanup, and a retried job archives its previous owned world before preparation. In a temporary registry the formerly blocked successor completed through normal dispatch with a simulated executor. Nine accounting tests exercise generated transitions, historical receipts and port ownership. Thirteen historical fix groups have new links. The focused suite passed 125 checks and the fast suite passed 2,197 with one skip. A new campaign coordinator picks up the change. [Properties](tests/test_property_campaign_accounting.py) · [Replay evidence](data/laya-orchestration/overhaul-20261129_helper_runs/historical-replays/campaign-accounting/integrated-gap-replay.log)

## 2026-11-29 06:59 IST — native red outlet and full-suite acceptance

On a paused copy of the exact Miniship red checkpoint, the original query returned no outlet and the updated query found the west belt holding four red packs. At tick 748569 the same two machines had made 27 packs and the force had consumed zero. The complete suite at 0a29ae4d passed 6,239 with seven skips. Parent/fix replays linked the outlet and campaign closure regressions, bringing explicit coverage to 39 of 962 groups. Adoption of the outlet fix requires a new disposable Python runner. [Paired native observations](data/laya-overhaul-native-outlet-20261129-rzhpji/result.json) · [Mapped fixes](data/laya-overhaul-native-outlet-20261129-rzhpji/history.log)

## 2026-11-29 07:01 IST — campaign accounting property consolidation

The accounting test module fell from 1,477 to 1,040 lines. All nine test nodes passed on three seeds. Across those seeds, the differential run preserved the counts for 4,026 property cases and 1,085 lifecycle steps. The reduced suite detected all 19 injected faults, including three missed by the baseline. Integration also retained the distinction between a pending outcome and a malformed outcome. This test-only change needs no runtime action. [Case counts](data/laya-orchestration/overhaul-20261129_helper_runs/historical-replays/campaign-accounting/reduction/matched-counts.json) · [Fault results](data/laya-orchestration/overhaul-20261129_helper_runs/historical-replays/campaign-accounting/reduction/mutations.tsv)

## 2026-11-29 07:08 IST — science petroleum route within native pipe extent

The Starship factory retried an infeasible plastic feed 33 times in 84 decisions. The dedicated router now searches span-limited surface detours. On an isolated 2.1.25 map the replayed 319-tile centre separation delivered gas and the plant completed nine crafts with supplied inputs and equipment. Straight pipes at 320-tile centre separation reported overextension. New routes count both endpoints. Version 1 records retain their original decoding and installed pipes undergo native status checks. A solver proof covers interval enumeration. All 61 focused checks passed. Fresh disposable runners activate this Python change. [Native geometry probe](data/laya-plastic-extent-20261129-CIGpZ6/facts.json) · [Starship trial](docs/handoffs/2026-11-29-starship-blue.md)

## 2026-11-29 07:16 IST — imported mall funding and persistent bookings

On disposable imports with a verified standing mall and stocked plates, the production menu now retains unpaid construction ghosts and active transaction bills. A transaction for plastic no longer clears an iron foundation shortage. Reopening a compact mall booking uses its inherited target and releases duplicate reservations for that target. Patched replays verified each case. All 214 focused tests passed, and the two property modules passed on three seeds. Four properties link to 14 historical fixes with behavioral before-and-after evidence. Fresh disposable Python runners activate the changes. [Replay results](data/laya-orchestration/overhaul-20261129_helper_runs/historical-replays/mall-shortfalls/patched-replay.log)

## 2026-11-29 07:21 IST — historical replay of the integrated mall and pipe fixes

Three mall properties failed on the parent of c79605f5 and passed on the fix. A translated two-axis boundary sweep likewise reproduced the pipe extent error before 371d026e and passed afterward, including legacy manifest decoding. The saved route counterexample also recovered its detour only after the fix. The census now links both repair groups to these tests. This evidence-only change requires no runtime action. [Mall replay](data/laya-orchestration/overhaul-20261129_helper_runs/historical-replays/mall-shortfalls/integrated-property-replay.json) · [Pipe replay](data/laya-plastic-extent-20261129-CIGpZ6/historical-route-property-replay.json)

## 2026-11-29 07:25 IST — BuildPlan placement consolidation

Direct sandbox placements and funded ghosts now share their configuration, verification, and cleanup logic. The Lua executor shrank by 61 lines. On Lua 5.4 and 5.5, the prior and consolidated executor matched on 1,038 offline scenarios with instrumented native calls, including 762 failed reports. All 130 focused checks passed. Rebuild both runtime mod variants and reload the disposable engine to activate. [Differential and scope](docs/handoffs/2026-11-29-layout-executor-consolidation.md)

## 2026-11-29 07:29 IST — paid Starship plastic and strict acceptance recovery

Starship funded 377 placements. Bots installed all 372 pipes and the dedicated plant made 16 plastic bars in eight crafts. The resumed controller funded a copper drill and belt. Four-pack consumption and MP4 gains were zero. Its checkpoint omitted the strict evidence accumulator. Ops captures now preserve that state, including gaps and events. An offline replay of its retained tick-996716 observation restored a current result for every predicate with zero fabricated earned events. Older bundles keep unknown provenance. All 47 checkpoint and evidence tests passed. Activation requires a fresh compatible disposable runner. [Gameplay and cleanup](docs/handoffs/2026-11-29-starship-paid-plastic.md) · [Controller replay](data/laya-starship-paid-plastic-20261129-31M4sB/replayed-strict-session.json)

## 2026-11-29 07:28 IST — Miniship dedicated-science continuation

One bounded diagnostic reloaded the tick-748569 C6 factory on integrated source and ran a fresh controller window. It retained one dedicated outlet, raised red crafts from 27 to 36 and consumed zero packs. The refinery completed 40 cycles, but an owned pipe ghost on the partially built plastic route caused the upstream readback to refuse 17 retries. Native paused reload verified the tick-842476 save and reproduced the refusal. A checkpoint limit failure reproduced locally with 543 valid invocation receipts. The replay's limit increase stayed in its private freeze, where 2,196 fast checks passed with two skips. All owned units and listeners cleared. No lifecycle action is required. [Before and after](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-miniship-dedicated-progression-20261129-070423/result.json)

## 2026-11-29 07:30 IST — petroleum verification during bot construction

An unbuilt pipe appeared in Factorio's fluid neighbor list and caused the dedicated refinery verifier to report a foreign supplier. The verifier now traverses installed entities on the same surface and force. A native fixture based on the Starship elbow verified the existing refinery with 21 of 22 pipes installed, kept the downstream segment disconnected, and rejected a real foreign supplier once the final pipe connected it. All 13 focused tests passed. Use a freshly frozen Python runner to activate. [Native before and after](docs/handoffs/2026-11-29-starship-paid-plastic.md)

## 2026-11-29 07:40 IST — Miniship checkpoint capacity

The paid red-science continuation reached 36 crafts. Its terminal checkpoint at tick 842476 contained 656 invocation receipts totaling 1,345,318 bytes. The original cap refused receipt 513 in replay. The shared capture and restore cap is now 2,048 files with the existing 16 MiB byte bound. Replay verified the hashes of all 671 context files from the retained checkpoint. All 56 focused checks passed, including capture and restore of a 513-receipt generation. Start a fresh disposable Python runner to use the increased limit. [Archive replay](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-miniship-dedicated-progression-20261129-070423/checkpoint-bound-replay.json)

## 2026-11-29 07:47 IST — stall detection observes installed feedstock hardware

A dedicated feedstock now advances the stall guard when native installed counts exceed the saved high-water mark for its episode and plan digest. Unchanged reads, ghost placement, and rebuilding to a prior count earn no credit. On entry, unseen inherited plans establish a baseline. In the archived Starship replay, seeding the recorded 193 installations let the guard credit completion at 377 and continue. Its unchanged control stalled at the original boundary. Checkpoints made before the signal lack that baseline. All 108 focused checks passed, including the archived replay and a generated high-water property. Use a freshly frozen Python runner. [Replayed observations](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-starship-paid-plastic-20261129-31M4sB/integrated-stall.log)

## 2026-11-29 08:07 IST — promoted rows serve production before mall surplus

Single-input promoted rows use a direct belt bus and their funded build includes a priority splitter and provider. The continuation is verified against the splitter's observed orientation and priority. Cable companions account for the planned electronic-circuit row and other working consumers. In the portless 2.1.25 gear fixture, all 72 priority-arm targets were bot-built. Over a 6,000-tick output drain the sink received 582 gears versus 57 with the old side tap, including pre-window belt stock. The priority arm added 260 gears to the provider after the drain stopped. This supplied fixture checks transport and bot placement. Fresh Python runners activate the change. [Native comparison](data/modular-planner-assessment-20261129/serial-gears/native-comparison.json)

## 2026-11-29 08:17 IST — recovery counterexamples linked to historical fixes

The same regression tests reproduced missing strict observation state, the 513th invocation refusal and a false construction stall on each historical parent, then passed on its fix. The native pipe-ghost reproduction also verifies its before-and-after behavior. The census links the four groups to those tests. Nine inventory checks passed. This evidence update needs no runtime action. [Historical cases](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/historical-replays/checkpoints/replay-results.json)

## 2026-11-29 08:29 IST — direction-aware belt search recovers advanced-circuit feeds

The typed router now includes a lower bound on unavoidable turns and prefers more advanced labels on tied estimates. The archived Starship occupancy reproduced five capped route failures. All five replayed inside the original 12,000 labels. An independent parent replay validated the complete three-feed packet at one captured site. Over 4,352 bounded empty-grid states the turn estimate never exceeded an independent minimum-turn search. The side-entry regression failed on the previous router, and all 73 parent-focused tests passed. Start a fresh disposable Python runner to use the changed route order. [Archived occupancy, search and packet](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-starship-pole-outlet-20261129-9XDa0i/advanced-circuit-replay/benchmarks.txt)

## 2026-11-29 08:39 IST — earned MP4 requires an incomplete baseline

Strict C9 now verifies an incomplete MP4 baseline before attributing level 4 completion and four-pack use to the run. Laya counts the requested completion edge once and excludes work on later levels from its progress guard. The old code credited an inherited level and repeatedly added research units on an unchanged later level. Legacy strict restart bundles with C9 unreached import. A reached c9-v1 latch is refused. All 161 focused checks and the 2,203-case fast gate passed with two skips. Fresh Python runners use the new predicates. [Focused verification](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/research-c9-v2-focused.log)

## 2026-11-29 08:42 IST — shared intermediate rows become a Laya choice

The opt-in variant adds an explicit order for six or more belt-fed machines where named downstream demand exceeds capacity or a saturated producer repeatedly leaves the same consumer short. The funded packet includes the feed, priority splitter and provider. Journal recovery waits for the same installed layout and verifies its first craft. Mall growth remains available. Actual delivery to both consumers and multi-input row commissioning remain open. The combined tree passed 128 focused checks, Lua syntax and the fast gate with 2,201 passes and two skips. Enable the variant on a fresh disposable Python runner. [Variant](docs/rl/laya_variants/ops-shared-intermediate-lines.json) · [Combined gate](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/shared-intermediate-combined-fast.log)

## 2026-11-29 08:43 IST — Starship pays for and runs an advanced-circuit row

On frozen bb79ce67 the mall funded 278 ghost placements. Bots installed every target, and the dedicated assembler crafted 78 advanced circuits. Other new rows made 16 dedicated red packs and 20 engines. Strict C6a first passed. The offshore-pump cell lacked reachable pipe for the sulfur water source. Blue and purple output, lab consumption and MP4 gains stayed zero. The tick-1199392 checkpoint verified 142 payloads. Both units and their four listeners cleared at zero global admission. The saved world is ready for a fresh compatible continuation. [Paid production and next blocker](docs/handoffs/2026-11-29-starship-paid-advanced-circuits.md)

## 2026-11-29 15:05 IST — mall stock requests keep dedicated belt rows separate

A finite mall stock order excludes the matching episode-owned dedicated row from its mall capacity survey. The order can fund a normal compact cell while the belt continues feeding its consumer. It services a loan for its own item and no longer spends the decision advancing the dependent loan. The Starship pipe regression deferred on the old path and reached compact-cell admission after the fix. The focused suite passed 232 checks and the fast suite passed 2,201 with two skips. A fresh disposable runner activates the Python change. [Regression and test evidence](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/dedicated-mall-stock/)

## 2026-11-29 15:13 IST — finite stock orders service only their own loan

In the next Starship trial an offshore-pump loan short of pipe intercepted five medium-pole orders, leaving an installed green-science belt row unpowered. Explicit finite stock orders now advance only a matching loan at the standing production entry point. Requests that need a borrowed cell still use the normal allocation and ownership checks. The pole regression reproduced the old deferral. All 289 focused checks and the fast gate passed, with two fast skips. A fresh disposable Python runner activates the change. [Replays and checks](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/explicit-stock-loans/)

## 2026-11-29 15:18 IST — Starship earns dedicated green packs and the sulfur water source

The 3a06e407 continuation funded the four-pole bridge, finished all 109 green-science placements and made 16 packs. The separate paid mall pipe cell supplied the offshore-pump loan, which crafted one pump. Both water-source targets installed. The paused replay reproduced all five sulfur water-route failures in both routing orders. Chemical and production science output, lab consumption and MP4 gains stayed zero. The tick-1325111 checkpoint verified 76 payloads. Both gameplay units and the probe closed at zero global admission. Use a fresh compatible continuation for the next paid run. [Outcomes and route evidence](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-starship-pole-isolation-20261129-TtmXws/summary.json)

## 2026-11-29 16:13 IST — sulfur search reaches both verified fluids

Dedicated fluid-only plants try source-side sites when the midpoint is cut off. A new petroleum branch can tap an installed pipe on the verified refinery segment. Its plan binds the tap and checks the joined extent before ghost submission. The paused Starship replay found a 283-placement packet with a projected 320 by 160 tile petroleum segment. The naive branch would occupy 325 tiles across it. Both route regressions fail on the old source. The focused suite passed 98 with one skip and the fast suite passed 2,201 with two skips. A fresh frozen Python runner activates the change. [Paused route](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-sulfur-tapped-probe-20261129-H3AkWZ/route-probe.json)

## 2026-11-29 16:17 IST — Starship earns dedicated sulfur

At 92991d96, bots installed the 283 funded targets. The powered plant completed 27 crafts, yielding 54 sulfur with three on the outlet belt. Its petroleum branch occupied the first tile in front of the outlet, blocking the chemical-science link. All 79 checkpoint payloads at tick 1403193 verified. Blue and purple output, lab consumption and MP4 gains stayed zero. The private unit and both listeners closed at zero global admission. [Paid factory and checkpoint](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-starship-paid-sulfur-20261129-NhqdS5/summary.json)

## 2026-11-29 16:24 IST — feedstock pipes preserve the next belt connection

Solid feedstock sources check two clear outlet tiles and reserve them through pipe routing, coverage and power planning. The archived sulfur replay routed petroleum around both tiles using four additional pipes and retained the 320 by 160 tile joined extent. The old code failed the new regression. The focused suite passed 82 checks and the fast gate passed 2,201 with two skips. The fix takes effect for new plans made by a fresh frozen Python runner. [Archive replay and checks](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/science-outlet-apron-JWyof2/)

## 2026-11-29 16:29 IST — Starship earns dedicated blue packs

The 1427b50d continuation funded and installed the revised 287-target sulfur plant and all 295 blue-row targets. Native readback traced the sulfur belt into the blue row, which made 12 packs in six crafts and held four at its outlet. Purple output, lab consumption and MP4 gains stayed zero. The tick-1429285 checkpoint verified 109 payloads. The private unit and both listeners closed at zero global admission. [Paid blue science and checkpoint](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-starship-paid-blue-20261129-zqhYTo/summary.json)

## 2026-11-29 16:33 IST — drill surveys include both outlet tiles

The first outlet repair checked two tiles during final placement while the drill survey still chose sites from one. The paused blue checkpoint reproduced a refusal for a purple-chain drill whose second tile held an underground belt. The shared footprint picks a north-facing drill at the same ore tile and leaves a legal smelter intake. The focused suite passed 135 checks and the fast gate passed 2,201 with two skips. A fresh frozen Python runner activates the change. [Refusal and corrected native replay](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/science-outlet-apron-JWyof2/)

## 2026-11-29 18:39 IST — Starship earns the first purple prerequisites

The paid blue import produced six electric furnaces and four productivity modules in dedicated rows. The rail iron smelter was installed inside the ore patch. All 81 medium-pole anchors were blocked, and a paused replay found no ore-safe substation site. Purple packs, lab consumption and MP4 progress stayed at zero. The tick-1513506 checkpoint verified 97 payloads and the private listeners closed at zero global admission. [Paid results](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-starship-paid-purple-20261129-Sw7eOA/summary.json)

## 2026-11-29 18:47 IST — power space joins mine-and-smelter siting

The dedicated mine survey now checks its adjacent smelter layout and pole space before selecting the drill. The smelter rechecks the fresh survey before placing ghosts. Replaying the paid tick-1484445 geometry moves the rail drill to a south-facing site with a compatible ore-safe smelter. The focused suite passed 65 checks. A fresh frozen Python runner uses the corrected siting. [Paused replay](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/four-pack-continuation-Em1hoT/smelter-probe.json)

## 2026-11-29 18:57 IST — paid Starship builds all four pack lines

On 34d6d0d5, an ore-safe substation powered the rail smelter. Laya funded the rail and purple rows, and bots installed all 213 purple targets. The row made 15 packs in five crafts with four at the outlet. The nine inherited labs consumed zero and MP4 stayed at 0 of 2,000. The run stopped after a lab reconciliation discovered there was no owned lab packet. The tick-1620423 checkpoint verified 152 payloads and both private sockets cleared. [Native production and checkpoint](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-starship-paid-purple-20261129-ZjNzGK/summary.json)

## 2026-11-29 19:02 IST — admit an owned lab directly after pack commissioning

With all four rows verified, the menu can offer the first dedicated lab alongside inherited labs immediately. The menu retains the larger target while its construction bill is pending. A pack row with a matching recorded construction operation earns one stall-guard reset on its first verified craft. The archived Starship replay exposes a target of ten labs in place of the initial reconcile request and credits only decision 180. A fresh frozen Python runner activates the change. [Menu and stall replay](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/four-pack-continuation-Em1hoT/lab-menu-replay.json)

## 2026-11-29 19:05 IST — route the first four-pack lab from scattered outlets

First lab sites survey the two approach tiles west of each input lane. Lab links use a bounded 48,000-label search. The paused paid checkpoint first refused a blocked approach, then exhausted 12,000 labels with the wider survey. The combined repair produced a validated 361-placement bill for one lab and four independent belt feeds. A fresh frozen Python runner activates both checks. [Paused lab plan](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/four-pack-continuation-Em1hoT/lab-budget.json)

## 2026-11-29 19:11 IST — retain the funded lab target while its bill fills

The first lab trial exposed a real bill but spent repeated selections rechecking unchanged pack rows. Completed rows now reappear for extra capacity or a named lab-source repair. The pending lab addition keeps its original count through funding waits. Replaying the last Starship menu removed four no-op pack actions and kept the initial ten-lab target from its shortage receipt. The tick-1655666 checkpoint verified 62 payloads and both private sockets closed at zero admission. A fresh Python runner activates the change. [Journal replay](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/four-pack-continuation-Em1hoT/lab-action-replay.json)

## 2026-11-29 19:15 IST — first native four-pack research on Starship

Frozen 9b8499d7 funded and submitted the 361-placement lab packet. The live native sample at tick 1702894 measured 24 of each pack consumed and 26.37 of 2,000 MP4 units. One of ten labs was working. The private run owned its existing deadline and cleanup. The next gear study moved to Miniship. [Session handoff](docs/handoffs/2026-11-29-starship-purple-and-lab-commissioning.md)

## 2026-11-29 19:22 IST — scope the mine census before the paid gear comparison

Miniship's copied checkpoint had 9.375 iron plates/s of ready capacity against 18/s required for six gear assemblers. The shared mine scan treated dedicated science drills as unfinished collectors. Removing the nine verified owned drills from the paused census retained two complete six-drill shared mines and cleared five false waits. The dedicated ops foundation and extension now pass those exact drill exclusions to the shared planner. A fresh disposable Python runner activates the scope check. [Native census](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-miniship-mine-scope-20261129-soBq8K/evidence.json)

## 2026-11-29 19:28 IST — gear comparison awaits common iron capacity

The corrected Miniship runner passed the false pending-mine gate and reached collector and refinery siting. From both shared-mine reference points it found no off-ore iron refinery within the existing bounds. Ready capacity stayed at 9.375 of the required 18 plates/s. The paired arms remain unlaunched. Both common-preparation saves verified and all Miniship trial engines and ports cleared at zero global admission. [Paid preparation outcomes](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/four-pack-continuation-Em1hoT/gear-pair-readiness.json)

## 2026-11-29 20:00 IST — final readback verifies four-pack delivery on Starship

The paid belt-fed lab run closed after 312 decisions. Native counters recorded 87 of each pack consumed and 94.6 of 2,000 Mining Productivity 4 units, with strict C7 and C8 accepted. The local copy of the tick-1946192 checkpoint passed all 212 payload checks. Both private listeners and the engine cleared. A fresh compatible continuation can use the verified checkpoint. [Terminal outcome](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-starship-paid-labs-20261129-2F0OYQ/summary.json) · [Cleanup](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-starship-paid-labs-20261129-2F0OYQ/cleanup.txt)

## 2026-11-29 20:10 IST — both hosts begin frozen validation

The four `5ddb7ee0` cohorts record 72 planned jobs across matched dedicated-science and shared-intermediate comparisons. Miniship filled 30 slots. Starship filled 12 and lowered its admission target to 10 at 97°C. Both schedulers retain their temperature, memory and UPS limits. The active cohorts use their existing frozen copies. [Campaign window and design](docs/rl/Laya_Current_Handoff.md#2026-11-29-2010-ist--two-validation-cohorts-per-host)

## 2026-11-29 23:07 IST — both-host validation reconciled

Miniship completed 36 of 36 jobs. Starship completed 20 of 36, timed out five at the cohort deadline and cancelled 11 before launch. All 56 completions stopped on the gameplay stall guard. Miniship peaked at 30 active worlds and completed 21.5 jobs per wall-hour. Starship peaked at 12 worlds, held five within scheduler limits for a full measurement window, and completed 6.7 jobs per wall-hour. All four units, 61 world reservations and owned sockets cleared. No runtime restart is needed. [Terminal operations](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/max-host-wave-I3uvmb/terminal-operations-20261129.json)

Dedicated-science treatment reduced strict C6 on both hosts and verified red output in three of 14 observed treatment runs. Shared-intermediate treatment improved Miniship's C4 count from four to eight of nine, with no repeatable pair advantage on Starship and no verified shared-row throughput in 596 choices. No observed run reached strict C7–C9. Both 102-job continuations remain gated. [Matched outcomes and exposure](docs/rl/Laya_Current_Handoff.md#2026-11-29-2307-ist--both-host-validation-closed)

## 2026-11-29 23:55 IST — preserve the C6 control and repair two validation failures

The strongest retained pre-overhaul 2.1.25 control earned and held strict `c6-v4` in 8/9 C0 runs. Revision `7152f26c` is pinned by `archive/20261129/c6-baseline/7152f26c` and a verified complete-history bundle with the original freeze, starter and mods. The checkpoint coordinator now closes admission when a full trial window no longer fits. Running trials retain their reservations and finish normally. A fresh frozen coordinator activates the cutoff. [Preserved baseline bundle](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/c6-regression-20261129-pk88vF/c6-baseline.bundle)

Seed 204107's unfunded copper-feed plan collided with the starter's north-facing drill at `(57.5, 26.5)`. The old replay submitted only the belt for the unrelated east-facing drill. An undispatched source now rechecks the site, releases a superseded material hold and replans. Its identity becomes fixed before funded ghost dispatch, and legacy records retain their original reconciliation semantics. The replay submits both pieces of a fresh source and keeps the starter drill. The focused suite passed 108 checks, including the portless native fixture. The fast gate passed 2,201 with two skips. Fresh frozen Python runners activate the change. [Fast gate](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/c6-regression-20261129-pk88vF/fast.log)

## 2026-11-30 00:02 IST — first regressions under matched gameplay validation

Miniship is comparing overhaul Python with the archived C6 controller under common policy, evaluator and historical mods. Starship is replaying the dedicated feedstock repair. Both cohorts have nine matched pairs, a full trial admission window and one read-only Terra observer. The next MP4 scaling pass starts from a confirmed concentration of 194 lab-reconciliation selections in the 312-decision paid lab run. The active units are already frozen from the verified revision. [Cohort and MP4 handoff](docs/rl/Laya_Current_Handoff.md#2026-11-30-0002-ist--c6-regression-and-dedicated-source-validations-active)

## 2026-11-30 00:05 IST — native replay moves an unfunded copper source

Starship sentinel `204107` resited its unfunded dedicated source after the starter took the old tile. The executor acknowledged both funded ghosts at tick 268247. The source advanced to the power gate after both targets installed. Dedicated red output remained unverified through decision 71. The frozen cohort continues. [Scoped native evidence](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/c6-regression-20261129-pk88vF/starship-source-s204107-live.json)

## 2026-11-30 00:32 IST — observe owned lab packets before offering repair

The dedicated lab menu uses the native route and equipment readback for episode-owned packets. At archived decision 311, a verified packet removes the repeated reconciliation choice. Power loss, a changed belt or unreadable telemetry exposes it again. The existing pending bill retains its target. All 88 focused checks passed, and the fast suite passed 2,201 with two skips. A fresh frozen Python runner activates the observation. [Archived menu replay](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-paid-mp4-20261130-Ryu9Zq/lab-menu-replay.json)

## 2026-11-30 00:38 IST — keep pack capacity visible after a paid import

The paid checkpoint loaded on Miniship with 34 verified feedstocks, 16 rows and one complete owned lab packet. The new observation suppressed lab reconciliation. After decisions 0–5 reverified the inherited pack rows, the C1 phase board offered only waits. A regression now checks that verified owned labs also expose under-capacity pack choices from the independent research demand board. Decisions retain per-pack capacity and short inputs. All 88 focused checks passed, and the second fast suite passed 2,201 with two skips. The change takes effect in the next frozen continuation. [Live validation job](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-paid-mp4-20261130-Ryu9Zq/job-status.json)

## 2026-11-30 00:40 IST — first MP4 iteration retained 129.25 units

Miniship consumed 32 of each pack and moved MP4 from 94.58 to 129.25 of 2,000 units. The owned lab packet stayed ready in all 111 decisions, with zero repair offers. The private unit released its world, sockets and host slot. The same-origin, same-seed pack-capacity continuation started on `b4dd0fd0`. [First run evidence](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-paid-mp4-20261130-Ryu9Zq/iteration-summary.json)

## 2026-11-30 00:51 IST — expose verified dedicated research precursor shortages

The second Miniship MP4 pilot gained 38.46 research units and consumed 35 of each pack, up from 34.67 units and 32 of each with the first pilot. The purple line had three assemblers at shutdown with module and furnace shortages, and the module producer lacked advanced circuits. The verified checkpoint retained 59 payloads and released its unit, sockets and reservation. Show a precursor expansion when the same acknowledged consumer twice lacks it as its only solid input and its owned row is below the research capacity requirement. Focused checks passed 94 of 94. The fast gate passed 2,201 with two skips. Lifecycle requires a fresh frozen runner. [Run comparison](docs/rl/Laya_Current_Handoff.md#2026-11-30-0051-ist--pack-capacity-trial-closed-and-precursor-choices-verified)

## 2026-11-30 00:59 IST — recover scheduler visibility for live cohorts with old ledgers

Miniship's scheduler omitted 16 running C6 jobs from eleven samples between 00:39:52 and 00:49:55 IST because their ledger had not changed since 00:24:05. Every job recorded decisions during that interval. The shared admission lock still counted their reservations. Host discovery now checks the coordinator's fresh pulse and process identity before dropping a stale ledger. Archived and pre-boot ledgers remain excluded. Scheduler checks passed 137 of 137 and the fast gate passed 2,201 with two skips. Lifecycle requires installing the verified scheduler copy and restarting only that service after active campaigns close. [Telemetry and decision receipts](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/c6-regression-20261129-pk88vF/miniship-scheduler-stale-ledger.json)

## 2026-11-30 01:02 IST — distinguish a depleted dedicated drill from disconnected hardware

The third MP4 pilot installed two more module assemblers and gained 34.15 MP4 units. It returned 201 downstream failures after the electronic-circuit iron drill exhausted its mining area. Native readback retained the same output belt and downstream connection in two independent terminal saves. The runner now reports a typed supply shortage with the original drill and outlet identity. Focused checks passed 68 of 68 and the fast gate passed 2,201 with two skips. Lifecycle requires a fresh frozen runner. [Pilot and next probe](docs/rl/Laya_Current_Handoff.md#2026-11-30-0102-ist--the-precursor-trial-identifies-an-exhausted-iron-source)

## 2026-11-30 01:22 IST — restore paid iron delivery through the original outlet

On a fresh copy of the depleted MP4 checkpoint, joint power and belt siting found a 20-placement replacement under an existing powered substation. The mall made eight underground belts and funded the complete plan. Native readback traced ore through the original outlet and measured 13 further crafts at its furnace. The save archive passed ZIP integrity and the isolated unit, engine, listeners and reservation cleared. The next runner needs a restartable owned repair before guided MP4 continuation. The separate gear survey found two candidate iron districts of 15 and 11.25 nominal plates per second whose combined delivery remains to be measured. [Native results](docs/rl/Laya_Current_Handoff.md#2026-11-30-0122-ist--paid-replacement-supplies-the-original-iron-outlet)

## 2026-11-30 02:41 IST — close both C6 validation cohorts

All 36 planned jobs completed and released their reservations and 72 ports. In nine Miniship pairs the archived controller earned strict C6 in eight and held it in seven, while the overhaul earned and held C6 in six. Starship's resiting treatment held C6 in one of nine and the reference held none. Two Miniship jobs consumed all four packs and gained 13.2 and 3.3 MP4 units. Neither cohort advances to the continuation. Lifecycle complete. [Matched results](docs/rl/Laya_Current_Handoff.md#2026-11-30-0241-ist--both-c6-validation-cohorts-closed)

## 2026-11-30 02:55 IST — integrate Neon’s runtime and verify paid ore delivery

Integrated inline research and execution receipts, opt-in fast execution, owned ore replacement, dedicated-row and lab expansion, restartable named-consumer taps, and coal and refinery recovery. The fast gate passed 2,214 tests with two skips and the invariant inventory check passed. Native Miniship readback verified 18 additional iron crafts after the repair and 50.62 MP4 units in the guided continuation. The two trial units closed. Named-consumer throughput, a matched speed gain and campaign adoption still require their own evidence. The Starship coal-only comparison is running with a fixed 18-job denominator and the updated host scheduler. Use fresh frozen runners and private rebuilt mods for the integrated runtime. [Native and campaign evidence](docs/rl/Laya_Current_Handoff.md#2026-11-30-0255-ist--paid-ore-repair-and-integrated-mp4-trial)

## 2026-11-30 03:01 IST — recheck research before declaring a stall

The integrated MP4 run exceeded its 18,000-tick stall interval during one copper-cable planning call. Native research rose during that call. Before declaring a stall, the runner now pairs a fresh research report with a fresh factory sample and records verified advances or completion. A regression covers unchanged research, progress, and completion across a 24,000-tick operation. All 78 focused checks and the fast gate with 2,214 passes and two skips succeeded. The change takes effect in a fresh Python runner. The copper-cable route is a separate paused replay. [Observed run and stall](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-mp4-integrated-repair-20261130-daPvzc/iteration-summary.json)

## 2026-11-30 03:10 IST — connect a dedicated return around a blocked straight approach

The native MP4 retry confirmed the stall fix and reached its tick window with 57.22 units gained and 52 of each pack consumed. On the exact paused cable checkpoint, an existing cross-belt physically occupied the straight return approach. The planner now considers a clear perpendicular approach ending on a new surface belt that faces the original outlet. The paused replay went from 48 searches and 55.52 seconds without a plan to two searches and a legal 187-placement packet in 1.29 seconds. Focused checks passed 62 of 62 and the fast gate passed 2,214 with two skips. Fresh frozen Python runners use the fix. Paid placement and delivery are separate measurements. [Native outcomes](docs/rl/Laya_Current_Handoff.md#2026-11-30-0310-ist--verify-the-stall-fix-and-the-cable-return)

## 2026-11-30 03:16 IST — keep the long-handed inserter producer available for repeat bills

The paid MP4 retry met a short long-handed inserter order, vacated the only standing cell, and needed a new assembler to fulfill the next order. The existing standing-cell protection now keeps the dense mall's long-handed inserter seed configured and capped by demand. Legacy self-loans restore its original requests. Focused material and mall checks passed 139 of 139, and the fast gate passed 2,214 with two skips. A fresh Python runner uses the fix. Both hosts now run the verified scheduler revision `848383e9` with their existing configuration. [Native loan history](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-mp4-stall-refresh-20261130-aYaoM2/results/laya-runner.log)

## 2026-11-30 03:24 IST — commission the cable return and launch corridor validation

Native Factorio verified all seven cable assemblers and the paid corner connection to the original belt. One new assembler completed four crafts. The final factory still had a single working copper furnace and all eight cable assemblers lacked inputs. The standing long-handed inserter delivered two separate orders on the same unit, from 11 to 15 in stock. Those diagnostics closed. Miniship launched its 18-job refinery corridor comparison and Starship's separate 18-job coal comparison has admitted every planned job. Both have terminal reconciliation scheduled. [Native receipts and frozen cohorts](docs/rl/Laya_Current_Handoff.md#2026-11-30-0324-ist--paid-cable-line-installed-and-both-c6-fixes-in-validation)

## 2026-11-30 03:43 IST — deliver copper to the seven added cable assemblers

The mall produced the four missing underground-belt items before a 21,600-tick native pair from the same prepared save. All ten funded placements installed. Treatment delivered an estimated 981 plates to the seven added machines for 970 crafts and 1,940 cable. Control had zero added crafts. Treatment gained 191 electronic-circuit crafts and 27 advanced-circuit crafts over control. Both arms made three purple packs and consumed three of each required pack. Six treatment assemblers ended at full output. A paused reload reproduced the verifier's refusal of the undeclared join. The disposable units and reservations cleared. [Matched delivery results and reload fault](docs/rl/Laya_Current_Handoff.md#2026-11-30-0343-ist--pay-for-a-supplemental-copper-feed-to-the-existing-cable-row)

## 2026-11-30 03:58 IST — keep funded supplemental inputs verifiable after restart

The opt-in science feed operation funded ten belts and repeated the native throughput result. A fresh paused reload verified the declared route, rejected missing ownership and a changed supplier unit, and dispatched zero placements. All 63 focused checks and 2,214 fast checks passed, with two skips. All diagnostic slots and listeners closed. A fresh Python runner activates the operation. The next measured shortage is advanced circuits at the productivity-module row. [Ownership, throughput and lifecycle](docs/rl/Laya_Current_Handoff.md#2026-11-30-0358-ist--verify-the-funded-copper-feed-after-restart)

## 2026-11-30 04:29 IST — reconcile Miniship's historical C6 comparison after deadline

The journal and frozen plan reconcile all 18 completed jobs and nine pairs. Every admission preceded the full-window cutoff and the cohort released all owned engines, ports and reservations. The control earned and held C6 in 8/9 and 7/9, respectively. The overhaul earned and held it in 6/9. Its two C4 misses repeatedly hit the refinery corridor and ghostless coal mine blockers. All 47 focused checks passed, including the two targeted regressions. Adoption remains withheld while the separate validations finish. Lifecycle is complete for the reviewed cohort. [Full reconciliation, native counters and fault traces](docs/rl/Laya_Current_Handoff.md#2026-11-30-0429-ist--reconcile-miniship-c6-after-the-frozen-deadline)

## 2026-11-30 04:40 IST — enforce the saved refinery growth reservation

Miniship seed 205002 reproduced a pole collision at 6→18 iron furnaces. Offline replay showed that all four pole tiles were already reserved in the saved refinery growth area and missing from the placement view. The view now exposes the saved area. The existing collision validator still refused the installed pole. All 182 focused and 2,214 fast checks passed, with two fast skips. Fresh Python runners use the fix. [Replay, tests and lifecycle](docs/rl/Laya_Current_Handoff.md#2026-11-30-0440-ist--enforce-the-saved-refinery-growth-reservation)

## 2026-11-30 06:40 IST — close both isolated validations and identify the paid circuit bottleneck

All 36 jobs completed and released their listeners and reservations. Final C6 was 5/9 to 6/9 on Miniship and 1/9 to 3/9 on Starship, with more recorded typed events in both treatments. The 205002 coal fallback selected a stone-foundation drill. In the separate paid MP4 trace, electronic circuits were the only missing next-craft ingredient across the 13 advanced-circuit assemblers. The fast runner now yields between operations for new roboport waves, with 137 focused and 2,214 fast checks passing and two skips. Use a fresh Python runner. [Matched evidence, native counters and lifecycle](docs/rl/Laya_Current_Handoff.md#2026-11-30-0640-ist--close-the-isolated-c6-validations-and-trace-the-mp4-feed)

## 2026-11-30 07:49 IST — close the refinery corridor review after deadline

The after-deadline audit matched all 18 jobs, fresh native polls, recorded engine PIDs, ports and reservations. Peak occupancy was 18 and wall throughput was 10.39 jobs per hour. Both arms earned C6 in 6/9 and held it in 5/9 control versus 6/9 treatment. Iron collisions affected fewer treatment jobs at 6→12 and more at 6→18. All 669 iron refusals submitted zero plans. Both arms acknowledged four copper cutovers, with five service returns and three coverage waits across the eight. The diagnostic cohort did not clear continuation, and all scoped lifecycle checks passed. [Matched and mechanistic evidence](docs/rl/Laya_Current_Handoff.md#2026-11-30-0749-ist--reconcile-the-miniship-corridor-validation-after-deadline)

## 2026-11-30 09:06 IST — close the Starship coal ownership review after deadline

All 18 jobs and nine matched pairs reconciled. Strict C4 ever and held was 1/9 control versus 5/9 treatment, with working shared coal delivery verified in the same counts. Strict C6 ever and held was 1/9 versus 3/9. Treatment recorded zero typed ghostless coal waits versus 130, alongside more operational faults. The diagnostic stays below the continuation gate. Starship held 17 active slots for four fully measured samples with no scheduler constraint and completed 10.55 jobs per wall hour. The cohort unit, all recorded engines, listeners and reservations cleared. [Native coal delivery, fault ledger and host measurements](docs/rl/Laya_Current_Handoff.md#2026-11-30-0906-ist--reconcile-the-starship-coal-validation-after-deadline)

## 2026-11-30 10:29 IST — move new Factorio work to Miniship

Starship admissions are paused at zero until explicitly restored. The shared queue assigns new runs, retries and continuations to Miniship. Starship had zero active and queued worlds when the hold was set. [Host routing and lifecycle](docs/rl/Laya_Current_Handoff.md#2026-11-30-1029-ist--route-new-factorio-work-to-miniship)

## 2026-11-30 10:39 IST — close the Starship funded-dispatch replay

Reconciled 18 completed jobs, nine seed pairs and 18 fresh terminal polls. Strict C6-v4 ever and held was 0/9 control versus 1/9 treatment. C4 and C5 each went from 1/9 to 2/9, while C2 and C3 declined. The first treatment fault by wall time reproduced a reserved copper route conflict. The bound seed's copper resite still enabled 16 red packs. The retrospective diagnostic stays below the continuation gate. Exact PID, port and reservation checks passed. [Terminal review and lifecycle](docs/rl/Laya_Current_Handoff.md#2026-11-30-1039-ist--reconcile-the-starship-funded-dispatch-replay)

## 2026-11-30 11:11 IST — launch Miniship Python tracing

Started five Miniship C0 diagnostics on frozen `86f90079`. Each recorded a live Python trace joined to its selected decision, operation invocation and native executor acknowledgement. Five GPT-6.2 Sol observers are assigned, one per run. The fast gate passed. The cohort is active under its 14:08:59 IST deadline. [Run scope and evidence](docs/rl/Laya_Current_Handoff.md#2026-11-30-1111-ist--launch-five-traced-miniship-runs)

## 2026-11-30 11:29 IST — fix the shared copper route conflict from the trace

Seed 204101's shared copper retry mistook a dispatched dedicated drill for a shared mine. Shared plate planning now excludes dedicated drills by dispatch ownership. The offline replay preserved all 56 original route actions for both a pending ghost and an installed unpowered drill. All 52 focused tests and the fast gate passed. Live validation is pending on a fresh Miniship runner. [Trace and lifecycle](/home/miniship/.t3/worktrees/Factorio_Cursor_RL_Agent/feat-laya-weekly-struct-0b6bfe5d8f6d8458/docs/rl/Laya_Current_Handoff.md#2026-11-30-1129-ist--keep-dedicated-drills-out-of-shared-mine-discovery)

## 2026-11-30 11:37 IST — protect reserved haul tiles during science siting

Seed 204106's dedicated drill overlapped three tiles of its saved iron haul. Dedicated source siting and unfunded retries now honor those same-episode claims. The retained overlap reproduced offline. All 100 focused tests and the fast gate passed. Seed 204102's refinery power corridor still needs a verified route into its own reserved district. [Evidence and lifecycle](docs/rl/Laya_Current_Handoff.md#2026-11-30-1137-ist--protect-the-shared-haul-from-dedicated-science-siting)

## 2026-11-30 11:57 IST — protect the refinery corridor during power hookup

The controller connects a verified owned refinery network from its perimeter. Seed 204102's simulated bridge crossed zero reserved tiles. All 156 focused tests and the fast gate passed. Three traced Miniship replays are queued behind physical cleanup of the five-run diagnostic. [Replay and lifecycle](docs/rl/Laya_Current_Handoff.md#2026-11-30-1157-ist--route-refinery-power-through-the-owned-district-edge)

## 2026-11-30 21:24 IST — fix the stock-gate file fallback

Two traced runs fenced later mutations when file fallback re-entered its own dispatch journal. Revision `88debf75` uses one journal boundary per command. All 70 focused tests and the fast gate passed. Both Miniship replays are running with Python traces and a 23:53:55 IST deadline. Native stock-gate dispatch verification is pending. [Evidence and lifecycle](docs/rl/Laya_Current_Handoff.md#2026-11-30-2124-ist--fix-stock-gate-dispatch-and-start-two-traced-replays)

## 2026-11-30 23:12 IST — verify stock-gate dispatch and test the next two fixes

The completed Miniship replay recorded two successful cached stock-gate dispatches and later acknowledged construction. Both jobs released their slots and missed final C6. The opening oil fix passed 134 focused tests, and its native replay is running with Python tracing. The supplemental feed fix passed 63 focused tests. A separate paid comparison is testing one more electronic-circuit assembler on the existing feed. Both fast gates passed. Fresh disposable runners carry the Python changes. [Evidence and lifecycle](/home/miniship/.t3/worktrees/Factorio_Cursor_RL_Agent/feat-laya-weekly-struct-0b6bfe5d8f6d8458/docs/rl/Laya_Current_Handoff.md#2026-11-30-2312-ist--test-paid-electronic-circuit-delivery)

## 2026-11-30 23:20 IST — prevent cross-district power collisions

The default session now exposes committed footprints to every power bridge. Both recorded collision mechanisms reproduced offline and cleared in the regression. All 146 focused tests and the fast gate passed. Two traced Miniship replays use the change. The separate paid pair installed one more electronic-circuit assembler and made 93 additional advanced circuits and two additional productivity modules over its 21,600-tick window. Both arms gained 11.88 MP4 units. Both paid arms released their units, slots and sockets. [Evidence and lifecycle](/home/miniship/.t3/worktrees/Factorio_Cursor_RL_Agent/feat-laya-weekly-struct-0b6bfe5d8f6d8458/docs/rl/Laya_Current_Handoff.md#2026-11-30-2320-ist--preserve-refinery-footprints-and-close-the-paid-electronics-pair)

## 2026-11-30 23:59 IST — yield during managed starter retirement

The sulfur replay closed after 308 decisions. It held C4 and C5, and the sulfur ownership trigger remained unexercised. One stone retirement spent 124.22 seconds across two accepted bot orders in the same decision. Revision `895603e0` yields while managed recovery is pending. All 125 focused tests and the fast gate passed. A fresh traced Miniship runner is checking native behavior. [Outcome and lifecycle](docs/rl/Laya_Current_Handoff.md#2026-11-30-2359-ist--yield-while-bots-retire-the-starter)

## 2026-12-01 00:05 IST — keep funded refinery growth selectable

Seed 204101 cleared all 15 power pole footprints. The phase change removed its unfinished copper extension while the existing bill still held two splitters. Revision `51a14ab4` keeps the legal growth option visible once that bill is ready. The recorded menu replays, all 182 focused tests and the fast suite passed. A fresh Miniship diagnostic is queued behind the power cohort. [Handoff](docs/rl/Laya_Current_Handoff.md#2026-12-01-0005-ist--preserve-ready-refinery-work-across-phase-changes)

## 2026-12-01 00:13 IST — retry power from an exterior primary pole

Both district power replays released their owned worlds. Seed 204106 verified six stone furnaces and then logged 65 route refusals from a source whose entire wire-reachable area was reserved. Revision `55b499c5` searches for an exterior primary pole after that refusal. All 138 focused tests and the fast gate passed. A fresh Miniship diagnostic carries the Python fix. [Receipts and lifecycle](docs/rl/Laya_Current_Handoff.md#2026-12-01-0013-ist--reconnect-a-science-row-from-an-exterior-power-pole)

## 2026-12-02 04:48 IST — launch two major upgrades across ten matched seeds

First belt-fed production rows can size to demand and supply, and Laya can identify existing consumers for a stocked starter chest during retirement. Three verified consolidations removed 211 tracked lines. The two gameplay changes added 369 including tests. An oil-survey regression fixture added one more test line, bringing the integrated tree to 272,136 lines, up 159. Miniship launched 30 jobs with one common control per seed. Fifteen had reached gameplay at the launch audit. The terminal check is scheduled for December 2 at 09:46 IST. [Launch and frozen revisions](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-major-upgrades-shared-30-20261202-044211/launch-receipt.json) · [Reduction audit](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/codebase-reduction-20261202/subsystem-audit.md)

## 2026-12-02 09:46 IST — close both major-upgrade comparisons

All 30 Miniship jobs closed with 28 gameplay stalls and two tick-limit exits. Row sizing exposed a shared line in 6/10 matched treatments versus 0/10 controls. One funded cable row reached native installation. Starter-provider observations showed assigned stone-brick pickups and a measured 34-brick decrease at the exact 204103 chest. All 30 consumed zero packs and gained zero MP4 units. Neither change met the adoption rule. All 30 reservations and 61 owned processes cleared. No lifecycle action remained. [Terminal evidence](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-major-upgrades-shared-30-20261202-044211/terminal-receipt.json) · [Current handoff](docs/rl/Laya_Current_Handoff.md#2026-12-02-0946-ist--close-the-30-job-shared-control-comparison)

## 2026-12-02 17:06 IST — verify the first shared-production and starter upgrades

Miniship's offline replays now resume a paid shared line through power and route permanent belt consumers from a verified tap. The stone starter records native placement ownership before coverage bring-up. The C6 replay isolates refinery supply as its next native test, and research reports bind sustained rates to their actual tick windows. The integrated fast gate passed 2,215 with two skips. Mall consolidation removed 26 production lines and tracked source grew 372 lines overall. Native verification requires fresh frozen runners. [Implementation and evidence](/home/miniship/.t3/worktrees/Factorio_Cursor_RL_Agent/feat-laya-weekly-struct-0b6bfe5d8f6d8458/docs/handoffs/2026-12-02-miniship-commissioning-upgrades.md)

## 2026-12-02 — verified cohort closeout delivery

Added a Miniship user timer hook that checks frozen job accounting and the scheduler's physical cleanup gate before queueing a T3 controller review. The closeout and replay skills share a receipt validator for hashes, result scope and milestone denominators. Four focused checks and the 2,200-case fast gate passed with one skip. A read-only registry check accepted all 30 jobs in the December 2 major-upgrades cohort. Lifecycle: install the user timer and route frozen completions through one sender. Factorio runners and mods need no restart. See docs/rl/Laya_Cohort_Closeout.md.
