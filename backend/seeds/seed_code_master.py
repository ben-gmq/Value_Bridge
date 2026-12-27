"""Seed the FTC-wide code_master library (§8). Run from backend/:  python -m seeds.seed_code_master
Idempotent: inserts missing rows; updates label and order of the global rows no person has added or changed (VB-017).
Seeds go here via CLI — never in Alembic (§13)."""
from sqlalchemy import func, select

from database import SessionLocal
from models import CodeMaster

RETIRED_CATEGORIES = ("FLOW_TYPE", "PROJECT_ROLE")

LIBRARY: list[tuple[str, bool, list[tuple]]] = [
    ("PROJECT_STATUS", False, [("PLANNING", "Planning", "OPEN"), ("ACTIVE", "Active", "OPEN"),
                               ("ON_HOLD", "On hold", "OPEN"), ("CLOSED", "Closed", "CLOSED")]),
    ("RACI_TYPE", False, [("R", "Responsible", "RESPONSIBLE"), ("A", "Accountable", "ACCOUNTABLE"),
                          ("C", "Consulted", "CONSULTED"), ("I", "Informed", "INFORMED")]),
    ("FR_TYPE", False, [("FORM", "Form", "FORM"), ("INTERFACE", "Interface", "INTERFACE"),
                        ("REPORT", "Report", "REPORT"), ("BATCH", "Batch", "BATCH"),
                        ("MIGRATION", "Data migration", "INTERFACE")]),
    ("FR_COMPLEXITY", False, [("SIMPLE", "Simple"), ("MEDIUM", "Medium"), ("COMPLEX", "Complex"),
                              ("VERY_COMPLEX", "Very complex")]),
    ("SOLUTION_CATEGORY", True, [("ORG_AND_RULES", "Organization & rules"), ("PEOPLE", "People"),
                                  ("PROCESS", "Process"), ("DATA", "Data"),
                                  ("TECHNOLOGY", "Technology")]),
    ("SOLUTION_STATUS", False, [("PROPOSED", "Proposed", "ANSWER"), ("AGREED", "Agreed", "ANSWER"),
                                ("IN_DELIVERY", "In delivery", "ANSWER"), ("DELIVERED", "Delivered", "ANSWER"),
                                ("REJECTED", "Rejected", "NOT_AN_ANSWER")]),
    ("APP_LIFECYCLE", True, [("AS_IS", "As-is"), ("TO_BE", "To-be"), ("BOTH", "Both")]),
    ("TRANSACTION_UNIT", False, [("INVOICE", "Invoice"), ("ORDER", "Order"), ("CASE", "Case"), ("DOCUMENT", "Document"),
                                 ("RECORD", "Record"), ("CALL", "Call"), ("PAYMENT", "Payment"),
                                 ("EMPLOYEE", "Employee"), ("OTHER", "Other")]),
    ("APP_KIND", False, [("PACKAGE", "Package"), ("CUSTOM", "Custom"), ("SAAS", "SaaS"),
                         ("PLATFORM", "Platform"), ("RPA", "RPA"), ("INTEGRATION", "Integration"),
                         ("REPORTING", "Reporting")]),
    ("INTERFACE_PATTERN", False, [("PUSH", "Push", "ONE_WAY"), ("PULL", "Pull", "ONE_WAY"),
                                  ("BIDIRECTIONAL", "Bidirectional", "TWO_WAY")]),
    ("INTERFACE_METHOD", False, [("API", "API"), ("FILE", "File"), ("DB", "Database"),
                                 ("MESSAGE", "Message"), ("MANUAL", "Manual")]),
    ("INTERFACE_FREQUENCY", False, [("REALTIME", "Real time"), ("NEAR_REALTIME", "Near real time"),
                                    ("HOURLY", "Hourly"), ("DAILY", "Daily"), ("WEEKLY", "Weekly"),
                                    ("MONTHLY", "Monthly"), ("ON_DEMAND", "On demand")]),
    ("EXTERNAL_ENTITY_KIND", False, [("CUSTOMER", "Customer"), ("SUPPLIER", "Supplier"),
                                     ("BANK", "Bank"), ("REGULATOR", "Regulator"),
                                     ("PARTNER", "Partner"), ("OTHER", "Other")]),
    ("IMPORT_STATUS", True, [("VALIDATING", "Validating"), ("VALIDATED", "Validated"),
                             ("REJECTED", "Rejected"), ("COMMITTED", "Committed")]),
    ("BASELINE_STATUS", True, [("DRAFT", "Draft"), ("FROZEN", "Frozen"), ("APPROVED", "Approved"),
                               ("SUPERSEDED", "Superseded")]),
    ("BR_STATUS", False, [("DRAFT", "Draft", "OPEN"), ("CONFIRMED", "Confirmed", "AGREED"),
                          ("BASELINED", "Baselined", "AGREED"), ("SUPERSEDED", "Superseded", "OPEN")]),
    ("BR_SYSTEM_FIT", True, [("NOT_JUDGED", "Not judged", "NOT_JUDGED"), ("FIT", "Fit", "FIT"),
                             ("GAP", "Gap", "GAP"), ("NOT_USED", "Not used", "NOT_USED")]),
    ("BR_LINE_KIND", False, [("RULE", "Rule"), ("CALCULATION", "Calculation"), ("VALIDATION", "Validation"),
                             ("OUTPUT", "Output"), ("CONTROL", "Control")]),
    ("BR_PRIORITY", False, [("MUST", "Must"), ("SHOULD", "Should"), ("COULD", "Could"), ("WONT", "Won't")]),
    ("FR_FULFILMENT_STATUS", False, [("SPECIFIED", "Specified"),
                                     ("ACCEPTED_BY_VENDOR", "Accepted by vendor"),
                                     ("BUILT", "Built"), ("TESTED", "Tested"),
                                     ("DEFERRED", "Deferred")]),
    ("ISSUE_SEVERITY", False, [("CRITICAL", "Critical"), ("HIGH", "High"), ("MEDIUM", "Medium"),
                               ("LOW", "Low")]),
    ("ISSUE_TYPE", False, [("PROCESS", "Process"), ("DATA", "Data"), ("SYSTEM", "System"),
                           ("ORGANIZATION", "Organization"), ("POLICY", "Policy"),
                           ("OTHER", "Other")]),
    ("ISSUE_STATUS", False, [("OPEN", "Open", "OPEN"), ("IN_PROGRESS", "In progress", "OPEN"),
                             ("RESOLVED", "Resolved", "CLOSED"), ("DEFERRED", "Deferred", "OPEN"),
                             ("CLOSED", "Closed", "CLOSED")]),
    ("ORG_UNIT_LEVEL", False, [("DEPARTMENT", "Department"), ("DIVISION", "Division"),
                               ("SECTION", "Section")]),
    ("FIELD_DATA_TYPE", False, [("STRING", "String"), ("INTEGER", "Integer"),
                                ("DECIMAL", "Decimal"), ("DATE", "Date"),
                                ("DATETIME", "Date and time"), ("BOOLEAN", "Boolean"),
                                ("TEXT", "Text"), ("UUID", "UUID")]),
    ("BENEFIT_TYPE", False, [("COST_REDUCTION", "Cost reduction"), ("REVENUE", "Revenue"),
                             ("PRODUCTIVITY", "Productivity"), ("RISK_REDUCTION", "Risk reduction"),
                             ("COMPLIANCE", "Compliance"), ("CUSTOMER", "Customer")]),
    ("BENEFIT_STATUS", False, [("FORECAST", "Forecast", "LIVE"), ("COMMITTED", "Committed", "LIVE"),
                               ("IN_REALISATION", "In realisation", "LIVE"), ("REALISED", "Realised", "LIVE"),
                               ("ABANDONED", "Abandoned", "ABANDONED")]),
    ("RISK_PROBABILITY", False, [("RARE", "Rare", "W1"), ("UNLIKELY", "Unlikely", "W2"),
                                 ("POSSIBLE", "Possible", "W3"), ("LIKELY", "Likely", "W4"),
                                 ("ALMOST_CERTAIN", "Almost certain", "W5")]),
    ("RISK_IMPACT", False, [("NEGLIGIBLE", "Negligible", "W1"), ("MINOR", "Minor", "W2"),
                            ("MODERATE", "Moderate", "W3"), ("MAJOR", "Major", "W4"), ("SEVERE", "Severe", "W5")]),
    ("RISK_STATUS", False, [("OPEN", "Open", "OPEN"), ("MITIGATING", "Mitigating", "OPEN"),
                            ("CLOSED", "Closed", "CLOSED"), ("MATERIALISED", "Materialised", "MATERIALISED")]),
    ("CR_STATUS", False, [("DRAFT", "Draft", "OPEN"), ("ANALYSED", "Analysed", "OPEN"), ("PRICED", "Priced", "PRICED"),
                          ("APPROVED", "Approved", "APPROVED"), ("REJECTED", "Rejected", "REJECTED"),
                          ("DEFERRED", "Deferred", "DEFERRED")]),
    ("CR_IMPACT_TYPE", False, [("ADD", "Add"), ("MODIFY", "Modify"), ("REMOVE", "Remove")]),
    ("CR_ORIGIN", False, [("CLIENT", "Client"), ("VENDOR", "Vendor"),
                          ("REGULATORY", "Regulatory"), ("FTC", "FTC"), ("DEFECT", "Defect")]),
    ("PM_DIMENSION", False, [("SCOPE", "Scope"), ("SCHEDULE", "Schedule"), ("COST", "Cost"),
                             ("BENEFIT", "Benefit"), ("RISK", "Risk"), ("QUALITY", "Quality"),
                             ("ORG_CHANGE", "Organizational change"), ("DATA", "Data"),
                             ("VENDOR", "Vendor")]),
    ("PROJECT_COMPONENT", True, [("SOLUTION", "Solutions"),
                                 ("FUNCTION_REQUIREMENT", "Function requirements"),
                                 ("APPLICATION", "Applications & interfaces"),
                                 ("EFFORT", "Effort & rate card"), ("ISSUE", "Issues"),
                                 ("TO_BE_DFD", "To-be DFD"), ("AS_IS", "As-is BFC + DFD"),
                                 ("WBS", "WBS"), ("BENEFIT", "Benefits"), ("RISK", "Risks"),
                                 ("CHANGE_REQUEST", "Change requests"), ("PHASING", "Waves")]),
    ("PROJECT_TEMPLATE", False, [("REQUIREMENTS_ONLY", "Requirements only"),
                                 ("DATA_AND_PROCESS", "Data & process"),
                                 ("FULL_DELIVERY", "Full delivery")]),
    ("PHASE_STATUS", False, [("PLANNED", "Planned"), ("IN_DELIVERY", "In delivery"),
                             ("COMPLETE", "Complete"), ("CANCELLED", "Cancelled")]),
]


def company_only_breaches(db) -> list[str]:
    from models import ProjectCodeVisibility
    rows = [f"project {p}: own status {c}" for p, c in db.execute(select(CodeMaster.project_id, CodeMaster.code).where(
        CodeMaster.category == "PHASE_STATUS", CodeMaster.project_id.is_not(None), CodeMaster.is_active))]
    rows += [f"project {p}: hides {c}" for p, c in db.execute(
        select(ProjectCodeVisibility.project_id, CodeMaster.code)
        .join(CodeMaster, CodeMaster.code_id == ProjectCodeVisibility.code_id)
        .where(CodeMaster.category == "PHASE_STATUS", ProjectCodeVisibility.is_active))]
    return rows


def seed(db) -> tuple[int, int]:
    breaches = company_only_breaches(db)
    if breaches:
        raise SystemExit("Wave statuses are company-only now (W-4); clear these first:\n  " + "\n  ".join(breaches))
    added = updated = 0
    for category, is_system, rows in LIBRARY:
        for order, row in enumerate(rows, start=1):
            code, label = row[0], row[1]
            behaviour = row[2] if len(row) > 2 else None
            existing = db.scalars(select(CodeMaster).where(
                CodeMaster.project_id.is_(None), CodeMaster.category == category,
                CodeMaster.code == code)).one_or_none()
            if existing is None:
                db.add(CodeMaster(category=category, code=code, label=label,
                                  behaviour_code=behaviour, sort_order=order * 10,
                                  is_system=is_system))
                added += 1
            else:
                # VB-017: a row a person added or changed (code_lists always records who) keeps its wording and order.
                own = existing.created_by is not None or existing.updated_by is not None
                want = ((existing.label, existing.sort_order) if own else (label, order * 10)) + (is_system,)
                if (existing.label, existing.sort_order, existing.is_system) != want:
                    existing.label, existing.sort_order, existing.is_system = want
                    updated += 1
            # behaviour_code is never changed here: once referenced it is immutable (Q6).
    for row in db.scalars(select(CodeMaster).where(
            CodeMaster.project_id.is_(None), CodeMaster.category.in_(RETIRED_CATEGORIES),
            CodeMaster.is_active)):
        row.is_active, row.deleted_at = False, func.now()
        updated += 1
    db.commit()
    return added, updated


if __name__ == "__main__":
    with SessionLocal() as session:
        a, u = seed(session)
        print(f"code_master: {a} added, {u} updated")
