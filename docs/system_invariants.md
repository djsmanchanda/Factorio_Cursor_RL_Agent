<!-- Path: docs/system_invariants.md | Purpose: State the safety boundaries for active Forge work. -->
# Forge boundaries

- Run the factory logic in Factorio on disposable worlds. Protect personal saves, installed mods and the [tracked playground](../saves/README.md).
- Route all games through [Forge Operations](../forge/OPERATIONS.md). Preserve queue holds, ownership and the source revision for each run. Keep labs separate from code checkouts.
- Report offline checks, plan checks, replays and full games separately. Judge progress from actual production and deliveries.
- Keep [retired workflows](../old-workflows/README.md) outside Forge imports, CI and deployment. Their [original boundaries](../old-workflows/deterministic-rl-laya/docs/system_invariants.md) apply to historical work.
