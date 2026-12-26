# Path: tests/test_science_feed_reprice.py | Purpose: Only enlarge a verified consumer reservation after new committed demand and live capacity checks.
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from orchestrator import dedicated_science as science, foundation_plate_trunks as trunks, science_feed_capacity as capacity
from orchestrator.operation_session import DeterministicSession, receipt
from orchestrator.work_state import WorkStateSignal
from tests.test_foundation_plate_trunk_replay import EPISODE, FORCE, SURFACE, _ensure, world
from tests.test_science_feed_capacity import ITEM, PART, row_and_source
from training.laya_research import add_feed_supplements
from training.laya_variants import apply, load_variant

pytestmark = pytest.mark.deterministic
OLD, NEW = 25/24, 61/24


def test_only_rate_review_differs():
    base = Path(__file__).resolve().parents[1] / 'docs/rl/laya_variants'
    control, *before = apply(load_variant(base / 'ops-observe-science-feed.json'))
    treatment, *after = apply(load_variant(base / 'ops-science-feed-reprice.json'))
    assert control.ops_science_feed_capacity and control.ops_science_feed_readback and not control.ops_science_feed_reprice
    assert before == after and asdict(treatment) == dict(asdict(control), ops_science_feed_reprice=True)
    session = DeterministicSession.__new__(DeterministicSession)
    session.client = session.bridge = session.reference_point = session.emit = None
    session.ops_dedicated_science_lines = session.ops_science_feed_capacity = True
    assert 'reprice_science_feed' not in session._operations()
    session.ops_science_feed_reprice = True
    assert 'reprice_science_feed' in session._operations()
    session.ops_science_feed_capacity = False
    assert 'reprice_science_feed' not in session._operations()


@pytest.fixture
def feed(world, monkeypatch):
    world.foundation(PART, (25., 20.), owned=True)
    _ensure(world, PART, 'another', .1, shared=False)
    port = list(_ensure(world, PART, ITEM, OLD, shared=False))
    world.sent.clear()
    world.path = trunks._path(world.bridge, SURFACE, FORCE)
    world.before = world.path.read_bytes()
    world.port = port
    world.increase = lambda **changes: trunks.increase_installed_rate(world.client, world.bridge, SURFACE, FORCE,
        PART, ITEM, **{**dict(port=port, before=OLD, rate=NEW), **changes})
    journal = NS(require_clear=lambda: None, capturing_submissions=True)
    world.bridge.operation_invocations = journal
    session = world.session = NS(episode_id=EPISODE, bridge=world.bridge, client=world.client, invocations=journal,
                                script_output=world.bridge.script_output, foundation_plate_trunks_enabled=True,
                                acknowledged_science_machines=lambda: set(), ops_science_feed_reprice=True)
    path = science._path(session)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()
    row, source = row_and_source()
    row['supplemental_input'] = dict(ingredient=PART, source=[*port, 51], intake=[1.5, 3.5, 'east', 52], ack='acked')
    world.row = row
    monkeypatch.setattr(science, '_load', lambda _: {'rows': {ITEM: row}})
    monkeypatch.setattr(capacity.sources, '_load', lambda *_: {'sources': {capacity.sources._key(PART, ITEM): source}})
    monkeypatch.setattr(science, '_observe', lambda *_: {'reason': 'verified'})
    return world


def options(feed, *, draw=10/3, code='science_input_verified'):
    menu = dict(needs=[], options=[])
    last = dict(operation='science_feed_capacity', ok=True, code=code,
                params=dict(item=ITEM, ingredient=PART, source_id='owned'),
                details=dict(feed_capacity=dict(source_id='owned', science_output_reserved_per_s=draw)))
    add_feed_supplements(menu, feed.session, dict(surface=SURFACE, force=FORCE, tick=10), None, [last])
    assert len(menu['needs']) == len(menu['options'])
    return menu['options']


def test_stale_menu_does_not_resize_and_one_bound_increase_changes_only_rate(feed):
    feed.session.ops_science_feed_reprice = False
    assert not options(feed)
    feed.session.ops_science_feed_reprice = True
    assert not options(feed, draw=19/3) and not options(feed, code='unverified') and not options(feed, draw=None)
    offer, = options(feed)
    assert offer['family'] == 'reprice_science_feed' and offer['bill'] == {}
    assert offer['features']['feed_capacity']['review']['allocation_gap_per_s'] == pytest.approx(1.5)
    feed.row['supplemental_input']['intake'][3] += 1
    with pytest.raises(WorkStateSignal) as error:
        capacity.reprice(feed.session, **offer['params'])
    assert error.value.code == 'science_feed_binding_changed' and feed.path.read_bytes() == feed.before
    offer, = options(feed)
    result = receipt(offer['family'], offer['params'], capacity.reprice(feed.session, **offer['params']))
    assert result['code'] == 'science_feed_repriced' and result['details']['delivery'] == 'unknown'
    old = trunks.decode_trunk_record(feed.before, EPISODE)
    old['rows'][PART]['consumer_ports'][ITEM]['rate'] = result['details']['after_per_s']
    assert result['details']['after_per_s'] == pytest.approx(NEW)
    assert old['rows'] == trunks._load(feed.path, EPISODE) and not feed.sent and not options(feed)
    with pytest.raises(WorkStateSignal):
        capacity.reprice(feed.session, **offer['params'])


@pytest.mark.parametrize('reason', ['hardware', 'power', 'belt_identity', 'foreign_belt', 'first_craft'])
def test_unverified_science_row_never_changes_rate(feed, monkeypatch, reason):
    offer, = options(feed)
    monkeypatch.setattr(science, '_observe', lambda *_: {'reason': reason})
    with pytest.raises(WorkStateSignal) as error:
        capacity.reprice(feed.session, **offer['params'])
    assert error.value.code == 'science_feed_review_unverified' and not feed.sent and feed.path.read_bytes() == feed.before


def test_missing_or_changed_trunk_is_not_rebuilt_or_moved(feed, monkeypatch):
    assert feed.increase(before=1) is None and feed.increase(port=[1, 2, 'east']) is None
    with pytest.raises(ValueError):
        feed.increase(rate=OLD)
    with monkeypatch.context() as m:
        m.setattr(trunks, '_verify_flow', lambda *_: False)
        assert feed.increase() is None
    del feed.placed[tuple(feed.port[:2])]
    assert feed.increase() is None and not feed.sent and feed.path.read_bytes() == feed.before


def test_capacity_includes_other_reservations_and_mall_without_double_counting(feed, monkeypatch):
    with pytest.raises(WorkStateSignal) as error:
        feed.increase(rate=2.7)
    assert error.value.code == 'needs_extend'
    d = error.value.details
    assert d['standing_rate'] == 3.75 and d['reserved_rate'] == .1 and d['baseline_rate'] == 1
    assert d['shortfall_rate'] == pytest.approx(.05)
    monkeypatch.setattr(trunks, 'capacity_observations', lambda *_: {})
    with pytest.raises(WorkStateSignal) as error:
        feed.increase()
    assert error.value.code == 'foundation_capacity_unknown' and not feed.sent and feed.path.read_bytes() == feed.before


def test_capture_required_and_cutover_excludes_even_a_previously_verified_row(feed, monkeypatch):
    offer, = options(feed)
    feed.session.invocations.capturing_submissions = False
    with pytest.raises(WorkStateSignal) as error:
        capacity.reprice(feed.session, **offer['params'])
    assert error.value.code == 'science_feed_review_unverified'
    feed.session.invocations.capturing_submissions = True
    feed.ledger.bind_ordinary_refinery_growth(PART, 12)
    monkeypatch.setattr(trunks, '_cutover_has_started', lambda *_: True)
    with pytest.raises(WorkStateSignal) as error:
        capacity.reprice(feed.session, **offer['params'])
    assert error.value.code == 'science_feed_trunk_unverified'
    assert not feed.sent and feed.path.read_bytes() == feed.before
