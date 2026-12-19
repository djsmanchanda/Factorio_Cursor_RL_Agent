# Path: tests/test_laya_smelter_extension_wiring.py | Purpose: Verify the optional late smelter extension reaches the session independently.
from types import SimpleNamespace

import pytest

from orchestrator.operation_session import DeterministicSession
from training import laya_ops_runner, laya_variants
from training.laya_clean_runner import Settings


def test_late_smelter_extension_is_opt_in(tmp_path):
    session = DeterministicSession.__new__(DeterministicSession)
    assert not Settings().ops_science_smelter_extension
    assert not session.config.science_smelter_extension
    settings, _, _ = laya_variants.apply({
        "version": "1.0.0",
        "variant_id": "test-smelter-extension",
        "description": "Test a single optional smelter setting.",
        "settings": {"ops_science_smelter_extension": True},
    })

    class Armed(Exception):
        pass

    def observe_start(message):
        if message.startswith("LEVER: deterministic runtime levers armed:"):
            assert "ops_science_smelter_extension" in message
            assert session.config.science_smelter_extension
            assert not session.config.science_smelter_draw
            raise Armed

    with pytest.raises(Armed):
        laya_ops_runner.run(
            SimpleNamespace(), None, journal=tmp_path / "decisions.jsonl",
            decisions=0, measure_ticks=600, seed=1, run_id="smelter-extension",
            session=session, settings=settings, emit=observe_start,
        )
