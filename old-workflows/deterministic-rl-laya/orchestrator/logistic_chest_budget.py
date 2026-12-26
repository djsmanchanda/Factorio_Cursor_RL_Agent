# Path: orchestrator/logistic_chest_budget.py
# Purpose: Derive the finite kit logistic-chest reserve required by startup dependencies.

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass

#: The starter kit grants a finite number of these and the rebuilt base cannot
#: make more until the advanced-circuit ladder runs.  A cell whose startup bill
#: consumes one must not take the last unit from a dependency that needs it to
#: establish production.
FINITE_LOGISTIC_CHESTS = ("passive-provider-chest", "requester-chest")


@dataclass(frozen=True)
class DependencyChestBudget:
    """Prospective finite-chest hold for required startup dependency cells."""

    targets: Mapping[str, int]
    claimants: tuple[str, ...]


def plan_dependency_chest_budget(
    pending_items: Iterable[str], *,
    bill_for: Callable[[str], Mapping[str, int]],
    project_id_for: Callable[[str], str],
) -> DependencyChestBudget:
    """Reserve the finite chests the not-yet-established dependencies need.

    ``bill_for`` returns each pending dependency's prospective cell bill (the
    same recipe-derived bill its own reservation will use), so nothing here is
    hardcoded per item or coordinate.  Distinct standing cells each consume their own
    chest, so their complete bills sum; repeated aliases for one claimant merge
    by maximum; a dependency whose bill needs no finite chest is not a
    claimant and adds no hold.
    """
    by_claimant: dict[str, dict[str, int]] = {}
    for item in pending_items:
        try:
            bill = bill_for(str(item))
        except (KeyError, TypeError, ValueError):
            continue
        chests = {
            str(name): int(count)
            for name, count in bill.items()
            if name in FINITE_LOGISTIC_CHESTS and int(count) > 0
        }
        if not chests:
            continue
        owner = str(project_id_for(str(item)))
        current = by_claimant.setdefault(owner, {})
        for name, count in chests.items():
            current[name] = max(current.get(name, 0), count)
    totals: Counter[str] = Counter()
    for bill in by_claimant.values():
        totals.update(bill)
    return DependencyChestBudget(targets=dict(sorted(totals.items())), claimants=tuple(by_claimant))


def provider_pressure(economics):
    """Estimate the uncovered provider bill without claiming any kit stock.

    The estimate prices one compact cell per missing dependency. Prefer a
    recorded outstanding bill over an estimate, including a fully paid one.
    A temporary loan is not a request to construct a cell.
    """
    from orchestrator.autonomous_builder import _CORE_MALL_RECIPE_ITEMS, _CORE_MALL_TEMPORARY_PREREQUISITES
    from orchestrator.mall_builder import compact_mall_project_bill

    compact_dependencies = _CORE_MALL_RECIPE_ITEMS | _CORE_MALL_TEMPORARY_PREREQUISITES | {"long-handed-inserter"}

    chest = "passive-provider-chest"
    free = (economics.get("stock") or {}).get("unreserved")
    cells, loans, projects = (economics.get(k) for k in ("cells", "loans", "projects"))
    if ((economics.get("slots") or {}).get("scope") != "bootstrap"
            or any(v is None for v in (free, cells, loans, projects))):
        return None
    available = free.get(chest, 0)
    if type(available) is not int or available < 0:
        return None
    standing = {c["recipe"] for c in cells if c.get("standing") and not c.get("loaned")}
    borrowed = {item for loan in loans for item in (loan.get("making"), loan.get("current_recipe"),
                                                     loan.get("lender"), loan.get("step_recipe"))}
    pending = set(compact_dependencies) - standing - borrowed
    recorded = {}
    for owner, project in projects.items():
        item = project.get("target_item")
        if (project.get("active") and item in pending and project.get("required", {}).get(chest, 0) > 0):
            recorded[owner] = project["missing"].get(chest, 0)
    projected = pending - {projects[owner]["target_item"] for owner in recorded}
    estimate = plan_dependency_chest_budget(
        sorted(projected), bill_for=compact_mall_project_bill, project_id_for=str,
    )
    return dict(free=available, recorded=recorded, projected=estimate.targets.get(chest, 0),
                standing=standing, borrowed=borrowed)
