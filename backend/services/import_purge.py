from datetime import datetime

from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Session
from sqlalchemy.types import BigInteger

from services import audit, code_master

RETENTION_DAYS = 90
PURGED_FILE_NAME = "(purged)"

# A row is due 90 days after its batch's upload, except a row holding before-values, which is due
# 90 days after the commit (4a-R6). Before-values are written only at commit, and the database
# guarantees committed_at for a COMMITTED batch (CHECK ck_ib_committed_pair, 0019), so the
# comparison is never NULL (sara round 2 L-1: checked, no guard needed).
ROW_DUE = "NOT (r.payload ? 'before' AND b.committed_at >= :cutoff)"
DUE = f"""
    b.rows_purged_at IS NULL
    AND b.uploaded_at < :cutoff
    AND EXISTS (SELECT 1 FROM import_row r WHERE r.import_batch_id = b.import_batch_id AND {ROW_DUE})
"""


def cutoff_of(db: Session, now: datetime | None = None) -> datetime:
    return db.execute(text(f"SELECT coalesce(CAST(:now AS timestamptz), now()) - interval '{RETENTION_DAYS} days'"),
                      {"now": now}).scalar_one()


def purge_import_rows(db: Session) -> dict:
    """Purge every due batch this session can lock; commit once. Returns the run's summary.
    The clock is the database's only: no caller can pass a time that would purge young rows."""
    now = db.execute(text("SELECT now()")).scalar_one()
    cutoff = cutoff_of(db, now)
    status = {r.code: r.code_id for r in code_master.resolve(db, None, "IMPORT_STATUS")}

    ids = list(db.execute(text(f"SELECT b.import_batch_id FROM import_batch b WHERE {DUE} "
                               "ORDER BY b.import_batch_id FOR UPDATE OF b SKIP LOCKED"),
                          {"cutoff": cutoff}).scalars())
    if ids:
        # sara H-1: a batch committed while the locking statement ran is re-checked by Postgres on
        # its newest row, but DUE's EXISTS (… ROW_DUE) subquery still reads the statement's old
        # snapshot. The DELETE below re-applies ROW_DUE in a fresh statement, which is the guard;
        # this re-test keeps `batches` honest. A batch that drops out stays locked, harmlessly.
        ids = list(db.execute(text(f"SELECT b.import_batch_id FROM import_batch b "
                                   f"WHERE b.import_batch_id = ANY(:ids) AND {DUE} ORDER BY 1")
                              .bindparams(bindparam("ids", ids, type_=ARRAY(BigInteger))),
                              {"cutoff": cutoff}).scalars())
    rows, finished, rejected = 0, [], []
    if ids:
        arr = bindparam("ids", ids, type_=ARRAY(BigInteger))
        rows = db.execute(text(f"DELETE FROM import_row r USING import_batch b "
                               f"WHERE r.import_batch_id = b.import_batch_id AND b.import_batch_id = ANY(:ids) "
                               f"AND {ROW_DUE}").bindparams(arr), {"cutoff": cutoff}).rowcount
        finished = list(db.execute(text(
            "SELECT b.import_batch_id FROM import_batch b WHERE b.import_batch_id = ANY(:ids) "
            "AND NOT EXISTS (SELECT 1 FROM import_row r WHERE r.import_batch_id = b.import_batch_id) "
            "ORDER BY 1").bindparams(arr)).scalars())
    if finished:
        done = bindparam("done", finished, type_=ARRAY(BigInteger))
        rejected = list(db.execute(text(
            "SELECT import_batch_id FROM import_batch WHERE import_batch_id = ANY(:done) "
            "AND status_code_id IN (:validating, :validated) ORDER BY import_batch_id").bindparams(done),
            {"validating": status["VALIDATING"], "validated": status["VALIDATED"]}).scalars())
        db.execute(text(
            "UPDATE import_batch SET rows_purged_at = :now, file_name = :purged, "
            "status_code_id = CASE WHEN status_code_id IN (:validating, :validated) "
            "THEN :rejected ELSE status_code_id END, row_version = row_version + 1 "
            "WHERE import_batch_id = ANY(:done)").bindparams(done),
            {"now": now, "purged": PURGED_FILE_NAME, "validating": status["VALIDATING"],
             "validated": status["VALIDATED"], "rejected": status["REJECTED"]})
    summary = {"batches": ids, "purged": finished, "rows": rows, "rejected": rejected,
               "cutoff": cutoff.isoformat()}
    audit.record(db, "IMPORT_ROWS_PURGED", target_table="import_batch", detail=summary)
    db.commit()
    return summary


def overdue(db: Session, project_id: int | None = None, now: datetime | None = None) -> list[dict]:
    found = db.execute(text(
        "SELECT b.import_batch_id, b.project_id, b.uploaded_at, b.committed_at, "
        f"(SELECT count(*) FROM import_row r WHERE r.import_batch_id = b.import_batch_id AND {ROW_DUE}) AS rows "
        f"FROM import_batch b WHERE {DUE} "
        "AND (CAST(:p AS bigint) IS NULL OR b.project_id = :p) "
        "ORDER BY b.uploaded_at, b.import_batch_id"),
        {"cutoff": cutoff_of(db, now), "p": project_id}).mappings()
    return [dict(r) for r in found]
