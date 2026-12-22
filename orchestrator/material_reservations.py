# Path: orchestrator/material_reservations.py
# Purpose: Persist and allocate exact construction stock to named deterministic projects.

from __future__ import annotations

import copy
import json
import math
import os
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Collection, Iterator, Mapping, Sequence

from planners.recipe_data import LINE_RECIPES

_ACTIVE_STATES = frozenset({"planned", "supply_wait", "ready"})
_VALID_STATES = _ACTIVE_STATES | {"constructing", "completed", "failed"}
_CHEST = "passive-provider-chest"


class MaterialReservationError(RuntimeError):
    """Persisted project identity or material accounting is contradictory."""


def _counts(values: Mapping[str, object], label: str) -> dict[str, int]:
    try:
        result = {str(item): int(count) for item, count in values.items()}
    except (AttributeError, TypeError, ValueError) as error:
        raise MaterialReservationError(f"{label} must be an item-count mapping") from error
    if any(not item or count <= 0 for item, count in result.items()):
        raise MaterialReservationError(f"{label} counts must be positive")
    return dict(sorted(result.items()))


def _names(values: Collection[str], label: str) -> tuple[str, ...]:
    if isinstance(values, str) or any(not isinstance(value, str) or not value for value in values):
        raise MaterialReservationError(f"{label} must be non-empty item names")
    return tuple(dict.fromkeys(values))


def _session_lever(name: str) -> bool:
    """A default-off ``OperationSessionConfig`` lever; the builder owns the module fallbacks."""
    from orchestrator import autonomous_builder  # lazy: the builder imports this module

    return autonomous_builder._session_lever(name)


def plan_recipe_products(plan: Mapping[str, object]) -> tuple[str, ...]:
    """What the recipes a construction plan sets on its machines produce (fluid recipes by product)."""
    from planners.fluid_layouts import FLUID_RECIPES  # lazy: only the dependency lever asks

    products: set[str] = set()
    for phase in plan.get("phases", []):  # type: ignore[union-attr]
        for action in phase.get("actions", []):
            recipe = action.get("recipe")
            if action.get("action_type") not in {"place_entity", "place_ghost"} or not recipe:
                continue
            spec = FLUID_RECIPES.get(str(recipe))
            products.update((*spec["item_products"], *spec["fluid_products"]) if spec else (str(recipe),))
    return tuple(sorted(products))


def plan_material_bill(plan: Mapping[str, object]) -> dict[str, int]:
    """Count every entity/tile placement needed by a self-contained project."""
    bill: Counter[str] = Counter()
    for phase in plan.get("phases", []):  # type: ignore[union-attr]
        for action in phase.get("actions", []):
            action_type = action.get("action_type")
            if action_type in {"place_entity", "place_ghost"}:
                bill[str(action["entity"])] += 1
            elif action_type == "place_tile_ghost":
                bill[str(action["tile"])] += 1
    return dict(sorted(bill.items()))


@dataclass(frozen=True)
class CompactCellClaim:
    allocation: tuple[tuple[float, float], str]
    demand_slot: bool = False
    dispatch_started: bool = False

    def __post_init__(self) -> None:
        position, group = self.allocation
        if (len(position) != 2 or not all(type(value) in (int, float) and math.isfinite(value) for value in position)
                or group not in {"top", "bottom", "left", "right", "north", "south"}
                or type(self.demand_slot) is not bool or type(self.dispatch_started) is not bool):
            raise MaterialReservationError("Invalid compact mall cell claim")

    @property
    def quad(self) -> bool:
        return self.allocation[1] in {"top", "bottom"}

    @property
    def packed_quad(self) -> bool:
        return self.allocation[1] in {"north", "south"}

    def to_dict(self) -> dict:
        position, group = self.allocation
        return {"position": list(position), "group": group, "demand_slot": self.demand_slot,
                "dispatch_started": self.dispatch_started}

    @classmethod
    def from_dict(cls, payload: Mapping[str, object]) -> CompactCellClaim:
        return cls((tuple(payload["position"]), payload["group"]),
                   payload["demand_slot"], payload["dispatch_started"])


@dataclass(frozen=True)
class MaterialProject:
    project_id: str
    target_item: str | None
    state: str
    required: Mapping[str, int]
    reserved: Mapping[str, int]
    source_producers: Mapping[str, str | None]
    expected_rates: Mapping[str, float | None]
    eta_seconds: Mapping[str, float | None]
    priority: int
    sequence: int
    hold_until_producing: bool = False
    revision: int = 1
    compact_cell: CompactCellClaim | None = None
    # Opt-in metadata, empty by default and serialized only when set, so default ledgers stay
    # byte-stable.  ``first_craft`` is the ingredient reserve a placed mall cell keeps holding
    # (release_placed_mall_bill); ``released_hardware`` is the verified-installed construction
    # hardware already dropped from ``required``.  ``produces``/``depends_on`` are explicit
    # output/upstream items for dependency ordering (dependency_depth_reservations).
    first_craft: Mapping[str, int] = field(default_factory=dict)
    released_hardware: Mapping[str, int] = field(default_factory=dict)
    produces: tuple[str, ...] = ()
    depends_on: tuple[str, ...] = ()

    @property
    def full_bill(self) -> dict[str, int]:
        """The declared bill: what is still held plus the hardware released after placement."""
        bill = Counter(self.required)
        bill.update(self.released_hardware)
        return dict(sorted(bill.items()))

    def __post_init__(self) -> None:
        if not self.project_id:
            raise MaterialReservationError("Material project ID must be non-empty")
        if self.target_item is not None and not self.target_item:
            raise MaterialReservationError("Material target item must be non-empty")
        if self.state not in _VALID_STATES:
            raise MaterialReservationError(f"Unknown material project state {self.state!r}")
        if self.priority < 0 or self.sequence < 1 or self.revision < 1:
            raise MaterialReservationError("Material project ordering must be positive")
        required = _counts(self.required, "required")
        if not required:
            raise MaterialReservationError("Material project requires at least one item")
        reserved = {
            str(item): int(count) for item, count in self.reserved.items()
        }
        if any(
            item not in required or count < 0 or count > required[item]
            for item, count in reserved.items()
        ):
            raise MaterialReservationError("Material reservation exceeds its project bill")
        if set(self.source_producers) - set(required):
            raise MaterialReservationError("Material source exists outside the project bill")
        if set(self.expected_rates) - set(required) or set(self.eta_seconds) - set(required):
            raise MaterialReservationError("Material rate/ETA exists outside the project bill")
        for value in self.expected_rates.values():
            if value is not None and value < 0:
                raise MaterialReservationError("Expected material rate cannot be negative")
        for value in self.eta_seconds.values():
            if value is not None and value < 0:
                raise MaterialReservationError("Material ETA cannot be negative")
        _counts(self.first_craft, "first craft")
        _counts(self.released_hardware, "released hardware")
        _names(self.produces, "produces")
        _names(self.depends_on, "depends_on")

    def to_dict(self) -> dict:
        return {
            "project_id": self.project_id,
            "target_item": self.target_item,
            "state": self.state,
            "required": dict(sorted(self.required.items())),
            "reserved": dict(sorted(self.reserved.items())),
            "source_producers": dict(sorted(self.source_producers.items())),
            "expected_rates": dict(sorted(self.expected_rates.items())),
            "eta_seconds": dict(sorted(self.eta_seconds.items())),
            "priority": self.priority,
            "sequence": self.sequence,
            "hold_until_producing": self.hold_until_producing,
            "revision": self.revision,
            **({"compact_cell": self.compact_cell.to_dict()} if self.compact_cell is not None else {}),
            **({"first_craft": dict(sorted(self.first_craft.items()))} if self.first_craft else {}),
            **({"released_hardware": dict(sorted(self.released_hardware.items()))}
               if self.released_hardware else {}),
            **({"produces": list(self.produces)} if self.produces else {}),
            **({"depends_on": list(self.depends_on)} if self.depends_on else {}),
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, object]) -> MaterialProject:
        try:
            return cls(
                project_id=str(payload["project_id"]),
                target_item=(
                    str(payload["target_item"])
                    if payload.get("target_item") is not None else None
                ),
                state=str(payload["state"]),
                required=_counts(payload["required"], "required"),  # type: ignore[arg-type]
                reserved={
                    str(item): int(count)
                    for item, count in payload["reserved"].items()  # type: ignore[union-attr]
                },
                source_producers={
                    str(item): (str(value) if value is not None else None)
                    for item, value in payload["source_producers"].items()  # type: ignore[union-attr]
                },
                expected_rates={
                    str(item): (float(value) if value is not None else None)
                    for item, value in payload["expected_rates"].items()  # type: ignore[union-attr]
                },
                eta_seconds={
                    str(item): (float(value) if value is not None else None)
                    for item, value in payload["eta_seconds"].items()  # type: ignore[union-attr]
                },
                priority=int(payload["priority"]),
                sequence=int(payload["sequence"]),
                hold_until_producing=bool(payload.get("hold_until_producing", False)),
                revision=int(payload["revision"]),
                compact_cell=CompactCellClaim.from_dict(payload["compact_cell"]) if "compact_cell" in payload else None,
                first_craft=_counts(payload.get("first_craft", {}), "first craft"),  # type: ignore[arg-type]
                released_hardware=_counts(
                    payload.get("released_hardware", {}), "released hardware",  # type: ignore[arg-type]
                ),
                produces=_names(payload.get("produces", ()), "produces"),  # type: ignore[arg-type]
                depends_on=_names(payload.get("depends_on", ()), "depends_on"),  # type: ignore[arg-type]
            )
        except MaterialReservationError:
            raise
        except (AttributeError, KeyError, TypeError, ValueError) as error:
            raise MaterialReservationError("Malformed material project") from error


def _recipe_inputs(item: str) -> tuple[str, ...]:
    spec = LINE_RECIPES.get(item) or {}
    return (*spec.get("ingredients", ()), *spec.get("fluid_ingredients", {}))


def _upstream_items(project: MaterialProject) -> frozenset[str]:
    """Every item the project's outputs transitively need: their recipe closure plus ``depends_on``."""
    seen: set[str] = set()
    outputs = (*project.produces, *((project.target_item,) if project.target_item else ()))
    pending = [*project.depends_on, *(item for output in outputs for item in _recipe_inputs(output))]
    while pending:
        item = pending.pop()
        if item not in seen:
            seen.add(item)
            pending.extend(_recipe_inputs(item))
    return frozenset(seen)


def upstream_projects(projects: Sequence[MaterialProject]) -> dict[str, tuple[str, ...]]:
    """Project ID -> the projects (among ``projects``) producing an item its output depends on."""
    outputs = {
        project.project_id: frozenset((*project.produces, *((project.target_item,) if project.target_item else ())))
        for project in projects
    }
    result: dict[str, tuple[str, ...]] = {}
    for project in projects:
        needs = _upstream_items(project)
        result[project.project_id] = tuple(
            other.project_id for other in projects
            if other.project_id != project.project_id and outputs[other.project_id] & needs
        )
    return result


def dependency_order(projects: Sequence[MaterialProject]) -> list[MaterialProject]:
    """Stable topological order: each upstream producer before every project consuming its output.

    Unrelated projects keep the given (scalar priority) order. Any cycle returns the given order
    unchanged, so a contradictory graph can never strand a project.
    """
    upstream = upstream_projects(projects)
    remaining, placed, result = list(projects), set(), []
    while remaining:
        index = next((
            position for position, project in enumerate(remaining)
            if placed.issuperset(upstream[project.project_id])
        ), None)
        if index is None:
            return list(projects)
        project = remaining.pop(index)
        placed.add(project.project_id)
        result.append(project)
    return result


class MaterialReservationLedger:
    """Episode-scoped allocation of finite construction stock to named work."""

    def __init__(
        self, script_output: Path | str, *, episode_id: str,
        surface: str, force: str,
    ) -> None:
        self.path = (
            Path(script_output).parent / "logs" / "deterministic-material-reservations"
            / f"{episode_id}.json"
        )
        self.episode_id = episode_id
        self.surface = surface
        self.force = force
        self.revision = 0
        self.projects: dict[str, MaterialProject] = {}
        self.bootstrap_supply: dict[str, dict[str, dict[str, int]]] = {}
        # Prospective hold of finite kit stock for required startup dependency
        # bills.  It is not an owner: it only keeps discretionary projects from
        # reserving the held items before the named dependencies need them.
        self.dependency_budget: dict[str, int] = {}
        self.dependency_claimants: tuple[str, ...] = ()
        # Items with a mall cell of their own, lent out or not. Observed each decision, never saved.
        self.standing_items: frozenset[str] = frozenset()
        # True until the base makes a provider chest: the kit is all there is, and second cells get none.
        self.kit_chests_only = False
        self._load()

    def _load(self) -> None:
        if not self.path.is_file():
            return
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
            if payload.get("version") != 1:
                raise MaterialReservationError("Unsupported material ledger version")
            if (
                payload.get("episode_id") != self.episode_id
                or payload.get("surface") != self.surface
                or payload.get("force") != self.force
            ):
                raise MaterialReservationError("Material ledger scope does not match this run")
            self.revision = int(payload["revision"])
            raw_budget = payload.get("dependency_budget")
            if raw_budget is not None:
                if not isinstance(raw_budget, dict):
                    raise MaterialReservationError("Dependency budget must be an object")
                self.dependency_budget = _counts(
                    raw_budget.get("targets", {}), "dependency budget targets",
                )
                self.dependency_claimants = tuple(
                    str(claimant) for claimant in raw_budget.get("claimants", ())
                )
                if any(not claimant for claimant in self.dependency_claimants):
                    raise MaterialReservationError(
                        "Dependency budget claimants must be non-empty",
                    )
            raw_supply = payload.get("bootstrap_supply", {})
            if not isinstance(raw_supply, dict):
                raise MaterialReservationError("Bootstrap supply must be an object")
            self.bootstrap_supply = {
                str(profile): {
                    "targets": _counts(record["targets"], "bootstrap targets"),
                    "inserted": {
                        str(item): int(count)
                        for item, count in record.get("inserted", {}).items()
                        if int(count) > 0
                    },
                }
                for profile, record in raw_supply.items()
            }
            projects = tuple(
                MaterialProject.from_dict(item) for item in payload.get("projects", ())
            )
        except MaterialReservationError:
            raise
        except (OSError, TypeError, ValueError, json.JSONDecodeError) as error:
            raise MaterialReservationError("Malformed persisted material ledger") from error
        if len({project.project_id for project in projects}) != len(projects):
            raise MaterialReservationError("Material project IDs must be unique")
        self.projects = {project.project_id: project for project in projects}

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": 1,
            "episode_id": self.episode_id,
            "surface": self.surface,
            "force": self.force,
            "revision": self.revision,
            "bootstrap_supply": self.bootstrap_supply,
            "dependency_budget": {
                "targets": dict(sorted(self.dependency_budget.items())),
                "claimants": sorted(self.dependency_claimants),
            },
            "projects": [
                project.to_dict()
                for project in sorted(
                    self.projects.values(), key=lambda value: value.sequence,
                )
            ],
        }
        temporary = self.path.with_name(f".{self.path.name}.{os.getpid()}.tmp")
        temporary.write_text(
            json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8",
        )
        temporary.replace(self.path)

    @contextmanager
    def _persist_update(self, *, advance_revision: bool = True) -> Iterator[None]:
        # Projects are replaced, and bootstrap supply records are assigned whole.
        # A failed write must leave the current runner in the same state as a reload.
        snapshot = (self.projects.copy(), self.bootstrap_supply.copy(), self.dependency_budget,
                    self.dependency_claimants, self.revision)
        try:
            yield
            if advance_revision:
                self.revision += 1
            self._save()
        except Exception:
            (self.projects, self.bootstrap_supply, self.dependency_budget,
             self.dependency_claimants, self.revision) = snapshot
            raise

    def bootstrap_supply_applied(self, profile: str) -> bool:
        return profile in self.bootstrap_supply

    def record_bootstrap_supply(
        self, profile: str, targets: Mapping[str, int], inserted: Mapping[str, int],
    ) -> None:
        if not profile:
            raise MaterialReservationError("Bootstrap profile must be non-empty")
        normalized_targets = _counts(targets, "bootstrap targets")
        normalized_inserted = {
            str(item): int(count)
            for item, count in inserted.items()
            if int(count) > 0
        }
        if set(normalized_inserted) - set(normalized_targets):
            raise MaterialReservationError("Inserted bootstrap item is outside its targets")
        with self._persist_update():
            self.bootstrap_supply[profile] = {
                "targets": normalized_targets,
                "inserted": dict(sorted(normalized_inserted.items())),
            }

    def set_dependency_budget(
        self, targets: Mapping[str, int], *,
        claimants: Collection[str] = (),
        stock: Mapping[str, int] | None = None,
    ) -> None:
        """Hold finite stock for required startup dependency bills.

        The hold is not a project: it never appears in ``stock_targets`` and
        never overwrites another project's reservation.  It only removes the
        held quantities from the pool that discretionary partial reservations
        can claim, until the named claimants (the required dependency projects)
        take them or the budget is cleared.  Items no longer needed must be
        dropped from ``targets``; passing an empty mapping clears the hold.
        """
        normalized = {
            str(item): int(count) for item, count in targets.items() if int(count) > 0
        }
        new_claimants = tuple(dict.fromkeys(str(c) for c in claimants if str(c)))
        if set(normalized) and not new_claimants:
            raise MaterialReservationError(
                "Dependency budget with targets needs at least one claimant",
            )
        new_budget = dict(sorted(normalized.items()))
        if (
            new_budget == self.dependency_budget
            and new_claimants == self.dependency_claimants
        ):
            return
        with self._persist_update():
            self.dependency_budget = new_budget
            self.dependency_claimants = new_claimants
            if stock is not None:
                self._rebalance(stock)

    def clear_dependency_budget(self, *, stock: Mapping[str, int] | None = None) -> None:
        self.set_dependency_budget({}, claimants=(), stock=stock)

    @staticmethod
    def _active(project: MaterialProject) -> bool:
        return (
            project.state in _ACTIVE_STATES
            or (project.state == "constructing" and project.hold_until_producing)
        )

    def project_is_active(self, project_id: str) -> bool:
        project = self.projects.get(project_id)
        return project is not None and self._active(project)

    def is_duplicate_cell(self, project: MaterialProject) -> bool:
        """A queued mall cell whose item already has a standing one, with nothing of its own placed."""
        cell = project.compact_cell
        return bool(
            cell is not None and not cell.dispatch_started and not cell.demand_slot
            and project.target_item in self.standing_items and not project.released_hardware
            and project.state != "constructing" and self._active(project)
            and project.project_id not in self.dependency_claimants
        )

    @staticmethod
    def _take(project: MaterialProject, pool: dict[str, int]) -> dict[str, int]:
        """Reserve as much of the project's bill as the pool holds."""
        reserved: dict[str, int] = {}
        for item, required in project.required.items():
            allocated = min(required, pool.get(item, 0))
            if allocated:
                reserved[item] = allocated
                pool[item] = pool.get(item, 0) - allocated
        return reserved

    def _rebalance(self, stock: Mapping[str, int]) -> None:
        pool = {str(item): max(0, int(count)) for item, count in stock.items()}
        ordered = sorted(
            self.projects.values(), key=lambda project: (-project.priority, project.sequence),
        )
        active = [project for project in ordered if self._active(project)]
        # Fund committed construction and whole bills first; waiting projects
        # then keep partial reservations from what is left.  Otherwise a waiting
        # project can hold the last unit a producer of its own missing item
        # needs (live 2026-10-08 and 2026-10-09: quad mall cells waiting on
        # long-handed inserters held the passive-provider chest that the
        # long-handed-inserter cell needed).
        allocations: dict[str, dict[str, int]] = {}
        for project in active:
            if project.state == "constructing":
                allocations[project.project_id] = self._take(project, pool)
        if _session_lever("dependency_depth_reservations"):
            # Committed construction above keeps its scalar order; every waiting claim below
            # funds upstream producers before the projects consuming their output.
            active = dependency_order(active)
        # Fund required claimants and complete producers that can replenish a
        # held item. Other complete bills draw only the unheld finite pool.
        for project in active:
            required_dependency = project.project_id in self.dependency_claimants
            replenishes = project.target_item in self.dependency_budget
            if (project.project_id not in allocations and (required_dependency or replenishes)
                    and all(pool.get(item, 0) >= count for item, count in project.required.items())):
                allocations[project.project_id] = self._take(project, pool)
        # Partial dependencies may claim their finite chest, but leave other
        # components for fully fundable producers before taking partial holds.
        for project in active:
            if project.project_id in self.dependency_claimants and project.project_id not in allocations:
                held = {}
                for item in self.dependency_budget:
                    count = min(project.required.get(item, 0), pool.get(item, 0))
                    if count:
                        held[item] = count
                        pool[item] -= count
                allocations[project.project_id] = held
        claimed: Counter[str] = Counter()
        for project in active:
            if project.project_id in self.dependency_claimants:
                claimed.update(allocations.get(project.project_id, {}))
        for item, count in self.dependency_budget.items():
            pool[item] = max(0, pool.get(item, 0) - max(0, count - claimed.get(item, 0)))

        def fund(projects: Sequence[MaterialProject]) -> None:
            for project in projects:
                if project.project_id not in allocations and all(
                    pool.get(item, 0) >= count for item, count in project.required.items()
                ):
                    allocations[project.project_id] = self._take(project, pool)
            for project in projects:
                allocation = allocations.setdefault(project.project_id, {})
                for item, required in project.required.items():
                    count = min(max(0, required - allocation.get(item, 0)), pool.get(item, 0))
                    if count:
                        allocation[item] = allocation.get(item, 0) + count
                        pool[item] -= count

        # ops_duplicate_cells_last: a second cell nobody has started waits behind all other work. First
        # cells, smelters and starters use the whole kit of chests, and in 90 of 90 science runs smelters
        # ran short. 82 had spent some on second cells first. Empty unless the lever is on.
        queued = [project for project in active if self.is_duplicate_cell(project)]
        waiting = {project.project_id for project in queued}
        fund([project for project in active if project.project_id not in waiting])
        if queued:
            if self.kit_chests_only:
                pool[_CHEST] = 0
            fund(queued)
        updated: dict[str, MaterialProject] = {}
        for project in ordered:
            if not self._active(project):
                updated[project.project_id] = replace(project, reserved={}, eta_seconds={})
                continue
            reserved = allocations[project.project_id]
            eta: dict[str, float | None] = {}
            complete = True
            for item, required in project.required.items():
                missing = required - reserved.get(item, 0)
                complete = complete and missing == 0
                rate = project.expected_rates.get(item)
                eta[item] = 0.0 if missing == 0 else (
                    missing / rate if rate is not None and rate > 0 else None
                )
            state = project.state
            if state != "constructing":
                state = "ready" if complete else "supply_wait"
            updated[project.project_id] = replace(
                project, state=state, reserved=reserved, eta_seconds=eta,
            )
        self.projects.update(updated)

    def declare(
        self, project_id: str, required: Mapping[str, int], stock: Mapping[str, int], *,
        target_item: str | None = None,
        source_producers: Mapping[str, str | None] | None = None,
        expected_rates: Mapping[str, float | None] | None = None,
        priority: int = 50,
        hold_until_producing: bool = False,
        compact_cell: CompactCellClaim | None = None,
        first_craft: Mapping[str, int] | None = None,
        produces: Collection[str] | None = None,
        depends_on: Collection[str] | None = None,
        owed_hardware: bool = False,
    ) -> MaterialProject:
        """Declare or refresh a project's bill and rebalance every reservation.

        ``first_craft`` marks ``required`` as a full cell bill (hardware plus that reserve).
        ``owed_hardware`` marks ``required`` as a placement survey's still-owed hardware: an
        active project carrying a first-craft reserve then holds that reserve on top and keeps
        its verified released hardware (release_placed_mall_bill).  Without either, a project
        never carrying those fields behaves exactly as before.
        """
        bill = _counts(required, "required")
        sources = source_producers or {}
        rates = expected_rates or {}
        existing = self.projects.get(project_id)
        old_cell = existing.compact_cell if existing is not None and self._active(existing) else None
        if compact_cell is not None and old_cell is not None:
            if compact_cell.demand_slot != old_cell.demand_slot:
                raise MaterialReservationError(f"Compact mall project {project_id} has a different active scope")
            if old_cell.dispatch_started and compact_cell.allocation != old_cell.allocation:
                raise MaterialReservationError(f"Compact mall dispatch requires readback for {project_id}")
            if old_cell.dispatch_started:
                compact_cell = old_cell
        sequence = existing.sequence if existing is not None else (
            max((project.sequence for project in self.projects.values()), default=0) + 1
        )
        revision = (existing.revision + 1) if existing is not None else 1
        craft = _counts(first_craft, "first craft") if first_craft is not None else (
            dict(existing.first_craft) if existing is not None and self._active(existing) else {}
        )
        owed = bool(owed_hardware and craft and existing is not None and self._active(existing))
        held = dict(sorted((Counter(bill) + Counter(craft)).items())) if owed else bill
        released: dict[str, int] = {}
        if owed:
            # Recompute released credit directly from the canonical cell hardware bill minus what
            # the current placement survey still owes, so hardware removed and later replaced is
            # never released twice or allowed to inflate full_bill.
            canonical_hardware = +(Counter(existing.full_bill) - Counter(craft))
            released = dict(sorted((+(canonical_hardware - Counter(bill))).items()))
        declared = dict(sorted((Counter(held) + Counter(released)).items())) if owed else bill
        same_bill = existing is not None and existing.full_bill == declared
        keep_constructing = bool(
            existing is not None
            and existing.state == "constructing"
            # Transient submission names (for example power_bridge) are
            # reused for later builds. Their old consumed bill cannot fund
            # another build; only an explicitly held producer stays active.
            and self._active(existing)
            and (same_bill or (old_cell is not None and old_cell.dispatch_started))
        )
        if (not owed and keep_constructing and existing.released_hardware
                and (first_craft is not None or same_bill)):
            # The same committed cell's full bill again: its installed hardware stays released.
            released = {item: min(count, bill.get(item, 0) - craft.get(item, 0))
                        for item, count in existing.released_hardware.items()}
            released = {item: count for item, count in released.items() if count > 0}
            held = {item: count - released.get(item, 0) for item, count in bill.items()
                    if count > released.get(item, 0)}
        reserved = existing.reserved if keep_constructing else {}
        if owed or released:
            reserved = {item: min(count, held[item]) for item, count in reserved.items() if item in held}
        project = MaterialProject(
            project_id=project_id,
            target_item=target_item if target_item is not None else (
                existing.target_item if existing is not None else None
            ),
            state="constructing" if keep_constructing else "planned",
            required=held,
            reserved=reserved,
            source_producers={
                item: sources.get(item)
                for item in held
            },
            expected_rates={
                item: rates.get(item)
                for item in held
            },
            eta_seconds={},
            priority=max(priority, existing.priority if existing is not None else 0),
            sequence=sequence,
            hold_until_producing=(
                hold_until_producing
                or (existing.hold_until_producing if existing is not None else False)
            ),
            revision=revision,
            compact_cell=compact_cell or old_cell,
            first_craft=craft,
            released_hardware=released,
            produces=_names(produces, "produces") if produces is not None else (
                existing.produces if existing is not None else ()
            ),
            depends_on=_names(depends_on, "depends_on") if depends_on is not None else (
                existing.depends_on if existing is not None else ()
            ),
        )
        with self._persist_update():
            if compact_cell is not None:
                for other in self.projects.values():
                    claim = other.compact_cell
                    if (other.project_id != project_id and other.target_item == project.target_item and self._active(other)
                            and other.state != "constructing" and claim is not None
                            and claim.demand_slot == compact_cell.demand_slot and not claim.dispatch_started):
                        self.projects[other.project_id] = replace(
                            other, state="failed", reserved={}, eta_seconds={}, revision=other.revision + 1,
                        )
            self.projects[project_id] = project
            self._rebalance(stock)
        return self.projects[project_id]

    def begin_compact_dispatch(self, project_id: str) -> None:
        """Persist the dispatch fence before a compact cell can place anything."""
        project = self.projects.get(project_id)
        claim = project.compact_cell if project is not None else None
        if claim is None or claim.dispatch_started or not self._active(project):
            return
        with self._persist_update():
            self.projects[project_id] = replace(
                project, state="constructing", compact_cell=replace(claim, dispatch_started=True),
                revision=project.revision + 1,
            )

    def release_placed_hardware(
        self, project_id: str, installed: Mapping[str, int], owed: Mapping[str, int],
        stock: Mapping[str, int],
    ) -> dict[str, int]:
        """Trim a placed cell's held hardware to what its own plan still owes (release_placed_mall_bill).

        Only a committed (``constructing``) hold-until-producing project that recorded its
        ``first_craft`` reserve qualifies.  ``installed`` counts real entities of the cell's own
        placements and ``owed`` its ghosted or unplaced ones.  Held hardware above ``owed`` is
        released, never more than is verified installed, so a ghost or unplaced part always keeps
        its reservation.  After a release the project holds exactly its owed hardware plus the
        first-craft reserve until the producer runs and the project closes.  Idempotent; returns
        the newly released counts.
        """
        project = self.projects.get(project_id)
        if (project is None or project.state != "constructing" or not project.hold_until_producing
                or not project.first_craft):
            return {}
        released: dict[str, int] = {}
        for item, held in project.required.items():
            hardware = held - project.first_craft.get(item, 0)
            uncredited = int(installed.get(item, 0)) - project.released_hardware.get(item, 0)
            count = min(hardware - max(0, int(owed.get(item, 0))), uncredited)
            if count > 0:
                released[item] = count
        if not released:
            return {}
        required = {
            item: max(project.first_craft.get(item, 0), project.required.get(item, 0) - released.get(item, 0))
            for item in sorted(set(project.required) | set(project.first_craft))
        }
        required = {item: count for item, count in required.items() if count > 0}
        total = Counter(project.released_hardware)
        total.update(released)
        with self._persist_update():
            self.projects[project_id] = replace(
                project, required=required,
                reserved={item: min(count, required[item]) for item, count in project.reserved.items() if item in required},
                source_producers={item: project.source_producers.get(item) for item in required},
                expected_rates={item: project.expected_rates.get(item) for item in required},
                eta_seconds={item: value for item, value in project.eta_seconds.items() if item in required},
                released_hardware=dict(sorted(total.items())), revision=project.revision + 1,
            )
            self._rebalance(stock)
        return released

    def stock_targets(self) -> dict[str, int]:
        totals: Counter[str] = Counter()
        for project in self.projects.values():
            if self._active(project):
                totals.update(project.required)
        return dict(sorted(totals.items()))

    def shortage_targets(
        self, project_id: str, stock: Mapping[str, int],
    ) -> dict[str, int]:
        from orchestrator.session_config import active_session_config

        if project_id not in self.projects:
            raise MaterialReservationError(f"Unknown material project {project_id!r}")
        with self._persist_update(advance_revision=False):
            self._rebalance(stock)
        project = self.projects[project_id]
        if not self._active(project):
            return {}
        targets = self.stock_targets()
        config = active_session_config()
        undeclared_budget: Counter[str] = Counter()
        if (
            config and config.independent_steel_seed and self.dependency_budget
            and project_id not in self.dependency_claimants
            and project.target_item not in self.dependency_budget
        ):
            declared_by_claimants: Counter[str] = Counter()
            for other in self.projects.values():
                if self._active(other) and other.project_id in self.dependency_claimants:
                    declared_by_claimants.update(other.required)
            for item, count in self.dependency_budget.items():
                remainder = max(0, count - declared_by_claimants.get(item, 0))
                if remainder:
                    undeclared_budget[item] = remainder
        short = {
            item: targets[item] + undeclared_budget.get(item, 0)
            for item, required in project.required.items()
            if project.reserved.get(item, 0) < required
        }
        if _CHEST in short and self.kit_chests_only and self.is_duplicate_cell(project):
            # The chests in stock are spoken for, so this cell waits for one the base makes.
            short[_CHEST] = max(short[_CHEST], stock.get(_CHEST, 0) + project.required[_CHEST])
        return short

    def projection(self) -> MaterialReservationLedger:
        """An isolated what-if copy for the real allocator: same projects, never saved."""
        projected = copy.copy(self)
        projected.projects = dict(self.projects)
        projected.bootstrap_supply = dict(self.bootstrap_supply)
        projected._save = lambda: None  # type: ignore[method-assign]
        return projected

    def fund_before_expansion(
        self, project_id: str, required: Mapping[str, int], stock: Mapping[str, int], *,
        expansion: MaterialProject, item: str, **metadata,
    ) -> bool:
        """Move one undispatched expansion to the back of its priority class if it frees exactly one part.

        The caller verifies a standing producer. Re-run allocation on the current
        uncommitted stock. Either both bills survive with the requested transfer
        and every other hold intact, or nothing changes on disk or in memory.
        """
        owner = self.projects.get(project_id)
        cell = expansion.compact_cell
        if (owner is None or owner.state not in {"ready", "supply_wait"}
                or owner.compact_cell is not None or owner.priority != expansion.priority
                or owner.sequence <= expansion.sequence or required.get(item) != 1
                or self.projects.get(expansion.project_id) is not expansion
                or expansion.state not in {"ready", "supply_wait"} or expansion.released_hardware
                or expansion.project_id in self.dependency_claimants or expansion.first_craft.get(item)
                or not cell or cell.dispatch_started or cell.demand_slot):
            return False
        before = self.projection()
        if before.allocatable_stock(stock, claimant=project_id).get(item, 0):
            return False
        trial = before.projection()
        trial.projects[expansion.project_id] = replace(
            expansion, sequence=max(p.sequence for p in self.projects.values()) + 1,
            revision=expansion.revision + 1,
        )
        funded = trial.declare(project_id, required, stock, priority=owner.priority, **metadata)
        if funded.state != "ready":
            return False
        losses = {(key, part): count - trial.projects[key].reserved.get(part, 0)
                  for key, other in before.projects.items() if key != project_id
                  for part, count in other.reserved.items() if count > trial.projects[key].reserved.get(part, 0)}
        if losses != {(expansion.project_id, item): 1}:
            return False
        with self._persist_update():
            self.projects.update(trial.projects)
        return True

    def preview_allocatable_stock(self, stock: Mapping[str, int], *, claimant: str | None = None) -> dict[str, int]:
        """Use the execution allocator on an isolated projection without acquiring holds."""
        return self.projection().allocatable_stock(stock, claimant=claimant)

    def preview_stock_scopes(
        self, stock: Mapping[str, int], *, claimant: str,
    ) -> tuple[dict[str, int], dict[str, int]]:
        """Return the owner's entitlement and the physical floor protected for others."""
        allocatable = self.preview_allocatable_stock(stock, claimant=claimant)
        protected = {item: count - allocatable[item] for item, count in stock.items()
                     if count > allocatable[item]}
        return allocatable, protected

    def allocatable_stock(
        self, stock: Mapping[str, int], *, claimant: str | None = None,
        claimants: Collection[str] = (),
    ) -> dict[str, int]:
        """Return stock not reserved outside the caller's transaction.

        A coherent build may preflight under one parent name and submit its
        mine/refinery packets under child names.  Those packets still belong
        to one transaction: excluding all of them prevents a retry from
        treating its own reservations as foreign stock and demanding a second
        copy of the same bill.
        """
        self._rebalance(stock)
        allowed = set(claimants)
        if claimant is not None:
            allowed.add(claimant)
        reserved: Counter[str] = Counter()
        for project in self.projects.values():
            if self._active(project) and project.project_id not in allowed:
                reserved.update(project.reserved)
        # A caller that is itself a budget claimant may spend the hold.  The
        # unclaimed remainder stays hidden from every other transaction.
        replenishing_caller = any(
            pid in allowed and project.target_item in self.dependency_budget
            and project.state in {"ready", "constructing"}
            for pid, project in self.projects.items()
        )
        if not allowed.intersection(self.dependency_claimants) and not replenishing_caller:
            claimed: Counter[str] = Counter()
            for project in self.projects.values():
                if (
                    self._active(project)
                    and project.project_id in self.dependency_claimants
                ):
                    claimed.update(project.reserved)
            for item, count in self.dependency_budget.items():
                reserved[item] += max(0, count - claimed.get(item, 0))
        if self.kit_chests_only and any(
                self.is_duplicate_cell(self.projects[key]) for key in allowed if key in self.projects):
            reserved[_CHEST] = int(stock.get(_CHEST, 0))
        return {
            item: max(0, int(count) - reserved.get(item, 0))
            for item, count in stock.items()
        }

    def required_stock(self, item: str) -> int:
        return self.stock_targets().get(item, 0)

    def mark_constructing(self, project_id: str, stock: Mapping[str, int]) -> None:
        project = self.projects.get(project_id)
        if project is None:
            return
        with self._persist_update():
            self.projects[project_id] = replace(
                project, state="constructing", revision=project.revision + 1,
            )
            self._rebalance(stock)

    def complete(self, project_id: str) -> None:
        project = self.projects.get(project_id)
        if project is None or project.state == "completed":
            return
        with self._persist_update():
            self.projects[project_id] = replace(
                project, state="completed", reserved={}, eta_seconds={},
                revision=project.revision + 1,
            )

    def fail(self, project_id: str) -> None:
        project = self.projects.get(project_id)
        if project is None:
            return
        with self._persist_update():
            self.projects[project_id] = replace(
                project, state="failed", reserved={}, eta_seconds={},
                revision=project.revision + 1,
            )


def audit_reservations(ledger: MaterialReservationLedger) -> list[dict]:
    """Read-only per-project reservation facts; never rebalances, saves or changes state.

    ``depends_on`` names the active projects producing an item this project's output needs
    (the dependency_depth_reservations graph), whether or not that lever orders allocation.
    """
    projects = sorted(ledger.projects.values(), key=lambda project: project.sequence)
    active = [project for project in projects if ledger._active(project)]
    upstream = upstream_projects(active)
    facts = []
    for project in projects:
        held = ledger._active(project)
        facts.append({
            "project_id": project.project_id,
            "target_item": project.target_item,
            "priority": project.priority,
            "state": project.state,
            "active": held,
            "reserved": dict(sorted(project.reserved.items())),
            "missing": {
                item: count - project.reserved.get(item, 0)
                for item, count in sorted(project.required.items())
                if held and project.reserved.get(item, 0) < count
            },
            "hold_until_producing": project.hold_until_producing,
            "depends_on": sorted(upstream.get(project.project_id, ())),
            "released_hardware": dict(sorted(project.released_hardware.items())),
        })
    return facts


_ACTIVE_LEDGER: MaterialReservationLedger | None = None


def set_active_material_ledger(ledger: MaterialReservationLedger | None) -> None:
    global _ACTIVE_LEDGER
    _ACTIVE_LEDGER = ledger


def active_material_ledger() -> MaterialReservationLedger | None:
    return _ACTIVE_LEDGER
