from datetime import datetime

from sqlalchemy import (
    ARRAY, BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, Identity, Index, Integer, SmallInteger, String, Text,
    UniqueConstraint, func,
)
from sqlalchemy.orm import Mapped, mapped_column

from models.base import AuditMixin, Base

FR_BEHAVIOURS = ("FORM", "INTERFACE", "REPORT", "BATCH", "OTHER")
RACI_BEHAVIOURS = ("RESPONSIBLE", "ACCOUNTABLE", "CONSULTED", "INFORMED", "SUPPORT", "OTHER")
ISSUE_STATUS_BEHAVIOURS = ("OPEN", "CLOSED")
PROJECT_STATUS_BEHAVIOURS = ("OPEN", "CLOSED")
RISK_WEIGHTS = ("W1", "W2", "W3", "W4", "W5")
RISK_STATUS_BEHAVIOURS = ("OPEN", "CLOSED", "MATERIALISED")
RISK_WEIGHT_CATEGORIES = ("RISK_PROBABILITY", "RISK_IMPACT")
BENEFIT_STATUS_BEHAVIOURS = ("LIVE", "ABANDONED")
CR_STATUS_BEHAVIOURS = ("OPEN", "PRICED", "DEFERRED", "APPROVED", "REJECTED")
SOLUTION_STATUS_BEHAVIOURS = ("ANSWER", "NOT_AN_ANSWER")
BR_STATUS_BEHAVIOURS = ("OPEN", "AGREED")
INTERFACE_PATTERN_BEHAVIOURS = ("ONE_WAY", "TWO_WAY")
BR_SYSTEM_FIT_BEHAVIOURS = ("NOT_JUDGED", "FIT", "GAP", "NOT_USED")
SEQUENCE_CODES = ("DE", "BR", "FR", "ISSUE", "SOL", "BEN", "RSK", "CR", "DEC", "EXT")


def _in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in values)


class CodeMaster(AuditMixin, Base):
    __tablename__ = "code_master"

    code_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    project_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("project.project_id", use_alter=True, name="fk_code_master_project")
    )
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    label: Mapped[str] = mapped_column(String(200), nullable=False)
    behaviour_code: Mapped[str | None] = mapped_column(String(20))
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    is_system: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    created_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("app_user.app_user_id"))

    __table_args__ = (
        Index("uq_code_master_scope", "project_id", "category", "code", unique=True,
              postgresql_nulls_not_distinct=True),
        CheckConstraint(
            "(category IN ('FR_TYPE','RACI_TYPE','ISSUE_STATUS','PROJECT_STATUS','RISK_PROBABILITY','RISK_IMPACT',"
            "'RISK_STATUS','BENEFIT_STATUS','CR_STATUS','SOLUTION_STATUS','BR_STATUS','INTERFACE_PATTERN',"
            "'BR_SYSTEM_FIT')) "
            "= (behaviour_code IS NOT NULL)",
            name="ck_code_behaviour_present"),
        CheckConstraint(f"category NOT IN ({_in(RISK_WEIGHT_CATEGORIES)}) OR behaviour_code IN ({_in(RISK_WEIGHTS)})",
                        name="ck_code_risk_weight_behaviour"),
        CheckConstraint(f"category <> 'RISK_STATUS' OR behaviour_code IN ({_in(RISK_STATUS_BEHAVIOURS)})",
                        name="ck_code_risk_status_behaviour"),
        CheckConstraint(f"category <> 'FR_TYPE' OR behaviour_code IN ({_in(FR_BEHAVIOURS)})",
                        name="ck_code_fr_behaviour"),
        CheckConstraint(f"category <> 'RACI_TYPE' OR behaviour_code IN ({_in(RACI_BEHAVIOURS)})",
                        name="ck_code_raci_behaviour"),
        CheckConstraint(f"category <> 'ISSUE_STATUS' OR behaviour_code IN ({_in(ISSUE_STATUS_BEHAVIOURS)})",
                        name="ck_code_issue_status_behaviour"),
        CheckConstraint(f"category <> 'PROJECT_STATUS' OR behaviour_code IN ({_in(PROJECT_STATUS_BEHAVIOURS)})",
                        name="ck_code_project_status_behaviour"),
        CheckConstraint(f"category <> 'BENEFIT_STATUS' OR behaviour_code IN ({_in(BENEFIT_STATUS_BEHAVIOURS)})",
                        name="ck_code_benefit_status_behaviour"),
        CheckConstraint(f"category <> 'CR_STATUS' OR behaviour_code IN ({_in(CR_STATUS_BEHAVIOURS)})",
                        name="ck_code_cr_status_behaviour"),
        CheckConstraint(f"category <> 'SOLUTION_STATUS' OR behaviour_code IN ({_in(SOLUTION_STATUS_BEHAVIOURS)})",
                        name="ck_code_solution_status_behaviour"),
        CheckConstraint(f"category <> 'BR_STATUS' OR behaviour_code IN ({_in(BR_STATUS_BEHAVIOURS)})",
                        name="ck_code_br_status_behaviour"),
        CheckConstraint(f"category <> 'INTERFACE_PATTERN' OR behaviour_code IN ({_in(INTERFACE_PATTERN_BEHAVIOURS)})",
                        name="ck_code_interface_pattern_behaviour"),
        CheckConstraint(f"category <> 'BR_SYSTEM_FIT' OR behaviour_code IN ({_in(BR_SYSTEM_FIT_BEHAVIOURS)})",
                        name="ck_code_br_system_fit_behaviour"),
        UniqueConstraint("code_id", "category", "behaviour_code", name="uq_code_behaviour_target"),
        UniqueConstraint("code_id", "category", name="uq_code_category_target"),
    )

    def owning_project_id(self) -> int | None:
        return self.project_id


class ProjectCodeVisibility(AuditMixin, Base):
    __tablename__ = "project_code_visibility"

    project_code_visibility_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("project.project_id"), nullable=False)
    code_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("code_master.code_id"), nullable=False)

    __table_args__ = (UniqueConstraint("project_id", "code_id", name="uq_pcv_project_code"),)

    def owning_project_id(self) -> int:
        return self.project_id


class ProjectSequence(Base):
    __tablename__ = "project_sequence"

    project_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("project.project_id"), primary_key=True
    )
    sequence_code: Mapped[str] = mapped_column(String(10), primary_key=True)
    prefix: Mapped[str] = mapped_column(String(10), nullable=False)
    pad_width: Mapped[int] = mapped_column(Integer, nullable=False, server_default="4")
    last_value: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default="0")

    __table_args__ = (
        CheckConstraint(f"sequence_code IN ({_in(SEQUENCE_CODES)})", name="ck_sequence_code"),
    )


class VbInstance(Base):
    __tablename__ = "vb_instance"

    one_row: Mapped[bool] = mapped_column(Boolean, primary_key=True, server_default="true")
    instance_id: Mapped[str] = mapped_column(String(40), nullable=False)
    prior_instance_ids: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, server_default="{}")
    stamped_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    installation_kind: Mapped[str | None] = mapped_column(String(20))
    approvers_required: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="2")

    __table_args__ = (
        CheckConstraint("one_row", name="ck_vi_one_row"),
        CheckConstraint("instance_id ~ '^[a-z0-9][a-z0-9-]{2,39}$'", name="ck_vi_instance_id"),
        CheckConstraint("installation_kind IS NULL OR installation_kind IN ('SHARED', 'LOCAL_SINGLE_OWNER')",
                        name="ck_vi_kind"),
        CheckConstraint("approvers_required IN (1, 2) AND (approvers_required = 2 OR "
                        "installation_kind IS NOT DISTINCT FROM 'LOCAL_SINGLE_OWNER')", name="ck_vi_approvers"),
    )


class VbInstanceSettingLog(Base):
    __tablename__ = "vb_instance_setting_log"

    vb_instance_setting_log_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    kind_from: Mapped[str | None] = mapped_column(String(20))
    kind_to: Mapped[str | None] = mapped_column(String(20))
    approvers_from: Mapped[int | None] = mapped_column(SmallInteger)
    approvers_to: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    operator_name: Mapped[str | None] = mapped_column(Text)
    db_session_user: Mapped[str] = mapped_column(Text, nullable=False)
