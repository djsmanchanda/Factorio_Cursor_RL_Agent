# Path: tests/test_steel_district.py | Purpose: Check collision preflight and alternate sites for a steel district.

import json
from math import floor
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as builder, construction_coverage as coverage, science_feedstocks, stage_transport
from orchestrator.material_reservations import CompactCellClaim, MaterialReservationLedger
from planners import smelter_block
from planners.plan_validation import actions, entity_footprint_tiles, occupied_tile_indices, validate_no_collisions

pytestmark = pytest.mark.deterministic


MALL = (0, 0)
IRON_PROVIDER = (146.5, 22.5)

# The 24-furnace bootstrap ledger supplies the provider. Receipted trunk
# placements supply the neighboring inserter, belts and priority splitter.
# This compact survey carries the relevant placements, since no per-decision
# water or occupancy snapshot survives in the invocation.
TRUNK = (
    ("passive-provider-chest", IRON_PROVIDER, None),
    ("fast-inserter", (146.5, 21.5), "north"),
    *(("transport-belt", (x + 0.5, 20.5), "east") for x in (145, 146, 147, 148, 150, 151)),
    ("splitter", (149.5, 21.0), "east"),
    ("underground-belt", (150.5, 19.5), "north"),
    ("transport-belt", (150.5, 21.5), "south"),
    ("transport-belt", (150.5, 22.5), "south"),
    ("medium-electric-pole", (148.5, 23.5), None),
    ("roboport", (146.0, 25.0), None),
)


@pytest.fixture
def steel_world(tmp_path, monkeypatch):
    native = {
        pos: {"action_type": "place_ghost", "entity": name, "direction": direction,
              "position": {"x": pos[0], "y": pos[1]}}
        for name, pos, direction in TRUNK
    }
    occupied = occupied_tile_indices([("installed trunk", {"phases": [{"actions": list(native.values())}]})])
    iron_refinery = smelter_block.generate_managed_refinery_plan("iron-plate", 24, origin_x=95, origin_y=8, variant="basic")
    reserved = occupied_tile_indices([("reserved iron refinery", iron_refinery)])
    client = SimpleNamespace(command=lambda *_: pytest.fail("unexpected RCON"))
    bridge = SimpleNamespace()
    ledger = SimpleNamespace(path=tmp_path / "materials.json")
    seed = ledger.path.with_suffix(".steel-seed.json")
    seed.write_text('{"phases": []}')
    record_path = ledger.path.with_suffix(".steel-district.json")
    monkeypatch.setattr(builder, "_MATERIAL_RESERVATION_LEDGER", ledger)
    monkeypatch.setattr(builder, "_bootstrap_state", lambda _: SimpleNamespace(replacement_provider=IRON_PROVIDER))
    monkeypatch.setattr(science_feedstocks, "_district_reserved_tiles", lambda _: reserved.copy())

    def entity_at(_client, _surface, point):
        a = native.get(point)
        if a is not None:
            name = a["entity"]
            kind = {"passive-provider-chest": "logistic-container", "fast-inserter": "inserter"}.get(name, name)
            return {"name": name, "type": kind, "force": "player"}
        return None

    def survey(_client, _surface, lo, hi, **_):
        return {(x, y) for x, y in occupied
                if floor(lo[0]) <= x <= floor(hi[0]) and floor(lo[1]) <= y <= floor(hi[1])}

    monkeypatch.setattr(builder.live_base, "entity_at", entity_at)
    monkeypatch.setattr(builder.live_base, "occupied_tiles", survey)
    monkeypatch.setattr(builder.live_base, "entity_signatures_at", lambda *_: {(146.5, 21.5): {"direction": 0}})
    monkeypatch.setattr(builder.live_base, "transport_belt_direction_at",
                        lambda _client, _surface, point: native.get(point, {}).get("direction"))
    monkeypatch.setattr(builder.live_base, "available_items", lambda *_: {"iron-plate": 4800})
    monkeypatch.setattr(builder.live_base, "occupied_tile_owners", lambda *_: {})
    submitted = []
    monkeypatch.setattr(builder, "assert_affordable",
                        lambda _c, _s, _f, plan, *_args, **_kw: validate_no_collisions([("steel district", plan)]))
    monkeypatch.setattr(builder, "_submit", lambda _c, _b, _s, plan, *_args, **_kw: submitted.append(plan))
    monkeypatch.setattr(builder, "_ensure_power_anchor_on_generated_network", lambda *_: None)
    monkeypatch.setattr(builder, "retire_entities_via_bots", lambda *_: None)
    monkeypatch.setattr(builder, "_retire_unused_starter_power_branch", lambda *_: None)
    monkeypatch.setattr(builder, "bring_stage_up", lambda *a, **kw: None)
    monkeypatch.setattr(builder, "_diagnose_machines", lambda *a, **kw: None)
    return SimpleNamespace(client=client, bridge=bridge, native=native, occupied=occupied, reserved=reserved,
                           record_path=record_path, submitted=submitted)


def promote(world, site=None):
    with builder.selecting_steel_site(site):
        return builder._promote_compact_steel(world.client, world.bridge, "nauvis", "player", MALL, lambda _: None)


@pytest.mark.parametrize(
    ("finite", "other_steel", "builds"),
    [(True, 10, True), (False, 10, False), (True, 291, False)],
    ids=["funded-finite-order", "standing-order", "steel-held-by-other-project"],
)
def test_funded_pole_order_can_use_steel_without_promoting_the_seed(
    monkeypatch, tmp_path, finite, other_steel, builds,
):
    # Wave 38 control 99602 d331: a ready compact bill, 293 transferable steel,
    # no working steel producer, and a blocked 240-candidate district search.
    item = "medium-electric-pole"
    spec = {"machine": "assembling-machine-1", "craft_time": 0.5, "product_amount": 1,
            "ingredients": ("steel-plate", "iron-stick", "copper-cable"), "amounts": (2, 4, 2)}
    monkeypatch.setitem(builder.LINE_RECIPES, item, spec)
    stock = {"steel-plate": 293, "iron-stick": 19, "copper-cable": 874, item: 10,
             "assembling-machine-1": 5, "inserter": 71, "requester-chest": 2, "passive-provider-chest": 3}
    monkeypatch.setattr(builder.live_base, "transferable_items", lambda *_: stock)
    ledger = MaterialReservationLedger(tmp_path / "script-output", episode_id="pole-order",
                                       surface="nauvis", force="player")
    ledger.declare("other_project", {"steel-plate": other_steel}, stock, priority=110)
    claim = CompactCellClaim(((38, 44), "left"), False)
    project = ledger.declare(
        "paired_mall_medium-electric-pole",
        {"assembling-machine-1": 1, "inserter": 2, "requester-chest": 1, "passive-provider-chest": 1,
         "steel-plate": 2, "iron-stick": 4, "copper-cable": 2},
        stock, target_item=item, priority=100, compact_cell=claim,
    )
    assert project.state == "ready"
    monkeypatch.setattr(builder, "_MATERIAL_RESERVATION_LEDGER", ledger)
    monkeypatch.setattr(builder, "_reserve_compact_mall_project", lambda *_, **_kw: project)
    monkeypatch.setattr(builder, "_plan_line", lambda *_, **_kw: builder._LinePlan(
        existing=None, spec=spec, production_target=13, mall_storage_limit=13,
        fill_provider=False, mall_request_multiplier=None, demand=0.0, saturated=False,
        promoted_count=None, promote_to_line=False, at_size=False,
    ))
    monkeypatch.setattr(builder, "_has_producer", lambda *args: args[-1] != "steel-plate")
    for name in ("_ensure_chemical_ladder_predecessor", "_is_pre_core_temporary_mall_item",
                 "_is_post_ac_finite_batch_item", "_service_bootstrap_loan", "_reclaim_starved_standing_cell",
                 "_refresh_mall_cell", "_startup_mall_item_cap", "_quad_bootstrap_mall_enabled"):
        monkeypatch.setattr(builder, name, lambda *_, **_kw: None)
    monkeypatch.setattr(builder, "_rationed_mall_wip_gap", lambda *_: 0)
    monkeypatch.setattr(builder, "_power_generation_capability_started", lambda *_: True)
    monkeypatch.setattr(builder, "_independent_mall_ready", lambda *_: True)
    monkeypatch.setattr("orchestrator.mall_construction.resume_managed_paired_mall", lambda *_: None)
    monkeypatch.setattr("orchestrator.mall_construction.resume_for_item", lambda *_: None)

    def blocked_district(*_):
        raise builder.StuckError("steel district site rejected", code="infrastructure_collision", details={
            "plan": "steel_district", "site_search": {"candidate_count": 240},
        })

    monkeypatch.setattr(builder, "_promote_compact_steel", blocked_district)
    placements = []

    def compact_build(_c, _b, _s, _f, recipe, sources, *_args, **kwargs):
        placements.append((recipe, sources, kwargs["reservation_owner"], kwargs["stock_gate_target"]))

    monkeypatch.setattr(builder, "build_compact_mall_stage", compact_build)
    client = SimpleNamespace(command=lambda *_: pytest.fail("unexpected native read"))
    logs = []
    args = (client, object(), "nauvis", "player", item, MALL, logs.append)
    if builds:
        builder.produce_to_demand(*args, stock_target=13, finite=finite)
        assert placements == [(item, {}, project.project_id, 13)]
    else:
        with pytest.raises(builder.StuckError) as refused:
            builder.produce_to_demand(*args, stock_target=13, finite=finite)
        assert refused.value.details["site_search"]["candidate_count"] == 240
        assert not placements
    assert ledger.projects["other_project"].reserved["steel-plate"] == other_steel


def plan(world, site=None, search=None):
    return builder._plan_steel_district(
        world.client, "nauvis", "player", MALL, world.reserved, site, search=search)


def test_reserved_site_offers_an_alternate_without_submitting(steel_world):
    world = steel_world
    draft, _ = plan(world)
    blocked_site = draft["site"]
    furnace = next(action for action in actions(draft["plan"]) if action["entity"] == "electric-furnace")
    world.reserved.update(entity_footprint_tiles(furnace))

    with pytest.raises(builder.StuckError) as refused:
        promote(world, blocked_site)

    assert refused.value.code == "infrastructure_collision"
    assert refused.value.details["steel_site"] == blocked_site
    alternate = refused.value.details["alternate_steel_site"]
    assert alternate != blocked_site
    assert not world.submitted
    replacement, _ = plan(world, alternate)
    assert replacement is not None
    assert all(not entity_footprint_tiles(action) & world.reserved for action in actions(replacement["plan"]))


@pytest.mark.parametrize("other_side_clear", [False, True])
def test_steel_preflights_live_splitters_before_any_reservation(monkeypatch, tmp_path, other_side_clear):
    ledger = SimpleNamespace(path=tmp_path / "materials.json", surface="nauvis", force="player")
    ledger.path.with_suffix(".steel-seed.json").write_text("{}")
    monkeypatch.setattr(builder, "_MATERIAL_RESERVATION_LEDGER", ledger)
    monkeypatch.setattr(builder, "_power_generation_capability_started", lambda *_: True)
    monkeypatch.setattr(builder, "_bootstrap_state", lambda _: SimpleNamespace(replacement_provider=(148.5, 20.5)))
    monkeypatch.setattr(stage_transport, "_through_belt_source", lambda *_: (148.5, 20.5))
    monkeypatch.setattr(stage_transport, "_plan_belt_transport", lambda *a, **k: ([], "transport-belt", False))
    monkeypatch.setattr(builder.live_base, "transport_belt_direction_at", lambda *_: "east")
    monkeypatch.setattr(builder.live_base, "entity_at", lambda *_: None)
    occupied = {(148, 19), (149, 19)}
    if not other_side_clear:
        occupied.update({(148, 21), (149, 21)})
    events = []

    def footprint(*_args, **_kwargs):
        events.append("survey")
        return occupied

    def selected(item, count, *, origin_x, origin_y, variant):
        return {"phases": [{"name": "steel_row", "actions": [
            {"action_type": "place_ghost", "entity": "electric-furnace",
             "position": {"x": origin_x + 0.5, "y": origin_y + 0.5}},
        ]}]}

    def affordable(*args, **kwargs):
        events.append("reservation ok")
        assert not entity_footprint_tiles(args[3]["phases"][0]["actions"][0]) & occupied

    def stop_after_selection(*_args, **_kwargs):
        raise builder.ProductionPrerequisiteDeferred("stop after selection")

    monkeypatch.setattr(builder.live_base, "occupied_tiles", footprint)
    monkeypatch.setattr(smelter_block, "generate_managed_refinery_plan", selected)
    monkeypatch.setattr(smelter_block, "refinery_interfaces",
                        lambda *a, **k: SimpleNamespace(provider=(164.5, 0.5), power_anchor=(165, 1),
                                                        ore_inputs=[(160.5, 0.5)]))
    monkeypatch.setattr(builder, "assert_affordable", affordable)
    monkeypatch.setattr(builder, "_submit", stop_after_selection)
    args = (SimpleNamespace(command=lambda *_: ""), object(), "nauvis", "player", (128, 0), {}, lambda _: None)
    if not other_side_clear:
        with pytest.raises(coverage.StuckError, match="before material reservation") as refused:
            builder._prep_steel_district(*args)
        assert refused.value.code == "infrastructure_collision"
        assert refused.value.details["blocked_tiles"]
        assert "reservation ok" not in events
        return
    assert builder._prep_steel_district(*args) is False
    assert events[0] == "survey" and events[-1] == "reservation ok"
    record = json.loads(ledger.path.with_suffix(".steel-district.json").read_text())
    assert record["site"]["split_side"] == 1
