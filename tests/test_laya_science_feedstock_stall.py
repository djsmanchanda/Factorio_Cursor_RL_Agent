# Path: tests/test_laya_science_feedstock_stall.py | Purpose: Check scoped native installation observations against a high-water model.
import json
from types import SimpleNamespace

import pytest

from orchestrator import live_base, science_feedstocks as feed
from tests.support import properties
from training import laya_ops_checkpoint as checkpoint
from training.laya_ops_runner import batch_advanced

pytestmark = pytest.mark.ops


def _outlet(index):
    consumer = f"stage-{index}"
    manifest = feed._manifest("coal", consumer, (20 * index + 0.5, 0.5), "east", [])
    source = feed._key("coal", consumer)
    digest = feed.plan_sha256(manifest)
    targets = [(action["entity"], feed._position(action)) for action in manifest["plan"]["phases"][0]["actions"]]
    return ("science_feedstock", source, digest), targets, {"manifest": manifest, "sha256": digest}


def _write(path, sources, *, episode="episode"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"version": 1, "episode_id": episode, "surface": "nauvis", "force": "player",
                                "sources": {key[1]: entry for key, _, entry in sources}}))


def _session(tmp_path, episode="episode"):
    return SimpleNamespace(client=object(), bridge=SimpleNamespace(episode_id=episode, script_output=tmp_path))


def test_feedstock_observation_fails_closed_on_scope_digest_and_partial_readback(tmp_path, monkeypatch):
    outlet = _outlet(0)
    key, targets, entry = outlet
    session = _session(tmp_path)
    path = tmp_path / "science-feedstocks/episode/nauvis-player.json"

    def survey(_client, surface, force, placements):
        assert (surface, force) == ("nauvis", "player")
        assert placements == targets
        return {p: "installed" for p in placements}

    monkeypatch.setattr(live_base, "construction_entity_states", survey)
    _write(path, [outlet], episode="foreign")
    assert feed.installed_feedstock_counts(session, {}) == {}
    _write(path, [(key, targets, {**entry, "sha256": "0" * 64})])
    assert feed.installed_feedstock_counts(session, {}) == {}
    _write(path, [outlet])
    assert feed.installed_feedstock_counts(session, {}) == {key: 2}
    monkeypatch.setattr(live_base, "construction_entity_states",
                        lambda _c, _s, _f, placements: {placements[0]: "installed"})
    assert feed.installed_feedstock_counts(session, {}) == {}
    backup = path.rename(path.with_suffix(".real"))
    path.symlink_to(backup)
    assert feed.installed_feedstock_counts(session, {}) == {}


def test_owned_installation_high_water_matches_the_peak_of_prior_valid_samples(tmp_path, monkeypatch):
    outlets = [_outlet(index) for index in range(3)]
    session = _session(tmp_path)
    path = tmp_path / "science-feedstocks/episode/nauvis-player.json"

    def generate(rng):
        # Later plans can appear after a declaration, and outages can hide any sample.
        start = [0, rng.randint(1, 4), rng.randint(4, 8)]
        return [(elapsed in (0, 11) or rng.random() > 0.2,
                 [None if elapsed < first else rng.choices(("installed", "unplaced", "pending"), k=2)
                  for first in start]) for elapsed in range(12)]

    def check(trace):
        prior_samples = {key: [] for key, _, _ in outlets}
        high_water = {}
        resets = 0
        for tick, (available, rows) in enumerate(trace):
            declared = [outlet for outlet, states in zip(outlets, rows) if states is not None]
            native = {target: state for (_, targets, _), states in zip(outlets, rows) if states is not None
                      for target, state in zip(targets, states)}
            native[("pipe", (999.5, 999.5))] = "installed"
            _write(path, declared)

            surveys = []

            def survey(_client, _surface, _force, placements):
                surveys.append(placements)
                return {p: native[p] for p in placements} if available else {}

            monkeypatch.setattr(live_base, "construction_entity_states", survey)
            if tick == 6:
                high_water = checkpoint.decode(json.loads(json.dumps(checkpoint.encode(high_water))))
            counts = feed.installed_feedstock_counts(session, high_water)
            assert surveys == [targets for key, targets, _ in declared if high_water.get(key, -1) < len(targets)]
            expected_reset = False
            for (key, _, _), states in zip(outlets, rows):
                if not available or states is None:
                    continue
                samples = prior_samples[key]
                count = states.count("installed")
                expected_reset |= bool(samples and count > max(samples))
                samples.append(count)
            assert batch_advanced(high_water, counts) == expected_reset
            for key, count in counts.items():
                high_water[key] = max(high_water.get(key, 0), count)
            assert high_water == {key: max(samples) for key, samples in prior_samples.items() if samples}
            resets += expected_reset
        return "advanced" if resets else "unchanged"

    outcome = properties.run_property("science_feedstock_stall", 60, generate, check,
                                      test_path="tests/test_laya_science_feedstock_stall.py")
    assert outcome.cases == properties.scaled(60)
    if not properties.replaying():
        assert outcome.outcomes["advanced"] and outcome.outcomes["unchanged"]
