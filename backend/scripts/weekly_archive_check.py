"""The weekly archive check (slice16_spec §1a; §19 U1, U5; criteria 20, 26) — run once a week by cron or by hand.

    ./venv/bin/python -m scripts.weekly_archive_check

Runs as the app role. Prints the report (ids, codes and fixed messages only) and records it as one audit line, even
when nothing is due. Exit 1 when anything needs a platform admin; 0 when all is well."""
import sys

from database import SessionLocal
from services import archive_check, instance
from services.archive_store import open_local


def main(argv=None) -> int:
    with SessionLocal() as db:
        inst = instance.require(db)
        store, keys = open_local(inst.instance_id)
        r = archive_check.run(db, store, keys)
    print(f"weekly archive check at {r['ran_at']} (previous run: {r['since'] or 'never'})")
    print(f"  due for archiving: {len(r['due'])}" + "".join(
        f"\n    {d['client_code']}/{d['project_code']} (project {d['project_id']}) due {d['due_on']}"
        + (" — request open" if d["request_open"] else "") for d in r["due"]))
    print(f"  reopened since last run: {r['reopened'] or 'none'}")
    print(f"  baseline files owed: {r['backlog_owed']} ({r['backlog_failing']} failing); "
          f"failed this check: {r['baseline_files_failed'] or 'none'}")
    print(f"  held project files: {r['held_project_files']}; failed: {r['project_files_failed'] or 'none'}")
    print(f"  unfinished purges: {r['unfinished']}")
    return 1 if r["needs_attention"] else 0


if __name__ == "__main__":
    sys.exit(main())
