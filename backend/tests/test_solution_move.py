"""UF-3 — scripts.move_solutions: the systems of the old solutions move onto requirements and FRs, then solutions retire.

Grade 1: it runs once, on real project data, and has no undo. What a wrong run would do is what is tested: guess where only
a person can decide, leave a project half moved, lose a note, or leave a step or an FR that can never be restored.

Deliberately uncovered: a writer working while the script runs (the instructions stop the server first)."""
import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from models import (ApplicationSolution, AuditEvent, BenefitSolution, BrApplication, BrSolution, FunctionRequirement,
                    Risk, Solution, SolutionDependency, SolutionPhase)
from services import components, solution_move
from tests.br_system_rows import drop, listed, name, none_needed
from tests.test_application_api import allocate, app
from tests.test_baseline import freeze
from tests.test_benefit_api import benefit, put, reject
from tests.test_control import role
from tests.test_dfd_api import io
from tests.test_function_requirement_api import fr
from tests.test_phasing_api import depend, put_split, wave
from tests.test_purge_api import ask, owner, two  # noqa: F401 — owner and two are fixtures
from tests.test_risk_api import risk
from tests.test_scope_api import API, ed, entity  # noqa: F401 — ed is a fixture
from tests.test_solution_api import link, sol, two_brs
from tests.test_step_retire import restore, retire

ADMIN = "admin@example.test"


def ok(r, code=201):
    assert r.status_code == code, r.text
    return r.json() if r.content else None


def move(db, ed, check=False):
    db.expire_all()
    out = list(solution_move.apply(db, ADMIN, "Test operator", check))
    db.expire_all()
    return next(p for p in out if p["project_id"] == ed["p"])


def retire_fr(client, ed, f):
    cur = client.get(f"{API}/function-requirements/{f['fr_id']}", headers=ed["h"]).json()
    ok(client.delete(f"{API}/function-requirements/{f['fr_id']}", headers=ed["h"],
                     params={"row_version": cur["row_version"]}), 204)


def live(db, model, p):
    return db.scalar(select(func.count()).select_from(model).where(model.project_id == p, model.is_active))


def events(db, p):
    return db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.project_id == p))


def everything(db, p):
    """Every row the script may touch, with its version: equal before and after means nothing was written."""
    db.expire_all()
    tables = ("solution", "br_solution", "application_solution", "solution_phase", "solution_dependency",
              "benefit_solution", "function_requirement", "risk", "br_application", "project_component", "audit_event")
    return {t: db.scalar(text(f"SELECT md5(coalesce(string_agg(x::text, '|' ORDER BY x::text), '')) FROM {t} x "
                              "WHERE project_id = :p"), {"p": p}) for t in tables}


@pytest.fixture
def one(client, ed):
    """One requirement answered by one solution on one system, with an FR on it."""
    br, br2, step = two_brs(client, ed)
    s, erp = sol(client, ed, "Order portal", "TECHNOLOGY"), app(client, ed, "ERP", "New ERP")
    ok(link(client, ed, br["br_id"], s["solution_id"], "Covers approval"))
    ok(allocate(client, ed, s, erp, "Core module"))
    return {"br": br, "br2": br2, "step": step, "s": s, "erp": erp, "f": fr(client, ed, "Form", solution_id=s["solution_id"])}


def test_systems_move_with_their_notes_everything_on_a_solution_retires_and_a_rerun_writes_nothing(client, ed, one, db):
    p, s = ed["p"], one["s"]
    other = sol(client, ed, "Second answer", "TECHNOLOGY")                     # two solutions, one system: one row
    ok(link(client, ed, one["br"]["br_id"], other["solution_id"]))
    ok(allocate(client, ed, other, one["erp"], "Reporting"))
    lead = role(client, ed)
    w, b = wave(client, ed), benefit(client, ed, lead)
    ok(put_split(client, ed, s, [(w, 100)]), 200)
    ok(depend(client, ed, s, other))
    put(client, ed, b, s, 60)
    r = risk(client, ed, lead,solution_id=s["solution_id"])

    before = everything(db, p)
    checked = move(db, ed, check=True)
    assert everything(db, p) == before                                          # --check writes nothing …
    out = move(db, ed)
    assert out == checked and out["refused"] is None                            # … and says what the run then does
    assert out["counts"] == {"requirement_systems": 1, "fr_systems": 1, "frs_cleared": 1, "risks_cleared": 1,
                             "benefit_solution": 1, "solution_phase": 1, "solution_dependency": 1, "br_solution": 2,
                             "application_solution": 2, "solution": 2}
    assert out["listed"] == {} and out["switched_off"]

    got = listed(client, ed, one["br"])["ERP"]
    assert got["fit_code"] == "NOT_JUDGED"
    assert got["fit_reason"] == "SOL-0001: Covers approval\nSOL-0001: Core module\nSOL-0002: Reporting"
    f = db.get(FunctionRequirement, one["f"]["fr_id"])
    assert (f.application_id, f.solution_id) == (one["erp"]["application_id"], None)
    for model in (Solution, BrSolution, ApplicationSolution, SolutionPhase, SolutionDependency, BenefitSolution):
        assert live(db, model, p) == 0, model
    assert db.get(Risk, r["risk_id"]).solution_id is None and live(db, Risk, p) == 1
    assert client.get(f"{API}/phases/{w['phase_id']}", headers=ed["h"]).json()["is_active"]
    assert client.get(f"{API}/benefits/{b['benefit_id']}", headers=ed["h"]).json()["is_active"]
    assert "SOLUTION" not in components.enabled(db, p) and components.rows_in_off_component(db, p) == []
    marker = db.scalars(select(AuditEvent).where(AuditEvent.event_type == "SOLUTIONS_MOVED",
                                                 AuditEvent.project_id == p)).one()
    assert marker.detail["counts"] == out["counts"] and marker.detail["operator"] == "Test operator"
    order = entity(client, ed, "Sales order")
    for br in (one["br"], one["br2"]):
        for direction in "IO":
            io(client, ed, br, order, direction)
    freeze(client, ed)                                                          # nothing left behind blocks a freeze

    after = everything(db, p)
    again = move(db, ed)
    assert (again["counts"], again["switched_off"]) == ({}, False) and everything(db, p) == after


def test_what_only_a_person_can_decide_is_listed_and_left_open(client, ed, one, db):
    many, none, no = (sol(client, ed, n, "TECHNOLOGY") for n in ("Two systems", "Paper", "Declined"))
    crm, old = app(client, ed, "CRM", "CRM"), app(client, ed, "OLD", "Old CRM")
    for a in (one["erp"], crm):
        ok(allocate(client, ed, many, a))
    ok(allocate(client, ed, no, old))
    for s in (many, none, no):
        ok(link(client, ed, one["br2"]["br_id"], s["solution_id"]))
    open_frs = [fr(client, ed, f"FR {s['solution_number']}", solution_id=s["solution_id"]) for s in (many, none, no)]
    face = fr(client, ed, "Feed", "INTERFACE", solution_id=one["s"]["solution_id"])
    reject(client, ed, no)

    out = move(db, ed)
    br2, (f1, f2, f3) = one["br2"]["br_number"], (f["fr_number"] for f in open_frs)
    assert out["listed"] == {
        "several_systems": [f"SOL-0002: systems CRM, ERP; requirements {br2}; function requirements {f1}"],
        "no_system": [f"SOL-0003: requirements {br2}; function requirements {f2}"],
        "rejected": [f"SOL-0004: systems OLD; requirements {br2}; function requirements {f3}"],
        "interface_incomplete": [face["fr_number"]]}
    assert set(listed(client, ed, one["br2"])) == {"CRM", "ERP"}                # not the rejected solution's
    for f in (*open_frs, face):
        row = db.get(FunctionRequirement, f["fr_id"])
        assert (row.application_id, row.solution_id) == (None, None)


def test_what_people_already_decided_about_a_system_stands(client, ed, one, db):
    crm, s2 = app(client, ed, "CRM", "CRM"), sol(client, ed, "CRM answer", "TECHNOLOGY")
    ok(allocate(client, ed, s2, crm))
    for br in (one["br"], one["br2"]):
        ok(link(client, ed, br["br_id"], s2["solution_id"]))
    name(client, ed, one["br"], one["erp"], "GAP", "No approval flow")
    drop(client, ed, name(client, ed, one["br"], crm))
    none_needed(client, ed, one["br2"])
    out = move(db, ed)
    got = listed(client, ed, one["br"])
    assert set(got) == {"ERP"} and (got["ERP"]["fit_code"], got["ERP"]["fit_reason"]) == ("GAP", "No approval flow")
    assert listed(client, ed, one["br2"]) == {}
    assert out["listed"] == {"removed_before": [f"{one['br']['br_number']} ↔ CRM"],
                             "no_system_needed": [f"{one['br2']['br_number']} ↔ CRM"],
                             "notes_not_copied": [f"{one['br']['br_number']} ↔ ERP: SOL-0001"]}


def test_a_database_error_undoes_that_project_only_and_the_others_are_still_reported(client, ed, one, db, monkeypatch):
    before = everything(db, ed["p"])

    def broken(self):
        raise IntegrityError("INSERT", {"note": "client text"}, Exception("client text"))
    monkeypatch.setattr(solution_move._Move, "clear_risks", broken)
    out = move(db, ed)
    assert out["refused"] == "database error IntegrityError" and everything(db, ed["p"]) == before
    monkeypatch.undo()
    assert move(db, ed)["counts"]["solution"] == 1


def test_a_reason_too_long_for_the_screen_is_kept_whole_and_listed(client, ed, one, db):
    ok(allocate(client, ed, s2 := sol(client, ed, "Long", "TECHNOLOGY"), one["erp"], "x" * 1900))
    db.execute(text("UPDATE br_solution SET coverage_note = repeat('y', 4000) WHERE project_id = :p"), {"p": ed["p"]})
    db.commit()
    ok(link(client, ed, one["br"]["br_id"], s2["solution_id"]))
    out = move(db, ed)
    assert out["listed"] == {"long_note": [f"{one['br']['br_number']} ↔ ERP"]}
    assert len(listed(client, ed, one["br"])["ERP"]["fit_reason"]) > 5900


def test_a_requirement_retired_with_its_step_on_a_solution_retired_later_is_listed(client, ed, one, db):
    ok(retire(client, ed, one["step"]["bfc_node_id"]), 204)
    db.execute(text("UPDATE solution SET is_active = FALSE, deleted_at = now(), deleted_by = created_by "
                    "WHERE project_id = :p"), {"p": ed["p"]})
    db.commit()
    assert move(db, ed)["listed"]["retired_with_step"] == [f"{one['br']['br_number']}: SOL-0001"]


def test_a_step_and_an_fr_retired_before_the_move_can_still_be_restored(client, ed, one, db):
    link_id = db.scalar(select(BrSolution.br_solution_id).where(BrSolution.project_id == ed["p"]))
    retire_fr(client, ed, one["f"])
    sid = one["step"]["bfc_node_id"]
    ok(retire(client, ed, sid), 204)
    out = move(db, ed)
    assert out["counts"]["requirement_systems_retired"] == 1 and "requirement_systems" not in out["counts"]
    assert live(db, BrApplication, ed["p"]) == 0

    ok(restore(client, ed, sid), 200)
    db.expire_all()
    assert set(listed(client, ed, one["br"])) == {"ERP"}                        # its system came back with it
    assert not db.get(BrSolution, link_id).is_active                            # its solution did not
    ev = db.scalars(select(AuditEvent).where(AuditEvent.event_type == "STEP_RESTORED_WITH_DEPENDENTS")).one()
    assert ev.detail["left_retired"] == [["br_solution", link_id]]
    ok(client.patch(f"{API}/function-requirements/{one['f']['fr_id']}/restore", headers=ed["h"]), 200)
    db.expire_all()
    assert db.get(FunctionRequirement, one["f"]["fr_id"]).application_id == one["erp"]["application_id"]
    assert components.rows_in_off_component(db, ed["p"]) == []


def test_a_project_with_something_left_pointing_at_a_solution_is_undone_whole(client, ed, one, db, monkeypatch):
    before = everything(db, ed["p"])
    monkeypatch.setattr(solution_move, "LINKS", tuple(m for m in solution_move.LINKS if m is not ApplicationSolution))
    out = move(db, ed)
    assert "1 application_solution" in out["refused"] and everything(db, ed["p"]) == before


def test_a_project_awaiting_removal_is_named_and_left_alone(client, two, db):
    pid = two["p_solo"]
    assert ask(client, two["admin"], pid).status_code == 201
    before = events(db, pid)
    rows = {r["project_id"]: r for r in solution_move.apply(db, ADMIN, "IS test")}
    assert [p for p, r in rows.items() if r["skipped"]] == [pid] and len(rows) > 1
    assert events(db, pid) == before


def test_it_needs_an_active_platform_admin_and_an_operator(client, ed, db):
    for email, operator in (("nobody@example.test", "Op"), ("editor@example.test", "Op"), (ADMIN, "  ")):
        with pytest.raises(SystemExit):
            solution_move.apply(db, email, operator)
