# Path: tests/test_mall_slot_budget.py | Purpose: One slot-budget observation serves admission (conservative on failed telemetry) and economics (unknown stays unknown).
import itertools

import pytest

from orchestrator import autonomous_builder as ab
from orchestrator.operation_session import DeterministicSession

S, F = "nauvis", "player"


class TelemetryDown(Exception):
    pass


def _fact(log: list, name: str, value):
    def read(*_args):
        log.append(name)
        if value == "raise":
            raise TelemetryDown(name)
        return value
    return read


def _world(monkeypatch, *, independent=False, advanced=False, delivered=False, dense=False, lever=False):
    log: list[str] = []
    monkeypatch.setattr(ab, "_independent_mall_ready", _fact(log, "independent", independent))
    monkeypatch.setattr(ab, "_production_started", _fact(log, "advanced", advanced))
    monkeypatch.setattr(ab, "_completed_ac_bootstrap_loan", _fact(log, "delivered", delivered))
    monkeypatch.setattr(ab, "_dense_bootstrap_mall_enabled", _fact(log, "dense", dense))
    monkeypatch.setattr(ab, "_AC_LOAN_UNLOCKS_MALL_SLOTS", lever)
    return log


@pytest.mark.parametrize("facts,admission,economics", [
    pytest.param({}, 8, (8, False, "bootstrap"), id="pre-ac-8"),
    pytest.param({"dense": True}, 12, (12, False, "bootstrap"), id="dense-12"),
    pytest.param({"advanced": True}, None, (None, True, "bootstrap"), id="standing-ac-unlimited"),
    pytest.param({"independent": True}, None, (None, True, "demand"), id="independent-mall-unlimited"),
    pytest.param({"delivered": True, "lever": True}, None, (None, True, "bootstrap"), id="ac-loan-lever-on"),
    pytest.param({"delivered": True}, 8, (8, False, "bootstrap"), id="ac-loan-lever-off"),
    pytest.param({"advanced": "raise"}, 8, (None, None, "bootstrap"), id="ac-telemetry-failed"),
    pytest.param({"independent": "raise"}, 8, (None, None, None), id="mall-telemetry-failed"),
])
def test_admission_and_economics_read_one_budget(monkeypatch, facts, admission, economics):
    lever = facts.get("lever", False)
    _world(monkeypatch, **{name: value for name, value in facts.items() if name != "lever"})
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", None)
    monkeypatch.setattr(ab, "mall_slot_count", lambda *_a: 5)
    monkeypatch.setattr(ab, "mall_demand_slot_count", lambda *_a: 5)
    session = DeterministicSession.__new__(DeterministicSession)
    session.client, session.reference_point = object(), (0.0, 0.0)
    session.ac_loan_unlocks_slots_enabled = lever

    with pytest.MonkeyPatch.context() as admission_world:
        admission_world.setattr(ab, "_AC_LOAN_UNLOCKS_MALL_SLOTS", lever)  # deterministic run(): module lever
        assert ab._bootstrap_mall_slot_limit(object(), S, F) == admission
    slots = session.economics()["slots"]
    assert (slots["capacity"], slots["unlimited"], slots["scope"]) == economics
    # Occupancy is surveyed whenever the scope is known; free slots only against a known cap.
    assert slots["occupied"] == (None if economics[2] is None else 5)
    assert slots["free"] == (None if economics[0] is None else economics[0] - 5)


def _head_admission(client):
    """``_bootstrap_mall_slot_limit`` at HEAD ff337f12 (oracle)."""
    try:
        if ab._independent_mall_ready(client, S, F):
            return None
    except Exception:
        pass
    try:
        advanced_started = ab._production_started(client, S, F, "advanced-circuit")
    except Exception:
        advanced_started = False
    if advanced_started:
        return None
    if ab._AC_LOAN_UNLOCKS_MALL_SLOTS and ab._completed_ac_bootstrap_loan(client, S, F):
        return None
    if ab._dense_bootstrap_mall_enabled(client, S, F):
        return ab.DEMAND_MALL_SLOT_TARGET
    return ab._PRE_ADVANCED_CIRCUIT_MALL_SLOT_TARGET


def _head_economics(client):
    """``DeterministicSession.economics`` slot block at HEAD ff337f12 (oracle)."""
    capacity = unlimited = scope = independent = None
    try:
        independent = ab._independent_mall_ready(client, S, F)
        scope = "demand" if independent else "bootstrap"
        advanced = independent or ab._production_started(client, S, F, "advanced-circuit") or (
            ab._AC_LOAN_UNLOCKS_MALL_SLOTS and ab._completed_ac_bootstrap_loan(client, S, F))
        capacity = (None if advanced else ab.DEMAND_MALL_SLOT_TARGET
                    if ab._dense_bootstrap_mall_enabled(client, S, F) else ab._PRE_ADVANCED_CIRCUIT_MALL_SLOT_TARGET)
        unlimited = bool(advanced)
    except Exception:
        pass
    return capacity, unlimited, scope, independent


def _outcome(read):
    try:
        return read()
    except TelemetryDown as error:
        return ("raised", str(error))


def test_budget_matches_head_admission_and_economics_for_every_fact_combination(monkeypatch):
    for independent, advanced, lever, delivered, dense in itertools.product(
            (False, True, "raise"), (False, True, "raise"), (False, True), (False, True), (False, True, "raise")):
        log = _world(monkeypatch, independent=independent, advanced=advanced, delivered=delivered,
                     dense=dense, lever=lever)
        case = (independent, advanced, lever, delivered, dense)

        head = _outcome(lambda: _head_admission(object()))
        head_calls = list(log)
        log.clear()
        assert _outcome(lambda: ab._bootstrap_mall_slot_limit(object(), S, F)) == head, case
        assert log == head_calls, case

        log.clear()
        head = _head_economics(object())
        head_calls = list(log)
        log.clear()
        budget = ab.observe_mall_slot_budget(object(), S, F, conservative=False)
        scope = None if budget.independent is None else "demand" if budget.independent else "bootstrap"
        assert (budget.cap, budget.unlimited, scope, budget.independent) == head, case
        assert log == head_calls, case
