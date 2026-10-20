"""Check baseline archive files (spec §7, §17 R14, criterion 155).

    ./venv/bin/python -m scripts.verify_archive --all          # every written file: present, same size and sha256
    ./venv/bin/python -m scripts.verify_archive --file NAME    # decrypt one file and recompute every hash

`--all` does not decrypt; it is the weekly check's file pass (the weekly check also records a failure on the row).
`--file` needs the project key; it prints the first mismatch, never the file's content."""
import argparse
import hashlib
import sys

from sqlalchemy import select

from database import SessionLocal
from models import BaselineArchive
from services import archive, instance
from services.archive_store import open_local


def check_all(db, store) -> list[tuple[str, str]]:
    """(object name, problem) for every written file that is missing, short or changed."""
    bad = []
    for row in db.scalars(select(BaselineArchive).where(BaselineArchive.written_at.is_not(None))
                          .order_by(BaselineArchive.baseline_id, BaselineArchive.archive_part, BaselineArchive.file_seq)):
        if not store.exists(row.object_name):
            bad.append((row.object_name, "missing"))
            continue
        blob = store.get(row.object_name)
        if len(blob) != row.byte_size:
            bad.append((row.object_name, "size"))
        elif hashlib.sha256(blob).hexdigest() != row.file_sha256.strip():
            bad.append((row.object_name, "sha256"))
    return bad


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--all", action="store_true")
    g.add_argument("--file", metavar="NAME")
    args = ap.parse_args(argv)
    with SessionLocal() as db:
        inst = instance.require(db)
        store, keys = open_local(inst.instance_id)
        if args.file:
            res = archive.verify_file(store.get(args.file), keys, args.file)
            print("ok" if res["ok"] else f"MISMATCH: {res['first_mismatch']}")
            return 0 if res["ok"] else 1
        bad = check_all(db, store)
    for name, problem in bad:
        print(f"{problem}: {name}")
    print(f"{len(bad)} problem(s)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
