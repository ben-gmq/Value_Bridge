"""Create one of the first two platform administrators from the command line (AR-16) — as the owner, by Fortience IS
(AR-22), in any environment where first-run setup is switched off (sara H1, Azure). Run from backend/:
    python -m seeds.create_admin --email a@ftc-domain --name "Ada Admin" --operator "<your name>" \\
        [--actor-email <the live admin who asked — required once one exists>]
It connects with MIGRATION_DATABASE_URL. The database records it as a BOOTSTRAP grant naming the operator and the
asking admin, and refuses once two people have ever been granted admin rights: every further admin comes through a
request a second admin approves, or an IS grant (seeds.owner_grant). The password is read from a prompt, never from
argv or the environment, and never echoed."""
import argparse
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import HTTPException  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from owner_config import owner_url  # noqa: E402
from services.user_admin import (PASSWORD_LENGTH, check_ftc_address, check_password, clean_name,  # noqa: E402
                                 create_platform_admin)

GRANTED = ("SELECT GREATEST((SELECT count(DISTINCT target_user_id) FROM platform_admin_grant "
           "WHERE approved_at IS NOT NULL), (SELECT count(*) FROM app_user WHERE is_active AND is_platform_admin))")


def _say(check, *args) -> None:
    """A rule the app refuses with is one plain line here, not a trace."""
    try:
        check(*args)
    except HTTPException as e:
        raise SystemExit(e.detail) from None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--email", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--operator", required=True)
    ap.add_argument("--actor-email")
    args = ap.parse_args()
    _say(check_ftc_address, args.email)
    _say(clean_name, args.name)
    eng = create_engine(owner_url(), hide_parameters=True)      # a refusal never prints the password hash
    try:
        with eng.connect() as c:
            if c.scalar(text(GRANTED)) >= 2:                           # the database refuses too; say it first
                raise SystemExit("Two admins have already been granted: ask a platform admin to request admin rights, "
                                 "or record an IS grant with seeds.owner_grant.")
        pw = getpass.getpass(f"Password ({PASSWORD_LENGTH}): ")
        _say(check_password, pw)
        if pw != getpass.getpass("Repeat: "):
            raise SystemExit("The two passwords are not the same.")
        with Session(eng) as db, db.begin():
            actor = None
            if args.actor_email:
                actor = db.scalar(text("SELECT app_user_id FROM app_user WHERE lower(email) = lower(:e)"),
                                  {"e": args.actor_email})
                if actor is None:
                    raise SystemExit("No user with the --actor-email address.")
            db.execute(text("SELECT set_config('vb.operator', :o, true), set_config('vb.grant_actor_id', :a, true)"),
                       {"o": args.operator, "a": str(actor) if actor else ""})
            uid = create_platform_admin(db, args.email, args.name, pw, "ADMIN_CREATED_BY_CLI", actor).app_user_id
    finally:
        eng.dispose()
    print(f"Created platform administrator {args.email} (id {uid}), recorded as run by {args.operator}.")


if __name__ == "__main__":
    main()
