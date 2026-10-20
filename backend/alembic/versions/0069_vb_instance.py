"""vb_instance — this database's identity, the prefix of every archive file and key name (slice16_schema §3.4,
§12.7; spec §17 R8, §18 S3, S6, S9).

One row (`one_row` is the key and must be true). Stamped by the owner-run `scripts/stamp_instance.py`; empty until
then. fn_vb_instance_guard: DELETE refused; UPDATE only by the owner role, only to re-stamp — a new instance_id with
the old one appended to prior_instance_ids and stamped_at moved to now() — so a restored copy keeps the trail of every
id it was written under, and an id used before is refused (sara L5). vb_app may only read it.

Downgrade: refuses while the table is stamped (the restore identity would be lost).

Revision ID: 0069
Revises: 0068
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0069"
down_revision = "0068"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "vb_instance",
        sa.Column("one_row", sa.Boolean, primary_key=True, server_default=sa.text("true")),
        sa.Column("instance_id", sa.String(40), nullable=False),
        sa.Column("stamped_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("prior_instance_ids", postgresql.ARRAY(sa.Text), nullable=False, server_default=sa.text("'{}'")),
        sa.CheckConstraint("one_row", name="ck_vb_instance_one_row"),
        sa.CheckConstraint("instance_id ~ '^[a-z0-9][a-z0-9-]{2,39}$'", name="ck_vb_instance_id"),
    )
    op.execute("""
        CREATE FUNCTION fn_vb_instance_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'DELETE on vb_instance is not allowed' USING ERRCODE = 'restrict_violation';
          END IF;
          IF session_user <> 'vb_owner' THEN
            RAISE EXCEPTION 'only the owner re-stamps the instance' USING ERRCODE = 'insufficient_privilege';
          END IF;
          IF NEW.instance_id = OLD.instance_id OR NEW.instance_id = ANY(OLD.prior_instance_ids)
             OR NEW.prior_instance_ids IS DISTINCT FROM OLD.prior_instance_ids || OLD.instance_id::text THEN
            RAISE EXCEPTION 'a re-stamp sets a new instance id and appends the old one to prior_instance_ids'
              USING ERRCODE = 'restrict_violation';
          END IF;
          NEW.stamped_at := now();
          RETURN NEW;
        END $$;
    """)
    op.execute("CREATE TRIGGER trg_vb_instance_guard BEFORE UPDATE OR DELETE ON vb_instance "
               "FOR EACH ROW EXECUTE FUNCTION fn_vb_instance_guard()")
    op.execute("REVOKE INSERT, UPDATE ON vb_instance FROM vb_app")


def downgrade() -> None:
    op.execute("DO $$ BEGIN IF EXISTS (SELECT 1 FROM vb_instance) THEN "
               "RAISE EXCEPTION 'the instance is stamped: downgrade refused'; END IF; END $$")
    op.execute("DROP TRIGGER IF EXISTS trg_vb_instance_guard ON vb_instance")
    op.drop_table("vb_instance")
    op.execute("DROP FUNCTION IF EXISTS fn_vb_instance_guard()")
