"""SB-6 items 4, 5, 6 and 8 (go-live G3.5): two requests that block each other (B16), a data link to a party retired at
that moment (B18), one set of rules for the screen and the BR / FR import (B19), one answer to "which steps use this
data" (B21). Grade 2: a wrong row or figure reaches a client deliverable but is audited and correctable.

Deliberately uncovered: the Issues import's rules (B19) and the renamed raiser (B20) wait until Issues is switched on
(Ren for Ben, 2026-12-22); a serialization failure (40001) shares the deadlock's branch; the freeze, the one route
that can raise it, answers it itself (`baseline.py`)."""
import threading
import time

import pytest
from sqlalchemy import create_engine, text

from services import control_reports, step_io
from tests import test_bulk_import_br as br_file
from tests import test_bulk_import_fr as fr_file
from tests.conftest import OWNER_URL
from tests.test_application_api import app, as_is_steps
from tests.test_baseline import scope
from tests.test_br_fr import lnk, set_components
from tests.test_dfd_api import area, io, party  # noqa: F401 — area is a fixture
from tests.test_function_requirement_api import fr
from tests.test_interface_api import put as put_interface
from tests.test_reports_coverage import lines
from tests.test_scope_api import API, ed, entity  # noqa: F401 — ed is a fixture
from tests.test_solution_api import link, sol


# ---- B16, B18: two connections ----------------------------------------------------------------------------------------

WAITING = text("SELECT count(*) FROM pg_locks l JOIN pg_stat_activity a ON a.pid = l.pid "
               "WHERE NOT l.granted AND a.datname = current_database()")


def post_flow(client, ed, step, who, out):
    return threading.Thread(target=lambda: out.update(r=client.post(
        f"{API}/bfc-nodes/{step['bfc_node_id']}/external-flows", headers=ed["h"],
        json={"external_entity_id": who["external_entity_id"], "direction": "I", "data_entity_id": None,
              "flow_label": "Order"})))


def flows_of(db, step):
    db.expire_all()
    return db.scalar(text("SELECT count(*) FROM bfc_node_external_flow WHERE bfc_node_id = :n AND is_active"),
                     {"n": step["bfc_node_id"]})


def test_two_saves_that_block_each_other_say_updated_by_another_user(client, ed, area, db):
    """B16: a real deadlock. The request holds the step and waits for the party; the other session holds the party and
    then wants the step. PostgreSQL ends the one that waited first — the request — and it answers the 409 every screen
    already shows as a conflict, with nothing saved, never a 500."""
    step, who, out = area["s1"], party(client, ed, "Customer"), {}
    eng = create_engine(OWNER_URL)
    other, probe = eng.connect(), eng.connect()
    t = post_flow(client, ed, step, who, out)
    try:
        tx = other.begin()
        other.execute(text("SELECT 1 FROM external_entity WHERE external_entity_id = :e FOR UPDATE"),
                      {"e": who["external_entity_id"]})
        t.start()
        for _ in range(200):
            with probe.begin():
                if probe.scalar(WAITING):
                    break
            time.sleep(0.01)
        else:
            pytest.fail("the request never waited for the party")
        other.execute(text("SELECT 1 FROM bfc_node WHERE bfc_node_id = :n FOR UPDATE"), {"n": step["bfc_node_id"]})
        tx.commit()
    finally:
        other.close()
        probe.close()
        eng.dispose()
        if t.ident is not None:
            t.join(timeout=30)
    r = out["r"]
    assert r.status_code == 409, r.text
    assert r.headers["X-VB-Error"] == "STALE" and r.json()["detail"] == "Updated by another user. Please refresh."
    assert flows_of(db, step) == 0


def test_a_party_retired_while_a_flow_waits_is_refused_not_linked(client, ed, area, db):
    """B18 (VB-009's class): the flow reads the party under FOR SHARE, so it waits for a retire in flight and then sees
    the party retired. Without the lock the flow is saved under the retired party."""
    step, who, out = area["s1"], party(client, ed, "Customer"), {}
    eng = create_engine(OWNER_URL)
    conn = eng.connect()
    t = post_flow(client, ed, step, who, out)
    try:
        tx = conn.begin()
        conn.execute(text("UPDATE external_entity SET is_active = false, deleted_at = now() "
                          "WHERE external_entity_id = :e"), {"e": who["external_entity_id"]})
        t.start()
        t.join(timeout=2)
        assert t.is_alive(), "the flow must wait for the party's lock"
        tx.commit()
    finally:
        conn.close()
        eng.dispose()
        if t.ident is not None:
            t.join(timeout=30)
    assert out["r"].status_code == 422 and "active external party" in out["r"].json()["detail"]
    assert flows_of(db, step) == 0


# ---- B19: what the screen refuses, the import's preview refuses, in the same words --------------------------------------

def screen(client, ed, path, body, status=422):
    cur = client.get(f"{API}/{path.removesuffix('/complexity')}", headers=ed["h"]).json()
    r = client.patch(f"{API}/{path}", headers=ed["h"], json={"row_version": cur["row_version"], **body})
    assert r.status_code == status, r.text
    return r.json()["detail"]


def from_file(client, ed, f, column, value) -> dict:
    """The FR's row after its exported cell is changed: exactly one error, which stops the commit."""
    body = fr_file.edit(fr_file.export(client, ed),
                        lambda ws, col, rows, add: fr_file.put(ws, rows[f["fr_number"]], col[column], value))
    row = fr_file.by_key(client, ed, fr_file.staged(client, ed, body))[f["fr_number"]]
    assert len(row["errors"]) == 1 and row["errors"][0]["column"] == column, row
    return row["errors"][0]


def workflow_type(db, ed):
    """A project FR type with no rate cells."""
    db.execute(text("INSERT INTO code_master (project_id, category, code, label, behaviour_code, sort_order, is_system) "
                    "VALUES (:p, 'FR_TYPE', 'WORKFLOW', 'Workflow', 'OTHER', 99, false)"), {"p": ed["p"]})
    db.commit()


def test_a_status_only_the_freeze_sets(client, ed):
    n = scope(client, ed)["br1"]
    said = screen(client, ed, f"business-requirements/{n['br_id']}", {"status_code": "BASELINED"})
    body = br_file.edit(br_file.export(client, ed),
                        lambda ws, col, rows: br_file.put(ws, rows[n["br_number"]], col["status_code"], "BASELINED"))
    errors = br_file.rows_of(client, ed, br_file.staged(client, ed, body))[n["br_number"]]["errors"]
    assert [(e["code"], e["message"]) for e in errors] == [("SYSTEM_SET", said + ".")]


def test_a_solution_that_answers_none_of_the_frs_requirements(client, ed):
    s = scope(client, ed)
    so, f = sol(client, ed, "Portal", "TECHNOLOGY"), fr(client, ed)
    assert link(client, ed, s["br2"]["br_id"], so["solution_id"]).status_code == 201
    lnk(client, ed, s["br1"], f)
    said = screen(client, ed, f"function-requirements/{f['fr_id']}", {"solution_id": so["solution_id"]})
    e = from_file(client, ed, f, "solution_number", so["solution_number"])
    assert (e["code"], e["message"]) == ("SOLUTION_ANSWERS_NO_BR", said)


def test_an_interface_fr_with_detail_keeps_an_interface_type(client, ed):
    f = fr(client, ed, "Order feed", "INTERFACE")
    r = put_interface(client, ed, f, app(client, ed, "ERP", "ERP"), app(client, ed, "CRM", "CRM"))
    assert r.status_code in (200, 201), r.text
    said = screen(client, ed, f"function-requirements/{f['fr_id']}", {"fr_type_code": "FORM"}, 409)
    e = from_file(client, ed, f, "fr_type_code", "FORM")
    assert (e["code"], e["message"]) == ("INTERFACE_DETAIL", said + ".")


def test_a_type_or_complexity_with_no_rate(client, ed, db):
    workflow_type(db, ed)
    rated = fr(client, ed, "Order form", "FORM")
    fr_file.rate(client, ed, rated, "COMPLEX")
    said = screen(client, ed, f"function-requirements/{rated['fr_id']}", {"fr_type_code": "WORKFLOW"})
    e = from_file(client, ed, rated, "fr_type_code", "WORKFLOW")
    assert (e["code"], e["message"]) == ("NO_RATE_CELL", said + ".")
    unrated = fr(client, ed, "Approval route", "WORKFLOW")
    said = screen(client, ed, f"function-requirements/{unrated['fr_id']}/complexity", {"complexity_code": "SIMPLE"})
    e = from_file(client, ed, unrated, "complexity_code", "SIMPLE")
    assert (e["code"], e["message"]) == ("NO_RATE_CELL", said + ".")


def test_an_fr_of_a_retired_type_is_not_rated(client, ed, db):
    workflow_type(db, ed)
    f = fr(client, ed, "Approval route", "WORKFLOW")
    db.execute(text("UPDATE code_master SET is_active = false, deleted_at = now() WHERE project_id = :p "
                    "AND code = 'WORKFLOW'"), {"p": ed["p"]})
    db.commit()
    said = screen(client, ed, f"function-requirements/{f['fr_id']}/complexity", {"complexity_code": "SIMPLE"}, 409)
    e = from_file(client, ed, f, "complexity_code", "SIMPLE")
    assert (e["code"], e["message"]) == ("TYPE_RETIRED", said)


def test_with_effort_off_neither_rates_an_fr(client, ed, world):
    """The wording differs here (the screen's names Settings); the refusal does not. The solution tag is the same check,
    but Solution cannot be switched off while a live solution exists to tag with."""
    f = fr(client, ed)
    set_components(client, world, ed["p"], ["FUNCTION_REQUIREMENT", "TO_BE_DFD"])
    screen(client, ed, f"function-requirements/{f['fr_id']}/complexity", {"complexity_code": "SIMPLE"}, 409)
    assert from_file(client, ed, f, "complexity_code", "SIMPLE")["code"] == "COMPONENT_OFF"


# ---- B21: every reader gives the same answer ----------------------------------------------------------------------------

def test_the_readers_of_step_data_agree_and_leave_out_what_is_retired(client, ed, area, db):
    """Two live uses of one entity (one to-be step, both directions), one entity used only on the as-is chart, one only
    by a retired step, one by nobody."""
    s1, s2 = area["s1"], area["s2"]
    today, _ = as_is_steps(client, ed)
    used, paper, gone, never = (entity(client, ed, n) for n in ("Sales order", "Paper slip", "Old list", "Unused"))
    io(client, ed, today, paper, "I")
    io(client, ed, s1, used, "I")
    io(client, ed, s1, used, "O")
    io(client, ed, s2, gone, "I")
    db.execute(text("UPDATE bfc_node SET is_active = false, deleted_at = now() WHERE bfc_node_id = :n"),
               {"n": s2["bfc_node_id"]})
    db.commit()
    uses = step_io.live_uses(db, ed["p"])
    assert {(u.bfc_node_id, u.data_entity_id, u.direction, u.bfc_set_code) for u in uses} == {
        (s1["bfc_node_id"], used["data_entity_id"], "I", "TO_BE"), (s1["bfc_node_id"], used["data_entity_id"], "O", "TO_BE"),
        (today["bfc_node_id"], paper["data_entity_id"], "I", "AS_IS")}
    assert step_io.steps_by_entity(uses, "TO_BE") == {used["data_entity_id"]: {s1["bfc_node_id"]}}
    assert step_io.steps_by_entity(uses, "AS_IS") == {paper["data_entity_id"]: {today["bfc_node_id"]}}

    def page(e):
        return client.get(f"{API}/data-entities/{e['data_entity_id']}/business-requirements", headers=ed["h"]).json()
    assert [(r["bfc_node_id"], r["directions"]) for r in page(used)] == [(s1["bfc_node_id"], ["I", "O"])]
    assert [r["bfc_set_code"] for r in page(paper)] == ["AS_IS"]
    assert page(gone) == page(never) == []
    moved = control_reports.data_migration_map(db, ed["p"])
    assert [[e["de_number"] for e in moved[k]] for k in ("entities", "new_data", "retiring")] == [
        [], [used["de_number"]], [paper["de_number"]]]
    assert control_reports.master_data_candidates(db, ed["p"])["headline"]["entities_used"] == 1
    unused = lines(client, ed)["de_unreferenced"]["rows"]
    assert {r["de_number"] for r in unused} == {gone["de_number"], never["de_number"]}
