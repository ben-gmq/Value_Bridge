"""VB-014: the Coverage report reads every requirement's data flows together, however many requirements there are."""
from sqlalchemy import event

from tests.test_application_api import app
from tests.test_br_flows import flow
from tests.test_br_fr import lnk
from tests.test_function_requirement_api import fr
from tests.test_interface_api import put as put_iface
from tests.test_reports_coverage import lines
from tests.test_scope_api import ed, entity, node  # noqa: F401 — ed is a fixture
from tests.test_step_retire import _br


def statements(db, call):
    seen = []

    def count(conn, cursor, statement, *a):
        seen.append(statement)
    engine = db.get_bind()
    event.listen(engine, "before_cursor_execute", count)
    try:
        return call(), len(seen)
    finally:
        event.remove(engine, "before_cursor_execute", count)


def test_the_number_of_queries_does_not_grow_with_the_requirements(client, ed, db):  # noqa: F811
    """Each BR's flow counts as covered only by an interface FR linked to that same BR, never by another BR's."""
    area = node(client, ed, "Sales")
    group = node(client, ed, "Selling", area["bfc_node_id"])
    crm = app(client, ed, code="SF-CRM", name="Salesforce", lifecycle="TO_BE")
    erp = app(client, ed, code="SAP-ECC", name="SAP ECC", lifecycle="BOTH")
    order = entity(client, ed, "Sales order")
    brs, open_flows = [], []

    def add(n):
        for _ in range(n):
            i = len(brs)
            step = node(client, ed, f"Step {i}", group["bfc_node_id"], is_process=True)
            brs.append(_br(client, ed, step["bfc_node_id"]))
            open_flows.append(flow(client, ed, brs[-1], order, crm, erp)["br_system_flow_id"])
    add(2)
    feed = fr(client, ed, "Order feed", "INTERFACE")
    assert put_iface(client, ed, feed, crm, erp, [order]).status_code == 200
    lnk(client, ed, brs[0], feed)
    lines(client, ed)                                                # warm: whatever is read once per process
    _, few = statements(db, lambda: lines(client, ed))
    add(6)
    out, many = statements(db, lambda: lines(client, ed))
    assert [r["br_system_flow_id"] for r in out["flow_uncovered"]["rows"]] == open_flows[1:]
    assert many == few
