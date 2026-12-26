# Path: tests/test_forge_maps.py | Purpose: Concurrent cold map tickets wait for a complete generation and retry after failure.
from tests.support.forge_ops import ops


def test_map_creation_uses_a_slot_and_retries_without_reusing_partial_map(ops):
    m = ops.manager
    m.control.target = 3
    for name in ("failed", "first", "second"):
        ops.add(name, cfg={"map": "rich-1"})
    m.step()
    m.step()
    assert len(ops.calls) == 1 and "--create" in ops.calls[0][1]
    m.active[0].p.returncode = 1
    m.step()
    assert not (ops.lab / "runs/failed/generate").exists()
    assert len(ops.calls) == 2 and not (ops.lab / "maps/rich-1.zip").exists()
    (m.active[0].d / "generate/map.zip").write_bytes(b"complete")
    m.active[0].p.returncode = 0
    m.step()
    assert [g.d.name for g in m.active] == ["first", "second"]
    assert all((g.d / "start.zip").read_bytes() == b"complete" for g in m.active)
    assert all("--test-save" in args for _, args in ops.calls[2:])


def test_scout_prefers_clear_ground_at_equal_rate_and_preserves_pins(monkeypatch):
    import pytest
    from tests.support.forge_ops import load

    client = load("forge")
    calls = []

    def probe(name, cfg, **kwargs):
        assert cfg["max_ticks"] == 1 and cfg["scout"]
        calls.append(cfg["map"])
        i = int(cfg["map"].split("-")[1])
        row = dict(event="scout", trees=[70, 30, 2, 5, 10][i], rate=0.5 if i == 3 else 1,
                   fail=0, campus=i != 4, wood=i != 2)
        return dict(state="done", rows=[row])

    monkeypatch.setattr(client, "run", probe)
    maps = [f"rich-{i}" for i in range(5)]
    assert client.choose_map("start", maps + maps, {}) == "rich-1"
    with pytest.raises(ValueError):
        client.choose_map("start", maps, {"map": "rich-4"})
    assert calls == maps
