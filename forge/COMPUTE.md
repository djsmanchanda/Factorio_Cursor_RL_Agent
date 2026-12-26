<!-- Path: forge/COMPUTE.md | Purpose: Record Miniship capacity evidence and explain how to budget parallel Forge games. -->
# Forge capacity on Miniship

## How to run parallel work

1. Keep one update thread per Forge game. The [24 December measurements](../docs/overhaul/evidence/forge_threads_20261224.json) at tick 660,000 showed 2,457 ticks/s on one update thread and 2,004 on sixteen.
2. Use one lab and one FIFO worker per host. Use the same absolute `FORGE_LAB` in every worktree. Freeze the same runner revision for the worker and the cohorts. Queue short fixtures separately in time from long multi-planet games so the reservation can match the workload.
3. Put a positive number of GiB per game in the lab's optional `game_gib` file. Size long runs from late-game measurements. The default 2.5 is the historic starting estimate. A 7 GiB reservation covers the larger of the two sampled games below by only a small margin. Use representative full runs before raising concurrency. `at_once` and the FIFO's `--limit` remain upper bounds.
4. Compare completed games per hour and aggregate ticks/s at matched horizons. Track the service's memory and swap peaks, temperatures, failures and jobs still waiting. Increase by one slot at a time only while useful throughput improves and memory headroom holds.

### What the launch check does

Before each launch the runner takes the lab lock, reads Linux `MemAvailable`, and counts running games.
For each process launched from this lab's engine path it reserves any positive difference between
`game_gib` and current anonymous resident memory (`RssAnon`). The host has already charged the
resident pages. Leave 3 GiB for other work, plus one game reservation for the new job and the sum
of those growth allowances. A worker's `--memory` floor also has to be met.

For example, a 4 GiB reservation and games at 0.5 and 5 GiB require at least 10.5 GiB available
before starting another game. The first one can still grow by 3.5 GiB within its allowance.
The second already exceeds its allowance. This is an admission estimate, never a hard memory limit.

A live FIFO worker publishes its process cap, memory floor and start gap under its worker lock.
Direct `forge.run` callers yield to waiting tickets and obey these limits, even without `at_once`.
With a worker, the process cap counts all Factorio processes. Without one, `at_once` counts this
lab's engine. Sleeping callers release the gate. Direct runs never replace a frozen FIFO job.

An older active worker with an empty policy makes new direct callers wait until it stops.
Existing frozen callers, separate labs, scripts that invoke the engine themselves, and post-launch
growth above the chosen budget are outside this coordination. Direct runs can wait through a long
queue or a memory shortage. Keep the enclosing service deadline and check the lab's settings if
no work is admitted. Changing a file cannot change the limits baked into an older runner.

## What happened on 24–26 December 2026

Evidence below comes from the Miniship user journal, the FIFO log and tickets, process samples,
and the project agent history. Times are IST. The journal available for this audit covers part
of the window. Memory pressure was visible. No kernel OOM kill was established.

- On 26 December the first six-hour FIFO worker peaked at 21.2 GiB of memory and 5.6 GiB of swap on a 28.1 GiB machine. It used about 13 h 27 min of CPU, averaging 2.24 cores. This does not show host-wide CPU saturation. Separate services ran concurrently and their peaks cannot be added.
- At 11:20, agents reported four running, sixteen waiting, three held and 4.6 GiB available. At 12:02 the worker deadline interrupted both `hand-a1ced315` games. The two starts were at 11:54 and 11:56, each with a three-hour timeout. At 17:02 a handoff reported 1.9 GB available and skipped validation after launches outside the queue.
- At 17:34, `eggs0-playground` and `hand2-a1ced315-plain-1716983420` used 3.13 and 6.89 GiB of proportional memory, each near one core. The per-process peaks and lifetimes vary. These are samples from older frozen builds.
- By 17:34 there were 66 FIFO starts, 59 done, five failed and two active. Of 62 logged finishes, 25 successes and three failures took less than the 150-second gap. The successful games left 2,426 seconds of unused gaps, an upper bound on removable waiting time. Twelve withdrawals and three holds were outside the 66 starts.
- Among 22 successful scratch games reaching at least a million ticks the median was 1,379 ticks/s, ranging from 834 to 2,089. The maps and competing workloads differed. Compare failures separately before using throughput for a capacity decision.

### Experiments on the shared base

In one paired opening test, rich-1 and plain-1716983420 ran concurrently for 18,000 ticks each
under one bounded user service per build. Sharing unchanged survey rows reduced the combined
cgroup peak from 4,325,093,376 to 2,096,791,552 bytes. Batch elapsed time was 40.71 and 38.50
seconds. The plans, step bills and event files matched the controls. Separately, the survey
change barely affected a late save replay (512 to 506 MiB peak RSS). These observations do
not establish a safe slot count for a full campaign.

Replaying two completed 5.3M-tick logs in the Python cohort collector reduced peak RSS from
788 to 18 MiB with matching summary fields. That saving applies only to the collector.
A separate disposable cold seed served eight callers with one engine invocation.
These experiments used independent changes against `dff5b2b9`. The memory figures describe
different processes and windows and should not be added.

Earlier Laya work also showed why slot count alone is misleading. Agents reported 94.1°C with
28 jobs queued on 21 November, and a December scheduler replay found repeated cuts before the
original jobs had finished. Forge runs its planner in the game. Laya's RCON timings and slot
counts are not estimates of Forge capacity.
