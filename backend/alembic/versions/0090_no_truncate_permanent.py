"""Permanent records cannot be bulk-emptied (VB-005 B8, SB-5; design §6.6).

"Kept forever, no DELETE" did not cover TRUNCATE: the owner's `TRUNCATE app_user CASCADE` emptied the removal requests,
their keys, the admin grants, the settings log and the audit trail. A statement-level BEFORE TRUNCATE trigger now
refuses it on each of them; CASCADE fires the trigger of every table it reaches, so the parent's TRUNCATE is refused too.

It stops an accident, not an owner who drops the trigger first. Test databases are exempt (0089's
fn_is_test_database): the test harness empties them.

Revision ID: 0090
Revises: 0089
"""
from alembic import op

revision = "0090"
down_revision = "0089"
branch_labels = None
depends_on = None

PERMANENT = ("project_purge", "project_purge_key", "platform_admin_grant", "vb_instance_setting_log", "audit_event")


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION public.fn_reject_truncate() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog, public, pg_temp AS $$
        BEGIN
            IF NOT public.fn_is_test_database() THEN
                RAISE EXCEPTION '% is a permanent record and cannot be emptied', TG_TABLE_NAME
                    USING ERRCODE = 'check_violation';
            END IF;
            RETURN NULL;
        END $$""")
    for table in PERMANENT:
        op.execute(f"CREATE TRIGGER trg_{table}_no_truncate BEFORE TRUNCATE ON {table} "
                   f"FOR EACH STATEMENT EXECUTE FUNCTION public.fn_reject_truncate()")


def downgrade() -> None:
    for table in PERMANENT:
        op.execute(f"DROP TRIGGER trg_{table}_no_truncate ON {table}")
    op.execute("DROP FUNCTION public.fn_reject_truncate()")
