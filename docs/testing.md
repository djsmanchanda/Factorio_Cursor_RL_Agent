<!-- Path: docs/testing.md | Purpose: Run the active Forge suite without launching Factorio. -->
# Forge checks

Use Python 3.13 with the root `requirements.txt`, Git, Bash, Node 22, rsync and Lua (CI uses Lua 5.4 with `lua` and `luac5.4`). From the root with the project environment active, run

```sh
python -m pytest -m fast
find forge tests -name '*.lua' -print0 | xargs -0 -n1 luac5.4 -p
```

In a linked checkout use `scripts/project_pytest.sh -m fast`. It finds the main checkout's project interpreter when this checkout has no local environment. For a focused run, add the desired test path.

The fast gate includes offline Forge scenarios, Operations simulations and repository checks. Mark every test requiring a private engine or worker with `pytest.mark.slow`. Only run those with authorization and [Forge Operations](../forge/OPERATIONS.md). Unfiltered pytest includes slow tests.

After drawing changes, check an existing drawing with `python forge/check_plan.py PLAN.json`. A static drawing check cannot establish game progress. See the [belt guide](../forge/belt/README.md) for further validation.

[Archived suites](../old-workflows/README.md) have their own discovery rules and requirements.
