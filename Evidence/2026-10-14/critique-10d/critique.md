⚠️ Partly degraded: the critique was run from source and existing screenshots, not the live app. The demo accounts in ~/vb_demo_login.txt returned 401 on the local API (port 8100, vb_db); they belong to a UAT database. So no new screenshots were taken, and the browser detector overlay was not run.

Method: dual-agent. Assessment A was the design review; Assessment B was the detector plus a mechanical scan of the `sx` styles. They ran sequentially and in isolation.

Target: Business functions screen, i.e. the process chart and the process panel (`frontend/src/features/processes/`). It was reviewed after slices 10d and 13a merged.

Visual evidence used:
- `Evidence/2026-10-13/slice-10d/`: s10d-01, 02d, 03b, 04, 07a, 07c, r1-1100
- `Evidence/2026-10-13/slice-13a/`: s13a-03, 11b
- `docs/mockups/` 01 and 03

# Design Health Score: 29/40 (Good). It was 23/40; the target is 30 or more.

| # | Heuristic | Before | Now | Key issue |
|---|---|---|---|---|
| 1 | Visibility of system status | 2 | 3 | The unsaved-count footer, the ✓ flash and the DFD light are good. The panel never says when it was last saved or by whom (mockup 01 shows "Saved · v4"). |
| 2 | Match with the real world | 3 | 3 | Consultant vocabulary. "Not set · Set", "Partly" and the 10.5 px "DFD •" chip are cryptic. |
| 3 | User control and freedom | 3 | 3 | Leave guard (Save / Discard / Keep editing), Escape. "Done" looks like a save but only closes. |
| 4 | Consistency and standards | 2 | 2 | Three save models. Two heading systems: the accordion title, then an uppercase SectionLabel repeating it inside ("Solutions 0" then "SOLUTIONS"). |
| 5 | Error prevention | 3 | 3 | Confirmations; "Retire requirement…" hidden; Save & next blocked while a draft is open. |
| 6 | Recognition over recall | 2 | 3 | The tiles show the facts at a glance. Tree names get cut to "C…" since 13a. |
| 7 | Flexibility and efficiency | 2 | 3 | Ctrl/Cmd+S, Save & next, collapsed sections remembered. No next/previous-process key. |
| 8 | Aesthetic and minimalist design | 1 | 3 | Clear ranking now. Leftovers: Solutions and FRs open by default even when empty, duplicate headings, two amber dots on "Started by". |
| 9 | Error recovery | 3 | 3 | Partial-save errors name the part that failed; the conflict dialog lists the unsaved values. |
| 10 | Help and documentation | 2 | 3 | Help paragraphs moved behind (i) tips. The save-model rule lives only in a tooltip. |
| **Total** | | **23** | **29** | **Good. One point short of the target.** |

**Cognitive load: 3 of 8 checks fail (was 7 of 8).**
- **Failing checks:**
  - **Too many choices:** the header has 5 controls and the tree toolbar has 6.
  - **Working memory:** the user has to remember three save rules, and the Data count does not match its editor.
  - **Progressive disclosure:** 13a's `OPEN_FIRST` opens Solutions and FRs by default.
- **Visible actions:** about 17 in a to-be panel, about 12 above the fold at 1440×900. That is close to the old 19, but they are now ranked and grouped rather than flat.

# Item by item against the 23/40 critique (2026-10-13)

| Previous finding | Status | Evidence |
|---|---|---|
| **P0 Panel was three stacked screens with duplicates** | **Mostly fixed** | One RACI on a to-be process, through the BR (D-64). One Retire, in the ⋯ menu. Coverage tile gone. FR list appears once. Purpose and Data processing are collapsed under Description. **Still open:** the Data tile counts step rows plus BR rows (union, DR10d-D4, `HowItRuns.jsx:56-60`). Its editor shows an empty CRUD grid plus a second list, "Recorded on the DFD". In s10d-02d the tile says "2 in · 1 out" while the grid says "No data yet". |
| **P0 No hierarchy, tiny labels** | **Mostly fixed** | Name is 20 px, requirement 16 px, labels a static 13/600, input label 12.5 px. **Still open:** the scale is 4 sizes in the spec but about 8 in the panel, and about 16 across processes + kit (Assessment B). The 13a criterion pill is 10.5 px (`DfdLight.jsx:68`), which breaks acceptance criterion 2 ("no label below 12.5 px"). The kit `Code` chip is 11.5 px (`kit.jsx:227`). |
| **P1 Chart/panel width** | **Partly fixed** | Independent sticky scroll; side by side from 1100 px, with "← Chart" below that. **Regressed in 13a:** the light plus the BR chip on a row cut the name to "C…" (s13a-03). The full-name tip only works on hover (`ProcessesPage.jsx:87`). At 1100 px the header controls wrap (s10d-r1-1100). |
| **P1 Two save models, no signal** | **Partly fixed** | Unsaved-count footer, a "saves on its own" caption and a ✓ flash. But the performer and new-trigger editors have their own Save, and Done does not save. That is a third model, explained only in the `run.info` tooltip. |
| **P2 Always-on empty states and help, amber alert, trigger overflow** | **Mostly fixed** | Alerts gone; empty tiles show a dot. **Still open:** "A process step has no children." is always on (`ProcessesPage.jsx:405`). Empty-section paragraphs show because sections open by default. Two amber dots on "Started by". |

# Design specificity
Authored for this product. "How it runs" (performer, trigger, Accountable, data in/out) is how a consultant actually interrogates a process. The DFD readiness light ties the chart to the DFD and points at the tile that fixes the gap. The type-coloured codes and stepped level badges follow the mockups. What still feels stock is the MUI accordions, and the uppercase small-caps labels left over from the old BR page inside the editors.

# Deterministic scan
- `detect.mjs` found **0 findings** in `features/processes`, `features/requirements` and `components/kit.jsx`.
- It does read JSX `className`; a test file proved that. But it ignores `sx` and style objects, which is where all the styling here lives, so 0 is a coverage gap, not a clean bill.
- The mechanical supplement found:
  - About 16 distinct font sizes. The smallest is 9.5 px on the DFD canvas (`DfdPage.jsx:98`; not this screen, and it scales with zoom).
  - Small muted text at `DfdPage.jsx:81,112,115,154` and `DfdListPage.jsx:52`.
  - `ListRow` (`kit.jsx:213-219`) is a clickable Box with no role, tabIndex or key handler; it is used keyboard-inaccessibly at `DfdPage.jsx:321,455`.
  - Hover-only `TruncName` (`ProcessesPage.jsx:87`).
  - No hex literals outside `theme/`, and no `dangerouslySetInnerHTML`.

# What's working
1. **The ranking is clear.** Name, then requirement, then "How it runs" tiles, then collapsed detail. It matches the order a consultant works in.
2. **Data-loss safety is strong.** The leave guard covers node switch, in-app links, Back/Forward and tab close. Partial-save messages name the failed part. Tile editors stay mounted.
3. **Readiness is woven in.** The DFD light and marks read the server's verdict and point at the fixing tile, with text, icon and colour together (D-50).

# Priority issues
1. **[P1] Tree names collapse to "C…" when the light and the BR chip share a row.**
   - *Why:* the tree is the navigation, and two processes become indistinguishable.
   - *Fix:* give the name a minimum width of about 10ch. Drop the BR chip on rows that show a light, or make the light icon-only with an aria-label. Show the full name on focus too.
   - *Where:* `ProcessesPage.jsx:82-118`.
   - *Command:* /impeccable layout.
2. **[P1] Three save models in one panel.**
   - *What:* text waits for Save; ticks and links save instantly; the performer and trigger editors have their own Save; Done only closes.
   - *Fix:* make the performer and trigger editors save as you go, or fold their Save into one "Save & close" that replaces Done. Put a one-line caption in each editor, not in a tooltip.
   - *Where:* `HowItRuns.jsx:153-160`, `i18n/en.processes.json` `run.info`.
   - *Command:* /impeccable clarify.
3. **[P2] The type scale has drifted, and the 10.5 px DFD criterion pill breaks acceptance criterion 2.**
   - *Fix:* panel tokens of 20 / 16 / 14 / 12.5. Move the pill and the small light to at least 12.5. Decide the kit `Code`/`Tag` chip size (11.5/12) once, kit-wide.
   - *Where:* `DfdLight.jsx:35,68`, `kit.jsx:137,148,227`, `NodePanel.jsx:41`.
   - *Command:* /impeccable typeset.
4. **[P2] 13a undid part of the progressive disclosure, and headings are duplicated.**
   - *Fix:* open a section by default only when its count is above 0. Add a `bare` prop so BrSolutionTags, BrFrLinks, CrudGrid and BrRaci drop their inner SectionLabel inside the panel.
   - *Where:* `PanelSections.jsx:16-26`; `features/requirements/BrSolutionTags.jsx`, `BrFrLinks.jsx`, `CrudGrid.jsx`, `BrRaci.jsx`.
   - *Command:* /impeccable distill.
5. **[P2] The Data tile's count disagrees with its editor.**
   - *What:* the union is by design (DR10d-D4), but the reader sees "2 in · 1 out" over "No data yet".
   - *Fix:* the tile counts the requirement's CRUD rows, plus a separate caution like "+1 on DFD only".
   - *Where:* `HowItRuns.jsx:56-60`.
   - *Command:* /impeccable clarify.
6. **[P3] Small layout faults.**
   - At 400 px about 330 px of chrome comes before the panel.
   - At full scroll at 1440 the panel's top line is clipped (s10d-07a).
   - At 1100 px the header wraps.
   - *Command:* /impeccable adapt.

# Persona red flags
- **Alex (power user)**
  - Save & next is disabled when nothing is dirty, so a read-through review means clicking the tree.
  - No next/previous-process keys and no tile shortcuts.
  - ⋯ actions have no accelerators.
- **Sam (keyboard / screen reader)**
  - Opening a tile does not move focus into its editor, and Done does not return focus to the tile (`HowItRuns.jsx:126-130`).
  - Truncated tree names are mouse-only.
  - The DFD-mark tooltip sits on a span that cannot take focus.
  - `ListRow` rows on the DFD page cannot be reached by keyboard.
- **Fortience consultant capturing processes live in a workshop**
  - Unsure whether a picked performer is saved.
  - On a new process, amber dots and "Partly" read as failure in front of the client.
  - There is no "add next sibling" from the panel, so it is back to the tree's Add dialog every time.

# Minor observations
- On the Accountable tile, "Not set · Set" makes "Set" look like a link inside a button.
- The as-is Purpose field has no placeholder (s10d-03b).
- The mockup's "Changed since v1.2" baseline status is absent from the header.
- The whole L1–L5 legend is `aria-hidden` (`ProcessesPage.jsx:346`), which is borderline.

# Questions to consider
1. If "How it runs" saves as you go, why does the requirement text wait for Save? Would autosave with an undo snackbar remove the footer altogether?
2. Does every tree row need a BR chip now that the header shows the BR, or is the light the only per-row signal that matters?
3. Would a workshop "capture mode" (name → requirement → performer → Enter for the next sibling) beat further panel polish?

# Path to 30 or more
- Fixing issue 1 lifts H6 to 3 or more and protects H8.
- Fixing issue 2 lifts H4 to 3.
- Either one alone reaches 30/40. Both together, plus issue 4, plausibly reach 32.
