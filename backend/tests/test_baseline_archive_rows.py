"""Slice 16 step 1 — the archive outbox (migration 0068; slice16_schema §3.1, §12.3; spec criteria 1, 4 in part).

Proven: a freeze leaves one owed SCOPE row in the same transaction and a client approval one owed SIGNOFF row; the
guard keeps the key fixed, inserts only owed rows, owes a sign-off only after the approval, lets a written row change
only by the weekly check's one-time failure record, and refuses every DELETE (0074 narrows that to a purge); vb_app
holds column UPDATE on the writer's columns only and no DELETE; the migration backfills existing baselines and refuses
to downgrade once a file is recorded."""
import pytest
from alembic import command
from sqlalchemy import create_engine, text

from tests.test_foundation import APP_URL
from tests.test_baseline import approve, bid, freeze, owner_exec, scope
from tests.test_migration_0053 import _cfg, owner, q  # noqa: F401 — owner is a fixture
from tests.test_scope_api import ed  # noqa: F401 — ed is a fixture

APP_UPDATABLE = {"object_name", "file_sha256", "byte_size", "key_ref", "written_at", "attempt_count",
                 "last_attempt_at", "last_error", "check_failed_at", "last_check_error", "updated_by", "row_version"}
WRITE = ("UPDATE baseline_archive SET object_name = 'i/1/' || baseline_id || '.json.enc', file_sha256 = repeat('a', 64), "
         "byte_size = 10, key_ref = 'k@1', written_at = now() WHERE baseline_id = :b AND archive_part = 'SCOPE'")


def rows(db, b):
    return db.execute(text("SELECT archive_part, file_seq, format_version, written_at, project_id FROM baseline_archive "
                           "WHERE baseline_id = :b ORDER BY archive_part"), {"b": b}).all()


def test_a_freeze_owes_a_scope_file_and_an_approval_a_signoff_file(client, ed, db):
    scope(client, ed)
    b = bid(freeze(client, ed))
    assert [(r.archive_part, r.file_seq, r.format_version, r.written_at, r.project_id) for r in rows(db, b)] == \
        [("SCOPE", 1, 1, None, ed["p"])]
    approve(client, ed, b)
    db.expire_all()
    assert [r.archive_part for r in rows(db, b)] == ["SCOPE", "SIGNOFF"]


def test_the_guard_keeps_the_key_and_refuses_what_is_not_owed(client, ed):
    scope(client, ed)
    b = bid(freeze(client, ed))
    with pytest.raises(Exception, match="key never changes"):
        owner_exec("UPDATE baseline_archive SET format_version = 2 WHERE baseline_id = :b", b=b)
    with pytest.raises(Exception, match="only once the client approval is recorded"):
        owner_exec("INSERT INTO baseline_archive (baseline_id, archive_part, project_id, format_version, created_by) "
                   "SELECT baseline_id, 'SIGNOFF', project_id, 1, frozen_by_user_id FROM baseline WHERE baseline_id = :b",
                   b=b)
    with pytest.raises(Exception, match="replacement file follows only"):
        owner_exec("INSERT INTO baseline_archive (baseline_id, archive_part, file_seq, project_id, format_version, "
                   "created_by) SELECT baseline_id, 'SCOPE', 2, project_id, 1, frozen_by_user_id FROM baseline "
                   "WHERE baseline_id = :b", b=b)
    with pytest.raises(Exception, match="DELETE on baseline_archive is not allowed"):
        owner_exec("DELETE FROM baseline_archive WHERE baseline_id = :b", b=b)


def test_a_written_row_changes_only_by_one_recorded_check_failure(client, ed):
    scope(client, ed)
    b = bid(freeze(client, ed))
    owner_exec(WRITE, b=b)
    with pytest.raises(Exception, match="written archive record cannot change"):
        owner_exec("UPDATE baseline_archive SET key_ref = 'k@2' WHERE baseline_id = :b", b=b)
    owner_exec("UPDATE baseline_archive SET check_failed_at = now(), last_check_error = 'MissingFile: object missing' "
               "WHERE baseline_id = :b", b=b)
    with pytest.raises(Exception, match="failed check is recorded once"):
        owner_exec("UPDATE baseline_archive SET last_check_error = 'other' WHERE baseline_id = :b", b=b)
    owner_exec("INSERT INTO baseline_archive (baseline_id, archive_part, file_seq, project_id, format_version, "
               "created_by) SELECT baseline_id, 'SCOPE', 2, project_id, 1, frozen_by_user_id FROM baseline "
               "WHERE baseline_id = :b", b=b)                               # S5: the replacement file is owed


def test_the_app_role_updates_only_the_writers_columns_and_never_deletes(client, ed, owner):
    scope(client, ed)
    b = bid(freeze(client, ed))
    cols = {r[0] for r in q(owner, "SELECT column_name FROM information_schema.column_privileges WHERE grantee = "
                                   "'vb_app' AND table_name = 'baseline_archive' AND privilege_type = 'UPDATE'")}
    assert cols == APP_UPDATABLE
    privs = {r[0] for r in q(owner, "SELECT privilege_type FROM information_schema.role_table_grants WHERE grantee = "
                                    "'vb_app' AND table_name = 'baseline_archive'")}
    assert "DELETE" not in privs and "UPDATE" not in privs and "TRUNCATE" not in privs
    eng = create_engine(APP_URL)
    try:
        with pytest.raises(Exception, match="permission denied"):
            with eng.begin() as c:
                c.execute(text("DELETE FROM baseline_archive WHERE baseline_id = :b"), {"b": b})
        with pytest.raises(Exception, match="permission denied"):
            with eng.begin() as c:
                c.execute(text("UPDATE baseline_archive SET project_id = project_id WHERE baseline_id = :b"), {"b": b})
    finally:
        eng.dispose()


def test_the_migration_backfills_existing_baselines_and_refuses_once_a_file_is_written(client, ed, owner):
    scope(client, ed)
    b = bid(freeze(client, ed))
    approve(client, ed, b)
    command.downgrade(_cfg(), "0067")
    command.upgrade(_cfg(), "head")
    assert sorted(r[0] for r in q(owner, f"SELECT archive_part FROM baseline_archive WHERE baseline_id = {b}")) == \
        ["SCOPE", "SIGNOFF"]
    owner_exec(WRITE, b=b)
    with pytest.raises(Exception, match="recorded as written"):
        command.downgrade(_cfg(), "0067")
