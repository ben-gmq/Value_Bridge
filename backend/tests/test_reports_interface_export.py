import io

import openpyxl
from sqlalchemy import text

from tests.test_br_fr import set_components
from tests.test_effort_api import rate
from tests.test_function_requirement_api import fr
from tests.test_interface_api import put, world_
from tests.test_scope_api import API, ed  # noqa: F401 — ed is a fixture


def export(client, ed, headers=None, expect=200, **q):
    r = client.get(f"{API}/projects/{ed['p']}/interfaces/export", headers=headers or ed["rv"], params=q)
    assert r.status_code == expect, r.text
    if expect != 200:
        return None
    assert r.headers["content-disposition"] == f'attachment; filename="vb-interfaces-{ed["p"]}.xlsx"'
    return openpyxl.load_workbook(io.BytesIO(r.content)).active


def table(ws):
    rows = [list(r) for r in ws.iter_rows(values_only=True)]
    start = next(i for i, r in enumerate(rows) if r[0] == "Interface")
    return rows[start], rows[start + 1:]


def test_stamp_rows_and_what_an_incomplete_interface_lacks(client, ed):
    erp, crm, order, _, f = world_(client, ed)
    put(client, ed, f, erp, crm, [{"data_entity_id": order["data_entity_id"], "note": "header and lines"}],
        pattern_code="PUSH", method_code="API", frequency_code="DAILY")
    bare = fr(client, ed, "=HYPERLINK(\"x\")", "INTERFACE")
    assert rate(client, ed, f, "COMPLEX").status_code == 200
    ws = export(client, ed)
    assert ws["A1"].font.bold and ws["A2"].value == "LIVE — not a baseline"
    assert ws["A3"].value.startswith("Generated ") and " ICT by " in ws["A3"].value
    assert ws["A4"].value == "Filters: none"
    header, rows = table(ws)
    assert header[0:4] == ["Interface", "Name", "Type", "Source → target"] and len(rows) == 2
    done = next(r for r in rows if r[0] == f["fr_number"])
    assert done[3:8] == ["SAP-ECC → SF-CRM", "Push", "API", "Daily", f"{order['de_number']} Sales order (header and lines)"]
    assert "Solution" not in header and done[10] > 0 and done[11] == "Complete"
    todo = next(r for r in rows if r[0] == bare["fr_number"])
    assert todo[1] == '=HYPERLINK("x")' and todo[3] is None
    assert todo[11] == "Missing: endpoints, method, data entities"
    cell = next(c for c in ws["B"] if c.value == '=HYPERLINK("x")')
    assert cell.data_type == "s" and cell.quotePrefix


def test_a_pair_filter_prints_itself_and_the_interfaces_it_cannot_match(client, ed):
    erp, crm, order, _, f = world_(client, ed)
    put(client, ed, f, erp, crm, [order], method_code="API")
    fr(client, ed, "Not yet described", "INTERFACE")
    ws = export(client, ed, source=erp["application_id"], status="SPECIFIED")
    assert ws["A4"].value == "Filters: source SAP-ECC, target any, status SPECIFIED"
    assert ws["A5"].value == "1 interfaces not yet described are not in this filtered list"
    _, rows = table(ws)
    assert [r[0] for r in rows] == [f["fr_number"]]


def test_effort_off_leaves_the_column_blank_and_an_outsider_gets_404(client, ed, world, db):
    erp, crm, order, _, f = world_(client, ed)
    put(client, ed, f, erp, crm, [order])
    set_components(client, world, ed["p"], ["FUNCTION_REQUIREMENT", "APPLICATION", "SOLUTION"])
    db.execute(text("UPDATE function_requirement SET effort_days = 5, complexity_code_id = (SELECT code_id FROM "
                    "code_master WHERE category = 'FR_COMPLEXITY' AND code = 'COMPLEX' AND project_id IS NULL) "
                    "WHERE fr_id = :f"), {"f": f["fr_id"]})
    db.commit()
    header, rows = table(export(client, ed))
    assert header[10] == "Effort (days)" and rows[0][10] is None
    export(client, ed, headers=ed["out"], expect=404)
