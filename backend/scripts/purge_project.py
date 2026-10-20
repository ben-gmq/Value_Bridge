"""Remove a project from VB under an approved request (slice16_schema §7, §12.6; spec §10 criteria 6–12, 23; Q15, AR-1).

    ./venv/bin/python -m scripts.purge_project --request <id> --executor <email>            # ARCHIVE or DELETE
    ./venv/bin/python -m scripts.purge_project --request <id> --executor <email> --dry-run  # counts only
    ./venv/bin/python -m scripts.purge_project --request <id> --executor <email> --delete-archive
    ./venv/bin/python -m scripts.purge_project --request <id> --executor <email> --finish   # after exit 3

Runs as the owner role (MIGRATION_DATABASE_URL) — the only role the database lends a purge to. For ARCHIVE or DELETE
it first prints what it will delete, table by table, then asks for `<client_code>/<project_code>` to be typed;
nothing is deleted on a mismatch. A DELETE then destroys the project's keys after the commit; an ARCHIVE keeps them.
Refuses unless this database's instance stamp matches VB_INSTANCE_ID and both archive folders are set (A-16-7).

Exit codes: 0 done (or dry run) · 2 refused, nothing deleted · 3 the project IS removed but a step after the commit
stopped — run --finish · 4 done, but keys named under another instance are left (run there)."""
import argparse
import sys

from sqlalchemy import create_engine

from config import get_settings
from services import purge_run
from services.archive_store import open_local


def _ask(confirm):
    return confirm if confirm is not None else input("Type <client_code>/<project_code> to confirm: ").strip()


def main(argv=None, confirm=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--request", type=int, required=True, help="project_purge_id")
    ap.add_argument("--executor", required=True, help="the platform admin running it (not the requester)")
    mode = ap.add_mutually_exclusive_group()               # sara H2: a dry run can never be a destroying run
    mode.add_argument("--dry-run", action="store_true", help="count only; delete nothing")
    mode.add_argument("--delete-archive", action="store_true",
                      help="a DELETE_ARCHIVE: destroy the held keys, then the files")
    mode.add_argument("--finish", action="store_true", help="complete the steps after the commit of an executed request")
    args = ap.parse_args(argv)
    eng = create_engine(get_settings().migration_database_url, hide_parameters=True)    # sara L2: no reason text
    try:
        with eng.connect() as c:
            inst = purge_run.require_instance(c)
            store, keys = open_local(inst.instance_id)
            if args.finish:
                out = purge_run.finish(c, args.request, args.executor, store, keys, inst.instance_id)
                print(f"request {args.request} finished: {out.get('keys') or out.get('files_deleted')}")
                return 4 if (out.get("keys") or {}).get("outstanding") else 0
            if args.delete_archive:
                out = purge_run.run_delete_archive(c, args.request, _ask(confirm), args.executor, store, keys,
                                                   inst.instance_id)
                print(f"archive of project {out['project_id']} deleted: keys {out['keys']}, "
                      f"{out['files_deleted']} files")
                return 0
            preview = purge_run.execute(c, args.request, None, args.executor, keys, dry_run=True)   # sara M2
            for t, n in sorted(preview["counts"].items()):
                print(f"  {t}: {n}")
            print(f"  keys: {', '.join(sorted(preview['keys']))}")
            if args.dry_run:
                return 0
            done = purge_run.run(c, args.request, _ask(confirm), args.executor, store, keys, inst.instance_id)
    except purge_run.PurgeIncomplete as exc:
        print(f"INCOMPLETE — the project is removed: {exc}", file=sys.stderr)
        return 3
    except purge_run.PurgeRefused as exc:
        print(f"refused, nothing deleted: {exc}", file=sys.stderr)
        return 2
    finally:
        eng.dispose()
    print(f"purged project {done['project_id']} ({done['purge_kind']}); "
          f"{sum(done['counts'].values())} rows; keys {done['keys']}")
    return 4 if done["keys"].get("outstanding") else 0


if __name__ == "__main__":
    sys.exit(main())
