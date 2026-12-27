from sqlalchemy import (
    CHAR, BigInteger, Boolean, CheckConstraint, Computed, ForeignKey, ForeignKeyConstraint,
    Identity, Index, SmallInteger, String, Text, UniqueConstraint, text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from models.base import AuditMixin, Base


class BusinessRequirement(AuditMixin, Base):
    __tablename__ = "business_requirement"

    br_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("project.project_id"), nullable=False)
    bfc_node_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    node_is_process: Mapped[bool | None] = mapped_column(
        Boolean, Computed("CASE WHEN is_active THEN TRUE END", persisted=True))
    br_number: Mapped[str] = mapped_column(String(20), nullable=False)
    br_statement: Mapped[str | None] = mapped_column(Text)
    business_logic: Mapped[str | None] = mapped_column(Text)
    output_expectation: Mapped[str | None] = mapped_column(Text)
    status_code_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status_category: Mapped[str] = mapped_column(String(40), Computed("'BR_STATUS'", persisted=True))
    no_system_needed: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    node_bfc_set: Mapped[str] = mapped_column(String(10), Computed("'TO_BE'", persisted=True))

    status_code_row = relationship("CodeMaster", viewonly=True, lazy="joined",
                            primaryjoin="foreign(BusinessRequirement.status_code_id) == CodeMaster.code_id")

    @property
    def status_code(self) -> str | None:
        return self.status_code_row.code if self.status_code_row is not None else None

    @property
    def is_agreed(self) -> bool:
        return self.status_code_row is not None and self.status_code_row.behaviour_code == "AGREED"

    __table_args__ = (
        UniqueConstraint("project_id", "br_number", name="uq_br_number"),
        UniqueConstraint("br_id", "project_id", name="uq_br_project"),
        UniqueConstraint("br_id", "project_id", "bfc_node_id", name="uq_br_node_carrier"),
        UniqueConstraint("br_id", "project_id", "is_active", name="uq_br_live_target"),
        UniqueConstraint("br_id", "project_id", "no_system_needed", name="uq_br_no_system_target"),
        ForeignKeyConstraint(["bfc_node_id", "project_id"],
                             ["bfc_node.bfc_node_id", "bfc_node.project_id"], name="fk_br_node"),
        ForeignKeyConstraint(["bfc_node_id", "project_id", "node_is_process"],
                             ["bfc_node.bfc_node_id", "bfc_node.project_id", "bfc_node.is_process"],
                             name="fk_br_node_process", onupdate="NO ACTION"),
        ForeignKeyConstraint(["status_code_id", "status_category"],
                             ["code_master.code_id", "code_master.category"],
                             name="fk_br_status_code", onupdate="NO ACTION"),
        ForeignKeyConstraint(["bfc_node_id", "project_id", "node_bfc_set"],
                             ["bfc_node.bfc_node_id", "bfc_node.project_id", "bfc_node.bfc_set_code"],
                             name="fk_br_node_to_be", onupdate="NO ACTION"),
        Index("uq_br_one_per_node", "bfc_node_id", unique=True, postgresql_where=text("is_active")),
        Index("ix_br_node", "bfc_node_id", "project_id"),
        Index("ix_br_status", "status_code_id"),
    )

    def owning_project_id(self) -> int:
        return self.project_id


class BrDataEntity(AuditMixin, Base):
    __tablename__ = "br_data_entity"

    br_data_entity_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("project.project_id"), nullable=False)
    br_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    bfc_node_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    data_entity_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    crud_code: Mapped[str] = mapped_column(CHAR(1), nullable=False)
    direction: Mapped[str] = mapped_column(
        CHAR(1), Computed("CASE WHEN crud_code = 'R' THEN 'I' ELSE 'O' END", persisted=True))
    io_is_active: Mapped[bool | None] = mapped_column(
        Boolean, Computed("CASE WHEN is_active THEN TRUE END", persisted=True))
    usage_note: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        UniqueConstraint("br_id", "data_entity_id", "crud_code", name="uq_brde_grain"),
        UniqueConstraint("br_id", "data_entity_id", "crud_code", "io_is_active", name="uq_brde_live_licence"),
        ForeignKeyConstraint(["br_id", "project_id", "bfc_node_id"],
                             ["business_requirement.br_id", "business_requirement.project_id",
                              "business_requirement.bfc_node_id"], name="fk_brde_br"),
        ForeignKeyConstraint(["data_entity_id", "project_id"],
                             ["data_entity.data_entity_id", "data_entity.project_id"], name="fk_brde_de"),
        ForeignKeyConstraint(["bfc_node_id", "data_entity_id", "direction", "io_is_active"],
                             ["bfc_node_data_entity.bfc_node_id", "bfc_node_data_entity.data_entity_id",
                              "bfc_node_data_entity.direction", "bfc_node_data_entity.is_active"],
                             name="fk_brde_io_licence", onupdate="NO ACTION"),
        CheckConstraint("crud_code IN ('C', 'R', 'U', 'D')", name="ck_brde_crud"),
        Index("ix_brde_de", "data_entity_id"),
        Index("ix_brde_io", "bfc_node_id", "data_entity_id", "direction"),
        Index("ix_brde_project", "project_id"),
    )

    def owning_project_id(self) -> int:
        return self.project_id


class BrDataField(AuditMixin, Base):
    __tablename__ = "br_data_field"

    br_data_field_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("project.project_id"), nullable=False)
    br_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    data_entity_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    crud_code: Mapped[str] = mapped_column(CHAR(1), nullable=False)
    brde_is_active: Mapped[bool | None] = mapped_column(
        Boolean, Computed("CASE WHEN is_active THEN TRUE END", persisted=True))
    data_field_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    usage_note: Mapped[str | None] = mapped_column(Text)

    br_row = relationship("BusinessRequirement", viewonly=True, lazy="joined",
                          primaryjoin="foreign(BrDataField.br_id) == BusinessRequirement.br_id")
    field_row = relationship("DataField", viewonly=True, lazy="joined",
                             primaryjoin="foreign(BrDataField.data_field_id) == DataField.data_field_id")

    __table_args__ = (
        UniqueConstraint("br_id", "data_field_id", "crud_code", name="uq_brdf_grain"),
        ForeignKeyConstraint(["br_id", "project_id"],
                             ["business_requirement.br_id", "business_requirement.project_id"], name="fk_brdf_br"),
        ForeignKeyConstraint(["br_id", "data_entity_id", "crud_code", "brde_is_active"],
                             ["br_data_entity.br_id", "br_data_entity.data_entity_id", "br_data_entity.crud_code",
                              "br_data_entity.io_is_active"], name="fk_brdf_licence", onupdate="NO ACTION"),
        ForeignKeyConstraint(["data_field_id", "data_entity_id"],
                             ["data_field.data_field_id", "data_field.data_entity_id"], name="fk_brdf_field"),
        CheckConstraint("crud_code IN ('C', 'R', 'U')", name="ck_brdf_crud"),
        Index("ix_brdf_field", "data_field_id"),
        Index("ix_brdf_project", "project_id"),
    )

    def owning_project_id(self) -> int:
        return self.project_id


class BrSystemFlow(AuditMixin, Base):
    __tablename__ = "br_system_flow"

    br_system_flow_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("project.project_id"), nullable=False)
    br_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    data_entity_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    source_application_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    target_application_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    flow_note: Mapped[str | None] = mapped_column(Text)

    br_row = relationship("BusinessRequirement", viewonly=True, lazy="joined",
                          primaryjoin="foreign(BrSystemFlow.br_id) == BusinessRequirement.br_id")
    entity_row = relationship("DataEntity", viewonly=True, lazy="joined",
                              primaryjoin="foreign(BrSystemFlow.data_entity_id) == DataEntity.data_entity_id")
    source_row = relationship("Application", viewonly=True, lazy="joined",
                              primaryjoin="foreign(BrSystemFlow.source_application_id) == Application.application_id")
    target_row = relationship("Application", viewonly=True, lazy="joined",
                              primaryjoin="foreign(BrSystemFlow.target_application_id) == Application.application_id")

    __table_args__ = (
        UniqueConstraint("br_id", "data_entity_id", "source_application_id", "target_application_id",
                         name="uq_brsf_grain"),
        ForeignKeyConstraint(["br_id", "project_id"],
                             ["business_requirement.br_id", "business_requirement.project_id"], name="fk_brsf_br"),
        ForeignKeyConstraint(["data_entity_id", "project_id"],
                             ["data_entity.data_entity_id", "data_entity.project_id"], name="fk_brsf_de"),
        ForeignKeyConstraint(["source_application_id", "project_id"],
                             ["application.application_id", "application.project_id"], name="fk_brsf_source"),
        ForeignKeyConstraint(["target_application_id", "project_id"],
                             ["application.application_id", "application.project_id"], name="fk_brsf_target"),
        CheckConstraint("source_application_id <> target_application_id", name="ck_brsf_endpoints_distinct"),
        Index("ix_brsf_de", "data_entity_id"),
        Index("ix_brsf_source", "source_application_id"),
        Index("ix_brsf_target", "target_application_id"),
        Index("ix_brsf_project", "project_id"),
    )

    def owning_project_id(self) -> int:
        return self.project_id


class BrApplication(AuditMixin, Base):
    __tablename__ = "br_application"

    br_application_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("project.project_id"), nullable=False)
    br_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    application_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    fit_code_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    fit_category: Mapped[str] = mapped_column(String(40), Computed("'BR_SYSTEM_FIT'", persisted=True))
    fit_behaviour: Mapped[str] = mapped_column(String(20), nullable=False)
    fit_reason: Mapped[str | None] = mapped_column(Text)
    link_live: Mapped[bool | None] = mapped_column(
        Boolean, Computed("CASE WHEN is_active THEN TRUE END", persisted=True))
    br_needs_system: Mapped[bool | None] = mapped_column(
        Boolean, Computed("CASE WHEN is_active AND fit_behaviour <> 'NOT_USED' THEN FALSE END", persisted=True))

    br_row = relationship("BusinessRequirement", viewonly=True, lazy="joined",
                          primaryjoin="foreign(BrApplication.br_id) == BusinessRequirement.br_id")
    application_row = relationship("Application", viewonly=True, lazy="joined",
                                   primaryjoin="foreign(BrApplication.application_id) == Application.application_id")
    fit_code_row = relationship("CodeMaster", viewonly=True, lazy="joined",
                                primaryjoin="foreign(BrApplication.fit_code_id) == CodeMaster.code_id")

    @property
    def fit_code(self) -> str | None:
        return self.fit_code_row.code if self.fit_code_row is not None else None

    __table_args__ = (
        UniqueConstraint("br_id", "application_id", name="uq_brapp_grain"),
        ForeignKeyConstraint(["br_id", "project_id"],
                             ["business_requirement.br_id", "business_requirement.project_id"], name="fk_brapp_br"),
        ForeignKeyConstraint(["application_id", "project_id"],
                             ["application.application_id", "application.project_id"], name="fk_brapp_application"),
        ForeignKeyConstraint(["br_id", "project_id", "link_live"],
                             ["business_requirement.br_id", "business_requirement.project_id",
                              "business_requirement.is_active"], name="fk_brapp_br_live", onupdate="NO ACTION"),
        ForeignKeyConstraint(["application_id", "project_id", "link_live"],
                             ["application.application_id", "application.project_id", "application.is_active"],
                             name="fk_brapp_application_live", onupdate="NO ACTION"),
        ForeignKeyConstraint(["br_id", "project_id", "br_needs_system"],
                             ["business_requirement.br_id", "business_requirement.project_id",
                              "business_requirement.no_system_needed"], name="fk_brapp_br_needs_system",
                             onupdate="NO ACTION"),
        ForeignKeyConstraint(["fit_code_id", "fit_category", "fit_behaviour"],
                             ["code_master.code_id", "code_master.category", "code_master.behaviour_code"],
                             name="fk_brapp_fit", onupdate="NO ACTION"),
        CheckConstraint("fit_reason IS NULL OR btrim(fit_reason) <> ''", name="ck_brapp_reason_not_blank"),
        CheckConstraint("fit_behaviour <> 'NOT_USED' OR fit_reason IS NOT NULL", name="ck_brapp_not_used_reason"),
        Index("ix_brapp_application", "application_id", "project_id"),
        Index("ix_brapp_project", "project_id"),
        Index("ix_brapp_fit", "fit_code_id"),
    )

    def owning_project_id(self) -> int:
        return self.project_id


class BrRequirementLine(AuditMixin, Base):
    __tablename__ = "br_requirement_line"

    br_requirement_line_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("project.project_id"), nullable=False)
    br_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    line_no: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    seq_no: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    line_kind_code_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    line_kind_category: Mapped[str] = mapped_column(String(40), Computed("'BR_LINE_KIND'", persisted=True))
    priority_code_id: Mapped[int | None] = mapped_column(BigInteger)
    priority_category: Mapped[str] = mapped_column(String(40), Computed("'BR_PRIORITY'", persisted=True))
    line_text: Mapped[str] = mapped_column(Text, nullable=False)

    br_row = relationship("BusinessRequirement", viewonly=True, lazy="joined",
                          primaryjoin="foreign(BrRequirementLine.br_id) == BusinessRequirement.br_id")
    line_kind_row = relationship("CodeMaster", viewonly=True, lazy="joined",
                                 primaryjoin="foreign(BrRequirementLine.line_kind_code_id) == CodeMaster.code_id")
    priority_row = relationship("CodeMaster", viewonly=True, lazy="joined",
                                primaryjoin="foreign(BrRequirementLine.priority_code_id) == CodeMaster.code_id")

    @property
    def line_kind_code(self) -> str | None:
        return self.line_kind_row.code if self.line_kind_row is not None else None

    @property
    def priority_code(self) -> str | None:
        return self.priority_row.code if self.priority_row is not None else None

    @property
    def line_label(self) -> str:
        return f"{self.br_row.br_number}.{self.line_no}"

    __table_args__ = (
        UniqueConstraint("br_id", "line_no", name="uq_brl_line_no"),
        ForeignKeyConstraint(["br_id", "project_id"],
                             ["business_requirement.br_id", "business_requirement.project_id"], name="fk_brl_br"),
        ForeignKeyConstraint(["line_kind_code_id", "line_kind_category"],
                             ["code_master.code_id", "code_master.category"], name="fk_brl_kind",
                             onupdate="NO ACTION"),
        ForeignKeyConstraint(["priority_code_id", "priority_category"],
                             ["code_master.code_id", "code_master.category"], name="fk_brl_priority",
                             onupdate="NO ACTION"),
        CheckConstraint("line_no >= 1", name="ck_brl_line_no"),
        CheckConstraint("btrim(line_text) <> ''", name="ck_brl_text"),
        Index("uq_brl_seq_live", "br_id", "seq_no", unique=True, postgresql_where=text("is_active")),
        Index("ix_brl_project", "project_id"),
        Index("ix_brl_kind", "line_kind_code_id"),
        Index("ix_brl_priority", "priority_code_id"),
    )

    def owning_project_id(self) -> int:
        return self.project_id


class BrOrgRole(AuditMixin, Base):
    __tablename__ = "br_org_role"

    br_org_role_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("project.project_id"), nullable=False)
    br_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    org_role_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    raci_code_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    raci_category: Mapped[str] = mapped_column(String(40), Computed("'RACI_TYPE'", persisted=True))
    raci_behaviour: Mapped[str] = mapped_column(String(20), nullable=False)

    raci_code_row = relationship("CodeMaster", viewonly=True, lazy="joined",
                            primaryjoin="foreign(BrOrgRole.raci_code_id) == CodeMaster.code_id")

    @property
    def raci_code(self) -> str | None:
        return self.raci_code_row.code if self.raci_code_row is not None else None

    __table_args__ = (
        UniqueConstraint("br_id", "org_role_id", "raci_code_id", name="uq_bror_grain"),
        ForeignKeyConstraint(["br_id", "project_id"],
                             ["business_requirement.br_id", "business_requirement.project_id"],
                             name="fk_bror_br"),
        ForeignKeyConstraint(["org_role_id", "project_id"],
                             ["org_role.org_role_id", "org_role.project_id"], name="fk_bror_role"),
        ForeignKeyConstraint(["raci_code_id", "raci_category", "raci_behaviour"],
                             ["code_master.code_id", "code_master.category", "code_master.behaviour_code"],
                             name="fk_bror_raci", onupdate="NO ACTION"),
        Index("uq_bror_one_accountable", "br_id", unique=True,
              postgresql_where=text("is_active AND raci_behaviour = 'ACCOUNTABLE'")),
        Index("ix_bror_role", "org_role_id", "project_id"),
        Index("ix_bror_raci", "raci_code_id"),
        Index("ix_bror_project", "project_id"),
    )

    def owning_project_id(self) -> int:
        return self.project_id
