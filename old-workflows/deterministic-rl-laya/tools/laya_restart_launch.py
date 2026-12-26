# Path: tools/laya_restart_launch.py | Purpose: Stage and verify a disposable restart mod migration before measured play.
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import sys

from tools.checkpoint_catalog import atomic_json
from tools.milestone_checkpoint import sha256
from training.laya_restart_checkpoint import load, migration_identity


CONTRACT = Path('inputs/restart-mod-migration.json')
PROBE_ENTRY = ['-c', 'import runpy, sys; runpy.run_path(sys.argv.pop(1), run_name="__main__")',
               str(Path(__file__).resolve())]


def stage(root, declaration, jobs, source_hash, mods_root, engine_hash):
    """Copy the approved contract and bind it to every planned world."""
    if not isinstance(declaration, dict) or set(declaration) != {'path', 'sha256', 'initial_network_robots'}:
        raise ValueError('Restart migration requires a path, SHA-256 and observed network robot counts')
    path = Path(declaration['path'])
    counts = declaration['initial_network_robots']
    if not isinstance(counts, list) or len(counts) != 2 or any(type(n) is not int or n < 0 for n in counts):
        raise ValueError('Restart migration requires two nonnegative initial robot counts')
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != declaration['sha256']:
        raise ValueError('Restart migration does not match the approved SHA-256')
    contract = json.loads(data)
    mods = {item.relative_to(mods_root).as_posix(): sha256(item)
            for item in mods_root.rglob('*') if item.is_file() and item.name != 'mod-list.json'}
    if not jobs or any(not job.get('bundle') for job in jobs):
        raise ValueError('Restart migration applies only to checkpoint jobs')
    for bundle in {job['bundle'] for job in jobs}:
        metadata, context = load(bundle)
        if metadata['world']['sha256'] != source_hash or context['engine']['binary_sha256'] != engine_hash:
            raise ValueError('Restart migration source save or engine differs from the checkpoint')
        if not migration_identity(metadata, context, {'mod_hashes': mods}, contract):
            raise ValueError('Restart migration requires changed runtime mods')
    target = root / CONTRACT
    with target.open('xb') as stream:
        stream.write(data)
    return {**declaration, 'path': CONTRACT.as_posix()}


def contract_path(root, declaration):
    path = root / CONTRACT
    if (declaration['path'] != CONTRACT.as_posix() or path.resolve() != path
            or not re.fullmatch(r'[a-f0-9]{64}', declaration['sha256'])
            or sha256(path) != declaration['sha256']):
        raise ValueError('Frozen restart migration contract changed')
    return path


def preflight(world, bundle, contract, counts):
    """Read only the prepared, paused, independently verified frozen-arm instance."""
    from orchestrator.configuration_preconditions import supports_guarded_configuration
    from training.laya_restart_checkpoint import _clock
    from training.laya_saved_world import SavedWorldAdapter

    meta, context = load(bundle)
    facts = json.loads((world / 'initial-state.json').read_text())
    grants = json.loads((world / 'starter-kit-check.json').read_text()).get('extra_items_granted')
    if type(grants) is not int or grants != 0:
        raise ValueError('Prepared world does not record zero starter item grants')
    adapter = SavedWorldAdapter(world)
    try:
        manifest = adapter.manifest
        lineage = manifest.get('checkpoint_lineage') or {}
        source_hash = meta['world']['sha256']
        migration = migration_identity(meta, context, manifest, contract)
        if (not migration or lineage.get('origin') != 'segment'
                or lineage.get('parent_generation') != meta['generation_id']
                or any(value != source_hash for value in (manifest.get('source_sha256'),
                       manifest.get('initial_copy_sha256'), lineage.get('source_sha256')))):
            raise ValueError('Prepared world does not match the approved restart lineage')
        tick = _clock(adapter)
        if ((facts.get('tick'), facts.get('surface'), facts.get('force'))
                != (tick, meta['provenance']['surface'], meta['provenance']['force'])
                or tick != meta['capture_tick']):
            raise ValueError('Prepared world is not paused at the approved checkpoint scope and tick')
        networks = list((facts.get('networks') or {}).values())
        robots = [[row.get('construction_robots'), row.get('logistic_robots')] for row in networks]
        if counts not in robots:
            raise ValueError('Prepared world network robot counts differ from the checkpoint readback')
        if not supports_guarded_configuration(adapter.bridge, 'loan_craft_baseline'):
            raise ValueError('Prepared executor lacks the required native loan craft baseline')
    finally:
        adapter.close()
    atomic_json(world / 'evidence/restart-preflight.json', {
        'status': 'passed', 'loaded_tick': tick, 'surface': facts['surface'], 'force': facts['force'],
        'generation': meta['generation_id'], 'migration_contract_sha256': migration,
        'source_sha256': source_hash, 'network_robot_samples': robots, 'extra_items_granted': grants,
        'loan_craft_baseline': 1,
    })


if __name__ == '__main__':
    world_path, bundle_path, migration_path = map(Path, sys.argv[1:4])
    preflight(world_path, bundle_path, json.loads(migration_path.read_text()),
              [int(value) for value in sys.argv[4:]])
