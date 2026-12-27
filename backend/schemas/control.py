from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class OwnerRef(BaseModel):
    org_role_code: str
    org_role_name: str


class ControlRuleOut(BaseModel):
    analysis_code: str
    unit: str
    comparison: str
    threshold_value: Decimal
    escalate_value: Decimal | None
    owner_org_role_id: int | None
    owner: OwnerRef | None
    prescribed_action: str | None
    escalation_path: str | None
    is_enabled: bool
    change_rationale: str | None
    agreed_at: datetime
    last_changed_at: datetime | None
    last_changed_by: str | None
    row_version: int


class ControlRuleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    threshold_value: Decimal = Field(max_digits=12, decimal_places=2)
    escalate_value: Decimal | None = Field(max_digits=12, decimal_places=2)
    owner_org_role_id: int | None
    prescribed_action: str | None = Field(max_length=2000)
    escalation_path: str | None = Field(max_length=2000)
    is_enabled: bool
    change_rationale: str = Field(max_length=2000)
    row_version: int


class PanelRow(ControlRuleOut):
    measured: Decimal | None
    reason: str | None
    figures: dict
    verdict: str | None
    off_state: str | None
    reset: "ResetMark | None" = None


class Coming(BaseModel):
    analysis_code: str
    brought_by: str


class ControlPanelOut(BaseModel):
    generated_at: str
    rows: list[PanelRow]
    coming: list[Coming]


class Headline(BaseModel):
    model_config = ConfigDict(extra="allow")
    measured: Decimal | None
    reason: str | None


class VolatilityGeneration(BaseModel):
    from_label: str
    to_label: str
    churning: int


class VolatilityArea(BaseModel):
    bfc_node_id: int
    hier_code: str
    area_name: str
    in_latest: bool
    churned: list[bool]
    current_run: int


class VolatilityOut(BaseModel):
    generated_at: str
    generations: list[VolatilityGeneration]
    areas: list[VolatilityArea]
    headline: Headline


class AppRef(BaseModel):
    application_id: int
    application_code: str
    application_name: str


class EntityRef(BaseModel):
    data_entity_id: int
    de_number: str
    de_name: str


class MigrationEntity(EntityRef):
    state: str
    as_is_steps: int
    sources: list[AppRef]
    targets: list[AppRef]


class DataMigrationOut(BaseModel):
    generated_at: str
    entities: list[MigrationEntity] | None
    new_data: list[EntityRef] | None
    retiring: list[EntityRef] | None
    headline: Headline


class ImpactUnit(BaseModel):
    org_unit_id: int
    org_unit_code: str
    org_unit_name: str
    level_no: int
    parent_org_unit_id: int | None
    changes: int
    share: Decimal
    heard_only: int
    ra_roles: list[str]
    as_is_steps: int | None


class OrgImpactOut(BaseModel):
    generated_at: str
    units: list[ImpactUnit] | None
    headline: Headline


class Speaker(BaseModel):
    stakeholder_id: int
    stakeholder_name: str
    issues: int


class EngagementUnit(BaseModel):
    org_unit_id: int
    org_unit_code: str
    org_unit_name: str
    level_no: int
    changes: int
    share: Decimal
    issues_raised: int
    parent_issues_raised: int
    voice: str | None
    speakers: list[Speaker]


class EngagementOut(BaseModel):
    generated_at: str
    units: list[EngagementUnit] | None
    headline: Headline


class ChangeArea(BaseModel):
    bfc_node_id: int
    hier_code: str
    area_name: str
    steps: int
    changed_steps: int
    share: Decimal | None


class ChangeIntensityOut(BaseModel):
    generated_at: str
    areas: list[ChangeArea] | None
    headline: Headline


class AreaRef(BaseModel):
    bfc_node_id: int
    hier_code: str
    area_name: str


class MasterEntity(EntityRef):
    business_owner_note: str | None
    process_count: int
    areas: list[AreaRef]


class MasterDataOut(BaseModel):
    generated_at: str
    entities: list[MasterEntity] | None
    headline: Headline


class ResetMark(BaseModel):
    at: datetime
    by: str | None
    change_rationale: str | None


class HouseChange(BaseModel):
    at: datetime
    by: str | None
    model_config = ConfigDict(populate_by_name=True)
    from_: dict = Field(alias="from", serialization_alias="from")
    to: dict
    text_changed: list[str]
    change_rationale: str | None


class HouseRuleOut(ControlRuleOut):
    history: list[HouseChange]


class HouseRuleIn(BaseModel):
    """R1-D1: the four fields a company default carries — never an owner, the comparison or on / off."""
    model_config = ConfigDict(extra="forbid")
    threshold_value: Decimal = Field(max_digits=12, decimal_places=2)
    escalate_value: Decimal | None = Field(max_digits=12, decimal_places=2)
    prescribed_action: str | None = Field(max_length=2000)
    escalation_path: str | None = Field(max_length=2000)
    change_rationale: str = Field(max_length=2000)
    row_version: int


class RuleValues(BaseModel):
    threshold_value: Decimal
    escalate_value: Decimal | None
    prescribed_action: str | None
    escalation_path: str | None


class ResetChange(BaseModel):
    analysis_code: str
    unit: str
    comparison: str
    is_enabled: bool
    current: RuleValues
    default: RuleValues
    fields: list[str]


class ResetStamp(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project: dict[str, int]
    house: dict[str, int]


class ResetPreviewOut(BaseModel):
    changes: list[ResetChange]
    added: list[str]
    stamp: ResetStamp


class ResetIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    change_rationale: str = Field(max_length=2000)
    stamp: ResetStamp


class ResetOut(BaseModel):
    changed: list[str]
    added: list[str]


PanelRow.model_rebuild()
