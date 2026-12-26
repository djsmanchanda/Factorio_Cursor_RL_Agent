<!-- Path: docs/factorio_operations.md | Purpose: Concise runbook for choosing the correct Factorio runtime and proving live changes. -->

# Factorio operations

## Choose the runtime first

Current paths:

- Real base: `tools/autonomous_run.py -> orchestrator/autonomous_builder.py -> orchestrator/stage_* -> planners/*`, using explicit `surface=nauvis`, `force=player`.
- Training: `training/`, `factorio_training_lab/`, isolated workers, disposable surfaces, and immutable episode evidence.
- Retired reference: `experimental/legacy_autonomy/`; inspect or reuse deliberately, never invoke it as an active runtime by accident.

| Work | Runtime |
|---|---|
| Real factory mission or diagnosis | Deterministic server, explicit Nauvis/player |
| Disposable episode or policy evaluation | Configured training worker and `training/*` surface |
| Offline contract, planner, or unit test | No Factorio process |

Never infer the server or port from a default. Confirm the process, listening game/RCON ports, save, loaded mod version, surface, force, and server-owned `script-output` path.

The current native runtime is **Factorio 2.1.26 (build 88119)**, with the
executable and all bundled data from that same release (details under
[Engine version and rollback](#engine-version-and-rollback)). Some frozen
2.1.23-era cohorts select 2.1.24 through a private directory still labelled
`factorio-2.1.23`; that label is not the engine version. The
[2.1.21 handoff](archive/Factorio_2.1.21_Upgrade.md) remains historical rollback
evidence. Historical 2.1.20–2.1.25 experiments retain their runtime identity;
do not rewrite their manifests or pool them with new-version results.

## Interface choice

- Use `tools/rcon_client.py` for direct commands and connectivity checks.
- Use `GameBridge` only for commands that write a report file; wait for a new parseable file in that server's `script-output` directory.
- Use `tools/autonomous_run.py` for the requested real-base mission.
- Use `tools/run_training_batch.py` or the native Linux worker manager for training episodes.

Raw console Lua and build commands can mutate state. Start diagnosis with read-only exports.

## Failure workflow

1. Start with the bounded [run context](deterministic/run_context.md), then inspect cited raw evidence to identify the first hard failure, not the last repeated symptom.
2. Verify the runner is connected to the intended server, port, save, surface, and force.
3. Verify the running mod copy matches the repository copy when Lua behavior appears stale.
4. Trace observation -> planner/policy decision -> submitted action -> Factorio result.
5. Fix the responsible code. Do not manually place entities to rescue the current base.
6. Run focused validation, perform the required lifecycle action, and rerun from the requested save or fresh episode.

Stop repeated retries after the first clear operational failure. Repetition without new evidence is not learning.

## Deployment boundary

The [Laya closeout hook](rl/Laya_Cohort_Closeout.md) runs separately from the
Factorio runtime. Its user timer can be installed without reloading Factorio.

| Changed files | Required action |
|---|---|
| Python/controller only | Restart the affected runner/controller |
| `factorio_mod/*.lua` or `factorio_training_lab/*.lua` | Rebuild and synchronize all three enabled mods (`factorio_cursor_rl_agent`, `factorio_laya_agent`, `factorio_training_lab`) to the GUI and each affected server, then restart the affected Factorio runtime and its Python consumer |
| Documentation/tests only | No runtime restart |

Repository, dedicated-server, GUI-client, and WSL mod copies are distinct. Compare hashes or timestamps when a client reports mismatched mods or the runtime behaves like old code.

### Engine version and rollback

Native manager and dashboard defaults target the private Factorio **2.1.26** runtime
(build 88119, binary SHA256 `a4553093f2bc39ba3c2b6ed13d5dc8fceeaa262618829cf584959b29afc90cda`).
The executable and full base/Space Age data were privately copied from verified
package `factorio-space-age-experimental 2.1.26-1`; installation and
copied-save validation receipts live under `data/factorio-upgrades/2.1.26/`
(with prior 2.1.25 and 2.1.24 receipts preserved under `data/factorio-upgrades/2.1.25/`
and `data/factorio-upgrades/2.1.24/`).
Pair the executable with the same runtime's `data` directory and use a matching
GUI client for multiplayer. Existing frozen experiments retain their recorded
engine version; do not merge their results with new-version runs as matched evidence.

Keep the private `factorio-2.1.25` runtime (build 88022, SHA256
`81da0137dc2c707763b48db1a0af74a609a197ac85aa0bab2960765e8672cd6c`),
`factorio-2.1.24` runtime (build 87808, SHA256
`a8522f70f3bcb10844492bd0c79434180c58fc36d316e2b413a6a322aa654976`),
`factorio-2.1.23` runtime (build 87750), `factorio-2.1.22` runtime (build 87719),
older 2.1.21 runtime, and pre-upgrade save copies for rollback.
Use `--runtime-root` to select the older engine, restore the appropriate copied
save and matching `read-data` configuration while stopped, then restart only
the affected runtime and consumer. Merely changing the executable does not
establish that an upgraded save can be loaded by the older engine.

The 2026-10-29 cohort-server maintenance preserves pre-upgrade selectors and
copied saves at `~/.local/share/factorio-rl/upgrade-backups/2.1.24-miniship-cohort-20261029`.
Rollback applies only to selectors changed by that maintenance and requires the
old binary **and data** plus the PRE-UPGRADE save copy; a 2.1.24-written save is
not assumed backward compatible. Independently upgraded GUI/Starship selectors
have separate receipts and rollback scope. Existing idle worlds are not migrated
or resumed by changing defaults; they require a separately scoped lifecycle.

Engine-labelled C45/C46 successors preserve original arm source, mods, seeds and
windows. Their immutable old manager selects a private `XDG_DATA_HOME` alias
named `factorio-2.1.23`, resolving to the verified 2.1.24 runtime. The actual
engine, alias, data and hashes are explicit in each `engine-override.json` and
`freeze.json`; verify `/proc/<pid>/exe` and server `config.ini` before accepting
results. Never release the historical old-engine admission holds or pool
2.1.23/2.1.24 outcomes. C46 depends on the new C45, rather than its retired predecessor.

Release impact remains unmeasured: fluid-flow fix 136679 may change capacity;
robot module fixes 134514/132457 may change construction outcomes; temperature
migration fix 136678 and shutdown fix 135796 require their own evidence. The
pipeline overlay aids GUI observation. New test CLI/Lua primitives remain a
separate disposable-harness investigation; they do not replace checkpoint,
controller or RNG contracts. Mod loadability is validated only for the frozen
cohort mod set, not arbitrary local changes.

### Native Linux training workers

`scripts/manage_linux_training_worker.sh` creates only disposable worker state
below `~/.local/share/factorio-rl/training/<index>/worker`. It uses a separate
Factorio `write-data` root plus the private headless runtime at
`~/.local/share/factorio-rl/runtime/factorio-2.1.26`, local RCON port,
worker-local `script-output`, save, mods, logs, and mode-600 RCON-secret file.
On a stopped worker's next `start`, the manager refreshes only its managed
`read-data`/`write-data` paths; other configuration and server settings survive.
Use explicit `--runtime-root` for a historical-version replay.
It assigns fixed ports: game `35000 + index` and RCON `28000 + index`; RCON
remains loopback-only. Game ports from 35000 fall inside the host's ephemeral
range (`/proc/sys/net/ipv4/ip_local_port_range`, 32768–60999 on both hosts), so
an outgoing socket can hold one; the manager's start check then refuses it.
Moving these fixed worker ports below 32768 is a pending manager change. Laya
cohort worlds do not use this manager: their freezes choose game/RCON port
blocks below the ephemeral range (see [Ports](#ports-for-new-worlds)).

### Native Linux deterministic server

`scripts/manage_linux_deterministic_server.sh` owns the isolated deterministic
root at `~/.local/share/factorio-rl/deterministic`, using the private
`factorio-2.1.26` runtime.  Its `bootstrap` action requires an explicit source
save and copies it once to the isolated root; it never writes to
`~/.factorio/saves`.  The default game/RCON endpoints are loopback-only
`34199/27017`, and the RCON secret is a mode-600 file under the server root.
The default game port 34199 lies inside the ephemeral range; pass explicit
`--game-port`/`--rcon-port` values below 32768 for any new or side-by-side
server and record them in the host port registry.
The same path refresh occurs on server start, so a new executable cannot
silently retain the previous default read-data directory. A dashboard-selected
runtime is passed through to individual server lifecycle actions and campaigns.

Every `start` also snapshots the selected save into the tracked repository
artifact `saves/mod_playground.zip`. When `--source-save` is supplied, that
source is copied; otherwise the current isolated save is copied. This keeps
the latest reproducible base save available to collaborators without changing
the normal Factorio profile.

Run `deploy-if-required` only while stopped, then `start`. It compares and, when changed, copies the three
enabled mods (`factorio_cursor_rl_agent`, `factorio_laya_agent` and
`factorio_training_lab`) into the isolated server and configured Linux GUI mods
directory (default `~/.factorio/mods`), enabling them in the GUI
`mod-list.json` without disturbing other entries. The legacy two-mod staging
(`--without-laya-mod`) is limited to disposable fleet roots; see the
[host scheduler](rl/Laya_Host_Scheduler.md). Lua
changes require this deployment and a deterministic Factorio restart. Restart
the GUI client before joining this server. Loading the training-lab mod does
not create a training surface or alter Nauvis; training remains isolated by its
separate worker roots, saves, ports, and explicit commands.

### Native deterministic control center

The control center is `tools/dashboard_server.py`; it is a Python server and
does not need Node.js or npm. It binds only to `127.0.0.1:9137`. Start it with
the isolated server root and all native managers:

```bash
uv run --with-requirements requirements.txt python tools/dashboard_server.py \
  --port 9137 \
  --server-data ~/.local/share/factorio-rl/deterministic \
  --source-save ~/.factorio/saves/mod_playground.zip \
  --rcon-secret-file ~/.local/share/factorio-rl/deterministic/rcon-password \
  --server-manager scripts/manage_linux_deterministic_server.sh \
  --runner-manager scripts/manage_linux_deterministic_runner.sh \
  --campaign-manager scripts/manage_linux_deterministic_campaign.sh \
  --runtime-root ~/.local/share/factorio-rl/runtime/factorio-2.1.26 \
  --gui-mods ~/.factorio/mods
```

When those managers are configured, every dashboard lifecycle control invokes
a bounded Linux command—never PowerShell:

| Dashboard control | Native command sequence |
|---|---|
| Restart controller on current world | `manage_linux_deterministic_runner.sh restart` (preserves the world) |
| Stop Python runner | `manage_linux_deterministic_runner.sh stop` |
| Stop Factorio server | runner manager `stop`, then server manager `stop` |
| Stop operations console | Gracefully shut down `tools/dashboard_server.py`; Factorio and the runner are unchanged |
| Redeploy mod | `manage_linux_deterministic_server.sh deploy` (all three enabled mods to server plus GUI copy) |
| Restart server | `manage_linux_deterministic_server.sh stop`, then `start` |
| Start new 12h loop | User systemd supervisor; four aspect observers, primary fixer, independent review/tests and scoped commits; see [reliability workflow](deterministic/reliability_workflow.md) |
| Resume remaining time | Resume the recorded window, episode and pending fix with its original deadline |
| Stop loop | Stop owned controller/model processes; separately managed runner/server remain unchanged |
| Start fresh campaign | campaign manager `fresh`: runner stop, server stop, changed-mod deployment, verified reset, server start, manifest-gated controller start |

The live-output toolbar's **Copy last run** control copies the newest complete
runner session, including its `RUN START` and `RUN END` lines. It reads the
runner log directly rather than copying only the currently rendered log window.

The dashboard's **Research control** writes an ordered queue to
`<server-data>/logs/research-queue.json`.  **Set target** replaces that queue;
**Queue after current** appends unique technologies while preserving completed
and failed item state.  Both actions stop the current Linux runner and start it
in `research-queue` mode.  Each item reuses the existing research workflow:
preflight the technology, build or repair its science-pack production, then
call the mod's `/set_research` command.  Invalid, disabled, already-completed,
or prerequisite-ineligible targets fail closed and remain visible in the queue.

The technology picker is populated from the live force through the mod's
`/research_options` report. Locked technologies are not selectable. The next
repeatable level is selectable immediately, while a later level is exposed
only when each preceding level is already running or queued. For example,
`mining-productivity-5` can be appended while `mining-productivity-4` is
running, but cannot replace that active target by itself. This validation is
performed again against live `/research_status` before the queue file is
written.

This is an explicit queue, not autonomous technology-tree search.  The
deterministic runtime still does not maintain one authoritative production
manifest containing every item, measured rate, capacity, target, and expansion
location.  It reconstructs live requirements from Factorio reports, recipe
catalogs, snapshots, and planner state on each run; `autonomous-priorities.json`
is an operational priority snapshot, while the research queue is durable user
intent.  A future production-memory slice should add measured rate windows,
capacity targets, and owned production corridors before enabling automatic
rate-increase decisions.

A fresh episode writes an immutable-source manifest containing the source and
isolated SHA-256 hashes, baseline fingerprint, repository revision, dirty-file
count, episode ID, target, and lifecycle timestamps. The managed runner refuses
to start when either save hash or the repository revision differs from that
manifest. Reset backs up and replaces only the isolated copied save; it never
changes `~/.factorio/saves`. GUI deployment does not close a running GUI
client, so restart that client yourself before it joins after a Lua change.

For an explicitly authorized fresh deterministic campaign,
`scripts/manage_linux_deterministic_campaign.sh fresh` performs the atomic
lifecycle in one bounded command. `cycle` is a compatibility alias. Use
`--dry-run` to inspect the exact resolved sequence. Never use a controller
restart as a substitute for a fresh episode.

### Native deterministic checkpoint fleet

The checkpoint fleet is owned by one persistent user-systemd coordinator. Its
state and generated bundles live below
`~/.local/share/factorio-rl/deterministic/checkpoint-fleet`; it never writes a
lane into the repository save or GUI profile. Initialize the local catalog
from the tracked C0 input once:

```bash
scripts/manage_linux_deterministic_fleet.sh init \\
  --source-save "$PWD/saves/mod_playground.zip"
```

This copies the source into an immutable local C0 bundle and registers later
milestone definitions without claiming that they are runnable. The source
save is read-only. Install and start the persistent watcher with:

```bash
scripts/manage_linux_deterministic_fleet.sh install
scripts/manage_linux_deterministic_fleet.sh start
scripts/manage_linux_deterministic_fleet.sh status
```

The service runs `tools/deterministic_fleet_coordinator.py watch --execute`.
By default it gives frontier helpers the loopback Operations Console endpoint
`http://127.0.0.1:9137`; override that with `--helper-api-url` when the console
uses another local port.
Direct `status` and `run-once` calls are read-only by default; only the
service unit supplies `--execute`. The coordinator watches immutable `HEAD`
objects even when the operator checkout contains unrelated dirty work. Only
descendant commits enqueue an automatic default suite; rewinds and divergent
histories do not. The dashboard and coordinator share
`checkpoint-fleet.json`, its lock, and `coordinator-heartbeat.json`, so queue
mutations cannot be lost to a second facade schema.

### Mod-copy synchronization and GUI restart

Factorio does not hot-reload Lua scripts. Any changed mod script must be
synchronized to every runtime that will load it before joining or starting a
mission:

- All three enabled mods -> every participating native training worker, the
  deterministic server, and the matching GUI profile: `factorio_cursor_rl_agent`
  and `factorio_laya_agent` (both built from `factorio_mod/` by
  `tools/build_runtime_mods.py`) and `factorio_training_lab`. The Linux managers
  use `scripts/sync_linux_gui_mods.sh` for the GUI copy while preserving
  unrelated GUI mods. WSL copies (Windows-hosted workers only) are a separate
  set and need their own synchronization.

After synchronizing a script change, restart the affected Factorio server and
restart the GUI Factorio session before joining. A Python runner restart alone
is insufficient for Lua changes. The handoff must state which copies were
updated, which hashes were checked, and that the GUI restart is still required
or has been completed.

## Real-base rules

- Use `surface=nauvis`, `force=player` unless the user explicitly requests another target.
- Existing infrastructure is authoritative: go around it or fail safely.
- A machine count is not readiness. Check power, logistics, input delivery, throughput, working state, stock, and upstream supply.
- Prefer direct continuous transport; buffers require a measured reason.
- Preserve fluid purity and explicit separation.
- A live mission request means launch and observe the mission, not merely plan it or run tests.

## Training observation

For shared Laya campaign slots, use the [host scheduler runbook](rl/Laya_Host_Scheduler.md).
Its repository changes require deploying/restarting the installed scheduler and
freezing future cohorts with the gate-aware batch harness. Active frozen cohorts
remain separate; legacy admission controllers do not acquire the new shared lock.

Training multiplayer viewing is observational. The Observatory's **View in Factorio** control targets only the active owned training surface and spectator. Client and server training-mod scripts must match exactly before joining.

## Ports for new worlds

Fixed ports must sit below the host's ephemeral range (`cat
/proc/sys/net/ipv4/ip_local_port_range`; 32768–60999 on Miniship and Starship),
or the kernel may hand one to an outgoing connection first. On Miniship, use
20000–31999 for new cohort, worker or server blocks; 40000–46999 is reserved by
sysctl only to protect cohorts frozen there earlier. Since `03461efd` a Laya
cohort freeze rejects any window that overlaps the ephemeral range. Check live
sockets (`ss -H -lntu`) and record recurring assignments in
`~/Documents/PORTS.md` on the host that binds them. Side-by-side campaigns need
separate port bases, or on Factorio 2.1.25+ disposable fleet cohorts may opt
into OS-assigned ports (`"dynamic_ports": true` in `regression.json`, invoking
`--fleet-mode --game-port 0 --rcon-port 0` and recording the bound ports in
`server/bound-ports.json` and `manifest.json`).

## Reporting

For live operations, report:

```text
command -> important output -> conclusion
```

Then state whether the user must restart a runner, redeploy a Lua mod, restart a Factorio runtime, or do nothing.

## Shared source runtime mods (October 10, 2026)

`tools/build_runtime_mods.py` emits `factorio_cursor_rl_agent` and
`factorio_laya_agent` from `factorio_mod/`. Updated disposable and deterministic
managers enable both plus `factorio_training_lab`. The Laya bridge uses
`/laya_*` commands and `factorio_laya_mod/` reports; deterministic keeps its
existing names and `factorio_mod/` reports. Runtime-global activation values
are save data and take effect without changing mod code or startup settings.
New fleet candidates stage both artifacts; historical candidates keep their
recorded mod set.

Client and participating servers require the same three enabled artifacts,
versions, and content hashes for a switch without a mod-sync restart. Installing
this set requires an initial GUI/server reload; the protected production server
has not been redeployed by the exploratory Laya loop. Automated dual-load and
activation tests establish protocol behavior; an actual GUI join remains a
separate live check.
