"""project_purge — a request to take one project out of VB, or to delete its archive (slice16_schema §3.2, §12.5;
spec §7, §15a, §17 R2/R3, §18 S7, §19 U6; AR-1, AR-5, AR-9, Q-67, Q-72, Q-85, Q15).

Kinds (a CHECK list — the script branches on them): ARCHIVE (write the project file, then remove the project; keys
kept), DELETE (remove under a contract; keys destroyed) and DELETE_ARCHIVE (destroy an archived project's keys, then
delete its files). No FK to `project`: the record outlives it. One open request per project of any kind; a project
leaves VB once per database timeline; an archive is deleted once; a DELETE_ARCHIVE names an ARCHIVE of the same
project (composite FK through a generated helper, as project.program_is_active).

fn_project_purge_guard (every role): DELETE refused; INSERT stamps requested_at, starts empty, needs at least two live
platform admins (AR-5), and for ARCHIVE / DELETE a live project row; a DELETE_ARCHIVE copies client and code from its
executed ARCHIVE. UPDATE: the request's facts never change; approval once, while open, by a different live platform
admin (approved_at forced to now()); cancel only while not executed; the project-file columns and the re-purge link
only by the owner role; execution only by the owner role, approved, 24 h after approval (or a re-purge), both parties
still live platform admins, at least two of them, and the project row gone (ARCHIVE: its file recorded first;
DELETE_ARCHIVE: every key of its ARCHIVE destroyed); after execution only the DELETE_ARCHIVE file-deletion record may be
added; a cancelled request never changes. vb_app: SELECT, INSERT, and column UPDATE on the approval and cancel pairs
only — the running app can never mark a request executed.

Downgrade: refuses while any row exists.

Revision ID: 0072
Revises: 0071
"""
from alembic import op
import sqlalchemy as sa

from vb_ops import drop_updated_at_trigger, updated_at_trigger

revision = "0072"
down_revision = "0071"
branch_labels = None
depends_on = None

APP_UPDATABLE = ("approved_at", "approved_by_user_id", "cancelled_at", "cancelled_by_user_id", "updated_by",
                 "row_version")
FACTS = ("project_id", "client_id", "project_code", "purge_kind", "archive_purge_id", "reason", "requested_at",
         "requested_by_user_id")
EMPTY_AT_INSERT = ("approved_at", "approved_by_user_id", "cancelled_at", "cancelled_by_user_id", "executed_at",
                   "executed_by_user_id", "backups_age_out_on", "archive_object_name", "archive_sha256",
                   "archive_byte_size", "archive_key_ref", "repurge_of_purge_id", "files_deleted_at",
                   "files_deleted_count")
ARCHIVE_COLS = ("archive_object_name", "archive_sha256", "archive_byte_size", "archive_key_ref")
ALL_COLS = (*FACTS, *EMPTY_AT_INSERT)


def _changed(cols) -> str:
    return " OR ".join(f"NEW.{c} IS DISTINCT FROM OLD.{c}" for c in cols)


def upgrade() -> None:
    op.create_table(
        "project_purge",
        sa.Column("project_purge_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("project_id", sa.BigInteger, nullable=False),
        sa.Column("client_id", sa.BigInteger, sa.ForeignKey("client.client_id"), nullable=False),
        sa.Column("project_code", sa.String(30), nullable=False),
        sa.Column("purge_kind", sa.String(15), nullable=False),
        sa.Column("archive_purge_id", sa.BigInteger),
        sa.Column("archive_purge_kind", sa.String(15),
                  sa.Computed("CASE WHEN archive_purge_id IS NOT NULL THEN 'ARCHIVE' END", persisted=True)),
        sa.Column("repurge_of_purge_id", sa.BigInteger),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("requested_by_user_id", sa.BigInteger, sa.ForeignKey("app_user.app_user_id"), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True)),
        sa.Column("approved_by_user_id", sa.BigInteger, sa.ForeignKey("app_user.app_user_id")),
        sa.Column("cancelled_at", sa.DateTime(timezone=True)),
        sa.Column("cancelled_by_user_id", sa.BigInteger, sa.ForeignKey("app_user.app_user_id")),
        sa.Column("executed_at", sa.DateTime(timezone=True)),
        sa.Column("executed_by_user_id", sa.BigInteger, sa.ForeignKey("app_user.app_user_id")),
        sa.Column("backups_age_out_on", sa.Date),
        sa.Column("archive_object_name", sa.String(400)),
        sa.Column("archive_sha256", sa.CHAR(64)),
        sa.Column("archive_byte_size", sa.BigInteger),
        sa.Column("archive_key_ref", sa.String(400)),
        sa.Column("files_deleted_at", sa.DateTime(timezone=True)),
        sa.Column("files_deleted_count", sa.Integer),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_by", sa.BigInteger, sa.ForeignKey("app_user.app_user_id")),
        sa.Column("row_version", sa.Integer, nullable=False, server_default="1"),
        sa.UniqueConstraint("archive_object_name", name="uq_pp_archive_object_name"),
        sa.UniqueConstraint("project_purge_id", "project_id", "purge_kind", name="uq_pp_id_project_kind"),
        sa.ForeignKeyConstraint(["archive_purge_id", "project_id", "archive_purge_kind"],
                                ["project_purge.project_purge_id", "project_purge.project_id",
                                 "project_purge.purge_kind"], name="fk_pp_archive"),
        sa.CheckConstraint("purge_kind IN ('ARCHIVE', 'DELETE', 'DELETE_ARCHIVE')", name="ck_pp_kind"),
        sa.CheckConstraint("btrim(reason) <> ''", name="ck_pp_reason"),
        sa.CheckConstraint("num_nonnulls(approved_at, approved_by_user_id) IN (0, 2)", name="ck_pp_approved"),
        sa.CheckConstraint("approved_by_user_id <> requested_by_user_id", name="ck_pp_four_eyes"),
        sa.CheckConstraint("num_nonnulls(cancelled_at, cancelled_by_user_id) IN (0, 2)", name="ck_pp_cancelled"),
        sa.CheckConstraint("num_nonnulls(executed_at, executed_by_user_id) IN (0, 2)", name="ck_pp_executed"),
        sa.CheckConstraint("num_nonnulls(cancelled_at, executed_at) <= 1", name="ck_pp_one_end"),
        sa.CheckConstraint("executed_at IS NULL OR approved_at IS NOT NULL", name="ck_pp_exec_approved"),
        sa.CheckConstraint("(executed_at IS NOT NULL AND purge_kind <> 'DELETE_ARCHIVE') = "
                           "(backups_age_out_on IS NOT NULL)", name="ck_pp_backups"),
        sa.CheckConstraint("(purge_kind = 'DELETE_ARCHIVE') = (archive_purge_id IS NOT NULL)", name="ck_pp_archive_ref"),
        sa.CheckConstraint("purge_kind <> 'DELETE_ARCHIVE' OR repurge_of_purge_id IS NULL", name="ck_pp_repurge_kind"),
        sa.CheckConstraint("num_nonnulls(archive_object_name, archive_sha256, archive_byte_size, archive_key_ref) "
                           "IN (0, 4)", name="ck_pp_archive_set"),
        sa.CheckConstraint("purge_kind = 'ARCHIVE' OR archive_object_name IS NULL", name="ck_pp_archive_kind"),
        sa.CheckConstraint("purge_kind <> 'ARCHIVE' OR executed_at IS NULL OR archive_object_name IS NOT NULL",
                           name="ck_pp_archive_exec"),
        sa.CheckConstraint("archive_sha256 ~ '^[0-9a-f]{64}$'", name="ck_pp_archive_sha256"),
        sa.CheckConstraint("archive_byte_size > 0", name="ck_pp_archive_size"),
        sa.CheckConstraint("files_deleted_count >= 0", name="ck_pp_files_count"),
        sa.CheckConstraint("num_nonnulls(files_deleted_at, files_deleted_count) IN (0, 2) AND (files_deleted_at IS NULL "
                           "OR (purge_kind = 'DELETE_ARCHIVE' AND executed_at IS NOT NULL))", name="ck_pp_files_deleted"),
    )
    op.execute("CREATE UNIQUE INDEX uq_pp_open ON project_purge (project_id) "
               "WHERE executed_at IS NULL AND cancelled_at IS NULL")
    op.execute("CREATE UNIQUE INDEX uq_pp_removed ON project_purge (project_id) "
               "WHERE executed_at IS NOT NULL AND purge_kind IN ('ARCHIVE', 'DELETE')")
    op.execute("CREATE UNIQUE INDEX uq_pp_archive_deleted ON project_purge (archive_purge_id) "
               "WHERE executed_at IS NOT NULL")
    updated_at_trigger("project_purge")

    admins = "(SELECT count(*) FROM app_user WHERE is_active AND is_platform_admin)"
    live_admin = "EXISTS (SELECT 1 FROM app_user WHERE app_user_id = {} AND is_active AND is_platform_admin)"
    empty = " OR ".join(f"NEW.{c} IS NOT NULL" for c in EMPTY_AT_INSERT)
    op.execute(f"""
        CREATE FUNCTION fn_project_purge_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE a project_purge%ROWTYPE;
        BEGIN
          IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'DELETE on project_purge is not allowed: a purge record is kept forever'
              USING ERRCODE = 'restrict_violation';
          END IF;
          IF TG_OP = 'INSERT' THEN
            NEW.requested_at := now();
            IF {empty} THEN
              RAISE EXCEPTION 'a purge request starts open: nothing approved, cancelled, executed or recorded'
                USING ERRCODE = 'restrict_violation';
            END IF;
            IF {admins} < 2 THEN
              RAISE EXCEPTION 'at least two live platform admins must exist before any purge request (AR-5)'
                USING ERRCODE = 'restrict_violation';
            END IF;
            IF NEW.purge_kind IN ('ARCHIVE', 'DELETE') THEN
              IF NOT EXISTS (SELECT 1 FROM project WHERE project_id = NEW.project_id) THEN
                RAISE EXCEPTION 'no such project' USING ERRCODE = 'restrict_violation';
              END IF;
            ELSE
              SELECT * INTO a FROM project_purge WHERE project_purge_id = NEW.archive_purge_id;
              IF NOT FOUND OR a.executed_at IS NULL OR a.purge_kind <> 'ARCHIVE' THEN
                RAISE EXCEPTION 'an archive is deleted only after its ARCHIVE was executed'
                  USING ERRCODE = 'restrict_violation';
              END IF;
              NEW.client_id := a.client_id;
              NEW.project_code := a.project_code;
            END IF;
            RETURN NEW;
          END IF;

          IF {_changed(FACTS)} THEN
            RAISE EXCEPTION 'a purge request''s facts never change' USING ERRCODE = 'restrict_violation';
          END IF;
          IF OLD.cancelled_at IS NOT NULL THEN
            IF {_changed(EMPTY_AT_INSERT)} THEN
              RAISE EXCEPTION 'a cancelled purge request never changes' USING ERRCODE = 'restrict_violation';
            END IF;
            RETURN NEW;
          END IF;
          IF OLD.executed_at IS NOT NULL THEN
            IF {_changed(tuple(c for c in EMPTY_AT_INSERT if c not in ("files_deleted_at", "files_deleted_count")))}
               OR (OLD.files_deleted_at IS NOT NULL AND ({_changed(("files_deleted_at", "files_deleted_count"))}))
               OR (NEW.files_deleted_at IS DISTINCT FROM OLD.files_deleted_at AND session_user <> 'vb_owner') THEN
              RAISE EXCEPTION 'an executed purge request is closed' USING ERRCODE = 'restrict_violation';
            END IF;
            RETURN NEW;
          END IF;
          IF NEW.files_deleted_at IS NOT NULL OR NEW.files_deleted_count IS NOT NULL THEN
            RAISE EXCEPTION 'files are recorded deleted only after execution' USING ERRCODE = 'restrict_violation';
          END IF;

          IF NEW.approved_by_user_id IS DISTINCT FROM OLD.approved_by_user_id
             OR NEW.approved_at IS DISTINCT FROM OLD.approved_at THEN
            IF OLD.approved_by_user_id IS NOT NULL OR NEW.approved_by_user_id IS NULL THEN
              RAISE EXCEPTION 'a purge request is approved once' USING ERRCODE = 'restrict_violation';
            END IF;
            IF NEW.approved_by_user_id = OLD.requested_by_user_id
               OR NOT {live_admin.format("NEW.approved_by_user_id")}
               OR NOT {live_admin.format("OLD.requested_by_user_id")} OR {admins} < 2 THEN
              RAISE EXCEPTION 'a different live platform admin approves, and two must exist (four eyes)'
                USING ERRCODE = 'restrict_violation';
            END IF;
            NEW.approved_at := now();
          END IF;

          IF {_changed(ARCHIVE_COLS)} THEN
            IF session_user <> 'vb_owner' OR OLD.archive_object_name IS NOT NULL OR OLD.purge_kind <> 'ARCHIVE'
               OR OLD.approved_at IS NULL THEN
              RAISE EXCEPTION 'the project file is recorded once, by the purge script, on an approved ARCHIVE'
                USING ERRCODE = 'restrict_violation';
            END IF;
          END IF;
          IF NEW.repurge_of_purge_id IS DISTINCT FROM OLD.repurge_of_purge_id THEN
            IF session_user <> 'vb_owner' OR OLD.repurge_of_purge_id IS NOT NULL THEN
              RAISE EXCEPTION 'the re-purge link is set once, by the owner' USING ERRCODE = 'restrict_violation';
            END IF;
          END IF;

          IF NEW.executed_at IS DISTINCT FROM OLD.executed_at OR NEW.executed_by_user_id IS DISTINCT FROM OLD.executed_by_user_id
             OR NEW.backups_age_out_on IS DISTINCT FROM OLD.backups_age_out_on THEN
            IF session_user <> 'vb_owner' OR NEW.executed_at IS NULL THEN
              RAISE EXCEPTION 'only the owner-run purge script executes a request' USING ERRCODE = 'restrict_violation';
            END IF;
            IF NEW.cancelled_at IS NOT NULL OR OLD.approved_at IS NULL
               OR (OLD.approved_at > now() - interval '24 hours' AND NEW.repurge_of_purge_id IS NULL) THEN
              RAISE EXCEPTION 'a purge executes only 24 hours after its approval' USING ERRCODE = 'restrict_violation';
            END IF;
            IF NOT {live_admin.format("OLD.requested_by_user_id")} OR NOT {live_admin.format("OLD.approved_by_user_id")}
               OR {admins} < 2 THEN
              RAISE EXCEPTION 'both parties must still be live platform admins, and two must exist (S7, AR-5)'
                USING ERRCODE = 'restrict_violation';
            END IF;
            IF OLD.purge_kind IN ('ARCHIVE', 'DELETE') THEN
              IF EXISTS (SELECT 1 FROM project WHERE project_id = OLD.project_id) THEN
                RAISE EXCEPTION 'the project still exists: the purge did not finish' USING ERRCODE = 'restrict_violation';
              END IF;
              IF OLD.purge_kind = 'ARCHIVE' AND NEW.archive_object_name IS NULL THEN
                RAISE EXCEPTION 'an ARCHIVE executes only with its project file recorded'
                  USING ERRCODE = 'restrict_violation';
              END IF;
            ELSIF EXISTS (SELECT 1 FROM project_purge_key WHERE project_purge_id = OLD.archive_purge_id
                           AND destroyed_at IS NULL) THEN
              RAISE EXCEPTION 'a key of the archive is not yet destroyed' USING ERRCODE = 'restrict_violation';
            END IF;
          END IF;
          IF (OLD.cancelled_at IS NULL AND NEW.cancelled_at IS NOT NULL) AND NEW.executed_at IS NOT NULL THEN
            RAISE EXCEPTION 'an executed request cannot be cancelled' USING ERRCODE = 'restrict_violation';
          END IF;
          RETURN NEW;
        END $$;
    """)
    op.execute("CREATE TRIGGER trg_project_purge_guard BEFORE INSERT OR UPDATE OR DELETE ON project_purge "
               "FOR EACH ROW EXECUTE FUNCTION fn_project_purge_guard()")
    op.execute("REVOKE UPDATE ON project_purge FROM vb_app")
    op.execute(f"GRANT UPDATE ({', '.join(APP_UPDATABLE)}) ON project_purge TO vb_app")


def downgrade() -> None:
    op.execute("DO $$ BEGIN IF EXISTS (SELECT 1 FROM project_purge) THEN "
               "RAISE EXCEPTION 'purge records exist: downgrade refused'; END IF; END $$")
    op.execute("DROP TRIGGER IF EXISTS trg_project_purge_guard ON project_purge")
    drop_updated_at_trigger("project_purge")
    op.drop_table("project_purge")
    op.execute("DROP FUNCTION IF EXISTS fn_project_purge_guard()")
