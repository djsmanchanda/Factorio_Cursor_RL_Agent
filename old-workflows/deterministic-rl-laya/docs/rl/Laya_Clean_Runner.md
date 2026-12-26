<!-- Path: docs/rl/Laya_Clean_Runner.md | Purpose: Current capabilities, decision/evidence contracts and acceptance gaps for the separate disposable Laya runner. -->

# Laya runner contract

New ordinary cohort trials use the shared **7,200-second wall allowance**;
longer research windows remain explicit. See the
[allowance and safe activation contract](Laya_Host_Scheduler.md#trial-wall-allowance-2026-10-24).
Explicit existing freeze and coherent-recovery budgets remain unchanged unless
a supported safe transition records otherwise. The wall allowance does not
extend the game-tick window or cohort deadline.

Status: migration prototype, integrated October 26, 2026. Product intent and
ownership live in [architecture](../architecture.md); delivery order lives in
[the implementation plan](Laya_Implementation_Plan.md). The deterministic
workflow remains usable until a separately authorized replacement passes
matched evaluation. Read [current evidence](Laya_Current_Handoff.md) for run state.

## Runtime and decision authority

Saved-world network observations now include `available_logistic_robots`
alongside `logistic_robots` and the two construction counts. A missing
availability field in older journals means unknown. Compare the network that
serves the consumer at the decision tick. A busy fleet alone does not establish
that a specific job is waiting for a robot. Before Mining Productivity 4, use
the existing fleet and move sustained deliveries onto belts. Neither robot
recipe is in the current deterministic production catalog.

`tools/run_laya_clean.py` prepares and runs disposable copies of
`mod_playground`. Its two action paths share the saved-world lifecycle,
status board, guided policy, journals and console, but expose different choices.

| Path | Current choices | Remaining limits |
| --- | --- | --- |
| `--actions geometry` (default), `training/laya_clean_runner.py` | Land plan, funded starter/mine/smelting/assembly alternatives, mall retargets, coverage and waits. | Bounded site/scale menus; general fluid, research, upgrade and repair choice coverage remains incomplete. Component fixtures are separate evidence. |
| `--actions deterministic`, `training/laya_ops_runner.py` | Plate starter/foundation/extension/retirement, baseline mall item, shortage batch, steel fence/seed, guarded existing-cell stock-gate raises and waits. | `orchestrator/operation_session.py` still calls strategic builder wrappers that choose prerequisites, lender, site, scale, transport and recovery. Coverage can occur inside a request rather than as a separate offered choice. |

The target split is **preview legal alternatives → Laya chooses → execute the
selected transaction → reconcile measured outcome**. Current wrapper choices
are migration debt, catalogued in [decision authority](laya_decision_authority_inventory.md).
They are not proof that policy authority has already moved to Laya.

Both paths currently use `GuidedPolicy`. Shown rule preferences multiply.
A rule with `priority_over` also sets a minimum weight relative to the
strongest matching ordinary option. A 15% uniform exploration floor
preserves legal alternatives. `--policy exploration`
is the uniform comparator. The guided sampler does not read prose. No learned
checkpoint is fitted to ops `decision-states.jsonl` by the current campaign;
L1–L3 lab models and supplied-input mall learning are separate runtimes/profiles.

## Tools and results

Reuse observations from `GameBridge`/`live_base`, planner realizers, material and
collision validators, bot construction/configuration, and measured counters.
Reuse choosing wrappers only behind an explicitly documented migration boundary;
extract their alternatives rather than adding another hidden priority branch.

Ops session startup clears run-local caches, loads live recipe/prototype facts,
validates the goal and restores persisted work. It does not run the deterministic
mission opener or create its priority scheduler. The existing one-chest plastic
output reserve remains a documented startup constraint; steel intent is selected explicitly.
The selected `reserve_steel_seed` action explicitly requests steel intent and
reserves the planner-derived pole bill in the material ledger. Reopening a
session preserves existing reservations; this is not general ops history recovery.
The action refreshes allocations against current stock before reporting
`reserved`; an underfunded bill returns `material_shortage` and remains retryable.
A seed already planned, committed to construction or producing reports
`seed_committed` or `seed_producing` instead of re-running the two-pole fence:
the seed's own plan bill (one pole for the belt-side seed) stays in force.

Before starter retirement, a belt-fed compact steel seed requires a submitted iron
replacement and verified iron in the pioneer provider. It may spend its own
pole fence once its full packet is allocatable alongside foreign commitments.
By default the same check applies to self-mined seeds. In the independent
steel experiment only, the selected fence also protects the planner's
finite chest bill. A fully funded self-mined packet matching the canonical
layout can proceed without using any pioneer feed. The hold clears after
submission or confirmed production. A committed belt plan cannot switch
to this path. The [recovery variants](laya_variants/README.md#recovering-stalled-construction-and-first-labs-2026-12-15)
also isolate loan maintenance, upstream mall funding and retry preferences.
The stalled-loan experiment retains its two-poll confirmation and 1,800-tick
cooldown in the runner process. A process restart loses that timing state.
Starter retirement still requires measured output from the replacement and
delivery to the replacement's provider. A combined mine/refinery preflight
reports the owner bill, transferable and allocatable quantities, other pending
ghosts and foreign reservations for each shortage. For example, four providers
held by four other projects leave zero allocatable against a one-provider iron
refinery bill. The construction demand remains a network restock target of five.

The required result contract distinguishes submitted, constructing,
prerequisite advanced, batch active, output delivered, producer ready and failed.
Receipts must retain transaction identity, selected parameters, typed cause,
ownership, resource use and observed postconditions. A successful return is not
by itself proof of delivered output or a standing producer.

Saved-world reads use the smallest survey that can answer the request.
Plan inspection checks exact centers and force for built entities and ghosts.
Candidate validation also surveys all roboports, logistic containers and
outstanding ghosts for funding. Both skip the recipe catalog and terrain.
Full geometry observations skip empty groups of 8 by 8 resource samples,
preserving the original sample order and intersection checks elsewhere.
Operations continue to read fresh factory facts without terrain. Repeated
integer counts share one schema check within a single stock map only.

The layout executor reads each placement center once per pass for the
matching entity, ghost and potential blockers. Execution reads again after
preflight because earlier actions can change occupancy within the same tick.
Do not use inspection or a prior successful validation as placement authority.

For bounded PM diagnostics, `tools.laya_pm_replay replay --capability-facts` records
native line-query text/replies (including an atomic query tick and force/surface
identity), production-capability results and the selected chemical rung in the
operation's durable invocation. A capability fact references its exact query;
missing/malformed scope or tick metadata explicitly makes that correlation
unknown while retaining the controller's original boolean. Exact saved steel-seed targets are surveyed
before submission and after diagnosis, with the plan hash, native drill mining
area/resource census, machine recipes, lifetime craft counters and local
inventories. These lifetime counters describe machines, not per-item output.
Health reads distinguish a value, a successful absent value and a failed read;
incomplete or inconsistent read-state coverage is rejected. This opt-in evidence
never clears a dispatch fence, proves ownership of a replacement entity, selects
a recovery, or changes factory decisions. Maintenance queries are outside the
selected operation's capture; disabled capture retains the ordinary query path.

Borrowed-cell recovery distinguishes global and allocatable stock from inputs
physically at the cell. Provider staging is not requester delivery. Missing
inputs, status or supported gate readback remain unknown. A control refresh
requires local inputs, advancing game ticks, a nonregressing craft counter and
an observed mismatched simple logistic gate; circuit-controlled gates wait.
Electrical-network diagnostics do not identify logistic networks. Local counts
still combine requester, machine inputs and feeding inserter hands; cargo,
power and full request-setting observations remain incomplete.

Shared service failures now distinguish `infrastructure_collision` (plan and
observed occupant evidence) from `power_route_unavailable` (endpoints, pole,
blocked tile count and route reason). Both remain failed bug outcomes; typing
them does not establish a viable route or resolve the underlying placement.

All deterministic operations give the power router the current episode's
committed district footprints, including planned refinery growth and haul
tiles. The historical `ops_district_clearance` setting remains readable in
frozen variants. Footprint protection is now part of power routing legality.
If a source pole inside those claims cannot reach a legal bridge route,
routing tries a source outside the claims on the same generating network.

When the episode reserves refinery growth, forced belt conversion rows
preflight all ingredient routes before submitting the row. Each feeder
respects the exact growth tiles and earlier planned feeds. The extra tile
used to site a row stays available for attaching its inserters. A standing
source on reserved land requires an exact force, belt and heading match.
A route conflict leaves the unsubmitted plan intact.

[Stock-gate raises](Laya_Stock_Gate_Control.md) are explicit, bill-backed
configuration alternatives on observed owned standing cells. They require the
deployed executor's configuration-precondition capability, reject stale entity
facts before writing, and record submission separately from verified readback.
They do not create cells, retarget recipes, or prove delivered output. Activating
this operation requires deliberate mod deployment and Factorio reload followed
by a fresh runner; old executors do not offer it.

Current geometry transactions preserve submitted plans and pre/post facts.
Ops receipts distinguish producing output from prerequisite progress and
preserve mapping results; legacy retirement strings remain unverified.
Retirement receipts report `released` only for a structured released lifecycle;
other normal returns report `retirement_pending` with `ok=false`. They remain
retryable work, rather than completed retirement or a tool exception.
History/lifecycle features and error containment do not yet satisfy the
complete contract. See the [audit](../archive/rl/Laya_System_Audit_2026-10-08.md)
for reproductions; documentation cleanup does not repair these implementation gaps.

On the October 17 reset branch, ops receipts distinguish a `None` production
return (`prerequisite_advanced`) from a standing producer. The selected opening-oil
transaction also carries its immutable identity and current remaining construction
bill into decisions and before/after evidence. These changes do not establish the
complete fulfillment or finite-cell release contract. See the
[reset integration record](Laya_Reset_Integration_Decision_2026-10-17.md) for tested scope.

## Modular science starts

With `ops_modular_science` enabled, the dedicated science rate frontier
uses the scoped supply graph and propagated demand to size a first block
of 2–12 assemblers alongside a one-machine option. Only new intermediate
rows qualify. Installed rows, pack lines and subsequent expansions retain
their existing choices. A selected draft keeps its inlet rate on retry.
With the setting off the runner skips the solver and extra plate queries.

The planner solves the combined pack targets using exact arithmetic for
enabled, deterministic, single-output solid assembler recipes. It scales
all targets together to fit the input and output lanes and the surveyed
iron and copper outlets. Each outlet reserves the mall draw plus the
larger of the counted booking and proposed draw for each consumer. Other
bookings remain charged. Missing requester counts reserve the full feeder
allowance. The furnace census must match the decision tick, episode and
district. Incomplete or expanding supplies cannot justify a larger start.

When sizing runs, `observation_digest.research.modular_science` records
the target rates, outlet budgets, limiting constraint and achievable share
under those ceilings, or the reason sizing was unavailable. Added options
carry `features.modular_start`, `block_limit` and `block_target_share`.
The ceilings describe design capacity. Sustained throughput, external
feedstocks such as steel, stone, plastic and sulfur, funding and delivery
still need physical verification. Selection dispatches the existing
`scale_production` operation with `machines` and `demand_rate`. The
ordinary construction, routing and funding checks remain authoritative.

## Decision facts and rules

During foundation construction the ops runner exposes missing parts from
the current network ghost bill, even after the originating operation stops
reporting a shortage. A per-product installation survey separates pending
ghosts from absent entities. A finished survey can stop polling until the
next mining action or district revision. Expansion always checks again.

The optional `ops_construction_queue` setting gives missing construction
parts and their inputs highest mall priority. Recompute the remaining bill
after every observation, including partial installation. Use the maximum
per item across overlapping network and selected transaction targets.
Reserve direct orders first, share ingredients across parents, subtract
stock once per item and round by recipe yield. A larger background restock
target does not inherit construction priority after the build is covered.

The guided rule sets a minimum weight of four times the highest ordinary
mall weight after all other preferences. An offered prerequisite inherits
this priority while its blocked parent waits. A previous production receipt
alone cannot clear outstanding demand. Lower duplicate priority for a
matching working mall unit whose stock gate covers the order, or for a
working loan covering it. When craft counters are known, compare remaining
crafts times yield to the current shortfall. Recheck on the next observation.
These preferences confer no funding, delivery or production credit.

Ops observes interrupted paired-mall construction separately from recipe-bearing
producers. A returned selected plan, persisted executor acknowledgement, placement
ownership, current requester tags, complete hardware and absence of a shared-cell
loan can expose `resume_mall_cell`. The shared produce operation also finishes
this pending configuration before allocating a new cell. It rechecks the selected
identity and current empty recipe, gate and requester identity atomically in the
executor, then verifies the resulting recipe. Old executors cannot offer or run
this operation without the `unconfigured_recipe_preconditions:1` capability.

This covers a ready paired cell whose selected submitted plan includes its
requester ownership group. New requester ghosts whose settings were deferred
outside that plan remain outside this recovery scope. Missing or pending support
hardware produces a typed reconciliation wait; this operation configures only
complete owned hardware and does not rebuild supports, increase the cap or change
loan/reclaim policy. The optional compact acknowledgement travels with invocation
sidecars; missing or unverified acknowledgements cannot authorize a resume. A changed
Lua mod pack requires a newly captured compatible checkpoint and hash-bound live
reload validation before replay; no legacy fence or mod-hash bypass is allowed.

The target compact projection keeps facts needed to discriminate available choices:

| Keep in the decision | Preserve outside the decision |
| --- | --- |
| Objective, current gap and measurement window | Full mission chronology and previous observations |
| Accessible stock, reservations by owner and requester WIP | Complete inventory and material ledgers |
| Active transaction, remaining bill, blocking input and next event | Full plans, receipts and execution reports |
| Option cost, feasibility and production displaced by a loan | Detailed surveys and alternative geometry |
| Recent relevant outcomes and facts changed since failure | Full attempt history, rationale and rule-to-fact mappings |

Unknown evidence stays unknown. Ops exposes previously reported shortage bills,
active reservations and live loan identities. Each legal option now carries the
prospective bill it last reported (`bill`), whether that bill is known
(`bill_known`), and items missing at that attempt
(`last_attempt_available_items` and `last_attempt_missing_items`). Current
`available_items`, `missing_items` and `inputs_missing` are populated only when
the reported project, current network stock and active reservations establish
availability; otherwise they stay `None`. `reservation_owner`
names the reported claimant, and a changed owner claim clears an otherwise
unchanged material failure (`unchanged_failure`), including after JSON persistence.
`demand_point`/
`demand_distance` relay the shared `orchestrator/demand_siting` read (never
training-local geometry). Per option, `last_outcome` is one of `delivery`,
`constructing`, `no_geometry`, `material_failure`, `unchanged_material_failure`,
`failed` or `unknown`, and survives unrelated waits. The menu's `facts` block
adds `shortfall_feasible` (whether each short item can be made),
`measured_plate_net` and `measured_force_consumption` from the measurement
window. Missing per-item rates stay `None`; force consumption is not attributed
to mall consumers. `free_slots` is for the separately integrated mall slot-growth
work. Full prospective requester draws and measured displaced production remain
missing; scarcity features can remain false without bill evidence. Add those facts
before training on their values.

Ops exports episode-scoped bootstrap district lifecycle and submission facts
in the brief, menu features and recorded decision state. A submitted replacement
remains a `retire_starter` reconciliation alternative until its district is
released, including after satisfied rates, later proxy phases and shortage
returns. No other operation starts a retirement, even when it reconciles the same
submitted replacement after its first delivery; it may only resume a teardown
that `retire_starter` already persisted as `retiring`. Local foundation receipts provide a fallback when no district fact
is available; a scoped district fact takes precedence. Submission does not
certify readiness. The existing tool still checks owned geometry, construction,
replacement output in its provider and bot deconstruction. New starter,
foundation and extension capacity remains demand-driven. The policy chooses
among these alternatives; pending lifecycle work has `goal_need=true` because
it serves mission completion. Catalog weights and exploration are unchanged.

Managed starter retirement in an operation session orders the exact drills,
furnaces, inserters and provider in one batch after a native check proves that
covering storage can take the recovered entities and their contents. A pending
teardown yields the decision loop, and a later pass rechecks the persisted
targets and reorders only those still present. Release requires native absence
of every target, including the provider.

For an exact retirement already in progress, the decision record includes the
count of remaining machinery and the provider's position, contents, logistic
network, robot count and assigned pickup counts from one native tick. The
retirement choice shows when the provider is stocked, when a retry can check
storage for an empty provider, and when a retry can reconcile observed absence.
This also lets the runner offer reconciliation if the earlier foundation
receipt is missing. Existing production choices expose direct ingredient
matches when the stocked provider has logistic coverage and robots. An active
loan uses its observed step bill for that match. These facts identify possible
uses for retained stock. Delivery, crafting and teardown still need their
ordinary execution and readbacks.

An active refinery growth bill that the material ledger reports ready keeps
its extension available across phase changes. The same applies to a ready
ore-mine bill when that plate's latest extension reported a shortage for that
exact project. The option records `reserved_growth_ready` and keeps its
ordinary goal flag. The selected operation rechecks the route, material
allocation and live construction state.

An `extend` option carries `refinery_output` when the native machine survey
matches the exact furnace sites of the episode's submitted replacement. It
records the district, provider position, sample tick, sample age and furnace
status counts. `refinery_full_output_furnaces` is null if the same-tick
census is incomplete. When native connectivity is available, `capacity`
compares the connected drill ore rate with installed smelting throughput.
Excess ore or a saved refinery target keeps `extend` available after the plate
and ore leave the board. Its `smelter_only` and `refinery_growth_target` facts
describe the same work that the selected operation will revalidate.

An unchanged `no_second_site` refusal holds the mine extension until a site
or funding change is observed or its bounded retry interval expires. Repeated
unchanged surveys widen that interval. A smelter-only option can still proceed.
A bound refinery target that conflicts with its allocated plate trunk waits
for a different target or an explicit forced retry.

Unknown evidence stays unknown. Ops carries reported shortage bills and, on the
reset branch, the selected opening-oil manifest's remaining bill, exact installation
credits, foreign claims and missing items. Named prerequisites and selected bill
items remain choices outside the displayed phase. Every legal reported shortage,
including a small mall-cell construction blocker, remains selectable beside larger
unrelated bills; shortage counts do not truncate the menu.
Recipe/counter queries follow mission and observed demand. Requester draws,
complete lender consequences and source-network-aware allocation remain incomplete;
surface-wide transferable stock does not prove logistic reachability.

As of October 18, a failed mall-slot claim retained by a borrow deferral carries
its material bill, owner, allocatable stock, network stock and reservation
owners in `details.slot_claim`. These bills feed existing produce demand with
a network target fixed at the failed claim. A claim whose material stock has
not increased also sets the existing `unchanged_failure` option fact; a bare
handoff without a material snapshot does not establish that fact. This covers that failure path;
other requester bills and lender consequences remain incomplete.

The [mall economics projection](Laya_Mall_Economics.md) now records slot
headroom, reservation owners, network plate stock and measured loan craft
progress in the decision digest and bounded brief. These are independent
observations; free slots do not establish affordability or borrowability.

The [fluid observation contract](Laya_Fluid_Observation.md) adds typed recipe
observations alongside the solid-only operation catalog. The v2 board separates
unknown, disabled and unsupported recipes, shows fluid prerequisites as leaves,
and estimates supported chemical-item capacity from observed prototype speeds.
Fluid routing and delivered throughput remain unknown; these facts grant no
new fluid construction operation.

Use the [strategy document](Laya_Strategy_Guidelines.md) for preferences.
Geometry uses `laya_mission_guidelines.json` and ranks applicable rules for its
count limit. Ops normally uses `laya_ops_guidelines.json`, then keeps rules in
catalog order within the character room left after its brief. The existing brief
contains GOAL/NOW/NEXT/MAJOR/RECENT/TRIED/SINCE LAST BUILD and rule-ID annotations.
Character budgets are not tokenizer guarantees. Further compaction or selection
changes need shared training/inference representation and a recorded comparison.

## Objectives and acceptance

`training/laya_mission.py` currently advances **Laya rate proxies** named
C0/C1/C2/C3/C4/C6/S1. They use production counters and a 95% rate threshold;
the measurement can be shorter than its requested window. Reached phases are
retained. S1 tests science-pack production, not completed research.

These proxies do not establish `orchestrator/checkpoint_milestones.py` acceptance.
The strict predicates and their current versions (`MILESTONE_VERSIONS`, checked
against this table by `tests/test_milestone_version_docs.py`):

| ID | Version | Strict predicate |
|---|---|---|
| `C0` | `c0-v1` | Canonical base input is valid. |
| `C1` | `c1-v1` | Plate starters healthy; at least four working mall assemblers, including iron gears and copper cable. |
| `C2` | `c2-v1` | Healthy productive iron and copper foundations; their temporary starters are absent. |
| `C3` | `c3-v1` | Healthy productive stone foundation; its temporary starter is absent. |
| `C4` | `c4-v1` | New plastic is produced and delivered. |
| `C5` | `c5-v4` | Plastic is made at at least 75% of the declared planned rate over a settled 30-second window. |
| `C6a` | `c6a-v1` | Secondary measure: a non-chest machine crafts with plastic after the baseline. Not a primary pass/fail endpoint. |
| `C6` | `c6-v4` | New advanced circuits, and a non-chest machine crafts with them (or a consumer product such as a productivity module is made). |
| `C7` | `c7-v1` | Chemical science packs are newly made and labs consume them. |
| `C8` | `c8-v1` | Production science packs are newly made and labs consume them. |
| `C9` | `c9-v2` | `mining-productivity-4` was incomplete at the baseline and is complete now, and red, green, blue and purple packs were made and consumed this run. |

C1 has been `c1-v1` since `53fce7f3`. Cohorts frozen before 2026-11-17 may
carry the dropped `c1-v2` (which also counted output-full or recently crafting
mall assemblers), and C29–C37 used `c1-v1`; never pool counts across the two.
Always read a run's predicate versions from its frozen evidence
(`milestone_evidence.inherited_start.predicates[*].version`, or a scheduler
job result's `milestones.predicate_versions`), not from this table or another
contract label. Reports must name the predicate version, starting state and
sustain window, and separate production, delivery and consumption. Do not
compare proxy flags with deterministic checkpoint flags as though they were
identical.

Ops experiments can use `--until-accepted C2` to stop when that unchanged
shared predicate passes. This option is separate from `--until-phase C2`,
which stops at the rate proxy; the two cannot be combined. Explicit experiment
budgets still apply, and periodic samples do not prove an unsampled condition
was never met. Reports retain both proxy and accepted outcomes.

### Natural goal contract

The latest user goal is a **completed research technology** (`--research-goal`,
default `mining-productivity-4`). A goal run ends only on:

- a verified `target_completed` for the requested level from the live
  `research_status` payload (`training/laya_goal.py`), or
- a hard failure (three consecutive typed tool errors), or
- a **measured complete stall**: the relevant useful state is unchanged across
  the whole declared observation window (`--stall-observation-ticks`, default
  18000 game ticks).

Rate proxies are observations, never the goal: reaching the C6/S1 rate ladder,
a high science-pack rate, a running research or a *queued* target does not end a
goal run, and the 12-decision choice-count cutoff is not applied. Relevant
useful state is ghost/construction progress, delivery or crafting of required
inputs, research progress, funded plans and loans -- not arbitrary surplus
output. Runs expose `goal` evidence and the `useful-state-window-v1` stall
version/counters in the summary. A natural campaign episode sets no total
game/wall cap and no 6h wall assumption by default; those remain explicit
`--until-accepted`/`--max-game-ticks`/`--run-wall-seconds` experiment options.
The 8h campaign deadline only prohibits *new* episodes and fixes; an active
natural run and its terminal evidence may finish beyond it.

The ops runner saves versioned acceptance samples under
`evidence/acceptance/<run-id>/` at startup, proxy transitions, before and after
retirement attempts, every ten decisions and termination. Each sample retains predicate versions, individual
true/false/unknown checks, raw observed machine status/position/counters,
starter evidence, the survey's start/end ticks, scope, mall targets and loan/
reservation observations. Run summaries index the latest checks and sample
path. Current checks remain separate from monotonic reached status: healthy
stocked cells can idle after an earlier pass. These diagnostics preserve the
existing pass criteria and policy weights; they do not establish sustained
delivery or turn missing telemetry into failure. Machine surveys still cover
recognized baseline recipes/layouts, so inspect raw saved-world evidence when
their coverage is disputed. Detailed sampling adds read-only survey work in
live game time.
`machine_health` counters combine completed crafts scaled by 1000 with fractional
craft/mining progress; the packet declares this unit. They are not delivered
item counts or an unscaled production rate. Structured operation results,
including retirement lifecycle evidence, remain mappings in receipts.

Ops summaries retain `accepted` as the historical union of predicates that
passed, also named `accepted_ever`. `accepted_final` lists predicates passing
at the final observation; it is null (logged as `unknown`) when observation
fails or is unavailable. Full final statuses remain in `acceptance` and the
journal. Batch reports disclose the final-observation denominator; old logs
have unknown final acceptance. A final pass alone does not establish sustain.

Replacement requires the same starting save/kit/research, mods, objective and
budgets as the incumbent, shared milestone predicates, sustained service,
completed `mining-productivity-4`, zero safety violations and held-out
non-regression. A phase marker or fixture result grants no production authority.

## Operation and evidence

Console: `tools/laya_ops_server.py`, normally loopback `127.0.0.1:9140`.
CLI: `tools/run_laya_clean.py prepare|run|stop --root data/laya-saved-world/<name>`.
Live execution is the default; `--decisions 0` removes the decision-count cap.
A natural goal run uses `--research-goal <technology>` and has no default stall,
game or wall limit beyond the measured-window stall. Ops tooling requires a live
clock because it waits on bots in wall time; geometry also has the paused
`--stepped` path.
Lifecycle and mod procedures remain in [Factorio operations](../factorio_operations.md).

Artifacts: `logs/laya-runner.log`, PID/heartbeat sidecars,
`evidence/clean-decisions.jsonl`, `evidence/decision-states.jsonl`,
`evidence/latest-status.json`, and geometry transaction receipts. The local run
index is `data/laya-saved-world/laya-runs.jsonl`; the shared ledger is maintained
by `tools/run_ledger.py`. The helper is optional (`--no-helper` disables it).
Read terminal evidence before a cached status board or experiment report.

For disposable deterministic diagnosis, set `runtime.python_trace: true` in the
frozen cohort spec or pass `--python-trace` to `tools/run_laya_mixed.py run`.
`evidence/python-process-trace.jsonl` records runner PID, decision index, tick,
selected option, and call graphs for policy, dispatch or wait, and post-decision
observation. Each span retains up to 128 repository call edges and reports the
full edge count. Inclusive time includes downstream calls and I/O. The trace
adds overhead to live play, so profiled runs are diagnostic.

Join by run ID and decision index to `decision-states.jsonl`. For actions with an
operation ID, follow its invocation record to the submitted plan, executor
receipt, and native readback. The Python trace covers the runner thread. Lua
execution evidence comes from the mod reports and observed world state.

### Offline supply report

`python -m tools.laya_feed_report WORLD` reads a completed disposable
ops world with a reload receipt, terminal prefix and dedicated science
sidecars. It prints JSON, never contacts Factorio and does not validate a
restart. Use the saved world directory, not the campaign or the ZIP.

- `terminal_single_furnace_deficits` shows acknowledged shared science rows
  whose committed science draw exceeds the design ceiling of their own
  smelter. Other plate rows are **not** certified adequate. Stock goals are
  counts, not rates. `allocation_gap_per_s` compares the reachable supplement
  with the reservation on *that consumer's* outlet. `design_gap_per_s`
  includes upstream machines the join might not reach. Null means the
  reservation cannot be bound, not that the line is fully supplied.
- The terminal machine census checks exact placements and recipes. A drill
  without a unit ID is a position sighting. Counter changes require the same
  unit and recipe at both endpoints. Recipe-wide `recipe_status_sightings`
  count observations with each status, may overlap and can include the mall.
- `verifications` retain the earlier decision and demand, not the later
  design. `readbacks` use their own native ticks. Windows compare complete,
  unchanged downstream units after verification. `window.machines` gives each
  assembler and inlet-arm ID, position, endpoint statuses and inventories,
  completed crafts and crafts per game second. Zero is a measured delta;
  an incomparable window is null. Only machines downstream of the join
  participate. A full output at both endpoints can hide intervening work.
- Crafts do not identify which branch supplied an item. An acknowledged
  route is not installation, and a reservation does not throttle the belt.
  This terminal diagnostic is **not** a matched-window comparison. For a
  separate paired analysis, use only windows whose ending native `tick`
  falls at or before the earlier research endpoint. Do not extrapolate.

### Offline power report

Run `python -m tools.laya_power_report WORLD/evidence/decision-states.jsonl`
from the project root. Use `--through-tick N` with the earlier native endpoint
of a matched pair. This reads one ops journal and prints JSON to stdout. It
requires no game connection and makes no menu or policy changes.

- `grids` separates positive-demand networks with zero generation capacity and
  delivery from generating grids below 95% satisfaction. `sustained` uses the
  runner's four distinct samples over at least 3,600 ticks, breaking on missing
  or healthy samples, a clock reversal or gaps over 1,800 ticks. Minimum share
  includes the buildup. A short streak does not identify a charging roboport.
- `linked_drills` names surveyed ore outlets by belt unit and location and
  counts the drills reporting no power or unplugged there. `labs` counts the
  same statuses in the science report, not missing science or low power. The
  grid, ore, and lab surveys have separate native clocks; the cutoff applies
  to each. First/last sightings are not a continuous outage or an electrical
  join. A grid ID is not a pole ID. Absent or incomplete readings cannot prove
  supply or recovery. Use the latest sample tick and the coverage counts.

### Helper evidence packet

`tools/laya_helper_agent.py` builds one bounded packet per run with exact
`run_id`/revision/root identity, the versioned acceptance status vector (per
checkpoint `predicate_version`, `current`, `latched`, `accepted`, `missing`),
any retired-predicate comparisons the frozen evidence carries (older packets
list `c1-v1` beside the then-active `c1-v2`; current C1 is `c1-v1`), and
`wall_seconds` separated from `game_seconds`. `accepted` is the monotonic
predicate pass; it is not a rate proxy and must not be reported as one. The
prompt states these rules explicitly so the model cannot reinterpret an accepted
checkpoint as a proxy or read game time as wall time.

The caller may supply explicit comparator run records (the paired prior run,
including roots outside this repository's isolated index) through the packet API
or `--comparators <records.json>`; `previous_run` selects from those plus the
local index, and provided roots are listed verbatim so an archived deterministic
reference is never silently substituted for the actual prior pair. The helper
writes `helper-state.json` (`running`/`complete`/`failed`, with report,
comparators and error) under `~/.local/share/factorio-rl/laya_helper/<run-id>/`
and appends one completion or failure line to the runner log.

New disposable-world preparation optionally reads
`data/laya-saved-world/admission-control.json` (`laya-admission-v1`, integer
`limit` 0–40, and explicit experiment-directory `scopes`). A shared locked
FIFO counts live worlds and in-flight startup reservations. Lowering its cap
lets existing worlds finish and holds replacement preparations until capacity
is available. It does not signal a server, change policy choices, or extend
the campaign deadline. Record concurrency changes with the experiment evidence.

Geometry supports hash-verified earned-C1 export/resume with
`--export-checkpoint`/`--resume-bundle` and `training/laya_checkpoint.py`.
This is not general restart recovery: the ops runner does not restore its
history and deterministic ledgers through that geometry checkpoint contract.
The separate coherent ops-generation protocol described below restores both,
with exact code/mod/objective hashes and cumulative budgets.

Geometry defaults to a 12-decision stall limit; a non-goal ops run tracks
18,000 decision-idle game ticks (waits and time outside blocking operation
execution), resetting on measured goal progress or a new funded plan committed
through the shared material ledger. Choice count is diagnostic only; geometry's
`stall_decisions` does not shorten this window. This `decision-idle-v3` contract
repairs the early choice-count stops observed in C38. Total game/wall caps and
the phase budget still bound blocking work. A **goal** run uses
the `useful-state-window-v1` contract instead: no choice-count cutoff, and a
stall only when the relevant useful state (ghosts, required-input crafting or
delivery, research progress, funded plans, loans) is unchanged over the entire
declared observation window. A pending status alone never resets it; an
attempted-but-unfunded ghost is not a reset. Independent total game
(`--max-game-ticks`) and wall caps are off by default for natural goal runs and
only apply when an experiment explicitly sets them. These signals can miss
useful work.
Unexpected caught tool exceptions and typed blocks are different: a reported
zero `failures` is not zero operational defects. Escaping errors can skip the
current run index. Complete-cohort crash/interruption accounting remains a
required harness fix before interpreting promotion comparisons.

Next reusable work: truthful receipts/economic facts, the partial-foundation
steel cycle, explicit loan alternatives, faithful measured labels and a
compatible learned policy; then missing goal actions and matched acceptance.
Coordinate shared mall/adapter files through their latest ownership handoff.

Campaign helpers accept explicit `--config`, `--report-root`, `--data-root`, and
`--comparators` JSON records, so findings and state stay outside frozen code.
Muse permissions allow file readers and deny all edits, shell, MCP and delegation.
It returns a complete Markdown report between FINDINGS_REPORT_BEGIN and
FINDINGS_REPORT_END; the wrapper validates and atomically publishes that response.
The wrapper also owns evidence packets and lifecycle records. A placeholder or
truncated response cannot establish observer completion.

## First advanced-circuit bill (2026-10-20)

Before a standing advanced-circuit producer exists, the shared deterministic
operation walks the oil/plastic ladder, then borrows an existing owned paired
mall cell for the requested circuit stock target. It reuses the cell's chests,
sets no spare reserve, and restores the original recipe after transferable
circuits satisfy the bill. A loan cannot take the last producer of any
transitive ingredient. Craft counters alone do not prove seed delivery, and a
working temporary seed does not unlock permanent-mall capability. Logistic
chest preparation accepts delivered circuit stock and requests the ingredient
bill for its current chest demand, breaking the chest/circuit construction
cycle without claiming a standing circuit producer.

This remains behind the documented shared-wrapper migration boundary. It adds
no Laya-specific layout or preference, and does not establish C6 acceptance: the
real downstream consumer must still craft.

## Laya C6 output achievement (2026-10-21)

Ops C6 uses [explicit mall choice followed by measured circuit output](Laya_C6_Choice_Output_2026-10-21.md), version `laya-c6-choice-output-v2`. It requires no consumer or sustained rate. Its journal/status receipt is separate from unchanged deterministic C6 acceptance; legacy cohort counts are not comparable. Fresh frozen runners pick up this Python-only change.

## Shared operation boundary and service observations (2026-10-22)

`orchestrator/operation_session.py` owns the explicit selected-operation API,
ledgers and typed receipts. `training/laya_ops.py` is its public compatibility
facade; training no longer imports the strategic builder directly. The session
initializes operation facts and executes the selected map entry; it never calls
the deterministic mission opener or run loop. Inherited choosing wrappers remain
the documented migration debt, not newly transferred policy authority. The pure
economics projection lives in `orchestrator/operation_observation.py`, so the
shared session has no dependency back into training.

`item-service-observation-v1` records network stock, scoped production and
consumption deltas, rates and the observation window beside acceptance records.
A `stocked_plateau` means measured stock with no observed production or
consumption in that interval. It grants no sustained-service acceptance; missing
counters, changed scope/mods or regressing time/counters remain unknown. Existing
C5 and both C6 predicates are unchanged. The controlled plateau/renewed-demand
regression proves observation semantics, not a live plastic throughput result.

Active finite loans now check one craft's physical inputs and their own requester,
assembler and inserter WIP before surrendering their cell for a missing rotating
prerequisite. An insufficient whole remaining bill alone does not trigger a
restore while the cell can run. Exhausted prerequisites can still hand off using
the existing executor; historical credits remain governed by the C18 accounting
fix. This needs fresh frozen runners for live verification.

## Current supply backs unfinished-loan credit (2026-10-23)

On observed final-step ingredient starvation, an unfinished finite loan clips
unsupported direct-input credit and replans its missing prerequisite. Backing is
allocatable transferable stock plus its own requester, machine, feeding hands
and assigned incoming deliveries. Other consumers' WIP is excluded. A fed next
craft or assigned cargo preserves the batch; missing telemetry leaves credit
unknown and unchanged. Reduced credit is persisted in the existing loan tag by
the normal configuration transaction. Finished-batch credit spending remains a
separate rule. The incoming probe uses the engine's
[logistic-point delivery API](https://lua-api.factorio.com/2.1.23/classes/LuaLogisticPoint.html#targeted_items_deliver).

## Research objective and recovery contract (2026-10-23)

`--actions deterministic --research-target mining-productivity-4` selects
`laya-research-consumption-v1`. Existing frozen cohorts and the default legacy
science-readiness ladder retain their conditions; their science-only
`mission_complete` is not a research completion. The new objective stops as
`research_complete` only on fresh requested/canonical level evidence after an
incomplete start, with newly manufactured and lab-consumed packs and measured
research progress. Already-complete starts remain ineligible. Wrong-force,
stale, regressing or incomplete observations cannot earn success.

S1 remains science readiness; R1 is research completion. Pack requirements and
cost come from the force, including repeatable technology aliases. Selection is
an explicit operation with expected-current/queue guards, declared replacement
and readback. Repeated selection of an already queued/current target is
idempotent. No research cascade or research/item grant is available as a policy
operation. Separate operations construct funded bot-built labs, configure their
requesters after construction, connect normal power/logistics and request
production capacity from the shared deterministic line operation. Sandbox lab
scaffolding is omitted. Missing bills stay normal production needs.

During S1 and R1 the opt-in [science supply graph](laya_variants/ops-science-supply-graph.json)
can expose all unfinished pack chains and independent intermediate rows.
It overrides sequential pack selection only with a fresh matching mission
and a complete supported graph. It leaves funding, bot construction,
physical source checks, lab delivery and research acceptance with their
existing owners. See the [test scope and adoption criteria](laya_variants/README.md#science-supply-graph-candidate-2026-12-14).

Science demand starts at **0.25** ingredient sets per game second and doubles
through 0.5, 1, 2 and onward. Pack rates use the live ingredient coefficients;
the status board propagates recipe demand upstream. A rung requires 18,000
observed ticks of manufacture, delivery into labs, lab consumption and useful
research units at its target, with essential service, supporting stock and lab
buffers maintained and no new tool/safety fault. Alternate pack consumers make
attribution unknown. Target increases are never progress. The achieved rate,
current demand, windows and prior rungs are separate persisted facts.
`--fixed-science-target` freezes the initial 0.25 target for a matched contrast.
Lab capacity uses live research energy, normal lab speed and force speed bonus;
measured consumption, rather than theoretical capacity, controls advancement.

**Report science in packs per game second (SPS), effective 2026-12-12.**
Show each required color as produced / lab-consumed SPS. Divide the delta
of each native force counter by elapsed ticks / 60. Runner speed and wall time
do not enter the calculation. Complete sets/s is the minimum of each color's
SPS divided by its live research coefficient, separately for production and
consumption. Report the limiting colors, interval and lab utilization when
known. Output, inventory at the lab, consumption and useful research are
different measurements. Raw counters remain supporting evidence.

Research observations expose `science_sps.run`, `recent` and `long` in the
objective brief and the job summary. The latter two use at least 60 game
seconds and the configured sustain duration (normally 300 game seconds),
respectively. Each uses the last retained observation at or before the
boundary and reports the actual start, end and duration. These windows can
begin before labs exist. Missing telemetry interrupts rolling windows.
Unobserved rates remain unknown. Only the existing stricter service window
can advance a rung. Report useful research units per game minute, the highest
verified rung and completed levels separately.

For an existing regression including legacy jobs, run
`python -m tools.laya_checkpoint_regression sps --registry REGISTRY --root CAMPAIGN`
with the repository environment. Add `--json` for per-job rates, limits,
ticks and generation. The same data appears under `science_sps` in `report`.
Each job uses its own initial and last comparable native research observations,
including stalls and timeouts. Unknown jobs remain in the denominator. For
treatment comparisons, align the paired observation windows first and report
how many seeds sustained the rate. A longer job average cannot substitute for
a paired result or a strict checkpoint.

The dedicated belt-fed mode observes episode-owned lab packets independently of
the surface lab census. Readback verifies route geometry and powered equipment.
The lab-site experiment protects the district during new refinery siting.
If there are no packet, funding, submission or live lab commitments, the
builder can test up to eight alternative sites using verified outlets.
Failure preserves the original grid. A separate outlet experiment allows
positive crafts on acknowledged pack machines to prompt a first lab survey
after an unfunded order. This grants no credit for connectivity or delivery.
The menu offers reconciliation for unfinished packets or known damage and keeps
the operation available when ownership or telemetry is unreadable. A complete,
verified packet does not require another reconciliation decision.

With incremental feeds enabled, an unfinished grid keeps its saved pack list
when a later production order replaces a successful receipt. An unacknowledged
grid can have a ready reservation even if the lab count stays unchanged.
The menu checks the remaining bill against transferable stock after other
claims, then verifies each saved outlet. A verified packet receives the
existing funded-work preference. A failed outlet links to the corresponding
pack repair when eligible, with the upstream failure attached. Verification
shares upstream observations within one survey. Each dispatch rechecks the
world. Only native readback can establish installation, delivery or use.

When the latest attempt with the same lab count and packs reports a remaining
power or construction coverage bridge bill, the dedicated reconcile option
shows it with the attempt tick. The network restock target can be higher when
other construction already claims stock.
Once a dedicated lab packet verifies, its research demand board supplies the
pack capacity options even when a fresh controller is measuring earlier phase
targets. Earlier phase acceptance still uses its own observed rates. The
research decision record retains each pack's measured rate, nominal capacity,
and observed short inputs.
The same research board exposes an owned precursor expansion when consecutive
native observations show the same dedicated consumer missing that ingredient
alone and the dedicated precursor's nominal capacity is below research demand.
The recipe, machine position and prototype must match an acknowledged packet.
Research progress handles repeatable-level resets. The research objective also
bounds craft progress by owned finite material/batch obligations; background
production cannot perpetually credit the same bill. Summaries identify the last
progress reset and current shortages. Legacy stall behavior is unchanged.

For coherent ops generations, supply `--ops-checkpoint-dir <repository-data-path>`
and a finite positive `--max-wall-seconds` value. Give the run a positive
`--max-game-ticks` limit, or omit that argument and supply a time-zone-qualified
`--campaign-deadline` to use a wall-only window. Both the clean and mixed
entry points accept wall-only windows. The runner checks the active allowance
and absolute deadline at decision boundaries, and the disposable regression
scheduler applies its hard attempt timeout across preparation and execution.
The world manifest and run summary record an explicit null tick cap for the
wall-only window. Stops from the wall limit, game-tick window, progress guard
and repeated tool failures retain their distinct causes.

`--ops-checkpoint-ticks` defaults to 54,000. Captures occur at complete operation
boundaries and final shutdown, using a paused unique save, completion barrier,
authoritative sidecars, controller/rate/progress/research/evaluator/C6 state,
policy RNG and logical identity. Atomic manifests bind source/schema/catalog,
engine, mods, tick and every copied file. Wall-bounded runs keep their last
complete generation after the wall limit expires. Geometry earned-C1 bundles
and `--jumpstart` are separate protocols.

Prepare a fresh owned root with `--ops-resume-bundle <generation>` and the same
private mod/runtime/port configuration, then run it with deterministic actions
and the same bundle. The runner restores the frozen policy, seed, decision
limit, objective and cumulative budgets; preparation/capture overhead consumes
remaining active-wall allowance. A frozen campaign deadline still applies after
queued downtime. Recovery retains the original runtime component artifact and
records the restored world's declaration separately. It verifies the actual
restored world and external state before any operation. Incompatible,
tampered or incomplete state is an infrastructure failure; it cannot silently
become a fresh attempt. Code-changing continuation requires a separately
versioned explicit migration and is currently rejected. A coherent mechanics
fixture is not an earned frontier: corpus eligibility and lineage clustering
must still be preregistered independently.

New batch arms may opt into `ops_checkpoints: true`. Their queue recovery uses
the newest complete generation, retains the interrupted attempt and caps the
remaining wall budget. Missing generations are explicitly
`incompatible_checkpoint`. Existing/default `--resume` remains fresh-world
queue rescheduling. All planned jobs, cuts, attempts and unknown outcomes stay
in the denominator; conditional continuations and fresh starts are reported
separately. No repository change mutates active frozen campaigns or grants
real-base authority.

## Tracing a mall slot waiting for inputs

In the cohort dashboard, open a run and expand **Input counts** under **Mall
slots**. Waiting slots appear first. A borrowed machine shows the final order
and the recipe it is currently making. Each path starts with a missing input
and the amount in the machine relative to one craft. The trace checks the
requester connection, inserter, chest contents and room, active request,
incoming deliveries and network stock. When supply remains short it follows
possible producers and checks their missing ingredients in turn. A small
request can still deliver in several trips.

The disposable ops runner reads these facts in its existing production survey
on Nauvis for the player force. Use the trace tick, which can differ from the
decision tick. The runner prints one path for up to three waiting machines on
the `MALL INPUTS` line. The latest survey is in `latest-status.json` under
`mall_inputs`. Each decision keeps the same structure at
`state.observation_digest.mall_economics.slots.input_trace`. Look up a unit
in `machines` for individual ingredient counts, supplier IDs and output arms.
Disabled assemblers report simple logistic conditions, whether each condition
is met and the stock on the machine's network when available. The provider
can be covered while the machine itself is outside logistic range. Read errors
mark a partial survey and record `issue_count` and `first_issue` with the
affected stage and unit when known. Older freezes can omit these fields or
the entire trace.

A snapshot identifies candidate sources. An observed drill, a previous furnace
recipe or a working assembler alone cannot prove delivery. Missing readings
remain unknown. The survey covers up to 64 slots, 96 machines including those
slots, and 128 drills when needed. It stops a path at a cycle or ten machines,
shows up to eight paths per slot and flags truncation. The trace is diagnostic
only and changes no reservations, production credit or selection weights.

## Optional mall reconciliation and wait pacing

The [October 23 candidate contract](Laya_Mall_Utilization_2026-10-23.md) adds
opt-in `mall_loan_reconciliation` and `decision_wait_schedule` settings for
deterministic actions. A selected reconciliation re-observes one completed
prerequisite/pending release and uses the existing shared loan transaction;
its receipt proves configuration change, not delivered output. It skips
unselected post-operation mall upkeep.

The user-selected timing candidate is linear: divide selected waits by
`min(4, 1 + .03 * elapsed_game_minutes)`, rounded up with a 60-tick floor.
Defaults remain off; ordinary operations have no added loop delay. Exact ops
recovery retains the original game clock and settings. Decision journals retain
nominal/effective waits and typed reconciliation receipts; current status and
summary expose actual decision rates and an instantaneous assembler status
sample with explicit known denominators. These are separate experimental factors,
not adopted defaults or measured time utilization.

Restored evaluation controls: `policy.epsilon=0` removes only the uniform
exploration component; choices remain seeded weighted samples, not argmax.
The default epsilon remains 0.15. A geometry refusal's `unchanged_failure`
fact persists across waits and idempotent queued requests, and clears after
measured layout change or an operation that actually changes the layout.


## Explicit mission capability and initial eligibility (15 November 2026)

The mixed runner advertises its implemented mission modes and research operation
families through training/laya_mission_capabilities.py. The scheduler validates
this interface from the selected frozen runner, then forwards --objective-mode
and the effective target. research_completion requires a target and deterministic
actions. measurement_only clears variant research targets. Undeclared historical
missions keep their legacy meaning.

The first fresh, scoped, level-aware research observation latches eligible,
inherited or unknown. Later observations cannot turn an unknown/inherited start
into earned completion. The additional initial-research-eligibility-v1 contract
is reported alongside laya-research-consumption-v1; it survives exact recovery.
Recovery rejects a changed explicit objective mode. Existing supply, consumption
and research progress evidence is still required for completion. These contracts
have offline boundary coverage; no new live pack consumption or completion has
been established. Future use needs newly frozen runners after active campaigns;
no installed mod change is required for this Python patch.

An inherited target is a refusal, not a label (C96d ran 12 science jobs on an
already-researched `advanced-oil-processing`). `run_laya_mixed.py run` exits 3
before the world goes live when the prepared world's `initial-state.json`
`researched` map marks the exact target name researched; ranged levels have no
entry there, so the ops runner's first live observation refuses them with stop
`research_target_already_complete` and a `mission_refused` journal event, before
any decision. Cohort freeze cannot check this: research state is inside the save
and is only read once a world is prepared.

The bridge returns the report its own command produced. Its de-duplication of
unchanged reports used to delete the new file and return the older one, so in
C96d the unchanging science report kept its first tick and 1,738 of 1,745
research observations were "stale or from future". It now deletes the older
copy instead.

Startup component evidence (15 November 2026): the ops runner writes
`journal.jsonl.components.json`; the strict sidecar writes its own components
artifact next to its summary. Journal and summary references name and hash the
immutable artifact. It records source file hashes, the source checkout identity
when available, interpreter, effective mission, episode and predicate/contract
versions. Runner-owned versions come from the runner; the sidecar leaves those
unknown. A source copy nested in another repository does not inherit that
repository's Git identity. World identity is declared evidence; loaded engine
and mod versions remain unknown. These artifacts do not bind controller jobs
or attest installed code. Publication is durable and exclusive. A changed
manifest rejects startup before session construction and preserves the original;
a legacy resume without a manifest retains unknown historical provenance.
Future use requires reviewed frozen Python source and a new runner/sidecar
start; this contract implies no Lua deployment or campaign restart.

Managed extension refusal evidence (15 November 2026): an infrastructure
conflict retains the existing prerequisite-deferred outcome and adds a precise
`refusal_code` and `search_coverage` in details. Coverage describes one delta
at the standing refinery origin/variant/mirror and current/target furnace
counts. It does not describe all possible factory sites. When that is the
latest matching extension attempt, the menu, decision journal and training
record expose `extension_search` as `last_attempt_unrevalidated`, with its
evidence tick. A later attempt replaces this history. The fact grants no
current legality conclusion and changes no selection weights. No refusal
cache or separate new-line/owned-transition operation is implemented yet.

The managed-extension generator now reuses a bounded process-local cache of
pure template deltas. Keys include template identity and geometry inputs; each
caller receives an isolated plan. Template and plan validation still run, and
every shared preflight rereads ownership/occupancy and the current combined
extraction/material bill. No refusal or extraction plan is cached. This reduces
template composition only and establishes no measured wall-time improvement.

The opt-in `ops_pole_preserving_iron_growth` tries the ordinary 12-furnace
tier when installed poles block a larger upgrade from six furnaces. The
tier must fit the existing collector and its installed ore route. The native
preflight checks the site, construction network, power reach, and complete
bill, including both belts recreated at occupied cutover positions. The
district stores the packet hashes and retained pole unit numbers before
dispatch. Growth finishes on the generating grid before the funded ordinary
End/provider cutover. The upgraded district includes the retained pole and
rejects future refinery geometry that overlaps it.

## Research mission admission

Explicit `research_completion` requires a valid target and a version 1 capability
manifest from the selected frozen arm's runner, declaring deterministic research
selection, lab and production scaling operations. The freeze records the runner,
capability and effective mission; dispatch verifies the same frozen identity and
forwards the mode and target. `measurement_only` requires advertised support for enforcing that mode and
labels calibration without an effective research target. An arm may explicitly
clear a cohort target; dispatch uses that validated effective value. A full-origin mission with no declaration keeps its legacy
interpretation. Frozen historical specifications are not rewritten. Initial target
eligibility and earned research must be observed by the capable runner; manifest
support alone proves neither pack consumption nor completion.


The deterministic session and shared economics projection live under
orchestrator/laya_session.py and orchestrator/laya_economics.py. The historical
training/laya_ops.py import aliases the active module so existing classes,
functions and dependency patches retain identity. This source move preserves
this controller branch's operations; it does not import later PM features.

Scheduler attempt evidence (15 November 2026): each attempted frozen job retains
a versioned attempt ID across retries, effective mission and frozen input
identity, boot/coordinator identity where observable, and exact prepare/run argv
and cwd. An invocation is durably journaled before dispatch and records a known
exit, signal, timeout, exception or interruption after it returns. Missing or
malformed return codes remain unknown and stop further dispatch; no environment
or credentials are copied into receipts. Unobserved child and runner lineage
remains unknown. Terminal evidence is published before scoped cleanup; admission
is retained until cleanup succeeds. KeyboardInterrupt/SystemExit still reach
the caller. Recovery marks unfinished invocation evidence unknown without
erasing an already-published terminal result. Planned-job accounting remains
independent of attempts, and legacy histories are not reconstructed. This
does not provide game-progress monitoring or a lock redesign. The independent coordinator health sidecar is thread-liveness evidence only; see Laya_Controller_Continuation.md.
