<!-- Path: docs/rl/Laya_Performance_Plan_2026-11-20.md | Purpose: Prioritize Laya throughput, production progression and planning work from matched evidence. -->

# Laya performance plan

November 20, 2026 · Integration base `1ffe66f1` · Factorio 2.1.24

## What the completed cohorts show

- The speed screen used `238a186e` with 40 matched seeds per arm. Shorter waits cut median explicit wait ticks from 41.9k to 24.1k. Strict C4 stayed at 20/40 in each arm. Among the 12 pairs reaching C4 in both, the median treatment reached it 2.9 game minutes later. The unchanged-need penalty cut decisions from a median of 257.5 to 191.5, while strict C4 dropped to 17/40. All 120 jobs ended at the no-progress guard. See `data/laya-experiments/laya-speed-screen-120-20261118/job-status.json` and its decision journals.
- The screen ran at 2× live speed, roughly 120 UPS. Temporary mall batches accounted for about one third of wall time in the sampled decision timing, ahead of material shortages and construction coverage. Policy inference was absent. Clock speed, executor waiting, and game minutes to milestone need their own measurements.
- The AC consumer and slot fix recorded C6-v4 in 12/40 runs versus 0/40 matched controls at `2a8a4573`. Each of the 12 recorded one module craft. C7 was 0/80. The separate plate-gate repeat at `cb2ef37c` had C6a 10/40 versus 13/40 and C6 0/80. The current C6 replication remains the adoption test. See `data/laya-experiments/laya-ac-consumer-fix-rep-80-20261119/job-status.json` and `data/laya-experiments/laya-plate-gate-rep-80-20261119/job-status.json`.
- In AC-arm seed 85614, the permanent module service reported `producing` at decision 299. At 397 and 400 it reported the same `steel_district` shortfall. The bill was short 21 fast inserters, two underground belts, one splitter, two belts and two inserters. The menu already offered production for the kit items. The service option lacked its own construction blocker evidence. See the seed's `evidence/decision-states.jsonl` in the AC consumer cohort.

## 1. Reduce observation cost and measure game-clock throughput

The deterministic runner now requests a scoped observation. It still reads the
live factory, recipes, production counters and logistics. A full survey makes
3,969 resource-area queries and reads quad reservations. The scoped view omits
both because land and layouts for these operations are surveyed by the shared
planners. Candidate validation and the geometry runner retain the full path.
Decision timing records the pre-decision, post-operation and successful pre-C6
choice read durations. The operation clock still includes its own stock queries.

On a dedicated paused disposable copy, alternate full and scoped observations
of the same tick and compare facts, read median and p95, and payload bytes.
Repeat with a late factory. Then run the same seed and immutable save at live
2× and 4×, holding code, policy, mods, and game-tick budget fixed. Compare
ticks per wall second, time to strict C4 and C6 in both clocks, and wall time
by operation outcome. Report per-instance UPS and completed seed pairs per
host hour under the same admission limit. Require comparable milestone reach
alongside any wall-time gain.

The training lab's fixed-step result was on Factorio 2.1.20. The deterministic
builder still sleeps while waiting for actual bots, loans and coverage.
Introduce a bounded clock at those waits before testing stepped deterministic
operations. First check repeated stepped runs on the same save and seed for
identical action/outcome sequences, then compare milestone and lifecycle
behavior with live runs. Measure host throughput before changing the cohort
default.

## 2. Finish selected construction bills and verify sustained progression

The service option now carries the latest matching construction shortfall and
stage, with a stock-change fact for the components that were actually short.
`ops-service-kit-stock` uses the existing no-repeat rule to apply a soft
weight only when those network counts are unchanged. The service and every
legal kit option remain available. Network counts are a retry signal.
Reservations and scoped funding still control execution.

Re-scoring the recorded seed 85614, decision 400, lowers that service's
selection probability from 4.42% to 0.80%. Its kit options remain in the
menu. This replay measures the preference's effect on the distribution.

Overlay this one preference on the same effective control and treatment
settings. Use an earned late checkpoint where the permanent service is legal
and the steel kit is observed. Verify fewer identical retries, time to a paid
bill, and the first and subsequent local module crafts while the line stays
assigned. Use a separate, full-origin replication before adopting a preference.
Report earlier C4/C5 and finite C6 side by side so a later improvement cannot
hide a bootstrap regression.

If the kit remains chronically unfunded, the next shared operation should
resume the selected steel-district bill under its existing reservation owner
and expose each still-unfunded component ahead of dispatch. Use the existing
finite production operations to satisfy that bill, and provide a distinct
receipt for its funded, built and delivering states. First use late checkpoints
to isolate whether delivery, kit construction or input retention blocks
permanent AC and module output. Keep repeated scoped output evidence distinct
from C6-v4. For the next frontier measure C7-v1 from actual chemical-science
consumption and lab/research evidence, alongside the permanent service output.

## 3. Improve planning from observed alternatives

When a service blocker clears but a new retry still fails, capture what changed
in the selected bill, reservation owner, lender displacement or site refusal
before adding another preference. Expose the viable alternative through the
shared planner. Compare it with the same operation's existing candidate using
identical inputs and validators, then test the choice on paired seeds. Track
first-attempt construction success, repeated identical failures, working
capacity and earlier milestone regressions.

The C6 replication and both chest bisections were active when this plan was
written. Freeze successors after those campaigns, with one factor per arm,
fixed predicates, complete job accounting and explicit admission deadlines.
The changes here require a fresh Python runner and its matching Lua query
helper in the frozen copy. The helper is sent over the existing bridge.
