# Path: tests/test_oil_transaction.py
# Purpose: Protect oil layout ownership across interrupted construction and restarts.

import copy
import json
from collections import Counter
from types import SimpleNamespace

import pytest

from orchestrator import stage_chemical
from orchestrator.oil_transaction import OilTransactionError, OilTransactionStore
from orchestrator.work_state import WorkStateSignal
from tests.support.oil_cell import stub_oil_cell_world


def _bridge(tmp_path, episode="episode-a"):
    return SimpleNamespace(script_output=tmp_path / "script-output", episode_id=episode)


def _intent():
    plan = {"phases": [{"name": "test", "actions": [{
        "action_type": "place_ghost", "entity": "pipe",
        "position": {"x": 1.5, "y": 2.5},
    }]}]}
    return {
        "target_output": "plastic-bar", "plans": [copy.deepcopy(plan) for _ in range(5)],
        "links": [], "packets": [["chemical_test", plan]],
        "coal": [0, 0], "coal_actions": [], "coal_belt_type": "transport-belt",
    }


def test_store_identity_isolation_and_immutable_geometry(tmp_path):
    store = OilTransactionStore.for_bridge(_bridge(tmp_path), "nauvis", "player")
    store.save(_intent(), complete=False)
    assert OilTransactionStore.for_bridge(_bridge(tmp_path, "episode-b"), "nauvis", "player").load() is None
    assert OilTransactionStore.for_bridge(_bridge(tmp_path), "other", "player").load() is None
    changed = _intent()
    changed["coal"] = [100, 0]
    with pytest.raises(OilTransactionError, match="Cannot replace"):
        store.save(changed, complete=False)
    assert store.load()["intent"]["coal"] == [0, 0]


@pytest.mark.parametrize("damage", ["json", "version", "identity", "checksum", "shape"])
def test_corruption_never_becomes_permission_to_replan(tmp_path, damage):
    store = OilTransactionStore.for_bridge(_bridge(tmp_path), "nauvis", "player")
    store.save(_intent(), complete=False)
    data = json.loads(store.path.read_text())
    if damage == "json":
        store.path.write_text("{")
    else:
        if damage == "version":
            data["version"] = 2
        elif damage == "identity":
            data["identity"]["episode_id"] = "other"
        elif damage == "checksum":
            data["intent"]["coal"] = [100, 0]
        else:
            del data["intent"]["packets"]
        store.path.write_text(json.dumps(data))
    with pytest.raises(OilTransactionError):
        store.load()


def test_partial_submit_restart_reuses_layout_and_live_validator(monkeypatch, tmp_path):
    # Real planning/service path with deterministic surveys; inject failure only
    # at the packet submit boundary, then emulate new terrain at that boundary.
    real_submit = stage_chemical._submit_oil_cell_packets
    stub_oil_cell_world(monkeypatch, [])
    monkeypatch.setattr(stage_chemical, "_submit_oil_cell_packets", real_submit)
    monkeypatch.setattr(stage_chemical.live_base, "transferable_items", lambda *_a: {})
    monkeypatch.setattr(stage_chemical, "construction_supply_chain_is_scheduled", lambda *_a: True)
    monkeypatch.setattr(stage_chemical, "_connect_oil_cell_power", lambda *_a, **_k: None)
    attempts = []
    mode = ["coverage"]
    def submit(_client, bridge, _surface, plan, name, _emit, **_kwargs):
        store = OilTransactionStore.for_bridge(bridge, "nauvis", "player")
        assert store.load() is not None  # Persist before even the first packet.
        attempts.append((name, copy.deepcopy(plan)))
        if name == "chemical_refinery_and_plastic_machines":
            raise stage_chemical.StuckError(mode[0])
    monkeypatch.setattr(stage_chemical, "_submit", submit)
    def run(bridge):
        return stage_chemical.ensure_oil_cell(
            object(), bridge, "nauvis", "player", (0, 0),
            lambda *_a, **_k: None, lambda _m: None, target_output="plastic-bar",
        )
    with pytest.raises(stage_chemical.StuckError, match="coverage"):
        run(_bridge(tmp_path))
    first = copy.deepcopy(attempts)
    assert len(first) >= 2
    store = OilTransactionStore.for_bridge(_bridge(tmp_path), "nauvis", "player")
    frozen = store.load()
    assert frozen["complete"] is False
    monkeypatch.setattr(stage_chemical, "_find_oil_cell_site", lambda *_a: pytest.fail("resited"))
    # Even a now-producing chest cannot bypass the pending transaction.
    monkeypatch.setattr(stage_chemical, "_existing_outputs", lambda *_a: {"plastic-bar": (1, 2)})
    attempts.clear()
    mode[0] = "new terrain collision"
    with pytest.raises(stage_chemical.StuckError, match="new terrain collision"):
        run(_bridge(tmp_path))
    assert attempts == first
    assert store.load() == frozen


def test_target_change_finishes_reserved_plastic_before_sulfur(monkeypatch, tmp_path):
    store = OilTransactionStore.for_bridge(_bridge(tmp_path), "nauvis", "player")
    store.save(_intent(), complete=False)
    events = []
    def execute(*args):
        events.append(args[-1]["target_output"])
        return {"plastic-bar": (1, 2)}
    monkeypatch.setattr(stage_chemical, "_execute_opening_oil_cell", execute)
    monkeypatch.setattr(stage_chemical, "_extend_sulfur_stage", lambda *_a: events.append("sulfur") or {"sulfur": (3, 4)})
    result = stage_chemical.ensure_oil_cell(
        object(), _bridge(tmp_path), "nauvis", "player", (0, 0),
        lambda *_a, **_k: None, lambda _m: None, target_output="sulfur",
    )
    assert events == ["plastic-bar", "sulfur"]
    assert result == {"sulfur": (3, 4)}
    assert store.load()["complete"] is True


@pytest.mark.parametrize(
    "blocker", [None, "empty", "disconnected", "wrong_recipe", "foreign_provider", "sulfur_idle"],
)
def test_99602_backed_up_opening_oil_reaches_deferred_sulfur(monkeypatch, tmp_path, blocker):
    from orchestrator import stage_services

    stub_oil_cell_world(monkeypatch, [])
    bridge = _bridge(tmp_path)
    store = OilTransactionStore.for_bridge(bridge, "nauvis", "player")
    noop = lambda *_a, **_kw: None
    opening_target = "sulfur" if blocker == "sulfur_idle" else "plastic-bar"
    intent = stage_chemical._plan_opening_oil_cell(
        None, bridge, "nauvis", "player", (0, 0), noop, noop, target_output=opening_target,
    )
    plastic = intent["plans"][3]
    positions = [(-304.5, -3.5), (-301.5, -3.5)]
    for action, (x, y) in zip(
        (a for a in stage_chemical.actions(plastic) if a["entity"] == "chemical-plant"), positions, strict=True,
    ):
        action["position"] = {"x": x, "y": y}
    provider = stage_chemical._provider(plastic)
    store.save(intent, complete=False)
    monkeypatch.setattr(stage_chemical, "_diagnose_machines", stage_services._diagnose_machines)
    monkeypatch.setattr(stage_chemical, "transport_grace_seconds", lambda *_: 8)
    monkeypatch.setattr(stage_services, "scaled_wait_seconds", lambda seconds, **_: seconds)
    elapsed = [0.0]

    def wait(seconds):
        elapsed[0] += seconds

    monkeypatch.setattr(stage_services, "time", SimpleNamespace(monotonic=lambda: elapsed[0], sleep=wait))
    counters = dict.fromkeys(positions, 0)
    monkeypatch.setattr(stage_chemical.live_base, "progress_counters", lambda *_: counters)
    monkeypatch.setattr(stage_chemical.live_base, "machine_health", lambda _c, _s, targets: (
        dict.fromkeys(targets, "full_output" if targets == positions else "no_ingredients"), counters,
    ))
    monkeypatch.setattr(stage_chemical.live_base, "find_line", lambda *_a, **_kw: (
        None if blocker == "wrong_recipe" else SimpleNamespace(machine_positions=positions)
    ))
    monkeypatch.setattr(stage_chemical.live_base, "passive_provider_retirement_state", lambda *_: {
        "foreign_provider": "unknown", "empty": "empty",
    }.get(blocker, "stocked"))
    monkeypatch.setattr(stage_chemical.live_base, "logistic_network_ids", lambda *_: {
        provider: None if blocker == "disconnected" else 7,
    })
    monkeypatch.setattr(stage_chemical.live_base, "chest_contents", lambda *_: {"plastic-bar": 20})

    def sulfur_bill(*_):
        assert store.load()["complete"] is True
        raise stage_chemical.MaterialShortage("chemical_sulfur_machines", {"chemical-plant": 1}, {})

    monkeypatch.setattr(stage_chemical, "_plan_deferred_sulfur", sulfur_bill)
    expected = stage_chemical.MaterialShortage if blocker is None else WorkStateSignal
    with pytest.raises(expected) as error:
        stage_chemical.ensure_oil_cell(
            None, bridge, "nauvis", "player", (0, 0), noop, noop, target_output="sulfur",
        )
    assert store.load()["complete"] is (blocker is None)
    if blocker is None:
        assert elapsed[0] == 0
        assert error.value.required == {"chemical-plant": 1}
    elif blocker == "sulfur_idle":
        assert elapsed[0] == 8
        assert isinstance(error.value, stage_chemical.StuckError)
        assert "sulfur is not healthy" in str(error.value)
    else:
        assert elapsed[0] == 8
        assert error.value.code == "opening_oil_delivery_blocked"
        assert error.value.details["item"] == "plastic-bar"


def test_plastic_transaction_does_not_release_deferred_sulfur_power(monkeypatch):
    stub_oil_cell_world(monkeypatch, [])
    intent = stage_chemical._plan_opening_oil_cell(
        object(), object(), "nauvis", "player", (0, 0),
        lambda *_a, **_k: None, lambda _m: None, target_output="plastic-bar",
    )
    sulfur_power, _ = stage_chemical._split_plan_power(intent["plans"][-1])
    deferred = {tuple(action["position"].values())
                for phase in sulfur_power["phases"] for action in phase["actions"]}
    assert deferred
    released = {tuple(action["position"].values())
                for phase in dict(intent["packets"])["chemical_power_backbone"]["phases"]
                for action in phase["actions"]}
    assert deferred.isdisjoint(released)


def test_selected_bill_credits_installation_and_preserves_other_claims(monkeypatch, tmp_path):
    from orchestrator import live_base
    from orchestrator.material_reservations import MaterialReservationLedger

    store = OilTransactionStore.for_bridge(_bridge(tmp_path), "nauvis", "player")
    intent = _intent()
    intent["packets"][0][1]["phases"][0]["actions"] = [
        {"action_type": "place_ghost", "entity": "pipe", "position": {"x": n + .5, "y": .5}}
        for n in range(10)]
    store.save(intent, complete=False)
    frozen = store.path.read_bytes()
    ledger = MaterialReservationLedger(tmp_path / "script-output", episode_id="episode-a",
                                       surface="nauvis", force="player")
    ledger.declare("other", {"pipe": 2}, {"pipe": 3}, priority=100)
    ledger.declare("chemical_test", {"pipe": 10}, {"pipe": 3})
    observation = {"required": {"pipe": 10}, "installed": {"pipe": 6}, "pending": {"pipe": 2},
                   "unplaced": {"pipe": 2}, "remaining": {"pipe": 4}}
    monkeypatch.setattr(live_base, "plan_construction_status", lambda *_a: copy.deepcopy(observation))
    monkeypatch.setattr(live_base, "transferable_items", lambda *_a: {"pipe": 3})
    monkeypatch.setattr(live_base, "available_items", lambda *_a: pytest.fail("requester WIP used to pay bill"))
    def pending(*_a, exclude):
        assert len(exclude) == 10  # Its own ghosts are not charged as another consumer.
        return {"pipe": 1}
    monkeypatch.setattr(live_base, "pending_construction_items", pending)
    facts = store.material_facts(object(), ledger)
    assert facts["remaining"] == {"pipe": 4}  # Ghosts do not count as installed material.
    assert facts["available_to_owner"] == {"pipe": 0}  # Foreign pending work + foreign reservation.
    assert facts["missing"] == {"pipe": 4} and facts["stock_levels"] == {"pipe": 7}
    assert facts["identity"]["episode_id"] == "episode-a"
    observation.update(installed={"pipe": 8}, remaining={"pipe": 2})
    assert store.material_facts(object(), ledger)["stock_levels"] == {"pipe": 5}
    observation.update(installed={"pipe": 10}, remaining={})
    done = store.material_facts(object(), ledger)
    assert done["missing"] == {} and not done["complete"]  # Material delivery is not operating service.
    assert store.path.read_bytes() == frozen  # No replanning or lifecycle mutation from observation.


@pytest.mark.lua
def test_construction_observation_counts_exact_real_placements_and_tiles():
    import shutil
    import subprocess
    import re
    from orchestrator import live_base

    lua = shutil.which("lua")
    if lua is None:
        pytest.skip("Lua interpreter required for construction observation")
    class Client:
        def command(self, command):
            encoded = re.search(r'helpers.json_to_table\(("(?:\\.|[^"\\])*")\)', command).group(1)
            placements = json.loads(json.loads(encoded))
            literal = "{" + ",".join("{tile=" + str(a["tile"]).lower() + ",name=" + json.dumps(a["name"]) +
                                      f",x={a['x']},y={a['y']}" + "}" for a in placements) + "}"
            fixture = """
local owner={name='player'}
local surface={get_tile=function(p) return {name=p.x==5 and 'landfill' or 'water'} end,
 find_entities_filtered=function(o)
   assert(o.force==owner, 'force scope lost')
   if o.type=='entity-ghost' then
     if o.position.x==2.5 then return {{position={x=2.5,y=.5}}} end
     if o.position.x==3.5 then return {{position={x=3.54,y=.5}}} end
     return {}
   end
   if o.type=='tile-ghost' then return o.position.x==6 and {{}} or {} end
   assert(o.name=='pipe')
   return o.position.x==1.5 and {{type='pipe',position={x=1.5,y=.5}}} or {}
 end}
game={surfaces={nauvis=surface},forces={player=owner}}
rcon={print=print}
helpers={table_to_json=function(out)
 local encoded={};for _,v in ipairs(out) do encoded[#encoded+1]='"'..v..'"' end
 return '['..table.concat(encoded,',')..']' end}
"""
            fixture += "\nhelpers.json_to_table=function() return " + literal + " end\n"
            result = subprocess.run([lua, "-"], input=fixture + command.removeprefix("/sc "),
                                    capture_output=True, text=True)
            assert result.returncode == 0, result.stderr
            return result.stdout
    actions = [{"action_type": "place_ghost", "entity": "pipe", "position": {"x": n + .5, "y": .5}}
               for n in (1, 2, 3)]
    actions += [copy.deepcopy(actions[0]), {"action_type": "configure_entity", "entity": "pipe"}]
    actions += [{"action_type": "place_tile_ghost", "tile": "landfill", "position": {"x": n, "y": 0}}
                for n in (5, 6)]
    status = live_base.plan_construction_status(Client(), "nauvis", "player", {"phases": [{"actions": actions}]})
    assert status == {"required": {"pipe": 3, "landfill": 2}, "installed": {"pipe": 1, "landfill": 1},
                      "pending": {"pipe": 1, "landfill": 1}, "unplaced": {"pipe": 1},
                      "remaining": {"pipe": 2, "landfill": 1}}


@pytest.mark.parametrize("reply", ["", "[]", '["installed","other"]', '["other"]'])
def test_incomplete_construction_observation_is_unknown(reply):
    from orchestrator import live_base
    with pytest.raises(live_base.TelemetryError):
        live_base.plan_construction_status(SimpleNamespace(command=lambda _c: reply), "nauvis", "player",
                                           _intent()["packets"][0][1])


def test_oil_packet_retry_asks_only_for_remaining_transferable_items(monkeypatch):
    from orchestrator import live_base
    plan = _intent()["packets"][0][1]
    monkeypatch.setattr(live_base, "plan_construction_status", lambda *_a: {"remaining": {}})
    monkeypatch.setattr(live_base, "transferable_items", lambda *_a: {})
    monkeypatch.setattr(live_base, "available_items", lambda *_a: pytest.fail("requester WIP counted"))
    monkeypatch.setattr(stage_chemical, "construction_supply_chain_is_scheduled", lambda *_a: False)
    submitted = []
    monkeypatch.setattr(stage_chemical, "_submit", lambda *_a, **_kw: submitted.append(_a[4]))
    stage_chemical._submit_oil_cell_packets(SimpleNamespace(command=lambda _c: ""), object(),
                                            "nauvis", "player", [("chemical_test", plan)], lambda _m: None)
    assert submitted == ["chemical_test"]  # Existing plan still goes through normal submission/validation.


def test_transaction_survey_leaves_the_live_ledger_unbalanced(tmp_path, monkeypatch):
    from orchestrator import autonomous_builder as ab, live_base
    from orchestrator.material_reservations import MaterialReservationLedger
    from training.laya_ops import DeterministicSession

    session = object.__new__(DeterministicSession)
    session.bridge, session.client = _bridge(tmp_path), object()
    OilTransactionStore.for_bridge(session.bridge, "nauvis", "player").save(_intent(), complete=False)
    ledger = MaterialReservationLedger(session.bridge.script_output, episode_id=session.bridge.episode_id,
                                       surface="nauvis", force="player")
    ledger.declare("other", {"pipe": 40}, {"pipe": 30})
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", ledger)
    monkeypatch.setattr(live_base, "plan_construction_status", lambda *a: {"remaining": {"pipe": 1}, "unplaced": {"pipe": 1}})
    monkeypatch.setattr(live_base, "transferable_items", lambda *a: {"pipe": 32})
    monkeypatch.setattr(live_base, "pending_construction_items", lambda *a, **kw: {})
    for bundle in (None, {"transferable": {"pipe": 32}, "ghosts": [], "oil_states": ["unplaced"]}):
        monkeypatch.setattr(session, "_query_live_bundle", lambda **kw: bundle)
        facts = session.material_transactions()["opening_oil"]
        assert facts["available_to_owner"] == {"pipe": 0}
        assert facts["packets_pending"] == ["chemical_test"]
        assert ledger.projects["other"].reserved == {"pipe": 30}


def test_session_retains_an_unreadable_transaction_as_unknown(tmp_path):
    from training.laya_ops import DeterministicSession
    session = object.__new__(DeterministicSession)
    session.bridge, session.client = _bridge(tmp_path), object()
    store = OilTransactionStore.for_bridge(session.bridge, "nauvis", "player")
    store.save(_intent(), complete=False)
    store.path.write_text("{")
    assert session.material_transactions()["opening_oil"]["error"].startswith(
        "OilTransactionError: Invalid oil transaction"
    )


def test_oil_packets_refuse_partial_submission_when_later_supply_is_missing(
    monkeypatch,
) -> None:
    submitted: list[str] = []
    packets = [
        ("chemical_power_backbone", {"phases": [{"name": "power", "actions": [{
            "action_type": "place_ghost", "entity": "substation",
            "position": {"x": 0.0, "y": 0.0},
        }]}]}),
        ("chemical_water_pipeline", {"phases": [{"name": "water", "actions": [{
            "action_type": "place_ghost", "entity": "pipe",
            "position": {"x": 1.5, "y": 0.5},
        }]}]}),
    ]
    monkeypatch.setattr(
        stage_chemical.live_base, "transferable_items",
        lambda *_args: {"substation": 1, "pipe": 0},
    )
    monkeypatch.setattr(
        stage_chemical, "construction_supply_chain_is_scheduled",
        lambda *_args: False,
    )
    monkeypatch.setattr(
        stage_chemical, "_submit",
        lambda *_args, **_kwargs: submitted.append(_args[4]),
    )

    with pytest.raises(stage_chemical.MaterialShortage):
        stage_chemical._submit_oil_cell_packets(
            object(), object(), "nauvis", "player", packets,
            lambda _message: None,
        )

    assert submitted == []


@pytest.mark.parametrize("recorded", [False, True])
def test_99605_idle_owned_sulfur_stage_resumes_to_its_material_gap(monkeypatch, tmp_path, recorded):
    # 99605: the sulfur machines were ghosted, the water pipeline was refused
    # for pipe, and every later produce.sulfur deferred on the idle machines.
    from orchestrator.autonomous_builder import ProductionPrerequisiteDeferred

    def ghost(entity, x):
        return {"phases": [{"name": "p", "actions": [{
            "action_type": "place_ghost", "entity": entity, "position": {"x": x + 0.5, "y": 0.5},
        }]}]}

    packets = [[name, ghost(entity, x)] for x, (name, entity) in enumerate(zip(
        stage_chemical._SULFUR_PACKETS, ("substation", "chemical-plant", "pipe", "pipe"), strict=True,
    ))]
    record = {"version": 1, "rows": []}
    if recorded:
        record["deferred_sulfur"] = {"complete": False, "packets": packets, "feed": None}
    monkeypatch.setattr(stage_chemical, "_load_scale_oil_record", lambda _path: copy.deepcopy(record))
    monkeypatch.setattr(stage_chemical.live_base, "find_line", lambda _c, _s, _f, recipe, _m: SimpleNamespace(
        machine_positions=[(0, 0)], working_count=int(recipe == "plastic-bar"),
    ))
    monkeypatch.setattr(stage_chemical.live_base, "nearest_container", lambda *_a, **_k: (5.5, 5.5))
    monkeypatch.setattr(stage_chemical.live_base, "transferable_items", lambda *_a: {})
    monkeypatch.setattr(stage_chemical, "construction_supply_chain_is_scheduled", lambda *_a: False)
    emitted = []
    expected = stage_chemical.MaterialShortage if recorded else ProductionPrerequisiteDeferred
    with pytest.raises(expected) as error:
        stage_chemical.ensure_oil_cell(
            object(), _bridge(tmp_path), "nauvis", "player", (0, 0),
            lambda *_a, **_k: None, emitted.append, target_output="sulfur",
        )
    if recorded:
        assert error.value.required["pipe"] == 2
        assert any("SULFUR STAGE RESUME" in line for line in emitted)
    else:
        assert "incomplete stage(s) sulfur" in str(error.value)


def _wave28_sulfur_branch():
    sulfur = stage_chemical.strip_local_power(
        stage_chemical.generate_fluid_machine_row("sulfur", 2, -300, -23), remove_substations=False,
    )
    stage_chemical._publish_output_chest(sulfur)

    def pipes(fluid, points):
        return {"phases": [{"name": f"fluid_link_{fluid}", "actions": [{
            "action_type": "place_ghost", "entity": "pipe", "position": {"x": x, "y": y},
        } for x, y in points]}]}

    return {"complete": False, "packets": list(zip(stage_chemical._SULFUR_PACKETS, [
        *stage_chemical._split_plan_power(sulfur),
        pipes("petroleum-gas", [(-300.5, y - 36.5) for y in range(9)]),
        pipes("water", [(x - 300.5, 24.5) for x in range(244)]),
    ], strict=True)), "feed": {"refineries": [[-315.5, -43.5]], "headers": [[-301, -38]],
                               "source": [-301, -38], "reused": True}}


def test_99602_funds_only_the_missing_owned_sulfur_placement(monkeypatch, tmp_path):
    from orchestrator import construction_coverage as coverage
    from orchestrator.material_reservations import MaterialReservationLedger
    from orchestrator.operation_invocations import Invocations, acknowledged_layout
    from orchestrator.session_config import OperationSessionConfig, use_session_config

    client = SimpleNamespace(command=lambda *_: pytest.fail("unexpected native call"))
    bridge = _bridge(tmp_path)
    bridge.operation_invocations = invocations = Invocations(bridge.script_output, bridge.episode_id)
    surface, force = "nauvis", "player"
    ledger = MaterialReservationLedger(bridge.script_output, episode_id=bridge.episode_id, surface=surface, force=force)
    branch = _wave28_sulfur_branch()
    power, machines, gas, water = [plan for _, plan in branch["packets"]]
    positions = stage_chemical._positions(machines, "chemical-plant")
    provider = stage_chemical._provider(machines)
    path = stage_chemical._scale_oil_record_path(bridge, surface, force)

    def entity_key(name, x, y):
        return name, stage_chemical.live_base.native_construction_position(name, x, y)

    def keys(plan):
        return [entity_key(a["entity"], a["position"]["x"], a["position"]["y"]) for a in stage_chemical.actions(plan)]

    states = dict.fromkeys(keys(power), "installed")
    other_pipes = sum(name == "pipe" for name, _ in keys(machines) + keys(gas))
    stock = {name: 100 for plan in (power, machines, gas, water) for name, _ in keys(plan)}
    stock["pipe"] = 87 + other_pipes
    dispatched, serviced = [], []
    healthy = recipe_verified = provider_served = conflict = False
    feed_verified = True

    def read_placements(_client, actual_surface, actual_force, targets):
        assert (actual_surface, actual_force) == (surface, force)
        return [states.get(entity_key(p["name"], p["x"], p["y"]), "unplaced") for p in targets]

    def pending(_client, _surface, _force, *, exclude):
        excluded = {entity_key(name, *position) for name, position in exclude}
        return Counter(key[0] for key, state in states.items() if state == "pending" and key not in excluded)

    def build_layout(_authorization, plan):
        placed = keys(plan)
        assert placed and all(states.get(key, "unplaced") == "unplaced" for key in placed)
        assert all(a["action_type"] == "place_ghost" for a in stage_chemical.actions(plan))
        states.update(dict.fromkeys(placed, "pending"))
        dispatched.append(placed)
        return {"ok": True, "tick": 775636 + len(dispatched), "attempted_placements": len(placed),
                "succeeded_placements": len(placed), "placed_ghosts": len(placed), "placed_entities": 0,
                "failed_placements": 0, "recipe_failures": 0}

    def install(placements):
        for key in placements:
            assert states[key] == "pending"
            stock[key[0]] -= 1
            states[key] = "installed"

    def find_line(_client, _surface, _force, recipe, _machine, *, include_ghosts=True):
        if recipe == "plastic-bar":
            return SimpleNamespace(machine_positions=[(1, 1)], working_count=1)
        if (include_ghosts and any(states.get(("chemical-plant", point)) for point in positions)) or recipe_verified:
            return SimpleNamespace(machine_positions=positions, working_count=int(healthy))
        return None

    def service(*_args, **_kwargs):
        assert all(states.get(key) == "installed" for key in keys(power) + keys(machines) + keys(gas) + keys(water))
        serviced.append(_kwargs["logistic_chest_positions"])

    def noop(*_args, **_kwargs):
        pass

    bridge.build_layout = build_layout
    monkeypatch.setattr(stage_chemical, "_plan_deferred_sulfur", lambda *_: branch)
    monkeypatch.setattr(stage_chemical, "_connect_oil_cell_power", noop)
    monkeypatch.setattr(stage_chemical, "_ensure_plan_construction_coverage", noop)
    monkeypatch.setattr(coverage, "clear_plan_clutter", noop)
    monkeypatch.setattr(coverage, "relocate_obstructing_poles", noop)
    monkeypatch.setattr(coverage, "active_material_ledger", lambda: ledger)
    monkeypatch.setattr(stage_chemical, "active_material_ledger", lambda: ledger)
    monkeypatch.setattr(stage_chemical, "construction_supply_chain_is_scheduled", lambda *_: True)
    monkeypatch.setattr(coverage, "_shortage_has_complete_supply_chains", lambda *_: True)
    monkeypatch.setattr(stage_chemical.live_base, "_construction_placement_states", read_placements)
    monkeypatch.setattr(stage_chemical.live_base, "pending_construction_items", pending)
    monkeypatch.setattr(stage_chemical.live_base, "transferable_items", lambda *_: dict(stock))
    monkeypatch.setattr(stage_chemical.live_base, "available_items", lambda *_: dict(stock))
    monkeypatch.setattr(stage_chemical.live_base, "find_line", find_line)
    monkeypatch.setattr(stage_chemical.live_base, "nearest_container", lambda *_a, **_kw: provider)
    monkeypatch.setattr(stage_chemical.live_base, "logistic_network_ids", lambda *_: {provider: 1} if provider_served else {})
    monkeypatch.setattr(stage_chemical.chemical_survey, "petroleum_pipes",
                        lambda *_: ([tuple(branch["feed"]["source"])] if feed_verified else [], [], []))
    monkeypatch.setattr(stage_chemical.chemical_survey, "pipeline_pipe_conflict",
                        lambda _c, _s, _f, fluid, _a: "foreign fluid" if conflict and fluid == "water" else None)
    monkeypatch.setattr(stage_chemical, "_diagnose_machines", lambda *_a, **_kw: [] if healthy else ["idle"])

    def run():
        record = invocations.begin("produce", {"recipe": "sulfur"})
        with (use_session_config(OperationSessionConfig(per_packet_oil_precheck=True)),
              invocations.capture_submissions(record, bridge)):
            return stage_chemical.ensure_oil_cell(
                client, bridge, surface, force, (0, 0), service, noop, target_output="sulfur",
            )

    def refuse(code):
        with pytest.raises(WorkStateSignal) as error:
            run()
        assert error.value.code == code
        return error.value

    shortage = refuse("material_shortage")
    assert shortage.required["pipe"] - shortage.available["pipe"] == 157
    assert shortage.details["construction"]["unplaced"] == {"pipe": 244}
    assert dispatched == [keys(machines), keys(gas)]
    install(keys(machines) + keys(gas))

    monkeypatch.setattr(stage_chemical, "_plan_deferred_sulfur", lambda *_: pytest.fail("relocated owned sulfur"))
    stock["pipe"] += 157
    assert refuse("sulfur_construction_wait").details["construction"]["pending"] == {"pipe": 244}
    water_owner = stage_chemical._SULFUR_PACKETS[-1]
    # Simulate an acknowledged layout with a transient material hold left by an interrupted caller.
    ledger.declare(water_owner, {"pipe": 244}, stock, priority=stage_chemical.CHEMICAL_PACKET_RESERVATION_PRIORITY)
    assert ledger.projects[water_owner].reserved == {"pipe": 244}
    assert refuse("sulfur_construction_wait").details["construction"]["pending"] == {"pipe": 244}
    assert ledger.projects[water_owner].reserved == {}
    assert dispatched == [keys(machines), keys(gas), keys(water)]
    water_ack = next(
        entry for entry in invocations.returned_plans() if keys(entry["plan"]) == keys(water)
    )
    assert acknowledged_layout(water_ack["report"])

    install(keys(water)[:-2])
    lost = keys(water)[-1]
    del states[lost]
    stock["pipe"] = 1  # The already pending sibling holds the only spare pipe.
    shortage = refuse("material_shortage")
    assert shortage.details["construction"]["unplaced"] == {"pipe": 1}
    assert (shortage.required["pipe"], shortage.available["pipe"]) == (2, 1)
    assert len(dispatched) == 3

    stock["pipe"] = 2
    feed_verified = False
    refuse("sulfur_petroleum_tap_unverified")
    feed_verified, conflict = True, True
    refuse("installed_pipeline_pipe_conflict")
    assert len(dispatched) == 3
    conflict = False
    for _ in range(2):
        assert refuse("sulfur_construction_wait").details["construction"]["pending"] == {"pipe": 2}
    assert dispatched[3:] == [[lost]]
    assert ledger.projects[water_owner].required == {"pipe": 1}
    assert ledger.projects[water_owner].reserved == {}
    assert serviced == []

    install(keys(water)[-2:])
    refuse("sulfur_recipe_unverified")
    recipe_verified = True
    refuse("sulfur_provider_coverage_wait")
    provider_served = True
    assert "built but not healthy" in str(refuse("untyped_stuck"))
    assert stage_chemical._load_scale_oil_record(path)["deferred_sulfur"]["complete"] is False
    healthy = True
    assert run()["sulfur"] == provider
    assert len(dispatched) == 4
    assert stage_chemical._load_scale_oil_record(path)["deferred_sulfur"]["complete"] is True


def test_funded_sulfur_cannot_repair_past_an_uncertain_dispatch(tmp_path):
    from orchestrator.operation_invocations import Invocations, ReadbackRequired
    from planners.sandbox_infrastructure import build_layout_authorization

    bridge = _bridge(tmp_path)
    bridge.operation_invocations = invocations = Invocations(bridge.script_output, bridge.episode_id)
    name, plan = _wave28_sulfur_branch()["packets"][-1]
    plan.update(surface="nauvis", force="player")

    def lost_acknowledgement(*_args):
        raise TimeoutError("native dispatch may have succeeded")

    bridge.build_layout = lost_acknowledgement
    record = invocations.begin("produce", {"recipe": "sulfur"})
    with invocations.capture_submissions(record, bridge), pytest.raises(TimeoutError):
        bridge.build_layout(build_layout_authorization([(name, plan)]), plan)
    assert record["submissions"][0]["dispatch"] == "uncertain"

    def unexpected(*_args):
        pytest.fail("unknown dispatch allowed a world read or mutation")

    client = SimpleNamespace(command=unexpected)
    with pytest.raises(ReadbackRequired):
        stage_chemical._resume_funded_sulfur_packets(
            client, bridge, "nauvis", "player", [(name, plan)], unexpected, unexpected,
        )
