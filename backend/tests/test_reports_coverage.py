"""Coverage report (docs/slice1f_spec.md §3.2, function 56; design §4.3 br_coverage_report). Grade 2: a missed or
false gap line reaches a client's scope review and is corrected once someone checks it. Each line is proven with one
row it lists and one it leaves out.

Deliberately uncovered (spec §5): very large projects (no performance test); the print layout (browser pass)."""
from tests.test_application_api import app
from tests.test_baseline import scope
from tests.test_br_flows import flow
from tests.test_br_fr import lnk, set_components, two_brs
from tests.br_system_rows import name, none_needed
from tests.test_function_requirement_api import fr
from tests.test_interface_api import put as put_iface
from tests.test_scope_api import API, ed, entity, node  # noqa: F401 — ed is a fixture
from tests.test_step_retire import _br


def lines(client, ed, headers=None, expect=200):
    r = client.get(f"{API}/projects/{ed['p']}/coverage", headers=headers or ed["rv"])
    assert r.status_code == expect, r.text
    return {ln["code"]: ln for ln in r.json()["lines"]} if expect == 200 else None


def nums(line, key):
    return [r[key] for r in line["rows"]]


def test_br_and_data_entity_lines(client, ed):
    """A BR with only a read, or nothing, has no output; an entity no live BR touches is the scope-gap list."""
    s = scope(client, ed)                                   # br1, br2 each read one entity and create the other
    b3, b4 = (_br(client, ed, node(client, ed, n, s["group"]["bfc_node_id"], is_process=True)["bfc_node_id"])
              for n in ("Check stock", "Ship order"))
    spare = entity(client, ed, "Customer")
    out = lines(client, ed)
    assert nums(out["br_without_output_de"], "br_number") == sorted([b3["br_number"], b4["br_number"]])
    assert nums(out["de_unreferenced"], "de_number") == [spare["de_number"]]
    assert out["de_unreferenced"]["rows"][0]["data_entity_id"] == spare["data_entity_id"]
    assert s["br1"]["br_number"] not in nums(out["br_without_output_de"], "br_number")
    assert [ln["severity"] for ln in (out["br_without_output_de"], out["de_unreferenced"])] == ["information"] * 2


def test_the_system_and_fr_lines(client, ed):
    """A BR has a system only when one will do the work: ruled out and as-is only do not count, "no system needed" is an
    answer. br_without_fr, fr_without_br (a warning) and fr_without_system each list one row and leave one out."""
    s = scope(client, ed)
    b3, b4, b5 = (_br(client, ed, node(client, ed, n, s["group"]["bfc_node_id"], is_process=True)["bfc_node_id"])
                  for n in ("Check stock", "Ship order", "Close order"))
    erp, old = app(client, ed, "ERP", "New ERP", "TO_BE"), app(client, ed, "OLD", "Old ERP", "AS_IS")
    name(client, ed, s["br1"], erp)                                            # not judged yet is still a system
    name(client, ed, s["br2"], erp, "NOT_USED", "Too costly")
    name(client, ed, b3, old)
    none_needed(client, ed, b4)
    on_erp = fr(client, ed, "Order form", application_id=erp["application_id"])
    loose = fr(client, ed, "Loose form")
    feed = fr(client, ed, "Order feed", "INTERFACE")                           # never on fr_without_system
    for f in (on_erp, feed):
        lnk(client, ed, s["br1"], f)
    out = lines(client, ed)
    assert nums(out["br_without_system"], "br_number") == sorted(b["br_number"] for b in (s["br2"], b3, b5))
    assert nums(out["br_without_fr"], "br_number") == sorted(b["br_number"] for b in (s["br2"], b3, b4, b5))
    assert nums(out["fr_without_br"], "fr_number") == [loose["fr_number"]]
    assert nums(out["fr_without_system"], "fr_number") == [loose["fr_number"]]
    assert out["fr_without_br"]["rows"][0]["fr_id"] == loose["fr_id"]
    assert [out[c]["severity"] for c in ("br_without_system", "fr_without_system", "fr_without_br")] == [
        "information", "information", "warning"]


def test_an_fr_on_a_system_its_requirements_do_not_use_is_on_one_warning_line(client, ed):
    b1, b2, _, _ = two_brs(client, ed)
    a, b, c = (app(client, ed, code, f"{code} app", "TO_BE") for code in ("AAA", "BBB", "CCC"))
    name(client, ed, b1, a, "FIT")
    name(client, ed, b1, b, "NOT_USED", "Too costly")
    good, unused, outside = (fr(client, ed, f"On {x['application_code']}", application_id=x["application_id"])
                             for x in (a, b, c))
    for f in (good, unused, outside):
        lnk(client, ed, b1, f)
    out = lines(client, ed)
    assert [(r["fr_number"], r["fr_name"], r["application_code"]) for r in out["fr_on_unused_system"]["rows"]] == [
        (unused["fr_number"], "On BBB", "BBB")]
    assert [(r["fr_number"], r["application_code"]) for r in out["fr_system_outside_its_brs"]["rows"]] == [
        (outside["fr_number"], "CCC")]
    assert {out[c]["severity"] for c in ("fr_on_unused_system", "fr_system_outside_its_brs")} == {"warning"}
    name(client, ed, b2, b, "FIT")                                             # one of its requirements uses it: clear
    lnk(client, ed, b2, unused)
    assert lines(client, ed)["fr_on_unused_system"]["rows"] == []


def test_flow_uncovered_lists_the_flow_no_interface_fr_covers(client, ed):
    """br_flows.coverage: a flow with a linked interface FR on the same ends and entity drops out; the other stays."""
    s = scope(client, ed)
    crm = app(client, ed, code="SF-CRM", name="Salesforce", lifecycle="TO_BE")
    erp = app(client, ed, code="SAP-ECC", name="SAP ECC", lifecycle="BOTH")
    flow(client, ed, s["br1"], s["order"], crm, erp)
    open_flow = flow(client, ed, s["br1"], s["invoice"], erp, crm)
    i = fr(client, ed, "Order feed", "INTERFACE")
    assert put_iface(client, ed, i, crm, erp, [s["order"]]).status_code == 200
    lnk(client, ed, s["br1"], i)
    line = lines(client, ed)["flow_uncovered"]
    assert line["severity"] == "warning"
    assert [(r["br_system_flow_id"], r["de_number"], r["source_code"], r["target_code"]) for r in line["rows"]] == [
        (open_flow["br_system_flow_id"], s["invoice"]["de_number"], "SAP-ECC", "SF-CRM")]


def test_components_off_are_null_and_an_outsider_gets_404(client, ed, world):
    """A1: with only the base components on, every line that needs FR or APPLICATION is null, not empty;
    flow_uncovered drops to information with FR off. A project you cannot see is 404."""
    two_brs(client, ed)
    set_components(client, world, ed["p"], ["APPLICATION"])
    out = lines(client, ed)
    for code in ("br_without_fr", "fr_without_br", "fr_without_system", "fr_on_unused_system",
                 "fr_system_outside_its_brs"):
        assert out[code]["rows"] is None, code
    assert len(out["br_without_system"]["rows"]) == 2                          # its own component only
    assert out["flow_uncovered"] == {"code": "flow_uncovered", "severity": "information", "rows": []}
    assert len(out["br_without_output_de"]["rows"]) == 2 and out["de_unreferenced"]["rows"] == []
    set_components(client, world, ed["p"], ["FUNCTION_REQUIREMENT", "SOLUTION"])
    out = lines(client, ed)                                                    # solutions play no part any more
    assert out["br_without_system"]["rows"] is None and out["fr_without_system"]["rows"] is None
    assert len(out["br_without_fr"]["rows"]) == 2 and not [c for c in out if "solution" in c]
    set_components(client, world, ed["p"], [])
    assert lines(client, ed)["flow_uncovered"]["rows"] is None
    lines(client, ed, headers=ed["out"], expect=404)
