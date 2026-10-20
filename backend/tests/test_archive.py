"""Slice 16 step 3 — the baseline archive writer (slice16_spec §7; criteria 1–4, 17–19; §17 R6, R9, R10, R16, R18, R19).

Grade 2 (spec §13): a missing file is visible as owed; what must be proven is that a written file can be checked on
its own. The Python recompute is proven equal to the SQL hash for every column type found in any shadow, and end to
end on a baseline of a project holding rows in the frozen tables. Each test gets its own temporary archive and key
folders and its own instance stamp."""
import base64
import hashlib
import json
import threading

import pytest
from sqlalchemy import select, text

from config import get_settings
from models import BaselineArchive
from models.baseline import SHADOW_TABLES
from services import archive, freeze_set, instance
from services.archive_store import ArchiveStore, ObjectExists, ProjectKeys, tombstone_name
from tests.test_access import _seed_restricted
from tests.test_baseline import approve, bid, freeze, owner_exec, scope
from tests.test_scope_api import API, ed  # noqa: F401 — ed is a fixture

INSTANCE = "test-archive"


@pytest.fixture
def arch(tmp_path, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "vb_instance_id", INSTANCE)
    monkeypatch.setattr(s, "vb_archive_dir", str(tmp_path / "files"))
    monkeypatch.setattr(s, "vb_archive_key_dir", str(tmp_path / "keys"))
    owner_exec(f"INSERT INTO vb_instance (instance_id) VALUES ('{INSTANCE}')")
    return ArchiveStore(tmp_path / "files"), ProjectKeys(tmp_path / "keys", INSTANCE)


def row(db, b, part="SCOPE"):
    db.expire_all()
    return db.get(BaselineArchive, (b, part, 1))


def test_a_freeze_writes_its_file_and_the_file_verifies_on_its_own(client, ed, db, arch):
    """Criteria 1, 2: written right after the freeze, under an ids-only name; decrypting and recomputing every row
    hash and the digest in Python matches what the baseline froze."""
    store, keys = arch
    scope(client, ed)
    b = bid(freeze(client, ed))
    r = row(db, b)
    assert r.written_at is not None and r.object_name == f"{INSTANCE}/{ed['p']}/{b}.json.enc"
    blob = store.get(r.object_name)
    assert hashlib.sha256(blob).hexdigest() == r.file_sha256 and len(blob) == r.byte_size
    assert archive.verify_file(blob, keys, r.object_name) == {"ok": True, "first_mismatch": None}
    env, plain = archive.open_file(blob, keys)
    stored = db.execute(text("SELECT content_digest FROM baseline WHERE baseline_id = :b"), {"b": b}).scalar()
    assert plain["content_digest"] == stored and archive.digest_of(plain["tables"]) == stored
    assert [t["table"] for t in plain["tables"]] == [e.table for e in freeze_set.at_spec(plain["hash_spec_version"])]
    # ids only outside the ciphertext: every envelope field but the sealed ones is an id, a format or a key ref
    outside = {k: v for k, v in env.items() if k not in ("ciphertext", "wrapped_data_key", "nonce")}
    assert outside == {"format": archive.FORMAT, "instance_id": INSTANCE, "project_id": ed["p"], "baseline_id": b,
                       "part": "SCOPE", "key_ref": f"vb-{INSTANCE}-proj-{ed['p']}@1"}
    assert b"Order to cash" not in blob and b"Take order" not in blob


def test_the_python_hash_equals_the_sql_hash_for_every_shadow_column_type(db):
    """Criterion 2's foundation: every PostgreSQL type a shadow column has, through ::text, hashes the same way in
    Python as in freeze_set.hash_sql — NULL, empty, unicode and separator characters included."""
    samples = {"bigint": ["0", "-7", "9007199254740993"], "integer": ["42"], "smallint": ["-3"],
               "numeric": ["0.50", "12.00", "100"], "boolean": ["true", "false"], "date": ["2026-10-20"],
               "text": ["", "Approve ↔ order", "a\x1fb", "x\x1ey", "ไทย 日本"],
               "character varying": ["", "SOL-0001"], "character": ["a" * 64],
               "timestamp with time zone": ["2026-10-20 09:30:00+07"]}
    types = set()
    for t in SHADOW_TABLES.values():
        for c in t.columns:
            types.add(db.execute(text("SELECT format_type(atttypid, NULL) FROM pg_attribute WHERE attrelid = "
                                      "CAST(:t AS regclass) AND attname = :c"), {"t": t.name, "c": c.name}).scalar())
    assert types - set(samples) - {"ARRAY"} == set(), types - set(samples)
    for typ, values in samples.items():
        for v in [*values, None]:
            sql = db.execute(select(freeze_set.hash_sql([text(f"CAST(CAST(:v AS {typ}) AS text)")]).label("h")),
                             {"v": v}).scalar()
            as_text = db.execute(text(f"SELECT CAST(CAST(:v AS {typ}) AS text)"), {"v": v}).scalar()
            assert archive.row_hash([as_text]) == sql, (typ, v)
    pair = db.execute(select(freeze_set.hash_sql([text("'a'"), text("CAST(NULL AS text)"), text("'b'")]))).scalar()
    assert archive.row_hash(["a", None, "b"]) == pair


def test_a_rich_baseline_verifies_table_by_table(client, world, db, arch):
    """End to end on the leak test's restricted project: many shadows hold rows; each row's stored hash recomputes."""
    store, keys = arch
    pid, _, _ = _seed_restricted(client, world)
    b = db.execute(text("SELECT max(baseline_id) FROM baseline WHERE project_id = :p"), {"p": pid}).scalar()
    r = row(db, b)
    _, plain = archive.open_file(store.get(r.object_name), keys)
    filled = [t["table"] for t in plain["tables"] if t["rows"]]
    assert len(filled) >= 12, filled
    assert archive.check_scope(plain) is None


def test_a_changed_byte_fails_and_names_what_and_the_store_is_write_once(client, ed, db, arch):
    """Criterion 3: a tampered file fails verify; a recomputed mismatch names table and source id; a second write to
    the same name is refused."""
    store, keys = arch
    scope(client, ed)
    b = bid(freeze(client, ed))
    r = row(db, b)
    blob = bytearray(store.get(r.object_name))
    env = json.loads(bytes(blob))
    ct = bytearray(base64.b64decode(env["ciphertext"]))
    ct[10] ^= 1
    env["ciphertext"] = base64.b64encode(bytes(ct)).decode()
    assert archive.verify_file(json.dumps(env).encode(), keys)["first_mismatch"] == "cannot decrypt"
    _, plain = archive.open_file(bytes(blob), keys)
    t = next(t for t in plain["tables"] if t["rows"] and t["hashed_columns"])
    t["rows"][0]["columns"][t["hashed_columns"][0]] = "changed"
    assert archive.check_scope(plain) == f"{t['table']} source_id {t['rows'][0]['source_id']}"
    with pytest.raises(ObjectExists):
        store.put_once(r.object_name, b"anything")


def test_swapped_ids_fail_verify(client, ed, db, arch):
    """Criterion 19 (R18): the ids are the cipher's associated data, and the name must match them."""
    store, keys = arch
    scope(client, ed)
    b = bid(freeze(client, ed))
    r = row(db, b)
    env = json.loads(store.get(r.object_name))
    env["baseline_id"] = b + 1
    assert archive.verify_file(json.dumps(env).encode(), keys)["ok"] is False
    assert archive.verify_file(store.get(r.object_name), keys, f"{INSTANCE}/{ed['p']}/{b + 1}.json.enc")["ok"] is False


def test_a_writer_failure_never_fails_the_freeze_and_the_backlog_writes_it_later(client, ed, db, arch, monkeypatch):
    """Criterion 4 (and R10, R19): unconfigured, the freeze succeeds and the row stays owed; a failing write keeps a
    fixed error text and waits; the backlog command writes it once things are right."""
    from scripts import write_archives
    store, keys = arch
    s = get_settings()
    monkeypatch.setattr(s, "vb_archive_dir", None)
    scope(client, ed)
    b = bid(freeze(client, ed))
    assert row(db, b).written_at is None and row(db, b).attempt_count == 0
    monkeypatch.setattr(s, "vb_archive_dir", str(store.root))
    monkeypatch.setattr(archive, "check_scope", lambda plain: "digest")
    inst = instance.require(db)
    assert archive.write_pending(db, store, keys, inst)["failed"] == 1
    r = row(db, b)
    assert (r.attempt_count, r.last_error) == (1, "DigestMismatch: " + archive.ERRORS["DigestMismatch"])
    assert archive.write_pending(db, store, keys, inst)["failed"] == 0        # waits RETRY_AFTER
    monkeypatch.undo()
    monkeypatch.setattr(s, "vb_instance_id", INSTANCE)
    monkeypatch.setattr(s, "vb_archive_dir", str(store.root))
    monkeypatch.setattr(s, "vb_archive_key_dir", str(keys.root))
    owner_exec("UPDATE baseline_archive SET last_attempt_at = now() - interval '7 hours' WHERE baseline_id = :b", b=b)
    assert write_archives.main([]) == 0
    assert row(db, b).written_at is not None


def test_a_file_stored_but_not_recorded_is_adopted(client, ed, db, arch, monkeypatch):
    """Criterion 17 (R9): the store kept the file but the row was never marked; the next run verifies and adopts it."""
    store, keys = arch
    monkeypatch.setattr(get_settings(), "vb_archive_dir", None)
    scope(client, ed)
    b = bid(freeze(client, ed))
    inst = instance.require(db)
    name = archive.object_name(INSTANCE, ed["p"], b, "SCOPE", 1)
    store.put_once(name, archive.seal(archive.scope_plaintext(db, b), INSTANCE, keys))
    assert archive.write_pending(db, store, keys, inst) == {"written": 1, "failed": 0}
    assert row(db, b).object_name == name


def test_two_writers_create_one_key(tmp_path):
    """Criterion 18 (R16): create-if-absent, never replace — racing first writers end up on the same versioned key."""
    keys = [ProjectKeys(tmp_path / "keys", INSTANCE) for _ in range(8)]
    refs, barrier = [], threading.Barrier(8)

    def go(k):
        barrier.wait()
        refs.append(k.wrap(7, b"x" * 32)[0])
    ts = [threading.Thread(target=go, args=(k,)) for k in keys]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert set(refs) == {f"vb-{INSTANCE}-proj-7@1"}
    assert len(list((tmp_path / "keys").iterdir())) == 1


def test_an_approval_writes_the_signoff_file_and_a_tombstone_stops_the_writer(client, ed, db, arch):
    """Q-79: the sign-off has its own file; R4: once a project is tombstoned no file is written for it."""
    store, keys = arch
    scope(client, ed)
    b = bid(freeze(client, ed))
    approve(client, ed, b)
    r = row(db, b, "SIGNOFF")
    assert r.object_name == f"{INSTANCE}/{ed['p']}/{b}.signoff.json.enc"
    _, plain = archive.open_file(store.get(r.object_name), keys)
    assert plain["signoff"]["client_approver_name"] and plain["content_digest"]
    store.put_once(tombstone_name(INSTANCE, ed["p"]), b"{}")                # before the next freeze
    b2 = bid(freeze(client, ed))                                             # its write_soon meets the tombstone
    r2 = row(db, b2)
    assert r2.written_at is None and r2.last_error == "Tombstoned: " + archive.ERRORS["Tombstoned"]
    assert not store.exists(archive.object_name(INSTANCE, ed["p"], b2, "SCOPE", 1))


def test_a_torn_write_never_occupies_the_name(tmp_path, monkeypatch):
    """sara M1: a crash between writing and placing the file leaves the final name free, so the retry succeeds; a
    crash while creating a key leaves no empty key file behind."""
    import os
    store = ArchiveStore(tmp_path / "files")
    real_link = os.link

    def crash(*a, **k):
        raise OSError("power cut")
    monkeypatch.setattr(os, "link", crash)
    with pytest.raises(OSError):
        store.put_once("i/1/1.json.enc", b"complete bytes")
    assert not store.exists("i/1/1.json.enc") and store.names("i") == []
    keys = ProjectKeys(tmp_path / "keys", INSTANCE)
    with pytest.raises(OSError):
        keys.wrap(9, b"x" * 32)
    assert not keys.exists(9)
    monkeypatch.setattr(os, "link", real_link)
    store.put_once("i/1/1.json.enc", b"complete bytes")
    assert store.get("i/1/1.json.enc") == b"complete bytes"
    assert keys.wrap(9, b"x" * 32)[0] == f"vb-{INSTANCE}-proj-9@1"


def test_a_different_file_under_the_name_is_refused_not_adopted(client, ed, db, arch, monkeypatch):
    """R9 / sara L7: adoption needs the stored file to verify and hold this baseline's content."""
    store, keys = arch
    monkeypatch.setattr(get_settings(), "vb_archive_dir", None)
    scope(client, ed)
    b = bid(freeze(client, ed))
    store.put_once(archive.object_name(INSTANCE, ed["p"], b, "SCOPE", 1), b'{"not": "a file"}')
    archive.write_pending(db, store, keys, instance.require(db))
    r = row(db, b)
    assert r.written_at is None and r.last_error == "NameTaken: " + archive.ERRORS["NameTaken"]


def test_an_unexpected_error_stores_only_its_class(client, ed, db, arch, monkeypatch):
    """R19 / sara L7: never an exception's own text, which could echo row content."""
    store, keys = arch
    monkeypatch.setattr(get_settings(), "vb_archive_dir", None)
    scope(client, ed)
    b = bid(freeze(client, ed))

    def boom(*a, **k):
        raise ValueError("secret row text Take order")
    monkeypatch.setattr(archive, "seal", boom)
    archive.write_pending(db, store, keys, instance.require(db))
    assert row(db, b).last_error == "ValueError: unexpected"


def test_a_tombstone_under_an_earlier_instance_id_still_stops_the_writer(client, ed, db, arch, monkeypatch):
    """S6 / sara L7: a re-stamped copy keeps finding the tombstones written under its earlier ids."""
    from scripts import stamp_instance
    store, keys = arch
    monkeypatch.setattr(get_settings(), "vb_archive_dir", None)
    store.put_once(tombstone_name(INSTANCE, ed["p"]), b"{}")
    assert stamp_instance.main(["--restamp", "test-archive-two"]) == 0
    monkeypatch.setattr(get_settings(), "vb_instance_id", "test-archive-two")
    scope(client, ed)
    b = bid(freeze(client, ed))
    archive.write_pending(db, store, ProjectKeys(keys.root, "test-archive-two"), instance.require(db))
    assert row(db, b).last_error == "Tombstoned: " + archive.ERRORS["Tombstoned"]


def test_the_archive_folders_must_be_apart_and_outside_the_repo(tmp_path, monkeypatch):
    """sara L2."""
    from pathlib import Path
    from services.archive_store import ArchiveConfigError, open_local
    s = get_settings()
    repo = Path(__file__).resolve().parents[2]
    for files, keys in ((tmp_path / "a", tmp_path / "a"), (tmp_path / "a", tmp_path / "a" / "keys"),
                        (repo / "tmp-archive", tmp_path / "keys")):
        monkeypatch.setattr(s, "vb_archive_dir", str(files))
        monkeypatch.setattr(s, "vb_archive_key_dir", str(keys))
        with pytest.raises(ArchiveConfigError):
            open_local(INSTANCE)
