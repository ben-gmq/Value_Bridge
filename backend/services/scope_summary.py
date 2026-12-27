from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from models import (Application, BfcNode, BrFunctionRequirement, BusinessRequirement, DataEntity,
                    FunctionRequirement, OrgRole, OrgUnit)
from services import baseline, br_systems, effort, fr_trace, issue as issue_service, process_flow
from services.consistency import consistency_check
from services.interface import INTERFACE

LEVELS = 5


def _area(hier_code: str) -> str:
    return hier_code.split(".", 1)[0]


def summary(db: Session, project_id: int) -> dict:
    nodes = db.scalars(select(BfcNode).where(BfcNode.project_id == project_id, BfcNode.is_active,
                                             BfcNode.bfc_set_code == "TO_BE")).all()
    areas = {n.hier_code: n for n in nodes if n.level_no == 1}
    area_of = {n.bfc_node_id: _area(n.hier_code) for n in nodes if n.is_process}
    brs = [b for b in db.scalars(select(BusinessRequirement).where(BusinessRequirement.project_id == project_id,
                                                                 BusinessRequirement.is_active)).all()
           if b.bfc_node_id in area_of]
    live_frs = {f.fr_id: f for f in db.scalars(select(FunctionRequirement).where(
        FunctionRequirement.project_id == project_id, FunctionRequirement.is_active)).all()}
    frs_of: dict[int, set[int]] = {}
    for link in db.scalars(select(BrFunctionRequirement).where(BrFunctionRequirement.project_id == project_id,
                                                             BrFunctionRequirement.is_active)):
        if link.fr_id in live_frs:
            frs_of.setdefault(link.br_id, set()).add(link.fr_id)
    with_system = {b for b, _ in br_systems.future_pairs(db, project_id)}

    rows = {code: {"hier_code": code, "name": n.node_name, "processes": 0, "brs": 0, "confirmed": 0, "with_fr": 0,
                   "with_system": 0, "levels": [0] * LEVELS, "fr_ids": set()} for code, n in areas.items()}
    for code in area_of.values():
        if code in rows:
            rows[code]["processes"] += 1
    for n in nodes:
        if _area(n.hier_code) in rows:
            rows[_area(n.hier_code)]["levels"][n.level_no - 1] += 1
    for b in brs:
        r = rows.get(area_of[b.bfc_node_id])
        if r is None:
            continue
        r["brs"] += 1
        r["confirmed"] += b.is_agreed
        r["with_fr"] += b.br_id in frs_of
        r["with_system"] += b.br_id in with_system
        r["fr_ids"] |= frs_of.get(b.br_id, set())
    left_out = effort.left_out_fr_ids(db, project_id)

    def days(ids) -> float:
        return float(sum((live_frs[i].effort_days or Decimal(0)) for i in ids if i not in left_out))

    out = []
    for r in sorted(rows.values(), key=lambda x: x["hier_code"]):
        ids = r.pop("fr_ids")
        r["frs"] = len(ids)
        r["effort_days"] = days(ids)
        out.append(r)
    traced = fr_trace.traced_fr_ids(db, project_id) & set(live_frs)
    totals = {k: sum(r[k] for r in out) for k in ("processes", "brs", "confirmed", "with_fr", "with_system")}
    totals["frs"] = len(live_frs)
    totals["frs_traced"] = len(traced)
    totals["frs_without_br"] = len(set(live_frs) - traced)
    totals["effort_days"] = days(live_frs)
    totals["traced_effort_days"] = days(traced)
    totals["untraced_effort_days"] = days(set(live_frs) - traced)

    ready = process_flow.readiness(db, project_id, "TO_BE")
    for r in out:
        r["not_ready_red"] = r["not_ready_amber"] = 0
    by_code = {r["hier_code"]: r for r in out}
    for node_id, p in ready["processes"].items():
        r = by_code.get(area_of.get(node_id))
        if r is not None and p["light"] != process_flow.READY:
            r["not_ready_red" if p["light"] == process_flow.NOT_READY else "not_ready_amber"] += 1
    totals["dfd_on"] = ready["rule_applies"]
    for k in ("not_ready_red", "not_ready_amber"):
        totals[k] = sum(r[k] for r in out) if ready["rule_applies"] else None
    report = consistency_check(project_id, db)
    errors, blocking, warnings = baseline.gate_report(report)
    totals["entities_without_fields"] = len(report["entities_without_fields"])
    totals["entities_keys_only"] = len(report["entities_keys_only"])
    totals["freeze_errors"] = sum(len(v) for v in errors.values())
    totals["freeze_blocking"] = sum(len(v) for v in blocking.values())
    totals["freeze_warnings"] = sum(len(v) for v in warnings.values())
    counts = issue_service.open_counts(issue_service.list_issues(db, project_id, open_only=True))
    totals["issues_open"], totals["issues_critical"] = counts["open"], counts["critical"]
    totals["levels"] = [sum(r["levels"][i] for r in out) for i in range(LEVELS)]
    totals["interfaces"] = sum(f.fr_type_behaviour == INTERFACE for f in live_frs.values())
    for key, model in (("entities", DataEntity), ("systems", Application), ("org_units", OrgUnit), ("org_roles", OrgRole)):
        totals[key] = db.scalar(select(func.count()).select_from(model).where(model.project_id == project_id, model.is_active))
    return {"areas": out, "totals": totals}
