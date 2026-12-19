# Path: tests/test_belt_only_managed_source.py | Purpose: A finite order whose only producer is its belt-only dedicated row never returns a cached proximity provider (W12 iron-stick stalls, 2026-12-19).
from __future__ import annotations

from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab
from orchestrator import dedicated_science, mall_construction

pytestmark = pytest.mark.deterministic

ITEM = "iron-stick"
ROW = (("assembling-machine-2", (-20.5, -65.5)),)
DEDICATED = frozenset(pos for _, pos in ROW)
# W12 readback: the cache named an unrelated passive chest holding 4800 iron-plate.
UNRELATED_CHEST = (-21.5, -24.5)


class ReachedMallPath(Exception):
    """The order left the cached-source shortcut for the normal mall loan/build path."""


@pytest.fixture
def order(monkeypatch):
    calls = {"completed": [], "surveys": [], "emitted": []}
    belts = {"value": frozenset(ROW)}
    survey = {"result": None}

    def find_line(_client, _surface, _force, recipe, _machine, **kwargs):
        calls["surveys"].append((recipe, kwargs.get("exclude_positions")))
        if isinstance(survey["result"], Exception):
            raise survey["result"]
        return survey["result"]

    def mall_path(*_a, **_k):
        raise ReachedMallPath

    monkeypatch.setattr(mall_construction, "resume_managed_paired_mall", lambda *_a, **_k: None)
    monkeypatch.setattr(mall_construction, "resume_for_item", lambda *_a, **_k: None)
    monkeypatch.setattr(ab, "_refresh_owned_standing_gates", lambda *_a, **_k: None)
    monkeypatch.setattr(ab, "_complete_material_producer", lambda item, **_k: calls["completed"].append(item))
    monkeypatch.setattr(ab, "_ensure_chemical_ladder_predecessor", mall_path)
    monkeypatch.setattr(ab.live_base, "find_line", find_line)
    monkeypatch.setattr(dedicated_science, "belt_only_machines",
                        lambda _session, item: belts["value"] if item == ITEM else frozenset())
    monkeypatch.setitem(ab.MANAGED_INTERMEDIATE_SOURCES, ITEM, UNRELATED_CHEST)

    def run(item=ITEM, **kwargs):
        return ab.ensure_produced(
            SimpleNamespace(command=lambda *_a, **_k: ""), SimpleNamespace(episode_id="ep", script_output="out"), "nauvis", "player", item, (0.0, 0.0),
            calls["emitted"].append, upgrade_bootstrap=False, stock_target=10, own_loan_only=True,
            allow_promotion=False, **kwargs,
        )

    return SimpleNamespace(run=run, calls=calls, belts=belts, survey=survey)


def test_belt_only_row_cache_reaches_mall_path(order):
    with pytest.raises(ReachedMallPath):
        order.run(dedicated_positions=DEDICATED)

    assert ITEM not in ab.MANAGED_INTERMEDIATE_SOURCES
    assert order.calls["completed"] == []
    assert order.calls["surveys"] == [(ITEM, DEDICATED)]
    assert any("MANAGED SOURCE CLEARED" in line for line in order.calls["emitted"])


@pytest.mark.parametrize("case", ["separate_producer", "provider_row", "legacy_request"])
def test_backed_or_unconfirmed_cache_is_kept(order, case):
    kwargs = {"dedicated_positions": DEDICATED}
    if case == "separate_producer":
        order.survey["result"] = SimpleNamespace(machine_positions=((5.5, 5.5),))  # e.g. a mall cell or loan
    elif case == "provider_row":
        order.belts["value"] = frozenset()  # a row with a provider outlet may back the cache
    else:
        kwargs = {}

    assert order.run(**kwargs) == UNRELATED_CHEST
    assert ab.MANAGED_INTERMEDIATE_SOURCES[ITEM] == UNRELATED_CHEST
    assert order.calls["completed"] == [ITEM]
    assert len(order.calls["surveys"]) == (1 if case == "separate_producer" else 0)


def test_unreadable_survey_defers_without_cached_answer(order):
    order.survey["result"] = OSError("rcon dropped")

    with pytest.raises(ab.ProductionPrerequisiteDeferred) as deferred:
        order.run(dedicated_positions=DEDICATED)

    assert deferred.value.code == "managed_source_ownership_unknown"
    assert ab.MANAGED_INTERMEDIATE_SOURCES[ITEM] == UNRELATED_CHEST
    assert order.calls["completed"] == []


def test_non_assembly_cache_is_untouched(order, monkeypatch):
    item = "test-furnace-plate"
    monkeypatch.setitem(ab.LINE_RECIPES, item, {"machine": "stone-furnace", "ingredients": ["iron-ore"],
                                                "amounts": [1], "product_amount": 1, "craft_time": 3.2})
    monkeypatch.setitem(ab.MANAGED_INTERMEDIATE_SOURCES, item, UNRELATED_CHEST)
    monkeypatch.setattr(dedicated_science, "belt_only_machines", lambda *_a: frozenset(ROW))  # row confirmed

    assert order.run(item, dedicated_positions=DEDICATED) == UNRELATED_CHEST
    assert order.calls["completed"] == [item]
    assert order.calls["surveys"] == []


@pytest.mark.parametrize("stock", [0, 54])
@pytest.mark.parametrize("cached", [False, True])
def test_recursive_mall_order_cannot_cache_a_science_belt(order, monkeypatch, stock, cached):
    if not cached:
        ab.MANAGED_INTERMEDIATE_SOURCES.pop(ITEM)
    monkeypatch.setattr(ab, "_transferable_or_available_stock", lambda *_: {ITEM: stock})
    monkeypatch.setattr(ab, "_power_generation_capability_started", lambda *_: True)
    monkeypatch.setattr(ab, "_metal_starter_transition_complete", lambda *_: True)
    # Simulate the proximity fallback if the recursive order sees the belt assembler.
    requests = []

    def request(*args, **options):
        requests.append(options)
        if options.get("dedicated_positions") != DEDICATED:
            return UNRELATED_CHEST
        return None

    monkeypatch.setattr(ab, "ensure_produced", request)
    plan = SimpleNamespace(spec={"ingredients": [ITEM], "amounts": [4]}, promote_to_line=False,
                           production_target=2, promoted_count=1)
    sources = ab._ingredient_sources(
        SimpleNamespace(command=lambda *_: ""), SimpleNamespace(episode_id="ep", script_output="out"),
        "nauvis", "player", "medium-electric-pole", (0.0, 0.0), order.calls["emitted"].append, plan,
        upgrade_bootstrap=False,
    )
    assert sources is None and ITEM not in ab.MANAGED_INTERMEDIATE_SOURCES
    assert len(requests) == 1 and requests[0]["allow_promotion"] is False
    assert all(excluded == DEDICATED for _, excluded in order.calls["surveys"])
    assert len(order.calls["surveys"]) == int(cached) + int(bool(stock))


def test_ownership_read_error_does_not_clear_or_serve_the_cache(order, monkeypatch):
    def unreadable(*args):
        raise ValueError("unreadable row")

    monkeypatch.setattr(dedicated_science, "belt_only_machines", unreadable)
    with pytest.raises(ab.ProductionPrerequisiteDeferred) as deferred:
        order.run(dedicated_positions=DEDICATED)
    assert deferred.value.code == "managed_source_ownership_unknown"
    assert ab.MANAGED_INTERMEDIATE_SOURCES[ITEM] == UNRELATED_CHEST
    assert not order.calls["completed"]
