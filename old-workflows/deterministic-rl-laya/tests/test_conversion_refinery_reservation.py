# Path: tests/test_conversion_refinery_reservation.py | Purpose: auto-sited belt conversion lines avoid scoped refinery_growth reservations.
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab
from orchestrator.bootstrap_district import BootstrapDistrictLedger


class _Planner:
    def generate_line_layout(self, *args, **kwargs):
        return {"phases": [{"actions": [
            {"entity": "assembling-machine-2", "position": {"x": -2.5, "y": -1.5}},
            {"entity": "transport-belt", "position": {"x": 3.5, "y": 2.5}},
        ]}]}


def _ledger(tiles, *, surface="nauvis", force="player", episode="ep"):
    state = SimpleNamespace(
        episode_id=episode, surface=surface, force=force, recipe="iron-plate",
        reservations={"refinery_growth": frozenset(tiles)},
    )
    return SimpleNamespace(episode_id=episode, surface=surface, force=force, states=lambda: (state,))


@pytest.fixture
def calls(monkeypatch):
    seen = {"single": [], "multi": []}
    monkeypatch.setattr(ab.live_base, "find_clear_area",
                        lambda *a, **k: seen["single"].append(k) or (10.0, 20.0))

    def multi(client, surface, near, w, h, **k):
        seen["multi"].append(k)
        return {near[0]: seen.get("multi_result", (30.0, 40.0)) if len(seen["multi"]) > seen.get("fail_first", 0) else None}
    monkeypatch.setattr(ab.live_base, "find_clear_areas", multi)
    return seen


def _origin(avoid=True, placement=None):
    return ab._conversion_origin(
        None, "nauvis", "player", "productivity-module", _Planner(), 2, (0.0, 0.0),
        placement, "transport-belt", "inserter", "east", lambda _m: None,
        layout_options={}, refinery_reservation_episode="ep" if avoid else None,
    )


def test_no_ledger_keeps_ordinary_search(monkeypatch, calls):
    monkeypatch.setattr(ab, "_BOOTSTRAP_DISTRICT_LEDGER", None)
    assert _origin() == (10 + 4, 20 + 3)
    assert calls["single"] and not calls["multi"]


def test_scoped_reservation_is_avoided_with_inserter_keepout(monkeypatch, calls):
    monkeypatch.setattr(ab, "_BOOTSTRAP_DISTRICT_LEDGER", _ledger({(-12, -17)}))
    assert _origin() == (30 + 4, 40 + 3)
    reserved = calls["multi"][0]["reserved_tiles"]
    assert {(-13, -18), (-12, -17), (-11, -16)} <= reserved and (-10, -17) not in reserved
    assert calls["multi"][0]["avoid_resources"] and not calls["single"]


@pytest.mark.parametrize("ledger", [
    _ledger({(1, 1)}, force="enemy"), _ledger({(1, 1)}, surface="other"),
    _ledger({(1, 1)}, episode="old"), _ledger(set()),
])
def test_unscoped_or_empty_reservations_keep_ordinary_search(monkeypatch, calls, ledger):
    monkeypatch.setattr(ab, "_BOOTSTRAP_DISTRICT_LEDGER", ledger)
    assert _origin() == (14, 23) and not calls["multi"]


def test_other_routes_and_explicit_origin_unchanged(monkeypatch, calls):
    monkeypatch.setattr(ab, "_BOOTSTRAP_DISTRICT_LEDGER", _ledger({(0, 0)}))
    assert _origin(avoid=False) == (14, 23) and not calls["multi"]
    assert _origin(placement=(5.4, 6.6)) == (5, 7) and len(calls["single"]) == 1


def test_malformed_reservation_fails_closed(tmp_path, monkeypatch, calls):
    ledger = BootstrapDistrictLedger(tmp_path / "script-output", episode_id="ep",
                                     surface="nauvis", force="player", bootstrap_profile="test")
    ledger.root.mkdir(parents=True)
    (ledger.root / "district.json").write_text("{", encoding="utf-8")
    monkeypatch.setattr(ab, "_BOOTSTRAP_DISTRICT_LEDGER", ledger)
    with pytest.raises(ab.StuckError, match="Malformed") as error:
        _origin()
    assert error.value.code == "bootstrap_lifecycle_conflict"
    assert not calls["single"] and not calls["multi"]


def test_bounded_fallback_then_fail_safe(monkeypatch, calls):
    monkeypatch.setattr(ab, "_BOOTSTRAP_DISTRICT_LEDGER", _ledger({(0, 0)}))
    calls["fail_first"] = 1
    assert _origin() == (34, 43)
    assert calls["multi"][1]["step"] == ab._RESERVED_FALLBACK_STEP
    calls["multi"].clear()
    calls["fail_first"] = 2
    with pytest.raises(ab.StuckError, match="outside reserved refinery growth"):
        _origin()
    assert len(calls["multi"]) == 2 and not calls["single"]
