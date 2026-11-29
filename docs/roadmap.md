<!-- Path: docs/roadmap.md | Purpose: Current priorities per system; details live in the linked audits. -->

# Roadmap

Updated 2026-11-29. The August roadmap is in the [archive](archive/roadmap_2026-08-10.md).

## Main focus: Laya over deterministic tooling

The game objective is a force reaching the solar-system edge and recording a native Space Age victory. The C0–C9 factory checkpoints measure progress through Mining Productivity 4. The runner also measures silo research, rocket launches, platform and planetary technologies, and the scenario's victory record. [Victory evidence contract](deterministic/checkpoint_evidence_contract.md#native-victory-ladder-victory-ladder-v1)

Strict C7 and C8 have been earned on both starter and checkpoint worlds. Seed 98005 on Miniship finished with 16.5 of 2,000 research units. No audited autonomous run completed C9 or the game. [Cohort evidence](rl/Laya_Current_Handoff.md)

1. Supply four working pack lines continuously. Miniship built a funded dedicated red line and crafted 27 packs by the saved tick, with zero consumed. Starship recovered from the missing pumpjack, delivered crude and ran five refinery cycles. The next campaign measurements are sustained plastic, sulfur, blue and purple production, followed by lab consumption. [Native trials](rl/Laya_Current_Handoff.md#2026-11-29-0556-ist--first-dedicated-red-packs-and-paid-crude-recovery)
2. **C8–C9:** production science, then the four-pack `mining-productivity-4` research bill, using the research mission and recovery contracts in the [runner contract](rl/Laya_Clean_Runner.md).
3. Add missing option facts and operations before new rules (see `AGENTS.md`). Test each change as a single-factor arm under the arm-scaled cohort sizes (120/150/180/200 jobs for 2–5 arms).
4. Faithful replay labels from `decision-states.jsonl`, then compatible policy training.

October findings and their evidence: [Laya system audit](archive/rl/Laya_System_Audit_2026-10-08.md), [workflow audit](archive/rl/Laya_Workflow_Audit_2026-09-30.md).

In a prepared Factorio 2.1.25 fixture, two paid rockets established a platform and delivered a crafted asteroid collector. The fixture drove the shared actions and observed the native unlock at tick 23944. Separate replay and simulated-menu tests exercised the opt-in Python operation. Producing a space science pack in orbit, returning it to Nauvis and reaching the planetary technologies remain open. [Space Age fixture and supplied inputs](deterministic/rocket_feed.md#paid-asteroid-collector-and-v4)

## Showcase: deterministic runtime

Keep the tooling reliable as Laya's action library. Follow the incremental migration in the [deterministic workflow audit](deterministic/Deterministic_Workflow_Audit_2026-10-08.md): causal dependency diagnosis, deferral that survives re-promotion, and shared preview/execute/reconcile contracts.

## RL test bed

Matched A/B campaigns under the [variant adoption rule](rl/laya_variants/README.md), with complete-cohort accounting. No real-base promotion until held-out evaluation beats the deterministic baseline.
