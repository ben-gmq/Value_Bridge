"""Stamp this database's instance id — the prefix of every archive file and key name (slice16_schema §3.4, §12.7).

Run as the owner role (MIGRATION_DATABASE_URL), from backend/:
    ./venv/bin/python -m scripts.stamp_instance                 # first stamp, from VB_INSTANCE_ID
    ./venv/bin/python -m scripts.stamp_instance --restamp NEW   # a deliberately restored copy only (S6)

A first stamp refuses if the database is already stamped. A re-stamp keeps every earlier id in prior_instance_ids, so
the archive writer and the restore runbook still find the tombstones written under them; it never reuses an id."""
import argparse
import sys

from sqlalchemy import create_engine, text

from config import get_settings


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--restamp", metavar="NEW_ID", help="re-stamp a restored copy under a new id")
    args = ap.parse_args(argv)
    s = get_settings()
    eng = create_engine(s.migration_database_url)
    try:
        with eng.begin() as c:
            row = c.execute(text("SELECT instance_id, prior_instance_ids FROM vb_instance FOR UPDATE")).one_or_none()
            if args.restamp:
                if row is None:
                    print("not stamped yet: run without --restamp first", file=sys.stderr)
                    return 2
                if args.restamp == row.instance_id or args.restamp in row.prior_instance_ids:
                    print(f"{args.restamp!r} was already used by this data: choose a new id", file=sys.stderr)
                    return 2
                c.execute(text("UPDATE vb_instance SET instance_id = :n, "
                               "prior_instance_ids = prior_instance_ids || instance_id::text"), {"n": args.restamp})
                print(f"re-stamped {row.instance_id} -> {args.restamp}; set VB_INSTANCE_ID={args.restamp}")
                return 0
            if row is not None:
                print(f"already stamped {row.instance_id!r}", file=sys.stderr)
                return 2
            if not s.vb_instance_id:
                print("VB_INSTANCE_ID is not set", file=sys.stderr)
                return 2
            c.execute(text("INSERT INTO vb_instance (instance_id) VALUES (:i)"), {"i": s.vb_instance_id})
            print(f"stamped {s.vb_instance_id}")
            return 0
    finally:
        eng.dispose()


if __name__ == "__main__":
    sys.exit(main())
