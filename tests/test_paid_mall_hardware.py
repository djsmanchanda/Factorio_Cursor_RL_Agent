# Path: tests/test_paid_mall_hardware.py | Purpose: Bind a different assembler tier to its own paired dispatch, never to a recipe census.
from collections import Counter
from dataclasses import asdict, replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab, live_base, mall_builder as mall
from orchestrator.material_reservations import CompactCellClaim, MaterialReservationLedger, plan_material_bill
from orchestrator.operation_session import DeterministicSession
from orchestrator.session_config import use_session_config
from training.laya_variants import apply, load_variant

pytestmark = pytest.mark.deterministic
SCOPE = 'nauvis', 'player'
ORIGIN = (0., 0.)
AM1, AM2, _ = live_base.ASSEMBLER_TIERS
ITEM = 'engine-unit'
OWNER = 'paired_mall_' + ITEM


def test_tier_is_a_single_optional_setting():
    docs = Path(__file__).resolve().parents[1] / 'docs/rl/laya_variants'
    control, *a = apply(load_variant(docs / 'ops-observe-feed-chemical-power.json'))
    treatment, *b = apply(load_variant(docs / 'ops-paid-mall-hardware.json'))
    assert a == b and not control.ops_paid_mall_hardware and control.ops_release_placed_mall_bill
    assert asdict(treatment) == dict(asdict(control), ops_paid_mall_hardware=True)
    assert not DeterministicSession.__new__(DeterministicSession).config.paid_mall_hardware


@pytest.fixture
def cell(tmp_path, monkeypatch):
    def make(tier=AM1, side='left', ingredient=None):
        so = tmp_path / 'server' / 'script-output'
        ledger = MaterialReservationLedger(so, episode_id='e', surface=SCOPE[0], force=SCOPE[1]).projection()
        claim = CompactCellClaim(((54, 62), side))
        plan = mall._paired_mall_plan(ITEM, ORIGIN, claim.allocation, machine_name=tier)
        plan.update(surface=SCOPE[0], force=SCOPE[1])
        for a in plan['phases'][0]['actions']:
            a['action_type'] = 'place_ghost'
        hardware = plan_material_bill(plan)
        craft = ingredient or mall.compact_mall_first_craft(ITEM)
        stock = dict(Counter(craft) + Counter(hardware))
        project = ledger.declare(OWNER, stock, stock, target_item=ITEM, hold_until_producing=True,
                                 compact_cell=claim, first_craft=craft)
        ledger.begin_compact_dispatch(OWNER)
        entry = dict(plan=plan, report=dict(ok=True, tick=70, failed_placements=0, recipe_failures=0),
                     paired_mall=dict(owner=OWNER, sequence=project.sequence))
        entries = [entry]
        session = DeterministicSession.__new__(DeterministicSession)
        session.client = SimpleNamespace(command=None)
        session.reference_point = ORIGIN
        session.invocations = SimpleNamespace(directory=so / 'book', episode_id='e', require_clear=lambda: None,
                                              returned_plans=lambda **_: iter(entries))
        session.bridge = SimpleNamespace()
        session.emit = lambda _: None
        session.release_placed_mall_bill_enabled = True
        session.paid_mall_hardware_enabled = True
        seen = []
        def read(placements, state):
            seen.extend(a for a in placements if a['name'] in live_base.ASSEMBLER_TIERS)
            return [state if a['name'] == tier else 'unplaced' for a in placements]
        def run(state='installed'):
            monkeypatch.setattr(live_base, '_construction_placement_states', lambda *a: read(a[-1], state))
            with use_session_config(session.config):
                session._maintain_mall()
            return ledger.projects[OWNER]
        monkeypatch.setattr(ab, '_MATERIAL_RESERVATION_LEDGER', ledger)
        monkeypatch.setattr(ab, 'release_finished_bootstrap_loans', lambda *_: None)
        monkeypatch.setattr(ab, 'refresh_feedstock_chest_caps', lambda *_: None)
        monkeypatch.setattr(live_base, 'find_line', lambda *a, **kw: None)
        monkeypatch.setattr(live_base, 'transferable_items', lambda *_: stock)
        return SimpleNamespace(ledger=ledger, claim=claim, entry=entry, entries=entries, run=run, so=so, seen=seen,
                               plan=plan, stock=stock, craft=craft, session=session)
    return make


@pytest.mark.parametrize('tier,side', [(AM1, 'left'), (AM1, 'right'), (AM2, 'left')])
def test_fresh_installed_assembler_only_once_preserving_overlapping_first_craft(cell, tier, side):
    f = cell(tier, side, {AM1: 1, 'inserter': 2})
    for state in ('pending', 'unplaced'):
        assert not f.run(state).released_hardware
    p = f.run()
    assert p.released_hardware == {tier: 1} and p.state == 'constructing'
    assert p.first_craft == f.craft and p.full_bill == f.stock and p.required == dict(Counter(f.stock) - Counter({tier: 1}))
    assert p.reserved == p.required and f.run() == p
    pos, = mall.compact_cell_machine_positions(f.claim.allocation)
    assert all((a['name'], a['x'], a['y']) == (tier, *pos) for a in f.seen)


def test_control_still_checks_catalog_tier(cell):
    f = cell()
    f.session.paid_mall_hardware_enabled = False
    assert not f.run().released_hardware and [a['name'] for a in f.seen] == [AM2]


@pytest.mark.parametrize('bad', ['episode', 'other_world', 'sequence', 'owner', 'missing', 'duplicate', 'failed',
                                 'scope', 'phase', 'side', 'tier', 'bill', 'remove', 'ambiguous'])
def test_no_alternate_tier_credit_on_unbound_submission(cell, bad):
    f = cell()
    e = f.entry
    machine = next(a for a in f.plan['phases'][0]['actions'] if a['entity'] == AM1)
    if bad == 'episode': f.session.invocations.episode_id = 'different'
    if bad == 'other_world': f.session.invocations.directory = f.so.parents[1] / 'sibling' / 'script-output' / 'book'
    if bad == 'sequence': e['paired_mall']['sequence'] += 1
    if bad == 'owner': e['paired_mall']['owner'] = 'another'
    if bad == 'missing': f.entries.clear()
    if bad == 'duplicate': f.entries.append(e)
    if bad == 'failed': e['report']['failed_placements'] = 1
    if bad == 'scope': f.plan['surface'] = 'other'
    if bad == 'phase': f.plan['phases'][0]['name'] += '_other'
    if bad == 'side': machine['position']['x'] += 6
    if bad == 'tier': machine['entity'] = AM2
    if bad == 'bill': f.plan['phases'][0]['actions'].pop()
    if bad == 'remove': machine['action_type'] = 'remove_entity'
    if bad == 'ambiguous':
        p = f.ledger.projects[OWNER]
        f.ledger.projects[OWNER] = replace(p, required={**p.required, AM2: 1})
    assert not f.run().released_hardware and not f.seen


def test_revised_claim_during_readback_holds(cell, monkeypatch):
    f = cell()
    def revised(*_):
        p = f.ledger.projects[OWNER]
        f.ledger.projects[OWNER] = replace(p, revision=p.revision + 1)
        return f.stock
    monkeypatch.setattr(live_base, 'transferable_items', revised)
    assert not f.run().released_hardware and f.seen
