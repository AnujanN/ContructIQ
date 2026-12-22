import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import psycopg
import pymupdf
import pytest
from pydantic import ValidationError

from app.ingest import LOCAL_DB, ROOT, ingest
from app.reference_data import Source, extract, validate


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


def test_pdf_only_selected_pages_and_metric_column(source):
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
    with pytest.raises(ValueError, match="No usable text"):
        extract(data, ".pdf", source.model_copy(update={"pages": [1]}))


@pytest.mark.skipif(os.getenv("TEST_LOCAL_PROJECTS") != "1", reason="requires project services")
def test_concurrent_imports_corrections_and_invalid_retries(tmp_path, source):
    key = "test-" + str(uuid4())
    source = source.model_copy(update={"source_key": key})
    path = tmp_path / "rates.csv"
    header = "code,description,unit,amount,page\n"
    rows = ["A,Concrete,m3,12.00,1\n", "B,Steel,kg,20,1\n"]
    path.write_text(header + "".join(rows))

    def run():
        return ingest(path, source, tmp_path / "archive")

    with psycopg.connect(LOCAL_DB, autocommit=True) as db:
        try:
            with ThreadPoolExecutor(2) as pool:
                results = list(pool.map(lambda _: run(), range(2)))
            assert sorted(r["status"] for r in results) == ["completed", "duplicate"]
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
        finally:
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
