<!-- Path: laya_agents.md | Purpose: Extra rules and document index for work on Laya, the previous implementation, and the deterministic and RL systems it uses. -->

# Laya: the previous implementation

Read this only when the task is about Laya, the deterministic runtime or RL. It adds to [AGENTS.md](AGENTS.md): the general rules there (delegation, coding, git) still apply. For this work, the rules here replace its Forge-specific goal, tests and run instructions.

## Systems

- **Deterministic runtime.** Its planners, validators and execution tooling (starters, mine/furnace lines, extensions, mall cells, belts, poles, pipelines) are Laya's action library.
- **Laya over deterministic tooling.** A doc-guided decision layer chooses which deterministic operation to run and when. It replaces the deterministic decision layer (gates, defers, rationing, fixed stage order), not its geometry. Target: C0–C9 in `orchestrator/checkpoint_milestones.py`; C9 is mining-productivity-4.
- **RL.** Test bed for experiments, training and A/B testing on disposable worlds.

When a failure repeats, add missing option facts first, then missing operations, then a quoted rule or weight tested as a variant. Do not add code branches or rebuild deterministic geometry in Laya-specific modules.

## Boundaries

Read [system invariants](docs/system_invariants.md). `schemas/` define serialized shapes.

1. **Keep runtimes isolated.** Real Nauvis, disposable training and `experimental/legacy_autonomy` are distinct. Never silently substitute one for another.
2. **Protect production.** Laya and RL act only on disposable surfaces. Real-base authority requires explicit promotion, validation and rollback; no record so far grants it.
3. **Evidence has levels.** Unit test -> integration or replay -> matched experiment cohort (n/N, window, frozen commit) -> deployed runtime -> observed live result. Report the highest level reached. Proxy milestones are not deterministic milestones; report both.

## Experiments and adoption

- Campaigns run from a frozen code copy under a user systemd unit with a deadline. Commit before freezing, or record the uncommitted diff in `freeze.json`. Never edit, redeploy or restart under an active campaign; queue behind it.
- Identify the responsible thread at enqueue. The launcher captures `T3CODE_THREAD_ID` automatically. Pass `--owner` or `owner=` when launching outside that thread. The [controller](docs/rl/Laya_Cohort_Closeout.md) sends one completion ping after every planned job is terminal and physical cleanup is verified. No per-cohort approval, agent cron or second sender is needed. Keep unknown legacy owners and unavailable routes pending, never fall back to a retired controller, and reconcile uncertain sends by event ID before retrying. The initiating thread owns interpretation unless reassigned.
- Change one factor per arm (preferences multiply). Count every planned job; omitted crashes bias results.
- Adopt only by the rule in `docs/rl/laya_variants/README.md`. Smoke runs check wiring; training means decision volume at real choice points.
- Separate hard legality validators from soft preferences. Preserve seeded exploration; do not collapse into hand-authored layouts.

## Factorio operations

- Follow `docs/factorio_operations.md` for paths, ports, deployment and restarts. Side-by-side campaigns need separate port bases.
- Before launching, restarting or deploying, check `systemctl --user list-units 'laya-*'` and the active campaign's deadline.
- Existing real infrastructure is authoritative: route around it or fail safely. Do not hide planner bugs with manual in-game fixes.
- After every change, report the lifecycle action: restart runners using it, redeploy a mod, restart Factorio, queue behind a campaign, or nothing.

## Documents

Start with the first row, then read only the rows for your task. Files with a date in their name are evidence from that day, not current instructions.

| Work | Read |
|---|---|
| **Start here:** current state, runner, strategy | `docs/rl/Laya_Current_Handoff.md`, `docs/rl/Laya_Clean_Runner.md`, `docs/rl/Laya_Strategy_Guidelines.md` |
| Architecture, isolation | `docs/architecture.md`, `docs/system_invariants.md` |
| Variants and adoption | `docs/rl/laya_variants/README.md` |
| Cohorts: scheduling, closeout, results | `docs/rl/Laya_Host_Scheduler.md`, `docs/rl/Laya_Cohort_Closeout.md`, `docs/rl/Laya_Cohort_Results_Index.md`, `docs/rl/Laya_Cohort_Performance.md`, `docs/rl/Laya_Cohort_Dashboard.md` |
| Improvement loop, controller | `docs/rl/Laya_Campaign_Loop.md`, `docs/rl/Laya_Controller_Continuation.md` |
| Operations: forecasts, outcomes, chains | `docs/rl/Laya_Operation_Previews.md`, `docs/rl/Laya_Operation_Outcomes.md`, `docs/rl/Laya_Production_Chain_Operations.md` |
| Mall and stock | `docs/rl/Laya_Mall_Economics.md`, `docs/rl/Laya_Mall_Supply.md`, `docs/rl/Laya_Stock_Gate_Control.md` |
| Land, fluids, science | `docs/rl/Laya_Land_Grid.md`, `docs/rl/Laya_Fluid_Observation.md`, `docs/rl/Laya_Science_Expansion.md` |
| Saved worlds, restarts, replay | `docs/rl/Laya_Saved_World_Adapter.md`, `docs/rl/Laya_Restart_Segment_Contract.md`, `docs/rl/Laya_PM_Replay.md` |
| Model, policy, training data | `docs/rl/Laya_Model_Policy_Runtime.md`, `docs/rl/Laya_Ops_Outcome_Data.md`, `docs/rl/Laya_Optimization_Decision.md` |
| Milestone reliability | `docs/rl/Laya_C2_Reliability.md` |
| Plans and decision authority | `docs/rl/Laya_director_final_plan.md`, `docs/rl/Laya_Implementation_Plan.md`, `docs/rl/laya_decision_authority_inventory.md` |
| RL training, rewards | `docs/rl/README.md`, `docs/rl/training.md` |
| Deterministic runtime, checkpoint fleet | `docs/deterministic/README.md`, `docs/deterministic/planning.md`, `docs/deterministic/checkpoint_fleet.md` |
| Live Factorio, RCON, deploy/restart | `docs/factorio_operations.md` |
| Tests | `docs/testing.md` |

## Records and git

- Update `docs/rl/Laya_Current_Handoff.md` when a campaign starts, ends or is adopted. Helper and observer model output goes in `*_helper_runs/`; it is evidence, not authority.
- RL and Laya subjects use `feat(RL ...): ...` or `fix(RL ...): ...`.
- `main` is the only long-lived branch. Experiment arms live on short branches (`cNN/<arm>`) until their cohort closes; then merge them into `main` with `-s ours` (history only, unless adopted), tag each arm `archive/<YYYYMMDD>/cohort/<cohort>/<arm>`, and delete the branch.
