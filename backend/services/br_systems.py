"""The systems a business requirement names, and the verdict on each (UF-3, UF-4).

A verdict is NOT_JUDGED, FIT, GAP or NOT_USED, read by behaviour (law 5). The database holds: no live row under a retired
end, NOT_USED needs a reason, and "no system needed" excludes every live system but a NOT_USED one (0096). Here those get
a message that names the rows, plus the one rule the database cannot see: a system marked as-is only takes no FIT or GAP
(re-proved by the consistency line `as_is_system_in_use`).

Lock order (SR-5): step → BR → application, all FOR SHARE, then the pair's row. Setting "no system needed" locks the BR
FOR UPDATE (services/business_requirement), so the two sides wait for each other."""
from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from models import Application, BfcNode, BrApplication, BrFunctionRequirement, BusinessRequirement, CodeMaster, FunctionRequirement
from services import audit, lifecycle
from services.application import is_as_is_only
from services.code_master import validate_required_code

NOT_USED = "NOT_USED"
JUDGED_IN_USE = ("FIT", "GAP")                       # the verdicts that say the system will do this (behaviours)
UNUSED_LINE, OUTSIDE_LINE = "fr_on_unused_system", "fr_system_outside_its_brs"


def scoped_application(db: Session, project_id: int, application_id: int) -> Application:
    """Another project's system, live or retired, is the same 404 as a missing one (DR1-S1). No lock."""
    app = db.scalars(select(Application).where(Application.application_id == application_id,
                                               Application.project_id == project_id)).one_or_none()
    if app is None:
        raise HTTPException(404, "Not found")
    return app


def hold_live(db: Session, app: Application) -> Application:
    """FOR SHARE, then live: a retire or a lifecycle change waits for this write."""
    lifecycle.lock_for_share(db, app)
    if not app.is_active:
        raise HTTPException(409, f"{lifecycle.label(app)} is retired. Restore it first.")
    return app


def _reason(value: str | None) -> str | None:
    return (value or "").strip() or None


def _check(br: BusinessRequirement, app: Application, fit: CodeMaster, reason: str | None) -> None:
    if fit.behaviour_code == NOT_USED and reason is None:
        raise HTTPException(422, f"Say why {app.application_code} is not used")
    if fit.behaviour_code in JUDGED_IN_USE and is_as_is_only(app):
        raise HTTPException(422, f"{app.application_code} is marked as-is only, so it cannot be judged {fit.label.lower()}. "
                                 "Mark it Both first.")
    if fit.behaviour_code != NOT_USED and br.no_system_needed:
        raise HTTPException(409, f"{br.br_number} says no system is needed. Clear that before naming a system.")


def _lock_br(db: Session, br: BusinessRequirement) -> None:
    lifecycle.lock_for_share(db, db.get(BfcNode, br.bfc_node_id))
    lifecycle.lock_for_share(db, br)
    if not br.is_active:
        raise HTTPException(409, f"{br.br_number} is retired. Restore it first.")


def _fit(db: Session, project_id: int, fit_code: str) -> CodeMaster:
    return validate_required_code(db, project_id, "BR_SYSTEM_FIT", fit_code, "fit_code")


def not_judged(db: Session, project_id: int) -> CodeMaster:
    """The verdict of a system nobody has judged yet (services/solution_move)."""
    return _fit(db, project_id, "NOT_JUDGED")


def in_use(db: Session, br_id: int) -> list[BrApplication]:
    """The live systems that stop a requirement from saying "no system needed"."""
    return list(db.scalars(select(BrApplication).where(
        BrApplication.br_id == br_id, BrApplication.is_active, BrApplication.fit_behaviour != NOT_USED)
        .order_by(BrApplication.br_application_id)))


def add(db: Session, actor_id: int, br: BusinessRequirement, application_id: int, fit_code: str,
        fit_reason: str | None) -> tuple[BrApplication, list[dict]]:
    app = scoped_application(db, br.project_id, application_id)
    _lock_br(db, br)
    hold_live(db, app)
    fit, reason = _fit(db, br.project_id, fit_code), _reason(fit_reason)
    _check(br, app, fit, reason)
    row = db.scalars(select(BrApplication).where(BrApplication.br_id == br.br_id,
                                                 BrApplication.application_id == app.application_id)
                     .with_for_update(of=BrApplication)).one_or_none()
    if row is None:
        row = BrApplication(project_id=br.project_id, br_id=br.br_id, application_id=app.application_id,
                            fit_code_id=fit.code_id, fit_behaviour=fit.behaviour_code, fit_reason=reason,
                            created_by=actor_id)
        db.add(row)
    elif row.is_active:
        raise HTTPException(409, f"{br.br_number} already names {app.application_code}")
    else:                                                     # naming it again restores the same row (S1-7)
        lifecycle.relink(db, actor_id, row, detail={"previous_fit_code": row.fit_code,
                                                    "previous_fit_reason": row.fit_reason})
        row.fit_code_id, row.fit_behaviour, row.fit_reason = fit.code_id, fit.behaviour_code, reason
    return row, _finish(db, br, row)


def update(db: Session, actor_id: int, br: BusinessRequirement, row: BrApplication, row_version: int, sent: dict
           ) -> tuple[BrApplication, list[dict]]:
    """`sent` holds only what the request carried; the replaced verdict and reason stay in the audit trail."""
    _lock_br(db, br)
    app = hold_live(db, db.get(Application, row.application_id))
    lifecycle.lock(db, row)
    lifecycle.check_live(row, row_version)
    fit = _fit(db, br.project_id, sent["fit_code"]) if sent.get("fit_code") is not None else row.fit_code_row
    reason = _reason(sent["fit_reason"]) if "fit_reason" in sent else row.fit_reason
    _check(br, app, fit, reason)
    if (fit.code_id, reason) != (row.fit_code_id, row.fit_reason):
        audit.record(db, "RECORD_UPDATED", actor_id=actor_id, project_id=row.project_id, target_table="br_application",
                     target_id=row.br_application_id,
                     detail={"label": lifecycle.label(row), "previous_fit_code": row.fit_code,
                             "previous_fit_reason": row.fit_reason})
        row.fit_code_id, row.fit_behaviour, row.fit_reason = fit.code_id, fit.behaviour_code, reason
        row.updated_by = actor_id
    return row, _finish(db, br, row)


def _finish(db: Session, br: BusinessRequirement, row: BrApplication) -> list[dict]:
    db.flush()
    warnings = fr_warnings(db, _frs_on(db, br.br_id, row.application_id))
    db.commit()
    db.refresh(row)
    return warnings


def remove(db: Session, actor_id: int, br: BusinessRequirement, row: BrApplication, row_version: int) -> list[dict]:
    """Soft. No FR changes: the response names the ones whose system none of their requirements lists any more."""
    lifecycle.lock(db, row)
    lifecycle.unlink(db, actor_id, row, row_version, commit=False)
    db.flush()
    warnings = fr_warnings(db, _frs_on(db, br.br_id, row.application_id))
    db.commit()
    return warnings


def _frs_on(db: Session, br_id: int, application_id: int) -> list[int]:
    return list(db.scalars(select(BrFunctionRequirement.fr_id)
                           .join(FunctionRequirement, FunctionRequirement.fr_id == BrFunctionRequirement.fr_id)
                           .where(BrFunctionRequirement.br_id == br_id, BrFunctionRequirement.is_active,
                                  FunctionRequirement.application_id == application_id)))


def refuse_as_is_restore(db: Session, rows) -> None:
    """A requirement's judged system, or an FR's, may have been marked as-is only while the row was retired. The system
    is held FOR SHARE, so it cannot change before the restore commits."""
    held = {}
    for r in rows:
        if isinstance(r, BrApplication) and r.fit_behaviour in JUDGED_IN_USE or (
                isinstance(r, FunctionRequirement) and r.application_id is not None):
            held[r.application_id] = r.application_row
    names = []
    for _, app in sorted(held.items()):
        lifecycle.lock_for_share(db, app)
        if is_as_is_only(app):
            names.append(app.application_code)
    if names:
        raise HTTPException(409, f"Now marked as-is only: {', '.join(names)}. Mark it Both before restoring this.")


# ---- what the reports read ----------------------------------------------------------------------------------------
def verdicts(db: Session, project_id: int) -> dict[tuple[int, int], tuple[str, Application]]:
    """(BR, system) → (verdict behaviour, system) for every live row. The caller keeps the BRs it reports on."""
    return {(r.br_id, r.application_id): (r.fit_behaviour, a) for r, a in db.execute(
        select(BrApplication, Application).join(Application, Application.application_id == BrApplication.application_id)
        .where(BrApplication.project_id == project_id, BrApplication.is_active, Application.is_active))}


def will_do(behaviour: str, app: Application) -> bool:
    """The one rule for "this system does this requirement in the future state", in every report and the to-be DFD:
    not ruled out, and not a system marked as-is only (nobody can judge one fit or gap until it is marked Both)."""
    return behaviour != NOT_USED and not is_as_is_only(app)


def future_pairs(db: Session, project_id: int) -> set[tuple[int, int]]:
    return {pair for pair, (behaviour, app) in verdicts(db, project_id).items() if will_do(behaviour, app)}


# ---- lists -------------------------------------------------------------------------------------------------------
def shown(row: BrApplication) -> dict:
    a = row.application_row
    return {"br_application_id": row.br_application_id, "br_id": row.br_id, "application_id": a.application_id,
            "application_code": a.application_code, "application_name": a.application_name,
            "lifecycle_code": a.lifecycle_code, "fit_code": row.fit_code, "fit_behaviour": row.fit_behaviour,
            "fit_reason": row.fit_reason, "row_version": row.row_version}


def systems_of_br(db: Session, br: BusinessRequirement) -> list[dict]:
    rows = db.scalars(select(BrApplication).where(BrApplication.br_id == br.br_id, BrApplication.is_active))
    return sorted((shown(r) for r in rows), key=lambda d: d["application_code"])


def brs_of_application(db: Session, app: Application) -> list[dict]:
    """The system page: every live requirement that names this system, with its verdict and reason."""
    rows = db.execute(select(BrApplication, BusinessRequirement, BfcNode)
                      .join(BusinessRequirement, BusinessRequirement.br_id == BrApplication.br_id)
                      .join(BfcNode, BfcNode.bfc_node_id == BusinessRequirement.bfc_node_id)
                      .where(BrApplication.application_id == app.application_id, BrApplication.is_active)
                      .order_by(BusinessRequirement.br_number)).all()
    return [{**shown(r), "br_number": br.br_number, "hier_code": n.hier_code, "node_name": n.node_name}
            for r, br, n in rows]


def unused_line(db: Session, br_ids, application_id: int) -> str | None:
    """Which warning line an FR on this system would be on if it served exactly these requirements: None when one of
    them uses the system, or there are none (nothing to disagree with). Same rule as `fr_lines`."""
    if not br_ids:
        return None
    fits = set(db.scalars(select(BrApplication.fit_behaviour).where(
        BrApplication.br_id.in_(br_ids), BrApplication.application_id == application_id, BrApplication.is_active)))
    if fits - {NOT_USED}:
        return None
    return UNUSED_LINE if fits else OUTSIDE_LINE


# ---- FRs whose system their requirements do not use (a warning, never changed automatically) -----------------------
def fr_lines(db: Session, project_id: int | None, fr_ids=None) -> dict[str, list[dict]]:
    """Live FRs with a system and at least one live requirement, where none of those requirements uses the system: at
    least one marks it NOT_USED, or none lists it at all. An FR is on one line only."""
    out = {UNUSED_LINE: [], OUTSIDE_LINE: []}
    if fr_ids is not None and not fr_ids:
        return out
    sql = """
        SELECT fr.fr_id, fr.fr_number, a.application_code, coalesce(bool_or(ba.br_application_id IS NOT NULL), FALSE) AS ruled_out
        FROM   function_requirement fr
        JOIN   application a               ON a.application_id = fr.application_id
        JOIN   br_function_requirement l   ON l.fr_id = fr.fr_id AND l.is_active
        JOIN   business_requirement br     ON br.br_id = l.br_id AND br.is_active
        LEFT JOIN br_application ba        ON ba.br_id = l.br_id AND ba.application_id = fr.application_id AND ba.is_active
        WHERE  fr.is_active"""
    params: dict = {}
    if project_id is not None:
        sql, params["p"] = sql + " AND fr.project_id = :p", project_id
    if fr_ids is not None:
        sql, params["ids"] = sql + " AND fr.fr_id = ANY(:ids)", list(fr_ids)
    sql += """
        GROUP  BY fr.fr_id, fr.fr_number, a.application_code
        HAVING NOT coalesce(bool_or(ba.fit_behaviour <> 'NOT_USED'), FALSE)
        ORDER  BY fr.fr_number"""
    for r in db.execute(text(sql), params):
        out[UNUSED_LINE if r.ruled_out else OUTSIDE_LINE].append(
            {"fr_id": r.fr_id, "fr_number": r.fr_number, "application_code": r.application_code})
    return out


def fr_warnings(db: Session, fr_ids) -> list[dict]:
    """The same two lines as response warnings: `{"code", "frs"}`, computed after the action's flush."""
    return [{"code": code, "frs": [r["fr_number"] for r in rows]}
            for code, rows in fr_lines(db, None, sorted(set(fr_ids))).items() if rows]


def as_is_system_in_use(db: Session, project_id: int | None) -> list[dict]:
    """consistency_check line, must be empty: a system marked as-is only that a requirement judged fit or gap, or that a
    function requirement names."""
    sql = """
        SELECT br.br_number AS number, a.application_code
        FROM   br_application ba
        JOIN   business_requirement br ON br.br_id = ba.br_id
        JOIN   application a ON a.application_id = ba.application_id
        JOIN   code_master lc ON lc.code_id = a.lifecycle_code_id AND lc.code = 'AS_IS'
        WHERE  ba.is_active AND ba.fit_behaviour IN ('FIT', 'GAP') {p1}
        UNION ALL
        SELECT fr.fr_number, a.application_code
        FROM   function_requirement fr
        JOIN   application a ON a.application_id = fr.application_id
        JOIN   code_master lc ON lc.code_id = a.lifecycle_code_id AND lc.code = 'AS_IS'
        WHERE  fr.is_active {p2}
        ORDER  BY 2, 1"""
    scoped = project_id is not None
    sql = sql.format(p1="AND ba.project_id = :p" if scoped else "", p2="AND fr.project_id = :p" if scoped else "")
    return [dict(r) for r in db.execute(text(sql), {"p": project_id} if scoped else {}).mappings()]
