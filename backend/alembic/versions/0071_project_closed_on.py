"""project.closed_on and the status behaviour on the project row (slice16_schema §12.3, §12.8; AR-8, AR-10, AR-12;
spec §20; build assumption A-16-8).

Adds `status_category` (generated 'PROJECT_STATUS'), `status_behaviour` (backfilled from the status row) and replaces
the single-column fk_project_status with the composite (status_code_id, status_category, status_behaviour) →
code_master (code_id, category, behaviour_code), as fk_issue_status (0063) — a status can only be one the database
knows as open or closed. Adds `closed_on` (the day the status became closed, ICT; set and cleared by the project
service only) and its index, with:
  - ck_project_closed_on: closed exactly when closed_on is set (AR-8);
  - ck_project_retired_closed (A-16-8, AR-10): a retired project is a closed one — VB has no project-retire action
    today, so the rule lives in the data and whatever retires a project later must close it first.
Backfill (AR-12, Q-92): every project already closed gets closed_on = the migration day (ICT), and every retired,
never-closed project is moved to CLOSED with the same date (AR-10), so nothing comes due on day one.

Downgrade: refuses while a project_purge table exists (0072 first) or any project carries a closing date — a real
two-year clock would be lost. (The schema allowed backfilled dates to go; the database cannot tell them apart from
dates a person set, so this refuses both.)

Revision ID: 0071
Revises: 0070
"""
from alembic import op
import sqlalchemy as sa

from vb_ops import category_column

revision = "0071"
down_revision = "0070"
branch_labels = None
depends_on = None

TODAY_ICT = "(now() AT TIME ZONE 'Asia/Bangkok')::date"


def upgrade() -> None:
    op.add_column("project", category_column("status_category", "PROJECT_STATUS"))
    op.add_column("project", sa.Column("status_behaviour", sa.String(20)))
    op.add_column("project", sa.Column("closed_on", sa.Date))
    op.execute("""UPDATE project p SET status_behaviour = c.behaviour_code
                    FROM code_master c WHERE c.code_id = p.status_code_id""")
    # AR-10 / AR-12: a retired project that was never closed is closed now; every closed project's clock starts today.
    op.execute(f"""UPDATE project SET status_code_id = (SELECT code_id FROM code_master WHERE category = 'PROJECT_STATUS'
                                                         AND project_id IS NULL AND code = 'CLOSED'),
                                      status_behaviour = 'CLOSED'
                    WHERE NOT is_active AND status_behaviour <> 'CLOSED'""")
    op.execute(f"UPDATE project SET closed_on = {TODAY_ICT} WHERE status_behaviour = 'CLOSED'")
    op.alter_column("project", "status_behaviour", nullable=False)
    op.drop_constraint("fk_project_status", "project", type_="foreignkey")
    op.create_foreign_key("fk_project_status", "project", "code_master",
                          ["status_code_id", "status_category", "status_behaviour"],
                          ["code_id", "category", "behaviour_code"], onupdate="NO ACTION")
    op.create_check_constraint("ck_project_closed_on", "project",
                               "(status_behaviour = 'CLOSED') = (closed_on IS NOT NULL)")
    op.create_check_constraint("ck_project_retired_closed", "project", "is_active OR status_behaviour = 'CLOSED'")
    op.execute("CREATE INDEX ix_project_closed_on ON project (closed_on) WHERE closed_on IS NOT NULL")


def downgrade() -> None:
    op.execute("DO $$ BEGIN IF to_regclass('public.project_purge') IS NOT NULL THEN "
               "RAISE EXCEPTION 'project_purge exists: downgrade 0072 first'; END IF; "
               "IF EXISTS (SELECT 1 FROM project WHERE closed_on IS NOT NULL) THEN "
               "RAISE EXCEPTION 'projects carry a closing date: a two-year clock would be lost, downgrade refused'; "
               "END IF; END $$")
    op.execute("DROP INDEX IF EXISTS ix_project_closed_on")
    op.drop_constraint("ck_project_retired_closed", "project", type_="check")
    op.drop_constraint("ck_project_closed_on", "project", type_="check")
    op.drop_constraint("fk_project_status", "project", type_="foreignkey")
    op.create_foreign_key("fk_project_status", "project", "code_master", ["status_code_id"], ["code_id"])
    op.drop_column("project", "closed_on")
    op.drop_column("project", "status_behaviour")
    op.drop_column("project", "status_category")
