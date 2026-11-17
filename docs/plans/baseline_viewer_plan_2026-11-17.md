# Plan — open an agreed version and look around it (Ben 2026-11-17, item 6)

**For:** Ben · **Status:** plan, awaiting approval — nothing built.

## What Ben asked
"Are we able to use the baseline function? If so, it has to be a better UI of exactly what I'm doing. If I am able
to see other versions, how am I supposed to see the business functions, the data flow diagrams, the data entities,
interface, organization, and system?"

## What exists today
- **Baselines page:** freeze a version, approve it, list versions.
- **One version's page:** counts of what it holds, its integrity check, and **Compare with the working set** (the diff
  panel: added / changed / removed per area, with before / after per row).
- **Server:** `GET /baselines/{id}/rows/{entity}` already returns any frozen area's rows, read-only; the header's
  version chip already knows when a page is "viewing" a version (`shell.viewing`).
- **Missing:** a way to *walk* a version the way you walk the live project — its chart, its DFDs, its entities.

## Proposal — a "viewing version vX.Y" mode
1. On a version's page, **Open this version** switches the app into a read-only viewing mode: a violet banner
   "Viewing v1.2 (approved 3 Dec) — read-only · Back to working", and the header chip says the same.
2. In that mode the rail shows the same screens — **Business functions, DFD, Data entities (with ERD), Interfaces,
   Organisation, Systems** — each drawing the frozen rows instead of the live ones. Every edit control is hidden.
3. Each screen gets a **Changed since this version** toggle that highlights rows (and DFD boxes) that differ from the
   working set, reusing the diff that is already built.
4. Leaving the mode is one click; links never mix a frozen screen with a live one.

## Size and risk
- **About 3 days**, screens only: one shared "frozen source" switch in the data hooks, then the six screens read
  through it. No database change, no new table, no migration.
- **Grade 2** — a wrong frozen view could be shown to a client as "what was agreed". Proof: each screen opened on a
  version with a known change, checked against the diff; the read-only mode checked for any live write.
- Waits for the CRUD → input / output slice (PS-8), so the frozen screens are built once, on the new model.

## Questions for Ben
1. Is read-only walking enough, or do you also want to **print / export a version** (PDF of the chart and DFDs)?
2. Should a client read-only login see only approved versions, or the working set too?
