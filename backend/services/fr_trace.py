from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from models import BrFunctionRequirement, BusinessRequirement


def traced_fr_query(project_id: int | None) -> Select:
    q = (select(BrFunctionRequirement.fr_id)
         .join(BusinessRequirement, BusinessRequirement.br_id == BrFunctionRequirement.br_id)
         .where(BrFunctionRequirement.is_active, BusinessRequirement.is_active))
    return q if project_id is None else q.where(BrFunctionRequirement.project_id == project_id)


def traced_fr_ids(db: Session, project_id: int) -> set[int]:
    return set(db.scalars(traced_fr_query(project_id)))
