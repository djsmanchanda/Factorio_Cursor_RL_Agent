# Path: tests/test_science_provider_cap.py | Purpose: Keep science tap stock bounded across power waits and mall fallback.
from types import SimpleNamespace

import pytest

from orchestrator import construction_coverage, dedicated_science as science, foundation_plate_trunks
from orchestrator.work_state import WorkStateSignal


@pytest.fixture
def tap(monkeypatch):
    trace = []
    session = SimpleNamespace(client=object(), bridge=SimpleNamespace(), emit=trace.append)
    row = {'ports': {'inserter': [0.5, 0.5, 'north']}, 'logistic_side': 'west', 'logistic_target': 7}
    arm = {'found': True, 'status': 'no_power', 'deconstructing': False,
           'pickup_position': {'x': 0.5, 'y': 0.5}, 'drop_position': {'x': -1.5, 'y': 0.5}}
    chest = {'found': True, 'unit': 77, 'inventory_bar': 49, 'inventory_slots': 48, 'deconstructing': False}
    for name in ('_district_reserved_tiles', 'owned_feedstock_power_tiles'):
        monkeypatch.setattr(science, name, lambda *_: set())
    for name in ('_claimed_actions', '_expansion_apron_actions'):
        monkeypatch.setattr(science, name, lambda *_: [])
    monkeypatch.setattr(construction_coverage, 'ensure_logistic_coverage', lambda *a, **kw: None)
    monkeypatch.setattr(foundation_plate_trunks, '_install', lambda *a, **kw: None)
    monkeypatch.setattr(science.live_base, 'plan_entity_health', lambda *_: {'entities': [arm, chest]})
    monkeypatch.setattr(science, 'extend_power', lambda *a, **kw: trace.append('power'))
    reply = {'ok': True, 'tick': 500, 'failed_placements': 0, 'recipe_failures': 0}

    def submit(client, bridge, surface, plan, owner, emit, **kwargs):
        assert kwargs == {'require_funded': True, 'max_retries': 0}
        action, = plan['phases'][0]['actions']
        assert action['action_type'] == 'configure_entity' and action['inventory_limit']['count'] == 7
        assert action['configuration_preconditions'] == {'unit_number': 77}
        trace.append('cap')
        return reply

    monkeypatch.setattr(science, '_submit', submit)
    return session, row, arm, chest, reply, trace


@pytest.mark.parametrize('enabled,status,expected', [(False, 'no_power', ['power']), (True, 'no_power', ['cap', 'power']),
                                                       (True, 'low_power', ['cap', 'power'])])
def test_early_cap_keeps_power_wait(tap, enabled, status, expected):
    session, row, arm, _, _, trace = tap
    session.provider_cap_before_power_enabled = enabled
    arm['status'] = status
    with pytest.raises(WorkStateSignal) as error:
        science._provider_tap(session, 'electronic-circuit', row, {'rows': {}})
    assert error.value.code == 'dedicated_science_power' and trace == expected
    assert 'logistic_delivery_unit' not in row


def test_provider_cap_refuses_uncertain_readback_and_does_not_power_rejected_configuration(tap):
    session, row, arm, chest, reply, trace = tap
    session.provider_cap_before_power_enabled = True
    for change in ({'deconstructing': True}, {'unit': None}, {'unit': 0}):
        initial = chest.copy()
        chest.update(change)
        with pytest.raises(WorkStateSignal) as error:
            science._provider_tap(session, 'electronic-circuit', row, {'rows': {}})
        assert error.value.code == 'dedicated_science_readback_required' and not trace
        chest.update(initial)
    reply['ok'] = False
    with pytest.raises(WorkStateSignal) as error:
        science._provider_tap(session, 'electronic-circuit', row, {'rows': {}})
    assert error.value.code == 'dedicated_science_readback_required' and trace == ['cap']
