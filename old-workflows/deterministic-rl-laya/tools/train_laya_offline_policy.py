#!/usr/bin/env python3
# Path: tools/train_laya_offline_policy.py
# Purpose: Build provenance-checked Laya datasets and fit an offline AWR option scorer.

from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import math
import socket
import sys
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from training import laya_offline_policy as offline
from training.laya_guided_policy import GuidedPolicy, load_preferences

TERMINAL = {
    "completed", "failed", "timeout", "cancelled", "cancelled_before_start",
    "infrastructure_failure", "incompatible",
}
GUIDED_CATALOG = ROOT / "docs/rl/laya_ops_guidelines.json"
MATERIAL_PACKS = ("chemical-science-pack", "production-science-pack")


def _read_json(path: Path) -> dict:
    return json.loads(path.read_bytes())


def _manifest_path(path: Path) -> Path:
    return path.with_suffix(".manifest.json")


def _write_dataset(output: Path, manifest: dict, chunks: list[dict]) -> dict:
    if not chunks:
        raise ValueError("No eligible decision trajectories extracted from the supplied frozen cohorts")
    arrays = {key: np.concatenate([chunk[key] for chunk in chunks]) for key in chunks[0] if key != "lengths"}
    lengths = np.concatenate([chunk["lengths"] for chunk in chunks])
    arrays["offsets"] = np.concatenate(([0], lengths.cumsum(dtype=np.int64)))
    arrays["run_ids"] = np.repeat(np.arange(len(chunks), dtype=np.int64), [len(c["chosen"]) for c in chunks])
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("wb") as handle:
        np.savez_compressed(handle, **arrays)
    manifest["dataset_sha256"] = offline.offline_file_digest(output)
    manifest["dataset_id"] = offline.offline_json_digest(manifest)
    offline.write_offline_json(_manifest_path(output), manifest)
    return {
        "output": str(output),
        "manifest": str(_manifest_path(output)),
        "dataset_id": manifest["dataset_id"],
        "dataset_sha256": manifest["dataset_sha256"],
        "encoder_version": manifest["encoder_version"],
        "feature_dim": int(arrays["flat_x"].shape[1]),
        "runs": len(chunks),
        "decisions": len(arrays["chosen"]),
        "total_option_rows": len(arrays["flat_x"]),
        "run_dispositions": dict(Counter(row["disposition"] for row in manifest["runs"])),
    }


def _source_jobs(cohort_dirs: list[Path], source_host: str):
    """Join frozen planned and observed rows so absent outcomes remain in the denominator."""
    seen_cohorts = set()
    for root in sorted(cohort_dirs, key=lambda p: (p.name, str(p))):
        required = [root / name for name in ("freeze.json", "planned-jobs.json", "job-status.json")]
        if not all(path.is_file() for path in required):
            raise ValueError(f"{root}: freeze.json, planned-jobs.json and job-status.json are required")
        freeze, planned, status = map(_read_json, required)
        name = status.get("name") or root.name
        host = status.get("source_host") or freeze.get("source_host") or source_host
        source = (host, name)
        if source in seen_cohorts:
            raise ValueError(f"Repeated cohort identity {source}; supply one snapshot per source cohort")
        seen_cohorts.add(source)
        planned_rows = planned.get("jobs")
        observed_rows = status.get("jobs")
        if not planned_rows or not isinstance(observed_rows, list):
            raise ValueError(f"{root}: invalid frozen job tables")
        if freeze.get("planned_jobs", len(planned_rows)) != len(planned_rows):
            raise ValueError(f"{root}: frozen job count differs from the planned job table")
        pending = Counter(
            row.get("status") for row in observed_rows
            if row.get("status") not in TERMINAL or row.get("admission_reserved")
        )
        if pending:
            raise ValueError(f"{root}: cohort is not closed ({dict(pending)})")
        observed = {row["id"]: row for row in observed_rows}
        planned_ids = {row["id"] for row in planned_rows}
        if len(observed) != len(observed_rows) or len(planned_ids) != len(planned_rows) or observed.keys() - planned_ids:
            raise ValueError(f"{root}: inconsistent frozen job identities")
        cohort = {
            "source_host": host, "source_cohort": name, "engine": freeze.get("engine"),
            "freeze_sha256": offline.offline_file_digest(required[0]),
            "planned_jobs_sha256": offline.offline_file_digest(required[1]),
            "job_status_sha256": offline.offline_file_digest(required[2]),
            "planned_jobs": len(planned_rows),
        }
        arm_revisions = {arm["id"]: arm.get("revision") for arm in freeze.get("arms", [])}
        yield cohort
        for planned_row in sorted(planned_rows, key=lambda row: row["id"]):
            job_id = planned_row["id"]
            job = observed.get(job_id)
            for field in ("generation_id", "seed", "paired_seed", "bundle_sha256"):
                if job and field in job and field in planned_row and job[field] != planned_row[field]:
                    raise ValueError(f"{root}: frozen and observed {field} differ for {job_id}")
            joined = {**planned_row, **(job or {}), "frozen_bundle_sha256": planned_row.get("bundle_sha256")}
            yield root, cohort, joined, job is not None, arm_revisions


def _checkpoint_source(path: Path) -> dict:
    if not path.is_file():
        return {}
    checkpoint_bytes = path.read_bytes()
    checkpoint = json.loads(checkpoint_bytes)
    checkpoint["checkpoint_sha256"] = hashlib.sha256(checkpoint_bytes).hexdigest()
    reference = (checkpoint.get("provenance") or {}).get("creator_manifest") or {}
    if not reference:
        return checkpoint
    creator = path.parent / reference["path"]
    digest = offline.offline_file_digest(creator).removeprefix("sha256:") if creator.is_file() else None
    if digest is not None and digest != reference["sha256"]:
        raise ValueError(f"{creator}: frozen creator manifest SHA-256 mismatch")
    lineage = (_read_json(creator).get("checkpoint_lineage") or {}) if digest else {}
    while lineage:
        generation, source = lineage.get("parent_generation"), lineage.get("source_sha256")
        if generation:
            checkpoint.setdefault("ancestor_generations", []).append(generation)
        if source:
            field = "starter_substrates" if lineage.get("origin") == "C0" else "ancestor_factory_saves"
            checkpoint.setdefault(field, []).append(source.removeprefix("sha256:"))
        lineage = lineage.get("ancestry") or {}
    checkpoint["creator_manifest_verified"] = digest is not None
    return checkpoint


def _job_evidence(root: Path, cohort: dict, job: dict, observed: bool, arm_revisions: dict, checkpoints: dict):
    generation_id = job.get("generation_id")
    bundle = Path(job["bundle"]) if job.get("bundle") else None
    checkpoint = None
    if bundle is not None:
        # Frozen copies retain their own inputs; prefer nearby evidence when the original was moved.
        local_bundle = root / "inputs" / "checkpoints" / bundle.name
        checkpoint_path = (local_bundle if local_bundle.is_dir() else bundle) / "checkpoint.json"
        if checkpoint_path not in checkpoints:
            checkpoints[checkpoint_path] = _checkpoint_source(checkpoint_path)
        checkpoint = checkpoints[checkpoint_path]
        if checkpoint and checkpoint.get("generation_id") != generation_id:
            raise ValueError(f"{checkpoint_path}: generation disagrees with frozen job {job['id']}")
    checkpoint = checkpoint or {}
    frozen_digest = job.get("frozen_bundle_sha256")
    actual_digest = checkpoint.get("checkpoint_sha256")
    if frozen_digest and actual_digest and frozen_digest != actual_digest:
        raise ValueError(f"{checkpoint_path}: checkpoint SHA-256 differs from frozen job {job['id']}")
    bundle_verified = bool(frozen_digest and actual_digest == frozen_digest)
    provenance = checkpoint.get("provenance") or {}
    lineage = job.get("factory_lineage") or checkpoint.get("lineage_id")
    parent_lineage = provenance.get("source_lineage_id")
    if job.get("factory_lineage") and checkpoint.get("lineage_id") and lineage != checkpoint["lineage_id"]:
        raise ValueError(f"{root}: conflicting factory lineage for {job['id']}")
    paired_seed = job.get("paired_seed", job.get("seed"))
    row = {
        "source_host": job.get("source_host") or cohort["source_host"],
        "source_cohort": cohort["source_cohort"], "source_job": job["id"],
        "source_arm": job.get("arm"), "source_revision": arm_revisions.get(job.get("arm")),
        "generation": generation_id, "factory_lineage": lineage, "parent_factory_lineage": parent_lineage,
        "factory_origin_run": provenance.get("source_run_id") or checkpoint.get("run_id"),
        "factory_save_sha256": (checkpoint.get("world") or {}).get("sha256"),
        "ancestor_generations": checkpoint.get("ancestor_generations", []),
        "ancestor_factory_saves": checkpoint.get("ancestor_factory_saves", []),
        "starter_substrates": checkpoint.get("starter_substrates", []),
        "creator_manifest_verified": checkpoint.get("creator_manifest_verified", False),
        "bundle_sha256": frozen_digest, "bundle_verified": bundle_verified,
        "paired_seed": paired_seed, "policy_seed": job.get("seed"),
        "status": job["status"] if observed else "missing_status",
    }
    if not observed:
        row["disposition"] = "missing_status"
    elif job["status"] not in {"completed", "timeout"}:
        row["disposition"] = "ineligible_terminal_status"
    elif not bundle_verified:
        row["disposition"] = "missing_frozen_checkpoint_proof"
    elif not generation_id or not lineage or type(paired_seed) is not int:
        row["disposition"] = "missing_split_provenance"
    elif not job.get("world"):
        row["disposition"] = "missing_world"
    else:
        ra = job.get("research_acceptance") or {}
        initial = ra.get("initial") or {}
        previous = ra.get("previous") or {}
        counters = {
            name: {kind: {pack: (sample.get(kind) or {}).get(pack) for pack in MATERIAL_PACKS}
                   for kind in ("produced", "consumed")}
            for name, sample in (("initial", initial), ("terminal", previous))
        }
        row["material_pack_counts"] = counters
        if not isinstance(job.get("strict_reached"), dict) or any(
            type(value) is not int or value < 0
            for sample in counters.values() for counts in sample.values() for value in counts.values()
        ):
            row["disposition"] = "missing_terminal_outcome"
        else:
            deltas = {
                kind: {pack: counts[pack] - counters["initial"][kind][pack] for pack in MATERIAL_PACKS}
                for kind, counts in counters["terminal"].items()
            }
            if any(delta < 0 for counts in deltas.values() for delta in counts.values()):
                row["disposition"] = "nonmonotonic_terminal_counters"
                return row
            row["strict_c7"] = bool(job["strict_reached"].get("C7"))
            row["strict_c9"] = bool(job["strict_reached"].get("C9"))
            row["earned_research"] = ra.get("earned") is True
            row["science_positive"] = row["strict_c7"] or any(deltas["produced"].values())
            scoped = {**job, "research_acceptance": {**ra, "previous": {**previous, **deltas}}}
            row["trajectory_return"] = offline.trajectory_return(scoped)
    return row


def _menu_input(record: dict) -> tuple[dict, bool]:
    menu = record.get("menu")
    if isinstance(menu, dict):
        # A full recorded menu is the authoritative source for exact replay.
        complete = isinstance(menu.get("needs"), list) and isinstance(menu.get("options"), list)
        return {"needs": [], **menu}, complete
    # Both historical journals and the expanded ops journal store these fields at
    # top level. Older projections omitted needs, goal reserve and option inputs.
    options = record.get("options") or []
    scorer_fields = {"draws", "power", "slot", "next_slot"}
    complete = (isinstance(record.get("needs"), list) and "goal_reserve" in record
                and all(isinstance(option, dict) and scorer_fields <= option.keys() for option in options))
    return {"needs": record.get("needs") or [], "options": options,
            "goal_reserve": record.get("goal_reserve") or {}}, complete


def _guided_metrics(control: GuidedPolicy, state: dict, menu: dict, chosen: str) -> tuple[float, float]:
    probabilities = {row["option_id"]: row["probability"] for row in control.distribution(state, menu)}
    return float(max(probabilities, key=probabilities.get) == chosen), probabilities[chosen]


def _eligible_trajectory(path: Path, row: dict, job: dict, control: GuidedPolicy) -> dict | None:
    encoded, chosen, returns, guided_top1, guided_p, guided_exact, lengths, decision_indices = (
        [], [], [], [], [], [], [], []
    )
    skips = Counter()
    seen_indices, run_ids = set(), set()
    digest = hashlib.sha256()
    with path.open("rb") as journal:
        for line in journal:
            digest.update(line)
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except (UnicodeDecodeError, json.JSONDecodeError):
                skips["invalid_json"] += 1
                continue
            if not isinstance(record, dict) or not record.get("run_id") or type(record.get("index")) is not int:
                skips["invalid_identity"] += 1
                continue
            run_ids.add(record["run_id"])
            index = record["index"]
            if index in seen_indices:
                skips["repeated_decision_index"] += 1
                continue
            seen_indices.add(index)
            state = record.get("state")
            menu, exact = _menu_input(record)
            options = menu["options"]
            choice_id = (record.get("choice") or {}).get("option_id")
            if not isinstance(state, dict) or not isinstance(options, list) or not options or not all(
                isinstance(option, dict) for option in options
            ):
                skips["missing_state_or_options"] += 1
                continue
            ids = [o.get("option_id") for o in options]
            if len(ids) < 2:
                skips["no_choice_point"] += 1
                continue
            if not choice_id or choice_id not in ids or None in ids or len(set(ids)) != len(ids):
                skips["invalid_choice_labels"] += 1
                continue
            try:
                matrix, _ = offline.extract_menu_features(state, menu, encoder_version=offline.SCIENCE_ENCODER_VERSION)
            except (KeyError, TypeError, ValueError, OverflowError):
                skips["encoder_input_invalid"] += 1
                continue
            if matrix.shape != (len(ids), offline.FEATURE_DIMS[offline.SCIENCE_ENCODER_VERSION]) or not np.isfinite(matrix).all():
                raise ValueError(f"{path}:{index}: encoder returned invalid shape or non-finite features")
            if isinstance(state.get("guidelines"), list):
                try:
                    hit, probability = _guided_metrics(control, state, menu, choice_id)
                except (KeyError, TypeError, ValueError, OverflowError, ZeroDivisionError):
                    hit, probability = np.nan, np.nan
            else:
                hit, probability = np.nan, np.nan
            outcome = record.get("outcome") or {}
            bonus = 0.25 if outcome.get("ok") is True else 0.0
            if outcome.get("ok") is not True and outcome.get("code") in (
                "compact_mall_allocation_changed", "unchanged_failure",
            ):
                bonus = -0.35
            encoded.append(matrix)
            lengths.append(len(ids))
            chosen.append(ids.index(choice_id))
            returns.append(row["trajectory_return"] + bonus)
            guided_top1.append(hit)
            guided_p.append(probability)
            guided_exact.append(exact and math.isfinite(probability))
            decision_indices.append(index)

    row.update(
        journal_sha256="sha256:" + digest.hexdigest(),
        source_run=next(iter(run_ids)) if len(run_ids) == 1 else None,
        observed_journal_decisions=len(seen_indices),
        expected_journal_decisions=job.get("decisions"),
        decision_skips=dict(skips),
    )
    if len(run_ids) != 1 or any(skips[key] for key in ("invalid_json", "invalid_identity", "repeated_decision_index")):
        row["disposition"] = "incomplete_or_conflicting_journal"
        return None
    if (type(job.get("decisions")) is int and seen_indices != set(range(job["decisions"]))
            and job.get("exact_continuation") is not True):
        row["disposition"] = "incomplete_or_conflicting_journal"
        return None
    if not chosen:
        row["disposition"] = "no_eligible_choice_points"
        return None
    row.update(
        decisions=len(chosen), guided_replay_decisions=int(np.isfinite(guided_p).sum()),
        guided_complete_decisions=sum(guided_exact),
    )
    return {
        "flat_x": np.concatenate(encoded),
        "lengths": np.asarray(lengths, dtype=np.int64),
        "chosen": np.asarray(chosen, dtype=np.int64),
        "returns": np.asarray(returns, dtype=np.float32),
        "guided_top1": np.asarray(guided_top1, dtype=np.float32),
        "guided_p": np.asarray(guided_p, dtype=np.float32),
        "guided_exact": np.asarray(guided_exact, dtype=bool),
        "decision_indices": np.asarray(decision_indices, dtype=np.int64),
    }


def _accept_run(row: dict, chunk: dict, chunks: list[dict], seen: dict) -> None:
    identity = ("run", row["source_host"], row["source_run"])
    digest = ("journal", row["journal_sha256"])
    by_identity, by_digest = seen.get(identity), seen.get(digest)
    if by_identity is not None and by_digest is not None and by_identity is not by_digest:
        raise ValueError(f"Conflicting trajectory identities for {row['source_run']}")
    previous = by_identity or by_digest
    if previous is not None:
        for field in ("journal_sha256", "generation", "factory_lineage", "paired_seed",
                      "trajectory_return", "science_positive"):
            if previous[field] != row[field]:
                raise ValueError(f"Conflicting duplicate trajectory {row['source_run']}: {field}")
        row.update(disposition="duplicate_source_trajectory", duplicate_of=previous["run_id"])
        seen[identity] = seen[digest] = previous
    else:
        row.update(disposition="included", run_id=len(chunks))
        chunks.append(chunk)
        seen[identity] = seen[digest] = row


def extract_dataset(
    cohort_dirs: list[Path],
    output: Path,
    *,
    source_host: str | None = None,
    catalog: Path = GUIDED_CATALOG,
    beta: float = 2.0,
    epsilon: float = 0.04,
    max_runs: int = 0,
) -> dict:
    source_host = socket.gethostname() if source_host is None else source_host
    if not source_host.strip() or not math.isfinite(beta) or not math.isfinite(epsilon):
        raise ValueError("A source host and finite guided beta/epsilon are required")
    if max_runs < 0:
        raise ValueError("--max-runs must be zero (unlimited) or positive")
    preferences = load_preferences(catalog)
    version = offline.SCIENCE_ENCODER_VERSION
    control = GuidedPolicy(seed=0, preferences=preferences, beta=beta, epsilon=epsilon, encoder_version=version)
    encoder_prefix = Path(offline.__file__).read_text().split("def trajectory_return(", 1)[0]
    if len(encoder_prefix) == 0 or offline.extract_menu_features.__kwdefaults__.get("encoder_version") != version:
        raise ValueError("Science-v3 encoder is unavailable in this checkout")
    manifest = {
        "format": offline.OFFLINE_DATASET_FORMAT,
        "encoder_version": version,
        "guided_control": {
            "policy": "doc_guided_control", "encoder_version": version, "beta": beta, "epsilon": epsilon,
            "catalog_sha256": offline.offline_file_digest(catalog), "preferences": preferences,
            "implementation_sha256": offline.offline_file_digest(ROOT / "training/laya_guided_policy.py"),
            "legacy_inputs": "serialized projected menu and observation; needs/draws/goal reserve may be missing",
        },
        "extractor_sha256": offline.offline_file_digest(Path(__file__)),
        "encoder_sha256": "sha256:" + hashlib.sha256(encoder_prefix.encode()).hexdigest(),
        "research_projection_sha256": "sha256:" + hashlib.sha256(
            inspect.getsource(offline.research_decision_features).encode()
        ).hexdigest(),
        "research_module_sha256": offline.offline_file_digest(ROOT / "training/laya_research.py"),
        "outcome_label": "strict C7 or positive blue/purple production delta over recorded trajectory",
        "max_runs": max_runs,
        "cohorts": [],
        "runs": [],
    }
    chunks, seen, checkpoints = [], {}, {}
    for entry in _source_jobs(cohort_dirs, source_host):
        if isinstance(entry, dict):
            manifest["cohorts"].append(entry)
            continue
        root, cohort, job, observed, arm_revisions = entry
        row = _job_evidence(root, cohort, job, observed, arm_revisions, checkpoints)
        manifest["runs"].append(row)
        if "disposition" in row:
            continue
        world = Path(job["world"])
        # Resolve the frozen arm's copy on this host when a dataset was relocated.
        if "arms" in world.parts:
            rel = Path(*world.parts[world.parts.index("arms"):])
            local_world = root / rel
            if local_world.is_dir():
                world = local_world
        journal = world / "evidence" / "decision-states.jsonl"
        if world.is_relative_to(root):
            row["journal"] = str(journal.relative_to(root))
        if not journal.is_file():
            row["disposition"] = "missing_journal"
            continue
        if max_runs and len(chunks) >= max_runs:
            row["disposition"] = "bounded_run_limit"
            continue
        chunk = _eligible_trajectory(journal, row, job, control)
        if chunk is not None:
            _accept_run(row, chunk, chunks, seen)
            if len(chunks) and len(chunks) % 20 == 0 and row["disposition"] == "included":
                print(f"Encoded {len(chunks)} trajectories through {row['source_cohort']}", file=sys.stderr, flush=True)
    return _write_dataset(output, manifest, chunks)


def merge_datasets(inputs: list[Path], output: Path) -> dict:
    """Combine versioned datasets, reindexing and deduplicating source trajectories."""
    merged = None
    chunks, seen, known_cohorts, known_jobs = [], {}, {}, set()
    sources = [offline.load_offline_dataset(path) for path in inputs]
    for data, manifest in sorted(sources, key=lambda source: source[1]["dataset_id"]):
        if merged is None:
            merged = {key: manifest[key] for key in (
                "format", "encoder_version", "guided_control", "extractor_sha256", "encoder_sha256",
                "research_projection_sha256", "research_module_sha256", "outcome_label",
            )}
            merged.update(cohorts=[], runs=[], source_datasets=[])
        elif any(merged[key] != manifest[key] for key in (
            "encoder_version", "guided_control", "extractor_sha256", "encoder_sha256",
            "research_projection_sha256", "research_module_sha256", "outcome_label",
        )):
            raise ValueError("Merge requires matching encoders, extractors and guided controls")
        if manifest["dataset_id"] not in merged["source_datasets"]:
            merged["source_datasets"].append(manifest["dataset_id"])
        for cohort in manifest["cohorts"]:
            identity = (cohort["source_host"], cohort["source_cohort"])
            if identity in known_cohorts and known_cohorts[identity] != cohort:
                raise ValueError(f"Conflicting cohort snapshots for {identity}")
            if identity not in known_cohorts:
                known_cohorts[identity] = cohort
                merged["cohorts"].append(cohort)
        slices = offline.offline_run_slices(data["run_ids"])
        for source in manifest["runs"]:
            row = dict(source)
            identity = (row["source_host"], row["source_cohort"], row["source_job"])
            if identity in known_jobs:
                continue
            known_jobs.add(identity)
            merged["runs"].append(row)
            if row["disposition"] != "included":
                row.pop("duplicate_of", None)
                continue
            decisions = slices[row.pop("run_id")]
            opts = slice(data["offsets"][decisions.start], data["offsets"][decisions.stop])
            chunk = {key: value[decisions] for key, value in data.items()
                     if key not in ("offsets", "flat_x", "run_ids")}
            chunk.update(flat_x=data["flat_x"][opts], lengths=np.diff(data["offsets"])[decisions])
            _accept_run(row, chunk, chunks, seen)
    return _write_dataset(output, merged, chunks)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    ext = sub.add_parser("extract")
    ext.add_argument("cohorts", nargs="+", type=Path)
    ext.add_argument("--output", required=True, type=Path)
    ext.add_argument("--source-host", help="Original data host. Defaults to this host for local cohorts.")
    ext.add_argument("--max-runs", type=int, default=0)
    ext.add_argument("--catalog", type=Path, default=GUIDED_CATALOG)
    ext.add_argument("--beta", type=float, default=2.0)
    ext.add_argument("--epsilon", type=float, default=0.04)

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
    trn.add_argument("--split-seed", type=int, default=42)
    trn.add_argument("--device", default=None)
    trn.add_argument("--cpu-threads", type=int, default=2)

    args = parser.parse_args(argv)
    if args.cmd == "extract":
        report = extract_dataset(args.cohorts, args.output, source_host=args.source_host,
                                 catalog=args.catalog, beta=args.beta, epsilon=args.epsilon, max_runs=args.max_runs)
    elif args.cmd == "merge":
        report = merge_datasets(args.inputs, args.output)
    else:
        report = offline.train_awr_mlp(
            args.dataset, args.output_dir, epochs=args.epochs, batch_size=args.batch_size, lr=args.lr,
            hidden_dim=args.hidden_dim, awr_temp=args.awr_temp, seed=args.seed, split_seed=args.split_seed,
            device=args.device, cpu_threads=args.cpu_threads,
        )
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
