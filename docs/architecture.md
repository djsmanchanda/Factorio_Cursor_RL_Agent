<!-- Path: docs/architecture.md | Purpose: Define the three systems (deterministic runtime, Laya, RL test bed), their runtime mods and authority boundaries. -->

# Architecture

## Three systems

The repository holds three isolated but interoperable systems (see `AGENTS.md`):

1. **Deterministic runtime — current main showcase.** `orchestrator/` and
   `planners/` observe, plan, validate, fund and execute reusable operations:
   starters, mine and furnace lines, extensions, mall cells, belts, poles and
   pipelines. These planners, validators and executors are Laya's action
   library; fixes and improvements to them benefit both systems. The
   deterministic workflow, including its Operations Console, keeps its own
   real-base authority.
2. **Laya over deterministic tooling — main focus.** A doc-guided decision
   layer (`training/laya_ops_runner.py`, contract in the
   [runner contract](rl/Laya_Clean_Runner.md)) chooses which deterministic
   operation to run and when. It replaces the deterministic *decision* layer
   (gates, defers, rationing, fixed stage order), not its geometry. Its target
   is strict C0–C9 acceptance in `orchestrator/checkpoint_milestones.py`; C9 is
   `mining-productivity-4`. The longer-term fine-tuned director is described in
   `docs/rl/Laya_director_final_plan.md`.
3. **RL — test bed.** `training/` and `factorio_training_lab/` run experiments,
   training and A/B comparisons on disposable worlds.

`experimental/legacy_autonomy/` is an archived historical reference, not a
fourth runtime. Laya and RL act only on disposable surfaces; real-base authority
requires explicit promotion, validation and rollback, and no record grants it.

Current factory-runner choices and gaps are in the
[runner contract](rl/Laya_Clean_Runner.md). Its ops path still calls builder
wrappers that choose prerequisites, lenders and geometry; those choices are
explicit migration debt, not the target ownership split. Separate lab training
does not establish a learned policy for that ops path. Existing behavior remains
active until its replacement contract is implemented and verified.

## Runtime mods

Every server, deterministic or disposable, enables the same three mods so a GUI
client joins any of them without a mod sync:

| Mod | Source | Role |
|---|---|---|
| `factorio_cursor_rl_agent` | `factorio_mod/` | Deterministic namespace: unprefixed commands, `factorio_mod/` script output. The Laya runner drives this namespace today. |
| `factorio_laya_agent` | Built from `factorio_mod/` by `tools/build_runtime_mods.py` | Laya namespace: `laya_` command prefix, its own remote interface and `factorio_laya_mod/` script output; staged at its inactive default. |
| `factorio_training_lab` | `factorio_training_lab/` | RL lab fixtures and episode measurement. |

`tools/runtime_namespace.py` maps a runtime to its namespace, and
`tools/run_laya_saved_world.py` names the staged set (`three-mod-v1`;
`legacy-two-mod-v1` only for factories captured before `53fce7f3`). The native
runtime is Factorio 2.1.24 (build 87808); see
[operations](factorio_operations.md).

The Laya runner may reuse stable mechanics such as schemas, recipe and
prototype exports, legality checks, collision surveys, build-plan execution,
and measurements. Reuse must sit behind explicit interfaces; neither training
nor Laya may call the real-base cascade as a hidden policy.

## Shared boundary

```text
Factorio snapshot
      |
      v
normalized observation + live prototype facts + goal/failure memory
      |
      +----------------------+----------------------+
      |                                             |
      v                                             v
Laya director                            frozen deterministic baseline
      |                                             |
      +---------------- candidate plan/action ------+
                            |
                            v
                 shared legality/safety validators
                            |
                            v
                  isolated execution + measurement
```

Shared contracts describe facts and actions. They must not force the learned
policy to reproduce a deterministic layout recipe. The target mechanics
interface carries no competing strategy; remaining choosing wrappers must
expose alternatives as they migrate. The independent deterministic workflow
keeps its own authority until a separately approved replacement.

The operation compiler may remove options that are unavailable, illegal, or
outside authorization.  It may not rank the remaining options or silently
select a strategy.  A model or serving failure becomes a safe
observe/wait/escalate outcome after the director is primary; it does not revive
the old cascade as an undeclared policy fallback.

## Authority by artifact

- `AGENTS.md`: agent behavior and workflow.
- `docs/system_invariants.md`: isolation, safety, and evidence boundaries.
- `schemas/`: serialized contract shape and version.
- `docs/rl/` and `docs/deterministic/`: design intent for each system.
- Code and live evidence: what currently happens.

The latest explicit user direction controls product intent. When it changes an older design, update the relevant documentation, schema, test, and implementation together instead of treating stale prose as immutable.

## Promotion path

A learned policy progresses through offline validation, disposable live episodes, held-out evaluation, comparison with the deterministic baseline, and an explicitly authorized production trial. Every promoted version keeps its evidence, parent checkpoint, configuration, and rollback target.

The coexistence contract and current implementation sequence are in
`docs/rl/Laya_Implementation_Plan.md`. Matched comparisons must include starting
save/state, inventory, research, budgets, objectives and runtime versions; an
earlier easier bootstrap is not valid replacement evidence.
