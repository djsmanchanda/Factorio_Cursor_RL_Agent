<!-- Path: docs/deterministic/checkpoint_fleet.md | Purpose: Define concurrent deterministic checkpoint regression runs and promotion. -->

# Deterministic checkpoint fleet

## Purpose and boundary

The checkpoint fleet shortens deterministic regression feedback by starting
isolated Nauvis/player runs from several proven timeline positions. A run from
checkpoint `Ci` passes its core test when it reaches `Ci+1`; it may continue to
`Ci+2` and beyond. These segment results do not erase or replace complete
checkpoint-zero evidence.

Every active lane owns one Factorio server, one Python runner, one state root,
one save, one mod copy, one script-output tree, one log tree, one RCON secret,
and unique game/RCON ports. Lanes never share a command channel or writable
runtime state. The fleet uses at most eight active servers and one Nauvis
runner per server. RL training workers remain a separate runtime.

## Default timeline

The ordered registry (`DEFAULT_MILESTONES`; versions exported as
`MILESTONE_VERSIONS` and checked against this table by
`tests/test_milestone_version_docs.py`) holds these versioned predicates:

| ID | Version | Predicate |
|---|---|---|
| `C0` | `c0-v1` | Canonical tracked base input is verified. |
| `C1` | `c1-v1` | Required plate starters are healthy and at least four mall assemblers work, including iron gears and copper cable. |
| `C2` | `c2-v1` | Opening iron and copper districts produce and deliver output; their temporary starters are absent. |
| `C3` | `c3-v1` | The opening stone-brick district produces and delivers output; its temporary starter is absent. |
| `C4` | `c4-v1` | New plastic production and provider delivery are observed. |
| `C5` | `c5-v4` | Plastic made at the planned rate: after the first positive plastic sample and a 30-second settle, a window of at least 30 game seconds measures at least 75% of the runner-declared target. Without a declared target C5 is unknown. See the [evidence contract](checkpoint_evidence_contract.md). |
| `C6a` | `c6a-v1` | Secondary measure between C5 and C6: a non-chest machine whose recipe takes plastic crafts after the baseline. It is not a primary pass/fail endpoint. |
| `C6` | `c6-v4` | Advanced circuits are newly produced, and a non-chest machine crafts with them (or a consumer product such as `productivity-module` is newly made). |
| `C7` | `c7-v1` | Chemical science packs are newly produced and labs consume them (force pack statistics; labs present). |
| `C8` | `c8-v1` | Production science packs are newly produced and labs consume them. |
| `C9` | `c9-v2` | `mining-productivity-4` was incomplete at the baseline and is complete now (in Space Age, level 4 of the repeatable `mining-productivity-3`), and red, green, blue and purple packs were all made and consumed this run. `c9-v1` omitted the baseline level, so an origin that already completed level 4 earned C9 from any four-pack research. |

Versions here describe current source. A frozen run's evidence carries its own
(`milestone_evidence.inherited_start.predicates[*].version`); read them there.
Cohorts frozen before 2026-11-17 may carry the dropped `c1-v2` or the
plastic-startup C5 that an earlier revision of this table described.

C7-C9 read one force-wide science observation. A failed read, a missing baseline or any
recycler on the surface (an alternate pack consumer) makes them unknown, never failed.

Stable checkpoint IDs are independent of display order. An inserted checkpoint
such as `C1a` creates a new registry version and explicit order
`C1 -> C1a -> C2`; it does not rename bundles or rewrite historical results.
Predicates consume structured observations and distinguish unknown evidence
from a failed condition. Log substrings are not acceptance signals.

The live foundation census uses the episode's persisted bootstrap replacement
sites, with an exact real electric furnace, surface and force match. Empty or
never-fed furnaces count structurally; ghosts, absent machines, pioneers and
neighboring districts cannot fill their sites. Without episode ownership or
its ledger directory, foundation evidence is unknown. An existing ledger with
no district record measures no owned foundation for that recipe. Duplicate
ownership or incomplete telemetry is an observation error, not a measured zero.

Foundation observations retain district identity/revision, entity unit numbers,
positions, statuses and `products_finished` through snapshot normalization and
C2/C3 result evidence, including failed checks.
`output_count` sums lifetime crafts of the **currently present owned entities**;
removing or replacing a furnace can reduce it. It is not a rate or a monotonic
district-wide history. `working_count` records machines working at that sample.
The existing v1 `producing`/health predicates retain their semantics; correcting
the census does not establish sustained service or change their versions.
Historical aggregate receipts lack the entity data needed to reconstruct this
census and must retain their original results.

## Run and result semantics

Each suite pins its candidate commit, mission, Factorio version, registry
version, and exact checkpoint generations when it enters the queue. A run has
separate lineage, suite, and attempt identities so episode-scoped durable state
can resume without reusing result or helper identities.

- Reaching `Ci+1` records one tick.
- Reaching `Ci+2` records two ticks and makes a middle lane reclaimable when
  another test is waiting.
- A run continues while capacity is free. A later failure appends an `X` and
  its reason without removing earlier ticks.
- `C0` records every checkpoint crossed. `C0` and the current frontier run
  continue until mission completion, failure, or explicit stop.
- Terminal evidence retains the final 100 runner-log lines.
- Incompatible checkpoints, infrastructure errors, cancellations, functional
  failures, and performance timeouts remain distinct even when the compact UI
  renders a tick, warning, or cross.

For each transition, timing uses the latest twenty successful canonical runs
with the same predicate and Factorio versions. Ad-hoc, cancelled,
incompatible, and infrastructure-failed attempts are excluded. After at least
three samples, a trimmed-average duration multiplied by 2.5 is the slow
threshold. A slow run shows a warning. When work is queued it may end as a
performance timeout; otherwise it continues and an eventual pass retains both
the tick and warning.

## Queue policy

The scheduler has no commit-count limit and an eight-lane active cap. It
prioritizes:

1. the newest commit's `C0` and frontier lanes;
2. explicit checkpoint verification;
3. previously queued lanes;
4. newest-suite middle lanes;
5. ordinary ad-hoc attempts.

One newest-suite middle lane receives a reserved dispatch after every five
ordinary starts. A verification request which waits through five available
slot assignments becomes the highest-priority next dispatch. Active endpoint
runs are never automatically killed. Double-ticked middle runs are the first
automatic reclaim candidates. Operators may remove an individual queued lane,
stop an active lane, or release older-commit runs explicitly.

A persistent user service watches the checked-out branch. Each new descendant
commit enqueues the default suite exactly once when automatic runs are enabled.
Branch switches, history rewrites, and dirty working-tree edits do not trigger
automatic suites. Scheduling can be paused without terminating active lanes.

## Checkpoint bundles and promotion

A runnable checkpoint is an atomic, hashed bundle of the world save, Lua
storage, episode manifest, mission state, material reservations, bootstrap
district/work ledgers, oil transactions, and every registered durable sidecar.
Capture quiesces the controller, saves Factorio at a known tick, copies the
paired sidecars, verifies the bundle, then resumes or ends the lane. A world ZIP
alone is not a checkpoint.

Creator provenance remains immutable. A derived attempt manifest records the
candidate code, mod and dependency identities separately. Versioned sidecar and
Lua-storage migrations run before functional scoring; unsupported input is
`incompatible`, not a planner regression.

Checkpoint defaults are manual pointers to immutable generations:

- a `C0`-origin save may become a normal checkpoint candidate;
- a run which began at the then-current frontier may create the next
  provisional `Cn*` checkpoint;
- a starred checkpoint is replaced by a `C0`-origin generation before losing
  its star;
- an ad-hoc recent-save start never silently changes canonical results;
- a creator more than ten ancestor commits behind the selected candidate is
  highlighted; divergent and unavailable provenance are separate warnings.

Before changing a default, the console runs one matched verification pair from
the current and proposed inputs with the same code, mission, Factorio and
predicate versions. Both must load, reconcile, preserve hard invariants, and
reach the successor; layout equality is not required. A mismatch keeps the
current pointer and exposes evidence.

## Retention and naming

Each checkpoint origin, including sub-checkpoints, retains its newest twenty
rolling bundles across commits. Current/provisional defaults, manual pins,
verification inputs, and active-run inputs are protected from collection.
Capture occurs every five minutes and at milestone crossings and terminal
failure.

Readable names follow
`checkpoint3_a1b2c3d4_09_15_02pm_s07`, with a collision suffix when needed.
The provisional star is metadata, never a literal wildcard in a path. All
generated saves and fleet state remain outside the repository or ignored;
only the canonical base save is tracked.

## Helper and Operations Console

The helper is fleet-selected instead of runner-global. Default suites enable
one helper on the frontier lane for every candidate commit. Custom suites can
select any lane. A middle failure before its second tick exposes **Restart with
helper** using the same original input. Helper data, reports, manifests,
inventory endpoints, and comparison history are lane-scoped.

The console provides **Run default**, **Custom run**, **Verify checkpoint**,
**Pause scheduling**, and **Auto-run commits**, plus queue removal, per-run
stop/retry/helper/log controls and a bottom promotion panel. The main
view is a checkpoint-by-commit matrix. Commit ranking prefers the longest
contiguous failure-free prefix, fewer intermediate failures, furthest progress,
more double ticks, fewer slow warnings, then normalized speed. A separate table
shows the last ten frontier runs with provenance, outcome, reason, helper link,
and final log excerpt.

Responsive layout uses wide, medium, and narrow modes. At partial desktop
width the matrix becomes full-width ahead of selected-run controls and logs;
small screens keep readable cells in a horizontally scrollable matrix rather
than compressing them.

Custom mission overrides are deliberately bounded to `produce:<item>` or
`research:<technology>` and are stored with the pinned suite inputs. Arbitrary
commands are rejected. One-off inputs must resolve to a catalog generation or
coordinator-listed candidate; a typed filesystem path cannot bypass the
catalog.

## Evidence and activation

Offline schema/unit tests prove only contracts. Acceptance proceeds through a
fake-manager fleet integration, live capture/reload of one checkpoint, matched
old/new-code replay, multi-server isolation, and finally a bounded eight-server
capacity probe. No checkpoint segment counts as a fresh end-to-end acceptance
run. Python changes require the fleet coordinator, affected runners, and
Operations Console to restart. Lua changes require deployment and restart of
each affected Factorio lane; GUI synchronization is separate and occurs only
when a GUI client will join.


## Scoped production evidence (2026-11-17)

Live C4/C6 production facts use `force-surface-item-input-v1`: the selected
force's `get_item_production_statistics(surface).get_input_count(item)`, in
item units. A machine's lifetime `products_finished` counter is not a per-recipe
production total. Assigning or removing a recipe must neither manufacture nor
erase item output. Provider inventory and adjacent same-recipe consumer crafts
remain separate facts; C6's consumer rule and predicate versions are unchanged.

Each production counter records its basis, force/surface names and indices,
query tick and sampled generation. The session, strict sidecar and checkpoint
monitor carry generations across samples; observed count regressions, scope
changes or clock rollback break comparison with the original baseline. The
generation survives bounded-history eviction and restart serialization. A missing,
malformed or legacy fact after scoped telemetry retains its last provenance with
an unavailable count and breaks the generation once for that interval; it cannot
erase a previously observed boundary. This state is carried even when all valid
samples have been evicted or the unavailable interval crosses a restart. A reset
that overtakes the previous count between polls cannot be detected; these are
sampled totals, not proof of uninterrupted production or selected-source delivery.

Older restart bundles remain readable and retain their original counters on
re-export. A modern item counter cannot be compared with a legacy machine-total
baseline: that production leg is unknown, with an explicit reason, until a new
measurement establishes a compatible baseline. No dispatch fence is changed or
baseline silently rebased. Existing reached latches remain historical records;
this repair does not retroactively certify old C6 results. Compare frozen
instrument identities as well as predicate versions, and retain the production
basis in reports. A fresh strict sidecar on a restored world establishes a new
measurement baseline without changing the restored controller or safety state.
