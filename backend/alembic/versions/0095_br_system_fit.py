"""The verdict list and "no system needed" on a business requirement (UF-3, UF-4; Ben 2026-12-23).

1. code_master: ck_code_behaviour_present widened to BR_SYSTEM_FIT and ck_code_br_system_fit_behaviour (NOT_JUDGED / FIT /
   GAP / NOT_USED). A system list of four fixed codes, each its own behaviour; seeds.seed_code_master writes the rows.
   Rows a downgrade left behind get their behaviour back here, by code, because the seed never changes one.
2. business_requirement.no_system_needed (NOT NULL, false) and its shadow column on baseline_business_requirement, in
   the same revision (law 2). The shadow is nullable without a default: no frozen row is written, and a requirement
   frozen before this reads NULL, which is true — nobody had said.
3. The unique targets the live guards of 0096 and 0097 need: constraints, not columns, so no shadow changes.

Hash spec 8 is registered with 0096 and 0097 (S11-6: the three reach main in one merge).

Downgrade: refuses while a baseline frozen at hash spec 8 exists, or while any requirement says "no system needed".

Revision ID: 0095
Revises: 0094
"""
from alembic import op
import sqlalchemy as sa

revision = "0095"
down_revision = "0094"
branch_labels = None
depends_on = None

FITS = "'NOT_JUDGED','FIT','GAP','NOT_USED'"
BEFORE = ("'FR_TYPE','RACI_TYPE','ISSUE_STATUS','PROJECT_STATUS','RISK_PROBABILITY','RISK_IMPACT',"
          "'RISK_STATUS','BENEFIT_STATUS','CR_STATUS','SOLUTION_STATUS','BR_STATUS','INTERFACE_PATTERN'")
AFTER = BEFORE + ",'BR_SYSTEM_FIT'"
TARGETS = (("uq_br_live_target", "business_requirement", ["br_id", "project_id", "is_active"]),
           ("uq_br_no_system_target", "business_requirement", ["br_id", "project_id", "no_system_needed"]),
           ("uq_application_live_target", "application", ["application_id", "project_id", "is_active"]))


def _behaviour_present(categories: str) -> None:
    op.create_check_constraint("ck_code_behaviour_present", "code_master",
                               f"(category IN ({categories})) = (behaviour_code IS NOT NULL)")


def upgrade() -> None:
    op.drop_constraint("ck_code_behaviour_present", "code_master", type_="check")
    op.execute(f"UPDATE code_master SET behaviour_code = code WHERE category = 'BR_SYSTEM_FIT' AND code IN ({FITS})")
    op.create_check_constraint("ck_code_br_system_fit_behaviour", "code_master",
                               f"category <> 'BR_SYSTEM_FIT' OR behaviour_code IN ({FITS})")
    _behaviour_present(AFTER)
    op.add_column("business_requirement",
                  sa.Column("no_system_needed", sa.Boolean, nullable=False, server_default=sa.false()))
    op.add_column("baseline_business_requirement", sa.Column("no_system_needed", sa.Boolean(), nullable=True))
    for name, table, columns in TARGETS:
        op.create_unique_constraint(name, table, columns)


def downgrade() -> None:
    op.execute("DO $$ BEGIN IF EXISTS (SELECT 1 FROM baseline WHERE hash_spec_version >= 8) THEN "
               "RAISE EXCEPTION 'baselines frozen at hash spec 8 exist: downgrade refused'; END IF; END $$")
    op.execute("DO $$ BEGIN IF EXISTS (SELECT 1 FROM business_requirement WHERE no_system_needed) THEN "
               "RAISE EXCEPTION 'requirements marked no system needed exist: downgrade refused'; END IF; END $$")
    for name, table, _ in reversed(TARGETS):
        op.drop_constraint(name, table, type_="unique")
    op.drop_column("baseline_business_requirement", "no_system_needed")
    op.drop_column("business_requirement", "no_system_needed")
    op.drop_constraint("ck_code_behaviour_present", "code_master", type_="check")
    op.drop_constraint("ck_code_br_system_fit_behaviour", "code_master", type_="check")
    op.execute("UPDATE code_master SET behaviour_code = NULL WHERE category = 'BR_SYSTEM_FIT'")
    _behaviour_present(BEFORE)
