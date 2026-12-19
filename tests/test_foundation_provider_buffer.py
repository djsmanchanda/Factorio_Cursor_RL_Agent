# Path: tests/test_foundation_provider_buffer.py | Purpose: Opt-in owned tap-provider stock bar stays scoped and safe.
import json
from types import SimpleNamespace

import pytest

from orchestrator import foundation_provider_buffer as buffer
from orchestrator.construction_coverage import StuckError
from orchestrator.session_config import OperationSessionConfig
from orchestrator.work_state import WorkStateSignal
from planners.plan_validation import actions
from planners.smelter_block import generate_managed_refinery_plan, refinery_interfaces

from orchestrator import foundation_capacity as capacity
from orchestrator import foundation_plate_trunks as trunks
from tests.test_foundation_plate_trunk_replay import FORCE, SURFACE, _ensure, world  # noqa: F401


pytestmark = pytest.mark.deterministic

FURNACES = 12


def _state(mirror=False):
    plan = generate_managed_refinery_plan("iron-plate", FURNACES, origin_x=10, origin_y=20, vertical_mirror=mirror)
    interfaces = refinery_interfaces(FURNACES, origin_x=10, origin_y=20, vertical_mirror=mirror)
    state = SimpleNamespace(recipe="iron-plate", furnace_count=FURNACES, origin=(10, 20), variant="standard",
                            vertical_mirror=mirror, owned_actions=tuple(actions(plan)), interfaces=interfaces)
    district = SimpleNamespace(episode_id="test-episode", surface="nauvis", force="player",
                               recipe="iron-plate", replacement_submitted=True, replacement_origin=(10, 20),
                               replacement_provider=interfaces.provider, replacement_furnaces=FURNACES,
                               refinery_growth_target=None, pending_refinery_growth=None,
                               replacement_actions=tuple(actions(plan)))
    return state, district


class Live:
    def __init__(self, tap, *, bar=49, contents=None, requests=0, unit=7, slots=48, network_id=1):
        self.belt, self.inserter, self.chest = tap
        self.bar, self.contents, self.requests, self.unit, self.slots = bar, contents, requests, unit, slots
        self.network_id = network_id
        self.submitted = []

    def health(self, client, surface, force, plan):
        rows = []
        for a in plan["phases"][0]["actions"]:
            # Native plan_entity_health reports recipe/lifetime_crafts errors on belts, inserters and containers.
            reads = {"deconstructing": "value", "recipe": "error", "lifetime_crafts": "error"}
            errors = {"recipe": "not a crafter", "lifetime_crafts": "not a crafter"}
            row = {"expected": {"name": a["entity"], "position": a["position"]}, "found": True,
                   "errors": errors, "reads": reads, "deconstructing": False, "type": a["entity"], "unit": 1}
            if a["entity"].endswith("inserter"):
                reads.update(pickup_position="value", drop_position="value")
                row.update(pickup_position=self.belt["position"],
                           drop_position={"x": self.chest["position"]["x"], "y": self.chest["position"]["y"] + 0.2})
            if a["entity"] == buffer.PROVIDER:
                reads.update(contents="value", inventory_bar="value", inventory_slots="value")
                row.update(type="logistic-container", unit=self.unit, inventory_slots=self.slots,
                           inventory_bar=self.bar, contents={} if self.contents is None else self.contents)
            rows.append(row)
        return {"entities": rows}

    def submit(self, client, bridge, surface, plan, name, emit, **kwargs):
        action = plan["phases"][0]["actions"][0]
        self.submitted.append(action)
        self.bar = min(self.slots, action["inventory_limit"]["count"] // 100) + 1


@pytest.fixture
def live(monkeypatch):
    def install(state, enabled=True, reserved=None, **kwargs):
        tap = buffer.tap_actions(state)
        fake = Live(tap, **kwargs)
        config = OperationSessionConfig()
        if enabled:
            object.__setattr__(config, "foundation_provider_buffer", True)
        monkeypatch.setattr(buffer, "active_session_config", lambda: config)
        monkeypatch.setattr(buffer.live_base, "plan_entity_health", fake.health)
        monkeypatch.setattr(buffer, "_network_read", lambda *a: {
            "unit": fake.unit, "stack_size": 100, "network_id": fake.network_id})
        monkeypatch.setattr(buffer.live_base, "logistic_request_total", lambda *a: fake.requests)
        monkeypatch.setattr(buffer, "supports_guarded_configuration", lambda client, name: True)
        ledger = (SimpleNamespace(surface="nauvis", force="player", episode_id="test-episode",
                                  required_stock=lambda item: reserved if item == "iron-plate" else 0)
                  if reserved is not None else None)
        monkeypatch.setattr(buffer, "active_material_ledger", lambda: ledger)
        monkeypatch.setattr("orchestrator.construction_coverage._submit", fake.submit)
        return fake
    return install


@pytest.mark.parametrize("mirror", [False, True])
def test_bars_owned_provider_to_half_with_unit_guard_and_readback(live, mirror):
    state, district = _state(mirror)
    fake = live(state, contents=[{"name": "iron-plate", "count": 4800}], requests=119)
    assert buffer.apply(None, None, "nauvis", "player", "iron-plate", district, state, emit=lambda _: None) == "configured"
    (action,) = fake.submitted
    assert action["entity"] == buffer.PROVIDER and action["configuration_preconditions"] == {"unit_number": 7}
    assert action["inventory_limit"]["count"] == 2400 and fake.bar == 25
    # A second pass is a no-op once the bar matches.
    assert buffer.apply(None, None, "nauvis", "player", "iron-plate", district, state, emit=lambda _: None) == "matched"
    assert len(fake.submitted) == 1


def test_flag_off_and_unowned_scopes_never_touch_live(live, monkeypatch):
    state, district = _state()
    fake = live(state, enabled=False)
    monkeypatch.setattr(buffer.live_base, "plan_entity_health", lambda *a: pytest.fail("read while off"))
    assert buffer.apply(None, None, "nauvis", "player", "iron-plate", district, state) == "disabled"
    live(state)
    monkeypatch.setattr(buffer.live_base, "plan_entity_health", lambda *a: pytest.fail("read out of scope"))
    assert buffer.apply(None, None, "nauvis", "player", "iron-plate", None, state) == "unowned"
    assert buffer.apply(None, None, "vulcanus", "player", "iron-plate", district, state) == "foreign_scope"
    assert buffer.apply(None, None, "nauvis", "enemy", "iron-plate", district, state) == "foreign_scope"
    foreign_surface = SimpleNamespace(**{**vars(district), "surface": "gleba"})
    assert buffer.apply(None, None, "nauvis", "player", "iron-plate", foreign_surface, state) == "foreign_scope"
    foreign_force = SimpleNamespace(**{**vars(district), "force": "enemy"})
    assert buffer.apply(None, None, "nauvis", "player", "iron-plate", foreign_force, state) == "foreign_scope"
    other_bridge = SimpleNamespace(episode_id="other-episode")
    assert buffer.apply(None, other_bridge, "nauvis", "player", "iron-plate", district, state) == "unowned"
    unsubmitted = SimpleNamespace(**{**vars(district), "replacement_submitted": False})
    assert buffer.apply(None, None, "nauvis", "player", "iron-plate", unsubmitted, state) == "unowned"
    pending = SimpleNamespace(**{**vars(district), "pending_refinery_growth": {"target_tier": 18}})
    assert buffer.apply(None, None, "nauvis", "player", "iron-plate", pending, state) == "cutover_pending"
    growth = SimpleNamespace(**{**vars(district), "refinery_growth_target": 18})
    assert buffer.apply(None, None, "nauvis", "player", "iron-plate", growth, state) == "cutover_pending"
    cutover_plan = {
        "surface": "nauvis", "force": "player",
        "phases": [{"name": "retire_refinery_cutover_iron-plate", "actions": [
            {"action_type": "remove_entity", "entity": buffer.PROVIDER,
             "position": {"x": state.interfaces.provider[0], "y": state.interfaces.provider[1]}}]}],
    }
    cutover_bridge = SimpleNamespace(
        episode_id="test-episode",
        operation_invocations=SimpleNamespace(returned_plans=lambda phase_prefixes=(): [
            {"plan": cutover_plan, "report": {"ok": True, "tick": 100, "failed_placements": 0, "recipe_failures": 0}}]),
    )
    assert buffer.apply(None, cutover_bridge, "nauvis", "player", "iron-plate", district, state) == "cutover_pending"
    foreign = SimpleNamespace(**{**vars(district), "replacement_actions": ()})
    assert buffer.apply(None, None, "nauvis", "player", "iron-plate", foreign, state) == "unowned"
    assert fake.submitted == []


@pytest.mark.parametrize("kwargs, outcome", [
    ({"bar": 10}, "tighter_existing"),
    ({"bar": 25}, "matched"),
    ({"bar": 49, "requests": 3000, "reserved": 2000}, "matched"),
    ({"bar": 10, "requests": 3000, "reserved": 2000}, "tighter_existing"),
    ({"contents": [{"name": "copper-plate", "count": 5}]}, "mixed_chest"),
])
def test_keeps_tighter_limits_noops_and_mixed_chests(live, kwargs, outcome):
    state, district = _state()
    fake = live(state, **kwargs)
    assert buffer.apply(None, None, "nauvis", "player", "iron-plate", district, state, emit=lambda _: None) == outcome
    assert fake.submitted == []


@pytest.mark.parametrize("requests, reserved, expected_bar", [
    (3000, 0, 31),
    (0, 3000, 31),
    (1500, 1500, 31),
    (119, 0, 25),
])
def test_live_requests_and_reservations_widen_the_bar(live, requests, reserved, expected_bar):
    state, district = _state()
    fake = live(state, requests=requests, reserved=reserved)
    assert buffer.apply(None, None, "nauvis", "player", "iron-plate", district, state, emit=lambda _: None) == "configured"
    assert fake.bar == expected_bar


def test_network_read_uses_small_read_and_fails_closed_without_network(live, monkeypatch):
    state, district = _state()
    fake = live(state, network_id=None)
    assert buffer.apply(None, None, "nauvis", "player", "iron-plate", district, state) == "no_network"
    assert fake.submitted == []

    # Exercise the real _network_read Lua query and JSON parser directly.
    monkeypatch.undo()
    queries = []
    replies = iter([
        json.dumps({"unit": 7, "stack_size": 100, "network_id": 4}),
        json.dumps({"unit": 7, "stack_size": 100, "network_id": False}),
        "{}",
        "not-json",
        json.dumps({"unit": 7, "stack_size": 0, "network_id": 4}),
    ])
    monkeypatch.setattr(buffer.live_base, "run_silent_command", lambda _client, lua: (queries.append(lua), next(replies))[1])
    assert buffer._network_read(None, "nauvis", "player", "iron-plate", (1.5, 2.5)) == {
        "unit": 7, "stack_size": 100, "network_id": 4}
    assert "requesters" not in queries[0] and "logistic_network" in queries[0] and "stack_size" in queries[0]
    assert buffer._network_read(None, "nauvis", "player", "iron-plate", (1.5, 2.5)) == {
        "unit": 7, "stack_size": 100, "network_id": None}
    assert buffer._network_read(None, "nauvis", "player", "iron-plate", (1.5, 2.5)) is None
    assert buffer._network_read(None, "nauvis", "player", "iron-plate", (1.5, 2.5)) is None
    assert buffer._network_read(None, "nauvis", "player", "iron-plate", (1.5, 2.5)) is None


def test_replaced_unit_and_unsupported_capability_are_not_configured(live, monkeypatch):
    state, district = _state()
    fake = live(state)
    monkeypatch.setattr(buffer, "_network_read", lambda *a: {"unit": 99, "stack_size": 100, "network_id": 1})
    assert buffer.apply(None, None, "nauvis", "player", "iron-plate", district, state) == "unverified"
    assert fake.submitted == []

    fake = live(state)
    monkeypatch.setattr(buffer, "supports_guarded_configuration", lambda client, name: False)
    assert buffer.apply(None, None, "nauvis", "player", "iron-plate", district, state) == "unsupported"
    assert fake.submitted == []


def test_mismatched_tap_or_deconstructing_provider_is_left_alone(live, monkeypatch):
    state, district = _state()
    fake = live(state)
    real = fake.health

    def elsewhere(*args):
        reply = real(*args)
        for row in reply["entities"]:
            if "pickup_position" in row:
                row["pickup_position"] = {"x": 0.5, "y": 0.5}
        return reply

    monkeypatch.setattr(buffer.live_base, "plan_entity_health", elsewhere)
    assert buffer.apply(None, None, "nauvis", "player", "iron-plate", district, state) == "tap_mismatch"

    def deconstructing(*args):
        reply = real(*args)
        reply["entities"][-1]["deconstructing"] = True
        return reply

    monkeypatch.setattr(buffer.live_base, "plan_entity_health", deconstructing)
    assert buffer.apply(None, None, "nauvis", "player", "iron-plate", district, state) == "unverified"
    assert fake.submitted == []


def test_unknown_reads_and_stock_fail_closed(live, monkeypatch):
    state, district = _state()
    fake = live(state)
    real = fake.health

    # Empty Lua table {} for contents is valid (empty chest).
    assert buffer.apply(None, None, "nauvis", "player", "iron-plate", district, state, emit=lambda _: None) == "configured"

    # Missing or errored directly relevant read fails closed.
    for entity_index, read_key in [(0, "deconstructing"), (1, "pickup_position"), (2, "contents"), (2, "inventory_bar")]:
        fake = live(state)
        real = fake.health

        def broken(*args, idx=entity_index, key=read_key, base=real):
            reply = base(*args)
            reply["entities"][idx]["reads"][key] = "error"
            return reply

        monkeypatch.setattr(buffer.live_base, "plan_entity_health", broken)
        assert buffer.apply(None, None, "nauvis", "player", "iron-plate", district, state) == "unverified"
        assert fake.submitted == []

    # Unknown stock shape (non-empty dict or malformed entry) fails closed.
    for bad_contents in [{"iron-plate": 10}, [{"name": "iron-plate", "count": -1}], "unknown"]:
        fake = live(state, contents=bad_contents)
        assert buffer.apply(None, None, "nauvis", "player", "iron-plate", district, state) == "unverified"
        assert fake.submitted == []

    # Telemetry/read errors fail closed without swallowing unexpected errors.
    fake = live(state)
    monkeypatch.setattr(buffer.live_base, "plan_entity_health", lambda *a: (_ for _ in ()).throw(
        buffer.live_base.TelemetryError("rcon timeout")))
    assert buffer.apply(None, None, "nauvis", "player", "iron-plate", district, state) == "unverified"

    fake = live(state)
    monkeypatch.setattr(buffer.live_base, "logistic_request_total", lambda *a: (_ for _ in ()).throw(ValueError("bad")))
    assert buffer.apply(None, None, "nauvis", "player", "iron-plate", district, state) == "unverified"

    fake = live(state)
    monkeypatch.setattr(buffer.live_base, "logistic_request_total", lambda *a: -5)
    assert buffer.apply(None, None, "nauvis", "player", "iron-plate", district, state) == "unverified"

    fake = live(state)
    monkeypatch.setattr(buffer, "active_material_ledger", lambda: SimpleNamespace(
        surface="gleba", force="player", episode_id="test-episode", required_stock=lambda _: 0))
    assert buffer.apply(None, None, "nauvis", "player", "iron-plate", district, state) == "unverified"
    assert fake.submitted == []


def test_guarded_submit_errors_and_work_state_signal_propagate(live, monkeypatch):
    state, district = _state()
    live(state)

    def precondition_failed(*args, **kwargs):
        raise StuckError("guarded configure failed", code="infrastructure_collision",
                         details={"blockers": [{"reason": "configuration_precondition_failed:unit_number_mismatch"}]})

    monkeypatch.setattr("orchestrator.construction_coverage._submit", precondition_failed)
    with pytest.raises(StuckError, match="guarded configure failed"):
        buffer.apply(None, None, "nauvis", "player", "iron-plate", district, state, emit=lambda _: None)

    def submit_signal(*args, **kwargs):
        raise WorkStateSignal("still a ghost", code="infrastructure_construction_wait",
                              classification="intended_difficulty", state="constructing")

    monkeypatch.setattr("orchestrator.construction_coverage._submit", submit_signal)
    with pytest.raises(WorkStateSignal, match="still a ghost"):
        buffer.apply(None, None, "nauvis", "player", "iron-plate", district, state, emit=lambda _: None)

    def read_signal(*args, **kwargs):
        raise WorkStateSignal("wait on read", code="science_source_construction",
                              classification="intended_difficulty", state="constructing")

    monkeypatch.setattr(buffer.live_base, "plan_entity_health", read_signal)
    with pytest.raises(WorkStateSignal, match="wait on read"):
        buffer.apply(None, None, "nauvis", "player", "iron-plate", district, state, emit=lambda _: None)


def test_readback_mismatch_is_reported(live, monkeypatch):
    state, district = _state()
    fake = live(state)
    monkeypatch.setattr("orchestrator.construction_coverage._submit", lambda *a, **k: fake.submitted.append(a[3]))
    assert buffer.apply(None, None, "nauvis", "player", "iron-plate", district, state, emit=lambda _: None) == "readback_mismatch"
    assert len(fake.submitted) == 1


@pytest.mark.parametrize("flag", [True, False])
def test_endpoint_hook_reaches_owned_c0_refinery_only_after_verified_build(world, live, monkeypatch, flag):  # noqa: F811
    calls = []
    monkeypatch.setattr(buffer, "enabled", lambda: flag)
    monkeypatch.setattr(buffer, "apply", lambda *args: calls.append(args))
    world.foundation("iron-plate", (95., 8.), owned=True)
    assert _ensure(world, "iron-plate", "electronic-circuit", 2, shared=False)
    assert trunks.endpoint(world.client, world.bridge, SURFACE, FORCE, "iron-plate", "electronic-circuit")
    if not flag:
        assert calls == []
        return
    # Build passes only; the read-only lookup above never configures anything.
    assert calls and all(args[4] == "iron-plate" and args[5] is not None for args in calls)
    client, bridge, surface, force, item, district, state, emit = calls[-1]
    assert state == capacity.committed_refinery(district)
    tap = buffer.tap_actions(state)
    owned = {buffer._key(a) for a in (state.owned_actions or district.replacement_actions)}
    assert tap is not None and all(buffer._key(a) in owned for a in tap)
    # Real district/state from foundation_plate_trunks passes full ownership checks in buffer.apply.
    monkeypatch.undo()
    fake = live(state, requests=119)
    assert buffer.apply(client, bridge, surface, force, item, district, state, emit=lambda _: None) == "configured"
    assert fake.bar == 25


def test_imported_refinery_never_reaches_the_hook(world, monkeypatch):  # noqa: F811
    calls = []
    monkeypatch.setattr(buffer, "enabled", lambda: True)
    monkeypatch.setattr(buffer, "apply", lambda *args: calls.append(args))
    world.foundation("iron-plate", (95., 8.), owned=True)
    imported = capacity.committed_refinery(world.ledger.load("iron-plate"))
    # Same installed geometry, but discovered rather than owned by this episode's ledger.
    monkeypatch.setattr(trunks, "_district", lambda *_: None)
    monkeypatch.setattr(trunks, "_discover_imported", lambda *_: imported)
    assert _ensure(world, "iron-plate", "electronic-circuit", 2, shared=False)
    assert calls == []
