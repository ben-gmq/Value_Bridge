"""Stamp this database's archive identity (slice16 schema §3.4, §12.7; spec §18 S6). Run from backend/, as the owner:
    ./venv/bin/python -m scripts.stamp_instance <instance-id> --operator "<your name>"             # first stamp
    ./venv/bin/python -m scripts.stamp_instance <instance-id> --operator "<your name>" --restamp   # a restored copy's own
It connects with MIGRATION_DATABASE_URL (vb_owner); the app role can only read vb_instance. A first stamp refuses a
stamped database; a re-stamp keeps the old id in prior_instance_ids so its tombstones still stop the writer. Each
stamp is an audit event naming the operator (B9). Set VB_INSTANCE_ID to the same id, or the server refuses to start."""
import argparse
import getpass
import json
import socket
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import create_engine, text  # noqa: E402

from owner_config import owner_url  # noqa: E402


def _record(c, kind: str, old: str | None, new: str, operator: str) -> None:
    c.execute(text("INSERT INTO audit_event (event_type, target_table, detail) "
                   "VALUES (:k, 'vb_instance', CAST(:d AS jsonb))"),
              {"k": kind, "d": json.dumps({"from": old, "to": new, "operator": operator,
                                          "os_user": getpass.getuser(), "host": socket.gethostname()})})


def stamp(url: str, instance_id: str, restamp: bool, operator: str) -> str:
    eng = create_engine(url)
    try:
        with eng.begin() as c:
            c.execute(text("SELECT set_config('vb.operator', :o, true)"), {"o": operator})
            old = c.scalar(text("SELECT instance_id FROM vb_instance FOR UPDATE"))
            if old is None:
                c.execute(text("INSERT INTO vb_instance (instance_id) VALUES (:i)"), {"i": instance_id})
                _record(c, "INSTANCE_STAMPED", None, instance_id, operator)
                return f"Stamped {instance_id!r}."
            if not restamp:
                raise SystemExit(f"Already stamped {old!r}; pass --restamp to give a restored copy its own id.")
            c.execute(text("UPDATE vb_instance SET instance_id = :i, "
                           "prior_instance_ids = prior_instance_ids || instance_id::text"), {"i": instance_id})
            _record(c, "INSTANCE_RESTAMPED", old, instance_id, operator)
            return f"Re-stamped {old!r} -> {instance_id!r}; {old!r} kept as a prior id."
    finally:
        eng.dispose()


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("instance_id")
    p.add_argument("--restamp", action="store_true")
    p.add_argument("--operator", required=True, help="who is stamping (recorded)")
    a = p.parse_args()
    if not a.operator.strip():
        raise SystemExit("--operator names the person running this.")
    print(stamp(owner_url(), a.instance_id, a.restamp, a.operator.strip()))


if __name__ == "__main__":
    main()
