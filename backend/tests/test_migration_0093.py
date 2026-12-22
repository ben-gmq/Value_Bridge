"""Migration 0093 (SB-11): two triggers beside 0090's five; its downgrade takes away only its own. What they refuse is
proven in test_sb5_guards.py."""
from alembic import command

from tests.test_migration_0053 import _cfg, owner, q  # noqa: F401 — owner is a fixture

NAMES = "SELECT tgrelid::regclass::text FROM pg_trigger WHERE tgname LIKE 'trg_%_no_truncate' ORDER BY 1"


def test_down_and_up_again(world, owner):
    def tables():
        return [t for t, in q(owner, NAMES)]

    both = tables()
    assert len(both) == 7 and {"vb_instance", "baseline_archive"} <= set(both)
    command.downgrade(_cfg(), "0092")
    assert tables() == [t for t in both if t not in ("vb_instance", "baseline_archive")]
    command.upgrade(_cfg(), "0093")
    assert tables() == both
