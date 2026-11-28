# Path: tests/test_session_semantics.py | Purpose: Named per-behaviour main/integrate semantics in operation sessions (G5, Wave 2C opt-in groups), the protected Nov 18 starter-chest return, and the steel-seed site iteration.

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from orchestrator import autonomous_builder as ab
from orchestrator import construction_coverage, live_base, mall_builder
from orchestrator import session_semantics
from orchestrator import demand_siting, stage_extraction
from orchestrator.construction_coverage import StuckError
from orchestrator.operation_session import DeterministicSession
from orchestrator.session_config import OperationSessionConfig
from orchestrator.session_semantics import (
    BEHAVIORS, MAIN_GEOMETRY_SAFETY_BEHAVIORS, MAIN_LAYOUT_POLICY_BEHAVIORS, PROTECTED_INTEGRATE_BEHAVIORS,
    use_integrate_semantics,
)
from training.laya_clean_runner import Settings
from tests.test_extraction_separation import _patch_and_rates
from tests.test_session_config import _session

ROOT = Path(__file__).resolve().parents[1]
FULL = MAIN_GEOMETRY_SAFETY_BEHAVIORS | MAIN_LAYOUT_POLICY_BEHAVIORS


@pytest.fixture(autouse=True)
def _outside_operation_session():
    """Every test starts and ends outside an operation session, setting on."""
    session_semantics.leave_operation_session()
    session_semantics.set_main_session_integrate_semantics(True)
    yield
    session_semantics.leave_operation_session()
    session_semantics.set_main_session_integrate_semantics(True)


class _CannedRcon:
    """Answers canned Lua surveys by recognizing the command text."""

    def __init__(self, replies: list[tuple[str, str]], default: str = "NONE") -> None:
        self.replies = list(replies)
        self.default = default
        self.commands: list[str] = []

    def command(self, text: str) -> str:
        self.commands.append(text)
        for marker, reply in self.replies:
            if marker in text:
                return reply
        return self.default


# ---------------------------------------------------------------- the switch


def test_integrate_semantics_is_off_outside_and_a_session_setting_inside() -> None:
    assert session_semantics.integrate_semantics() is False

    session_semantics.enter_operation_session()
    assert session_semantics.integrate_semantics() is True

    session_semantics.set_main_session_integrate_semantics(False)
    assert session_semantics.integrate_semantics() is False

    session_semantics.set_main_session_integrate_semantics(True)
    session_semantics.leave_operation_session()
    assert session_semantics.integrate_semantics() is False


def _main_now() -> set[str]:
    return {name for name in BEHAVIORS if session_semantics.uses_main_behavior(name)}


def test_every_registered_behavior_gates_named_orchestrator_branches() -> None:
    gated: dict[str, set[str]] = {}
    raw: list[str] = []
    for path in sorted((ROOT / "orchestrator").rglob("*.py")):
        if path.name == "session_semantics.py":
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            name = getattr(node.func, "attr", getattr(node.func, "id", None))
            if name in {"integrate_behavior", "uses_main_behavior"}:
                (argument,) = node.args
                assert isinstance(argument, ast.Constant) and isinstance(argument.value, str), path
                gated.setdefault(argument.value, set()).add(path.name)
            elif name == "integrate_semantics":
                raw.append(f"{path.name}:{node.lineno}")
    assert raw == []
    assert set(gated) == set(BEHAVIORS)
    assert MAIN_GEOMETRY_SAFETY_BEHAVIORS == {
        "mall_grid_reserved_tiles", "mall_cell_footprint_legality", "bridge_hop_lattice", "coal_component_diagnosis",
    }
    assert MAIN_LAYOUT_POLICY_BEHAVIORS == {
        "demand_sited_refineries", "mirrored_collector_bands", "mall_cell_substation_funding",
        "reserved_substation_shortcut", "standing_network_gates", "released_request_multipliers",
        "storage_proven_teardown", "promoted_slot_retirement", "plastic_output_dependency_claim",
    }
    assert PROTECTED_INTEGRATE_BEHAVIORS == {"starter_provider_retention"}
    assert gated["starter_provider_retention"] == {"autonomous_builder.py"}
    assert FULL | PROTECTED_INTEGRATE_BEHAVIORS == set(BEHAVIORS) and not FULL & PROTECTED_INTEGRATE_BEHAVIORS


def test_unknown_and_protected_behavior_names_fail_closed(tmp_path) -> None:
    with pytest.raises(ValueError, match="unknown main-only behaviour"):
        session_semantics.integrate_behavior("bridge_hop_latice")
    with pytest.raises(ValueError, match="unknown"):
        session_semantics.uses_main_behavior("typo")
    with pytest.raises(ValueError, match="unknown"):
        OperationSessionConfig(main_behavior_overrides=("typo",))
    with pytest.raises(TypeError):
        OperationSessionConfig(main_behavior_overrides="bridge_hop_lattice")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="protected"):
        OperationSessionConfig(main_behavior_overrides=("starter_provider_retention",))
    with pytest.raises(ValueError, match="protected"):
        with use_integrate_semantics({"starter_provider_retention"}):
            pass
    with pytest.raises(ValueError, match="unknown"):
        Settings(main_behavior_overrides="bridge_hop_lattice,typo")
    assert session_semantics.parse_main_behavior_overrides(" bridge_hop_lattice , ") == ("bridge_hop_lattice",)
    # The constructor refuses before reading the (absent) world.
    with pytest.raises(ValueError, match="protected"):
        DeterministicSession(tmp_path / "absent", main_behavior_overrides=("starter_provider_retention",))


@pytest.mark.parametrize("enabled, expected", [
    ({}, set()),
    ({"main_geometry_safety": True}, MAIN_GEOMETRY_SAFETY_BEHAVIORS),
    ({"main_full_semantics": True}, FULL),
    ({"main_behavior_overrides": ("bridge_hop_lattice",)}, {"bridge_hop_lattice"}),
], ids=["default", "geometry-safety", "full-semantics", "override"])
def test_session_settings_select_exactly_their_main_behaviors(tmp_path, enabled, expected) -> None:
    seen: list[set[str]] = []
    session = _session(tmp_path, "probe", lambda: seen.append(_main_now()), **enabled)
    session_semantics.enter_operation_session()

    assert session.run("probe")["ok"] is True

    assert seen == [set(expected)]
    assert _main_now() == set() and session_semantics.integrate_semantics() is True  # scope restored


def test_geometry_safety_enables_mall_legality_and_keeps_policy_on_integrate(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(ab, "_independent_mall_ready", lambda *_a, **_k: True)
    monkeypatch.setattr(mall_builder, "mall_cell_footprint_conflicts", lambda *_a, **_k: ((32, 33),))
    seen: list[tuple[bool, bool, int]] = []

    def probe():
        try:
            mall_builder.assert_mall_cell_footprint_free(
                object(), "nauvis", {"phases": []}, "inserter", (32, 32), "left",
            )
            refused = False
        except StuckError:
            refused = True
        seen.append((bool(mall_builder.mall_grid_reserved_tiles((0.0, 0.0))), refused,
                     ab._released_request_multiple(None, "nauvis", "player", 4)))

    session_semantics.enter_operation_session()
    for name, enabled in (("default", {}), ("safety", {"main_geometry_safety": True}),
                          ("full", {"main_full_semantics": True})):
        _session(tmp_path, name, probe, **enabled).run("probe")

    assert seen == [(False, False, 4), (True, True, 4), (True, True, 15)]


def test_full_semantics_still_returns_the_starter_chest_and_iterates_steel_sites(tmp_path, monkeypatch) -> None:
    from tests import test_starter_provider_retention as starter

    ledger, world = starter._reconcile_world(tmp_path, monkeypatch, session=True)
    world.chest_full = False  # bots can take the chest with the machinery
    world.build_layout = lambda *_a, **_k: None
    session = _session(tmp_path, "full", None, main_full_semantics=True)
    session.client, session.bridge, session.emit = starter._Client(), world, lambda _m: None
    policy_on: list[bool] = []

    def retire(recipe):
        policy_on.append(session_semantics.uses_main_behavior("storage_proven_teardown"))
        return session._retire_starter(recipe)

    session._operations = lambda: {"retire_starter": retire}
    session_semantics.enter_operation_session()

    outcome = session.run("retire_starter", recipe="iron-plate")

    assert outcome["ok"] is True and policy_on == [True]
    assert ledger.load("iron-plate").retained_providers == ()
    assert any(starter.CHEST in order for order in world.ordered)
    assert starter._starter_chest() not in world.entities
    # The mined steel seed still routes around a blocked first site under full main semantics.
    client = _CannedRcon([("can_place_entity", _SITES_REPLY), ("collision_mask='water_tile'", "23,1")])
    with use_integrate_semantics(FULL):
        plan = ab._mined_steel_seed_candidate(client, "nauvis", "player", (0.0, 0.0))
    drill = next(a for a in plan["phases"][0]["actions"] if a["entity"] == "electric-mining-drill")
    assert (drill["position"]["x"], drill["position"]["y"]) == (18.5, 4.5)


def test_override_bisects_one_behavior_and_scopes_restore_across_nesting_and_errors(monkeypatch) -> None:
    monkeypatch.setattr(ab, "_independent_mall_ready", lambda *_a, **_k: True)
    session_semantics.enter_operation_session()
    assert _main_now() == set()

    with use_integrate_semantics(("released_request_multipliers",)):
        assert _main_now() == {"released_request_multipliers"}
        assert ab._released_request_multiple(None, "nauvis", "player", 4) == 15
        assert ab._standing_mall_stock_target(None, "nauvis", "player", "transport-belt", 3) is None
        assert session_semantics.integrate_semantics() is False
        with pytest.raises(RuntimeError):
            with use_integrate_semantics(FULL):
                assert _main_now() == FULL
                raise RuntimeError("operation failed")
        assert _main_now() == {"released_request_multipliers"}
    assert _main_now() == set() and session_semantics.integrate_semantics() is True

    # The legacy kill switch is the only path back to every merged-main behaviour, protected included.
    session_semantics.set_main_session_integrate_semantics(False)
    with use_integrate_semantics(()):
        assert _main_now() == set(BEHAVIORS)


# ------------------------------------------------- #1 demand-sited siting


def test_in_session_refinery_siting_reads_no_live_demand(monkeypatch) -> None:
    _patch_and_rates(monkeypatch)
    demand_calls: list[tuple] = []
    monkeypatch.setattr(
        demand_siting, "demand_point",
        lambda *args, **kwargs: demand_calls.append(args) or (400.0, 80.0),
    )
    monkeypatch.setattr(
        live_base, "find_clear_areas",
        lambda *args, **_kwargs: {
            anchor: (80.0, 80.0) if anchor[0] < 0 else (200.0, 80.0)
            for anchor in args[2]
        },
    )
    monkeypatch.setattr(
        live_base, "mining_site_reserves", lambda _client, _surface, _ore, sites, *_geometry: [sites[0][1]],
    )

    session_semantics.enter_operation_session()
    planned = stage_extraction.plan_local_extraction(
        _CannedRcon([]), "nauvis", "player", "iron-plate", (0.0, 0.0), 2,
        belt_type="fast-transport-belt", inserter_type="fast-inserter",
    )

    assert demand_calls == []
    assert planned.smelter_origin == (81.0, 80.0)


def test_outside_the_session_demand_siting_still_ranks_the_refinery(monkeypatch) -> None:
    _patch_and_rates(monkeypatch)
    monkeypatch.setattr(
        demand_siting, "demand_point", lambda *_args, **_kwargs: (400.0, 80.0),
    )
    monkeypatch.setattr(
        live_base, "find_clear_areas",
        lambda *args, **_kwargs: {
            anchor: (80.0, 80.0) if anchor[0] < 0 else (200.0, 80.0)
            for anchor in args[2]
        },
    )
    monkeypatch.setattr(
        live_base, "mining_site_reserves", lambda _client, _surface, _ore, sites, *_geometry: [sites[0][1]],
    )
    messages: list[str] = []

    planned = stage_extraction.plan_local_extraction(
        _CannedRcon([]), "nauvis", "player", "iron-plate", (0.0, 0.0), 2,
        belt_type="fast-transport-belt", inserter_type="fast-inserter",
        observe=messages.append,
    )

    assert planned.smelter_origin == (201.0, 80.0)
    assert any(message.startswith("DEMAND: iron-plate refinery output") for message in messages)


# ------------------------------------------- #3/#4 mall grid and legality


def test_in_session_the_mall_grid_reserves_nothing_and_legality_never_refuses(
    monkeypatch,
) -> None:
    reference = (0.0, 0.0)
    assert mall_builder.mall_grid_reserved_tiles(reference) != set()

    session_semantics.enter_operation_session()
    assert mall_builder.mall_grid_reserved_tiles(reference) == set()

    def _forbidden(*_args, **_kwargs):
        raise AssertionError("the footprint survey must not run in a session")

    monkeypatch.setattr(mall_builder, "mall_cell_footprint_conflicts", _forbidden)
    mall_builder.assert_mall_cell_footprint_free(
        object(), "nauvis", {"phases": []}, "inserter", (32, 32), "left",
    )

    session_semantics.leave_operation_session()
    monkeypatch.setattr(
        mall_builder, "mall_cell_footprint_conflicts", lambda *_a, **_k: ((32, 33),),
    )
    with pytest.raises(StuckError, match="already occupied by foreign infrastructure"):
        mall_builder.assert_mall_cell_footprint_free(
            object(), "nauvis", {"phases": []}, "inserter", (32, 32), "left",
        )


def test_in_session_only_the_first_seed_half_funds_the_shared_substation() -> None:
    reference = (0.0, 0.0)
    origins = mall_builder._cell_origins(reference)
    assert mall_builder.seed_cell_includes_substation(reference, origins[0], "left")
    assert not mall_builder.seed_cell_includes_substation(reference, origins[1], "left")
    assert mall_builder.seed_cell_includes_substation(reference, origins[2], "left")

    session_semantics.enter_operation_session()
    assert mall_builder.seed_cell_includes_substation(reference, origins[0], "left")
    # The mirrored seed cell and every later paired cell stop funding a
    # reserved substation: integrate funds only the first seed half.
    assert not mall_builder.seed_cell_includes_substation(reference, origins[1], "left")
    assert not mall_builder.seed_cell_includes_substation(reference, origins[2], "left")


# ------------------------------------------------- #5 standing cell gates


def test_in_session_standing_cells_carry_no_network_gate(monkeypatch) -> None:
    monkeypatch.setattr(ab, "_independent_mall_ready", lambda *_a, **_k: True)
    monkeypatch.setattr(ab, "_metal_starter_transition_complete", lambda *_a, **_k: True)
    assert ab._standing_mall_stock_target(None, "nauvis", "player", "transport-belt", 3) is not None

    class _Forbidden:
        def command(self, *_args):
            raise AssertionError("no gate reconciliation may touch the client in a session")

    session_semantics.enter_operation_session()
    target = ab._standing_mall_stock_target(_Forbidden(), "nauvis", "player", "transport-belt", 3)
    assert target is None
    ab._refresh_owned_standing_gates(
        _Forbidden(), object(), "nauvis", "player", lambda *_a: None,
    )


# ------------------------------------------ #7 released request multiples


def test_in_session_requesters_keep_the_standard_multiple(monkeypatch) -> None:
    monkeypatch.setattr(ab, "_independent_mall_ready", lambda *_a, **_k: True)
    assert ab._released_request_multiple(None, "nauvis", "player", 4) == 15

    session_semantics.enter_operation_session()
    assert ab._released_request_multiple(None, "nauvis", "player", 4) == 4


# -------------------------------------------- #10 storage-proven teardown


def test_in_session_teardown_orders_without_a_storage_room_proof(
    monkeypatch, tmp_path,
) -> None:
    from orchestrator import recoverable_retirement as rr

    plan = {"phases": [{"actions": [{
        "action_type": "remove_entity", "entity": "electric-furnace",
        "position": {"x": 1.5, "y": 1.5},
    }]}]}
    actions = rr._remove_actions(plan)
    calls = {"count": 0}

    def _matching(*_args, **_kwargs):
        calls["count"] += 1
        return actions if calls["count"] == 1 else ()

    monkeypatch.setattr(rr, "_matching_actions", _matching)

    report_path = tmp_path / "deconstruction-report.json"
    report_path.write_text('{"actions": [{"status": "success"}]}')

    class _Bridge:
        def execute_deconstruction(self, *_args, **_kwargs):
            return report_path

    def _full_storage(*_args, **_kwargs):
        raise rr.RecoverableRetirementStorageWait("storage full", needed=1, free=0)

    monkeypatch.setattr(rr, "require_teardown_storage_room", _full_storage)
    with pytest.raises(rr.RecoverableRetirementStorageWait):
        rr.retire_entities_via_bots(
            object(), _Bridge(), "nauvis", "player", plan, "test", lambda *_a: None,
        )

    calls["count"] = 0

    def _forbidden(*_args, **_kwargs):
        raise AssertionError("the room proof must not run in a session")

    monkeypatch.setattr(rr, "require_teardown_storage_room", _forbidden)
    session_semantics.enter_operation_session()
    assert rr.retire_entities_via_bots(
        object(), _Bridge(), "nauvis", "player", plan, "test", lambda *_a: None,
    ) == 1


# ------------------------------------------------- #16 bridge-hop search


def test_in_session_bridge_hops_can_escape_a_blocked_coarse_lattice() -> None:
    # The coarse lattice cannot leave the start in this one-tile corridor.
    blocked = {(x, y) for x in range(-96, 97) for y in range(-96, 111)}
    blocked -= {(0, y) for y in range(0, 7)}

    # Outside a session the shorter-hop lattice escapes through the corridor.
    assert construction_coverage._searched_bridge_hops(
        (0.0, 0.0), (0.0, 14.0), 8.0, set(blocked),
    ) == [(0.5, 6.5)]

    session_semantics.enter_operation_session()
    assert construction_coverage._searched_bridge_hops(
        (0.0, 0.0), (0.0, 14.0), 8.0, set(blocked),
    ) == [(0.5, 6.5)]


# ------------------------------- the steel seed's mined site iteration fix


_SITES_REPLY = (
    "18.5 1.5 east 1 24.5 1.5;17.5 2.5 east -1 23.5 2.5;18.5 4.5 east 1 24.5 4.5"
)


def test_direct_starter_sites_returns_ranked_sites_and_none_cleanly() -> None:
    client = _CannedRcon([("can_place_entity", _SITES_REPLY)])
    sites = live_base.direct_plate_starter_sites(
        client, "nauvis", "player", "iron-ore", (0.0, 0.0), limit=4,
    )
    assert [site.drill_position for site in sites] == [
        (18.5, 1.5), (17.5, 2.5), (18.5, 4.5),
    ]
    assert all(site.output_direction == "east" for site in sites)
    assert sites[0].pole_side == 1 and sites[1].pole_side == -1
    assert "limit=4" in client.commands[0]

    # The survey stops at its limit; the single-site caller sees one record.
    single_client = _CannedRcon([])
    single_client.replies = []
    single_client.default = _SITES_REPLY.partition(";")[0]
    single = live_base.direct_plate_starter_sites(
        single_client, "nauvis", "player", "iron-ore", (0.0, 0.0), limit=1,
    )
    assert [site.drill_position for site in single] == [(18.5, 1.5)]
    assert "limit=1" in single_client.commands[0]

    assert live_base.direct_plate_starter_sites(
        _CannedRcon([]), "nauvis", "player", "iron-ore", (0.0, 0.0),
    ) == ()


def test_mined_steel_seed_routes_around_a_blocked_first_site() -> None:
    # The retained starter provider chest at (23.5, 1.5) collides with the
    # first two candidates' footprints; the third site is free.
    client = _CannedRcon([
        ("can_place_entity", _SITES_REPLY),
        ("collision_mask='water_tile'", "23,1"),
    ])
    plan = ab._mined_steel_seed_candidate(
        client, "nauvis", "player", (0.0, 0.0),
    )
    assert plan is not None
    drill = next(
        action for action in plan["phases"][0]["actions"]
        if action["entity"] == "electric-mining-drill"
    )
    assert (drill["position"]["x"], drill["position"]["y"]) == (18.5, 4.5)


def test_mined_steel_seed_keeps_the_first_site_when_it_fits() -> None:
    client = _CannedRcon([
        ("can_place_entity", _SITES_REPLY),
        ("collision_mask='water_tile'", ""),
    ])
    plan = ab._mined_steel_seed_candidate(
        client, "nauvis", "player", (0.0, 0.0),
    )
    assert plan is not None
    drill = next(
        action for action in plan["phases"][0]["actions"]
        if action["entity"] == "electric-mining-drill"
    )
    assert (drill["position"]["x"], drill["position"]["y"]) == (18.5, 1.5)


def test_mined_steel_seed_is_none_when_every_ranked_site_is_blocked() -> None:
    client = _CannedRcon([
        ("can_place_entity", _SITES_REPLY),
        ("collision_mask='water_tile'", "23,1;18,4;22,2"),
    ])
    assert ab._mined_steel_seed_candidate(
        client, "nauvis", "player", (0.0, 0.0),
    ) is None
