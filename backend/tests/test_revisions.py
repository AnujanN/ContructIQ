import json
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.boq.parser import make_preview, read_table
from app.boq.revisions import import_key, insert_lines
from app.boq.schemas import ColumnMapping
from app.main import app


def make_csv_preview(count):
    rows = ["Description,Qty,Unit,Rate"] + [f"Item {n},1.234567,m,2.00" for n in range(count)]
    table = read_table("\n".join(rows).encode(), "test.csv", "CSV", 1)
    mapping = ColumnMapping(description="Description", quantity="Qty", unit="Unit", rate="Rate")
    return make_preview(table, mapping)


@pytest.mark.parametrize(("count", "sizes"), [(1, [1]), (201, [100, 100, 1]), (500, [100] * 5)])
def test_batches_keep_source_order_and_decimal_precision(count, sizes):
    db = Mock()
    preview = make_csv_preview(count)
    insert_lines(db, uuid4(), preview)
    batches = [json.loads(call.args[1]["rows"]) for call in db.execute.call_args_list]
    assert [len(batch) for batch in batches] == sizes
    assert [line["row_number"] for batch in batches for line in batch] == list(range(2, count + 2))
    assert batches[0][0]["quantity"] == "1.234567"
    db.commit.assert_not_called()


def test_import_identity_tracks_source_and_processing_choices():
    preview = make_csv_preview(1)
    key = import_key(preview, 1, "synthetic_demo")
    assert key == import_key(make_csv_preview(1), 1, "synthetic_demo")
    assert key != import_key(make_csv_preview(2), 1, "synthetic_demo")
    assert key != import_key(preview, 2, "synthetic_demo")
    assert key != import_key(preview, 1, "user_supplied_unverified")
    preview.mapping.rate = None
    assert key != import_key(preview, 1, "synthetic_demo")


def test_revision_endpoints_require_sign_in():
    with TestClient(app) as client:
        path = f"/api/v1/projects/{uuid4()}/boq-uploads"
        assert client.get(path).status_code == 401
        assert client.post(path).status_code == 401
        assert client.get(f"/api/v1/boq-uploads/{uuid4()}/preview").status_code == 401
