# Path: training/laya_ops_checkpoint.py | Purpose: Capture and restore coherent disposable ops generations with cumulative budgets and explicit state ownership.
from __future__ import annotations
import dataclasses
import importlib
import hashlib
import json
import math
import os
import shutil
import subprocess
import time
import uuid
from jsonschema import Draft7Validator
from pathlib import Path
from orchestrator import live_base
from orchestrator.checkpoint_evidence import new_evidence_state, validate_evidence_state
from orchestrator.checkpoint_milestones import PredicateStatus
from training.laya_guided_policy import LEGACY_ENCODER_VERSION
from training.laya_policy_artifact import PolicyArtifact, model_pin, read_artifact
from training.laya_mission_contract import validate_run_budget
from training.laya_saved_world import ROOT, file_hash, owned_root, verify_instance

VERSION = "laya-ops-checkpoint-v1"
VALIDATOR = Draft7Validator(json.loads((ROOT / "schemas/laya_ops_checkpoint.schema.json").read_text()))
LEARNED_POLICY_CLASS = "LearnedOptionPolicy"
CHECKPOINT_MODEL = "policy_model.json"
# Persistent decisions/configuration must survive; read-only resource surveys can be re-observed.
RUNTIME = {
    "orchestrator.autonomous_builder": (
        "_STAGE_DELIVERY_PROVIDERS", "_STAGE_DELIVERY_ATTEMPTS", "_REFINERY_SITE_RESERVATIONS", "_TRANSFERABLE_WAITS",
        "_BLOCKING_MALL_ITEMS", "_DRAIN_WATCH_LAST_TRANSFERABLE", "_DRAIN_WATCH_PREVIOUS_TRANSFERABLE",
        "UNBACKED_DRAWS", "MANAGED_INTERMEDIATE_SOURCES", "_BOOTSTRAP_SHARED_PROVIDER_ITEMS",
        "_MALL_REFRESH_SIGNATURES", "_MALL_PROVIDER_CAPACITY_FLOORS", "_MALL_STOCK_GATE_FLOORS", "_RAISED_STOCK_GATE_FLOORS",
        "_MALL_ITEM_PROVIDER_LIMITS", "_CRAFT_PROOF_CONSUMED", "_BOOTSTRAP_LOAN_PROGRESS_REVISION",
        "_STARTER_PROVIDER_RECLAIM_ORDERED", "_STARTER_PROVIDER_LAST_NOTE",
        "_BOOTSTRAP_LOAN_CONFIGURATION_REVISION", "_STARTUP_METAL_STARTERS_OBSERVED", "_STARTUP_MALL_LIMITS_RELEASED",
        "_STARTUP_MALL_LIMITS_RESUME_PROBE", "_STARTUP_MALL_LIMITS_RESUME_UNKNOWN", "_POST_STARTER_TRANSITION_ANNOUNCED", "_LADDER_CREDIT", "_LADDER_CREDIT_ERRORS"),
    "orchestrator.construction_coverage": ("_PENDING_POWER_BRIDGES", "_COVERAGE_PROGRESS"),
    "orchestrator.stage_chemical": ("_CRUDE_EXPANSION_FAILED_CELLS",),
}
CLASS_MODULES = ("orchestrator.checkpoint_milestones", "orchestrator.construction_coverage")


def encode(value):
    if isinstance(value, PredicateStatus):
        return {"type": "predicate_status", "value": value.value}
    if dataclasses.is_dataclass(value):
        name = type(value).__module__ + "." + type(value).__name__
        if type(value).__module__ not in CLASS_MODULES:
            raise ValueError(f"unregistered checkpoint state type: {name}")
        return {"type": "dataclass", "class": name,
                "value": encode({f.name: getattr(value, f.name) for f in dataclasses.fields(value)})}
    if isinstance(value, dict):
        return {"type": "map", "value": [[encode(k), encode(v)] for k, v in value.items()]}
    if isinstance(value, (tuple, list, set, frozenset)):
        return {"type": type(value).__name__, "value": [encode(v) for v in value]}
    if isinstance(value, float) and not math.isfinite(value):
        return {"type": "float", "value": str(value)}
    if value is None or type(value) in (str, int, float, bool):
        return value
    raise ValueError(f"unsupported checkpoint state: {type(value).__name__}")


def decode(value):
    if not isinstance(value, dict):
        return value
    kind, content = value["type"], value["value"]
    if kind == "predicate_status":
        return PredicateStatus(content)
    if kind == "map": return {decode(k): decode(v) for k, v in content}
    if kind in {"tuple", "list", "set", "frozenset"}:
        return {"tuple": tuple, "list": list, "set": set, "frozenset": frozenset}[kind](decode(v) for v in content)
    if kind == "float" and content in {"inf", "-inf"}: return float(content)
    if kind == "dataclass":
        classes = {m + "." + name: cls for m in CLASS_MODULES for name, cls in vars(importlib.import_module(m)).items()
                   if isinstance(cls, type) and dataclasses.is_dataclass(cls) and cls.__module__ == m}
        if value["class"] not in classes: raise ValueError("unregistered checkpoint class")
        return classes[value["class"]](**decode(content))
    raise ValueError("unsupported checkpoint encoding")


def source_hashes(root=ROOT):
    paths = []
    for folder in ("core", "orchestrator", "planners", "training", "tools", "schemas", "factorio_mod", "factorio_training_lab", "scripts"):
        paths.extend(p for p in (root / folder).rglob("*") if p.is_file() and p.suffix in {".py", ".lua", ".json", ".sh"})
    paths.extend((root / "docs/rl").glob("*guidelines.json"))
    for catalog in list((root / "docs/rl").glob("*guidelines.json")):
        for rule in json.loads(catalog.read_text()).get("rules", []):
            if rule.get("source"):
                source = (root / rule["source"]).resolve()
                if not source.is_relative_to(root.resolve()): raise ValueError("catalog source escapes repository")
                paths.append(source)
    return {str(p.relative_to(root)): file_hash(p) for p in sorted(paths)}


def runtime_state():
    state = {module: {name: getattr(importlib.import_module(module), name) for name in names}
             for module, names in RUNTIME.items()}
    # Host monotonic epochs do not survive reboot. Persist elapsed waits.
    pending = state["orchestrator.construction_coverage"]["_PENDING_POWER_BRIDGES"]
    state["orchestrator.construction_coverage"]["_PENDING_POWER_BRIDGES"] = {
        key: max(0, time.monotonic() - timestamp) for key, timestamp in pending.items()}
    return state


def catalog_hashes(settings):
    if not settings.get("catalog"):
        return {}
    result = {}
    for name in {settings["catalog"], "docs/rl/laya_ops_guidelines.json"}:
        path = (ROOT / name).resolve()
        if not path.is_relative_to(ROOT.resolve()):
            raise ValueError("checkpoint catalog must be repository-owned")
        result[str(path.relative_to(ROOT))] = file_hash(path)
        for rule in json.loads(path.read_text()).get("rules", []):
            if rule.get("source"):
                source = (ROOT / rule["source"]).resolve()
                if not source.is_relative_to(ROOT.resolve()): raise ValueError("catalog quote escapes repository")
                result[str(source.relative_to(ROOT))] = file_hash(source)
    return result


def restore_runtime(state):
    if set(state) != set(RUNTIME) or any(set(state[m]) != set(names) for m, names in RUNTIME.items()):
        raise ValueError("checkpoint runtime registry mismatch")
    for module, values in state.items():
        owner = importlib.import_module(module)
        for name, value in values.items():
            if module == "orchestrator.construction_coverage" and name == "_PENDING_POWER_BRIDGES":
                value = {key: time.monotonic() - age for key, age in value.items()}
            current = getattr(owner, name)
            if isinstance(current, dict): current.clear(); current.update(value)
            elif isinstance(current, set): current.clear(); current.update(value)
            elif isinstance(current, list): current[:] = value
            elif dataclasses.is_dataclass(current):
                if type(current) is not type(value): raise ValueError("checkpoint runtime type changed")
                for field in dataclasses.fields(current):
                    before, after = getattr(current, field.name), getattr(value, field.name)
                    if isinstance(before, dict): before.clear(); before.update(after)
                    elif isinstance(before, set): before.clear(); before.update(after)
                    else: setattr(current, field.name, after)
            else: setattr(owner, name, value)


def session_state(session):
    return {"episode_id": session.episode_id, "reference_point": session.reference_point,
            "runtime": runtime_state(),
            "evaluation": {name: getattr(session, name) for name in (
                "_baseline", "_history", "_evidence_state", "starter_facts", "foundation_facts", "acceptance_fresh", "acceptance_checks",
                "foundation_observations") if hasattr(session, name)},
            "accepted": set(session._evaluator.reached) if hasattr(session, "_evaluator") else set()}


def restore_session(session, state):
    from orchestrator.checkpoint_milestones import CheckpointEvaluator
    if session.episode_id != state["episode_id"] or session.reference_point != state["reference_point"]:
        raise ValueError("checkpoint logical session scope changed")
    evaluation = dict(state["evaluation"])
    if "_evidence_state" in evaluation:
        validate_evidence_state(evaluation["_evidence_state"])
    elif "_history" in evaluation:
        # Older ops bundles retained samples but omitted gaps and earned transition evidence.
        evaluation["_evidence_state"] = new_evidence_state(origin="unknown")
    restore_runtime(state["runtime"])
    for name, value in evaluation.items(): setattr(session, name, value)
    if "_history" in evaluation:
        session._evaluator = CheckpointEvaluator()
        session._evaluator.reached = set(state["accepted"])


_OWNED_CONTEXT_ROLES = ("scale_oil", "oil_transaction", "dedicated_science", "science_feedstocks",
                        "belt_research_labs", "shared_intermediates", "foundation_plate_trunks")


def _sidecars(root, episode_id):
    # Register authoritative state only, never credentials or stale report exports.
    from orchestrator.checkpoint_restart_state import _no_symlinks, _read_sidecars, sidecar_registry
    registry = sidecar_registry(root / "server/script-output", episode_id)
    for folder in ("server/logs/deterministic-material-reservations", "server/logs/deterministic-bootstrap-districts",
                   "server/logs/deterministic-bootstrap-work", "server/script-output/logs", "evidence"):
        for p in (root / folder).rglob("*"):
            if p.is_file() and p.suffix in {".json", ".jsonl"} and p != registry["belt_research_labs"]:
                _no_symlinks(p)
                yield p
    # Validate typed context before copying it. The belt-lab record also owns
    # a reserved grid whose first construction packet may not exist yet.
    journal, scale = registry["operation_invocations"], registry["scale_oil"]
    roles = {role: registry[role] for role in ("operation_invocations", *_OWNED_CONTEXT_ROLES)
             if role != "oil_transaction"}
    if scale.exists():
        roles["oil_transaction"] = registry["oil_transaction"]
    entries = _read_sidecars(roles, episode_id)
    for name in entries["operation_invocations"]:
        yield journal / name
    for role in _OWNED_CONTEXT_ROLES:
        if entries.get(role):
            yield registry[role]
    # Gate repair budgets are durable episode state, never Python cache state.
    from orchestrator.loan_gate_retries import GateRetries
    retries = GateRetries(root / 'server/script-output', episode_id)
    retry_entries = _read_sidecars({"loan_gate_retries": retries.path}, episode_id)
    if retry_entries["loan_gate_retries"]:
        yield retries.path


def _engine(root):
    pid = int((root / "server/factorio.pid").read_text())
    return file_hash(Path(f"/proc/{pid}/exe").resolve())


def policy_config(policy):
    config = {"class": type(policy).__name__, "epsilon": getattr(policy, "epsilon", None),
              "preferences": getattr(policy, "preferences", None)}
    if getattr(policy, "beta", 1.0) != 1.0:
        config["beta"] = float(policy.beta)
    if config["class"] == "GuidedPolicy":
        encoder_version = getattr(policy, "encoder_version", LEGACY_ENCODER_VERSION)
        if encoder_version != LEGACY_ENCODER_VERSION:
            config["encoder_version"] = encoder_version
    if config["class"] == LEARNED_POLICY_CLASS:
        artifact = getattr(policy, "inference_artifact", None)
        if not isinstance(artifact, PolicyArtifact):
            raise ValueError("exact ops capture requires a verified learned inference artifact")
        config["model_sha256"] = artifact.sha256
    return config


def recovered_policy(bundle, config, seed, *, selection, variant_options=None, frozen_model=None):
    from training.laya_clean_runner import ExplorationPolicy
    from training.laya_guided_policy import GuidedPolicy

    pin = model_pin(variant_options or {})
    if config["class"] == LEARNED_POLICY_CLASS:
        digest = config.get("model_sha256")
        if selection != "guided" or (variant_options is not None and (not pin or pin[1] != digest)):
            raise ValueError("ops recovery cannot replace its learned inference artifact")
        for name, value in (("epsilon", config["epsilon"]), ("beta", config.get("beta", 1.0))):
            if variant_options is not None and variant_options.get(name, value) != value:
                raise ValueError(f"ops recovery cannot replace its learned {name}")
        artifact = read_artifact(frozen_model if frozen_model is not None else Path(bundle) / CHECKPOINT_MODEL, digest)
        return artifact.policy(seed, epsilon=config["epsilon"], beta=config.get("beta", 1.0))
    if pin or frozen_model is not None:
        raise ValueError("ops recovery cannot replace its saved policy with a learned model")
    if config["class"] == "GuidedPolicy":
        encoder_version = config.get("encoder_version", LEGACY_ENCODER_VERSION)
        if variant_options is not None and variant_options.get("encoder_version", encoder_version) != encoder_version:
            raise ValueError("ops recovery cannot replace its guided encoder")
        encoder = {"encoder_version": encoder_version} if "encoder_version" in config else {}
        return GuidedPolicy(seed, epsilon=config["epsilon"], beta=config.get("beta", 1.0),
                            preferences=config["preferences"], **encoder)
    if config["class"] == "ExplorationPolicy":
        return ExplorationPolicy(seed)
    raise ValueError("unsupported recovered policy")


def load_bundle(path):
    path = Path(path).resolve()
    meta = json.loads((path / "checkpoint.json").read_text())
    VALIDATOR.validate(meta)
    if meta.get("version") != VERSION or meta.get("production_authority") is not False:
        raise ValueError("incompatible disposable ops checkpoint")
    if meta.get("source_hashes") != source_hashes():
        raise ValueError("checkpoint source/schema/catalog mismatch; an explicit continuation migration is required")
    if not {"source.zip", "controller.json", "engine-state.json"} <= set(meta["files"]):
        raise ValueError("incomplete ops checkpoint generation")
    for name, digest in meta["files"].items():
        from orchestrator.checkpoint_restart_state import _no_symlinks
        candidate = path / name
        _no_symlinks(candidate)
        source = candidate.resolve()
        if not source.is_relative_to(path) or not source.is_file():
            raise ValueError("checkpoint hash or path mismatch")
        if name == "controller.json":
            controller_bytes = source.read_bytes()
            actual = hashlib.sha256(controller_bytes).hexdigest()
        else:
            actual = file_hash(source)
        if actual != digest:
            raise ValueError("checkpoint hash or path mismatch")
    controller = decode(json.loads(controller_bytes))
    settings = controller["settings"]
    if settings.get("campaign_deadline") is not None or "run_budget" in meta:
        budget = {field: settings.get(field) for field in ("max_game_ticks", "max_wall_seconds", "campaign_deadline")}
        validate_run_budget(*budget.values(), checkpoint=True)
        elapsed = controller["elapsed_wall"]
        captured = meta["capture_seconds"]
        if (meta.get("run_budget") != budget
                or type(elapsed) not in (int, float) or not 0 <= elapsed < math.inf
                or not 0 <= captured < math.inf
                or meta.get("cumulative_active_wall_seconds") != elapsed + captured):
            raise ValueError("checkpoint run budget or cumulative wall mismatch")
    policy = controller["policy"]
    if policy["class"] == LEARNED_POLICY_CLASS:
        if not policy.get("model_sha256") or meta["files"].get(CHECKPOINT_MODEL) != policy["model_sha256"]:
            raise ValueError("exact ops recovery requires a pinned learned inference artifact")
    elif "model_sha256" in policy or CHECKPOINT_MODEL in meta["files"]:
        raise ValueError("checkpoint inference artifact requires a learned policy")
    if meta.get("effective_catalog_hashes", {}) != catalog_hashes(controller["settings"]):
        raise ValueError("effective catalog/quotes changed since checkpoint")
    if controller["run_id"] != meta["logical_run_id"] or controller["session"]["episode_id"] != meta["logical_episode_id"]:
        raise ValueError("checkpoint logical identity mismatch")
    return meta, controller


def capture(adapter, policy, session, destination, controller):
    """Publish only after save, authoritative sidecars and controller agree at one paused boundary."""
    verify_instance(adapter.root)
    destination = Path(destination).resolve()
    if destination.exists() or not destination.is_relative_to((ROOT / "data").resolve()):
        raise ValueError("checkpoint requires a new repository data path")
    policy_meta = policy_config(policy)
    staging = destination.with_name("." + destination.name + ".pending-" + uuid.uuid4().hex)
    started = time.monotonic()
    live_base.run_silent_command(adapter.bridge, 'game.tick_paused=true;game.ticks_to_run=0;rcon.print("ops-checkpoint-paused")')
    try:
        saved = adapter.checkpoint()  # unique save name, completion barrier and post-save equality
        staging.mkdir(parents=True)
        shutil.copy2(saved["save"], staging / "source.zip")
        (staging / "engine-state.json").write_text(json.dumps(saved["facts"], sort_keys=True))
        if policy_meta["class"] == LEARNED_POLICY_CLASS:
            (staging / CHECKPOINT_MODEL).write_bytes(policy.inference_artifact.data)
        controller = {**controller, "session": session_state(session), "rng": policy.rng.getstate(),
                      "policy": policy_meta}
        for path in _sidecars(adapter.root, session.episode_id):
            target = staging / "context" / path.relative_to(adapter.root)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
        (staging / "controller.json").write_text(json.dumps(encode(controller), allow_nan=False))
        facts = adapter.query()
        if facts != saved["facts"]:
            raise ValueError("world changed during coherent ops capture")
        meta = {"version": VERSION, "production_authority": False, "created_at": time.time(),
                "logical_run_id": controller["run_id"], "logical_episode_id": session.episode_id,
                "source_root": str(adapter.root), "tick": facts["tick"], "engine_sha256": _engine(adapter.root),
                "lineage": {"fixture_assisted": adapter.manifest.get("fixture_assisted", False),
                            "comparison_eligible": adapter.manifest.get("comparison_eligible", False)},
                "source_hashes": source_hashes(), "mod_hashes": adapter.manifest["mod_hashes"],
                "effective_catalog_hashes": catalog_hashes(controller["settings"]),
                "ancestor_source_sha256": saved["ancestor_source_sha256"],
                "capture_seconds": time.monotonic() - started,
                "files": {str(p.relative_to(staging)): file_hash(p) for p in staging.rglob("*") if p.is_file()}}
        if "model_sha256" in policy_meta and meta["files"].get(CHECKPOINT_MODEL) != policy_meta["model_sha256"]:
            raise ValueError("captured inference artifact SHA-256 mismatch")
        settings = controller["settings"]
        if settings.get("campaign_deadline") is not None:
            meta["run_budget"] = {field: settings.get(field)
                                  for field in ("max_game_ticks", "max_wall_seconds", "campaign_deadline")}
            meta["capture_seconds"] = time.monotonic() - started
        meta["cumulative_active_wall_seconds"] = controller["elapsed_wall"] + meta["capture_seconds"]
        (staging / "checkpoint.json").write_text(json.dumps(meta, indent=2))
        staging.rename(destination)
        return meta
    finally:
        if hasattr(adapter, "go_live"): adapter.go_live()


def restore_context(bundle, root):
    meta, state = load_bundle(bundle)
    root = owned_root(root)
    verify_instance(root)
    if _engine(root) != meta["engine_sha256"]:
        raise ValueError("checkpoint engine mismatch")
    manifest = json.loads((root / "manifest.json").read_text())
    if manifest["source_sha256"] != meta["files"]["source.zip"] or manifest["mod_hashes"] != meta["mod_hashes"]:
        raise ValueError("checkpoint save/mod provenance mismatch")
    # Preflight every payload and destination before installing any authoritative state.
    from orchestrator.checkpoint_restart_state import (
        MAX_BYTES, MAX_FILES, _files, _no_symlinks, _valid_name, _validate_sidecar, sidecar_registry,
    )
    from orchestrator.operation_invocations import decode_record
    from orchestrator.loan_gate_retries import decode_state
    episode = meta["logical_episode_id"]
    registry = sidecar_registry(root / "server/script-output", episode)
    journal = registry["operation_invocations"]
    retry = registry["loan_gate_retries"]
    owned = {registry[role]: role for role in _OWNED_CONTEXT_ROLES}
    if (_files(journal, 'operation_invocations') or _files(retry, 'loan_gate_retries')
            or any(_files(path, role) for path, role in owned.items() if role != "oil_transaction")):
        raise ValueError('restore would replace existing controller context')
    pending = []
    destinations = set()
    count = total = 0
    bundle = Path(bundle).resolve()
    for name, digest in meta["files"].items():
        if not name.startswith("context/"):
            continue
        relative = Path(name.removeprefix("context/"))
        if relative.is_absolute() or any(part in (".", "..") for part in relative.parts):
            raise ValueError("invalid context path")
        target = root / relative
        if target in destinations:
            raise ValueError('duplicate context destination')
        destinations.add(target)
        permitted_folders = (
            Path("server/logs/deterministic-material-reservations"),
            Path("server/logs/deterministic-bootstrap-districts"),
            Path("server/logs/deterministic-bootstrap-work"),
            Path("server/script-output/logs"), Path("evidence"),
        )
        ordinary = (relative.suffix in {".json", ".jsonl"} and
                    any(relative.is_relative_to(folder) and relative != folder for folder in permitted_folders))
        if not ordinary and target != retry and target.parent != journal and target not in owned:
            raise ValueError("unregistered controller context path")
        _no_symlinks(target)
        if target.exists():
            raise ValueError("restore would replace existing controller context")
        source = bundle / name
        is_invocation = (relative.parts[:2] == ("server", "script-output") and any(
            part.startswith("operation-invocations-") for part in relative.parts))
        if (is_invocation or target in owned) and source.stat().st_size > MAX_BYTES - total:
            raise ValueError("owned controller context exceeds size limits")
        data = source.read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("checkpoint context digest mismatch")
        if is_invocation:
            if target.parent != journal or not _valid_name("operation_invocations", target.name, journal):
                raise ValueError("invalid invocation ownership or name")
            decode_record(data, target.name, episode)
            count += 1
            total += len(data)
        elif target == retry:
            decode_state(data, episode)
        elif target in owned:
            _validate_sidecar(owned[target], data, target.name, episode)
            count += 1
            total += len(data)
        if count > MAX_FILES or total > MAX_BYTES:
            raise ValueError("invocation bundle exceeds size limits")
        pending.append((target, data))
    created = []
    directories = set()
    try:
        for target, data in pending:
            parent = target.parent
            directories.add(parent)
            while not parent.exists():
                parent = parent.parent
                directories.add(parent)
            target.parent.mkdir(parents=True, exist_ok=True)
            _no_symlinks(target)
            with target.open("xb") as handle:
                created.append(target)
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
        for directory in sorted(directories, key=lambda p: len(p.parts), reverse=True):
            descriptor = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
    except BaseException:
        for target in created:
            target.unlink(missing_ok=True)
        raise
    return meta, state


def verify_restored(adapter, bundle):
    meta, state = load_bundle(bundle)
    manifest = json.loads((adapter.root / "manifest.json").read_text())
    if (manifest.get("source_sha256") != meta["files"]["source.zip"] or manifest.get("mod_hashes") != meta["mod_hashes"]
            or manifest.get("ops_recovery", {}).get("bundle") != str(Path(bundle).resolve())):
        raise ValueError("restored root was not prepared from this exact ops generation")
    for name, digest in meta["files"].items():
        if name.startswith("context/") and file_hash(adapter.root / name.removeprefix("context/")) != digest:
            raise ValueError("restored controller sidecar changed before recovery")
    live_base.run_silent_command(adapter.bridge, 'game.tick_paused=true;game.ticks_to_run=0;rcon.print("verify-ops-restore")')
    expected = json.loads((Path(bundle) / "engine-state.json").read_text())
    adapter.extra_recipes = tuple(state.get("extra_recipes", ()))
    actual = adapter.query()
    if actual != expected or actual["tick"] != meta["tick"]:
        raise ValueError("restored world/tick differs from coherent checkpoint")
    if _engine(adapter.root) != meta["engine_sha256"]:
        raise ValueError("restored executable differs")
    return meta, state
