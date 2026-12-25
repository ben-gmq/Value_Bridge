"""Business Function Chart (§5.3, area 1): BFC_NODE, its step I/O and RACI links, and the
external parties a step exchanges data with (D-24a). All frozen into baselines."""
from sqlalchemy import (
    CHAR, BigInteger, Boolean, CheckConstraint, Computed, ForeignKey, ForeignKeyConstraint,
    Identity, Index, Integer, Numeric, SmallInteger, String, Text, UniqueConstraint, func, text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from models.base import AuditMixin, Base


def _live(value: bool):
    """§5.4.7(1) guard: `value` while the row is live, NULL once retired (mirrors vb_ops.live_guard)."""
    return mapped_column(Boolean, Computed(f"CASE WHEN is_active THEN {str(value).upper()} END",
                                           persisted=True))


def _process_node_fk(prefix: str) -> tuple:
    """Every step-level link proves its node is in the project and, while live, is a process."""
    return (
        ForeignKeyConstraint(["bfc_node_id", "project_id"],
                             ["bfc_node.bfc_node_id", "bfc_node.project_id"], name=f"fk_{prefix}_node"),
        ForeignKeyConstraint(["bfc_node_id", "project_id", "node_is_process"],
                             ["bfc_node.bfc_node_id", "bfc_node.project_id", "bfc_node.is_process"],
                             name=f"fk_{prefix}_node_process", onupdate="NO ACTION"),
    )


class BfcNode(AuditMixin, Base):
    """is_process is the only process test (VB law 4, D-23). level_no, seq_no and hier_code are
    derived by services/bfc.py; hier_code is re-coded in two phases on reorder (S1-2)."""

    __tablename__ = "bfc_node"

    bfc_node_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("project.project_id"), nullable=False)
    parent_bfc_node_id: Mapped[int | None] = mapped_column(BigInteger)
    parent_is_process: Mapped[bool | None] = _live(False)
    level_no: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    is_process: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    seq_no: Mapped[int] = mapped_column(Integer, nullable=False)
    hier_code: Mapped[str] = mapped_column(String(40), nullable=False)
    node_name: Mapped[str] = mapped_column(String(200), nullable=False)
    purpose_desc: Mapped[str | None] = mapped_column(Text)
    data_processing_desc: Mapped[str | None] = mapped_column(Text)
    # D-47: TO_BE (always) or AS_IS (optional set). Immutable; a child is in its parent's set.
    bfc_set_code: Mapped[str] = mapped_column(String(10), nullable=False, default="TO_BE")   # ORM-side only
    # D-46: one performer per process — an exclusive arc (ck_bfc_performer_arc). NULL = unassigned.
    performer_kind: Mapped[str | None] = mapped_column(String(12))
    performer_org_unit_id: Mapped[int | None] = mapped_column(BigInteger)
    performer_org_role_id: Mapped[int | None] = mapped_column(BigInteger)
    performer_application_id: Mapped[int | None] = mapped_column(BigInteger)
    performer_label: Mapped[str | None] = mapped_column(String(200))
    # D-67 (slice 13c): volume figures on a process, all optional; hours and FTE are derived on read, never stored
    # (services/process_volume.py). Types fixed once for both ends — a manual 6 min and an automated 0.3 s step —
    # because a shadow column's type never changes (DR8-D1, slice13_schema §3.2).
    runs_per_period = mapped_column(Numeric(11, 2))
    volume_period_code: Mapped[str | None] = mapped_column(String(10))
    transactions_per_run = mapped_column(Numeric(14, 2))
    transaction_unit_code_id: Mapped[int | None] = mapped_column(BigInteger)
    transaction_unit_category: Mapped[str] = mapped_column(String(40), Computed("'TRANSACTION_UNIT'", persisted=True))
    seconds_per_transaction = mapped_column(Numeric(12, 3))
    # CS-1 (0098): the question a process ends with; NULL = always the same way on. Its answers: BfcNodeCase.
    decision_question: Mapped[str | None] = mapped_column(String(200))
    transaction_unit_row = relationship("CodeMaster", viewonly=True, lazy="joined",
                                        primaryjoin="foreign(BfcNode.transaction_unit_code_id) == CodeMaster.code_id")

    @property
    def transaction_unit_code(self) -> str | None:
        return self.transaction_unit_row.code if self.transaction_unit_row is not None else None

    __table_args__ = (
        UniqueConstraint("bfc_node_id", "project_id", name="uq_bfc_node_project"),
        UniqueConstraint("bfc_node_id", "project_id", "is_process", name="uq_bfc_node_process_target"),
        ForeignKeyConstraint(["parent_bfc_node_id", "project_id"],
                             ["bfc_node.bfc_node_id", "bfc_node.project_id"], name="fk_bfc_node_parent"),
        # D-23: a live node's parent is never a process. Never CASCADE (§5.4.7(2)).
        ForeignKeyConstraint(["parent_bfc_node_id", "project_id", "parent_is_process"],
                             ["bfc_node.bfc_node_id", "bfc_node.project_id", "bfc_node.is_process"],
                             name="fk_bfc_node_parent_not_process", onupdate="NO ACTION"),
        CheckConstraint("level_no BETWEEN 1 AND 5", name="ck_bfc_level"),
        CheckConstraint("(level_no = 1) = (parent_bfc_node_id IS NULL)", name="ck_bfc_root"),
        CheckConstraint("NOT is_process OR level_no >= 3", name="ck_bfc_process_level"),
        CheckConstraint("level_no < 5 OR is_process", name="ck_bfc_l5_is_process"),
        CheckConstraint("is_process OR data_processing_desc IS NULL", name="ck_bfc_desc_process_only"),
        CheckConstraint("seq_no <> 0 AND seq_no BETWEEN -99 AND 99", name="ck_bfc_seq"),
        CheckConstraint("bfc_set_code IN ('TO_BE', 'AS_IS')", name="ck_bfc_set"),
        UniqueConstraint("bfc_node_id", "project_id", "bfc_set_code", name="uq_bfc_node_set"),
        ForeignKeyConstraint(["parent_bfc_node_id", "project_id", "bfc_set_code"],
                             ["bfc_node.bfc_node_id", "bfc_node.project_id", "bfc_node.bfc_set_code"],
                             name="fk_bfc_node_parent_set", onupdate="NO ACTION"),
        CheckConstraint("performer_kind IS NULL OR performer_kind IN ('ORG_UNIT','ORG_ROLE','APPLICATION','AI')",
                        name="ck_bfc_performer_kind"),
        CheckConstraint("""
        num_nonnulls(performer_org_unit_id, performer_org_role_id, performer_application_id)
            = CASE WHEN performer_kind IN ('ORG_UNIT','ORG_ROLE','APPLICATION') THEN 1 ELSE 0 END
        AND (performer_kind IS DISTINCT FROM 'ORG_UNIT'    OR performer_org_unit_id   IS NOT NULL)
        AND (performer_kind IS DISTINCT FROM 'ORG_ROLE'    OR performer_org_role_id   IS NOT NULL)
        AND (performer_kind IS DISTINCT FROM 'APPLICATION' OR performer_application_id IS NOT NULL)""",
                        name="ck_bfc_performer_arc"),
        CheckConstraint("performer_label IS NULL OR (performer_kind IS NOT DISTINCT FROM 'AI' AND btrim(performer_label) <> '')",
                        name="ck_bfc_performer_label"),
        CheckConstraint("performer_kind IS DISTINCT FROM 'AI' OR performer_label IS NOT NULL",
                        name="ck_bfc_performer_ai_label"),
        CheckConstraint("performer_kind IS NULL OR is_process", name="ck_bfc_performer_process"),
        CheckConstraint("volume_period_code IS NULL OR volume_period_code IN ('DAY','WEEK','MONTH','QUARTER','YEAR')",
                        name="ck_bfc_volume_period"),
        CheckConstraint("coalesce(runs_per_period, 0) >= 0 AND coalesce(transactions_per_run, 0) >= 0 "
                        "AND coalesce(seconds_per_transaction, 0) >= 0", name="ck_bfc_volume_nonneg"),
        CheckConstraint("(runs_per_period IS NULL) = (volume_period_code IS NULL)", name="ck_bfc_volume_run_pair"),
        CheckConstraint("transaction_unit_code_id IS NULL OR transactions_per_run IS NOT NULL", name="ck_bfc_volume_unit"),
        CheckConstraint("is_process OR num_nonnulls(runs_per_period, volume_period_code, transactions_per_run, "
                        "transaction_unit_code_id, seconds_per_transaction) = 0", name="ck_bfc_volume_process"),
        CheckConstraint("decision_question IS NULL OR btrim(decision_question) <> ''", name="ck_bfc_question_not_blank"),
        CheckConstraint("decision_question IS NULL OR is_process", name="ck_bfc_question_process"),
        ForeignKeyConstraint(["transaction_unit_code_id", "transaction_unit_category"],
                             ["code_master.code_id", "code_master.category"], name="fk_bfc_txn_unit", onupdate="NO ACTION"),
        Index("ix_bfc_txn_unit", "transaction_unit_code_id", postgresql_where=text("transaction_unit_code_id IS NOT NULL")),
        ForeignKeyConstraint(["performer_org_unit_id", "project_id"], ["org_unit.org_unit_id", "org_unit.project_id"],
                             name="fk_bfc_perf_unit", onupdate="NO ACTION"),
        ForeignKeyConstraint(["performer_org_role_id", "project_id"], ["org_role.org_role_id", "org_role.project_id"],
                             name="fk_bfc_perf_role", onupdate="NO ACTION"),
        ForeignKeyConstraint(["performer_application_id", "project_id"],
                             ["application.application_id", "application.project_id"],
                             name="fk_bfc_perf_app", onupdate="NO ACTION"),
        Index("ix_bfc_perf_unit", "performer_org_unit_id", "project_id",
              postgresql_where=text("performer_org_unit_id IS NOT NULL")),
        Index("ix_bfc_perf_role", "performer_org_role_id", "project_id",
              postgresql_where=text("performer_org_role_id IS NOT NULL")),
        Index("ix_bfc_perf_app", "performer_application_id", "project_id",
              postgresql_where=text("performer_application_id IS NOT NULL")),
        Index("uq_bfc_hier_code_live", "project_id", "bfc_set_code", "hier_code", unique=True,
              postgresql_where=text("is_active")),
        # S1-1: L1 nodes share the NULL parent, so they cannot share a position — per set (D-47).
        Index("uq_bfc_sibling_seq", "project_id", "bfc_set_code", "parent_bfc_node_id", "seq_no", unique=True,
              postgresql_nulls_not_distinct=True, postgresql_where=text("is_active")),
        Index("uq_bfc_process_name", "parent_bfc_node_id", func.lower(func.btrim(node_name)),
              unique=True, postgresql_where=text("is_active AND is_process")),
        Index("ix_bfc_parent_guard", "parent_bfc_node_id", "project_id", "parent_is_process"),
        Index("ix_bfc_hier_pattern", "project_id", "bfc_set_code", "hier_code", postgresql_where=text("is_active"),
              postgresql_ops={"hier_code": "varchar_pattern_ops"}),
        Index("ix_bfc_process_live", "project_id", "bfc_set_code", postgresql_where=text("is_process AND is_active")),
        Index("ix_bfc_project", "project_id"),
    )

    def owning_project_id(self) -> int:
        return self.project_id


class ExternalEntity(AuditMixin, Base):
    """A party outside the client (D-24a). ext_number is minted ('EXT' series)."""

    __tablename__ = "external_entity"

    external_entity_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("project.project_id"), nullable=False)
    ext_number: Mapped[str] = mapped_column(String(20), nullable=False)
    ext_name: Mapped[str] = mapped_column(String(200), nullable=False)
    kind_code_id: Mapped[int | None] = mapped_column(BigInteger)
    kind_category: Mapped[str] = mapped_column(String(40), Computed("'EXTERNAL_ENTITY_KIND'", persisted=True))
    description: Mapped[str | None] = mapped_column(Text)

    kind_code_row = relationship("CodeMaster", viewonly=True, lazy="joined",
                            primaryjoin="foreign(ExternalEntity.kind_code_id) == CodeMaster.code_id")

    @property
    def kind_code(self) -> str | None:
        return self.kind_code_row.code if self.kind_code_row is not None else None

    __table_args__ = (
        UniqueConstraint("project_id", "ext_number", name="uq_ext_number"),
        UniqueConstraint("external_entity_id", "project_id", name="uq_external_entity_project"),
        ForeignKeyConstraint(["kind_code_id", "kind_category"],
                             ["code_master.code_id", "code_master.category"],
                             name="fk_ext_kind_code", onupdate="NO ACTION"),
        Index("uq_ext_name_live", "project_id", func.lower(func.btrim(ext_name)), unique=True,
              postgresql_where=text("is_active")),
        Index("ix_ext_kind", "kind_code_id"),
    )

    def owning_project_id(self) -> int:
        return self.project_id


class BfcNodeDataEntity(AuditMixin, Base):
    """Step I/O — the one record of it (D-24). Written only by bfc.ensure_step_io (R2-D13).
    S1-5: surrogate PK so the baseline shadow keeps the link; the design's key is a UNIQUE."""

    __tablename__ = "bfc_node_data_entity"

    bfc_node_data_entity_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("project.project_id"), nullable=False)
    bfc_node_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    node_is_process: Mapped[bool | None] = _live(True)
    data_entity_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    direction: Mapped[str] = mapped_column(CHAR(1), nullable=False)
    note: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        UniqueConstraint("bfc_node_id", "data_entity_id", "direction", name="uq_bnde_grain"),
        UniqueConstraint("bfc_node_id", "data_entity_id", "direction", "is_active",
                         name="uq_bnde_live_target"),
        *_process_node_fk("bnde"),
        ForeignKeyConstraint(["data_entity_id", "project_id"],
                             ["data_entity.data_entity_id", "data_entity.project_id"], name="fk_bnde_de"),
        CheckConstraint("direction IN ('I', 'O')", name="ck_bnde_direction"),
        Index("ix_bnde_node", "bfc_node_id", "project_id"),
        Index("ix_bnde_de", "data_entity_id", "project_id"),
        Index("ix_bnde_project", "project_id"),
    )

    def owning_project_id(self) -> int:
        return self.project_id


class BfcNodeOrgRole(AuditMixin, Base):
    """Step × org role × RACI. Rules key on raci_behaviour, FK-verified (VB law 5); the service
    copies it from the code. S1-5: surrogate PK. D-64 (0052): an AS-IS step's roles only — a to-be
    process's roles are its requirement's (br_org_role); fk_bnor_node_as_is refuses a live row elsewhere."""

    __tablename__ = "bfc_node_org_role"

    bfc_node_org_role_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("project.project_id"), nullable=False)
    bfc_node_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    node_is_process: Mapped[bool | None] = _live(True)
    org_role_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    raci_code_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    raci_category: Mapped[str] = mapped_column(String(40), Computed("'RACI_TYPE'", persisted=True))
    raci_behaviour: Mapped[str] = mapped_column(String(20), nullable=False)
    # D-64 guard: 'AS_IS' while live, NULL once retired (history is not checked). GENERATED: not in the shadow.
    node_live_set: Mapped[str | None] = mapped_column(
        String(10), Computed("CASE WHEN is_active THEN 'AS_IS' END", persisted=True))

    raci_code_row = relationship("CodeMaster", viewonly=True, lazy="joined",
                            primaryjoin="foreign(BfcNodeOrgRole.raci_code_id) == CodeMaster.code_id")

    @property
    def raci_code(self) -> str | None:
        return self.raci_code_row.code if self.raci_code_row is not None else None

    __table_args__ = (
        UniqueConstraint("bfc_node_id", "org_role_id", "raci_code_id", name="uq_bnor_grain"),
        *_process_node_fk("bnor"),
        ForeignKeyConstraint(["bfc_node_id", "project_id", "node_live_set"],
                             ["bfc_node.bfc_node_id", "bfc_node.project_id", "bfc_node.bfc_set_code"],
                             name="fk_bnor_node_as_is", onupdate="NO ACTION"),
        ForeignKeyConstraint(["org_role_id", "project_id"],
                             ["org_role.org_role_id", "org_role.project_id"], name="fk_bnor_role"),
        ForeignKeyConstraint(["raci_code_id", "raci_category", "raci_behaviour"],
                             ["code_master.code_id", "code_master.category", "code_master.behaviour_code"],
                             name="fk_bnor_raci", onupdate="NO ACTION"),
        Index("uq_bnor_one_accountable", "bfc_node_id", unique=True,
              postgresql_where=text("is_active AND raci_behaviour = 'ACCOUNTABLE'")),
        # uq_bnor_one_responsible was dropped by 0046: the lane is the performer (D-46, Q-26).
        Index("ix_bnor_node", "bfc_node_id", "project_id"),
        Index("ix_bnor_role", "org_role_id", "project_id"),
        Index("ix_bnor_raci", "raci_code_id"),
        Index("ix_bnor_project", "project_id"),
    )

    def owning_project_id(self) -> int:
        return self.project_id


class BfcNodeExternalFlow(AuditMixin, Base):
    """Step × party × direction × DE (optional, §5.4.9). A named DE must be licensed by live
    step I/O; re-adding restores the row (full grain UK)."""

    __tablename__ = "bfc_node_external_flow"

    bfc_node_external_flow_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("project.project_id"), nullable=False)
    bfc_node_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    node_is_process: Mapped[bool | None] = _live(True)
    external_entity_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    direction: Mapped[str] = mapped_column(CHAR(1), nullable=False)
    data_entity_id: Mapped[int | None] = mapped_column(BigInteger)
    io_is_active: Mapped[bool | None] = _live(True)
    flow_label: Mapped[str | None] = mapped_column(String(200))
    note: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        UniqueConstraint("bfc_node_id", "external_entity_id", "direction", "data_entity_id",
                         name="uq_bnef_grain", postgresql_nulls_not_distinct=True),
        *_process_node_fk("bnef"),
        ForeignKeyConstraint(["external_entity_id", "project_id"],
                             ["external_entity.external_entity_id", "external_entity.project_id"],
                             name="fk_bnef_ext"),
        ForeignKeyConstraint(["data_entity_id", "project_id"],
                             ["data_entity.data_entity_id", "data_entity.project_id"], name="fk_bnef_de"),
        ForeignKeyConstraint(["bfc_node_id", "data_entity_id", "direction", "io_is_active"],
                             ["bfc_node_data_entity.bfc_node_id", "bfc_node_data_entity.data_entity_id",
                              "bfc_node_data_entity.direction", "bfc_node_data_entity.is_active"],
                             name="fk_bnef_io_licence", onupdate="NO ACTION"),
        CheckConstraint("direction IN ('I', 'O')", name="ck_bnef_direction"),
        Index("ix_bnef_io", "bfc_node_id", "data_entity_id", "direction"),
        Index("ix_bnef_ext", "external_entity_id", "project_id"),
        Index("ix_bnef_node", "bfc_node_id", "project_id"),
        Index("ix_bnef_de", "data_entity_id", "project_id"),
        Index("ix_bnef_project", "project_id"),
    )

    def owning_project_id(self) -> int:
        return self.project_id


class BfcNodeFlow(AuditMixin, Base):
    """RETIRED by D-38 (migration 0045): history only, SELECT-only for the app role — order is now
    derived from step I/O. It held one flow edge between process steps (D-20, D-23, S2). A NULL end is a start or end event.
    flow_type is CHECK-listed (S2-1), so the conditional-label rule is a table CHECK. The ends
    are fixed after create (S2-2); a retired twin is restored, never re-inserted (Q2)."""

    __tablename__ = "bfc_node_flow"

    bfc_node_flow_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("project.project_id"), nullable=False)
    from_bfc_node_id: Mapped[int | None] = mapped_column(BigInteger)
    from_is_process: Mapped[bool | None] = _live(True)
    to_bfc_node_id: Mapped[int | None] = mapped_column(BigInteger)
    to_is_process: Mapped[bool | None] = _live(True)
    flow_type: Mapped[str] = mapped_column(String(20), nullable=False)
    condition_label: Mapped[str | None] = mapped_column(String(200))
    seq_no: Mapped[int | None] = mapped_column(SmallInteger)
    note: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        UniqueConstraint("bfc_node_flow_id", "project_id", name="uq_bfc_node_flow_project"),
        ForeignKeyConstraint(["from_bfc_node_id", "project_id"],
                             ["bfc_node.bfc_node_id", "bfc_node.project_id"], name="fk_bnf_from"),
        ForeignKeyConstraint(["from_bfc_node_id", "project_id", "from_is_process"],
                             ["bfc_node.bfc_node_id", "bfc_node.project_id", "bfc_node.is_process"],
                             name="fk_bnf_from_process", onupdate="NO ACTION"),
        ForeignKeyConstraint(["to_bfc_node_id", "project_id"],
                             ["bfc_node.bfc_node_id", "bfc_node.project_id"], name="fk_bnf_to"),
        ForeignKeyConstraint(["to_bfc_node_id", "project_id", "to_is_process"],
                             ["bfc_node.bfc_node_id", "bfc_node.project_id", "bfc_node.is_process"],
                             name="fk_bnf_to_process", onupdate="NO ACTION"),
        CheckConstraint("num_nonnulls(from_bfc_node_id, to_bfc_node_id) >= 1", name="ck_bnf_has_end"),
        CheckConstraint("flow_type IN ('SEQUENCE', 'CONDITIONAL', 'PARALLEL', 'HANDOFF')",
                        name="ck_bnf_flow_type"),
        CheckConstraint("condition_label IS NULL OR btrim(condition_label) <> ''",
                        name="ck_bnf_label_not_blank"),
        CheckConstraint("flow_type <> 'CONDITIONAL' OR condition_label IS NOT NULL",
                        name="ck_bnf_conditional_label"),
        CheckConstraint("seq_no IS NULL OR seq_no BETWEEN 1 AND 99", name="ck_bnf_seq"),
        Index("uq_bfc_node_flow_edge", "from_bfc_node_id", "to_bfc_node_id",
              func.lower(func.btrim(condition_label)), unique=True,
              postgresql_nulls_not_distinct=True, postgresql_where=text("is_active")),
        Index("ix_bnf_from", "from_bfc_node_id", "project_id"),
        Index("ix_bnf_to", "to_bfc_node_id", "project_id"),
        Index("ix_bnf_project", "project_id"),
    )

    def owning_project_id(self) -> int:
        return self.project_id


class ProcessTrigger(AuditMixin, Base):
    """A named time or event trigger in one project (D-49). Shared by both sets; no number series."""

    __tablename__ = "process_trigger"

    process_trigger_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("project.project_id"), nullable=False)
    trigger_name: Mapped[str] = mapped_column(String(200), nullable=False)
    trigger_kind: Mapped[str] = mapped_column(String(10), nullable=False)
    schedule_note: Mapped[str | None] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        UniqueConstraint("process_trigger_id", "project_id", name="uq_ptrg_project"),
        CheckConstraint("trigger_kind IN ('TIME', 'EVENT')", name="ck_ptrg_kind"),
        CheckConstraint("schedule_note IS NULL OR trigger_kind = 'TIME'", name="ck_ptrg_schedule_time_only"),
        CheckConstraint("btrim(trigger_name) <> ''", name="ck_ptrg_name_not_blank"),
        Index("uq_ptrg_name_live", "project_id", func.lower(func.btrim(trigger_name)), unique=True,
              postgresql_where=text("is_active")),
        Index("ix_ptrg_project", "project_id"),
    )

    def owning_project_id(self) -> int:
        return self.project_id


class BfcNodeTrigger(AuditMixin, Base):
    """This trigger starts this process (D-49). Step-owned (step_retire.OWNED_BY_STEP)."""

    __tablename__ = "bfc_node_trigger"

    bfc_node_trigger_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("project.project_id"), nullable=False)
    bfc_node_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    node_is_process: Mapped[bool | None] = _live(True)
    process_trigger_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    note: Mapped[str | None] = mapped_column(Text)

    trigger_row = relationship("ProcessTrigger", viewonly=True, lazy="joined",
                               primaryjoin="foreign(BfcNodeTrigger.process_trigger_id) == ProcessTrigger.process_trigger_id")
    node_row = relationship("BfcNode", viewonly=True,
                            primaryjoin="foreign(BfcNodeTrigger.bfc_node_id) == BfcNode.bfc_node_id")

    __table_args__ = (
        UniqueConstraint("bfc_node_id", "process_trigger_id", name="uq_bntr_grain"),
        *_process_node_fk("bntr"),
        ForeignKeyConstraint(["process_trigger_id", "project_id"],
                             ["process_trigger.process_trigger_id", "process_trigger.project_id"],
                             name="fk_bntr_trigger"),
        Index("ix_bntr_node", "bfc_node_id", "project_id"),
        Index("ix_bntr_trigger", "process_trigger_id", "project_id"),
        Index("ix_bntr_project", "project_id"),
    )

    def owning_project_id(self) -> int:
        return self.project_id


def _case_end(column: str, guard: str, name: str) -> tuple:
    return (ForeignKeyConstraint([column, "project_id", "bfc_set_code"],
                                 ["bfc_node.bfc_node_id", "bfc_node.project_id", "bfc_node.bfc_set_code"],
                                 name=f"fk_bncase_{name}_set", onupdate="NO ACTION"),
            ForeignKeyConstraint([column, "project_id", guard],
                                 ["bfc_node.bfc_node_id", "bfc_node.project_id", "bfc_node.is_process"],
                                 name=f"fk_bncase_{name}_process", onupdate="NO ACTION"))


class BfcNodeCase(AuditMixin, Base):
    """One answer to the question a process ends with, and the process it leads to; NULL = the work ends here (CS-1,
    CS-2). Both ends are in one chart. Written only by services/step_decision.py. Step-owned (step_retire.OWNED_BY_STEP)."""

    __tablename__ = "bfc_node_case"

    bfc_node_case_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("project.project_id"), nullable=False)
    bfc_node_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    node_is_process: Mapped[bool | None] = _live(True)
    bfc_set_code: Mapped[str] = mapped_column(String(10), nullable=False)
    seq_no: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    case_label: Mapped[str] = mapped_column(String(200), nullable=False)
    next_bfc_node_id: Mapped[int | None] = mapped_column(BigInteger)
    next_is_process: Mapped[bool | None] = _live(True)

    node_row = relationship("BfcNode", viewonly=True,
                            primaryjoin="foreign(BfcNodeCase.bfc_node_id) == BfcNode.bfc_node_id")
    next_row = relationship("BfcNode", viewonly=True,
                            primaryjoin="foreign(BfcNodeCase.next_bfc_node_id) == BfcNode.bfc_node_id")

    __table_args__ = (
        *_case_end("bfc_node_id", "node_is_process", "node"),
        *_case_end("next_bfc_node_id", "next_is_process", "next"),
        CheckConstraint("next_bfc_node_id <> bfc_node_id", name="ck_bncase_not_itself"),
        CheckConstraint("btrim(case_label) <> ''", name="ck_bncase_label_not_blank"),
        CheckConstraint("seq_no BETWEEN 1 AND 99", name="ck_bncase_seq"),
        Index("uq_bncase_label_live", "bfc_node_id", func.lower(func.btrim(case_label)), unique=True,
              postgresql_where=text("is_active")),
        Index("ix_bncase_node", "bfc_node_id", "project_id"),
        Index("ix_bncase_next", "next_bfc_node_id", "project_id"),
        Index("ix_bncase_project", "project_id"),
    )

    def owning_project_id(self) -> int:
        return self.project_id
