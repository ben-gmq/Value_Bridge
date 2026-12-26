@~/.claude/lilly.md
@~/.claude/ftc-playbook.md

# Value Bridge (VB)

Fortience Consulting's Strategic PMO platform — MVP is **Scope Management & Control**:
business function chart → processes → business requirements → solutions → functional
requirements, data entities and interfaces, all frozen into priced, diffable baselines.
Multi-project, with programs as roll-up scopes. **The signed-off design is
[docs/VB_design.md](docs/VB_design.md) (signed off 2026-09-28). It is the source of truth —
cite it, don't restate it.** Changes to data design or business logic go to Ben first.
**Two files, kept apart:** `VB_design.md` is the clean current spec — present tense, no "revised/was/supersedes",
decisions cited by id only. [docs/VB_design_history.md](docs/VB_design_history.md) holds every decision with its date
and Ben's words, the reviews, the spec's revisions and the slice-spec index. New feedback goes to history §1 *Open*
only; once Ben decides, it moves to history §3 and the spec is rewritten to the new state **in the same commit**.

## Stack & where things run
- **Backend:** Python 3.11, FastAPI, SQLAlchemy 2.0, Pydantic v2, Alembic, psycopg 3, PostgreSQL 16.
- **Frontend:** React 18 + MUI 9 + Vite 8, TanStack Query, React Router 7.
- **Ports: API 8100, web 5180.** Not 8000/5173 — those belong to other FTC apps on this machine.
  A parallel session uses its own pair (`--port 81xx`, `VB_API_PORT=81xx VB_WEB_PORT=51xx npm run dev`)
  and its own database; never stop a server by pattern (`pkill -f vite`) — stop your own by PID.
- **First time on a machine:** `cd backend && VB_EMAIL_DOMAINS=fortience.com ./scripts/bootstrap_local_db.sh`
  (creates roles `vb_owner`/`vb_app`, databases `vb_db`/`vb_test_db`, writes gitignored `.env` and `.env.owner`),
  then `./venv/bin/alembic upgrade head && ./venv/bin/python -m seeds.seed_code_master && ./venv/bin/python -m seeds.seed_project_templates && ./venv/bin/python -m seeds.seed_control_rules`
  (no house control rules → `create_project` is 409).
  **Servers:** `docs/DEPLOY.md`; Ben runs `scripts/deploy.sh` (AR-32), a session never does. An update does not install changed `deploy/` files: say so in the release.
  **VB-011 split (every checkout, once):** `python -m scripts.split_env`, or alembic, the owner jobs and the server stop.
  **Control-A deploy (and every later control slice that adds a rule):** `seeds.seed_control_rules --actor-email <admin>`
  adds the house rules and copies any a live project lacks (idempotent). Copies into a live project arrive switched
  off — measured, no verdict, "not yet agreed" — until someone switches them on (CB-5); a new project's arrive on.
  **Control-B1 / B2 / C deploy:** run it straight after each deploy (B1 adds `requirement_volatility`,
  `data_migration_map`; B2 `org_impact_heatmap`, `stakeholder_engagement`; C `process_change_intensity`,
  `master_data_candidates`, and `fr_unlinked` after migration 0082; Risks `risk_register` after 0083, which also gives
  the three risk code lists their weights / behaviours and refuses, naming `project:code`, any risk code it cannot
  map); until it runs `create_project` is 409. 0084 (Decisions) adds no rule; it refuses, naming `project:code`, while a
  project holds its own `PM_DIMENSION` code or hide (the list is company-only). Benefits (0085, 0086): run
  `seed_code_master` then `seed_control_rules --actor-email <admin>` (adds `benefit_gap`); 0085 refuses, naming
  `project:code`, a project-tier `BENEFIT_STATUS` row or hide, or a status code it cannot map (the list is company-only).
  Change requests (0087, 0088): run `seed_code_master` after 0088 (adds `CR_IMPACT_TYPE`); no rule. 0087 refuses a
  project-tier `CR_STATUS` row or hide, or a status code it cannot map (the list is company-only, with behaviours).
  **7a deploy only (one-off, not every deploy):** a database with pre-7a projects then runs
  `seeds.seed_project_components --actor-email <admin>`, or their gated writes return 409 COMPONENT_OFF.
  **Slice 11 deploy only:** after `seed_code_master`, `seeds.backfill_br_lines --actor-email <admin>` copies each BR's
  legacy logic / output text into requirement lines once (idempotent per project), then
  `seeds.seed_effort_rate --actor-email <admin>` adds the Data migration rate cells (S11-5) to existing projects —
  before their next freeze, or their next diff counts four added rate rows.
  **Slice 15 deploy:** `seed_code_master` stops while any project still holds its own wave status (a project-tier
  PHASE_STATUS row or hide, now company-only — W-4); clear those with Ben, then re-run it.
  **Slice 16 deploy (every database, once):** after `upgrade head`, `scripts.stamp_instance <id> --operator <name>` (owner) and the same
  id as `VB_INSTANCE_ID` in `.env`, or the server refuses to start; `VB_ARCHIVE_DIR` / `VB_ARCHIVE_KEY_DIR` point
  outside the repo (unset = files stay owed); then `scripts.write_archives` writes the backlog (Q-77). IS schedules
  `scripts.weekly_check --actor-email <admin> --operator <name>` weekly (exit 1 = a file or held archive failed); the
  Removals tab warns once its last run is over 8 days old (U5). IS also schedules `scripts.purge_import_rows` daily
  (exit 1 = client upload rows are past 90 days, Q14).
  **Slice 17 deploy:** read 0076's NOTICEs (every admin recorded or skipped — a skipped one needs an IS grant); IS
  confirms `SELECT fn_backdating_allowed()` is false on production. Admins are then made only by a request a second
  admin approves (on a declared single-owner local install the setting may be 1 — see 0079 below); `seeds.create_admin` runs on the owner URL with `--operator` (`--actor-email` once an admin exists)
  for the first two only; any other admin is an IS grant, `seeds.owner_grant` (AR-16, AR-25). Four admins before
  any two can remove a project (`docs/DEPLOY.md` §2). IS also confirms the app
  login has no TEMP on the database and no CREATE on `public`, and that the owner login is named exactly `vb_owner`
  (the guards name it; another name fails closed). Tests make admins only
  through `tests/admin_team.py` (`promote`, `legacy`) — the flag cannot be set by SQL (two exceptions:
  `test_app_user_admin_guard.unrecorded_admin` stages an admin 0076's backfill skipped; `conftest.restore_state` copies back admin rows a proper build made).
  **0079 deploy (approvers setting, AR-28):** every database reads 2 until the owner acts; a production one is declared
  `scripts.instance_settings --declare-kind SHARED --operator <name>` (one-way). Only a local single-owner install
  declares `LOCAL_SINGLE_OWNER`, sets `--approvers 1`, and puts `VB_INSTALLATION_KIND=LOCAL_SINGLE_OWNER` in `.env`
  (else the server refuses to start), and only where `FRONTEND_URL` is localhost — any other address refuses single-owner.
  App code reads the setting only through `services.instance.approvers_required`.
  **0092 deploy (SB-5):** `upgrade head` prints each status or interface pattern the company or a project added itself, as
  `<project id or company>:<list>:<code>`. Each keeps today's report treatment; Ben reviews the list before client data goes in.
  **0095–0097 deploy (UF-3):** after `upgrade head` run `seeds.seed_code_master` (else naming a system on a BR is 400), `seeds.seed_project_templates`
  and `scripts.apply_launch_scope`. Only a database that already holds solutions then runs `scripts.move_solutions --actor-email <admin>
  --operator <name>`, `--check` first, server stopped, after a backup (no undo).
- **Run:** `cd backend && ./venv/bin/uvicorn main:app --port 8100 --reload` ·
  `cd frontend && npm run dev` → http://localhost:5180 (proxies `/api` and `/auth`).
- **Test:** `cd backend && ./venv/bin/pytest -q` (runs as `vb_app` against `vb_test_db`; skips the `slow` mark) ·
  **before every merge, the full suite:** `./venv/bin/pytest -q -m "" -n 6` (needs `pip install -r requirements-dev.txt`
  and `./scripts/make_test_worker_dbs.sh 6` once: one test DB per worker; VB-015: 6, not 4) · `cd frontend && npm run lint && npm run build`.
- **Test screenshots** go to `Evidence/<YYYY-MM-DD>/<slice>/NN-<check>.png` (date of the test run),
  never loose in the repo root and never directly in `Evidence/`. ui-verifier saves PNGs in the repo root
  (sometimes `.playwright-mcp/`); move them after every run. PNGs are gitignored; see `Evidence/README.md`.
  Files it must **upload** have to sit inside the repo: stage them in `.playwright-mcp/<slice>/` (gitignored).
- **Demo/UAT data:** `VB_ALLOW_DEMO_SEED=1 ./venv/bin/python -m seeds.seed_demo --secrets-out <file outside the repo>`
  against a throwaway database whose name contains `uat` or `demo`; it refuses anything else.
  **Ben's demo environment:** `backend/scripts/local_demo.sh` starts all of it (web 5181, API 8111, its own database cluster
  and sign-in file in `~/.vb-demo`); it needs no `.env`. Never point tests at it.
- **Upload routes:** a route taking more than the 1 MB default body registers in `services/body_limit.ROUTE_CAPS`
  (ordered, first match wins), and is refused with 401 before reading when there is no Bearer header.
- **Two database roles (§6.6):** the app connects as `vb_app` (SELECT/INSERT/UPDATE, **no DELETE**
  except `diagram_layout` and `import_row`); migrations and owner jobs run as `vb_owner`,
  its login read only through `owner_config.owner_url()` (`.env.owner`); the server refuses to start if it can reach it.

## Source of truth (read the code, don't guess)
- **Routing:** `backend/main.py`. `/auth/*` at the root; everything else under one
  `GuardedRouter(prefix="/api/v1")`. Routers declare only their sub-paths.
- **Every route declares exactly one guard** — `backend/routers/guards.py`: `public`,
  `authenticated`, `platform_admin`, `project_ctx(min_level, component=)`, `object_guard(Model, min_level,
  component=)`, `program_ctx(min_level)`; levels `VIEW` < `EDIT` < `ADMIN` < `PLATFORM`. ADMIN is a project
  admin (a `project_member` at ADMIN, D-71) and guards only members and the access list; **an FTC-only project
  setting takes `PLATFORM`** (only platform admins hold it) — `test_project_admin.py` pins both route sets. A write to a project component names it (`component=`), else 409 COMPONENT_OFF; criterion 49b
  (`ROUTE_COMPONENTS` in `tests/test_route_guards.py`) fails a write that forgets. Use
  `@router.get(path, **guard.route)`. A route without a guard **fails at import**, and criterion 49 re-proves it.
- **Visibility has one owner:** `backend/services/access.py` (`visible_project_ids`,
  `require_project`, `require_program`, and `level_for` / `who_can_open` — the only place a level is computed).
  D-40/D-71: admins see all; staff see every project **except a restricted one they are not a live
  `project_member` of, or reach through a live `program_member` of its program**, at the higher of the staff default
  (`KIND_BASE`), their project role and their program role, capped by kind
  (`KIND_CAP`, never a default).
  A project you cannot see is **404, never 403**; order is 404 → 403 → 409. `user_access_grant` is
  retired history (SELECT-only). `tests/test_access.py::test_no_get_route_leaks_a_restricted_project`
  calls every GET route as a non-member — a new route that bypasses `visible_project_ids` fails it.
- **Numbers are minted only by** `services/numbering.py::next_number`, at save time. All ten series
  are seeded by `create_project`; a missing series raises — never insert one lazily.
- **Lookups:** `code_master`, two-tier (global + project override), resolved only by
  `services/code_master.resolve`. Send codes, never labels. Seeds: `backend/seeds/`, never Alembic.
  Writes to the lists go only through `services/code_lists` (wave 1g): a project override re-points the project's rows
  on every code column found in the catalog; a new code FK is re-pointed or named in `code_lists.EXCLUDED`, and a value
  the code looks up by literal joins `code_lists.PINNED` — `tests/test_code_lists.py` fails otherwise. Pickers use
  `useCodes().options(current)`, never the full list (hidden codes, R5).
- **Brand/theme:** `frontend/src/theme/brand.js` (`BRAND`, `STATUS_COLOR_MAP`, `TOKENS`) →
  `theme.js`. Components read `theme.vars.palette.*` — no hex anywhere else.
- **Look (D-51):** the mockups in `docs/mockups/` (screenshots + source) are the visual reference; dark is the
  default. Screens compose `components/kit.jsx` (Card, Tag, Code, Status, LevelBadge, Segmented, PurpleTile, Tile…)
  inside the left-rail shell; `<Page crumb=…>` names the item in the header breadcrumb. A mockup element with no
  data behind it is left out, never faked. New screens are checked side by side with their mockup before merge.
- **Strings:** via `t()`, one file per screen area — `frontend/src/i18n/en.json` (shell) plus
  `en.<area>.json`, keys prefixed by area. No hard-coded UI text in new screens.
- **Screen contracts:** page addresses and query keys in `frontend/src/app/links.js`; one API
  function per route in `frontend/src/api/scope.js`. Screens link to each other only through these.
- **Conditions (CS-1…CS-4):** the question a process ends with and its cases (`bfc_node_case`) are the one stored order; every
  other order is derived from data (D-38). Written only by `services/step_decision.save` and the chart copy.
- **DFD parts (HR-7):** how many columns a part has is worked out from the content (`cutRanks` in `dfdLayout.js`), never a fixed number.
- **A requirement's systems (UF-3):** which system will do a BR is decided only by `services/br_systems.will_do`; reports and the
  DFD never read solutions for it.
- **Edit controls** hide through `frontend/src/app/useCanEdit.js` (reads the project's `my_access_level`
  from `GET /projects/{id}`) and components through `app/useComponents.js` — never computed from
  memberships in the browser. Presentation only; the guards still refuse.
- **Hidden for the first launch** (history PS-5…PS-12, UF-2, UF-3): one list, `frontend/src/app/launchScope.js` (`isHidden`).
  A screen hides a launch-cut feature only through it — never by deleting code or data.
- **Browser Back / Forward** is guarded only through `app/backGuard.js`; a form with unsaved text uses `app/leaveGuard.js` (links too). A screen's own `popstate`
  listener runs after BrowserRouter's and stops nothing (VB-007, VB-010).
- **Deviations** from the playbook: [docs/PLAYBOOK_DEVIATIONS.md](docs/PLAYBOOK_DEVIATIONS.md).
- **Bugs:** [BUGLOG.md](BUGLOG.md) (`VB-###`). Standing review backlog is VB-005.

## The VB law (enforced in code; `sara` audits it)
1. **No hard delete.** Soft delete (`is_active=false`) everywhere. The only hard deletes are
   `diagram_layout` (D-30), the 90-day `import_row` purge (Q14) and `purge_project` (Q15: `scripts/purge_project.py` →
   `services/purge_run`, as `vb_owner`). The app role has no DELETE grant, so this fails at the database, not in review.
   A new table holding project rows needs no purge change; one without `project_id` or a reference towards a project
   joins `purge_run.NO_PROJECT_DATA`, or every purge stops.
   Nothing cascades except a process step: `services/step_retire.OWNED_BY_STEP` / `OWNED_BY_BR` are the only lists
   of rows that retire with something else; a new table that points at a step or a BR blocks until added to one.
2. **Baselines are immutable** — every `baseline_*` shadow gets the `fn_reject_modification_purgeable()`
   trigger and the insert guard (`vb_ops.immutable_guards_v2` from 0074; only the scoped purge of one approved,
   24-hour-old request may delete, `fn_purge_allows`; nobody updates); `baseline_archive` is **not** a shadow (the archive-file
   outbox, its own write-once guard, design §6.6). Shadows are **generated** by
   `services/baseline_shadow.py`, never hand-written. Migration 0048 froze them as literal DDL: a migration
   that adds a column to a shadowed live table adds the shadow column **in the same migration** (the parity
   test in `tests/test_baseline.py` reads the database), and a shadow column's type is **never** ALTERed
   (pauses for Ben). The freeze set, its component gates and the hashed columns are data in
   `services/freeze_set.py` (+ `components.FREEZE_GATES`); a new frozen table is added there and to
   `models/baseline.SHADOWED`.
3. **Audit columns, soft delete and `row_version` are born with every business table**
   (`models/base.py::AuditMixin`, `alembic/vb_ops.py::audit_columns`). `updated_at` is set by the
   `fn_set_updated_at()` trigger — never `onupdate=`. Stale `row_version` → 409.
4. **A process is `is_process`, never `level_no = 5`** (D-23). The literal is banned in code.
5. **Branch on behaviour, never on a code** — every list in `code_lists.BEHAVIOUR_CATEGORIES` (`code_master.behaviour_code`,
   D-27/Q7, I-1, SB-5); a rejected solution is `Solution.is_rejected`, an agreed BR `BusinessRequirement.is_agreed`. `== 'INTERFACE'` against a type code is a finding.
6. **Derived values are never accepted from a request body**: `created_by`, `effort_days`,
   `exposure_score`, `row_version` increments, numbers.
7. **The bare word `role` is banned** in tables, models and routes: `org_role` vs
   `project_role_code`.
8. **One import pipeline** (`services/bulk.py`: validate → preview → commit) for every import, flow JSON
   included; a new import adds a `Target` to `TARGETS` (column map + `validate`/`apply`). **One canvas component** for process flow, DFD and ERD, and one position saver
   (`canvas/useLayoutSave.js`) for all three.
9. **Untrusted text renders as text.** `dangerouslySetInnerHTML` / `innerHTML` fail lint (§14.5).
   Every Mermaid label goes through `services/render.escape_mermaid`, and `_guard` ends every exporter.
10. **Every new table** is added to `models/__init__.py` (autogenerate only sees what is imported)
    and gets its migration **one per commit**, reversible; a destructive one pauses for Ben.

## Parallel sessions (up to ~20 a day)
- **One git worktree per slice**, at `.worktrees/<branch>` inside the repo (gitignored) — never a
  sibling folder. Branch from `main`; merge back through review. Give each worktree its own
  copied `backend/.env` and `.env.owner` with its own `TEST_*` database — pytest wipes its test DB, so two never share one.
- **Migrations only on `main`, in order.** A slice branch that needs a table rebases onto the
  latest `main` before creating its migration, so revision ids never fork. Two slices never
  add migrations at the same time — coordinate on `main`.
- **A hash-spec bump (`freeze_set.CURRENT_HASH_SPEC`) is taken on `main` in order, like a migration id**; tables that
  share one spec reach `main` in one merge (S11-6).
- **This file is the shared rulebook.** A rule learned in one session lands here (via
  `rules-check-drift`) so the other nineteen follow it.

## Delegation
- **Schema changes → `apple`** before code. **`sara`** before any commit touching auth, access,
  grants, baselines, imports or the migration chain. **`test-runner` / `ui-verifier`** before
  claiming a change works. **`bug-hunter`** for a failure with an unknown cause.

## Landmines
1. `TRUNCATE app_user … CASCADE` also empties `code_master` (its audit columns reference
   `app_user`) — the test harness copies the library back from its `vb_test_snapshot` schema after a wipe; a script
   must re-seed.
2. `audit_event` is append-only by grant **and** trigger; even the owner role cannot UPDATE it. Off a test database
   (`fn_is_test_database()`, by whole name) the database also overwrites `occurred_at` and refuses TRUNCATE of the permanent
   records (0089, 0090, 0093), so a script that ages an event or empties `app_user` works only there.
3. `request.client.host` is not always an IP — `services/audit.py` stores only valid addresses.
4. `code_master.created_by` (and `control_rule`'s on house rows) is nullable **only** because seeded library rows have
   no author. Both are two-tier library tables in the test harness (`conftest.TWO_TIER`).
5. Start Vite with the frontend folder as root (`npm run dev` from `frontend/`); run from the repo
   root it serves 404s.
