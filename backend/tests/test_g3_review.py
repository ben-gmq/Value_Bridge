"""Sara's review of go-live G3 (2026-12-22): what it found between the code and a real server. Two operating-system accounts
on one archive (H1), admins who can really remove a project (H2), a key folder that is not mounted (M2), a sign-in lock
that cannot be used to fill the audit log (M3), a removal without its record (M4), and the smaller lines."""
import logging
import os
import stat

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DataError

import scripts.repurge as repurge_script
import seeds.create_admin as create_admin
import seeds.owner_grant as owner_grant
from config import get_settings
from scripts.split_env import split
from services import archive, launch_scope, login_guard, purge_run, repurge, restore_guard, xlsx
from services.archive_store import LocalKeys, LocalStore
from services.purge_run import Refused
from tests.admin_team import legacy
from tests.conftest import OWNER_URL, PW, login
from tests.test_bulk_import import book, rezip, upload
from tests.test_g3_backlog import EDITOR, events, make_older
from tests.test_login_guard import SECRET
from tests.test_password_api import change, sign_in
from tests.test_project_purge_record import owner, run  # noqa: F401 — owner is a fixture
from tests.test_purge_api import ask, two  # noqa: F401 — two is a fixture
from tests.test_purge_run import remove, request, rich, vault  # noqa: F401 — fixtures
from tests.test_restore_guard import declare_shared
from tests.test_scope_api import ed  # noqa: F401 — ed is a fixture

API = "/api/v1"


def mode(p) -> int:
    return stat.S_IMODE(p.stat().st_mode)


# ---- H1: two accounts, one archive ------------------------------------------------------------------------------------

@pytest.mark.parametrize("shared, folder, file, key", [(True, 0o2770, 0o440, 0o440), (False, 0o700, 0o444, 0o400)])
def test_an_archive_folder_made_for_a_group_stays_usable_by_the_group(tmp_path, shared, folder, file, key):
    """The web server's account and the operator's write into the same folders; whoever comes first must not lock the
    other out, whatever its umask. A folder not made for a group stays private, as before."""
    for name in ("files", "keys"):
        (tmp_path / name).mkdir()
        os.chmod(tmp_path / name, 0o2770 if shared else 0o700)
    store, keys = LocalStore(tmp_path / "files"), LocalKeys(tmp_path / "keys")
    before = os.umask(0o077)
    try:
        store.put_once("test-a/7/1.json.enc", b"x")
        store.put_once("test-a/purged/7", b"{}")
        keys.current_ref("test-a", 7, create=True)
    finally:
        os.umask(before)
    for d in ("test-a", "test-a/7", "test-a/purged"):
        assert mode(tmp_path / "files" / d) == folder, d
    for f in ("test-a/7/1.json.enc", "test-a/purged/7"):
        assert mode(tmp_path / "files" / f) == file, f
    assert mode(tmp_path / "keys" / "vb-test-a-proj-7@1") == key


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads everything")
def test_a_folder_that_may_not_be_read_is_an_error_never_empty(rich, vault, db, owner, monkeypatch):  # noqa: F811
    """"Empty" would mean "no key" and "nothing was ever removed"."""
    remove(rich, vault, request(rich))
    purged, keys = vault["root"] / "files" / "test-a" / "purged", vault["root"] / "keys"
    for folder, look in ((purged, lambda: vault["store"].names("test-a/purged/")),
                         (purged, lambda: vault["store"].exists(f"test-a/purged/{rich['p']}")),
                         (keys, lambda: vault["keys"].project_ids("test-a")),
                         (keys, lambda: vault["keys"].current_ref("test-a", 1, create=False))):
        os.chmod(folder, 0)
        try:
            with pytest.raises(PermissionError):
                look()
            with pytest.raises(restore_guard.RestoreNotFinished, match="may not read"):
                restore_guard.check_startup(db, get_settings())
        finally:
            os.chmod(folder, 0o700)


# ---- H2: the deploy guide's admins --------------------------------------------------------------------------------------

def script(monkeypatch, mod, *argv) -> None:
    monkeypatch.setattr(mod, "owner_url", lambda: OWNER_URL)
    monkeypatch.setattr(mod.sys, "argv", ["x", *argv])
    mod.main()


def test_the_deploy_guides_four_admins_give_a_pair_that_can_remove_a_project(client, db, owner, monkeypatch, capsys):  # noqa: F811
    """docs/DEPLOY.md section 2, The admins, run as written on an empty database. Two admins, or three, never give a pair."""
    e = {i: f"admin{i}@example.test" for i in (1, 2, 3, 4)}
    monkeypatch.setattr(create_admin.getpass, "getpass", lambda prompt="": PW)
    script(monkeypatch, create_admin, "--email", e[1], "--name", "One", "--operator", "IS test")
    script(monkeypatch, create_admin, "--email", e[2], "--name", "Two", "--operator", "IS test", "--actor-email", e[1])
    assert repurge.pairs(owner) == ([], [])                                 # one made the other, for good
    h = login(client, e[1])
    ids = {}
    for i in (3, 4):
        r = client.post(f"{API}/users", headers=h, json={"email": e[i], "display_name": f"N{i}", "initial_password": PW,
                                                         "user_kind": "USER"})
        assert r.status_code == 201, r.text
        ids[i] = r.json()["app_user_id"]
        assert change(client, login(client, e[i]), PW, f"my-own-passphrase-{i}").status_code == 200
    grant = ("--reason", "third and fourth admin", "--operator", "IS test", "--actor-email")
    with pytest.raises(Exception, match="cannot ask for admin rights for an account they created"):
        script(monkeypatch, owner_grant, "--email", e[3], *grant, e[1])     # the creator may not ask (AR-24)
    script(monkeypatch, owner_grant, "--email", e[3], *grant, e[2])
    assert repurge.pairs(owner) == ([], [])                                 # admin 3 is tied to both
    script(monkeypatch, owner_grant, "--email", e[4], *grant, e[2])
    ready, waiting = repurge.pairs(owner)
    assert ready == [] and [w[:2] for w in waiting] == [(e[3], e[4]), (e[4], e[3])]
    repurge_script._show_pairs(owner)
    out = capsys.readouterr().out
    assert "WARNING: no two admins" in out and f"{e[3]}, {e[4]}: from 20" in out


def test_a_pair_is_ready_once_the_approver_has_been_admin_for_30_days(rich, owner, capsys):  # noqa: F811
    ready, _ = repurge.pairs(owner)
    assert ("admin@example.test", rich["a2_email"]) in ready
    late = run(owner, "INSERT INTO app_user (email, password_hash, display_name, user_kind) VALUES "
                      "('late@example.test', 'x', 'Late', 'USER') RETURNING app_user_id")[0]
    legacy(owner, late, rich["a2"], days=5)
    ready, waiting = repurge.pairs(owner)
    assert "late@example.test" not in {approver for _, approver in ready}
    assert ("admin@example.test", "late@example.test") in [w[:2] for w in waiting]
    tied = {"late@example.test", rich["a2_email"]}                          # who asked for them never pairs with them
    assert all(set(w[:2]) != tied for w in waiting) and all(set(r) != tied for r in ready)
    repurge_script._show_pairs(owner)
    assert "WARNING" not in capsys.readouterr().out


# ---- M2: the key folder is not mounted ------------------------------------------------------------------------------------

def test_a_key_folder_without_its_keys_stops_everything_that_would_trust_it(rich, vault, db, owner, monkeypatch):  # noqa: F811
    pp = request(rich)
    (vault["root"] / "mount").mkdir()                                       # the empty mount point
    monkeypatch.setattr(get_settings(), "vb_archive_key_dir", str(vault["root"] / "mount"))
    empty = LocalKeys(vault["root"] / "mount")
    with pytest.raises(Refused, match="is the key folder mounted"):
        remove(rich, {**vault, "keys": empty}, pp)
    assert run(owner, "SELECT count(*) FROM project WHERE project_id = :p", p=rich["p"])[0] == 1
    with pytest.raises(restore_guard.RestoreNotFinished, match="mounted"):
        archive.write_pending(vault["store"], empty)
    assert not list((vault["root"] / "mount").iterdir())                    # no second key under an old name
    restore_guard.check_startup(db, get_settings())                         # undeclared: a warning
    db.rollback()
    declare_shared(owner)
    with pytest.raises(restore_guard.RestoreNotFinished, match="is the key folder mounted"):
        restore_guard.check_startup(db, get_settings())


def test_a_lost_key_folder_has_a_way_out_a_new_identity(rich, vault, db, owner, monkeypatch):  # noqa: F811
    """docs/DEPLOY.md section 8: the keys are really gone. Under a new id the server starts, and new keys get new names."""
    from scripts.stamp_instance import stamp
    for f in (vault["root"] / "keys").iterdir():
        f.unlink()
    declare_shared(owner)
    stamp(OWNER_URL, "test-b", restamp=True, operator="IS test")
    monkeypatch.setattr(get_settings(), "vb_instance_id", "test-b")
    restore_guard.check_startup(db, get_settings())


# ---- M3: the sign-in lock ---------------------------------------------------------------------------------------------------

def test_going_on_after_the_lock_leaves_one_record_per_lock(client, world, db, owner):  # noqa: F811
    def lock():
        for _ in range(5):
            assert sign_in(client, EDITOR, "wrong-password").status_code == 401
        for _ in range(4):
            assert sign_in(client, EDITOR, "wrong-password").status_code == 429
    lock()
    assert len(events(db, "LOGIN_REFUSED")) == 1
    make_older(owner, "LOGIN_FAILED")
    lock()                                                                  # a new lock is recorded again
    assert len(events(db, "LOGIN_REFUSED")) == 2


# ---- M4: a removal whose record never reached the archive store ---------------------------------------------------------------

def test_a_removal_without_its_record_is_named_at_start_up_and_by_the_tool(rich, vault, db, owner, caplog):  # noqa: F811
    pp = request(rich)
    remove(rich, vault, pp)
    with caplog.at_level(logging.WARNING, logger="services.restore_guard"):
        restore_guard.check_startup(db, get_settings())
        assert "has no record" not in caplog.text
        (vault["root"] / "files" / "test-a" / "purged" / str(rich["p"])).unlink()
        restore_guard.check_startup(db, get_settings())                     # a warning, not a stop
    assert f"scripts.purge_project {pp} --keys-only" in caplog.text
    assert repurge.look(owner, vault["store"], vault["keys"]).unrecorded == [(pp, rich["p"])]


# ---- the smaller lines ---------------------------------------------------------------------------------------------------------

def test_a_removal_asked_for_between_ticks_and_rules_leaves_the_rules_alone(client, two, db, monkeypatch):  # noqa: F811
    """L1: the ticks' commit gives the project back, so the rules take hold of it again."""
    pid, real = two["p_solo"], launch_scope._switch_off_project

    def asked_meanwhile(d, actor, project_id):
        if project_id == pid:
            assert ask(client, two["admin"], pid).status_code == 201
        return real(d, actor, project_id)
    monkeypatch.setattr(launch_scope, "_switch_off_project", asked_meanwhile)
    on = db.scalar(text("SELECT count(*) FROM control_rule WHERE project_id = :p AND is_enabled"), {"p": pid})
    out = launch_scope.apply(db, "admin@example.test", "IS test")
    row = next(r for r in out["projects"] if r["project_id"] == pid)
    assert row["rules_off"] == [] and row["refused"] and all("remove the project" in r for r in row["refused"])
    assert db.scalar(text("SELECT count(*) FROM control_rule WHERE project_id = :p AND is_enabled"), {"p": pid}) == on


def test_every_name_of_the_owner_login_is_refused_and_a_commented_one_is_moved(db, tmp_path):
    env = tmp_path / ".env"
    env.write_text("DATABASE_URL=x\n")
    files = {"env_file": env, "owner_file": tmp_path / ".env.owner"}
    for k in ("TEST_MIGRATION_DATABASE_URL", "VB_ALEMBIC_URL"):
        with pytest.raises(login_guard.OwnerLoginReachable, match=k):
            login_guard.check_startup(db, environ={k: SECRET}, **files)
    env.write_text(f"DATABASE_URL=x\nTEST_MIGRATION_DATABASE_URL={SECRET}\n")
    with pytest.raises(login_guard.OwnerLoginReachable, match="TEST_MIGRATION"):
        login_guard.check_startup(db, environ={}, **files)
    old = "# MIGRATION_DATABASE_URL=an-older-password"
    env.write_text(f"DATABASE_URL=x\n{old}\nMIGRATION_DATABASE_URL={SECRET}\n")
    split(tmp_path)
    assert env.read_text() == "DATABASE_URL=x\n"
    assert {old, f"MIGRATION_DATABASE_URL={SECRET}"} <= set((tmp_path / ".env.owner").read_text().splitlines())


def test_a_part_the_scan_cannot_read_is_recorded_as_hostile(client, ed, db):  # noqa: F811
    """L6: another encoding is the usual way round the document-type scan."""
    bad = rezip(book([{"de_name": "Customer"}]),
                {"xl/workbook.xml": lambda b: b"\xff\xfe" + b.decode().encode("utf-16-le")})
    assert upload(client, ed, bad).status_code == 422
    assert [e.detail["reason"] for e in events(db, "IMPORT_VALIDATE_REFUSED")] == ["NOT_UTF8"]
    assert xlsx.HostileFile("NOT_UTF8", "x").status_code == 422


def test_an_out_of_range_number_leaves_a_line_in_the_log(client: TestClient, monkeypatch, caplog):
    from services import auth_service
    monkeypatch.setattr(auth_service, "setup_required",
                        lambda db: db.execute(text("SELECT CAST(9223372036854775808 AS bigint)")).scalar())
    with caplog.at_level(logging.WARNING, logger="vb"):
        assert client.get("/auth/setup").status_code == 422
    assert "number out of range" in caplog.text


# ---- Sara's second look (N1-N4) ----------------------------------------------------------------------------------------

def test_the_key_retry_never_takes_an_unmounted_folder_for_a_destroyed_key(rich, vault, owner, monkeypatch):  # noqa: F811
    """N1: the removal committed, then the key share dropped, and no other project has files that would tell."""
    pp = request(rich)
    with monkeypatch.context() as m:
        m.setattr(purge_run, "destroy_keys", lambda *a, **k: [])
        remove(rich, vault, pp)
    monkeypatch.setattr(restore_guard, "keys_not_there", lambda *a: None)       # as if it were the only project
    (vault["root"] / "mount").mkdir()
    again = lambda keys: purge_run.destroy_keys(owner, pp, rich["a2_email"], vault["store"], keys)  # noqa: E731
    with pytest.raises(Refused, match="is the key folder mounted"):
        again(LocalKeys(vault["root"] / "mount"))
    assert run(owner, "SELECT count(*) FROM project_purge_key WHERE destroyed_at IS NOT NULL")[0] == 0
    assert not vault["store"].exists(f"test-a/purged/{rich['p']}")
    assert [(k.destroyed, k.was_present) for k in again(vault["keys"])] == [(True, True)]


def test_a_database_error_never_puts_the_values_in_the_log(db):
    """N2: the values are client text."""
    with pytest.raises(DataError) as e:
        db.execute(text("SELECT CAST(:big AS bigint), CAST(:t AS text)"), {"big": "9" * 30, "t": "client secret"})
    assert "client secret" not in str(e.value) and "SELECT CAST" in str(e.value)


def test_the_weekly_check_accepts_the_folder_of_an_earlier_identity(rich, vault, db):  # noqa: F811
    from scripts.stamp_instance import stamp
    from services import weekly_check
    stamp(OWNER_URL, "test-b", restamp=True, operator="IS test")
    weekly_check.check_reachable(db, vault["store"], vault["keys"], "test-b")
    (vault["root"] / "empty").mkdir()
    with pytest.raises(weekly_check.Unreachable):
        weekly_check.check_reachable(db, LocalStore(vault["root"] / "empty"), vault["keys"], "test-b")


def test_a_folder_left_with_the_wrong_mode_by_a_stopped_run_is_repaired(tmp_path):
    os.chmod(tmp_path, 0o2770)
    (tmp_path / "test-a").mkdir()
    os.chmod(tmp_path / "test-a", 0o700)
    LocalStore(tmp_path).put_once("test-a/7/1.json.enc", b"x")
    assert mode(tmp_path / "test-a") == 0o2770
