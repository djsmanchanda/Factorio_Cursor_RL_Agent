# Path: tests/test_wave4_siting_and_loan_guards.py | Purpose: Focused regressions for the Wave 4 default-off levers: claim-aware roboport hookup siting, quota-parity pipe donors and exhausted raw-input loans.
import json
import math
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab
from orchestrator import construction_coverage as cc
from orchestrator import live_base
from orchestrator.mall_bootstrap import MallBootstrapLoan
from orchestrator.roboport_placement import clear_chain_positions
from orchestrator.session_config import OperationSessionConfig, use_session_config
from planners import recipe_data
from planners.infrastructure_geometry import footprint_tile_indices
StuckError = cc.StuckError

pytestmark = pytest.mark.deterministic

ROOT = Path(__file__).resolve().parents[1]
NO_EMIT = lambda message: None  # noqa: E731

# steel-40 rings (opus_wave3_diag.md section 2): source port, coverage target, district claim rectangle.
COPPER = ((80.0, -86.0), (135.5, -91.5), (81, 134, -104, -80), (122.0, -77.0))
STONE = ((54.0, -51.0), (89.5, -93.5), (77, 130, -95, -71), (75.0, -83.0))


def _rect(x0, x1, y0, y1):
    return {(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)}


@pytest.fixture
def empty_map(monkeypatch):
    monkeypatch.setattr(live_base, "area_clear", lambda *a, **k: True)
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *a, **k: set())
    monkeypatch.setattr(live_base, "entity_at", lambda *a, **k: None)


def test_unbuilt_port_hookup_uses_planned_footprint(empty_map):
    claim = _rect(77, 130, -95, -71) | footprint_tile_indices((81.0, -80.0), 4)
    args = (object(), "nauvis", (81.0, -80.0), claim, (54.0, -51.0), "medium-electric-pole")
    assert cc._hookup_pole_candidates(*args) == []
    sites = cc._hookup_pole_candidates(*args, consumer_footprint=4)
    assert sites and {x for x, _ in sites} == {76.5}


@pytest.mark.parametrize("case", [COPPER, STONE], ids=["copper", "stone"])
def test_roboport_siting_avoids_district_claim_and_keeps_hookup(empty_map, case):
    source, target, rect, expected = case
    claim = _rect(*rect)
    radius, square = cc._ROBOPORT_SERVICE_AREAS["construction"]
    ideals = cc.roboport_chain(source, target, radius)
    kwargs = dict(service_radius=radius, service_square=square, link_distance=cc._ROBOPORT_LINK_DISTANCE)
    today = clear_chain_positions(None, "nauvis", source, target, ideals, reserved_tiles=set(), **kwargs)
    assert footprint_tile_indices(today[-1], 4) & claim  # The ring bug: today's port sits inside the claim.
    placed = clear_chain_positions(None, "nauvis", source, target, ideals, reserved_tiles=claim,
                                   site_ok=cc._roboport_hookup_site_ok(claim), **kwargs)
    site = placed[-1]
    assert site == expected
    port = footprint_tile_indices(site, 4)
    assert not port & claim
    assert cc.hookup_pole_sites(site, 4, claim | port, "medium-electric-pole")
    assert max(abs(site[0] - target[0]), abs(site[1] - target[1])) <= radius
    assert math.dist(source, placed[0]) <= cc._ROBOPORT_LINK_DISTANCE


def _coverage_stubs(monkeypatch, claim, *, live=False):
    """Drive extend_roboport_coverage offline up to its chain placement and pre-port power staging."""
    from orchestrator import research_operations

    monkeypatch.setattr(research_operations, "owned_lab_reservation_tiles", lambda *a, **k: set())
    monkeypatch.setattr(cc, "_district_claim_tiles", lambda *a, **k: set(claim))
    monkeypatch.setattr(cc, "_repair_existing_roboport_power", lambda *a, **k: [])
    monkeypatch.setattr(cc, "_observe_coverage_frontier", lambda *a, **k: None)
    submitted = []
    # The source port, then every submitted port: the offline pass re-reads coverage after chaining.
    monkeypatch.setattr(live_base, "nearest_roboport", lambda client, surface, force, target: min(
        [COPPER[0], *_placed(submitted)], key=lambda port: math.dist(port, target)))
    monkeypatch.setattr(live_base, "roboport_ghost_positions", lambda *a, **k: [])
    monkeypatch.setattr(live_base, "entity_status_name", lambda *a, **k: "working")
    monkeypatch.setattr(cc, "_submit", lambda client, bridge, surface, plan, name, emit, **k: submitted.append(plan))
    return submitted


def _placed(plans):
    return [(action["position"]["x"], action["position"]["y"])
            for plan in plans for phase in plan["phases"] for action in phase["actions"]]


def test_roboport_siting_flag_off_is_unchanged_and_on_avoids_claim(monkeypatch, empty_map):
    claim = _rect(*COPPER[2])
    submitted = _coverage_stubs(monkeypatch, claim)
    seen = []
    real = cc.clear_chain_positions
    monkeypatch.setattr(cc, "clear_chain_positions", lambda *a, **k: seen.append(k) or real(*a, **k))
    cc.extend_roboport_coverage(None, SimpleNamespace(), "nauvis", "player", COPPER[1], NO_EMIT)
    assert _placed(submitted) == [(122.0, -90.0)]
    assert "site_ok" not in seen[-1] and seen[-1]["reserved_tiles"] in (None, set())
    submitted.clear()
    with use_session_config(OperationSessionConfig(roboport_hookup_siting=True)):
        cc.extend_roboport_coverage(None, SimpleNamespace(), "nauvis", "player", COPPER[1], NO_EMIT)
    assert _placed(submitted) == [COPPER[3]]
    assert claim <= seen[-1]["reserved_tiles"] and callable(seen[-1]["site_ok"])


def test_roboport_siting_falls_back_when_claims_leave_no_site(monkeypatch, empty_map):
    # A claim over the whole corridor: no claim-free port can cover the target, so today's site is used.
    submitted = _coverage_stubs(monkeypatch, _rect(-100, 300, -300, 150))
    messages = []
    with use_session_config(OperationSessionConfig(roboport_hookup_siting=True)):
        cc.extend_roboport_coverage(None, SimpleNamespace(), "nauvis", "player", COPPER[1], messages.append)
    assert _placed(submitted) == [(122.0, -90.0)]
    assert any("ROBOPORT HOOKUP SITING" in message for message in messages)


def test_prestaged_power_uses_port_footprint_under_hookup_siting(monkeypatch, empty_map):
    _coverage_stubs(monkeypatch, _rect(*COPPER[2]))
    staged = []

    def stop(*args, **kwargs):
        staged.append(kwargs)
        raise StuckError("stop after staging")

    monkeypatch.setattr(cc, "extend_power", stop)
    client = SimpleNamespace(command=lambda *a, **k: None)
    for config, footprint in ((OperationSessionConfig(), None),
                              (OperationSessionConfig(roboport_hookup_siting=True), 4)):
        with use_session_config(config), pytest.raises(StuckError):
            cc.extend_roboport_coverage(client, SimpleNamespace(), "nauvis", "player", COPPER[1], NO_EMIT)
        assert staged[-1]["consumer_footprint"] == footprint


def _guard_surplus(counts):
    return lambda client, surface, force, recipe, **kw: (counts.get(recipe, 0), ab.BASELINE_MACHINES.get(recipe, 0))


def test_pipe_conversion_donors_match_the_quota_guard(monkeypatch):
    calls = []
    counts = {"transport-belt": 1, "electronic-circuit": 1}
    monkeypatch.setattr(ab, "_host_recipe_surplus", lambda *a, **kw: calls.append(a[-1]) or _guard_surplus(counts)(*a))
    assert ab._pipe_conversion_donors(object(), "nauvis", "player") == ab._PIPE_PERMANENT_DONORS
    assert calls == []
    with use_session_config(OperationSessionConfig(quota_aware_loan_borrow=True)):
        donors = ab._pipe_conversion_donors(object(), "nauvis", "player")
        assert {"transport-belt", "electronic-circuit"}.isdisjoint(donors)
        assert "inserter" in donors
        counts["transport-belt"] = 2
        assert "transport-belt" in ab._pipe_conversion_donors(object(), "nauvis", "player")
    # Parity: every excluded donor is one the fulfilled-loan guard would restore.
    for recipe in ab._PIPE_PERMANENT_DONORS - donors:
        host, baseline = _guard_surplus({"transport-belt": 1, "electronic-circuit": 1})(None, None, None, recipe)
        minimum = ab._pipe_donor_protected_minimum(recipe, baseline)
        assert minimum > 0 and host <= minimum


class _StandingPath(Exception):
    pass


def _pipe_branch_stubs(monkeypatch, remedy):
    from orchestrator import mall_construction

    monkeypatch.setattr(mall_construction, "resume_managed_paired_mall", lambda *a, **k: None)
    monkeypatch.setattr(mall_construction, "resume_for_item", lambda *a, **k: None)
    monkeypatch.setattr(ab, "_ensure_chemical_ladder_predecessor", lambda *a, **k: None)
    monkeypatch.setattr(ab, "_is_pre_core_temporary_mall_item", lambda *a, **k: False)
    monkeypatch.setattr(ab, "_is_post_ac_finite_batch_item", lambda *a, **k: False)
    monkeypatch.setattr(ab, "_StandingProducerCensus", lambda *a, **k: None)
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", None)
    monkeypatch.setattr(ab, "_pipe_is_temporary_batch", lambda *a, **k: False)
    monkeypatch.setattr(live_base, "find_line", lambda *a, **k: None)
    monkeypatch.setattr(live_base, "available_items", lambda *a, **k: {"transport-belt": 300})
    monkeypatch.setattr(ab, "_host_recipe_surplus", _guard_surplus({"transport-belt": 1, "electronic-circuit": 1}))
    monkeypatch.setattr(ab, "_effective_mall_stock_gate", lambda *a, **k: None)
    monkeypatch.setattr(ab, "_standing_mall_stock_target", lambda *a, **k: None)

    def standing(*a, **k):
        raise _StandingPath()

    monkeypatch.setattr(ab, "_plan_line", standing)
    borrows = []
    monkeypatch.setattr(ab, "_start_bootstrap_loan",
                        lambda *a, **k: borrows.append(k["allowed_original_recipes"]) or remedy)
    return borrows


def _produce_pipe():
    ab.ensure_produced(object(), SimpleNamespace(), "nauvis", "player", "pipe", (0.0, 0.0), NO_EMIT,
                       upgrade_bootstrap=False, stock_target=100, allow_promotion=False)


def test_pipe_branch_opens_standing_cell_when_no_donor_converts(monkeypatch):
    borrows = _pipe_branch_stubs(monkeypatch, None)
    with pytest.raises(StuckError) as refused:
        _produce_pipe()
    assert refused.value.code == "pipe_permanent_slot_unavailable"
    assert borrows == [ab._PIPE_PERMANENT_DONORS]
    with use_session_config(OperationSessionConfig(quota_aware_loan_borrow=True)), pytest.raises(_StandingPath):
        _produce_pipe()
    assert "transport-belt" not in borrows[-1]


def test_pipe_branch_still_converts_a_borrowable_donor(monkeypatch):
    borrows = _pipe_branch_stubs(monkeypatch, "converted borrowed inserter producer into the permanent pipe mall")
    with use_session_config(OperationSessionConfig(quota_aware_loan_borrow=True)), \
            pytest.raises(ab.ProductionPrerequisiteDeferred) as converting:
        _produce_pipe()
    assert converting.value.code == "pipe_permanent_slot_conversion"
    assert "inserter" in borrows[-1] and "transport-belt" not in borrows[-1]


def _boiler_loan(**overrides):
    fields = dict(original_recipe="copper-cable", target_item="boiler", target_count=1, side="left",
                  requester_position=(42.5, 38.5), current_recipe="stone-furnace", step_recipe="stone-furnace",
                  step_target_count=1, step_baseline_finished=957, step_required_crafts=1, step_minimum_crafts=1)
    return MallBootstrapLoan(**{**fields, **overrides})


def _stone_wait(loan, *, crafts_done=0, item="stone", **row):
    # The C0-w3_c6_green_labs-s206152 decision-247 receipt, trimmed to the fields the guard reads.
    inputs = {item: {"reason": "verified_exhaustion", "reachable": 0, "incoming": 0, "missing_next_craft": 5, **row}}
    return ab.ProductionPrerequisiteDeferred(
        "boiler loan at (39.5, 38.5): requester cannot satisfy the next craft",
        code="mall_loan_input_unavailable", state="supply_wait",
        details={"group": loan.live_group, "crafts_done": crafts_done, "inputs": inputs,
                 "blocked_inputs": {item: 5}},
    )


def test_raw_inputs_exhausting_loan_needs_unstarted_verified_raw_exhaustion():
    loan = _boiler_loan()
    assert ab._raw_inputs_exhausting_loan(loan, _stone_wait(loan)) == []
    with use_session_config(OperationSessionConfig(exhausted_loan_restore=True)):
        assert ab._raw_inputs_exhausting_loan(loan, _stone_wait(loan)) == ["stone"]
        for wait in (_stone_wait(loan, crafts_done=1), _stone_wait(loan, reachable=3), _stone_wait(loan, incoming=5),
                     _stone_wait(loan, reason="stock_outside_owner_scope"), _stone_wait(loan, item="iron-plate")):
            assert ab._raw_inputs_exhausting_loan(loan, wait) == []
        proposed = _boiler_loan(proposed=True)
        assert ab._raw_inputs_exhausting_loan(proposed, _stone_wait(proposed)) == []


def test_submit_bootstrap_loan_returns_donor_on_exhausted_raw_input(monkeypatch):
    loan = _boiler_loan()
    restored = []

    def advance(*a, **k):
        raise _stone_wait(loan)

    monkeypatch.setattr(ab, "_advance_bootstrap_loan", advance)
    monkeypatch.setattr(ab, "_restore_bootstrap_loan", lambda *a, **k: restored.append(k["reason"]))
    with pytest.raises(ab.ProductionPrerequisiteDeferred) as kept:
        ab._submit_bootstrap_loan(object(), SimpleNamespace(), "nauvis", "player", loan, NO_EMIT)
    assert restored == [] and "donor_restored" not in kept.value.details
    with use_session_config(OperationSessionConfig(exhausted_loan_restore=True)), \
            pytest.raises(ab.ProductionPrerequisiteDeferred) as returned:
        ab._submit_bootstrap_loan(object(), SimpleNamespace(), "nauvis", "player", loan, NO_EMIT)
    assert returned.value.code == "mall_loan_input_unavailable"
    assert returned.value.details["donor_restored"] is True
    assert returned.value.details["raw_inputs_exhausted"] == ["stone"]
    assert len(restored) == 1 and "stone" in restored[0]


def test_fresh_borrow_refuses_while_raw_input_is_absent(monkeypatch):
    monkeypatch.setitem(recipe_data.LINE_RECIPES, "boiler", {
        "machine": "assembling-machine-1", "ingredients": ["stone-furnace", "pipe"], "amounts": [1, 4]})
    monkeypatch.setitem(recipe_data.LINE_RECIPES, "stone-furnace", {
        "machine": "assembling-machine-1", "ingredients": ["stone"], "amounts": [5]})
    network = {"pipe": 150}
    monkeypatch.setattr(ab, "_bootstrap_loan_stock", lambda *a, **k: (dict(network), dict(network)))
    monkeypatch.setattr(ab, "active_bootstrap_loans", lambda *a, **k: [])
    monkeypatch.setattr(ab, "_uncommissioned_paired_mall_origins", lambda: frozenset())
    borrows = []
    monkeypatch.setattr(ab, "_borrow_free_mall_cell", lambda *a, **k: borrows.append(a[3]))
    client = SimpleNamespace(command=lambda *a, **k: None)

    def borrow():
        return ab._start_bootstrap_loan(client, SimpleNamespace(), "nauvis", "player", "boiler", 1, (0.0, 0.0), NO_EMIT)

    assert borrow() is None and borrows == ["boiler"]
    with use_session_config(OperationSessionConfig(exhausted_loan_restore=True)):
        with pytest.raises(ab.ProductionPrerequisiteDeferred) as refused:
            borrow()
        assert refused.value.code == "loan_raw_input_unavailable"
        assert refused.value.details["raw_inputs"] == {"stone": 5}
        assert borrows == ["boiler"]
        network["stone"] = 2  # Some stone reaches the network: borrowing proceeds and waits as before.
        assert borrow() is None and borrows == ["boiler", "boiler"]


def test_pole_self_borrow_fallback_breaks_power_bridge_self_deadlock(monkeypatch):
    from orchestrator import mall_construction

    monkeypatch.setitem(recipe_data.LINE_RECIPES, "medium-electric-pole", {
        "machine": "assembling-machine-1", "ingredients": ["iron-stick", "steel-plate", "copper-plate"], "amounts": [4, 2, 2],
    })
    monkeypatch.setattr(mall_construction, "resume_managed_paired_mall", lambda *a, **k: None)
    monkeypatch.setattr(mall_construction, "resume_for_item", lambda *a, **k: None)
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", None)
    monkeypatch.setattr(ab, "_is_pre_core_temporary_mall_item", lambda *a, **k: False)
    monkeypatch.setattr(ab, "_is_post_ac_finite_batch_item", lambda *a, **k: False)
    monkeypatch.setattr(ab, "_StandingProducerCensus", lambda *a, **k: SimpleNamespace())
    monkeypatch.setattr(ab, "_standing_mall_stock_target", lambda *a, **k: 5)
    monkeypatch.setattr(ab, "_effective_mall_stock_gate", lambda *a, **k: 5)
    monkeypatch.setattr(ab, "_refresh_mall_cell", lambda *a, **k: None)
    monkeypatch.setattr(ab, "_mineable", lambda item: False)
    monkeypatch.setattr(
        ab, "_plan_line",
        lambda *a, **k: SimpleNamespace(
            existing=None, desired_machines=1, machine_type="assembling-machine-1",
            recipe="medium-electric-pole", promote_to_line=False,
            spec={"machine": "assembling-machine-1", "set_recipe": True},
        ),
    )
    monkeypatch.setattr(ab, "_reserve_compact_mall_project", lambda *a, **k: None)

    def fail_bridge(*a, **k):
        raise ab.StuckError(
            "power_bridge needs material the base does not have -- medium-electric-pole: need 4, short 4",
            code="material_shortage", state="planned",
        )

    monkeypatch.setattr(ab, "_build_assembled_stage", fail_bridge)
    borrowed = []
    monkeypatch.setattr(
        ab, "_rationed_mall_batch",
        lambda *a, **k: (borrowed.append((a[4], k.get("force_temporary"), k.get("reuse_only"))) or True),
    )

    # Default off: re-raises original StuckError.
    with pytest.raises(ab.StuckError) as exc:
        ab.ensure_produced(
            SimpleNamespace(), SimpleNamespace(), "nauvis", "player", "medium-electric-pole",
            (0.0, 0.0), NO_EMIT, upgrade_bootstrap=False, stock_target=5,
        )
    assert exc.value.code == "material_shortage"
    assert borrowed == []

    # Opt-in on: falls back to borrowing an already-powered mall cell.
    with use_session_config(OperationSessionConfig(pole_self_borrow_fallback=True)):
        with pytest.raises(ab.ProductionPrerequisiteDeferred) as deferred:
            ab.ensure_produced(
                SimpleNamespace(), SimpleNamespace(), "nauvis", "player", "medium-electric-pole",
                (0.0, 0.0), NO_EMIT, upgrade_bootstrap=False, stock_target=5,
            )
    assert deferred.value.code == "temporary_mall_batch"
    assert deferred.value.details["reason"] == "pole_self_shortage"
    assert borrowed == [("medium-electric-pole", True, True)]


def test_wave4_variant_jsons_are_single_flag_diffs():
    base = json.loads((ROOT / "docs/rl/laya_variants/ops-steel-seed-finite.json").read_text())
    expected = {
        "ops-steel-roboport-hookup-siting.json": "ops_roboport_hookup_siting",
        "ops-steel-quota-aware-loan-borrow.json": "ops_quota_aware_loan_borrow",
        "ops-steel-exhausted-loan-restore.json": "ops_exhausted_loan_restore",
        "ops-steel-pole-self-borrow-fallback.json": "ops_pole_self_borrow_fallback",
    }
    for name, flag in expected.items():
        data = json.loads((ROOT / "docs/rl/laya_variants" / name).read_text())
        assert data["variant_id"] == name.removesuffix(".json")
        assert data["catalog"] == base["catalog"]
        assert flag not in base["settings"]
        assert data["settings"] == {**base["settings"], flag: True}
