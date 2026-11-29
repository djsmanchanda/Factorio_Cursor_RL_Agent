<!-- Path: docs/testing.md | Purpose: Define truthful, tiered repository verification and its environment requirements. -->

# Test suites

Tests have one primary domain marker and may also carry cost or environment
markers. Marker assignment is centralized in `tests/conftest.py`; adding a new
test module requires placing it in the right domain or accepting the pure
contract fallback deliberately.

Default discovery is limited to `tests/`. Frozen campaign copies under `data/`
retain their historical tests as evidence; collecting them together imports
incompatible revisions and duplicates module names. To verify a frozen arm,
run pytest from that arm's code directory.

Primary domains:

- `contracts`: schemas, catalogs, pure planners, validators, and invariants;
- `deterministic`: mocked/replayed controller, lifecycle, and recovery behavior;
- `training`: disposable RL scenarios, rewards, policies, and evaluation;
- `ops`: dashboards, runners, shell managers, logging, and retention.

Orthogonal markers are `fast`, `slow`, `exhaustive`, `lua`, `loopback`,
`integration`, `source_tripwire`, `live_regression`, `deterministic_policy`,
`policy_constant`, and `experimental`. Source tripwires prove only that an
implementation shape remains present. They are never evidence that a lifecycle
completed or that deployed/live behavior succeeded. Prefer a behavioral test
(a call-order recorder such as `tests/support/run_loop.py`, or a scripted
survey such as `tests/support/line_plan.py`) over a new source-text assertion.

Policy and quarantine markers never join the fast gate:

- `deterministic_policy`: deterministic-showcase policy and breadth
  (`test_construction_stock.py` and `test_material_reservations.py` in full,
  plus marked cases elsewhere). Run it before freezing a campaign and on the
  scheduled suite. `test_reservation_stock_smoke.py` keeps the highest-value
  reservation and stock-gate invariants in the fast gate.
- `policy_constant`: a pin of one tunable value (a machine limit, rate limit,
  ladder, or fixed order). A failure after a deliberate retune means update the
  pin in the same change; it is not a safety regression. Express ordering and
  capacity checks relative to exported constants instead of adding new pins.
- `experimental`: cases that exercise quarantined
  `experimental/legacy_autonomy` code. They run only in the complete suite or
  on request and are never acceptance evidence.

The fast gate has a reviewed size budget in `tests/test_test_taxonomy.py`.
Repository-wide but cheap breadth (module-integrity checks over `tools/` and
`helper_agent/`) runs only in the complete suite; `test_undefined_names.py`
keeps the stronger undefined-name check over the runtime packages fast.

Default discovery is restricted to `tests/`. Frozen experiments and nested
worktrees under `data/` are evidence copies and must not be collected as the
current suite. Explicit paths still work for deliberate replay verification.

Use compact commands:

```bash
# Install the base dependencies, including NumPy and psutil needed at collection.
python -m pip install -r requirements.txt

# Per-change safety gate used by pull requests and pushes.
python -m pytest -m fast

# One domain without its expensive or external-boundary cases.
python -m pytest -m "contracts and not slow and not integration"
python -m pytest -m "deterministic and not slow and not integration"
python -m pytest -m "training and not slow and not integration"
python -m pytest -m "ops and not slow and not integration"

# Environment-specific suites.
python -m pytest -m lua
python -m pytest -m loopback

# Deterministic policy breadth and tuned-value pins (pre-freeze, scheduled).
python -m pytest -m "deterministic_policy or policy_constant"

# Quarantined legacy autonomy (explicit request only; never acceptance evidence).
python -m pytest -m experimental

# Truthful complete run, including breadth and integration.
python -m pytest
```

The fast gate is intentionally curated rather than defined as “everything not
currently slow.” This prevents a new expensive test from silently bloating every
change. The fast scaffolding contract uses a small real managed backbone; the
complete electronics bundle is still checked by the slow composition cases
using the same payload assertions. Scheduled and manually dispatched CI install
`lupa` and Lua 5.4 and run the complete suite. Loopback tests need permission to
bind `127.0.0.1`; Lua tests need `lua`/`luac` or their explicit `lupa` fallback.

All filesystem-writing tests use `tmp_path` or `tmp_path_factory`. Test files
rely on the repository `pythonpath` configured by `pytest.ini`; they must not
mutate `sys.path`. Shared fake clients and scenario builders belong under
`tests/support/` as they are introduced or consolidated.

## Tool-call efficiency

Run the narrow regression while iterating, then the fast gate once per verified
change. Run the complete suite when breadth is required; reuse its recorded
result for the same unchanged code and environment. Add `--durations=15` to a
slow run before changing test coverage or timeout behavior. Preserve pytest's
exit status when redirecting output: run it as its own command, or capture its
status before printing the log tail. A successful `tail` does not prove tests passed.

For a background suite, use the harness's completion notification or its returned
process/session identifier. Avoid `pgrep -f` against a command pattern embedded
in the polling shell itself: the poller can match itself and wait indefinitely.
Long campaign supervision belongs in T3's scheduler, with a bounded status read
on each wake, rather than a shell held open with `sleep` for hours. This frees the
agent between checks; it does not shorten the campaign itself.

The primary-domain router honors an explicitly declared primary marker and
rejects multiple distinct primary domains. Inferred markers are a fallback.
Research acceptance and coherent ops recovery have curated fast coverage;
real engine save/reload and funded lab/delivery wiring remain separate,
explicitly disposable integration evidence. A pre-supplied fixture proves
mechanics, not factory-earned research or frontier eligibility.

## Fix-history properties

`tools/fix_history_inventory.py` inventories fix commits across every ref
(explicit denominator, cherry-pick groups by patch id and subject, audited
categories, and HEAD retention that flags fixes an `-s ours` merge or rewrite
dropped). Subjects only bound fixes from below. The report is generated on
demand; do not commit its JSON.

The `tests/test_property_*.py` modules turn clusters of those fixes into
invariants checked against production APIs with seeded generated cases and
finite-exhaustive domains (`tests/support/properties.py`):

- belt bridges deliver along a buildable path or raise `ValueError`, judged by
  an independent item-flow oracle (`tests/support/belt_flow.py`); bounded
  proof over every obstacle subset of a 10-tile window (32768 inputs, `slow`);
- the executor's oriented collision box is the rotated north box for every
  quarter-tile box in [-2, 2] and every facing (Lua, 147968 evaluations);
- native 2x2 power centres and square footprints agree on finite lattices;
- cohort port windows are refused exactly when they touch the ephemeral range,
  proved over every order type of the four interval bounds.

Each module states its assumptions next to its proof. A failure prints the
shrunk counterexample and its replay command; `FIX_PROPERTY_SEED`,
`FIX_PROPERTY_SCALE` and `FIX_PROPERTY_CASE` control the seed, depth and the
single case to rerun.

The material-ledger properties compare public operations with an independent
two-project allocator through partial installation, repeated surveys, reloads
and injected write failures. Three recorded seeds exercised 360 lifecycle
traces and 240 funding contests. Historical replays reproduced duplicate
installation credit, failed-write divergence and a fully fundable job losing
its stock to a job missing another ingredient. The census lists the test
references for each linked fix group and counts groups with unknown coverage.

```bash
python tools/fix_history_inventory.py --list lost --json /tmp/fixes.json
python -m pytest tests/test_property_belt_bridges.py tests/test_property_collision_rotation_lua.py \
  tests/test_property_footprints.py tests/test_property_port_ranges.py
FIX_PROPERTY_SCALE=10 python -m pytest tests/test_property_belt_bridges.py   # deeper sweep
python -m tests.test_property_belt_bridges 3000   # census of every violation class
```
