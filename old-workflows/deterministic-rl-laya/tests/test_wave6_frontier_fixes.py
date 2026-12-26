# Path: tests/test_wave6_frontier_fixes.py | Purpose: Focused regressions for Wave 6 frontier fixes (steel trunk_port feed key, native trunk-head direction, trunk outlet tunnel, raw-input loan retry).
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from orchestrator import autonomous_builder as ab
from orchestrator import foundation_plate_trunks as trunks
from orchestrator import live_base, science_feedstocks
from orchestrator.operation_session import DeterministicSession
from orchestrator.session_config import OperationSessionConfig, use_session_config
from orchestrator.stage_transport import next_shared_consumer_port, shared_consumer_placements
from orchestrator.work_state import WorkStateSignal
from planners.transport_occupancy import Occupant, RouteOccupancy
from training.laya_clean_runner import Settings
from training.laya_ops_runner import apply_site_retry_facts

pytestmark = pytest.mark.deterministic

ROOT = Path(__file__).resolve().parents[1]
NATIVE = {"north": 0, "east": 4, "south": 8, "west": 12}  # entity_signatures_at reports these integers
IRON_TRUNK = SimpleNamespace(recipe="iron-plate", origin=[-61.0, -10.0], variant="basic", vertical_mirror=True,
                             furnace_count=6)


def _belt(tile, direction, name="transport-belt", **kw):
    return Occupant("live_entity", frozenset({tile}), name=name, direction=direction, **kw)


def test_plan_steel_district_keys_trunk_port_feed_without_type_error(monkeypatch):
    """C0-w5_frontier-s206152: 12x `unhashable type: 'list'` on op.steel.promote / op.produce.steel-plate."""
    monkeypatch.setattr(ab, "_bootstrap_state", lambda _recipe: SimpleNamespace(replacement_provider=(14.5, -21.5)))
    monkeypatch.setattr(live_base, "entity_at", lambda *_a: None)
    monkeypatch.setattr(ab, "_steel_district_collision", lambda *_a, **_kw: None)
    routes = []

    def _route(_c, _s, _f, item, source, destination, **kw):
        routes.append((item, source, kw["through_flow_direction"]))
        return [{"action_type": "place_ghost", "entity": "transport-belt", "direction": "south",
                 "position": {"x": source[0], "y": source[1]}}], None, None

    with patch("orchestrator.stage_transport._through_belt_source", return_value=None), \
            patch("orchestrator.stage_transport._plan_belt_transport", _route):
        found, collision = ab._plan_steel_district(
            object(), "nauvis", "player", (100.0, 100.0), set(), None, trunk_port=(21.5, -21.5, "south"),
        )

    assert collision is None and found is not None
    site = found["site"]
    # The persisted site stays JSON-shaped (a list), comparable with a site reloaded from disk.
    assert site["feed"] == "trunk_port" and site["trunk_port"] == [21.5, -21.5]
    assert json.loads(json.dumps(site)) == site
    assert routes[0] == ("iron-plate", (21.5, -20.5), "south")
    assert found["plan"]["phases"][-1]["name"] == "steel_iron_feed"
    with pytest.raises(TypeError):  # the Wave 5 key shape
        hash(tuple({"feed": "trunk_port", "trunk_port": [21.5, -21.5]}.items()))


def _s99615_row():
    """C0-w5_frontier-s99615 iron-plate trunk: gear, stick, transport-belt, then the blocked pipe port (_3)."""
    row = trunks._new_row(IRON_TRUNK, "transport-belt", corridor=36)  # the live 36-tier outlet axis
    for consumer, rate in (("iron-gear-wheel", 0.55), ("iron-stick", 0.5), ("transport-belt", 0.125), ("pipe", 0.1)):
        row["consumer_ports"][consumer] = {**next_shared_consumer_port(row), "rate": rate}
    return row


def test_trunk_head_bypass_reads_native_integer_direction_on_s99615(monkeypatch):
    """C0-w5_frontier-s99615: 49x `foundation_branch_iron-plate_3: blocked plate trunk placement`."""
    from orchestrator.stage_transport import belt_discharges

    row = _s99615_row()
    trunks._verify_row(IRON_TRUNK, row)
    assert row["priority_trunk"] == [16.5, -22.5, "east"]
    assert row["consumer_ports"]["transport-belt"]["trunk_continuation"] == [25.5, -22.5, "east"]
    assert row["consumer_ports"]["pipe"]["splitter_position"] == [26.5, -22.0]
    head = (25.5, -22.5)
    # Live trunk tail plus the iron-stick row's northbound feed column at x=26 (saved invocation 311e479a).
    occupants = [_belt((24, -23), "east"), _belt((25, -23), "east"), _belt((24, -22), "south"),
                 _belt((24, -21), "south", name="underground-belt", underground_type="input"),
                 _belt((24, -20), "east"), _belt((25, -20), "east")]
    occupants += [_belt((26, y), "north") for y in range(-25, -19)]
    occ = RouteOccupancy(tuple(occupants))
    # Only the trunk's own eastbound belt flows into the head tile (25, -23).
    assert {h for t, h in belt_discharges(occupants) if t == (25, -23)} == {"east"}
    monkeypatch.setattr(live_base, "entity_signatures_at", lambda _c, _s, _f, positions: {
        p: ({"name": "transport-belt", "direction": NATIVE["east"]} if p == head else {"name": "NONE"})
        for p in positions
    })
    monkeypatch.setattr(live_base, "belt_underground_reach", lambda _c, _b: 5)
    monkeypatch.setattr(live_base, "transport_occupancy_snapshot", lambda *_a, **_kw: SimpleNamespace(occupancy=occ))
    monkeypatch.setattr(science_feedstocks, "_district_reserved_tiles", lambda _b: set())  # verified on saved districts
    monkeypatch.setattr(science_feedstocks, "owned_feedstock_power_tiles", lambda *_a, **_kw: set())
    monkeypatch.setattr(science_feedstocks, "_placeable", lambda _c, acts: all(
        int(a["position"]["x"] // 1) != 26 for a in acts))
    args = (object(), SimpleNamespace(), "nauvis", "player", row, "pipe", head, "foundation_branch_iron-plate_3")

    with use_session_config(OperationSessionConfig(trunk_head_underground_bypass=False)):
        assert trunks._bypass_unbuilt_branch(*args) is None
    with use_session_config(OperationSessionConfig(trunk_head_underground_bypass=True)):
        bypass = trunks._bypass_unbuilt_branch(*args)
    assert bypass is not None and bypass["head_underground"] is True and bypass["trunk_gap"] == 2
    assert bypass["splitter_position"] == [28.5, -22.0] and bypass["port"] == [29.5, -21.5, "south"]
    placements = shared_consumer_placements(row, bypass)
    assert [(a["position"]["x"], a["position"]["y"], a["underground_type"]) for a in placements[-2:]] == [
        (25.5, -22.5, "input"), (27.5, -22.5, "output")]

    submitted = []
    monkeypatch.setattr(trunks, "_submit", lambda _c, _b, _s, plan, name, _e, **_kw: submitted.append(name))
    with pytest.raises(WorkStateSignal):
        trunks._retire_head_belt_if_present(object(), SimpleNamespace(), "nauvis", "player", row, bypass,
                                            placements, "foundation_branch_iron-plate_3", lambda _m: None)
    assert submitted == ["foundation_branch_iron-plate_3_retire_head"]
    # A northbound belt at the head is not the owned head: leave it.
    monkeypatch.setattr(live_base, "entity_signatures_at", lambda _c, _s, _f, positions: {
        p: {"name": "transport-belt", "direction": NATIVE["north"]} for p in positions})
    trunks._retire_head_belt_if_present(object(), SimpleNamespace(), "nauvis", "player", row, bypass,
                                        placements, "foundation_branch_iron-plate_3", lambda _m: None)
    assert submitted == ["foundation_branch_iron-plate_3_retire_head"]


def _s206153_world(tmp_path, monkeypatch, *, ac_bridge=True):
    """C0-w5_frontier-s206153: gear outlet (18.5, -21.5) south faces the westbound AC->PM bridge on y=-20.5."""
    bridge = SimpleNamespace(episode_id="laya-C0-w5_frontier-s206153", script_output=tmp_path)
    row = trunks._new_row(IRON_TRUNK, "transport-belt", corridor=36)
    row["consumer_ports"]["iron-gear-wheel"] = {**next_shared_consumer_port(row), "rate": 0.2}
    assert row["consumer_ports"]["iron-gear-wheel"]["port"] == [18.5, -21.5, "south"]
    path = trunks._path(bridge, "nauvis", "player")
    path.parent.mkdir(parents=True, exist_ok=True)
    trunks._save(path, bridge.episode_id, "nauvis", "player", {"iron-plate": row})
    occupants = [_belt((16, -23), "east"), _belt((17, -23), "east", name="splitter"),
                 _belt((17, -22), "east", name="splitter"), _belt((18, -23), "east"), _belt((19, -23), "east"),
                 _belt((18, -22), "south")]
    if ac_bridge:
        occupants += [_belt((x, -21), "west") for x in range(11, 31)]
    occ = RouteOccupancy(tuple(occupants))
    monkeypatch.setattr(live_base, "belt_underground_reach", lambda _c, _b: 5)
    monkeypatch.setattr(live_base, "transport_occupancy_snapshot", lambda *_a, **_kw: SimpleNamespace(occupancy=occ))
    monkeypatch.setattr(live_base, "entity_signatures_at", lambda _c, _s, _f, positions: {
        p: {"name": "transport-belt", "direction": NATIVE["south"]} for p in positions})
    monkeypatch.setattr(science_feedstocks, "_district_reserved_tiles", lambda _b: set())
    monkeypatch.setattr(science_feedstocks, "owned_feedstock_power_tiles", lambda *_a, **_kw: set())
    monkeypatch.setattr(science_feedstocks, "_placeable", lambda _c, _acts: True)
    submitted = []
    monkeypatch.setattr(trunks, "_submit", lambda _c, _b, _s, plan, name, _e, **_kw: submitted.append((name, plan)))
    return bridge, path, submitted


def test_trunk_outlet_tunnels_under_foreign_approach_on_s206153(tmp_path, monkeypatch):
    """C0-w5_frontier-s206153: `source tile (18, -21) is not a legal district interface` (5x red-science wait)."""
    bridge, path, submitted = _s206153_world(tmp_path, monkeypatch)
    port = (18.5, -21.5, "south")
    call = lambda **kw: trunks.outlet_route_source(object(), bridge, "nauvis", "player", "iron-plate", port,
                                                   emit=lambda _m: None, **kw)
    before = path.read_bytes()

    with use_session_config(OperationSessionConfig(trunk_outlet_source_interface=False)):
        assert call(convert=True) == port
    with use_session_config(OperationSessionConfig(trunk_outlet_source_interface=True)):
        assert call(convert=False) == port  # a row with packets never converts
    assert path.read_bytes() == before and submitted == []

    with use_session_config(OperationSessionConfig(trunk_outlet_source_interface=True)):
        with pytest.raises(WorkStateSignal) as wait:
            call(convert=True)
        assert wait.value.code == "science_source_construction"
        assert wait.value.details["outlet_tunnel"] == 2
        # Retire the standing outlet belt; the next endpoint pass installs the pair.
        assert [name for name, _ in submitted] == ["foundation_branch_iron-plate_0_retire_outlet"]
        action = submitted[0][1]["phases"][0]["actions"][0]
        assert action["action_type"] == "remove_entity" and action["position"] == {"x": 18.5, "y": -21.5}
        assert call(convert=False) == [18.5, -19.5, "south"]

    rows = trunks._load(path, bridge.episode_id)  # _verify_row accepts the persisted tunnel
    entry = rows["iron-plate"]["consumer_ports"]["iron-gear-wheel"]
    assert entry["outlet_tunnel"] == 2 and entry["port"] == [18.5, -21.5, "south"]
    placements = shared_consumer_placements(rows["iron-plate"], entry)
    assert [(a["entity"], a["position"]["x"], a["position"]["y"], a["direction"], a.get("underground_type"))
            for a in (placements[3], placements[-1])] == [
        ("underground-belt", 18.5, -21.5, "south", "input"), ("underground-belt", 18.5, -19.5, "south", "output")]
    for bad in (1, 9, True, 2.0):
        broken = {**rows["iron-plate"], "consumer_ports": {"iron-gear-wheel": {**entry, "outlet_tunnel": bad}}}
        with pytest.raises(ValueError):
            trunks._verify_row(IRON_TRUNK, broken)


def test_trunk_outlet_keeps_clear_approach_and_head_entrance_index(tmp_path, monkeypatch):
    bridge, path, submitted = _s206153_world(tmp_path, monkeypatch, ac_bridge=False)
    port = (18.5, -21.5, "south")
    with use_session_config(OperationSessionConfig(trunk_outlet_source_interface=True)):
        assert trunks.outlet_route_source(object(), bridge, "nauvis", "player", "iron-plate", port,
                                          convert=True, emit=lambda _m: None) == port
    assert submitted == [] and "outlet_tunnel" not in trunks._load(path, bridge.episode_id)["iron-plate"][
        "consumer_ports"]["iron-gear-wheel"]

    # A head-underground port that later tunnels its outlet keeps its head entrance ahead of the exit.
    row = _s99615_row()
    del row["consumer_ports"]["pipe"]
    port = {**next_shared_consumer_port(row, trunk_gap=2, head_underground=True), "rate": 0.1, "outlet_tunnel": 2}
    placements = shared_consumer_placements(row, port)
    retired = []
    monkeypatch.setattr(live_base, "entity_signatures_at", lambda _c, _s, _f, positions: {
        p: {"name": "transport-belt", "direction": NATIVE["east"]} for p in positions})
    monkeypatch.setattr(trunks, "_submit", lambda _c, _b, _s, plan, name, _e, **_kw: retired.append(plan))
    with pytest.raises(WorkStateSignal):
        trunks._retire_head_belt_if_present(object(), SimpleNamespace(), "nauvis", "player", row, port, placements,
                                            "foundation_branch_iron-plate_3", lambda _m: None)
    assert retired[0]["phases"][0]["actions"][0]["position"] == {"x": 25.5, "y": -22.5}


def test_raw_input_loan_retry_marks_unchanged_only_while_raw_input_absent():
    """C0-w5_frontier-s206159: 32 boiler/stone-furnace `loan_raw_input_unavailable` refusals on raw stone."""
    params = {"item": "boiler"}
    refusal = {"operation": "produce", "option_id": "op.produce.boiler", "params": params, "ok": False,
               "code": "loan_raw_input_unavailable", "tick": 711579,
               "details": {"target": "boiler", "required": 5, "raw_inputs": {"stone": 5}}}

    def retry(history, stock, enabled=True):
        option = {"family": "produce", "option_id": "op.produce.boiler", "params": params, "features": {}}
        menu = {"options": [option]}
        apply_site_retry_facts(menu, history, 712907, stock, {}, raw_input_retry=enabled)
        assert menu["options"] == [option]  # never filtered: exploration keeps the option
        return option["features"]

    assert retry([refusal], {"stone": 0}) == {"raw_input_unchanged": True, "unchanged_failure": True}
    assert retry([refusal], {}) == {"raw_input_unchanged": True, "unchanged_failure": True}
    assert not retry([refusal], {"stone": 0}, enabled=False).get("unchanged_failure")
    assert not retry([refusal], {"stone": 3}).get("unchanged_failure")
    newer = {"operation": "produce", "option_id": "op.produce.boiler", "params": params, "ok": True, "code": "producing"}
    assert not retry([refusal, newer], {"stone": 0}).get("unchanged_failure")
    for other in (dict(refusal, code="material_shortage"), dict(refusal, details={"raw_inputs": {}})):
        assert not retry([other], {"stone": 0}).get("raw_input_unchanged")


def test_wave6_settings_and_variant_jsons():
    assert Settings().ops_trunk_outlet_source_interface is False
    assert Settings().ops_suppress_raw_input_loan_retry is False
    assert OperationSessionConfig().trunk_outlet_source_interface is False
    assert DeterministicSession.trunk_outlet_source_interface_enabled is False

    variants = ROOT / "docs/rl/laya_variants"
    base = json.loads((variants / "ops-steel-seed-finite.json").read_text())
    for fname, flag in [("ops-steel-trunk-outlet-source-interface.json", "ops_trunk_outlet_source_interface"),
                        ("ops-steel-suppress-raw-input-loan-retry.json", "ops_suppress_raw_input_loan_retry")]:
        data = json.loads((variants / fname).read_text())
        assert data["variant_id"] == fname.removesuffix(".json")
        assert data["catalog"] == base["catalog"] and flag not in base["settings"]
        assert data["settings"] == {**base["settings"], flag: True}

    w5 = json.loads((variants / "ops-steel-w5-frontier.json").read_text())
    w6 = json.loads((variants / "ops-steel-w6-frontier.json").read_text())
    assert w6["variant_id"] == "ops-steel-w6-frontier" and w6["catalog"] == w5["catalog"]
    package2 = {flag: True for flag in ("ops_science_steel_power_fallback", "ops_verify_managed_ac_live",
                                        "ops_second_collector_own_corridor", "ops_steel_trunk_surplus_rate",
                                        "ops_network_aware_construction_funding")}
    assert w6["settings"] == {**w5["settings"], "ops_trunk_outlet_source_interface": True,
                              "ops_suppress_raw_input_loan_retry": True, **package2}
    assert set(w6["settings"]) <= set(Settings.__dataclass_fields__)
