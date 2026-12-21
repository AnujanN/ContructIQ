import csv
import hashlib
import io
import re
import zipfile
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation, localcontext
from pathlib import Path

from openpyxl import load_workbook
from pydantic import ValidationError

from app.boq.schemas import BoqLine, ColumnMapping, Inspection, Issue, Preview

MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 500
MAX_COLUMNS = 50
MAX_CELL_LENGTH = 2000
MAX_EXPANDED_BYTES = 20 * 1024 * 1024


class BoqError(ValueError):
    pass


def parse_mapping(mapping: str) -> ColumnMapping:
    try:
        return ColumnMapping.model_validate_json(mapping)
    except ValidationError as exc:
        raise BoqError("Map description, quantity and unit to different columns.") from exc


@dataclass
class Table:
    inspection: Inspection
    rows: list[tuple[int, dict[str, str]]]


def cell_text(value: object) -> str:
    text = "" if value is None else str(value)
    if len(text) > MAX_CELL_LENGTH:
        raise BoqError(f"A cell exceeds the {MAX_CELL_LENGTH}-character limit.")
    return text


def read_table(data: bytes, filename: str, sheet: str | None, header_row: int) -> Table:
    if not data or len(data) > MAX_BYTES:
        raise BoqError("Choose a non-empty file no larger than 2 MiB.")
    if not 1 <= header_row <= 20:
        raise BoqError("Header row must be between 1 and 20.")
    extension = Path(filename).suffix.lower()
    sheets: list[str]
    raw: list[list[str]] = []
    if extension == ".csv":
        if data.startswith(b"PK") or b"\x00" in data:
            raise BoqError("The file is not a UTF-8 CSV. Export it as CSV UTF-8 or XLSX.")
        try:
            text = data.decode("utf-8-sig")
            reader = csv.reader(io.StringIO(text), strict=True)
            for row in reader:
                if len(raw) >= MAX_ROWS + header_row:
                    raise BoqError("This preview supports up to 500 data rows. Split the file.")
                if len(row) > MAX_COLUMNS:
                    raise BoqError("This preview supports up to 50 columns.")
                raw.append([cell_text(value) for value in row])
        except (UnicodeError, csv.Error) as exc:
            raise BoqError("Cannot read CSV. Use UTF-8 and comma-separated columns.") from exc
        sheets = ["CSV"]
        sheet = "CSV"
    elif extension == ".xlsx":
        if not zipfile.is_zipfile(io.BytesIO(data)):
            raise BoqError("The file is not a valid XLSX workbook.")
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                entries = archive.infolist()
                if len(entries) > 1000 or sum(e.file_size for e in entries) > MAX_EXPANDED_BYTES:
                    raise BoqError("The expanded workbook is too large for a local preview.")
                if any("vbaproject" in e.filename.lower() for e in entries):
                    raise BoqError("Workbooks containing macros are not supported.")
                if "xl/workbook.xml" not in archive.namelist():
                    raise BoqError("The file does not contain an XLSX workbook.")
            workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=False)
            try:
                sheets = workbook.sheetnames
                if len(sheets) > 10:
                    raise BoqError("Choose a workbook with at most 10 sheets.")
                sheet = sheet or sheets[0]
                if sheet not in sheets:
                    raise BoqError("The selected sheet does not exist.")
                worksheet = workbook[sheet]
                if (worksheet.max_row or 0) > MAX_ROWS + header_row:
                    raise BoqError("This preview supports up to 500 data rows. Split the file.")
                if (worksheet.max_column or 0) > MAX_COLUMNS:
                    raise BoqError("This preview supports up to 50 columns.")
                # Ignore dishonest worksheet dimensions while keeping iteration bounded.
                worksheet.reset_dimensions()
                for row in worksheet.iter_rows(
                    max_row=MAX_ROWS + header_row + 1,
                    max_col=MAX_COLUMNS + 1,
                    values_only=True,
                ):
                    values = [cell_text(value) for value in row]
                    while values and not values[-1]:
                        values.pop()
                    if len(values) > MAX_COLUMNS:
                        raise BoqError("This preview supports up to 50 columns.")
                    if len(raw) >= MAX_ROWS + header_row and any(values):
                        raise BoqError("This preview supports up to 500 data rows. Split the file.")
                    raw.append(values)
            finally:
                workbook.close()
        except BoqError:
            raise
        except Exception as exc:
            raise BoqError("Cannot decode this workbook. Export a clean XLSX or CSV copy.") from exc
    else:
        raise BoqError("Only .xlsx and .csv files are supported. Macros and PDF BOQs are excluded.")

    if len(raw) < header_row or not any(v.strip() for v in raw[header_row - 1]):
        raise BoqError("The selected header row is empty.")
    headers: list[str] = []
    for index, value in enumerate(raw[header_row - 1]):
        name = value.strip() or f"Column {index + 1}"
        unique = name
        suffix = 2
        while unique in headers:
            unique = f"{name} [{suffix}]"
            suffix += 1
        headers.append(unique)
    rows = []
    for number, values in enumerate(raw[header_row:], start=header_row + 1):
        if not any(value.strip() for value in values):
            continue
        if len(values) > len(headers):
            raise BoqError(f"Row {number} has more columns than the header. Check the header row.")
        rows.append(
            (number, dict(zip(headers, values + [""] * (len(headers) - len(values)), strict=True)))
        )
    if not rows:
        raise BoqError("No data rows were found below the header.")
    return Table(
        inspection=Inspection(
            filename=filename,
            sha256=hashlib.sha256(data).hexdigest(),
            sheet=sheet,
            sheets=sheets,
            header_row=header_row,
            headers=headers,
            row_count=len(rows),
            sample=[row for _, row in rows[:4]],
        ),
        rows=rows,
    )


UNIT_ALIASES = {
    "m": "m",
    "metre": "m",
    "meter": "m",
    "lm": "m",
    "linear metre": "m",
    "m2": "m²",
    "m²": "m²",
    "sqm": "m²",
    "sq.m": "m²",
    "square metre": "m²",
    "m3": "m³",
    "m³": "m³",
    "cum": "m³",
    "cu.m": "m³",
    "cubic metre": "m³",
    "kg": "kg",
    "kilogram": "kg",
    "t": "t",
    "tonne": "t",
    "no": "no",
    "nos": "no",
    "no.": "no",
    "each": "no",
    "nr": "no",
    "l": "L",
    "litre": "L",
    "liter": "L",
    "bag": "bag",
    "bags": "bag",
    "item": "item",
    "ls": "item",
    "lump sum": "item",
}
NUMBER = re.compile(r"^(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,6})?$")


def parse_number(text: str, field: str, issues: list[Issue], required: bool = False):
    cleaned = text.strip()
    if not cleaned:
        if required:
            issues.append(Issue(field=field, severity="error", message=f"{field} is required."))
        return None
    if not NUMBER.fullmatch(cleaned):
        issues.append(
            Issue(
                field=field,
                severity="error",
                message=f"{field} must be a non-negative number with at most six decimal places; "
                "formulas, currency symbols and ambiguous separators are not accepted.",
            )
        )
        return None
    try:
        value = Decimal(cleaned.replace(",", ""))
        if value >= Decimal("1000000000000"):
            raise InvalidOperation
        return value
    except InvalidOperation:
        issues.append(Issue(field=field, severity="error", message=f"{field} is out of range."))
        return None


def make_preview(table: Table, mapping: ColumnMapping) -> Preview:
    # Inputs allow 12 integer + 6 fractional digits. Keep products and sums exact.
    with localcontext() as context:
        context.prec = 50
        return _make_preview(table, mapping)


def _make_preview(table: Table, mapping: ColumnMapping) -> Preview:
    for field, column in mapping.model_dump().items():
        if column is not None and column not in table.inspection.headers:
            raise BoqError(f"The selected {field} column does not exist.")
    lines = []
    for row_number, row in table.rows:
        issues: list[Issue] = []
        description = row[mapping.description].strip()
        if not description or description.startswith("="):
            issues.append(
                Issue(
                    field="description",
                    severity="error",
                    message="A plain-text description is required.",
                )
            )
        quantity = parse_number(row[mapping.quantity], "Quantity", issues, required=True)
        unit = row[mapping.unit].strip()
        normalized_unit = UNIT_ALIASES.get(unit.casefold())
        if not unit or unit.startswith("="):
            issues.append(Issue(field="unit", severity="error", message="A unit is required."))
        elif normalized_unit is None:
            issues.append(
                Issue(
                    field="unit",
                    severity="warning",
                    message=f"Unknown unit '{unit}'; review before matching.",
                )
            )
        unit_rate = parse_number(row[mapping.rate], "Unit rate", issues) if mapping.rate else None
        original_amount = (
            parse_number(row[mapping.amount], "Original amount", issues) if mapping.amount else None
        )
        if unit_rate is None:
            issues.append(
                Issue(
                    field="rate",
                    severity="warning",
                    message="No usable unit rate; excluded from calculated subtotal.",
                )
            )
        calculated_amount = None
        if (
            quantity is not None
            and unit_rate is not None
            and not any(issue.severity == "error" for issue in issues)
        ):
            calculated_amount = (quantity * unit_rate).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            if original_amount is not None and abs(calculated_amount - original_amount) > Decimal(
                "0.01"
            ):
                issues.append(
                    Issue(
                        field="amount",
                        severity="warning",
                        message="Original amount differs from quantity × unit rate "
                        "by more than LKR 0.01.",
                    )
                )
        if quantity == 0:
            issues.append(
                Issue(
                    field="quantity",
                    severity="warning",
                    message="Quantity is zero; confirm intent.",
                )
            )
        lines.append(
            BoqLine(
                row_number=row_number,
                description=description,
                original=row,
                quantity=quantity,
                original_unit=unit,
                normalized_unit=normalized_unit,
                unit_rate=unit_rate,
                original_amount=original_amount,
                calculated_amount=calculated_amount,
                issues=issues,
            )
        )
    priced_rows = sum(line.calculated_amount is not None for line in lines)
    return Preview(
        filename=table.inspection.filename,
        sha256=table.inspection.sha256,
        sheet=table.inspection.sheet,
        mapping=mapping,
        lines=lines,
        total_rows=len(lines),
        priced_rows=priced_rows,
        review_rows=sum(bool(line.issues) for line in lines),
        error_rows=sum(any(i.severity == "error" for i in line.issues) for line in lines),
        calculated_subtotal=sum(
            (line.calculated_amount or Decimal("0") for line in lines), Decimal("0.00")
        ),
        original_amount_subtotal=sum(
            (line.original_amount or Decimal("0") for line in lines), Decimal("0.00")
        ),
        original_amount_rows=sum(line.original_amount is not None for line in lines),
        complete_pricing=priced_rows == len(lines),
    )
