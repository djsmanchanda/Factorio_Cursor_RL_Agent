# Path: tests/test_pole_preserving_refinery_growth.py | Purpose: Protect funded cutover, pole ownership, and exact retry behavior.

from dataclasses import replace
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from jsonschema import Draft7Validator

from orchestrator import autonomous_builder as builder, live_base
from orchestrator.bootstrap_district import BootstrapDistrictLedger, BootstrapLifecycleError, REQUIRED_RESERVATION_ROLES
from orchestrator.refinery_state import PolePreservingGrowth, add_owned_power, owned_extra_poles
from orchestrator.refinery_state import infer_refinery_state
from planners.plan_validation import actions
from planners.smelter_block import generate_managed_refinery_plan


pytestmark = pytest.mark.deterministic
ORIGIN = {"origin_x": -61., "origin_y": -10., "variant": "basic", "vertical_mirror": True}
OLD = ("medium-electric-pole", (-48.5, -25.5))


def identity(action):
    return action["entity"], (action["position"]["x"], action["position"]["y"])


def state_for(plan):
    owned = tuple(actions(plan))
    positions = tuple(point for name, point in map(identity, owned) if name == "electric-furnace")
    state = infer_refinery_state("iron-plate", positions, variant="basic", vertical_mirror=True)
    return replace(state, owned_actions=owned)


@pytest.fixture
def expansion():
    old = generate_managed_refinery_plan("iron-plate", 6, **ORIGIN)
    state = state_for(old)
    return state, PolePreservingGrowth.at_tier("nauvis", "player", state, 12)


def test_scope_preserves_only_the_owned_pole_and_carries_its_footprint(expansion):
    state, packet = expansion
    ordinary = tuple(actions(packet.ordinary_delta))
    assert [identity(a) for a in packet.retained] == [OLD]
    assert tuple(actions(packet.delta)) == tuple(a for a in ordinary if not (
        identity(a) == OLD and a["action_type"] == "remove_entity"
    ))
    assert not any(identity(a) == OLD for a in actions(packet.growth) if a["action_type"] == "place_ghost")
    assert packet.cutover["atomic"]
    next_state = state_for(packet.full)
    assert list(map(identity, owned_extra_poles(next_state))) == [OLD]
    full = add_owned_power(generate_managed_refinery_plan("iron-plate", 18, **ORIGIN), owned_extra_poles(next_state))
    assert OLD in set(map(identity, actions(full)))
    with pytest.raises(ValueError, match="Plan collision"):
        add_owned_power(generate_managed_refinery_plan("iron-plate", 48, **ORIGIN), owned_extra_poles(next_state))
    with pytest.raises(ValueError, match="ownership"):
        PolePreservingGrowth.at_tier("nauvis", "player", replace(state, owned_actions=()), 12)


def test_cutover_bills_installed_belts_that_the_packet_retires(expansion, monkeypatch):
    _, packet = expansion
    monkeypatch.setattr(live_base, "_construction_placement_states",
                        lambda *args: ["installed"] * len(args[-1]))
    assert live_base.plan_construction_status(None, "nauvis", "player", packet.cutover)["remaining"] == {}
    exact = live_base.plan_construction_status(None, "nauvis", "player", packet.cutover, after_removals=True)
    assert exact["remaining"] == exact["unplaced"] == {"transport-belt": 2}


def test_retry_reopens_the_same_pole_unit_and_commit_keeps_site(expansion, tmp_path):
    state, packet = expansion
    def open_ledger():
        return BootstrapDistrictLedger(tmp_path / "script-output", episode_id="test",
                                       surface="nauvis", force="player", bootstrap_profile="reduced-v1")

    ledger = open_ledger()
    ledger.record_pioneer("iron-plate", "iron-ore", state.owned_actions)
    ledger.provision(
        "iron-plate", reservations={role: {(0, 0)} for role in REQUIRED_RESERVATION_ROLES},
        replacement_origin=state.origin,
        replacement_provider=state.interfaces.provider, replacement_furnaces=6,
        replacement_actions=state.owned_actions,
    )
    binding = packet.binding(state, {OLD: 714})
    ledger.bind_refinery_growth("iron-plate", binding)
    reopened = open_ledger()
    district = reopened.load("iron-plate")
    assert district.pending_refinery_growth == binding
    schema = Path(__file__).resolve().parents[1] / "schemas/bootstrap_district_state.schema.json"
    Draft7Validator(json.loads(schema.read_text())).validate(json.loads(district.to_json()))
    with pytest.raises(BootstrapLifecycleError, match="different packet or pole identity"):
        reopened.bind_refinery_growth("iron-plate", packet.binding(state, {OLD: 715}))
    upgraded = state_for(packet.full)
    committed = reopened.update_replacement(
        "iron-plate", replacement_provider=upgraded.interfaces.provider, replacement_furnaces=12,
        replacement_actions=upgraded.owned_actions,
    )
    assert committed.pending_refinery_growth is None
    assert OLD in set(map(identity, reopened.load("iron-plate").replacement_actions))
    assert (-49, -26) in reopened.planned_placement_tiles()["iron-plate"]


def test_larger_refusal_binds_and_funds_smaller_standing_tier_before_dispatch(expansion, monkeypatch):
    state, expected = expansion
    order = []
    district = SimpleNamespace(
        surface="nauvis", force="player", replacement_origin=state.origin,
        replacement_actions=state.owned_actions, replacement_furnaces=6,
        transport_actions=(object(),), transport_source=(53.5, -8.5),
    )
    monkeypatch.setattr(builder, "_bootstrap_state", lambda _: district)
    monkeypatch.setattr(builder, "_POLE_PRESERVING_IRON_GROWTH_ENABLED", True)
    monkeypatch.setattr(builder, "_standing_iron_drills", lambda *args: 12)
    monkeypatch.setattr(builder, "assert_refinery_removals_owned", lambda *args: order.append("owner"))
    monkeypatch.setattr(builder, "_plate_expansion_foundation", lambda *args, **kwargs: None)
    monkeypatch.setattr(builder, "live_refinery_placements", lambda *args: set())
    monkeypatch.setattr(PolePreservingGrowth, "check_retention_tile", lambda *args: None)
    monkeypatch.setattr(PolePreservingGrowth, "check_power", lambda *args, **kwargs: {OLD: 714})
    monkeypatch.setattr(PolePreservingGrowth, "check_site", lambda *args: order.append("site"))
    monkeypatch.setattr(PolePreservingGrowth, "check_funding", lambda *args: order.append("preview"))

    def fund(*args, **kwargs):
        assert args[3] == expected.cutover and args[-1] is True
        assert kwargs == {"after_removals": True}
        order.append("provision")

    def bind(recipe, binding):
        assert recipe == state.recipe and binding == expected.binding(state, {OLD: 714})
        order.append("bind")

    def extend(*args, bound_growth):
        assert bound_growth == expected
        order.append("dispatch")
        return (-33.5, -24.5)

    monkeypatch.setattr(builder, "assert_affordable", fund)
    monkeypatch.setattr(builder, "_BOOTSTRAP_DISTRICT_LEDGER", SimpleNamespace(bind_refinery_growth=bind))
    monkeypatch.setattr(builder, "_extend_plate_smelter", extend)
    error = builder.StuckError(
        "installed poles", code="managed_extension_infrastructure_conflict",
        details={"blockers": [{"entity": "big-electric-pole"}]},
    )
    assert builder._try_smaller_iron_refinery(
        object(), object(), "nauvis", "player", state,
        SimpleNamespace(mining_productivity_bonus=0.), 18, (), error, lambda _: None,
    ) == (-33.5, -24.5)
    assert order == ["owner", "site", "preview", "provision", "bind", "dispatch"]


@pytest.mark.parametrize("resume", [False, True])
@pytest.mark.parametrize("retained_unit", [714, 715])
def test_cutover_commits_only_after_same_pole_readback(expansion, monkeypatch, resume, retained_unit):
    state, packet = expansion
    district = SimpleNamespace(pending_refinery_growth=packet.binding(state, {OLD: 714}))
    receipt = {"plan": packet.cutover, "report": {
        "ok": True, "tick": 528861, "failed_placements": 0, "recipe_failures": 0,
    }}
    bridge = SimpleNamespace(operation_invocations=SimpleNamespace(returned_plans=lambda **_: [receipt]))
    submissions = []
    committed = []
    removal_checks = []
    monkeypatch.setattr(builder, "_bootstrap_state", lambda _: district)
    monkeypatch.setattr(builder, "_committed_refinery_state", lambda _recipe, observed, _target: observed)
    monkeypatch.setattr(builder, "assert_refinery_removals_owned", lambda *args: removal_checks.append(args[-1]))
    monkeypatch.setattr(builder, "_prepare_replacement_services", lambda *args: None)
    monkeypatch.setattr(builder, "missing_refinery_placements", lambda *args: [])
    monkeypatch.setattr(builder, "_wait_for_ghosts", lambda *args: 0)
    monkeypatch.setattr(builder, "assert_affordable", lambda *args, **kwargs: None)
    monkeypatch.setattr(builder, "_submit", lambda *args, **kwargs: submissions.append(args[3]))
    monkeypatch.setattr(builder, "_record_bootstrap_replacement", lambda *args: committed.append(args))
    monkeypatch.setattr(builder, "_bring_modular_refinery_up", lambda *args, **kwargs: None)
    monkeypatch.setattr(PolePreservingGrowth, "check_retention_tile", lambda *args: None)
    monkeypatch.setattr(PolePreservingGrowth, "check_site", lambda *args: None)
    monkeypatch.setattr(PolePreservingGrowth, "check_retained", lambda *args: (1, {OLD: retained_unit}))
    monkeypatch.setattr(
        PolePreservingGrowth, "check_power",
        lambda *args, built: {OLD: retained_unit if resume and built else 714},
    )
    monkeypatch.setattr(
        live_base, "construction_entity_states",
        lambda _client, _surface, _force, targets: {target: "unplaced" if resume else "installed" for target in targets},
    )

    args = (object(), bridge, "nauvis", "player", "iron-plate", state, 12, (53.5, -8.5), lambda _: None)
    if retained_unit == 714:
        assert builder._extend_plate_smelter(*args, bound_growth=packet) == (-33.5, -24.5)
        assert committed == [("iron-plate", packet.full, (-33.5, -24.5), 12)]
    else:
        with pytest.raises(builder.StuckError, match="identity changed"):
            builder._extend_plate_smelter(*args, bound_growth=packet)
        assert not committed
    assert submissions == ([] if resume else [packet.cutover])
    assert removal_checks == ([] if resume else [packet.delta, packet.cutover])
