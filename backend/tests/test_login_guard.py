"""VB-011: the web server runs on the limited login and never holds the owner's. Grade 1: with the owner login in reach,
every database guard is a formality, so each way it could be in reach stops the server."""
import os
import stat

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

import owner_config
from config import Settings
from scripts.split_env import split
from scripts.stamp_instance import stamp
from services import login_guard
from tests.admin_team import run
from tests.conftest import OWNER_URL

SECRET = "postgresql+psycopg://vb_owner:s3cret@db/x"


@pytest.fixture
def owner():
    eng = create_engine(OWNER_URL)
    yield eng
    eng.dispose()


@pytest.fixture
def files(tmp_path):
    env = tmp_path / ".env"
    env.write_text("DATABASE_URL=x\n")
    return {"env_file": env, "owner_file": tmp_path / ".env.owner"}


def test_the_servers_settings_do_not_know_the_owner_login():
    assert not [f for f in Settings.model_fields if "migration" in f or "owner" in f]


def test_the_limited_login_starts_and_every_reachable_owner_login_is_refused(db, owner, files):
    login_guard.check_startup(db, environ={}, **files)
    with pytest.raises(login_guard.OwnerLoginReachable, match="environment") as e:
        login_guard.check_startup(db, environ={owner_config.KEY: SECRET}, **files)
    assert "s3cret" not in str(e.value)
    files["env_file"].write_text(f"{owner_config.KEY}={SECRET}\n")
    with pytest.raises(login_guard.OwnerLoginReachable, match="split_env") as e:
        login_guard.check_startup(db, environ={}, **files)
    assert "s3cret" not in str(e.value)
    files["env_file"].write_text("")
    with Session(owner) as s, pytest.raises(login_guard.OwnerLoginReachable, match="owner's rights"):
        login_guard.check_startup(s, environ={}, **files)                       # DATABASE_URL names the owner


def test_a_shared_installation_refuses_a_readable_owner_file(db, owner, files):
    stamp(OWNER_URL, "test-a", restamp=False, operator="IS test")
    files["owner_file"].write_text(f"{owner_config.KEY}={SECRET}\n")
    login_guard.check_startup(db, environ={}, **files)                          # a developer's machine: both files
    db.rollback()
    with owner.begin() as c:
        c.exec_driver_sql("SELECT set_config('vb.operator', 'IS test', true)")
        c.exec_driver_sql("UPDATE vb_instance SET installation_kind = 'SHARED'")
    with pytest.raises(login_guard.OwnerLoginReachable, match="shared installation"):
        login_guard.check_startup(db, environ={}, **files)
    files["owner_file"].unlink()
    login_guard.check_startup(db, environ={}, **files)


def test_the_running_server_makes_the_check(client):
    """The harness holds the owner login in its environment, so a real start (the lifespan) must stop on it."""
    assert os.environ[owner_config.KEY]
    from main import app
    with pytest.raises(login_guard.OwnerLoginReachable), TestClient(app):
        pass


def test_the_owner_jobs_read_their_own_environment_then_their_own_file(tmp_path, monkeypatch):
    monkeypatch.setattr(owner_config, "OWNER_FILE", tmp_path / ".env.owner")
    assert owner_config.owner_url() == OWNER_URL
    monkeypatch.delenv(owner_config.KEY)
    with pytest.raises(SystemExit, match="not set"):
        owner_config.owner_url()
    (tmp_path / ".env.owner").write_text(f"{owner_config.KEY}={SECRET}\n")
    assert owner_config.owner_url() == SECRET


# ---- scripts.split_env ---------------------------------------------------------------------------------------------

OLD = f"# mine\nDATABASE_URL=app\n{owner_config.KEY}={SECRET}\nTEST_{owner_config.KEY}=t\nJWT_SECRET_KEY=j\n"


def test_split_moves_the_owner_login_and_nothing_else(tmp_path):
    (tmp_path / ".env").write_text(OLD)
    assert split(tmp_path) == [owner_config.KEY, f"TEST_{owner_config.KEY}"]
    assert (tmp_path / ".env").read_text() == "# mine\nDATABASE_URL=app\nJWT_SECRET_KEY=j\n"
    assert f"{owner_config.KEY}={SECRET}\n" in (tmp_path / ".env.owner").read_text()
    for f in (".env", ".env.owner"):
        assert stat.S_IMODE((tmp_path / f).stat().st_mode) == 0o600
    assert split(tmp_path) == []                                                # again: nothing to do
    assert sorted(p.name for p in tmp_path.iterdir()) == [".env", ".env.owner"]


def test_split_never_overwrites_a_different_owner_login(tmp_path):
    (tmp_path / ".env").write_text(OLD)
    (tmp_path / ".env.owner").write_text(f"{owner_config.KEY}=another\n")
    with pytest.raises(SystemExit, match="settle by hand"):
        split(tmp_path)
    assert (tmp_path / ".env").read_text() == OLD
    assert (tmp_path / ".env.owner").read_text() == f"{owner_config.KEY}=another\n"


def test_a_stamp_is_an_audit_event_naming_the_operator(owner):
    """B9: a change of the server's identity leaves a record."""
    stamp(OWNER_URL, "prod-1", restamp=False, operator="Ann IS")
    stamp(OWNER_URL, "uat-1", restamp=True, operator="Bob IS")
    with owner.connect() as c:
        got = c.exec_driver_sql("SELECT event_type, detail->>'from', detail->>'to', detail->>'operator' FROM audit_event "
                                "WHERE target_table = 'vb_instance' ORDER BY audit_event_id").all()
    assert [tuple(r) for r in got] == [("INSTANCE_STAMPED", None, "prod-1", "Ann IS"),
                                       ("INSTANCE_RESTAMPED", "prod-1", "uat-1", "Bob IS")]
    assert run(owner, "SELECT operator_name FROM vb_instance_setting_log")[0] == "Ann IS"
