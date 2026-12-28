"""Extract bounded, explicitly classified price schedules for local review."""

import csv
import io
import re
import unicodedata
from collections import Counter
from datetime import date, datetime
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator

from app.boq.parser import UNIT_ALIASES, parse_number, read_table

PARSER = {".csv": "reference-v1", ".pdf": "reference-pdf-v2", ".xlsx": "reference-xlsx-v1"}
FIELDS = ["code", "description", "unit", "amount", "page"]
MAX_ROWS = 5000


class Source(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, str_min_length=1)

    source_key: str = Field(pattern=r"^[a-z0-9-]{1,80}$")
    edition: str
    title: str
    publisher: str
    region: str
    rate_type: Literal["schedule_work_item_rate", "material_reference_rate"]
    currency: Literal["LKR"]
    source_url: HttpUrl | None = None
    retrieved_at: datetime | None = None
    effective_from: date | None = None
    effective_to: date | None = None
    usage_notes: str
    synthetic: bool = False
    page_count: int = Field(ge=1, le=2000)
    pages: list[int] = Field(default_factory=list, max_length=50)
    sheet: str | None = None
    header_row: int = Field(default=1, ge=1, le=20)

    def metadata(self) -> dict:
        # Preserve the identity of existing CSV and PDF snapshots.
        excluded = set() if self.sheet else {"sheet", "header_row"}
        return self.model_dump(mode="json", exclude=excluded)

    @model_validator(mode="after")
    def provenance(self) -> Self:
        if (self.sheet and self.pages) or (not self.sheet and self.header_row != 1):
            raise ValueError("Use a sheet with a header row for Excel, or a page list for PDF.")
        if not self.synthetic:
            if not self.source_url or self.source_url.scheme != "https" or not self.retrieved_at:
                raise ValueError("Provide a public HTTPS source URL and retrieval timestamp.")
            if self.source_url.username or self.source_url.password or self.source_url.query:
                raise ValueError("Use a public source URL without credentials or query parameters.")
            if not self.retrieved_at.tzinfo:
                raise ValueError("Include the retrieval time zone.")
        if self.effective_to and (
            not self.effective_from or self.effective_to < self.effective_from
        ):
            raise ValueError("Invalid effective date range.")
        if len(set(self.pages)) != len(self.pages) or any(
            not 1 <= page <= self.page_count for page in self.pages
        ):
            raise ValueError("Select distinct PDF pages within the document.")
        return self


def csv_rows(data: bytes):
    reader = csv.reader(io.StringIO(data.decode("utf-8-sig")), strict=True)
    if next(reader, None) != FIELDS:
        raise ValueError("Expected CSV header code,description,unit,amount,page.")
    for cells in reader:
        if cells:
            yield dict(zip(FIELDS, cells, strict=False)) if len(cells) == 5 else {"cells": cells}


def excel_rows(data: bytes, source: Source):
    if not source.sheet:
        raise ValueError("Specify the Excel worksheet in the manifest.")
    table = read_table(data, "schedule.xlsx", source.sheet, source.header_row)
    headers = table.inspection.headers
    if [h.casefold() for h in headers] != FIELDS:
        raise ValueError("Expected Excel columns code, description, unit, amount, page.")
    for number, values in table.rows:
        row = {key: values[h] for key, h in zip(FIELDS, headers, strict=True)}
        yield {**row, "sheet": source.sheet, "worksheet_row": str(number)}


def pdf_rows(data: bytes, source: Source):
    import pymupdf

    if not source.pages:
        raise ValueError("Select PDF pages containing only the declared rate type.")
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        if doc.needs_pass or len(doc) != source.page_count:
            raise ValueError("Encrypted PDF or incorrect page count.")
        for page_number in source.pages:
            page = doc[page_number - 1]
            if not page.get_text().strip():
                raise ValueError(f"No usable text on page {page_number}. Review the scan manually.")
            matched = False
            for table_no, table in enumerate(page.find_tables().tables, 1):
                rows = table.extract()
                if not rows:
                    continue
                headers = [re.sub(r"[^a-z0-9]", "", (h or "").lower()) for h in rows[0]]
                if len(headers) not in (4, 6) or headers[0] not in ("code", "itemno", "item"):
                    continue
                if "description" not in headers[1] or headers[2] != "unit":
                    continue
                if len(headers) == 6 and (
                    source.rate_type != "schedule_work_item_rate" or headers[4] != "metricunit"
                ):
                    continue
                if not headers[-1].startswith(("rate", "basiccost", "amount")):
                    continue
                for row_number, cells in enumerate(rows[1:], 2):
                    matched = True
                    values = [v or "" for v in cells]
                    record = dict(
                        zip(FIELDS, [*values[:2], *values[-2:], str(page_number)], strict=True)
                    )
                    record.update(table=str(table_no), table_row=str(row_number))
                    if len(headers) == 6:
                        record.update(alternate_unit=values[2], alternate_amount=values[3])
                    yield record
            if not matched:
                raise ValueError(f"No supported table on page {page_number}. Review a CSV extract.")


def normalize(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def extract(data: bytes, suffix: str, source: Source):
    if suffix == ".xlsx" and not source.pages:
        rows = excel_rows(data, source)
    elif source.sheet:
        raise ValueError("An Excel sheet requires an XLSX file.")
    elif suffix == ".pdf":
        rows = pdf_rows(data, source)
    elif suffix == ".csv" and not source.pages:
        rows = csv_rows(data)
    else:
        raise ValueError("Use a PDF with selected pages, an XLSX worksheet or a CSV extract.")
    records = []
    for row in rows:
        if len(records) >= MAX_ROWS:
            raise ValueError("Limit the extract to 5,000 rows.")
        if any("\x00" in v for v in row.get("cells", row.values())):
            raise ValueError("Unsupported null character.")
        records.append(row)
    if not records:
        raise ValueError("No source records found.")
    return records


def validate(rows: list[dict], source: Source):
    codes = [normalize(row.get("code", "")).upper() for row in rows]
    counts = Counter(codes)
    accepted, rejected = [], []
    duplicates = 0
    for index, (code, row) in enumerate(zip(codes, rows, strict=True), 1):
        base = {"source_row": index, "original": row}
        description = normalize(row.get("description", ""))
        unit = UNIT_ALIASES.get(normalize(row.get("unit", "")))
        price = parse_number(row.get("amount", ""), "Amount", [])
        page = row.get("page", "").strip()
        if source.sheet and code.startswith("="):
            reason = "Formula in item code"
        elif not code or len(code) > 100 or not description or description.startswith("="):
            reason = "Missing or invalid code, description or columns"
        elif counts[code] > 1:
            duplicates += 1
            reason = "Repeated code within this source"
        elif not unit:
            reason = "Unknown or ambiguous unit"
        elif price is None or price <= 0:
            reason = "Expected a positive LKR amount"
        elif not re.fullmatch(r"[0-9]{1,4}", page) or not 1 <= int(page) <= source.page_count:
            reason = "Invalid source page"
        else:
            accepted.append(
                {
                    **base,
                    "code": code,
                    "description": description,
                    "unit": unit,
                    "amount": price,
                    "page": int(page),
                }
            )
            continue
        rejected.append({**base, "reason": reason})
    summary = {
        "extracted": len(rows),
        "accepted": len(accepted),
        "rejected": len(rejected),
        "duplicate_candidates": duplicates,
        "pages": sorted({row["page"] for row in accepted}),
        "warnings": [] if source.effective_from else ["Effective date unknown"],
    }
    return accepted, rejected, summary
