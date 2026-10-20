"""Slice 16 step 10a — running a DELETE purge (scripts/purge_project.py, services/purge_run.py; spec §10 criteria 6–12,
14; schema §7, §8; Q-71, S1, S2).

Grade 1: a wrong scope deletes another client's work, a half purge leaves a project without its record, a key left
alive leaves a "deleted" client readable. Proven against the test database as the owner, end to end: every row of the
project gone (by a catalog query, not a hand list), every other row byte-identical, keys destroyed and proven on a
stored file, each refusal deleting nothing, and a failure part-way leaving every row in place and the request open."""
from contextlib import contextmanager

import pytest
from sqlalchemy import create_engine, text

from scripts import purge_project
from services import purge_run
from services.archive_store import tombstone_name
from tests.conftest import OWNER_URL
from tests.test_archive import INSTANCE, arch  # noqa: F401 — arch is a fixture
from tests.test_baseline import approve as approve_baseline
from tests.test_baseline import bid, freeze, owner_exec, scope
from tests.test_purge_requests import admins, approve, codes, req  # noqa: F401 — admins is a fixture
from tests.test_scope_api import ed  # noqa: F401 — ed is a fixture

EXECUTOR = "owner@example.test"                             # the approver; not the requester


@contextmanager
def owner():
    eng = create_engine(OWNER_URL)
    try:
        with eng.connect() as c:
            yield c
    finally:
        eng.dispose()


def q(sql, **params):
    with owner() as c:
        return c.execute(text(sql), params).all()


def age(pp):
    """Test-only: the approval 25 hours old (the request guard set aside for that one statement)."""
    owner_exec("ALTER TABLE project_purge DISABLE TRIGGER trg_project_purge_guard; "
               f"UPDATE project_purge SET approved_at = now() - interval '25 hours' "
               f"WHERE project_purge_id = {pp['project_purge_id']}; "
               "ALTER TABLE project_purge ENABLE TRIGGER trg_project_purge_guard")


@pytest.fixture
def setup(client, world, ed, admins, arch):
    """`ed`'s project with scope, a frozen and signed baseline and its files; another project with its own baseline;
    an approved DELETE request on the first, 25 hours old."""
    scope(client, ed)
    b = bid(freeze(client, ed))
    approve_baseline(client, ed, b)
    other_b = bid(freeze(client, ed, project=world["p_sales"], headers=world["admin"]))
    c = codes(client, world, ed["p"])
    pp = approve(client, admins["b"], req(client, admins["a"], ed["p"], c), c)
    age(pp)
    store, keys = arch
    return {"p": ed["p"], "other": world["p_sales"], "b": b, "other_b": other_b, "pp": pp, "c": c,
            "store": store, "keys": keys}


def fingerprint(project_id):
    """Per table, an md5 of every row that is not the project's — the other projects' data, byte for byte."""
    out = {}
    with owner() as c:
        delete, fks = purge_run.classify(c)
        pred = purge_run._predicates(delete, purge_run._with_project_id(c), fks)
        for t in sorted(delete | purge_run.NO_PROJECT_DATA - {"alembic_version"}):
            where = f"({pred[t]}) IS NOT TRUE" if t in pred else "true"
            if t == "audit_event":                          # the purge adds its own kept record; the rest must hold
                where += " AND event_type NOT IN ('PROJECT_PURGED', 'PURGE_KEYS_DESTROYED', 'PURGE_ARCHIVE_WRITTEN')"
            out[t] = c.execute(text(f"SELECT count(*), md5(coalesce(string_agg(x::text, '|' ORDER BY x::text), '')) "
                                    f"FROM public.{t} x WHERE {where}"), {"p": project_id}).one()
    return out


def run(s, confirm=None, executor=EXECUTOR):
    with owner() as c:
        return purge_run.run(c, s["pp"]["project_purge_id"], confirm or s["c"], executor, s["store"], s["keys"],
                             INSTANCE)


def test_a_delete_purge_removes_the_project_and_nothing_else(setup):
    s = setup
    files = [r[0] for r in q("SELECT object_name FROM baseline_archive WHERE project_id = :p AND object_name IS NOT NULL",
                             p=s["p"])]
    assert len(files) == 2                                  # the scope file and the sign-off file
    before = fingerprint(s["p"])
    done = run(s)
    assert done["counts"]["baseline"] == 1 and done["counts"]["project"] == 1
    # criterion 7: no row of the project in any table with a project_id, no shadow or header of its baselines
    for (t,) in q("SELECT table_name FROM information_schema.columns WHERE table_schema = 'public' "
                  "AND column_name = 'project_id' AND table_name NOT IN ('project_purge')"):
        assert q(f"SELECT count(*) FROM {t} WHERE project_id = :p", p=s["p"])[0][0] == 0, t
    assert q("SELECT count(*) FROM baseline_bfc_node WHERE baseline_id = :b", b=s["b"])[0][0] == 0
    # criterion 8: every other row byte-identical
    assert fingerprint(s["p"]) == before
    # criterion 9: the keys are gone, proven on a stored file that no longer decrypts; the tombstone is there
    keys = q("SELECT key_name, destroyed_at IS NOT NULL, was_present, proof_object_name FROM project_purge_key "
             "WHERE project_purge_id = :i", i=s["pp"]["project_purge_id"])
    assert keys == [(f"vb-{INSTANCE}-proj-{s['p']}", True, True, keys[0][3])] and keys[0][3] in files
    assert not s["keys"].exists(s["p"])
    assert s["store"].exists(tombstone_name(INSTANCE, s["p"]))
    # criterion 10: the purge record names codes, actors and counts; no other audit row of the project remains
    (detail,) = q("SELECT detail FROM audit_event WHERE event_type = 'PROJECT_PURGED'")[0]
    assert detail["project_code"] and detail["client_code"] and detail["counts"]["baseline"] == 1
    assert detail["requested_by_user_id"] != detail["approved_by_user_id"]
    assert q("SELECT count(*) FROM audit_event WHERE project_id = :p", p=s["p"])[0][0] == 0
    assert [r[0] for r in q("SELECT event_type FROM audit_event WHERE project_id IS NULL AND event_type LIKE 'PURGE%' "
                            "OR event_type = 'PROJECT_PURGED' ORDER BY audit_event_id")] == \
        ["PURGE_REQUESTED", "PURGE_APPROVED", "PROJECT_PURGED", "PURGE_KEYS_DESTROYED"]
    (state,) = q("SELECT executed_at IS NOT NULL, backups_age_out_on > CURRENT_DATE FROM project_purge "
                 "WHERE project_purge_id = :i", i=s["pp"]["project_purge_id"])
    assert state == (True, True)


EXPECT = {"wrong code": "does not match", "requester": "requester cannot execute", "not an admin": "not a live",
          "under 24 h": "24 hours", "cancelled": "not open"}


@pytest.mark.parametrize("case", ["wrong code", "requester", "not an admin", "under 24 h", "cancelled"])
def test_each_refusal_deletes_nothing(setup, client, world, admins, case):
    """Criterion 6 (and 15): the script refuses before any delete; the project and its baselines stay."""
    s = setup
    kw = {}
    if case == "wrong code":
        kw["confirm"] = s["c"] + "X"
    elif case == "requester":
        kw["executor"] = "admin@example.test"
    elif case == "not an admin":
        kw["executor"] = "editor@example.test"
    elif case == "under 24 h":
        owner_exec("ALTER TABLE project_purge DISABLE TRIGGER trg_project_purge_guard; "
                   f"UPDATE project_purge SET approved_at = now() WHERE project_purge_id = {s['pp']['project_purge_id']}; "
                   "ALTER TABLE project_purge ENABLE TRIGGER trg_project_purge_guard")
    else:
        rv = q("SELECT row_version FROM project_purge WHERE project_purge_id = :i", i=s["pp"]["project_purge_id"])[0][0]
        r = client.post(f"/api/v1/purge-requests/{s['pp']['project_purge_id']}/cancel", headers=admins["a"],
                        json={"row_version": rv})
        assert r.status_code == 200, r.text
    with pytest.raises(purge_run.PurgeRefused, match=EXPECT[case]):           # sara L9: this refusal, not another
        run(s, **kw)
    assert q("SELECT count(*) FROM project WHERE project_id = :p", p=s["p"])[0][0] == 1
    assert q("SELECT count(*) FROM baseline WHERE project_id = :p", p=s["p"])[0][0] == 1
    assert s["keys"].exists(s["p"])


def test_one_row_more_than_counted_rolls_back(setup, monkeypatch):
    """Criterion 14: a count that does not match what a statement deleted stops the purge, naming the table."""
    real = purge_run.plan

    def short(c, p):
        out = real(c, p)
        n, t = out.counts["bfc_node"]
        out.counts["bfc_node"] = (n - 1, t)                  # as if another project's row were caught too
        return out
    monkeypatch.setattr(purge_run, "plan", short)
    before = fingerprint(-1)
    with pytest.raises(purge_run.PurgeRefused, match="bfc_node: deleted"):
        run(setup)
    assert fingerprint(-1) == before                        # every row of every project still there


def test_a_failure_part_way_leaves_every_row_and_the_request_open(setup, monkeypatch):
    """Criterion 12: one transaction — a failure after the deletes rolls all of them back."""
    def boom(*a, **k):
        raise RuntimeError("forced")
    monkeypatch.setattr(purge_run, "_prove", boom)
    before = fingerprint(-1)
    with pytest.raises(RuntimeError, match="forced"):
        run(setup)
    assert fingerprint(-1) == before
    assert q("SELECT executed_at FROM project_purge WHERE project_purge_id = :i",
             i=setup["pp"]["project_purge_id"]) == [(None,)]
    assert setup["keys"].exists(setup["p"])


def test_a_table_nobody_classified_stops_the_purge(setup):
    """Criterion 6, last clause: the next slice's new table cannot be skipped silently."""
    owner_exec("CREATE TABLE zz_unclassified (x integer)")
    try:
        with pytest.raises(purge_run.PurgeRefused, match="zz_unclassified is in neither"):
            run(setup)
    finally:
        owner_exec("DROP TABLE zz_unclassified")
    assert q("SELECT count(*) FROM project WHERE project_id = :p", p=setup["p"])[0][0] == 1


def test_the_order_puts_children_first_and_the_code_cycle_in_one_statement():
    with owner() as c:
        delete, fks = purge_run.classify(c)
        order = purge_run._groups(delete, fks)
    flat = [t for g in order for t in g]
    pos = {t: i for i, t in enumerate(flat)}
    group_of = {t: i for i, g in enumerate(order) for t in g}
    for ch, pa, _, _ in fks:
        if ch in delete and pa in delete and ch != pa and group_of[ch] != group_of[pa]:
            assert group_of[ch] < group_of[pa], (ch, pa)
    assert ["code_master", "project"] in order               # schema §8 row 13
    assert pos["baseline_archive"] < pos["baseline"] and pos["baseline_bfc_node"] < pos["baseline"]
    assert "project_purge" not in delete and "client" not in delete


def test_the_script_dry_run_deletes_nothing_and_the_real_run_purges(setup, capsys, monkeypatch):
    from config import get_settings
    monkeypatch.setattr(get_settings(), "migration_database_url", OWNER_URL)
    s = setup
    argv = ["--request", str(s["pp"]["project_purge_id"]), "--executor", EXECUTOR]
    assert purge_project.main(argv + ["--dry-run"], confirm=s["c"]) == 0
    assert "baseline: 1" in capsys.readouterr().out
    assert q("SELECT count(*) FROM project WHERE project_id = :p", p=s["p"])[0][0] == 1
    assert purge_project.main(argv, confirm=s["c"] + "X") == 2
    assert purge_project.main(argv, confirm=s["c"]) == 0
    assert q("SELECT count(*) FROM project WHERE project_id = :p", p=s["p"])[0][0] == 0


# ---- step 10b: ARCHIVE ------------------------------------------------------------------------------------------------
@pytest.fixture
def archived(client, world, ed, admins, arch, monkeypatch):
    """As `setup`, but the project closed and due, and the request an ARCHIVE."""
    from datetime import date, timedelta
    from services import purge
    monkeypatch.setattr(purge, "due_on", lambda closed_on: date.today() - timedelta(days=1))
    scope(client, ed)
    b = bid(freeze(client, ed))
    approve_baseline(client, ed, b)
    rv = client.get(f"/api/v1/projects/{ed['p']}", headers=world["admin"]).json()["row_version"]
    assert client.patch(f"/api/v1/projects/{ed['p']}", headers=world["admin"],
                        json={"status_code": "CLOSED", "row_version": rv}).status_code == 200
    c = codes(client, world, ed["p"])
    pp = approve(client, admins["b"], req(client, admins["a"], ed["p"], c, kind="ARCHIVE"), c)
    age(pp)
    store, keys = arch
    return {"p": ed["p"], "b": b, "pp": pp, "c": c, "store": store, "keys": keys}


def test_an_archive_writes_and_verifies_the_project_file_then_removes_the_project_keeping_its_keys(archived):
    """Criteria 21, 29: the file decrypts afterwards, every baseline inside verifies, the unsigned section holds the
    live rows and the activity history; the key is kept, its rows read 'held for the archive'."""
    from services import project_archive
    s = archived
    done = run(s)
    assert done["keys"] == {"held": True}
    assert q("SELECT count(*) FROM project WHERE project_id = :p", p=s["p"])[0][0] == 0
    ((name, size),) = q("SELECT archive_object_name, archive_byte_size FROM project_purge WHERE project_purge_id = :i",
                        i=s["pp"]["project_purge_id"])
    assert name == project_archive.object_name(INSTANCE, s["p"], s["pp"]["project_purge_id"])
    blob = s["store"].get(name)
    assert len(blob) == size and project_archive.verify_file(blob, s["keys"], name) == {"ok": True,
                                                                                         "first_mismatch": None}
    plain = project_archive.open_file(blob, s["keys"])[1]
    assert sorted(f["plain"]["part"] for f in plain["baselines"]) == ["SCOPE", "SIGNOFF"]
    tables = {t["table"]: t["rows"] for t in plain["unsigned"]["tables"]}
    assert plain["unsigned"]["label"] == project_archive.UNSIGNED
    assert tables["bfc_node"] and tables["project"] and tables["audit_event"]     # live rows and the history
    assert "baseline" not in tables and not any(t.startswith("baseline_") for t in tables)
    assert s["keys"].exists(s["p"])
    assert q("SELECT count(*) FROM project_purge_key WHERE project_purge_id = :i AND destroyed_at IS NULL",
             i=s["pp"]["project_purge_id"])[0][0] >= 1
    assert q("SELECT count(*) FROM audit_event WHERE event_type = 'PURGE_ARCHIVE_WRITTEN'")[0][0] == 1
    # a changed byte in the unsigned section fails its digest
    env, body = project_archive.open_file(blob, s["keys"])
    body["unsigned"]["tables"][0]["rows"].append("planted")
    assert project_archive.check(body) == "unsigned section digest"


def test_an_archive_stops_before_writing_when_a_baseline_file_is_not_current(archived):
    """Criterion 25 (U3): a check-failed current file stops the ARCHIVE before anything is written or deleted."""
    s = archived
    owner_exec(f"UPDATE baseline_archive SET check_failed_at = now(), last_check_error = 'VerifyFailed: test' "
               f"WHERE baseline_id = {s['b']} AND archive_part = 'SCOPE'")
    with pytest.raises(purge_run.PurgeRefused, match=f"baseline {s['b']} SCOPE"):
        run(s)
    assert q("SELECT count(*) FROM project WHERE project_id = :p", p=s["p"])[0][0] == 1
    assert q("SELECT archive_object_name FROM project_purge WHERE project_purge_id = :i",
             i=s["pp"]["project_purge_id"]) == [(None,)]


def test_a_project_file_that_fails_verification_as_stored_stops_the_archive(archived, monkeypatch):
    """Criterion 22: verification of the stored bytes fails → nothing recorded, nothing deleted."""
    from services import project_archive
    real, calls = project_archive.verify_file, []

    def flaky(blob, keys, name=None):
        calls.append(1)
        return real(blob, keys, name) if len(calls) == 1 else {"ok": False, "first_mismatch": "forced"}
    monkeypatch.setattr(project_archive, "verify_file", flaky)
    with pytest.raises(purge_run.PurgeRefused, match="does not verify"):
        run(archived)
    assert q("SELECT count(*) FROM project WHERE project_id = :p", p=archived["p"])[0][0] == 1
    assert q("SELECT archive_object_name FROM project_purge WHERE project_purge_id = :i",
             i=archived["pp"]["project_purge_id"]) == [(None,)]


def test_a_delete_archive_destroys_the_held_keys_then_the_files(archived, client, admins):
    """Criterion 23 (AR-9): four eyes and the 24 h again; afterwards no file of the project opens, the marker is
    written, the request is executed and its files counted."""
    s = archived
    run(s)
    files = s["store"].names(f"{INSTANCE}/{s['p']}")
    assert len(files) == 3                                   # scope, sign-off, project file
    r = client.post(f"/api/v1/purge-requests/{s['pp']['project_purge_id']}/delete-archive", headers=admins["a"],
                    json={"reason": "Contract clause 9: delete on request", "confirm_text": s["c"]})
    assert r.status_code == 201, r.text
    da = approve(client, admins["b"], r.json(), s["c"])
    with owner() as c, pytest.raises(purge_run.PurgeRefused, match="24 hours"):
        purge_run.run_delete_archive(c, da["project_purge_id"], s["c"], EXECUTOR, s["store"], s["keys"], INSTANCE)
    age(da)
    with owner() as c:
        out = purge_run.run_delete_archive(c, da["project_purge_id"], s["c"], EXECUTOR, s["store"], s["keys"],
                                           INSTANCE)
    assert out["files_deleted"] == 3 and s["store"].names(f"{INSTANCE}/{s['p']}") == []
    assert not s["keys"].exists(s["p"])
    assert s["store"].exists(tombstone_name(INSTANCE, s["p"]) + ".keys-destroyed")
    assert q("SELECT count(*) FROM project_purge_key WHERE project_purge_id = :i AND destroyed_at IS NULL",
             i=s["pp"]["project_purge_id"])[0][0] == 0
    assert q("SELECT executed_at IS NOT NULL, files_deleted_count FROM project_purge WHERE project_purge_id = :i",
             i=da["project_purge_id"]) == [(True, 3)]


def test_while_a_purge_runs_another_project_freezes_and_the_purged_one_refuses_writes(setup, client, world, ed,
                                                                                      monkeypatch):
    """Spec §13's two concurrency tests: the purge paused after its deletes, inside its transaction — a freeze in
    another project completes and its reads work; a write to the purged project is refused (409 PURGE_PENDING)."""
    import threading
    paused, go, errors = threading.Event(), threading.Event(), []
    real = purge_run._prove

    def hold(c, p, pid):
        paused.set()
        assert go.wait(60)
        return real(c, p, pid)
    monkeypatch.setattr(purge_run, "_prove", hold)

    def purge():
        try:
            run(setup)
        except Exception as exc:                            # noqa: BLE001 — reported below
            errors.append(exc)
    t = threading.Thread(target=purge)
    t.start()
    try:
        assert paused.wait(60)
        other = bid(freeze(client, ed, project=world["p_sales"], headers=world["admin"]))
        r = client.get(f"/api/v1/baselines/{setup['other_b']}", headers=world["admin"])
        assert r.status_code == 200, r.text
        r = client.post(f"/api/v1/projects/{setup['p']}/bfc-nodes", headers=ed["h"], json={"node_name": "Late"})
        assert r.status_code == 409 and r.headers.get("X-VB-Error") == "PURGE_PENDING", r.text
    finally:
        go.set()
        t.join(60)
    assert not errors, errors
    assert other and q("SELECT count(*) FROM project WHERE project_id = :p", p=setup["p"])[0][0] == 0


# ---- sara on step 10 --------------------------------------------------------------------------------------------------
def test_a_key_step_that_stops_after_the_commit_says_so_and_finish_completes_it(setup, monkeypatch, capsys):
    """H1: the project is removed but the key survives a failure → PurgeIncomplete (exit 3, never 'nothing deleted');
    --finish destroys the key and proves it."""
    from config import get_settings
    monkeypatch.setattr(get_settings(), "migration_database_url", OWNER_URL)
    s = setup
    real = purge_run._destroy_one

    def broken(*a, **k):
        raise OSError("disk")
    monkeypatch.setattr(purge_run, "_destroy_one", broken)
    argv = ["--request", str(s["pp"]["project_purge_id"]), "--executor", EXECUTOR]
    assert purge_project.main(argv, confirm=s["c"]) == 3
    assert "INCOMPLETE — the project is removed" in capsys.readouterr().err
    assert q("SELECT count(*) FROM project WHERE project_id = :p", p=s["p"])[0][0] == 0
    assert s["keys"].exists(s["p"])                          # the key is still alive: the failure H1 is about
    monkeypatch.setattr(purge_run, "_destroy_one", real)
    assert purge_project.main(argv + ["--finish"]) == 0
    assert not s["keys"].exists(s["p"])
    assert q("SELECT destroyed_at IS NOT NULL, proof_object_name IS NOT NULL FROM project_purge_key "
             "WHERE project_purge_id = :i", i=s["pp"]["project_purge_id"]) == [(True, True)]
    assert purge_project.main(argv + ["--finish"]) == 0       # idempotent


def test_a_dry_run_can_never_be_a_destroying_run(setup):
    """H2: --dry-run with --delete-archive (or --finish) is refused by the parser."""
    for extra in (["--delete-archive"], ["--finish"]):
        with pytest.raises(SystemExit):
            purge_project.main(["--request", "1", "--executor", EXECUTOR, "--dry-run", *extra])


def test_only_this_instances_exact_key_name_is_ours():
    """M1: an instance id may hold '-'; `vb-uat-2-proj-5` is not instance `uat`'s key."""
    from services.archive_store import ProjectKeys
    keys = ProjectKeys("/nonexistent", "uat")
    assert purge_run._ours("vb-uat-proj-5", keys) and not purge_run._ours("vb-uat-2-proj-5", keys)
    assert not purge_run._ours("vb-uat-proj-5x", keys)


def test_a_recorded_project_file_that_no_longer_verifies_stops_the_rerun(archived):
    """M4: the file recorded by a first run is re-verified before the second run deletes anything."""
    s = archived
    with owner() as c:
        rec = purge_run.write_project_file(c, s["pp"]["project_purge_id"], s["c"], EXECUTOR, s["store"], s["keys"],
                                           INSTANCE)
    path = s["store"]._path(rec["object_name"])
    import os
    os.chmod(path, 0o600)
    path.write_bytes(path.read_bytes()[:-5])
    with pytest.raises(purge_run.PurgeRefused, match="recorded project file no longer verifies"):
        run(s)
    assert q("SELECT count(*) FROM project WHERE project_id = :p", p=s["p"])[0][0] == 1
