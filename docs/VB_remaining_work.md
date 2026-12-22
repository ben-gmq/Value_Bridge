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
internal server for consultants until all four are Done.

| # | Item | Why it blocks | Days | Status |
|---|---|---|---:|---|
| G1 | **Password reset and change** — an admin resets a user's password; every user changes their own | There is none today; Ben was locked out on 2026-11-17 and needed a one-off script | 0.5 | **Built and merged 2026-11-27** (PW-1…PW-3); PW-4 / PW-5 merged (6be162d) |
| G2 | **Input / output replaces CRUD on the server** (PS-8, PS-14: retire old CRUD ticks once; move the four readers) | The coverage report shows every new requirement as missing output data; removing some data is refused | 1.5 | **Merged 2026-11-30** (main at cda5e84). **Deploy step for Janet (once, at G4):** after `upgrade head`, run `seeds.seed_project_templates`, then `scripts.apply_launch_scope --actor-email <admin> --operator <name>` with the API stopped; it ends with an error if any rule could not be switched off. The next freeze's diff then shows every old CRUD tick as removed (expected, PS-14) |
| G3 | **Safety pass before real users** — Sara's full production-depth review of everything since sign-off; the VB-005 backlog cleared or accepted with Ben line by line; **VB-011** fixed (the app must use the limited `vb_app` database login, never the owner) | Our own gate before real people and real client data; VB-011 lets a compromised app bypass every database guard | 2 | **Merged 2026-12-22** (`42dddb2`). Pieces 1 (VB-011) and 2 (restore guard, re-removal tool, `docs/DEPLOY.md`) were rebuilt 2026-12-22, the old PC being gone, with B9, B10 and B11; B1, B2, B6, B12, B17, B22 and B24 were built the same day. **Sara reviewed all of it 2026-12-22; her high and medium findings are fixed.** Every checkout made before G3 runs `python -m scripts.split_env` once. The S4-2 write-up is dropped (SB-10) |
| G4 | **Internal server setup** — HTTPS, nightly backups and one rehearsed restore, production settings (instance declared SHARED, two admins to approve an admin, instance stamp), **four platform admins made on the first day** (no project can be removed until 30 days later), one removal and one restore rehearsed with both operating-system accounts; steps in `docs/DEPLOY.md` | Without backups and a tested restore, real data can be lost | 1 | Parked |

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
| **Review backlog, second part** (SB-6) — 1. one way to create an admin account (B3) · 2. a switched-off user's memberships shown (B4) · 3. a test of every admin-only screen (B5) · 4. two people saving one step (B16) · 5. data link to a party retired at that moment (B18) · 6. imports use the screen's rules (B19) · 7. renamed stakeholder on re-import (B20) · 8. one count of steps using data (B21) | Agreed (Ben 2026-12-22). **1–3 built 2026-12-22**; 4–8 open | ~2.5 |
| **Confirmed prior process** — tick the real earlier processes, or draw process → process arrows on the DFD (PO-1, history §1) | Open question for Ben; plan owed | ~2 |
| **Walk an old version** — open an agreed baseline and browse its chart, DFDs, entities, interfaces, organisation, systems read-only (`docs/plans/baseline_viewer_plan_2026-11-17.md`) | Plan, 2 questions for Ben | 3 |
| **Slim ROI per solution** (PS-3) — needs Effort back on (PS-13) | Waiting | 2 |
| Spec rewrite for PS-1…PS-14 (design §4, §5, §7, §12) | Owed | 1 |
| Program roll-ups · Japanese and Thai · Version comparison screen (old Phase 4) | Later | 9 |
| Azure (Container Apps, Key Vault, Entra ID) — only if the internal server is replaced | Later | 4 |

## Open bugs (re-derive from `BUGLOG.md`)
VB-014 (Coverage report slow — after go-live) · VB-005 (the review backlog, answered 2026-12-22).
