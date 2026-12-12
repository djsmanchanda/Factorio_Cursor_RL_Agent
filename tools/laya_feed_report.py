# Path: tools/laya_feed_report.py | Purpose: Compare one dedicated smelter's design load, physical row and supplemental feed evidence.
"""Read a completed disposable world's terminal design and independent native samples. No live queries."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from orchestrator import dedicated_science as science, foundation_plate_trunks as trunks, live_base
from orchestrator import science_feed_capacity as capacity, science_feed_readback as readback, science_feedstocks as sources
from orchestrator.checkpoint_restart_state import validate_episode_id
from orchestrator.operation_invocations import plan_sha256
from planners.plan_validation import actions
from planners.recipe_data import LINE_RECIPES


def _scope(world):
    ev = world / 'evidence'
    manifest = json.loads((world / 'manifest.json').read_bytes())
    raw = (ev / 'reload-receipt.json').read_bytes()
    reload = json.loads(raw)
    prefix = json.loads((ev / 'terminal-prefix.json').read_bytes())
    start = json.loads((world / 'initial-state.json').read_bytes())
    end = prefix['facts']
    lineage = manifest['checkpoint_lineage']
    if (manifest['runtime'] != 'disposable_saved_world' or manifest['production_authority'] is not False
            or reload['status'] != 'passed' or reload['ownership_reconstructed'] is not True
            or not reload['generation'] or lineage['parent_generation'] != reload['generation']
            or not (lineage['source_sha256'] == prefix['ancestor_source_sha256'] == reload['world_sha256'])
            or hashlib.sha256(raw).hexdigest() != prefix['reload_sha256'] or prefix['job'] != world.name
            or any((f['surface'], f['force']) != (science.SURFACE, science.FORCE) or type(f['tick']) is not int
                   for f in (start, end)) or not (reload['loaded_tick'] == start['tick'] <= end['tick'] == prefix['tick'])):
        raise ValueError('Expected one terminal disposable reload and its own prefix')
    return validate_episode_id(reload['origin_episode']), start, end


def _machine(action, start, end, recipe=None):
    """An idle furnace can have an unknown recipe. Do not credit its lifetime count then."""
    target = dict(name=action['entity'], position=action['position'])

    def find(facts):
        matches = [m for m in facts['machines'] if m['name'] == target['name'] and m['position'] == target['position']]
        return matches[0] if len(matches) == 1 else None

    m = find(end)
    if not m:
        return dict(target, state='missing_or_ambiguous')
    target.update(status=m.get('status') or 'unknown', unit=m.get('unit_number'))
    if not recipe:
        return dict(target, state='position_only')
    if m.get('recipe') != recipe or not readback._count(target['unit'], 1):
        return dict(target, state='identity_unknown')
    old = find(start)
    delta = None
    if (old and old.get('unit_number') == target['unit'] and old.get('recipe') == recipe
            and readback._count(old.get('products_finished')) and readback._count(m.get('products_finished'))
            and m['products_finished'] >= old['products_finished']):
        delta = m['products_finished'] - old['products_finished']
    return dict(target, state='matched', counter_delta_since_reload=delta)


def _design(row, source, records, fact, ledger, start, end):
    plate, item = fact['ingredient'], fact['item']
    manifest = source['manifest']
    furnace, = (a for a in actions(manifest['plan']) if a['entity'] == LINE_RECIPES[plate]['machine'])
    ore = records[manifest['dependencies'][sources.SMELTING[plate]]]
    consumers = [_machine(a, start, end, item) for packet in row['packets']
                 for a in actions(packet['plan']) if a.get('recipe') == item]
    feed = row.get('supplemental_input', {})
    return dict(design=fact, science_draws_per_s=row.get('science_rates', {}),
                budget=capacity.supplement_budget(row, fact, ledger),
                seam={key: feed[key] for key in ('ack', 'source', 'intake') if key in feed},
                ore_endpoint=ore['manifest']['endpoint'], ore_replacement_plans=len(ore.get('replacements', [])),
                original_drills=[_machine(a, start, end) for a in actions(ore['manifest']['plan'])
                                 if a['entity'].endswith('mining-drill')],
                furnace=_machine(furnace, start, end, plate), consumers=consumers,
                terminal_matched_statuses=Counter(m['status'] for m in consumers if m['state'] == 'matched'),
                delivery='unknown', verifications=[], reviews=[], readbacks=[], recipe_surveys=0,
                recipe_status_sightings=Counter())


def _sample(sample, query, episode, run, last_tick, previous):
    """Only compare complete readbacks on the bound downstream units, never ACK to verification."""
    event = sample['event']
    record = dict(event=event, state=sample['state'], tick=sample.get('tick'))
    if event not in ('acknowledged', 'verified', 'followup', 'unverified'):
        raise ValueError('Unexpected feed event')
    if sample['state'] != 'sampled':
        return record, None
    live_base._validate_query_scope(sample, science.SURFACE, science.FORCE)
    if not query or event == 'unverified':
        raise ValueError('Missing bound native feed route')
    binding = plan_sha256({**query, 'run_id': run, 'episode_id': episode})
    if (sample['run_id'] != run or sample['episode_id'] != episode or sample['binding'] != binding
            or any(sample[k] != query[k] for k in ('item', 'ingredient', 'ack', 'participants'))
            or sample['belts'].keys() != query['belts'].keys() or not sample['trigger_tick'] <= sample['tick'] <= last_tick):
        raise ValueError('Unbound native feed sample')
    for key, b in sample['belts'].items():
        readback._check(b, query['belts'][key], query['item'])
    for machine, target in zip(sample['machines'], query['machines'], strict=True):
        readback._check(machine, target, query['item'])
    observed = [*sample['belts'].values(), *sample['machines']]
    if any(m.get('unknown') for m in observed):
        raise ValueError('Incomplete native feed sample')
    units = {m['unit'] for m in observed} | {m['arm_unit'] for m in sample['machines']}
    if len(units) != len({tuple(m['position']) for m in observed}) + len(sample['machines']):
        raise ValueError('Ambiguous feed sample identities')
    record['statuses'] = Counter(m['status'] for m in sample['machines'])
    if event == 'acknowledged':
        return record, None
    if event == 'followup':
        window = record['window'] = readback._craft_window(previous, sample)
        if window is not None:
            # Only the complete, unchanged set passed the native identity and counter checks.
            # Keep idle units: one busy pickup can hide starvation farther along the belt.
            window['machines'] = []
            for old, new in zip(previous['machines'], sample['machines'], strict=True):
                crafts = new['crafts'] - old['crafts']
                window['machines'].append(dict(
                    unit=new['unit'], arm_unit=new['arm_unit'], position=new['position'],
                    from_status=old['status'], status=new['status'],
                    from_input=old['input'], input=new['input'],
                    from_output=old['output'], output=new['output'],
                    crafts=crafts, crafts_per_s=60 * crafts / window['ticks']))
    return record, sample


def _journal(stream, results, queries, episode, run, start, end):
    previous, verified = {}, {}
    count = 0
    for row in stream:
        if (row['run_id'] != run or not run or row['index'] != count or not start <= row['tick'] <= end):
            raise ValueError('Expected one contiguous run within the reload and prefix ticks')
        count += 1
        outcome = row['outcome']
        v = (outcome.get('details') or {}).get('feed_capacity')
        sample = outcome.get('feed_readback')
        digest = row['state']['observation_digest']
        supply = (digest.get('factory_status') or {}).get('physical_supply') or {}
        for item, result in results.items():
            # The journal's recipe-wide census can include the mall. Never assign it to this row.
            statuses = supply.get('rates', {}).get(item, {}).get('status_counts')
            if statuses:
                result['recipe_surveys'] += 1
                result['recipe_status_sightings'].update(k for k, n in statuses.items() if n > 0)
            if v and v['item'] == item and outcome['ok'] is True and outcome['code'] == 'science_input_verified':
                if any(v[k] != result['design'][k] for k in ('ingredient', 'source_id', 'source_port')):
                    raise ValueError('Changed original feed identity')
                result['verifications'].append(dict(index=row['index'], decision_tick=row['tick'],
                    operation_id=outcome['operation_id'], supplement_per_s=v['supplement_per_s'],
                    science_output_reserved_per_s=v['science_output_reserved_per_s']))
            if row['choice']['option_id'] == f"op.reprice_science_feed.{item}.{result['design']['ingredient']}":
                details = outcome.get('details') or {}
                if outcome['ok'] and (outcome.get('code') != 'science_feed_repriced' or not v
                        or v['source_id'] != result['design']['source_id']):
                    raise ValueError('Unbound rate review')
                result['reviews'].append(dict(index=row['index'], decision_tick=row['tick'],
                    operation_id=outcome.get('operation_id'), code=outcome.get('code'),
                    before_per_s=details.get('before_per_s'), after_per_s=details.get('after_per_s')))
            if sample and sample['item'] == item:
                if sample['event'] == 'verified':
                    if not result['verifications'] or result['verifications'][-1]['operation_id'] != sample['operation_id']:
                        raise ValueError('Feed baseline lacks a matching verification')
                    verified[item] = sample['trigger_tick']
                if sample['event'] == 'followup' and (item not in verified or
                        sample['verified_trigger_tick'] != verified[item]):
                    raise ValueError('Followup lacks a matching feed baseline')
                if not row['tick'] <= sample['trigger_tick'] <= end:
                    raise ValueError('Invalid feed trigger tick')
                observation, previous[item] = _sample(sample, queries.get(item), episode, run, end, previous.get(item))
                result['readbacks'].append(observation)
    if not count:
        raise ValueError('Empty decision journal')
    return count


def report(world):
    world = Path(world)
    episode, start, end = _scope(world)
    output = world / 'server/script-output'
    science_path = output / 'dedicated-science' / episode / 'nauvis-player.json'
    sources_dir = output / 'science-feedstocks' / episode
    rows = science.decode_science_record(science_path.read_bytes(), episode)['rows']
    records = sources.decode_feedstock_record((sources_dir / 'nauvis-player.json').read_bytes(), episode)['sources']
    ledger = trunks._load(sources_dir / 'foundation-plate-trunks.json', episode)
    results, queries = {}, {}
    screened = []
    for item in sorted(rows.keys() & science.SHARED_INTERMEDIATES):
        row = rows[item]
        for part in sorted(row['sources'].keys() & sources.FOUNDATION_PLATES):
            source = records.get(sources._key(part, item))
            fact = capacity._deficit(item, row, part, source)
            if not fact:
                screened.append(dict(item=item, ingredient=part))
                continue
            results[item] = _design(row, source, records, fact, ledger, start, end)
            if fact['acknowledged']:
                queries[item] = readback._request(row, item)
    ev = world / 'evidence'
    run = json.loads((ev / 'latest-status.json').read_bytes())['run_id']
    with (ev / 'decision-states.jsonl').open() as stream:
        n = _journal(map(json.loads, stream), results, queries, episode, run, start['tick'], end['tick'])
    return dict(job=world.name, run_id=run, episode_id=episode, decisions=n, loaded_tick=start['tick'],
                prefix_tick=end['tick'], terminal_single_furnace_deficits=results, other_plate_rows=screened)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('world', type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(report(args.world), indent=2, sort_keys=True, allow_nan=False))
    except (OSError, TypeError, KeyError, IndexError, AttributeError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
