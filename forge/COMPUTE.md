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
the effective per-game budget and current anonymous resident memory (`RssAnon`). The host has already charged the
resident pages. Leave 3 GiB on Miniship or 6 GiB on desktop hosts for other work, plus one game reservation for the new job and the sum
of those growth allowances. A worker's `--memory` floor also has to be met.

For example, on Miniship a 4 GiB reservation and games at 0.5 and 5 GiB require at least 10.5 GiB available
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

### Late replay capacity on 26 December 2026

The Miniship test used Factorio 2.1.28 and frozen belt builds from the local
Forge integration at `3c74f00c`. The control already shared unchanged rows.
The candidate changed the survey and pump search. Each game used one update
thread, glibc huge pages and the normal 3 GiB host reserve. Competing workloads
changed during the test. Peak RSS is the highest sampled Linux `VmHWM` in MiB,
read about once a second through the last live sample. Measurements include
shared pages and can miss a final spike.

Each run started on a disposable `forge-2100.zip` checkpoint from the
`speed26-base-cargo` series with a relative tick horizon. Use matching input
hashes, `start=scratch`, `report_every=600` and `stop_at=none` through the
managed save test client. These checkpoints cross the first Fulgora build.
The short window omits memory accumulated before the save.

| Map and window | Original | Compact ore and pump search | With bulk water scan | Total saved |
|---|---:|---:|---:|---:|
| rich-4, 2,100,000–2,160,000 | 1,075.0 | 892.2 | 775.3 | 27.9% |
| Playground, 2,100,000–2,172,000 | 1,273.0 | 1,098.1 | 946.6 | 25.6% |

Each memory measurement is from one run. Complete event logs matched byte for byte within
each row. A separate engine check compared every water coordinate in order
against the original query on Gleba (305,526 tiles) and Fulgora (403,045).
The placement search depends on this ordering. Repeat that check if the
engine's tile enumeration changes.

The save SHA-256 prefixes were `840f640f55f3` (rich-4) and `f8340622c4db`
(Playground). The original and final mod digests were `c3c8ecc94d5f` and
`46641e19bbca`. The same pair from tick zero on rich-4 with `dump=2` produced
identical plans, step bills and event logs through tick 18,000. The plan
checker passed. Opening peaks were 681.3 and 656.8 MiB.

#### Parallel replay trial

Forge Operations ran three original and four optimized Playground jobs
through tick 2,214,000, each starting from the same 2,100,000 checkpoint.
Both batches used the same private 1.5 GiB per-game allowance calibrated
for this short replay, a 5.5 GiB admission floor, four seconds between
eligible starts and a host process ceiling of nine. The worker could add
one slot after a stable throughput measurement. Overlap comes from worker
start and finish timestamps. Aggregate ticks/s includes startup and drain.

| Build | Completed | Median peak MiB | Lowest available GiB | Seconds at three games | Batch ticks/s |
|---|---:|---:|---:|---:|---:|
| Original | 3/3 | 1,289.6 | 5.86 | 38.19 | 1,561 |
| Optimized | 4/4 | 956.8 | 6.15 | 96.50 | 1,829 |

All seven event files matched (SHA-256 prefix `b93ae4f01635`). No game had
swap in the samples. Both batches peaked at three concurrent replays.
The fourth ticket started after the first finished. Different batch sizes,
host load and startup times prevent attributing the TPS difference to the
mod. Median peak RSS fell 25.8%.

For a memory-only estimate, the largest observed peaks plus 20% give about
1.51 and 1.13 GiB per replay. A 5 GiB game budget would fit three and four
respectively. That fourth simultaneous replay remains unverified. The earlier
recommendation of 7 GiB per long game predated the [host-specific
minimums](#what-the-launch-check-does). These replays did not measure peak
memory across a full multi-planet game from tick zero.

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
