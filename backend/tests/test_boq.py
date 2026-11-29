import io
import json
import zipfile
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

from app.boq.parser import BoqError, make_preview, read_table
from app.boq.schemas import ColumnMapping
from app.main import app, settings

client = TestClient(app)
MAPPING = {
    "description": "Description",
    "quantity": "Quantity",
    "unit": "Unit",
    "rate": "Rate",
    "amount": "Amount",
}


def preview(csv: str):
    return make_preview(read_table(csv.encode(), "test.csv", None, 1), ColumnMapping(**MAPPING))


def test_decimal_rounding_and_original_preservation():
    result = preview("Description,Quantity,Unit,Rate,Amount\nTest,0.1,m3,0.25,0.03\n")
    assert result.calculated_subtotal == Decimal("0.03")
    assert result.lines[0].original["Unit"] == "m3"
    assert result.lines[0].normalized_unit == "m³"
    assert result.lines[0].issues == []
    assert result.complete_pricing is True


def test_amount_mismatch_and_missing_rate_are_visible():
    result = preview("Description,Quantity,Unit,Rate,Amount\nConcrete,2,m3,100,250\nSteel,3,kg,,\n")
    assert result.calculated_subtotal == Decimal("200.00")
    assert result.review_rows == 2
    assert result.priced_rows == 1
    assert result.complete_pricing is False
    assert result.original_amount_subtotal == Decimal("250")
    assert result.lines[0].issues[0].field == "amount"


@pytest.mark.parametrize(
    "value", ["-1", "NaN", "Infinity", "=1+1", "1e3", "12 000", "0.1234567", "1,25"]
)
def test_unsafe_numeric_values_are_rejected(value):
    result = preview(f'Description,Quantity,Unit,Rate,Amount\nConcrete,"{value}",m3,100,\n')
    assert result.error_rows == 1
    assert result.priced_rows == 0


def test_formatted_numbers_and_units_do_not_imply_conversion():
    result = preview('Description,Quantity,Unit,Rate,Amount\nCement,2,bag,"1,250.25","2,500.50"\n')
    assert result.calculated_subtotal == Decimal("2500.50")
    assert result.lines[0].normalized_unit == "bag"
    assert result.lines[0].quantity == Decimal("2")


def test_unknown_units_and_missing_description_require_review():
    result = preview(
        "Description,Quantity,Unit,Rate,Amount\nConcrete,2,mystery,100,200\n,2,m3,100,200\n"
    )
    assert result.review_rows == 2
    assert result.error_rows == 1
    assert result.lines[0].normalized_unit is None
    assert result.lines[1].calculated_amount is None


def test_duplicate_headers_and_header_offset():
    table = read_table(b"Demo title\nDescription,Unit,Unit\nTest,m3,kg\n", "sample.csv", None, 2)
    assert table.inspection.headers == ["Description", "Unit", "Unit [2]"]
    assert table.rows[0][0] == 3
    assert table.rows[0][1]["Unit [2]"] == "kg"


def workbook_bytes():
    workbook = Workbook()
    first = workbook.active
    first.title = "Notes"
    first.append(["Read the BOQ sheet"])
    sheet = workbook.create_sheet("BOQ")
    sheet.append(list(MAPPING.values()))
    sheet.append(["Concrete", 2, "m3", 100, "=B2*D2"])
    stream = io.BytesIO()
    workbook.save(stream)
    workbook.close()
    return stream.getvalue()


def test_xlsx_sheet_selection_and_formulas_never_execute():
    table = read_table(workbook_bytes(), "test.xlsx", "BOQ", 1)
    assert table.inspection.sheets == ["Notes", "BOQ"]
    assert table.rows[0][1]["Amount"] == "=B2*D2"
    result = make_preview(table, ColumnMapping(**MAPPING))
    assert result.error_rows == 1
    assert result.lines[0].original_amount is None


@pytest.mark.parametrize(
    "data,name", [(b"", "a.csv"), (b"fake", "a.xlsx"), (b"hello", "a.xlsm"), (b"a\x00b", "a.csv")]
)
def test_wrong_files_are_rejected(data, name):
    with pytest.raises(BoqError):
        read_table(data, name, None, 1)


def test_archive_bomb_is_rejected_before_workbook_parsing():
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("xl/workbook.xml", b"0" * (21 * 1024 * 1024))
    with pytest.raises(BoqError, match="expanded workbook"):
        read_table(stream.getvalue(), "test.xlsx", None, 1)


def test_no_silent_row_truncation():
    data = "Description,Quantity,Unit\n" + "Concrete,1,m3\n" * 501
    with pytest.raises(BoqError, match="500"):
        read_table(data.encode(), "test.csv", None, 1)


def test_more_cells_than_headers_is_error():
    with pytest.raises(BoqError, match="more columns"):
        read_table(b"A,B\n1,2,3\n", "test.csv", None, 1)


def test_http_preview_returns_decimal_strings_and_fingerprint():
    response = client.post(
        "/api/v1/local/boq/preview",
        files={
            "file": ("boq.csv", b"Description,Quantity,Unit,Rate,Amount\nTest,0.1,m3,0.25,0.03\n")
        },
        data={"mapping": json.dumps(MAPPING)},
    )
    assert response.status_code == 200
    result = response.json()
    assert result["calculated_subtotal"] == "0.03"
    assert len(result["sha256"]) == 64
    assert result["persisted"] is False
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-request-id"]


def test_api_errors_are_structured():
    response = client.post("/api/v1/local/boq/inspect", files={"file": ("bad.pdf", b"bad")})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "BOQ_VALIDATION_FAILED"


def test_duplicate_mapping_is_rejected():
    mapping = {**MAPPING, "quantity": "Description"}
    response = client.post(
        "/api/v1/local/boq/preview",
        files={"file": ("boq.csv", b"a,b\n1,2")},
        data={"mapping": json.dumps(mapping)},
    )
    assert response.status_code == 422


def test_oversized_upload_is_rejected():
    response = client.post(
        "/api/v1/local/boq/inspect", files={"file": ("huge.csv", b"x" * (3 * 1024 * 1024))}
    )
    assert response.status_code == 413


def test_cross_origin_requests_are_rejected():
    response = client.get("/api/v1/local/status", headers={"Origin": "https://untrusted.example"})
    assert response.status_code == 403


def test_local_routes_are_disabled_outside_local(monkeypatch):
    monkeypatch.setattr(settings, "app_env", "production")
    assert client.get("/api/v1/local/status").status_code == 404
    assert (
        client.post("/api/v1/local/boq/inspect", files={"file": ("test.csv", b"A\n1")}).status_code
        == 404
    )
    assert client.get("/health/live").status_code == 200
    assert client.get("/health/ready").status_code == 404


def test_large_decimal_totals_preserve_cents():
    result = preview(
        "Description,Quantity,Unit,Rate,Amount\n"
        + "Test,999999999999.999999,m3,999999999999.999999,\n" * 500
    )
    assert str(result.calculated_subtotal) == "499999999999999999000000000.00"


def test_chunked_request_size_limit():
    def chunks():
        for _ in range(4):
            yield b"a" * (1024 * 1024)

    response = client.post(
        "/api/v1/local/boq/inspect",
        content=chunks(),
        headers={"Content-Type": "application/octet-stream"},
    )
    assert response.status_code == 413
