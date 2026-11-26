<!-- Path: docs/rl/Laya_Current_Handoff.md | Purpose: Route resumption to the latest dated evidence for each Laya runtime without stale lifecycle instructions. -->

# Laya current evidence index

## Current state (2026-11-27 IST)

- **`main` is `53fce7f3`** (2026-11-25): the Laya runtime and scale-up work are integrated. Runs stage three runtime mods
  (`factorio_cursor_rl_agent`, `factorio_laya_agent`, `factorio_training_lab`; mod set `three-mod-v1`) on Factorio
  2.1.24 (build 87808).
- **Frontier:** strict C6 is reached on disposable worlds; strict C7 has not yet been observed (0/66 on the placed-rung
  ladder cohort, 0/5 on the 2026-11-22 C0 observations, 0/18 ever and final in `laya-main-c7-val-18-20261126` from the
  three-mod `c6-v4` checkpoint `laya-2da8a83598894173821764ae6724ec61`). The goal is C9, `mining-productivity-4`
  ([milestone table](Laya_Clean_Runner.md#objectives-and-acceptance)).
- **C6-origin validation (terminal):** `laya-main-c7-val-18-20261126` reloaded C6 checkpoint
  `laya-2da8a83598894173821764ae6724ec61` (`6724ec61`, captured by `laya-main-c6-capture-8-20261126` with all three mods)
  for all 18 jobs: three arms on `23a17d58` (ladder control, post-AC finite batch, plus fast loan poll). 18/18 completed,
  all stalled; strict C7 0/18 ever and 0/18 final.
- **C7 fixes under validation (as of 2026-11-27 03:54 IST):** `3c177de0` (post-AC mall overflow, sulfur packet priority,
  standing producer protection, pinned prerequisite loans, batched borrow survey) runs as
  `laya-main-majorfix-val-18-20261127` from the same C6 checkpoint, three arms against the `23a17d58` post-AC control;
  it is in progress (13/18 completed, 5 running). The 132-job continuation `laya-main-majorfix-132-20261127` is queued
  behind stage 1 and its validation gate. No result is recorded yet.
- **Modernization:** branch `feat/rl-modernization-20261127` holds Wave 0A `b7a7638a`, Wave 0B `82dd7e8e` and Wave 0C
  (docs and contracts); it is not merged to `main`.
- **Cohort sizing (user rule, 2026-11-27):** 2 arms → 120 jobs, 3 arms → 150 (18-job validation + 132 continuation),
  4 arms → 180, 5 arms → 200. See the [host scheduler](Laya_Host_Scheduler.md) and [variant rules](laya_variants/README.md).
- Before acting, check `systemctl --user list-units 'laya-*'` and each active campaign's deadline. Never edit, redeploy
  or restart under an active campaign; this section is a snapshot, not a liveness guarantee.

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
