# Path: tests/test_wave20_loan_recovery.py | Purpose: Verify scoped loan refusals, donor receipts and standing producer recovery.

import json
from dataclasses import replace
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as builder, live_base, mall_construction
from orchestrator.laya_knowledge import load_guideline_context
from orchestrator.operation_session import DeterministicSession
from tests.test_wave19_loan_transfer import ADVANCED, CABLE, CIRCUIT, FORCE, POLE, SURFACE, cells
from training.laya_clean_runner import ROOT
from training.laya_guided_policy import GuidedPolicy
from training.laya_mission import PHASES
from training.laya_ops_runner import OPS_CATALOG, compile_options


pytestmark = [pytest.mark.deterministic, pytest.mark.lua]


@pytest.fixture
def world(cells):
    cells.lua.execute("""
        local surface=game.surfaces.nauvis
        function at(x,y,name)
          return surface.find_entities_filtered{position={x,y},radius=0.01,name=name}[1]
        end
        function section(group,active,...)
          local items={...}
          return {group=group,active=active,filters_count=#items,
                  get_slot=function(i) return {value={name=items[i]}} end}
        end
        pole_requester=at(36.5,45.5,'requester-chest')
        advanced_requester=at(36.5,49.5,'requester-chest')
        pole_sections=pole_requester.get_logistic_sections()
        advanced_sections=advanced_requester.get_logistic_sections()
        pole_requester.get_logistic_sections=function() return pole_sections end
        advanced_requester.get_logistic_sections=function() return advanced_sections end
    """)
    return cells


def _probe(world):
    donor = live_base.LoanInputDonor(builder._loan_cell_identity(world.advanced), 40, CIRCUIT, 2, 4)
    return live_base.loan_donor_input_count(world.client, SURFACE, FORCE, donor, CABLE)


@pytest.mark.parametrize("scoped", [False, True], ids=["legacy", "scoped"])
@pytest.mark.parametrize(
    "change, case, other_sections",
    [
        ("pole_sections.sections[1].filters_count=0", "item_absent_from_owned_section", []),
        ("pole_sections.sections[2]=section('sibling',true,'copper-cable')",
         "item_requested_by_other_active_section", [{"index": 2, "group": "sibling"}]),
    ],
    ids=["absent", "overlap"],
)
def test_receiver_names_request_ownership_and_rechecks_after_it_becomes_exclusive(
    world, scoped, change, case, other_sections,
):
    world.lua.execute("""
        pole.chest.insert{name='copper-cable',count=1}
        advanced.chest.insert{name='copper-cable',count=6}
        pole_sections.sections[3]=section('inactive',false,'copper-cable')
    """)
    world.lua.execute(change)
    loan = replace(world.pole, step_baseline_finished=39, step_required_crafts=5)
    step = builder.MallBootstrapStep(POLE, 20, 5)

    def service():
        if scoped:
            builder._reconcile_starved_loan(
                world.client, SURFACE, FORCE, loan, step, 40, {}, world.messages.append,
            )
        else:
            world.service()

    with pytest.raises(builder.ProductionPrerequisiteDeferred) as failed:
        service()
    signal = failed.value
    row = signal.details["inputs"][CABLE]
    assert signal.details["tick"] == 605535
    assert signal.details["blocked_inputs"] == {CABLE: 1}
    assert (row["exclusive_request"], row["next_craft_quantity"], row["missing_next_craft"]) == (False, 2, 1)
    assert row["request_ownership"] == {
        "case": case, "owned_section": {"index": 1, "group": loan.live_group}, "other_sections": other_sections,
    }
    assert case in str(signal)
    assert f"needs 1 more of 2 per craft, {case}, owned section #1 {loan.live_group!r}" in str(signal)
    assert ("other active sections #2 'sibling'" if other_sections else "other active sections none") in str(signal)
    assert "donor_probes" not in row
    assert not world.moves

    world.lua.execute("pole_sections.sections[1].filters_count=1;pole_sections.sections[2]=nil")
    service()
    assert world.world.pole.chest.get_item_count(CABLE) == 2
    assert any("LOAN DONOR PROBE" in line for line in world.messages)
    assert "LOAN INPUT RECLAIMED: 1 copper-cable" in world.messages[-1]


@pytest.mark.parametrize(
    "reason, change",
    [
        ("cell_identity_missing", "at(36.5,48.5,'passive-provider-chest').name='removed'"),
        ("machine_identity_changed", "advanced.machine.unit_number=80;advanced_requester.unit_number=81"),
        ("requester_identity_changed", "advanced_requester.unit_number=81"),
        ("recipe_changed", "advanced.machine.get_recipe=function() return {name='inserter'} end"),
        ("craft_counter_changed", "advanced.machine.products_finished=41;advanced.machine.status=5"),
        ("request_sections_missing", "advanced_requester.get_logistic_sections=function() end"),
        ("owned_request_section_changed", "advanced_sections.sections[1].active=false"),
        ("cell_inventory_missing", "advanced.machine.get_output_inventory=function() end"),
        ("machine_not_starved", "advanced.machine.status=5;advanced.machine.crafting_progress=0.5"),
        ("craft_in_progress", "advanced.machine.crafting_progress=0.5"),
        ("reclaim_item_request_not_exclusive",
         "advanced_sections.sections[2]=section('sibling',true,'copper-cable','electronic-circuit')"),
        ("blocked_item_request_not_exclusive",
         "advanced_sections.sections[2]=section('sibling',true,'electronic-circuit')"),
        ("blocked_incoming_unknown", "advanced.point.targeted_items_deliver=nil"),
        ("blocked_item_reachable", "advanced.point.logistic_network.get_item_count=function() return 1 end"),
        ("blocked_item_incoming", "advanced.point.targeted_items_deliver={{name='electronic-circuit',count=1}}"),
        ("blocked_input_sufficient", "advanced.input.insert{name='electronic-circuit',count=2}"),
        ("requester_inserter_unlinked", "at(34.5,49.5,'inserter').pickup_target=nil"),
        ("retained_craft", "advanced.chest.remove{name='copper-cable',count=2}"),
        ("committed_pickups", "advanced.point.targeted_items_pickup={{name='copper-cable',count=2}}"),
    ],
)
def test_native_donor_receipt_reports_first_rejected_guard(world, reason, change):
    world.lua.execute("""
        add_storage('copper-cable',5,80)
        advanced.chest.insert{name='copper-cable',count=6}
    """)
    world.lua.execute(change)
    probe = _probe(world)
    candidate = builder._loan_cell_identity(world.advanced)
    assert probe["reason"] == reason
    assert (probe["tick"], probe["general_stock"], probe["donor_stock"]) == (605535, 5, 0)
    assert (probe["counter"], probe["item"], probe["blocked_item"]) == (40, CABLE, CIRCUIT)
    assert probe["candidate"]["machine_unit"] == candidate.machine_unit
    assert probe["candidate"]["requester_unit"] == candidate.requester_unit
    assert probe["candidate"]["group"] == candidate.group
    assert not world.moves


def test_same_blocked_input_is_attributable_before_the_native_donor_probe(world):
    world.lua.execute("advanced.input.insert{name='electronic-circuit',count=2}")
    with pytest.raises(builder.ProductionPrerequisiteDeferred) as failed:
        world.service()
    row = failed.value.details["inputs"][CABLE]
    screening, = row["donor_screening"]
    assert screening["machine_unit"] == world.advanced.machine_unit
    assert screening["reason"] == "no_distinct_unsupplied_blocked_ingredient"
    assert list(screening["blocked_inputs"]) == [CABLE]
    assert "donor_probes" not in row
    assert not world.moves


def test_progressing_donor_receipt_reaches_the_refusal_without_a_move(world):
    world.lua.execute("""
        advanced.chest.insert{name='copper-cable',count=6}
        advanced.machine.crafting_progress=0.5
    """)
    with pytest.raises(builder.ProductionPrerequisiteDeferred) as failed:
        world.service()
    row = failed.value.details["inputs"][CABLE]
    probe, = row["donor_probes"]
    assert probe["reason"] == "craft_in_progress"
    assert probe["crafting_progress"] == 0.5
    assert (row["general_sourceable"], row["donor_sourceable"], row["reclaimable"]) == (0, 0, 0)
    assert world.world.advanced.chest.get_item_count(CABLE) == 6
    assert not world.moves


def test_surplus_receipt_preserves_pickups_and_supplies_the_next_craft(world):
    world.lua.execute("""
        advanced.chest.insert{name='copper-cable',count=7}
        advanced.point.targeted_items_pickup={{name='copper-cable',count=1}}
    """)
    world.service()
    probe_log = next(line for line in world.messages if "LOAN DONOR PROBE" in line)
    probe = json.loads(probe_log.split(": ", 1)[1])
    assert (probe["tick"], probe["general_stock"], probe["donor_stock"]) == (605535, 0, 2)
    assert probe["input_stock"] == {"requester": 7, "assembler_input": 0, "feeding": 0}
    assert probe["blocked_stock"] == {"local_stock": 0, "reachable": 0, "incoming": 0}
    assert probe["blocked_item"] == CIRCUIT
    assert (probe["status"], probe["inserter_linked"], probe["committed_pickups"]) == (
        "item_ingredient_shortage", True, 1,
    )
    assert "LOAN INPUT RECLAIMED: 2 copper-cable" in world.messages[-1]
    assert world.world.advanced.chest.get_item_count(CABLE) == 5
    assert len(world.moves) == 1
    world.lua.execute("""
        assert(pole.chest.remove{name='copper-cable',count=2}==2)
        pole.machine.products_finished=pole.machine.products_finished+1
    """)
    assert world.world.pole.machine.products_finished == 41


def test_unsourceable_cable_reaches_existing_produce_option_and_standing_recovery(world, monkeypatch):
    world.lua.execute("advanced.input.insert{name='electronic-circuit',count=2}")
    with pytest.raises(builder.ProductionPrerequisiteDeferred) as failed:
        world.service()
    signal = failed.value
    assert signal.details["inputs"][CABLE]["sourceable"] == 0
    board = {"needs": [{"item": POLE, "condition": "short"}]}
    result = {"operation": "produce", "params": {"item": POLE}, "ok": False, "code": signal.code,
              "details": signal.details, "blocker_stock": {CABLE: 0}}
    menu = compile_options(board, [result], stock={})
    option, = [row for row in menu["options"] if row.get("product") == CABLE]
    assert (option["option_id"], option["family"], option["params"]) == (
        "op.produce.copper-cable", "produce", {"item": CABLE, "stock_target": 2},
    )
    prior = {**result, "details": {"target": POLE, "blocked_inputs": {CABLE: 2}}}
    prior_menu = compile_options(board, [prior], stock={})
    assert menu == prior_menu
    context = {"observation_digest": {"factory_status": board}, "guidelines": load_guideline_context(
        ROOT, PHASES[0]["scopes"], catalog=OPS_CATALOG, max_rules=32,
    )["guidelines"]}
    assert GuidedPolicy(1).distribution(context, menu) == GuidedPolicy(1).distribution(context, prior_menu)

    lender = replace(world.advanced, original_recipe=CABLE)
    monkeypatch.setattr(builder, "active_bootstrap_loans", lambda *_: (world.pole, lender))
    monkeypatch.setattr(mall_construction, "resume_managed_paired_mall", lambda *_: None)
    monkeypatch.setattr(mall_construction, "resume_for_item", lambda *_: None)
    monkeypatch.setattr(builder, "_ensure_chemical_ladder_predecessor", lambda *_: None)
    monkeypatch.setattr(builder, "_copper_cable_consumers_active", lambda *_: True)
    monkeypatch.setattr(builder, "_plan_line", lambda *_a, **_kw: SimpleNamespace(existing=None))
    restores = []

    def restore(_client, _bridge, _surface, _force, loan, _emit, *, reason, reference_point):
        restores.append((loan, reason))

    monkeypatch.setattr(builder, "_restore_bootstrap_loan", restore)
    session = object.__new__(DeterministicSession)
    session.ops_dedicated_science_lines = False
    session.client, session.bridge = world.client, object()
    session.reference_point, session.emit = (0, 0), world.messages.append
    with pytest.raises(builder.ProductionPrerequisiteDeferred) as advanced:
        session._produce(**option["params"])
    assert advanced.value.code == "prerequisite_advanced"
    assert restores == [(lender, "standing stock request for copper-cable needs its loaned cell")]
