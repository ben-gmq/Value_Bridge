"""Slice 16 step 6 — requests to archive or delete a project (migration 0072; slice16_spec §9, criteria 5, 13, 15, 20,
24, 28, 30; AR-5, AR-11, AR-13 with A-16-9; Q-73, R2, R3, R17, S7).

Grade 1 (spec §13): a wrong approval, or a write slipping past an open request, reaches the irreversible step. Proven
through the API and against the database guard, as the two roles."""
from datetime import timedelta

import pytest
from sqlalchemy import create_engine, text

from services import purge
from tests.conftest import login
from tests.test_baseline import freeze, owner_exec, scope
from tests.test_foundation import APP_URL
from tests.test_scope_api import API, ed  # noqa: F401 — ed is a fixture
from tests.test_solution_api import sol


@pytest.fixture
def admins(client, world, monkeypatch):
    """A second platform admin (the 'owner' user), made by the first; the 30-day independence window off, so
    approvals work — the AR-13 tests switch it back on."""
    monkeypatch.setattr(purge, "INDEPENDENCE", timedelta(seconds=-60))      # test events sit a second ahead
    u = client.get(f"{API}/users", headers=world["admin"]).json()
    owner = next(x for x in u if x["email"] == "owner@example.test")
    r = client.patch(f"{API}/users/{owner['app_user_id']}/platform-admin", headers=world["admin"],
                     json={"is_platform_admin": True, "rationale": "second admin", "row_version": owner["row_version"]})
    assert r.status_code == 200, r.text
    # B's standing must not come from A, or B could never approve A's request (AR-13): a later CLI creation event
    owner_exec(f"INSERT INTO audit_event (event_type, app_user_id, occurred_at) VALUES "
               f"('ADMIN_CREATED_BY_CLI', {owner['app_user_id']}, now() + interval '1 second')")
    return {"a": world["admin"], "b": login(client, "owner@example.test"), "b_id": owner["app_user_id"]}


def codes(client, world, pid):
    p = client.get(f"{API}/projects/{pid}", headers=world["admin"]).json()
    c = next(c for c in client.get(f"{API}/clients", headers=world["admin"]).json() if c["client_id"] == p["client_id"])
    return f"{c['client_code']}/{p['project_code']}"


def req(client, headers, pid, confirm, kind="DELETE", reason="Contract clause 12.3", expect=201):
    r = client.post(f"{API}/projects/{pid}/purge-requests", headers=headers,
                    json={"purge_kind": kind, "reason": reason, "confirm_text": confirm})
    assert r.status_code == expect, r.text
    return r.json()


def approve(client, headers, pp, confirm, expect=200):
    r = client.post(f"{API}/purge-requests/{pp['project_purge_id']}/approve", headers=headers,
                    json={"row_version": pp["row_version"], "confirm_text": confirm})
    assert r.status_code == expect, r.text
    return r.json()


def test_a_request_needs_an_admin_a_reason_the_codes_and_no_other_open_one(client, world, ed, admins):
    """Criterion 5."""
    pid = ed["p"]
    c = codes(client, world, pid)
    req(client, ed["h"], pid, c, expect=403)                                 # an editor is not a platform admin
    req(client, admins["a"], pid, c, reason="", expect=422)
    req(client, admins["a"], pid, "WRONG/CODE", expect=422)
    req(client, admins["a"], pid, c.split("/")[1], expect=422)               # R3: the client code is part of it
    pp = req(client, admins["a"], pid, c)
    assert (pp["state"], pp["purge_kind"], pp["project_code"]) == ("requested", "DELETE", c.split("/")[1])
    req(client, admins["b"], pid, c, expect=409)                             # one open request per project


def test_while_a_request_is_open_every_write_is_refused_and_reads_work(client, world, ed, admins):
    """Criterion 13 (Q-73, R17): editors, project writes, the freeze, platform-admin settings and the program move."""
    w = scope(client, ed)
    s = sol(client, ed, "Before")
    pid = ed["p"]
    c = codes(client, world, pid)
    pp = req(client, admins["a"], pid, c)
    r = client.post(f"{API}/projects/{pid}/solutions", headers=ed["h"], json={"solution_name": "After",
                                                                             "category_code": "PEOPLE"})
    assert r.status_code == 409 and r.headers.get("X-VB-Error") == "PURGE_PENDING"
    r = client.patch(f"{API}/solutions/{s['solution_id']}", headers=ed["h"],
                     json={"row_version": s["row_version"], "solution_name": "Renamed"})
    assert r.status_code == 409 and r.headers.get("X-VB-Error") == "PURGE_PENDING"
    p = client.get(f"{API}/projects/{pid}/baselines/next", headers=ed["h"], params={"bump": "MINOR"})
    assert p.status_code == 200                                              # reads still work
    f = client.post(f"{API}/projects/{pid}/baselines/freeze", headers=ed["h"], json={
        "bump": "MINOR", "confirm_text": p.json()["confirm_text"], "preview_digest": p.json()["preview_digest"]})
    assert f.status_code == 409 and f.headers.get("X-VB-Error") == "PURGE_PENDING"
    cur = client.get(f"{API}/projects/{pid}", headers=world["admin"]).json()
    r = client.patch(f"{API}/projects/{pid}", headers=world["admin"],
                     json={"row_version": cur["row_version"], "project_name": "Renamed"})
    assert r.status_code == 409                                              # platform admins too
    r = client.post(f"{API}/programs/{world['program_id']}/projects", headers=world["admin"],
                    json={"project_id": pid})
    assert r.status_code == 409 and r.headers.get("X-VB-Error") == "PURGE_PENDING"
    assert client.get(f"{API}/projects/{pid}/solutions", headers=ed["h"]).status_code == 200
    r = client.post(f"{API}/purge-requests/{pp['project_purge_id']}/cancel", headers=admins["b"],
                    json={"row_version": pp["row_version"]})
    assert r.status_code == 200 and r.json()["state"] == "cancelled"        # any platform admin may cancel
    assert client.post(f"{API}/projects/{pid}/solutions", headers=ed["h"], json={
        "solution_name": "After", "category_code": "PEOPLE"}).status_code == 201
    assert w["br1"]


def test_four_eyes_a_different_admin_approves_once(client, world, ed, admins):
    """Criterion 15 / R2: the requester cannot approve; the approval needs the codes; it happens once."""
    c = codes(client, world, ed["p"])
    pp = req(client, admins["a"], ed["p"], c)
    approve(client, admins["a"], pp, c, expect=403)
    approve(client, admins["b"], pp, "WRONG/CODE", expect=422)
    ok = approve(client, admins["b"], pp, c)
    assert ok["state"] == "approved" and ok["approved_by_user_id"] == admins["b_id"] and ok["runnable_from"]
    approve(client, admins["b"], ok, c, expect=409)


def test_with_fewer_than_two_admins_every_request_refuses(client, world, ed):
    """Criterion 24 (AR-5): one platform admin cannot even open a request — in the service and in the database."""
    c = codes(client, world, ed["p"])
    r = req(client, world["admin"], ed["p"], c, expect=409)
    assert "two FTC platform admins" in r["detail"]
    with pytest.raises(Exception, match="at least two live platform admins"):
        owner_exec(f"INSERT INTO project_purge (project_id, client_id, project_code, purge_kind, reason, "
                   f"requested_by_user_id) SELECT project_id, client_id, project_code, 'DELETE', 'x', 1 FROM project "
                   f"WHERE project_id = {ed['p']}")


def test_an_archive_waits_until_two_years_after_closing(client, world, ed, admins):
    """Criteria 20, 30 (AR-1, AR-11): only a closed project, only once due; the due list names it."""
    c = codes(client, world, ed["p"])
    req(client, admins["a"], ed["p"], c, kind="ARCHIVE", expect=409)          # not closed
    cur = client.get(f"{API}/projects/{ed['p']}", headers=ed["h"]).json()
    client.patch(f"{API}/projects/{ed['p']}", headers=ed["h"], json={"row_version": cur["row_version"],
                                                                      "status_code": "CLOSED"})
    r = req(client, admins["a"], ed["p"], c, kind="ARCHIVE", expect=409)
    assert "due for archiving on" in r["detail"]
    owner_exec(f"UPDATE project SET closed_on = closed_on - interval '2 years' WHERE project_id = {ed['p']}")
    due = client.get(f"{API}/admin/archive", headers=admins["a"]).json()
    assert [(d["project_id"], d["request_open"]) for d in due["due"]] == [(ed["p"], False)]
    assert due["four_eyes_possible"] is True and due["live_platform_admins"] == 2
    pp = req(client, admins["a"], ed["p"], c, kind="ARCHIVE")
    assert pp["purge_kind"] == "ARCHIVE"
    assert client.get(f"{API}/admin/archive", headers=admins["a"]).json()["due"][0]["request_open"] is True
    assert client.get(f"{API}/admin/archive", headers=ed["h"]).status_code == 403


def test_the_approver_must_be_independent_of_the_requester(client, world, ed, admins, monkeypatch):
    """Criterion 28 (AR-13 interim rule, A-16-9): refused when the approver's admin grant was made by the requester,
    or is under 30 days old; accepted when the approver's standing is old and not the requester's doing."""
    monkeypatch.setattr(purge, "INDEPENDENCE", timedelta(days=30))
    c = codes(client, world, ed["p"])
    pp = req(client, admins["b"], ed["p"], c)                               # B requests; A (setup admin, today) approves
    r = approve(client, admins["a"], pp, c, expect=403)
    assert "less than 30 days" in r["detail"]
    owner_exec(f"INSERT INTO audit_event (event_type, app_user_id, target_table, target_id, occurred_at) VALUES "
               f"('PLATFORM_ADMIN_GRANTED', {admins['b_id']}, 'app_user', 1, now() + interval '1 second')")
    r = approve(client, admins["a"], pp, c, expect=403)                      # A's latest standing came from B
    assert "requester made you a platform admin" in r["detail"]
    owner_exec("INSERT INTO audit_event (event_type, app_user_id, occurred_at) VALUES "
               "('ADMIN_CREATED_BY_CLI', 1, now() + interval '2 seconds')")
    monkeypatch.setattr(purge, "INDEPENDENCE", timedelta(seconds=-60))      # that event counts as old enough
    assert approve(client, admins["a"], pp, c)["state"] == "approved"


def test_the_database_keeps_the_record_and_only_the_owner_can_execute(client, world, ed, admins):
    """S7, Q-74 and the guard: vb_app cannot mark a request executed or delete it; even the owner cannot execute
    before 24 h, or while the project still exists; a cancelled request never changes."""
    c = codes(client, world, ed["p"])
    pp = approve(client, admins["b"], req(client, admins["a"], ed["p"], c), c)
    i = pp["project_purge_id"]
    eng = create_engine(APP_URL)
    try:
        for sql in (f"UPDATE project_purge SET executed_at = now() WHERE project_purge_id = {i}",
                    f"DELETE FROM project_purge WHERE project_purge_id = {i}"):
            with pytest.raises(Exception, match="permission denied"):
                with eng.begin() as conn:
                    conn.execute(text(sql))
    finally:
        eng.dispose()
    with pytest.raises(Exception, match="24 hours after its approval"):
        owner_exec(f"UPDATE project_purge SET executed_at = now(), executed_by_user_id = 1, backups_age_out_on = "
                   f"CURRENT_DATE WHERE project_purge_id = {i}")
    owner_exec(f"UPDATE project_purge SET reason = reason WHERE project_purge_id = {i}")   # an unchanged fact is fine
    with pytest.raises(Exception, match="facts never change"):
        owner_exec(f"UPDATE project_purge SET reason = 'other' WHERE project_purge_id = {i}")
    with pytest.raises(Exception, match="DELETE on project_purge is not allowed"):
        owner_exec(f"DELETE FROM project_purge WHERE project_purge_id = {i}")
    r = client.post(f"{API}/purge-requests/{i}/cancel", headers=admins["a"], json={"row_version": pp["row_version"]})
    assert r.status_code == 200
    with pytest.raises(Exception, match="cancelled purge request never changes"):
        owner_exec(f"UPDATE project_purge SET approved_at = now() WHERE project_purge_id = {i}")


def test_an_archive_is_deleted_only_from_an_executed_archive(client, world, ed, admins):
    """AR-9: a DELETE_ARCHIVE request starts from an executed ARCHIVE."""
    c = codes(client, world, ed["p"])
    pp = req(client, admins["a"], ed["p"], c)
    r = client.post(f"{API}/purge-requests/{pp['project_purge_id']}/delete-archive", headers=admins["a"],
                    json={"reason": "Contract end", "confirm_text": c})
    assert r.status_code == 409 and "executed ARCHIVE" in r.json()["detail"]
