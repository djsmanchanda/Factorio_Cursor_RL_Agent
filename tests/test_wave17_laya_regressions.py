# Path: tests/test_wave17_laya_regressions.py | Purpose: Replay Wave 17 loan, production retry, and paired mall failures.

from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab, dedicated_science, mall_construction
from orchestrator.operation_session import DeterministicSession
from orchestrator.parts_mall import MaterialShortage
from training.laya_guided_policy import GuidedPolicy, load_preferences
from training.laya_ops_runner import OPS_CATALOG, WAIT_EXPIRY, add_producing_retry_facts


SURFACE, FORCE = "nauvis", "player"
REFERENCE = (3.0, -1.0)
POLE = "medium-electric-pole"
CABLE = "copper-cable"


@pytest.fixture
def pole_loan(monkeypatch):
    loan = ab.MallBootstrapLoan(
        original_recipe=CABLE, target_item=POLE, target_count=24, spare_target_count=24,
        requester_position=(36.5, 33.5), side="left", current_recipe=POLE,
        step_recipe=POLE, step_target_count=24, step_baseline_finished=2372,
        step_required_crafts=24, step_minimum_crafts=24,
        completed_step_targets=((CABLE, 48), ("iron-stick", 97)),
    )
    monkeypatch.setitem(ab.LINE_RECIPES, POLE, {
        "ingredients": (CABLE, "iron-stick", "steel-plate"), "amounts": (2, 4, 2),
    })
    monkeypatch.setattr(ab, "_loan_machine_status", lambda *_: "item_ingredient_shortage")
    monkeypatch.setattr(ab, "_bootstrap_loan_products_finished", lambda *_: 2372)
    monkeypatch.setattr(ab.live_base, "loan_cell_input_supply",
                        lambda *args: (0, 0, 0) if args[-2] == CABLE else (8, 100, 0))
    monkeypatch.setattr(ab, "_deliver_blocked_mall_input", lambda *_: {})
    return loan


def test_wave17_d174_starved_pole_loan_returns_its_cable_assembler(monkeypatch, pole_loan):
    def observe_waiting_loan(client, _bridge, surface, force, loan, emit, **_):
        ab._report_starved_loan(client, surface, force, loan, SimpleNamespace(recipe=POLE), 2372, emit=emit)

    monkeypatch.setattr(ab, "_advance_bootstrap_loan", observe_waiting_loan)
    restored = []
    monkeypatch.setattr(ab, "_restore_bootstrap_loan", lambda *args, **_: restored.append(args[4]))
    with pytest.raises(ab.ProductionPrerequisiteDeferred) as blocked:
        ab._submit_bootstrap_loan(SimpleNamespace(command=None), object(), SURFACE, FORCE,
                                  pole_loan, print, reference_point=REFERENCE)
    assert blocked.value.code == "mall_loan_input_unavailable"
    assert blocked.value.details["blocked_inputs"] == {CABLE: 2}
    assert blocked.value.details["donor_restored"] is True
    assert [loan.machine_position for loan in restored] == [(33.5, 33.5)]


@pytest.mark.parametrize("incoming", [0, 2])
def test_wave17_d175_unfunded_shared_tap_falls_back_to_its_loaned_donor(monkeypatch, pole_loan, incoming):
    class LiveCell:
        recipe = POLE

        def restore(self, *_args, **_kwargs):
            assert self.recipe == POLE
            self.recipe = CABLE

    cell = LiveCell()
    provider = pole_loan.provider_position
    excluded = frozenset({(152.5, 31.5)})
    monkeypatch.setattr(ab, "_ensure_chemical_ladder_predecessor", lambda *_: None)
    monkeypatch.setattr(ab, "_effective_mall_stock_gate", lambda *_a, **_k: None)
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", None)
    monkeypatch.setattr(ab, "MANAGED_INTERMEDIATE_SOURCES", {})
    monkeypatch.setattr(ab, "_MALL_STOCK_GATE_FLOORS", {})
    monkeypatch.setattr(ab, "_transferable_or_available_stock", lambda *_: {})
    monkeypatch.setattr(ab, "active_bootstrap_loans", lambda *_: [pole_loan] if cell.recipe == POLE else [])
    monkeypatch.setattr(ab, "_restore_bootstrap_loan", cell.restore)
    monkeypatch.setattr(ab.live_base, "loan_cell_input_supply",
                        lambda *args: (0, 0, incoming) if args[-2] == CABLE else (8, 100, 0))
    monkeypatch.setattr(ab, "_rationed_mall_batch", lambda *_a, **_k: False)
    monkeypatch.setattr(ab, "_refresh_mall_cell", lambda *_a, **_k: provider)
    monkeypatch.setattr(ab, "_complete_material_producer", lambda *_a, **_k: None)
    monkeypatch.setattr(ab, "_allocate_dynamic_belt_capacity", lambda *_: False)
    monkeypatch.setattr(ab, "_serve_healthy_line", lambda *_a, **_k: provider)

    def plan_line(*_a, **kwargs):
        assert kwargs["dedicated_positions"] == excluded
        existing = (SimpleNamespace(working_count=1, machine_positions=[pole_loan.machine_position])
                    if cell.recipe == CABLE else None)
        return SimpleNamespace(existing=existing, at_size=True, promote_to_line=False, production_target=2)

    monkeypatch.setattr(ab, "_plan_line", plan_line)
    monkeypatch.setattr(dedicated_science, "owns_shared_intermediate", lambda *_: True)
    monkeypatch.setattr(dedicated_science, "dedicated_machine_positions", lambda *_: excluded)

    def advance(*_, **kwargs):
        assert kwargs["shared_stock"] and kwargs["logistic_target"] == 2
        raise MaterialShortage("dedicated_science_copper-cable_1", {POLE: 24}, {})

    monkeypatch.setattr(dedicated_science, "advance_science_line", advance)
    session = DeterministicSession.__new__(DeterministicSession)
    session.ops_dedicated_science_lines = True
    session.client = SimpleNamespace(command=None)
    session.bridge = SimpleNamespace()
    session.reference_point, session.emit = REFERENCE, lambda _: None
    session.invocations = SimpleNamespace(require_clear=lambda: None)

    if incoming:
        with pytest.raises(MaterialShortage) as blocked:
            session._produce(CABLE, stock_target=2)
        assert blocked.value.stage == "dedicated_science_copper-cable_1"
        assert cell.recipe == POLE
        return
    with pytest.raises(ab.ProductionPrerequisiteDeferred) as advanced:
        session._produce(CABLE, stock_target=2)
    assert advanced.value.code == "prerequisite_advanced"
    assert cell.recipe == CABLE
    assert session._produce(CABLE, stock_target=2) == provider


def test_wave17_d316_recent_producing_receipt_yields_probability_to_labs_and_green_science():
    ac = "advanced-circuit"
    producer = {"option_id": f"op.produce.{ac}", "product": ac, "family": "produce",
                "need_id": f"stock:{ac}", "params": {"item": ac, "stock_target": 6}}
    labs = {"option_id": "op.research_labs.1", "family": "research_labs", "need_id": "research:labs", "params": {}}
    green = {"option_id": "op.scale_production.dedicated.logistic-science-pack.1", "family": "scale_production",
             "need_id": "science-line:logistic-science-pack", "product": "logistic-science-pack",
             "params": {"item": "logistic-science-pack", "machines": 1}}
    wait = {"option_id": "wait.300", "family": "wait", "need_id": "wait", "params": {}}
    menu = {"options": [producer, labs, green, wait]}
    preferences = load_preferences(Path(OPS_CATALOG))
    state = {"guidelines": [{"rule_id": name} for name in preferences], "observation_digest": {
        "mission_phase": "S1", "factory_status": {"needs": [{"item": ac, "goal": 1.208}], "bottleneck": [ac]},
    }}
    policy = GuidedPolicy(seed=99605, preferences=preferences)

    def probabilities():
        return {row["option_id"]: row["probability"] for row in policy.distribution(state, menu)}

    receipt = {"operation": "produce", "params": dict(producer["params"]), "ok": True,
               "code": "producing", "tick": 870449}
    baseline = probabilities()
    add_producing_retry_facts(menu, [receipt], tick=870775)
    observed = probabilities()
    assert observed[producer["option_id"]] < baseline[producer["option_id"]]
    for option in (labs, green, wait):
        assert observed[option["option_id"]] > baseline[option["option_id"]]
    assert observed[producer["option_id"]] >= policy.epsilon / len(menu["options"])
    producer["features"].clear()
    add_producing_retry_facts(menu, [receipt], tick=receipt["tick"] + WAIT_EXPIRY)
    assert probabilities() == baseline
    producer["params"]["stock_target"] = 7
    add_producing_retry_facts(menu, [receipt], tick=870775)
    assert probabilities() == baseline


@pytest.mark.parametrize("requester_unit", [14351, 14352])
def test_wave17_owned_pole_commissioning_after_sibling_uses_same_requester(monkeypatch, requester_unit):
    owner = f"paired_mall_{POLE}"
    group = f"mall:{POLE}:left"
    groups = [group, "mall:underground-belt:right"]
    tag = "1ebf8b253fb9453f9fceff03479f77a1_0"
    allocation = ((43, 80), "left")
    machine = {"position": {"x": 44.5, "y": 81.5}, "entity": "assembling-machine-1"}
    requester = {"position": {"x": 47.5, "y": 81.5}, "entity": "requester-chest"}
    provider = {"position": {"x": 47.5, "y": 80.5}, "entity": "passive-provider-chest"}

    def plan(name, actions):
        return {"surface": SURFACE, "force": FORCE, "phases": [{"name": name, "actions": actions}]}

    def report(tick):
        return {"ok": True, "tick": tick, "failed_placements": 0, "recipe_failures": 0}

    def configured(action, unit):
        return {**action, "action_type": "configure_entity", "configuration_preconditions": {"unit_number": unit}}

    requester_settings = {**requester, "logistic_sections": [{"group": group}]}
    receipt = {"operation_id": tag[:-2], "submission": 0, "report": report(785696),
               "plan": plan(owner, [machine, requester, provider]),
               "paired_mall": {"owner": owner, "sequence": 1, "settings": [requester_settings, provider],
                               "prerequisites": []}}
    supports = {"report": report(787151), "paired_mall_commissioning": {"machine_unit": 14345, "groups": [group]},
                "plan": plan("paired_mall_supports_" + tag,
                             [configured(requester_settings, 14351), configured(provider, 14347)])}
    project = SimpleNamespace(project_id=owner, sequence=1,
                              compact_cell=SimpleNamespace(dispatch_started=True, allocation=allocation))
    monkeypatch.setattr(mall_construction, "_managed_paired_project", lambda *_: project)
    monkeypatch.setattr(ab.live_base, "construction_entity_states",
                        lambda _c, _s, _f, placements: dict.fromkeys(placements, "installed"))
    monkeypatch.setattr(mall_construction, "supports_unconfigured_recipe_preconditions", lambda *_: True)
    monkeypatch.setattr(mall_construction, "supports_guarded_configuration", lambda *_: True)
    monkeypatch.setattr(mall_construction, "compact_cell_reserved_tiles", lambda *_: set())
    monkeypatch.setattr(ab.live_base, "plan_entity_health", lambda *_: {"entities": [{"found": True, "unit": 14347}]})
    monkeypatch.setattr(mall_construction, "survey_mall_cell", lambda *_a, **_k: (
        {"unit_number": 14345, "recipe": "", "circuit_enabled": False, "gate": False},
        {"position": (47.5, 81.5), "unit_number": requester_unit, "groups": groups},
    ))
    invocations = SimpleNamespace(returned_plans=lambda **_: [receipt, supports])
    bridge = SimpleNamespace(operation_invocations=invocations)
    configured_recipes = []

    def configure(_c, _b, _s, _f, item, _entity, positions, _gate, _emit, *, preconditions, phase_name):
        configured_recipes.append(item)
        assert positions == [(44.5, 81.5)]
        assert phase_name == "paired_mall_recipe_" + tag
        guard = preconditions[positions[0]]
        assert guard["requester"]["groups"] == groups
        assert guard["requester"]["unit_number"] == 14351
        assert guard["provider"]["unit_number"] == 14347
        return report(810580)

    monkeypatch.setattr(mall_construction, "_configure_built_mall_recipes", configure)

    def resume():
        return mall_construction.resume_managed_paired_mall(
            object(), bridge, SURFACE, FORCE, POLE, REFERENCE, lambda *_a, **_k: None, lambda _: None,
        )

    if requester_unit != 14351:
        with pytest.raises(ab.StuckError) as blocked:
            resume()
        assert blocked.value.details["reason"] == "configured_supports_changed"
        assert configured_recipes == []
    else:
        assert resume() == (47.5, 80.5)
        assert configured_recipes == [POLE]
