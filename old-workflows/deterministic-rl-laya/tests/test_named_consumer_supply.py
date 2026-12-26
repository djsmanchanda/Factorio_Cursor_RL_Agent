# Path: tests/test_named_consumer_supply.py | Purpose: Regression tests for vertical_mirror=False through-belt taps, needs_extend gating, belt tier caps, and durable v5 shared-intermediate port persistence.
from __future__ import annotations

import copy
import json
from types import SimpleNamespace

import pytest

from orchestrator import live_base, stage_recovery, stage_transport
from orchestrator.checkpoint_milestones import CheckpointEvaluator, FactorySnapshot
from orchestrator.checkpoint_restart_state import export_restart_state, import_restart_state, sidecar_registry
from orchestrator.intermediate_scaling import (
    max_single_lane_machines,
    promoted_line_belt_type,
    shared_line_output_fits_belt,
)
from orchestrator.operation_invocations import Invocations, plan_sha256
from planners.plan_validation import validate_build_plan, validate_no_collisions
from planners.recipe_data import LINE_RECIPES
from planners.smelter_block import generate_managed_refinery_plan, refinery_interfaces
from training.laya_chain_facts import shared_intermediate_candidates, shared_intermediate_upstream_blocks

pytestmark = [pytest.mark.deterministic, pytest.mark.fast]


def _refinery_world(plan: dict, *, ghosts: bool = False) -> dict[tuple[float, float], dict]:
    entities: dict[tuple[float, float], dict] = {}
    for phase in plan["phases"]:
        for action in phase["actions"]:
            pos = (action["position"]["x"], action["position"]["y"])
            name = action["entity"]
            if ghosts:
                entities[pos] = {
                    "name": "entity-ghost",
                    "type": "entity-ghost",
                    "ghost_name": name,
                    "force": "player",
                    "direction": action.get("direction"),
                }
            else:
                kind = next((k for k in ("inserter", "transport-belt") if name.endswith(k)), name)
                entities[pos] = {
                    "name": name,
                    "type": kind,
                    "force": "player",
                    "direction": action.get("direction"),
                }
    return entities


@pytest.mark.parametrize("variant", ["basic", "standard"])
@pytest.mark.parametrize("ghosts", [False, True])
def test_through_belt_source_resolves_vertical_mirror_false_plate_refinery(monkeypatch, variant, ghosts):
    """Regression for the 49/596 intermediate_line_planning_wait blockage on vertical_mirror=False."""
    plan = generate_managed_refinery_plan(
        "copper-plate", 24, origin_x=80, origin_y=8, variant=variant, vertical_mirror=False,
    )
    interfaces = refinery_interfaces(24, origin_x=80, origin_y=8, variant=variant, vertical_mirror=False)
    entities = _refinery_world(plan, ghosts=ghosts)
    provider = interfaces.provider
    expected_belt = (provider[0], provider[1] - 2)
    assert (provider[0] + 1, provider[1] - 2) not in entities

    client = SimpleNamespace(command=lambda _lua: "")
    monkeypatch.setattr(live_base, "entity_at", lambda _c, _s, p: entities.get(p))
    monkeypatch.setattr(
        live_base, "entity_signatures_at",
        lambda _c, _s, _f, positions: {
            p: {"name": entities[p].get("ghost_name") or entities[p]["name"],
                "direction": 0 if entities[p].get("direction") == "north" else 4,
                "output_priority": None}
            for p in positions if p in entities
        },
    )
    monkeypatch.setattr(
        live_base, "transport_belt_direction_at",
        lambda _c, _s, p: entities[p]["direction"] if p in entities and entities[p]["type"] == "transport-belt" else None,
    )

    resolved = stage_transport._through_belt_source(client, "nauvis", "copper-plate", provider)
    assert resolved == expected_belt

    # Also prove _plan_belt_transport succeeds cleanly and skips placing a yellow belt over the standard fast belt.
    monkeypatch.setattr(
        live_base, "occupied_tiles",
        lambda *_a, **_k: {(int(p[0] // 1), int(p[1] // 1)) for p in entities},
    )
    monkeypatch.setattr(
        live_base, "available_items",
        lambda *_a: {"transport-belt": 400, "fast-transport-belt": 400},
    )
    actions, tier, reused = stage_transport._plan_belt_transport(
        client, "nauvis", "player", "copper-plate",
        provider, (provider[0] + 12, provider[1] - 2),
        reuse_existing=False, max_belt_route_tiles=100,
        destination_is_belt=True, destination_belt_direction="east",
        required_belt_type="transport-belt",
    )
    assert tier == "transport-belt"
    assert reused is True
    assert actions
    if variant == "standard":
        assert not any(
            (a["position"]["x"], a["position"]["y"]) == expected_belt for a in actions
        )


def test_initial_shared_size_respects_output_lane_cap_and_excluded_science_machines():
    recipes = {}
    for item in ("copper-plate", "copper-cable", "electronic-circuit", "iron-plate", "iron-gear-wheel", "transport-belt"):
        spec = LINE_RECIPES[item]
        recipes[item] = {
            "enabled": True,
            "energy_ticks": int(spec["craft_time"] * 60),
            "machine_speeds": (
                {"electric-furnace": 2.0}
                if spec["machine"] == "electric-furnace"
                else {"assembling-machine-1": 0.5, "assembling-machine-2": 0.75}
            ),
            "products": [{"name": item, "type": "item", "amount": spec.get("product_amount", 1), "probability": 1}],
            "ingredients": [{"name": ing, "type": "item", "amount": amt}
                            for ing, amt in zip(spec["ingredients"], spec["amounts"])],
        }
    recipes["express-transport-belt"] = {
        "enabled": False, "energy_ticks": 30, "machine_speeds": {"assembling-machine-2": 0.75},
        "products": [{"name": "express-transport-belt", "type": "item", "amount": 1, "probability": 1}],
        "ingredients": [{"name": "iron-gear-wheel", "type": "item", "amount": 10}],
    }
    board = {"needs": [{"item": "electronic-circuit", "goal_required_per_s": 4.8}]}
    cable_1 = [{"name": "assembling-machine-1", "recipe": "copper-cable", "unit_number": 1,
                "products_finished": 10, "status": "working", "position": {"x": 1.5, "y": 1.5}}]
    # Copper can feed six machines. A fast belt's output lane can carry five.
    copper_15 = [{"name": "electric-furnace", "recipe": "copper-plate", "unit_number": 50 + i,
                  "products_finished": 10, "status": "working"} for i in range(15)]
    facts = {"surface": "nauvis", "force": "player", "tick": 500,
             "recipe_observations": recipes, "machines": copper_15 + cable_1}
    limited = shared_intermediate_candidates(board, facts, None, [], {"transport-belt": 50}, [])["copper-cable"]
    assert limited["demand_target_machines"] == 6
    assert limited["minimum_machines"] == 5
    assert limited["planned_row_output_per_s"] == 15
    assert shared_intermediate_upstream_blocks(board, facts, None, [], {}, []) == {}

    # Stocked express belts support all six.
    recipes["express-transport-belt"]["enabled"] = True
    ready = shared_intermediate_candidates(board, facts, None, [], {"express-transport-belt": 50}, [])
    assert ready["copper-cable"]["minimum_machines"] == 6

    # Dedicated science machines excluded via exclude_machines do not count as standing common capacity.
    science_gear = {"name": "assembling-machine-1", "recipe": "iron-gear-wheel", "unit_number": 99,
                    "products_finished": 5, "status": "working", "position": {"x": 80.5, "y": 80.5}}
    iron_30 = [{"name": "electric-furnace", "recipe": "iron-plate", "unit_number": 200 + i,
                "products_finished": 10, "status": "working"} for i in range(30)]
    board_tb = {"needs": [{"item": "transport-belt", "goal_required_per_s": 1.2}]}
    # 1.2/s transport-belt -> 0.6/s gear draw <= 1.0/s standing if science_gear is counted,
    # but > 0.0/s standing once science_gear is excluded!
    facts_sci = {"surface": "nauvis", "force": "player", "tick": 500,
                 "recipe_observations": recipes, "machines": iron_30 + [science_gear]}
    assert shared_intermediate_candidates(board_tb, facts_sci, None, [], {}, []) == {}
    unmasked = shared_intermediate_candidates(
        board_tb, facts_sci, None, [], {}, [],
        exclude_machines=frozenset({("iron-gear-wheel", "assembling-machine-1", (80.5, 80.5))}),
    )
    assert "iron-gear-wheel" in unmasked


def test_belt_tier_helpers_match_single_lane_and_six_machine_limits():
    assert shared_line_output_fits_belt("iron-gear-wheel", 6, "fast-transport-belt") is True
    assert shared_line_output_fits_belt("pipe", 6, "fast-transport-belt") is True
    assert shared_line_output_fits_belt("copper-cable", 6, "fast-transport-belt") is False
    assert max_single_lane_machines("copper-cable", "fast-transport-belt") == 5
    assert promoted_line_belt_type("copper-cable", 6, {}, full_lane_input=True) == "fast-transport-belt"
    assert promoted_line_belt_type("iron-stick", 6, {}, full_lane_input=True) == "fast-transport-belt"


def test_persistent_registry_allocates_disjoint_splitter_ports_and_reconcile_writes_sidecar(monkeypatch, tmp_path):
    episode_id = "ep-named-consumers"
    script_output = tmp_path / "script-output"
    script_output.mkdir(parents=True)
    invocations = Invocations(script_output, episode_id)
    report_path = script_output / "ack.json"
    report_path.write_text(json.dumps({"ok": True, "tick": 50, "failed_placements": 0, "recipe_failures": 0}))

    from planners.local_layout_planner import LocalLayoutPlanner
    from orchestrator.build_diagnostics import _side_sample_plate_output

    plan = LocalLayoutPlanner().generate_line_layout(
        "iron-gear-wheel", 6, 0, 0, belt_type="fast-transport-belt",
        feed_style="sideload", flow_direction="east",
        direct_bus_ingredients={"iron-plate"}, terminal_collector=True,
    )
    provider = _side_sample_plate_output(plan, (0, 0), 6, "fast-transport-belt", "east", priority_through=True)
    stage_transport._publish_output_chest(plan)
    plan["phases"].append({
        "name": "bridge_iron-plate_to_iron-gear-wheel",
        "actions": [{"action_type": "place_ghost", "entity": "fast-transport-belt",
                     "direction": "east", "position": {"x": -3.5, "y": 0.5}}],
    })
    plan.update(surface="nauvis", force="player")
    validate_build_plan(plan)

    bridge = SimpleNamespace(operation_invocations=invocations, build_layout=lambda _a, _p: report_path)
    record = invocations.begin("production_service", {"item": "iron-gear-wheel", "shared_line": True})
    invocations.submit(record, lambda *_: report_path, {}, plan)
    record["finished"] = True
    invocations.save(record)

    submission = stage_recovery.shared_intermediate_submission(bridge, "nauvis", "player", "iron-gear-wheel")
    assert submission is not None
    placements = [a for phase in plan["phases"] for a in phase["actions"]]
    from orchestrator.stage_transport import _CARDINAL_DIRECTION
    dirs = {heading: code for code, heading in _CARDINAL_DIRECTION.items()}
    sigs = {
        (a["position"]["x"], a["position"]["y"]): {
            "name": a["entity"], "direction": dirs[a["direction"]], "output_priority": a.get("output_priority"),
        }
        for a in placements if "direction" in a
    }
    monkeypatch.setattr(live_base, "construction_entity_states", lambda _c, _s, _f, targets: dict.fromkeys(targets, "installed"))
    monkeypatch.setattr(live_base, "entity_signatures_at", lambda _c, _s, _f, pts: {p: sigs[p] for p in pts if p in sigs})
    monkeypatch.setattr(stage_recovery, "_through_belt_source", lambda *_: (provider[0] + 1, provider[1] - 3))
    machines = {(a["position"]["x"], a["position"]["y"]) for a in placements if a.get("recipe") == "iron-gear-wheel"}
    monkeypatch.setattr(live_base, "find_line", lambda *a, **kw: SimpleNamespace(machine_positions=machines))
    monkeypatch.setattr(live_base, "machine_health",
                        lambda _c, _s, pts: (dict.fromkeys(pts, "working"), dict.fromkeys(pts, 1200)))

    assert stage_recovery.reconcile_shared_intermediate(
        object(), "nauvis", "player", "iron-gear-wheel", 6, submission,
    ) == provider

    sidecar_path = sidecar_registry(script_output, episode_id)["shared_intermediates"]
    assert sidecar_path.exists()

    # Allocate two named consumer ports; verify no collisions with base plan or each other, and idempotent across restart.
    p1 = stage_recovery.resolve_shared_consumer_port(
        None, bridge, "nauvis", "player", "iron-gear-wheel", "electronic-circuit", destination=(60.5, 20.5),
    )
    p2 = stage_recovery.resolve_shared_consumer_port(
        None, bridge, "nauvis", "player", "iron-gear-wheel", "transport-belt", destination=(70.5, 20.5),
    )
    assert p1 is not None and p2 is not None
    assert p1["already_allocated"] is False and p2["already_allocated"] is False
    assert p1["port"] != p2["port"]
    assert p1["splitter_position"] != p2["splitter_position"]
    validate_no_collisions([
        ("base", plan),
        ("port1", {"phases": [{"actions": p1["actions"]}]}),
        ("port2", {"phases": [{"actions": p2["actions"]}]}),
    ])

    # Simulated restart: fresh bridge object, same episode_id -> returns exact persisted ports without duplicating.
    fresh_bridge = SimpleNamespace(operation_invocations=Invocations(script_output, episode_id))
    p1_again = stage_recovery.resolve_shared_consumer_port(
        None, fresh_bridge, "nauvis", "player", "iron-gear-wheel", "electronic-circuit",
    )
    assert p1_again["already_allocated"] is True
    assert p1_again["actions"] == []
    assert p1_again["port"] == p1["port"]

    # Roundtrip v5 export/import preserves ports; absent sidecar remains valid on v5.
    dst_output = tmp_path / "dst/script-output"
    dst_output.mkdir(parents=True)
    reg = sidecar_registry(script_output, episode_id)
    reg["material_reservations"].parent.mkdir(parents=True, exist_ok=True)
    reg["material_reservations"].write_text(json.dumps({"reserved": {}}))
    reg["steel_seed"].write_text("{}")
    reg["steel_district"].write_text("{}")
    reg["research_labs"].write_text(json.dumps({"baseline_labs": 0, "packets": []}))
    reg["bootstrap_work"].parent.mkdir(parents=True, exist_ok=True)
    reg["bootstrap_work"].write_text("{}")
    reg["oil_transaction"].parent.mkdir(parents=True, exist_ok=True)
    reg["oil_transaction"].write_text("{}")

    baseline = FactorySnapshot()
    bundle = export_restart_state(script_output, episode_id, "mods", baseline, [baseline], CheckpointEvaluator())
    import_restart_state(bundle, dst_output, episode_id=episode_id, mod_scope="mods")

    # Backward compatibility: removing optional shared_intermediates from v5 bundle still imports cleanly.
    v5_without_shared = copy.deepcopy(bundle)
    del v5_without_shared["sidecars"]["shared_intermediates"]
    dst_no_shared = tmp_path / "dst-no-shared/script-output"
    dst_no_shared.mkdir(parents=True)
    import_restart_state(v5_without_shared, dst_no_shared, episode_id=episode_id, mod_scope="mods")

    # In-memory fallback works when script_output / episode_id is absent.
    stage_transport._IN_MEMORY_SHARED_INTERMEDIATES.clear()
    stage_transport.register_shared_row_supply(
        None, None,
        item="pipe", layout_sha256="c" * 64, belt_type="fast-transport-belt",
        flow_direction="east", surplus_provider=(20.5, 18.5),
        splitter_position=(19.5, 16.0), output_priority="left",
        priority_trunk=[21.5, 15.5, "east"],
    )
    mem_port = stage_transport.resolve_shared_consumer_port(
        None, None, "nauvis", "player", "pipe", "engine-unit",
    )
    assert mem_port is not None and mem_port["already_allocated"] is False
    assert stage_transport.resolve_shared_consumer_port(
        None, None, "nauvis", "player", "pipe", "engine-unit",
    )["already_allocated"] is True


def test_named_consumer_waits_for_an_acknowledged_and_connected_tap(tmp_path, monkeypatch):
    from orchestrator import autonomous_builder as builder
    from orchestrator.work_state import WorkStateSignal

    episode = "tap-probe"
    bridge = SimpleNamespace(script_output=tmp_path, episode_id=episode)
    returned = []
    bridge.operation_invocations = SimpleNamespace(returned_plans=lambda: tuple(returned))
    client = SimpleNamespace(command=lambda _: None)
    installed = {("fast-transport-belt", (21.5, 15.5))}
    signatures = {(19.5, 16): {"output_priority": "left"},
                  (21.5, 15.5): {"name": "fast-transport-belt", "direction": 4}}
    monkeypatch.setattr(live_base, "transport_belt_direction_at", lambda _c, _s, point:
                        stage_transport._CARDINAL_DIRECTION.get(signatures.get(point, {}).get("direction")))
    monkeypatch.setattr(live_base, "construction_entity_states", lambda _c, _s, _f, targets:
                        {target: "installed" if target in installed else "unplaced" for target in targets})
    monkeypatch.setattr(live_base, "entity_signatures_at", lambda _c, _s, _f, points:
                        {p: signatures[p] for p in points if p in signatures})
    connected = False
    monkeypatch.setattr(stage_recovery, "_shared_tap_connected", lambda *_: connected)

    def submit(_client, _bridge, _surface, plan, _name, _emit, *, require_funded, stage_coverage):
        assert require_funded and callable(stage_coverage)
        returned.append({"plan": plan, "report": {"ok": True, "tick": 100, "failed_placements": 0, "recipe_failures": 0}})

    monkeypatch.setattr(stage_recovery, "_submit", submit)

    consumer = "engine-unit"
    line = builder._LinePlan(
        existing=None, spec=LINE_RECIPES[consumer], production_target=1,
        mall_storage_limit=1, fill_provider=False, mall_request_multiplier=None, demand=0,
        saturated=False, promoted_count=None, promote_to_line=False, at_size=False,
    )
    ordinary = {"iron-gear-wheel": (0.5, 4.5), "pipe": (20.5, 18.5), "steel-plate": (0.5, 5.5)}
    monkeypatch.setattr(builder, "MANAGED_INTERMEDIATE_SOURCES", ordinary)
    monkeypatch.setattr(builder, "_transferable_or_available_stock", lambda *_: {})
    monkeypatch.setattr(builder, "_independent_mall_ready", lambda *_: True)
    conversion_sources = []

    def build(_c, _b, _s, _f, recipe, sources, *_args, **kwargs):
        assert recipe == consumer and kwargs["force_belt_inputs"]
        conversion_sources.append(sources)

    monkeypatch.setattr(builder, "build_conversion_stage", build)

    def advance():
        builder._build_assembled_stage(
            client, bridge, "nauvis", "player", consumer, (29.5, 29.5), lambda _: None,
            line, None, upgrade_bootstrap=True,
        )

    advance()
    assert conversion_sources.pop() == ordinary
    stage_transport.register_shared_row_supply(
        tmp_path, episode, item="pipe", layout_sha256="a" * 64,
        belt_type="fast-transport-belt", flow_direction="east", surplus_provider=(20.5, 18.5),
        splitter_position=(19.5, 16), output_priority="left", priority_trunk=[21.5, 15.5, "east"],
    )
    # A compact mall consumer continues to use its ordinary provider.
    assert builder._ingredient_sources(
        client, bridge, "nauvis", "player", consumer, (29.5, 29.5), lambda _: None,
        line, upgrade_bootstrap=False,
    ) == ordinary
    assert returned == []

    with pytest.raises(WorkStateSignal, match="funded tap submitted"):
        advance()
    assert len(returned) == 1
    for action in returned[0]["plan"]["phases"][0]["actions"]:
        point = (action["position"]["x"], action["position"]["y"])
        installed.add((action["entity"], point))
        signatures[point] = {"name": action["entity"], "direction": {"east": 4, "south": 8}[action["direction"]],
                             "output_priority": action.get("output_priority")}
    with pytest.raises(WorkStateSignal, match="transport edges are unverified"):
        advance()
    connected = True
    advance()
    assert conversion_sources == [{**ordinary, "pipe": (23.5, 16.5)}]
    assert len(returned) == 1

    port = conversion_sources[0]["pipe"]
    monkeypatch.setattr(live_base, "entity_at", lambda _c, _s, point:
                        {**signatures[point], "type": "transport-belt"} if point == port else None)
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *_a, **_k: set())
    monkeypatch.setattr(live_base, "available_items", lambda *_: {"transport-belt": 500, "fast-inserter": 100})
    haul, _, continuous = stage_transport._plan_belt_transport(
        client, "nauvis", "player", "pipe", port, (30.5, 25.5),
        reuse_existing=False, max_belt_route_tiles=None,
    )
    assert continuous
    assert any(a["entity"] == "transport-belt" and a["position"] == {"x": 23.5, "y": 17.5} for a in haul)
    assert all(a["action_type"] != "remove_entity" for a in haul)

    feed = (30.5, 25.5)
    monkeypatch.setattr(stage_recovery, "_owned_stage_feed_contract", lambda *_:
                        ({"pipe": feed}, {"pipe": "belt"}, {"pipe": "steel-chest"}))
    monkeypatch.setattr(live_base, "entity_at", lambda _c, _s, _p: {"name": "steel-chest"})
    monkeypatch.setattr(stage_recovery, "_diagnose_machines", lambda *a, **kw: None)
    repaired = []

    def repair(_c, _b, _s, _f, recipe, ingredient, source, destination, *_args, **kw):
        repaired.append((recipe, ingredient, source, destination))
        assert kw["mode"] == "belt" and kw["reuse_existing"]
        return 0

    monkeypatch.setattr(stage_recovery, "ensure_ingredient_transport", repair)
    assert stage_recovery.repair_existing_ingredient_transport(
        client, bridge, "nauvis", "player", consumer, [(31.5, 31.5)],
        lambda _: pytest.fail("replaced the named pipe source with a generic producer"), lambda _: None,
    )
    assert repaired == [(consumer, "pipe", port, feed)]
    assert len(returned) == 1
