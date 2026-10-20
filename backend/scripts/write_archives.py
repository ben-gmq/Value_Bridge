"""Write every owed baseline archive file — the backlog, and baselines frozen before slice 16 (spec §7, Q-77).

    ./venv/bin/python -m scripts.write_archives [--limit N]

Runs as the app role (it writes only the file columns it holds a grant on). Refuses unless this database's instance
stamp matches VB_INSTANCE_ID and both archive folders are set (A-16-7). Rows tried in the last 6 hours wait (R10)."""
import argparse
import sys

from database import SessionLocal
from services import archive, instance
from services.archive_store import open_local


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--limit", type=int, default=500)
    args = ap.parse_args(argv)
    with SessionLocal() as db:
        inst = instance.require(db)
        store, keys = open_local(inst.instance_id)
        out = archive.write_pending(db, store, keys, inst, limit=args.limit)
        left = archive.backlog(db)
    print(f"written {out['written']}, failed {out['failed']}; still owed {left['owed']} ({left['failing']} failing)")
    return 1 if out["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
