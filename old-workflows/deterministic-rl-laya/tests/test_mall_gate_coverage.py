# Path: tests/test_mall_gate_coverage.py | Purpose: Protect gated mall assemblers at the edge of logistic service.
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as builder, construction_coverage, live_base, mall_builder as mall
from orchestrator import mall_construction


@pytest.mark.parametrize("side", ["left", "right"])
def test_covered_chests_do_not_commission_uncovered_gated_mall(monkeypatch, side):
    # The right side matches the placement in the C0 queue 99605 pilot.
    allocation = ((54, 44), side)
    machine, = mall.compact_cell_machine_positions(allocation)
    submissions, repairs = [], []
    monkeypatch.setattr(mall, "_choose_slot", lambda *a, **kw: allocation)
    monkeypatch.setattr(mall, "_record_owned_overflow_cell", lambda *a: None)
    monkeypatch.setattr(mall, "assert_mall_cell_footprint_free", lambda *a: None)
    monkeypatch.setattr(mall, "_mall_footprints_clear", lambda *a: True)
    monkeypatch.setattr(mall, "_submit", lambda *a, **kw: submissions.append(a[3]))
    monkeypatch.setattr(mall_construction, "managed_paired_claim", lambda *a: None)
    monkeypatch.setattr(construction_coverage, "ensure_logistic_coverage",
                        lambda *a, **kw: repairs.append((a[4], kw["reserved_tiles"])))
    monkeypatch.setattr(live_base, "logistic_networks_covering",
                        lambda *a: tuple(None if p == machine else "2" for p in a[3]))
    stage = {}
    with pytest.raises(builder.ProductionPrerequisiteDeferred) as caught:
        mall.build_compact_mall_stage(None, None, "nauvis", "player", "inserter", {}, (3, -1),
                                      lambda *a, **kw: stage.update(kw), lambda _: None, stock_gate_target=14)
    assert caught.value.code == "mall_gate_coverage_wait"
    assert len(submissions) == 1 and stage["reserved_tiles"]
    assert repairs == [([machine], stage["reserved_tiles"])]
    assert (58.5, 45.5) in stage["logistic_chest_positions"]
    assert (58.5, 44.5 if side == "left" else 46.5) in stage["logistic_chest_positions"]


def test_uncovered_pair_defers_atomically_then_rechecks_before_configuration(monkeypatch):
    positions = [(1.5, 2.5), (7.5, 2.5)]
    guards = {p: {"unit_number": n} for n, p in enumerate(positions, 10)}
    submissions, repairs = [], []
    readings = iter([("2", None), ("2", "2")])
    monkeypatch.setattr(live_base, "logistic_networks_covering", lambda *a: next(readings))
    monkeypatch.setattr(mall, "_submit", lambda *a, **kw: submissions.append(a[3]))
    monkeypatch.setattr(construction_coverage, "ensure_logistic_coverage",
                        lambda *a, **kw: repairs.append(a[4]))
    def configure():
        mall._configure_built_mall_recipes(None, None, "nauvis", "player", "inserter",
                                           "assembling-machine-1", positions, 38, lambda _: None,
                                           preconditions=guards)
    with pytest.raises(builder.ProductionPrerequisiteDeferred) as caught:
        configure()
    assert caught.value.details["positions"] == positions[1:]
    assert not submissions and not repairs  # Configuration-only action has no infrastructure budget.
    configure()
    actions = submissions[0]["phases"][0]["actions"]
    assert [a["configuration_preconditions"] for a in actions] == list(guards.values())
    assert all(a["logistic_condition"]["constant"] == 38 for a in actions)


def test_unknown_coverage_does_not_build_and_ungated_cells_do_not_probe(monkeypatch):
    submissions = []
    def unreadable(*a):
        raise live_base.TelemetryError("missing")
    monkeypatch.setattr(live_base, "logistic_networks_covering", unreadable)
    monkeypatch.setattr(mall, "_submit", lambda *a, **kw: submissions.append(a[3]))
    monkeypatch.setattr(construction_coverage, "ensure_logistic_coverage",
                        lambda *a, **kw: pytest.fail("unverified gap"))
    def configure(target):
        mall._configure_built_mall_recipes(None, None, "nauvis", "player", "iron-gear-wheel",
                                           "assembling-machine-1", [(2.5, 3.5)], target, lambda _: None,
                                           repair_reserved_tiles=set())
    with pytest.raises(builder.ProductionPrerequisiteDeferred) as caught:
        configure(5)
    assert caught.value.code == "mall_gate_coverage_unknown" and not submissions
    configure(None)
    assert "logistic_condition" not in submissions[0]["phases"][0]["actions"][0]


def test_resume_repairs_only_after_rechecking_missing_coverage(monkeypatch):
    intent = {"reason": "gate_coverage_missing", "position": [61.5, 45.5]}
    monkeypatch.setattr(mall_construction, "observe", lambda *a, **kw: [intent])
    assert not mall_construction.options({"owned_mall_resume_guarded": True, "pending_mall_cells": [intent]})
    repaired = []
    monkeypatch.setattr(live_base, "logistic_networks_covering", lambda *a: (None,))
    monkeypatch.setattr(construction_coverage, "ensure_logistic_coverage",
                        lambda *a, **kw: repaired.extend(a[4]))
    with pytest.raises(builder.ProductionPrerequisiteDeferred) as caught:
        mall_construction.resume_for_item(None, SimpleNamespace(operation_invocations=object()),
                                          "nauvis", "player", "inserter", (3, -1), lambda _: None)
    assert caught.value.code == "mall_gate_coverage_wait" and repaired == [(61.5, 45.5)]
