import os
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from uuid import uuid4

import psycopg
import pymupdf
import pytest
from openpyxl import Workbook
from pydantic import ValidationError

from app.ingest import LOCAL_DB, ROOT, ingest, review_key
from app.reference_data import Source, extract, validate
from app.reference_review import write_review
from app.storage import SOURCES, local_storage


@pytest.fixture
def source():
    return Source.model_validate_json((ROOT / "backend/examples/reference-demo.json").read_bytes())


def test_reject_ambiguous_and_invalid_rows(source):
    raw = b"""code,description,unit,amount,page
 A1 ,Steel,kg,100,1
a1,Steel,kg,200,1
A2,  Concrete  ,m3,"1,250.55",1
A3,Bad price,kg,-1,1
A4,Bad unit,unknown,2,1
A5,Bad page,each,2,9
broken,row
"""
    accepted, rejected, summary = validate(extract(raw, ".csv", source), source)
    assert (summary["extracted"], summary["accepted"], summary["duplicate_candidates"]) == (7, 1, 2)
    assert len(rejected) == 6
    assert accepted[0]["unit"] == "m³"
    assert accepted[0]["original"]["description"] == "  Concrete  "
    assert str(accepted[0]["amount"]) == "1250.55"


def test_provenance_and_date_checks(source):
    for changes in [
        {"synthetic": False},
        {"effective_from": "2026-02-01", "effective_to": "2025-01-01"},
        {"pages": [2]},
        {"currency": "USD"},
    ]:
        with pytest.raises(ValidationError):
            Source.model_validate({**source.model_dump(), **changes})


def test_pdf_only_selected_pages_and_metric_column(source, tmp_path):
    source = source.model_copy(
        update={"pages": [2], "page_count": 2, "rate_type": "schedule_work_item_rate"}
    )
    with pymupdf.open() as doc:
        doc.new_page()
        page = doc.new_page()
        for x in range(20, 561, 90):
            page.draw_line((x, 40), (x, 120))
        for y in (40, 80, 120):
            page.draw_line((20, y), (560, y))
        for y, cells in [
            (62, ["Item No", "Description", "Unit", "Rate", "Metric Unit", "Rate"]),
            (102, ["B 02", "Concrete", "Cube", "20000", "m3", "7100.50"]),
        ]:
            for i, cell in enumerate(cells):
                page.insert_text((25 + i * 90, y), cell, fontsize=9)
        data = doc.tobytes()
    accepted, _, _ = validate(extract(data, ".pdf", source), source)
    assert accepted[0]["page"] == 2
    assert accepted[0]["original"]["amount"] == "7100.50"
    assert accepted[0]["original"]["alternate_amount"] == "20000"
    key = review_key(data, ".pdf", source)
    report = write_review(tmp_path, "fixture.pdf", data, source, accepted, [], key)
    html = report.read_text(encoding="utf-8")
    assert "Original page 2" in html and "data:image/png;base64," in html
    assert "Other column · 20000 / Cube" in html and "LKR 7100.50 / m³" in html
    with pytest.raises(ValueError, match="No usable text"):
        extract(data, ".pdf", source.model_copy(update={"pages": [1]}))


def workbook(price=120):
    book = Workbook()
    sheet = book.create_sheet("Materials")
    sheet.append(["Synthetic sample"])
    sheet.append(["Code", "Description", "Unit", "Amount", "Page"])
    sheet.append([])
    sheet.append(["S01", "Steel <wire>", "kilogram", price, 1])
    sheet.append(["S02", "Rejected steel", "kg", "=20+10", 1])
    buffer = BytesIO()
    book.save(buffer)
    book.close()
    return buffer.getvalue()


def test_excel_preserves_sheet_row_and_rejects_formulas(source, tmp_path):
    data = workbook()
    with pytest.raises(ValueError, match="worksheet"):
        extract(data, ".xlsx", source)
    source = source.model_copy(update={"sheet": "Materials", "header_row": 2})
    accepted, rejected, summary = validate(extract(data, ".xlsx", source), source)
    assert summary["extracted"] == 2
    assert accepted[0]["original"]["worksheet_row"] == "4"
    assert accepted[0]["unit"] == "kg"
    assert rejected[0]["original"]["amount"] == "=20+10"
    key = review_key(data, ".xlsx", source)
    report = write_review(tmp_path, "rates.xlsx", data, source, accepted, rejected, key)
    html = report.read_text(encoding="utf-8")
    assert "Materials · row 4" in html and "Steel &lt;wire&gt;" in html
    assert "Expected a positive LKR amount" in html
    assert "1 passed validation · 1 rejected" in html


def test_review_check_precedes_writes(source, tmp_path):
    path = tmp_path / "sample.csv"
    data = b"code,description,unit,amount,page\nR01,Wire,kg,240,1"
    key = review_key(data, ".csv", source)
    path.write_bytes(data)
    changed = source.model_copy(update={"edition": "new"})
    with pytest.raises(ValueError, match="Review the extract again"):
        ingest(path, changed, tmp_path / "archive", reviewed=key)
    path.write_bytes(data.replace(b"240", b"250"))
    with pytest.raises(ValueError, match="Review the extract again"):
        ingest(path, source, tmp_path / "archive", reviewed=key)
    assert not (tmp_path / "archive").exists()


@pytest.mark.skipif(os.getenv("TEST_LOCAL_PROJECTS") != "1", reason="requires project services")
def test_concurrent_imports_corrections_and_invalid_retries(tmp_path, source):
    key = "test-" + str(uuid4())
    source = source.model_copy(update={"source_key": key})
    path = tmp_path / "rates.csv"
    header = "code,description,unit,amount,page\n"
    rows = [f"A,Concrete {key},m3,12.00,1\n", "B,Steel,kg,20,1\n"]
    path.write_text(header + "".join(rows))

    def run():
        return ingest(path, source, tmp_path / "archive")

    with psycopg.connect(LOCAL_DB, autocommit=True) as db:
        try:
            with ThreadPoolExecutor(2) as pool:
                results = list(pool.map(lambda _: run(), range(2)))
            assert sorted(r["status"] for r in results) == ["completed", "duplicate"]
            retained = ingest(path, source, tmp_path / "archive", store_original=True)
            assert retained["status"] == "duplicate"
            bucket, digest = db.execute(
                "SELECT storage_bucket, object_key FROM constructiq.source_documents "
                "WHERE source_key=%s",
                (key,),
            ).fetchone()
            assert bucket == SOURCES
            assert local_storage().download(f"{bucket}/{digest}", digest) == path.read_bytes()
            assert (
                ingest(path, source, tmp_path / "archive", store_original=True)["status"]
                == "duplicate"
            )
            path.write_text(header + rows[1] + rows[0].replace("12.00", "12"))
            assert run()["reason"] == "Same normalized rows"
            path.write_text(header + rows[0].replace("12.00", "13") + rows[1])
            assert run()["status"] == "completed"
            path.write_text(header + "A,Bad,kg,-1,1\n")
            for _ in range(2):
                assert run()["status"] == "failed"
            amounts = db.execute(
                """
                SELECT amount FROM constructiq.rate_observations o
                JOIN constructiq.ingestion_runs r ON o.run_id=r.id
                JOIN constructiq.source_documents d ON r.document_id=d.id
                WHERE source_key=%s AND code='A' ORDER BY r.finished_at
            """,
                (key,),
            ).fetchall()
            assert amounts == [(12,), (13,)]
            sheet = source.model_copy(update={"sheet": "Materials", "header_row": 2})
            xlsx = tmp_path / "rates.xlsx"
            xlsx.write_bytes(workbook())
            reviewed = review_key(xlsx.read_bytes(), ".xlsx", sheet)
            imported = ingest(xlsx, sheet, tmp_path / "archive", reviewed=reviewed)
            assert imported["accepted"] == 1 and imported["rejected"] == 1
            assert (
                ingest(xlsx, sheet, tmp_path / "archive", reviewed=reviewed)["status"]
                == "duplicate"
            )
            xlsx.write_bytes(workbook(130))
            assert ingest(xlsx, sheet, tmp_path / "archive")["status"] == "completed"
            history = db.execute(
                """
                SELECT amount, original->>'worksheet_row' FROM constructiq.rate_observations o
                JOIN constructiq.ingestion_runs r ON o.run_id=r.id
                JOIN constructiq.source_documents d ON r.document_id=d.id
                WHERE source_key=%s AND code='S01' ORDER BY r.finished_at
            """,
                (key,),
            ).fetchall()
            assert history == [(120, "4"), (130, "4")]
        finally:
            originals = db.execute(
                "SELECT object_key FROM constructiq.source_documents "
                "WHERE source_key=%s AND storage_bucket IS NOT NULL",
                (key,),
            ).fetchall()
            if originals:
                local_storage()._request(
                    "DELETE", "/object/" + SOURCES, json={"prefixes": [row[0] for row in originals]}
                ).raise_for_status()
            for table in ("rate_observations", "ingestion_rejections"):
                db.execute(
                    f"""
                    DELETE FROM constructiq.{table} WHERE run_id IN (
                        SELECT r.id FROM constructiq.ingestion_runs r
                        JOIN constructiq.source_documents d ON r.document_id=d.id
                        WHERE d.source_key=%s)
                """,
                    (key,),
                )
            db.execute(
                """
                DELETE FROM constructiq.ingestion_runs WHERE document_id IN (
                    SELECT id FROM constructiq.source_documents WHERE source_key=%s)
            """,
                (key,),
            )
            db.execute("DELETE FROM constructiq.source_documents WHERE source_key=%s", (key,))
