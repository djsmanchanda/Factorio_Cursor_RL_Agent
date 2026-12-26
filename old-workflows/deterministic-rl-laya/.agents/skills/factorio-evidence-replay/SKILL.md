---
name: factorio-evidence-replay
description: Reproduce one Factorio decision, placement, or delivery failure from frozen run evidence, design a focused regression, and specify the verification needed for a disposable live comparison.
---
<!-- Path: .agents/skills/factorio-evidence-replay/SKILL.md | Purpose: Make recorded runtime failures reproducible before trying a successor cohort. -->

# Factorio evidence replay

- Pin the freeze or Git revision, job, run, decision tick, invocation, and
  native readback. Start with the bounded case, then read only the source
  journals or reports needed to join those identities. Separate a ghost
  acknowledgment, installed hardware, functional power and first delivery.
- Trace the earliest observed block. State which inputs were available to the
  operation at that tick and which are unknown. Track whether a later sample
  contradicts the first diagnosis. Build a compact fixture from the exact
  relevant inputs and reproduce the frozen result. A journal replay proves
  the recorded sequence, while a code replay tests the mechanism.
- Give one owner the mechanism and a discriminating regression. Preserve
  existing infrastructure, placement and material validators. A missed option
  fact goes to Laya. Construction and routing defects go to the shared
  deterministic operation.
- Verify the focused check, then the fast gate. Record the check command, exit
  status and artifact hash. Propose a matched disposable comparison only once
  the treatment is reachable and a native acceptance measure is defined.
  Use [testing](../../../docs/testing.md) and
  [runtime boundaries](../../../docs/system_invariants.md).
- Validate the result or blocked receipt using
  `python -m tools.laya_evidence_receipt RECEIPT --repo PROJECT_ROOT`.
  [Receipt reference](../../../docs/rl/Laya_Cohort_Closeout.md)
