# Path: tests/conftest.py | Purpose: Keep engine cases out of the offline gate.
import pytest


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(items):
    for item in items:
        if item.get_closest_marker("slow") is None:
            item.add_marker(pytest.mark.fast)
        elif item.get_closest_marker("fast"):
            raise pytest.UsageError(f"Engine test cannot run in the fast gate: {item.nodeid}")
        if item.path.name.endswith("_lua.py"):
            item.add_marker(pytest.mark.lua)
        if item.get_closest_marker("lua"):
            item.add_marker(pytest.mark.integration)
