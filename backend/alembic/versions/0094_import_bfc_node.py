"""The import staging tables take business functions, deletes included (design §5.3, §7.11; BU-1, Ben 2026-12-23).

The function upload adds, changes and retires chart rows from one sheet, so a RETIRE row can now come from the file. This
only widens; no table, no column, no data change:
  1. ck_ib_target_entity and ck_ir_row_kind gain BFC_NODE;
  2. ck_ib_retire_needs_replace lets a BFC_NODE batch retire: its deletes are marked row by row in the file, so it has
     no import mode (every other target still retires only in REPLACE mode);
  3. ck_ir_retire_kinds gains BFC_NODE;
  4. ck_ir_locator: a BFC_NODE row always carries its sheet row, a RETIRE row too (every other RETIRE / KEPT row is
     staged from the database and has no place in a file).

Downgrade: refuses, by count, while any BFC_NODE batch exists — batch headers are the import trail and are never deleted
(Q-21 pattern) — and deletes nothing; otherwise restores the 0093 constraints exactly.

Revision ID: 0094
Revises: 0093
"""
from alembic import op

revision = "0094"
down_revision = "0093"
branch_labels = None
depends_on = None

_TARGETS = ("ISSUE", "DATA_ENTITY", "DATA_FIELD", "BUSINESS_REQUIREMENT", "FUNCTION_REQUIREMENT", "PROCESS_FLOW",
            "WBS_ITEM")
_ROW_KINDS = ("ISSUE", "DATA_ENTITY", "DATA_FIELD", "BUSINESS_REQUIREMENT", "FUNCTION_REQUIREMENT", "WBS_ITEM", "STEP",
              "STEP_IO", "STEP_ROLE", "FLOW_EDGE", "EXTERNAL_ENTITY", "EXTERNAL_FLOW", "LANE", "PERFORMER", "TRIGGER",
              "STEP_TRIGGER")
_RETIRE = ("FLOW_EDGE", "STEP_IO", "WBS_ITEM", "STEP_TRIGGER")
_NEW = ("BFC_NODE",)

_REPLACE_ONLY = "retire_count = 0 OR import_mode IS NOT DISTINCT FROM 'REPLACE'"
_LOCATOR = ("CASE WHEN verdict IN ('RETIRE', 'KEPT'){but} THEN num_nonnulls(sheet_row_no, source_path) = 0 "
            "WHEN target_entity = 'PROCESS_FLOW' THEN source_path IS NOT NULL AND sheet_row_no IS NULL "
            "ELSE sheet_row_no IS NOT NULL AND source_path IS NULL END")


def _in(values) -> str:
    return ", ".join(f"'{v}'" for v in values)


def _swap(table: str, name: str, condition: str) -> None:
    op.drop_constraint(name, table, type_="check")
    op.create_check_constraint(name, table, condition)


def _apply(new: tuple[str, ...], retire_needs_replace: str, locator_but: str) -> None:
    _swap("import_batch", "ck_ib_target_entity", f"target_entity IN ({_in(_TARGETS + new)})")
    _swap("import_batch", "ck_ib_retire_needs_replace", retire_needs_replace)
    _swap("import_row", "ck_ir_row_kind", f"row_kind IN ({_in(_ROW_KINDS + new)})")
    _swap("import_row", "ck_ir_retire_kinds", f"verdict <> 'RETIRE' OR row_kind IN ({_in(_RETIRE + new)})")
    _swap("import_row", "ck_ir_locator", _LOCATOR.format(but=locator_but))


def upgrade() -> None:
    _apply(_NEW, f"target_entity = 'BFC_NODE' OR {_REPLACE_ONLY}", " AND target_entity <> 'BFC_NODE'")


def downgrade() -> None:
    op.execute("""DO $$ DECLARE n bigint; BEGIN
      SELECT count(*) INTO n FROM import_batch WHERE target_entity = 'BFC_NODE';
      IF n > 0 THEN
        RAISE EXCEPTION 'import_batch holds % business function upload(s): the 0093 constraints cannot hold them; '
          'nothing deleted. The import trail is kept for good, so stay on 0094', n;
      END IF;
    END $$""")
    _apply((), _REPLACE_ONLY, "")
