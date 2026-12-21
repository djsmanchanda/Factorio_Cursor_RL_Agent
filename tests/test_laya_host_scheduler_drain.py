# Path: tests/test_laya_host_scheduler_drain.py | Purpose: Check UPS reductions during long and short host drains.

from tools.laya_host_scheduler import DEFAULTS, choose


def _slow(active):
    return dict(active_slots=active, ups_samples=active, ups_p95=110, ups_p98=90,
                power_profile="performance", temp_c=70, available_gb=10, unstable=[])


def test_growth_cooldown_allows_first_ups_cut_under_manual_ceiling():
    config = dict(DEFAULTS, step=1, manual_target=20, unhealthy_samples=1)
    for prior in ({}, {"settle_reason": "sweet_spot"}, {"settle_reason": "thermal"}):
        state = dict(target=10, mode="performance", settle_until=9999, **prior)
        assert choose(config, state, _slow(10), now=100)[:2] == (9, "unhealthy")
        assert choose(config, state, _slow(9), now=160)[:2] == (9, "settling")


def test_low_ups_cannot_stack_cuts_while_the_same_worlds_drain():
    config = dict(DEFAULTS, step=1, unhealthy_samples=2, window_seconds=180, settle_windows=4)
    state = {"target": 16, "mode": "performance"}
    slow = _slow(16)
    assert choose(config, state, slow, now=100)[:2] == (16, "unhealthy_pending")
    assert choose(config, state, slow, now=160)[:2] == (15, "unhealthy")
    # Finishes can take longer than the entire settling period.
    for now in range(220, 1001, 60):
        assert choose(config, state, slow, now=now)[0] == 15
    assert state["settle_until"] == 880
    slow = _slow(15)
    assert choose(config, state, slow, now=1060)[:2] == (15, "unhealthy_pending")
    assert choose(config, state, slow, now=1120)[:2] == (14, "unhealthy")


def test_low_ups_waits_for_settling_but_safety_caps_still_apply():
    config = dict(DEFAULTS, step=1, unhealthy_samples=1, window_seconds=60, settle_windows=2)
    state = {"target": 12, "mode": "performance"}
    assert choose(config, state, _slow(12), now=100)[0] == 11
    slow = _slow(11)
    assert choose(config, state, slow, now=160)[:2] == (11, "settling")
    for changes, expected in [
        ({"temp_c": 97}, (9, "thermal_hard")),
        ({"available_gb": 1}, (10, "memory")),
        ({"unstable": ["world"]}, (10, "runner_unstable")),
    ]:
        assert choose(config, state.copy(), dict(slow, **changes), now=170)[:2] == expected
    assert choose(config, state, slow, now=220)[:2] == (10, "unhealthy")
