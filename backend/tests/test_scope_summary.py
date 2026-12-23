"""The project dashboard's scope figures (services/scope_summary.py), over the showcase demo project, whose
numbers are counted by hand from seeds/demo_showcase.py: which process each FR was created on, and which
system each requirement names."""
from sqlalchemy import select

from models import AppUser, BrFunctionRequirement, BusinessRequirement, FunctionRequirement
from tests.conftest import PW

API = "/api/v1"


def _summary(client, world, db):
    from seeds.demo_showcase import build_showcase
    admin = db.scalar(select(AppUser).where(AppUser.email == "admin@example.test"))
    pid = build_showcase(db, admin, "example.test", PW)
    r = client.get(f"{API}/projects/{pid}/scope-summary", headers=world["admin"])
    assert r.status_code == 200, r.text
    return pid, r.json()


def test_figures_per_area_match_the_seed(client, world, db):
    _, s = _summary(client, world, db)
    by = {a["name"]: a for a in s["areas"]}
    assert list(by) == ["Sales", "Procurement", "Logistics", "Finance"]
    # (processes, requirements, reaching an FR, with a system, distinct FRs)
    assert {k: (a["processes"], a["brs"], a["with_fr"], a["with_system"], a["frs"]) for k, a in by.items()} == {
        "Sales": (7, 7, 6, 6, 7),             # Cancel order: added after v1.0, no system or FR
        "Procurement": (5, 5, 4, 5, 4),       # Evaluate supplier: a system, no FR
        "Logistics": (6, 6, 4, 6, 4),         # Count stock and Adjust stock: no FR
        "Finance": (7, 7, 5, 5, 7),           # Close the month: no system needed; Issue credit note: a bare draft
    }
    t = s["totals"]
    assert (t["processes"], t["brs"], t["with_fr"], t["with_system"], t["frs"], t["frs_without_br"]) == (25, 25, 19, 22, 22, 0)
    assert t["effort_days"] == sum(a["effort_days"] for a in s["areas"]) > 0


def test_unlinking_an_fr_drops_reach_and_counts_it_as_untraced(client, world, db):
    pid, before = _summary(client, world, db)
    fr = db.scalar(select(FunctionRequirement).where(FunctionRequirement.project_id == pid,
                                                    FunctionRequirement.fr_name == "Supplier scorecard"))
    link = db.scalar(select(BrFunctionRequirement).where(BrFunctionRequirement.fr_id == fr.fr_id,
                                                        BrFunctionRequirement.is_active))
    r = client.delete(f"{API}/business-requirements/{link.br_id}/function-requirements/{link.br_function_requirement_id}",
                      headers=world["admin"], params={"row_version": link.row_version})       # soft (VB law 1)
    assert r.status_code == 200, r.text
    after = client.get(f"{API}/projects/{pid}/scope-summary", headers=world["admin"]).json()
    proc = lambda s: next(a for a in s["areas"] if a["name"] == "Procurement")      # noqa: E731
    assert (proc(after)["with_fr"], proc(after)["frs"]) == (proc(before)["with_fr"] - 1, proc(before)["frs"] - 1)
    assert after["totals"]["frs"] == before["totals"]["frs"]                    # still live, only untraced
    assert after["totals"]["frs_without_br"] == before["totals"]["frs_without_br"] + 1


def test_the_total_row_counts_a_shared_fr_once_and_keeps_untraced_effort_apart(client, world, db):
    """sara M2: an FR traced from two areas is in both area rows but once in the total; an untraced FR is in none."""
    pid, before = _summary(client, world, db)
    h = world["admin"]
    sales_br = db.scalar(select(BusinessRequirement).where(BusinessRequirement.project_id == pid,
                                                           BusinessRequirement.br_statement.like("Decide acceptance%")))
    shared = db.scalar(select(FunctionRequirement).where(FunctionRequirement.project_id == pid,
                                                        FunctionRequirement.fr_name == "Payment file to bank"))   # Procurement
    r = client.post(f"{API}/business-requirements/{sales_br.br_id}/function-requirements", headers=h,
                    json={"fr_id": shared.fr_id, "coverage_note": None})
    assert r.status_code == 201, r.text
    link = db.scalar(select(BrFunctionRequirement).where(BrFunctionRequirement.fr_id == db.scalar(
        select(FunctionRequirement.fr_id).where(FunctionRequirement.project_id == pid,
                                                FunctionRequirement.fr_name == "Supplier scorecard")),
        BrFunctionRequirement.is_active))
    assert client.delete(f"{API}/business-requirements/{link.br_id}/function-requirements/{link.br_function_requirement_id}",
                         headers=h, params={"row_version": link.row_version}).status_code == 200
    s = client.get(f"{API}/projects/{pid}/scope-summary", headers=h).json()
    t = s["totals"]
    assert sum(a["frs"] for a in s["areas"]) == t["frs_traced"] + 1                   # the shared FR, twice in the rows
    assert t["frs_traced"] + t["frs_without_br"] == t["frs"]
    assert t["traced_effort_days"] + t["untraced_effort_days"] == t["effort_days"] == before["totals"]["effort_days"]
    assert t["untraced_effort_days"] > 0


def test_effort_leaves_out_a_system_not_used_everywhere_and_agrees_with_the_effort_page(client, world, db):
    """SB-12: tile, area rows and total row drop the same FRs the effort page's headline drops; the FR counts keep them."""
    pid, before = _summary(client, world, db)
    h = world["admin"]
    fr = db.scalar(select(FunctionRequirement).where(FunctionRequirement.project_id == pid,
                                                     FunctionRequirement.fr_name == "Pick list"))         # on WMS
    days = float(fr.effort_days)
    br = db.scalar(select(BusinessRequirement).join(BrFunctionRequirement, BrFunctionRequirement.br_id == BusinessRequirement.br_id)
                   .where(BrFunctionRequirement.fr_id == fr.fr_id, BrFunctionRequirement.is_active))
    assert days > 0

    def read():
        s = client.get(f"{API}/projects/{pid}/scope-summary", headers=h).json()
        page = client.get(f"{API}/projects/{pid}/effort-summary", headers=h).json()
        assert s["totals"]["effort_days"] == float(page["total_days"])                                  # tile = effort page
        assert s["totals"]["traced_effort_days"] + s["totals"]["untraced_effort_days"] == s["totals"]["effort_days"]
        return s

    def verdict(code, reason=None):
        url = f"{API}/business-requirements/{br.br_id}/applications"
        row = next(x for x in client.get(url, headers=h).json() if x["application_code"] == "WMS")
        r = client.patch(f"{url}/{row['br_application_id']}", headers=h,
                         json={"row_version": row["row_version"], "fit_code": code, "fit_reason": reason})
        assert r.status_code == 200, r.text

    linked = read()
    verdict("NOT_USED", "Picking stays on paper")
    after = read()
    assert after["totals"]["effort_days"] == before["totals"]["effort_days"] - days
    assert sum(a["effort_days"] for a in after["areas"]) == after["totals"]["traced_effort_days"]    # no FR in two areas here
    assert after["totals"]["with_system"] == linked["totals"]["with_system"] - 1
    assert [a["frs"] for a in after["areas"]] == [a["frs"] for a in linked["areas"]]
    for k in ("frs", "frs_traced", "frs_without_br"):
        assert after["totals"][k] == linked["totals"][k]
    verdict("FIT")
    assert read() == linked


def test_the_panel_counts_agree_with_the_lists_they_open(client, world, db):
    """UF-1: a dashboard panel shows the length of the list it links to, live rows only."""
    pid, s = _summary(client, world, db)
    h, t = world["admin"], s["totals"]
    rows = lambda path, **q: client.get(f"{API}/projects/{pid}/{path}", headers=h, params=q).json()      # noqa: E731
    assert (t["entities"], t["systems"], t["org_units"], t["org_roles"]) == tuple(
        len(rows(x)) for x in ("data-entities", "applications", "org-units", "org-roles"))
    assert min(t["entities"], t["systems"], t["org_units"], t["org_roles"], t["interfaces"]) > 0
    assert t["interfaces"] == sum(f["fr_type_behaviour"] == "INTERFACE" for f in rows("function-requirements"))
    chart = [n for n in rows("bfc-tree", bfc_set="TO_BE") if n["is_active"]]
    assert t["levels"] == [sum(n["level_no"] == i for n in chart) for i in range(1, 6)]
    assert t["levels"][0] == len(s["areas"]) and sum(t["levels"]) == len(chart)
    sales = next(a for a in s["areas"] if a["name"] == "Sales")
    assert sales["levels"] == [sum(n["level_no"] == i and n["hier_code"].split(".")[0] == sales["hier_code"] for n in chart)
                               for i in range(1, 6)]

    unused = client.post(f"{API}/projects/{pid}/data-entities", headers=h, json={"de_name": "Never used"})
    assert unused.status_code == 201, unused.text
    read = lambda: client.get(f"{API}/projects/{pid}/scope-summary", headers=h).json()["totals"]["entities"]  # noqa: E731
    assert read() == t["entities"] + 1
    e = unused.json()
    assert client.delete(f"{API}/data-entities/{e['data_entity_id']}", headers=h,
                         params={"row_version": e["row_version"]}).status_code == 204
    assert read() == t["entities"]                                                       # a retired one is not counted
