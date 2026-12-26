# Path: tests/test_trunk_surface_handoff.py | Purpose: _verify_flow accepts an underground output feeding the next input on the surface, fail-closed otherwise.
from __future__ import annotations

import json

import pytest

from orchestrator import foundation_plate_trunks as trunks
from orchestrator import live_base

pytestmark = pytest.mark.deterministic

EAST, NORTH = 4, 0
# Fake engine: entities keyed by "x,y"; neighbours wired by key after creation.
PRELUDE = """
ENT={}
local function mk(key,t,role,dir)
  ENT[key]={type=t,belt_to_ground_type=role,direction=dir,belt_neighbours={inputs={}},
    to_be_deconstructed=function() return false end,
    get_transport_line=function() return {get_contents=function() return {} end} end}
end
local function feeds(a,b) table.insert(ENT[b].belt_neighbours.inputs, ENT[a]) end
local function pair(a,b) ENT[a].underground_belt_neighbour=ENT[b]; ENT[b].underground_belt_neighbour=ENT[a] end
OUT={}
rcon={print=function(s) table.insert(OUT,s) end}
game={forces=setmetatable({},{__index=function() return {} end}),
  surfaces=setmetatable({},{__index=function() return {find_entities_filtered=function(q)
    return {ENT[q.position[1]..','..q.position[2]]} end} end})}
"""


def _run(monkeypatch, world, edges):
    lupa = pytest.importorskip("lupa")
    lua = lupa.LuaRuntime()

    def to_table(value):
        return lua.table_from([to_table(v) for v in value]) if isinstance(value, list) else value

    lua.execute(PRELUDE + world)
    lua.globals().helpers = lua.table_from({"json_to_table": lambda text: to_table(json.loads(text))})

    def run(_client, script):
        lua.execute(script)
        return "".join(lua.globals().OUT.values())

    monkeypatch.setattr(live_base, "run_silent_command", run)
    return trunks._verify_flow(None, "nauvis", "player", "iron-plate", edges)


# Tunnel A (1,0)->(4,0), surface handoff (4,0)->(5,0), tunnel B (5,0)->(8,0).
CHAIN = """
mk('1,0','underground-belt','input',DIR_A) mk('4,0','underground-belt','output',DIR_A)
mk('5,0','underground-belt','input',DIR_B) mk('8,0','underground-belt','output',DIR_B)
pair('1,0','4,0') pair('5,0','8,0') feeds('4,0','5,0')
"""
EDGES = [[[1, 0], [4, 0]], [[4, 0], [5, 0]], [[5, 0], [8, 0]]]


def _chain(dir_b=EAST, extra=""):
    return CHAIN.replace("DIR_A", str(EAST)).replace("DIR_B", str(dir_b)) + extra


def test_adjacent_output_to_input_surface_handoff_verifies(monkeypatch):
    assert _run(monkeypatch, _chain(), EDGES)


def test_surface_handoff_requires_native_neighbour_link(monkeypatch):
    world = _chain().replace("feeds('4,0','5,0')", "")
    assert not _run(monkeypatch, world, EDGES)


def test_surface_handoff_rejects_foreign_input(monkeypatch):
    extra = "mk('5,1','transport-belt',nil,0) feeds('5,1','5,0')"
    assert not _run(monkeypatch, _chain(extra=extra), EDGES)


def test_surface_handoff_rejects_direction_mismatch(monkeypatch):
    assert not _run(monkeypatch, _chain(dir_b=NORTH), EDGES)


@pytest.mark.parametrize("edge", [[[4, 0], [8, 0]], [[1, 0], [5, 0]], [[5, 0], [1, 0]]])
def test_wrong_underground_roles_fail_closed(monkeypatch, edge):
    # output->output, input->input, input->foreign tunnel output... each must not verify.
    world = _chain() + "feeds('4,0','8,0') feeds('1,0','5,0') feeds('5,0','1,0')"
    assert not _run(monkeypatch, world, [edge])


def test_tunnel_keeps_exact_input_output_pairing(monkeypatch):
    # Input 1,0 is paired with 4,0, so claiming it tunnels to 8,0 must fail.
    assert not _run(monkeypatch, _chain(), [[[1, 0], [8, 0]]])
    assert _run(monkeypatch, _chain(), [[[1, 0], [4, 0]]])


def test_provider_return_requires_both_owned_inputs_and_no_third_feed(monkeypatch):
    world = """
    mk('0,0','transport-belt',nil,4) mk('1,0','transport-belt',nil,4)
    mk('1,1','transport-belt',nil,0) feeds('0,0','1,0')
    """
    edges = [[[0, 0], [1, 0], [1, 1]]]
    assert not _run(monkeypatch, world, edges)
    world += " feeds('1,1','1,0')"
    assert _run(monkeypatch, world, edges)
    assert not _run(monkeypatch, world + " mk('1,-1','transport-belt',nil,8) feeds('1,-1','1,0')", edges)
