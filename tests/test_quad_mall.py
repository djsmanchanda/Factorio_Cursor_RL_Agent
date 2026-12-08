# Path: tests/test_quad_mall.py
# Purpose: Protect the reduced-seed four-slot mall module and its iron-release gate.

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as builder
from orchestrator import mall_builder
from orchestrator.mall_bootstrap import MallBootstrapLoan
from orchestrator.material_reservations import MaterialReservationLedger, plan_material_bill
from orchestrator.operation_session import DeterministicSession
from orchestrator.session_config import use_session_config
from orchestrator.mall_builder import (
    _cell_origins, build_quad_mall_stage, dense_mall_module_centers,
    preview_quad_mall_allocation, quad_mall_center,
    quad_mall_project_bill, quad_support_inserter_type,
    seed_cell_includes_substation,
    seed_expansion_reserved_tiles, seed_shared_substation,
)
from planners.plan_validation import occupied_tile_indices, validate_build_plan, validate_no_collisions
from planners.quad_mall_layout import generate_quad_mall_layout
from planners.mall_layout import generate_paired_mall_layout
from planners.recipe_data import LINE_RECIPES
from training.laya_variants import apply, load_variant


@pytest.fixture
def packing_replay(monkeypatch, tmp_path):
    """Replay two built paired seed centers, retaining their real geometry."""
    surface, force, reference = "nauvis", "player", (3.0, -1.0)
    host_recipes = (("iron-gear-wheel", "copper-cable"), ("inserter", "transport-belt"))
    installed = {}
    plans = []
    groups = {}
    base_plans = []
    for origin, recipes in zip(_cell_origins(reference)[:2], host_recipes, strict=True):
        for side, recipe in zip(("left", "right"), recipes, strict=True):
            spec = LINE_RECIPES[recipe]
            plan = generate_paired_mall_layout(
                recipe, "assembling-machine-1", spec["ingredients"], spec["amounts"], origin, side,
                craft_time=spec["craft_time"], include_substation=False,
            )
            base_plans.append((recipe, plan))
            for action in plan["phases"][0]["actions"]:
                position = tuple(action["position"].values())
                installed[position] = action["entity"]
                if action["entity"] == "requester-chest":
                    groups.setdefault(position, []).extend(
                        section["group"] for section in action["logistic_sections"]
                    )
    rooms = {}
    free_stacks = {}
    collided = set()

    def host_fact(_client, lua):
        points = lua.split("helpers.json_to_table([=[", 1)[1].split("]=])", 1)[0]
        center, provider, host, _input, _output, vertical, feeder, unloader = map(tuple, json.loads(points))
        if "local v,vi,vo=at(6)" in lua and not all(p in installed for p in (vertical, feeder, unloader)):
            return "{}"
        side = "left" if provider[1] < center[1] else "right"
        recipe = next(group.split(":")[1] for group in groups[center] if group.endswith(f":{side}"))
        return json.dumps({"recipe": recipe, "machine": installed[host], "position": host,
                           "free": free_stacks.get(provider, 38),
                           "groups": groups[center], "contents": rooms.get(provider, {recipe: 10}),
                           "standing": {"unit_number": 1, "circuit_enabled": False, "logistic_condition": False},
                           "vertical": {"unit_number": 2, "circuit_enabled": False, "logistic_condition": False},
                           "requester_unit": 3, "provider_unit": 4})

    def submit(_client, _bridge, _surface, plan, _label, _emit, **_options):
        plans.append(plan)
        if owner := _options.get("reservation_owner"):
            ledger.begin_compact_dispatch(owner)
        for action in plan["phases"][0]["actions"]:
            point = tuple(action["position"].values())
            if action["action_type"] == "place_ghost":
                assert point not in installed
                installed[point] = action["entity"]
            for section in action.get("logistic_sections", ()):
                groups[point].append(section["group"])

    monkeypatch.setattr(mall_builder.live_base, "run_silent_command", host_fact)
    monkeypatch.setattr(mall_builder.live_base, "entity_at",
                        lambda _c, _s, p: {"name": installed[p]} if p in installed else None)
    monkeypatch.setattr(mall_builder.live_base, "occupied_tiles", lambda *_a, **_k: collided)
    monkeypatch.setattr(mall_builder.live_base, "area_entity_records", lambda *_a: [
        {"name": entity, "position": point} for point, entity in installed.items()
    ])
    monkeypatch.setattr(mall_builder, "_district_state", lambda *_a: {
        origin: (*recipes, "requester-chest")
        for origin, recipes in zip(_cell_origins(reference)[:2], host_recipes, strict=True)
    })
    monkeypatch.setattr(mall_builder.resource_patches, "box_has_reserved_patch", lambda *_a: False)
    monkeypatch.setattr(mall_builder, "_submit", submit)
    monkeypatch.setattr(builder, "_dense_bootstrap_mall_enabled", lambda *_a: False)
    monkeypatch.setattr(builder, "_independent_mall_ready", lambda *_a: False)
    monkeypatch.setattr(builder, "bring_stage_up", lambda *_a, **_k: None)
    stock = dict.fromkeys(("assembling-machine-1", "long-handed-inserter", "iron-plate", "copper-plate",
                           "iron-gear-wheel", "transport-belt", "electronic-circuit", "copper-cable",
                           "inserter", "requester-chest", "passive-provider-chest", "substation"), 50)
    ledger = MaterialReservationLedger(tmp_path / "script-output", episode_id="quad-replay",
                                       surface=surface, force=force)
    monkeypatch.setattr(builder, "_MATERIAL_RESERVATION_LEDGER", ledger)
    monkeypatch.setattr(mall_builder, "active_material_ledger", lambda: ledger)
    monkeypatch.setattr(mall_builder.live_base, "transferable_items", lambda *_a: stock)
    monkeypatch.setattr(builder, "_ghost_owed_shortage_targets", lambda _c, _s, _f, _stock, shortage: shortage)
    capabilities = '{"configuration_preconditions":1,"container_configuration_preconditions":1}'
    return SimpleNamespace(client=SimpleNamespace(command=lambda *_a: capabilities), scope=(surface, force),
                           reference=reference, rooms=rooms, groups=groups, collided=collided, stock=stock,
                           plans=plans, installed=installed, ledger=ledger, free_stacks=free_stacks,
                           initial_tiles=occupied_tile_indices(base_plans))


def _packing_session(treatment):
    directory = Path("docs/rl/laya_variants")
    base = "ops-ladder-post-ac-finite-batch"
    control = load_variant(directory / f"{base}.json")
    arm = load_variant(directory / f"{base}-quad-mall-packing.json")
    assert arm["settings"] == {**control["settings"], "ops_quad_mall_packing": True}
    settings = apply(arm if treatment else control)[0]
    session = DeterministicSession.__new__(DeterministicSession)
    session.quad_mall_packing_enabled = settings.ops_quad_mall_packing
    return use_session_config(session.config)


def test_packing_replay_adds_four_vertical_producers_with_no_new_chests(monkeypatch, packing_replay):
    world = packing_replay
    monkeypatch.setattr(builder, "_ingredient_sources", lambda *_a, **_k: {})
    monkeypatch.setattr(builder, "_bootstrap_mall_slot_limit", lambda *_a: 8)
    with _packing_session(True):
        for recipe in ("pipe", "iron-stick", "automation-science-pack", "electronic-circuit"):
            plan = SimpleNamespace(spec={**LINE_RECIPES[recipe], "machine": "assembling-machine-1"},
                                   existing=None, at_size=False, promote_to_line=False, promoted_count=0,
                                   mall_storage_limit=12, mall_request_multiplier=2)
            project = builder._reserve_compact_mall_project(
                world.client, *world.scope, recipe, plan, 12, lambda _line: None,
                reference_point=world.reference,
            )
            assert project.compact_cell.packed_quad
            builder._build_assembled_stage(
                world.client, object(), *world.scope, recipe, world.reference, lambda _line: None,
                plan, None, upgrade_bootstrap=False, stock_gate_target=12, compact_project=project,
            )
            placement, settings = world.plans[-2:]
            validate_build_plan(settings)
            assert plan_material_bill(placement) == {"assembling-machine-1": 1, "long-handed-inserter": 2}
            standing, provider, vertical, requester = settings["phases"][0]["actions"]
            assert standing["chest_gate"]["signal"] != vertical["chest_gate"]["signal"]
            assert standing["chest_gate"]["chest"] == vertical["chest_gate"]["chest"]
            assert vertical["logistic_condition"] == {"signal": recipe, "comparator": "<", "constant": 12}
            assert standing["configuration_preconditions"]["recipe"] == standing["chest_gate"]["signal"]
            assert vertical["configuration_preconditions"]["recipe"] == ""
            assert provider["configuration_preconditions"] == {"unit_number": 4}
            assert requester["configuration_preconditions"] == {"unit_number": 3}
            assert vertical["configuration_preconditions"]["provider"]["unit_number"] == 4
            assert provider["clear_inventory_limit"]
            assert requester["logistic_sections"][0]["group"] == f"mall:{recipe}:{project.compact_cell.allocation[1]}"
        assert mall_builder.mall_slot_count(world.client, world.scope[0], world.reference) == 8
    assert len(world.plans) == 8
    assert list(world.installed.values()).count("assembling-machine-1") == 8
    assert list(world.installed.values()).count("requester-chest") == 2
    assert list(world.installed.values()).count("passive-provider-chest") == 4
    assert all(len(names) == 4 for names in world.groups.values())
    additions = [(plan["phases"][0]["name"], plan) for plan in world.plans[::2]]
    validate_no_collisions(additions)
    assert not world.initial_tiles.intersection(occupied_tile_indices(additions))


@pytest.mark.parametrize("blocked_by", (
    "control", "executor", "unfunded", "reserved", "mixed", "full", "loan", "footprint",
))
def test_packing_replay_retains_paired_fallback(monkeypatch, packing_replay, blocked_by):
    world = packing_replay
    if blocked_by == "executor":
        world.client.command = lambda *_a: '{"configuration_preconditions":1}'
    if blocked_by == "unfunded":
        world.stock["long-handed-inserter"] = 1
    if blocked_by == "reserved":
        world.ledger.declare("foreign-project", {"long-handed-inserter": 49}, world.stock)
    if blocked_by == "mixed":
        for point, name in world.installed.items():
            if name == "passive-provider-chest":
                world.rooms[point] = {"steel-plate": 1, "iron-ore": 1}
    if blocked_by == "full":
        world.free_stacks.update(dict.fromkeys(world.installed, 0))
    if blocked_by == "loan":
        for groups in world.groups.values():
            groups.append("mall-bootstrap:already-owned")
    if blocked_by == "footprint":
        world.collided.update(seed_expansion_reserved_tiles(world.reference))
    recipe = "pipe"
    spec = {**LINE_RECIPES[recipe], "machine": "assembling-machine-1"}
    plan = SimpleNamespace(spec=spec, existing=None, mall_storage_limit=12,
                           fill_provider=False, mall_request_multiplier=2)
    fallback = (_cell_origins(world.reference)[2], "left")
    monkeypatch.setattr(builder, "preview_mall_allocation", lambda *_a, **_k: fallback)
    with _packing_session(blocked_by != "control"):
        project = builder._reserve_compact_mall_project(
            world.client, *world.scope, recipe, plan, 12, lambda _line: None,
            reference_point=world.reference,
        )
    assert project.compact_cell.allocation == fallback
    assert not world.plans


def test_packing_replay_resumes_at_the_owned_position_after_coverage_wait(monkeypatch, packing_replay):
    world = packing_replay
    monkeypatch.setattr(builder, "mall_slot_count", lambda *_a: 4)
    monkeypatch.setattr(builder, "_bootstrap_mall_slot_limit", lambda *_a: 8)
    monkeypatch.setattr(builder, "_ingredient_sources", lambda *_a, **_k: {})
    monkeypatch.setattr(builder.live_base, "plan_construction_status", lambda *_a: {"unplaced": {}})
    monkeypatch.setattr(builder.live_base, "unset_assemblers_at",
                        lambda _c, _s, _f, positions: {p: world.installed[p] for p in positions})
    stage_calls = iter((False, True, True))

    def bring_up(*_args, **_kwargs):
        if not next(stage_calls):
            raise builder.ProductionPrerequisiteDeferred("scripted coverage wait", code="coverage_wait")

    monkeypatch.setattr(builder, "bring_stage_up", bring_up)
    recipe = "pipe"
    submit = mall_builder._submit
    settings_attempts = iter((False, True))

    def submit_with_replacement(client, bridge, surface, plan, label, emit, **options):
        if "configure" in label and not next(settings_attempts):
            raise mall_builder.StuckError("stale quad settings", details={"blockers": [
                {"reason": "configuration_precondition_failed:provider_mismatch"},
            ]})
        return submit(client, bridge, surface, plan, label, emit, **options)

    monkeypatch.setattr(mall_builder, "_submit", submit_with_replacement)
    plan = SimpleNamespace(spec={**LINE_RECIPES[recipe], "machine": "assembling-machine-1"},
                           existing=None, at_size=False, promote_to_line=False, promoted_count=0,
                           mall_storage_limit=12, mall_request_multiplier=2)

    def reserve():
        return builder._reserve_compact_mall_project(
            world.client, *world.scope, recipe, plan, 12, lambda _line: None,
            reference_point=world.reference,
        )

    with _packing_session(True):
        project = reserve()
        with pytest.raises(builder.ProductionPrerequisiteDeferred, match="scripted coverage wait"):
            builder._build_assembled_stage(
                world.client, object(), *world.scope, recipe, world.reference, lambda _line: None,
                plan, None, upgrade_bootstrap=False, stock_gate_target=12, compact_project=project,
            )
        with pytest.raises(builder.ProductionPrerequisiteDeferred) as stale:
            reserve()
        assert stale.value.code == "compact_mall_allocation_changed"
        assert len(world.plans) == 1
        with pytest.raises(builder.ProductionPrerequisiteDeferred) as resumed:
            reserve()
    assert resumed.value.details["allocation"] == project.compact_cell.allocation
    assert resumed.value.details["readback"] == "recipe_reapplied"
    assert [plan["phases"][0]["name"] for plan in world.plans] == [
        "packed_quad_mall_pipe_north", "packed_quad_mall_configure_pipe_north",
    ]


def test_packed_provider_survey_checks_real_transfer_targets(monkeypatch):
    lua = pytest.importorskip("lupa").LuaRuntime(unpack_returned_tuples=True)
    lua.execute("""
        local function entity(name, kind)
            return {name=name, type=kind, to_be_deconstructed=function() return false end,
                    get_control_behavior=function() end}
        end
        local c = entity('requester-chest', 'logistic-container')
        local p = entity('passive-provider-chest', 'logistic-container')
        local m = entity('assembling-machine-1', 'assembling-machine')
        local v = entity('assembling-machine-1', 'assembling-machine')
        local i, o = entity('inserter', 'inserter'), entity('inserter', 'inserter')
        local vi, vo = entity('long-handed-inserter', 'inserter'), entity('long-handed-inserter', 'inserter')
        m.position = {x=36.5, y=32.5}
        m.get_recipe = function() return {name='iron-gear-wheel'} end
        v.get_recipe = function() end
        c.get_logistic_sections = function() return {sections={{valid=true, group='mall:iron-gear-wheel:left'}}} end
        p.get_inventory = function() return {
            get_contents=function() return {{name='iron-gear-wheel', count=10}} end,
            count_empty_stacks=function() return 38 end,
        } end
        i.pickup_target, i.drop_target, o.pickup_target, o.drop_target = c, m, m, p
        vi.pickup_target, vi.drop_target, vo.pickup_target, vo.drop_target = c, v, v, p
        entities = {c, p, m, i, o, v, vi, vo}
        function disconnect_output() vo.drop_target = c end
        local surface = {find_entities_filtered=function(q) return {entities[q.position[1]]} end}
        game = {surfaces={nauvis=surface}, forces={player={}}}
        defines = {inventory={chest='chest'}}
        helpers = {
            json_to_table=function() return {{1}, {2}, {3}, {4}, {5}, {6}, {7}, {8}} end,
            table_to_json=function(x)
                if not x.recipe then return '{}' end
                return '{"recipe":"'..x.recipe..'","machine":"'..x.machine..
                    '","position":[36.5,32.5],"free":'..x.free..',"groups":["'..x.groups[1]..
                    '"],"contents":{"iron-gear-wheel":'..x.contents['iron-gear-wheel']..'}}'
            end
        }
        rcon = {print=function(x) reply=x end}
    """)

    def run(_client, script):
        lua.execute(script)
        return lua.globals().reply

    monkeypatch.setattr(mall_builder.live_base, "run_silent_command", run)
    allocation = ((39.5, 32.5), "north")
    host = mall_builder._packed_quad_host(
        object(), "nauvis", "player", allocation, installed_machine="assembling-machine-1",
    )
    assert host["contents"] == {"iron-gear-wheel": 10}
    lua.globals().disconnect_output()
    assert mall_builder._packed_quad_host(
        object(), "nauvis", "player", allocation, installed_machine="assembling-machine-1",
    ) is None


def test_packed_horizontal_loan_restores_its_own_output_gate(monkeypatch, packing_replay):
    world = packing_replay
    center = quad_mall_center(world.reference)
    world.installed[(center[0], center[1] - 3)] = "long-handed-inserter"
    loan = MallBootstrapLoan(
        original_recipe="inserter", target_item="pipe", target_count=12, side="left",
        requester_position=center, current_recipe="pipe",
    )
    submissions = []
    monkeypatch.setattr(builder, "_submit", lambda _c, _b, _s, plan, _label, _emit: submissions.append(plan))
    with _packing_session(True):
        builder._restore_bootstrap_loan(
            world.client, object(), *world.scope, loan, lambda _line: None,
            reason="replay", reference_point=world.reference,
        )
    release, restore, acknowledgement = [plan["phases"][0]["actions"] for plan in submissions]
    assert release[0]["release_cell"]["group"] == loan.live_group
    assert restore[0]["logistic_sections"][0]["group"] == "mall:inserter:left"
    assert restore[1]["chest_gate"]["signal"] == "inserter"
    assert tuple(restore[1]["chest_gate"]["chest"].values()) == loan.provider_position
    assert acknowledgement[0]["release_cell"]["group"] == loan.live_group


def test_quad_module_has_four_machines_two_providers_and_one_requester() -> None:
    plans = []
    for recipe, group in (("copper-cable", "top"), ("electronic-circuit", "bottom")):
        spec = LINE_RECIPES[recipe]
        plans.append((
            recipe,
            generate_quad_mall_layout(
                recipe, spec["machine"], spec["ingredients"], spec["amounts"],
                (0.0, 0.0), group, craft_time=spec["craft_time"],
                product_amount=spec.get("product_amount", 1),
            ),
        ))

    validate_no_collisions(plans)
    actions = [
        action for _name, plan in plans
        for phase in plan["phases"] for action in phase["actions"]
    ]
    assert sum(action["entity"] == "assembling-machine-2" for action in actions) == 4
    assert sum(action["entity"] == "requester-chest" for action in actions) == 1
    assert sum(action["entity"] == "passive-provider-chest" for action in actions) == 2


def test_pre_advanced_mall_releases_quad_capacity_after_iron_pioneer(
    monkeypatch,
) -> None:
    monkeypatch.setattr(builder, "_independent_mall_ready", lambda *_a: False)
    monkeypatch.setattr(builder, "_production_started", lambda *_a: False)
    monkeypatch.setattr(builder, "_dense_bootstrap_mall_enabled", lambda *_a: True)
    monkeypatch.setattr(
        builder, "_bootstrap_state",
        lambda recipe: type("State", (), {"lifecycle_state": "released"})()
        if recipe == "iron-plate" else None,
    )

    assert builder._bootstrap_mall_slot_limit(object(), "nauvis", "player") == 12


def test_pre_advanced_mall_starts_with_one_dense_four_slot_module(monkeypatch) -> None:
    monkeypatch.setattr(builder, "_independent_mall_ready", lambda *_a: False)
    monkeypatch.setattr(builder, "_production_started", lambda *_a: False)
    monkeypatch.setattr(builder, "_bootstrap_state", lambda _recipe: None)
    monkeypatch.setattr(builder, "_STARTUP_METAL_STARTERS_OBSERVED", True)

    assert builder._bootstrap_mall_slot_limit(object(), "nauvis", "player") == 8


def test_quad_expansion_uses_catalog_capability_at_the_six_drill_checkpoint(monkeypatch) -> None:
    """Catalog availability must unlock expansion; waiting for output is circular.

    The gate now also requires the verified six-drill checkpoint of every plate
    and funded demand, both stubbed here so this still proves the catalog point.
    """
    monkeypatch.setitem(
        LINE_RECIPES, "long-handed-inserter",
        {"machine": "assembling-machine-1", "ingredients": ["iron-plate"],
         "amounts": [1], "product_amount": 1, "craft_time": 0.5},
    )
    monkeypatch.setattr(builder, "_independent_mall_ready", lambda *_a: False)
    monkeypatch.setattr(
        builder, "_managed_drill_counts",
        lambda *_a: {"iron-plate": 6, "copper-plate": 6, "stone-brick": 6},
    )
    monkeypatch.setattr(builder, "mall_slot_count", lambda *_a: 4)
    monkeypatch.setattr(
        builder.live_base, "available_items",
        lambda *_a: {"assembling-machine-1": 1, "long-handed-inserter": 2},
    )
    monkeypatch.setattr(builder, "_MATERIAL_RESERVATION_LEDGER", None)
    monkeypatch.setattr(builder, "_BLOCKING_MALL_ITEMS", {"transport-belt"})
    monkeypatch.setattr(builder, "_BOOTSTRAP_SHARED_PROVIDER_ITEMS", set())

    assert builder._dense_bootstrap_mall_enabled(
        object(), "nauvis", "player",
    )


def test_mall_expansion_precedes_native_am2_upgrades(monkeypatch) -> None:
    """AM1 replacement stock stays available until the dense bank is full."""
    from types import SimpleNamespace

    monkeypatch.setattr(
        builder, "_bootstrap_state",
        lambda _recipe: SimpleNamespace(
            measured_output_count=1, lifecycle_state="released",
        ),
    )
    monkeypatch.setattr(
        builder, "_direct_plate_foundation_ready", lambda *_a: True,
    )
    monkeypatch.setattr(
        builder, "_dense_bootstrap_mall_enabled", lambda *_a: True,
    )
    monkeypatch.setattr(builder, "mall_slot_count", lambda *_a: 6)
    monkeypatch.setattr(
        builder, "_upgrade_bootstrap_mall",
        lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("upgrade ran early")),
    )

    assert builder._promote_mall_after_iron(
        object(), object(), "nauvis", "player", {}, (3.0, -1.0),
        lambda _message: None,
    ) is False


def test_rotating_loan_finds_missing_circuit_prerequisite(monkeypatch) -> None:
    monkeypatch.setattr(
        builder, "_bootstrap_loan_stock",
        lambda *_a: ({"fast-inserter": 0}, {"electronic-circuit": 0}),
    )
    monkeypatch.setattr(builder, "_production_started", lambda *_a: False)
    monkeypatch.setitem(
        LINE_RECIPES, "fast-inserter",
        {"ingredients": ["electronic-circuit"], "amounts": [1],
         "product_amount": 1},
    )
    assert builder._missing_rotating_input(
        object(), "nauvis", "player", "fast-inserter", 1,
    ) == ("electronic-circuit", 1)


def test_quad_bottom_half_reuses_requester_and_substation() -> None:
    top = quad_mall_project_bill("copper-cable", "top", machine_name="assembling-machine-1")
    bottom = quad_mall_project_bill("electronic-circuit", "bottom", machine_name="assembling-machine-1")
    assert top["requester-chest"] == 1
    assert top["substation"] == 1
    assert bottom.get("requester-chest", 0) == 0
    assert bottom.get("substation", 0) == 0


def test_runtime_quad_reservation_uses_long_handed_support_inserters(monkeypatch) -> None:
    captured = {}

    def fake_bill(*args, **kwargs):
        captured.update(kwargs)
        return {}

    monkeypatch.setattr(builder, "_independent_mall_ready", lambda *_a: False)
    monkeypatch.setattr(builder, "mall_slot_count", lambda *_a: 0)
    monkeypatch.setattr(builder, "_bootstrap_mall_slot_limit", lambda *_a: 4)
    monkeypatch.setattr(builder, "_quad_bootstrap_mall_enabled", lambda *_a: True)
    monkeypatch.setattr(
        builder, "preview_quad_mall_allocation",
        lambda *_a, **_k: (quad_mall_center((3.0, -1.0)), "top"),
    )
    monkeypatch.setattr(builder, "quad_mall_project_bill", fake_bill)
    monkeypatch.setattr(builder, "_transferable_or_available_stock", lambda *_a: {})

    affordable, shortage = builder._bootstrap_demand_cell_affordable(
        object(), "nauvis", "player", "electric-mining-drill", 1,
        (3.0, -1.0),
    )

    assert affordable is True
    assert shortage == {}
    assert captured["inserter_type"] == "inserter"
    assert captured["support_inserter_type"] == "long-handed-inserter"


def test_quad_vertical_transfers_use_long_handed_inserters_in_order() -> None:
    spec = LINE_RECIPES["electronic-circuit"]
    center = (39.5, 32.5)
    plan = generate_quad_mall_layout(
        "electronic-circuit", spec["machine"], spec["ingredients"],
        spec["amounts"], center, "bottom", craft_time=spec["craft_time"],
        inserter_type="inserter", support_inserter_type="long-handed-inserter",
    )
    by_position = {
        (action["position"]["x"], action["position"]["y"]): action
        for phase in plan["phases"] for action in phase["actions"]
        if action.get("entity", "").endswith("inserter")
    }

    assert by_position[(center[0], center[1] + 3.0)]["entity"] == (
        "long-handed-inserter"
    )
    assert by_position[(center[0], center[1] + 2.0)]["entity"] == (
        "long-handed-inserter"
    )


def test_quad_cannot_substitute_regular_vertical_inserters() -> None:
    with pytest.raises(ValueError, match="require long-handed"):
        generate_quad_mall_layout("iron-gear-wheel", "assembling-machine-1", ["iron-plate"], [2],
                                  (10.5, 10.5), "top", craft_time=.5, support_inserter_type="inserter")


def test_dense_vertical_supports_are_always_long_handed() -> None:
    assert quad_support_inserter_type("electronic-circuit") == (
        "long-handed-inserter"
    )
    assert quad_support_inserter_type("long-handed-inserter") == (
        "long-handed-inserter"
    )


def test_quad_replaces_old_regular_vertical_supports(monkeypatch) -> None:
    import orchestrator.mall_builder as mall_builder

    center = quad_mall_center((3.0, -1.0))
    positions = {
        (center[0], center[1] + 3.0): {"name": "inserter", "type": "inserter"},
        (center[0], center[1] + 2.0): {
            "name": "inserter", "type": "inserter",
        },
    }
    monkeypatch.setattr(
        mall_builder, "preview_quad_mall_allocation",
        lambda *_a, **_k: (center, "bottom"),
    )
    monkeypatch.setattr(
        mall_builder.live_base, "entity_at",
        lambda _c, _s, position: positions.get(position),
    )
    monkeypatch.setattr(
        mall_builder.live_base, "area_entity_records",
        lambda *_args: [dict(data, position=pos, force="player") for pos, data in positions.items()],
    )
    monkeypatch.setattr(
        mall_builder.live_base, "occupied_tile_owner_records",
        lambda *_args: [((int(x), int(y)), ("inserter", x, y)) for x, y in positions],
    )
    submitted: list[dict] = []
    monkeypatch.setattr(
        mall_builder, "_submit",
        lambda _c, _b, _s, plan, _name, _emit: submitted.append(plan),
    )
    monkeypatch.setattr(
        mall_builder, "_existing_network_generation", lambda *_a: 5000.0,
    )

    build_quad_mall_stage(
        SimpleNamespace(command=lambda *_a: ""), SimpleNamespace(), "nauvis",
        "player", "electronic-circuit", {}, (3.0, -1.0),
        lambda *_a, **_k: None, lambda *_a: None,
    )

    removals = [
        action for action in submitted[0]["phases"][0]["actions"]
        if action["action_type"] == "remove_entity"
    ]
    assert len(removals) == 2
    assert all(action["entity"] == "inserter" for action in removals)
    machine = next(
        action for action in submitted[0]["phases"][0]["actions"]
        if action.get("entity", "").startswith("assembling-machine-")
    )
    assert "recipe" not in machine


def test_quad_bill_includes_support_inserters_before_submission() -> None:
    bill = quad_mall_project_bill(
        "transport-belt", "top", machine_name="assembling-machine-1",
    )

    assert bill["long-handed-inserter"] == 2


def test_quad_expansion_reuses_the_staggered_seed_geometry() -> None:
    """The first dense requester aligns with the two expandable seed cells."""
    reference = (3.0, -1.0)
    center = quad_mall_center(reference)
    assert center == (39.5, 32.5)
    assert _cell_origins(reference)[:2] == [(35, 31), (41, 36)]


def test_seed_power_is_shared_and_keeps_the_bottom_bay_clear() -> None:
    spec = LINE_RECIPES["iron-gear-wheel"]
    reference = (3.0, -1.0)
    plans = [
        generate_paired_mall_layout(
            "iron-gear-wheel", spec["machine"], spec["ingredients"],
            spec["amounts"], origin, "left", craft_time=spec["craft_time"],
            include_substation=seed_cell_includes_substation(reference, origin, "left"),
            substation_position=seed_shared_substation(reference),
        )
        for origin in _cell_origins(reference)[:2]
    ]
    substations = [
        action["position"] for plan in plans for phase in plan["phases"]
        for action in phase["actions"] if action.get("entity") == "substation"
    ]
    assert substations == [{"x": 43.0, "y": 35.0}]


def test_seed_power_bridge_reserves_all_dense_module_tiles() -> None:
    reserved = seed_expansion_reserved_tiles((3.0, -1.0))
    assert (39, 27) in reserved
    assert (36, 47) in reserved
    # The power route must preserve the interior service lanes of every
    # relative module, not just the half currently being submitted.
    assert (45, 37) in reserved
    assert (36, 42) in reserved


def test_dense_bank_has_three_reserved_module_centres() -> None:
    centers = dense_mall_module_centers((3.0, -1.0))

    assert len(centers) == 3
    assert centers[0] == quad_mall_center((3.0, -1.0))
    assert len(set(centers)) == 3


def test_booked_quad_half_parks_when_the_exact_machine_position_is_taken(monkeypatch):
    from orchestrator import mall_builder

    anchor = (3.0, -1.0)
    booked, free, _ = dense_mall_module_centers(anchor)

    def command(lua):
        if "ignored_exact" in lua:
            return ""
        if "candidate in pairs" in lua:
            return "NONE"
        # The booked north machine now exists without a recipe. A different
        # module remains available, so a fresh allocation would silently move.
        assert "e and '?'" in lua
        return "?,-,-,-,requester-chest" if "{" + f"{booked[0]},{booked[1]}" + "}" in lua else "-,-,-,-,-"

    client = SimpleNamespace(command=command)
    assert mall_builder.preview_quad_mall_allocation(
        client, "nauvis", "chemical-science-pack", anchor, include_unconfigured=True,
    ) == (free, "top")
    monkeypatch.setattr(mall_builder, "_submit", lambda *_a, **_k: pytest.fail("wrong half dispatched"))

    with pytest.raises(builder.ProductionPrerequisiteDeferred) as deferred:
        build_quad_mall_stage(
            client, object(), "nauvis", "player", "chemical-science-pack", {}, anchor,
            lambda *_a: pytest.fail("wrong half staged"), lambda _message: None,
            required_allocation=(booked, "top"),
        )
    assert deferred.value.code == "compact_mall_allocation_changed"


@pytest.mark.parametrize(("item", "allocation", "machine", "blockers"), [
    # Clearance 93417, layout_551872.json over paired layouts 543861 and 546636.
    ("advanced-circuit", ((33.5, 43.5), "top"), "assembling-machine-2", {
        (36, 45), (36, 46), (37, 45), (37, 46),
    }),
    # Control 93502, layout_736669.json over an assembler centred at (44.5, 45.5).
    ("transport-belt", ((42.5, 38.5), "bottom"), "assembling-machine-1", {
        (x, y) for x in range(43, 46) for y in range(44, 47)
    }),
])
def test_quad_allocation_rejects_captured_footprint_overlap(
    monkeypatch, item, allocation, machine, blockers,
):
    from orchestrator import mall_builder

    group = allocation[1]
    state = ("-", "-", "-") if group == "top" else ("iron-gear-wheel", "-", "requester-chest")
    monkeypatch.setattr(
        mall_builder, "_quad_mall_state",
        lambda _client, _surface, center, **_k: (
            state if center == allocation[0] else ("inserter", "inserter", "requester-chest")
        ),
    )
    monkeypatch.setattr(mall_builder.live_base, "entity_at", lambda *_a: None)
    client = SimpleNamespace(command=lambda _lua: ";".join(f"{x},{y}" for x, y in blockers))
    options = {"required_allocation": allocation, "machine_name": machine}

    assert mall_builder.preview_quad_mall_allocation(
        client, "nauvis", item, (0, 0), **options,
    ) is None

    monkeypatch.setattr(builder, "_MATERIAL_RESERVATION_LEDGER", SimpleNamespace(projects={}))
    monkeypatch.setattr(builder, "_quad_bootstrap_mall_enabled", lambda *_a: True)
    monkeypatch.setattr(builder, "quad_mall_project_bill", lambda *_a, **_k: pytest.fail("blocked footprint billed"))
    with pytest.raises(builder.ProductionPrerequisiteDeferred) as deferred:
        builder._reserve_compact_mall_project(
            client, "nauvis", "player", item, SimpleNamespace(spec={"machine": machine}),
            None, lambda _message: None, reference_point=(0, 0),
        )
    assert deferred.value.code == "compact_mall_no_site"
    assert "geometry" in {r["reason"] for r in deferred.value.details["allocator"]["rejections"]}

    monkeypatch.setattr(mall_builder, "_submit", lambda *_a, **_k: pytest.fail("blocked footprint submitted"))
    with pytest.raises(builder.ProductionPrerequisiteDeferred) as deferred:
        build_quad_mall_stage(
            client, object(), "nauvis", "player", item, {}, (0, 0),
            lambda *_a: pytest.fail("blocked footprint staged"), lambda _message: None,
            **options,
        )
    assert deferred.value.code == "compact_mall_allocation_changed"

    client.command = lambda _lua: ""
    assert mall_builder.preview_quad_mall_allocation(
        client, "nauvis", item, (0, 0), **options,
    ) == allocation


def test_quad_top_admission_parks_when_power_cannot_stage(monkeypatch) -> None:
    """Run 5 (2026-09-17): the first quad-top admission killed the run with
    an untyped `cannot stage generated power` StuckError at the shared seed
    substation. A staging wait on real infrastructure is a supply_wait:
    the admission must park with a named substation and retry while power
    lands."""
    import orchestrator.mall_builder as mall_builder

    center = quad_mall_center((3.0, -1.0))
    monkeypatch.setattr(
        mall_builder, "mall_cell_footprint_conflicts", lambda *_a: (),
    )
    monkeypatch.setattr(
        mall_builder, "preview_quad_mall_allocation",
        lambda *_a, **_k: (center, "top"),
    )
    monkeypatch.setattr(
        mall_builder, "extend_power",
        lambda *_a, **_k: False,
    )
    submitted: list[str] = []
    monkeypatch.setattr(
        mall_builder, "_submit",
        lambda *_a: pytest.fail("admission must park before submitting"),
    )
    messages: list[str] = []

    with pytest.raises(builder.ProductionPrerequisiteDeferred) as deferred:
        build_quad_mall_stage(
            SimpleNamespace(command="/sc noop"), SimpleNamespace(), "nauvis",
            "player", "electronic-circuit", {}, (3.0, -1.0),
            lambda *_a: pytest.fail("stage-up must not run"),
            messages.append,
        )

    assert deferred.value.code == "quad_power_staging_deferred"
    assert deferred.value.state == "power_wait"
    assert deferred.value.details["substation"] == [
        seed_shared_substation((3.0, -1.0))[0],
        seed_shared_substation((3.0, -1.0))[1],
    ]
    assert any(
        "QUAD MALL POWER STAGING RETRY" in message for message in messages
    )


def test_quad_top_admission_accepts_an_already_powered_shared_seed_anchor(monkeypatch) -> None:
    """The quad seed-top admission stages power at the shared seed substation,
    which the seed bank already placed and powered. extend_power must not be
    surveyed into a false failure there: the only generating network is the
    position's own network, so the first attempt deferred forever and the mall
    stayed at its seed slots (live 2026-09-17)."""
    import orchestrator.mall_builder as mall_builder
    from orchestrator import live_base

    center = quad_mall_center((3.0, -1.0))
    monkeypatch.setattr(
        mall_builder, "mall_cell_footprint_conflicts", lambda *_a: (),
    )
    monkeypatch.setattr(
        mall_builder, "preview_quad_mall_allocation",
        lambda *_a, **_k: (center, "top"),
    )
    monkeypatch.setattr(
        live_base, "pole_network_id", lambda *_a, **_k: 5,
    )
    monkeypatch.setattr(
        live_base, "network_generation_kw", lambda *_a, **_k: 5000.0,
    )
    monkeypatch.setattr(
        mall_builder, "extend_power",
        lambda *_a, **_k: pytest.fail("already-powered anchor must skip the bridge survey"),
    )
    submitted: list[str] = []
    monkeypatch.setattr(
        mall_builder, "_submit",
        lambda _client, _bridge, _surface, plan, label, _emit: submitted.append(label),
    )
    staged: list[tuple] = []
    messages: list[str] = []

    provider = build_quad_mall_stage(
        SimpleNamespace(command="/sc noop"), SimpleNamespace(), "nauvis",
        "player", "electronic-circuit", {}, (3.0, -1.0),
        lambda *args, **kwargs: staged.append(args), messages.append,
    )

    assert submitted == [
        "quad_mall_electronic-circuit_top",
        "mall_recipe_electronic-circuit",
    ]
    assert staged and staged[0][4] == "quad bootstrap mall for electronic-circuit"
    assert provider[0] == center[0]


def test_quad_module_places_the_capability_aware_machine(monkeypatch) -> None:
    """The quad path forwarded the recipe's native tier (assembling-machine-2)
    even before the base could make one, so every expansion module queued an
    unfillable AM2 demand while tier-1 assemblers sat in stock and the mall
    stayed at its seed slots (live 2026-09-17). The admission must place the
    same capability-aware machine the compact path and its material
    reservation use."""
    from orchestrator import live_base
    import orchestrator.mall_builder as mall_builder
    from planners.quad_mall_layout import QUAD_MALL_MACHINE_OFFSETS

    placed = {}

    def fake_layout(recipe, machine, *_a, **_k):
        placed["machine"] = machine
        return generate_quad_mall_layout(
            recipe, machine, ["copper-plate"], [1.0],
            quad_mall_center((3.0, -1.0)), "top", craft_time=0.5,
            include_substation=False,
        )

    monkeypatch.setattr(mall_builder, "generate_quad_mall_layout", fake_layout)
    monkeypatch.setattr(
        mall_builder, "mall_cell_footprint_conflicts", lambda *_a: (),
    )
    monkeypatch.setattr(
        mall_builder, "preview_quad_mall_allocation",
        lambda *_a, **_k: (quad_mall_center((3.0, -1.0)), "top"),
    )
    monkeypatch.setattr(
        mall_builder, "_existing_network_generation",
        lambda *_a, **_k: 5000.0,
    )
    submitted = []
    monkeypatch.setattr(
        mall_builder, "_submit",
        lambda _c, _b, _s, plan, label, _e: submitted.append(plan),
    )

    mall_builder.build_quad_mall_stage(
        SimpleNamespace(command="/sc noop"), SimpleNamespace(), "nauvis",
        "player", "copper-cable", {}, (3.0, -1.0),
        lambda *_a, **_k: None, (lambda *_a: None),
        machine_name="assembling-machine-1",
    )

    assert placed["machine"] == "assembling-machine-1"
    machine_actions = [
        action for phase in submitted[0]["phases"] for action in phase["actions"]
        if action.get("entity", "").startswith("assembling-machine")
    ]
    assert {action["entity"] for action in machine_actions} == {"assembling-machine-1"}
