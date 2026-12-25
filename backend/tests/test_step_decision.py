"""What happens after a process (CS-1…CS-4): a question and its cases. Grade 2 — a client reads the diamond, and a baseline
freezes it. The canvas is not covered here (seen in a browser)."""
import pytest
from alembic import command
from sqlalchemy.exc import DBAPIError

from models import Baseline, BfcNode
from services import baseline, bfc, consistency
from tests.test_baseline import bid, diff, freeze, scope
from tests.test_br_systems import changes, x
from tests.test_dfd_api import area, as_is_root, completeness, graph, io, names, starts, trigger  # noqa: F401
from tests.test_dfd_rule import set_rule
from tests.test_migration_0053 import _cfg, owner, q  # noqa: F401 — owner is a fixture
from tests.test_scope_api import API, ed, entity, node, tree  # noqa: F401 — ed is a fixture
from tests.test_step_retire import preview, restore, retire


def get(client, ed, step):
    r = client.get(f"{API}/bfc-nodes/{step['bfc_node_id']}/decision", headers=ed["rv"])
    assert r.status_code == 200, r.text
    return r.json()


def put(client, ed, step, question, *cases, expect=200, version=None, headers=None):
    """cases: (label, next step | None) or (label, next, id of the case renamed)."""
    body = {"row_version": version or get(client, ed, step)["row_version"], "question": question,
            "cases": [{"case_label": c[0], "next_bfc_node_id": c[1] and c[1]["bfc_node_id"],
                       **({"bfc_node_case_id": c[2]} if len(c) > 2 else {})} for c in cases]}
    r = client.put(f"{API}/bfc-nodes/{step['bfc_node_id']}/decision", headers=headers or ed["h"], json=body)
    assert r.status_code == expect, r.text
    return r.json()


def told(d):
    return [(c["case_label"], c["next_node"] and c["next_node"]["node_name"]) for c in d["cases"]]


@pytest.fixture
def credit(client, ed, area):  # noqa: F811
    """Order capture: Receive order, Check credit; plus Create order and Reject request."""
    p = area["parent"]["bfc_node_id"]
    return {**area, "ok": node(client, ed, "Create order", p, is_process=True),
            "no": node(client, ed, "Reject request", p, is_process=True)}


# ---- saving ----------------------------------------------------------------------------------------------------------

def test_a_condition_is_entered_on_the_process_that_decides_and_the_next_one_says_where_it_comes_from(client, ed, credit):
    s = credit
    assert get(client, ed, s["s2"]) | {"row_version": 0} == {
        "bfc_node_id": s["s2"]["bfc_node_id"], "row_version": 0, "question": None, "cases": [], "comes_from": []}
    d = put(client, ed, s["s2"], " Credit OK? ", ("Yes", s["ok"]), ("No", s["no"]))
    assert (d["question"], told(d)) == ("Credit OK?", [("Yes", "Create order"), ("No", "Reject request")])
    (came,) = get(client, ed, s["no"])["comes_from"]
    assert (came["from_node"]["node_name"], came["question"], came["case_label"]) == ("Check credit", "Credit OK?", "No")


def test_cases_are_changed_reordered_renamed_swapped_and_removed_keeping_their_rows(client, ed, credit):
    s = credit
    d = put(client, ed, s["s2"], "Credit OK?", ("Yes", s["ok"]), ("No", s["no"]))
    yes, no = (c["bfc_node_case_id"] for c in d["cases"])
    d = put(client, ed, s["s2"], "Credit OK?", ("No", s["no"], yes), ("Yes", s["ok"], no))       # two labels swapped
    assert [c["bfc_node_case_id"] for c in d["cases"]] == [no, yes]
    d = put(client, ed, s["s2"], "Credit OK?", ("Yes, in full", s["ok"], yes), ("No", None))
    assert told(d) == [("Yes, in full", "Create order"), ("No", None)]                            # ends here
    assert [c["bfc_node_case_id"] for c in d["cases"]] == [yes, no]
    d = put(client, ed, s["s2"], None)
    assert (d["question"], d["cases"]) == (None, [])                                              # always
    d = put(client, ed, s["s2"], "Credit OK?", ("no", s["s1"]), ("Partly", s["ok"]))              # back to an earlier one
    assert d["cases"][0]["bfc_node_case_id"] == no and told(d)[0] == ("no", "Receive order")      # S1-7: the same row


def test_a_stale_version_is_refused_even_when_only_a_case_changed(client, ed, credit):
    s = credit
    v = put(client, ed, s["s2"], "Credit OK?", ("Yes", s["ok"]), ("No", s["no"]))["row_version"]
    assert put(client, ed, s["s2"], "Credit OK?", ("Yes", s["ok"]), ("No", None), version=v)["row_version"] > v
    put(client, ed, s["s2"], "Credit OK?", ("Yes", s["ok"]), ("No", s["no"]), version=v, expect=409)


def test_what_a_condition_refuses(client, ed, credit):
    s = credit
    ok, no = ("Yes", s["ok"]), ("No", s["no"])
    far = node(client, ed, "Bill", as_is_root(client, ed)["bfc_node_id"])
    far = node(client, ed, "Bill today", far["bfc_node_id"], is_process=True)
    for question, cases in ((None, (ok, no)), ("  ", (ok, no)), ("Q?", ()), ("Q?", (ok,)), ("Q?", (ok, (" yes ", s["no"]))),
                            ("Q?", (ok, (" ", s["no"]))), ("Q?", (ok, ("No", s["s2"]))), ("Q?", (ok, ("No", s["parent"]))),
                            ("Q?", (ok, ("No", far))), ("Q?", (ok, ("No", {"bfc_node_id": 999999}))),
                            ("Q?", [(str(i), None) for i in range(21)])):
        put(client, ed, s["s2"], question, *cases, expect=422)
    put(client, ed, s["parent"], "Q?", ok, no, expect=422)
    put(client, ed, s["s2"], "Q?", ok, no, expect=403, headers=ed["rv"])
    assert get(client, ed, s["s2"])["question"] is None


# ---- the diagram -----------------------------------------------------------------------------------------------------

def test_the_dfd_carries_the_decision_and_the_text_export_draws_a_diamond(client, ed, credit):
    s = credit
    other = node(client, ed, "Billing", s["l1"]["bfc_node_id"])
    bill = node(client, ed, "Send invoice", other["bfc_node_id"], is_process=True)
    put(client, ed, s["s2"], 'Credit "OK"?', ("Yes", s["ok"]), ("No", None), ("Later", bill))
    (d,) = graph(client, ed, s["parent"])["decisions"]
    assert told(d) == [("Yes", "Create order"), ("No", None), ("Later", "Send invoice")]
    g = graph(client, ed, other)
    assert g["decisions"] == [] and [a["case_label"] for a in g["arrivals"]] == ["Later"]
    assert graph(client, ed, s["parent"])["arrivals"] == []

    def text(n):
        r = client.get(f"{API}/bfc-nodes/{n['bfc_node_id']}/dfd/export", headers=ed["h"])
        assert r.status_code == 200, r.text
        return r.text
    me, t = s["s2"]["bfc_node_id"], text(s["parent"])
    assert f'q{me}{{"Credit #quot;OK#quot;?"}}' in t and f"s{me} --> q{me}" in t
    assert f'q{me} -->|"Yes"| s{s["ok"]["bfc_node_id"]}\n' in t and '(("Ends here"))' in t and "Send invoice" in t
    assert f'-->|"Later"| s{bill["bfc_node_id"]}\n' in text(other)


def test_a_case_starts_a_process_and_puts_it_in_order_but_is_not_data_to_read(client, world, ed, credit):
    """CS-4 (proposed): STARTED and ORDER are met, DATA_IN is not — so it still blocks the freeze."""
    s = credit
    set_rule(client, world, ed["p"], ["STARTED", "DATA_IN", "DATA_OUT", "ORDER"])
    io(client, ed, s["s1"], entity(client, ed, "Order"), "O")
    before = completeness(client, ed)
    assert {"Create order", "Reject request"} <= set(names(before["missing_input"])) & set(names(before["missing_order"]))
    put(client, ed, s["s2"], "Credit OK?", ("Yes", s["ok"]), ("No", s["no"]))
    after = completeness(client, ed)
    assert not {"Create order", "Reject request"} & set(names(after["missing_input"]))
    assert not {"Create order", "Reject request", "Check credit"} & set(names(after["missing_order"]))
    assert {"Create order", "Reject request"} <= set(names(after["missing_data_in"]))
    assert "Check credit" in names(after["missing_input"])                       # deciding does not start it


def test_a_case_that_leads_back_does_not_pull_the_loop_into_one_column(client, ed, credit):
    """Receive → Check → Create by data; a case of Create goes back to Receive. Reject is reached by a case alone, and its
    own case leads back to Check."""
    s = credit
    first, second = entity(client, ed, "Request"), entity(client, ed, "Result")
    for step, de, way in ((s["s1"], first, "O"), (s["s2"], first, "I"), (s["s2"], second, "O"), (s["ok"], second, "I")):
        io(client, ed, step, de, way)
    put(client, ed, s["ok"], "Correct?", ("Wrong", s["s1"]), ("Refused", s["no"]))
    put(client, ed, s["no"], "Try again?", ("Yes", s["s2"]), ("No", None))
    ranks = {p["node_name"]: p["rank"] for p in graph(client, ed, s["parent"])["processes"]}
    assert ranks == {"Receive order": 0, "Check credit": 1, "Create order": 2, "Reject request": 3}


# ---- retire, restore, demote, copy -----------------------------------------------------------------------------------

def test_a_case_retires_with_its_process_and_holds_the_one_it_leads_to(client, ed, db, credit):
    s = credit
    put(client, ed, s["s2"], "Credit OK?", ("Yes", s["ok"]), ("No", None))
    r = retire(client, ed, s["ok"]["bfc_node_id"])
    assert r.status_code == 409 and "'Yes' of" in r.json()["detail"] and "Check credit" in r.json()["detail"]
    owned = [o["label"] for o in preview(client, ed, s["s2"]["bfc_node_id"]).json()["owned"] if o["table"] == "bfc_node_case"]
    assert len(owned) == 2 and "ends here" in owned[1]
    assert retire(client, ed, s["s2"]["bfc_node_id"]).status_code == 204
    assert get(client, ed, s["ok"])["comes_from"] == []
    assert retire(client, ed, s["ok"]["bfc_node_id"]).status_code == 204
    r = restore(client, ed, s["s2"]["bfc_node_id"])
    assert r.status_code == 409 and "Create order" in r.json()["detail"]         # its next process first
    assert restore(client, ed, s["ok"]["bfc_node_id"]).status_code == 200
    assert restore(client, ed, s["s2"]["bfc_node_id"]).status_code == 200
    assert told(get(client, ed, s["s2"])) == [("Yes", "Create order"), ("No", None)]
    assert consistency.consistency_check(ed["p"], db)["step_decision_broken"] == []


def test_a_process_with_cases_in_or_out_cannot_become_a_summary_node(client, ed, db, credit):
    s = credit
    put(client, ed, s["s2"], "Credit OK?", ("Yes", s["ok"]), ("No", None))
    assert "2 cases" in bfc.step_blockers(db, db.get(BfcNode, s["s2"]["bfc_node_id"]))
    assert any(b.startswith("case 'Yes' of") for b in bfc.step_blockers(db, db.get(BfcNode, s["ok"]["bfc_node_id"])))


def test_the_dfd_cannot_be_switched_off_under_a_condition(client, ed, db, credit):
    from services import components
    put(client, ed, credit["s2"], "Credit OK?", ("Yes", credit["ok"]), ("No", None))
    n, codes = components.COMPONENT_ROWS["TO_BE_DFD"][-1](db, ed["p"])
    assert n == 2 and set(codes) == {credit["s2"]["hier_code"]}


def test_a_copied_chart_keeps_its_conditions(client, ed, credit):
    s = credit
    put(client, ed, s["s2"], "Credit OK?", ("Yes", s["ok"]), ("No", None))
    url = f"{API}/projects/{ed['p']}/bfc-sets/AS_IS/copy-from/TO_BE"
    p = client.post(url, headers=ed["h"], json={}).json()
    assert p["cases"] == 2
    r = client.post(url, headers=ed["h"], json={"confirm_hash": p["confirm_hash"]})
    assert r.status_code == 200, r.text
    new = next(n for n in tree(client, ed, bfc_set="AS_IS") if n["node_name"] == "Check credit" and n["bfc_set_code"] == "AS_IS")
    d = get(client, ed, new)
    assert d["question"] == "Credit OK?" and told(d) == [("Yes", "Create order"), ("No", None)]
    assert d["cases"][0]["next_node"]["bfc_set_code"] == "AS_IS"


# ---- the database, the freeze and the migrations ---------------------------------------------------------------------

def test_the_database_holds_the_rules_itself(client, ed, owner, credit):  # noqa: F811
    s = credit
    d = put(client, ed, s["s2"], "Credit OK?", ("Yes", s["ok"]), ("No", s["no"]))
    far = as_is_root(client, ed)
    yes = d["cases"][0]["bfc_node_case_id"]
    for change, why in (("case_label = ' '", "ck_bncase_label_not_blank"), ("case_label = ' NO '", "uq_bncase_label_live"),
                        ("next_bfc_node_id = bfc_node_id", "ck_bncase_not_itself"),
                        (f"next_bfc_node_id = {s['parent']['bfc_node_id']}", "fk_bncase_next_process"),
                        (f"next_bfc_node_id = {far['bfc_node_id']}", "fk_bncase_next"), ("seq_no = 0", "ck_bncase_seq")):
        with pytest.raises(DBAPIError, match=why):
            x(owner, f"UPDATE bfc_node_case SET {change} WHERE bfc_node_case_id = {yes}")
    for change, why in (("decision_question = ''", "ck_bfc_question_not_blank"),):
        with pytest.raises(DBAPIError, match=why):
            x(owner, f"UPDATE bfc_node SET {change} WHERE bfc_node_id = {s['s2']['bfc_node_id']}")
    with pytest.raises(DBAPIError, match="ck_bfc_question_process"):
        x(owner, f"UPDATE bfc_node SET decision_question = 'Q' WHERE bfc_node_id = {s['parent']['bfc_node_id']}")


def test_a_freeze_holds_the_condition_and_a_comparison_names_the_change(client, ed, db, owner):  # noqa: F811
    scope(client, ed)
    a, b = [n for n in tree(client, ed) if n["is_process"]][:2]
    put(client, ed, a, "Credit OK?", ("Yes", b), ("No", None))
    one = bid(freeze(client, ed))
    assert baseline.verify(db, db.get(Baseline, one))
    db.rollback()
    put(client, ed, a, "Credit good?", ("No", b), ("Yes", b))
    d = diff(client, ed, one, bid(freeze(client, ed)))
    assert [c for c, _ in changes(d, "bfc_node")] == ["CHANGED"]
    changed = next(c for c in d["entities"]["bfc_node_case"]["rows"] if c["change"] == "CHANGED")
    assert b["node_name"] in str(changed["after"]["next_bfc_node_id"])           # named, never a bare id
    for sql in ("UPDATE baseline_bfc_node_case SET case_label = 'x'", "DELETE FROM baseline_bfc_node_case"):
        with pytest.raises(DBAPIError):
            x(owner, sql)
    with pytest.raises(Exception, match="hash spec 9"):
        command.downgrade(_cfg(), "0098")


def test_the_app_role_cannot_delete_a_case(client, ed, db):
    from sqlalchemy import text
    for t in ("bfc_node_case", "baseline_bfc_node_case"):
        with pytest.raises(DBAPIError, match="permission denied"):
            db.execute(text(f"DELETE FROM {t}"))
        db.rollback()


def test_the_downgrades_refuse_while_a_condition_exists_and_round_trip_without(client, ed, db, owner, credit):  # noqa: F811
    s = credit
    db.close()
    command.downgrade(_cfg(), "0097")
    assert q(owner, "SELECT to_regclass('bfc_node_case') IS NULL")[0][0]
    command.upgrade(_cfg(), "head")
    put(client, ed, s["s2"], "Credit OK?", ("Yes", s["ok"]), ("No", None))
    with pytest.raises(Exception, match="cases exist"):
        command.downgrade(_cfg(), "0098")
