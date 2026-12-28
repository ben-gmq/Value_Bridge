"""Reset a platform administrator's password — the server owner's job, never the app's (G1; Ben 2026-11-27, decision
1a: one admin who could reset another could sign in as them and approve their own admin request). Run from backend/:
    python -m scripts.reset_admin_password --email admin@ftc-domain --operator "<your name>"
It connects with MIGRATION_DATABASE_URL (the owner). The new password is read from a prompt, never from argv or the
environment, and never echoed; the admin is expected to be at the keyboard, or to change it straight after. It is
recorded as PASSWORD_RESET_BY_CLI naming the operator, and every session the admin had open ends on its next request.
Only an active admin: everyone else is reset in the app (Administration → Users → Reset password)."""
import argparse
import getpass
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import HTTPException  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

from auth.security import hash_password  # noqa: E402
from owner_config import owner_url  # noqa: E402
from services.passwords import RESET_BY_CLI  # noqa: E402
from services.user_admin import PASSWORD_LENGTH, check_password  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--email", required=True)
    ap.add_argument("--operator", required=True)
    args = ap.parse_args()
    if not args.operator.strip():
        raise SystemExit("--operator names the person running this.")
    eng = create_engine(owner_url(), hide_parameters=True)      # a refusal never prints the password hash
    try:
        with eng.connect() as c:
            row = c.execute(text("SELECT app_user_id, is_active, is_platform_admin FROM app_user "
                                 "WHERE lower(email) = lower(:e)"), {"e": args.email.strip()}).one_or_none()
        if row is None:
            raise SystemExit("No user with that address.")
        if not row.is_active or not row.is_platform_admin:
            raise SystemExit("Only an active administrator is reset here; reset anyone else in the app "
                             "(Administration → Users → Reset password).")
        pw = getpass.getpass(f"New password ({PASSWORD_LENGTH}): ")
        try:
            check_password(pw)
        except HTTPException as e:
            raise SystemExit(e.detail) from None
        if pw != getpass.getpass("Repeat: "):
            raise SystemExit("The two passwords are not the same.")
        with eng.begin() as c:
            # Re-checked in the write itself: the admin may have been demoted or deactivated while the prompt waited.
            done = c.execute(text("UPDATE app_user SET password_hash = :h, row_version = row_version + 1 "
                                  "WHERE app_user_id = :u AND is_active AND is_platform_admin"),
                             {"h": hash_password(pw), "u": row.app_user_id}).rowcount
            if done != 1:
                raise SystemExit("That account is no longer an active administrator; nothing was changed.")
            # No actor: the owner ran it, not the admin (the operator is named in detail); keyed by target_id.
            c.execute(text("INSERT INTO audit_event (event_type, app_user_id, target_table, target_id, detail) "
                           "VALUES (:t, NULL, 'app_user', :u, CAST(:d AS jsonb))"),
                      {"t": RESET_BY_CLI, "u": row.app_user_id, "d": json.dumps({"operator": args.operator.strip()})})
    finally:
        eng.dispose()
    print(f"Reset the password of administrator {args.email} (id {row.app_user_id}), recorded as run by "
          f"{args.operator.strip()}.")


if __name__ == "__main__":
    main()
