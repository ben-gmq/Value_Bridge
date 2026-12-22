"""Two more tables cannot be bulk-emptied (SB-11, on 0090's pattern; design §6.6).

- vb_instance: its row refuses DELETE and a shared installation stays shared (0069, 0079), but an owner's TRUNCATE and a
  fresh INSERT got round both, so a SHARED database could come back as LOCAL_SINGLE_OWNER with one approver.
- baseline_archive: emptied, the weekly check finds no archive file to check and reports nothing wrong.

fn_reject_truncate() is 0090's, unchanged: it stops an accident, not an owner who drops the trigger, and test databases
are exempt. An approved removal deletes baseline_archive rows one by one and is not touched.

Revision ID: 0093
Revises: 0092
"""
from alembic import op

revision = "0093"
down_revision = "0092"
branch_labels = None
depends_on = None

TABLES = ("vb_instance", "baseline_archive")


def upgrade() -> None:
    for table in TABLES:
        op.execute(f"CREATE TRIGGER trg_{table}_no_truncate BEFORE TRUNCATE ON {table} "
                   f"FOR EACH STATEMENT EXECUTE FUNCTION public.fn_reject_truncate()")


def downgrade() -> None:
    for table in TABLES:
        op.execute(f"DROP TRIGGER trg_{table}_no_truncate ON {table}")
