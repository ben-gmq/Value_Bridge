"""BU-1: the business-function upload — add, change and delete chart rows from one sheet (design §7.11, Ben 2026-12-23).
Grade 2: one file can retire many processes with their requirements, so every refusal the screen makes is proven here at
the preview, before anything is written, and the commit is proven all or nothing."""
import io
import threading

import openpyxl
import pytest
from sqlalchemy import func, select, text

from database import SessionLocal
from models import AuditEvent, BfcNode, BusinessRequirement, ImportRow
from services import bulk, step_retire, xlsx
from tests.test_bulk_import import batch, codes_of
from tests.test_risk_api import risk
from tests.test_scope_api import API, _org_role, ed, entity, node, tree  # noqa: F401 — ed is a fixture
from tests.test_step_decision import put
from tests.test_step_retire import _br, br_data, full, retire_br  # noqa: F401 — full is a fixture

URL = API + "/projects/{p}/bulk/{what}"
TAG = "sheet:BFC_NODE"
CODES = bulk.BFC_NODE.codes


# ---- helpers ------------------------------------------------------------------------------

def book(rows) -> bytes:
    """A filled template: each row a dict by column code."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append([TAG, *CODES])
    ws.append([None, *CODES])
    for r in rows:
        ws.append([None, *(r.get(c) for c in CODES)])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def export(client, ed, headers=None) -> bytes:
    r = client.get(URL.format(p=ed["p"], what="business-functions/export"), headers=headers or ed["h"])
    assert r.status_code == 200, r.text
    return r.content


def exported(client, ed) -> dict[str, dict]:
    ws = openpyxl.load_workbook(io.BytesIO(export(client, ed))).worksheets[0]
    return {r[1]: dict(zip(CODES, r[1:])) for r in ws.iter_rows(min_row=3, values_only=True)}


def upload(client, ed, body, headers=None):
    return client.post(URL.format(p=ed["p"], what="business-functions/validate"), content=body,
                       headers={**(headers or ed["h"]), "Content-Type": xlsx.XLSX_MEDIA_TYPE,
                                "X-VB-File-Name": "functions.xlsx"})


def staged(client, ed, rows) -> dict:
    r = upload(client, ed, rows if isinstance(rows, bytes) else book(rows))
    assert r.status_code == 201, r.text
    return r.json()


def counts(pv) -> tuple:
    b = pv["batch"]
    return b["insert_count"], b["update_count"], b["retire_count"], b["match_count"], b["error_count"]


def apply(client, ed, pv, expect=200, **over):
    b = pv["batch"]
    r = client.post(f"{API}/bulk/batches/{b['import_batch_id']}/commit", headers=ed["h"], json={
        "row_version": b["row_version"], "acknowledged_inserts": b["insert_count"],
        "acknowledged_updates": b["update_count"], "acknowledged_retires": b["retire_count"], **over})
    assert r.status_code == expect, r.text
    return r.json()


def by_key(pv) -> dict:
    return {r["business_key"]: r for r in pv["rows"]}


def names(client, ed) -> dict[str, str]:
    return {n["hier_code"]: n["node_name"] for n in tree(client, ed)}


def new(code, name, process=None, **kw) -> dict:
    return {"hier_code": code, "node_name": name, "is_process": process, **kw}


# ---- the file ------------------------------------------------------------------------------

def test_the_template_keeps_codes_as_text_and_locks_the_token(client, ed):
    r = client.get(URL.format(p=ed["p"], what="templates/business-functions"), headers=ed["h"])
    ws = openpyxl.load_workbook(io.BytesIO(r.content)).worksheets[0]
    assert [ws.cell(1, i).value for i in range(1, len(CODES) + 2)] == [TAG, *CODES]
    assert ws.column_dimensions["B"].number_format == "@"
    token = openpyxl.utils.get_column_letter(CODES.index("row_token") + 2)
    assert ws.column_dimensions[token].protection.locked and not ws.column_dimensions["B"].protection.locked


@pytest.mark.parametrize("cell, code", [("03", "03"), ("3", "03"), (3, "03"), (3.0, "03"), (12, "12"),
                                        ("01.10", "01.10"), ("01.01.01.01.01", "01.01.01.01.01")])
def test_a_code_that_can_only_mean_one_thing_is_read(cell, code):
    assert bulk.as_hier_code(cell) == code


@pytest.mark.parametrize("cell", [1.1, 3.02, 0, 100, -3, True, "1.1", "01.1", "1.10", "00", "01.00", "01..02", "01.02.",
                                  "A", "٠١", "01.01.01.01.01.01"])
def test_a_code_excel_may_have_changed_is_refused_never_guessed(cell):
    with pytest.raises(ValueError):
        bulk.as_hier_code(cell)


def test_a_numeric_or_date_code_is_a_row_error(client, ed):
    import datetime
    pv = staged(client, ed, [new(1.1, "Sales"), new(datetime.datetime(2026, 1, 2), "Finance")])
    assert [codes_of(r) for r in pv["rows"]] == [["INVALID"], ["INVALID"]]
    assert "format the cell as Text" in pv["rows"][0]["errors"][0]["message"]


# ---- add -----------------------------------------------------------------------------------

def test_a_whole_chart_is_added_from_a_template_with_a_requirement_per_process(client, ed, db):
    """Rows in any order; a parent may be new in the same file; level 5 is a process without saying so."""
    pv = staged(client, ed, [
        new("01.01.01", "Take order", "Y", purpose_desc="Why", data_processing_desc="Check the credit"),
        new("01", "Sales"), new("01.01", "Order to cash"), new("01.01.02", "Deliver"),
        new("01.01.02.01", "Ship"), new("01.01.02.01.01", "Pack"), new("02", "Finance")])
    assert counts(pv) == (7, 0, 0, 0, 0) and not any(r["warnings"] for r in pv["rows"])
    apply(client, ed, pv)
    got = {n["hier_code"]: n for n in tree(client, ed)}
    assert {c: n["node_name"] for c, n in got.items()} == {
        "01": "Sales", "01.01": "Order to cash", "01.01.01": "Take order", "01.01.02": "Deliver",
        "01.01.02.01": "Ship", "01.01.02.01.01": "Pack", "02": "Finance"}
    assert {c for c, n in got.items() if n["is_process"]} == {"01.01.01", "01.01.02.01.01"}
    assert {c for c, n in got.items() if n["br_number"]} == {"01.01.01", "01.01.02.01.01"}
    row = db.get(BfcNode, got["01.01.01"]["bfc_node_id"])
    assert (row.purpose_desc, row.data_processing_desc) == ("Why", "Check the credit")


def test_the_same_list_cannot_be_loaded_twice(client, ed):
    rows = [new("01", "Sales"), new("01.01", "Order to cash")]
    apply(client, ed, staged(client, ed, rows))
    again = staged(client, ed, rows)
    assert [codes_of(r) for r in again["rows"]] == [["CODE_EXISTS"], ["CODE_EXISTS"]]
    shifted = staged(client, ed, [new("05", "sales "), new("05.01", "Order to cash")])       # other codes, same names
    assert codes_of(by_key(shifted)["05"]) == ["SIBLING_NAME"]


def test_a_different_code_is_assigned_with_a_warning_down_the_branch(client, ed):
    node(client, ed, "Sales")
    pv = staged(client, ed, [new("07", "Finance"), new("07.03", "Invoicing")])
    warned = {k: [(w["code"], w["params"]["assigned"]) for w in r["warnings"]] for k, r in by_key(pv).items()}
    assert warned == {"07": [("CODE_ASSIGNED", "02")], "07.03": [("CODE_ASSIGNED", "02.01")]}
    apply(client, ed, pv)
    assert names(client, ed) == {"01": "Sales", "02": "Finance", "02.01": "Invoicing"}


def test_each_wrong_new_row_says_what_is_wrong(client, ed):
    a = node(client, ed, "Sales")
    b = node(client, ed, "Order to cash", a["bfc_node_id"])
    node(client, ed, "Take order", b["bfc_node_id"], is_process=True)
    pv = staged(client, ed, [
        new("02", None), new("03", "HR", "Y"), new("04.01", "Lost"), new("01.01.01.01", "Under a process"),
        new("01.02", " ORDER to  cash"), new("05", "Tax", data_processing_desc="x"),
        new("06", "Twin"), new("07", "twin"), new("08", "Gone", delete="Y"),
        new("01.03", "L2"), new("01.03.01", "L3"), new("01.03.01.01", "L4"), new("01.03.01.01.01", "L5", "N"),
        new("09", "One"), new("09", "Two")])
    got = [codes_of(r) for r in pv["rows"]]
    assert got == [["REQUIRED"], ["PROCESS_LEVEL"], ["PARENT_NOT_FOUND"], ["PARENT_IS_PROCESS"], ["SIBLING_NAME"],
                   ["DATA_PROCESSING_PROCESS"], [], ["SIBLING_NAME"], ["DELETE_NEEDS_EXPORT"],
                   [], [], [], ["PROCESS_LEVEL_5"], [], ["DUPLICATE_KEY"]]


def test_a_parent_with_its_own_error_gives_its_children_no_false_code(client, ed):
    pv = staged(client, ed, [new("01.01", "No parent here"), new("01.01.01", "Child")])
    assert not any(r["warnings"] for r in pv["rows"]) and pv["batch"]["error_count"] == 1


# ---- change --------------------------------------------------------------------------------

def test_an_unchanged_export_is_all_match(client, ed, full):  # noqa: F811
    pv = staged(client, ed, export(client, ed))
    assert counts(pv) == (0, 0, 0, 4, 0)


def test_name_purpose_data_processing_and_process_yes_are_changed(client, ed, db):
    a = node(client, ed, "Sales")
    b = node(client, ed, "Order to cash", a["bfc_node_id"])
    c = node(client, ed, "Take order", b["bfc_node_id"])
    x = exported(client, ed)
    x["01"]["node_name"] = "Sales and service"
    x["01.01"]["purpose_desc"] = "Get paid"
    x["01.01.01"].update(is_process="Y", data_processing_desc="Checks the stock")
    pv = staged(client, ed, x.values())
    assert counts(pv) == (0, 3, 0, 0, 0)
    assert {ch["column"]: (ch["before"], ch["after"]) for ch in by_key(pv)["01.01.01"]["changes"]} == {
        "is_process": (False, True), "data_processing_desc": (None, "Checks the stock")}
    apply(client, ed, pv)
    row = db.get(BfcNode, c["bfc_node_id"])
    assert row.is_process and row.data_processing_desc == "Checks the stock"
    assert _br(client, ed, c["bfc_node_id"])["br_number"] == "BR-0001"
    assert names(client, ed)["01"] == "Sales and service" and db.get(BfcNode, b["bfc_node_id"]).purpose_desc == "Get paid"


def test_a_process_stops_being_one_only_when_nothing_hangs_on_it(client, ed, db):
    """The screen's rule (D-23): its requirement is retired first; then the file may clear its text and add below it."""
    a = node(client, ed, "Sales")
    b = node(client, ed, "Order to cash", a["bfc_node_id"])
    s = node(client, ed, "Take order", b["bfc_node_id"], is_process=True)
    client.patch(f"{API}/bfc-nodes/{s['bfc_node_id']}", headers=ed["h"],
                 json={"row_version": s["row_version"], "data_processing_desc": "Checks"})
    x = exported(client, ed)
    x["01.01.01"].update(is_process="N", data_processing_desc=None)
    row = by_key(staged(client, ed, x.values()))["01.01.01"]
    assert codes_of(row) == ["PROCESS_IN_USE"] and "BR-0001" in row["errors"][0]["message"]
    retire_br(client, ed, s["bfc_node_id"])
    pv = staged(client, ed, [*x.values(), new("01.01.01.01", "Check stock", "Y")])
    assert counts(pv) == (1, 1, 0, 2, 0)
    apply(client, ed, pv)
    row = db.get(BfcNode, s["bfc_node_id"])
    assert not row.is_process and row.data_processing_desc is None
    assert names(client, ed)["01.01.01.01"] == "Check stock"


def test_a_changed_code_never_moves_a_function(client, ed):
    a = node(client, ed, "Sales")
    node(client, ed, "Finance")
    node(client, ed, "Order to cash", a["bfc_node_id"])
    x = exported(client, ed)
    x["01.01"]["hier_code"] = "02.01"
    row = by_key(staged(client, ed, x.values()))["02.01"]
    assert codes_of(row) == ["CODE_CHANGED"] and row["errors"][0]["params"]["current"] == "01.01"


def test_a_row_changed_on_screen_since_the_export_is_refused_with_the_current_value(client, ed):
    a = node(client, ed, "Sales")
    x = exported(client, ed)
    client.patch(f"{API}/bfc-nodes/{a['bfc_node_id']}", headers=ed["h"],
                 json={"row_version": a["row_version"], "node_name": "Selling"})
    for edit_ in ({"purpose_desc": "Why"}, {"delete": "Y"}):
        row = staged(client, ed, [{**x["01"], **edit_}])["rows"][0]
        assert "ROW_STALE" in codes_of(row) and not row["is_valid"]
    assert row["errors"][0]["params"]["current"] == "Selling"


def test_names_may_reuse_a_deleted_one_but_not_swap(client, ed):
    for n in ("A", "B", "C"):
        node(client, ed, n)
    x = exported(client, ed)
    swap = {k: dict(v) for k, v in x.items()}
    swap["01"]["node_name"], swap["02"]["node_name"] = "B", "A"
    pv = staged(client, ed, swap.values())
    assert [codes_of(by_key(pv)[c]) for c in ("01", "02", "03")] == [["SIBLING_NAME"], ["SIBLING_NAME"], []]
    x["01"]["node_name"], x["03"]["delete"] = "C", "Y"
    pv = staged(client, ed, [*x.values(), new("04", "A")])
    assert counts(pv) == (1, 1, 1, 1, 0)
    apply(client, ed, pv)
    assert names(client, ed) == {"01": "C", "02": "B", "03": "A"}             # the freed place is the next free one


# ---- delete --------------------------------------------------------------------------------

def test_a_delete_retires_the_process_with_its_requirement_and_can_be_restored(client, ed, full, db):  # noqa: F811
    """The preview lists exactly what the screen's own preview lists; the screen's restore undoes it."""
    sid = full["s"]["bfc_node_id"]
    x = exported(client, ed)
    x["01.01.01"]["delete"] = "Y"
    pv = staged(client, ed, x.values())
    row = by_key(pv)["01.01.01"]
    screen = client.get(f"{API}/bfc-nodes/{sid}/retire-preview", headers=ed["h"]).json()
    assert row["verdict"] == "RETIRE" and row["target_label"] == "01.01.01 Check credit"
    assert sorted(row["resolved"]["also_removed"]) == sorted(o["label"] for o in screen["owned"]) and screen["owned"]
    done = apply(client, ed, pv)
    assert done["retire_count"] == 1
    assert "01.01.01" not in names(client, ed) and names(client, ed)["01.01.02"] == "Confirm order"
    assert not db.get(BfcNode, sid).is_active and not db.get(BusinessRequirement, full["br"]["br_id"]).is_active
    ev = db.scalar(select(AuditEvent).where(AuditEvent.event_type == "IMPORT_COMMITTED"))
    assert (ev.detail["entity"], ev.detail["retire_count"], ev.detail["insert_count"]) == ("BFC_NODE", 1, 0)
    kept = db.scalar(select(ImportRow).where(ImportRow.verdict == "RETIRE"))
    assert kept.payload["before"]["node_name"] == "Check credit" and kept.committed_target_id == sid
    r = client.post(f"{API}/bfc-nodes/{sid}/restore-with-dependents", headers=ed["h"])
    assert r.status_code == 200, r.text
    assert names(client, ed)["01.01.01"] == "Check credit"
    db.expire_all()
    assert db.get(BusinessRequirement, full["br"]["br_id"]).is_active


def test_a_parent_goes_only_with_everything_under_it(client, ed, full):  # noqa: F811
    x = exported(client, ed)
    for c in ("01", "01.01", "01.01.01"):
        x[c]["delete"] = "Y"
    pv = staged(client, ed, x.values())
    assert codes_of(by_key(pv)["01.01"]) == ["HAS_CHILDREN"] and codes_of(by_key(pv)["01"]) == []
    assert "01.01.02 Confirm order" in by_key(pv)["01.01"]["errors"][0]["message"]
    x["01.01.02"]["delete"] = "Y"
    pv = staged(client, ed, x.values())
    assert counts(pv) == (0, 0, 4, 0, 0)
    apply(client, ed, pv)
    assert tree(client, ed) == []


def test_a_row_left_out_of_the_file_is_never_deleted(client, ed, full):  # noqa: F811
    x = exported(client, ed)
    pv = staged(client, ed, [x["01"]])
    assert counts(pv) == (0, 0, 0, 1, 0)
    x["01.01"]["delete"] = "Y"                                      # its processes are not in the file at all
    assert codes_of(staged(client, ed, [x["01.01"]])["rows"][0]) == ["HAS_CHILDREN"]


def test_anything_else_still_using_the_process_blocks_the_delete_and_is_named(client, ed, full):  # noqa: F811
    raised = risk(client, ed, full["cfo"], bfc_node_id=full["s"]["bfc_node_id"])
    x = exported(client, ed)
    x["01.01.01"]["delete"] = "Y"
    row = by_key(staged(client, ed, x.values()))["01.01.01"]
    assert codes_of(row) == ["STILL_USED"] and raised["risk_number"] in row["errors"][0]["message"]


def test_a_process_a_case_leads_to_is_neither_deleted_nor_unmarked_by_the_file(client, ed, db):
    """CS-1: the refusal names the case and the process that decides. Once the condition is gone, the file may."""
    area = node(client, ed, "Orders", node(client, ed, "Sales")["bfc_node_id"])["bfc_node_id"]
    s1, s2, s3 = (node(client, ed, n, area, is_process=True) for n in ("Check credit", "Create order", "Reject request"))
    retire_br(client, ed, s2["bfc_node_id"])                        # only the case is left to hold it
    put(client, ed, s1, "Credit OK?", ("Yes", s2), ("No", s3))
    for change, code in (({"delete": "Y"}, "STILL_USED"), ({"is_process": "N"}, "PROCESS_IN_USE")):
        x = exported(client, ed)
        x["01.01.02"].update(change)
        row = by_key(staged(client, ed, x.values()))["01.01.02"]
        assert codes_of(row) == [code]
        assert "'Yes' of 01.01.01 Check credit" in row["errors"][0]["message"]
    put(client, ed, s1, None)
    x = exported(client, ed)
    x["01.01.02"]["delete"] = "Y"
    apply(client, ed, staged(client, ed, x.values()))
    assert not db.get(BfcNode, s2["bfc_node_id"]).is_active


def test_nothing_is_added_under_a_deleted_parent_and_other_edits_are_ignored_aloud(client, ed):
    node(client, ed, "Sales")
    x = exported(client, ed)
    x["01"].update(delete="Y", node_name="Renamed")
    pv = staged(client, ed, [x["01"], new("01.01", "Child")])
    assert codes_of(by_key(pv)["01.01"]) == ["PARENT_DELETED"]
    assert [w["code"] for w in by_key(pv)["01"]["warnings"]] == ["EDITS_IGNORED"]


# ---- commit --------------------------------------------------------------------------------

def _mixed(client, ed) -> dict:
    x = exported(client, ed)
    x["01"]["purpose_desc"] = "New purpose"
    x["01.01.01"]["delete"] = "Y"
    return staged(client, ed, [*x.values(), new("02", "Finance")])


def _state(p) -> tuple:
    with SessionLocal() as s:
        return (s.execute(text("SELECT bfc_node_id, node_name, purpose_desc, is_active, row_version FROM bfc_node "
                               "WHERE project_id = :p ORDER BY 1"), {"p": p}).all(),
                s.execute(text("SELECT br_id, is_active, row_version FROM business_requirement WHERE project_id = :p "
                               "ORDER BY 1"), {"p": p}).all())


@pytest.mark.parametrize("wrong", [{"acknowledged_inserts": 2}, {"acknowledged_updates": None},
                                   {"acknowledged_retires": 0}, {"acknowledged_retires": None}])
def test_each_count_must_be_confirmed(client, ed, full, wrong):  # noqa: F811
    pv = _mixed(client, ed)
    assert counts(pv) == (1, 1, 1, 2, 0)
    before = _state(ed["p"])
    apply(client, ed, pv, expect=422, **wrong)
    assert _state(ed["p"]) == before
    apply(client, ed, pv)                                           # still there to be confirmed properly


def test_something_linked_to_a_process_since_the_preview_stops_the_whole_file(client, ed, full):  # noqa: F811
    pv = _mixed(client, ed)
    br_data(client, ed, full["br"], entity(client, ed, "Dunning letter"), "R")
    before = _state(ed["p"])
    apply(client, ed, pv, expect=422)
    assert _state(ed["p"]) == before
    after = batch(client, ed, pv)
    assert after["batch"]["status"] == "REJECTED" and codes_of(by_key(after)["01.01.01"]) == ["DEPENDENTS_CHANGED"]


def test_a_function_added_on_screen_since_the_preview_stops_the_file(client, ed, full):  # noqa: F811
    pv = _mixed(client, ed)
    node(client, ed, "Human resources")                             # takes 02
    before = _state(ed["p"])
    apply(client, ed, pv, expect=422)
    assert _state(ed["p"]) == before
    assert codes_of(by_key(batch(client, ed, pv))["02"]) == ["CODE_EXISTS"]


def test_a_failure_on_the_last_row_undoes_the_deletes_and_changes_before_it(client, ed, full, monkeypatch):  # noqa: F811
    """All or nothing: the deletes, the changes and the adds are one transaction."""
    pv = _mixed(client, ed)
    before = _state(ed["p"])

    def boom(*a, **k):
        raise ValueError("no")
    monkeypatch.setattr(bulk.bfc, "create_node", boom)
    apply(client, ed, pv, expect=422)
    assert _state(ed["p"]) == before
    with SessionLocal() as s:
        assert s.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.event_type == step_retire.RETIRED)) == 0


def test_a_viewer_exports_but_never_uploads_and_an_outsider_sees_nothing(client, ed, full):  # noqa: F811
    body = export(client, ed, headers=ed["rv"])
    assert upload(client, ed, body, headers=ed["rv"]).status_code == 403
    url = URL.format(p=ed["p"], what="business-functions/export")
    assert client.get(url, headers=ed["out"]).status_code == 404
    assert upload(client, ed, body, headers=ed["out"]).status_code == 404


def test_another_projects_export_is_refused_whole(client, ed, world):
    node(client, ed, "Sales")
    body = export(client, ed)
    r = client.post(URL.format(p=world["p_fin"], what="business-functions/validate"), content=body,
                    headers={**world["admin"], "Content-Type": xlsx.XLSX_MEDIA_TYPE})
    assert r.status_code == 422 and "another project" in r.json()["detail"]


def test_the_as_is_chart_is_not_in_the_file(client, ed):
    node(client, ed, "Sales")
    r = client.post(f"{API}/projects/{ed['p']}/bfc-nodes", headers=ed["h"],
                    json={"node_name": "Old sales", "bfc_set": "AS_IS"})
    assert r.status_code == 201, r.text
    assert [v["node_name"] for v in exported(client, ed).values()] == ["Sales"]


# ---- Sara's review, 2026-12-23 ---------------------------------------------------------------

def _reorder(client, ed, n, to):
    r = client.patch(f"{API}/bfc-nodes/{n['bfc_node_id']}/reorder", headers=ed["h"],
                    json={"new_seq_no": to, "row_version": n["row_version"]})
    assert r.status_code == 200, r.text


def test_a_reorder_since_the_preview_never_puts_a_new_function_under_another_parent(client, ed):
    """B1: the typed code still resolves, to another function; the pinned parent stops the commit."""
    node(client, ed, "Sales")
    fin = node(client, ed, "Finance")
    pv = staged(client, ed, [new("02.01", "Invoicing"), new("02.01.01", "Send invoice", "Y")])
    assert [r["resolved"]["under"] for r in pv["rows"]] == ["02 Finance", "02.01 Invoicing"]
    _reorder(client, ed, fin, 1)
    before = _state(ed["p"])
    apply(client, ed, pv, expect=422)
    assert _state(ed["p"]) == before
    assert codes_of(by_key(batch(client, ed, pv))["02.01"]) == ["PARENT_CHANGED"]


def test_a_function_that_gains_a_child_since_the_preview_is_not_deleted(client, ed):
    a = node(client, ed, "Sales")
    x = exported(client, ed)
    x["01"]["delete"] = "Y"
    pv = staged(client, ed, x.values())
    node(client, ed, "Order to cash", a["bfc_node_id"])
    apply(client, ed, pv, expect=422)
    assert codes_of(by_key(batch(client, ed, pv))["01"]) == ["HAS_CHILDREN"]
    assert set(names(client, ed)) == {"01", "01.01"}


def test_a_signed_token_of_an_as_is_function_is_refused(client, ed, db):
    r = client.post(f"{API}/projects/{ed['p']}/bfc-nodes", headers=ed["h"],
                    json={"node_name": "Old sales", "bfc_set": "AS_IS"})
    old = r.json()
    token = bulk.row_token(ed["p"], "bfc_node", old["bfc_node_id"], old["row_version"])
    for extra in ({"node_name": "Changed"}, {"node_name": "Old sales", "delete": "Y"}):
        pv = staged(client, ed, [{"hier_code": "01", "is_process": "N", "row_token": token, **extra}])
        assert codes_of(pv["rows"][0]) == ["ROW_RETIRED"]
    row = db.get(BfcNode, old["bfc_node_id"])
    assert row.is_active and row.node_name == "Old sales"


def test_a_function_becomes_a_process_only_without_children_or_when_they_are_deleted_too(client, ed, db):
    a = node(client, ed, "Sales")
    b = node(client, ed, "Order to cash", a["bfc_node_id"])
    c = node(client, ed, "Take order", b["bfc_node_id"])
    node(client, ed, "Check stock", c["bfc_node_id"])
    x = exported(client, ed)
    x["01.01.01"]["is_process"] = "Y"
    assert codes_of(by_key(staged(client, ed, x.values()))["01.01.01"]) == ["PROCESS_HAS_CHILDREN"]
    x["01.01.01.01"]["delete"] = "Y"
    pv = staged(client, ed, x.values())
    assert counts(pv) == (0, 1, 1, 2, 0)
    apply(client, ed, pv)
    assert db.get(BfcNode, c["bfc_node_id"]).is_process and "01.01.01.01" not in names(client, ed)


def test_a_parent_holds_at_most_99(client, ed):
    node(client, ed, "Sales")
    pv = staged(client, ed, [new(f"{i:02d}", f"F{i}") for i in range(2, 100)] + [new("01.01", "Child")])
    assert counts(pv)[4] == 0
    apply(client, ed, pv)
    client.delete(f"{API}/bfc-nodes/{[n for n in tree(client, ed) if n['hier_code'] == '50'][0]['bfc_node_id']}",
                  headers=ed["h"], params={"row_version": 1})
    assert codes_of(staged(client, ed, [new("50", "One more")])["rows"][0]) == ["SIBLING_LIMIT"]


def test_a_blank_process_cell_on_a_deleted_row_is_no_edit(client, ed):
    node(client, ed, "Sales")
    x = exported(client, ed)
    x["01"].update(delete="Y", is_process=None)
    assert staged(client, ed, x.values())["rows"][0]["warnings"] == []


def test_only_an_editor_commits(client, ed, full):  # noqa: F811
    pv = _mixed(client, ed)
    url = f"{API}/bulk/batches/{pv['batch']['import_batch_id']}/commit"
    body = {"row_version": pv["batch"]["row_version"], "acknowledged_inserts": 1, "acknowledged_updates": 1,
            "acknowledged_retires": 1}
    assert client.post(url, headers=ed["rv"], json=body).status_code == 403
    assert client.post(url, headers=ed["out"], json=body).status_code == 404


def test_a_child_added_while_its_parent_is_being_retired_is_refused(client, ed):
    """S2: create_node waits for the retire's lock, then sees the parent gone."""
    a = node(client, ed, "Sales")
    out = {}

    def add():
        out["r"] = client.post(f"{API}/projects/{ed['p']}/bfc-nodes", headers=ed["h"],
                               json={"node_name": "Late", "parent_bfc_node_id": a["bfc_node_id"]})
    with SessionLocal() as s:
        parent = s.get(BfcNode, a["bfc_node_id"])
        bulk.lifecycle.retire(s, parent.created_by, parent, parent.row_version, commit=False)
        th = threading.Thread(target=add)
        th.start()
        th.join(1.0)
        assert th.is_alive()                                       # waiting on the lock
        s.commit()
    th.join(20)
    assert out["r"].status_code == 422, out["r"].text
    assert tree(client, ed) == []


def test_a_reorder_waits_for_an_add_and_re_codes_the_new_child(client, ed):
    """R1: the child added while the reorder waits takes its parent's new code."""
    a = node(client, ed, "Sales")
    fin = node(client, ed, "Finance")
    node(client, ed, "Order to cash", a["bfc_node_id"])
    out = {}

    def move():
        out["r"] = client.patch(f"{API}/bfc-nodes/{fin['bfc_node_id']}/reorder", headers=ed["h"],
                                json={"new_seq_no": 1, "row_version": fin["row_version"]})
    with SessionLocal() as s:
        actor = s.get(BfcNode, fin["bfc_node_id"]).created_by
        bulk.bfc.create_node(s, actor, ed["p"], fin["bfc_node_id"], "Invoicing", commit=False)
        th = threading.Thread(target=move)
        th.start()
        th.join(1.0)
        assert th.is_alive()                                       # waiting on the lock
        s.commit()
    th.join(20)
    assert out["r"].status_code == 200, out["r"].text
    assert names(client, ed) == {"01": "Finance", "01.01": "Invoicing", "02": "Sales", "02.01": "Order to cash"}
