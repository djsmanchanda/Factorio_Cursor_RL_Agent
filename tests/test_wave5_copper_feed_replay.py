# Path: tests/test_wave5_copper_feed_replay.py | Purpose: Replay the recorded Wave 5 copper feed failures offline.

from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab, live_base, stage_recovery as recovery
from tests.test_owned_stage_feed_recovery import RECIPE, select

pytestmark = pytest.mark.deterministic


@pytest.mark.parametrize("sample_direction", [0, 8])
def test_wave5_copper_bridge_preserves_existing_corner(monkeypatch, sample_direction):
    """Replay the recorded belt geometry, with north pickup as a genuine-tap control."""
    from orchestrator import stage_transport
    from planners.belt_bridge import bridge_belt_to_chest, bridge_blocked_tiles

    source, feed = (58.5, 44.5), (-13.5, 21.5)
    belt_path = {
        **{(x + .5, 42.5): "west" for x in range(15, 59)},
        **{(14.5, y + .5): "north" for y in range(20, 43)},
        **{(x + .5, 19.5): "west" for x in range(-14, 15)},
    }
    chest = {"name": "passive-provider-chest", "type": "logistic-container", "force": "player"}
    entities = {
        **dict.fromkeys(belt_path, {"name": "transport-belt", "type": "transport-belt"}),
        source: chest,
        feed: {"name": "steel-chest", "type": "container"},
        (58.5, 43.5): {"name": "fast-inserter", "type": "inserter"},
        (-13.5, 20.5): {"name": "fast-inserter", "type": "inserter"},
    }
    occupied = {(int(x // 1), int(y // 1)) for x, y in entities}
    client = SimpleNamespace(command=lambda *_: "")
    monkeypatch.setattr(live_base, "entity_at", lambda _c, _s, p: entities.get(p))
    monkeypatch.setattr(live_base, "transport_belt_direction_at", lambda _c, _s, p: belt_path.get(p))
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *_: occupied.copy())
    monkeypatch.setattr(live_base, "available_items", lambda *_: {
        "transport-belt": 1000, "underground-belt": 1000, "fast-inserter": 20,
    })
    monkeypatch.setattr(live_base, "entity_signatures_at", lambda *_: {
        (58.5, 43.5): {"name": "fast-inserter", "direction": sample_direction},
    })
    tap = stage_transport._through_belt_source(client, "nauvis", "copper-plate", source)
    assert tap == ((15.5, 42.5) if sample_direction == 0 else None)

    # Both seq_shared seeds recorded this corner as the old planner's forced exit.
    with pytest.raises(ValueError, match=r"\(14.5, 42.5\) sit on a corner"):
        bridge_belt_to_chest(
            (15.5, 42.5), feed, entry_direction="west", exit_direction="west",
            blocked_tiles=occupied - {(15, 42)}, belt_type="transport-belt",
        )
    actions, _, uses_belt = stage_transport._plan_belt_transport(
        client, "nauvis", "player", "copper-plate", source, feed,
        reuse_existing=True, max_belt_route_tiles=None,
    )
    assert not uses_belt
    assert not (bridge_blocked_tiles(actions) & occupied)
    assert all(action["action_type"] != "remove_entity" for action in actions)


def test_wave5_owned_cable_repair_uses_released_refinery_provider(tmp_path, monkeypatch):
    """Replay s99607 at tick 734400 through the upstream full-output receipt."""
    from orchestrator import stage_transport

    inv, _, feed, _ = select(tmp_path, count=6, origin=(-10, 23))
    row = [(-8.5 + 3 * i, 26.5) for i in range(6)]
    assert feed == (-13.5, 21.5)
    wrong_provider = (58.5, 44.5)
    refinery_provider = (97.5, -93.5)
    cable_provider = (9.5, 29.5)
    district = SimpleNamespace(lifecycle_state="released", replacement_provider=refinery_provider,
                               surface="nauvis", force="player")
    furnace_positions = (
        (85.5, -89.5), (85.5, -86.5), (85.5, -83.5),
        (91.5, -89.5), (91.5, -86.5), (91.5, -83.5), (66.5, 22.5),
    )
    furnaces = SimpleNamespace(
        machine_positions=furnace_positions, machine_count=7, working_count=0,
        output_position=furnace_positions[-1],
    )
    cable = SimpleNamespace(machine_positions=tuple(row), machine_count=6, working_count=0,
                            output_position=cable_provider)
    statuses = dict.fromkeys(row, "item_ingredient_shortage")
    submitted = []
    provider = {"name": "passive-provider-chest", "type": "logistic-container", "force": "player"}
    entities = {feed: {"name": "steel-chest", "type": "container"},
                wrong_provider: provider, refinery_provider: provider}
    bridge = SimpleNamespace(operation_invocations=inv)
    monkeypatch.setattr(ab, "_bootstrap_state", lambda item: district if item == "copper-plate" else None)
    monkeypatch.setattr(ab, "bring_stage_up", lambda *a, **kw: None)
    monkeypatch.setattr(ab, "_existing_stage_chests", lambda *_: [])
    monkeypatch.setattr(live_base, "entity_statuses", lambda _c, _s, ps: {
        p: statuses.get(p, "full_output") for p in ps
    })
    monkeypatch.setattr(live_base, "nearest_pole_on_other_network", lambda *_: None)
    monkeypatch.setattr(live_base, "nearest_container", lambda _c, _s, _f, p, **kw:
                        wrong_provider if p in furnaces.machine_positions else cable_provider)
    monkeypatch.setattr(live_base, "entity_at", lambda _c, _s, p: entities.get(p))
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *_: {(97, -94), (-14, 21), (58, 44)})
    monkeypatch.setattr(live_base, "available_items", lambda *_: {
        "transport-belt": 1000, "underground-belt": 1000, "fast-inserter": 20,
    })
    monkeypatch.setattr(live_base, "unpowered_entities", lambda *_: [])
    monkeypatch.setattr(live_base, "machine_input_shortages", lambda *_: {"copper-plate": 1})
    monkeypatch.setattr(recovery, "ensure_shared_consumer_outlet", lambda *a, **kw: None)
    monkeypatch.setattr(stage_transport, "_wait_for_ghosts", lambda *a, **kw: 0)
    monkeypatch.setattr(stage_transport, "_submit", lambda _c, _b, _s, plan, *a, **kw:
                        submitted.extend(plan["phases"][0]["actions"]))

    def repair(item, line):
        return ab._repair_stalled_line(
            object(), bridge, "nauvis", "player", item, (0, 0), lambda _: None,
            SimpleNamespace(existing=line), mall_provider=None, upgrade_bootstrap=False,
        )

    def diagnose(*_a, **_kw):
        loader = submitted[0]
        direction = stage_transport.DIRECTION_VECTORS[loader["direction"]]
        pickup = (loader["position"]["x"] + direction[0], loader["position"]["y"] + direction[1])
        if pickup != refinery_provider:
            return list(statuses.items())
        statuses[row[0]] = "working"
        return []

    monkeypatch.setattr(ab, "ensure_produced", lambda _c, _b, _s, _f, item, *a, **kw:
                        repair(item, furnaces))
    monkeypatch.setattr(recovery, "_diagnose_machines", diagnose)
    assert repair(RECIPE, cable) == cable_provider
