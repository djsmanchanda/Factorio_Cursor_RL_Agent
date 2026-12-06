<!-- Path: verification/belt/README.md | Purpose: Run the Lean belt checker and compare its route predictions with Factorio. -->

# Belt route verification pilot

The standalone Lean checker accepts a certificate built from the Python
planner's placement actions, its claimed path, and the surveyed belts that
remain in the world. Lean proves that acceptance implies unique belt tiles
and a directed path from the declared source to the declared destination in the
modeled graph. [Proof](Main.lean)

The model covers one tier of cardinal transport belts and underground belts at
a time. It takes underground reach from the Factorio prototype. Each modeled
tunnel must have exactly one eligible partner at each end. Include every
same-tier endpoint in reach of either end, including off-path competitors,
and the actual surveyed direction of each reused belt. The checker covers the
graph of supplied belts. A complete survey, legal placement, construction, and
delivery remain assumptions or evidence from the engine. Treat a rejection as
a diagnostic, since the conservative pairing rule and narrow scope can reject
legal layouts. Mixed tiers, splitters, loaders, feeds through inserters, and
construction lifecycle are outside the pilot's scope.

## Run the fixtures

With Lean installed through elan, Lake uses the pinned toolchain. Run the
following from the repository root using the project's Python environment.

```sh
(cd verification/belt && lake build)
python -m verification.belt.replay \
  --checker verification/belt/.lake/build/bin/beltcheck \
  --evidence-dir data/verification/belt-lean-only
```

For the engine comparison, add a matching Factorio executable and data
directory. Use a fresh evidence directory on each run. Factorio 2.1.24 supports
the scenario test mode used here.

```sh
runtime="$HOME/.local/share/factorio-rl/runtime/factorio-2.1.24"
python -m verification.belt.replay \
  --checker verification/belt/.lake/build/bin/beltcheck \
  --factorio "$runtime/bin/x64/factorio" --read-data "$runtime/data" \
  --evidence-dir data/verification/belt-native
```

The native fixture uses temporary write data and a separate mod directory. It
directly places test belts, compares each claimed edge with the engine's
reported neighbors or underground partner, and checks for one iron plate at
the destination. It uses no server ports. The evidence directory holds the
certificates, native logs, and verdicts with certificate hashes and delivery
ticks. The overwritten-exit input is reconstructed from the historical
regression's obstacle pattern and documented defect.

## Check a route from a frontier run

Start with a suspected belt feed failure on one captured decision. Use the
route the controller actually emitted, its intended endpoints, and the
snapshot from that decision. Obtain reach from the pinned runtime's prototype,
as the typed route planner already does. Convert existing belts from the
survey to the entity, position, direction, and underground type fields
documented by the exporter.

```python
from verification.belt.replay import certificate_from_route

certificate = certificate_from_route(
    route, observed_belts, source=source_tile, destination=destination_tile,
    belt_type=belt_type,
)
```

The endpoints are integer tile indices. Surveyed positions use Factorio's
half-tile centers. Save the returned object to a JSON file and pass it to
`verification/belt/.lake/build/bin/beltcheck`. For action lists outside the
typed planner, `make_certificate` also accepts an independently supplied
ordered path, omitting the interior tiles of tunnels.

For a next-approach experiment, begin with one supported suspect feed and keep
the checker advisory. If it surfaces a disagreement, replay the exact route
against the pinned engine before deciding whether to change the route planner,
the observation, or the Lean model. Measure a claimed factory improvement
with a matched checkpoint comparison. All commands above are opt-in.
