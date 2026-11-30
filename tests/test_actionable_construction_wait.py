# Path: tests/test_actionable_construction_wait.py | Purpose: Replay funded construction waits and their owned resumptions.

from collections import Counter
import copy
import json
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab, construction_coverage as cc, live_base
from orchestrator import material_reservations, research_operations
from orchestrator.checkpoint_restart_state import _validate_research_labs
from orchestrator.material_reservations import MaterialReservationLedger
from planners.research_labs import logistic_lab_row

pytestmark = pytest.mark.deterministic

# Run 10, decisions 352 and 449, layout_567121.json and layout_692160.json.
LAB = ("lab", (-17.5, 24.5))
PACKS = dict.fromkeys(("automation-science-pack", "logistic-science-pack",
                      "chemical-science-pack", "production-science-pack"), 1)
# Run 07, decision 345, layout_525137.json.
# The archived request was (-36, -32.5). New plans use the native 2x2 centre.
SUBSTATION = ("substation", (-36, -32))
# C0 guided_reference s98806, decision 509, layout_680672.json.
SULFUR_PROVIDER = ("passive-provider-chest", (-318.5, -43.5))


class ConstructionReplay:
    def __init__(self, monkeypatch):
        self.clock = 0
        self.states = {}
        self.covered = False
        self.cover_at = None
        self.construct_at = {}
        self.in_transit = set()
        self.placements = Counter()
        self.funding_checks = []
        self.configured = []
        self.stock = Counter(dict.fromkeys(("lab", "requester-chest", "inserter",
                                            "medium-electric-pole", "substation"), 1))
        self.client = SimpleNamespace(command=lambda _lua: "")
        self.bridge = SimpleNamespace(build_layout=self.build)
        monkeypatch.setattr(cc, "time", SimpleNamespace(
            monotonic=lambda: self.clock, sleep=self.advance))
        monkeypatch.setattr(live_base, "entity_names_at", self.names)
        monkeypatch.setattr(live_base, "construction_entity_states", self.exact, raising=False)
        monkeypatch.setattr(live_base, "ghost_blockages", self.diagnose)
        monkeypatch.setattr(live_base, "plan_construction_status", self.plan_status)
        monkeypatch.setattr(live_base, "transferable_items", self.transferable_items)
        monkeypatch.setattr(live_base, "available_items", self.transferable_items)
        monkeypatch.setattr(live_base, "pending_construction_items", self.foreign_commitments)
        monkeypatch.setattr(cc, "load_json", lambda report: report)
        monkeypatch.setattr(cc, "clear_plan_clutter", lambda *_: None)
        monkeypatch.setattr(cc, "relocate_obstructing_poles", lambda *_: None)

    @staticmethod
    def key(action):
        return action["entity"], (action["position"]["x"], action["position"]["y"])

    def advance(self, seconds):
        self.clock += seconds
        if self.cover_at is not None and self.clock >= self.cover_at:
            self.covered = True
        for key, when in self.construct_at.items():
            if self.clock >= when and self.states.get(key) == "pending":
                self.states[key] = "installed"
                if key in self.in_transit:
                    self.in_transit.remove(key)
                else:
                    self.stock[key[0]] -= 1

    def names(self, _client, _surface, positions):
        return {pos: name if state == "installed" else "entity-ghost"
                for (name, pos), state in self.states.items() if pos in positions}

    def exact(self, _client, _surface, _force, placements):
        return {key: self.states.get(key, "unplaced") for key in placements}

    def diagnose(self, *_args, **_kwargs):
        if self.states.get(LAB) != "pending":
            return []
        return [{"entity": LAB[0], "position": LAB[1], "item": "lab", "required": 1,
                 "reason": "pending" if self.covered else "out_of_construction_range",
                 "construction_covered": self.covered, "can_revive": self.covered,
                 "overlap_entities": ["big-electric-pole@-16.0,26.0"]}]

    def transferable_items(self, *_args):
        return dict(self.stock)

    def foreign_commitments(self, *_args, exclude=()):
        return Counter(name for (name, pos), state in self.states.items()
                       if state == "pending" and (name, pos) not in exclude)

    def plan_status(self, _client, _surface, _force, plan):
        self.funding_checks.append(plan)
        return {"remaining": dict(Counter(
            name for phase in plan["phases"] for action in phase["actions"]
            if action["action_type"] == "place_ghost"
            for name, pos in [self.key(action)]
            if self.states.get((name, pos)) != "installed"))}

    def build(self, _authorization, plan):
        placements = 0
        new = 0
        for phase in plan["phases"]:
            for action in phase["actions"]:
                key = self.key(action)
                if action["action_type"] == "configure_entity":
                    assert self.states[key] == "installed"
                    self.configured.append(action)
                    continue
                placements += 1
                if key not in self.states:
                    self.placements[key] += 1
                    self.states[key] = "pending"
                    new += 1
                    if key not in (LAB, SUBSTATION):
                        self.construct_at[key] = self.clock + 2
        return {"ok": True, "tick": 567121 + int(self.clock * 120),
                "failed_placements": 0, "recipe_failures": 0,
                "attempted_placements": placements, "succeeded_placements": placements,
                "placed_ghosts": new, "placed_entities": 0}


def test_trace_204106_power_bridge_yields_and_resumes_exact_substation(monkeypatch, tmp_path):
    from orchestrator.operation_invocations import Invocations
    from orchestrator.operation_session import DeterministicSession

    replay = ConstructionReplay(monkeypatch)
    consumer, source = (24.5, -8.5), (20.5, -13.5)
    target = ('substation', (19, -14))
    replay.stock['substation'] = 39
    session = DeterministicSession.__new__(DeterministicSession)
    session.client, session.bridge, session.emit = replay.client, replay.bridge, lambda _: None
    session.game_speed = 2.0
    session._maintain_mall = lambda: None
    session.invocations = replay.bridge.operation_invocations = Invocations(tmp_path, 'trace-204106')
    monkeypatch.setattr(cc, '_PENDING_POWER_BRIDGES', {})
    monkeypatch.setattr(live_base, 'pole_network_id', lambda *_: None)
    monkeypatch.setattr(live_base, 'nearest_powered_pole', lambda *_a, **_k: (source, 'medium-electric-pole'))
    monkeypatch.setattr(live_base, 'entity_at', lambda *_: {'name': 'electric-furnace'})
    monkeypatch.setattr(live_base, 'occupied_tiles', lambda *_a, **_k: set())
    monkeypatch.setattr(cc, '_hookup_pole_position', lambda *_: None)
    monkeypatch.setattr(cc, '_hookup_pole_candidates', lambda *_a, **_k: [target[1]])
    def generation(_client, _surface, _force, near):
        assert near == target[1]
        return 500 if replay.states.get(target) == 'installed' else 0

    monkeypatch.setattr(live_base, 'network_generation_kw', generation)
    monkeypatch.setattr(live_base, 'ghost_blockages', lambda *_a, **_k: [{
        'entity': target[0], 'position': target[1], 'item': target[0], 'required': 1,
        'construction_covered': True, 'can_revive': True, 'assigned_bots': 1,
        'construction_robots': 50, 'available_construction_robots': 0,
        'reason': 'no_available_construction_robots', 'network_item_count': 39,
    }])
    def build(authorization, plan):
        report = replay.build(authorization, plan)
        replay.construct_at.pop(target, None)
        return report

    replay.bridge.build_layout = build
    session._operations = lambda: {'power': lambda: cc.extend_power(
        replay.client, replay.bridge, 'nauvis', 'player', consumer, session.emit,
        substation_loads=((consumer, 3),),
    )}
    result = session.run('power')
    assert result['code'] == 'infrastructure_construction_wait'
    assert result['details']['consumer_position'] == list(consumer)
    assert result['details']['background_construction']
    assert result['details']['entities'][0]['assigned_bots'] == 1
    assert replay.clock < 10 and replay.placements == {target: 1}

    session.invocations = replay.bridge.operation_invocations = Invocations(tmp_path, 'trace-204106')
    assert session.invocations.acknowledged_power_bridge_wait('nauvis', 'player', (80, 80)) is None
    assert session.invocations.acknowledged_power_bridge_wait('nauvis', 'enemy', consumer) is None
    replay.stock['substation'] = 0  # The bot can hold the last unit in transit.
    monkeypatch.setattr(live_base, 'nearest_powered_pole', lambda *_a, **_k: pytest.fail('replanned owned bridge'))
    started = replay.clock
    assert session.run('power')['code'] == 'infrastructure_construction_wait'
    assert replay.clock - started < 10 and replay.placements == {target: 1}
    replay.states[target] = 'installed'
    assert session.run('power')['ok']
    assert replay.placements == {target: 1}


@pytest.mark.parametrize("interrupt", ["none", "after_supports", "changed_machine", "uncertain", "changed_requester"])
def test_trace_204102_d446_paired_mall_resumes_funded_ghosts(monkeypatch, tmp_path, interrupt):
    from orchestrator import mall_builder, mall_construction
    from orchestrator.material_reservations import CompactCellClaim
    from orchestrator.operation_invocations import Invocations, plan_sha256
    from orchestrator.operation_session import DeterministicSession
    from orchestrator.work_state import WorkStateSignal

    replay = ConstructionReplay(monkeypatch)
    owner = "paired_mall_iron-stick"
    allocation = ((32, 74), "left")
    anchor = ("substation", (42, 68))
    machine = ("assembling-machine-1", (33.5, 75.5))
    requester = ("requester-chest", (36.5, 75.5))
    provider = ("passive-provider-chest", (36.5, 74.5))
    supports = [requester, ("inserter", (35.5, 75.5)), ("inserter", (35.5, 74.5)), provider]
    ghosts = [machine, *supports]
    bill = Counter(name for name, _ in ghosts)
    replay.stock.update({**bill, "iron-plate": 4800, "iron-stick": 110, "steel-plate": 354, "stone": 108})
    replay.states[anchor] = "installed"
    replay.client.command = lambda _: json.dumps(dict.fromkeys((
        "configuration_preconditions", "unconfigured_recipe_preconditions", "container_configuration_preconditions",
    ), 1))
    session = DeterministicSession.__new__(DeterministicSession)
    session.client, session.bridge, session.emit = replay.client, replay.bridge, lambda _: None
    session.reference_point, session.game_speed = (0, 0), 2.0
    session._maintain_mall = lambda: None
    session.invocations = replay.bridge.operation_invocations = Invocations(tmp_path, "laya-C0-trace-s204102")
    ledger = MaterialReservationLedger(tmp_path, episode_id=session.invocations.episode_id,
                                       surface="nauvis", force="player")
    monkeypatch.setattr(material_reservations, "_ACTIVE_LEDGER", ledger)
    ledger.declare(owner, bill, replay.stock, target_item="iron-stick", hold_until_producing=True,
                   compact_cell=CompactCellClaim(allocation))
    monkeypatch.setattr(mall_builder, "_choose_slot", lambda *_a, **_k: allocation)
    monkeypatch.setattr(mall_builder, "cell_substation", lambda *_a: (42.0, 68.0))
    monkeypatch.setattr(mall_builder, "mall_cell_footprint_conflicts", lambda *_a: ())
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *_a, **_k: set())
    monkeypatch.setattr(live_base, "requester_logistic_groups", lambda *_a: ())
    monkeypatch.setattr(live_base, "pole_network_id", lambda *_a: 3)
    monkeypatch.setattr(live_base, "network_generation_kw", lambda *_a: 500)
    monkeypatch.setattr(live_base, "ghost_blockages", lambda *_a, **_k: [
        {"entity": name, "position": point, "item": name, "required": 1, "assigned_bots": 1,
         "construction_covered": True, "construction_robots": 33, "available_construction_robots": 0,
         "network_item_count": count, "reason": "pending"}
        for (name, point), count in zip(supports, (4, 23, 23, 4), strict=True)
        if replay.states[name, point] == "pending"
    ])
    groups = {}
    recipe = ""
    builds = []
    def build(authorization, plan):
        nonlocal recipe
        builds.append(copy.deepcopy(plan))
        result = replay.build(authorization, plan)
        for action in plan["phases"][0]["actions"]:
            if "logistic_sections" in action:
                assert action["configuration_preconditions"] == {"unit_number": 92}
                for section in action["logistic_sections"]:
                    assert section["group"] not in groups
                    groups[section["group"]] = section
            if "recipe" in action:
                assert not recipe
                assert action["configuration_preconditions"] == {
                    "unit_number": 91, "recipe": "", "logistic_condition": False, "circuit_enabled": False,
                    "requester": {"entity": requester[0], "position": {"x": 36.5, "y": 75.5},
                                  "unit_number": 92, "groups": sorted(groups)},
                    "provider": {"position": {"x": 36.5, "y": 74.5}, "unit_number": 93},
                }
                recipe = action["recipe"]
        if len(builds) == 1:
            replay.construct_at = {machine: 1}
            result["tick"] = 597476
            assert plan_sha256(plan) == "c580a04cf4bf0fa5851cfaa39c2237facfac00bef93e5e9c415f22fd022fde95"
            if interrupt == "uncertain":
                raise OSError("dispatch response lost")
        return result

    replay.bridge.build_layout = build
    services = []
    def bring_up(*_a, **kw):
        assert kw["logistic_chest_positions"] == [requester[1], provider[1]]
        assert all(replay.states[target] == "installed" for target in ghosts)
        services.append("bring_up")
        if interrupt in {"after_supports", "changed_machine"} and len(services) == 1:
            raise WorkStateSignal("interrupted after configuring supports", code="test_wait",
                                  classification="intended_difficulty", state="coverage_wait")

    monkeypatch.setattr(ab, "bring_stage_up", bring_up)
    monkeypatch.setattr(ab, "MANAGED_INTERMEDIATE_SOURCES", {})
    monkeypatch.setattr(ab, "_has_producer", lambda _c, _s, _f, item: item != "iron-stick" or bool(recipe))
    monkeypatch.setattr(ab, "_power_generation_capability_started", lambda *_a: True)
    # Rail is populated from the live recipe catalog in the episode.
    rail = {"ingredients": ["iron-stick", "steel-plate", "stone"], "amounts": [1, 1, 1], "product_amount": 2}
    plan = SimpleNamespace(spec=rail, promote_to_line=False, production_target=1)
    session._operations = lambda: {"produce": lambda **_p: ab._ingredient_sources(
        replay.client, replay.bridge, "nauvis", "player", "rail", session.reference_point,
        session.emit, plan, upgrade_bootstrap=False,
    )}
    ensure_produced = ab.ensure_produced
    def dispatch_prerequisite(client, bridge, surface, force, item, reference, emit, **_kwargs):
        assert item == "iron-stick"
        return mall_builder.build_compact_mall_stage(
            client, bridge, surface, force, item, {}, reference, bring_up, emit,
            machine_name=machine[0], required_allocation=allocation, reservation_owner=owner,
        )

    monkeypatch.setattr(ab, "ensure_produced", dispatch_prerequisite)
    if interrupt == "uncertain":
        with pytest.raises(OSError, match="dispatch response lost"):
            session.run("produce", item="rail", stock_target=1, finite=False)
    else:
        outcome = session.run("produce", item="rail", stock_target=1, finite=False)
        assert outcome["code"] == "infrastructure_construction_wait"
        assert outcome["details"]["background_construction"]
        assert outcome["details"]["reservation_owner"] == owner
        assert outcome["details"]["plan_sha256"] == "74974d65a030deb3d1c4feaf562f1f71f7cf40235e73d8fd3841effe6abc019a"
        assert {tuple(e["position"]) for e in outcome["details"]["entities"]} == {p for _, p in supports}
        assert all(e["assigned_bots"] == 1 for e in outcome["details"]["entities"])
        assert replay.clock < 10

    session.invocations = replay.bridge.operation_invocations = Invocations(tmp_path, ledger.episode_id)
    reopened = MaterialReservationLedger(tmp_path, episode_id=ledger.episode_id, surface="nauvis", force="player")
    monkeypatch.setattr(material_reservations, "_ACTIVE_LEDGER", reopened)
    assert reopened.projects[owner].compact_cell.dispatch_started
    monkeypatch.setattr(ab, "ensure_produced", ensure_produced)
    if interrupt == "uncertain":
        assert session.run("produce", item="rail")["code"] == "readback_required"
        assert len(builds) == 1
        return
    record, = session.invocations.returned_plans()
    assert record["paired_mall"]["owner"] == owner
    assert "logistic_sections" not in builds[0]["phases"][0]["actions"][2]
    for name, _ in supports:  # The dispatched bots can hold all of this stock in transit.
        replay.stock[name] = 0
    retry = session.run("produce", item="rail")
    assert retry["code"] == "infrastructure_construction_wait"
    assert retry["details"]["plan_sha256"] == outcome["details"]["plan_sha256"]
    assert retry["details"]["submitted_plan_sha256"] == outcome["details"]["submitted_plan_sha256"]
    assert len(replay.funding_checks) == len(builds) == 1

    for target in supports:
        replay.states[target] = "installed"
    if interrupt == "changed_requester":
        groups["mall:foreign:left"] = None
    elif interrupt != "none":
        groups["mall:other:right"] = None
    machine_unit = 91
    monkeypatch.setattr(live_base, "mall_gate_survey", lambda *_a, **_k: [{
        "entity": machine[0], "position": list(machine[1]), "recipe": recipe, "gate": False,
        "circuit_enabled": False, "surface": "nauvis", "force": "player", "unit_number": machine_unit,
        "requesters": [{"position": list(requester[1]), "unit_number": 92, "force": "player",
                        "groups": sorted(groups) if groups else {}}],
    }])
    monkeypatch.setattr(live_base, "plan_entity_health", lambda *_a: {"entities": [{"found": True, "unit": 93}]})
    outcome = session.run("produce", item="rail")
    if interrupt == "changed_requester":
        assert outcome["details"]["reason"] == "assembler_or_requester_changed"
        assert len(builds) == 1 and not recipe
        return
    if interrupt in {"after_supports", "changed_machine"}:
        assert outcome["code"] == "test_wait" and not recipe and len(builds) == 2
        session.invocations = replay.bridge.operation_invocations = Invocations(tmp_path, ledger.episode_id)
        if interrupt == "changed_machine":
            machine_unit = 94
        outcome = session.run("produce", item="rail")
        if interrupt == "changed_machine":
            assert outcome["details"]["reason"] == "configured_supports_changed"
            assert len(builds) == 2 and not recipe
            return
    assert replay.placements == dict.fromkeys(ghosts, 1)
    assert recipe == "iron-stick" and len(builds) == 3
    sibling = {} if interrupt == "none" else {"mall:other:right": None}
    assert groups == {**sibling, "mall:iron-stick:left": {
        "group": "mall:iron-stick:left", "multiplier": 15, "requests": [{"name": "iron-plate", "count": 1}],
    }}
    session._operations = lambda: {"produce": lambda **_p: mall_construction.resume_managed_paired_mall(
        replay.client, replay.bridge, "nauvis", "player", "iron-stick", session.reference_point,
        bring_up, session.emit,
    )}
    session.run("produce", item="rail")
    assert len(builds) == 3


def test_run10_owned_lab_yields_for_coverage_then_resumes_without_rebuy(monkeypatch, tmp_path):
    replay = ConstructionReplay(monkeypatch)
    ledger = MaterialReservationLedger(tmp_path, episode_id="s98808", surface="nauvis", force="player")
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", ledger)
    previous = logistic_lab_row(6, PACKS, origin=(80, 80))
    previous.update(surface="nauvis", force="player")
    path = ledger.path.with_suffix(".research-labs.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"baseline_labs": 0, "packets": [
        {"count": 6, "id": "research_labs_0", "complete": True, "plan": previous},
    ]}))
    monkeypatch.setattr(live_base, "find_clear_area", lambda *_a, **_k: (-20, 20))
    monkeypatch.setattr(ab, "_ensure_plan_construction_coverage", lambda *_a, **_k: None)
    services = []
    monkeypatch.setattr(ab, "extend_power", lambda *_a: services.append("power"))
    def health(_c, _s, _f, plan):
        return {"entities": [
            {"expected": {"position": a["position"]}, "found": True, "electric_network_id": 1, "energy": 1}
            for a in plan["phases"][0]["actions"]
        ]}
    monkeypatch.setattr(live_base, "plan_entity_health", health)
    monkeypatch.setattr(live_base, "logistic_network_ids", lambda _c, _s, positions: dict.fromkeys(positions, 1))
    monkeypatch.setattr(ab, "ensure_logistic_coverage", lambda *_a: services.append("logistics"))

    def coverage(_client, _bridge, _surface, _force, position, _emit, **_kwargs):
        assert position == LAB[1]
        assert replay.states[LAB] == "pending"
        if replay.cover_at is None:
            replay.cover_at = replay.clock + 4
            replay.construct_at[LAB] = replay.clock + 22
            raise cc.StuckError("wave pending", code="roboport_coverage_construction_wait",
                                state="constructing", classification="intended_difficulty")
        return replay.covered

    monkeypatch.setattr(ab, "extend_roboport_coverage", coverage)
    session = SimpleNamespace(client=replay.client, bridge=replay.bridge,
                              emit=lambda _: None, reference_point=(0, 0))

    monkeypatch.setattr(material_reservations, "_ACTIVE_LEDGER", ledger)
    with pytest.raises(cc.StuckError) as caught:
        research_operations.build_labs(session, count=7, packs=PACKS)
    assert caught.value.state == "coverage_wait"
    receipt = caught.value.details
    assert receipt["owner"] == "research_labs_6"
    assert receipt["target"] == list(LAB[1])
    assert receipt["progress"]["installed"] == 3
    assert replay.clock <= 15
    assert receipt["entities"][0]["construction_covered"] is False
    assert receipt["entities"][0]["owner_allocatable"] == 1
    assert receipt["entities"][0]["assigned_bots"] is None
    assert receipt["entities"][0]["items_in_transit"] is None
    _validate_research_labs(path.read_bytes())
    packet = json.loads(path.read_text())["packets"][-1]
    assert packet["construction_ack"] == receipt["plan_sha256"]
    assert packet["coverage_target"] == list(LAB[1])

    with pytest.raises(cc.StuckError, match="wave pending") as wave:
        research_operations.build_labs(session, count=6, packs=PACKS)
    assert wave.value.details["plan_sha256"] == receipt["plan_sha256"]
    assert wave.value.details["owner"] == receipt["owner"]
    replay.advance(4)
    result = research_operations.build_labs(session, count=7, packs=PACKS)

    assert result["ok"] and result["committed"] == 7
    assert len(replay.funding_checks) == 2  # Initial placement and requester configuration.
    assert set(replay.placements.values()) == {1}
    assert replay.states[LAB] == "installed" and replay.stock["lab"] == 0
    assert replay.configured[0]["logistic_sections"][0]["requests"][0]["name"] == "automation-science-pack"
    assert services == ["power", "logistics"]

    # A legacy completed packet may need its footprint repaired. That wait
    # must survive an exact restart ahead of requests to extend the lab row.
    record = json.loads(path.read_text())
    del record["packets"][-1]["construction_ack"]
    path.write_text(json.dumps(record))
    for action in previous["phases"][0]["actions"]:
        replay.states[replay.key(action)] = "installed"
    replay.covered = False
    replay.cover_at = None
    replay.states[LAB] = "pending"
    replay.construct_at.pop(LAB, None)
    with pytest.raises(cc.StuckError) as damaged:
        research_operations.build_labs(session, count=7, packs=PACKS)
    assert damaged.value.code == "construction_coverage_required"
    _validate_research_labs(path.read_bytes())
    with pytest.raises(cc.StuckError, match="wave pending"):
        research_operations.build_labs(session, count=8, packs=PACKS)
    assert len(json.loads(path.read_text())["packets"]) == 2


@pytest.mark.parametrize("build_at, uncovered", [(None, False), (26, False), (None, True)])
def test_substation_through_submission(monkeypatch, tmp_path, build_at, uncovered):
    from orchestrator.operation_invocations import Invocations
    from orchestrator.operation_session import DeterministicSession

    replay = ConstructionReplay(monkeypatch)
    session = DeterministicSession.__new__(DeterministicSession)
    session.client, session.bridge, session.emit = replay.client, replay.bridge, lambda _: None
    session.invocations = replay.bridge.operation_invocations = Invocations(tmp_path, "s98816")
    session._maintain_mall = lambda: None
    submissions = []

    def build(authorization, plan):
        report = replay.build(authorization, plan)
        path = tmp_path / f"layout-{len(submissions)}.json"
        path.write_text(json.dumps(report))
        submissions.append(plan)
        return path

    replay.bridge.build_layout = build
    monkeypatch.setattr(cc, "load_json", lambda path: json.loads(path.read_text()))
    replay.stock.update(dict.fromkeys(("assembling-machine-2", "transport-belt",
                                       "steel-chest", "fast-inserter", "medium-electric-pole"), 100))
    if build_at is not None:
        replay.construct_at[SUBSTATION] = build_at
    coverage_repairs = []

    def cover(*_args):
        if uncovered and replay.states.get(SUBSTATION) == "pending":
            coverage_repairs.append(SUBSTATION)
            replay.construct_at[SUBSTATION] = replay.clock + 2

    monkeypatch.setattr(ab, "_ensure_plan_construction_coverage", cover)
    if uncovered:
        monkeypatch.setattr(live_base, "ghost_blockages", lambda *_a, **_k: [{
            "entity": SUBSTATION[0], "position": SUBSTATION[1],
            "reason": "out_of_construction_range", "construction_covered": False,
        }])
    recoveries = []
    monkeypatch.setattr(ab, "_recover_partial_conversion_power",
                        lambda _c, _b, _s, _f, _recipe, point, _emit: recoveries.append(point))
    services = []

    def power(_client, _bridge, _surface, _force, _recipe, _plan, machines, substation, *_args):
        assert substation == SUBSTATION[1]
        assert replay.states[SUBSTATION] == "installed"
        assert all(replay.states["assembling-machine-2", point] == "installed" for point in machines)
        services.append("power")

    def feeds(_client, _bridge, _surface, _force, recipe, positions, sources, modes, *_args, **_kwargs):
        assert recipe == "copper-cable" and modes == {"copper-plate": "belt"}
        assert sources == {"copper-plate": (20.5, 30.5)}
        assert replay.states["steel-chest", positions["copper-plate"]] == "installed"
        services.append("feeds")

    monkeypatch.setattr(ab, "_power_and_raise_stage", power)
    monkeypatch.setattr(ab, "_connect_stage_feeds", feeds)

    def submit():
        return ab.build_conversion_stage(
            replay.client, replay.bridge, "nauvis", "player", "copper-cable",
            {"copper-plate": (20.5, 30.5)}, (0, 0), lambda _: None,
            placement_origin=(-30, -37), machine_count=6, zero_provider=True,
            inserter_type="fast-inserter",
        )

    session._operations = lambda: {"production_service": submit}
    if build_at is None:
        outcome = session.run("production_service")
        expected_code = "construction_coverage_required" if uncovered else "infrastructure_construction_wait"
        assert outcome["code"] == expected_code
        receipt = outcome["details"]
        assert receipt["owner"] == "conversion_copper-cable"
        assert receipt["entities"][0]["construction_covered"] is (False if uncovered else None)
        assert receipt["entities"][0]["network_item_count"] is None
        assert receipt["progress"]["installed"] == 18
        assert recoveries == ([] if uncovered else [SUBSTATION[1]]) and services == []
        session.invocations = replay.bridge.operation_invocations = Invocations(tmp_path, "s98816")
        assert session.invocations.has_acknowledged_construction_wait(
            receipt["owner"], receipt["plan_sha256"], "nauvis", "player",
            reservation_owner=receipt["reservation_owner"],
        )
        replay.stock["substation"] = 0
        replay.in_transit.add(SUBSTATION)
        if uncovered:
            assert session.run("production_service")["code"] == expected_code
            assert coverage_repairs == [SUBSTATION]
        else:
            replay.construct_at[SUBSTATION] = replay.clock + 4
    assert session.run("production_service")["ok"]
    assert len(replay.placements) == 85
    assert set(replay.placements.values()) == {1}
    assert replay.stock["substation"] == 0
    assert services == ["power", "feeds"]


@pytest.mark.parametrize("enabled,build_at,delivery_at,alternative_at", [
    (False, 1570 / 120, 14, 14), (True, 1570 / 120, 14, 10),
    (True, 26, 26, 10), (True, 274 / 120, 4, 4),
])
def test_funded_sulfur_delivery_uses_one_native_provider(
    monkeypatch, tmp_path, enabled, build_at, delivery_at, alternative_at,
):
    from orchestrator.operation_invocations import Invocations
    from orchestrator.operation_session import DeterministicSession

    replay = ConstructionReplay(monkeypatch)
    provider, position = SULFUR_PROVIDER
    replay.stock.update({provider: 1, "pipe": 18})
    ledger = MaterialReservationLedger(tmp_path, episode_id="s98806", surface="nauvis", force="player")
    monkeypatch.setattr(material_reservations, "_ACTIVE_LEDGER", ledger)
    session = DeterministicSession.__new__(DeterministicSession)
    session.client, session.bridge, session.emit = replay.client, replay.bridge, lambda _: None
    session.stage_delivery_yield_enabled = enabled
    session._maintain_mall = lambda: None
    session.invocations = replay.bridge.operation_invocations = Invocations(tmp_path, "s98806")
    events = []
    surveys = []
    stage_name = "sulfur stage"

    def find_site(*_args):
        surveys.append(replay.clock)
        # The live planner handed back the off-grid y of the historical receipt.
        return [(provider, -318.5, -44.0)]

    def build(authorization, plan):
        report = replay.build(authorization, plan)
        assert replay.states == {SULFUR_PROVIDER: "pending"}
        replay.construct_at[SULFUR_PROVIDER] = build_at
        replay.stock[provider] -= 1  # The assigned robot has taken its reserved item.
        replay.in_transit.add(SULFUR_PROVIDER)
        path = tmp_path / "sulfur-layout.json"
        path.write_text(json.dumps(report))
        return path

    def transfer(_client, _surface, item, count, destination):
        assert item == "pipe" and destination == position
        assert replay.states[SULFUR_PROVIDER] == "installed"
        events.append(("delivery", replay.clock))
        return count

    def alternative():
        events.append(("independent work", replay.clock))
        replay.advance(2)
        replay.stock["medium-electric-pole"] += 3
        return {"ok": True, "code": "ok"}

    replay.bridge.build_layout = build
    monkeypatch.setattr(cc, "load_json", lambda path: json.loads(path.read_text()))
    monkeypatch.setattr(live_base, "nearest_container", lambda *_a, **_k: None)
    monkeypatch.setattr(live_base, "chained_clear_spots", find_site)
    monkeypatch.setattr(live_base, "network_item_count", lambda *_a: 0)
    monkeypatch.setattr(live_base, "transferable_item_count", lambda *_a: 16)
    monkeypatch.setattr(live_base, "logistic_networks_covering", lambda *_a: (1, 1))
    monkeypatch.setattr(live_base, "transfer_stock", transfer)
    monkeypatch.setattr(ab, "ensure_logistic_coverage", lambda *_a: None)
    monkeypatch.setattr(live_base, "ghost_blockages", lambda *_a, **_k: [{
        "entity": provider, "position": position, "item": provider, "required": 1,
        "reason": f"missing_material:{provider}:1:0", "construction_covered": True,
        "network_item_count": 0, "construction_robots": 1, "available_construction_robots": 0,
        "assigned_bots": 1, "items_in_transit": 1,
    }])

    def sulfur():
        return {"ok": ab._apply_remedy(
            replay.client, replay.bridge, "nauvis", "player", stage_name, "materials:pipe:1",
            "pipe shortage", (-312.5, -28.5), (-302, -16), [], [], None, session.emit,
        )}

    session._operations = lambda: {"produce": sulfur, "alternative": alternative}
    outcome = session.run("produce")
    if enabled and build_at > 10:
        assert outcome["code"] == "infrastructure_construction_wait" and not outcome["ok"]
        receipt = outcome["details"]
        assert receipt["background_construction"] and receipt["progress"]["wait_seconds"] == 10
        assert receipt["entities"][0]["items_in_transit"] == 1
        assert ledger.projects[receipt["owner"]].state == "constructing"
        assert session.run("alternative")["ok"]
        assert events == [("independent work", 10)]
        assert replay.states[SULFUR_PROVIDER] == "pending"
        # Reopen durable receipts and retry while the original robot still carries the last chest.
        session.invocations = replay.bridge.operation_invocations = Invocations(tmp_path, "s98806")
        ledger = MaterialReservationLedger(tmp_path, episode_id="s98806", surface="nauvis", force="player")
        monkeypatch.setattr(material_reservations, "_ACTIVE_LEDGER", ledger)
        stage_name = "existing sulfur stage"
        retry = session.run("produce")
        if build_at > 22:
            assert retry["code"] == "infrastructure_construction_wait"
            assert retry["details"]["plan_sha256"] == receipt["plan_sha256"]
            assert retry["details"]["submitted_plan_sha256"] == receipt["submitted_plan_sha256"]
            assert replay.clock == 22
            assert session.run("produce")["ok"]
        else:
            assert retry["ok"]
    else:
        assert outcome["ok"]
        assert session.run("alternative")["ok"]
    assert ("delivery", delivery_at) in events
    assert ("independent work", alternative_at) in events
    assert replay.stock["medium-electric-pole"] == 4
    assert replay.placements == {SULFUR_PROVIDER: 1}
    assert len(replay.funding_checks) == 1 and surveys == [0]
    assert list(ledger.projects.values())[0].state == "completed"


@pytest.mark.lua
def test_construction_probe_tracks_exact_robot_orders_and_unknown_coverage():
    lua = pytest.importorskip("lupa").LuaRuntime()
    lua.execute("""
        result = nil
        rcon = {print=function(value) result=value end}
        defines = {build_check_type={ghost_revive=1}, inventory={robot_cargo=1}}
        local function ghost(x)
            return {valid=true,type='entity-ghost',ghost_name='lab',position={x=x,y=24.5},
                ghost_prototype={items_to_place_this={{name='lab',count=1}}}}
        end
        local ghosts = {ghost(-17.5), ghost(-15.5), ghost(-13.5)}
        local robot = {
            robot_order_queue={{target=ghost(-17.5),item_to_place={name='lab',count=1}},
                {target=ghost(-13.5),item_to_place={name='lab',count=1}}},
            get_inventory=function() return {get_item_count=function() return 1 end} end}
        local network={network_id=7,all_construction_robots=1,available_construction_robots=0,
            construction_robots={robot},get_item_count=function() return 0 end}
        game={forces={player={}},surfaces={nauvis={
            can_place_entity=function() return true end,
            find_entities_filtered=function() return ghosts end,
            find_logistic_networks_by_construction_area=function(p)
                if p.x==-15.5 then error('survey unavailable') end
                return {network}
            end}}}
    """)

    def command(code):
        lua.execute(code.removeprefix(live_base.SILENT_COMMAND_PREFIX))
        return lua.globals().result

    rows = live_base.ghost_blockages(SimpleNamespace(command=command), "nauvis", "player",
                                    include_assignments=True)
    first, unknown, queued = rows
    assert first["construction_covered"] is True and first["network_item_count"] == 0
    assert first["assigned_bots"] == 1 and first["items_in_transit"] == 1
    assert unknown["construction_covered"] is None and "assigned_bots" not in unknown
    assert queued["assigned_bots"] == 1 and "items_in_transit" not in queued


def test_run10_acknowledged_basic_inserter_module_row_resumes(tmp_path, monkeypatch):
    from orchestrator import stage_recovery as recovery
    from orchestrator.operation_invocations import Invocations
    from planners.local_layout_planner import LocalLayoutPlanner

    # layout_528553.json, run 10 decision 345. The planner chose basic inserters.
    recipe = "productivity-module"
    source_position = (20.5, 30.5)
    machine = (-10.5, 26.5)
    expected = {"advanced-circuit": (-13.5, 21.5), "electronic-circuit": (-13.5, 25.5)}
    plan = LocalLayoutPlanner().generate_line_layout(recipe, 1, -12, 23, inserter_type="inserter")
    plan = ab.strip_local_power(plan, remove_substations=False)
    ab._conversion_feed_plan(object(), object(), "nauvis", "player", recipe, plan,
                             dict.fromkeys(expected, source_position), 1, "transport-belt", "east", lambda _: None,
                             allow_logistic_inputs=False, max_belt_route_tiles=None, force_belt_inputs=True)
    plan.update(surface="nauvis", force="player")
    cc._ghostify_direct_infrastructure(plan)
    inv = Invocations(tmp_path, "episode")
    operation = inv.begin("production_service", {"item": recipe})
    report = tmp_path / "layout_528553.json"
    report.write_text(json.dumps({"ok": True, "tick": 528553, "failed_placements": 0, "recipe_failures": 0}))
    inv.submit(operation, lambda *_: report, {}, plan)
    bridge = SimpleNamespace(operation_invocations=Invocations(tmp_path, inv.episode_id))
    feeds = {}

    def delivery(_c, _b, _s, _f, name, item, source, destination, count, _emit, *, reuse_existing, mode):
        assert name == recipe and source == source_position and count == 1 and reuse_existing and mode == "belt"
        feeds[item] = destination
        return 1.0

    monkeypatch.setattr(live_base, "entity_at", lambda _c, _s, p: {"name": "steel-chest"} if p in expected.values() else None)
    monkeypatch.setattr(recovery, "ensure_ingredient_transport", delivery)
    monkeypatch.setattr(live_base, "progress_counters", lambda *_a: {machine: 0})

    def machine_health(*_args):
        assert feeds == expected
        return {machine: "item_ingredient_shortage"}, {machine: 1000}

    monkeypatch.setattr(live_base, "machine_health", machine_health)
    assert recovery.repair_existing_ingredient_transport(
        object(), bridge, "nauvis", "player", recipe, [machine], lambda _: source_position, lambda _: None,
    )
