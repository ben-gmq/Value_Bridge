"""The audit log under a purge (slice16_schema §5, §12.8; spec §18 S8; Q-69 (b), AR-3) — final slice 16 migration.

`trg_audit_event_immutable` is re-pointed to fn_reject_modification_audit_purgeable: UPDATE always refused; DELETE
only inside the purge of the row's own project (fn_purge_allows, migration 0074) and never a row of one of the seven
kept purge event types, named one by one rather than matched by pattern. The FK audit_event → project is kept: a
purge record mistakenly carrying the project id survives the delete and then blocks the project's own DELETE, so the
purge rolls back instead of leaving a dangling id. Purge events are written with project_id NULL (services/purge.py).

A CHECK refuses a kept event written with a project id (design-auditor D2).

Downgrade: re-points the trigger to fn_reject_modification — always safe (it only tightens).

Revision ID: 0075
Revises: 0074
"""
from alembic import op

revision = "0075"
down_revision = "0074"
branch_labels = None
depends_on = None

KEPT = ("PURGE_REQUESTED", "PURGE_APPROVED", "PURGE_CANCELLED", "PURGE_ARCHIVE_WRITTEN", "PROJECT_PURGED",
        "PURGE_KEYS_DESTROYED", "PURGE_ARCHIVE_DELETED")


def upgrade() -> None:
    kept = ", ".join(f"'{k}'" for k in KEPT)
    op.execute(f"""
        CREATE FUNCTION fn_reject_modification_audit_purgeable() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
        BEGIN
          IF TG_OP = 'DELETE' AND OLD.event_type NOT IN ({kept})
             AND public.fn_purge_allows(OLD.project_id) THEN
            RETURN OLD;
          END IF;
          RAISE EXCEPTION '% on % is not allowed: the row is immutable', TG_OP, TG_TABLE_NAME
            USING ERRCODE = 'restrict_violation';
        END $$
    """)
    op.execute("DROP TRIGGER trg_audit_event_immutable ON audit_event")
    op.execute("CREATE TRIGGER trg_audit_event_immutable BEFORE UPDATE OR DELETE ON audit_event "
               "FOR EACH ROW EXECUTE FUNCTION fn_reject_modification_audit_purgeable()")
    # design-auditor D2: a kept purge event never names the project, or it would block the project's DELETE forever
    # (it is never deleted, never updated) — refused when written, not discovered at purge time.
    op.create_check_constraint("ck_audit_kept_no_project", "audit_event",
                               f"event_type NOT IN ({kept}) OR project_id IS NULL")


def downgrade() -> None:
    op.execute("ALTER TABLE audit_event DROP CONSTRAINT IF EXISTS ck_audit_kept_no_project")
    op.execute("DROP TRIGGER trg_audit_event_immutable ON audit_event")
    op.execute("CREATE TRIGGER trg_audit_event_immutable BEFORE UPDATE OR DELETE ON audit_event "
               "FOR EACH ROW EXECUTE FUNCTION fn_reject_modification()")
    op.execute("DROP FUNCTION fn_reject_modification_audit_purgeable()")
