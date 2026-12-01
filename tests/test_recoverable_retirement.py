# Path: tests/test_recoverable_retirement.py
# Purpose: Prove planner-owned teardown uses bot deconstruction and exact restart-safe identity.

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from orchestrator import recoverable_retirement as retirement


def _plan() -> dict:
    return {"phases": [{"name": "retire", "actions": [
        {
            "action_type": "remove_entity",
            "entity": "electric-furnace",
            "position": {"x": 1.5, "y": 2.5},
        },
        {
            "action_type": "remove_entity",
            "entity": "passive-provider-chest",
            "position": {"x": 1.5, "y": 5.5},
        },
    ]}]}


def test_retirement_orders_bot_deconstruction_and_waits_for_recovery(
    monkeypatch,
) -> None:
    observations = iter((
        {
            (1.5, 2.5): {"name": "electric-furnace"},
            (1.5, 5.5): {"name": "passive-provider-chest"},
        },
        {
            (1.5, 2.5): {"name": "NONE"},
            (1.5, 5.5): {"name": "NONE"},
        },
    ))
    monkeypatch.setattr(
        retirement.live_base, "entity_signatures_at",
        lambda *_a, **_k: next(observations),
    )
    monkeypatch.setattr(retirement, "load_json", lambda report: report)
    calls: list[tuple[dict, dict, str, str]] = []

    def execute(authorization, plan, *, surface, force):
        calls.append((authorization, plan, surface, force))
        return {"actions": [
            {"status": "success"}, {"status": "success"},
        ]}

    messages: list[str] = []
    count = retirement.retire_entities_via_bots(
        object(), SimpleNamespace(execute_deconstruction=execute),
        "nauvis", "player", _plan(), "iron_starter", messages.append,
    )

    assert count == 2
    authorization, plan, surface, force = calls[0]
    assert authorization["approved_actions"] == ["apply_deconstruction"]
    assert authorization["scope_limits"]["max_count"] == 2
    assert surface == "nauvis" and force == "player"
    assert [action["action"] for action in plan["actions"]] == [
        "deconstruct_entity", "deconstruct_entity",
    ]
    assert {action["name"] for action in plan["actions"]} == {
        "electric-furnace", "passive-provider-chest",
    }
    assert "construction bots" in messages[0]


def test_retirement_skips_already_absent_entities_on_restart(monkeypatch) -> None:
    observations = iter((
        {
            (1.5, 2.5): {"name": "NONE"},
            (1.5, 5.5): {"name": "passive-provider-chest"},
        },
        {(1.5, 5.5): {"name": "NONE"}},
    ))
    monkeypatch.setattr(
        retirement.live_base, "entity_signatures_at",
        lambda *_a, **_k: next(observations),
    )
    monkeypatch.setattr(retirement, "load_json", lambda report: report)
    submitted: list[dict] = []

    def execute(_authorization, plan, **_scope):
        submitted.append(plan)
        return {"actions": [{"status": "success"}]}

    count = retirement.retire_entities_via_bots(
        object(), SimpleNamespace(execute_deconstruction=execute),
        "nauvis", "player", _plan(), "iron_starter", lambda _m: None,
    )

    assert count == 1
    assert [action["name"] for action in submitted[0]["actions"]] == [
        "passive-provider-chest",
    ]


def test_retirement_rejects_a_different_live_occupant(monkeypatch) -> None:
    monkeypatch.setattr(
        retirement.live_base, "entity_signatures_at",
        lambda *_a, **_k: {
            (1.5, 2.5): {"name": "assembling-machine-2"},
            (1.5, 5.5): {"name": "passive-provider-chest"},
        },
    )
    bridge = SimpleNamespace(
        execute_deconstruction=lambda *_a, **_k: pytest.fail(
            "ownership mismatch must fail before mutation"
        ),
    )

    with pytest.raises(
        retirement.RecoverableRetirementError,
        match="assembling-machine-2, expected planner-owned electric-furnace",
    ):
        retirement.retire_entities_via_bots(
            object(), bridge, "nauvis", "player", _plan(),
            "iron_starter", lambda _m: None,
        )


def test_selected_starter_retirement_yields_and_recovers_provider_after_drain(monkeypatch):
    from orchestrator import autonomous_builder as builder, session_semantics
    from planners.smelter_block import refinery_interfaces

    # Seed 204105: four acknowledged machinery targets and a stocked provider
    # at (54.5, -70.5). Quantities and bot pickups are synthetic test inputs.
    monkeypatch.setattr(session_semantics, "_operation_session_active", True)
    origin = (78.0, -95.0)
    provider = refinery_interfaces(6, origin_x=origin[0], origin_y=origin[1], variant="basic").provider
    state = SimpleNamespace(recipe="stone-brick", ore="stone", lifecycle_state="validating",
                            surface="nauvis", force="player",
                            replacement_origin=origin, replacement_provider=provider,
                            replacement_furnaces=6, transport_source=(70.5, -82.5),
                            replacement_actions=(), transport_actions=(),
                            starter_geometry={"drill_position": [54.5, -64.5],
                                              "output_direction": "north", "pole_side": 1},
                            retained_providers=())
    ledger = SimpleNamespace(mark_released=lambda recipe: setattr(state, "lifecycle_state", "released"))
    monkeypatch.setattr(builder, "_BOOTSTRAP_DISTRICT_LEDGER", ledger)
    monkeypatch.setattr(builder, "_measured_bootstrap_replacement_output", lambda *_: 1)
    monkeypatch.setattr(builder.live_base, "chest_contents", lambda *_: {"stone-brick": 1})
    monkeypatch.setattr(builder.live_base, "pole_context", lambda *_: None)
    monkeypatch.setattr(builder, "_ensure_power_anchor_on_generated_network", lambda *_, **__: None)
    monkeypatch.setattr(builder, "_bring_modular_refinery_up",
                        lambda *_, **__: pytest.fail("repeated a selected retirement after first delivery"))
    monkeypatch.setattr(retirement.time, "sleep", lambda *_: pytest.fail("polled for bot deconstruction"))
    monkeypatch.setattr(retirement, "load_json", lambda report: report)

    chest_position = (54.5, -70.5)
    chest_target = ("passive-provider-chest", chest_position)
    plan = builder.direct_starter_retirement_plan(state)
    entities = {(a["position"]["x"], a["position"]["y"]): a["entity"]
                for a in plan["phases"][0]["actions"]}
    machinery = {(name, position) for position, name in entities.items() if position != chest_position}
    assert len(machinery) == 4 and entities[chest_position] == chest_target[0]
    surveys = []
    missing_readbacks = set()

    def signatures(_client, _surface, _force, positions):
        surveys.append(positions)
        return {point: {"name": entities.get(point, "NONE")} for point in positions
                if point not in missing_readbacks}

    monkeypatch.setattr(retirement.live_base, "entity_signatures_at", signatures)
    orders: list[set] = []
    inventory_state = "stocked"
    stock = {"stone-brick": 87}
    network_id: str | bool = "12"

    def read_provider(_client, surface, force, position):
        assert (surface, force, position) == ("nauvis", "player", chest_position)
        assert all(point not in entities for _, point in machinery)
        return "ordered" if {chest_target} in orders else inventory_state

    monkeypatch.setattr(retirement.live_base, "passive_provider_retirement_state", read_provider)
    free_storage = 0

    def storage_room(_client, _surface, _force, targets):
        assert targets == (chest_target,)
        return 1, free_storage

    monkeypatch.setattr(retirement.live_base, "teardown_storage_room", storage_room)

    def submit(_approval, plan, **_scope):
        orders.append({(a["name"], (a["position"]["x"], a["position"]["y"])) for a in plan["actions"]})
        return {"actions": [{"status": "success"} for _ in plan["actions"]]}

    bridge = SimpleNamespace(operation_invocations=object(), execute_deconstruction=submit)

    def retire(client, bridge, surface, force, *_args, **_kwargs):
        state.lifecycle_state = "retiring"
        return builder._finish_direct_starter_retirement(client, bridge, surface, force, state, lambda _: None)

    monkeypatch.setattr(builder, "_retire_standing_bootstrap_cells", retire)

    def command(text):
        assert text.startswith("/sc ") and "targeted_items_pickup" in text
        rows = []
        for position in planned_positions:
            name = entities.get(position, "NONE")
            assert f'"x":{position[0]},"y":{position[1]}' in text.replace(r'\"', '"')
            row = {"observed": name}
            if name == chest_target[0]:
                row.update(ordered={chest_target} in orders, network_id=network_id)
                if network_id:
                    row.update(logistic_robots=50, targeted_pickups={"stone-brick": 4} if stock else [])
                if inventory_state != "unknown":
                    row["stock"] = stock or []
            rows.append(row)
        return json.dumps({"tick": 374586, "targets": {"stone-brick": rows}})

    planned_positions = tuple(entities)
    client = SimpleNamespace(command=command)

    def observe(phase):
        facts = retirement.observe_retirement_targets(client, "nauvis", "player", {"stone-brick": plan})
        observation = facts["stone-brick"]
        assert observation["phase"] == phase
        assert observation["source_tick"] == 374586
        return observation["provider"]

    def reconcile():
        with session_semantics.use_integrate_semantics():
            assert builder._reconcile_submitted_bootstrap_replacement(
                client, bridge, "nauvis", "player", state, lambda _: None, retirement_selected=True,
            ) == provider
        return state.lifecycle_state

    assert reconcile() == "retiring"
    assert len(surveys) == 2  # preflight and one native bot readback
    assert orders == [machinery]
    observe("machinery_pending")

    for _, point in machinery:
        del entities[point]
    assert reconcile() == "retiring"
    assert observe("provider_stocked") == {
        "position": [54.5, -70.5], "status": "stocked", "stock": {"stone-brick": 87},
        "network_id": "12", "logistic_coverage": True, "logistic_robots": 50,
        "targeted_pickups": {"stone-brick": 4},
    }
    network_id = False
    stock = {"stone-brick": 51}
    assert reconcile() == "retiring"
    assert observe("provider_stocked")["logistic_coverage"] is False
    assert orders == [machinery] and entities == {chest_position: chest_target[0]}

    inventory_state = "unknown"
    assert reconcile() == "retiring"
    assert observe("provider_unknown")["stock"] is None
    assert orders == [machinery]

    inventory_state = "empty"
    stock = {}
    assert observe("provider_empty")["stock"] == {}
    with pytest.raises(retirement.RecoverableRetirementStorageWait):
        reconcile()
    assert orders == [machinery]
    free_storage = 1
    assert reconcile() == "retiring"
    observe("provider_ordered")
    assert reconcile() == "retiring"  # the native order survives a retry
    assert orders == [machinery, {chest_target}]

    del entities[chest_position]
    missing_readbacks.add(chest_position)
    assert reconcile() == "retiring"
    missing_readbacks.clear()
    observe("targets_absent")
    assert state.lifecycle_state == "retiring"
    assert reconcile() == "released"
    assert state.lifecycle_state == "released"
    assert orders == [machinery, {chest_target}]
