"""Seed the three project templates' components (OR-3, slice7_schema §3). Run from backend/, after
seeds.seed_code_master:  python -m seeds.seed_project_templates
Idempotent: inserts missing (template, component) rows, restores retired ones and retires (soft) a row the list no
longer names. A template only pre-fills the new-project screen (provenance), so this changes new projects only.
First launch (history PS-6…PS-12): effort, issues, risks, benefits and change requests are hidden, and requirements name
systems directly (UF-3), so no template switches these or Solutions on. Seeds go here via CLI — never in Alembic (§13)."""
from datetime import datetime, timezone

from sqlalchemy import select

from database import SessionLocal
from models import CodeMaster, ProjectTemplateComponent

TEMPLATES: dict[str, tuple[str, ...]] = {
    "REQUIREMENTS_ONLY": (),
    "DATA_AND_PROCESS": ("TO_BE_DFD", "AS_IS", "APPLICATION"),
    "FULL_DELIVERY": ("FUNCTION_REQUIREMENT", "APPLICATION", "TO_BE_DFD", "WBS", "PHASING"),
}


def _code(db, category: str, code: str) -> CodeMaster:
    return db.scalars(select(CodeMaster).where(CodeMaster.project_id.is_(None),
                                               CodeMaster.category == category,
                                               CodeMaster.code == code)).one()


def seed(db) -> int:
    """Returns the number of rows added, restored or retired."""
    changed = 0
    for template, components in TEMPLATES.items():
        t = _code(db, "PROJECT_TEMPLATE", template)
        wanted = {_code(db, "PROJECT_COMPONENT", comp).code_id for comp in components}
        rows = {r.component_code_id: r for r in db.scalars(select(ProjectTemplateComponent).where(
            ProjectTemplateComponent.template_code_id == t.code_id))}
        for code_id in sorted(wanted):
            row = rows.get(code_id)
            if row is None:
                db.add(ProjectTemplateComponent(template_code_id=t.code_id, component_code_id=code_id))
                changed += 1
            elif not row.is_active:
                row.is_active, row.deleted_at, row.deleted_by = True, None, None
                changed += 1
        for code_id, row in rows.items():
            if code_id not in wanted and row.is_active:
                row.is_active, row.deleted_at = False, datetime.now(timezone.utc)
                changed += 1
    db.commit()
    return changed


if __name__ == "__main__":
    with SessionLocal() as session:
        print(f"project templates: {seed(session)} rows added, restored or retired")
