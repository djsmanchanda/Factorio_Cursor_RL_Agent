<!-- Path: forge/result-collection.md | Purpose: Explain the memory contract for simultaneous games and reproducible result collection. -->
# Collecting cohort results

A launch reserves `code/NAME` on the simulation host before copying any inputs. Choose a fresh
name even if a previous attempt stopped during setup. The worker records finished arms in
`cohorts/NAME.partial`. Only a normally exhausted sweep with every planned arm publishes
`cohorts/NAME.json`. A game can finish with a nonzero exit code inside a complete sweep.

`--wait` checks the unit state and matches every row against the frozen arm names and
configurations. Remote collection stages the summary and logs locally. An identical repeat
is allowed. A conflicting local summary or log stops collection and leaves that file intact.

`cohort.py` lets the game return its exit status and directory, then reads complete lines of
`script-output/forge.jsonl` once. Only the most recent report and the latest tick for
each named milestone matter to the summary. A crash with no log still produces a result.
A trailing partial write is ignored. Invalid complete lines still raise an error.

Use `forge.iter_rows(directory)` for this pattern in new analysis code. The normal
`forge.run` and `forge.rows` APIs still return lists. For a sweep that will read logs from
disk, pass `load_rows=False` to avoid creating lists in the worker threads.

On 26 December 2026, two retained 5.3M-tick runs, `valid26-playground` and
`valid26-plain-1716983420`, gave identical summary fields with the old and new readers.
In separate Python 3.11 processes, retaining both decoded logs as the old sweep did
peaked at 807,240 KiB RSS versus 18,380 KiB for the streaming summary. This measures
the Python collector alone. Direct FIFO runs do not use it.
