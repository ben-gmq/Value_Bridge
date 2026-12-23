"""Migration 0094 (BU-1): the staging tables take BFC_NODE and its file-marked deletes. A clean downgrade and re-upgrade
round-trips; one function upload in the trail refuses the downgrade and nothing is deleted."""
import pytest
from alembic import command

from tests.test_bulk_import_functions import new, staged
from tests.test_migration_0053 import _cfg, owner, q  # noqa: F401 — owner is a fixture
from tests.test_scope_api import ed  # noqa: F401 — ed is a fixture


def _defs(owner) -> dict:
    return dict(q(owner, "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint "
                         "WHERE conrelid IN ('import_row'::regclass, 'import_batch'::regclass)"))


def test_a_clean_downgrade_and_upgrade_round_trip(client, ed, owner):
    head = _defs(owner)
    changed = {"ck_ib_target_entity", "ck_ib_retire_needs_replace", "ck_ir_row_kind", "ck_ir_retire_kinds",
               "ck_ir_locator"}
    assert {k for k, v in head.items() if "BFC_NODE" in v} == changed
    command.downgrade(_cfg(), "0093")
    old = _defs(owner)
    assert not any("BFC_NODE" in v for v in old.values())
    assert {k for k in head if head[k] != old.get(k)} == changed and head.keys() == old.keys()
    command.upgrade(_cfg(), "head")
    assert _defs(owner) == head


def test_a_function_upload_refuses_the_downgrade(client, ed, owner):
    staged(client, ed, [new("01", "Sales")])
    with pytest.raises(Exception, match="nothing deleted"):
        command.downgrade(_cfg(), "0093")
    assert "BFC_NODE" in _defs(owner)["ck_ir_row_kind"]
    assert q(owner, "SELECT count(*) FROM import_row")[0][0] == 1
