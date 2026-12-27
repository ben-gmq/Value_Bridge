from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from schemas.common import Orm
from schemas.process_flow import Light, RuleElement

def Name(**kw):
    return Field(min_length=1, max_length=200, **kw)


def Code(**kw):
    return Field(min_length=1, max_length=30, **kw)


Direction = Literal["I", "O"]


class _Patch(BaseModel):
    row_version: int

    @field_validator("*", mode="before")
    @classmethod
    def _no_null_names(cls, v, info):
        if v is None and info.field_name.endswith(("_name", "_code")) and info.field_name not in (
                "kind_code", "data_type_code", "level_code", "status_code"):
            raise ValueError(f"{info.field_name} cannot be empty")
        return v


class BfcNodeIn(BaseModel):
    parent_bfc_node_id: int | None = None
    node_name: str = Name()
    is_process: bool = False
    purpose_desc: str | None = Field(default=None, max_length=4000)
    bfc_set: Literal["TO_BE", "AS_IS"] = "TO_BE"


class BfcNodePatch(_Patch):
    node_name: str | None = Name(default=None)
    purpose_desc: str | None = Field(default=None, max_length=4000)
    data_processing_desc: str | None = Field(default=None, max_length=4000)


class ReorderIn(BaseModel):
    row_version: int
    new_seq_no: int = Field(ge=1, le=99)


class ProcessIn(BaseModel):
    row_version: int
    is_process: bool


class RowRef(BaseModel):
    table: str
    id: int
    label: str


class RetirePreviewOut(BaseModel):
    """docs/step_retire_spec.md §9: what a retire with dependents takes with it."""
    owned: list[RowRef]
    blockers: list[RowRef]
    confirm_hash: str
    tag_drift: list[str] = []
    system_drift: list[str] = []
    issues: list[str] = []


class RetireConfirmIn(BaseModel):
    confirm_hash: str = Field(min_length=64, max_length=64)


class RestoreCountOut(BaseModel):
    restored: int


class BfcNodeOut(Orm):
    bfc_node_id: int
    project_id: int
    parent_bfc_node_id: int | None
    level_no: int
    seq_no: int
    hier_code: str
    node_name: str
    is_process: bool
    purpose_desc: str | None
    data_processing_desc: str | None
    bfc_set_code: str = "TO_BE"
    performer_kind: str | None = None
    performer_org_unit_id: int | None = None
    performer_org_role_id: int | None = None
    performer_application_id: int | None = None
    performer_label: str | None = None
    is_active: bool
    row_version: int
    warnings: list[str] = []


class Stamp(Orm):
    """Who last saved the row, and when (services/stamp.py) — on single-row reads only."""
    updated_at: datetime | None = None
    updated_by_name: str | None = None


class BfcNodeDetailOut(BfcNodeOut, Stamp):
    pass


class TreeNodeOut(BfcNodeOut):
    br_number: str | None
    dfd_light: Light | None = None
    dfd_missing: list[RuleElement] | None = None
    dfd_advised: list[RuleElement] | None = None


class BrOut(Orm):
    br_id: int
    project_id: int
    bfc_node_id: int
    br_number: str
    br_statement: str | None
    business_logic: str | None
    output_expectation: str | None
    status_code: str
    no_system_needed: bool = False
    is_active: bool
    row_version: int


class BrDetailOut(BrOut, Stamp):
    priority_code: str | None = None


class BrLineIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    line_kind_code: str = Field(min_length=1, max_length=40)
    priority_code: str | None = Field(default=None, max_length=40)
    line_text: str = Field(min_length=1, max_length=8000)   # sara M1: backfilled legacy text is up to 8000


class BrLinePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    row_version: int
    line_kind_code: str | None = Field(default=None, min_length=1, max_length=40)
    priority_code: str | None = Field(default=None, max_length=40)
    line_text: str | None = Field(default=None, min_length=1, max_length=8000)

    @field_validator("line_kind_code", "line_text", mode="before")
    @classmethod
    def _not_null(cls, v, info):
        if v is None:
            raise ValueError(f"{info.field_name} cannot be empty")
        return v


class BrLineOut(Orm):
    br_requirement_line_id: int
    br_id: int
    line_no: int
    line_label: str
    seq_no: int
    line_kind_code: str
    priority_code: str | None
    line_text: str
    is_active: bool
    row_version: int


class BrLineOrderItem(BaseModel):
    br_requirement_line_id: int
    row_version: int


class BrLineOrderIn(BaseModel):
    lines: list[BrLineOrderItem] = Field(max_length=500)


class ProcessOut(BaseModel):
    node: BfcNodeOut
    business_requirement: BrOut | None


class BrPatch(_Patch):
    model_config = ConfigDict(extra="forbid")
    br_statement: str | None = Field(default=None, max_length=8000)
    status_code: str | None = Field(default=None, max_length=40)
    no_system_needed: bool | None = None


class StepIoIn(BaseModel):
    data_entity_id: int
    direction: Direction


class StepIoOut(Orm):
    bfc_node_data_entity_id: int
    bfc_node_id: int
    data_entity_id: int
    direction: str
    note: str | None
    row_version: int


class HandOffIn(BaseModel):
    """D-65 (13d): process A hands one data entity to process B. Nothing derived is accepted (VB law 6)."""
    to_bfc_node_id: int
    data_entity_id: int


class HandOffOut(BaseModel):
    output: StepIoOut
    input: StepIoOut
    already: bool


class BrDataEntityIn(BaseModel):
    data_entity_id: int
    crud_code: Literal["C", "R", "U", "D"]
    usage_note: str | None = Field(default=None, max_length=2000)


class BrDataEntityOut(Orm):
    br_data_entity_id: int
    br_id: int
    data_entity_id: int
    crud_code: str
    direction: str
    usage_note: str | None
    row_version: int


class BrFlowIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    data_entity_id: int
    source_application_id: int
    target_application_id: int
    flow_note: str | None = Field(default=None, max_length=2000)


class BrFlowPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    row_version: int
    flow_note: str | None = Field(max_length=2000)


class BrFlowOut(BaseModel):
    br_system_flow_id: int
    br_id: int
    data_entity_id: int
    source_application_id: int
    target_application_id: int
    flow_note: str | None
    row_version: int
    covered_by: list[str]
    info: list[str]


class BrFlowsToFrIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    flow_ids: list[int] = Field(min_length=1, max_length=200)
    fr_type_code: str = Field(min_length=1, max_length=40)
    fr_name: str = Name()


class BrFlowsToFrOut(BaseModel):
    fr_id: int
    fr_number: str
    warnings: list[str | dict] = []


class BrSystemIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    application_id: int
    fit_code: str = Field(default="NOT_JUDGED", min_length=1, max_length=40)
    fit_reason: str | None = Field(default=None, max_length=4000)


class BrSystemPatch(BaseModel):
    """Omit a field to leave it; `fit_reason: null` clears it (refused while the verdict is not used)."""
    model_config = ConfigDict(extra="forbid")
    row_version: int
    fit_code: str | None = Field(default=None, min_length=1, max_length=40)
    fit_reason: str | None = Field(default=None, max_length=4000)


class SystemWarning(BaseModel):
    code: str
    frs: list[str]


class BrSystemOut(BaseModel):
    br_application_id: int
    br_id: int
    application_id: int
    application_code: str
    application_name: str
    lifecycle_code: str
    fit_code: str
    fit_behaviour: str
    fit_reason: str | None
    row_version: int
    warnings: list[SystemWarning] = []


class SystemBrOut(BrSystemOut):
    """One live requirement that names a system (the system page)."""
    br_number: str
    hier_code: str
    node_name: str


class BrDataFieldOut(Orm):
    br_data_field_id: int
    br_id: int
    data_entity_id: int
    data_field_id: int
    crud_code: str
    usage_note: str | None
    row_version: int


class GridInfo(BaseModel):
    code: str
    data_entity_id: int
    crud_code: str


class BrGridOut(BaseModel):
    entities: list[BrDataEntityOut]
    attributes: list[BrDataFieldOut]
    info: list[GridInfo]


class GridEntityTick(BaseModel):
    data_entity_id: int
    crud_code: Literal["C", "R", "U", "D"]


class GridAttributeTick(BaseModel):
    data_field_id: int
    crud_code: Literal["C", "R", "U"]
    usage_note: str | None = Field(max_length=2000)


class GridKnown(BaseModel):
    table: Literal["br_data_entity", "br_data_field"]
    id: int
    row_version: int


class BrGridIn(BaseModel):
    """The whole grid as the screen leaves it, and every live row the screen was showing (`known`), so a change made
    by someone else since is a 409, never overwritten."""
    model_config = ConfigDict(extra="forbid")
    entity_ticks: list[GridEntityTick] = Field(max_length=2000)
    attribute_ticks: list[GridAttributeTick] = Field(max_length=5000)
    known: list[GridKnown] = Field(max_length=7000)

    @field_validator("entity_ticks", "attribute_ticks")
    @classmethod
    def _once_each(cls, v, info):
        keys = [(t.data_entity_id if info.field_name == "entity_ticks" else t.data_field_id, t.crud_code) for t in v]
        if len(keys) != len(set(keys)):
            raise ValueError(f"{info.field_name}: each tick may appear once")
        return v


class ExternalFlowIn(BaseModel):
    external_entity_id: int
    direction: Direction
    data_entity_id: int | None = None
    flow_label: str | None = Field(default=None, max_length=200)
    note: str | None = Field(default=None, max_length=2000)


class ExternalFlowOut(Orm):
    bfc_node_external_flow_id: int
    bfc_node_id: int
    external_entity_id: int
    direction: str
    data_entity_id: int | None
    flow_label: str | None
    note: str | None
    row_version: int


class RaciIn(BaseModel):
    org_role_id: int
    raci_code: str = Field(min_length=1, max_length=40)


class RaciOut(Orm):
    org_role_id: int
    raci_code: str
    raci_behaviour: str
    row_version: int


class StepRaciOut(RaciOut):
    bfc_node_org_role_id: int
    bfc_node_id: int


class BrRaciOut(RaciOut):
    br_org_role_id: int
    br_id: int


class DataEntityIn(BaseModel):
    de_name: str = Name()
    description: str | None = Field(default=None, max_length=4000)
    business_owner_note: str | None = Field(default=None, max_length=4000)


class DataEntityPatch(_Patch):
    de_name: str | None = Name(default=None)
    description: str | None = Field(default=None, max_length=4000)
    business_owner_note: str | None = Field(default=None, max_length=4000)


class DataEntityOut(Orm):
    data_entity_id: int
    project_id: int
    de_number: str
    de_name: str
    description: str | None
    business_owner_note: str | None
    is_active: bool
    row_version: int


class DataEntityListOut(DataEntityOut):
    live_field_count: int = 0


class DataEntityUseOut(BaseModel):
    bfc_node_id: int
    bfc_set_code: str
    hier_code: str
    node_name: str
    directions: list[str]


class _FieldSpec(BaseModel):
    data_type_code: str | None = Field(default=None, max_length=40)
    length_val: int | None = Field(default=None, ge=1)
    precision_val: int | None = Field(default=None, ge=1)
    scale_val: int | None = Field(default=None, ge=0)
    is_mandatory: bool | None = None
    is_primary_key: bool = False
    pk_ordinal: int | None = Field(default=None, ge=1, le=32)
    ref_data_entity_id: int | None = None
    ref_data_field_id: int | None = None
    fk_group: Literal["new"] | int = "new"
    description: str | None = Field(default=None, max_length=4000)


class DataFieldIn(_FieldSpec):
    field_name: str = Name()


class DataFieldPatch(_FieldSpec):
    row_version: int
    field_name: str | None = Name(default=None)
    is_primary_key: bool | None = None


class DataFieldOut(Orm):
    data_field_id: int
    data_entity_id: int
    seq_no: int
    field_name: str
    data_type_code: str | None
    length_val: int | None
    precision_val: int | None
    scale_val: int | None
    is_mandatory: bool | None
    is_primary_key: bool
    pk_ordinal: int | None
    is_foreign_key: bool
    ref_data_entity_id: int | None
    ref_data_field_id: int | None
    fk_group_no: int | None
    description: str | None
    is_active: bool
    row_version: int


class ExternalEntityIn(BaseModel):
    ext_name: str = Name()
    kind_code: str | None = Field(default=None, max_length=40)
    description: str | None = Field(default=None, max_length=4000)


class ExternalEntityPatch(_Patch):
    ext_name: str | None = Name(default=None)
    kind_code: str | None = Field(default=None, max_length=40)
    description: str | None = Field(default=None, max_length=4000)


class ExternalEntityOut(Orm):
    external_entity_id: int
    project_id: int
    ext_number: str
    ext_name: str
    kind_code: str | None
    description: str | None
    is_active: bool
    row_version: int


class OrgUnitIn(BaseModel):
    parent_org_unit_id: int | None = None
    org_unit_code: str = Code()
    org_unit_name: str = Name()
    level_code: str | None = Field(default=None, max_length=40)
    description: str | None = Field(default=None, max_length=4000)


class OrgUnitPatch(_Patch):
    org_unit_code: str | None = Code(default=None)
    org_unit_name: str | None = Name(default=None)
    level_code: str | None = Field(default=None, max_length=40)
    description: str | None = Field(default=None, max_length=4000)


class OrgUnitOut(Orm):
    org_unit_id: int
    project_id: int
    parent_org_unit_id: int | None
    level_no: int
    level_code: str
    org_unit_code: str
    org_unit_name: str
    seq_no: int
    description: str | None
    is_active: bool
    row_version: int


class OrgRoleIn(BaseModel):
    org_unit_id: int
    org_role_code: str = Code()
    org_role_name: str = Name()
    responsibility_desc: str | None = Field(default=None, max_length=4000)
    headcount: int | None = Field(default=None, ge=0)


class OrgRolePatch(_Patch):
    org_unit_id: int | None = None
    org_role_code: str | None = Code(default=None)
    org_role_name: str | None = Name(default=None)
    responsibility_desc: str | None = Field(default=None, max_length=4000)
    headcount: int | None = Field(default=None, ge=0)


class OrgRoleOut(Orm):
    org_role_id: int
    project_id: int
    org_unit_id: int
    org_role_code: str
    org_role_name: str
    responsibility_desc: str | None
    headcount: int | None
    is_active: bool
    row_version: int


class ScopeAreaOut(BaseModel):
    hier_code: str
    name: str
    processes: int
    brs: int
    confirmed: int
    with_fr: int
    with_system: int
    frs: int
    effort_days: float
    not_ready_red: int = 0
    not_ready_amber: int = 0
    levels: list[int]


class ScopeTotalsOut(BaseModel):
    processes: int
    brs: int
    confirmed: int
    with_fr: int
    with_system: int
    frs: int
    frs_traced: int
    frs_without_br: int
    effort_days: float
    traced_effort_days: float
    untraced_effort_days: float
    dfd_on: bool
    not_ready_red: int | None
    not_ready_amber: int | None
    entities_without_fields: int
    entities_keys_only: int
    freeze_errors: int
    freeze_blocking: int
    freeze_warnings: int
    issues_open: int = 0
    issues_critical: int = 0
    levels: list[int]
    entities: int
    interfaces: int
    systems: int
    org_units: int
    org_roles: int


class ScopeSummaryOut(BaseModel):
    """The project dashboard's scope figures per level-1 area (services/scope_summary.py)."""
    areas: list[ScopeAreaOut]
    totals: ScopeTotalsOut
