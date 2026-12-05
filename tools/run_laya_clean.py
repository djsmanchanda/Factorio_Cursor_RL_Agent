#!/usr/bin/env python3
# Path: tools/run_laya_clean.py
# Purpose: Prepare, run and stop the clean Laya runner on a disposable copy of saves/mod_playground.zip.

"""Clean Laya runner CLI.

prepare/stop reuse the saved-world lifecycle (frozen installed mods, fleet-mode
server, owned root under data/laya-saved-world/).  run drives the decision loop
in training/laya_clean_runner.py: live (unpaused) by default and, with
``--decisions 0``, until the mission completes, a safe stop, or SIGTERM.
The source save is never modified.

Run artifacts under <root>: logs/laya-runner.log (deterministic format),
laya-runner.pid.json, laya-runner.heartbeat.json, evidence/clean-decisions.jsonl
and evidence/latest-status.json.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.laya_helper_agent import RUN_INDEX, launch as launch_helper
from tools.checkpoint_catalog import atomic_json
from core.local_time import local_stamp
from tools.run_ledger import LEDGER, record_laya_run
from tools.runner_process import runner_pid_record
from training.laya_clean_runner import LiveWorld, Settings, run
from training.laya_policy_artifact import variant_policy
from training.laya_variants import apply as apply_variant, load_variant, variant_hash
from training.laya_run_log import RunLog
from training.laya_mission_contract import campaign_cutoff, configured_budget, run_budget, validate_run_budget
from training.laya_saved_world import SavedWorldAdapter, file_hash, owned_root
from training.laya_checkpoint import load_bundle, export_bundle, restore_context

SOURCE_SAVE = ROOT / "saves/mod_playground.zip"


def saved_world(action: str, root: Path, *extra: str) -> str:
    # stdout is the result; stderr is passed through so a failed prepare/stop leaves its cause in the job log.
    return subprocess.run([sys.executable, str(ROOT / "tools/run_laya_saved_world.py"), action, "--root", str(root), *extra],
                          check=True, stdout=subprocess.PIPE, stderr=None, text=True).stdout.strip()


def runner_paths(root: Path) -> dict[str, Path]:
    return {"log": root / "logs/laya-runner.log", "pid": root / "laya-runner.pid.json",
            "heartbeat": root / "laya-runner.heartbeat.json", "journal": root / "evidence/clean-decisions.jsonl",
            "status": root / "evidence/latest-status.json"}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["prepare", "run", "stop"])
    p.add_argument("--root", required=True, type=Path)
    p.add_argument("--game-port", type=int, default=34230)
    p.add_argument("--rcon-port", type=int, default=27130)
    p.add_argument("--decisions", type=int, default=0, help="0 = no limit")
    p.add_argument("--measure-ticks", type=int, default=1800)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--stepped", action="store_true", help="Paused fixed-tick stepping instead of live play")
    p.add_argument("--speed", type=float, help="Live game speed (default 1.0)")
    p.add_argument("--fast-execution", action="store_true", default=None,
                   help="Yield asynchronous deterministic operations between decisions")
    p.add_argument("--no-helper", action="store_true", help="Skip the post-run Laya Helper review")
    p.add_argument("--actions", choices=["geometry", "deterministic"], default="geometry",
                   help="deterministic: Laya chooses among the deterministic runtime's operations "
                        "(training/laya_ops_runner.py); geometry: Laya's own build generators")
    p.add_argument("--policy", choices=["guided", "exploration"], default="guided",
                   help="guided: doc-rule preferences + exploration floor; exploration: uniform")
    p.add_argument("--variant", type=Path, help="Variant JSON (docs/rl/laya_variants/); default: the current workflow")
    p.add_argument("--frozen-model", type=Path, help="Frozen inference JSON matching the variant or ops checkpoint SHA-256")
    p.add_argument("--until-phase", help="Experiment window: stop once this phase is reached")
    p.add_argument("--max-game-ticks", type=int, help="Experiment window: stop after this many game ticks")
    p.add_argument("--research-target", help="Opt-in level-aware research objective (for example mining-productivity-4)")
    p.add_argument("--fixed-science-target", action="store_true", help="Research contrast: keep the initial 0.25 units/s target")
    p.add_argument("--research-sustain-ticks", type=int, default=18000)
    p.add_argument("--ops-checkpoint-dir", type=Path, help="Publish coherent ops generations under repository data")
    p.add_argument("--ops-checkpoint-ticks", type=int, default=54000)
    p.add_argument("--ops-resume-bundle", type=Path, help="Restore an exact, hash-verified ops generation")
    p.add_argument("--max-wall-seconds", type=float, help="Cumulative active wall budget across ops recovery")
    p.add_argument("--campaign-deadline", help="Frozen ISO 8601 cutoff with a time zone for a wall-bounded trial")
    p.add_argument("--experiment", help="Experiment id recorded with the run")
    p.add_argument("--source-save", type=Path, default=SOURCE_SAVE)
    p.add_argument("--mods-source", type=Path)
    p.add_argument("--mod-set", help="Runtime mod set to stage (tools/run_laya_saved_world.py RUNTIME_MOD_SETS); "
                   "omitted = the runner default")
    p.add_argument("--update-threads", type=int,
                   help="Factorio update-runner threads for this world (engine default when omitted)")
    p.add_argument("--cpu-affinity", help="taskset CPU list for this world (for example 0-3,8)")
    p.add_argument("--nice", type=int, default=0, help="Lower this server's CPU priority by 0..19")
    p.add_argument("--resume-bundle", type=Path, help="Hash-verified earned C1 checkpoint")
    p.add_argument("--export-checkpoint", type=Path, help="Save an earned C1 checkpoint after a successful run")
    p.add_argument("--jumpstart", action="store_true",
                   help="Restart a fresh controller on this already-running world after a stall or failure "
                        "(experiment): carry only earlier segments' lifecycle receipts")
    args = p.parse_args(argv)
    root = owned_root(args.root)
    ops_resume = None
    ops_meta = None
    if args.ops_resume_bundle:
        from training.laya_ops_checkpoint import load_bundle as load_ops_bundle
        ops_meta, ops_resume = load_ops_bundle(args.ops_resume_bundle)
        if args.resume_bundle or args.jumpstart or args.export_checkpoint:
            p.error("ops recovery cannot be mixed with geometry bundles or jumpstart")
    resume=load_bundle(args.resume_bundle) if args.resume_bundle else None
    if args.action == "prepare":
        if ops_resume and (deadline := ops_resume["settings"].get("campaign_deadline")) is not None:
            if campaign_cutoff(deadline) <= time.time():
                p.error("ops recovery campaign deadline has passed")
        extra = ["--mods-source", str(args.mods_source)] if args.mods_source else []
        if args.mod_set:
            extra += ["--mod-set", args.mod_set]
        if args.update_threads is not None:
            extra += ["--update-threads", str(args.update_threads)]
        if args.cpu_affinity:
            extra += ["--cpu-affinity", args.cpu_affinity]
        if args.nice:
            extra += ["--nice", str(args.nice)]
        source=(args.ops_resume_bundle/'source.zip' if ops_resume else args.resume_bundle/'source.zip' if resume else args.source_save)
        preparation_started = time.monotonic()
        print(saved_world("prepare", root, "--source-save", str(source),
                          "--game-port", str(args.game_port), "--rcon-port", str(args.rcon_port), *extra))
        if resume:restore_context(args.resume_bundle,root)
        if ops_resume:
            from training.laya_ops_checkpoint import restore_context as restore_ops_context
            restore_ops_context(args.ops_resume_bundle, root)
            manifest = json.loads((root / "manifest.json").read_text())
            manifest["ancestor_source_sha256"] = ops_meta["ancestor_source_sha256"]
            manifest["fixture_assisted"] = ops_meta["lineage"]["fixture_assisted"]
            manifest["ops_recovery"] = {"bundle": str(args.ops_resume_bundle.resolve()),
                                        "preparation_wall_seconds": time.monotonic() - preparation_started}
            (root / "manifest.json").write_text(json.dumps(manifest, indent=2))
        return 0
    if args.action == "stop":
        print(saved_world("stop", root))
        return 0
    if args.decisions < 0 or not 300 <= args.measure_ticks <= 18000:
        p.error("decisions must be >= 0 (0 = no limit) and measure ticks 300..18000")
    variant = load_variant(args.variant)
    settings, policy_options, runtime = apply_variant(variant)
    fast_execution = runtime.get("fast_execution", settings.fast_execution) if args.fast_execution is None else args.fast_execution
    if not isinstance(fast_execution, bool):
        p.error("fast_execution must be a bool")
    settings = dataclasses.replace(settings, until_phase=args.until_phase or settings.until_phase,
                                   research_target=args.research_target,
                                   research_progressive=not args.fixed_science_target,
                                   research_sustain_ticks=args.research_sustain_ticks,
                                   fast_execution=fast_execution)
    if ops_resume:
        saved_settings = Settings(**ops_resume["settings"])
        if ((args.max_game_ticks is not None and args.max_game_ticks != saved_settings.max_game_ticks)
                or (args.max_wall_seconds is not None and args.max_wall_seconds != saved_settings.max_wall_seconds)
                or (args.campaign_deadline is not None and args.campaign_deadline != saved_settings.campaign_deadline)
                or (args.research_target is not None and args.research_target != saved_settings.research_target)
                or (args.fast_execution is not None and args.fast_execution != saved_settings.fast_execution)
                or (args.speed is not None and saved_settings.game_speed is not None
                    and args.speed != saved_settings.game_speed)):
            p.error("ops recovery cannot replace its frozen objective, budgets or execution settings")
        settings = saved_settings
        if args.decisions and args.decisions != ops_resume["decision_limit"]:
            p.error("ops recovery cannot replace its cumulative decision budget")
        args.decisions = ops_resume["decision_limit"] or 0
        args.seed = ops_resume["seed"]
        if args.actions != "deterministic":
            p.error("ops recovery requires deterministic actions")
    if args.ops_checkpoint_dir and args.actions != "deterministic":
        p.error("coherent ops capture requires deterministic actions")
    try:
        if not ops_resume:
            if args.campaign_deadline is None and settings.campaign_deadline is None:
                # Legacy clean runs take their active wall allowance from the command line.
                settings = dataclasses.replace(settings, max_wall_seconds=None)
            settings = configured_budget(settings, args.max_game_ticks, args.max_wall_seconds, args.campaign_deadline,
                                         explicit_null=variant.get("settings", {}).get("max_game_ticks", 0) is None)
        cutoff = validate_run_budget(settings.max_game_ticks, settings.max_wall_seconds, settings.campaign_deadline,
                                     checkpoint=bool(args.ops_checkpoint_dir or ops_resume))
        if cutoff is not None and not ops_resume and cutoff <= time.time():
            raise ValueError("campaign deadline must be in the future")
    except ValueError as error:
        p.error(str(error))
    if args.research_target and (args.actions != "deterministic" or args.research_sustain_ticks < 300):
        p.error("research requires deterministic actions and a sustain window >=300 ticks")
    if args.actions != "deterministic" and (settings.mall_loan_reconciliation or settings.decision_wait_schedule != "off"):
        p.error("loan reconciliation and decision wait schedules require deterministic actions")
    if settings.fast_execution and (args.actions != "deterministic" or args.stepped):
        p.error("fast execution requires live deterministic actions")
    speed = settings.game_speed
    if speed is None:
        speed = float(runtime.get("speed", 1.0 if args.speed is None else args.speed))
    if args.actions == "deterministic" and not args.stepped and not ops_resume:
        settings = dataclasses.replace(settings, game_speed=speed)
    tag = {"variant_id": variant["variant_id"], "variant_hash": variant_hash(variant), "experiment": args.experiment}
    try:
        if ops_resume:
            from training.laya_ops_checkpoint import recovered_policy
            policy = recovered_policy(args.ops_resume_bundle, ops_resume["policy"], args.seed,
                                      selection=args.policy, variant_options=policy_options if args.variant else None,
                                      frozen_model=args.frozen_model)
        else:
            policy = variant_policy(ROOT, settings.catalog, policy_options, args.seed,
                                    selection=args.policy, frozen_model=args.frozen_model)
    except ValueError as error:
        p.error(str(error))
    if artifact := getattr(policy, "inference_artifact", None):
        tag["model_sha256"] = artifact.sha256
    paths = runner_paths(root)
    paths["journal"].parent.mkdir(exist_ok=True)
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    source_hash = file_hash(SOURCE_SAVE)
    run_id = f"{root.name}-s{args.seed}-{int(time.time())}"
    if ops_resume:
        run_id = ops_resume["run_id"]
    mode = "stepped" if args.stepped else "live"
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    started = local_stamp()
    log = RunLog(paths["log"], paths["heartbeat"])
    summary = {"decisions": 0, "failures": 0, "phases_reached": [], "stop": "runner_error"}
    with runner_pid_record(paths["pid"]):
        adapter = SavedWorldAdapter(root) if args.stepped else LiveWorld(root, speed)
        manifest = json.loads((root / "manifest.json").read_text())
        recovery_overhead = 0
        if ops_resume:
            recovery_overhead = (ops_meta["capture_seconds"] +
                                 manifest.get("ops_recovery", {}).get("preparation_wall_seconds", 0))
        if cutoff is not None or "run_budget" in manifest:
            manifest["run_budget"] = run_budget(settings)
            atomic_json(root / "manifest.json", manifest)
        log.start(command="run", runner="laya-clean", run_id=run_id, commit=commit, mode=mode, speed=speed,
                  decisions=args.decisions or "unlimited", policy=args.policy, seed=args.seed,
                  variant=f"{tag['variant_id']} {tag['variant_hash'][:19]}", experiment=args.experiment or "-",
                  window=f"until={settings.until_phase or '-'} max_ticks={settings.max_game_ticks or '-'}",
                  game=f"127.0.0.1:{manifest['game_port']}", root=root, log=paths["log"])
        if not args.no_helper:  # Live observer from RUN START; it writes the final review after RUN END.
            log("LAYA HELPER: observing " + launch_helper(run_id, paths["log"], root.resolve()))
        try:
            if ops_resume:
                from training.laya_ops_checkpoint import verify_restored
                verify_restored(adapter, args.ops_resume_bundle)
            wall_exhausted = cutoff is not None and (
                time.time() >= cutoff or (ops_resume and ops_resume["elapsed_wall"] + recovery_overhead
                                          >= settings.max_wall_seconds))
            if not args.stepped and not wall_exhausted:
                adapter.go_live()
                log(f"LIVE: game unpaused at speed {speed:g}; decisions are taken while the factory runs")
            if "model_sha256" in tag:
                log(f"INFERENCE ARTIFACT: sha256:{tag['model_sha256']}")
            if args.actions == "deterministic":
                from training.laya_ops_runner import lifecycle_receipts, run as run_ops
                carried = (lifecycle_receipts(paths["journal"].parent / "decision-states.jsonl")
                           if args.jumpstart else [])
                summary = run_ops(adapter, policy, journal=paths["journal"], decisions=args.decisions or None,
                                  measure_ticks=args.measure_ticks, seed=args.seed, run_id=run_id, emit=log,
                                  should_stop=stop.is_set, status_path=paths["status"], settings=settings,
                                  carried=carried, recovery=ops_resume, checkpoint_dir=args.ops_checkpoint_dir,
                                  checkpoint_ticks=args.ops_checkpoint_ticks,
                                  recovery_wall_seconds=recovery_overhead)
            else:
                summary = run(adapter, policy, journal=paths["journal"],
                              decisions=args.decisions or None, measure_ticks=args.measure_ticks, seed=args.seed,
                              run_id=run_id, emit=log, should_stop=stop.is_set, status_path=paths["status"],
                              settings=settings, initial_reached=resume['phases_reached'] if resume else ())
            if args.export_checkpoint:
                export_bundle(adapter,args.export_checkpoint,summary)
            if stop.is_set():
                log("STOP REQUESTED: runner stopped after its current decision; Factorio keeps running")
        finally:
            adapter.close()
            if file_hash(SOURCE_SAVE) != source_hash:
                log("SOURCE SAVE CHANGED during the run")
            log.end()
    # Index the run for later comparisons, then start the read-only post-run review.
    RUN_INDEX.parent.mkdir(parents=True, exist_ok=True)
    index = {"run_id": run_id, "root": str(root.resolve()), "commit": commit, "mode": mode, "started": started,
             "ended": local_stamp(), "summary": summary, "seed": args.seed, "speed": speed, **tag,
             "window": {"until_phase": settings.until_phase, "max_game_ticks": settings.max_game_ticks}}
    if cutoff is not None:
        index["window"].update(run_budget(settings))
    if resume:index['resume_checkpoint']={'path':str(args.resume_bundle),'save_sha256':resume['files']['source.zip']}
    with RUN_INDEX.open("a") as out:
        out.write(json.dumps(index) + "\n")
    try:
        entry = record_laya_run(index)
        print(f"RUN LEDGER: {entry['outcome']} highest={entry['highest_milestone']} -> {LEDGER}")
    except Exception as error:  # The ledger is bookkeeping; it never fails a run.
        print(f"RUN LEDGER: not recorded: {error}")
    print(json.dumps({"run_id": run_id, "journal": str(paths["journal"]), **summary}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
