<!-- Path: docs/rl/Laya_Cohort_Closeout.md | Purpose: Operate the controller closeout hook and validate evidence handoffs. -->

# Laya cohort closeout

The Miniship user timer checks the local frozen regression registry once a minute.
It wakes the configured T3 controller after all planned job IDs and arms reconcile,
the coordinator is stopped, and executed jobs have cleaned up and released their
reservations, processes and sockets. The check reuses the scheduler's existing
predecessor closeout gate. A cancelled-before-start job stays in the denominator.
A completely unstarted cohort does not trigger a review. The controller owns
interpretation, adoption and queueing under its current authority.

The service sends a queued message through the local `t3 thread send` command.
It pins the freeze and terminal job-status hashes and records the T3 acknowledgment.
The legacy notification ledger suppresses previously handled cohorts. A separate
durable state file suppresses duplicate deliveries across service runs or crashes.
If the T3 send outcome is ambiguous, find the exact closeout event ID in the
controller history and reconcile it before retrying. An already accepted event
must not be sent again. An unavailable T3 preflight retries at the next reconciliation.

## Install or inspect

Use an immutable checkout of the hook and the project's Python environment.
On Miniship, `LAYA_CLOSEOUT_CHECKOUT` in `~/.config/laya-cohort-closeout.env`
points to the installed sender and its unit templates. Run cohort inspection
from that checkout and receipt validation from the project checkout.
Confirm the local registry and owning T3 thread. Check campaign units and the
active deadline before changing the delivery path. The hook needs no Factorio
restart, save change or new network listener.

For a read-only historical check from the hook checkout:

```bash
python -m tools.laya_cohort_closeout inspect --registry PROJECT_ROOT/data/laya-experiments --cohort COHORT
```

For a new installation, populate `~/.config/laya-cohort-closeout.env` with
`LAYA_CLOSEOUT_CHECKOUT`, `LAYA_CLOSEOUT_PYTHON`, `LAYA_CLOSEOUT_REGISTRY`,
`LAYA_CLOSEOUT_LEGACY_LEDGER`, `LAYA_CLOSEOUT_CONTROLLER` and `LAYA_CLOSEOUT_T3`.
Use the absolute paths to the hook checkout, Python, local registry, historical
`notified.json` and T3 binary. Set the controller to the current owner's thread ID.
The Miniship registry and ledger are below `data/laya-experiments` and
`data/laya-orchestration/laya-loop`. Keep Starship on its existing drain policy.

Run `python -m tools.laya_cohort_closeout arm --registry REGISTRY --state STATE`
once. `STATE` defaults in the service to
`${XDG_STATE_HOME:-$HOME/.local/state}/laya-cohort-closeout/state.json`.
Arming starts the delivery window at the current timestamp and keeps any existing
state. Use `scan --dry-run` with the same paths and controller to check eligibility.
Install the example units without their `.example` suffix and enable the timer.
Use `journalctl --user -u laya-cohort-closeout.service` and the private state file
to verify the first actual wake. Keep periodic health monitoring and route terminal
notifications through a single sender. Disable the timer to roll back delivery.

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
