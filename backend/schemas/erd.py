from typing import Literal

from pydantic import BaseModel

from schemas.process_flow import LayoutItem


class ErdField(BaseModel):
    data_field_id: int
    field_name: str
    data_type_code: str | None
    is_mandatory: bool | None
    is_primary_key: bool
    pk_ordinal: int | None
    is_foreign_key: bool
    ref_data_entity_id: int | None
    ref_data_field_id: int | None
    fk_group_no: int | None
    ref_de_name: str | None
    description: str | None


class ErdEntity(BaseModel):
    data_entity_id: int
    de_number: str
    de_name: str
    description: str | None
    field_count: int
    fields: list[ErdField]
    warnings: list[Literal["NO_KEY", "KEYS_ONLY"]]


class ErdViaField(BaseModel):
    data_field_id: int
    field_name: str
    ref_data_field_id: int | None
    ref_is_key: bool


class ErdRelationship(BaseModel):
    child_data_entity_id: int
    parent_data_entity_id: int
    parent_de_number: str
    parent_de_name: str
    fk_group_no: int
    label: str
    via_fields: list[ErdViaField]
    parent_cardinality: Literal["1", "0..1"]
    child_cardinality: Literal["1", "many"]
    identifying: bool
    retired: bool


class ErdGraphOut(BaseModel):
    scope_key: str
    data_model_depth: str = "FULL"
    entities: list[ErdEntity]
    relationships: list[ErdRelationship]
    outside_refs: list[ErdRelationship]
    layout: list[LayoutItem]
