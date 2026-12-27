from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Email = Field(max_length=254)


class Orm(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class LoginIn(BaseModel):
    email: str = Email
    password: str = Field(max_length=200)
    remember_me: bool = False


class SetupIn(BaseModel):
    email: str = Email
    display_name: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=10, max_length=200)


class UserOut(Orm):
    app_user_id: int
    email: str
    display_name: str
    is_active: bool
    is_platform_admin: bool
    user_kind: str
    last_login_at: datetime | None
    row_version: int


UserKind = Literal["USER", "VIEWER"]


class UserIn(BaseModel):
    email: str = Email
    display_name: str = Field(min_length=1, max_length=200)
    initial_password: str = Field(min_length=10, max_length=200)
    user_kind: UserKind


class UserKindIn(BaseModel):
    user_kind: UserKind
    row_version: int
    confirm_hash: str | None = None


class PlatformAdminIn(BaseModel):
    is_platform_admin: bool
    rationale: str = Field(min_length=1, max_length=500)
    row_version: int
    user_kind: UserKind | None = None
    confirm_hash: str | None = None


class AccessChangeIn(BaseModel):
    user_kind: UserKind
    is_platform_admin: bool


class ComesBackOut(BaseModel):
    project_id: int | None
    project_code: str
    project_name: str
    access_level: str
    via: str = "MEMBER"
    level_before: str | None
    level_after: str


class AccessChangePreviewOut(BaseModel):
    comes_back: list[ComesBackOut]
    confirm_hash: str


class MeOut(BaseModel):
    user: UserOut
    scope: str
    user_kind: str
    must_change_password: bool = False


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut
    must_change_password: bool = False


class PasswordChangeIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=10, max_length=200)


class PasswordChangeOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class PasswordResetOut(BaseModel):
    temporary_password: str           # shown to the admin once; never stored, logged or returned again


class ClientIn(BaseModel):
    client_code: str = Field(min_length=1, max_length=30)
    client_name: str = Field(min_length=1, max_length=200)
    industry: str | None = Field(default=None, max_length=100)


class ClientOut(Orm):
    client_id: int
    client_code: str
    client_name: str
    industry: str | None


class ProgramIn(BaseModel):
    client_id: int
    program_code: str = Field(min_length=1, max_length=30)
    program_name: str = Field(min_length=1, max_length=200)
    description: str | None = None


class ProgramUpdateIn(BaseModel):
    """Slice 1f §3.7: only the fields sent change; description may be sent as null to clear it."""
    row_version: int
    program_code: str | None = Field(None, min_length=1, max_length=30)
    program_name: str | None = Field(None, min_length=1, max_length=200)
    client_id: int | None = None
    description: str | None = None


class ProgramOut(Orm):
    program_id: int
    client_id: int
    program_code: str
    program_name: str
    description: str | None
    row_version: int
    my_access_level: str | None = None


class ProgramMemberOut(BaseModel):
    program_member_id: int
    user_id: int
    display_name: str
    user_kind: str
    user_is_active: bool
    access_level: str
    effective_level: str | None
    member_note: str | None
    row_version: int


DfdElement = Literal["STARTED", "DATA_IN", "DATA_OUT", "EXTERNAL", "ORDER"]


class ProjectIn(BaseModel):
    client_id: int
    project_code: str = Field(min_length=1, max_length=30)
    project_name: str = Field(min_length=1, max_length=200)
    program_id: int | None = None
    start_date: date | None = None
    end_date: date | None = None
    component_codes: list[str] = Field(max_length=20)
    is_restricted: bool
    template_code: str | None = Field(default=None, max_length=40)
    data_model_depth: Literal["KEYS_ONLY", "FULL"] = "FULL"
    dfd_rule: dict[Literal["TO_BE", "AS_IS"], list[DfdElement]] | None = None


class ProjectPatch(BaseModel):
    row_version: int
    project_name: str | None = Field(default=None, min_length=1, max_length=200)
    start_date: date | None = None
    end_date: date | None = None

    @field_validator("project_name")
    @classmethod
    def _not_null(cls, v):
        if v is None:
            raise ValueError("project_name cannot be empty")
        return v


class ProjectOut(Orm):
    project_id: int
    client_id: int
    program_id: int | None
    project_code: str
    project_name: str
    start_date: date | None
    end_date: date | None
    data_model_depth: str
    is_restricted: bool
    working_days_per_year: int = 240
    hours_per_working_day: float = 8.0
    status_code_id: int | None = None
    status_behaviour: str | None = None
    closed_on: date | None = None
    row_version: int
    my_access_level: str | None = None


class ProjectStatusIn(BaseModel):
    status_code: str = Field(max_length=30)
    row_version: int


class ProjectRetireIn(BaseModel):
    confirm_text: str = Field(max_length=30)
    row_version: int


class ComponentOut(BaseModel):
    code: str
    label: str
    enabled: bool
    requires: list[str]
    available: bool


class TemplateOut(BaseModel):
    code: str
    label: str
    components: list[str]


class ComponentsIn(BaseModel):
    component_codes: list[str] = Field(max_length=20)
    confirm_hash: str | None = None


class ComponentBlockerOut(BaseModel):
    component: str
    reason: str
    message: str
    by: list[str] = []
    count: int | None = None
    sample: list[str] = []


class ComponentsChangeOut(BaseModel):
    turn_on: list[str]
    added_by_dependency: list[str]
    turn_off: list[str]
    blockers: list[ComponentBlockerOut]
    confirm_hash: str
    applied: bool


class DfdRuleChart(BaseModel):
    bfc_set_code: Literal["TO_BE", "AS_IS"]
    codes: list[DfdElement]
    rule_applies: bool
    fallback: bool
    recommended: list[DfdElement]


class DfdRuleElement(BaseModel):
    code: DfdElement
    locked: bool
    requires: list[DfdElement]
    per_diagram: bool


class DfdRuleOut(BaseModel):
    project_id: int
    row_version: int
    charts: list[DfdRuleChart]
    catalogue: list[DfdRuleElement]


class DfdRulePreviewIn(BaseModel):
    model_config = {"extra": "forbid"}
    bfc_set_code: Literal["TO_BE", "AS_IS"]
    codes: list[DfdElement] = Field(max_length=5)


class DfdRulePreviewOut(BaseModel):
    bfc_set_code: str
    codes: list[DfdElement]
    current: list[DfdElement]
    rule_applies: bool
    ready: int
    partly: int
    not_ready: int
    would_block: int
    would_block_diagrams: int
    preview_digest: str


class DfdRuleIn(DfdRulePreviewIn):
    row_version: int
    preview_digest: str = Field(min_length=64, max_length=64)


class DepthIn(BaseModel):
    row_version: int
    data_model_depth: Literal["KEYS_ONLY", "FULL"]


class ProgramMoveIn(BaseModel):
    project_id: int
    confirm_hash: str | None = None


class MemberIn(BaseModel):
    user_id: int
    access_level: Literal["ADMIN", "EDIT", "VIEW"]
    member_note: str | None = Field(default=None, max_length=500)


class MemberPatch(BaseModel):
    access_level: Literal["ADMIN", "EDIT", "VIEW"]
    row_version: int


class MemberOut(BaseModel):
    project_member_id: int
    user_id: int
    display_name: str
    user_kind: str
    user_is_active: bool
    access_level: str
    effective_level: str | None
    via: str
    also_via_program: str | None = None
    member_note: str | None
    row_version: int


class ProgramAccessOut(BaseModel):
    """Someone who opens a project only through its program (D-71) — no project_member row to change."""
    user_id: int
    display_name: str
    user_kind: str
    user_is_active: bool
    program_member_id: int
    program_code: str
    access_level: str
    effective_level: str | None
    via: str


class ProgramKeptOut(ProgramAccessOut):
    level_drops: bool = False


class KeptMemberOut(MemberOut):
    level_drops: bool = False


class PersonOut(BaseModel):
    user_id: int
    display_name: str
    user_kind: str


class EffectiveAccessOut(BaseModel):
    is_restricted: bool
    admins: list[PersonOut]
    members: list[MemberOut]
    program_members: list[ProgramAccessOut] = []
    staff: dict[str, int] | None


class RestrictionIn(BaseModel):
    is_restricted: bool
    confirm_hash: str | None = None


class RestrictionOut(BaseModel):
    restricted: bool
    changed: bool
    loses: list[PersonOut]
    gains: list[PersonOut]
    keeps: list[KeptMemberOut]
    keeps_via_program: list[ProgramKeptOut] = []
    confirm_hash: str
    applied: bool


class CodeOut(Orm):
    code_id: int
    category: str
    code: str
    label: str
    behaviour_code: str | None
    sort_order: int
    is_system: bool
    project_id: int | None
    row_version: int = 1
    is_hidden: bool = False


class CodeListRowOut(BaseModel):
    code_id: int
    label: str
    sort_order: int
    behaviour_code: str | None
    is_active: bool
    row_version: int


class CodeListItemOut(BaseModel):
    code: str
    company: CodeListRowOut | None
    project: CodeListRowOut | None
    pinned: bool
    hidden: bool
    in_use: int
    sort_order: int


class CodeListOut(BaseModel):
    category: str
    is_system: bool
    company_only: bool
    codes: list[CodeListItemOut]


class CodeAddIn(BaseModel):
    code: str = Field(min_length=1, max_length=40)
    label: str = Field(min_length=1, max_length=200)
    behaviour_code: str | None = None
    sort_order: int | None = Field(default=None, ge=0, le=100000)


class CodePatch(BaseModel):
    row_version: int
    label: str | None = Field(default=None, max_length=200)
    sort_order: int | None = Field(default=None, ge=0, le=100000)
    behaviour_code: str | None = None


class CodeHideIn(BaseModel):
    code_id: int
