<!-- Path: docs/deterministic/planning.md | Purpose: Keep useful deterministic planning principles without making them RL constraints. -->

# Deterministic planning

## Current components

- `LocalLayoutPlanner`: entity placement and local connections.
- `CityPlanner`: larger zones, corridors, and interfaces.
- `PlanetPlanner`: planet-level production and transfers.
- `InterplanetarySupervisor`: global flows and recovery.

These names describe intended responsibilities, not permission to build speculative layers before current scenarios need them.

## Planning principles

- Plan machines, inputs, outputs, power, logistics, and expansion space together.
- Before commissioning a stock-controlled mall recipe, check logistic coverage
  at every gated assembler. Its provider and requester can both be in range
  while the machine is outside. Construction may request coverage through
  the normal reserved, funded path and must recheck before configuration.
  Configuration-only retries cannot fund infrastructure. Ungated recipes
  retain their existing chest checks.
- Prefer a continuous direct belt over chest and inserter hops when both solve the same transport problem.
- Bridges from existing output belts preserve their observed heading, including
  belt-to-chest conversion feeds. The first turn belongs on clear ground, not
  on the live source belt; detours retain the same source-direction constraint.
- Route around established infrastructure. A blocked endpoint should trigger another candidate or a safe failure.
  A dedicated feedstock with a solid output keeps two clear tiles ahead of its
  outlet. Its own pipe routing, construction coverage and power plans share
  that reservation so the downstream belt can connect later. The drill survey
  uses the same footprint as final placement when choosing a site and heading.
  A new dedicated science row builds one straight output trunk and reserves
  splitter tap clearances. Each additional consumer funds one tap. Construction
  bots recover the selected trunk belt and install the splitter and branch.
  The original outlet stays fixed, and the saved branch becomes routable after
  acknowledgement and installation readback.
  Dedicated iron and copper consumers reserve plate throughput on the owned
  foundation output. The first consumer funds the trunk and its splitter.
  Later consumers add one named outlet apiece. Native readback checks the
  installed adapter, belt links and item purity. Admission accounts for the
  existing mall provider's requester draw and the other science reservations.
  A shortfall returns `needs_extend` with the plate and the required rate.
  Existing feedstock bindings still resolve on checkpoint reload.
  The 6, 12, 18 and 24 furnace layouts share an output heading. Growth hands
  over the overlapping part of the trunk in the refinery cutover and retains
  the consumer outlet positions. The district saves the selected tier before
  construction or funding can yield. When connected drills supply more ore
  than the installed tier can smelt, the next extension grows only the refinery.
  The existing provider stays active while its replacement hardware builds.
  Dedicated circuits, gears and copper cable reserve belt capacity for science.
  A mall stock request can grow the same row for combined demand and commission
  one capped passive provider. A reserved tap prioritizes the through belt.
  Older rows can use a clear side pickup and reserve its draw before attaching it.
  An offset dedicated-row continuation can return to a clear surface corner
  when the fixed outlet's straight approach is physically blocked. The corner
  faces the original outlet and reserves its approach away from other feeds.
  When a dedicated drill feeds an adjacent smelter, its site survey also checks
  the prospective furnace, inserters and ore-safe supply anchors. The smelter
  resamples that clearance before spending its construction bill.
  The first belt-fed lab packet surveys two clear approach tiles west of each
  inlet. Its individual supply routes have a larger bounded search budget
  because the four producer outlets may stand in different districts.
  An exhausted belt-route search reports `belt_bridge_unroutable` with source/
  destination and surveyed belt endpoints, direction constraints, attempted
  tiers, route limit, and planner reason. These details survive mission-blocker
  persistence; diagnostics do not relax route legality.
  For selected `research_labs` operations, the first `search_limit` from a
  dedicated belt link also records a `belt_route_search_limit` invocation fact.
  It captures the failed attempt's endpoint headings, reach, bounds, turn
  flags, search budget, and ordered typed occupancy. The occupancy includes
  the native survey, pending footprints, combined reserved tiles, perimeter,
  discharge exclusions and any exclusions from earlier tunnel-pair checks.
  The complete compressed snapshot is capped at 96 KiB before base64 encoding.
  An `over_limit` fact marks a case without a complete snapshot. In the frozen
  Python revision, pass the invocation fact to
  `orchestrator.belt_route_evidence.replay_search_limit` to rerun that search
  offline.
- Diagnose supply, delivery, inserter throughput, machine speed, and machine count in that order.
- Repair existing capacity before duplicating it.
  A compact steel seed tries the nearest legal direct-starter sites in survey
  order until one candidate is collision-free, rather than giving up after the
  first (2026-11-18: a retained starter provider chest blocked the first
  candidate in every merged-main operation run, 0/40 seeds sited).
  A constructor-owned direct-mining steel seed whose exact drill has an empty
  native mining-area census can reuse its steel furnace and provider. A shared
  belt route uses a side pickup from an observed, pure-iron output terminal to
  a clear furnace-edge inserter within the existing medium-pole supply. The
  through terminal and its future splitter seam stay clear for normal district
  promotion. The source pickup uses the existing funded power-connection
  operation. The complete additive route, including both new belt endpoints,
  is funded and persisted inside the existing episode steel-seed sidecar before
  submission; retries bind the original seed and source unit identities and
  reuse that route. Unknown census, changed identities/recipes, mixed source
  contents or blocked intakes defer without selecting a destructive remedy.
  Submission and observed full construction establish separate baselines;
  earlier buffered output cannot earn recovery-delivery credit. Increased
  furnace crafts and increased steel in the exact retained provider are then
  recorded separately from submission. No seed entity is retired by this feed repair;
  the later steel-district promotion and its admission gate remain unchanged.
  If reservations or occupancy prevent a complete belt route, the shared
  low-demand transport rule can admit a requester beside the same one-furnace
  intake. This option requires an existing requester in transferable,
  uncommitted, allocatable stock, so
  manufacturing a logistic chest cannot recurse into its own steel dependency.
  The requester and powered inserter use the same funded, persisted recovery
  transaction, logistic-coverage operation, construction witness and later
  craft/provider-delivery baselines. Funding retries also keep the stock-only
  constraint; a missing requester yields without requesting its manufacture.
  Normal seed retirement recovers the owned logistic feed through bots after
  replacement steel delivery is proven. Existing belt selections remain bound
  across restart. Candidate facts distinguish source pickup conflicts from
  downstream route attempts; district reservations stay protected.
  For a journalled chest-fed assembler row, recovery reads the exact selected
  recipe row and declared feed prototypes from scoped acknowledged invocation
  plans, including construction-shortage outcomes. Constructor-derived endpoint
  identities resolve the selected per-ingredient modes; current demand and the
  chest found live cannot change that choice. The mode is retained through both
  endpoint validation and transport execution. Missing, conflicting, uncertain
  or superseded provenance stays unresolved; upstream work triggers a recheck.
  Recovery proves constructor feeder/lane/inserter positions and directions,
  and rejects later removals, rotations and incompatible ingredient requests.
  Compatible requester count/cap updates do not change the selected feed.
  This recovery covers the default fast-inserter/transport-belt, three-tile
  east-flow chest-fed topology. Other inserter tiers that change feeder counts
  remain unresolved. Recovery also matches the selected single-input permanent
  conversion layout, which takes a full-bus inlet and unloads into one
  inventory-capped provider when requested. Missing recipe declarations and
  legacy dispatch fences keep repair unresolved. Non-journalled deterministic
  callers retain the existing constructor-default validation. Successful routing and craft recovery remain
  runtime evidence, separate from choosing the correct contract.
- Change the tier of an owned machine through Factorio's native upgrade order,
  never an overlapping ghost or a destroy-and-rebuild pair. Scope every order
  to the explicit surface and force, require the expected source prototype at
  the exact position, and preserve the active recipe as an ownership guard.
  Construction bots perform the replacement and recover the old machine. A
  downgrade is legal only when the replacement prototype supports the active
  recipe; completion is observed only after the target prototype is live.
- Keep mall reserves distinct from sustained intermediate demand. Promote intermediates to full lines when measured demand justifies it.
  Small mall expansions can still cover startup and intermittent equipment
  orders. A promoted line should serve its sustained downstream production by
  belt and deliver surplus to a provider in the equipment mall's logistics
  network. Promote the next intermediate when its own downstream volume grows.
  For example, transport belts can feed green science and faster belts, and
  electric furnaces can become a recurring production-science input.
  Observed consumer draw uses the summed effective crafting speed of working
  live machines, retaining counts by prototype. Tier-spanning counts never
  inherit the recipe's planned machine speed. Missing effective speed remains
  unknown and defers line planning; ghosts and nonworking machines add no draw.
  This instantaneous input requirement is distinct from measured delivery or
  sustained production. Proposed layouts still use their selected tier rates.
  Explicit `produce_finite` can satisfy an absolute bill target through existing
  owned mall loan/vacancy operations without admitting another cell. Its
  `finite_batch_facts` observation reports pending ownership, active loans,
  candidate rejection reasons and selected complete hardware; unknown surveys
  cannot authorize reuse. It retains the existing temporary-item catalog,
  producer/anchor protections, origin exclusion and release semantics. Standing
  persistent-producer choices and the bootstrap cap are unchanged.
  Long-handed inserters remain unsupported by this batch catalog. PM replays
  opt in with `--finite-bill-batches`; ordinary funding remains the default.
  Prerequisite bills compare complete requirements against allocatable stock,
  retaining completed loan credits. Recursive funding adds only the resulting
  deficit to the failure-time network level. Feasibility is re-observed before
  dispatch; it is not an atomic configuration guard or evidence of delivery.
- Treat fluids as type-safe networks; never mix fluids through an implicit shared pipe.
  Opening oil links use bounded land, underground-bypass, wider-land, then
  water-crossing attempts. Reuse the validated route for both placements and
  purity segments; never replan already submitted transaction geometry.
- Generate fluid-machine layouts through rotation, reflection, and structural
  expansion operators. Reject collisions, unreachable attachments, and fluid
  mixing first; among legal candidates minimize the complete routed pipe bill,
  pole bill, occupied land, and expansion seam. A compatible even-sized row may
  grow as two opposing half-rows sharing one same-fluid connector seam instead
  of extending indefinitely in one direction.
- Base capacity on rates and live game facts, not machine counts alone.
  Keep current working count, live machine count and output backpressure
  separate. A powered, active machine with full output and solid ingredients
  ready for its next craft contributes to a promotion's capacity estimate;
  ghosts, empty inputs and finite stored output do not add a production rate.
  This estimate does not establish sustained delivery: promoted lines still
  require a validated feed route from their actual producing source.
  The current survey aggregates matching machines across the surface; it does
  not prove that all credited capacity reaches the selected feed endpoint.
- Site persistent refineries by the complete transport bill: preserve legal
  input/output flow, minimize ore-belt plus plate-belt length, then prefer the
  output nearer current demand. Reserve the full expansion footprint at that
  site so later six-furnace modules can extend without relocation.

## Mall requester multiples

Mall requester multiples start at the bootstrap value (the standard 15-second
supply formula, e.g. 4 for an assembling-machine-1 with a 2-second craft) so
early bootstrap does not overload the factory. No multiple rises until
advanced-circuit production is observed; then the 4-level multiple is released
to 15 (electric-mining-drill and similar items), which justifies promoting them
to full assembly lines of at least six machines. Line promotion itself is
gated separately and is not changed by the release.

## Production lifecycle invariants

- Iron and copper start with one removable direct stack: one drill outputs
  straight into one electric furnace, then one inserter publishes plates to a
  provider chest. Stone-brick uses the same output stack with two perpendicular
  drills feeding its furnace. These starters use no belts, requester chest, ore
  intake, or bot haul, and may use small patches unsuitable for a persistent
  district.
- Startup builds the iron, copper, then stone-brick starter before attempting any
  complete mine-to-refinery foundation. Once a starter produces plates, the
  complete system's missing belts and inserters are ordinary construction
  demand and must remain visible to the mall.
- A starter drill is temporary bootstrap capacity, not a one-drill persistent
  resource district. Exclude it from managed-mine discovery and phase counts
  while the independent six-drill belt collector and refinery are built.
- Migration is build -> first delivered output -> retire. The bootstrap may
  retire once an owned replacement furnace completes a craft and the matching
  item is observed in its exact provider chest, with generated power verified.
  Remaining drills, furnaces, or inserters need not be complete; their ghosts,
  reservations, and mall bills remain active. Check delivery during construction
  polling, not only after the full blueprint finishes. The deterministic loop
  starts this retirement itself; in a Laya operation session only the selected
  `retire_starter` starts it, and other operations only resume a `retiring`
  teardown. Persist the exact drill
  position, output direction, and pole side before ordering any teardown, so a
  bot timeout leaves the district `retiring` and the next pass re-issues the
  same orders instead of failing. Then the starter drill, furnace, and inserter
  receive exact deconstruction orders. The starter's passive provider is
  retained (district state version 2, `retained_providers`): its stock stays on
  the network and it is reclaimed only once empty. Retirement waits for
  construction bots to recover those entities and their contents into
  logistics; it must never destroy them. No bot teardown is ordered while
  logistic storage cannot take its cargo: the shared probe counts each target's
  own item, inventories, held stacks, and belt lines, credits partial stacks of
  the same item, and requires empty stacks in a network whose construction area
  covers every target. A target chest's own stacks are not destination room;
  filtered or deconstructing storage is not generic room, and a network
  covering only some targets leaves coverage unknown. Unknown coverage raises
  a typed `teardown_storage_wait` supply wait, not a
  tool failure. This applies to the shared starter helper, mine retirement, and
  promoted mall halves, which use bots instead of destroying entities with
  their contents. After the production entities are
  gone, an empty starter-pole leaf is pruned back one pole at a time; pruning
  stops at a consumer-supplying pole or a pole needed for connectivity. Empty
  poles with multiple neighbours require an observed alternate copper path
  excluding that pole (bounded to 64 surveyed poles); geometric reach alone
  never licenses removal. Each removal is followed by a fresh survey. Legacy requester
  cells and their recognized mine-side
  intake follow the same recoverable teardown, but are recognized only so old
  saves can retire them; new starts must not create one.
- Once provisioning records a replacement origin, mine haul head, exact
  transport actions, and complete reservation, those identities are canonical
  across retries. A retry reconciles the same entities and ghosts; it must not
  extend the collector through its own haul route, re-route around that route,
  or resurvey a new refinery because the original block has become real or
  temporarily has no output. If another project consumed a construction item,
  reconciliation queues that exact shortage through the mall and retries the
  persisted district instead of aborting or replanning it.
- Later district expansion is a separate transaction from opening-foundation
  readiness. The original live six-furnace module remains sufficient lifecycle
  evidence while future modules construct, and recipe surveys may not undercount
  owned but temporarily unset furnaces. Persist a larger replacement footprint
  only after its executor submission is accepted; a rejected material preflight
  leaves the prior ownership record unchanged.
- Automation science may overlap final pioneer teardown only when both metal
  replacements retain their full lifecycle reservations, match the exact
  opening six-furnace module, and have measured output. Otherwise the gate
  resumes the named district and reports whether it must reserve the district,
  construct the replacement, or repair its power or transport. Starter absence
  alone is not the readiness signal.
- A migration is incomplete while any recognized starter drill, furnace or
  inserter remains. A retained passive provider is not machinery; producing
  plates somewhere else is not sufficient evidence.
- Extraction grows in complete six-drill checkpoints:
  `6 -> 12 -> 24 -> 48 -> 96`, but measured demand chooses when to advance.
  After advanced-circuit output releases the independent mall, iron demand continues
  the same doubling policy beyond 96 and may advance into later validated
  refinery generations. New iron transport uses fast belts once their producer
  is proven; held fast belts, undergrounds, and splitters replace exact
  ledger-owned yellow infrastructure opportunistically. Collision, ownership,
  and coherent mine/refinery checks still apply to every increment.
- Managed paired mines own their power grid. One substation sits immediately
  outside each three-column/six-drill module and directly wires adjacent mine
  modules; its wires may cross the ore patch. Mine planning must not replace
  this lattice with a generic medium-pole bridge or reserve the mine interior
  against its own substations. A longitudinal 12-drill expansion adds its
  second grid substation, while a splitter-fed parallel row adds matching lower
  grid substations.
- After all three starters, startup opens a direct six-furnace iron foundation,
  then copper, then stone-brick. Between those explicit raw steps, a standing
  intermediate may start only when every direct input is already working or
  has produced output: gears follow live
  iron, cable follows live copper, and circuits follow their live feeders.
  Intermediate requests never recursively choose or open a missing raw
  foundation. Steel, oil, and later materials remain demand-driven.
- Opening iron and copper foundations use regular belts throughout. Their
  complete mine, haul, and refinery bill is queued against the working regular
  belt producer; partial fast-belt stock cannot promote the blueprint into a
  tier whose producer is still gated.
  Longitudinal mine expansion preserves the selected belt tier as well.
  Affordability checks never substitute transport prototypes in an expansion
  delta: existing collector tiles and exact removal actions keep their
  identities. Later changes use the ownership-checked native upgrade path.
- Metal refineries grow with their mine in complete six-furnace modules. A
  12-drill phase targets 12 furnaces and a 24-drill phase targets 24; mining
  productivity headroom must not skip a module or double the requested block.
  New-mine rows scale with the recipe's own ore-per-product ratio instead:
  iron/copper open three drills per row while stone-brick opens six, so 12
  drills feed 6 stone furnaces at the same tightness; narrow patches still
  fall back through patch-fit.
  The provider is a construction-storage side tap, not the main output path.
  It retains a fast inserter as the refinery grows; sizing that tap for all
  furnace output must not force a bulk-inserter/advanced-circuit dependency.
  Before removing the old outlet, verify the exact new passive provider is
  installed and belongs to the logistic network covering the old position.
  For an uncovered chest, stage a funded roboport extension with the smelter
  footprint reserved and read the network again. Keep the old outlet through
  construction, missing readback or a split network. Check service again
  before committing the tier, including recovery after a cutover. The decision
  survey records stock and network membership for the committed and pending
  providers separately. Furnace discharge alone cannot prove bot pickup.
- Steel normally begins after the opening iron district is verified and its
  pioneer retired. The existing cycle-break path also admits the fully funded
  seed before retirement when the exact replacement is marked submitted and
  the pioneer provider has verified iron output. Planning a foundation or
  placing only its mine ghosts does not establish that submission state; the
  observed partial-submission/pole cycle remains an unresolved adapter issue.
  One compact furnace takes plates directly from an existing iron
  belt through an inserter and outputs to a provider; it has no feed belt or
  requester. Siting checks its complete footprint and the iron district's
  expansion reservations. If no belt-side site fits, a free ore patch may host
  a compact drill -> iron furnace -> inserter -> steel furnace seed instead.
  The funded seed and its exact identity persist per episode across retries.
  Its startup pole reserve and full construction bill share the same material
  project, `conversion_steel-plate`, at priority 100. A resumed active legacy
  `compact_steel_seed` reservation is merged into that owner before its duplicate
  claim is completed. Unrelated project reservations remain intact. Restarting
  preserves the full bill, including a submitted constructing state, instead of
  replacing it with the original two-pole estimate. A nested material shortage
  during conversion recovery queues its bill once and yields to the scheduler;
  it cannot recursively retry itself or swallow hard planner failures.
  Pipe production is not a prerequisite for this beltless steel seed.
  After advanced-circuit production is proven, a complete six-furnace steel
  refinery replaces it. A normal splitter is added beyond an unused iron-belt
  terminal, preserving the existing provider and leaving the second output
  available; no existing belt is reversed or removed. Candidate sites near
  the mall are compared by full feed-route cost before placement. Steel's
  measured furnace demand joins ordinary iron-capacity planning. Bots recover
  the seed after first replacement steel is observed in its provider, even
  while remaining machines construct; the delivery witness and retirement
  persist separately from full completion. Shared power remains protected.
  Both stages remain fully funded.
  Steel is a persistent conversion stage, not a mall recipe: it never claims a
  compact assembler slot or passes through mall reserve policy.
- Planner-owned roboports are movable service infrastructure. When one blocks
  an owned refinery extension, place and power a connected replacement outside
  the future footprint before removing the old port. Production infrastructure
  remains authoritative and must be routed around or reported as a conflict.
- End an east-flow collector immediately beyond its drill row, then route from
  that stable haul head. Longitudinal expansion owns the reserved corridor west
  of the head; it must not buy an unused eastward belt tail. If the owned west
  corridor is full or blocked, add a parallel collector through an explicit
  splitter instead of opening a duplicate mine.
- Furnace expansion must include enough mine and transport capacity to feed
  it. Any coherent demanded mine/refinery expansion may be placed as pending
  ghosts before every construction item is stocked only when every missing
  item has a producer and every solid prerequisite traces back to active raw
  extraction. Collision, ownership, and duplicate-pending checks still run
  first, and missing items stay queued. An owned foundation with a larger
  refinery tier selected completes that tier before it submits more drills.
  Before selecting another tier, check the current district's smelter and
  ore link plus the acknowledged collector placements recorded for that
  product and episode. Recheck at dispatch. Pending or missing parts block
  growth even when all six furnaces stand and nominal drill capacity
  exceeds smelting capacity. Resume a bound cutover under its own guards
  because it may already have retired parts of the prior tier.
  A later mine survey defers while its own ghosts are pending. A
  construction/coverage/power/output wait yields to queued mall work instead
  of spending the whole pass polling. The pending district retains its bill
  and prevents another expansion from taking that pass; optional core-mall
  promotion also yields to binding construction. A submitted growth packet
  waiting for safe cutover retains binding material priority. No timeout
  increase or duplicate blueprint is needed to let its suppliers run. A
  supply-starved refinery triggers mine or transport repair, never an isolated
  furnace block.
- Construction stock is allocated through an episode-scoped material ledger.
  Each controller survey also reconciles the live remaining entity-ghost bill.
  Unfunded ghosts restore binding mall demand even after a producer batch was
  credited or a starter retired; historical crafts cannot satisfy still-visible
  unfunded ghosts. Stock-covered ghosts do not demand duplicate production.
  A submitted foundation turns its ledger project `constructing`, which no
  longer counts toward mall targets, so a compact cell's shortage targets fold
  the same live ghost bill in themselves (both runtimes; 2026-11-18, merged
  main smoke3: an operation session sized a 2-inserter loan against a
  refinery whose ghosts owed 28).
  Every named project records its complete item bill, current reservation,
  source producer, expected rate, and ETA. A compact producer reserves its
  whole standalone cell plus one recipe craft before it recursively schedules
  prerequisites; nested producers therefore protect every requester/provider
  chest needed to reach first output. The cell starts building once half the
  bill is stocked and every missing bill item already has a scheduled supply
  chain; the reserved remainder arrives while ghosts construct instead of
  blocking placement behind the slowest ingredient. Starter caps limit idle inventory only:
  a blocking project raises its producer target to the exact scheduled bill.
  Producer reservations remain held through construction and release only
  after measured output; an impossible self-seed is a typed supply wait rather
  than a generic no-progress failure.
  Reusing a transient submission name renews its construction bill, even when
  its item counts match the previous build. Funding also subtracts the live
  bill of other unbuilt entity ghosts: submission does not make their stock
  free before bots collect it. Exact same-prototype ghosts at the current
  plan's positions are excluded so retries do not pay twice. Shortage targets
  include both the new bill and those pending commitments. This protects the
  steel seed's pole reserve while independent foundations build concurrently.
  Additive ghosts may wait for future production, but cannot bypass another
  active project's reservation for a missing construction item.
- A compact producer that needs its own requester chest may borrow one duplicate
  copper-cable or gear assembler long enough to make the aggregate requester
  seed reserved by the ledger. The borrowed cell recursively makes missing
  solid prerequisites first, adds a uniquely tagged ingredient section to its
  existing requester, and restores its original recipe and request group after
  the seed is measured. Configuration is existing-entity-only and fails closed
  if the planner-owned cell has disappeared; it never creates a replacement.
  This is recovery after the mall has duplicate cells, not the cold-start
  source: no bootstrap profile supplies free requester chests. Existing stock
  or production must fund every chest; an impossible cold-start dependency is
  a real supply blocker, never permission to insert items.
  A permanent half-cell refresh also surveys its shared requester and clears
  obsolete `mall:*:<side>` sections for that half only. The opposite machine's
  side remains untouched, so one chest converges to at most its two live
  recipe groups instead of accumulating retired recipes.
  Stock-gate refreshes configure existing machines only: they reserve no
  replacement assembler. Resolve actual per-position tiers in one survey,
  including mixed upgrade rows, and refresh the gate again when a tier changes.
  Missing or ghost targets defer for re-observation rather than becoming a
  collision error or silently placing a replacement.
- Reduced supply begins entirely on assembling-machine-1 and regular inserters;
  neither upgraded tier is part of the starter contract. Solid compact cells,
  including the permanent assembling-machine-2 and fast-inserter producers,
  are assigned tier 1 from the live machine-category catalog. Once the first
  full iron foundation is built and its owned replacement has measured output,
  the mall queues AM2 replacements immediately, without waiting for copper,
  plastic, logistics-chest production, or the complete core mall. AM2 orders
  require proven AM2 production and transferable stock remaining after material
  reservations plus a four-item construction reserve. Fast-inserter upgrades
  retain their later core-mall gate. Upgrades use native in-place bot orders, limited to one machine per pass. Pending upgrades are excluded from later batches, and mixed AM1/AM2
  recipe rows remain one observable line throughout the transition.
  Until advanced circuits have produced output, low-demand construction items are finite
  batches made by a recoverable recipe loan in an existing mall assembler.
  The loan changes the existing requester group and output gate, may mix the
  temporary product with earlier contents in the same provider, and restores
  the original recipe and requests after the batch. Permanent one-recipe mall
  slots become permanent only after advanced circuits release the independent mall.
  A finite cell's requester buffer is capped to the crafts in its current
  need-plus-margin batch plus 20% headroom (rounded up); it may not use the
  normal throughput window to warehouse construction components. Requester
  and buffer inventories are committed work-in-progress, not transferable
  construction stock: blueprint affordability and new-cell ingredient
  sourcing count only ordinary, passive-provider, and storage containers.
  The need-plus-margin squeeze applies only while starter metal carries the
  base; once the direct iron/copper replacements are healthy and released,
  pre-core items keep their grown standing reserve past the bill and build
  ahead instead of stopping at need-plus-margin.
  Optional core-mall promotion must yield unchanged supply waits to the
  queued-work scheduler in the same pass. A completed prerequisite may be
  stopped at its stock cap until its loan receives the next scheduling turn;
  that status alone is not a broken gate. Recipe configuration, restoration,
  or promotion consumes the pass for re-observation; observed craft progress
  alone must not let one optional batch monopolize scheduling. Coverage waits
  retain bounded polling. The same decision applies to forced-pool admission
  and chest-prerequisite admission.
  Concurrent recipe loans may run on different free cells: a batch for X and
  a batch for Y (or for X's precursors) each borrow their own cell and advance
  on their own passes, so the rotating pool makes several things at once. Each
  planner-owned cell hosts at most one loan, since paired halves share one
  passive provider. Only when no borrowable cell is free does a request for a
  different batch service the active loan through measured completion and
  restoration, defer the new batch, and retry it on the next pass; a busy or
  completed prior loan is never classified as an absence of borrowable
  capacity. Every controller pass also services completed finite loans after
  their stock demand retires, including batches with no optional spare margin.
  Their original recipe and requester group must be restored through the normal
  loan lifecycle; stock completion alone must not leave upstream capacity
  borrowed indefinitely. Completed spare ceilings also release without unrelated
  construction pressure; unfinished optional spares retain the existing handoff
  policy.
  A completed bulk construction loan stopped by its stock gate can return its
  donor when reachable, uncommitted stock covers the batch and every active
  named obligation for the item. Existing reservations stay with their
  projects. The handoff records the donor restoration and leaves delivery and
  build funding to their respective operations.
  Chemical-ladder handoffs use the same boundary: restoring a downstream loan
  ends the current pass, and the predecessor loan begins only after the next
  live observation confirms that restoration.
  A rotating slot may wait on a missing input only when that input has a live
  producer. It recursively switches to a missing solid assembler dependency
  when possible. If the missing dependency requires a furnace, fluid stage,
  extraction, or another external capability, it restores the active loan,
  establishes that capability, and only then borrows a slot again.
  A final step with zero crafts may reopen a credited prerequisite after the
  assembler reports ingredient shortage. The loan checks allocatable stock,
  physically local inputs, reachable stock and deliveries assigned to its
  requester. All four counts must be zero before it can replace the credit
  and persist a bounded replenishment step under the same loan identity.
  The resumed step needs observed crafts or transferable stock to advance.
  Logistic chest promotion has an additional recipe gate: passive-provider and
  requester chests first establish the dedicated steel-plate capability, then
  wait for a working steel-chest mall batch or its exact stocked chest seed,
  and finally for a working advanced-circuit producer. Steel chests remain a
  one-machine temporary mall batch (with a small margin) until the core mall
  is self-sufficient; they never open a rate-sized standalone conversion line.
  Permanent core-mall cells are not loan donors. Advanced-circuit admission
  still walks the chemical ladder through oil and plastic first, so a borrowed
  chest cell never requests an input that the base cannot yet make.
  Downstream chemical-dependent batches require observed predecessor
  production, not merely a few held ingredients. Unknown production telemetry
  defers admission explicitly; it must not silently authorize the recipe.
  Every loan persists both its blocking bill and an optional spare ceiling:
  it may keep producing useful extras while the slot is idle, but a competing
  batch preempts it as soon as monotonic craft progress proves the blocking
  bill was made. Binding construction retires at its exact transferable bill,
  without waiting for the optional spare margin. Completing that bill or
  proving a batch complete while another construction bill is binding releases
  spare production without waiting for a competing allocator call. Standing
  mall topology yields to binding work, including the pass that retires its
  final material, so the district can observe completion first. Required
  feeders still follow the selected batch's dependency path.
  The borrowed machine's stock gate always tracks the loan's
  current step target and is refreshed on drift; a bill-frozen gate stranding
  a spare-phase loan is configuration drift, not progress. Foundation-blocked
  items rate 100 while queued and retire with their demand; a binding loan
  below its blocking bill is shielded from preempt by non-binding batches.
  After both metal districts validate and release their pioneers, the
  controller stops scarcity-sized recipe switching. Cheap, high-volume
  construction consumables (belts, inserters, poles, pipes, splitters, and
  circuits) round up to a complete item stack and to additional complete stacks
  when the bill is larger. Expensive production machines retain their exact
  deployment bill: four required AM2s must not become a fifty-machine batch.
  Other recipe intermediates also retain their exact blocking bill, so four
  required iron sticks cannot delay expansion behind a hundred-stick batch.
  Electronic circuits and splitters begin filling as
  non-binding reserve work while the stone district opens. Before that phase,
  low-demand batches target their blocking bill plus at least 20% spares
  (rounded up, covering requester/buffer WIP), and retire only once that
  transferable stock exists. Upstream belt batches additionally reserve the
  recipe-derived draw of queued belt consumers plus two crafts of input that a
  stock-capped assembler can preload; three splitters therefore add 20 belts
  (12 consumed and 8 retained) before the ordinary spare/WIP margin. A demand
  whose bill is met in
  transferable stock while its loan keeps advancing without accumulation
  retires as drained; the cell finishes spares in the background. A lagging
  build names its transferable shortfall, locked WIP, and pending ghosts
  instead of waiting on force-wide stock that bots cannot spend.
  When either blocking stack has more than one minute of measured backlog, an
  existing one-machine producer may claim a second reservation-funded slot in
  the phase-bounded bootstrap pool. A lone transport-belt cell facing a large
  backlog may do the same. The extra cell still needs its exact bill
  and shared provider; it is capacity allocation, not free starter supply.
  A cell bill whose shortfall is reserved but flowing -- scheduled producer
  chain plus spendable stock on hand -- draws from that flow instead of
  waiting out the reserve; a stagnant stockpile with no scheduled producer
  still blocks. A coherent foundation's combined preflight and its submitted
  mine/refinery packets share one reservation transaction even when their
  persisted project names differ; a retry may not count its child packet
  reservations as foreign stock and demand a duplicate bill.
  Before advanced-circuit production, the compact mall retains an eight-assembler
  opening bank shared by anchors and rotating demand. Once every plate's initial
  six-drill mine is verified and there is demand, the reserved dense expansion
  bank may join it, growing the shared ceiling to twelve without the six
  requesters six ordinary pairs would need. Growth is demand-driven: a measured
  plate surplus over measured mall consumption, or an explicit blocked item
  (including any open material-ledger bill, which an operation session never
  promotes through the deterministic survey), plus a funded small
  assembling-machine-1 seed reserve. Long-handed supports are seeded in a
  paired cell after admission and checked per dense cell; requiring them first
  was circular (merged main 2026-11-18: 0/6 Laya runs ever held one, so the
  mall never grew past eight). Unknown six-drill readiness does not pass, and consumption is a rate
  from the engine's counters, never a stock delta. This protects finite seed
  logistics items while the complete future chemical/coverage bill is unknown.
  Plastic alone cannot release the ceiling: chests, electric furnaces,
  substations and roboports still require downstream production capabilities.
  Each concrete construction project reserves its exact generated bill under
  its own beneficiary identity; no speculative spare-cell reservation may hold
  the last items needed to build that beneficiary. Existing named reservations
  remain in force when advanced circuits release the slot ceiling.
  Before the advanced-circuit ladder can produce replacements, the finite kit
  logistic chests are budgeted for the required startup dependency cells. Each
  control pass holds every pending dependency's recipe-derived
  passive-provider/requester requirement (the long-handed dense-support seed
  and the core logistic-chest producers) and releases it as soon as that
  dependency is established. The hold is not an owner: committed construction is protected, and
  complete producers that replenish held items can draw it. Other whole bills
  are funded from the unheld pool before partial reservations; allocated
  claimant chests reduce the remaining hold instead of counting twice.
  After advanced circuits, there is no additional global slot ceiling; the
  layout separates forty-eight permanent per-item halves
  from twelve demand-driven halves. A recipe's first cell is allocated from
  the permanent bank; temporary duplicate capacity may use only the demand
  bank, and reclaims never take a permanent cell. Before advanced circuits, core-mall
  requests may not bypass the shared ceiling; when it is full, core promotion
  or a blocked ordinary demand reclaims an idle completed non-anchor temporary
  slot and converts it in place. After advanced circuits, measured demand above
  5/s can propose a complete six-assembler direct line. Optional promotion
  compares a conservative electricity estimate from observed accessible supply
  distances and live robot speed/payload/energy costs with added machine/inserter
  demand. Cheap low-demand requester transport remains valid. Unknown energy
  facts retain the existing capacity/backlog policy, and an observed capacity
  shortfall cannot be vetoed by cheap transport. These are planning estimates,
  not measured network savings. This applies to gears, cable, circuits and belts. Its
  inputs use line-to-line belt delivery with logistic requesters disabled.
  Single-input promoted lines use a direct belt bus. Their funded build bills
  include the splitter that prioritizes the continuation and sends surplus to
  the existing provider tap. A circuit block sizes its cable companion for its
  own draw plus observed working draw from other recipes. Once
  a circuit request exceeds the
  capacity of two circuit cells (by live rate or queued work beyond their
  patience window), it is not assigned a third mall half.  The controller
  builds the first dedicated block instead: six electronic-circuit assemblers
  plus the recipe-derived nine copper-cable assemblers, expands copper and
  iron to their measured input rates, and releases the replaced compact halves
  only after the direct lines are healthy.  Copper cable enters the circuit
  input as a full continuous belt while iron sideloads the remaining lane;
  the resulting 36/s aggregate bus requires an express-or-better belt.  The
  provider chest is a side tap for construction storage; the primary belt
  remains continuous for downstream production.  The cable block's 27/s
  output still lands on one output lane, so it requires a turbo belt; the
  circuit input bus itself is express-or-better.
  Monotonic loan craft progress counts as controller progress even when bots
  consume each output before it can accumulate in provider stock. The loan tag
  persists the absolute stock target of every completed prerequisite step, so
  a consumed gear/circuit/belt batch advances toward the parent recipe instead
  of being manufactured again. Once a parent step starts, incidental stock
  churn cannot push the rotating assembler backward into a completed child.
  Pipe has an additional lifecycle boundary. Before plastic output, pipe is a
  finite rotating batch and the borrowed slot is restored. Once plastic
  releases independent cells, pipe may become permanent; at that point the controller
  converts a stocked low-demand building slot in place, reusing its assembler,
  requester, inserters, provider, and power instead of funding another compact
  cell.
- The controller's outer pass limit counts non-progress decisions. A pass is
  credited back when required stock grows, pending ghosts fall, a recipe loan
  advances, an observed built-roboport frontier moves closer to its declared
  coverage target, or the outstanding-work state changes. A replacement
  next-hop ghost may keep the aggregate ghost count flat, so frontier credit is
  keyed by surface, force, coverage purpose, and target and advances only on a
  strictly closer real roboport. A pass serves up to three
  ready mall tasks: each item is attempted at most once, and a deferred task
  does not prevent another ready peer from using the remaining pass budget,
  so independent cells and loans build concurrently instead of one per pass. The consecutive unchanged
  pass guard remains the tighter detector for real contradictions. Unchanged
  mall requester, provider-limit, and stock-gate configurations are submitted
  once per run and refreshed after any recipe-loan reconfiguration.
  Within a run, a dedicated mall provider limit stays monotonic: a smaller
  incidental demand cannot shrink a reserve already being filled. Its item
  stock gate does not: the gate is recomputed from the current demand plus the
  legitimate reserve, reconciled for requester-held work-in-progress that the
  logistic network counts but a bill cannot spend. Following current demand
  lets a standing cell stop once the useful target is covered instead of
  filling to the largest target it ever saw (a one-off 600-cable circuit seed
  otherwise pinned the cable cell indefinitely), and resume when a new open
  bill appears. Deliberate shared-provider loan mode remains uncapped and
  restores the dedicated policy after the loan.
- Core-mall readiness distinguishes installed capacity from current crafting.
  A real powered, non-loaned assembler stopped by its verified item-specific
  logistic stock cap is ready when that same network holds the cap quantity.
  This exception does not prove chemical production or unlock plastic/advanced
  circuit milestones; those still require observed production.
- Pending mall batches are peers unless one appears in the selected item's
  recipe closure or declared compact-cell bill. A drill batch must therefore
  continue while splitter and inserter batches are also queued; treating every
  peer as a prerequisite creates a false circular wait around the single
  rotating assembler.

### Packed quad mall

The opt-in ops allocator can fit one north and one south producer at each of
the two staggered seed centers. North shares the west provider and south shares
the east provider. The existing horizontal machines, chests and shared
substation stay in place. An addition reserves one assembler, two long-handed
inserters, and a first craft. The arms reach the requester and provider from
the vertical aisle, so their stock and throughput bound the design. The paired
allocator can seed long-handed inserters and serves new work when attachment
is unavailable.

Attachment requires a built, same-force horizontal route, its current named
request section, a clear resource-safe vertical footprint, and room in the
provider. A requester with a loan tag or a provider with residual product from
a different recipe defers attachment. The retry uses its booked position and
verifies the built arms' pickup and drop targets before setting a recipe.
The executor checks both assembler units, their standing or unset recipes,
the requester unit and its groups, and the provider unit before any attachment
settings change. Attachment requires the executor's
`container_configuration_preconditions` capability.
Each machine has a named requester section and reads its own product from the
shared provider over green wire, capped at ten stacks or 1,000 items, whichever
is smaller. The new machine also watches its own product's demand-derived
logistic stock target. The provider has no inventory bar.

Standing pairs can still generate a mixture in the same chest. These local
gates leave headroom for normal in-flight output. A later horizontal loan
can add finished stock and returned ingredients to that common inventory.
A full provider can still block the loan's output or defer WIP recovery.
Existing loan tags and horizontal restoration retain their scope, and a
restored or promoted horizontal producer uses the item-specific chest gate.
Vertical producers are standing capacity and stay outside the horizontal loan
pool. The four vertical bays share space with the existing seed district, so
blocked sites and loan-heavy openings can realize fewer than four additions.

### Mall loans and capacity

- Iron gears and copper cable are permanent mall anchors. Recipe loans may
  borrow only a duplicate, leaving at least one assembler on each recipe.
  Before a saturated transport-belt cell promotes to a six-machine shared
  line, the dynamic mall allocator borrows the second cable cell: its requester
  first makes any missing gears, then switches to belts, while the two baseline
  gear assemblers and one cable assembler remain assigned. The loan restores
  the cable recipe when its reserve is full or another batch needs the slot.
  Each built gear/cable assembler reads its own provider over a green wire and
  stops at min(10 stacks, 1000 items) there (user 2026-10-15: the chest is
  shared, so it must not hold more than 1k gear or cable). A loan clears that
  circuit gate on the borrowed machine and its restore reapplies it.
- A collision-checked additive blueprint does not wait for every construction
  item to have a producer. Stage its reachable construction coverage, submit
  the ghosts, and promote the persisted exact shortfall as binding mall work;
  bots and producers then finish the job concurrently. Retrying an already
  submitted direct-belt mine in this
  additive mode services its power anchor without synchronously waiting for
  every drill before submitting the refinery; full district validation still
  gates starter retirement. Destructive cutovers
  and synchronous service infrastructure remain fully funded boundaries. The
  initial construction window is five minutes. Diagnose and remedy its local
  ghost backlog throughout that window; only a flat unresolved job may fail at
  the end (upstream production, delivery, bot or roboport capacity, coverage,
  or power). Synchronously awaited poles and roboports diagnose a flat ghost
  tail after ten seconds; if its construction item has no live supply chain,
  that item returns to the normal mall scheduler immediately instead of
  holding the controller for the remaining window.
- A partially built or unconfigured furnace cluster is pending construction,
  not recoverable capacity. Recovery may adopt only an exact planner-shaped
  six-furnace module; until a direct refinery has produced plates, repair its
  power/transport path instead of expanding its mine or selecting another site.
- Rank legal new refinery sites by surveyed ore route length plus output
  distance to demand, using basic blueprint interfaces within the standard
  expansion envelope. Use orientation to break ties. An eastbound collector
  facing away from its destination can turn at the first empty handoff if
  the alternate surface path uses fewer belts with no extra bends. Preserve
  occupied interfaces, the route budget and the inline refinery approach.
- New paired-mine siting has one global candidate budget across every possible
  future-reserve size. Each candidate row is surveyed once, then its supported
  reserve is measured; reserve fallback must not restart the same live RCON
  scan. The complete operation emits one timed `new_mine_site` survey event.
  A read-only new-mine result is reused across supply-only retries and copied
  before plan metadata is attached. Any submitted mine capacity invalidates the
  cached result because occupancy has then changed.
- A position inside a pole's supply area is not evidence that a power bridge
  was built. Capacity planning distinguishes existing coverage from a submitted
  network bridge and keeps measuring the actual connected grid.
- Every new electric pole, substation, and roboport is an ordinary
  construction ghost. Its item bill is reserved through the material ledger
  and supplied by the mall; the executor may not create service infrastructure
  directly. For these entity types, direct placement remains only as an
  upstream synchronous intent that the submit boundary converts, or in
  non-production sandbox fixtures.
- With `roboport_area_planning`, check diagonal construction gaps against
  Factorio's native construction networks before spending another port.
  Reuse requires a matching powered, built port within its prototype square.
  Construction and logistic coverage remain distinct. For each new hop,
  search integer centres up to 50 tiles away on each axis. In Factorio
  2.1.26 a pair separated by (50, 50) joined one network, while (51, 0)
  split it. Power poles cannot extend this limit. Use the same link test
  for pending ports, connected routes and refinery port relocation.
  Prefer clear science row and fluid cell sites inside existing construction
  coverage. Rank estimated port demand after protecting expansion aprons.
  Route and validate the actual belts and pipes before dispatch.
- With the same option, intersect the squares of legal port centres for all
  actual targets with the link squares of built ports on the same network.
  For a group wider than a service square, split the widest axis at its
  midpoint and serve the group containing the current target. Recompute
  after each built port. Where a shared site fits, prefer one port for
  the group. Otherwise retain the connected chain search.
  Minimize newly duplicated **50×50 logistics area** even on construction
  jobs. Count each shared tile once, breaking ties against third or further
  copies, then against planned port overlap, then against **110×110
  construction area** overlap. A ghost cannot prove service or anchor a
  link. A continuation must keep its next link and forward progress. Survey
  terrain and recheck up to eight alternatives per search. Retain funding
  and power checks. Allow extra medium poles to power wider hops. Keep
  relay footprints inside existing 55-tile construction squares with the
  usual one-tile margin and respect wire reach. Confirm native coverage
  after construction. Control runs retain
  the conservative 46-tile circular link bound.
- With area planning and `science_packet_forecast`, price each new science
  row with all routed feeds. Compare at most two additional sites after the
  first legal plan. Prefer an estimated stock fit, fewer missing ports, the
  four-slice expansion corridor, fewer total new ports, then less upstream
  crafting work, fewer bulk inputs and fewer placements. Preserve route
  legality and other owners' reservations. Save only the winner. An absent
  stock survey leaves first-legal selection intact. Estimated port demand
  is a geometric lower bound. The recipe calculation uses shared stock
  once and rounds up per product, stopping at bulk iron and copper plates,
  fluid-dependent inputs and unknown recipes. Base craft seconds describe
  recipe work without assembler speeds or parallelism. The estimate never
  dispatches speculative orders or replaces native coverage and funding.
- With area planning enabled, check the snapped tile centres of new requester,
  provider, buffer and storage chests against Factorio's logistics networks
  before dispatch. Missing or unreadable service holds placement. Stage supply
  first using the same reservations as the rest of the plan, then check all
  chests again after an extension, a stage callback or a placement retry.
  A single connected port should serve the current chests and, where possible,
  reach the rest of the build. Among sites with equal logistics overlap, favor
  coverage of future paired mall chest positions and extend outward toward the
  demand. Potential cells never trigger a purchase. Keep ordinary containers
  under construction reach alone. Configuration and removal do not buy ports.
- Construction coverage advances one reachable roboport at a time. The current
  network first builds a funded pole branch beside the planned port, then the
  port ghost lands powered in the same controller pass. A reachable in-flight
  port is credited by concurrent coverage requests even though it does not yet
  provide service; they wait for it rather than placing a near-duplicate.
  Observed power makes the port usable, and only then can its new construction
  radius build the following hop. Planning a distant destination never licenses
  a complete live pole line ahead of the bots. Direct plate starters and compact
  mall cells use the same power-first submission order so a coverage wait cannot
  strand their local machine grid. After starter construction, every local
  pole must also pass exact-anchor generation verification; pre-build supply
  coverage alone cannot certify the new starter's network.
- Emergency pole chains are planned at Factorio's actual half-tile medium-pole
  centres, and every adjacent edge is checked against the shorter endpoint's
  wire reach before submission. A successful placement report is still not
  connectivity evidence: the repaired target must observe generation, and a
  disconnected roboport remains eligible for repair on every later survey.
  Before committing a medium-pole chain, compare fully stocked big-pole
  routes with medium- or big-pole consumer hookups along a clear corridor.
  Substations are local distribution for building clusters, never new bridge
  trunks or bridge terminals, including remote chemical/coal roboport waves.
  Existing substations remain valid connection anchors. Seeded substations
  may fund local layouts; manufacturing replacements requires observed
  advanced-circuit production through the chemical capability gate. A packed
  consumer with no legal pole hookup fails safely instead of upgrading to a
  substation. Prefer fewer placements, or a stocked route when medium poles
  are unavailable. Long-reach routes check
  complete 2x2 footprints and the shorter endpoint's wire reach, and remain
  subject to the same material reservation and observed-connectivity gates.
  Bridges also clear exact booked replacement and transport tiles in the
  active bootstrap district ledger. Broader growth and service envelopes
  permit service placements where the district has no booked footprint.
- The base has one primary electric grid: every new pole, substation, roboport,
  mine, and production district connects to the highest-generation network.
  Capacity telemetry measures that same network, never a nearer island.
- Multiple consumers of one resource require an explicit splitter/manifold and
  throughput budget. Independent belts may not overwrite or reverse the same
  collector head.
- Oil refining, plastic, and sulfur form a source-local district. Its bootstrap
  capabilities advance in one measured order: pipe, steel, chemical plant,
  oil refinery, offshore pump, pumpjack, plastic, advanced circuit, sulfur,
  then sulfuric acid. Plastic is validated before the sulfur/water branch is
  attached; the controller must not ghost both product branches as one opaque
  startup bill. Site the
  chemical block near the selected crude-oil source, rotate the pumpjack toward
  that block, and start the pipe on the exact external tile beyond the complete
  3x3 pumpjack footprint before extending a long power, construction, or pipe
  corridor back toward the factory. Pumpjack siting reserves each complete
  3x3 body and its external output stub together. Later bodies and outlets
  avoid both reservations; if a preferred outlet is blocked, try the other
  rotations before rejecting that well. The opening and expansion selectors
  share this pure geometry policy in `planners/pumpjack_siting.py`; full plan
  collision validation remains mandatory. Opening oil packet geometry and service
  plans persist in an episode-scoped immutable transaction before submission.
  Retries and runner restarts reconcile that exact transaction rather than
  selecting a new site; live validation still gates each submission.
- The first refinery may use basic oil processing as bootstrap. Every later oil
  expansion uses advanced oil processing as one complete refinery-and-cracking
  block; heavy and light outputs may not be left without cracking consumers.
  Size refinery count against observed pumpjack throughput: at speed 1 a well
  supplies `10 * yield * (1 + productivity)` crude/s, while one refinery
  consumes 20 crude/s. A second refinery is not capacity when the wells cannot
  feed it.
- Accumulator production is an explicit chemical chain: sulfur plus iron and
  water make sulfuric acid, then acid plus iron and copper make batteries.
  Fluid-bearing recipes never fall through the solid mall-line planner.
- Processing units are a **post-MP4** expansion. Keep the preview in
  `orchestrator/processing_unit_preview.py` offline. Future dispatch requires
  earned mining-productivity-4 and strict C9, an enabled recipe, powered
  infrastructure, free inputs after committed draws, and an actual operating
  acid cell. Reuse or build that cell through `ensure_sulfuric_acid_cell`.
  Check water, sulfur, iron, acid output, pipe purity and the live header.
  The preview assumes the standard unrotated single-plant layout. It checks
  space and square coverage from a supplied network. Recheck each requester
  and provider against the native logistics network before placement.
- At speed 0.75, six AM2s can produce 27 processing units/min at 9 green
  circuits/s, 0.9 red circuits/s and 2.25 acid/s. The incremental acid
  draw requires 4.5 water/s, 0.225 sulfur/s and 0.045 iron plates/s on
  average. Three green requesters and one red requester buffer two cycles.
  Protect both belt approaches on day one. Feed green from the south first
  onto the south lane of the eastbound fast belt, red from the north onto
  the other lane. One ordinary lane cannot sustain green demand. After
  verifying each direct feed under load, clear its requester orders with
  guarded configuration and verify sustained output after buffers drain.
  Upstream belts and cutover still require live planning and validation.
- Plastic selects a coal patch local to the oil district rather than reusing a
  remote base-mall mine. Place its chemical plants near the midpoint between
  that coal source and the refinery, and feed coal by one continuous belt; a
  plastic requester and long construction-bot coal haul are not valid steady
  transport.
- Chemical construction coverage reserves the complete future pipe and machine
  footprint before siting roboports. Each required roboport hop and its power
  bridge are funded ghosts built inside the preceding port's construction
  radius; the controller observes that hop before advancing the chain. Charging
  may delay the next hop naturally. Every local oil substation is likewise a
  funded ghost and is connected once bots have built it rather than appearing
  directly when the plan is submitted.
- A remote chemical district is submitted as independently affordable packets:
  coal belt, power backbone, refinery/plastic machines, crude pipeline, plastic
  petroleum pipeline, sulfur machines, sulfur petroleum pipeline, and water
  pipeline. Reserve the complete future footprint first, then release every
  packet whose construction-item supply chain is active. Producers and bots run
  concurrently; do not warehouse the complete district bill before ghosting it.
  Construction polling spends one controller wait per window, not per sample,
  and a visibly shrinking local backlog may use the existing progress extensions.
- Offshore pumps require a straight orthogonal shoreline: water across the
  intake width, land across the output width, and the first pipe on the
  immediately adjacent land-side connector tile. The Factorio entity direction
  faces into water, opposite its land-side pipe output. Diagonal shoreline
  corners are not candidates.
- A product does not become a mine/refinery stage merely because its recipe has
  one raw-resource ingredient. Direct extraction is an explicit recipe role;
  assembler products such as landfill stay in the assembly path.
- A test may claim migration success only from the complete lifecycle outcome,
  including teardown. Mocked helper calls and source-text assertions are not
  acceptance evidence.

## Work-state taxonomy

All nonterminal waits and terminal blockers use the shared states `planned`,
`constructing`, `coverage_wait`, `power_wait`, `supply_wait`, `producing`,
`retiring`, `retired`, and `failed`. Each signal also carries a stable code,
details, and either `bug` or `intended_difficulty`; controller decisions inspect
those fields instead of matching human-readable log text.

These are also useful RL priors and reward features. They are not a catalog the learned policy must copy.

## Operation-session semantics

The merged tree carries deterministic-loop improvements that the integration
branch never had. Inside a Laya operation session
(`orchestrator/session_semantics.py`, default on, one setting:
`main_session_integrate_semantics`) they follow `integrate`'s semantics so
the decision layer sees the options, batches and construction it was trained
against: refineries sit by the transport bill around the reference point (no
live demand read), only the nearest parallel collector band is surveyed, mall
footprint legality does not refuse a chosen slot, the future mall grid
reserves nothing, standing non-anchor cells carry no network gate, requesters
keep their standard multiples, teardown orders need no storage-room proof,
a pending coal mine is construction in flight (no component diagnosis),
promoted slots are not retired, the plastic output packet claims no
dependency budget, and bridge hops search the coarse lattice. The
deterministic `run()` loop keeps every one of those behaviours unchanged.
The steel-seed site iteration above is shared by both runtimes.

Each builder branch names the behaviour it gates
(`session_semantics.BEHAVIORS`), grouped as Group 2A geometry safety
(mall-grid reservation, mall footprint legality, bridge-hop lattice, coal
component diagnosis), Group 2B layout policy (demand siting, collector bands,
per-cell substation funding, reserved-substation shortcut, standing gates,
released multiples, storage-proven teardown, promoted-slot retirement,
plastic dependency claim) and the protected Nov 18 starter-chest return
(retired starters return their provider chest in a session). A session
re-enables Group 2A (`ops_main_geometry_safety`), Groups 2A and 2B
(`ops_main_full_semantics`) or named behaviours (`main_behavior_overrides`)
only by opt-in variant; the protected return never flips.

## Offline four-pack factory

The [science bus planner](../../orchestrator/science_bus.py) sizes a factory
from pack ratios, game seconds per craft and products per craft. It sums
all uses of an ingredient before rounding the number of machines. Each
row has one collection belt. Splitters feed successive consumers and the
last turn releases the belt column for reuse. The planner validates
placement footprints and underground pairing. A single yellow lane is
limited to 7.5 items per game second. Split larger targets across factories.

Generate a blueprint, a ghost-only build plan and the equipment and inlet
requirements in a new directory with the following command.

```sh
python -m tools.plan_science_bus tests/fixtures/player_recipe_catalog.json data/science-demo --rate .1 --labs 5
```

For a faster first purple craft, add `--priority-pack production-science-pack`
and `--belt fast-transport-belt`. The selected pack's dependencies get
earlier splitter taps. The belt tier applies to the entire stamp, including
underground pairs and lab feeds. The green recipe still consumes basic
belts. The planner checks the transport unlocks and retains the original
lane capacity limit. Supply the equipment listed in `requirements.json`,
external power and five pure southbound feeds in the indicated order.

Factorio 2.1.26, prepared seed 9, 0.1 sets/s design, five labs, one run
per layout. Timings are the first positive native counter sampled every
60 ticks. Final counts use 1,620,000 ticks. The fixture provides equipment,
construction bots, resource patches, prior research and power. Separate
mines and chemistry provide the stamp's inputs.

| Row order | Belt | First purple (s) | First consumed (s) | Purple made | MP4 earned at tick |
|---|---|---:|---:|---:|---:|
| Standard | Basic | 627 | 655 | 2,115 | 1,445,308 |
| Standard | Fast | 479 | 494 | 2,121 | 1,440,301 |
| Standard | Express | 441 | 451 | 2,121 | 1,439,205 |
| Purple first | Basic | 487 | 567 | 1,680 | Incomplete |
| Purple first | Fast | 390 | 430 | 1,686 | Incomplete |
| Purple first | Express | 390 | 417 | 1,686 | Incomplete |

The standard order completed more research over this window. Earlier
splitter access helped startup and changed how much supply reached other
rows. Neither option changes autonomous runner defaults.

For a particular force, supply its recipe export with machine capabilities.
The export must cover every recipe in the layout. Use `--packs` for a
subset of the four MP4 packs or `--external-smelting` for plate and brick
inputs. The two integer values of `--origin` translate the plan and inlet
coordinates. The default 3,729-entity stamp needs an external power connection
and five pure belts entering from the north. West to east, supply sulfur,
plastic bars, stone, iron ore and copper ore. Rates are nominal design loads.
Lab speed, inserters, congestion and initial fill affect actual consumption.

This offline tool has no save access. It does not establish terrain,
ownership, power, stock, placement permission or a research queue. Laya's
[balanced start experiment](../rl/laya_variants/ops-science-balanced-start.json)
uses its normal incremental executor and the existing lab district. It
does not stamp the offline plan onto a world.

## Chained research lab grid

Fresh dedicated-science episodes reserve one central lab district before
producer and mall placement. The site is chosen near the base reference using
terrain, resources, existing entities and committed corridors. The
`dual-lane-lab-grid-v1` sidecar fixes the site's origin, row and column counts,
and the full grid and approach footprint before any ghosts are submitted.
MP4 reserves a 3 × 3 grid. The same template supports rectangular grids up to
the controller's 256-lab limit when the dimensions are selected at reservation.

Labs have 3 × 3 footprints on a four-tile pitch. Fast inserters carry packs east
along each row and south down the first column. Every lab is reachable from
the northwest intake lab. Medium poles occupy clear gap intersections on the
lattice and the grid takes its power from the existing network. Construction
can start with the intake lab and grow a reachable prefix through additional
funded bills. Once all required feeds verify, the MP4 menu offers the first
complete row of three and then the nine-lab grid. Each expansion retains
installed equipment and pack routes.

| Approach | Belt | Left lane | Right lane |
|---|---:|---|---|
| North | 1 | Automation (red) | Production (purple) |
| North | 2 | Logistic (green) | Chemical (blue) |
| North | 3 | Military | Utility |
| West | 4 | Space | Metallurgic |
| West | 5 | Electromagnetic | Agricultural |
| West | 6 | Cryogenic | Promethium |

Each producer connects to its own feeder. Opposing side feeds enter a straight
trunk and load their near lane. An empty rear belt keeps the merge straight
from the first pack onward. Each trunk turns into a separate intake inserter.
Uncommissioned feeders and approaches stay reserved, including the four
future Space Age belts. The dedicated MP4 producers supply belts 1 and 2.

The lab sidecar retains exact source outlets, installed directions, routes
and construction state. Older belt-fed row sidecars remain readable and
reconcile their original geometry. Native readback verifies producer outlets,
both transport lines on merged belts, merge parents, underground neighbors,
inserter targets, and power. Terminal-lane counts and the furthest installed
lab's inventory and working status describe the delivery sample. C7, C8 and
C9 still require the force-scoped science counters and, for C9, the earned
Mining Productivity 4 level.

## Deterministic power districts

Solar expansion uses fixed rectangular templates rather than opportunistic
clear-spot chains. A candidate unit has a complete footprint, clearance box,
poles or substations, accumulator bank, connection points, and adjacency
offset. The controller classifies each lattice cell, rejects a candidate as a
whole on any live entity, ghost, terrain, deconstruction order, reservation, or
pending-plan conflict, and builds at most one fully funded unit before
remeasuring. Power plans are tagged atomic, so the executor performs a
whole-footprint preflight before its first placement and refuses the complete
unit on any blocked coordinate. Sizing compares usable solar plus firm
generation and measured connected accumulator storage with bounded peak demand,
including night energy and recharge surplus; it stops when that metric converges.
Every Nauvis template contains one accumulator per solar panel; the power bill
and the placed geometry use the same 1:1 ratio.
Until advanced-circuit production is proven, solar/accumulator construction stays
gated. The seed interface is retained. A bounded temporary steam unit may bridge
a measured one-minute consumption deficit: one boiler, two engines, direct coal
belt, water attachment and funded bot-built poles. Missing construction items
return to mall scheduling. Its exact plan and episode identity persist before
submission and reconcile after restart. It retires through bots only after
solar/storage independently satisfy the night target. This new steam workflow
has offline geometry/restart tests, not live construction acceptance.
Factorio 2.1 energy rate values are J/tick: both prototype and interface rates
convert to kW with `value * 60 / 1000`. The 10 MW seed reports 166666.67 J/tick.
Steam uses measured consumption rather than all roboports' maximum charging draw.
After advanced circuits are live, power expansion uses the full 1:1
panel/accumulator template. If a measured deficit selects a unit whose materials
are short, the controller queues that unit's exact materials through the normal
mall scheduler instead of merely rechecking the same unfunded atomic bill.

## Blueprint-only deterministic construction

Every new entity is a material-funded ghost constructed by bots. The submission
boundary converts legacy `place_entity` plans for every prototype, not just
power infrastructure. Observed matching entities use `configure_entity` and
incur no new material bill. Settings requiring a real chest inventory are
applied after bot construction. The Lua executor independently rejects missing
player-force direct-placement targets before executing any actions.

No bootstrap inventory grants and no destroy/recreate requester shortcut are
allowed. Trash settings unsupported on a bot-built requester remain unsupported;
removing a real building to force those settings is forbidden. Sandbox/training
fixture creation remains isolated from the deterministic player-force runtime.

The same finite dependency budget is refreshed by Laya’s shared operations.
Discretionary whole bills draw only the unheld pool; claimant allocations
reduce the remaining hold, and partial dependency holds do not take unrelated
components before fully fundable producers.

Standing assembler cells receive a default cap even when the caller supplies
no gate. The target combines current open material bills, the requested batch,
and one normal recipe window / opening reserve. The existing advanced-circuit
release still controls the requester window; scarce startup caps still apply.
Registered built cells reconcile those gates between control actions, including
cached intermediate sources. A borrowed cell is not rewritten under its old
recipe. Gates can return to an earlier target after intervening demand.
