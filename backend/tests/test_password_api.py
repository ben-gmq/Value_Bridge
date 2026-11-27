"""G1: password reset (by an admin) and change (by everyone), through the API — plus the owner's admin-reset script.
Grade 1 (access): each rule that refuses is proved to refuse, every ended session is proved to be ended, and no
password text is found in the audit trail or in any response but the one-time reset."""
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from sqlalchemy import create_engine, select

from auth.security import ALGORITHM, decode_token
from config import get_settings
from models import AuditEvent
from tests.admin_team import owner_user, run, team
from tests.conftest import OWNER_URL, PW, login

API = "/api/v1"
NEW = "a-brand-new-passphrase"


@pytest.fixture
def owner():
    eng = create_engine(OWNER_URL)
    yield eng
    eng.dispose()


def sign_in(client, email, password, remember=False):
    return client.post("/auth/login", json={"email": email, "password": password, "remember_me": remember})


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def change(client, h, current, new):
    return client.post("/auth/password", headers=h, json={"current_password": current, "new_password": new})


def reset(client, h, uid):
    return client.post(f"{API}/users/{uid}/password-reset", headers=h)


def events(db, uid, kind) -> list[AuditEvent]:
    return list(db.scalars(select(AuditEvent).where(AuditEvent.target_table == "app_user",
                                                    AuditEvent.target_id == uid, AuditEvent.event_type == kind)))


def no_password_in_audit(owner, *secrets: str) -> None:
    text_of_trail = run(owner, "SELECT coalesce(string_agg(coalesce(detail::text, ''), ' '), '') FROM audit_event")[0]
    for s in secrets:
        assert s not in text_of_trail


# ---- change your own password ------------------------------------------------------------------------------------

def test_change_needs_the_right_current_password_and_a_new_different_one(client, world, db, owner):
    h = login(client, "editor@example.test")
    uid = world["users"]["editor"]
    wrong = change(client, h, "not-my-password", NEW)
    assert wrong.status_code == 422 and wrong.json()["detail"] == "Your current password is not right"
    assert len(events(db, uid, "PASSWORD_CHANGE_FAILED")) == 1
    assert change(client, h, PW, PW).status_code == 422                       # same as now
    assert change(client, h, PW, "short").status_code == 422                  # under 10
    assert change(client, h, PW, "x" * 201).status_code == 422                # over 200
    assert sign_in(client, "editor@example.test", PW).status_code == 200      # nothing changed
    assert len(events(db, uid, "PASSWORD_CHANGED")) == 1                     # only conftest.chose_own_password
    no_password_in_audit(owner, "not-my-password", PW)


def test_change_keeps_this_session_and_ends_every_other(client, world, db, owner):
    h = login(client, "editor@example.test")
    other = login(client, "editor@example.test")                              # a second browser
    r = change(client, h, PW, NEW)
    assert r.status_code == 200
    fresh = bearer(r.json()["access_token"])
    assert client.get("/auth/me", headers=fresh).status_code == 200
    assert client.get(f"{API}/projects", headers=fresh).status_code == 200
    for ended in (h, other):                                                  # the old token of this one too
        assert client.get("/auth/me", headers=ended).status_code == 401
        assert client.get(f"{API}/projects", headers=ended).status_code == 401
    assert sign_in(client, "editor@example.test", PW).status_code == 401
    assert sign_in(client, "editor@example.test", NEW).json()["must_change_password"] is False
    assert len(events(db, world["users"]["editor"], "PASSWORD_CHANGED")) == 2   # + conftest.chose_own_password
    no_password_in_audit(owner, NEW, PW)


def test_a_remember_me_session_keeps_its_lifetime_after_a_change(client, world):
    long = bearer(sign_in(client, "editor@example.test", PW, remember=True).json()["access_token"])
    token = change(client, long, PW, NEW).json()["access_token"]
    assert decode_token(token).remember_me is True
    short = bearer(sign_in(client, "editor@example.test", NEW).json()["access_token"])
    assert decode_token(change(client, short, NEW, NEW + "-2").json()["access_token"]).remember_me is False


def test_a_token_from_before_g1_or_forged_is_refused(client, world):
    s = get_settings()
    exp = datetime.now(UTC) + timedelta(days=1)
    uid = str(world["users"]["editor"])
    old = jwt.encode({"sub": uid, "exp": exp}, s.jwt_secret_key, algorithm=ALGORITHM)
    assert client.get("/auth/me", headers=bearer(old)).status_code == 401
    guessed = jwt.encode({"sub": uid, "exp": exp, "pwf": "0" * 32}, s.jwt_secret_key, algorithm=ALGORITHM)
    assert client.get("/auth/me", headers=bearer(guessed)).status_code == 401
    assert client.post("/auth/password", json={"current_password": PW, "new_password": NEW}).status_code == 401


# ---- an admin resets someone else's ------------------------------------------------------------------------------

def test_reset_gives_a_temporary_password_that_opens_only_the_change(client, world, db, owner):
    uid = world["users"]["editor"]
    before = login(client, "editor@example.test")
    r = reset(client, world["admin"], uid)
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    temp = r.json()["temporary_password"]
    assert len(temp) == 14 and temp.count("-") == 2
    assert client.get("/auth/me", headers=before).status_code == 401         # the old session has ended
    assert sign_in(client, "editor@example.test", PW).status_code == 401
    s = sign_in(client, "editor@example.test", temp)
    assert s.status_code == 200 and s.json()["must_change_password"] is True
    assert "temporary_password" not in s.text and temp not in s.text
    h = bearer(s.json()["access_token"])
    me = client.get("/auth/me", headers=h)
    assert me.status_code == 200 and me.json()["must_change_password"] is True
    for path in (f"{API}/projects", f"/api/v1/projects/{world['p_sales']}"):  # nothing else opens
        refused = client.get(path, headers=h)
        assert refused.status_code == 403 and "temporary password" in refused.json()["detail"]
    assert client.post(f"{API}/projects/{world['p_sales']}/bfc-nodes", headers=h,
                       json={"node_name": "x"}).status_code == 403
    done = change(client, h, temp, NEW)
    assert done.status_code == 200
    fresh = bearer(done.json()["access_token"])
    assert client.get("/auth/me", headers=fresh).json()["must_change_password"] is False
    assert client.get(f"{API}/projects", headers=fresh).status_code == 200
    assert client.get("/auth/me", headers=h).status_code == 401              # the temporary session has ended
    assert sign_in(client, "editor@example.test", NEW).json()["must_change_password"] is False
    admin_id = run(owner, "SELECT app_user_id FROM app_user WHERE email = 'admin@example.test'")[0]
    assert [e.app_user_id for e in events(db, uid, "PASSWORD_RESET")] == [admin_id]       # who reset it
    no_password_in_audit(owner, temp, NEW)


def test_a_second_reset_after_a_change_is_temporary_again(client, world):
    uid = world["users"]["editor"]
    t1 = reset(client, world["admin"], uid).json()["temporary_password"]
    h = bearer(sign_in(client, "editor@example.test", t1).json()["access_token"])
    change(client, h, t1, NEW)
    t2 = reset(client, world["admin"], uid).json()["temporary_password"]
    assert t2 != t1
    assert sign_in(client, "editor@example.test", t2).json()["must_change_password"] is True


def test_who_may_reset_whom(client, world, owner):
    t = team(owner, world)
    users = world["users"]
    assert reset(client, login(client, "editor@example.test"), users["owner"]).status_code == 403   # not an admin
    own = reset(client, world["admin"], t["a1"])
    assert own.status_code == 422 and "Change password" in own.json()["detail"]
    other_admin = reset(client, world["admin"], t["a2"])
    assert other_admin.status_code == 422 and "server owner" in other_admin.json()["detail"]
    assert sign_in(client, "a2@example.test", PW).status_code == 200                                 # untouched
    assert reset(client, world["admin"], 99999).status_code == 404
    assert client.patch(f"{API}/users/{users['outsider']}/deactivate", headers=world["admin"]).status_code == 200
    gone = reset(client, world["admin"], users["outsider"])
    assert gone.status_code == 422 and "deactivated" in gone.json()["detail"]
    asked = client.post(f"{API}/users/{users['owner']}/grant-requests", headers=login(client, "a2@example.test"),
                        json={"reason": "Cover for Q1"})                 # a2: a1 made this account (AR-24)
    assert asked.status_code == 201, asked.text
    pending = reset(client, world["admin"], users["owner"])
    assert pending.status_code == 422 and "open request for admin rights" in pending.json()["detail"]
    assert sign_in(client, "owner@example.test", PW).status_code == 200


# ---- the owner resets an admin -----------------------------------------------------------------------------------

@pytest.fixture
def script(monkeypatch):
    import scripts.reset_admin_password as mod

    class _S:
        migration_database_url = OWNER_URL
    monkeypatch.setattr(mod, "get_settings", lambda: _S())

    def go(email, *answers, operator="IS test"):
        it = iter(answers)
        monkeypatch.setattr(mod.getpass, "getpass", lambda prompt="": next(it))
        monkeypatch.setattr(mod.sys, "argv", ["reset_admin_password", "--email", email, "--operator", operator])
        mod.main()
    return go


def test_the_owner_script_resets_an_admin_only(client, world, owner, db, script):
    t = team(owner, world)
    h2 = login(client, "a2@example.test")
    with pytest.raises(SystemExit, match="Only an active administrator"):
        script("editor@example.test", NEW, NEW)
    with pytest.raises(SystemExit, match="No user"):
        script("nobody@example.test", NEW, NEW)
    with pytest.raises(SystemExit, match="must match"):
        script("a2@example.test", NEW, NEW + "x")
    assert sign_in(client, "a2@example.test", PW).status_code == 200                                 # untouched
    script("a2@example.test", NEW, NEW)
    assert client.get("/auth/me", headers=h2).status_code == 401
    s = sign_in(client, "a2@example.test", NEW)
    assert s.status_code == 200 and s.json()["must_change_password"] is False
    ev = events(db, t["a2"], "PASSWORD_RESET_BY_CLI")
    assert len(ev) == 1 and ev[0].detail == {"operator": "IS test"}
    assert ev[0].app_user_id is None                      # the owner acted, not the admin (not a self-reset)
    no_password_in_audit(owner, NEW)


def _depends_on(dependant, fn) -> bool:
    return any(d.call is fn or _depends_on(d, fn) for d in dependant.dependencies)


def test_only_two_routes_accept_a_temporary_password_session():
    """Sara (G1): a route that copies the `temporary_password_ok` guard must be added here on purpose."""
    from fastapi.routing import APIRoute

    from auth.dependencies import current_user, session_user
    from main import app
    open_to_temp = {(m, r.path) for r in app.routes if isinstance(r, APIRoute)
                    and _depends_on(r.dependant, session_user) and not _depends_on(r.dependant, current_user)
                    for m in r.methods}
    assert open_to_temp == {("GET", "/auth/me"), ("POST", "/auth/password")}


# ---- PW-5: a new account changes its password first; PW-4: a reset holds admin rights ---------------------------

def ask(client, h, uid):
    return client.post(f"{API}/users/{uid}/grant-requests", headers=h, json={"reason": "Cover for Q1"})


def approve(client, h, g):
    return client.post(f"{API}/grant-requests/{g['grant_id']}/approve", headers=h, json={"row_version": g["row_version"]})


def reset_row(owner, uid, by, days_ago):
    """An in-app reset made `days_ago` days back — the trail is append-only, so the past is written, not edited."""
    run(owner, "INSERT INTO audit_event (event_type, app_user_id, target_table, target_id, occurred_at) VALUES "
               "('PASSWORD_RESET', :a, 'app_user', :u, now() - make_interval(days => :d))", a=by, u=uid, d=days_ago)


def changed_row(owner, uid):
    """The user has since chosen their own password (the latest password event decides, by id)."""
    run(owner, "INSERT INTO audit_event (event_type, app_user_id, target_table, target_id) VALUES "
               "('PASSWORD_CHANGED', :u, 'app_user', :u)", u=uid)


def test_an_account_an_admin_creates_changes_its_password_at_first_sign_in(client, world, db, owner):
    """PW-5. The setup admin is not forced; a new account's first password does not start the 30 days (Ren), but it
    holds admin rights until the user changes it (sara HIGH)."""
    t = team(owner, world)
    h3 = login(client, "a3@example.test")
    r = client.post(f"{API}/users", headers=world["admin"], json={
        "email": "fresh@example.test", "display_name": "Fresh", "initial_password": PW, "user_kind": "USER"})
    uid = r.json()["app_user_id"]
    assert [e.app_user_id for e in events(db, uid, "PASSWORD_SET_AT_CREATION")] == [t["a1"]]
    unchanged = ask(client, h3, uid)
    assert unchanged.status_code == 409 and "not yet chosen" in unchanged.json()["detail"]
    s = sign_in(client, "fresh@example.test", PW)
    assert s.status_code == 200 and s.json()["must_change_password"] is True
    h = bearer(s.json()["access_token"])
    assert client.get(f"{API}/projects", headers=h).status_code == 403
    fresh = bearer(change(client, h, PW, NEW).json()["access_token"])
    assert client.get(f"{API}/projects", headers=fresh).status_code == 200
    assert sign_in(client, "fresh@example.test", NEW).json()["must_change_password"] is False
    assert sign_in(client, "admin@example.test", PW).json()["must_change_password"] is False
    assert ask(client, h3, uid).status_code == 201                                     # no 30 days after creation
    no_password_in_audit(owner, PW, NEW)


def test_a_reset_holds_a_request_for_30_days_and_for_ever_from_the_admin_who_did_it(client, world, owner):
    """PW-4 on the request."""
    t = team(owner, world)
    h1, h3 = world["admin"], login(client, "a3@example.test")
    tgt = owner_user(owner, "tgt@example.test")
    assert reset(client, h3, tgt).status_code == 200
    held = ask(client, h1, tgt)
    assert held.status_code == 409 and "last 30 days" in held.json()["detail"]
    mine = ask(client, h3, tgt)
    assert mine.status_code == 409 and "You reset" in mine.json()["detail"]
    old = owner_user(owner, "old@example.test")
    reset_row(owner, old, t["a3"], 29)
    changed_row(owner, old)
    late = ask(client, h1, old)
    assert late.status_code == 409 and "last 30 days" in late.json()["detail"]        # changed, still within 30
    old2 = owner_user(owner, "old2@example.test")
    reset_row(owner, old2, t["a3"], 31)
    unchanged = ask(client, h1, old2)
    assert unchanged.status_code == 409 and "not yet chosen" in unchanged.json()["detail"]   # 31 days, never changed
    changed_row(owner, old2)
    assert "You reset" in ask(client, h3, old2).json()["detail"]                       # any time ago
    assert ask(client, h1, old2).status_code == 201                                    # 31 days, changed, someone else


def test_a_reset_holds_the_approval_and_shows_on_the_card(client, world, owner):
    """PW-4 on the approval, and the last reset (who, when) on the pending request."""
    t = team(owner, world)
    h1, h3 = world["admin"], login(client, "a3@example.test")
    tgt = owner_user(owner, "tgt@example.test")
    reset_row(owner, tgt, t["a3"], 40)
    changed_row(owner, tgt)
    g = ask(client, h1, tgt).json()
    card = next(x for x in client.get(f"{API}/admin/grant-requests", headers=h1).json() if x["grant_id"] == g["grant_id"])
    assert card["target_last_reset_by"] == "A3" and card["target_last_reset_at"]
    mine = approve(client, h3, g)                                                       # a3 is otherwise independent
    assert mine.status_code == 409 and "You reset" in mine.json()["detail"]
    tgt2 = owner_user(owner, "tgt2@example.test")
    g2 = ask(client, h1, tgt2).json()
    assert next(x for x in client.get(f"{API}/admin/grant-requests", headers=h1).json()
                if x["grant_id"] == g2["grant_id"])["target_last_reset_at"] is None
    reset_row(owner, tgt2, t["a2"], 1)                    # a reset that landed after the request was opened
    changed_row(owner, tgt2)
    held = approve(client, h3, g2)
    assert held.status_code == 409 and "last 30 days" in held.json()["detail"]
    reset_row(owner, tgt2, t["a2"], 31)                   # newest row, older reset: the 1-day one still counts
    changed_row(owner, tgt2)
    again = approve(client, h3, g2)
    assert again.status_code == 409 and "last 30 days" in again.json()["detail"]
    assert not run(owner, "SELECT is_platform_admin FROM app_user WHERE app_user_id = :u", u=tgt2)[0]


def test_under_the_single_owner_setting_the_resetter_may_ask_but_the_30_days_still_hold(client, world, owner):
    """PW-4 with approvers at 1 (0079): like AR-24 the 'you reset them' rule stands aside; the hold does not."""
    from tests.test_approvers_setting import single_owner
    single_owner(owner)
    a1 = run(owner, "SELECT app_user_id FROM app_user WHERE email = 'admin@example.test'")[0]
    near = owner_user(owner, "near@example.test")
    reset_row(owner, near, a1, 29)
    changed_row(owner, near)
    held = ask(client, world["admin"], near)
    assert held.status_code == 409 and "last 30 days" in held.json()["detail"]
    far = owner_user(owner, "far@example.test")
    reset_row(owner, far, a1, 31)
    unchanged = ask(client, world["admin"], far)
    assert unchanged.status_code == 409 and "not yet chosen" in unchanged.json()["detail"]
    changed_row(owner, far)
    assert ask(client, world["admin"], far).status_code == 201


