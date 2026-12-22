"""Go-live G3, the review backlog Ben sent to be fixed (history SB-4): B2 password guesses, B6 hostile uploads, B12
scripts and a pending removal, B17 oversized numbers, B22 links under an off component, B24 the 90-day clean-up."""
import pytest
from sqlalchemy import create_engine, select, text

from database import SessionLocal
from models import AuditEvent, Base
from scripts import purge_import_rows as cli
from services import br_lines, components, control, effort, launch_scope, xlsx
from tests.conftest import OWNER_URL, PW, login
from tests.test_bulk_import import URL, book, rezip, staged, upload, with_dtd
from tests.test_import_purge import age, row_count
from tests.test_password_api import change, reset, sign_in
from tests.test_purge_api import ask, two  # noqa: F401 — two is a fixture
from tests.test_scope_api import ed  # noqa: F401 — fixture

API = "/api/v1"
EDITOR = "editor@example.test"
HUGE = 10 ** 25


@pytest.fixture
def owner():
    eng = create_engine(OWNER_URL)
    yield eng
    eng.dispose()


def events(db, kind) -> list[AuditEvent]:
    db.expire_all()
    return list(db.scalars(select(AuditEvent).where(AuditEvent.event_type == kind)
                           .order_by(AuditEvent.audit_event_id)))


def make_older(owner, kind: str) -> None:
    """The clock moves on 16 minutes: the audit log is append-only, so its guard is lifted for this one change."""
    with owner.begin() as c:
        c.execute(text("ALTER TABLE audit_event DISABLE TRIGGER USER"))
        c.execute(text("UPDATE audit_event SET occurred_at = occurred_at - interval '16 minutes' "
                       "WHERE event_type = :k"), {"k": kind})
        c.execute(text("ALTER TABLE audit_event ENABLE TRIGGER USER"))


# ---- B2 ------------------------------------------------------------------------------------------------------------

def test_the_sixth_sign_in_is_refused_even_with_the_right_password(client, world, db, owner):
    for _ in range(5):
        assert sign_in(client, EDITOR, "wrong-password").status_code == 401
    r = sign_in(client, "  EDITOR@example.test ", PW)                        # the same address, typed another way
    assert r.status_code == 429 and "15 minutes" in r.json()["detail"]
    assert [e.detail["email"] for e in events(db, "LOGIN_REFUSED")] == [EDITOR]
    assert sign_in(client, "reviewer@example.test", PW).status_code == 200   # nobody else is held up
    make_older(owner, "LOGIN_FAILED")
    assert sign_in(client, EDITOR, PW).status_code == 200


def test_an_unknown_address_is_refused_the_same_way(client, world):
    got = [sign_in(client, "nobody@example.test", "wrong-password") for _ in range(6)]
    known = [sign_in(client, EDITOR, "wrong-password") for _ in range(6)]
    assert [r.status_code for r in got] == [r.status_code for r in known] == [401] * 5 + [429]
    assert got[-1].json() == known[-1].json()


def test_a_good_sign_in_or_a_reset_starts_the_count_again(client, world):
    for _ in range(4):
        sign_in(client, EDITOR, "wrong-password")
    assert sign_in(client, EDITOR, PW).status_code == 200
    for _ in range(5):
        assert sign_in(client, EDITOR, "wrong-password").status_code == 401
    assert sign_in(client, EDITOR, PW).status_code == 429
    temp = reset(client, world["admin"], world["users"]["editor"]).json()["temporary_password"]
    assert sign_in(client, EDITOR, temp).status_code == 200


def test_change_password_stops_after_five_wrong_guesses(client, world, owner):
    h = login(client, EDITOR)
    new = "a-brand-new-passphrase"
    for _ in range(5):
        assert change(client, h, "not-my-password", new).status_code == 422
    assert change(client, h, PW, new).status_code == 429
    make_older(owner, "PASSWORD_CHANGE_FAILED")
    assert change(client, h, PW, new).status_code == 200


# ---- B6 ------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("what", ["validate", "check"])
def test_a_hostile_workbook_is_refused_and_recorded(client, ed, db, what):
    def send(body):
        return client.post(URL.format(p=ed["p"], what=what), content=body,
                           headers={**ed["h"], "Content-Type": xlsx.XLSX_MEDIA_TYPE})
    good = book([{"de_name": "Customer"}])
    assert send(rezip(good, {"xl/workbook.xml": with_dtd})).status_code == 422
    assert send(rezip(good, {"xl/media/pad.bin": lambda b: b"\0" * (101 * xlsx.MB)})).status_code == 422
    got = events(db, "IMPORT_VALIDATE_REFUSED")
    assert [e.detail["reason"] for e in got] == ["XML_DECLARATION", "EXPANDS_TOO_FAR"]
    assert all(e.project_id == ed["p"] and e.app_user_id and e.detail["target"] for e in got)
    assert db.scalar(text("SELECT count(*) FROM import_batch")) == 0


def test_an_ordinary_mistake_is_not_recorded_as_an_attack(client, ed, db):
    assert upload(client, ed, b"not a workbook").status_code == 422
    assert events(db, "IMPORT_VALIDATE_REFUSED") == []


# ---- B12 -----------------------------------------------------------------------------------------------------------

def test_every_all_project_script_leaves_a_project_awaiting_removal_alone(client, two, db):
    pid = two["p_solo"]
    assert ask(client, two["admin"], pid).status_code == 201
    before = db.scalar(text("SELECT max(audit_event_id) FROM audit_event"))
    who = "admin@example.test"
    runs = {"components": components.backfill(db, who), "br_lines": br_lines.backfill(db, who),
            "effort": effort.backfill(db, who), "control": control.backfill(db, who)["projects"],
            "launch": launch_scope.apply(db, who, "IS test")["projects"]}
    for name, rows in runs.items():
        skipped = [r["project_id"] for r in rows if r.get("skipped")]
        assert skipped == [pid], name
        assert len(rows) > 1, name                                          # the others were still worked through
    assert db.scalar(text("SELECT count(*) FROM audit_event WHERE audit_event_id > :b AND project_id = :p"),
                     {"b": before, "p": pid}) == 0


# ---- B17 -----------------------------------------------------------------------------------------------------------

def test_a_number_past_the_database_is_422_not_500(client, ed):
    c = client.__class__(client.app, raise_server_exceptions=False)
    r = c.post(f"{API}/projects/{ed['p']}/solutions", headers=ed["h"],
               json={"solution_name": "Portal", "category_code": "TECHNOLOGY"})
    assert r.status_code == 201, r.text
    row = r.json()
    r = c.delete(f"{API}/solutions/{row['solution_id']}", headers=ed["h"], params={"row_version": HUGE})
    assert r.status_code in (409, 422), r.text                              # refused, never a crash
    r = c.get(f"{API}/projects/{HUGE}", headers=ed["h"])
    assert r.status_code in (404, 422), r.text
    r = c.post(f"{API}/projects/{ed['p']}/issues", headers=ed["h"], json={
        "title": "Late", "raised_by_stakeholder_id": HUGE, "severity_code": "CRITICAL", "raised_date": "2026-12-01"})
    assert r.status_code in (404, 422), r.text


def test_the_shared_handler_names_an_out_of_range_number(client, monkeypatch):
    from services import auth_service
    monkeypatch.setattr(auth_service, "setup_required",
                        lambda db: db.execute(text("SELECT CAST(9223372036854775808 AS bigint)")).scalar())
    r = client.get("/auth/setup")
    assert r.status_code == 422 and r.json()["detail"] == "A number is too large."


# ---- B22 -----------------------------------------------------------------------------------------------------------

def test_every_gated_table_is_probed_or_exempt_by_name():
    """A new frozen table behind a component gate must be probed here, or a freeze could leave its rows out silently."""
    probed_itself = {"process_trigger", "application", "solution", "function_requirement", "issue", "phase",
                     "solution_phase", "solution_dependency", "benefit"}
    gated = {t for t, g in components.FREEZE_GATES.items() if g.all_of or g.any_of}
    assert gated == probed_itself | set(components.GATED_LINKS) | components.GATED_EXEMPT
    for t in components.GATED_LINKS:
        assert {"project_id", "is_active"} <= set(Base.metadata.tables[t].c.keys()), t


def test_a_live_link_under_an_off_component_blocks_the_freeze(client, ed, db, owner):
    from tests.test_solution_api import link, sol, two_brs
    br = two_brs(client, ed)[0]
    assert link(client, ed, br["br_id"], sol(client, ed)["solution_id"]).status_code == 201
    assert components.rows_in_off_component(db, ed["p"]) == []
    with owner.begin() as c:                                                # what no screen does: the switch alone
        c.execute(text("UPDATE project_component SET is_active = false WHERE project_id = :p AND component_code_id IN "
                       "(SELECT code_id FROM code_master WHERE category = 'PROJECT_COMPONENT' AND code = 'SOLUTION')"),
                  {"p": ed["p"]})
    db.expire_all()
    lines = components.rows_in_off_component(db, ed["p"])
    assert any(x["component"] == "SOLUTION" and x["sample"][0].startswith("br_solution ") for x in lines)


# ---- B24 -----------------------------------------------------------------------------------------------------------

def test_the_clean_up_command_fails_while_anything_is_overdue(client, ed, db, owner, capsys):
    held = age(owner, staged(client, ed, book([{"de_name": "Customer"}])), 91)
    with SessionLocal() as other:
        other.execute(text("SELECT 1 FROM import_batch WHERE import_batch_id = :b FOR UPDATE"), {"b": held})
        with pytest.raises(SystemExit) as e:
            cli.main()
        assert e.value.code == 1 and f"batches {held}" in capsys.readouterr().out
        other.rollback()
    cli.main()                                                              # the next run clears it and succeeds
    assert row_count(db, held) == 0
