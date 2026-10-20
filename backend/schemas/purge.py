"""Slice 16 request / response shapes (spec §9). Derived values never come in (law 6): no state, no dates, no actor."""
from datetime import date, datetime

from pydantic import BaseModel, Field

Confirm = Field(min_length=1, max_length=80)
Reason = Field(min_length=1, max_length=2000)


class PurgeRequestIn(BaseModel):
    """ARCHIVE (only when due) or DELETE (a contract). `confirm_text` is `<client_code>/<project_code>`."""
    purge_kind: str = Field(min_length=1, max_length=15)
    reason: str = Reason
    confirm_text: str = Confirm


class DeleteArchiveIn(BaseModel):
    reason: str = Reason
    confirm_text: str = Confirm


class ApproveIn(BaseModel):
    row_version: int
    confirm_text: str = Confirm


class CancelIn(BaseModel):
    row_version: int


class PurgeOut(BaseModel):
    project_purge_id: int
    project_id: int
    purge_kind: str
    client_code: str | None
    project_code: str
    reason: str
    state: str                              # requested, approved, cancelled, executed (derived, Q-67)
    archive_purge_id: int | None
    requested_at: datetime
    requested_by_user_id: int
    approved_at: datetime | None
    approved_by_user_id: int | None
    runnable_from: datetime | None
    cancelled_at: datetime | None
    executed_at: datetime | None
    backups_age_out_on: date | None
    archive_object_name: str | None
    files_deleted_at: datetime | None
    row_version: int


class DueProject(BaseModel):
    project_id: int
    client_code: str
    project_code: str
    closed_on: date
    due_on: date
    request_open: bool


class ArchiveAdminOut(BaseModel):
    """/admin: what is due, whether four eyes is possible, and the archive backlog (spec §9, AR-5, U5)."""
    due: list[DueProject]
    live_platform_admins: int
    four_eyes_possible: bool
    archive_owed: int
    archive_failing: int
    archive_oldest_owed: datetime | None
    weekly_check_last_run: datetime | None
    weekly_check_stale: bool                # never ran, or over 8 days ago (U5)
    weekly_check_needs_attention: bool


class BaselineArchiveOut(BaseModel):
    """A baseline's archive files — state and name, never the file (spec §9)."""
    archive_part: str
    file_seq: int
    state: str                              # owed, failing, written, check failed (derived)
    object_name: str | None
    byte_size: int | None
    written_at: datetime | None
    attempt_count: int
    last_error: str | None
