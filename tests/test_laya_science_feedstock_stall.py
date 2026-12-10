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


@pytest.mark.fast
@pytest.mark.parametrize(("reconciled_state", "native_result", "expected_code"), [
    ("installed", "verified", None),
    ("installed", "disconnected upstream pipe", "science_source_unverified"),
    ("pending", None, "science_source_construction"),
    ("unplaced", None, "science_source_construction"),
])
def test_petroleum_pipe_installation_reconciles_before_readback(
    tmp_path, monkeypatch, reconciled_state, native_result, expected_code,
):
    # Wave 37 control s204110, d326. The journal retained the ten placements
    # but not the state of each pipe. Exercise the possible state transitions.
    crude = feed._manifest("crude-oil", "", (-268.5, -98.5), "east", [])
    route = [feed._ghost("pipe", (x + 0.5, -101.5)) for x in range(-272, -266)]
    route.append(feed._ghost("pipe", (-266.5, -100.5)))
    refinery = feed._manifest("petroleum-gas", "", (-272.5, -105.5), "east", route)
    tracked = [(a["entity"], feed._position(a)) for a in refinery["plan"]["phases"][0]["actions"]]
    route_targets = [(a["entity"], feed._position(a)) for a in route]
    finishing_pipe = route_targets[-1]
    session = _session(tmp_path)
    _, path = feed._identity(session.bridge, "nauvis", "player")
    path.parent.mkdir(parents=True)
    sources = {feed._key(m["item"], ""): {"manifest": m, "sha256": feed.plan_sha256(m), "dispatch_started": True}
               for m in (crude, refinery)}
    feed._atomic_write(path, {"version": 1, "episode_id": "episode", "surface": "nauvis", "force": "player",
                             "sources": sources})
    saved = path.read_bytes()
    surveys, physical_checks, submissions = [], [], []

    def survey(_client, surface, force, targets):
        assert (surface, force) == ("nauvis", "player")
        surveys.append(targets)
        state = "pending" if len(surveys) == 1 else reconciled_state
        return {target: state if target == finishing_pipe else "installed" for target in targets}

    def observe(_client, _name, query, _lua):
        physical_checks.append(query["item"])
        return "verified" if query["item"] == "crude-oil" else native_result

    def submit(_client, _bridge, _surface, plan, _owner, _emit, *, require_funded, stage_coverage):
        assert require_funded
        submissions.extend(plan["phases"][0]["actions"])

    monkeypatch.setattr(live_base, "construction_entity_states", survey)
    monkeypatch.setattr(feed, "_query", observe)
    monkeypatch.setattr(feed, "_submit", submit)

    def advance():
        return feed.ensure_science_feedstock(session.client, session.bridge, "nauvis", "player", "petroleum-gas", (0, 0))

    if expected_code is None:
        assert advance() == (-270.5, -108.5)
    else:
        with pytest.raises(feed.StuckError) as blocked:
            advance()
        assert blocked.value.code == expected_code

    assert surveys == [route_targets, tracked]
    expected_checks = ["crude-oil", "petroleum-gas"] if native_result else ["crude-oil"]
    assert physical_checks == expected_checks
    assert submissions == (route[-1:] if reconciled_state == "unplaced" else [])
    assert path.read_bytes() == saved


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
