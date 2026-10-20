"""Migration 0070 — PROJECT_STATUS becomes a behaviour category (AR-10, Q-89 b; slice16_schema §12.3, §12.8).

Proven: after upgrade every company project status is OPEN or CLOSED (CLOSED only for CLOSED) and the database refuses
a status without one; the upgrade refuses, naming it, while a project holds its own PROJECT_STATUS row; downgrade and
re-upgrade round-trip."""
import pytest
from alembic import command

from tests.test_baseline import owner_exec
from tests.test_migration_0053 import _cfg, owner, q  # noqa: F401 — owner is a fixture


def test_every_project_status_is_open_or_closed(world, owner):
    rows = dict(q(owner, "SELECT code, behaviour_code FROM code_master WHERE category = 'PROJECT_STATUS' "
                         "AND project_id IS NULL"))
    assert rows == {"PLANNING": "OPEN", "ACTIVE": "OPEN", "ON_HOLD": "OPEN", "CLOSED": "CLOSED"}
    with pytest.raises(Exception, match="ck_code_behaviour_present|ck_code_project_status_behaviour"):
        owner_exec("INSERT INTO code_master (category, code, label) VALUES ('PROJECT_STATUS', 'PAUSED', 'Paused')")
    with pytest.raises(Exception, match="ck_code_project_status_behaviour"):
        owner_exec("INSERT INTO code_master (category, code, label, behaviour_code) "
                   "VALUES ('PROJECT_STATUS', 'PAUSED', 'Paused', 'MAYBE')")


def test_a_project_tier_status_refuses_the_upgrade_and_the_migration_round_trips(world, owner):
    command.downgrade(_cfg(), "0069")
    assert q(owner, "SELECT count(*) FROM code_master WHERE category = 'PROJECT_STATUS' "
                    "AND behaviour_code IS NOT NULL")[0][0] == 0
    owner_exec(f"INSERT INTO code_master (project_id, category, code, label) "
               f"VALUES ({world['p_solo']}, 'PROJECT_STATUS', 'PAUSED', 'Paused')")
    with pytest.raises(Exception, match=f"project-tier PROJECT_STATUS rows exist \\({world['p_solo']}:PAUSED\\)"):
        command.upgrade(_cfg(), "0070")
    owner_exec("DELETE FROM code_master WHERE category = 'PROJECT_STATUS' AND project_id IS NOT NULL")
    command.upgrade(_cfg(), "head")
    assert q(owner, "SELECT count(*) FROM code_master WHERE category = 'PROJECT_STATUS' "
                    "AND behaviour_code IS NULL")[0][0] == 0
