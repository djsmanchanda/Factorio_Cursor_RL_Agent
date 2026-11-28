# Path: tests/test_steel_bootstrap.py
# Purpose: Compact steel geometry and phase safety regressions.
from types import SimpleNamespace
import json
import pytest
from planners.steel_bootstrap import steel_seed, VECTORS
from planners.plan_validation import validate_no_collisions, validate_build_plan
from orchestrator import autonomous_builder as builder
from orchestrator import construction_coverage
from orchestrator.material_reservations import MaterialReservationLedger


@pytest.mark.parametrize("direction", list(VECTORS))
@pytest.mark.parametrize("mined", [False, True])
def test_seed_has_no_feed_belt_and_fits(direction, mined):
    plan = steel_seed((0.5, 0.5), direction, mined=mined)
    validate_build_plan(plan)
    validate_no_collisions([("seed", plan)])
    actions = plan["phases"][0]["actions"]
    assert not any("belt" in a["entity"] or "requester" in a["entity"] for a in actions)
    assert sum(a["entity"] == "electric-furnace" for a in actions) == (2 if mined else 1)
    assert all("recipe" not in a for a in actions if a["entity"] == "electric-furnace")


def test_seed_cannot_precede_iron_retirement(monkeypatch):
    monkeypatch.setattr(
        builder, "_bootstrap_state",
        lambda *_a: SimpleNamespace(
            lifecycle_state="validating", replacement_submitted=True,
        ),
    )
    monkeypatch.setattr(builder, "_verified_iron_pioneer_output", lambda *_a: False)
    with pytest.raises(builder.ProductionPrerequisiteDeferred) as error:
        builder._build_compact_steel_seed(object(), object(), "nauvis", "player", (0,0), (0,0), print)
    assert error.value.code == "steel_iron_retirement_wait"


@pytest.mark.parametrize("has_feed", (False, True))
def test_compact_seed_site_wait_retains_why_each_search_failed(tmp_path, monkeypatch, has_feed):
    origin = (0.5, 0.5)
    reserved = set().union(*(
        builder.planned_footprint_tiles(steel_seed(origin, direction, pole_side=side))
        for direction in VECTORS for side in (-1, 1)
    ))
    occupied = builder.planned_footprint_tiles(steel_seed((15.5, 15.5), "north", mined=True))
    monkeypatch.setattr(builder, "_bootstrap_state", lambda _: SimpleNamespace(
        lifecycle_state="released", reservations={"refinery_growth": reserved},
    ))
    monkeypatch.setattr(builder, "_MATERIAL_RESERVATION_LEDGER", SimpleNamespace(path=tmp_path / "ledger.json"))
    monkeypatch.setattr(builder, "_adopt_legacy_steel_seed_reservation", lambda *_: None)
    monkeypatch.setattr(builder, "_transferable_or_available_stock", lambda *_: {})
    monkeypatch.setattr(builder.live_base, "occupied_tiles", lambda *_: set(occupied))
    monkeypatch.setattr(builder.live_base, "direct_plate_starter_sites", lambda *_a, **_k: (
        [SimpleNamespace(drill_position=(15.5, 15.5), output_direction="north")] if has_feed else []
    ))
    monkeypatch.setattr(builder, "_submit", lambda *_a, **_kw: pytest.fail("Refused site submitted a plan"))
    client = SimpleNamespace(command=lambda _: json.dumps([origin] if has_feed else []))

    with pytest.raises(builder.ProductionPrerequisiteDeferred) as refused:
        builder._build_compact_steel_seed(client, object(), "nauvis", "player", origin, origin, lambda _: None)

    assert refused.value.code == "steel_seed_site_wait"
    facts = refused.value.details
    assert facts["iron_feed_belts"] == int(has_feed)
    assert facts["belt_candidates_checked"] == (8 if has_feed else 0)
    assert facts["belt_candidates_occupied"] == 0
    assert facts["belt_candidates_reserved"] == (8 if has_feed else 0)
    if has_feed:
        assert len(facts["belt_rejections"]) == 4
        assert facts["belt_rejections"][0]["reserved_tile"] is not None
        assert facts["mined_fallback"]["status"] == "steel_footprint_occupied"
        assert facts["mined_fallback"]["occupied_tiles"]
    else:
        assert not facts["belt_rejections"]
        assert facts["mined_fallback"]["status"] == "no_plate_starter_site"
    assert not (tmp_path / "ledger.steel-seed.json").exists()


def test_verified_iron_pioneer_output_breaks_steel_cycle(monkeypatch):
    client = SimpleNamespace(command=lambda *_a: "")
    monkeypatch.setattr(
        builder.live_base, "chest_contents",
        lambda *_a: {"iron-plate": 3},
    )

    assert builder._verified_iron_pioneer_output(
        client, "nauvis", (10.5, 10.5),
    ) is True


def test_pioneer_seed_admission_protects_foreign_funded_hardware(tmp_path, monkeypatch):
    stock = {"passive-provider-chest": 1, "medium-electric-pole": 2, "electric-furnace": 2,
             "inserter": 2, "electric-mining-drill": 1}
    ledger = MaterialReservationLedger(tmp_path / "script-output", episode_id="pioneer",
                                       surface="nauvis", force="player")
    ledger.declare("conversion_steel-plate", {"medium-electric-pole": 2}, stock, priority=100)
    ledger.declare("funded_refinery", {"passive-provider-chest": 1}, stock)
    monkeypatch.setattr(builder, "_MATERIAL_RESERVATION_LEDGER", ledger)
    monkeypatch.setattr(construction_coverage, "active_material_ledger", lambda: ledger)
    monkeypatch.setattr(builder.live_base, "transferable_items", lambda *_a: stock)
    monkeypatch.setattr(construction_coverage, "_reservation_supply_estimates", lambda *_a: ({}, {}))
    monkeypatch.setattr(builder, "_bootstrap_state", lambda *_a: SimpleNamespace(
        lifecycle_state="provisioning", replacement_submitted=True, reservations={},
    ))
    monkeypatch.setattr(builder, "_verified_iron_pioneer_output", lambda *_a: True)
    monkeypatch.setattr(builder.live_base, "run_silent_command", lambda *_a: "[]")
    monkeypatch.setattr(builder.live_base, "occupied_tiles", lambda *_a: set())
    monkeypatch.setattr(builder.live_base, "direct_plate_starter_sites", lambda *_a, **_k: [
        SimpleNamespace(drill_position=(12.5, 12.5), output_direction="east"),
    ])
    submissions = []
    monkeypatch.setattr(builder, "_submit", lambda _c, _b, _s, _p, name, *_a, **_k: submissions.append(name))
    monkeypatch.setattr(builder, "bring_stage_up", lambda *_a, **_k: None)
    monkeypatch.setattr(builder, "_ensure_power_anchor_on_generated_network", lambda *_a, **_k: None)
    monkeypatch.setattr(builder, "_diagnose_machines", lambda *_a, **_k: None)

    def seed():
        return builder._build_compact_steel_seed(object(), object(), "nauvis", "player",
                                                 (0, 0), (0, 0), lambda _m: None)

    before = ledger.projects.copy()
    with pytest.raises(builder.MaterialShortage) as blocked:
        seed()
    assert blocked.value.stage == "compact_steel_seed_preflight"
    assert blocked.value.details["material_allocation"]["passive-provider-chest"]["allocatable"] == 0
    assert ledger.projects == before
    assert not ledger.path.with_suffix(".steel-seed.json").exists()
    assert not submissions

    stock["passive-provider-chest"] += 1
    assert seed() == (22.5, 12.5)
    assert submissions == ["conversion_steel-plate"]
    assert ledger.projects["funded_refinery"] == before["funded_refinery"]
    assert ledger.projects["conversion_steel-plate"].reserved == {
        "electric-furnace": 2, "electric-mining-drill": 1, "inserter": 2,
        "medium-electric-pole": 2, "passive-provider-chest": 1,
    }

    # Reopening the exact seed plan does not restore a spent material claim.
    ledger.complete("conversion_steel-plate")
    stock["passive-provider-chest"] = 1
    with pytest.raises(builder.MaterialShortage) as retry:
        seed()
    allocation = retry.value.details["material_allocation"]["passive-provider-chest"]
    assert allocation["foreign_reservations"] == {"funded_refinery": 1}
    assert submissions == ["conversion_steel-plate"]


def test_steel_seed_adopts_legacy_reservation_without_taking_power_bridge_stock(tmp_path):
    """The old split identity must collapse to one pole-owning transaction."""
    ledger = MaterialReservationLedger(
        tmp_path / "script-output" / "factorio_cursor_rl",
        episode_id="episode-steel-legacy", surface="nauvis", force="player",
    )
    stock = {"medium-electric-pole": 4}
    ledger.declare(
        "conversion_steel-plate", {"medium-electric-pole": 2}, stock,
        target_item="steel-plate", priority=100,
    )
    ledger.declare("power_bridge", {"medium-electric-pole": 2}, stock, priority=50)
    ledger.declare(
        "compact_steel_seed",
        {"medium-electric-pole": 2, "electric-furnace": 1}, stock,
        target_item="steel-plate", priority=50,
    )

    builder._adopt_legacy_steel_seed_reservation(ledger, stock, lambda _m: None)

    assert ledger.projects["compact_steel_seed"].state == "completed"
    assert ledger.projects["conversion_steel-plate"].required == {
        "electric-furnace": 1, "medium-electric-pole": 2,
    }
    assert ledger.projects["conversion_steel-plate"].reserved == {
        "medium-electric-pole": 2,
    }
    assert ledger.projects["power_bridge"].reserved == {
        "medium-electric-pole": 2,
    }
    assert ledger.required_stock("medium-electric-pole") == 4


def test_steel_seed_adoption_renames_legacy_project_when_fence_is_absent(tmp_path):
    ledger = MaterialReservationLedger(
        tmp_path / "script-output" / "factorio_cursor_rl",
        episode_id="episode-steel-legacy-only", surface="nauvis", force="player",
    )
    stock = {"medium-electric-pole": 2}
    legacy_priority = 50
    ledger.declare(
        "compact_steel_seed", {"medium-electric-pole": 2}, stock,
        target_item="steel-plate", priority=legacy_priority,
    )

    builder._adopt_legacy_steel_seed_reservation(ledger, stock, lambda _m: None)

    assert set(ledger.projects) == {"conversion_steel-plate", "compact_steel_seed"}
    assert ledger.projects["compact_steel_seed"].state == "completed"
    project = ledger.projects["conversion_steel-plate"]
    assert project.reserved == {"medium-electric-pole": 2}
    # Adoption lifts the legacy ordinary-priority bill to the starter fence.
    assert project.priority == builder._STEEL_STARTER_RESERVATION_PRIORITY
    assert project.priority > legacy_priority


@pytest.mark.parametrize("constructing", [False, True])
def test_steel_startup_fence_does_not_shrink_expanded_bill_on_restart(tmp_path, monkeypatch, constructing):
    ledger = MaterialReservationLedger(
        tmp_path / "script-output" / "factorio_cursor_rl",
        episode_id="episode-steel-restart", surface="nauvis", force="player",
    )
    stock = {"medium-electric-pole": 4}
    ledger.declare(
        "conversion_steel-plate",
        {"electric-furnace": 1, "medium-electric-pole": 2}, stock,
        target_item="steel-plate", priority=100,
    )
    if constructing:
        ledger.mark_constructing("conversion_steel-plate", stock)
    state_before = ledger.projects["conversion_steel-plate"].state
    monkeypatch.setattr(builder, "_MATERIAL_RESERVATION_LEDGER", ledger)
    monkeypatch.setattr(builder, "_production_started", lambda *_a: False)
    monkeypatch.setattr(builder, "_steel_starter_power_seed_bill", lambda: {
        "medium-electric-pole": 2,
    })
    monkeypatch.setattr(builder, "_transferable_or_available_stock", lambda *_a: stock)
    monkeypatch.setattr(
        builder, "_material_sources_and_rates", lambda *_a: ({}, {}),
    )

    builder._reserve_steel_starter_power_seed(
        object(), "nauvis", "player", {"steel-plate": 1}, lambda _m: None,
    )

    assert ledger.projects["conversion_steel-plate"].required == {
        "electric-furnace": 1, "medium-electric-pole": 2,
    }
    assert ledger.projects["conversion_steel-plate"].state == state_before


def test_steel_promotion_is_gated_before_cached_source(monkeypatch):
    monkeypatch.setattr(builder, "MANAGED_INTERMEDIATE_SOURCES", {"steel-plate": (1,2)})
    monkeypatch.setattr(builder, "_complete_material_producer", lambda *_a, **_k: None)
    ready = [False]
    monkeypatch.setattr(builder, "_power_generation_capability_started", lambda *_a: ready[0])
    calls = []
    monkeypatch.setattr(builder, "_promote_compact_steel", lambda *_a: calls.append(True) or (3,4))
    client = SimpleNamespace(command=lambda *_a: "")
    assert builder.ensure_produced(client, object(), "nauvis", "player", "steel-plate", (0,0), print) == (1,2)
    assert not calls
    ready[0] = True
    assert builder.ensure_produced(client, object(), "nauvis", "player", "steel-plate", (0,0), print) == (3,4)
    assert calls == [True]


@pytest.mark.parametrize("crafted", [False, True])
def test_replacement_must_produce_before_seed_retirement(monkeypatch, tmp_path, crafted):
    from planners.smelter_block import generate_managed_refinery_plan, refinery_interfaces
    path = tmp_path / "episode.json"
    monkeypatch.setattr(builder, "_MATERIAL_RESERVATION_LEDGER", SimpleNamespace(path=path))
    seed = steel_seed((0.5, 0.5), "south")
    path.with_suffix(".steel-seed.json").write_text(json.dumps(seed))
    plan = generate_managed_refinery_plan("steel-plate", 6, origin_x=40, origin_y=40, variant="basic")
    interface = refinery_interfaces(6, origin_x=40, origin_y=40, variant="basic")
    path.with_suffix(".steel-district.json").write_text(json.dumps({
        "plan":plan, "provider":interface.provider, "power":interface.power_anchor,
    }))
    monkeypatch.setattr(builder, "_submit", lambda *_a, **_k: None)
    monkeypatch.setattr(builder, "bring_stage_up", lambda *_a, **_k: None)
    monkeypatch.setattr(builder, "_diagnose_machines", lambda *_a, **_k: [])
    monkeypatch.setattr(builder.live_base, "machine_health", lambda _c,_s,ps: ({}, {p:1000 if crafted else 0.5 for p in ps}))
    monkeypatch.setattr(builder.live_base, "chest_contents", lambda *_a: {"steel-plate": int(crafted)})
    monkeypatch.setattr(builder, "_ensure_power_anchor_on_generated_network", lambda *_a: None)
    retired = []
    monkeypatch.setattr(builder, "retire_entities_via_bots", lambda *args: retired.append(args[4]))
    monkeypatch.setattr(builder, "_retire_unused_starter_power_branch", lambda *_a: None)
    if crafted:
        assert builder._promote_compact_steel(object(),object(),"nauvis","player",(0,0),print) == interface.provider
        assert len(retired) == 1
        assert json.loads(path.with_suffix(".steel-district.json").read_text())["complete"]
    else:
        with pytest.raises(builder.ProductionPrerequisiteDeferred):
            builder._promote_compact_steel(object(),object(),"nauvis","player",(0,0),print)
        assert retired == []


def _ladder_loan(item):
    return SimpleNamespace(target_item=item)


def test_oil_ladder_breaks_steel_promotion_gate(monkeypatch):
    """2026-09-11: oil-refinery loan built at 0/1 on steel-plate while the
    6-furnace promotion waited on advanced circuits (which wait on oil)."""
    monkeypatch.setattr(
        builder, "active_bootstrap_loans", lambda *_a: [_ladder_loan("oil-refinery")],
    )
    monkeypatch.setattr(
        builder, "_production_started",
        lambda _c, _s, _f, item: item == "steel-plate",
    )
    monkeypatch.setattr(
        builder, "_power_generation_capability_started", lambda *_a: False,
    )
    assert builder._oil_ladder_waits_on_steel_seed(object(), "nauvis", "player") is True


def test_steel_gate_holds_without_ladder_or_seed(monkeypatch):
    monkeypatch.setattr(builder, "active_bootstrap_loans", lambda *_a: [])
    monkeypatch.setattr(builder, "_production_started", lambda _c, _s, _f, _i: True)
    monkeypatch.setattr(
        builder, "_power_generation_capability_started", lambda *_a: False,
    )
    assert builder._oil_ladder_waits_on_steel_seed(object(), "nauvis", "player") is False
    monkeypatch.setattr(
        builder, "active_bootstrap_loans",
        lambda *_a: [_ladder_loan("chemical-plant")],
    )
    monkeypatch.setattr(builder, "_production_started", lambda _c, _s, _f, _i: False)
    assert builder._oil_ladder_waits_on_steel_seed(object(), "nauvis", "player") is False
    monkeypatch.setattr(builder, "_production_started", lambda _c, _s, _f, _i: True)
    monkeypatch.setattr(
        builder, "_power_generation_capability_started", lambda *_a: True,
    )
    assert builder._oil_ladder_waits_on_steel_seed(object(), "nauvis", "player") is False


def test_prep_promotes_for_ladder_before_advanced_circuits(monkeypatch, tmp_path):
    """The prep reaches promotion (not the early False) when the ladder waits."""
    path = tmp_path / "episode.json"
    monkeypatch.setattr(
        builder, "_MATERIAL_RESERVATION_LEDGER", SimpleNamespace(path=path)
    )
    path.with_suffix(".steel-seed.json").write_text(json.dumps({"phases": []}))
    monkeypatch.setattr(
        builder, "active_bootstrap_loans", lambda *_a: [_ladder_loan("pumpjack")],
    )
    monkeypatch.setattr(
        builder, "_production_started",
        lambda _c, _s, _f, item: item == "steel-plate",
    )
    monkeypatch.setattr(
        builder, "_power_generation_capability_started", lambda *_a: False,
    )
    monkeypatch.setattr(builder, "MANAGED_INTERMEDIATE_SOURCES", {})
    promoted = []
    monkeypatch.setattr(
        builder, "_promote_compact_steel",
        lambda *_a: promoted.append(True) or (7, 8),
    )
    assert builder._prep_steel_district(
        object(), object(), "nauvis", "player", (0, 0), {}, print
    ) is True
    assert promoted == [True]
    assert builder.MANAGED_INTERMEDIATE_SOURCES["steel-plate"] == (7, 8)


def test_serve_mall_task_retries_medium_pole_after_steel_seed_defer(monkeypatch):
    """Episode-5162 regression: steel_power_cycle_break must advance steel
    and park medium-pole for retry rather than aborting as unhandled_exception."""
    monkeypatch.setattr(builder, "_MATERIAL_RESERVATION_LEDGER", None)
    deferred = builder.ProductionPrerequisiteDeferred(
        "medium-electric-pole waits for the compact steel seed to establish",
        code="steel_power_cycle_break",
        state="producing",
        details={"target": "medium-electric-pole", "steel_target": 16},
    )

    monkeypatch.setattr(
        builder, "_ensure_mall_item",
        lambda *_a, **_k: (_ for _ in ()).throw(deferred),
    )
    advanced_rungs = []
    monkeypatch.setattr(
        builder, "_advance_parked_chemical_rung",
        lambda _c, _b, _s, _f, target, rung, *_a: advanced_rungs.append((target, rung)) or False,
    )
    monkeypatch.setattr(builder, "_production_started", lambda *_a: False)

    priorities = builder.PriorityList.__new__(builder.PriorityList)
    priorities.items = {}
    parked = []
    monkeypatch.setattr(
        priorities, "defer",
        lambda item, tick, reason, *, retry_ticks=None: parked.append(
            (item, tick, reason, retry_ticks or 0),
        ),
    )
    monkeypatch.setattr(
        priorities, "describe", lambda task, tick: "PRIORITY: medium-electric-pole",
    )
    messages = []
    task = SimpleNamespace(item="medium-electric-pole", target=8)

    builder._serve_mall_task(
        object(), object(), "nauvis", "player", task, 2000, {},
        priorities, (0.0, 0.0), messages.append,
    )

    assert advanced_rungs == [("medium-electric-pole", "steel-plate")]
    assert parked == [("medium-electric-pole", 2000, str(deferred), 3600)]
    assert any("parked until steel-plate establishes" in message for message in messages)


def test_serve_mall_task_parks_medium_pole_even_if_seed_output_cached(monkeypatch):
    """Seed provider output cache must not cause immediate next-pass spin
    while steel production has not demonstrably started."""
    monkeypatch.setattr(builder, "_MATERIAL_RESERVATION_LEDGER", None)
    deferred = builder.ProductionPrerequisiteDeferred(
        "medium-electric-pole waits for the compact steel seed to establish",
        code="steel_power_cycle_break",
        state="producing",
        details={"target": "medium-electric-pole", "steel_target": 16, "rung": "steel-plate"},
    )

    monkeypatch.setattr(
        builder, "_ensure_mall_item",
        lambda *_a, **_k: (_ for _ in ()).throw(deferred),
    )
    advanced_rungs = []
    monkeypatch.setattr(
        builder, "_advance_parked_chemical_rung",
        lambda _c, _b, _s, _f, target, rung, *_a: advanced_rungs.append((target, rung)) or True,
    )
    monkeypatch.setattr(builder, "_production_started", lambda *_a: False)

    priorities = builder.PriorityList.__new__(builder.PriorityList)
    priorities.items = {}
    parked = []
    monkeypatch.setattr(
        priorities, "defer",
        lambda item, tick, reason, *, retry_ticks=None: parked.append(
            (item, tick, reason, retry_ticks or 0),
        ),
    )
    monkeypatch.setattr(
        priorities, "describe", lambda task, tick: "PRIORITY: medium-electric-pole",
    )
    messages = []
    task = SimpleNamespace(item="medium-electric-pole", target=8)

    builder._serve_mall_task(
        object(), object(), "nauvis", "player", task, 2000, {},
        priorities, (0.0, 0.0), messages.append,
    )

    assert advanced_rungs == [("medium-electric-pole", "steel-plate")]
    assert parked == [("medium-electric-pole", 2000, str(deferred), 3600)]
    assert any("parked until steel-plate establishes" in message for message in messages)


def test_serve_mall_task_serves_medium_pole_when_steel_already_flowing(monkeypatch):
    """When steel-plate is already flowing, chemical handoff is stale and
    medium-electric-pole falls through to normal serving."""
    monkeypatch.setattr(builder, "_MATERIAL_RESERVATION_LEDGER", None)
    deferred = builder.ProductionPrerequisiteDeferred(
        "medium-electric-pole waits for the compact steel seed to establish",
        code="steel_power_cycle_break",
        state="producing",
        details={"target": "medium-electric-pole", "steel_target": 16},
    )

    monkeypatch.setattr(
        builder, "_ensure_mall_item",
        lambda *_a, **_k: (_ for _ in ()).throw(deferred),
    )
    monkeypatch.setattr(
        builder, "_advance_parked_chemical_rung",
        lambda *_a, **_k: pytest.fail("Should not advance when already flowing"),
    )
    monkeypatch.setattr(
        builder, "_production_started",
        lambda _c, _s, _f, item: item == "steel-plate",
    )
    monkeypatch.setattr(builder, "_transferable_or_available_stock", lambda *_a: {})
    monkeypatch.setattr(builder, "_drain_aware_pop_due", lambda *_a, **_k: False)

    priorities = builder.PriorityList.__new__(builder.PriorityList)
    priorities.items = {}
    monkeypatch.setattr(
        priorities, "defer",
        lambda *_a, **_k: pytest.fail("Should not defer when steel is flowing"),
    )
    monkeypatch.setattr(
        priorities, "describe", lambda task, tick: "PRIORITY: medium-electric-pole",
    )
    messages = []
    task = SimpleNamespace(item="medium-electric-pole", target=8)

    builder._serve_mall_task(
        object(), object(), "nauvis", "player", task, 2000, {},
        priorities, (0.0, 0.0), messages.append,
    )

    assert any(
        "CHEMICAL HANDOFF STALE: medium-electric-pole rung steel-plate already produces"
        in m for m in messages
    )

