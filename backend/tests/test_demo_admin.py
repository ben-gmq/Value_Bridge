"""The demo data goes to the server that will hold client data (AR-34). Grade 1: its admin account must stay the only one the
command line has made, or no second admin, and so no removal, is ever possible there."""
import seeds.create_admin as create_admin
import seeds.owner_grant as owner_grant
from scripts import reset_admin_password
from scripts.demo_admin import hand_over
from services import repurge
from tests.conftest import PW, login
from tests.test_g3_review import script
from tests.test_one_admin_golive import staff
from tests.test_project_purge_record import owner  # noqa: F401 — owner is a fixture

BEN = "ben@example.test"


def test_the_demo_admin_becomes_the_first_admin_and_three_more_can_follow(client, db, world, owner, monkeypatch):  # noqa: F811
    off = hand_over(db, BEN, "Ben", "IS test")
    assert sorted(off) == [f"{n}@example.test" for n in ("editor", "outsider", "owner", "reviewer")]
    monkeypatch.setattr(reset_admin_password.getpass, "getpass", lambda prompt="": "a-new-passphrase")
    script(monkeypatch, reset_admin_password, "--email", BEN, "--operator", "IS test")
    for email, pw in (("admin@example.test", PW), (BEN, PW), ("editor@example.test", PW)):
        assert client.post("/auth/login", json={"email": email, "password": pw}).status_code == 401
    r = client.post("/auth/login", json={"email": BEN, "password": "a-new-passphrase"})
    assert r.status_code == 200, r.text
    ben = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert len(client.get("/api/v1/projects", headers=ben).json()) == 4          # signed in fully, no forced change

    # docs/DEPLOY.md §2, The admins, as written
    monkeypatch.setattr(create_admin.getpass, "getpass", lambda prompt="": PW)
    script(monkeypatch, create_admin, "--email", "admin2@example.test", "--name", "Two", "--operator", "IS test",
           "--actor-email", BEN)
    for n in (3, 4):
        staff(client, ben, f"admin{n}@example.test")
        script(monkeypatch, owner_grant, "--email", f"admin{n}@example.test", "--reason", "third and fourth admin",
               "--operator", "IS test", "--actor-email", "admin2@example.test")
    assert login(client, "admin2@example.test")
    assert {w[:2] for w in repurge.pairs(owner)[1]} == {("admin3@example.test", "admin4@example.test"),
                                                        ("admin4@example.test", "admin3@example.test")}
