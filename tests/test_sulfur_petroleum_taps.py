# Path: tests/test_sulfur_petroleum_taps.py | Purpose: Prove shared petroleum topology, replay, and native segment identity.
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator import chemical_survey, stage_chemical as chemical
from orchestrator.oil_transaction import OilTransactionStore
from orchestrator.work_state import WorkStateSignal
from planners.fluid_layouts import generate_fluid_machine_row
from planners.fluid_layout_search import oriented_fluid_machine_row


def segment(fluid, tiles):
    return {"fluid": fluid, "tiles": list(tiles), "separated_by_pump": False}


def pipe(tile, name="pipe", direction=None):
    action = {"action_type": "place_ghost", "entity": name,
              "position": {"x": tile[0] + 0.5, "y": tile[1] + 0.5}}
    if direction:
        action["direction"] = direction
    return action


def tiles(plan):
    return {(int(x // 1), int(y // 1)) for x, y in chemical._positions(plan, "pipe")}


def test_opening_petroleum_tap_pays_for_only_the_new_branch():
    refinery, plastic, sulfur = (0, 0), (24, 12), (22, 4)
    water, sulfur_water = (34, 14), (24, 4)
    foreign = [segment("petroleum-gas", [refinery, plastic, sulfur]),
               segment("water", [water, sulfur_water])]
    plastic_plan, plastic_segments, _ = chemical._route_oil_fluid_link(
        refinery, [plastic], "petroleum-gas", foreign=foreign, hard=set(),
        terrain_water=set(), existing_tiles=[],
    )
    foreign.extend(plastic_segments)
    old_sulfur, _, _ = chemical._route_oil_fluid_link(
        refinery, [sulfur], "petroleum-gas", foreign=foreign, hard=set(),
        terrain_water=set(), existing_tiles=[],
    )
    trunk = tiles(plastic_plan)
    tap, routes = chemical._route_sulfur_links(
        refinery, sulfur, water, sulfur_water, taps=trunk, trunk=trunk,
        other_gas=set(), foreign=foreign, hard=set(), terrain_water=set(),
    )
    gas, water_plan = [route[1] for route in routes]
    assert tap in trunk
    assert len(tiles(gas)) < len(tiles(old_sulfur))
    assert not (tiles(gas) & trunk)
    graph = trunk | tiles(gas) | {refinery, plastic, sulfur}
    connected = {refinery}
    frontier = [refinery]
    while frontier:
        x, y = frontier.pop()
        fresh = {(x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)} & graph - connected
        connected.update(fresh)
        frontier.extend(fresh)
    assert {plastic, sulfur} <= connected
    assert not any(abs(x - a) + abs(y - b) <= 1 for x, y in tiles(water_plan)
                   for a, b in graph)


def test_retry_refuses_foreign_or_disconnected_attachment(monkeypatch):
    feed = {"refineries": [(5.5, 5.5)], "headers": [(2, 2)], "source": (2, 1), "reused": False}
    taps = {(2, 2)}
    occupied = set()
    monkeypatch.setattr(chemical_survey, "petroleum_pipes", lambda *_: (taps, taps, taps))
    monkeypatch.setattr(chemical.live_base, "construction_entity_states", lambda *args: {})
    monkeypatch.setattr(chemical.live_base, "occupied_tiles", lambda *_a, **_k: occupied)
    chemical._verify_deferred_sulfur_feed(None, "nauvis", "player", feed)
    occupied.add((2, 1))
    with pytest.raises(WorkStateSignal, match="no longer on its verified segment"):
        chemical._verify_deferred_sulfur_feed(None, "nauvis", "player", feed)
    taps.add((2, 1))
    chemical._verify_deferred_sulfur_feed(None, "nauvis", "player", feed)


def test_deferred_sulfur_uses_only_the_standing_opening_refineries(tmp_path, monkeypatch):
    from tests.test_oil_transaction import _intent

    recipe = "basic-oil-processing"
    refinery = oriented_fluid_machine_row(
        recipe, 4, (-318, -39), direction="south", mirror="horizontal",
    )
    owned = tuple(chemical._positions(refinery, "oil-refinery"))
    dedicated = (-272.5, -105.5)
    standing = SimpleNamespace(machine_positions=[dedicated, *owned])
    bridge = SimpleNamespace(episode_id="opening", script_output=tmp_path / "script-output")
    intent = _intent()
    intent["plans"][2] = refinery
    OilTransactionStore.for_bridge(bridge, "nauvis", "player").save(intent, complete=True)
    monkeypatch.setattr(chemical.live_base, "find_line",
                        lambda _c, _s, _f, item, *_a, **_k: standing if item == recipe else None)
    monkeypatch.setattr(chemical.live_base, "entity_tile_indices",
                        lambda *_a: set().union(tiles(refinery), {
                            (int(x // 1), int(y // 1)) for x, y in chemical._positions(refinery, "pipe-to-ground")
                        }))
    monkeypatch.setattr(chemical.live_base, "nearest_entity_site",
                        lambda *_a: {"position": (-290.5, -10.5), "direction": "north"})
    monkeypatch.setattr(chemical.live_base, "occupied_tiles", lambda *_a, **_k: set())
    monkeypatch.setattr(chemical.live_base, "water_tiles", lambda *_a: set())

    header = (-319, -38)

    def survey(_client, _surface, _force, refineries, headers, *_bounds):
        taps = {header} if tuple(refineries) == owned and header in headers else set()
        return taps, taps, taps

    monkeypatch.setattr(chemical_survey, "petroleum_pipes", survey)
    client = SimpleNamespace(command=lambda *_: None)
    branch = chemical._plan_deferred_sulfur(client, bridge, "nauvis", "player", lambda _m: None)
    assert branch["feed"]["refineries"] == owned
    assert branch["feed"]["headers"][0] == header
    standing.machine_positions.remove(owned[-1])
    with pytest.raises(WorkStateSignal, match="planner-owned oil refinery cannot be recovered"):
        chemical._plan_deferred_sulfur(client, bridge, "nauvis", "player", lambda _m: None)


def test_installed_link_pipes_are_omitted_but_conflicting_pipes_refuse(monkeypatch):
    installed, pending = pipe((1, 1)), pipe((2, 1))
    right = pipe((3, 1), "pipe-to-ground", "east")
    wrong = pipe((4, 1), "pipe-to-ground", "west")
    plan = {"phases": [{"name": "link", "actions": [installed, pending, right, wrong]}]}
    monkeypatch.setattr(chemical.live_base, "construction_entity_states",
                        lambda *args: {point: "pending" if point[1][0] == 2.5 else "installed"
                                       for point in args[-1]})
    monkeypatch.setattr(chemical_survey, "pipeline_pipe_conflict",
                        lambda *args: "wrong-facing pipe" if wrong in args[-1] else None)
    with pytest.raises(WorkStateSignal, match="wrong-facing pipe"):
        chemical._omit_installed_pipeline_pipes(None, "nauvis", "player", "petroleum-gas", plan)
    compatible = {"phases": [{"name": "link", "actions": [installed, pending, right]}]}
    remaining = chemical._omit_installed_pipeline_pipes(None, "nauvis", "player", "petroleum-gas", compatible)
    assert remaining["phases"][0]["actions"] == [pending]
    assert plan["phases"][0]["actions"] == [installed, pending, right, wrong]


def test_deferred_sulfur_survives_normal_restart_without_opening_journal(tmp_path, monkeypatch):
    from orchestrator.checkpoint_milestones import CheckpointEvaluator, FactorySnapshot
    from orchestrator.checkpoint_restart_state import export_restart_state, import_restart_state, sidecar_registry
    from training.laya_ops_checkpoint import _sidecars

    identity = "laya-legacy-plastic"
    source = tmp_path / "source" / "server" / "script-output"
    target = tmp_path / "target" / "server" / "script-output"
    gas = {"phases": [{"name": "gas", "actions": [pipe((10, 15))]}]}
    water = {"phases": [{"name": "water", "actions": [pipe((9, 18))]}]}
    sulfur = generate_fluid_machine_row("sulfur", 2, 12, 15)
    chemical._publish_output_chest(sulfur)
    power, machines = chemical._split_plan_power(sulfur)
    ready = {"complete": False, "feed": {
        "refineries": [[5.5, 5.5]], "headers": [[6, 4]], "source": [10, 14], "reused": True,
    }, "packets": list(zip(chemical._SULFUR_PACKETS, [power, machines, gas, water], strict=True))}
    registered = sidecar_registry(source, identity)
    chemical._save_scale_oil_record(registered["scale_oil"], {"version": 1, "rows": [], "deferred_sulfur": ready})
    assert list(_sidecars(source.parents[1], identity)) == [registered["scale_oil"]]
    snapshot = FactorySnapshot.from_mapping({"tick": 0, "base_valid": True})
    scope = "factorio-2/legacy-plastic"
    bundle = export_restart_state(source, identity, scope, snapshot, [snapshot], CheckpointEvaluator())
    assert bundle["sidecars"]["oil_transaction"] == {}
    import_restart_state(bundle, target, episode_id=identity, mod_scope=scope)
    restored = sidecar_registry(target, identity)
    assert not restored["oil_transaction"].exists()
    assert restored["scale_oil"].read_bytes() == registered["scale_oil"].read_bytes()
    submissions = []
    monkeypatch.setattr(chemical, "_plan_deferred_sulfur", lambda *_: pytest.fail("resited partial branch"))
    monkeypatch.setattr(chemical, "_verify_deferred_sulfur_feed", lambda *args: None)
    monkeypatch.setattr(chemical, "_submit_oil_cell_packets",
                        lambda _c, _b, _s, _f, packets, *_a, **_k: submissions.extend(packets))
    monkeypatch.setattr(chemical, "_diagnose_machines", lambda *_a, **_k: [])
    bridge = SimpleNamespace(script_output=target, episode_id=identity)
    existing = {"plastic-bar": (1, 2)}
    result = chemical._extend_sulfur_stage(
        SimpleNamespace(command=lambda *_: None), bridge, "nauvis", "player", lambda *_a, **_k: None,
        lambda *_: None, existing,
    )
    assert "sulfur" in result
    assert chemical._load_scale_oil_record(restored["scale_oil"])["deferred_sulfur"]["complete"] is True
    assert [name for name, _ in submissions] == list(chemical._SULFUR_PACKETS)

    from tests.test_laya_ops_checkpoint import _capture_fixture
    from training import laya_ops_checkpoint as checkpoint
    from training.laya_guided_policy import GuidedPolicy

    ops_root = tmp_path / "ops"
    adapter, session, state = _capture_fixture(ops_root, monkeypatch)
    ops_registry = sidecar_registry(adapter.root / "server/script-output", session.episode_id)
    chemical._save_scale_oil_record(ops_registry["scale_oil"], {"version": 1, "rows": [], "deferred_sulfur": ready})
    destination = ops_root / "data/bundle"
    meta = checkpoint.capture(adapter, GuidedPolicy(7), session, destination, state)
    restored_root = ops_root / "data/restored"
    restored_root.mkdir()
    (restored_root / "manifest.json").write_text(json.dumps({
        "source_sha256": meta["files"]["source.zip"], "mod_hashes": meta["mod_hashes"],
    }))
    monkeypatch.setattr(checkpoint, "owned_root", Path)
    checkpoint.restore_context(destination, restored_root)
    restored_ops = sidecar_registry(restored_root / "server/script-output", session.episode_id)
    assert restored_ops["scale_oil"].read_bytes() == ops_registry["scale_oil"].read_bytes()
    assert not restored_ops["oil_transaction"].exists()


_NATIVE = """
local cfg=helpers.json_to_table(require('case'))
local survey=require('survey')
local dirs=defines.direction
script.on_nth_tick(1,function()
  if game.tick~=1 then return end
  local s=game.surfaces.nauvis
  local f=game.forces.player
  f.recipes["basic-oil-processing"].enabled=true
  s.request_to_generate_chunks({18,1},3);s.force_generate_chunk_requests()
  local land={}
  for x=-10,46 do for y=-16,20 do land[#land+1]={name='grass-1',position={x,y}} end end
  s.set_tiles(land)
  local function place(a,force)
    local e=assert(s.create_entity{name=a.entity,position=a.position,direction=dirs[a.direction],force=force or f})
    if a.recipe then e.set_recipe(a.recipe);assert(e.get_recipe().name==a.recipe) end
    return e
  end
  local function at(x,y) return assert(s.find_entity('pipe',{x+0.5,y+0.5})) end
  for _,a in ipairs(cfg.standing) do place(a) end
  local source=at(0,0)
  assert(source.insert_fluid{name='petroleum-gas',amount=50}>0)
  local unrelated=place({entity='pipe',position={40.5,0.5}})
  unrelated.insert_fluid{name='petroleum-gas',amount=30}
  local foreign=place({entity='pipe',position={42.5,0.5}},game.create_force('foreign'))
  foreign.insert_fluid{name='petroleum-gas',amount=30}
  local w=at(34,-10)
  w.insert_fluid{name='water',amount=50}
  for name,fn in pairs(survey) do fn({print=function(value) helpers.write_file(name..'.json',value,false) end}) end
  at(0,1).destroy()
  survey.root({print=function(value) helpers.write_file('repaired-root.json',value,false) end})
  for _,a in ipairs(cfg.branch) do place(a) end
  local refinery=source.get_fluid_segment_id(1)
  local result={refinery=refinery,plastic=at(24,0).get_fluid_segment_id(1),
      sulfur=at(21,-6).get_fluid_segment_id(1),water=at(23,-6).get_fluid_segment_id(1),
      water_source=w.get_fluid_segment_id(1),actual_gas=at(21,-6).get_fluid_segment_fluid(1).name}
  helpers.write_file('topology.json',helpers.table_to_json(result),false)
end)
"""


@pytest.mark.integration
@pytest.mark.lua
def test_native_2125_sulfur_tap_and_water_stay_distinct(tmp_path, monkeypatch):
    runtime = Path.home() / ".local/share/factorio-rl/runtime/factorio-2.1.25"
    binary = os.getenv("FACTORIO_SULFUR_BINARY", str(runtime / "bin/x64/factorio"))
    data = Path(os.getenv("FACTORIO_SULFUR_READ_DATA", str(runtime / "data")))
    if not shutil.which(binary) or not (data / "space-age" / "info.json").is_file():
        pytest.skip("requires the Factorio 2.1.25 runtime")
    refinery = generate_fluid_machine_row("basic-oil-processing", 1, 1, 3)
    refinery_actions = [a for a in chemical.actions(refinery)
                        if a.get("entity") in {"pipe", "pipe-to-ground", "oil-refinery"}]
    trunk = {(x, 0) for x in range(25)}
    foreign = [
        segment("petroleum-gas", trunk | {(21, -6)}),
        segment("water", {(34, -10), (23, -6)}),
    ]
    _, routes = chemical._route_sulfur_links(
        (0, 0), (21, -6), (34, -10), (23, -6), taps=trunk, trunk=trunk, other_gas=set(),
        foreign=foreign, hard=set(), terrain_water=set(),
    )
    standing = refinery_actions + [pipe(tile) for tile in sorted(trunk | {(21, -6), (34, -10), (23, -6)})]
    queries = {}
    for name, headers in {
        "root": [(0, 1), (1, 1)], "detached": [(40, 0)], "foreign": [(42, 0)], "wrong": [(34, -10)],
    }.items():
        def record(_client, text):
            queries[name] = text
            return '{"taps":[],"network":[],"gas":[]}'
        monkeypatch.setattr(chemical_survey, "_sc", record)
        chemical_survey.petroleum_pipes(None, "nauvis", "player", [(3.5, 7.5)], headers, (-5, -12), (45, 17))
    for name, installed in {
        "credit-petroleum": [pipe((21, 0)), pipe((21, -6)), pipe((5, 2), "pipe-to-ground", "north")],
        "reject-water": [pipe((34, -10))],
        "reject-foreign": [pipe((42, 0))],
        "reject-facing": [pipe((5, 2), "pipe-to-ground", "south")],
    }.items():
        def record_credit(_client, text):
            queries[name] = text
            return "OK"
        monkeypatch.setattr(chemical_survey, "_sc", record_credit)
        chemical_survey.pipeline_pipe_conflict(None, "nauvis", "player", "petroleum-gas", installed)
    package = tmp_path / "mods" / "sulfur_probe_1.0.0"
    package.mkdir(parents=True)
    write = tmp_path / "write"
    write.mkdir()
    config = tmp_path / "config.ini"
    config.write_text(f"[path]\nread-data={data}\nwrite-data={write}\n")
    (package / "info.json").write_text(json.dumps({
        "name": "sulfur_probe", "version": "1.0.0", "title": "Sulfur tap probe", "author": "test",
        "factorio_version": "2.1", "dependencies": ["space-age"],
    }))
    (package.parent / "mod-list.json").write_text(json.dumps({"mods": [
        {"name": name, "enabled": True} for name in ("base", "elevated-rails", "quality", "space-age", "sulfur_probe")
    ]}))
    fixture = {"standing": standing, "branch": [a for route in routes for a in chemical.actions(route[1])]}
    (package / "case.lua").write_text(f"return [=[{json.dumps(fixture)}]=]")
    (package / "survey.lua").write_text("return {" + ",".join(
        f'["{name}"]=function(rcon)\n{text}\nend' for name, text in queries.items()
    ) + "}")
    (package / "control.lua").write_text(_NATIVE)
    common = [binary, "--config", str(config), "--mod-directory", str(package.parent)]
    version = subprocess.check_output([*common, "--version"], text=True, timeout=10)
    assert version.splitlines()[0].startswith("Version: 2.1.25 (build 88022,")
    save = str(tmp_path / "fixture.zip")
    for args in (["--create", save, "--map-gen-seed", "1"],
                 ["--benchmark", save, "--benchmark-ticks", "2"]):
        run = subprocess.run([*common, *args], capture_output=True, text=True, timeout=45)
        (tmp_path / f"{args[0][2:]}.log").write_text(run.stdout + run.stderr)
        assert run.returncode == 0, (run.stdout + run.stderr)[-2800:]
    result = write / "script-output"
    read = lambda name: json.loads((result / f"{name}.json").read_text())
    for name in ("root", "repaired-root"):
        report = read(name)
        assert [21, 0] in list(report["taps"])
        assert [5, 2] in list(report["network"]) and [5, 2] not in list(report["taps"])
        assert [40, 0] in list(report["gas"]) and [40, 0] not in list(report["taps"])
    for name in ("detached", "foreign", "wrong"):
        assert not read(name)["taps"]
    assert (result / "credit-petroleum.json").read_text() == "OK"
    for name in ("reject-water", "reject-foreign", "reject-facing"):
        assert " at (" in (result / f"{name}.json").read_text()
    topology = read("topology")
    assert topology["refinery"] == topology["plastic"] == topology["sulfur"] != topology["water"]
    assert topology["water"] == topology["water_source"]
    assert topology["actual_gas"] == "petroleum-gas"
