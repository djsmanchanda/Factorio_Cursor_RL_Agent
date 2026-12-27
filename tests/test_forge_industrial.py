# Path: tests/test_forge_industrial.py | Purpose: Test real rocket collection from supplied inner colonies.
import pytest

from tests.test_forge_aquilo import engine, game, stage


@engine
@pytest.mark.slow
@pytest.mark.parametrize("world", ["gleba", "fulgora"])
def test_industrial_pickup(tmp_path, world):
    cfg = {
        "world": world,
        "map": "rich-4",
        "planets": ["vulcanus", "gleba", "fulgora", "aquilo"],
        "industrial_exports": True,
        "gleba_breeder": True,
        "fulgora_scale": True,
        "max_ticks": 1_250_000,
    }
    result = game("industrial-" + world, cfg, stage(tmp_path, "industrial"))
    rows = [e for e in result["rows"] if e["event"] == "industrial"]
    fiber, conductors, plates = rows[-1]["aboard"]
    if world == "gleba":
        assert fiber >= 80
        assert rows[-1]["made"]["agricultural-science-pack"] >= 200
    else:
        assert conductors >= 60 and plates >= 100
        assert rows[-1]["made"]["electromagnetic-science-pack"] >= 200
