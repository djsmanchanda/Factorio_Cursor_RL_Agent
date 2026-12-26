# Path: orchestrator/science_feed_capacity.py | Purpose: Attribute a dedicated row's plate deficit to its own single-furnace feed.
"""A foundation elsewhere is neither connected capacity nor an excuse to replace an installed inlet."""
import fcntl

from orchestrator import dedicated_science as science, foundation_plate_trunks as trunks, science_feedstocks as sources
from orchestrator.dedicated_science import FORCE, SURFACE
from orchestrator.operation_invocations import plan_sha256
from planners.plan_validation import actions
from planners.recipe_data import LINE_RECIPES, MACHINE_SPEEDS


def _deficit(item, row, ingredient, source):
    if not source or source.get('dispatch_started') is not True:
        return None
    manifest = source['manifest']
    feed = row.get('supplemental_input')
    if (manifest.get('foundation') or sources._is_branch(manifest)
            or manifest['endpoint'] != row['sources'][ingredient]
            or (feed and feed['ingredient'] != ingredient)
            or not row['packets'] or not all(p['ack'] for p in row['packets'])):
        return None
    plate = LINE_RECIPES[ingredient]
    furnaces = [a for a in actions(manifest['plan']) if a['entity'] == plate['machine']]
    if len(furnaces) != 1:
        return None
    # Count this furnace ONCE across every packet. This ceiling does not assume
    # continuous power, ore supply, or that an acknowledged ghost is installed.
    ceiling = MACHINE_SPEEDS[plate['machine']] * plate.get('product_amount', 1) / plate['craft_time']
    machines = sum(p['count'] for p in row['packets'])
    recipe = LINE_RECIPES[item]
    speeds = [sum(MACHINE_SPEEDS[a['entity']] for a in actions(packet['plan']) if a.get('recipe') == item)
              for packet in row['packets']]
    crafts = sum(speeds) / recipe['craft_time']
    full = crafts * recipe['amounts'][recipe['ingredients'].index(ingredient)]
    output = crafts * recipe.get('product_amount', 1)
    reserved = sum(row.get('science_rates', {}).values())
    # Stock targets are quantities, not per-second draws. Don't commit more
    # trunk capacity than downstream science and the existing row can consume.
    required = min(full, full * reserved / output)
    if required <= ceiling + 1e-9:
        return None
    # The original packet may be upstream of the new join. Only promise a
    # rate the common downstream machines can draw from this branch.
    reachable = full * sum(speeds[1:] or speeds) / sum(speeds)
    return dict(item=item, ingredient=ingredient, source_port=manifest['endpoint'], source_id=source['sha256'],
                machines=machines, source_ceiling_per_s=ceiling, full_input_per_s=full,
                science_output_reserved_per_s=reserved, required_input_per_s=required,
                supplement_per_s=min(required - ceiling, reachable), provider_stock_target=row.get('logistic_target'),
                pending=bool(feed), acknowledged=bool(feed and feed['ack']))


def supplement_budget(row, fact, trunk_rows):
    """Compare design draws, not measured delivery. Never count another consumer's branch."""
    plate, item = fact['ingredient'], fact['item']
    port = trunk_rows.get(plate, {}).get('consumer_ports', {}).get(item)
    feed = row.get('supplemental_input')
    if not feed:
        state = 'allocated_only' if port else 'absent'
    elif not port or feed['ingredient'] != plate or feed['source'][:3] != port['port']:
        state = 'unbound'
    else:
        state = 'acknowledged' if feed['ack'] else 'draft'
    # The join may not reach every consumer. Keep the allocatable shortfall
    # separate from any remainder no increase at this port could cover.
    rate = port['rate'] if state == 'acknowledged' else (0.0 if state == 'absent' else None)

    def gap(required):
        return None if rate is None else max(0.0, required - rate)

    return dict(state=state, port=port['port'] if port else None, bound_per_s=rate,
                allocation_gap_per_s=gap(fact['supplement_per_s']),
                design_gap_per_s=gap(fact['required_input_per_s'] - fact['source_ceiling_per_s']))


def _bindings(session):
    from orchestrator.science_feed_selection import _inlets

    if not getattr(session, 'foundation_plate_trunks_enabled', False):
        return
    episode, path = sources._identity(session.bridge, SURFACE, FORCE)
    if episode != session.episode_id:
        raise ValueError('Science feed episode mismatch')
    rows = science._load(session)['rows']
    if not rows:
        return
    records = sources._load(path, episode)['sources']
    for item in sorted(rows.keys() & science.SHARED_INTERMEDIATES):
        row = rows[item]
        for ingredient in sorted(row['sources'].keys() & sources.FOUNDATION_PLATES):
            fact = _deficit(item, row, ingredient, records.get(sources._key(ingredient, item)))
            # Don't reserve a physical branch when every possible intake is a mixed lane.
            if fact and (fact['pending'] or next(_inlets(row, item, ingredient, science._hardware(row, item)), None)):
                if fact['acknowledged'] and getattr(session, 'ops_science_feed_reprice', False):
                    ledger = trunks._load(trunks._path(session.bridge, SURFACE, FORCE), episode)
                    budget = supplement_budget(row, fact, ledger)
                    if budget['state'] == 'acknowledged' and budget['allocation_gap_per_s'] > 1e-9:
                        fact['review'] = {**budget, 'binding': plan_sha256({
                            'episode': episode, 'source_id': fact['source_id'], 'row': row, 'budget': budget,
                        })}
                yield row, fact


def feed_deficits(session):
    """Read validated episode manifests, without probing or mutating the world."""
    try:
        return [fact for _, fact in _bindings(session)]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def advance(session, *, item, ingredient, source_id):
    """Rebind a selected deficit before reserving a new, independently funded branch."""
    from orchestrator.science_feed_selection import select_feed

    for row, fact in _bindings(session):
        if (fact['item'], fact['ingredient'], fact['source_id']) != (item, ingredient, source_id):
            continue
        session.bridge.operation_invocations.require_clear()
        outlet = trunks.endpoint(session.client, session.bridge, SURFACE, FORCE, ingredient, item,
                                 rate=fact['supplement_per_s'], emit=session.emit)
        params = select_feed(session, item, row, ingredient, outlet) if outlet else None
        if not params:
            science._wait('science_feed_endpoint_wait', item, 'supply_wait', feed_capacity=fact, outlet=outlet)
        result = science.advance_science_input_feed(session, **params)
        return {**result, 'details': {**result['details'], 'feed_capacity': fact}}
    science._wait('science_feed_binding_changed', item, 'planned', ingredient=ingredient)


def reprice(session, *, item, ingredient, source_id, binding):
    """Raise the booked draw on an installed route, not the production counter or the belt count."""
    journal = session.bridge.operation_invocations
    if (not getattr(session, 'ops_science_feed_reprice', False) or journal is not session.invocations
            or not journal.capturing_submissions or session.bridge.script_output != session.script_output):
        science._wait('science_feed_review_unverified', item, 'planned')
    journal.require_clear()
    # Same lock order as science construction: hold the demand while the
    # trunk allocator rechecks its separate ledger and every upstream branch.
    path = science._path(session)
    if not path.exists():
        science._wait('science_feed_binding_changed', item, 'planned')
    with path.with_suffix('.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        for row, fact in _bindings(session):
            review = fact.get('review')
            if not review or (fact['item'], fact['ingredient'], fact['source_id'], review['binding']) != (
                    item, ingredient, source_id, binding):
                continue
            proof = science._observe(session, row, item)
            if proof.get('reason') != 'verified':
                science._wait('science_feed_review_unverified', item, 'planned', readback=proof)
            outlet = trunks.increase_installed_rate(session.client, session.bridge, SURFACE, FORCE,
                ingredient, item, port=review['port'], before=review['bound_per_s'], rate=fact['supplement_per_s'])
            if not outlet:
                science._wait('science_feed_trunk_unverified', item, 'planned', review=review)
            return {'ok': True, 'code': 'science_feed_repriced', 'details': {
                'feed_capacity': fact, 'port': list(outlet), 'before_per_s': review['bound_per_s'],
                'after_per_s': fact['supplement_per_s'], 'delivery': 'unknown'}}
    science._wait('science_feed_binding_changed', item, 'planned', ingredient=ingredient)
