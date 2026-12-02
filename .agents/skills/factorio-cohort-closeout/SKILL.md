---
name: factorio-cohort-closeout
description: Compile a terminal Laya cohort result, validate its evidence, and hand off an eligible matched successor when the user has authorized queueing. Use with a Laya closeout event or a request to review terminal cohort results.
---
<!-- Path: .agents/skills/factorio-cohort-closeout/SKILL.md | Purpose: Turn reconciled cohort outcomes into a decision and a successor handoff. -->

# Factorio cohort closeout

1. Open the exact registry and evidence hashes in the closeout event. Run the
   read-only closeout inspection if needed. Resolve stale hashes before
   reporting results. [Hook and receipt reference](../../../docs/rl/Laya_Cohort_Closeout.md)
2. Reconcile every planned identity by arm. Separate executed, cancelled before
   start, faults, runner errors, and timeouts. Preserve unknown predicate
   observations. Use frozen revisions and windows, paired seeds, and native
   counters. Label inherited, newly earned, ever and final strict outcomes and
   proxy milestones by their actual definitions.
3. Trace one material issue through the native decision, operation and result
   records. State treatment exposure, competing explanation, and one concrete
   improvement or replay that can distinguish the explanations. Cross-check
   consequential comparisons against the raw records before deciding adoption.
   Apply the [variant gate](../../../docs/rl/laya_variants/README.md).
4. Read current ownership, holds and live admission before considering a
   successor. Reuse an eligible queued successor. When authorized, freeze and
   queue one matched change with the shared control and current host gates.
   Stage an independent successor separately from a review-dependent one.
   If blocked, record the missing evidence, dependency, hold or admission
   condition and the next eligible action.
5. Write the JSON receipt and validate it with
   `python -m tools.laya_evidence_receipt RECEIPT --repo PROJECT_ROOT`.
   Return the receipt, the resulting decision and the queue disposition.
