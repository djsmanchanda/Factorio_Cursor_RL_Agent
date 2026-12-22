<!-- Path: docs/overhaul/audit_threads.md | Purpose: what a month of agent threads (2026-11-22..12-22) says about user rules, bottlenecks, waste, targets and unbuilt ideas, as input to a clean rewrite -->
# Thread audit, 2026-11-22 to 2026-12-22

## Method and limits

- Stream-parsed user messages and final assistant messages from: Miniship `~/.claude/projects/*Factorio-Cursor-RL-Agent*`, Miniship `~/.codex/sessions/2026/{11,12}` (plain and `.zst`), Miniship `~/.codex/archived_sessions`, and Starship `~/.claude/projects` for this project.
- `archived_sessions` and the `.zst` files were not named in the brief. They hold most of the 11-28..12-13 user corrections, so they are included.
- Not read: T3 database or settings, attached images, tool calls, OpenCode or Antigravity native histories. Those providers appear only where a Codex or Claude thread reports them.
- Numbers below are **agent-reported**. Nothing was re-run.
- Times are UTC (IST = UTC+5:30). Quotes keep the original typos.

Session key (short id = file):

| id | session |
|---|---|
| S-ecf | Codex 11-22 `…-01a200ae…ecf006` (supervisor) |
| S-ad4 | Codex 11-22 `…ad4d1b` (overhaul/observer thread) |
| S-b4b | Codex 11-28 `…b4b7da` (`01a21f5b`, main improvement thread) |
| S-465 | Codex 12-10 `…465cf0` (improvement loops) |
| S-dc7 | Codex 12-12 `…dc7c59` (MP4/rocket drive) |
| S-2fa | Codex 12-14 `…2fa21e` (redesign) |
| S-34d | Codex 12-18 `…34d7f1` (redesign branch, purple drive) |
| S-954 | Codex 12-21 `…95478c` (live-run diagnosis) |
| S-c87 / S-cb8 / S-eca | Claude `c8735f17` / `cb8c4638` / `eca94287` |
| S-cad / S-fe4 / S-ce2 | Codex 11-27 `…cad6ac`, `…fe47eb`, 12-02 `…ce2415` |
| S-a5c4 / S-1c8 | Codex 12-03 `…a5c4c7` (MP4 status) / Claude `1c8fc1a3` (12-02 history audit) |

## 1. User asks, rules, complaints

### 1.1 Chronology

| When | Ask |
|---|---|
| 11-22 | Major overhaul; attach observer helpers to runs, then a synthesis agent (S-ad4). "Now let's repeat this again … check why it's not reaching C7." |
| 11-23..26 | Keep a cohort always queued; bigger cohorts; recover from power cut and restarts (S-ecf, S-eca). |
| 11-27 | Push both hosts to max; tune slots by TPS (S-cad). |
| 11-28 | Structural upgrades; first live GUI feedback on mall and science lines; "MAKE EVERYTHING INSANELY BETTER"; beat Factorio 2.1 (S-b4b). |
| 11-29 | Revisit the half-built modular planner; dedicated lines ladder; keep fixing in a loop. |
| 11-30..12-02 | Python tracing and helpers ("code bases become so bloated"); matched multi-arm cohorts; auto wake on cohort end; 50% code reduction. |
| 12-02 | "Have we reached mp4 ever?" Answer: no (S-a5c4). |
| 12-06..07 | Feasibility of Lean verification against the engine; "Get started on the development". |
| 12-09..11 | 6-hour improvement loops with parallel tracks and live observers. |
| 12-11..12 | "MP4 and sending a rocket to space ASAP"; GUI watching; power; mall priority (S-dc7). |
| 12-14..15 | Ground-up redesign on new branch; storage-chest deadlock; bots. |
| 12-18..19 | "PUURRPPPLLEEEEEE SCCIIEEENNCCEEEE FAST"; MP4 from base save; 8 h and 6 h drives. |
| 12-20..21 | Modular planner integration; 80-run cohort; scheduler/dashboard; roboport placement; long live-run critique (S-954). |
| 12-22 | Two controllers, mixed arms, no downtime between cohorts; then full rewrite audit on Starship. |

### 1.2 Factory design rules (the most valuable input)

**Production architecture**
- 11-28 S-b4b: science "should create dedicated lines and dedicated lines for all precursor ingredients".
- 11-28 S-b4b: "all ingredients should be supplied without bots … no requester chests". Construction bots may still place hardware.
- 11-29 S-b4b: mall should end up making "only … machines, logistic and power equipments"; intermediates come from dedicated lines.
- 11-29 S-b4b: "removing things like copper wires and gears to dedicate 6+ machine lines, then electric circuit … once there is something higher that requires larger volume … the item before it should go into serial assembly line production", with a side tap (chest or splitter) for the mall.
- 11-30 S-b4b: "anything with a known increase in demand should be switched over to dedicated assembly line production, it's a 1 time setup cost vs constant bot traffic."
- 12-02 S-b4b: "don't count invidual science packs. We want it to be built at such a scale it doesn't need to get counted". 12-12 S-dc7: "science packs per second. THINK BIGGER."
- 12-21 S-34d: "count of the machine should be based on the requirements per second, and not arbitrary numbers. suppose 5/s is required and a machine makes 0.2 -> 25 machines + spare/buffer capacity or a small side tap".
- 12-21 S-954: after 0.04 blue / 0.08 green / 0.1 red per second, "plan for atleast 1/s of all".
- 12-21 S-34d: processing units need sulfuric acid, AM2+, a site near the acid, at least 6 AM2; requester chest to start, direct belt ASAP; "this is after MP4".

**Layout and expansion**
- 12-09/10 S-465: labs "positioned centrally on the map and are fed By different belts containing the different science packs".
- 12-12 S-dc7: do not expand furnaces before the original mine/furnace setup is completed.
- 12-12 S-dc7: passive chest after an extended furnace sat outside roboport coverage, so plates could not be delivered.
- 12-11 S-dc7: "1 copper mine and furnace is supplying to 4 copper wire machines".
- 12-21 S-954: "UTTER MESS … for 1-1 machine setups No thought about placing items closer to each other. No thought about future expansion."
- 12-21 S-954: "splitters work on the other side. Also, it's just creating one-sided splitters, and then routing through underground belts … we should really think of a cleaner approach".
- 12-21 S-954: "building this all over a larger layout with room and dedicated path for expansion based on demand".
- 12-21 S-34d: use the reserved space for better routing.
- 12-21 S-34d: roboports: minimise overlap, especially the 50x50 logistic area; spread further with medium poles; "planning things with the placement in mind"; chests must be inside logistic coverage and future mall growth counted.
- 12-21 S-c87: only the starting electric provider is given; "rest is for the system to make more on it's own".

**Mall**
- 11-28 S-b4b: "Mall isn't using top and bottom slots"; 8 slots should need 2 requesters and 4 passives, not 5 and 8.
- 11-28 S-b4b: chests full while mall slots produce nothing; steel chests substituted for logistic chests made a line unable to work.
- 12-12 S-dc7: highest priority to pending construction items and their precursors; finish the second half of a partly built order; deprioritise duplicate requests.
- 12-12 S-dc7: show why a mall slot is pending, recursively down the precursor chain.
- 12-21 S-954: slots idle at item limit or waiting on one precursor; "all mall slots are on standby, This planner is very slow"; "way too slow. Items are just filling up in the chest, and nothing is really getting built."
- 12-21 S-954: plate chest captures all plates before the gear line: "split production or add more furnaces … else it stays stagnant till the chest fills".
- 12-21 S-954: plastic/advanced circuit stranded on private belts, "stopped using logistic chests", so the mall cannot use them.
- 12-21 S-954: exhausted starter mines (iron, steel) not replaced; steel then fed by a requester that drained iron; copper expanded while steel was the bottleneck; one gear assembler for the whole base.

**Power and bots**
- 12-11 S-dc7: planner "isn't considering electrical power"; "temporary bursts … when roboports are deployed, you can ignore the spikes, check for sustained brownouts".
- 11-30 S-b4b: "I am intentionally limiting it to 50 construction and logistic bots, any more and it needs to build on it s own"; "keep the current bot count as is".
- 12-15 S-2fa: if bot-limited, use belts or build bots, "Making more bots should be deffered as far as possible. After mp4."
- 12-15 S-2fa, 11-30 S-b4b: deconstruction can strand bots when a removed chest holds more than storage can take; remove it later, or add central yellow storage.

### 1.3 How runs should work

- Baseline: always a fresh run from the base save for results (12-18 S-34d: "I want to see MP4 happen from base save"). 12-12: "run in the gui … load up a fresh one instead".
- Never idle: 11-23 "It's been idle for a few hours"; "always have one queued next"; 12-21 "why are we waiting for one run to finish, start the next cohort in parallel"; 12-22 "no downtime in between".
- Standard procedure after a change: "Start a small cohort base on it. That is the standard procedure of operation." (12-12 S-dc7), then "do more runs 20".
- Arms: "On the same seed run the multiple variations and 1 control each … common control … like 10 seeds each" (12-01 S-b4b). "8 jobs aren't enough".
- 12-22 S-c87: one big shared change in treated arms plus small tweaks; arm and cohort sizes are the agent's call.
- Do not wait to be asked: "You can take all the execution decisions … find issues, fix them, new runs … Keep working" (11-29); "go ahead and implement these fixes … and start another cohort" (12-22).
- Improvement size: "don't go for incremental improvement, but a massive improvement" (12-19 S-34d); "100x this" (12-14).
- Observers: attach to live runs start to end; do not start them minutes early and "waste tokens waiting" (11-22 S-ad4); same seed across control and tests.
- Watch in the GUI too, to find what logs miss (11-30, 12-11). When the user is listing issues: "Noting down issues … don't take action till I tell you to" (11-28; repeated 12-21: "no actions till I tell you to").
- Host load: run hot is fine ("Don't care about the temp … focus on TPS" 11-27; 12-11); total UPS matters more than per-run UPS (12-21 S-34d, said twice); aggregate UPS must be multiplied by game speed.
- Scheduler: auto-scale, no fixed 4 ("Why just 4, let it auto scale" 12-20); controller should ping the owning thread on completion with no per-cohort approval or cron (12-21).
- Background services: power efficient and idle when no cohorts; Starship services opt-in, Miniship observer on boot (12-21).
- Git: push only when told (10-26, 11-18; carried in briefs).
- Small cohorts: shorten arms by 5 (12-21); 150 cap (11-26); "Why 220???????" (11-26) after an agent applied a sizing rule to a case it was not meant for.

### 1.4 Conflicts and superseded rules

| Topic | Earlier | Later / current |
|---|---|---|
| Hosts | "use starship up to 30" (11-28); hold Starship (11-28, 11-29, 11-30 "Shift everything to miniship") ; "99% of the work … on miniship" | 12-22: **all testing and runs on Starship only** (latest) |
| Requester chests | "no requester chests" for science (11-28 20:27) | 11-28 13:54 allowed "either … belt … or … requester chests" for mall; 12-21 requester OK to bootstrap blue circuits, belt ASAP. Reading: bot supply for bootstrap/mall only, not for steady science feed |
| Science counting | campaign milestones count packs | "packs per second", sustained 1/s each |
| Target order | "Completing the game" (12-14) | "First complete MP4 then rocket" (12-11) still consistent |
| Controllers | A+B, then "only controller A" (11-23); A retired (12-21) | two controllers again, with overlap (12-22) |
| Cohort size | "much bigger" (11-24); 120/150/180 table (11-27) | 40/70 (12-21); agent's discretion (12-22) |
| Bots | 50 fixed | building more allowed by the factory but deferred until after MP4 |
| Speed | 2x (11-27) | 6x (12-14 onward) |
| Verification | frozen matched cohorts | user asked for massive, bundled changes; bundling caused the two 12-22 regressions (below) |
| Approvals | AGENTS.md permission asks for out-of-repo changes | user: "approval should not be needed" for controller pings (12-21) |

## 2. Bottlenecks

Outcome first: in the whole window **no autonomous fresh-base run earned MP4**. Best ever: 13.2/2000 units from C0 and 151.8/2000 from a prepared checkpoint (S-a5c4, 12-02). From about 12-09, hundreds of runs ended with zero science consumed. A *prepared* factory earned MP4 (12-14, 12-18), so the mechanics work; autonomous assembly of them does not. Terminal cause is almost always "stalled".

Recurrence = final messages mentioning the theme (excluding the supervisor), sessions, and distinct days, out of 2,073 messages / 673 sessions. It measures persistence, not incident count.

| Theme | msgs / sessions / days | Fixed? |
|---|---|---|
| Mall: slots, loans, limits, priority | 401 / 201 / 29 | **No.** Fixed repeatedly, still stalls |
| Power: poles, wire reach, brownout, unpowered rows | 302 / 190 / 26 | **No, came back** |
| Copper / cable supply | 307 / 187 / 28 | **No** |
| Steel supply and expansion | 297 / 164 / 28 | **No** |
| Oil, pumpjack, refinery | 233 / 146 / 27 | **No, came back** |
| Provider/passive chest shortage and capture | 172 / 105 / 27 | **No, came back** |
| Pipes funding and routing | 173 / 116 / 27 | Partly |
| Bots, storage | 135 / 77 / 22 | Storage deadlock fixed (12-15), not re-proven |
| Belt routing, crossings, splitters | 119 / 92 / 18 | **No, many point fixes** |
| Roboport coverage and placement | 118 / 71 / 22 | **Fixed then broke** |

### 2.1 Grouped, with history

1. **Finish-what-you-start failure.** Orders are selected and ghosts submitted but never become a connected, powered, producing line. 12-13 S-dc7: "biggest opportunity is making Laya finish what it starts". 12-20 S-34d: "cannot reliably bring everything together". 12-21 S-954: iron expansion "built but never completed" (13 drills installed, not operational). 12-22: blue science attempted by 49/50 runs, built by 2. Never fixed.
2. **No factory-wide planning.** Reacts to individual failures; builds one-off single machines. 12-21 S-954: 222 of 294 rows had one machine, about 80% of belt placements; one placed 268 tiles further to avoid ground. 12-22: bigger rows did not help, about 79% of dedicated machines ended backed up. Forecast/sizing/batch variants: none adopted.
3. **Construction-supply circularity (mall).** Needed item has no mall recipe (37 of 50 pending requirements, 12-21); slots on standby with work pending; borrowed assemblers not returned or kept limits (`<5` condition stuck 27 decisions); reserved stock hoarded (803 belts). Loan/donor/readback fixes on 11-24, 12-09, 12-12, 12-15, 12-19; still the top item on 12-22.
4. **Chest supply and outlets.** Steel-plastic-provider chest cycle "broken" 12-14; chest shortage again 12-19, 12-22 (smelters waiting 47-64%, fixed to 0-24% in smoke), and the fix for it (duplicate-cell menu filter) **stalled 27 of 40 runs** on 12-22.
5. **Plate distribution.** Outlet takes all plates: fixed 12-19 (donor/outlet limits), user saw it again 12-21, fix on 12-22 (plate splitter) **blocked refinery expansion in 29/30 runs** with 2,845 refusals: the worst single regression of the month.
6. **Steel.** Expansion offered in only 9/40 runs (12-21); selected 228 times and never built (12-22), 214 of them needing just 1-2 drills; outlet-room reservation held the outlet tiles (12-22).
7. **Power.** One invalid route caused 78 repeat failures (12-18); 16-tile wire planned with 9-tile poles; fixed for wave 2 ("zero wire-reach errors across 2,535 decisions"); then 12-19 funding, 12-22 poles planned on cliffs, 14 unpowered rows including both blue assemblers, coal-mine power check inspecting 4 wrong positions, incomplete steam expansion (23 attempts). 11-of-19 brownouts not bot-related (12-11).
8. **Roboports / logistic coverage.** 7,311 plates stranded outside coverage (12-19); 26/80 runs ended short of a roboport (12-21); placement rewrite cut ports 35% and logistic overlap 97% (12-21, real win) but 12-22 "incorrect roboport coverage … all 10 missed plastic checkpoints".
9. **Oil/pumpjack.** Same pumpjack shortage 136 times in one run (11-29); refinery siting 165 blocked attempts (12-19); pumpjack fault again 12-22 (`bac5d652`).
10. **Belt routing.** All 304 plate branches and 311 splitter branches exit south (12-21, hardcoded); foreign belt feeds, neighbour merges, iron crossing, double-underground bypass, detours each fixed separately in waves 3-14.
11. **Resource exhaustion.** Starter mines run out with no replacement (12-21). Not fixed.
12. **Repeating the same failed action.** Over half of failed operations repeated an earlier failure (12-14); 68 failed AC repairs despite thousands of cables; 2,845 identical refusals (12-22). Partly mitigated with deprioritisation rules.
13. **Lab delivery / research.** Red made but not delivered (265 produced, 0 consumed on 12-18); blue never arrives so labs consume nothing. Purple reached a lab occasionally; all four packs never at once except replays.
14. **Simulation throughput / thermals.** 6x not sustained with 4 worlds (4.28-4.59x); 12 worlds gave about 3,400 aggregate UPS at about 95 C (12-20/21). Controller bugs: shrank 16 to 8 (12-21), dashboard UPS multiplier broke twice (12-20, 12-22).
15. **Planner/decision latency.** "Decision rate is still quite slow" (11-28), "planner is very slow" (12-21). Speedups on query cost (12-14) with no measured end-to-end effect.
16. **Code bloat/coupling.** 169 Python functions across 42 files with embedded Lua (12-14); user 11-30: things routed "in a way we are not able to understand".

### 2.2 Recent campaign scoreboard

| Campaign | Runs | Result |
|---|---|---|
| 12-12 S-dc7 | 76 | 0 MP4; 75 stalls; best 52R/184G/98B/0P |
| 12-14 steel-40 | 40 | 40 stalls, no research |
| 12-19 waves 1-14 (two drives) | ~68 | no consumption; Wave 7 once made all four packs, not reproduced |
| 12-20/21 modular 80 | 80 | all stalled; no blue |
| 12-21 roboport 40 | 40 | all stalled |
| 12-21 compact 40 | 40 | 40 stalls; geometry better, progression not |
| 12-22 supply 50 / sizing 50 | 100 | all stalled, nothing adopted |
| 12-22 integrated 40 | 40 | regression, no science in 30 treatments |
| 12-22 supply-chain 70 | 70 | science back in one arm; 27 stalled early from a new rule; no MP4 |

Pattern: fixes validated on unit tests or saved-world replay, then fail in fresh runs. "939 fast tests passed" accompanied nearly every wave with zero progression change.

## 3. Process waste

- **Polling.** Supervisor S-ecf: 927 turns, 571 (62%) "nothing to report", 549M tokens (97% cached). Same prompt text re-sent 216 times; Starship hold re-sent 126 times; 140 "keeping chat alive" turns (11-25 request) (S-1c8 audit, 12-02).
- **Token load.** Five large Codex rollouts total about 1.83B tokens (almost all cached input): 549M, 228M, 227M, 775M (S-34d, 38 compactions), 55M. An agent audit put all Codex sessions at about 3.18B up to 12-02, two sessions holding 46%.
- **Supervision instead of work.** S-34d 12-19..22: dozens of "wave is running, next check at HH:MM" turns; many waves ran 4 jobs with 20-40 minute windows, shorter than the earlier first-purple time.
- **Evidence bookkeeping.** S-465 wrote 60+ closeout/receipt turns, repeatedly "validates but remains provisional pending the native matched trace"; several treatments never exposed (bridge feature, parallel bank, 47 Track B runners missing `--optimizer-blocks`, so the large modular experiments tested nothing).
- **Idle hosts.** Reboots, power cut, port clash from ephemeral range, five failed preparations blocking 220 jobs, waiting on user decision (11-26), strict completion dependency leaving 6 of 11 slots idle (12-21), 90 min idle plus reboot (11-21), no cohorts for long stretches 11-30..12-05.
- **Orchestration failures.** Rate limits (11 Claude sessions ending on the error by 12-02; 9+ of ~27 auditors died 11-14), unsupported model/provider errors, auth failure retry (12-21), Antigravity quota, "model at capacity", context handoffs with thousands of omitted items, cancelled delegates, messages to a retired controller. One structural review took 7 sessions over about 16 h.
- **Side quests** inside the project window: scheduler UPS/thermal tuning, dashboard unlock/lock and UPS maths, boot-service power saving, completion-ping hooks, GUI CPU priority, replay viewer.
- **Self-inflicted regressions** from bundling untested changes (12-22 plate split, menu filter). The reviewing agent stated the split had never run live when bundled.
- **What did move:** mechanics proven by prepared-factory MP4; 5.61x science consumption on a prepared factory (12-14); roboport efficiency (12-21); central storage fix (12-15); compact layout removed blocked expansion 6/45 to 0/167 (12-22). None moved fresh-run MP4.

## 4. Targets

**MP4** = research `mining-productivity-4` (about 2,000 research units per S-a5c4), needing red, green, blue and purple packs, earned by the autonomous system **from the fresh base save** ("MP4 happen from base save", 12-18). Repo label: strict C9. Proxy checkpoints do not count.

**Space target**, the user's own words:
- 12-11 S-dc7: "I want to achieve MP4 and sending a rocket to space ASAP" then "First complete MP4 then rocket".
- 12-14 S-2fa: "Main priority should be improving … how far it can get, how many things it can build. Completing the game That's the main priority Also, letting it handle more 6x simultaneously."
- 11-28 S-b4b: "We want to beat Factorio 2.1".
- 12-22: "struggling … to reach the MP4 and space target".

The user **did not** define it further (not space platform, not space science). Engine fact reported by an agent (11-28, from shipped `space-finish-script.lua`): with Space Age on, which the cohort and training saves use, **launching a rocket is not victory**; victory is a platform reaching `solar-system-edge`. Agent ladder: rocket-silo, rocket launch, space platform, space science, planets, edge. So: stated near goal = MP4 then a rocket launch; stated end goal = complete the game. Confirm with the user which "space" milestone gates the rewrite.

## 5. Proposed, never completed, relevant to a rewrite

| Idea | Status |
|---|---|
| Modular planner / full-factory optimizer (independent blocks, material balance, shared resources, upgrades; Oct 30-Nov 2) | Built partly; one red block ran at design 0.2/s; never offered across 16 runs/775 decisions; large tests had it off; 12-20 integration showed no clear gain |
| Dedicated-line ladder: intermediates leave the mall by demand (user 11-29/30) | Partial (some rows); mall still makes intermediates |
| Rate-based sizing, 1/s all packs with 20% headroom (12-21) | Plan written; rows sized ad hoc; 1/s never demonstrated |
| Whole-factory layout with reserved expansion corridors, buses, lab district (user 12-10, 12-21) | Lab grid reserved (3x3), corridors partial; no whole-base blueprint |
| Backward planning from the lab; reserve delivery routes before placing producers (S-2fa 12-14) | Partial |
| Persistent construction tracking: order, funding, placement, power, delivery (S-dc7 12-13) | Not built. Likely the single most important missing piece |
| Recursive bottleneck recovery / "why is this pending" chain (user 12-12, agent 12-13) | Partial observability only |
| Finish-before-expand gate (user 12-12) | No evidence it was enforced |
| Coordinated factory-wide expansion instead of per-failure reaction (S-dc7 12-11) | Not built |
| Power and roboport as first-class planned budgets | Patched, not unified; planner and construction disagreed on substations (12-18) |
| Batch planning / predictive mall batching / temporary batches | Tried as variants, not adopted |
| Slim mod to Describe / Observe / Apply / Reconcile; strategy and geometry outside; drop embedded Lua in Python (S-2fa 12-14 proposal) | Proposed; only performance changes followed |
| Delete half the codebase; bugs as property tests; formal invariants (user 11-28; Lean 12-07) | Asked; no verified outcome found |
| Learned policy: AWR dataset of 212 trajectories / 92k decisions (11-28) | Offline imitation only; no gameplay gain shown |
| Cheap simulation: stepped (unpaced) execution, saved-world replay, headless fixtures | Stepped mode proposed 11-18; replay used heavily for validation but no fast factory simulator for planning search |
| More bots (manufactured) | Deferred by user until after MP4 |
| Blue-circuit / sulfuric acid plant, rocket silo, space | Planned only |

## 6. What this suggests for the rewrite (auditor's view)

1. Start from a rate-balanced whole-factory plan with reserved corridors, power and coverage; incremental greedy siting produced most of the belt, pole, roboport and blocked-expansion failures.
2. Treat every build as a tracked transaction with a postcondition (producing at the sink), with diagnosis of why not.
3. Bootstrap the mall as a closed set with no missing recipes and no borrow/return state.
4. Gate changes on fresh-run progression, one factor at a time, not on unit tests or replays.
5. Make completion events replace polling; keep supervisor state in files, not repeated prompts.
