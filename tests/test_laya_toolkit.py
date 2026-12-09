# Path: tests/test_laya_toolkit.py | Purpose: Verify bounded Laya choice, execution, and restoration in disposable worlds.

from __future__ import annotations

import copy
from collections import Counter

import pytest

from orchestrator.laya_state import measure_request
from tests.support.laya_workflow import Bridge, _candidates, _state_builder
from training.candidates.connected_workflow import connected_workflow_candidates
from training.laya_branch_decisions import BranchDecisionError, prepare_serve_goal, resolve_serve_goal
from training.laya_feature_baseline import option_vector
from training.laya_repair import restoration_candidates
from training.laya_supply_evidence import project_supply_evidence
from training.laya_toolkit import LayaToolkit, LayaToolkitError, StaleLayaOption
from training.laya_work_graph import (
    Blocker, CompletionMeasurement, CompletionTarget, WorkBranch, WorkGraph,
    reconcile_work_graph,
)
from training.laya_workflow import LayaWorkflowDirector
from training.scenarios.connected_workflow import generate_connected_workflow_scenario
from training.scenarios.furnace_refining import generate_furnace_refining_scenario
from training.scenarios.mining_delivery import generate_mining_delivery_scenario


def test_candidate_handler_revalidates_exact_plan_and_scope_before_execution() -> None:
    scenario = generate_mining_delivery_scenario(7)
    bridge = Bridge(scenario)
    toolkit = LayaToolkit(bridge, scenario, sleeper=lambda _seconds: None)
    toolkit.bind_episode("episode-test")
    candidates = toolkit.candidate_options(bridge.report)
    selected = candidates[1]

    result = selected.handler()

    assert result.kind == "execute"
    assert bridge.executions[0][0] == "episode-test"
    assert selected.option.plan_hash == selected.candidate["plan_hash"]
    assert bridge.executions[0][2]["surface"] == scenario["environment"]["surface_name"]


def test_candidate_handler_rejects_objective_drift_as_stale() -> None:
    scenario = generate_mining_delivery_scenario(8)
    bridge = Bridge(scenario)
    toolkit = LayaToolkit(bridge, scenario, sleeper=lambda _seconds: None)
    toolkit.bind_episode("episode-test")
    selected = toolkit.candidate_options(bridge.report)[0]
    bridge.report["objective"]["target_rate_per_tick"] *= 2

    with pytest.raises(StaleLayaOption, match="changed"):
        selected.handler()
    assert bridge.executions == []


def test_selection_cannot_change_bound_signature_or_scope() -> None:
    scenario = generate_mining_delivery_scenario(9)
    bridge = Bridge(scenario)
    toolkit = LayaToolkit(bridge, scenario, sleeper=lambda _seconds: None)
    toolkit.bind_episode("episode-test")
    options = toolkit.candidate_options(bridge.report)
    selected = options[0].state_option()
    selected["scope"] = {**selected["scope"], "force": "player"}

    with pytest.raises(LayaToolkitError, match="scope"):
        toolkit.resolve_selection({"selected_option": selected}, options)


def test_wait_duration_is_model_selected_from_safe_bounds() -> None:
    scenario = generate_mining_delivery_scenario(10)
    for speed in (1.0, 4.0):
        bridge = Bridge(scenario)
        bridge.report["tick"] = 100
        waits = []

        def sleep(seconds):
            waits.append(seconds)
            bridge.report["tick"] += int(seconds * 60 * speed)

        toolkit = LayaToolkit(bridge, scenario, sleeper=sleep, game_speed=speed)
        toolkit.bind_episode("episode-test")
        options = toolkit.operation_options(bridge.report)
        selected = next(option for option in options if option.option.option_id == "wait.15s")

        result = selected.handler()

        # Waits are measured in game ticks; wall time scales with game speed.
        assert result.kind == "wait"
        assert 900 <= result.report["tick"] - 100 <= 900 + int(0.05 * 60 * speed) * len(waits)
        assert sum(waits) < 15.0 / speed + 1.0


def test_stepped_wait_advances_ticks_directly_without_sleeping() -> None:
    """Stepped mode must jump exactly the requested ticks with no wall-clock noise."""
    scenario = generate_mining_delivery_scenario(12)
    bridge = Bridge(scenario)
    bridge.report["tick"] = 100
    bridge.advance_calls: list[tuple[str, int]] = []

    def advance_ticks(episode_id, ticks):
        bridge.advance_calls.append((episode_id, ticks))
        bridge.report["tick"] += ticks

    bridge.advance_ticks = advance_ticks

    def sleep(_seconds):
        raise AssertionError("stepped mode must never sleep wall time")

    toolkit = LayaToolkit(bridge, scenario, sleeper=sleep, stepped=True)
    toolkit.bind_episode("episode-test")
    options = toolkit.operation_options(bridge.report)
    selected = next(option for option in options if option.option.option_id == "wait.15s")

    result = selected.handler()

    assert result.kind == "wait"
    assert bridge.advance_calls == [("episode-test", 900)]
    assert result.report["tick"] == 1000  # exact: no polling jitter is possible


def test_furnace_mechanics_are_exposed_as_choices_without_ranking() -> None:
    scenario = generate_furnace_refining_scenario(11)
    bridge = Bridge(scenario)
    toolkit = LayaToolkit(bridge, scenario, sleeper=lambda _seconds: None)
    toolkit.bind_episode("episode-test")

    options = toolkit.candidate_options(bridge.report)

    assert len(options) == 2
    assert {option.option.tool_id for option in options} == {"training.furnace_refining"}
    assert len({option.option.plan_hash for option in options}) == 2


def damaged_cell():
    scenario = generate_connected_workflow_scenario(5)
    candidate = next(c for c in connected_workflow_candidates(scenario) if c['variant_id']=='iron.fast')
    phase = candidate['plan']['phases'][0]
    counts = dict(Counter(a['entity'] for a in phase['actions']))
    counts['fast-inserter'] -= 1
    bridge = Bridge(scenario)
    bridge.report['metrics'].update(built_entities=copy.deepcopy(counts), live_entities_by_phase={phase['name']:counts})
    toolkit = LayaToolkit(bridge, scenario, sleeper=lambda _:None)
    toolkit.bind_episode('repair-test')
    return toolkit, bridge, candidate


def test_destroyed_cell_can_be_restored_despite_historical_execution():
    toolkit, bridge, candidate = damaged_cell()
    options = toolkit.serve_goal_options(bridge.report, ['iron','construction'], {candidate['plan_hash']})
    ids = {o.option.option_id for o in options}
    assert 'repair.iron.fast' in ids and 'serve.iron' not in ids
    assert 'serve.construction' in ids and 'wait.1s' in ids
    selected = next(o for o in options if o.option.option_id=='repair.iron.fast')
    assert selected.candidate['features']['entity_count'] == 1
    assert selected.candidate['features']['material_cost'] < candidate['features']['material_cost']
    assert selected.handler().kind == 'execute'
    assert bridge.executions[0][2] == candidate['plan']


def test_restoration_rechecks_survivors_and_refuses_stale_bill():
    toolkit, bridge, candidate = damaged_cell()
    selected = next(o for o in toolkit.serve_goal_options(bridge.report, ['iron'], {candidate['plan_hash']})
                    if o.option.option_id=='repair.iron.fast')
    bridge.report['metrics']['live_entities_by_phase']['connected_workflow.iron']['fast-inserter'] += 1
    with pytest.raises(StaleLayaOption): selected.handler()
    assert bridge.executions == []


@pytest.mark.parametrize('change', ['unknown','unexecuted','unexpected','no_budget','negative','inactive'])
def test_no_restoration_is_inferred_without_current_authorized_evidence(change):
    toolkit, bridge, candidate = damaged_cell()
    known = {candidate['plan_hash']}
    budget = toolkit._remaining_budget(bridge.report)
    owned = bridge.report['metrics']['live_entities_by_phase']
    if change=='unknown': del bridge.report['metrics']['live_entities_by_phase']
    if change=='unexecuted': known=set()
    if change=='unexpected': owned['connected_workflow.iron']['assembling-machine-2']=1
    if change=='no_budget': budget['fast-inserter']=0
    if change=='negative': owned['connected_workflow.iron']['fast-inserter']=-1
    if change=='inactive': bridge.report['status']='failed'
    assert restoration_candidates([candidate],bridge.report,known,budget) == []


def test_foreign_scope_cannot_compile_a_restoration():
    toolkit, bridge, candidate = damaged_cell()
    bridge.report['surface']='nauvis'
    with pytest.raises(ValueError):
        toolkit.serve_goal_options(bridge.report,['iron'],{candidate['plan_hash']})


def test_restoration_features_preserve_saved_set_five_vectors():
    option = {'option_id':'repair.iron.fast','features':{'material_cost':12,'repair':1}}
    plain = copy.deepcopy(option)
    plain['features']['repair'] = 0
    assert (option_vector(option,{},5) == option_vector(plain,{},5)).all()
    assert (option_vector(option,{},6) != option_vector(plain,{},6)).any()


def _graph() -> WorkGraph:
    return WorkGraph((
        WorkBranch("belts", "goal.transport", CompletionTarget("belt_per_s", 2, 60), requires=("gears",)),
        WorkBranch("gears", "goal.transport", CompletionTarget("gear_per_s", 1, 60), requires=("iron",)),
        WorkBranch("iron", "goal.transport", CompletionTarget("plate_per_s", 4, 60),
                   blocker=Blocker("mine has no power", "power_restored")),
        WorkBranch("construction", "goal.coverage", CompletionTarget("covered_tiles", 100)),
    ))


def _supply() -> dict:
    return project_supply_evidence(
        {
            "transport-belt": {"stock": 8, "production_rate": 0.5, "draw_rate": 1.0, "capacity_rate": 2.0},
            "iron-gear-wheel": {"stock": 4, "production_rate": 0.2, "draw_rate": 0.8, "capacity_rate": 1.0},
            "iron-plate": {"stock": 50, "production_rate": 1.0, "draw_rate": 3.0, "capacity_rate": 4.0},
        },
        committed_bills=[{"bill_id": "coverage", "requirements": {"transport-belt": 20}}],
        reservations=[{"bill_id": "coverage", "item": "transport-belt", "amount": 5}],
        recipes={
            "belt": {
                "output_item": "transport-belt", "output_amount": 2,
                "ingredients": {"iron-gear-wheel": 1, "iron-plate": 1},
                "provenance": "observed-recipe-catalog",
            },
            "gear": {
                "output_item": "iron-gear-wheel", "output_amount": 1,
                "ingredients": {"iron-plate": 2},
                "provenance": "observed-recipe-catalog",
            },
        },
    )


def _state() -> dict:
    return _state_builder({}, _candidates())


def test_blocked_chain_leaves_independent_peer_for_laya_to_choose() -> None:
    graph, supply = _graph(), _supply()
    state, options, evidence_hash = prepare_serve_goal(_state(), graph, supply)
    assert [option["option_id"] for option in options] == ["serve.construction"]
    assert state["observation_digest"]["item_supply"]["transport-belt"]["committed"] == 15
    assert state["observation_digest"]["item_supply"]["iron-plate"]["future_ingredients"] == 22.5
    assert resolve_serve_goal(graph, supply, evidence_hash=evidence_hash, option_id="serve.construction") == "construction"

    class Predictor:
        def predict(self, _state, questions):
            assert list(questions["serve_goal"]["criteria"]) == ["serve.construction"]
            return {"answers": {"serve_goal": {"choice": "serve.construction", "confidence": 0.95}}}

    selected = LayaWorkflowDirector(Predictor()).decide("serve_goal", state, options)
    assert selected["selected_option"]["option_id"] == "serve.construction"
    # The request is bounded before any real checkpoint gains this decision kind.
    measure_request(state, {"serve_goal": selected["question"]})


def test_measured_progress_opens_next_branch_and_stale_choice_is_rejected() -> None:
    graph, supply = _graph(), _supply()
    _, _, old_hash = prepare_serve_goal(_state(), graph, supply)
    graph = reconcile_work_graph(graph, {}, blockers={"iron": None})
    state, options, fresh_hash = prepare_serve_goal(_state(), graph, supply)
    assert [option["option_id"] for option in options] == ["serve.construction", "serve.iron"]
    assert state["provenance"]["state_snapshot_hash"].startswith("sha256:")
    with pytest.raises(BranchDecisionError, match="changed"):
        resolve_serve_goal(graph, supply, evidence_hash=old_hash, option_id="serve.construction")
    graph = reconcile_work_graph(graph, {"iron": CompletionMeasurement("plate_per_s", 4, 60)})
    _, options, _ = prepare_serve_goal(_state(), graph, supply)
    assert [option["option_id"] for option in options] == ["serve.construction", "serve.gears"]


def test_unbounded_or_non_disposable_projection_fails_closed() -> None:
    graph, supply = _graph(), _supply()
    with pytest.raises(BranchDecisionError, match="bounded"):
        prepare_serve_goal(_state(), graph, supply, max_items=2)
    state = _state()
    state["run"]["runtime"] = "real_nauvis"
    with pytest.raises(BranchDecisionError, match="disposable"):
        prepare_serve_goal(state, graph, supply)
