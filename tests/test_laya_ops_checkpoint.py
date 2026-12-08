# Path: tests/test_laya_ops_checkpoint.py | Purpose: Protect coherent checkpoint publication, exact RNG/controller recovery and cumulative budgets.
import copy
import dataclasses
import json
import os
from pathlib import Path
from types import SimpleNamespace
import pytest
import training.laya_ops_checkpoint as checkpoint
from training.laya_guided_policy import GuidedPolicy
from training.laya_clean_runner import Settings
from training.laya_ops_runner import run


def test_checkpoint_encoding_preserves_tuple_keys_sets_and_evaluator_types():
    from orchestrator.checkpoint_milestones import CounterEvidence, FactorySnapshot, PredicateStatus
    value = {("intent", 2): {1, 3}, "history": [FactorySnapshot(tick=20, production={"iron": CounterEvidence(produced=4)})],
             "gap": float("inf"), "predicates": list(PredicateStatus)}
    restored = checkpoint.decode(json.loads(json.dumps(checkpoint.encode(value), allow_nan=False)))
    assert restored == value
    assert all(observed is expected for observed, expected in zip(restored["predicates"], PredicateStatus, strict=True))
    with pytest.raises(ValueError, match="unsupported"):
        checkpoint.decode({"type": "executable", "value": "anything"})


def _capture_fixture(tmp_path, monkeypatch):
    monkeypatch.setattr(checkpoint, "ROOT", tmp_path)
    monkeypatch.setattr(checkpoint, "source_hashes", lambda: {"runtime": "pinned"})
    monkeypatch.setattr(checkpoint, "verify_instance", lambda root: {})
    monkeypatch.setattr(checkpoint, "_engine", lambda root: "engine")
    root = tmp_path / "data/world"
    (root / "server/logs/deterministic-material-reservations").mkdir(parents=True)
    (root / "server/logs/deterministic-material-reservations/logical.json").write_text('{"episode_id":"logical"}')
    save = root / "save.zip"; save.write_bytes(b"unique-completed-save")
    facts = {"tick": 123, "production": {"iron": 2}}
    adapter = SimpleNamespace(root=root, manifest={"mod_hashes": {"mod": "hash"}},
        bridge=SimpleNamespace(command=lambda _: "paused"), query=lambda: copy.deepcopy(facts),
        checkpoint=lambda: {"save": str(save), "facts": copy.deepcopy(facts), "ancestor_source_sha256": "ancestor"},
        go_live=lambda: None)
    session = SimpleNamespace(episode_id="logical", reference_point=(0, 0))
    state = {"run_id": "logical-run", "elapsed_wall": 90, "results": [], "settings": {}, "c6": {"run_id": "logical-run"}}
    return adapter, session, state


def test_atomic_generation_binds_save_sidecars_rng_and_source(tmp_path, monkeypatch):
    adapter, session, state = _capture_fixture(tmp_path, monkeypatch)
    destination = tmp_path / "data/bundle"
    policy = GuidedPolicy(7)
    meta = checkpoint.capture(adapter, policy, session, destination, state)
    loaded, controller = checkpoint.load_bundle(destination)
    assert loaded == meta and controller["elapsed_wall"] == 90
    assert controller["rng"] == policy.rng.getstate()
    assert controller["session"]["episode_id"] == "logical"
    assert "context/server/logs/deterministic-material-reservations/logical.json" in meta["files"]
    (destination / "source.zip").write_bytes(b"tampered")
    with pytest.raises(ValueError, match="hash"):
        checkpoint.load_bundle(destination)


def test_ops_session_recovers_strict_evidence_and_keeps_missing_history_unknown(tmp_path, monkeypatch):
    from orchestrator import checkpoint_observer
    from orchestrator.checkpoint_milestones import FactorySnapshot
    from orchestrator.checkpoint_observer import ObservationUnsupported
    from orchestrator.operation_session import DeterministicSession
    from training.laya_segment_evidence import current_predicates

    adapter, scope, controller = _capture_fixture(tmp_path, monkeypatch)

    def session():
        value = DeterministicSession.__new__(DeterministicSession)
        value.client, value.bridge = None, adapter.bridge
        value.episode_id, value.reference_point = scope.episode_id, scope.reference_point
        return value

    samples = iter([FactorySnapshot(tick=1), ObservationUnsupported("gap"),
                    FactorySnapshot(tick=3), FactorySnapshot(tick=3), FactorySnapshot(tick=3)])
    def observe():
        sample = next(samples)
        if isinstance(sample, Exception):
            raise sample
        return SimpleNamespace(snapshot=sample)

    monkeypatch.setattr(checkpoint_observer, "LiveCheckpointObservationAdapter",
                        lambda *a, **k: SimpleNamespace(observe=observe))
    original = session()
    original.acceptance()
    original.acceptance()
    path = tmp_path / "data/bundle"
    checkpoint.capture(adapter, GuidedPolicy(7), original, path, controller)
    _, saved = checkpoint.load_bundle(path)
    restored = session()
    checkpoint.restore_session(restored, saved["session"])
    assert current_predicates(restored) == current_predicates(original)
    assert restored._evidence_state["failed_polls"] == 1
    expected = original.acceptance()
    assert restored.acceptance() == expected
    assert current_predicates(restored) == current_predicates(original)

    legacy = copy.deepcopy(saved["session"])
    del legacy["evaluation"]["_evidence_state"]
    reopened = session()
    checkpoint.restore_session(reopened, legacy)
    assert not reopened._evidence_state["current_available"]
    assert reopened.acceptance() == expected
    contract = current_predicates(reopened)[1]["_contract"]
    assert contract["origin"] == "unknown" and contract["current_available"]
    assert contract["inherited_start"] is None and contract["observed_events"] == []

    legacy["evaluation"]["_evidence_state"] = {}
    with pytest.raises(ValueError, match="Invalid checkpoint evidence state"):
        checkpoint.restore_session(session(), legacy)


def test_failed_save_generation_never_publishes_a_checkpoint(tmp_path, monkeypatch):
    adapter, session, state = _capture_fixture(tmp_path, monkeypatch)
    destination = tmp_path / "data/bundle"
    adapter.query = lambda: {"tick": 124}
    with pytest.raises(ValueError, match="changed"):
        checkpoint.capture(adapter, GuidedPolicy(7), session, destination, state)
    assert not destination.exists()
    assert list(destination.parent.glob(".bundle.pending-*"))  # retained crash evidence


def test_exact_restore_requires_the_capture_observer_scope_and_unchanged_recipes(tmp_path, monkeypatch):
    adapter, session, state = _capture_fixture(tmp_path, monkeypatch)
    state["extra_recipes"] = ("chemical-science-pack",)
    recipes = {"big-electric-pole": {"energy_ticks": 30},
               "chemical-science-pack": {"energy_ticks": 1440}}

    def observe(extra_recipes, defaults):
        names = {*extra_recipes, *defaults}
        return {"tick": 123, "enabled_recipes": dict.fromkeys(names, True),
                "recipes": {name: dict(recipes[name]) for name in names}}

    adapter.query = lambda: observe(state["extra_recipes"], ("big-electric-pole",))
    save = adapter.checkpoint
    adapter.checkpoint = lambda: {**save(), "facts": adapter.query()}
    destination = tmp_path / "data/bundle"
    meta = checkpoint.capture(adapter, GuidedPolicy(7), session, destination, state)
    target = tmp_path / "data/restored"
    target.mkdir()
    (target / "manifest.json").write_text(json.dumps({
        "source_sha256": meta["files"]["source.zip"], "mod_hashes": meta["mod_hashes"],
        "ops_recovery": {"bundle": str(destination)},
    }))
    monkeypatch.setattr(checkpoint, "owned_root", lambda path: Path(path))
    checkpoint.restore_context(destination, target)
    restored = SimpleNamespace(root=target, bridge=adapter.bridge, extra_recipes=(), defaults=())
    restored.query = lambda: observe(restored.extra_recipes, restored.defaults)

    with pytest.raises(ValueError, match="restored world/tick differs"):
        checkpoint.verify_restored(restored, destination)
    restored.defaults = ("big-electric-pole",)
    assert checkpoint.verify_restored(restored, destination)[0] == meta
    assert restored.extra_recipes == state["extra_recipes"]

    recipes["big-electric-pole"]["energy_ticks"] = 31
    with pytest.raises(ValueError, match="restored world/tick differs"):
        checkpoint.verify_restored(restored, destination)


def test_ops_generation_transfers_episode_retry_budget_as_durable_sidecar(tmp_path, monkeypatch):
    from orchestrator.loan_gate_retries import GateRetries
    adapter, session, state = _capture_fixture(tmp_path, monkeypatch)
    store = GateRetries(adapter.root / 'server/script-output', 'logical')
    key = 'a' * 64
    store.start(key, 862, proposed=True)
    store.charge(key, 10)
    store.charge(key, 20)
    destination = tmp_path / 'data/bundle'
    meta = checkpoint.capture(adapter, GuidedPolicy(7), session, destination, state)
    target = tmp_path / 'data/restored'
    target.mkdir()
    (target / 'manifest.json').write_text(json.dumps({
        'source_sha256': meta['files']['source.zip'], 'mod_hashes': meta['mod_hashes']}))
    monkeypatch.setattr(checkpoint, 'owned_root', lambda path: Path(path))
    _, restored_controller = checkpoint.restore_context(destination, target)
    restored = GateRetries(target / 'server/script-output', 'logical')
    assert restored.state == store.state
    assert restored.charge(key, 20) is None
    assert restored.charge(key, 30) == 3
    assert restored.charge(key, 40) == 0
    assert '_LOAN_GATE_REFRESH_ATTEMPTS' not in restored_controller['session']['runtime']['orchestrator.autonomous_builder']


@pytest.mark.integration
def test_dedicated_science_context_survives_restore_and_rejects_foreign_episode(tmp_path, monkeypatch):
    from orchestrator.checkpoint_restart_state import sidecar_registry
    from planners.research_labs import belt_lab_grid, grid_pack_entrances, lab_grid_site

    adapter, session, state = _capture_fixture(tmp_path, monkeypatch)
    grid = lab_grid_site((-12, 24))
    pack = "automation-science-pack"
    records = {
        "dedicated_science": {"version": 2, "episode_id": "logical", "rows": {}},
        "science_feedstocks": {"version": 1, "episode_id": "logical", "surface": "nauvis",
                              "force": "player", "sources": {}},
        "belt_research_labs": {"grid": grid, "baseline_labs": 5, "packets": [{
            "id": "belt_research_labs_0", "count": 1,
            "plan": belt_lab_grid(grid, 1, {pack}), "sources": {pack: grid_pack_entrances(grid)[pack]},
        }]},
    }
    original = sidecar_registry(adapter.root / "server/script-output", session.episode_id)
    for role, record in records.items():
        original[role].parent.mkdir(parents=True, exist_ok=True)
        original[role].write_text(json.dumps(record))
    bundle = tmp_path / "data/bundle"
    meta = checkpoint.capture(adapter, GuidedPolicy(7), session, bundle, state)
    target = tmp_path / "data/restored"
    target.mkdir()
    (target / "manifest.json").write_text(json.dumps({
        "source_sha256": meta["files"]["source.zip"], "mod_hashes": meta["mod_hashes"]}))
    monkeypatch.setattr(checkpoint, "owned_root", lambda path: Path(path))
    checkpoint.restore_context(bundle, target)
    restored = sidecar_registry(target / "server/script-output", session.episode_id)
    for role in records:
        assert restored[role].read_bytes() == original[role].read_bytes()

    original["science_feedstocks"].write_text(json.dumps({**records["science_feedstocks"], "episode_id": "foreign"}))
    with pytest.raises(ValueError, match="scope"):
        checkpoint.capture(adapter, GuidedPolicy(7), session, tmp_path / "data/invalid", state)


class World:
    root = None
    extra_recipes = ()
    def __init__(self, tick=1000): self.tick = tick
    def query(self): return {"tick": self.tick, "production": {}, "consumption": {}, "machines": [], "networks": {},
                             "ports": [], "resources": [], "recipes": {}}
    def advance(self, ticks): self.tick += ticks


class Session:
    def __init__(self): self.calls = []
    def run(self, operation, **params):
        self.calls.append((operation, params))
        return {"ok": True, "operation": operation, "params": params}
    def close(self): pass


@pytest.mark.parametrize("schedule", ["off", "linear", "exponential", "sqrt"])
def test_restored_next_distribution_rng_draw_and_total_decisions_match_uninterrupted(tmp_path, monkeypatch, schedule):
    captures = []
    def capture(adapter, policy, session, destination, controller):
        stored = {**controller, "rng": policy.rng.getstate(), "session": {"episode_id": "logical"},
                  "policy": {"class": type(policy).__name__, "epsilon": policy.epsilon, "preferences": policy.preferences}}
        captures.append(checkpoint.decode(checkpoint.encode(stored)))
        return {"tick": adapter.tick, "capture_seconds": 0}
    monkeypatch.setattr(checkpoint, "capture", capture)
    monkeypatch.setattr(checkpoint, "restore_session", lambda *a: None)
    settings = Settings(max_game_ticks=540000, max_wall_seconds=6000, decision_wait_schedule=schedule)
    full = run(World(), GuidedPolicy(3), session=Session(), journal=tmp_path / "full.jsonl", decisions=8,
               measure_ticks=600, seed=3, run_id="logical-run", settings=settings,
               checkpoint_dir=tmp_path / "bundles", checkpoint_ticks=300)
    state = next(s for s in captures if s["summary"]["decisions"] >= 2)
    del state["settings"]["campaign_deadline"]  # The legacy capped generations have no campaign field.
    recovery = copy.deepcopy(state)
    resumed = run(World(state["checkpoint_tick"]), GuidedPolicy(999), session=Session(), journal=tmp_path / "resumed.jsonl",
                  decisions=8, measure_ticks=600, seed=3, run_id="logical-run", settings=settings, recovery=recovery)
    rows = lambda path: [json.loads(l) for l in path.read_text().splitlines() if json.loads(l).get("event") == "decision"]
    original = rows(tmp_path / "full.jsonl")[state["summary"]["decisions"]:]
    recovered = rows(tmp_path / "resumed.jsonl")
    assert [r["choice"] for r in recovered] == [r["choice"] for r in original]
    assert resumed["decisions"] == full["decisions"] == 8
    assert resumed["phases_reached"] == full["phases_reached"]
    assert resumed["laya_acceptance"] == full["laya_acceptance"]
    assert recovery == state  # The supplied verified generation remains immutable.
    with pytest.raises(ValueError, match="mismatch"):
        run(World(), GuidedPolicy(3), session=Session(), journal=tmp_path / "bad.jsonl", decisions=9,
            measure_ticks=600, seed=3, run_id="logical-run", settings=settings, recovery=state)


def test_recovery_does_not_reset_active_wall_budget(tmp_path, monkeypatch):
    # Exercise the same serialized controller shape with a fully exhausted allowance.
    captures = []
    def capture(adapter, policy, session, destination, controller):
        captures.append(checkpoint.decode(checkpoint.encode({**controller, "rng": policy.rng.getstate(),
            "session": {"episode_id": "logical"}, "policy": {"class": type(policy).__name__,
                "epsilon": policy.epsilon, "preferences": policy.preferences}})))
        return {"tick": adapter.tick, "capture_seconds": 0}
    monkeypatch.setattr(checkpoint, "capture", capture)
    monkeypatch.setattr(checkpoint, "restore_session", lambda *a: None)
    settings=Settings(max_game_ticks=540000,max_wall_seconds=60)
    run(World(), GuidedPolicy(3),session=Session(),journal=tmp_path/'prefix.jsonl',decisions=8,measure_ticks=600,
        seed=3,run_id='logical-run',settings=settings,checkpoint_dir=tmp_path/'bundles')
    state=captures[0];state['elapsed_wall']=60
    session=Session()
    result=run(World(state['checkpoint_tick']),GuidedPolicy(3),session=session,journal=tmp_path/'resumed.jsonl',decisions=8,
        measure_ticks=600,seed=3,run_id='logical-run',settings=settings,recovery=state)
    assert result['stop']=='wall_budget' and session.calls==[]


def test_pending_wait_uses_elapsed_age_across_host_monotonic_epoch_change(monkeypatch):
    from orchestrator import construction_coverage
    monkeypatch.setattr(construction_coverage,'_PENDING_POWER_BRIDGES',{('nauvis','player'):990.0})
    monkeypatch.setattr(checkpoint.time,'monotonic',lambda:1000.0)
    state=checkpoint.decode(checkpoint.encode(checkpoint.runtime_state()))
    assert state['orchestrator.construction_coverage']['_PENDING_POWER_BRIDGES'][('nauvis','player')]==10
    monkeypatch.setattr(checkpoint.time,'monotonic',lambda:20.0)
    checkpoint.restore_runtime(state)
    assert construction_coverage._PENDING_POWER_BRIDGES[('nauvis','player')]==10


def test_restore_preserves_shared_coverage_progress_identity():
    from orchestrator import construction_coverage, stage_services
    original=construction_coverage._COVERAGE_PROGRESS
    state=checkpoint.decode(checkpoint.encode(checkpoint.runtime_state()))
    saved=state['orchestrator.construction_coverage']['_COVERAGE_PROGRESS']
    saved.revision=17
    checkpoint.restore_runtime(state)
    assert construction_coverage._COVERAGE_PROGRESS is original
    assert stage_services._COVERAGE_PROGRESS is original
    assert original.revision==17


@pytest.mark.fast
@pytest.mark.parametrize('kind', ['uncertain', 'returned', 'empty', 'legacy'])
def test_ops_capture_restores_invocation_fence_to_real_constructor(tmp_path, monkeypatch, kind):
    from orchestrator.checkpoint_restart_state import sidecar_registry
    from orchestrator.operation_invocations import Invocations
    from orchestrator.operation_session import DeterministicSession
    from tests.test_laya_async_invocations import PLAN
    adapter, session, state = _capture_fixture(tmp_path, monkeypatch)
    (adapter.root / 'server/logs/deterministic-material-reservations/logical.json').unlink()
    inv = Invocations(adapter.root / 'server/script-output', 'logical')
    record = inv.begin('starter', {})
    if kind == 'uncertain':
        with pytest.raises(KeyboardInterrupt):
            inv.submit(record, lambda *args: (_ for _ in ()).throw(KeyboardInterrupt()), {}, PLAN)
    elif kind == 'returned':
        inv.submit(record, lambda *args: 'receipt', {}, PLAN)
        scale = sidecar_registry(adapter.root / "server/script-output", "logical")["scale_oil"]
        scale.parent.mkdir(parents=True, exist_ok=True)
        scale.write_text('{"version":1,"rows":[]}')
    elif kind == 'legacy':
        (inv.directory / 'legacy-unknown.json').write_text('{"provenance":"unknown"}')
    foreign = Invocations(adapter.root / 'server/script-output', 'foreign')
    foreign.begin('starter', {})
    bundle = tmp_path / 'data/bundle'
    meta = checkpoint.capture(adapter, GuidedPolicy(7), session, bundle, state)
    assert not any(foreign.directory.name in name for name in meta['files'])
    target = tmp_path / 'data/restored'
    (target / 'server').mkdir(parents=True)
    (target / 'server/rcon-password').write_text('password')
    (target / 'manifest.json').write_text(json.dumps({'rcon_port': 1, 'source_sha256': meta['files']['source.zip'],
                                                      'mod_hashes': meta['mod_hashes']}))
    monkeypatch.setattr(checkpoint, 'owned_root', lambda path: Path(path))
    checkpoint.load_bundle(bundle)
    checkpoint.restore_context(bundle, target)
    if kind == "returned":
        restored_scale = sidecar_registry(target / "server/script-output", "logical")["scale_oil"]
        assert restored_scale.read_bytes() == scale.read_bytes()
    calls = []
    monkeypatch.setattr('orchestrator.operation_session.RconClient', lambda *args: object())
    monkeypatch.setattr('orchestrator.operation_session.GameBridge', lambda **kwargs: SimpleNamespace())
    for name in ('initialize_operation_runtime', '_restore_bootstrap_reservations',
                 '_reconcile_bootstrap_work', '_reserve_plastic_output_chest'):
        monkeypatch.setattr('orchestrator.operation_session.ab.' + name, lambda *args: calls.append('maintenance'))
    restored = DeterministicSession(target, logical_episode_id='logical')
    if kind in ('uncertain', 'legacy'):
        assert calls == []
        assert not hasattr(restored.bridge, 'operation_invocations')
        assert restored.run('produce', item='advanced-circuit')['code'] == 'readback_required'
        assert calls == []
    else:
        assert calls
        restored.invocations.require_clear()
        assert restored.bridge.operation_invocations is restored.invocations


def test_ops_round_trip_retains_more_than_512_invocation_receipts(tmp_path, monkeypatch):
    from orchestrator.operation_invocations import Invocations

    adapter, session, state = _capture_fixture(tmp_path, monkeypatch)
    invocations = Invocations(adapter.root / "server/script-output", session.episode_id)
    for index in range(513):
        operation_id = f"{index:032x}"
        (invocations.directory / f"{operation_id}.json").write_text(json.dumps({
            "version": 1, "episode_id": session.episode_id, "operation_id": operation_id,
            "operation": "starter", "params": {}, "finished": True, "submissions": [],
            "scope": {"surface": "nauvis", "force": "player"},
        }))

    destination = tmp_path / "data/bundle"
    meta = checkpoint.capture(adapter, GuidedPolicy(7), session, destination, state)
    target = tmp_path / "data/restored"
    target.mkdir()
    (target / "manifest.json").write_text(json.dumps({
        "source_sha256": meta["files"]["source.zip"], "mod_hashes": meta["mod_hashes"],
    }))
    monkeypatch.setattr(checkpoint, "owned_root", lambda path: Path(path))
    checkpoint.restore_context(destination, target)
    restored = Invocations(target / "server/script-output", session.episode_id)
    assert len(list(restored.directory.iterdir())) == 513
    assert {p.name: p.read_bytes() for p in restored.directory.iterdir()} == {
        p.name: p.read_bytes() for p in invocations.directory.iterdir()
    }


@pytest.mark.fast
@pytest.mark.parametrize('failure', ['semantic', 'malformed', 'symlink', 'overwrite', 'other_journal',
                                   'fsync', 'directory_fsync', 'interrupted', 'write'])
def test_ops_restore_preflights_and_refuses_unsafe_context(tmp_path, monkeypatch, failure):
    from orchestrator.operation_invocations import Invocations
    adapter, session, state = _capture_fixture(tmp_path, monkeypatch)
    inv = Invocations(adapter.root / 'server/script-output', 'logical')
    inv.begin('starter', {})
    bundle = tmp_path / 'data/bundle'
    meta = checkpoint.capture(adapter, GuidedPolicy(7), session, bundle, state)
    name = next(n for n in meta['files'] if 'operation-invocations-' in n)
    target = tmp_path / 'data/restored'
    target.mkdir()
    (target / 'manifest.json').write_text(json.dumps({'source_sha256': meta['files']['source.zip'], 'mod_hashes': meta['mod_hashes']}))
    monkeypatch.setattr(checkpoint, 'owned_root', lambda path: Path(path))
    if failure in ('semantic', 'malformed'):
        path = bundle / name
        record = json.loads(path.read_text())
        record['episode_id'] = 'foreign'
        path.write_text(json.dumps(record) if failure == 'semantic' else '{')
        meta['files'][name] = checkpoint.file_hash(path)
        (bundle / 'checkpoint.json').write_text(json.dumps(meta))
    elif failure == 'symlink':
        (target / 'server').symlink_to(adapter.root / 'server', target_is_directory=True)
    elif failure in ('overwrite', 'other_journal'):
        existing = target / name.removeprefix('context/')
        if failure == 'other_journal':
            existing = existing.with_name('b' * 32 + '.json')
        existing.parent.mkdir(parents=True)
        existing.write_text('existing')
    elif failure == 'fsync':
        monkeypatch.setattr(checkpoint.os, 'fsync', lambda fd: (_ for _ in ()).throw(OSError('flush failed')))
    elif failure == 'interrupted':
        monkeypatch.setattr(checkpoint.os, 'fsync', lambda fd: (_ for _ in ()).throw(KeyboardInterrupt()))
    elif failure == 'directory_fsync':
        import stat
        original_sync = os.fsync
        def sync(fd):
            if stat.S_ISDIR(os.fstat(fd).st_mode):
                raise OSError('directory flush failed')
            original_sync(fd)
        monkeypatch.setattr(checkpoint.os, 'fsync', sync)
    else:
        original_open = Path.open
        def failing_open(path, mode='r', *args, **kwargs):
            if mode == 'xb':
                raise OSError('write failed')
            return original_open(path, mode, *args, **kwargs)
        monkeypatch.setattr(Path, 'open', failing_open)
    with pytest.raises((ValueError, OSError, KeyboardInterrupt)):
        checkpoint.restore_context(bundle, target)
    assert not (target / 'server/logs/deterministic-material-reservations/logical.json').exists() or failure == 'symlink'
    if failure in ('overwrite', 'other_journal'):
        assert existing.read_text() == 'existing'


@pytest.mark.fast
def test_ops_capture_refuses_symlink_in_registered_source_context(tmp_path, monkeypatch):
    adapter, session, state = _capture_fixture(tmp_path, monkeypatch)
    path = adapter.root / 'server/logs/deterministic-material-reservations/logical.json'
    path.unlink()
    outside = tmp_path / 'outside.json'
    outside.write_text('{"not_owned":true}')
    path.symlink_to(outside)
    destination = tmp_path / 'data/bundle'
    with pytest.raises(ValueError, match='Symlink'):
        checkpoint.capture(adapter, GuidedPolicy(7), session, destination, state)
    assert not destination.exists()
    assert not list(destination.parent.glob('.bundle.pending-*/context/**/logical.json'))
