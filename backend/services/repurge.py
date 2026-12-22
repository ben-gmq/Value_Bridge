"""Finish a restore: move the id counters past every id the archive store has seen, then remove again each project whose
removal the restore undid (slice16 spec §18 S3, Q-83, Q-85; schema §12.6). Owner connection only, from scripts/repurge.

The second removal is an ordinary DELETE request: a requester, an independent approver whose admin rights are 30 days
old, two live admins, all enforced by the database (0072, 0077, 0079). Two things differ. `repurge_of_purge_id`, which
only the owner can set and only before approval, waives the 24-hour wait (Q-85). And the two admins cannot sign in,
because the server will not start, so each types their own password here (Ben, 2026-12-05). Request, approval and
removal are one transaction: a refusal leaves the database as it was."""
import getpass
import json
import socket
from collections.abc import Callable
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from auth.security import verify_password
from services import passwords, purge_run, restore_guard
from services.purge_run import Plan, Refused
from services.restore_guard import Findings, Tombstone


def _event(c: Connection, kind: str, actor: int | None, purge_id: int | None, detail: dict) -> None:
    c.execute(text("INSERT INTO audit_event (event_type, app_user_id, target_table, target_id, detail) "
                   "VALUES (:k, :a, :t, :i, CAST(:d AS jsonb))"),
              {"k": kind, "a": actor, "t": "project_purge" if purge_id else None, "i": purge_id,
               "d": json.dumps({**detail, "os_user": getpass.getuser(), "host": socket.gethostname()}, sort_keys=True)})


def _owner(c: Connection) -> None:
    if c.scalar(text("SELECT session_user")) != "vb_owner":
        raise Refused("Run this as the owner role (MIGRATION_DATABASE_URL), never as the app.")
    c.execute(text("SET LOCAL search_path = pg_catalog, public"))


def look(eng: Engine, store, keys) -> Findings:
    """What the restore left to do. Changes nothing. Refuses on a host whose instance id is not this database's, or
    whose folders are not this database's store: an empty folder would read as "nothing to do"."""
    with eng.begin() as c:
        _owner(c)
        purge_run._instance(c)
        row = c.execute(text("SELECT instance_id, prior_instance_ids FROM vb_instance")).one()
        ids = [row.instance_id, *row.prior_instance_ids]
        why = restore_guard.not_there(c, store, keys, ids)
        if why:
            raise Refused(why + ".")
        return restore_guard.find(c, store, keys, ids)


def advance_counters(eng: Engine, store, keys, operator: str) -> list[restore_guard.Counter]:
    """S3. Only ever forwards; found again under the lock, so nothing taken since the look is reused."""
    behind = look(eng, store, keys).behind
    if not behind:
        return []
    with eng.begin() as c:
        _owner(c)
        moved = []
        for b in behind:
            c.execute(text(f"LOCK TABLE {b.table} IN SHARE ROW EXCLUSIVE MODE"))
            now = restore_guard.next_id(c, b.table)
            if now <= b.highest_used:
                c.execute(text("SELECT setval(CAST(:s AS regclass), :n, true)"),
                          {"s": restore_guard.sequence(c, b.table), "n": b.highest_used})
                moved.append(restore_guard.Counter(b.table, now, b.highest_used))
        if moved:
            _event(c, "RESTORE_COUNTERS_ADVANCED", None, None, {"operator": operator, "counters": {
                m.table: {"next_was": m.next_id, "next_is": m.highest_used + 1} for m in moved}})
    return moved


def pairs(eng: Engine) -> tuple[list[tuple[str, str]], list[tuple[str, str, datetime]]]:
    """Who can remove a project: every (requester, approver) the database accepts today, then every pair that only waits
    for the approver's 30 days, with the day it ends. The database's own functions decide (0076, 0079). Two admins of
    whom one made the other never pair, so an installation can have admins and still no pair (G3 sara H2)."""
    with eng.begin() as c:
        _owner(c)
        alone = c.scalar(text("SELECT public.fn_approvers_required()")) == 1
        rows = c.execute(text(
            "SELECT r.email AS requester, a.email AS approver, g.approved_at + interval '30 days' AS ready_on, "
            "       g.approved_at <= statement_timestamp() - interval '30 days' AS ready "
            "FROM app_user r CROSS JOIN app_user a CROSS JOIN LATERAL ("
            "  SELECT approved_at FROM platform_admin_grant WHERE target_user_id = a.app_user_id "
            "  AND approved_at IS NOT NULL ORDER BY approved_at DESC, platform_admin_grant_id DESC LIMIT 1) g "
            "WHERE r.is_active AND r.is_platform_admin AND a.is_active AND a.is_platform_admin "
            "AND (:alone OR public.fn_admin_grant_independent(a.app_user_id, r.app_user_id)) "
            "ORDER BY 1, 2"), {"alone": alone}).all()
    return ([(r.requester, r.approver) for r in rows if r.ready],
            [(r.requester, r.approver, r.ready_on) for r in rows if not r.ready])


def check_admin(eng: Engine, email: str, ask: Callable[[str], str], operator: str) -> int:
    """The person at the keyboard is this live platform admin: their own password, checked against their account. One
    somebody else set for them proves nothing (PW-4), so it is refused. A refusal is recorded."""
    with eng.begin() as c:
        _owner(c)
        row = c.execute(text("SELECT app_user_id, password_hash, is_active AND is_platform_admin AS live FROM app_user "
                             "WHERE lower(email) = lower(:e)"), {"e": email.strip()}).one_or_none()
        temporary = row is not None and passwords.is_temporary(Session(bind=c), row.app_user_id)
    if row is None or not row.live:
        raise Refused(f"{email} is not a live platform admin in the restored database.")
    if temporary:
        raise Refused(f"{email} still has a password someone else set: reset it with scripts.reset_admin_password, "
                      "with that admin at the keyboard.")
    if not verify_password(ask(f"Password of {email}: "), row.password_hash):
        with eng.begin() as c:
            _owner(c)
            _event(c, "REPURGE_PASSWORD_REFUSED", None, None, {"admin_user_id": row.app_user_id, "operator": operator})
        raise Refused(f"Wrong password for {email}. After a restore the password is the one in use at the restore point.")
    return row.app_user_id


def _guarded(c: Connection, sql: str, **kw):
    """A write the database guard decides; its refusal is fixed text, passed on."""
    try:
        return c.execute(text(sql), kw)
    except DBAPIError as exc:
        if getattr(exc.orig, "sqlstate", None) == "23001":
            raise Refused(f"The database refused: {exc.orig.diag.message_primary}.") from exc
        raise


def _open_and_approve(c: Connection, tomb: Tombstone, requester: int, approver: int, operator: str) -> int:
    if tomb.kind != "DELETE":
        raise Refused(f"Project {tomb.project_id} was removed as {tomb.kind}; only DELETE removals can be done again yet.")
    p = c.execute(text("SELECT client_id, project_code, created_at FROM project WHERE project_id = :p FOR UPDATE"),
                  {"p": tomb.project_id}).one_or_none()
    if p is None:
        raise Refused(f"Project {tomb.project_id} is already gone.")
    if p.created_at > tomb.executed_at:            # S3's accident: a new project given an old number — never removed
        raise Refused(f"Project {tomb.project_id} ({p.project_code}) was created after removal {tomb.purge_id}: it is a "
                      "new project that took an old number, not the removed one. Stop and call IS.")
    detail = {"purge_kind": "DELETE", "project_id": tomb.project_id, "project_code": p.project_code,
              "client_id": p.client_id, "operator": operator, "repurge_of_purge_id": tomb.purge_id}
    old = c.scalar(text("SELECT project_purge_id FROM project_purge WHERE project_id = :p AND executed_at IS NULL "
                        "AND cancelled_at IS NULL FOR UPDATE"), {"p": tomb.project_id})
    if old is not None:                            # restored to between its request and its execution: replaced
        _guarded(c, "UPDATE project_purge SET cancelled_at = now(), cancelled_by_user_id = :u, updated_by = :u, "
                    "row_version = row_version + 1 WHERE project_purge_id = :i", u=requester, i=old)
        _event(c, "PURGE_CANCELLED", requester, old, detail)
    reason = f"Restore undid removal {tomb.purge_id} of {tomb.executed_at:%Y-%m-%d}; removed again"
    new = _guarded(c, "INSERT INTO project_purge (purge_kind, project_id, client_id, project_code, reason, "
                      "requested_by_user_id) VALUES ('DELETE', :p, :client, :code, :r, :u) RETURNING project_purge_id",
                   p=tomb.project_id, client=p.client_id, code=p.project_code, r=reason, u=requester).scalar_one()
    _event(c, "PURGE_REQUESTED", requester, new, {**detail, "reason": reason})
    _guarded(c, "UPDATE project_purge SET repurge_of_purge_id = :o WHERE project_purge_id = :i", o=tomb.purge_id, i=new)
    _guarded(c, "UPDATE project_purge SET approved_at = now(), approved_by_user_id = :u, updated_by = :u, "
                "row_version = row_version + 1 WHERE project_purge_id = :i", u=approver, i=new)
    _event(c, "PURGE_APPROVED", approver, new, {**detail, "approved_alone": requester == approver})
    return new


def remove_again(eng: Engine, tomb: Tombstone, requester: int, approver: int, operator: str,
                 confirm: Callable[[Plan], str], store, keys,
                 on_removed: Callable[[Plan], None] | None = None) -> tuple[Plan, list[purge_run.KeyResult]]:
    """One project: requested, approved and removed in one transaction, run as the approver (the requester may not);
    then its keys, as any removal. The key is normally gone already, and is recorded so."""
    with eng.begin() as c:
        _owner(c)
        email = c.scalar(text("SELECT email FROM app_user WHERE app_user_id = :u"), {"u": approver})
        new = _open_and_approve(c, tomb, requester, approver, operator)
        plan = purge_run.execute(c, new, email, confirm)
    if on_removed:
        on_removed(plan)
    return plan, purge_run.destroy_keys(eng, new, email, store, keys)
