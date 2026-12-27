from tests.test_application_api import app
from tests.test_br_fr import lnk, rows, set_components, two_brs, unlnk
from tests.br_system_rows import name, none_needed
from tests.test_function_requirement_api import fr
from tests.test_scope_api import API, ed, node  # noqa: F401 — ed is a fixture
from tests.test_step_retire import _br


def report(client, ed, headers=None, expect=200):
    r = client.get(f"{API}/projects/{ed['p']}/traceability", headers=headers or ed["rv"])
    assert r.status_code == expect, r.text
    return r.json()


def _set_status(client, ed, s, status):
    cur = client.get(f"{API}/solutions/{s['solution_id']}", headers=ed["h"]).json()
    r = client.patch(f"{API}/solutions/{s['solution_id']}", headers=ed["h"],
                     json={"row_version": cur["row_version"], "status_code": status})
    assert r.status_code == 200, r.text


def test_an_fr_on_two_brs_is_two_rows_grouped_by_type_in_behaviour_order(client, ed):
    b1, b2, _, _ = two_brs(client, ed)
    feed = fr(client, ed, "Order feed", "INTERFACE")
    form = fr(client, ed, "Order form", "FORM")
    for b in (b2, b1):
        lnk(client, ed, b, feed)
    lnk(client, ed, b1, form)
    out = report(client, ed)
    assert [g["behaviour"] for g in out["groups"]] == ["FORM", "INTERFACE"]
    feed_rows = out["groups"][1]["rows"]
    assert [r["br_number"] for r in feed_rows] == [b1["br_number"], b2["br_number"]]
    assert {r["fr_number"] for r in feed_rows} == {feed["fr_number"]}
    assert feed_rows[0]["step_name"] == "Take order" and feed_rows[1]["step_name"] == "Approve order"
    assert out["untraced"] == []


def test_an_fr_on_a_brs_system_but_not_linked_is_no_row_and_untraced_is_listed(client, ed):
    b1, _, _, _ = two_brs(client, ed)
    a = app(client, ed, "PORTAL", "Order portal", "TO_BE")
    name(client, ed, b1, a, "FIT")
    loose = fr(client, ed, "Portal page", application_id=a["application_id"])
    out = report(client, ed)
    assert out["groups"] == []
    assert [(r["fr_number"], r["system"]["application_code"], r["system_fit"]) for r in out["untraced"]] == [
        (loose["fr_number"], "PORTAL", None)]


def test_each_row_carries_the_frs_system_and_that_brs_verdict_on_it(client, ed):
    b1, b2, _, s2 = two_brs(client, ed)
    step = node(client, ed, "Ship order", s2["parent_bfc_node_id"], is_process=True)
    b3 = _br(client, ed, step["bfc_node_id"])
    a = app(client, ed, "PORTAL", "Order portal", "TO_BE")
    name(client, ed, b1, a, "GAP")
    name(client, ed, b2, a, "NOT_USED", "Too costly")
    f, i = fr(client, ed, "Portal page", application_id=a["application_id"]), fr(client, ed, "Order feed", "INTERFACE")
    for b in (b1, b2, b3):
        lnk(client, ed, b, f)
    lnk(client, ed, b1, i)
    groups = {g["behaviour"]: g["rows"] for g in report(client, ed)["groups"]}
    assert {r["br_number"]: r["system_fit"] for r in groups["FORM"]} == {
        b1["br_number"]: "GAP", b2["br_number"]: "NOT_USED", b3["br_number"]: None}
    assert groups["FORM"][0]["system"] == {"application_id": a["application_id"], "application_code": "PORTAL",
                                           "application_name": "Order portal"}
    assert [(r["system"], r["system_fit"], r["is_interface"]) for r in groups["INTERFACE"]] == [(None, None, True)]
    assert not any(r["is_interface"] for r in groups["FORM"])


def test_requirements_marked_no_system_needed_are_listed(client, ed):
    b1, _, _, _ = two_brs(client, ed)
    none_needed(client, ed, b1)
    assert [(r["br_number"], r["step_name"]) for r in report(client, ed)["no_system_needed"]] == [
        (b1["br_number"], "Take order")]
    none_needed(client, ed, b1, False)
    assert report(client, ed)["no_system_needed"] == []


def test_components_off_are_null_not_empty(client, ed, world):
    b1, _, _, _ = two_brs(client, ed)
    set_components(client, world, ed["p"], ["APPLICATION"])
    out = report(client, ed)
    assert (out["groups"], out["untraced"], out["no_system_needed"]) == (None, None, None)
    set_components(client, world, ed["p"], ["FUNCTION_REQUIREMENT"])
    lnk(client, ed, b1, fr(client, ed))
    out = report(client, ed)
    row = out["groups"][0]["rows"][0]
    assert (row["system"], row["system_fit"]) == (None, None) and out["no_system_needed"] is None
    set_components(client, world, ed["p"], ["FUNCTION_REQUIREMENT", "APPLICATION"])
    assert report(client, ed)["no_system_needed"] == []


def test_unlinked_and_retired_rows_move_out_and_an_outsider_gets_404(client, ed):
    b1, _, _, _ = two_brs(client, ed)
    f = fr(client, ed)
    lnk(client, ed, b1, f)
    unlnk(client, ed, b1, rows(client, ed, b1)[0])
    out = report(client, ed)
    assert out["groups"] == [] and [r["fr_number"] for r in out["untraced"]] == [f["fr_number"]]
    cur = client.get(f"{API}/function-requirements/{f['fr_id']}", headers=ed["h"]).json()
    r = client.delete(f"{API}/function-requirements/{f['fr_id']}", headers=ed["h"],
                      params={"row_version": cur["row_version"]})
    assert r.status_code == 204, r.text
    assert report(client, ed)["untraced"] == []
    report(client, ed, headers=ed["out"], expect=404)
