# Path: tests/support/line_plan.py | Purpose: Drive autonomous_builder._plan_line against a scripted line survey so promotion decisions are tested by outcome instead of source text.

from __future__ import annotations

from types import SimpleNamespace

from orchestrator import autonomous_builder as builder


def plan_line(
    monkeypatch, item: str = "transport-belt", *, machines: int = 1,
    working: int | None = None, available: int = 0, demand: float = 0.0,
    stock_target: int = 200, storage_limit: int | None = None,
    allow_promotion: bool = True,
) -> tuple[object, list[str]]:
    """Plan `item` over one existing scripted line; return (plan, messages).

    The scripted line is saturated by default (every machine working), the
    independent mall is not yet ready, and no startup cap applies, so only
    the backlog/demand promotion rule decides.
    """
    line = SimpleNamespace(
        machine_count=machines,
        working_count=machines if working is None else working,
        output_position=None,
    )
    monkeypatch.setattr(builder, "_production_started", lambda *_a: False)
    monkeypatch.setattr(builder.live_base, "available_items", lambda *_a: {item: available})
    monkeypatch.setattr(builder, "_startup_mall_item_cap", lambda *_a: None)
    monkeypatch.setattr(builder.live_base, "logistic_request_total", lambda *_a: 0)
    monkeypatch.setattr(builder.live_base, "find_line", lambda *_a: line)
    monkeypatch.setattr(builder, "_independent_mall_ready", lambda *_a: False)
    monkeypatch.setattr(builder, "_mall_request_multiplier", lambda *_a, **_k: None)
    monkeypatch.setattr(builder, "_is_pre_core_temporary_mall_item", lambda *_a: False)
    monkeypatch.setattr(builder, "live_intermediate_demand", lambda *_a: demand)
    messages: list[str] = []
    plan = builder._plan_line(
        object(), "nauvis", "player", item, messages.append,
        upgrade_bootstrap=False, stock_target=stock_target, minimum_machines=1,
        allow_promotion=allow_promotion, storage_limit=storage_limit,
    )
    return plan, messages
