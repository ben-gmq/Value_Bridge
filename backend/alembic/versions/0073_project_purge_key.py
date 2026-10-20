"""project_purge_key — the project keys a removal recorded, and their destruction (slice16_schema §3.3, §12.6; spec
§17 R8, §18 S2, §19 U6; Q-71, AR-9).

Grain: one row per (removal, key name). An ARCHIVE or DELETE records, inside its purge transaction, the project's
computed key name plus every name its files used, with the versions seen. A DELETE destroys them after its commit; an
ARCHIVE keeps them until a later DELETE_ARCHIVE destroys them. `destroyed_by_purge_id` names the request that did it;
`proof_object_name` the stored file that then failed to decrypt (NULL with destroyed_at set: no file to prove on).

fn_project_purge_key_guard (every role): DELETE refused; INSERT only by the owner role, for a parent ARCHIVE or DELETE
that is approved and not yet executed or cancelled (migration 0074 narrows this to "inside that purge", via
fn_purge_allows); the destroyed columns go NULL → value once, by the owner, where the destroyer is the parent itself
(a DELETE, executed) or an open, approved DELETE_ARCHIVE at least 24 h old whose archive is the parent — an ARCHIVE can
never mark its own keys destroyed; nothing else ever changes. vb_app: SELECT only.

Downgrade: refuses while any row exists.

Revision ID: 0073
Revises: 0072
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from vb_ops import drop_updated_at_trigger, updated_at_trigger

revision = "0073"
down_revision = "0072"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "project_purge_key",
        sa.Column("project_purge_id", sa.BigInteger, sa.ForeignKey("project_purge.project_purge_id"), nullable=False),
        sa.Column("key_name", sa.String(200), nullable=False),
        sa.Column("key_refs", postgresql.ARRAY(sa.Text), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("destroyed_at", sa.DateTime(timezone=True)),
        sa.Column("was_present", sa.Boolean),
        sa.Column("destroyed_by_purge_id", sa.BigInteger, sa.ForeignKey("project_purge.project_purge_id")),
        sa.Column("proof_object_name", sa.String(400)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("row_version", sa.Integer, nullable=False, server_default="1"),
        sa.PrimaryKeyConstraint("project_purge_id", "key_name", name="pk_project_purge_key"),
        sa.CheckConstraint("num_nonnulls(destroyed_at, was_present, destroyed_by_purge_id) IN (0, 3)",
                           name="ck_ppk_destroyed"),
        sa.CheckConstraint("proof_object_name IS NULL OR destroyed_at IS NOT NULL", name="ck_ppk_proof"),
    )
    updated_at_trigger("project_purge_key")
    op.execute("""
        CREATE FUNCTION fn_project_purge_key_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE parent project_purge%ROWTYPE; destroyer project_purge%ROWTYPE;
        BEGIN
          IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'DELETE on project_purge_key is not allowed' USING ERRCODE = 'restrict_violation';
          END IF;
          IF session_user <> 'vb_owner' THEN
            RAISE EXCEPTION 'only the owner-run purge script records keys' USING ERRCODE = 'insufficient_privilege';
          END IF;
          SELECT * INTO parent FROM project_purge WHERE project_purge_id = NEW.project_purge_id;
          IF TG_OP = 'INSERT' THEN
            IF parent.purge_kind NOT IN ('ARCHIVE', 'DELETE') OR parent.approved_at IS NULL
               OR parent.executed_at IS NOT NULL OR parent.cancelled_at IS NOT NULL
               OR NEW.destroyed_at IS NOT NULL OR NEW.was_present IS NOT NULL OR NEW.destroyed_by_purge_id IS NOT NULL
               OR NEW.proof_object_name IS NOT NULL THEN
              RAISE EXCEPTION 'keys are recorded only inside an approved ARCHIVE or DELETE, not yet destroyed'
                USING ERRCODE = 'restrict_violation';
            END IF;
            RETURN NEW;
          END IF;
          IF NEW.project_purge_id IS DISTINCT FROM OLD.project_purge_id OR NEW.key_name IS DISTINCT FROM OLD.key_name
             OR NEW.key_refs IS DISTINCT FROM OLD.key_refs OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
            RAISE EXCEPTION 'a recorded key never changes' USING ERRCODE = 'restrict_violation';
          END IF;
          IF OLD.destroyed_at IS NOT NULL THEN
            IF NEW.destroyed_at IS DISTINCT FROM OLD.destroyed_at OR NEW.was_present IS DISTINCT FROM OLD.was_present
               OR NEW.destroyed_by_purge_id IS DISTINCT FROM OLD.destroyed_by_purge_id
               OR NEW.proof_object_name IS DISTINCT FROM OLD.proof_object_name THEN
              RAISE EXCEPTION 'a destroyed key is recorded once' USING ERRCODE = 'restrict_violation';
            END IF;
            RETURN NEW;
          END IF;
          IF NEW.destroyed_at IS NOT NULL THEN
            SELECT * INTO destroyer FROM project_purge WHERE project_purge_id = NEW.destroyed_by_purge_id;
            IF NOT (
                 (destroyer.project_purge_id = parent.project_purge_id AND parent.purge_kind = 'DELETE'
                  AND parent.executed_at IS NOT NULL)
              OR (destroyer.purge_kind = 'DELETE_ARCHIVE' AND destroyer.archive_purge_id = parent.project_purge_id
                  AND parent.purge_kind = 'ARCHIVE' AND destroyer.approved_at IS NOT NULL
                  AND destroyer.approved_at <= now() - interval '24 hours'
                  AND destroyer.executed_at IS NULL AND destroyer.cancelled_at IS NULL)) THEN
              RAISE EXCEPTION 'a key is destroyed by its own executed DELETE, or by an approved DELETE_ARCHIVE of its '
                'ARCHIVE after 24 hours' USING ERRCODE = 'restrict_violation';
            END IF;
          ELSIF NEW.proof_object_name IS NOT NULL THEN
            RAISE EXCEPTION 'a proof belongs to a destroyed key' USING ERRCODE = 'restrict_violation';
          END IF;
          RETURN NEW;
        END $$;
    """)
    op.execute("CREATE TRIGGER trg_project_purge_key_guard BEFORE INSERT OR UPDATE OR DELETE ON project_purge_key "
               "FOR EACH ROW EXECUTE FUNCTION fn_project_purge_key_guard()")
    op.execute("REVOKE INSERT, UPDATE ON project_purge_key FROM vb_app")


def downgrade() -> None:
    op.execute("DO $$ BEGIN IF EXISTS (SELECT 1 FROM project_purge_key) THEN "
               "RAISE EXCEPTION 'purge key records exist: downgrade refused'; END IF; END $$")
    op.execute("DROP TRIGGER IF EXISTS trg_project_purge_key_guard ON project_purge_key")
    drop_updated_at_trigger("project_purge_key")
    op.drop_table("project_purge_key")
    op.execute("DROP FUNCTION IF EXISTS fn_project_purge_key_guard()")
