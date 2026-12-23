"""The systems a business requirement names, the verdict on each, "no system needed", and a function requirement's own
system (UF-3, UF-4; migrations 0095-0097). Grade 1 for the freeze (a signed baseline must not change) and for the rules
the database holds alone; grade 2 for the messages.

Deliberately uncovered: two editors racing on one requirement for real (the lock order is reasoned; the database guard
is proven directly instead)."""
import pytest
from alembic import command
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import DBAPIError

from models import SHADOW_TABLES, AuditEvent, Baseline
from config import get_settings
from services import archive, baseline, consistency, freeze_set
from tests.conftest import OWNER_URL
from tests.test_application_api import app, retire_app
from tests.test_application_api import patch as patch_app
from tests.test_archive import arch, ids, rows as archive_rows  # noqa: F401 — arch is a fixture
from tests.test_baseline import bid, changes, diff, freeze, scope
from tests.test_components import switch
from tests.test_function_requirement_api import fr
from tests.test_function_requirement_api import patch as patch_fr
from tests.test_migration_0053 import _cfg, owner, q, x  # noqa: F401 — owner is a fixture
from tests.test_migration_0087_0088 import at_spec_7
from tests.test_process_volume import freeze_at_spec
from tests.test_scope_api import API, ed  # noqa: F401 — ed is a fixture
from tests.test_solution_api import two_brs
from tests.test_step_retire import restore, retire


def name(client, ed, br, a, fit="NOT_JUDGED", reason=None, headers=None, expect=201):
    r = client.post(f"{API}/business-requirements/{br['br_id']}/applications", headers=headers or ed["h"],
                    json={"application_id": a["application_id"], "fit_code": fit, "fit_reason": reason})
    assert r.status_code == expect, r.text
    return r.json()


def judge(client, ed, row, expect=200, **body):
    r = client.patch(f"{API}/business-requirements/{row['br_id']}/applications/{row['br_application_id']}",
                     headers=ed["h"], json={"row_version": row["row_version"], **body})
    assert r.status_code == expect, r.text
    return r.json()


def drop(client, ed, row, expect=200):
    r = client.delete(f"{API}/business-requirements/{row['br_id']}/applications/{row['br_application_id']}",
                      headers=ed["h"], params={"row_version": row["row_version"]})
    assert r.status_code == expect, r.text
    return r.json()


def listed(client, ed, br):
    r = client.get(f"{API}/business-requirements/{br['br_id']}/applications", headers=ed["rv"])
    assert r.status_code == 200, r.text
    return {s["application_code"]: s for s in r.json()}


def none_needed(client, ed, br, value=True, expect=200):
    cur = client.get(f"{API}/business-requirements/{br['br_id']}", headers=ed["h"]).json()
    r = client.patch(f"{API}/business-requirements/{br['br_id']}", headers=ed["h"],
                     json={"row_version": cur["row_version"], "no_system_needed": value})
    assert r.status_code == expect, r.text
    return r.json()


def link_fr(client, ed, br, f):
    r = client.post(f"{API}/business-requirements/{br['br_id']}/function-requirements", headers=ed["h"],
                    json={"fr_id": f["fr_id"]})
    assert r.status_code == 201, r.text
    return r.json()


def lines(db, ed):
    db.rollback()
    return consistency.consistency_check(ed["p"], db)


# ---- naming a system and judging it --------------------------------------------------------------------------------

def test_a_named_system_starts_not_judged_and_takes_each_verdict(client, ed, db):
    br, _, _ = two_brs(client, ed)
    row = name(client, ed, br, app(client, ed))
    assert (row["fit_code"], row["fit_behaviour"], row["warnings"]) == ("NOT_JUDGED", "NOT_JUDGED", [])
    row = judge(client, ed, row, fit_code="GAP", fit_reason="  No credit check  ")
    assert (row["fit_code"], row["fit_reason"]) == ("GAP", "No credit check")
    row = judge(client, ed, row, fit_code="FIT")                      # the reason was not sent, so it stays
    assert row["fit_reason"] == "No credit check"
    assert listed(client, ed, br)["SAP-ECC"]["fit_code"] == "FIT"
    ev = db.scalars(select(AuditEvent).where(AuditEvent.target_table == "br_application",
                                             AuditEvent.event_type == "RECORD_UPDATED")
                    .order_by(AuditEvent.audit_event_id)).all()
    assert [e.detail["previous_fit_code"] for e in ev] == ["NOT_JUDGED", "GAP"]


def test_not_used_needs_a_reason_and_keeps_it(client, ed):
    br, _, _ = two_brs(client, ed)
    a = app(client, ed)
    name(client, ed, br, a, "NOT_USED", "   ", expect=422)
    row = name(client, ed, br, a, "NOT_USED", "Too costly")
    judge(client, ed, row, expect=422, fit_reason=None)
    name(client, ed, br, a, expect=409)                                # already named


def test_a_stale_version_a_reader_an_unknown_verdict_and_another_projects_system_are_refused(client, ed, world):
    br, other, _ = two_brs(client, ed)
    a = app(client, ed)
    name(client, ed, br, a, headers=ed["rv"], expect=403)
    name(client, ed, br, a, "PERFECT", expect=400)
    row = name(client, ed, br, a)
    judge(client, ed, row, fit_code="FIT")
    judge(client, ed, row, expect=409, fit_code="GAP")                # row_version is stale now
    r = client.patch(f"{API}/business-requirements/{other['br_id']}/applications/{row['br_application_id']}",
                     headers=ed["h"], json={"row_version": 2, "fit_code": "GAP"})
    assert r.status_code == 404                                        # the other requirement's path
    foreign = app(client, ed, "ALIEN", "Alien", headers=world["admin"], project=world["p_beta"])
    name(client, ed, br, foreign, expect=404)
    fr(client, ed, application_id=foreign["application_id"], expect=404)


def test_removing_and_naming_again_restores_the_same_row(client, ed):
    br, _, _ = two_brs(client, ed)
    a = app(client, ed)
    row = name(client, ed, br, a, "GAP", "Missing")
    assert drop(client, ed, row) == {"warnings": []}
    assert listed(client, ed, br) == {}
    again = name(client, ed, br, a, "FIT")
    assert again["br_application_id"] == row["br_application_id"]
    assert (again["fit_code"], again["fit_reason"]) == ("FIT", None)


def test_an_as_is_only_system_takes_no_fit_or_gap_and_no_fr(client, ed, db):
    br, _, _ = two_brs(client, ed)
    old = app(client, ed, "OLD", "Old billing", "AS_IS")
    assert "as-is only" in name(client, ed, br, old, "FIT", expect=422)["detail"]
    row = name(client, ed, br, old)                                    # not judged, and not used, are both allowed
    judge(client, ed, row, expect=422, fit_code="GAP")
    judge(client, ed, row, fit_code="NOT_USED", fit_reason="Retiring")
    fr(client, ed, application_id=old["application_id"], expect=422)
    both = app(client, ed, "NEW", "New billing", "BOTH")
    name(client, ed, br, both, "FIT")
    f = fr(client, ed, application_id=both["application_id"])
    r = patch_app(client, ed, both, lifecycle_code="AS_IS")
    assert r.status_code == 409 and br["br_number"] in r.json()["detail"] and f["fr_number"] in r.json()["detail"]
    assert lines(db, ed)["as_is_system_in_use"] == []


def test_a_retired_or_named_system_is_guarded_both_ways(client, ed):
    br, _, _ = two_brs(client, ed)
    a, b = app(client, ed), app(client, ed, "CRM", "CRM")
    name(client, ed, br, a)
    r = retire_app(client, ed, a)
    assert r.status_code == 409 and br["br_number"] in r.json()["detail"]
    f = fr(client, ed, application_id=b["application_id"])
    r = retire_app(client, ed, b)
    assert r.status_code == 409 and f["fr_number"] in r.json()["detail"]
    patch_fr(client, ed, f, application_id=None)
    assert retire_app(client, ed, b).status_code == 204
    name(client, ed, br, b, expect=409)
    fr(client, ed, "Late", application_id=b["application_id"], expect=409)


# ---- "no system needed" --------------------------------------------------------------------------------------------

def test_no_system_needed_and_a_system_in_use_exclude_each_other(client, ed):
    br, other, _ = two_brs(client, ed)
    assert br["no_system_needed"] is False
    a, b = app(client, ed), app(client, ed, "CRM", "CRM")
    row = name(client, ed, br, a)
    name(client, ed, br, b, "NOT_USED", "Too costly")
    refused = none_needed(client, ed, br, expect=409)["detail"]
    assert "SAP-ECC" in refused and "CRM" not in refused               # names only what stands in the way
    judge(client, ed, row, fit_code="NOT_USED", fit_reason="Done by phone")
    assert none_needed(client, ed, br)["no_system_needed"] is True     # what was ruled out stays on record
    assert set(listed(client, ed, br)) == {"SAP-ECC", "CRM"}
    now = listed(client, ed, br)["CRM"]
    judge(client, ed, now, expect=409, fit_code="FIT")
    name(client, ed, br, app(client, ed, "WMS", "WMS"), expect=409)
    none_needed(client, ed, br, False)
    judge(client, ed, now, fit_code="FIT")
    assert other["br_id"] != br["br_id"]


# ---- a function requirement's system -------------------------------------------------------------------------------

def test_an_fr_names_one_system_and_an_interface_names_none(client, ed):
    a = app(client, ed)
    f = fr(client, ed, application_id=a["application_id"])
    assert f["application_id"] == a["application_id"]
    r = patch_fr(client, ed, f, fr_type_code="INTERFACE")
    assert r.status_code == 422 and "source and a target" in r.json()["detail"], r.text
    fr(client, ed, "Feed", "INTERFACE", application_id=a["application_id"], expect=422)
    r = patch_fr(client, ed, f, fr_type_code="INTERFACE", application_id=None)
    assert r.status_code == 200 and r.json()["application_id"] is None
    assert "duplicate_name" not in str(fr(client, ed, "Order entry form", application_id=a["application_id"])["warnings"])


def test_an_fr_whose_system_its_requirements_do_not_use_is_warned_never_changed(client, ed, db):
    br, other, _ = two_brs(client, ed)
    a = app(client, ed)
    f = fr(client, ed, application_id=a["application_id"])
    link_fr(client, ed, br, f)
    assert [r["fr_number"] for r in lines(db, ed)["fr_system_outside_its_brs"]] == [f["fr_number"]]
    row = name(client, ed, br, a, "GAP")
    assert row["warnings"] == [] and lines(db, ed)["fr_system_outside_its_brs"] == []
    row = judge(client, ed, row, fit_code="NOT_USED", fit_reason="Too costly")
    assert row["warnings"] == [{"code": "fr_on_unused_system", "frs": [f["fr_number"]]}]
    link_fr(client, ed, other, f)
    second = name(client, ed, other, a, "FIT")
    assert second["warnings"] == [] and lines(db, ed)["fr_on_unused_system"] == []       # one requirement uses it
    assert drop(client, ed, second)["warnings"][0]["code"] == "fr_on_unused_system"
    now = client.get(f"{API}/function-requirements/{f['fr_id']}", headers=ed["h"]).json()
    assert now["application_id"] == a["application_id"]


# ---- components, retire and restore --------------------------------------------------------------------------------

def test_with_systems_switched_off_nothing_about_systems_can_be_written(client, ed, world):
    br, other, _ = two_brs(client, ed)
    none_needed(client, ed, br)
    a = {"application_id": 1}                                           # a project with a live system cannot switch it off
    r = switch(client, world, ed["p"], ["FUNCTION_REQUIREMENT"])
    assert r.status_code == 200, r.text
    name(client, ed, br, a, expect=409)
    none_needed(client, ed, other, expect=409)
    assert none_needed(client, ed, br, False)["no_system_needed"] is False                # clearing stays possible
    fr(client, ed, application_id=a["application_id"], expect=409)
    fr(client, ed, "No system")                                        # an FR without one still saves


def test_a_step_retires_and_restores_with_its_requirements_systems(client, ed, db):
    br, _, st = two_brs(client, ed)
    a = app(client, ed)
    name(client, ed, br, a, "GAP", "Missing")
    assert retire(client, ed, st["bfc_node_id"]).status_code == 204
    r = patch_app(client, ed, a, lifecycle_code="AS_IS")               # nothing live holds it to the to-be
    assert r.status_code == 200, r.text
    r = restore(client, ed, st["bfc_node_id"])
    assert r.status_code == 409 and "SAP-ECC" in r.json()["detail"]
    assert patch_app(client, ed, a, lifecycle_code="BOTH").status_code == 200
    r = restore(client, ed, st["bfc_node_id"])
    assert r.status_code == 200, r.text
    assert (listed(client, ed, br)["SAP-ECC"]["fit_code"]) == "GAP"
    assert lines(db, ed)["as_is_system_in_use"] == []


def test_a_retired_fr_does_not_come_back_on_a_system_now_as_is_only(client, ed):
    a = app(client, ed)
    f = fr(client, ed, application_id=a["application_id"])
    url = f"{API}/function-requirements/{f['fr_id']}"
    assert client.delete(url, headers=ed["h"], params={"row_version": f["row_version"]}).status_code == 204
    assert patch_app(client, ed, a, lifecycle_code="AS_IS").status_code == 200
    r = client.patch(f"{url}/restore", headers=ed["h"])
    assert r.status_code == 409 and "SAP-ECC" in r.json()["detail"]
    assert patch_app(client, ed, a, lifecycle_code="BOTH").status_code == 200
    assert client.patch(f"{url}/restore", headers=ed["h"]).status_code == 200


# ---- what the database refuses by itself ---------------------------------------------------------------------------

def test_the_database_holds_the_rules_without_the_services(client, ed, db, world):
    br, other, _ = two_brs(client, ed)
    a, b = app(client, ed), app(client, ed, "CRM", "CRM")
    row = name(client, ed, br, a, "FIT")
    ruled_out = name(client, ed, other, a, "NOT_USED", "Too costly")
    none_needed(client, ed, other)
    f = fr(client, ed, application_id=b["application_id"])
    iface = fr(client, ed, "Feed", "INTERFACE")
    k = {"br": br["br_id"], "a": a["application_id"], "b": b["application_id"], "row": row["br_application_id"],
         "out": ruled_out["br_application_id"], "fr": f["fr_id"], "i": iface["fr_id"]}
    k["alien"] = app(client, ed, "ALIEN", "Alien", headers=world["admin"], project=world["p_beta"])["application_id"]
    verdict = "(SELECT code_id FROM code_master WHERE category = 'BR_SYSTEM_FIT' AND code = 'FIT' AND project_id IS NULL)"
    for sql, guard in (
            ("UPDATE business_requirement SET no_system_needed = true WHERE br_id = :br", "fk_brapp_br_needs_system"),
            (f"UPDATE br_application SET fit_code_id = {verdict}, fit_behaviour = 'FIT' WHERE br_application_id = :out",
             "fk_brapp_br_needs_system"),
            ("UPDATE br_application SET fit_behaviour = 'GAP' WHERE br_application_id = :row", "fk_brapp_fit"),
            ("UPDATE br_application SET fit_reason = NULL WHERE br_application_id = :out", "ck_brapp_not_used_reason"),
            ("UPDATE br_application SET fit_reason = ' ' WHERE br_application_id = :row", "ck_brapp_reason_not_blank"),
            ("UPDATE application SET is_active = false, deleted_at = now() WHERE application_id = :a",
             "fk_brapp_application_live"),
            ("UPDATE application SET is_active = false, deleted_at = now() WHERE application_id = :b",
             "fk_fr_application_live"),
            ("UPDATE function_requirement SET application_id = :b WHERE fr_id = :i", "ck_fr_interface_no_application"),
            ("UPDATE business_requirement SET is_active = false, deleted_at = now() WHERE br_id = :br", "fk_brapp_br_live"),
            ("UPDATE br_application SET application_id = :alien WHERE br_application_id = :row", '"fk_brapp_application"'),
            ("UPDATE function_requirement SET application_id = :alien WHERE fr_id = :fr", '"fk_fr_application"'),
            ("DELETE FROM br_application WHERE br_application_id = :row", "permission denied")):
        db.rollback()
        with pytest.raises(DBAPIError, match=guard):
            db.execute(text(sql), {n: v for n, v in k.items() if f":{n}" in sql})
    db.rollback()


# ---- the freeze ----------------------------------------------------------------------------------------------------

def test_a_freeze_holds_the_systems_and_the_next_one_names_what_changed(client, ed, db, arch):  # noqa: F811
    s = scope(client, ed)
    a = app(client, ed)
    row = name(client, ed, s["br1"], a, "GAP", "No credit check")
    none_needed(client, ed, s["br2"])
    f = fr(client, ed, application_id=a["application_id"])
    one = bid(freeze(client, ed))
    st = SHADOW_TABLES["br_application"]
    got = db.execute(select(st).where(st.c.baseline_id == one)).mappings().all()
    assert [(r["fit_code"], r["fit_label"], r["fit_reason"]) for r in got] == [("GAP", "Gap", "No credit check")]
    br_t, fr_t = SHADOW_TABLES["business_requirement"], SHADOW_TABLES["function_requirement"]
    assert dict(db.execute(select(br_t.c.source_id, br_t.c.no_system_needed).where(br_t.c.baseline_id == one)).all()) \
        == {s["br1"]["br_id"]: False, s["br2"]["br_id"]: True}
    assert db.scalar(select(fr_t.c.application_id).where(fr_t.c.baseline_id == one)) == f["application_id"]
    db.rollback()
    store, keys = arch
    r = archive_rows(db, one)["SCOPE"]
    assert archive.verify_file(store.get(r.object_name), keys, ids(r))["ok"]
    judge(client, ed, row, fit_code="FIT")
    none_needed(client, ed, s["br2"], False)
    patch_fr(client, ed, f, application_id=None)
    d = diff(client, ed, one, bid(freeze(client, ed)))
    for e in ("br_application", "business_requirement", "function_requirement"):
        assert [c for c, _ in changes(d, e)] == ["CHANGED"], (e, d["entities"][e])
    assert baseline.verify(db, db.get(Baseline, one))


def test_frozen_systems_cannot_be_changed_or_deleted_even_by_the_owner(client, ed, owner):  # noqa: F811
    s = scope(client, ed)
    name(client, ed, s["br1"], app(client, ed), "FIT")
    freeze(client, ed)
    for sql in ("UPDATE baseline_br_application SET fit_code = 'GAP'", "DELETE FROM baseline_br_application"):
        with pytest.raises(DBAPIError):
            x(owner, sql)


# ---- the migrations ------------------------------------------------------------------------------------------------

DIGEST = ("SELECT content_digest, (SELECT string_agg(content_hash, ',' ORDER BY source_id) FROM "
          "baseline_business_requirement) FROM baseline")


def test_a_baseline_signed_before_the_change_keeps_every_hash_through_down_and_up(client, ed, db, owner,  # noqa: F811
                                                                                 monkeypatch):
    scope(client, ed)
    b = freeze_at_spec(client, ed, monkeypatch, 7)
    before = q(owner, DIGEST)
    db.rollback()
    db.close()
    command.downgrade(_cfg(), "0094")
    assert q(owner, "SELECT to_regclass('br_application') IS NULL, to_regclass('baseline_br_application') IS NULL")[0] \
        == (True, True)
    assert {r[0] for r in q(owner, "SELECT behaviour_code FROM code_master WHERE category = 'BR_SYSTEM_FIT'")} == {None}
    command.upgrade(_cfg(), "head")
    assert q(owner, DIGEST) == before
    assert {tuple(r) for r in q(owner, "SELECT code, behaviour_code FROM code_master WHERE category = 'BR_SYSTEM_FIT'")} \
        == {(c, c) for c in ("NOT_JUDGED", "FIT", "GAP", "NOT_USED")}
    assert {r[0] for r in q(owner, "SELECT no_system_needed FROM baseline_business_requirement")} == {None}
    assert baseline.verify(db, db.get(Baseline, b))
    db.rollback()
    # …and nothing reads as changed only because the columns arrived: "nobody had said" is not "false" (0095)
    d = diff(client, ed, b, bid(freeze(client, ed)))
    assert changes(d, "business_requirement") == set() and changes(d, "function_requirement") == set()


def test_archive_files_of_a_spec_7_baseline_verify_after_the_columns_arrive(client, ed, db, owner, arch,  # noqa: F811
                                                                            monkeypatch):
    """One file written before the upgrade, one still owed and written after it: both recompute (plan §9)."""
    store, keys = arch
    at_spec_7(monkeypatch)
    scope(client, ed)
    written = bid(freeze(client, ed))
    s = get_settings()
    folder = s.vb_archive_dir
    monkeypatch.setattr(s, "vb_archive_dir", "")
    owed = bid(freeze(client, ed))
    monkeypatch.setattr(s, "vb_archive_dir", folder)
    assert archive_rows(db, written)["SCOPE"].written_at and archive_rows(db, owed)["SCOPE"].written_at is None
    db.rollback()
    db.close()
    command.downgrade(_cfg(), "0094")
    command.upgrade(_cfg(), "head")
    monkeypatch.setattr(freeze_set, "CURRENT_HASH_SPEC", 8)
    monkeypatch.setattr("services.baseline.CURRENT_HASH_SPEC", 8)
    assert archive.write_pending(store, keys)["written"] == 1
    for b in (written, owed):
        r = archive_rows(db, b)["SCOPE"]
        v = archive.verify_file(store.get(r.object_name), keys, ids(r))
        assert v["ok"], v["first_mismatch"]


@pytest.mark.parametrize("make, to, why", [
    (lambda c, e, br, a: freeze(c, e), "0096", "hash spec 8"),
    (lambda c, e, br, a: fr(c, e, application_id=a["application_id"]), "0096", "name a system"),
    (lambda c, e, br, a: name(c, e, br, a), "0095", "requirement systems exist"),
    (lambda c, e, br, a: none_needed(c, e, br), "0094", "no system needed"),
], ids=["spec 8", "fr system", "br system", "no system needed"])
def test_the_downgrade_refuses_while_it_would_lose_something(client, ed, owner, make, to, why):  # noqa: F811
    s = scope(client, ed)
    make(client, ed, s["br1"], app(client, ed))
    with pytest.raises(Exception, match=why):
        command.downgrade(_cfg(), to)


def test_the_new_table_has_its_own_owner_login_free_of_delete(client, ed):
    """Law 1: the app role reads and writes br_application and can never delete from it or from its shadow."""
    eng = create_engine(OWNER_URL)
    try:
        for t in ("br_application", "baseline_br_application"):
            assert q(eng, f"SELECT has_table_privilege('vb_app', '{t}', 'SELECT'), "
                          f"has_table_privilege('vb_app', '{t}', 'DELETE')")[0] == (True, False)
    finally:
        eng.dispose()


# ---- the pages that read it (piece 2) ------------------------------------------------------------------------------

def test_the_system_page_lists_its_requirements_with_their_verdict_and_its_frs(client, ed):
    br, other, _ = two_brs(client, ed)
    a = app(client, ed)
    name(client, ed, br, a, "GAP", "No credit check")
    name(client, ed, other, a, "NOT_USED", "Too small")
    f = fr(client, ed, "Order form", "FORM", application_id=a["application_id"])
    link_fr(client, ed, br, f)
    url = f"{API}/applications/{a['application_id']}"
    rows = client.get(f"{url}/business-requirements", headers=ed["rv"]).json()
    assert [(r["br_number"], r["fit_behaviour"], r["fit_reason"]) for r in rows] == \
        [(br["br_number"], "GAP", "No credit check"), (other["br_number"], "NOT_USED", "Too small")]
    assert all(r["hier_code"] and r["node_name"] for r in rows)
    frs = client.get(f"{url}/function-requirements", headers=ed["rv"]).json()
    assert [(x["fr_number"], x["br_count"]) for x in frs] == [(f["fr_number"], 1)]
    listed_app = next(x for x in client.get(f"{API}/projects/{ed['p']}/applications", headers=ed["h"]).json()
                      if x["application_id"] == a["application_id"])
    assert (listed_app["live_br_count"], listed_app["live_fr_count"]) == (1, 1)      # ruled out is not a use


def test_a_requirements_fr_rows_carry_the_system_and_this_requirements_verdict_on_it(client, ed):
    br, other, _ = two_brs(client, ed)
    a = app(client, ed)
    name(client, ed, br, a, "FIT")
    f = fr(client, ed, "Order form", "FORM", application_id=a["application_id"])
    link_fr(client, ed, br, f)
    link_fr(client, ed, other, f)

    def row(b):
        return client.get(f"{API}/business-requirements/{b['br_id']}/function-requirements", headers=ed["h"]).json()[0]
    assert (row(br)["application_code"], row(br)["system_fit"]) == (a["application_code"], "FIT")
    assert (row(other)["application_code"], row(other)["system_fit"]) == (a["application_code"], None)
    brs = client.get(f"{API}/function-requirements/{f['fr_id']}/business-requirements", headers=ed["h"]).json()
    assert {b["br_id"]: b["system_fit"] for b in brs} == {br["br_id"]: "FIT", other["br_id"]: None}


def test_the_retire_preview_names_frs_left_on_a_system_nothing_uses(client, ed):
    br, other, step = two_brs(client, ed)
    a = app(client, ed)
    name(client, ed, br, a, "FIT")
    f = fr(client, ed, "Order form", "FORM", application_id=a["application_id"])
    alone = fr(client, ed, "Alone", "FORM", application_id=a["application_id"])
    for b, x_ in ((br, f), (other, f), (br, alone)):
        link_fr(client, ed, b, x_)

    def drift():
        r = client.get(f"{API}/bfc-nodes/{step['bfc_node_id']}/retire-preview", headers=ed["h"])
        assert r.status_code == 200, r.text
        return r.json()["system_drift"]
    assert drift() == [f["fr_number"]]                       # "Alone" keeps no requirement to disagree with
    name(client, ed, other, a)
    assert drift() == []


def test_a_comparison_shows_a_changed_system_by_its_code_and_name(client, ed):
    s = scope(client, ed)
    old, new = app(client, ed, "OLDSYS", "Old system", "BOTH"), app(client, ed, "NEWSYS", "New system")
    f = fr(client, ed, "Order form", "FORM", application_id=old["application_id"])
    link_fr(client, ed, s["br1"], f)
    v1 = freeze(client, ed)
    assert patch_fr(client, ed, client.get(f"{API}/function-requirements/{f['fr_id']}", headers=ed["h"]).json(),
                    application_id=new["application_id"]).status_code == 200
    row = next(r for r in diff(client, ed, bid(v1), "live")["entities"]["function_requirement"]["rows"]
               if r["change"] == "CHANGED")
    assert "OLDSYS" in str(row["before"]["application_id"]) and "New system" in str(row["after"]["application_id"])
