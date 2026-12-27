import re

from sqlalchemy import text


def assert_throwaway_db(db, markers: tuple[str, ...]) -> str:
    name = db.scalar(text("select current_database()"))
    words = set(re.split(r"[^a-z0-9]+", name.lower()))
    if not words & set(markers):
        raise SystemExit(f"Refusing: connected database '{name}' is not a {'/'.join(markers)} database")
    return name
