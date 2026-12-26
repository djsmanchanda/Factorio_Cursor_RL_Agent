<!-- Path: docs/rl/Laya_Science_Expansion.md | Purpose: Connect science-preflight failures to testable changes for sustained science production. -->
# Expandable production and science delivery

The design target is at least one red, green and blue pack per game second
simultaneously. The user's end-of-run reading was 0.10, 0.08 and 0.04/s
respectively. That requires 10×, 12.5× and 25× the observed rates.
Use the active technology's recipe for other required packs
and its actual coefficients. Keep mining-productivity-4 and checkpoint
acceptance separate. Measure native production, lab arrivals, consumption
and research over the same 36,000 ticks. Reject apparent rate gains paid
for by falling buffers. A planning estimate or a placed ghost earns no credit.

## Evidence and implementation sets

Diagnostic snapshots from `laya-miniship-2126-science-preflight-40-20261221`,
revision `4f352028`, taken at different times. These are observations across
jobs, with ten control and thirty forecast starts. Only ten seeds were
paired. These interim counts do not estimate treatment effects.
The separate termination review identified the watched run as forecast
206155. The original checkout holds
`data/laya-orchestration/mall-pending-20261221/` and the frozen arm journals.

1. **Mall, construction and time.** Of 37 pending run/item pairs in 20
   jobs, 28 lacked a matching recipe. Eleven of those could fund one craft.
   Of 229 slots, 137 were capped and 27 lacked one input. Forty blanks
   in later saves do not prove legal reuse at decision time. Control
   206170 tick 722776 held two provider chests, needed three and targeted
   five. Eighteen attempts reached the chemical prerequisite gate.
   Forecast 206175 held 803 belts against six projects and zero ghosts.
   Forecast 206188 had 273 pipes with 252 promised to ghosts. Keep claims
   distinct, price the current build, and check the loan's real permissions.
   In eight jobs, operations took 68% of loop time, policy 0.1%. Track
   changes between polls, construction coverage and actual installations.
2. **Mining and steel.** The ore census lost 40 drill observations across
   22 jobs. A loss alone does not establish depletion. Forecast 206157
   fell from 12 to 11 drills with 7.15 ore/s for a 7.5/s line. Forecast
   206187 and control 206190 booked seven ports, had only 3.25 ore/s
   and never finished output cutover. Separate ore, power, output and
   construction limits. A committed tier needs reconciliation even if
   the last missing part was immediately consumed by a bot.
   All 31 steel starter recoveries had proven exhaustion and positive
   steel stock. A 100-plate requester restores input at the expense of
   the main iron network. Only 23 confirmations were observed. No steel
   district record was found in that snapshot. Steel shortages affected
   106 loan events in 22/40 jobs. The sole sited attempt in the
   earlier snapshot (206169) lacked two splitters. The full promotion
   breakdown below separates demand checks from actual selections.
3. **Layout, power and routing.** 222 of 294 submitted rows were single
   machines. Forecast rejected 56 closer routed alternatives. Keep input
   runs short within a larger footprint. Protect a straight growth strip,
   branch exits and utility access before routing neighbours. Compare
   the real belt and power bill. Forecast 206155 tick 573875 had three
   generationless grids. Verify a connection to generation at commissioning.
   All 311 branch plans exited south. 32 routes crossed their own trunk.
   Evaluate both sides, preserve the priority trunk and validate retries.
   Split production before the plate pickup to avoid waiting for a full chest.
4. **Shared intermediates.** Forecast 206152 built separate rail and engine
   steel sources three tiles apart. Test a shared expandable bank. Forecast
   206182 had one of two gear machines working, 4,800 stored plates and
   three consumers missing gears. Check local inlets and provider access
   before counting capacity. No dedicated advanced-circuit plan among 19
   included pickup. Control 206184 had 4,800 plastic from a separate provider,
   zero at the assembler and four targeted. A targeted request alone gives
   no proof of cargo or arrival. Avoid making science wait for a chest that
   needs its first circuit.
5. **Throughput.** Propagate observed recipes backwards from the goal,
   including steel and shared inputs. Check individual lane limits and the
   need for parallel production, lab capacity and non-science loads before
   claiming 60 SPM. Keep the existing research and construction validators.
   The owner's early review found all 23 finished jobs stalled. None
   built a new electric furnace or a purple assembler, although 22 had
   unreserved furnaces. Of 461 purple choices, 134 waited on poles and
   64 reported upstream capacity limits. This is a separate snapshot.
6. **Controller.** The initiating agent owns closeout. The existing scanner
   waits for terminal jobs and physical cleanup. Ambiguous sends require
   reconciliation before retry. Do not add another sender.

Use isolated one-factor variants against the packet forecast. Compare equal
game windows on matched disposable seeds. Record installed working machines,
first delivery, belts and tunnels per working machine, time without power,
drill status and output, mall shortage duration and delivered science.
Preserve a failed or stalled job in the denominator.

## Follow-up evidence from all 40 jobs

The owner reported all 40 jobs stalled and cleaned up, with zero science
consumption and no earned MP4. Control 206175 made three purple packs.
The owner’s report and receipt are under
`data/laya-orchestration/science-preflight-40-20261221/diagnosis/`
in the original checkout. All changes below postdate the frozen code.

- **Plate interception.** In control 206170 all five gear-inlet probes
  were empty. Estimated plate capacity rose from 4.375 to 8.125/s and
  network stock reached 5,816, yet the new row never crafted. In forecast
  206170 gear output recovered as stock reached 9,600. Both had a fast
  inserter upstream of the branch. Network stock cannot identify one
  chest. The balanced outlet tests a split before pickup. Giving the
  entire trunk priority over the chest is a distinct, untested alternative.
- **Growth corridors.** Across 38 jobs with layouts, later reservations
  intersected the next three machine positions of 29/239 single-machine
  rows. Fifteen overlapped an actual assembler body. Power bridges hit
  15 rows and lab feeds hit ten, with possible overlap. Control 206158
  showed a failed expansion after the lab belt crossed the next red
  assembler. The compact variant now derives future tiles from the
  episode's saved rows for lab routing, poles and roboport siting. It also
  avoids fixed mall cells and shared substation sites when choosing a
  row. A changed draft updates the claim without leaving a permanent
  entry in the construction log. The offline regression reproduces the
  crossing on the observed geometry and tests inline expansion after
  rerouting. The other overlaps do not by themselves prove a failed build.
- **Steel versus copper.** Steel consumption was 57–58% of output versus
  38–39% for copper, although copper consumption was higher in absolute
  units. Copper could qualify for expansion from excess connected ore
  despite a satisfied need. Only 9/40 jobs offered steel promotion.
  Of 18 explicit selections, 13 priced 1–24 steel within the seed's
  37.5 per 300 seconds and five hit collisions. All 71 logged demand
  evaluations across 36 jobs fit the seed. None of the explicit promotion
  outcomes named iron as the blocker. Broader site and surplus checks
  have different denominators. Investigate ownership evidence for steel
  seeds built via a generic produce action, as in forecast 206165.
- **Recurring iron demand.** Of 31 repairs, 28 configured and 23 delivered.
  The delivered furnaces recorded 2,101 further crafts. After allowing for
  starting buffers, the inferred input was about 10,180 iron plates.
  Aggregate requester telemetry was absent. In ±20,000-tick windows
  severe iron shortages rose from 4/584 to 10/528 decisions while all
  iron bottlenecks fell from 182/584 to 94/528. Forecast 206167 already
  held only three plates at 1.558/s against a 3/s target. The requester
  competes for supply, but these windows cannot isolate its causal effect.

**Audit gap.** During diagnosis of forecast 206157, an agent accidentally
removed two detailed layout reports at ticks 1,028,270 and 1,028,361.
Operation `2f4b905a91d84fd188af149cb74b6fb7` retains both submitted plans
and compact acknowledgements with zero placement and recipe failures.
These establish acknowledgement only. The full reports remain missing.

## What ended forecast 206155

The progress watchdog stopped the planner at tick 1,060,616 after 792
decisions and zero recorded execution failures. First lab arrivals were
red at 647,161, green at 760,384 and blue at 1,040,661. That last arrival
reset the watchdog. The next terminal check was 19,955 ticks later,
past the 18,000-tick limit. This is elapsed game time. At exactly 6×,
18,000 ticks take 50 wall seconds.

The final five-minute window had 0.046 blue/s, zero red or green output
and zero lab consumption. This window differs from the user's earlier
reading. Iron lacked a legal mining site. A repeated coal proposal was
63 tiles from a port with a 55-tile construction radius. Copper capacity
blocked advanced circuits and iron for gears blocked engines. The final
productivity-module attempt lacked four underground belts. See the
frozen forecast job's `C0-forecast-s206155/logs/laya-runner.log`
near line 9500.

At a stop, `progress_guard.diagnosis` now reports elapsed ticks, decisions
started since the last reset, unsuccessful choices grouped by option and
outcome, and first and last stock observations for remaining shortages
when sampled. These observations cannot prove affordability or delivery.
A fresh science window reports production and consumption separately,
including its own start and end ticks. Missing or stale readings remain
unmeasured. The stop rule and milestone criteria are unchanged. Evaluate
legal mine alternatives, reachable construction areas and prerequisite
delivery before considering a longer timer. Continuing blue production
alone cannot establish research progress.

## Capacity and land budget

A larger site should keep the first machine close to its inlet and leave
the rest of the row clear. Reserve dedicated longitudinal paths for growth
and separate cross aisles for feed branches and power. Pay only for the
next build. Split the high-volume flows across repeatable rows before
adding machines beyond an inlet's capacity.

These lower bounds use the 2.1.26 player recipe fixture, assembler 1 at
speed 0.5 and electric furnaces at speed 2. They assume full uptime, no
modules, no productivity and no other demand. Steel's iron is already
included. The three-colour case and the four-colour case each require
one of every named pack per second.

| Product | Red, green, blue per second | Machines | With purple per second | Machines |
|---|---:|---:|---:|---:|
| Iron plate | 19.5 | 32 | 72 | 116 |
| Copper plate | 10 | 16 | 29.17 | 47 |
| Steel | 1 | 8 | 9.33 | 75 |
| Gears | 3.5 | 4 | 3.5 | 4 |
| Copper cable | 18 | 9 | 56.33 | 29 |
| Electronic circuits | 4 | 4 | 12.33 | 13 |
| Advanced circuits | 1.5 | 18 | 4.83 | 58 |
| Engines | 1 | 20 | 1 | 20 |

Allow 10 red, 12 green and 24 blue assemblers, plus 14 for purple
when required. At 7.5 items/s per yellow lane, even the three-colour
case needs at least three lanes each of iron and cable across the site.
Six iron furnaces can supply only 3.75 plates/s. An electric furnace
making steel consumes 0.625 iron/s, so eight draw 5 iron/s.
Rounding up to six-furnace tiers gives 36 iron, 18 copper
and 12 steel positions for the three-colour case. Reserve extra capacity
for the mall, construction and transport losses. Use observed prototype
speeds and technology coefficients for a specific world.

## Changes available for comparison

The common runner separates ghost claims by network from overlapping
project commitments. It records targeted delivery and subsequent stock
and craft changes at the same endpoints. A stationary sample does not
establish a missing robot. The ore survey keeps targetless drills visible
without crediting them as supply. Booked overload can reopen growth.
A pending furnace cutover remains actionable when ore falls. An unchanged
construction shortage expires for reinspection after 1,800 ticks.

Compare each variant separately with the [packet forecast](laya_variants/ops-science-packet-forecast.json)
on the **same new revision**. All new switches default off.

| Set | Variant | Behaviour to verify |
|---|---|---|
| Mall | [Current bill](laya_variants/ops-current-construction-batch.json) | Price the outstanding construction batch before refilling a forecast buffer. |
| Mall | [Released slot](laya_variants/ops-released-mall-first.json) | Prefer eligible vacant hardware for unrestricted finite loans. Keep ownership, explicit lender and protected recipe checks. |
| Supply | [Steel horizon](laya_variants/ops-steel-demand-horizon.json) | Offer promotion for five minutes of projected science demand after stock. Retain iron and site checks. |
| Supply | [Steel buffer](laya_variants/ops-steel-refeed-buffer.json) | New starvation repairs request 20 iron instead of 100. Existing requests persist. Sustained iron consumption is unchanged. |
| Supply | [Shared bank](laya_variants/ops-forecast-science-smelter-bank.json) | Test the existing shared smelter bank under forecast demand. |
| Layout | [Compact science rows](laya_variants/ops-forecast-compact-science-rows.json) | Search near real inlets, price belt and power links, check generation and protect inline space for demand up to one lane with at least four growth slices. Survey six and twelve furnace steel sites before falling back. Compare north and south plate outlets by clearance and usage before the destination is known. |
| Layout | [Plate split](laya_variants/ops-balanced-plate-outlet.json) | On new trunks from owned basic refineries split before the passive pickup. Verify both inputs and move the split at cutover. Preserve old ledgers. |
| Logistics | [Overflow](laya_variants/ops-science-mall-overflow.json) | Keep belt priority, offer bounded gear and advanced-circuit pickups and use a straight clear plastic run when available. Check ownership and spare hardware. |
| Throughput | [One set/s](laya_variants/ops-science-one-per-second.json) | Start the research target at one complete set/s. Report science_capacity_plan with per-tier counts and aggregate lane needs, plus a rolling ten-minute production and consumption window. |

The layout protects row growth where planners consult its reservations.
The steel survey does not secure a permanent district, and outlet choice
does not jointly optimize downstream destinations. Parallel lanes beyond
one row, sustainable mine replacement, lab delivery and elapsed-time gains
still require validation or further work. In particular, a smaller iron
buffer cannot supply the steel district. The controller remains the only
completion sender. No new campaign, deployment or live-world change is
part of these comparisons.

## Demand-sized commissioning trials

Compare the compact layout with the same layout and
`science_row_headroom_percent` set to [0](laya_variants/ops-science-sizing-0.json),
[10](laya_variants/ops-science-sizing-10.json) or [25](laya_variants/ops-science-sizing-25.json).
Omission keeps the incremental control. Start at the same research rate
in every arm. A 5/s order with 0.2/s machines needs 25, 28 or 32 machines
respectively when its inputs fit. Count recipe yield and observed productivity
once. Sum shared consumers before rounding, then apply spare capacity locally.
A spare machine creates no extra upstream booking.

The research digest records full minimum and buffered counts, the supported
row rate, machines for that rate and remaining unmet demand. With one lane
per material, the tightest input or output sets the feasible fraction of the
whole science bill. Split that capacity proportionally before reserving
shared inputs. A new nested assembler row uses the same plan as an independent
commission. Reconcile drafts first, retain existing hardware and limit
submissions to the existing funded packets of up to 12 machines. A row
at its usable capacity should not get another expansion offer.

This comparison does not build parallel lanes or guarantee mine, smelter,
inserter, power, lab or mall capacity. Inspect those separately, especially
where reservations and provider draws already occupy part of a lane. Score
each treatment against its ten matched fresh controls, and compare treatments
across all twenty shared seeds. Preserve every failure and timeout.
