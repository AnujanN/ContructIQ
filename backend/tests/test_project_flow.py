"""Exercise real local Auth, API transactions and RLS using disposable users."""

import os
import secrets
from uuid import uuid4

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from app.config import get_settings
from app.main import app
from app.projects import project_engine

pytestmark = pytest.mark.skipif(
    os.getenv("TEST_LOCAL_PROJECTS") != "1", reason="requires npm run projects:start"
)


def test_create_reopen_and_isolate():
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
            admin.execute(
                "INSERT INTO constructiq.organization_members VALUES (%s,%s,'viewer')",
                (org_id, users[1]),
            )
            assert client.get(detail, headers=outsider).json() == project.json()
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
        finally:
            if org_id:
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
