"""A rate never changes what it prices (VB-005 B13, SB-5; design §5.3 EFFORT_RATE, §6.6).

The rate card's key (project × FR type × size) could be re-pointed with no new version and no reason, so a price could
move with nothing to show for it. The app has one legitimate reason to touch the key: a project's own wording of a code
re-points the project's rows to the project's row of the SAME code, and back (services/code_lists.repoint, R1). So:

  1. fn_effort_rate_key_guard: project_id never changes; a type or size may move only to a code_master row of the same
     category and code that is the company's or this project's own.
  2. vb_app's UPDATE becomes column-level (as 0019's): the columns the app writes, nothing else.

0031's change guard (new version and a reason for a change of days) is unchanged.

Revision ID: 0091
Revises: 0090
"""
from alembic import op

revision = "0091"
down_revision = "0090"
branch_labels = None
depends_on = None

APP_COLUMNS = ("standard_days", "change_rationale", "fr_type_code_id", "complexity_code_id", "row_version", "updated_by",
               "is_active", "deleted_at", "deleted_by")


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION public.fn_effort_rate_key_guard() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog, public, pg_temp AS $$
        BEGIN
            IF NEW.project_id IS DISTINCT FROM OLD.project_id THEN
                RAISE EXCEPTION 'a rate never moves to another project' USING ERRCODE = 'check_violation';
            END IF;
            IF EXISTS (
                SELECT 1 FROM (VALUES (OLD.fr_type_code_id, NEW.fr_type_code_id),
                                      (OLD.complexity_code_id, NEW.complexity_code_id)) AS k(was, becomes)
                 WHERE k.was IS DISTINCT FROM k.becomes
                   AND NOT EXISTS (SELECT 1 FROM public.code_master o JOIN public.code_master n
                                       ON n.category = o.category AND n.code = o.code
                                    WHERE o.code_id = k.was AND n.code_id = k.becomes
                                      AND (n.project_id IS NULL OR n.project_id = NEW.project_id))) THEN
                RAISE EXCEPTION 'a rate keeps its FR type and size: only another wording of the same code may replace it'
                    USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END $$""")
    op.execute("CREATE TRIGGER trg_effort_rate_key_guard BEFORE UPDATE ON effort_rate "
               "FOR EACH ROW EXECUTE FUNCTION public.fn_effort_rate_key_guard()")
    op.execute("REVOKE UPDATE ON effort_rate FROM vb_app")
    op.execute(f"GRANT UPDATE ({', '.join(APP_COLUMNS)}) ON effort_rate TO vb_app")


def downgrade() -> None:
    op.execute(f"REVOKE UPDATE ({', '.join(APP_COLUMNS)}) ON effort_rate FROM vb_app")
    op.execute("GRANT UPDATE ON effort_rate TO vb_app")
    op.execute("DROP TRIGGER trg_effort_rate_key_guard ON effort_rate")
    op.execute("DROP FUNCTION public.fn_effort_rate_key_guard()")
