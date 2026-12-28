"""Exercise real local Auth, API transactions and RLS using disposable users."""

import json
import os
import secrets
import time
from decimal import Decimal
from hashlib import sha256
from io import BytesIO
from uuid import uuid4

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from app.boq import revisions
from app.config import get_settings
from app.main import app
from app.projects import project_engine
from app.storage import STORAGE_URL, UPLOADS, StorageError, local_storage

pytestmark = pytest.mark.skipif(
    os.getenv("TEST_LOCAL_PROJECTS") != "1", reason="requires npm run projects:start"
)


def test_create_reopen_and_isolate(monkeypatch):
    issuer = "http://127.0.0.1:54321"
    assert get_settings().auth_issuer == issuer
    engine = project_engine()
    assert (engine.url.host, engine.url.port) == ("127.0.0.1", 54322)
    users = []
    org_id = None
    with (
        psycopg.connect(
            "host=127.0.0.1 port=54322 dbname=postgres user=postgres password=postgres",
            autocommit=True,
        ) as admin,
        TestClient(app) as client,
    ):
        try:
            for _ in range(2):
                result = httpx.post(
                    issuer + "/signup",
                    json={"email": f"{uuid4()}@example.com", "password": secrets.token_hex(16)},
                    trust_env=False,
                )
                assert result.status_code == 200
                session = result.json()
                users.append(session["user"]["id"])
                headers = {"Authorization": "Bearer " + session["access_token"]}
                if len(users) == 1:
                    owner = headers
                    refresh = session["refresh_token"]
                else:
                    outsider = headers
            me = client.get("/api/v1/users/me", headers=owner)
            assert me.status_code == 200
            assert me.json()["id"] == users[0]
            orgs = "/api/v1/organizations"
            created = client.post(orgs, headers=owner, json={"name": " Test firm "})
            assert created.status_code == 201
            org_id = created.json()["id"]
            assert created.json() == {"name": "Test firm", "id": org_id, "role": "owner"}
            path = f"{orgs}/{org_id}/projects"
            payload = {"name": "Foundation"}
            project = client.post(path, headers=owner, json=payload)
            assert project.status_code == 201
            detail = "/api/v1/projects/" + project.json()["id"]
            engine.dispose()
            assert client.get(detail, headers=owner).json() == project.json()
            assert client.get(path, headers=owner).json() == [project.json()]
            assert client.get(orgs, headers=outsider).json() == []
            assert client.get(detail, headers=outsider).status_code == 404
            assert client.get(path, headers=outsider).status_code == 404
            assert client.post(path, headers=outsider, json=payload).status_code == 404
            uploads = detail + "/boq-uploads"
            preview_path = exercise_revisions(client, uploads, owner, outsider, monkeypatch)
            original = preview_path.removesuffix("preview") + "original"
            assert client.get(original, headers=outsider).status_code == 404
            assert client.get(original).status_code == 401
            # Simulate pre-storage revisions and a retry after an interrupted commit.
            legacy = save_csv(client, uploads, owner, "7")
            legacy_url = f"/api/v1/boq-uploads/{legacy.json()['id']}/original"
            admin.execute(
                "DELETE FROM constructiq.project_originals WHERE project_id=%s AND sha256=%s",
                (project.json()["id"], sha256(csv_bytes("7", 1)).hexdigest()),
            )
            assert not client.get(uploads, headers=owner).json()[0]["original_available"]
            assert client.get(legacy_url, headers=owner).status_code == 404
            restored = save_csv(client, uploads, owner, "7")
            assert restored.status_code == 200 and restored.json() == legacy.json()
            assert client.get(legacy_url, headers=owner).content == csv_bytes("7", 1)
            admin.execute(
                "INSERT INTO constructiq.organization_members VALUES (%s,%s,'viewer')",
                (org_id, users[1]),
            )
            assert client.get(detail, headers=outsider).json() == project.json()
            assert client.get(preview_path, headers=outsider).status_code == 200
            result = client.get(original, headers=outsider)
            assert result.status_code == 200
            assert result.headers["Cache-Control"] == "no-store"
            assert result.headers["Content-Disposition"] == "attachment"
            assert result.content == csv_bytes("2.100000", 500)
            key = f"{UPLOADS}/{project.json()['id']}/{sha256(result.content).hexdigest()}"
            public = httpx.get(STORAGE_URL + "/object/public/" + key, trust_env=False)
            assert not public.is_success
            short = local_storage().signed_url(key, 1)
            time.sleep(2)
            assert not httpx.get(short, trust_env=False).is_success
            assert save_csv(client, uploads, outsider, "2").status_code == 403
            assert client.post(path, headers=outsider, json=payload).status_code == 403
            with engine.begin() as db:
                assert not db.scalar(text("SELECT current_setting('constructiq.user_id',true)"))
                assert db.scalar(text("SELECT count(*) FROM constructiq.projects")) == 0
                db.execute(
                    text("SELECT set_config('constructiq.user_id', :uid, true)"), {"uid": users[1]}
                )
                with pytest.raises(ProgrammingError) as error, db.begin_nested():
                    db.execute(
                        text(
                            "INSERT INTO constructiq.projects(organization_id, name) "
                            "VALUES (:org, 'Denied')"
                        ),
                        {"org": org_id},
                    )
                assert error.value.orig.sqlstate == "42501"
            admin.execute(
                "UPDATE constructiq.organization_members SET role='qs_editor' "
                "WHERE organization_id=%s AND user_id=%s",
                (org_id, users[1]),
            )
            assert save_csv(client, uploads, outsider, "9").status_code == 201
            assert client.get(original, headers=outsider).status_code == 200
            admin.execute(
                "DELETE FROM constructiq.organization_members "
                "WHERE organization_id=%s AND user_id=%s",
                (org_id, users[1]),
            )
            assert client.get(original, headers=outsider).status_code == 404
            exercise_refresh_and_logout(client, issuer, refresh, detail, original, owner)
        finally:
            if org_id:
                keys = admin.execute(
                    """
                    DELETE FROM constructiq.project_originals WHERE project_id IN (
                        SELECT id FROM constructiq.projects WHERE organization_id=%s)
                    RETURNING object_key
                """,
                    (org_id,),
                ).fetchall()
                if keys:
                    deleted = local_storage()._request(
                        "DELETE", "/object/" + UPLOADS, json={"prefixes": [k[0] for k in keys]}
                    )
                    deleted.raise_for_status()
                admin.execute(
                    """
                    DELETE FROM constructiq.boq_lines WHERE upload_id IN (
                        SELECT u.id FROM constructiq.boq_uploads u
                        JOIN constructiq.projects p ON u.project_id = p.id
                        WHERE p.organization_id=%s)
                """,
                    (org_id,),
                )
                admin.execute(
                    """
                    DELETE FROM constructiq.boq_uploads WHERE project_id IN (
                        SELECT id FROM constructiq.projects WHERE organization_id=%s)
                """,
                    (org_id,),
                )
                admin.execute(
                    "DELETE FROM constructiq.projects WHERE organization_id=%s", (org_id,)
                )
                admin.execute(
                    "DELETE FROM constructiq.organization_members WHERE organization_id=%s",
                    (org_id,),
                )
                admin.execute("DELETE FROM constructiq.organizations WHERE id=%s", (org_id,))
            for uid in users:
                admin.execute("DELETE FROM auth.users WHERE id=%s", (uid,))


def exercise_refresh_and_logout(client, issuer, refresh, project, original, initial):
    with httpx.Client(base_url=issuer, trust_env=False, timeout=10) as service:
        token = "/token?grant_type=refresh_token"
        renewed = service.post(token, json={"refresh_token": refresh})
        assert renewed.status_code == 200
        headers = {"Authorization": "Bearer " + renewed.json()["access_token"]}
        assert client.get(project, headers=headers).status_code == 200
        assert client.get(original, headers=headers).status_code == 200
        assert service.post("/logout?scope=local", headers=headers).status_code == 204
        for auth in [initial, headers]:
            for path in ["/api/v1/users/me", project, original]:
                assert client.get(path, headers=auth).status_code == 401
        retry = service.post(token, json={"refresh_token": renewed.json()["refresh_token"]})
        assert retry.status_code in (400, 401)


def csv_bytes(quantity, count):
    rows = ["Item,Qty,Unit,Rate,Note"] + [
        f"Concrete {i},{quantity},m3,10.25,  original  " for i in range(1, count + 1)
    ]
    rows[-1] = rows[-1].replace(",10.25,", ",,")
    return "\n".join(rows).encode()


def save_csv(client, path, headers, quantity, count=1):
    mapping = {"description": "Item", "quantity": "Qty", "unit": "Unit", "rate": "Rate"}
    return client.post(
        path,
        headers=headers,
        files={"file": ("test.csv", csv_bytes(quantity, count))},
        data={"sheet": "CSV", "mapping": json.dumps(mapping)},
    )


def exercise_revisions(client, path, owner, outsider, monkeypatch):
    first = save_csv(client, path, owner, "2.100000", 500)
    assert first.status_code == 201, first.text
    assert first.json()["revision"] == 1
    assert first.json()["original_available"]
    assert first.json()["total_rows"] == 500
    assert first.json()["review_rows"] == 1
    retry = save_csv(client, path, owner, "2.100000", 500)
    assert retry.status_code == 200 and retry.json() == first.json()
    view = "/api/v1/boq-uploads/" + first.json()["id"] + "/preview"
    project_engine().dispose()
    saved = client.get(view, headers=owner).json()
    assert saved["persisted"] is True
    assert len(saved["lines"]) == 500
    assert saved["lines"][0]["calculated_amount"] == "21.53"
    assert saved["lines"][0]["original"]["Qty"] == "2.100000"
    assert saved["lines"][0]["original"]["Note"] == "  original  "
    assert saved["lines"][-1]["row_number"] == 501
    assert saved["lines"][-1]["issues"][0]["field"] == "rate"
    assert saved["calculated_subtotal"] == "10743.47"
    assert client.get(path, headers=outsider).status_code == 404
    assert client.get(view, headers=outsider).status_code == 404
    assert save_csv(client, path, outsider, "5").status_code == 404
    assert save_csv(client, path, owner, "bad").status_code == 422

    insert = revisions.insert_lines

    def force_check_violation(db, upload_id, preview):
        # Fail the fourth INSERT after the database has accepted three batches.
        preview.lines[349].quantity = Decimal("-1")
        insert(db, upload_id, preview)

    with monkeypatch.context() as patch:
        patch.setattr(revisions, "insert_lines", force_check_violation)
        failed = save_csv(client, path, owner, "3", 500)
        assert failed.status_code == 409, failed.text
    with monkeypatch.context() as patch:

        def unavailable():
            raise StorageError()

        patch.setattr(revisions, "local_storage", unavailable)
        assert save_csv(client, path, owner, "3", 500).status_code == 503
    assert client.get(path, headers=owner).json() == [first.json()]
    second = save_csv(client, path, owner, "3", 500)
    assert second.status_code == 201
    assert second.json()["revision"] == 2
    assert client.get(path, headers=owner).json() == [second.json(), first.json()]
    assert client.get(view, headers=owner).json() == saved
    exercise_excel_mapping(client, path, owner)
    return view


def exercise_excel_mapping(client, path, owner):
    book = Workbook()
    sheet = book.create_sheet("Foundation")
    sheet.append(["Schedule"])
    sheet.append(["Work", "Count", "Unit", "Bid A", "Bid B"])
    sheet.append(["Trench", 2, "metre", 12, 14])
    data = BytesIO()
    book.save(data)
    book.close()
    for revision, bid, subtotal in [(3, "Bid A", "24.00"), (4, "Bid B", "28.00")]:
        mapping = {"description": "Work", "quantity": "Count", "unit": "Unit", "rate": bid}
        response = client.post(
            path,
            headers=owner,
            files={"file": ("bids.xlsx", data.getvalue())},
            data={"sheet": "Foundation", "header_row": 2, "mapping": json.dumps(mapping)},
        )
        assert response.status_code == 201
        assert response.json()["revision"] == revision
        url = "/api/v1/boq-uploads/" + response.json()["id"] + "/preview"
        result = client.get(url, headers=owner).json()
        file = client.get(url.removesuffix("preview") + "original", headers=owner)
        assert file.status_code == 200
        assert file.content == data.getvalue()
        assert result["header_row"] == 2
        assert result["mapping"]["rate"] == bid
        assert result["calculated_subtotal"] == subtotal
        assert result["lines"][0]["row_number"] == 3
        assert result["lines"][0]["normalized_unit"] == "m"
        assert result["lines"][0]["original"]["Bid B"] == "14"
