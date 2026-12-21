# Path: tests/test_steel_seed_refeed_logistic_coverage.py | Purpose: Guard ops_steel_seed_refeed_logistic_coverage: the starvation refeed commissions only a covered requester and proves delivery from the feed.
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab
from orchestrator import live_base
from orchestrator import steel_seed_recovery as recovery
from orchestrator.operation_session import DeterministicSession
from orchestrator.session_config import OperationSessionConfig, use_session_config
from planners.plan_validation import entity_footprint_tiles
from planners.steel_bootstrap import steel_seed
from training.laya_clean_runner import ROOT, Settings
from training.laya_variants import apply, load_variant

pytestmark = pytest.mark.deterministic

LIVE = SimpleNamespace(command=lambda *_a: pytest.fail("unexpected raw RCON"))
VARIANTS = ROOT / "docs/rl/laya_variants"
S99615_CHEST = (28.5, 3.5)  # W8 C0-w8_frontier-s99615: 25.5 tiles from each port, no network, 0 iron.
ALTERNATIVE = (28.5, 5.5)  # Same furnace face, inside the network.


def _seed():
    return {**steel_seed((18.5, 4.5), "east", mined=True, pole_side=1), "surface": "nauvis", "force": "player"}


def _feed(chest=S99615_CHEST):
    return {"surface": "nauvis", "force": "player", "phases": [{"name": "steel_seed_iron_refeed", "actions": [
        {"action_type": "place_ghost", "entity": "inserter", "position": {"x": chest[0] - 1, "y": chest[1]},
         "direction": "east"},
        {"action_type": "place_ghost", "entity": "requester-chest", "position": {"x": chest[0], "y": chest[1]},
         "logistic_request": {"name": "iron-plate", "count": 100}}]}]}


def _stacks(count):
    return [{"name": "iron-plate", "count": count}] if count else {}


def _health(world, plan):
    """plan_entity_health rows: the last electric furnace is the steel furnace, the drill is exhausted."""
    rows = []
    actions = [a for p in plan["phases"] for a in p["actions"]]
    steel = [a for a in actions if a["entity"] == "electric-furnace"][-1:]
    for action in actions:
        row = {"expected": {"name": action["entity"], "position": action["position"]}, "found": True,
               "status": "working", "reads": {"lifetime_crafts": "value"}, "lifetime_crafts": 0}
        if action["entity"] == "electric-mining-drill":
            row.update(status="no_minable_resources", resources_in_mining_area=[])
            row["reads"].update(resources_in_mining_area="value", mining_area="value", mining_target="absent")
        elif action in steel:
            row.update(status=world["furnace_status"], lifetime_crafts=world["crafts"], input=_stacks(world["buffer"]))
            row["reads"].update(input="value", recipe="value")
            row["recipe"] = "steel-plate"
        elif action["entity"] == "requester-chest":
            row.update(contents=_stacks(world["chest_iron"]), reads={"contents": "value"})
        elif action["entity"] == "inserter":
            row["hand"] = {"count": 0}
        rows.append(row)
    return {"tick": world["tick"], "entities": rows}


@pytest.fixture
def world(monkeypatch, tmp_path):
    book = SimpleNamespace(path=tmp_path / "laya-run.json")
    book.path.with_suffix(".steel-seed.json").write_text(json.dumps(_seed()))
    state = {"networks": {ALTERNATIVE: "7"}, "coverage_reads": [], "states": {}, "requested": 0,
             "crafts": 772, "buffer": 4, "furnace_status": "item_ingredient_shortage", "chest_iron": 0,
             "tick": 650_000, "submitted": [], "covered": []}

    def covering(_c, _s, _f, positions):
        state["coverage_reads"].append([tuple(p) for p in positions])
        return tuple(state["networks"].get(tuple(p)) for p in positions)

    def submit(_c, _b, _s, plan, owner, _e, **_kw):
        state["submitted"].append((owner, plan))
        for action in (a for p in plan["phases"] for a in p["actions"]):
            if action["action_type"] == "configure_entity":
                state["requested"] = action["logistic_request"]["count"]

    def cover(_c, _b, _s, _f, positions, _e, *, reserved_tiles):
        state["covered"].append((positions, reserved_tiles))
        return True

    seed_tiles = {tile for p in _seed()["phases"] for a in p["actions"] for tile in entity_footprint_tiles(a)}
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", book)
    monkeypatch.setattr(ab, "_submit", submit)
    monkeypatch.setattr(ab, "ensure_logistic_coverage", cover)
    monkeypatch.setattr(live_base, "logistic_networks_covering", covering)
    monkeypatch.setattr(live_base, "plan_entity_health", lambda _c, _s, _f, plan: _health(state, plan))
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *_a: set(seed_tiles))
    monkeypatch.setattr(live_base, "construction_entity_states",
                        lambda _c, _s, _f, targets: {t: state["states"].get(t[0], "installed") for t in targets})
    monkeypatch.setattr(live_base, "requester_request_count", lambda *_a: state["requested"])
    monkeypatch.setattr(recovery, "_stocked_requester", lambda *_a: True)
    monkeypatch.setattr(recovery.operation_facts, "record", lambda *_a, **_k: None)
    return SimpleNamespace(state=state, sidecar=ab._steel_seed_refeed_sidecar(book), lines=[])


def _pass(world, **levers):
    ab._STEEL_SEED_REFEED_CHECKED_AT[0] = float("-inf")
    config = OperationSessionConfig(steel_seed_starvation_refeed=True, **levers)
    with use_session_config(config):
        ab._refeed_starved_steel_seed(LIVE, None, "nauvis", "player", world.lines.append)
    return json.loads(world.sidecar.read_text()) if world.sidecar.exists() else {}


def _submitted(world, chest=S99615_CHEST):
    feed = _feed(chest)
    world.sidecar.write_text(json.dumps({"evidence": "exhausted", "plan": feed, "plan_sha256": recovery._hash(feed),
                                         "observed": {"crafts": 772}, "submitted": True, "version": 1}))


def _chest(plan):
    return next(a["position"] for p in plan["phases"] for a in p["actions"] if a["entity"] == "requester-chest")


COVERAGE = {"steel_seed_refeed_logistic_coverage": True}


def test_lever_is_default_off_and_wired_as_one_factor_over_w8_frontier():
    assert OperationSessionConfig().steel_seed_refeed_logistic_coverage is False
    assert Settings().ops_steel_seed_refeed_logistic_coverage is False
    assert DeterministicSession.steel_seed_refeed_logistic_coverage_enabled is False
    session = DeterministicSession.__new__(DeterministicSession)
    session.steel_seed_refeed_logistic_coverage_enabled = True
    assert session.config.steel_seed_refeed_logistic_coverage is True
    runner = (ROOT / "training/laya_ops_runner.py").read_text()
    assert ('("ops_steel_seed_refeed_logistic_coverage", settings.ops_steel_seed_refeed_logistic_coverage)'
            in runner)
    w8 = load_variant(VARIANTS / "ops-steel-w8-frontier.json")["settings"]
    single = load_variant(VARIANTS / "ops-steel-w8-steel-seed-refeed-logistic-coverage.json")
    assert single["settings"] == {**w8, "ops_steel_seed_refeed_logistic_coverage": True}
    assert apply(single)[0].ops_steel_seed_refeed_logistic_coverage is True


def test_uncovered_first_intake_yields_to_a_covered_alternative(world):
    """Use the observed uncovered location and a synthetic clear, covered alternative."""
    record = recovery.plan_starved_seed_refeed(LIVE, "nauvis", "player", _seed(), world.sidecar,
                                               require_coverage=True)
    assert _chest(record["plan"]) == {"x": ALTERNATIVE[0], "y": ALTERNATIVE[1]}
    assert record["logistic_network"] == "7" and record["evidence"] == "exhausted"
    assert S99615_CHEST in world.state["coverage_reads"][0]  # One batched read of every intake.
    # The builder submits that covered feed through the funded path.
    _pass(world, **COVERAGE)
    [(owner, plan)] = world.state["submitted"]
    assert owner == "steel_seed_starvation_refeed" and _chest(plan) == {"x": 28.5, "y": 5.5}


def test_no_covered_intake_requests_coverage_before_submitting_the_feed(world):
    world.state["networks"] = {}
    with pytest.raises(recovery.SteelSeedRefeedCoverageWait) as wait:
        recovery.plan_starved_seed_refeed(LIVE, "nauvis", "player", _seed(), world.sidecar, require_coverage=True)
    assert wait.value.code == "steel_seed_refeed_coverage_wait" and list(S99615_CHEST) in wait.value.positions
    assert isinstance(wait.value, recovery.SteelSeedRecoveryWait)
    state = _pass(world, **COVERAGE)
    assert world.state["submitted"] == [] and not state.get("submitted")
    assert "(steel_seed_refeed_coverage_wait, ops_steel_seed_refeed_logistic_coverage)" in world.lines[-1]
    assert "no uncovered feed is commissioned" in world.lines[-1]
    [(positions, reserved)] = world.state["covered"]
    assert positions == [S99615_CHEST] and {(28, 3), (27, 3), (25, 4)} <= reserved
    world.state["networks"][S99615_CHEST] = "7"
    _pass(world, **COVERAGE)
    [(owner, plan)] = world.state["submitted"]
    assert owner == "steel_seed_starvation_refeed" and _chest(plan) == {"x": 28.5, "y": 3.5}


def test_submitted_uncovered_feed_is_kept_extended_into_coverage_and_not_configured(world, monkeypatch):
    _submitted(world)
    state = _pass(world, **COVERAGE)
    assert state["commission"] == "uncovered" and state["uncovered"] == list(S99615_CHEST)
    assert world.state["submitted"] == [] and world.state["requested"] == 0  # No configure, no removal.
    [(positions, reserved)] = world.state["covered"]
    assert positions == [S99615_CHEST] and {(28, 3), (27, 3), (25, 4), (28, 4)} <= reserved
    assert "paid requester at (28.5, 3.5)" in world.lines[-1] and "not configured" in world.lines[-1]
    # Coverage refused by stock: a typed wait, still no configuration or removal.
    def short(*_a, **_k):
        raise ab.MaterialShortage("roboport_bridge", {"roboport": 1}, {})
    monkeypatch.setattr(ab, "ensure_logistic_coverage", short)
    _pass(world, **COVERAGE)
    assert "awaits logistic coverage" in world.lines[-1] and world.state["submitted"] == []
    # Once the paid chest reads inside a network, it is configured as before.
    world.state["networks"][S99615_CHEST] = "7"
    state = _pass(world, **COVERAGE)
    assert state["commission"] == "configure" and world.state["requested"] == 100
    [(owner, _)] = world.state["submitted"]
    assert owner == "steel_seed_starvation_refeed_configure"


def test_pending_inserter_cannot_prove_delivery_from_a_stocked_requester(world):
    _submitted(world, ALTERNATIVE)
    world.state.update(requested=100, chest_iron=100, states={"inserter": "pending"})
    assert _pass(world, **COVERAGE)["commission"] == "constructing"
    world.state.update(crafts=775)
    state = _pass(world, **COVERAGE)
    assert "feed_iron" not in state and not state.get("delivery_observed")
    world.state["states"]["inserter"] = "installed"
    assert _pass(world, **COVERAGE)["configured"]["crafts"] == 775


def test_covered_happy_path_delivers_from_the_feed(world):
    _submitted(world, ALTERNATIVE)
    assert _pass(world, **COVERAGE)["commission"] == "configure"
    state = _pass(world, **COVERAGE)  # 4 buffered iron, starved: nothing left to craft from the buffer.
    assert state["configured"] == {"tick": 650_000, "crafts": 772, "buffered_crafts": 0}
    world.state.update(tick=655_000, chest_iron=92)  # s206152/s206155: covered chest held 92/96 iron.
    state = _pass(world, **COVERAGE)
    assert state["feed_iron"] == {"tick": 655_000, "count": 92, "crafts": 772} and not state.get("delivery_observed")
    world.state.update(tick=660_000, crafts=790, furnace_status="working")
    state = _pass(world, **COVERAGE)
    assert state["delivery_observed"] is True
    assert state["delivered"]["crafts"] == 790 and "772 -> 790" in world.lines[-1]
    reads = len(world.state["coverage_reads"])
    _pass(world, **COVERAGE)  # Delivered: no further reads.
    assert len(world.state["coverage_reads"]) == reads


def test_furnace_buffer_crafts_are_not_called_delivery(world):
    _submitted(world, ALTERNATIVE)
    world.state.update(buffer=9, furnace_status="working")  # One craft in progress, one more buffered.
    _pass(world, **COVERAGE)
    assert _pass(world, **COVERAGE)["configured"]["buffered_crafts"] == 2
    world.state.update(crafts=774, buffer=0, furnace_status="no_ingredients")
    assert _pass(world, **COVERAGE)["commission"] == "configured"  # Buffer crafts, empty feed.
    world.state.update(crafts=776)  # The seed's own source dribbled; the feed never held iron.
    state = _pass(world, **COVERAGE)
    assert not state.get("delivery_observed") and "feed_iron" not in state
    world.state.update(chest_iron=50)  # Iron arrives; the earlier dribble crafts still do not count.
    state = _pass(world, **COVERAGE)
    assert state["feed_iron"]["count"] == 50 and not state.get("delivery_observed")
    world.state.update(crafts=777, chest_iron=0)
    assert _pass(world, **COVERAGE)["delivery_observed"] is True


def test_lever_off_keeps_the_wave8_selection_configuration_and_delivery(world):
    record = recovery.plan_starved_seed_refeed(LIVE, "nauvis", "player", _seed(), world.sidecar)
    assert _chest(record["plan"]) == {"x": 28.5, "y": 3.5} and "logistic_network" not in record
    _submitted(world)
    assert _pass(world)["commission"] == "configure" and world.state["requested"] == 100
    assert _pass(world)["configured"] == {"tick": 650_000, "crafts": 772}
    world.state.update(crafts=773)  # Wave 8 behaviour: any craft after configuration is delivery.
    assert _pass(world)["delivery_observed"] is True
    assert world.state["coverage_reads"] == [] and world.state["covered"] == []
    assert [a["action_type"] for a in recovery.starvation_refeed_retirement_actions(world.sidecar)] == [
        "remove_entity", "remove_entity"]


def test_smaller_seed_request_is_persisted_and_legacy_retries_keep_their_count(world):
    _pass(world, steel_refeed_buffer=True, **COVERAGE)
    assert _pass(world, **COVERAGE)["commission"] == "configure"
    assert world.state["requested"] == 20
    _submitted(world, ALTERNATIVE)
    assert _pass(world, steel_refeed_buffer=True, **COVERAGE)["commission"] == "configure"
    assert world.state["requested"] == 100
