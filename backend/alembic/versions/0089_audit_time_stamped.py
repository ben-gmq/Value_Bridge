"""The database writes the time on every audit record (VB-005 B7, SB-5; design §6.6).

`audit_event.occurred_at` had only a default, so a caller could send another time — a password reset dated 31 days ago
would pass the 30-day hold on admin rights (PW-4), and any trail could be back-dated. A BEFORE INSERT trigger now sets it
to now(), the column's own default, whatever was sent: a row's time never moves relative to created_at / deleted_at
written in the same transaction.

Test databases are exempt through fn_is_test_database(), new here: a whole name `vb_[x_]test_db[_gwN]` and nothing
else. It is narrower than 0076's fn_backdating_allowed(), which also answers true for `uat` and `demo` databases — a
UAT database may hold real client data, and the seeds need no older audit time.

A full restore creates triggers after the data, so times survive it; a data-only restore must disable this trigger
(docs/DEPLOY.md).

Revision ID: 0089
Revises: 0088
"""
from alembic import op

revision = "0089"
down_revision = "0088"
branch_labels = None
depends_on = None

PATH = "pg_catalog, public, pg_temp"


def upgrade() -> None:
    op.execute(f"""
        CREATE FUNCTION public.fn_is_test_database() RETURNS boolean
        LANGUAGE sql STABLE SET search_path = {PATH} AS $$
          SELECT current_database() ~ '^vb_([a-z0-9]+_)?test_db(_gw[0-9]+)?$' $$""")
    op.execute(f"""
        CREATE FUNCTION public.fn_audit_event_stamp() RETURNS trigger
        LANGUAGE plpgsql SET search_path = {PATH} AS $$
        BEGIN
            IF NOT public.fn_is_test_database() THEN
                NEW.occurred_at := now();
            END IF;
            RETURN NEW;
        END $$""")
    op.execute("CREATE TRIGGER trg_audit_event_stamp BEFORE INSERT ON audit_event "
               "FOR EACH ROW EXECUTE FUNCTION public.fn_audit_event_stamp()")


def downgrade() -> None:
    op.execute("DROP TRIGGER trg_audit_event_stamp ON audit_event")
    op.execute("DROP FUNCTION public.fn_audit_event_stamp()")
    op.execute("DROP FUNCTION public.fn_is_test_database()")
