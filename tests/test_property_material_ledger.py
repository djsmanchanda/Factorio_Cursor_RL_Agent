# Path: tests/test_property_material_ledger.py | Purpose: Check release, persistence and stock ownership across generated ledger transitions.

"""Exercise the public ledger on small, independent stock and installation models.

The lifecycle uses one committed cell and one competing project, with the
default allocator and no dependency budget. Physical hardware slots are numbered
per item. A survey reports a prefix of verified slots and a suffix still owed,
and reads can omit both installed and owed slots. A verified slot can contribute
to release once. The first-craft reserve can include the same item as hardware.
The second property exercises the pre-construction contest between a fundable
producer and a higher-priority waiter missing an input.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from unittest.mock import patch

import pytest

from orchestrator.material_reservations import MaterialReservationLedger
from tests.support import properties

TEST_PATH = "tests/test_property_material_ledger.py"
LIFECYCLE = "material_ledger_lifecycle"
LIFECYCLE_CASES = 120
CONTEST_CASES = 80
HARDWARE_ITEMS = ("inserter", "transport-belt")
ITEMS = (*HARDWARE_ITEMS, "copper-cable")


@dataclass(frozen=True)
class Survey:
    installed: tuple[int, int]
    owed: tuple[int, int]


@dataclass(frozen=True)
class StockRead:
    counts: tuple[int, int, int]
    fail_write: bool = False


def _ledger(directory):
    return MaterialReservationLedger(
        directory / "script-output" / "factorio_cursor_rl",
        episode_id="property", surface="planner-sandbox", force="planner",
    )


def _positive(counts):
    return {item: count for item, count in counts.items() if count}


def _generated_lifecycle(rng):
    hardware = (rng.randint(2, 7), rng.randint(1, 5))
    first_craft = (rng.randint(1, 3), 0, rng.randint(1, 3))
    rival_bill = tuple(rng.randint(1, 5) for _ in ITEMS)

    # Give the first report enough ambiguity to expose crediting the same
    # observed installation again, including across a reload.
    installed = (rng.randint(1, hardware[0] - 1), 0)
    first = Survey(installed, (rng.randrange(hardware[0] - installed[0]), hardware[1]))
    trace = [first, "reload", first, StockRead((0, 0, 0), fail_write=True)]
    for _ in range(rng.randint(4, 14)):
        action = rng.choices(("survey", "repeat", "stock", "reload"), weights=(4, 2, 4, 1))[0]
        if action == "survey":
            installed = tuple(rng.randint(used, total) for used, total in zip(installed, hardware))
            seen = tuple(rng.randint(0, used) for used in installed)
            owed = tuple(rng.randint(0, total - used) for used, total in zip(installed, hardware))
            trace.append(Survey(seen, owed))
        elif action == "repeat":
            trace.append(next(step for step in reversed(trace) if isinstance(step, Survey)))
        elif action == "stock":
            trace.append(StockRead(tuple(rng.randint(0, 12) for _ in ITEMS), rng.random() < 0.25))
        else:
            trace.append("reload")
    return {
        "hardware": hardware, "first_craft": first_craft, "rival_bill": rival_bill,
        "trace": (*trace, Survey(hardware, (0, 0)), "reload"),
    }


def _shrink_trace(args, fails):
    trace = args["trace"]

    def keep(indices):
        return {**args, "trace": tuple(trace[index] for index in sorted(indices))}

    indices = properties.shrink_set(
        frozenset(range(len(trace))), lambda subset: fails(keep(subset)),
    )
    return keep(indices)


def _check_lifecycle(directory, args):
    hardware = dict(zip(HARDWARE_ITEMS, args["hardware"]))
    first_craft = _positive(dict(zip(ITEMS, args["first_craft"])))
    bill = {item: hardware.get(item, 0) + first_craft.get(item, 0) for item in ITEMS}
    rival_bill = dict(zip(ITEMS, args["rival_bill"]))
    stock = {item: bill[item] + rival_bill[item] for item in ITEMS}
    credited = {item: set() for item in HARDWARE_ITEMS}
    completed = False
    ledger = _ledger(directory)
    ledger.declare("cell", bill, stock, hold_until_producing=True, first_craft=first_craft)
    ledger.declare("rival", rival_bill, stock)
    ledger.mark_constructing("cell", stock)

    def expected_counts():
        credit = _positive({item: len(slots) for item, slots in credited.items()})
        required = _positive({item: n - credit.get(item, 0) for item, n in bill.items()})
        return credit, required

    def holdings():
        _, required = expected_counts()
        cell, rival = {}, {}
        for item, available in stock.items():
            # Partition the physical units by owner in the two-project model.
            units = range(available)
            cell[item] = 0 if completed else len(units[:required.get(item, 0)])
            rival[item] = len(units[cell[item]:][:rival_bill[item]])
        return cell, rival

    def check_state():
        credit, required = expected_counts()
        cell = ledger.projects["cell"]
        rival = ledger.projects["rival"]
        cell_hold, rival_hold = holdings()
        assert cell.state == ("completed" if completed else "constructing")
        assert cell.first_craft == first_craft
        assert cell.required == required and cell.released_hardware == credit
        assert cell.full_bill == bill and cell.reserved == _positive(cell_hold)
        assert rival.reserved == _positive(rival_hold)
        assert rival.state == ("ready" if rival_hold == rival_bill else "supply_wait")
        assert ledger.stock_targets() == {
            item: rival_bill[item] + (0 if completed else required.get(item, 0)) for item in ITEMS
        }
        for claimant, foreign in (("cell", rival_hold), ("rival", cell_hold)):
            available = ledger.preview_allocatable_stock(stock, claimant=claimant)
            assert available == {item: n - foreign[item] for item, n in stock.items()}

    def read_stock(step):
        nonlocal stock
        refreshed = dict(zip(ITEMS, step.counts))
        if step.fail_write:
            before = (ledger.revision, dict(ledger.projects), ledger.path.read_bytes())
            with patch.object(Path, "replace", side_effect=OSError("property write failure")):
                with pytest.raises(OSError, match="property write failure"):
                    ledger.shortage_targets("rival", refreshed)
            assert (ledger.revision, ledger.projects, ledger.path.read_bytes()) == before, (
                "failed stock write changed the live or persisted ledger"
            )
        shortages = ledger.shortage_targets("rival", refreshed)
        stock = refreshed
        _, rival_hold = holdings()
        _, required = expected_counts()
        assert shortages == {
            item: bill_count + (0 if completed else required.get(item, 0))
            for item, bill_count in rival_bill.items() if rival_hold[item] < bill_count
        }

    check_state()
    for index, step in enumerate(args["trace"]):
        try:
            if isinstance(step, Survey):
                newly_credited = {}
                for item, count, still_owed in zip(HARDWARE_ITEMS, step.installed, step.owed):
                    reported = set(range(count))
                    owed_slots = set(range(hardware[item] - still_owed, hardware[item]))
                    supported = reported - owed_slots - credited[item]
                    credited[item].update(supported)
                    if supported:
                        newly_credited[item] = len(supported)
                released = ledger.release_placed_hardware(
                    "cell", _positive(dict(zip(HARDWARE_ITEMS, step.installed))),
                    _positive(dict(zip(HARDWARE_ITEMS, step.owed))), stock,
                )
                assert released == newly_credited, f"release {released}, expected {newly_credited}"
            elif isinstance(step, StockRead):
                read_stock(step)
            else:
                reopened = _ledger(directory)
                assert (reopened.revision, reopened.projects) == (ledger.revision, ledger.projects)
                ledger = reopened
            check_state()
        except AssertionError as error:
            raise AssertionError(f"step {index} {step!r}: {error}") from None

    ledger.complete("cell")
    completed = True
    read_stock(StockRead(tuple(stock[item] for item in ITEMS)))
    ledger = _ledger(directory)
    assert ledger.release_placed_hardware("cell", hardware, {}, stock) == {}
    check_state()
    return "matched"


def test_material_ledger_lifecycle_matches_reference(tmp_path):
    attempt = 0

    def check(args):
        # Shrink attempts and repeated outcomes must each start with an empty ledger.
        nonlocal attempt
        attempt += 1
        return _check_lifecycle(tmp_path / str(attempt), args)

    outcome = properties.run_property(
        LIFECYCLE, LIFECYCLE_CASES, _generated_lifecycle, check,
        test_path=TEST_PATH, shrink=_shrink_trace,
    )
    assert outcome.outcomes["matched"] == outcome.cases


def _generated_contest(rng):
    producer = rng.randint(1, 6)
    extra = rng.randrange(producer)
    return {
        "producer": producer, "waiter": rng.randint(extra + 1, 6),
        "extra": extra, "unfilled": rng.randint(1, 4),
    }


def _check_contest(directory, args):
    producer, waiter, extra = (args[key] for key in ("producer", "waiter", "extra"))
    stock = {"inserter": producer + extra}
    ledger = _ledger(directory)
    ledger.declare("waiter", {"inserter": waiter, "copper-cable": args["unfilled"]}, stock, priority=100)
    ledger.declare("producer", {"inserter": producer}, stock, priority=50)
    ledger = _ledger(directory)
    waiter_hold = min(waiter, extra)
    funded = ledger.projects["producer"]
    assert funded.state == "ready" and funded.reserved == {"inserter": producer}, (
        f"the fundable producer needs {producer} inserters and reserved {funded.reserved}"
    )
    assert ledger.projects["waiter"].state == "supply_wait"
    assert ledger.projects["waiter"].reserved == _positive({"inserter": waiter_hold})
    assert ledger.allocatable_stock(stock, claimant="waiter") == {"inserter": extra}
    assert ledger.allocatable_stock(stock, claimant="producer") == {"inserter": producer + extra - waiter_hold}
    return "matched"


def test_fundable_bill_survives_foreign_partial_demand(tmp_path):
    attempt = 0

    def check(args):
        nonlocal attempt
        attempt += 1
        return _check_contest(tmp_path / str(attempt), args)

    outcome = properties.run_property(
        "material_ledger_whole_bill", CONTEST_CASES, _generated_contest, check, test_path=TEST_PATH,
    )
    assert outcome.outcomes["matched"] == outcome.cases
