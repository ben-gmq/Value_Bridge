import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from database import engine as app_engine
from tests.admin_team import legacy, owner_user, run, team
from tests.conftest import OWNER_URL

FLAG = "UPDATE app_user SET is_platform_admin = true WHERE app_user_id = :t"
REQUEST = ("INSERT INTO platform_admin_grant (grant_origin, target_user_id, reason, requested_by_user_id) "
           "VALUES ('REQUEST', :t, 'Cover', :by) RETURNING platform_admin_grant_id")


@pytest.fixture
def owner():
    eng = create_engine(OWNER_URL)
    yield eng
    eng.dispose()


@pytest.fixture
def t(client, world, owner):
    return team(owner, world)


def refused(eng, sql, **kw) -> str:
    with pytest.raises(DBAPIError) as e:
        run(eng, sql, **kw)
    return str(e.value.orig)


def test_the_setup_admin_got_its_bootstrap_record(world, owner):
    row = run(owner, "SELECT g.grant_origin, g.operator_name, g.requested_by_user_id, g.approved_at IS NOT NULL "
                     "FROM platform_admin_grant g JOIN app_user u ON u.app_user_id = g.target_user_id "
                     "WHERE u.email = 'admin@example.test'")
    assert tuple(row) == ("BOOTSTRAP", None, None, True)


def test_the_flag_comes_only_from_an_approval_in_the_same_transaction(t, owner):
    tgt = owner_user(owner, "tgt@example.test")
    assert "approved in this transaction" in refused(app_engine, FLAG, t=tgt)
    assert "approved in this transaction" in refused(owner, FLAG, t=tgt)
    g = run(app_engine, REQUEST, t=tgt, by=t["a1"])[0]
    with app_engine.begin() as c:
        c.execute(text("UPDATE platform_admin_grant SET approved_by_user_id = :u WHERE platform_admin_grant_id = :g"),
                  {"u": t["a3"], "g": g})
        c.execute(text(FLAG), {"t": tgt})
    run(app_engine, "UPDATE app_user SET is_platform_admin = false WHERE app_user_id = :t", t=tgt)
    assert "approved in this transaction" in refused(app_engine, FLAG, t=tgt)


def test_a_deactivated_admin_cannot_be_brought_back_with_the_flag_on(t, owner):
    run(owner, "UPDATE app_user SET is_active = false WHERE app_user_id = :u", u=t["a3"])
    assert "approved in this transaction" in refused(app_engine, "UPDATE app_user SET is_active = true "
                                                                 "WHERE app_user_id = :u", u=t["a3"])
    run(app_engine, "UPDATE app_user SET is_active = true, is_platform_admin = false WHERE app_user_id = :u", u=t["a3"])


def test_nobody_is_born_an_admin_except_on_an_empty_table_or_by_the_owners_first_two(t, owner):
    born = ("INSERT INTO app_user (email, password_hash, display_name, is_platform_admin, is_active, created_by) "
            "VALUES (:e, 'x', 'X', true, :act, :by)")
    assert "only on an empty database" in refused(app_engine, born, e="x@example.test", act=True, by=t["a1"])
    assert "born active" in refused(owner, born, e="y@example.test", act=False, by=None)
    assert "already been granted" in refused(owner, born, e="z@example.test", act=True, by=None)


def test_the_owners_command_line_records_who_ran_it_and_who_asked(client, owner):
    def create(email, operator="IS op", actor=None):
        with owner.begin() as c:
            c.execute(text("SELECT set_config('vb.operator', :o, true), set_config('vb.grant_actor_id', :a, true)"),
                      {"o": operator, "a": str(actor) if actor else ""})
            return c.execute(text("INSERT INTO app_user (email, password_hash, display_name, is_platform_admin, "
                                  "user_kind) VALUES (:e, 'x', 'X', true, 'USER') RETURNING app_user_id"),
                             {"e": email}).scalar_one()
    with pytest.raises(DBAPIError, match="names its operator"):
        create("first@example.test", operator="")
    first = create("first@example.test")
    with pytest.raises(DBAPIError, match="names the admin who asked"):
        create("second@example.test")
    second = create("second@example.test", actor=first)
    assert run(owner, "SELECT grant_origin, operator_name, requested_by_user_id FROM platform_admin_grant "
                      "WHERE target_user_id = :u", u=second) == ("BOOTSTRAP", "IS op", first)
    run(owner, "UPDATE app_user SET is_platform_admin = false WHERE app_user_id = :u", u=second)
    with pytest.raises(DBAPIError, match="already been granted"):
        create("third@example.test", actor=first)


def unrecorded_admin(owner, email: str) -> int:
    try:
        run(owner, "ALTER TABLE app_user DISABLE TRIGGER trg_app_user_admin_guard")
        run(owner, "ALTER TABLE app_user DISABLE TRIGGER trg_app_user_bootstrap_grant")
        return run(owner, "INSERT INTO app_user (email, password_hash, display_name, is_platform_admin, user_kind) "
                          "VALUES (:e, 'x', 'Skipped', true, 'USER') RETURNING app_user_id", e=email)[0]
    finally:
        run(owner, "ALTER TABLE app_user ENABLE TRIGGER trg_app_user_bootstrap_grant")
        run(owner, "ALTER TABLE app_user ENABLE TRIGGER trg_app_user_admin_guard")


def test_live_admins_with_no_record_still_close_the_command_line(client, owner):
    with owner.begin() as c:
        c.execute(text("SELECT set_config('vb.operator', 'IS op', true)"))
        c.execute(text("INSERT INTO app_user (email, password_hash, display_name, is_platform_admin, user_kind) "
                       "VALUES ('first@example.test', 'x', 'F', true, 'USER')"))
    skipped = unrecorded_admin(owner, "skipped@example.test")
    assert run(owner, "SELECT count(*) FROM platform_admin_grant")[0] == 1
    with pytest.raises(DBAPIError, match="already been granted"):
        with owner.begin() as c:
            c.execute(text("SELECT set_config('vb.operator', 'IS op', true), set_config('vb.grant_actor_id', :a, "
                           "true)"), {"a": str(skipped)})
            c.execute(text("INSERT INTO app_user (email, password_hash, display_name, is_platform_admin, "
                           "user_kind) VALUES ('third@example.test', 'x', 'T', true, 'USER')"))


def test_an_accounts_creator_is_permanent_and_an_app_made_account_names_a_live_admin(t, owner):
    editor = t["users"]["editor"]
    for eng in (app_engine, owner):
        assert "creator never changes" in refused(eng, "UPDATE app_user SET created_by = :a WHERE app_user_id = :u",
                                                  a=t["a3"], u=editor)
    made = ("INSERT INTO app_user (email, password_hash, display_name, created_by) VALUES (:e, 'x', 'X', :by)")
    assert "named as its creator" in refused(app_engine, made, e="n@example.test", by=None)
    assert "named as its creator" in refused(app_engine, made, e="s@example.test", by=t["users"]["owner"])
    run(app_engine, made, e="ok@example.test", by=t["a1"])


def test_the_owners_legacy_grant_is_the_only_owner_path_to_the_flag(t, owner):
    tgt = owner_user(owner, "third@example.test")
    assert "approved in this transaction" in refused(owner, FLAG, t=tgt)
    legacy(owner, tgt, t["a3"])
    assert run(owner, "SELECT is_platform_admin FROM app_user WHERE app_user_id = :u", u=tgt)[0] is True
    assert run(owner, "SELECT count(*) FROM audit_event WHERE event_type = 'PLATFORM_ADMIN_GRANTED' "
                      "AND target_id = :u", u=tgt)[0] == 1
