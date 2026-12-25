"""Soft delete and restore, in one place (§7.12 lifecycle, R2-D2, R2-S5, Q4).

`soft_delete` sets is_active, deleted_at and deleted_by together, so "revoked at / by" (§5.3) is
never half-recorded. `retire` is what every DELETE route calls: it refuses while an active row
still references the object, naming the blockers — NOTHING CASCADES. `restore` refuses while a
parent the object references is inactive.

DEPENDENTS / PARENTS are DERIVED from Base.metadata, never hand-kept: they are the FK_LIVENESS
list of §5.4.15. tests/test_lifecycle.py proves every FK between business tables is covered.
"""
from dataclasses import dataclass
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from models import (Application, Base, BfcNode, BrRequirementLine, BusinessRequirement, DataEntity, DataField,
                    ExternalEntity, FunctionRequirement, Issue, OrgRole, OrgUnit, ProcessTrigger, Solution,
                    Phase, Risk, Stakeholder, Benefit, ChangeRequest)
from services import audit, errors

# §5.4.15 exclusions: tenancy and identity are not liveness parents, and a code is retired
# through code_master.maintain (R2-D8), never blocked by the rows that use it.
EXCLUDED_TARGETS = frozenset({"app_user", "project", "program", "client", "code_master"})
# Guard columns carry the target's is_active / is_process; the FK they sit in duplicates the
# plain (id, project_id) FK beside it, so they are ignored when matching rows.
GUARD_TARGET_COLUMNS = frozenset({"is_active", "is_process", "fr_type_behaviour",   # + 6b-2 (schema §7)
                                  "io_is_active",                                  # + 11b: fk_brdf_licence
                                  "no_system_needed",                              # + UF-4: fk_brapp_br_needs_system
                                  "bfc_set_code"})                                 # + 7c (§9.1): one Link per parent
# Child tables that are evidence of a trace, not part of what they point at: a live row never blocks the retire of its
# target and never cascades (slice Change requests spec §2: a retired seed shows as retired and blocks approval).
TRACE_ONLY = frozenset({"cr_impact"})

RESTORABLE = (BfcNode, BusinessRequirement, DataEntity, DataField, ExternalEntity, OrgUnit, OrgRole,
              Solution, FunctionRequirement, Application, ProcessTrigger,
              BrRequirementLine,                                       # D-59: a line comes back with its number
              Stakeholder, Issue,                                      # slice 14
              Phase,                                                   # slice 15 (schema §6): not the link tables
              Risk,                                                    # slice Risks
              Benefit,                                                 # slice Benefits: not the link table
              ChangeRequest)                                           # slice Change requests: open ones only

# How a row is named in a 409, so the consultant can find it (§7.12).
LABELS = {
    "bfc_node": ("BFC node", lambda r: f"{'As-is ' if r.bfc_set_code == 'AS_IS' else ''}{r.hier_code} {r.node_name}"),
    "business_requirement": ("Business requirement", lambda r: r.br_number),
    "data_entity": ("Data entity", lambda r: f"{r.de_number} {r.de_name}"),
    "data_field": ("Data field", lambda r: r.field_name),
    "external_entity": ("External party", lambda r: f"{r.ext_number} {r.ext_name}"),
    "org_unit": ("Org unit", lambda r: r.org_unit_code),
    "org_role": ("Org role", lambda r: r.org_role_code),
    "bfc_node_data_entity": ("Step data", lambda r: f"step I/O {r.direction}"),
    "br_data_entity": ("Requirement data", lambda r: f"CRUD {r.crud_code}"),
    "bfc_node_org_role": ("Step role", lambda r: r.raci_behaviour.title()),
    "br_org_role": ("Requirement role", lambda r: r.raci_behaviour.title()),
    "br_requirement_line": ("Requirement line", lambda r: r.line_label),
    "br_system_flow": ("Requirement system flow",
                       lambda r: f"{r.br_row.br_number} · {r.entity_row.de_name} "
                                 f"{r.source_row.application_code}→{r.target_row.application_code}"),
    "br_application": ("Requirement ↔ system",
                       lambda r: f"{r.br_row.br_number} ↔ {r.application_row.application_code}"),
    "br_data_field": ("Requirement attribute",
                      lambda r: f"{r.br_row.br_number} · {r.field_row.field_name} ({r.crud_code})"),
    "bfc_node_external_flow": ("External flow", lambda r: f"flow {r.direction}"),
    "solution": ("Solution", lambda r: f"{r.solution_number} {r.solution_name}"),
    "function_requirement": ("Function requirement", lambda r: f"{r.fr_number} {r.fr_name}"),
    "fr_interface": ("Interface detail", lambda r: f"Interface {r.fr_row.fr_number}"),
    "fr_interface_data_entity": ("Carried data", lambda r: f"{r.interface_row.fr_row.fr_number} carries {r.entity_row.de_number}"),
    "application": ("Application", lambda r: f"{r.application_code} {r.application_name}"),
    # Two-ended, as br_solution (DR1-P1): a refusal on either end names the other.
    "application_solution": ("Application ↔ solution",
                             lambda r: f"{r.application_row.application_code} ↔ {r.solution_row.solution_number}"),
    "application_bfc_node": ("As-is application",
                             lambda r: f"{r.application_row.application_code} ↔ {r.node_row.hier_code}"),
    # Both ends, so a solution's 409 names the BRs and a step's preview names the solutions (DR1-P1).
    "br_solution": ("Requirement ↔ solution",
                    lambda r: f"{r.br_row.br_number} ↔ {r.solution_row.solution_number}"),
    # D-52 (slice10b §1): a refusal on either end names the other.
    "br_function_requirement": ("Requirement ↔ function requirement",
                                lambda r: f"{r.br_row.br_number} ↔ {r.fr_row.fr_number}"),
    "process_trigger": ("Trigger", lambda r: r.trigger_name),
    # R7 (slice14): ids and numbers only — these labels reach audit_event, which a purge cannot clean.
    "stakeholder": ("Stakeholder", lambda r: f"#{r.stakeholder_id}"),
    "issue": ("Issue", lambda r: r.issue_number),
    "risk": ("Risk", lambda r: r.risk_number),                         # slice Risks: number only (R7)
    "change_request": ("Change request", lambda r: r.cr_number),      # slice Change requests: number only (R7)
    # slice Benefits: numbers only (R7); the link names both ends (DR1-P1)
    "benefit": ("Benefit", lambda r: r.benefit_number),
    "benefit_solution": ("Benefit ↔ solution", lambda r: f"{r.benefit_row.benefit_number} ↔ {r.solution_row.solution_number}"),
    "issue_br": ("Issue ↔ requirement", lambda r: f"{r.issue_row.issue_number} ↔ {r.br_row.br_number}"),
    # slice 15 (W-1: every word a user sees says "wave"); both ends named (DR1-P1)
    "phase": ("Wave", lambda r: r.phase_code),
    "solution_phase": ("Solution ↔ wave", lambda r: f"{r.solution_row.solution_number} ↔ {r.phase_row.phase_code} "
                                                    f"({format(r.portion_pct.normalize(), 'f')}%)"),
    "solution_dependency": ("Solution dependency",
                            lambda r: f"{r.solution_row.solution_number} needs {r.prereq_row.solution_number}"),
    "bfc_node_trigger": ("Step trigger", lambda r: f"{r.trigger_row.trigger_name} ↔ {r.node_row.hier_code}"),
    # CS-1: both ends, so a refusal to retire the next process names the one that decides
    "bfc_node_case": ("Case", lambda r: f"'{r.case_label}' of {r.node_row.hier_code} {r.node_row.node_name} → "
                                        + (f"{r.next_row.hier_code} {r.next_row.node_name}" if r.next_row else "ends here")),
    # Control-A (review D5): an owning role cannot retire until the rule is re-pointed; named by its analysis.
    "control_rule": ("Control rule", lambda r: r.analysis_code),
    "bfc_node_flow": ("Flow edge",
                      lambda r: f"{r.flow_type.title()} {r.condition_label or ''}".strip()),
}


@dataclass(frozen=True)
class Link:
    """One FK between business tables: child.<child_cols> = parent.<parent_cols>."""
    child: type
    parent: type
    pairs: tuple[tuple[str, str], ...]          # (child column, parent column)


def mapper_for(table_name: str):
    return _mapper_for(table_name)


def _mapper_for(table_name: str):
    for m in Base.registry.mappers:
        if m.local_table.name == table_name:
            return m.class_
    return None


def _links() -> list[Link]:
    seen, out = set(), []
    for table in Base.metadata.sorted_tables:
        if "is_active" not in table.c or table.name in TRACE_ONLY:
            continue
        child = _mapper_for(table.name)
        for fk in table.foreign_key_constraints:
            target = fk.referred_table
            if target.name in EXCLUDED_TARGETS or "is_active" not in target.c:
                continue
            pairs = tuple(sorted(
                (e.parent.name, e.column.name) for e in fk.elements
                if e.column.name not in GUARD_TARGET_COLUMNS))
            key = (table.name, target.name, pairs)
            if key not in seen:
                seen.add(key)
                out.append(Link(child, _mapper_for(target.name), pairs))
    return out


LINKS = _links()


def dependents_of(model: type) -> list[Link]:
    return [ln for ln in LINKS if ln.parent is model]


def parents_of(model: type) -> list[Link]:
    return [ln for ln in LINKS if ln.child is model]


def label(obj) -> str:
    return _label(obj)


def _label(obj) -> str:
    name, key = LABELS.get(obj.__table__.name, (obj.__table__.name, lambda r: ""))
    return f"{name} {key(obj)}".strip()


def active_dependents(db: Session, obj) -> dict[str, tuple[list, int]]:
    """kind → (first 10 blocking rows, total count)."""
    found: dict[str, tuple[list, int]] = {}
    for ln in dependents_of(type(obj)):
        cond = and_(*(getattr(ln.child, c) == getattr(obj, p) for c, p in ln.pairs),
                    ln.child.is_active)
        if ln.child is type(obj):
            cond = and_(cond, ln.child.__mapper__.primary_key[0] != _pk(obj))
        n = db.scalar(select(func.count()).select_from(ln.child).where(cond))
        if n:
            kind = LABELS.get(ln.child.__table__.name, (ln.child.__table__.name,))[0]
            rows, total = found.get(kind, ([], 0))
            found[kind] = (rows + list(db.scalars(select(ln.child).where(cond).limit(10))), total + n)
    return found


def active_dependent_ids(db: Session, obj) -> set[tuple[str, int]]:
    """Every active row that references obj, as (table, pk) — uncapped, unlike
    active_dependents. The step-retire blocker check (docs/step_retire_spec.md §4) uses it, so
    any FK-declared table blocks by default (SR-4)."""
    found: set[tuple[str, int]] = set()
    for ln in dependents_of(type(obj)):
        cond = and_(*(getattr(ln.child, c) == getattr(obj, p) for c, p in ln.pairs),
                    ln.child.is_active)
        pk_col = ln.child.__mapper__.primary_key[0]
        if ln.child is type(obj):
            cond = and_(cond, pk_col != _pk(obj))
        found |= {(ln.child.__table__.name, i) for i in db.scalars(select(pk_col).where(cond))}
    return found


def soft_delete(obj, actor_id: int, at: datetime | None = None) -> None:
    """`at` lets one action stamp every row it retires with the same deleted_at."""
    obj.is_active = False
    obj.deleted_at = at or datetime.now(UTC)
    obj.deleted_by = actor_id


def lock_for_share(db: Session, obj) -> None:
    """SR-5: re-read obj under FOR SHARE, so a child write and a step retire are serialised.
    Call it before the is_active check."""
    lock(db, obj, read=True)


def lock(db: Session, obj, read: bool = False) -> None:
    """Re-read obj under FOR UPDATE (or FOR SHARE). `OF <table>` keeps the lock off the
    eager-joined code rows, which Postgres refuses to lock on an outer join's nullable side.
    Pending changes on obj are flushed first, so the re-read never discards them (sara L1)."""
    if obj in db.dirty:
        db.flush()
    db.refresh(obj, with_for_update={"read": read, "of": type(obj)})


def check_version(obj, row_version: int) -> None:
    if obj.row_version != row_version:
        raise HTTPException(409, errors.CONFLICT, headers=errors.STALE_HEADERS)


def check_live(obj, row_version: int) -> None:
    """Every update: current version, and not retired (edit a retired row by restoring it)."""
    check_version(obj, row_version)
    if not obj.is_active:
        raise HTTPException(409, f"{_label(obj)} is retired. Restore it first.")


def child_of(db: Session, model, link_id: int, owner_col: str, owner_id: int):
    """A link row addressed under its owner. Anything else is 404, never a cross-owner write."""
    row = db.get(model, link_id)
    if row is None or getattr(row, owner_col) != owner_id:
        raise HTTPException(404, "Not found")
    return row


def unlink(db: Session, actor_id: int, row, row_version: int, commit: bool = True) -> None:
    """Remove a link row (soft), audited like every DELETE. Callers check their own blockers. `commit=False`
    lets a caller report what the unlink left (slice10b drift warnings) before it commits."""
    check_version(row, row_version)
    if not row.is_active:
        raise HTTPException(409, f"{_label(row)} is already removed")
    soft_delete(row, actor_id)
    row.updated_by = actor_id
    audit.record(db, "RECORD_DELETED", actor_id=actor_id, project_id=row.project_id,
                 target_table=row.__table__.name, target_id=_pk(row), detail={"label": _label(row)})
    if commit:
        db.commit()


def relink(db: Session, actor_id: int, row, detail: dict | None = None) -> None:
    """Re-linking a removed link restores the same row, never a new one (S1-7). No commit.
    `detail` adds to the audit event, e.g. the values a restored flow arrow had before."""
    row.is_active, row.deleted_at, row.deleted_by = True, None, None
    row.updated_by = actor_id
    audit.record(db, "RECORD_RESTORED", actor_id=actor_id, project_id=row.project_id,
                 target_table=row.__table__.name, target_id=_pk(row),
                 detail={"label": _label(row), **(detail or {})})


def retire(db: Session, actor_id: int, obj, row_version: int, commit: bool = True) -> None:
    """The one DELETE. Refuses with the blockers named (Q4); commits on success. The row is
    locked first, so a child writer holding it FOR SHARE (SR-5) finishes before the check.
    `commit=False` (BU-1): the function upload's form — flush only."""
    lock(db, obj)
    check_version(obj, row_version)
    if not obj.is_active:
        raise HTTPException(409, f"{_label(obj)} is already retired")
    blockers = active_dependents(db, obj)
    if blockers:
        parts = []
        for kind, (rows, total) in blockers.items():
            names = ", ".join(LABELS.get(r.__table__.name, ("", lambda _: "?"))[1](r) for r in rows[:10])
            more = f" (+{total - 10} more)" if total > 10 else ""
            parts.append(f"{kind}: {names}{more}")
        raise HTTPException(409, "Retire these first: " + "; ".join(parts))
    retire_row(db, actor_id, obj)
    if commit:
        db.commit()
    else:
        db.flush()


def retire_row(db: Session, actor_id: int, obj, at: datetime | None = None,
               detail: dict | None = None) -> None:
    """Soft-delete one row and audit it. No blocker check and NO commit — the caller owns both."""
    soft_delete(obj, actor_id, at)
    obj.updated_by = actor_id
    audit.record(db, "RECORD_DELETED", actor_id=actor_id, project_id=obj.project_id,
                 target_table=obj.__table__.name, target_id=_pk(obj),
                 detail={"label": _label(obj), **(detail or {})})


def inactive_parents(db: Session, obj) -> list:
    out = []
    for ln in parents_of(type(obj)):
        values = [getattr(obj, c) for c, _ in ln.pairs]
        if any(v is None for v in values):
            continue                                       # a nullable FK is a parent only where set
        cond = and_(*(getattr(ln.parent, p) == getattr(obj, c) for c, p in ln.pairs))
        # FOR SHARE: a parent checked live stays live until this restore commits (sara M).
        parent = db.scalars(select(ln.parent).where(cond).with_for_update(read=True, of=ln.parent)).one_or_none()
        if parent is not None and not parent.is_active and parent is not obj:
            out.append(parent)
    return out


def restore(db: Session, actor_id: int, obj, before_activate=None) -> None:
    """Un-delete a RESTORABLE row (R2-S5). 409 while a parent is inactive (R2-D2)."""
    if not isinstance(obj, RESTORABLE):
        raise HTTPException(404, "Not found")
    if obj.is_active:
        raise HTTPException(409, f"{_label(obj)} is not retired")
    restore_row(db, actor_id, obj, before_activate)
    db.commit()


def restore_row(db: Session, actor_id: int, obj, before_activate=None,
                detail: dict | None = None) -> None:
    """Un-delete one row and audit it; 409 while a parent is inactive. NO commit."""
    blocked = inactive_parents(db, obj)
    if blocked:
        raise HTTPException(409, f"Restore {_label(blocked[0])} first")
    if before_activate:
        before_activate(obj)
    obj.is_active, obj.deleted_at, obj.deleted_by = True, None, None
    obj.updated_by = actor_id
    audit.record(db, "RECORD_RESTORED", actor_id=actor_id, project_id=obj.project_id,
                 target_table=obj.__table__.name, target_id=_pk(obj),
                 detail={"label": _label(obj), **(detail or {})})


def pk(obj) -> int:
    return _pk(obj)


def _pk(obj) -> int:
    return getattr(obj, obj.__mapper__.primary_key[0].name)
