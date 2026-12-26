# Path: tests/test_retirement_storage.py | Purpose: Stage only funded central storage and require new room evidence before teardown.
from types import SimpleNamespace

import pytest

from orchestrator import construction_coverage, live_base, recoverable_retirement as retirement, retirement_storage as storage
from orchestrator.parts_mall import MaterialShortage
from orchestrator.power_district import append_plan_reservation
from orchestrator.session_config import OperationSessionConfig, use_session_config
from orchestrator.work_state import WorkStateSignal
from tests.test_teardown_storage_room import Client, _bridge, _plan

TARGET = (-298.5, -0.5)
CHEST = 'passive-provider-chest'


@pytest.fixture
def world(monkeypatch, tmp_path):
    orders, builds = [], []
    bridge = _bridge(orders)
    bridge.episode_id = 'discovery'
    bridge.operation_invocations = SimpleNamespace(episode_id=bridge.episode_id)
    bridge.script_output = tmp_path
    bridge.storage_reference = (0, 0)
    w = SimpleNamespace(client=Client(), bridge=bridge, builds=builds, orders=orders,
                        room=(49, 15), present=True)
    monkeypatch.setattr(live_base, 'entity_signatures_at',
                        lambda *_: {TARGET: {'name': CHEST if w.present else 'NONE'}})
    monkeypatch.setattr(live_base, 'teardown_storage_room', lambda *_: w.room)
    monkeypatch.setattr(live_base, 'transferable_items', lambda *_: {})
    monkeypatch.setattr(construction_coverage, '_submit', lambda *a, **kw: builds.append((a[3], kw)))
    monkeypatch.setattr(retirement, 'load_json', lambda r: r)
    w.retire = lambda: retirement.retire_entities_via_bots(
        w.client, bridge, 'nauvis', 'player', _plan((CHEST, *TARGET)), 'seed', print,
        require_storage_room=True, await_completion=False)
    with use_session_config(OperationSessionConfig(central_storage=True)):
        yield w


def test_funded_ghost_does_not_unlock_provider_until_new_readback(world):
    w = world
    w.client.reply = '{"pad":1,"slot":0,"stock":1}'
    with pytest.raises(WorkStateSignal) as built:
        w.retire()
    assert built.value.state == 'constructing' and not w.orders
    (plan, kwargs), = w.builds
    assert kwargs == {'require_funded': True, 'preserve_poles': True}
    assert len(plan['reserved_tiles']) == 4
    assert plan['phases'][0]['actions'] == [
        {'action_type': 'place_ghost', 'entity': 'storage-chest', 'position': {'x': -0.5, 'y': -0.5}}]
    w.client.reply = 'pending'
    with pytest.raises(retirement.RecoverableRetirementStorageWait):
        w.retire()
    assert len(w.builds) == 1 and not w.orders
    w.room = (49, 63)
    with pytest.raises(retirement.RecoverableRetirementPending):
        w.retire()
    assert len(w.orders) == 1 and w.orders[0]['actions'][0]['name'] == CHEST
    w.present = False
    assert w.retire() == 0 and len(w.orders) == 1


def test_unfunded_storage_surfaces_a_finite_craft_in_the_ops_menu(world):
    from training.laya_ops_runner import compile_options
    world.client.reply = '{"pad":1,"slot":0,"stock":0}'
    with pytest.raises(MaterialShortage) as exc:
        world.retire()
    assert not world.orders and not world.builds
    assert exc.value.required == {'storage-chest': 1}
    history = [dict(operation='mall_slot', params={'item': 'iron-gear-wheel'}, ok=True),
               dict(operation='retire_starter', params={'recipe': 'iron-plate'}, ok=False,
                    code=exc.value.code, details=exc.value.details, stock_at={})]
    menu = compile_options({'needs': []}, history, recipes={'storage-chest': dict(
        product_amount=1, ingredients=[{'name': 'steel-chest', 'amount': 1}])}, stock={'steel-chest': 1})
    assert any(o['option_id'] == 'op.produce.storage-chest' and o['params']['stock_target'] == 1
               for o in menu['options'])


@pytest.mark.parametrize('reply', ['wait', 'pending', '', 'null', '{"pad":0,"slot":1,"stock":1}'])
def test_unavailable_or_invalid_site_keeps_old_chest(world, reply):
    world.client.reply = reply
    with pytest.raises(retirement.RecoverableRetirementStorageWait):
        world.retire()
    assert not world.orders and not world.builds


def test_unknown_coverage_disabled_or_different_episode_never_stages(world):
    with use_session_config(OperationSessionConfig()), pytest.raises(retirement.RecoverableRetirementStorageWait):
        world.retire()
    world.room = None
    with pytest.raises(retirement.RecoverableRetirementStorageWait):
        world.retire()
    world.room = (49, 15)
    world.bridge.operation_invocations.episode_id = 'other'
    with pytest.raises(retirement.RecoverableRetirementStorageWait):
        world.retire()
    assert not world.client.commands and not world.orders and not world.builds


def test_storage_pad_reuses_own_claim_but_never_another_district(world):
    b = world.bridge
    plan = {'reserved_tiles': [[0, 0]]}
    append_plan_reservation(b.script_output, 'central_retirement_storage', plan)
    assert storage._pads(b.storage_reference, storage._reserved(b))[0] == (-1, -1)
    append_plan_reservation(b.script_output, 'lab_feed', plan)
    assert (-1, -1) not in storage._pads(b.storage_reference, storage._reserved(b))
    assert (-1, -1) not in storage._pads((0, 0), {(-2, -2)})


def test_storage_variant_changes_only_expansion():
    from dataclasses import replace
    from training.laya_clean_runner import ROOT
    from training.laya_variants import apply, load_variant
    folder = ROOT / 'docs/rl/laya_variants'
    settings, policy, runtime = apply(load_variant(folder / 'ops-steel-central-storage.json'))
    assert settings.ops_central_storage
    assert (replace(settings, ops_central_storage=False), policy, runtime) == apply(
        load_variant(folder / 'ops-steel-storage-proven-teardown.json'))
