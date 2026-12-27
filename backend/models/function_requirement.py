from sqlalchemy import (
    BigInteger, CheckConstraint, Computed, ForeignKey, ForeignKeyConstraint, Identity, Index, Numeric,
    String, Text, UniqueConstraint, text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from models.base import AuditMixin, Base
from models.bfc import _live


class FunctionRequirement(AuditMixin, Base):
    __tablename__ = "function_requirement"

    fr_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("project.project_id"), nullable=False)
    fr_number: Mapped[str] = mapped_column(String(20), nullable=False)
    fr_name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    solution_id: Mapped[int | None] = mapped_column(BigInteger)
    fr_type_code_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    fr_type_category: Mapped[str] = mapped_column(String(40), Computed("'FR_TYPE'", persisted=True))
    fr_type_behaviour: Mapped[str] = mapped_column(String(20), nullable=False)
    complexity_code_id: Mapped[int | None] = mapped_column(BigInteger)
    complexity_category: Mapped[str] = mapped_column(String(40), Computed("'FR_COMPLEXITY'", persisted=True))
    effort_days = mapped_column(Numeric(7, 2))
    fulfilment_status_code_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    fulfilment_status_category: Mapped[str] = mapped_column(
        String(40), Computed("'FR_FULFILMENT_STATUS'", persisted=True))
    acceptance_note: Mapped[str | None] = mapped_column(Text)
    application_id: Mapped[int | None] = mapped_column(BigInteger)
    application_live: Mapped[bool | None] = _live(True)

    fr_type_code_row = relationship("CodeMaster", viewonly=True, lazy="joined",
                                    primaryjoin="foreign(FunctionRequirement.fr_type_code_id) == CodeMaster.code_id")
    complexity_code_row = relationship("CodeMaster", viewonly=True, lazy="joined",
                                       primaryjoin="foreign(FunctionRequirement.complexity_code_id) == CodeMaster.code_id")
    fulfilment_code_row = relationship("CodeMaster", viewonly=True, lazy="joined",
                                       primaryjoin="foreign(FunctionRequirement.fulfilment_status_code_id) == CodeMaster.code_id")
    solution_row = relationship("Solution", viewonly=True,
                                primaryjoin="foreign(FunctionRequirement.solution_id) == Solution.solution_id")
    application_row = relationship("Application", viewonly=True,
                                   primaryjoin="foreign(FunctionRequirement.application_id) == Application.application_id")

    @property
    def fr_type_code(self) -> str | None:
        return self.fr_type_code_row.code if self.fr_type_code_row is not None else None

    @property
    def complexity_code(self) -> str | None:
        return self.complexity_code_row.code if self.complexity_code_row is not None else None

    @property
    def fulfilment_status_code(self) -> str | None:
        return self.fulfilment_code_row.code if self.fulfilment_code_row is not None else None

    __table_args__ = (
        UniqueConstraint("project_id", "fr_number", name="uq_fr_number"),
        UniqueConstraint("fr_id", "project_id", name="uq_fr_project"),
        UniqueConstraint("fr_id", "project_id", "fr_type_behaviour", name="uq_fr_behaviour_target"),
        ForeignKeyConstraint(["solution_id", "project_id"], ["solution.solution_id", "solution.project_id"],
                             name="fk_fr_solution"),
        ForeignKeyConstraint(["application_id", "project_id"],
                             ["application.application_id", "application.project_id"], name="fk_fr_application"),
        ForeignKeyConstraint(["application_id", "project_id", "application_live"],
                             ["application.application_id", "application.project_id", "application.is_active"],
                             name="fk_fr_application_live", onupdate="NO ACTION"),
        ForeignKeyConstraint(["fr_type_code_id", "fr_type_category", "fr_type_behaviour"],
                             ["code_master.code_id", "code_master.category", "code_master.behaviour_code"],
                             name="fk_fr_type_code", onupdate="NO ACTION"),
        ForeignKeyConstraint(["complexity_code_id", "complexity_category"],
                             ["code_master.code_id", "code_master.category"],
                             name="fk_fr_complexity_code", onupdate="NO ACTION"),
        ForeignKeyConstraint(["fulfilment_status_code_id", "fulfilment_status_category"],
                             ["code_master.code_id", "code_master.category"],
                             name="fk_fr_fulfilment_code", onupdate="NO ACTION"),
        CheckConstraint("btrim(fr_name) <> ''", name="ck_fr_name_not_blank"),
        CheckConstraint("(complexity_code_id IS NULL) = (effort_days IS NULL)", name="ck_fr_effort_with_complexity"),
        CheckConstraint("effort_days IS NULL OR effort_days >= 0", name="ck_fr_effort_nonneg"),
        CheckConstraint("application_id IS NULL OR fr_type_behaviour <> 'INTERFACE'",
                        name="ck_fr_interface_no_application"),
        Index("ix_fr_application", "application_id", "project_id"),
        Index("ix_fr_solution", "solution_id", "project_id"),
        # Named before slice 10b: this is the "unassigned" view (no solution), not the control rule fr_unlinked (no BR).
        Index("ix_fr_unlinked", "project_id", postgresql_where=text("solution_id IS NULL AND is_active")),
        Index("ix_fr_behaviour", "project_id", "fr_type_behaviour", postgresql_where=text("is_active")),
        Index("ix_fr_type", "fr_type_code_id"),
        Index("ix_fr_complexity", "complexity_code_id"),
        Index("ix_fr_fulfilment", "fulfilment_status_code_id"),
    )

    def owning_project_id(self) -> int:
        return self.project_id


class FrInterface(AuditMixin, Base):
    __tablename__ = "fr_interface"

    fr_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("project.project_id"), nullable=False)
    fr_type_behaviour: Mapped[str | None] = mapped_column(
        String(20), Computed("CASE WHEN is_active THEN 'INTERFACE' END", persisted=True))
    source_application_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    target_application_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    pattern_code_id: Mapped[int | None] = mapped_column(BigInteger)
    pattern_category: Mapped[str] = mapped_column(String(40), Computed("'INTERFACE_PATTERN'", persisted=True))
    method_code_id: Mapped[int | None] = mapped_column(BigInteger)
    method_category: Mapped[str] = mapped_column(String(40), Computed("'INTERFACE_METHOD'", persisted=True))
    frequency_code_id: Mapped[int | None] = mapped_column(BigInteger)
    frequency_category: Mapped[str] = mapped_column(String(40), Computed("'INTERFACE_FREQUENCY'", persisted=True))
    volume_note: Mapped[str | None] = mapped_column(Text)

    fr_row = relationship("FunctionRequirement", viewonly=True,
                          primaryjoin="foreign(FrInterface.fr_id) == FunctionRequirement.fr_id")
    source_row = relationship("Application", viewonly=True,
                              primaryjoin="foreign(FrInterface.source_application_id) == Application.application_id")
    target_row = relationship("Application", viewonly=True,
                              primaryjoin="foreign(FrInterface.target_application_id) == Application.application_id")
    pattern_code_row = relationship("CodeMaster", viewonly=True, lazy="joined",
                                    primaryjoin="foreign(FrInterface.pattern_code_id) == CodeMaster.code_id")
    method_code_row = relationship("CodeMaster", viewonly=True, lazy="joined",
                                   primaryjoin="foreign(FrInterface.method_code_id) == CodeMaster.code_id")
    frequency_code_row = relationship("CodeMaster", viewonly=True, lazy="joined",
                                      primaryjoin="foreign(FrInterface.frequency_code_id) == CodeMaster.code_id")

    @property
    def pattern_code(self) -> str | None:
        return self.pattern_code_row.code if self.pattern_code_row is not None else None

    @property
    def method_code(self) -> str | None:
        return self.method_code_row.code if self.method_code_row is not None else None

    @property
    def frequency_code(self) -> str | None:
        return self.frequency_code_row.code if self.frequency_code_row is not None else None

    __table_args__ = (
        UniqueConstraint("fr_id", "project_id", name="uq_fri_project"),
        UniqueConstraint("fr_id", "project_id", "is_active", name="uq_fri_live_target"),
        ForeignKeyConstraint(["fr_id", "project_id"], ["function_requirement.fr_id", "function_requirement.project_id"],
                             name="fk_fri_fr"),
        ForeignKeyConstraint(["fr_id", "project_id", "fr_type_behaviour"],
                             ["function_requirement.fr_id", "function_requirement.project_id",
                              "function_requirement.fr_type_behaviour"], name="fk_fri_fr_behaviour", onupdate="NO ACTION"),
        ForeignKeyConstraint(["source_application_id", "project_id"],
                             ["application.application_id", "application.project_id"], name="fk_fri_source"),
        ForeignKeyConstraint(["target_application_id", "project_id"],
                             ["application.application_id", "application.project_id"], name="fk_fri_target"),
        ForeignKeyConstraint(["pattern_code_id", "pattern_category"], ["code_master.code_id", "code_master.category"],
                             name="fk_fri_pattern_code", onupdate="NO ACTION"),
        ForeignKeyConstraint(["method_code_id", "method_category"], ["code_master.code_id", "code_master.category"],
                             name="fk_fri_method_code", onupdate="NO ACTION"),
        ForeignKeyConstraint(["frequency_code_id", "frequency_category"], ["code_master.code_id", "code_master.category"],
                             name="fk_fri_frequency_code", onupdate="NO ACTION"),
        CheckConstraint("source_application_id <> target_application_id", name="ck_fri_endpoints_distinct"),
        Index("ix_fri_pair", "project_id", "source_application_id", "target_application_id"),
        Index("ix_fri_target", "target_application_id", "project_id"),
        Index("ix_fri_pattern", "pattern_code_id"),
        Index("ix_fri_method", "method_code_id"),
        Index("ix_fri_frequency", "frequency_code_id"),
    )

    def owning_project_id(self) -> int:
        return self.project_id


class FrInterfaceDataEntity(AuditMixin, Base):
    __tablename__ = "fr_interface_data_entity"

    fr_interface_data_entity_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("project.project_id"), nullable=False)
    fr_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    data_entity_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    interface_is_active: Mapped[bool | None] = _live(True)
    note: Mapped[str | None] = mapped_column(Text)

    entity_row = relationship("DataEntity", viewonly=True,
                              primaryjoin="foreign(FrInterfaceDataEntity.data_entity_id) == DataEntity.data_entity_id")
    interface_row = relationship("FrInterface", viewonly=True,
                                 primaryjoin="foreign(FrInterfaceDataEntity.fr_id) == FrInterface.fr_id")

    __table_args__ = (
        UniqueConstraint("fr_id", "data_entity_id", name="uq_fide_grain"),
        ForeignKeyConstraint(["fr_id", "project_id"], ["fr_interface.fr_id", "fr_interface.project_id"],
                             name="fk_fide_interface"),
        ForeignKeyConstraint(["fr_id", "project_id", "interface_is_active"],
                             ["fr_interface.fr_id", "fr_interface.project_id", "fr_interface.is_active"],
                             name="fk_fide_interface_live", onupdate="NO ACTION"),
        ForeignKeyConstraint(["data_entity_id", "project_id"], ["data_entity.data_entity_id", "data_entity.project_id"],
                             name="fk_fide_de"),
        Index("ix_fide_de", "data_entity_id", "project_id"),
        Index("ix_fide_project", "project_id"),
    )

    def owning_project_id(self) -> int:
        return self.project_id


class BrFunctionRequirement(AuditMixin, Base):
    __tablename__ = "br_function_requirement"

    br_function_requirement_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("project.project_id"), nullable=False)
    br_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    fr_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    coverage_note: Mapped[str | None] = mapped_column(Text)

    br_row = relationship("BusinessRequirement", viewonly=True,
                          primaryjoin="foreign(BrFunctionRequirement.br_id) == BusinessRequirement.br_id")
    fr_row = relationship("FunctionRequirement", viewonly=True,
                          primaryjoin="foreign(BrFunctionRequirement.fr_id) == FunctionRequirement.fr_id")

    __table_args__ = (
        UniqueConstraint("br_id", "fr_id", name="uq_brfr_grain"),
        ForeignKeyConstraint(["br_id", "project_id"],
                             ["business_requirement.br_id", "business_requirement.project_id"], name="fk_brfr_br"),
        ForeignKeyConstraint(["fr_id", "project_id"],
                             ["function_requirement.fr_id", "function_requirement.project_id"], name="fk_brfr_fr"),
        Index("ix_brfr_fr", "fr_id", "project_id"),
        Index("ix_brfr_project", "project_id"),
    )

    def owning_project_id(self) -> int:
        return self.project_id
