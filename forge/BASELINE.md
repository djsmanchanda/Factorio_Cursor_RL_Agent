<!-- Path: forge/BASELINE.md | Purpose: Identify the shared Forge branch, evidence for its fixes and the unfinished experiments. -->
# Forge shared base · 26 December 2026

Branch new work from **`codex/forge-session-1226`**. Both hosts have a local copy. Check the commit before comparing results.
Keep the existing experiment branches as evidence. A new trial should take only its intended change onto this base.

## What's in the base

| Change | Source | Evidence at consolidation |
|---|---|---|
| Leave iron and batteries for accumulators on Fulgora | `0b361159`, merged at `1ea611a5` | Four matched replays on two saves. Aquilo discovery rose from 18.0% to 53.6% on rich and 26.7% to 66.9% on kit. Neither finished. |
| Start Gleba with four wild eggs and breed the rest | `3755240c` through `028aff32`, merged at `0f590fee` | On rich305, the 1.5M and 1.8M replays to 2.3M produced 555 and 456 agricultural packs. Both controls produced zero. A yumako shortage can still stop the colony. |
| Keep early landing supplies out of pad trash | `a53e50f9`, merged at `b9269693` | In `pad26-zero-*-rich-1`, the control misplaced 11 roboports and two storage chests. The fix built the first port 15k ticks after landing and raised the piece count at +72k from 36 to 86. |
| Replace missing belts and pipes on started colony jobs | `f275b756` | The Aquilo fixture stalled on a missing belt in `chips26-a`. A later fixture made packs but lost power. The isolated regression fails before the repair and passes afterward, including partial stock and engineer absence. |
| First hours, rocket loading and liner unloading | `design/forge-next` through `8be13d35` | Ten changes and their evidence are listed in the 17:30 IST entry in [CURRENT_STATUS.md](../CURRENT_STATUS.md). The merge keeps dry-ground nest selection and clears rejected dig targets without discarding unrelated sites. The offline regression checks both. |

The colony repair was the only change to the playing mod between `b9269693` and `dff5b2b9`. The [robot probes](probes/robots/README.md) and [Fulgora census](../tests/forge_fulgora_census.lua) run separately.
The robot coverage analysis requires the extra observations in `f1551b52`. A missing observation leaves coverage unknown.

## Compare like with like

- **Earlier control** · `valid26-*` used `b6c1b8c2`. All five maps reached 5.3M ticks, with zero Aquilo discoveries. The two rich seeds, rich305, plain and playground all count.
- **Three fixes** · The five held `comb26-*` tickets contain frozen copies of `b9269693` with a 6.0M limit. Compare the first 5.3M against the controls and report the extension separately. Releasing them will still test that older build.
- **Redesign on the shared base** · Use fresh games on all five maps. Compare through 5.3M with `valid26-*` and keep the 6M extension separate. This comparison includes the three fixes and colony repair as well as the redesign. To isolate the redesign, use `dff5b2b9` as the control. A prepared edge flight does not demonstrate a win from scratch. No campaign win was observed.

`yield-long-{base,fix}-{rich,kit}` has one replay per arm and save. Counters already included 55 packs on rich and 19 on kit when the replays began.

| Save | Window | New electromagnetic packs, control → fix | Cumulative, control → fix | Brought home, control → fix |
|---|---|---:|---:|---:|
| rich | 2.6M to last report near 6M | 899 → 2,442 | 954 → 2,497 | 853 → 2,185 |
| kit | 2.85M to last report near 6M | 839 → 2,201 | 858 → 2,220 | 742 → 1,857 |

The last fixed kit report was at 6,002,400. At a strict 6M cutoff it had made 2,199 new packs, 2,218 cumulative.
On rich, eggs ran out around 5M. Roughly 700 more electromagnetic packs arrived without further Aquilo progress.
In the separate Fulgora fixture, drills waited for belt space 74–86% of the time. Check the sorting line before attributing low throughput to ore supply.

## Work kept separate

| Experiment | Preserved source | Reason |
|---|---|---|
| Scrap island railway | `claude/forge-fulgora-rail` · `7e62aa6d` | The layout test uses approximate bends. Offline planning passed a numeric pad slot count to a table iterator, allocated 24 rails from 12 and allowed pickup with work queued. A disconnected train could disable local recovery. Require funded construction and an actual scrap delivery. |
| Edge campaign after the repair | `claude/forge-edge-campaign-1226` · `2e62477a`, `2bd8f18e`, `cd57a063` | Mocked travel retained a Gleba order over Fulgora and hit a missing hub during second-ship construction. A direct merge conflicts with the egg startup sequence. Any added fiber chamber must wait for the first egg feed. Ammonia flushing still needs engine evidence. |
| Personal deliveries and early robot changes | `3d85c497`, `01aed0e9`, `b60af085`, `f517769f`, `f1551b52` | First-flight results were mixed for deliveries and four ports. The camp change delayed all five measured rides. Keep the alternate telemetry format separate. |
| Alternative liner route, early pickup, scrap top-up and scarce-pack policy | `2d20a3f1`, `221efff2`, `6448dd7f`, `50ce5052`, `8770aac8` | Later Fulgora arrivals, fewer packs home, an untriggered top-up or no clear benefit. |

The two experimental tips passed their individual offline suites. A temporary integration with the fiber chamber delayed also passed 53 tests. Additional targeted probes exposed the failures above.
The full seven-session record is local in `docs/handoffs/forge-results-20261226.md`. Its historical queue instructions and earlier branch heads describe the time each report was written.
