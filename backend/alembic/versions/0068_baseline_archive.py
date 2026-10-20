"""baseline_archive — the archive file owed or written for one part of one frozen baseline (slice16_schema §3.1,
§12.3; spec §7, §17 R9/R14, §18 S5; AR-2, Q-67, Q-68, Q-79).

One row per (baseline, part, file_seq): SCOPE at the freeze, SIGNOFF at the client approval, and a replacement
(file_seq + 1) when the weekly check fails a written file. No soft delete (Q-68): a row goes only with its baseline,
in a purge. State is derived from the dates (Q-67).

fn_baseline_archive_guard: the key and created_* never change; a written row accepts one change only — the weekly
check's check_failed_at / last_check_error, NULL → value, once (S5); DELETE is refused outright here, and migration
0074 narrows that to "only inside an approved purge of this project" (fn_purge_allows). An INSERT is owed (nothing
written yet); SIGNOFF only once the header's approval is recorded; file_seq > 1 only after the previous file of the
part was written and failed its check. vb_app: SELECT, INSERT, and column UPDATE only on the writer's columns.

Backfill: one owed SCOPE row per existing baseline (created_by = frozen_by_user_id) and one owed SIGNOFF row per
approved baseline (created_by = approved_by_user_id); the backlog command writes their files (Q-77).

Downgrade: refuses while any file is recorded as written (its record would be lost).

Revision ID: 0068
Revises: 0067
"""
from alembic import op
import sqlalchemy as sa

from vb_ops import drop_updated_at_trigger, updated_at_trigger

revision = "0068"
down_revision = "0067"
branch_labels = None
depends_on = None

APP_UPDATABLE = ("object_name", "file_sha256", "byte_size", "key_ref", "written_at", "attempt_count",
                 "last_attempt_at", "last_error", "check_failed_at", "last_check_error", "updated_by", "row_version")
NEVER_CHANGE = ("baseline_id", "archive_part", "file_seq", "project_id", "format_version", "created_at", "created_by")
WRITTEN_FROZEN = ("object_name", "file_sha256", "byte_size", "key_ref", "written_at", "attempt_count",
                  "last_attempt_at", "last_error")


def upgrade() -> None:
    op.create_table(
        "baseline_archive",
        sa.Column("baseline_id", sa.BigInteger, nullable=False),
        sa.Column("archive_part", sa.String(10), nullable=False),
        sa.Column("file_seq", sa.SmallInteger, nullable=False, server_default="1"),
        sa.Column("project_id", sa.BigInteger, nullable=False),
        sa.Column("format_version", sa.SmallInteger, nullable=False),
        sa.Column("object_name", sa.String(400)),
        sa.Column("file_sha256", sa.CHAR(64)),
        sa.Column("byte_size", sa.BigInteger),
        sa.Column("key_ref", sa.String(400)),
        sa.Column("written_at", sa.DateTime(timezone=True)),
        sa.Column("attempt_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("last_attempt_at", sa.DateTime(timezone=True)),
        sa.Column("last_error", sa.String(2000)),
        sa.Column("check_failed_at", sa.DateTime(timezone=True)),
        sa.Column("last_check_error", sa.String(2000)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("created_by", sa.BigInteger, sa.ForeignKey("app_user.app_user_id"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_by", sa.BigInteger, sa.ForeignKey("app_user.app_user_id")),
        sa.Column("row_version", sa.Integer, nullable=False, server_default="1"),
        sa.PrimaryKeyConstraint("baseline_id", "archive_part", "file_seq", name="pk_baseline_archive"),
        sa.ForeignKeyConstraint(["baseline_id", "project_id"], ["baseline.baseline_id", "baseline.project_id"],
                                name="fk_ba_baseline"),
        sa.UniqueConstraint("object_name", name="uq_ba_object_name"),
        sa.CheckConstraint("archive_part IN ('SCOPE', 'SIGNOFF')", name="ck_ba_part"),
        sa.CheckConstraint("file_seq >= 1", name="ck_ba_file_seq"),
        sa.CheckConstraint("format_version >= 1", name="ck_ba_format"),
        sa.CheckConstraint("file_sha256 ~ '^[0-9a-f]{64}$'", name="ck_ba_sha256"),
        sa.CheckConstraint("byte_size > 0", name="ck_ba_size"),
        sa.CheckConstraint("attempt_count >= 0", name="ck_ba_attempts"),
        sa.CheckConstraint("num_nonnulls(object_name, file_sha256, byte_size, key_ref, written_at) IN (0, 5)",
                           name="ck_ba_written_set"),
        sa.CheckConstraint("num_nonnulls(check_failed_at, last_check_error) IN (0, 2)", name="ck_ba_check_pair"),
        sa.CheckConstraint("check_failed_at IS NULL OR written_at IS NOT NULL", name="ck_ba_check_written"),
    )
    op.execute("CREATE UNIQUE INDEX uq_ba_owed ON baseline_archive (baseline_id, archive_part) WHERE written_at IS NULL")
    op.execute("CREATE INDEX ix_ba_owed ON baseline_archive (created_at) WHERE written_at IS NULL")
    op.create_index("ix_ba_project", "baseline_archive", ["project_id"])
    updated_at_trigger("baseline_archive")

    never = " OR ".join(f"NEW.{c} IS DISTINCT FROM OLD.{c}" for c in NEVER_CHANGE)
    written = " OR ".join(f"NEW.{c} IS DISTINCT FROM OLD.{c}" for c in WRITTEN_FROZEN)
    op.execute(f"""
        CREATE FUNCTION fn_baseline_archive_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'DELETE on baseline_archive is not allowed: an archive record goes only with its baseline'
              USING ERRCODE = 'restrict_violation';
          END IF;
          IF TG_OP = 'INSERT' THEN
            IF NEW.written_at IS NOT NULL OR NEW.check_failed_at IS NOT NULL OR NEW.attempt_count <> 0 THEN
              RAISE EXCEPTION 'an archive row is inserted as owed' USING ERRCODE = 'restrict_violation';
            END IF;
            IF NEW.archive_part = 'SIGNOFF' AND NOT EXISTS (
                 SELECT 1 FROM baseline b WHERE b.baseline_id = NEW.baseline_id
                    AND b.client_approver_name IS NOT NULL) THEN
              RAISE EXCEPTION 'a sign-off file is owed only once the client approval is recorded'
                USING ERRCODE = 'restrict_violation';
            END IF;
            IF NEW.file_seq > 1 AND NOT EXISTS (
                 SELECT 1 FROM baseline_archive a WHERE a.baseline_id = NEW.baseline_id
                    AND a.archive_part = NEW.archive_part AND a.file_seq = NEW.file_seq - 1
                    AND a.written_at IS NOT NULL AND a.check_failed_at IS NOT NULL) THEN
              RAISE EXCEPTION 'a replacement file follows only a written file that failed its check'
                USING ERRCODE = 'restrict_violation';
            END IF;
            RETURN NEW;
          END IF;
          IF {never} THEN
            RAISE EXCEPTION 'an archive row''s key never changes' USING ERRCODE = 'restrict_violation';
          END IF;
          IF OLD.written_at IS NOT NULL THEN
            IF {written} THEN
              RAISE EXCEPTION 'a written archive record cannot change' USING ERRCODE = 'restrict_violation';
            END IF;
            IF OLD.check_failed_at IS NOT NULL AND (NEW.check_failed_at IS DISTINCT FROM OLD.check_failed_at
                 OR NEW.last_check_error IS DISTINCT FROM OLD.last_check_error) THEN
              RAISE EXCEPTION 'a failed check is recorded once' USING ERRCODE = 'restrict_violation';
            END IF;
          END IF;
          RETURN NEW;
        END $$;
    """)
    op.execute("CREATE TRIGGER trg_baseline_archive_guard BEFORE INSERT OR UPDATE OR DELETE ON baseline_archive "
               "FOR EACH ROW EXECUTE FUNCTION fn_baseline_archive_guard()")
    op.execute("REVOKE UPDATE ON baseline_archive FROM vb_app")
    op.execute(f"GRANT UPDATE ({', '.join(APP_UPDATABLE)}) ON baseline_archive TO vb_app")

    op.execute("""
        INSERT INTO baseline_archive (baseline_id, archive_part, file_seq, project_id, format_version, created_by)
        SELECT baseline_id, 'SCOPE', 1, project_id, 1, frozen_by_user_id FROM baseline ORDER BY baseline_id
    """)
    op.execute("""
        INSERT INTO baseline_archive (baseline_id, archive_part, file_seq, project_id, format_version, created_by)
        SELECT baseline_id, 'SIGNOFF', 1, project_id, 1, approved_by_user_id FROM baseline
         WHERE client_approver_name IS NOT NULL ORDER BY baseline_id
    """)


def downgrade() -> None:
    op.execute("DO $$ BEGIN IF EXISTS (SELECT 1 FROM baseline_archive WHERE written_at IS NOT NULL) THEN "
               "RAISE EXCEPTION 'archive files are recorded as written: downgrade refused'; END IF; END $$")
    op.execute("DROP TRIGGER IF EXISTS trg_baseline_archive_guard ON baseline_archive")
    drop_updated_at_trigger("baseline_archive")
    op.drop_table("baseline_archive")
    op.execute("DROP FUNCTION IF EXISTS fn_baseline_archive_guard()")
