"""SB-6 piece A (VB-005 B3, B4, B5). Grade 1: a silent failure lets a weak admin account in, hides a membership, or opens
a company-level setting to someone outside the FTC admins."""
import re
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.routing import APIRoute
from sqlalchemy import text

import scripts.reset_admin_password as reset_admin_password
import seeds.create_admin as create_admin
from routers.guards import GUARD_KEY
from services import user_admin
from tests.conftest import PW, login, restrict
from tests.test_g3_review import script
from tests.test_project_admin import add
from tests.test_program_members import padd
from tests.test_project_purge_record import owner  # noqa: F401

API = "/api/v1"
BACKEND = Path(__file__).resolve().parents[1]


# ---- B3: one way to make an admin account ---------------------------------------------------------------------------------
def test_only_one_place_in_the_code_makes_an_admin_account():
    """Every line that sets the flag to anything but False, however it is written, and every raw INSERT of an account. A
    new one fails here until someone reads it: a new account goes through create_platform_admin."""
    sets = re.compile(r"""is_platform_admin\s*=(?!=)\s*(?!False).*|["']is_platform_admin["']\s*[:\]].*"""
                      r"""|INSERT\s+INTO\s+(?:public\.)?app_user\b.*""")
    files = [*BACKEND.glob("*.py"), *(p for d in ("auth", "routers", "scripts", "seeds", "services")
                                      for p in (BACKEND / d).rglob("*.py"))]
    found = sorted((str(p.relative_to(BACKEND)), m.group()[:27]) for p in files for m in sets.finditer(p.read_text()))
    assert found == [
        ("seeds/owner_grant.py", "is_platform_admin = true WH"),           # an existing account, by IS (AR-25)
        ("services/user_admin.py", "is_platform_admin = value"),           # an existing account: removal only (AR-13)
        ("services/user_admin.py", "is_platform_admin=True, use")]         # create_platform_admin


@pytest.mark.parametrize("email,password,says", [
    ("a@client.example", PW, "FTC staff only"),
    ("a@example.test", "x" * 9, "10 to 200 characters"),
    ("a@example.test", "x" * 201, "10 to 200 characters")])
def test_the_one_function_refuses_a_foreign_address_and_a_bad_password(client, db, email, password, says):
    with pytest.raises(HTTPException, match=says):
        user_admin.create_platform_admin(db, email, "A", password, "FIRST_ADMIN_CREATED")
    assert db.scalar(text("SELECT count(*) FROM app_user")) == 0


@pytest.mark.parametrize("name", [" ", "\t\n", "\u3000"])
def test_a_blank_name_makes_no_account(client, db, world, name):
    before = db.scalar(text("SELECT count(*) FROM app_user"))
    with pytest.raises(HTTPException, match="Enter a name"):
        user_admin.create_platform_admin(db, "a@example.test", name, PW, "FIRST_ADMIN_CREATED")
    r = client.post(f"{API}/users", headers=world["admin"], json={
        "email": "a@example.test", "display_name": name, "initial_password": PW, "user_kind": "USER"})
    assert (r.status_code, r.json()["detail"]) == (422, "Enter a name")
    assert db.scalar(text("SELECT count(*) FROM app_user")) == before


@pytest.mark.parametrize("email,typed,says", [
    ("a@client.example", [PW, PW], "FTC staff only"),
    ("a@example.test", ["x" * 9] * 2, "10 to 200 characters"),
    ("a@example.test", ["x" * 201] * 2, "10 to 200 characters"),
    ("a@example.test", [PW, PW + "!"], "not the same")])
def test_the_command_says_why_in_one_line_and_makes_nothing(client, db, monkeypatch, email, typed, says):
    answers = iter(typed)
    monkeypatch.setattr(create_admin.getpass, "getpass", lambda prompt="": next(answers))
    with pytest.raises(SystemExit, match=says):
        script(monkeypatch, create_admin, "--email", email, "--name", "A", "--operator", "IS test")
    assert db.scalar(text("SELECT count(*) FROM app_user")) == 0


def test_both_commands_say_the_length_before_they_ask(world, monkeypatch):
    asked = []
    monkeypatch.setattr(create_admin.getpass, "getpass", lambda prompt="": asked.append(prompt) or "short")
    with pytest.raises(SystemExit):
        script(monkeypatch, create_admin, "--email", "b@example.test", "--name", "B", "--operator", "IS test")
    with pytest.raises(SystemExit):
        script(monkeypatch, reset_admin_password, "--email", "admin@example.test", "--operator", "IS test")
    assert len(asked) == 2 and all("10 to 200 characters" in prompt for prompt in asked)


def test_the_command_refuses_a_blank_name_before_asking_for_a_password(client, db, monkeypatch):
    monkeypatch.setattr(create_admin.getpass, "getpass", lambda prompt="": pytest.fail("asked for a password"))
    with pytest.raises(SystemExit, match="Enter a name"):
        script(monkeypatch, create_admin, "--email", "a@example.test", "--name", " ", "--operator", "IS test")
    assert db.scalar(text("SELECT count(*) FROM app_user")) == 0


def test_the_command_records_the_grant_the_operator_and_who_asked(client, db, monkeypatch):
    monkeypatch.setattr(create_admin.getpass, "getpass", lambda prompt="": PW)
    script(monkeypatch, create_admin, "--email", "one@example.test", "--name", "One", "--operator", "IS test")
    script(monkeypatch, create_admin, "--email", "two@example.test", "--name", "Two", "--operator", "IS test",
           "--actor-email", "one@example.test")
    ids = dict(db.execute(text("SELECT display_name, app_user_id FROM app_user")).all())
    assert db.execute(text("SELECT target_id, app_user_id FROM audit_event WHERE event_type = 'ADMIN_CREATED_BY_CLI' "
                           "ORDER BY audit_event_id")).all() == [(ids["One"], ids["One"]), (ids["Two"], ids["One"])]
    assert db.execute(text("SELECT target_user_id, grant_origin, operator_name FROM platform_admin_grant ORDER BY 1")
                      ).all() == [(ids["One"], "BOOTSTRAP", "IS test"), (ids["Two"], "BOOTSTRAP", "IS test")]
    assert login(client, "two@example.test")


def test_a_database_refusal_never_prints_the_password_hash(client, monkeypatch):
    """The second admin without --actor-email: the database refuses after the INSERT (sara, SB-6 L4)."""
    monkeypatch.setattr(create_admin.getpass, "getpass", lambda prompt="": PW)
    script(monkeypatch, create_admin, "--email", "one@example.test", "--name", "One", "--operator", "IS test")
    with pytest.raises(Exception) as e:
        script(monkeypatch, create_admin, "--email", "two@example.test", "--name", "Two", "--operator", "IS test")
    assert "INSERT INTO app_user" in str(e.value) and "$2b$" not in str(e.value)


@pytest.mark.parametrize("typed,says", [(["x" * 201] * 2, "10 to 200 characters"), ([PW, PW + "!"], "not the same")])
def test_the_owners_password_reset_keeps_the_same_rule(world, monkeypatch, typed, says):
    answers = iter(typed)
    monkeypatch.setattr(reset_admin_password.getpass, "getpass", lambda prompt="": next(answers))
    with pytest.raises(SystemExit, match=says):
        script(monkeypatch, reset_admin_password, "--email", "admin@example.test", "--operator", "IS test")


# ---- B4: a switched-off user's memberships are shown, marked, and removable -------------------------------------------------
def test_switched_off_members_show_after_the_active_ones_and_open_nothing(client, world):
    w, pid = world, world["p_sales"]
    u = w["users"]
    add(client, w["admin"], pid, u["owner"], "ADMIN")                          # direct, and through the program too
    padd(client, w["admin"], w["program_id"], u["owner"], "EDIT")
    add(client, w["admin"], pid, u["editor"], "EDIT")
    padd(client, w["admin"], w["program_id"], u["outsider"], "VIEW")           # through the program only
    token = login(client, "owner@example.test")
    before = client.put(f"{API}/projects/{pid}/restriction", headers=w["admin"], json={"is_restricted": True}).json()
    assert {k["display_name"] for k in before["keeps"]} == {"Owner", "Editor"}
    for who in ("owner", "outsider"):
        assert client.patch(f"{API}/users/{u[who]}/deactivate", headers=w["admin"]).status_code == 200

    assert client.get(f"{API}/projects/{pid}", headers=token).status_code == 401
    acc = client.get(f"{API}/projects/{pid}/access", headers=w["admin"]).json()
    assert [(m["display_name"], m["user_is_active"], m["access_level"], m["effective_level"], m["also_via_program"])
            for m in acc["members"]] == [("Editor", True, "EDIT", "EDIT", None), ("Owner", False, "ADMIN", None, "CSR27")]
    assert [(p["display_name"], p["user_is_active"], p["access_level"], p["effective_level"], p["program_code"])
            for p in acc["program_members"]] == [("Outsider", False, "VIEW", None, "CSR27")]
    assert client.get(f"{API}/projects/{pid}/members", headers=w["admin"]).json() == acc["members"]
    of_program = client.get(f"{API}/programs/{w['program_id']}/members", headers=w["admin"]).json()
    assert [(m["display_name"], m["user_is_active"], m["access_level"], m["effective_level"]) for m in of_program] == [
        ("Owner", False, "EDIT", None), ("Outsider", False, "VIEW", None)]

    pv = client.put(f"{API}/projects/{pid}/restriction", headers=w["admin"], json={"is_restricted": True}).json()
    assert [k["display_name"] for k in pv["keeps"]] == ["Editor"] and pv["keeps_via_program"] == []
    assert not {"Owner", "Outsider"} & {p["display_name"] for p in pv["loses"]}

    off = acc["members"][1]
    r = client.delete(f"{API}/project-members/{off['project_member_id']}", headers=w["admin"],
                      params={"row_version": off["row_version"]})
    assert r.status_code == 204
    acc = client.get(f"{API}/projects/{pid}/access", headers=w["admin"]).json()
    assert [m["display_name"] for m in acc["members"]] == ["Editor"]
    # their program role is still there, so they now show as coming through the program
    assert [p["display_name"] for p in acc["program_members"]] == ["Owner", "Outsider"]


def test_a_switched_off_member_of_another_program_or_project_does_not_show(client, world):
    w, u = world, world["users"]
    add(client, w["admin"], w["p_fin"], u["owner"], "EDIT")
    padd(client, w["admin"], w["program_id"], u["outsider"], "VIEW")
    for who in ("owner", "outsider"):
        client.patch(f"{API}/users/{u[who]}/deactivate", headers=w["admin"])
    acc = client.get(f"{API}/projects/{w['p_solo']}/access", headers=w["admin"]).json()     # SOLO is in no program
    assert acc["members"] == [] and acc["program_members"] == []


# ---- B5: every company-level admin route --------------------------------------------------------------------------------------
# A new route behind platform_admin(), or one that loses the guard, fails here until someone reads it and edits the list.
COMPANY_ADMIN_ROUTES = {
    ("GET", "/users"), ("POST", "/users"), ("POST", "/users/{id}/access-change-preview"), ("PATCH", "/users/{id}/kind"),
    ("PATCH", "/users/{id}/platform-admin"), ("POST", "/users/{id}/password-reset"), ("PATCH", "/users/{id}/deactivate"),
    ("GET", "/admin/grant-requests"), ("POST", "/users/{id}/grant-requests"), ("POST", "/grant-requests/{id}/approve"),
    ("POST", "/grant-requests/{id}/reject"), ("POST", "/grant-requests/{id}/cancel"),
    ("GET", "/clients"), ("POST", "/clients"),
    ("POST", "/projects"), ("POST", "/programs"), ("PATCH", "/programs/{program_id}"),
    ("POST", "/programs/{program_id}/projects"), ("DELETE", "/programs/{program_id}/projects/{project_id}"),
    ("GET", "/control-rules/defaults"), ("PATCH", "/control-rules/defaults/{analysis_code}"),
    ("GET", "/code-lists"), ("POST", "/code-lists/{category}"),
    ("GET", "/purge-requests"), ("POST", "/purge-requests/{id}/delete-archive"), ("POST", "/purge-requests/{id}/approve"),
    ("POST", "/purge-requests/{id}/cancel"), ("GET", "/admin/archive-overview"), ("GET", "/admin/weekly-check")}


def test_the_company_admin_routes_are_exactly_these():
    from main import app
    found = {(m, r.path.removeprefix(API)) for r in app.routes if isinstance(r, APIRoute)
             for m in r.methods if r.openapi_extra[GUARD_KEY]["kind"] == "PLATFORM_ADMIN"}
    assert found == COMPANY_ADMIN_ROUTES


def test_every_company_admin_route_refuses_everyone_but_a_platform_admin(client, world):
    w, u = world, world["users"]
    add(client, w["admin"], w["p_sales"], u["owner"], "ADMIN")                  # a project admin
    padd(client, w["admin"], w["program_id"], u["outsider"], "ADMIN")           # a program admin
    who = {n: login(client, f"{n}@example.test") for n in ("owner", "outsider", "editor", "reviewer")}

    def call(h, method, path, ids):
        for k, v in ids.items():
            path = path.replace("{%s}" % k, str(v))
        return client.request(method, API + path, headers=h, json={} if method in ("POST", "PATCH") else None).status_code

    real = {"program_id": w["program_id"], "project_id": w["p_sales"], "id": u["editor"],
            "analysis_code": "fr_growth", "category": "BR_STATUS"}
    nothing = {**real, "program_id": 0, "project_id": 0, "id": 0}               # so the admin's own call changes nothing
    for method, path in sorted(COMPANY_ADMIN_ROUTES):
        for n, h in who.items():
            assert call(h, method, path, real) == 403, (n, method, path)
        assert client.request(method, API + path).status_code == 401, (method, path)
        assert call(w["admin"], method, path, nothing) not in (401, 403), (method, path)      # positive control


def test_restricting_a_project_with_a_switched_off_member_still_confirms(client, world):
    w, u = world, world["users"]
    add(client, w["admin"], w["p_solo"], u["owner"], "EDIT")
    client.patch(f"{API}/users/{u['owner']}/deactivate", headers=w["admin"])
    restrict(client, w["admin"], w["p_solo"], {u["editor"]: "EDIT"})
