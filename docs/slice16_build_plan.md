# Slice 16 — Archive files + project purge: build plan (2026-10-20)

Phase 3, slice 16. Builds `docs/slice16_archive_purge_spec.md` (APPROVED 2026-10-20; **§20, then §19, §18, §17, §15a
win over the text above them**) on the schema `docs/slice16_archive_purge_schema.md` (**§12 is current**). Branch
`ren/2026-10-20_slice16-archive` from `main` at `5f3768e` (migration 0067, hash spec 6). This slice takes migrations
**0068–0075**; no hash-spec change and no new shadow (schema §12).

## What a person can do when it lands
- **Every freeze writes a sealed file.** Each baseline (and each client sign-off) gets an encrypted file outside the
  database; the baseline page shows its archive state (owed / written / failing). Older baselines are written by a
  one-off backlog command.
- **A project's two-year clock.** Setting a project to a closed status records the day (`closed_on`); reopening is a
  platform-admin setting and clears it; retiring a project closes it first (AR-8, AR-10, U2).
- **Platform admins see what is due.** `/admin` lists projects due for archiving, unfinished purges, owed or failed
  files, and warns with fewer than two live platform admins or a weekly check older than 8 days.
- **Four-eyes requests.** A platform admin requests ARCHIVE (only when due, AR-11), DELETE (a contract) or
  DELETE_ARCHIVE (delete an archive's keys and files), typing the client and project codes and a reason; a *different*
  platform admin approves; any platform admin may cancel. While a request is open, every write to the project is
  refused (409 PURGE_PENDING). An approval is refused when the approver's own admin grant was made by the requester or
  is under 30 days old (AR-13 interim rule).
- **The operator runs the purge** (`scripts/purge_project.py`, as the owner role) 24 h after approval:
  - **ARCHIVE:** writes one project file (every baseline and sign-off, the live state marked "not a baseline —
    unsigned", and the activity history — AR-7), verifies it, then removes the project; the key is kept.
  - **DELETE:** removes the project and destroys its keys (Q15).
  - **DELETE_ARCHIVE:** destroys an archived project's keys, then deletes its files (AR-9).
- **The weekly check** (`scripts/weekly_archive_check.py`) and the **restore drill** (`scripts/archive_drill.py`).

## Grade (spec §13) — Grade 1
A silent failure destroys a client's data or keys irreversibly, or deletes another client's work. **Heavy proof is the
default:**
- spec criteria 5–30 as service and script tests against the test database;
- two concurrency tests: a freeze in another project during a purge, and a write to the purged project during it;
- the "another project is byte-identical" check (criterion 8), and S1's planted-row test (criterion 14);
- archive writer criteria 1–4 and 17–19, with the Python hash recompute proven against the SQL on every shadow (Grade 2).

**Left out on purpose:** the mutation harness over the purge order and the bypass (spec §13, Q-78) is its own approved
piece of work, not part of this slice. The Azure Blob and Key Vault implementations come with the Azure work (D-35);
this slice builds the local folder store and key files behind the same two interfaces.

## Steps (one commit each)
1. **Migration 0068 `baseline_archive`** (schema §12.3): table, guard, grants; backfill one owed SCOPE row per existing
   baseline and one SIGNOFF row per approved one. The freeze and the approval each insert their owed row.
2. **Migration 0069 `vb_instance`** + `scripts/stamp_instance.py`; `bootstrap_local_db.sh` and the test harness stamp a
   per-database id (S6, S9).
3. **The archive writer** — `services/archive_store.py` (local `put_once` / `get`, project key files, AES-GCM with ids as
   associated data), `services/archive.py` (`write_pending`, `verify_file`, adopt-on-exists R9, retry order R10, fixed
   error texts R19), `scripts/write_archives.py`, `scripts/verify_archive.py`. Adds the `cryptography` package
   (approved with Q-76; a well-known PyPI package). Tests: criteria 1–4, 17–19.
4. **Migration 0070** — project statuses get an open / closed meaning (Q-89 b); `seed_code_master` carries it.
5. **Migration 0071 `project.closed_on`** + the project service sets and clears it, reopening at PLATFORM (U2), retiring
   closes first (AR-10); backfill per Q-92 / AR-12. Tests: criterion 27.
6. **Migration 0072 `project_purge`** + guard; `services/purge.py` request / approve / cancel / list, the due list, the
   AR-11 "not yet due" refusal, the AR-13 interim check, and **one pending-purge check in `services/access`** used by
   every write guard and the platform-admin write services (Q-73, R17). Routes (spec §9 + approve). Tests: criteria 5,
   13, 15, 20, 28, 30, and every non-GET route refused while a request is open.
7. **Migration 0073 `project_purge_key`** + guard.
8. **Migration 0074 — the scoped bypass** (`fn_purge_allows`, the purgeable shadow trigger re-pointed on every
   `baseline_*` table read from the catalog, the header guard). **Pauses for Ben** (a law-2 exception, AR-4/Q-75):
   written and tested here, then shown to Ben before it is committed. Tests: criterion 11.
9. **Migration 0075 — the audit purge trigger** (deletes only under `fn_purge_allows`, never the seven named purge
   events). **Pauses for Ben** (the audit log's immutability, AR-3): same handling as step 8. Tests: criterion 10.
10. **The purge script** — `scripts/purge_project.py`, three kinds:
    - S1 counts (rows *not* of the project, on each table's own column) and R5 per-statement rowcounts;
    - REPEATABLE READ (S4); every table classified as DELETE / KEEP / NO_PROJECT_DATA, so an unlisted one stops (R12);
    - keys destroyed after commit, only under this instance (S2), proven by a failed decrypt; tombstones (R4);
    - the ARCHIVE project file (AR-7, verify before record, U3, U7); DELETE_ARCHIVE (AR-9, U6);
    - restore handling (Q-85, S3: identity sequences moved past the archive store's ids).
    - Tests: criteria 6–12, 14, 16, 21–26, 29, and the two concurrency tests.
11. **The weekly check and the drill** — `scripts/weekly_archive_check.py` (due list, reopened projects, owed / failed
    files, unfinished purges, held project files and their keys, "0 due" recorded — U1, U5) and
    `scripts/archive_drill.py` (one baseline file and one project file into a side database, verified, dropped after —
    R20).
12. **Screens** — `/admin`: due list, purge requests with request / approve / cancel, the warnings; the baseline page's
    archive state; the project status shows "Closed on …". Strings in `en.archive.json`.
13. **Checks before merge** — Sara at production depth over the slice (Grade 1); the full suite with the commit id it ran
    on; lint and build; the ui-verifier browser check; `rules-check-drift` (CLAUDE.md gains the new scripts, the archive
    env vars and the deploy step). All eight migrations reach `main` in one merge, which goes to Ben's approval.

## Where it runs
Only in this worktree, against its own databases (`vb_p1uat_db` for the browser check, `vb_p1uat_test_db_*` for tests).
Archive and key folders are temporary folders outside the repo (tests) or under `/tmp/vb-p1uat-archive` (browser
check). Nothing touches Ben's main checkout or main database; the merge and any later deploy steps go through his
approval prompts.

## Size
**About 5 working days, not the plan's 3.5.** The 3.5 predates the two-year archive rework: since then the slice gained
three request kinds, the project file, `closed_on`, the weekly check and the restore handling (eight migrations
instead of six). Roughly 3,500–4,500 lines with tests. If this holds, Phase 3 moves from 15 to 16.5 days and first client
use from 42.5 to 44 days.

## Needs from Ben / Ren
- Approval of this plan, including the revised size.
- **Two pauses inside the build**: migrations 0074 and 0075 are shown to Ben before they are committed.
- The merge to `main` at step 13 (approval prompt), then the deploy steps on his main database, each with its own prompt.
