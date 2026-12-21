<!-- Path: docs/rl/Laya_Cohort_Closeout.md | Purpose: Register the initiating thread and deliver one verified completion ping. -->

# Laya cohort completion notifications

## Starting a cohort

The initiating agent identifies itself when it enqueues a cohort. The controller
records `closeout_owner` in the immutable freeze. No per-cohort approval,
watcher, scheduled model turn or open dashboard is required.

- In a local T3 shell, enqueue normally. The launcher reads `T3CODE_THREAD_ID`.
- When launching through a wrapper, SSH or a service that drops the originating
  environment, pass `--owner t3:THREAD_ID` to `tools.laya_checkpoint_regression enqueue`
  or supply `owner=` to the Python `enqueue` function. Prefer a full T3 thread
  link to preserve the environment. The explicit argument takes precedence
  over a per-launch `LAYA_CLOSEOUT_OWNER`, then the initiating thread.
- Missing or malformed ownership stops a new enqueue before any registry
  files are created. Do not set a host-wide default. A T3 thread can run any
  provider. A qualified `codex:`, `claude:` or `opencode:` ID must identify
  a matching local T3 inbox. A native session alone cannot receive a T3 ping.

The Miniship controller's single user timer checks the frozen registry about
once per minute. It checks every planned job ID and arm, terminal status,
coordinator shutdown, reservation release and the scheduler's physical cleanup
checks. Cancellations before admission count toward the plan. A completely
unstarted cohort does not trigger delivery.

The controller queues a short completion message with the cohort name,
planned count and stable event ID directly to the owner. No review, adoption
or new run is requested. The private state records the freeze and job status
hashes, per-arm counts and T3 acknowledgment. The dashboard exposes pending
and uncertain alerts without thread IDs. An unavailable, mismatched or waiting
thread stays pending. The sender never falls back to another thread.

## Inspecting and reconciling

Run from the installed checkout with the project interpreter. Substitute the
registry and state paths from the installation. Use `check-owner` for a read-only
route check, and `register` for an existing cohort whose owner is known.
Registration pins the exact freeze without changing it.

```bash
python -m tools.laya_cohort_closeout check-owner --registry REGISTRY --owner t3:THREAD_ID
python -m tools.laya_cohort_closeout register --registry REGISTRY --state STATE --cohort COHORT --owner t3:THREAD_ID
python -m tools.laya_cohort_closeout inspect --registry REGISTRY --cohort COHORT
python -m tools.laya_cohort_closeout scan --registry REGISTRY --state STATE --legacy-ledger LEDGER --dry-run
```

A lock, the historical ledger and the private state suppress repeat sends.
A crash or timeout after delivery begins leaves an uncertain event. Check the
exact event ID in the destination history. Reconcile with `accepted` if it
arrived, or `not-sent` only if non-delivery is confirmed. Leave it uncertain
if the outcome remains unknown.

```bash
python -m tools.laya_cohort_closeout reconcile --registry REGISTRY --state STATE --cohort COHORT --event-id EVENT_ID --disposition accepted
```

## Installing the controller once

Use an immutable checkout. In `~/.config/laya-cohort-closeout.env`, set
`LAYA_CLOSEOUT_CHECKOUT`, `LAYA_CLOSEOUT_PYTHON`, `LAYA_CLOSEOUT_REGISTRY`,
`LAYA_CLOSEOUT_LEGACY_LEDGER`, `LAYA_CLOSEOUT_DASHBOARD_STATUS` and
`LAYA_CLOSEOUT_T3` to absolute paths. Remove the former global controller.
Use the project registry `data/laya-experiments`, the historical ledger
`data/laya-orchestration/laya-loop/notified.json` and the public status
`data/laya-cohort-dashboard/closeout.json`. Keep the existing private state
at `${XDG_STATE_HOME:-$HOME/.local/state}/laya-cohort-closeout/state.json`.

For a fresh controller only, run
`python -m tools.laya_cohort_closeout arm --registry REGISTRY --state STATE`
to set the initial cutoff. Verify a dry run, install the example service and
timer without their `.example` suffixes, reload user units and enable
`laya-cohort-closeout.timer`. Disable that timer to pause delivery. Preserve
the ledger and state on upgrades. Never run a second sender. No Factorio
restart, campaign change or new listener is required.

## Evidence receipt

Run `python -m tools.laya_evidence_receipt RECEIPT --repo PROJECT_ROOT`. This
validates the structure and file hashes. Inspect the underlying evidence before
accepting a causal claim or scheduling an experiment.

| Field | Shape |
| --- | --- |
| `version`, `outcome` | `1` and `complete` or `blocked`. A blocked receipt includes `blocker`. |
| Identity | Nonempty `host`, `runtime` and `owner`. |
| `source` | A full Git commit ID in `revision`, or `freeze` and `status` file references from the same cohort. |
| `evidence_level` | `diagnosis`, `unit`, `replay`, `matched_cohort`, `deployed` or `live`. |
| `checks` | Each has `description`, `result` (`passed`, `failed`, `observed` or `blocked`), and an `artifact` file reference. |
| `metrics` | Each has `name`, `predicate`, `measurement`, `numerator` (count or null), and positive `denominator`. Measurements include proxy, strict ever, strict final, strict earned, strict held and objective. Use the snake-case names from the validator. |
| Decision | Nonempty `finding` and `next_action`. Include queue disposition and the proposed verification or lifecycle action. |

Each file reference is `{"path": "relative/file", "sha256": "full digest"}`.
For tests, retain the command and exit status in the evidence artifact. For a
closeout, retain the per-arm counts, comparison window and adoption decision.
