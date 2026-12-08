# Path: tests/test_mall_bootstrap.py
# Purpose: Prove finite mall recipe loans make prerequisites, request inputs, and restore safely.

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from jsonschema import Draft7Validator

from orchestrator.mall_bootstrap import (
    MallBootstrapExternalShortage,
    MallBootstrapLoan,
    MallBootstrapStep,
    active_bootstrap_loans,
    bootstrap_external_shortages,
    bootstrap_loan_plan,
    next_bootstrap_step,
    parse_bootstrap_loan_group,
    promote_bootstrap_loan_plan,
    restore_bootstrap_loan_plan,
)
from planners.recipe_data import LINE_RECIPES
from planners.stock_gating import chest_gate, stock_gate


ROOT = Path(__file__).resolve().parents[1]
SCHEMA = Draft7Validator(json.loads(
    (ROOT / "schemas" / "build_plan.schema.json").read_text(encoding="utf-8")
))


def _install_seed_recipes(monkeypatch) -> None:
    monkeypatch.setitem(LINE_RECIPES, "requester-chest", {
        "machine": "assembling-machine-2",
        "ingredients": ["advanced-circuit", "electronic-circuit", "steel-chest"],
        "amounts": [1, 3, 1], "product_amount": 1, "craft_time": 0.5,
    })
    monkeypatch.setitem(LINE_RECIPES, "steel-chest", {
        "machine": "assembling-machine-2",
        "ingredients": ["steel-plate"],
        "amounts": [8], "product_amount": 1, "craft_time": 0.5,
    })


def _loan(current: str = "copper-cable") -> MallBootstrapLoan:
    return MallBootstrapLoan(
        original_recipe="copper-cable", target_item="requester-chest",
        target_count=2, side="right", requester_position=(39.5, 32.5),
        current_recipe=current,
    )


def test_missing_prerequisite_is_made_before_two_requester_chests(monkeypatch) -> None:
    _install_seed_recipes(monkeypatch)
    stock = {
        "advanced-circuit": 0, "electronic-circuit": 20,
        "steel-chest": 2, "plastic-bar": 10, "copper-cable": 20,
    }

    step = next_bootstrap_step("requester-chest", 2, stock, stock)

    assert step == MallBootstrapStep("advanced-circuit", 2, 2)


def test_root_step_targets_exactly_two_seed_chests(monkeypatch) -> None:
    _install_seed_recipes(monkeypatch)
    stock = {"advanced-circuit": 2, "electronic-circuit": 6, "steel-chest": 2}

    assert next_bootstrap_step("requester-chest", 2, stock, stock) == (
        MallBootstrapStep("requester-chest", 2, 2)
    )
    assert next_bootstrap_step(
        "requester-chest", 2, stock, {**stock, "requester-chest": 2},
    ) is None


def test_reserved_prerequisite_causes_extra_production(monkeypatch) -> None:
    _install_seed_recipes(monkeypatch)
    usable = {
        "advanced-circuit": 2, "electronic-circuit": 2,
        "steel-chest": 2, "iron-plate": 50, "copper-cable": 20,
    }
    actual = {**usable, "electronic-circuit": 6}

    step = next_bootstrap_step("requester-chest", 2, usable, actual)

    assert step == MallBootstrapStep("electronic-circuit", 10, 4)


def test_external_shortage_is_exposed_instead_of_ignored(monkeypatch) -> None:
    monkeypatch.setitem(LINE_RECIPES, "assembling-machine-2", {
        "machine": "assembling-machine-2",
        "ingredients": ["assembling-machine-1", "steel-plate"],
        "amounts": [1, 2], "product_amount": 1, "craft_time": 0.5,
    })
    monkeypatch.setitem(LINE_RECIPES, "assembling-machine-1", {
        "machine": "assembling-machine-2", "ingredients": ["iron-plate"],
        "amounts": [9], "product_amount": 1, "craft_time": 0.5,
    })
    stock = {
        "assembling-machine-1": 1, "iron-plate": 100, "steel-plate": 0,
        "assembling-machine-2": 0,
    }

    assert bootstrap_external_shortages(
        "assembling-machine-2", 1, stock, stock,
    ) == (MallBootstrapExternalShortage("steel-plate", 2),)


def test_craftable_shortage_stays_inside_the_rotating_assembler(monkeypatch) -> None:
    monkeypatch.setitem(LINE_RECIPES, "fast-inserter", {
        "machine": "assembling-machine-2", "ingredients": ["inserter"],
        "amounts": [1], "product_amount": 1, "craft_time": 0.5,
    })
    monkeypatch.setitem(LINE_RECIPES, "inserter", {
        "machine": "assembling-machine-2", "ingredients": ["iron-plate"],
        "amounts": [1], "product_amount": 1, "craft_time": 0.5,
    })
    stock = {"fast-inserter": 0, "inserter": 0, "iron-plate": 10}

    assert bootstrap_external_shortages(
        "fast-inserter", 1, stock, stock,
    ) == ()
    assert next_bootstrap_step(
        "fast-inserter", 1, stock, stock,
    ) == MallBootstrapStep("inserter", 1, 1)


def test_loan_configures_only_existing_entities_and_requests_step_inputs(
    monkeypatch,
) -> None:
    _install_seed_recipes(monkeypatch)
    plan = bootstrap_loan_plan(
        _loan(), MallBootstrapStep("advanced-circuit", 2, 2),
    )
    actions = plan["phases"][0]["actions"]
    requester = next(action for action in actions if action["entity"] == "requester-chest")

    assert {action["action_type"] for action in actions} == {"configure_entity"}
    assert requester["logistic_sections"][0]["requests"] == [
        {"name": "plastic-bar", "count": 2},
        {"name": "copper-cable", "count": 4},
        {"name": "electronic-circuit", "count": 2},
    ]
    assert requester["logistic_sections"][0]["multiplier"] == 3
    # Bounded headroom: 2 step crafts ask for ceil(2 * 1.2), never the exact
    # count, so the machine never idles on a dry requester (2026-09-03).
    assert requester["clear_logistic_groups"] == [
        "mall:copper-cable",
        "mall:copper-cable:right",
        _loan().group,
    ]
    assert actions[0]["entity"] == "assembling-machine-1"
    assert actions[1] is requester and requester["stamp_loan_baseline"]
    assert requester["logistic_sections"][0]["group"].startswith(
        "mall-bootstrap:v4:"
    )
    provider = next(
        action for action in actions
        if action["entity"] == "passive-provider-chest"
    )
    assert provider["clear_inventory_limit"] is True
    assert not list(SCHEMA.iter_errors(plan))


def test_restore_clears_only_unique_loan_group(monkeypatch) -> None:
    _install_seed_recipes(monkeypatch)
    plan = restore_bootstrap_loan_plan(_loan("requester-chest"))
    actions = plan["phases"][0]["actions"]
    requester = next(action for action in actions if action["entity"] == "requester-chest")
    machine = next(action for action in actions if action["entity"] == "assembling-machine-1")

    assert requester["clear_logistic_groups"] == [_loan().group]
    assert requester["logistic_sections"][0]["group"] == "mall:copper-cable:right"
    assert actions.index(requester) < actions.index(machine)
    assert machine["recipe"] == "copper-cable"
    assert machine["clear_logistic_condition"] is True
    provider = next(
        action for action in actions
        if action["entity"] == "passive-provider-chest"
    )
    assert provider["clear_inventory_limit"] is True
    assert not list(SCHEMA.iter_errors(plan))


def test_empty_loan_tag_is_discovered_during_recovery_and_after_restore():
    from orchestrator.mall_bootstrap import active_bootstrap_loans
    from types import SimpleNamespace
    group = _loan().group
    for recipe in ("-", _loan().original_recipe):
        client = SimpleNamespace(command=lambda _c: f"{group}|4.5|1.5|assembling-machine-1,-|assembling-machine-2,{recipe}|releasing")
        (loan,) = active_bootstrap_loans(client, "nauvis", "player")
        assert loan.releasing and loan.current_recipe == recipe


def test_release_plan_is_configuration_only_and_preserves_tag_until_acknowledgement():
    from orchestrator.mall_bootstrap import release_bootstrap_loan_plan
    plan = release_bootstrap_loan_plan(_loan())
    action = plan["phases"][0]["actions"][0]
    assert action["action_type"] == "configure_entity" and action["release_cell"]["group"] == _loan().group
    assert not action["release_cell"]["acknowledge"]
    assert not list(SCHEMA.iter_errors(plan))
    action["action_type"] = "place_ghost"
    assert list(SCHEMA.iter_errors(plan))  # release settings never authorize construction


def test_promotion_reuses_the_borrowed_cell_as_permanent_pipe_mall() -> None:
    loan = MallBootstrapLoan(
        original_recipe="splitter", target_item="pipe", target_count=100,
        side="left", requester_position=(39.5, 32.5), current_recipe="pipe",
    )

    plan = promote_bootstrap_loan_plan(loan, stock_target=100)
    actions = plan["phases"][0]["actions"]
    requester = next(
        action for action in actions if action["entity"] == "requester-chest"
    )
    machine = next(
        action for action in actions if action["entity"] == "assembling-machine-1"
    )
    provider = next(
        action for action in actions
        if action["entity"] == "passive-provider-chest"
    )

    assert {action["action_type"] for action in actions} == {"configure_entity"}
    assert requester["clear_logistic_groups"] == [loan.group]
    assert requester["logistic_sections"][0]["group"] == "mall:pipe:left"
    assert requester["logistic_sections"][0]["requests"] == [
        {"name": "iron-plate", "count": 1},
    ]
    assert machine["recipe"] == "pipe"
    assert machine["logistic_condition"]["constant"] == 100
    assert provider["clear_inventory_limit"] is True
    assert not list(SCHEMA.iter_errors(plan))


def test_active_loan_is_recovered_from_requester_tag() -> None:
    class Client:
        def command(self, _command: str) -> str:
            return (
                "mall-bootstrap:v1:copper-cable:requester-chest:2:right|"
                "39.5|32.5|assembling-machine-1,iron-gear-wheel|"
                "assembling-machine-1,advanced-circuit"
            )

    assert active_bootstrap_loans(Client(), "nauvis", "player") == (
        MallBootstrapLoan(
            original_recipe="copper-cable", target_item="requester-chest",
            target_count=2, side="right", requester_position=(39.5, 32.5),
            current_recipe="advanced-circuit",
        ),
    )


def test_active_v2_loan_recovers_step_baseline_for_consumed_output() -> None:
    class Client:
        def command(self, _command: str) -> str:
            return (
                "mall-bootstrap:v2:copper-cable:splitter:3:left:splitter:41:3|"
                "39.5|38.5|splitter|transport-belt"
            )

    assert active_bootstrap_loans(Client(), "nauvis", "player") == (
        MallBootstrapLoan(
            original_recipe="copper-cable", target_item="splitter",
            target_count=3, side="left", requester_position=(39.5, 38.5),
            current_recipe="splitter", step_recipe="splitter",
            step_baseline_finished=41, step_required_crafts=3,
        ),
    )


def test_active_v3_loan_recovers_required_and_spare_thresholds() -> None:
    class Client:
        def command(self, _command: str) -> str:
            return (
                "mall-bootstrap:v3:copper-cable:splitter:3:50:left:splitter:"
                "41:50:3|39.5|38.5|splitter|transport-belt"
            )

    loan = active_bootstrap_loans(Client(), "nauvis", "player")[0]

    assert loan.target_count == 3
    assert loan.production_target == 50
    assert loan.step_required_crafts == 50
    assert loan.step_minimum_crafts == 3


def test_active_v4_loan_recovers_step_target_and_completed_prerequisites() -> None:
    class Client:
        def command(self, _command: str) -> str:
            return (
                "mall-bootstrap:v4:electronic-circuit:electric-mining-drill:"
                "6:8:right:electronic-circuit:18:349:18:18:"
                "iron-gear-wheel=25|50.5|32.5|splitter|electronic-circuit"
            )

    loan = active_bootstrap_loans(Client(), "nauvis", "player")[0]

    assert loan.step_target_count == 18
    assert loan.step_baseline_finished == 349
    assert loan.completed_step_targets == (("iron-gear-wheel", 25),)


def test_active_loan_recovers_when_opposite_side_machine_is_missing() -> None:
    class Client:
        def command(self, _command: str) -> str:
            return (
                "mall-bootstrap:v4:copper-cable:splitter:3:3:left:electronic-circuit:18:111:2:2:-|"
                "39.5|38.5|assembling-machine-1,electronic-circuit|-"
            )

    loans = active_bootstrap_loans(Client(), "nauvis", "player")
    assert len(loans) == 1
    loan = loans[0]
    assert loan.current_recipe == "electronic-circuit"
    assert loan.machine_name == "assembling-machine-1"
    assert loan.step_recipe == "electronic-circuit"



def test_hovering_robot_is_not_parsed_as_the_borrowed_machine() -> None:
    """2026-09-03 run killer: a logistic robot flying over the mall pad at
    survey tick was parsed as the loan's machine, so the next submit tried
    to configure_entity a logistic-robot and died on configure_target_missing.
    Only assembler tiers are usable machine identities."""
    group = (
        "mall-bootstrap:v4:iron-gear-wheel:transport-belt:128:154:left:"
        "transport-belt:150:100:12:12:-"
    )
    reply = f"{group}|39.5|38.5|logistic-robot,transport-belt|-"

    class _Client:
        def command(self, _command: str) -> str:
            return reply

    (loan,) = active_bootstrap_loans(_Client(), "nauvis", "player")

    assert loan.machine_name == "assembling-machine-1"
    assert loan.current_recipe == "transport-belt"


def test_restore_always_clears_the_provider_bar() -> None:
    for target in (None, 240):
        plan = restore_bootstrap_loan_plan(
            _loan("copper-cable"), provider_stock_target=target,
        )
        provider = next(
            action for phase in plan["phases"] for action in phase["actions"]
            if action.get("entity") == "passive-provider-chest"
        )
        assert provider["clear_inventory_limit"] is True


def _install_self_supply_recipes(monkeypatch) -> None:
    """Assemblers and drills as catalog recipes: plates, gears, and circuits
    in, finished machines out -- everything a seed-powered base can supply."""
    monkeypatch.setitem(LINE_RECIPES, "assembling-machine-1", {
        "machine": "assembling-machine-1",
        "ingredients": ["iron-plate", "iron-gear-wheel"],
        "amounts": [9, 4], "product_amount": 1, "craft_time": 0.5,
    })
    monkeypatch.setitem(LINE_RECIPES, "electric-mining-drill", {
        "machine": "assembling-machine-1",
        "ingredients": ["iron-plate", "iron-gear-wheel", "electronic-circuit"],
        "amounts": [10, 5, 3], "product_amount": 1, "craft_time": 2.0,
    })


def test_drill_batch_is_admitted_on_seed_stock(monkeypatch) -> None:
    """5-drill start: seeds consume every gifted drill, so the first mine
    expansion drills must be mall batches made from seed plates, gears, and
    circuits -- with no external capability missing."""
    _install_self_supply_recipes(monkeypatch)
    stock = {
        "iron-plate": 100, "iron-gear-wheel": 30, "electronic-circuit": 18,
        "electric-mining-drill": 0,
    }

    step = next_bootstrap_step("electric-mining-drill", 6, stock, stock)
    external = bootstrap_external_shortages(
        "electric-mining-drill", 6, stock, stock,
    )

    assert step is not None
    assert step.recipe == "electric-mining-drill"
    assert external == ()


def test_drill_batch_makes_circuits_first_when_they_are_missing(monkeypatch) -> None:
    """Without circuits flowing, the loan ladder still has everything it
    needs: cable and plates stocked means no external capability is missing
    and the deepest step is circuits, ahead of the drills themselves."""
    _install_self_supply_recipes(monkeypatch)
    stock = {
        "iron-plate": 100, "iron-gear-wheel": 30, "copper-cable": 60,
        "electronic-circuit": 0,
    }

    step = next_bootstrap_step("electric-mining-drill", 6, stock, stock)
    external = bootstrap_external_shortages(
        "electric-mining-drill", 6, stock, stock,
    )

    assert step is not None
    assert step.recipe == "electronic-circuit"
    assert external == ()


def test_drill_batch_names_raw_plate_when_cable_runs_dry(monkeypatch) -> None:
    """With no cable either, the walk bottoms out at the raw capability the
    controller must establish rather than borrowing a slot it cannot feed."""
    _install_self_supply_recipes(monkeypatch)
    stock = {
        "iron-plate": 100, "iron-gear-wheel": 30, "copper-cable": 0,
        "electronic-circuit": 0,
    }

    external = bootstrap_external_shortages(
        "electric-mining-drill", 6, stock, stock,
    )

    assert "copper-plate" in [shortage.item for shortage in external]


def test_seventh_assembler_is_a_mall_batch_on_seed_stock(monkeypatch) -> None:
    """6-AM1 start: the 6 standing cells consume every gifted assembler, so
    cells 7-8 (and the core producers) must be mall batches, not stock."""
    _install_self_supply_recipes(monkeypatch)
    stock = {
        "iron-plate": 40, "iron-gear-wheel": 20, "assembling-machine-1": 0,
    }

    step = next_bootstrap_step("assembling-machine-1", 1, stock, stock)
    external = bootstrap_external_shortages(
        "assembling-machine-1", 1, stock, stock,
    )

    assert step is not None
    assert step.recipe == "assembling-machine-1"
    assert external == ()


def test_restore_reinstates_the_original_stock_gate(monkeypatch) -> None:
    _install_seed_recipes(monkeypatch)
    plan = restore_bootstrap_loan_plan(_loan("requester-chest"), stock_gate_target=12)
    machine = next(a for a in plan["phases"][0]["actions"] if a["entity"] == "assembling-machine-1")
    # Mall providers are unbounded; without its gate a restored cell crafts forever.
    assert "clear_logistic_condition" not in machine
    assert machine["logistic_condition"] == stock_gate("copper-cable", 12)
    assert not list(SCHEMA.iter_errors(plan))


def test_a_borrowed_feedstock_cell_drops_its_chest_cap_and_gets_it_back(monkeypatch) -> None:
    _install_seed_recipes(monkeypatch)
    loan = _loan()
    borrowed = bootstrap_loan_plan(loan, MallBootstrapStep("advanced-circuit", 2, 2))
    restored = restore_bootstrap_loan_plan(_loan("requester-chest"), chest_gate_target=800)
    machine = lambda plan: next(a for a in plan["phases"][0]["actions"] if a["entity"] == "assembling-machine-1")
    # Left on, a full cable chest would hold the loan's machine off.
    assert machine(borrowed)["clear_chest_gate"] is True
    assert machine(restored)["chest_gate"] == chest_gate("copper-cable", loan.provider_position, 800)
    assert not list(SCHEMA.iter_errors(borrowed)) and not list(SCHEMA.iter_errors(restored))


def _restore_plan(provider_fill_chest: bool) -> dict:
    return restore_bootstrap_loan_plan(
        _loan("copper-cable"), provider_stock_target=240,
        provider_fill_chest=provider_fill_chest,
    )


def test_restore_clears_provider_bar() -> None:
    actions = [
        action for phase in _restore_plan(True)["phases"]
        for action in phase["actions"]
        if action.get("entity") == "passive-provider-chest"
    ]
    assert actions and all(action["clear_inventory_limit"] for action in actions)


def test_restore_clears_canonical_count_to_dedicated() -> None:
    actions = [
        action for phase in _restore_plan(False)["phases"]
        for action in phase["actions"]
        if action.get("entity") == "passive-provider-chest"
    ]
    assert actions and all(action["clear_inventory_limit"] for action in actions)


def _telemetry_loan(**overrides) -> MallBootstrapLoan:
    fields = {
        "original_recipe": "copper-cable", "target_item": "transport-belt",
        "target_count": 184, "side": "right",
        "requester_position": (39.5, 38.5),
        "current_recipe": "iron-gear-wheel",
        "step_recipe": "iron-gear-wheel", "step_target_count": 92,
        "step_baseline_finished": 40, "step_required_crafts": 52,
        "step_minimum_crafts": 52, "spare_target_count": 221,
    }
    fields.update(overrides)
    return MallBootstrapLoan(**fields)


@pytest.mark.parametrize("enabled, supply, crafts, restored, blocker", (
    (False, (0, 0, 0), 0, False, None), (True, (0, 0, 0), 0, True, None),
    (True, (0, 0, 8), 0, False, None), (True, (0, 8, 0), 0, False, "mall_loan_input_unavailable"),
    (True, (8, 0, 0), 0, False, None), (True, None, 0, False, "mall_loan_scope_unverified"),
    (True, (0, 0, 0), 1, False, "rotating_mall_prerequisite_wait"),
))
def test_final_pole_loan_replenishes_only_proven_depleted_credits(
    tmp_path, monkeypatch, enabled, supply, crafts, restored, blocker,
):
    from orchestrator import autonomous_builder as builder
    from orchestrator.material_reservations import MaterialReservationLedger

    pole = "big-electric-pole"
    monkeypatch.setitem(LINE_RECIPES, pole, {
        "machine": "assembling-machine-2", "ingredients": ["iron-stick", "steel-plate", "copper-cable"],
        "amounts": [8, 5, 4], "product_amount": 1, "craft_time": 0.5,
    })
    loan = _telemetry_loan(
        target_item=pole, current_recipe=pole, step_recipe=pole, target_count=2, spare_target_count=2,
        step_target_count=2, step_required_crafts=2, step_minimum_crafts=2,
        completed_step_targets=(("iron-stick", 16),),
    )
    stock = {"iron-plate": 100, "steel-plate": 100, "copper-cable": 100}
    broad_stock = {**stock, "iron-stick": 16}  # Another requester's WIP cannot feed this loan.
    ledger = MaterialReservationLedger(tmp_path / "script-output", episode_id="loan-test", surface="nauvis", force="player")
    ledger.declare("another-project", {"steel-plate": 7}, stock)
    revision = ledger.revision
    monkeypatch.setattr(builder, "_LOAN_INPUT_RECOVERY_ENABLED", enabled)
    monkeypatch.setattr(builder, "_MATERIAL_RESERVATION_LEDGER", ledger)
    for name, fake in {
        "_bootstrap_loan_stock": lambda *_: (broad_stock, broad_stock),
        "_bootstrap_loan_products_finished": lambda *_: 40 + crafts,
        "_missing_chemical_ladder_predecessor": lambda *_: None,
        "_emit_loan_cell_telemetry": lambda *_a, **_kw: None,
        "_deliver_cell_ingredients": lambda *_: None,
        "_loan_machine_status": lambda *_: "item_ingredient_shortage",
        "consume_wait": lambda *_: None,
    }.items():
        monkeypatch.setattr(builder, name, fake)
    monkeypatch.setattr(builder.time, "sleep", lambda _: None)
    monkeypatch.setattr(builder.live_base, "game_tick", lambda *_: 500)
    monkeypatch.setattr(builder.live_base, "transferable_items", lambda *_: stock)
    def observe(_c, _s, _f, cell, _counter, items):
        if supply is None:
            return None
        local, reachable, incoming = supply
        rows = {item: _scoped_item(requester=stock.get(item, 0)) for item in items}
        if "iron-stick" in rows:
            rows["iron-stick"] = _scoped_item(requester=local, reachable=reachable, incoming=incoming)
        return {**_scoped_observation(loan, **rows), "groups": [cell.group]}

    monkeypatch.setattr(builder.live_base, "observe_loan_cell", observe)
    plans = []
    monkeypatch.setattr(builder, "_submit", lambda _c, _b, _s, plan, *_: plans.append(plan))
    client = SimpleNamespace(command=lambda cmd: (
        '{"configuration_preconditions":1,"loan_input_recovery":1}' if cmd == "/layout_executor_capabilities" else ""
    ))

    if blocker:
        with pytest.raises(builder.ProductionPrerequisiteDeferred) as signal:
            builder._submit_bootstrap_loan(client, object(), "nauvis", "player", loan, lambda _: None)
        assert signal.value.code == blocker
    else:
        builder._submit_bootstrap_loan(client, object(), "nauvis", "player", loan, lambda _: None)

    assert ledger.revision == revision
    if not restored:
        assert not plans
        return
    machine, requester, _provider = plans[0]["phases"][0]["actions"]
    assert loan.live_group in requester["clear_logistic_groups"]
    assert machine["recipe"] == "iron-stick"
    tag = requester["logistic_sections"][0]["group"]
    original, target, count, spare, side, step, stock_target, baseline, required, minimum, credits = parse_bootstrap_loan_group(tag)
    assert (step, stock_target, required, credits) == ("iron-stick", 16, 8, ())
    resumed = MallBootstrapLoan(original, target, count, side, loan.requester_position, step,
                                spare_target_count=spare, step_recipe=step, step_target_count=stock_target,
                                step_baseline_finished=baseline, step_required_crafts=required,
                                step_minimum_crafts=minimum, completed_step_targets=credits, observed_group=tag)
    builder._submit_bootstrap_loan(client, object(), "nauvis", "player", resumed, lambda _: None)
    assert len(plans) == 1


def test_loan_input_supply_counts_only_delivery_to_its_requester():
    from orchestrator.live_base import loan_cell_input_supply

    lupa = pytest.importorskip("lupa")
    lua = lupa.LuaRuntime()
    commands = []
    lua.globals().report = commands.append
    lua.execute("""
        local force={}; local inventory={get_item_count=function(_) return 0 end}
        point={logistic_network={get_item_count=function(_) return 0 end},
                     targeted_items_deliver={{name='iron-stick',count=8},{name='steel-plate',count=4}}}
        local chest={force=force,get_inventory=function(_) return inventory end,
                     get_logistic_point=function(_) return point end}
        local machine={force=force,position={39.5,45.5},status=4,products_finished=40,
                       get_recipe=function() return {name='big-electric-pole'} end,
                       get_inventory=function(_) return inventory end}
        local surface={find_entities_filtered=function(q)
            if q.type=='logistic-container' then return {chest} end
            if q.type=='assembling-machine' then return {machine} end
            return {}
        end}
        game={surfaces={nauvis=surface},forces={player=force}}
        defines={inventory={chest=1,crafter_input=2},entity_status={item_ingredient_shortage=4},
                 logistic_member_index={logistic_container=1}}
        rcon={print=report}
    """)

    def command(text):
        lua.execute(text.removeprefix("/sc "))
        return commands.pop()

    client = SimpleNamespace(command=command)
    assert loan_cell_input_supply(client, "nauvis", "player", (36.5, 45.5), (39.5, 45.5),
                                  "big-electric-pole", "iron-stick", 40) == (0, 0, 8)
    assert loan_cell_input_supply(client, "nauvis", "player", (36.5, 45.5), (39.5, 45.5),
                                  "other-recipe", "iron-stick", 40) is None
    assert loan_cell_input_supply(client, "nauvis", "player", (36.5, 45.5), (39.5, 45.5),
                                  "big-electric-pole", "iron-stick", 39) is None
    lua.execute("point.logistic_network=nil; point.targeted_items_deliver=nil")
    assert loan_cell_input_supply(client, "nauvis", "player", (36.5, 45.5), (39.5, 45.5),
                                  "big-electric-pole", "iron-stick", 40) == (0, 0, 0)


@pytest.fixture
def scoped_loan_run(monkeypatch):
    from orchestrator import autonomous_builder as builder

    _install_seed_recipes(monkeypatch)
    client = SimpleNamespace(command=lambda cmd: (
        '{"configuration_preconditions":1,"loan_input_recovery":1}' if cmd == "/layout_executor_capabilities" else ""
    ))
    current = SimpleNamespace(status="item_ingredient_shortage", counter=40, observation=None,
                              stock={}, broad={}, moves=[], plans=[], restored=[])
    for name, fake in {
        "_bootstrap_loan_stock": lambda *_: (current.broad, current.broad),
        "_bootstrap_loan_products_finished": lambda *_: current.counter,
        "_missing_chemical_ladder_predecessor": lambda *_: None,
        "_emit_loan_cell_telemetry": lambda *_a, **_kw: None,
        "_deliver_cell_ingredients": lambda *_: None,
        "_loan_machine_status": lambda *_: current.status,
        "_submit": lambda _c, _b, _s, plan, *_: current.plans.append(plan),
        "_restore_bootstrap_loan": lambda *_a, **_kw: current.restored.append(True),
        "consume_wait": lambda *_: None,
    }.items():
        monkeypatch.setattr(builder, name, fake)
    monkeypatch.setattr(builder, "_LOAN_INPUT_RECOVERY_ENABLED", True)
    monkeypatch.setattr(builder, "_MATERIAL_RESERVATION_LEDGER", None)
    monkeypatch.setattr(builder.time, "sleep", lambda _: None)
    monkeypatch.setattr(builder.live_base, "game_tick", lambda *_: 500)
    monkeypatch.setattr(builder.live_base, "transferable_items", lambda *_: current.stock)
    monkeypatch.setattr(builder.live_base, "observe_loan_cell", lambda *_: current.observation)

    def deliver(_c, _s, _f, identity, counter, item, amount, limit, protected):
        current.moves.append((identity, counter, item, amount, limit, protected))
        return limit

    monkeypatch.setattr(builder.live_base, "deliver_loan_input", deliver)
    current.run = lambda loan: builder._submit_bootstrap_loan(
        client, object(), "nauvis", "player", loan, lambda _: None,
    )
    current.client = client
    return current


@pytest.mark.integration
def test_guarded_restore_requires_current_units_and_capable_executor(monkeypatch):
    from orchestrator import autonomous_builder as builder, mall_construction

    loan = _telemetry_loan(machine_unit=123, requester_unit=456)
    monkeypatch.setattr(builder, "_LOAN_INPUT_RECOVERY_ENABLED", True)
    monkeypatch.setattr(builder, "mall_slot_uses_shared_provider", lambda *_: False)
    client = SimpleNamespace(command=lambda _: '{"configuration_preconditions":1}')
    submissions = []
    monkeypatch.setattr(builder, "_submit", lambda _c, _b, _s, plan, *_: submissions.append(plan))
    def restore():
        builder._restore_bootstrap_loan(client, object(), "nauvis", "player", loan, lambda _: None,
                                        reason="owned stock delivered")
    with pytest.raises(builder.ProductionPrerequisiteDeferred, match="executor"):
        restore()
    assert not submissions
    client.command = lambda _: '{"configuration_preconditions":1,"loan_input_recovery":1}'
    cell = {"unit_number": 124, "recipe": "", "gate": False, "circuit_enabled": False}
    chest = {"unit_number": 456, "groups": [loan.live_group]}
    monkeypatch.setattr(mall_construction, "survey_mall_cell", lambda *_a, **_k: (cell, chest))
    with pytest.raises(builder.ProductionPrerequisiteDeferred, match="changed before donor restoration"):
        restore()
    assert len(submissions) == 1
    cell["unit_number"] = 123
    restore()
    first = submissions[-2]["phases"][0]["actions"][0]
    assert first["configuration_preconditions"]["unit_number"] == 123
    assert first["configuration_preconditions"]["requester"]["groups"] == [loan.live_group]
    assert first["recipe"] == loan.original_recipe


def _scoped_item(**counts):
    return {
        "aggregate": 0, "transferable": 0, "source_free": counts.get("transferable", 0),
        "requester": 0, "assembler_input": 0, "feeding": 0,
        "incoming": 0, "reachable": 0, "exclusive_request": True, "provider": 0,
        "assembler_output": 0, "output_hand": 0, **counts,
    }


def _scoped_observation(loan, **items):
    return {
        "tick": 605535, "machine_unit": 123, "requester_unit": 456, "groups": [loan.live_group],
        "status": "item_ingredient_shortage", "crafting": False, "network_id": 1,
        "gate": {"signal": loan.step_recipe, "comparator": "<", "constant": loan.step_target_count},
        "circuit_enabled": False, "items": items,
    }


@pytest.mark.integration
def test_run05_requester_loan_reopens_only_depleted_steel_and_restores_after_three(
    scoped_loan_run, monkeypatch,
):
    from dataclasses import replace
    from orchestrator import autonomous_builder as builder

    item = "requester-chest"
    loan = _telemetry_loan(
        target_item=item, current_recipe=item, step_recipe=item, target_count=3, spare_target_count=3,
        step_target_count=3, step_required_crafts=2, step_minimum_crafts=2,
        completed_step_targets=(("steel-chest", 2),),
    )
    run = scoped_loan_run
    run.stock = {item: 1, "steel-plate": 80, "advanced-circuit": 2, "electronic-circuit": 9}
    run.broad = run.stock
    run.observation = _scoped_observation(loan, **{
        item: _scoped_item(aggregate=1, transferable=1, provider=1),
        "steel-chest": _scoped_item(), "advanced-circuit": _scoped_item(requester=2),
        "electronic-circuit": _scoped_item(requester=9),
    })
    current = loan
    monkeypatch.setattr(builder, "active_bootstrap_loans", lambda *_: [current])
    monkeypatch.setattr(builder, "_independent_mall_ready", lambda *_: False)
    monkeypatch.setattr(builder, "_mall_promotion_host_surplus", lambda *_: (2, 2))
    monkeypatch.setattr(builder, "_unfunded_ladder_ingredient", lambda *_: pytest.fail("loan was already admitted"))

    def service():
        return builder._rationed_mall_batch(
            run.client, object(), "nauvis", "player", item, 3, (0, 0), lambda _: None,
        )

    def reobserve(plan):
        assert not list(SCHEMA.iter_errors(plan))
        actions = plan["phases"][0]["actions"]
        request = next(a for a in actions if a["entity"] == "requester-chest")
        group = request["logistic_sections"][0]["group"]
        _, _, _, _, _, recipe, target, baseline, required, minimum, credits = parse_bootstrap_loan_group(group)
        return replace(loan, current_recipe=recipe, step_recipe=recipe, step_target_count=target,
                       step_baseline_finished=baseline, step_required_crafts=required,
                       step_minimum_crafts=minimum, completed_step_targets=credits, observed_group=group)

    assert service()
    assert len(run.plans) == 1
    machine = run.plans[0]["phases"][0]["actions"][0]
    assert machine["configuration_preconditions"]["loan_retarget"] == {
        "products_finished": 40, "exhausted_item": "steel-chest",
    }
    current = reobserve(run.plans[0])
    assert (current.step_recipe, current.step_required_crafts, current.completed_step_targets) == ("steel-chest", 2, ())

    run.stock["steel-chest"] = 2
    run.counter = 42
    assert service()
    current = reobserve(run.plans[1])
    assert (current.step_recipe, current.step_required_crafts) == (item, 2)

    run.counter = 44
    run.stock[item] = 3
    run.observation = _scoped_observation(current, **{item: _scoped_item(aggregate=3, transferable=3, provider=3)})
    assert service()
    assert run.restored == [True] and len(run.plans) == 2


@pytest.mark.integration
def test_run07_partial_loan_reports_foreign_stock_and_can_take_only_released_units(
    scoped_loan_run, monkeypatch, tmp_path,
):
    from orchestrator import autonomous_builder as builder
    from orchestrator.material_reservations import MaterialReservationLedger

    loan = _telemetry_loan(target_item="advanced-circuit", current_recipe="advanced-circuit",
                           step_recipe="advanced-circuit", target_count=12, spare_target_count=12,
                           step_target_count=12, step_required_crafts=12, step_minimum_crafts=12)
    run = scoped_loan_run
    run.counter = 51
    run.stock = {}
    run.broad = {"electronic-circuit": 35}
    run.observation = _scoped_observation(loan, **{
        "advanced-circuit": _scoped_item(),
        "plastic-bar": _scoped_item(requester=30),
        "copper-cable": _scoped_item(requester=24),
        "electronic-circuit": _scoped_item(aggregate=35),
    })
    monkeypatch.setattr(builder, "active_bootstrap_loans", lambda *_: [loan])

    def service():
        return builder._service_bootstrap_loan(
            run.client, object(), "nauvis", "player", loan.target_item, (0, 0), lambda _: None,
        )

    with pytest.raises(builder.ProductionPrerequisiteDeferred) as inaccessible:
        service()
    assert inaccessible.value.details["inputs"]["electronic-circuit"]["reason"] == "stock_outside_owner_scope"
    assert not run.moves and not run.plans and not run.restored

    run.stock["electronic-circuit"] = 3
    run.observation["items"]["electronic-circuit"] = _scoped_item(aggregate=35, transferable=3)
    ledger = MaterialReservationLedger(tmp_path, episode_id="run07", surface="nauvis", force="player")
    ledger.declare("other-owner", {"electronic-circuit": 3}, run.stock)
    monkeypatch.setattr(builder, "_MATERIAL_RESERVATION_LEDGER", ledger)

    with pytest.raises(builder.ProductionPrerequisiteDeferred) as refusal:
        service()
    assert refusal.value.code == "mall_loan_input_unavailable"
    assert refusal.value.details["inputs"]["electronic-circuit"]["reason"] == "foreign_reserved"
    assert refusal.value.details["remaining_crafts"] == 1
    assert not run.moves and not run.plans and not run.restored

    run.stock["electronic-circuit"] = 4
    run.observation["items"]["electronic-circuit"]["transferable"] = 4
    run.observation["items"]["electronic-circuit"]["source_free"] = 4
    service()
    [(identity, counter, item, _, limit, protected)] = run.moves
    assert (identity.group, identity.machine_unit, counter) == (loan.live_group, 123, 51)
    assert (item, limit, protected, run.counter) == ("electronic-circuit", 1, 3, 51)
    run.observation["items"][item] = _scoped_item(aggregate=35, requester=1, incoming=1)
    service()
    assert len(run.moves) == 1
    run.counter = 52
    run.stock["advanced-circuit"] = 12
    run.observation["items"]["advanced-circuit"] = _scoped_item(aggregate=12, transferable=12, provider=12)
    service()
    assert run.restored == [True] and not run.plans


@pytest.mark.integration
def test_run06_completed_refinery_without_output_receipt_preserves_generation(scoped_loan_run, monkeypatch):
    from orchestrator import autonomous_builder as builder

    item = "oil-refinery"
    monkeypatch.setitem(LINE_RECIPES, item, {
        "machine": "assembling-machine-2", "ingredients": ["pipe"], "amounts": [15],
        "product_amount": 1, "craft_time": 8,
    })
    loan = _telemetry_loan(target_item=item, current_recipe=item, step_recipe=item,
                           target_count=1, spare_target_count=1, step_target_count=1,
                           step_required_crafts=1, step_minimum_crafts=1)
    run = scoped_loan_run
    run.counter = 41
    run.observation = _scoped_observation(loan, pipe=_scoped_item(), **{item: _scoped_item()})
    monkeypatch.setattr(builder, "_missing_chemical_ladder_predecessor", lambda *_: "pipe")
    with pytest.raises(builder.ProductionPrerequisiteDeferred) as refusal:
        run.run(loan)
    assert refusal.value.code == "mall_loan_output_unreconciled"
    assert refusal.value.details["crafts_done"] == 1
    assert not run.plans and not run.restored

    run.observation["items"][item]["assembler_output"] = 1
    with pytest.raises(builder.ProductionPrerequisiteDeferred) as held:
        run.run(loan)
    assert held.value.code == "mall_loan_output_wait"
    assert held.value.details["output"]["assembler_output"] == 1
    run.stock[item] = 1
    run.observation["items"][item] = _scoped_item(aggregate=1, transferable=1, provider=1)
    monkeypatch.setattr(builder.live_base, "pending_construction_items", lambda *_: {item: 1})
    with pytest.raises(builder.ProductionPrerequisiteDeferred):
        run.run(loan)
    assert not run.restored
    monkeypatch.setattr(builder.live_base, "pending_construction_items", lambda *_: {})
    run.run(loan)
    assert run.restored == [True]


@pytest.mark.integration
def test_run02_stocked_pipe_cannot_replace_the_sole_belt_donor(scoped_loan_run, monkeypatch):
    from orchestrator import autonomous_builder as builder

    assert "transport-belt" in builder._PIPE_PERMANENT_DONORS
    run = scoped_loan_run
    run.stock = {"pipe": 100, "transport-belt": 100}
    run.broad = run.stock
    monkeypatch.setattr(builder, "_independent_mall_ready", lambda *_: True)
    monkeypatch.setattr(builder, "_mall_promotion_host_surplus", lambda *_: (1, 1))
    monkeypatch.setattr(builder, "_borrow_free_mall_cell", lambda *_a, **_k: (
        "transport-belt", (45.5, 38.5), (38.0, 37.0), "right", "assembling-machine-1",
    ))
    monkeypatch.setattr(builder, "_restore_bootstrap_loan", lambda *_a, **_k: None)
    with pytest.raises(builder.ProductionPrerequisiteDeferred) as refusal:
        builder._start_bootstrap_loan(
            run.client, object(), "nauvis", "player", "pipe", 100, (0, 0), lambda _: None,
            allowed_original_recipes=builder._PIPE_PERMANENT_DONORS, require_stocked_original=True,
        )
    assert refusal.value.code == "pipe_durable_supply_unavailable"
    assert refusal.value.details["donor"] == "transport-belt"
    assert refusal.value.details["stock"] == 100
    assert not run.plans


@pytest.mark.integration
def test_scoped_lua_loan_transfer_uses_only_unassigned_source_stock_and_current_identity():
    from orchestrator.live_base import LoanCellIdentity, deliver_loan_input, observe_loan_cell

    lupa = pytest.importorskip("lupa")
    lua = lupa.LuaRuntime()

    def to_python(value):
        if lupa.lua_type(value) == "table":
            items = dict(value.items())
            if items and all(isinstance(key, int) for key in items):
                return [to_python(items[key]) for key in sorted(items)]
            return {key: to_python(item) for key, item in items.items()}
        return value

    lua.globals().json_report = lambda row: json.dumps(to_python(row))
    lua.execute("""
        local player={}; local other={}
        local function inventory(qty)
          return {qty=qty, get_item_count=function() return qty end,
                  get_contents=function() return {{name='electronic-circuit',count=qty}} end,
                  insert=function(stack) qty=qty+stack.count;return stack.count end,
                  remove=function(stack)
                    local got=math.min(qty,stack.count);qty=qty-got;return got
                  end}
        end
        requester_inv=inventory(0);source_inv=inventory(5)
        local work=inventory(30);local empty=inventory(0)
        requester_point={targeted_items_deliver={},logistic_network={
                          network_id=9,get_item_count=function() return 0 end}}
        source_point={targeted_items_pickup={{name='electronic-circuit',count=1}},
                      logistic_network={network_id=9}}
        construction_ghosts={}
        inserters={}
        section={group='loan:generation-1',active=true,filters_count=1,
                 get_slot=function() return {value={name='electronic-circuit'}} end}
        local function chest(inv, mode, force, point)
          return {type='logistic-container',prototype={logistic_mode=mode},force=force,
                  get_inventory=function() return inv end,logistic_network=point and {},
                  get_logistic_point=function() return point end}
        end
        requester=chest(requester_inv,'requester',player,requester_point)
        requester.unit_number=456
        function requester.get_logistic_sections() return {sections={section}} end
        local provider=chest(empty,'passive-provider',player)
        local source=chest(source_inv,'passive-provider',player,source_point)
        machine={unit_number=123,products_finished=51,crafting_progress=0,status=4,
                 position={x=33.5,y=45.5},get_recipe=function() return {name='advanced-circuit'} end,
                 get_inventory=function() return empty end,get_output_inventory=function() return empty end,
                 get_control_behavior=function() return {connect_to_logistic_network=false,circuit_enable_disable=false} end}
        local entities={['requester-chest']=requester,['passive-provider-chest']=provider,
                        ['assembling-machine-1']=machine}
        local surface={find_entities_filtered=function(q)
            assert(q.force==player)
            if q.name then return {entities[q.name]} end
            if type(q.type)=='table' then return {requester,source,provider,chest(work,'buffer',player)} end
            if q.type=='entity-ghost' then return construction_ghosts end
            if q.type=='inserter' then return inserters end
            return {}
        end}
        game={tick=605535,surfaces={nauvis=surface},forces={player=player,other=other}}
        defines={inventory={chest=1,crafter_input=2},entity_status={item_ingredient_shortage=4},
                 logistic_member_index={logistic_container=1}}
        helpers={table_to_json=json_report}
        rcon={print=function(value) response=tostring(value) end}
    """)

    def command(payload):
        lua.execute(payload.removeprefix("/sc "))
        return lua.globals().response

    client = SimpleNamespace(command=command)
    cell = LoanCellIdentity((33.5, 45.5), (36.5, 45.5), (36.5, 44.5),
                            "assembling-machine-1", "advanced-circuit", "loan:generation-1", 123, 456)
    item = "electronic-circuit"
    row = observe_loan_cell(client, "nauvis", "player", cell, 51, [item])["items"][item]
    assert (row["aggregate"], row["transferable"], row["source_free"], row["reachable"]) == (35, 5, 4, 0)
    lua.execute("requester_point.targeted_items_deliver={{name='electronic-circuit',count=2}}")
    assert deliver_loan_input(client, "nauvis", "player", cell, 51, item, 2, 5, 3) == 0
    lua.execute("requester_point.targeted_items_deliver={}; section.group='loan:new-generation'")
    assert deliver_loan_input(client, "nauvis", "player", cell, 51, item, 2, 5, 3) is None
    lua.execute("section.group='loan:generation-1'; machine.unit_number=124")
    assert deliver_loan_input(client, "nauvis", "player", cell, 51, item, 2, 5, 3) is None
    lua.execute("machine.unit_number=123")
    lua.execute("source_point.logistic_network.network_id=2")
    assert deliver_loan_input(client, "nauvis", "player", cell, 51, item, 2, 5, 3) == 0
    assert observe_loan_cell(client, "nauvis", "player", cell, 51, [item])["items"][item]["source_free"] == 0
    lua.execute("source_point.logistic_network.network_id=9; construction_ghosts={{ghost_prototype={"
                "items_to_place_this={{name='electronic-circuit',count=1}}}}}")
    assert deliver_loan_input(client, "nauvis", "player", cell, 51, item, 2, 5, 3) == 0
    assert lua.eval("source_inv.get_item_count()") == 5
    lua.execute("construction_ghosts={}")
    assert deliver_loan_input(client, "nauvis", "player", cell, 51, item, 2, 5, 3) == 1
    assert lua.eval("requester_inv.get_item_count()") == 1
    assert lua.eval("source_inv.get_item_count()") == 4  # ledger floor plus the committed pickup
    lua.execute("source_point.logistic_network.network_id=2")
    assert deliver_loan_input(client, "nauvis", "player", cell, 51, item, 2, 5, 2, across_networks=True) is None
    lua.execute("inserters={{pickup_target=requester,drop_target=machine}}")
    assert deliver_loan_input(client, "nauvis", "player", cell, 51, item, 2, 5, 3, across_networks=True) == 0
    assert deliver_loan_input(client, "nauvis", "player", cell, 51, item, 2, 5, 2, across_networks=True) == 1
    assert lua.eval("requester_inv.get_item_count()") == 2
    assert lua.eval("source_inv.get_item_count()") == 3

    # Standing circuit repair drains its small one-craft delivery between
    # passes. Top up the same verified request window, net of incoming bots.
    lua.execute("""
        section.multiplier=20
        section.get_slot=function() return {value={name='electronic-circuit'},min=3} end
        requester_point.targeted_items_deliver={{name='electronic-circuit',count=3}}
        source_inv.insert{name='electronic-circuit',count=25027}
    """)
    assert deliver_loan_input(client, "nauvis", "player", cell, None, item, 3, 25030, 2,
                              across_networks=True, fill_request=True) == 55
    assert lua.eval("requester_inv.get_item_count()") == 57
    assert lua.eval("source_inv.get_item_count()") == 24975
    assert deliver_loan_input(client, "nauvis", "player", cell, None, item, 3, 25030, 2,
                              across_networks=True, fill_request=True) == 0


def test_loan_cell_telemetry_names_missing_ingredient_pool_and_loans(
    monkeypatch,
) -> None:
    """2026-09-06 chemical stall: a bare LOAN WAIT cannot tell a starved
    requester from pool exhaustion, loan contention, or bill accounting."""
    from orchestrator import autonomous_builder as builder

    loan = _telemetry_loan()
    other = _telemetry_loan(
        target_item="splitter", target_count=12, side="left",
        requester_position=(50.5, 32.5), current_recipe="transport-belt",
        step_recipe="transport-belt", spare_target_count=50,
    )
    monkeypatch.setattr(
        builder.live_base, "chest_contents", lambda *_a: {},
    )
    monkeypatch.setattr(builder, "mall_slot_count", lambda *_a: 6)
    monkeypatch.setattr(
        builder, "active_bootstrap_loans", lambda *_a: (loan, other),
    )
    emitted: list[str] = []
    builder._emit_loan_cell_telemetry(
        object(), "nauvis", "player", loan,
        MallBootstrapStep("iron-gear-wheel", 92, 52),
        {"transport-belt": 2}, 44, emitted.append,
        reference_point=(3.0, -1.0),
    )

    assert len(emitted) == 1
    line = emitted[0]
    assert "LOAN CELL TELEMETRY" in line
    assert "bill 2/184+221" in line
    assert "crafts 4/52" in line
    assert "missing iron-plate" in line
    assert "pool 2/8 free" in line
    assert "transport-belt:iron-gear-wheel@(42.5,38.5)" in line
    assert "splitter:transport-belt@(47.5,32.5)" in line


def test_loan_cell_telemetry_counts_the_missing_item_network_wide(
    monkeypatch,
) -> None:
    """Run 3 (2026-09-18): transferable=18 in each verdict line beside a
    loan requester holding 0 could mean a bot-delivery fault or a logistic
    coverage/segmentation fault, and the line could not tell them apart.
    The counts-AT-the-requester probe answers it with one number."""
    from orchestrator import autonomous_builder as builder

    loan = _telemetry_loan()
    monkeypatch.setattr(
        builder.live_base, "chest_contents", lambda *_a: {},
    )
    counts: dict[str, int] = {"iron-plate": 18}
    monkeypatch.setattr(
        builder.live_base, "network_item_count",
        lambda _cl, _surface, _force, _position, item: counts.get(item),
    )
    monkeypatch.setattr(builder, "mall_slot_count", lambda *_a: 6)
    monkeypatch.setattr(
        builder, "active_bootstrap_loans", lambda *_a: (loan,),
    )
    got: dict[str, object] = {}

    def _record(line: str) -> None:
        got["line"] = line

    # No reference point: the caller passes none on loan waits.
    builder._emit_loan_cell_telemetry(
        object(), "nauvis", "player", loan,
        MallBootstrapStep("iron-gear-wheel", 92, 52),
        {"iron-gear-wheel": 0}, 40, _record,
    )
    assert "missing iron-plate" in got["line"]
    assert "reachable iron-plate=18" in got["line"]

    counts["iron-plate"] = 0
    builder._emit_loan_cell_telemetry(
        object(), "nauvis", "player", loan,
        MallBootstrapStep("iron-gear-wheel", 92, 52),
        {"iron-gear-wheel": 0}, 40, _record,
    )
    assert "reachable iron-plate=0" in got["line"]


def test_loan_cell_telemetry_hides_the_reachability_probe_when_not_missing(
    monkeypatch,
) -> None:
    from orchestrator import autonomous_builder as builder

    loan = _telemetry_loan()
    called: list[object] = []

    def _never(*_a, **_k) -> dict[str, int]:
        called.append("probe")
        raise AssertionError("must not probe a satisfied line")

    monkeypatch.setattr(
        builder.live_base, "chest_contents", lambda *_a: {"iron-plate": 2},
    )
    monkeypatch.setattr(builder.live_base, "network_item_count", _never)
    monkeypatch.setattr(builder, "mall_slot_count", lambda *_a: 6)
    monkeypatch.setattr(
        builder,
        "active_bootstrap_loans",
        lambda *_a: (loan,),
    )
    money_items = {"iron-plate": 50, "iron-gear-wheel": 50}
    emitted: list[str] = []
    builder._emit_loan_cell_telemetry(
        object(), "nauvis", "player", loan,
        MallBootstrapStep("iron-gear-wheel", 92, 52),
        money_items, 44, emitted.append,
    )

    assert len(emitted) == 1
    assert "reachable" not in emitted[0] and "starved" not in emitted[0]
    assert called == []


def test_loan_cell_telemetry_names_an_empty_requester_despite_base_stock(
    monkeypatch,
) -> None:
    """C76/C77 (2026-11-06): the AC requester held plastic 0 while the base
    held 494-570, and the line said `missing -` with no probe, so delivery and
    coverage faults looked like a satisfied cell."""
    from orchestrator import autonomous_builder as builder

    loan = _telemetry_loan()
    monkeypatch.setattr(builder.live_base, "chest_contents", lambda *_a: {})
    monkeypatch.setattr(
        builder.live_base, "network_item_count",
        lambda _cl, _surface, _force, _position, item: {"iron-plate": 0}.get(item),
    )
    monkeypatch.setattr(builder, "mall_slot_count", lambda *_a: 6)
    monkeypatch.setattr(builder, "active_bootstrap_loans", lambda *_a: (loan,))
    emitted: list[str] = []
    builder._emit_loan_cell_telemetry(
        object(), "nauvis", "player", loan,
        MallBootstrapStep("iron-gear-wheel", 92, 52),
        {"iron-plate": 50}, 44, emitted.append,
    )

    assert "missing -" in emitted[0]
    assert "starved iron-plate" in emitted[0]
    # Base stock outside the requester's network: a coverage/segmentation fault.
    assert "reachable iron-plate=0" in emitted[0]


def test_loan_cell_telemetry_never_raises(monkeypatch) -> None:
    """Telemetry is zero-behavior: total probe failure still emits one
    skip marker instead of breaking the pass."""
    from orchestrator import autonomous_builder as builder

    def _boom(*_a, **_k) -> None:
        raise RuntimeError("no rcon")

    class _BadStock(dict):
        def get(self, *_a, **_k) -> None:  # noqa: ANN002, ANN003
            raise RuntimeError("no stock")

    monkeypatch.setattr(builder.live_base, "chest_contents", _boom)
    monkeypatch.setattr(builder, "mall_slot_count", _boom)
    monkeypatch.setattr(builder, "active_bootstrap_loans", _boom)
    emitted: list[str] = []
    builder._emit_loan_cell_telemetry(
        object(), "nauvis", "player", _telemetry_loan(),
        MallBootstrapStep("iron-gear-wheel", 92, 52),
        _BadStock(), 44, emitted.append,
    )

    assert len(emitted) == 1
    assert emitted[0].startswith("  LOAN CELL TELEMETRY skipped: ")


def test_stage_delivery_telemetry_counts_attempts_and_names_stock() -> None:
    """2026-09-06 oil terminal: one moved-0 pumpjack delivery, mall restock
    to 1, no further attempt logged. The attempt ordinal plus net /
    transferable / ghost-network counts distinguish "reconcile never
    re-ran" from "transfer cannot complete" from "stock locked in WIP"."""
    from orchestrator import autonomous_builder as builder

    builder._STAGE_DELIVERY_ATTEMPTS.clear()
    try:
        emitted: list[str] = []
        builder._emit_stage_delivery_telemetry(
            object(), "nauvis", "player", "crude-oil source",
            "pumpjack", 1, {"pumpjack": 0}, (-284.5, -88.5), emitted.append,
        )
        builder._emit_stage_delivery_telemetry(
            object(), "nauvis", "player", "crude-oil source",
            "pumpjack", 1, {"pumpjack": 1}, (-284.5, -88.5), emitted.append,
        )

        assert len(emitted) == 2
        # Live probes fail against a dummy client; counts fall back while
        # the attempt ordinal and net stock still discriminate the retry.
        assert (
            "STAGE DELIVERY TELEMETRY: crude-oil source pumpjack attempt 1 "
            "need 1 | net 0 " in emitted[0]
        )
        assert (
            "STAGE DELIVERY TELEMETRY: crude-oil source pumpjack attempt 2 "
            "need 1 | net 1 " in emitted[1]
        )
    finally:
        builder._STAGE_DELIVERY_ATTEMPTS.clear()


def test_stage_delivery_telemetry_never_raises(monkeypatch) -> None:
    """Telemetry is zero-behavior: total probe failure still emits one
    skip marker instead of breaking the pass."""
    from orchestrator import autonomous_builder as builder

    def _boom(*_a, **_k) -> None:
        raise RuntimeError("no rcon")

    class _BadStock(dict):
        def get(self, *_a, **_k) -> None:  # noqa: ANN002, ANN003
            raise RuntimeError("no stock")

    monkeypatch.setattr(builder.live_base, "transferable_item_count", _boom)
    monkeypatch.setattr(builder.live_base, "network_item_count", _boom)
    emitted: list[str] = []
    builder._emit_stage_delivery_telemetry(
        object(), "nauvis", "player", "crude-oil source",
        "pumpjack", 1, _BadStock(), (-284.5, -88.5), emitted.append,
    )

    assert len(emitted) == 1
    assert "STAGE DELIVERY TELEMETRY" in emitted[0]


def test_network_item_count_fails_closed_on_negative_readings(monkeypatch):
    """Run 4 (2026-09-18): the FIX-0012 reachability probe read -2..-5 more
    often than >=0, so the suffix was uninterpretable (unknown-not-zero) and
    the delivery skip predicate could skip on bogus authority. A logistic
    network inventory count cannot be negative: the probe must fail closed --
    known non-negative stays authoritative, anything else reads unknown."""
    from orchestrator import live_base

    readings = iter(["18", "0", "-3", "NONE", "garbage"])
    monkeypatch.setattr(
        live_base, "_sc", lambda _client, _lua: next(readings),
    )
    class _FakeClient:  # probe shaped like the real RCON client
        pass

    assert live_base.network_item_count(object(), "nauvis", "player", (1.0, 1.0), "iron-plate") == 18
    assert live_base.network_item_count(object(), "nauvis", "player", (1.0, 1.0), "iron-plate") == 0
    assert live_base.network_item_count(object(), "nauvis", "player", (1.0, 1.0), "iron-plate") is None
    assert live_base.network_item_count(object(), "nauvis", "player", (1.0, 1.0), "iron-plate") is None
    assert live_base.network_item_count(object(), "nauvis", "player", (1.0, 1.0), "iron-plate") is None


def test_loan_facts_are_generic_and_report_only_real_deficits() -> None:
    """A repeated nominal loan batch stalled with crafts 0/1 and no diagnostics:
    the facts must name the step, counter, remaining bill, real input deficits,
    owner and postconditions -- with surplus never printed as a shortage."""
    from orchestrator.mall_bootstrap import bootstrap_loan_facts, bootstrap_loan_signature

    loan = _telemetry_loan()  # copper-cable cell borrowed; transport-belt 184; gear step @ 40/52
    facts = bootstrap_loan_facts(
        loan, products_finished=44, requester_contents={"iron-plate": 3},
        available={"iron-plate": 50, "transport-belt": 180}, producer_status="working",
    )

    assert facts["owner"] == "copper-cable" and facts["making"] == "transport-belt"
    assert facts["step_recipe"] == "iron-gear-wheel"
    assert facts["counter"] == 44 and facts["crafts_done"] == 4
    assert facts["step_required_crafts"] == 52 and facts["remaining_crafts"] == 48
    assert facts["remaining_bill"] == {"transport-belt": 4}
    assert facts["producer_status"] == "working"
    assert facts["postconditions"]["bill_met"] is False
    assert facts["postconditions"]["crafts_met"] is False
    # 48 remaining gears need 96 plates: 3 held + 50 spendable is a real deficit.
    assert facts["missing_inputs"] == {"iron-plate": 43}
    assert facts["inputs_covered"] is False

    covered = bootstrap_loan_facts(
        loan, products_finished=44, requester_contents={"iron-plate": 3},
        available={"iron-plate": 200, "transport-belt": 180}, producer_status="working",
    )
    # Enough stock is coverage, never a zero or negative short.
    assert covered["missing_inputs"] == {} and covered["inputs_covered"] is True
    assert bootstrap_loan_signature(facts) != bootstrap_loan_signature(covered)

    unknown = bootstrap_loan_facts(loan)
    assert unknown["counter"] is None and unknown["remaining_bill"] is None
    assert unknown["missing_inputs"] is None and unknown["producer_status"] is None



def test_a_step_credited_in_memory_still_releases_the_requesters_tag():
    # cohort 4 cell-s77403: belts finished, the step was credited and the loan preempted in one pass;
    # the release named the credited tag the chest never carried, 21 release_owner_missing retries.
    from types import SimpleNamespace

    from orchestrator.mall_bootstrap import promote_bootstrap_loan_plan, release_bootstrap_loan_plan, restore_bootstrap_loan_plan

    observed = "mall-bootstrap:v4:electronic-circuit:splitter:3:3:right:transport-belt:202:89:2:2:-"
    client = SimpleNamespace(command=lambda _c: f"{observed}|42.5|38.5|assembling-machine-1,-|assembling-machine-1,transport-belt")
    (loan,) = active_bootstrap_loans(client, "nauvis", "player")
    credited = loan.credit_completed_step("transport-belt", 202)
    assert credited.group != observed and credited.live_group == observed

    release = release_bootstrap_loan_plan(credited)["phases"][0]["actions"][0]["release_cell"]
    assert release["group"] == observed
    restore = restore_bootstrap_loan_plan(credited)["phases"][0]["actions"][0]
    assert restore["clear_logistic_groups"] == [observed]
    from dataclasses import replace
    promotable = replace(credited, target_item="transport-belt")  # promotion needs a line recipe
    promote = json.dumps(promote_bootstrap_loan_plan(promotable, stock_target=10))
    assert observed in promote and promotable.group not in promote
