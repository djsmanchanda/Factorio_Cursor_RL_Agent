<!-- Path: docs/invariant_inventory.md | Purpose: Explain the generated runtime invariant inventory, its evidence statuses, and the curated properties it checks. -->

# Runtime invariant inventory

`tools/invariant_inventory.py` builds an outside-in inventory of runtime invariants
across `planners/`, `orchestrator/`, `training/`, `core/`, `factorio_mod/` and
`factorio_training_lab/`. It is a map of what the runtime refuses and what backs
each refusal. It is not a proof of the system.

```bash
python -m tools.invariant_inventory --out <dir>   # inventory.json, summary.json, summary.md
python -m tools.invariant_inventory --check       # exit 1 if a curated property's references broke
```

Generated reports belong in a dated `*_helper_runs/` directory, not in the repository.

## Item families

- **guard**: every fail-closed check found structurally. In Python these are
  `raise`, `assert` and conditional failure returns (a `*Failure`/`*Error`
  value, `(False, msg)`, `{"ok": False}`). In Lua they are `error`, `assert`,
  conditional `return nil|false, msg` and report-then-return. Each guard
  records its predicate (the enclosing branch conditions, not negations of
  earlier exits), the facts the predicate reads, and each fact's provenance:
  `param`, `self`, `call:<callee>`, `import:<module>` or `local`. A fact
  derived from `live_base`, `game_bridge` or an RCON client is marked `live`.
- **boundary**: static checks of cross-boundary assumptions:
  - Python-invoked command names must be registered in Lua.
  - Mutating Lua commands outside the sandbox helper and training lab must
    read an authorization payload.
  - Python functions that embed Lua queries are listed as an inventory.
- **property**: curated invariants in `tools/invariant_properties.json`. Every
  `enforced_by`, `unguarded_paths` and test reference is resolved against the
  tree on each run. If a code or test reference is broken, the property
  becomes `unknown`. Artifact references under `data/` are host-local and are
  only reported.

## Statuses

| Status | Meaning |
|---|---|
| `proved` | An exhaustive bounded check or a static whole-tree check holds for the stated `scope`. |
| `tested` | A test asserts this specific failure. Either it holds a phrase from the message (or its reason code) and imports the module or executes the Lua file, or it calls the guard's function under `pytest.raises(T)` and that function has only one guard raising `T`. |
| `model-only` | The evidence exists only against a Python fake or mirror of the other side of a boundary. |
| `unknown` | No such evidence was found. Some unknown guards record a `function-referenced` hint: a test calls the enclosing function, but the guard's branch is not shown to be exercised. |

A property's `fidelity` states whether its formal predicate itself has been
checked against the native engine (`native-verified`, `model-only` or `n/a`).

The three unbounded integer proofs use the optional Python package
`z3-solver`. The November 29 verification used Z3 5.4.1. Run the proof
tests explicitly to see their pass or skip status.

```bash
python -m pytest -rs tests/test_mining_site_batch.py::test_mining_survey_bounds_are_monotone_for_all_integer_origins_and_widths \
  tests/test_reservation_modernization_levers.py::test_hardware_credit_equation_is_idempotent_for_unbounded_counts \
  tests/test_fluid_routing.py::test_pipeline_window_formula_contains_any_legal_integer_path_projection
```

Linking favours precision over recall:

- Generic one-word literals do not count as evidence.
- Messages built entirely at runtime cannot be linked.
- Cross-file Lua calls are not followed.
- Command names built dynamically are not analysed.

Treat a status as a lower bound on evidence for each guard. Do not read it as
a coverage percentage of behaviour.

## `transport.underground_pairing`

The typed router formerly accepted clear tunnel endpoints even if a nearer
same-tier exit captured the entrance or a nearer entrance captured the exit.
The settled-layout requirement is
`pairs(W + P) == pairs(W) | P.underground_spans` for the observed occupancy
`W` and route `P`. Each projected ghost must also preserve the direction
and role of the endpoint it encounters.

A disposable Factorio 2.1.25 (build 88022) fixture uses `--create` and
`--benchmark` with a private write directory and observes
`LuaEntity.underground_belt_neighbour` on both endpoints. This is the 2.1
accessor for underground belts. It confirms the following rules within the
fixture's bounds:

- **A1.** The engine reports the flow direction on both inputs and outputs.
  A connected output lies downstream of its input in all four cardinal
  directions.
- **A2.** The first endpoint of the same prototype on the axis stops the
  scan within that prototype's reach. For a settled pair, both candidates
  point at each other and have opposite roles with the same flow. The
  fixture covers two mixed tiers, perpendicular headings and the reach
  boundary for all four vanilla Space Age tiers.
- **A3.** Opposite flow stops the scan as well. For example, an inner
  westbound pair at x=3→1 blocks an eastbound x=0→5 pair. When facing
  endpoints are mutual candidates but have opposite flow, projecting a
  ghost can reverse a neighbouring endpoint's direction and role. Building
  and deleting pieces of the same layout can therefore leave different
  endpoint configurations. A westbound input at x=5 reverses when the
  planner projects an eastbound input at x=0 before its exit at x=4.
  Projecting the exit first leaves the westbound input unchanged.

`RouteOccupancy.underground_pairing_conflicts` gathers same-tier endpoints up
to twice the reach along each involved line. The typed router checks proposed
and reused tunnel edges and the whole route, with the fresh occupancy when
supplied. A rejected edge can lead to a detour or no legal route. A conflict
on whole-route recheck returns `underground_pairing_conflict`. The native test
also runs `transport_occupancy_snapshot`'s Lua query to verify the survey
reads the role and direction from actual underground ghosts.
`stage_transport._underground_conflicts` remains an additional caller check
specific to same-heading regular belts.

### Verification

- `tests/test_underground_pairing.py` exhausts 1,000, 10,000 and 100,000
  closed corridor occupancies of lengths 5, 6 and 7 with respective reaches
  3, 3 and 4. It also checks 120 seeded 2-D grids, windowed versus full-line
  validation and a route with a foreign exit inside a wall.
- Across the three corridor bounds, the current router returned 8, 17 and
  42 plans, all valid under the model. The router at `383549c3` returned 111,
  310 and 3,187 plans, of which 103, 293 and 3,145 violated the model.
- `tests/test_underground_pairing_native.py` compares 114,012 native snapshots
  across 9,298 cases. Both ends agreed with the settled model. The ordered
  placement guard identified all 5,833 direction or role changes in 49,262
  ghost placements, including reinsertions. The fixture also observed 49,262
  revivals, 15,384 deletions and 104 direct placements.

`tools/underground_pairing_audit.py` replays dated declarations in individual
invocation directories and deduplicates identical recorded submissions for
the counts. The replay assumes prior submissions remained as declared,
including submissions with placement failures. Its report describes the
declared-layout model and cannot establish actual historical pairing. The
29 November 2026 sweep found zero conflicts in 1,660 dated submissions with
undergrounds across 551 of 4,090 retained invocation directories. Seven
additional unique submissions had no report tick and were excluded from
replay. The sweep read 1,709,899 file instances with 1,127,156 distinct
operation filenames and zero unreadable files.

### Limits

- The fixture covers one force, cardinal directions, normal-quality vanilla
  undergrounds and the tested construction sequences. It reads link metadata,
  including links to ghosts, and does not measure item delivery. Direct
  placement, deletion and revival are observed in the fixture. The guard
  models the typed planner's ordered additive ghost actions.
- Pairing coverage extends to the endpoints supplied by the caller's
  occupancy. Inherited or omitted entities, later player edits, removals and
  unobserved changes after the last snapshot require a separate observation.
- The legacy untyped bridge (`planners/belt_bridge.py::_belt_run`) sees only
  blocked tiles. The typed pairing property does not cover its stage bridge
  or steel feed paths.

## Adding a property

Add an entry to `tools/invariant_properties.json` with:

- `statement`, `formal` (when there is one) and `scope`;
- `fidelity` and `assumptions`;
- the enforcing code references;
- unguarded paths;
- evidence (`path::test_name`, or a `data/...` artifact).

Choose the status the evidence supports for that scope. The inventory
downgrades it to `unknown` when a reference no longer resolves.
`tests/test_invariant_inventory.py` fails on broken references.
