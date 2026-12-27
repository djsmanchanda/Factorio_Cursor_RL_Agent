<!-- Path: forge/OPERATIONS.md | Purpose: Operate the shared Forge queue, protect desktop capacity and trace a run. -->
# Forge Operations

One user service per host owns Factorio launches for Forge. Every repository client uses its queue, including tests, map generation, replays, search and cohorts. The worker schedules games. All factory decisions still run inside Factorio. Use Miniship for sustained work. Keep Starship available for interactive use.

## Bring up a host

Use a single absolute lab on each machine. The default is `~/forge-lab`. Set `FORGE_LAB` consistently in every checkout for any other location. Remote cohort submission always targets `~/forge-lab`. The private engine belongs in `runtime/bin/x64/factorio` under the lab. Use a Git checkout and a Linux user session with systemd and busctl.

```sh
systemctl --user list-units 'forge-*' 'laya-*'
systemctl --user show 'forge-*.service' -p Id -p ActiveEnterTimestamp -p RuntimeMaxUSec
free -h
python3 forge/fifo.py status
# After previous campaigns, launchers and FIFO workers have drained
python3 forge/fifo.py start --runtime 28800 --mode many --refill
python3 forge/ops.py
```

Leave active services, campaigns and holds alone during migration. Inspect old waiting and running tickets before switching. Finish those with their original frozen launcher or preserve them and explicitly submit new names with verified owners. The new worker holds unverified waiting tickets. It never releases holds automatically. At startup it reconciles interrupted running tickets against receipts and refuses to proceed if it finds a process still using an interrupted run directory. Never mix old and new workers.

`start` freezes the controller under `controllers/`, including a revision, code digest and dirty-source record. A user-session lock also covers alternate labs. A second worker cannot start games. systemd enforces the deadline and owns all worker children. When a ticket's timeout plus 15 seconds per configured slot and 10 seconds of margin no longer fits, active games drain and the queue stays on disk. Start another bounded worker to continue. Use `--once` to exit when a preloaded queue empties. The default start gap is 10 seconds. With `--refill`, a successful exit of the newest game can end that gap early.

## Submit and investigate

T3 records the submitting thread automatically. For a non-T3 caller set `FORGE_OWNER` or pass `--owner` with a durable agent or experiment identifier. A Codex thread ID also works. Avoid secrets in identifiers or configuration. Choose a fresh name for each investigation.

```sh
python3 forge/fifo.py add probe-01 180000 --seconds 600 --mode single --cfg '{"start":"scratch"}'
python3 forge/fifo.py wait probe-01
python3 forge/fifo.py show probe-01
python3 forge/fifo.py history --filter probe --json
python3 forge/cohort.py round-01 arms.json --mode many --deadline 5400 --submit-only
python3 forge/cohort.py round-01 --wait
```

Use `--mod PATH/TO/forge/belt` on `add` for another checkout. Use `--resume SAVE.zip` instead of `--cfg` for an absolute tick target on an existing reporting save. Only save/reload fixtures and replays require a private loopback server. Cold seeds such as `"map":"rich-1"` use a managed slot to create the cached save. For cohorts, arms.json maps arm names to configuration objects. Use the same `--host miniship` or `--host starship` for submission and collection from another host. A cohort's `--workers` adds a ceiling. Its deadline is a per-game allowance in seconds after admission. Queue time is separate.

`add` and `--submit-only` can enqueue offline. Blocking clients require a healthy worker. Check status before retrying a disconnected submission. An existing ticket may still finish. Reattach by name. Inspect `runs/NAME/job.json` for the branch and full HEAD at freeze, dirty flag, checkout, agent, owner, thread, timestamp, configuration and ticket. A detached source says DETACHED. Generated fixtures without tracked source use the launcher's checkout and mark the mod generated. Frozen mod bytes and checksums distinguish edits at the same commit. `launch.json` records the actual save hash, execution mode, worker host and controller revision. `result.json` adds the terminal state, last observed tick, elapsed time and exit information. An exit alone does not establish a gameplay milestone. Check the events and validate the drawing. Use `history --filter` with a branch, SHA, run, cohort or owner to find related attempts.

## Control a running host

A resumed game or a game of at least one million ticks reserves at least 4 GiB
on Miniship and 6 GiB on Starship, including when the worker considers a short
backfill alongside it. The separate host reserves stay at 3 and 6 GiB respectively.
The lab's `game_gib` can raise the per-game budget. The worker reports its
long-game minimum as `long_game_gib` in JSON status. Drain and re-freeze an
older worker before using these defaults.

```sh
python3 forge/fifo.py mode single --minutes 30
python3 forge/fifo.py mode many
python3 forge/fifo.py limit 2 --minutes 60
python3 forge/fifo.py pause --minutes 15
python3 forge/fifo.py auto
python3 forge/fifo.py status --json
```

- **single** drains other managed games before the next exclusive start. Each exclusive ticket stays alone until terminal. This applies even if the host switches back to many. The one update thread is the fastest measured Forge setting. Other applications and legacy processes remain outside this guarantee.
- **many** starts with one slot. With a backlog, it tries one extra slot per healthy 30-second window of observed progress. It measures aggregate tick deltas over stable membership. A gain below 3% rolls back the target and defers further growth for 90 seconds. Finished games drain naturally. Sparse reports, short fixtures, changing maps and late-game slowdowns limit the comparison. This is a heuristic, not a throughput guarantee.
- **Host protection** uses available RAM, thermal readings and Linux CPU and memory pressure averages. Sustained warnings over three polls or severe pressure immediately suspend admissions and start a 30-second recovery window. A cap reduction leaves active games running. Starship and unknown machines use desktop defaults with two slots, 6 GiB reserve, nice 10, CPU weight 15 and IO weight 20. When under pressure the service shares a 65% single-core CPU quota until recovery. Missing desktop sensors cap admissions at one. Miniship defaults to a 12-process ceiling and 3 GiB reserve. See [capacity measurements](COMPUTE.md) for memory sizing. Use `--desktop` to opt into desktop protection elsewhere.
- **Starship** uses its laptop profile only if the CPU sensors report critical limits of at least 100 °C at startup and current CPU temperature and pressure readings are available. Below 93 °C, normal adaptive sizing applies. At 93–96 °C, allow one game under a shared quota of 65% of one core and drain any excess naturally. Wait 30 seconds after leaving that range before expanding. At 97 °C or above pause starts immediately. Three healthy readings below 97 °C can reopen one throttled slot during the cooldown. CPU and RAM pressure holds still apply.
- **Default desktop thermal recovery** keeps one start available at 80–83 °C for the first two warning polls, with the worker capped at 65% of one CPU when starting. A reading of 84 °C or three consecutive warnings blocks starts. After a heat-only pause, three consecutive healthy readings below 80 °C let an idle desktop start one game under the same quota. Further starts wait for the full 30-second recovery. Missing readings, CPU or memory pressure, and manual pauses prevent early recovery. RAM and process limits apply to every start.
- **Overrides** change admissions. A mode and a cap expire independently. Without `--minutes` each persists across restarts. `auto` clears both. The service limit, memory reservations and host health always apply. `hold NAME` removes a waiting job from consideration, `release NAME` restores its original position and `cancel NAME` cancels a specific job, including an active one. Never cancel another owner's work.
- **Console** distinguishes the current adaptive target from the worker cap and shows measured TPS, host pressure, decisions, queue and history. Use Tab and arrow keys to inspect a run, 1 or m for mode, p for pause, c for a 30-minute one-slot cap, a for automatic control and q to exit. No web port is required. The lab keeps `fifo/history.jsonl` for decisions and `fifo/actions.jsonl` for settings.

These functions replace Laya's occupancy, cooling, automatic targeting, history and operator controls for Forge. Laya's RCON logic, notification routes, machine-wide power changes and services remain separate. The queue enforces the repository workflow. It cannot prevent someone with shell access from invoking an engine binary or running an old checkout. Host-level isolation would require separate OS permissions.

## Slow selected games while they keep running

In the terminal dashboard, use the arrow keys to select an active game. Click **Slow 50%** or press **s**. The selected game gets half of one core and the queue loses one future slot. Repeat on another game to reduce capacity further. **r** restores the selected run. **R** clears all slowdowns, including those retained after a game finishes. Existing pauses, limits and desktop protections still apply.

For example, with eight active games, slow two to 35% of one core each and let the queue drain to six slots:

```sh
python3 forge/fifo.py slow run-a run-b --percent 35 --slots 6
python3 forge/fifo.py status
python3 forge/fifo.py restore run-a run-b
```

The worker applies changes on its next poll, typically within two seconds. The next two exits free capacity for other applications. After a third exit, the worker may admit one replacement if host health and other limits permit. No run gets cancelled, paused or restarted by these controls. An explicit `limit 6` alone drains to six without slowing any game.

- `--percent` accepts 10–95 and defaults to 50. This is a CPU budget for the entire game process, including its threads. Simulation speed varies with the map. Reducing CPU use does not immediately release the game's RAM.
- Without `--slots`, the ceiling drops by one per newly selected game, down to zero. To slow games without draining, set it to the current occupancy. A ceiling stays in effect after a selected run ends. The lowest remaining ceiling wins. Use `--minutes 15` to expire the requested slowdown and ceiling together, or `restore` with no names to remove all slowdowns. `auto` also clears unrelated overrides.
- **Deadlines stay fixed.** Check the selected game's remaining time before slowing a long run. A slow game may reach its existing timeout. Use temporary controls when time is tight.
- This requires a worker frozen with these changes, systemd with DelegateSubgroup support and the cgroup v2 CPU controller. Only worker-owned games are eligible. The controller changes a per-game CPU quota within its own delegated service. It never accepts operator-supplied PIDs or cgroup paths. A failed quota write appears in status, pauses admissions and is retried while the game continues. The action log records requests and the run receipt records applied CPU changes with timestamps and observed ticks.

In a Miniship CPU probe, lowering scheduling weight reduced CPU use only with direct competition on the same core. A CPU quota worked even on separate cores. In a disposable 360,000-tick game the same process used 98.98%, 34.94%, 49.99% and 99.02% of one core before, during two caps and after restoration. The samples lasted 10, 16, 6 and 8 seconds respectively. These measurements verify control of CPU time. They do not measure foreground app latency.
