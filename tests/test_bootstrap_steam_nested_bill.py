# Path: tests/test_bootstrap_steam_nested_bill.py
# Purpose: A steam unit prepared by a nested coal-mine power top-up keeps its exact bill visible to the outer pass.

from __future__ import annotations

from types import SimpleNamespace

import pytest

from orchestrator import bootstrap_steam_power as steam
from orchestrator import autonomous_builder, chemical_survey, live_base, stage_chemical
from orchestrator.parts_mall import MaterialShortage

pytestmark = pytest.mark.deterministic

# Wave 29 steam_fuel s99607 decision 97: coal source and shoreline of the prepared unit.
COAL_SOURCE = (127.5, 61.5)
SHORE = {"position": [-26.5, 25.5], "direction": "east"}
BILL = {"boiler": 1, "offshore-pump": 1, "steam-engine": 2}


@pytest.fixture
def world(monkeypatch, tmp_path):
    world = SimpleNamespace(submits=[], nested=[], fund=False, log=[])
    world.bridge = SimpleNamespace(script_output=tmp_path, episode_id="laya-C0-frontier_capture-s99605")

    def advance():
        return steam._advance_steam_unit(SimpleNamespace(command=None), world.bridge, "nauvis", "player", (73.0, 49.0), world.log.append)

    def submit(_client, _bridge, _surface, plan, project_id, *_a, require_funded, **_k):
        assert require_funded  # the guarded funding check stays on the resubmission
        world.submits.append(steam._plan_sha256(plan))
        if not world.fund:
            raise MaterialShortage(project_id, BILL, {})

    def coal_mine_bring_up(*_a):
        # entity_power -> extend_power(top_up_generation=True) -> nested steam pass,
        # whose failure the power bridge treats as an opportunistic top-up skip.
        try:
            world.nested.append(advance())
        except Exception as error:  # mirrors construction_coverage's SOLAR TOP-UP catch
            world.nested.append(error)
        return world.coal_after_bring_up

    monkeypatch.setattr(live_base, "network_firm_generation_kw", lambda *_a: 10000.0)
    monkeypatch.setattr(live_base, "construction_entity_states",
                        lambda _c, _s, _f, expected: {key: "pending" for key in expected})
    monkeypatch.setattr(steam, "recent_consumption_kw", lambda *_a: 8934.79)
    monkeypatch.setattr(steam, "_retire_if_solar_is_ready", lambda *_a: False)
    monkeypatch.setattr(steam, "preflight_ingredient_transport", lambda *_a, **_k: ([], "transport-belt"))
    monkeypatch.setattr(chemical_survey, "nearest_offshore_pump_site", lambda *_a, **_k: dict(SHORE))
    monkeypatch.setattr(autonomous_builder, "_submit", submit)
    calls = iter([coal_mine_bring_up])
    monkeypatch.setattr(stage_chemical, "ensure_coal_mine",
                        lambda *a: next(calls, lambda *_a: COAL_SOURCE)(*a))
    world.advance = advance
    world.coal_after_bring_up = None
    return world


def test_nested_shortage_reaches_the_outer_pass_with_the_same_bill(world) -> None:
    with pytest.raises(MaterialShortage) as raised:
        world.advance()

    assert isinstance(world.nested[0], MaterialShortage)  # swallowed as a top-up skip
    assert raised.value.required == BILL
    assert raised.value.details["coal_source"] == list(COAL_SOURCE)
    assert raised.value.details["deficit_kw"] == pytest.approx(1168.4877955)
    # The outer pass re-funds the nested unit's exact plan instead of reporting a coal wait.
    assert len(set(world.submits)) == 1 and len(world.submits) == 2
    assert not any("coal mine construction is in flight" in line for line in world.log)


def test_outer_pass_never_replans_over_a_nested_submission(world) -> None:
    world.fund = True
    world.coal_after_bring_up = COAL_SOURCE

    result = world.advance()

    assert world.nested[0]["code"] == "submitted"
    assert result["code"] == "infrastructure_construction_wait"
    assert len(world.submits) == 1
    saved = steam._load_state(world.bridge.script_output, "nauvis", "player",
                              episode_id=world.bridge.episode_id)
    assert saved["lifecycle"] == "submitted" and saved["plan_sha256"] == world.submits[0]


def test_outer_top_up_queues_the_nested_bill_and_keeps_going(world) -> None:
    targets: dict[str, int] = {}
    client = SimpleNamespace(command=None)  # a live-shaped client; telemetry is stubbed

    assert autonomous_builder._top_up_solar_generation(
        client, world.bridge, "nauvis", "player", (73.0, 49.0), world.log.append,
        ensure_main_connection=False, mall_targets=targets,
    ) is False
    assert targets == BILL
    assert any(line.startswith("BOOTSTRAP STEAM SUPPLY WAIT") for line in world.log)
