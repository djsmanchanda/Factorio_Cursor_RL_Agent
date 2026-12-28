<!-- Path: forge/belt/BIOLABS.md | Purpose: Describe the opt-in one-lab experiment, its supply limits and evidence. -->
# One biolab on Nauvis

Set `"biolabs": true` and `"industrial_exports": true` on a belt campaign that includes Gleba and Aquilo. The experiment defaults to off. With `biolabs_early` (the default since 2026-12-28) captivity and the biolab are studied with the first agricultural packs, and until the row works no other study gets any (`B.hold`, at most 500,000 ticks; `biolabs_first = false` lets them share). With `biolabs_early = false` it waits for the discovery of Aquilo and affects later research only.

**The remaining manual boundary is a real spawner capture.** Forge can prepare the ammunition and launcher. It does not choose a nest, shoot it, feed a captured spawner or deliver eggs. A campaign with no such intervention stops this experiment at or before `capture-spawner required`. The rest of the campaign has no dependency on the experiment.

## What happens

1. On Gleba the existing spoilage inserter at the bioflux chamber can also put surplus bioflux into its provider chest. The original spoilage filter stays in place. The second filter closes when nutrients or science lack a buffer, farm recovery is under way, or the fiber workshop still needs its first batch. The experiment stops collecting once it sees 80 in colony stock. An arm already moving can overshoot.
2. A polar hauler already at Gleba may use a spare return rocket. A passenger, an industrial export or at least 200 requested science packs wins. Bioflux never triggers a journey or becomes a refit requirement. The Nauvis pad asks for 80. No spare stop is guaranteed. The shipment can spoil, and the experiment does not keep harvesting replacement batches.
3. With at least 20 available bioflux at home, captivity can run as interruptible extra research. Ordinary prerequisites, science availability and stalls still apply. The mall gets a low-priority request for one capture rocket and then a launcher. After the capture trigger, the experiment waits for 100 free fuel cells, three U-235 and two capture rockets for the lab. The two rockets can also be made by the mall.
4. Biolab research requires the game's completed egg-handling trigger. Once research and materials are ready, the mall can make an ordinary lab and then one biolab. It needs ten real **biter** eggs. Pentapod eggs cannot substitute. No ordinary lab is taken down.
5. A spare long-handed inserter position on a joint chemical and production science row reaches from an existing lab across the belt to the new lab. The design uses a standing medium pole, checks the 5×5 footprint, keeps other reserved areas clear and submits the biolab and inserter through the ordinary paid construction queue. A blocked site leaves the old row intact.

The `biolabs` field in a report gives the current `step`, optional research `goal`, source `tap`, last observed colony stock `gleba` and available Nauvis counts for bioflux, rockets, eggs, U-235 and fuel cells. `worked` records the first sampled tick of actual research with connected inserter endpoints. A construction order or an installed machine alone says nothing about research throughput.

## Factorio 2.1.28 checks

The installed Space Age technology, recipe, item and entity prototypes give the following costs.

| Step | Requirement |
|---|---|
| Captivity | Agricultural science technology, military 3 and rocketry. 1,000 research units including agricultural science |
| Capture robot rocket | 1 flying robot frame, 2 steel plates, 20 bioflux, 2 processing units |
| Biter egg handling | Capture a spawner after captivity. The captive spawner produces 5 eggs per 10-second craft |
| Biolab research | Biter egg handling, production and utility science technologies, uranium processing. 1,000 research units including agricultural science |
| One biolab | 1 lab, 10 biter eggs, 25 refined concrete, 2 capture robot rockets, 3 U-235 |
| Installed lab | Pressure 1,000, 300 kW, research speed 2, science pack drain 50% |

Three rockets cost 60 bioflux in total. The remaining 20 in the target shipment are a margin for feeding the spawner. Bioflux spoils in two hours from fresh and extracted eggs in 30 minutes. Travel and waiting reduce the usable window.

## Verification

Run `scripts/project_pytest.sh -m fast tests/test_forge_biolabs_lua.py` from the repository root. The fixture exercises the real mall planner and construction queue with game doubles. It draws the addition against joint rows in eight orientations and runs the plan checker on the lab and pole fragments with a 5×5 biolab size. These are offline checks. No flight, capture, lab operation or speedup has been observed in a game.
