"""One-off for the first launch (history PS-6, PS-8, PS-14; Ben 2026-11-18): data use is step input / output, so every
live CRUD tick — entity (br_data_entity) and attribute (br_data_field) — retires once, and the analyses
hidden for the launch — the two organisation ones (PS-6) and the solution matrix (UF-3) — are switched off on the company defaults and in every live project.

Idempotent: a tick already retired and a rule already off are left alone, so a rerun writes only its LAUNCH_SCOPE_APPLIED
marker with zero counts. Every retire is the normal lifecycle soft delete with its own RECORD_DELETED event; every switch
is a CONTROL_RULE_CHANGED event with the decision as its reason. Nothing is hard-deleted; baselines keep their frozen CRUD rows.
The CRUD write routes stay open (launch-hide rule: the server is unchanged), so a tick written after this run is live.
Called only by scripts/apply_launch_scope.py."""
import getpass
import socket

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from models import AppUser, BrDataEntity, BrDataField, ControlRule, Project
from services import access, audit, control, lifecycle

APPLIED = "LAUNCH_SCOPE_APPLIED"
# hidden for the first launch → the decision, kept as the change's reason
RULES_OFF = {"org_impact_heatmap": "PS-6", "stakeholder_engagement": "PS-6", "solution_matrix": "UF-3"}
REASON_CRUD = "PS-14"


def _actor(db: Session, actor_email: str) -> AppUser:
    actor = db.scalars(select(AppUser).where(func.lower(AppUser.email) == actor_email.strip().lower())).one_or_none()
    if actor is None or not actor.is_active or not actor.is_platform_admin:
        raise SystemExit("--actor-email must be an active platform admin")
    return actor


def _retire_ticks(db: Session, actor_id: int, project_id: int, operator: str) -> tuple[int, int]:
    """Entity ticks are locked first, so no attribute tick can be added under them while this runs (its licence check
    waits on the lock); then attribute ticks retire before entity ticks (an entity tick with live attribute ticks is
    refused on screen, D-60b). No commit — the caller commits once per project."""
    detail = {"reason": REASON_CRUD, "operator": operator}
    entities = db.scalars(select(BrDataEntity).where(BrDataEntity.project_id == project_id, BrDataEntity.is_active)
                          .order_by(BrDataEntity.br_data_entity_id).with_for_update(of=BrDataEntity)).all()
    fields = db.scalars(select(BrDataField).where(BrDataField.project_id == project_id, BrDataField.is_active)
                        .order_by(BrDataField.br_data_field_id).with_for_update(of=BrDataField)).all()
    for row in fields:
        lifecycle.retire_row(db, actor_id, row, detail=detail)
    db.flush()                         # the attribute ticks reference their live entity tick (fk_brdf_licence)
    for row in entities:
        lifecycle.retire_row(db, actor_id, row, detail=detail)
    return len(entities), len(fields)


def _who(operator: str) -> dict:
    return {"operator": operator, "os_user": getpass.getuser(), "host": socket.gethostname()}


def _switch_off_house(db: Session, actor_id: int, operator: str) -> list[str]:
    """The company defaults' on / off is not editable on screen (CC-4), so this writes it here, audited like a house
    edit and naming who ran it. New projects copy these rows switched off."""
    done = []
    for r in db.scalars(select(ControlRule).where(ControlRule.project_id.is_(None), ControlRule.is_active,
                                                  ControlRule.analysis_code.in_(RULES_OFF)).with_for_update(of=ControlRule)):
        if not r.is_enabled:
            continue
        r.is_enabled, r.change_rationale, r.updated_by = False, RULES_OFF[r.analysis_code], actor_id
        audit.record(db, "CONTROL_RULE_CHANGED", actor_id=actor_id, project_id=None, target_table="control_rule",
                     target_id=r.control_rule_id,
                     detail={"house": True, **control._change_detail(r.analysis_code, {"is_enabled": (True, False)},
                                                                     RULES_OFF[r.analysis_code]), **_who(operator)})
        done.append(r.analysis_code)
    db.commit()
    return done


def _switch_off_project(db: Session, actor: AppUser, project_id: int) -> tuple[list[str], list[str]]:
    """Through the normal rule update (§7.13 maintain_control_rule), one rule at a time; a rule the update refuses is
    named and left as it is."""
    done, refused = [], []
    for r in db.scalars(select(ControlRule).where(ControlRule.project_id == project_id, ControlRule.is_active,
                                                  ControlRule.analysis_code.in_(RULES_OFF))
                        .order_by(ControlRule.analysis_code)).all():
        if not r.is_enabled:
            continue
        if not access.hold_for_script(db, project_id):    # B12: each commit gives the project back; hold it again
            db.rollback()
            refused.append(f"{r.analysis_code}: a request to remove the project is open")
            continue
        values = {f: getattr(r, f) for f in control.EDITABLE}
        values["is_enabled"] = False
        try:
            control.update_rule(db, actor, project_id, r.analysis_code, values, RULES_OFF[r.analysis_code], r.row_version)
            done.append(r.analysis_code)
        except HTTPException as e:
            db.rollback()
            refused.append(f"{r.analysis_code}: {e.detail}")
    return done, refused


def apply(db: Session, actor_email: str, operator: str) -> dict:
    operator = (operator or "").strip()
    if not operator:
        raise SystemExit("--operator names the person running this")
    actor = _actor(db, actor_email)
    out = {"house_rules_off": _switch_off_house(db, actor.app_user_id, operator), "projects": []}
    for p in db.scalars(select(Project).order_by(Project.project_id)).all():    # every tick; rules on live projects
        if not access.hold_for_script(db, p.project_id):                         # B12: run it again if cancelled
            db.commit()
            out["projects"].append({"project_id": p.project_id, "entity_ticks": 0, "attribute_ticks": 0,
                                    "rules_off": [], "refused": [], "skipped": True})
            continue
        entities, fields = _retire_ticks(db, actor.app_user_id, p.project_id, operator)
        db.commit()
        rules, refused = _switch_off_project(db, actor, p.project_id) if p.is_active else ([], [])
        row = {"project_id": p.project_id, "entity_ticks": entities, "attribute_ticks": fields,
               "rules_off": rules, "refused": refused}
        audit.record(db, APPLIED, actor_id=actor.app_user_id, project_id=p.project_id,
                     detail={**{k: v for k, v in row.items() if k != "project_id"}, **_who(operator)})
        db.commit()
        out["projects"].append(row)
    return out
