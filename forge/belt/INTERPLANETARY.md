<!-- Path: forge/belt/INTERPLANETARY.md | Purpose: Try the interplanetary supply changes on a disposable Forge campaign. -->
# Interplanetary supply trials

Use [Forge Operations](../OPERATIONS.md). The example starts from scratch. Test individual options on matched seeds before enabling several at once.

```json
{"map":"rich-4","start":"scratch","planets":["vulcanus","gleba","fulgora","aquilo"],"edge":true,"stop_at":"edge","report_every":1200}
```

## Behavior

- Kits protect the ingredients for the first working production line. Manual orders reserve the current load during errands. When they make no progress for 60,000 ticks the controller can defer incomplete supplies. A landing pad remains mandatory.
- Gleba uses the nearby sites by default. Set `gleba_farms=true` to rank orchards by usable beds for both fruits after routing. In five paired colony tests with the older harvest rule, this raised final output on four maps but delayed the first pack on all five. Recheck both milestones with the current harvest rule. `gleba_breeder=true` tries to build the first egg chamber from a pair of wild eggs. It checks water, fuel and nutrients and falls back on missing prerequisites or a five-minute timeout. Inspect the `gleba-farms`, `gleba-orchard` and `gleba-breeder` events.
- The liner can rotate between inner colonies, taking a turn even if a load cannot be filled. It yields the passenger rocket. `recurring_liner=false` retains fixed service for a new game. The hauler still transports the engineer.
- Replacement Fulgora belts and drills are requested once a local silo stands. See [Fulgora supply](FULGORA_SUPPLY.md) for the independent `fulgora_scale` trial and export settings.
- Polar supplies are collected by themselves when `aquilo` is in `planets`: 80 carbon fiber from Gleba for four rocket turrets, 60 superconductors and 100 holmium plates from Fulgora for the landing. `industrial_exports=false` switches that off and `true` asks for it without Aquilo. Gleba keeps the ground for a ninth biochamber from the start and builds it after its first science. The engineer does not stay for it. If it is missing when Aquilo is known he flies back. The refit waits only for what a colony can give: a Fulgora drawn without the export chests, or a planet that is not in the itinerary, holds up nothing.
- Once the engineer has landed on the last inner planet the home factory draws a rocket bench ([rocketry.lua](rocketry.lua)): an arm that takes sulfur from a belt, two explosives plants on a water pipe and three machines. The ship takes 1,600 rockets, most of them made on board from explosives and plates (see [AQUILO.md](AQUILO.md)). `rocketry=false` leaves them to the mall, which has no explosives. Watch the `rocketry` event and `short`.
- Both ships look at what the labs lack. With a third of the labs out of a pack and none on the pad or aboard, 50 packs are worth a flight and that colony goes first (`urged` events, at most twice running for the hauler and every other time for the liner). No ship fetches a pack of which the home pad already holds 400. `report.far.received` counts what has really come down over home, and `report.far.bare` the share of labs without each pack.
- Only after the first science shipment from a colony may the hauler ask for one of its material batches. A passenger pickup takes precedence and a failed material collection has a retry interval. Fiber goes to the Nauvis landing pad. The other two materials are kept on the hauler. The refit waits in the ordinary freight loop until home has the fiber or equivalent turrets and the ship carries both Fulgora inputs. Check `export`, `refit_wait` and `report.far.industrial`. These checks prevent a premature refit. They do not certify that the supply line has sufficient throughput.
- [The biolab experiment](BIOLABS.md) uses `biolabs=true` with industrial exports and waits for Aquilo discovery. It still needs actual nest capture and egg delivery. It does not promise faster Aquilo discovery.
- `aquilo_armory=true` before surveying Aquilo adds a quantum processor cell and a dedicated fourth cryogenic plant. The local controller stages limited production and reports ingredient deficits. Edge refit waits for railguns and launch stock. Delivering the subsequent tungsten, additional fiber, superconductors and electromagnetic plant to Aquilo is **not automated by the initial polar shipment**. The armory test supplies these and the research as a fixture.

## Evidence to collect

Measure tick to kit and landing, first local and home packs, first brood, crop continuity, ship occupancy and repeated strip changes. Check that carbon fiber is physically in home inventory and that Fulgora cargo arrives with the hauler. Then follow the four installed turrets, departure, Aquilo landing and first returning pack. Count crashes and incomplete games. A staged test never certifies a full victory.
