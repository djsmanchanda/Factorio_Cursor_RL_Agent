# Path: tests/test_laya_saved_world.py | Purpose: Protect saved-world isolation, funding representation and exact model/action boundaries.

import copy
import json
from pathlib import Path

import pytest

from planners.plan_validation import build_plan_batch_validator, validate_build_plan
from training import laya_saved_world
from training.laya_input_profile import input_profile, require_input_profile
from training.laya_saved_world import (
    BOUNDS, PROFILE, SavedWorldAdapter, SavedWorldError, bounded_menu, compile_candidates,
    decision_state, ghost, measured_outcome, owned_root,
    submission_plan, configuration_actions,
)


def facts():
    return {"tick": 100, "ports": [{"position": {"x": 3, "y": -1}, "network": "1", "energy": 100,
            "construction_radius": 55, "logistic_radius": 25}], "poles": [{"generated": True, "position": {"x": 0, "y": 0}, "wire": 18}],
            "networks": {"1": {"items": {"electric-furnace": 3, "inserter": 4},
                                  "reserved": {"electric-furnace": 2}, "construction_robots": 50}},
            "machines": [], "pending_ghosts": 2, "resources": [],
            "production": {"iron-plate": 20}, "consumption": {"iron-ore": 20},
            "recipes": {"iron-gear-wheel": {"ingredients": [{"name": "iron-plate", "amount": 2}], "product_amount": 1, "energy_ticks": 30}}}


def test_saved_world_profile_cannot_reuse_a_lab_checkpoint_or_unrecorded_override():
    state = decision_state(facts(), [{"option_id": "wait.300", "family": "wait", "summary": "Wait", "wait_ticks": 300}],
                           "test", {"model_id": "test", "model_hash": "sha256:" + "0" * 64}, "Produce plates")
    assert state["state_digest"]["stock"]["accessible"] == 5
    assert state["state_digest"]["resource"]["remaining"] is None
    assert input_profile(state) == PROFILE
    with pytest.raises(ValueError, match="not trained"):
        require_input_profile({"input_profiles": ["workflow-health-v1"]}, state, allow_unrecorded=True)
    with pytest.raises(ValueError, match="no recorded saved-world"):
        require_input_profile({}, state, allow_unrecorded=True)
    assert require_input_profile({"input_profiles": [PROFILE]}, state) == PROFILE
    state["observation_digest"]["work_branches"] = {}
    with pytest.raises(ValueError, match="disguised"):
        input_profile(state)


@pytest.mark.parametrize("path", ["/tmp/test-world", "/home/djsm/.local/share/factorio-rl/deterministic",
                                  "data/laya-saved-world/../../saves", "data/laya-saved-world"])
def test_root_guard_rejects_non_owned_runtime_and_traversal(path):
    with pytest.raises(SavedWorldError, match="dedicated children"):
        owned_root(Path(path))


def test_small_menu_retains_all_legal_families_and_seeded_site_diversity():
    candidates = [{"family": family, "option_id": f"{family}.{i}"}
                  for family, count in [("mine", 50), ("smelt", 4), ("expand", 2), ("assemble", 8)]
                  for i in range(count)]
    menu = bounded_menu(candidates, 12)
    assert {c["family"] for c in menu} == {"mine", "smelt", "expand", "assemble"}
    assert len(menu) == len({c["option_id"] for c in menu}) == 10
    assert menu == bounded_menu(candidates, 12)
    assert menu != bounded_menu(candidates, 13)


def test_compiler_produces_ghost_intents_with_horizontal_seed_and_long_arm_expansion():
    candidates = compile_candidates(facts())
    assert {c["family"] for c in candidates} == {"expand", "smelt", "assemble"}
    for candidate in candidates:
        for phase in candidate["plan"]["phases"]:
            for action in phase["actions"]:
                assert action["action_type"] == "place_ghost"
    assembly = [c for c in candidates if c["family"] == "assemble"]
    assert any(any(a["entity"] == "long-handed-inserter" for a in c["plan"]["phases"][0]["actions"]) for c in assembly)
    assert any(not any(a["entity"] == "long-handed-inserter" for a in c["plan"]["phases"][0]["actions"]) for c in assembly)


def test_batch_action_checks_match_draft7_after_input_changes() -> None:
    requester = {
        **ghost("requester-chest", 0.5, 0.5),
        "logistic_requests": [{"name": "iron-plate", "count": 1}],
    }
    belt = {**ghost("underground-belt", 2.5, 0.5), "underground_type": "input"}
    plan = {"phases": [{"name": "feed", "actions": [requester, belt]}]}
    validate = build_plan_batch_validator()
    validate(plan)
    validate(copy.deepcopy(plan))

    for field, replacement in (
        ("logistic_requests", [{"name": "iron-plate", "count": True}]),
        ("logistic_requests", ({"name": "iron-plate", "count": 1},)),
        ("position", {"x": False, "y": 0.5}),
        ("position", belt["position"]),
        ("entity", "burner-inserter"),
    ):
        modified = copy.deepcopy(plan)
        modified["phases"][0]["actions"][0][field] = replacement
        with pytest.raises(ValueError) as original:
            validate_build_plan(modified)
        with pytest.raises(ValueError) as batched:
            validate(modified)
        assert str(batched.value) == str(original.value)
        validate(plan)


def test_measured_flow_uses_engine_counters_not_inventory_or_elapsed_wall_time():
    before = facts()
    after = copy.deepcopy(before)
    after["tick"] += 600
    after["production"]["iron-plate"] += 7
    after["consumption"]["iron-ore"] += 9
    after["networks"]["1"]["items"]["iron-plate"] = 999  # Transfer is not production.
    result = measured_outcome(before, after)
    assert result["production"]["iron-plate"] == {"count": 7, "per_second": .7}
    assert result["consumption"]["iron-ore"] == {"count": 9, "per_second": .9}
    after["production"]["iron-plate"] = 0
    with pytest.raises(SavedWorldError, match="counters reset"):
        measured_outcome(before, after)
    with pytest.raises(SavedWorldError, match="positive"):
        measured_outcome(before, before)


@pytest.mark.parametrize("mutation", ["surface", "force", "direct", "grant", "unknown"])
def test_execute_refuses_scope_substitution_and_unpresented_or_direct_actions(mutation):
    adapter = object.__new__(SavedWorldAdapter)
    candidate = compile_candidates(facts())[0]
    selected = candidate["option_id"]
    if mutation in {"surface", "force"}:
        candidate["plan"][mutation] = "real-other"
    elif mutation == "direct":
        candidate["plan"]["phases"][0]["actions"][0]["action_type"] = "place_entity"
    elif mutation == "grant":
        candidate["plan"]["phases"][0]["actions"][0]["infinity_filter"] = "iron-plate"
    else:
        selected = "absent"
    adapter.query = lambda *a, **kw: pytest.fail("invalid selection reached live queries")
    with pytest.raises(SavedWorldError):
        adapter.execute(selected, [candidate])


def test_fresh_funding_rejection_never_reaches_executor(tmp_path):
    adapter = object.__new__(SavedWorldAdapter)
    adapter.root = tmp_path
    candidate = compile_candidates(facts())[0]
    adapter.query = lambda candidates=None: ({"validations": {candidate["option_id"]: {"reason": "item_shortfall:roboport"}}}
                                             if candidates else facts())
    class Bridge:
        def build_layout(self, *a, **kw):
            pytest.fail("unfunded plan reached executor")
    adapter.bridge = Bridge()
    with pytest.raises(SavedWorldError, match="became illegal"):
        adapter.execute(candidate["option_id"], [candidate])
    assert json.loads(next((tmp_path / "evidence").glob("transaction-*.json")).read_text())["status"] == "rejected"


def test_interrupted_submission_is_not_automatically_replayed(tmp_path):
    adapter = object.__new__(SavedWorldAdapter)
    adapter.root = tmp_path
    (tmp_path / "evidence").mkdir()
    (tmp_path / "evidence/transaction-test.json").write_text('{"status":"pending"}')
    with pytest.raises(SavedWorldError, match="needs review"):
        adapter.reconcile()


def test_cli_profile_gate_runs_before_connection_or_pending_configuration(monkeypatch, tmp_path):
    from tools import run_laya_saved_world
    checkpoint = tmp_path / "checkpoint"
    checkpoint.mkdir()
    (checkpoint / "rl_agent_config.json").write_text('{"input_profiles":["workflow-health-v1"]}')
    def forbidden(*args, **kwargs):
        pytest.fail("incompatible checkpoint reached live adapter")
    monkeypatch.setattr(run_laya_saved_world, "SavedWorldAdapter", forbidden)
    with pytest.raises(ValueError, match="not trained"):
        run_laya_saved_world.main(["run", "--root", "data/laya-saved-world/profile-gate-test",
                                  "--checkpoint", str(checkpoint)])


def test_measured_feedback_enters_next_policy_state_without_inventing_capacity():
    before = facts()
    after = copy.deepcopy(before)
    after["tick"] += 600
    after["production"]["iron-plate"] += 7
    flow = measured_outcome(before, after)
    state = decision_state(after, [{"option_id": "wait.300", "family": "wait", "summary": "Wait", "wait_ticks": 300}],
                           "test", {"model_id": "test", "model_hash": "sha256:" + "0" * 64}, "Produce plates", measurement=flow)
    feedback = state["observation_digest"]["saved_world"]["measured_flow"]
    assert feedback["production_per_second"]["iron-plate"] == .7
    assert feedback["window_ticks"] == 600
    assert state["state_digest"]["production"]["rate_target"] is None


def test_quad_chest_inventory_settings_are_deferred_until_bot_construction():
    candidate = next(c for c in compile_candidates(facts()) if c["family"] == "assemble")
    original = copy.deepcopy(candidate["plan"])
    ghosts = submission_plan(original)
    assert all(set(a) <= {"action_type", "entity", "position", "direction"}
               for p in ghosts["phases"] for a in p["actions"])
    configs = configuration_actions(original)
    assert any(a.get("clear_inventory_limit") for a in configs)
    assert any(a.get("logistic_sections") for a in configs)
    assert any(a.get("recipe") for a in configs)
    assert all(a["action_type"] == "configure_entity" for a in configs)
    assert original == candidate["plan"]


@pytest.fixture
def saved_world_lua(monkeypatch, tmp_path):
    lupa = pytest.importorskip("lupa")
    lua = lupa.LuaRuntime()
    lua.execute("""
local force = {recipes={}, technologies={}, get_item_production_statistics=function()
  return {get_input_count=function() return 9 end, get_output_count=function() return 2 end}
end}
local network = {network_id=1, all_construction_robots=2, available_construction_robots=1, all_logistic_robots=1}
local port = {name='roboport', type='roboport', logistic_network=network, energy=100,
  position={x=120,y=0}, prototype={construction_radius=55,logistic_radius=25}}
local provider = {name='passive-provider-chest', type='logistic-container',
  position={x=119.5,y=0.5}, prototype={logistic_mode='passive-provider'},
  get_inventory=function() return {get_contents=function() return {['transport-belt']=3,inserter=1} end} end}
local belt = {type='transport-belt', items_to_place_this={{name='transport-belt',count=1}}}
local pending = {name='entity-ghost', type='entity-ghost', ghost_name='transport-belt',
  position={x=119.5,y=2.5}, ghost_prototype=belt}
terrain_queries = 0
entity_scans = 0
ghost_area_calls = 0
logistic_pos_calls = 0
local surface = {
  find_entities_filtered=function(filter)
    if filter.type=='resource' then
      terrain_queries = terrain_queries + 1
      return {}
    end
    assert(filter.force == force)
    entity_scans = entity_scans + 1
    assert(not filter.position and not filter.type, 'expected single-pass force entity scan')
    return {port, provider, pending}
  end,
  find_logistic_network_by_position=function() logistic_pos_calls = logistic_pos_calls + 1; return network end,
  find_logistic_networks_by_construction_area=function() ghost_area_calls = ghost_area_calls + 1; return {network} end,
  can_place_entity=function(spec) return spec.position.x ~= 120.5 end,
}
game = {tick=100, tick_paused=true, ticks_to_run=0, players={}, surfaces={nauvis=surface}, forces={player=force}}
defines = {entity_status={}, inventory={chest=1}, direction={north=0}}
script = {active_mods={}}
prototypes = {item={}, entity={['transport-belt']=belt,
  inserter={type='inserter', items_to_place_this={{name='inserter',count=1}}}}}
rcon = {print=function(value) reply=value end}
""")

    def from_lua(value):
        if lupa.lua_type(value) != "table":
            return value
        if 1 in value:
            return [from_lua(value[i]) for i in range(1, len(value) + 1)]
        return {key: from_lua(item) for key, item in value.items()}

    def write_file(name, content, append):
        assert not append
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)

    lua.globals().helpers = lua.table(
        json_to_table=lambda raw: lua.table_from(json.loads(raw), recursive=True),
        table_to_json=lambda value: json.dumps(from_lua(value)),
        write_file=write_file,
    )

    class LuaBridge:
        script_output = tmp_path

        def command(self, text):
            assert text.startswith("/sc ")
            lua.execute(text.removeprefix("/sc "))
            return lua.globals().reply

    adapter = object.__new__(SavedWorldAdapter)
    adapter.root = tmp_path
    adapter.manifest = {}
    adapter.lua_source = Path(laya_saved_world.__file__).with_suffix(".lua").read_text()
    adapter.bridge = LuaBridge()
    monkeypatch.setattr(laya_saved_world, "verify_instance", lambda *args, **kwargs: adapter.manifest)
    return adapter, lua.globals()


@pytest.mark.lua
def test_candidate_query_checks_scope_collision_and_exact_unreserved_stock(saved_world_lua):
    adapter, state = saved_world_lua
    right_edge = BOUNDS["x_max_exclusive"] - 2

    def candidate(option_id, *actions):
        return {"option_id": option_id, "network": "1", "plan": {"phases": [{"actions": actions}]}}

    edge_belt = ghost("transport-belt", right_edge - .5, .5)
    second_belt = ghost("transport-belt", 121.5, .5)
    result = adapter.query(candidates=[
        candidate("funded", edge_belt, second_belt, ghost("inserter", 122.5, .5)),
        candidate("outside", ghost("transport-belt", right_edge, .5)),
        candidate("blocked", ghost("transport-belt", 120.5, .5)),
        candidate("reserved", edge_belt, second_belt, ghost("transport-belt", 123.5, .5)),
    ])

    assert result == {"tick": 100, "validations": {
        "funded": {"bill": {"transport-belt": 2, "inserter": 1}},
        "outside": {"reason": "scope"},
        "blocked": {"reason": "collision"},
        "reserved": {"reason": "item_shortfall:transport-belt"},
    }}
    assert state.terrain_queries > 0
    assert state.entity_scans == 1
    assert state.ghost_area_calls == 0
    assert state.logistic_pos_calls == 0


@pytest.mark.lua
def test_operations_query_reports_factory_facts_without_surveying_terrain(saved_world_lua):
    adapter, state = saved_world_lua
    result = adapter.query_operations()

    assert result["observation_scope"] == "deterministic_operations"
    assert "resources" not in result
    assert "quad_centers" not in result
    assert state.terrain_queries == 0
    assert state.entity_scans == 1
    assert state.ghost_area_calls == 0
    assert state.logistic_pos_calls == 0
    assert result["pending_ghosts"] == 1
    assert result["networks"]["1"]["reserved"] == {"transport-belt": 1}
    assert result["production"]["iron-ore"] == 9


@pytest.mark.lua
def test_saved_world_lua_caches_catalog_sig_in_storage_and_hoists_verify(tmp_path: Path, monkeypatch):
    lupa = pytest.importorskip("lupa")
    lua = lupa.LuaRuntime()
    lua.execute("""
storage = {}
recipe_pairs_scans = 0
local recipes_backing = {
  ['iron-plate'] = {enabled=true, productivity_bonus=0, ingredients={{name='iron-ore',type='item',amount=1}},
    products={{name='iron-plate',type='item',amount=1}}, energy=3.2, categories={'smelting'}},
}
local recipes_proxy = setmetatable({}, {
  __pairs = function()
    recipe_pairs_scans = recipe_pairs_scans + 1
    return next, recipes_backing, nil
  end,
  __index = recipes_backing,
})
local tech_state = {researched=false, level=1}
local force = {
  name='player',
  recipes=recipes_proxy,
  technologies={automation=tech_state},
  get_item_production_statistics=function()
    return {get_input_count=function() return 1 end, get_output_count=function() return 0 end}
  end,
}
local surface = {find_entities_filtered=function() return {} end}
game = {tick=10, tick_paused=true, ticks_to_run=0, players={}, surfaces={nauvis=surface}, forces={player=force}}
defines = {entity_status={}, inventory={chest=1, crafter_input=2}, direction={north=0}}
script = {active_mods={base='2.0.77'}}
prototypes = {item={['iron-plate']={}}, entity={}}
rcon = {print=function(value) reply=value end}
_G._tech_state = tech_state
""")

    def from_lua(value):
        if lupa.lua_type(value) != "table":
            return value
        if 1 in value:
            return [from_lua(value[i]) for i in range(1, len(value) + 1)]
        return {key: from_lua(item) for key, item in value.items()}

    root = tmp_path / "world"
    server = root / "server"
    script_out = server / "script-output"
    script_out.mkdir(parents=True)

    def write_file(name, content, append):
        assert not append
        path = script_out / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)

    lua.globals().helpers = lua.table(
        json_to_table=lambda raw: lua.table_from(json.loads(raw), recursive=True),
        table_to_json=lambda value: json.dumps(from_lua(value)),
        write_file=write_file,
    )

    manifest = {"rcon_port": 27015, "surface": "nauvis", "force": "player"}
    (root / "manifest.json").write_text(json.dumps(manifest))
    (server / "rcon-password").write_text("secret")
    verify_calls: list[Path] = []
    monkeypatch.setattr(laya_saved_world, "owned_root", lambda p: Path(p).resolve())
    monkeypatch.setattr(
        laya_saved_world, "verify_instance",
        lambda p, **_k: verify_calls.append(p) or manifest,
    )

    class LuaBridge:
        script_output = script_out

        def command(self, text):
            if text.startswith("/sc "):
                lua.execute(text.removeprefix("/sc "))
                return lua.globals().reply
            return ""

    monkeypatch.setattr(laya_saved_world, "GameBridge", lambda *a, **k: LuaBridge())
    adapter = SavedWorldAdapter(root)
    assert len(verify_calls) == 1

    first = adapter.query_operations()
    second = adapter.query_operations()
    assert len(verify_calls) == 1
    assert first["tick"] == second["tick"] == 10
    assert lua.globals().recipe_pairs_scans == 2  # sig + full observation on miss; 0 scans on hit
    lua.execute("_G._tech_state.researched = true; _G._tech_state.level = 2")
    adapter.query_operations()
    assert lua.globals().recipe_pairs_scans == 3  # recomputes sig when research advances
    assert len(verify_calls) == 1


@pytest.mark.lua
def test_demand_query_expands_enabled_recipes_and_measures_fluid_recipe_items():
    import shutil
    import subprocess

    lua = shutil.which("lua")
    if lua is None:
        pytest.skip("Lua interpreter required for saved-world observation")
    source = Path("training/laya_saved_world.lua").read_text()
    fixture = """
local function recipe(name, ingredient, kind, enabled)
  return {enabled=enabled, ingredients={{name=ingredient,amount=1,type=kind}},
    products={{name=name,amount=1,type='item'}}, energy=.5, categories={'crafting'}}
end
request={extra_recipes={'audit-product','plastic-bar','disabled-product','unknown-product'},
  bounds={x_min=0,x_max_exclusive=0,y_min=0,y_max_exclusive=0}}
local recipes={['audit-product']=recipe('audit-product','audit-input','item',true),
  ['audit-input']=recipe('audit-input','audit-input','item',true),
  ['plastic-bar']=recipe('plastic-bar','petroleum-gas','fluid',true),
  ['disabled-product']=recipe('disabled-product','audit-input','item',false)}
local stats={get_input_count=function(name) return name=='plastic-bar' and 9 or 3 end,
  get_output_count=function() return 2 end}
local surface={find_entities_filtered=function() return {} end}
game={tick=100,tick_paused=true,ticks_to_run=0,surfaces={nauvis=surface},players={},
  forces={player={recipes=recipes,technologies={},get_item_production_statistics=function() return stats end}}}
defines={entity_status={}}; script={active_mods={}}
prototypes={entity={},item={['audit-product']={},['audit-input']={},['plastic-bar']={},['disabled-product']={}}}
"""
    assertions = """
assert(facts.recipes['audit-product'] and facts.recipes['audit-input'])
assert(facts.enabled_recipes['plastic-bar'] and not facts.recipes['plastic-bar'])
assert(not facts.enabled_recipes['disabled-product'] and not facts.enabled_recipes['unknown-product'])
assert(facts.production['plastic-bar']==9 and facts.consumption['plastic-bar']==2)
assert(facts.production['audit-input']==3)
"""
    result = subprocess.run([lua, "-"], input=fixture + "\nlocal facts=(function()\n" + source +
                            "\nend)()\n" + assertions, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
