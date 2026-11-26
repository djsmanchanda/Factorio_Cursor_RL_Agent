<!-- Path: docs/roadmap.md | Purpose: Current priorities per system; details live in the linked audits. -->

# Roadmap

Updated 2026-11-27. The August roadmap is in the [archive](archive/roadmap_2026-08-10.md).

## Main focus: Laya over deterministic tooling

Target: C0–C9 (`orchestrator/checkpoint_milestones.py`; versions in `MILESTONE_VERSIONS`): C7 chemical science, C8 production science, C9 mining-productivity-4. Utility science, rocket, space and planets come later.

Frontier: strict C6 (`c6-v4`) is reached on disposable worlds; strict C7 is not yet observed. Earlier October priorities (truthful receipts, the foundation/steel cycle at C2, deterministic predicates as acceptance) are in place or superseded; see the [current handoff](rl/Laya_Current_Handoff.md).

1. **C7:** get chemical-science packs made and consumed by labs. The post-AC mall must fund sulfur, chemical-plant and lab kits without starving the standing advanced-circuit cell. `3c177de0` targets this and is under cohort validation.
2. **C8–C9:** production science, then the four-pack `mining-productivity-4` research bill, using the research mission and recovery contracts in the [runner contract](rl/Laya_Clean_Runner.md).
3. Add missing option facts and operations before new rules (see `AGENTS.md`). Test each change as a single-factor arm under the arm-scaled cohort sizes (120/150/180/200 jobs for 2–5 arms).
4. Faithful replay labels from `decision-states.jsonl`, then compatible policy training.

October findings and their evidence: [Laya system audit](archive/rl/Laya_System_Audit_2026-10-08.md), [workflow audit](archive/rl/Laya_Workflow_Audit_2026-09-30.md).

## Showcase: deterministic runtime

Keep the tooling reliable as Laya's action library. Follow the incremental migration in the [deterministic workflow audit](deterministic/Deterministic_Workflow_Audit_2026-10-08.md): causal dependency diagnosis, deferral that survives re-promotion, and shared preview/execute/reconcile contracts.

## RL test bed

Matched A/B campaigns under the [variant adoption rule](rl/laya_variants/README.md), with complete-cohort accounting. No real-base promotion until held-out evaluation beats the deterministic baseline.
