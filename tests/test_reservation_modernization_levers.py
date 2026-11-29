# Path: tests/test_reservation_modernization_levers.py | Purpose: Wave 3B reservation lifecycle arms (placed mall bill release, dependency-depth ordering, per-packet oil precheck) stay default-off and do what their variants claim.
from __future__ import annotations

import json
from collections import Counter
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest
from jsonschema import Draft7Validator

from orchestrator import autonomous_builder as builder
from orchestrator import construction_coverage, mall_builder, material_reservations, stage_chemical
from orchestrator.mall_builder import compact_mall_first_craft, compact_mall_project_bill
from orchestrator.material_reservations import (
    CompactCellClaim, MaterialReservationLedger, audit_reservations, dependency_order, plan_recipe_products,
)
from orchestrator.parts_mall import MaterialShortage
from orchestrator.session_config import OperationSessionConfig, use_session_config

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = json.loads((ROOT / "schemas" / "material_reservation_ledger.schema.json").read_text(encoding="utf-8"))
REF = (0.0, 0.0)
HEAD_PROJECT_KEYS = {"project_id", "target_item", "state", "required", "reserved", "source_producers",
                     "expected_rates", "eta_seconds", "priority", "sequence", "hold_until_producing", "revision"}
NEW_PROJECT_KEYS = {"first_craft", "released_hardware", "produces", "depends_on"}
RELEASE = OperationSessionConfig(release_placed_mall_bill=True)
DEPTH = OperationSessionConfig(dependency_depth_reservations=True)
PER_PACKET = OperationSessionConfig(per_packet_oil_precheck=True)


def _ledger(tmp_path: Path) -> MaterialReservationLedger:
    return MaterialReservationLedger(tmp_path / "script-output" / "factorio_cursor_rl",
                                     episode_id="episode-1", surface="nauvis", force="player")


def _persisted(ledger: MaterialReservationLedger) -> dict:
    payload = json.loads(ledger.path.read_text(encoding="utf-8"))
    assert not list(Draft7Validator(SCHEMA).iter_errors(payload))
    return payload


def _contest(ledger: MaterialReservationLedger, stock: dict) -> None:
    """s95034 at equal scalar priority: the chemical-pack cell is declared first, sulfur second."""
    ledger.declare("paired_mall_chemical-science-pack", {"passive-provider-chest": 1, "assembling-machine-2": 1},
                   stock, target_item="chemical-science-pack", priority=100, hold_until_producing=True)
    ledger.declare("chemical_sulfur_machines", {"passive-provider-chest": 1, "chemical-plant": 2}, stock,
                   priority=100, produces=("sulfur",))


def _cell_claim(*, dispatch_started: bool = True) -> CompactCellClaim:
    origin = mall_builder._cell_origins(REF)[0]
    return CompactCellClaim(((float(origin[0]), float(origin[1])), "left"), dispatch_started=dispatch_started)


def _no_rcon() -> SimpleNamespace:
    return SimpleNamespace(command=lambda *_a: pytest.fail("unexpected RCON"))


def test_default_levers_keep_head_order_bytes_and_cell_holds(tmp_path, monkeypatch):
    ledger = _ledger(tmp_path)
    stock = {"passive-provider-chest": 1, "assembling-machine-2": 1, "chemical-plant": 2}
    _contest(ledger, stock)
    for scope in (None, OperationSessionConfig()):  # out of session (run()) and a default-off session
        with use_session_config(scope) if scope is not None else nullcontext():
            ledger.shortage_targets("chemical_sulfur_machines", stock)
            assert ledger.projects["paired_mall_chemical-science-pack"].state == "ready"
            assert ledger.projects["chemical_sulfur_machines"].reserved == {"chemical-plant": 2}
    # The produces metadata only exists because the caller passed it; HEAD-shaped projects stay HEAD-shaped.
    keys = {project["project_id"]: set(project) for project in _persisted(ledger)["projects"]}
    assert keys["paired_mall_chemical-science-pack"] == HEAD_PROJECT_KEYS
    assert keys["chemical_sulfur_machines"] == HEAD_PROJECT_KEYS | {"produces"}

    # A placed cell without the release lever keeps holding its whole bill, and nothing is read back.
    cell = _ledger(tmp_path / "cell")
    monkeypatch.setattr(builder, "_MATERIAL_RESERVATION_LEDGER", cell)
    bill = compact_mall_project_bill("electronic-circuit")
    cell.declare("paired_mall_electronic-circuit", bill, bill, target_item="electronic-circuit", priority=100,
                 hold_until_producing=True, compact_cell=_cell_claim(dispatch_started=False))
    cell.begin_compact_dispatch("paired_mall_electronic-circuit")
    monkeypatch.setattr(builder.live_base, "find_line", lambda *_a, **_k: None)
    monkeypatch.setattr(builder.live_base, "plan_construction_status", lambda *_a: pytest.fail("read back"))
    before = cell.projects["paired_mall_electronic-circuit"]
    builder.complete_producing_material_projects(_no_rcon(), "nauvis", "player", lambda _m: None, reference_point=REF)
    assert cell.projects["paired_mall_electronic-circuit"] == before and before.required == bill
    assert set(_persisted(cell)["projects"][0]) == HEAD_PROJECT_KEYS | {"compact_cell"}
    assert cell.release_placed_hardware("paired_mall_electronic-circuit", bill, {}, bill) == {}  # no first craft


def test_release_placed_mall_bill_keeps_first_craft_through_submission_and_frees_installed_hardware(
        tmp_path, monkeypatch):
    ledger = _ledger(tmp_path)
    monkeypatch.setattr(builder, "_MATERIAL_RESERVATION_LEDGER", ledger)
    monkeypatch.setattr(material_reservations, "_ACTIVE_LEDGER", ledger)  # the submission gate's ledger
    project_id, item = "paired_mall_electronic-circuit", "electronic-circuit"
    bill, first = compact_mall_project_bill(item), compact_mall_first_craft(item)
    assert first == {"copper-cable": 3, "iron-plate": 1}
    hardware = dict(Counter(bill) - Counter(first))
    survey: dict = {"installed": {}, "remaining": dict(hardware)}
    stock = dict(hardware)  # the cell's hardware is in stock, its first craft not yet
    surveyed: list[dict] = []
    monkeypatch.setattr(builder.live_base, "plan_construction_status",
                        lambda _c, _s, _f, plan: surveyed.append(plan) or {k: dict(v) for k, v in survey.items()})
    monkeypatch.setattr(builder.live_base, "transferable_items", lambda *_a: dict(stock))
    monkeypatch.setattr(builder.live_base, "pending_construction_items", lambda *_a, **_k: {})
    monkeypatch.setattr(builder.live_base, "find_line", lambda *_a, **_k: None)  # placed, not producing
    monkeypatch.setattr(construction_coverage, "_reservation_supply_estimates", lambda *_a: ({}, {}))
    claim = _cell_claim(dispatch_started=False)
    plan = mall_builder.paired_mall_cell_plan(item, REF, claim.allocation)
    messages: list[str] = []

    def submit():  # the cell's _submit material gate, surveying its exact placements
        construction_coverage.assert_affordable(_no_rcon(), "nauvis", "player", plan, project_id, messages.append,
                                                True, (), 100)

    def readback():
        builder.complete_producing_material_projects(_no_rcon(), "nauvis", "player", messages.append,
                                                     reference_point=REF)

    def rival_can_take(name: str) -> int:
        return ledger.allocatable_stock(stock, claimant="rival")[name]

    with use_session_config(RELEASE):
        ledger.declare(project_id, bill, stock, target_item=item, priority=100, hold_until_producing=True,
                       compact_cell=claim, first_craft=first)  # as _reserve_compact_mall_project declares it
        ledger.declare("rival", {"copper-cable": 3, "iron-plate": 1, "passive-provider-chest": 1}, stock, priority=50)
        submit()  # initial submission: the reserve rides on the owed hardware and never gates placing it
        assert ledger.projects[project_id].required == bill
        ledger.begin_compact_dispatch(project_id)
        stock.update(first)
        assert (rival_can_take("copper-cable"), rival_can_take("iron-plate")) == (0, 0)

        # Bots built the machine and chests; two inserters and the substation are still ghosts.
        survey.update(installed={"assembling-machine-2": 1, "passive-provider-chest": 1, "requester-chest": 1},
                      remaining={"inserter": 2, "substation": 1})
        stock.clear()
        stock.update({**first, "inserter": 2, "substation": 1, "passive-provider-chest": 1})  # one new chest
        assert rival_can_take("passive-provider-chest") == 0  # M6.3: the placed cell holds the new chest
        readback()
        project = ledger.projects[project_id]
        assert project.required == {**first, "inserter": 2, "substation": 1}  # first craft + the ghosts
        assert project.released_hardware == survey["installed"] and project.full_bill == bill
        assert project.reserved == project.required  # ghosts and the first craft stay funded
        assert project.state == "constructing" and ledger.project_is_active(project_id)  # standing cell untouched
        assert (rival_can_take("passive-provider-chest"), rival_can_take("copper-cable")) == (1, 0)
        assert any("MATERIAL PROJECT HARDWARE RELEASED: paired_mall_electronic-circuit" in line for line in messages)

        # Partial replay: the substation and one inserter were built since and the gate re-surveys.
        survey["installed"].update({"inserter": 1, "substation": 1})
        survey["remaining"] = {"inserter": 1}
        stock.update({"inserter": 1, "substation": 0})
        submit()
        project = ledger.projects[project_id]
        assert project.required == {**first, "inserter": 1}
        assert project.released_hardware == survey["installed"] and project.full_bill == bill
        assert (rival_can_take("copper-cable"), rival_can_take("iron-plate")) == (0, 0)
        revision = ledger.revision
        readback()  # idempotent: the cell holds exactly what it still owes
        assert ledger.revision == revision
        # Re-entry re-declares the same full bill: the released hardware stays released.
        again = ledger.declare(project_id, bill, stock, target_item=item, priority=100, hold_until_producing=True,
                               compact_cell=_cell_claim(), first_craft=first)
        assert again.state == "constructing" and again.required == project.required

        # Release -> removal -> replay -> replacement: a removed inserter reduces released credit
        # back down and replacing it never double-counts or inflates full_bill.
        survey["installed"].pop("inserter")
        survey["remaining"] = {"inserter": 2}
        stock["inserter"] = 2
        submit()
        after_removal = ledger.projects[project_id]
        assert after_removal.required == {**first, "inserter": 2}
        assert "inserter" not in after_removal.released_hardware
        assert after_removal.full_bill == bill
        survey["installed"]["inserter"] = 1
        survey["remaining"] = {"inserter": 1}
        stock["inserter"] = 1
        submit()
        after_replacement = ledger.projects[project_id]
        assert after_replacement.required == {**first, "inserter": 1}
        assert after_replacement.released_hardware == survey["installed"]
        assert after_replacement.full_bill == bill
    # The readback surveyed the cell's own placements, whose hardware is exactly the bill's.
    assert builder.plan_material_bill(surveyed[0]) == hardware
    # Checkpoint round trip: the schema accepts the new fields and a reload keeps the reserve.
    assert set(_persisted(ledger)["projects"][0]) >= {"first_craft", "released_hardware"}
    reloaded = _ledger(tmp_path)
    assert reloaded.projects == ledger.projects
    with use_session_config(RELEASE):
        assert reloaded.allocatable_stock(stock, claimant="rival")["copper-cable"] == 0

    # A ghost is never credit, and an unreadable survey releases nothing.
    ghosted = _ledger(tmp_path / "ghosted")
    ghosted.declare(project_id, bill, bill, target_item=item, priority=100, hold_until_producing=True,
                    compact_cell=_cell_claim(), first_craft=first)
    ghosted.mark_constructing(project_id, bill)
    assert ghosted.release_placed_hardware(project_id, {}, hardware, bill) == {}
    monkeypatch.setattr(builder, "_MATERIAL_RESERVATION_LEDGER", ghosted)

    def unreadable(*_a):
        raise builder.live_base.TelemetryError("unreadable")

    monkeypatch.setattr(builder.live_base, "plan_construction_status", unreadable)
    with use_session_config(RELEASE):
        builder.complete_producing_material_projects(_no_rcon(), "nauvis", "player", messages.append,
                                                     reference_point=REF)
    assert ghosted.projects[project_id].required == bill and not ghosted.projects[project_id].released_hardware


def test_partial_installation_credit_is_conserved_across_repeated_surveys_and_reload(tmp_path):
    # Installed is a cumulative readback. A partial survey can leave some of
    # the bill neither installed nor reported owed, for example after replanning.
    for hardware in range(1, 6):
        for installed in range(hardware + 1):
            for owed in range(hardware - installed + 1):
                case = tmp_path / f"{hardware}-{installed}-{owed}"
                ledger = _ledger(case)
                first = {"inserter": 1}
                bill = {"inserter": hardware + 1}
                ledger.declare("cell", bill, bill, first_craft=first, hold_until_producing=True)
                ledger.mark_constructing("cell", bill)
                survey = ({"inserter": installed}, {"inserter": owed}, bill)
                credit = {"inserter": installed} if installed else {}
                assert ledger.release_placed_hardware("cell", *survey) == credit
                restarted = _ledger(case)
                assert restarted.release_placed_hardware("cell", *survey) == {}
                project = restarted.projects["cell"]
                assert project.full_bill == bill
                assert project.required["inserter"] == hardware + 1 - installed
                assert project.released_hardware == credit

                # A later complete observation may release the remaining hardware.
                restarted.release_placed_hardware("cell", {"inserter": hardware}, {}, bill)
                assert restarted.projects["cell"].required == first
                assert restarted.projects["cell"].full_bill == bill


def test_dependency_depth_funds_sulfur_before_the_chemical_pack_at_equal_priority(tmp_path):
    ledger = _ledger(tmp_path)
    stock = {"passive-provider-chest": 1, "assembling-machine-2": 1, "chemical-plant": 2}
    _contest(ledger, stock)
    with use_session_config(DEPTH):
        assert ledger.shortage_targets("chemical_sulfur_machines", stock) == {}
    assert ledger.projects["chemical_sulfur_machines"].state == "ready"
    pack = ledger.projects["paired_mall_chemical-science-pack"]
    assert pack.state == "supply_wait" and pack.reserved == {"assembling-machine-2": 1}  # waits, keeps its partial

    # The read-only audit names the edge and changes nothing, on disk or in memory.
    before = (ledger.path.read_bytes(), ledger.revision, dict(ledger.projects))
    facts = {fact["project_id"]: fact for fact in audit_reservations(ledger)}
    assert (ledger.path.read_bytes(), ledger.revision, dict(ledger.projects)) == before
    assert facts["paired_mall_chemical-science-pack"] == {
        "project_id": "paired_mall_chemical-science-pack", "target_item": "chemical-science-pack",
        "priority": 100, "state": "supply_wait", "active": True, "reserved": {"assembling-machine-2": 1},
        "missing": {"passive-provider-chest": 1}, "hold_until_producing": True,
        "depends_on": ["chemical_sulfur_machines"], "released_hardware": {}}
    assert facts["chemical_sulfur_machines"]["depends_on"] == [] and facts["chemical_sulfur_machines"]["missing"] == {}

    # Recipe closure alone orders producers: plastic feeds advanced circuits feeding the chemical pack.
    plastic = ledger.declare("chemical_refinery_and_plastic_machines", {"pipe": 1}, stock, priority=10,
                             produces=plan_recipe_products({"phases": [{"actions": [
                                 {"action_type": "place_ghost", "entity": "chemical-plant", "recipe": "plastic-bar",
                                  "position": {"x": 1.5, "y": 1.5}},
                                 {"action_type": "place_ghost", "entity": "oil-refinery",
                                  "recipe": "basic-oil-processing", "position": {"x": 9.5, "y": 1.5}}]}]}))
    assert plastic.produces == ("petroleum-gas", "plastic-bar")  # fluid recipes count by product
    order = [project.project_id for project in dependency_order(list(ledger.projects.values()))]
    # Petroleum feeds the sulfur packet through its own produces, not only through target items.
    assert order == ["chemical_refinery_and_plastic_machines", "chemical_sulfur_machines",
                     "paired_mall_chemical-science-pack"]

    # Producer to producer, neither naming a target item: refinery funds before sulfur at equal priority.
    oil = _ledger(tmp_path / "oil")
    oil_stock = {"passive-provider-chest": 1, "chemical-plant": 1, "oil-refinery": 1}
    oil.declare("chemical_sulfur_machines", {"passive-provider-chest": 1, "chemical-plant": 1}, oil_stock,
                priority=110, produces=("sulfur",))
    oil.declare("chemical_refinery_machines", {"passive-provider-chest": 1, "oil-refinery": 1}, oil_stock,
                priority=110, produces=("petroleum-gas",))
    assert oil.projects["chemical_sulfur_machines"].state == "ready"  # scalar order: sulfur declared first
    with use_session_config(DEPTH):
        oil.shortage_targets("chemical_refinery_machines", oil_stock)
    assert (oil.projects["chemical_refinery_machines"].state, oil.projects["chemical_sulfur_machines"].state) == (
        "ready", "supply_wait")
    assert {fact["project_id"]: fact["depends_on"] for fact in audit_reservations(oil)} == {
        "chemical_sulfur_machines": ["chemical_refinery_machines"], "chemical_refinery_machines": []}


def test_dependency_depth_cycles_fall_back_and_committed_construction_keeps_scalar_order(tmp_path):
    ledger = _ledger(tmp_path)
    stock = {"passive-provider-chest": 1}
    ledger.declare("x_cell", {"passive-provider-chest": 1}, stock, priority=100, produces=("x",), depends_on=("y",))
    ledger.declare("y_cell", {"passive-provider-chest": 1}, stock, priority=100, produces=("y",), depends_on=("x",))
    projects = list(ledger.projects.values())
    assert dependency_order(projects) == projects  # contradictory graph: the scalar order, unchanged
    with use_session_config(DEPTH):
        ledger.shortage_targets("x_cell", stock)
    assert (ledger.projects["x_cell"].state, ledger.projects["y_cell"].state) == ("ready", "supply_wait")

    # Committed construction is never preempted by an upstream waiting producer.
    committed = _ledger(tmp_path / "committed")
    _contest(committed, {})
    committed.mark_constructing("paired_mall_chemical-science-pack", {})
    with use_session_config(DEPTH):
        committed.shortage_targets("chemical_sulfur_machines", {"passive-provider-chest": 1, "chemical-plant": 2})
    assert committed.projects["paired_mall_chemical-science-pack"].reserved == {"passive-provider-chest": 1}
    assert committed.projects["chemical_sulfur_machines"].reserved == {"chemical-plant": 2}

    # The startup dependency budget still holds its chest for its named claimant.
    budget = _ledger(tmp_path / "budget")
    _contest(budget, {})
    budget.declare("conversion_iron-plate", {"passive-provider-chest": 1}, {}, target_item="iron-plate", priority=50)
    budget.set_dependency_budget({"passive-provider-chest": 1}, claimants=("conversion_iron-plate",))
    with use_session_config(DEPTH):
        budget.shortage_targets("conversion_iron-plate", {"passive-provider-chest": 1, "chemical-plant": 2})
    assert budget.projects["conversion_iron-plate"].reserved == {"passive-provider-chest": 1}


def _packet(entity: str, count: int, x: float = 0.0) -> dict:
    return {"phases": [{"name": entity, "actions": [
        {"action_type": "place_ghost", "entity": entity, "position": {"x": x + index + 0.5, "y": 0.5}}
        for index in range(count)]}]}


def test_per_packet_oil_precheck_submits_ready_packets_and_types_the_short_one(tmp_path, monkeypatch):
    monkeypatch.setattr(material_reservations, "_ACTIVE_LEDGER", None)
    packets = [("chemical_power_backbone", _packet("substation", 2)),
               ("chemical_refinery_and_plastic_machines", _packet("oil-refinery", 1, 10.0)),
               ("chemical_sulfur_machines", _packet("chemical-plant", 2, 20.0)),
               ("chemical_sulfur_water_pipeline", _packet("pipe", 4, 30.0))]
    spine = ["chemical_power_backbone", "chemical_refinery_and_plastic_machines"]
    stock = {"substation": 2, "oil-refinery": 1, "pipe": 4}
    submitted: list[str] = []
    monkeypatch.setattr(stage_chemical.live_base, "transferable_items", lambda *_a: dict(stock))
    monkeypatch.setattr(stage_chemical, "construction_supply_chain_is_scheduled", lambda *_a: False)
    monkeypatch.setattr(stage_chemical, "_submit", lambda _c, _b, _s, _p, name, _e, **_k: submitted.append(name))

    def submit(scope, emit=lambda _m: None):
        with use_session_config(scope):
            stage_chemical._submit_oil_cell_packets(object(), None, "nauvis", "player", packets, emit, spine=spine)

    # Default (HEAD): one short downstream packet blocks every ready one.
    with pytest.raises(MaterialShortage) as head:
        submit(OperationSessionConfig())
    assert type(head.value) is MaterialShortage and head.value.required == {"chemical-plant": 2} and submitted == []

    messages: list[str] = []
    with pytest.raises(stage_chemical.OilPacketBlocked) as blocked:
        submit(PER_PACKET, messages.append)
    assert submitted == ["chemical_power_backbone", "chemical_refinery_and_plastic_machines",
                         "chemical_sulfur_water_pipeline"]
    signal = blocked.value
    assert (signal.code, signal.stage, signal.required) == ("material_shortage", "chemical_oil_cell_packets",
                                                             {"chemical-plant": 2})
    assert signal.details["packet_blocked"] == [
        {"code": "packet_blocked", "packet": "chemical_sulfur_machines", "missing": {"chemical-plant": 2}}]
    assert signal.details["submitted_packets"] == submitted
    assert any("OIL PACKET BLOCKED: chemical_sulfur_machines short chemical-plant=2" in line for line in messages)

    # Spine guard: a short spine admits nothing, not even a funded downstream packet.
    submitted.clear()
    stock["oil-refinery"] = 0
    with pytest.raises(MaterialShortage) as spine_short:
        submit(PER_PACKET)
    assert type(spine_short.value) is MaterialShortage and spine_short.value.required == {"oil-refinery": 1}
    assert submitted == []
    # A placement shared with an admitted packet is charged once; a packet competing for stock the
    # admitted packets already spent is blocked, and the demand counts both.
    stock.update({"oil-refinery": 1, "chemical-plant": 1})
    packets += [("chemical_sulfur_petroleum_pipeline", _packet("pipe", 2, 30.0)),  # the water line's first two
                ("chemical_sulfur_extra_pipeline", _packet("pipe", 1, 40.0))]
    with pytest.raises(stage_chemical.OilPacketBlocked) as competing:
        submit(PER_PACKET)
    assert submitted == ["chemical_power_backbone", "chemical_refinery_and_plastic_machines",
                         "chemical_sulfur_water_pipeline", "chemical_sulfur_petroleum_pipeline"]
    assert competing.value.details["packet_blocked"] == [
        {"code": "packet_blocked", "packet": "chemical_sulfur_machines", "missing": {"chemical-plant": 1}},
        {"code": "packet_blocked", "packet": "chemical_sulfur_extra_pipeline", "missing": {"pipe": 1}}]
    assert competing.value.required == {"chemical-plant": 2, "pipe": 5}

    # Claimable, not raw, stock: a foreign blueprint's pending ghosts and a constructing reservation
    # hold pipes the water line needs, so it is blocked before submission while later funded packets
    # submit; a packet the submission gate still refuses is reported the same way, never aborting.
    ledger = _ledger(tmp_path)
    monkeypatch.setattr(material_reservations, "_ACTIVE_LEDGER", ledger)
    ledger.declare("retrofit_hold", {"pipe": 1}, {}, priority=95, hold_until_producing=True)
    ledger.mark_constructing("retrofit_hold", {})
    stock.clear()
    stock.update({"substation": 2, "oil-refinery": 1, "chemical-plant": 2, "pipe": 6})
    monkeypatch.setattr(stage_chemical.live_base, "plan_construction_status",
                        lambda _c, _s, _f, plan: {"remaining": construction_coverage._ghost_materials(plan)})
    monkeypatch.setattr(stage_chemical.live_base, "pending_construction_items", lambda *_a, **_k: {"pipe": 3})
    monkeypatch.setattr(stage_chemical.live_base, "construction_entity_states",
                        lambda _c, _s, _f, placements: dict.fromkeys(placements, "unplaced"))
    monkeypatch.setattr(construction_coverage, "_reservation_supply_estimates", lambda *_a: ({}, {}))
    attempts: list[str] = []

    def gated_submit(client, _b, surface, plan, name, emit, *, reservation_priority, **_k):
        attempts.append(name)
        if name == "chemical_sulfur_extra_pipeline":
            raise MaterialShortage(name, {"pipe-to-ground": 2}, {})
        construction_coverage.assert_affordable(client, surface, "player", plan, name, emit, True, (),
                                                reservation_priority)
        ledger.mark_constructing(name, stock)
        submitted.append(name)

    monkeypatch.setattr(stage_chemical, "_submit", gated_submit)
    packets[:] = [packets[0], packets[1], ("chemical_sulfur_water_pipeline", _packet("pipe", 4, 30.0)),
                  ("chemical_sulfur_machines", _packet("chemical-plant", 2, 20.0)),
                  ("chemical_sulfur_extra_pipeline", _packet("pipe", 1, 40.0)),
                  ("chemical_sulfur_petroleum_pipeline", _packet("pipe", 1, 50.0))]
    submitted.clear()
    with use_session_config(PER_PACKET), pytest.raises(stage_chemical.OilPacketBlocked) as claimable:
        stage_chemical._submit_oil_cell_packets(_no_rcon(), None, "nauvis", "player", packets, lambda _m: None,
                                                spine=spine)
    assert "chemical_sulfur_water_pipeline" not in attempts  # blocked up front, not by the gate
    assert submitted == ["chemical_power_backbone", "chemical_refinery_and_plastic_machines",
                         "chemical_sulfur_machines", "chemical_sulfur_petroleum_pipeline"]
    assert claimable.value.details["packet_blocked"] == [
        {"code": "packet_blocked", "packet": "chemical_sulfur_water_pipeline", "missing": {"pipe": 2}},
        {"code": "packet_blocked", "packet": "chemical_sulfur_extra_pipeline", "missing": {"pipe-to-ground": 2}}]
    # Top-level shortage signal includes foreign pending ghosts + competing holds so the runner sees the real deficit.
    assert claimable.value.available["pipe"] == 6
    assert claimable.value.required["pipe"] > claimable.value.available["pipe"]
    from training.laya_ops_runner import shortages as runner_shortages
    runner_outcome = {"ok": False, "operation": "produce", "params": {"item": "sulfur"},
                      "code": claimable.value.code, "details": claimable.value.details}
    assert runner_shortages([runner_outcome])["pipe"] > 0


def test_lever_wiring_records_first_craft_and_plan_products_only_when_armed(tmp_path, monkeypatch):
    plan = SimpleNamespace(spec=None, mall_storage_limit=1, fill_provider=False, mall_request_multiplier=None,
                           demand_slot=False)
    monkeypatch.setattr(builder.live_base, "transferable_items", lambda *_a: compact_mall_project_bill("pipe"))
    monkeypatch.setattr(builder, "_material_sources_and_rates", lambda *_a: ({}, {}))
    monkeypatch.setattr(builder, "_ghost_owed_shortage_targets", lambda _c, _s, _f, _st, shortage: shortage)
    for scope, expected in ((OperationSessionConfig(), {}), (RELEASE, {"iron-plate": 1})):
        ledger = _ledger(tmp_path / f"cell-{bool(expected)}")
        monkeypatch.setattr(builder, "_MATERIAL_RESERVATION_LEDGER", ledger)
        with use_session_config(scope):
            builder._reserve_compact_mall_project(object(), "nauvis", "player", "pipe", plan, None, lambda _m: None)
        assert ledger.projects["paired_mall_pipe"].first_craft == expected

    sulfur = {"phases": [{"actions": [{"action_type": "place_ghost", "entity": "chemical-plant", "recipe": "sulfur",
                                        "position": {"x": 0.5, "y": 0.5}}]}]}
    monkeypatch.setattr(construction_coverage.live_base, "transferable_items", lambda *_a: {"chemical-plant": 1})
    monkeypatch.setattr(construction_coverage, "_reservation_supply_estimates", lambda *_a: ({}, {}))
    for scope, expected in ((OperationSessionConfig(), ()), (DEPTH, ("sulfur",))):
        ledger = _ledger(tmp_path / f"packet-{bool(expected)}")
        monkeypatch.setattr(construction_coverage, "active_material_ledger", lambda ledger=ledger: ledger)
        with use_session_config(scope):
            construction_coverage.assert_affordable(object(), "nauvis", "player", sulfur, "chemical_sulfur_machines",
                                                    lambda _m: None, True)
        assert ledger.projects["chemical_sulfur_machines"].produces == expected


def test_hardware_credit_equation_is_idempotent_for_unbounded_counts():
    z3 = pytest.importorskip("z3")
    held, credited, owed, installed = z3.Ints("held credited owed installed")

    def released(hardware, previous_credit):
        remaining_room = hardware - owed
        newly_observed = installed - previous_credit
        limit = z3.If(remaining_room <= newly_observed, remaining_room, newly_observed)
        return z3.If(limit > 0, limit, 0)

    delta = released(held, credited)
    solver = z3.Solver()
    solver.add(held >= 0, credited >= 0, owed >= 0, installed >= 0)
    solver.add(z3.Or(delta < 0, delta > held,
                     z3.And(delta > 0, credited + delta > installed),
                     z3.And(delta > 0, held - delta < owed),
                     released(held - delta, credited + delta) != 0))
    assert solver.check() == z3.unsat
