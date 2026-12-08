# Path: tests/test_wave19_power_operations.py | Purpose: Replay selected power work through the disposable operation session.

from collections import Counter
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab, bootstrap_steam_power as steam
from orchestrator import construction_coverage as cc, live_base, stage_chemical
from orchestrator.operation_invocations import Invocations
from orchestrator.operation_session import DeterministicSession
from orchestrator.parts_mall import MaterialShortage
from tests.test_actionable_construction_wait import ConstructionReplay
from training.laya_guided_policy import GuidedPolicy
from training.laya_ops_runner import shortages

pytestmark = pytest.mark.deterministic

MEDIUM = "medium-electric-pole"
SOURCE = (0.5, 0.5)
CONSUMER = (40.5, 0.5)


@pytest.fixture
def power_session(monkeypatch, tmp_path):
    replay = ConstructionReplay(monkeypatch)
    replay.covered = True
    replay.stock.clear()
    session = DeterministicSession.__new__(DeterministicSession)
    session.client, session.bridge, session.emit = replay.client, replay.bridge, lambda _: None
    session.reference_point = SOURCE
    session.bridge.script_output = tmp_path
    session.bridge.episode_id = "wave19-power"
    session.invocations = session.bridge.operation_invocations = Invocations(tmp_path, "wave19-power")
    session._maintain_mall = lambda: None
    monkeypatch.setattr(cc, "_PENDING_POWER_BRIDGES", {})
    return session, replay


def _select(session, family, machine, grid):
    # Exercise the normal policy/dispatch contract with an explicit candidate.
    # The production runner's catalog is outside the operation-session boundary.
    position = machine["position"]
    option = {"option_id": "fixture", "family": family, "need_id": "power", "summary": family,
              "params": position, "features": {**grid, "machine_grid": machine["grid"]}}
    wait = {"option_id": "wait.180", "family": "wait", "need_id": "wait", "summary": "wait"}
    choice = GuidedPolicy(seed=1).choose({}, {"options": [option, wait]})
    assert choice["option_id"] == option["option_id"]
    assert choice["rules"] == []
    assert [row["weight"] for row in choice["distribution"]] == [1, 1]
    return session.run(option["family"], **option["params"])


def test_power_grid_anchor_uses_exact_connection(monkeypatch):
    lupa = pytest.importorskip("lupa")
    lua = lupa.LuaRuntime()
    lua.execute("""
        local machine={electric_network_id=9}
        local poles={
            {electric_network_id=1, position={x=41.5,y=0.5}, name="substation"},
            {electric_network_id=9, position={x=44.5,y=1.5}, name="small-electric-pole"},
            {electric_network_id=9, position={x=46.5,y=1.5}, name="small-electric-pole"},
        }
        local surface={find_entities_filtered=function(spec)
            if spec.type=="electric-pole" then return poles end
            assert(spec.position[1]==40.5 and spec.position[2]==0.5)
            return {machine}
        end}
        function disconnect() machine.electric_network_id=nil end
        game={surfaces={nauvis=surface}, forces={player={}}}
        rcon={print=function(s) reply=s end}
    """)

    def command(_client, query):
        lua.execute(query)
        return lua.globals().reply

    monkeypatch.setattr(live_base, "run_silent_command", command)
    assert cc.power_grid_anchor(object(), "nauvis", "player", CONSUMER) == ((44.5, 1.5), "small-electric-pole")
    lua.globals().disconnect()
    assert cc.power_grid_anchor(object(), "nauvis", "player", CONSUMER) is None


@pytest.mark.parametrize("local_pole", [None, (40.5, 2.5)], ids=["unwired", "dead_grid"])
def test_power_bridge_advances_only_funded_hops(power_session, monkeypatch, local_pole):
    session, replay = power_session
    x, y = CONSUMER
    machine = {"position": {"x": x, "y": y}, "grid": "9" if local_pole else None}
    endpoint = local_pole or CONSUMER
    monkeypatch.setattr(live_base, "nearest_powered_pole", lambda *_a, **_k: (SOURCE, MEDIUM))
    monkeypatch.setattr(live_base, "entity_at", lambda *_a: {
        "name": MEDIUM if local_pole else "assembling-machine-2",
    })
    monkeypatch.setattr(cc.resource_patches, "box_has_reserved_patch", lambda *_a, **_k: True)
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *_a, **_k: {(40, 0)})

    def installed():
        return [pos for (_name, pos), state in replay.states.items() if state == "installed"]

    def wired_pole():
        if local_pole:
            return local_pole
        return next((pos for pos in installed()
                     if max(abs(x - pos[0]), abs(y - pos[1])) < 4.5), None)

    def anchor(_client, _surface, _force, _pos):
        pole = wired_pole()
        return (pole, MEDIUM) if pole else None

    def pole_network(_client, _surface, pos):
        if pos == local_pole:
            return 1 if any(cc.distance(pos, p) <= 9 for p in installed()) else 9
        return 1 if pos in installed() or pos == SOURCE else None

    monkeypatch.setattr(cc, "power_grid_anchor", anchor)
    monkeypatch.setattr(live_base, "pole_network_id", pole_network)
    monkeypatch.setattr(live_base, "network_generation_kw", lambda c, s, f, p: (
        500 if pole_network(c, s, wired_pole() if p == CONSUMER and wired_pole() else p) == 1 else 0
    ))
    monkeypatch.setattr(ab, "_top_up_solar_generation", lambda *_a, **_k: pytest.fail("bridge attempted generation"))
    grid = {"has_generation": False, "available_generation_w": 0, "requested_load_w": 1000}
    dry = _select(session, "power_bridge", machine, grid)
    assert dry["code"] == "material_shortage"
    assert shortages([dry]) == {MEDIUM: 1}
    assert dry["details"]["remaining_bridge_bill"][MEDIUM] > 2
    assert not replay.placements

    replay.stock[MEDIUM] = 2
    prefix = _select(session, "power_bridge", machine, grid)
    assert prefix["code"] == "material_shortage"
    assert shortages([prefix]) == {MEDIUM: 1}
    frontier = tuple(prefix["details"]["powered_frontier"])
    assert frontier in installed() and len(replay.placements) == 2
    assert prefix["details"]["consumer_position"] == list(CONSUMER)
    assert prefix["details"]["bridge_endpoint"] == list(endpoint)
    assert replay.stock[MEDIUM] == 0
    assert wired_pole() is None or pole_network(session.client, "nauvis", wired_pole()) == 9

    # Leave the original bill unaffordable and offer one more connected hop.
    replay.stock[MEDIUM] = 1
    second = _select(session, "power_bridge", machine, grid)
    assert second["code"] == "material_shortage"
    new_frontier = tuple(second["details"]["powered_frontier"])
    assert new_frontier != frontier and cc.distance(frontier, new_frontier) <= 9
    assert len(replay.placements) == 3 and set(replay.placements.values()) == {1}

    replay.stock[MEDIUM] = second["details"]["remaining_bridge_bill"][MEDIUM]
    done = _select(session, "power_bridge", machine, grid)
    assert done["ok"] and done["code"] == "done", done
    assert done["details"]["powered_pole"] == list(wired_pole())


@pytest.fixture
def steam_site(power_session, monkeypatch):
    session, replay = power_session
    site = {"position": (81.5, 8.5), "direction": "west", "resource": "water", "output": (82, 8)}
    route = [{"action_type": "place_ghost", "entity": "transport-belt",
              "position": {"x": 70.5, "y": 15.5}, "direction": "east"}]
    monkeypatch.setattr(steam, "power_grid_anchor", lambda *_: (SOURCE, MEDIUM))
    monkeypatch.setattr(live_base, "network_generation_kw", lambda *_: 10000)
    monkeypatch.setattr(live_base, "network_firm_generation_kw", lambda *_: 10000)
    monkeypatch.setattr(steam, "recent_consumption_kw", lambda *_: 9000)
    monkeypatch.setattr(stage_chemical, "ensure_coal_mine", lambda *_: (70.5, 15.5))
    monkeypatch.setattr(steam.chemical_survey, "nearest_offshore_pump_site", lambda *_a, **_k: site)
    monkeypatch.setattr(steam, "preflight_ingredient_transport", lambda *_a, **_k: (route, "transport-belt"))
    monkeypatch.setattr(ab, "_ensure_plan_construction_coverage", lambda *_a, **_k: None)
    return session, replay, site


def _select_steam(session):
    grid = {"has_generation": True, "available_generation_w": 10000000,
            "requested_load_w": 11250000, "satisfaction": 0.89}
    return _select(session, "bootstrap_steam", {"position": {"x": 5.5, "y": 3.5}, "grid": "1"}, grid)


def test_steam_funding_wait_resumes_same_minimum_unit(steam_site, monkeypatch):
    session, replay, site = steam_site
    steam_grid = [2]
    monkeypatch.setattr(live_base, "pole_network_id", lambda _c, _s, pos: 1 if pos == SOURCE else steam_grid[0])
    shortage = _select_steam(session)
    assert shortage["code"] == "material_shortage"
    details = shortage["details"]
    assert details["required"]["boiler"] == 1
    assert details["required"]["steam-engine"] == 2
    assert details["coal_source"] == [70.5, 15.5]
    assert details["water_source"] == list(site["position"])
    assert details["deficit_kw"] == 1250
    assert not replay.placements

    replay.stock.update(details["required"])
    pending = _select_steam(session)
    assert pending["code"] == "infrastructure_construction_wait"
    placed = Counter()
    for name, pos in replay.placements:
        placed[name] += replay.placements[name, pos]
    assert placed == Counter(details["required"])

    def connected(*_args, powered_anchor, top_up_generation):
        assert powered_anchor == (SOURCE, MEDIUM)
        assert not top_up_generation
        return True

    monkeypatch.setattr(steam, "extend_power", connected)
    monkeypatch.setattr(steam, "engines_ready", lambda *_: True)
    replay.advance(3)
    assert _select_steam(session)["code"] == "power_bridge_anchor_wait"
    steam_grid[0] = 1
    assert _select_steam(session)["ok"]
    assert _select_steam(session)["code"] == "bootstrap_steam_unit_active"
    assert set(replay.placements.values()) == {1}


@pytest.mark.parametrize(("blocker", "code", "prerequisite"), [
    ("grid", "bootstrap_steam_grid_required", "a joined, generating grid"),
    ("load", "bootstrap_steam_no_deficit", "a measured generation deficit"),
    ("coal", "bootstrap_steam_coal_wait", "a serviced coal mine"),
    ("water", "bootstrap_steam_water_unavailable", "a legal east/west shoreline for water"),
    ("approach", "bootstrap_steam_coal_route_unavailable", "a clear coal belt approach"),
])
def test_steam_reports_the_missing_prerequisite(steam_site, monkeypatch, blocker, code, prerequisite):
    session, replay, _site = steam_site
    module, function, value = {
        "grid": (steam, "power_grid_anchor", None),
        "load": (steam, "recent_consumption_kw", 7000),
        "coal": (stage_chemical, "ensure_coal_mine", None),
        "water": (steam.chemical_survey, "nearest_offshore_pump_site", None),
        "approach": (steam, "preflight_ingredient_transport", None),
    }[blocker]
    monkeypatch.setattr(module, function, lambda *_a, **_k: value)
    result = _select_steam(session)
    assert not result["ok"] and result["code"] == code
    assert result["details"]["prerequisite"] == prerequisite
    assert not replay.placements


def test_steam_retains_occupied_approach_evidence(steam_site, monkeypatch):
    session, replay, _site = steam_site
    blocker = {"reason": "exact_position_occupied_by_different_entity",
               "entity": "pipe", "position": {"x": 83.5, "y": 8.5}}

    def occupied(*_args, **_kwargs):
        raise cc.StuckError("steam approach is occupied", code="infrastructure_collision",
                            details={"blockers": [blocker]})

    monkeypatch.setattr(ab, "_submit", occupied)
    result = _select_steam(session)
    assert result["code"] == "infrastructure_collision"
    assert result["details"]["prerequisite"] == "unoccupied steam approach"
    assert result["details"]["blockers"] == [blocker]
    assert not replay.placements
