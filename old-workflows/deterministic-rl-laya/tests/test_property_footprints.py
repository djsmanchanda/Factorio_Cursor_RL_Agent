# Path: tests/test_property_footprints.py | Purpose: Bounded-exhaustive footprint and native-centre properties shared by collision checks and construction readback.

"""Footprints and native centres agree wherever planners rely on them.

Generalises 0f65b598 (readback missed 2x2 power entities planned off their
native tile-boundary centre). Two footprint functions decide collisions in
different modules:
``planners.plan_validation.entity_footprint_tiles`` (plan self-collision) and
``planners.infrastructure_geometry.footprint_tile_indices`` (mall, pole and
roboport siting). Domains are finite lattices, so each check is exhaustive over
its stated range; both functions commute with integer translation on aligned
centres, which extends the result beyond the range.
"""

from __future__ import annotations

import itertools
import math

from planners.infrastructure_geometry import footprint_tile_indices, native_power_position
from planners.local_layout_planner import LocalLayoutPlanner
from planners.plan_validation import ENTITY_FOOTPRINTS, entity_footprint_tiles
from tests.support import properties

TEST_PATH = "tests/test_property_footprints.py"
POWER_2X2 = ("substation", "electric-energy-interface")
QUARTER_LATTICE = [step / 4 for step in range(-100, 101)]  # [-25, 25] in quarter tiles


def _tile(x: float, y: float) -> tuple[int, int]:
    return math.floor(x), math.floor(y)


def test_native_power_position_snaps_every_quarter_tile_point() -> None:
    """201^2 points x 2 entities: integral, idempotent, within half a tile, covering the planned tile."""

    def cases():
        for entity in POWER_2X2:
            for x, y in itertools.product(QUARTER_LATTICE, repeat=2):
                yield {"entity": entity, "x": x, "y": y}

    def check(args):
        entity, x, y = args["entity"], args["x"], args["y"]
        native = native_power_position(entity, x, y)
        assert all(float(v).is_integer() for v in native), f"non-integral centre {native}"
        assert native_power_position(entity, *native) == native, f"not idempotent at {native}"
        assert abs(native[0] - x) <= 0.5 and abs(native[1] - y) <= 0.5, f"moved {native} from {(x, y)}"
        shifted = native_power_position(entity, x + 7, y - 3)
        assert shifted == (native[0] + 7, native[1] - 3), f"not translation-equivariant: {shifted}"
        tiles = entity_footprint_tiles({"entity": entity, "position": {"x": native[0], "y": native[1]}})
        assert _tile(x, y) in tiles, f"native footprint {sorted(tiles)} misses the planned tile {_tile(x, y)}"
        return "native"

    outcome = properties.exhaust("native_power_position", cases(), check, test_path=TEST_PATH)
    assert outcome.cases == 2 * len(QUARTER_LATTICE) ** 2, outcome
    assert native_power_position("medium-electric-pole", 0.5, 0.5) == (0.5, 0.5)


def test_square_footprints_agree_on_aligned_centres() -> None:
    """Every square size planners use x every aligned centre in [-30, 30]: both footprints are the same s x s block."""
    sizes = sorted({1, *ENTITY_FOOTPRINTS.values()})
    entity_for_size = {size: next((e for e, s in ENTITY_FOOTPRINTS.items() if s == size), "wooden-chest") for size in sizes}

    def cases():
        for size in sizes:
            offset = 0.0 if size % 2 == 0 else 0.5  # aligned: centre minus half the size is integral
            for x, y in itertools.product(range(-30, 31), repeat=2):
                yield {"size": size, "x": x + offset, "y": y + offset}

    def check(args):
        size, x, y = args["size"], args["x"], args["y"]
        validator = entity_footprint_tiles({"entity": entity_for_size[size], "position": {"x": x, "y": y}})
        siting = footprint_tile_indices((x, y), size)
        assert validator == siting, f"validator {sorted(validator)} != siting {sorted(siting)}"
        left, top = int(x - size / 2), int(y - size / 2)
        assert siting == {(left + i, top + j) for i in range(size) for j in range(size)}, "not an s x s block"
        return "agree"

    outcome = properties.exhaust("square_footprints", cases(), check, test_path=TEST_PATH)
    assert outcome.cases == len(sizes) * 61 * 61, outcome


def test_generated_mine_power_entities_are_native_and_translate_with_the_mine() -> None:
    """Coal mines anywhere on the map: 2x2 power sits on native centres (what readback looks up)."""
    from planners.resource_layouts import generate_coal_mine

    def generate(rng):
        count, gap = rng.randint(1, 6), rng.choice((3, 4, 5))
        ox, oy = rng.randint(-200, 200), rng.randint(-200, 200)
        drills = [(ox + 0.5 + gap * index, oy + 0.5) for index in range(count)]
        return {"drills": drills, "output_y": oy + 2.5, "output_x": drills[-1][0] + rng.randint(2, 6)}

    def check(args):
        plan = generate_coal_mine(args["drills"], args["output_y"], args["output_x"])
        power = [
            action for phase in plan["phases"] for action in phase["actions"]
            if action["entity"] in POWER_2X2
        ]
        assert power, "mine plan has no power entities"
        for action in power:
            position = (action["position"]["x"], action["position"]["y"])
            assert native_power_position(action["entity"], *position) == position, f"{action['entity']} at {position}"
        return "native"

    outcome = properties.run_property("mine_power_native", 300, generate, check, test_path=TEST_PATH)
    assert properties.replaying() or outcome.share("native") == 1.0, outcome


def test_generated_line_scaffolding_uses_native_power_centres() -> None:
    """Generate real module lines across lattice origins and both flow directions."""
    planner = LocalLayoutPlanner()

    def generate(rng):
        return {
            "origin": (rng.randint(-200, 200), rng.randint(-200, 200)),
            "facing": rng.choice(("east", "west")),
            "machines": rng.randint(1, 4),
        }

    def check(args):
        plan = planner.generate_line_layout(
            "productivity-module", args["machines"], *args["origin"], belt_type="transport-belt",
            inserter_type="inserter", flow_direction=args["facing"],
        )
        power = {action["entity"]: action["position"] for action in plan["phases"][0]["actions"]
                 if action["entity"] in POWER_2X2}
        assert set(power) == set(POWER_2X2), f"missing a scaffold power entity: {power}"
        for name, position in power.items():
            assert all(float(coordinate).is_integer() for coordinate in position.values()), f"{name} at {position}"
        return "native"

    outcome = properties.run_property("line_scaffolding_native", 120, generate, check, test_path=TEST_PATH)
    assert properties.replaying() or outcome.share("native") == 1.0, outcome
