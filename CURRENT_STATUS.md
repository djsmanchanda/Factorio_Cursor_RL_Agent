# Path: Factorio_Cursor_RL_Agent/CURRENT_STATUS.md
# Purpose: Recent project status log. First thing any agent reads when resuming work.

# CURRENT_STATUS

Append-only. Newest entries at the bottom. Entries older than about two weeks
move to `docs/archive/status/<YYYY-MM>.md`.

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

## 2026-12-01 01:02 IST — verify traced placements in the Factorio GUI

Two seed 204101 attempts lost runner readbacks with a GUI client joining or already connected. The recovered save ran headless for 21 traced decisions. Its copied snapshot verified both new iron-starter furnaces crafting beside the inherited six-furnace row. The final native poll held C4 and C5, with C6 failed. All three attempts released their engines, sockets and reservations. The GUI closed and Miniship returned to 1280×720 with its no-sleep lock active. [Evidence and lifecycle](docs/rl/Laya_Current_Handoff.md#2026-12-01-0100-ist--trace-seed-204101-with-a-separate-gui)

## 2026-12-01 01:27 IST — trace iron clearance and stone output at C6

Miniship seed 97102 resumed its earned C6 checkpoint with verified ownership and passed C6 at the end of 40 traced decisions. Native 1080p snapshots confirmed the two poles that blocked eight iron extensions and six new stone drills installed upstream of six full-output furnaces. The engine, ports and reservation cleared. The GUI closed and the 1280×720 no-sleep lock was verified. [Evidence and lifecycle](docs/rl/Laya_Current_Handoff.md#2026-12-01-0127-ist--observe-a-restored-c6-factory-on-miniship)

## 2026-12-01 02:50 IST — verify retirement yields and clear the dedicated gear route

Miniship seed 204102 yielded after each stone deconstruction order in 1.174 s and 0.459 s. The predecessor spent 124.22 s inside one decision. Both ledgers ended `retiring`. The revised run held strict C6, produced zero science packs and cleared its unit, processes, ports and reservation. Revision `b92433cb` routed a dedicated gear packet around the copper claim in offline replay. Revision `8f06218e` removed the unsupported raw-stone craft option. The 162 focused checks and fast gate passed. A fresh frozen runner is needed for native validation. [Evidence and lifecycle](docs/rl/Laya_Current_Handoff.md#2026-12-01-0250-ist--retirement-yield-and-dedicated-gear-routing)

## 2026-12-01 03:08 IST — resume acknowledged power bridge construction

Miniship seed 204106 powered and crafted its dedicated gear prerequisite. It followed green science, leaving the alternate primary anchor unexercised. The native final poll held C4 and C5, with zero science packs produced or consumed. Revision `8c31f104` yields for a funded bridge and reconciles its exact footprint on retry. The retained substation regression passed with one placement across journal reopen, along with 103 focused checks and the fast gate. Native validation needs a fresh frozen runner. The predecessor, replay and ready-growth port owner cleared their units, processes, listeners and reservations. [Evidence and lifecycle](docs/rl/Laya_Current_Handoff.md#2026-12-01-0308-ist--reconcile-the-exterior-anchor-replay-and-yield-for-power)

## 2026-12-01 04:27 IST — validate stone routing and staged starter retirement

The Opus and Haiku review linked all three unrecovered construction-robot drops to stone starter retirement. Revision `744f1ab0` checks collector belt headings before dispatch. Revision `fd6f82c1` lets the starter provider drain before bot recovery. Both focused regressions passed. Six jobs across two traced Miniship cohorts use the original 50/50 robot starter. Two observers follow seed 204101 stone routing and seed 204102 retirement. Terminal reconciliation is scheduled for 07:26 IST. [Evidence and lifecycle](docs/rl/Laya_Current_Handoff.md#2026-12-01-0427-ist--observe-the-stone-routing-and-starter-drain-fixes)

## 2026-12-01 04:32 IST — verify funded paired-mall resumption

Revision `e991163c` keeps one funded placement and its chest settings across a decision yield and journal reopen. The retained seed 204102 iron-stick case commissioned the same cell after installation with one support configuration and one recipe configuration. All 100 integrated focused checks passed. The fast gate passed with two skips. Two more frozen Miniship jobs test this behavior with the original bot counts and a 07:01:58 IST deadline. [Evidence and lifecycle](docs/rl/Laya_Current_Handoff.md#2026-12-01-0432-ist--test-the-funded-paired-mall-continuation)

## 2026-12-01 04:46 IST — verify loan crafts at native recipe switch

Paired Miniship seed 97102 runs restored earned C6. At decision 12, control `e991163c` claimed four advanced-circuit crafts and restored the inserter after 193 ticks. Treatment `986bfa9e` sampled the native baseline at recipe application and restored after 1,859 ticks, once it verified delivery. Both held strict C6 and consumed zero science at the end of the measurement window. Their units, processes, ports and reservations cleared. This result applies to the frozen three-mod snapshot and matching Python runner. [Evidence and lifecycle](docs/rl/Laya_Current_Handoff.md#2026-12-01-0446-ist--verify-native-recipe-switch-craft-attribution)

## 2026-12-01 04:58 IST — keep funded ore-mine growth visible

Ready-growth seed 204101 held strict C4 and completed 215 decisions before losing telemetry. Copper growth was unexercised. The frozen traces exposed ready iron mine work missing from the menu across phase changes. Revision `98640d2b` restores that exact option in offline replay. Revisions `c0a7e5c7` and `fbe9810e` add one read-only retry for missing observations and exact refinery output facts. The integrated suite passed 126 focused and 2,214 fast checks with two skips. The closed replay's resources cleared. New native verification needs a fresh frozen Python runner. [Evidence and lifecycle](docs/rl/Laya_Current_Handoff.md#2026-12-01-0458-ist--reconcile-ready-growth-and-retain-funded-mine-work)

## 2026-12-01 05:14 IST — reconcile stone heading and paired mall

Both stone-heading arms finished 313 decisions with zero stone collector expansions. Treatment's short stone foundation fed its six native furnaces. The paired-mall treatment verified three funded support configurations in the same decisions as their placements. The prolonged iron-stick wait remains unexercised. Both pairs released their units, processes, sockets and reservations. These are diagnostic outcomes under the existing adoption rule. [Evidence and lifecycle](docs/rl/Laya_Current_Handoff.md#2026-12-01-0514-ist--close-the-stone-heading-and-paired-mall-diagnostics)

## 2026-12-01 07:33 IST — reconcile the eight review jobs

All planned Miniship jobs closed with four tick-limit exits and four gameplay stalls. All used the original 50/50 robot starter and zero grants. Seed 204106 verified staged stone machinery removal while the stocked provider stayed available. Physical provider removal remains unverified. Seed 204102 verified full staged copper release. The two starter-drain treatments stalled at distinct iron and steel prerequisites. No run consumed science. The post-deadline check verified all three units, their processes, sockets and reservations cleared. No lifecycle action was required. [Evidence and diagnostic assessment](docs/rl/Laya_Current_Handoff.md#2026-12-01-0733-ist--reconcile-all-eight-miniship-review-jobs)

## 2026-12-01 17:04 IST — use one shared control per seed

Multi-variation comparisons now use about ten matched seeds by default. Each seed runs every variation and one common control. When the user requests helpers, cover the same seed in every arm. The documented convention applies to new experiment designs. [Scheduler runbook](docs/rl/Laya_Host_Scheduler.md#matched-multi-variation-comparisons-2026-12-01)

## 2026-12-01 21:18 IST — start the 40-job shared-control cohort

Miniship launched the ten-seed comparison of three independent review fixes and their common control. Exact input hashes and the planned one-control-per-seed blocks verified before launch. All four fast gates and the three focused suites passed. The December 2 deadline is 02:15:48 IST, followed by the scoped terminal audit at 02:19 IST. [Evidence and lifecycle](docs/rl/Laya_Current_Handoff.md#2026-12-01-2118-ist--start-40-matched-runs-with-a-shared-control)

## 2026-12-02 02:31 IST — reconcile the 40-job shared-control cohort

Miniship closed 40/40 jobs across ten seeds with one common control and three single-fix arms. There were 28 gameplay stalls and 12 tick-limit exits. Native evidence reproduced the stone-heading collision and later clean reroute, showed stocked stone providers blocking staged retirement, and verified funded paired-mall commissioning across multiple decisions. At matched cutoffs starter drain held strict C3 in 0/10 versus 7/10 controls, and paired-mall yield held C2 in 5/10 versus 9/10. No arm passed the adoption gate. All jobs used the original 50/50 robot starter with zero grants. Native pack consumption and MP4 progress were zero. All scoped resources cleared and no lifecycle action was required. [Evidence and lifecycle](docs/rl/Laya_Current_Handoff.md#2026-12-02-0231-ist--reconcile-the-40-job-shared-control-cohort)

## 2026-12-02 04:48 IST — launch two major upgrades across ten matched seeds

First belt-fed production rows can size to demand and supply, and Laya can identify existing consumers for a stocked starter chest during retirement. Three verified consolidations removed 211 tracked lines. The two gameplay changes added 369 including tests. An oil-survey regression fixture added one more test line, bringing the integrated tree to 272,136 lines, up 159. Miniship launched 30 jobs with one common control per seed. Fifteen had reached gameplay at the launch audit. The terminal check is scheduled for December 2 at 09:46 IST. [Launch and frozen revisions](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-major-upgrades-shared-30-20261202-044211/launch-receipt.json) · [Reduction audit](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/overhaul-20261129_helper_runs/codebase-reduction-20261202/subsystem-audit.md)

## 2026-12-02 09:46 IST — close both major-upgrade comparisons

All 30 Miniship jobs closed with 28 gameplay stalls and two tick-limit exits. Row sizing exposed a shared line in 6/10 matched treatments versus 0/10 controls. One funded cable row reached native installation. Starter-provider observations showed assigned stone-brick pickups and a measured 34-brick decrease at the exact 204103 chest. All 30 consumed zero packs and gained zero MP4 units. Neither change met the adoption rule. All 30 reservations and 61 owned processes cleared. No lifecycle action remained. [Terminal evidence](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-major-upgrades-shared-30-20261202-044211/terminal-receipt.json) · [Current handoff](docs/rl/Laya_Current_Handoff.md#2026-12-02-0946-ist--close-the-30-job-shared-control-comparison)

## 2026-12-02 17:06 IST — verify the first shared-production and starter upgrades

Miniship's offline replays now resume a paid shared line through power and route permanent belt consumers from a verified tap. The stone starter records native placement ownership before coverage bring-up. The C6 replay isolates refinery supply as its next native test, and research reports bind sustained rates to their actual tick windows. The integrated fast gate passed 2,215 with two skips. Mall consolidation removed 26 production lines and tracked source grew 372 lines overall. Native verification requires fresh frozen runners. [Implementation and evidence](/home/miniship/.t3/worktrees/Factorio_Cursor_RL_Agent/feat-laya-weekly-struct-0b6bfe5d8f6d8458/docs/handoffs/2026-12-02-miniship-commissioning-upgrades.md)

## 2026-12-02 — verified cohort closeout delivery

Added a Miniship user timer hook that checks frozen job accounting and the scheduler's physical cleanup gate before queueing a T3 controller review. The closeout and replay skills share a receipt validator for hashes, result scope and milestone denominators. Four focused checks and the 2,200-case fast gate passed with one skip. A read-only registry check accepted all 30 jobs in the December 2 major-upgrades cohort. Lifecycle: install the user timer and route frozen completions through one sender. Factorio runners and mods need no restart. See docs/rl/Laya_Cohort_Closeout.md.

## 2026-12-02 23:36 IST — restore Round 01 native admission

The first eight C0 attempts stopped before prepare because enqueue and dispatch used different scheduler generations. Controller A started a new frozen cohort using one scheduler revision throughout, with the same candidates, source and four historical same-seed controls. The original ledger retains all eight infrastructure failures. Recovery runs on Miniship through 02:30 IST. C6 admission awaits the compatible executor and migration provenance. [Controller receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-01/controller-recovery.json)

## 2026-12-02 23:49 IST — verify the C6 restart launcher and recover C0 after reboot

Miniship's reboot interrupted eight running C0 treatments. Controller A preserved their evidence and launched eight fresh jobs against the same controls. All eight new starts verified the original 50/50 robot kit and zero grants. The shared C6 launcher fix `dc83ae53` passed two offline regressions and the fast gate with 2,215 passed and two skips. The lifecycle action is a fresh four-seed disposable baseline with the frozen launcher and measured revision `22fb8ce6`. [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 00:23 IST — freeze the C6 installed-transport diagnostic

Baseline seed 101029 reached owned petroleum delivery, then stalled after a long support operation recovered copper-cable transport. The retained baseline has the layout acknowledgement and recovered-service record. Its exact installed count at the stall is unknown. Revision `34d525f7` adds scoped installed belt transport to the existing high-water count. Seven focused checks and the fast gate passed, with 2,215 passed and two skipped in the latter. Controller A owns the matched four-seed freeze and admission after baseline closeout. [Replay](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/science-c6/installed-transport-candidate-replay.json) · [Treatment spec](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/science-c6/candidate-spec-reviewed.json)

## 2026-12-03 00:59 IST — close the recovered C0 comparison

Round 01 ended with seven stalls and one tick-window exit. All eight jobs and their reservations cleared. The matched results support cable power recovery and stone starter ownership in exposed seeds. Both treatments had fewer strict C2 holds than their controls and neither passed the default adoption gate. The successor workers are reconstructing the observed material blockers before proposing new freezes. [Matched reports and lifecycle](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 01:25 IST — close the C6 transport comparison

All four baselines and four treatments stalled, cleared their native resources and had zero research progress through the matched cutoffs. One treatment verified a red-science outlet. Two source readback faults occurred only in treatment. The matched belt acknowledgement and later service recovery leave the target reset effect unproven. Keep the candidate diagnostic. No lifecycle action is pending for the completed cohort. [Terminal report](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/science-c6/terminal.md)

## 2026-12-03 01:40 IST — verify two read-only diagnostics for Miniship

All four stone output diagnostic jobs started with the reviewed probe flag and original starter inventory. The C6 copper receipt passed 20 emitted-Lua equivalence cases, 42 focused tests and the fast gate with 2,216 passes and two skips. Its lifecycle action is a fresh four-seed disposable measurement using the same pinned launcher, checkpoint and migration. [Stone launch receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-03/owned-output-native-measurement/controller.json) · [Copper review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-04/c6-copper-native-probe-receipt/pre-admission.md)

## 2026-12-03 02:32 IST — approve stone backpressure for a matched trial

Round 05 stone output candidate `c2f220fa` defers an expansion only after fresh proof that the exact owned, powered outlet is saturated. The paired replay produced zero submissions in two saturated attempts and restored the ordinary plan with synthetic room and measured craft. Focused tests passed 122, and the fast gate passed 2,216 with two skips. Controller A admission awaits the four terminal Round 03 controls and their cleanup. [Main review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-05/owned-stone-output-backpressure/main-review.json)

## 2026-12-03 02:42 IST — close the native stone-output diagnostic

All four Round 03 worlds stalled and cleaned up. Three seeds showed a full exact provider, and 204109 repeated its canonical mine-only plan and failure within the matched window. None of the 24 scoped room probes observed capacity. Controller A froze `c2f220fa` with the same inputs, four exact controls and a 05:10 IST cutoff. Native start receipts are pending. [Round 03 terminal report](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-03/owned-output-native-measurement/terminal.md) · [Round 05 freeze](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-r05-owned-stone-output-backpressure-4-20261203/freeze.json)

## 2026-12-03 02:45 IST — verify Round 05 stone backpressure starts

All four `c2f220fa` treatments started with the matched Round 03 save, mods and policy. Each verified 50 construction robots, 50 logistic robots, zero grants and the diagnostic flag. The frozen cutoff is 05:10 IST. The next worker observation is due at 03:10 IST. Native behavior and default adoption remain pending matched evidence. [Controller receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-05/owned-stone-output-backpressure/controller.json) · [Startup observations](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-05/owned-stone-output-backpressure/treatment-launch.json)

## 2026-12-03 02:51 IST — close C6 copper probes and start structural replay

Round 04 closed with three stalls and one tick-window exit. Both arms recorded 0 research units per game minute and 0 completed levels over four matched windows. Working lab samples were 0/4,578 control and 0/4,800 diagnostic. All four jobs cleaned up and an unrelated process reused one released port. Round 05 continues under its existing cutoff. The December 1 ledger confirms strict final C3 at 8/10 control and 0/10 starter-drain, with C6 at 4/10 and 1/10. Round 07 is replaying a bounded provider-release path on the exact starter-ownership parent. Policy backoff and incremental lab feeding are queued as separate factors. [C6 closeout](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-04/c6-copper-native-probe-receipt/main-closeout-receipt.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 02:57 IST — hold iron corridor changes and replay policy backoff

Round 06 replayed 172/172 C6 iron expansion refusals on `a180d5c8`. The two existing power poles block the 18-furnace plan and the established lab row also blocks the 24-furnace plan. No funded, service-preserving alternate qualified. All four planned treatments are held. Round 08 will measure whether the existing unchanged terminal-extension filter frees decisions for actionable alternatives. Round 05 continues under its frozen cutoff. [Round 06 report](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-06/c6-existing-iron-corridor-obstruction/terminal.md) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 02:58 IST — hold stocked-provider release and replay incremental lab feeding

Round 07 reproduced six empty-gate waits on `358e0aa6`. Matched Dec 1 strict C3 was 7/10 control and 0/10 starter-drain. The retained runs lack exact provider identity, destination headroom and replacement continuity at dispatch, so four treatments are held. Round 09 will replay a funded physical feed for one verified owned science output before all four outlets exist. Track pack arrival, later attachment and actual consumption separately. Round 08 policy replay and Round 05 native observations continue. [Round 07 hold](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-07/c0-bounded-starter-provider-release/receipt.json) · [C6 terminal report](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-04/c6-copper-native-probe-receipt/terminal.md) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 03:06 IST — stage the longer C0 scale-up control

The current C0 shared-line preset omits four scale-up settings. The deterministic runner resolves the same effective operations catalog as the earlier preset. Round 10 is composing the four settings in a separate variant and Controller A has the 720,000-tick shared-control spec. Round 05 retains its freeze. Round 09 remains held because the replay lacks a funded owned receiver and verified later attachment. Wall-only operation and bounded recovery are planned as separate changes. [Configuration review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-10/c0-restored-scale-variant/config-review.json) · [Runner design](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/progress-gated-runner.md) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 03:08 IST — hold terminal backoff and begin wall-bounded runner work

Round 08 replay changed 616 of 800 matched menus. All 62 reopenings followed generic progress and the six immediately retried iron expansions hit the same geometry. Four treatments are held. Round 11 is implementing an opt-in, finite wall-bounded path through scheduling and checkpoint recovery. Round 10 has four control jobs staged, awaiting Round 05 physical cleanup. Its composed candidate will preserve the control catalog omission because explicitly pinning the operations catalog also changes the guided sampler preferences. [Policy hold](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-08/terminal-extension-policy-backoff/receipt.json) · [Control stage](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-10/c0-restored-scale-variant/controller-control.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 03:12 IST — commit the restored C0 scale-up preset

Revision `a2754586` adds one variant file to `22fb8ce6`. The normal mixed runner fixture reproduced catalog, guided sampler, menu, probability and selection across arms, with the four deterministic flags toggled in the new preset. Focused checks passed 106 and the fast gate passed 2,215 with two skips. Controller A has the four 720,000-tick controls staged behind Round 05. Native treatment waits for matched control cleanup. [Main review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-10/c0-restored-scale-variant/main-review.json) · [Control stage](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-10/c0-restored-scale-variant/controller-control.json)

## 2026-12-03 03:24 IST — commit wall-only runtime support and start the recovery replay

Revision `815975bb` supports explicit null ticks with a finite wall allowance and campaign deadline. Both entry fixtures reached +1,200,000 ticks and the capped signatures were unchanged at +720,000. Focused tests passed 232 and fast passed 2,215 with two skips. Four native treatments remain held pending cap exposure. Round 12 independently replays scoped diagnosis and a bounded legal recovery at the inactivity guard. Round 05 still has two live worlds, and the staged Round 10 controls await their cleanup. [Wall-only review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-11/wall-bounded-no-tick-cap/main-review.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 03:31 IST — close the stall-recovery replay and trace a paid steel path

Round 12 reproduced the chest cycle and paired all 172 C6 corridor refusals with zero-submission invocations. The successful copper belt recovery filled its owner from 19 to 109 reserved belts. The evidence leaves exact guard-time local funding and delivery unknown. Four treatments are held. Round 13 is testing a funded early steel path that avoids a new passive provider and preserves actual downstream service. [Round 12 receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-12/bounded-stall-recovery/receipt.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 03:38 IST — hold the early chest path and replay mall slot reuse

Round 13 found no funded single outlet change that preserves iron publication, pays the compact steel bill and serves the oil ladder. Its four treatments remain held. Round 14 is replaying reversible use of one eligible owned bootstrap slot for a bill-blocking batch while preserving prior service. Round 05 still has two live worlds and Round 10 remains queued behind their cleanup. [Early steel hold](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-13/early-steel-container-path/main-hold-receipt.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 03:50 IST — close Round 05 and verify the longer C0 control starts

All four Round 05 worlds stalled and cleaned up. Both matched arms recorded zero research units and working labs and zero completed levels. Strict C2 held in 3/4 controls and 2/4 treatments. The 204110 guard allowed an expansion outside its matched cut. Adoption remains held. All four new 720,000-tick C0 controls started with 50/50 bots and zero grants. Separate workers continue mall slot reuse and dedicated pack scheduling. [Round 05 closeout](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-05/owned-stone-output-backpressure/main-closeout-receipt.json) · [Longer control ledger](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments/laya-miniship-c0-r10-shared-scale-control-720k-4-20261203/job-status.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 03:53 IST — close mall reuse replay and trace shared-row growth

Round 14 replay authorized the retained refinery bills with paid three-inserter and five-circuit then ten-inserter projections. Native donor delivery before restoration remains unverified. Four treatments are held. Round 16 is isolating additional funded capacity after an already working shared row, with new paired admission only after exact C0 controls close. [Mall reuse hold](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-14/bootstrap-mall-slot-reuse/main-hold-receipt.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 03:57 IST — hold alternate pack scheduling and trace native copper reuse

Round 15 reproduced 1,183 exact menus and choices. Green’s small first packet passes 13 earlier stock screens, while the paid chain to its first native pack had 799 belts and other hardware. An earlier independent complete chain is unproved and no new worlds started. Round 17 is replaying use of an existing verified copper outlet for the first red pack without reducing existing service. The longer C0 controls and shared-row growth replay continue. [Round 15 hold](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-15/dedicated-science-blocked-pack-alternative/main-hold-receipt.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 03:59 IST — hold row growth and replay the first funded consumer slice

Round 16 found five registered shared rows across 27 retained histories. No row had verified spare input and a connected consumer constrained by producer capacity. The held circuit consumer first lacked construction materials. Round 18 is testing a fully funded smaller first circuit row with the same verified cable tap. The long controls are running and the C6 copper reuse replay continues. [Growth hold](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-16/funded-shared-line-growth/main-hold-receipt.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 04:08 IST — review copper and circuit holds and start two upstream replays

Both C6 copper tap exits crossed protected district tiles. The smaller C0 circuit row still owed an AM2, five bulk inserters and one provider at both retained attempts, and its ordinary recovery rejected the bulk layout. Both replays held all four treatments. Two successors are replaying the inherited drill holds that blocked the first C6 science source in all four histories and the compact steel fallback that refused in two active C0 controls. Round 10 has four active controls and zero research units or completions. Its only installed lab time so far is 33,710 lab-ticks on 204110 with zero working lab-ticks. [Copper hold](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-17/c6-copper-feedstock-reuse/hold.json) · [Consumer hold](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-18/first-funded-shared-consumer-slice/terminal.md) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 04:19 IST — close drill and steel site replays and trace two funded paths

Round 19 traced the carried drills to separate growth obligations. Round 20 found that its strongest paid stock projection lacked a verified protected steel site. Both held four treatments. Round 21 is replaying the planned roboport footprint at the repeated stone coverage wait. Round 22 is tracing publication for the compact steel seed when only its provider is missing and plastic holds the sole transferable chest. Two Round 10 controls have stalled and cleaned up. The remaining two continue. The controls recorded zero research units, zero sustained rungs and zero completed levels by 04:19 IST, with zero working lab-ticks out of 725,715 installed. [Drill hold](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-19/c6-first-source-reservation/hold.json) · [Steel site hold](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-20/c0-compact-steel-siting/terminal.md) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 04:27 IST — hold inherited steel outlet and replay first lab manufacture

The exact 204103 replay reproduced 18 provider-only steel refusals. The iron pioneer chest still serves iron on two faces. The retained evidence leaves spare capacity, a powered approach and oil requester delivery unverified. Round 22 held all four treatments. Round 23 is replaying ordinary manufacture of the first owned lab from the pinned C6 opening, where the one-lab ingredient bill fits surveyed unreserved stock. The maker, delivery and receiver still need proof. Round 21 has an offline treatment replay in review. [Steel outlet hold](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-22/c0-pre-ac-steel-outlet/receipt.json) · [Lab supply evidence](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-23/c6-first-lab-hardware-supply/main-leverage.json)

## 2026-12-03 04:31 IST — reproduce planned roboport power and hold native admission

Main reproduced the baseline wait and the Round 21 fixture's paid pole, port and 97-placement refinery. The patch applies to the exact parent. Its selected coverage port occupies 16 tiles of retained stone growth claims, and the retained pole site survey is incomplete. Four treatments are held and the patch remains available for review. Round 24 tests routing the coverage port outside those claims. Round 23 continues the first-lab hardware replay. Two Round 10 controls still run and two have cleaned up. [Round 21 receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-21/c0-planned-roboport-power-footprint/terminal-receipt.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 04:39 IST — hold first lab manufacture and replay finite circuit handoffs

Round 23 reproduced 1,183 C6 menus. The inherited requester-fed plan retains the first lab allocation, and the new receiver still lacks long-handed inserters and verified chemical science. Four treatments are held. Round 25 is tracing 19 observed advanced-circuit handoffs in two exact C0 controls to determine whether the finite recipe can be paid and delivered independently of the missing standing rung. Round 24 continues the protected coverage replay. [Lab hold](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-23/c6-first-lab-hardware-supply/hold.json) · [Handoff evidence](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-25/c0-finite-ac-chemical-handoff/main-leverage.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 04:43 IST — replay protected coverage and trace standing circuit demand

Main reproduced the Round 24 siting-only replay on the exact parent. One pole and one port cleared the retained claims and preceded the 97-placement refinery. Paid fixture dispatch advanced once per packet. Four treatments are held pending native powered coverage and logistics proof. Round 25 separated three actual loan restores from 16 zero-submission AC proposals. Round 26 is testing a scoped standing gate for the installed consumer's bill. Three Round 10 controls have stalled and cleaned up. Seed 204105 continues. [Protected siting report](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-24/c0-protected-powered-roboport-site/terminal-report.md) · [Standing circuit evidence](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-26/c0-ac-gate-consumer-demand/main-leverage.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 04:49 IST — close exact C0 controls and hand off restored preset treatment

All four Round 10 controls stalled and completed physical cleanup. Strict C2 held in two and strict C6a held in one. All had zero research units, qualifying sustained-rate windows, and completed levels. Working utilization was 0 of 2,744,025 installed lab-ticks. Controller A froze and started all four treatments on the restored four-setting preset. Each verified 50/50 starting bots and zero grants against the exact controls. The comparison preparation preserves the reviewed hashes on rerun. Round 25 held four treatments after 47 handoffs yielded no verified funded alternate. Round 27 is replaying native coverage verification for the paid stone refinery, while Round 26 traces standing circuit demand. [Control closeout](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-10/c0-restored-scale-variant/control-closeout-receipt.json) · [Treatment specification](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-10/c0-restored-scale-variant/treatment.proposed.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 04:52 IST — hold standalone advanced-circuit gate and replay scoped backoff

Round 26 reproduced 1,157 decisions. Raising the advanced-circuit gate on the installed module bill still lacked electronic circuits and confirmed delivery. The existing raise also kept its higher floor after the finite bill ended. All four treatments are held. Round 28 is replaying C6 terminal extension retries with an exact scope for the obstruction while Round 27 checks native coverage service. All four Round 10 treatments remained active at the first progress sample. [Gate hold](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-26/c0-ac-gate-consumer-demand/terminal-report.md) · [Treatment snapshot](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-10/c0-restored-scale-variant/main-treatment-progress-0452.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 05:05 IST — approve two matched C0 treatments

The experiment branches carry protected stone coverage at `ce06b917` and storage-backed starter recovery at `c75599d3`. Both passed the focused and fast gates and use the same four closed Round 10 controls. Controller A has both proposals for admission after active Round 10, with starter recovery first if capacity allows one cohort. Native coverage and delivery are trial measurements. The Opus 5.5 high, normal-mode worker is preparing the C6 blocker-backoff preset. Controller A is preparing its shared 720,000-tick control and checking the wall-only launcher. Default adoption awaits matched evidence. [Stone coverage review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-27/c0-owned-coverage-service-proof/main-admission-review.json) · [Starter release review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-29/revert-starter-drain/main-admission-review.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 05:14 IST — commit C6 blocker backoff for a matched trial

Round 30 is committed at `1cfd6786` on the exact C6 parent. Main verified 53 focused passes and the worker fast result of 2,216 passes with two skips. Controller A has the reviewed four-seed treatment and the exact shared C6 control dependency. The test measures the filter and its scoped preference as one preset. Opus workers continue incremental lab feeding and independent pack scheduling. Round 10 still has four active treatments, with 0 of 997,665 installed lab-ticks working, zero research units, no qualifying sustained rate and zero completed levels. [Admission review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-30/c6-blocker-backoff-policy/main-admission-review.json) · [Matched sample](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-10/c0-restored-scale-variant/main-matched-progress-0514.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 05:29 IST — approve two independent C6 treatments

Round 31 pack publication `585dd6ce` and Round 32 pack scheduling `8db05f9c` are committed on separate exact-parent branches and sent to Controller A. The publication review tightened tap ownership and service reservations, reran the gates and reproduced the paid dispatch fixture byte for byte. Scheduling keeps the normal build guards and tests what happens when purple takes the active pack slot after a gear refusal. Both treatments wait for the shared C6 control. Round 33 is implementing one bounded C0 stall intervention against the closed Round 10 controls. [Publication review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-31/c6-incremental-paid-lab-feed/main-admission-review.json) · [Scheduling review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-32/c6-stalled-pack-menu/main-admission-review.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 05:44 IST — verify a Round 10 C6 pass and approve guard backoff

Round 10 seed 204110 reached strict C6 at tick 563,533 and held it through the latest sample in the matched window. Seeds 204105 and 204110 continue. The treatment has zero research units or levels completed. Round 33 is committed at `61f047fb`. Main tied the guard preference to the actual zero-submission receipt and exact operation parameters, replayed 23 changed choices, and passed the focused and fast gates. Controller A has the reviewed four-seed proposal. Round 34 is auditing paired mall commissioning at the separate C2 regression. [Round 10 sample](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-10/c0-restored-scale-variant/main-matched-progress-0541.json) · [Guard review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-33/c0-scoped-stall-intervention/main-admission-review.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 05:57 IST — approve owned paired requester resume

Round 34 is committed at `5c742c21`. Both archived seed-204106 resume checks pass when exact later sibling layout acknowledgements explain the added group. Unexplained changes still wait. The four exact Round 10 controls showed no such wait, and the historical C2 losses involved iron starter retirement. Controller A has the four-seed proposal. Round 10 seed 204110 held strict C6 in the matched window and later produced 175 red and 99 green packs in its own continuation. The matched arms still recorded zero research. [Round 34 review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-34/c0-paired-mall-yield/main-admission-review.json) · [Round 10 continuation](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-10/c0-restored-scale-variant/main-treatment-continuation-0556.json)

## 2026-12-03 06:02 IST — reconcile the frozen queue and replace two workers

Round 34 is frozen at `5c742c21`, with four queued worlds. Its release follows Round 10 terminal cleanup. The shared C6 control also waits behind Round 10, and the three C6 treatments wait behind that shared control. The 06:00 Round 10 comparison has strict C6 in 1/4 treatments and 0/4 controls, with strict C3 and C7 at 0/4 in both arms. The treatments recorded 0 of 3,616,885 installed lab-ticks working. The controls recorded 0 of 2,721,510. Both arms have zero research units, no qualifying sustained rate, and zero levels completed. Two treatments are still running.

Opus 5.5 hit its rate limit on the paid sulfur (Round 35) and smaller iron growth footprint (Round 36) worktrees. GPT‑6.2 Sol High replacements have both tracks. Opus reported a 10:00 IST reset. Controller A retains the 13:47 IST latest full-budget start and 15:50 IST hard cutoff. [Matched observation](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-10/c0-restored-scale-variant/treatment-progress-0600.json) · [Ledger review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-ledger-review-0600.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 06:12 IST — close smaller iron tier and test a pole-preserving cutover

Round 36 held all four C6 treatments. Main reproduced all 172 retained refusals. The ordinary six-to-twelve-furnace layout avoids the poles that block the larger tier, but its cutover removes a district-owned medium pole on a generating grid. The saved iron reservation covers the refinery-only bill when credited to the exact owner at reload. Later affordability remains unknown. Round 37 tests a paid cutover that keeps the installed pole in service. [Round 36 terminal report](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-36/c6-smaller-iron-growth/terminal.md) · [Main replay](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-36/c6-smaller-iron-growth/main-replay.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 06:18 IST — approve verified petroleum for deferred sulfur

Round 35 is committed as `d93c1604` on the restored-scale `a2754586` parent. The candidate verifies charged petroleum from the exact powered refinery outlet before deferred sulfur construction. The retained d575 bill still refused one missing chemical plant and eight underground pipes. The parent later paid for all 294 placements and showed four sulfur in provider stock. Earlier dispatch is a native trial question. Main independently passed 31 focused tests and the fast gate with 2,215 passes and two skips. Controller A has the four-seed proposal behind the exact Round 10 terminal cleanup. [Admission review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-35/c0-paid-sulfur-after-c6/main-admission-review.json) · [Reviewed spec](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-35/c0-paid-sulfur-after-c6/treatment.reviewed.json)

## 2026-12-03 06:23 IST — verify sulfur freeze and record first chemical packs

Round 35 is frozen at `d93c1604` with four queued worlds. The freeze matches the exact Round 10 restored-scale control, whose two remaining worlds continue. Seed 204110 produced 418 red, 468 green, and two chemical packs after its matched cutoff. Seed 204105 produced 125 red and 167 green packs after its cutoff. Consumption and research remain zero. Matched strict C6 is 1/4 treatments and 0/4 controls. Round 38 investigates four paid production-science requests that could not allocate a compact mall cell. Round 37 continues on the separate C6 iron cutover. [Matched observation](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-10/c0-restored-scale-variant/main-matched-progress-0622.json) · [Continuation](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-10/c0-restored-scale-variant/main-treatment-continuation-0622.json) · [Sulfur freeze](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-35/c0-paid-sulfur-after-c6/controller.json) · [Loop state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/state.json)

## 2026-12-03 06:38 IST — close Round 10 and approve funded purple allocation

All four Round 10 treatments closed and cleaned up. Two stalled and two reached their native tick limit. At the earlier paired ticks, strict C6 was 1/4 treatments and 0/4 controls. Both arms earned zero research units, no qualifying sustained rate, and zero completed levels. Working lab time was 0 of 3,616,885 installed ticks in treatment and 0 of 2,721,510 in control. In its own continuation, seed 204105 made 15 production science packs and seed 204110 made two chemical packs. Neither seed consumed packs. The default adoption gate remains held. The restored-scale runs are the exact parent controls for Round 35 and Round 38. [Terminal review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-10/c0-restored-scale-variant/main-terminal-review.json) · [Treatment continuation](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-10/c0-restored-scale-variant/main-terminal-continuation.json)

Round 38 is committed at `cb3504bc` and sent to Controller A. In the retained decision, red science used the funded purple project’s exact half. The replay preserves that claim and confirms the ordinary build bill. The separate electric-furnace wait remains measurable in the trial. Round 33, 34 and 35 have native admissions and an observer. The shared C6 control has also started. [Round 38 review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-38/c0-purple-mall-allocation/main-admission-review.json) · [Cohort ledgers](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-ledger-review-0635.json)

## 2026-12-03 06:41 IST — approve the funded pole-preserving cutover

Round 37 is committed at `3e53ab04` and submitted to Controller A behind the shared C6 control. Main verified 65 retained pole-only triggers across the four seeds, reproduced the opening payment replay and corrected acknowledgement recovery before the superseded belts are validated. A changed pole unit blocks ownership commit. The focused suite passed 38 tests and the fast gate passed 2,216 with two skips. Native ore service, site, payment and power are checked at dispatch. The Round 33–35 observer verified all nine started C0 worlds had 50/50 bots and zero grants. Its next read-only wake is 06:52 IST. [Round 37 admission review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-37/c6-pole-preserving-iron-cutover/main-admission-review.json) · [Observer wakes](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-35/c0-paid-sulfur-after-c6/native-observer-wakes.json)

## 2026-12-03 06:43 IST — verify Round 37 and 38 freezes and C6 reloads

Round 37 is frozen at `3e53ab04` and its four slots wait for the shared C6 control to finish and clean up. Round 38 is frozen at `cb3504bc` and all four slots are queued for capacity using the closed restored-scale control. Three shared C6 worlds verified the original tick-528350 save, identity-v1 migration from 70 source to 72 runtime mod files, 21/50 bots, and zero grants. Seed 101031 is queued. The early C0 observation across rounds 33–35 recorded nine native starts with the original 50/50 kits and zero grants. [Frozen and live ledgers](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-ledger-review-0643.json) · [C6 reload observations](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-shared-c6-control-0642.json)

## 2026-12-03 06:58 IST — approve guarded pipe transfer and attach Round 38 observer

Round 39 is committed at `3506fd95` and submitted for a four-seed trial against the closed restored-scale control. The native furnace slot was converted to standing pipe. The existing guard lets a fresh promotion record exact identity evidence before releasing the old furnace reservation. Main reproduced the replay and passed 33 focused tests. Round 38 has started two worlds, with a read-only observer assigned to all four slots. All four shared C6 controls are running and have recorded zero research units per game minute, no qualifying sustained rate, zero new levels and 0 working out of 4,320 installed lab observations. These are unpaired samples. [Round 39 review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-39/c0-installed-furnace-dispatch-readback/main-admission-review.json) · [Live C6 sample](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-shared-c6-live-0658.json) · [Live ledgers](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-ledger-review-0658.json)

## 2026-12-03 07:11 IST — verify stone provider intake and the first C6 control stop

Round 27 seed 204105 showed a lower bound of 1,263 stone bricks reaching the exact owned provider over two contiguous matched windows. Two of six furnaces had aligned same-unit counters, and no downstream consumer receipt is verified. Shared C6 seed 101810 stalled at tick 771745 and cleaned up. The other three controls continue. Across their observed intervals, the four C6 controls recorded zero research units per game minute, no qualifying sustained window, zero new levels and 0 working of 5,613,960 estimated installed lab-ticks. Round 33's first two treatments stalled after exposing the guard preference. Its remaining two remain queued. [Stone provider observation](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-27/c0-owned-coverage-service-proof/main-matched-provider-readback-0710.json) · [C6 control observations](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-shared-c6-live-0710.json) · [Live ledgers](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-ledger-review-0710.json)

## 2026-12-03 07:23 IST — verify early C3 gains and the second C6 control stop

Round 29 holds strict C3 in three of four treatments at the latest paired samples, compared with zero controls. Seed 204103 is the first terminal pair and retained the gain. The other three pairs are provisional. The native traces show stocked stone providers marked alongside remaining starter machinery, then verified absent. The treatment recorded 0 working of 2,750,269 installed lab-ticks, no qualifying sustained rate, and zero new levels. Round 27 seed 204105 now has a 2,410-brick lower bound at its owned provider across three non-overlapping matched intervals. The aligned furnace census remains partial and the downstream consumer is unverified. C6 seed 101031 stalled at tick 705354 and cleaned up. The other two live controls continue. There is no sampled research gain, working lab time, or new level across the shared controls. [Round 29 comparison](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-29/revert-starter-drain/main-paired-observation-0722.json) · [Stone provider windows](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-27/c0-owned-coverage-service-proof/main-matched-provider-readback-0722.json) · [C6 control samples](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-shared-c6-live-0722.json)

## 2026-12-03 07:39 IST — Round 34 closed with no matched resume exposure

The four disposable treatments at `5c742c21` all stalled and cleaned up. Integration is held because the sibling requester update did not occur at a matched resume. Neither arm recorded a qualifying sustained research rate, working lab time or a completed level. Controller A verified zero reservations and zero surviving cohort processes or listeners. [Terminal native comparison](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-34/c0-paired-mall-yield/native-terminal.md) · [Ledger review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-ledger-review-0739.json) · [Round 34 closeout receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-34/c0-paired-mall-yield/closeout-receipt.json)

## 2026-12-03 07:48 IST — shared C6 control closed

All four exact C6 controls stalled and cleaned up on the pinned original save and identity-v1 mods. All recorded 0 observed research units per game minute, no sustained window, zero levels, and 0 of 8,666,154 estimated installed lab-ticks working. Controller A owns the terminal pairing receipt. [Native results](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/main-shared-c6-terminal-0748.json)

## 2026-12-03 07:50 IST — approve Round 40 for a matched disposable trial

Round 40 is committed at `fce7d301` on `22fb8ce6`. The guard defers a paid compact steel plan that overlaps pending iron teardown until native release. Main reproduced both retained replays byte for byte and passed 48 focused tests. The worker passed 138 focused tests and 2,215 fast tests with two skips. Three historical paid conflicts reproduced. The exact current controls had one footprint overlap and zero exact-centre conflicts, so the trial will measure potential steel delay as well as teardown protection. Controller A has the four-seed specification using the closed Round 10 control and the existing 15:50 IST cutoff. [Admission review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-40/c0-pending-starter-teardown-footprint/main-admission-review.json)

## 2026-12-03 07:56 IST — review the four terminal Round 27 pairs

All four protected stone coverage treatments stalled and cleaned up. Powered dispatch and complete installation were verified in three matched pairs and all four complete runs. Two matched seeds showed provider inflow. Seed 204105 received at least 4,294 bricks in partial-census windows. Seed 204110 received at least 2,967 bricks in complete six-furnace windows and 1,400 in a separate partial window. Downstream consumer receipt remains unverified. One control held strict C6a at its matched cutoff and no treatment held it. Integration is held. Both arms recorded zero research units, qualifying sustained windows and completed levels, with 0 of 2,658,305 control and 0 of 3,327,801 treatment installed lab-ticks working. [Round 27 terminal review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-27/c0-owned-coverage-service-proof/main-terminal-review-0755.json) · [Controller cleanup receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-27/c0-owned-coverage-service-proof/closeout-receipt.json)

## 2026-12-03 08:12 IST — integrate the Round 29 starter recovery locally

All four Round 29 treatments stalled and cleaned up. The integration branch fast-forwarded to `c75599d3` on the exact tested parent. Three matched seeds held strict C3 after stocked providers were ordered with their starter machinery and later verified absent. No paired control held C3. Matched C2 improved from 2/4 to 3/4, C6a held at 1/4, and C6 remained 0/4 on both arms. Seed 204109 first commissioned 10,629 ticks later and missed the control's brief C1 hold. Its strict C3 and C6 came after the paired cutoff. Neither arm recorded a sustained research rate or completed a level. Working lab-ticks were 0 of 2,744,025 in control and 0 of 3,235,587 in treatment. All 19 focused integration tests passed. The existing default adoption gate remains held. Controller A owns scoped closeout and the existing Round 11 release. [Integration review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-29/revert-starter-drain/main-terminal-integration-review.json) · [Terminal pairs](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-29/revert-starter-drain/main-terminal-matched-0810.json)

## 2026-12-03 08:14 IST — approve the C6 paired-mall resume trial

Round 42 is committed at `70144700` on the exact shared C6 control parent. Acknowledged sibling setup added the engine-unit group on the same requester at seed 101030 decision 136. The reviewed guard reaches ordinary bring-up and still refuses the known 14-pole funding shortfall with zero submissions. Malformed recorded groups remain held. Both native replays reproduced, and Main passed 23 focused tests and 2,216 fast tests with two skips. Controller A has the four-seed spec, original save and mod pins, and the 15:50 IST cutoff. Native commissioning and delivery remain to be measured. [Round 42 admission review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-42/c6-advanced-circuit-sibling-resume/main-admission-review.json)

## 2026-12-03 09:02 IST — integrate the paid iron cutover locally

All four Round 37 treatments kept the same 10 MW generating pole through a paid cutover. Their six added furnaces produced 6,595–14,978 crafts per seed in the measured matched windows, at 143.9–201.6 crafts per game minute. All four jobs cleaned up. Both arms recorded zero research units, zero qualifying sustained windows and zero levels completed. Working lab-ticks were 0 of 6,149,502 in control and 0 of 6,130,020 in treatment. The local opt-in integration at `aa78f009` passed 32 focused tests and 2,215 fast tests with two skips. The default adoption gate is held. A fresh disposable freeze is required for a trial on the integration branch. [Terminal integration review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-37/c6-pole-preserving-iron-cutover/main-terminal-review.json) · [Scoped cleanup](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-37/c6-pole-preserving-iron-cutover/closeout-receipt.json)

## 2026-12-03 10:15 IST — retain the Round 45 finite module consumer as an opt-in variant

All four Round 45 treatments stalled and cleaned. The local opt-in variant at `aa84a154` retains the exact tested setting on the shared-lines variant. Paid one-module crafts with restored lender recipes produced strict C6 in 2/4 matched treatments versus 0/4 controls. Matched C2 fell from 4/4 to 3/4, with seed 204109 stopping one drill short at compact-steel preflight. Its control earned strict C6 in continuation. Seed 204105 produced 56 green packs and had 12 in labs at terminal. Both arms observed 0 RU per game minute, zero qualifying sustained windows and zero levels. Working lab-ticks were 0 of 4,577,051 in control and 0 of 3,462,282 in treatment. The fast gate passed 2,215 tests with 2 skips. Default adoption remains held. [Integration review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-45/c0-r29-finite-ac-consumer/main-terminal-integration-review.json) · [Exact terminal control](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-45/c0-r29-finite-ac-consumer/terminal-control-binding.json)

## 2026-12-03 12:04 IST — start the sole loan supplier comparison

Round 52 started all four disposable C6 jobs on exact R50 controls. The retained replay preserves the gear cell for the requester network, and the treatment will measure delivery and assembler output. Round 49 closed with an extra matched strict C6 hold, no iron expansion or research progress and new faults. Its integration is held. Controller A owns Round 52 cleanup by 15:50 IST. [Admission, progress and lifecycle](docs/rl/Laya_Current_Handoff.md)

## 2026-12-03 12:21 IST — approve the Round 53 material reservation trial

Round 53 clears the requester-chest shortage from two retained lab decisions by releasing unfunded mall partial holds. Focused and fast gates passed. Controller A has the reviewed four-seed C0 spec against exact Round 49 controls. Lifecycle is a fresh disposable freeze before the full-start limit. [Admission review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-53/c0-waiting-mall-partial-holds/main-admission-review.json)

## 2026-12-03 12:24 IST — verify the four Round 53 starts

All four Round 53 Miniship jobs are running on exact R49 controls with 50/50 robots and zero grants. A read-only observer tracks all four pairs through the 15:50 IST cutoff. [Native opening verification](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-53/c0-waiting-mall-partial-holds/main-native-admission-1223.json)

## 2026-12-03 12:53 IST — close Round 51 and start the cable-capacity investigation

All four Round 51 jobs cleaned. One stone release produced a new strict C3 hold, while matched C2 and C6a coverage fell. Local integration and default adoption are held. Round 54 is checking repeated no-op cable capacity choices on exact R50 evidence. [Terminal review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-51/c0-r47-storage-backed-starter-release/main-terminal-review.json)

## 2026-12-03 13:05 IST — approve the Round 54 cable capacity trial

The Round 54 replay suppresses six native no-op cable offers and preserves two repair selections. Main rechecked 44 focused tests and the fast gate passed. Lifecycle is a fresh disposable freeze by Controller A before 13:47 IST. [Admission review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-54/c6-existing-cable-capacity/main-admission-review.json)

## 2026-12-03 13:20 IST — close Round 53 and start the sulfur stock investigation

All four Round 53 jobs cleaned. The reservation mechanism reduced partial holds and matched C2 improved. Three seeds stalled earlier than their controls and the integration is held. Round 55 is checking the optional sulfur decision. [Round 53 terminal review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-53/c0-waiting-mall-partial-holds/main-terminal-review.json)

## 2026-12-03 13:34 IST — close Round 52 terminal review and approve Round 56

Round 52 ended all four jobs with two matched red-pack deliveries, zero consumption and seven source-verification faults. Integration is held. Controller A has the Round 56 one-setting C0 spec for a disposable freeze before 13:47 IST. [Round 52 review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-52/c6-preserve-sole-logistic-loan-supplier/main-terminal-review.json) · [Round 56 review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-56/c0-terminal-extension-filter/main-admission-review.json)

## 2026-12-03 13:42 IST — verify Round 52 scoped closeout

Round 52 closed with all four jobs stalled, cleaned and unreserved. Main rehashed all five distinct receipt pins and verified that the two reassigned ports belong to Round 54 and Round 56. Integration remains held after two matched red-pack arrivals, zero pack consumption or working lab-ticks, and seven matched source-verification faults. Controller A owns the remaining cohort cleanups. [Round 52 scoped closeout](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-52/c6-preserve-sole-logistic-loan-supplier/closeout-receipt.json)

## 2026-12-03 14:05 IST — close the Round 54 cable-capacity trial

All four Round 54 jobs stalled, cleaned and released admission. The verified filter withheld 205 automatic cable offers while retaining acknowledged repairs. Whole-menu wall time increased and three seeds stalled earlier. Red packs reached labs once in a matched window and once in treatment continuation. The matched arrival was on a seed with zero withholds. Both arms recorded 0 RU per game minute, zero sustained windows and zero completed levels. R54 had 0 working of 6,579,684 installed lab-ticks. Local integration and default adoption are held. A scheduled independent terminal check remains. Round 56 is the remaining active cohort. [Main terminal review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-54/c6-existing-cable-capacity/main-terminal-review.json) · [Scoped closeout](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-54/c6-existing-cable-capacity/closeout-receipt.json)

## 2026-12-03 14:23 IST — archive closed Miniship experiment source

Archived 32 frozen cohort arms in local Git at their exact tested revisions. The history-only merge moved local main to `14c267cc` with the same source tree. Two unattached experiment branches were retired, and 29 remain attached to preserved worktrees. The protected `7152f26c` archive still resolves to its original revision. Round 56 remains active with two cleaned stalls and two active seeds. Lifecycle was limited to local Git history and tags. [Archive receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/source-archive-receipt.json)

## 2026-12-03 14:43 IST — close the Round 56 terminal-extension trial

All four jobs stalled, cleaned up and released their reservations. The frozen variant armed the filter and logged zero withholds in 1,564 decisions. Seed 204109 reached strict C6 in its treatment-only continuation. Both arms had 0 research units per game minute, zero qualifying sustained windows and zero completed levels. Matched working lab-ticks were 0 of 3,276,246 in R49 and 0 of 3,668,618 in R56. Local integration and default adoption are held for lack of live exposure. The exact source is archived and there are no active Miniship cohorts in the session. The independent report and cutoff verification remain scheduled. [Main terminal review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-56/c0-terminal-extension-filter/main-terminal-review.json) · [Scoped closeout](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/round-56/c0-terminal-extension-filter/closeout-receipt.json)

## 2026-12-03 14:58 IST — retire archived temporary review branches

The session has 33 exact cohort-arm archive tags. Twenty clean temporary review worktrees are preserved as detached checkouts at their tested revisions, bringing the total retired branch count to 22. Ten remaining branches belong to provider-managed worktrees and remain attached. Local main still has the original source tree. The final cutoff audit remains scheduled for 15:50 IST. [Branch retirement receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/source-archive-branch-retirement.json)

## 2026-12-03 15:52 IST — close the Miniship major-upgrades session

Final audit verified all 37 session units, zero scoped processes or live reservations, and all eight Round 56 ports free. The recurring review is disabled. The 160 frozen jobs account for 140 completed runs, eight prelaunch failures, eight reboot interruptions and four cancellations. Recorded research was 0 RU per game minute with zero sustained windows, zero working lab-ticks in the matched readbacks, and zero completed levels. Local integration ends at `aa84a154` with three changes. Default adoption remained held, and 33 frozen cohort-arm revisions are archived. The independent paid MP4 continuation and six-machine gear preparation are reported separately. Lifecycle is closed. [Final report](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/closeout-summary.md) · [Audit receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-16h-20261202-231830/final-audit.json)

## 2026-12-05 12:05 IST — start the matched Miniship improvement wave

The 11:45–15:45 IST Miniship window has two four-seed controls at `aa84a154`. The C6 first-slice routing and C0 rung-cell funding treatments each opened four seeds. C6 incremental lab feed opened its fourth seed when B1 seed 204103 stalled before chemical funding and released its slot. All 20 jobs opened. The first complete 12-pair provisional readback measured zero sustained RU per game minute, zero working lab-ticks and zero completed levels. The next starts require live capacity and sufficient time for the frozen budget. Controller A owns all unit lifecycle and cleanup. The next admissions close by 15:10 IST and the independent cutoff is 15:45 IST. [Scope, freezes and readback](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/state.json)

Revision `6db1a277` adds opt-in wall-only budgeting on the feature branch. The two capped runner replays retain identical decision signatures. Existing campaign freezes keep their original launchers and budgets. [Wall-budget receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/wall-bounded-budget/integration-receipt.json)

## 2026-12-05 12:33 IST — open the mall-resumption and furnace-stock cohorts

C6 B2 opened all four Miniship seeds against exact `aa84a154` using the original 21/50 robot checkpoint and zero grants. At the first matched cutoff its commissioning guard had no live reconciliation receipt. C0 B4 also opened all four original 50/50 robot seeds with zero grants. It gives the furnace cap check access to the current growth transaction’s own paid stock. A2 seed 101810 ended with 36 red packs and zero lab offers. Its follow-up stages one verified outlet before growth. The current comparisons have zero pack arrivals, consumption, working lab-ticks, sustained RU per game minute and completed levels. [B2 openings](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/b2-owned-mall-support-reconcile/controller.json) · [B4 review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/b4-c0-furnace-stock-gate/main-admission-review.json) · [A2 follow-up](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/a8-c6-pack-outlet-before-growth/main-review.json)

## 2026-12-05 12:54 IST — open A4 on the exact C6 control

All four A4 jobs opened. Eighteen of 32 Miniship jobs have cleaned, including all four C6 controls. B2 verified sibling-group reconciliation in seed 101030. A1’s provisional paired total is 68 red and 56 green packs made, zero arriving or consumed, 0 of 6,173,970 installed lab-ticks working, 0 sustained RU per game minute and zero levels. Controller A owns A6 admission and the terminal bindings. [Live scope and paired evidence](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/state.json)

## 2026-12-05 12:58 IST — open A6 and bind the closed C6 control

All four A6 jobs opened. All four exact C6 controls closed, with 108 red packs produced and zero arrivals, consumption, research or levels. B1’s four stalls cleaned up without exercising rung-cell funding, so the candidate remains held. Controller A owns the live units and terminal cleanup. [Scope and queue](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/state.json) · [Exact C6 binding](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/controls/c6-aa84-control/terminal-control-binding.json)

## 2026-12-05 13:22 IST — open the next exact-control treatments

The C0 control, A2, B1 and B2 have validated closeouts. A8 and B3 each opened all four seeds against their closed exact controls inside the full stop window. The scoped census counted 27 cleaned and 17 active of 44. B1 is rejected. A2 and B2 remain held for integration. Controller A owns terminal cleanup. [Scope and decisions](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/state.json)

## 2026-12-05 13:34 IST — open A7 and observe a matched lab arrival

A7 opened all four seeds against the closed exact C6 control. The census counted 31 cleaned and 17 active of 48. B4 seed 204105 produced 53 green packs and lab inventory reached 16 before its matched terminal cutoff. Zero were consumed, and the labs recorded zero working ticks, sustained research or completed levels. B4 remains held for terminal and mechanism review. [A7 openings](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/a7-c6-scoped-pack-fallback/controller.json) · [Native evidence](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/main-native-133353.json)

## 2026-12-05 13:49 IST — close A1 and verify A8 lab delivery

A1’s four-seed closeout validated and local integration remains held. A8 seed 101031 verified the first red outlet, submitted the lab lane and showed four red packs in lab inventory. It consumed zero packs and had zero working lab-ticks, sustained research and completed levels. The census counted 35 cleaned and 13 active of 48. The full-budget admissions window is closed. [Session state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/state.json) · [Matched readback](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/main-native-134815.json)

## 2026-12-05 13:59 IST — close A4 and B4

Both closeouts validated. A4 lost C6a on two earlier matched edges and B4 lost it in seed 204103. Local integration remains held for both. The census counted 38 cleaned and 10 active jobs. [Controller reconciliation](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/controller-reconciliation-135743.json) · [Paired evidence](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/main-native-135743.json)

## 2026-12-05 14:06 IST — integrate A6 drill readback locally

`c0eaab33` preserves a valid unbound ore-drill output when its exact drop tile is on the owned belt. All four A6 matches preserved held strict milestones and logged no typed faults. The local integrated revision passed 39 focused tests and the fast gate with 2,215 passes and two skips. Controller A’s frozen jobs continue to their existing deadlines. [Integration and test receipt](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/a6-c6-science-drill-connectivity/main-integration-receipt.json)

## 2026-12-05 14:35 IST — close all 48 Miniship jobs

All 12 cohort receipts validated. The scoped census found no live reservations, campaign processes or listeners. A8 landed locally as `30e463f9` with its default-off A2 prerequisite after doubling matched red-pack production to 72 and delivering four red packs into labs. The integrated change passed 82 focused and 2,215 fast tests with two fast skips. A7 and B3 remain held. Across all 40 matches, pack consumption, working lab-ticks, sustained research and completed levels were zero. No runtime reload is needed. [Closeout summary](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/closeout-summary.md)

## 2026-12-05 15:45 IST — audit Miniship cutoff and disable recurring review

The cutoff census verified all 48 jobs clean, all 12 closeout receipts valid, and zero scoped resources. The recurring review is disabled with no next run. The final native readback matched the original terminal results. No runtime lifecycle action is required. [Final audit](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/final-audit.json) · [SHA-256 checksum](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-1145/final-audit.sha256)

## 2026-12-05 21:50 IST — start the evening Miniship improvement wave

Both exact control units are active and their native openings are being verified. Controller A owns the frozen cohort lifecycle. The first candidates and review wakes are recorded for the 01:50 IST cutoff. [Evening session](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-2150/README.md) · [State and schedules](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-2150/state.json)

## 2026-12-05 23:53 IST — verify six evening closeouts

Six receipts validate and 25 of 28 jobs are clean. C0-2 produced 84 matched green packs on seed 204105, with peak lab inventory of 15, zero consumption and a matched C6a loss. Integration remains held. Controller A owns cleanup for the three live C6-1c jobs. [Paired metrics](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-2150/review-235250.json) · [Reconciliation](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-2150/controller-reconciliation-235250.json)

## 2026-12-06 00:03 IST — verify cable starvation after stock-tap commissioning

Seed 101029 lost matched C6a after the mall converted the live copper-cable slot and starved its advanced-circuit loan. The host guard allows ghost machines in its count under this variant, and the exact count at conversion is unobserved. Twenty-seven of 28 jobs are clean, and C6-1c integration remains held. [Downstream trace](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-2150/c6-next-downstream-trace/trace.md) · [Native pairs](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-2150/main-native-000229.json)

## 2026-12-06 00:05 IST — close all seven evening cohorts

All 28 jobs are clean and all seven receipts validate. All five treatments are held and archived. C6-1c reduced matched occupancy faults from 23 to zero but lost matched C6a and produced zero packs against 42 red on its control. No runtime lifecycle action is needed. The 01:50 IST cutoff audit remains armed. [Closeout summary](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-2150/closeout-summary.md)

## 2026-12-06 01:50 IST — verify the evening cutoff

The recurring review is disabled with no next run. Seven closeouts and all 28 clean exits verified. The cutoff census found zero scoped units, PIDs, cgroups, listeners and reservations. The 20 matched outcomes reproduced and all five treatments remain held. [Final audit](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-2150/final-audit.json) · [Checksum](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261205-2150/final-audit.sha256)

## 2026-12-06 01:56 IST — verify C0-4 and C6-2 openings

All eight seeds and 16 listeners verified under Controller A. C6-2 recorded reservation priority 105 in all four seeds and paid for the first AC placement on 101810. Native matched pack delivery and research are still zero. Both cohorts continue under their frozen budgets. [Evidence](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-0135/README.md)

## 2026-12-06 03:09 IST — close all 12 December 6 jobs

Three receipts validated and three frozen sources are archived. Matched red production reached 21 on C6-1 and 56 on C6-2. No matched arm consumed packs or recorded working labs, sustained RU or completed levels. All three treatments remain held. The 05:35 IST cutoff audit is armed. [Closeout summary](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-0135/closeout-summary.md)

## 2026-12-06 03:45 IST — hold the December 6 midpoint follow-up

Seed 101030's allocator replay funded 59 startup reservations at priority 105. The live pipeline already passed four readiness checks and still hit the 12-chest shortage. Main held the follow-up and verified that all 12 existing jobs remain clean. The 05:35 IST cutoff audit is armed. [Main review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-0135/c6-wave2-stall-trace/main-review.json) · [Cutoff preflight](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-0135/cutoff-preflight-034509.json)

## 2026-12-06 05:37 IST — close the December 6 01:35 Miniship wave

The recurring review is disabled with no next run. Main and Controller A verified all 12 jobs clean, all three closeout receipts valid and all 24 recorded endpoints free. The 12 matched native comparisons reproduced. All treatments remain held and the frozen sources are archived. No runtime action is required. [Final audit](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-0135/final-audit.json) · [Per-seed results](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-0135/matched-seed-results.md)

## 2026-12-06 16:01 IST — open the Miniship composition wave

Controller A published both exact closed C6 bindings. Main verified the four seeds per control, original save and runtime hashes, archive refs, native evidence and prior cutoff. Arm 1 `118ac279` and Arm 2 `0b5e3252` passed their focused and fast gates and have conditional approval for Controller A's scoped admission checks. Arm 3 remains under offline review. The 20:00 IST cutoff wake is armed. [Wave state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/state.json) · [Arm 1 review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/arm1-ac-priority-stock-tap/main-review.json) · [Arm 2 review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/arm2-r30-extension-backoff/main-review.json)

## 2026-12-06 16:07 IST — verify all 12 composition openings

All three cohorts are running. Twelve native openings verified on the original tick-528350 save with 21/50 robots and zero grants. Twenty-four unique scoped listeners verified. Arm 3 `652ac07c` uses exact C6-2 `2267fe77`; its replay restores Blue after Purple's recorded supply wait. Each job's full cap fits with at least 113 minutes left for cleanup. At the opening snapshot all three treatments held strict C6/C6a on four seeds. No working labs or lab arrivals were measured at the provisional matched edges. [Opening verification](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/opening-verification-160756.json) · [Arm 3 review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/arm3-blue-menu-visibility/main-review.json)

## 2026-12-06 16:39 IST — close and hold the R30 extension backoff

Arm 2 completed and cleaned all four jobs. The exact C6-1 comparison shows 169 → 19 choices for extensions already marked blocked, 16 → 56 red packs, and 0 → 4 red packs seen in labs. Both sides recorded zero consumption, working lab-ticks, sustained RU and completed levels. Treatment held C6 in 4/4 and C6a in 3/4. Seed 101030 gained C6a and added two sulfur petroleum-header faults, and 101031 lost C6a. Main held integration and tagged the exact frozen source. [Matched review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/arm2-r30-extension-backoff/main-terminal-review.json) · [Source archive](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/source-archive-receipt.json)

## 2026-12-06 16:50 IST — close and hold the stock-tap AC priority arm

Arm 1 cleaned all four jobs, its closeout validated, and its frozen revision `118ac279` is archived. Strict C6 held in 4/4 and C6a improved from 3/4 to 4/4 by recovering seed 101030. That seed's terminal log shows two pipeline-ready events and zero fully funded permanent AC startup events. Seed 101031 produced 49 matched red packs against 46 and reached four in labs 1,442 ticks earlier. It added one science-source verification fault. Both sides recorded zero consumption, working lab-ticks, sustained RU and completed levels. Seed 101810 stalled 176,146 ticks before its control. Integration is held. One Arm 3 seed remained active. [Matched review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/arm1-ac-priority-stock-tap/main-terminal-review.json) · [Source archive](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/source-archive-receipt.json)

## 2026-12-06 17:29 IST — close all 12 composition jobs

All 12 jobs are clean, all three closeout receipts validate, and all three frozen sources are archived. Arm 3 retained strict C6/C6a on all four seeds and recorded zero red packs against 16 matched on exact C6-2. None of its native menus exposed the proposed supply-wait eligibility rule. All three treatments are held. The 20:00 IST cutoff wake remains armed. [Closeout](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/closeout-summary.md) · [Per-seed results](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/matched-seed-results.md)

## 2026-12-06 18:03 IST — open the fresh R30 composition pair

The fresh Arm 4 control and treatment are running under equal 5,400-second caps and a 19:45 IST gameplay deadline. Main verified eight native openings and 16 scoped listeners. The treatment adds only the R30 backoff to exact Arm 1. The Arm 1 trace found all 39 matched resume waits followed an acknowledged sibling's change to a shared requester. Opus is testing an ownership-preserving Arm 5 fix offline against the retained records. Arm 5 admission is conditional. [Wave 2 state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/state.json) · [Native openings](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/observed-wave2-180330.json)

## 2026-12-06 18:14 IST — verify the Arm 5 native openings

Arm 5's fresh control and treatment verified all eight openings on the original C6 zero-grant save. All 16 Wave 2 jobs were running with 32 unique listening endpoints. The reviewed Arm 5 revision requires the acknowledged requester-configuration and assembler-ghost action types and passed retained replay, 391 focused cases and the fast gate. Both sides hold strict C6/C6a on every seed at the early matched edges. The 19:45 IST gameplay stop and 20:00 IST audit remain in force. [Matched opening readback](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/observed-wave2-181426.json) · [Arm 5 review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/arm5-owned-mall-resume/main-review.json)

## 2026-12-06 19:27 IST — close both Wave 2 pairs

All 28 wave jobs have terminal outcomes and cleaned up. Twenty-seven ended as stalls and Arm 5 seed 101031 hit its wall cap. Arm 4 reduced matched blocked extension choices from 301 to 23 and added one typed fault. Arm 5 produced zero matched science. Beyond its control’s terminal tick, the timed-out seed produced 136 red and 15 green packs and consumed zero. Its matched endpoint was fully observed, and a treatment end poll and whole-run menu mean are unavailable. The guarded sibling acknowledgement was never observed. All five integrations are held. The 20:00 IST audit will refresh the teardown census and confirm the recurring review has no next run. [Wave 2 per-seed results](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/wave2-matched-seed-results.md) · [Pre-cutoff census](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/wave2-terminal-preflight-192714.json) · [Arm 5 closeout](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/arm5-owned-mall-resume/closeout-receipt.json)

## 2026-12-06 20:00 IST — complete the Miniship composition cutoff

The recurring review is disabled and has no next run. All 28 jobs from seven cohorts are clean, including one wall timeout. The cutoff census found zero scoped units, processes, cgroups, listeners and reservations. All seven receipts validated. Across 20 matched comparisons, both sides recorded zero pack consumption, working lab-ticks, sustained research and completed levels. All five treatments are held. The timeout retained its matched window and left one treatment menu mean unavailable. The 19 measured means ranged from 60.3 to 75.1 ms/call. No runtime lifecycle action was needed. [Final audit](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/final-audit.json) · [SHA-256](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/final-audit.sha256) · [Wave 1 per-seed results](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/matched-seed-results.md) · [Wave 2 per-seed results](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-1600/wave2-matched-seed-results.md)

## 2026-12-06 21:10 IST — open the evening Miniship wave

All four fresh `fbe1d13b` control seeds opened from the original tick-528350 save with 21/50 robots and zero grants. The 7,200-second control matches the three planned Opus 5.5 arms. Eight scoped endpoints are listening. The review runs every 15 minutes, and the cutoff audit is armed for 01:05 IST. The three treatments are under offline validation. [Wave state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-2105/state.json) · [Fresh control opening readback](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-2105/observed-211017.json)

## 2026-12-06 21:24 IST — verify all Wave 1 openings

The fresh control and all three 7,200-second treatments verified four native openings each. All 32 scoped endpoints were distinct, and all 12 treatment logs confirmed the declared lever. The gameplay deadline is 00:50 IST, with the 01:05 IST independent cutoff audit armed. Matched treatment results remain provisional while the cohorts run. [Native opening readback](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-2105/observed-212418.json) · [Wave state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-2105/state.json)

## 2026-12-06 22:22 IST — observe Arm 2 Blue after the matched edge

Arm 2 seed 101029 produced 38 blue packs after its control ended at tick 794,006, with four blue observed in labs at tick 929,919. The seed was still running at the tick-950,901 readback. The later observation recorded zero consumption, working lab-ticks and research. This seed chose no steel promotion, so the blue production cannot establish a benefit from that option. [Native snapshot](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-2105/observed-222241.json)

## 2026-12-06 22:32 IST — close the evening Wave 1 cohorts

All 16 Wave 1 jobs ended in stalls and cleaned up. All four receipts and the fresh 7,200-second control binding validated. The cutoff preflight found zero scoped units, processes, cgroups, listeners and reservations across 32 recorded endpoints. Arm 2 produced 292 matched red packs against 168 in control. All three steel promotions on its exposed seed failed to find a site. The Blue-producing seed chose no promotion and produced 56 Blue after the matched edge. All three treatments are archived and held. The recurring review and 01:05 IST cutoff audit remain armed. [Matched seed results](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-2105/wave1-matched-seed-results.md) · [Pre-cutoff census](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-2105/terminal-preflight-223204.json)

## 2026-12-07 00:15 IST — transition to the midnight Miniship wave

The prior evening wave closed with all 16 jobs clean and both schedules disabled. The new wave pins the completed a00bfe88 7,200-second control, with all four strict C6/C6a outcomes. Three Claude Opus 5.5 workers are preparing one-factor options. The 03:15 IST cutoff is armed. [Prior audit](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-4h-20261206-2105/final-audit.json) · [Control binding](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-3h-20261207-0015/controls/a00bfe88-7200s-control/terminal-control-binding.json) · [Wave state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-3h-20261207-0015/state.json)

## 2026-12-07 00:29 IST — verify midnight Wave 1 openings

All 12 treatment jobs started by 00:29:14 IST. Native readback verified tick 528,350, 21/50 robots, zero grants and 24 distinct listening endpoints. The stock recovery, requester hardware and deferred sulfur arms each have a passing focused and fast gate on exact parent `a00bfe88` and use the archived 7,200-second control. Gameplay is capped at 02:55 IST and the hard cutoff is 03:15 IST. [Opening snapshot](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-3h-20261207-0015/observed-opening-wave1.json) · [Wave state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-3h-20261207-0015/state.json)

## 2026-12-07 01:22 IST — close midnight Wave 1

All 12 Wave 1 jobs cleaned up and all three closeout receipts validated. Every arm preserved strict C6/C6a on all four seeds. At matched terminal polls, Arm 1 produced 160 packs against 154 in control, Arm 2 produced 326 against 203, and Arm 3 produced 376 against 216. All three ended with zero pack consumption or completed research. The Wave 1 variants are held under the long-window rule. [Matched native and host snapshot](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-3h-20261207-0015/observed-012232.json) · [Wave state](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-3h-20261207-0015/state.json)

## 2026-12-07 01:28 IST — verify midnight Wave 2 openings

Four stock-recovery treatments and four fresh sulfur-retry controls passed native opening checks. Each job has a 4,200-second cap, and the last start was 01:27:21 IST. The treatment adds the existing intermediate stock recovery factor to exact b20bdfc4. Its opening receipt pins the fresh control freeze. The 03:15 IST cutoff is armed. [Opening evidence](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-3h-20261207-0015/observed-012834.json)

## 2026-12-07 02:45 IST — close midnight Wave 2

Both Wave 2 cohorts cleaned up, and the treatment receipt pins the fresh 4,200-second control binding. Matched stock waits fell from 40 to 5. Matched pack output fell from 196 to 120, and labs consumed zero packs. All four same-seed comparisons held strict C6 and C6a. The last control reached its wall cap and lost C6a in a later sample. Treatment menu means were 61–66 ms. Hold the trial variant under the long-window rule. [Terminal review](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-3h-20261207-0015/wave2-tap-stock-on-sulfur/main-terminal-review.json) · [Native and host snapshot](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-3h-20261207-0015/observed-024553.json)

## 2026-12-07 03:15 IST — complete the midnight Miniship cutoff

The recurring review is disabled and independent scheduler readback showed no next run. All five cohorts cleaned up. The 20 jobs ended with 19 completions and one wall timeout. The cutoff census verified zero scoped units, processes, cgroups, listeners, or reservations. The four trial commits have archive tags. All 16 matched pairs held strict C6 and C6a. Labs consumed zero packs and completed zero research levels. Default adoption remains on hold. [Final audit](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-3h-20261207-0015/final-audit.json) · [Matched seed results](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-3h-20261207-0015/matched-seed-results.md) · [Later observations](/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-orchestration/miniship-major-upgrades-3h-20261207-0015/later-observations.md)

## 2026-12-07 05:10 IST — Lean belt verification pilot

The opt-in Lean checker proves directed reachability and unique belt tiles for accepted single-tier route certificates. It rejected five malformed fixtures, including the reconstructed overwritten underground exit. On disposable Factorio 2.1.24, all three accepted fixtures matched the observed connections and delivered a test item. The Python fast gate passed with 2,218 passes and two skips. Lifecycle action is none. [Pilot and replay commands](verification/belt/README.md)

## 2026-12-07 17:08 IST — upgrade Miniship runtime, defaults, and recipe catalog to Factorio 2.1.26

Staged private Factorio **2.1.26 (build 88119)** runtime and GUI selector from `factorio-space-age-experimental 2.1.26-1` (SHA256 `a4553093...`, preserving `factorio-2.1.25` for rollback) and synchronized the idle deterministic server and GUI mods. Live copied-save validation on `saves/mod_playground.zip` loaded all eight mods cleanly, verified dynamic port binding, and exported 652 player-force recipes with zero recipe, resource, machine, or stack-size drift vs 2.1.25. All 86 focused and live native 2.1.26 engine tests (one known fluid-blocked skip) and the 2,218-pass fast gate (two skips) passed. Changelog review found no new headless Linux RL performance levers beyond the stuck-unit-group pathfinding fix (136867) and zoomed-out GUI decorative FPS fix (137010). Lifecycle: no active Factorio servers or campaign runners required restarts; future cohorts frozen from this branch run on 2.1.26 and must not be pooled with 2.1.25 runs. [Runtime receipt](data/factorio-upgrades/2.1.26/miniship-cohort-runtime.json) · [GUI receipt](data/factorio-upgrades/2.1.26/miniship-gui.json)

## 2026-12-08 04:46 IST — protect dedicated science outlets and screen smelter taps

Compact steel seed siting now honors saved science feedstock aprons, and dedicated rows try narrower surveys when wider sites fail validation. Shared taps check downstream smelter placement and power before dispatch. Offline replay reproduced the blocked outlet at (28, 4) and verified the corrected route. Focused tests passed 218 of 218, the fast gate passed 2,218 with two skips, and Lua syntax passed. Lifecycle requires a fresh disposable run for native validation.

## 2026-12-08 06:25 IST — reduce Laya RCON latency and gate compact-steel retries

The 6× C0 traces put 3.32–3.75 seconds per decision in socket reads. The Python client now sends the command and response barrier together and requests quick ACKs on Linux. Live waits use native ticks with fewer reads, and feedstock upkeep surveys both anchors together. The 8× preflight replays withhold the compact-steel operation while its reported drill or inserter bill is short. The 92 focused checks passed. Lifecycle requires a new frozen Python runner for the next disposable comparison.

## 2026-12-08 06:48 IST — recover Wave 3 post-C6 oil and science work

Opening oil now checks each output independently and accepts backed-up plastic when the expected recipe, force-owned provider, logistic coverage and stock are verified. An occupied dedicated-science draft releases its site and material reservation when the journal proves zero submissions. Offline replays of the reported 99602 and 99607 states passed. Focused tests passed 117 of 117 and the fast gate passed 2,218 with two skips. Both exited 0. Use a new frozen Python runner for native verification.

## 2026-12-08 07:20 IST — expose Wave 4 supplier and first-craft waits

Existing-line repair and stalled mall loans now report missing inputs in typed waits that Laya can use to offer upstream work. Dedicated science commissioning records machine, inlet and output readback when its first craft is pending. Wave 3 replay identified copper cable missing from both sampled pole loans. The acknowledged inserter row had nine first-craft waits without native inlet telemetry at those ticks. Focused tests passed 218 of 218. The fast gate passed 2,218 with two skips. Both exited 0. Use a fresh disposable Python runner for native validation.

## 2026-12-08 07:51 IST — recover Wave 4A cable feed transport

Wave 4A replay resolved all 69 cable waits across seven jobs to acknowledged six-machine belt-fed rows. Repair now selects the owned row from the recipe-wide survey and resumes its recorded ingredient transport. First-craft telemetry now reports both ingredients when they share an inlet arm. Focused tests passed 69 of 69. The fast gate passed 2,218 with two skips. Both exited 0. Use a fresh disposable Python runner to verify copper delivery and cable crafts in Wave 5.

## 2026-12-08 07:58 IST — route Wave 4A science into the owned lab

In seed 99602, the green line's inserter-input belt occupied the south loader and pole row of the existing red-fed lab. New lanes can use the free ends of an owned single lab while preserving its installed geometry. Offline replay used the recorded green crossing and green and blue outlets. Focused tests passed 52 of 52 and the fast gate passed 2,218 with two skips. Both exited 0. Native delivery requires a fresh disposable Python runner.


## 2026-12-08 14:56 IST — set default Laya cohort speed to 6x

Raised `DEFAULT_GAME_SPEED` in `tools/laya_regression_scheduler.py` and the Laya episode default `--speed` in `tools/opencode_campaign_orchestrator.py` from `2.0` to `6.0` (360 UPS) per owner directive following live post-RCON (`fe7fd335`) validation (`653/494` ticks/decision at `6x`, `0.458` dec/s, `~300–339` UPS) and Wave 5 (`c7177970`) live red+green multi-pack lab delivery (`automation-science-pack: 4`, `logistic-science-pack: 4`, `0` lab collision waits). Legacy roots without `game_speed` continue to keep `1.0`. Lifecycle requires no restart of running units; new freezes default to `6.0`.

## 2026-12-08 15:08 IST — Wave 5 copper feed recovery

Cable repair now resolves the released refinery's recorded provider. The belt survey recognizes a side tap by pickup direction and can use a clear chest export when a real continuation is blocked. Offline verification passed 77 focused checks and 2,218 fast checks with two skips. Both commands exited 0. Verify native copper delivery and cable output in a future disposable Python freeze. Wave 6 continues on its current freeze.

## 2026-12-08 15:21 IST — C7–C9 four-pack lab readiness

Lab receipts identify the first failed producer or feedstock and expose pack repair during sequential commissioning. New mine-side smelters reserve a buildable power corridor for both cells, and early single-lab belts preserve approaches for later packs. Offline verification passed 105 focused checks and 2,218 fast checks with two skips. Both exited 0. Verify pack delivery and native research consumption in a fresh disposable Python freeze.

## 2026-12-08 — Wave 6 compact-mall recovery

Compact-mall no-site receipts describe occupied, claimed and geometrically blocked candidates. Laya rechecks allocator availability before offering a parked option. Finite requests can reuse a funded existing half when no site is available or a blocked loan would have to supply the new cell's hardware. Evidence is offline replay of the splitter and provider-chest failures. Lifecycle for adoption is a new runner freeze after the queued campaigns.

## 2026-12-08 16:36 IST — Wave 7 science source funding replay

Wave 7 sequential seed 204110 repeatedly blocked the green iron mine before dispatch because its new power preflight coupled the drill to four corridor poles. The recorded restock target was 20 medium poles with two transferable. The source can now install the funded drill and resume its reserved pole route in funded steps, with installed poles counted as progress. The frozen replay failed with the recorded shortage and passed with the fix. Focused tests passed 223/223 and the fast gate passed 2,218 with two skips, exit 0. Lifecycle requires a new disposable runner freeze to measure green delivery.

## 2026-12-08 16:47 IST — Wave 7 borrowed circuit-cell recovery

Circuit stock requests now advance the lab loan that still owns the sole mall circuit cell, preserving its requester and craft gate. Wave 7 shared green commissioning stopped at the transport-belt prerequisite with gears present and a dry iron-plate inlet. The replay found no verified topology fault. Offline checks passed 175 focused tests and 2,218 fast tests with two skips, all exit 0. Native verification requires a fresh disposable runner freeze.

## 2026-12-08 17:13 IST — Wave 8 mall requester recovery

Wave 8 replay found zero reachable cable at the pole requester with 16,033 reported in force stock, a standing circuit repair that never serviced its dry requester, and a single foreign pole loan intercepting supplier and unrelated production. Loan and standing recovery now use a bounded transfer into the verified requester, and explicit production services only its own loan. Focused checks passed 144/144 and the fast gate passed 2,218 with two skips. Both exited 0. Native delivery and craft verification require a fresh disposable Python runner freeze after Wave 8.

## 2026-12-08 17:49 IST — Wave 8 rail steel outlet replay

Seed 204110 delivered four each of red, green and blue. Rail steel stalled when the south furnace's second exit tile hit the red-science belt and both side footprints hit existing feeds or reserved power. Processed-plate smelters can now try a perpendicular output belt and retain two clear exit tiles. The frozen geometry replay passed. Focused tests passed 76 of 76 and the fast gate passed 2,218 with two skips, both exit 0. Purple delivery and research consumption require native verification on a fresh disposable Python freeze.

## 2026-12-08 18:14 IST — Wave 9 science routes and standing circuit supply

Blue and purple row links now use bounded corridor reachability and can turn into a clear inlet. Wave 9 retained the search-limit outcomes, while the offline fixtures reproduce the cap on both sealed and routable geometry. Circuit repair had delivered just three cable per pass and then reported its earlier shortage. It now fills against the live requester window and reports delivery pending consumption. Focused tests passed 154 of 154 and the fast gate passed 2,218 with two skips, both exit 0. Native route placement and sustained crafting require a later disposable Python freeze.

## 2026-12-08 21:53 IST — Phase B conversion and science belts

Permanent single-input conversion rows use a direct belt inlet and, when requested, one capped terminal provider. Fresh dedicated science rows reserve taps on a straight trunk and install a splitter when an additional consumer connects. Offline replays verify the six-machine cable path and preserve science outlets through branch construction, restart and growth. Native delivery requires a future disposable Python freeze.

## 2026-12-08 22:28 IST — Phase C foundation and intermediate supply

Owned districts retain smelter-only growth targets and finish each cutover before dispatching more drills. Dedicated science reserves stable splitter branches on the iron and copper foundation trunks. Circuits, gears and cable can grow their dedicated rows for science and supply one capped mall provider. Offline verification passed 399 focused cases and the 2,220-case fast gate with 2,218 passes and two skips. Both exited 0. Native delivery and cutover verification require a fresh disposable Python runner freeze.

## 2026-12-08 22:50 IST — Phase D dual-lane science and chained labs

Fresh dedicated-science runs reserve a 3 × 3 lab grid and six two-lane approaches. Red and purple share the first belt, and green and blue share the second. Funded prefixes retain their feeders and construction state across restart. Native readback replay verifies lane purity, merge parents, lab chaining, power and frontier research activity. The focused suite passed 949 cases and the 2,220-case fast gate recorded 2,218 passes and two skips. Phase E requires a fresh disposable Factorio 2.1.26 Python freeze and live delivery verification.

## 2026-12-08 23:26 IST — Wave 12 refinery and shared science fixes

Standing plate capacity now admits funded taps during refinery growth. Cutovers preserve necessary power service and fence stale spines, and acknowledged growth ghosts reconcile by exact identity. Circuit packets fit the existing cable lane, and detached cable rows verify their power connection before commissioning. Offline replay passed 103 focused checks. The fast gate passed 2,218 cases with two skips. Both exited 0. Native verification requires a fresh disposable Python runner freeze after Wave 12.

## 2026-12-08 23:52 IST — Wave 13 cutovers, provider bars and cable capacity

Refinery cutovers use the Factorio 2.1.26 pole supply API. Dedicated and permanent providers receive inventory bars after bot construction. Circuit stock requests reserve 6.333 cable/s for science or 7.383 cable/s with the copper-cable provider active. All 49 focused checks passed, and the 2,220-case fast gate recorded 2,218 passes and two skips. Both exited 0. Native verification requires a fresh disposable Python runner freeze.

## 2026-12-09 00:21 IST — Wave 14 shared provider repairs

Dedicated providers now accept native off-center inserter drops within the owned chest tile. Legacy rows can bind a clear adjacent tap at another owned outlet and retain it on retry. The Wave 14 replay also located the red-science waits in upstream construction and power funding, before lab packets were submitted. All 77 focused offline checks passed. The fast gate passed 2,218 cases with two skips, for 2,220 selected cases. Both exited 0. Native delivery and lab commissioning require a fresh disposable Python runner freeze after Wave 14.

## 2026-12-09 01:33 IST — Wave 16 supply and lab recovery

Standing mall supply remains available until the dedicated tap verifies power, endpoints, its inventory bar and first delivery. Coverage bridges advance in funded prefixes, unchanged site refusals rank lower, and the first lab packet gains a readiness signal when its bill and science outlet verify. Offline checks passed 221 cases. The fast gate passed 2,218 cases with two skips, at the 2,220-case limit. Native four-pack lab consumption and strict C7+C8 require a fresh disposable Wave 16 Python freeze.

## 2026-12-09 02:18 IST — Wave 17 post-red replay

Wave 16 verified one powered lab with four red packs in each of four jobs. Green's iron feed can now turn around the crossing gear belt and roboport. The 24-furnace refinery retains its owned branches, and the refused 30-furnace cutover and unchanged mine searches stand down. The funded lab menu now grows from one to three to nine after all feeds verify. All 113 focused checks and the 2,220-case fast gate passed, with two fast skips. Native green delivery, lab expansion and strict C7+C8 require a fresh disposable Python freeze after Wave 16.

## 2026-12-09 02:51 IST — Wave 17 loan and commissioning recovery

Starved loans return their native feedstock cells, and an unfunded dedicated tap can reclaim its standing supplier. A recent `producing` receipt lowers the priority of the same request for 1,800 game ticks. Paired-mall commissioning tolerates a sibling standing request added to the shared chest while fencing exact live entity identities and sections. Offline checks passed 35 cases, and the fast gate passed 2,218 with two skips. Both exited 0. Live verification requires a fresh disposable Python freeze.

## 2026-12-09 03:28 IST — Muse Ember helper on a reproducible 20% cohort sample

The post-run Laya helper and observer now default to `opencode/muse-ember-1.1-free` at variant `xhigh`, verified present in the local OpenCode catalog. Regression freezes default to `helper_sample_rate` 0.20: the scheduler ranks planned jobs by SHA-256 of cohort name, NUL and job ID, records the first rounded count in `freeze.json`, and dispatches only those jobs with the helper enabled. Sampled jobs write reports, state and transcripts under `laya_helper_runs/<job-id>/<attempt-id>/` in the cohort root and leave the runner log unchanged; all other jobs keep `--no-helper`. Every job stays in cohort accounting, and an arm whose frozen helper lacks campaign-owned output requires `helper_sample_rate: 0`. Focused checks passed 143 cases; the 2,220-case fast gate recorded 2,218 passes and two skips. Both exited 0. Lifecycle: no restart needed; sampling applies to the next freeze, which is Wave 18.

## 2026-12-09 04:05 IST — Wave 19 change set: trunk reservation, supply facts, loan transfer and selectable power

Five related fixes from the Wave 17 forensic audit and the Wave 18 Muse Ember helper reports, verified together. Dedicated science now reserves the next owned foundation-trunk branch footprint, and a blocked unsubmitted branch recovers through a funded underground bypass with verified connection. Packet rows carry the owner-scoped unreserved bill, supplier reachability, bot cargo, craft and delivery deltas and placement refusals, and the compact board keeps cable and raw-ore rates with per-outlet occupancy and generation, load and satisfaction on each machine's own grid. Loan telemetry separates net, transferable, locked and sourceable stock, and the bounded transfer can reclaim one craft's worth from a stalled sibling loan while retaining the donor's own craft and protecting reservations, pickups and ghosts. The funded power bridge and the minimum 1.8 MW steam addition are now selectable operations, offered from a dead local grid or a measured joined-network deficit. All 46 new focused cases passed, and the 2,220-case fast gate recorded 2,218 passes and two skips. Both exited 0. No option IDs, weights or selection rules were added. Lifecycle: no restart needed; verification requires a fresh disposable Python freeze after Wave 18.

## 2026-12-09 05:35 IST — Wave 20 retry, placement and delivery facts

Typed faults now attach to the exact attempted option, so a repeated `infrastructure_collision` with unchanged stock, allocation and site sets the unchanged-failure fact and the existing `mission.ops-no-blind-retry` rule applies its 0.05 weight without any new rule. Collision receipts carry the plan, phase, positions and site bounds, and a generic `site_blocker` feature is available to every operation family. The steel district checks its full footprint against live occupancy and reservations before funding, and the builder can choose a clear alternate for an uncommitted site. The routine board reports outlet delivery, installed capacity and machine status counts, so an item can no longer read satisfied on installed capacity alone; the Wave 19 replay now reads copper plate as a delivery shortfall at 0.767 delivered against 7.292 required with 8.125 installed. The brief caps recent option summaries while the journal keeps the full menu. The `repeat_without_output` preference exists only as a quoted variant. All 163 focused cases passed, and the 2,220-case fast gate recorded 2,218 passes and two skips. Both exited 0. Default guideline weights, rules and option IDs are unchanged. Lifecycle: no restart needed; verification requires a fresh disposable Python freeze after Wave 19.

## 2026-12-09 06:10 IST — Wave 20 lab lane ownership and attributable loan recovery

The lab grid now reserves each of its twelve lane entrances and the tile immediately upstream, including dry lanes, while preserving the full six-belt footprint, and a new feed plan opens only its own two tiles. The Wave 19 replay reproduced `blocked_destination_approach` at (-21,-46) before the change and produced a funded green packet after red was installed. Loan receiver refusals now distinguish an ingredient missing from the owned request section from one requested by another active section, and name the sections with the per-craft requirement and remaining deficit. Donor probes report the candidate and the first rejected guard with same-tick general stock, donor stock, blocked ingredient, machine status, inserter linkage and committed pickups; the transfer still rechecks the donor and protects one craft, pickups, reservations and ghosts. An unsourceable cable deficit reaches the existing copper-cable producer, and a finite stock request can recover an eligible stalled standing cell when no producer is found. Focused runs passed 27 lab cases and 123 loan cases, and the 2,220-case fast gate recorded 2,218 passes and two skips. All exited 0. Option IDs and policy weights are unchanged. Lifecycle: no restart needed; verification requires a fresh disposable Python freeze after Wave 19.

## 2026-12-09 06:35 IST — Wave 20 alternate steel site parameter

A site-blocked steel placement now has a legal way forward. When the builder finds a clear alternate, the existing option carries `steel_site` with its split side and origin, through both a direct steel request and `produce pumpjack` reaching steel by the chemical ladder. The district planner checks the selected footprint before reserving materials, and a blocked site with no legal alternate returns `infrastructure_collision` with `details.cause = "no_alternate_site"` instead of repeating the first site. The runner records the alternate attempt and withholds a known blocked choice while its footprint is unchanged. Districts with installed or pending construction keep their committed footprint. All 31 focused cases passed, three healthy menus and their policy distributions matched the previous revision, and the 2,220-case fast gate recorded 2,218 passes and two skips. All exited 0. Lifecycle: no restart needed; verification requires a fresh disposable Python freeze after Wave 19.

## 2026-12-09 07:20 IST — Wave 21 steel site search and repeat-deferral fact

The steel district search keeps its original 24 splitter candidates first, then searches eight directions at radii 16, 32 and 48 around the iron output and 64, 80 and 96 around the mall, and also tries direct terminal and provider-chest feeds. An exhausted search now reports candidate counts, radii and rejection reasons. The frozen Wave 19 builder reproduced the recorded deferral for seed 99607, and with the same reconstructed occupancy the expanded search found a provider-fed site at (164, 4), outside the legacy candidate space. A repeated identical deterministic deferral with unchanged observed stock and site now sets the unchanged-failure fact after two matches, which the existing soft rule consumes; the 18,000-tick stall guard, option IDs, weights and rules are unchanged. Focused runs passed 28 cases plus the 66-case steel recovery and new-site files, and the 2,220-case fast gate recorded 2,218 passes and two skips. All exited 0. Lifecycle: no restart needed; verification requires a fresh disposable Python freeze after Wave 20.


## 2026-12-10 01:30 IST — Stage 1 test suite purge

Reduced 465 test modules to 105 and the fast gate from 2,220 cases to 861. Fixed log exception-scan time, the mission guideline quote, measurement-only power repair, and legacy scheduler dispatch refusal. The fast gate passed 860 cases in 30.04 s wall time. The routine non-integration suite passed 1,434 in 100.05 s. Each skipped the known processing-unit exception. Lifecycle: use the verified revision for the next cohort freeze.

## 2026-12-10 01:50 IST — Stage 2 test suite purge and flake cleanup

Consolidated the suite further to 95 test modules (29,793 LOC, 1,621 total collected cases in 0.66 s), eliminated all real `time.sleep` waits, wall-clock races, and remaining policy/weight/source-tripwire pins, and unified static AST checks under `tests/test_training_isolation.py` with `tests/support/source_ast.py`. Verified `-m fast` across three independent `PYTHONHASHSEED` runs (17, 83, 203: 856 passed, 1 skipped in ~14.5 s each, exit 0), the full routine suite (1,423 passed, 1 skipped in 50.22 s, exit 0), and `-m lua` (179 passed, exit 0). Pre-purge suite remains in git history at `1ae5d696`. Lifecycle: no restart or redeploy needed; next cohort freeze picks up the verified revision.

## 2026-12-10 02:20 IST — Wave 21 mall anchor/batching cleanup and Blue/Purple + refinery stall fixes

Removed legacy behaviors freed by the test purge and fixed the top live Wave 20 blockers: (1) promoted `electronic-circuit` to a permanent `_MALL_RECIPE_ANCHORS` anchor (1,000-item green-wire chest cap) so loans never hijack the sole circuit producer; (2) removed post-starter whole-stack mall batch inflation (`_ensure_mall_item`, `_rationed_mall_spare_target`, `mall_reserve_for`) and trimmed `INITIAL_BULK_STACKS` from 4 to 2 so small bills stay demand-sized with bounded 20% headroom; (3) armed the twelve already-implemented modernization levers (`release_placed_mall_bill`, `dependency_depth_reservations`, `per_packet_oil_precheck`, `loan_input_recovery`, `fast_loan_poll`, `power_shortfall_unlocks_power_district`, `steel_demand_unlocks_promotion`, `expandable_mall_grid`, `unbounded_post_plastic_extraction`, `pole_preserving_iron_growth`, `measured_belt_furnace_gates`, `hard_filter_terminal_extension_block`) across the three dedicated-science variants while preserving their base/opt-in layering; (4) fixed `ensure_produced("steel-plate")` to honor `allow_promotion=False` and credited stocked steel seeds in `_chemical_capability_started` so `pumpjack`/`chemical-plant` are no longer blocked by `steel_district` collisions; and (5) surfaced missing ghost items from `refinery_growth_construction_wait` into `shortages()`, withheld unchanged ghost-wait repeats on `op.extend`, and set `unchanged_failure` on unchanged `material_shortage` retries for dedicated science lines. Verified with `tests/test_wave21_stability_and_mall.py`, `-m fast` (861 passed, 1 skipped in 15 s, exit 0), routine non-integration suite (1,428 passed, 1 skipped in 51 s, exit 0), and `-m lua` (179 passed in 16 s, exit 0). Lifecycle: no live restart/redeploy; freeze this revision for Wave 21.

## 2026-12-10 04:50 IST — Belt search-limit replay evidence

The first exhausted dedicated belt search in a selected lab operation now retains its typed planner inputs and effective occupancy in the durable invocation. The focused regression reopened the exact snapshot and reproduced the search limit. The fast gate passed 862 cases with one skip. Wave 27 control seed 99605's original collision and reservation snapshot remains unavailable. Native evidence requires a fresh frozen disposable Python runner.

## 2026-12-11 00:11 IST — Recheck steam fuel approaches on the Wave 40 base

Wave 40 finite-steel seed 99602 recorded eight refusals where the steam layout's own fuel inserter blocked its fixed south approach at two terminal tiles. The existing alternate-heading fix clears both cases in offline replay on the Wave 40 shared control. The original funding and ownership checks still apply. The focused gate passed 51 cases and the fast gate passed 872 with one skip. Lifecycle requires a separate disposable comparison before any adoption.

## 2026-12-12 02:50 IST — MP4 planner and power experiments

Isolated five default-off treatments from the Wave 41 steam arm: two-chain science work, earlier owned precursor relief, a sustained-deficit steam trigger, remote drill/lab power and a single-tick intermediate demand read. In 19 historical W41/green-trace jobs, 15 showed sampled grid deficits for ≥60 game seconds, four for ≥180 and two for ≥300. Replay retains 293 of 830 grid-0 steam offers; no throughput claim. Focused tests 116 passed, fast 875 passed/one skipped. Requires a fresh frozen disposable comparison; no installed mod, production or running-arm changes.

## 2026-12-12 04:31 IST — MP4 frontier closeout and chemical power preflight

Miniship ab28418d, 24/24 C6 continuations stalled and cleaned, no C7–9 or MP4 RU. Four jobs had 43 dedicated chemical refusals plus two explicit bridge refusals at the same unpowered plastic outlet. Default-off ops-chemical-source-power screens routed sites and offers an ore-safe whole-cell substation on source repair. Offline partial maps reproduced 4/4 refusals and found candidate sites, not live installation or delivery. Focus 82 passed; fast 878 passed/one skipped. Requires a fresh authorized frozen comparison; no adoption or deployment.

## 2026-12-12 04:34 IST — Recheck rejected mall capacity separately from materials

Default-off ops-mall-capacity-retry supplies the existing soft retry preference with recent zero-output refusals against an unchanged full bank. On 6,667 frontier decisions, same-history replay reproduced logged probabilities; of 72 flagged selections, 67 hit the cap again and five lacked materials. Mean retry probability across 250 affected menus fell from 29.6% to 6.8% in replay, not a measured throughput gain. Focus 54 passed, fast 879 passed/one skipped. Needs a separate matched disposable arm, no production changes.

### 2026-12-12 05:13 IST — MP4 lab arrival, route funding and circuit commissioning diagnostics

- Default-off sibling branches `88d37534`, `a5755463`, `604da225` integrated for further disposable work. Combined focused tests 158/158, fast 880 passed/1 skipped. No adoption, redeploy or production change. Compare only newly frozen arms; never restart a live cohort to pick these up.

### 2026-12-12 05:44 IST — MP4 observed supply path and goal funding

- `3de182cd` links existing supply offers to outstanding science bills. `6bd07a77` offers a funded secondary foundation feed to starved, single-furnace science rows. In the 6× spectator trace, one 0.625 plate/s furnace fed four cable machines with 4/s input capacity. The modeled 108 surface + four underground route to the three added machines is a replay, not observed construction. Combined focus 157 passed; fast 880 passed/one skipped. Both switches default off. Isolated sibling pilots opened on their own revisions; no restart, deployment or adoption.

### 2026-12-12 06:20 IST — MP4 feeder installation and loan checks

- Feed treatment 99607 installed a paid 112-piece secondary route after the paired cutoff, not proof of throughput. Four pilots stalled 16/16, no MP4. Independent default-off bridge continuation and outlet preflight passed 94 and 142 focused tests respectively; fast 879 passed/two skipped each. The GUI half with a full provider also lost its previous stock cap. Test machine-specific restoration separately on fresh disposable runners only; no redeploy or adoption.

### 2026-12-12 06:38 IST — paid feeds and unfinished provider configuration

- FEED installed both supplemental routes; one was post-cutoff and neither earned MP4. Both later stalled at the plastic discharge. Bridge released 4/4 at C6. Guarded donor restoration `a505d1c2` and provider completion `801db407` passed 166/144 focused cases and 898 fast (two skips) each. Both are default-off in isolated disposable pilots. New feed readbacks separate installed hardware from later craft deltas; no branch attribution or acceptance credit. Fresh runners only, no adoption or redeployment.

### 2026-12-12 06:57 IST — scoped expansion credit and power line receipts

- `6da04836`: exact baseline replay on 8,485 GUI, FEED and frontier decisions. 107 copper extension weights changed when the bank was backed up; 63 one-step draws changed, not alternate factory outcomes. Focus 171, fast 898 passed/two skipped. OUTLET released 4/4 at C6. BRIDGE exposed no continuation in 666 treatment decisions: 23 funded prefixes ended in new waits without their submission identity. A default-off correction retains the receipt but never certifies power or stock. Newly frozen disposable runners only; no change to live units, installed mod or adoption.

## 2026-12-12 07:09 IST — project the next pole as a real submission

OWNER 99607 d131 had one transferable pole. An incomplete conversion held it,
but the normal allocator could fund a complete one-hop bridge. The opt-in
`ops-power-bridge-projection` variant tests that declaration on a private ledger
after a paid prefix. A pending foreign ghost still blocks the hop. No placement,
new reservation or claim that the lab was powered. Use a fresh disposable Python
runner only; no mod change, active freeze change, deployment or adoption.

## 2026-12-12 07:19 IST — bounded compact seed before perpetual input expansion

OWNER 99605 d287 had 340 steel against two in a new pole supplier's startup
bill, but a blocked steel district prevented submission. `ops-funded-compact-seed`
checks all remaining crafts plus a bounded requester refill, preserving hardware,
owned reservations, pending ghosts, the finite gate and separate replenishment
need. The coverage and configuration paths are unchanged. Offline regression
only. Fresh disposable runner required, no mod, live freeze or adoption change.

## 2026-12-12 07:29 IST — direct steel supply separated from global iron

Two retained C6 continuations ended with the same exhausted drill and a steel
furnace holding four iron plates despite 4,800 plates elsewhere. Both recorded
an earlier 240-site district refusal. `ops-steel-seed-readback` binds the
actual seed units and ore census to a decision instead of inferring past
availability from a later save. Offline tests only. Fresh disposable runner
required; no production, adoption, installed mod or active freeze change.

## 2026-12-12 07:44 IST — offline electrical fault report

`tools.laya_power_report` separates sustained generating-grid deficits, dead
loads, unpowered drills per ore outlet and lab status on their own clocks.
The GUI journal recorded six unpowered copper drills in 325 observations
although their grid was omitted. GATE ended 4/4 stalled, C6 only, zero RU,
all physical prefixes and cleanup verified. Offline only, no restart or adoption.

## 2026-12-12 08:03 IST — check the input lost to a mall loan

The OUTLET 99607 lender switched to a circuit batch short four cable while
the other cable machine served a belt. `ops-mall-displaced-input` can first
make a verified shortfall on the same lender; requester WIP is not free
stock. All 44 mini jobs released, zero MP4. Candidate tested offline only;
requires a fresh disposable Python runner. No adoption or mod change.

## 2026-12-12 08:16 IST — distinguish a single smelter from a whole district

`tools.laya_feed_report` traces the dedicated row and checks its terminal
reservation against earlier feed verifications. The GUI wire row ended
output-full despite its undersized source. Two DISCHARGE jobs had a 1.5/s
reservation gap, not measured missing delivery. Offline only; no restart.

## 2026-12-12 08:22 IST — keep chest maintenance on standing cells

The GATE 99605 transfer exposed a competing chest-cap refresh during a
loan. `ops-mall-cap-ownership` skips the marked side, keeps its peer and
retains the existing return checks. Offline tests only. No mod change;
requires a fresh disposable runner. No adoption.

## 2026-12-12 08:29 IST — recheck a growing row's booked plate draw

`ops-science-feed-reprice` separates reservation review from construction.
Offline checks reject an altered intake, missing trunk, insufficient ore or
occupied budget without moving the branch. No delivery credit or adoption;
requires a fresh disposable Python runner.

## 2026-12-12 08:48 IST — read back the assembler paid for by a paired cell

`ops-paid-mall-hardware` is off by default. DISCHARGE replay: 17/17
reproduced gear refusals, eight projected passes without reducing another
hold under assumed AM1 installation. Pending ghosts retain their bill;
first-craft stock stays reserved. No new run, deployment or adoption.
A fresh authorized disposable Python runner is required to test it.

## 2026-12-12 08:56 IST — same-tick power bridge identity

`ops-power-bridge-pairs` ties the targeted inserter and its assembler to
one pole by native network and checks dead flow separately. Synthetic
joins on 31 TAP menus, not installed power. Opt-in, no adoption or live
change; a new disposable runner is required.

## 2026-12-12 09:07 IST — power bridge continuation funding

`ops-power-bridge-finish` checks the complete remaining route from a
powered prefix without reducing others' pole holds. One of 31 modeled TAP
continuations lengthened (one → three); none was selected in the run.
Default off. New disposable runner only, not deployed or adopted.

## 2026-12-12 09:12 IST — per-machine supplemental feed report

`tools.laya_feed_report` splits verified downstream windows by machine.
In three DISCHARGE worlds, 10/27 unit intervals with full output at both
ends still advanced. All 75 deltas agree with native counters. Offline
only; this does not imply a source-specific gain. No restart required.

## 2026-12-12 09:28 IST — Miniship MP4 final readback

76 headless C6 continuations plus one spectator run: all 77 retained completed level 3; none consumed packs or earned MP4. Only seed 205003 made blue (98), none made purple. All 14 scopes released. Validated `tracks/evidence-index/native-closeout-receipt.json` linked in the Laya current index. Documentation only; no runtime action or adoption.

## 2026-12-12 13:38 IST — MP4 science throughput and purple inputs

Science reporting now gives made/used packs per game second and limiting sets/s. FIRST 205003 averaged 0 purple SPS. W10 sequential 99605 averaged 0.00396 purple SPS made and used over its own window. Three isolated candidates expose early ingredient rows and measured growth, focus long belt searches, and quote surface ore repairs. Offline replay recovered 15/15 capped lab searches on 12 occupancy snapshots. The three-input rail replay uses partial terrain and a modeled site. No new earned MP4 evidence. Focused tests 314 passed, fast gate 899 passed and one skipped. Fresh frozen disposable runners required to test each candidate. No deployment or adoption.

## 2026-12-12 14:02 IST — MP4 SPS cohort and spectator opened

Miniship started the 40-job comparison on 379e98d1. All 12 admitted jobs verified strict C6 reload and advanced. Starship connected to the separate 3× rate variant after cleanup of one failed viewer setup. Opening receipt validated. Leave units running under their existing deadlines. No adoption or production change.

## 2026-12-12 14:17 IST — protect logistic service during smelter growth

SPS view2 stranded 618 copper plates outside logistic coverage. Managed smelter growth now requires the installed replacement provider on the old outlet network before removal and tier commit. Decision observations separate chest contents from network access. Offline save reconciliation and Lua regression passed, 102 focused tests passed, fast gate 899 passed and one skipped. The fresh C0 viewer and SPS-40 remain on their original freeze. A future disposable runner is needed to measure bot delivery.

## 2026-12-12 14:43 IST — complete the current district before expansion

Fresh C0 seed 99605 stalled after 198 decisions. New expansion now checks owned mine, haul and smelter installation. Legal new refinery sites use surveyed link cost. The optional construction queue retained nine outstanding splitters and surfaced circuits in offline replay. The modeled iron route saved two belts. Focused tests passed 254/254, fast gate 899 passed and one skipped. No runtime changes. A new disposable freeze is required to measure delivery and SPS.

## 2026-12-12 15:19 IST — keep partially filled construction orders first

The construction queue candidate ranks outstanding parts and inputs above ordinary mall work, recalculating after each partial installation. A matching active supplier lowers duplicate priority only while it can cover the balance. Verified 258 focused tests and 899 fast tests with one skip. Offline only. A future disposable freeze with the candidate enabled is needed for live measurement.

## 2026-12-12 15:32 IST — recursive mall input diagnostics

The disposable ops run inspector and journals now trace missing ingredients through requester stock, bot deliveries and possible upstream machines. Mocked Lua traced a splitter through circuits and cable to a copper producer without power. Verified 237 focused tests, 899 fast tests with one skip and a dashboard rendering check. No policy changes or launches. New evidence needs a fresh runner freeze and the updated dashboard.

## 2026-12-12 15:40 IST — fresh C0 mall pilot

Submitted four Miniship jobs at 6× on e6166056, changing only construction priority on two paired seeds. Coordinator and frozen job identities verified, 4/4 queued at opening. No change to existing cohorts, host limits or installed runtime.

## 2026-12-12 15:47 IST — 20 additional C0 mall jobs

The second disposable cohort is active with 20 queued at opening. Verified 24 distinct arm and seed combinations across both freezes on e6166056. The original pilot recorded native slot traces. No host limit or deployment changes.

## 2026-12-12 17:37 IST — restore missing mall input surveys

Four copied C0 terminal saves reproduced the idle furnace recipe lookup failure. The corrected survey matched 42/42 machine and requester identities and exposed an uncovered inserter assembler. Verified 241 focused tests, 899 fast tests with one skip, dashboard rendering and replay receipt. No restart or adoption. Future runs need a new freeze.

## 2026-12-12 17:45 IST — logistic coverage at gated mall machines

Native replay found a disabled inserter assembler outside logistics with both chests on network 2. Commissioning now requests coverage for uncovered gated machines and rechecks before recipe configuration. Verified 377 focused and 899 fast tests with one skip, plus native position replay. Existing runs retain their freeze. A fresh disposable cohort is needed to measure recovery.

## 2026-12-12 17:46 IST — coverage comparison queued

Verified four matched jobs and an active coordinator behind the existing 20-job campaign. Both arms use the repaired survey and construction queue. No jobs admitted at opening and no changes to running services.

## 2026-12-12 19:48 IST — integrate Miniship science, mall and commissioning work

Combined the December 7–12 branches, retaining opt-in science and mall variants, guarded loan recovery, atomic belt checks and the standalone Lean pilot. Python 3.13 full suite passed 2,148 with one known skip. All eight Lean replay verdicts matched. The 68 earlier [science and mall jobs](docs/rl/Laya_Current_Handoff.md) stalled with zero purple SPS and no earned MP4. No adoption or deployment. Use a fresh disposable runner and rebuilt mod snapshot to test the combined code.

## 2026-12-14 13:24 IST — scoped plan reads and placement lookups

Reduced repeated surveys and schema work. Against `abb227ba`, three portless
Factorio 2.1.26 fixtures matched outputs. Median Lua time across 24 batches
fell from 41.56 to 0.08 ms for 32-target inspection and 44.37 to 1.08 ms for
three candidate plans. These timings exclude RCON and gameplay. Verified 225
focused tests and 939 fast tests with one skip. No deployment. Rebuild and
sync the three mods, restart affected Factorio runtimes and use fresh runners
before live use.

## 2026-12-14 13:57 IST — independent science production choices

The opt-in [science supply graph](docs/rl/laya_variants/ops-science-supply-graph.json)
exposed purple science on 24/24 reconstructed C6 menus versus 0/24 for rate
frontier. A prepared 2.1.26 fixture built 16 rows and completed MP4 at tick
6,562,676 with supplied feedstocks and scripted transfers. No autonomous
completion or adoption. The combined checks passed 228 focused tests and
939 fast tests with one skip. Use a fresh frozen disposable runner for the
comparison. No deployment or restart performed.

## 2026-12-14 13:57 IST — reduce repeated work across concurrent worlds

Reused immutable reservation geometry keyed by exact district contents.
Eight concurrent readers returned identical claims, with median CPU time
per lookup dropping from 131.08 to 0.45 ms. Added fresh per-world 6×
counts to host metrics. Eight simultaneous portless engine fixtures each
consumed 96 science sets by tick 360,000. Live 6× capacity remains unmeasured.
The same 228 focused and 939 fast passes cover this change. Fresh runners
pick up the geometry change. Updating the installed scheduler and restarting
its service requires separate deployment. No live change.

## 2026-12-14 21:38 IST — connected science factory and balanced starts

Added an offline blueprint generator and a separate opt-in first-build
choice. One paired native fixture consumed 1,819 complete sets with 29
assemblers versus 324 with 16 by tick 1,620,000. The larger build earned
MP4 at tick 1,445,308. Twelve concurrent unpaced replicas each consumed
235 sets by tick 360,000. No autonomous victory or live 6× claim.
134 focused and two native tests passed. Fast gate 939 passed, one skipped.
Use a fresh disposable runner for the variant. No deployment or restart.

## 2026-12-14 22:47 IST — science funding, retries and survey cost

Preserved larger science drafts and batched paired mall reads. Separate
opt-in queue and retry experiments moved mean missing-part probability
from 16.0% to 41.3% on 802 replayed menus and repeated source requests
from 35.8% to 5.4% on 74. The independent demand survey trial used two
commands for 28 catalog reads in mocked Lua. Focused 536 passed, fast 939
passed and one skipped. Fresh frozen disposable runners are needed for
progression and simultaneous 6× evidence. No deployment or restart.

## 2026-12-15 00:00 IST — first steel and replacement logistics chests

Three opt-in trials cover steel priority, self-fed steel and temporary
mall orders alongside belt-fed science. On the stuck 99615 donor a fresh
autonomous controller made 529 steel, 3,614 plastic and eight advanced
circuits in 376 decisions. Strict C4 and C6a, rate proxy C2, no research
consumption. A separate restart on that autonomous oil build delivered
one replacement chest and restored two pipe loans. Full suite 2,191
passed, two skipped. Single-save diagnostics only. Use fresh frozen
disposable runners for comparisons. All test servers stopped.

## 2026-12-15 00:51 IST — matched steel and research cohort launched

Verified 40 fresh C0 jobs on `cfdc2b9c` across ten paired policy seeds.
All four variants were advancing on 206152 with 36 jobs queued. Initial
speed averaged 283 game ticks per wall second. Sustained 6× and research
progress remain open. Keep `laya-miniship-2126-steel-40-20261215` frozen
through closeout. No deployment or production restart.

## 2026-12-15 04:08 IST — Steel comparison closed and progression fixes staged

All 40 disposable jobs on `cfdc2b9c` stalled. Five earned strict C6,
one delivered red science to a lab and none consumed packs. The cleanup
gate, all 40 ZIPs and the evidence receipt passed. None of 26 concurrent
four-world windows confirmed a 6× pair. Eight independent, default-off
variants cover lab routing, supply, steel and loan recovery. The planner
found alternative routes on 5/5 reduced C6 layouts. The full suite passed
2,268 tests with two skips. No adoption, successor, deployment or restart.
See [the closeout](docs/rl/Laya_Current_Handoff.md) and
[variant definitions](docs/rl/laya_variants/README.md).

## 2026-12-16 00:09 IST — Delivery and construction robot availability

Fixed the mine retirement storage survey and added four independent
[delivery variants](docs/rl/laya_variants/README.md) plus free logistic
robot counts. In an isolated 2.1.26 replay, removing a provider needing
49 slots with 15 available occupied all 50 construction robots. Direct
roboport removal separately lost 27 docked bots. The replay receipt
validated and the full suite passed 2,285 tests with two skips.
No rollout, restart, new cohort or adoption. MP4 impact remains untested.

## 2026-12-16 04:08 IST — Central storage before necessary removals

The opt-in [storage expansion](docs/rl/laya_variants/ops-steel-central-storage.json)
requests a yellow chest, reserves a central pad and waits for actual space.
In the isolated 2.1.26 discovery fixture a bot-built chest made room for
the full provider and removal completed. 57 focused tests and the fast
gate passed. No new campaign, adoption, deployment or restart.

## 2026-12-16 04:10 IST — Nonblocking loan recovery

The opt-in stalled-loan repair now checks disabled cells even with zero
poll delay. Matching observations on distinct ticks can support a guarded
refresh. Gate and retry details distinguish unverified waits. 60 focused
tests and the fast gate passed. No live run, restart or adoption.

## 2026-12-16 04:20 IST — Preserve robots during port relocation

Opt-in handoff retained both 50-robot fleets in the isolated 2.1.26
finite 99615 fixture. Expiry left the old port intact. 135 focused tests
and the fast gate passed. Rebuild both bundles for a future disposable
test. No deployment, campaign or adoption.

## 2026-12-16 04:23 IST — Room for plate expansion

New opt-in plate branches survived all five straight cutovers through
36 furnaces in offline iron and copper planner replays. Existing saved
branches stay fixed. 66 focused tests and the fast gate passed. Test
in a future disposable runner. No deployment or measured rate gain.

## 2026-12-16 04:32 IST — Keep startup providers available

The opt-in provider pressure rule lowers competing weights without
reserving stock. First-attempt sensitivity replay changed the odds of
14 selected expansions across 13 jobs. No new gameplay. 77 focused
tests passed, full suite 2,307 passed and two skipped. Fresh disposable
runner required for measurement. No adoption or deployment.

## 2026-12-17 09:00 IST — 8-hour progression drive on design/mod-redesign (Waves 1–4)

- What: landed 15 opt-in default-off progression levers across commits `c8c4944f`, `90302d3f`, `859b67ec`, `44075bd0`, `62ecdd9d`, `06bcf762`, `a1720ee9`, and `5720b6e0` (C6 consumer preservation, science-source retry identity/retention, trunk science-derived draw, power-bridge tail restock, PPC ladder reserve, stocked-ingredient loan, steam-kit finite batching, prestaged roboport 4×4 footprint, belt upgrade on saturation, uncommissioned mall protection, provider logistic coverage before retirement, `ops_lab_relocate_only` decoupled from refinery reservation, district-aware roboport hookup siting, quota-aware loan borrow parity, exhausted raw-input loan restore, and pole self-borrow fallback).
- Evidence: `pytest -m fast` remained green throughout (`939 passed, 1 skipped`, `940/940` collected) plus focused suites (`88`, `44`, `48`, `21`, `22` passed). Executed four disposable 2.1.26 Miniship cohorts (`108` planned, `71` executed, `37` cleanly cancelled-before-start, `0` cleanup issues; Wave 2 & Wave 3 `closeout-receipt.json` validated via `tools.laya_evidence_receipt`): Wave 2 `w2_c6_boot` raised unseen-seed strict progression from `1/5 → 5/5` C4 and `0/5 → 4/5` C6 (`5/6` all, `4×` fewer typed faults vs control); Wave 3 `w3_full_scale` achieved `6/7` eval C4 (`3/7` eval C6) and installed `3/8` labs (`132`, `115`, `99` red packs, zero lab collision/route waits, vs `1/8` in control and `0/10` in steel-40 finite); Wave 4 `w4_full_scale` reached strict `C2/C4/C6/C6a` + `1` lab + `139` red packs on `s99615` with `0` pipe-slot churn, `0` stone-exhaustion locks, and `0` pole self-deadlocks. Zero lab pack consumption and zero MP4 units across all runs; green/blue/purple science remain the active frontier.
- Lifecycle: all drive systemd units exited cleanly (`0` active units, `0` Factorio processes); diagnostic only on disposable worlds — no production deployment, mod redeploy, or automatic adoption. See `docs/rl/Laya_Current_Handoff.md`.

## 2026-12-18 17:04 IST — Miniship Waves 5–8 and post-drive checks

All 48 jobs cleaned up, with 38 stalls, ten timeouts and zero pack consumption.
Across 20 evaluation pairs at equal elapsed ticks the frontier earned strict C6
once and the same-revision controls three times. Four opt-in fixes followed.
In isolated Factorio 2.1.26 copies, a shorter route delivered red at 91 vs
286 seconds and one funded roboport restored 80 steel crafts vs zero in
600 seconds. Planner replays admitted both blocked circuit feeds and released
25/25 rejected steel sites. Full suite 2,463 passed, two skipped. The prepared
four-pack factory separately earned MP4 on 2.1.26. No autonomous success or
adoption. A new disposable runner with an explicit variant is needed to measure
these changes. No campaign, deployment or restart pending.

## 2026-12-18 23:21 IST — Purple science startup on design/mod-redesign

Bound the iron request for a single science smelter in an opt-in variant.
Wave 8 seed 206152 replay admitted the first two rejected rail requests.
In a separate prepared 2.1.26 factory, purple first with fast belts cut
first purple from 627 to 390 game seconds but missed MP4 by 1.62M ticks.
Standard order with express belts took 441 seconds and earned MP4 at
1,439,205 ticks. 52 focused and 939 fast tests passed, one fast skip.
No autonomous purple claim. Regenerate offline blueprints as needed.
A new disposable runner is required to measure the variant. No deployment.

## 2026-12-19 01:44 IST — Autonomous C0 purple and MP4 campaign

Miniship started all four jobs in laya-miniship-2126-purple-mp4-w1-4-20261219
at 83b87f47 on disposable copies of C0 (347eba65). All showed eligible MP4
starts, proxy C2 and zero science at 01:44 IST. Two matched seeds test
the furnace intake limit. 111 focused and 939 fast tests passed, one fast
skip. Leave the frozen runs active through completion or the 04:00 IST
deadline. No production change.

## 2026-12-19 03:48 IST — Autonomous C0 MP4 closeout

All four jobs in laya-miniship-2126-purple-mp4-w1-4-20261219 stalled and
cleaned up. Strict C6 earned and held 3/4, C8 and C9 0/4. Four verified
terminal saves contained production counters totaling 265 red, up from
263 at the final research samples. No green, blue, purple, consumption
or research progress. Controller receipt validated. No adoption, successor
launch, deployment or restart.

## 2026-12-19 04:17 IST — Autonomous C0 Wave 2 running

All four guided jobs in laya-miniship-2126-purple-mp4-w2-4-20261219
started from verified C0 at 4d8b6f40. Shared power, inlet, lab and
construction fixes plus a paired research-priority experiment. 168
focused cases passed including native Factorio 2.1.26, fast gate 939
passed and one skipped. All 2,376 synthetic routing checks passed.
No purple yet. Leave frozen jobs running to completion or the 06:40 IST
deadline. No production action.

## 2026-12-19 05:29 IST — Wave 2 closed on Miniship

All four C0 jobs at 4d8b6f40 stalled and cleaned up by 04:47 IST.
The retained saves passed SHA-256 and ZIP validation. Research 206151
delivered four red packs to a lab. No green, blue, purple, consumption or
earned research in any run. Strict C7 through C9 failed. The controller
receipt validated. No adoption, deployment or restart.

## 2026-12-19 05:36 IST — Wave 3 launched from C0 on Miniship

All four jobs at ddabb757 started eligible for MP4 with zero science
counters. Both arms repair chemical routing and a missing steel outlet.
Only funding enables finite batches for construction shortages. Verified
149 focused tests, 939 fast passes and one skip. The two matched pairs
run on frozen disposable worlds through at most 07:58 IST. No mod
deployment, production change or adoption.

## 2026-12-19 05:45 IST — Protect existing science belts during trunk growth

A new plate branch stops one belt short when its tip would feed an
unrelated belt. Wave 2 research 206151 had two native inputs to the
iron-stick feed and 12 subsequent rail refusals. The shortened branch
passed a projected pre-install check, 172 focused tests and the fast gate
with 939 passes and one skip. This prevents a new connection. The next
splitter still needs a route. Successor runners only. Wave 3 is unchanged.

## 2026-12-19 05:58 IST — Plate branches can cross two belt lines

A deliberately empty trunk tip can start a single tunnel or two linked
tunnels. The allocator checks nearby pairs and never removes a belt to
open a fresh entrance. On projected Wave 2 geometry the planner selected
both crossings. An isolated engine test verified flow, five plates at the
outlet and zero on either crossing. Related tests passed 187/187, fast
gate 939 passed with one known skip. Use a new frozen runner after Wave 3.
No mod deployment or change to active runs.

## 2026-12-19 06:03 IST — Steel intakes can turn around occupied plate taps

Wave 3 control 206151 had 11 steel site refusals. On the retained layout,
the planner now finds a compatible pair for rail and engine units in
either order. Each outlet delivered three steel plates on a separate
supplied test map. The planner prefers turns that leave nearby taps room,
with power and pipes checked when each cell is planned. Related tests
passed 344/344. The fast gate passed 939 with one known skip. Use a new
frozen runner after Wave 3. No mod deployment or active world changes.

## 2026-12-19 06:09 IST — Wave 3 closed and Wave 4 verified

All four Wave 3 jobs stalled. Funding 206151 produced 84 red by the
retained save and delivered four to a lab. No consumption, purple,
C8 or C9. All saves verified. Miniship Wave 4 started on `88d50f18`
with the same C0 seeds and funding comparison. All four eligible jobs
made decisions with zero starting counters. New routing applies in
this freeze only. No deployment or adoption. Unit limit 08:30:46 IST.

## 2026-12-19 06:13 IST — Recognize starters completed by construction bots

Wave 3 control 206151 never offered oil refineries after the stone
starter returned a wait. When this run attempted a starter and native
observation now shows it ready, Laya can use it to identify suppliers.
Replaying decision 443 restored the oil refinery and electronic circuit
options. This verifies the menu only. The construction and runner suites
passed 75 tests. The fast gate passed 939 with one known skip. Use a
new freeze after Wave 4. No deployment or active runner changes.

## 2026-12-19 06:28 IST — Keep coverage clear of planned oil pipelines

An incomplete oil transaction now protects its placement and growth
tiles from later roboport and power routes. Wave 3 funding 206151 had
four crude pipe tiles under one roboport. The revised planner avoided
all 713 claimed tiles and its alternative passed native clearance on
the retained copy. No dispatch. Related tests passed 127/127, fast
gate 939 passed with one known skip. Use a new runner freeze after
Wave 4. No deployment or active changes.

## 2026-12-19 06:29 IST — Extend clear plate lanes past blocked outlets

When the existing underground routes cannot reach a clear outlet, an
installed trunk can continue up to 16 tiles on the surface. In the
Wave 3 funding 206151 replay the planner chose seven belts past the
steel furnace. Native clearance passed. An isolated test of these
placements delivered five iron plates and kept the steel line clear.
Related tests passed 212/212. The combined gate passed 939 with one
known skip. Use a new frozen runner after Wave 4. No deployment.

## 2026-12-19 06:34 IST — Check spendable inputs before borrowing an assembler

Added the default-off Wave 5 option `ops_post_ac_spendable_inputs`.
Wave 3 funding 206152 had two direct orders that sat at zero crafts
for 50 and 34 observations. Replaying the recorded bills with locked
circuits protected both cells. Three and ten spendable circuits
respectively let the orders proceed. This checks admission only.
223 related tests and 939 fast tests passed with one known skip.
Use a fresh runner for the comparison after Wave 4. No deployment.

## 2026-12-19 06:45 IST — First purple packs in the fresh C0 drive

Wave 4 funding 206151 on `88d50f18` produced three purple packs by
tick 899919 after zero at 898886, a wall-time window of 2161.7 to
2166.7 seconds from job start. The count reached 30 at tick 924980.
The lab held four red and four green then, with no blue production,
pack consumption or earned research. Both controls and the other
funding job stalled. Keep the last job running unchanged. No adoption.

## 2026-12-19 06:55 IST — Recheck unsubmitted science feeds

Both Wave 4 controls had 17 circuit feed refusals. With the new check,
a projected unsubmitted draft proceeds on the original layout and
releases its bill when a new steel belt would feed its iron lane.
A fresh route on the projected save uses 98 actions and tunnels past
the crossing. No live changes. The isolated gate passed 938 with two
skips, including Git hygiene, which passed separately in the checkout.
Use a newly frozen runner. No mod or Factorio restart.

## 2026-12-19 06:58 IST — Fund finite orders alongside belt production

Wave 4 funding 206151 needed 98 more pipes for the sulfur source.
Sixteen orders hit the provider chest bill. With dedicated mall batches
and construction funding enabled, the replayed 576-pipe target now
borrows a separate mall cell and preserves existing holds. This verifies
order selection only. 86 focused tests passed. The isolated fast gate
passed 938 with two skips and both Git hygiene checks passed separately.
Use a newly frozen runner. No deployment.

## 2026-12-19 07:01 IST — Wave 5 from the original C0 save

Wave 4 ended with four stalls. One job made 63 purple and delivered
four to a lab. All missed blue, pack consumption and strict C7–C9.
Wave 5 started at 07:00:30 IST on 64b184bc with four eligible starts.
Only the spendable arm checks available inputs before direct finite
orders. Leave both frozen arms unchanged. No adoption or deployment.

## 2026-12-19 07:03 IST — Verify each installed ingredient bridge

The Wave 4 funding 206152 copy confirmed an intact electronic circuit
feed. Three iron outlets also discharged onto the advanced circuit
feed, so it failed the ownership check. With just those outlets absent
in the benchmark, retry reused both routes and reported five missing
advanced circuits. The 90 related checks and the combined fast gate
passed, with one known fast skip. For a future freeze only. No restart.

## 2026-12-19 07:03 IST — Break the power bridge pole dependency

Wave 4 funding 206152 needed poles to power its new pole supplier.
The enabled fallback now handles a typed bridge shortage and borrows
for that quantity only when the ingredients are spendable. Mismatched
ledger scope defers the order. The combined checks passed 172 focused
and 939 fast with one known skip. Physical delivery remains untested.
Only a future freeze picks this up. Leave Wave 5 unchanged.

## 2026-12-19 07:08 IST — Keep direct batch checks within their network

Corrected a collateral edit in 0a34ef5d. The direct finite batch
preview again checks both surface and force before consulting a ledger.
Both new tests failed before the correction. Now 84 focused tests and
939 fast tests passed with one known skip. Wave 5 already uses the
original direct batch check. No lifecycle action on the active wave.

## 2026-12-19 07:11 IST — Correct sulfur reservation replay

The Wave 4 funding 206151 ledger shows sulfur reserved 288 of its
386 pipes. The revised regression preserves this hold separately from
the refinery chest order. 35 focused and 939 fast passed with one
known skip. Test-only change. No deployment or restart.

## 2026-12-19 07:22 IST — Keep science belts off unsubmitted feedstock pipes

Dedicated science routes now respect committed feedstock pipes and
recheck older drafts before dispatch. On a Wave 4 control 206151 copy,
the gear feed avoided all three conflicts. Native replay verified both
belt connections and one connected pipe segment. 128 related and 939
fast tests passed with one known skip. Queued for a future freeze.
Wave 5 continues unchanged.

## 2026-12-19 07:27 IST — Test finite orders with a complete direct bill

The default-off direct-bill variant can borrow for a finite order when
all direct inputs are spendable despite an unavailable upstream chemical
producer. Wave 4 funding 206151 order replay admitted d814 and refused
d872, pending and reserved inputs, and a partial advanced-circuit bill.
248 related and 939 fast tests passed with one known skip. The matched
variant changes one setting. No Wave 5 change or adoption.

## 2026-12-19 07:49 IST — Wave 5 closed and Wave 6 admitted

All four Wave 5 jobs stalled with zero consumption or MP4. Native
copies verified 7,311 iron plates outside coverage in spendable 206152.
Wave 6 launched from 34540de9 at 07:48:17 IST with four verified C0
starts. Only direct enables funded finite orders across indirect
chemical waits. Unit deadline 10:10:47 IST. No adoption or deployment.

## 2026-12-19 07:56 IST — Check replacement coverage before starter retirement

The existing provider guard now covers first output and selected
retirement retries. Wave 5 spendable 206152 measured a coverage gap at
d475. No survey established membership at d493 or d505. Replaying d493
with the uncovered terminal provider requested coverage and waited
before teardown. Covered and flag-off cases continued. 154 focused
tests passed. The isolated fast gate passed 938, with the Git-only
check passed separately and one known recipe skip. Future freeze only.

## 2026-12-19 07:58 IST — Retry free chest sides after bridge route failures

Alternate chest approaches stay inside the surveyed area and avoid
clutter along each route. On a retained Wave 5 spendable 206151 copy,
the revised route matched the powered 60-tick projection with 102 belts
and 18 undergrounds. Recorded unreserved stock still lacked two fast
inserters. Control 206152's blocked belt corner remained rejected.
262 related and 939 fast tests passed, one skip in each run. Queued
for a future freeze. Wave 6 continues unchanged.

## 2026-12-19 08:04 IST — Verify the replacement chest itself

A Wave 4 provider marked for removal held 2,412 bricks at a covered
position but belonged to no network. On the retained copy, the new
guard waited without ordering infrastructure. A connected chest passed.
Both uncovered Wave 5 iron providers each requested coverage once and
waited in the replay. 191 related and 939 fast tests passed with one
known skip. Future freeze only. Wave 6 remains unchanged.

## 2026-12-19 08:09 IST — Test retry priority at a full bootstrap mall

Wave 6 direct 206152 hit 92 inserter slot refusals. Replaying the
existing capacity retry setting on the recorded history flagged 68
unchanged refusals and no post-unlock attempts. The matched candidate
changes only that setting and preserves exploration. 56 related and
939 fast tests passed with one known skip. No launch or adoption.

## 2026-12-19 08:23 IST — Share a covered petroleum line across physical science plants

The default-off Wave 7 planner searches from reachable, owned gas
taps and can route the main line through existing construction coverage.
Wave 4 funding 206151 replay reduced the sulfur bill from 386 pipes to
152 and produced four sulfur crafts in 300 ticks on an isolated copy.
Wave 5 spendable 206152 traded 20 extra pipes for 128 fewer uncovered
placements. Gas connected, but plastic needed inserter power. A separate
projection with one substation completed seven crafts in 1,800 ticks.
125 related tests passed with one optional solver skip. 939 fast tests
passed with one known recipe skip. Future frozen runners only. No adoption.

## 2026-12-19 08:44 IST — Route a new plate outlet under a crossing belt

A fresh trunk crossing can also tunnel its outlet when both existing
routing settings are on. In a Wave 6 direct 206152 copy, all seven
connections verified and iron reached the outlet by tick +300. The
projection supplied two missing underground belts. 81 focused and 939
fast tests passed with one known skip. Future frozen runners only.

## 2026-12-19 09:00 IST — Record science belt search exposure

The journal records the first actual switch to weighted search per
operation alongside the independently replayable search limit. 66 focused
tests and 938 isolated fast tests passed. The checkout-only check passed
separately, with one known fluid-chain skip. Future frozen runners only.

## 2026-12-19 09:02 IST — Keep mall limits off dedicated science rows

The mall now excludes every acknowledged science assembler before setting
limits or converting cells. In two private copies of Wave 7 trunk 206152,
the same advanced-circuit machine finished zero crafts with its mall gate
and ten without it over 7,200 ticks. Offline replay rejected all seven
misdirected writes. 161 focused and 939 fast tests passed, one known skip.
Applies to future freezes. Existing machines stay unchanged.

## 2026-12-19 09:12 IST — Admit bounded science demand and protect the next plate outlet

Replaying 35 Wave 7 trunk 206151 requests against the final ledger
cleared the false cable limit at 6.117/s booked on a 7.5/s lane. The
replay stopped before construction. A separate, unfunded reconstruction
of the same save preserved the next iron splitter and made 31 steel
in 14,400 ticks. The alternate site costs two extra underground belts.
168 focused and 939 fast tests passed with one known skip. Future
frozen runners only. No campaign or mod changes.

## 2026-12-19 09:18 IST — Route power for new roboports within existing construction reach

Wave 7 control 206152 waited for an uncovered relay until a separate
logistics request extended coverage. Power planning for new ports now
considers the combined reach of built ports. A different released save
confirmed all 465 accepted sample points had network coverage. The
conservative boundary excluded 35 more covered points. 231 focused
and 939 fast tests passed, one known skip. Future freezes only.

## 2026-12-19 09:50 IST — Wave 7 closed and parallel smelting verified offline

All four C0 jobs stalled. Control 206152 made 22 blue and 45 purple
but no lab consumed a pack. In a terminal copy the pump check recovered
2,641 dry readings from 3,600 working ticks. Bots built the funded blue
lane in a separate projection and the lab consumed 17 sets. The mall can
now borrow for its own startup hardware when a belt-only row cannot
supply it. The released record yielded a separate lender for eight
inserters. A three-furnace fixture delivered 26 steel plates and rejected
a broken lane. 230 focused and 939 fast checks passed, one known skip.
Fresh disposable freeze required for autonomous evidence. No adoption.

## 2026-12-19 09:53 IST — Wave 8 active

Miniship launched four C0 jobs from e8e6e5ab at 09:52:03 IST. All
four starts passed eligibility and zero-counter checks. Only the bank
arm enables parallel science smelting. Leave the freeze unchanged.
Coordinator cutoff 11:49 IST, unit deadline 11:54 IST. No adoption.

## 2026-12-19 10:22 IST — Parallel smelting behind a straight tunnel

A fresh, opt-in bank can keep the single furnace's straight inlet tunnel.
On private Wave 7 control 206152 copies, two furnaces completed 31 steel
crafts in 7,200 ticks versus 16 with one. A missing exit failed readback.
174 related and 939 fast tests passed with one known fast skip. Wave 8
keeps its frozen code. A fresh campaign is required for autonomous evidence.

## 2026-12-19 10:39 IST — Wave 8 closed and provider buffer verified offline

All four C0 jobs stalled with zero consumption. Neither treatment built
parallel furnaces. A guarded 24-slot plate provider in a control 206152
copy restored 78 circuit crafts versus zero over 21,600 ticks. The
opt-in buffer passed 135 related tests and 939 fast tests with one known
skip. A fresh disposable campaign is required. No adoption.

## 2026-12-19 10:42 IST — Wave 9 started on Miniship

All four fresh C0 starts at `32e0870b` passed eligibility and zero-counter
checks. Only the buffer arm limits foundation provider capacity. The
first 44 decisions had no pack production or consumption. The frozen
jobs run until their trial limits with a systemd deadline of 11:54 IST.
No deployment or adoption.

## 2026-12-19 11:13 IST — Preserve mall suppliers during science construction

Mall loan selection, promotion and previews now exclude acknowledged
science assemblers from donor capacity. In two Wave 8 reconstructions
using recorded positions, the sole mall circuit supplier was protected
from permanent conversion to pipe. The machine count was projected.
192 related and 939 fast tests passed with one known skip. Wave 9
remains frozen. A fresh runner is needed for campaign evidence.

## 2026-12-19 11:28 IST — Wave 9 closed, Wave 10 testing donor protection

All four Wave 9 jobs stalled and released. Two delivered red to labs,
none consumed science. Both 206152 jobs lacked logistics circuits
despite full dedicated outputs. Four fresh matched C0 trials now
compare donor protection at `890a7a00` against `9fc41d05` for 19 minutes.
Frozen through trial completion with an 11:54 IST systemd deadline.
No adoption or deployment.

## 2026-12-19 11:36 IST — Prevent new plate outlets from feeding a neighboring belt

Fresh foundation outlets now avoid occupied discharge tiles, using
the existing bypass or enabled outlet tunnel when safe. A Wave 9
control 206151 reconstruction delivered iron under an 18-belt circuit
lane without adding a connection. Both blocked outlets deferred when
no bypass was available. 90 related tests and 939 fast tests passed
with one known skip. Requires a fresh runner. Wave 10 remains frozen.

## 2026-12-19 11:40 IST — Keep transport belts facing the right way during ghost recovery

Stale ghost recovery checks and preserves belt headings, leaving unknown
headings and complex belts alone. In the Wave 9 gear-feed reconstruction
the original replacement faced north and disconnected. The fixed one
faced south with both neighbors connected. A changed heading prevented
removal. 147 focused tests and 939 fast tests passed with one known skip.
A fresh runner is needed. No mod change or active campaign restart.

## 2026-12-19 11:54 IST — Wave 10 released and retiring starter tiles protected

All four wall-limited C0 jobs released with zero science or MP4.
Anchor 206151 had 47 retirement conflicts after steel reused an iron
starter site. New steel plans protect those tiles until release. The
recorded 26-tile overlap deferred in replay and became eligible after
release. 151 related tests and 939 fast tests passed, one known skip.
Fresh runner needed. No campaign restart, deployment or adoption.

## 2026-12-19 19:45 IST — Wave 7 follow-up started on Miniship

Wave 11 started four eligible C0 jobs comparing the Wave 7 all-pack
control (3dd01806) with its isolated pumpjack readback fix (7e7cf7bc).
The exact candidate tree passed 17 focused tests and the fast gate
(938 passed, 2 skipped). All four starts had zero pack counters. No
production deployment or adoption. Monitor the frozen cohort to release.

## 2026-12-19 20:08 IST — Optional second furnace on shared science feeds

Added a default-off extension for an existing verified smelter and branch.
In an isolated copy of Wave 7 control 206152, bots built nine ghosts and
the second furnace finished 52 crafts in 24,000 ticks. Both routes stayed
verified in all 41 samples. Design passed 150 focused and 939 fast tests
(one skipped). The Wave 7 pump descendant passed 90 focused and 938 fast
tests (two skipped). This needs a new frozen comparison after Wave 11.
No active runner or mod changed. No adoption.

## 2026-12-19 20:26 IST — Wave 11 closed and pending site conflict fixed

All four fresh C0 jobs stalled. Two delivered red to labs and none made
blue or purple, consumed science or earned MP4. In pulse 206152, an engine
belt blocked nine tiles of the pending plastic source. Dedicated science
now protects the full planned site until dispatch. Both trees passed 61
focused tests, then 939 fast (one skipped) on design and 938 (two skipped)
on the isolated Wave 7 pulse descendant. Terminal occupancy replay found
a clear route only at a higher diagnostic search budget. Compare at the
unchanged runtime budget in fresh C0 jobs. No deployment or adoption.

## 2026-12-19 20:29 IST — Wave 12 launched with eight fresh C0 jobs

Matched Wave 7 pulse control and complete pending site protection.
Verified four eligible zero-counter starts and four queued jobs.
Monitor the frozen unit through release and reconcile all eight.
No deployment or adoption.

## 2026-12-19 20:56 IST — Wider survey for blocked lab feeds

A lab belt with no legal route gets one fresh survey with a 36-tile
margin. The normal margin is 18. Both keep the same search budget,
reservations and belt guards. On a private Wave 11 pulse 206152 copy
both revisions reproduced the plan that bots built from existing stock.
The lab received green by +11,400 ticks. Blue and purple were absent
and consumption stayed zero. Design passed 98 focused and 939 fast
(one skip), the isolated Wave 12 site descendant 94 and 938 (two skips).
Only a new frozen runner will use the change. Wave 12 stays unchanged.

## 2026-12-19 21:10 IST — Protect coal mine belt exits during power hookup

The Wave 12 site 206153 power relay blocked the belt's first turn.
Reserve that tile during mine service and initial coverage. A private
terminal-copy projection reproduced the collision. With replacement
wiring, coverage and stock-funded bot construction, 93 belts completed
and coal reached the last belt by +11,400 ticks. No fresh C0 credit.
Design passed 349 focused and 939 fast (one skip), isolated site branch
283 and 938 (two skips). Only future runners pick up this prevention.
No installed poles were changed in the campaign.

## 2026-12-19 21:20 IST — Keep belt-only science output separate from mall stock

Three released Wave 12 jobs credited iron-stick production to unrelated
chests. The finite order and recursive mall request now exclude confirmed
belt-only machines and clear an unsupported cached source. Both revisions
rejected all three false handoffs in isolated planning replays. Separately,
replaying a past loan on a site 206152 copy led to 11 extra pole crafts
versus zero over 18,000 ticks. Autonomous funding remains unverified.
Design passed 873 focused and 939 fast (one skip), the site descendant
831 and 938 (two skips). Use a new frozen runner. Wave 12 is untouched.

## 2026-12-19 21:50 IST — Standing iron trunk crossings

Wave 12 control 206151 hit a pipe feed while extending its iron belt.
The planner can now use two short tunnels when both span real obstacles
and earlier routes fail. On a released copy, bots built all nine pieces
by +900 ticks and iron arrived by +1,260. Existing belts stayed in place.
Design passed 102 focused and 939 fast tests (one skip), the isolated
site port 88 and 938 (two skips). Use a new frozen runner to test this
in fresh C0. No mod change, deployment or campaign restart.

## 2026-12-19 22:08 IST — Wave 12 closed

All eight eligible C0 jobs stalled. Retained saves confirmed red delivery
in five jobs and green in one. Neither arm made blue or purple, consumed
packs or earned MP4. Strict C7–C9 stayed false. All slots released and
the matched receipt validated. No deployment or adoption.

## 2026-12-19 22:11 IST — Wave 13 launched

The matched mall source trial started at 22:09:50 IST on Miniship.
Four of eight eligible starts verified so far. The remaining two seed
pairs are queued under normal admission. Leave the frozen runners alone.
The unit cutoff is 01:30 IST on 2026-12-20.

## 2026-12-19 22:43 IST — Check both belt approach tiles before refinery siting

Two Wave 13 jobs spent 814 seconds on 165 approaches blocked by one
substation. On a private terminal copy the original choice failed again.
The new planner chose a mirrored six-furnace site and routed 82 belt
actions clear of the mine, block and observed obstacles. No dispatch or
flow verified. Both trees passed 80 focused tests each. Fast tests passed
939 on design and 938 on the isolated port, with one and two skips.
Test in a fresh frozen runner. No restart, mod change or adoption.

## 2026-12-19 22:51 IST — Keep a blocked opening oil row inside its district

Wave 13 control 206153 rejected all eight refinery orientations 33 times.
Using the recorded coal endpoint on a private terminal copy, the fallback
fit four refineries. All seven packets passed collision checks. Factorio
found 436 clear placements and one existing belt. Materials were short,
including 235 pipes. Construction and flow remain unverified. Design passed
119 focused and 939 fast tests (one skip), the isolated port 73 and 938
(two skips). Test with a new frozen runner. No deployment or restart.

## 2026-12-19 23:01 IST — Keep science belts out of mine discovery

Wave 13 mall 206152 linked a second copper mine to an electronic-circuit
iron feed. A terminal copy confirmed both materials on the same belt.
Excluding protected belts recovered the real collector in a reconstructed
survey and routed 51 actions clear of the science line. No build or flow
test. Both versions passed 134 focused tests and seven ownership checks.
Design passed 939 fast tests with one skip, the port 938 with two skips.
Test in a new frozen runner. No mod change or restart.

## 2026-12-19 23:14 IST — Check dedicated row belt exits during siting

Wave 13 control 206154 had 12 refusals where a new pipe row fed an
iron-stick belt on the next tile. The siting check rejected just this
connection across 193 saved plans from 24 jobs. A synthetic routing test
found another site. Both checkouts passed 84 focused tests. Fast tests
passed on design (939, one skip) and the isolated port (938, two skips).
Physical recovery remains unverified. Use a new frozen runner to test.
No active runner, mod or service changed.

## 2026-12-19 23:29 IST — Cross two obstructions with adjacent underground belts

Wave 13 mall 206151 had 23 iron branch placement waits. Only two tiles
were free between crossings. The planner now tries adjacent tunnel pairs
after ordinary relays fail. Native checks distinguish a surface transfer
from an underground pair. On private copies given the same temporary
assembler order, bots built all eight pieces and delivered iron by 2,520
ticks. No iron reached the outlet without the branch. Five invalid links
failed verification. Design passed 118 focused and 939 fast tests, one
skip. The isolated port passed 104 and 938, two skips. Autonomous supply
and downstream science remain untested. Use a new frozen runner to test.
No mod, controller or active campaign changed.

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

## 2026-12-20 00:25 IST — Chest bridge detours verified on a private copy

After a failed L route and surface search, chest bridges can now try a
bounded detour with legal underground crossings. The stage checks the
survey boundary and existing pairs. On the released Wave 14 control
206153 copy, bots installed 130 components from stock. All 127 belt
links verified with no foreign feed or pairing change. With a temporary
source gate adjustment both copies received five circuits in the chest
and neither made a module. Two existing iron outlets fed the original
route. No science or delivery improvement claimed. Design and isolated
site copy passed 87 focused tests each, then 939 and 938 fast tests
with one and two skips. Frozen runs unchanged. For future runners only.

## 2026-12-20 00:33 IST — Prevent side feeds into new chest bridges

Chest-to-chest siting now reserves the discharge tiles of standing
and ghost belts in one survey. Replaying the two recorded Wave 14
control 206153 bridge footprints reproduced all 132 actions and both
iron inlets. With the new routing and the same diagnostic stock gate
on both private copies, the chest held 321 iron plates after 18,000
ticks versus 1,316 on the original route. Both received five advanced
circuits. Previously delivered iron still blocked module production.
Design passed 97 focused and 939 fast tests with one skip. No adoption,
deployment or active runner change. Future runners require the new code.

## 2026-12-20 00:47 IST — Keep bot-fed conversion lines within supply range

Fresh promoted lines with all inputs delivered by robots now prefer a
clear site where the source network covers the final requesters, output
and assemblers. On private copies of Wave 14 entry 206152, bots rebuilt
the same 104 components with the same requests and gate. The covered
row crafted 71 advanced circuits in 27,000 ticks versus zero at the
original site. Network stock reached 80 versus 21. Neither copy built
a roboport. Design and isolated site code each passed 96 focused tests,
then 939 and 938 fast tests with one and two skips. Diagnostic only.
Future runners need the new code. No active campaign or mod changed.

## 2026-12-20 01:07 IST — Keep shared mall output off unrelated belts

New chest bridges filter the loading inserter to the declared ingredient.
In private 28,800-tick replays of Wave 14 entry 206154, both cases
delivered 105 circuits. The filter prevented 85 misplaced poles and bots
installed eight pending poles versus zero. Only a separate two-pole
extension powered the target, which still completed no crafts. Design
and isolated site code passed 208 and 188 focused tests, then 939 and
938 fast tests with one and two skips. Diagnostic only. Future fresh
runners require the matching executor and a mod reload. No deployment,
adoption or frozen campaign change.

## 2026-12-20 01:26 IST — Reserve refinery growth when siting belt consumers

Automatic belt-fed conversion lines now respect their episode's saved
refinery growth tiles and leave space for an inserter. In a private
Wave 14 control 206151 replay, the original module row used 30 reserved
tiles. The new row used none and both rebuilt feeds cleared the iron
extension. A separate four-pole bridge powered the row. In a further
funded test, all six new furnaces crafted. The old provider still held
3,356 plates during bot removal and the row made no modules. Design and
isolated site code passed 142 and 136 focused tests, then 939 and 938
fast tests with one and two skips. Diagnostic only. Fresh runners need
the new Python code. No mod change, deployment or adoption.

## 2026-12-20 01:28 IST — Wave 14 closed on Miniship

Eight eligible starts released. Six stalls and two entry wall timeouts.
Terminal saves showed four red producers and two green. Two runs
delivered red and one delivered green to a lab. No blue, purple, pack
consumption, research units or strict C7 through C9. The completed
automatic receipt validated. No observed approach rejection across
172 sampled surveys. No adoption, restart, deployment or successor.

## 2026-12-20 16:09 IST — Recover funded lanes on an existing lab grid

The incremental menu now preserves the owned lane order, verifies funding
and exposes the upstream repair when a source fails. On a private Wave 7
control 206152 copy, a scripted dispatch of the recovered 250 ghosts led
to 17 sets consumed in 30,000 ticks versus zero passive. No autonomous
choice or fresh C0 credit. Focused and fast suites passed. Use a fresh
runner for evaluation. No deployment or campaign changes.

## 2026-12-20 16:09 IST — Check conversion feeders before building the row

Belt-fed conversions with refinery reservations plan and validate both the
row and its feeders together. A reconstruction from Wave 14 control 206151
cleared the reserved footprint with 20 row and 160 bridge actions. This is
a planner check only. The combined focused suites passed 313 tests and the
fast gate passed with one skip. A fresh runner is required. No mod change.

## 2026-12-20 17:42 IST — Modular science starts

The opt-in Wave 7 variant sizes new intermediate rows against shared
plate capacity. Five reconstructed menus kept all 19 original options
and added two engine-unit choices. Construction and research gains remain
unverified. Focused tests passed 263/263. The fast gate passed 939 with
one skip. Evaluation requires a fresh runner with the variant enabled.
No deployment or campaign change.

## 2026-12-20 22:12 IST — Modular science campaign running on Miniship

Both arms of seed 206152 started eligible from the same C0 with zero
pack counters on ecfb9730. The 18 validation jobs count toward the
requested 40 control and 40 modular runs. The remaining 62 require
validation clearance. Existing host admission and closeout stay in place.
No results or adoption yet.

## 2026-12-21 05:02 IST — Miniship automatic throughput tuning

Miniship now holds at 42 normalized p95 UPS and requires 44 for growth.
The p98 floor and safety limits are unchanged. Six replay samples held
12 slots. At 05:02:40 IST the live scheduler and gate both reported 12
with 3,476 actual total UPS. At 95.2°C the scheduler held further growth.
This was a live host configuration change. No restart or deployment.

## 2026-12-21 05:12 IST — Miniship thermal headroom

The live scheduler now allows growth below 95.5°C in balanced and
performance modes. The 96°C soft and 97°C hard limits remain in place.
Seven recorded 12-world readings qualified for a trial on replay.
The live gate dropped to 15 on low UPS with 16 running. No restart.

## 2026-12-21 05:34 IST — Prevent repeated slot cuts while worlds finish

The scheduler now waits for settling and fresh UPS readings at or below
the reduced target. A 20-sample replay ended at 14 slots versus eight.
48 scheduler tests passed. Fast gate passed with one skip. Miniship
returned to 12 active via a one-time bump. Scheduler deployment and
matching dashboard refresh await an idle campaign boundary.

## 2026-12-21 05:56 IST — Preserve the first UPS reduction

The staged scheduler distinguishes a prior UPS cut from other cooldowns.
All 49 scheduler and 32 private dashboard tests passed. Fast gate passed
with one skip. Replay still ended at 14 slots versus eight. Deployment
awaits release of the active modular cohort.

## 2026-12-21 08:34 IST — Keep the first science draw across construction waits

Miniship released 80/80 stalled modular trials. Strict C6 was 30/40 control
and 19/40 modular. No consumption or MP4. Deployed scheduler ade81079 and
refreshed private controls after release. The opt-in draft booking preserved
1/12 circuit per second on a reconstructed 206156 retry. Focused tests
passed 52/52, fast 939 passed and one skipped. Test in new frozen runners
only. No mod change or adoption.

## 2026-12-21 12:24 IST — Reuse and place scarce roboports

26/80 released modular jobs ended with one roboport outstanding. Added
opt-in native coverage checks and first-hop area planning. Across 35 offline
layouts the first port covered 2,046 pending positions versus 1,861, with
32.8% more modeled new area. Focused 178 passed, fast 939 passed and one
skipped. Use fresh frozen runners for comparison. No mod or live changes.

## 2026-12-21 12:32 IST — Reduce roboport overlap

The opt-in planner now rejects increases in overlap with built ports and
uses pending work only to break ties after checking planned ports. In 35
offline construction cases, shared area fell from 72.3% to 60.8% against
the original sites. The first port covered 1,772 pending positions versus
1,861. Focused 181 passed, fast 939 passed and one skipped. Verify total
ports spent in fresh frozen runners. No deployment or mod change.

## 2026-12-21 12:50 IST — Widen connected roboport spacing

The opt-in planner uses the 50-tile link limit on each axis and allows
additional funded medium poles. In an isolated Factorio 2.1.26 benchmark,
bots powered and joined a diagonal port with ten relays and built a remote
chest. Overlap fell in 35/35 offline cases, from 60.8% to 44.8% overall.
Estimated medium poles rose from 173 to 287. Focused 209 passed, fast 939
passed and one skipped. Use fresh frozen runners only. No mod changes.

## 2026-12-21 13:06 IST — Share ports across plans and minimize logistics overlap

The opt-in planner groups pending positions, checks alternate anchors on
the same network and prefers covered science sites. Replaying 35 independent
layouts covered 2,253 positions with 38 new ports versus 50 at 535dd2c6.
New logistics overlap fell from 1,103 tiles to zero. On a disposable native
map bots served two distant targets with one shared port. Focused 311 passed,
fast 939 passed and one skipped. Fresh frozen runners only. No mod change.

## 2026-12-21 13:25 IST — Verify chest coverage and leave room for mall growth

Area planning now checks native logistics before new chest dispatch and
uses future mall chest locations to break placement ties. In the 206176
reconstruction one lower port replaced two while retaining all 47 chest
sites. On a clean Factorio map bots built the proposed port, 10 poles and
14 local chests. All five requesters received five plates each. Focused
554 passed, fast 939 passed and one skipped. Opt-in on fresh runners only.
No deployment, mod change or campaign restart.

## 2026-12-21 13:35 IST — Explicit control subsets for fresh C0 discovery

The scheduler can freeze a declared subset of controls while retaining
all treatment seeds and rotating first position within pairs. Existing
balanced assignments retain their complete-block checks. Scheduler 105
passed, fast 939 passed and one skipped. Future freezes only. No host
scheduler, installed mod or running campaign change.

## 2026-12-21 13:45 IST — Forecast routed science construction

The 30-area/10-direct comparison is queued behind recovery at 4bfbdccd.
A separate opt-in forecast prices complete feeds before saving a new row,
credits stock once and protects expansion space. Focused 81 passed, fast
939 passed and one skipped. Requires a future runner with the forecast
variant. No in-flight experiment or installed mod changed.

## 2026-12-21 13:48 IST — Post-MP4 processing-unit preview

Offline six-AM2 layout uses the standard acid header, checks all new chest
sites and protects separate direct circuit inlets. Theoretical output is
27/min. Focused 25 passed and one skipped, fast 939 passed and one skipped.
No runtime dispatch, mod deployment or restart. Live throughput unverified.

## 2026-12-21 15:35 IST — Backfill independent cohort queues

New regression coordinators can fill vacant slots while earlier runs finish.
Strict dependencies and host limits still apply. A copied 40-job queue
reserved seven slots alongside four existing runs under an eleven-slot cap.
168 focused tests passed, fast 939 passed and one skipped. Future freezes
only. No live campaign or service changed.

## 2026-12-21 23:54 IST — Controller notifications for the initiating thread

Enqueue requires a responsible thread and captures it automatically in T3.
The controller sends a short ping after physical closeout. 128 focused cases
passed, fast 939 passed and one skipped. Upgrade the single Miniship timer
and retain its private state. No campaign, Factorio or mod restart.

## 2026-12-22 01:03 IST — Expandable science production trials

Nine forecast variants cover mall orders, steel, powered rows, splitters,
logistics and one science set/s. See docs/rl/Laya_Science_Expansion.md.
474 focused cases and 939 fast tests passed with one fast skip. Offline
only. Use a new disposable freeze for comparisons. Nothing deployed.

## 2026-12-22 01:05 IST — Explain progress watchdog stops

Forecast 206155 still made blue with no consumption. Terminal summaries
now separate science flow from credited progress and show repeated
outcomes and sampled stock. 177 focused cases passed, fast 939 passed
and one skipped. Timer unchanged. Future runner freezes only.

## 2026-12-22 01:12 IST — Protect science row growth across planners

Compact layout reserves future machine positions for lab, pole and
roboport routing and avoids shared mall power sites. Offline crossing
replay and 235 focused tests passed, fast 939 passed with one skip.
See Laya_Science_Expansion.md for the 206157 evidence gap. New freezes only.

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
