"""Migrations 0089–0092 (SB-5): down and up again leaves the same guards, grants and behaviours; 0092 sets a project's own
codes by what reports do with them today, names each one it does not know, and touches no frozen row or hash."""
from alembic import command

from tests.test_baseline import freeze, scope
from tests.test_migration_0087_0088 import at_spec_7
from tests.test_migration_0053 import _cfg, owner, q, x  # noqa: F401 — owner is a fixture
from tests.test_scope_api import ed  # noqa: F401 — ed is a fixture

LISTS = "('SOLUTION_STATUS', 'BR_STATUS', 'INTERFACE_PATTERN')"
BEHAVIOURS = f"SELECT category, code, behaviour_code FROM code_master WHERE category IN {LISTS} AND project_id IS NULL ORDER BY 1, 2"
SEEDED = [("BR_STATUS", "BASELINED", "AGREED"), ("BR_STATUS", "CONFIRMED", "AGREED"), ("BR_STATUS", "DRAFT", "OPEN"),
          ("BR_STATUS", "SUPERSEDED", "OPEN"), ("INTERFACE_PATTERN", "BIDIRECTIONAL", "TWO_WAY"),
          ("INTERFACE_PATTERN", "PULL", "ONE_WAY"), ("INTERFACE_PATTERN", "PUSH", "ONE_WAY"),
          ("SOLUTION_STATUS", "AGREED", "ANSWER"), ("SOLUTION_STATUS", "DELIVERED", "ANSWER"),
          ("SOLUTION_STATUS", "IN_DELIVERY", "ANSWER"), ("SOLUTION_STATUS", "PROPOSED", "ANSWER"),
          ("SOLUTION_STATUS", "REJECTED", "NOT_AN_ANSWER")]
TRIGGERS = ("SELECT count(*) FROM pg_trigger WHERE tgname = 'trg_audit_event_stamp' OR tgname LIKE 'trg_%_no_truncate' "
            "OR tgname = 'trg_effort_rate_key_guard'")
FUNCTIONS = ("SELECT count(*) FROM pg_proc WHERE proname IN ('fn_is_test_database', 'fn_audit_event_stamp', "
             "'fn_reject_truncate', 'fn_effort_rate_key_guard')")
TABLE_UPDATE = "SELECT has_table_privilege('vb_app', 'effort_rate', 'UPDATE')"


def test_down_and_up_again(client, ed, owner):
    command.downgrade(_cfg(), "0092")                                 # 0093 adds to the triggers counted here
    assert q(owner, BEHAVIOURS) == SEEDED
    assert (q(owner, TRIGGERS)[0][0], q(owner, FUNCTIONS)[0][0], q(owner, TABLE_UPDATE)[0][0]) == (7, 4, False)
    command.downgrade(_cfg(), "0088")
    assert (q(owner, TRIGGERS)[0][0], q(owner, FUNCTIONS)[0][0], q(owner, TABLE_UPDATE)[0][0]) == (0, 0, True)
    assert {b for _, _, b in q(owner, BEHAVIOURS)} == {None}
    command.upgrade(_cfg(), "0092")
    assert q(owner, BEHAVIOURS) == SEEDED
    assert (q(owner, TRIGGERS)[0][0], q(owner, FUNCTIONS)[0][0], q(owner, TABLE_UPDATE)[0][0]) == (7, 4, False)


def test_a_projects_own_codes_keep_todays_treatment_and_are_named(client, ed, owner, capsys):
    command.downgrade(_cfg(), "0091")
    for category, code in (("SOLUTION_STATUS", "DECLINED"), ("SOLUTION_STATUS", "REJECTED"), ("BR_STATUS", "SIGNED")):
        x(owner, "INSERT INTO code_master (project_id, category, code, label) VALUES (:p, :k, :c, 'Own')",
          p=ed["p"], k=category, c=code)
    capsys.readouterr()
    command.upgrade(_cfg(), "0092")
    said = capsys.readouterr().out
    assert f"{ed['p']}:SOLUTION_STATUS:DECLINED set to ANSWER" in said and f"{ed['p']}:BR_STATUS:SIGNED set to OPEN" in said
    assert "REJECTED" not in said                                     # a project's wording of a known code: nothing to review
    assert q(owner, f"SELECT code, behaviour_code FROM code_master WHERE project_id = :p AND category IN {LISTS} ORDER BY 1",
             p=ed["p"]) == [("DECLINED", "ANSWER"), ("REJECTED", "NOT_AN_ANSWER"), ("SIGNED", "OPEN")]
    x(owner, "UPDATE code_master SET behaviour_code = 'NOT_AN_ANSWER' WHERE project_id = :p AND code = 'DECLINED'", p=ed["p"])
    command.downgrade(_cfg(), "0091")
    assert f"{ed['p']}:SOLUTION_STATUS:DECLINED was NOT_AN_ANSWER" in capsys.readouterr().out


def test_a_baseline_frozen_before_is_untouched_and_still_verifies(client, ed, owner, monkeypatch):
    at_spec_7(monkeypatch)
    scope(client, ed)
    b = freeze(client, ed)["baseline"]
    frozen = "SELECT content_digest, hash_spec_version FROM baseline WHERE baseline_id = :b"
    before = q(owner, frozen, b=b["baseline_id"])
    command.downgrade(_cfg(), "0088")
    command.upgrade(_cfg(), "head")
    assert q(owner, frozen, b=b["baseline_id"]) == before
    r = client.get(f"/api/v1/baselines/{b['baseline_id']}", headers=ed["h"]).json()
    assert r["intact"] is True and r["awaiting_signoff"] is True
