<!-- Path: docs/overhaul/audit_cohorts.md | Purpose: Read-only audit of what limits fresh-C0 Laya runs, 2026-11-20 to 2026-12-22, as input to a clean-sheet design. -->
# What limits the runs: cohort audit, 20 November to 22 December 2026

Compiled 2026-12-22 IST. Read-only. No server, campaign or file on Miniship was changed.

## Answer

- **0 of 2,166 finished fresh-C0 runs reached C9.** 642 (30%) earned C6. 5 (0.2%) earned C7 and C8, all between 28 and 30 November.
- **95% end the same way:** 18,000 game ticks (5 game minutes) with no qualifying progress. Crashes and time limits are minor.
- **The common blocker is making and placing the next construction part**, not the ability to run a finished factory. Mall supply, missing parts, the oil/circuit ladder and blocked sites dominate at every stage.
- **Tweaks have not moved the target.** 69 of 76 fresh-C0 arm comparisons and 107 of 107 C6-start comparisons showed no significant gain or loss on C4, C6 or C7. No variant was formally adopted in the window.
- **Later stacks are slower early.** Runs earning C2 within 300,000 ticks fell from 77% to 4%, while science-row choices rose from 0% to 28% of decisions. This is an association across revisions, not a controlled result.

## Scope and method

- Source: every `data/laya-experiments/<cohort>/job-status.json` on Miniship modified since 2026-11-20 (349 ledgers, 7,242 job records). `<cohort>` paths below are in that directory.
- Population: jobs with `origin = C0` whose start time is on or after 2026-11-20 00:00 IST.
- Every one of the 2,166 finished runs had its `logs/laya-runner.log` parsed: 952,765 decisions, 128 cohorts, 592 policy seeds. This is full coverage, not a sample.
- "Earned" means a recorded strict transition during the run (`strict_reached` or `milestones.earned`). C0 is inherited by all.
- Ticks are elapsed from `loaded_tick`. Wall seconds are `stage_latency.time_seconds`. 60 ticks is one game second.
- Seeds randomise the policy on essentially one saved map. They are not independent terrain, so nothing here generalises to other maps.
- Revisions, speed, budgets and mission changed through the window. Differences between periods are descriptive.

| C0 job accounting | Jobs |
|---|---:|
| Listed in these ledgers | 2,830 |
| Finished before the window opened | 132 |
| Never started (cancelled, queued, incompatible, pre-launch failure) | 510 |
| Started in the window | 2,188 |
| Still running at the snapshot (17:17 IST) | 13 |
| Infrastructure failure after start | 9 |
| **Finished, used below** | **2,166** |

## 1. Funnel

| Milestone | Earned (of 2,166) | Median ticks (quartiles) | Fastest ticks | Median wall s (quartiles) |
|---|---:|---|---:|---|
| C1 starter mall | 91 (4%) | 71,519 (54k–88k) | 19,137 | 339 (248–537) |
| C2 iron and copper | 1,417 (65%) | 139,666 (114k–258k) | 68,941 | 1,139 (960–1,471) |
| C3 stone | 1,013 (47%) | 165,811 (134k–246k) | 71,163 | 1,379 (1,151–1,733) |
| C4 first plastic | 1,434 (66%) | 303,646 (271k–339k) | 175,933 | 2,287 (1,201–2,691) |
| C5 plastic rate | 753 (35%) | 323,102 (295k–348k) | 229,947 | 2,766 (2,470–3,005) |
| C6a plastic consumed | 947 (44%) | 368,636 (315k–434k) | 183,799 | 1,832 (1,355–2,876) |
| C6 circuits consumed | 642 (30%) | 398,114 (351k–487k) | 194,414 | 2,516 (1,717–3,159) |
| C7 blue research | 5 (0.2%) | 522,181 (498k–603k) | 477,770 | 4,392 (4,217–5,061) |
| C8 purple research | 5 (0.2%) | same as C7 | 477,770 | same as C7 |
| C9 mining-productivity-4 | **0** | – | – | – |

Reading notes:
- Milestones are judged independently, so this is not a nested funnel. C1 needs four working mall cells at one instant and is mostly skipped.
- C5 is undercounted. 1,132 runs earned or held it; later predicates often read "unknown".
- C7 and C8 always arrive together, because this research consumes all four colours at once. Blue alone earns nothing.
- Times cover only runs that got there. Wall time also depends on speed: effective speed was about 1.9x to 2.0x until 8 December and 4.6x to 5.0x afterwards, against a requested 6x.

### By period

| Period | Runs | C2 | C4 | C6 | C7 | C2 by 300k ticks | C6 by 400k ticks | Science-row share of decisions |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 20–24 Nov | 990 | 770 | 619 | 182 (18%) | 0 | 77% | 11% | 0% |
| 26–30 Nov | 155 | 139 | 109 | 77 (50%) | **5** | 89% | **46%** | 2% |
| 1–8 Dec | 231 | 142 | 129 | 59 (26%) | 0 | 59% | 21% | 6% |
| 12–18 Dec | 198 | 87 | 110 | 56 (28%) | 0 | 19% | 23% | 17% |
| 19–20 Dec | 80 | 55 | 71 | 36 (45%) | 0 | 15% | 10% | 27% |
| 20–22 Dec | 512 | 224 | 396 | 232 (45%) | 0 | 4% | 8% | 28% |

The recent 45% at C6 comes from running longer: median game time rose from about 1.6 to 2.7 hours. At equal game time, late November was well ahead. C7 was 5/155 then and 0/1,021 since (Fisher p < 0.0001, across different revisions).

### Packs

Pack counters exist for 1,177 of the 2,166 runs.

| | Red | Green | Blue | Purple | All four |
|---|---:|---:|---:|---:|---:|
| Runs that made any | 509 | 197 | 23 | 26 | 8 |
| Runs holding some in a lab at the last sample | 318 | 148 | 16 | 18 | – |
| Runs that consumed any | 5 | 5 | 5 | 5 | 5 |

### Best runs

All five C7/C8 runs used `ops-ladder-post-ac-finite-batch` or its quad-mall variant, a four-setting stack.

| Seed, arm, cohort | Commit | C6 ticks / s | C7+C8 ticks / s | Sets consumed | End |
|---|---|---|---|---:|---|
| **205003** control, `laya-miniship-2125-c0-c6-history-common-evaluator-val-18-20261129-235811` | `7afd11dd` | 294,809 / 2,477 | 572,211 / 4,803 | **12** | time window |
| 100204 quad, `laya-main-2125-c0-quad-feed-val-27-20261128` | `7152f26c` | 352,645 / 3,012 | **477,770 / 4,097** | 2 | stall |
| 99505 control, `laya-main-2125-c0-idle-lab-val-18-20261128` | `13017cd7` | 270,195 / 2,286 | 522,181 / 4,392 | 6 | stall |
| 205002 control, `laya-miniship-2125-c0-refinery-corridor-val-18-20261130-032019` | `4e16ef09` | 287,473 / 2,409 | 517,738 / 4,337 | 2 | stall |
| 205006 treatment, same cohort as 205003 | `4e16ef09` | 310,057 / 2,604 | 634,538 / 5,318 | 3 | time window |

Seed 205003 is the best run: 12 sets, against a requirement of 2,000 research units (`research_acceptance.initial.units`). It made 4,540 red and 771 green but only 82 blue and 12 purple.

From saved C6 worlds, C7/C8 was earned in 61 of 2,721 runs and C9 in none. The best consumed 66 sets (`laya-miniship-2126-c6-seq-shared-w10-12-20261208`, seed 99605).

`CURRENT_STATUS.md:533` records 129.25 units on Starship. That was a paid-import iteration, not a fresh autonomous run.

## 2. How runs end

| Ending | Runs | Share |
|---|---:|---:|
| Progress stall | 2,064 | 95.3% |
| Wall limit | 47 | 2.2% |
| Game-tick window | 32 | 1.5% |
| Reached its declared target (C6 capture jobs) | 23 | 1.1% |

- Nine more jobs died from infrastructure failure after start, eight of them in one cohort (`laya-miniship-c0-major-commissioning-16h-r01-recovery-8-20261202-2334`).
- Runner exceptions touched 3 runs. Typed planner faults touched 958 and untyped "stuck" faults 654, usually without ending the run by themselves.
- Research was recorded as eligible in all 1,177 runs that measured it. No measured run was ineligible.
- 37 of the 47 wall limits had a budget of 2,400 seconds or less. The other 10 ledgers record no budget.

### Blocker at the stall

Method: for each run whose log has a stall line (2,065 runs, 123 cohorts), I classified every refusal in its last 18,000 ticks and took the most frequent class. The median winning share was 60%. This is the **dominant final blocker**. It is not proof of the first cause, and a run usually shows several classes.

| Dominant class | Runs | Share | Before C4 / C4–C6 / after C6 | Cohorts |
|---|---:|---:|---|---:|
| Mall: one borrowed cell still working, at its cap, or refused | 596 | 28.9% | 164 / 244 / 188 | 93 |
| Parts missing from a bill | 387 | 18.7% | 101 / 166 / 120 | – |
| – of which provider or requester chests | 226 | 10.9% | 52 / 100 / 74 | 65 |
| No legal site, footprint collision or blocked route | 279 | 13.5% | 141 / 64 / 74 | 65 |
| Plate capacity too low for the next row (`needs_extend`) | 210 | 10.2% | 66 / 82 / 62 | 33 |
| Chemical ladder waiting on plastic, circuits or steel | 205 | 9.9% | 44 / 103 / 58 | 50 |
| Robot reach, or construction that never finishes | 156 | 7.6% | 93 / 24 / 39 | 50 |
| Existing line starved of an input | 70 | 3.4% | 9 / 27 / 34 | 30 |
| Starter removal or steel hand-off | 65 | 3.1% | 46 / 15 / 4 | 33 |
| No refusal recorded, only waits | 62 | 3.0% | 22 / 37 / 3 | 18 |
| Power | 27 | 1.3% | 12 / 11 / 4 | 19 |
| Untyped stuck | 8 | 0.4% | 2 / 4 / 2 | 7 |

One example each: mall, seed 92926 in `laya-retirement-wait-ab-60-20261122`; chests, 93314 in `laya-loan-input-recovery-ab-48-20261122`; site, 93308 in the same cohort; plate capacity, 206209 in `laya-miniship-2126-science-supply-chain-70-20261222`; ladder, 92907 in `laya-retirement-wait-ab-60-20261122`; robot reach, 206172 in `laya-miniship-2126-roboport-area-40-20261221`.

Plate capacity appears only from 12 December, when dedicated rows began asking for it (0 of 1,321 earlier stalls, 210 of 744 later).

**Parts reported short in the final window** (runs, overlapping): provider chest 635, assembler 339, inserter 310, long-handed inserter 261, medium pole 224, requester chest 160, splitter 151, fast inserter 145, mining drill 113.

**Most common specific refusals** (runs, overlapping):
- 370: iron refinery extension hits the base's own structures.
- 330: iron plate capacity too low. 145: copper.
- 318: stone field has no room for another collector. 116: no free compact steel site.
- 275 and 264: something waits for advanced circuits or plastic first. The usual item waiting is a provider chest, which the planner needs to build the very things it is waiting for.

**Power is understated by this method.** It rarely refuses an operation, but 23 of 50 runs in the supply cohort measured a power shortage, 13 browned out and one finished a steam plant (`data/laya-orchestration/science-supply-70-20261222/opus56-review/report.md`).

### Traced causes in recent reviews

| Finding | Count | Source under `data/laya-orchestration/` |
|---|---:|---|
| Two oil-site faults (circular distance check, pole on a cliff) explain missed C4 | 27/90; none earned C4, the other 63 did | `science-supply-70-20261222/opus56-review/report.md` |
| Rows built and never powered; none ever crafted | 14 rows, 12/50 runs | same |
| Pending parts with no mall slot set to make them | 37/50 run–item pairs | `science-compact-40-20261222/root-causes.md` |
| Runs short of one roboport at the end | 26/80 | `science-blockers-20261221/report.md` |
| Runs refused a boiler or furnace for lack of 5 raw stone | 19/43 | `science-supply-chain-70-20261222/review/report.md` |
| A menu filter hid the confirming choice and stalled runs early | 27/40 | same |

## 3. Where the game time goes

Each gap between decisions is assigned to the outcome of the decision before it. Bots and machines keep working in the background, so this shows what the controller was doing, not machine idleness.

| After a decision that ended as… | All | Before C4 | C4–C6 | After C6 | Never C4 |
|---|---:|---:|---:|---:|---:|
| Placed something, then waited for it | 26.9% | 32.0% | 21.0% | 21.4% | 23.6% |
| Waiting for a temporary mall batch | 23.5% | 26.6% | 21.9% | 16.0% | 21.8% |
| Explicit wait, plus service with no output | 15.4% | 16.1% | 13.9% | 10.8% | 18.9% |
| Refused: parts missing | 10.5% | 8.3% | 13.1% | 13.5% | 11.6% |
| Deferred behind another prerequisite | 7.5% | 4.7% | 11.8% | 11.2% | 7.1% |
| Configuration or other successful step | 5.3% | 4.8% | 5.3% | 8.1% | 4.6% |
| Waiting on construction, nothing newly placed | 2.6% | 3.0% | 1.7% | 2.3% | 3.1% |
| Refused: plate capacity | 2.4% | 1.7% | 3.7% | 3.1% | 2.1% |
| Refused: mall capacity or loan | 1.9% | 1.3% | 2.0% | 3.7% | 2.6% |
| Refused: site, collision or route | 1.7% | 0.2% | 2.5% | 5.7% | 2.3% |

Columns omit small classes, so they total slightly under 100%.

- **15.2% of decisions placed anything** (144,972 of 952,765): 17.7% before C4, 12.9% between C4 and C6, 11.0% after. Another 33.2% only changed settings. 51.6% did neither.
- **About 60% of decisions repeat an outcome already seen for the same need** (median run; quartiles 55–65%). This includes legitimate polling of a running batch.
- The last placement came a median 24,978 ticks before the end.
- Intervals between milestones, median ticks: C2 to C4 159,743; C4 to C6a 60,544; C6a to C6 48,957; C6 to C7 251,986 (5 runs).
- After C6, the median run lasted another 134,937 ticks, about half the time the five successful runs needed for C7.
- In one timed run (`C0-control-s206196`, supply-chain cohort), 1,254 of 1,813 wall seconds were inside operations, 106 building menus, 95 observing and 1.5 in the policy.

## 4. What moved the funnel

**Nothing was formally adopted in the window.** The archive's adopted list ends in October (`docs/rl/laya_variants/archive/README.md`), and closeouts repeat "No adoption". Useful changes instead became the starting point for later arms.

I compared every arm with its cohort control where both had at least 4 runs (Fisher exact, unpaired, two-sided, no correction for multiple tests).

| | Arm comparisons | With 20+ runs per arm | p < 0.05 on C4, C6 or C7 | Null there |
|---|---:|---:|---:|---:|
| Fresh C0 | 76 | 25 | 7 | **69 (91%)** |
| Saved C6 | 107 | 23 | 0 | **107 (100%)** |

Many arms had 4 to 10 runs and could detect only very large effects. "Null" means no detectable effect, not proof of none.

| Change | Result | Judgement |
|---|---|---|
| Circuit consumer as a finite batch, plus loan slots | C6 11/30 v 0/30 and 6/30 v 0/30 | **Real step.** Became the later base |
| District clearance | C6 13/24 v 5/24, then 10/24 v 4/24; pooled 23/48 v 9/48, p = 0.004 | **Real step, replicated** |
| Power reach, cliff and coal fixes, commissioning | C4 30/30 v 6/10, then 20/20 v 5/10 | **Real for C4.** C6 unchanged (14/30 v 4/10; 9/20 v 3/10) |
| Plate split, bundled with the above | Any science 0/30 v 6/10 | **Harmful** |
| First dedicated science lines (29 Nov) | C4 2/9 v 9/9 | **Harmful early** in that form |

The seventh significant arm combined the circuit batch with the plate gate (C6 6/30 v 0/30); the gate itself was null. Paths: `laya-c6-rep-90-20261120`, `laya-ac-consumer-bridge-ab-60-20261121-v2`, `laya-district-clearance-ab-48-20261122`, `laya-district-clearance-rep-ab-48-20261122`, `laya-miniship-2126-science-integrated-40-20261222`, `laya-miniship-2126-science-supply-chain-70-20261222`, `laya-miniship-2125-c0-dedicated-science-val-18-20261129-200439`.

**Noise is large.** Of 16 seeds whose control arm ran three or more times from 19 December, 14 had mixed C6 outcomes. A matched seed does not pin the outcome, although revisions also differ among those repeats.

## 5. Limits a new design must remove

Each item separates what was measured from what I infer.

1. **Construction parts come from a few borrowed cells.**
   Evidence: mall and missing-part classes are 48% of dominant stalls; batches take 23.5% of game time; most pending items had no slot set to make them.
   Inference: build a permanent parts mall early, with every construction item stocked in parallel. This is the first thing to remove.
2. **The bootstrap has a circular dependency on chests.**
   Evidence: provider chests are short in 635 final windows and wait behind plastic and circuits, whose own rows need chests.
   Inference: use a chest-light, belt-fed bootstrap, and reserve kit chests for the oil and circuit chain.
3. **Layout is decided piecemeal, so the base blocks itself.**
   Evidence: 13.5% of dominant stalls, and 370 final windows with an iron extension hitting existing structures. Site refusals grow from 0.2% of time before C4 to 5.7% after C6.
   Inference: fix a whole-base plan first, with land, trunk lanes, poles and robot coverage reserved to final size.
4. **Raw capacity follows demand instead of leading it.**
   Evidence: `needs_extend` is the largest single class since 20 December in the first-pass grouping (162 of 480). In the preflight cohort iron capacity refused work in 37 and copper in 39 of 39 reviewed runs (`science-compact-40-20261222/root-causes.md`).
   Inference: size mines, smelters, steel and stone from the final research rate, and build them before science rows.
5. **"Built" is not "working".**
   Evidence: rows stood unpowered for up to 167,515 ticks; 509 runs made red but 5 consumed any.
   Inference: make each module atomic, with placement, power, coverage, input and first output verified together. Repair it before starting more.
6. **One-at-a-time choice cannot carry the required parallel work.**
   Evidence: 15% of decisions place anything, and about 60% repeat a known outcome. Late science work coincides with slower C2.
   Inference: use a dependency schedule with many active jobs that wake on events. Reserve learned choice for real alternatives.
7. **Power and robot coverage are treated as repairs.**
   Evidence: 23 of 50 runs short of power and one steam plant finished; robot reach or unfinished construction is 7.6% of dominant stalls.
   Inference: budget both ahead of every module.
8. **The experiment loop cannot see progress towards C9.**
   Evidence: 176 of 183 comparisons null on the main endpoints, C9 always zero, and the current compact-layout variant carries 100 settings.
   Inference: gate on sustained rates per module, then on a full-chain run. Test large structural changes rather than single settings.

### Is the target reachable at all?

- **Evidence:** all four packs were made in 8 runs and consumed in 5, so the full chain can work. The peak was 12 sets of a 2,000-unit requirement.
- **Inference:** the gap is throughput, not one missing step. A design that only raises the C6 rate will still miss C9.
- **Inference:** the 18,000-tick guard probably ends some recoverable runs, but it is not the main limit. In the preflight cohort, 12 of 39 runs were still making some packs near the end, and none consumed any.

## Limits of this audit

- The blocker classes come from planner messages. Most physical states were not replayed. Text rules can misplace a run, especially between "mall" and "ladder".
- `temporary_mall_batch` can describe useful work in progress. As a dominant class at a stall, it means the batch did not lead to qualifying progress.
- Period comparisons mix revision, game version, speed, mission and budget. The fall in early C2 needs a controlled rerun of commit `7afd11dd` against the current head at equal ticks.
- Handoff closeouts and reviews were read selectively. The counts in sections 1 to 3 come from the ledgers and logs, not from those summaries.
