# Path: tests/support/zoning.py | Purpose: Share the original block grid, ore survey and completed migration used by zoning tests.
from planners.land_value import DevelopmentMetrics, LATE_GAME_SCIENCE_RATE_PER_TICK
from planners.zoning import (
    BlockGrid,
    CellReleasePermit,
    CompletedMigration,
    OrePatch,
    Rect,
    evaluate_rezoning,
    issue_cell_release_permit,
)


# Cell (0, 0) is the 64x64 block Rect(0, 0, 64, 64),
# and cell (1, 0) starts after its 16-tile corridor at x=80.
GRID = BlockGrid(anchor=(0.0, 0.0))
MATURE = DevelopmentMetrics(
    required_sciences=("automation", "logistic"),
    science_rates_per_tick={
        "automation": LATE_GAME_SCIENCE_RATE_PER_TICK,
        "logistic": LATE_GAME_SCIENCE_RATE_PER_TICK,
    },
    measurement_window_ticks=36_000,
)

# A patch small enough to sit entirely inside cell (0, 0)'s block.
_PATCH_BOUNDS = Rect(4, 4, 24, 24)


def ore_patch(
    bounds: Rect = _PATCH_BOUNDS,
    *,
    amount: float = 1_000_000.0,
    initial: float = 1_000_000.0,
    tiles=None,
) -> OrePatch:
    return OrePatch(
        resource="iron-ore",
        bounds=bounds,
        initial_amount=initial,
        amount=amount,
        ore_tiles=tiles,
    )


def released_cell(cell: tuple[int, int]) -> CellReleasePermit:
    decision = evaluate_rezoning(
        cell,
        ore_patch(amount=0.0),
        free_cells=20,
        development=MATURE,
    )
    migration = CompletedMigration(
        migration_id=f"migration-{cell}",
        grid=GRID,
        source_block_id=f"mine-{cell}",
        target_block_id=f"shadow-{cell}",
        source_cell=cell,
        source_box=GRID.block_box(cell),
        shadow_stable_ticks=3_600,
        rail_connected=True,
        traffic_diverted=True,
        old_drained=True,
        old_decommissioned=True,
    )
    return issue_cell_release_permit(decision, migration, released_tick=42_000)
