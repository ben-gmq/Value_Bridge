"""Slice 16 step 2 — this database's instance stamp (migration 0069; slice16_schema §3.4, §12.7; spec §17 R8, §18 S6).

Proven: the first stamp comes from VB_INSTANCE_ID and refuses a second; a re-stamp keeps every earlier id and never
reuses one; the guard refuses a delete, an in-place edit and a re-stamp that drops the trail; vb_app can only read;
`instance.require` refuses an unstamped database, a missing setting and a mismatch (A-16-7)."""
import pytest
from sqlalchemy import create_engine, text

from config import get_settings
from scripts import stamp_instance
from services import instance
from tests.test_baseline import owner_exec
from tests.test_foundation import APP_URL
from tests.test_migration_0053 import owner, q  # noqa: F401 — owner is a fixture


@pytest.fixture
def setting(monkeypatch):
    def put(value):
        monkeypatch.setattr(get_settings(), "vb_instance_id", value)
    return put


def test_the_first_stamp_comes_from_the_setting_and_a_restamp_keeps_the_trail(world, owner, setting):
    setting("test-alpha")
    assert stamp_instance.main([]) == 0
    assert stamp_instance.main([]) == 2                                     # already stamped
    assert stamp_instance.main(["--restamp", "test-alpha"]) == 2            # never reuse an id
    assert stamp_instance.main(["--restamp", "test-beta"]) == 0
    assert stamp_instance.main(["--restamp", "test-alpha"]) == 2            # a prior id is used too
    assert q(owner, "SELECT instance_id, prior_instance_ids FROM vb_instance") == [("test-beta", ["test-alpha"])]


def test_the_guard_refuses_a_delete_an_edit_and_a_lost_trail(world, setting):
    setting("test-alpha")
    stamp_instance.main([])
    with pytest.raises(Exception, match="DELETE on vb_instance is not allowed"):
        owner_exec("DELETE FROM vb_instance")
    with pytest.raises(Exception, match="re-stamp sets a new instance id"):
        owner_exec("UPDATE vb_instance SET stamped_at = now()")
    with pytest.raises(Exception, match="re-stamp sets a new instance id"):
        owner_exec("UPDATE vb_instance SET instance_id = 'test-gamma'")      # the old id not kept
    owner_exec("UPDATE vb_instance SET instance_id = 'test-beta', prior_instance_ids = ARRAY['test-alpha']")
    with pytest.raises(Exception, match="re-stamp sets a new instance id"):   # sara L5: an id used before
        owner_exec("UPDATE vb_instance SET instance_id = 'test-alpha', "
                   "prior_instance_ids = prior_instance_ids || instance_id::text")
    with pytest.raises(Exception, match="ck_vb_instance_one_row|duplicate key"):
        owner_exec("INSERT INTO vb_instance (one_row, instance_id) VALUES (false, 'test-two')")


def test_the_app_role_only_reads_the_stamp(world, setting):
    setting("test-alpha")
    stamp_instance.main([])
    eng = create_engine(APP_URL)
    try:
        with eng.begin() as c:
            assert c.execute(text("SELECT instance_id FROM vb_instance")).scalar() == "test-alpha"
        for sql in ("UPDATE vb_instance SET instance_id = 'x-app'", "INSERT INTO vb_instance (instance_id) VALUES "
                    "('x-app')", "DELETE FROM vb_instance"):
            with pytest.raises(Exception, match="permission denied"):
                with eng.begin() as c:
                    c.execute(text(sql))
    finally:
        eng.dispose()


def test_require_refuses_unstamped_unset_and_mismatched(world, db, setting):
    setting("test-alpha")
    with pytest.raises(instance.InstanceMismatch, match="no instance stamp"):
        instance.require(db)
    stamp_instance.main([])
    db.expire_all()
    assert instance.require(db).instance_id == "test-alpha"
    setting(None)
    with pytest.raises(instance.InstanceMismatch, match="VB_INSTANCE_ID is not set"):
        instance.require(db)
    setting("test-other")
    with pytest.raises(instance.InstanceMismatch, match="stamped 'test-alpha'"):
        instance.require(db)
