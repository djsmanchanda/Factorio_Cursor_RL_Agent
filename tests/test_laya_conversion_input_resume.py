# Path: tests/test_laya_conversion_input_resume.py | Purpose: Replay the seed 99408 conversion interruption through the Laya runner.

import json
from collections import Counter
from dataclasses import replace
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab, construction_coverage as cc, stage_recovery as recovery
from orchestrator import live_base, stage_transport
from orchestrator.operation_invocations import Invocations, plan_sha256
from orchestrator.operation_session import DeterministicSession
from orchestrator.session_config import OperationSessionConfig, use_session_config
from planners.belt_bridge import bridge_chest_to_chest
from planners.local_layout_planner import LocalLayoutPlanner
from planners.sandbox_infrastructure import build_layout_authorization
from training.laya_clean_runner import ROOT
from training.laya_guided_policy import GuidedPolicy, load_preferences
from training.laya_mission import PHASES
from training.laya_ops_runner import add_conversion_input_options, run
from training.laya_variants import apply, load_variant


ITEM = "productivity-module"
S1_REACHED = tuple(phase["phase_id"] for phase in PHASES[:next(
    i for i, phase in enumerate(PHASES) if phase["phase_id"] == "S1"
)])
VARIANTS = ROOT / "docs/rl/laya_variants"
CONTROL = "ops-ladder-post-ac-finite-batch"
TREATMENT = f"{CONTROL}-conversion-input-resume"
INPUTS = ("advanced-circuit", "electronic-circuit")
PM_SERVICE = {"item": ITEM, "stock_target": 1, "minimum_machines": 1, "allow_promotion": False,
              "upgrade_bootstrap": True, "zero_provider": True, "machine_cap": 1}


def test_conversion_resume_changes_only_one_setting():
    control, control_policy, control_runtime = apply(load_variant(VARIANTS / f"{CONTROL}.json"))
    treatment, treatment_policy, treatment_runtime = apply(load_variant(VARIANTS / f"{TREATMENT}.json"))
    assert treatment == replace(control, ops_conversion_input_resume=True)
    assert (control_policy, control_runtime) == (treatment_policy, treatment_runtime)
    assert load_preferences(ROOT / control.catalog) == load_preferences(ROOT / treatment.catalog)


def test_blocked_conversion_preserves_repair_and_distinct_capacity_options():
    bigger = {**PM_SERVICE, "minimum_machines": 2, "machine_cap": 2}
    menu = {"needs": [{"need_id": f"service:{ITEM}", "options": ["one", "two"]}],
            "options": [{"option_id": key, "family": "production_service", "product": ITEM, "params": params}
                        for key, params in [("one", PM_SERVICE), ("two", bigger)]]}
    blocked = {"item": ITEM, "layout_sha256": "selected", "status": "row_hardware_missing",
               "actionable": False, "progressing": False, "replaces_service_params": None}
    add_conversion_input_options(menu, [blocked])
    assert [o["option_id"] for o in menu["options"]] == ["one", "two"]
    actionable = {**blocked, "status": "installed", "actionable": True, "replaces_service_params": PM_SERVICE}
    add_conversion_input_options(menu, [actionable])
    assert [o["option_id"] for o in menu["options"]] == ["two", f"op.resume_conversion_inputs.{ITEM}.selected"]


@pytest.mark.parametrize("variant", [CONTROL, TREATMENT])
def test_seed_99408_restored_through_normal_laya_menu(monkeypatch, tmp_path, variant):
    settings, _, _ = apply(load_variant(VARIANTS / f"{variant}.json"))
    treated = variant == TREATMENT
    world = SimpleNamespace(root=None, tick=565730, products_finished=0)
    paid = []
    routes = {}
    installed = {}
    directions = {}
    searched = Counter()

    def observe_world():
        return {"tick": world.tick, "machines": [{
            "name": "assembling-machine-2", "recipe": ITEM,
            "status": "working" if world.products_finished else "item_ingredient_shortage",
            "position": {"x": -10.5, "y": 26.5}, "products_finished": world.products_finished,
        }], "production": {ITEM: world.products_finished}, "consumption": {}, "networks": {}, "ports": [],
            "recipes": {}, "recipe_observations": {ITEM: {"enabled": True}}}

    def advance(ticks):
        world.tick += ticks
        if len(routes) == 2:
            stale = session.run("resume_conversion_inputs", item=ITEM, layout_sha256=layout)
            assert stale["details"]["status"] == "belt_construction"
            assert len(paid) == 2
            for targets in routes.values():
                for target in targets:
                    installed[target] = "installed"
            world.products_finished += 1

    world.query_operations = observe_world
    world.advance = advance
    files = tmp_path / "script-output"
    files.mkdir()

    def build(_authorization, plan):
        phase = plan["phases"][0]
        actions = [a for phase in plan["phases"] for a in phase["actions"]]
        targets = [(a["entity"], recovery._point(a)) for a in actions]
        if phase["name"].startswith("bridge_"):
            ingredient = phase["name"].removeprefix("bridge_").removesuffix(f"_to_{ITEM}")
            assert ingredient not in routes
            assert all(a["action_type"] == "place_ghost" for a in actions)
            routes[ingredient] = targets
            installed.update(dict.fromkeys(targets, "pending"))
        else:
            installed.update(dict.fromkeys(targets, "installed"))
        directions.update({recovery._point(a): a for a in actions if "direction" in a})
        report = files / f"layout-{len(routes)}.json"
        report.write_text(json.dumps({
            "ok": True, "tick": world.tick, "failed_placements": 0, "recipe_failures": 0,
            "attempted_placements": len(actions), "succeeded_placements": len(actions),
            "placed_ghosts": len(actions), "placed_entities": 0,
        }))
        return report

    session = object.__new__(DeterministicSession)
    client = SimpleNamespace(command=lambda _: "")
    session.client = client
    session.reference_point = (0.0, 0.0)
    session.emit = lambda _: None
    session.invocations = Invocations(files, "starship-C0-control-s99408")
    session.bridge = SimpleNamespace(build_layout=build, operation_invocations=session.invocations)
    session.economics = lambda: {}
    session.acceptance = lambda: {}
    session.material_transactions = lambda: {}
    session.built_network = lambda: None
    session.active_batch_crafts = lambda **_: {}
    session._maintain_mall = lambda: None

    # Recreate the selected plan in layout_528616.json. The replay starts at
    # the first S1 decision after its 301.9-second infrastructure wait.
    plan = LocalLayoutPlanner().generate_line_layout(ITEM, 1, -12, 23, inserter_type="inserter")
    modes = dict.fromkeys(INPUTS, "belt")
    plan = ab.strip_local_power(plan, remove_substations=False)
    stage_transport._swap_infinity_chests(plan, modes)
    for phase in plan["phases"]:
        for action in phase["actions"]:
            if action["entity"] == "substation":
                action["position"] = {"x": -16.0, "y": 27.5}
    cc._ghostify_direct_infrastructure(plan)
    plan.update(surface="nauvis", force="player")
    record = session.invocations.begin("production_service", PM_SERVICE)
    with session.invocations.capture_submissions(record, session.bridge):
        session.bridge.build_layout(build_layout_authorization([plan]), plan)
    record["finished"] = True
    record["outcome"] = {"ok": False, "code": "infrastructure_construction_wait", "state": "constructing"}
    session.invocations.save(record)
    session.invocations = session.bridge.operation_invocations = Invocations(files, "starship-C0-control-s99408")
    layout = plan_sha256(plan)
    assert layout == "5b3d7d5c4031ea938ffe54a8a325f89aa71fcfe77e59d86681c1a756a9419717"
    assert len(installed) == 20
    assert sum(name == "steel-chest" for name, _ in installed) == 3

    def signatures(_c, _s, _f, targets):
        return {p: {"name": directions[p]["entity"], "direction": directions[p]["direction"]} for p in targets}

    def feed(_c, _s, _f, ingredient, _chest, prototype, route):
        assert prototype == "steel-chest"
        stands = bool(route) and all(installed[target] == "installed" for target in routes[ingredient])
        return {"installed": True, "loader": stands, "connected": stands,
                "local_count": 5 if stands else 0, "moving": 3 if stands else 0, "unpowered": []}

    def source(_c, _b, _s, _f, ingredient, *_args, **_kwargs):
        assert ingredient in INPUTS
        searched[ingredient] += 1
        y = 21.5 if ingredient == INPUTS[0] else 25.5
        return (-25.5, y)

    def route(_c, _s, _f, _ingredient, upstream, downstream, **_kwargs):
        return bridge_chest_to_chest(upstream, downstream, exit_direction="east",
                                     entry_direction="west", belt_type="transport-belt"), "transport-belt", False

    def fund(_client, _surface, _force, selected, name, *_args):
        paid.append(name)
        assert all(a["entity"] not in {"steel-chest", "assembling-machine-2", "substation"}
                   for phase in selected["phases"] for a in phase["actions"])

    monkeypatch.setattr(recovery, "_feed_readback", feed)
    monkeypatch.setattr(live_base, "construction_entity_states",
                        lambda _c, _s, _f, targets: {key: installed.get(key, "unplaced") for key in targets})
    monkeypatch.setattr(live_base, "entity_signatures_at", signatures)
    monkeypatch.setattr(live_base, "entity_statuses", lambda _c, _s, positions: dict.fromkeys(positions, "working"))
    monkeypatch.setattr(live_base, "find_line", lambda *_a, **_k:
                        SimpleNamespace(machine_positions=((-10.5, 26.5),)))
    monkeypatch.setattr(live_base, "machine_health", lambda _c, _s, positions:
                        (dict.fromkeys(positions, "item_ingredient_shortage"),
                         dict.fromkeys(positions, world.products_finished * 1000)))
    output = {"type": "assembling-machine", "force": "player"}
    monkeypatch.setattr(live_base, "entity_at", lambda *_a: output)
    monkeypatch.setattr(ab, "ensure_produced", source)
    monkeypatch.setattr(stage_transport, "_plan_belt_transport", route)
    monkeypatch.setattr(stage_transport, "_through_belt_source", lambda *_a, **_k: None)
    monkeypatch.setattr(cc, "assert_affordable", fund)
    monkeypatch.setattr(cc, "clear_plan_clutter", lambda *_: None)
    monkeypatch.setattr(cc, "relocate_obstructing_poles", lambda *_: None)
    monkeypatch.setattr(cc, "_await_bot_built_infrastructure",
                        lambda *_a, **_k: pytest.fail("The decision must yield to in-flight construction"))
    guided = GuidedPolicy(99408, preferences=load_preferences(ROOT / settings.catalog))

    if treated:
        feed = ("steel-chest", (-13.5, 21.5))
        installed.pop(feed)
        (blocked,) = session.conversion_inputs(observe_world()["machines"])
        assert blocked["status"] == "row_hardware_missing"
        assert not blocked["actionable"] and blocked["replaces_service_params"] is None
        installed[feed] = "installed"
        session.conversion_input_resume_enabled = True
        refusal = session.run("resume_conversion_inputs", item=ITEM, layout_sha256=layout)
        assert refusal["details"]["status"] == "ingredient_output_unverified"
        assert not paid and not routes
        searched.clear()
    output["type"] = "logistic-container"

    class ReplayPolicy:
        authority = "seed-99408-replay"

        def choose(self, state, menu):
            distribution = guided.distribution(state, menu)
            continuation = [r for r in distribution if r["option_id"].startswith("op.resume_conversion_inputs.")]
            if continuation:
                choice = continuation[0]
                assert "mission.phase-goals-first" in choice["rules"]
            else:
                choice = next(r for r in distribution if r["option_id"] == "wait.300")
            return {**choice, "distribution": distribution}

    run(world, ReplayPolicy(), journal=tmp_path / "journal.jsonl", session=session,
        settings=settings, initial_reached=S1_REACHED, decisions=3, measure_ticks=600,
        seed=99408, run_id="starship-C0-control-s99408")
    records = [json.loads(line) for line in (tmp_path / "decision-states.jsonl").read_text().splitlines()]
    assert all(r["phase"] == "S1" for r in records)
    if treated:
        assert [r["outcome"]["details"]["ingredient"] for r in records[:2]] == list(INPUTS)
        assert all("op.production_service.productivity-module" not in {o["option_id"] for o in r["options"]}
                   for r in records)
        assert records[0]["tick"] == 565730
        assert [r["outcome"]["typed_outcome"]["state"] for r in records[:2]] == ["constructing", "constructing"]
        assert records[2]["choice"]["option_id"] == "wait.300"
        assert next(o for o in records[2]["options"] if o["option_id"] == "wait.300")["features"]["constructing"]
        pending = records[2]["state"]["observation_digest"]["conversion_inputs"][0]["feeds"]
        assert {f["status"] for f in pending.values()} == {"constructing"}
        assert world.products_finished == 1
        assert searched == dict.fromkeys(INPUTS, 1)
        assert paid == [f"bridge_{ingredient}_to_{ITEM}" for ingredient in INPUTS]
        assert session.run("resume_conversion_inputs", item=ITEM, layout_sha256=layout)["code"] == "producing"
        assert len(paid) == 2
    else:
        assert "op.production_service.productivity-module" in {o["option_id"] for o in records[0]["options"]}
        assert not paid and not searched and world.products_finished == 0


@pytest.mark.parametrize("has_ghost", [False, True])
def test_conversion_wait_yields_flat_unplaced_tail_but_keeps_progressing_ghost(monkeypatch, has_ghost):
    clock = 0
    chest = ("steel-chest", (-13.5, 21.5))
    pole = ("substation", (-16.0, 27.5))
    client = SimpleNamespace(command=lambda _: "")

    def advance(seconds):
        nonlocal clock
        clock += seconds

    def states(*_):
        pole_state = ("installed" if clock >= 16 else "pending") if has_ghost else "unplaced"
        return {chest: "installed", pole: pole_state}

    monkeypatch.setattr(cc, "time", SimpleNamespace(monotonic=lambda: clock, sleep=advance))
    monkeypatch.setattr(live_base, "construction_entity_states", states)
    monkeypatch.setattr(cc, "_owner_construction_stock", lambda *_: {})
    monkeypatch.setattr(cc, "_construction_ghost_diagnostics", lambda *_: [])
    with use_session_config(OperationSessionConfig(conversion_input_resume=True)):
        def wait():
            cc._await_bot_built_infrastructure(
                client, "nauvis", "player", (chest, pole), lambda _: None,
                owner=f"conversion_{ITEM}", submitted_hash="selected",
            )

        if has_ghost:
            wait()
            assert clock == 16
        else:
            with pytest.raises(cc.StuckError) as error:
                wait()
            assert error.value.code == "infrastructure_construction_wait"
            assert error.value.details["entities"][0]["state"] == "unplaced"
            assert clock == cc._INFRASTRUCTURE_DIAGNOSIS_SECONDS


@pytest.mark.lua
def test_belt_feed_requires_live_loader_and_paired_underground_path():
    lua = pytest.importorskip("lupa").LuaRuntime()
    lua.execute("""
        defines = {inventory={chest=1}, entity_status={no_power=2},
                   logistic_member_index={logistic_container=1}}
        local f={}
        local chest_inventory={get_item_count=function() return 0 end}
        local function chest(x)
            return {name='steel-chest',type='container',position={x=x,y=0.5},
                    force=f,get_inventory=function() return chest_inventory end}
        end
        local function belt(x, endpoint, unit)
            local line={get_item_count=function() return endpoint=='input' and 1 or 0 end}
            return {name='underground-belt', type='underground-belt', direction=4,
                    belt_to_ground_type=endpoint, position={x=x,y=0.5},unit_number=unit,
                    force=f,belt_neighbours={inputs={}},get_transport_line=function() return line end}
        end
        local upstream=chest(0.5)
        target=chest(7.5)
        start=belt(2.5,'input',1)
        finish=belt(5.5,'output',2)
        local source={name='fast-inserter',type='inserter',force=f,
            position={x=1.5,y=0.5},direction=12,pickup_target=upstream,drop_position=start.position}
        loader={name='fast-inserter',type='inserter',force=f,
            position={x=6.5,y=0.5},direction=12,drop_target=target,pickup_position=finish.position}
        game={forces={player=f},surfaces={nauvis={find_entities_filtered=function(q)
            if q.radius==3 then return {loader} end
            local x=q.position.x or q.position[1]
            for _,e in ipairs({source,start,finish,loader,target}) do
                if e.position.x==x and (not q.name or e.name==q.name) then return {e} end
            end
            return {}
        end}}}
        rcon={print=function(s) result=s end}
    """)
    lua.globals().helpers = lua.table_from({
        "json_to_table": lambda payload: lua.table_from(json.loads(payload), recursive=True),
        "table_to_json": lambda reply: json.dumps({**dict(reply), "unpowered": []}),
    })

    def command(text):
        lua.execute(text.removeprefix(live_base.SILENT_COMMAND_PREFIX))
        return lua.globals().result

    def action(name, x, direction, **settings):
        return {"entity": name, "position": {"x": x, "y": 0.5}, "direction": direction, **settings}

    route = [action("fast-inserter", 1.5, "west"), action("fast-inserter", 6.5, "west"),
             action("underground-belt", 2.5, "east", underground_type="input"),
             action("underground-belt", 5.5, "east", underground_type="output")]
    client = SimpleNamespace(command=command)

    def read():
        return recovery._feed_readback(client, "nauvis", "player", INPUTS[0], (7.5, 0.5), "steel-chest", route)

    assert read()["loader"] and not read()["connected"]
    lua.execute("finish.underground_belt_neighbour=start")
    assert read()["connected"] and read()["moving"] == 2
    lua.execute("loader.drop_target=nil")
    assert not read()["loader"] and not read()["connected"]

    lua.execute("""
        target.name='requester-chest';target.type='logistic-container'
        broken=setmetatable({valid=false},{__index=function(_,key) error('invalid: '..key) end})
        point=broken
        target.get_logistic_point=function() return point end
    """)

    def requester_status():
        return recovery._feed_status(client, "nauvis", "player", ITEM, INPUTS[0], (7.5, 0.5),
                                     "requester-chest", [])["status"]

    assert requester_status() == "requester_unserved"
    lua.execute("point={valid=true,logistic_network=broken}")
    assert requester_status() == "requester_unserved"
    lua.execute("""
        point.logistic_network={valid=true,network_id=4,all_logistic_robots=2,
                               get_item_count=function() return 10 end}
        target.get_logistic_sections=function()
            return {sections={{active=true,filters_count=1,get_slot=function()
                return {value={name='advanced-circuit'},min=5}
            end}}}
        end
    """)
    assert requester_status() == "awaiting_delivery"
    lua.execute("point.targeted_items_deliver={{name='advanced-circuit',count=3}}")
    assert requester_status() == "delivering"

    lua.execute("""
        target.name='transport-belt';target.type='transport-belt'
        target.belt_neighbours={inputs={finish}}
        target.get_transport_line=function()
            return {get_item_count=function() return 2 end}
        end
    """)
    direct_route = [a for a in route if a["position"]["x"] != 6.5]

    def direct_read():
        return recovery._feed_readback(
            client, "nauvis", "player", INPUTS[0], (7.5, 0.5), "transport-belt", direct_route,
        )

    assert direct_read()["connected"] and direct_read()["local_count"] == 4
    lua.execute("target.belt_neighbours.inputs={}")
    assert not direct_read()["loader"] and not direct_read()["connected"]
