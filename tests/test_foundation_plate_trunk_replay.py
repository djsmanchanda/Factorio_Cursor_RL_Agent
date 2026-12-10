# Path: tests/test_foundation_plate_trunk_replay.py | Purpose: Replay an undersized C6 refinery and its stable paid plate branches offline.
import json
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as builder
from orchestrator import foundation_capacity as capacity
from orchestrator import foundation_plate_trunks as trunks
from orchestrator import live_base, science_feedstocks
from orchestrator.bootstrap_district import BootstrapDistrictLedger, REQUIRED_RESERVATION_ROLES
from orchestrator.checkpoint_milestones import FactorySnapshot, _foundation_ready
from orchestrator.operation_session import boundary_facts
from orchestrator.stage_transport import shared_consumer_placements
from orchestrator.work_state import WorkStateSignal
from planners.plan_validation import actions, validate_build_plan
from planners.smelter_block import (
    generate_managed_refinery_extension_plan, generate_managed_refinery_plan, refinery_interfaces,
    split_managed_refinery_extension_plan,
)
from training.laya_ops_runner import compile_options


DIRECTIONS = {"north": 0, "east": 4, "south": 8, "west": 12}
SURFACE, FORCE, EPISODE = "nauvis", "player", "phase-c-c6"


@pytest.fixture
def world(tmp_path, monkeypatch):
    placed, sent = {}, []
    client = SimpleNamespace(command=lambda _: pytest.fail("mock the native query boundary"))
    root = tmp_path / "script-output"
    ledger = BootstrapDistrictLedger(root, episode_id=EPISODE, surface=SURFACE, force=FORCE,
                                     bootstrap_profile="reduced-v1")
    bridge = SimpleNamespace(episode_id=EPISODE, script_output=root, bootstrap_districts=ledger)

    def sync(plan):
        for a in actions(plan):
            point = trunks._position(a)
            if a["action_type"] == "remove_entity":
                placed.pop(point, None)
            else:
                placed[point] = a

    def signatures(_client, _surface, _force, points):
        result = {}
        for point in points:
            a = placed.get(point, {})
            result[point] = {"name": a.get("entity", "NONE"), "direction": DIRECTIONS.get(a.get("direction")),
                             "output_priority": a.get("output_priority"), "input_priority": a.get("input_priority")}
        return result

    def states(_client, _surface, _force, keys):
        return {key: "installed" if placed.get(key[1], {}).get("entity") == key[0] else "unplaced" for key in keys}

    def submit(_client, _bridge, _surface, plan, owner, _emit, **kwargs):
        validate_build_plan(plan)
        sent.append((owner, plan))
        sync(plan)
        return {"success": True}

    monkeypatch.setattr(live_base, "entity_signatures_at", signatures)
    monkeypatch.setattr(live_base, "construction_entity_states", states)
    monkeypatch.setattr(live_base, "logistic_request_total", lambda *_: 60)
    monkeypatch.setattr(live_base, "cutover_service_poles", lambda *_: set())
    monkeypatch.setattr(capacity, "connected_ore", lambda _c, _s, _f, req: {item: (24, 12.0) for item in req})
    monkeypatch.setattr(trunks, "_verify_flow", lambda _c, _s, _f, _i, edges: all(
        p in placed for edge in edges for p in edge))
    monkeypatch.setattr(trunks, "_submit", submit)
    monkeypatch.setattr(science_feedstocks, "_placeable", lambda *_: True)

    def foundation(item, origin, *, owned, variant="basic", mirror=False):
        geometry = {"origin_x": origin[0], "origin_y": origin[1], "variant": variant, "vertical_mirror": mirror}
        plan = generate_managed_refinery_plan(item, 6, **geometry)
        sync(plan)
        furnace_positions = tuple(trunks._position(a) for a in actions(plan) if a["entity"] == "electric-furnace")
        interface = refinery_interfaces(6, **geometry)
        if owned:
            ore = "iron-ore" if item == "iron-plate" else "copper-ore"
            ledger.record_pioneer(item, ore, [{"action_type": "place_ghost", "entity": "electric-mining-drill",
                                              "position": {"x": -10, "y": -10}}])
            ledger.provision(item, reservations={role: frozenset({(-i, 0)}) for i, role in
                                                  enumerate(REQUIRED_RESERVATION_ROLES)},
                             replacement_origin=origin, replacement_provider=interface.provider,
                             replacement_furnaces=6, replacement_actions=list(actions(plan)))
            ledger.mark_replacement_submitted(item)
            ledger.mark_validating(item, measured_output_count=12)
        return furnace_positions, interface.provider

    return SimpleNamespace(client=client, bridge=bridge, ledger=ledger, placed=placed, sent=sent,
                           sync=sync, submit=submit, foundation=foundation)


def _ensure(world, item, consumer, rate, *, shared):
    for _ in range(5):
        try:
            return science_feedstocks.ensure_science_feedstock(
                world.client, world.bridge, SURFACE, FORCE, item, (0, 0), lambda _: None,
                source_key=consumer, demand_rate=rate, shared=shared,
            )
        except WorkStateSignal as error:
            if error.code != "science_source_construction":
                raise
    pytest.fail("funded trunk construction never reconciled")


@pytest.mark.parametrize("standing,target", [(6, 12), (12, 18)])
def test_wave12_gear_tap_uses_standing_capacity_with_bound_growth(world, standing, target):
    item = "iron-plate"
    origin = (95., 8.)
    world.foundation(item, origin, owned=True)
    if standing != 6:
        delta = generate_managed_refinery_extension_plan(
            item, 6, standing, origin_x=origin[0], origin_y=origin[1], current_variant="basic",
        )
        world.sync(delta)
        plan = generate_managed_refinery_plan(item, standing, origin_x=origin[0], origin_y=origin[1], variant="basic")
        provider = refinery_interfaces(standing, origin_x=origin[0], origin_y=origin[1], variant="basic").provider
        world.ledger.update_replacement(item, replacement_provider=provider, replacement_furnaces=standing,
                                        replacement_actions=tuple(actions(plan)))
    world.ledger.bind_ordinary_refinery_growth(item, target)

    gear = _ensure(world, item, "iron-gear-wheel", 2, shared=False)
    assert world.ledger.load(item).refinery_growth_target == target
    assert science_feedstocks.science_feedstock_endpoint(
        world.client, world.bridge, SURFACE, FORCE, item, source_key="iron-gear-wheel",
    ) == gear
    with pytest.raises(WorkStateSignal) as refused:
        _ensure(world, item, "electronic-circuit", 5, shared=False)
    assert refused.value.code == "needs_extend"
    details = refused.value.details
    assert details["standing_rate"] == standing * .625
    assert details["reserved_rate"] == 2
    assert details["baseline_rate"] == 1
    assert details["required_rate"] == 5
    assert details["shortfall_rate"] == 8 - standing * .625


def test_wave12_trunk_does_not_restore_belt_retired_by_acknowledged_cutover(world):
    item = "iron-plate"
    geometry = {"origin_x": 95., "origin_y": 8., "variant": "basic"}
    world.foundation(item, (95., 8.), owned=True)
    old_plan = generate_managed_refinery_plan(item, 12, **geometry)
    world.sync(generate_managed_refinery_extension_plan(item, 6, 12, origin_x=95., origin_y=8., current_variant="basic"))
    world.ledger.update_replacement(item, replacement_provider=refinery_interfaces(12, **geometry).provider,
                                    replacement_furnaces=12, replacement_actions=tuple(actions(old_plan)))
    outlet = _ensure(world, item, "iron-gear-wheel", 2, shared=False)
    state = capacity.committed_refinery(world.ledger.load(item))
    delta = generate_managed_refinery_extension_plan(item, 12, 18, origin_x=95., origin_y=8., current_variant="basic")
    _, delta = trunks.amend_refinery_delta(world.bridge, SURFACE, FORCE, state, 18, delta)
    delta.update(surface=SURFACE, force=FORCE)
    growth, cutover = split_managed_refinery_extension_plan(delta, item)
    world.ledger.bind_ordinary_refinery_growth(item, 18)
    world.sync(growth)
    world.sync(cutover)
    assert (132.5, 20.5) not in world.placed
    assert world.placed[(132.5, 20.)]["entity"] == "splitter"
    receipts = [{"plan": cutover, "report": {"ok": True, "tick": 750311, "failed_placements": 0, "recipe_failures": 0}}]
    world.bridge.operation_invocations = SimpleNamespace(returned_plans=lambda **_: receipts)
    before = len(world.sent)
    with pytest.raises(WorkStateSignal) as refused:
        _ensure(world, item, "iron-gear-wheel", 2, shared=False)
    assert refused.value.code == "needs_extend"
    assert refused.value.details["reason"] == "refinery_cutover_pending"
    assert len(world.sent) == before
    new_plan = generate_managed_refinery_plan(item, 18, **geometry)
    world.ledger.update_replacement(item, replacement_provider=refinery_interfaces(18, **geometry).provider,
                                    replacement_furnaces=18, replacement_actions=tuple(actions(new_plan)))
    assert _ensure(world, item, "iron-gear-wheel", 2, shared=False) == outlet
    assert len(world.sent) == before


@pytest.mark.parametrize("item,shared,variant,mirror", [
    ("iron-plate", False, "basic", False),
    ("copper-plate", True, "standard", True),
])
def test_c6_native_layout_adoption_reserves_named_ports_and_returns_typed_shortage(
        world, monkeypatch, item, shared, variant, mirror):
    positions, _ = world.foundation(item, (10, 15), owned=False, variant=variant, mirror=mirror)
    monkeypatch.setattr(live_base, "find_line", lambda *_: SimpleNamespace(machine_positions=positions))
    monkeypatch.setattr(science_feedstocks, "_choose_manifest", lambda *_a, **_k: pytest.fail("duplicate smelter"))
    assert science_feedstocks.science_feedstock_endpoint(world.client, world.bridge, SURFACE, FORCE, item,
                                                        source_key="z-first") is None
    assert not world.sent
    first = _ensure(world, item, "z-first", 0.5, shared=shared)
    assert sum(a["entity"].endswith("splitter") for _, plan in world.sent for a in actions(plan)) == 1
    second = _ensure(world, item, "a-second", 0.75, shared=shared)
    assert first != second
    count = len(world.sent)
    assert _ensure(world, item, "z-first", 0.5, shared=shared) == first
    assert science_feedstocks.science_feedstock_endpoint(world.client, world.bridge, SURFACE, FORCE, item,
                                                        source_key="a-second") == second
    assert len(world.sent) == count
    with pytest.raises(WorkStateSignal) as caught:
        _ensure(world, item, "third", 2, shared=shared)
    error = caught.value
    assert error.code == "needs_extend"
    assert error.details["mall_per_second"] == 1
    assert error.details["reserved_per_second"] == 1.25
    assert boundary_facts({"code": error.code, "details": error.details}, ())["required_operation"] == {
        "family": "extend", "params": {"recipe": item},
    }
    assert len(world.sent) == count
    assert all(a["entity"] not in {"electric-mining-drill", "electric-furnace"}
               for _, plan in world.sent for a in actions(plan))
    state = trunks._discover_imported(world.client, SURFACE, FORCE, item)
    growth = generate_managed_refinery_extension_plan(
        item, 6, 12, origin_x=state.origin[0], origin_y=state.origin[1],
        current_variant=variant, vertical_mirror=mirror,
    )
    recovered, delta = trunks.amend_refinery_delta(world.bridge, SURFACE, FORCE, state, 12, growth)
    builder.assert_refinery_removals_owned(world.client, SURFACE, FORCE, recovered, delta)
    from orchestrator.checkpoint_restart_state import _read_sidecars, sidecar_registry

    files = sidecar_registry(world.bridge.script_output, EPISODE)
    assert _read_sidecars({"foundation_plate_trunks": files["foundation_plate_trunks"]}, EPISODE)["foundation_plate_trunks"]


@pytest.mark.parametrize("upgraded_outlet", [False, True])
def test_smelter_only_reconciles_each_tier_and_never_dispatches_a_mine(world, monkeypatch, upgraded_outlet):
    item = "iron-plate"
    _, initial_provider = world.foundation(item, (0, 0), owned=True)
    if upgraded_outlet:
        tail = (initial_provider[0], initial_provider[1] - 2)
        world.placed[tail] = {**world.placed[tail], "entity": "fast-transport-belt"}
    outlet = _ensure(world, item, "circuits", 0.5, shared=False)
    monkeypatch.setattr(builder, "_BOOTSTRAP_DISTRICT_LEDGER", world.ledger)
    monkeypatch.setattr(builder, "_post_plastic_extraction_growth", lambda *_: False)
    monkeypatch.setattr(builder, "_essential_belt_type", lambda *_: "transport-belt")
    monkeypatch.setattr(live_base, "direct_plate_starter", lambda *_: None)
    monkeypatch.setattr(builder, "plan_local_extraction", lambda *_a, **_k: pytest.fail("mine planning ran"))
    site_blocked = False

    def verify_site(*_args, **_kwargs):
        if site_blocked:
            raise builder.StuckError("a foreign building occupies the next tier",
                                     code="managed_extension_infrastructure_conflict")

    monkeypatch.setattr(builder, "_plate_expansion_foundation", verify_site)
    monkeypatch.setattr(builder, "_prepare_replacement_services", lambda *_: None)
    monkeypatch.setattr(builder, "assert_affordable", lambda *_a, **_k: None)
    monkeypatch.setattr(builder, "_bring_modular_refinery_up", lambda *_a, **_k: None)
    wait_growth = True
    stages = []
    pending_cutover = set()
    native_states = live_base.construction_entity_states

    def construction_states(*args):
        return {key: "pending" if key in pending_cutover else value for key, value in native_states(*args).items()}

    monkeypatch.setattr(live_base, "construction_entity_states", construction_states)

    def submit(*args, **kwargs):
        owner = args[4]
        if owner.startswith("prepare_"):
            district = world.ledger.load(item)
            stages.append("grow")
            assert world.placed[district.replacement_provider]["entity"] == "passive-provider-chest"
        if owner.startswith("cutover_"):
            assert not wait_growth
            stages.append("cutover")
            if len(stages) == 2:
                additions = next(p["actions"] for p in args[3]["phases"] if p["name"].startswith("finish_"))
                a = additions[0]
                pending_cutover.add((a["entity"], trunks._position(a)))
        return world.submit(*args, **kwargs)

    monkeypatch.setattr(builder, "_submit", submit)
    monkeypatch.setattr(builder, "_wait_for_ghosts", lambda *_: 1 if wait_growth else 0)
    for previous, tier in ((6, 12), (12, 18), (18, 24)):
        wait_growth = True
        old = world.ledger.load(item)
        with pytest.raises(WorkStateSignal) as waiting:
            builder.build_mining_stage(world.client, world.bridge, SURFACE, FORCE, item, (0, 0),
                                       lambda _: None, expand=True)
        assert waiting.value.code == "refinery_growth_construction_wait"
        reloaded = world.ledger.load(item)
        assert reloaded.refinery_growth_target == tier
        assert reloaded.replacement_furnaces == previous and reloaded.replacement_provider == old.replacement_provider
        assert world.placed[old.replacement_provider]["entity"] == "passive-provider-chest"
        if previous == 6:
            site_blocked = True
            with pytest.raises(WorkStateSignal) as blocked:
                builder.build_mining_stage(world.client, world.bridge, SURFACE, FORCE, item, (0, 0),
                                           lambda _: None, expand=True)
            assert blocked.value.code == "managed_extension_infrastructure_conflict"
            assert world.ledger.load(item).refinery_growth_target == tier
            site_blocked = False
        wait_growth = False
        if previous == 6:
            with pytest.raises(WorkStateSignal, match="cutover awaits"):
                builder.build_mining_stage(world.client, world.bridge, SURFACE, FORCE, item, (0, 0),
                                           lambda _: None, expand=True)
            assert world.ledger.load(item).refinery_growth_target == tier
            pending_cutover.clear()
        new_provider = builder.build_mining_stage(world.client, world.bridge, SURFACE, FORCE, item, (0, 0),
                                                   lambda _: None, expand=True)
        reloaded = world.ledger.load(item)
        assert reloaded.refinery_growth_target is None and reloaded.replacement_furnaces == tier
        assert old.replacement_provider != new_provider
        assert world.placed[new_provider]["entity"] == "passive-provider-chest"
        assert _ensure(world, item, "circuits", 0.5, shared=False) == outlet
    assert initial_provider not in world.placed
    assert stages == ["grow", "cutover"] * 3
    assert all(a["entity"] != "electric-mining-drill" for _, plan in world.sent for a in actions(plan))


def test_wave12_cutover_keeps_the_service_pole_after_retry(world, monkeypatch):
    item = "iron-plate"
    old_pole = (107.5, 23.5)
    world.foundation(item, (95., 8.), owned=True)
    world.ledger.bind_ordinary_refinery_growth(item, 12)
    old_state = capacity.committed_refinery(world.ledger.load(item))
    monkeypatch.setattr(builder, "_BOOTSTRAP_DISTRICT_LEDGER", world.ledger)
    monkeypatch.setattr(builder, "_plate_expansion_foundation", lambda *a, **kw: None)
    monkeypatch.setattr(builder, "_prepare_replacement_services", lambda *_: None)
    monkeypatch.setattr(builder, "assert_affordable", lambda *a, **kw: None)
    monkeypatch.setattr(builder, "_bring_modular_refinery_up", lambda *a, **kw: None)
    monkeypatch.setattr(builder, "_wait_for_ghosts", lambda *_: 0)
    monkeypatch.setattr(live_base, "cutover_service_poles", lambda *_: {old_pole})
    receipts = []
    world.bridge.operation_invocations = SimpleNamespace(returned_plans=lambda **_: receipts)

    def submit(*args, **kwargs):
        world.submit(*args, **kwargs)
        plan, name = args[3:5]
        if name == "cutover_iron-plate_refinery_output":
            assert not any(trunks._position(a) == old_pole for a in actions(plan))
            receipts.append({"plan": plan, "report": {
                "ok": True, "tick": 748705, "failed_placements": 0, "recipe_failures": 0,
            }})

    monkeypatch.setattr(builder, "_submit", submit)
    installed = builder._refinery_cutover_installed
    monkeypatch.setattr(builder, "_refinery_cutover_installed", lambda *_: False)
    args = (world.client, world.bridge, SURFACE, FORCE, item, old_state, 12, old_state.interfaces.ore_inputs[0], lambda _: None)
    with pytest.raises(WorkStateSignal, match="cutover awaits"):
        builder._extend_plate_smelter(*args)
    assert world.placed[old_pole]["entity"] == "medium-electric-pole"
    assert world.ledger.load(item).replacement_furnaces == 6
    monkeypatch.setattr(builder, "_refinery_cutover_installed", installed)
    assert builder._extend_plate_smelter(*args) == (122.5, 22.5)
    committed = capacity.committed_refinery(world.ledger.load(item))
    assert committed.furnace_count == 12
    assert [trunks._position(a) for a in builder.owned_extra_poles(committed)] == [old_pole]
    assert len(receipts) == 1


def test_capacity_stays_on_satisfied_laya_board_and_rejects_undersized_c2():
    fact = capacity.capacity_fact("iron-plate", 24, 12.0, 6)
    outputs = {"iron-plate": {"source_tick": 600, "full_output_furnaces": 0, "capacity": fact}}
    menu = compile_options({"needs": [{"item": "iron-plate", "condition": "satisfied"}]},
                           [], tick=600, refinery_outputs=outputs)
    extend = next(o for o in menu["options"] if o["family"] == "extend")
    assert extend["features"]["smelter_only"] and extend["features"]["refinery_growth_target"] == 12
    foundation = {"machine_count": 6, "healthy": True, "producing": True, "output_count": 42}
    assert _foundation_ready(FactorySnapshot.from_mapping({"foundations": {"iron": foundation}}), "iron")
    foundation["smelter_growth_target"] = 12
    assert not _foundation_ready(FactorySnapshot.from_mapping({"foundations": {"iron": foundation}}), "iron")


def test_native_capacity_counts_only_live_drills_connected_to_the_owned_ore_belt(monkeypatch):
    LuaRuntime = pytest.importorskip("lupa").LuaRuntime

    lua = LuaRuntime()
    lua.execute("""
local force={mining_drill_productivity_bonus=0.5}
local function belt(unit, kind)
    return {type=kind or 'transport-belt', unit_number=unit, valid=true, force=force,
            to_be_deconstructed=function() return false end, belt_neighbours={inputs={}}}
end
local input, down, up, collector, foreign=belt(1),belt(2,'underground-belt'),
                                         belt(3,'underground-belt'),belt(4),belt(5)
input.belt_neighbours.inputs={down}
down.belt_to_ground_type='output'
down.underground_belt_neighbour=up
up.belt_to_ground_type='input'
up.belt_neighbours.inputs={collector}
local function drill(x, status, item)
    return {active=true, status=status, drop_position={x,1}, prototype={mining_speed=0.5},
            mining_target={name=item, prototype={mineable_properties={mining_time=1}}},
            to_be_deconstructed=function() return false end}
end
local drills={drill(1,1,'iron-ore'), drill(2,2,'iron-ore'), drill(3,3,'iron-ore'),
              drill(4,1,'iron-ore'), drill(5,1,'copper-ore')}
local surface={find_entities_filtered=function(q)
    if q.name=='electric-furnace' then return {{to_be_deconstructed=function() return false end}} end
    if q.type=='mining-drill' then return drills end
    if q.position[2]==0 then return {input} end
    return {q.position[1]==4 and foreign or collector}
end}
game={surfaces={nauvis=surface},forces={player=force}}
defines={entity_status={working=1,waiting_for_space_in_destination=2,no_power=3}}
helpers={}
rcon={}
""")
    lua.globals().helpers.json_to_table = lambda raw: lua.table_from(json.loads(raw), recursive=True)
    lua.globals().helpers.table_to_json = lambda rows: json.dumps(
        {k: dict(v.items()) for k, v in rows.items()})
    replies = []
    lua.globals().rcon.print = replies.append

    def query(_client, chunk):
        lua.execute(chunk)
        return replies.pop()

    monkeypatch.setattr(live_base, "run_silent_command", query)
    observed = capacity.connected_ore(None, SURFACE, FORCE, {
        "iron-plate": {"ore": "iron-ore", "inputs": [(0, 0)], "furnaces": [(1, 0)], "machine": "electric-furnace"},
    })
    assert observed == {"iron-plate": (2, 1.5)}


def test_checkpoint_foundation_growth_is_optional_in_old_bundles():
    from orchestrator.checkpoint_restart_state import _decode_typed, _snapshot_record

    snapshot = FactorySnapshot.from_mapping({"foundations": {"iron": {"machine_count": 6}}})
    old = json.loads(json.dumps(_snapshot_record(snapshot)))
    assert "smelter_growth_target" not in old["foundations"]["iron"]
    assert _decode_typed(old, FactorySnapshot) == snapshot
    snapshot = FactorySnapshot.from_mapping({"foundations": {"iron": {
        "machine_count": 6, "smelter_growth_target": 12}}})
    current = json.loads(json.dumps(_snapshot_record(snapshot)))
    assert _decode_typed(current, FactorySnapshot) == snapshot


def test_existing_unserved_smelter_defers_without_duplicating_mining(monkeypatch) -> None:
    existing = live_base.LineState(
        recipe="iron-plate", machine_count=2, working_count=0,
        output_position=(89.5, 85.5),
        machine_positions=((86.5, 85.5), (89.5, 85.5)),
    )
    monkeypatch.setattr(live_base, "find_line", lambda *_a: existing)
    monkeypatch.setattr(live_base, "nearest_container", lambda *_a, **_k: None)
    monkeypatch.setattr(live_base, "nearest_pole_on_other_network", lambda *_a: None)
    monkeypatch.setattr(live_base, "entity_statuses", lambda *_a: {})
    monkeypatch.setattr(live_base, "available_items", lambda *_a, **_k: {})
    monkeypatch.setattr(builder, "bring_stage_up", lambda *_a, **_k: None)
    monkeypatch.setattr(
        builder, "build_mining_stage",
        lambda *_a, **_k: pytest.fail("pending smelter must not duplicate mining"),
    )

    with pytest.raises(builder.ProductionPrerequisiteDeferred) as deferred:
        builder.ensure_produced(
            object(), object(), SURFACE, FORCE, "iron-plate", (0.0, 0.0), lambda _: None,
        )
    assert deferred.value.state == "supply_wait"


def test_capacity_does_not_bind_a_tier_that_cannot_raise_belt_capped_output():
    # Wave 27 decision 222: 24 drills feed 15.6 ore/s into 24 furnaces on one 15/s belt.
    capped = capacity.capacity_fact("iron-plate", 24, 15.6, 24, belt_rate=15)
    assert capped["ore_exceeds_smelting"] and capped["output_belt_saturated"]
    assert capped["plate_per_second"] == 15 and capped["smelter_only_target"] is None
    assert capacity.capacity_fact("iron-plate", 24, 15.6, 18, belt_rate=15)["smelter_only_target"] == 24
    assert capacity.capacity_fact("iron-plate", 24, 20.0, 24, belt_rate=30)["smelter_only_target"] == 30


def test_w27_belt_capped_iron_refinery_defers_instead_of_widening_through_paid_branch(world, monkeypatch):
    item, origin = "iron-plate", (95., 8.)
    geometry = {"origin_x": origin[0], "origin_y": origin[1], "variant": "basic"}
    world.foundation(item, origin, owned=True)
    for previous, tier in ((6, 12), (12, 18), (18, 24)):
        world.sync(generate_managed_refinery_extension_plan(item, previous, tier, origin_x=origin[0],
                                                            origin_y=origin[1], current_variant="basic"))
    world.ledger.update_replacement(item, replacement_provider=refinery_interfaces(24, **geometry).provider,
                                    replacement_furnaces=24,
                                    replacement_actions=tuple(actions(generate_managed_refinery_plan(item, 24, **geometry))))
    # The frozen row: opened at tier 6, its first paid branch feeds gears at splitter (149.5, 21.0).
    row = {"origin": list(origin), "variant": "basic", "vertical_mirror": False, "source_tier": 6,
           "belt_type": "transport-belt", "priority_trunk": [148.5, 20.5, "east"],
           "consumer_ports": {"iron-gear-wheel": {
               "destination": None, "output_priority": "left", "port": [150.5, 21.5, "south"], "rate": 6.0,
               "splitter_position": [149.5, 21.0], "trunk_continuation": [151.5, 20.5, "east"]}}}
    path = trunks._path(world.bridge, SURFACE, FORCE)
    path.parent.mkdir(parents=True, exist_ok=True)
    trunks._save(path, EPISODE, SURFACE, FORCE, {item: row})
    world.sync({"phases": [{"name": "w27", "actions": shared_consumer_placements(row, row["consumer_ports"]["iron-gear-wheel"])}]})
    monkeypatch.setattr(capacity, "connected_ore", lambda _c, _s, _f, req: {i: (24, 15.6) for i in req})
    monkeypatch.setattr(builder, "_BOOTSTRAP_DISTRICT_LEDGER", world.ledger)
    monkeypatch.setattr(builder, "_post_plastic_extraction_growth", lambda *_: False)
    monkeypatch.setattr(builder, "_essential_belt_type", lambda *_: "transport-belt")
    monkeypatch.setattr(live_base, "direct_plate_starter", lambda *_: None)
    monkeypatch.setattr(builder, "plan_local_extraction", lambda *_a, **_k: pytest.fail("mine planning ran"))
    before = len(world.sent)
    with pytest.raises(WorkStateSignal) as deferred:
        builder.build_mining_stage(world.client, world.bridge, SURFACE, FORCE, item, (0, 0),
                                   lambda _: None, expand=True)
    assert deferred.value.code == "refinery_capacity_limit"
    assert deferred.value.details["output_belt_saturated"] is True
    assert world.ledger.load(item).refinery_growth_target is None
    assert len(world.sent) == before
    assert world.placed[(149.5, 21.0)]["entity"] == "splitter"

    state = capacity.committed_refinery(world.ledger.load(item))
    outlet, _ = capacity.output_belts(world.client, SURFACE, FORCE, state)
    world.placed[outlet] = {**world.placed[outlet], "entity": "fast-transport-belt"}
    upgraded = capacity.capacity_observations(world.client, SURFACE, FORCE, {item: state})[item]
    assert upgraded["output_belt_saturated"] is None
    assert upgraded["smelter_only_target"] == 30
