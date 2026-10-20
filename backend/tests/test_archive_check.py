"""Slice 16 step 11 — the weekly archive check and the restore drill (spec §1a; §19 U1, U2, U5; criteria 20, 26, 155).

Grade 2: a check that misses a lost file or key leaves the only copy of a signed baseline unverified until someone
needs it. Proven: every run leaves its line, even with nothing to report; a changed stored file is marked failed and a
replacement owed; a held project file whose key is gone is reported; due and reopened projects are named; the drill
recomputes a file's hashes in SQL alone and catches a changed row."""
import os

from sqlalchemy import create_engine

from scripts import archive_drill, weekly_archive_check
from services import archive, archive_check
from tests.conftest import OWNER_URL
from tests.test_archive import INSTANCE, arch  # noqa: F401 — arch is a fixture
from tests.test_baseline import bid, freeze, scope
from tests.test_purge_requests import admins  # noqa: F401 — admins is a fixture
from tests.test_purge_run import archived, q, run  # noqa: F401 — archived is a fixture
from tests.test_scope_api import API, ed  # noqa: F401 — ed is a fixture


def test_every_run_leaves_its_line_even_with_nothing_to_report(db, arch):
    store, keys = arch
    assert archive_check.status(db)["weekly_check_stale"] is True          # never ran
    r = archive_check.run(db, store, keys)
    assert r["needs_attention"] is False and r["due"] == [] and r["held_project_files"] == 0
    st = archive_check.status(db)
    assert st["weekly_check_stale"] is False and st["weekly_check_needs_attention"] is False
    assert q("SELECT count(*) FROM audit_event WHERE event_type = 'ARCHIVE_WEEKLY_CHECK'")[0][0] == 1


def test_a_changed_stored_file_is_marked_failed_and_a_replacement_owed(client, ed, db, arch):
    store, keys = arch
    scope(client, ed)
    b = bid(freeze(client, ed))
    name = q("SELECT object_name FROM baseline_archive WHERE baseline_id = :b", b=b)[0][0]
    path = store._path(name)
    os.chmod(path, 0o600)
    path.write_bytes(path.read_bytes() + b" ")
    r = archive_check.run(db, store, keys)
    assert r["needs_attention"] and r["baseline_files_failed"] == [{"baseline_id": b, "part": "SCOPE", "file_seq": 1,
                                                                     "error": "size"}]
    rows = q("SELECT file_seq, written_at IS NOT NULL, check_failed_at IS NOT NULL FROM baseline_archive "
             "WHERE baseline_id = :b ORDER BY file_seq", b=b)
    assert rows == [(1, True, True), (2, False, False)]
    inst = type("I", (), {"instance_id": INSTANCE, "prior_instance_ids": []})()
    assert archive.write_pending(db, store, keys, inst, baseline_id=b)["written"] == 1    # the writer owes .r2
    assert store.exists(name.replace(".json.enc", ".r2.json.enc"))
    assert archive_check.run(db, store, keys)["baseline_files_failed"] == []            # the failed one is not re-checked


def test_a_held_project_file_whose_key_is_gone_is_reported(archived, db):
    """Criterion 26 (U1)."""
    s = archived
    run(s)
    assert archive_check.run(db, s["store"], s["keys"])["project_files_failed"] == []
    s["keys"].destroy(s["keys"].key_name(s["p"]))
    r = archive_check.run(db, s["store"], s["keys"])
    assert r["held_project_files"] == 1 and r["project_files_failed"][0]["error"] == "key"
    assert r["needs_attention"]


def test_due_and_reopened_projects_are_named(client, world, ed, db, arch, monkeypatch):
    """Criterion 20 and U2: the due list names the project; reopening it takes it off and names it as reopened."""
    store, keys = arch
    pid = ed["p"]

    def status(code):
        rv = client.get(f"{API}/projects/{pid}", headers=world["admin"]).json()["row_version"]
        r = client.patch(f"{API}/projects/{pid}", headers=world["admin"], json={"status_code": code, "row_version": rv})
        assert r.status_code == 200, r.text
    status("CLOSED")
    archive_check.run(db, store, keys)
    from tests.test_baseline import owner_exec
    owner_exec(f"UPDATE project SET closed_on = CURRENT_DATE - interval '3 years' WHERE project_id = {pid}")
    db.expire_all()
    r = archive_check.run(db, store, keys)
    assert [d["project_id"] for d in r["due"]] == [pid] and r["reopened"] == []
    status("ACTIVE")
    db.expire_all()
    r = archive_check.run(db, store, keys)
    assert r["due"] == [] and r["reopened"] == [pid]
    assert archive_check.run(db, store, keys)["reopened"] == []                       # once, then not again


def test_the_drill_recomputes_a_file_in_sql_alone_and_catches_a_changed_row(client, ed, arch, capsys, archived):
    s = archived
    run(s)
    name = q("SELECT archive_object_name FROM project_purge WHERE project_purge_id = :i",
             i=s["pp"]["project_purge_id"])[0][0]
    assert archive_drill.main(["--file", name, "--side-url", OWNER_URL]) == 0
    assert "python ok; sql ok" in capsys.readouterr().out
    from services import project_archive
    plain = project_archive.open_file(s["store"].get(name), s["keys"])[1]
    scope_ = archive_drill._scope_files(plain)[0]
    t = next(t for t in scope_["tables"] if t["rows"])
    t["rows"][0]["columns"][t["hashed_columns"][0]] = "changed"
    eng = create_engine(OWNER_URL)
    try:
        with eng.begin() as side:
            assert archive_drill.sql_check(side, scope_) == f"{t['table']} source_id {t['rows'][0]['source_id']}"
    finally:
        eng.dispose()
    assert q("SELECT detail->>'ok' FROM audit_event WHERE event_type = 'ARCHIVE_DRILL'") == [("true",)]


def test_the_weekly_script_prints_its_report_and_exits_by_whether_a_person_is_needed(client, ed, arch, capsys):
    assert weekly_archive_check.main([]) == 0
    assert "due for archiving: 0" in capsys.readouterr().out
    scope(client, ed)
    b = bid(freeze(client, ed))
    store, _ = arch
    path = store._path(q("SELECT object_name FROM baseline_archive WHERE baseline_id = :b", b=b)[0][0])
    os.chmod(path, 0o600)
    path.unlink()
    assert weekly_archive_check.main([]) == 1
    assert "'error': 'missing'" in capsys.readouterr().out
