<!-- Path: forge/COMPUTE.md | Purpose: Record Miniship capacity evidence and explain how to budget parallel Forge games. -->
# Forge capacity on Miniship

## How to run parallel work

1. Keep one update thread per Forge game. The [24 December measurements](../docs/overhaul/evidence/forge_threads_20261224.json) at tick 660,000 showed 2,457 ticks/s on one update thread and 2,004 on sixteen.
2. Use one lab and one FIFO worker per host. Use the same absolute `FORGE_LAB` in every worktree. Start the [frozen operations worker](OPERATIONS.md) before using blocking clients. Queue short fixtures separately in time from long multi-planet games so the reservation can match the workload.
3. Put a positive number of GiB per game in the lab's optional `game_gib` file. The short-game default is 2.5 GiB. For older or unusually large builds, increase the allowance based on measured late-game peaks. `at_once` and the FIFO's `--limit` remain upper bounds.
4. Compare completed games per hour and aggregate ticks/s at matched horizons. Track the service's memory and swap peaks, temperatures, failures and jobs still waiting. Increase by one slot at a time only while useful throughput improves and memory headroom holds.

### What the launch check does

Before each launch the runner takes the lab lock, reads Linux `MemAvailable`, and counts running games.
For each process launched from this lab's engine path it reserves any positive difference between
`game_gib` and current anonymous resident memory (`RssAnon`). The host has already charged the
resident pages. Leave 3 GiB on Miniship or 6 GiB on desktop hosts for other work, plus one game reservation for the new job and the sum
of those growth allowances. A worker's `--memory` floor also has to be met.

For example, a 4 GiB reservation and games at 0.5 and 5 GiB require at least 10.5 GiB available
before starting another game. The first one can still grow by 3.5 GiB within its allowance.
The second already exceeds its allowance. This is an admission estimate, never a hard memory limit.

The worker counts all Factorio processes against the lower of its configured limit and
`at_once`. A replay or a request for at least one million ticks raises the per-game floor
to **4 GiB on Miniship** or **6 GiB on Starship and other desktop hosts** for
the whole admission calculation while it is active or about to start. A higher
`game_gib` still applies. These estimates can be exceeded. Some older builds
used over 6 GiB per game. Check `long_game_gib` in `fifo.py status --json`
to verify which minimum the frozen worker uses.
The worker checks these limits before admission and keeps reaping children while blocked.
Use one lab and drain older launchers before switching. The worker cannot reclaim memory
already allocated by a game or guarantee headroom after an unexpected increase.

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

## Forge Operations smoke comparison, 26 December 2026

On Miniship a frozen development controller on top of `5844e772` ran four playground
games with `start=scratch`, `stop_at=none`, a 600-tick reporting interval and a
360,000-tick horizon. The two exclusive games finished in 158.65 seconds together
(4,538 ticks/s). The two adaptive games overlapped by 58.24 seconds and finished in
132.57 seconds (5,431 ticks/s). This is a 19.7% gain in aggregate throughput in one
sequential comparison. Mean per-game time was 79.32 seconds exclusive and 95.40
seconds adaptive. All four event files had the same SHA-256 digest
`a8c5b632a922d25138446e94b03c308293e84f26713f23508366e1515d3ddee1`.

TPS here means total terminal ticks divided by the interval from first launch to last
receipt in each pair. The measurements include startup and drain. Other services were
running. The adaptive pair encountered a heat warning and the target dropped while
both games finished. These short runs measure neither late-game capacity nor Starship
responsiveness. Retest with matched maps and long horizons before raising limits.
