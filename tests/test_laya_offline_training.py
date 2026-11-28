# Path: tests/test_laya_offline_training.py
# Purpose: Exercise provenance, independent group assignment, and matched offline policy replay.

import json
import hashlib
from pathlib import Path

import numpy as np
import pytest

from tools.train_laya_offline_policy import extract_dataset, merge_datasets
from training.laya_guided_policy import GuidedPolicy, load_preferences
from training.laya_offline_policy import (
    SCIENCE_ENCODER_VERSION,
    LearnedOptionPolicy,
    extract_menu_features,
    load_offline_dataset,
    offline_split,
    train_awr_mlp,
)

pytestmark = pytest.mark.training


def _write(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload))


def _cohort(tmp_path, name, runs, *, projected=False, catalog_rule="prefer-test"):
    root = tmp_path / name
    jobs, menus = [], {}
    packs = {"chemical-science-pack": 0, "production-science-pack": 0}
    sample = {"produced": packs, "consumed": packs}
    for job_id, run_id, lineage, generation, seed, shortage, n in runs:
        bundle = root / "inputs" / "checkpoints" / generation
        world = root / "worlds" / job_id
        _write(bundle / "checkpoint.json", {"generation_id": generation, "lineage_id": lineage})
        digest = hashlib.sha256((bundle / "checkpoint.json").read_bytes()).hexdigest()
        job = {"id": job_id, "status": "completed", "generation_id": generation, "seed": seed, "bundle": str(bundle),
               "bundle_sha256": digest,
               "world": str(world), "decisions": n, "strict_reached": {"C6": 10},
               "research_acceptance": {"initial": sample, "previous": sample}}
        jobs.append(job)
        if n == 0:
            continue
        options = [
            {"option_id": "a", "family": "produce", "need_id": "stock:iron-plate", "product": "iron-plate",
             "features": {"shortage": shortage}, "draws": None, "power": None, "slot": None, "next_slot": None},
            {"option_id": "b", "family": "wait", "need_id": "wait",
             "draws": None, "power": None, "slot": None, "next_slot": None},
        ]
        needs = [{"need_id": "stock:iron-plate", "condition": "test"}]
        state = {"observation_digest": {}, "guidelines": [{"rule_id": catalog_rule}]}
        menu = {"needs": needs, "options": options, "goal_reserve": {}}
        menus[job_id] = (state, menu)
        journal = world / "evidence" / "decision-states.jsonl"
        journal.parent.mkdir(parents=True)
        records = [
            {"run_id": run_id, "index": index, "state": state, "options": options,
             "choice": {"option_id": "b", "probability": 0.99},
             "distribution": [{"option_id": "b", "probability": 0.99}, {"option_id": "a", "probability": 0.01}],
             **({} if projected else {"needs": needs, "goal_reserve": {}})}
            for index in range(n)
        ]
        journal.write_text("".join(json.dumps(record) + "\n" for record in records))
    _write(root / "freeze.json", {"engine": "test"})
    _write(root / "planned-jobs.json", {"jobs": [
        {"id": job["id"], "status": "queued", "bundle_sha256": job["bundle_sha256"]} for job in jobs
    ]})
    _write(root / "job-status.json", {"jobs": jobs, "name": name})
    return root, menus


@pytest.fixture
def frozen_sources(tmp_path):
    catalog = tmp_path / "catalog.json"
    _write(catalog, {"rules": [{"rule_id": "prefer-test", "prefer": [{"when": {"family": "produce"}, "weight": 3}]}]})
    train = [
        ("a1", "run-a1", "line-a", "gen-a1", 1, 2, 12),
        ("a2", "run-a2", "line-a", "gen-a2", 2, 3, 12),
        ("b1", "run-b1", "line-b", "gen-b1", 2, 4, 12),
        ("miss", "run-missing", "line-a", "gen-a1", 5, 0, 0),
    ]
    root, menus = _cohort(tmp_path, "a", train)
    duplicate, _ = _cohort(tmp_path, "a2", [train[0]])
    selected, _ = _cohort(tmp_path, "b", [("c1", "run-c1", "line-c", "gen-c1", 6, 80, 3)])
    final, _ = _cohort(tmp_path, "c", [
        ("d1", "run-d1", "line-d", "gen-d1", 7, 100, 4),
        ("d2", "run-d2", "line-d", "gen-d1", 8, 101, 2),
    ], projected=True)
    return catalog, [root, duplicate, selected, final], menus


def test_dataset_reproducible_and_control_recomputed(tmp_path, frozen_sources):
    catalog, sources, menus = frozen_sources
    first = tmp_path / "first.npz"
    second = tmp_path / "second.npz"
    a = extract_dataset(sources, first, source_host="miniship", catalog=catalog)
    b = extract_dataset(list(reversed(sources)), second, source_host="miniship", catalog=catalog)
    assert a["dataset_id"] == b["dataset_id"]
    assert a["dataset_sha256"] == b["dataset_sha256"]
    assert a["run_dispositions"] == {"included": 6, "missing_journal": 1, "duplicate_source_trajectory": 1}

    data, manifest = load_offline_dataset(first)
    assert manifest["encoder_version"] == SCIENCE_ENCODER_VERSION
    assert manifest["guided_control"]["encoder_version"] == SCIENCE_ENCODER_VERSION
    guided = GuidedPolicy(seed=0, preferences=load_preferences(catalog), beta=2.0, epsilon=0.04,
                          encoder_version=SCIENCE_ENCODER_VERSION)
    expectation = guided.distribution(*menus["a1"])[1]["probability"]
    assert data["guided_p"][0] == pytest.approx(expectation)
    assert data["guided_top1"][0] == 0
    assert data["guided_exact"].sum() == 39
    included = {r["source_run"]: r for r in manifest["runs"] if r["disposition"] == "included"}
    source = included["run-b1"]
    assert source["source_host"] == "miniship"
    assert source["source_job"] == "b1"
    assert source["factory_lineage"] == "line-b"
    assert source["bundle_verified"]
    assert source["journal_sha256"].startswith("sha256:")

    split = offline_split(manifest, 42)
    connected = next(g for g in split["groups"] if len(g["run_ids"]) == 3)
    assert connected["factory_lineages"] == ["line-a", "line-b"]
    assert connected["paired_seeds"] == [1, 2]
    assert connected["split"] == "train"
    only_two = dict(manifest, runs=[r for r in manifest["runs"] if r["factory_lineage"] != "line-d"])
    with pytest.raises(ValueError, match="Need at least 3 independent.*found 2"):
        offline_split(only_two, 42)

    merged = merge_datasets([first, second], tmp_path / "merged.npz")
    assert merged["run_dispositions"] == a["run_dispositions"]
    limited = extract_dataset(sources, tmp_path / "limited.npz", catalog=catalog, max_runs=1)
    assert limited["run_dispositions"] == {"included": 1, "bounded_run_limit": 6, "missing_journal": 1}

    renamed_descendant = [dict(r) for r in manifest["runs"]]
    next(r for r in renamed_descendant if r["source_job"] == "c1")["ancestor_generations"] = ["gen-a1"]
    with pytest.raises(ValueError, match="Need at least 3 independent.*found 2"):
        offline_split(dict(manifest, runs=renamed_descendant), 42)


def test_bundle_lineage_is_authenticated_against_frozen_plan(tmp_path, frozen_sources):
    catalog, (source, *_), _ = frozen_sources
    status_path = source / "job-status.json"
    status = json.loads(status_path.read_bytes())
    status["jobs"][0]["bundle_sha256"] = "0" * 64
    _write(status_path, status)
    with pytest.raises(ValueError, match="frozen and observed bundle_sha256 differ"):
        extract_dataset([source], tmp_path / "bad.npz", catalog=catalog)
    plan_path = source / "planned-jobs.json"
    plan = json.loads(plan_path.read_bytes())
    plan["jobs"][0]["bundle_sha256"] = "0" * 64
    _write(plan_path, plan)
    with pytest.raises(ValueError, match="checkpoint SHA-256 differs from frozen job"):
        extract_dataset([source], tmp_path / "bad.npz", catalog=catalog)


def test_train_normalizes_only_fit_groups_and_exports_numpy_policy(tmp_path, frozen_sources):
    pytest.importorskip("torch")
    catalog, sources, menus = frozen_sources
    path = tmp_path / "dataset.npz"
    extract_dataset(sources, path, source_host="miniship", catalog=catalog)
    out = tmp_path / "fit"
    options = {"epochs": 2, "hidden_dim": 8, "batch_size": 8, "device": "cpu", "cpu_threads": 1}
    report = train_awr_mlp(path, out, **options)
    repeated = train_awr_mlp(path, tmp_path / "repeated", **options)
    assert Path(report["model_path"]).read_bytes() == Path(repeated["model_path"]).read_bytes()
    data, _ = load_offline_dataset(path)
    model_path = Path(report["model_path"])
    payload = json.loads(model_path.read_bytes())
    np.testing.assert_allclose(payload["feature_mean"], data["flat_x"][:72].mean(axis=0), atol=1e-6)
    weights = np.asarray(payload["weights"]["fc1.weight"])
    assert (weights[:, payload["inactive_feature_indices"]] == 0).all()
    assert payload["split_id"] == report["split_id"]
    assert payload["encoder_version"] == SCIENCE_ENCODER_VERSION
    holdout = report["splits"]["holdout"]
    assert holdout["behavior_agreement"]["all"]["decisions"] == 3
    assert holdout["matched_guided_replay"]["complete_inputs"]["doc_guided_control"]["decisions"] == 3
    assert report["splits"]["selection"]["matched_guided_replay"]["projected_historical_inputs"]["learned"]["decisions"] == 6

    scorer = LearnedOptionPolicy(model_path, beta=2.0, epsilon=0.04)
    matrix, _ = extract_menu_features(*menus["a1"])
    scores = scorer.score_matrix(matrix)
    matrix[:, payload["inactive_feature_indices"]] += 17
    np.testing.assert_array_equal(scores, scorer.score_matrix(matrix))
    selection_state, selection_menu = _cohort(
        tmp_path, "verify-holdout", [("c1", "run-c1", "line-c", "gen-c1", 6, 80, 3)],
    )[1]["c1"]
    p_chosen = scorer.distribution(selection_state, selection_menu)[1]["probability"]
    assert holdout["behavior_agreement"]["all"]["chosen_nll"] == pytest.approx(-np.log(p_chosen), abs=1e-6)
