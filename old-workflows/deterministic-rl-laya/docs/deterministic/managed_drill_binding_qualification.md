<!-- Path: docs/deterministic/managed_drill_binding_qualification.md | Purpose: Qualify native ownership continuity before introducing automatic retirement of bound drills. -->

# Managed drill ownership qualification

Controller A can run the probe against the campaign's exact Factorio executable and read-data directory. It uses a fresh save and a temporary mod directory. The isolated mod instruments the successful fresh-ghost branch of the production layout executor. The save then runs offline with `--benchmark`, with the probe retaining ghost references and receiving genuine construction-robot events. [Probe runner](../../tools/qualify_managed_drill_binding.py) · [Probe fixture](../../tests/fixtures/managed_drill_binding.lua)

```bash
.venv/bin/python tools/qualify_managed_drill_binding.py \
  --factorio /path/to/factorio/bin/x64/factorio \
  --read-data /path/to/factorio/data
```

The JSON records the engine version, layout executor SHA-256, ghost and built unit numbers, event tags, and native destruction callback ticks. Exit status `0` requires native unit continuity for the managed ghost and rejection of every foreign case. Exit status `1` means all expected bot builds and tags were observed but the tested identity proof failed. Exit status `2` means the probe could not gather those observations.

| Fixture | Required observation |
|---|---|
| New managed drill ghost | The normal placement branch tags it. A real robot builds it after the save reload. Its event carries the tag and its native unit matches the recorded source unit. |
| Pre-existing same-force ghost | The layout executor reports it already present and leaves it untagged. The bot build yields no ownership. |
| Tag copied to another pad | The event carries the copied tag but yields no ownership. |
| Original ghost deleted and tag copied onto a replacement at the same pad | The replacement has a different native ghost unit and yields no ownership even though tag and scope match. |

The Factorio 2.1.25 API documents a built entity, robot, and optional tags in `on_robot_built_entity`. It also documents save-lifetime unit numbers and notes that destruction callbacks may arrive at the end of the current or next tick. The fixture logs whether the original ghost is still visible at build time. Ownership qualification requires native identity continuity because a delayed callback and copied tags can leave position and tag agreement ambiguous. [Factorio 2.1.25 runtime API](https://lua-api.factorio.com/2.1.25/runtime-api.json)

After an affirmative identity result, qualify the retirement path separately in a disposable world. Persist the native built entity identity in mod-local storage and reload before the first retirement pass. Require the exact current entity, surface, force and prototype in the same engine operation that places the order. Exercise a bound expired drill alongside a same-force replacement at a previously bound coordinate and a bound unpowered drill with ore in its native mining area. Only the current expired unit may reach storage preflight. Full storage must defer it. With room, one native order should succeed. A repeat while marked should report pending without a second order. Verify disappearance by the bound identity, leaving the whole-mine caller's return count tied to verified legacy teardown.
