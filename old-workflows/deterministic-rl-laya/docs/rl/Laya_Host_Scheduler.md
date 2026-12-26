<!-- Path: docs/rl/Laya_Host_Scheduler.md | Purpose: Operate the shared slot budget and migrate future cohorts without overstating live evidence. -->

# Host slot scheduler

`tools/laya_host_scheduler.py` owns the host ceiling; the fixed pool in
`tools/run_laya_batch.py` admits worlds against its fresh gate. Performance starts
at 24 and permits at most 30 worlds; balanced permits 26 and cool permits 20.
In auto mode the scheduler follows the system power profile. Explicit
modes override it. Check the live host config and target before tuning.

### Miniship throughput settings — 2026-12-21 05:02 IST

Miniship uses a p95 hold floor of 42 normalized UPS and a growth margin
of 2. Its p98 floor remains 41.5. At 6× these correspond to 252 UPS
to hold, 264 to try another slot and 249 at the slower tail. These are
fixed thresholds based on an observed four-world mean of 301 actual UPS.
They allow roughly 16% slowdown at p95 relative to that baseline. Other
workloads may have a different baseline.

A one-slot trial must improve aggregate normalized UPS after a full
180-second measurement window. For worlds at the same speed the gain
ratio is identical in measured UPS. Use `metrics.measured_total_ups` for
actual throughput and check sample coverage before interpreting it.

At 05:12 IST the host recovery margin changed from 1°C to 0.5°C.
Performance and balanced modes can try another slot below 95.5°C
when UPS and other checks pass. Cool mode shares the margin, so its
growth cutoff is 84.5°C. Soft reductions still start after three hot
samples at or above 96°C (85°C in cool mode) outside settling.
At 97°C the scheduler immediately caps admission at two fewer than
the active count, subject to the slot floor. Running worlds finish normally.

### Repeated UPS reductions — repository change, 2026-12-21 05:34 IST

After a low UPS reduction, the scheduler waits for the configured
settling time before counting slow samples again. Only a prior UPS
reduction delays the next UPS cut. The first low UPS reduction can
still happen during a thermal or growth cooldown, including under
a manual ceiling. If the active count
still exceeds the target, a low sample reports `draining` and cannot
trigger another cut. The controller needs fresh low samples at or below
the target. Hard thermal, memory and runner safety caps take priority.

The installed Miniship scheduler cut the target from 16 to 10 while
16 worlds continued to run. Across 20 observations from 05:11 to 05:31
IST its target reached eight. Replaying those observations with the
change gave a final target of 14. This tests admission decisions only.
Miniship deployed ade81079 at the idle boundary on 2026-12-21 at 08:24 IST.
The scheduler heartbeat and gate recovered with unchanged operator settings.
The temporary private dashboard uses the matching code and original expiry.
The shared LAN dashboard remains read-only.

The scheduler reads decision-log UPS, temperature, memory and runner liveness.
Growth compares aggregate UPS after the increased population has a complete
measurement window. Incomplete trials do not establish a sweet spot. A safety
cap applies even while the population or its measurements are incomplete.
Different factory phases still confound aggregate UPS: validate campaign jobs
completed per wall-hour in matched windows before claiming a throughput gain.

## Backfill independent regression cohorts (2026-12-21)

When queuing a new independent experiment behind a busy Miniship campaign,
use `backfill_after` for queue order. Keep `after` for actual dependencies
such as a validation verdict, checkpoint, shared port range or required
cleanup. Both lists can be used together with distinct names. A strict
dependency must finish before any backfill. Use a coordinator containing
this implementation when freezing and running the new experiment.

```json
{
  "after": [],
  "backfill_after": ["laya-earlier-independent-cohort"],
  "dynamic_ports": true
}
```

The regression coordinator waits until every previous job is either running
with a reserved world under an active unit, or terminal with cleanup verified
or no attempt started. Queued and preparing jobs, retained reservations,
unknown identities and missing evidence keep the new cohort waiting. Each
attempt rechecks the predecessor files under the host admission lock.
A live host gate, available memory, worker and port limits, the full wall
allowance and ten-second spacing still apply. A backfill dependency cannot
authorize overlapping fixed port ranges. Use separate ranges or dynamic
ports. Each admitted job records the count of running predecessors by
cohort in `backfill_running`. Include this overlap in timing comparisons.

The `handoff-ready` command checks queue eligibility for a fresh successor.
It never reserves capacity. Old freezes retain their original scheduling
rules. No host service upgrade is required. Physical closure and experiment
adoption remain separate checks.

## Future cohorts

The `metrics.six_x` report counts current, measured 6× runners only.
`samples` counts qualifying decision windows, `at_360_ups` counts those
averaging at least 360 actual game ticks per wall second and `min_ups`
is the slowest of these samples, or null with none. A finished or unstable
runner does not qualify. The latest decision must be within half a window
of its heartbeat, capped at 60 seconds. The report does not extrapolate
to unmeasured slots. Compare multiple complete windows with similar
mission phases before claiming sustained capacity. Admission, normalized
UPS floors and safety limits are unchanged.

Freeze the committed scheduler-aware batch harness and matching runner code.
Use a cohort root directly under the shared registry and distinct port bases.
For Miniship the registry is
`/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments`.
Configure the fixed pool with:

```json
{
  "concurrency": 30,
  "adaptive": false,
  "host_budget": {
    "registry": "/home/miniship/Github_Desktop/Factorio_Cursor_RL_Agent/data/laya-experiments",
    "stale_seconds": 180,
    "admit_interval_seconds": 10,
    "admit_min_available_gb": 4.5
  }
}
```

The repository runner has no per-cohort scaler. It reserves each admission under
a shared Linux file lock and publishes `preparing` before releasing that lock.
It counts all cohorts' preparing/running worlds, including legacy cohorts and
stale occupancy records. It ignores old per-cohort ceilings such as C14b's 14;
their real worlds still consume slots. A missing, invalid or stale gate blocks
new admissions. Failed cleanup retains its reservation until the owner checks
the world and reconciles the status. The published `allocations` field is
diagnostic; it does not enforce fairness between cohorts.

All participating new supervisors must share the registry and this protocol.
Legacy supervisors do not take the admission lock and discard stale gates after
900 seconds, so mixed operation lacks the new protocol's host-wide guarantee.
Keep legacy constraints explicit while they drain.

**Do not migrate by setting `adaptive: false` on the old Miniship harness.** Its
admission check depends on the legacy scaler's decision and stays at `start`
when that scaler is disabled. Use the new harness for fresh cohorts. It refuses
to overwrite an existing `job-status.json`. `--resume` retains terminal outcomes
and records unfinished attempts before rerunning them in fresh worlds; it does
not reattach running worlds. Use it only after confirming the old supervisor
and its worlds are stopped. Let active frozen cohorts finish. Replacing an idle
cohort requires stopping its old supervisor, retaining its freeze/status and
all planned-job accounting, then launching a new recorded cohort. Do not patch
active frozen code or silently discard previous attempts.

Runtime controls are optional and recorded in each world's manifest:
`runtime.update_threads`, `runtime.cpu_affinity` (a taskset list or `slot`),
`runtime.nice`, and `runtime.python_nice`. Python niceness applies only to the
decision runner; preparation leaves the engine's inherited priority alone.
Keep runtime settings identical across matched arms unless that setting is the
declared experimental factor.

## Controls

Run commands from the repository root with the same explicit state paths as the
service. For the currently installed Miniship copy:

```bash
H=/home/miniship/.local/share/laya-host/laya_host_scheduler.py
.venv/bin/python "$H" --root data/laya-host --registry data/laya-experiments status
.venv/bin/python "$H" --root data/laya-host --registry data/laya-experiments target 12 --for 2h
.venv/bin/python "$H" --root data/laya-host --registry data/laya-experiments pause --for 1h
.venv/bin/python "$H" --root data/laya-host --registry data/laya-experiments resume
.venv/bin/python "$H" --root data/laya-host --registry data/laya-experiments bump +2
.venv/bin/python "$H" --root data/laya-host --registry data/laya-experiments mode auto
```

`--until "2026-10-21T22:00:00+05:30"` is an alternative to `--for`.
Commands take effect on the next service cycle (up to 60 seconds); expiry also
uses that cycle. Pause means target zero: running worlds finish, and new ones
wait. Expiry/resume restores the saved target and automatic search. Changing
`configure --start` alone does not reset an existing search; `reset` does.

Two ways to change the slot count:

- **`target N` pins a ceiling.** The count stays at N (lower only under a safety
  cap) and automatic growth stops until `resume`/`clear-target` or expiry, which
  restore the previous target.
- **`bump N` or `bump +N` nudges the search.** It clears any manual target and
  restarts the automatic search from the new count. The scheduler then keeps it
  while healthy, tries higher when aggregate UPS improves, and steps down on the
  UPS floors, temperature, memory or an unstable runner. Use it to say "try more"
  without taking control away from the scheduler.

## Installation and lifecycle

`systemd/laya-host-scheduler.service` is a user-unit template for the conventional
checkout path. Installation copies the verified script to
`~/.local/share/laya-host/laya_host_scheduler.py` and the unit to
`~/.config/systemd/user/`, followed by daemon reload and a scheduler restart.
Inspect active `laya-*` units and deadlines first. Deployment is a separate,
explicitly authorized lifecycle action; a repository commit does not update the
installed copy. Preserve `data/laya-host/config.json`; read `status` afterward
to verify mode, ceiling, gate freshness and actual worlds. No Factorio/mod restart
is required for scheduler-only changes. Cohort code requires a new freeze.

## Audit evidence, 2026-10-21

Thread `d3a4dea1-e1c3-46b4-bca5-3e3f7c3bc4ad` deployed the earlier scheduler.
A read-only check at 16:35 IST confirmed start 24 / maxima 30,26,20,
target 24, actual 12 worlds, 244 queued, and both legacy supervisors active.
The source and installed scheduler hashes matched at audit start. The admission
integration and trial fixes in this document have offline regression evidence;
they have not been deployed or exercised in a live campaign.

The one-update-thread result is a short offline benchmark, not a live throughput
gain. Thread ordinal 3, activity 265–279: copied C14b `steelbill-s79404` took
30.733/32.814 ms for 600 updates with one thread versus 217.215 ms with 16,
checksum 2399675684; affinity varied and samples were single runs. Another save
gave 49.550/54.489 versus 480.379/495.873 ms. The thread's combined range mixed
those conditions. Test `update_threads=1` cohort-wide in a recorded comparison
before adopting it as a performance default.

## Review fixes prepared on Starship (2026-10-22)

Soft thermal derating now requires three consecutive samples (`thermal_samples`),
while a low UPS tail requires two (`unhealthy_samples`). A soft reduction holds
for `settle_windows * window_seconds` before another soft drain. A transient hot
sample inhibits growth without lowering admission. Hard temperature, low-memory
and unstable-runner caps still apply immediately, including during settling.
Existing configured temperature/UPS thresholds are unchanged. The knobs are
exposed as `configure --thermal-samples N --unhealthy-samples N` (1–10).
These are tested control semantics, not demonstrated live throughput gains.

Test update-thread count in a separate frozen arm with `runtime.update_threads`;
do not combine it with the controller change when estimating either effect.
Activation requires the handler to synchronize the verified script and restart
only the scheduler at a recorded campaign boundary. Active frozen arms are not
changed by this repository work.

## Cohort admission and durable attempts (2026-10-23)

New frozen `run_laya_batch` supervisors support `--admission drain|run|cancel_queued
--request-id ID --reason TEXT` (optional repeated `--job-id ID` for selective
cuts). Requests are idempotent; reusing an ID with different content fails.
Drain stops new admissions while reaping, heartbeats, reports and cleanup
continue. It does not signal running children. Cancel affects only queued jobs.
The supervisor remains alive until work is resumed, cancelled or deadline-cut.
Never SIGSTOP a supervisor to edit its queue.

`planned-jobs.json` preserves the original denominator; `batch-events.jsonl`
retains requests, cuts and complete attempt receipts. Interrupted queue retries
remain fresh-world attempts with full prior evidence. `--resume` refuses a live
owned runner/world and a second supervisor is excluded by a lifetime lock.
Cleanup errors keep their world reservation and slot; other completions still
reap. Exit/collection and cleanup timestamps are separate. A game-window stop,
wall cap, cohort deadline and operator stop have distinct causes.

A manifest's `depends_on` lists predecessor cohort roots. Missing, unknown or
unreconciled occupancy blocks admission without reserving slots. Terminal
predecessors unlock only execution, never candidate adoption. Freeze the chosen
baseline and contrast explicitly. Live/final v3 reports retain all planned jobs
and unknown-aware final, choice/output and research pair counts. Older frozen
supervisors do not gain these controls; do not modify active freezes.

## Trial wall allowance (2026-10-24)

The user-selected allowance for new ordinary Laya trials is **7,200 seconds**
on both hosts. New cohort generators must write `trial_wall_seconds: 7200`
explicitly. The batch supervisor uses the shared default from
`tools/laya_batch_defaults.py` when that field is absent. Explicit budgets in
existing freezes remain authoritative; longer research windows such as15,000
seconds are retained. This changes wall allowance, not game ticks, stall
horizons, acceptance or the hard cohort deadline. Admission still requires a
whole trial allowance to fit before cohort end.

Current cohorts may receive the increase only through a supported transition
that preserves live worlds, attempt history and matched conditions. The active
legacy supervisors cache both manifest budgets and per-attempt end times;
their run/drain/cancel controls do not extend those budgets. Editing a manifest
would not extend running attempts. Do not restart a supervisor with live worlds,
patch its active freeze or reset a world to force the increase. Retain such cohorts' declared windows and
apply7,200 seconds at their next newly frozen comparison. Old6,000-second
evidence and restored checkpoint budgets must never be relabeled as7,200.

A waiting cohort with zero admissions may be drained, verified world-free and
stopped for an offline pre-admission amendment. Preserve the original batch,
freeze, plan, source identities and unit deadline; record the budget-only diff
and refreshed batch hash, then resume its frozen supervisor with `--resume`
behind unchanged dependencies. Both matched arms receive the same new budget.
This is a recorded new contract before first admission, not a hot extension.

### Opt-in wall-only regression window

New disposable regression freezes using `tools/run_laya_clean.py` or
`tools/run_laya_mixed.py` can set `max_game_ticks` to explicit JSON null.
Supply finite positive `trial_wall_seconds` and a time-zone-qualified `until`
that leaves room for a full attempt. Declare the same null game tick window
in any associated experiment contract. The scheduler binds the window in the
freeze and attempt records and passes the wall allowance and campaign cutoff
to the runner. The scheduler timeout covers setup and execution. It reports
`wall_timeout` when either its hard attempt timeout or the runner's wall stop
fires and releases the slot after verifying scoped cleanup. Positive integer
tick windows keep their existing command and freeze compatibility.

## Matched multi-variation comparisons (2026-12-01)

Use about ten matched seeds by default. For each seed, schedule one job per
variation and exactly one common control job. Hold the save, runtime, policy
seed and time budget matched across arms outside the variation under test.
Use the shared control result for every treatment on that seed. Three
variations require 40 jobs on ten seeds. When the user requests helpers,
select the seed first and give its control and every treatment helper coverage.

## Full-cohort size by arm count (2026-11-27)

For a separately planned full cohort, the user-selected size scales with arm
count, validation set included. The machine-readable source is
`COHORT_SIZE_BY_ARMS` in `tools/laya_regression_scheduler.py`.
`cohort_size_rule()` derives the split
and every freeze records it as `cohort_size_rule` in `freeze.json`. The table
and the staged validation/continuation split apply to measurement and
saved-world cohorts; `mixed-start-v1` keeps its existing 120–150 job band.

| Arms | Total | Validation stage | Continuation stage |
|---|---|---|---|
| 2 | 120 | 18 (9 seeds × 2) | 102 (51 seeds × 2) |
| 3 | 150 | 18 (6 seeds × 3) | 132 (44 seeds × 3) |
| 4 | 180 | 20 (5 seeds × 4) | 160 (40 seeds × 4) |
| 5 | 200 | 20 (4 seeds × 5) | 180 (36 seeds × 5) |

The validation stage is about one wave of concurrent worlds, rounded up to
whole seeds per arm. "Wave" means the roughly 18–20 worlds the host scheduler
has observed running at once in recent cohorts; it is not the configured
ceiling (up to 30 worlds in performance mode, above) and changes with mode,
temperature and UPS. It screens for major regressions or unseen bugs; the continuation stage
runs only once it clears cleanly. Keep validation and continuation seeds
disjoint; never double-count seeds across stages. `planned_stage` in the
recorded rule says whether a freeze matches the validation, continuation or
full size; smaller smoke and pilot freezes stay legal and are labelled
`off_rule`.

## Freeze-time guards (2026-11-27)

- **Cohort names** must be descriptive. A bare milestone id (`C7`, `c9`,
  `C47`) is refused so cohorts never collide with checkpoints C0–C9.
- **Runtime mods.** Each arm's `tools/run_laya_saved_world.py` declares the
  mods it stages (`RUNTIME_MOD_SETS`) and the files each needs
  (`REQUIRED_MOD_FILES`: `info.json`, `control.lua`). The freeze fails with
  `missing_runtime_mod` when the mod snapshot lacks a mod or a required file,
  naming the arm, mod, missing files and available mods (2026-11-26:
  `laya-c7-factorial-val-20` lost all 5 arms in prepare on a 2-mod C6
  snapshot). The check follows each arm's selected runner: a saved-world
  wrapper must ship the helper (`missing_saved_world_helper`). A factory
  captured before the Laya mod existed may run as
  `"runtime_mod_set": "legacy-two-mod-v1"` (cohort- or arm-level); it is never
  inferred, and the freeze refuses it unless the runner forwards `--mod-set`.
  The server manager's matching `--without-laya-mod` works only with
  `--fleet-mode`, an explicit disposable `--root` other than the canonical
  deterministic root, and bootstrap/start/stop/status.
- **Ports.** New freezes reject any port window that overlaps
  `/proc/sys/net/ipv4/ip_local_port_range`; pick bases below its lower bound
  (Miniship: 32768). `ip_local_reserved_ports` (Miniship: 40000–46999) is a
  host safeguard for cohorts frozen there earlier, not a window for new ones.
  `freeze.json` records `ephemeral_range_at_freeze` and
  `reserved_ports_at_freeze`; already frozen cohorts replay their window.
- **Blocked head job.** The host scheduler reports `admission_port_blocked`
  once a live cohort's first queued job has waited 60 s on a held game or RCON
  port, naming the holding socket and process (`ss`, else `/proc/net`). It is
  report-only and never skips the job. The 10-minute `admission_stall` alert is
  unchanged.

## Growth headroom (restored October 26)

Holding the current population uses the configured UPS floors. Trying another
slot additionally requires `growth_margin_ups` (default 5) above the p95 floor
and actual population equal to the target, so draining populations do not
trigger another growth trial. CLI `configure --growth-margin-ups` accepts only
finite nonnegative values. Publishing this source does not restart the installed
host scheduler; its existing deployment remains authoritative until updated.
