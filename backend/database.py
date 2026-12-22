from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from config import get_settings

# hide_parameters: SQLAlchemy leaves the statement's values out of a logged error — they are client text, and a log
# outlives a project removed by contract. PostgreSQL's own message can still quote one (a value it cannot read), so a
# log is not free of client text.
engine = create_engine(get_settings().database_url, pool_pre_ping=True, hide_parameters=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
