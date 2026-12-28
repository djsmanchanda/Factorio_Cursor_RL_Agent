# Path: tests/test_forge_quality.py | Purpose: Verify separate sorted outputs in the standalone accumulator experiment.
import shutil

import pytest

from tests.support.forge_ops import ROOT, load


def check_batches(rows, period=0):
    setup, end = rows[0], rows[-1]
    assert setup['event'] == 'setup' and end['event'] == 'end'
    assert setup['lines'] == end['finished'] == 16
    assert setup.get('battery_period', 0) == period
    assert setup['crafts'] == 264
    capacity = setup['joules']
    target = capacity['normal'] * 286
    assert capacity['normal'] < capacity['uncommon'] < capacity['rare']
    for arm in ('empty', 'speed-module', 'quality-module', 'quality-module-2'):
        upgraded = 0
        for trial in range(1, 5):
            bank, batch = [r for r in rows if r.get('arm') == arm and r['trial'] == trial]
            assert (bank['event'], batch['event']) == ('bank', 'batch')
            assert 0 < bank['tick'] <= batch['tick'] and bank['joules'] >= target
            for r in (bank, batch):
                assert sum(r['counts'].values()) == r['items']
                assert sum(capacity[k] * n for k, n in r['counts'].items()) == r['joules']
            assert batch['items'] == 396
            assert batch['tick'] >= (setup['crafts'] - 1) * period
            if not arm.startswith('quality-module'):
                assert bank['tick'] >= 190 * period
            upgraded += batch['items'] - batch['counts']['normal']
        assert (upgraded > 0) == arm.startswith('quality-module')


@pytest.mark.slow
@pytest.mark.parametrize('period', [0, 600])
def test_quality_bank(tmp_path, period):
    forge = load('forge')
    if not (forge.LAB / 'runtime/bin/x64/factorio').exists():
        pytest.skip('requires Forge Operations')
    mod = tmp_path / 'mod'
    mod.mkdir()
    shutil.copy(ROOT / 'forge/belt/info.json', mod)
    shutil.copy(ROOT / 'tests/forge_quality_control.lua', mod / 'control.lua')
    cfg = {'map': 'rich-4', 'max_ticks': 165000 if period else 121000, 'battery_period': period}
    result = forge.run(f'test-quality-bank-{period}', cfg, mod_dir=mod, timeout=180)
    assert not result['error'], result['error']
    check_batches(result['rows'], period)
