from pydantic import BaseModel, Field


class PurgeRequestIn(BaseModel):
    kind: str = Field(max_length=15)
    reason: str = Field(max_length=2000)
    confirm_text: str = Field(max_length=70)


class ArchiveDeletionIn(BaseModel):
    reason: str = Field(max_length=2000)
    confirm_text: str = Field(max_length=70)


class PurgeApproveIn(BaseModel):
    confirm_text: str = Field(max_length=70)
    row_version: int


class PurgeCancelIn(BaseModel):
    row_version: int
