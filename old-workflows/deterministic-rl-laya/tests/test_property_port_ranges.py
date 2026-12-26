# Path: tests/test_property_port_ranges.py | Purpose: Prove cohort port windows are refused exactly when they touch the ephemeral range or leave 1..65535.

"""Cohort ports stay out of the kernel's ephemeral range: a complete proof.

Generalises 03461efd, dd76e70a and e82c5c15 (2026-11-25: cloudflared took UDP
44048 inside a cohort's window and a frozen coordinator idled for ~2.5 h).

``ephemeral_port_overlap`` reads only the order of four integers: a field's
window ``[base, base + jobs - 1]`` and the ephemeral window ``[low, high]``.
Every order type of four integers is realised inside a 12-port universe, so the
exhaustive check below against the brute-force definition (some port lies in
both windows) proves the predicate for the whole 16-bit port space, given the
stated assumption that it uses nothing but comparisons and that sum. The
freeze-time validator is then checked on generated real-size windows.
"""

from __future__ import annotations

import itertools

import pytest

from tests.support import properties
from tools import laya_regression_scheduler as scheduler
from tools.checkpoint_catalog import atomic_json

TEST_PATH = "tests/test_property_port_ranges.py"
UNIVERSE = range(1, 13)


def brute_force_overlap(base: int, jobs: int, low: int, high: int) -> bool:
    return any(low <= port <= high for port in range(base, base + jobs))


def test_overlap_predicate_matches_brute_force_on_every_order_type() -> None:
    def cases():
        for low, high in itertools.combinations_with_replacement(UNIVERSE, 2):
            for game, rcon in itertools.product(UNIVERSE, repeat=2):
                for jobs in range(1, 13 - max(game, rcon) + 1):
                    yield {"game": game, "rcon": rcon, "jobs": jobs, "ephemeral": (low, high)}

    def check(args):
        spec = {"game_port_base": args["game"], "rcon_port_base": args["rcon"]}
        found = scheduler.ephemeral_port_overlap(spec, args["jobs"], ephemeral=args["ephemeral"])
        expected = [
            field for field in ("game_port_base", "rcon_port_base")
            if brute_force_overlap(spec[field], args["jobs"], *args["ephemeral"])
        ]
        assert found == expected, f"reported {found}, brute force {expected}"
        return "overlap" if found else "clear"

    outcome = properties.exhaust("ephemeral_overlap_order_types", cases(), check, test_path=TEST_PATH)
    assert outcome.cases == 78 * 650 and outcome.outcomes["overlap"] and outcome.outcomes["clear"], outcome


@pytest.mark.parametrize("bad_base", [None, 4.0, True, "4"])
def test_overlap_predicate_ignores_non_integer_bases_and_empty_cohorts(bad_base) -> None:
    spec = {"game_port_base": bad_base, "rcon_port_base": 5}
    assert scheduler.ephemeral_port_overlap(spec, 3, ephemeral=(1, 10)) == ["rcon_port_base"]
    assert scheduler.ephemeral_port_overlap({"game_port_base": 5, "rcon_port_base": 5}, 0, ephemeral=(1, 10)) == []


def test_freeze_validation_never_accepts_a_port_in_the_ephemeral_range(monkeypatch) -> None:
    """Generated real-size windows near every boundary: accepted cohorts own no ephemeral port."""
    monkeypatch.setattr(scheduler, "reserved_local_ports", lambda: [])
    edges = (1, 2, 20000, 31999, 32767, 32768, 44048, 60999, 61000, 65534, 65535)

    def generate(rng):
        low = rng.choice((rng.randint(1024, 65535), *edges))
        high = rng.choice((rng.randint(low, 65535), low, 65535, min(65535, low + 1)))
        jobs = rng.choice((1, 2, rng.randint(1, 400)))

        def base():
            anchor = rng.choice((low, high, *edges))
            return max(-5, min(65540, anchor + rng.randint(-jobs - 2, 2)))

        return {"game": base(), "rcon": base(), "jobs": jobs, "ephemeral": (low, high)}

    def check(args):
        monkeypatch.setattr(scheduler, "ephemeral_port_range", lambda: args["ephemeral"])
        spec = {"game_port_base": args["game"], "rcon_port_base": args["rcon"]}
        windows = [range(spec[field], spec[field] + args["jobs"]) for field in spec]
        fits = all(1 <= w.start and w.stop - 1 <= 65535 for w in windows)
        touches = any(brute_force_overlap(w.start, args["jobs"], *args["ephemeral"]) for w in windows)
        try:
            facts = scheduler.validate_port_ranges(spec, args["jobs"])
        except ValueError:
            assert not fits or touches, "refused a window that fits and avoids the ephemeral range"
            return "refused"
        assert fits and not touches, f"accepted ports {[(w.start, w.stop - 1) for w in windows]}"
        assert facts["ephemeral_range_at_freeze"] == list(args["ephemeral"])
        return "accepted"

    outcome = properties.run_property("freeze_port_validation", 3000, generate, check, test_path=TEST_PATH)
    assert properties.replaying() or (outcome.outcomes["accepted"] and outcome.outcomes["refused"]), outcome


@pytest.mark.parametrize("base", [0, 32767, 32768, 60999, 61000, 65535])
def test_frozen_cohort_start_only_checks_fixed_window_bounds(tmp_path, monkeypatch, base) -> None:
    """An earlier freeze may reuse an ephemeral port, while out-of-range windows still fail."""
    class ReachedDispatch(Exception):
        pass

    def stop(*args, **kwargs):
        raise ReachedDispatch

    monkeypatch.setattr(scheduler, "ephemeral_port_range", lambda: (32768, 60999))
    monkeypatch.setattr(scheduler, "reserved_local_ports", lambda: [])
    monkeypatch.setattr(scheduler, "recover", lambda root: None)
    monkeypatch.setattr(scheduler, "cohort_workers", stop)
    atomic_json(tmp_path / "regression.json", {"game_port_base": base, "rcon_port_base": 22000})
    atomic_json(tmp_path / "job-status.json", {"jobs": [{"status": "queued"}] * 2})
    if 1 <= base < 65535:
        with pytest.raises(ReachedDispatch):
            scheduler.run_campaign(tmp_path)
    else:
        with pytest.raises(ValueError, match="range must fit"):
            scheduler.run_campaign(tmp_path)
