<!-- Path: docs/archive/README.md | Purpose: What the archive holds and which open items were noted when docs moved here. -->

# Archive

Historical evidence, not current instructions. Read only when history is needed.

| Folder | Contents |
|---|---|
| `rl/` | Finished Laya experiment reports, October 2026 cohort results/audits/plans and handoff ledger, superseded session handoffs, and multi-model plans ([index](rl/README.md)) |
| `deterministic/` | Point-in-time deterministic reviews and audits, and the retired Hermes helper contract |
| `status/` | `CURRENT_STATUS.md` entries by month, older than about two weeks |
| `handoffs/`, `legacy-canonical/`, `superseded-design/` | Pre-September designs and handoffs |
| `roadmap_2026-08-10.md`, `roadmap_2026-11-29.md` | The learning-first roadmap, and the Laya roadmap that replaced it until Forge became the current implementation |
| `*_2026-08-10.md` in several folders | Sections of the retired `FULL_DOCUMENTATION.md` bundle, as the documents stood that day |
| `Factorio_2.1.21_Upgrade.md` | The 2.1.21 runtime upgrade handoff (the current runtime is 2.1.24; see `docs/factorio_operations.md`) |

## Open items noted at archival (2026-10-09)

Leads from archived docs that no active doc records yet. Verify against code before acting.

- Seven-hour variety campaign results exist only in `data/laya-experiments/variety-20261005/analysis.json` ([report](rl/Laya_Seven_Hour_Variety_2026-10-05.md)).
- Physical recipe-return chest delivery is unverified; a baseline survey found no crude wells within ±128 tiles ([mall-slot integration](rl/Laya_Mall_Slots_Integration_2026-10-04.md)).
- The `mod_playground` opening and the mall-simulation kit are distinct contracts ([10-03 handoff](rl/Laya_Session_Handoff_2026-10-03.md), section 3).
- Bootstrap deadlock: gear, inserter and long-handed cells can lock kit inserters ([10-04 handoff](rl/Laya_Session_Handoff_2026-10-04.md)).
- Seeded fault curriculum and active-layout provenance for upgrade choices ([improvement execution](rl/Laya_Improvement_Execution_2026-10-01.md)).
- The absolute starter anchor `(3.0, -1.0)` is still the default in `orchestrator/autonomous_builder.py` ([layout recovery audit](deterministic/layout_recovery_audit_2026-09-12.md)).
- End-to-end plastic production and the opening oil re-site risk ([plastic blocker review](deterministic/plastic_blocker_review_2026-09-11.md)).
- Policy floors against remaining project demand; fresh-episode expansion-speed validation ([repository audit](deterministic/repository_audit_2026-09-09.md)).
