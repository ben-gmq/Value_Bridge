"""Go-live with ONE platform admin, more added later (Ben, 2026-12-23; docs/DEPLOY.md section 2). Grade 1 for the order in
which later admins are made: a wrong first step leaves an installation where nobody can ever be made an admin in time.

docs/DEPLOY.md is run as written: the database declared SHARED, one admin from the command line, the launch scope, the
start-up checks, the scheduled jobs, everyday work; then admins 2, 3 and 4 made later, once Ben has already created
the staff accounts."""
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

import seeds.create_admin as create_admin
import seeds.owner_grant as owner_grant
from config import get_settings
from scripts import purge_import_rows, weekly_check, write_archives
from services import instance, launch_scope, login_guard, repurge, restore_guard
from services.archive_store import LocalKeys, LocalStore
from tests.conftest import OWNER_URL, PW, login
from tests.test_g3_review import script
from tests.test_password_api import change
from tests.test_project_purge_record import owner  # noqa: F401 — owner is a fixture
from tests.test_restore_guard import declare_shared

API = "/api/v1"
BEN = "ben@example.test"


@pytest.fixture
def golive(client, db, owner, tmp_path, monkeypatch):  # noqa: F811
    """A stamped, SHARED installation with its archive folders and one admin."""
    from scripts.stamp_instance import stamp
    stamp(OWNER_URL, "test-a", restamp=False, operator="IS test")
    declare_shared(owner)
    for name in ("files", "keys"):
        (tmp_path / name).mkdir()
    s = get_settings()
    monkeypatch.setattr(s, "vb_instance_id", "test-a")
    monkeypatch.setattr(s, "vb_archive_dir", str(tmp_path / "files"))
    monkeypatch.setattr(s, "vb_archive_key_dir", str(tmp_path / "keys"))
    monkeypatch.setattr(create_admin.getpass, "getpass", lambda prompt="": PW)
    script(monkeypatch, create_admin, "--email", BEN, "--name", "Ben", "--operator", "IS test")
    return {"h": login(client, BEN), "store": LocalStore(tmp_path / "files"), "keys": LocalKeys(tmp_path / "keys")}


def staff(client, h, email: str) -> None:
    r = client.post(f"{API}/users", headers=h, json={"email": email, "display_name": email.split("@")[0],
                                                    "initial_password": PW, "user_kind": "USER"})
    assert r.status_code == 201, r.text
    assert change(client, login(client, email), PW, "my-own-passphrase").status_code == 200


def project(client, h) -> int:
    c = client.post(f"{API}/clients", headers=h, json={"client_code": "ACME", "client_name": "Acme"}).json()
    r = client.post(f"{API}/projects", headers=h, json={"client_id": c["client_id"], "project_code": "P1",
                                                       "project_name": "One", "component_codes": [],
                                                       "is_restricted": False})
    assert r.status_code == 201, r.text
    return r.json()["project_id"]


def exit_code(monkeypatch, mod, *argv) -> int:
    monkeypatch.setattr("sys.argv", ["x", *argv])
    try:
        mod.main()
    except SystemExit as e:
        return e.code or 0
    return 0


def test_one_admin_starts_the_server_and_runs_every_job(client, db, golive, tmp_path, monkeypatch, capsys):
    pid = project(client, golive["h"])
    staff(client, golive["h"], "staff@example.test")
    out = launch_scope.apply(db, BEN, "IS test")
    assert sorted(out["house_rules_off"]) == sorted(launch_scope.RULES_OFF)
    assert all(not p["refused"] and not p.get("skipped") for p in out["projects"])
    db.rollback()
    login_guard.check_startup(db, environ={}, env_file=tmp_path / "none", owner_file=tmp_path / "none")
    instance.check_startup(db, "test-a", None)
    restore_guard.check_startup(db, get_settings())
    db.rollback()
    assert exit_code(monkeypatch, purge_import_rows) == 0
    assert exit_code(monkeypatch, write_archives) == 0
    capsys.readouterr()
    assert exit_code(monkeypatch, weekly_check, "--actor-email", BEN, "--operator", "IS test") == 0
    assert "fewer than two live platform admins" in capsys.readouterr().out          # said, never an alarm
    r = client.post(f"{API}/projects/{pid}/purge-requests", headers=golive["h"],
                    json={"kind": "DELETE", "reason": "Contract clause 9.2", "confirm_text": "ACME/P1"})
    assert r.status_code == 409 and "two live" in r.json()["detail"]                 # what one admin cannot do


def test_admins_two_to_four_are_added_after_go_live(client, golive, owner, monkeypatch):  # noqa: F811
    """Staff accounts already exist, made by Ben. Admin 2 has none, so the command line can make it; 3 and 4 do."""
    for n in (3, 4):
        staff(client, golive["h"], f"admin{n}@example.test")
    script(monkeypatch, create_admin, "--email", "admin2@example.test", "--name", "Two", "--operator", "IS test",
           "--actor-email", BEN)
    for n in (3, 4):
        script(monkeypatch, owner_grant, "--email", f"admin{n}@example.test", "--reason", "third and fourth admin",
               "--operator", "IS test", "--actor-email", "admin2@example.test")
    ready, waiting = repurge.pairs(owner)
    assert ready == []
    assert {w[:2] for w in waiting} == {("admin3@example.test", "admin4@example.test"),
                                       ("admin4@example.test", "admin3@example.test")}
    with owner.connect() as c:
        days = c.execute(text("SELECT CAST(:d AS timestamptz) - now()"), {"d": max(w[2] for w in waiting)}).scalar()
    assert 29 <= days.days <= 30


def test_someone_ben_already_gave_an_account_cannot_become_the_second_admin(client, golive, monkeypatch):
    """The trap: with one admin who created every account, each way to a second admin is closed for those people."""
    staff(client, golive["h"], "colleague@example.test")
    with pytest.raises(DBAPIError, match="app_user"):                       # the address is taken
        script(monkeypatch, create_admin, "--email", "colleague@example.test", "--name", "C", "--operator", "IS test",
               "--actor-email", BEN)
    with pytest.raises(DBAPIError, match="cannot ask for admin rights for an account they created"):
        script(monkeypatch, owner_grant, "--email", "colleague@example.test", "--reason", "second admin",
               "--operator", "IS test", "--actor-email", BEN)
    uid = next(u["app_user_id"] for u in client.get(f"{API}/users", headers=golive["h"]).json()
               if u["email"] == "colleague@example.test")
    r = client.post(f"{API}/users/{uid}/grant-requests", headers=golive["h"], json={"reason": "second admin"})
    assert r.status_code == 409 and "AR-24" in r.json()["detail"], r.text
