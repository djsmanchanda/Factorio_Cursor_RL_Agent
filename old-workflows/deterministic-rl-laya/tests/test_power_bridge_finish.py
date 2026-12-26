# Path: tests/test_power_bridge_finish.py | Purpose: Require an exact, hold-safe declaration for a longer power bridge.
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator import construction_coverage as cc
from orchestrator.material_reservations import MaterialReservationLedger
from training.laya_variants import apply, load_variant

pytestmark = pytest.mark.deterministic
POLE = 'medium-electric-pole'
SCOPE = 'nauvis', 'player'
OWNER = 'power_bridge'
TAIL = [(POLE, (0.5, y)) for y in (8.5, 16.5, 24.5)]


def test_variant_changes_only_the_connected_tail_quote():
    variants = Path('docs/rl/laya_variants')
    control, policy, runtime = apply(load_variant(variants / 'ops-power-bridge-pairs.json'))
    assert not control.ops_power_bridge_finish
    assert apply(load_variant(variants / 'ops-power-bridge-finish.json')) == (
        replace(control, ops_power_bridge_finish=True), policy, runtime)


@pytest.fixture
def world(tmp_path, monkeypatch):
    ledger = MaterialReservationLedger(tmp_path / 'output', episode_id='hop', surface=SCOPE[0], force=SCOPE[1])
    # The last submitted pole is not an active claim. Another incomplete project holds six poles.
    ledger.declare(OWNER, {POLE: 1}, {POLE: 1})
    ledger.mark_constructing(OWNER, {POLE: 1})
    ledger.declare('conversion', {POLE: 8, 'steel-chest': 8}, {POLE: 6, 'steel-chest': 5})
    w = SimpleNamespace(client=SimpleNamespace(command=None), bridge=SimpleNamespace(episode_id='hop'),
                        ledger=ledger, pending={}, stock={POLE: 9}, due={POLE: 3}, tail=TAIL, messages=[])
    monkeypatch.setattr(cc, 'active_material_ledger', lambda: ledger)
    monkeypatch.setattr(cc, '_reservation_supply_estimates', lambda *_: ({}, {}))
    monkeypatch.setattr(cc.live_base, 'transferable_items', lambda *_: w.stock)
    monkeypatch.setattr(cc.live_base, 'plan_construction_status', lambda *_: {'remaining': w.due})

    def pending(*args, exclude):
        assert tuple(exclude) == tuple(w.tail)
        return w.pending

    monkeypatch.setattr(cc.live_base, 'pending_construction_items', pending)
    return w


def snapshot(ledger):
    return ledger.revision, dict(ledger.projects), ledger.path.read_bytes()


def quote(w):
    before = snapshot(w.ledger)
    ok = cc._can_finish_bridge(w.client, w.bridge, *SCOPE, w.tail, w.messages.append)
    assert before == snapshot(w.ledger)
    return ok


def test_partial_holds_are_not_a_second_bill_for_the_rest_of_the_route(world):
    w = world
    free = cc._owner_construction_stock(w.client, *SCOPE, w.tail, OWNER)
    assert cc._funded_bridge_prefix(w.tail, free) == 1
    assert quote(w)
    # The fresh declaration retains the six poles, not an unrelated, stale chest allocation.
    cc.assert_affordable(w.client, *SCOPE, cc._power_bridge_plan(*SCOPE, w.tail), OWNER, w.messages.append,
                         reserve_project=True, guarded_episode='hop')
    assert w.ledger.projects[OWNER].reserved == {POLE: 3}
    assert w.ledger.projects['conversion'].reserved == {POLE: 6}


@pytest.mark.parametrize('case', ['protected', 'unavailable', 'pending', 'partial', 'installed', 'busy',
                                  'episode', 'force', 'unknown', 'telemetry'])
def test_decline_ambiguous_or_competing_tail_without_changing_ledger(world, monkeypatch, case):
    w = world
    if case == 'protected':
        w.ledger.set_dependency_budget(w.stock, claimants=['upstream'])
    elif case == 'unavailable':
        w.stock = {POLE: 2}
    elif case == 'pending':
        w.pending = {POLE: 1}  # The actual allocator would fund us but shrink conversion from six to five.
    elif case in ('partial', 'installed'):
        w.due = {POLE: 2} if case == 'partial' else {}
    elif case == 'busy':
        w.ledger.declare(OWNER, {POLE: 1}, w.stock)
    elif case == 'episode':
        w.bridge.episode_id = 'elsewhere'
    elif case == 'force':
        w.ledger.force = 'elsewhere'
    elif case == 'unknown':
        monkeypatch.setattr(cc, 'active_material_ledger', lambda: None)
    elif case == 'telemetry':
        def missing(*args):
            raise cc.live_base.TelemetryError('no stock survey')
        monkeypatch.setattr(cc.live_base, 'transferable_items', missing)
    assert not quote(w)


def test_mixed_route_respects_every_project_on_each_tier(world):
    w = world
    big = 'big-electric-pole'
    w.ledger.declare('trunk', {big: 2, 'iron-chest': 1}, {POLE: 6, big: 1})
    w.tail = TAIL[:2] + [(big, (1, 24))]
    w.due = {POLE: 2, big: 1}
    w.stock = {POLE: 9, big: 1}
    assert not quote(w)
    w.stock[big] += 1
    assert quote(w)


def test_late_foreign_ghost_stops_the_longer_submission_before_acquiring_a_hold(world, monkeypatch):
    w = world
    assert quote(w)
    before = snapshot(w.ledger)
    w.pending = {POLE: 1}
    monkeypatch.setattr(cc, 'clear_plan_clutter', lambda *_: None)

    def check_poles(*args, preserve):
        assert preserve

    monkeypatch.setattr(cc, 'relocate_obstructing_poles', check_poles)
    w.bridge.build_layout = lambda *_: pytest.fail('must not submit against a competing hold')
    with pytest.raises(cc.WorkStateSignal) as error:
        cc._submit(w.client, w.bridge, SCOPE[0], cc._power_bridge_plan(*SCOPE, w.tail), OWNER,
                   w.messages.append, require_funded=True, guarded_episode='hop')
    assert error.value.code == 'material_projection_changed'
    assert error.value.details == {'owner': OWNER, 'protected_owner': 'conversion'}
    assert before == snapshot(w.ledger)
