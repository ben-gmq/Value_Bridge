"""G2 — input / output replaces CRUD on the server (history PS-8, PS-14, PS-6; docs/VB_remaining_work.md G2).

Grade 2: a wrong figure reaches a scope review or a control panel and is corrected once someone checks it. Each reader
is proven on step I/O written with no CRUD tick at all; the one-off script is proven to retire every tick, audited, to
be idempotent, and to free a removal the ticks used to refuse.

Deliberately uncovered: a CRUD tick written through the still-open write routes after the script has run (the routes
stay open by decision; the screens hide them); the master-data and used-by readers are covered in test_control_c and
test_scope_api."""
import pytest
from sqlalchemy import func, select

from models import AuditEvent, BrDataEntity, BrDataField, ControlRule
from services import launch_scope
from tests.test_application_api import app, as_is_steps, support
from tests.test_br_attributes import save, w  # noqa: F401 — w is a fixture
from tests.test_br_flows import flow
from tests.br_system_rows import name
from tests.test_control_b import mig
from tests.test_dfd_api import io
from tests.test_reports_coverage import lines, nums
from tests.test_scope_api import API, ed, entity, node  # noqa: F401 — ed is a fixture
from tests.test_step_retire import _br

ADMIN = "admin@example.test"


def _area_step(client, ed, area, name):
    top = node(client, ed, area)
    group = node(client, ed, f"{area} group", top["bfc_node_id"])
    return node(client, ed, name, group["bfc_node_id"], is_process=True)


# ---- the readers ---------------------------------------------------------------------------------------------------
def test_coverage_reads_the_step_output_and_counts_an_entity_used_on_either_chart(client, ed):
    take = _area_step(client, ed, "Sales", "Take order")
    br = _br(client, ed, take["bfc_node_id"])
    order, old, spare = (entity(client, ed, n) for n in ("Sales order", "Old ledger", "Spare"))
    io(client, ed, take, order, "I")
    out = lines(client, ed)
    assert br["br_number"] in nums(out["br_without_output_de"], "br_number")      # an input alone is no output
    io(client, ed, take, order, "O")
    key_in, _ = as_is_steps(client, ed)
    io(client, ed, key_in, old, "I")                                               # apple #1: as-is use counts
    out = lines(client, ed)
    assert br["br_number"] not in nums(out["br_without_output_de"], "br_number")
    assert nums(out["de_unreferenced"], "de_number") == [spare["de_number"]]


def test_migration_map_reads_to_be_step_io_and_targets_come_from_the_requirements_on_those_steps(client, ed):
    take = _area_step(client, ed, "Sales", "Take order")
    key_in, _ = as_is_steps(client, ed)
    customer, promo = entity(client, ed, "Customer"), entity(client, ed, "Promotion")
    io(client, ed, take, customer, "I")
    io(client, ed, take, promo, "O")
    io(client, ed, key_in, customer, "I")
    ecc, new = app(client, ed, "ECC", "SAP ECC", "AS_IS"), app(client, ed, "NEW", "New platform", "TO_BE")
    assert support(client, ed, key_in["bfc_node_id"], ecc).status_code == 201
    br = _br(client, ed, take["bfc_node_id"])
    name(client, ed, br, new, "FIT")
    name(client, ed, br, ecc)                                                      # as-is only: never a future system
    name(client, ed, br, app(client, ed, "CRM", "CRM", "TO_BE"), "NOT_USED", "Too costly")
    out = mig(client, ed)
    assert out["headline"]["in_scope"] == 2
    assert [e["de_name"] for e in out["new_data"]] == ["Promotion"]
    (row,) = out["entities"]
    assert (row["de_name"], [a["application_code"] for a in row["sources"]],
            [a["application_code"] for a in row["targets"]]) == ("Customer", ["ECC"], ["NEW"])   # apple #4


def test_a_flow_of_an_entity_the_step_takes_in_is_not_flagged(client, ed):
    take = _area_step(client, ed, "Sales", "Take order")
    br = _br(client, ed, take["bfc_node_id"])
    used, other = entity(client, ed, "Customer"), entity(client, ed, "Ledger")
    io(client, ed, take, used, "I")
    a, b = app(client, ed, "A", "System A", "TO_BE"), app(client, ed, "B", "System B", "TO_BE")
    assert "flow_entity_not_used_by_br" not in flow(client, ed, br, used, a, b)["info"]
    assert "flow_entity_not_used_by_br" in flow(client, ed, br, other, a, b)["info"]


# ---- the one-off script --------------------------------------------------------------------------------------------
def _live(db, model):
    db.expire_all()
    return db.scalar(select(func.count()).select_from(model).where(model.is_active))


def test_the_script_retires_every_tick_audited_switches_the_hidden_rules_off_and_a_rerun_changes_nothing(
        client, ed, w, db):
    save(client, ed, w["br1"], [(w["invoice"], "R"), (w["order"], "C")], [(w["oid"], "C"), (w["amt"], "C")])
    s1_io = {(r["data_entity_id"], r["direction"]): r for r in client.get(
        f"{API}/bfc-nodes/{w['s1']['bfc_node_id']}/data-entities", headers=ed["h"]).json()}
    held = s1_io[(w["invoice"]["data_entity_id"], "I")]
    url = f"{API}/bfc-nodes/{w['s1']['bfc_node_id']}/data-entities/{held['bfc_node_data_entity_id']}"
    assert client.delete(url, headers=ed["h"], params={"row_version": held["row_version"]}).status_code == 409
    entities, fields = _live(db, BrDataEntity), _live(db, BrDataField)
    assert entities == 4 and fields == 2

    out = launch_scope.apply(db, ADMIN, "Test operator")
    assert (_live(db, BrDataEntity), _live(db, BrDataField)) == (0, 0)
    mine = next(p for p in out["projects"] if p["project_id"] == ed["p"])
    assert (mine["entity_ticks"], mine["attribute_ticks"]) == (4, 2)
    assert sorted(mine["rules_off"]) == sorted(launch_scope.RULES_OFF) and mine["refused"] == []
    assert sorted(out["house_rules_off"]) == sorted(launch_scope.RULES_OFF)
    db.expire_all()
    deleted = db.scalars(select(AuditEvent).where(AuditEvent.project_id == ed["p"],
                                                  AuditEvent.event_type == "RECORD_DELETED",
                                                  AuditEvent.target_table.in_(("br_data_entity", "br_data_field"))))
    assert sorted(e.target_table for e in deleted if e.detail.get("reason") == "PS-14") == \
        ["br_data_entity"] * 4 + ["br_data_field"] * 2
    rules = db.scalars(select(ControlRule).where(ControlRule.analysis_code.in_(launch_scope.RULES_OFF),
                                                 ControlRule.is_active)).all()
    assert rules and all(not r.is_enabled and r.change_rationale == launch_scope.RULES_OFF[r.analysis_code] for r in rules)
    changed = db.scalar(select(func.count()).select_from(AuditEvent).where(
        AuditEvent.event_type == "CONTROL_RULE_CHANGED", AuditEvent.project_id == ed["p"]))
    assert changed == len(launch_scope.RULES_OFF) == 3                # the solution matrix too (UF-3)
    house = db.scalars(select(AuditEvent).where(AuditEvent.event_type == "CONTROL_RULE_CHANGED",
                                                AuditEvent.project_id.is_(None))).all()
    assert len(house) == 3 and all(e.detail.get("house") and e.detail.get("operator") == "Test operator"
                                   for e in house)
    assert all(r.row_version > 1 for r in rules if r.project_id is None)
    # the step I/O stays (it is the record now), and the removal the ticks refused goes through
    assert client.get(f"{API}/data-entities/{w['invoice']['data_entity_id']}/business-requirements",
                      headers=ed["h"]).json()
    assert client.delete(url, headers=ed["h"], params={"row_version": held["row_version"]}).status_code == 204

    again = launch_scope.apply(db, ADMIN, "Test operator")
    assert again["house_rules_off"] == []
    assert all((p["entity_ticks"], p["attribute_ticks"], p["rules_off"]) == (0, 0, []) for p in again["projects"])
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(AuditEvent).where(
        AuditEvent.event_type == "LAUNCH_SCOPE_APPLIED", AuditEvent.project_id == ed["p"])) == 2


def test_the_script_needs_an_active_platform_admin_and_an_operator(client, ed, db):
    for email, operator in (("nobody@example.test", "Op"), (ADMIN, "  ")):
        with pytest.raises(SystemExit):
            launch_scope.apply(db, email, operator)
