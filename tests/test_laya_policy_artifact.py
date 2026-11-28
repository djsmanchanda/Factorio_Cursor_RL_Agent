# Path: tests/test_laya_policy_artifact.py | Purpose: Verify inference bytes across cohort freeze, runner startup and exact recovery.
from contextlib import nullcontext
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

from tests.test_laya_ops_checkpoint import Session, World, _capture_fixture
from tests.test_laya_regression_scheduler import frozen_suite
from tools import laya_regression_scheduler as scheduler, run_laya_clean, run_laya_mixed
from tools.checkpoint_catalog import atomic_json
from training import laya_offline_policy, laya_ops_checkpoint as checkpoint
from training.laya_clean_runner import Settings
from training.laya_guided_policy import GuidedPolicy, LEGACY_ENCODER_VERSION, SCIENCE_ENCODER_VERSION
from training.laya_ops_runner import run as run_ops
from training.laya_policy_artifact import variant_policy

pytestmark = pytest.mark.ops


def model_payload():
    dim = laya_offline_policy.FEATURE_DIMS[SCIENCE_ENCODER_VERSION]
    return {
        "format_version": laya_offline_policy.MODEL_FORMAT_VERSION,
        "model_id": "tiny",
        "model_hash": "sha256:" + "a" * 64,
        "encoder_version": SCIENCE_ENCODER_VERSION,
        "feature_dim": dim,
        "feature_mean": [0.0] * dim,
        "feature_std": [1.0] * dim,
        "weights": {
            "fc1.weight": [[0.0] * dim, [1.0] * dim], "fc1.bias": [0.0, 0.0],
            "ln1.weight": [1.0, 1.0], "ln1.bias": [0.0, 0.0],
            "fc2.weight": [[0.0, 0.0], [0.0, 0.0]], "fc2.bias": [0.0, 0.0],
            "ln2.weight": [1.0, 1.0], "ln2.bias": [0.0, 0.0],
            "head.weight": [[1.0, 0.0]], "head.bias": [0.0],
        },
    }


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def variant(path, digest):
    return {"version": "1.0.0", "variant_id": "pinned", "policy": {
        "model_path": str(path), "model_sha256": digest, "epsilon": 0.04, "beta": 2.0,
    }}


def tweak_normalization(data):
    payload = json.loads(data)
    payload["feature_mean"][0] = 5.0
    return json.dumps(payload).encode()


@pytest.mark.parametrize(("design", "difference"), [
    ("mixed", None),
    ("mixed", "model SHA-256"),
    ("mixed", "policy"),
    ("mixed", "catalog"),
    ("mixed", "variant settings"),
    ("mixed", "runner"),
    ("mixed", "interface"),
    ("mixed", "game speed"),
    ("mixed", "host runtime"),
    ("mixed", "mission"),
    ("mixed", "manipulation check"),
    ("ordinary", "model SHA-256"),
])
def test_same_revision_calibration_compares_selected_controls(tmp_path, monkeypatch, design, difference):
    from tools import laya_mixed_design

    def build_jobs(origins, *, arms, policy_seeds, **kwargs):
        return {"jobs": [
            {"id": f"pair-{seed}-{arm}", "pair_id": seed, "seed": seed, "arm": arm, "origin": "C0",
             "checkpoint": "C0", "source": origins["C0"], "strict_target": None, "status": "queued"}
            for seed in policy_seeds for arm in arms
        ]}

    monkeypatch.setattr(laya_mixed_design, "build_jobs", build_jobs)
    monkeypatch.setattr(scheduler, "frozen_capability", lambda *_: {
        "objective_modes": ["measurement_only", "research_completion"], "actions": "deterministic",
        "operation_families": ["research_select", "research_labs", "scale_production"],
    })
    first_model, second_model = (tmp_path / name for name in ("first.json", "second.json"))
    first_data = json.dumps(model_payload()).encode()
    second_data = tweak_normalization(first_data) if difference == "model SHA-256" else first_data
    first_model.write_bytes(first_data)
    second_model.write_bytes(second_data)
    first_variant = variant(first_model, sha256(first_data))
    second_variant = {**variant(second_model, sha256(second_data)), "variant_id": "replicate",
                      "description": "Same choices under a distinct label.", "runtime": {"speed": 2}}
    reference = {"revision": "HEAD", "variant": "second-variant.json", "runtime": {"nice": 0}}
    updates = {"arms": {"candidate": {"revision": "HEAD", "variant": "first-variant.json"},
                        "reference": reference}}
    if design == "mixed":
        updates.update(design="mixed-start-v1", objective_mode="measurement_only", seeds=list(range(60)),
                       origins={"C0": {"generation_id": "source"}}, factorio_version="2.1.24")
    if difference == "policy":
        second_variant["policy"]["epsilon"] = 0.2
    elif difference == "catalog":
        first_variant["catalog"] = second_variant["catalog"] = "catalog.json"
        second_variant["catalog_patch"] = {"mission.example": {"prefer": []}}
    elif difference == "variant settings":
        second_variant["settings"] = {"ops_ac_loan_unlocks_slots": True}
    elif difference == "runner":
        reference["runner"] = "tools/run_laya_mixed.py"
    elif difference == "interface":
        updates["reference_interface"] = True
        monkeypatch.setitem(sys.modules, "tools.laya_reference_interface",
                            SimpleNamespace(install=lambda repo, code: {"sha256": code.parent.name}))
    elif difference == "game speed":
        second_variant["runtime"]["speed"] = 3
    elif difference == "host runtime":
        reference["runtime"]["python_nice"] = 3
    elif difference == "mission":
        reference.update(objective_mode="research_completion", research_target="mining-productivity-4")
    elif difference == "manipulation check":
        reference["manipulation_check"] = {"exposure": {"form": "network_stock", "item": "iron-plate"}}
    files = {"first-variant.json": json.dumps(first_variant), "second-variant.json": json.dumps(second_variant),
             "catalog.json": '{"rules":[{"rule_id":"mission.example"}]}',
             "tools/run_laya_clean.py": "parser.add_argument('--frozen-model')\n",
             "tools/run_laya_mixed.py": "parser.add_argument('--frozen-model')\n"}
    if design == "mixed" and difference:
        with pytest.raises(ValueError, match=f"A/A calibration.*differences in {difference}"):
            frozen_suite(tmp_path, spec_updates=updates, files=files)
        root = tmp_path / "registry/regression-test"
        assert {job["status"] for job in scheduler.read(root / "job-status.json")["jobs"]} == {"incompatible"}
        state = "incompatible"
    else:
        root, _ = frozen_suite(tmp_path, spec_updates=updates, files=files)
        state = "ready"
    freeze = scheduler.read(root / "freeze.json")
    assert freeze["state"] == state
    assert len({arm["revision"] for arm in freeze["arms"]}) == 1
    assert len({arm["code_sha256"] for arm in freeze["arms"]}) == 1
    assert [arm["inference_artifact"]["sha256"] for arm in freeze["arms"]] == [
        sha256(first_data), sha256(second_data),
    ]


@pytest.mark.parametrize("source_type", ["external", "repo-relative", "tracked"])
def test_enqueue_freezes_model_and_dispatch_uses_copy(tmp_path, monkeypatch, source_type):
    model = json.dumps(model_payload())
    digest = sha256(model.encode())
    if source_type == "external":
        source = tmp_path / "external.json"
        source.write_text(model)
        declared_path, tracked_files = source, {}
    else:
        declared_path = Path("data/model.json") if source_type == "repo-relative" else Path("models/model.json")
        source = tmp_path / "repo" / declared_path
        tracked_files = {str(declared_path): model}
    root, registry = frozen_suite(tmp_path, spec_updates={"arms": {
        "candidate": {"revision": "HEAD", "variant": "variant.json"}, "reference": {"revision": "HEAD"},
    }}, files={**tracked_files, "variant.json": json.dumps(variant(declared_path, digest)),
               "tools/run_laya_clean.py": "parser.add_argument('--frozen-model')\n"})
    freeze = scheduler.read(root / "freeze.json")
    candidate, reference = freeze["arms"]
    assert "inference_artifact" not in reference
    assert candidate["inference_artifact"]["sha256"] == digest
    frozen_model = root / candidate["inference_artifact"]["path"]
    assert frozen_model.read_bytes() == model.encode()
    source.rename(source.with_suffix(".moved"))
    atomic_json(registry / "predecessor/job-status.json", {"jobs": [{"status": "completed"}]})
    monkeypatch.setattr(scheduler, "may_admit", lambda *a, **kw: True)
    monkeypatch.setattr(scheduler, "ports_free", lambda *a: True)
    monkeypatch.setattr(scheduler, "verify_engine", lambda *a: None)
    monkeypatch.setattr(scheduler, "scoped_stop", lambda *a: None)
    calls = []

    def execute(argv, **kwargs):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0)

    scheduler.run_one(root, executor=execute)
    run = calls[1]
    assert run[2] == "run"
    assert Path(run[run.index("--frozen-model") + 1]) == frozen_model
    assert Path(run[run.index("--variant") + 1]) == root / "arms/candidate/code/variant.json"
    assert scheduler.read(root / "job-status.json")["jobs"][0]["status"] == "completed"

    code = root / "arms/candidate/code"
    assert scheduler._frozen_model_args(root, code, {}, {"id": "candidate"}, "variant.json") == []
    with pytest.raises(ValueError, match="pin version is missing"):
        scheduler._frozen_model_args(root, code, {}, candidate, "variant.json")
    with pytest.raises(ValueError, match="binding differs"):
        scheduler._frozen_model_args(root, code, freeze, {"id": "candidate"}, "variant.json")
    frozen_model.write_bytes(tweak_normalization(model.encode()))
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        scheduler._frozen_model_args(root, code, freeze, candidate, "variant.json")


@pytest.mark.parametrize("problem", ["unpinned", "wrong_digest", "missing"])
def test_enqueue_rejects_a_learned_variant_without_verifiable_bytes(tmp_path, problem):
    model = tmp_path / "policy_model.json"
    data = json.dumps(model_payload()).encode()
    if problem != "missing":
        model.write_bytes(data)
    selected = variant(model, sha256(data) if problem != "wrong_digest" else "a" * 64)
    if problem == "unpinned":
        del selected["policy"]["model_sha256"]
    with pytest.raises(ValueError, match={"unpinned": "model_sha256", "wrong_digest": "SHA-256 mismatch",
                                         "missing": "artifact unavailable"}[problem]):
        frozen_suite(tmp_path, spec_updates={"arms": {
            "candidate": {"revision": "HEAD", "variant": "variant.json"}, "reference": {"revision": "HEAD"},
        }}, files={"variant.json": json.dumps(selected),
                   "tools/run_laya_clean.py": "parser.add_argument('--frozen-model')\n"})
    assert scheduler.read(tmp_path / "registry/regression-test/freeze.json")["state"] == "incompatible"


def fake_live_runner(monkeypatch, runner, root):
    root.mkdir()
    atomic_json(root / "manifest.json", {"game_port": 12345})
    monkeypatch.setattr(runner, "owned_root", lambda path: path)
    monkeypatch.setattr(runner, "RUN_INDEX", root / "run-index.jsonl")
    monkeypatch.setattr(runner, "record_laya_run", lambda _: {"outcome": "test", "highest_milestone": "C0"})
    monkeypatch.setattr(runner, "file_hash", lambda _: "save")
    monkeypatch.setattr(runner, "runner_pid_record", lambda _: nullcontext())
    monkeypatch.setattr(runner, "LiveWorld", lambda *_: SimpleNamespace(go_live=lambda: None, close=lambda: None))


@pytest.mark.parametrize("runner", [run_laya_clean, run_laya_mixed])
def test_cli_checks_full_bytes_before_live_start_and_parses_the_same_bytes(tmp_path, monkeypatch, capsys, runner):
    root = tmp_path / "world"
    fake_live_runner(monkeypatch, runner, root)
    original = tmp_path / "moved-model.json"
    frozen_model = tmp_path / "frozen-model.json"
    data = json.dumps(model_payload()).encode()
    digest = sha256(data)
    selected = tmp_path / "variant.json"
    atomic_json(selected, variant(original, digest))
    cli = ["run", "--root", str(root), "--no-helper", "--variant", str(selected)]
    with pytest.raises(SystemExit, match="2"):
        runner.main(cli)
    assert "artifact unavailable" in capsys.readouterr().err
    cli += ["--frozen-model", str(frozen_model)]
    encoder_only = json.dumps({**model_payload(), "encoder_version": LEGACY_ENCODER_VERSION}).encode()
    for tampered in (tweak_normalization(data), encoder_only):
        frozen_model.write_bytes(tampered)
        with pytest.raises(SystemExit, match="2"):
            runner.main(cli)
        assert "artifact SHA-256 mismatch" in capsys.readouterr().err
    assert not (root / "evidence").exists()

    frozen_model.write_bytes(data)
    original_read = Path.read_bytes

    def read_then_change(path):
        loaded = original_read(path)
        if path == frozen_model:
            path.write_bytes(tweak_normalization(loaded))
        return loaded

    monkeypatch.setattr(Path, "read_bytes", read_then_change)
    seen = []

    def run(adapter, policy, **kwargs):
        seen.append(policy)
        return {"stop": "test"}

    monkeypatch.setattr(runner, "run", run)
    assert runner.main(cli) == 0
    assert seen[0].model_ref["model_hash"] == "sha256:" + digest
    assert seen[0].encoder_version == SCIENCE_ENCODER_VERSION
    assert seen[0]._mean[0] == 0.0
    assert original_read(frozen_model) != data
    assert json.loads((root / "run-index.jsonl").read_text())["model_sha256"] == digest


def test_exact_learned_checkpoint_binds_artifact_and_cli_restores_with_original_missing(tmp_path, monkeypatch):
    adapter, session, state = _capture_fixture(tmp_path, monkeypatch)
    data = json.dumps(model_payload()).encode()
    digest = sha256(data)
    original = tmp_path / "original.json"
    original.write_bytes(data)
    options = variant(original, digest)["policy"]
    policy = variant_policy(tmp_path, "", options, 7, selection="guided")
    policy.rng.random()
    settings = Settings(max_game_ticks=1000, max_wall_seconds=200)
    state.update(settings=asdict(settings), seed=7, decision_limit=5)
    monkeypatch.setattr(checkpoint, "catalog_hashes", lambda _: {})
    original.unlink()
    bundle = tmp_path / "data/bundle"
    meta = checkpoint.capture(adapter, policy, session, bundle, state)
    assert meta["files"][checkpoint.CHECKPOINT_MODEL] == digest
    assert (bundle / checkpoint.CHECKPOINT_MODEL).read_bytes() == data

    selection = tmp_path / "variant.json"
    atomic_json(selection, variant(original, digest))
    root = tmp_path / "restored"
    fake_live_runner(monkeypatch, run_laya_clean, root)
    monkeypatch.setattr(checkpoint, "verify_restored", lambda *_: None)
    import training.laya_ops_runner

    expected_next_draw = policy.rng.random()

    def run(adapter, recovered, **kwargs):
        recovery = kwargs["recovery"]
        assert checkpoint.policy_config(recovered) == recovery["policy"]
        recovered.rng.setstate(recovery["rng"])
        assert recovered.rng.random() == expected_next_draw
        assert recovered.model_ref == policy.model_ref
        return {"stop": "test"}

    monkeypatch.setattr(training.laya_ops_runner, "run", run)
    cli = ["run", "--root", str(root), "--no-helper", "--actions", "deterministic",
           "--ops-resume-bundle", str(bundle)]
    assert run_laya_clean.main(cli) == 0
    cli += ["--variant", str(selection)]
    assert run_laya_clean.main(cli) == 0
    atomic_json(selection, variant(original, "b" * 64))
    with pytest.raises(SystemExit, match="2"):
        run_laya_clean.main(cli)
    (bundle / checkpoint.CHECKPOINT_MODEL).write_bytes(tweak_normalization(data))
    with pytest.raises(ValueError, match="checkpoint hash"):
        checkpoint.load_bundle(bundle)
    (bundle / checkpoint.CHECKPOINT_MODEL).unlink()
    with pytest.raises(ValueError, match="checkpoint hash"):
        checkpoint.load_bundle(bundle)


def test_legacy_checkpoint_loads_and_unverifiable_learned_exact_checkpoint_refuses(tmp_path, monkeypatch):
    adapter, session, state = _capture_fixture(tmp_path, monkeypatch)
    bundle = tmp_path / "data/bundle"
    meta = checkpoint.capture(adapter, GuidedPolicy(7), session, bundle, state)
    _, controller = checkpoint.load_bundle(bundle)
    legacy = checkpoint.recovered_policy(bundle, controller["policy"], 9, selection="guided")
    assert controller["policy"] == checkpoint.policy_config(legacy)
    assert "encoder_version" not in controller["policy"]

    controller["policy"]["class"] = "LearnedOptionPolicy"
    data = json.dumps(checkpoint.encode(controller)).encode()
    (bundle / "controller.json").write_bytes(data)
    meta["files"]["controller.json"] = sha256(data)
    atomic_json(bundle / "checkpoint.json", meta)
    with pytest.raises(ValueError, match="pinned learned inference artifact"):
        checkpoint.load_bundle(bundle)


def test_exact_science_guided_restart_keeps_encoder_rng_and_decisions(tmp_path, monkeypatch):
    captures = []

    def capture(adapter, policy, session, destination, controller):
        stored = {**controller, "rng": policy.rng.getstate(), "session": {"episode_id": "logical"},
                  "policy": checkpoint.policy_config(policy)}
        captures.append(checkpoint.decode(json.loads(json.dumps(checkpoint.encode(stored)))))
        return {"tick": adapter.tick, "capture_seconds": 0}

    monkeypatch.setattr(checkpoint, "capture", capture)
    monkeypatch.setattr(checkpoint, "restore_session", lambda *_: None)
    settings = Settings(max_game_ticks=540000, max_wall_seconds=6000)
    arguments = {"decisions": 8, "measure_ticks": 600, "seed": 3, "run_id": "logical-run", "settings": settings}
    full_journal = tmp_path / "full.jsonl"
    resumed_journal = tmp_path / "resumed.jsonl"
    guided = variant_policy(run_laya_clean.ROOT, settings.catalog, {"encoder_version": SCIENCE_ENCODER_VERSION}, 3,
                            selection="guided")
    run_ops(World(), guided, session=Session(), journal=full_journal,
            checkpoint_dir=tmp_path / "bundles", checkpoint_ticks=300, **arguments)
    recovered = next(state for state in captures if state["summary"]["decisions"] >= 2)
    assert recovered["policy"]["encoder_version"] == SCIENCE_ENCODER_VERSION
    policy = checkpoint.recovered_policy(tmp_path, recovered["policy"], 99, selection="guided")
    assert policy.encoder_version == SCIENCE_ENCODER_VERSION
    run_ops(World(recovered["checkpoint_tick"]), policy, session=Session(),
            journal=resumed_journal, recovery=recovered, **arguments)

    def decisions(path):
        return [row["choice"] for line in path.read_text().splitlines() if (row := json.loads(line))["event"] == "decision"]

    assert decisions(resumed_journal) == decisions(full_journal)[recovered["summary"]["decisions"]:]
