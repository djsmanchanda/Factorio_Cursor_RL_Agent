# Path: tests/test_wave3_mall_and_provider_safety.py | Purpose: Focused regressions for protecting uncommissioned paired mall cells and verifying provider logistic coverage before pioneer retirement.
import json
from pathlib import Path
from types import SimpleNamespace
import pytest

from orchestrator import autonomous_builder as ab
from orchestrator.session_config import OperationSessionConfig, use_session_config

pytestmark = pytest.mark.deterministic

ROOT = Path(__file__).resolve().parents[1]


def test_protect_uncommissioned_mall_excludes_dispatch_started_origins(monkeypatch):
    fake_project_active = SimpleNamespace(
        compact_cell=SimpleNamespace(allocation=((32, 56), "left"), dispatch_started=True),
    )
    fake_project_unstarted = SimpleNamespace(
        compact_cell=SimpleNamespace(allocation=((32, 62), "left"), dispatch_started=False),
    )
    fake_project_inactive = SimpleNamespace(
        compact_cell=SimpleNamespace(allocation=((32, 68), "right"), dispatch_started=True),
    )
    fake_ledger = SimpleNamespace(
        projects={
            "paired_mall_inserter": fake_project_active,
            "paired_mall_belt": fake_project_unstarted,
            "paired_mall_done": fake_project_inactive,
        },
        project_is_active=lambda owner: owner != "paired_mall_done",
    )
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", fake_ledger)

    # Default off: returns empty set.
    assert ab._uncommissioned_paired_mall_origins() == frozenset()

    # Opt-in on: excludes only active dispatch_started compact_cell origins.
    with use_session_config(OperationSessionConfig(protect_uncommissioned_mall=True)):
        assert ab._uncommissioned_paired_mall_origins() == frozenset({(32.0, 56.0)})


def test_start_bootstrap_loan_passes_uncommissioned_origins(monkeypatch):
    seen = {}
    fake_ledger = SimpleNamespace(
        projects={
            "paired_mall_inserter": SimpleNamespace(
                compact_cell=SimpleNamespace(allocation=((32, 56), "left"), dispatch_started=True),
            ),
        },
        project_is_active=lambda owner: True,
    )
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", fake_ledger)
    monkeypatch.setattr(ab, "active_bootstrap_loans", lambda *a, **k: [])

    def fake_borrow(*a, **k):
        seen["excluded_origins"] = k["excluded_origins"]
        return None

    monkeypatch.setattr(ab, "_borrow_free_mall_cell", fake_borrow)

    ab._start_bootstrap_loan(object(), SimpleNamespace(), "nauvis", "player", "splitter", 4, (0.0, 0.0), lambda m: None)
    assert seen["excluded_origins"] == frozenset()

    with use_session_config(OperationSessionConfig(protect_uncommissioned_mall=True)):
        ab._start_bootstrap_loan(object(), SimpleNamespace(), "nauvis", "player", "splitter", 4, (0.0, 0.0), lambda m: None)
    assert (32.0, 56.0) in seen["excluded_origins"]


def test_require_provider_logistic_before_retire_blocks_uncovered_provider(monkeypatch):
    from orchestrator.bootstrap_district import BootstrapDistrictState, REQUIRED_RESERVATION_ROLES

    provider_pos = (4.5, -52.5)
    state = BootstrapDistrictState(
        episode_id="ep-1",
        surface="nauvis",
        force="player",
        bootstrap_profile="standard",
        recipe="iron-plate",
        ore="iron-ore",
        district_id="d-iron",
        lifecycle_state="provisioning",
        pioneer_actions=({"action_type": "place_entity", "entity": "electric-mining-drill", "position": {"x": 0.5, "y": 0.5}},),
        reservations={role: ((0, 0),) for role in REQUIRED_RESERVATION_ROLES},
        replacement_submitted=True,
        replacement_actions=({"action_type": "place_entity", "entity": "electric-furnace", "position": {"x": 2.5, "y": 2.5}},),
        replacement_origin=(0.0, 0.0),
        replacement_furnaces=6,
        replacement_provider=provider_pos,
        measured_output_count=1,
    )
    retired = []
    client = SimpleNamespace(command=lambda cmd: "")

    monkeypatch.setattr(ab, "_bootstrap_state", lambda recipe: state)
    monkeypatch.setattr(ab, "refinery_interfaces", lambda *a, **k: SimpleNamespace(provider=provider_pos, power_anchor=(0.5, 0.5)))
    monkeypatch.setattr(ab, "_ensure_power_anchor_on_generated_network", lambda *a, **k: None)
    monkeypatch.setattr(ab, "_measured_bootstrap_replacement_output", lambda *a, **k: 10)
    monkeypatch.setattr(ab.live_base, "chest_contents", lambda *a, **k: {"iron-plate": 100})
    monkeypatch.setattr(ab, "_retire_standing_bootstrap_cells", lambda *a, **k: retired.append("retired"))
    monkeypatch.setattr(ab, "_diagnose_machines", lambda *a, **k: [])

    def fake_bring_up(*a, **k):
        k["on_observation"]()

    monkeypatch.setattr(ab, "bring_stage_up", fake_bring_up)
    plan = {"phases": [{"actions": [{"action_type": "place_entity", "entity": "electric-furnace", "position": {"x": 2.5, "y": 2.5}}]}]}

    # Uncovered provider + opt-in on -> retirement is deferred!
    monkeypatch.setattr(ab, "refinery_provider_link", lambda *a, **k: _link(None, point="2"))
    with use_session_config(OperationSessionConfig(require_provider_logistic_before_retire=True)):
        ab._bring_modular_refinery_up(client, SimpleNamespace(), "nauvis", "player", "iron-plate", plan, 6, (0.0, 0.0), lambda m: None)
    assert retired == []

    # Marked chest at a covered point -> still deferred.
    monkeypatch.setattr(ab, "refinery_provider_link", lambda *a, **k: _link(installed=False, point="2"))
    with use_session_config(OperationSessionConfig(require_provider_logistic_before_retire=True)):
        ab._bring_modular_refinery_up(client, SimpleNamespace(), "nauvis", "player", "iron-plate", plan, 6, (0.0, 0.0), lambda m: None)
    assert retired == []

    # Covered provider + opt-in on -> retirement proceeds!
    monkeypatch.setattr(ab, "refinery_provider_link", lambda *a, **k: _link("net-1"))
    with use_session_config(OperationSessionConfig(require_provider_logistic_before_retire=True)):
        ab._bring_modular_refinery_up(client, SimpleNamespace(), "nauvis", "player", "iron-plate", plan, 6, (0.0, 0.0), lambda m: None)
    assert retired == ["retired"]


def test_lab_relocate_only_enables_relocation_without_refinery_reservation():
    from orchestrator import research_operations as ro

    session = SimpleNamespace(lab_site_recovery_enabled=False, lab_relocate_only_enabled=False)
    assert ro._lab_grid_relocation_enabled(session) is False
    assert ro.refinery_lab_reservation_tiles("nauvis", "player") == set()

    with use_session_config(OperationSessionConfig(lab_relocate_only=True)):
        assert ro._lab_grid_relocation_enabled(session) is True
        assert ro._lab_site_recovery_enabled(session) is False
        assert ro.refinery_lab_reservation_tiles("nauvis", "player") == set()


def test_wave3_safety_variant_jsons():
    base = json.loads((ROOT / "docs/rl/laya_variants/ops-steel-seed-finite.json").read_text())
    for fname, flag in [
        ("ops-steel-protect-uncommissioned-mall.json", "ops_protect_uncommissioned_mall"),
        ("ops-steel-require-provider-logistic-before-retire.json", "ops_require_provider_logistic_before_retire"),
        ("ops-steel-lab-relocate-only.json", "ops_lab_relocate_only"),
    ]:
        data = json.loads((ROOT / "docs/rl/laya_variants" / fname).read_text())
        assert data["catalog"] == base["catalog"]
        assert flag not in base["settings"]
        assert data["settings"] == {**base["settings"], flag: True}


class _RetireBoundary(Exception):
    pass


_PROVIDER = (4.5, -52.5)


def _link(network=None, *, installed=True, point=None):
    """A refinery_provider_link row for the chest at the recorded provider point."""
    row = {"tick": 1, "position": list(_PROVIDER), "installed": installed}
    if installed:
        row.update(unit=7, stock=2412, logistic_coverage=network is not None)
        if network is not None:
            row["provider_network"] = network
    if point is not None:
        row["previous_network"] = point
    return row


def _selected_retirement_world(monkeypatch, *, lifecycle_state="provisioning", networks=(_link(None),)):
    """A selected Laya retirement of a delivered iron replacement with scripted provider reads."""
    from unittest.mock import Mock
    from orchestrator.bootstrap_district import BootstrapDistrictState, REQUIRED_RESERVATION_ROLES

    provider = (4.5, -52.5)
    geometry = {"drill_position": [-20.0, -20.0], "output_direction": "east", "pole_side": 1}
    state = BootstrapDistrictState(
        episode_id="ep-1", surface="nauvis", force="player", bootstrap_profile="standard",
        recipe="iron-plate", ore="iron-ore", district_id="d-iron", lifecycle_state=lifecycle_state,
        pioneer_actions=({"action_type": "place_entity", "entity": "electric-mining-drill",
                          "position": {"x": -20.0, "y": -20.0}},),
        reservations={role: ((0, 0),) for role in REQUIRED_RESERVATION_ROLES},
        replacement_submitted=True,
        replacement_actions=({"action_type": "place_entity", "entity": "electric-furnace",
                              "position": {"x": 2.5, "y": 2.5}},),
        replacement_origin=(0.0, 0.0), replacement_furnaces=6, replacement_provider=provider,
        transport_source=(-10.5, -10.5),
        transport_actions=({"action_type": "place_entity", "entity": "transport-belt",
                            "position": {"x": -10.5, "y": -10.5}, "direction": "east"},),
        measured_output_count=550,
        starter_geometry=geometry if lifecycle_state == "retiring" else None,
    )
    ledger = Mock()
    ledger.load.return_value = state
    ledger.mark_validating.side_effect = _RetireBoundary("retire")
    ledger.mark_retiring.side_effect = _RetireBoundary("retire")
    reads, requests, finished = [], [], []
    scripted = list(networks)

    def read(client, surface, force, recipe, previous, replacement):
        assert (recipe, previous, replacement) == ("iron-plate", provider, provider)
        reads.append(replacement)
        row = scripted.pop(0) if len(scripted) > 1 else scripted[0]
        if isinstance(row, Exception):
            raise row
        return row

    def request(client, bridge, surface, force, positions, emit, *, reserved_tiles=None):
        requests.append((list(positions), reserved_tiles))
        return True

    monkeypatch.setattr(ab, "_BOOTSTRAP_DISTRICT_LEDGER", ledger)
    monkeypatch.setattr(ab, "refinery_interfaces", lambda *a, **k: SimpleNamespace(provider=provider, power_anchor=(0.5, 0.5)))
    monkeypatch.setattr(ab, "_ensure_power_anchor_on_generated_network", lambda *a, **k: None)
    monkeypatch.setattr(ab, "_measured_bootstrap_replacement_output", lambda *a, **k: 550)
    monkeypatch.setattr(ab, "retire_direct_smelter_plan", lambda *a, **k: {"retained": []})
    monkeypatch.setattr(ab, "ensure_logistic_coverage", request)
    monkeypatch.setattr(ab, "_finish_direct_starter_retirement", lambda *a, **k: finished.append("teardown") or 1)
    monkeypatch.setattr(ab.live_base, "chest_contents", lambda *a, **k: {"iron-plate": 1})
    monkeypatch.setattr(ab.live_base, "direct_plate_starter", lambda *a, **k: ab.live_base.DirectPlateStarter((-20.0, -20.0), "east", 1))
    monkeypatch.setattr(ab, "refinery_provider_link", read)
    # Point coverage is not entity evidence; the guard must not consult it.
    monkeypatch.setattr(ab.live_base, "logistic_networks_covering",
                        lambda *a, **k: pytest.fail("point-only provider coverage read"))
    monkeypatch.setattr(ab.live_base, "bootstrap_cell_origins", lambda *a, **k: [])
    client = SimpleNamespace(command=lambda *_: pytest.fail("unexpected RCON command"))
    bridge = SimpleNamespace(operation_invocations=object())
    return SimpleNamespace(state=state, ledger=ledger, provider=provider, client=client, bridge=bridge,
                           reads=reads, requests=requests, finished=finished)


@pytest.mark.parametrize("networks, outcome", [
    ((_link(None),), "refinery_provider_coverage_wait"),
    ((_link(None, point="2"), _link("2", point="2")), "retire"),
    ((_link("2"),), "retire"),
])
def test_selected_first_output_retirement_requires_provider_membership(monkeypatch, networks, outcome):
    # Project the uncovered terminal provider onto the W5 spendable 206152 d493
    # first-output shortcut. Membership was not measured during d493.
    world = _selected_retirement_world(monkeypatch, networks=networks)
    with use_session_config(OperationSessionConfig(require_provider_logistic_before_retire=True)):
        try:
            ab._reconcile_submitted_bootstrap_replacement(
                world.client, world.bridge, "nauvis", "player", world.state, lambda _: None,
                retirement_selected=True,
            )
            result = "returned"
        except _RetireBoundary as error:
            result = str(error)
        except ab.ProductionPrerequisiteDeferred as error:
            result = error.code
            assert error.state == "coverage_wait"
            assert error.details == {"recipe": "iron-plate", "provider": list(world.provider)}
    assert result == outcome
    if networks[0].get("provider_network"):
        assert world.requests == [] and len(world.reads) == 1
    else:
        # One request with the owned replacement footprint reserved, then a fresh read.
        assert [positions for positions, _ in world.requests] == [[world.provider]]
        assert (2, 2) in world.requests[0][1] and len(world.reads) == 2
    if outcome != "retire":
        assert not world.ledger.mark_validating.called and not world.ledger.mark_retiring.called


def test_unselected_operation_does_not_request_retirement_coverage(monkeypatch):
    world = _selected_retirement_world(monkeypatch)
    with use_session_config(OperationSessionConfig(require_provider_logistic_before_retire=True)):
        assert ab._retire_standing_bootstrap_cells(
            world.client, world.bridge, "nauvis", "player", "iron-plate", "iron-ore", (-10.5, -10.5),
            lambda _: None,
        ) == 0
    assert world.reads == world.requests == [] and not world.ledger.mark_retiring.called


def test_flag_off_retirement_reads_no_provider_membership(monkeypatch):
    world = _selected_retirement_world(monkeypatch)
    with use_session_config(OperationSessionConfig(require_provider_logistic_before_retire=False)):
        with pytest.raises(_RetireBoundary):
            ab._retire_standing_bootstrap_cells(
                world.client, world.bridge, "nauvis", "player", "iron-plate", "iron-ore", (-10.5, -10.5),
                lambda _: None, retirement_selected=True,
            )
    assert world.reads == world.requests == []


@pytest.mark.parametrize("selected", [True, False])
def test_selected_resume_holds_retiring_teardown_until_provider_membership(monkeypatch, selected):
    # Replay the W5 d505 selected resume with an uncovered provider.
    world = _selected_retirement_world(monkeypatch, lifecycle_state="retiring")
    with use_session_config(OperationSessionConfig(require_provider_logistic_before_retire=True)):
        if selected:
            with pytest.raises(ab.ProductionPrerequisiteDeferred) as error:
                ab._retire_standing_bootstrap_cells(
                    world.client, world.bridge, "nauvis", "player", "iron-plate", "iron-ore", (-10.5, -10.5),
                    lambda _: None, retirement_selected=True,
                )
            assert error.value.code == "refinery_provider_coverage_wait"
            assert world.finished == [] and len(world.requests) == 1
        else:
            # Other operations keep resuming the persisted teardown unchanged.
            ab._retire_standing_bootstrap_cells(
                world.client, world.bridge, "nauvis", "player", "iron-plate", "iron-ore", (-10.5, -10.5),
                lambda _: None,
            )
            assert world.finished == ["teardown"] and world.reads == world.requests == []
    assert not world.ledger.mark_retiring.called and not world.ledger.mark_released.called


def _selected_first_output(world):
    with use_session_config(OperationSessionConfig(require_provider_logistic_before_retire=True)):
        try:
            ab._reconcile_submitted_bootstrap_replacement(
                world.client, world.bridge, "nauvis", "player", world.state, lambda _: None,
                retirement_selected=True,
            )
        except _RetireBoundary as error:
            return str(error)
        except ab.ProductionPrerequisiteDeferred as error:
            assert error.state == "coverage_wait"
            return error.code
    return "returned"


@pytest.mark.parametrize("reading", [
    # W4 s206152: marked provider (2412 stone-brick), point network 2, no entity network.
    _link(installed=False, point="2"),
    _link(installed=False),
    ab.live_base.TelemetryError("unreadable refinery provider networks"),
], ids=["marked-on-covered-point", "missing", "unreadable"])
def test_point_coverage_without_installed_provider_waits_without_order(monkeypatch, reading):
    world = _selected_retirement_world(monkeypatch, networks=(reading,))
    assert _selected_first_output(world) == "refinery_provider_coverage_wait"
    assert world.requests == [] and len(world.reads) == 1
    assert not world.ledger.mark_validating.called and not world.ledger.mark_retiring.called


@pytest.mark.parametrize("after_request", [
    _link(None, point="2"),
    _link(installed=False, point="2"),
    ab.live_base.TelemetryError("unreadable refinery provider networks"),
], ids=["still-uncovered", "marked-after-request", "unreadable-after-request"])
def test_coverage_request_needs_fresh_entity_membership(monkeypatch, after_request):
    world = _selected_retirement_world(monkeypatch, networks=(_link(None, point="2"), after_request))
    assert _selected_first_output(world) == "refinery_provider_coverage_wait"
    assert [positions for positions, _ in world.requests] == [[world.provider]]
    assert len(world.reads) == 2 and not world.ledger.mark_validating.called


def test_uncovered_provider_recovers_on_a_later_selected_attempt(monkeypatch):
    from orchestrator import operation_facts

    world = _selected_retirement_world(
        monkeypatch, networks=(_link(None), _link(None), _link("2"), _link("2")),
    )
    facts = []
    with operation_facts.capture(facts.append):
        assert _selected_first_output(world) == "refinery_provider_coverage_wait"
        assert _selected_first_output(world) == "retire"
    # Each attempt issues at most one coverage order; the covered read retires without another.
    assert len(world.requests) == 1 and len(world.reads) == 3
    readings = [fact for fact in facts if fact["kind"] == "replacement_provider_membership"]
    assert [fact.get("provider_network") for fact in readings] == [None, None, "2"]
    assert all(fact["readable"] and fact["installed"] and fact["unit"] == 7
               and "previous_network" not in fact for fact in readings)


def test_unreadable_provider_records_typed_telemetry(monkeypatch):
    from orchestrator import operation_facts

    world = _selected_retirement_world(
        monkeypatch, networks=(ab.live_base.TelemetryError("unreadable refinery provider networks"),),
    )
    facts = []
    with operation_facts.capture(facts.append):
        assert _selected_first_output(world) == "refinery_provider_coverage_wait"
    assert [fact for fact in facts if fact["kind"] == "replacement_provider_membership"] == [
        {"kind": "replacement_provider_membership", "recipe": "iron-plate",
         "provider": list(world.provider), "readable": False},
    ]


def test_selected_resume_holds_teardown_for_marked_provider_on_covered_point(monkeypatch):
    world = _selected_retirement_world(
        monkeypatch, lifecycle_state="retiring", networks=(_link(installed=False, point="2"),),
    )
    with use_session_config(OperationSessionConfig(require_provider_logistic_before_retire=True)):
        with pytest.raises(ab.ProductionPrerequisiteDeferred) as error:
            ab._retire_standing_bootstrap_cells(
                world.client, world.bridge, "nauvis", "player", "iron-plate", "iron-ore", (-10.5, -10.5),
                lambda _: None, retirement_selected=True,
            )
    assert error.value.code == "refinery_provider_coverage_wait"
    assert world.finished == [] and world.requests == [] and len(world.reads) == 1
    assert not world.ledger.mark_released.called
