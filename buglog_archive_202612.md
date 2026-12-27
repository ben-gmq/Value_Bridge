# BUGLOG archive 202612 — Value Bridge

Closed entries only, verbatim; ids are permanent.

### VB-006 | App shell overflows horizontally on a phone; top nav clips below ~930px | CLOSED
- record: severity not recorded · opened 2026-09-30 · closed 2026-12-22
- cause: not recorded

- **CLOSED 2026-12-22** — Ben, through Ren (history SB-9).

- **type:** BUG · **found:** 2026-09-30 by `ui-verifier` (Slice 2a UAT, process chart) · **depends-on:** —
- **FIXED 2026-10-11, slice 9 (D-51):** the top bar is gone; the shell is the left rail, which becomes a
  drawer behind a menu button below 900px. ui-verifier S9 check 14: at 400px the drawer opens and the BR page
  has no page-level sideways scroll; at 945px the chart stacks (Evidence/2026-10-11/slice-9/).
- At 390px wide the page renders 477px wide: the top bar's user menu is cut off at the right
  and the footer text overflows. At ~930px the nav shows "BR–FR map" as "BR" and hides
  Interfaces and Data. The step panel content itself fits. Not caused by Slice 2; likely
  the shell (`frontend/src/components/AppShell.jsx`, cf. commit 07c6fbe "nav scrolls instead
  of squashing"). Evidence: `.playwright-mcp/page-2026-09-30T02-20-08-918Z.png`.
- **root cause:** not yet investigated · **files:** `frontend/src/components/AppShell.jsx` (suspected)

### VB-011 | The web app loads the owner database login, so a compromised app process defeats every database guard | CLOSED
- record: severity HIGH · opened 2026-10-21 · closed 2026-12-22
- **Found:** 2026-10-21, design review of slice 17 (design-auditor S2, HIGH). Predates slices 16–17; both depend on it.
- **What:** `backend/config.py` makes `migration_database_url` (vb_owner) a required setting of the running web
  server. Any read of the server's environment (a path bug, a settings dump, code execution, a bad dependency) gives
  the owner login, which can drop the purge and admin-grant triggers or take the owner-only paths (LEGACY grants,
  purge execution).
- **Fix:** split the settings — the web server loads only `DATABASE_URL` (vb_app); alembic and the owner scripts read
  `MIGRATION_DATABASE_URL` themselves. Before the first non-local deploy (Azure, D-35).
- **Built 2026-12-22 (go-live G3), reviewed by Sara the same day; on `main` as `42dddb2`:** the server's settings no longer know the owner
  login; migrations and owner jobs read it through `owner_config` (`.env.owner`, or the job's environment);
  `services/login_guard` refuses to start a server that can reach it. Existing checkouts run `scripts.split_env`
  once. **root cause:** one settings file served both the web server and the owner jobs · **files:**
  `backend/config.py`, `owner_config.py`, `services/login_guard.py`, `scripts/split_env.py`, `alembic/env.py` ·
  **tests:** `test_login_guard.py`
- **Severity:** HIGH, not reachable today (local only, no real data).
- **Ben, 2026-10-21:** accepted until the first non-local deploy; stays HIGH and is a **hard blocker** for that deploy
  (history, slice 17 rulings; design §15.2).
- **CLOSED 2026-12-22** — Ben, through Ren. **Still to do, once per checkout made before G3** (Ben's main one included):
  `python -m scripts.split_env` from `backend/`, or the server, alembic and the owner jobs stop.

### VB-014 | The Coverage report runs two database queries for every requirement with flows | CLOSED
- record: severity MEDIUM · opened 2026-10-28 · closed 2026-12-22
- **FIXED 2026-12-22, G3.5 (b):** `br_flows.project_coverage` reads all flows in two queries at any size. 400 made-up
  requirements with 800 flows: 524 ms before, 45 ms after, the same rows in the same order. `test_reports_coverage_speed.py`.
- **type:** BUG (performance) · **found:** 2026-10-28, slice 1f piece 2 (`sara` M1, MEDIUM) · **depends-on:** —
- **What:** `services/reports.coverage` asks `services/br_flows` for each BR's flows one BR at a time: two queries per
  BR that has flows. Piece 2 removed a third query per BR; the remaining two stay. A project with a few hundred BRs
  makes the Coverage tab, and its print, slow.
- **Fix:** one project-wide `br_flows` read (all flows of the project's live BRs in one query, grouped in Python),
  used by coverage and anything else that walks every BR. About an hour, with the coverage tests as the check.
- **Severity:** MEDIUM, not reachable today (local only, no real data, no large project yet).

### VB-016 | The entity relationship diagram is blank when opened by its address or reloaded | CLOSED, not a defect
- record: severity MEDIUM · opened 2026-12-22 · closed 2026-12-22
- **CLOSED 2026-12-22, G3.5 (b), no code changed:** the diagram draws. The cards take about 0.35 s to be laid out, and the check
  photographed the page before that: "open", "wait" and "picture" were sent to the browser together and ran at the same time.
  The file times show it: load 1 was opened at 10:40:46.88 and photographed at 10:40:47.05, and its 6 s wait ended at 10:40:53.
  Repeated one step at a time on the built app, 1400×900, both demo projects: every card and line drawn, nothing touched.
  Pictures: `Evidence/2026-12-22/g35-b2/` (`01` at 0.1 s, `02` at 4 s). The empty canvas while it lays out is UAT B, below.
- **For the next browser check:** open, wait and photograph in separate steps, never in one batch.
- **type:** BUG · **found:** 2026-12-22, `ui-verifier`, G3.5 (b) browser check · **depends-on:** —
- **What:** `/p/<id>/data/diagram` opened directly shows an empty canvas and an empty overview map, every time (4 of 4, on
  two projects). Opened by clicking through the app it draws. Fit View brings the cards back. No console error, no data lost.
- **Not caused by the package update:** the build with the old packages is blank 4 of 4 too.
- **Tried, no help:** waiting for `useNodesInitialized` before the fit in `ErdPage.FitOnArea`, as the data flow diagram does (that
  diagram opens correctly by its address). So the cards are not merely out of view. **root cause:** unknown.
- **Severity:** MEDIUM. Pictures: `Evidence/2026-12-22/g35-b/` (`05-*`, `09-*`, `10-*`).

### VB-017 | Every update puts the company code lists back to FTC's wording and order | CLOSED
- record: severity HIGH · opened 2026-12-23 · closed 2026-12-23
- **FIXED 2026-12-23 on Ben's word:** `seed()` leaves label and order alone on a company row a person added or changed
  (`created_by` or `updated_by` is set; every write in `services/code_lists` sets one). FTC's rewording still reaches the
  other rows, and the system flag every row. `test_the_seed_leaves_a_company_code_a_person_added_or_changed`.
- **type:** BUG · **found:** 2026-12-23, `sara`, review of the deploy scripts · **depends-on:** —
- **What:** an admin may rename and reorder company codes that are not system codes (`code_lists.update_code`). Each update
  runs `seeds.seed_code_master`, which sets label and order of every library row back, with no audit event.
- **root cause:** `seed()` compares with `LIBRARY` and overwrites, whoever changed the row last. · **files:**
  `backend/seeds/seed_code_master.py`
- **Severity:** HIGH for a live server, harmless at the first install.
