# Path: tests/test_laya_ops_initialization.py | Purpose: Keep session startup policy-free and verify selected steel reservations with real ledgers.

import json
from copy import deepcopy
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as builder, construction_coverage, material_reservations
from orchestrator.bootstrap_district import REQUIRED_RESERVATION_ROLES
from planners import recipe_data
from orchestrator import operation_session as laya_ops
from planners.steel_bootstrap import steel_seed
from training.laya_ops_runner import BUILT, _outcome, compile_options


@pytest.fixture
def world(tmp_path, monkeypatch):
    root = tmp_path / "laya-startup"
    server = root / "server"
    (server / "script-output").mkdir(parents=True)
    (server / "rcon-password").write_text("test-only")
    (root / "manifest.json").write_text(json.dumps({"rcon_port": 12345}))
    exports = []
    catalog_path = root / "catalog.json"
    catalog_path.write_text(json.dumps({"recipes": [], "machines": [], "stack_sizes": {}}))

    def export(*, force):
        exports.append(force)
        return catalog_path

    def unexpected(*args, **kwargs):
        pytest.fail("Session initialization chose work or accessed an unexpected live command")

    bridge = SimpleNamespace(export_recipe_catalog=export, build_layout=unexpected)
    monkeypatch.setattr(laya_ops, "GameBridge", lambda **kwargs: bridge)
    monkeypatch.setattr(laya_ops, "RconClient", lambda *args: SimpleNamespace(command=unexpected))
    for name in ("_BOOTSTRAP_DISTRICT_LEDGER", "_MATERIAL_RESERVATION_LEDGER", "_BOOTSTRAP_WORK_LEDGER"):
        monkeypatch.setattr(builder, name, None)
    monkeypatch.setattr(material_reservations, "_ACTIVE_LEDGER", None)
    monkeypatch.setattr(builder, "PriorityList", unexpected)
    monkeypatch.setattr(builder, "ensure_bootstrap_supply", unexpected)
    monkeypatch.setattr(builder, "_production_started", lambda *args: False)
    monkeypatch.setattr(builder, "_transferable_or_available_stock", lambda *args: {"medium-electric-pole": 5})
    monkeypatch.setattr(builder, "_material_sources_and_rates", lambda *args: ({}, {}))
    # These surveys are unrelated to the reservation being selected here.
    monkeypatch.setattr(laya_ops.DeterministicSession, "_maintain_mall", lambda self: None)
    return SimpleNamespace(root=root, server=server, exports=exports, bridge=bridge, catalog_path=catalog_path)


def open_session(world, **kwargs):
    return laya_ops.DeterministicSession(world.root, emit=lambda message: None, **kwargs)


def test_opening_session_loads_facts_and_clears_caches_without_reserving_stock(world):
    builder.UNBACKED_DRAWS.add("old-shortage")
    builder._MALL_STOCK_GATE_FLOORS[("nauvis", "player", "transport-belt")] = 100
    session = open_session(world)

    assert world.exports == ["player"]
    assert not builder.UNBACKED_DRAWS and not builder._MALL_STOCK_GATE_FLOORS
    # Its only reservation is the plastic stage's output chest (user rule, 2026-10-20).
    assert set(builder._MATERIAL_RESERVATION_LEDGER.projects) == {builder._PLASTIC_OUTPUT_PACKET}
    assert not (world.server / "logs" / "autonomous-priorities.json").exists()


def test_selected_steel_reservation_protects_real_stock_from_a_competing_build(world):
    session = open_session(world)
    ledger = builder._MATERIAL_RESERVATION_LEDGER
    result = session.run("reserve_steel_seed")
    competing = ledger.declare("foundation", {"medium-electric-pole": 5}, {"medium-electric-pole": 5})

    assert result["ok"] and result["code"] == "reserved"
    assert ledger.projects["conversion_steel-plate"].reserved == {"medium-electric-pole": 2}
    assert competing.reserved == {"medium-electric-pole": 3}


@pytest.mark.parametrize("poles", [0, 1])
def test_underfunded_seed_stays_retryable_and_reserves_new_stock(world, monkeypatch, poles):
    stock = {"medium-electric-pole": poles}
    monkeypatch.setattr(builder, "_transferable_or_available_stock", lambda *args: stock)
    session = open_session(world)
    failed = session.run("reserve_steel_seed")

    assert not failed["ok"] and failed["code"] == "material_shortage"
    assert failed["details"]["required"] == {"medium-electric-pole": 2}
    assert failed["details"]["available"].get("medium-electric-pole", 0) == poles
    assert "op.reserve_steel_seed" in {option["option_id"] for option in
                                      compile_options({"needs": []}, [failed])["options"]}
    stock["medium-electric-pole"] = 2
    assert session.run("reserve_steel_seed")["code"] == "reserved"
    assert builder._MATERIAL_RESERVATION_LEDGER.projects["conversion_steel-plate"].reserved == stock


def test_reopened_fence_rechecks_stock_that_has_disappeared(world, monkeypatch):
    session = open_session(world)
    session.run("reserve_steel_seed")
    session.close()
    monkeypatch.setattr(builder, "_transferable_or_available_stock", lambda *args: {})

    failed = open_session(world).run("reserve_steel_seed")

    assert not failed["ok"] and failed["code"] == "material_shortage"
    assert builder._MATERIAL_RESERVATION_LEDGER.projects["conversion_steel-plate"].reserved == {}


@pytest.mark.parametrize("producing", [False, True])
def test_committed_or_producing_seed_does_not_require_spent_poles(world, monkeypatch, producing):
    session = open_session(world)
    session.run("reserve_steel_seed")
    ledger = builder._MATERIAL_RESERVATION_LEDGER
    ledger.mark_constructing("conversion_steel-plate", {})
    monkeypatch.setattr(builder, "_production_started", lambda *args: producing)
    monkeypatch.setattr(builder, "_transferable_or_available_stock", lambda *args: {})

    result = session.run("reserve_steel_seed")

    assert result["ok"] and result["code"] == ("seed_producing" if producing else "seed_committed")
    # Neither is a build receipt: nothing was placed by this call.
    assert result["code"] not in BUILT


@pytest.mark.parametrize("submitted", [False, True])
def test_committed_belt_side_seed_keeps_its_plan_bill(world, monkeypatch, submitted):
    # The belt-side seed bills one pole, fewer than the two-pole opening fence (review 2026-10-18).
    bill = material_reservations.plan_material_bill(steel_seed((0.5, 0.5), "east"))
    assert bill["medium-electric-pole"] == 1
    # One more passive-provider chest than the seed bills: the startup fence holds one for plastic.
    stock = {**bill, "medium-electric-pole": 4, "passive-provider-chest": bill.get("passive-provider-chest", 0) + 1}
    monkeypatch.setattr(builder, "_transferable_or_available_stock", lambda *args: stock)
    session = open_session(world)
    ledger = builder._MATERIAL_RESERVATION_LEDGER
    # What the steel operation records: assert_affordable(reserve_project=True), the persisted plan, then _submit.
    ledger.declare("conversion_steel-plate", bill, stock, target_item="steel-plate", priority=100)
    ledger.path.with_suffix(".steel-seed.json").write_text("{}")
    if submitted:
        ledger.mark_constructing("conversion_steel-plate", stock)

    result = session.run("reserve_steel_seed")

    project = ledger.projects["conversion_steel-plate"]
    assert result["ok"] and result["code"] == "seed_committed"
    assert project.required == bill
    assert project.state == ("constructing" if submitted else "ready")


def test_reopening_session_keeps_the_selected_expanded_reservation(world):
    session = open_session(world)
    ledger = builder._MATERIAL_RESERVATION_LEDGER
    stock = {"medium-electric-pole": 5, "electric-furnace": 1}
    ledger.declare("conversion_steel-plate", {"medium-electric-pole": 2, "electric-furnace": 1}, stock,
                   target_item="steel-plate", priority=100)
    before = ledger.path.read_bytes()
    session.close()

    reopened = open_session(world)
    assert builder._MATERIAL_RESERVATION_LEDGER.path.read_bytes() == before
    assert builder._MATERIAL_RESERVATION_LEDGER.projects["conversion_steel-plate"].reserved == {
        "medium-electric-pole": 2, "electric-furnace": 1}
    reopened.run("reserve_steel_seed")
    assert builder._MATERIAL_RESERVATION_LEDGER.projects["conversion_steel-plate"].required == {
        "medium-electric-pole": 2, "electric-furnace": 1}


def test_deterministic_run_still_applies_its_startup_fence_and_scheduler(world, monkeypatch):
    session = open_session(world)
    monkeypatch.setattr(builder.live_base, "game_tick", lambda client: 42)
    scheduler = object()
    monkeypatch.setattr(builder, "PriorityList", lambda path, tick: scheduler)
    monkeypatch.setattr(builder, "mission_mall_targets", lambda goals, recipes: {"steel-plate": 1})

    targets, background, priorities = builder._open_the_run(
        session.client, world.bridge, "nauvis", "player", "automation-science-pack", (),
        session.script_output, lambda message: None, bootstrap_profile_name="reduced-v1",
        reference_point=(0, 0))

    assert targets == {} and background == {"steel-plate": 1}
    assert priorities is scheduler
    assert builder._MATERIAL_RESERVATION_LEDGER.projects["conversion_steel-plate"].reserved == {
        "medium-electric-pole": 2}


def test_session_still_rejects_a_goal_without_executable_recipe_knowledge(world):
    with pytest.raises(builder.StuckError, match="No executable recipe knowledge"):
        open_session(world, goal_item="unknown-item")
    assert builder._MATERIAL_RESERVATION_LEDGER.projects == {}


def test_session_loads_live_recipes_before_validating_a_new_goal(world, monkeypatch):
    recipes = deepcopy(builder.LINE_RECIPES)
    monkeypatch.setattr(builder, "LINE_RECIPES", recipes)
    monkeypatch.setattr(recipe_data, "LINE_RECIPES", recipes)
    world.catalog_path.write_text(json.dumps({"recipes": [{
        "name": "startup-live-item", "enabled": True, "supported": True, "category": "crafting",
        "ingredients": [{"type": "item", "name": "iron-plate", "amount": 1}],
        "products": [{"type": "item", "name": "startup-live-item", "amount": 1}], "energy_ticks": 30,
    }]}))

    open_session(world, goal_item="startup-live-item")

    assert recipes["startup-live-item"]["ingredients"] == ["iron-plate"]
    assert set(builder._MATERIAL_RESERVATION_LEDGER.projects) == {builder._PLASTIC_OUTPUT_PACKET}


def test_reopening_restores_district_space_and_reconciles_only_measured_work(world, monkeypatch):
    session = open_session(world)
    districts = builder._BOOTSTRAP_DISTRICT_LEDGER
    action = {"action_type": "place_ghost", "entity": "electric-furnace", "position": {"x": 20.5, "y": 30.5}}
    districts.record_pioneer("iron-plate", "iron-ore", [action])
    districts.provision("iron-plate", reservations={role: frozenset({(20, 30), (21, 30)})
                                                  for role in REQUIRED_RESERVATION_ROLES},
                        replacement_origin=(20, 30), replacement_provider=(25.5, 30.5),
                        replacement_furnaces=6, replacement_actions=[action])
    builder._BOOTSTRAP_WORK_LEDGER.depend("steel-plate", "iron-plate", reason="missing input")
    builder._BOOTSTRAP_WORK_LEDGER.depend("steel-plate", "copper-plate", reason="still missing")
    monkeypatch.setattr(builder, "_has_producer", lambda client, surface, force, item: item == "iron-plate")
    session.close()

    open_session(world)

    assert builder._REFINERY_SITE_RESERVATIONS[("nauvis", "player", "iron-plate")] == ((20, 30), (22, 31))
    assert builder._BOOTSTRAP_WORK_LEDGER.edges == {"steel-plate": {"copper-plate": "still missing"}}


def test_session_compatibility_identity_and_typed_operation(world, monkeypatch):
    from orchestrator import laya_session
    from training.laya_ops import DeterministicSession, receipt

    assert laya_ops is laya_session
    assert DeterministicSession is laya_session.DeterministicSession
    assert receipt is laya_session.receipt
    calls = []
    monkeypatch.setattr(builder, 'produce_to_demand', lambda *args, **kwargs: calls.append(args) or (1, 2))
    session = open_session(world)
    assert session.run('produce', item='iron-gear-wheel')['code'] == 'producing'
    assert calls and calls[0][4] == 'iron-gear-wheel'
    monkeypatch.setattr(builder, '_transferable_or_available_stock', lambda *args: {})
    refusal = session.run('reserve_steel_seed')
    assert refusal['ok'] is False and refusal['code'] == 'material_shortage'


@pytest.mark.integration
def test_run_09_iron_replacement_refuses_protected_chests_then_retries(world, monkeypatch):
    """Replay the terminal material and lifecycle boundaries through selected operations."""
    session = open_session(world)
    districts = builder._BOOTSTRAP_DISTRICT_LEDGER
    ledger = builder._MATERIAL_RESERVATION_LEDGER
    chest = "passive-provider-chest"
    monkeypatch.setitem(builder.LINE_RECIPES, chest, {
        "machine": "assembling-machine-1", "ingredients": ["advanced-circuit", "electronic-circuit", "steel-chest"],
        "amounts": [1, 3, 1], "craft_time": 0.5, "product_amount": 1,
    })
    owner = "modular_iron-plate_refinery"
    pioneer = (23.5, 1.5)
    districts.record_pioneer("iron-plate", "iron-ore", [
        {"action_type": "place_ghost", "entity": chest, "position": {"x": pioneer[0], "y": pioneer[1]}},
    ])
    stock = {
        chest: 4, "assembling-machine-1": 1, "electric-furnace": 41, "electronic-circuit": 23,
        "fast-inserter": 3, "inserter": 43, "iron-gear-wheel": 215, "iron-plate": 3,
        "lab": 5, "medium-electric-pole": 56, "requester-chest": 6, "splitter": 8,
        "transport-belt": 299,
    }
    refinery_kit = {chest: 1, "electric-furnace": 6, "fast-inserter": 1, "inserter": 12}
    protected = {
        builder._PLASTIC_OUTPUT_PACKET: {chest: 1},
        "modular_stone-brick_refinery": {
            **refinery_kit, "medium-electric-pole": 4, "splitter": 3, "transport-belt": 70,
        },
        "prepare_copper-plate_refinery_growth": {
            **refinery_kit, "medium-electric-pole": 3, "splitter": 2, "transport-belt": 40,
        },
        "paired_mall_inserter": {chest: 1, "assembling-machine-1": 1, "electronic-circuit": 1,
                                "inserter": 2, "iron-gear-wheel": 1, "iron-plate": 1},
        "research_labs_0": {"inserter": 5, "lab": 5, "medium-electric-pole": 3, "requester-chest": 5},
    }
    for project, bill in protected.items():
        ledger.declare(project, bill, stock, priority=100 if project == "paired_mall_inserter" else 50)
    ledger.declare("conversion_steel-plate", {"medium-electric-pole": 2}, stock, priority=100)
    ledger.declare(owner, {
        **refinery_kit, "medium-electric-pole": 4, "splitter": 3, "transport-belt": 186,
    }, stock)

    def read_stock(*_a):
        return stock.copy()

    monkeypatch.setattr(builder.live_base, "available_items", read_stock)
    monkeypatch.setattr(builder.live_base, "transferable_items", read_stock)
    monkeypatch.setattr(builder, "_transferable_or_available_stock", read_stock)
    pending = {}
    monkeypatch.setattr(builder.live_base, "pending_construction_items", lambda *_a, **_k: pending)
    monkeypatch.setattr(builder.live_base, "plan_construction_status",
                        lambda _c, _s, _f, plan: {"remaining": material_reservations.plan_material_bill(plan)})
    starter = SimpleNamespace(machine_positions=((23.5, 3.5), (28.5, 3.5)), machine_count=2,
                              working_count=2, produced_count=2562)
    monkeypatch.setattr(builder.live_base, "find_line",
                        lambda _c, _s, _f, item, _machine, **_k: starter if item == "iron-plate" else None)
    for name in ("direct_plate_starter", "find_idle_machine_row"):
        monkeypatch.setattr(builder.live_base, name, lambda *_a, **_k: None)
    monkeypatch.setattr(builder.live_base, "logistic_request_total", lambda *_a: 0)
    monkeypatch.setattr(builder, "live_intermediate_demand", lambda *_a: 0)
    monkeypatch.setattr(builder, "_ingredient_sources", lambda *_a, **_k: {"iron-plate": pioneer})
    monkeypatch.setattr(builder, "_iron_capacity_for_fast_belts", lambda *_a: (2, 2))
    monkeypatch.setattr(builder, "_power_generation_capability_started", lambda *_a: False)
    monkeypatch.setattr(builder, "_chemical_capability_started",
                        lambda _c, _s, _f, item: item not in {"steel-plate", "plastic-bar"})
    monkeypatch.setattr(builder, "active_bootstrap_loans", lambda *_a: [])
    for name in ("_startup_mall_item_cap", "_refresh_mall_cell", "_service_bootstrap_loan",
                 "_plate_expansion_foundation", "_submit_mining_plan", "_ensure_plan_construction_coverage"):
        monkeypatch.setattr(builder, name, lambda *_a, **_k: None)
    monkeypatch.setattr(builder, "_independent_mall_ready", lambda *_a: False)
    monkeypatch.setattr(builder, "_rationed_mall_completion_target", lambda _c, _s, _f, _item, target: target)
    monkeypatch.setattr(builder, "_essential_belt_type", lambda *_a: "transport-belt")
    monkeypatch.setattr(builder, "live_route_preflight", lambda *_a, **_k: None)
    extraction = SimpleNamespace(build_plan=None, drill_count=6, furnace_count=6, ore="iron-ore",
                                 ore_output=(53.5, -8.5), smelter_origin=(-61.0, -10.0),
                                 mining_productivity_bonus=0.3, smelter_flow_direction="east",
                                 smelter_vertical_mirror=True)
    monkeypatch.setattr(builder, "plan_local_extraction", lambda *_a, **_k: extraction)
    route = [{"action_type": "place_ghost", "entity": "transport-belt", "direction": "east",
              "position": {"x": x + 0.5, "y": -35.5}} for x in range(-65, 68)]
    monkeypatch.setattr(builder, "preflight_ingredient_transport", lambda *_a, **_k: (route, "transport-belt"))
    for name in ("clear_plan_clutter", "relocate_obstructing_poles"):
        monkeypatch.setattr(construction_coverage, name, lambda *_a, **_k: None)

    def no_proof(*_a, **_k):
        raise builder.ProductionPrerequisiteDeferred("waiting for replacement output", state="producing")

    monkeypatch.setattr(builder, "_bring_modular_refinery_up", no_proof)
    monkeypatch.setattr(builder, "retire_entities_via_bots",
                        lambda *_a, **_k: pytest.fail("a material retry cannot retire the pioneer"))
    monkeypatch.setattr(builder, "_verified_iron_pioneer_output",
                        lambda *_a: pytest.fail("steel must first see a submitted iron replacement"))

    def scale():
        return session.run("scale_production", item="iron-plate", machines=5, stock_target=900)

    blocked = scale()
    state = districts.load("iron-plate")
    assert (state.lifecycle_state, state.replacement_submitted) == ("provisioning", False)
    assert blocked["code"] == "material_shortage" and blocked["details"]["required"] == {chest: 5}
    assert blocked["details"]["reservation_claimants"] == ["mining_iron-ore", owner]
    assert blocked["details"]["material_allocation"] == {chest: {
        "plan_required": 1, "allocatable": 0, "transferable": 4, "foreign_pending": 0,
        "foreign_reservations": {project: 1 for project, bill in protected.items() if chest in bill},
    }}
    assert f"{chest} 0/1 allocatable" in _outcome(blocked, explain=True)
    handoff = session.run("produce", item=chest, stock_target=5)
    assert handoff["code"] == "chemical_capability_handoff", handoff
    assert handoff["blocking_rung"] == "plastic-bar"
    assert "waits for plastic-bar" in _outcome(handoff, explain=True)
    steel_wait = session.run("produce", item="plastic-bar", stock_target=1, finite=False)
    assert steel_wait["code"] == "steel_iron_retirement_wait"
    assert steel_wait["details"] == {
        "iron_replacement_owner": owner, "iron_lifecycle": "provisioning",
        "replacement_submitted": False, "waiting_for": "submission of the owned iron replacement",
    }
    assert "submission of the owned iron replacement" in _outcome(steel_wait, explain=True)

    stock[chest] += 1
    pending[chest] = 1
    committed = scale()
    assert committed["details"]["material_allocation"][chest]["foreign_pending"] == 1
    assert committed["details"]["material_allocation"][chest]["allocatable"] == 0
    assert not list(session.invocations.returned_plans())

    pending.clear()

    def accept(_authorization, plan):
        placements = sum(material_reservations.plan_material_bill(plan).values())
        report = session.script_output / "iron-replacement-test-receipt.json"
        report.write_text(json.dumps({"ok": True, "attempted_placements": placements,
                                      "succeeded_placements": placements, "placed_ghosts": placements,
                                      "placed_entities": 0}))
        return report

    world.bridge.build_layout = accept
    assert scale()["state"] == "producing"
    (submitted,) = session.invocations.returned_plans()
    assert material_reservations.plan_material_bill(submitted["plan"]) == ledger.projects[owner].required
    assert districts.load("iron-plate").replacement_origin == state.replacement_origin
    assert districts.load("iron-plate").replacement_submitted
    assert districts.load("iron-plate").lifecycle_state == "provisioning"
    assert all(ledger.projects[project].reserved == bill for project, bill in protected.items())
    assert ledger.projects["conversion_steel-plate"].reserved == {"medium-electric-pole": 2}


def test_imported_mall_can_offer_a_billed_pumpjack_before_owning_lifecycle_receipts():
    from training.laya_ops_runner import observed_imported_mall

    manifest = {"production_authority": False, "checkpoint_lineage": {"origin": "unverified"}}
    facts = {"observation_scope": "deterministic_operations", "surface": "nauvis", "force": "player",
             "tick": 785512, "mods": {"base": "2.1.25"}}
    cell = {"surface": "nauvis", "force": "player", "standing": True, "anchor": False, "loaned": False,
            "unit_number": 41, "requester_unit_number": 45}
    history = [{"operation": "scale_production", "params": {"item": "production-science-pack"},
                "code": "material_shortage", "ok": False,
                "details": {"required": {"pumpjack": 1}, "available": {}}}]
    recipes = {"pumpjack": {"ingredients": [{"name": "iron-plate"}, {"name": "copper-plate"}]}}
    stock = {"iron-plate": 4796, "copper-plate": 1670}
    for change, eligible in (({}, True), ({"anchor": True}, False), ({"loaned": True}, False),
                             ({"requester_unit_number": None}, False), ({"force": "other"}, False)):
        standing = observed_imported_mall(manifest, facts, {"cells": [cell | change]})
        assert standing == eligible
        for enabled in (True, False):
            menu = compile_options({"needs": []}, history, recipes=recipes, stock=stock,
                                   enabled_recipes={"pumpjack": enabled}, imported_mall_observed=standing)
            options = {o["option_id"]: o for o in menu["options"]}
            assert ("op.produce.pumpjack" in options) == (eligible and enabled)
            if eligible and enabled:
                assert options["op.produce.pumpjack"]["params"] == {"item": "pumpjack", "stock_target": 1}
    assert not observed_imported_mall(manifest | {"production_authority": True}, facts, {"cells": [cell]})
