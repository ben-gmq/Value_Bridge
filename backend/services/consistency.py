from sqlalchemy.orm import Session

from services import (application, br_systems, components, consistency_data, dfd_rule, function_requirement, import_purge,
                      interface, phasing, solution, step_decision)

INFORMATIONAL = frozenset({"purge_overdue", "as_is_support_by_to_be",
                           "as_is_support_on_to_be"})
WARNINGS = frozenset({"entities_without_fields", "entities_keys_only",
                      "fr_solution_outside_its_brs",
                      br_systems.UNUSED_LINE, br_systems.OUTSIDE_LINE})
FREEZE_BLOCKING_WARNINGS = frozenset({"process_missing_input", "process_missing_output", "rows_in_off_component",
                                      "process_missing_data_in", "process_missing_order",
                                      "diagram_missing_external"})


def consistency_check(project_id: int | None, db: Session) -> dict[str, list]:
    return {
        "purge_overdue": import_purge.overdue(db, project_id),
        "entities_without_fields": (consistency_data.entities_without_fields(db, project_id)
                                    if project_id is not None else []),
        "entities_keys_only": (consistency_data.entities_keys_only(db, project_id)
                               if project_id is not None else []),
        "brsol_under_inactive": solution.brsol_under_inactive(db, project_id),
        "fr_under_inactive_solution": function_requirement.fr_under_inactive_solution(db, project_id),
        "brfr_under_inactive": function_requirement.brfr_under_inactive(db, project_id),
        "fr_solution_outside_its_brs": function_requirement.fr_solution_outside_its_brs(db, project_id),
        **application.consistency_lines(db, project_id),
        "as_is_system_in_use": br_systems.as_is_system_in_use(db, project_id),
        **br_systems.fr_lines(db, project_id),
        "interface_under_inactive": interface.interface_under_inactive(db, project_id),
        "rows_in_off_component": (components.rows_in_off_component(db, project_id)
                                  if project_id is not None else []),
        **_process_io(db, project_id),
        "project_without_dfd_rule": dfd_rule.without_rule(db, project_id),
        "dfd_rule_invalid": dfd_rule.invalid(db, project_id),
        "step_decision_broken": step_decision.broken(db, project_id),
        "as_is_support_on_to_be": application.support_on_to_be(db, project_id),
        "solution_phase_split_not_100": phasing.split_not_100(db, project_id),
        "solution_dependency_cycle": phasing.dependency_cycle(db, project_id),
        "solution_phase_under_inactive": phasing.split_under_inactive(db, project_id),
        "solution_dependency_under_inactive": phasing.dependency_under_inactive(db, project_id),
    }


def _process_io(db: Session, project_id: int | None) -> dict[str, list]:
    from services import process_flow
    keys = {f"process_{k}": k for k in process_flow.MISSING_KEYS.values()}
    if project_id is None:
        return {**{line: [] for line in keys}, "diagram_missing_external": []}
    gaps = process_flow.missing_io(db, project_id)
    return {**{line: gaps[k] for line, k in keys.items()},
            "diagram_missing_external": process_flow.diagrams_missing_external(db, project_id)}
