# Path: tests/test_mall_gate_dedicated_ownership.py | Purpose: Mall stock gates never write to dedicated science machines (W7 C0-trunk-s206152).
from __future__ import annotations

from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab
from orchestrator import dedicated_science as science
from orchestrator import live_base, mall_construction
from orchestrator.session_config import OperationSessionConfig, use_session_config

pytestmark = pytest.mark.deterministic

ITEM = "advanced-circuit"
MALL = (55.5, 45.5)
DEDICATED = (155.5, -31.5)  # s206152: placed by scale_production, gated by mall_stock_gate_advanced-circuit
BORROWED = (61.5, 45.5)


@pytest.fixture
def gates(monkeypatch, tmp_path):
    monkeypatch.setattr(ab, "_MALL_STOCK_GATE_FLOORS", {})
    monkeypatch.setattr(ab, "_RAISED_STOCK_GATE_FLOORS", {})
    monkeypatch.setattr(ab, "_MALL_REFRESH_SIGNATURES", set())
    monkeypatch.setattr(ab.live_base, "entity_names_at",
                        lambda _c, _s, positions: {tuple(p): "assembling-machine-2" for p in positions})
    submitted = []
    monkeypatch.setattr(ab, "_submit", lambda _c, _b, _s, plan, label, _e: submitted.append(
        (label, [(a["position"]["x"], a["position"]["y"]) for a in plan["phases"][0]["actions"]])))
    owned = {"value": frozenset({DEDICATED})}

    def read(session):
        if isinstance(owned["value"], Exception):
            raise owned["value"]
        return owned["value"]
    monkeypatch.setattr(science, "dedicated_crafting_positions", read)
    bridge = SimpleNamespace(script_output=tmp_path, episode_id="fixture")
    client = SimpleNamespace(command=lambda *_a: "")
    return SimpleNamespace(submitted=submitted, owned=owned, bridge=bridge, client=client)


def _line(*positions):
    return live_base.LineState(recipe=ITEM, machine_count=len(positions), working_count=0,
                               output_position=None, machine_positions=tuple(positions))


def _configure(g, *positions, surface="nauvis", bridge=None):
    return ab._configure_owned_mall_gate(g.client, bridge or g.bridge, surface, "player", ITEM,
                                         _line(*positions), ab.LINE_RECIPES[ITEM], 3, lambda _m: None)


def test_mixed_line_gates_only_its_mall_cells(gates):
    assert _configure(gates, MALL, DEDICATED) == (MALL,)
    assert gates.submitted == [(f"mall_stock_gate_{ITEM}", [MALL])]


def test_all_dedicated_line_registers_and_submits_nothing(gates):
    assert _configure(gates, DEDICATED) == ()
    assert gates.submitted == [] and ab._MALL_STOCK_GATE_FLOORS == {}


def test_without_a_record_or_outside_its_scope_the_gate_is_unchanged(gates, monkeypatch):
    assert _configure(gates, MALL, DEDICATED, surface="vulcanus") == (MALL, DEDICATED)
    assert _configure(gates, MALL, DEDICATED, bridge=SimpleNamespace(script_output=None, episode_id=None)) \
        == (MALL, DEDICATED)
    gates.owned["value"] = frozenset()
    assert _configure(gates, DEDICATED) == (DEDICATED,)
    assert [positions for _, positions in gates.submitted] == [[MALL, DEDICATED], [MALL, DEDICATED], [DEDICATED]]


def test_unreadable_ownership_defers_without_a_gate(gates):
    gates.owned["value"] = ValueError("Invalid dedicated science scope")
    with pytest.raises(ab.ProductionPrerequisiteDeferred) as wait:
        _configure(gates, MALL, DEDICATED)
    assert wait.value.code == "mall_gate_dedicated_ownership_unknown"
    assert gates.submitted == [] and ab._MALL_STOCK_GATE_FLOORS == {}


def test_standing_refresh_keeps_loan_and_dedicated_exclusions(gates, monkeypatch):
    monkeypatch.setattr(ab.session_semantics, "integrate_behavior", lambda _name: False)
    monkeypatch.setattr(ab, "active_bootstrap_loans",
                        lambda *_a: [SimpleNamespace(machine_position=BORROWED)])
    monkeypatch.setattr(ab.live_base, "find_line", lambda *_a, **_k: _line(MALL, BORROWED, DEDICATED))
    monkeypatch.setattr(ab, "_standing_mall_stock_target", lambda *_a: 3)
    monkeypatch.setattr(ab, "_effective_mall_stock_gate", lambda *_a, **_k: 3)
    ab._refresh_owned_standing_gates(gates.client, gates.bridge, "nauvis", "player", lambda _m: None,
                                     requested={ITEM: 1})
    assert gates.submitted == [(f"mall_stock_gate_{ITEM}", [MALL])]


def test_managed_producer_does_not_open_a_dedicated_machine_gate(gates, monkeypatch):
    monkeypatch.setattr(ab, "MANAGED_INTERMEDIATE_SOURCES", {ITEM: (58.5, 44.5)})
    monkeypatch.setattr(mall_construction, "resume_managed_paired_mall", lambda *_a: None)
    monkeypatch.setattr(mall_construction, "resume_for_item", lambda *_a: None)
    monkeypatch.setattr(ab, "_complete_material_producer", lambda _item: None)
    monkeypatch.setattr(ab, "_production_started", lambda *_a, **_k: False)
    monkeypatch.setattr(ab.live_base, "find_line", lambda *_a, **_k: _line(DEDICATED))
    monkeypatch.setattr(ab, "_unborrowed_recipe_positions", lambda *_a: (DEDICATED,))
    monkeypatch.setattr(ab.live_base, "entity_statuses",
                        lambda _c, _s, positions: {p: "disabled_by_control_behavior" for p in positions})
    monkeypatch.setattr(ab.live_base, "network_item_count", lambda *_a: 1)
    with use_session_config(OperationSessionConfig(verify_managed_ac_live=True)):
        assert ab.ensure_produced(gates.client, gates.bridge, "nauvis", "player", ITEM, (0.0, 0.0),
                                  lambda _m: None) == (58.5, 44.5)
    assert gates.submitted == [] and ab._RAISED_STOCK_GATE_FLOORS == {}


def test_record_ownership_starts_at_placement_ack(tmp_path):
    session = SimpleNamespace(script_output=tmp_path, episode_id="fixture")
    assert science.dedicated_crafting_positions(session) == frozenset()
    origin = [154, -35]
    plan, ports, feeds = science._row_layout("iron-stick", origin, 0, 1, {"rail"})
    sources = {}
    for part, (point, direction) in feeds.items():
        sources[part] = [*science._after((*point, direction), -1), direction]
        plan["phases"].append({"name": "feed_" + part, "actions": [science._ghost("transport-belt", point, direction)]})
    packet = {"count": 1, "plan": plan, "ack": None}
    row = {"origin": origin, "ports": ports, "sources": sources, "packets": [packet]}
    record = {"version": 2, "episode_id": "fixture", "rows": {"iron-stick": row}}
    science._save(session, record)
    assert science.dedicated_crafting_positions(session) == frozenset()
    packet["ack"] = science.plan_sha256(plan)
    science._save(session, record)
    assert science.dedicated_crafting_positions(session) == frozenset({DEDICATED})
    science._save(session, {**record, "episode_id": "foreign"})
    with pytest.raises(ValueError, match="scope"):
        science.dedicated_crafting_positions(session)
