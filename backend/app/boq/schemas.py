from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class ColumnMapping(BaseModel):
    description: str
    quantity: str
    unit: str
    rate: str | None = None
    amount: str | None = None

    @model_validator(mode="after")
    def unique_columns(self):
        selected = [value for value in self.model_dump().values() if value]
        if len(selected) != len(set(selected)):
            raise ValueError("Map each column to only one field.")
        return self


class Issue(BaseModel):
    field: str
    severity: Literal["error", "warning"]
    message: str


class BoqLine(BaseModel):
    row_number: int
    description: str
    original: dict[str, str]
    quantity: Decimal | None = None
    original_unit: str
    normalized_unit: str | None = None
    unit_rate: Decimal | None = None
    original_amount: Decimal | None = None
    calculated_amount: Decimal | None = None
    issues: list[Issue] = Field(default_factory=list)


class Inspection(BaseModel):
    filename: str
    sha256: str
    sheet: str
    sheets: list[str]
    header_row: int
    headers: list[str]
    row_count: int
    sample: list[dict[str, str]]


class Preview(BaseModel):
    filename: str
    sha256: str
    sheet: str
    currency: str = "LKR"
    parser_version: str = "boq-preview-v1"
    formula_version: str = "quantity-times-rate-half-up-v1"
    mapping: ColumnMapping
    lines: list[BoqLine]
    total_rows: int
    priced_rows: int
    review_rows: int
    error_rows: int
    calculated_subtotal: Decimal
    original_amount_subtotal: Decimal
    original_amount_rows: int
    complete_pricing: bool
    persisted: bool = False
