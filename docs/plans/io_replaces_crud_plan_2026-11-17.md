# Plan — input / output data replaces the CRUD grid (PS-8)

**For:** Ben · **Status:** plan, one decision open — nothing built on the server yet.
**Already on screen (branch `slice/launch-hide`):** the CRUD grid is hidden; every process edits its own input and
output data, shown by name on the process panel and under each process row of the chart.

## Why the server still needs work
The CRUD rows (`BR_DATA_ENTITY`, and `BR_DATA_FIELD` per attribute) are still read by:

| Where | What it does today | Change |
|---|---|---|
| Data entity page, "where used" (`services/data_entity.py`) | lists requirements through CRUD | read the processes' input / output instead |
| Coverage report, "requirements with no output data" (`services/reports.py`) | reads CRUD — every new requirement shows as missing output | read output data |
| Control rules `master_data_candidates`, `data_migration_map` (`services/control_reports.py`) | count entities through CRUD | read input / output |
| Removing an input / output (`services/step_io.py`, and a database rule) | **refused while a CRUD tick still uses it** ("Still needed by BR-…") | see the decision below |
| Freeze check `crud_without_io` | stays — old CRUD rows must still match an input / output | none |
| Baselines | old CRUD rows stay frozen in every version | none |

## The decision — what happens to the old CRUD ticks?
Projects 1 and 2 hold CRUD ticks from before. While they exist, removing the matching input / output is refused.

- **(a) Retire them all once, now.** A one-off script, recorded in the audit trail, soft-retires every live CRUD row
  (they are hidden anyway). Buys: removing data just works; nothing cascades in normal use. Costs: the next version
  comparison against an older baseline lists those CRUD rows as removed (one-time noise).
- **(b) Retire them as you go.** Removing an input / output also retires the CRUD ticks that depended on it, in the
  same save. Buys: no bulk change. Costs: a new cascade the VB law forbids today (law 1) — needs your explicit OK and
  the database rule changed.
- **(c) Keep the refusal.** Costs: a confusing message about a grid you can no longer see.

**Lilly recommends (a).**

## Size and risk
About 1.5 days after the decision: the four readers moved to input / output, tests for each, the one-off script with
its own test. **Grade 2** — reports and control rules a client reads would be wrong if a reader is missed; proof is
one test per reader comparing old and new answers on the same data. `apple` reviews the reader list before the build;
no new table, no migration for (a).
