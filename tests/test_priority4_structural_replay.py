# Path: tests/test_priority4_structural_replay.py
# Purpose: Replay the November 28 cable endpoints and stone search with archived geometry evidence.

from collections import Counter
import json
import math
from pathlib import Path

import pytest

from orchestrator import extraction_state, live_base, resource_patches, stage_extraction, stage_transport
from orchestrator.parts_mall import MaterialShortage
from planners.belt_bridge import DIRECTION_VECTORS, UNDERGROUND_REACH


EVIDENCE = json.loads(
    (Path(__file__).parent / "fixtures" / "20261128_priority4_geometry.json").read_text()
)


def _tiles(rows):
    return {(x, int(y)) for y, spans in rows.items() for a, b in spans for x in range(a, b + 1)}


def _position(action):
    return action["position"]["x"], action["position"]["y"]


def test_mining_signature_transmits_only_a_complete_bounded_reply():
    lua = pytest.importorskip("lupa").LuaRuntime()
    lua.execute("""
        local bounds={left_top={x=1,y=1},right_bottom={x=2,y=2}}
        local entities={{type='resource',name='stone',bounding_box=bounds}}
        game={surfaces={nauvis={
            find_entities_filtered=function() return entities end,
            get_tile=function(x,y) return {valid=true,name=x==y and 'water' or 'grass'} end,
        }}}
        helpers={encode_string=function(s) signature=s;return encoded end}
        rcon={print=function(s) reply=s end}
    """)

    class Client:
        def command(self, text):
            lua.globals().reply = ""
            lua.execute(text.removeprefix("/sc "))
            return lua.globals().reply

    client = Client()
    lua.globals().encoded = "bounded"
    assert live_base.mining_site_geometry(client, "nauvis", (0, 0), (1, 1)) == "mine-site|bounded|end"
    assert lua.globals().signature == "0,0;1,1;stone,1,1,2,2"
    lua.globals().encoded = "x" * 3901
    digest = live_base.mining_site_geometry(client, "nauvis", (0, 0), (1, 1))
    assert digest.startswith("mine-site|digest:")
    lua.execute("local survey=game.surfaces.nauvis; local original=survey.find_entities_filtered; "
                "survey.find_entities_filtered=function() local entities=original(); "
                "entities[2]={type='construction-robot'}; return entities end")
    assert live_base.mining_site_geometry(client, "nauvis", (0, 0), (1, 1)) == digest
    assert live_base.mining_site_geometry(client, "nauvis", (0, 0), (2, 2)) != digest


def _step(point, direction, distance=1):
    dx, dy = DIRECTION_VECTORS[direction]
    return point[0] + dx * distance, point[1] + dy * distance


def _route_world(monkeypatch, evidence):
    source, feed = tuple(evidence["source"]), tuple(evidence["feed"])
    occupied = _tiles(evidence["blocked_rows"]) | {
        (math.floor(x), math.floor(y)) for x, y in (source, feed)
    }
    assert tuple(map(math.floor, evidence["corner"])) in occupied
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *_a, **_k: set(occupied))
    monkeypatch.setattr(live_base, "entity_at", lambda _c, _s, point: (
        {"type": "logistic-container", "name": "passive-provider-chest"}
        if point in (source, feed) else None
    ))
    return occupied


def _assert_connected(actions, evidence, tier, occupied):
    source, feed = tuple(evidence["source"]), tuple(evidence["feed"])
    start_arm = _step(source, evidence["exit"])
    end_arm = _step(feed, evidence["entry"])
    assert not any(action["action_type"] == "remove_entity" for action in actions)
    by_position = {_position(action): action for action in actions}
    assert len(by_position) == len(actions)
    assert not occupied & {tuple(map(math.floor, point)) for point in by_position}
    for arm, pickup, drop in (
        (start_arm, source, _step(source, evidence["exit"], 2)),
        (end_arm, _step(feed, evidence["entry"], 2), feed),
    ):
        action = by_position.pop(arm)
        assert action["entity"].endswith("inserter")
        assert _step(arm, action["direction"]) == pickup
        assert _step(arm, action["direction"], -1) == drop

    # Follow item movement through consecutive belts and paired undergrounds.
    position = _step(source, evidence["exit"], 2)
    last_belt = _step(feed, evidence["entry"], 2)
    route_tiles = 1
    while True:
        action = by_position.pop(position)
        direction = action["direction"]
        if position == last_belt:
            assert action.get("underground_type") != "input"
            assert not by_position
            return route_tiles
        if action.get("underground_type") == "input":
            for distance in range(1, UNDERGROUND_REACH[tier] + 1):
                other = _step(position, direction, distance)
                exit_belt = by_position.get(other, {})
                if (exit_belt.get("underground_type") == "output"
                        and exit_belt.get("entity") == action["entity"]
                        and exit_belt["direction"] == direction):
                    position = other
                    route_tiles += distance
                    break
            else:
                pytest.fail(f"Underground belt at {position} has no reachable output")
        else:
            position = _step(position, direction)
            route_tiles += 1


@pytest.mark.parametrize("evidence", EVIDENCE["routes"], ids=["02", "07"])
def test_archived_cable_endpoints_have_a_connected_bounded_route(monkeypatch, evidence):
    occupied = _route_world(monkeypatch, evidence)
    endpoints = tuple(evidence["source"]), tuple(evidence["feed"])
    for tier in evidence["tiers"]:
        # Both recipes were executable in the archived force's catalog.
        monkeypatch.setitem(stage_transport.LINE_RECIPES, tier, {})
        stock = {tier: 200, tier.replace("transport-belt", "underground-belt"): 20, "fast-inserter": 2}
        monkeypatch.setattr(live_base, "available_items", lambda *_a: stock)
        actions, selected, reused = stage_transport._plan_belt_transport(
            object(), "nauvis", "player", "copper-plate", *endpoints,
            reuse_existing=False, max_belt_route_tiles=210, required_belt_type=tier,
        )
        assert selected == tier and not reused
        assert not (Counter(action["entity"] for action in actions) - Counter(stock))
        assert 190 < _assert_connected(actions, evidence, tier, occupied) <= 210
        with pytest.raises(stage_transport.StuckError, match="CityPlanner rail handoff"):
            stage_transport._plan_belt_transport(
                object(), "nauvis", "player", "copper-plate", *endpoints,
                reuse_existing=False, max_belt_route_tiles=190, required_belt_type=tier,
            )


def test_cable_service_prices_both_inserters_before_funded_submission(monkeypatch):
    evidence = EVIDENCE["routes"][0]
    occupied = _route_world(monkeypatch, evidence)
    stock = {"transport-belt": 200, "underground-belt": 20, "fast-inserter": 1}
    monkeypatch.setattr(live_base, "available_items", lambda *_a: stock)
    monkeypatch.setattr(live_base, "unpowered_entities", lambda *_a: [])
    monkeypatch.setattr(stage_transport, "_wait_for_ghosts", lambda *_a, **_k: 0)
    submitted = []
    monkeypatch.setattr(stage_transport, "_submit", lambda *a, **k: submitted.append((a[3], k)))

    def ensure():
        return stage_transport.ensure_ingredient_transport(
            object(), object(), "nauvis", "player", "copper-cable", "copper-plate",
            tuple(evidence["source"]), tuple(evidence["feed"]), 6, lambda _: None,
            max_belt_route_tiles=200,
        )

    with pytest.raises(MaterialShortage) as caught:
        ensure()
    assert caught.value.required["fast-inserter"] == 2
    assert not submitted

    stock["fast-inserter"] = 2
    assert ensure() > 0
    [(plan, options)] = submitted
    assert options["require_funded"]
    _assert_connected(plan["phases"][0]["actions"], evidence, "transport-belt", occupied)


@pytest.mark.parametrize("evidence", EVIDENCE["stone"], ids=["03", "08"])
def test_archived_stone_row_refusal_reuses_only_unchanged_site_geometry(monkeypatch, evidence):
    shared = EVIDENCE["stone"][0]
    reserved = frozenset(_tiles(shared["reserved_rows"]))
    occupied = set(reserved)
    # The packet has no occupancy readback for the failed survey. Model the
    # recorded site refusal with a blocked approach beside the owned row.
    occupied.update((x, -72) for x in range(43, 74))
    # The initial exports aggregate ore into four-tile buckets, with some
    # mixed buckets. Expand those samples conservatively for this simulated survey.
    ore = {}
    for x, y, item in shared["resource_samples"]:
        for tile in _box_tiles((x - 2, y - 2), (x + 2, y + 2)):
            ore.setdefault(tile, set()).add(item)
    stone_tiles = {tile for tile, items in ore.items() if "stone" in items}
    minimum = (min(x for x, _ in stone_tiles) + 0.5, min(y for _, y in stone_tiles) + 0.5)
    maximum = (max(x for x, _ in stone_tiles) + 0.5, max(y for _, y in stone_tiles) + 0.5)
    district, head = tuple(evidence["district"]), tuple(evidence["haul_head"])
    owned = extraction_state.ResourceMine(
        district, 6, row_capacity=6, first_column_x=district[0],
        haul_head=head, growth_direction=-1,
    )
    patch = resource_patches.ResourcePatch(district, minimum, maximum, 200_000)
    stage_extraction.clear_new_mine_cache()
    monkeypatch.setattr(extraction_state, "find_resource_mines", lambda *_a: [owned])
    monkeypatch.setattr(extraction_state, "resource_drill_count", lambda *_a: evidence["prior_total"])
    monkeypatch.setattr(extraction_state, "mining_productivity_bonus", lambda *_a: 0.3)
    monkeypatch.setattr(resource_patches, "patch_for_extraction", lambda *_a, **_k: patch)
    area_probes = []
    geometry_reads = []
    now = [0]

    def area_clear(_client, _surface, lower, upper):
        area_probes.append((lower, upper))
        return not occupied.intersection(_box_tiles(lower, upper))

    def footprint_has_resource(_client, _surface, item, centres):
        for x, y in centres:
            if not any(item in ore.get(tile, ()) for tile in _box_tiles((x - 1.5, y - 1.5), (x + 1.5, y + 1.5))):
                return False
            if any(ore.get(tile, set()) - {item} for tile in _box_tiles((x - 2.5, y - 2.5), (x + 2.5, y + 2.5))):
                return False
        return True

    def geometry(_client, _surface, lower, upper):
        geometry_reads.append((lower, upper))
        tiles = _box_tiles(lower, upper)
        return repr((sorted(tiles & occupied), sorted((tile, sorted(ore[tile])) for tile in tiles & ore.keys())))

    monkeypatch.setattr(live_base, "area_clear", area_clear)
    monkeypatch.setattr(live_base, "drill_footprints_have_resource", footprint_has_resource)
    monkeypatch.setattr(live_base, "mining_site_geometry", geometry)
    monkeypatch.setattr(stage_extraction.time, "monotonic", lambda: now[0])
    client = type("ReplayClient", (), {"command": None})()
    extraction_state.record_growth_limit(
        client, "nauvis", "stone", district[1], head, district[0], "arith_prefix",
    )

    def refuse(reservations=reserved):
        with pytest.raises(stage_extraction.DistrictExpansionUnbuildable) as caught:
            stage_extraction.plan_local_extraction(
                client, "nauvis", "player", "stone-brick", district, 3,
                belt_type="transport-belt", inserter_type="inserter", reuse_existing=False,
                owned_smelter_origin=(80, -92), reserved_tiles=reservations,
                link_route=lambda *_a: pytest.fail("The recorded site refusal preceded link planning"),
            )
        return caught.value.details

    first = refuse()
    first_probes = len(area_probes)
    repeat = refuse()
    assert len(area_probes) == first_probes

    assert first["rows_surveyed"] == 1
    assert first["row_limit"] == 8 and first["site_probe_limit"] == 300
    assert first["requested_drills"] == 12
    assert first["last_rejection"] == {"stage": "row", "reason": evidence["first_rejection"]}
    assert 0 < first_probes <= first["site_probe_limit"]
    assert first["site_bounds"] == geometry_reads[-1]
    assert repeat["rows_surveyed"] == 0 and repeat["recent_survey_reused"]
    assert repeat["last_rejection"] == first["last_rejection"]
    assert len(geometry_reads) == 3

    # An unrelated reservation leaves the local evidence usable. Occupancy,
    # ore, in-scope reservation, and expiry each force a fresh search.
    assert refuse(reserved | {(999, 999)})["rows_surveyed"] == 0
    changed_tile = next(tile for tile in _box_tiles(*first["site_bounds"]) if tile not in occupied)
    occupied.add(changed_tile)
    assert refuse()["rows_surveyed"] == 1
    ore.setdefault(changed_tile, set()).add("iron-ore")
    assert refuse()["rows_surveyed"] == 1
    assert refuse(reserved | {changed_tile})["rows_surveyed"] == 1
    now[0] += 61
    assert refuse(reserved | {changed_tile})["rows_surveyed"] == 1


def _box_tiles(lower, upper):
    return {
        (x, y)
        for x in range(math.floor(lower[0]), math.ceil(upper[0]))
        for y in range(math.floor(lower[1]), math.ceil(upper[1]))
    }
