# BUGLOG archive 202611 — Value Bridge

Closed entries only, verbatim; ids are permanent.

### VB-012 | Nobody sees the weekly admin-check lines: no route and no card yet | CLOSED
- record: severity MEDIUM · opened 2026-10-23 · closed 2026-11-27
- **FIXED 2026-10-23, slice 16 weekly check:** `GET /admin/weekly-check` (platform admin) serves the lines with the
  check's last run; the Weekly archive check card on the Removals tab shows them; `scripts.weekly_check` prints them
  and records each run (audit `WEEKLY_CHECK_RAN`). Tests: `tests/test_weekly_check.py`.
- **Found:** 2026-10-23, `sara` slice 17 review (M-2, deviation 4).
- **What:** `services/admin_grant.weekly_admin_lines` reports open requests over 7 days, recent approvals, live admins
  below two, admins with no grant record (the only standing view of the admins 0076's backfill skipped), owner grants,
  LEGACY rows with no asker, removals and deactivations — all tested — but no route serves it and no screen shows it.
  The design puts it on the Removals tab beside slice 16's weekly check (AR-23), which is not built.
- **Fix:** with slice 16's weekly check: a platform-admin route and the card on the Removals tab, plus the operator's
  run log line.
- **Severity:** MEDIUM, not reachable today (local only, no real data). **Gate:** before the first non-local deploy,
  beside VB-011.
- **CLOSED 2026-11-27** — Ben, through Ren: "close VB-012 and VB-013".

### VB-013 | The flow import's AI safety rules must reach the consultant even where the prompt pack is withheld | CLOSED
- record: severity MEDIUM · opened 2026-10-28 · closed 2026-11-27
- **FIXED 2026-10-28, slice 1e-b piece (a1):** the DFD screen's "Flow file" dialog opens with the three rules
  (Claude Enterprise under FTC's account only, no other AI; remove personal data first; everything confidential)
  before any download; `GET /process-flow-json/schema` serves the pack (`backend/assets/flow_prompt_pack.md`), whose
  first section states the same rules to the consultant. The import (piece a2) opens in the same dialog, under the
  same rules. Tests: `tests/test_flow_export.py::test_the_schema_route_serves_the_schema_the_example_and_the_claude_enterprise_pack`.
- **type:** ENHANCEMENT (design) · **found:** 2026-10-28, design review of slice 1e-b, round 2 (design-auditor N1,
  MEDIUM) · **depends-on:** —
- **What:** the 1e-b spec withheld the AI prompt pack until the vendor's data terms were recorded, and the pack is
  what carries the rules "Claude Enterprise under FTC's account only" and "remove personal data first". Withholding
  it would also have withheld those rules, leaving a consultant to try an AI with no guidance.
- **Fix (piece a):** the import dialog and the schema download state "no client content into any AI except Claude
  Enterprise under FTC's account; remove personal data first"; the pack asset is committed only together with the
  spec §1a terms row. FI-10 (Ben, 2026-10-28) recorded the Claude Enterprise terms, so the pack ships in piece (a)
  naming that one service; the warning stays for any other.
- **Severity:** MEDIUM, not reachable today (local only, no real data; nothing of 1e-b is built). Closes with piece (a).
- **CLOSED 2026-11-27** — Ben, through Ren: "close VB-012 and VB-013".

### VB-015 | The full test suite takes 10 min 32 s, over the 10-minute line | CLOSED
- record: severity MEDIUM · opened 2026-11-02 · closed 2026-11-02
- **type:** ENHANCEMENT (test setup) · **found:** 2026-11-02, slice Risks full run on `c32e174` (1,273 passed,
  `-m "" -n 4`, 632.78 s) · **depends-on:** —
- **What:** the full run crossed the 10-minute line the playbook treats as a finding about the test setup (it was
  8 min 25 s at Control-C3, 1,250 tests). Where the time goes is not yet measured.
- **Fix:** its own task, proposed to Ben before it starts: measure the slowest tests and the per-test database reset,
  then apply the `run-tests` fast-harness pattern. Never by removing a test or an assertion.
- **Severity:** MEDIUM — every merge waits on it; nothing is wrong in the app.
- **FIXED 2026-11-02 (VB-015 task):** the full run is `-n 6`, not `-n 4` (`make_test_worker_dbs.sh` defaults to 6).
  Measured on a quiet machine, 1,273 passed each time: 4 workers 518 s, 6 workers 405 s. Each test costs ~1.6 s alone
  or in the run, and 4 workers left the 14-core machine ~60% idle. A `world` restore (save_state) was tried and dropped:
  no faster at 6 workers, and a saved copy broke a migration test. Numbers: `docs/test_speed_proposal_2026-10-23.md`.
  No test, assertion or app code changed.
- **root cause:** the suite grew (1,021 → 1,273 tests) while the full run stayed on 4 workers; each test costs
  ~1.6 s alone or in the run, so the run was worker-bound, with the 14-core machine ~60% idle.
- **files:** `CLAUDE.md`, `backend/pytest.ini`, `backend/scripts/make_test_worker_dbs.sh`,
  `backend/tests/conftest.py` (comment), `docs/test_speed_proposal_2026-10-23.md` · `5ffa62a`, on main as `da7c008`
  (full suite there: 1,273 passed, 415 s).
- **CLOSED 2026-11-02** — Ben: "close it ren".
