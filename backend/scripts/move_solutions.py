"""One-off for a database that already holds solutions (history UF-3): their systems move onto the requirements and
function requirements, then every solution retires and the component goes off (services/solution_move). A new, empty
database does not need it. There is no undo: back the database up and stop the server first. Idempotent.
Run from backend/, as the app login, after alembic upgrade head and seeds.seed_code_master; --check first, it writes nothing:
    python -m scripts.move_solutions --actor-email <active platform admin> --operator <your name> [--check]"""
import argparse

from sqlalchemy import text

from database import SessionLocal
from services import solution_move


def show(row: dict) -> None:
    head = f"project {row['project_id']}:"
    if row["skipped"]:
        print(f"{head} skipped, a request to remove it is open", flush=True)
    elif row["refused"]:
        print(f"{head} REFUSED, nothing changed: {row['refused']}", flush=True)
    elif not row["counts"] and not row["switched_off"]:
        print(f"{head} nothing to move", flush=True)
    else:
        print(f"{head} {', '.join(f'{k} {n}' for k, n in row['counts'].items()) or 'no rows'}"
              f"{'; Solutions switched off' if row['switched_off'] else ''}")
        for kind, names in row["listed"].items():
            print(f"  {solution_move.LISTED[kind]}:")
            for name in names:
                print(f"    {name}")
        print(end="", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--actor-email", required=True)
    ap.add_argument("--operator", required=True)
    ap.add_argument("--check", action="store_true", help="show what would happen and write nothing")
    args = ap.parse_args()
    with SessionLocal() as db:
        print(f"database {db.scalar(text('SELECT current_database()'))}{': check only, nothing is written' if args.check else ''}")
        refused = False
        for row in solution_move.apply(db, args.actor_email, args.operator, args.check):
            show(row)
            refused |= row["refused"] is not None
    if refused:
        raise SystemExit(1)            # a project left as it was must not pass silently in a scripted run


if __name__ == "__main__":
    main()
