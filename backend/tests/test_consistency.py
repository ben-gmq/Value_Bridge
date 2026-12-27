from services import consistency
from services.consistency import consistency_check
from tests.test_scope_api import API, ed  # noqa: F401 — ed is a fixture


def test_the_report_carries_the_purge_and_the_fieldless_entity_lines(client, ed, db):
    r = client.post(f"{API}/projects/{ed['p']}/data-entities", headers=ed["h"], json={"de_name": "Lonely"})
    assert r.status_code == 201, r.text
    out = consistency_check(ed["p"], db)
    assert set(out) == {"purge_overdue", "entities_without_fields", "brsol_under_inactive",
                        "fr_under_inactive_solution", "appsol_under_inactive", "appnode_under_inactive",
                        "as_is_allocated", "as_is_support_by_to_be", "interface_under_inactive",
                        "entities_keys_only", "rows_in_off_component",
                        "process_missing_input", "process_missing_output", "as_is_support_on_to_be",
                        "brfr_under_inactive", "fr_solution_outside_its_brs",
                        "process_missing_data_in", "process_missing_order", "diagram_missing_external",
                        "project_without_dfd_rule", "dfd_rule_invalid",
                        "solution_phase_split_not_100", "solution_dependency_cycle",
                        "solution_phase_under_inactive", "solution_dependency_under_inactive",
                        "as_is_system_in_use", "fr_on_unused_system", "fr_system_outside_its_brs",
                        "step_decision_broken"}
    assert [e["de_name"] for e in out["entities_without_fields"]] == ["Lonely"]
    assert consistency_check(None, db)["entities_without_fields"] == []
    must_be_empty = {"brsol_under_inactive", "fr_under_inactive_solution", "appsol_under_inactive",
                     "appnode_under_inactive", "as_is_allocated", "interface_under_inactive",
                     "brfr_under_inactive",
                     "project_without_dfd_rule", "dfd_rule_invalid",
                     "solution_phase_split_not_100", "solution_dependency_cycle",
                     "solution_phase_under_inactive", "solution_dependency_under_inactive",
                     "as_is_system_in_use",
                     "step_decision_broken"}
    assert set(out) - consistency.INFORMATIONAL - consistency.WARNINGS \
        - consistency.FREEZE_BLOCKING_WARNINGS == must_be_empty
    assert all(out[k] == [] for k in must_be_empty)
    assert consistency.FREEZE_BLOCKING_WARNINGS == {"process_missing_input", "process_missing_output",
                                                  "rows_in_off_component",
                                                  "process_missing_data_in", "process_missing_order",
                                                  "diagram_missing_external"}
    assert "as_is_support_on_to_be" in consistency.INFORMATIONAL
    assert not consistency.FREEZE_BLOCKING_WARNINGS & (consistency.INFORMATIONAL | consistency.WARNINGS)
    none = consistency_check(None, db)
    assert none["process_missing_input"] == none["process_missing_output"] == []


def test_the_process_io_lines_name_a_process_with_no_input_or_output(client, ed, db):
    a = client.post(f"{API}/projects/{ed['p']}/bfc-nodes", headers=ed["h"], json={"node_name": "Sales"}).json()
    b = client.post(f"{API}/projects/{ed['p']}/bfc-nodes", headers=ed["h"],
                    json={"node_name": "Orders", "parent_bfc_node_id": a["bfc_node_id"]}).json()
    s = client.post(f"{API}/projects/{ed['p']}/bfc-nodes", headers=ed["h"],
                    json={"node_name": "Take order", "parent_bfc_node_id": b["bfc_node_id"], "is_process": True}).json()
    out = consistency_check(ed["p"], db)
    assert [x["bfc_node_id"] for x in out["process_missing_input"]] == [s["bfc_node_id"]]
    assert [x["bfc_node_id"] for x in out["process_missing_output"]] == [s["bfc_node_id"]]
    de = client.post(f"{API}/projects/{ed['p']}/data-entities", headers=ed["h"], json={"de_name": "Order"}).json()
    for direction in ("I", "O"):
        r = client.post(f"{API}/bfc-nodes/{s['bfc_node_id']}/data-entities", headers=ed["h"],
                        json={"data_entity_id": de["data_entity_id"], "direction": direction})
        assert r.status_code == 201, r.text
    out = consistency_check(ed["p"], db)
    assert out["process_missing_input"] == out["process_missing_output"] == []
