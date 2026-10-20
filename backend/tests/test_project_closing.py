"""Slice 16 step 5 — the two-year clock: project.closed_on (migration 0071; AR-8, AR-10, AR-12; spec §19 U2,
criterion 27; build assumption A-16-8).

Proven: a project starts open with no closing date; closing sets today's date (ICT); an editor cannot reopen, a
platform admin can, and reopening clears the date; closing again restarts it; the database refuses a closed project
without a date, an open one with a date, and a retired project that is not closed; the migration backfills the
migration day for closed projects and closes retired ones."""
import pytest
from alembic import command

from services.baseline import local_today
from tests.test_baseline import owner_exec
from tests.test_migration_0053 import _cfg, owner, q  # noqa: F401 — owner is a fixture
from tests.test_scope_api import API, ed  # noqa: F401 — ed is a fixture


def project(client, ed):
    return client.get(f"{API}/projects/{ed['p']}", headers=ed["h"]).json()


def set_status(client, headers, ed, code, expect=200):
    cur = client.get(f"{API}/projects/{ed['p']}", headers=headers).json()
    r = client.patch(f"{API}/projects/{ed['p']}", headers=headers,
                     json={"row_version": cur["row_version"], "status_code": code})
    assert r.status_code == expect, r.text
    return r.json()


def test_closing_starts_the_clock_and_only_a_platform_admin_reopens(client, world, ed):
    p = project(client, ed)
    assert (p["status_code"], p["status_behaviour"], p["closed_on"]) == ("PLANNING", "OPEN", None)
    p = set_status(client, ed["h"], ed, "CLOSED")                         # closing is an editor's action
    assert (p["status_behaviour"], p["closed_on"]) == ("CLOSED", local_today().isoformat())
    r = set_status(client, ed["h"], ed, "ACTIVE", expect=403)             # U2: reopening is platform-admin only
    assert "platform admin" in r["detail"]
    p = set_status(client, world["admin"], ed, "ACTIVE")
    assert (p["status_behaviour"], p["closed_on"]) == ("OPEN", None)
    p = set_status(client, ed["h"], ed, "CLOSED")
    assert p["closed_on"] == local_today().isoformat()                     # closing again restarts it
    set_status(client, ed["h"], ed, "NOT_A_STATUS", expect=400)


def test_the_database_holds_the_clock_and_the_retired_rule(world):
    pid = world["p_solo"]
    with pytest.raises(Exception, match="ck_project_closed_on"):
        owner_exec(f"UPDATE project SET closed_on = CURRENT_DATE WHERE project_id = {pid}")
    with pytest.raises(Exception, match="ck_project_retired_closed"):
        owner_exec(f"UPDATE project SET is_active = false WHERE project_id = {pid}")
    with pytest.raises(Exception, match="fk_project_status"):
        owner_exec(f"UPDATE project SET status_behaviour = 'CLOSED', closed_on = CURRENT_DATE "
                   f"WHERE project_id = {pid}")                            # PLANNING is not a closed status


def test_the_migration_backfills_closed_and_retired_projects(world, owner):
    """AR-12 / Q-92 and AR-10 / Q-90: on the migration day, a closed project's clock starts and a retired, never-closed
    project is closed with the same date; then the downgrade refuses, because a clock would be lost."""
    a, b = world["p_solo"], world["p_fin"]
    command.downgrade(_cfg(), "0070")
    owner_exec(f"UPDATE project SET status_code_id = (SELECT code_id FROM code_master WHERE category = "
               f"'PROJECT_STATUS' AND project_id IS NULL AND code = 'CLOSED') WHERE project_id = {a}")
    owner_exec(f"UPDATE project SET is_active = false WHERE project_id = {b}")
    command.upgrade(_cfg(), "head")
    got = dict((r[0], (r[1], r[2])) for r in q(owner, f"SELECT project_id, status_behaviour, closed_on FROM project "
                                                      f"WHERE project_id IN ({a}, {b})"))
    assert got == {a: ("CLOSED", local_today()), b: ("CLOSED", local_today())}
    assert q(owner, "SELECT count(*) FROM project WHERE closed_on IS NULL AND status_behaviour = 'CLOSED'")[0][0] == 0
    with pytest.raises(Exception, match="project_purge exists|carry a closing date"):
        command.downgrade(_cfg(), "0070")
