from sqlalchemy import select
from sqlalchemy.orm import Session

from models import ProjectSequence

SERIES = {
    "DE": "DE", "BR": "BR", "FR": "FR", "ISSUE": "ISS", "SOL": "SOL",
    "BEN": "BEN", "RSK": "RSK", "CR": "CR", "DEC": "DEC", "EXT": "EXT",
}


class MissingSequence(RuntimeError):
    pass


def seed_all(db: Session, project_id: int) -> None:
    for code, prefix in SERIES.items():
        db.add(ProjectSequence(project_id=project_id, sequence_code=code, prefix=prefix,
                               pad_width=4, last_value=0))


def next_number(db: Session, project_id: int, sequence_code: str) -> str:
    row = db.scalars(
        select(ProjectSequence)
        .where(ProjectSequence.project_id == project_id,
               ProjectSequence.sequence_code == sequence_code)
        .with_for_update()
    ).one_or_none()
    if row is None:
        raise MissingSequence(f"project {project_id} has no {sequence_code} series")
    row.last_value += 1
    db.flush()
    return f"{row.prefix}-{row.last_value:0{row.pad_width}d}"
