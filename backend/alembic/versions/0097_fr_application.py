"""A function requirement names its system directly (UF-3).

1. function_requirement.application_id (nullable: none yet) with a same-project FK, a live guard (application_live is TRUE
   on a live row, so the database refuses a live FR on a retired system) and its index.
2. ck_fr_interface_no_application: an interface-behaviour FR has no system of its own; it has a source and a target.
3. baseline_function_requirement.application_id, in the same revision (law 2), nullable without a default: no frozen row
   is written. solution_id stays on both tables: earlier specs hash it, and a later list extends the earlier one.
With 0095 and 0096 this completes hash spec 8 (S11-6). No existing FR gets a system here: scripts do that, per project.

Downgrade: refuses while a baseline frozen at hash spec 8 exists, or while any FR, live or retired, names a system.

Revision ID: 0097
Revises: 0096
"""
from alembic import op
import sqlalchemy as sa

from vb_ops import live_guard

revision = "0097"
down_revision = "0096"
branch_labels = None
depends_on = None

T = "function_requirement"


def upgrade() -> None:
    op.add_column(T, sa.Column("application_id", sa.BigInteger))
    op.add_column(T, live_guard("application_live", True))
    op.create_foreign_key("fk_fr_application", T, "application", ["application_id", "project_id"],
                          ["application_id", "project_id"])
    op.create_foreign_key("fk_fr_application_live", T, "application", ["application_id", "project_id", "application_live"],
                          ["application_id", "project_id", "is_active"], onupdate="NO ACTION")
    op.create_check_constraint("ck_fr_interface_no_application", T,
                               "application_id IS NULL OR fr_type_behaviour <> 'INTERFACE'")
    op.create_index("ix_fr_application", T, ["application_id", "project_id"])
    op.add_column(f"baseline_{T}", sa.Column("application_id", sa.BigInteger(), nullable=True))


def downgrade() -> None:
    op.execute("DO $$ BEGIN IF EXISTS (SELECT 1 FROM baseline WHERE hash_spec_version >= 8) THEN "
               "RAISE EXCEPTION 'baselines frozen at hash spec 8 exist: downgrade refused'; END IF; END $$")
    op.execute(f"DO $$ BEGIN IF EXISTS (SELECT 1 FROM {T} WHERE application_id IS NOT NULL) THEN "
               f"RAISE EXCEPTION 'function requirements name a system: downgrade refused'; END IF; END $$")
    op.drop_column(f"baseline_{T}", "application_id")
    op.drop_index("ix_fr_application", T)
    op.drop_constraint("ck_fr_interface_no_application", T, type_="check")
    op.drop_constraint("fk_fr_application_live", T, type_="foreignkey")
    op.drop_constraint("fk_fr_application", T, type_="foreignkey")
    op.drop_column(T, "application_live")
    op.drop_column(T, "application_id")
