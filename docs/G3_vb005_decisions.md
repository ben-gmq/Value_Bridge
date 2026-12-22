# G3 — standing review backlog (VB-005): decisions for Ben

- **Date:** 2026-11-30 · **Source:** `BUGLOG.md` entry VB-005, lines 247–759 (the whole entry, read in four parts:
  247–376, 376–505, 506–635, 636–759).
- **Why:** before real users and client data (gate G3), every backlog line is fixed or accepted by you, line by line.
  A separate full security review runs alongside; this list is only the backlog.
- **Counts:** 132 items (bundled bullets kept as one item where one answer fits).
  **A** already fixed, awaiting your close: 19 · **B** fix / decide before real users: 24 (21 FIX, 3 DECIDE;
  about 50 hours together) · **C** accept for now: 78 · **D** close as moot: 11.
- **Light code check only** (2026-11-30): login limit, upload-refusal audit, forced audit timestamp, issue
  `extra="forbid"`, issue-page project check and system-flag on "Proposed" were all still missing — confirmed open.
- **Answered by Ben, 2026-12-22** (history SB-1…SB-9): A and D closed · C accepted · B1 both (rule and record) ·
  B14, B23 closed · in G3: B2, B6, B9–B12, B15, B17, B22, B24 · separate database change: B7, B8, B13 · after
  go-live: B3, B4, B5, B16, B18–B21. (B15 moved to the database change, SB-5; B7, B8, B13 and B15 built 2026-12-22.)
- **How to answer:** A — one word ("close"). B — per line. C and D — one word per group unless you want one pulled out.

## Group A — Already fixed, awaiting your close (recommendation: CLOSE all)

- A1. sara LOW-3, slice 2 — reviewers no longer see edit buttons on the step panel.
- A2. sara L5, slice 2 canvas — reviewers can no longer drag or redraw the flow.
- A3. sara L7, slice 2 canvas — pinned boxes now push others clear, no overlap.
- A4. sara L8, slice 2 canvas — arrow labels now hide when zoomed far out.
- A5. sara M1, slice 3 DFD — one shared layout-save routine for all three diagrams.
- A6. sara M2, slice 3 DFD — "DFD" menu item now opens the chart with a hint.
- A7. sara L3, slice 3 DFD — a drag just before Reset no longer re-pins the box.
- A8. sara L3, slice 3 Mermaid — invisible text-direction characters stripped from exports.
- A9. UAT 10a — "New trigger" button no longer overflows the process panel.
- A10. UAT 10d-2 — chart toolbar no longer wraps on a laptop screen.
- A11. UAT 13a-1 — selected process name no longer cut to one letter.
- A12. sara (13d, out of slice) — data link now locks the entity first (fixed with VB-009).
- A13. sara M2 + M3, slice 16 step 1 — archive migration test added; design wording carve-out approved (AR-14).
- A14. sara L4 + L5, weekly archive check — duplicate admin alert removed; script exit code now tested.
- A15. sara, test speed (two LOWs; also slice 17 L-6) — test-database name guard tightened; library copy-back fixed.
- A16. sara M3, approvers setting — single-owner mode refused unless the app address is this computer.
- A17. design-auditor N2, slice 1e-b — import names matching two records now a clear row error.
- A18. sara L2, slice 1f piece 4 — one shared print timestamp for Excel and PDF.
- A19. sara L1 + L2, Control-C3 — "untraced" now worked out one way; retired-tick view consistent (RK-6).

## Group B — Fix before real users

- B1. Q5, Slice 3 design review · Mermaid diagram export can carry client names to an outside website (mermaid.live puts the whole diagram in its link), and exports aren't recorded · client content leaves Fortience without trace · 0–3 h · **DECIDE**: (a) written rule — FTC-approved tools only, (b) record every export in the audit log, (c) both. Recommend (c).
- B2. sara L-1, G1 passwords · no limit on wrong password guesses at login or on "change password" · someone can guess a consultant's password unhindered · 4 h · **FIX** (5 tries per 15 min, then refuse).
- B3. sara M1, slice 3 piece 0 · platform-admin accounts are created by three separate copies of the code · a password or email-domain rule added to one copy is missed by the others, letting a weaker admin in · 3 h · **FIX** (unclear how much slice 17's admin-request work already merged — check during fix).
- B4. sara L4 + L9, access slices A/B · a switched-off or demoted user's project and program memberships may not show on the member list or in the "what comes back" check · an admin can't see access that silently returns when the user is switched back on · 2 h · **FIX** (slice B may have done part — check during fix).
- B5. sara L2, Control-C C2 · no test lists every platform-admin-only screen and proves an ordinary editor is refused · a future change could open an FTC-only setting to client-side editors unnoticed · 1 h · **FIX**.
- B6. sara LOW-6, slice 4a-1 · a hostile upload (booby-trapped spreadsheet) is refused but leaves no record · the clearest sign of someone probing the app goes unseen · 1.5 h · **FIX**.
- B7. sara own note, slice 16 (0072–0073) · the database doesn't stamp the time on audit records itself, so the app could write a back-dated one · the 30-day waiting rule on admin grants could in principle be dodged (no screen does it today) · 1 h · **FIX** (needs migration).
- B8. design-auditor D4, slice 17 (+ approvers L5) · "kept forever" records (removal requests, keys, admin grants, the settings log) can be wiped by the database owner with one bulk-empty command (TRUNCATE) · the permanent trail of who was made admin and what was removed can vanish · 2 h · **FIX** (needs migration).
- B9. sara L3 + L5, slice 16 step 2 · archive folders may be set inside the code folder; stamping the server's identity leaves no audit record · encrypted client archives could end up in the code repository; an identity change is untraceable · 1.5 h · **FIX**.
- B10. sara L6, L-e, L5, slice 16 removal/key destruction · three deploy-runbook lines missing: owner login must be named `vb_owner`; answer the removal prompt promptly; keep the key folder out of every backup · a "destroyed" client's data survives in a backup, or removals fail on the server · 1 h (writing) · **FIX**.
- B11. sara L-a, L-h, key-destruction tests, slice 16 · untested paths in project removal and key destruction (stray files, retry with unreadable proof, lock refusal, re-removal, single "keys destroyed" record) · these permanently destroy client data — a silent fault is unrecoverable · 4 h · **FIX**.
- B12. sara M1, slice 16 request screens · one-off data-fix scripts run over every project, including one with a removal pending · a project awaiting removal is changed after approval, so what's removed isn't what was approved · 2 h · **FIX**.
- B13. sara L-2, slice 6c · the effort-rate table (days per FR type and size, which drives price) is editable column-wide; a rate's type or size can be re-pointed without a new version · priced estimates can change with no visible reason trail · 2 h · **FIX** (needs migration).
- B14. sara L-2, slice 5 (+ slice 6a) · if a project hides the "Proposed" solution or "Specified" FR status, every new solution / FR crashes (error 500) · a project admin's tidy-up blocks the whole team · 1 h · **DECIDE**: (a) make those two statuses system-fixed, (b) refuse hiding a status the app uses as a default. Recommend (a).
- B15. sara L-1, slice 5 (+ 6a, 6b-2, 6c, night-batch L2/L3) · reports pick out "rejected" solutions, "agreed" BRs, two-way interfaces and "frozen" baselines by their literal code, not by their meaning flag (VB law 5) · a renamed or added status quietly gives wrong coverage and effort figures to the client · 4 h · **FIX**.
- B16. sara L7, night batch · two people saving the same process step at once can deadlock and show a crash (500) instead of "someone else changed this" · normal users hit a confusing error and lose their edit · 2 h · **FIX** (once, centrally).
- B17. sara L6, slice 15 backend · a huge record number sent to the API crashes it (500) · anyone can trigger server errors, noisy and flagged by any security scan · 2 h · **FIX** (one shared rule).
- B18. sara L-3, VB-009 review · linking a data flow doesn't lock the outside party first · a flow can land on a party retired the same instant (orphaned data) · 0.5 h · **FIX**.
- B19. sara M3, slice 1e-a imports · the BR / FR / Issue spreadsheet imports re-implement the screen's rules instead of calling them · an import can accept a change the screen refuses, putting invalid data in front of the client · 6 h · **FIX**.
- B20. sara L2, slice 1e-a · a stakeholder renamed after export can, on re-import, make a different person of the old name the issue raiser · wrong person shown as raising an issue · 2 h · **FIX**.
- B21. sara M3, G2 · "which process steps use this data" is worked out five separate times · coverage report and control panel can disagree on the same project · 3 h · **FIX**.
- B22. sara L6, slice 8 · the baseline freeze's component check doesn't probe link tables · a priced, signed-off baseline could silently miss live links · 2 h · **FIX** (add the probes or a test).
- B23. design-auditor Q5, slice 6b-1 · data migration map counts only "as-is" systems; the gap report counts "as-is" and "both" · two client reports disagree on which systems are migrated · 1 h · **DECIDE**: (a) "both" counts as a migration source, (b) it doesn't. Unclear if Control-B1 already settled it — check.
- B24. sara L-1 / L-10, slices 4a-2/4a-3 · the 90-day purge of uploaded import rows has no schedule, no screen and no failure signal · client spreadsheet content stays past the promised 90 days (Q14) and nobody notices · 2 h · **FIX** (non-zero exit + IS schedules it, like the weekly check).

## Group C — Accept for now (recommendation: ACCEPT all)

- C1. sara L1, slice 3 DFD · spec says "Auto-arrange and Reset"; screen has only Reset · wording only — confirm Reset is the auto-arrange.
- C2. sara L1, slice 3 ERD · no test pins the ERD's query count · speed guard only; fine at current sizes.
- C3. UAT B, slice 3 · DFD / ERD take 5–8 s to draw the first time · slow, not wrong.
- C4. UAT C, slice 3 · parallel lines and their labels overlap on diagrams · cosmetic.
- C5. UAT D, slice 3 · an expanded ERD card can overlap neighbours · cosmetic; Reset fixes it.
- C6. UAT E, slice 3 · minimap covers the ERD on a phone · phone use not in scope.
- C7. builder, slice 3 ERD · an open ERD refreshes up to 30 s late after a step edit · reload fixes it.
- C8. builder, slice 3 Mermaid · export check borrowed another app's tool · test-only; manual paste stands.
- C9. design-auditor A-SR-7 · freeze vs a step retired with its BR — warn or block · unclear if slice 8 settled it; check, else accept.
- C10. sara L2, step retire · node panel offers the wrong restore first · costs one extra click.
- C11. sara L3, step retire · "restore these first" list split on a ";" in a name · cosmetic.
- C12. sara L5, step retire · a test leaves a stray class registered · test-only.
- C13. design-auditor + sara L4, suggest arrows · restoring a step brings its old arrows back beside new ones · visible, user removes them.
- C14. sara LOW-1, slice 4 schema · "merge never retires" held by the commit check, not a database rule · commit re-check holds it.
- C15. sara LOW-2, slice 4 schema · no database rule proves a purged batch's name was blanked · code does it; proof only.
- C16. sara LOW-5, slice 4a-1 · test doesn't prove a big file is refused mid-read · code does stop; proof only.
- C17. builder, slice 4a-1 · some import messages fall back to English · nothing lost; translation polish.
- C18. UAT, slice 4a-1 · error row also shows an "Add" chip · cosmetic.
- C19. sara L-4 + L-5, slice 4a-2 · field counts merged in the router; a duplicated helper · internal tidy-up.
- C20. sara L-6, slice 4a-2 · preview of a composite-key group lists no members · display only.
- C21. sara L-7, slice 4a-2 · one rename-race case untested · test-only.
- C22. sara L-9, slice 4a-2 · large-upload size allowance covers unknown addresses (then 404) · needs a login; minor.
- C23. sara L-3, L-4, L-6, round-2 L-2, slice 4a-3 · import-purge tidy-up, a rare race, test gaps, odd totals on a part-purged batch · display / test only.
- C24. design-auditor note, slice 6b-2 · FR-type change blocked by a generic 409 · message wording only.
- C25. sara L10, slice 7c · legacy system links on to-be steps can't be unlinked on the step · rare legacy data.
- C26. sara L7, slice 8 · baseline integrity re-checked and diffed in full every read · speed at sizes we don't have.
- C27. sara M4 rest, slice 8 · first-freeze race guarded but not tested · database rule holds it.
- C28. UAT 9 · dashboard counts use the heavy freeze preview · speed at sizes we don't have.
- C29. UAT 9 · BR page keeps its own copy of two panels · internal tidy-up.
- C30. UAT 9 · DFD dense on a big branch · cosmetic.
- C31. UAT 10d-1 · breadcrumb collides with a pill at 400 px · phone width.
- C32. UAT 10d-3 · page scrolls before the columns pin · cosmetic.
- C33. test-runner, slice 10d · two serializer warnings in tests · test noise only.
- C34. UAT 13a-2 · viewer sees "Settings" in the rail · screens inside are read-only.
- C35. sara L3, slice 10c · "keys only" hint rule lives in two places · internal tidy-up.
- C36. UAT 10c-1 · hidden project shows the empty shell under "Not found" · no names leak; cosmetic.
- C37. sara L3, slice 13d · drawing a link someone just drew shows 409 · message wording.
- C38. review L1, VB-007/010 · second Back returns to the guarded screen · navigation nuisance.
- C39. review L2, VB-007/010 · Chrome toolbar double-Back unchecked by hand · one manual check, low impact.
- C40. review L3, VB-007/010 · a future "#" link would raise the prompt · no such link exists.
- C41. test-runner, slice 10c · interrupted test run leaves rows needing a hand clean · test-only.
- C42. sara L1, L3–L6, L8, night batch · router assembly, silent dashboard cards, full diff per visit, no-op volume saves, housekeeping · tidy-up and speed.
- C43. sara L2, L4, L7, slice 11a · BR priority not on the list; reversed diff untested; backfill marker · display / test only.
- C44. Lilly, slice 11a · requirement line labelled differently in diff vs panel · wording.
- C45. sara L4 + L9, slice 11c · flow-note has no edit button yet; per-flow queries · minor.
- C46. sara L3, test harness · bcrypt strength is the library default (12), not pinned · same value today.
- C47. sara L4, L8, criterion 19, wave 1g · code-lists screen ~25 counts; four untracked scratch files; race proven by lock order · speed; delete the scratch files on your click.
- C48. sara L3 + L4, access slice B · duplicated checks; member-move does many small queries · tidy-up / speed.
- C49. sara L1–L5, slice 14 step A · downgrade edge, a missing test, bare ids in a message, silent org-unit load, third copy of a list · migration-reverse / cosmetic.
- C50. sara L5 + L7, slice 14 step B · unknown fields ignored rather than refused; no race test · data rule still holds.
- C51. sara L8, slice 14 + sara L2, change requests · issue / CR page doesn't check it belongs to the project in the address · server still refuses wrong writes; display only.
- C52. sara L2, L3, L5, slice 14 step C · lazy link reads, area filter wording, untyped rows · speed / tidy-up.
- C53. ui-verifier L1–L6, slice 14 · chip cut, empty picker, contrast, wording, date format · cosmetic.
- C54. sara L5, slice 15 · wave plan silently spreads a gap only on corrupt data · corrupt data only.
- C55. sara L3, L4, L8–L10, slice 15 screens · current wave computed twice, no confirm on "remove from all waves", wording, empty column, button names · recoverable / cosmetic.
- C56. sara L1 + L2, slice 16 step 1 · archive row's counter can be set lower; written and failed in one update · no screen does it.
- C57. sara L-4 + M-3 option, slice 17 · fifth test-only trigger bypass; optional extra bootstrap check · test-only / optional hardening.
- C58. sara LOW-4, LOW-5, browser, slice 16 project status · closed-to-closed untested; retired status shows "—" · needs a second closed code first.
- C59. sara L3, L5, 400 px, weekly archive check · English error text, one file state untested, narrow-screen columns · cosmetic / test-only.
- C60. sara L6, L7, L8, approvers setting · first stamp without operator, banner hides on load failure, a code note · one-off command; cosmetic.
- C61. sara L1, L3, L4, L5, slice 1e-a · ids not numbers in a message, per-row queries, defaults written twice, one router check · tidy-up.
- C62. sara L1, L3, L4, slice 1e-b a2 · double space in a name re-imports as a rename; duplicated helpers · accept spec rule 13 (clean the name).
- C63. sara (L) ×2, slice 1e-b a1 · a downgrade test is thin; DFD reads "has steps" from the code format · test / exactness only.
- C64. sara L1 (piece 4) + L1 (piece 143), slice 1f · filter line shows raw code and is built twice · wording.
- C65. sara L2 + forward note, slice 1f piece 134 · Edit offered on retired programs (server refuses); client change keeps members · decide the member rule when client logins are designed.
- C66. sara L2 + L3, slice 1f piece 67 · same-named areas can give the wrong hint text · reason text only.
- C67. sara L4, slice 1e-b piece b · flow import rescans rows · speed at sizes we don't have.
- C68. sara L3 + L5, Control-A · retired rule shows "run the seed"; panel re-verifies baselines · SQL-only case / speed.
- C69. sara M2, M3, L5, Control-B1 · private helpers shared across files; heavy panel load; broken-chain BRs left out silently · tidy-up / speed / corrupt data only.
- C70. sara L2 + L5, Control-B2 · a tie names one unit; heat map computed twice · display / speed.
- C71. candidate, change requests · a new control rule on the age of open CRs · an enhancement; needs your thresholds later.
- C72. sara L1, L3, L5, L6, change requests · raw codes shown, copied lookup, a test blind spot, whole-project recompute · cosmetic / tidy-up.
- C73. sara L1–L5 + UAT, Benefits · last writer wins on a share %; slow register; untranslated joins; tidy-ups · spec chose this; cosmetic.
- C74. sara L3, D2-1, D2-4, DC-6 + UAT, Decisions · no unsaved-changes guard; a lost reply then re-save makes a duplicate; archive run must include decisions; redaction later · rare; D2-4 goes into that slice's acceptance.
- C75. sara L1 + L2, Risks · report works out "untraced" itself; downgrade drops an edited default rule · seed restores it.
- C76. sara L-6 + PW-4/PW-5 note, G1 · passwords past 72 bytes compare oddly; command-line reset not counted · edge cases.
- C77. sara L4b, L5, L7, G2 · restored retired project keeps two launch-hidden rules on; template retires unrecorded; route name; script's refusal path deliberately untested · rare; rename later.
- C78. ui-verifier (unreproduced), Benefits · one focus error from a toggle button, not seen again · watch for it.

## Group D — Close as moot (recommendation: CLOSE)

- D1. R2-S11, design round 2 · only applies if Entra single sign-on is adopted; login stays password-based.
- D2. R2-NEW-1…3, Slice 3 round 2 · ERD build rules for slices 3b/3c, both built since.
- D3. SR-1…SR-5, step-retire round 2 · build rules settled when step retire was built.
- D4. 4a-R1…R9, Slice 4a round 2 · build rules settled when slice 4a was built.
- D5. sara M3 residual, M4, M6, L1–L4, L9 + Ren trial line, approvers setting · bite only with one approver; production is declared SHARED (one-way), which keeps two.
- D6. sara L7, slice 11c · already accepted in the slice (user asked for that FR).
- D7. sara L5, slice 1f piece 143 · already accepted under spec A3.
- D8. sara M1 note, slice 16 0074 · already marked accepted in the review.
- D9. ui-verifier, slice 1e-b piece b UI · left unfixed on your own instruction.
- D10. builder, slice 4a-1 · leading tab / line-break trimming already accepted as safer.
- D11. UAT 13a-3 question · about CRUD ticks, which G2 retired for launch (PS-14).
