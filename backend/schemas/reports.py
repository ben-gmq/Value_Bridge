from pydantic import BaseModel


class SystemRef(BaseModel):
    application_id: int
    application_code: str
    application_name: str


class _FrSystem(BaseModel):
    fr_id: int
    fr_number: str
    fr_name: str
    fulfilment_status_code: str | None
    system: SystemRef | None
    system_fit: str | None
    is_interface: bool


class TraceBr(BaseModel):
    hier_code: str
    step_name: str
    br_id: int
    br_number: str
    br_statement: str | None


class TraceRow(_FrSystem, TraceBr):
    pass


class TraceGroup(BaseModel):
    fr_type_code: str
    fr_type_label: str
    behaviour: str
    rows: list[TraceRow]


class TraceabilityOut(BaseModel):
    generated_at: str
    groups: list[TraceGroup] | None
    untraced: list[_FrSystem] | None
    no_system_needed: list[TraceBr] | None


class CoverageLine(BaseModel):
    """One gap kind (spec §3.2). A row's keys depend on the kind: the ids and numbers of the BR, FR, system, flow
    or data entity it names."""
    code: str
    severity: str
    rows: list[dict[str, str | int | None]] | None


class CoverageOut(BaseModel):
    generated_at: str
    lines: list[CoverageLine]


class CategoryRef(BaseModel):
    code: str
    label: str


class MatrixCell(BaseModel):
    solutions: int
    brs: int


class MatrixRow(BaseModel):
    bfc_node_id: int
    hier_code: str
    area_name: str
    cells: dict[str, MatrixCell]
    total: MatrixCell


class SolutionMatrixOut(BaseModel):
    generated_at: str
    categories: list[CategoryRef] | None
    rows: list[MatrixRow] | None
    unlinked: dict[str, MatrixCell] | None
    totals: dict[str, int] | None
    live_count: int | None
    rejected_count: int | None
    technology_share: float | None


class GapStep(BaseModel):
    bfc_node_id: int
    hier_code: str
    node_name: str


class GapApplication(BaseModel):
    application_id: int
    application_code: str
    application_name: str


class GapRow(BaseModel):
    area_code: str
    area_name: str
    step: GapStep
    application: GapApplication


class GapByToBe(BaseModel):
    step: GapStep
    application: GapApplication


class GapUnmatched(BaseModel):
    chart: str
    hier_code: str
    name: str
    reason: str
    other_code: str | None


class GapCounts(BaseModel):
    as_is_processes: int
    support_links: int
    to_be_allocations: int


class ApplicationGapOut(BaseModel):
    """§3.4: per system inside each matched area (RP-1). Every part is None with APPLICATION or AS_IS off."""
    generated_at: str
    level: int
    counts: GapCounts | None
    unallocated: list[GapRow] | None
    unsupported: list[GapRow] | None
    retiring: list[GapApplication] | None
    as_is_support_by_to_be: list[GapByToBe] | None
    unmatched: list[GapUnmatched] | None


class PrintStampOut(BaseModel):
    """§3.6: what every printed page carries (D-42). generated_at is the report response's own time (P3)."""
    report: str
    project_code: str
    project_name: str
    is_live: bool
    generated_at: str
    generated_at_text: str
    generated_by: str
    filters: str | None
