# Path: tests/test_mall_cap_ownership.py | Purpose: Do not rewire a guarded donor just because it temporarily makes a capped item.
from dataclasses import asdict
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab, live_base
from orchestrator.mall_bootstrap import MallBootstrapLoan
from orchestrator.mall_donor_gate import guarded_borrowers
from orchestrator.operation_session import DeterministicSession
from orchestrator.session_config import OperationSessionConfig, use_session_config
from training.laya_variants import apply, load_variant

pytestmark = pytest.mark.deterministic
SCOPE = 'nauvis', 'player'
ITEM = 'copper-cable'
DONOR = MallBootstrapLoan('transport-belt', 'medium-electric-pole', 21, 'left', (6.5, 1.5), ITEM,
                          donor_receipt='d' * 32 + '.0').starting_step(ITEM, 18, 411, 9, 0)
LEFT, RIGHT = DONOR.machine_position, (9.5, 1.5)
CONTROL = OperationSessionConfig(mall_donor_gate=True)
ON = OperationSessionConfig(mall_donor_gate=True, mall_cap_ownership=True)


def test_ownership_is_an_independent_default_off_contrast():
    path = Path(__file__).resolve().parents[1] / 'docs/rl/laya_variants'
    control, *base = apply(load_variant(path / 'ops-mall-donor-gate.json'))
    treatment, *other = apply(load_variant(path / 'ops-mall-cap-ownership.json'))
    assert base == other and control.ops_mall_donor_gate and not control.ops_mall_cap_ownership
    assert asdict(treatment) == dict(asdict(control), ops_mall_cap_ownership=True)
    session = DeterministicSession.__new__(DeterministicSession)
    assert not session.config.mall_cap_ownership
    session.mall_cap_ownership_enabled = treatment.ops_mall_cap_ownership
    assert session.config.mall_cap_ownership


def response(*, group=DONOR.group, state='active', **changes):
    row = (f'{group}|6.5|1.5|assembling-machine-1,{ITEM},84|assembling-machine-1,{ITEM},85|{state}|100')
    data = dict(surface='nauvis', force='player', surface_index=1, force_index=1, tick=110, count=1, rows=row)
    return json.dumps({**data, **changes})


@pytest.fixture
def refresh(monkeypatch):
    receipts, messages, reads = [], [], []
    monkeypatch.setattr(ab, '_MALL_REFRESH_SIGNATURES', set())
    monkeypatch.setattr(live_base, 'find_assembler_lines', lambda *_: {ITEM: (LEFT, RIGHT)})
    monkeypatch.setattr(live_base, 'entity_names_at', lambda *args: {p: 'assembling-machine-1' for p in args[-1]})
    monkeypatch.setattr(ab, '_paired_mall_providers',
                        lambda client, surface, built: [(p, DONOR.provider_position) for p in built])
    monkeypatch.setattr(ab, '_submit', lambda *args: receipts.append(args[3]['phases'][0]['actions']))

    def run(raw, config=ON):
        def command(cmd):
            reads.append(cmd)
            assert cmd.startswith('/sc ') and 'get_logistic_sections' in cmd
            return raw
        with use_session_config(config):
            ab.refresh_feedstock_chest_caps(SimpleNamespace(command=command), None, *SCOPE, messages.append)

    return run, receipts, messages, reads


@pytest.mark.parametrize('state', ['active', 'releasing'])
def test_only_guarded_half_skipped_until_its_tag_disappears(refresh, state):
    run, receipts, messages, _ = refresh
    run(response(state=state))
    run(response(state=state))
    [[twin]] = receipts
    assert twin['position'] == {'x': RIGHT[0], 'y': RIGHT[1]} and 'chest_gate' in twin
    assert any('tick=110' in m and 'unit=84 ' in m and DONOR.donor_receipt in m for m in messages)
    run(response(count=0, rows=''))
    assert len(receipts) == 2 and len(receipts[1]) == 2
    assert all('clear_chest_gate' not in a for a in receipts[1])


def test_default_no_extra_read_and_ordinary_anchor_loan_unaffected(refresh):
    run, receipts, _, reads = refresh
    run(None, CONTROL)
    assert not reads and len(receipts[0]) == 2
    run(response(group=DONOR.group.partition('~g')[0]))
    assert len(reads) == 1 and len(receipts) == 1


@pytest.mark.parametrize('raw', ['', '{}', response(count=0), response(group=DONOR.group + 'oops'),
                                 response(surface='other'), response(tick=-1), response(rows='')],
                         ids=['no-reply', 'empty', 'count', 'marker', 'foreign', 'time', 'truncated'])
def test_unsafe_ownership_survey_cannot_trigger_or_cache_any_write(refresh, raw):
    run, receipts, _, _ = refresh
    with pytest.raises(ab.ProductionPrerequisiteDeferred) as error:
        run(raw)
    assert error.value.code == 'mall_cap_ownership_unknown' and not receipts and not ab._MALL_REFRESH_SIGNATURES
    run(response())
    assert len(receipts) == 1


@pytest.mark.lua
def test_unavailable_requester_sections_are_not_an_empty_survey():
    lua = pytest.importorskip('lupa.lua52').LuaRuntime()
    lua.execute('''
        game={tick=111,surfaces={nauvis={name='nauvis',index=1}},forces={player={name='player',index=1}}}
        rcon={print=function(v) answer=v end}
        helpers={table_to_json=function(t) return encode(t) end}
        local chest={get_logistic_sections=function() error('unavailable') end}
        game.surfaces.nauvis.find_entities_filtered=function() return {chest} end
    ''')
    lua.globals().encode = lambda t: json.dumps(dict(t.items()))

    def command(text):
        lua.execute(text.removeprefix('/sc '))
        return lua.globals().answer

    with pytest.raises(ValueError):
        guarded_borrowers(SimpleNamespace(command=command), *SCOPE)
