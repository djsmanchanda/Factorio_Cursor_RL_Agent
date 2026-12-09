# Path: tests/test_laya_restart_launch.py | Purpose: Verify checkpoint launcher migration binding and paused preflight offline.
import json
from types import SimpleNamespace

import pytest

from tests.support.clock import ManualClock
from tests.support.laya_campaign import frozen_suite
from tools.checkpoint_catalog import atomic_json
from tools import laya_regression_scheduler as scheduler
from tools import laya_restart_launch as launch

pytestmark = pytest.mark.ops


def test_restart_migration_is_bound_and_preflight_runs_before_dispatch(tmp_path, monkeypatch):
    root, registry = frozen_suite(tmp_path, arms=('baseline',), spec_updates={
        'purpose': 'disposable_source_setup',
    })
    spec = scheduler.read(root/'regression.json')
    freeze = scheduler.read(root/'freeze.json')
    bundle = root/'inputs/checkpoint'
    atomic_json(bundle/'checkpoint.json', {'generation_id': 'fixture'})
    source_mods = {'mod/control.lua': 'old'}
    target_mod = root/'inputs/mods/mod/control.lua'
    target_mod.parent.mkdir()
    target_mod.write_text('new')
    target_mods = {'mod/control.lua': scheduler.sha(target_mod)}
    engine = {'binary_sha256': freeze['engine_sha256']}
    metadata = {'world': {'sha256': freeze['source_sha256']}, 'provenance': {'mod_hashes': source_mods}}
    load_bundle = lambda _: (metadata, {'engine': engine})
    monkeypatch.setattr(launch, 'load', load_bundle)
    monkeypatch.setattr(scheduler, 'load_checkpoint', load_bundle)
    approval = tmp_path/'approved.json'
    atomic_json(approval, {'kind': 'laya-mod-migration-v1', 'engine': engine, 'sidecars': 'identity-v1',
                           'description': 'fixture migration', 'source_mods': source_mods, 'target_mods': target_mods})
    declaration = {'path': str(approval), 'sha256': scheduler.sha(approval), 'initial_network_robots': [21, 50]}
    status = scheduler.read(root/'job-status.json')
    for job in status['jobs']:
        job.update(bundle=str(bundle), bundle_sha256=scheduler.sha(bundle/'checkpoint.json'))
    with pytest.raises(ValueError, match='approved SHA-256'):
        launch.stage(root, {**declaration, 'sha256': '0'*64}, status['jobs'], freeze['source_sha256'],
                     target_mod.parent.parent, freeze['engine_sha256'])
    spec['restart_mod_migration'] = launch.stage(root, declaration, status['jobs'], freeze['source_sha256'],
                                                target_mod.parent.parent, freeze['engine_sha256'])
    staged = root/launch.CONTRACT
    assert staged.read_bytes() == approval.read_bytes()
    atomic_json(root/'regression.json', spec)
    freeze.update(restart_launcher=scheduler._restart_launcher_identity(),
                  spec_sha256=scheduler.sha(root/'regression.json'), mods_sha256=scheduler.tree_hash(target_mod.parent.parent))
    atomic_json(root/'freeze.json', freeze)
    atomic_json(root/'job-status.json', status)
    atomic_json(registry/'predecessor/job-status.json', {'jobs': [{'status': 'completed'}]})
    monkeypatch.setattr(scheduler, 'may_admit', lambda *a, **k: True)
    monkeypatch.setattr(scheduler, 'ports_free', lambda *a: True)
    monkeypatch.setattr(scheduler, 'verify_engine', lambda *a: None)
    monkeypatch.setattr(scheduler, 'scoped_stop', lambda *a, **k: None)
    seen = []

    def run_through(preflight_exit):
        def fake_exec(argv, **kwargs):
            seen.append(argv)
            return SimpleNamespace(returncode=preflight_exit if argv[1] == '-c' else 0)
        return scheduler.run_one(root, executor=fake_exec)

    clock = ManualClock()
    monkeypatch.setattr(scheduler, "time", clock)
    assert run_through(7) == 'infrastructure_failure'
    assert len(seen) == 2
    assert 'prepare' in seen[0] and '--mod-migration-contract' not in seen[0]
    assert seen[1][1:4] == launch.PROBE_ENTRY and seen[1][-3:] == [str(staged), '21', '50']
    seen.clear()
    clock.sleep(11)
    assert run_through(0) == 'completed'
    assert len(seen) == 3 and seen[2][-2:] == ['--mod-migration-contract', str(staged)]
    jobs = scheduler.read(root/'job-status.json')['jobs']
    assert all(job['cleanup_completed'] and not job['admission_reserved'] for job in jobs)
    assert [step['phase'] for step in jobs[1]['attempts'][0]['invocations']] == ['prepare', 'restart_preflight', 'run']
    staged.write_text('{}')
    with pytest.raises(ValueError, match='contract changed'):
        launch.contract_path(root, spec['restart_mod_migration'])


def test_restart_preflight_requires_paused_scope_native_capability_and_lineage(tmp_path, monkeypatch):
    from training import laya_saved_world

    metadata = {'generation_id': 'fixture', 'capture_tick': 528350, 'world': {'sha256': 'save'},
                'provenance': {'surface': 'nauvis', 'force': 'player', 'mod_hashes': {'mod': 'old'}}}
    contract = {'kind': 'laya-mod-migration-v1', 'engine': {}, 'sidecars': 'identity-v1',
                'description': 'fixture migration', 'source_mods': {'mod': 'old'}, 'target_mods': {'mod': 'new'}}
    monkeypatch.setattr(launch, 'load', lambda _: (metadata, {'engine': {}}))
    facts = {'tick': 528350, 'surface': 'nauvis', 'force': 'player',
             'networks': {'one': {'construction_robots': 21, 'logistic_robots': 50}}}
    atomic_json(tmp_path/'initial-state.json', facts)
    atomic_json(tmp_path/'starter-kit-check.json', {'extra_items_granted': 0})
    manifest = {'source_sha256': 'save', 'initial_copy_sha256': 'save', 'mod_hashes': {'mod': 'new'},
                'checkpoint_lineage': {'origin': 'segment', 'parent_generation': 'fixture', 'source_sha256': 'save'}}
    clock = {'tick': 528350, 'paused': True}
    capabilities = {'configuration_preconditions': 1, 'loan_craft_baseline': 1}
    bridge = SimpleNamespace(command=lambda cmd: json.dumps(clock if cmd.startswith('/sc ') else capabilities))
    adapter = SimpleNamespace(manifest=manifest, bridge=bridge, close=lambda: None)
    monkeypatch.setattr(laya_saved_world, 'SavedWorldAdapter', lambda _: adapter)
    receipt = tmp_path/'evidence/restart-preflight.json'
    for mapping, field, bad, message in (
            (manifest, 'initial_copy_sha256', 'wrong', 'lineage'),
            (clock, 'paused', False, 'clock is not paused'),
            (capabilities, 'loan_craft_baseline', True, 'native loan craft baseline')):
        with monkeypatch.context() as patch:
            patch.setitem(mapping, field, bad)
            with pytest.raises(ValueError, match=message):
                launch.preflight(tmp_path, 'bundle', contract, [21, 50])
            assert not receipt.exists()
    launch.preflight(tmp_path, 'bundle', contract, [21, 50])
    assert scheduler.read(receipt)['loaded_tick'] == 528350
    assert scheduler.read(receipt)['network_robot_samples'] == [[21, 50]]
