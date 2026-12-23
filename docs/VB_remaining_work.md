# Value Bridge — remaining work (2026-12-22)

**For:** Ben · **Replaces** the 2026-11-03 plan (in git history). **Unit: person-days** of build time (spec, review,
build, tests, browser check); Ben's own review hours not counted.

**State:** G1, G2 and G3 are on `main` (G3 as `42dddb2`, 2026-12-22). **Built:** the whole scope core, baselines, reports, control
panel, imports, archive and purge, admin approvals; Decisions, Benefits, Risks, Change requests and Issues are built
but **hidden for the first launch** (PS-5…PS-12, `frontend/src/app/launchScope.js`). **Cut:** WBS and progress (PS-1),
the offline viewer (PS-2).

**Status words:** Parked — agreed, not started (Ben 2026-11-18: "park it for now") · In progress · Done.

---

## Before go-live — internal UAT with real data (≈5 days) — **gate, Ben monitors**

Ben 2026-11-18: *"log all those four before go-live, and we're going to monitor that process."* Nothing goes onto the
internal server for consultants until all of them are Done (G3.5 added 2026-12-22).

| # | Item | Why it blocks | Days | Status |
|---|---|---|---:|---|
| G1 | **Password reset and change** — an admin resets a user's password; every user changes their own | There is none today; Ben was locked out on 2026-11-17 and needed a one-off script | 0.5 | **Built and merged 2026-11-27** (PW-1…PW-3); PW-4 / PW-5 merged (6be162d) |
| G2 | **Input / output replaces CRUD on the server** (PS-8, PS-14: retire old CRUD ticks once; move the four readers) | The coverage report shows every new requirement as missing output data; removing some data is refused | 1.5 | **Merged 2026-11-30** (main at cda5e84). **Deploy step for Janet (once, at G4):** after `upgrade head`, run `seeds.seed_project_templates`, then `scripts.apply_launch_scope --actor-email <admin> --operator <name>` with the API stopped; it ends with an error if any rule could not be switched off. The next freeze's diff then shows every old CRUD tick as removed (expected, PS-14) |
| G3 | **Safety pass before real users** — Sara's full production-depth review of everything since sign-off; the VB-005 backlog cleared or accepted with Ben line by line; **VB-011** fixed (the app must use the limited `vb_app` database login, never the owner) | Our own gate before real people and real client data; VB-011 lets a compromised app bypass every database guard | 2 | **Merged 2026-12-22** (`42dddb2`). Pieces 1 (VB-011) and 2 (restore guard, re-removal tool, `docs/DEPLOY.md`) were rebuilt 2026-12-22, the old PC being gone, with B9, B10 and B11; B1, B2, B6, B12, B17, B22 and B24 were built the same day. **Sara reviewed all of it 2026-12-22; her high and medium findings are fixed.** Every checkout made before G3 runs `python -m scripts.split_env` once. The S4-2 write-up is dropped (SB-10) |
| G3.5 | **Local testing and finish** — made-up data only; parts (a) to (d) below | Ben checks the screens himself and settles the last changes before the server is set up | ~0.5 + (d) | **In progress** (from 2026-12-22) |
| G4 | **Internal server setup** — HTTPS, nightly backups and one rehearsed restore, production settings (instance declared SHARED, instance stamp), **one platform admin, Ben** (AR-30), one restore rehearsed with both operating-system accounts; steps in `docs/DEPLOY.md`. Go-live target 2026-12-30 | Without backups and a tested restore, real data can be lost | 1 | **In progress.** Scripts, steps and documents built and rehearsed on this computer 2026-12-23 (AR-31, AR-32). Left: what IS provide (`docs/DEPLOY.md` §2), Ben's install, one restore on the real server |

### G3.5 — local testing and finish (SB-16)

Between G3 and G4. Days here are Lilly's own working time; waiting for approvals and Ben's testing time are not counted.

| Part | What | Days | Status |
|---|---|---:|---|
| (a) | **Rest of the SB-6 review backlog** — 4. two people saving one step (B16) · 5. data link to a party retired at that moment (B18) · 6. the Requirements and Functional Requirements imports use the screen's rules (B19) · 8. one count of steps using data (B21). Items 1–3 (B3, B4, B5) built 2026-12-22; item 7 and the Issues part of item 6 wait, below | ~0.1 | **Merged 2026-12-22** (`e7bbef9`) |
| (b) | **Small known fixes** — `npm audit` (7 packages, 2 critical) · VB-014, the slow Coverage report · the `--keys-only` retry (VB-005) · the other open VB-005 lines, each fixed or accepted · a fresh Sara check for L1, L2, L4 (SB-5) and N5 (G3), whose first wording is lost | ~0.3 | **Merged 2026-12-22** (`e7bbef9`) |
| — | **One merge into `main`**, on Ben's yes, after (a) and (b) and before he tests | — | **Done 2026-12-22** (`e7bbef9`) |
| (c) | **Local testing environment launched** on this computer with a demo database of its own; then Ben's screen checks and feedback | ~0.1 | **Environment built 2026-12-22** (`backend/scripts/local_demo.sh`); Ben's checks next |
| (d) | **UI enhancements from his feedback** (UF-1…UF-5). Piece 1, screens only: the dashboard, function chart, process panel, data entity, FR and header changes, waves hidden, and the small items from the (c) browser check. Piece 2, with a migration: systems named directly on a BR and an FR, the fit verdict, solutions out of daily use | set per piece | Piece 1 **built 2026-12-23**, waits for Ben's look; piece 2 **built 2026-12-23** (UF-3, UF-4, migrations 0095–0097, `docs/plans/g35d_model_change_plan_2026-12-23.md`), waits for its merge. **Deploy step:** after `upgrade head`, `seeds.seed_code_master`, `seeds.seed_project_templates`, then `scripts.apply_launch_scope`; `scripts.move_solutions` only where a database already holds solutions (Ben's demo, the main copy), on his word. **Business functions from Excel** (BU-1…BU-3, migration 0094): add, change and delete, **built 2026-12-23**, waits for its merge; no deploy step beyond `upgrade head` |

**Left out:** the after-go-live features below, and the screens hidden for the first launch. Ren decides the minor calls
(which small issues to fix or accept, package updates that pass every test) and tells Ben. G3.5 is done when Ben says
the screens are good; then G4.

**Shortcut, if Ben wants it:** a first round with **made-up data and our own team only** can start after G1 and G2
(≈2 days) on a properly set-up server; G3 must be Done before any real client data goes in.

**After G3, before real client data:** (1) one database change for B7, B8, B13 and B15 (SB-5): **built 2026-12-22**,
migrations 0089–0092. **Deploy step (once, at G4):** read what 0092 prints: each status a project added itself, kept as
reports treat it today. (2) The owner-login and audit-trail fix
(Ren's record, 2026-12-04): covered by VB-011, 0089 and 0090, nothing more to build (SB-14). (3) SB-11…SB-13, migration
0093: **built 2026-12-22**, no deploy step beyond `upgrade head`.

**Small leftovers (done with G2, 2026-11-30):** switch off the RACI control rules (`org_impact_heatmap`,
`stakeholder_engagement`, PS-6); new-project templates start with the hidden modules off; trim the panel's unused
background calls (volume, RACI codes).

## After go-live — decided or proposed, not started

| Item | Status | Days |
|---|---|---:|
| **Admins 2, 3 and 4** (AR-30); making them also ends Ben's time as server operator (AR-31) — until 30 days after 3 and 4 are made, no project can be removed. Make them at the latest 32 days before the first removal could be due, and before signing a contract that promises one. **Choose admin 2 early and give that person no ordinary account**; steps in `docs/DEPLOY.md` §2. Then rehearse one removal | Waiting for Ben to name them | under an hour of the operator's time, then 30 days' wait |
| **Two Issues import fixes** (SB-17) — the Issues import uses the screen's rules (Issues part of B19) · a stakeholder renamed after an export can no longer make another person the raiser on re-import (B20) | Waiting until Issues is switched on; do both before that | ~0.1 of Lilly's own time |
| **A change request's trace records BR → system** (UF-3) — one small migration (`ck_cri_route`) | Before change requests are switched on | not estimated |
| **Move a business function under another parent** (BU-3), on screen or by file. Neither can do it today: it re-codes everything below, so it needs its own rules and preview | Later; plan owed | not estimated |
| **Confirmed prior process** — tick the real earlier processes, or draw process → process arrows on the DFD (PO-1, history §1) | Open question for Ben; plan owed | ~2 |
| **Walk an old version** — open an agreed baseline and browse its chart, DFDs, entities, interfaces, organisation, systems read-only (`docs/plans/baseline_viewer_plan_2026-11-17.md`) | Plan, 2 questions for Ben | 3 |
| **Slim ROI per solution** (PS-3) — needs Effort back on (PS-13) | Waiting | 2 |
| Spec rewrite for PS-1…PS-14 (design §4, §5, §7, §12) | Owed | 1 |
| Program roll-ups · Japanese and Thai · Version comparison screen (old Phase 4) | Later | 9 |
| Azure (Container Apps, Key Vault, Entra ID) — only if the internal server is replaced | Later | 4 |

## Open bugs (re-derive from `BUGLOG.md`)
VB-014 (Coverage report slow) · VB-005 (the review backlog, answered 2026-12-22). Both are in G3.5 (b).
