# Path: tests/test_wave17_post_red_replay.py | Purpose: Replay the Wave 16 green, refinery, and extraction refusals offline.
import json
from types import SimpleNamespace

import pytest

from orchestrator import dedicated_science as science, foundation_plate_trunks as trunks, live_base
from orchestrator.refinery_state import infer_refinery_state
from orchestrator.stage_transport import next_shared_consumer_port, plan_new_belt_link
from orchestrator.work_state import WorkStateSignal
from planners.plan_validation import actions, entity_footprint_tiles
from planners.research_labs import lab_grid_site
from planners.smelter_block import generate_managed_refinery_extension_plan, generate_managed_refinery_plan
from planners.transport_occupancy import Occupant, RouteOccupancy
from tests.support.belt_flow import trace
from training.laya_ops_runner import SITE_RECHECK_TICKS, apply_site_retry_facts, apply_terminal_extension_filter
from training.laya_research import ResearchObjective, SCIENCE_PACKS, add_research_options


def test_wave16_inserter_feed_can_turn_around_the_gear_belt_and_roboport(monkeypatch):
    # sequential_packs-s99602 decision 377 and final decision 457. Keep the
    # exact outlet, obstruction, inlet and other two commissioned feed ports.
    sources = {
        "iron-plate": [153.5, 21.5, "south"],
        "iron-gear-wheel": [164.5, 32.5, "south"],
        "electronic-circuit": [75.5, 46.5, "south"],
    }
    standing = [science._ghost("transport-belt", source[:2], source[2]) for source in sources.values()]
    standing.append(science._ghost("roboport", (152, 26)))
    standing.extend(science._ghost("transport-belt", (x + .5, 23.5), "east") for x in range(150, 170))
    occupancy = RouteOccupancy(tuple(
        Occupant("live_entity", entity_footprint_tiles(a), name=a["entity"], direction=a.get("direction"))
        for a in standing
    ))
    monkeypatch.setattr(live_base, "transport_occupancy_snapshot", lambda *_: SimpleNamespace(occupancy=occupancy))
    monkeypatch.setattr(live_base, "belt_underground_reach", lambda *_: 5)
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *_: set())
    monkeypatch.setattr(live_base, "find_clear_areas", lambda _c, _s, anchors, *_a, **_k: dict.fromkeys(anchors, (111, 69)))
    monkeypatch.setattr(science, "_save", lambda *_: None)
    session = SimpleNamespace(client=None)
    green = "logistic-science-pack"
    plan, _, feeds = science._row_layout("inserter", (117, 72), 0, 1, {green})
    with pytest.raises(WorkStateSignal, match="no legal surface/underground route"):
        plan_new_belt_link(None, "nauvis", source=(153.5, 22.5), source_heading="south",
                           destination=(115.5, 73.5), heading="north", owner="inserter",
                           reserved_plan=plan, allow_destination_turn=True)

    record = {"version": 2, "episode_id": "wave16-replay", "rows": {}}
    packet = science._build_packet(session, "inserter", None, sources, {green}, 1, record, consumer=green)
    row = record["rows"]["inserter"]
    assert row["origin"] == [117, 72] and row["sources"] == sources
    first = next(t for t in science._hardware(row, "inserter") if t["p"] == (153.5, 22.5))
    assert first["up"] == [(153.5, 21.5)]
    assert first["d"] in {"east", "west"}
    blocked = set().union(*(entity_footprint_tiles(a) for a in standing))
    for phase in packet["plan"]["phases"][1:]:
        ingredient = phase["name"].removeprefix("feed_")
        outlet = science._ghost("transport-belt", sources[ingredient][:2], sources[ingredient][2])
        start = tuple(map(int, sources[ingredient][:2]))
        delivery = trace([outlet, *phase["actions"]], start, blocked=blocked - {start}, reserved=set(),
                         reach={"underground-belt": 5})
        inlet, heading = feeds[ingredient]
        assert (delivery.last_tile, delivery.last_direction) == (tuple(map(int, inlet)), heading)
    assert science.decode_science_record(json.dumps(record).encode(), "wave16-replay") == record


def _extension_menu(plate, **features):
    option = {"family": "extend", "option_id": f"op.extend.{plate}", "params": {"recipe": plate},
              "features": features}
    return {"options": [option, {"family": "wait", "option_id": "wait.1800", "features": {}, "params": {}}],
            "needs": [{"need_id": f"item:{plate}", "options": [option["option_id"]]},
                      {"need_id": "wait", "options": ["wait.1800"]}]}


def _visible_extensions(menu, results, tick, observe_site=None):
    apply_site_retry_facts(menu, results, tick, {}, {}, observe_site)
    return [o for o in apply_terminal_extension_filter(menu)["options"] if o["family"] == "extend"]


def test_wave16_owned_trunk_accepts_24_and_fences_the_branch_overlap_at_30(tmp_path):
    # seq_shared-s99602 decision 137 had a committed 24 and a target of 30.
    item = "iron-plate"
    geometry = {"origin_x": 95, "origin_y": 8}

    def refinery(tier):
        full = generate_managed_refinery_plan(item, tier, **geometry, variant="basic")
        return infer_refinery_state(item, tuple(trunks._position(a) for a in actions(full)
                                                if a["entity"] == "electric-furnace"), variant="basic")

    bridge = SimpleNamespace(episode_id="wave16-replay", script_output=tmp_path)
    row = trunks._new_row(refinery(18), "transport-belt", source_tier=6)
    for consumer, rate in (("iron-gear-wheel", 4.0), ("inserter", 1.0)):
        row["consumer_ports"][consumer] = {**next_shared_consumer_port(row), "rate": rate}
    path = trunks._path(bridge, "nauvis", "player")
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"version": 1, "episode_id": bridge.episode_id, "surface": "nauvis",
                                "force": "player", "rows": {item: row}}))
    saved = path.read_bytes()

    def amendment(old, new):
        delta = generate_managed_refinery_extension_plan(item, old, new, **geometry, current_variant="basic")
        return trunks.amend_refinery_delta(bridge, "nauvis", "player", refinery(old), new, delta)

    _, delta = amendment(18, 24)
    assert [trunks._position(a) for a in trunks._spine(refinery(24), row)] == [(147.5, 20.5), (148.5, 20.5)]
    assert all(a["position"]["x"] < 148.5 for a in actions(delta))
    with pytest.raises(WorkStateSignal) as caught:
        amendment(24, 30)
    error = caught.value
    assert error.code == "refinery_trunk_cutover_unroutable"
    assert error.details["target_furnaces"] == 30
    assert {(149.5, 21.0), (152.5, 21.0)} <= set(error.details["protected_branches"])
    assert path.read_bytes() == saved

    failure = {"ok": False, "operation": "extend", "params": {"recipe": item}, "code": error.code,
               "details": error.details, "tick": 768806}
    assert not _visible_extensions(_extension_menu(item, refinery_growth_target=30), [failure], 774568)
    assert not _visible_extensions(_extension_menu(item, refinery_growth_target=30), [failure], 1064130)
    assert _visible_extensions(_extension_menu(item, refinery_growth_target=24), [failure], 774568)


def test_wave16_saturated_mine_reopens_on_changed_geometry_or_smelter_only_demand():
    item = "copper-plate"
    # sequential_packs-s99602 decision 247. The real receipt had no usable
    # topology fingerprint, so an unchanged survey must still back off.
    failure = {"ok": False, "operation": "extend", "params": {"recipe": item}, "tick": 866172,
               "code": "district_expansion_unbuildable",
               "details": {"cause": "no_second_site", "site_bounds": [[55, -69], [139, -17]]},
               "site_retry_observation": {"allocation": None, "funding": {}, "topology": None}}
    result = [failure]
    assert not _visible_extensions(_extension_menu(item), result, 866503)
    second = failure["tick"] + SITE_RECHECK_TICKS
    assert _visible_extensions(_extension_menu(item), result, second)
    result.append({**failure, "tick": second})
    assert not _visible_extensions(_extension_menu(item), result, second + SITE_RECHECK_TICKS)
    assert _visible_extensions(_extension_menu(item), result, second + 2 * SITE_RECHECK_TICKS)
    assert _visible_extensions(_extension_menu(item, smelter_only=True, refinery_growth_target=24), result, second)
    assert not _visible_extensions(_extension_menu(item), result, second, lambda _: "first readable sample")

    result[-1]["site_retry_observation"] = {**failure["site_retry_observation"], "topology": "standing drill"}
    assert not _visible_extensions(_extension_menu(item), result, second, lambda _: None)
    assert not _visible_extensions(_extension_menu(item), result, second, lambda _: "standing drill")
    assert _visible_extensions(_extension_menu(item), result, second, lambda _: "removed drill")


def test_wave16_single_lab_waits_for_all_lanes_then_offers_three_and_nine():
    red = SCIENCE_PACKS[0]
    packs = dict.fromkeys(SCIENCE_PACKS, 1)
    observation = {"available": True, "technology": {"science_packs": packs}, "queue": [],
                   "labs": {"total": 1, "working": 0, "input_inventory": {red: 4}},
                   "owned_labs": {"state": "repair", "reason": "missing_lane", "committed": 1,
                                  "target_count": 1, "grid": lab_grid_site((-30, -30)), "packs": [red]}}

    def menu():
        result = add_research_options({"options": []}, {"targets": packs, "needs": []}, observation,
                                      {"enabled_recipes": packs}, ResearchObjective(), dedicated=True)
        return {o["option_id"]: o for o in result["options"] if o["family"] == "research_labs"}

    assert list(menu()) == ["op.research_labs.reconcile"]
    observation["owned_labs"].update(state="ready", packs=list(packs))
    assert menu()["op.research_labs.3"]["row_bill"]["lab"] == 2
    observation["owned_labs"].update(committed=3, target_count=3)
    observation["labs"].update(total=3, working=3)
    assert menu()["op.research_labs.9"]["row_bill"]["lab"] == 6
    observation["owned_labs"].update(committed=4, target_count=4)
    observation["labs"].update(total=4, working=4)
    assert menu()["op.research_labs.9"]["row_bill"]["lab"] == 5
