"""G3 piece 2: after a restore to before a removal (slice16 spec §17 R4, §18 S3, Q-83, Q-85). Grade 1: a client whose data
was destroyed under contract is in the database again, so the server must not start, and the second removal must hold
every rule of the first except the 24-hour wait.

The restore is a real one in miniature: the project is removed with its keys, then conftest.restore_state puts every
row and id counter back as they were before the request, while the archive folders keep what they learned."""
import json
import logging
from types import SimpleNamespace

import pytest
from sqlalchemy import text

import scripts.repurge as script
from config import get_settings
from database import engine as app_engine
from services import archive_store, purge_run, repurge, restore_guard
from tests.admin_team import owner_user
from tests.conftest import OWNER_URL, PW, restore_state
from tests.test_project_purge_record import owner, promote, run  # noqa: F401 — owner is a fixture
from tests.test_purge_run import remove, request, rich, run_all, snapshot, vault, verifies  # noqa: F401 — fixtures
from tests.test_scope_api import ed  # noqa: F401 — ed is a fixture

A1, A2 = "admin@example.test", "a2.purge@example.test"


@pytest.fixture
def restored(rich, vault, owner):  # noqa: F811
    """Removed (request 1), keys destroyed, then the database restored to before the request."""
    pp = request(rich)
    remove(rich, vault, pp)
    restore_state("rich")
    assert run(owner, "SELECT count(*) FROM project WHERE project_id = :p", p=rich["p"])[0] == 1
    return {**rich, "first": pp}


def declare_shared(eng):
    with eng.begin() as c:
        c.execute(text("SELECT set_config('vb.operator', 'IS test', true)"))
        c.execute(text("UPDATE vb_instance SET installation_kind = 'SHARED'"))


def find(v):
    with app_engine.connect() as c:                                             # as the app's login, as the server does
        return restore_guard.find(c, v["store"], v["keys"], ["test-a"])


def go(monkeypatch, *argv, passwords=(PW, PW), typed="KAITO/CSR27") -> int:
    """scripts.repurge as an operator runs it; returns its exit code."""
    answers = iter(passwords)
    monkeypatch.setattr(script, "owner_url", lambda: OWNER_URL)
    monkeypatch.setattr(script.getpass, "getpass", lambda prompt="": next(answers))
    monkeypatch.setattr("builtins.input", lambda prompt="": typed)
    monkeypatch.setattr(script.sys, "argv", ["repurge", *argv])
    with pytest.raises(SystemExit) as e:
        script.main()
    return e.value.code


FULL = ("--operator", "IS test", "--requester-email", A1, "--approver-email", A2)


# ---- the guard -----------------------------------------------------------------------------------------------------

def test_a_database_that_was_never_restored_starts(rich, vault, owner, db):  # noqa: F811
    declare_shared(owner)
    restore_guard.check_startup(db, get_settings())
    remove(rich, vault, request(rich))                                          # and after an ordinary removal
    db.rollback()
    restore_guard.check_startup(db, get_settings())


def test_a_restore_to_before_a_removal_stops_the_server(restored, vault, db):  # noqa: F811
    with pytest.raises(restore_guard.RestoreNotFinished, match="scripts.repurge") as e:
        restore_guard.check_startup(db, get_settings())
    assert f"project {restored['p']} was removed (request {restored['first']}" in str(e.value)
    assert "CSR27" not in str(e.value) and "KAITO" not in str(e.value)          # ids only: no client name in a log


def test_a_restamped_copy_still_answers_for_the_names_of_its_first_life(restored, vault, db, owner):  # noqa: F811
    from scripts.stamp_instance import stamp
    stamp(OWNER_URL, "uat-1", restamp=True, operator="IS test")
    with pytest.raises(restore_guard.RestoreNotFinished, match="was removed"):
        restore_guard.check_startup(db, get_settings())


@pytest.mark.parametrize("case, table", [("project folder", "project"), ("key only", "project"),
                                         ("baseline file", "baseline")])
def test_an_id_the_store_has_seen_is_never_given_out_again(rich, vault, db, case, table):  # noqa: F811
    """S3: nothing was removed, but the restore put a counter back below a name already in the store."""
    if case == "project folder":
        vault["store"].put_once("test-a/900/901.json.enc", b"x")
    elif case == "key only":
        vault["keys"].current_ref("test-a", 900, create=True)
    else:
        vault["store"].put_once(f"test-a/{rich['p']}/900.signoff.r2.json.enc", b"x")
    assert table in {c.table for c in find(vault).behind}
    with pytest.raises(restore_guard.RestoreNotFinished, match=f"the next {table} would be"):
        restore_guard.check_startup(db, get_settings())


def test_an_unreadable_removal_record_stops_the_server_and_the_tool(rich, vault, db, monkeypatch):  # noqa: F811
    vault["store"].put_once("test-a/purged/900", b"not json")
    with pytest.raises(restore_guard.RestoreNotFinished, match="cannot be read"):
        restore_guard.check_startup(db, get_settings())
    assert "call IS" in go(monkeypatch, *FULL)


@pytest.mark.parametrize("case", ["not set", "missing folder", "wrong folder"])
def test_without_its_archive_store_a_shared_server_refuses_and_a_local_one_warns(
        rich, vault, db, owner, monkeypatch, caplog, tmp_path, case):  # noqa: F811
    s = get_settings()
    if case == "not set":
        monkeypatch.setattr(s, "vb_archive_dir", None)
    elif case == "missing folder":
        monkeypatch.setattr(s, "vb_archive_dir", str(tmp_path / "nowhere"))
    else:
        (tmp_path / "empty").mkdir()
        monkeypatch.setattr(s, "vb_archive_dir", str(tmp_path / "empty"))
    with caplog.at_level(logging.WARNING, logger="services.restore_guard"):
        restore_guard.check_startup(db, s)                                      # undeclared: local or dev
    assert "would not be noticed" in caplog.text
    db.rollback()
    declare_shared(owner)
    with pytest.raises(restore_guard.RestoreNotFinished, match="shared installation"):
        restore_guard.check_startup(db, s)


def test_archive_folders_inside_the_code_or_inside_each_other_are_refused(tmp_path):
    """B9: client archives must never reach a repository, nor the keys the files' backup."""
    def at(files, keys):
        return archive_store.from_settings(SimpleNamespace(vb_archive_dir=str(files), vb_archive_key_dir=str(keys)))
    out = tmp_path / "keys"
    for inside in ("files", "../archive", archive_store.__file__):              # relative paths start in backend/
        with pytest.raises(archive_store.Misplaced, match="VB_ARCHIVE_DIR is inside a code folder"):
            at(inside, out)
    (tmp_path / "repo" / ".git").mkdir(parents=True)
    with pytest.raises(archive_store.Misplaced, match="VB_ARCHIVE_KEY_DIR is inside a code folder"):
        at(tmp_path / "files", tmp_path / "repo" / "keys")                      # any other checkout too
    for files, keys in ((out, out), (tmp_path, out), (out / "files", out)):
        with pytest.raises(archive_store.Misplaced, match="two separate folders"):
            at(files, keys)
    assert at(tmp_path / "files", out) is not None


# ---- scripts.repurge -------------------------------------------------------------------------------------------------

def test_the_tool_removes_the_project_again_and_the_server_starts(restored, vault, db, owner, monkeypatch):  # noqa: F811
    before = snapshot(owner)
    assert go(monkeypatch, "--check") == 1
    assert snapshot(owner) == before                                            # --check changes nothing
    assert go(monkeypatch, *FULL) == 0
    pp = run(owner, "SELECT project_purge_id, repurge_of_purge_id, requested_by_user_id, approved_by_user_id, "
                    "executed_by_user_id, executed_at IS NOT NULL FROM project_purge")
    assert pp[0] > restored["first"]                                            # never the number a tombstone names
    assert tuple(pp)[1:] == (restored["first"], restored["a1"], restored["a2"], restored["a2"], True)
    for (t,) in run_all(owner, "SELECT table_name FROM information_schema.columns WHERE table_schema = 'public' "
                               "AND column_name = 'project_id'"):
        if t not in purge_run.KEEP:
            assert run(owner, f"SELECT count(*) FROM {t} WHERE project_id = :p", p=restored["p"])[0] == 0, t
    assert all(verifies(vault, f) is None for f in vault["theirs"])             # the other projects' files still read
    assert run(owner, "SELECT was_present FROM project_purge_key")[0] is False  # the key went the first time
    events = {e: d for e, d in run_all(owner, "SELECT event_type, detail FROM audit_event WHERE event_type LIKE "
                                              "'PURGE%%' OR event_type LIKE 'RESTORE%%' OR event_type LIKE 'PROJECT_P%%'")}
    assert {"RESTORE_COUNTERS_ADVANCED", "PURGE_REQUESTED", "PURGE_APPROVED", "PROJECT_PURGED",
            "PURGE_KEYS_DESTROYED"} <= set(events)
    assert events["PURGE_KEY_TAKEN_AS_GONE"]["basis"] == "removed again after a restore"
    assert events["PURGE_APPROVED"]["operator"] == "IS test"
    assert events["PURGE_APPROVED"]["repurge_of_purge_id"] == restored["first"]
    tomb = json.loads(vault["store"].get(f"test-a/purged/{restored['p']}"))
    assert tomb["project_purge_id"] == restored["first"]                        # write-once: the first one stands
    restore_guard.check_startup(db, get_settings())
    assert go(monkeypatch, *FULL) == 0                                          # again: nothing to do


def test_removed_again_with_no_key_at_all_in_the_folder_leaves_the_key_outstanding(restored, vault, owner, monkeypatch):  # noqa: F811
    """VB-005: another key in the folder is what shows it is mounted; an empty one proves nothing."""
    monkeypatch.setattr(restore_guard, "keys_not_there", lambda *a: None)
    for f in (vault["root"] / "keys").iterdir():
        f.unlink()
    assert go(monkeypatch, *FULL) == 1
    assert run(owner, "SELECT count(*) FROM project_purge_key WHERE destroyed_at IS NOT NULL")[0] == 0


def test_a_restore_to_between_approval_and_removal_replaces_the_old_request(rich, vault, owner, monkeypatch):  # noqa: F811
    pp = request(rich)
    remove(rich, vault, pp)
    restore_state("rich")
    assert request(rich) == pp                                                  # as restored: the same open request
    assert go(monkeypatch, *FULL) == 0
    got = run_all(owner, "SELECT cancelled_at IS NOT NULL, executed_at IS NOT NULL, repurge_of_purge_id "
                         "FROM project_purge ORDER BY project_purge_id")
    assert [tuple(r) for r in got] == [(True, False, None), (False, True, pp)]


@pytest.mark.parametrize("case, why", [
    ("same person twice", "four eyes"), ("requester's password", "Wrong password for admin@"),
    ("approver's password", "Wrong password for a2.purge@"), ("not an admin", "not a live platform admin"),
    ("nobody", "not a live platform admin"), ("rights 10 days old", "30 days"), ("password set by another", "someone else"),
    ("wrong code", "did not match"), ("no admins named", "are needed")])
def test_every_rule_refuses_and_nothing_is_removed(restored, vault, owner, monkeypatch, case, why):  # noqa: F811
    argv, passwords, typed = list(FULL), (PW, PW), "KAITO/CSR27"
    if case == "same person twice":
        argv[5] = A1
    elif case == "requester's password":
        passwords = ("wrong", PW)
    elif case == "approver's password":
        passwords = (PW, "wrong")
    elif case == "not an admin":
        argv[5] = "editor@example.test"
    elif case == "nobody":
        argv[5] = "nobody@example.test"
    elif case == "rights 10 days old":
        promote(owner, owner_user(owner, "new.admin@example.test"), days=10)
        argv[5] = "new.admin@example.test"
    elif case == "password set by another":
        run(owner, "INSERT INTO audit_event (event_type, app_user_id, target_table, target_id) "
                   "VALUES ('PASSWORD_RESET', :a, 'app_user', :u)", a=restored["a1"], u=restored["a2"])
    elif case == "wrong code":
        typed = "KAITO/CSR2"
    elif case == "no admins named":
        argv = argv[:2]
    before = snapshot(owner)
    code = go(monkeypatch, *argv, passwords=passwords, typed=typed)
    assert why in str(code) and "Refused" in str(code), code
    after = snapshot(owner)
    changed = {t for t in after if after[t] != before[t]}
    assert changed <= {"audit_event"}                                           # the counters' event, a refused password
    assert run(owner, "SELECT count(*) FROM project_purge")[0] == 0
    refused = run(owner, "SELECT count(*) FROM audit_event WHERE event_type = 'REPURGE_PASSWORD_REFUSED'")[0]
    assert refused == (1 if "password" in case and "another" not in case else 0)
    assert restored["p"] in [t.project_id for t in find(vault).undone]          # the server still will not start


def test_a_new_project_that_took_an_old_number_is_never_removed(restored, vault, owner, monkeypatch):  # noqa: F811
    """The tombstone knows a number, not a project: one created after the removal is somebody else's."""
    run(owner, "ALTER TABLE project DISABLE TRIGGER USER; "
               f"UPDATE project SET created_at = now() + interval '1 minute' WHERE project_id = {restored['p']}; "
               "ALTER TABLE project ENABLE TRIGGER USER")
    assert "created after removal" in go(monkeypatch, *FULL)
    assert run(owner, "SELECT count(*) FROM project WHERE project_id = :p", p=restored["p"])[0] == 1


def test_an_archive_removal_is_not_done_again_as_a_delete(rich, vault, owner, monkeypatch):  # noqa: F811
    """An ARCHIVE keeps its keys on purpose; its re-removal is not built, so the tool stops and says so."""
    vault["store"].put_once(f"test-a/purged/{rich['p']}", json.dumps(
        {"project_purge_id": 7, "purge_kind": "ARCHIVE", "executed_at": "2999-01-01T00:00:00+00:00"}).encode())
    assert "removed as ARCHIVE" in go(monkeypatch, *FULL)
    assert all(verifies(vault, f) is None for f in vault["mine"])


def test_the_counters_only_ever_move_forward_and_the_move_is_recorded(rich, vault, owner, monkeypatch):  # noqa: F811
    vault["store"].put_once("test-a/900/950.json.enc", b"x")
    was = run(owner, "SELECT nextval(pg_get_serial_sequence('project', 'project_id'))")[0] + 1
    assert go(monkeypatch, "--operator", "IS test") == 0                        # no project to remove: no passwords
    with owner.connect() as c:
        assert (restore_guard.next_id(c, "project"), restore_guard.next_id(c, "baseline")) == (901, 951)
    ev = run(owner, "SELECT detail FROM audit_event WHERE event_type = 'RESTORE_COUNTERS_ADVANCED'")[0]
    assert ev["operator"] == "IS test" and ev["counters"]["project"] == {"next_was": was, "next_is": 901}
    assert repurge.advance_counters(owner, vault["store"], vault["keys"], "IS test") == []


def test_the_tool_refuses_the_app_login_the_wrong_host_and_the_wrong_folder(restored, vault, owner, monkeypatch):  # noqa: F811
    with pytest.raises(purge_run.Refused, match="owner role"):
        repurge.look(app_engine, vault["store"], vault["keys"])
    with pytest.raises(purge_run.Refused, match="not a folder"):
        repurge.look(owner, archive_store.LocalStore(vault["root"] / "nowhere"), vault["keys"])
    monkeypatch.setattr(get_settings(), "vb_instance_id", "other")
    with pytest.raises(purge_run.Refused, match="stamped"):
        repurge.look(owner, vault["store"], vault["keys"])


def test_a_key_failure_after_the_removal_is_never_reported_as_refused(restored, vault, owner, monkeypatch):  # noqa: F811
    monkeypatch.setattr(archive_store.LocalKeys, "destroy",
                        lambda self, name: (_ for _ in ()).throw(OSError("vault unreachable")))
    code = go(monkeypatch, *FULL)
    assert "The project is removed" in code and "--keys-only" in code
    assert run(owner, "SELECT count(*) FROM project WHERE project_id = :p", p=restored["p"])[0] == 0
