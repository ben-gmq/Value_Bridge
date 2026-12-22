"""SB-5: the database guards of VB-005 B7, B8 and B13 (migrations 0089–0091) and the report meanings of B15 (0092).
Grade 1 — the audit trail and the rate card are what a dispute is settled with, and a wrong "rejected" or "agreed" moves
effort and coverage figures a client sees. Every guard is proven at the database.

0089 and 0090 stand aside on a test database, so their real behaviour is proven with fn_is_test_database() made false
inside a transaction that is rolled back (as test_admin_grant_record does for fn_backdating_allowed)."""
import re
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path
from threading import Thread

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import DBAPIError

from database import SessionLocal, engine as app_engine
from models import CodeMaster, Solution
from models.shared import BR_STATUS_BEHAVIOURS, INTERFACE_PATTERN_BEHAVIOURS, SOLUTION_STATUS_BEHAVIOURS
from seeds.seed_code_master import LIBRARY
from services import code_lists, reports
from tests.conftest import OWNER_URL
from tests.test_code_lists import add_company, add_project, cl, code_id  # noqa: F401 — cl is a fixture
from tests.test_effort_api import rate
from tests.test_function_requirement_api import fr
from tests.test_interface_api import listing, put, world_
from tests.test_scope_api import API, ed  # noqa: F401 — ed is a fixture
from tests.test_solution_api import link, links, sol, two_brs

PERMANENT = ("project_purge", "project_purge_key", "platform_admin_grant", "vb_instance_setting_log", "audit_event",
             "vb_instance", "baseline_archive")                                      # the last two by 0093 (SB-11)
OLD_EVENT = "INSERT INTO audit_event (event_type, occurred_at) VALUES ('PASSWORD_RESET', now() - interval '40 days') "


@pytest.fixture
def owner():
    eng = create_engine(OWNER_URL)
    yield eng
    eng.dispose()


@contextmanager
def as_production(owner):
    """An owner connection on which this database is not a test one; everything is rolled back."""
    with owner.connect() as c:
        tx = c.begin()
        c.execute(text("CREATE OR REPLACE FUNCTION public.fn_is_test_database() RETURNS boolean LANGUAGE sql STABLE "
                       "SET search_path = pg_catalog, public, pg_temp AS $$ SELECT false $$"))
        yield c
        tx.rollback()


def refused_on(conn, sql, **kw) -> str:
    sp = conn.begin_nested()
    with pytest.raises(DBAPIError) as e:
        conn.execute(text(sql), kw)
    sp.rollback()
    return str(e.value.orig)


# ---- B7: the time on an audit record ------------------------------------------------------------------------------
def test_an_audit_record_carries_the_databases_time_whatever_was_sent(world, owner):
    """The owner's insert too: the trigger does not ask who writes."""
    with as_production(owner) as c:
        for shift in ("- interval '40 days'", "+ interval '1 day'"):
            assert c.execute(text(OLD_EVENT.replace("- interval '40 days'", shift)
                                  + "RETURNING occurred_at = now()")).scalar_one() is True


def test_only_a_whole_test_database_name_is_exempt(world, owner):
    """A UAT or demo database may hold real data, so it is protected like production (narrower than 0076's test)."""
    with owner.connect() as c:
        body = c.execute(text("SELECT prosrc FROM pg_proc WHERE proname = 'fn_is_test_database'")).scalar_one()
    pattern = re.search(r"~ '([^']+)'", body).group(1)
    for name in ("vb_test_db", "vb_s1_test_db", "vb_s1_test_db_gw5"):
        assert re.search(pattern, name), name
    for name in ("vb_db", "vb_uat_db", "vb_demo_db", "vb_latest_db", "vb_test_db_old", "prod_test_db"):
        assert not re.search(pattern, name), name


# ---- B8: permanent records cannot be emptied ----------------------------------------------------------------------
def test_no_permanent_record_can_be_emptied_directly_or_through_a_parent(world, owner):
    with as_production(owner) as c:
        for table in PERMANENT:
            assert f"{table} is a permanent record" in refused_on(c, f"TRUNCATE {table} CASCADE")
        assert "is a permanent record" in refused_on(c, "TRUNCATE app_user CASCADE")          # the accident B8 names
        assert "is a permanent record" in refused_on(c, "TRUNCATE project CASCADE")
        assert "is a permanent record" in refused_on(c, "TRUNCATE baseline CASCADE")
        assert c.execute(text("SELECT count(*) FROM audit_event")).scalar_one() > 0


def test_a_shared_installation_cannot_be_emptied_and_stamped_again_as_single_owner(world, owner):
    """SB-11: the way round 0079's "a shared installation stays shared" that TRUNCATE left open."""
    with as_production(owner) as c:
        c.execute(text("SELECT set_config('vb.operator', 'Test', true)"))
        if not c.execute(text("SELECT count(*) FROM vb_instance")).scalar_one():
            c.execute(text("INSERT INTO vb_instance (instance_id) VALUES ('sb-eleven')"))
        c.execute(text("UPDATE vb_instance SET installation_kind = 'SHARED'"))
        assert "vb_instance is a permanent record" in refused_on(c, "TRUNCATE vb_instance")
        assert "DELETE on vb_instance is not allowed" in refused_on(c, "DELETE FROM vb_instance")
        assert "stays shared" in refused_on(c, "UPDATE vb_instance SET installation_kind = 'LOCAL_SINGLE_OWNER'")


# ---- B13: a rate keeps what it prices -----------------------------------------------------------------------------
def _cell(c, p, fr_type="FORM", size="SIMPLE"):
    return c.execute(text(
        "SELECT r.effort_rate_id FROM effort_rate r JOIN code_master t ON t.code_id = r.fr_type_code_id "
        "JOIN code_master s ON s.code_id = r.complexity_code_id WHERE r.project_id = :p AND t.code = :t AND s.code = :s"),
        {"p": p, "t": fr_type, "s": size}).scalar_one()


@pytest.mark.parametrize("eng", ["app", "owner"])
def test_a_rate_cannot_move_to_another_type_or_size(world, owner, eng):
    p = world["p_solo"]
    with (app_engine if eng == "app" else owner).connect() as c:
        cell = _cell(c, p)
        for col, category, code in (("fr_type_code_id", "FR_TYPE", "REPORT"), ("complexity_code_id", "FR_COMPLEXITY", "COMPLEX")):
            msg = refused_on(c, f"UPDATE effort_rate SET {col} = (SELECT code_id FROM code_master WHERE category = :k "
                                "AND code = :c AND project_id IS NULL), row_version = row_version + 1, "
                                "change_rationale = 'x' WHERE effort_rate_id = :i", k=category, c=code, i=cell)
            assert "keeps its FR type and size" in msg
        c.rollback()


def test_a_rate_cannot_take_another_projects_wording_or_project(client, cl, owner):
    """The re-point is allowed only to this project's or the company's row of the same code."""
    add_project(client, cl, "FR_TYPE", "FORM", "Screen")                                      # SOLO's own FORM
    with owner.connect() as c:
        other = _cell(c, cl["p_beta"])
        assert "keeps its FR type and size" in refused_on(
            c, "UPDATE effort_rate SET fr_type_code_id = (SELECT code_id FROM code_master WHERE category = 'FR_TYPE' "
               "AND code = 'FORM' AND project_id = :p) WHERE effort_rate_id = :i", p=cl["p"], i=other)
        assert "never moves to another project" in refused_on(
            c, "UPDATE effort_rate SET project_id = :p WHERE effort_rate_id = :i", p=cl["p"], i=other)
        c.rollback()


def test_the_app_updates_only_the_rate_columns_it_writes(world, db):
    cols = set(db.execute(text("SELECT column_name FROM information_schema.column_privileges WHERE grantee = 'vb_app' "
                               "AND table_name = 'effort_rate' AND privilege_type = 'UPDATE'")).scalars())
    assert cols == {"standard_days", "change_rationale", "fr_type_code_id", "complexity_code_id", "row_version",
                    "updated_by", "is_active", "deleted_at", "deleted_by"}


# ---- B15: reports read the meaning --------------------------------------------------------------------------------
def test_a_new_status_that_is_not_an_answer_leaves_every_report_as_rejected_does(client, cl, db):
    """The fault B15 names: before, a company's own DECLINED status still counted as an answer and in the headline."""
    add_company(client, cl, "SOLUTION_STATUS", "DECLINED", "Declined", expect=422)               # a meaning is required
    add_company(client, cl, "SOLUTION_STATUS", "DECLINED", "Declined", behaviour_code="AGREED", expect=422)
    add_company(client, cl, "SOLUTION_STATUS", "DECLINED", "Declined", behaviour_code="NOT_AN_ANSWER")
    e = {**cl, "h": cl["admin"], "rv": cl["admin"]}
    br, _, _ = two_brs(client, e)
    s = sol(client, e, "Order portal", "TECHNOLOGY")
    assert link(client, e, br["br_id"], s["solution_id"]).json()["is_rejected"] is False
    f = fr(client, e, "Order form", "FORM", solution_id=s["solution_id"])
    assert rate(client, e, f, "COMPLEX").status_code == 200

    def figures():
        db.expire_all()
        eff = client.get(f"{API}/projects/{e['p']}/effort-summary", headers=e["h"]).json()
        cov = {ln["code"]: ln["rows"] for ln in reports.coverage(db, e["p"])["lines"]}
        m = reports.solution_matrix(db, e["p"])
        return (Decimal(eff["total_days"]), eff["rejected"]["count"], br["br_id"] in [r["br_id"] for r in cov["br_without_solution"]],
                len(cov["fr_rejected_tag"]), m["live_count"], m["rejected_count"],
                client.get(f"{API}/projects/{e['p']}/scope-summary", headers=e["h"]).json()["totals"]["with_solution"])

    assert figures() == (Decimal(8), 0, False, 0, 1, 0, 1)
    r = client.patch(f"{API}/solutions/{s['solution_id']}", headers=e["h"],
                     json={"row_version": s["row_version"], "status_code": "DECLINED"})
    assert r.status_code == 200, r.text
    assert figures() == (Decimal(0), 1, True, 1, 0, 1, 0)
    assert links(client, e, br["br_id"])[0]["is_rejected"] is True


def test_a_projects_own_agreed_status_counts_as_confirmed(client, cl):
    e = {**cl, "h": cl["admin"]}
    add_project(client, cl, "BR_STATUS", "SIGNED", "Signed by client", behaviour_code="AGREED")
    add_project(client, cl, "BR_STATUS", "PARKED", "Parked", behaviour_code="OPEN")
    a, b, _ = two_brs(client, e)

    def confirmed():
        return client.get(f"{API}/projects/{e['p']}/scope-summary", headers=e["h"]).json()["totals"]["confirmed"]

    def status(br, code):
        r = client.patch(f"{API}/business-requirements/{br['br_id']}", headers=e["h"],
                         json={"row_version": br["row_version"], "status_code": code})
        assert r.status_code == 200, r.text

    assert confirmed() == 0
    status(b, "PARKED")
    assert confirmed() == 0
    status(a, "SIGNED")
    assert confirmed() == 1


def test_a_projects_own_two_way_pattern_matches_either_way_round(client, cl):
    e = {**cl, "h": cl["admin"], "rv": cl["admin"]}
    add_project(client, cl, "INTERFACE_PATTERN", "SYNC", "Keep in step", behaviour_code="TWO_WAY")
    erp, crm, order, _, f = world_(client, e)
    r = put(client, e, f, erp, crm, [order], pattern_code="PUSH", method_code="API")
    assert r.status_code == 200, r.text
    back = {"source": crm["application_id"], "target": erp["application_id"]}
    assert listing(client, e, **back)["rows"] == []
    r = put(client, e, f, erp, crm, [order], pattern_code="SYNC", method_code="API", row_version=r.json()["row_version"])
    assert r.status_code == 200, r.text
    assert [x["interface_number"] for x in listing(client, e, **back)["rows"]] == [f["fr_number"]]


def test_the_codes_the_app_writes_keep_their_meaning(client, cl):
    """PROPOSED, REJECTED and the four requirement statuses are written by value, so their behaviour is fixed."""
    items = {(c["category"], i["code"]): i["company"] for c in client.get(f"{API}/code-lists", headers=cl["admin"]).json()
             for i in c["codes"]}
    for key, other in ((("SOLUTION_STATUS", "REJECTED"), "ANSWER"), (("SOLUTION_STATUS", "PROPOSED"), "NOT_AN_ANSWER"),
                       (("BR_STATUS", "CONFIRMED"), "OPEN"), (("BR_STATUS", "DRAFT"), "AGREED")):
        r = client.patch(f"{API}/code-master/{items[key]['code_id']}", headers=cl["admin"],
                         json={"row_version": items[key]["row_version"], "behaviour_code": other})
        assert r.status_code == 409 and "behaviour is fixed" in r.json()["detail"], r.text


def test_a_meaning_is_fixed_while_even_a_retired_solution_holds_it(client, cl):
    """apple L5: rows here carry no copy, so a retired solution would come back with the changed meaning."""
    e = {**cl, "h": cl["admin"]}
    new = add_company(client, cl, "SOLUTION_STATUS", "PAUSED", "Paused", behaviour_code="ANSWER")
    s = sol(client, e)
    s = client.patch(f"{API}/solutions/{s['solution_id']}", headers=e["h"],
                     json={"row_version": s["row_version"], "status_code": "PAUSED"}).json()
    r = client.delete(f"{API}/solutions/{s['solution_id']}", headers=e["h"], params={"row_version": s["row_version"]})
    assert r.status_code in (200, 204), r.text
    r = client.patch(f"{API}/code-master/{new['code_id']}", headers=cl["admin"],
                     json={"row_version": new["row_version"], "behaviour_code": "NOT_AN_ANSWER"})
    assert r.status_code == 409 and "in use" in r.json()["detail"], r.text


def test_a_save_that_holds_the_status_finishes_before_its_meaning_can_change(client, cl, db):
    """apple L5: the change waits for an open save on the status, then sees it and is refused."""
    new = add_company(client, cl, "SOLUTION_STATUS", "PAUSED", "Paused", behaviour_code="ANSWER")
    s = sol(client, {**cl, "h": cl["admin"]})
    out = {}
    with SessionLocal() as saving:
        saving.get(Solution, s["solution_id"]).status_code_id = new["code_id"]
        saving.flush()                                                           # not committed: the FK holds the code row

        def change():
            r = client.patch(f"{API}/code-master/{new['code_id']}", headers=cl["admin"],
                             json={"row_version": new["row_version"], "behaviour_code": "NOT_AN_ANSWER"})
            out["status"] = r.status_code
        th = Thread(target=change)
        th.start()
        th.join(1.0)
        assert th.is_alive(), "the change did not wait for the save"
        saving.commit()
        th.join(10)
    assert out["status"] == 409


def test_a_projects_own_wording_and_a_change_of_meaning_cannot_cross(client, cl):
    """sara L3: a wording being saved holds the company row, so the change waits, sees the wording and is refused."""
    new = add_company(client, cl, "SOLUTION_STATUS", "PAUSED", "Paused", behaviour_code="ANSWER")
    out = {}
    with SessionLocal() as saving:
        saving.scalar(select(CodeMaster).where(CodeMaster.code_id == new["code_id"]).with_for_update(read=True))
        saving.add(CodeMaster(project_id=cl["p"], category="SOLUTION_STATUS", code="PAUSED", label="Waiting",
                              behaviour_code="ANSWER", sort_order=1))
        saving.flush()

        def change():
            r = client.patch(f"{API}/code-master/{new['code_id']}", headers=cl["admin"],
                             json={"row_version": new["row_version"], "behaviour_code": "NOT_AN_ANSWER"})
            out["r"] = r.status_code, r.json()["detail"]
        th = Thread(target=change)
        th.start()
        th.join(1.0)
        assert th.is_alive(), "the change did not wait for the wording"
        saving.commit()
        th.join(10)
    assert out["r"][0] == 409 and "Projects have renamed" in out["r"][1]


def test_a_project_cannot_word_a_code_while_its_meaning_changes(client, cl, db):
    """The other order: the wording waits for the change and copies the new meaning, never the old one."""
    new = add_company(client, cl, "SOLUTION_STATUS", "PAUSED", "Paused", behaviour_code="ANSWER")
    with SessionLocal() as changing:
        changing.scalar(select(CodeMaster).where(CodeMaster.code_id == new["code_id"]).with_for_update())\
            .behaviour_code = "NOT_AN_ANSWER"
        changing.flush()
        th = Thread(target=lambda: add_project(client, cl, "SOLUTION_STATUS", "PAUSED", "Waiting"))
        th.start()
        th.join(1.0)
        assert th.is_alive(), "the wording did not wait for the change"
        changing.commit()
        th.join(10)
    assert db.scalar(select(CodeMaster.behaviour_code).where(CodeMaster.project_id == cl["p"], CodeMaster.code == "PAUSED",
                                                             CodeMaster.category == "SOLUTION_STATUS")) == "NOT_AN_ANSWER"


ROOT = Path(__file__).resolve().parents[2]
VOCAB = {"SOLUTION_STATUS": SOLUTION_STATUS_BEHAVIOURS, "BR_STATUS": BR_STATUS_BEHAVIOURS,
         "INTERFACE_PATTERN": INTERFACE_PATTERN_BEHAVIOURS}


def test_the_three_lists_are_declared_everywhere_the_same(world, db):
    """The model, the service, the seed, the database's CHECK and the code-list screen name the same behaviours."""
    assert code_lists.READ_BY_JOIN == set(VOCAB) and set(VOCAB) <= code_lists.BEHAVIOUR_CATEGORIES
    page = (ROOT / "frontend/src/features/settings/CodeListsPage.jsx").read_text(encoding="utf-8")
    checks = " ".join(db.scalars(text("SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE contype = 'c' "
                                      "AND conrelid = 'code_master'::regclass")))
    for category, words in VOCAB.items():
        seeded = {row[2] for cat, _, rows in LIBRARY if cat == category for row in rows}
        assert seeded == set(words), category
        assert tuple(re.findall(r"'(\w+)'", re.search(rf"{category}: \[([^\]]+)\]", page).group(1))) == words
        check = re.search(rf"\(category\)::text <> '{category}'::text\) OR (.*?)\]", checks).group(1)
        assert set(re.findall(r"'(\w+)'", check)) == set(words), check


def test_no_code_decides_rejected_agreed_or_two_way_by_a_literal():
    """Law 5 (SB-5): the readers ask Solution.is_rejected, BusinessRequirement.is_agreed or the behaviour."""
    compare = re.compile(r"(?:status_code|pattern_code|\.code)\W{0,4}(?:===?|!==?|in|not in|in_)\W{1,3}"
                         r"[^#\n]*?['\"](?:REJECTED|CONFIRMED|BASELINED|BIDIRECTIONAL)['\"]")
    assert compare.search('if s.status_code == "REJECTED":') and compare.search("row.status_code === 'REJECTED' ?")
    files = [*(ROOT / "backend/services").rglob("*.py"), *(ROOT / "frontend/src").rglob("*.js*")]
    found = [f"{f.name}: {ln.strip()[:120]}" for f in files for ln in f.read_text(encoding="utf-8").splitlines()
             if compare.search(ln) and "IMPORT_STATUS" not in ln]           # its REJECTED is another list
    assert found == []
