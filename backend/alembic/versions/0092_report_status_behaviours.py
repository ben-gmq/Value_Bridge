"""SOLUTION_STATUS, BR_STATUS and INTERFACE_PATTERN carry a behaviour (VB-005 B15, SB-5; law 5, design §5.3 CODE_MASTER).

Reports read "rejected", "agreed" and "two-way" from literal codes, so an added status gave wrong coverage and effort
figures. Each list gets its meaning as a behaviour:

  SOLUTION_STATUS    ANSWER / NOT_AN_ANSWER    REJECTED is not an answer
  BR_STATUS          OPEN / AGREED             CONFIRMED and BASELINED are agreed
  INTERFACE_PATTERN  ONE_WAY / TWO_WAY         BIDIRECTIONAL is two-way

These lists are not company-only, so company rows and a project's own rows are both set, by code. A code this revision
does not know keeps today's treatment (an answer, open, one-way), so no figure moves; each is printed as
project:category:code for a person to review (printed, as 0035 and 0052 do: alembic drops server NOTICEs).
Readers join code_master: the solution, requirement and interface rows carry no copy, so no table, shadow or hash changes.

Downgrade: clears the three lists' behaviours and restores 0087's CHECK. A behaviour a person chose since is lost, so
each one that a re-upgrade would not bring back is printed first.

Revision ID: 0092
Revises: 0091
"""
from alembic import op
import sqlalchemy as sa

revision = "0092"
down_revision = "0091"
branch_labels = None
depends_on = None

# Literal here so a later edit to the models or seeds never changes what this revision did.
# category: (constraint, default behaviour, the other behaviour, the codes that take the other one, every seeded code)
LISTS = {
    "SOLUTION_STATUS": ("ck_code_solution_status_behaviour", "ANSWER", "NOT_AN_ANSWER", ("REJECTED",),
                        ("PROPOSED", "AGREED", "IN_DELIVERY", "DELIVERED", "REJECTED")),
    "BR_STATUS": ("ck_code_br_status_behaviour", "OPEN", "AGREED", ("CONFIRMED", "BASELINED"),
                  ("DRAFT", "CONFIRMED", "BASELINED", "SUPERSEDED")),
    "INTERFACE_PATTERN": ("ck_code_interface_pattern_behaviour", "ONE_WAY", "TWO_WAY", ("BIDIRECTIONAL",),
                          ("PUSH", "PULL", "BIDIRECTIONAL")),
}
BEFORE = ("'FR_TYPE','RACI_TYPE','ISSUE_STATUS','PROJECT_STATUS','RISK_PROBABILITY','RISK_IMPACT',"
          "'RISK_STATUS','BENEFIT_STATUS','CR_STATUS'")
AFTER = BEFORE + ",'SOLUTION_STATUS','BR_STATUS','INTERFACE_PATTERN'"


def _in(values) -> str:
    return ", ".join(f"'{v}'" for v in values)


def upgrade() -> None:
    op.drop_constraint("ck_code_behaviour_present", "code_master", type_="check")
    for category, (name, default, other, others, known) in LISTS.items():
        op.execute(f"UPDATE code_master SET behaviour_code = CASE WHEN code IN ({_in(others)}) THEN '{other}' "
                   f"ELSE '{default}' END WHERE category = '{category}'")
        for tier, code in op.get_bind().execute(sa.text(
                f"SELECT coalesce(project_id::text, 'company'), code FROM code_master WHERE category = '{category}' "
                f"AND code NOT IN ({_in(known)}) ORDER BY project_id NULLS FIRST, code")).all():
            print(f"0092: {tier}:{category}:{code} set to {default}, as reports treat it today. Review it: once in use, "
                  "a behaviour changes only by the owner in SQL, or by adding a new code and moving its rows.")
        op.create_check_constraint(name, "code_master",
                                   f"category <> '{category}' OR behaviour_code IN ('{default}', '{other}')")
    op.create_check_constraint("ck_code_behaviour_present", "code_master",
                               f"(category IN ({AFTER})) = (behaviour_code IS NOT NULL)")


def downgrade() -> None:
    op.drop_constraint("ck_code_behaviour_present", "code_master", type_="check")
    for category, (name, default, other, others, _) in LISTS.items():
        for tier, code, behaviour in op.get_bind().execute(sa.text(
                f"SELECT coalesce(project_id::text, 'company'), code, behaviour_code FROM code_master "
                f"WHERE category = '{category}' AND behaviour_code <> CASE WHEN code IN ({_in(others)}) THEN '{other}' "
                f"ELSE '{default}' END ORDER BY project_id NULLS FIRST, code")).all():
            print(f"0092 downgrade: {tier}:{category}:{code} was {behaviour}; a re-upgrade sets it back to the default")
        op.drop_constraint(name, "code_master", type_="check")
        op.execute(f"UPDATE code_master SET behaviour_code = NULL WHERE category = '{category}'")
    op.create_check_constraint("ck_code_behaviour_present", "code_master",
                               f"(category IN ({BEFORE})) = (behaviour_code IS NOT NULL)")
