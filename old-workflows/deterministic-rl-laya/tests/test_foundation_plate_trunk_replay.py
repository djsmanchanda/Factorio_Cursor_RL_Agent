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


def test_wave21_trunk_allocated_after_growth_defers_to_its_end_splitter(world):
    # C6-sequential_packs-s99607: growth placed before the iron row existed, so
    # its End splitter (120.5, 20.0) stood on the tier-6 spine belt (120.5, 20.5).
    item = "iron-plate"
    geometry = {"origin_x": 95., "origin_y": 8., "variant": "basic"}
    world.foundation(item, (95., 8.), owned=True)
    state = capacity.committed_refinery(world.ledger.load(item))
    delta = generate_managed_refinery_extension_plan(item, 6, 12, origin_x=95., origin_y=8., current_variant="basic")
    _, delta = trunks.amend_refinery_delta(world.bridge, SURFACE, FORCE, state, 12, delta)
    delta.update(surface=SURFACE, force=FORCE)
    growth, cutover = split_managed_refinery_extension_plan(delta, item)
    world.ledger.bind_ordinary_refinery_growth(item, 12)
    world.sync(growth)
    assert world.placed[(120.5, 20.)]["entity"] == "splitter"
    before = len(world.sent)
    with pytest.raises(WorkStateSignal) as refused:
        _ensure(world, item, "iron-gear-wheel", 2, shared=False)
    assert refused.value.code == "needs_extend"
    assert refused.value.details["reason"] == "refinery_growth_owns_spine"
    assert refused.value.details["target_furnaces"] == 12
    assert refused.value.details["occupants"] == [
        {"entity": "splitter", "position": [120.5, 20.], "planned_direction": "east"}]
    assert len(world.sent) == before
    world.sync(cutover)
    plan = generate_managed_refinery_plan(item, 12, **geometry)
    world.ledger.update_replacement(item, replacement_provider=refinery_interfaces(12, **geometry).provider,
                                    replacement_furnaces=12, replacement_actions=tuple(actions(plan)))
    assert _ensure(world, item, "iron-gear-wheel", 2, shared=False)
    assert world.placed[(120.5, 20.)]["entity"] == "splitter"
    assert all(trunks._position(a) != (120.5, 20.5) for _, sent in world.sent[before:] for a in actions(sent))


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


@pytest.fixture
def connected_provider(monkeypatch):
    monkeypatch.setattr(builder, "refinery_provider_link", lambda *_: {
        "tick": 700000, "installed": True, "unit": 1234, "previous_network": "2", "provider_network": "2",
    })


@pytest.mark.parametrize("upgraded_outlet", [False, True])
def test_smelter_only_reconciles_each_tier_and_never_dispatches_a_mine(world, monkeypatch, upgraded_outlet, connected_provider):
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
    growth_chests = set()
    native_states = live_base.construction_entity_states

    def construction_states(*args):
        # While growth waits, its new provider is an owned ghost (as in the live wave).
        pending = pending_cutover | (growth_chests if wait_growth else set())
        return {key: "pending" if key in pending else value for key, value in native_states(*args).items()}

    monkeypatch.setattr(live_base, "construction_entity_states", construction_states)
    monkeypatch.setattr(live_base, "transferable_items", lambda *_: {})

    def submit(*args, **kwargs):
        owner = args[4]
        if owner.startswith("prepare_"):
            district = world.ledger.load(item)
            stages.append("grow")
            assert world.placed[district.replacement_provider]["entity"] == "passive-provider-chest"
            growth_chests.update((a["entity"], trunks._position(a)) for a in actions(args[3])
                                 if a["entity"] == "passive-provider-chest")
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
        growth_chests.clear()
        old = world.ledger.load(item)
        with pytest.raises(WorkStateSignal) as waiting:
            builder.build_mining_stage(world.client, world.bridge, SURFACE, FORCE, item, (0, 0),
                                       lambda _: None, expand=True)
        assert waiting.value.code == "refinery_growth_construction_wait"
        assert waiting.value.details["missing_items"] == {"passive-provider-chest": 1}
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


def test_view2_copper_growth_requires_logistic_service_before_retiring_output(world, monkeypatch):
    # SPS view2 d42/d45. Both sites have construction coverage from this
    # powered port. Only the original is inside its 25-tile logistic square.
    from orchestrator import operation_facts

    item = "copper-plate"
    _, old = world.foundation(item, (82., -79.), owned=True, mirror=True)
    new = (109.5, -93.5)
    assert old == (97.5, -93.5)
    world.ledger.bind_ordinary_refinery_growth(item, 12)
    state = capacity.committed_refinery(world.ledger.load(item))
    monkeypatch.setattr(builder, "_BOOTSTRAP_DISTRICT_LEDGER", world.ledger)
    monkeypatch.setattr(builder, "_plate_expansion_foundation", lambda *a, **kw: None)
    monkeypatch.setattr(builder, "_prepare_replacement_services", lambda *_: None)
    monkeypatch.setattr(builder, "assert_affordable", lambda *a, **kw: None)
    monkeypatch.setattr(builder, "_bring_modular_refinery_up", lambda *a, **kw: None)
    monkeypatch.setattr(builder, "_wait_for_ghosts", lambda *_: 0)
    monkeypatch.setattr(builder, "_submit", world.submit)
    ports = {(80, -86): "2", (107, -58): "2"}

    def network(point):
        return next((net for (x, y), net in ports.items()
                     if max(abs(x - point[0]), abs(y - point[1])) <= 25), None)

    def survey(cmd):
        assert "name='passive-provider-chest'" in cmd and "e.logistic_network" in cmd
        assert "109.5,-93.5" in cmd and "97.5,-93.5" in cmd
        row = {"tick": 695309, "previous_network": network(old), "installed": installed, "position": new}
        if installed and world.placed.get(new, {}).get("entity") == "passive-provider-chest":
            row.update(unit=11779, logistic_coverage=network(new) is not None)
            if network(new):
                row["provider_network"] = network(new)
        return json.dumps(row)

    requested = []

    def cover(_client, _bridge, surface, force, targets, _emit, *, reserved_tiles):
        assert (surface, force, targets) == (SURFACE, FORCE, [new])
        assert (109, -94) in reserved_tiles
        requested.append(new)
        return True  # A submitted service wave alone cannot authorize removal.

    monkeypatch.setattr(builder, "ensure_logistic_coverage", cover)
    args = (world.client, world.bridge, SURFACE, FORCE, item, state, 12, state.interfaces.ore_inputs[0], lambda _: None)
    installed = False
    world.client.command = lambda _: "{}"
    with pytest.raises(WorkStateSignal, match="unreadable refinery provider"):
        builder._extend_plate_smelter(*args)
    world.client.command = survey
    with pytest.raises(WorkStateSignal, match="installed provider"):
        builder._extend_plate_smelter(*args)
    assert not requested
    installed = True
    facts = []
    with operation_facts.capture(facts.append), pytest.raises(WorkStateSignal) as wait:
        builder._extend_plate_smelter(*args)
    assert wait.value.code == "refinery_provider_coverage_wait"
    assert facts[-1]["unit"] == 11779 and "provider_network" not in facts[-1]
    assert requested == [new]
    ports[(120, -90)] = "7"
    with pytest.raises(WorkStateSignal) as split:
        builder._extend_plate_smelter(*args)
    assert split.value.details["provider_network"] == "7"
    assert world.ledger.load(item).replacement_provider == old
    assert world.placed[old]["entity"] == "passive-provider-chest"
    assert [name for name, _ in world.sent] == ["prepare_copper-plate_refinery_growth"]
    ports[(120, -90)] = "2"
    assert builder._extend_plate_smelter(*args) == new
    assert world.ledger.load(item).replacement_provider == new
    assert old not in world.placed
    assert requested == [new]
    assert [name for name, _ in world.sent].count("cutover_copper-plate_refinery_output") == 1


@pytest.mark.lua
def test_native_provider_survey_distinguishes_stock_from_logistic_service():
    item = "copper-plate"
    # Synthetic coexistence of the initial and terminal chests tests both roles.
    plan = generate_managed_refinery_plan(item, 6, origin_x=82., origin_y=-79., variant="basic", vertical_mirror=True)
    positions = tuple(trunks._position(a) for a in actions(plan) if a["entity"] == "electric-furnace")
    state = builder.infer_refinery_state(item, positions, variant="basic", vertical_mirror=True)
    old = state.interfaces.provider
    lua = pytest.importorskip("lupa.lua52").LuaRuntime()
    lua.execute("""
        local f={mining_drill_productivity_bonus=0}
        local net={network_id=2}
        local function present() return false end
        local function chest(unit,n,count)
          return {unit_number=unit,logistic_network=n,to_be_deconstructed=present,
            get_inventory=function() return {get_item_count=function(item)
              assert(item=='copper-plate');return count end} end}
        end
        local belt={unit_number=4,valid=true,force=f,to_be_deconstructed=present,belt_neighbours={inputs={}}}
        local s={find_logistic_network_by_position=function(p,force)
          assert(p[1]==97.5 and p[2]==-93.5 and force==f);return net end}
        s.find_entities_filtered=function(q)
          assert(q.force==f)
          if q.type=='mining-drill' then return {} end
          if q.name=='electric-furnace' then return {{to_be_deconstructed=present}} end
          if q.name=='passive-provider-chest' then
            assert(q.position[2]==-93.5)
            if q.position[1]==97.5 then return {chest(4525,net,4800)} end
            assert(q.position[1]==109.5);return {chest(11779,nil,618)}
          end
          return {belt}
        end
        game={surfaces={nauvis=s},forces={player=f},tick=699919}
        defines={inventory={chest=1},entity_status={}}
        helpers={};rcon={}
    """)

    def unpack(value):
        if not hasattr(value, "items"):
            return value
        if 1 in value:
            return [unpack(element) for element in value.values()]
        return {key: unpack(element) for key, element in value.items()}

    lua.globals().helpers.json_to_table = lambda raw: lua.table_from(json.loads(raw), recursive=True)
    lua.globals().helpers.table_to_json = lambda row: json.dumps(unpack(row))
    replies = []
    lua.globals().rcon.print = replies.append

    def query(command):
        lua.execute(command.removeprefix(live_base.SILENT_COMMAND_PREFIX))
        return replies.pop()

    client = SimpleNamespace(command=query)
    facts = capacity.capacity_observations(client, SURFACE, FORCE, {item: state}, growth_targets={item: 12})
    rows = facts[item]["plate_providers"]
    assert rows["committed"]["provider_network"] == "2"
    assert rows["pending"] == {"tick": 699919, "unit": 11779, "stock": 618, "installed": True,
                              "position": [109.5, -93.5], "logistic_coverage": False}
    link = builder.refinery_provider_link(client, SURFACE, FORCE, item, old, (109.5, -93.5))
    assert link == {**rows["pending"], "previous_network": "2"}


def test_wave12_cutover_keeps_the_service_pole_after_retry(world, monkeypatch, connected_provider):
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
    with monkeypatch.context() as after:
        after.setattr(builder, "refinery_provider_link", lambda *_: {
            "tick": 748710, "installed": True, "unit": 1234, "previous_network": "2", "provider_network": "3",
        })
        with pytest.raises(WorkStateSignal, match="previous outlet network"):
            builder._extend_plate_smelter(*args)
        assert world.ledger.load(item).replacement_furnaces == 6
        assert len(receipts) == 1
    assert builder._extend_plate_smelter(*args) == (122.5, 22.5)
    committed = capacity.committed_refinery(world.ledger.load(item))
    assert committed.furnace_count == 12
    assert [trunks._position(a) for a in builder.owned_extra_poles(committed)] == [old_pole]
    assert len(receipts) == 1


@pytest.mark.parametrize("ghost", ["foreign", "owned_unfunded", "owned_funded"])
def test_growth_wait_gates_on_owned_ghosts_not_sibling_area_ghosts(world, monkeypatch, ghost, connected_provider):
    # Wave 21 s99607: one ghost stayed in each growth area while the owned list was empty.
    item = "iron-plate"
    world.foundation(item, (95., 8.), owned=True)
    world.ledger.bind_ordinary_refinery_growth(item, 12)
    old_state = capacity.committed_refinery(world.ledger.load(item))
    monkeypatch.setattr(builder, "_BOOTSTRAP_DISTRICT_LEDGER", world.ledger)
    monkeypatch.setattr(builder, "_plate_expansion_foundation", lambda *a, **kw: None)
    monkeypatch.setattr(builder, "_prepare_replacement_services", lambda *_: None)
    monkeypatch.setattr(builder, "assert_affordable", lambda *a, **kw: None)
    monkeypatch.setattr(builder, "_refinery_cutover_installed", lambda *_: False)
    monkeypatch.setattr(builder, "_wait_for_ghosts", lambda *_: 1)  # one ghost inside the growth bounds
    stock = {"passive-provider-chest": 5} if ghost == "owned_funded" else {}
    monkeypatch.setattr(live_base, "transferable_items", lambda *_: stock)
    owned_ghosts, sent = set(), []
    native_states = live_base.construction_entity_states
    monkeypatch.setattr(live_base, "construction_entity_states", lambda *args: {
        key: "pending" if key in owned_ghosts else value for key, value in native_states(*args).items()})

    def submit(*args, **kwargs):
        world.submit(*args, **kwargs)
        sent.append(args[4])
        if args[4].startswith("prepare_") and ghost != "foreign":
            owned_ghosts.update((a["entity"], trunks._position(a)) for a in actions(args[3])
                                if a["entity"] == "passive-provider-chest")

    monkeypatch.setattr(builder, "_submit", submit)
    with pytest.raises(WorkStateSignal) as waiting:
        builder._extend_plate_smelter(world.client, world.bridge, SURFACE, FORCE, item, old_state, 12,
                                      old_state.interfaces.ore_inputs[0], lambda _: None)
    assert waiting.value.code == "refinery_growth_construction_wait"
    cutover = "cutover_iron-plate_refinery_output"
    if ghost == "foreign":
        # The owned packet is installed; the sibling ghost neither blocks nor is touched.
        assert "cutover awaits" in str(waiting.value) and cutover in sent
        return
    assert "growth must finish" in str(waiting.value) and cutover not in sent
    details = waiting.value.details
    assert details["owned_pending_ghosts"] == len(owned_ghosts) == 1 and details["owned_unplaced"] == 0
    if ghost == "owned_unfunded":
        assert details["missing_items"] == details["required"] == {"passive-provider-chest": 1}
        assert details["available"] == {"passive-provider-chest": 0}
    else:
        assert "missing_items" not in details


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
collector.get_max_transport_line_index=function() return 0 end
local function drill(x, status, item)
    return {active=true, status=status, drop_position={x,1}, prototype={mining_speed=0.5},
            mining_target={name=item, prototype={mineable_properties={mining_time=1}}},
            to_be_deconstructed=function() return false end}
end
local drills={drill(1,1,'iron-ore'), drill(2,2,'iron-ore'), drill(3,3,'iron-ore'),
              drill(4,1,'iron-ore'), drill(5,1,'copper-ore'), drill(6,4,'iron-ore')}
for i,d in ipairs(drills) do d.unit_number=i end
drills[1].mining_target.amount=1146
drills[6].mining_target=nil
local surface={find_entities_filtered=function(q)
    if q.name=='electric-furnace' then return {{to_be_deconstructed=function() return false end}} end
    if q.type=='mining-drill' then return drills end
    if q.position[2]==0 then return {input} end
    return {q.position[1]==4 and foreign or collector}
end}
game={surfaces={nauvis=surface},forces={player=force}}
defines={entity_status={working=1,waiting_for_space_in_destination=2,no_power=3,no_minable_resources=4}}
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
    from tests.test_mall_inputs import plain
    lua.globals().helpers.table_to_json = lambda rows: json.dumps(plain(rows))
    count, rate, telemetry = capacity.connected_ore(None, SURFACE, FORCE, {
        "iron-plate": {"ore": "iron-ore", "inputs": [(0, 0)], "furnaces": [(1, 0)],
                       "machine": "electric-furnace", "observe_outlets": True},
    })["iron-plate"]
    outlet = telemetry["outlets"]["4"]
    assert (count, rate, outlet["drills"], outlet["available_drills"]) == (2, 1.5, 4, 2)
    samples = {d["unit"]: d for d in outlet["drill_samples"]}
    assert set(samples) == {1, 2, 3, 6}
    assert samples[1]["target_amount"] == 1146
    assert samples[2]["available"] and samples[2]["status"] == "waiting_for_space_in_destination"
    assert not samples[3]["available"] and samples[3]["status"] == "no_power"
    assert samples[6] == dict(unit=6, status="no_minable_resources", target=False, available=False)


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


@pytest.mark.parametrize("item", ["iron-plate", "copper-plate"])
def test_unfinished_foundation_blocks_a_new_tier_before_mine_or_smelter_dispatch(world, monkeypatch, item):
    world.foundation(item, (0, 0), owned=True)
    district = world.ledger.load(item)
    splitter = next(pos for pos, a in world.placed.items() if a["entity"] == "splitter")
    drill = {"entity": "electric-mining-drill", "position": {"x": 99.5, "y": 8.5}, "action_type": "place_ghost"}
    mine = {"operation": "foundation", "params": {"recipe": item},
            "report": {"ok": True, "failed_placements": 0, "recipe_failures": 0, "tick": 12},
            "plan": {"surface": SURFACE, "force": FORCE, "phases": [
                {"name": "direct_mine_expansion", "actions": [drill]}]}}
    journal = SimpleNamespace(episode_id=EPISODE, returned_plans=lambda **_: [mine])
    world.bridge.operation_invocations = journal
    monkeypatch.setattr(builder, "_BOOTSTRAP_DISTRICT_LEDGER", world.ledger)
    monkeypatch.setattr(builder, "_post_plastic_extraction_growth", lambda *_: False)
    monkeypatch.setattr(builder, "_essential_belt_type", lambda *_: "transport-belt")
    monkeypatch.setattr(live_base, "direct_plate_starter", lambda *_: None)
    monkeypatch.setattr(builder, "plan_local_extraction", lambda *_a, **_k: pytest.fail("duplicate mining"))
    native = live_base.construction_entity_states
    ghosts = {("splitter", splitter)}
    monkeypatch.setattr(live_base, "construction_entity_states", lambda *args: {
        key: "pending" if key in ghosts else state for key, state in native(*args).items()})

    def growth():
        with pytest.raises(WorkStateSignal) as blocked:
            builder.build_mining_stage(world.client, world.bridge, SURFACE, FORCE, item, (0, 0),
                                       lambda _: None, expand=True)
        assert blocked.value.code == "foundation_installation_wait"
        assert not world.sent and world.ledger.load(item).refinery_growth_target is None
        return blocked.value.details

    assert growth()["pending"] == {"splitter": 1}
    ghosts.clear()
    assert growth()["unplaced"] == {"electric-mining-drill": 1}
    world.sync(mine["plan"])
    assert capacity.foundation_installations(world.client, [district], journal)[item]["complete"]
    # A different district's missing drill cannot veto this one.
    mine["params"]["recipe"] = "stone-brick"
    world.placed.pop(trunks._position(drill))
    assert capacity.foundation_installations(world.client, [district], journal)[item]["complete"]


def test_new_collector_can_turn_only_on_empty_handoff_and_keeps_inline_entry(monkeypatch):
    from orchestrator import stage_transport as routes
    head, start, feed = (60.5, -9.5), (61.5, -9.5), (-61.5, -11.5)
    # Original drill pair bodies and the occupied refinery side of the input.
    blocked = {(x, y) for x in range(51, 61) for y in range(-13, -6)}
    blocked.update((x, y) for x in range(-61, -46) for y in range(-25, -10))
    monkeypatch.setattr(live_base, "available_items", lambda *_: {"transport-belt": 500})
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *_: set(blocked))

    def route(handoff_entity):
        monkeypatch.setattr(live_base, "entity_at", lambda _c, _s, point: handoff_entity if point == start else None)
        return routes._plan_belt_transport(
            None, SURFACE, FORCE, "iron-ore", head, feed, reuse_existing=False, max_belt_route_tiles=200,
            planned_belt_source=start, through_flow_direction="east", destination_is_belt=True,
            required_belt_type="transport-belt",
        )[0]

    standing = route({"type": "entity-ghost", "ghost_name": "transport-belt"})
    turned = route(None)
    assert standing[0]["direction"] == "east" and len(turned) < len(standing)
    assert turned[0]["direction"] in {"north", "south"} and trunks._position(turned[0]) == start
    assert turned[-1]["direction"] == "east"
    assert all(a["entity"] == "transport-belt" and trunks._position(a) != head for a in turned)


def test_siting_prices_preflight_before_orientation_and_observes_basic_ports():
    from orchestrator.stage_extraction import _refinery_site_score, _smelter_layout_geometry
    near = _refinery_site_score((0, 0), (20, 0), (-10, 0), (6, 0), route_tiles=18)
    far = _refinery_site_score((0, 0), (20, 0), (2, 0), (18, 0), route_tiles=80)
    assert near < far
    for mirror in (False, True):
        _, feed, provider = _smelter_layout_geometry("iron-plate", 6, "transport-belt", "inserter",
                                                    vertical_mirror=mirror)
        actual = refinery_interfaces(6, variant="basic", vertical_mirror=mirror)
        assert (feed, provider) == (actual.ore_inputs[0], actual.provider)


def test_mine_merge_ack_supersedes_exact_belt_but_not_unfinished_splitter(world):
    item = "copper-plate"
    world.foundation(item, (0, 0), owned=True)
    district = world.ledger.load(item)
    belt = {"action_type": "place_ghost", "entity": "transport-belt", "position": {"x": 99.5, "y": 7.5}}
    splitter = {"action_type": "place_ghost", "entity": "splitter", "position": {"x": 99.5, "y": 8.0}}

    def ack(tick, phase, rows):
        return {"operation": "extend", "params": {"recipe": item},
                "report": {"ok": True, "tick": tick, "failed_placements": 0, "recipe_failures": 0},
                "plan": {"surface": SURFACE, "force": FORCE, "phases": [{"name": phase, "actions": rows}]}}

    journal = SimpleNamespace(episode_id=EPISODE, returned_plans=lambda **_: [
        ack(2, "parallel_mine_row", [{**belt, "action_type": "remove_entity"}, splitter]),
        ack(1, "direct_mine_output", [belt])])
    assert capacity.foundation_installations(world.client, [district], journal)[item]["unplaced"] == {"splitter": 1}
    world.placed[trunks._position(splitter)] = splitter
    assert capacity.foundation_installations(world.client, [district], journal)[item]["complete"]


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


@pytest.mark.parametrize("item,mirror", [("iron-plate", True), ("copper-plate", False)])
def test_first_branch_survives_all_straight_refinery_cutovers(world, item, mirror):
    from orchestrator.session_config import OperationSessionConfig, use_session_config

    origin = (-61, -10)
    geometry = dict(origin_x=origin[0], origin_y=origin[1], vertical_mirror=mirror)
    world.foundation(item, origin, owned=True, mirror=mirror)
    consumer = "iron-gear-wheel" if item == "iron-plate" else "copper-cable"
    with use_session_config(OperationSessionConfig(refinery_growth_corridor=True)):
        outlet = _ensure(world, item, consumer, 1, shared=False)
    path = trunks._path(world.bridge, SURFACE, FORCE)
    original = path.read_bytes()
    row = trunks._load(path, EPISODE)[item]
    assert row["priority_trunk"][0] == 16.5
    # Resume with the flag off. A paid branch is never reprovisioned.
    for previous in range(6, 36, 6):
        state = capacity.committed_refinery(world.ledger.load(item))
        target = previous + 6
        delta = generate_managed_refinery_extension_plan(item, previous, target, current_variant="basic", **geometry)
        _, amended = trunks.amend_refinery_delta(world.bridge, SURFACE, FORCE, state, target, delta)
        world.sync(amended)
        plan = generate_managed_refinery_plan(item, target, variant="basic", **geometry)
        world.ledger.update_replacement(
            item, replacement_provider=refinery_interfaces(target, variant="basic", **geometry).provider,
            replacement_furnaces=target, replacement_actions=tuple(actions(plan)),
        )
        assert science_feedstocks.science_feedstock_endpoint(
            world.client, world.bridge, SURFACE, FORCE, item, source_key=consumer,
        ) == outlet
        assert path.read_bytes() == original
    row["priority_trunk"][0] += 1
    with pytest.raises(ValueError, match="identity"):
        trunks._verify_row(state, row)


def test_growth_corridor_shortens_before_occupied_or_reserved_land(world, monkeypatch):
    from orchestrator.session_config import OperationSessionConfig, use_session_config

    world.foundation("iron-plate", (-61, -10), owned=True, mirror=True)
    state = capacity.committed_refinery(world.ledger.load("iron-plate"))
    def choose():
        return trunks._choose_row(world.client, world.bridge, SURFACE, FORCE, state, "transport-belt")
    old = choose()
    assert old["priority_trunk"] == [-7.5, -22.5, "east"]
    monkeypatch.setattr(science_feedstocks, "_placeable",
                        lambda _, packet: all(a["position"]["x"] < 10 for a in packet))
    with use_session_config(OperationSessionConfig(refinery_growth_corridor=True)):
        assert choose()["priority_trunk"] == [4.5, -22.5, "east"]
        monkeypatch.setattr(science_feedstocks, "_district_reserved_tiles", lambda _: {(5, -23)})
        assert choose() == old
        trunks._verify_row(state, old)


@pytest.mark.parametrize("mirror", [False, True])
def test_balanced_outlet_splits_before_pickup_and_moves_with_end(world, mirror, monkeypatch):
    from orchestrator.refinery_state import assert_refinery_removals_owned
    from orchestrator.session_config import OperationSessionConfig, use_session_config
    from planners.plan_validation import entity_footprint_tiles

    item, consumer = "iron-plate", "iron-gear-wheel"
    world.foundation(item, (0, 0), owned=True, mirror=mirror)
    verified = []
    monkeypatch.setattr(trunks, "_verify_flow", lambda *args: verified.append(args[-1]) or True)
    with use_session_config(OperationSessionConfig(balanced_plate_outlet=True, refinery_growth_corridor=True)):
        outlet = _ensure(world, item, consumer, 2, shared=False)
    path = trunks._path(world.bridge, SURFACE, FORCE)
    original = path.read_bytes()
    row = trunks._load(path, EPISODE)[item]
    assert row["balanced"] is True
    dy = 1 if mirror else -1
    for tier in range(6, 37, 6):
        state = capacity.committed_refinery(world.ledger.load(item))
        x, y = trunks._adapter_tail(state)
        split, turn, through = (x - 1, y + 1.5 * dy), (x, y + dy), (x, y + 2 * dy)
        assert world.placed[split]["entity"] == "splitter"
        assert world.placed[split]["output_priority"] == "none"
        assert world.placed[turn]["direction"] == ("north" if mirror else "south")
        assert science_feedstocks.science_feedstock_endpoint(
            world.client, world.bridge, SURFACE, FORCE, item, source_key=consumer,
        ) == outlet
        assert (split, through) in verified[-1] and (split, turn) in verified[-1]
        assert ((x - 1, y), (x, y), turn) in verified[-1]
        assert not any(edge[0] == (x, y) for edge in verified[-1])
        assert path.read_bytes() == original
        tiles = [tile for a in world.placed.values() for tile in entity_footprint_tiles(a)]
        assert len(tiles) == len(set(tiles))
        if tier == 36:
            break
        target = tier + 6
        delta = generate_managed_refinery_extension_plan(item, tier, target, current_variant="basic",
                                                        vertical_mirror=mirror)
        owned, amended = trunks.amend_refinery_delta(world.bridge, SURFACE, FORCE, state, target, delta)
        assert_refinery_removals_owned(world.client, SURFACE, FORCE, owned, amended)
        growth, cutover = split_managed_refinery_extension_plan(amended, item)
        world.sync(growth)
        assert all(world.placed[trunks._position(a)] == a for a in trunks._spine(state, row))
        world.sync(cutover)
        plan = generate_managed_refinery_plan(item, target, variant="basic", vertical_mirror=mirror)
        world.ledger.update_replacement(
            item, replacement_provider=refinery_interfaces(target, variant="basic", vertical_mirror=mirror).provider,
            replacement_furnaces=target, replacement_actions=tuple(actions(plan)),
        )
    world.placed[split]["output_priority"] = "right"
    assert science_feedstocks.science_feedstock_endpoint(
        world.client, world.bridge, SURFACE, FORCE, item, source_key=consumer,
    ) is None
    with pytest.raises(ValueError, match="identity"):
        trunks._verify_row(state, {**row, "balanced": 1})


def test_direct_port_uses_both_sides_before_tunnelling_and_resumes(world, monkeypatch):
    from orchestrator.session_config import OperationSessionConfig, use_session_config
    from planners.transport_occupancy import Occupant, RouteOccupancy

    item = "iron-plate"
    world.foundation(item, (0, 0), owned=True)
    occupied = [Occupant("live_entity", frozenset({(55, 14)}), name="transport-belt", direction="east")]
    monkeypatch.setattr(live_base, "transport_occupancy_snapshot",
                        lambda *_: SimpleNamespace(occupancy=RouteOccupancy(tuple(occupied))))
    with use_session_config(OperationSessionConfig(compact_science_rows=True)):
        first = _ensure(world, item, "iron-gear-wheel", 1, shared=False)
        assert first == (55.5, 11.5, "north")
        occupied.clear()
        second = _ensure(world, item, "electronic-circuit", 1, shared=False)
        assert second == (58.5, 13.5, "south")
    row = trunks._load(trunks._path(world.bridge, SURFACE, FORCE), EPISODE)[item]
    assert row["consumer_ports"]["iron-gear-wheel"]["output_priority"] == "right"
    assert row["consumer_ports"]["electronic-circuit"]["output_priority"] == "left"
    assert not any("underground" in a["entity"] for _, plan in world.sent for a in actions(plan))
    assert _ensure(world, item, "iron-gear-wheel", 1, shared=False) == first
