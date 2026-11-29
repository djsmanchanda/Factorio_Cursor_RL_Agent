# Path: tests/test_checkpoint_restart_state.py | Purpose: Verify restart state persistence for packet-cap-12 labs and continuation dedicated science rows.
from __future__ import annotations

import copy
import json
import math
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator import dedicated_science as science
from orchestrator import live_base
from orchestrator.checkpoint_milestones import CheckpointEvaluator, FactorySnapshot
from orchestrator.checkpoint_restart_state import (
    _validate_research_labs,
    export_restart_state,
    import_restart_state,
    sidecar_registry,
)
from planners.plan_validation import actions
from planners.recipe_data import LINE_RECIPES, MACHINE_CAPABILITIES, MACHINE_SPEEDS
from planners.research_labs import PACK_LANES, belt_lab_row, lane_head, logistic_lab_row
from planners.transport_occupancy import Occupant, RouteOccupancy

pytestmark = pytest.mark.fast
CATALOG = Path(__file__).parent / "fixtures/player_recipe_catalog.json"


@pytest.fixture
def recipe_catalog():
    dictionaries = (LINE_RECIPES, MACHINE_CAPABILITIES, MACHINE_SPEEDS)
    snapshots = [copy.deepcopy(data) for data in dictionaries]
    try:
        catalog = json.loads(CATALOG.read_text())
        science.install_catalog_line_recipes(catalog)
        science.install_catalog_machines(catalog)
        yield
    finally:
        for data, snapshot in zip(dictionaries, snapshots, strict=True):
            data.clear()
            data.update(snapshot)


def test_lab_sidecar_validation_accepts_up_to_twelve_and_rejects_thirteen():
    packs = dict.fromkeys(PACK_LANES, 1)
    for count in (1, 6, 12):
        plan = {**logistic_lab_row(count, packs), "surface": "nauvis", "force": "player"}
        data = json.dumps({"baseline_labs": 9, "packets": [
            {"id": "research_labs_0", "count": count, "complete": True, "plan": plan},
        ]}).encode()
        _validate_research_labs(data, dedicated=False)
    too_many = {**logistic_lab_row(12, packs), "surface": "nauvis", "force": "player"}
    with pytest.raises(ValueError):
        _validate_research_labs(json.dumps({"baseline_labs": 0, "packets": [
            {"id": "research_labs_0", "count": 13, "complete": True, "plan": too_many},
        ]}).encode(), dedicated=False)


def test_continuation_dedicated_science_and_twelve_lab_packet_persist_across_restart(
    monkeypatch, tmp_path, recipe_catalog,
):
    episode_id = "restart-mp4"
    src_output = tmp_path / "src/script-output"
    dst_output = tmp_path / "dst/script-output"
    src_output.mkdir(parents=True)
    dst_output.mkdir(parents=True)

    # Build a 12-lab belt packet sidecar.
    packs = dict.fromkeys(PACK_LANES, 1)
    lab_plan = {**belt_lab_row(12, packs, origin=(8, 42)), "surface": "nauvis", "force": "player"}
    lab_sources = {pack: [0.5, lane_head((8, 42), pack)[1], "east"] for pack in PACK_LANES}
    for pack, src in lab_sources.items():
        lab_plan["phases"].append({"name": "supply_" + pack, "actions": [
            {"action_type": "place_ghost", "entity": "transport-belt", "direction": "east",
             "position": {"x": src[0] + d, "y": src[1]}} for d in range(1, 8)
        ]})
    lab_record = {"baseline_labs": 9, "packets": [
        {"id": "belt_research_labs_0", "count": 12, "origin": [8, 42], "complete": True,
         "plan": lab_plan, "sources": lab_sources},
    ]}

    # Build a multi-segment dedicated science row (advanced-circuit at [94, 53] + continuation across x=99).
    item = "advanced-circuit"
    consumers = {"chemical-science-pack"}
    sources = {
        "plastic-bar": [93.5, 51.5, "south"],
        "copper-cable": [89.5, 60.5, "east"],
        "electronic-circuit": [92.5, 55.5, "north"],
    }
    plan0, ports0, feeds0 = science._row_layout(item, (94, 53), 0, 1, consumers)
    for ing, (dst, hd) in feeds0.items():
        plan0["phases"].append({"name": "feed_" + ing, "actions": [science._ghost("transport-belt", dst, hd)]})
    record = {"version": 2, "episode_id": episode_id, "rows": {
        item: {"origin": [94, 53], "sources": sources, "ports": ports0,
               "packets": [{"count": 1, "plan": plan0, "ack": science.plan_sha256(plan0)}]}
    }}
    occupied = [
        Occupant("live_entity", science.entity_footprint_tiles(a), name=a["entity"],
                 direction=a.get("direction"), underground_type=a.get("underground_type"))
        for a in actions(plan0)
    ]
    for src in sources.values():
        occupied.append(Occupant("live_entity", frozenset({(math.floor(src[0]), math.floor(src[1]))}),
                                 name="transport-belt", direction=src[2]))
    for rail_x in (99, 102):
        for y in range(45, 71):
            occupied.append(Occupant("live_entity", frozenset({(rail_x, y)}),
                                     name="transport-belt", direction="south"))
    monkeypatch.setattr(live_base, "transport_occupancy_snapshot",
                        lambda *_, **__: SimpleNamespace(occupancy=RouteOccupancy(tuple(occupied))))
    monkeypatch.setattr(live_base, "belt_underground_reach", lambda *_: 5)
    monkeypatch.setattr(live_base, "occupied_tiles",
                        lambda _c, _s, low, high: {t for o in occupied for t in o.tiles
                                                   if low[0] <= t[0] < high[0] and low[1] <= t[1] < high[1]})
    monkeypatch.setattr(live_base, "find_clear_areas", lambda _c, _s, anchors, *_, **__: {anchors[2]: (103, 52)})

    session = SimpleNamespace(script_output=src_output, episode_id=episode_id, client=None)
    pkt1 = science._build_packet(session, item, record["rows"][item], sources, consumers, 5, record)
    pkt1["ack"] = science.plan_sha256(pkt1["plan"])
    science._save(session, record)

    # Create required non-optional sidecars + optional belt_research_labs & dedicated_science.
    src_reg = sidecar_registry(src_output, episode_id)
    src_reg["material_reservations"].parent.mkdir(parents=True, exist_ok=True)
    src_reg["material_reservations"].write_text(json.dumps({"reserved": {}}))
    src_reg["steel_seed"].write_text("{}")
    src_reg["steel_district"].write_text("{}")
    src_reg["research_labs"].write_text(json.dumps({"baseline_labs": 0, "packets": []}))
    src_reg["bootstrap_work"].parent.mkdir(parents=True, exist_ok=True)
    src_reg["bootstrap_work"].write_text("{}")
    src_reg["oil_transaction"].parent.mkdir(parents=True, exist_ok=True)
    src_reg["oil_transaction"].write_text("{}")
    src_reg["belt_research_labs"].write_text(json.dumps(lab_record))

    baseline = FactorySnapshot()
    bundle = export_restart_state(src_output, episode_id, "mods-v1", baseline, [baseline], CheckpointEvaluator())
    import_restart_state(bundle, dst_output, episode_id=episode_id, mod_scope="mods-v1")

    dst_reg = sidecar_registry(dst_output, episode_id)
    assert dst_reg["belt_research_labs"].read_bytes() == src_reg["belt_research_labs"].read_bytes()
    assert dst_reg["dedicated_science"].read_bytes() == src_reg["dedicated_science"].read_bytes()
    restored = science.decode_science_record(dst_reg["dedicated_science"].read_bytes(), episode_id)
    assert restored["rows"][item]["packets"][1]["origin"] == [105, 53]


def test_shared_intermediates_optional_v5_sidecar_roundtrip_and_fail_closed(tmp_path):
    from orchestrator.stage_transport import (
        allocate_shared_consumer_port,
        decode_shared_intermediates_record,
        register_common_source_extension,
        register_shared_row_supply,
    )

    episode_id = "restart-shared-v5"
    src_output = tmp_path / "src/script-output"
    dst_output = tmp_path / "dst/script-output"
    src_output.mkdir(parents=True)
    dst_output.mkdir(parents=True)

    src_reg = sidecar_registry(src_output, episode_id)
    src_reg["material_reservations"].parent.mkdir(parents=True, exist_ok=True)
    src_reg["material_reservations"].write_text(json.dumps({"reserved": {}}))
    src_reg["steel_seed"].write_text("{}")
    src_reg["steel_district"].write_text("{}")
    src_reg["research_labs"].write_text(json.dumps({"baseline_labs": 0, "packets": []}))
    src_reg["bootstrap_work"].parent.mkdir(parents=True, exist_ok=True)
    src_reg["bootstrap_work"].write_text("{}")
    src_reg["oil_transaction"].parent.mkdir(parents=True, exist_ok=True)
    src_reg["oil_transaction"].write_text("{}")

    register_shared_row_supply(
        src_output, episode_id,
        item="iron-gear-wheel",
        layout_sha256="a" * 64,
        belt_type="fast-transport-belt",
        flow_direction="east",
        surplus_provider=(10.5, 8.5),
        splitter_position=(9.5, 6.0),
        output_priority="left",
        priority_trunk=[11.5, 5.5, "east"],
    )
    register_common_source_extension(
        src_output, episode_id,
        item="iron-gear-wheel",
        source_outlet=(-39.5, 203.5, "east"),
    )
    port_ec = allocate_shared_consumer_port(
        src_output, episode_id,
        item="iron-gear-wheel",
        consumer_key="electronic-circuit",
        destination=(40.5, 10.5),
    )
    port_tb = allocate_shared_consumer_port(
        src_output, episode_id,
        item="iron-gear-wheel",
        consumer_key="transport-belt",
        destination=(50.5, 10.5),
    )
    assert port_ec["port"] != port_tb["port"]
    assert port_ec["splitter_position"] != port_tb["splitter_position"]

    baseline = FactorySnapshot()
    bundle = export_restart_state(src_output, episode_id, "mods-v1", baseline, [baseline], CheckpointEvaluator())
    assert "shared_intermediates" in bundle["sidecars"]
    import_restart_state(bundle, dst_output, episode_id=episode_id, mod_scope="mods-v1")

    dst_reg = sidecar_registry(dst_output, episode_id)
    assert dst_reg["shared_intermediates"].read_bytes() == src_reg["shared_intermediates"].read_bytes()
    restored = decode_shared_intermediates_record(dst_reg["shared_intermediates"].read_bytes(), episode_id)
    assert set(restored["rows"]["iron-gear-wheel"]["consumer_ports"]) == {"electronic-circuit", "transport-belt"}
    assert restored["rows"]["iron-gear-wheel"]["common_sources"] == [[-39.5, 203.5, "east"]]

    # Tampered sidecar (foreign episode) fails closed and writes nothing.
    tampered = copy.deepcopy(bundle)
    raw = json.loads(dst_reg["shared_intermediates"].read_text())
    raw["episode_id"] = "foreign-episode"
    import base64
    import hashlib
    encoded = json.dumps(raw).encode()
    tampered["sidecars"]["shared_intermediates"]["nauvis-player.json"] = {
        "sha256": hashlib.sha256(encoded).hexdigest(),
        "base64": base64.b64encode(encoded).decode("ascii"),
    }
    bad_dst = tmp_path / "bad/script-output"
    bad_dst.mkdir(parents=True)
    with pytest.raises(ValueError):
        import_restart_state(tampered, bad_dst, episode_id=episode_id, mod_scope="mods-v1")
    assert not any(bad_dst.rglob("*"))
