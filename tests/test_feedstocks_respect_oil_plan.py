# Path: tests/test_feedstocks_respect_oil_plan.py | Purpose: Keep dedicated science pipes off a saved plastic oil site that is not built yet.
from types import SimpleNamespace

import pytest

from orchestrator import science_feedstocks as feed
from orchestrator.oil_transaction import OilTransactionStore
from orchestrator.session_config import OperationSessionConfig, use_session_config
from tests.test_oil_footprint_reservations import _oil_intent

pytestmark = pytest.mark.deterministic
ON = OperationSessionConfig(pack_input_progress=True)
# C0-steel-s206215: a pumpjack planned here by tick 459,009 met sulfur's pipe, laid at 589,021.
WELL = [(x, y) for x in (-276.5, -275.5, -274.5) for y in (-92.5, -91.5, -90.5)]


@pytest.fixture
def bridge(tmp_path, monkeypatch):
    monkeypatch.setattr(feed, "_district_reserved_tiles", lambda _b: set())
    monkeypatch.setattr(feed, "_placeable", lambda *_: True)
    bridge = SimpleNamespace(script_output=tmp_path / "script-output", episode_id="laya-C0-steel-s206215")
    bridge.store = OilTransactionStore.for_bridge(bridge, "nauvis", "player")
    return bridge


def _pipe(x, y):
    return [feed._ghost("pipe", (x, y))]


def test_sulfur_stays_off_the_planned_pumpjack_and_beside_it(bridge):
    empty = {"sources": {}}
    with use_session_config(ON):
        assert feed._reserved_tiles(empty, bridge=bridge) == {}
        assert feed._fresh_source_site(None, bridge, _pipe(-275.5, -91.5))
        bridge.store.save(_oil_intent(WELL), complete=False)
        before = bridge.store.path.read_bytes()
        reserved = feed._reserved_tiles(empty, bridge=bridge)
        # A route planned now goes around, and a draft made before the oil plan is dropped, not sent.
        assert reserved[(-276, -92)] == "oil_plan"
        assert not feed._fresh_source_site(None, bridge, _pipe(-275.5, -91.5))
        # One tile of clearance keeps a passing pipe from joining the planned one.
        assert not feed._fresh_source_site(None, bridge, _pipe(-277.5, -91.5))
        assert feed._fresh_source_site(None, bridge, _pipe(-278.5, -91.5))
        assert bridge.store.path.read_bytes() == before
        # A finished oil site is ordinary built infrastructure again.
        bridge.store.save(_oil_intent(WELL), complete=True)
        assert feed._reserved_tiles(empty, bridge=bridge) == {}


def test_without_parallel_inputs_nothing_changes(bridge):
    bridge.store.save(_oil_intent(WELL), complete=False)
    with use_session_config(OperationSessionConfig()):
        assert feed._reserved_tiles({"sources": {}}, bridge=bridge) == {}
        assert feed._fresh_source_site(None, bridge, _pipe(-275.5, -91.5))
