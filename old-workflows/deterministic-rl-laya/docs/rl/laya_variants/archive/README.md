<!-- Path: docs/rl/laya_variants/archive/README.md | Purpose: Variants that were adopted or retired, kept for the record. -->
# Archived Laya variants

Archived variants still load (`training/laya_variants.py` reads any path; catalogs
are repository-relative), so a recheck can name them here directly. They are not
current candidates: the [active variants](../README.md) are in the parent directory.

## Adopted into the baseline

- `ops-mall-first-30.json`: adopted provisionally into `mission.ops-mall-slots` / `mission.ops-foundation` on 2026-10-07. Laya C1 reached by 8/16 and 20/52 runs, against 1/16 and 2/52 (ops-ab-c1-20261007, ops-history-c2-20261007). No arm reached C2; the long-window gate remains unmet. The overlapping core x30 and all-slot x6 preferences give core slots x180 before other rules. Weights are preserved pending an isolated long-window recheck; this is not deterministic acceptance or production promotion.
- `ops-mall-first-10.json`: the milder dose (4/16 runs reached C1); superseded by the adopted x30.
- `mall-slots.json`: gated rotating mall slots, the clean-runner default since 2026-10-05 (`Settings.mall_slots`); against the current baseline it changes nothing.

## Null or rejected (archived 2026-11-27)

- `ops-plate-capacity-gate.json`: no gain. The plate-gate repeat at `cb2ef37c` recorded C6a 10/40 against 13/40 for matched controls and C6 0/80 ([performance plan](../../Laya_Performance_Plan_2026-11-20.md)). `Settings.ops_plate_capacity_gate` stays in code, default off.
- `ops-plate-gate-ac-consumer-slots.json`: `ops-plate-capacity-gate` added to `ops-ac-consumer-batch-slots` (its own description names laya-c6-rep-90-20261120). Archived with the gate it adds; no tracked result for this arm is recorded here. The active combo without the gate is `../ops-ac-consumer-batch-slots.json`.
- `ops-mf30-follow.json`, `ops-mf30-history.json`, `ops-mf30-no-repeat.json`, `ops-mf30-unstick.json`: decision-history rules on top of mall-first-30 (ops-history-c2-20261007). No significant gain (all three together: 24/52 against 20/52), so the rules stay inert. `scripts/laya_ops_history_campaign.sh` points here.
- `goal-weight-10.json`: goal options x10. Rejected on 2026-10-04 (c1-20261004b: 1/4 against baseline 3/4).
- `epsilon-05.json`: exploration floor 0.05. c1-20261004: 1/4 against baseline 2/4; the default stays 0.15.
- `reserve-starter-kit.json`: goal-starter kit reserve. No gain on 2026-10-04 (c1-20261004b: 3/4 against 3/4).
- `inputs-first.json`: `mission.inputs-first` weighted x0.1. Not adopted on 2026-10-04 (2/6 against baseline 4/6); the rule stays unweighted in the catalog.

## Superseded by an isolating variant (archived 2026-11-27)

- `ops-slots-others-1.json`, `ops-no-idle-loans-others-1.json`: the all-slot x1 arms of laya-ops-loans-20261008b also cut core gear/cable/circuit from x180 to x30, so they do not isolate other-slot loans ([October 8 audit](../../../archive/rl/Laya_System_Audit_2026-10-08.md)). No winner was recorded. `../ops-other-slots-1.json` isolates the other-slot factor and `../ops-no-idle-loans.json` the idle-loan factor.
