"""This database's identity (slice16_schema §3.4, §12.7; spec §17 R8, §18 S3, S6).

The archive writer and the purge script call `require` before naming any file or key: the stamped `vb_instance` row
must exist and equal the `VB_INSTANCE_ID` setting, so a copy restored elsewhere never writes under another
environment's names. ASSUMPTION A-16-7 (2026-10-20, build): the check guards those two tools, not app start-up — a
missing setting must not take the whole app down in a worktree; the names it protects are used by nothing else."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from config import get_settings
from models import VbInstance


class InstanceMismatch(RuntimeError):
    """The database's stamp and the configured instance disagree, or one of them is missing."""


def current(db: Session) -> VbInstance | None:
    return db.scalars(select(VbInstance)).one_or_none()


def require(db: Session) -> VbInstance:
    row = current(db)
    want = get_settings().vb_instance_id
    if row is None:
        raise InstanceMismatch("this database has no instance stamp: run scripts.stamp_instance as the owner")
    if not want:
        raise InstanceMismatch("VB_INSTANCE_ID is not set")
    if row.instance_id != want:
        raise InstanceMismatch(f"this database is stamped {row.instance_id!r}, the setting says {want!r}: "
                               "re-stamp only a deliberately restored copy")
    return row


def all_ids(row: VbInstance) -> list[str]:
    """The current id first, then every id this data was stamped under before (S6): tombstones live under each."""
    return [row.instance_id, *row.prior_instance_ids]
