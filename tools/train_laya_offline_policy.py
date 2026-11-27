#!/usr/bin/env python3
# Path: tools/train_laya_offline_policy.py
# Purpose: Extract Laya decision trajectories into a compact dataset and train the GPU AWR option-scoring policy.

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from training.laya_offline_policy import (
    FEATURE_DIM,
    extract_menu_features,
    train_awr_mlp,
    trajectory_return,
)


def extract_dataset(cohort_dirs: list[Path], output: Path, *, max_runs: int = 0) -> dict:
    """Scan cohort directories, encode every decision menu, and write compressed NPZ dataset."""
    flat_chunks: list[np.ndarray] = []
    offsets: list[int] = [0]
    chosen_list: list[int] = []
    returns_list: list[float] = []
    run_ids_list: list[int] = []
    guided_hit_list: list[float] = []
    is_winner_list: list[bool] = []

    run_counter = 0
    winner_runs = 0
    c7_runs = 0
    skipped_lines = 0
    cohorts_used: list[str] = []

    for cohort_dir in cohort_dirs:
        js = cohort_dir / "job-status.json"
        if not js.is_file():
            continue
        data = json.loads(js.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
            continue
        used_this_cohort = 0
        for job in data["jobs"]:
            if max_runs and run_counter >= max_runs:
                break
            if not isinstance(job, dict) or job.get("status") not in ("completed", "timeout"):
                continue
            world = job.get("world")
            if not world:
                continue
            ds_path = Path(world) / "evidence" / "decision-states.jsonl"
            if not ds_path.is_file():
                continue

            base_ret = trajectory_return(job)
            sr = job.get("strict_reached") or {}
            pr = ((job.get("research_acceptance") or {}).get("previous") or {}).get("produced") or {}
            has_c7 = bool(sr.get("C7"))
            winner = has_c7 or int(pr.get("chemical-science-pack") or 0) > 0 or int(pr.get("production-science-pack") or 0) > 0

            run_id = run_counter
            added_decisions = 0
            with ds_path.open("r", encoding="utf-8") as handle:
                for line in handle:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        rec = json.loads(line)
                    except json.JSONDecodeError:
                        skipped_lines += 1
                        continue
                    options = rec.get("options") or []
                    state = rec.get("state") or {}
                    choice = rec.get("choice") or {}
                    chosen_oid = choice.get("option_id")
                    if len(options) < 2 or not chosen_oid:
                        continue
                    idx_match = next((i for i, o in enumerate(options) if o.get("option_id") == chosen_oid), None)
                    if idx_match is None:
                        continue
                    menu = {"needs": rec.get("needs") or [], "options": options}
                    mat, _ = extract_menu_features(state, menu)
                    if mat.shape[0] != len(options):
                        continue

                    out = rec.get("outcome") or {}
                    step_bonus = 0.0
                    if out.get("ok") is True:
                        step_bonus = 0.25
                    elif out.get("code") in ("compact_mall_allocation_changed", "unchanged_failure"):
                        step_bonus = -0.35

                    dist = rec.get("distribution") or []
                    guided_top_oid = max(dist, key=lambda r: float(r.get("probability") or 0.0)).get("option_id") if dist else None

                    flat_chunks.append(mat)
                    offsets.append(offsets[-1] + mat.shape[0])
                    chosen_list.append(idx_match)
                    returns_list.append(base_ret + step_bonus)
                    run_ids_list.append(run_id)
                    guided_hit_list.append(1.0 if guided_top_oid == chosen_oid else 0.0)
                    is_winner_list.append(winner)
                    added_decisions += 1

            if added_decisions > 0:
                run_counter += 1
                used_this_cohort += 1
                if winner:
                    winner_runs += 1
                if has_c7:
                    c7_runs += 1
        if used_this_cohort > 0:
            cohorts_used.append(f"{cohort_dir.name}:{used_this_cohort}")

    if not flat_chunks:
        raise ValueError("No valid decisions extracted from supplied cohorts")

    output.parent.mkdir(parents=True, exist_ok=True)
    flat_x = np.concatenate(flat_chunks, axis=0)
    np.savez_compressed(
        output,
        flat_x=flat_x,
        offsets=np.asarray(offsets, dtype=np.int64),
        chosen=np.asarray(chosen_list, dtype=np.int64),
        returns=np.asarray(returns_list, dtype=np.float32),
        run_ids=np.asarray(run_ids_list, dtype=np.int64),
        guided_hit=np.asarray(guided_hit_list, dtype=np.float32),
        is_winner=np.asarray(is_winner_list, dtype=np.bool_),
    )
    summary = {
        "output": str(output),
        "feature_dim": FEATURE_DIM,
        "runs": run_counter,
        "winner_runs": winner_runs,
        "c7_runs": c7_runs,
        "decisions": len(chosen_list),
        "total_option_rows": int(flat_x.shape[0]),
        "skipped_lines": skipped_lines,
        "cohorts": cohorts_used,
    }
    output.with_suffix(".summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def merge_datasets(inputs: list[Path], output: Path) -> dict:
    """Merge multiple extracted .npz datasets with disjoint run_id offsets."""
    flat_parts, off_parts, ch_parts, ret_parts, rid_parts, gh_parts, win_parts = [], [], [], [], [], [], []
    opt_offset = 0
    run_offset = 0
    for path in inputs:
        d = np.load(path, allow_pickle=False)
        fx = d["flat_x"]
        offs = d["offsets"]
        rids = d["run_ids"]
        flat_parts.append(fx)
        off_parts.append(offs[:-1] + opt_offset)
        opt_offset += fx.shape[0]
        ch_parts.append(d["chosen"])
        ret_parts.append(d["returns"])
        rid_parts.append(rids + run_offset)
        run_offset += int(rids.max()) + 1 if len(rids) else 0
        gh_parts.append(d["guided_hit"])
        win_parts.append(d["is_winner"])
    off_parts.append(np.asarray([opt_offset], dtype=np.int64))
    output.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        output,
        flat_x=np.concatenate(flat_parts, axis=0),
        offsets=np.concatenate(off_parts, axis=0),
        chosen=np.concatenate(ch_parts, axis=0),
        returns=np.concatenate(ret_parts, axis=0),
        run_ids=np.concatenate(rid_parts, axis=0),
        guided_hit=np.concatenate(gh_parts, axis=0),
        is_winner=np.concatenate(win_parts, axis=0),
    )
    return {"output": str(output), "decisions": int(sum(len(c) for c in ch_parts)), "runs": int(run_offset)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    ext = sub.add_parser("extract")
    ext.add_argument("cohorts", nargs="+", type=Path)
    ext.add_argument("--output", required=True, type=Path)
    ext.add_argument("--max-runs", type=int, default=0)

    mrg = sub.add_parser("merge")
    mrg.add_argument("inputs", nargs="+", type=Path)
    mrg.add_argument("--output", required=True, type=Path)

    trn = sub.add_parser("train")
    trn.add_argument("--dataset", required=True, type=Path)
    trn.add_argument("--output-dir", required=True, type=Path)
    trn.add_argument("--epochs", type=int, default=40)
    trn.add_argument("--batch-size", type=int, default=256)
    trn.add_argument("--lr", type=float, default=1e-3)
    trn.add_argument("--hidden-dim", type=int, default=128)
    trn.add_argument("--awr-temp", type=float, default=1.0)
    trn.add_argument("--seed", type=int, default=42)
    trn.add_argument("--device", default=None)

    args = parser.parse_args(argv)
    if args.cmd == "extract":
        print(json.dumps(extract_dataset(args.cohorts, args.output, max_runs=args.max_runs), indent=2))
    elif args.cmd == "merge":
        print(json.dumps(merge_datasets(args.inputs, args.output), indent=2))
    else:
        print(json.dumps(train_awr_mlp(
            args.dataset, args.output_dir,
            epochs=args.epochs, batch_size=args.batch_size, lr=args.lr,
            hidden_dim=args.hidden_dim, awr_temp=args.awr_temp,
            seed=args.seed, device=args.device,
        ), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
