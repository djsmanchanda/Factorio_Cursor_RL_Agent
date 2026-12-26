# Path: tests/test_wave8_frontier_fixes.py | Purpose: Focused regressions for the Wave 8 levers (steel refeed commissioning, unchanged-failure priority, trunk spine poles, science drop tiles, uncovered refinery outlet).
from __future__ import annotations

import json
from dataclasses import fields
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab
from orchestrator import construction_coverage as cc
from orchestrator import dedicated_science as ds
from orchestrator import foundation_plate_trunks as trunks
from orchestrator import live_base, pole_obstruction, stage_extraction
from orchestrator import steel_seed_recovery as recovery
from orchestrator.laya_knowledge import load_guideline_context
from orchestrator.operation_session import DeterministicSession
from orchestrator.session_config import OperationSessionConfig, use_session_config
from orchestrator.work_state import WorkStateSignal
from planners.steel_bootstrap import steel_seed
from training.laya_clean_runner import ROOT, Settings
from training.laya_guided_policy import GuidedPolicy, load_preferences
from training.laya_ops_runner import suppress_unchanged_failure_priority
from training.laya_variants import apply, load_variant

pytestmark = pytest.mark.deterministic

LEVERS = ("trunk_head_pole_clear_or_reserve", "science_avoid_drill_drop_tiles",
          "refinery_cutover_and_provider_guard")
LIVE = SimpleNamespace(command=lambda *_a: pytest.fail("unexpected raw RCON"))
VARIANTS = ROOT / "docs/rl/laya_variants"


def test_wave8_levers_are_default_off_and_wired_through_every_layer():
    config = OperationSessionConfig()
    settings = Settings()
    assert not settings.ops_priority_respects_unchanged_failure
    for lever in LEVERS:
        assert getattr(config, lever) is False and getattr(settings, "ops_" + lever) is False
        assert getattr(DeterministicSession, lever + "_enabled") is False
    session = DeterministicSession.__new__(DeterministicSession)
    for lever in LEVERS:
        setattr(session, lever + "_enabled", True)
    assert all(getattr(session.config, lever) for lever in LEVERS)
    runner = (ROOT / "training/laya_ops_runner.py").read_text()
    for lever in ("priority_respects_unchanged_failure", *LEVERS):
        assert f'("ops_{lever}", settings.ops_{lever})' in runner  # LEVER: armed line
    w7 = load_variant(VARIANTS / "ops-steel-w7-frontier.json")["settings"]
    w8 = load_variant(VARIANTS / "ops-steel-w8-frontier.json")["settings"]
    new = {"ops_priority_respects_unchanged_failure", *("ops_" + lever for lever in LEVERS)}
    assert w8 == {**w7, **dict.fromkeys(new, True)}
    finite = load_variant(VARIANTS / "ops-steel-seed-starvation-refeed.json")["settings"]
    finite.pop("ops_steel_seed_starvation_refeed")
    for flag in new:
        single = load_variant(VARIANTS / f"ops-steel-{flag[4:].replace('_', '-')}.json")
        assert single["settings"] == {**finite, flag: True}
        apply(single)
    assert {f.name for f in fields(Settings)} >= new


# --- Fix 1: repaired ops_steel_seed_starvation_refeed (W7: +0/+18/+0/+14/+0 steel) ----------------------

def _seed():
    return {**steel_seed((18.5, 4.5), "east", mined=True, pole_side=1), "surface": "nauvis", "force": "player"}


def _health(plan, tick, crafts):
    rows = []
    for action in (a for p in plan["phases"] for a in p["actions"]):
        rows.append({"expected": {"name": action["entity"], "position": action["position"]}, "found": True,
                     "status": "working", "reads": {"lifetime_crafts": "value"}, "lifetime_crafts": 0})
    [r for r in rows if r["expected"]["name"] == "electric-furnace"][-1]["lifetime_crafts"] = crafts
    return {"tick": tick, "entities": rows}


def _w7_feed():
    """The exact W7 s206152 sidecar plan: both actions are ghosts and the chest carries the request."""
    return {"surface": "nauvis", "force": "player", "phases": [{"name": "steel_seed_iron_refeed", "actions": [
        {"action_type": "place_ghost", "direction": "east", "entity": "inserter", "position": {"x": 27.5, "y": 4.5}},
        {"action_type": "place_ghost", "entity": "requester-chest", "position": {"x": 28.5, "y": 4.5},
         "logistic_request": {"name": "iron-plate", "count": 100}}]}]}


class _Executor:
    """Bridge whose build_layout applies configure_entity requests like layout_executor.lua."""

    script_output = None

    def __init__(self, world, reports):
        self.world, self.plans, self.reports = world, [], reports

    def build_layout(self, _authorization, plan):
        self.plans.append(plan)
        configured = 0
        for action in (a for p in plan["phases"] for a in p["actions"]):
            if action["action_type"] == "configure_entity" and action["entity"] == "requester-chest":
                assert self.world["states"]["requester-chest"] == "installed", "configure on a ghost"
                self.world["requested"] = action["logistic_request"]["count"]
                configured += 1
        report = self.reports / f"report-{len(self.plans)}.json"
        report.write_text(json.dumps({"ok": True, "attempted_placements": 0, "succeeded_placements": 0,
                                      "configured": configured}))
        return str(report)


@pytest.fixture
def refeed(monkeypatch, tmp_path):
    book = SimpleNamespace(path=tmp_path / "laya-run.json")
    book.path.with_suffix(".steel-seed.json").write_text(json.dumps(_seed()))
    sidecar = ab._steel_seed_refeed_sidecar(book)
    feed = _w7_feed()
    sidecar.write_text(json.dumps({"evidence": "exhausted", "plan": feed, "plan_sha256": recovery._hash(feed),
                                   "observed": {"crafts": 772}, "submitted": True, "version": 1}))
    world = {"states": {"inserter": "installed", "requester-chest": "installed"}, "requested": 0, "crafts": 772,
             "tick": 650_000}
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", book)
    monkeypatch.setattr(live_base, "construction_entity_states",
                        lambda _c, _s, _f, targets: {t: world["states"][t[0]] for t in targets})
    monkeypatch.setattr(live_base, "requester_request_count",
                        lambda _c, _s, _f, pos, item: world["requested"] if pos == (28.5, 4.5) else None)
    monkeypatch.setattr(live_base, "plan_entity_health",
                        lambda _c, _s, _f, plan: _health(plan, world["tick"], world["crafts"]))
    monkeypatch.setattr(recovery.operation_facts, "record", lambda *_a, **_k: None)
    # The real construction_coverage._submit runs; only its live I/O boundaries are stubbed.
    monkeypatch.setattr(cc, "clear_plan_clutter", lambda *_a: None)
    monkeypatch.setattr(cc, "relocate_obstructing_poles", lambda *_a, **_k: 0)
    monkeypatch.setattr(cc, "assert_affordable", lambda *_a, **_k: None)
    monkeypatch.setattr(cc, "active_material_ledger", lambda: None)
    return SimpleNamespace(world=world, sidecar=sidecar, feed=feed, bridge=_Executor(world, tmp_path))


def _pass(refeed, lines):
    ab._STEEL_SEED_REFEED_CHECKED_AT[0] = float("-inf")
    with use_session_config(OperationSessionConfig(steel_seed_starvation_refeed=True)):
        ab._refeed_starved_steel_seed(LIVE, refeed.bridge, "nauvis", "player", lines.append)
    return json.loads(refeed.sidecar.read_text())


def test_submitted_feed_writes_its_request_to_the_built_chest_through_construction_coverage(refeed):
    lines = []
    state = _pass(refeed, lines)
    # W7 stopped here: "submitted" silenced recovery while the rebuilt chest requested nothing.
    [plan] = refeed.bridge.plans
    assert plan["phases"][0]["actions"] == [{
        "action_type": "configure_entity", "entity": "requester-chest", "position": {"x": 28.5, "y": 4.5},
        "logistic_request": {"name": "iron-plate", "count": 100}}]
    assert refeed.world["requested"] == 100 and state["commission"] == "configure"
    assert "STEEL SEED STARVATION REFEED CONFIGURED" in lines[-1] and "requested 0" in lines[-1]
    state = _pass(refeed, lines)
    assert state["configured"] == {"tick": 650_000, "crafts": 772} and len(refeed.bridge.plans) == 1
    refeed.world.update(tick=660_000, crafts=790)
    state = _pass(refeed, lines)
    assert state["delivery_observed"] is True and "772 -> 790" in lines[-1]
    _pass(refeed, lines)  # Delivered: no further reads or plans.
    assert len(refeed.bridge.plans) == 1
    assert [a["action_type"] for a in recovery.starvation_refeed_retirement_actions(refeed.sidecar)] == [
        "remove_entity", "remove_entity"]


def test_an_unbuilt_or_lost_feed_keeps_recovery_open(refeed, monkeypatch):
    lines, submitted = [], []
    refeed.world["states"]["requester-chest"] = "pending"
    _pass(refeed, lines)
    assert lines == ["  STEEL SEED STARVATION REFEED WAIT: starvation feed is constructing"]
    _pass(refeed, lines)
    assert len(lines) == 1  # One line per state change.
    refeed.world["states"]["inserter"] = "unplaced"
    monkeypatch.setattr(ab, "_submit", lambda _c, _b, _s, plan, name, _e, **kw: submitted.append(
        (plan, name, kw["require_funded"])))
    _pass(refeed, lines)
    assert submitted == [(refeed.feed, "steel_seed_starvation_refeed", True)]
    refeed.world["states"] = {"inserter": "installed", "requester-chest": "installed"}
    monkeypatch.setattr(ab, "_submit", cc._submit)
    assert _pass(refeed, lines)["commission"] == "configure" and refeed.world["requested"] == 100


def test_commission_is_inert_without_a_submission_or_the_lever(refeed):
    refeed.sidecar.write_text(json.dumps({"sample": {"tick": 1, "crafts": 1}}))
    assert recovery.starvation_refeed_commission(LIVE, "nauvis", "player", _seed(), refeed.sidecar) is None
    ab._STEEL_SEED_REFEED_CHECKED_AT[0] = float("-inf")
    ab._refeed_starved_steel_seed(LIVE, refeed.bridge, "nauvis", "player", pytest.fail)
    assert refeed.bridge.plans == []


# --- Fix 2: priority_over floor vs unchanged failures (W7 s206152 #571) ----------------------------------

def _s206152_571():
    def offer(item, **features):
        return {"option_id": "op.produce." + item, "family": "produce", "product": item,
                "need_id": "stock:" + item, "params": {"item": item, "stock_target": 1}, "features": features}
    failed = dict(queue_priority="construction", unchanged_failure=True, raw_input_unchanged=True,
                  last_code="loan_raw_input_unavailable")
    return {"options": [offer("requester-chest", unchanged_failure=False), offer("boiler", **failed),
                        offer("stone-furnace", **failed), offer("splitter", queue_priority="construction")]}


def test_priority_floor_no_longer_lifts_an_unchanged_raw_input_failure():
    catalog = "docs/rl/laya_ops_guidelines.json"
    state = load_guideline_context(ROOT, ["mission.decide", "mission.construction_queue"],
                                   catalog=catalog, max_rules=32)
    policy = GuidedPolicy(7, preferences=load_preferences(ROOT / catalog))
    weights = lambda menu: {r["option_id"][11:]: r["weight"] for r in policy.distribution(state, menu)}
    before = weights(_s206152_571())
    peer = before["requester-chest"]
    # W7: the 4x floor restored the penalized boiler/stone-furnace to the healthy splitter's weight.
    assert before["boiler"] == before["stone-furnace"] == before["splitter"] == 4.0 * peer
    menu = _s206152_571()
    suppress_unchanged_failure_priority(menu)
    after = weights(menu)
    assert after["boiler"] == after["stone-furnace"] == 4.0 * 0.05 * peer
    assert after["splitter"] == 4.0 * peer and after["requester-chest"] == peer
    flagged = {o["product"] for o in menu["options"] if o["features"].get("priority_floor_suppressed")}
    assert flagged == {"boiler", "stone-furnace"}


def test_suppressed_failures_never_set_the_peer_floor():
    preferences = {"floor": [{"when": {"queue_priority": "construction"}, "weight": 4.0,
                              "priority_over": {"family": ["produce"]}}],
                   "retry": [{"when": {"unchanged_failure": True}, "weight": 0.05}],
                   "boost": [{"when": {"product": "loud"}, "weight": 100.0}]}
    state = {"guidelines": [{"rule_id": rule} for rule in preferences]}
    policy = GuidedPolicy(1, preferences=preferences)
    menu = {"options": [
        {"option_id": "loud", "family": "produce", "product": "loud", "need_id": "stock:loud",
         "features": {"unchanged_failure": True}},
        {"option_id": "quiet", "family": "produce", "product": "quiet", "need_id": "stock:quiet", "features": {}},
        {"option_id": "queued", "family": "produce", "product": "queued", "need_id": "stock:queued",
         "features": {"queue_priority": "construction"}}]}
    assert policy.distribution(state, menu)[2]["weight"] == 4.0 * 100.0 * 0.05
    suppress_unchanged_failure_priority(menu)
    assert policy.distribution(state, menu)[2]["weight"] == 4.0


# --- Fix 3: copper trunk spine pole (W7 s99615: 89x foundation_trunk_site_wait at (133.5, 20.5)) ----------

EPISODE = "laya-C0-w7_frontier-s99615"


@pytest.fixture
def copper_row(tmp_path):
    """The exact W7 s99615 copper row: corridor 36 head (157.5, 20.5), one automation port."""
    bridge = SimpleNamespace(episode_id=EPISODE, script_output=str(tmp_path))
    state = SimpleNamespace(recipe="copper-plate", origin=[80.0, 8.0], variant="basic",
                            vertical_mirror=False, furnace_count=6)
    row = trunks._new_row(state, "transport-belt", corridor=36)
    row["consumer_ports"]["automation-science-pack"] = {**trunks.next_shared_consumer_port(row), "rate": 0.1}
    assert row["priority_trunk"] == [157.5, 20.5, "east"]
    path = trunks._path(bridge, "nauvis", "player")
    path.parent.mkdir(parents=True)
    trunks._save(path, EPISODE, "nauvis", "player", {"copper-plate": row})
    return bridge


def test_saved_trunk_spine_is_reserved_where_branch_claims_were_not(copper_row):
    assert (133, 20) not in trunks.reserved_branch_tiles(copper_row, "nauvis", "player")
    tiles = trunks.reserved_trunk_tiles(copper_row, "nauvis", "player")
    assert {(x, 20) for x in range(96, 158)} <= tiles
    assert trunks.reserved_trunk_tiles(copper_row, "nauvis", "enemy") == set()


def test_power_bridge_routes_around_the_saved_spine_only_with_the_lever(copper_row, monkeypatch):
    monkeypatch.setattr(cc.live_base, "pole_network_id", lambda *_a: 3)
    monkeypatch.setattr(cc.live_base, "nearest_powered_pole",
                        lambda *_a, **_k: ((133.5, 12.5), "medium-electric-pole"))
    monkeypatch.setattr(cc.live_base, "entity_at", lambda *_a: {"name": "medium-electric-pole"})
    monkeypatch.setattr(cc.live_base, "occupied_tiles", lambda *_a, **_k: set())
    seen = []

    def hops(_source, _endpoint, _spacing, blocked, **_kwargs):
        seen.append(set(blocked))
        raise ValueError("captured")

    monkeypatch.setattr(cc, "_power_bridge_hops", hops)
    for config in (OperationSessionConfig(), OperationSessionConfig(trunk_head_pole_clear_or_reserve=True)):
        with use_session_config(config), pytest.raises(Exception):
            cc.extend_power(object(), copper_row, "nauvis", "player", (131.5, 59.5), lambda _: None)
    assert (133, 20) not in seen[0] and (133, 20) in seen[1]


def _spine_install(monkeypatch, occupant):
    """Run _install for three spine belts; the middle one is occupied by ``occupant`` until relocated."""
    placements = [trunks._ghost("transport-belt", x, 20.5) for x in (132.5, 133.5, 134.5)]
    world = {"occupant": occupant}
    monkeypatch.setattr(live_base, "construction_entity_states",
                        lambda _c, _s, _f, keys: {k: "unplaced" for k in keys})
    monkeypatch.setattr(live_base, "entity_signatures_at", lambda _c, _s, _f, points: {
        p: {"name": world["occupant"] if p == (133.5, 20.5) else "NONE", "direction": None} for p in points})
    moved, submitted = [], []

    def relocate(_c, _b, _s, _f, plan, name, _emit, _submit):
        moved.append([a["position"] for a in plan["phases"][0]["actions"]])
        world["occupant"] = "NONE"
    monkeypatch.setattr(pole_obstruction, "relocate_obstructing_poles", relocate)
    from orchestrator import science_feedstocks
    monkeypatch.setattr(science_feedstocks, "_placeable", lambda *_a: True)
    monkeypatch.setattr(trunks, "_submit", lambda _c, _b, _s, plan, name, *_a, **_k: submitted.append(name))
    lines = []
    try:
        trunks._install(LIVE, None, "nauvis", "player", "foundation_trunk_copper-plate", placements,
                        lines.append, build=True)
    except (trunks.StuckError, WorkStateSignal) as error:
        return error, moved, submitted, lines
    raise AssertionError("an unbuilt spine never returns")


def test_own_pole_on_a_trunk_placement_is_relocated_only_with_the_lever(monkeypatch):
    error, moved, submitted, _ = _spine_install(monkeypatch, "medium-electric-pole")
    assert error.code == "foundation_trunk_site_wait" and moved == []  # the W7 89x wait
    with use_session_config(OperationSessionConfig(trunk_head_pole_clear_or_reserve=True)):
        error, moved, submitted, lines = _spine_install(monkeypatch, "medium-electric-pole")
        assert moved == [[{"x": 133.5, "y": 20.5}]] and "TRUNK HEAD POLE CLEAR" in lines[0]
        assert error.code == "science_source_construction" and submitted == ["foundation_trunk_copper-plate"]
        # Anything but an own pole keeps the site wait; nothing is moved.
        error, moved, submitted, _ = _spine_install(monkeypatch, "assembling-machine-1")
        assert error.code == "foundation_trunk_site_wait" and moved == [] and submitted == []


def test_unmovable_pole_keeps_the_typed_site_wait(monkeypatch):
    def refuse(*_a, **_k):
        raise pole_obstruction.PoleObstruction("no site keeps its links", {"pole": "medium-electric-pole"})
    _spine_install(monkeypatch, "NONE")  # installs the fakes
    monkeypatch.setattr(pole_obstruction, "relocate_obstructing_poles", refuse)
    monkeypatch.setattr(live_base, "entity_signatures_at", lambda _c, _s, _f, points: {
        p: {"name": "medium-electric-pole" if p == (133.5, 20.5) else "NONE", "direction": None} for p in points})
    placements = [trunks._ghost("transport-belt", x, 20.5) for x in (132.5, 133.5)]
    with use_session_config(OperationSessionConfig(trunk_head_pole_clear_or_reserve=True)):
        with pytest.raises(trunks.StuckError) as exc:
            trunks._install(LIVE, None, "nauvis", "player", "foundation_trunk_copper-plate", placements,
                            lambda _: None, build=True)
    assert exc.value.code == "foundation_trunk_site_wait"
    assert exc.value.details["pole_obstruction"] == {"pole": "medium-electric-pole"}


# --- Fix 4: science feed vs mine drills (W7 s206152: 23 foreign_item_feed + 8 foreign_belt) ---------------

# The electronic-circuit row's iron feed: x=30.5 south to y=-13.5, then east to x=44.5.
SCIENCE_FEED = frozenset({(30, y) for y in range(-21, -13)} | {(x, -14) for x in range(30, 45)})
W7_COLUMNS = tuple((x, y) for x in (42.5, 39.5, 36.5) for y in (-15.5, -11.5))


def _straight_prefix(monkeypatch, **kwargs):
    monkeypatch.setattr(stage_extraction, "buildable_batch_prefix_with_cause", lambda *_a: (W7_COLUMNS, None))
    # W7: the eastbound same-tier science belts read as reusable collector, so nothing is blocked.
    monkeypatch.setattr(live_base, "blocked_collector_belt_tiles", lambda *_a, **_k: frozenset())
    return stage_extraction._buildable_straight_batch_prefix(
        object(), "nauvis", "player", "iron-ore", W7_COLUMNS, belt_y=-13.5, belt_type="transport-belt",
        belt_direction="east", **kwargs)


def test_mine_growth_no_longer_adopts_the_science_feed_as_its_collector(monkeypatch):
    assert _straight_prefix(monkeypatch) == (W7_COLUMNS, None)  # the six W7 drills
    assert _straight_prefix(monkeypatch, protected_tiles=SCIENCE_FEED) == ((), "corridor_blocked")
    # Columns short of the protected belt still grow: only the 36.5 column's tiles 36..38 overlap.
    near = frozenset({(x, -14) for x in range(30, 39)})
    assert _straight_prefix(monkeypatch, protected_tiles=near) == (W7_COLUMNS[:4], "corridor_blocked")


def test_drop_tiles_include_ghost_drills_rotated_and_parse(monkeypatch):
    sent = []
    monkeypatch.setattr(live_base, "_sc", lambda _c, lua: sent.append(lua) or "36,-14;36,-14;39,-14")
    assert live_base.item_drop_tiles(object(), "nauvis", (0, -30), (60, 0)) == {(36, -14), (39, -14)}
    assert "ghost_type='mining-drill'" in sent[0] and "vector_to_place_result" in sent[0]
    monkeypatch.setattr(live_base, "_sc", lambda *_a: "")
    assert live_base.item_drop_tiles(object(), "nauvis", (0, 0), (1, 1)) == set()


def test_science_routing_reserves_live_drop_tiles_only_with_the_lever(monkeypatch):
    reserved = []
    monkeypatch.setattr(ds, "_district_reserved_tiles", lambda *_a: set())
    monkeypatch.setattr(ds, "owned_feedstock_power_tiles", lambda *_a: set())
    monkeypatch.setattr(ds, "reserved_branch_tiles", lambda *_a: set())
    monkeypatch.setattr(live_base, "item_drop_tiles", lambda *_a: {(36, -14), (36, -13)})
    monkeypatch.setattr(live_base, "find_clear_areas", lambda _c, _s, anchors, *_a, **_k: {
        anchor: (anchor[0] + 40, anchor[1] + 40) for anchor in anchors[:1]})
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *_a, **_k: set())
    monkeypatch.setattr(ds, "_exit_conflict", lambda *_a: False)
    monkeypatch.setattr(ds, "_transport_conflict", lambda *_a: False)

    def link(*_a, reserved_tiles, **_k):
        reserved.append(set(reserved_tiles))
        raise ValueError("captured")
    monkeypatch.setattr(ds, "plan_new_belt_link", link)
    session = SimpleNamespace(client=object(), bridge=None)
    sources = {"iron-plate": [30.5, -21.5, "south"], "copper-cable": [165.5, 31.5, "west"]}
    for config in (OperationSessionConfig(), OperationSessionConfig(science_avoid_drill_drop_tiles=True)):
        with use_session_config(config), pytest.raises(WorkStateSignal):
            ds._build_packet(session, "electronic-circuit", None, sources, {"inserter"}, 1, {"rows": {}})
    off, on = reserved[0], reserved[-1]
    assert not off & {(36, -14)} and {(36, -14), (36, -13)} <= on


# --- Fix 5: uncovered previous refinery outlet (W7 s206155: 8x refinery_provider_coverage_wait) ------------

S206155_455 = {"installed": True, "logistic_coverage": True, "position": [-33.5, -24.5], "provider_network": "2",
               "stock": 0, "tick": 519444, "unit": 8699}  # previous_network absent: (-45.5, -24.5) uncovered


def _link(reading, config):
    lines, facts = [], []
    with use_session_config(config):
        ready = ab._provider_link_ready(reading, "iron-plate", (-45.5, -24.5), (-33.5, -24.5),
                                        {"recipe": "iron-plate", "target_furnaces": 12}, lines.append)
    return ready, lines


def test_covered_replacement_cuts_over_from_an_uncovered_outlet_only_with_the_lever(monkeypatch):
    monkeypatch.setattr(ab.operation_facts, "record", lambda *_a, **_k: None)
    guard = OperationSessionConfig(refinery_cutover_and_provider_guard=True)
    assert _link(S206155_455, OperationSessionConfig()) == (False, [])  # the W7 stall
    ready, lines = _link(S206155_455, guard)
    assert ready and "REFINERY PROVIDER LINK" in lines[0] and "network 2" in lines[0]
    # A different covered network, or an uncovered replacement, still waits.
    assert _link({**S206155_455, "previous_network": "3"}, guard) == (False, [])
    uncovered = {k: v for k, v in S206155_455.items() if k != "provider_network"}
    assert _link({**uncovered, "logistic_coverage": False}, guard) == (False, [])
    assert _link({**S206155_455, "previous_network": "2"}, OperationSessionConfig())[0] is True
