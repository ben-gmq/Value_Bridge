---
target: Business functions screen (process chart + panel) after 10e
total_score: 29
max_score: 40
na_heuristics: 
p0_count: 0
p1_count: 2
timestamp: 2026-10-13T18-27-18Z
slug: frontend-src-features-processes
---
Method: dual-agent (A: abd00bdedf0ff6c18 · B: a549a86e72ed575f3), run one after the other in isolation; A finished before B's detector output was read.

Target: Business functions screen — process chart + ranked process panel (`frontend/src/features/processes/`), after slice 10e (c99b75b..c8bd167). Live UAT build http://localhost:5182, logged in as uat.editor; no data changed (one probe edit was discarded through the leave guard). Viewports 1440×900, 1100, 945, 400. Screenshots in this folder (`critique-10e-NN-*.png`, `critique-10e-B*-overlay*.png`).

Caveat: the app was in **light** theme in that browser profile; dark (the D-51 default) was not re-checked. Contrast figures are for light only.

# Design Health Score: 29/40 (Good) — unchanged; target ≥ 30 missed

| # | Heuristic | 10d | 10e | Key issue now |
|---|---|---|---|---|
| 1 | Visibility of system status | 3 | 3 | ✓ flash, unsaved footer, lights all work. No "Saved · v4 · who/when" (mockup 01). |
| 2 | Match with the real world | 3 | 3 | Good consultant vocabulary. "Not set · Set", "Partly", performer select reads "Performed by a" (s18); Data "0 in · 0 out" next to Started by "Data in · DE-0004" (s08). |
| 3 | User control and freedom | 3 | 3 | Leave guard excellent (s17). Escape does not close a tile editor; Cancel and Done side by side both close (s18). |
| 4 | Consistency and standards | 2 | 2 | Still three save models. "DATA USAGE · CRUD" / "ACCOUNTABILITY (RACI)" uppercase inner headings remain (s09, s10). Trigger form uses floating labels, rest of the panel static labels (s06). |
| 5 | Error prevention | 3 | 3 | Confirmations; Save & next blocked while a draft is open; Retire in ⋯. |
| 6 | Recognition over recall | 3 | 3 | Unselected rows now show full names (real gain, s01). Selected/hovered rows still cut the name ("Receive or…") and clip the BR chip to a wrong-looking code "BR-000" / "BR-(" (s11, s14). Full name still mouse-only. |
| 7 | Flexibility and efficiency | 3 | 3 | Ctrl/Cmd+S, Save & next, tree arrow keys. No next/prev-process key; Save & next disabled when clean. |
| 8 | Aesthetic and minimalist design | 3 | 3 | Empty sections now collapsed (s04) — clear gain. A new process still shows ~7 warning marks (4 tile dots, 2 DFD dots, red light; s16); double dot spread from Started by to Data. |
| 9 | Error recovery | 3 | 3 | Unchanged; partial-save messages and conflict dialog still good. |
| 10 | Help and documentation | 3 | 3 | Save-model rule still only in the `run.info` tooltip; untitled editors start with an orphan (i) (s05, s18). |
| **Total** | | **29** | **29** | **Good. Several fixes landed, none big enough to lift a whole heuristic.** |

**Cognitive load: 2 of 8 checks fail (was 3).** Progressive disclosure now passes (`PanelSections.jsx:222-223`). Still failing: *too many choices* — tree toolbar has 8 controls (filter, +, ↑, ↓, (i), Show retired, Not ready only, (i)); page header down from 5 to 2. *Working memory* — three save rules; Data tile now agrees with its editor but contradicts Started by and its own DFD ✓.

# Item by item against the 29/40 critique (critique-10d)

| Previous finding | Status | Evidence |
|---|---|---|
| P1 Tree names cut to "C…" | **Partly** | 10ch floor + icon-only light work; unselected rows full (s01). Selected/hovered row: name and chip both `flex: '0 1 auto'` (`ProcessesPage.jsx:103,106`), so they shrink together — "Receive or…" + "BR-000" (s11), "UAT 10c u…" + "BR-(" at 1100 (s14). c8bd167's "chip gives way first" is not what the CSS does. |
| P1 Three save models | **Open** | Performer: Save + Cancel + Done (s18). Trigger: "Create and add" + Cancel + Done (s06). Done only closes (`HowItRuns.jsx:174-176`). Rule still only in `run.info`. |
| P2 Type scale / 10.5 px pill | **Fixed** | Panel + tree render 7 sizes, floor 12.5 (DfdMark `DfdLight.jsx:63`, LevelBadge `kit.jsx:150`, Tag/MonoChip `size="lg"`). Off-screen: MonoChip `md` 11.5, DFD canvas 9.5–12. |
| P2 OPEN_FIRST undid disclosure | **Fixed** | Sections open only when non-empty (s04, s16). |
| P2 Duplicate headings | **Partly** | Solutions/FR/performer/trigger headings gone. CRUD and RACI uppercase headings remain (s09, s10); untitled SectionLabel leaves an orphan (i) (`kit.jsx:31-40`). |
| P2 Data tile vs editor | **Fixed, new mismatch** | Tile and editor agree ("0 in · 0 out / +2 on the DFD only", s09). But a DFD ✓ sits on "0 out" (s02) and Started by shows data in that Data counts as 0 (s08). |
| P3 400 px chrome before panel | **Open** | ~355 px; breadcrumb collapses to "0…" (s15); sticky panel header ~170 px of 850 (s16). |
| P3 Panel top clipped at full scroll, 1440 | **Open** | s04. |
| P3 1100 px header wraps | **Partly** | Tree toolbar one line at 1440 (s01). At 1100 ⋯ wraps alone, filter placeholder cut "Filter by code or na" (s14). |
| "A process step has no children." always on | **Open** | `ProcessesPage.jsx:414-416`; also shifts the tree 27 px on selection. |
| Two amber dots on Started by | **Open, spread** | Now on Data too (`HowItRuns.jsx:113,124` + `kit.jsx:84-85`). |
| Minor: "Not set · Set" | Open | s02, s16 |
| Minor: as-is Purpose no placeholder | Open | s13 |
| Minor: no "Changed since v1.2" | Open (no baseline in UAT data) | — |
| Minor: L1–L5 legend aria-hidden | Open | `ProcessesPage.jsx:349`; shows 4–5 on a 3-level chart (s12) |
| Alex: Save & next disabled when clean | Open | `NodePanel.jsx:428` |
| Alex: no next/prev keys | Open | — |
| Sam: focus on tile open / Done | Open (verified) | After Done, `activeElement` is BODY. |
| Sam: truncated names mouse-only | Open | `ProcessesPage.jsx:87` (`onMouseEnter`, no `onFocus`) |
| Sam: DFD mark tooltip not focusable | Open | `DfdLight.jsx:62`; its long label is folded into the tile's accessible name (~25 words). |
| Sam: ListRow keyboard | Open (off-screen) | `kit.jsx:215-223`, used at `DfdPage.jsx:321,455` |
| Workshop: unsure performer saved | Open | s18 |
| Workshop: amber reads as failure | Open, worse | 7 marks on a new process (s16) |
| Workshop: no add-next-sibling | Open | — |

# Design specificity
**Authored, not category-interchangeable.** "How it runs" mirrors how a Fortience consultant interrogates a process; the DFD light ties chart to DFD; hier-code mono, stepped level badges and purple BR identity follow mockup 01. Still stock: MUI accordions, leftover uppercase small-caps labels in RACI/CRUD, the floating-label trigger form, and a bare "Select a function…" card floating beside a tall tree (s01).

# Deterministic scan
- `detect.mjs --json` over `features/processes`, `features/requirements`, `components/kit.jsx`: **exit 0, 0 findings**. It ignores MUI `sx`, so this is a coverage gap, not a clean bill.
- Mechanical supplement: no hex outside `theme/`, no `dangerouslySetInnerHTML`. Text < 12.5 px only off this screen (DFD canvas `DfdPage.jsx:72-458`, `DfdListPage.jsx:47,52`, `RetireStepDialog.jsx:73`, `kit.jsx:188` tile label 12, MonoChip md 11.5). `ListRow` and `TruncName` keyboard gaps confirmed (agrees with A).
- **Browser overlay** (injection succeeded; live server on 8400 started and stopped): 15 items at 945 px, 37 at 1440 px; console 0 errors. Real: **Level 5 badge contrast 4.1:1** (#2b245c on #9679e5, light theme; `kit.jsx` LevelBadge) — A missed this; page subtitle line length ~104 ch; `skipped-heading` h1→h3 at 945 px only (tree hidden in single-column layout). False positives: all `layout-transition` (MUI Accordion/Collapse/notched legend), Switch clipping, overlay self-occlusion. Tree section `overflow: hidden` — check it does not clip focus rings. Overlay screenshots: B1 (945), B2 (1440), B3 (hover).

# Overall impression
10e did the cheap, correct things — type floor, collapsed empty sections, full names on idle rows, an honest Data tile — and the panel now reads calmer. But the two P1s that were the path to 30 are still standing: the selected row still mangles its own name and BR code, and the panel still has three save models. The biggest opportunity is the save model: unify it and H4, H2 and the workshop persona all move.

# What's working
1. **Data-loss safety.** Leave guard names the process and count; Discard truly restores (s17).
2. **Readiness at a glance.** Icon-only lights (colour + icon + aria-label) make "Not ready only" a credible triage loop (s01).
3. **Disciplined type and disclosure.** 12.5 px floor, 7 sizes, empty sections collapsed; ranking name → requirement → tiles → sections matches the order of work.

# Priority issues
1. **[P1] Selected/hovered tree row truncates the name and clips the BR code to a wrong value.**
   *Why:* "BR-000" / "BR-(" reads as a corrupted or different requirement number in a scope-control tool, on the row the eye lands on. *Fix:* the chip must never clip mid-code — give it `flexShrink: 0` and hide it whole when it does not fit (or drop it from rows entirely: the header shows the BR, mockup 01 has no row chip); name keeps `flexShrink: 1`. Add `onFocus` to TruncName. *Where:* `ProcessesPage.jsx:82-91, 103-107`. *Command:* /impeccable layout.
2. **[P1] Three save models in one panel.**
   *Fix:* performer select and "Create and add" save on commit like ticks and links; drop Cancel, keep Done as the only close; one inline line "Changes here save as you make them" instead of the `run.info` tooltip. *Where:* `StepDfd.jsx:45-102, 112-185`, `HowItRuns.jsx:174-176`, `i18n/en.processes.json` `run.info`. *Command:* /impeccable clarify.
3. **[P2] Data tile contradicts the rest of the panel.**
   *Fix:* when CRUD is empty but the DFD has rows, lead with the DFD figure (muted) plus "None on the requirement"; attach the DFD mark to the DFD figure, not the CRUD count. *Where:* `HowItRuns.jsx:60-70, 122-127`. *Command:* /impeccable clarify.
4. **[P2] Tile focus management and accessible names.**
   *Fix:* Escape closes the editor; Done/Escape return focus to the tile (refs per key); render the editor directly after its tile row or move focus into it; DfdMark gets a short aria-label with the long text in `aria-describedby`. Also fix Level 5 badge contrast (4.1:1). *Where:* `HowItRuns.jsx:139-142, 168-177`, `DfdLight.jsx:56-70`, `kit.jsx:150`. *Command:* /impeccable harden.
5. **[P3] Leftover chrome and responsive faults.**
   Always-on "A process step has no children." (`ProcessesPage.jsx:414-416`, fold into the disabled + tooltip); uppercase CRUD/RACI headings and orphan (i) (`kit.jsx:31-40`); 1440 full-scroll clips panel top (s04); 400 px breadcrumb "0…" and 170 px sticky header (s15, s16 — non-sticky below 1100); 1100 px ⋯ wraps (s14). *Commands:* /impeccable adapt, /impeccable distill.

# Persona red flags
- **Alex (power user):** Save & next disabled when clean (`NodePanel.jsx:428`), so read-through review means clicking the tree; no next/prev key; Escape does not close an editor; 8-control tree toolbar.
- **Sam (keyboard / screen reader):** Done drops focus to `<body>`; truncated names never shown on focus; focused-not-selected tree row is a grey fill without a ring (s07); tile names ~25 words because the DFD mark label is folded in; legend hidden from AT. Positive: tree arrow keys, Enter-to-select, reachable leave guard.
- **Fortience consultant capturing live in a workshop:** a new process puts a red light and 6 amber marks in front of the client (s16); "Performed by a" select; Save/Cancel/Done ambiguity; no add-next-sibling; "Receive order" truncated as soon as it is selected (s11).

# Minor observations
- "0 None yet" on every collapsed section says it twice (s04).
- "SALES_ADMIN Sales administrator" puts a raw code in the tile value (s02).
- Amber body text in the trigger editor is a fourth caution signal (s05).
- "Process" hover chip on as-is rows adds nothing (s13).
- Legend shows levels 4–5 on a 3-level chart (s12).
- Empty "Select a function" card could carry a how-to or the not-ready count (s01).
- Page subtitle runs ~104 characters per line at 1440 (overlay).

# Questions to consider
1. The header shows the BR and the light marks every process — does the tree row need a BR chip at all? Removing it ends the truncation fight for good.
2. If tiles saved on commit and text autosaved with an undo snackbar, would one save model replace three, and the footer disappear?
3. Should a blank process look *empty* (neutral) rather than *failing* (amber/red) until someone asks for readiness, given it is shown in front of clients?

# Path to 30+
- Issue 1 alone (chip never clips, name on focus) lifts H6 to 4-adjacent or at least protects it; with issue 2 (one save model) H4 goes to 3 → **30**.
- Issues 1 + 2 + 3 + the Escape/focus part of 4 plausibly reach **32** (H2, H3 up).
