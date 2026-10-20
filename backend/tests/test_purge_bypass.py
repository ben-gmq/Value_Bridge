"""Slice 16 step 8 — the scoped purge bypass (migration 0074; slice16_schema §4, §12.4; spec §17 R1; AR-4 Q-75).

Grade 1: a wrong predicate destroys another client's frozen record. Proven as the owner, from the strongest position
the bypass grants (an approved request, the 24 h waived by a re-purge link, the setting naming the project), that it
lends DELETE — never UPDATE — to that one project's frozen rows and nothing else; and that each of its conditions,
taken away alone, refuses. Every statement runs in a transaction that is rolled back.

Not proven here: an open DELETE_ARCHIVE lending nothing (it needs an executed ARCHIVE, which needs the purge script —
step 10 proves it there)."""
import pytest
from sqlalchemy import create_engine, text

from models.baseline import SHADOWED
from tests.conftest import OWNER_URL
from tests.test_baseline import bid, freeze, owner_exec, scope
from tests.test_foundation import APP_URL
from tests.test_purge_requests import admins, approve, codes, req  # noqa: F401 — admins is a fixture
from tests.test_scope_api import ed  # noqa: F401 — ed is a fixture


def try_as(url, setting, *stmts, **params):
    """Run `stmts` in one transaction with `vb.purge_project_id` set (or not), then roll back. Returns the last
    statement's rowcount, or raises its error."""
    eng = create_engine(url)
    try:
        with eng.connect() as c:
            tx = c.begin()
            try:
                if setting is not None:
                    c.execute(text("SELECT set_config('vb.purge_project_id', :p, true)"), {"p": str(setting)})
                n = None
                for s in stmts:
                    n = c.execute(text(s), params).rowcount
                return n
            finally:
                tx.rollback()
    finally:
        eng.dispose()


@pytest.fixture
def two(client, world, ed, admins):
    """A frozen baseline in `ed`'s project and one in another project; a DELETE request on `ed`'s project, approved,
    and (for the strongest position) a re-purge link that waives the 24 h."""
    scope(client, ed)
    mine = bid(freeze(client, ed))
    other = bid(freeze(client, ed, project=world["p_sales"], headers=world["admin"]))
    c = codes(client, world, ed["p"])
    pp = approve(client, admins["b"], req(client, admins["a"], ed["p"], c), c)
    return {"p": ed["p"], "mine": mine, "other": other, "pp": pp, "c": c}


def _waive(pp):
    owner_exec(f"UPDATE project_purge SET repurge_of_purge_id = 999999, repurge_tombstone_at = now() "
               f"WHERE project_purge_id = {pp['project_purge_id']}")


SHADOW = "baseline_bfc_node"
EVERYWHERE = "baseline_project_component"    # a frozen project always has these rows


def test_inside_the_purge_its_project_frozen_rows_delete_and_nothing_else(two):
    _waive(two["pp"])
    n = try_as(OWNER_URL, two["p"], f"DELETE FROM {SHADOW} WHERE baseline_id = :b", b=two["mine"])
    assert n and n > 0
    assert try_as(OWNER_URL, two["p"], "DELETE FROM baseline_archive WHERE baseline_id = :b", b=two["mine"]) == 1
    # the whole baseline goes: every shadow, its archive rows, then the header
    stmts = [f"DELETE FROM baseline_{t} WHERE baseline_id = :b" for t in SHADOWED]
    assert try_as(OWNER_URL, two["p"], *stmts, "DELETE FROM baseline_archive WHERE baseline_id = :b",
                  "DELETE FROM baseline WHERE baseline_id = :b", b=two["mine"]) == 1
    # another project's rows raise, even with the setting set and a valid request open
    with pytest.raises(Exception, match="DELETE on baseline_project_component is not allowed"):
        try_as(OWNER_URL, two["p"], f"DELETE FROM {EVERYWHERE} WHERE baseline_id = :b", b=two["other"])
    with pytest.raises(Exception, match="an archive record goes only with its baseline"):
        try_as(OWNER_URL, two["p"], "DELETE FROM baseline_archive WHERE baseline_id = :b", b=two["other"])
    with pytest.raises(Exception, match="a baseline is never removed"):
        try_as(OWNER_URL, two["p"], "DELETE FROM baseline WHERE baseline_id = :b", b=two["other"])
    # a wrong WHERE that reaches both projects raises rather than deleting either
    with pytest.raises(Exception, match="is not allowed"):
        try_as(OWNER_URL, two["p"], f"DELETE FROM {EVERYWHERE}")


def test_no_role_ever_updates_a_frozen_row_inside_the_purge(two):
    _waive(two["pp"])
    with pytest.raises(Exception, match="UPDATE on baseline_bfc_node is not allowed"):
        try_as(OWNER_URL, two["p"], f"UPDATE {SHADOW} SET baseline_id = baseline_id WHERE baseline_id = :b",
               b=two["mine"])
    with pytest.raises(Exception, match="frozen baseline column cannot change"):
        try_as(OWNER_URL, two["p"], "UPDATE baseline SET note = 'x' WHERE baseline_id = :b", b=two["mine"])
    owner_exec(f"INSERT INTO audit_event (event_type, project_id) VALUES ('ITEM_UPDATED', {two['p']})")  # sara L5
    with pytest.raises(Exception, match="UPDATE on audit_event is not allowed"):               # 0075
        try_as(OWNER_URL, two["p"], "UPDATE audit_event SET detail = detail WHERE project_id = :b", b=two["p"])


def test_each_condition_taken_away_alone_refuses(client, world, two):
    stmt = f"DELETE FROM {SHADOW} WHERE baseline_id = :b"
    with pytest.raises(Exception, match="is not allowed"):                    # approved under 24 h, no re-purge
        try_as(OWNER_URL, two["p"], stmt, b=two["mine"])
    _waive(two["pp"])
    with pytest.raises(Exception, match="is not allowed"):                    # no setting
        try_as(OWNER_URL, None, stmt, b=two["mine"])
    with pytest.raises(Exception, match="is not allowed"):                    # the setting names another project
        try_as(OWNER_URL, world["p_sales"], stmt, b=two["mine"])
    with pytest.raises(Exception, match="permission denied"):                 # the app role
        try_as(APP_URL, two["p"], stmt, b=two["mine"])
    r = client.post(f"/api/v1/purge-requests/{two['pp']['project_purge_id']}/cancel", headers=world["admin"],
                    json={"row_version": client.get("/api/v1/purge-requests", headers=world["admin"]).json()[0]
                          ["row_version"]})
    assert r.status_code == 200, r.text
    with pytest.raises(Exception, match="is not allowed"):                    # the request cancelled
        try_as(OWNER_URL, two["p"], stmt, b=two["mine"])


def test_an_unapproved_request_lends_nothing_even_with_the_24_h_waived(client, world, ed, admins):
    """sara M1: with the re-purge link set, the second admin's approval is the only thing left standing."""
    scope(client, ed)
    mine = bid(freeze(client, ed))
    pp = req(client, admins["a"], ed["p"], codes(client, world, ed["p"]))
    _waive(pp)
    with pytest.raises(Exception, match="is not allowed"):
        try_as(OWNER_URL, ed["p"], f"DELETE FROM {SHADOW} WHERE baseline_id = :b", b=mine)
    with pytest.raises(Exception, match="only inside an approved ARCHIVE or DELETE"):
        try_as(OWNER_URL, ed["p"], "INSERT INTO project_purge_key (project_purge_id, key_name) VALUES (:i, 'k')",
               i=pp["project_purge_id"])


def test_an_approval_25_hours_old_lends_without_any_waiver(two):
    """The plain path: no re-purge link, the approval backdated (the request guard set aside for that one statement,
    which only the owner can do — a test-only move)."""
    owner_exec("ALTER TABLE project_purge DISABLE TRIGGER trg_project_purge_guard; "
               f"UPDATE project_purge SET approved_at = now() - interval '25 hours' "
               f"WHERE project_purge_id = {two['pp']['project_purge_id']}; "
               "ALTER TABLE project_purge ENABLE TRIGGER trg_project_purge_guard")
    assert try_as(OWNER_URL, two["p"], f"DELETE FROM {SHADOW} WHERE baseline_id = :b", b=two["mine"]) > 0


def test_an_archive_lends_nothing_until_its_project_file_is_recorded(client, world, ed, admins, monkeypatch):
    from datetime import date, timedelta
    from services import purge
    monkeypatch.setattr(purge, "due_on", lambda closed_on: date.today() - timedelta(days=1))
    scope(client, ed)
    mine = bid(freeze(client, ed))
    rv = client.get(f"/api/v1/projects/{ed['p']}", headers=world["admin"]).json()["row_version"]
    assert client.patch(f"/api/v1/projects/{ed['p']}", headers=world["admin"],
                        json={"status_code": "CLOSED", "row_version": rv}).status_code == 200
    c = codes(client, world, ed["p"])
    pp = approve(client, admins["b"], req(client, admins["a"], ed["p"], c, kind="ARCHIVE"), c)
    _waive(pp)
    stmt = f"DELETE FROM {SHADOW} WHERE baseline_id = :b"
    with pytest.raises(Exception, match="is not allowed"):
        try_as(OWNER_URL, ed["p"], stmt, b=mine)
    owner_exec(f"UPDATE project_purge SET archive_object_name = 'i/{ed['p']}/project-1.json.enc', "
               f"archive_sha256 = repeat('a', 64), archive_byte_size = 10, archive_key_ref = 'k@1' "
               f"WHERE project_purge_id = {pp['project_purge_id']}")
    assert try_as(OWNER_URL, ed["p"], stmt, b=mine) > 0


def test_keys_are_recorded_only_inside_the_purge_of_their_project(two):
    _waive(two["pp"])
    ins = "INSERT INTO project_purge_key (project_purge_id, key_name) VALUES (:i, 'vb-t-proj-1')"
    with pytest.raises(Exception, match="only inside the purge of their project"):
        try_as(OWNER_URL, None, ins, i=two["pp"]["project_purge_id"])
    assert try_as(OWNER_URL, two["p"], ins, i=two["pp"]["project_purge_id"]) == 1


def test_every_frozen_table_asks_the_purge_and_the_old_function_guards_the_rest():
    eng = create_engine(OWNER_URL)
    try:
        with eng.connect() as c:
            rows = c.execute(text(
                "SELECT c.relname, p.proname FROM pg_trigger t JOIN pg_proc p ON p.oid = t.tgfoid "
                "JOIN pg_class c ON c.oid = t.tgrelid WHERE NOT t.tgisinternal "
                "AND p.proname IN ('fn_reject_modification', 'fn_reject_modification_purgeable')")).all()
    finally:
        eng.dispose()
    purgeable = {t for t, f in rows if f == "fn_reject_modification_purgeable"}
    assert purgeable == {f"baseline_{t}" for t in SHADOWED}
    assert {t for t, f in rows if f == "fn_reject_modification"} == set()      # audit_event moved in 0075


def test_inside_the_purge_a_wrong_where_on_any_table_raises(world, two):
    """design-auditor D1: with the setting set, a DELETE reaching a global code or another project's row raises,
    on the live tables as on the frozen ones."""
    _waive(two["pp"])
    with pytest.raises(Exception, match="DELETE on code_master is outside the purge"):
        try_as(OWNER_URL, two["p"], "DELETE FROM code_master WHERE project_id IS NULL")
    with pytest.raises(Exception, match="DELETE on project is outside the purge"):
        try_as(OWNER_URL, two["p"], "DELETE FROM project WHERE project_id = :o", o=world["p_sales"])


def test_half_a_purge_never_commits(two):
    """design-auditor P1: frozen rows deleted under the setting, the project still there — the commit refuses."""
    _waive(two["pp"])
    with pytest.raises(Exception, match="its purge did not finish"):
        owner_exec(f"SELECT set_config('vb.purge_project_id', '{two['p']}', true); "
                   f"DELETE FROM {SHADOW} WHERE baseline_id = {two['mine']}")
    assert try_as(OWNER_URL, None, f"SELECT 1 FROM {SHADOW} WHERE baseline_id = :b", b=two["mine"]) > 0


def test_a_re_purge_link_needs_a_removal_after_the_project_was_created(world, client, two, admins):
    """design-auditor P2: a reused project id cannot waive the 24 h."""
    i = two["pp"]["project_purge_id"]
    with pytest.raises(Exception, match="ck_pp_repurge_pair|happened after it was created"):   # the link alone
        owner_exec(f"UPDATE project_purge SET repurge_of_purge_id = 999999 WHERE project_purge_id = {i}")
    with pytest.raises(Exception, match="happened after it was created"):
        owner_exec(f"UPDATE project_purge SET repurge_of_purge_id = 999999, "
                   f"repurge_tombstone_at = now() - interval '10 years' WHERE project_purge_id = {i}")
    c = codes(client, world, world["p_sales"])
    other = req(client, admins["a"], world["p_sales"], c)
    with pytest.raises(Exception, match="happened after it was created"):
        owner_exec(f"UPDATE project_purge SET repurge_of_purge_id = {other['project_purge_id']}, "
                   f"repurge_tombstone_at = now() WHERE project_purge_id = {i}")
    _waive(two["pp"])
    with pytest.raises(Exception, match="happened after it was created|set once"):
        owner_exec(f"UPDATE project_purge SET repurge_tombstone_at = now() WHERE project_purge_id = {i}")


def test_every_project_table_carries_the_scope_and_finish_triggers():
    eng = create_engine(OWNER_URL)
    try:
        with eng.connect() as c:
            have = c.execute(text("SELECT c.relname, t.tgname FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid "
                                  "WHERE t.tgname IN ('trg_purge_scope', 'trg_purge_must_finish')")).all()
            with_pid = set(c.execute(text(
                "SELECT c.table_name FROM information_schema.columns c JOIN information_schema.tables t "
                "USING (table_schema, table_name) WHERE c.table_schema = 'public' AND c.column_name = 'project_id' "
                "AND t.table_type = 'BASE TABLE'")).scalars())
    finally:
        eng.dispose()
    shadows = {f"baseline_{t}" for t in SHADOWED}
    assert {t for t, g in have if g == "trg_purge_scope"} == with_pid - shadows - {"project_purge"}
    assert {t for t, g in have if g == "trg_purge_must_finish"} == (with_pid | shadows) - {"project_purge"}
