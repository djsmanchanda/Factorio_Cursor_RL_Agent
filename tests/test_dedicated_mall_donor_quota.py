# Path: tests/test_dedicated_mall_donor_quota.py | Purpose: Acknowledged dedicated science machines never count as mall donor capacity or surviving duplicates.
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab
from orchestrator import dedicated_science as science
from orchestrator import live_base
from orchestrator.mall_bootstrap import MallBootstrapLoan
from orchestrator.session_config import OperationSessionConfig, use_session_config

pytestmark = pytest.mark.deterministic

REF = (0.0, 0.0)
MALL_LEFT = (33.5, 45.5)
MALL_RIGHT = (39.5, 45.5)
MALL_REQUESTER = (36.5, 45.5)
MALL_PROVIDERS = ((36.5, 44.5), (36.5, 46.5))
OTHER_LEFT = (33.5, 33.5)
OTHER_RIGHT = (39.5, 33.5)
OTHER_REQUESTER = (36.5, 33.5)
OTHER_PROVIDERS = ((36.5, 32.5), (36.5, 34.5))


def _save_dedicated_row(
    tmp_path: Path,
    episode_id: str,
    item: str,
    origin: list[int],
    count: int,
    *,
    ack: bool = True,
    record_episode_id: str | None = None,
) -> tuple[SimpleNamespace, tuple[tuple[float, float], ...]]:
    """Write a schema-valid v2 dedicated-science record and return (bridge, crafting_positions)."""
    bridge = SimpleNamespace(script_output=tmp_path, episode_id=episode_id)
    plan, ports, feeds = science._row_layout(item, origin, 0, count, {"rail"})
    sources = {}
    for part, (point, direction) in feeds.items():
        sources[part] = [*science._after((*point, direction), -1), direction]
        plan["phases"].append({
            "name": "feed_" + part,
            "actions": [science._ghost("transport-belt", point, direction)],
        })
    packet = {"count": count, "plan": plan, "ack": science.plan_sha256(plan) if ack else None}
    row = {"origin": origin, "ports": ports, "sources": sources, "packets": [packet]}
    record = {
        "version": 2,
        "episode_id": record_episode_id or episode_id,
        "rows": {item: row},
    }
    science._save(bridge, record)
    positions = tuple(
        (action["position"]["x"], action["position"]["y"])
        for phase in plan["phases"]
        for action in phase["actions"]
        if action.get("recipe") == item
    )
    return bridge, positions


def _line(recipe: str, *positions: tuple[float, float]) -> live_base.LineState:
    return live_base.LineState(
        recipe=recipe,
        machine_count=len(positions),
        working_count=len(positions),
        output_position=None,
        machine_positions=tuple(positions),
    )


def _wire_mall_world(
    monkeypatch,
    recipe_positions: dict[str, tuple[tuple[float, float], ...]],
    *,
    batched: bool,
    stock: dict[str, int] | None = None,
    loans: list[MallBootstrapLoan] | None = None,
    extra_entities: dict[tuple[float, float], str] | None = None,
) -> SimpleNamespace:
    entities = {
        MALL_LEFT: "assembling-machine-1",
        MALL_RIGHT: "assembling-machine-1",
        MALL_REQUESTER: "requester-chest",
        MALL_PROVIDERS[0]: "passive-provider-chest",
        MALL_PROVIDERS[1]: "passive-provider-chest",
        OTHER_LEFT: "assembling-machine-1",
        OTHER_RIGHT: "assembling-machine-1",
        OTHER_REQUESTER: "requester-chest",
        OTHER_PROVIDERS[0]: "passive-provider-chest",
        OTHER_PROVIDERS[1]: "passive-provider-chest",
    }
    if extra_entities:
        entities.update(extra_entities)
    monkeypatch.setattr(
        live_base,
        "entity_at",
        lambda _c, _s, pos: {"name": entities[tuple(pos)]} if tuple(pos) in entities else None,
    )
    monkeypatch.setattr(live_base, "available_items", lambda *_a: dict(stock or {}))
    monkeypatch.setattr(ab, "active_bootstrap_loans", lambda *_a: list(loans or ()))
    if batched:
        monkeypatch.setattr(live_base, "find_line", live_base._DEFAULT_FIND_LINE)
        monkeypatch.setattr(live_base, "find_assembler_lines", lambda *_a: dict(recipe_positions))
    else:
        def fake_find_line(_c, _s, _f, recipe, machine, **_k):
            positions = recipe_positions.get(recipe)
            if not positions or machine != "assembling-machine-1":
                return None
            return _line(recipe, *positions)

        monkeypatch.setattr(live_base, "find_line", fake_find_line)
    return SimpleNamespace(command=lambda *_a: "")


@pytest.mark.parametrize("batched", [True, False])
def test_borrow_excludes_dedicated_positions_as_surviving_duplicates_for_sole_mall_ec(
    monkeypatch, tmp_path, batched,
):
    bridge, dedicated = _save_dedicated_row(tmp_path, "ep-w8", "electronic-circuit", [154, -35], 2)
    client = _wire_mall_world(
        monkeypatch,
        {"electronic-circuit": (MALL_LEFT, *dedicated)},
        batched=batched,
        stock={"electronic-circuit": 200},
    )
    observations: list[dict] = []
    chosen = ab._borrow_free_mall_cell(
        client, "nauvis", "player", "pipe", REF,
        allowed_original_recipes=ab._PIPE_PERMANENT_DONORS,
        allow_shared_provider=True,
        require_stocked_original=True,
        excluded_origins=set(),
        observations=observations,
        bridge=bridge,
    )
    assert chosen is None
    assert any(
        obs["recipe"] == "electronic-circuit"
        and obs["reason"] == "protected_anchor_or_ingredient_producer"
        for obs in observations
    )


@pytest.mark.parametrize("batched", [True, False])
def test_borrow_allows_real_duplicate_mall_ec_while_excluding_dedicated_machines(
    monkeypatch, tmp_path, batched,
):
    bridge, dedicated = _save_dedicated_row(tmp_path, "ep-w8", "electronic-circuit", [154, -35], 2)
    client = _wire_mall_world(
        monkeypatch,
        {"electronic-circuit": (MALL_LEFT, MALL_RIGHT, *dedicated)},
        batched=batched,
        stock={"electronic-circuit": 200},
    )
    chosen = ab._borrow_free_mall_cell(
        client, "nauvis", "player", "pipe", REF,
        allowed_original_recipes=ab._PIPE_PERMANENT_DONORS,
        allow_shared_provider=True,
        require_stocked_original=True,
        excluded_origins=set(),
        bridge=bridge,
    )
    assert chosen is not None
    assert chosen[0] == "electronic-circuit"
    assert chosen[1] in {MALL_LEFT, MALL_RIGHT}
    assert chosen[1] not in dedicated


@pytest.mark.parametrize("batched", [True, False])
def test_borrow_never_picks_dedicated_machine_even_on_mall_coordinates_or_when_stocked(
    monkeypatch, tmp_path, batched,
):
    bridge = SimpleNamespace(script_output=tmp_path, episode_id="ep-coords")
    monkeypatch.setattr(science, "dedicated_crafting_positions", lambda _b: frozenset({MALL_LEFT, MALL_RIGHT}))
    client = _wire_mall_world(
        monkeypatch,
        {"inserter": (MALL_LEFT, MALL_RIGHT)},
        batched=batched,
        stock={"inserter": 500},
    )
    observations: list[dict] = []
    chosen = ab._borrow_free_mall_cell(
        client, "nauvis", "player", "pipe", REF,
        allowed_original_recipes=frozenset({"inserter"}),
        allow_shared_provider=True,
        require_stocked_original=True,
        excluded_origins=set(),
        observations=observations,
        protected_lender_stock=100,
        bridge=bridge,
    )
    assert chosen is None
    assert observations == [{"recipe": "inserter", "reason": "dedicated_science_producer", "position": None}]


def test_borrow_preserves_stocked_finite_lender_for_real_mall_cell_but_never_resurrects_loaned_or_dedicated(
    monkeypatch, tmp_path,
):
    bridge, dedicated = _save_dedicated_row(tmp_path, "ep-seed", "electronic-circuit", [154, -35], 2)
    client = _wire_mall_world(
        monkeypatch,
        {"electronic-circuit": (MALL_LEFT, *dedicated)},
        batched=True,
        stock={"electronic-circuit": 400},
    )
    # Stocked finite lender exception still works for the real unloaned mall cell.
    chosen = ab._borrow_free_mall_cell(
        client, "nauvis", "player", "splitter", REF,
        allowed_original_recipes=frozenset({"electronic-circuit"}),
        allow_shared_provider=False,
        require_stocked_original=False,
        excluded_origins=set(),
        protected_lender_stock=100,
        bridge=bridge,
    )
    assert chosen is not None and chosen[1] == MALL_LEFT

    # When that sole real mall cell is actively loaned, neither the active loan nor
    # the dedicated machines may be resurrected even when stocked_lender is true.
    active_loan = MallBootstrapLoan(
        "electronic-circuit", "medium-electric-pole", 10, "left", MALL_REQUESTER, "electronic-circuit",
    )
    monkeypatch.setattr(ab, "active_bootstrap_loans", lambda *_a: [active_loan])
    assert ab._borrow_free_mall_cell(
        client, "nauvis", "player", "splitter", REF,
        allowed_original_recipes=frozenset({"electronic-circuit"}),
        allow_shared_provider=False,
        require_stocked_original=False,
        excluded_origins=set(),
        protected_lender_stock=100,
        bridge=bridge,
    ) is None


def test_borrow_counts_active_loan_and_dedicated_exclusions_together(monkeypatch, tmp_path):
    bridge, dedicated = _save_dedicated_row(tmp_path, "ep-loan", "electronic-circuit", [154, -35], 2)
    active_loan = MallBootstrapLoan(
        "electronic-circuit", "medium-electric-pole", 10, "right", MALL_REQUESTER, "electronic-circuit",
    )
    client = _wire_mall_world(
        monkeypatch,
        {"electronic-circuit": (MALL_LEFT, MALL_RIGHT, *dedicated)},
        batched=True,
        stock={"electronic-circuit": 200},
        loans=[active_loan],
    )
    # 2 real mall cells minus 1 active loan leaves only 1 standing cell; dedicated machines
    # cannot make it look like 3 standing cells.
    assert ab._borrow_free_mall_cell(
        client, "nauvis", "player", "pipe", REF,
        allowed_original_recipes=ab._PIPE_PERMANENT_DONORS,
        allow_shared_provider=True,
        require_stocked_original=True,
        excluded_origins=set(),
        bridge=bridge,
    ) is None


def test_borrow_spare_rank_prefers_real_duplicate_over_sole_mall_plus_dedicated(monkeypatch, tmp_path):
    bridge, dedicated = _save_dedicated_row(tmp_path, "ep-rank", "inserter", [154, -35], 2)
    client = _wire_mall_world(
        monkeypatch,
        {
            "inserter": (MALL_LEFT, *dedicated),
            "transport-belt": (OTHER_LEFT, OTHER_RIGHT),
        },
        batched=True,
        stock={"inserter": 500, "transport-belt": 100},
    )
    chosen = ab._borrow_free_mall_cell(
        client, "nauvis", "player", "pipe", REF,
        allowed_original_recipes=frozenset({"inserter", "transport-belt"}),
        allow_shared_provider=True,
        require_stocked_original=True,
        excluded_origins=set(),
        bridge=bridge,
    )
    assert chosen is not None and chosen[0] == "transport-belt"


def test_host_recipe_surplus_and_pipe_conversion_donors_exclude_dedicated_and_keep_baselines(
    monkeypatch, tmp_path,
):
    bridge, dedicated = _save_dedicated_row(tmp_path, "ep-preflight", "electronic-circuit", [154, -35], 2)
    lines = {
        "electronic-circuit": _line("electronic-circuit", MALL_LEFT, *dedicated),
        "transport-belt": _line("transport-belt", OTHER_LEFT, OTHER_RIGHT),
        "copper-cable": _line("copper-cable", MALL_RIGHT, *dedicated),
    }
    monkeypatch.setattr(live_base, "find_line", lambda _c, _s, _f, recipe, _m, **_k: lines.get(recipe))
    monkeypatch.setattr(ab, "_copper_cable_consumers_active", lambda *_a: True)
    client = SimpleNamespace(command=lambda *_a: "")

    assert ab._host_recipe_surplus(client, "nauvis", "player", "electronic-circuit", bridge=bridge) == (1, 1)
    assert ab._host_recipe_surplus(client, "nauvis", "player", "transport-belt", bridge=bridge) == (2, 1)
    assert ab._host_recipe_surplus(client, "nauvis", "player", "copper-cable", bridge=bridge) == (1, 2)

    with use_session_config(OperationSessionConfig(quota_aware_loan_borrow=True)):
        donors = ab._pipe_conversion_donors(client, "nauvis", "player", bridge=bridge)
    assert "electronic-circuit" not in donors
    assert "copper-cable" not in donors
    assert "transport-belt" in donors
    assert "inserter" in donors

    # Adding a second real mall EC cell restores donor eligibility.
    lines["electronic-circuit"] = _line("electronic-circuit", MALL_LEFT, MALL_RIGHT, *dedicated)
    with use_session_config(OperationSessionConfig(quota_aware_loan_borrow=True)):
        donors = ab._pipe_conversion_donors(client, "nauvis", "player", bridge=bridge)
    assert "electronic-circuit" in donors


def test_host_recipe_surplus_scoped_excludes_both_dedicated_and_active_loans(monkeypatch, tmp_path):
    bridge, dedicated = _save_dedicated_row(tmp_path, "ep-scoped", "electronic-circuit", [154, -35], 2)
    loan = MallBootstrapLoan(
        "electronic-circuit", "medium-electric-pole", 10, "right", MALL_REQUESTER, "electronic-circuit",
    )
    monkeypatch.setattr(
        live_base,
        "find_line",
        lambda *_a, **_k: _line("electronic-circuit", MALL_LEFT, MALL_RIGHT, *dedicated),
    )
    monkeypatch.setattr(ab, "active_bootstrap_loans", lambda *_a: [loan])
    client = SimpleNamespace(command=lambda *_a: "")

    with use_session_config(OperationSessionConfig(loan_input_recovery=True)):
        assert ab._host_recipe_surplus(client, "nauvis", "player", "electronic-circuit", bridge=bridge) == (1, 1)


def test_pipe_promotion_restores_sole_mall_ec_when_only_dedicated_science_machines_remain(
    monkeypatch, tmp_path,
):
    bridge, dedicated = _save_dedicated_row(tmp_path, "ep-promote", "electronic-circuit", [154, -35], 2)
    loan = MallBootstrapLoan(
        "electronic-circuit", "pipe", 100, "left", MALL_REQUESTER, "pipe",
        spare_target_count=100, proposed=False,
    )
    client = SimpleNamespace(command=lambda *_a: "")
    restored = []
    submitted = []

    monkeypatch.setattr(ab, "_loan_gate_retry_store", lambda *_a: None)
    monkeypatch.setattr(ab, "_bootstrap_loan_stock", lambda *_a: ({"pipe": 120}, {"pipe": 120}))
    monkeypatch.setattr(live_base, "transferable_items", lambda *_a: {"pipe": 120})
    monkeypatch.setattr(ab, "_pipe_is_temporary_batch", lambda *_a: False)
    monkeypatch.setattr(
        live_base,
        "find_line",
        lambda _c, _s, _f, recipe, _m, **_k: _line(recipe, *dedicated) if recipe == "electronic-circuit" else None,
    )
    monkeypatch.setattr(ab, "_restore_bootstrap_loan", lambda *_a, **k: restored.append(k["reason"]))
    monkeypatch.setattr(ab, "_submit", lambda *_a: submitted.append(_a[4]))

    result = ab._advance_bootstrap_loan(
        client, bridge, "nauvis", "player", loan, lambda _m: None,
        preempt_for=None, reference_point=REF, release_when_met=False,
    )
    assert "restored borrowed electronic-circuit" in result
    assert len(restored) == 1 and "(0/1)" in restored[0]
    assert submitted == []


def test_pipe_promotion_allows_real_duplicate_mall_ec_and_core_promotion_respects_dedicated(
    monkeypatch, tmp_path,
):
    bridge, dedicated = _save_dedicated_row(tmp_path, "ep-promote-ok", "electronic-circuit", [154, -35], 2)
    client = SimpleNamespace(command=lambda *_a: "")
    submitted = []
    restored = []

    monkeypatch.setattr(ab, "_loan_gate_retry_store", lambda *_a: None)
    monkeypatch.setattr(ab, "_bootstrap_loan_stock", lambda *_a: ({"pipe": 120}, {"pipe": 120}))
    monkeypatch.setattr(live_base, "transferable_items", lambda *_a: {"pipe": 120})
    monkeypatch.setattr(ab, "_pipe_is_temporary_batch", lambda *_a: False)
    monkeypatch.setattr(ab, "_prune_stale_loan_side_groups", lambda *_a: None)
    monkeypatch.setattr(
        live_base,
        "find_line",
        lambda _c, _s, _f, recipe, _m, **_k: (
            _line(recipe, MALL_LEFT, MALL_RIGHT, *dedicated) if recipe == "electronic-circuit" else None
        ),
    )
    monkeypatch.setattr(ab, "_submit", lambda *_a: submitted.append(_a[4]))
    monkeypatch.setattr(ab, "_restore_bootstrap_loan", lambda *_a, **k: restored.append(k["reason"]))

    pipe_loan = MallBootstrapLoan(
        "electronic-circuit", "pipe", 100, "left", MALL_REQUESTER, "electronic-circuit",
        spare_target_count=100, proposed=True,
    )
    result = ab._advance_bootstrap_loan(
        client, bridge, "nauvis", "player", pipe_loan, lambda _m: None,
        preempt_for=None, reference_point=REF, release_when_met=False,
    )
    assert "permanent pipe mall" in result
    assert submitted == ["promote_bootstrap_loan_pipe"]
    assert restored == []

    # Core-mall promotion: sole real mall EC + 2 dedicated EC must restore instead of promoting.
    submitted.clear()
    monkeypatch.setattr(ab, "_bootstrap_loan_stock", lambda *_a: ({"assembling-machine-2": 2}, {"assembling-machine-2": 2}))
    monkeypatch.setattr(live_base, "transferable_items", lambda *_a: {"assembling-machine-2": 2})
    monkeypatch.setattr(
        live_base,
        "find_line",
        lambda _c, _s, _f, recipe, _m, **_k: (
            _line(recipe, MALL_LEFT, *dedicated) if recipe == "electronic-circuit" else None
        ),
    )
    core_loan = MallBootstrapLoan(
        "electronic-circuit", "assembling-machine-2", 2, "left", MALL_REQUESTER, "electronic-circuit",
        spare_target_count=2, proposed=True,
    )
    core_result = ab._advance_bootstrap_loan(
        client, bridge, "nauvis", "player", core_loan, lambda _m: None,
        preempt_for=None, reference_point=REF, release_when_met=False,
    )
    assert "restored borrowed electronic-circuit" in core_result
    assert len(restored) == 1 and "(1/1)" in restored[0]
    assert submitted == []


def test_scope_boundaries_and_unacknowledged_record_preserve_non_dedicated_behavior(monkeypatch, tmp_path):
    bridge, positions = _save_dedicated_row(tmp_path, "ep-ack", "electronic-circuit", [154, -35], 2, ack=False)
    monkeypatch.setattr(
        live_base,
        "find_line",
        lambda *_a, **_k: _line("electronic-circuit", MALL_LEFT, *positions),
    )
    client = SimpleNamespace(command=lambda *_a: "")

    # Unacknowledged packets are not dedicated yet.
    assert ab._host_recipe_surplus(client, "nauvis", "player", "electronic-circuit", bridge=bridge) == (3, 1)

    # Acknowledge the packet: Nauvis/player excludes them, foreign surface/force or no bridge keeps them.
    acked_bridge, acked_positions = _save_dedicated_row(
        tmp_path, "ep-ack", "electronic-circuit", [154, -35], 2, ack=True,
    )
    assert acked_positions == positions
    assert ab._host_recipe_surplus(client, "nauvis", "player", "electronic-circuit", bridge=acked_bridge) == (1, 1)
    assert ab._host_recipe_surplus(client, "vulcanus", "player", "electronic-circuit", bridge=acked_bridge) == (3, 1)
    assert ab._host_recipe_surplus(client, "nauvis", "enemy", "electronic-circuit", bridge=acked_bridge) == (3, 1)
    assert ab._host_recipe_surplus(client, "nauvis", "player", "electronic-circuit", bridge=None) == (3, 1)
    assert ab._host_recipe_surplus(
        client, "nauvis", "player", "electronic-circuit",
        bridge=SimpleNamespace(script_output=None, episode_id=None),
    ) == (3, 1)


@pytest.mark.parametrize("failure_mode", ["foreign_episode", "corrupt_json"])
@pytest.mark.parametrize("batched", [True, False])
def test_unreadable_or_foreign_ownership_fails_closed_across_borrow_preflight_and_promotion(
    monkeypatch, tmp_path, failure_mode, batched,
):
    bridge, dedicated = _save_dedicated_row(
        tmp_path, "ep-bad", "electronic-circuit", [154, -35], 2,
        record_episode_id="other-episode" if failure_mode == "foreign_episode" else "ep-bad",
    )
    if failure_mode == "corrupt_json":
        science._path(bridge).write_text("{not-json")

    client = _wire_mall_world(
        monkeypatch,
        {"electronic-circuit": (MALL_LEFT, MALL_RIGHT, *dedicated)},
        batched=batched,
        stock={"electronic-circuit": 200},
    )

    with pytest.raises(ab.ProductionPrerequisiteDeferred) as borrow_exc:
        ab._borrow_free_mall_cell(
            client, "nauvis", "player", "pipe", REF,
            allowed_original_recipes=ab._PIPE_PERMANENT_DONORS,
            allow_shared_provider=True,
            require_stocked_original=True,
            excluded_origins=set(),
            bridge=bridge,
        )
    assert borrow_exc.value.code == "mall_gate_dedicated_ownership_unknown"

    monkeypatch.setattr(
        live_base,
        "find_line",
        lambda _c, _s, _f, recipe, _m, **_k: (
            _line(recipe, MALL_LEFT, *dedicated) if recipe == "electronic-circuit" else None
        ),
    )
    for scoped in (False, True):
        with use_session_config(OperationSessionConfig(loan_input_recovery=scoped)):
            with pytest.raises(ab.ProductionPrerequisiteDeferred) as surplus_exc:
                ab._host_recipe_surplus(client, "nauvis", "player", "electronic-circuit", bridge=bridge)
            assert surplus_exc.value.code == "mall_gate_dedicated_ownership_unknown"

    with use_session_config(OperationSessionConfig(quota_aware_loan_borrow=True)):
        with pytest.raises(ab.ProductionPrerequisiteDeferred) as preflight_exc:
            ab._pipe_conversion_donors(client, "nauvis", "player", bridge=bridge)
        assert preflight_exc.value.code == "mall_gate_dedicated_ownership_unknown"

    loan = MallBootstrapLoan(
        "electronic-circuit", "pipe", 100, "left", MALL_REQUESTER, "pipe",
        spare_target_count=100, proposed=False,
    )
    monkeypatch.setattr(ab, "_loan_gate_retry_store", lambda *_a: None)
    monkeypatch.setattr(ab, "_bootstrap_loan_stock", lambda *_a: ({"pipe": 120}, {"pipe": 120}))
    monkeypatch.setattr(live_base, "transferable_items", lambda *_a: {"pipe": 120})
    monkeypatch.setattr(ab, "_pipe_is_temporary_batch", lambda *_a: False)
    monkeypatch.setattr(ab, "_restore_bootstrap_loan", lambda *_a, **_k: pytest.fail("must not mutate on unknown ownership"))
    monkeypatch.setattr(ab, "_submit", lambda *_a, **_k: pytest.fail("must not submit on unknown ownership"))
    with pytest.raises(ab.ProductionPrerequisiteDeferred) as promo_exc:
        ab._advance_bootstrap_loan(
            client, bridge, "nauvis", "player", loan, lambda _m: None,
            preempt_for=None, reference_point=REF, release_when_met=False,
        )
    assert promo_exc.value.code == "mall_gate_dedicated_ownership_unknown"


def test_start_bootstrap_loan_threads_bridge_and_blocks_w8_pipe_conversion(monkeypatch, tmp_path):
    bridge, dedicated = _save_dedicated_row(tmp_path, "ep-w8-e2e", "electronic-circuit", [154, -35], 2)
    client = _wire_mall_world(
        monkeypatch,
        {"electronic-circuit": (MALL_LEFT, *dedicated)},
        batched=True,
        stock={"electronic-circuit": 200},
    )
    monkeypatch.setattr(ab, "_uncommissioned_paired_mall_origins", lambda: frozenset())
    assert ab._start_bootstrap_loan(
        client, bridge, "nauvis", "player", "pipe", 100, REF, lambda _m: None,
        spare_target_count=100,
        allowed_original_recipes=ab._PIPE_PERMANENT_DONORS,
        allow_shared_provider=True,
        require_stocked_original=True,
    ) is None


def test_finite_preview_preserves_last_mall_producer(monkeypatch, tmp_path):
    from orchestrator import finite_mall

    bridge, dedicated = _save_dedicated_row(tmp_path, "ep-preview", "electronic-circuit", [154, -35], 1)
    client = _wire_mall_world(
        monkeypatch, {"electronic-circuit": (MALL_LEFT, *dedicated)},
        batched=True, stock={"electronic-circuit": 200},
    )
    session = SimpleNamespace(client=client, bridge=bridge, reference_point=REF,
                              invocations=SimpleNamespace(require_clear=lambda: None))
    monkeypatch.setattr(finite_mall, "pending_cells", lambda *a, **kw: [])
    monkeypatch.setattr(ab, "_independent_mall_ready", lambda *a: False)
    monkeypatch.setattr(ab, "_bootstrap_mall_slot_limit", lambda *a: 12)
    monkeypatch.setattr(ab, "mall_slot_count", lambda *a: 1)
    monkeypatch.setattr(ab, "_unfunded_ladder_ingredient", lambda *a: None)
    monkeypatch.setattr(ab, "_transferable_or_available_stock", lambda *a: {})
    facts = finite_mall.observe(session, "pipe", 4)
    assert facts["known"] and not facts["eligible"] and facts["reason"] == "no_legal_half"
    assert any(c["reason"] == "protected_anchor_or_ingredient_producer" for c in facts["candidates"])


def test_compact_retry_ignores_new_science_machines_and_checks_real_lenders(monkeypatch, tmp_path):
    bridge, dedicated = _save_dedicated_row(tmp_path, "ep-retry", "electronic-circuit", [154, -35], 1)
    client = _wire_mall_world(monkeypatch, {"electronic-circuit": dedicated}, batched=False)
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", object())
    monkeypatch.setattr(ab, "_active_compact_claims", lambda *_: [])
    monkeypatch.setattr(ab, "_production_started", lambda *_: False)
    monkeypatch.setattr(ab, "mall_machine", lambda *_: "assembling-machine-1")
    monkeypatch.setattr(ab, "_quad_bootstrap_mall_enabled", lambda *_: False)
    monkeypatch.setattr(ab, "_compact_allocation_options", lambda *_: {})
    monkeypatch.setattr(ab, "_fresh_compact_allocation", lambda *a, **kw: (None, {}))
    observed = []
    monkeypatch.setattr(ab, "_compact_seed_loan", lambda c, b, *a, observe: observed.append((b, observe)))
    facts = dict(item="electronic-circuit", demand_slot=False, storage_limit=5,
                 existing_positions=[], finite_stock_target=10)
    assert not ab.compact_mall_retry_available(client, "nauvis", "player", REF, facts, bridge=bridge)
    assert observed == [(bridge, True)]


def test_missing_survey_cannot_certify_spare_capacity_beside_science(monkeypatch, tmp_path):
    bridge, _ = _save_dedicated_row(tmp_path, "ep-missing", "electronic-circuit", [154, -35], 1)
    surveys = []

    def unavailable(*args, **kwargs):
        surveys.append(kwargs)
        raise OSError("line survey unavailable")

    monkeypatch.setattr(live_base, "find_line", unavailable)
    client = SimpleNamespace(command=None)
    assert ab._host_recipe_surplus(client, "nauvis", "player", "electronic-circuit", bridge=bridge) == (0, 1)
    assert surveys == [{"include_ghosts": False}]
