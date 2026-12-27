# BUGLOG archive 202610 — Value Bridge

Closed entries only, verbatim; ids are permanent.

### VB-007 | Import wizard's "Do fields later" gate can be left with the browser Back button | CLOSED
- record: severity not recorded (review label M-2) · opened 2026-10-09 · closed 2026-10-17

- **type:** BUG · **found:** 2026-10-09 by `sara` (Slice 4a-2 pre-merge review, M-2) · **depends-on:** —
- 4a-R10 says that after the entities step commits, the wizard can be left only through "Do fields
  later". `beforeunload` covers reload and tab close, and the dialog blocks Esc and backdrop, but
  browser Back unmounts the page with no prompt, so a half-built model can be left silently. The
  "No fields yet" marker and `entities_without_fields` still show it afterwards.
- **root cause:** `useBlocker` needs a data router; `frontend/src/main.jsx` uses `<BrowserRouter>`.
  Fix by moving to `createBrowserRouter` (a routing change across the app) or a popstate guard in
  `ImportWizard.jsx`. · **files:** `frontend/src/main.jsx`, `frontend/src/components/ImportWizard.jsx`
- **2026-10-17:** a popstate guard in the wizard alone does not work: Chrome runs a window's popstate listeners in
  the order they were added, capture or not, and BrowserRouter adds its own at mount, so the router moves first
  (seen in headless Chrome). Same cause as VB-010.
- **closed:** 2026-10-17, branch `fix/vb-007-009` (Ben: option (a), one shared guard). `app/backGuard.js` adds the
  one popstate listener when it loads (`main.jsx` imports it before render); a screen registers with
  `useBackGuard`. After step 1 commits, Back keeps the wizard open and asks "Leave without the fields?" (Stay and
  finish / Do fields later). Headless Chrome, 6 of 6 checks: Evidence/2026-10-17/vb-007/.
  · **files:** `frontend/src/app/backGuard.js`, `frontend/src/main.jsx`, `frontend/src/components/ImportWizard.jsx`

### VB-008 | The data entity page shows edit controls to reviewers | CLOSED
- record: severity not recorded (review label M-3) · opened 2026-10-09 · closed 2026-10-11

- **type:** BUG (presentation) · **found:** 2026-10-09 by `sara` (Slice 4a-2 review, M-3) · **depends-on:** —
- `DataEntityPage.jsx` shows Edit/Retire/Restore, Retire entity, Add field and the snackbar Restore
  to a REVIEWER; `DataEntitiesPage.jsx` shows Restore on retired rows. The server guards refuse
  every one (403), so nothing is breached. Predates Slice 4a.
- **root cause:** those controls never went through `useCanEdit` (CLAUDE.md "Edit controls").
  · **files:** `frontend/src/features/data/DataEntityPage.jsx`, `DataEntitiesPage.jsx`
- **closed:** 2026-10-11, slice 7b. Every control on both pages goes through `useCanEdit`, which now reads
  the project's `my_access_level`. Found again by `ui-verifier` (7b UAT check 1) together with the same
  gap on the BR page, Client organisation and External parties — all fixed in the same commit.

### VB-009 | A BR→data-entity link may land under an entity retired at the same instant (suspected) | CLOSED
- record: severity MEDIUM · opened 2026-10-09 · closed 2026-10-17

- **type:** BUG (concurrency, unverified) · **found:** 2026-10-09 by `design-auditor` (Slice 5 design review round 1, side note to DR1-D1, MEDIUM) · **depends-on:** —
- `business_requirement.link_data_entity` checks the entity through `step_io.live_entity`, a plain
  `db.get` with no lock. A data-entity retire that commits between that read and the link's INSERT
  would leave a live `br_data_entity` under a retired entity; the INSERT's FK check still passes.
- **To confirm:** two sessions — hold a DataEntity retire open between its lock and its commit
  while a link runs. Slice 5 adopts the locked form for `br_solution`, so the fix is the same
  `lock_for_share` before the liveness check. · **files:** `backend/services/step_io.py:16-20`,
  `backend/services/business_requirement.py`
- **2026-10-16 (slice 11b, `sara` M1):** the CRUD grid save (`business_requirement.save_grid` → `_link` →
  `step_io.ensure_step_io` → `live_entity`) reaches the same unlocked entity check. Its attribute half was fixed in
  11b (each newly ticked field is locked FOR SHARE first; `test_br_attributes` proves the race); the entity half
  waits for this entry's fix in `step_io.live_entity`, which covers both paths.
- **root cause:** confirmed — `live_entity` checked `is_active` on an unlocked read.
- **closed:** 2026-10-17, branch `fix/vb-007-009`. `step_io.live_entity` takes the entity FOR SHARE before the
  check, which covers the BR link, the grid save, the step I/O editor and hand-off. `sara` H-1 on the fix: the grid
  save then locked a field before its entity, the reverse of the field writers (`data_entity._lock_entity`), a
  deadlock; `save_grid` now locks the newly ticked entities first, in id order. Tests in `test_br_attributes.py`:
  a link waiting on a retire is refused (red without the fix), the grid save leaves the field free while it waits
  on the entity (red without the H-1 change), and a retire waiting on a link is refused (an order guard; the FK's
  KEY SHARE holds it too).

### VB-010 | The Processes page's unsaved-changes prompt on browser Back appears after the edit is already lost | CLOSED
- record: severity not recorded · opened 2026-10-17 · closed 2026-10-17

- **type:** BUG · **found:** 2026-10-17 by Lilly (VB-007 browser check, same cause) · **depends-on:** —
- With an unsaved change in the node panel, browser Back showed "Save your changes first?", but behind it the router
  had already moved: the panel had closed and the edit was gone, while the address bar was put back on the node.
  "Save and continue" then had nothing to save. Reproduced on `main` in headless Chrome:
  Evidence/2026-10-17/vb-010/10-main-before-fix-edit-lost.png.
- **root cause:** the sara L5 popstate guard in `ProcessesPage.jsx` was a capture listener added by the page, so it
  ran after BrowserRouter's (see VB-007); it stopped nothing.
- **closed:** 2026-10-17, branch `fix/vb-007-009`, with VB-007: the page uses `useBackGuard`. Back keeps the panel and
  the edit; Keep editing stays; Discard and continue goes where Back was heading, nothing saved (headless Chrome, 4 of
  4 checks, database row unchanged: Evidence/2026-10-17/vb-010/).
  · **files:** `frontend/src/features/processes/ProcessesPage.jsx`, `frontend/src/app/backGuard.js`
