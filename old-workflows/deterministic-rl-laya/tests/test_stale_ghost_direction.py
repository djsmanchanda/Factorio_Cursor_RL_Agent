# Path: tests/test_stale_ghost_direction.py | Purpose: Verify stale-ghost recovery preserves exact standard transport-belt direction and safely skips unknown or complex belts.

from __future__ import annotations

from unittest.mock import patch

import pytest

from orchestrator import autonomous_builder as ab
from orchestrator import live_base

pytestmark = pytest.mark.deterministic


class _RecordingClient:
    def __init__(self, responses: list[str] | str = "") -> None:
        self.commands: list[str] = []
        self._responses = [responses] if isinstance(responses, str) else list(responses)

    def command(self, cmd: str) -> str:
        self.commands.append(cmd)
        if not self._responses:
            return ""
        return self._responses.pop(0) if len(self._responses) > 1 else self._responses[0]


POINT = (18.5, -20.5)
BELT = {"entity": "transport-belt", "position": POINT, "direction": "south"}


def rebuild():
    return ab._rebuild_stale_ghost(None, None, "nauvis", "player", ((18, -21), (19, -20)), lambda _: None)


@pytest.fixture
def recovery():
    with (
        patch.object(live_base, "ghost_blockages", return_value=[BELT]) as scan,
        patch.object(live_base, "remove_ghost_at", return_value=live_base.GhostRemovalResult(True, True)) as remove,
        patch.object(ab, "_submit", return_value={"succeeded_placements": 1}) as submit,
    ):
        yield scan, remove, submit


@pytest.mark.parametrize("entity,kind,observed,expected", [
    ("transport-belt", "transport-belt", "south", "south"),  # W9 iron feed
    ("fast-transport-belt", None, 0, "north"),
    ("express-transport-belt", None, 4, "east"),
    ("turbo-transport-belt", None, 8, "south"),
    ("custom-tier-belt", "transport-belt", 12, "west"),
    ("medium-electric-pole", "electric-pole", "north", None),
])
def test_rebuild_uses_same_heading_for_removal_and_replacement(recovery, entity, kind, observed, expected):
    scan, remove, submit = recovery
    scan.return_value = [dict(BELT, entity=entity, ghost_type=kind, direction=observed)]
    assert rebuild()
    heading = {"direction": expected} if expected else {}
    remove.assert_called_once_with(None, "nauvis", "player", entity, POINT, **heading)
    assert submit.call_args.args[3]["phases"][0]["actions"] == [
        {"action_type": "place_ghost", "entity": entity, "position": {"x": POINT[0], "y": POINT[1]}, **heading}
    ]


@pytest.mark.parametrize("ghost", [
    {"entity": "fast-transport-belt", "position": POINT},
    *(dict(BELT, direction=d) for d in (None, False, 0.0, 2, "northeast", "-")),
    *(dict(BELT, entity=n) for n in ("underground-belt", "fast-splitter", "express-loader", "linked-belt")),
    dict(BELT, entity="custom", ghost_type="loader-1x1"),
])
def test_unsafe_rebuild_leaves_ghost_alone(recovery, ghost):
    scan, remove, submit = recovery
    scan.return_value = [ghost]
    assert not rebuild()
    remove.assert_not_called()
    submit.assert_not_called()


def test_removal_race_or_failure_never_submits(recovery):
    _, remove, submit = recovery
    remove.return_value = live_base.GhostRemovalResult(False, True)
    assert rebuild()
    remove.return_value = live_base.GhostRemovalResult(True, False)
    with pytest.raises(ab.StuckError) as error:
        rebuild()
    assert error.value.code == "stale_ghost_removal_failed"
    assert error.value.details["direction"] == "south"
    submit.assert_not_called()


def test_failed_placement_only_resolves_if_ghost_disappears(recovery):
    scan, _, submit = recovery
    submit.return_value = {"succeeded_placements": 0}
    with pytest.raises(ab.StuckError) as error:
        rebuild()
    assert error.value.code == "stale_ghost_rebuild_failed"
    scan.side_effect = [[BELT], []]
    assert rebuild()


def test_bring_stage_up_does_not_claim_rebuild_when_belt_skipped():
    """Skipping an unsafe belt must not falsely report stale_ghost_construction_failed."""
    ghost = {
        "entity": "transport-belt",
        "position": (18.5, -20.5),
        "reason": "pending",
        "ghost_type": "transport-belt",
    }
    messages: list[str] = []
    with (
        patch.object(ab, "extend_roboport_coverage"),
        patch.object(ab, "ensure_logistic_coverage"),
        patch.object(ab, "_wait_for_ghosts", return_value=1),
        patch.object(ab, "_diagnose_blockage", return_value=None),
        patch.object(ab, "consume_remediation"),
        patch.object(ab, "consume_diagnosis"),
        patch.object(live_base, "ghost_blockages", return_value=[ghost]),
        patch.object(live_base, "remove_ghost_at", side_effect=AssertionError("must not remove")),
        patch.object(ab, "_submit", side_effect=AssertionError("must not submit")),
    ):
        with pytest.raises(ab.StuckError) as exc_info:
            ab.bring_stage_up(
                object(), object(), "nauvis", "player", "unrelated_stage",
                (18.5, -20.5), ((10.0, -30.0), (25.0, -15.0)),
                (18.0, -20.0), [], messages.append, rounds=1, interval=1.0,
            )

    assert exc_info.value.code != "stale_ghost_construction_failed"
    assert "remove-and-resubmit" not in str(exc_info.value)


def test_ghost_blockages_parses_direction_ghost_type_and_legacy_records():
    raw = ";".join([
        "18.500000|-20.500000|transport-belt|pending|1|10|8|transport-belt|1|50|1|-|1|2|1|south|transport-belt",
        "19.500000|-20.500000|fast-transport-belt|pending|1|10|8|fast-transport-belt|1|50|1|-|1|-|-|north|transport-belt",
        "20.500000|-20.500000|transport-belt|pending|1|10|8|transport-belt|1|50|1|-|1|-|-|-|transport-belt",
        "21.500000|-20.500000|medium-electric-pole|pending|1|10|8|medium-electric-pole|1|50|1|-|1|3|2",
    ])
    client = _RecordingClient(raw)
    records = live_base.ghost_blockages(
        client, "nauvis", "player", ((10.0, -30.0), (25.0, -15.0)), include_assignments=True,
    )

    assert len(records) == 4
    assert records[0]["direction"] == "south"
    assert records[0]["ghost_type"] == "transport-belt"
    assert records[0]["assigned_bots"] == 2
    assert records[0]["items_in_transit"] == 1
    assert records[1]["direction"] == "north"
    assert records[1]["ghost_type"] == "transport-belt"
    assert "direction" not in records[2]
    assert records[2]["ghost_type"] == "transport-belt"
    assert "direction" not in records[3]
    assert records[3]["assigned_bots"] == 3
    assert records[3]["items_in_transit"] == 2


def test_remove_ghost_at_rejects_invalid_direction():
    client = _RecordingClient("REMOVED")
    with pytest.raises(ValueError, match="unsupported ghost direction"):
        live_base.remove_ghost_at(
            client, "nauvis", "player", "transport-belt", (18.5, -20.5),
            direction="northeast",
        )
    assert client.commands == []


@pytest.mark.lua
def test_live_base_ghost_blockages_and_remove_ghost_at_lua_behavior():
    """Behavioral Lua check: north=0, south=8, unknown direction, ghost_type, and exact removal."""
    lupa = pytest.importorskip("lupa")
    lua = lupa.LuaRuntime(unpack_returned_tuples=True)

    probe_client = _RecordingClient("")
    live_base.ghost_blockages(probe_client, "nauvis", "player", ((10.0, -30.0), (25.0, -15.0)))
    blockages_lua = probe_client.commands[0].removeprefix("/sc ")

    rm_south_client = _RecordingClient("REMOVED")
    live_base.remove_ghost_at(
        rm_south_client, "nauvis", "player", "transport-belt", (18.5, -20.5), direction="south",
    )
    rm_south_lua = rm_south_client.commands[0].removeprefix("/sc ")

    rm_north_client = _RecordingClient("REMOVED")
    live_base.remove_ghost_at(
        rm_north_client, "nauvis", "player", "transport-belt", (19.5, -20.5), direction="north",
    )
    rm_north_lua = rm_north_client.commands[0].removeprefix("/sc ")

    rm_any_client = _RecordingClient("REMOVED")
    live_base.remove_ghost_at(
        rm_any_client, "nauvis", "player", "medium-electric-pole", (21.5, -20.5),
    )
    rm_any_lua = rm_any_client.commands[0].removeprefix("/sc ")

    lua.execute(
        r"""
        out = nil
        rcon = {print = function(v) out = v end}
        defines = {
            direction = {north = 0, east = 4, south = 8, west = 12},
            build_check_type = {ghost_revive = 1},
        }
        ghosts = {}
        local function make_ghost(name, gtype, x, y, direction)
            local g = {
                valid = true,
                type = 'entity-ghost',
                ghost_name = name,
                ghost_type = gtype,
                position = {x = x, y = y},
                direction = direction,
                ghost_prototype = {items_to_place_this = {{name = name, count = 1}}},
            }
            g.destroy = function()
                for i, item in ipairs(ghosts) do
                    if item == g then
                        table.remove(ghosts, i)
                        g.valid = false
                        return true
                    end
                end
                return false
            end
            return g
        end
        ghosts = {
            make_ghost('transport-belt', 'transport-belt', 18.5, -20.5, defines.direction.south),
            make_ghost('transport-belt', 'transport-belt', 19.5, -20.5, defines.direction.north),
            make_ghost('fast-transport-belt', 'transport-belt', 20.5, -20.5, 2),
            make_ghost('medium-electric-pole', 'electric-pole', 21.5, -20.5, defines.direction.north),
        }
        local net = {
            network_id = 7,
            all_construction_robots = 10,
            available_construction_robots = 10,
            get_item_count = function() return 50 end,
        }
        game = {
            forces = {player = {}},
            surfaces = {
                nauvis = {
                    can_place_entity = function() return true end,
                    find_logistic_networks_by_construction_area = function() return {net} end,
                    find_entities_filtered = function(opts)
                        local found = {}
                        for _, g in ipairs(ghosts) do
                            local ok = true
                            if opts.type and g.type ~= opts.type then ok = false end
                            if opts.ghost_name and g.ghost_name ~= opts.ghost_name then ok = false end
                            if opts.position and opts.radius then
                                local dx = g.position.x - opts.position[1]
                                local dy = g.position.y - opts.position[2]
                                if (dx * dx + dy * dy) > (opts.radius * opts.radius) then ok = false end
                            end
                            if ok then found[#found + 1] = g end
                        end
                        return found
                    end,
                },
            },
        }
        """
    )

    lua.execute(blockages_lua)
    parsed = live_base.ghost_blockages(
        _RecordingClient(lua.globals().out), "nauvis", "player",
    )
    by_pos = {rec["position"]: rec for rec in parsed}
    assert by_pos[(18.5, -20.5)]["direction"] == "south"
    assert by_pos[(18.5, -20.5)]["ghost_type"] == "transport-belt"
    assert by_pos[(19.5, -20.5)]["direction"] == "north"
    assert by_pos[(19.5, -20.5)]["ghost_type"] == "transport-belt"
    assert "direction" not in by_pos[(20.5, -20.5)]
    assert by_pos[(20.5, -20.5)]["ghost_type"] == "transport-belt"
    assert by_pos[(21.5, -20.5)]["direction"] == "north"
    assert by_pos[(21.5, -20.5)]["ghost_type"] == "electric-pole"

    # Mismatched direction at (18.5, -20.5) must NOT remove the south belt.
    rm_wrong_dir_client = _RecordingClient("MISSING")
    live_base.remove_ghost_at(
        rm_wrong_dir_client, "nauvis", "player", "transport-belt", (18.5, -20.5), direction="north",
    )
    lua.execute(rm_wrong_dir_client.commands[0].removeprefix("/sc "))
    assert lua.globals().out == "MISSING"
    assert len(list(lua.globals().ghosts.values())) == 4

    # Exact south direction removes (18.5, -20.5).
    lua.execute(rm_south_lua)
    assert lua.globals().out == "REMOVED"
    assert len(list(lua.globals().ghosts.values())) == 3

    # Exact north=0 direction removes (19.5, -20.5).
    lua.execute(rm_north_lua)
    assert lua.globals().out == "REMOVED"
    assert len(list(lua.globals().ghosts.values())) == 2

    # Non-belt removal without direction still removes (21.5, -20.5).
    lua.execute(rm_any_lua)
    assert lua.globals().out == "REMOVED"
    assert len(list(lua.globals().ghosts.values())) == 1
