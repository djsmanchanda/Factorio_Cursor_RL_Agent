<!-- Path: forge/belt/FULGORA_SUPPLY.md | Purpose: Explain the Fulgora strip reserve, polar supplies and optional second scrap belt. -->

# Fulgora supply

The [original line](FULGORA.md) still uses one scrap belt, four electromagnetic plants and 176 accumulators. The two options below are independent. Set them before the Fulgora survey, including when replaying a save. A colony already drawn keeps its layout.

## Replacement stock

Once the silo stands, the colony requests finished parts for a replacement strip in addition to queued construction. This does not change the landing kit. The target is 12 drills, 100 belts, 12 underground belts, four fast underground belts, ten medium poles and two big poles. Eight bricks and 24 cables cover the imported ingredients of two lightning rods. Steel comes from the existing scrap taps. The existing workshop and strip search still decide when to build.

The reserve covers the recorded shortage of six drills, 59 belts and four underground belts. A longer route, a new roboport or two simultaneous replacements may still require another delivery. No strip can extend an island indefinitely.

## Accumulator supply

After 144,000 ticks on the ground, Nauvis can supply the unfinished part of the bank. Local production keeps contributing until the last bank section is built. That completion releases the accumulator output for science and allows the second tier of upgrades once the plant has finished 20 crafts.

## Polar cargo

With `industrial_exports = true`, the existing plate provider feeds science above a circuit-controlled floor. A second inserter takes superconductors from the plant to a one-stack passive provider. The direct arm to the capacitor plant stays in place. Both providers are covered by the colony's logistic network.

The limits grow by one item each per six completed science crafts, up to 100 plates and 60 superconductors. An empty provider retains its allowance. Robots collecting reserved items lower the limits. A failed pickup can earn replacements as science progresses. The hauler records confirmed cargo in `col.exported`, ending that item's order. The hauler uses `col.stock_seen` only after the first science return because the workshop also takes plates from this provider during startup.

## Extra scrap processing

With `fulgora_scale = true`, the planner tries up to four sites with an additional mine, belt, three scrap recyclers, one solution plant and four private overflow loops. This feeds up to 7.5 extra rolls per second before output backpressure. Only the water and solution pipes join the main works. The downstream science factories, battery supply, rocket silo and hauler remain shared limits. The extra strip has its own depletion checks and can only join a replacement belt to its own feed.

The extra 88 accumulators budget 4 MW for 110 seconds. The extra scrap arms start above half charge and pause below one third, sampled every 300 ticks. The plan must fit the full bank, both belt routes, fluid connections, power and lightning protection. Failed plans are discarded before trying the ordinary survey from its first site. Check `fulgora` events for a successful `scale` trial with an `aux` drill count.

The offline fixture exercises the actual routing and plan checker on synthetic terrain. Live games still need to establish the landing cost, sustained electricity and scrap supply, actual rocket pickups, and electromagnetic packs reaching home labs per minute.
