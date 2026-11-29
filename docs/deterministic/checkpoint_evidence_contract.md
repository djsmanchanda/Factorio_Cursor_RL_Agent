<!-- Path: docs/deterministic/checkpoint_evidence_contract.md | Purpose: Define sampled strict checkpoint evidence and restart provenance. -->

# Checkpoint evidence and sampling

Current predicate versions (`MILESTONE_VERSIONS` in `orchestrator/checkpoint_milestones.py`; predicate text in the [checkpoint fleet table](checkpoint_fleet.md#default-timeline)):

| ID | Version | Role |
|---|---|---|
| `C0` | `c0-v1` | Primary |
| `C1` | `c1-v1` | Primary |
| `C2` | `c2-v1` | Primary |
| `C3` | `c3-v1` | Primary |
| `C4` | `c4-v1` | Primary |
| `C5` | `c5-v4` | Primary |
| `C6a` | `c6a-v1` | Secondary measure, not a primary pass/fail endpoint |
| `C6` | `c6-v4` | Primary |
| `C7` | `c7-v1` | Primary |
| `C8` | `c8-v1` | Primary |
| `C9` | `c9-v2` | Primary (goal) |

Frozen evidence names its own versions (`inherited_start.predicates[*].version`); read them there rather than from this table. The dated paragraphs below record how each version arrived.

2026-11-29 08:37 IST. `c9-v2` requires a measured baseline below level 4. The
restart importer accepts `c9-v1` bundles with C9 unreached. A `c9-v1` completion
latch requires a fresh evaluation under the current definition.

`checkpoint-sampling-v2-adjacent-exact-dedup` identifies future rows: exact adjacent equal snapshots collapse to their first object, including equal newly allocated objects; changed same-tick samples remain. Current historical predicate versions are unchanged. Current status, first observed earned transition, inherited baseline and optional explicit proxy phase are distinct. A failed poll makes current status unavailable and establishes a gap; it cannot create an earned transition or consumer delta across that gap. Inherited status is never an earned event. Version 1 restart bundles preserve latches but have unknown origin and gap history; no earned event is inferred from them.

The accumulator retains the first failed-to-passed observed event per checkpoint, first sampled positive consumer delta per unit and observed recipe generation, inherited baseline predicates, last successful status/tick, active consumer identities and counters, generation numbers, failed-poll count, and the latest 100 generation/gap boundaries (with a dropped count). Active identities, first consumer events, and generation identities each have a 256-unit bound; generation identities are evicted in insertion order after that bound, so identity after eviction is unknown. This is not complete episode history. Retarget, disappearance, replacement, counter reset, a regressing or missing tick, absent consumer telemetry and failed polls establish boundaries. A same-unit same-recipe sampled increase does not prove there was no unseen retarget; it is sampled evidence only. Logistics chests and invalid counters are excluded. Generic consumers, exact productivity-module recipe consumption, and research are separate facts.

The current bounded 20-sample projection retains adjacent positive-tick plastic counter changes, including flat intervals and recovery. There is no specified maximum gap or required rate, so continuity and coverage remain unknown even across 120 game seconds. No new C5 predicate is claimed. Historical c5-v1 remains sample sensitive. Historical c6-v3 remains available independently: its retained-history calculation can bridge a failed poll because failure markers are not snapshots; its result is not corrected evidence of uninterrupted consumer observation. The accumulator's consumer delta never bridges a recorded failure or missing telemetry. Neither establishes unseen continuity. Proxy phase is null unless explicitly supplied by the caller and is never inferred from strict reached flags.

Since 16 November 2026 (owner decision) the default C5 is `c5-v2`, "plastic made at the planned rate": after the first sample with positive force plastic production, 30 game seconds are skipped, then a window of at least 30 game seconds between two settled samples must measure at least 75% of the planned target. The target is not invented by the predicate: the ops runner declares its status-board `plastic-bar` `required_per_s` in the game (`storage.laya_planned_rates`, with the game tick and a source string) and the observer reads it back; without a declaration C5 is unknown. Evidence records the target, installed plant capacity, measured rate, window ticks and both ratios. C5 is historical, so a full output chest does not retract it. Since 17 November 2026 `checkpoint_evidence.bounded_history` keeps the newest 20 samples and puts C5's ledger (`c5_ledger`: the C5 fold over every trimmed sample, a few ticks, counters, targets and windows) on the oldest one; C5 over the bounded history then equals C5 over the full history at every observation, at any sampling density and across restart bundles (`tests/test_c5_bounded_exactness.py`). Restart bundles carry the ledger as an optional snapshot field; older bundles import unchanged. This C5 is `c5-v4`: it equals `c5-v3` except that no window spans a game-clock regression (a reloaded save), and a bundle that reached C5 under `c5-v1`, `c5-v2` or `c5-v3` re-earns it. `c5-v1` stays importable for old evidence; readers carry `predicate_versions` and must not pool v1 and v2 counts. Sub-milestone `C6a` (`c6a-v1`, between C5 and C6) passes when a non-chest assembler whose recipe takes plastic-bar crafts after the baseline, counted per machine as `c6-v3` counts advanced-circuit consumers. Evidence states and restart bundles written before C6a remain valid; a bundle that reached C5 under `c5-v1` has C5 dropped from `reached` on import (recorded as `reearned` / `strict_reearned`) and must earn it again.

Restart version 2 carries the accumulator and preflights it before installing sidecars. Future frozen runners must use this source and explicitly pass proxy phase when available. These are source contracts, not live or cohort results.

## Version 3 invocation transfer

Restart bundles now include the exact episode-owned operation invocation directory.
New journals record the episode explicitly; older local journals retain their
directory scope. Import validates names, scope, payload shape and digests before
installing any sidecars, then flushes files and their directory entries. Unknown
or interrupted dispatch remains unknown and fences subsequent session operations,
constructor maintenance and direct invocation submissions. Returned submissions
and empty pre-dispatch records do not fence. Failed writes roll back installed
files; symlinks cannot change journal ownership.

Version 1 and 2 imports install an unknown-provenance marker. Re-exporting that
state preserves the marker; it does not prove the absence of an earlier dispatch.
Correlated readback is required before configuration uncertainty can be cleared.
The existing 256-file and 16 MiB transfer bounds still apply; overflow refuses
export/import rather than omitting journals. This is a bounded uncertainty
fence, not full controller or loan restart equivalence. Background submissions outside the selected invocation journal remain separate
acceptance work. Runtime manifests retain their own immutable startup checks.

## Version 4 loan gate retry transfer

Version 4 adds the bounded episode-owned loan gate retry file (256 records,
256 KiB). Charges are flushed to disk and their directory entries before
configuration dispatch. A charge remains spent if dispatch or receipt observation
fails; invocation uncertainty independently fences further work. Reopening the
actual session constructor does not reset the budget. The key includes the
cell, lender, borrower, loan demand and step demand, while changes to a
configuration group's encoded craft baseline do not create a new budget.

The three-refresh limit and fed-cell/mismatched-readback requirements are
unchanged. Same or regressing ticks and missing or regressing craft counts
cannot charge or replenish it. Observed craft advancement above the durable
high-water mark resets the attempt count while retaining the last charged tick.
A missing historical budget starts unknown; it waits for observed advancement.
A newly proposed loan can initialize a known budget before initial configuration.
Unscoped callers cannot issue gate refreshes. This preserves safe refusal when
no episode-owned durable state can be established.

Version 1–3 imports create an unknown retry-provenance file; version 1–2
imports also retain the existing invocation-uncertainty marker. Re-export does
not upgrade either provenance claim. Payload/scope/type/digest validation and
all import preflight complete before installing any sidecar. File and directory
flush failures stop dispatch. The single-runner ownership rule still applies;
this file is not a multi-writer coordinator. The separate ops-generation
checkpoint path also captures this exact episode-owned file instead of the
retired Python attempt dictionary; its existing source-hash checks still refuse
old incompatible generations.

This contract covers bounded retry conservation in offline fixtures. It does
not prove full loan/controller restart equivalence, machine identity continuity,
correlated configuration readback, delivery, or live efficacy. A reviewed new
frozen runner is required for future use; no runtime action was performed.

The separate ops-generation capture now transfers the exact episode-owned
invocation directory through its own context path. Restore validates the bounded
journal, ownership, record semantics and digests alongside the complete context
before installing files, and flushes installed files and directory entries.
Empty and returned records remain clear; interrupted and legacy-unknown records
continue to fence a fresh session. Existing source-hash compatibility still
requires explicit migration for older generations. This does not transfer the
acceptance accumulator or establish live restart equivalence.

Since 19 November 2026 the default C6 is `c6-v4`: `c6-v3`'s machine-pair rule plus a durable consumer-product leg. The observer reads the force production counter of `productivity-module` (`C6_CONSUMER_PRODUCTS`) beside plastic and advanced circuits, and a rise since the baseline proves an advanced-circuit-consuming machine crafted, however briefly it held the recipe. c6-v3 never saw a finite borrowed-cell batch: the cell is restored in 2-3k ticks, strict samples are 10-15k ticks apart (laya-ac-consumer-75-20261119: modules made in 5 runs, C6 0). Snapshots without the counter fall back to the machine leg unchanged; evidence carries `consumer_product_deltas`.

## Native victory ladder (`victory-ladder-v1`)

C9 (`mining-productivity-4`) is the last strict checkpoint; it is not victory.
`orchestrator/victory_progress.py` measures Factorio's own victory and a ladder
toward it beside C0–C9, never inside `DEFAULT_MILESTONES`. The rules come from
the private 2.1.25 runtime's shipped scripts. Both the freeplay scenario
(training saves) and the sandbox scenario (cohort saves) load one victory
script:

- **Space Age active** (`core/lualib/space-finish-script.lua`): the force wins
  when its space platform reaches `victory_location`, which defaults to
  `solar-system-edge`. The script checks this on
  `on_space_platform_changed_state` and records it in
  `storage.space_finish_script.finished[force]`. A rocket launch is not victory.
- **Space Age inactive** (`core/lualib/silo-script.lua`): the force's first
  `on_rocket_launched` is victory, recorded in
  `storage.silo_script.finished[force]`.

The live observer reads one force-scoped survey into `FactorySnapshot.victory`.
It contains the ladder technologies, `rockets_launched`, platform locations,
both scenario records with `no_victory`, and `game.finished`.

| Rung | Fact |
| --- | --- |
| V1 | `rocket-silo` researched |
| V2 | `rockets_launched >= 1` |
| V3 | `space-platform` researched (trigger: create-space-platform) |
| V4 | `space-science-pack` researched (trigger: build asteroid-collector) |
| V5 | any `planet-discovery-{vulcanus,fulgora,gleba}` researched |
| V6 | `metallurgic-science-pack` researched (trigger: craft tungsten-plate) |
| V7 | `electromagnetic-science-pack` researched (trigger: craft supercapacitor) |
| V8 | `agricultural-science-pack` researched (trigger: craft 100 bioflux) |
| V9 | `cryogenic-science-pack` researched (trigger: craft cryogenic-plant) |
| V10 | `stellar-discovery-solar-system-edge` researched |
| VICTORY | the scenario script's own win record |

Without Space Age the ladder is V1, V2 and VICTORY. Rungs follow the
technology tree's partial order. A run may reach some rungs before C9.
Each script records a win on the same event that tests the condition, so the
record supplies the victory status. If the scenario has no recognized record, the status is unknown and the physical condition is reported separately. With `no_victory`, a
platform at the edge reports `condition_met: true`, but VICTORY fails.

Each rung reports three values: `now` (the latest sample), `inherited`
(already passing at the run's baseline) and `earned` (failed at the baseline
and passing in a later retained sample). Earned rungs carry an
`after_tick`/`by_tick` window. The following cases stay unknown, never failed:

- a failed read;
- a baseline from before this survey, such as an older restart bundle;
- a changed mod set.

If a transition ends at or before a restored segment's load tick, the runner marks that rung inherited. If the load falls strictly inside the observed transition window, segment attribution is unknown. The evidence accumulator retains the original window.

The block appears as `_contract.victory` for both the runner and the strict
sidecar. It also appears as `summary.milestones.victory` and as a
`victory=… ladder_now=… ladder_earned=…` token on the runner's SUMMARY line.
Restart bundles carry the survey as an optional snapshot field, and older
bundles still import.

`tools/victory_engine_probe.py` reproduces the engine evidence on scratch
worlds that use shipped mods only. Its replies are stored in
`tests/fixtures/victory_survey_2125.json` and replayed by
`tests/test_victory_progress.py`. The probe sets up some states by script
(research, platform location, silo parts). The victory scripts, launch counts
and saves run natively.
