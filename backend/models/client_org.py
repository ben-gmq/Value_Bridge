from sqlalchemy import (
    BigInteger, CheckConstraint, Computed, ForeignKey, ForeignKeyConstraint, Identity, Index,
    Integer, SmallInteger, String, Text, UniqueConstraint, func, text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from models.base import AuditMixin, Base


class OrgUnit(AuditMixin, Base):
    __tablename__ = "org_unit"

    org_unit_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("project.project_id"), nullable=False)
    parent_org_unit_id: Mapped[int | None] = mapped_column(BigInteger)
    level_no: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    level_code_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    level_category: Mapped[str] = mapped_column(String(40), Computed("'ORG_UNIT_LEVEL'", persisted=True))
    org_unit_code: Mapped[str] = mapped_column(String(30), nullable=False)
    org_unit_name: Mapped[str] = mapped_column(String(200), nullable=False)
    seq_no: Mapped[int] = mapped_column(Integer, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)

    level_code_row = relationship("CodeMaster", viewonly=True, lazy="joined",
                            primaryjoin="foreign(OrgUnit.level_code_id) == CodeMaster.code_id")

    @property
    def level_code(self) -> str | None:
        return self.level_code_row.code if self.level_code_row is not None else None

    __table_args__ = (
        UniqueConstraint("org_unit_id", "project_id", name="uq_org_unit_project"),
        ForeignKeyConstraint(["parent_org_unit_id", "project_id"],
                             ["org_unit.org_unit_id", "org_unit.project_id"], name="fk_org_unit_parent"),
        ForeignKeyConstraint(["level_code_id", "level_category"],
                             ["code_master.code_id", "code_master.category"],
                             name="fk_org_unit_level_code", onupdate="NO ACTION"),
        CheckConstraint("level_no BETWEEN 1 AND 3", name="ck_org_unit_level"),
        CheckConstraint("(level_no = 1) = (parent_org_unit_id IS NULL)", name="ck_org_unit_root"),
        CheckConstraint("seq_no <> 0 AND seq_no BETWEEN -99 AND 99", name="ck_org_unit_seq"),
        Index("uq_org_unit_sibling_seq", "project_id", "parent_org_unit_id", "seq_no", unique=True,
              postgresql_nulls_not_distinct=True, postgresql_where=text("is_active")),
        Index("uq_org_unit_code_live", "project_id", func.lower(func.btrim(org_unit_code)),
              unique=True, postgresql_where=text("is_active")),
        Index("ix_org_unit_project", "project_id"),
        Index("ix_org_unit_parent", "parent_org_unit_id", "project_id"),
        Index("ix_org_unit_level_code", "level_code_id"),
    )

    def owning_project_id(self) -> int:
        return self.project_id


class OrgRole(AuditMixin, Base):
    __tablename__ = "org_role"

    org_role_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("project.project_id"), nullable=False)
    org_unit_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    org_role_code: Mapped[str] = mapped_column(String(30), nullable=False)
    org_role_name: Mapped[str] = mapped_column(String(200), nullable=False)
    responsibility_desc: Mapped[str | None] = mapped_column(Text)
    headcount: Mapped[int | None] = mapped_column(Integer)

    __table_args__ = (
        UniqueConstraint("org_role_id", "project_id", name="uq_org_role_project"),
        ForeignKeyConstraint(["org_unit_id", "project_id"],
                             ["org_unit.org_unit_id", "org_unit.project_id"], name="fk_org_role_unit"),
        CheckConstraint("headcount IS NULL OR headcount >= 0", name="ck_org_role_headcount"),
        Index("uq_org_role_code_live", "project_id", func.lower(func.btrim(org_role_code)),
              unique=True, postgresql_where=text("is_active")),
        Index("ix_org_role_project", "project_id"),
        Index("ix_org_role_unit", "org_unit_id", "project_id"),
    )

    def owning_project_id(self) -> int:
        return self.project_id
