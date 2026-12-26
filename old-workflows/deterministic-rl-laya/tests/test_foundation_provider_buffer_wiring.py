# Path: tests/test_foundation_provider_buffer_wiring.py | Purpose: Guard ops_foundation_provider_buffer wiring: default off and carried from Laya settings through the operation session into OperationSessionConfig.
from __future__ import annotations

import pytest

from orchestrator.operation_session import DeterministicSession
from orchestrator.session_config import OperationSessionConfig
from training.laya_clean_runner import ROOT, Settings
from training.laya_variants import apply

pytestmark = pytest.mark.deterministic


def test_flag_is_default_off_and_wired_through_every_layer():
    assert OperationSessionConfig().foundation_provider_buffer is False
    assert Settings().ops_foundation_provider_buffer is False
    assert DeterministicSession.foundation_provider_buffer_enabled is False

    session = DeterministicSession.__new__(DeterministicSession)
    assert session.config.foundation_provider_buffer is False
    session.foundation_provider_buffer_enabled = True
    assert session.config.foundation_provider_buffer is True
    assert session.config.science_smelter_bank is False  # One factor: the buffer arms no neighbouring lever.

    runner = (ROOT / "training/laya_ops_runner.py").read_text()
    assert "session.foundation_provider_buffer_enabled = settings.ops_foundation_provider_buffer" in runner
    assert '("ops_foundation_provider_buffer", settings.ops_foundation_provider_buffer)' in runner

    settings, _policy, _runtime = apply({
        "version": "1.0.0",
        "variant_id": "test-foundation-provider-buffer",
        "description": "test wiring",
        "settings": {"ops_foundation_provider_buffer": True},
    })
    assert settings.ops_foundation_provider_buffer is True
    assert settings.ops_science_smelter_bank is False
