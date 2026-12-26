# Path: tests/test_chest_bridge_filter.py | Purpose: Fresh chest-to-chest bridges load only the routed ingredient from a shared source chest.

from __future__ import annotations

import json
from pathlib import Path

import pytest
from jsonschema import Draft7Validator

from orchestrator import construction_coverage, stage_transport
from orchestrator.construction_coverage import StuckError

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = json.loads((ROOT / "schemas" / "build_plan.schema.json").read_text(encoding="utf-8"))


def _chest_route(destination_is_belt: bool = False) -> list[dict]:
    return stage_transport._route_belt_actions(
        object(), "nauvis", "electronic-circuit", (0.5, 0.5), (10.5, 0.5), None,
        (0.5, 0.5), set(), "west", "east", "transport-belt", None,
        destination_is_belt, "east",
    )


def test_only_the_loading_inserter_of_a_chest_bridge_is_filtered() -> None:
    actions = _chest_route()
    filtered = [a for a in actions if "inserter_filter" in a]
    assert filtered == [actions[0]]
    assert actions[0]["entity"].endswith("inserter")
    assert actions[0]["position"] == {"x": 1.5, "y": 0.5}
    assert actions[0]["inserter_filter"] == "electronic-circuit"
    plan = {"phases": [{"name": "bridge", "actions": actions}]}
    assert not list(Draft7Validator(SCHEMA).iter_errors(plan))
    assert json.loads(json.dumps(plan))["phases"][0]["actions"][0]["inserter_filter"] == "electronic-circuit"


def test_chest_to_belt_route_is_unchanged() -> None:
    assert not any("inserter_filter" in a for a in _chest_route(destination_is_belt=True))


def test_schema_rejects_a_filter_on_a_non_inserter() -> None:
    action = {"action_type": "place_ghost", "entity": "steel-chest",
              "position": {"x": 0.5, "y": 0.5}, "inserter_filter": "electronic-circuit"}
    assert list(Draft7Validator(SCHEMA).iter_errors({"phases": [{"name": "p", "actions": [action]}]}))


class _Client:
    def __init__(self, capabilities: dict) -> None:
        self.capabilities = capabilities

    def command(self, text: str) -> str:
        assert text == "/layout_executor_capabilities"
        return json.dumps(self.capabilities)


def test_submit_fails_closed_without_the_executor_capability() -> None:
    plan = {"phases": [{"name": "bridge", "actions": [_chest_route()[0]]}]}
    client = _Client({"configuration_preconditions": 1, "loan_craft_baseline": 1})
    with pytest.raises(StuckError) as error:
        construction_coverage._submit(client, object(), "nauvis", plan, "bridge", lambda _m: None)
    assert error.value.code == "inserter_filter_unsupported"


@pytest.mark.lua
def test_ghost_filter_is_enabled_and_existing_filters_are_verified_without_mutation(tmp_path):
    from tests.test_configuration_preconditions import run_lua

    run_lua(tmp_path, """
local slots, loader, writes = {}, nil, 0
function surface.find_entities_filtered() return loader and {loader} or {} end
function surface.create_entity(params)
  assert(params.name == 'entity-ghost' and params.inner_name == 'fast-inserter')
  loader={valid=true, name=params.name, type=params.name, ghost_name=params.inner_name,
          position={x=2,y=0}, force=force, direction=0, filter_slot_count=5, use_filters=false}
  function loader.set_filter(i, name)
    writes=writes+1
    slots[i]={name=name,quality='normal',comparator='='}
  end
  function loader.get_filter(i) return slots[i] end
  return loader
end
payload.build_plan.phases[1].actions={{action_type='place_ghost',entity='fast-inserter',
    position={x=2,y=0},direction='north',inserter_filter='electronic-circuit'}}
execute()
assert(report.ok and report.placed_ghosts==1,report.error)
assert(loader.use_filters and loader.inserter_filter_mode=='whitelist')
assert(slots[1].name=='electronic-circuit')
execute()
assert(report.ok and report.already_present_ghosts==1)
loader.type='inserter'
loader.name='fast-inserter'
local function refuse()
  execute()
  assert(not report.ok and report.failed_placements==1, report.error)
  assert(writes==1)
end
loader.use_filters=false
refuse()
assert(not loader.use_filters)
loader.use_filters=true
slots[2]={name='medium-electric-pole',quality='normal',comparator='='}
refuse()
assert(slots[2].name=='medium-electric-pole')
slots[2]=nil
slots[1].quality='rare'
refuse()
slots[1].quality='normal'
slots[1].comparator='>'
refuse()
slots[1].comparator='='
loader.inserter_filter_mode='blacklist'
refuse()
loader.inserter_filter_mode='whitelist'
loader.direction=4
refuse()
assert(loader.direction==4)
loader.direction=0
execute()
assert(report.ok and writes==1)
""")


def test_filter_is_present_on_first_ghost_submission(monkeypatch):
    cc = construction_coverage
    plan = {"surface": "nauvis", "force": "player",
            "phases": [{"name": "bridge", "actions": _chest_route()}]}
    client = _Client({"configuration_preconditions": 1, "inserter_filter": 1})
    monkeypatch.setattr(cc.live_base, "construction_entity_states",
                        lambda _c, _s, _f, targets: {t: "unplaced" for t in targets})
    for name in ("clear_plan_clutter", "relocate_obstructing_poles", "assert_affordable"):
        monkeypatch.setattr(cc, name, lambda *a, **kw: None)

    class Captured(Exception):
        pass

    class Bridge:
        def build_layout(self, _auth, actual):
            loader, unloader, *_ = actual["phases"][0]["actions"]
            assert loader["action_type"] == "place_ghost"
            assert loader["inserter_filter"] == "electronic-circuit"
            assert "inserter_filter" not in unloader
            raise Captured

    with pytest.raises(Captured):
        cc._submit(client, Bridge(), "nauvis", plan, "bridge", lambda _m: None)
