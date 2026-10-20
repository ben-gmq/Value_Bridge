"""Slice 16 step 7 — the project keys a removal records (migration 0073; slice16_schema §3.3, §12.6; Q-71, AR-9, S2).

Grade 1: a key marked destroyed when it was not, or a record rewritten, hides an archive that can still be read.
Proven against the guard as both roles. The destruction itself (an executed DELETE, a DELETE_ARCHIVE after 24 h) is
proven with the purge script in step 10, the only place those parents can exist."""
import pytest
from sqlalchemy import create_engine, text

from tests.test_baseline import owner_exec
from tests.test_foundation import APP_URL
from tests.test_migration_0053 import owner, q  # noqa: F401 — owner is a fixture
from tests.test_purge_requests import admins, approve, codes, req  # noqa: F401 — admins is a fixture
from tests.test_scope_api import ed  # noqa: F401 — ed is a fixture


def _key(i, name="vb-test-proj-1"):
    """Inside the purge of the request's project (0074): the setting names it, and a re-purge link waives the 24 h."""
    owner_exec(f"UPDATE project_purge SET repurge_of_purge_id = 999999, repurge_tombstone_at = now() "
               f"WHERE project_purge_id = {i} "
               f"AND repurge_of_purge_id IS NULL; "
               f"SELECT set_config('vb.purge_project_id', (SELECT project_id::text FROM project_purge "
               f"WHERE project_purge_id = {i}), true); "
               f"INSERT INTO project_purge_key (project_purge_id, key_name, key_refs) "
               f"VALUES ({i}, '{name}', ARRAY['{name}@1'])")


def test_keys_are_recorded_only_by_the_owner_for_an_approved_open_removal(client, world, ed, admins, owner):
    c = codes(client, world, ed["p"])
    pp = req(client, admins["a"], ed["p"], c)
    i = pp["project_purge_id"]
    with pytest.raises(Exception, match="only inside an approved ARCHIVE or DELETE"):
        _key(i)       # not yet approved; the guard trigger fires before ..._in_purge (name order), hence its message
    approve(client, admins["b"], pp, c)
    with pytest.raises(Exception, match="not yet destroyed"):                 # born destroyed
        owner_exec(f"INSERT INTO project_purge_key (project_purge_id, key_name, destroyed_at, was_present, "
                   f"destroyed_by_purge_id) VALUES ({i}, 'k2', now(), true, {i})")
    _key(i)
    assert q(owner, f"SELECT key_name, key_refs, destroyed_at FROM project_purge_key WHERE project_purge_id = {i}") \
        == [("vb-test-proj-1", ["vb-test-proj-1@1"], None)]
    eng = create_engine(APP_URL)
    try:
        with eng.begin() as conn:
            assert conn.execute(text("SELECT count(*) FROM project_purge_key")).scalar() == 1
        for sql in (f"INSERT INTO project_purge_key (project_purge_id, key_name) VALUES ({i}, 'x')",
                    "UPDATE project_purge_key SET key_refs = '{}'", "DELETE FROM project_purge_key"):
            with pytest.raises(Exception, match="permission denied"):
                with eng.begin() as conn:
                    conn.execute(text(sql))
    finally:
        eng.dispose()


def test_a_record_never_changes_and_a_key_is_not_destroyed_early(client, world, ed, admins):
    c = codes(client, world, ed["p"])
    pp = approve(client, admins["b"], req(client, admins["a"], ed["p"], c), c)
    i = pp["project_purge_id"]
    _key(i)
    with pytest.raises(Exception, match="recorded key never changes"):
        owner_exec("UPDATE project_purge_key SET key_refs = ARRAY['other@2']")
    with pytest.raises(Exception, match="DELETE on project_purge_key is not allowed"):
        owner_exec("DELETE FROM project_purge_key")
    with pytest.raises(Exception, match="its own executed DELETE"):             # the DELETE has not run
        owner_exec(f"UPDATE project_purge_key SET destroyed_at = now(), was_present = true, "
                   f"destroyed_by_purge_id = {i}")
    with pytest.raises(Exception, match="proof belongs to a destroyed key"):
        owner_exec("UPDATE project_purge_key SET proof_object_name = 'x/1/2.json.enc'")
    with pytest.raises(Exception, match="ck_ppk_destroyed"):                    # half a destruction
        owner_exec("UPDATE project_purge_key SET was_present = true")
    owner_exec("UPDATE project_purge_key SET key_refs = key_refs")             # an unchanged row is fine


def test_an_archive_never_marks_its_own_keys_destroyed(client, world, ed, admins, monkeypatch):
    """AR-9: the archive's keys are held until a DELETE_ARCHIVE; ARCHIVE is the destroyer of nothing."""
    from datetime import date, timedelta
    from services import purge
    monkeypatch.setattr(purge, "due_on", lambda closed_on: date.today() - timedelta(days=1))
    c = codes(client, world, ed["p"])
    r = client.patch(f"/api/v1/projects/{ed['p']}", headers=world["admin"],
                     json={"status_code": "CLOSED", "row_version": client.get(
                         f"/api/v1/projects/{ed['p']}", headers=world["admin"]).json()["row_version"]})
    assert r.status_code == 200, r.text
    pp = approve(client, admins["b"], req(client, admins["a"], ed["p"], c, kind="ARCHIVE"), c)
    i = pp["project_purge_id"]
    owner_exec(f"UPDATE project_purge SET archive_object_name = 'i/{ed['p']}/project-{i}.json.enc', archive_sha256 = "
               f"repeat('a', 64), archive_byte_size = 10, archive_key_ref = 'k@1' WHERE project_purge_id = {i}")
    _key(i)
    with pytest.raises(Exception, match="its own executed DELETE"):
        owner_exec(f"UPDATE project_purge_key SET destroyed_at = now(), was_present = true, "
                   f"destroyed_by_purge_id = {i}")
