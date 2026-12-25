"""The question a process ends with (CS-1): "Credit OK?". Its answers are the rows of 0099.

bfc_node.decision_question (nullable: the process has one way on) and its shadow column on baseline_bfc_node, in the same
revision (law 2). Nullable without a default: no live or frozen row is written. Only a process has one, and never a blank
one. That a question has at least two live cases, and no case lives without one, is services/step_decision.py's rule.
Hash spec 9 is registered with 0099 (S11-6: the two reach main in one merge).

Downgrade: refuses while a baseline frozen at hash spec 9 exists, or while any node, live or retired, has a question.

Revision ID: 0098
Revises: 0097
"""
from alembic import op
import sqlalchemy as sa

revision = "0098"
down_revision = "0097"
branch_labels = None
depends_on = None

T, C = "bfc_node", "decision_question"


def upgrade() -> None:
    op.add_column(T, sa.Column(C, sa.String(200)))
    op.create_check_constraint("ck_bfc_question_not_blank", T, f"{C} IS NULL OR btrim({C}) <> ''")
    op.create_check_constraint("ck_bfc_question_process", T, f"{C} IS NULL OR is_process")
    op.add_column(f"baseline_{T}", sa.Column(C, sa.String(200), nullable=True))


def downgrade() -> None:
    op.execute("DO $$ BEGIN IF EXISTS (SELECT 1 FROM baseline WHERE hash_spec_version >= 9) THEN "
               "RAISE EXCEPTION 'baselines frozen at hash spec 9 exist: downgrade refused'; END IF; END $$")
    op.execute(f"DO $$ BEGIN IF EXISTS (SELECT 1 FROM {T} WHERE {C} IS NOT NULL) THEN "
               f"RAISE EXCEPTION 'processes end with a question: downgrade refused'; END IF; END $$")
    op.drop_column(f"baseline_{T}", C)
    op.drop_constraint("ck_bfc_question_process", T, type_="check")
    op.drop_constraint("ck_bfc_question_not_blank", T, type_="check")
    op.drop_column(T, C)
