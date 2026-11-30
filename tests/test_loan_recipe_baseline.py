# Path: tests/test_loan_recipe_baseline.py | Purpose: Replay a recipe loan through the runner and Lua layout command.

from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as builder, construction_coverage
from orchestrator.mall_bootstrap import MallBootstrapLoan
from tests.test_mall_bootstrap import SCHEMA

pytestmark = [pytest.mark.deterministic, pytest.mark.lua]


@pytest.fixture
def loan_world(monkeypatch):
    lua = pytest.importorskip("lupa").LuaRuntime()
    root = Path(__file__).resolve().parents[1]
    lua.globals().mod_path = str(root / "factorio_mod")
    lua.execute("""
        package.path = mod_path .. '/?.lua;' .. package.path
        local sections = { sections = {} }
        function sections.add_section()
            local slots = {}
            local section = { valid = true, filters_count = 0 }
            function section.set_slot(i, slot)
                slots[i] = slot
                section.filters_count = math.max(i, section.filters_count)
            end
            function section.clear_slot(i) slots[i] = nil end
            function section.get_slot(i) return slots[i] end
            table.insert(sections.sections, section)
            return section
        end
        local donor = sections.add_section()
        donor.group = 'mall:inserter:left'
        donor.set_slot(1, {value='iron-plate', min=1})
        local force = {name='player'}
        local behavior = {circuit_enable_disable=false}
        local inventory = {supports_bar=function() return true end, set_bar=function() end,
            get_bar=function() return 1 end}
        machine = { valid=true, name='assembling-machine-1', type='assembling-machine', unit_number=1,
            force=force, position={x=33.5,y=57.5}, products_finished=149, recipe='inserter',
            bounding_box={left_top={x=32,y=56},right_bottom={x=35,y=59}} }
        function machine.get_recipe() return machine.recipe and {name=machine.recipe} end
        function machine.set_recipe(recipe) machine.recipe = recipe end
        function machine.get_control_behavior() return behavior end
        machine.get_or_create_control_behavior = machine.get_control_behavior
        local requester = { valid=true, name='requester-chest', position={x=36.5,y=57.5}, unit_number=2,
            get_logistic_sections=function() return sections end, get_inventory=function() return inventory end }
        local provider = { valid=true, name='passive-provider-chest', position={x=36.5,y=56.5}, unit_number=3,
            get_inventory=function() return inventory end }
        local function find_exact_entity(_, _, name, position)
            for _, entity in ipairs({machine, requester, provider}) do
                if entity.name == name and entity.position.x == position.x
                    and entity.position.y == position.y then return entity end
            end
        end
        local surface = {find_entities_filtered=function(q)
            return {q.name and find_exact_entity(nil, nil, q.name, q.position) or nil}
        end}
        machine.surface = surface
        package.preload.sandbox_shared = function() return {
            get_or_create_sandbox_surface=function() return surface end,
            get_or_create_planner_force=function() return force end,
            find_exact_entity=find_exact_entity,
        } end
        defines = {direction={}, inventory={chest=1}}
        prototypes = {entity={}}
        game = {tick=537787}
        storage = {}
        local registered = {}
        commands = {add_command=function(name, _, fn) registered[name]=fn end}
        local response
        rcon = {print=function(msg) response=msg end}
        function capabilities()
            registered.layout_executor_capabilities()
            return response
        end
        local payload, report
        helpers = {
            json_to_table=function() return payload end,
            table_to_json=function(value) report=value; return '{}' end,
            write_file=function() end,
        }
        function apply(authorization, plan)
            payload = {authorization=authorization, build_plan=plan}
            registered.build_layout_plan({parameter='{}'})
            return report
        end
        function loan_groups()
            local groups = {}
            for _, section in ipairs(sections.sections) do
                if section.group:find('mall-bootstrap:', 1, true) == 1 then
                    local state = section.get_slot(1) and 'active' or 'releasing'
                    table.insert(groups, section.group .. '|36.5|57.5|assembling-machine-1,'
                        .. (machine.recipe or '-') .. ',1|-|' .. state .. '|2')
                end
            end
            return table.concat(groups, ';')
        end
    """)
    lua.execute((root / "factorio_mod" / "layout_executor.lua").read_text())
    native = lua.globals()
    loan = MallBootstrapLoan(
        "inserter", "advanced-circuit", 11, "left", (36.5, 57.5), "inserter", proposed=True,
    )
    stock = {"advanced-circuit": 9, "plastic-bar": 10, "electronic-circuit": 10, "copper-cable": 20}
    messages = []
    monkeypatch.setattr(builder, "_bootstrap_loan_stock", lambda *_: (stock, stock))
    monkeypatch.setattr(builder, "_session_lever", lambda *_: False)
    monkeypatch.setattr(builder, "_missing_chemical_ladder_predecessor", lambda *_: None)
    monkeypatch.setattr(builder, "_AC_BOOTSTRAP_SEED_DELIVERED", False)
    monkeypatch.setattr(builder, "mall_slot_uses_shared_provider", lambda *_: True)
    monkeypatch.setattr(builder.live_base, "transferable_items", lambda *_: dict(stock))
    monkeypatch.setattr(builder.live_base, "run_silent_command",
                        lambda _, lua_code: native.loan_groups() if "local function machine_at" in lua_code else "")
    monkeypatch.setattr(builder.live_base, "progress_counters", lambda *_: {
        loan.machine_position: native.machine.products_finished * 1000,
    })
    client = SimpleNamespace(command=lambda *_: native.capabilities())
    monkeypatch.setattr(construction_coverage, "active_material_ledger", lambda: None)
    plans = []
    dispatch = SimpleNamespace(counter=153)

    def build_layout(authorization, plan):
        SCHEMA.validate(plan)
        plans.append(plan)
        if len(plans) == 1:
            # The previous recipe completes four crafts while the command is in transit.
            native.machine.products_finished = dispatch.counter
            native.game.tick = 538667
        report = native.apply(lua.table_from(authorization, recursive=True), lua.table_from(plan, recursive=True))
        result = dict(report)
        if report.placement_failures:
            result["placement_failures"] = [dict(row) for row in report.placement_failures.values()]
        return result

    bridge = SimpleNamespace(build_layout=build_layout)

    def start():
        builder._submit_bootstrap_loan(client, bridge, "nauvis", "player", loan, messages.append)

    def active():
        return builder.active_bootstrap_loans(client, "nauvis", "player")

    def maintain():
        builder.release_finished_bootstrap_loans(client, bridge, "nauvis", "player", (0, 0), messages.append)

    return SimpleNamespace(start=start, active=active, maintain=maintain, dispatch=dispatch,
                           lua=lua, native=native, plans=plans, stock=stock, client=client,
                           build_layout=build_layout)


def test_late_old_recipe_crafts_do_not_complete_a_borrowed_seed(loan_world):
    world = loan_world
    world.start()
    assert world.native.machine.recipe == "advanced-circuit"
    world.native.game.tick += 190  # No new recipe craft fits in the observed interval.
    world.maintain()
    assert len(world.plans) == 1
    (active,) = world.active()
    assert (active.step_baseline_finished, active.step_required_crafts) == (153, 2)

    world.native.game.tick += 720
    world.native.machine.products_finished += 1
    # An identical dispatch following a lost receipt must preserve the first
    # baseline, including after a craft has finished and the runner restarts.
    report = world.build_layout({"approved_actions": ["place_core_infrastructure"]}, world.plans[0])
    assert report["ok"]
    assert world.active() == (active,)
    world.native.game.tick += 720
    world.native.machine.products_finished += 1
    world.stock["advanced-circuit"] = 11
    world.maintain()
    assert world.native.machine.recipe == "inserter"
    assert world.active() == ()


@pytest.mark.parametrize("counter", [None, "153", 148, 153.5, float("nan")])
def test_unverified_native_counter_leaves_donor_untouched(loan_world, counter):
    loan_world.dispatch.counter = counter
    with pytest.raises(builder.StuckError, match="loan_baseline_unavailable"):
        loan_world.start()
    assert loan_world.native.machine.recipe == "inserter"
    assert loan_world.active() == ()


def test_failed_recipe_change_does_not_publish_a_loan(loan_world):
    loan_world.lua.execute("machine.set_recipe = function() error('injected recipe failure') end")
    with pytest.raises(builder.StuckError, match="recipe_set_failed"):
        loan_world.start()
    assert loan_world.native.machine.recipe == "inserter"
    assert loan_world.active() == ()


def test_stale_executor_cannot_apply_an_unstamped_loan(loan_world):
    loan_world.client.command = lambda *_: '{"configuration_preconditions":1}'
    with pytest.raises(builder.StuckError, match="executor must support native loan craft baselines"):
        loan_world.start()
    assert loan_world.plans == []
