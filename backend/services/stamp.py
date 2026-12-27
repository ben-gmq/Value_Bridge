from datetime import datetime

from sqlalchemy.orm import Session

from models import AppUser


def of(db: Session, row) -> dict[str, datetime | str | None]:
    who = db.get(AppUser, row.updated_by or row.created_by)
    return {"updated_at": row.updated_at, "updated_by_name": who.display_name if who else None}
