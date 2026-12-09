# Path: tests/test_wave21_steel_site.py | Purpose: Replay Wave 19's steel handoff and verify expanded siting and retry facts.

import json
from math import floor
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab, science_feedstocks
from planners.belt_bridge import UNDERGROUND_REACH
from planners.plan_validation import actions, occupied_tile_indices, validate_no_collisions
from planners.smelter_block import generate_managed_refinery_plan, refinery_interfaces
from tests.support.belt_flow import OPPOSITE, inserter_transfer, step, tile_of, trace
from training import laya_ops_runner as runner
from training.laya_guided_policy import GuidedPolicy, load_preferences

pytestmark = pytest.mark.deterministic

# Wave 19, 59286b7f, C6-seq_shared-s99607-s99607-1796773673.
# decision-states.jsonl and invocation 6bfd02508630410b89dce7e1946d8701 (tick 1000749).
LEGACY_REFUSAL = {
    "ok": False,
    "operation": "produce",
    "params": {"item": "pumpjack", "stock_target": 1},
    "code": "production_prerequisite_deferred",
    "classification": "intended_difficulty",
    "state": "planned",
    "message": "no clear splitter-fed steel district fits near the mall",
    "details": {},
}
MALL = (0, 0)
IRON_PROVIDER = (146.5, 22.5)

# The 24-furnace bootstrap ledger supplies the provider. Receipted trunk
# placements supply the neighboring inserter, belts and priority splitter.
# This compact survey carries the relevant placements, since no per-decision
# water or occupancy snapshot survives in the invocation.
TRUNK = (
    ("passive-provider-chest", IRON_PROVIDER, None),
    ("fast-inserter", (146.5, 21.5), "north"),
    *(("transport-belt", (x + 0.5, 20.5), "east") for x in (145, 146, 147, 148, 150, 151)),
    ("splitter", (149.5, 21.0), "east"),
    ("underground-belt", (150.5, 19.5), "north"),
    ("transport-belt", (150.5, 21.5), "south"),
    ("transport-belt", (150.5, 22.5), "south"),
    ("medium-electric-pole", (148.5, 23.5), None),
    ("roboport", (146.0, 25.0), None),
)


@pytest.fixture
def wave19_world(tmp_path, monkeypatch):
    native = {
        pos: {"action_type": "place_ghost", "entity": name, "direction": direction,
              "position": {"x": pos[0], "y": pos[1]}}
        for name, pos, direction in TRUNK
    }
    occupied = occupied_tile_indices([("installed trunk", {"phases": [{"actions": list(native.values())}]})])
    iron_refinery = generate_managed_refinery_plan("iron-plate", 24, origin_x=95, origin_y=8, variant="basic")
    reserved = occupied_tile_indices([("reserved iron refinery", iron_refinery)])
    client = SimpleNamespace(command=lambda *_: pytest.fail("unexpected RCON"))
    bridge = SimpleNamespace()
    ledger = SimpleNamespace(path=tmp_path / "materials.json")
    seed = ledger.path.with_suffix(".steel-seed.json")
    seed.write_text('{"phases": []}')
    record_path = ledger.path.with_suffix(".steel-district.json")
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", ledger)
    monkeypatch.setattr(ab, "_bootstrap_state", lambda _: SimpleNamespace(replacement_provider=IRON_PROVIDER))
    monkeypatch.setattr(science_feedstocks, "_district_reserved_tiles", lambda _: reserved.copy())

    def entity_at(_client, _surface, point):
        a = native.get(point)
        if a is not None:
            name = a["entity"]
            kind = {"passive-provider-chest": "logistic-container", "fast-inserter": "inserter"}.get(name, name)
            return {"name": name, "type": kind, "force": "player"}
        return None

    def survey(_client, _surface, lo, hi, **_):
        return {(x, y) for x, y in occupied
                if floor(lo[0]) <= x <= floor(hi[0]) and floor(lo[1]) <= y <= floor(hi[1])}

    monkeypatch.setattr(ab.live_base, "entity_at", entity_at)
    monkeypatch.setattr(ab.live_base, "occupied_tiles", survey)
    monkeypatch.setattr(ab.live_base, "entity_signatures_at", lambda *_: {(146.5, 21.5): {"direction": 0}})
    monkeypatch.setattr(ab.live_base, "transport_belt_direction_at",
                        lambda _client, _surface, point: native.get(point, {}).get("direction"))
    monkeypatch.setattr(ab.live_base, "available_items", lambda *_: {"iron-plate": 4800})
    monkeypatch.setattr(ab.live_base, "occupied_tile_owners", lambda *_: {})
    submitted = []
    monkeypatch.setattr(ab, "assert_affordable",
                        lambda _c, _s, _f, plan, *_args, **_kw: validate_no_collisions([("steel district", plan)]))
    monkeypatch.setattr(ab, "_submit", lambda _c, _b, _s, plan, *_args, **_kw: submitted.append(plan))
    monkeypatch.setattr(ab, "_ensure_power_anchor_on_generated_network", lambda *_: None)
    monkeypatch.setattr(ab, "retire_entities_via_bots", lambda *_: None)
    monkeypatch.setattr(ab, "_retire_unused_starter_power_branch", lambda *_: None)
    monkeypatch.setattr(ab, "bring_stage_up", lambda *a, **kw: None)
    monkeypatch.setattr(ab, "_diagnose_machines", lambda *a, **kw: None)
    return SimpleNamespace(client=client, bridge=bridge, native=native, occupied=occupied, reserved=reserved,
                           record_path=record_path, submitted=submitted)


def promote(world, site=None):
    with ab.selecting_steel_site(site):
        return ab._promote_compact_steel(world.client, world.bridge, "nauvis", "player", MALL, lambda _: None)


def plan(world, site=None, search=None):
    return ab._plan_steel_district(
        world.client, "nauvis", "player", MALL, world.reserved, site, search=search)


def test_wave19_handoff_replay_builds_and_delivers_from_outside_legacy_search(wave19_world, monkeypatch):
    world = wave19_world
    with monkeypatch.context() as legacy:
        _, splitter_feeds, _ = ab._steel_district_feeds(world.client, "nauvis", "player", IRON_PROVIDER)
        legacy.setattr(ab, "_steel_district_feeds", lambda *_: (IRON_PROVIDER, splitter_feeds, []))
        legacy.setattr(ab, "_STEEL_OUTER_RADII", ())
        legacy.setattr(ab, "_STEEL_SOURCE_RADII", ())
        search = {}
        missing, collision = plan(world, search=search)
    assert missing is None and collision.code == "infrastructure_collision"
    assert search["candidate_count"] == search["rejected"]["footprint_occupied_or_reserved"] == 24
    assert [149, 20] in collision.details["blocked_tiles"]

    with pytest.raises(ab.StuckError) as first:
        promote(world)
    site = first.value.details["alternate_steel_site"]
    ox, oy = site["origin"]
    assert site["feed"] == "provider"
    assert (ox != 0 and oy != 0) or abs(ox or oy) not in (16, 32, 48)
    assert world.submitted == []

    interface = refinery_interfaces(6, origin_x=ox, origin_y=oy, variant="basic")
    delivered = False

    def observe_machines(_client, _surface, machines):
        nonlocal delivered
        district, = world.submitted
        assert occupied_tile_indices([("steel district", district)]).isdisjoint(world.occupied | world.reserved)
        route = district["phases"][-1]["actions"]
        intake = next(a for a in route if a["entity"].endswith("inserter"))
        pickup, start = inserter_transfer(intake)
        assert pickup == tile_of(IRON_PROVIDER)
        reach = {name.replace("transport-belt", "underground-belt"): limit
                 for name, limit in UNDERGROUND_REACH.items()}
        flow = trace(route, start, blocked=world.occupied, reserved=world.reserved, reach=reach,
                     inserter_feed=OPPOSITE[intake["direction"]])
        assert step(flow.last_tile, flow.last_direction) == tile_of(interface.ore_inputs[0])
        furnaces = [a for a in actions(district) if a["entity"] == "electric-furnace"]
        assert len(machines) == len(furnaces) == 6
        assert set(machines) == {(a["position"]["x"], a["position"]["y"]) for a in furnaces}
        output = next(p["actions"] for p in district["phases"] if p["name"] == "refinery_output_steel-plate")
        tap = next(a for a in output if a["entity"] == "fast-inserter")
        output_belt, drop = inserter_transfer(tap)
        assert drop == tile_of(interface.provider)
        assert output_belt == step(tile_of(interface.plate_outputs[0]), "east")
        delivered = True
        return {}, dict.fromkeys(machines, 1000)

    monkeypatch.setattr(ab.live_base, "machine_health", observe_machines)
    monkeypatch.setattr(ab.live_base, "chest_contents", lambda _c, _s, output: (
        {"steel-plate": 1} if delivered and output == interface.provider else {}
    ))
    assert promote(world, site) == interface.provider
    record = json.loads(world.record_path.read_text())
    assert record["complete"] and record["site"] == site


def test_open_terminal_routes_without_replacing_the_existing_belt(wave19_world, monkeypatch):
    world = wave19_world
    source = (146.5, 20.5)
    source_belt = world.native[source]
    world.native.clear()
    world.native[source] = source_belt
    world.occupied.intersection_update({tile_of(source)})
    world.reserved.clear()
    world.reserved.update({(147, 19), (147, 21)})
    monkeypatch.setattr(ab, "_bootstrap_state", lambda _: SimpleNamespace(replacement_provider=source))

    chosen, _ = plan(world)
    assert chosen["site"]["feed"] == "terminal"
    feed = chosen["plan"]["phases"][-1]["actions"]
    flow = trace(feed, (147, 20), blocked=world.occupied, reserved=world.reserved,
                 reach={"underground-belt": UNDERGROUND_REACH["transport-belt"]})
    interface = refinery_interfaces(6, origin_x=chosen["site"]["origin"][0],
                                    origin_y=chosen["site"]["origin"][1], variant="basic")
    assert step(flow.last_tile, flow.last_direction) == tile_of(interface.ore_inputs[0])
    assert all(a["action_type"] != "remove_entity" for a in feed)


def test_reserved_district_footprint_is_illegal_even_when_the_feed_is_clear(wave19_world):
    world = wave19_world
    draft, _ = plan(world)
    site = draft["site"]
    furnace = next(a for a in actions(draft["plan"]) if a["entity"] == "electric-furnace")
    world.reserved.add(tile_of((furnace["position"]["x"], furnace["position"]["y"])))
    with pytest.raises(ab.StuckError) as refused:
        promote(world, site)
    assert refused.value.code == "infrastructure_collision"
    assert refused.value.details["steel_site"] == site
    assert refused.value.details["alternate_steel_site"] != site
    assert world.submitted == []


def test_no_legal_site_reports_the_search_and_preserves_the_typed_refusal(wave19_world):
    world = wave19_world
    # Both splitter geometries and the raw terminal already collide. Reserve
    # the provider export sides too, so there is no legal feed to any district.
    world.reserved.update({(145, 22), (147, 22), (146, 23)})
    with pytest.raises(ab.StuckError) as refused:
        promote(world)
    assert refused.value.code == "infrastructure_collision"
    assert refused.value.details["cause"] == "no_alternate_site"
    search = refused.value.details["site_search"]
    assert search["candidate_count"] == 240
    assert search["radii"] == {"mall": [16, 32, 48, 64, 80, 96], "iron_output": [16, 32, 48]}
    assert search["feeds"] == ["splitter", "terminal", "provider"]
    assert search["rejected"]["footprint_occupied_or_reserved"] >= 180
    assert sum(search["rejected"].values()) == search["candidate_count"]
    assert "searched 240 candidates" in str(refused.value)
    assert "rejected:" in str(refused.value)
    receipt = {"code": refused.value.code, "details": refused.value.details, "message": str(refused.value)}
    assert "searched 240 candidates" in runner._outcome(receipt, explain=True)
    assert world.submitted == []


def test_repeat_deferral_fact_tracks_cause_stock_and_site_for_the_same_option():
    option_id = "op.produce.pumpjack"
    stock = {"pumpjack": 0, "steel-plate": 393}
    details = {"item": "steel-plate", "site_bounds": [[148, 19], [151, 22]], "cause": "no_alternate_site"}
    earlier = {**LEGACY_REFUSAL, "details": details, "option_id": option_id, "tick": 1000749,
               "product": "pumpjack", "product_delta": 0}
    earlier["site_retry_observation"] = runner.site_retry_observation(earlier, stock, {}, lambda _: "layout-1")
    latest = {**earlier, "tick": 1003024}

    def menu(history, *, now=stock, layout="layout-1", params=LEGACY_REFUSAL["params"]):
        choice = {"option_id": option_id, "family": "produce", "product": "pumpjack", "params": params,
                  "need_id": "stock:pumpjack", "features": {}}
        menu = {"options": [choice]}
        runner.apply_site_retry_facts(menu, history, 1004930, now, {}, lambda _: layout)
        assert menu["options"] == [choice]
        return menu

    repeated = menu([earlier, latest])
    features = repeated["options"][0]["features"]
    assert features["repeat_without_output"] and features["unchanged_failure"]

    # The existing soft rule consumes the fact. A wait alternative retains
    # the same identity and the deferred option remains available.
    repeated["options"].append({"option_id": "wait.300", "family": "wait", "need_id": "wait", "features": {},
                                "params": {}, "product": None})
    policy = GuidedPolicy(1, preferences=load_preferences(runner.ROOT / runner.OPS_CATALOG))
    state = {"guidelines": [{"rule_id": "mission.ops-no-blind-retry"}]}
    suppressed = next(r["probability"] for r in policy.distribution(state, repeated) if r["option_id"] == option_id)
    del features["unchanged_failure"]
    ordinary = next(r["probability"] for r in policy.distribution(state, repeated) if r["option_id"] == option_id)
    assert 0 < suppressed < ordinary

    assert not menu([latest])["options"][0]["features"].get("unchanged_failure")
    assert not menu([earlier, latest], now={**stock, "steel-plate": 394})["options"][0]["features"].get("unchanged_failure")
    assert not menu([earlier, latest], layout="layout-2")["options"][0]["features"].get("unchanged_failure")
    changed = {**earlier, "details": {**details, "cause": "missing_iron_feed"}}
    assert not menu([changed, latest])["options"][0]["features"].get("unchanged_failure")
    producing = {**latest, "state": "producing"}
    assert not menu([producing, producing])["options"][0]["features"].get("unchanged_failure")
    changed_site = {**earlier, "params": {**earlier["params"], "steel_site": {"split_side": 1, "origin": [16, 0]}}}
    assert not menu([changed_site, latest])["options"][0]["features"].get("unchanged_failure")
    other_option = {**earlier, "option_id": "op.produce.pumpjack.other"}
    assert not menu([other_option, latest])["options"][0]["features"].get("unchanged_failure")


def test_repeat_deferral_fact_preserves_the_18000_tick_stall_guard(tmp_path):
    class Clock:
        root = None
        tick = 1000

        def query(self):
            return {"tick": self.tick, "production": {}, "consumption": {}, "machines": [],
                    "networks": {}, "ports": [], "resources": [], "recipes": {}}

        def advance(self, ticks):
            self.tick += ticks

    clock = Clock()

    class DeferredSession:
        def run(self, operation, **params):
            clock.advance(1000)
            return {**LEGACY_REFUSAL, "operation": operation, "params": params}

        def close(self):
            pass

    class RepeatingPolicy(GuidedPolicy):
        def choose(self, state, menu):
            chosen = [o for o in menu["options"] if o["option_id"] == "op.starter.iron-plate"]
            assert chosen
            return super().choose(state, {**menu, "options": chosen})

    result = runner.run(clock, RepeatingPolicy(1), session=DeferredSession(), journal=tmp_path / "stall.jsonl",
                        decisions=30, measure_ticks=600, seed=1, run_id="wave19-repeat")
    rows = [json.loads(line) for line in (tmp_path / "decision-states.jsonl").read_text().splitlines()]
    selected = [next(o for o in r["options"] if o["option_id"] == r["choice"]["option_id"]) for r in rows]
    assert not selected[1]["features"].get("unchanged_failure")
    assert selected[2]["features"]["unchanged_failure"]
    assert all(r["outcome"]["typed_outcome"]["state"] == "deferred" for r in rows)
    assert all(r["outcome"]["site_retry_observation"] == rows[0]["outcome"]["site_retry_observation"] for r in rows)
    progress = result["progress_guard"]
    assert result["stop"] == "stalled"
    assert progress["observed_tick"] - progress["last_reset"]["tick"] == progress["stall_after_ticks"] == 18000
    assert rows[-1]["tick"] < progress["last_reset"]["tick"] + 18000
