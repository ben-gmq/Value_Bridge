# G3.5 (d) piece 2 — the model change (UF-3, UF-4): plan, 2026-12-23

**Status:** plan only. Nothing is built, no migration exists. **Design:** `apple`, from the code; no database was run for it.
**Background:** `g35d_feedback_analysis_2026-12-23.md` §4. **Starts when** the earlier branch is on `main` and its migration
claim is free. Migration numbers below follow 0094, the business-function upload (BU-1); check `main` again.

## 1. What changes for the user

- A BR lists its systems. Each has a verdict: **not judged, fit, gap, not used**, and a reason.
- A BR can be marked **"no system needed"**.
- An FR names one system, or none yet. An interface FR names none: it has a source and a target.
- Solutions disappear from the menu, the BR and FR pages, imports and reports. Old rows are deactivated, never deleted.

## 2. Rules, and who enforces them

| Rule | Where |
|---|---|
| "No system needed" and a live system on the same BR exclude each other; a "not used" system may stay, as the record of what was ruled out | Database; the app names the systems |
| No live link to a retired BR or system | Database |
| An interface FR has no system of its own | Database |
| "Not used" needs a reason | Database |
| A system marked as-is only: "not judged" and "not used" allowed; fit, gap and an FR refused until it is marked "both" | App, with a consistency line |
| An FR on a system that its BRs mark "not used", or do not list | Warning, never changed automatically |

## 3. Database: three migrations, one merge, hash spec 7 → 8

1. **0095** — the verdict list `BR_SYSTEM_FIT` (a system list, four fixed codes with behaviours); `business_requirement.no_system_needed`
   and its shadow column; the unique targets the guards need.
2. **0096** — `br_application` (BR, system, verdict, reason; one row per pair, a re-link restores it) and its shadow.
3. **0097** — `function_requirement.application_id`, its guards and its shadow column.

- `solution_id` stays on the FR and in the FR's hashed list: `freeze_set` requires a later list to extend the earlier one.
  Old baselines keep their digest, because it uses only the columns known at their own spec. **Pin specs 6 and 7 in
  `test_hash_spec_pins.py` before the bump**; the pins stop at 5 today.
- `br_application` retires and restores with its BR's step (`step_retire`), is gated by APPLICATION in a freeze, and needs no
  change in the purge.
- **Left for later:** a fourth migration that lets a change request's trace record "BR → system". Change requests are hidden;
  it must be built before they are switched on.

## 4. Taking solutions out

**The new server starts empty, so there is nothing to move there.** The move is a one-off script for databases that already
hold solutions: development copies and Ben's demo, the demo only on his word.

One transaction per project; a rerun changes nothing; a project with an open removal request is skipped and named. Order:

1. Copy: each live BR → its live, not rejected solutions → their systems becomes a BR–system row, "not judged". Do the same,
   as retired rows, for BRs retired with their step.
2. Set the FR's system where its solution has exactly one. Clear the solution on live **and retired** FRs, or a retired FR
   could never be restored.
3. Clear the solution on risks. They point at solutions too, and block the retire. This was not in the earlier analysis.
4. **UF-2:** deactivate benefit shares, **wave shares, dependencies (both ends)**, BR–solution and system–solution links.
5. Check that nothing live points at any solution; if something does, undo the project. Then deactivate the solutions and
   switch the component off.

Waves and benefits themselves stay live. A database backup is the way back; there is no undo tool.

**Listed for a person, never guessed:** a solution with several systems (the FR is left open), with none, a rejected one, and
an interface FR without source or target.

**Four code changes must ship with it,** or the move breaks something:
- Benefits and Waves no longer require Solutions, or the next settings save switches Solutions back on.
- The wave table freezes with Waves alone, or live waves silently leave the next baseline.
- The freeze check also looks for live wave shares and dependencies while Solutions is off.
- Restoring a step skips a BR–solution row whose solution is retired. Otherwise **no step retired before the move could be
  restored.**

## 5. What reads solutions today and moves over

| Area | Change |
|---|---|
| Requirement and FR pages, FR list, system page | pick systems directly; the verdict on the BR |
| FR import | "Solution number" becomes "System code"; an old file is refused with a clear message |
| Coverage | the six solution lines become four: BR without a system, FR without a system, FR on a system not used, FR on a system its BRs do not list |
| Traceability, system gap, migration map, DFD systems | read BR–system |
| Change intensity | "changed" means a BR with a system in use or an FR |
| Organisation impact, stakeholder engagement | off since PS-6; same rule |
| Solution matrix | removed from the menu; its control rule off |
| Effort (hidden) | leaves out FRs on a system not used, instead of FRs under a rejected solution |
| Templates, demo data | Solutions off in every template |

The first comparison with a baseline frozen before the move shows solutions as removed and tagged FRs as changed. Expected.

## 6. Steps and time

My own working time, tests included, waiting for approvals not included. **A guide, ±50%.**

| Step | Time |
|---|---:|
| Pins, three migrations, models, freeze set, rules | 75 min |
| Pages and imports | 65 min |
| Reports, DFD, controls, templates | 60 min |
| The move script, tested on a copy | 30 min |
| Design documents, Sara's review and fixes, browser check, full suite | 50 min |
| **Total** | **about 4 h 40 min** |

## 7. Choices taken as recommended

Ben asked for recommendations to be followed (2026-12-23). Ren confirms these with the plan:

1. Fit and gap are not allowed on a system marked as-is only.
2. A reason is compulsory only for "not used".
3. Old coverage and allocation notes are copied into the reason, with the solution's number in front.
4. Systems of a rejected solution are listed, not copied: rejecting the solution did not reject its system.
5. Risks lose their solution and gain nothing in its place for now; Risks is hidden.
6. Benefit shares per solution go inactive; the new unit is chosen when Effort and ROI come back.

## 8. Business functions from Excel — overtaken

**Decided and built separately, 2026-12-23 (BU-1…BU-3): add, change and delete.** The text below is the earlier proposal.

**What it adds:** one more target on the existing import (template, check, preview, commit). One row per function: the chart
code of its parent or its own level path, name, process yes / no, purpose, requirement text. The service that creates one
function already has the form an import needs; a process creates its BR by itself. **It also needs a small migration:** the
import tables accept only a fixed list of kinds.

**Recommended size, if wanted:** new functions only. Changing, moving and removing stay on the screen; those are the hard part.
About 90 minutes more, ±50%.

**Risk to 2026-12-30:** small in working time. The real cost is one more thing for Ben to check, and a migration that has to
wait for this one. Recommendation: build it after the model change, and only if that is merged by 2026-12-26; otherwise after
go-live. Until then functions are typed on the screen.

## 9. Risks

- **The date.** Nothing starts before Ben has looked at piece 1 and it is on `main`. If this piece is not on `main` by
  2026-12-28, move go-live rather than put client data into the old model: baselines frozen there make the move harder.
- **Not checked:** how many solutions in existing databases have several systems; the archive check of an old baseline after
  its tables gain columns. Both are tested in the first two steps.
