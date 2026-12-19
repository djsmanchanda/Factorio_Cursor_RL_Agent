# Path: tests/test_science_smelter_bank_wiring.py | Purpose: Guard ops_science_smelter_bank wiring: default off and carried from Laya settings through the operation session into OperationSessionConfig.
from __future__ import annotations

from orchestrator.operation_session import DeterministicSession
from orchestrator.session_config import OperationSessionConfig
from training.laya_clean_runner import ROOT, Settings
from training.laya_variants import apply


def test_flag_is_default_off_and_wired_through_every_layer():
    assert OperationSessionConfig().science_smelter_bank is False
    assert Settings().ops_science_smelter_bank is False
    assert DeterministicSession.science_smelter_bank_enabled is False

    session = DeterministicSession.__new__(DeterministicSession)
    assert session.config.science_smelter_bank is False
    session.science_smelter_bank_enabled = True
    assert session.config.science_smelter_bank is True
    assert session.config.science_smelter_draw is False  # One factor: the bank does not arm the draw lever.

    runner = (ROOT / "training/laya_ops_runner.py").read_text()
    assert "session.science_smelter_bank_enabled = settings.ops_science_smelter_bank" in runner
    assert '("ops_science_smelter_bank", settings.ops_science_smelter_bank)' in runner

    settings, _policy, _runtime = apply({
        "version": "1.0.0",
        "variant_id": "test-science-smelter-bank",
        "description": "test wiring",
        "settings": {"ops_science_smelter_bank": True},
    })
    assert settings.ops_science_smelter_bank is True
    assert settings.ops_science_smelter_draw is False
