"""Made-up data only; called by scripts/demo_for_server.sh on its COPY of the demo database, never on a live one.
The demo's one admin account becomes the server's first admin, and every other demo account is switched off.

The account is renamed, not replaced: the database lets the command line make only two admins ever (AR-16), and nobody may ask
for admin rights for an account they created (AR-24). An extra admin here would use up the second place, and then no second
admin could ever be made and no project ever removed. tests/test_demo_admin.py pins it."""
import argparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from database import SessionLocal
from models import AppUser
from services import audit
from services.user_admin import check_ftc_address, clean_name, deactivate_user


def hand_over(db: Session, email: str, name: str, operator: str) -> list[str]:
    """Returns the addresses switched off. The password is set next, with scripts.reset_admin_password."""
    check_ftc_address(email)
    admin = db.scalars(select(AppUser).where(AppUser.is_active, AppUser.is_platform_admin)).one()
    audit.record(db, "DEMO_ADMIN_HANDED_OVER", target_table="app_user", target_id=admin.app_user_id,
                 detail={"from": admin.email, "to": email.strip(), "operator": operator})
    admin.email, admin.display_name = email.strip(), clean_name(name)
    db.commit()
    others = db.scalars(select(AppUser.app_user_id).where(AppUser.is_active, AppUser.app_user_id != admin.app_user_id))
    return [deactivate_user(db, admin, user_id).email for user_id in others.all()]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ("email", "name", "operator"):
        ap.add_argument(f"--{name}", required=True)
    a = ap.parse_args()
    with SessionLocal() as db:
        for email in hand_over(db, a.email, a.name, a.operator):
            print(f"switched off: {email}")


if __name__ == "__main__":
    main()
